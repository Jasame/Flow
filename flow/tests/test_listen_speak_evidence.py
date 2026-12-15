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
        shown = [(r['item'], r['family'], r['surface']) for r in self.rows('item_exposures') if r['event'] == 'revealed']
        self.assertEqual(shown, [(a['item'], a['family'], 'listen')])  # the reply shows the answer: once a day, as every item's

    def test_an_answer_already_given_away_counts_as_helped(self):
        self.answer(operation_id='lc-one-aaaaaaaa', support=0)
        self.answer(operation_id='lc-two-bbbbbbbb', support=0)
        self.answer(operation_id='lc-three-cccccc')
        self.assertEqual([r['assisted'] for r in self.rows()], [0, 1, 1])

    def test_an_answer_given_away_days_ago_is_no_help(self):
        for k, (day, support) in enumerate(((0, 0), (.5, 0), (3, 0), (6, None), (9, 2))):
            with patch('time.time', return_value=self.now + day * DAY):
                self.answer(operation_id=f'lc-days-{k}-aaaaaa', **({} if support is None else {'support': support}))
        self.assertEqual([(r['assisted'], r['seen_answer']) for r in self.rows()], [(0, 0), (1, 1), (0, 1), (None, 1), (1, 1)])

    def test_the_wording_they_heard_is_kept(self):
        import practice_service as pr
        ver = pr.rev(self.p['questions'][self.i])
        with patch.object(pr, 'flaws', return_value={PID: {str(self.i): [ver]}}):
            self.answer(support=0)
        self.answer(operation_id='lc-two-bbbbbbbb', support=0)
        self.assertEqual([json.loads(r['details']) for r in self.rows()], [{'rev': ver, 'flawed': 1}, {'rev': ver}])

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
        ev.attempt(self.c, self.uid, 'u:listen:x', 's1', 'gist', 'lq:x:0', 'lq:x:0', 'choice', 'tap', support=0, correct=True, evaluator='rule')
        ev.attempt(self.c, self.uid, 'u:heard:1', 's2', 'recall', 'lr:1:1', 'lf:1', 'choice', 'tap', correct=False, evaluator='rule')
        self.assertEqual(seen(), before)
        self.assertEqual(len(self.rows()), 2)

    def test_a_day_with_only_these_rows_is_no_study_day_for_the_teacher_or_the_console(self):
        import class_service as cs, console_data as cd
        ev.attempt(self.c, self.uid, 'u:heard:1', 's2', 'recall', 'lr:1:1', 'lf:1', 'choice', 'tap', support=0, evaluator='rule')
        self.c.execute('DELETE FROM next_reviews WHERE user_id=?', (self.uid,))
        cs.schema(self.c)
        self.c.execute("INSERT INTO classes(id,name,code,created) VALUES(1,'t','T1',0)")
        self.c.execute('INSERT INTO class_members(user_id,class_id,joined_at) VALUES(?,1,0)', (self.uid,))
        sql, args = cs._base('learning_events', 1, True)
        self.assertEqual(self.c.execute('SELECT COUNT(*) ' + sql, args).fetchone()[0], 0)
        self.assertEqual(cd.activity(self.c, self.uid).get(self.uid, {}), {})

    def test_deleting_one_record_takes_its_rows(self):
        import history_service as hs
        nx._evidence(self.c, self.uid, 'speak:' + PID, 'ai:req-1', 'retell', 'sp:retell:x', 'sf:x', 'speak', 'speech')
        ev.outcome(self.c, self.uid, 'two:x', 'tf:two:x', 'ai:req-1', True, 'ai')
        ev.outcome(self.c, self.uid, 'redo:write', 'tf:redo:41:0', 'redo:41:0:write', True, 'self')
        hs._remove(self.c, self.uid, [{'id': 41, 'request_id': 'req-1'}], [], False)
        self.assertEqual((self.rows(), self.rows('task_outcomes')), ([], []))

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
