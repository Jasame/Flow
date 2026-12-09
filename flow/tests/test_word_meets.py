"""单词一根线: words met outside the cards (vocab_service.encounter, due_for_encounter, words_check; next_meets)."""
import datetime, json, os, sqlite3, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, vocab_service as vs

NOW = datetime.datetime(2026, 12, 1, 15, 0, tzinfo=nx.TZ).timestamp()
DAY = 86400
LESSON = 'pt-1-20261201'


class Fixture(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'FLOW_CHANNEL': 'beta', 'FLOW_ENCOUNTER_LISTEN': ''}); self.env.start()
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'v.db'); self.p.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other'): self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()
        self.n = 0

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup(); self.env.stop()

    def card(self, uid=1, state='review', interval=3, ago=3, due=-3600, kind='word', known=0, stability=3.0):
        self.n += 1
        text = 'word%c' % (96 + self.n)
        return self.c.execute('INSERT INTO next_cards(user_id,text,norm,meaning,context,pack,kind,created,due,state,stability,difficulty,last,interval,source,known)'
                              ' VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                              (uid, text, text, 'n. 东西；v. 做', '', '', kind, NOW - 30 * DAY, NOW + due, state, stability, 5.0,
                               NOW - ago * DAY, interval, 'saved', known)).lastrowid

    def row(self, cid):
        return dict(self.c.execute('SELECT * FROM next_cards WHERE id=?', (cid,)).fetchone())

    def lesson(self, cards, uid=1, lid=LESSON, plays=2):
        self.c.execute('INSERT INTO next_listen_texts(id,user_id,day,words,created) VALUES(?,?,?,?,?)',
                       (lid, uid, '2026-12-01', json.dumps([{'card': x, 'count': 3} for x in cards]), NOW))
        for x in cards:
            self.c.execute('INSERT INTO next_heard(user_id,day,lesson,kind,ref,word,count,seconds,created) VALUES(?,?,?,?,?,?,?,?,?)',
                           (uid, '2026-12-01', lid, 'words', str(x), 'w', plays, 4, NOW - 600))
        self.c.commit()


class DueTests(Fixture):
    def test_only_word_cards_due_today_on_time_and_not_moved_today(self):
        ok = self.card()
        self.card(due=+2 * DAY)                      # not due
        self.card(ago=10)                            # late: 10 days on a 3-day interval
        self.card(state='learning')                  # not in review
        self.card(kind='phrase')                     # not a word
        self.card(known=1)
        moved = self.card(); self.c.execute('UPDATE next_cards SET last=? WHERE id=?', (vs._day_start(NOW) + 60, moved))
        self.card(uid=2)
        self.assertEqual([w['card'] for w in vs.due_for_encounter(self.c, 1, now=NOW)], [ok])

    def test_lowest_recall_first_and_at_most_n(self):
        a = self.card(stability=10.0); b = self.card(stability=2.0); self.card(stability=5.0)
        got = vs.due_for_encounter(self.c, 1, n=2, now=NOW)
        self.assertEqual(len(got), 2); self.assertEqual(got[0]['card'], b); self.assertNotIn(a, [w['card'] for w in got])
        self.assertEqual(set(got[0]), {'card', 'text', 'meaning', 'kind'})


