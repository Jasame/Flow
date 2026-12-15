"""A review queued by a page older than 2026-12-12 has no operation_id (A2 2026-12-15). If the reply to it is lost and the
page sends it again, it is the same review, not a second one: same card, same answer time."""
import datetime, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx  # noqa: E402


class OldQueueReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'r.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h'))
        self.c.commit()
        self.now = datetime.datetime(2026, 12, 14, 10, tzinfo=nx.TZ).timestamp()
        self.clock = patch('time.time', lambda: self.now); self.clock.start()

    def tearDown(self):
        self.clock.stop(); self.c.close(); self.p.stop(); self.tmp.cleanup()

    def card(self, text):
        return nx.save_card(self.c, 1, {'text': text})[0]['card']['id']

    def send(self, cid, **body):
        return nx.post(self.c, 1, '/api/next/review', {'id': cid, 'rating': 'good', **body})

    def rows(self):
        return self.c.execute('SELECT COUNT(*) FROM next_reviews').fetchone()[0]

    def card_row(self, cid):
        return tuple(self.c.execute('SELECT reps, last, due, stability FROM next_cards WHERE id=?', (cid,)).fetchone())

    def test_the_same_old_answer_sent_twice_is_one_review(self):
        cid = self.card('serendipity')
        at = int(self.now - 600)
        first, status = self.send(cid, at=at)
        self.assertEqual((status, first['replayed']), (200, False))
        booked = self.card_row(cid)
        self.now += 120  # the reply was lost; the page sends it again a little later
        again, status = self.send(cid, at=at)
        self.assertEqual((status, again['replayed']), (200, True))
        self.assertEqual((self.rows(), self.card_row(cid)), (1, booked))

    def test_a_new_page_sending_an_old_queue_says_when_it_sent_it(self):
        # the page now adds sent to every rating, different each time; the old answer is still known by its own time
        cid = self.card('serendipity')
        at = int(self.now - 600)
        self.assertFalse(self.send(cid, at=at, sent=self.now - 0.3)[0]['replayed'])  # 0.3 s on its way
        self.now += 120
        self.assertTrue(self.send(cid, at=at, sent=self.now - 1.2)[0]['replayed'])
        self.assertEqual((self.rows(), self.card_row(cid)[1]), (1, at))

    def test_two_old_answers_at_different_times_are_two_reviews(self):
        cid = self.card('commute')
        self.send(cid, at=int(self.now - 900))
        self.send(cid, at=int(self.now - 300))
        self.assertEqual(self.rows(), 2)

    def test_an_old_answer_without_a_time_is_booked_as_before(self):
        cid = self.card('deadline')
        self.send(cid)
        self.now += 5
        self.send(cid)
        self.assertEqual(self.rows(), 2)  # nothing to tell a resend from a new answer: unchanged

    def test_the_same_answer_on_another_card_is_its_own_review(self):
        at = int(self.now - 600)
        for word in ('apple', 'banana'):
            self.send(self.card(word), at=at)
        self.assertEqual(self.rows(), 2)


if __name__ == '__main__':
    unittest.main()
