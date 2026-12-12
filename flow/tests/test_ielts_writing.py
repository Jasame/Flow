"""雅思写作批改 (ielts_writing.py, 雅思备考 1c): a Task 1 or Task 2 essay marked by the AI, with the model stood in for:
the switch and the prompt checked, errors asked for before the bands, the estimate worked out here as a cautious range
(never the model's), Task 1's figures checked against the chart and its overview rule, too little to go on, a second
draft against its first, the record in 练习记录, and an English page."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app, ai_eval, ui_lang, next_service as nx, writing_service as ws, ielts_writing as iw, ielts_speaking as ie, history_service as hs  # noqa: E402

AI_ENV = {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
          'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0', 'FLOW_TEXT_AI_MODEL': ''}
PROMPTS = {
    't2-cities': {'id': 't2-cities', 'task': 2, 'topic': 'city', 'min_words': 250, 'minutes': 40,
                  'prompt': 'Some people think that cities should spend more money on public transport than on roads. '
                            'To what extent do you agree or disagree?'},
    't1-trips': {'id': 't1-trips', 'task': 1, 'topic': 'transport', 'min_words': 150, 'minutes': 20,
                 'prompt': 'The chart below shows how people in one town travelled to work in 2000 and 2020.',
                 'chart': {'type': 'bar', 'title': 'Trips to work', 'unit': '%', 'x': ['2000', '2020'],
                           'series': [{'name': 'Car', 'values': [60, 45]}, {'name': 'Bus', 'values': [25, 30]},
                                      {'name': 'Bicycle', 'values': [15, 25]}]}},
}
PARA = ('Many cities is growing very fast and the traffic become a serious problem for people who live there. '
        'In my opinion, spending more money on public transport is a better choice than building more roads, '
        'because buses and trains can carry much more people and they produce less pollution. ')
ESSAY = '\n\n'.join([PARA * 3, PARA * 3, PARA * 2])  # about 360 words, three paragraphs
TASK1 = ('The chart shows how people travelled to work in 2000 and 2020. Overall, fewer people drove and more cycled. '
         'In 2000, 60% of people went by car, but this fell to 40% in 2020. The share of buses rose from 25% to 30%. '
         'Cycling grew the most. ') * 3
NOTES = {k: {'good': '有清楚的立场', 'why': '论点展开还不够'} for k in iw.CRITERIA}
REPLY2 = {'fixes': [{'from': 'Many cities is growing', 'to': 'Many cities are growing', 'why': '主谓一致', 'node': None},
                    {'from': 'the traffic become', 'to': 'traffic becomes', 'why': '主谓一致', 'node': None},
                    {'from': 'much more people', 'to': 'many more people', 'why': 'people 可数', 'node': None},
                    {'from': 'a phrase nobody wrote', 'to': 'x', 'why': '原文没有', 'node': None}],
          'off_topic': False, 'bands': {'task': 6, 'coherence': '6.5', 'lexical': 6, 'grammar': 5.5}, 'overall': 8.5,
          'notes': NOTES, 'comment': '立场清楚，结构完整。', 'corrected': ESSAY.replace('Many cities is', 'Many cities are')}
REPLY1 = {'fixes': [], 'overview': True, 'bands': {'task': 6.5, 'coherence': 6.5, 'lexical': 6, 'grammar': 6},
          'figures': [{'said': '60% of people went by car', 'series': 'Car', 'x': '2000', 'value': 60},
                      {'said': 'fell to 40% in 2020', 'series': 'car', 'x': '2020', 'value': '40%'},
                      {'said': 'rose from 25% to 30%', 'series': 'Bus', 'x': ' 2020', 'value': 30},
                      {'said': 'not in the essay 99%', 'series': 'Bus', 'x': '2000', 'value': 99},
                      {'said': 'Cycling grew the most', 'series': 'Train', 'x': '2020', 'value': 10}],
          'notes': NOTES, 'comment': '概述清楚。', 'corrected': TASK1}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'w.db'); self.p.start()
        self.env = patch.dict(os.environ, AI_ENV); self.env.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h')); self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B2', 'goal': 'exam', 'themes': [], 'minutes': 15})
        self.addCleanup(ui_lang.use, None)
        for p in (patch.object(iw, 'on', lambda: self.switch),
                  patch.object(ws, 'ielts_prompt', lambda pid: PROMPTS.get(pid), create=True)):
            p.start(); self.addCleanup(p.stop)
        self.switch, self.n, self.seen = True, 0, []

    def tearDown(self):
        self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def mark(self, data, reply=REPLY2):
        self.n += 1
        data = {'request_id': f'ielts-req-{self.n:06d}', **data}

        def model(msgs, audio=None, grounding=False):
            self.seen.append(msgs)
            return json.dumps(reply), 'stop'
        with patch('chat_service.request_model', side_effect=model):
            return nx.post(self.c, 1, '/api/next/writing', data)


class CountTests(unittest.TestCase):
    def test_words_are_counted_as_ielts_counts_them(self):
        self.assertEqual(iw.count("In 2020, 60% of the town's 1,200 homes had a well-known brand."), 12)


class MarkingTests(Base):
    def test_a_task_2_essay_gets_ranges_worked_out_here_and_its_errors_first(self):
        body, st = self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': ESSAY, 'seconds': 1800})
        self.assertEqual(st, 200, body)
        r = body['result']
        # the mean of the four (6, 6.5, 6, 5.5 = 6.0) as a cautious range; the model's own "overall" is not read
        self.assertEqual(r['range'], [5.5, 6.0])
        self.assertEqual([(x['key'], x['range']) for x in r['criteria']],
                         [('task', [5.5, 6.0]), ('coherence', [6.0, 6.5]), ('lexical', [5.5, 6.0]), ('grammar', [5.0, 5.5])])
        self.assertEqual(r['criteria'][0]['title'], '任务回应')
        self.assertEqual((r['criteria'][0]['good'], r['criteria'][0]['why']), ('有清楚的立场', '论点展开还不够'))
        self.assertEqual([f['to'] for f in r['fixes']], ['Many cities are growing', 'traffic becomes', 'many more people'])
        self.assertTrue(r['sentences'] and r['corrected'].count('\n\n') == 2)
        self.assertEqual((r['type'], r['prompt'], r['task'], r['seconds'], r['figures'], r['notice'], r['reason']),
                         ('ielts2', 't2-cities', PROMPTS['t2-cities']['prompt'], 1800, [], '', None))
        self.assertEqual(r['words'], iw.count(ESSAY))
        self.assertEqual(r['score'], round(6.0 / 9, 2))
        ev = self.c.execute("SELECT kind, score, pack FROM next_skill_events WHERE user_id=1").fetchall()
        self.assertEqual([(k, round(v * 9, 6), p) for k, v, p in ev], [(ie.WRITING_KIND, 6.0, 't2-cities')])  # what recent_range reads, once
        self.assertEqual(__import__('skills_service').report(self.c, 1)['outputs'], 1)  # the weekly report counts it as one output
        self.assertEqual(ie.recent_range(self.c, 1, 'writing'), [5.5, 6.0])
        system, user = self.seen[0][0]['content'], self.seen[0][1]['content']
        # errors, then the bands; our own description of each band; no overall from the model
        self.assertLess(system.index('1. 先逐句找错'), system.index('3. 最后按四项'))
        self.assertLess(system.index('"fixes":['), system.index('"bands":{'))
        self.assertIn(iw.DESCRIPTORS['task2'][1], system); self.assertNotIn(iw.DESCRIPTORS['task1'][1], system)
        self.assertIn('不要写总分', system); self.assertIn('给低的那一档', system)
        self.assertIn('至少 250 词，限时 40 分钟', user); self.assertIn('（%d 词）' % r['words'], user)
        self.assertIn('To what extent', user)
        # the record in 练习记录 shows the range; 错题本 takes at most three of the fixes
        self.assertEqual(hs._score('write', r), 'AI 估计 5.5–6.0')
        self.assertEqual(hs._title(self.c, 1, 'write-ielts2', {}), '雅思写作练习 Task 2')
        n = self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind='next-writing' AND pack='write-ielts2' AND status='complete'").fetchone()[0]
        self.assertEqual(n, 1)
        self.assertEqual(sorted(x['text'] for x in nx.cards(self.c, 1, f='mistake')['items']), ['Many cities are growing', 'many more people', 'traffic becomes'])

    def test_the_switch_and_the_prompt_are_checked(self):
        self.switch = False
        self.assertEqual(self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': ESSAY}), ({'error': '请选择写作类型'}, 400))
        self.switch = True
        self.assertEqual(self.mark({'type': 'ielts2', 'prompt': 'nope', 'text': ESSAY}), ({'error': '找不到这道题'}, 400))
        self.assertEqual(self.mark({'type': 'ielts1', 'prompt': 't2-cities', 'text': ESSAY}), ({'error': '找不到这道题'}, 400))
        self.assertEqual(self.mark({'type': 'ielts2', 'text': ESSAY}), ({'error': '找不到这道题'}, 400))
        self.assertEqual(self.seen, [])  # none of them reached the model
        # the other types do not take the IELTS ones through their own reading
        self.assertEqual(ws._read({'type': 'ielts2', 'text': ESSAY})[3], ({'error': '请选择写作类型'}, 400))

    def test_task_1_figures_are_checked_against_the_chart(self):
        body, st = self.mark({'type': 'ielts1', 'prompt': 't1-trips', 'text': TASK1}, REPLY1)
        self.assertEqual(st, 200, body)
        figs = body['result']['figures']
        # only what the learner wrote, of a series and an item the chart has (names as the chart has them, case aside)
        self.assertEqual([(f['said'], f['series'], f['x'], f['value'], f['real'], f['ok']) for f in figs],
                         [('60% of people went by car', 'Car', '2000', 60, 60, True), ('fell to 40% in 2020', 'Car', '2020', 40, 45, False),
                          ('rose from 25% to 30%', 'Bus', '2020', 30, 30, True)])  # the chart's own names kept
        self.assertEqual(body['result']['criteria'][0]['title'], '任务完成')
        user = self.seen[0][1]['content']
        self.assertIn('Car：2000=60 | 2020=45', user); self.assertIn('单位：%', user)
        self.assertIn(iw.DESCRIPTORS['task1'][1], self.seen[0][0]['content'])
        self.assertIn('notice', body['result'])
        system = self.seen[0][0]['content']
        self.assertIn('写的数和数据表不一样的一定要列', system); self.assertIn('变化量、差值、倍数', system)
        self.assertIn('估分只看作文本身', system)

    def test_figures_as_a_model_writes_them(self):
        self.assertEqual([iw._num(v) for v in (45, 45.5, '60%', '1,200', '2.5', ' 7 million', '3/4', True, 'forty', None, float('nan'))],
                         [45, 45.5, 60, 1200, 2.5, 7, None, None, None, None, None])
        pie = {'type': 'pie', 'unit': '%', 'x': ['Rent', 'Food'], 'series': [{'name': '', 'values': [38, 24]}]}
        got = iw.figures([{'said': 'rent takes 38%', 'series': 'share', 'x': 'rent', 'value': '38%'},
                          {'said': 'food 1,200', 'series': '', 'x': 'Food', 'value': '1,200'}], 'Rent takes 38% and food 1,200.', pie)
        self.assertEqual([(f['x'], f['real'], f['ok']) for f in got], [('Rent', 38, True), ('Food', 24, False)])
        self.assertEqual(iw.figures([{'said': 'x'}], 'x', None), [])
        # "about" / "just over": rounded further is still right; said plainly, the same number is wrong
        bar = {'type': 'bar', 'unit': '%', 'x': ['2010'], 'series': [{'name': 'Car', 'values': [43]}]}
        rough = iw.figures([{'said': 'about 40% drove', 'series': 'Car', 'x': '2010', 'value': 40}], 'In 2010 about 40% drove.', bar)
        plain = iw.figures([{'said': '40% drove', 'series': 'Car', 'x': '2010', 'value': 40}], 'In 2010, 40% drove.', bar)
        self.assertEqual((rough[0]['ok'], plain[0]['ok']), (True, False))

    def test_task_1_without_a_word_on_the_overview_is_asked_again(self):
        reply = {k: v for k, v in REPLY1.items() if k != 'overview'}
        body, st = self.mark({'type': 'ielts1', 'prompt': 't1-trips', 'text': TASK1}, reply)
        self.assertNotEqual(st, 200); self.assertEqual(len(self.seen), 3)

    def test_task_1_without_an_overview_is_at_most_5_for_the_task(self):
        body, st = self.mark({'type': 'ielts1', 'prompt': 't1-trips', 'text': TASK1}, {**REPLY1, 'overview': False})
        self.assertEqual(st, 200, body)
        r = body['result']
        self.assertEqual(r['criteria'][0]['range'], [4.5, 5.0])
        self.assertEqual(r['range'], ie.band_range((5 + 6.5 + 6 + 6) / 4))
        self.assertIn('概述', r['notice'])

    def test_too_little_to_go_on_gives_no_range_and_says_why(self):
        short = 'Public transport is better than roads because buses carry many people. ' * 8  # under half of 250 words
        body, st = self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': short}, {**REPLY2, 'fixes': []})
        self.assertEqual(st, 200, body)
        r = body['result']
        self.assertIsNone(r['range']); self.assertIn('字数太少', r['reason']); self.assertIn('少于题目要求的 250 词', r['notice'])
        self.assertTrue(all(x['range'] is None for x in r['criteria'])); self.assertNotIn('score', r)
        self.assertEqual(hs._score('write', r), '')
        body, st = self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': ESSAY}, {**REPLY2, 'off_topic': True})
        self.assertEqual((st, body['result']['range']), (200, None)); self.assertIn('关系不大', body['result']['reason'])
        self.assertEqual(len(body['result']['fixes']), 3)  # the corrections still come back

    def test_time_over_is_noticed(self):
        body, st = self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': ESSAY, 'seconds': 50 * 60})
        self.assertIn('超过了这一题建议的 40 分钟', body['result']['notice'])
        body, st = self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': ESSAY, 'seconds': 'x'})
        self.assertIsNone(body['result']['seconds'])

    def test_a_second_draft_comes_with_its_first_drafts_range(self):
        first, st = self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': ESSAY})
        second_text = ESSAY.replace('Many cities is growing', 'Many cities are growing').replace('much more people', 'many more people')
        body, st = self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': second_text, 'prev': first['request_id']},
                             {**REPLY2, 'bands': {'task': 6.5, 'coherence': 6.5, 'lexical': 6.5, 'grammar': 6}})
        self.assertEqual(st, 200, body)
        r = body['result']
        self.assertEqual((r['prev'], r['prev_range'], r['prev_fixed']), (first['request_id'], [5.5, 6.0], 2))
        self.assertEqual(r['range'], [6.0, 6.5])
        self.assertNotIn('5.5', self.seen[1][0]['content'] + self.seen[1][1]['content'])  # the first estimate is not shown to the model
        # another type's record is not a first draft; another essay altogether gets its range but no count of fixes
        body, st = self.mark({'type': 'ielts1', 'prompt': 't1-trips', 'text': TASK1, 'prev': first['request_id']}, REPLY1)
        self.assertEqual((body['result']['prev_range'], body['result']['prev_fixed']), (None, None))
        other = ('Cities need better buses and safer cycle lanes, and the money for them should come from road budgets. ' * 14)
        body, st = self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': other, 'prev': first['request_id']}, {**REPLY2, 'fixes': []})
        self.assertEqual((body['result']['prev_range'], body['result']['prev_fixed']), ([5.5, 6.0], None))

    def test_someone_elses_record_is_not_a_first_draft(self):
        first, st = self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': ESSAY})
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('other', 'h')); self.c.commit()
        nx.save_profile(self.c, 2, {'level': 'B1', 'goal': 'exam', 'themes': [], 'minutes': 15})
        with patch('chat_service.request_model', return_value=(json.dumps(REPLY2), 'stop')):
            body, st = nx.post(self.c, 2, '/api/next/writing', {'request_id': 'ielts-other-000001', 'type': 'ielts2', 'prompt': 't2-cities',
                                                                 'text': ESSAY, 'prev': first['request_id']})
        self.assertEqual(st, 200, body)
        self.assertEqual((body['result']['prev_range'], body['result']['prev_fixed']), (None, None))

    def test_a_replay_is_the_kept_answer_and_files_nothing_again(self):
        data = {'request_id': 'ielts-replay-000001', 'type': 'ielts2', 'prompt': 't2-cities', 'text': ESSAY}
        with patch('chat_service.request_model', return_value=(json.dumps(REPLY2), 'stop')) as m:
            a, st = nx.post(self.c, 1, '/api/next/writing', data)
            b, st2 = nx.post(self.c, 1, '/api/next/writing', data)
        self.assertEqual((st, st2, m.call_count), (200, 200, 1))
        self.assertTrue(b.get('replayed')); self.assertEqual(a['result'], b['result'])
        self.assertEqual(len(nx.cards(self.c, 1, f='mistake')['items']), 3)

    def test_failed_learning_write_cannot_leave_a_completed_job_or_partial_score(self):
        import sqlite3
        data = {'request_id': 'ielts-write-fault-001', 'type': 'ielts2', 'prompt': 't2-cities', 'text': ESSAY}
        def submit():
            return nx.post(self.c, 1, '/api/next/writing', data)
        def scores():
            return self.c.execute('SELECT count(*) FROM next_skill_events WHERE kind=?', (ie.WRITING_KIND,)).fetchone()[0]
        with patch('chat_service.request_model', return_value=(json.dumps(REPLY2), 'stop')) as model:
            with patch('progress_service.note_evidence', side_effect=sqlite3.OperationalError('write interrupted')):
                self.assertEqual(submit()[1], 502)
            self.assertEqual(self.c.execute('SELECT status FROM lab_jobs WHERE request_id=?', (data['request_id'],)).fetchone()[0], 'failed')
            self.assertEqual(scores(), 0)
            self.assertEqual(self.c.execute('SELECT COALESCE(sum(count),0) FROM ai_usage WHERE user_id=1').fetchone()[0], 0)
            self.assertEqual(submit()[1], 200)
            self.assertTrue(submit()[0]['replayed'])
            self.assertEqual(model.call_count, 2)
            self.assertEqual(scores(), 1)
            self.assertEqual(len(nx.cards(self.c, 1, f='mistake')['items']), 3)
            self.assertEqual(self.c.execute('SELECT sum(count) FROM ai_usage WHERE user_id=1').fetchone()[0], 1)

    def test_bands_missing_is_asked_again_and_then_not_kept(self):
        body, st = self.mark({'type': 'ielts2', 'prompt': 't2-cities', 'text': ESSAY}, {**REPLY2, 'bands': {'task': 6}})
        self.assertNotEqual(st, 200)
        self.assertEqual(len(self.seen), 3)

    def test_an_english_page_gets_english_explanations_and_notices(self):
        ui_lang.use('en')
        body, st = self.mark({'type': 'ielts1', 'prompt': 't1-trips', 'text': TASK1}, {**REPLY1, 'overview': False})
        self.assertEqual(st, 200, body)
        self.assertIn('"why":"英文一句"', self.seen[0][0]['content'])
        self.assertIn('overview', body['result']['notice']); self.assertEqual(body['result']['criteria'][0]['title'], 'Task Achievement')


class EvalTests(Base):
    """The eval's ielts group (ai_eval.check_ielts, _ielts): its essays and what passes."""
    def test_the_essays_are_taken_by_the_site_and_their_wrong_figures_are_in_them(self):
        g = ai_eval.load()['ielts']
        own = {p['id']: p for p in g['prompts']}
        with patch.object(ws, 'ielts_prompt', lambda pid: own.get(pid), create=True):
            for case in g['cases']:
                typ, item, text, seconds, prev, err = iw._read({'type': case['type'], 'prompt': case['prompt'], 'text': case['text']})
                self.assertIsNone(err, case['id'])
                self.assertGreaterEqual(iw.count(text), item['min_words'] if case['rank'] == 1 else item['min_words'] // 2, case['id'])
                for frag in case.get('wrong') or []:
                    self.assertIn(frag, case['text'])
        self.assertEqual({c['type'] for c in g['cases']}, set(iw.TYPES))
        for pair in {c['pair'] for c in g['cases']}:
            self.assertEqual(sorted(c['rank'] for c in g['cases'] if c['pair'] == pair), [1, 2])

    def test_what_passes(self):
        g = ai_eval.load()['ielts']
        r = lambda lo, figs=(): {'range': [lo, lo + 0.5], 'figures': [{'said': s, 'real': 1, 'ok': ok} for s, ok in figs]}
        good1 = [r(7.0, [('in 70% of homes', True)])] * 3
        poor1 = [r(5.0, [('tablet is 20%', False), ('laptop is 87%', False)])] * 3
        runs = {'ielts2-money-good': [r(7.0), r(7.0), r(7.5)], 'ielts2-money-poor': [r(5.0)] * 3,
                'ielts1-devices-good': good1, 'ielts1-devices-poor': poor1}
        self.assertEqual(ai_eval.check_ielts(g['cases'], runs), {})
        bad = {**runs, 'ielts2-money-good': [r(5.5), r(6.5), r(5.5)],  # unstable, and too close to the poor one
               'ielts1-devices-poor': [r(5.0, [('tablet is 20%', False)])] * 2 + [None],
               'ielts1-devices-good': [r(7.0, [('in 70% of homes', False)])] * 2 + [r(7.0)]}
        why = ai_eval.check_ielts(g['cases'], bad)
        self.assertTrue(any('差了 1 分' in w for w in why['ielts2-money-good']))
        self.assertTrue(any('拉开不到' in w for w in why['ielts2-money-poor']))
        self.assertTrue(any('没有估分区间' in w for w in why['ielts1-devices-poor']))
        self.assertTrue(any('标成写错' in w for w in why['ielts1-devices-good']))
        inflated = {**runs, 'ielts2-money-poor': [r(6.5)] * 3, 'ielts2-money-good': [r(8.0)] * 3}
        self.assertTrue(any('不在合理的' in w for w in ai_eval.check_ielts(g['cases'], inflated)['ielts2-money-poor']))

    def test_a_run_marks_each_essay_three_times_on_the_evals_own_prompts(self):
        g = ai_eval.load()['ielts']
        bands = {'good': {'task': 7, 'coherence': 7, 'lexical': 7, 'grammar': 7}, 'poor': {'task': 5, 'coherence': 5, 'lexical': 5, 'grammar': 4.5}}
        calls = []

        def model(msgs, audio=None, grounding=False):
            user = msgs[1]['content']
            calls.append(user)
            poor = 'parents is the first teacher' in user or 'laptop is 87%' in user
            figs = [{'said': 'tablet is 20%', 'series': 'Tablet', 'x': '2010', 'value': 20}] if 'laptop is 87%' in user else []
            return json.dumps({'fixes': [], 'figures': figs, 'overview': True, 'off_topic': False, 'bands': bands['poor' if poor else 'good'],
                               'notes': NOTES, 'comment': '好。', 'corrected': ''}), 'stop'
        said = []
        self.switch = False  # the run turns it on itself, and back after
        with patch('chat_service.request_model', side_effect=model):
            report = ai_eval.run({'pack': ai_eval.load()['pack'], 'ielts': g}, ('ielts',), say=said.append)
        self.assertEqual(len(calls), len(g['cases']) * ai_eval.IELTS_TRIES)
        items = [x for x in report['items'] if x['kind'] == 'ielts']
        self.assertEqual({x['id']: x['ok'] for x in items}, {c['id']: c['id'] != 'ielts1-devices-poor' for c in g['cases']})  # 87% not flagged
        self.assertEqual(report['summary']['ielts'], {'passed': 3, 'total': 4})
        self.assertEqual(items[0]['ranges'], [[6.5, 7.0]] * 3)
        self.assertIn('数据表：', calls[-1])
        self.assertFalse(iw.on())


if __name__ == '__main__':
    unittest.main()
