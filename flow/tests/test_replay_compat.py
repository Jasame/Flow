"""Answers that arrive late, twice or from an older page: what a weak connection does to 单词复习 (/api/next/review).

The page queues an answer while offline and sends it later (OUTBOX, 01-audio-offline.js); a reply can be lost after the
server saved the answer, and a queue written by an older page has fewer fields. Progress steps and 理解 answers have
their own replay tests (test_next.py); two tabs syncing is in test_progress.py."""
import datetime, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, vocab_service as vs  # noqa: E402

DAY = 86400


class ReviewReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'r.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h'))
        self.c.commit()
        self.midnight = datetime.datetime(2026, 12, 14, tzinfo=nx.TZ).timestamp()
        self.now = self.midnight + 10 * 3600
        self.clock = patch('time.time', lambda: self.now); self.clock.start()

    def tearDown(self):
        self.clock.stop(); self.c.close(); self.p.stop(); self.tmp.cleanup()

    def card(self, text):
        return nx.save_card(self.c, 1, {'text': text})[0]['card']['id']

    def send(self, cid, **body):
        return nx.post(self.c, 1, '/api/next/review', {'id': cid, 'rating': 'good', **body})

    def last(self, cid):
        return self.c.execute('SELECT last FROM next_cards WHERE id=?', (cid,)).fetchone()[0]

    def rows(self):
        return self.c.execute('SELECT COUNT(*) FROM next_reviews').fetchone()[0]

    def test_an_offline_answer_keeps_its_time_for_seven_days_only(self):  # the listening window since #892 (relisten_service.LATE_DAYS)
        # (word, when the page says it was answered, when the server books it)
        cases = [('serendipity', self.now - 7 * DAY + 60, self.now - 7 * DAY + 60),
                 ('gather', self.now - 3 * DAY - 60, self.now - 3 * DAY - 60),  # past the old 3 days: its own time now
                 ('commute', self.now - 7 * DAY - 60, self.now),   # too old: booked as answered on arrival
                 ('deadline', self.now + 30, self.now),            # a slightly fast phone clock: never in the future
                 ('decision', self.now + 3600, self.now)]          # a wrong clock: ignored
        for word, at, booked in cases:
            with self.subTest(word=word):
                cid = self.card(word)
                self.assertEqual(self.send(cid, at=int(at), operation_id='op-' + word)[1], 200)
                self.assertEqual(self.last(cid), booked)

    def test_an_answer_older_than_the_one_already_saved_does_not_move_the_card_back(self):
        cid = self.card('serendipity')
        self.assertEqual(self.send(cid, at=int(self.now - 3600), operation_id='newer')[1], 200)
        self.assertEqual(self.send(cid, at=int(self.now - 7200), operation_id='older')[1], 200)
        self.assertEqual(self.last(cid), self.now)

    def test_a_lost_reply_resent_after_midnight_is_not_a_second_review(self):
        cid = self.card('serendipity')
        body = {'at': int(self.midnight - 60), 'operation_id': 'late-night'}
        self.now = self.midnight - 59
        first, status = self.send(cid, **body)
        self.assertEqual((status, first['replayed']), (200, False))
        booked = self.last(cid)
        self.now = self.midnight + 3600
        again, status = self.send(cid, **body)
        self.assertEqual((status, again['replayed'], again['outcome']), (200, True, first['outcome']))
        self.assertEqual((self.last(cid), self.rows()), (booked, 1))

    def test_a_queue_written_by_an_older_page_is_still_accepted(self):
        # before 2026-12-12 the page sent no operation_id, and before that no mode or ms either
        for word, extra in (('serendipity', {}), ('commute', {'at': int(self.now - 600)})):
            with self.subTest(extra=extra):
                cid = self.card(word)
                result, status = self.send(cid, **extra)
                self.assertEqual((status, result['replayed']), (200, False))
        self.assertEqual(self.rows(), 2)


if __name__ == '__main__':
    unittest.main()
