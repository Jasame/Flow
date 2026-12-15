"""按时间打包今日计划 (r28 第 1 段): the day's minutes split into a budget, 必做 only what fits, the rest under
「还有时间的话」 (not counted), the week's exam set as 本周任务, today's minutes from the learner's own records, and the
line once they pass the minutes chosen by a fifth."""
import datetime, inspect, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, progress_service as ps, skills_service as sk, time_budget as tb, vocab_service as vs  # noqa: E402
import exam_service as ex  # noqa: E402
import db_seed

CN = datetime.timezone(datetime.timedelta(hours=8))
at = lambda *a: datetime.datetime(*a, tzinfo=CN).timestamp()
JS = (Path(app.ROOT) / 'public' / 'next.js').read_text(encoding='utf-8')
CSS = (Path(app.ROOT) / 'public' / 'next.css').read_text(encoding='utf-8')
GUIDE = (Path(app.ROOT) / 'public' / 'guide' / 'guide.md').read_text(encoding='utf-8')


class BudgetTests(unittest.TestCase):
    def test_every_tier_adds_up_to_its_minutes_with_or_without_the_exam_drill(self):
        for t in tb.TIERS:
            for exam in (False, True):
                b = tb.budget(t, exam=exam)
                self.assertEqual(sum(b[p] for p in tb.PARTS), t, (t, exam))
                self.assertEqual(b['tier'], t)
        self.assertEqual(tb.budget(5, exam=True)['exam'], 0)  # five minutes: words and today's text, nothing else
        for t in (10, 15, 20):
            self.assertTrue(3 <= tb.budget(t, exam=True)['exam'] <= 5)
        for t in (30, 45, 60):
            self.assertTrue(6 <= tb.budget(t, exam=True)['exam'] <= 10)

    def test_the_tier_is_the_largest_not_above_the_minutes(self):
        self.assertEqual([tb.tier(m) for m in (None, 3, 5, 12, 30, 59, 90)], [10, 5, 5, 10, 30, 45, 60])

    def test_the_text_mode_follows_the_minutes(self):
        self.assertEqual(tb.budget(5)['read_mode'], 'glance')
        self.assertEqual(tb.budget(10)['read_mode'], 'core')
        self.assertEqual(tb.budget(10, exam=True)['read_mode'], 'listen-read')  # its minutes went to 考试小练
        self.assertEqual((tb.budget(45)['texts'], tb.budget(60)['texts']), (1, 2))
        self.assertLess(tb.read_minutes(190, 'glance'), tb.read_minutes(190, 'listen-read'))
        self.assertLess(tb.read_minutes(190, 'listen-read'), tb.read_minutes(190, 'core'))
        self.assertEqual(tb.over_at(15), 18)


class Db(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                        patch.dict(os.environ, {'FLOW_COOKIE_SECURE': '0'})]
        for p in self.patches:
            p.start()
        db_seed.init()
        with app.db() as c:
            c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('lin', 'x'))
            self.uid = c.execute("SELECT id FROM users WHERE username='lin'").fetchone()[0]
            vs.save_plan(c, self.uid, {'book': 'mid', 'daily_new': 10, 'retention': 0.9})

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def path(self, c, minutes, goal='work', **kw):
        nx.save_profile(c, self.uid, {'level': 'B1', 'goal': goal, 'themes': [], 'minutes': minutes, **kw})
        return nx.home(c, self.uid)['path']


