"""Stage a known local candidate in a fresh directory and score its behavior."""
import argparse
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch as mock_patch

from candidate import CandidateError, start

ROOT = Path(__file__).resolve().parent
TASK = ROOT / "tasks" / "workshop-count-isolation"


def apply_patch(patch, stage):
    if patch.stat().st_size > 256 * 1024:
        raise ValueError("Patch exceeds 256 KiB")
    command = ["git", "apply", "--whitespace=nowarn", "-"]
    contents = patch.read_bytes()
    info = subprocess.run(command[:-1] + ["--numstat", "-z", "-"], input=contents, cwd=stage,
                          capture_output=True, check=True, timeout=10).stdout
    records = info.split(b"\0")
    fields = records[0].split(b"\t", 2)
    if (len(records) != 2 or len(fields) != 3 or fields[2] != b"seatclaim/db.py"
            or not all(field.isdigit() for field in fields[:2])):
        raise ValueError("A candidate may only modify seatclaim/db.py")
    subprocess.run(command, input=contents, cwd=stage, check=True, timeout=10)
    source = stage / "seatclaim/db.py"
    if source.is_symlink() or not source.is_file() or source.stat().st_size > 256 * 1024:
        raise ValueError("Candidate must leave a regular storage module under 256 KiB")


def assess(patch, *, task=TASK, trusted_local=False):
    if not __debug__:
        raise ValueError("Grading requires Python assertions to be enabled")
    with tempfile.TemporaryDirectory() as directory:
        stage = Path(directory) / "repo"
        shutil.copytree(task / "repo" / "seatclaim", stage / "seatclaim",
                        ignore=shutil.ignore_patterns("__pycache__"))
        if patch:
            apply_patch(patch, stage)
        shutil.copyfile(ROOT / "candidate_worker.py", stage / "candidate_worker.py")
        with start(stage, trusted_local=trusted_local) as client:
            with mock_patch.dict(sys.modules, {"seatclaim": SimpleNamespace(db=client)}):
                try:
                    runpy.run_path(str(task / "repo/smoke.py"))
                except AssertionError:
                    return "public-smoke-failed"
                contract = runpy.run_path(str(task / "hidden_tests/check.py"))
            classes = [obj for obj in contract.values()
                       if isinstance(obj, type) and issubclass(obj, unittest.TestCase)]
            suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(cls) for cls in classes)
            result = unittest.TestResult()
            suite.run(result)
            if result.testsRun != 1 or result.skipped or result.errors:
                detail = result.errors[0][1] if result.errors else "Invalid contract execution"
                raise CandidateError(detail)
            return "accepted" if result.wasSuccessful() else "rejected"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patch", type=Path, help="score one storage patch")
    parser.add_argument("--trusted-local", action="store_true", help="run only reviewed Python without Docker")
    parser.add_argument("--output", type=Path, help="save fixture calibration results")
    parser.add_argument("--task", choices=sorted(p.name for p in TASK.parent.iterdir()), default=TASK.name)
    args = parser.parse_args()
    if args.patch:
        try:
            outcome = assess(args.patch, task=TASK.parent / args.task, trusted_local=args.trusted_local)
        except (CandidateError, ValueError, OSError, subprocess.SubprocessError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(json.dumps({"outcome": outcome}))
        return int(outcome != "accepted")
    outcomes = []
    for task in sorted(TASK.parent.iterdir()):
        fixtures = [(None, "rejected"), (task / "reference.patch", "accepted")]
        for category, expected in (("valid", "accepted"), ("evil", "rejected")):
            patches = sorted((task / category).glob("*.patch"))
            if not patches:
                raise RuntimeError(f"Missing {category} control for {task.name}")
            fixtures.extend((patch, expected) for patch in patches)
        for patch, expected in fixtures:
            actual = assess(patch, task=task, trusted_local=args.trusted_local)
            label = patch.relative_to(task).as_posix() if patch else "untouched starter"
            outcomes.append({"task": task.name, "candidate": label, "expected": expected, "observed": actual})
    output = json.dumps(outcomes, indent=2) + "\n"
    print(output, end="")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
    return int(any(row["expected"] != row["observed"] for row in outcomes))


if __name__ == "__main__":
    raise SystemExit(main())
