import tempfile
import unittest
from pathlib import Path
from seatclaim import db


class Contract(unittest.TestCase):
    def test_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.db'
            for room, size in [('a', 1), ('b', 4)]:
                db.init_workshop(path, room, size)
                for i in range(size + 1):
                    self.assertEqual(db.workshop(path, room), dict(id=room, capacity=size, reserved=i, remaining=size-i))
                    if i < size:
                        db.reserve(path, f'fresh-{room}-{i}', room, f'user-{i}')


if __name__ == '__main__':
    unittest.main()
