# Seatclaim API

A small, single-machine workshop reservation API. Two clients can compete for the
last seat: only one succeeds. A retry with the same idempotency key returns the
original HTTP status and JSON bytes, including after restarting the application.
Use synthetic attendee codes only.

## Setup

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/) (validated with Python
3.12 and uv 0.13.9). On Linux/macOS, from the repository root:

```sh
export UV_CACHE_DIR="${TMPDIR:-/tmp}/seatclaim-uv-cache"
uv sync --frozen
export SEATCLAIM_DB="$PWD/seatclaim.db"
uv run --frozen python -m seatclaim init-workshop lab-a --capacity 1
uv run --frozen uvicorn seatclaim.app:app --host 127.0.0.1 --port 8765
```

The CLI and server use `SEATCLAIM_DB`, defaulting to `seatclaim.db` in the current
working directory. The database's parent directory must exist and be writable.
Initialization with the same capacity is safe to repeat; changing it is an error.
The API creates missing tables at startup but does not create workshops.

## Demo

With the server running, in another terminal:

```sh
curl -i http://127.0.0.1:8765/v1/workshops/lab-a
curl -i http://127.0.0.1:8765/v1/workshops/lab-a/reservations \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: demo-0001' \
  -d '{"attendee_ref":"guest-a"}'
# Repeat the POST: identical 201 status and body, with the same reservation UUID.
```

For an automated real HTTP demo on Linux/macOS (no manual server needed):

```sh
uv run --frozen python scripts/demo.py
```

It initializes a temporary file database via the CLI, starts Uvicorn on a free
loopback port, verifies GET, POST, byte-identical replay and FULL, then shuts down
and removes its temporary database. Its printed URL is local and short-lived.

## API contract

- `GET /v1/workshops/{id}` returns `id`, `capacity`, `reserved`, `remaining` (200),
  or 404 `WORKSHOP_NOT_FOUND`. Capacity and counts come from one query.
- `POST /v1/workshops/{id}/reservations` requires `Idempotency-Key` and exactly
  `{"attendee_ref":"guest-a"}`. Success is 201 with `reservation_id` (UUID),
  `workshop_id`, and `attendee_ref`.
- Workshop and attendee codes: 1–64 lowercase ASCII letters, digits or hyphens.
  Keys: 8–64 of the same characters. Capacity: 1–10,000. Invalid inputs return 422.
- Business errors use `{"error":{"code":"FULL"}}`. Possible results are 404
  `WORKSHOP_NOT_FOUND`, 409 `KEY_REUSED`, `ALREADY_RESERVED`, or `FULL`.
- Keys are global. Inside `BEGIN IMMEDIATE`, the key is checked first, then the
  workshop, existing attendee reservation, and capacity, in that order. Reusing a
  key for another workshop/attendee returns `KEY_REUSED` even if that workshop
  does not exist. Use a new key for a new attempt.
- The first 201, `ALREADY_RESERVED`, and `FULL` are stored durably. Reservation
  and successful response are committed together. 404, 422, `KEY_REUSED`, and
  transient failures do not consume a new key.
- Each synchronous request uses a separate short-lived SQLite connection with
  foreign keys enabled. A 250 ms lock timeout returns 503 `BUSY` and
  `Retry-After: 1`; retry the same key. Unexpected database errors roll back and
  return a generic 500 `INTERNAL_ERROR` without exposing database details.

## Validation

```sh
uv run --frozen pytest -q
uv run --frozen python scripts/demo.py
```

Tests use temporary file databases, two independent clients and barriers (no
sleep-based race ordering). They cover last-seat and identical-key races,
replays after application restart, conflicting keys, duplicate attendees,
validation, CLI repeatability, foreign keys, lock timeout/retry and rollback when
response persistence fails after reservation insertion. The real HTTP demo is a
separate process-level check. GitHub Actions has one Ubuntu job running these
same commands; a local pass does not establish a remote CI pass.

## Limits

This MVP is for one trusted machine with a local SQLite file. It has no
authentication, public deployment, cancellation, waitlist or benchmark. Do not
use a network filesystem or expose the development server publicly. SQLite
serializes writers, and idempotency records have no expiry or cleanup policy.
Keep the database file to retain reservations and replay results.

Licensed under MIT.
