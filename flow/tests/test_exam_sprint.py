"""考试冲刺 (r27): the exam goal and its date, the countdown word plan, the score trend, question-type practice
(original items whose answers rest on their texts) and what 今日's plan adds in the last four weeks."""
import datetime, json, os, re, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, exam_service as ex, exam_sprint as sp, exam_types as T, exam_written as W, vocab_service as vs, ui_lang

DAY = 86400


def words(line):
    """How the page splits a 改错 line into words to tap (42-sprint.js does the same)."""
    return [''.join(ch for ch in w.lower() if ch.isalpha() or ch in "'-").strip("'-") for w in line.split()]


class ContentTests(unittest.TestCase):
    """Every answer rests on its text, and every set is whole."""

    def test_two_types_per_exam_about_twenty_items_each(self):
        self.assertEqual(set(T.TYPES), set(ex.EXAMS))
        for exam, types in T.TYPES.items():
            self.assertEqual(len(types), 2, exam)
            for t in types:
                n = sum(len(s['items']) for s in t['sets'])
                self.assertTrue(18 <= n <= 22, (exam, t['id'], n))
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
                            if k == 'choice':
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
            p, _ = ex.paper(self.c, 1, 'ky')
            r, _ = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': {'vocab': [0] * 10, 'grammar': [0] * 8, 'reading': [0] * 4}, 'seconds': 600})
            self.c.execute('UPDATE next_exam_results SET created=? WHERE paper=?', (self.now - (3 - k) * DAY, p['paper'])); self.c.commit()
        tr = sp.trend(self.c, 1, 'ky')
        self.assertEqual(len(tr), 3)
        self.assertEqual(set(tr[0]['parts']), {'vocab', 'grammar', 'reading'})
        self.assertEqual([t['day'] for t in tr], sorted(t['day'] for t in tr))
        self.assertEqual(sp.trend(self.c, 2, 'ky'), [])
        o, _ = ex.overview(self.c, 1)
        ky = next(e for e in o['exams'] if e['id'] == 'ky')
        self.assertEqual(len(ky['trend']), 3)
        self.assertEqual([t['id'] for t in next(e for e in o['exams'] if e['id'] == 'cet4')['types']], ['banked', 'match'])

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
        # every type makes a card that can be answered again: four options or fewer, the right one among them
        for exam, types in T.TYPES.items():
            for t in types:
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
            if exam in ex.FULL:  # 四级、六级: every part of the paper, 仔细阅读 as many passages as the others
                self.assertEqual([ex.set_minutes(exam, m) for m in (10, 15, 20, 60)], [sum(ex.part_minutes(exam, n).values()) for n in (1, 1, 2, 2)], exam)
                self.assertEqual(ex.part_minutes(exam, 3)['reading'], int(3 * share + 0.5))
                continue
            self.assertEqual([ex.set_minutes(exam, m) for m in (10, 15, 20, 60)], [int(ex.BASE_MINUTES + n * share + 0.5) for n in (1, 1, 2, 2)], exam)
            self.assertEqual(ex.set_minutes(exam, 15, sprint=True), int(ex.BASE_MINUTES + 3 * share + 0.5), exam)
        reading = lambda p: len(next(x for x in p['parts'] if x['key'] == 'reading')['passages'])
        for exam in ('ky', 'cet4'):
            nx.save_profile(self.c, 1, {**nx.profile(self.c, 1), 'minutes': 15})
            self.goal('', None)
            p, _ = ex.paper(self.c, 1, exam)  # 15 minutes a day
            self.assertEqual((reading(p), p['minutes']), (1, ex.set_minutes(exam, 15)))
            nx.save_profile(self.c, 1, {**nx.profile(self.c, 1), 'minutes': 30})
            p, _ = ex.paper(self.c, 1, exam)
            self.assertEqual((reading(p), p['minutes']), (2, ex.set_minutes(exam, 30)))
            self.goal(exam, 20)  # the last four weeks before this exam: three passages
            p, _ = ex.paper(self.c, 1, exam)
            self.assertEqual((reading(p), p['minutes']), (3, ex.set_minutes(exam, 30, sprint=True)), exam)
            self.assertEqual(sum(x['minutes'] for x in p['parts'] if 'minutes' in x) or p['minutes'], p['minutes'])
            self.assertEqual(reading(ex.paper(self.c, 1, 'cet6' if exam == 'cet4' else 'ielts')[0]), 2)  # another exam than the one coming
            r, _ = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': {}, 'seconds': 60})
            self.assertEqual((r['minutes'], r['parts'][-1]['of']), (p['minutes'], 3 * ex.READING_Q))
            cur = next(x for x in ex.overview(self.c, 1)[0]['exams'] if x['id'] == exam)
            self.assertEqual(cur['minutes'], ex.set_minutes(exam, 30, sprint=True))
        g, _ = ex.paper(self.c, None, 'ky')  # a guest: the set as before
        self.assertEqual((reading(g), g['minutes']), (2, ex.EXAMS['ky']['minutes']))
        g, _ = ex.paper(self.c, None, 'cet4')  # 四级 for a guest: no 写作 and 翻译 (the AI marks them for a learner)
        self.assertEqual((reading(g), g['minutes']), (2, sum(ex.part_minutes('cet4', 2, written=False).values())))

    def test_a_missed_word_carries_its_recording(self):
        p, _ = ex.paper(self.c, 1, 'ky')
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

