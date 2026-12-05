"""SQLite storage; every operation owns its connection."""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from uuid import uuid4

CODE_PATTERN = r"^[a-z0-9-]{1,64}$"
KEY_PATTERN = r"^[a-z0-9-]{8,64}$"
BUSY_TIMEOUT_MS = 250
SCHEMA = """
CREATE TABLE IF NOT EXISTS workshops (
    id TEXT PRIMARY KEY,
    capacity INTEGER NOT NULL CHECK(capacity BETWEEN 1 AND 10000)
);
CREATE TABLE IF NOT EXISTS reservations (
    id TEXT PRIMARY KEY,
    workshop_id TEXT NOT NULL REFERENCES workshops(id),
    attendee_ref TEXT NOT NULL,
    UNIQUE(workshop_id, attendee_ref)
);
CREATE TABLE IF NOT EXISTS request_results (
    key TEXT PRIMARY KEY,
    workshop_id TEXT NOT NULL,
    attendee_ref TEXT NOT NULL,
    status INTEGER NOT NULL,
    body TEXT NOT NULL
);
"""


def db_path():
    return os.environ.get("SEATCLAIM_DB", "seatclaim.db")


@contextmanager
def connect(path):
    connection = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.row_factory = sqlite3.Row
        yield connection
    except BaseException:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()


def initialize(path):
    with connect(path) as connection:
        connection.executescript(SCHEMA)


def init_workshop(path, workshop_id, capacity):
    if not re.fullmatch(CODE_PATTERN, workshop_id) or not 1 <= capacity <= 10000:
        raise ValueError("Invalid workshop code or capacity (expected 1â€“10000)")
    initialize(path)
    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT capacity FROM workshops WHERE id = ?", (workshop_id,)).fetchone()
        if row and row["capacity"] != capacity:
            raise ValueError("Workshop already exists with a different capacity")
        if row is None:
            connection.execute("INSERT INTO workshops VALUES (?, ?)", (workshop_id, capacity))
        connection.commit()


def workshop(path, workshop_id):
    with connect(path) as connection:
        row = connection.execute(
            """SELECT w.id, w.capacity, COUNT(r.id) AS reserved,
                      w.capacity - COUNT(r.id) AS remaining
               FROM workshops w LEFT JOIN reservations r ON r.workshop_id = w.id
               WHERE w.id = ? GROUP BY w.id, w.capacity""", (workshop_id,)
        ).fetchone()
        return dict(row) if row else None


def encode(body):
    return json.dumps(body, separators=(",", ":"), ensure_ascii=True)


def error(code):
    return encode({"error": {"code": code}})


def reserve(path, key, workshop_id, attendee_ref):
    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        previous = connection.execute("SELECT * FROM request_results WHERE key = ?", (key,)).fetchone()
        if previous:
            connection.commit()
            if (previous["workshop_id"], previous["attendee_ref"]) != (workshop_id, attendee_ref):
                return 409, error("KEY_REUSED")
            return previous["status"], previous["body"]
        target = connection.execute("SELECT capacity FROM workshops WHERE id = ?", (workshop_id,)).fetchone()
        if target is None:
            connection.commit()
            return 404, error("WORKSHOP_NOT_FOUND")
        existing = connection.execute(
            "SELECT id FROM reservations WHERE workshop_id = ? AND attendee_ref = ?",
            (workshop_id, attendee_ref),
        ).fetchone()
        if existing:
            status, body = 409, error("ALREADY_RESERVED")
        else:
            count = connection.execute("SELECT COUNT(*) FROM reservations WHERE workshop_id = ?", (workshop_id,)).fetchone()[0]
            if count >= target["capacity"]:
                status, body = 409, error("FULL")
            else:
                reservation_id = str(uuid4())
                connection.execute("INSERT INTO reservations VALUES (?, ?, ?)", (reservation_id, workshop_id, attendee_ref))
                status, body = 201, encode({"reservation_id": reservation_id, "workshop_id": workshop_id, "attendee_ref": attendee_ref})
        connection.commit()
        connection.execute("INSERT INTO request_results VALUES (?, ?, ?, ?, ?)", (key, workshop_id, attendee_ref, status, body))
        connection.commit()
        return status, body