class PlanTests(Db):
    def test_every_step_says_its_minutes_part_and_group_and_only_must_counts(self):
        with app.db() as c:
            for m in nx.MINUTES:
                p = self.path(c, m)
                must = [s for s in p['steps'] if s['group'] == 'must']
                extra = [s for s in p['steps'] if s['group'] == 'extra']
                self.assertEqual(p['total'], len(must))
                self.assertEqual(p['done'], sum(1 for s in must if s['done']))
                self.assertEqual(p['must_minutes'], sum(s['minutes'] for s in must))
                self.assertLessEqual(len(extra), sk.EXTRA)
                self.assertEqual(p['budget'], tb.budget(m))
                for s in p['steps']:
                    self.assertIsInstance(s['minutes'], int)
                    self.assertIn(s['group'], ('must', 'extra', 'week'))
                    self.assertTrue(s['part'] in tb.PARTS or s['part'] == 'week')
                    self.assertNotRegex(s['sub'], r'\d+\s*分钟')  # the page writes the minutes, once (a title may say 十分钟)
                self.assertEqual([s['key'] for s in must[:1]], ['review'])  # words first, always 必做
                self.assertIn('read', [s['key'] for s in must])  # today's text, always 必做
                # 必做 first, then 还有时间的话, then 本周任务
                groups = [s['group'] for s in p['steps']]
                self.assertEqual(groups, sorted(groups, key=('must', 'extra', 'week').index))

    def test_besides_words_and_the_text_must_steps_fit_their_part(self):
        with app.db() as c:
            for m in nx.MINUTES:
                p, b = self.path(c, m), tb.budget(m)
                used = {}
                for s in p['steps']:
                    if s['group'] == 'must' and s['part'] not in ('words', 'read'):
                        used[s['part']] = used.get(s['part'], 0) + s['minutes']
                for part, mins in used.items():
                    self.assertLessEqual(mins, b[part] + 1, (m, part))

    def test_five_minutes_is_the_words_and_one_listen_of_todays_text(self):
        with app.db() as c:
            p = self.path(c, 5)
            must = [s for s in p['steps'] if s['group'] == 'must']
            self.assertEqual([s['key'] for s in must], ['review', 'read'])
            read = must[1]
            self.assertEqual((read['mode'], read['mode_label']), ('glance', '只听一遍，或只读一段'))
            # one step of the text is enough on a five-minute day
            c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,'listen',?)",
                      (self.uid, read['href'].split('/')[2], time.time()))
            c.commit()
            self.assertTrue(next(s for s in nx.home(c, self.uid)['path']['steps'] if s['key'] == 'read')['done'])

    def test_with_two_minutes_for_output_one_modelled_sentence_is_must_and_the_task_waits(self):
        with app.db() as c:
            p = self.path(c, 15)
            must = {s['key']: s for s in p['steps'] if s['group'] == 'must'}
            self.assertIn('model', must)
            self.assertEqual((must['model']['title'], must['model']['minutes']), ('仿写一句', 2))
            self.assertTrue(must['model']['href'].endswith('/output'))
            self.assertTrue(any(s['group'] == 'extra' and s['part'] in ('output', 'other') for s in p['steps']))
            # at 45 minutes the weak skill's own task is 必做
            p = self.path(c, 45)
            self.assertNotIn('model', [s['key'] for s in p['steps']])
            self.assertTrue(any(s['group'] == 'must' and s['part'] == 'output' for s in p['steps']))

    def test_ten_minutes_keeps_output_out_of_must(self):
        with app.db() as c:
            p = self.path(c, 10)
            self.assertFalse(any(s['group'] == 'must' and s['part'] == 'output' for s in p['steps']))
            self.assertTrue(any(s['group'] == 'extra' and s['part'] == 'output' for s in p['steps']))

    def test_the_weekly_exam_set_is_this_weeks_task_and_a_newcomer_may_skip_it(self):
        with app.db() as c:
            p = self.path(c, 15, goal='exam')
            wk = [s for s in p['steps'] if s['group'] == 'week']
            self.assertEqual([s['key'] for s in wk], ['exam'])
            self.assertIn('摸底，可以跳过', wk[0]['sub'])
            self.assertNotIn('exam', [s['key'] for s in p['steps'] if s['group'] != 'week'])
            self.assertEqual(p['total'], len([s for s in p['steps'] if s['group'] == 'must']))  # not counted
            c.execute('UPDATE next_profiles SET created=? WHERE user_id=?', (time.time() - 10 * 86400, self.uid)); c.commit()
            self.assertNotIn('摸底', next(s for s in nx.home(c, self.uid)['path']['steps'] if s['key'] == 'exam')['sub'])

    def test_the_exam_drill_takes_its_minutes_from_output_and_relisten_once_it_exists(self):
        calls = []

        def drill(c, uid, minutes, now=None):
            calls.append(minutes)
            return {'key': 'exam-drill', 'title': '考试小练：阅读一篇', 'sub': '四级阅读，4 题', 'href': '#/exam/cet4/drill', 'done': False, 'minutes': minutes}
        with app.db() as c, patch.object(ex, 'drill_step', drill, create=True):
            p = self.path(c, 30, goal='exam')
            self.assertEqual(p['budget'], tb.budget(30, exam=True))
            st = next(s for s in p['steps'] if s['key'] == 'exam-drill')
            self.assertEqual((st['group'], st['part'], st['minutes']), ('must', 'exam', 6))
            self.assertEqual(calls[-1], 6)
            self.assertFalse(any(s['group'] == 'must' and s['part'] == 'relisten' for s in p['steps']))
            p = self.path(c, 30, goal='work')  # not preparing for an exam: the usual day
            self.assertNotIn('exam-drill', [s['key'] for s in p['steps']])
            self.assertEqual(p['budget'], tb.budget(30))

    def test_the_words_cap_goes_to_vocab_service_once_it_takes_one(self):
        seen = []
        real = vs.counts

        def capped(c, uid, now=None, cap=None):
            seen.append(cap)
            return real(c, uid, now)
        with app.db() as c:
            with patch.object(vs, 'counts', capped):
                self.path(c, 20)
            self.assertEqual(seen[-1], tb.budget(20)['words'])


    def test_four_grammar_questions_once_the_plan_is_done(self):
        import grammar_bank as GB
        with app.db() as c:
            self.path(c, 30)
            m, code = GB.mix(c, self.uid, most=4)
            self.assertEqual(code, 200)
            self.assertLessEqual(len(m['items']), 4)
            self.assertGreater(len(m['items']), 0)


class StudiedTests(Db):
    def test_todays_minutes_come_from_the_records_and_long_gaps_do_not_count(self):
        day = at(2026, 11, 25, 0, 0)
        with app.db() as c:
            card = c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due) VALUES(?,'a','a','word',?,?)", (self.uid, day, day)).lastrowid
            for k in range(11):  # 08:00 to 08:10, an answer a minute: ten minutes and the minute before the first
                c.execute('INSERT INTO next_reviews(user_id,card,rating,created) VALUES(?,?,3,?)', (self.uid, card, at(2026, 11, 25, 8, k)))
            c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,'p','read',?)", (self.uid, at(2026, 11, 25, 12, 0)))  # a sitting at noon
            c.commit()
            self.assertEqual(ps.active_minutes(c, self.uid, day, day + 86400), 12)
            c.execute("INSERT INTO next_exam_results(user_id,exam,paper,score,total,parts,seconds,created) VALUES(?,'cet4','x',1,2,'{}',900,?)",
                      (self.uid, at(2026, 11, 25, 20, 0)))  # an exam set counts its own fifteen minutes
            c.commit()
            self.assertEqual(ps.active_minutes(c, self.uid, day, day + 86400), 27)
            self.assertEqual(ps.active_minutes(c, self.uid, day + 86400, day + 2 * 86400), 0)

    def test_past_the_minutes_by_a_fifth_the_plan_says_so_until_must_is_done(self):
        now = at(2026, 11, 25, 10, 0)
        with app.db() as c:
            self.path(c, 5)
            card = c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due) VALUES(?,'b','b','word',?,?)", (self.uid, 0, 0)).lastrowid
            for k in range(5):  # 09:56 to 10:00, an answer a minute: five minutes, not yet six
                c.execute('INSERT INTO next_reviews(user_id,card,rating,created) VALUES(?,?,3,?)', (self.uid, card, at(2026, 11, 25, 9, 56 + k) if k < 4 else now))
            c.commit()
            p = sk.daily_path(c, self.uid, nx.home(c, self.uid), now)
            self.assertEqual((p['studied'], p['over']), (5, False))
            c.execute('INSERT INTO next_reviews(user_id,card,rating,created) VALUES(?,?,3,?)', (self.uid, card, at(2026, 11, 25, 9, 55)))
            c.commit()
            p = sk.daily_path(c, self.uid, nx.home(c, self.uid), now)
            self.assertEqual(p['studied'], 6)
            self.assertEqual(p['over'], p['done'] < p['total'])


