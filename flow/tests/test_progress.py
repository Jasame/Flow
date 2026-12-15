"""看得见的进步 (r27): 这周进步 on 今日 from the learner's own records only, the summary after a text, weeks at the
weekly goal counted up (never back to zero), and the Sunday progress mail with its unsubscribe link (mail goes to
FLOW_MAIL_OUTBOX files, never to a real address)."""
import datetime, json, os, re, sys, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, progress_service as ps, vocab_service as vs, skills_service as sk  # noqa: E402

CN = datetime.timezone(datetime.timedelta(hours=8))
at = lambda *a: datetime.datetime(*a, tzinfo=CN).timestamp()
NOW = at(2026, 11, 25, 10, 0)        # a Wednesday; this week began on Monday 2026-11-23, last week on 2026-11-16
SUNDAY = at(2026, 11, 29, 20, 5)     # the Sunday mail of this week
PID = 'v5-science-b2-noise-cancelling'
JS = (Path(app.ROOT) / 'public' / 'next.js').read_text(encoding='utf-8')
CSS = (Path(app.ROOT) / 'public' / 'next.css').read_text(encoding='utf-8')


class Db(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.outbox = Path(self.tmp.name) / 'outbox'
        self.patches = [patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                        patch.dict(os.environ, {'FLOW_COOKIE_SECURE': '0', 'FLOW_MAIL_OUTBOX': str(self.outbox), 'FLOW_PUBLIC_URL': 'https://flow.test'})]
        for p in self.patches:
            p.start()
        app.init()
        with app.db() as c:
            c.execute('INSERT INTO users(username,password,email) VALUES(?,?,?)', ('lin', 'x', 'lin@example.test'))
            self.uid = c.execute("SELECT id FROM users WHERE username='lin'").fetchone()[0]
            nx.save_profile(c, self.uid, {'level': 'B1', 'goal': next(iter(nx.GOALS)), 'themes': [], 'minutes': 10})

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def studied(self, c, *times):  # a step of a material at each time
        for t in times:
            c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,'read',?)", (self.uid, f'pack-{t}', t))
        c.commit()

    def word(self, c, text, added, known=0):
        return c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due,known) VALUES(?,?,?,'word',?,?,?)",
                         (self.uid, text, text, added, added, known)).lastrowid

    def review(self, c, card, rating, t):
        c.execute('INSERT INTO next_reviews(user_id,card,rating,created) VALUES(?,?,?,?)', (self.uid, card, rating, t))

    def answer(self, c, correct, t, assisted=0, context='q', source='next:x'):
        c.execute("INSERT INTO learning_events(user_id,node,source,kind,item,context,correct,assisted,evaluator,details,created) "
                  "VALUES(?,?,?,?,?,?,?,?,'rule','{}',?)", (self.uid, 'skill:reading', f'{source}:{t}:{correct}', 'choice', 'i', context, correct, assisted, t))


class WeekTests(Db):
    def test_a_word_counts_once_when_it_is_first_recalled_on_a_later_day(self):
        with app.db() as c:
            same_day = self.word(c, 'commute', at(2026, 11, 23, 9))
            self.review(c, same_day, 'good', at(2026, 11, 23, 9, 5))          # the day it was added: not yet remembered
            self.review(c, same_day, 'good', at(2026, 11, 24, 8))             # the next day: remembered this week
            self.review(c, same_day, 'easy', at(2026, 11, 25, 8))             # again: still one word
            last = self.word(c, 'deadline', at(2026, 11, 16, 9))
            self.review(c, last, 'hard', at(2026, 11, 17, 9))                 # remembered last week
            self.review(c, last, 'good', at(2026, 11, 24, 9))                 # this week again: it stays last week's
            missed = self.word(c, 'drain', at(2026, 11, 22, 9))
            self.review(c, missed, 'again', at(2026, 11, 24, 9))              # forgotten: not remembered
            known = self.word(c, 'the', at(2026, 11, 20, 9), known=1)
            self.review(c, known, 'good', at(2026, 11, 24, 9))                # marked as already known: not new
            used = self.word(c, 'ledger', at(2026, 11, 22, 21))
            self.review(c, used, 'used', at(2026, 11, 23, 0, 30))             # written correctly in 用出来 after midnight (China time)
            c.commit()
            w = ps.week(c, self.uid, NOW, detail=True)
        self.assertEqual((w['remembered']['now'], w['remembered']['before']), (2, 1))
        self.assertEqual(sorted(w['remembered']['words']), ['commute', 'ledger'])

    def test_texts_finished_and_accuracy_against_last_week(self):
        with app.db() as c:
            c.execute("INSERT INTO next_progress VALUES(?,?,?,?)", (self.uid, PID, 'check', at(2026, 11, 24, 20)))
            c.execute("INSERT INTO next_progress VALUES(?,?,?,?)", (self.uid, 'other', 'check', at(2026, 11, 18, 20)))
            for k in range(4):
                self.answer(c, 1, at(2026, 11, 24, 9, k))
            self.answer(c, 0, at(2026, 11, 24, 9, 9))
            self.answer(c, 0, at(2026, 11, 24, 10), assisted=1)               # with a hint: left out
            self.answer(c, 0, at(2026, 11, 24, 11), context='placement')      # the placement test: left out
            for k in range(3):
                self.answer(c, k % 2, at(2026, 11, 18, 9, k))                 # last week: 3 questions, too few for a percentage
            c.commit()
            w = ps.week(c, self.uid, NOW, detail=True)
        self.assertEqual((w['finished']['now'], w['finished']['before']), (1, 1))
        self.assertEqual(w['finished']['titles'][0]['id'], PID)
        self.assertEqual(w['accuracy']['now'], {'right': 4, 'total': 5, 'rate': 80})
        self.assertEqual(w['accuracy']['before'], {'right': 1, 'total': 3, 'rate': None})

    def test_report_counts_easy_reading_repeated_steps_and_answers_on_beijing_dates(self):
        start = at(2026, 11, 19)  # NOW is 25 Nov at 10:00 in Beijing
        with app.db() as c:
            for t in (start - 1, start, at(2026, 11, 26)):
                c.execute("INSERT INTO next_easy_reads(user_id,pack,words,seconds,wpm,rating,created) VALUES(?,?,300,120,150,'ok',?)",
                          (self.uid, PID, t))
            r = sk.report(c, self.uid, NOW)
            self.assertEqual((r['from'], r['to'], r['days']), ('2026-11-19', '2026-11-25', 1))
            self.assertEqual((r['easy']['texts'], r['easy']['words']), (1, 300))
            self.assertNotIn('还没学', r['focus'] or '')
            ps.log_step(c, self.uid, PID, 'check', at(2026, 11, 24, 23, 59))
            ps.log_step(c, self.uid, PID, 'read', at(2026, 11, 24, 19))
            r = sk.report(c, self.uid, NOW)
            self.assertEqual((r['days'], r['materials']), (2, 1))
            self.answer(c, 1, at(2026, 11, 25), source='next-node')
            self.assertEqual(sk.report(c, self.uid, NOW)['days'], 3)

    def test_two_tabs_sync_and_cancel_one_answer_without_changing_the_plan_twice(self):
        with app.db() as c, app.db() as tab, patch('time.time', return_value=NOW):
            c.execute("INSERT INTO next_vocab_plans(user_id,book,daily_new,created,updated) VALUES(?, 'core',0,?,?)",
                      (self.uid, NOW - 86400, NOW))
            cid = self.word(c, 'first', NOW - 2 * 86400)
            c.commit()

            def totals():
                path = sk.daily_path(c, self.uid, {}, NOW)
                step = next(s for s in path['steps'] if s['key'] == 'review')
                week = sk.report(c, self.uid, NOW)
                return step['done'], week['reviews'], week['days'], week['learned']

            empty = (False, 0, 0, 0)
            self.assertEqual(totals(), empty)
            a = dict(id=cid, rating='easy', operation_id='two-tabs', at=NOW - 90)
            self.assertEqual(vs.rate(tab, self.uid, a)[1], 200)
            self.assertTrue(vs.rate(c, self.uid, a)[0]['replayed'])
            self.assertEqual(totals(), (True, 1, 1, 1))
            cancel = dict(a, cancel_pending=True)
            self.assertEqual(vs.undo(c, self.uid, dict(cancel, rating='again'))[1], 422)
            self.assertEqual(vs.undo(c, self.uid, cancel)[1], 200)
            self.assertEqual(vs.undo(tab, self.uid, cancel)[1], 200)
            self.assertTrue(vs.rate(tab, self.uid, a)[0]['replayed'])
            self.assertEqual(totals(), empty)
            # The other ordering: one tab already read the outbox, but undo reaches the server first.
            b = dict(a, operation_id='undo-first')
            self.assertEqual(vs.undo(c, self.uid, dict(b, cancel_pending=True))[1], 200)
            self.assertTrue(vs.rate(tab, self.uid, b)[0]['replayed'])
            self.assertEqual(totals(), empty)
            # Yesterday's answer belongs to yesterday, including on its first delivery after midnight.
            late = dict(a, operation_id='late', at=at(2026, 11, 24, 23, 59))
            for conn in (tab, c):
                self.assertEqual(vs.rate(conn, self.uid, late)[0]['done_today'], 0)
            self.assertEqual(totals(), (True, 1, 1, 1))
            self.assertEqual(vs.undo(c, self.uid, cancel)[1], 200)
            self.assertEqual(totals(), (True, 1, 1, 1))

    def test_weekly_reviews_include_first_beijing_midnight_only_once(self):
        with app.db() as c:
            start = at(2026, 11, 19)
            cid = self.word(c, 'ledger', start - 86400)
            body = dict(id=cid, rating='easy', operation_id='midnight', at=start)
            with patch('time.time', return_value=start + 3600):
                for _ in range(2):
                    self.assertEqual(vs.rate(c, self.uid, body)[1], 200)
            r = sk.report(c, self.uid, NOW)
            self.assertEqual((r['reviews'], r['days'], r['learned']), (1, 1, 1))
            self.assertEqual(sk.report(c, self.uid, NOW + 86400)['reviews'], 0)

    def test_a_new_learner_has_zeros_not_made_up_numbers(self):
        with app.db() as c:
            st = nx.stats(c, self.uid)
        p = st['progress']
        self.assertEqual((p['remembered'], p['finished']), ({'now': 0, 'before': 0}, {'now': 0, 'before': 0}))
        self.assertEqual(p['accuracy']['now'], {'right': 0, 'total': 0, 'rate': None})
        self.assertEqual(p['mail'], {'on': True, 'email': True, 'hour': 20})
        self.assertEqual((st['habit']['done'], st['habit']['weeks']), (0, 0))


