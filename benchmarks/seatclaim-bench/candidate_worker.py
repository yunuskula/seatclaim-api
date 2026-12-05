"""Expose candidate operations as JSON values. This process never grades a solution."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys


def main():
    # Isolate ordinary candidate output, including writes to fd 1, from protocol frames.
    wire = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", buffering=1)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from seatclaim import db

    operations = {name: getattr(db, name) for name in
                  ("initialize", "init_workshop", "workshop", "reserve")}
    for line in sys.stdin:
        request, operation, name, *args = json.loads(line)
        path = Path.cwd() / name
        try:
            if operation == "receipt_count":
                with closing(sqlite3.connect(path)) as conn:
                    result = conn.execute("SELECT count(*) FROM request_results").fetchone()[0]
            elif operation == "fail_receipt":
                with closing(sqlite3.connect(path, isolation_level=None)) as conn:
                    conn.execute("CREATE TRIGGER stop BEFORE INSERT ON request_results "
                                 "BEGIN SELECT RAISE(ABORT,'stop'); END" if args[0] else "DROP TRIGGER stop")
                result = None
            else:
                result = operations[operation](path, *args)
            response = ["ok", result]
        except ValueError:
            response = ["error", "value"]
        except sqlite3.DatabaseError:
            response = ["error", "sqlite"]
        wire.write(json.dumps([request, *response]) + "\n")


if __name__ == "__main__":
    main()