class EncounterTests(Fixture):
    def test_heard_ok_is_hard_with_difficulty_kept_and_noted(self):
        cid = self.card(); before = self.row(cid)
        self.assertEqual(vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='lesson:x'), {'event': 'heard_ok', 'changed': True})
        after = self.row(cid)
        self.assertEqual(after['difficulty'], before['difficulty']); self.assertGreater(after['due'], NOW + DAY)
        r = self.c.execute('SELECT rating, mode FROM next_reviews WHERE card=?', (cid,)).fetchone()
        self.assertEqual(tuple(r), ('heard', 'listening'))
        m = self.c.execute('SELECT counted, prior FROM next_meets WHERE card=?', (cid,)).fetchone()
        self.assertEqual(m[0], 1); self.assertEqual(json.loads(m[1])['due'], before['due'])

    def test_same_src_twice_counts_once(self):
        cid = self.card()
        vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='lesson:x')
        self.assertEqual(vs.encounter(self.c, 1, cid, 'heard_ok', NOW + 5, src='lesson:x')['changed'], False)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_meets').fetchone()[0], 1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_reviews').fetchone()[0], 1)

    def test_once_a_day_and_not_twice_running_from_listening(self):
        cid = self.card()
        vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='lesson:a')
        self.assertFalse(vs.encounter(self.c, 1, cid, 'heard_ok', NOW + 60, src='lesson:b')['changed'])  # moved today
        self.c.execute('UPDATE next_cards SET due=? WHERE id=?', (NOW + DAY, cid)); self.c.commit()
        later = NOW + DAY + 3600
        self.assertFalse(vs.encounter(self.c, 1, cid, 'heard_ok', later, src='lesson:c')['changed'])  # the last one was listening
        self.assertTrue(vs.encounter(self.c, 1, cid, 'used', later, src='job:1')['changed'])  # a dialogue still counts

    def test_not_due_late_or_log_mode_only_noted(self):
        for kw in ({'due': 2 * DAY}, {'ago': 10}):
            cid = self.card(**kw); before = self.row(cid)
            self.assertFalse(vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='s')['changed']); self.assertEqual(self.row(cid), before)
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            cid = self.card(); self.assertFalse(vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='s')['changed'])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_reviews').fetchone()[0], 0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_meets WHERE counted=0').fetchone()[0], 3)

    def test_misheard_only_moves_due_and_takes_back_todays_scoring(self):
        cid = self.card(due=+2 * DAY); before = self.row(cid)
        vs.encounter(self.c, 1, cid, 'misheard', NOW, src='s')
        after = self.row(cid); self.assertEqual(after['due'], NOW)
        self.assertEqual({k: after[k] for k in after if k != 'due'}, {k: before[k] for k in before if k != 'due'})
        cid = self.card(); before = self.row(cid)
        vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='a')
        vs.encounter(self.c, 1, cid, 'misheard', NOW + 60, src='b')
        after = self.row(cid)
        self.assertEqual({k: after[k] for k in vs.UNDO_FIELDS if k != 'due'}, {k: before[k] for k in vs.UNDO_FIELDS if k != 'due'})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_reviews WHERE card=?', (cid,)).fetchone()[0], 0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_meets WHERE card=? AND counted=1', (cid,)).fetchone()[0], 0)

    def test_other_learners_card_and_bad_event(self):
        cid = self.card(uid=2)
        self.assertIsNone(vs.encounter(self.c, 1, cid, 'heard_ok', NOW)); self.assertIsNone(vs.encounter(self.c, 2, cid, 'hacked', NOW))

    def test_listening_credit_is_not_a_card_review(self):
        cid = self.card()
        vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='s')
        self.assertEqual(vs._answers_today(self.c, 1, NOW), 0)
        self.assertEqual(vs.counts(self.c, 1, NOW)['done_today'], 0)

    def test_undo_of_a_later_card_review_stays_consistent(self):
        cid = self.card()
        vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='s')
        with patch.object(vs.time, 'time', return_value=NOW + DAY * 30):
            self.c.execute('UPDATE next_cards SET due=? WHERE id=?', (NOW, cid)); self.c.commit()
            vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})
            self.assertEqual(vs.undo(self.c, 1, {'id': cid})[1], 200)
        self.assertEqual(self.c.execute("SELECT rating FROM next_reviews WHERE card=?", (cid,)).fetchall()[0][0], 'heard')


class ReviewFixTests(Fixture):
    def test_a_card_answer_today_takes_back_the_listening_scoring_first(self):
        cid = self.card(); before = self.row(cid)
        vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='s')
        with patch.object(vs.time, 'time', return_value=NOW + 600):
            self.assertEqual(vs.rate(self.c, 1, {'id': cid, 'rating': 'again', 'at': NOW - 3600})[1], 200)
        ratings = [r[0] for r in self.c.execute('SELECT rating FROM next_reviews WHERE card=? ORDER BY id', (cid,))]
        self.assertEqual(ratings, ['again'])
        self.assertEqual(self.c.execute('SELECT counted FROM next_meets WHERE card=?', (cid,)).fetchone()[0], 0)
        want = vs.fsrs.review(dict(before), 'again', NOW - 3600, 0.9)
        self.assertEqual(self.row(cid)['stability'], want['stability'])  # from the state before listening, at the answer's time

    def test_take_back_does_not_undo_a_later_card_answer(self):
        cid = self.card()
        vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='a')
        with patch.object(vs.time, 'time', return_value=NOW + 600):
            vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})
        after = self.row(cid)
        vs.encounter(self.c, 1, cid, 'misheard', NOW + 1200, src='b')
        self.assertEqual(self.row(cid)['stability'], after['stability'])

    def test_no_second_listening_move_in_a_row_after_the_notes_are_pruned(self):
        cid = self.card()
        vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='a')
        self.c.execute('DELETE FROM next_meets'); self.c.execute('UPDATE next_cards SET due=? WHERE id=?', (NOW + DAY, cid)); self.c.commit()
        self.assertFalse(vs.encounter(self.c, 1, cid, 'heard_ok', NOW + DAY + 3600, src='b')['changed'])

    def test_an_old_lesson_or_old_plays_do_not_count(self):
        a = self.card(); self.lesson([a], lid='pt-1-20261125')
        self.c.execute("UPDATE next_listen_texts SET day='2026-11-25'"); self.c.commit()
        self.assertEqual(vs.words_check(self.c, 1, {'lesson': 'pt-1-20261125', 'ok': [a]}, now=NOW)[1], 409)
        b = self.card(); self.lesson([b])
        self.c.execute("UPDATE next_heard SET day='2026-11-30' WHERE lesson=?", (LESSON,)); self.c.commit()
        out = vs.words_check(self.c, 1, {'lesson': LESSON, 'ok': [b]}, now=NOW)[0]
        self.assertEqual(out['words'][0]['event'], 'heard_seen')

    def test_clearing_listening_records_drops_the_texts_notes(self):
        a = self.card(); self.lesson([a])
        vs.words_check(self.c, 1, {'lesson': LESSON, 'ok': [a]}, now=NOW)
        vs.encounter(self.c, 1, a, 'used', NOW, src='job:1')
        __import__('relisten_service').heard_clear(self.c, 1)
        self.assertEqual([r[0] for r in self.c.execute('SELECT event FROM next_meets')], ['used'])

    def test_heard_rows_are_not_counted_as_reviews_in_the_week(self):
        cid = self.card(); vs.encounter(self.c, 1, cid, 'heard_ok', NOW, src='s')
        for f in ('next_service.py', 'growth_report.py', 'console_data.py', 'flow_admin.py'):
            src = (Path(__file__).resolve().parents[1] / f).read_text()
            self.assertIn('CARD_REVIEW', src, f)


