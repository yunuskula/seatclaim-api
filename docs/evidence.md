# Seatclaim evidence guide

## Service contention and crash recovery

The checked-in sample was added in `486a129d653dacc9f5691afa0b16f0628b8dcd07`. The sample records the platform, Python and SQLite versions, seed, burst windows, response latencies and recovery observations. It does not embed a source SHA. Git history ties the file to the evidence-producing change, and the service, load and crash harness sources match the reviewed `92aa543` baseline. [Raw sample](../results/local.json) · [Evidence-producing commit](https://github.com/yunuskula/seatclaim-api/commit/486a129d653dacc9f5691afa0b16f0628b8dcd07)

| Record | How to read it |
|---|---|
| `bursts[].window_ns` | Time from the earliest POST start to the latest POST finish in a burst. Aggregate throughput divides the total number of POSTs by the sum of these windows in seconds. |
| `bursts[].requests[]` | HTTP status and elapsed client-observed time in nanoseconds. The harness asserts that `409` means `FULL` for this workload. |
| `crashes[]` | Stop point and reservation and receipt counts after reopening, before retries. The harness also checks integrity, foreign keys and replay. |
| `environment` | Context for the measured process and host. Windows CPU usage is system-wide across the burst period. |

The README graph sorts request latencies separately by HTTP status, converts nanoseconds to milliseconds and plots the fraction of each outcome group at or below each time. It gives equal weight to requests within a group. The README's quoted p50, p95 and p99 pool all outcomes and use the nearest-rank rule. A short loopback sample describes client-observed behavior in this scenario. It provides no attribution of the latency to lock wait, request handling or transport. [Load calculations](../scripts/evidence.py) · [Raw requests](../results/local.json)

For a small verification run or a fresh full sample, run these commands from the repository root. Use a new output file for each sample.

~~~sh
uv run --frozen python scripts/verify.py
uv run --frozen python -m scripts.evidence --output results/repeat.json
~~~

To check the existing raw file and README summary without generating new observations:

~~~sh
uv run --frozen python -m pytest -q tests/test_evidence.py
~~~

## Coding-agent repair evidence

The service benchmark measures timed HTTP operations. The repair benchmark scores changes to synthetic SQLite regression tasks. Neither latency nor service throughput can be inferred from the repair results.

| Artifact | What it records |
|---|---|
| [Calibration](../benchmarks/seatclaim-bench/results/calibration.json) | Expected and observed verdicts for untouched starters, correct repairs and deliberately incorrect repairs. |
| [Saved model attempts](../benchmarks/seatclaim-bench/results/model) | Original responses, prompt digests and reported usage. |
| [Replayed scores](../benchmarks/seatclaim-bench/results/model-scores.json) | Per-attempt contract verdicts on the saved edits. |
| [Protocol and commands](../benchmarks/seatclaim-bench/README.md) | Public smoke checks, held-out grading, container assumptions and offline replay instructions. |

The model results come from one protocol and one model configuration. All the saved attempts were accepted, so the sample cannot establish a comparative model ranking. The hosted calibration job replays the saved results without requesting new model responses. [Hosted calibration](https://github.com/yunuskula/seatclaim-api/actions/runs/47630503733)
