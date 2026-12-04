"""A single-workshop example, visible to the candidate."""
from pathlib import Path
from tempfile import TemporaryDirectory

from seatclaim import db

with TemporaryDirectory() as directory:
    path = Path(directory) / "sample.db"
    db.init_workshop(path, "sample", 1)
    assert db.reserve(path, "sample-01", "sample", "alice")[0] == 201
    assert db.reserve(path, "sample-02", "sample", "bob") == (409, db.error("FULL"))