class NoMeetsTests(Fixture):
    def test_a_learner_without_meets_keeps_the_same_schedule(self):
        cid = self.card(); before = self.row(cid)
        want = vs.fsrs.review(dict(before), 'good', NOW, 0.9)
        with patch.object(vs.time, 'time', return_value=NOW):
            vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})
        after = self.row(cid)
        self.assertEqual((after['stability'], after['difficulty']), (want['stability'], want['difficulty']))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_meets').fetchone()[0], 0)
        self.assertEqual(vs._answers_today(self.c, 1, NOW), 1)


class WordsCheckTests(Fixture):
    def test_ok_missed_and_untouched(self):
        a, b, d = self.card(), self.card(due=+2 * DAY), self.card()
        self.lesson([a, b, d])
        out, code = vs.words_check(self.c, 1, {'lesson': LESSON, 'ok': [a], 'missed': [b]}, now=NOW)
        self.assertEqual(code, 200)
        got = {w['card']: (w['event'], w['changed']) for w in out['words']}
        self.assertEqual(got, {a: ('heard_ok', True), b: ('misheard', False), d: ('heard_seen', False)})
        self.assertEqual(self.row(b)['due'], NOW)
        again = vs.words_check(self.c, 1, {'lesson': LESSON, 'ok': [a], 'missed': [b]}, now=NOW + 5)[0]
        self.assertFalse(any(w['changed'] for w in again['words']))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_meets').fetchone()[0], 3)

    def test_too_few_plays_is_only_seen_and_foreign_cards_ignored(self):
        a = self.card(); stranger = self.card()
        self.lesson([a], plays=1)
        out = vs.words_check(self.c, 1, {'lesson': LESSON, 'ok': [a, stranger], 'missed': []}, now=NOW)[0]
        self.assertEqual([(w['card'], w['event']) for w in out['words']], [(a, 'heard_seen')])

    def test_not_this_learners_lesson_or_bad_body(self):
        a = self.card(uid=2); self.lesson([a], uid=2)
        self.assertEqual(vs.words_check(self.c, 1, {'lesson': LESSON, 'ok': [a]}, now=NOW)[1], 404)
        for bad in ({}, {'lesson': 'x'}, {'lesson': LESSON, 'ok': 'a'}, {'lesson': LESSON, 'ok': [True]}, {'lesson': LESSON, 'missed': list(range(1, 60))}):
            self.assertEqual(vs.words_check(self.c, 1, bad, now=NOW)[1], 400, bad)

    def test_route_is_wired(self):
        src = (Path(__file__).resolve().parents[1] / 'next_service.py').read_text()
        self.assertIn("'/api/next/listen/words-check'", src)


class DeleteTests(Fixture):
    def test_deleting_a_card_or_the_lesson_drops_its_meets(self):
        a, b = self.card(), self.card(); self.lesson([a, b])
        vs.words_check(self.c, 1, {'lesson': LESSON, 'ok': [a, b]}, now=NOW)
        nx.delete_card(self.c, 1, {'id': a})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_meets WHERE card=?', (a,)).fetchone()[0], 0)
        self.c.execute('DELETE FROM next_listen_texts WHERE id=?', (LESSON,)); self.c.commit()
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_meets').fetchone()[0], 0)

    def test_delete_card_without_foreign_keys(self):
        a = self.card(); self.lesson([a])
        vs.words_check(self.c, 1, {'lesson': LESSON, 'ok': [a]}, now=NOW)
        c = sqlite3.connect(app.DB); c.row_factory = sqlite3.Row  # foreign keys off
        nx.delete_card(c, 1, {'id': a})
        self.assertEqual(c.execute('SELECT COUNT(*) FROM next_meets').fetchone()[0], 0); c.close()

    def test_prune_after_180_days(self):
        a = self.card(); vs.encounter(self.c, 1, a, 'heard_seen', NOW - 181 * DAY, src='old')
        vs.encounter(self.c, 1, a, 'heard_seen', NOW, src='new')
        self.assertEqual(vs.meets_prune(self.c, NOW), 1)

    def test_account_guide_lists_the_tables(self):
        import account_data
        src = Path(account_data.__file__).read_text()
        self.assertIn("'next_meets':", src); self.assertIn("'next_listen_texts':", src)


if __name__ == '__main__':
    unittest.main()
