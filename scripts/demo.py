"""Run an isolated localhost HTTP demo against a real Uvicorn process."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix="seatclaim-demo-") as directory:
        environment = {**os.environ, "SEATCLAIM_DB": str(Path(directory) / "demo.db")}
        subprocess.run([sys.executable, "-m", "seatclaim", "init-workshop", "lab-a", "--capacity", "1"], cwd=ROOT, env=environment, check=True)
        # Pass an already bound socket so choosing a free port cannot race.
        with socket.socket() as listener, tempfile.TemporaryFile(mode="w+") as log:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            listener.listen()
            process = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "seatclaim.app:app", "--fd", str(listener.fileno())],
                cwd=ROOT, env=environment, pass_fds=(listener.fileno(),), stdout=log, stderr=log,
            )
            try:
                with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=1, trust_env=False) as client:
                    deadline = time.monotonic() + 10
                    while True:
                        if process.poll() is not None:
                            raise RuntimeError("Server exited during startup")
                        try:
                            initial = client.get("/v1/workshops/lab-a")
                            if initial.status_code == 200:
                                break
                        except httpx.TransportError:
                            pass
                        if time.monotonic() >= deadline:
                            raise RuntimeError("Server readiness timed out")
                        time.sleep(0.05)  # Readiness polling only; never orders race tests.
                    assert initial.json() == {"id": "lab-a", "capacity": 1, "reserved": 0, "remaining": 1}
                    url = "/v1/workshops/lab-a/reservations"
                    headers = {"Idempotency-Key": "demo-0001"}
                    first = client.post(url, headers=headers, json={"attendee_ref": "guest-a"})
                    replay = client.post(url, headers=headers, json={"attendee_ref": "guest-a"})
                    assert first.status_code == 201
                    assert (first.status_code, first.content) == (replay.status_code, replay.content)
                    full = client.post(url, headers={"Idempotency-Key": "demo-0002"}, json={"attendee_ref": "guest-b"})
                    assert full.status_code == 409 and full.json() == {"error": {"code": "FULL"}}
                    assert client.get("/v1/workshops/lab-a").json()["remaining"] == 0
                    print(f"Local HTTP validation: http://127.0.0.1:{port}")
                    print("GET 200; POST 201; replay 201 (identical bytes); second attendee 409 FULL")
            except BaseException:
                log.seek(0)
                print(log.read(), file=sys.stderr)
                raise
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    main()
