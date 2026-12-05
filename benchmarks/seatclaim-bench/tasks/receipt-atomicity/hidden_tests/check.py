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
            with db.connect(path) as c:
                c.execute("CREATE TRIGGER stop BEFORE INSERT ON request_results BEGIN SELECT RAISE(ABORT,'stop'); END")
            with self.assertRaises(sqlite3.DatabaseError):
                db.reserve(path,'crash-key','room','guest')
            self.assertEqual(db.workshop(path,'room')['reserved'],0)
            with db.connect(path) as c:
                self.assertEqual(c.execute('SELECT COUNT(*) FROM request_results').fetchone()[0],0)
                c.execute('DROP TRIGGER stop')
            first=db.reserve(path,'crash-key','room','guest')
            self.assertEqual(first[0],201)
            self.assertEqual(db.reserve(path,'crash-key','room','guest'),first)


if __name__ == '__main__':
    unittest.main()