class WeeksTests(Db):
    def test_weeks_reached_only_count_up(self):
        with app.db() as c:
            self.studied(c, at(2026, 11, 2, 9), at(2026, 11, 4, 9),                     # 3 weeks ago: 2 days
                         at(2026, 11, 16, 9), at(2026, 11, 21, 9))                      # last week: 2 days (2 weeks ago: none)
            h = nx.habit(c, self.uid, 2, NOW)
            self.assertEqual((h['weeks'], h['streak']), (2, 1))  # a missed week breaks the run, not the total
            self.studied(c, at(2026, 11, 23, 9), at(2026, 11, 25, 8))
            self.assertEqual(nx.habit(c, self.uid, 2, NOW)['weeks'], 3)  # this week counts once it is reached

    def test_any_learning_makes_a_study_day(self):
        with app.db() as c:
            c.execute("INSERT INTO next_easy_reads(user_id,pack,words,seconds,wpm,rating,created) VALUES(?,?,?,?,?,'ok',?)", (self.uid, 'p', 300, 120, 150, at(2026, 11, 23, 9)))
            sk.log(c, self.uid, 'listening', 'dictation', 0.8)
            c.execute('UPDATE next_skill_events SET created=?', (at(2026, 11, 24, 9),))
            self.answer(c, 1, at(2026, 11, 25, 8))
            c.commit()
            h = nx.habit(c, self.uid, 3, NOW)
        self.assertEqual((h['done'], h['met']), (3, True))  # easy reading, a dictation and a question: three days

    def test_a_new_goal_counts_from_its_own_week_and_keeps_the_weeks_before(self):
        with patch('time.time', return_value=NOW), app.db() as c:
            self.studied(c, at(2026, 11, 9, 9), at(2026, 11, 10, 9), at(2026, 11, 11, 9),                    # 3 days
                         at(2026, 11, 16, 9), at(2026, 11, 17, 9), at(2026, 11, 18, 9), at(2026, 11, 19, 9))  # 4 days
            self.assertEqual(nx.stats(c, self.uid)['habit']['weeks'], 1)  # the default goal, 4 days
            nx.post(c, self.uid, '/api/next/habit', {'goal': 3})  # lowered: the 3-day week before still had 4 as its goal
            self.assertEqual(nx.stats(c, self.uid)['habit']['weeks'], 1)
            nx.post(c, self.uid, '/api/next/habit', {'goal': 6})  # raised: the week reached at 4 stays
            self.assertEqual(nx.habit(c, self.uid, 6, NOW)['weeks'], 1)
            nx.post(c, self.uid, '/api/next/habit', {'goal': 2})
            self.studied(c, at(2026, 11, 23, 9), at(2026, 11, 24, 9))
            self.assertEqual(nx.habit(c, self.uid, 2, NOW)['weeks'], 2)  # this week, at the goal set this week
            rows = [tuple(r) for r in c.execute('SELECT monday, goal FROM next_goal_weeks ORDER BY monday')]
            self.assertEqual(rows, [('0000-00-00', 4), ('2026-11-23', 2)])  # every week before this one: 4; from this one: 2

    def test_my_progress_counts_days_the_same_way(self):
        import growth_report as gr
        with app.db() as c:
            self.studied(c, at(2026, 11, 3, 9))
            c.execute("INSERT INTO next_relisten(user_id,pack,understood,created) VALUES(?,?,?,?)", (self.uid, 'p', 0.8, at(2026, 11, 5, 9)))
            c.commit()
            self.assertEqual(gr._days(c, self.uid, at(2026, 11, 1), at(2026, 12, 1)), 2)

    def test_my_progress_says_which_month_is_this_one(self):
        # 2026-12-01 07:43 in China is still November by a clock on UTC: the page must not work this out itself
        import growth_report as gr
        with app.db() as c:
            for ym in (None, '2026-11'):
                self.assertEqual(gr.month(c, self.uid, ym, now=at(2026, 12, 1, 7, 43))[0]['current'], '2026-12')
        self.assertIn('const cur = d.current;', JS)

    def test_my_progress_carries_the_quick_recall_figures_on_the_beta_only(self):
        """随身听，记住了多少 (第一期 2f): GET /api/next/growth has `listen` on the 内测版 only: None until the learner has
        listened or been asked, then the quick recall's figures (listen_words.recall_stats) as the page reads them."""
        import growth_report as gr
        self.addCleanup(nx.phase1_use, '')
        with app.db() as c:
            with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
                nx.phase1_use(''); self.assertNotIn('listen', gr.month(c, self.uid)[0])
            with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
                nx.phase1_use(''); self.assertIsNone(gr.month(c, self.uid)[0]['listen'])
                now = datetime.datetime.now().timestamp()
                ins = 'INSERT INTO next_heard(user_id, day, lesson, kind, ref, word, count, seconds, created) VALUES(?,?,?,?,?,?,?,?,?)'
                c.execute(ins, (self.uid, '2026-12-01', 'l1', 'words', 'w1', 'reluctant', 3, 600, now - 86400))
                for n, (lesson, count) in enumerate([('recall:1:heard', 1), ('recall:1:heard', 0), ('recall:1:control', 1), ('recall:7:heard', 1), ('recall:1:heard', -1)]):
                    c.execute(ins, (self.uid, '2026-12-02', lesson, 'recall', 'q%d' % n, 'w', count, 0, now))
                c.commit()
                got = gr.month(c, self.uid)[0]['listen']
                self.assertEqual((got['heard'], got['probes'], got['need'], got['enough']), ({'days': 1, 'minutes': 10}, 4, 30, False))  # a skipped one is not a check
                self.assertEqual(([(f['key'], f['n'], f['right']) for f in got['forms']], got['control']), ([('recall', 2, 1)], {'n': 1, 'right': 1}))  # the next day's only
        self.assertIn('${growListen(d.listen)}', JS)

    def test_one_rule_for_a_study_day_wherever_the_week_is_shown(self):
        # 今日's 这周 and 我的 (habit), the home numbers' last 7 days (stats.week), 我的进步 and the class all ask
        # progress_service.study_days. Signing in or saving a word is not studying; a scored practice or an answered
        # question is, even with today's plan not started.
        import growth_report as gr
        day = lambda t: datetime.datetime.fromtimestamp(t, CN).date().isoformat()
        with patch('time.time', return_value=NOW), app.db() as c:
            nx.save_card(c, self.uid, {'text': 'commute', 'pack': PID}); c.commit()
            st = nx.stats(c, self.uid)
            self.assertEqual((st['habit']['done'], [d['day'] for d in st['week'] if d['active']]), (0, []))
            sk.log(c, self.uid, 'reading', 'question', 0.8)    # today, 10:00: a scored practice
            self.answer(c, 1, at(2026, 11, 24, 21)); c.commit()  # yesterday evening: an answered question
            st = nx.stats(c, self.uid)
            on = [d['day'] for d in st['week'] if d['active']]
            self.assertEqual(on, [day(at(2026, 11, 24, 21)), day(NOW)])
            self.assertEqual([d['day'] for d in st['habit']['days'] if d['active']], on)
            self.assertEqual(st['habit']['done'], 2)
            self.assertEqual(gr._days(c, self.uid, at(2026, 11, 23), NOW + 1), 2)


    def test_a_day_with_only_listening_counts_on_the_beta_and_says_heard(self):
        # the user, 2026-12-15: 只用了随身听的那天也算学习日，标成「听过」. On the 内测版; the 正式版 keeps the days it had.
        D = datetime.date
        mon, tue = at(2026, 11, 23, 8), at(2026, 11, 24, 19)
        with patch('time.time', return_value=NOW), app.db() as c:
            self.studied(c, mon)
            c.execute('INSERT INTO next_heard(user_id,day,lesson,kind,ref,word,count,seconds,created) VALUES(?,?,?,?,?,?,?,?,?)',
                      (self.uid, '2026-11-24', 'lesson-2026-0001', 'listen', PID, None, 1, 600, tue))
            c.commit()
            with patch.object(nx, 'phase1', return_value=False):
                st = nx.stats(c, self.uid)
                self.assertEqual((st['habit']['done'], [d['day'] for d in st['week'] if d['active']]), (1, ['2026-11-23']))
                self.assertFalse(any('heard' in d for d in st['week'] + st['habit']['days']))  # the 正式版's answer is as before
                self.assertEqual(ps.active_minutes(c, self.uid, at(2026, 11, 24), at(2026, 11, 25)), 0)
            with patch.object(nx, 'phase1', return_value=True):
                st = nx.stats(c, self.uid)
                self.assertEqual(st['habit']['done'], 2)
                self.assertEqual([(d['day'], d['heard']) for d in st['habit']['days'] if d['active']], [('2026-11-23', False), ('2026-11-24', True)])
                self.assertEqual([(d['day'], d['heard']) for d in st['week'] if d['active']], [('2026-11-23', False), ('2026-11-24', True)])
                self.assertEqual(ps.study_day_kinds(c, self.uid), {D(2026, 11, 23): 'studied', D(2026, 11, 24): 'heard'})
                self.assertEqual(ps.active_minutes(c, self.uid, at(2026, 11, 24), at(2026, 11, 25)), 0)  # the day counts, its minutes do not (G1)
                self.assertEqual(ps.study_days(c, self.uid, heard=False), {D(2026, 11, 23)})
                self.studied(c, at(2026, 11, 24, 20))  # listened and studied: a study day, not 听过
                self.assertEqual(ps.study_day_kinds(c, self.uid)[D(2026, 11, 24)], 'studied')
        # the page marks a 听过 day in a lighter green, and says why (the class's numbers: test_classes.py)
        for row in ("x.heard ? ' heard'", "d.heard ? ' heard'", "d.heard ? '听过'", '浅色的那天是「听过」',
                    "i >= hb.done - heard ? ' heard'"):  # the last: 今天这一件's dots, the 听过 days last and lighter
            self.assertIn(row, JS)
        self.assertIn('.tv-wk7 i.on.heard,.one-dots i.on.heard{background:var(--green-line)}', CSS)

    def test_a_quick_recall_answered_is_studying_and_one_passed_over_is_nothing(self):
        # 快速回想 is kept in next_heard too (kind 'recall', count 1 right / 0 wrong / -1 passed over): answering is a
        # question answered, so the day is 学了, not 听过 (G1, 2026-12-15)
        D = datetime.date
        with app.db() as c:
            for day, hour, count in ((24, 9, 0), (25, 8, -1)):
                c.execute('INSERT INTO next_heard(user_id,day,lesson,kind,ref,word,count,seconds,created) VALUES(?,?,?,?,?,?,?,?,?)',
                          (self.uid, f'2026-11-{day}', 'recall:1:heard', 'recall', '7', 'quiet', count, 0, at(2026, 11, day, hour)))
            c.commit()
            self.assertEqual(ps.study_day_kinds(c, self.uid, heard=True), {D(2026, 11, 24): 'studied'})
            self.assertEqual(ps.study_day_kinds(c, self.uid, heard=False), {})

    def test_a_text_is_finished_by_its_questions_on_the_beta(self):
        # the user, 2026-12-15: 文章学完以做完理解检查为准. On the 内测版 an output step alone no longer ticks 今天这篇 or
        # counts in 成长报告; the 正式版 keeps counting it.
        import growth_report as gr
        with app.db() as c:
            nx.save_profile(c, self.uid, {'level': 'B1', 'goal': next(iter(nx.GOALS)), 'themes': [], 'minutes': 30})
            for step in ('listen', 'read', 'output'):
                nx.mark(c, self.uid, PID, step)
            c.commit()
            read = lambda: next(x for x in nx.home(c, self.uid)['path']['steps'] if x['key'] == 'read')
            now = __import__('time').time()
            with patch.object(nx, 'phase1', return_value=False):
                self.assertEqual((read()['mode'], read()['done']), ('core', True))
                self.assertEqual(gr._figures(c, self.uid, now - 3600, now + 1)['materials'], 1)
            with patch.object(nx, 'phase1', return_value=True):
                self.assertEqual((read()['mode'], read()['done']), ('core', False))
                self.assertEqual(gr._figures(c, self.uid, now - 3600, now + 1)['materials'], 0)
                nx.mark(c, self.uid, PID, 'check')
                self.assertTrue(read()['done'])
                self.assertEqual(gr._figures(c, self.uid, now - 3600, now + 1)['materials'], 1)

    def test_a_text_finished_today_stays_todays_when_another_only_gets_an_output(self):
        # Q1, 2026-12-15: A's questions done and ticked, then only 用出来 on B: the day's text is still A, still done
        with app.db() as c:
            nx.save_profile(c, self.uid, {'level': 'B1', 'goal': next(iter(nx.GOALS)), 'themes': [], 'minutes': 30})
            other = c.execute("SELECT id FROM lab_packs WHERE id!=? AND id LIKE 'v5-%' ORDER BY id", (PID,)).fetchone()[0]
            now = __import__('time').time()
            for pid, step, ago in ((PID, 'check', 2), (other, 'output', 1)):
                c.execute('INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,?,?)', (self.uid, pid, step, now - ago))
            c.commit()
            read = lambda: next(x for x in nx.home(c, self.uid)['path']['steps'] if x['key'] == 'read')
            with patch.object(nx, 'phase1', return_value=True):
                self.assertEqual((read()['href'], read()['done']), ('#/m/' + PID, True))
            with patch.object(nx, 'phase1', return_value=False):  # the 正式版 as it was: an output finishes a text too
                self.assertEqual((read()['href'], read()['done']), ('#/m/' + other, True))


