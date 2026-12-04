"""Measure bursts of competing HTTP writes and verify writer-crash recovery."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import sqlite3
import tempfile
from threading import Barrier
import time

import httpx2

from scripts import crash_check
from scripts.local_server import local_server
from seatclaim import db


def measure_round(clients, path, workshop):
    gate = Barrier(len(clients))

    def post(index, client):
        gate.wait(timeout=10)
        started = time.perf_counter_ns()
        response = client.post(
            f"/v1/workshops/{workshop}/reservations",
            headers={"Idempotency-Key": f"load-{workshop}-{index}"},
            json={"attendee_ref": f"guest-{index}"},
        )
        ended = time.perf_counter_ns()
        if response.status_code == 201:
            assert response.json()["workshop_id"] == workshop
        elif response.status_code == 409:
            assert response.json() == {"error": {"code": "FULL"}}
        elif response.status_code == 503:
            assert response.json() == {"error": {"code": "BUSY"}}
            assert response.headers["retry-after"] == "1"
        else:
            raise AssertionError(f"Unexpected HTTP {response.status_code}")
        return response.status_code, started, ended

    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        samples = list(pool.map(post, range(len(clients)), clients))
    assert sum(status == 201 for status, _, _ in samples) == 1
    assert db.workshop(path, workshop)["reserved"] == 1
    return {
        "window_ns": max(end for _, _, end in samples) - min(start for _, start, _ in samples),
        "requests": [{"status": status, "latency_ns": end - start} for status, start, end in samples],
    }


def summary(report):
    rounds = report["bursts"]
    requests = [request for burst in rounds for request in burst["requests"]]
    latencies = sorted(request["latency_ns"] / 1e6 for request in requests)

    def percentile(p):
        return latencies[math.ceil(p * len(latencies)) - 1]

    rate = len(requests) * 1e9 / sum(burst["window_ns"] for burst in rounds)
    counts = Counter(item["status"] for item in requests)
    wins = sum(sum(r["status"] == 201 for r in burst["requests"]) == 1 for burst in rounds)
    return (
        f'{report["clients"]} concurrent clients, {len(requests)} POSTs, '
        f'{wins}/{len(rounds)} bursts with exactly one winner. '
        f'{rate:.1f} requests/s across timed bursts. '
        f'p50 {percentile(.5):.1f} ms, p99 {percentile(.99):.1f} ms. '
        f'{counts[409]} FULL, {counts[503]} BUSY. '
        f'{len(report["crashes"])} writer terminations passed recovery and replay checks.'
    )


def windows_cpu_ticks():
    """System-wide idle and total ticks. Kernel time includes idle time."""
    import ctypes
    from ctypes.wintypes import FILETIME

    idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(
        ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
    ):
        raise ctypes.WinError()

    def ticks(value):
        return (value.dwHighDateTime << 32) + value.dwLowDateTime

    return ticks(idle), ticks(kernel) + ticks(user)


def collect(clients, rounds, trials, seed):

    workshops = [f"burst-{i}" for i in range(rounds)]
    with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
        path = Path(directory) / "load.db"
        for workshop in workshops:
            db.init_workshop(path, workshop, 1)
        url = stack.enter_context(local_server(path, workshops[0]))
        sessions = [
            stack.enter_context(httpx2.Client(base_url=url, trust_env=False, timeout=10))
            for _ in range(clients)
        ]
        for session in sessions:
            session.get(f"/v1/workshops/{workshops[0]}").raise_for_status()
        before = windows_cpu_ticks() if os.name == "nt" else None
        bursts = [measure_round(sessions, path, workshop) for workshop in workshops]
        busy_percent = None
        if before is not None:
            idle, total = windows_cpu_ticks()
            delta = total - before[1]
            if delta > 0:
                busy_percent = round(100 * (1 - (idle - before[0]) / delta), 1)

    return {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "system": platform.system(), "release": platform.release(), "machine": platform.machine(),
            "logical_cpus": os.cpu_count(), "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "host_cpu_busy_percent_during_bursts": busy_percent,
            "host_load_1_5_15min": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
        },
        "clients": clients, "seed": seed, "bursts": bursts, "crashes": crash_check.run(trials, seed),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clients", type=int, default=8)
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--trials", type=int, default=18)
    parser.add_argument("--seed", type=int, default=421)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.clients < 2 or args.rounds < 1 or args.trials < len(crash_check.CHECKPOINTS):
        parser.error("Need at least two clients, one round and three crash trials")
    report = collect(args.clients, args.rounds, args.trials, args.seed)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(summary(report))


if __name__ == "__main__":
    main()
