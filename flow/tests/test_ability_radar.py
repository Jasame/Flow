"""r17: the ability radar — goals, assessments, practice evidence, history, and the plan weighted by the gap."""
import unittest, tempfile, sys, json, time, os, sqlite3
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, ability_radar as AR, grammar_bank as GB, vocab_service as vs, ui_lang

DAY = 86400


class RadarTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'radar.db'); self.p.start()
        self.env = patch.dict(os.environ, {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
                                           'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0', 'FLOW_AI_AUDIO': '1'}); self.env.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h')); self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'abroad', 'themes': [], 'minutes': 20})

    def tearDown(self):
        self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def test_scale_and_ladder(self):
        self.assertEqual([AR.level_of(x) for x in (5, 20, 39.9, 40, 79, 80, 100)], ['A1', 'A2', 'A2', 'B1', 'B2', 'C1', 'C1'])
        self.assertEqual(AR.goal_index('B1'), 55)
        self.assertEqual(AR.ladder_index({'A2': 1, 'B1': 1, 'B2': 0}), 58)  # cannot manage B2 yet: stays in B1
        self.assertEqual(AR.ladder_index({'A2': 1, 'B1': 0.5, 'B2': 0.5}), 60)
        self.assertEqual(AR.ladder_index({'A2': 0}), 18)
        self.assertEqual(AR.vocab_index(3000), 50); self.assertEqual(AR.vocab_index(20000), 100); self.assertIsNone(AR.vocab_index(0))

    def test_no_evidence_means_no_number_and_goals_default_one_level_up(self):
        r = AR.radar(self.c, 1)
        self.assertTrue(all(d['score'] is None and d['confidence'] is None for d in r['dims']))
        self.assertEqual(set(r['goals'].values()), {'B2'}); self.assertFalse(r['goals_chosen'])
        self.assertIsNone(AR.due_today(self.c, 1))  # no test step until the learner has chosen goals
        r, code = AR.set_goals(self.c, 1, {'goals': {'speaking': 'B1'}})
        self.assertEqual((code, r['goals']['speaking'], r['goals']['reading'], r['goals_chosen']), (200, 'B1', 'B2', True))
        for bad in ({'goals': {'speaking': 'Z9'}}, {'goals': {'singing': 'B1'}}, {'goals': {}}, {}):
            self.assertEqual(AR.set_goals(self.c, 1, bad)[1], 400)
        self.assertEqual(set(AR.due_today(self.c, 1)), {'listening', 'reading', 'vocab', 'grammar', 'speaking', 'writing'})

    def test_first_phase_one_weakest_skill_on_the_radar_in_the_plan_and_in_the_report(self):
        import skills_service as sk
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'abroad', 'target': 'C1', 'themes': [], 'minutes': 20})
        for skill, idx in (('vocab', 20), ('listening', 70), ('reading', 45), ('speaking', 60), ('writing', 65), ('grammar', 80)):
            AR.record(self.c, 1, skill, idx)
        for channel, goal in (('', 'B2'), ('beta', 'C1')):
            with patch.dict(os.environ, {'FLOW_CHANNEL': channel}):
                nx.phase1_use('')
                r = AR.radar(self.c, 1)
                self.assertEqual((set(r['goals'].values()), r['goals_chosen'], r['gap']), ({goal}, False, 'vocab'), channel)
                self.assertEqual(AR.weakest(self.c, 1), 'reading', channel)  # the output step: of the four it can practise
                self.assertIn('retell', [s['key'] for s in nx.home(self.c, 1)['path']['steps']], channel)
                focus = sk.report(self.c, 1)['focus'] or ''
                self.assertTrue(focus.startswith('词汇离目标最远，接下来几天'), (channel, focus))
                AR.set_goals(self.c, 1, {'goals': {'reading': 'B1'}})  # what the learner sets themself stands
                self.assertEqual(AR.radar(self.c, 1)['goals']['reading'], 'B1')
                self.c.execute('DELETE FROM next_goals'); self.c.commit()
        nx.phase1_use('')

    def test_what_may_be_said_of_the_gap(self):
        import skills_service as sk
        # G1-rules §6.6, GAP-01 to 08: the six scores as shown (None: nothing yet), whether grammar was tested → what is said
        do = {'listening': '每天听写三句', 'grammar': '每天做一轮语法混合复习'}
        cases = (('01', (100, 100, 100, 100, 100, 100), True, None, None),
                 ('02', (41, None, None, None, None, None), False, None, None),
                 ('03', (71, 74, None, 33, 73, 72), False, ('test', 'grammar', False), '语法要先测一测，才知道离目标多远（约 5 分钟）。'),
                 ('04', (71, 74, 67, 43, 73, 72), True, ('name', 'grammar', True), '语法离目标最远，接下来几天' + do['grammar'] + '。'),
                 ('05', (71, 74, 80, 78, 73, 72), False, ('name', 'listening', True), '听力离目标最远，接下来几天' + do['listening'] + '。'),
                 ('06', (41, None, None, 60, None, None), False, None, None),
                 ('07', (60, 60, 80, 90, 73, 72), True, ('do', 'listening', True), '接下来几天，' + do['listening'] + '。'),
                 ('08', (71, 74, None, None, 73, 72), False, ('name', 'listening', False), '有分数的几项里，听力离目标最远，接下来几天' + do['listening'] + '。'),
                 ('none', (None,) * 6, False, None, None),
                 ('one short of it', (99, 100, 100, 100, 100, 100), True, ('name', 'listening', True), '听力离目标最远，接下来几天' + do['listening'] + '。'))
        sk.log(self.c, 1, 'translation', 'translate', 0.5, 'B1')  # a day studied, so that nothing said is None
        for case, scores, tested, want, text in cases:
            cur = {k: {'index': None if v is None else v * AR.goal_index('B2') / 100, 'confidence': 'high', 'assessed': None,
                       'source': 'assessment' if k != 'grammar' or tested else 'practice'} for (k, _), v in zip(AR.DIMS, scores)}
            with patch.object(AR, 'current', return_value=cur):
                say, r, page = AR.gap_say(self.c, 1), sk.report(self.c, 1), AR.radar(self.c, 1)
            self.assertEqual(say and (say['say'], say['skill'], say['all']), want, case)
            self.assertEqual((r['focus'], page['gap_say']), (text, say), case)
            self.assertEqual([m['now'] for m in r['radar']['moves']], [v for v in scores if v is not None], case)
            if say:
                self.assertEqual(say['skill'], page['gap'], case)

    def test_the_report_the_plan_and_the_radar_page_never_disagree(self):
        import random
        import skills_service as sk
        kind, rnd, said = {'listening': 'dictation', 'reading': 'check', 'speaking': 'retell', 'writing': 'essay'}, random.Random(5), 0
        now = time.time()
        for n in range(40):  # learners who practise, take some tests and set goals or not; a snapshot up to a week old besides
            for t in ('next_skill_events', 'next_assess', 'next_radar', 'next_goals'):
                self.c.execute(f'DELETE FROM {t}')
            for s in kind:
                if rnd.random() < .8:
                    score, level, days = rnd.uniform(.2, 1), rnd.choice(('A2', 'B1', 'B2')), rnd.randint(0, 20)
                    for i in range(4):
                        sk.log(self.c, 1, s, kind[s], score, level, at=now - days * 86400 - i, commit=False)
            for k, _ in AR.DIMS:
                if rnd.random() < .5:
                    AR.record(self.c, 1, k, rnd.randint(20, 90), now=now - rnd.randint(0, 60) * 86400)
            if n % 3 == 0:
                AR.set_goals(self.c, 1, {'goals': {k: rnd.choice(AR.GOALS) for k, _ in AR.DIMS}})
            r, page = sk.report(self.c, 1), AR.radar(self.c, 1)
            shown = {m['label']: m['now'] for m in r['radar']['moves']}
            self.assertEqual(shown, {d['label']: d['score'] for d in page['dims'] if d['score'] is not None})
            four = {d['id']: d['score'] for d in page['dims'] if d['id'] in kind and d['score'] is not None}
            plan = AR.weakest(self.c, 1)
            self.assertEqual(four.get(plan), min(four.values()) if four else None)
            say = page['gap_say']
            named = [x for x in shown if x + '离目标最远' in (r['focus'] or '')]
            self.assertEqual(named, [AR.LABEL[page['gap']]] if say and say['say'] == 'name' else [])
            if named:
                said += 1
                self.assertEqual([x for x in shown if shown[x] <= shown[named[0]]], named)  # the lowest of the figures above it, alone
                self.assertTrue(plan == page['gap'] or page['gap'] not in kind)
        self.assertGreater(said, 25)

    def test_a_reading_check_scores_against_the_goal_and_shows_the_change_next_time(self):
        AR.set_goals(self.c, 1, {'goals': {'reading': 'B1'}})
        t, _ = AR.comprehension_test(self.c, 1, 'reading', seed=3)
        self.assertEqual([p['level'] for p in t['passages']], ['A2', 'B1', 'B2'])
        self.assertTrue(all(len(p['questions']) == 2 and all(set(q) == {'i', 'prompt', 'options'} for q in p['questions']) for p in t['passages']))
        key = lambda p, q: json.loads(nx._pack_row(self.c, 1, p['pack'])['content'])['questions'][q['i']]['answer']
        answers = [{'pack': p['pack'], 'i': q['i'], 'choice': key(p, q) if p['level'] == 'A2' else (key(p, q) + 1) % 4} for p in t['passages'] for q in p['questions']]
        r, code = AR.comprehension_score(self.c, 1, {'kind': 'reading', 'answers': answers})
        self.assertEqual((code, r['index'], r['level']), (200, 38, 'A2'))
        self.assertEqual(r['recorded']['score'], round(38 / 55 * 100))
        reading = next(d for d in AR.radar(self.c, 1)['dims'] if d['id'] == 'reading')
        self.assertEqual((reading['source'], reading['confidence'], reading['due']), ('assessment', 'high', False))
        # A month later, a better check: the radar compares with the earlier snapshot.
        self.c.execute('UPDATE next_assess SET created=created-30*86400'); self.c.execute('UPDATE next_radar SET created=created-30*86400'); self.c.commit()
        answers = [{'pack': p['pack'], 'i': q['i'], 'choice': key(p, q) if p['level'] != 'B2' else (key(p, q) + 1) % 4} for p in t['passages'] for q in p['questions']]
        AR.comprehension_score(self.c, 1, {'kind': 'reading', 'answers': answers})
        reading = next(d for d in AR.radar(self.c, 1)['dims'] if d['id'] == 'reading')
        self.assertGreater(reading['score'], reading['prev_score'])
        self.assertEqual(AR.comprehension_score(self.c, 1, {'kind': 'reading', 'answers': [{'pack': 'nope', 'i': 0, 'choice': 0}]})[1], 404)
        self.assertEqual(AR.comprehension_score(self.c, 1, {'kind': 'singing', 'answers': []})[1], 400)

    def test_the_adaptive_rule(self):
        """loop.md P3 ①: up after 3–4 of 4, down otherwise; a third text only when the second went on the same way."""
        self.assertEqual(AR.adapt_next([('B1', 4, 4)]), 'B2')
        self.assertEqual(AR.adapt_next([('B1', 2, 4)]), 'A2')
        self.assertEqual(AR.adapt_next([('B1', 3, 4), ('B2', 3, 4)]), 'C1')
        self.assertIsNone(AR.adapt_next([('B1', 3, 4), ('B2', 2, 4)]))  # found where it stops
        self.assertEqual(AR.adapt_next([('B1', 1, 4), ('A2', 0, 4)]), None)  # no level below A2 here (GOALS)
        self.assertIsNone(AR.adapt_next([('B1', 1, 4), ('A2', 2, 4)]))
        self.assertIsNone(AR.adapt_next([('A2', 1, 4)]))  # nothing easier to go to
        self.assertIsNone(AR.adapt_next([('B1', 4, 4), ('B2', 4, 4), ('C1', 4, 4)]))  # three texts at most
        self.assertEqual(AR.adapt_next([('B2', 1, 4), ('B1', 1, 4)]), 'A2')

    def test_on_the_beta_the_check_is_adaptive_and_offers_the_level_it_found(self):
        """测评能改难度、也要测得准 (第一期, loop.md P1 ① P3 ①): one text of four questions at a time; 8 questions or more a
        band away from the level the texts are picked at offer 用 B2 学; off (语流): as before, no offer, no next route."""
        self.addCleanup(nx.phase1_use, '')
        key = lambda p, q: json.loads(nx._pack_row(self.c, 1, p['pack'])['content'])['questions'][q['i']]['answer']
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('')
            t, _ = AR.comprehension_test(self.c, 1, 'reading', seed=3)
            self.assertNotIn('adaptive', t)
            self.assertEqual(AR.comprehension_next(self.c, 1, {'kind': 'reading', 'answers': []})[1], 404)
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
            nx.phase1_use('')
            t, _ = AR.comprehension_test(self.c, 1, 'reading', seed=3)
            self.assertEqual((t['adaptive'], t['max'], len(t['passages'])), (True, 3, 1))
            first = t['passages'][0]
            self.assertEqual((first['level'], len(first['questions'])), ('B1', 4))
            right = lambda p: [{'pack': p['pack'], 'i': q['i'], 'choice': key(p, q)} for q in p['questions']]
            wrong = lambda p: [{'pack': p['pack'], 'i': q['i'], 'choice': (key(p, q) + 1) % 4} for q in p['questions']]
            answers = right(first)
            n, code = AR.comprehension_next(self.c, 1, {'kind': 'reading', 'answers': answers}, seed=1)
            self.assertEqual((code, n['done'], n['passage']['level'], len(n['passage']['questions'])), (200, False, 'B2', 4))
            self.assertNotEqual(n['passage']['pack'], first['pack'])
            answers += right(n['passage'])
            n2, _ = AR.comprehension_next(self.c, 1, {'kind': 'reading', 'answers': answers})
            self.assertEqual((n2['done'], n2['passage']['level']), (False, 'C1'))  # up again: a third text
            answers += right(n2['passage'])
            self.assertEqual(AR.comprehension_next(self.c, 1, {'kind': 'reading', 'answers': answers})[0], {'done': True})  # three at most
            r, code = AR.comprehension_score(self.c, 1, {'kind': 'reading', 'answers': answers})
            self.assertEqual((code, len(answers), r['level'], r['use_level']), (200, 12, 'C1', {'level': 'C1', 'now': 'B1'}))
            # the same level, or one text only: no offer
            r, _ = AR.comprehension_score(self.c, 1, {'kind': 'reading', 'answers': right(first) + wrong(n['passage'])})
            self.assertEqual((r['level'], r['use_level']), ('B1', None))
            self.assertIsNone(AR.comprehension_score(self.c, 1, {'kind': 'reading', 'answers': right(first)})[0]['use_level'])
            for bad in ({'kind': 'singing', 'answers': answers}, {'kind': 'reading', 'answers': []}, {'kind': 'reading', 'answers': [{'pack': first['pack'], 'i': 'x'}]}):
                self.assertEqual(AR.comprehension_next(self.c, 1, bad)[1], 400)
            self.assertEqual(AR.comprehension_next(self.c, 1, {'kind': 'reading', 'answers': [{'pack': 'nope', 'i': 0}]})[1], 404)
            with patch.object(nx, 'cefr', lambda p: 'C2'):  # a text of a level the check has not (only a made-up request sends one)
                self.assertEqual(AR.comprehension_next(self.c, 1, {'kind': 'reading', 'answers': [{'pack': first['pack'], 'i': 0}]})[1], 400)
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('')
            r, _ = AR.comprehension_score(self.c, 1, {'kind': 'reading', 'answers': answers})
            self.assertNotIn('use_level', r)  # 语流: the answer as before
        nx.phase1_use('')

    def test_on_the_beta_a_change_is_told_only_past_the_threshold(self):
        """loop.md P3 ② (第一期): 涨 / 跌 only with a change of 10 or more and two tests of the skill or more, else 差不多;
        口语、写作 say they are one AI estimate; off (语流): no change field."""
        import skills_service as sk
        self.addCleanup(nx.phase1_use, '')
        AR.set_goals(self.c, 1, {'goals': {'reading': 'B2', 'speaking': 'B2'}})
        back = lambda: (self.c.execute('UPDATE next_assess SET created=created-10*86400'), self.c.execute('UPDATE next_radar SET created=created-10*86400'), self.c.commit())
        dim = lambda k: next(d for d in AR.radar(self.c, 1)['dims'] if d['id'] == k)
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
            nx.phase1_use('')
            self.assertIsNone(AR.change(self.c, 1, 'reading', 50, None))
            AR.record(self.c, 1, 'reading', 40); back()
            self.assertEqual(AR.change(self.c, 1, 'reading', 70, 50), 'same')  # one test only: not told yet
            AR.record(self.c, 1, 'reading', 45); back()
            AR.record(self.c, 1, 'reading', 60)
            d = dim('reading')
            self.assertGreaterEqual(d['score'] - d['prev_score'], 10)
            self.assertEqual((d['change'], d['ai']), ('up', False))
            self.assertEqual(AR.change(self.c, 1, 'reading', 55, 50), 'same')  # under 10 points
            self.assertEqual(AR.change(self.c, 1, 'reading', 40, 55), 'down')
            AR.record(self.c, 1, 'speaking', 50)
            self.assertTrue(dim('speaking')['ai'])
            moves = sk.report(self.c, 1)['radar']['moves']
            self.assertTrue(all('change' in m for m in moves), moves)
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('')
            self.assertNotIn('change', dim('reading'))
            self.assertFalse(any('change' in m for m in sk.report(self.c, 1)['radar']['moves']))

    def test_vocabulary_test_and_starting_check_feed_the_radar(self):
        vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 10, 'retention': 0.9})
        items = vs.test_items(seed=1)['items']
        r, code = vs.score_test(self.c, 1, {'answers': {w: w not in vs.PSEUDO for w in items}})  # knows the real words, rejects the made-up ones
        self.assertEqual(code, 200, r)
        t = GB.placement_items(self.c, seed=2)['items']
        right = lambda i: self.c.execute('SELECT answer FROM questions WHERE id=?', (i['id'],)).fetchone()[0]
        GB.placement_score(self.c, 1, {'answers': [{'question': i['id'], 'choice': right(i)} for i in t[:4]] + [{'question': i['id'], 'choice': None} for i in t[4:8]]})
        dims = {d['id']: d for d in AR.radar(self.c, 1)['dims']}
        self.assertEqual(dims['vocab']['source'], 'assessment'); self.assertIsNotNone(dims['vocab']['score'])
        self.assertEqual((dims['grammar']['source'], dims['grammar']['level']), ('assessment', 'A2'))  # A2 all right, B1 none: top of A2

    def test_both_tests_keep_how_many_were_asked_and_known_in_each_band(self):
        # the level ranges are worked out from these (G1-rules §6.3); the 正式版 keeps what it always has
        words = {w: True for w in [w for _, w in vs.book_words()['core'][:5]] + list(vs.PSEUDO)[:1]}
        words.update({w: False for w in [w for _, w in vs.book_words()['core'][5:8]] + list(vs.PSEUDO)[1:4]})
        t = GB.placement_items(self.c, seed=2)['items']
        right = lambda i: self.c.execute('SELECT answer FROM questions WHERE id=?', (i['id'],)).fetchone()[0]
        answers = [{'question': i['id'], 'choice': right(i)} for i in t[:5]] + [{'question': i['id'], 'choice': None} for i in t[5:8]]
        detail = lambda skill: json.loads(self.c.execute('SELECT detail FROM next_assess WHERE skill=? ORDER BY id DESC LIMIT 1', (skill,)).fetchone()[0])
        for beta in (False, True):
            with patch.object(nx, 'phase1', return_value=beta):
                v, code = vs.score_test(self.c, 1, {'answers': words}); self.assertEqual(code, 200, v)
                g, code = GB.placement_score(self.c, 1, {'answers': answers}); self.assertEqual((code, g['done']), (200, True), g)
            vocab, grammar = detail('vocab'), detail('grammar')
            self.assertEqual(vocab['estimate'], v['estimate'])
            self.assertEqual(grammar['scores'], {'A2': 4, 'B1': 1})
            if not beta:
                self.assertEqual((sorted(vocab), sorted(grammar)), (['estimate', 'skip_rank', 'suggest'], ['scores']))
        self.assertEqual(grammar['levels'], {'A2': {'right': 4, 'of': 4}, 'B1': {'right': 1, 'of': 4}})  # as 阅读 and 听力 keep theirs
        self.assertEqual((vocab['per']['core'], vocab['per']['beyond'], vocab['fake']), ([5, 8], [0, 0], [1, 4]))
        self.assertEqual(vocab['sizes']['core'], len(vs.book_words()['core']))
        self.assertEqual(sorted(vocab['sizes']), sorted(vocab['per']))
        self.assertFalse([w for w in words if f'"{w}"' in json.dumps(vocab)])  # counts, never which words

    def test_writing_and_speaking_are_judged_by_the_ai_and_recorded(self):
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3}, 'strength': '例子具体。', 'next': ['多用连接词']}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        text = 'I would like to learn to cook because I live alone now. ' * 6
        with patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            r, code = AR.judged(self.c, 1, 'writing', {'question': q, 'text': text, 'request_id': 'assess-writing-0001'})
        self.assertEqual(code, 200); self.assertEqual(r['result']['index'], 50); self.assertEqual(r['result']['recorded']['level'], 'B1')
        self.assertEqual(AR.judged(self.c, 1, 'writing', {'question': 'Something else?', 'text': text, 'request_id': 'assess-writing-0002'})[1], 400)
        self.assertEqual(AR.judged(self.c, 1, 'writing', {'question': q, 'text': 'Too short.', 'request_id': 'assess-writing-0003'})[1], 400)
        sq = AR.task(self.c, 1, 'speaking', seed=1)[0]['question']
        spoken = {**reply, 'scores': {'fluency': 3, 'accuracy': 3, 'range': 3, 'pronunciation': 4}, 'transcript': 'I went to Xi\'an.', 'level': 'A2', 'position': 0.9}
        audio = {'mime_type': 'audio/webm', 'data': __import__('base64').b64encode(b'\x1aE\xdf\xa3' + b'0' * 4000).decode()}
        with patch('chat_service.request_model', return_value=(json.dumps(spoken), 'stop')):
            r, code = AR.judged(self.c, 1, 'speaking', {'question': sq, 'audio': audio, 'request_id': 'assess-speaking-0001'})
        self.assertEqual(code, 200, r); self.assertEqual(r['result']['index'], 38)
        dims = {d['id']: d for d in AR.radar(self.c, 1)['dims']}
        self.assertEqual((dims['writing']['level'], dims['speaking']['level']), ('B1', 'A2'))

    def _check_assessment_replay(self, fail_balance=False):
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3},
                 'strength': '例子具体。', 'next': ['多用连接词'], 'fixes': []}
        data = {'question': AR.task(self.c, 1, 'writing', seed=1)[0]['question'], 'request_id': 'assess-replay-001',
                'text': 'I like cooking because I live alone now and it is cheap. ' * 5}
        with patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')) as model:
            if fail_balance:
                # Only the response balance read fails. The initial reservation must run normally.
                with patch('lab_service.remaining', side_effect=[sqlite3.OperationalError('busy'), None]) as balance:
                    saved, status = AR.judged(self.c, 1, 'writing', data)
                self.assertTrue(balance.called)
            else:
                saved, status = AR.judged(self.c, 1, 'writing', data)
            replay, replay_status = AR.judged(self.c, 1, 'writing', data)
        self.assertEqual((status, replay_status), (200, 200))
        self.assertTrue(replay['replayed'])
        self.assertEqual(saved['result']['recorded']['skill'], 'writing')
        for field in ('index', 'recorded'):
            self.assertEqual(replay['result'].get(field), saved['result'][field], field)
        self.assertEqual(model.call_count, 1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_assess').fetchone()[0], 1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_radar WHERE source='assessment:writing'").fetchone()[0], 1)
        self.assertEqual(self.c.execute('SELECT SUM(count) FROM ai_usage WHERE user_id=1').fetchone()[0], 1)
        self.assertEqual(self.c.execute("SELECT SUM(count) FROM ai_usage_kind WHERE user_id=1 AND kind='next-assess-writing'").fetchone()[0], 1)

    def test_assessment_replay_preserves_score_and_record(self):
        self._check_assessment_replay()

    def test_assessment_balance_read_failure_does_not_reopen_a_completed_job(self):
        self._check_assessment_replay(fail_balance=True)

    def test_assessment_rollback_includes_radar_and_daily_usage(self):
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3},
                 'strength': '例子具体。', 'next': ['多用连接词'], 'fixes': [{'from': 'I very like', 'to': 'I really like', 'why': 'very 不修饰动词'}]}
        data = {'question': AR.task(self.c, 1, 'writing', seed=1)[0]['question'], 'request_id': 'assess-atomic-001',
                'text': 'I very like cooking because I live alone now and it is cheap. ' * 5}
        with patch.object(AR, 'ASSESS_FIXES_TO_MISTAKES', True), patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')) as model:
            with patch('skills_service.mistakes_from_changes', side_effect=RuntimeError('write interrupted')):
                self.assertEqual(AR.judged(self.c, 1, 'writing', data)[1], 502)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_assess').fetchone()[0], 0)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_radar WHERE source='assessment:writing'").fetchone()[0], 0)
            saved, status = AR.judged(self.c, 1, 'writing', data)
            self.assertEqual(status, 200, saved)
            self.assertEqual(saved['result']['recorded']['skill'], 'writing')
            self.assertTrue(AR.judged(self.c, 1, 'writing', data)[0]['replayed'])
            self.assertEqual(model.call_count, 2)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_assess').fetchone()[0], 1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_radar WHERE source='assessment:writing'").fetchone()[0], 1)
        self.assertEqual(self.c.execute("SELECT SUM(count) FROM ai_usage WHERE user_id=1").fetchone()[0], 1)

    def test_what_the_writing_test_corrects_goes_to_the_mistake_book(self):
        # 错题本 says errors found in writing are collected; a 写作测评 that found some left it at 共 0 道 (2026-11-27)
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3}, 'strength': '例子具体。', 'next': ['多用连接词'],
                 'fixes': [{'from': 'I very like', 'to': 'I really like', 'why': 'very 不修饰动词', 'node': None}, {'from': '—', 'to': 'x', 'why': ''}]}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        text = 'I very like cooking because I live alone now and it is cheap. ' * 5
        with patch.object(AR, 'ASSESS_FIXES_TO_MISTAKES', True), patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')) as m:
            r, code = AR.judged(self.c, 1, 'writing', {'question': q, 'text': text, 'request_id': 'assess-writing-0101'})
        self.assertEqual(code, 200); self.assertIn('"fixes"', m.call_args[0][0][1]['content'])
        self.assertEqual(r['result']['fixes'][0]['to'], 'I really like')
        cards = nx.cards(self.c, 1, f='mistake')['items']
        self.assertEqual([(x['kind'], x['text']) for x in cards], [('fix', 'I really like')])
        row = self.c.execute('SELECT skill, extra, context FROM next_cards WHERE id=?', (cards[0]['id'],)).fetchone()
        self.assertEqual((row['skill'], json.loads(row['extra'])['rid']), ('writing', 'assess-writing-0101'))
        self.assertIn('I very like', row['context'])
        self.assertLessEqual(len(row['context']), 600); self.assertNotEqual(row['context'], text[:600])  # the sentence, not the text
        # a correction found in no sentence keeps no context; a transcript with no full stop keeps 160 characters round it
        long = 'and then ' * 120 + 'we goes home ' + 'and then ' * 120
        sk = __import__('skills_service')
        sk.mistakes_from_changes(self.c, 1, [{'from': 'they was', 'to': 'they were'}, {'from': 'we goes', 'to': 'we go'}], long, 'speaking', request_id='assess-speaking-0102', kind='assess')
        got = dict(self.c.execute("SELECT text, context FROM next_cards WHERE user_id=1 AND text IN ('they were','we go')").fetchall())
        self.assertEqual(got['they were'], '')
        self.assertIn('we goes', got['we go']); self.assertEqual(len(got['we go']), 160)
        sk.mistakes_from_changes(self.c, 1, [{'from': 'he go', 'to': 'he goes'}], 'and then ' * 50 + 'he go there', 'speaking', request_id='assess-speaking-0103', kind='assess')
        short = self.c.execute("SELECT context FROM next_cards WHERE user_id=1 AND text='he goes'").fetchone()[0]
        self.assertLessEqual(len(short), 160); self.assertIn('he go', short)  # a 461-character answer is not kept whole
        detail = json.loads(self.c.execute("SELECT detail FROM next_assess WHERE skill='writing'").fetchone()[0])
        self.assertEqual(detail['rid'], 'assess-writing-0101')
        # the result page's line about them, with its English (全英文模式; 2026-12-01 audit: it had none)
        src = Path(app.ROOT) / 'public' / 'src' / 'next'
        self.assertIn('<div class="small muted">改过的地方</div>', (src / '48-radar.js').read_text(encoding='utf-8'))  # (it says nothing of 错题本 while that is off)
        self.assertIn("'改过的地方': 'Corrections'", (src / '01-en-history.js').read_text(encoding='utf-8'))

    def test_for_now_the_corrections_are_shown_but_not_put_into_the_mistake_book(self):
        # A0 12-02 (B7's eval): the model rewrites right phrases too, so this version keeps the test's corrections out of
        # 错题本; the result still has them, and the page no longer says they were saved
        self.assertFalse(AR.ASSESS_FIXES_TO_MISTAKES)
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3}, 'strength': 'ok', 'next': [],
                 'fixes': [{'from': 'I very like', 'to': 'I really like', 'why': 'very 不能修饰动词'}]}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        with patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            r, code = AR.judged(self.c, 1, 'writing', {'question': q, 'text': 'I very like cooking because it is cheap. ' * 5, 'request_id': 'assess-writing-0701'})
        self.assertEqual((code, [f['to'] for f in r['result']['fixes']]), (200, ['I really like']))
        self.assertEqual(nx.cards(self.c, 1, f='mistake')['items'], [])
        self.assertNotIn('已收进错题本', (Path(app.ROOT) / 'public' / 'src' / 'next' / '48-radar.js').read_text(encoding='utf-8'))

    def test_a_correction_of_words_not_written_is_dropped(self):
        # the model's "from" must be in the learner's own text (as 写作批改 keeps it, writing_service._fixes): one made
        # up would go to 错题本 as a card with no sentence of theirs (B7's eval, 12-02)
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3}, 'strength': 'ok', 'next': [],
                 'fixes': [{'from': 'they was', 'to': 'they were', 'why': '主谓一致'}, {'from': 'I very like', 'to': 'I really like', 'why': 'very 不修饰动词'}]}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        with patch.object(AR, 'ASSESS_FIXES_TO_MISTAKES', True), patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            r, code = AR.judged(self.c, 1, 'writing', {'question': q, 'text': 'I very like cooking because it is cheap. ' * 5, 'request_id': 'assess-writing-0301'})
        self.assertEqual((code, [f['to'] for f in r['result']['fixes']]), (200, ['I really like']))
        self.assertEqual([x['text'] for x in nx.cards(self.c, 1, f='mistake')['items']], ['I really like'])

    def test_a_correction_that_changes_nothing_is_dropped(self):
        # B7's eval 12-02 (assess-home-office-correct): a right answer got a "fix" with the same words, a full stop
        # added, and it went to 错题本; once case, spaces and end punctuation are put aside it changes nothing
        reply = {'level': 'B2', 'position': 0.5, 'scores': {'content': 4, 'organization': 4, 'accuracy': 4, 'range': 4}, 'strength': 'ok', 'next': [],
                 'fixes': [{'from': 'does employees more good than harm', 'to': 'Does employees more good than harm.', 'why': '固定搭配'}]}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        text = 'Working from home does employees more good than harm, in my view. ' * 5
        with patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            r, code = AR.judged(self.c, 1, 'writing', {'question': q, 'text': text, 'request_id': 'assess-writing-0501'})
        self.assertEqual((code, r['result']['fixes']), (200, []))
        self.assertEqual(nx.cards(self.c, 1, f='mistake')['items'], [])

    def test_a_reason_saying_the_original_is_fine_is_not_a_mistake(self):
        # B7's eval 12-02: 「此句无误……原句可接受」 and a right phrase made 「更地道」 went to 错题本. A reason saying the
        # original is fine drops the item (not shown, no card); one that also names an error, or explains a real one
        # (「正确的说法是…」, "not acceptable", "X is correct here"), stays
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3}, 'strength': 'ok', 'next': [],
                 'fixes': [{'from': 'only five minutes on foot', 'to': "only five minutes' walk", 'why': '原句也可以，这样更地道'},
                           {'from': 'it take', 'to': 'it takes', 'why': '正确的说法是 it takes：第三人称单数'},
                           {'from': 'very nice', 'to': 'lovely', 'why': 'The original is acceptable, but lovely is warmer'},
                           {'from': 'we was', 'to': 'we were', 'why': 'Not acceptable: were is correct after we'},
                           {'from': 'I very like', 'to': 'I really like', 'why': 'very 不能修饰动词，really like 更地道'}]}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        text = 'The restaurant is only five minutes on foot and it take no time. The food was very nice and we was happy. I very like it. ' * 3
        with patch.object(AR, 'ASSESS_FIXES_TO_MISTAKES', True), patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            r, code = AR.judged(self.c, 1, 'writing', {'question': q, 'text': text, 'request_id': 'assess-writing-0601'})
        self.assertEqual((code, [f['to'] for f in r['result']['fixes']]), (200, ['it takes', 'we were', 'I really like']))
        self.assertEqual(sorted(x['text'] for x in nx.cards(self.c, 1, f='mistake')['items']), ['I really like', 'it takes', 'we were'])
        for why in ('此句无误，但固定搭配更常见为 do more good than harm to employees；原句可接受', 'No error here.', 'Grammatically correct, just less common'):
            self.assertFalse(AR._really_wrong({'why': why}), why)

    def test_only_what_the_model_marks_as_an_error_is_shown_and_carded(self):
        # B7's eval 12-02 after #659: "on foot" → "five minutes' walk" (英语习惯说…) and "can't" → "won't be able to"
        # (less formal) still went to 错题本, the reasons worded past any list. The prompt asks for kind error|better;
        # a "better" (or a word meaning it) is neither shown nor carded, a fix with no kind (an older reply) counts as an error
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3}, 'strength': 'ok', 'next': [],
                 'fixes': [{'from': 'only five minutes on foot', 'to': "only five minutes' walk", 'why': '英语习惯说 five minutes\' walk', 'kind': 'better'},
                           {'from': 'it take', 'to': 'it takes', 'why': '第三人称单数', 'kind': 'error'},
                           {'from': 'very nice', 'to': 'lovely', 'why': 'sounds warmer', 'kind': ' Suggestion '},
                           {'from': 'we was', 'to': 'we were', 'why': 'we 后面用 were', 'kind': '建议'},
                           {'from': 'I very like', 'to': 'I really like', 'why': 'very 不修饰动词'}]}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        text = 'The restaurant is only five minutes on foot and it take no time. The food was very nice and we was happy. I very like it. ' * 3
        seen = []
        def model(messages, *a, **k):
            seen.append(' '.join(m['content'] for m in messages)); return json.dumps(reply), 'stop'
        with patch.object(AR, 'ASSESS_FIXES_TO_MISTAKES', True), patch('chat_service.request_model', side_effect=model):  # (into 错题本 once switched on again)
            r, code = AR.judged(self.c, 1, 'writing', {'question': q, 'text': text, 'request_id': 'assess-writing-0701'})
        self.assertEqual((code, [f['to'] for f in r['result']['fixes']]), (200, ['it takes', 'I really like']))
        self.assertEqual(sorted(x['text'] for x in nx.cards(self.c, 1, f='mistake')['items']), ['I really like', 'it takes'])
        self.assertIn('"kind":"error 或 better"', seen[0])  # the model is asked to mark each one
        self.assertEqual([AR.suggestion(x) for x in ({'kind': 'error'}, {}, {'kind': None}, 'x', {'kind': 'SUGGESTION'}, {'kind': 'Better'}, {'kind': '可选'})], [False, False, False, False, True, True, True])

    def test_a_score_written_as_text_is_read_not_failed(self):
        # "3.5" or "4分" for a score: int() raised, run_job took it as bad content (no retry) and the whole test failed
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': '3.5', 'organization': '4分', 'accuracy': 'x', 'range': 7}, 'strength': 'ok', 'next': [], 'fixes': []}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        with patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            r, code = AR.judged(self.c, 1, 'writing', {'question': q, 'text': 'I like cooking because it is cheap. ' * 8, 'request_id': 'assess-writing-0401'})
        self.assertEqual((code, r['result']['scores']), (200, {'content': 4, 'organization': 4, 'accuracy': 1, 'range': 5}))

    def test_a_single_fix_written_as_an_object_is_still_read(self):
        # the model wrote "fixes": {...} instead of a list: the test is marked, not failed (review 12-01)
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3}, 'strength': 'ok', 'next': [],
                 'fixes': {'from': 'I very like', 'to': 'I really like', 'why': 'very 不修饰动词'}}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        with patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            r, code = AR.judged(self.c, 1, 'writing', {'question': q, 'text': 'I very like cooking because it is cheap. ' * 5, 'request_id': 'assess-writing-0201'})
        self.assertEqual((code, [f['to'] for f in r['result']['fixes']]), (200, ['I really like']))

    def test_the_plan_works_on_the_widest_gap_and_asks_for_a_test_every_few_days(self):
        AR.set_goals(self.c, 1, {'goals': {k: 'B2' for k in ('listening', 'reading', 'speaking', 'writing')}})
        AR.record(self.c, 1, 'reading', 58); AR.record(self.c, 1, 'writing', 30)
        self.assertEqual(AR.weakest(self.c, 1), 'writing')
        steps = {s['key']: s for s in nx.home(self.c, 1)['path']['steps']}
        self.assertIn('essay', steps)  # the output step practises writing, the widest gap
        self.assertTrue(steps['assess']['done'])  # tested today
        self.c.execute('UPDATE next_assess SET created=created-86400'); self.c.commit()
        self.assertNotIn('assess', [s['key'] for s in nx.home(self.c, 1)['path']['steps']])  # not again the next day
        self.c.execute('UPDATE next_assess SET created=created-3*86400'); self.c.commit()
        self.assertFalse(next(s for s in nx.home(self.c, 1)['path']['steps'] if s['key'] == 'assess')['done'])

    def test_snapshots_are_kept_weekly_between_assessments(self):
        AR.record(self.c, 1, 'reading', 50)
        n = lambda: self.c.execute('SELECT COUNT(*) FROM next_radar WHERE user_id=1').fetchone()[0]
        self.assertEqual(n(), 1)
        AR.radar(self.c, 1); self.assertEqual(n(), 1)  # an assessment snapshot is recent: no automatic one
        self.c.execute('UPDATE next_radar SET created=created-8*86400'); self.c.commit()
        AR.radar(self.c, 1); self.assertEqual(n(), 2)
        self.assertEqual(len(AR.radar(self.c, 1)['history']), 2)

    def test_an_english_page_reads_the_task_in_english_and_the_ai_gets_the_same_question(self):
        self.assertEqual({q for kind in AR.TASKS.values() for lv in kind.values() for _, q in lv}, set(AR.TASK_EN))
        zh, _ = AR.task(self.c, 1, 'writing', seed=1)
        ui_lang.use('en')
        try:
            en, _ = AR.task(self.c, 1, 'writing', seed=1)
        finally:
            ui_lang.use('zh')
        self.assertEqual((en['question'], en['level']), (zh['question'], zh['level']))
        self.assertEqual((en['task'], en['limit']), (AR.TASK_EN[en['question']], '80–180 English words'))
        self.assertEqual(zh['limit'], '80–180 个英文词')


    def test_a_path_counts_its_milestones_from_what_was_really_done(self):
        """路径 (第一期 2d), the 内测版 only: an English major's route of four stages; the stage by year, or the learner's own
        pick; each milestone counted from what the learner did (nothing stored as done), so another stage keeps it all;
        off: a 404; no identity: no route."""
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'exam', 'themes': [], 'minutes': 20})
        self.addCleanup(nx.phase1_use, '')  # whatever happens below, the switch is not left on for the next test
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('')
            self.assertEqual(nx.get(self.c, 1, '/api/next/path', {})[1], 404)
            self.assertEqual(nx.post(self.c, 1, '/api/next/path', {'stage': 'base'})[1], 404)
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
            nx.phase1_use('')
            self.assertEqual(AR.path(self.c, 1), {'path': None})  # not said who they are: no route, the page stays as it is
            nx.set_identity(self.c, 1, {'identity': 'tem', 'grade': 2})
            p = nx.get(self.c, 1, '/api/next/path', {})[0]
            self.assertEqual((p['path'], p['stage'], p['stage_source'], p['shown']), ('tem', 'tem4', 'grade', 'tem4'))
            self.assertEqual([(s['key'], s['state']) for s in p['stages']], [('base', 'open'), ('tem4', 'now'), ('express', 'later'), ('tem8', 'later')])
            ms = {m['key']: m for m in p['milestones']}
            self.assertEqual(list(ms), ['grammar-b1', 'book-tem4', 'grammar-b2', 'recite', 'radar'])  # 听写 joins with the passage page (F1)
            self.assertEqual((p['done'], p['total']), (0, 5))
            # 背过 N 篇 (F2's recite_progress): the texts learnt by heart, never more than asked; the row opens the text
            # being learnt, or the page to pick one
            rc = __import__('recite')
            self.assertEqual((ms['recite']['n'], ms['recite']['total'], ms['recite']['title'], ms['recite']['open']), (0, 5, '背过 5 篇', '#/recite'))
            for got, want in (({'done': 2, 'current': {'title': 'T', 'level': 1, 'open': '#/recite/7'}}, (2, 5, False, '#/recite/7')),
                              ({'done': 9, 'current': None}, (5, 5, True, '#/recite'))):
                with patch.object(rc, 'recite_progress', return_value=got):
                    m = {x['key']: x for x in AR.path(self.c, 1)['milestones']}['recite']
                    self.assertEqual((m['n'], m['total'], m['done'], m['open']), want)
            base = next(x for x in AR.PATHS['tem']['stages'] if x['key'] == 'base')
            self.assertEqual(AR._milestone(self.c, 1, 'recite', 3, base, {}, time.time())['total'], 3)
            with patch('ui_lang.lang', return_value='en'):
                self.assertEqual(AR._milestone(self.c, 1, 'recite', 3, base, {}, time.time())['title'], '3 texts learnt by heart')
            with patch.object(rc, 'on', return_value=False):  # 背稿 not on here: not asked for
                self.assertIsNone(AR._milestone(self.c, 1, 'recite', 3, base, {}, time.time()))
            self.assertEqual(nx.home(self.c, 1)['route'], {'title': '备考专四', 'stage': 'tem4', 'done': 0, 'total': 5})  # 今日's line
            self.assertEqual(AR.stage_goals(self.c, 1), {'listening': 'B2', 'grammar': 'B2', 'vocab': 'B2'})
            nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'abroad', 'target': 'C1', 'themes': [], 'minutes': 20})
            g, chosen = AR.goals(self.c, 1)  # the stage's levels over the target chosen at the start
            self.assertEqual((g['listening'], g['vocab'], g['writing'], chosen), ('B2', 'B2', 'C1', False))
            AR.set_goals(self.c, 1, {'goals': {'listening': 'C1'}})  # what the learner sets themself stands over both
            self.assertEqual((AR.goals(self.c, 1)[0]['listening'], AR.goals(self.c, 1)[1]), ('C1', True))
            self.c.execute('DELETE FROM next_goals'); self.c.commit()
            self.assertIn('语流自编', ms['book-tem4']['title']); self.assertIn('语流估算', ms['radar']['title'])  # D2's wording
            self.assertNotIn('官方', json.dumps(p, ensure_ascii=False)); self.assertNotIn('真题', json.dumps(p, ensure_ascii=False))
            # 听写 counts passages only (skills_service.dictation_passages), shows only when this server has passages
            # to practise, and never asks for more than there are; the sentence dictation of 学一篇 is not counted
            now = time.time()
            self.c.execute("INSERT INTO next_skill_events(user_id, skill, kind, score, pack, created) VALUES(1, 'listening', 'dictation', 0.95, 'some-text', ?)", (now - 86400,))
            self.c.commit()
            tem4 = AR.PATHS['tem']['stages'][1]
            sk = __import__('skills_service')
            self.assertEqual(sk.dictation_passages(self.c, 1)['n'], 0)  # a sentence of 学一篇 is not a passage
            for got, want in (({'n': 3, 'total': 20, 'ready': 0}, None), ({'n': 3, 'total': 20, 'ready': 12}, (3, 12, '听写 12 段，正确率过八成')),
                              ({'n': 25, 'total': 20, 'ready': 30}, (20, 20, '听写 20 段，正确率过八成'))):
                with patch.object(sk, 'dictation_passages', return_value=got):
                    m = AR._milestone(self.c, 1, 'dictation', 20, tem4, {}, now)
                    self.assertEqual(m and (m['n'], m['total'], m['title']), want)
                    self.assertEqual('dictation' in [x['key'] for x in AR.path(self.c, 1)['milestones']], bool(want))
            self.assertEqual(AR._milestone(self.c, 1, 'dictation', 20, tem4, {}, now), None if not sk.dictation_passages(self.c, 1)['ready'] else AR._milestone(self.c, 1, 'dictation', 20, tem4, {}, now))
            # a word of the book reviewed once counts; a card not yet studied does not
            vs = __import__('vocab_service')
            two = [w for _, w in vs.book_words()['tem4'][-2:]]
            before = ms['book-tem4']['n']
            for w, state in zip(two, ('review', 'new')):
                self.c.execute("INSERT INTO next_cards(user_id, text, norm, kind, source, state, known, created, due) VALUES(1, ?, ?, 'word', 'book', ?, 0, ?, ?)", (w, w, state, now, now))
            self.c.commit()
            self.assertEqual({m['key']: m['n'] for m in AR.path(self.c, 1)['milestones']}['book-tem4'], before + 1)
            # the learner's own pick wins over the year, and nothing counted is lost by it; a stage with no practice
            # written yet shows the latest one before it that has some
            p = nx.post(self.c, 1, '/api/next/path', {'stage': 'express'})[0]
            self.assertEqual((p['stage'], p['stage_source'], p['shown']), ('express', 'picked', 'tem4'))
            self.assertEqual({m['key']: m['n'] for m in p['milestones']}['book-tem4'], before + 1)
            self.assertEqual(nx.post(self.c, 1, '/api/next/path', {'stage': 'nowhere'})[1], 400)
            self.assertEqual(nx.post(self.c, 1, '/api/next/path', {})[1], 400)  # no stage named: nothing is cleared by accident
            self.assertEqual(AR.path(self.c, 1)['stage'], 'express')
            self.assertEqual(nx.post(self.c, 1, '/api/next/path', {'stage': None})[0]['stage'], 'tem4')  # back to the year's
            # a book finished under its plan stays finished when the plan moves on: the words a plan leaves out (the
            # everyday words of the core book) are left out of the count whichever book the plan is on
            core = vs.book_words()['core']
            keep = [w for r, w in core if r > vs._skip_below('core', 0)]
            self.assertLess(len(keep), len(core))
            self.c.executemany("INSERT OR IGNORE INTO next_cards(user_id, text, norm, kind, source, state, known, created, due) VALUES(1, ?, ?, 'word', 'book', 'review', 0, ?, ?)", [(w, w, now, now) for w in keep])
            self.c.commit()
            base = AR.PATHS['tem']['stages'][0]
            for book in ('core', 'tem4', None):
                if book:
                    vs.save_plan(self.c, 1, {'book': book})
                else:
                    self.c.execute('DELETE FROM next_vocab_plans WHERE user_id=1'); self.c.commit()
                m = AR._milestone(self.c, 1, 'book', 'core', base, {}, now)
                self.assertEqual((m['n'] >= m['total'], m['total']), (True, len(keep)), book)
            # the pick belongs to the route: saying another identity and coming back does not keep it
            nx.post(self.c, 1, '/api/next/path', {'stage': 'tem8'})
            nx.set_identity(self.c, 1, {'identity': 'work'}); nx.set_identity(self.c, 1, {'identity': 'tem', 'grade': 2})
            self.assertEqual((AR.path(self.c, 1)['stage'], AR.path(self.c, 1)['stage_source'], AR.path(self.c, 1)['auto']), ('tem4', 'grade', 'grade'))
            nx.set_identity(self.c, 1, {'identity': 'tem'}); self.c.execute("UPDATE next_profiles SET exam='tem8' WHERE user_id=1"); self.c.commit()
            self.assertEqual((AR.path(self.c, 1)['stage'], AR.path(self.c, 1)['stage_source']), ('tem8', 'exam'))  # no year said: by the exam
            nx.set_identity(self.c, 1, {'identity': 'tem', 'grade': 2})
            with patch('ui_lang.lang', return_value='en'):
                en = AR.path(self.c, 1)
            self.assertEqual((en['title'], en['stages'][1]['title']), ('A practice route for English majors', 'Preparing for TEM-4'))
            nx.set_identity(self.c, 1, {'identity': 'college', 'grade': 2})
            self.assertEqual(AR.path(self.c, 1), {'path': None})  # that route comes with 第二期
            self.assertIsNone(nx.home(self.c, 1)['route']); self.assertIsNone(AR.stage_goals(self.c, 1))
        nx.phase1_use('')

    def test_the_ielts_route_for_a_learner_whose_exam_is_ielts(self):
        """准备雅思 (雅思备考 1h), where 路径 and 雅思备考 are both on: three stages; the stage by the exam date (the last four
        weeks), then the level, or the learner's own pick; practice counted over the last 60 days as the week's plan
        counts it; before the route of who they are; gone with the exam or the switch."""
        import datetime, exam_sprint as sp
        self.addCleanup(nx.phase1_use, ''); self.addCleanup(nx.ielts_use, '')
        day = lambda n: (datetime.datetime.fromtimestamp(time.time(), nx.TZ).date() + datetime.timedelta(days=n)).isoformat()
        prof = {'level': 'B1', 'goal': 'exam', 'exam': 'ielts', 'themes': [], 'minutes': 20}
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
            nx.phase1_use(''); nx.ielts_use('')
            nx.save_profile(self.c, 1, prof)
            p = nx.get(self.c, 1, '/api/next/path', {})[0]
            self.assertEqual((p['path'], p['title'], p['stage'], p['stage_source']), ('ielts', '准备雅思的练习路线', 'ielts-base', 'default'))
            self.assertEqual([(s['key'], s['title'], s['state']) for s in p['stages']], [('ielts-base', '打基础', 'now'), ('ielts-skills', '分项突破', 'later'), ('ielts-sprint', '模拟冲刺', 'later')])
            self.assertEqual([m['key'] for m in p['milestones']], ['grammar-b1', 'grammar-b2', 'book-ielts', 'radar'])
            self.assertIn('非官方词表', {m['key']: m for m in p['milestones']}['book-ielts']['title'])  # D2's name for the word book
            self.assertEqual(AR.stage_goals(self.c, 1), {'vocab': 'B2', 'grammar': 'B2', 'reading': 'B2'})
            # B2 and up: 分项突破, each skill counted over the last 60 days; writing only once its page is there
            nx.save_profile(self.c, 1, {**prof, 'level': 'B2'})
            now = time.time()
            for kind, age in (('ielts', 1), ('ielts', 3), ('ielts', 61), ('ielts-writing', 2)):
                self.c.execute("INSERT INTO next_skill_events(user_id, skill, kind, score, pack, created) VALUES(1, 'speaking', ?, 0.6, 'x', ?)", (kind, now - age * 86400))
            self.c.execute("INSERT INTO next_exam_type_results(user_id,exam,type,set_id,right,total,created) VALUES(1,'ielts','tfng','a',5,7,?)", (now - 86400,)); self.c.commit()
            with patch.object(sp, 'WRITING_OPEN', True):
                p = AR.path(self.c, 1)
                self.assertEqual((p['stage'], p['stage_source'], p['stages'][0]['state']), ('ielts-skills', 'level', 'open'))
                self.assertEqual([(m['key'], m['n'], m['total'], m['open']) for m in p['milestones']],
                                 [('ielts-speaking', 2, 6, '#/speak/ielts'), ('ielts-writing', 1, 4, '#/write/ielts'), ('ielts-reading', 1, 6, '#/exam/ielts')])
                self.assertIn('最近 60 天', p['milestones'][0]['title'])
            with patch.object(sp, 'WRITING_OPEN', False):
                self.assertEqual([m['key'] for m in AR.path(self.c, 1)['milestones']], ['ielts-speaking', 'ielts-reading'])
            self.assertIsNone(AR.stage_goals(self.c, 1))  # this stage names no levels
            # the last four weeks before the date: 模拟冲刺, this week's plan as its milestone
            nx.save_profile(self.c, 1, {**prof, 'level': 'B2', 'exam_date': day(20)})
            p = AR.path(self.c, 1)
            self.assertEqual((p['stage'], p['stage_source']), ('ielts-sprint', 'date'))
            w = sp.week_plan(self.c, 1)
            self.assertEqual([(m['key'], m['n'], m['total'], m['open']) for m in p['milestones']], [('ielts-week', w['done'], w['total'], '#/ielts')])
            self.assertEqual(nx.home(self.c, 1)['route'], {'title': '模拟冲刺', 'stage': 'ielts-sprint', 'done': 0, 'total': 1})
            nx.save_profile(self.c, 1, {**prof, 'level': 'B2', 'exam_date': day(40)})
            self.assertEqual(AR.path(self.c, 1)['stage'], 'ielts-skills')
            # the learner's own pick stands; one from another route is not read as a stage of this one
            self.assertEqual(nx.post(self.c, 1, '/api/next/path', {'stage': 'tem4'})[1], 400)
            p, code = nx.post(self.c, 1, '/api/next/path', {'stage': 'ielts-base'})
            self.assertEqual((code, p['stage'], p['stage_source'], p['auto']), (200, 'ielts-base', 'picked', 'level'))
            self.assertEqual(nx.post(self.c, 1, '/api/next/path', {'stage': None})[0]['stage'], 'ielts-skills')
            # before the route of who they are; back to it with another exam, or with 雅思备考 off
            nx.set_identity(self.c, 1, {'identity': 'tem', 'grade': 2})
            self.assertEqual(AR.path(self.c, 1)['path'], 'ielts')
            with patch.object(nx, 'ielts', lambda: False):
                self.assertEqual((AR.path(self.c, 1)['path'], AR.path(self.c, 1)['stage']), ('tem', 'tem4'))
            nx.save_profile(self.c, 1, {**prof, 'exam': 'tem4'})
            self.assertEqual(AR.path(self.c, 1)['path'], 'tem')
            nx.save_profile(self.c, 1, {**prof, 'level': 'B2'})
            __import__('ui_lang').use('en'); self.addCleanup(__import__('ui_lang').use, None)
            en = AR.path(self.c, 1)
            self.assertEqual((en['title'], [s['title'] for s in en['stages']]), ('A practice route for IELTS', ['Foundations', 'Skill by skill', 'Timed practice']))
            __import__('ui_lang').use(None)
            for bad in ('官方课程', '真题', '保分', '提分'):
                self.assertNotIn(bad, json.dumps(AR.path(self.c, 1), ensure_ascii=False))
        nx.phase1_use(''); nx.ielts_use('')

if __name__ == '__main__':
    unittest.main()