class KeptWeeksTests(Db):
    """已达成 N 周 never goes down (内测版): a finished week that reached its goal is kept by its Monday, so it stays when
    the 随身听 or 背诵 records its days rest on go after 180 days or are deleted (A0 and B6, 2026-12-15)."""

    GOAL, DAY = 3, 86400

    def setUp(self):
        super().setUp()
        p = patch.object(nx, 'phase1', return_value=True); self.beta = p.start(); self.addCleanup(p.stop)
        self.c = app.db().__enter__(); self.addCleanup(self.c.close)
        self.c.execute('UPDATE next_profiles SET weekly_goal=? WHERE user_id=?', (self.GOAL, self.uid)); self.c.commit()

    def heard(self, *times, uid=None):
        for t in times:
            day = datetime.datetime.fromtimestamp(t, CN).date().isoformat()
            self.c.execute('INSERT INTO next_heard(user_id,day,lesson,kind,ref,word,count,seconds,created) VALUES(?,?,?,?,?,?,?,?,?)',
                           (uid or self.uid, day, 'l', 'listen', PID, None, 1, 600, t))
        self.c.commit()

    def weeks(self, now=NOW):
        return nx.habit(self.c, self.uid, self.GOAL, now)['weeks']

    def kept(self, uid=None):
        return [r[0] for r in self.c.execute('SELECT monday FROM next_weeks_reached WHERE user_id=? ORDER BY monday', (uid or self.uid,))]

    def test_a_finished_week_is_kept_once_and_this_week_is_not_yet(self):
        self.heard(*(at(2026, 11, d, 9) for d in (16, 17, 18)), *(at(2026, 11, d, 9) for d in (23, 24, 25)))
        self.heard(at(2026, 11, 9, 9))  # one day only: that week did not reach it
        self.assertEqual((self.weeks(), self.kept()), (2, ['2026-11-16']))  # this week counts, and is kept once it is over
        self.assertFalse(self.c.in_transaction)  # saved, though the page was only being read
        self.assertEqual((self.weeks(), self.kept()), (2, ['2026-11-16']))
        self.assertEqual((self.weeks(NOW + 7 * self.DAY), self.kept()), (2, ['2026-11-16', '2026-11-23']))

    def test_the_count_stays_when_the_listening_records_expire(self):
        import relisten_service as rl
        self.heard(*(at(2026, 11, d, 9) for d in (16, 17, 18)))  # never opened the page since: nothing kept yet
        later = at(2026, 11, 18, 9) + (rl.HEARD_DAYS + 1) * self.DAY
        self.assertEqual(rl.heard_prune(self.c, later), 3)
        self.assertEqual((self.weeks(later), self.kept()), (1, ['2026-11-16']))

    def test_the_count_stays_when_the_learner_clears_them(self):
        import relisten_service as rl
        self.heard(*(at(2026, 11, d, 9) for d in (16, 17, 18)))
        with patch('time.time', return_value=NOW):
            self.assertEqual(rl.heard_clear(self.c, self.uid)[0]['removed'], 3)
        self.assertEqual((self.weeks(), self.kept()), (1, ['2026-11-16']))
        self.heard(*(at(2026, 11, d, 9) for d in (23, 24, 25)))  # this week, reached and not over: its records are what says so
        self.assertEqual(self.weeks(), 2)
        with patch('time.time', return_value=NOW):
            rl.heard_clear(self.c, self.uid)
        self.assertEqual((self.weeks(), self.kept()), (1, ['2026-11-16']))
        with patch('time.time', return_value=NOW):  # 删除全部记录 (练习记录) is about the feedback: the count stays too (B6)
            self.assertEqual(__import__('history_service').delete_all(self.c, self.uid, {'mistakes': True})[1], 200)
        self.assertEqual(self.weeks(), 1)

    def test_reciting_counts_the_same_way(self):
        import recite as rc
        def tries(pack=PID):
            rid = self.c.execute("INSERT INTO next_recite(user_id,pack,purpose,strict,created) VALUES(?,?,'speech','word',?)", (self.uid, pack, NOW)).lastrowid
            for d in (16, 17, 18):
                self.c.execute("INSERT INTO next_recite_tries(user_id,recite,para,method,ok,created) VALUES(?,?,0,'self',1,?)", (self.uid, rid, at(2026, 11, d, 9)))
            self.c.commit()
            return rid
        rid = tries()
        with patch('time.time', return_value=NOW):
            rc.delete(self.c, self.uid, {'id': rid})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_recite_tries').fetchone()[0], 0)
        self.assertEqual((self.weeks(), self.kept()), (1, ['2026-11-16']))
        self.c.execute('DELETE FROM next_weeks_reached')
        tries()
        later = at(2026, 11, 18, 9) + (rc.KEEP_DAYS + 1) * self.DAY
        rc.prune(self.c, later); self.c.commit()
        self.assertEqual((self.weeks(later), self.kept()), (1, ['2026-11-16']))
        self.c.execute('DELETE FROM next_weeks_reached')  # an article of their own, deleted with the 背诵稿 made from it
        self.c.execute("INSERT INTO lab_packs(id,owner,origin,content,created) SELECT 'own-1',?,'import',content,created FROM lab_packs WHERE id=?",
                       (self.uid, PID))
        tries('own-1')
        with patch('time.time', return_value=NOW):
            __import__('import_service').delete(self.c, self.uid, {'id': 'own-1'})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_recite_tries').fetchone()[0], 0)
        self.assertEqual((self.weeks(), self.kept()), (1, ['2026-11-16']))

    def test_the_goal_each_week_had_decides(self):
        self.heard(*(at(2026, 11, d, 9) for d in (16, 17, 18)))
        ps.goal_changed(self.c, self.uid, self.GOAL, 5, NOW); self.c.commit()  # from this week on
        self.c.execute('UPDATE next_profiles SET weekly_goal=5 WHERE user_id=?', (self.uid,)); self.c.commit()
        ps.keep_weeks(self.c, self.uid, NOW)
        self.assertEqual(self.kept(), ['2026-11-16'])

    def test_this_week_counts_only_once_it_is_reached(self):
        self.heard(at(2026, 11, 23, 9))  # one day of three
        self.c.execute("INSERT INTO next_weeks_reached VALUES(?,'2026-11-16'),(?,'2026-11-23')", (self.uid, self.uid)); self.c.commit()
        self.assertEqual(self.weeks(), 1)  # a row of this week, however it came there, is not a finished one

    def test_one_learners_weeks_are_not_anothers(self):
        import relisten_service as rl
        self.c.execute("INSERT INTO users(username,password) VALUES('wei','x')")
        wei = self.c.execute("SELECT id FROM users WHERE username='wei'").fetchone()[0]
        self.heard(*(at(2026, 11, d, 9) for d in (16, 17, 18, 19)), uid=wei)
        self.heard(at(2026, 11, 16, 9))
        rl.heard_prune(self.c, at(2026, 11, 19, 9) + (rl.HEARD_DAYS + 1) * self.DAY)
        self.assertEqual((self.kept(), self.kept(wei)), ([], ['2026-11-16']))

    def test_a_busy_database_does_not_cost_the_page(self):
        self.heard(*(at(2026, 11, d, 9) for d in (16, 17, 18)))
        other = __import__('sqlite3').connect(app.DB); self.addCleanup(other.close)
        other.execute('BEGIN IMMEDIATE')
        self.c.execute('PRAGMA busy_timeout=50')
        self.assertEqual((self.weeks(), self.kept()), (1, []))
        other.rollback()
        self.assertEqual((self.weeks(), self.kept()), (1, ['2026-11-16']))

    def test_the_production_site_keeps_nothing_new(self):
        import relisten_service as rl
        self.studied(self.c, *(at(2026, 11, d, 9) for d in (16, 17, 18)))
        self.heard(at(2026, 11, 16, 9))
        self.weeks()
        self.assertEqual(self.kept(), ['2026-11-16'])
        self.c.execute('DELETE FROM next_weeks_reached'); self.c.commit()
        self.c.execute("INSERT INTO next_weeks_reached VALUES(?,'2026-11-02')", (self.uid,)); self.c.commit()
        self.beta.return_value = False
        self.assertEqual(self.weeks(), 1)  # what it always counted; a row there is not read
        rl.heard_clear(self.c, self.uid); rl.heard_prune(self.c, NOW)
        self.assertEqual(self.kept(), ['2026-11-02'])


