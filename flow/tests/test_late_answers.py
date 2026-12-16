"""补交 (A0 2026-12-15, A2.md 第 7 节): a word review answered offline and synced later keeps the time it was answered for
as long as a listening report does (relisten_service.LATE_DAYS, 7 days) — one window, one study day — and FSRS gets the
real gap since the last review, so the card ends where it would have been had the page been online."""
import datetime, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, fsrs, next_service as nx, progress_service as ps, relisten_service as rs  # noqa: E402

DAY = 86400


class LateReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'late.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h'))
        self.c.commit()
        self.now = datetime.datetime(2026, 12, 14, 10, tzinfo=nx.TZ).timestamp()
        self.clock = patch('time.time', lambda: self.now); self.clock.start()

    def tearDown(self):
        self.clock.stop(); self.c.close(); self.p.stop(); self.tmp.cleanup()

    def card(self, text):
        return nx.save_card(self.c, 1, {'text': text})[0]['card']['id']

    def send(self, cid, op, **body):
        result, status = nx.post(self.c, 1, '/api/next/review', {'id': cid, 'rating': 'good', 'operation_id': op, **body})
        self.assertEqual(status, 200, result)
        return result

    def row(self, cid):
        return dict(self.c.execute('SELECT * FROM next_cards WHERE id=?', (cid,)).fetchone())

    def booked(self, cid):
        return self.c.execute('SELECT created FROM next_reviews WHERE card=? ORDER BY id DESC LIMIT 1', (cid,)).fetchone()[0]

    def test_the_window_is_the_listening_window(self):
        self.assertEqual(rs.LATE_DAYS, 7)
        for word, at, booked in (('serendipity', self.now - 7 * DAY + 60, self.now - 7 * DAY + 60),  # six days and a bit: its time
                                 ('commute', self.now - 7 * DAY - 60, self.now),                    # older than a week: on arrival
                                 ('deadline', self.now + 200, self.now),                            # a phone clock a little fast
                                 ('decision', self.now + 3600, self.now)):                          # a wrong clock
            with self.subTest(word=word):
                cid = self.card(word)
                self.send(cid, 'op-' + word, at=int(at))
                self.assertEqual((self.row(cid)['last'], self.booked(cid)), (booked, booked))
        # one constant for both: the review follows it
        with patch.object(rs, 'LATE_DAYS', 2):
            cid = self.card('gather')
            self.send(cid, 'op-gather', at=int(self.now - 3 * DAY))
            self.assertEqual(self.row(cid)['last'], self.now)

    def test_a_late_answer_is_scheduled_from_when_it_was_answered(self):
        cid = self.card('serendipity')
        t0 = self.now - 20 * DAY
        self.now = t0
        self.send(cid, 'first')                          # learnt online, 20 days ago
        self.now = t0 + 600
        self.send(cid, 'second')                         # its 10-minute step: now in review
        before = self.row(cid)
        self.assertEqual(before['state'], 'review')
        at = t0 + 14 * DAY                               # answered offline six days ago ...
        self.now = t0 + 20 * DAY                         # ... and synced today
        self.send(cid, 'offline', at=int(at))
        after = self.row(cid)
        online = fsrs.review(before, 'good', at, rnd=None)
        self.assertEqual((after['last'], after['state']), (at, 'review'))
        self.assertAlmostEqual(after['stability'], online['stability'])
        self.assertAlmostEqual(after['difficulty'], online['difficulty'])
        gap = (after['due'] - at) / DAY
        self.assertTrue(gap >= 1 and gap == int(gap), gap)   # whole days from when it was answered (spread a little)
        # booked on arrival the gap would read six days longer, and the card would come back later than it should
        arrival = fsrs.review(before, 'good', self.now, rnd=None)
        self.assertGreater(arrival['stability'], online['stability'])
        rev = self.c.execute('SELECT created, elapsed FROM next_reviews WHERE card=? ORDER BY id DESC LIMIT 1', (cid,)).fetchone()
        self.assertEqual(rev[0], at)
        self.assertAlmostEqual(rev[1], (at - before['last']) / DAY)

    def test_the_study_day_is_the_day_it_was_answered(self):
        cid = self.card('serendipity')
        at = self.now - 2 * DAY
        self.send(cid, 'two-days-ago', at=int(at))
        days = ps.study_days(self.c, 1, self.now - 7 * DAY)
        self.assertIn(datetime.datetime.fromtimestamp(at, nx.TZ).date(), days)
        self.assertNotIn(datetime.datetime.fromtimestamp(self.now, nx.TZ).date(), days)  # not today: nothing else was done

    def test_a_phone_whose_clock_is_wrong_is_booked_by_how_long_it_waited(self):
        # at and sent are both by the phone's clock; only the time between them is used (next_service._answered_at)
        for word, clock, waited in (('serendipity', -DAY, 1), ('commute', DAY, 1),          # a day slow, a day fast: online
                                    ('deadline', -DAY, 3 * DAY), ('decision', DAY, 3 * DAY),  # ... and offline for three days
                                    ('gather', -30 * DAY, 1)):                                # a month slow: not late either
            with self.subTest(word=word, clock=clock / DAY, waited=waited):
                cid = self.card(word)
                self.send(cid, 'op-' + word, at=int(self.now + clock - waited), sent=self.now + clock)
                self.assertEqual((self.row(cid)['last'], self.booked(cid)), (self.now - waited, self.now - waited))
        cid = self.card('borrow')  # waited longer than the window: on arrival, whatever the clock says
        self.send(cid, 'op-borrow', at=int(self.now - 2 * DAY - 8 * DAY), sent=self.now - 2 * DAY)
        self.assertEqual(self.row(cid)['last'], self.now)

    def test_the_same_answer_sent_again_is_one_whenever_it_is_sent(self):
        cid = self.card('serendipity')
        self.send(cid, 'same', at=int(self.now - DAY), sent=self.now - DAY + 2)
        before = self.row(cid)
        self.now += 60  # the reply was lost: the page sends it again and says when
        self.assertTrue(self.send(cid, 'same', at=int(self.now - 60 - DAY), sent=self.now - DAY)['replayed'])
        self.assertEqual(self.row(cid), before)

    def test_an_answer_older_than_the_cards_last_review_is_booked_on_arrival(self):
        cid = self.card('serendipity')
        self.send(cid, 'newer', at=int(self.now - 3600))
        self.send(cid, 'older', at=int(self.now - 2 * DAY))   # another device answered it since: its time is not trusted
        self.assertEqual(self.row(cid)['last'], self.now)


if __name__ == '__main__':
    unittest.main()