class BackTests(Db):
    """回归模式 (r28 第 2 段): three days or more away, the day back is short."""
    PID = 'v5-science-b2-noise-cancelling'

    def setUp(self):
        super().setUp()
        self.now = time.time()
        with app.db() as c:
            nx.save_profile(c, self.uid, {'level': 'B1', 'goal': 'work', 'themes': [], 'minutes': 30})
            c.execute('DELETE FROM next_cards WHERE user_id=?', (self.uid,))
            for k in range(100):  # 100 words due, from before the break
                c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due,state,stability) VALUES(?,?,?,'word',?,?,'review',5)",
                          (self.uid, f'w{k}', f'w{k}', self.now - 30 * 86400, self.now - 5 * 86400))
            c.commit()

    def step(self, c, pid, step, days_ago):
        c.execute('INSERT OR IGNORE INTO next_progress(user_id,pack,step,created) VALUES(?,?,?,?)', (self.uid, pid, step, self.now - days_ago * 86400))
        c.commit()

    def plan(self, c, counts=None):
        """The plan with vocab_service.counts as it was before it sized the day's share (no cap: one round of 40 here),
        or as given."""
        real = vs.counts.__wrapped__ if hasattr(vs.counts, '__wrapped__') else vs.counts

        def old(c, uid, now=None, cap=None):  # cap: nx.stats passes the word cap since 2026-11-26; the old counts had none
            r = real(c, uid, now)
            return {k: v for k, v in r.items() if k not in ('catch_up', 'later', 'cap')}
        with patch.object(vs, 'counts', counts or old):
            return sk.daily_path(c, self.uid, nx.home(c, self.uid), self.now)

    def test_with_the_days_share_from_vocab_service_the_backlog_says_how_many_days(self):
        real = vs.counts

        def share(c, uid, now=None, cap=None):  # vocab_service once it sizes the day's share (r28 第 3 段, 语流 11)
            r = real(c, uid, now)
            return {**r, 'due': 40, 'new': 0, 'minutes': 6, 'later': 60, 'catch_up': {'left': 60, 'days': 5}, 'cap': cap}
        with app.db() as c:
            self.step(c, self.PID, 'listen', 10)
            p = self.plan(c, share)
            w = p['steps'][0]
            self.assertEqual((w['title'], w['sub'], w['minutes'], w['done']), ('单词：先复习最容易忘的 40 个', '补积压：还剩 60 个，大约 5 天补完', 6, False))
            self.assertEqual(p['back'], {'days': 9, 'left': 60, 'catch_days': 5})

            def ordinary(c, uid, now=None, cap=None):
                return {**real(c, uid, now), 'due': 12, 'new': 3, 'minutes': 5, 'later': 30, 'catch_up': None, 'cap': cap, 'new_paused': False}
            self.step(c, 'other-pack', 'listen', 1)  # yesterday: an ordinary day, the rest of the reviews later
            p = self.plan(c, ordinary)
            self.assertIsNone(p['back'])
            self.assertEqual(p['steps'][0]['sub'], '还有 30 个复习留到之后几天')
            p = self.plan(c, lambda c, uid, now=None, cap=None: {**ordinary(c, uid, now, cap), 'new_paused': True})
            self.assertEqual(p['steps'][0]['sub'], '还有 30 个复习留到之后几天 · 新词明天继续')

    def test_after_nine_days_away_one_round_of_words_and_a_text_nothing_else(self):
        with app.db() as c:
            self.step(c, self.PID, 'listen', 10)
            p = self.plan(c)
            self.assertEqual(p['back']['days'], 9)
            self.assertTrue(set(s['key'] for s in p['steps'] if s['group'] != 'week') <= set(sk.BACK_KEEP))
            self.assertFalse([s for s in p['steps'] if s['group'] == 'extra'])
            w = p['steps'][0]
            self.assertEqual((w['key'], w['title'], w['done']), ('review', '单词：先复习最该复习的 40 个', False))
            self.assertEqual(w['minutes'], vs.minutes_for(40, 0, vs.answer_seconds(c, self.uid, self.now)))
            self.assertEqual(p['back']['left'], vs.counts(c, self.uid, self.now)['due'] - 40)
            # the text read half way before the break comes back
            self.assertEqual(next(s for s in p['steps'] if s['key'] == 'read')['href'], f'#/m/{self.PID}')

    def test_the_round_is_done_after_forty_words_answered_today(self):
        with app.db() as c:
            self.step(c, self.PID, 'listen', 10)
            ids = [r[0] for r in c.execute('SELECT id FROM next_cards WHERE user_id=? ORDER BY id LIMIT 40', (self.uid,))]
            answered = max(self.now - 60, sk._day_start(self.now))  # a minute ago, but today also just after midnight
            for i in ids:
                c.execute("INSERT INTO next_reviews(user_id,card,rating,created) VALUES(?,?,'good',?)", (self.uid, i, answered))
                c.execute('UPDATE next_cards SET due=? WHERE id=?', (self.now + 5 * 86400, i))
            c.commit()
            p = self.plan(c)
            w = p['steps'][0]
            self.assertTrue(w['done'])
            self.assertEqual(p['back']['left'], 60)
            self.assertIsNotNone(p['back'])  # still the day back after studying today

    def test_with_nothing_half_read_a_text_a_level_easier(self):
        with app.db() as c:
            for st in ('listen', 'read', 'check', 'output'):
                self.step(c, self.PID, st, 10)
            read = next(s for s in self.plan(c)['steps'] if s['key'] == 'read')
            self.assertIn('低一级（A2）', read['sub'])

    def test_yesterday_or_never_is_not_a_day_back(self):
        with app.db() as c:
            self.assertIsNone(self.plan(c)['back'])  # a new learner
            self.step(c, self.PID, 'listen', 3)  # two days missed
            self.assertIsNone(self.plan(c)['back'])
            self.step(c, 'other-pack', 'listen', 1)
            self.assertIsNone(self.plan(c)['back'])

    def test_days_of_only_listening_on_the_way_are_not_days_away_on_the_beta(self):
        with app.db() as c:
            self.step(c, self.PID, 'listen', 6)
            c.execute('INSERT INTO next_heard(user_id,day,lesson,kind,ref,word,count,seconds,created) VALUES(?,?,?,?,?,?,?,?,?)',
                      (self.uid, 'yesterday', 'w:1', 'words', '1', 'quiet', 1, 300, self.now - 86400))
            c.commit()
            with patch.object(nx, 'phase1', return_value=True):
                self.assertIsNone(self.plan(c)['back'])
            with patch.object(nx, 'phase1', return_value=False):
                self.assertEqual(self.plan(c)['back']['days'], 5)


