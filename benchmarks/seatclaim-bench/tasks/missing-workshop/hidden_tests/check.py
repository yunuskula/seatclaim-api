import tempfile
import unittest
from pathlib import Path
from seatclaim import db


class Contract(unittest.TestCase):
    def test_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.db'
            db.initialize(path)
            self.assertEqual(db.reserve(path,'retry-key','new','a'),(404,db.error('WORKSHOP_NOT_FOUND')))
            db.init_workshop(path,'new',1)
            self.assertEqual(db.reserve(path,'retry-key','new','a')[0],201)


if __name__ == '__main__':
    unittest.main()
