"""Keep the published measurements traceable to a complete raw experiment."""
import json
from pathlib import Path

from scripts.crash_check import CHECKPOINTS
from scripts.evidence import summary

ROOT = Path(__file__).resolve().parents[1]


def test_numbers_match_recorded_observations():
    report = json.loads((ROOT / "results/local.json").read_text(encoding="utf-8"))
    for burst in report["bursts"]:
        statuses = [item["status"] for item in burst["requests"]]
        assert len(statuses) == report["clients"]
        assert statuses.count(201) == 1 and set(statuses) <= {201, 409, 503}
        assert all(0 < item["latency_ns"] <= burst["window_ns"] for item in burst["requests"])
    assert {row["checkpoint"] for row in report["crashes"]} == set(CHECKPOINTS)
    for row in report["crashes"]:
        expected = int(row["checkpoint"] == "after_commit")
        assert row["recovered_rows"] == row["recovered_receipts"] == expected
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert readme.split("## Numbers\n\n", 1)[1].split("\n\n", 1)[0] == summary(report)
