"""P01 听的三种记录: a step the page reports done (next_progress) is the learner's own say-so; what was actually played
(next_heard, 随身听) and an answer to a listening question (skill 'listening', 先盲听) are recorded apart. An older
page that only posts {pack, step: 'listen'} keeps working and writes neither of the other two."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_relisten import Db, PID, app, nx  # noqa: E402  (test_relisten puts flow/ on the path)


class ListenEvidenceTests(Db):
    def count(self, c, table):
        return c.execute(f'SELECT COUNT(*) FROM {table} WHERE user_id=?', (self.uid,)).fetchone()[0]

    def test_an_older_page_reporting_the_step_still_works_and_is_no_listening_evidence(self):
        with app.db() as c:
            before = self.count(c, 'next_heard'), self.count(c, 'next_skill_events')
            body, status = nx.post(c, self.uid, '/api/next/progress', {'pack': PID, 'step': 'listen'})  # no `at`, nothing else
            c.commit()
            self.assertEqual(status, 200, body)
            self.assertTrue(c.execute("SELECT 1 FROM next_progress WHERE user_id=? AND pack=? AND step='listen'", (self.uid, PID)).fetchone())
            self.assertEqual((self.count(c, 'next_heard'), self.count(c, 'next_skill_events')), before)


if __name__ == '__main__':
    unittest.main()
