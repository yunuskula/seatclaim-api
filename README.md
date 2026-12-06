# Seatclaim API

Seatclaim is a single-machine workshop reservation service built with FastAPI and SQLite. It serializes the decision for the final seat and commits each successful reservation with its retry receipt. A client that loses the response can submit the same request with the same key after an application restart and receive the original status and JSON bytes.

[Try the API](#reproduce) · [Transaction design](#transaction-design) · [Contention results](#numbers) · [Verification](#verification)

## Transaction design

~~~mermaid
sequenceDiagram
    participant C as Client
    participant A as FastAPI handler
    participant D as Local SQLite
    C->>A: POST reservation with idempotency key
    A->>D: BEGIN IMMEDIATE and look up key
    alt Receipt exists
        D-->>A: Stored request identity, status and body
        A-->>C: Replay for matching request or 409 KEY_REUSED
    else Key is new
        A->>D: Read workshop, attendee and capacity
        alt Workshop missing
            A->>D: End transaction without a receipt
            A-->>C: 404 WORKSHOP_NOT_FOUND
        else Workshop exists
            A->>D: Insert reservation if eligible
            A->>D: Insert receipt and commit
            A-->>C: 201 or stored business rejection
        end
    end
~~~

SQLite work runs in synchronous FastAPI handlers using short-lived connections with foreign keys enabled. GET reads capacity and reservation counts in one query. POST obtains the write lock before evaluating capacity, so competing connections cannot both decide from the same pre-claim count. The database also enforces uniqueness on `(workshop_id, attendee_ref)`. [HTTP handlers](seatclaim/app.py) · [Schema and transaction](seatclaim/db.py)

### Correctness guarantees

| Guarantee | Mechanism and verification |
|---|---|
| One claim can win a race for the final seat | The count and insert share a write transaction. A barrier-driven test uses independent clients, and the loopback harness checks one winner and one stored reservation per burst. [API tests](tests/test_api.py) · [Load harness](scripts/evidence.py) |
| An identical retry gets the original result | The global key identifies a workshop and attendee pair. Matching retries return the stored status and JSON bytes. A different pair gets `409 KEY_REUSED` even if the requested workshop is missing. Restart and same-key concurrency are exercised in tests. [API tests](tests/test_api.py) |
| A lost response does not leave a partial claim | The reservation and receipt commit together. Tests inject a receipt write failure. A separate process-kill harness checks the database before retry and then checks replay. [Rollback test](tests/test_api.py) · [Recovery harness](scripts/crash_check.py) |

### HTTP contract

| Request | Expected behavior |
|---|---|
| `GET /v1/workshops/{id}` | Returns `id`, `capacity`, `reserved` and `remaining`, or `404 WORKSHOP_NOT_FOUND`. |
| `POST /v1/workshops/{id}/reservations` | Requires an `Idempotency-Key` header and a JSON object containing exactly `attendee_ref`. Success is `201` with a reservation UUID, workshop ID and attendee reference. |

- Workshop and attendee codes accept 1–64 lowercase ASCII letters, digits or hyphens. Keys use the same alphabet with 8–64 characters. Invalid request input returns `422`. The initialization CLI accepts capacities from 1 to 10,000 and rejects a different capacity for an existing workshop. [HTTP validation](seatclaim/app.py) · [Storage constraints](seatclaim/db.py)
- A new key stores the first `201`, `409 ALREADY_RESERVED` or `409 FULL` outcome. Missing workshops, invalid requests, key conflicts and transient failures do not create new receipts. Use a fresh key for a new operation. [Receipt logic](seatclaim/db.py)
- SQLite waits up to the configured 250 ms busy timeout. A lock error maps to `503 BUSY` with `Retry-After: 1`. Retry using the same key. Unexpected database errors roll back an active transaction and return a generic `500 INTERNAL_ERROR`. [Connection handling](seatclaim/db.py) · [HTTP error mapping](seatclaim/app.py)

## Numbers

8 concurrent clients, 96 POSTs, 12/12 bursts with exactly one winner. 37.7 requests/s across timed bursts. p50 111.4 ms, p99 282.6 ms. 84 FULL, 0 BUSY. 18 writer terminations passed recovery and replay checks.

The Windows 11 sample used warm loopback connections and a fresh one-seat workshop per burst. Throughput includes every POST outcome and uses the sum of active burst windows. Across all outcomes, nearest-rank p95 was 213.9 ms. [Raw HTTP and recovery records](results/local.json) · [Measurement code](scripts/evidence.py)

![Empirical distribution of loopback POST latencies for 12 created reservations and 84 capacity rejections.](docs/figures/contention-latency.svg)

### Performance and recovery analysis

Most requests in this workload contended for a seat that another client took. The throughput includes those rejections, and the absence of `503` is specific to the recorded bursts. The p99 is the slowest of the 96 observations under nearest-rank calculation. SQLite serializes writes across workshops, and each new capacity rejection still writes a receipt. The sample describes this contention scenario on one host and provides no sustained capacity measurement. [Raw bursts](results/local.json) · [Timing and interpretation](docs/evidence.md)

| Writer stopped | Reservation rows and receipts on reopen | Recorded trials |
|---|---|---:|
| Before receipt insert | Both absent | 6 |
| Just before commit | Both absent | 6 |
| After commit, before the result is delivered to the parent | Both present, original result replayed | 6 |

The harness kills the writer at a signaled checkpoint, reopens the file independently and checks integrity before any retry can change it. This models process termination. Power loss and filesystem corruption are outside the experiment. [Raw recovery records](results/local.json) · [Recovery harness](scripts/crash_check.py)

## Verification

The service suite checks duplicate attendees, identical-key concurrency, restart replay, lock timeout and retry, rollback, input validation and CLI initialization. The verification command also runs a live HTTP demo and a compact crash and contention check. The published baseline `92aa543` passed the Ubuntu matrix on Python 3.11, 3.12 and 3.13. [Test suite](tests/test_api.py) · [API CI run](https://github.com/yunuskula/seatclaim-api/actions/runs/47630503720)

### Repair benchmark

Seatclaim Bench evaluates repairs to eight synthetic SQLite regressions. It is separate from the service load test. Fixture calibration accepted 16 correct repairs and rejected 18 untouched or incorrect candidates. GPT-6.2 Sol reached the scoring ceiling in 24 of 24 saved single-turn attempts. Those observations give little discrimination between strong models and cover only the recorded protocol. Hosted calibration replay passed at `92aa543`. [Calibration outcomes](benchmarks/seatclaim-bench/results/calibration.json) · [Attempt records](benchmarks/seatclaim-bench/results/model) · [Scores](benchmarks/seatclaim-bench/results/model-scores.json) · [Calibration CI run](https://github.com/yunuskula/seatclaim-api/actions/runs/47630503733)

## Reproduce

Use Python 3.11+ and [uv](https://docs.astral.sh/uv/). From the checkout root:

~~~sh
uv sync --frozen
uv run --frozen python scripts/demo.py
uv run --frozen python scripts/verify.py
~~~

The demo uses a temporary file and a real loopback HTTP server. It verifies GET, reserve, byte-identical replay and FULL before cleanup. For a manual session on Linux or macOS:

~~~sh
export SEATCLAIM_DB="$PWD/seatclaim.db"
uv run --frozen python -m seatclaim init-workshop lab-a --capacity 1
uv run --frozen uvicorn seatclaim.app:app --host 127.0.0.1 --port 8765
~~~

In a second terminal, send this request twice to see an identical `201` response from a fresh workshop:

~~~sh
curl -i http://127.0.0.1:8765/v1/workshops/lab-a/reservations \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: demo-0001' \
  -d '{"attendee_ref":"guest-a"}'
~~~

The database path defaults to `seatclaim.db` and needs a writable parent directory. Startup creates tables, and the CLI creates workshops. The [evidence guide](docs/evidence.md) lists the raw inputs and commands for a distinct measurement sample or recorded repair replay.

## Limits and trade-offs

Seatclaim targets one trusted machine, a local database file and synthetic attendee references. It has no authentication, cancellation, waitlist or receipt expiry. Database-wide writer serialization simplifies correctness and can make unrelated workshops contend. Keeping receipts supports durable replay and grows storage over time. [Storage and schema](seatclaim/db.py)

## How it was built

The repository history traces the transaction and durable receipt implementation, followed by concurrency tests, a loopback demo and process-kill verification. The original documentation credits OpenAI Codex with the verification harnesses, test-client update and measurement documentation. The repair benchmark separately records its task and grading provenance. [Service evidence revision](https://github.com/yunuskula/seatclaim-api/commit/486a129d653dacc9f5691afa0b16f0628b8dcd07) · [Repair benchmark provenance](benchmarks/seatclaim-bench/README.md#provenance)

[MIT License](LICENSE)