class FiveMinuteTests(Db):
    """5 分钟的日子 (r29, the user's pick 2026-11-26): words and 听两句、答一句 take turns by study day (B2's rule)."""
    def setUp(self):
        super().setUp()
        self.ready = patch.object(sk, '_two_ready', lambda: True); self.ready.start()  # two_lines (B7) is there

    def tearDown(self):
        self.ready.stop(); super().tearDown()

    def test_without_two_lines_five_minutes_stay_a_words_day(self):
        now = time.time()
        with app.db() as c, patch.object(sk, '_two_ready', lambda: False):
            self.path(c, 5)
            self.review_at(c, now - 86400)
            self.assertNotIn('two', [s['key'] for s in self.plan(c, now)['steps']])
    def review_at(self, c, t):
        cid = c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due) VALUES(?,?,?,'word',?,?)", (self.uid, f'w{t}', f'w{t}', t, t)).lastrowid
        c.execute("INSERT INTO next_reviews(user_id,card,rating,created) VALUES(?,?,'good',?)", (self.uid, cid, t)); c.commit()

    def plan(self, c, now=None):
        return sk.daily_path(c, self.uid, nx.home(c, self.uid), now or time.time())

    def test_the_use_day_budget(self):
        b = tb.budget(5, use_day=True)
        self.assertEqual((b['words'], b['read'], b['output'], b['use_day']), (0, 2, 3, True))
        self.assertEqual(sum(b[p] for p in tb.PARTS), 5)
        self.assertFalse(tb.budget(10, use_day=True)['use_day'])  # only at 5 minutes

    def test_words_one_study_day_then_two_lines_the_next(self):
        now = time.time()
        with app.db() as c:
            self.path(c, 5)
            p = self.plan(c, now)  # no review yet: a words day
            self.assertEqual([s['key'] for s in p['steps'] if s['group'] == 'must'][:1], ['review'])
            self.assertNotIn('two', [s['key'] for s in p['steps']])
            self.review_at(c, now - 86400)  # words yesterday: today the use day
            p = self.plan(c, now)
            must = {s['key']: s for s in p['steps'] if s['group'] == 'must'}
            self.assertIn('two', must)
            self.assertEqual((must['two']['title'], must['two']['minutes'], must['two']['href'].startswith('#/two/')), ('听两句、答一句', 3, True))
            self.assertEqual(next(s['group'] for s in p['steps'] if s['key'] == 'review'), 'extra')  # words if they want
            self.assertIn('单词留到下次', p['note'])
            # studied yesterday without words (the last review three days ago): a words day, before the catch-up line
            c.execute('DELETE FROM next_reviews'); c.commit()
            self.review_at(c, now - 3 * 86400)
            c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,'p','read',?)", (self.uid, now - 86400)); c.commit()
            p = self.plan(c, now)
            self.assertNotIn('two', [s['key'] for s in p['steps']])
            self.assertEqual(p['note'], '')

    def test_a_words_day_holds_two_days_share_and_records_off_take_turns_by_date(self):
        seen = []
        real = vs.counts

        def capped(c, uid, now=None, cap=None):
            seen.append(cap)
            return real(c, uid, now)
        now = time.time()
        with app.db() as c, patch.object(vs, 'counts', capped):
            self.path(c, 5)
            self.plan(c, now)
            self.assertEqual(seen[-1], 2 * tb.TABLE[5]['words'])
            c.execute('UPDATE next_profiles SET personalize=0 WHERE user_id=?', (self.uid,)); c.commit()
            import progress_service as ps
            use = ps._local(now).date().toordinal() % 2 == 1
            self.assertEqual('two' in [s['key'] for s in self.plan(c, now)['steps']], use)

    def test_the_answer_is_marked_by_two_lines_and_ticks_the_step(self):
        import types
        fake = types.ModuleType('two_lines')
        fake.ask = lambda c, uid, data: ({'result': {'question': 'What would you say?', 'zh': '你会怎么说？', 'hint': 'Sorry, I…'}}, 200)
        def check(c, uid, data, on_complete):
            result = dict(fake.result, assisted=data.get('assisted'))
            on_complete(result, 'two-test-request')
            return {'result': result}, 200

        fake.check = check
        fake.result = {'met': 'met', 'note': '意思到了', 'better': "It [[doesn't work for me]].", 'save': "doesn't work for me"}
        now = time.time()
        with app.db() as c:
            self.path(c, 5)
            self.review_at(c, now - 86400)
            step = next(s for s in self.plan(c, now)['steps'] if s['key'] == 'two')
            pid = step['href'].split('/')[2]
            with patch.dict(sys.modules, {'two_lines': fake}):
                self.assertEqual(nx.post(c, self.uid, '/api/next/two/ask', {'pack': pid, 'i': 0})[1], 200)
                out, st = nx.post(c, self.uid, '/api/next/two/check', {'pack': pid, 'i': 0, 'text': 'Sorry, I cannot.', 'assisted': False})
            self.assertEqual((st, out['result']['met']), (200, 'met'))
            self.assertTrue(next(s for s in self.plan(c, time.time())['steps'] if s['key'] == 'two')['done'])
            ev = c.execute("SELECT skill, kind, score FROM next_skill_events WHERE user_id=? AND kind='two'", (self.uid,)).fetchone()
            self.assertEqual(tuple(ev), ('writing', 'two', 1.0))
            fake.result = {'met': 'not_yet', 'note': '没听清', 'better': '', 'save': '', 'heard_nothing': True}
            with patch.dict(sys.modules, {'two_lines': fake}):  # nothing heard is no answer: no second event
                self.assertEqual(nx.post(c, self.uid, '/api/next/two/check', {'pack': pid, 'i': 0, 'text': 'Sorry, I cannot.'})[1], 200)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM next_skill_events WHERE user_id=? AND kind='two'", (self.uid,)).fetchone()[0], 1)
            with patch.dict(sys.modules, {'two_lines': None}):
                self.assertEqual(nx.post(c, self.uid, '/api/next/two/check', {'pack': pid})[1], 503)  # not there yet: said so
        self.assertIn('/api/next/two/check', app.AUDIO_PATHS)
        self.assertIn('/api/next/two/check', nx.AI_PATHS)

    def test_the_page_and_the_guide(self):
        for s in ('function twoView', 'function twoPair', "api('/api/next/two/ask'", "api('/api/next/two/check'", '给我一点提示', 'aiTag()',
                  "aiVoiceNote('朗读由 AI 合成')", '✦ AI 点评', '意思还没到', '撤销', "name === 'two'", 'tp-note', 'x.heard_nothing'):
            self.assertTrue(s in JS, s)
        for s in ('.two-listen', '.two-fb'):
            self.assertTrue(s in CSS, s)
        for s in ('单词和表达轮着来', '听两句、答一句', '给我一点提示', '转成的文字不保存'):
            self.assertTrue(s in GUIDE, s)


