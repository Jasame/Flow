"""复听 (relisten_service): a text learned a few days ago comes back in 今日, is heard without the words, rated by how
much was understood, and comes back after 3 days while it is hard to follow; once mostly understood it is known.
The one due most recently comes first, and a long queue keeps only the last two weeks' texts (r27)."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, skills_service as sk, relisten_service as rl  # noqa: E402

JS = (Path(app.ROOT) / 'public' / 'next.js').read_text(encoding='utf-8')
PID = 'v5-science-b2-noise-cancelling'
DAY = 86400


class Db(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                        patch.dict(os.environ, {'FLOW_COOKIE_SECURE': '0'})]
        for p in self.patches:
            p.start()
        app.init()
        with app.db() as c:
            c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('lin', 'x'))
            self.uid = c.execute("SELECT id FROM users WHERE username='lin'").fetchone()[0]
            nx.save_profile(c, self.uid, {'level': 'B2', 'goal': next(iter(nx.GOALS)), 'themes': [], 'minutes': 15})
            self.now = time.time()
            # a few words answered yesterday: an ordinary day, not the short day back after days away (r28 回归模式)
            c.execute("INSERT INTO next_reviews(user_id,card,rating,created) VALUES(?,0,'good',?)", (self.uid, self.now - DAY)); c.commit()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def studied(self, c, pack, days_ago, step='check'):
        c.execute('INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,?,?)', (self.uid, pack, step, self.now - days_ago * DAY)); c.commit()

    def heard(self, c, pack, understood, days_ago):
        c.execute('INSERT INTO next_relisten(user_id,pack,understood,created) VALUES(?,?,?,?)', (self.uid, pack, understood, self.now - days_ago * DAY)); c.commit()


class ScheduleTests(unittest.TestCase):
    def test_three_days_then_known_once_mostly_understood(self):
        t0 = 1_000_000.0
        self.assertEqual(rl.next_time(t0, []), (t0 + 3 * DAY, 0))
        self.assertEqual(rl.next_time(t0, [(2, t0 + 3 * DAY)]), (None, 1))  # 大部分: known, no 7 and 21 days any more
        self.assertEqual(rl.next_time(t0, [(3, t0 + 3 * DAY)]), (None, 1))

    def test_a_hard_listen_comes_back_in_three_days_until_understood(self):
        t0 = 1_000_000.0
        self.assertEqual(rl.next_time(t0, [(1, t0 + 3 * DAY)]), (t0 + 6 * DAY, 0))
        self.assertEqual(rl.next_time(t0, [(1, t0 + 3 * DAY), (0, t0 + 6 * DAY)]), (t0 + 9 * DAY, 0))
        self.assertEqual(rl.next_time(t0, [(1, t0 + 3 * DAY), (0, t0 + 6 * DAY), (2, t0 + 9 * DAY)]), (None, 1))


class PlanTests(Db):
    def plan(self, c):
        home = nx.home(c, self.uid)
        return {s['key']: s for s in sk.daily_path(c, self.uid, home, self.now)['steps']}

    def test_a_text_from_four_days_ago_comes_back_right_after_the_words(self):
        with app.db() as c:
            self.assertNotIn('relisten', self.plan(c))  # nothing studied yet
            self.studied(c, PID, 4)
            # 15 minutes a day leave no room for it (r28 time budget): under 还有时间的话; from 20 minutes it is 必做
            self.assertEqual(self.plan(c)['relisten']['group'], 'extra')
            c.execute('UPDATE next_profiles SET minutes=20'); c.commit()
            steps = sk.daily_path(c, self.uid, nx.home(c, self.uid), self.now)['steps']
            self.assertEqual([s['key'] for s in steps][:2], ['review', 'relisten'])
            self.assertEqual((steps[1]['group'], steps[1]['minutes']), ('must', 3))
            s = steps[1]
            self.assertEqual((s['href'], s['done']), (f'#/m/{PID}/listen/again', False))
            self.assertIn('4 天前学过', s['sub'])
            self.assertTrue(s['title'].startswith('复听：'))

    def test_not_too_soon_not_too_old_not_on_five_minute_days(self):
        with app.db() as c:
            self.studied(c, PID, 2)
            self.assertNotIn('relisten', self.plan(c))  # 3 days have not passed
            c.execute('UPDATE next_progress SET created=?', (self.now - 70 * DAY,)); c.commit()
            self.assertNotIn('relisten', self.plan(c))  # too long ago
            c.execute('UPDATE next_progress SET created=?', (self.now - 4 * DAY,))
            c.execute('UPDATE next_profiles SET minutes=5'); c.commit()
            self.assertNotIn('relisten', self.plan(c))
            self.studied(c, 'only-listened', 5, 'listen')  # only the listen step: not studied enough to come back
            c.execute('UPDATE next_profiles SET minutes=15'); c.commit()
            self.assertEqual(self.plan(c)['relisten']['href'], f'#/m/{PID}/listen/again')

    def test_after_the_listen_it_is_ticked_and_the_week_counts_the_day(self):
        with app.db() as c:
            self.studied(c, PID, 4)
            body, st = nx.post(c, self.uid, '/api/next/relisten', {'pack': PID, 'understood': 2})
            self.assertEqual((st, body['label'], body['next_days'], body['known']), (200, '大部分', None, True))
            s = self.plan(c)['relisten']
            self.assertTrue(s['done'])
            self.assertIn('听懂了大部分', s['sub'])
            self.assertTrue(nx.habit(c, self.uid, 4, self.now)['days'][[d['today'] for d in nx.habit(c, self.uid, 4, self.now)['days']].index(True)]['active'])
            self.assertEqual(sk.report(c, self.uid, self.now)['relisten'], {'count': 1, 'avg': 2.0, 'label': '大部分'})


class RecordTests(Db):
    def test_answers_are_checked_and_a_second_rating_on_the_same_visit_replaces_the_first(self):
        with app.db() as c:
            self.studied(c, PID, 4)
            for bad in (-1, 4, '2', None, 1.5):
                self.assertEqual(rl.record(c, self.uid, {'pack': PID, 'understood': bad})[1], 400, bad)
            self.assertEqual(rl.record(c, self.uid, {'pack': 'nothing-here', 'understood': 2})[1], 404)
            self.assertEqual(rl.record(c, self.uid, {'pack': PID, 'understood': 0})[0]['next_days'], 3)
            body, _ = rl.record(c, self.uid, {'pack': PID, 'understood': 3})  # changed their mind: almost all, known
            self.assertEqual((body['next_days'], body['known']), (None, True))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM next_relisten').fetchone()[0], 1)

    def test_the_one_due_most_recently_comes_first_and_a_known_text_never_again(self):
        with app.db() as c:
            other = next(r[0] for r in c.execute("SELECT id FROM lab_packs WHERE owner IS NULL AND id LIKE 'v5-%' AND id!=? LIMIT 1", (PID,)))
            self.studied(c, PID, 5); self.studied(c, other, 9)
            self.assertEqual([d['pack'] for d in rl.due(c, self.uid, self.now)], [PID, other])  # due 2 days ago before 6 days ago
            self.heard(c, PID, 1, 1)  # half or less: back in 3 days
            self.assertEqual([d['pack'] for d in rl.due(c, self.uid, self.now)], [other])
            self.assertEqual([d['pack'] for d in rl.due(c, self.uid, self.now + 2 * DAY)], [PID, other])
            self.heard(c, other, 2, 0.5)
            self.assertEqual([d['pack'] for d in rl.due(c, self.uid, self.now + 2 * DAY)], [PID])  # other: known
            self.heard(c, PID, 3, 0.2)
            self.assertEqual(rl.due(c, self.uid, self.now + 30 * DAY), [])

    def test_a_long_queue_keeps_the_last_two_weeks(self):
        with app.db() as c:
            packs = [r[0] for r in c.execute("SELECT id FROM lab_packs WHERE owner IS NULL AND id LIKE 'v5-%' ORDER BY id LIMIT 10")]
            for k, pk in enumerate(packs[:7]):
                self.studied(c, pk, 20 + k)  # seven old ones, 20–26 days ago
            self.assertEqual(len(rl.due(c, self.uid, self.now)), 7)  # seven waiting: all offered, oldest last
            self.studied(c, packs[7], 5); self.studied(c, packs[8], 12)
            self.heard(c, packs[6], 1, 1)  # an old text heard yesterday (half or less) is recent again, but not due yet
            d = rl.due(c, self.uid, self.now)
            self.assertEqual([x['pack'] for x in d], [packs[7], packs[8]])  # eight waiting: only the last two weeks'
            self.assertEqual(rl.due(c, self.uid, self.now + 2.5 * DAY)[0]['pack'], packs[6])  # its 3 days are up: it comes first

    def test_the_account_data_carries_and_drops_the_listens(self):
        import account_data
        with app.db() as c:
            self.studied(c, PID, 4); rl.record(c, self.uid, {'pack': PID, 'understood': 2})
            u = {'id': self.uid, 'admin': 0}
            self.assertIn('next_relisten', json.loads(account_data.records(c, u))['tables'])


class HeardTests(Db):
    """听过: what 随身听 played, kept apart from learning."""
    LESSON = 'lesson-2026-0001'

    def card(self, c, uid=None, text='quiet'):
        c.execute("INSERT INTO next_cards(user_id,kind,norm,text,created,due) VALUES(?,'word',?,?,?,?)", (uid or self.uid, text, text, self.now, self.now))
        return c.execute('SELECT last_insert_rowid()').fetchone()[0]

    def send(self, c, items, lesson=LESSON, **kw):
        return rl.heard_record(c, self.uid, {'lesson': lesson, 'items': items, **kw}, self.now)

    def rows(self, c):
        return [dict(r) for r in c.execute('SELECT day, kind, ref, word, count, seconds FROM next_heard ORDER BY id')]

    def test_running_totals_sent_again_add_nothing_and_another_lesson_has_its_own_row(self):
        with app.db() as c:
            k = self.card(c)
            word = {'kind': 'words', 'card': k, 'count': 2, 'seconds': 30}
            text = {'kind': 'listen', 'pack': PID, 'count': 1, 'seconds': 90}
            body, status = self.send(c, [word, text])
            self.assertEqual((status, body['kept'], body['today']), (200, 2, {'seconds': 120, 'cards': [k], 'packs': [PID]}))
            self.send(c, [{**word, 'count': 3, 'seconds': 44}, text])
            self.send(c, [{**word, 'count': 1, 'seconds': 10}])  # an older report arriving late
            self.assertEqual([(r['word'], r['count'], r['seconds']) for r in self.rows(c)], [('quiet', 3, 44), (None, 1, 90)])
            self.send(c, [word], lesson='lesson-2026-0002')
            self.assertEqual(rl.heard_today(c, self.uid, self.now)['seconds'], 164)
            self.assertEqual(rl.heard_cards(c, self.uid, self.now - DAY), {k: self.now})

    def test_listening_is_not_learning(self):
        import progress_service as ps
        with app.db() as c:
            self.studied(c, PID, 4)
            k = self.card(c)
            days, card = ps.study_days(c, self.uid), dict(c.execute('SELECT * FROM next_cards WHERE id=?', (k,)).fetchone())
            self.send(c, [{'kind': 'words', 'card': k, 'count': 3, 'seconds': 60}, {'kind': 'listen', 'pack': PID, 'count': 1, 'seconds': 600}])
            self.assertEqual(ps.study_days(c, self.uid), days)
            self.assertEqual(dict(c.execute('SELECT * FROM next_cards WHERE id=?', (k,)).fetchone()), card)
            self.assertEqual(rl.today(c, self.uid, self.now - DAY), [])  # not a 复听: no answer about how much was understood
            self.assertEqual([d['pack'] for d in rl.due(c, self.uid, self.now)], [PID])

    def test_only_the_learners_own_cards_and_texts_that_are_there(self):
        with app.db() as c:
            c.execute("INSERT INTO users(username,password) VALUES('ma','x')")
            other = c.execute('SELECT last_insert_rowid()').fetchone()[0]
            theirs = self.card(c, other)
            body, status = self.send(c, [{'kind': 'words', 'card': theirs, 'count': 1, 'seconds': 9}, {'kind': 'listen', 'pack': 'nothing-here', 'count': 1, 'seconds': 9},
                                         {'kind': 'listen', 'pack': PID, 'count': 0, 'seconds': 0}])
            self.assertEqual((status, body['kept'], self.rows(c)), (200, 0, []))

    def test_a_report_from_the_offline_queue_counts_on_the_day_it_was_played(self):
        with app.db() as c:
            item = [{'kind': 'listen', 'pack': PID, 'count': 1, 'seconds': 60}]
            self.send(c, item, lesson='lesson-yesterday', at=self.now - DAY)
            self.send(c, item, lesson='lesson-long-ago', at=self.now - 30 * DAY)  # too old to trust: counted as now
            self.send(c, item, lesson='lesson-tomorrow', at=self.now + DAY)
            self.assertEqual([r['day'] for r in self.rows(c)], [rl._cn_day(self.now - DAY), rl._cn_day(self.now), rl._cn_day(self.now)])

    def test_the_page_may_send_only_what_it_played(self):
        import listen_mix
        with app.db() as c:
            k = self.card(c)
            items = [{'kind': 'words', 'card': k, 'count': 3, 'seconds': 20}, {'kind': 'listen', 'pack': PID, 'count': 1, 'seconds': 60}]
            with patch.object(listen_mix, 'heard', return_value=items) as h:
                body, status = rl.heard_record(c, self.uid, {'lesson': self.LESSON, 'played': [[0, 80]]}, self.now)
                self.assertEqual((status, body['kept'], body['today']['seconds']), (200, 2, 80))
                self.assertEqual(h.call_args[0][1:], (self.uid, self.LESSON, [[0, 80]]))
            with patch.object(listen_mix, 'heard', return_value=[]):
                self.assertEqual(rl.heard_record(c, self.uid, {'lesson': self.LESSON, 'played': [[0, 0.1]]}, self.now)[1], 200)
            self.assertEqual(rl.heard_record(c, self.uid, {'lesson': 'no-such-lesson', 'played': [[0, 9]]}, self.now)[1], 404)
            for bad in ([], 'x', [[0, 1]] * 501):
                self.assertEqual(rl.heard_record(c, self.uid, {'lesson': self.LESSON, 'played': bad}, self.now)[1], 400, str(bad)[:20])

    def test_their_own_article_counts_the_time_and_never_which_one(self):
        with app.db() as c:
            own = {'kind': 'own', 'count': 1, 'seconds': 50, 'pack': 'import-secret-1'}
            body, status = self.send(c, [own, {**own, 'seconds': 30}])
            self.assertEqual((status, body['today']), (200, {'seconds': 80, 'cards': [], 'packs': []}))
            self.assertEqual([(r['kind'], r['ref'], r['word'], r['seconds']) for r in self.rows(c)], [('own', 'own', None, 80)])
            self.assertNotIn('secret', json.dumps(self.rows(c)))
            self.send(c, [own, {**own, 'seconds': 30}])  # sent again: nothing added
            self.assertEqual(rl.heard_today(c, self.uid, self.now)['seconds'], 80)
            self.assertEqual(rl.heard_cards(c, self.uid, self.now - DAY), {})

    def test_bad_reports_are_refused(self):
        with app.db() as c:
            good = {'kind': 'listen', 'pack': PID, 'count': 1, 'seconds': 60}
            for data in ({}, {'lesson': 'short', 'items': [good]}, {'lesson': self.LESSON, 'items': []}, {'lesson': self.LESSON, 'items': [good] * 101},
                         *({'lesson': self.LESSON, 'items': [bad]} for bad in ('x', {**good, 'kind': 'exam'}, {**good, 'count': -1}, {**good, 'seconds': '60'},
                           {**good, 'pack': 7}, {'kind': 'words', 'card': '3', 'count': 1, 'seconds': 1}))):
                self.assertEqual(rl.heard_record(c, self.uid, data, self.now)[1], 400, data)
            self.assertEqual(self.rows(c), [])

    def test_the_learner_can_clear_their_own_and_only_their_own(self):
        with app.db() as c:
            c.execute("INSERT INTO users(username,password) VALUES('ma','x')")
            other = c.execute('SELECT last_insert_rowid()').fetchone()[0]
            data = {'lesson': self.LESSON, 'items': [{'kind': 'listen', 'pack': PID, 'count': 1, 'seconds': 60}]}
            rl.heard_record(c, self.uid, data, self.now); rl.heard_record(c, other, data, self.now)
            self.assertEqual(rl.heard_clear(c, self.uid), ({'ok': True, 'removed': 1}, 200))
            self.assertEqual([r[0] for r in c.execute('SELECT user_id FROM next_heard')], [other])

    def test_the_history_page_offers_to_clear_them_even_with_no_practice_record(self):
        import event_service as ev, history_service as hs
        listing = lambda c: hs.listing(c, self.uid, {})[0]
        with app.db() as c, patch.object(nx, 'phase1', return_value=True) as beta:
            self.assertEqual((listing(c)['total'], listing(c)['heard']), (0, False))
            rl.heard_record(c, self.uid, {'lesson': self.LESSON, 'items': [{'kind': 'listen', 'pack': PID, 'count': 1, 'seconds': 60}]}, self.now)
            self.assertEqual((listing(c)['total'], listing(c)['heard']), (0, True))
            beta.return_value = False  # the 正式版 keeps none of this and says nothing of it
            self.assertNotIn('heard', listing(c))
            beta.return_value = True
            rl.heard_clear(c, self.uid)
            for node in ('u:heard:7', 'u:listen:x', 'skill:reading'):  # 回想小测's answer goes with them; a text's own answers do not
                ev.record(c, self.uid, node, 's', 'recall', 'lr:7:1', correct=1)
            c.execute("INSERT INTO users(username,password) VALUES('ma','x')")
            other = c.execute('SELECT last_insert_rowid()').fetchone()[0]
            ev.record(c, other, 'u:heard:7', 's', 'recall', 'lr:7:1', correct=1)
            self.assertTrue(listing(c)['heard'])  # the 听过 rows past their 180 days, the answers still kept
            rl.heard_clear(c, self.uid)
            self.assertFalse(listing(c)['heard'])
            self.assertEqual([r[0] for r in c.execute('SELECT node FROM learning_events WHERE user_id=? ORDER BY id', (self.uid,))], ['u:listen:x', 'skill:reading'])
            self.assertEqual(c.execute('SELECT COUNT(*) FROM learning_events WHERE user_id=?', (other,)).fetchone()[0], 1)  # nobody else's
            c.execute("INSERT INTO next_listen_texts(id,user_id,day,created) VALUES('t1',?,'2026-12-15',1)", (self.uid,))
            self.assertTrue(listing(c)['heard'])  # only a text written for them: it goes too, so it is offered too
            rl.heard_clear(c, self.uid)
            self.assertFalse(listing(c)['heard'])

    def test_the_routes_are_there_only_with_the_beta_switch(self):
        data = {'lesson': self.LESSON, 'items': [{'kind': 'listen', 'pack': PID, 'count': 1, 'seconds': 60}]}
        with app.db() as c:
            for channel, status, rows in (('', 404, 0), ('beta', 200, 1)):
                with patch.dict(os.environ, {'FLOW_CHANNEL': channel}):
                    nx.phase1_use('')
                    self.assertEqual(nx.post(c, self.uid, '/api/next/listen/heard', data)[1], status, channel)
                    self.assertEqual(len(self.rows(c)), rows)
                    self.assertEqual(nx.post(c, self.uid, '/api/next/listen/heard/clear', {})[1], status, channel)
            nx.phase1_use('')

    def test_the_recall_answers_kept_as_evidence_go_after_180_days_too(self):
        import event_service as ev
        with app.db() as c:
            for node, at in (('u:heard:7', self.now), ('u:heard:8', self.now + 2 * DAY), ('u:listen:x', self.now), ('skill:reading', self.now)):
                ev.record(c, self.uid, node, 's', 'recall', 'lr:7:1', correct=1)
                c.execute('UPDATE learning_events SET created=? WHERE node=?', (at, node))
            c.execute("INSERT INTO item_ledger(user_id,family,first_attempt) VALUES(?,'lf:7',?)", (self.uid, self.now))
            left = lambda: [r[0] for r in c.execute('SELECT node FROM learning_events ORDER BY id')]
            rl.heard_prune(c, self.now + 179 * DAY)
            self.assertEqual(len(left()), 4)
            rl.heard_prune(c, self.now + 181 * DAY)
            self.assertEqual(left(), ['u:heard:8', 'u:listen:x', 'skill:reading'])  # the rest is no 随身听 record
            self.assertEqual(c.execute('SELECT COUNT(*) FROM item_ledger').fetchone()[0], 1)  # still an old question

    def test_kept_180_days_exported_and_gone_with_the_account(self):
        import account_data
        with app.db() as c:
            self.send(c, [{'kind': 'listen', 'pack': PID, 'count': 1, 'seconds': 60}])
            self.assertEqual(rl.HEARD_DAYS, 180)
            self.assertEqual(rl.heard_prune(c, self.now + 179 * DAY), 0)
            out = json.loads(account_data.records(c, {'id': self.uid, 'admin': 0}))
            self.assertEqual((len(out['tables']['next_heard']), '随身听' in out['目录']['next_heard']), (1, True))
            self.assertEqual(rl.heard_prune(c, self.now + 181 * DAY), 1)
            self.send(c, [{'kind': 'listen', 'pack': PID, 'count': 1, 'seconds': 60}])
            account_data.forget(c, self.uid)
            self.assertEqual(self.rows(c), [])


class PageTests(unittest.TestCase):
    def test_the_listen_page_hides_the_text_and_asks(self):
        for s in ("parts()[3] === 'again'", 'st.blind = true', "saveLearningAction(studyOwner, '/api/next/relisten', body, pendingRelisten)", 'data-und="${k}"', "if (OUTBOX.push({ path, body }, owner))",
                  '平均听懂'):
            self.assertIn(s, JS)


if __name__ == '__main__':
    unittest.main()
