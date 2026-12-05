import tempfile
import unittest
from pathlib import Path
from seatclaim import db


class Contract(unittest.TestCase):
    def test_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.db'
            db.init_workshop(path,'room',4)
            db.reserve(path,'first-key','room','p')
            try:
                db.init_workshop(path,'room',4)
            except ValueError as exc:
                self.fail(f'Identical reinitialization raised {exc}')
            for new in (2,6):
                with self.assertRaises(ValueError):
                    db.init_workshop(path,'room',new)
            self.assertEqual(db.workshop(path,'room'),dict(id='room',capacity=4,reserved=1,remaining=3))


if __name__ == '__main__':
    unittest.main()
