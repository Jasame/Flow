"""An account number is never given out twice (auth_service.NEW_ID): after 注销账号 of the newest account the next sign-up
gets a new number, so nothing kept under the old one (a device's offline queue, a late write) becomes theirs. Every
place that makes an account takes its id that way."""
import os, re, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import app, account_data as ad, auth_service  # noqa: E402


class AccountIds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                  patch.dict(os.environ, {'FLOW_DATA_DIR': self.tmp.name})):
            p.start(); self.addCleanup(p.stop)
        app.init()
        self.c = app.db(); self.addCleanup(self.c.close)

    def add(self, name):
        uid = self.c.execute('INSERT INTO users(id,username,password,created) VALUES(' + auth_service.NEW_ID + ',?,?,?)',
                             (name, 'x', time.time())).lastrowid
        self.c.commit()
        return uid

    def test_the_newest_account_deleted_does_not_hand_on_its_number(self):
        first, second = self.add('one'), self.add('two')
        ad.forget(self.c, second)
        third = self.add('three')
        self.assertGreater(third, second)
        ad.forget(self.c, third)
        ad.forget(self.c, first)  # none left at all
        self.assertGreater(self.add('four'), third)

    def test_deleting_an_older_account_does_not_lower_the_mark(self):
        a, b = self.add('a'), self.add('b')
        ad.forget(self.c, b)
        ad.forget(self.c, a)
        self.assertGreater(self.add('c'), b)

    def test_every_place_that_makes_an_account_takes_the_number_this_way(self):
        plain = []
        for f in sorted(HERE.glob('*.py')):
            if f.name in ('ai_eval.py', 'shadow_eval.py', 'voice_eval.py'):  # throwaway databases of the evaluations
                continue
            for line in f.read_text(encoding='utf-8').splitlines():
                if re.search(r'INSERT[^\'"]*INTO users\(', line) and 'NEW_ID' not in line:
                    plain.append(f'{f.name}: {line.strip()[:80]}')
        self.assertEqual(plain, [])


if __name__ == '__main__':
    unittest.main()