class MineTests(Db):
    """练我自己的材料 (r29): 今日's third row, next_service.mine."""
    BODY = ('Our group will present a plan to recycle more on campus. First, we counted the bins in every building. '
            'Then we asked students why they throw bottles away. Most said the bins were too far. Our plan puts small bins '
            'near every classroom and a big one by the gate. We hope the school will try it for one month.')

    def article(self, c, title, extra=''):
        import import_service as im
        with patch('tts_service.start_pack', lambda *a: None):
            body, st = im.save(c, self.uid, {'title': title, 'text': self.BODY + extra})
        self.assertEqual(st, 200, body)
        return body['id']

    def test_none_then_the_newest_then_the_one_in_progress_then_the_next_unfinished(self):
        with app.db() as c:
            self.assertEqual(nx.mine(c, self.uid), {'count': 0, 'item': None})
            old = self.article(c, '小组展示：校园回收计划')
            time.sleep(0.01)
            new = self.article(c, 'Interview answers', ' I also want to add one more idea.')
            m = nx.mine(c, self.uid)
            self.assertEqual((m['count'], m['item']['id'], m['item']['started']), (2, new, False))
            c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,'read',?)", (self.uid, old, time.time())); c.commit()
            m = nx.mine(c, self.uid)['item']
            self.assertEqual((m['id'], m['title'], m['started'], m['steps']), (old, '小组展示：校园回收计划', True, ['read']))
            self.assertTrue(m['words'] > 40)
            c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,'output',?)", (self.uid, old, time.time())); c.commit()
            self.assertEqual(nx.mine(c, self.uid)['item']['id'], new)  # finished: the next one not finished
            c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,'output',?)", (self.uid, new, time.time())); c.commit()
            self.assertEqual(nx.mine(c, self.uid), {'count': 2, 'item': None})  # all done: 今日 asks for a new one
            self.assertIn('mine', nx.home(c, self.uid))

    def test_with_the_records_switch_off_simply_the_newest(self):
        with app.db() as c:
            old = self.article(c, 'Old notes')
            time.sleep(0.01)
            new = self.article(c, 'New notes', ' One more line here.')
            c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,'read',?)", (self.uid, old, time.time())); c.commit()
            self.assertEqual(nx.mine(c, self.uid, {'personalize': False})['item']['id'], new)
            self.assertEqual(nx.mine(c, self.uid, {'personalize': True})['item']['id'], old)


