"""Bounded transport to a candidate. Grading and fixtures stay in the parent."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
from queue import Empty, Queue
import shutil
import sqlite3
import subprocess
import sys
from threading import Event, Thread
from time import monotonic
from uuid import uuid4


IMAGE = "docker.io/library/python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
FRAME_LIMIT = 65536


class CandidateError(RuntimeError):
    pass


class Candidate:
    def __init__(self, process):
        self.process = process
        self.paths = {}
        self.sequence = 0
        self.deadline = monotonic() + 30
        self.requests = Queue(maxsize=1)
        self.responses = Queue(maxsize=1)
        self.stopped = Event()
        self.transport = Thread(target=self.exchange, daemon=True)
        self.transport.start()

    def exchange(self):
        while not self.stopped.is_set():
            try:
                request = self.requests.get(timeout=0.1)
            except Empty:
                continue
            try:
                self.process.stdin.write(request)
                self.process.stdin.flush()
                frame = self.process.stdout.readline(FRAME_LIMIT + 1)
            except (OSError, ValueError):
                frame = ""
            self.responses.put_nowait(frame)
            if not frame or len(frame) > FRAME_LIMIT:
                return

    def call(self, operation, path, *args):
        name = self.paths.setdefault(path, f"case-{len(self.paths)}.db")
        self.sequence += 1
        remaining = min(12, self.deadline - monotonic())
        if remaining <= 0:
            raise CandidateError("Candidate exceeded its lifetime")
        self.requests.put_nowait(json.dumps([self.sequence, operation, name, *args]) + "\n")
        try:
            frame = self.responses.get(timeout=remaining)
        except Empty as exc:
            raise CandidateError("Candidate stopped responding") from exc
        try:
            if not frame.endswith("\n") or len(frame) > FRAME_LIMIT:
                raise ValueError("truncated or oversized frame")
            sequence, kind, result = json.loads(frame)
            if type(sequence) is not int or sequence != self.sequence or kind not in ("ok", "error"):
                raise ValueError("invalid response envelope")
        except (TypeError, ValueError, RecursionError) as exc:
            raise CandidateError("Invalid candidate response") from exc
        if kind == "error":
            if result == "value":
                raise ValueError("Candidate rejected the value")
            if result == "sqlite":
                raise sqlite3.DatabaseError("Candidate reported a database error")
            raise CandidateError("Unknown candidate error type")
        return result

    def initialize(self, path):
        return self.call("initialize", path)

    def init_workshop(self, path, workshop, capacity):
        return self.call("init_workshop", path, workshop, capacity)

    def workshop(self, path, workshop):
        return self.call("workshop", path, workshop)

    def reserve(self, path, key, workshop, attendee):
        result = self.call("reserve", path, key, workshop, attendee)
        if (not isinstance(result, list) or len(result) != 2 or
                type(result[0]) is not int or not isinstance(result[1], str)):
            raise CandidateError("Invalid reservation result")
        return tuple(result)

    def fail_receipt(self, path, enabled):
        self.call("fail_receipt", path, enabled)

    def receipt_count(self, path):
        return self.call("receipt_count", path)

    @staticmethod
    def error(code):
        return json.dumps({"error": {"code": code}}, separators=(",", ":"))


@contextmanager
def start(stage, *, trusted_local):
    container = None
    if trusted_local:
        env = {name: os.environ[name] for name in ("SYSTEMROOT", "WINDIR") if name in os.environ}
        cmd = [sys.executable, "-I", "-B", "-u", str(stage / "candidate_worker.py")]
        cwd = stage
    else:
        docker = shutil.which("docker")
        if docker is None:
            raise CandidateError("Docker is required for arbitrary patches. Use --trusted-local only for reviewed code.")
        container = f"seatclaim-bench-{uuid4().hex}"
        env, cwd = None, None
        cmd = [docker, "run", "--rm", "--pull=never", "--name", container, "-i",
               "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--user=65534:65534", "--pids-limit=32", "--memory=128m", "--memory-swap=128m",
               "--cpus=1", "--ulimit", "nofile=128:128", "--log-driver=none",
               "--tmpfs", "/scratch:rw,noexec,nosuid,nodev,size=16m,mode=1777",
               "--mount", f"type=bind,source={stage},target=/candidate,readonly",
               "--workdir", "/scratch", "--env", "TMPDIR=/scratch", IMAGE, "python", "-I", "-B", "-u",
               "/candidate/candidate_worker.py"]
    with subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace") as proc:
        candidate = Candidate(proc)
        try:
            yield candidate
            proc.stdin.close()
            if proc.wait(timeout=3) != 0:
                raise CandidateError("Candidate exited before completing cleanly")
        finally:
            candidate.stopped.set()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if container:
                subprocess.run([docker, "rm", "-f", container], timeout=10, check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            candidate.transport.join(timeout=1)
