# Seatclaim Bench

A coding-agent evaluation pilot for a SQLite booking service. Its first task asks a candidate to debug a booking failure that crosses workshop boundaries. A single-workshop example continues to pass in the broken checkout. The held-out suite uses a separate occupancy model across several workshops, fills each to capacity, repeats requests and checks persisted counts.

## Reproduce

From this directory with Python 3.11+ and Git on PATH:

```sh
python verify.py
```

Each candidate starts in a fresh temporary copy. All supplied fixtures pass the public smoke test. The verifier then checks the held-out assertions. It exits successfully when every observed outcome matches its expected classification and raises a separate error for setup or test-runner failures. To inspect a single trusted patch, run `python verify.py --patch tasks/workshop-count-isolation/reference.patch`.

## Calibration

The [recorded calibration](results/calibration.json) contains one row per candidate. The untouched starter and both deliberately incorrect patches fail the held-out suite. The reference repair and the alternative valid patch pass. CI repeats the experiment and compares the resulting JSON with the committed file.

## Candidate protocol and limits

Give an agent only the [task description](tasks/workshop-count-isolation/task.md) and the contents of its `repo/` directory. Keep the reference, calibration fixtures and held-out assertions outside that workspace. The complete repository publishes these materials so a reviewer can audit the evaluation. For a blind run, use a fresh isolated candidate environment without repository or network access. The local scorer executes trusted Python and does not sandbox arbitrary code.

The calibration uses hand-authored fixtures. Independent agent trials are pending. No model success rate has been measured.

## How it was built

OpenAI Codex adapted the storage module from the MIT-licensed [Seatclaim API source](https://github.com/yunuskula/seatclaim-api/tree/7c2bab71846b8cd3bdffeaa53381a503f535c742), introduced a count-scoping regression and wrote the verifier, candidate fixtures and reproduction instructions. The original copyright notice is retained in [LICENSE](LICENSE).