class SummaryTests(Db):
    def test_the_three_lines_after_a_text(self):
        with app.db() as c:
            nx.save_card(c, self.uid, {'text': 'make ends meet', 'pack': PID})
            nx.save_card(c, self.uid, {'text': 'commute', 'pack': PID})
            nx.save_card(c, self.uid, {'text': 'elsewhere', 'pack': 'another-text'})
            body, st = ps.text_summary(c, self.uid, PID)
            self.assertEqual(st, 200)
            self.assertEqual([x['text'] for x in body['expressions']['saved']], ['make ends meet'])
            self.assertEqual([x['text'] for x in body['words']['saved']], ['commute'])
            self.assertTrue(body['expressions']['key'])  # the text's own expressions, to save when none were
            g = body['grammar']
            self.assertEqual(g['why'], 'check')  # nothing corrected yet: one of its points not yet checked with questions
            self.assertIn(g['id'], nx.pack_grammar(json.loads(c.execute('SELECT content FROM lab_packs WHERE id=?', (PID,)).fetchone()[0])))
            c.execute("INSERT INTO next_node_notes(user_id,node,pack,kind,detail,created) VALUES(?,?,?,?,?,?)",
                      (self.uid, 'tense-perfect', PID, 'flag', 'rid|I have went → I have gone', NOW))
            c.commit()
            g = ps.text_summary(c, self.uid, PID)[0]['grammar']
            self.assertEqual((g['id'], g['why'], g['times'], g['change']), ('tense-perfect', 'flag', 1, 'I have went → I have gone'))
            self.assertEqual(ps.text_summary(c, self.uid, 'no-such-text')[1], 404)

    def test_routes(self):
        with app.db() as c:
            self.assertEqual(nx.get(c, None, '/api/next/week', {})[1], 401)
            body, st = nx.get(c, self.uid, '/api/next/week', {})
            self.assertEqual((st, body['habit']['goal']), (200, 4))
            self.assertEqual(nx.get(c, self.uid, '/api/next/text-summary', {'pack': [PID]})[1], 200)
            self.assertEqual(nx.post(c, self.uid, '/api/next/weekly-mail', {'on': 'no'})[1], 400)
            self.assertEqual(nx.post(c, self.uid, '/api/next/weekly-mail', {'on': False})[0]['on'], False)
            self.assertEqual(nx.get(c, self.uid, '/api/next/weekly-mail', {})[0]['on'], False)


