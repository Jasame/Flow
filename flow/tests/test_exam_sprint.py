"""考试冲刺 (r27): the exam goal and its date, the countdown word plan, the score trend, question-type practice
(original items whose answers rest on their texts) and what 今日's plan adds in the last four weeks."""
import datetime, json, os, re, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, exam_service as ex, exam_sprint as sp, exam_types as T, vocab_service as vs, ui_lang

DAY = 86400


def words(line):
    """How the page splits a 改错 line into words to tap (42-sprint.js does the same)."""
    return [''.join(ch for ch in w.lower() if ch.isalpha() or ch in "'-").strip("'-") for w in line.split()]


class ContentTests(unittest.TestCase):
    """Every answer rests on its text, and every set is whole."""

    def test_two_types_per_exam_about_twenty_items_each(self):
        self.assertEqual(set(T.TYPES), set(ex.EXAMS))
        for exam, types in T.TYPES.items():
            self.assertEqual(len(types), 6 if exam == 'ielts' else 2, exam)  # 雅思备考 1i: four more reading types
            for t in types:
                n = sum(len(s['items']) for s in t['sets'])
                self.assertTrue(18 <= n <= 24, (exam, t['id'], n))
                self.assertTrue(t['how'])

    def test_answers_rest_on_the_text(self):
        for exam, types in T.TYPES.items():
            for t in types:
                for s in t['sets']:
                    k, items, at = t['kind'], s['items'], f"{exam}/{s['id']}"
                    self.assertTrue(all(i['why'] for i in items), at)
                    if k in ('cloze', 'bank'):  # one gap per item, numbered in order
                        self.assertEqual([int(x) for x in re.findall(r'\{(\d+)\}', s['text'])], list(range(1, len(items) + 1)), at)
                    if k == 'bank':  # each option at most once, and more options than gaps
                        answers = [i['answer'] for i in items]
                        self.assertEqual(len(set(answers)), len(answers), at)
                        self.assertGreater(len(s['bank']), len(items), at)
                    if k in ('cloze', 'choice'):
                        for i in items:
                            self.assertEqual(len(set(i['options'])), 4, at)
                            self.assertIn(i['answer'], range(4))
                            if k == 'choice' and not s.get('text'):  # a grammar item; 雅思选择题 ask about their passage
                                self.assertIn('____', i['prompt'], at)
                    if k == 'match':  # the quoted sentence is in the answer's paragraph and in no other
                        for i in items:
                            self.assertEqual([j for j, p in enumerate(s['paras']) if i['evidence'] in p], [i['answer']], (at, i['prompt']))
                    if k == 'headings':
                        self.assertEqual(len(items), len(s['paras']))
                        self.assertEqual(len({i['answer'] for i in items}), len(items), at)
                        for j, i in enumerate(items):
                            self.assertIn(i['evidence'], s['paras'][j], at)
                    if k == 'tfng':  # TRUE and FALSE quote the text; NOT GIVEN explains what the text does not say
                        for i in items:
                            self.assertEqual(i['answer'] == 2, i['evidence'] == '', (at, i['prompt']))
                            if i['evidence']:
                                self.assertIn(i['evidence'], s['text'], at)
                        self.assertEqual({i['answer'] for i in items}, {0, 1, 2}, at)
                    if k == 'proof':  # the wrong word is in its line exactly once, so a tap finds it
                        for i in items:
                            self.assertEqual(words(s['lines'][i['line']]).count(i['wrong'].lower()), 1, (at, i['wrong']))
                            self.assertNotEqual(i['wrong'], i['fix'])

    def test_answer_positions_are_spread(self):
        pos = [i['answer'] for types in T.TYPES.values() for t in types if t['kind'] in ('cloze', 'choice') for s in t['sets'] for i in s['items']]
        self.assertTrue(all(pos.count(k) > len(pos) / 8 for k in range(4)), [pos.count(k) for k in range(4)])

    def test_labelled_original(self):
        self.assertIn('不是真题', sp.TYPES_NOTE)
        self.assertIn('原创', sp.TYPES_NOTE)
        # 《人工智能生成合成内容标识办法》: AI-written questions say so (the pages also show 「AI 生成」)
        self.assertIn('由 AI 辅助编写', sp.TYPES_NOTE); self.assertIn('由 AI 辅助编写', ex.NOTE)
        self.assertIn('None is taken or adapted from a past paper', T.__doc__)


class SprintTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'sprint.db'); self.p.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other', 'new'):
            self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()
        for uid in (1, 2):
            nx.save_profile(self.c, uid, {'level': 'B1', 'goal': 'daily', 'themes': [], 'minutes': 15})
        self.now = time.time()
        self.today = sp._today(self.now)

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def day(self, n):
        return (self.today + datetime.timedelta(days=n)).isoformat()

    def goal(self, exam, n=None, uid=1):
        return sp.set_goal(self.c, uid, {'exam': exam, 'date': self.day(n) if n is not None else ''}, self.now)

    # ---------------- the goal ----------------

    def test_goal_is_stored_in_the_profile_and_checked(self):
        cols = {r[1] for r in self.c.execute('PRAGMA table_info(next_profiles)')}
        self.assertTrue({'exam', 'exam_date'} <= cols)
        out, code = self.goal('cet4', 30)
        self.assertEqual(code, 200)
        self.assertEqual(out['goal'], {'exam': 'cet4', 'date': self.day(30), 'title': '大学英语四级', 'short': '四级'})
        self.assertEqual((nx.profile(self.c, 1)['exam'], nx.profile(self.c, 1)['exam_date']), ('cet4', self.day(30)))
        # saving the learning goal again keeps the exam
        nx.save_profile(self.c, 1, {'level': 'B2', 'goal': 'exam', 'themes': [], 'minutes': 20})
        self.assertEqual(sp.goal(self.c, 1)['exam'], 'cet4')
        self.assertEqual(self.goal('toefl', 30)[1], 400)  # a word book, not one of the eight exams
        self.assertEqual(self.goal('cet4', -1)[1], 400)  # in the past
        self.assertEqual(sp.set_goal(self.c, 1, {'exam': 'cet4', 'date': '13/12/2026'}, self.now)[1], 400)
        self.assertEqual(sp.set_goal(self.c, 3, {'exam': 'cet4'}, self.now)[1], 400)  # no profile yet: answer the questions first
        self.assertEqual(self.goal('', 30)[0]['goal'], None)  # 不考试 clears it, date too
        self.assertIsNone(nx.profile(self.c, 1)['exam_date'])

    def test_pages_get_today_in_china_for_the_exam_date(self):
        # 2026-12-01 07:43 in China is still 11-30 on a clock on UTC: the exam date field and 「离考试还有 N 天」 on the
        # page count from the server's today, the same day the date is checked and the countdown counts from
        at = datetime.datetime(2026, 12, 1, 7, 43, tzinfo=nx.TZ).timestamp()
        with patch.object(time, 'time', lambda: at):
            self.assertEqual(sp.get(self.c, 1, '/api/next/exam/goal', {})[0]['today'], '2026-12-01')
            self.assertEqual(vs.overview(self.c, 1)['today'], '2026-12-01')
            self.assertEqual(sp.set_goal(self.c, 1, {'exam': 'cet4', 'date': '2026-11-30'})[1], 400)
            self.assertEqual(sp.set_goal(self.c, 1, {'exam': 'cet4', 'date': '2026-12-20'})[0]['countdown']['days'], 19)

    # ---------------- the countdown ----------------

    def test_countdown_says_plainly_whether_the_plan_keeps_up(self):
        size = len(vs.book_words()['cet4'])
        self.goal('cet4')
        cd = sp.countdown(self.c, 1, self.now)
        self.assertEqual((cd['status'], cd['left'], cd['size'], cd['days']), ('no_date', size, size, None))
        self.goal('cet4', 60)
        self.assertEqual(sp.countdown(self.c, 1, self.now)['status'], 'no_plan')
        vs.save_plan(self.c, 1, {'book': 'mid', 'daily_new': 10, 'retention': 0.9})
        cd = sp.countdown(self.c, 1, self.now)
        self.assertEqual((cd['status'], cd['plan_book']), ('other_book', 'mid'))
        # 60 days: new words end a week before, so 53 days of new words
        vs.save_plan(self.c, 1, {'book': 'cet4', 'daily_new': 10, 'retention': 0.9})
        cd = sp.countdown(self.c, 1, self.now)
        self.assertEqual((cd['study_days'], cd['review_days'], cd['need']), (53, 7, -(-size // 53)))
        self.assertEqual(cd['status'], 'behind')
        self.assertTrue(cd['too_many'])  # 70-odd a day is more than can be remembered
        self.assertEqual(cd['suggest'], sp.EASY_MAX)
        self.assertEqual(cd['suggest_reach'], sp.EASY_MAX * 53)
        self.assertEqual(cd['reach'], 10 * 53)
        # a year ahead: about 11 a day, so 10 a day is behind but a reachable number is suggested
        self.goal('cet4', 365)
        cd = sp.countdown(self.c, 1, self.now)
        self.assertEqual((cd['status'], cd['too_many'], cd['suggest']), ('behind', False, 15))
        vs.save_plan(self.c, 1, {'book': 'cet4', 'daily_new': 15, 'retention': 0.9})
        cd = sp.countdown(self.c, 1, self.now)
        self.assertEqual((cd['status'], cd['suggest']), ('on_time', None))
        self.goal('cet4', 0)
        self.assertEqual(sp.countdown(self.c, 1, self.now)['status'], 'today')
        self.c.execute('UPDATE next_profiles SET exam_date=? WHERE user_id=1', (self.day(-3),)); self.c.commit()
        self.assertEqual(sp.countdown(self.c, 1, self.now)['status'], 'past')

    def test_no_button_to_change_to_the_number_the_plan_already_has(self):
        # 背词节奏：跟不上 with 70-odd a day needed: the suggestion is EASY_MAX, and a plan already at it was still offered
        # 「改成每天 40 个」 (a learner, 2026-11-27)
        self.goal('cet4', 60)
        vs.save_plan(self.c, 1, {'book': 'cet4', 'daily_new': sp.EASY_MAX, 'retention': 0.9})
        cd = sp.countdown(self.c, 1, self.now)
        self.assertEqual((cd['status'], cd['daily'], cd['suggest']), ('behind', sp.EASY_MAX, sp.EASY_MAX))
        js = (Path(app.ROOT) / 'public' / 'src' / 'next' / '42-sprint.js').read_text(encoding='utf-8')
        self.assertIn("act = cd.daily === cd.suggest ? '' : btn(cd.suggest, zhEn(`改成每天 ${cd.suggest} 个`, `Change to ${cd.suggest} a day`));", js)

    def test_words_studied_and_skipped_are_not_left(self):
        self.goal('cet4', 40)
        vs.save_plan(self.c, 1, {'book': 'cet4', 'daily_new': 20, 'retention': 0.9})
        before = sp.countdown(self.c, 1, self.now)['left']
        for _, w in vs.book_words()['cet4'][:30]:
            self.c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due,state,source) VALUES(1,?,?,'word',?,?,'review','book')", (w, w, self.now, self.now))
        self.c.commit()
        cd = sp.countdown(self.c, 1, self.now)
        self.assertEqual(cd['left'], before - 30)
        self.assertEqual(cd['week_avg'], round(30 / 7, 1))  # really learned in the last seven days

    def test_plan_names_one_grammar_point_and_counts_all_candidates(self):
        self.goal('cet6', 20)
        points = ['voice-causative', 'subjunctive-wish', 'modal-obligation', 'link-purpose',
                  'prep-time-place', 'prep-pattern', 'tense-perfect']
        for count in (1, 2, 7):
            name = 'have / get something done'
            with patch.object(nx.GB, 'mix_nodes', return_value=points[:count]), \
                    patch.object(sp, 'grammar_nodes', return_value=points[:count]):
                steps = {s['key']: s for s in nx.home(self.c, 1)['path']['steps']}
            self.assertEqual(steps['grammar']['title'], '语法混合复习：' + name + (f'等{count}个点' if count > 1 else ''))
            self.assertEqual(steps['exam-grammar']['title'], '考点语法：' + name + (f'等{min(6, count)}个点' if count > 1 else ''))

    def test_home_and_plan_add_the_weekly_set_and_grammar_in_the_last_four_weeks(self):
        self.goal('cet6', 40)
        h = nx.home(self.c, 1)
        self.assertEqual(h['sprint'], {'exam': 'cet6', 'short': '六级', 'days': 40, 'status': 'no_plan', 'sprint': False})
        keys = [s['key'] for s in h['path']['steps']]
        self.assertNotIn('exam', keys); self.assertNotIn('exam-grammar', keys)  # goal 'daily', six weeks out
        self.goal('cet6', 20)
        steps = {s['key']: s for s in nx.home(self.c, 1)['path']['steps']}
        self.assertEqual((steps['exam']['href'], steps['exam']['title']), ('#/exam/cet6', '考试练习：六级'))
        self.assertIn('考前 20 天', steps['exam']['sub'])
        g = steps['exam-grammar']
        self.assertEqual((g['href'], g['done']), ('#/mix/exam/cet6', False))
        # the round: that exam's points (B1, B2), answered from 'exam', ticks the step
        m, code = nx.GB.mix(self.c, 1, exam='cet6')
        self.assertEqual((code, m['kind']), (200, 'exam'))
        self.assertTrue(all(nx.node_level(n['id']) in ('B1', 'B2') for n in m['nodes']))
        for q in m['items'][:4]:
            nx.node_answer(self.c, 1, {'question': q['id'], 'choice': 0, 'from': 'exam'})
        self.assertEqual(sp.grammar_today(self.c, 1), 4)
        self.assertTrue(next(s for s in nx.home(self.c, 1)['path']['steps'] if s['key'] == 'exam-grammar')['done'])
        self.assertIsNone(nx.home(self.c, 2).get('sprint'))  # no goal, nothing added
        self.assertNotIn('exam-grammar', [s['key'] for s in nx.home(self.c, 2)['path']['steps']])

    # ---------------- 成绩走势 ----------------

    def test_trend_has_every_part_oldest_first(self):
        for k in range(3):
            p, _ = ex.paper(self.c, 1, 'cet4')
            r, _ = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': {'vocab': [0] * 10, 'grammar': [0] * 8, 'reading': [0] * 4}, 'seconds': 600})
            self.c.execute('UPDATE next_exam_results SET created=? WHERE paper=?', (self.now - (3 - k) * DAY, p['paper'])); self.c.commit()
        tr = sp.trend(self.c, 1, 'cet4')
        self.assertEqual(len(tr), 3)
        self.assertEqual(set(tr[0]['parts']), {'vocab', 'grammar', 'reading'})
        self.assertEqual([t['day'] for t in tr], sorted(t['day'] for t in tr))
        self.assertEqual(sp.trend(self.c, 2, 'cet4'), [])
        o, _ = ex.overview(self.c, 1)
        cet4 = next(e for e in o['exams'] if e['id'] == 'cet4')
        self.assertEqual(len(cet4['trend']), 3)
        self.assertEqual([t['id'] for t in cet4['types']], ['banked', 'match'])

    # ---------------- 题型专练 ----------------

    def test_a_set_handed_in_early_in_the_morning_is_dated_that_day(self):
        # 00:30 and 07:59 in China are still the day before on UTC: the result page and 考试练习 say China's day
        at = lambda *a: datetime.datetime(*a, tzinfo=nx.TZ).timestamp()
        for when in (at(2026, 11, 30, 0, 30), at(2026, 12, 2, 7, 59)):
            with patch.object(time, 'time', lambda: when):
                p, _ = ex.paper(self.c, 1, 'cet4')
                r, _ = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': {}, 'seconds': 60})
        self.assertEqual([h['day'] for h in r['history']], ['2026-11-30', '2026-12-02'])
        self.assertEqual([t['day'] for t in sp.trend(self.c, 1, 'cet4')], ['2026-11-30', '2026-12-02'])

    def test_a_set_hides_its_answers_and_is_graded_on_submit(self):
        self.enterContext(patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'})); nx.ielts_use(''); self.addCleanup(nx.ielts_use, '')  # 雅思's new types too
        for exam, types in T.TYPES.items():
            for t in types:
                s, code = sp.type_set(self.c, 1, exam, t['id'])
                self.assertEqual(code, 200)
                blob = json.dumps(s['set'], ensure_ascii=False)
                for key in ('"answer"', '"why"', '"evidence"', '"wrong"', '"fix"'):
                    self.assertNotIn(key, blob, (exam, t['id']))
                self.assertIn('不是真题', s['note'])
        s, _ = sp.type_set(self.c, 1, 'cet4', 'banked')
        full = T.TYPES['cet4'][0]['sets'][0]
        right = [i['answer'] for i in full['items']]
        out, code = sp.type_submit(self.c, 1, {'exam': 'cet4', 'type': 'banked', 'set': s['set']['id'], 'answers': right[:9] + [None]})
        self.assertEqual((code, out['right'], out['of'], out['saved']), (200, 9, 10, True))
        self.assertFalse(out['items'][9]['correct']); self.assertTrue(out['items'][9]['why'])
        # the next call serves the set not done yet, and the list remembers the last result
        self.assertEqual(sp.type_set(self.c, 1, 'cet4', 'banked')[0]['set']['id'], 'banked-2')
        self.assertEqual(sp.type_list(self.c, 1, 'cet4')[0]['last'], {'right': 9, 'of': 10})
        # 改错: the tapped word, compared without case or punctuation
        proof = T.TYPES['tem8'][0]['sets'][0]
        taps = [i['wrong'].upper() + ',' for i in proof['items']]
        out, _ = sp.type_submit(self.c, 1, {'exam': 'tem8', 'type': 'proof', 'set': proof['id'], 'answers': taps})
        self.assertEqual(out['right'], 10)
        self.assertEqual(out['items'][5]['fix'], 'few')
        # a guest can practise; nothing is kept
        out, _ = sp.type_submit(self.c, None, {'exam': 'ielts', 'type': 'tfng', 'set': 'tfng-1', 'answers': [0] * 7})
        self.assertFalse(out['saved'])
        self.assertEqual(sp.type_submit(self.c, 1, {'exam': 'ielts', 'type': 'tfng', 'set': 'nope', 'answers': []})[1], 404)
        self.assertEqual(sp.type_set(self.c, 1, 'cet4', 'nope')[1], 404)

    def test_wrong_answers_go_to_the_mistake_book(self):
        # 选词填空 two wrong and 阅读一篇 one wrong on 六级's page: 错题本 had 共 0 道 (a learner, 2026-11-27)
        mistakes = lambda: nx.cards(self.c, 1, f='mistake')['items']
        full = T.TYPES['cet6'][0]['sets'][0]
        ans = [i['answer'] for i in full['items']]
        wrong = [(a + 1) % len(full['bank']) for a in ans[:2]]
        sp.type_submit(self.c, 1, {'exam': 'cet6', 'type': 'banked', 'set': full['id'], 'answers': wrong + ans[2:9] + [None]})
        got = mistakes()
        self.assertEqual(len(got), 2)  # the blank is no evidence either way
        card = vs.card_out(self.c.execute('SELECT * FROM next_cards WHERE id=?', (got[-1]['id'],)).fetchone(), rich=True, c=self.c)
        self.assertEqual((card['kind'], card['mode'], card['source']), ('question', 'question', 'mistake'))
        self.assertIn('____', card['text']); self.assertNotIn('{', card['text'])
        x = card['extra']
        self.assertEqual(len(x['options']), 4); self.assertEqual(x['options'][x['answer']], full['bank'][ans[0]]); self.assertTrue(x['evidence'])
        pack = sp._reading_packs(self.c, 'cet6')[0]
        right = [q['answer'] for q in pack['questions'][:4]]
        sp.type_submit(self.c, 1, {'exam': 'cet6', 'type': 'reading', 'set': pack['id'], 'answers': [(right[0] + 1) % 4] + right[1:]})
        self.assertEqual(len(mistakes()), 3)
        self.assertTrue(any(c['pack'] == pack['id'] for c in mistakes()))  # the card of a missed question in 学一篇, its passage too
        # every type makes a card that can be answered again: four options or fewer, the right one among them (a typed gap makes none)
        self.enterContext(patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'})); nx.ielts_use(''); self.addCleanup(nx.ielts_use, '')
        for exam, types in T.TYPES.items():
            for t in types:
                if t['kind'] == 'gap':
                    continue
                s = t['sets'][0]
                bad = [('zzz' if t['kind'] == 'proof' else (i['answer'] + 1) % 2) for i in s['items']]
                sp.type_submit(self.c, 2, {'exam': exam, 'type': t['id'], 'set': s['id'], 'answers': bad})
        for r in self.c.execute("SELECT * FROM next_cards WHERE user_id=2 AND norm LIKE 'xq:%'"):
            x = json.loads(r['extra'])
            self.assertTrue(r['text'] and 2 <= len(x['options']) <= 4 and 0 <= x['answer'] < len(x['options']) and x['evidence'], r['norm'])
        self.assertGreater(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=2 AND norm LIKE 'xq:tem8:proof%'").fetchone()[0], 0)
        # the weekly set's reading part too (its grammar already did): the missed question of that passage
        p, _ = ex.paper(self.c, 3, 'cet6')
        key = json.loads(self.c.execute('SELECT content FROM next_exam_papers WHERE id=?', (p['paper'],)).fetchone()['content'])['reading']
        picks = [(r['answer'] + 1) % 4 if i == 1 else r['answer'] for i, r in enumerate(key)]
        ex.submit(self.c, 3, {'paper': p['paper'], 'answers': {'reading': picks[:-1] + [None]}, 'seconds': 60})
        got = [r['norm'] for r in self.c.execute("SELECT norm FROM next_cards WHERE user_id=3 AND source='mistake' AND skill='reading'")]
        self.assertEqual(got, [f"q:{key[1]['pack']}:1"])
        q = json.loads(nx._pack_row(self.c, 3, key[1]['pack'])['content'])['questions'][1]
        self.assertEqual(q['answer'], key[1]['answer'])

    # ---------------- r28 第 4 段: 考试小练 every day, the full set sized to the minutes a day ----------------

    def test_full_set_follows_the_minutes_a_day(self):
        for exam, e in ex.EXAMS.items():  # 词汇 + 语法, then each passage its share of the exam's suggested minutes
            share = (e['minutes'] - ex.BASE_MINUTES) / 2
            self.assertEqual([ex.set_minutes(exam, m) for m in (10, 15, 20, 60)], [int(ex.BASE_MINUTES + n * share + 0.5) for n in (1, 1, 2, 2)], exam)
            self.assertEqual(ex.set_minutes(exam, 15, sprint=True), int(ex.BASE_MINUTES + 3 * share + 0.5), exam)
        reading = lambda p: len(next(x for x in p['parts'] if x['key'] == 'reading')['passages'])
        p, _ = ex.paper(self.c, 1, 'cet4')  # 15 minutes a day (setUp)
        self.assertEqual((reading(p), p['minutes']), (1, ex.set_minutes('cet4', 15)))
        nx.save_profile(self.c, 1, {**nx.profile(self.c, 1), 'minutes': 30})
        p, _ = ex.paper(self.c, 1, 'cet4')
        self.assertEqual((reading(p), p['minutes']), (2, ex.set_minutes('cet4', 30)))
        self.goal('cet4', 20)  # the last four weeks before this exam: three passages
        p, _ = ex.paper(self.c, 1, 'cet4')
        self.assertEqual((reading(p), p['minutes']), (3, ex.set_minutes('cet4', 30, sprint=True)))
        self.assertEqual(reading(ex.paper(self.c, 1, 'cet6')[0]), 2)  # another exam than the one coming
        g, _ = ex.paper(self.c, None, 'cet4')  # a guest: the set as before
        self.assertEqual((reading(g), g['minutes']), (2, ex.EXAMS['cet4']['minutes']))
        r, _ = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': {}, 'seconds': 60})
        self.assertEqual((r['minutes'], r['parts'][-1]['of']), (p['minutes'], 3 * ex.READING_Q))
        cet4 = next(x for x in ex.overview(self.c, 1)[0]['exams'] if x['id'] == 'cet4')
        self.assertEqual(cet4['minutes'], ex.set_minutes('cet4', 30, sprint=True))

    def test_a_missed_word_carries_its_recording(self):
        p, _ = ex.paper(self.c, 1, 'cet4')
        key = json.loads(self.c.execute('SELECT content FROM next_exam_papers WHERE id=?', (p['paper'],)).fetchone()['content'])['vocab']
        right = [v['answer'] for v in key[:3]] + [None] * (len(key) - 3)
        with patch.object(vs, 'word_audio', lambda w: {'us': [w, 0, 1]}):
            r, _ = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': {'vocab': right}, 'seconds': 60})
        self.assertEqual([v['correct'] for v in r['vocab']], [True] * 3 + [False] * (len(key) - 3))
        # 没认出的词 plays the word's own clip (as in the word books); a word known needs none
        self.assertTrue(all(v['audio'] == {'us': [v['word'].lower(), 0, 1]} for v in r['vocab'] if not v['correct']))
        self.assertTrue(all('audio' not in v for v in r['vocab'] if v['correct']))

    def test_reading_drill_hides_its_answers_and_is_graded(self):
        s, code = sp.type_set(self.c, 1, 'cet6', 'reading')
        self.assertEqual((code, s['set']['kind'], s['title']), (200, 'reading', '阅读一篇'))
        pack = next(p for p in sp._reading_packs(self.c, 'cet6') if p['id'] == s['set']['id'])
        self.assertEqual(nx.cefr(pack), ex.EXAMS['cet6']['reading'])
        self.assertEqual(len(s['set']['items']), min(4, len(pack['questions'])))
        self.assertNotIn('"answer"', json.dumps(s['set'])); self.assertIn('不是真题', s['note'])
        right = [q['answer'] for q in pack['questions'][:4]]
        out, code = sp.type_submit(self.c, 1, {'exam': 'cet6', 'type': 'reading', 'set': pack['id'], 'answers': right[:-1] + [None]})
        self.assertEqual((code, out['right'], out['of'], out['saved']), (200, len(right) - 1, len(right), True))
        self.assertTrue(all(i['why'] for i in out['items']))
        self.assertNotEqual(out['next'], pack['id'])
        self.assertNotEqual(sp.type_set(self.c, 1, 'cet6', 'reading')[0]['set']['id'], pack['id'])  # a passage answered is not served again first
        two, _ = sp.type_set(self.c, 1, 'cet6', 'reading-2', pack['id'])
        self.assertEqual(len(two['set']['items']), 2)
        self.assertEqual(sp.type_list(self.c, 1, 'cet6'), sp.type_list(self.c, 1, 'cet6'))  # the passage is not one of the two types
        self.assertNotIn('reading', [t['id'] for t in sp.type_list(self.c, 1, 'cet6')])
        self.assertEqual(sp.type_set(self.c, 1, 'cet6', 'reading', 'v5-not-a-pack')[1], 404)
        a2 = next(p['id'] for p in sp._reading_packs(self.c, 'zk'))  # a passage of another level is not this exam's
        self.assertEqual(sp.type_submit(self.c, 1, {'exam': 'cet6', 'type': 'reading', 'set': a2, 'answers': []})[1], 404)
        self.assertFalse(sp.type_submit(self.c, None, {'exam': 'cet6', 'type': 'reading', 'set': pack['id'], 'answers': right})[0]['saved'])

    def test_drill_step_fits_the_minutes_and_ticks_when_done(self):
        self.assertIsNone(ex.drill_step(self.c, 1, 5))  # no exam goal
        self.goal('cet4', 60)
        self.assertIsNone(ex.drill_step(self.c, 1, 0))
        self.assertIsNone(ex.drill_step(self.c, None, 5))
        tids = {'reading', 'reading-2'} | {t['id'] for t in T.TYPES['cet4']}
        for m in (3, 4, 5, 6, 8, 10):
            st = ex.drill_step(self.c, 1, m, self.now)
            self.assertEqual((st['key'], st['done']), ('exam-drill', False))
            self.assertLessEqual(st['minutes'], m + 1, (m, st))  # a minute over fits, as the plan packs it
            self.assertTrue(st['href'].startswith('#/exam/cet4/') and st['href'].split('/')[-1] in tids, st)
            self.assertTrue(st['title'].startswith('考试小练：四级'))
            self.assertNotIn('分钟', st['sub'])  # 今日's plan row says the minutes from st['minutes'], once
        # the same piece all day
        self.assertEqual(ex.drill_step(self.c, 1, 6, self.now), ex.drill_step(self.c, 1, 6, self.now))
        # 3 minutes: no 10-item set fits, so a passage
        self.assertTrue(ex.drill_step(self.c, 1, 3, self.now)['href'].split('/')[-1].startswith('reading'))
        # the last full set's reading its weakest part: reading first, whatever the day
        parts = [{'key': 'vocab', 'title': '词汇', 'right': 9, 'of': 10}, {'key': 'grammar', 'title': '语法', 'right': 6, 'of': 8},
                 {'key': 'reading', 'title': '阅读', 'right': 0, 'of': 2}]
        self.c.execute('INSERT INTO next_exam_results(user_id,exam,paper,score,total,parts,seconds,created) VALUES(1,?,?,?,?,?,?,?)',
                       ('cet4', 'p-weak', 15, 20, json.dumps(parts), 600, self.now - DAY)); self.c.commit()
        for d in range(3):
            self.assertIn('/reading', ex.drill_step(self.c, 1, 6, self.now + d * DAY)['href'])
        # done today: any set or passage of this exam ticks it
        sp.type_submit(self.c, 1, {'exam': 'cet4', 'type': 'banked', 'set': 'banked-1', 'answers': []})
        st = ex.drill_step(self.c, 1, 6)
        self.assertEqual((st['done'], st['title']), (True, '考试小练：四级选词填空'))
        self.assertIn('今天做过了', st['sub'])
        ui_lang.use('en')
        try:
            line = ex.drill_step(self.c, 1, 6, self.now)
            self.assertEqual(line['title'], 'CET-4 drill')
            self.assertRegex(line['sub'], r'^Done today: \d+ of \d+ correct$')
            self.assertRegex(ex.drill_step(self.c, 1, 6, self.now + DAY)['sub'], r'^[A-Z][A-Za-z ]+: .*\d+ ')
        finally:
            ui_lang.use('zh')
        self.assertFalse(ex.drill_step(self.c, 1, 6, self.now + DAY)['done'])  # tomorrow: a new one

    def test_routes(self):
        self.assertEqual(nx.get(self.c, None, '/api/next/exam/type', {'exam': ['ky'], 'type': ['newtype']})[1], 200)
        self.assertEqual(nx.get(self.c, None, '/api/next/exam/goal', {})[1], 401)
        self.assertEqual(nx.post(self.c, 1, '/api/next/exam/goal', {'exam': 'ielts', 'date': self.day(10)})[1], 200)
        g, code = nx.get(self.c, 1, '/api/next/exam/goal', {})
        self.assertEqual((code, g['goal']['exam'], len(g['exams'])), (200, 'ielts', 8))
        self.assertEqual(nx.post_public(self.c, None, '/api/next/exam/type', {'exam': 'zk', 'type': 'dialog', 'set': 'dialog-1', 'answers': []})[1], 200)

class EnglishTests(unittest.TestCase):
    """全英文界面: an English request gets English names and lines; the tables hold what the page draws."""

    def tearDown(self):
        ui_lang.use('zh')

    def test_every_name_and_hint_has_its_english(self):
        table = (Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next' / '01-en-exam.js').read_text(encoding='utf-8')
        for exam, types in T.TYPES.items():
            self.assertIn(exam, sp.SHORT_EN)
            self.assertIn(f"'{ex.EXAMS[exam]['blurb']}':", table)
            for t in types:
                if ui_lang.HAN.search(t['title']):
                    self.assertIn(t['title'], sp.TITLE_EN)
                self.assertIn(f"'{t['how']}':", table)

    def test_names_and_the_set_title_follow_the_request(self):
        t = T.TYPES['tem4'][1]
        self.assertEqual((sp._title(t['title']), sp._public_set(t, t['sets'][0])['title']), ('语法与词汇', '第一组'))
        ui_lang.use('en')
        self.assertEqual((sp._title(t['title']), sp._public_set(t, t['sets'][0])['title']), ('Grammar and words', ''))



class IeltsReadingBankTests(unittest.TestCase):
    """雅思阅读新题型的题（B4；页面和判分 B5）：每种至少 3 套、每套 6–8 题；配对的依据句只在它那一段，
    有的段落用两次、有的不用；摘要答案在选项表里；自己写词的答案是原文里的整词。"""
    @staticmethod
    def _words(t):
        import re
        return re.findall(r"[a-z0-9']+", t.lower())

    def test_sets_and_counts(self):
        for name in ('IELTS_CHOICE', 'IELTS_MATCH', 'IELTS_SUMMARY', 'IELTS_GAP'):
            sets = getattr(T, name)
            self.assertGreaterEqual(len(sets), 3, name)
            self.assertEqual(len({s['title'] for s in sets}), len(sets), name)
            for s in sets:
                self.assertTrue(6 <= len(s['items']) <= 8, (name, s['title']))

    def test_choice(self):
        for s in T.IELTS_CHOICE:
            for q, opts, why in s['items']:
                o = opts.split('|')
                self.assertEqual((len(o), len(set(o))), (4, 4), q)
                self.assertTrue(why, q)

    def test_match_evidence_is_in_its_paragraph(self):
        for s in T.IELTS_MATCH:
            for p, letter, ev in s['items']:
                k = 'ABCDEFGHIJ'.index(letter)
                self.assertIn(ev, s['paras'][k], (s['title'], p))
                self.assertFalse(any(ev in q for j, q in enumerate(s['paras']) if j != k), (s['title'], p))
            used = [l for _, l, _ in s['items']]
            self.assertTrue(len(set(used)) < len(used) and len(set(used)) < len(s['paras']), s['title'])  # one used twice, one never

    def test_summary(self):
        import re
        for s in T.IELTS_SUMMARY:
            n = len(re.findall(r'\{\d+\}', s['text']))
            self.assertEqual(n, len(s['items']), s['title'])
            self.assertGreaterEqual(len(s['bank']), n + 3, s['title'])
            self.assertEqual(len(set(s['bank'])), len(s['bank']), s['title'])
            self.assertTrue(all(a in s['bank'] for a, _ in s['items']), s['title'])
            self.assertTrue(s['source'], s['title'])

    def test_gap_answers_are_words_from_the_passage(self):
        import re
        for s in T.IELTS_GAP:
            self.assertIn(s['form'], ('sentences', 'notes', 'table'), s['title'])
            text = str(s['table']) if s['form'] == 'table' else s['text']
            self.assertEqual(len(re.findall(r'\{\d+\}', text)), len(s['items']), s['title'])
            src = ' ' + ' '.join(self._words(s['source'])) + ' '
            for ans, why in s['items']:
                for alt in ans.split('|'):
                    w = self._words(alt)
                    self.assertTrue(w and len(w) <= s['limit'], (s['title'], alt))
                    self.assertIn(' ' + ' '.join(w) + ' ', src, (s['title'], alt))  # whole words

if __name__ == '__main__':
    unittest.main()


class IeltsReadingTypesTests(unittest.TestCase):
    """雅思备考 1i: 选择题 with a passage, 摘要填空 from a passage, and 填空 typed from it (gap); a type with no sets is not
    listed; the data B4 writes is checked: every accepted gap answer is word for word in its passage, one gap per item."""
    GAP = {'title': 'Tides', 'source': 'Tides rise twice a day. The pull of the Moon causes them; in 1687 Newton explained why.',
           'limit': 2, 'form': 'sentences', 'text': 'Tides are caused by the pull of the {1}. Newton explained them in {2}.',
           'items': [('Moon|the Moon', 'the pull of the Moon causes them'), ('1687', 'in 1687 Newton explained why')]}
    CHOICE = {'title': 'Tides', 'text': 'Tides rise twice a day.', 'items': [('How often do tides rise?', 'twice a day|once a day|weekly|never', 'Tides rise twice a day.')]}
    SUMMARY = {'title': 'Tides', 'source': 'Tides rise twice a day.', 'text': 'Tides rise {1} a day.', 'bank': ['twice', 'once', 'never'], 'items': [('twice', 'Tides rise twice a day.')]}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'types.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute("INSERT INTO users(username,password) VALUES('learner','h')"); self.c.commit()
        built = [T._build('ielts', 't-gap', '句子、表格和笔记填空', 'gap', T.HOW['gap'], [self.GAP]),
                 T._build('ielts', 't-choice', '选择题', 'choice', T.HOW['ielts-choice'], [self.CHOICE]),
                 T._build('ielts', 't-summary', '摘要填空', 'bank', T.HOW['summary'], [self.SUMMARY])]
        self.t = patch.dict(T.TYPES, {'ielts': T.TYPES['ielts'] + built}); self.t.start()
        self.e = patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}); self.e.start()
        nx.ielts_use(''); self.addCleanup(nx.ielts_use, '')

    def tearDown(self):
        self.e.stop(); self.t.stop(); self.c.close(); self.p.stop(); self.tmp.cleanup()

    def test_off_the_new_types_are_not_there(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.ielts_use('')
            self.assertFalse({'gap', 'choice', 'summary'} & {t['id'] for t in sp.type_list(self.c, 1, 'ielts')})
            self.assertEqual(sp.type_set(self.c, 1, 'ielts', 'gap')[1], 404)

    def test_served_without_answers_and_judged(self):
        r, code = sp.type_set(self.c, 1, 'ielts', 't-gap')
        s = r['set']
        self.assertEqual((code, s['kind'], s['limit'], s['form'], s['items']), (200, 'gap', 2, 'sentences', [{}, {}]))
        self.assertIn('Newton', s['source']); self.assertNotIn('answers', json.dumps(s))
        out, _ = sp.type_submit(self.c, 1, {'exam': 'ielts', 'type': 't-gap', 'set': s['id'], 'answers': ['  the   MOON ', '1687']})
        self.assertEqual((out['right'], out['of']), (2, 2))
        out, _ = sp.type_submit(self.c, 1, {'exam': 'ielts', 'type': 't-gap', 'set': s['id'], 'answers': ['by the Moon', None]})
        self.assertEqual([x['correct'] for x in out['items']], [False, False])  # over the limit (and not an answer); a blank
        self.assertEqual(out['items'][0]['answer'], 'Moon')
        c = sp.type_set(self.c, 1, 'ielts', 't-choice')[0]['set']
        self.assertEqual(c['text'], 'Tides rise twice a day.')
        b = sp.type_set(self.c, 1, 'ielts', 't-summary')[0]['set']
        self.assertEqual((b['source'], b['text']), ('Tides rise twice a day.', 'Tides rise {1} a day.'))
        self.assertEqual(sp.type_submit(self.c, 1, {'exam': 'ielts', 'type': 't-summary', 'set': b['id'], 'answers': [b['bank'].index('twice')]})[0]['right'], 1)
        ids = [t['id'] for t in sp.type_list(self.c, 1, 'ielts')]
        self.assertTrue({'gap', 'choice', 'summary', 'match'} <= set(ids))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE user_id=1 AND skill='reading'").fetchone()[0], 4)  # 2 gaps answered + 1 + 1 (a blank is not one)

    def test_a_type_with_no_sets_is_not_listed(self):
        self.t.stop()
        ids = [t['id'] for t in T.TYPES['ielts']]
        for empty, tid in ((T.IELTS_CHOICE, 'choice'), (T.IELTS_MATCH, 'match'), (T.IELTS_SUMMARY, 'summary'), (T.IELTS_GAP, 'gap')):
            self.assertEqual(tid in ids, bool(empty))
        self.t.start()

    def test_the_written_gap_sets_rest_on_their_passage(self):
        import re as _re
        for st in T.IELTS_GAP + [self.GAP]:
            body = st.get('text') or ' '.join(c for r in st['table']['rows'] for c in r)
            self.assertEqual(len(_re.findall(r'\{\d+\}', body)), len(st['items']), st['title'])
            for ans, _ in st['items']:
                for a in ans.split('|'):
                    self.assertIn(a.lower(), st['source'].lower(), (st['title'], a))
                    self.assertLessEqual(len(a.split()), st['limit'], (st['title'], a))
        for st in T.IELTS_SUMMARY:
            self.assertTrue(st.get('source'), st['title'])
            self.assertGreaterEqual(len(st['bank']) - len(st['items']), 3, st['title'])


class IeltsGoalTests(unittest.TestCase):
    """雅思备考 1a (the 内测版 only): the target band with the exam goal, the week of IELTS practice, its home data, and
    today's 考试小练 from the week; off (语流): none of it."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'ielts.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute("INSERT INTO users(username,password) VALUES('learner','h')"); self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'exam', 'exam': 'ielts', 'themes': [], 'minutes': 20})
        self.addCleanup(nx.ielts_use, '')

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def test_off_nothing_changes(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.ielts_use('')
            self.assertEqual(sp.ielts_home(self.c, 1)[1], 404)
            self.assertEqual(sp.set_target(self.c, 1, {'overall': 7})[1], 404)
            self.assertNotIn('target', sp.goal(self.c, 1)); self.assertNotIn('exam_target', nx.profile(self.c, 1))
            nx.save_profile(self.c, 1, {**nx.profile(self.c, 1), 'exam_target': {'overall': 7}})
            self.assertIsNone(self.c.execute('SELECT exam_target FROM next_profiles WHERE user_id=1').fetchone()[0])
            self.assertIsNone(sp.week_plan(self.c, 1))

    def test_target_week_home_and_today(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
            nx.ielts_use('')
            for bad in ({'overall': 9}, {'overall': 6.3}, {'overall': True}, {'overall': 7, 'skills': {'singing': 7}}, {'overall': 7, 'skills': {'writing': 5}}, 'x'):
                self.assertEqual(sp.set_target(self.c, 1, bad)[1], 400, bad)
            g, code = sp.set_target(self.c, 1, {'overall': 7, 'skills': {'speaking': 6.5}})
            self.assertEqual((code, g['goal']['target']), (200, {'overall': 7.0, 'skills': {'speaking': 6.5, 'writing': 7.0, 'listening': 7.0, 'reading': 7.0}}))
            self.assertEqual(nx.profile(self.c, 1)['exam_target']['overall'], 7.0)
            h, code = sp.ielts_home(self.c, 1)
            self.assertEqual(code, 200)
            self.assertEqual([s['key'] for s in h['skills']], ['speaking', 'writing', 'reading'])  # no listening yet
            self.assertEqual(h['skills'][1]['range'], None); self.assertTrue(h['skills'][1]['need'])  # not written yet: no estimate
            self.assertEqual(h['skills'][2], {'key': 'reading', 'range': None, 'kind': 'practice', 'rate': None, 'need': 20})
            self.assertEqual([(i['key'], i['n'], i['done']) for i in h['week']['items']], [('speaking', 3, 0), ('writing', 2, 0), ('reading', 3, 0)])
            self.assertEqual(h['today']['key'] in ('speaking', 'writing', 'reading'), True)
            with patch.object(sp, 'WRITING_OPEN', False):  # a skill without its page is not offered
                off, _ = sp.ielts_home(self.c, 1)
                self.assertEqual(([s['key'] for s in off['skills']], [i['key'] for i in off['week']['items']]), (['speaking', 'reading'], ['speaking', 'reading']))
            # a reading set done this week counts, and the rate shows
            self.c.execute("INSERT INTO next_exam_type_results(user_id,exam,type,set_id,right,total,created) VALUES(1,'ielts','tfng','a',5,7,?)", (time.time(),)); self.c.commit()
            h, _ = sp.ielts_home(self.c, 1)
            self.assertEqual((h['week']['done'], h['skills'][2]['rate'], h['skills'][2]['need']), (1, 0.71, 13))
            # speaking a band under its target: once more a week (B3's range)
            import ielts_speaking
            with patch.object(ielts_speaking, 'recent_range', lambda c, uid, k: [5.0, 5.5] if k == 'speaking' else None, create=True):
                self.assertEqual(sp.week_plan(self.c, 1)['items'][0]['n'], 4)
                self.assertEqual(sp.ielts_home(self.c, 1)[0]['skills'][0]['range'], [5.0, 5.5])
            # writing once its page is there: Task 2 on a 30-minute day, Task 1 on a shorter one; today's drill from the week
            with patch.object(sp, 'WRITING_OPEN', True):
                w = sp.week_plan(self.c, 1)
                self.assertIn('writing', [i['key'] for i in w['items']])
                self.assertEqual(sp._today_item(self.c, 1, {'items': [{'key': 'writing', 'n': 2, 'done': 0}]}, 30)['open'], '#/write/ielts/2')
                self.assertEqual(sp._today_item(self.c, 1, {'items': [{'key': 'writing', 'n': 2, 'done': 0}]}, 20)['open'], '#/write/ielts/1')
            # the whole profile sent back (学习目标和水平): the four skills stay as they were
            nx.save_profile(self.c, 1, {**nx.profile(self.c, 1), 'exam_target': {'overall': 7}})
            self.assertEqual(sp.goal(self.c, 1)['target']['skills']['speaking'], 6.5)
            nx.save_profile(self.c, 1, {**nx.profile(self.c, 1)})
            self.assertEqual(sp.goal(self.c, 1)['target']['skills']['speaking'], 6.5)
            self.assertEqual(sp.set_target(self.c, 1, {'overall': int('1' + '0' * 400)})[1], 400)  # not a 500
            # a guest's saved choices at sign-up: 四级 now, an old IELTS target still in them: the exam is kept, the target dropped
            out, code = nx.save_profile(self.c, 1, {**nx.profile(self.c, 1), 'exam': 'cet4', 'exam_target': {'overall': 7}})
            self.assertEqual((code, sp.goal(self.c, 1)['exam']), (200, 'cet4'))
            self.assertIsNone(self.c.execute('SELECT exam_target FROM next_profiles WHERE user_id=1').fetchone()[0])
            sp.set_goal(self.c, 1, {'exam': 'ielts', 'target': {'overall': 7}})
            # another exam: the target goes with it
            sp.set_goal(self.c, 1, {'exam': 'cet4'})
            self.assertIsNone(self.c.execute('SELECT exam_target FROM next_profiles WHERE user_id=1').fetchone()[0])
            self.assertEqual(sp.set_target(self.c, 1, {'overall': 7})[1], 400)  # only for IELTS
            h, _ = sp.ielts_home(self.c, 1)
            self.assertEqual((h['exam'], h['target'], h['week']), (False, None, None))
            # the target set with the exam in one call (开局), and cleared with an empty one
            g, code = sp.set_goal(self.c, 1, {'exam': 'ielts', 'target': {'overall': 6.5}})
            self.assertEqual((code, g['goal']['target']['overall']), (200, 6.5))
            sp.set_goal(self.c, 1, {'exam': 'ielts', 'target': None})
            self.assertIsNone(sp.goal(self.c, 1)['target'])

