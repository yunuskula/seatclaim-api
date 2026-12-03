import sqlite3
import subprocess
import sys
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from seatclaim import db
from seatclaim.app import create_app


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "test.db"
    db.init_workshop(path, "lab-a", 1)
    return path


@pytest.fixture
def client(database):
    with TestClient(create_app(database)) as client:
        yield client


def post(client, key="demo-0001", attendee="guest-a", workshop="lab-a"):
    return client.post(f"/v1/workshops/{workshop}/reservations", headers={"Idempotency-Key": key}, json={"attendee_ref": attendee})


def count(path, table):
    with db.connect(path) as connection:
        return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_race_replay_conflicts_restart(database):
    barrier = Barrier(2)
    # Separate clients, applications and SQLite connections sharing one file.
    with TestClient(create_app(database)) as a, TestClient(create_app(database)) as b:
        def claim(client, key, attendee):
            barrier.wait(timeout=5)
            return key, attendee, post(client, key, attendee)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(claim, a, "race-0001", "guest-a"), pool.submit(claim, b, "race-0002", "guest-b")]
            results = [future.result(timeout=10) for future in futures]
        assert sorted(response.status_code for _, _, response in results) == [201, 409]
        winner = next(item for item in results if item[2].status_code == 201)
        loser = next(item for item in results if item[2].status_code == 409)
        assert loser[2].json() == {"error": {"code": "FULL"}}
        assert count(database, "reservations") == 1
        assert count(database, "request_results") == 2
        UUID(winner[2].json()["reservation_id"])
        reused = post(a, winner[0], "other")
        assert reused.status_code == 409
        assert reused.json() == {"error": {"code": "KEY_REUSED"}}
        assert post(a, winner[0], winner[1], "other").status_code == 409
        duplicate = post(a, "duplicate-01", winner[1])
        assert duplicate.status_code == 409
        assert duplicate.json() == {"error": {"code": "ALREADY_RESERVED"}}
        assert post(a, "duplicate-01", winner[1]).content == duplicate.content
        assert a.get("/v1/workshops/lab-a").json() == {"id": "lab-a", "capacity": 1, "reserved": 1, "remaining": 0}
    with TestClient(create_app(database)) as restarted:
        for key, attendee, response in results:
            replay = post(restarted, key, attendee)
            assert (replay.status_code, replay.content) == (response.status_code, response.content)
        assert count(database, "reservations") == 1
        replay = post(restarted, "duplicate-01", winner[1])
        assert (replay.status_code, replay.content) == (duplicate.status_code, duplicate.content)
        assert count(database, "request_results") == 3


def test_not_found_does_not_consume_key(client, database):
    assert client.get("/v1/workshops/missing").status_code == 404
    result = post(client, workshop="missing")
    assert result.status_code == 404
    assert result.json() == {"error": {"code": "WORKSHOP_NOT_FOUND"}}
    assert count(database, "request_results") == 0
    db.init_workshop(database, "missing", 1)
    assert post(client, workshop="missing").status_code == 201


@pytest.mark.parametrize("body", [{}, {"attendee_ref": "guest-a", "extra": 1}, {"attendee_ref": 123}, {"attendee_ref": "Guest"}, {"attendee_ref": ""}, {"attendee_ref": "é"}, {"attendee_ref": "a" * 65}, {"attendee_ref": "a\n"}, None, []])
def test_invalid_body(client, database, body):
    response = client.post("/v1/workshops/lab-a/reservations", headers={"Idempotency-Key": "demo-0001"}, json=body)
    assert response.status_code == 422
    assert count(database, "request_results") == 0


@pytest.mark.parametrize("key", [None, "short", "A2345678", "abcdefgh_", "a" * 65])
def test_invalid_key(client, database, key):
    headers = {} if key is None else {"Idempotency-Key": key}
    assert client.post("/v1/workshops/lab-a/reservations", headers=headers, json={"attendee_ref": "guest-a"}).status_code == 422
    assert count(database, "request_results") == 0


@pytest.mark.parametrize("code", ["UPPER", "x_y", "a" * 65])
def test_invalid_workshop(client, code):
    assert client.get(f"/v1/workshops/{code}").status_code == 422
    assert post(client, workshop=code).status_code == 422


def test_busy_then_retry(client, database):
    with db.connect(database) as lock:
        lock.execute("BEGIN IMMEDIATE")
        response = post(client)
        assert response.status_code == 503
        assert response.json() == {"error": {"code": "BUSY"}}
        assert response.headers["Retry-After"] == "1"
        lock.rollback()
    assert count(database, "request_results") == 0
    assert post(client).status_code == 201


def test_write_failure_rolls_back_reservation_and_key(client, database):
    with db.connect(database) as connection:
        connection.execute("""CREATE TRIGGER fail_result BEFORE INSERT ON request_results
                              BEGIN SELECT RAISE(ABORT, 'injected write failure'); END""")
    result = post(client)
    assert result.status_code == 500
    assert result.json() == {"error": {"code": "INTERNAL_ERROR"}}
    assert b"injected" not in result.content
    assert count(database, "reservations") == 0
    assert count(database, "request_results") == 0
    with db.connect(database) as connection:
        connection.execute("DROP TRIGGER fail_result")
    assert post(client).status_code == 201


def test_foreign_keys(database):
    with db.connect(database) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO reservations VALUES ('id', 'missing', 'guest')")


def test_cli_shared_database(tmp_path):
    path = tmp_path / "cli.db"
    environment = {**os.environ, "SEATCLAIM_DB": str(path)}
    def run(code="lab-a", capacity="1"):
        return subprocess.run([sys.executable, "-m", "seatclaim", "init-workshop", code, "--capacity", capacity], env=environment, capture_output=True, text=True)
    assert run().returncode == 0
    assert run().returncode == 0
    assert run(capacity="2").returncode == 1
    for code, capacity in [("Bad", "1"), ("lab-a", "0"), ("lab-a", "10001")]:
        assert run(code, capacity).returncode != 0
    assert run("upper-limit", "10000").returncode == 0
    with TestClient(create_app(path)) as client:
        assert client.get("/v1/workshops/lab-a").json()["remaining"] == 1
        assert post(client).status_code == 201


def test_concurrent_identical_key(database):
    barrier = Barrier(2)
    with TestClient(create_app(database)) as a, TestClient(create_app(database)) as b:
        def claim(client):
            barrier.wait(timeout=5)
            return post(client)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(claim, client) for client in (a, b)]
            first, second = [future.result(timeout=10) for future in futures]
        assert first.status_code == second.status_code == 201
        assert first.content == second.content
        assert count(database, "reservations") == count(database, "request_results") == 1
