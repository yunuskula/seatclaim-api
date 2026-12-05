import tempfile
import unittest
from pathlib import Path
from seatclaim import db


class Contract(unittest.TestCase):
    def test_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.db'
            for room in ('alpha','beta'):
                db.init_workshop(path, room, 2)
                for guest in ('first','second'):
                    self.assertEqual(db.reserve(path, room+guest, room, guest)[0], 201)
                self.assertEqual(db.reserve(path, room+'-again', room, 'first'), (409, db.error('ALREADY_RESERVED')))


if __name__ == '__main__':
    unittest.main()
