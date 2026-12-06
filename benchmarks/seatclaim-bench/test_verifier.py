import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from types import SimpleNamespace

from candidate import Candidate, CandidateError, start
from verify import TASK, assess, apply_patch


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.path = Path("fixture.db")

    def call(self, output):
        fake_process = SimpleNamespace(stdin=io.StringIO(), stdout=io.StringIO(output))
        return Candidate(fake_process).reserve(self.path, "sample-key", "test", "a")

    def test_unittest_text_is_not_a_protocol_response(self):
        with self.assertRaises(CandidateError):
            self.call("Ran 1 test in 0.000s\nOK\n")

    def test_even_valid_response_cannot_contain_a_verdict(self):
        with self.assertRaises(CandidateError):
            self.call(json.dumps([1, "ok", {"verdict": "accepted"}]) + "\n")

    def test_empty_output_fails_closed(self):
        with self.assertRaises(CandidateError):
            self.call("")

    def test_transport_rejects_out_of_order_and_overlong_output(self):
        for output in ('[2,"ok",[201,"{}"]]\n', " " * 65537 + "\n"):
            with self.subTest(length=len(output)), self.assertRaises(CandidateError):
                self.call(output)

    def test_real_reference_and_known_wrong_candidate(self):
        self.assertEqual(assess(TASK / "reference.patch", trusted_local=True), "accepted")
        self.assertEqual(assess(TASK / "evil/one-free-seat.patch", trusted_local=True), "rejected")

    def test_standalone_grading_requires_public_and_hidden_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp) / "task"
            shutil.copytree(TASK, task)
            # This extra public assertion fails for the otherwise valid reference repair.
            with (task / "repo/smoke.py").open("a", encoding="utf-8") as smoke:
                smoke.write("\n    assert db.workshop(path, 'sample')['remaining'] == 1\n")
            outcome = assess(task / "reference.patch", task=task, trusted_local=True)
            self.assertEqual(outcome, "public-smoke-failed")

    def test_patch_may_only_modify_storage(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            patch = stage / "outside.patch"
            patch.write_text("--- a/smoke.py\n+++ b/smoke.py\n@@ -1 +1 @@\n-x\n+y\n")
            with self.assertRaisesRegex(ValueError, "only modify"):
                apply_patch(patch, stage)

    def test_non_protocol_output_from_reviewed_worker_is_discarded(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            (stage / "seatclaim").mkdir()
            (stage / "seatclaim/db.py").write_text(
                "print('candidate startup diagnostic')\n"
                "def initialize(path): return None\n"
                "def init_workshop(*args): return None\n"
                "def workshop(*args): return None\n"
                "def reserve(*args): return 409, '{}'\n"
            )
            worker = Path(__file__).with_name("candidate_worker.py")
            (stage / worker.name).write_bytes(worker.read_bytes())
            with start(stage, trusted_local=True) as candidate:
                self.assertEqual(candidate.reserve(self.path, "key-0001", "room", "guest"), (409, "{}"))

    @unittest.skipUnless(os.getenv("SEATCLAIM_DOCKER_TEST") == "1", "requires prepared Linux Docker image")
    def test_container_can_write_only_to_its_scratch_and_has_no_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "candidate"
            (stage / "seatclaim").mkdir(parents=True)
            (stage / "seatclaim/db.py").write_text(
                "import os, socket\n"
                "from pathlib import Path\n"
                "def initialize(path):\n"
                "    path.write_text('scratch works')\n"
                "def init_workshop(*args): return None\n"
                "def reserve(*args): return 409, '{}'\n"
                "def workshop(path, _room):\n"
                "    return {'scratch': path.read_text(), 'uid': os.getuid(),\n"
                "            'source_writable': os.access(__file__, os.W_OK),\n"
                "            'network': sorted(name for _, name in socket.if_nameindex()),\n"
                "            'host_marker_visible': Path('/candidate/host-marker').exists(),\n"
                "            'host_env_visible': 'SEATCLAIM_DOCKER_TEST' in os.environ}\n"
            )
            (stage.parent / "host-marker").touch()
            worker = Path(__file__).with_name("candidate_worker.py")
            (stage / worker.name).write_bytes(worker.read_bytes())
            with start(stage, trusted_local=False) as candidate:
                candidate.initialize(self.path)
                self.assertEqual(candidate.workshop(self.path, "room"), {
                    "scratch": "scratch works", "uid": 65534, "source_writable": False,
                    "network": ["lo"], "host_marker_visible": False, "host_env_visible": False,
                })


if __name__ == "__main__":
    unittest.main()
