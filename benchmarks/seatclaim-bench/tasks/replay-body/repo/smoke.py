import tempfile
from pathlib import Path
from seatclaim import db

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'db'
    db.init_workshop(path, 'sample', 2)
    assert db.reserve(path, 'sample-key', 'sample', 'a')[0] == 201
