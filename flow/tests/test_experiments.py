"""效果对比 (experiments.py): who gets a group, that switching off deletes it, how long rows are kept. The comparisons here
are made up for the test; the site has none yet."""
import os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import app, account_data as ad, experiments as ex  # noqa: E402

DAY = 86400


class Experiments(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = time.time()
        self.exp = {'start': self.now - DAY, 'end': self.now + 30 * DAY, 'arms': ('now', 'new'), 'version': 1}
        for p in (patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                  patch.dict(os.environ, {'FLOW_DATA_DIR': self.tmp.name, 'FLOW_CHANNEL': 'beta', 'FLOW_EXPERIMENT_SALT': 'test-salt'}),
                  patch.dict(ex.EXPERIMENTS, {'pictures': self.exp}, clear=True)):
            p.start(); self.addCleanup(p.stop)
        app.init()
        self.c = app.db(); self.addCleanup(self.c.close)

    def user(self, name, age='18+', role=None):
        uid = self.c.execute('INSERT INTO users(username,password,age_band,role,created) VALUES(?,?,?,?,?)',
                             (name, 'x', age, role, self.now)).lastrowid
        self.c.commit()
        return uid

    def rows(self):
        return self.c.execute('SELECT COUNT(*) FROM exp_assignments').fetchone()[0]

    def test_an_account_keeps_its_group_and_both_groups_get_people(self):
        uids = [self.user(f'u{i}') for i in range(40)]
        first = [ex.arm(self.c, u, 'pictures') for u in uids]
        self.assertEqual(set(first), {'now', 'new'})
        self.assertEqual([ex.arm(self.c, u, 'pictures') for u in uids], first)
        self.assertEqual(self.rows(), 40)

    def test_who_is_never_grouped(self):
        for uid in (None, self.user('child', 'u14'), self.user('unknown', None), self.user('teacher', role='teacher')):
            self.assertIsNone(ex.arm(self.c, uid, 'pictures'))
            self.assertIsNone(ex.state(self.c, uid))
            if uid:
                self.assertEqual(ex.set_switch(self.c, uid, {'on': False})[1], 404)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM exp_optout').fetchone()[0], 0)
        uid = self.user('adult')
        self.assertIsNone(ex.arm(self.c, uid, 'no-such'))
        self.assertIsNone(ex.arm(self.c, uid, 'pictures', self.now + 31 * DAY))  # over
        with patch.dict(os.environ, {'FLOW_EXPERIMENT_SALT': ''}):
            self.assertIsNone(ex.arm(self.c, uid, 'pictures'))
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):  # 正式版: no comparison and no switch
            self.assertIsNone(ex.arm(self.c, uid, 'pictures'))
            self.assertIsNone(ex.state(self.c, uid))
        self.assertEqual(self.rows(), 0)

    def test_switching_off_deletes_the_groups_and_stays_off_until_switched_on(self):
        uid = self.user('adult')
        self.assertTrue(ex.state(self.c, uid))
        group = ex.arm(self.c, uid, 'pictures')
        self.assertEqual(ex.set_switch(self.c, uid, {'on': False}), ({'on': False}, 200))
        self.assertEqual((self.rows(), ex.arm(self.c, uid, 'pictures'), ex.state(self.c, uid)), (0, None, False))
        ex.set_switch(self.c, uid, {'on': True})
        self.assertEqual(ex.arm(self.c, uid, 'pictures'), group)
        self.assertEqual(ex.set_switch(self.c, uid, {'on': 'no'})[1], 400)

    def test_rows_go_90_days_after_the_end_and_with_the_account(self):
        a, b = self.user('a'), self.user('b')
        ex.arm(self.c, a, 'pictures'); ex.arm(self.c, b, 'pictures')
        self.assertEqual(ex.prune(self.c, self.exp['end'] + 89 * DAY), 0)
        ad.forget(self.c, b)
        self.assertEqual(self.rows(), 1)
        self.assertEqual(ex.prune(self.c, self.exp['end'] + 90 * DAY), 1)

    def test_every_listed_comparison_has_an_end_within_92_days(self):
        import importlib
        fresh = importlib.util.module_from_spec(importlib.util.find_spec('experiments'))
        fresh.__spec__.loader.exec_module(fresh)
        for name, exp in fresh.EXPERIMENTS.items():
            self.assertTrue(0 < exp['end'] - exp['start'] <= fresh.MAX_SPAN, name)
            self.assertGreaterEqual(len(exp['arms']), 2, name)


if __name__ == '__main__':
    unittest.main()
