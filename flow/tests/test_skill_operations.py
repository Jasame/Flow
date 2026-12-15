"""听力和听写得分按操作号幂等；能在服务器上复算的由服务器判分（evaluator rule），其余记为客户端自报（self）。"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_relisten import Db, PID, app, nx, sk  # noqa: E402  (test_relisten puts flow/ on the path)


class SkillOperationTests(Db):
    def setUp(self):
        super().setUp()
        self.c = app.db()
        self.addCleanup(self.c.close)

    def rows(self):
        return [tuple(r) for r in self.c.execute('SELECT kind, score, evaluator FROM next_skill_events ORDER BY id')]

    def pack(self):
        return json.loads(nx._pack_row(self.c, self.uid, PID)['content'])

    def test_listen_check_replay_is_one_row(self):
        p = self.pack()
        i = nx.listen_questions(p)[0]
        send = dict(pack=PID, index=i, choice=p['questions'][i]['answer'], operation_id='lc-1')
        first = nx.listen_check(self.c, self.uid, send)
        self.assertEqual(nx.listen_check(self.c, self.uid, send), first)
        self.assertEqual(self.rows(), [('gist', 1.0, 'rule')])
        other = (p['questions'][i]['answer'] + 1) % len(p['questions'][i]['options'])
        self.assertEqual(nx.listen_check(self.c, self.uid, {**send, 'choice': other})[1], 409)
        self.assertEqual(len(self.rows()), 1)

    def test_old_page_without_a_number_is_still_counted(self):
        p = self.pack()
        i = nx.listen_questions(p)[0]
        for _ in range(2):
            self.assertEqual(nx.listen_check(self.c, self.uid, dict(pack=PID, index=i, choice=0))[1], 200)
            self.assertEqual(sk.post_skill(self.c, self.uid, dict(kind='dictation', score=0.5, pack=PID))[1], 200)
        self.assertEqual(len(self.rows()), 4)
        self.assertEqual(self.rows()[1], ('dictation', 0.5, 'self'))

    def test_dictation_of_a_real_sentence_is_marked_here(self):
        sentence = nx.sentences(self.pack()['body'])[0]
        send = dict(kind='dictation', score=1.0, pack=PID, target=sentence, typed='', operation_id='dic-1')
        self.assertEqual(sk.post_skill(self.c, self.uid, send)[1], 200)
        self.assertEqual(sk.post_skill(self.c, self.uid, send)[1], 200)
        self.assertEqual(self.rows(), [('dictation', 0.0, 'rule')])  # the page's 1.0 is not taken
        self.assertEqual(sk.post_skill(self.c, self.uid, {**send, 'typed': sentence})[1], 409)

    def test_a_line_the_text_does_not_have_is_the_pages_report(self):
        sk.post_skill(self.c, self.uid, dict(kind='dictation', score=1.0, pack=PID, target='the', typed='the'))
        sk.post_skill(self.c, self.uid, dict(kind='discriminate', score=0.7, operation_id='dis-1'))
        self.assertEqual(self.rows(), [('dictation', 1.0, 'self'), ('discriminate', 0.7, 'self')])
        self.assertEqual(sk.post_skill(self.c, self.uid, dict(kind='discriminate', score=0.7, operation_id=7))[1], 400)


if __name__ == '__main__':
    unittest.main()