class WeakSpotTests(Db):
    """弱项位 (第一期): from 10 minutes a day 必做 holds one exercise of the weakest skill."""

    def setUp(self):
        super().setUp()
        self.flag = patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}); self.flag.start()
        nx.phase1_use('')

    def tearDown(self):
        self.flag.stop(); nx.phase1_use('')
        super().tearDown()

    def weak(self, c, skill, idx=10):
        import ability_radar as ar
        for k, _ in ar.DIMS:
            ar.record(c, self.uid, k, idx if k == skill else 90)

    def must(self, p):
        return {s['key']: s for s in p['steps'] if s['group'] == 'must'}

    def test_the_budget_at_ten_drops_the_questions_and_an_exam_day_shortens_the_drill(self):
        b = tb.budget(10, weak=True)
        self.assertEqual((b['weak'], b['read_mode']), (True, 'listen-read'))
        self.assertEqual((tb.budget(10)['weak'], tb.budget(10)['read_mode'], tb.budget(5, weak=True)['weak']), (False, 'core', False))
        self.assertEqual(tb.budget(20, weak=True)['read_mode'], 'core')
        self.assertEqual([tb.budget(m, exam=True, weak=True)['exam'] for m in (10, 20, 30)], [1, 3, 4])

    def test_each_weak_skill_has_its_exercise_in_the_days_must(self):
        want = {'listening': 'dictate', 'reading': 'easy', 'speaking': 'two', 'writing': 'model', 'grammar': 'grammar', 'vocab': 'confuse'}
        for skill, key in want.items():
            with app.db() as c:
                c.execute('DELETE FROM next_assess'); c.execute('DELETE FROM next_focus_day'); c.commit()
                self.weak(c, skill)
                for minutes in (10, 20, 45):
                    p = self.path(c, minutes)
                    weak = [s for s in p['steps'] if s.get('weak')]
                    self.assertEqual([(s['key'], s['group'], s['weak']) for s in weak], [(key, 'must', skill)], (skill, minutes))
                    self.assertTrue(weak[0]['title'].startswith('弱项：'))
                    self.assertEqual(len([s for s in p['steps'] if s['key'] == key]), 1, (skill, minutes))

    def test_ten_minutes_reads_without_the_questions_and_the_step_is_done_by_reading(self):
        with app.db() as c:
            self.weak(c, 'writing')
            read = self.must(self.path(c, 10))['read']
            self.assertEqual(read['mode'], 'listen-read')
            c.execute("INSERT INTO next_progress VALUES(?,?,?,?)", (self.uid, read['href'].split('/')[-1], 'read', time.time())); c.commit()
            self.assertTrue(self.must(self.path(c, 10))['read']['done'])

    def test_the_skill_chosen_for_the_day_stays_until_tomorrow(self):
        import ability_radar as ar
        with app.db() as c:
            self.weak(c, 'listening')
            self.assertIn('dictate', self.must(self.path(c, 10)))
            ar.record(c, self.uid, 'listening', 100); ar.record(c, self.uid, 'reading', 1)  # marked by rule: the last test is what counts
            self.assertIn('dictate', self.must(self.path(c, 10)))
            self.assertEqual(ar.todays_focus(c, self.uid, time.time() + 86400), 'reading')

    def test_the_days_choices_are_kept_30_days_exported_and_gone_with_the_account(self):
        import ability_radar as ar, account_data, json
        now = time.time()
        with app.db() as c:
            for ago in (29, 31):
                c.execute('INSERT INTO next_focus_day VALUES(?,?,?)', (self.uid, nx._day(now - ago * 86400), 'writing'))
            c.commit()
            self.assertEqual(ar.focus_prune(c, now), 1)
            self.assertEqual([r[0] for r in c.execute('SELECT day FROM next_focus_day')], [nx._day(now - 29 * 86400)])
            out = json.loads(account_data.records(c, {'id': self.uid, 'admin': 0}))
            self.assertEqual(len(out['tables']['next_focus_day']), 1)
            account_data.forget(c, self.uid)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM next_focus_day').fetchone()[0], 0)

    def test_no_weak_spot_without_the_switch_the_records_or_the_minutes(self):
        with app.db() as c:
            self.assertFalse([s for s in self.path(c, 10)['steps'] if s.get('weak')])  # nothing to go on yet
            self.assertEqual(self.must(self.path(c, 10))['read']['mode'], 'core')
            self.weak(c, 'writing')
            self.assertFalse([s for s in self.path(c, 5)['steps'] if s.get('weak')])
            self.assertEqual(nx.set_personalize(c, self.uid, {'on': False})[1], 200)
            self.assertFalse([s for s in self.path(c, 10)['steps'] if s.get('weak')])
            nx.set_personalize(c, self.uid, {'on': True})
            with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
                nx.phase1_use('')
                p = self.path(c, 10)
                self.assertFalse([s for s in p['steps'] if s.get('weak')])
                self.assertEqual(self.must(p)['read']['mode'], 'core')

    def test_at_ten_minutes_the_drill_waits_under_spare_time(self):
        with app.db() as c:
            self.weak(c, 'writing')
            p = self.path(c, 10, goal='exam', exam='cet4')
            self.assertEqual([s['key'] for s in p['steps'] if s['group'] == 'must'], ['review', 'read', 'model'])
            self.assertEqual(next(s['group'] for s in p['steps'] if s['key'] == 'exam-drill'), 'extra')

    def test_an_exam_day_keeps_the_drill_beside_the_weak_spot(self):
        with app.db() as c:
            self.weak(c, 'writing')
            m = self.must(self.path(c, 15, goal='exam', exam='cet4'))
            self.assertIn('model', m)
            self.assertIn('exam-drill', m)


