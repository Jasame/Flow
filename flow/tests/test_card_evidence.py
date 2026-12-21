"""G1's learning-evidence contract, batch 3 (B2; handoff-1215/G1-events.md §2–4, G1-rules.md §1–2, B6's note §8 item 11):
a word card's answer in learning_events (self for the learner's own rating, rule for a checked spelling), its family
cf:<norm>:<mode>, the round given (issued), the answer shown (revealed), first / seen_answer from item_ledger, the help on
its front, 撤销 taking it back — on the 内测版 only, and nothing a learner sees changes."""
import sqlite3, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, card_evidence as ce, next_service as nx, vocab_service as vs  # noqa: E402
import class_service, growth_report, history_service, progress_service as ps  # noqa: E402

DAY = 86400


class CardEvidenceTests(unittest.TestCase):
    beta = True

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'e.db'); self.p.start()
        self.b = patch.object(nx, 'phase1', lambda: self.beta); self.b.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h'))
        self.c.commit()

    def tearDown(self):
        self.c.close(); self.b.stop(); self.p.stop(); self.tmp.cleanup()

    def card(self, text, **state):
        cid = nx.save_card(self.c, 1, {'text': text})[0]['card']['id']
        sets = {'due': 0, **state}
        self.c.execute('UPDATE next_cards SET ' + ', '.join(f'{k}=?' for k in sets) + ' WHERE id=?', (*sets.values(), cid))
        self.c.commit()
        return cid

    def rate(self, cid, rating, **body):
        out, status = vs.rate(self.c, 1, {'id': cid, 'rating': rating, **body})
        self.assertEqual(status, 200, out)
        return out

    def rows(self, cid):
        return [dict(r) for r in self.c.execute('SELECT * FROM learning_events WHERE user_id=1 AND node=? ORDER BY id', (f'card:{cid}',))]

    def ledger(self, fam):
        r = self.c.execute('SELECT * FROM item_ledger WHERE user_id=1 AND family=?', (fam,)).fetchone()
        return dict(r) if r else None

    def test_a_self_rated_card_is_self_its_family_by_mode_first_then_seen(self):
        cid = self.card('commute')
        self.rate(cid, 'good', mode='recognize', ms=2100, operation_id='op-1')
        [r] = self.rows(cid)
        self.assertEqual((r['evaluator'], r['format'], r['channel'], r['family'], r['item'], r['kind']),
                         ('self', 'recognize', 'tap', 'cf:commute:recognize', f'card:{cid}', 'card'))
        self.assertEqual((r['correct'], r['support'], r['first'], r['seen_answer'], r['ms']), (1, 0, 1, 0, 2100))
        self.assertIsNone(r['assisted'])  # the old meaning until the owner decides (evidence_rules.ASSISTED_FROM_SUPPORT)
        led = self.ledger('cf:commute:recognize')
        self.assertEqual((led['first_attempt'], led['first_revealed']), (r['created'], r['created']))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM item_exposures WHERE event='revealed' AND item=?", (f'card:{cid}',)).fetchone()[0], 1)
        with patch('time.time', lambda: r['created'] + 120):
            self.c.execute('UPDATE next_cards SET due=0 WHERE id=?', (cid,)); self.c.commit()
            self.rate(cid, 'hard', mode='recognize', operation_id='op-2')
        second = self.rows(cid)[1]
        self.assertEqual((second['first'], second['seen_answer'], second['correct']), (0, 1, None))  # a self 模糊 is neither
        # recalling it is another family: what recognising showed does not make it an old question there
        self.c.execute('UPDATE next_cards SET due=0 WHERE id=?', (cid,)); self.c.commit()
        with patch('time.time', lambda: r['created'] + 240):
            self.rate(cid, 'again', mode='recall', operation_id='op-3')
        third = self.rows(cid)[2]
        self.assertEqual((third['family'], third['first'], third['seen_answer'], third['correct'], third['support']),
                         ('cf:commute:recall', 1, 0, 0, 1))  # a word's recall front shows its first letter: a cue

    def test_a_spelling_is_rule_checked_and_a_misspelling_is_wrong_but_hard(self):
        cid = self.card('commute', state='review', stability=25.0, difficulty=5.0, last=time.time() - 25 * DAY)
        out = self.rate(cid, 'hard', mode='spell', operation_id='sp-1')  # written but wrong (spellRating, 60-review.js)
        [r] = self.rows(cid)
        self.assertEqual((r['evaluator'], r['format'], r['channel'], r['correct'], r['support']), ('rule', 'spell', 'type', 0, 0))
        self.assertGreater(out['card']['stability'], 10)  # hard, not again: S does not fall to about 2 days

    def test_a_phrase_recall_has_no_first_letter_and_the_page_can_only_raise_the_help(self):
        a, b = self.card('make the bus'), self.card('commute')
        self.rate(a, 'good', mode='recall', operation_id='p-1')
        self.rate(b, 'good', mode='recall', support=0, operation_id='p-2')   # a page saying 0 cannot lower the front's 1
        self.assertEqual((self.rows(a)[0]['support'], self.rows(b)[0]['support']), (0, 1))
        c2 = self.card('gather')
        self.rate(c2, 'good', mode='recognize', support=2, operation_id='p-3')  # it can raise it
        self.assertEqual(self.rows(c2)[0]['support'], 2)

    def test_an_older_page_leaves_what_it_did_not_say_unknown(self):
        cid = self.card('commute')
        self.rate(cid, 'good')  # no mode, ms or operation_id (a page from before 12-12)
        [r] = self.rows(cid)
        self.assertEqual((r['format'], r['channel'], r['support'], r['ms']), (None, None, None, None))
        self.assertEqual((r['family'], r['source']), ('cf:commute:recognize', f"review-row:{self.c.execute('SELECT id FROM next_reviews').fetchone()[0]}"))

    def test_a_replayed_answer_is_one_row_and_undo_takes_it_back(self):
        cid = self.card('commute')
        self.rate(cid, 'good', mode='recognize', operation_id='u-1')
        self.assertTrue(vs.rate(self.c, 1, {'id': cid, 'rating': 'good', 'mode': 'recognize', 'operation_id': 'u-1'})[0]['replayed'])
        self.assertEqual(len(self.rows(cid)), 1)
        self.assertEqual(vs.undo(self.c, 1, {'id': cid, 'operation_id': 'u-1'})[1], 200)
        self.assertEqual(self.rows(cid), [])
        led = self.ledger('cf:commute:recognize')
        self.assertIsNone(led['first_attempt'])          # as if never answered ...
        self.assertIsNotNone(led['first_revealed'])      # ... but the answer was on screen

    def answer(self, cid, mode, op):
        """Due again, answered: (first, seen_answer) of its row."""
        self.c.execute('UPDATE next_cards SET due=0 WHERE id=?', (cid,)); self.c.commit()
        self.rate(cid, 'good', mode=mode, operation_id=op)
        r = self.rows(cid)[-1]
        return r['first'], r['seen_answer']

    def test_after_all_records_are_deleted_an_answered_card_is_still_an_old_one(self):
        # 删除全部记录 empties item_ledger and keeps a word card's answers (B1, 2026-12-15)
        cid = self.card('commute')
        self.assertEqual(self.answer(cid, 'recognize', 'f-1'), (1, 0))
        self.assertEqual(history_service.delete_all(self.c, 1, {'mistakes': False})[1], 200)
        self.assertIsNone(self.ledger('cf:commute:recognize'))
        self.assertEqual(self.answer(cid, 'recognize', 'f-2'), (0, 1))
        self.assertEqual(self.answer(cid, 'spell', 'f-3'), (1, 0))  # spelling it is new still

    def test_a_card_reviewed_before_these_records_began_is_an_old_one(self):
        old, unsaid, read = self.card('gather'), self.card('fetch'), self.card('borrow')
        self.beta = False  # an older version, or the 正式版: no evidence written
        self.rate(old, 'good', mode='recognize', operation_id='g-1')
        self.rate(unsaid, 'good')  # a page that did not say how it asked: it may have been any way
        self.assertEqual(self.rows(old) + self.rows(unsaid), [])
        self.c.execute("INSERT INTO next_reviews(user_id,card,rating,created,mode) VALUES(1,?,'lookup',?,'reading')", (read, time.time() - DAY))
        self.beta = True
        self.assertEqual(self.answer(old, 'recognize', 'g-2'), (0, 1))
        self.assertEqual(self.answer(old, 'recall', 'g-3'), (1, 0))
        self.assertEqual(self.answer(unsaid, 'recall', 'g-4'), (0, 1))
        self.assertEqual(self.answer(read, 'recognize', 'g-5'), (1, 0))  # looked up while reading: no answer to the card

    def test_a_late_offline_answer_says_so(self):
        cid = self.card('commute')
        self.rate(cid, 'good', mode='recognize', operation_id='l-1', at=int(time.time() - 30 * DAY))
        self.assertEqual(__import__('json').loads(self.rows(cid)[0]['details']), {'rating': 'good', 'late': 1})
        # inside the one window (#892: relisten_service.LATE_DAYS) it has its own time, and is not late
        cid2, at = self.card('gather'), int(time.time() - 5 * DAY)
        self.rate(cid2, 'good', mode='recognize', operation_id='l-2', at=at)
        [r] = self.rows(cid2)
        self.assertEqual((r['created'], __import__('json').loads(r['details'])), (at, {'rating': 'good'}))

    def test_an_answer_another_device_has_overtaken_is_late(self):
        cid, now = self.card('commute'), time.time()
        self.rate(cid, 'good', mode='recognize', operation_id='o-1', at=int(now - 60))
        self.rate(cid, 'good', mode='recognize', operation_id='o-2', at=int(now - 2 * DAY))  # given before it, sent after
        r = self.rows(cid)[1]
        self.assertEqual(__import__('json').loads(r['details']), {'rating': 'good', 'late': 1})
        self.assertGreaterEqual(r['created'], now)

    def test_a_phone_with_a_wrong_clock(self):
        load, now = __import__('json').loads, time.time()
        with patch('time.time', lambda: now):
            for word, clock in (('commute', -2 * DAY), ('gather', 2 * DAY), ('fetch', -40 * DAY)):
                cid = self.card(word)
                self.rate(cid, 'good', mode='recognize', operation_id='w-' + word, at=int(now + clock), sent=now + clock + 0.5)
                [r] = self.rows(cid)  # answered online: just now, and not late
                self.assertLess(abs(r['created'] - now), 2, word)
                self.assertEqual((load(r['details']), r['first'], r['seen_answer']), ({'rating': 'good'}, 1, 0), word)
            cid = self.card('borrow')  # a page that does not say when it sent it, its clock ahead: no telling when, so late
            self.rate(cid, 'good', mode='recognize', operation_id='w-borrow', at=int(now + 2 * DAY))
            [r] = self.rows(cid)
            self.assertEqual((r['created'], load(r['details'])), (now, {'rating': 'good', 'late': 1}))

    def test_the_round_given_is_issued(self):
        a, b = self.card('commute'), self.card('make the bus')
        q = vs.queue(self.c, 1)
        self.assertEqual({it['id'] for it in q['items']} >= {a, b}, True)
        fams = {r[0] for r in self.c.execute("SELECT family FROM item_exposures WHERE event='issued'")}
        self.assertTrue({'cf:commute:recognize', 'cf:make the bus:recall'} <= fams, fams)
        self.assertIsNotNone(self.ledger('cf:commute:recognize')['first_issued'])

    def test_a_locked_database_does_not_hold_the_review_page_up(self):
        # Q1, 2026-12-15: the round given is written while the page is read; with another request writing, the page
        # waited the 15 seconds of app.db() and then failed. A real lock, not a patched error.
        words, other_part = self.card('commute'), self.card('make the bus')
        self.c.execute("UPDATE next_cards SET source='mistake' WHERE id=?", (other_part,)); self.c.commit()
        waits = lambda: self.c.execute('PRAGMA busy_timeout').fetchone()[0]
        issued = lambda: self.c.execute("SELECT COUNT(*) FROM item_exposures WHERE event='issued'").fetchone()[0]
        usual, writer = waits(), sqlite3.connect(app.DB, isolation_level=None)
        self.addCleanup(writer.close)
        writer.execute('BEGIN IMMEDIATE')
        for more, part, cid in ((False, 'words', words), (True, 'words', words), (False, 'other', other_part)):
            began = time.monotonic()
            self.assertIn(cid, [it['id'] for it in vs.queue(self.c, 1, more=more, part=part)['items']])
            self.assertLess(time.monotonic() - began, 10)  # not the 15 seconds; a busy test machine needs a few
            self.assertFalse(self.c.in_transaction)
        self.assertEqual((issued(), self.ledger('cf:commute:recognize')), (0, None))  # left out whole, not in part
        self.assertEqual(waits(), usual)  # an answer waits for its turn as long as before
        writer.execute('ROLLBACK')
        vs.queue(self.c, 1)
        self.assertEqual(issued(), 1)

    def test_only_a_busy_database_is_passed_over(self):
        self.card('commute')
        with patch.object(ce, '_expose', side_effect=sqlite3.OperationalError('no such table: item_exposures')):
            with self.assertRaises(sqlite3.OperationalError):
                vs.queue(self.c, 1)
        self.assertEqual(self.c.execute('PRAGMA busy_timeout').fetchone()[0], 15000)

    def test_what_a_learner_sees_does_not_change(self):
        cid = self.card('commute', state='review', stability=25.0, difficulty=5.0, last=time.time() - 25 * DAY)
        self.rate(cid, 'good', mode='spell', operation_id='s-1')  # a rule-checked, right answer
        now = time.time()
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM learning_events WHERE evaluator='rule' AND correct=1").fetchone()[0], 1)
        self.assertEqual(growth_report._figures(self.c, 1, now - DAY, now + 1)['grammar_checks'], 0)  # 月报「语法做题」
        self.assertEqual(ps._answers(self.c, 1, now - DAY, now + 1)['total'], 0)  # 这周进步「做题正确率」
        with patch('evidence_rules.ASSISTED_FROM_SUPPORT', True):  # still so once assisted follows support (support 0 here)
            self.c.execute("UPDATE learning_events SET assisted=0"); self.c.commit()
            self.assertEqual(ps._answers(self.c, 1, now - DAY, now + 1)['total'], 0)

    def test_the_console_counts_a_review_once(self):  # Q1's review of #915: [steps, reviews, other, 听过]
        import console_data
        cid = self.card('commute')
        for k in range(3):
            self.rate(cid, 'good', mode='recognize', operation_id=f'a-{k}')
        self.assertEqual(len(self.rows(cid)), 3)
        [cells] = console_data.activity(self.c, 1, time.time() - DAY).values()
        self.assertEqual(list(cells.values()), [[0, 3, 0, 0]])

    def test_a_teacher_view_of_wrong_points_never_lists_a_card(self):  # B6's note §8 item 11
        cid = self.card('commute', state='review', stability=25.0, difficulty=5.0, last=time.time() - 25 * DAY)
        self.rate(cid, 'again', mode='spell', operation_id='t-1')
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM learning_events WHERE correct=0 AND node=?', (f'card:{cid}',)).fetchone()[0], 1)
        self.assertEqual(class_service._points(self.c, [(1, 0)], time.time()), [])


