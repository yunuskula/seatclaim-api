import tempfile
import unittest
from pathlib import Path
from seatclaim import db


class Contract(unittest.TestCase):
    def test_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.db'
            for code in ('room\n',' room','room ','a'*65,'UPPER','é'):
                with self.subTest(code=code), self.assertRaises(ValueError):
                    db.init_workshop(path,code,1)
            for size in (0,10001):
                with self.assertRaises(ValueError):
                    db.init_workshop(path,'room',size)
            for code in ('a'*64,'room-23'):
                db.init_workshop(path,code,1)
                self.assertEqual(db.workshop(path,code)['capacity'],1)


if __name__ == '__main__':
    unittest.main()
