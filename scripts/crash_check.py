"""Kill a writer at a known transaction boundary and inspect SQLite recovery."""
from contextlib import contextmanager
from itertools import cycle, islice
import json
from multiprocessing import get_context
from pathlib import Path
import random
import tempfile

from seatclaim import db

CHECKPOINTS = ("before_receipt", "before_commit", "after_commit")
CLAIM = ("crash-0001", "lab-a", "guest-a")


def _writer(path, checkpoint, pipe):
    # Instrument this child only. SQLite calls the trace just before the statement.
    original_connect = db.connect

    def pause(message):
        pipe.send(message)
        pipe.recv()  # Parent kills this process while it is blocked here.

    def observe(sql):
        if checkpoint == "before_receipt" and sql.startswith("INSERT INTO request_results"):
            pause(None)
        if checkpoint == "before_commit" and sql == "COMMIT":
            pause(None)

    @contextmanager
    def traced_connect(path):
        with original_connect(path) as connection:
            connection.set_trace_callback(observe)
            yield connection

    db.connect = traced_connect
    result = db.reserve(path, *CLAIM)
    if checkpoint == "after_commit":
        pause(result)


def run_trial(path, checkpoint):
    db.init_workshop(path, "lab-a", 1)
    context = get_context("spawn")
    original = kill_at_checkpoint(context, path, checkpoint)
    # Reopen independently before any retry can repair a partial write.
    expected = int(checkpoint == "after_commit")
    with db.connect(path) as connection:
        rows = connection.execute("SELECT id FROM reservations").fetchall()
        receipts = connection.execute("SELECT status, body FROM request_results").fetchall()
        assert len(rows) == len(receipts) == expected
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()
        if expected:
            assert tuple(receipts[0]) == original
            assert rows[0]["id"] == json.loads(original[1])["reservation_id"]
    retry = db.reserve(path, *CLAIM)
    assert retry[0] == 201 and (not expected or retry == original)
    assert db.reserve(path, *CLAIM) == retry
    assert db.workshop(path, "lab-a") == {"id": "lab-a", "capacity": 1, "reserved": 1, "remaining": 0}
    with db.connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM request_results").fetchone()[0] == 1
    return {"checkpoint": checkpoint, "recovered_rows": len(rows), "recovered_receipts": len(receipts)}


def kill_at_checkpoint(context, path, checkpoint):
    parent, child = context.Pipe()
    with parent, child:
        proc = context.Process(target=_writer, args=(path, checkpoint, child))
        proc.start()
        child.close()
        try:
            if not parent.poll(20):
                raise RuntimeError(f"Writer did not reach {checkpoint}")
            original = parent.recv()
            proc.kill()
            proc.join(10)
            if proc.exitcode in (0, None):
                raise RuntimeError(f"Writer termination failed at {checkpoint}")
            return original
        finally:
            if proc.is_alive():
                proc.kill()
                proc.join(10)
            proc.close()


def run(trials, seed):
    checkpoints = list(islice(cycle(CHECKPOINTS), trials))
    random.Random(seed).shuffle(checkpoints)
    with tempfile.TemporaryDirectory() as directory:
        return [run_trial(Path(directory) / f"{index}.db", point)
                for index, point in enumerate(checkpoints)]