class MailTests(Db):
    def mails(self):
        return [f.read_text(encoding='utf-8') for f in sorted(self.outbox.glob('*.txt'))] if self.outbox.exists() else []

    def test_a_mail_that_did_not_go_is_not_marked_mailed(self):
        """next_weekly.mailed is the day a mail really went (the day's reminder skips after it, and the count of who came
        back unreminded reads it): a send that fails leaves it empty, and the learner is not tried again that Sunday."""
        def down(*a):
            raise OSError('mail service down')
        with app.db() as c:
            self.studied(c, at(2026, 11, 23, 9), at(2026, 11, 24, 9)); c.commit()
            self.assertEqual(ps.send_weekly(c, SUNDAY, send=down), 0)
            row = c.execute('SELECT last_sent, mailed FROM next_weekly WHERE user_id=?', (self.uid,)).fetchone()
            self.assertEqual((row['last_sent'], row['mailed']), ('2026-11-29', None))
            self.assertFalse(ps.mailed_today(c, self.uid, SUNDAY + 60))
            self.assertEqual(ps.send_weekly(c, SUNDAY + 600, send=lambda *a: None), 0)  # once a Sunday, even so

    def test_sunday_evening_with_the_week_and_a_link_to_stop_it(self):
        with app.db() as c:
            self.studied(c, at(2026, 11, 23, 9), at(2026, 11, 24, 9))
            c.execute("INSERT INTO next_progress VALUES(?,?,?,?)", (self.uid, PID, 'check', at(2026, 11, 24, 20)))
            card = self.word(c, 'commute', at(2026, 11, 23, 9)); self.review(c, card, 'good', at(2026, 11, 24, 8)); c.commit()
            self.assertEqual(ps.send_weekly(c, at(2026, 11, 29, 19, 55)), 0)  # before 20:00
            self.assertEqual(ps.send_weekly(c, at(2026, 11, 28, 20, 5)), 0)   # Saturday
            self.assertEqual(ps.send_weekly(c, SUNDAY), 1)
            self.assertEqual(ps.send_weekly(c, SUNDAY + 600), 0)              # once a Sunday
        m = self.mails()[0]
        self.assertIn('Subject: 语流 · 这周进步：记住 1 个新词，学完 1 篇', m)
        self.assertIn('· 每周目标：学了 2 天，目标 4 天，这周差 2 天。', m)
        self.assertIn('· 记住了 1 个新词：隔天复习还记得的：commute。', m)
        self.assertIn('· 学完 1 篇：《', m)
        page = sorted(self.outbox.glob('*.html'))[0].read_text(encoding='utf-8')  # the same mail in the one look of 语流's mails
        self.assertIn('class="fl-card"', page)
        self.assertIn('记住了 1 个新词', page)
        self.assertIn('/#/weekly-off/', page)
        self.assertIn('/?from=remind&amp;k=weekly#/report', page)  # the links say they come from the reminder (counted per day, never who)
        self.assertRegex(m, r'打开语流接着学：https?://[^/\s]+/\?from=remind&k=weekly#/\n')
        token = re.search(r'https://flow\.test/#/weekly-off/([\w-]+)', m).group(1)
        self.assertIn(f'List-Unsubscribe: <https://flow.test/api/next/weekly-mail/off?t={token}>', m)
        self.assertIn('List-Unsubscribe-Post: List-Unsubscribe=One-Click', m)
        with app.db() as c:
            self.assertEqual(ps.unsubscribe(c, 'x' * 30)[1], 404)
            self.assertEqual(nx.post_public(c, None, '/api/next/weekly-mail/off', {'token': token}), ({'ok': True, 'on': False}, 200))
            self.assertFalse(ps.mail_state(c, self.uid)['on'])
            self.assertEqual(ps.send_weekly(c, SUNDAY + 7 * 86400), 0)  # turned off: no mail next Sunday
            nx.post_public(c, None, '/api/next/weekly-mail/off', {'token': token, 'on': True})  # 「撤销」 on the page
            self.studied(c, SUNDAY + 6 * 86400)
            self.assertEqual(ps.send_weekly(c, SUNDAY + 7 * 86400 + 60), 1)
        self.assertIn(token, self.mails()[-1])  # the same link every week

    def test_a_week_without_study_gets_a_nudge_for_three_weeks_then_none(self):
        with app.db() as c:
            self.studied(c, at(2026, 11, 12, 9))  # last study: Thursday two weeks before
            self.assertEqual(ps.send_weekly(c, SUNDAY), 1)
            m = self.mails()[0]
            self.assertIn('Subject: 语流 · 这周还没学，下周一起开个头', m)
            self.assertIn('上次学习是 11 月 12 日（周四）', m)
            self.assertIn('没学的周不会把以前的记录清零', m)
            self.assertEqual(ps.send_weekly(c, SUNDAY + 14 * 86400), 0)  # five weeks after: no more mail until they come back

    def test_the_goal_reached_is_in_the_subject(self):
        with app.db() as c:
            self.studied(c, *(at(2026, 11, d, 9) for d in (23, 24, 25, 26)))
            self.assertEqual(ps.send_weekly(c, SUNDAY), 1)
        self.assertIn('Subject: 语流 · 这周目标达成了', self.mails()[0])
        with app.db() as c:  # the next week reached too: two in all
            self.studied(c, at(2026, 11, 30, 9), *(at(2026, 12, d, 9) for d in (1, 2, 3)))
            self.assertEqual(ps.send_weekly(c, SUNDAY + 7 * 86400), 1)
        self.assertIn('Subject: 语流 · 这周目标达成，一共 2 周了', self.mails()[-1])

    def test_no_email_no_mail_and_the_daily_reminder_does_not_repeat_it(self):
        with app.db() as c:
            c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('noemail', 'x'))
            self.studied(c, at(2026, 11, 24, 9))
            vs.set_reminder(c, self.uid, {'enabled': True, 'hour': 20})
            card = self.word(c, 'commute', at(2026, 11, 20, 9)); c.execute('UPDATE next_cards SET due=?, state=? WHERE id=?', (at(2026, 11, 28), 'review', card)); c.commit()
            self.assertEqual(ps.send_weekly(c, SUNDAY), 1)  # the learner with an email only
            self.assertEqual(vs.send_reminders(c, SUNDAY + 60, lambda *a, **kw: self.fail('the weekly mail already said it')), 0)
            self.assertIn('个单词到了复习时间', self.mails()[0])
            self.assertEqual(vs.send_reminders(c, at(2026, 11, 30, 20, 5), lambda *a, **kw: None), 1)  # Monday: as before

    def test_one_click_unsubscribe_from_a_mail_app(self):
        with app.db() as c:
            self.studied(c, at(2026, 11, 24, 9))
            ps.send_weekly(c, SUNDAY)
        token = re.search(r'weekly-mail/off\?t=([\w-]+)', self.mails()[0]).group(1)
        srv = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def post(body, ctype):
                req = urllib.request.Request(f'http://127.0.0.1:{srv.server_address[1]}/api/next/weekly-mail/off?t={token}', data=body, headers={'Content-Type': ctype})
                try:
                    with urllib.request.urlopen(req, timeout=10) as r:
                        return r.status
                except urllib.error.HTTPError as e:
                    return e.code
            self.assertEqual(post(b'something=else', 'application/x-www-form-urlencoded'), 400)
            self.assertEqual(post(b'List-Unsubscribe=One-Click', 'application/x-www-form-urlencoded'), 200)
        finally:
            srv.shutdown(); srv.server_close()
        with app.db() as c:
            self.assertFalse(ps.mail_state(c, self.uid)['on'])



