"""G1 batch 4: a listening or speaking answer is learning evidence (event_service.attempt) on a 'u:' node, and no page a
learner sees changes for it."""
import json, sys, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_relisten import DAY, Db, PID, app, nx  # noqa: E402  (test_relisten puts flow/ on the path)

import event_service as ev  # noqa: E402
import progress_service as ps  # noqa: E402


class AttemptTests(Db):
    def setUp(self):
        super().setUp()
        self.c = app.db()
        self.addCleanup(self.c.close)
        p = patch.object(nx, 'phase1', lambda: True)
        p.start()
        self.addCleanup(p.stop)
        self.p = json.loads(nx._pack_row(self.c, self.uid, PID)['content'])
        self.i = nx.listen_questions(self.p)[0]

    def rows(self, table='learning_events'):
        return [dict(r) for r in self.c.execute(f'SELECT * FROM {table} WHERE user_id=? ORDER BY id', (self.uid,))]

    def answer(self, **more):
        body = {'pack': PID, 'index': self.i, 'choice': self.p['questions'][self.i]['answer'], **more}
        out, status = nx.listen_check(self.c, self.uid, body)
        self.assertEqual(status, 200, out)

    def test_one_operation_is_one_answer_and_a_second_is_not_first(self):
        self.answer(operation_id='lc-one-aaaaaaaa', support=0)
        self.answer(operation_id='lc-one-aaaaaaaa', support=0)
        self.answer(operation_id='lc-two-bbbbbbbb', support=2)
        a, b = self.rows()
        self.assertEqual((a['node'], a['correct'], a['support'], a['first'], a['seen_answer'], a['format'], a['channel']),
                         ('u:listen:' + PID, 1, 0, 1, 0, 'choice', 'tap'))
        self.assertEqual((b['support'], b['first'], b['seen_answer'], b['family']), (2, 0, 1, a['family']))
        self.assertTrue(a['family'].startswith('rf:'), a['family'])  # the same question in 阅读 is then an old one

    def test_an_answer_already_given_away_counts_as_helped(self):
        self.answer(operation_id='lc-one-aaaaaaaa', support=0)
        self.answer(operation_id='lc-two-bbbbbbbb', support=0)
        self.answer(operation_id='lc-three-cccccc')
        self.assertEqual([r['assisted'] for r in self.rows()], [0, 1, 1])

    def test_an_older_page_says_nothing_about_help(self):
        self.answer()
        self.assertEqual([(r['support'], r['assisted'], r['ms']) for r in self.rows()], [(None, None, None)])

    def test_the_stable_site_writes_nothing(self):
        with patch.object(nx, 'phase1', lambda: False):
            self.answer(support=0)
        self.assertEqual(self.rows(), [])

    def test_no_number_a_learner_sees_moves(self):
        def seen():
            report = ev.report(self.c, self.uid)
            return report, ps.study_days(self.c, self.uid), ps._answers(self.c, self.uid, 0, self.now + DAY)
        before = seen()
        ev.attempt(self.c, self.uid, 'u:listen:x', 's1', 'gist', 'lq:x:0', 'lq:x:0', 'choice', 'tap', correct=True, evaluator='rule')
        ev.attempt(self.c, self.uid, 'u:heard:1', 's2', 'recall', 'lr:1:1', 'lf:1', 'choice', 'tap', correct=False, evaluator='rule')
        self.assertEqual(seen(), before)
        self.assertEqual(len(self.rows()), 2)

    def test_outcomes_keep_one_row_per_attempt_and_judge_and_go_with_the_records(self):
        import history_service as hs
        ev.outcome(self.c, self.uid, 'redo:write', 'tf:redo:7:0', 'redo:7:0:write', False, 'self')
        ev.outcome(self.c, self.uid, 'redo:write', 'tf:redo:7:0', 'redo:7:0:write', True, 'self')
        self.assertEqual([r['goal_met'] for r in self.rows('task_outcomes')], [1])
        self.answer(support=0)
        body, status = hs.delete_all(self.c, self.uid, {'mistakes': False})
        self.assertEqual(status, 200, body)
        self.assertEqual((self.rows('task_outcomes'), self.rows()), ([], []))


if __name__ == '__main__':
    unittest.main()
