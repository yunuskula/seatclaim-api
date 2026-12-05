import tempfile
import unittest
from pathlib import Path
from seatclaim import db


class Contract(unittest.TestCase):
    def test_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.db'
            import sqlite3
            db.init_workshop(path,'room',1)
            db.fail_receipt(path, True)
            with self.assertRaises(sqlite3.DatabaseError):
                db.reserve(path,'crash-key','room','guest')
            self.assertEqual(db.workshop(path,'room')['reserved'],0)
            self.assertEqual(db.receipt_count(path), 0)
            db.fail_receipt(path, False)
            first=db.reserve(path,'crash-key','room','guest')
            self.assertEqual(first[0],201)
            self.assertEqual(db.reserve(path,'crash-key','room','guest'),first)


if __name__ == '__main__':
    unittest.main()