class FinishTests(Db):
    """r27 收尾: a text studied again ticks the plan; 新学的词 counts first answers; a pile of due words comes first."""
    def test_a_text_studied_again_ticks_todays_plan_and_counts_as_finished(self):
        import time as _t, skills_service as sk
        now = _t.time()
        with app.db() as c:
            for step in ('listen', 'read', 'check'):  # first studied ten days ago
                c.execute('INSERT INTO next_progress VALUES(?,?,?,?)', (self.uid, PID, step, now - 10 * 86400))
            c.commit()
            for step in ('listen', 'read', 'check'):  # studied again today
                nx.mark(c, self.uid, PID, step)
            first = c.execute("SELECT created FROM next_progress WHERE user_id=? AND pack=? AND step='check'", (self.uid, PID)).fetchone()[0]
            self.assertLess(first, now - 9 * 86400)  # the first time is kept (复听 and 这周进步 read it as first studied)
            home = nx.home(c, self.uid)
            read = next(x for x in home['path']['steps'] if x['key'] == 'read')
            self.assertEqual((read['sub'], read['done']), (json.loads(c.execute('SELECT content FROM lab_packs WHERE id=?', (PID,)).fetchone()[0])['title'], True))
            self.assertIn(PID, ps._finished(c, self.uid, now - 3600, now + 1))
            self.assertEqual(sk.report(c, self.uid)['materials'], 1)
            nx.mark(c, self.uid, PID, 'check')  # twice the same day: one row
            self.assertEqual(c.execute('SELECT COUNT(*) FROM next_step_log WHERE user_id=? AND step=?', (self.uid, 'check')).fetchone()[0], 1)

    def test_new_words_are_words_answered_for_the_first_time(self):
        import skills_service as sk, growth_report as gr
        now = NOW  # pinned mid-month: just after midnight on the 1st, half an hour ago is in last month
        with app.db() as c:
            queued = self.word(c, 'queued', now - 3600)                    # brought in by 今日, never answered
            fresh = self.word(c, 'fresh', now - 3600); self.review(c, fresh, 'again', now - 1800)
            old = self.word(c, 'older', now - 40 * 86400); self.review(c, old, 'good', now - 40 * 86400); self.review(c, old, 'good', now - 600)
            known = self.word(c, 'known', now - 3600, known=1); self.review(c, known, 'known', now - 1200)
            c.commit()
            self.assertEqual(sk.report(c, self.uid, now)['learned'], 1)     # fresh only
            self.assertEqual(ps.new_words(c, self.uid, now - 86400, now + 1), 1)
            lo, hi = gr._month(None, now)[:2]
            self.assertEqual(gr._figures(c, self.uid, lo, hi)['new_words'], 1)

    def test_a_pile_of_due_words_is_next_weeks_focus(self):
        import time as _t, skills_service as sk
        now = _t.time()
        with app.db() as c:
            for k in range(101):
                c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due,state) VALUES(?,?,?,'word',?,?,'review')",
                          (self.uid, f'w{k}', f'w{k}', now - 30 * 86400, now - 86400))
            c.commit()
            self.assertTrue(sk.report(c, self.uid)['focus'].startswith('先把单词积压清掉：现在有 101 个单词到了复习时间'))

    def test_study_again_offers_the_next_recommendation(self):
        self.assertIn("const more1 = h.today.find(m => m && m.id !== readId", JS)
        self.assertIn("href=\"${f.more1 ? '#/m/' + encodeURIComponent(f.more1.id) : '#/library'}\"", JS)


