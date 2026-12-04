"""Run the contract tests, live demo and a compact fault/load experiment."""
import subprocess
import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    for args in (
        ["-m", "pytest", "-q", "-W", "error"],
        ["scripts/demo.py"],
        ["-m", "scripts.evidence", "--clients", "4", "--rounds", "2", "--trials", "3"],
    ):
        subprocess.run([sys.executable, *args], cwd=root, check=True)


if __name__ == "__main__":
    main()
