"""Run an isolated localhost HTTP demo against a real Uvicorn process."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import httpx2

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from scripts.local_server import local_server


def main():
    with tempfile.TemporaryDirectory(prefix="seatclaim-demo-") as directory:
        path = Path(directory) / "demo.db"
        subprocess.run(
            [sys.executable, "-m", "seatclaim", "init-workshop", "lab-a", "--capacity", "1"],
            cwd=ROOT, env={**os.environ, "SEATCLAIM_DB": str(path)}, check=True,
        )
        with local_server(path, "lab-a") as url, httpx2.Client(base_url=url, trust_env=False) as client:
            assert client.get("/v1/workshops/lab-a").json() == {
                "id": "lab-a", "capacity": 1, "reserved": 0, "remaining": 1,
            }
            endpoint = "/v1/workshops/lab-a/reservations"
            headers = {"Idempotency-Key": "demo-0001"}
            first = client.post(endpoint, headers=headers, json={"attendee_ref": "guest-a"})
            replay = client.post(endpoint, headers=headers, json={"attendee_ref": "guest-a"})
            assert first.status_code == replay.status_code == 201
            assert first.content == replay.content
            full = client.post(endpoint, headers={"Idempotency-Key": "demo-0002"}, json={"attendee_ref": "guest-b"})
            assert full.status_code == 409 and full.json() == {"error": {"code": "FULL"}}
            assert client.get("/v1/workshops/lab-a").json()["remaining"] == 0
            print("GET 200; POST 201; replay 201 (identical bytes); second attendee 409 FULL")


if __name__ == "__main__":
    main()
