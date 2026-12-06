import tempfile
import unittest
from pathlib import Path
from seatclaim import db


class Contract(unittest.TestCase):
    def test_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.db'
            db.init_workshop(path,'a',1)
            for key, guest, expected in [('key-one','p',201),('key-two','q',409)]:
                first=db.reserve(path,key,'a',guest)
                self.assertEqual(first[0],expected)
                self.assertEqual(db.reserve(path,key,'a',guest),first)
                self.assertEqual(db.reserve(path,key,'b',guest),(409,db.error('KEY_REUSED')))
                conflict = db.reserve(path, key, 'a', guest + '-other')
                self.assertEqual(conflict, (409, db.error('KEY_REUSED')))
                self.assertEqual(db.reserve(path, key, 'a', guest), first)


if __name__ == '__main__':
    unittest.main()
