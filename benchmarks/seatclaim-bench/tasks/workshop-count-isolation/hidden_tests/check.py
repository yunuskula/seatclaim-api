"""Run from a staged candidate directory using only synthetic local data."""
import json
from pathlib import Path
import random
import tempfile
import unittest

from seatclaim import db


class WorkshopIsolation(unittest.TestCase):
    def test_independent_counts_and_replays(self):
        for seed in (19, 46, 78):
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as directory:
                rng = random.Random(seed)
                path = Path(directory) / "store.db"
                capacities = {f"room-{rng.getrandbits(32):08x}": n for n in (1, 2, 3, 5)}
                for room, capacity in capacities.items():
                    db.init_workshop(path, room, capacity)
                accepted = {room: set() for room in capacities}
                sequence = [(room, f"person-{n}") for room in capacities for n in range(7)]
                rng.shuffle(sequence)
                for index, (room, attendee) in enumerate(sequence + sequence):
                    key = f"trial-{index:04d}"
                    status, body = db.reserve(path, key, room, attendee)
                    if attendee in accepted[room]:
                        self.assertEqual((status, json.loads(body)), (409, {"error": {"code": "ALREADY_RESERVED"}}))
                    elif len(accepted[room]) == capacities[room]:
                        self.assertEqual((status, json.loads(body)), (409, {"error": {"code": "FULL"}}))
                    else:
                        self.assertEqual(status, 201, (index, room))
                        self.assertEqual(json.loads(body)["workshop_id"], room)
                        accepted[room].add(attendee)
                    self.assertEqual(db.reserve(path, key, room, attendee), (status, body))
                    self.assertEqual(db.workshop(path, room)["reserved"], len(accepted[room]))
                for room, capacity in capacities.items():
                    self.assertEqual(len(accepted[room]), capacity)


if __name__ == "__main__":
    unittest.main()