class ReciteStepTests(WeakSpotTests):
    """背稿 in today's plan: a text with a day is a step until then, in the weak spot's place."""

    def step(self, state='todo', left=3, **kw):
        import recite
        return patch.object(recite, 'recite_today', return_value={'title': 'My speech', 'minutes': 15, 'days_left': left, 'open': '#/recite/1', 'state': state, **kw})

    def test_it_is_a_must_step_in_the_weak_spots_place_and_only_saying_it_ticks_it(self):
        with app.db() as c:
            self.weak(c, 'writing')
            for state, done, heard in (('todo', False, False), ('heard', False, True), ('done', True, False)):
                with self.step(state):
                    p = self.path(c, 10)
                    m = self.must(p)
                    self.assertEqual(list(m), ['review', 'read', 'recite'], state)
                    self.assertEqual((m['recite']['title'], m['recite']['sub'], m['recite']['minutes'], m['recite']['done'], m['recite']['heard']),
                                     ('背稿：My speech', '还有 3 天上台', 5, done, heard))
                    self.assertFalse([s for s in p['steps'] if s.get('weak')])
                    self.assertEqual(m['read']['mode'], 'listen-read')

    def test_its_minutes_are_cut_to_what_the_day_has_left_but_never_under_five(self):
        with app.db() as c, self.step():
            for minutes in (10, 15, 30, 60):
                p = self.path(c, minutes)
                spare = minutes - sum(s['minutes'] for s in p['steps'] if s['key'] in ('review', 'read'))
                self.assertEqual(self.must(p)['recite']['minutes'], min(15, max(5, spare)), minutes)

    def test_five_minutes_leaves_it_for_spare_time_and_the_day_itself_says_so(self):
        with app.db() as c, self.step(left=0):
            p = self.path(c, 5)
            s = next(s for s in p['steps'] if s['key'] == 'recite')
            self.assertEqual((s['group'], s['sub']), ('extra', '今天上台'))

    def test_without_the_switch_the_plan_is_as_before(self):
        with app.db() as c, self.step():
            with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
                nx.phase1_use('')
                self.assertNotIn('recite', [s['key'] for s in self.path(c, 15)['steps']])

    def test_saying_it_is_a_study_day(self):
        with app.db() as c:
            before = ps.study_days(c, self.uid)
            rid = c.execute("INSERT INTO next_recite(user_id,pack,purpose,strict,created) VALUES(?,'v5-science-b2-noise-cancelling','speech','word',?)", (self.uid, time.time())).lastrowid
            c.execute("INSERT INTO next_recite_tries(user_id, recite, para, method, ok, created) VALUES(?,?,NULL,'full',1,?)", (self.uid, rid, time.time() - 3 * 86400))
            self.assertEqual(len(ps.study_days(c, self.uid) - before), 1)
            self.assertEqual(sk.report(c, self.uid)['days'], len(ps.study_days(c, self.uid, time.time() - 6 * 86400)))


# the weak spot's own tests are not run a second time through the subclass
for _name in [n for n in dir(WeakSpotTests) if n.startswith('test_')]:
    setattr(ReciteStepTests, _name, None)


class ListenFieldTests(Db):
    """按场景学 2c: which of today's steps can be done by ear, and what has been heard."""

    def setUp(self):
        super().setUp()
        self.flag = patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}); self.flag.start()
        nx.phase1_use('')

    def tearDown(self):
        self.flag.stop(); nx.phase1_use('')
        super().tearDown()

    def test_words_and_todays_text_can_be_heard_and_hearing_ticks_nothing(self):
        import relisten_service as rl
        with app.db() as c:
            p = self.path(c, 15)
            got = {s['key']: s['listen'] for s in p['steps']}
            self.assertEqual((got['review'], got['read']), ({'heard': False}, {'heard': False}))
            self.assertIsNone(got['model'])
            self.assertEqual(p['listen'], {'lengths': [10, 20], 'default': 10, 'desk_left': 1})
            read = next(s for s in p['steps'] if s['key'] == 'read')['href'].split('/')[2]
            card = c.execute('SELECT id FROM next_cards WHERE user_id=? LIMIT 1', (self.uid,)).fetchone()
            items = [{'kind': 'listen', 'pack': read, 'count': 1, 'seconds': 60}]
            if card:
                items.append({'kind': 'words', 'card': card[0], 'count': 3, 'seconds': 20})
            self.assertEqual(rl.heard_record(c, self.uid, {'lesson': 'lesson-field-1', 'items': items})[1], 200)
            p2 = self.path(c, 15)
            steps = {s['key']: s for s in p2['steps']}
            self.assertEqual((steps['read']['listen'], steps['read']['done']), ({'heard': True}, False))
            self.assertEqual(steps['review']['listen'], {'heard': bool(card)})
            self.assertEqual(p2['done'], p['done'])
            self.assertEqual(self.path(c, 20)['listen']['default'], 20)

    def test_the_switch_off_leaves_the_plan_as_it_was(self):
        with app.db() as c, patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('')
            p = self.path(c, 15)
            self.assertNotIn('listen', p)
            self.assertFalse([s for s in p['steps'] if 'listen' in s])