class WeekDaysTests(Db):
    """r28 第 6 段: the weekly goal by the learning goal (asked on 选方向和目标), and after two weeks short of it with some
    study each, the goal the learner keeps suggested on Monday."""
    def user(self, c, name, **profile):
        c.execute('INSERT INTO users(username,password) VALUES(?,?)', (name, 'x'))
        uid = c.execute('SELECT id FROM users WHERE username=?', (name,)).fetchone()[0]
        nx.save_profile(c, uid, {'level': 'B1', 'themes': [], 'minutes': 15, **profile})
        return uid

    def test_a_new_learner_gets_five_days_for_an_exam_four_otherwise_or_what_they_chose(self):
        with app.db() as c:
            self.assertEqual(nx.profile(c, self.user(c, 'a', goal='exam'))['weekly_goal'], 5)
            self.assertEqual(nx.profile(c, self.user(c, 'b', goal='daily'))['weekly_goal'], 4)
            self.assertEqual(nx.profile(c, self.user(c, 'd', goal='exam', weekly_goal=3))['weekly_goal'], 3)
            for bad in (1, 8, '5', True):
                self.assertEqual(nx.profile(c, self.user(c, f'e{bad}', goal='work', weekly_goal=bad))['weekly_goal'], 4, bad)
            # a saved profile keeps its goal unless one is sent; a new one counts from this week, the weeks before keep theirs
            nx.save_profile(c, self.uid, {'level': 'B1', 'goal': 'exam', 'themes': [], 'minutes': 15})
            self.assertEqual(nx.profile(c, self.uid)['weekly_goal'], 4)
            nx.save_profile(c, self.uid, {'level': 'B1', 'goal': 'exam', 'themes': [], 'minutes': 15, 'weekly_goal': 6})
            self.assertEqual(nx.profile(c, self.uid)['weekly_goal'], 6)
            self.assertEqual([tuple(r) for r in ps._history(c, self.uid)][0], ('0000-00-00', 4))

    def test_two_short_weeks_with_some_study_suggest_the_goal_kept(self):
        with app.db() as c:
            self.studied(c, at(2026, 11, 10, 9), at(2026, 11, 14, 9), at(2026, 11, 17, 9), at(2026, 11, 22, 9))  # 2 days, 2 days
            self.assertEqual(nx.habit(c, self.uid, 4, NOW)['lower'], {'goal': 2, 'weeks': [2, 2]})
            self.studied(c, at(2026, 11, 19, 9))  # last week 3 days
            self.assertEqual(nx.habit(c, self.uid, 4, NOW)['lower'], {'goal': 3, 'weeks': [2, 3]})
            self.assertIsNone(nx.habit(c, self.uid, 3, NOW)['lower'])  # last week reached 3
            self.assertIsNone(nx.habit(c, self.uid, 2, NOW)['lower'])  # nothing lower than 2 days

    def test_a_week_with_no_study_or_a_lowered_goal_suggests_nothing(self):
        with app.db() as c:
            self.studied(c, at(2026, 11, 17, 9), at(2026, 11, 22, 9))  # last week 2 days, the week before none
            self.assertIsNone(nx.habit(c, self.uid, 4, NOW)['lower'])
            self.studied(c, at(2026, 11, 10, 9))
            self.assertEqual(nx.habit(c, self.uid, 4, NOW)['lower'], {'goal': 2, 'weeks': [1, 2]})
            with patch('time.time', return_value=NOW):
                nx.post(c, self.uid, '/api/next/habit', {'goal': 2})  # taken: both weeks keep their 4, now 2
            self.assertIsNone(nx.habit(c, self.uid, 2, NOW)['lower'])

    def test_the_page_asks_on_monday_and_the_guide_says_so(self):
        for s in ('goalLower', '要不要把目标改成每周', 'notice-goal-lower', "load('flow-goal-lower')"):
            self.assertTrue(s in JS, s)
        guide = (Path(app.ROOT) / 'public' / 'guide' / 'guide.md').read_text(encoding='utf-8')
        self.assertTrue('考试 5 天，其他 4 天' in guide and '目标太高时会建议你调' in guide)