class ListenTests(unittest.TestCase):
    def test_a_second_recording_started_gives_the_first_its_button_back(self):
        # 四六级听力: two passages share one player; starting the second stopped the first without its end, so its button
        # stayed on 正在播放… and its second listen was lost (review 12-01). A recording that fails to load falls back.
        js = (Path(app.ROOT) / 'public' / 'src' / 'next' / '42-exam.js').read_text(encoding='utf-8')
        fn = js[js.index('  function examListen('):js.index('  async function examPaper(')]
        self.assertLess(fn.index('if (exPlaying) exPlaying();'), fn.index('NAR.stop();'))
        self.assertIn('exPlaying = done;', fn); self.assertIn('try { ready = await load(); } catch (e) { ready = false; }', fn)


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


class FullPaperTests(unittest.TestCase):
    """四级、六级's set follows the paper (PRODUCT-CHANGES 第 6 条: learner2's 六级整套 had only grammar): 写作 → 听力 →
    阅读（选词填空、长篇匹配、仔细阅读）→ 翻译, the intro naming what it covers and what it leaves out, 写作 and 翻译
    marked by writing_service (the model stood in for) into the set's result and 错题本."""
    ORDER = ['writing', 'listening', 'banked', 'match', 'reading', 'translation']
    AI_ENV = {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
              'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0', 'FLOW_TEXT_AI_MODEL': ''}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'full.db'); self.p.start()
        self.env = patch.dict(os.environ, self.AI_ENV); self.env.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other'):
            self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()
        for uid in (1, 2):
            nx.save_profile(self.c, uid, {'level': 'B2', 'goal': 'exam', 'themes': [], 'minutes': 15})
        self.addCleanup(ui_lang.use, None)

    def tearDown(self):
        self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def kept(self, p):
        return json.loads(self.c.execute('SELECT content FROM next_exam_papers WHERE id=?', (p['paper'],)).fetchone()['content'])

    def test_a_cet6_set_lists_its_parts_in_the_paper_order(self):
        for exam in ('cet6', 'cet4'):
            p, code = ex.paper(self.c, 1, exam)
            self.assertEqual(code, 200)
            self.assertEqual([x['key'] for x in p['parts']], self.ORDER, exam)
            self.assertTrue(p['full'])
            self.assertTrue(p['intro'].startswith('这套练：写作、听力、阅读（选词填空、长篇匹配、仔细阅读）、翻译。'), p['intro'])
            self.assertNotIn('没有写作', p['intro'])
            self.assertIn({'cet4': '短篇新闻', 'cet6': '讲座'}[exam], p['intro'])  # what its listening is not
            self.assertNotIn('"answer"', json.dumps(p['parts'], ensure_ascii=False))  # the answers stay on the server
            parts = {x['key']: x for x in p['parts']}
            # 写作: one of Flow's own tasks with the exam's word limits; 翻译: one of its own paragraphs
            w, t = parts['writing'], parts['translation']
            self.assertIn(w['task']['id'], [x['id'] for x in W.WRITING[exam]]); self.assertEqual(tuple(w['task']['words']), W.WORDS[exam])
            self.assertIn(t['task']['id'], [x['id'] for x in W.TRANSLATION[exam]]); self.assertEqual((w['source'], t['source']), ('Flow 自编', 'Flow 自编'))
            # 听力: a conversation or interview first, four questions a passage, the recording or the text for the voice
            ls = parts['listening']['passages']
            packs = {x['id']: x for _, x in nx._public_packs(self.c)}
            self.assertEqual(len(ls), ex.LISTEN_N)
            self.assertIn(packs[ls[0]['pack']]['genre'], ex.TALKS)
            self.assertTrue(all(len(x['items']) == ex.LISTEN_Q and x['body'] and 'voices' in x['audio'] for x in ls))
            self.assertFalse({x['pack'] for x in ls} & {x['pack'] for x in parts['reading']['passages']})  # not read again in 仔细阅读
            # 选词填空 and 长篇匹配: the next set of 题型专练
            self.assertEqual(parts['banked']['set']['kind'], 'bank'); self.assertEqual(parts['match']['set']['kind'], 'match')
            # each part its minutes, the set their sum, as the exam's row says
            self.assertEqual(p['minutes'], sum(x['minutes'] for x in p['parts']))
            row = next(e for e in ex.overview(self.c, 1)[0]['exams'] if e['id'] == exam)
            self.assertEqual(([x['key'] for x in row['parts']], row['minutes']), (self.ORDER, p['minutes']))
        self.assertIsNone(next(e for e in ex.overview(self.c, 1)[0]['exams'] if e['id'] == 'ky')['parts'])  # the others as before
        self.assertEqual([x['key'] for x in ex.paper(self.c, 1, 'ky')[0]['parts']], ['vocab', 'grammar', 'reading'])

    def test_the_intro_names_the_parts_it_leaves_out(self):
        g, _ = ex.paper(self.c, None, 'cet6')  # a guest: no AI marking, so no 写作 and 翻译
        self.assertEqual([x['key'] for x in g['parts']], ['listening', 'banked', 'match', 'reading'])
        self.assertTrue(g['intro'].startswith('这套练：听力、阅读（选词填空、长篇匹配、仔细阅读）。没有写作、翻译：要登录后由 AI 批改。'), g['intro'])
        with patch.object(ex, '_listening', lambda *a: []):  # no listening passage
            p, _ = ex.paper(self.c, 1, 'cet6')
            self.assertEqual([x['key'] for x in p['parts']], ['writing', 'banked', 'match', 'reading', 'translation'])
            self.assertTrue(p['intro'].startswith('这套练：写作、阅读（选词填空、长篇匹配、仔细阅读）、翻译。没有听力：'), p['intro'])
            self.assertNotIn('讲座', p['intro'])
            ui_lang.use('en')
            p, _ = ex.paper(self.c, 1, 'cet6')
            self.assertTrue(p['intro'].startswith('This set covers writing, reading (banked cloze, matching, careful reading), translation. No listening:'), p['intro'])
            self.assertEqual([x['title'] for x in p['parts']][0], 'Writing')

    def test_handing_in_marks_listening_and_reading_and_keeps_the_misses(self):
        p, _ = ex.paper(self.c, 1, 'cet6')
        key, parts = self.kept(p), {x['key']: x for x in p['parts']}
        bset = next(x for x in T.TYPES['cet6'][0]['sets'] if x['id'] == key['banked'])
        mset = next(x for x in T.TYPES['cet6'][1]['sets'] if x['id'] == key['match'])
        listen = [x['answer'] for x in key['listening']]
        answers = {'listening': [(listen[0] + 1) % 4] + listen[1:], 'banked': [i['answer'] for i in bset['items']],
                   'match': [i['answer'] for i in mset['items']][:-1] + [None], 'reading': [x['answer'] for x in key['reading']]}
        r, code = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': answers, 'seconds': 3000})
        self.assertEqual(code, 200)
        self.assertEqual([x['key'] for x in r['parts']], ['listening', 'banked', 'match', 'reading'])  # 写作、翻译 come after
        self.assertEqual(r['written'], ['writing', 'translation'])
        self.assertEqual([x['right'] for x in r['parts']], [len(listen) - 1, len(bset['items']), len(mset['items']) - 1, len(key['reading'])])
        self.assertEqual(r['total'], len(listen) + len(bset['items']) + len(mset['items']) + len(key['reading']))
        # the missed listening question in 错题本 (the blank is no evidence); 题型专练 counts the 选词填空 set as done
        cards = [x['norm'] for x in self.c.execute("SELECT norm FROM next_cards WHERE user_id=1 AND source='mistake'")]
        self.assertEqual(cards, [f"q:{key['listening'][0]['pack']}:0"])
        self.assertNotEqual(sp.type_set(self.c, 1, 'cet6', 'banked')[0]['set']['id'], key['banked'])
        self.assertEqual(ex.submit(self.c, 1, {'paper': p['paper'], 'answers': answers})[1], 404)  # handed in once
        self.assertEqual(len(sp.trend(self.c, 1, 'cet6')), 1)

    def test_writing_and_translation_go_through_writing_service_into_the_result(self):
        p, _ = ex.paper(self.c, 1, 'cet6')
        parts = {x['key']: x for x in p['parts']}
        r, _ = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': {}, 'seconds': 600})
        essay = ('Failure is not the end of learning. Last year I failed my first driving test because I was too nervous. '
                 'I learned that I should practise more calmly, and the next time I passed it easily.')
        replies = {'cet': {'comment': '切题，例子具体。', 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3}, 'level': 'B2',
                           'fixes': [{'from': 'practise more calmly', 'to': 'practise more and stay calm', 'why': '意思更清楚', 'node': None}],
                           'corrected': essay.replace('practise more calmly', 'practise more and stay calm')},
                   'zh2en': {'comment': '意思基本准确。', 'fixes': [{'from': 'pay money', 'to': 'pay', 'why': 'pay 本身就是付钱', 'node': None},
                                                                   {'from': 'very fast', 'to': 'rapidly', 'why': '更正式', 'node': None}],
                             'corrected': 'Mobile payment has spread rapidly in China. People pay by scanning a code.'}}
        seen = []

        def mark(typ, text, task, paper):
            def model(msgs, audio=None, grounding=False):
                seen.append(msgs)
                return json.dumps(replies[typ]), 'stop'
            with patch('chat_service.request_model', side_effect=model):
                return nx.post(self.c, 1, '/api/next/writing', {'type': typ, 'text': text, 'task': task, 'exam_paper': paper,
                                                                'request_id': f'exam-w-{typ}-{len(seen):04d}'})
        body, st = mark('cet', essay, parts['writing']['task']['prompt'], r['paper'])
        self.assertEqual(st, 200, body)
        self.assertEqual(body['result']['band'], {'range': '10–12', 'of': 15})
        self.assertIn('四六级作文', seen[0][0]['content'])  # writing_service's own prompt, no other
        trans = 'Mobile payment has spread very fast in China. People pay money by scanning a code.'
        body, st = mark('zh2en', trans, parts['translation']['task']['zh'], r['paper'])
        self.assertEqual(st, 200, body)
        self.assertIn(parts['translation']['task']['zh'], seen[1][1]['content'])
        # the set's result has both, in the paper's order; 写作 by its rubric scores (13 of 20) also in 成绩走势
        got = json.loads(self.c.execute('SELECT parts FROM next_exam_results WHERE paper=?', (r['paper'],)).fetchone()[0])
        self.assertEqual([x['key'] for x in got], ['writing', 'listening', 'banked', 'match', 'reading', 'translation'])
        w, t = got[0], got[-1]
        self.assertEqual((w['right'], w['of'], w['band'], w['fixes']), (13, 20, '10–12', 1))
        self.assertEqual((t['fixes'], 'of' in t), (2, False))  # a translation's marking has no score
        self.assertEqual(sp.trend(self.c, 1, 'cet6')[-1]['parts']['writing'], 65)
        self.assertEqual(ex.history(self.c, 1, 'cet6')[-1]['parts'][0]['key'], 'writing')
        # the corrections in 错题本, as 写作批改's
        fixes = {x['text']: x['skill'] for x in self.c.execute("SELECT text, skill FROM next_cards WHERE user_id=1 AND source='mistake'")}
        self.assertEqual(fixes, {'practise more and stay calm': 'writing', 'pay': 'translation', 'rapidly': 'translation'})
        # marked again (another try): one part each, not two
        mark('cet', essay, parts['writing']['task']['prompt'], r['paper'])
        got = json.loads(self.c.execute('SELECT parts FROM next_exam_results WHERE paper=?', (r['paper'],)).fetchone()[0])
        self.assertEqual([x['key'] for x in got].count('writing'), 1)
        # someone else's set, or one of another exam, gets nothing
        self.assertFalse(ex.written(self.c, 2, r['paper'], 'cet', body['result']))
        k, _ = ex.paper(self.c, 1, 'ky'); kr, _ = ex.submit(self.c, 1, {'paper': k['paper'], 'answers': {}})
        self.assertFalse(ex.written(self.c, 1, kr['paper'], 'cet', body['result']))


    def test_the_page_draws_each_part_and_sends_writing_to_writing_feedback(self):
        src = Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next'
        page = (src / '42-exam.js').read_text(encoding='utf-8')
        # 写作 and 翻译 go to 写作批改 with the set they belong to, and are shown as 写作批改 shows them
        self.assertIn("api('/api/next/writing', { ...body, exam_paper: r.paper", page)
        self.assertIn("type: 'cet'", page); self.assertIn("type: 'zh2en'", page); self.assertIn('writeResult(x)', page)
        # 选词填空 and 长篇匹配 are 题型专练's blocks; 听力 plays a recording or the server's voice, twice at most
        self.assertIn('typeSet(pt.set, a)', page); self.assertIn("NAR.play(0, null, null, done)", page); self.assertIn('LONG.start(', page)
        self.assertIn('p.intro', page)
        # two markings on one page: the copy button is not an id
        self.assertNotIn('wrCopy', (src / '49-write.js').read_text(encoding='utf-8') + (src / '86-history.js').read_text(encoding='utf-8'))
        sprint = (src / '42-sprint.js').read_text(encoding='utf-8')
        self.assertIn('function typeSet(s, ans, onChange)', sprint); self.assertIn('ts.bind(view)', sprint)
        for k in ('writing', 'listening', 'banked', 'match'):
            self.assertIn(f'{k}:', sprint[sprint.index('const PART_TITLE'):][:200])  # 成绩走势 draws the paper's parts


if __name__ == '__main__':
    unittest.main()
