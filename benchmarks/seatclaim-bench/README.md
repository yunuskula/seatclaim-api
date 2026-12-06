# Seatclaim Bench

Eight SQLite repair tasks cover cross-workshop capacity, empty-workshop counts, attendee uniqueness, exact response replay, idempotent initialization, missing-workshop retries, receipt atomicity and identifier validation. Each candidate starts from its task's broken storage module. The grading run stages a fresh copy, applies the repair and executes the held-out contract checks.

## Results

GPT-6.2 Sol passed the public smoke check and held-out test in all 24 recorded attempts, three independent sessions per task. The tasks are small, synthetic regressions in a single module. All tasks reached the scoring ceiling in this experiment, so these observations provide little discrimination among stronger models. [Per-attempt scores](results/model-scores.json) and [model answers and usage](results/model).

The grader rejected eight untouched starters and ten intentionally incorrect repairs. It accepted eight reference repairs and eight alternate solutions. All 34 fixtures passed the public smoke check. The replay-body contract checks changes to either part of the request and replays the original receipt after a conflict. A repair that compared only the workshop passed the earlier contract and fails the expanded check. [Calibration records](results/calibration.json)

## Reproduce offline

Run from this directory with Python 3.11+, Git, and a Docker engine running Linux containers. Prepare the image once before running the offline replay.

```sh
docker pull "$(python -c 'from candidate import IMAGE; print(IMAGE)')"
python verify.py
python score_model.py
```

`verify.py` checks the expected classification of each fixture. `score_model.py` reconstructs the recorded edits, verifies the prompt digest and replays them. CI compares both outputs against the committed JSON. Grade one patch with `python verify.py --task replay-body --patch tasks/replay-body/reference.patch`. A single patch returns 0 for acceptance, 1 for a contract failure and 2 for execution or protocol failure.

## Grading boundary

Single-patch grading, fixture calibration and offline model replay all require the public smoke check to pass before running the held-out contract. A failed public assertion yields `public-smoke-failed` and exit 1 for a single patch. Calibration distinguishes this from a repair that passes smoke and fails the held-out contract. Run grading with Python assertions enabled.

The parent process runs the smoke and contract assertions and owns the verdict. The worker returns operation values over a bounded JSON channel. Ordinary candidate output is discarded. The tests reject a success-looking transcript, an invalid response, an empty response or an incorrect result. The supported patch surface is a single regular file, `seatclaim/db.py`. [Verifier](verify.py) · [Transport](candidate.py) · [Negative controls](test_verifier.py)

Each container runs without network access, as a non-root user with capabilities dropped. Its source mount and root filesystem are read-only. A small private tmpfs holds databases. CPU, memory, process count, response size and runtime are limited. The worker receives neither the parent checkout nor its environment. The Docker engine and image are trusted dependencies. Use a disposable host for adversarial evaluation. The public fixtures are finite, and the worker's replies, including SQLite diagnostics, are candidate observations checked by the parent. [Container configuration](candidate.py) · [Isolation check](test_verifier.py) · [CI replay](../../.github/workflows/seatclaim-bench.yml)

For reviewed code on a machine without Docker, add `--trusted-local` to each replay command. This still separates the test process and strips inherited environment variables from the worker. The worker retains the current user's filesystem and network access in this mode.

## Live model protocol

The collection used Codex CLI 0.173.0-alpha.4.1 with model `gpt-6.2-sol` and low reasoning effort. Each call started an ephemeral session in a fresh directory, received the task description and complete broken module as text, and returned exact before/after edits in one turn. The runner requested no tool use and checked completed item types. No hidden test, reference repair or previous answer was included in the user prompt. The recorded prompt SHA-256 covers that user prompt. These results characterize a single-turn repair setting. Autonomous repository navigation, iterative debugging and other models remain unmeasured.

With a compatible signed-in Codex CLI, `python run_model.py fresh-results` collects another batch using account quota. A fresh output directory is needed for an independent batch. Each retained record includes the model name, start time, user-prompt digest, original answer and reported token usage.

## Provenance

During the technical audit, OpenAI Codex unified the grading paths, tested a failing public assertion and added the replay-body conflict fixture. The expanded contract uses the original task prompt and recorded answers.

OpenAI Codex adapted the MIT-licensed [Seatclaim storage implementation](https://github.com/yunuskula/seatclaim-api/tree/7c2bab71846b8cd3bdffeaa53381a503f535c742), authored the regression fixtures and verification code, and collected the model observations. The [license](LICENSE) retains the original attribution.