class MainLineTests(Db):
    """今天这一件: the day as four steps, from what the plan already knows."""

    def setUp(self):
        super().setUp()
        self.flag = patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}); self.flag.start()
        nx.phase1_use('')

    def tearDown(self):
        self.flag.stop(); nx.phase1_use('')
        super().tearDown()

    def line(self, c, minutes=15):
        return self.path(c, minutes)['line']

    def test_five_minutes_ends_after_words_and_one_listen(self):
        self.check_short_day(5, 'listen')

    def test_return_day_ends_without_extra_listening_or_speaking(self):
        self.check_short_day(15, 'check', returning=True)

    def check_short_day(self, minutes, step, returning=False):
        with app.db() as c:
            if returning:
                c.execute("INSERT INTO next_progress VALUES(?,?,'read',?)",
                          (self.uid, BackTests.PID, time.time() - 4 * 86400))
            before = self.path(c, minutes)
            if returning:
                self.assertEqual(before['back']['days'], 3)
            must = [s for s in before['steps'] if s['group'] == 'must']
            self.assertEqual([s['key'] for s in must], ['review', 'read'])
            pid = must[1]['href'].split('/')[2]
            for _ in range(6):
                cards = vs.queue(c, self.uid)['items']
                if not cards:
                    break
                for card in cards:
                    vs.rate(c, self.uid, {'id': card['id'], 'rating': 'good'})
            c.execute('INSERT INTO next_progress VALUES(?,?,?,?)', (self.uid, pid, step, time.time()))
            c.commit()
            after = nx.home(c, self.uid)['path']
            self.assertEqual((after['done'], after['total']), (2, 2))
            self.assertIsNone(after.get('line', {}).get('next'))
            self.assertNotIn('line', after)
            self.assertNotIn('line', before)
            self.assertIn('listen', after)

    def test_beta_guest_has_no_personal_plan(self):
        with app.db() as c:
            self.assertNotIn('path', nx.home(c, None))

    def test_four_steps_in_a_fixed_order_and_the_text_is_one_text(self):
        with app.db() as c:
            line = self.line(c)
            self.assertEqual([s['key'] for s in line['steps']], ['review', 'read', 'listen', 'speak'])
            self.assertEqual(line['next'], 'review' if not line['steps'][0]['state'] == 'done' else 'read')
            read, listen, speak = (next(s for s in line['steps'] if s['key'] == k) for k in ('read', 'listen', 'speak'))
            self.assertEqual(read['href'].split('/')[2], listen['href'].split('/')[2])  # ② and ③ are the same text
            self.assertEqual(speak['href'], '#/two/' + read['href'].split('/')[2])
            self.assertFalse(line['done'])

    def test_each_step_is_done_by_what_the_learner_did_and_only_then(self):
        with app.db() as c:
            line = self.line(c)
            pid = next(s for s in line['steps'] if s['key'] == 'read')['href'].split('/')[2]
            for step in ('listen',):
                c.execute('INSERT INTO next_progress VALUES(?,?,?,?)', (self.uid, pid, step, time.time()))
            c.commit()
            state = {s['key']: s['state'] for s in self.line(c)['steps']}
            self.assertEqual((state['listen'], state['read']), ('done', 'todo'))
            c.execute('INSERT INTO next_progress VALUES(?,?,?,?)', (self.uid, pid, 'check', time.time()))
            c.execute("INSERT INTO next_skill_events(user_id,skill,kind,score,created) VALUES(?,'speaking','two',0.8,?)", (self.uid, time.time()))
            c.commit()
            line = self.line(c)
            self.assertEqual({s['key']: s['state'] for s in line['steps']}['read'], 'done')
            self.assertEqual({s['key']: s['state'] for s in line['steps']}['speak'], 'done')

    def test_listening_to_the_text_in_the_player_is_heard_not_done(self):
        import relisten_service as rl
        with app.db() as c:
            pid = next(s for s in self.line(c)['steps'] if s['key'] == 'listen')['href'].split('/')[2]
            rl.heard_record(c, self.uid, {'lesson': 'lesson-line-0001', 'items': [{'kind': 'listen', 'pack': pid, 'count': 1, 'seconds': 60}]})
            self.assertEqual(next(s for s in self.line(c)['steps'] if s['key'] == 'listen')['state'], 'heard')

    def test_the_first_week_is_the_accounts_age(self):
        with app.db() as c:
            self.assertEqual(self.line(c)['stage'], 'first-week')
            c.execute('UPDATE next_profiles SET created=? WHERE user_id=?', (time.time() - 10 * 86400, self.uid)); c.commit()
            self.assertEqual(self.line(c)['stage'], 'regular')

    def test_words_answered_today_coming_back_minutes_later_do_not_reopen_the_day(self):
        """A0 2026-12-09 (a learner on 语流: 「学完再点学习的时候会重复上次的」): the words of the day answered, they come
        back 10 minutes later in their learning steps; the words step (and the day's line) stays done, they are 'again'."""
        with app.db() as c:
            self.path(c, 15)
            for _ in range(6):  # the day's share, answered as the review page does
                items = vs.queue(c, self.uid)
                items = items.get('items', items) if isinstance(items, dict) else items
                if not items:
                    break
                for it in items:
                    vs.rate(c, self.uid, {'id': it['id'], 'rating': 'good'})
            c.commit()
            words = next(s for s in self.path(c, 15)['steps'] if s['key'] == 'review')
            self.assertTrue(words['done'], words)
            answered = c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND state IN ('learning','relearning')", (self.uid,)).fetchone()[0]
            self.assertGreater(answered, 0)
            c.execute('UPDATE next_cards SET due=? WHERE user_id=? AND state IN (\'learning\',\'relearning\')', (time.time() - 5, self.uid)); c.commit()  # ten minutes on
            p = self.path(c, 15)
            words = next(s for s in p['steps'] if s['key'] == 'review')
            self.assertTrue(words['done'], words)
            self.assertEqual(words['again'], answered)
            line = p['line']
            self.assertEqual(next(s for s in line['steps'] if s['key'] == 'review')['state'], 'done')
            self.assertEqual(line['again'], answered)
            # a word due from before today still holds the step open
            c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due,state,stability,last) VALUES(?,'zeal','zeal','word',?,?,'review',3,?)",
                      (self.uid, time.time() - 9 * 86400, time.time() - 3600, time.time() - 8 * 86400)); c.commit()
            words = next(s for s in self.path(c, 15)['steps'] if s['key'] == 'review')
            self.assertFalse(words['done'], words)

    def test_without_the_switch_there_is_no_line_and_the_plan_is_as_before(self):
        with app.db() as c, patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('')
            self.assertNotIn('line', self.path(c, 15))


class PageTests(unittest.TestCase):
    def test_the_page_shows_must_extra_this_weeks_task_and_the_over_line(self):
        for s in ('还有时间的话', '本周任务', 'tp-extra', 'tp-week', 'tp-over', '剩下的可以留到明天', 'must_minutes', 'left_minutes', 'tp-back', '欢迎回来', '之后几天慢慢补上',
                  "data-tap=\"home-more-grammar\"", '做 4 道语法题'):
            self.assertTrue(s in JS, s)
        for s in ('function moreRows', 'data-tap="home-mine"', 'data-tap="home-start"', '今天的练习', 'class="tp-count"', '贴课本或讲义进来练'):
            self.assertTrue(s in JS, s)
        for s in ('.tp-extra', '.tp-week', '.tp-over', '.tp-back', '.tv-row', '.tp-count'):
            self.assertTrue(s in CSS, s)

    def test_the_guide_explains_the_budget(self):
        for s in ('## 我的材料', '开始今天的练习', '贴课本或讲义进来练', '还有时间的话', '本周任务', '超过你定的', '仿写一句', '摸底，可以跳过', '几天没来，回来那天', '先复习最容易忘的 40 个', '大约 5 天补完'):
            self.assertTrue(s in GUIDE, s)


if __name__ == '__main__':
    unittest.main()