class NotOnTheMainSite(CardEvidenceTests):
    beta = False

    def test_nothing_is_written(self):
        cid = self.card('commute')
        vs.queue(self.c, 1)
        self.rate(cid, 'good', mode='recognize', operation_id='m-1')
        self.assertEqual(self.rows(cid), [])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM item_exposures').fetchone()[0], 0)

    # the beta's cases do not apply here
    test_a_self_rated_card_is_self_its_family_by_mode_first_then_seen = None
    test_a_spelling_is_rule_checked_and_a_misspelling_is_wrong_but_hard = None
    test_a_phrase_recall_has_no_first_letter_and_the_page_can_only_raise_the_help = None
    test_an_older_page_leaves_what_it_did_not_say_unknown = None
    test_a_replayed_answer_is_one_row_and_undo_takes_it_back = None
    test_after_all_records_are_deleted_an_answered_card_is_still_an_old_one = None
    test_an_answer_another_device_has_overtaken_is_late = None
    test_a_phone_with_a_wrong_clock = None
    test_a_card_reviewed_before_these_records_began_is_an_old_one = None
    test_a_late_offline_answer_says_so = None
    test_the_round_given_is_issued = None
    test_a_locked_database_does_not_hold_the_review_page_up = None
    test_only_a_busy_database_is_passed_over = None
    test_what_a_learner_sees_does_not_change = None
    test_a_teacher_view_of_wrong_points_never_lists_a_card = None
    test_the_console_counts_a_review_once = None


if __name__ == '__main__':
    unittest.main()