class ReturnTests(Db):
    """没人提醒自己回来 (r29 第 1 项的量法): counts a day for the console, nothing about who (D2)."""
    def learner(self, c, name, made):
        c.execute('INSERT INTO users(username,password) VALUES(?,?)', (name, 'x'))
        uid = c.execute('SELECT id FROM users WHERE username=?', (name,)).fetchone()[0]
        nx.save_profile(c, uid, {'level': 'B1', 'goal': 'daily', 'themes': [], 'minutes': 15})
        c.execute('UPDATE next_profiles SET created=? WHERE user_id=?', (made, uid))
        return uid

    def test_yesterday_counted_early_next_morning_who_came_back_and_who_was_reminded(self):
        early = at(2026, 11, 25, 3, 0)
        with app.db() as c:
            long_ago = at(2026, 10, 1)
            a, b, k = self.learner(c, 'a', long_ago), self.learner(c, 'b', long_ago), self.learner(c, 'k', long_ago)
            new = self.learner(c, 'new', at(2026, 11, 24, 9))
            for uid, t in ((a, at(2026, 11, 24, 20)), (b, at(2026, 11, 24, 21)), (k, at(2026, 11, 23, 20)), (k, at(2026, 11, 24, 20)), (new, at(2026, 11, 24, 10))):
                c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,'read',?)", (uid, f'p{t}', t))
            c.execute('INSERT INTO next_reminders(user_id,enabled,hour,updated,last_mailed) VALUES(?,1,20,?,?)', (a, early, '2026-11-24'))
            c.commit()
            self.assertIsNone(ps.count_returns(c, at(2026, 11, 25, 8, 0)))  # too late: today's mails may have changed the dates
            row = ps.count_returns(c, early)
            self.assertEqual(row, {'day': '2026-11-24', 'active': 4, 'returned': 2, 'reminded': 1})  # k studied the day before; new is new
            self.assertIsNone(ps.count_returns(c, early + 600))  # once a day
            self.assertEqual(ps.return_stats(c), [{'day': '2026-11-24', 'active': None, 'returned': None, 'reminded': None, 'unprompted': None}])  # under 5: not shown
            c.execute("INSERT INTO daily_returns VALUES('2026-11-25', 40, 12, 5)"); c.commit()
            self.assertEqual(ps.return_stats(c)[0], {'day': '2026-11-25', 'active': 40, 'returned': 12, 'reminded': 5, 'unprompted': 7})
            self.assertEqual({r[1] for r in c.execute('PRAGMA table_info(daily_returns)')}, {'day', 'active', 'returned', 'reminded'})  # no account

    def test_the_link_is_counted_without_an_account_and_taken_off_the_address(self):
        for s in ('function remindOpen()', "q.get('from') !== 'remind'", "'remind-review'", "'remind-other'", 'history.replaceState(null', 'remindOpen();'):
            self.assertTrue(s in JS, s)
        import flow_admin
        for k in ('remind-review', 'remind-once', 'remind-weekly', 'remind-other'):
            self.assertIn(k, flow_admin.TAP_LABEL)
        loop = (Path(app.ROOT) / 'app.py').read_text(encoding='utf-8')
        self.assertLess(loop.index("count_returns(c)"), loop.index("send_weekly(c)"))  # before the day's mails


class PageTests(unittest.TestCase):
    def test_the_page_has_the_card_the_summary_and_the_unsubscribe_page(self):
        for s in ('function weekCardHTML', 'id="weekCard"', 'data-tap="home-week"', 'function weekSheet', "api('/api/next/week')",
                  'function finishCard', "api('/api/next/text-summary?pack='", "'finish-grammar')", 'function weeklyOffView',
                  "api('/api/next/weekly-mail/off'", "name === 'weekly-off'", 'function weeklyMailSheet', "'me-weekly-mail')",
                  '已达成 ${', '一共达成 ${'):
            self.assertIn(s, JS, s)
        self.assertNotIn('连续 ${hb.streak} 周', JS)  # weeks are counted up, never as a run that breaks
        for s in ('.week-card', '.wk-tiles', '.fin-sum'):
            self.assertIn(s, CSS, s)


if __name__ == '__main__':
    unittest.main()
