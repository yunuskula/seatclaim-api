"""Stage a known local candidate in a fresh directory and score its behavior."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
TASK = ROOT / "tasks" / "workshop-count-isolation"


def assess(patch, *, task=TASK, check_public_smoke=False):
    with tempfile.TemporaryDirectory() as directory:
        stage = Path(directory) / "repo"
        shutil.copytree(task / "repo", stage, ignore=shutil.ignore_patterns("__pycache__"))
        if patch:
            # Run outside the checkout. Patches are trusted, project-supplied fixtures.
            subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch.resolve())], cwd=stage, check=True)
        if check_public_smoke:
            subprocess.run([sys.executable, "smoke.py"], cwd=stage, timeout=15, check=True)
        shutil.copyfile(task / "hidden_tests/check.py", stage / "check.py")
        result = subprocess.run(
            [sys.executable, "check.py"], cwd=stage, capture_output=True, text=True, timeout=25
        )
        if result.returncode == 0 and "Ran 1 test" in result.stderr:
            return "accepted"
        if result.returncode == 1 and "FAIL: " in result.stderr and "errors=" not in result.stderr:
            return "rejected"
        raise RuntimeError("Candidate or verifier execution failed: " + result.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patch", type=Path, help="score one trusted storage patch")
    parser.add_argument("--output", type=Path, help="save fixture calibration results")
    parser.add_argument("--task", choices=sorted(p.name for p in TASK.parent.iterdir()), default=TASK.name)
    args = parser.parse_args()
    if args.patch:
        outcome = assess(args.patch, task=TASK.parent / args.task)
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
            actual = assess(patch, task=task, check_public_smoke=True)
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
