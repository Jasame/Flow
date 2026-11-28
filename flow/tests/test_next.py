import datetime, re, unittest, tempfile, sys, json, os, threading, time, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, lab_service as lab

REWRITE = {'verdict': 'minor', 'summary': '意思清楚，时态需要统一。', 'corrected': 'If I had left earlier, I would have caught the bus.',
           'changes': [{'from': 'would catch', 'to': 'would have caught', 'why': '与过去事实相反要用 would have done'}],
           'versions': [{'label': '更自然', 'text': 'Had I left earlier, I would have made the bus.', 'why': '倒装更紧凑'},
                        {'label': '更正式', 'text': 'Had I departed earlier, I would have caught the bus.', 'why': '用词更正式'},
                        {'label': '更简洁', 'text': 'Leaving earlier would have got me the bus.', 'why': '更短'}],
           'keep': {'text': 'make the bus', 'meaning': '赶上公交'}}


class NextServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'next.db'); self.p.start()
        self.env = patch.dict(os.environ, {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
                                           'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0'}); self.env.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other'): self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()

    def tearDown(self):
        self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def pid(self, level='B2'):
        return nx.home(self.c, None, level)['today'][0]['id']

    def test_guest_home_uses_requested_level_and_profile_overrides(self):
        h = nx.home(self.c, None, 'A2')
        self.assertEqual(h['level'], 'A2'); self.assertEqual(len(h['today']), 3)
        self.assertTrue(all(x['level'] == 'A2' for x in h['today'])); self.assertIsNone(h['stats'])
        self.assertEqual(nx.save_profile(self.c, 1, {'level': 'C1', 'goal': 'work', 'themes': ['work', 'bogus'], 'minutes': 15})[1], 200)
        h = nx.home(self.c, 1, 'A2')
        self.assertEqual(h['level'], 'C1'); self.assertTrue(all(x['level'] in ('C1', 'B2') for x in h['today']))
        self.assertEqual(h['profile']['themes'], ['work']); self.assertTrue(all(x['theme'] == 'work' for x in h['today']))
        self.assertEqual(nx.save_profile(self.c, 1, {'level': 'Z9'})[1], 400)

    def test_minutes_and_exam_date_chosen_in_the_steps_are_kept(self):
        """新手引导缩短 (PRODUCT-CHANGES 2): the steps send 每天大概多久 and the exam's date only when chosen; 我的 says 还没设
        until then (minutes_set), and a page that sends the profile back as it had it does not make it chosen."""
        p = nx.save_profile(self.c, 1, {'goals': ['daily'], 'target': 'B1'})[0]['profile']
        self.assertEqual((p['minutes'], p['minutes_set']), (10, False))  # 10 for the plan meanwhile, not chosen
        exam = __import__('exam_sprint').available()[0]
        day = (datetime.date.today() + datetime.timedelta(days=60)).isoformat()
        out, st = nx.save_profile(self.c, 1, {'goals': ['exam'], 'target': 'B2', 'level': 'B1', 'level_source': 'guess', 'exam': exam, 'exam_date': day, 'minutes': 20})
        self.assertEqual(st, 200, out)
        p = out['profile']
        self.assertEqual((p['minutes'], p['minutes_set'], p['exam'], p['exam_date']), (20, True, exam, day))
        self.assertEqual(nx.save_profile(self.c, 1, {**p, 'level': 'A2'})[0]['profile']['minutes'], 20)  # 用 A2 开始学: kept
        self.assertTrue(nx.profile(self.c, 1)['minutes_set'])
        q = nx.save_profile(self.c, 2, {'goals': ['work'], 'target': 'B2'})[0]['profile']
        q = nx.save_profile(self.c, 2, {**q, 'level': 'B2'})[0]['profile']  # 换到 B2 (posts the profile back)
        self.assertFalse(q['minutes_set'])
        self.assertTrue(nx.save_profile(self.c, 2, {'level': 'B2', 'minutes': 10})[0]['profile']['minutes_set'])  # 10 chosen by hand
        self.assertEqual(nx.save_profile(self.c, 2, {'level': 'B2', 'minutes': 7})[0]['profile']['minutes'], 10)  # not one of MINUTES

    def test_zero_start_chinese_help_and_an_untested_level(self):
        """「我是零基础，从头开始」 (PRODUCT-CHANGES 3): A2, 中文辅助 kept with the account (使用习惯 zh), the sentences' Chinese
        that is kept already in the material (no AI asked), 还没测 until a test, the levels in plain words."""
        p = nx.save_profile(self.c, 1, {'goals': ['daily'], 'target': 'A2', 'level': 'A2', 'level_source': 'guess'})[0]['profile']
        self.assertEqual((p['level'], p['target'], p['level_source']), ('A2', 'A2', 'guess'))
        self.assertFalse(nx.zh_help(p))
        self.assertEqual(nx.set_prefs(self.c, 1, {'zh': 'on'}), ({'prefs': {'zh': 'on'}}, 200))
        self.assertTrue(nx.zh_help(nx.profile(self.c, 1)))
        self.assertEqual(nx.set_prefs(self.c, 1, {'zh': 'maybe'})[1], 400)
        self.assertTrue(nx.home(self.c, 1, 'B1')['level_guess'])  # 还没测: 今日 offers 测词汇量
        pid = nx.home(self.c, 1, 'A2')['today'][0]['id']
        ss = nx.material(self.c, 1, pid)[0]['sentences']
        self.c.execute('INSERT INTO next_explains VALUES(?,?,?,?,?)', (pid, ss[0], 'B1', json.dumps({'translation': '别的档的译文'}), 0))
        self.c.execute('INSERT INTO next_explains VALUES(?,?,?,?,?)', (pid, ss[0], 'A2', json.dumps({'translation': '第一句的中文'}), 0))
        self.c.execute('INSERT INTO next_explains VALUES(?,?,?,?,?)', (pid, ss[1], 'B2@en', json.dumps({'translation': '第二句的中文'}), 0))
        self.c.execute('INSERT INTO next_explains VALUES(?,?,?,?,?)', (pid, 'Not in this text.', 'A2', json.dumps({'translation': '无关'}), 0))
        self.c.commit()
        with patch('chat_service.request_model', side_effect=AssertionError('no AI when the page opens')):
            m, st = nx.material(self.c, 1, pid)
        self.assertEqual(st, 200)
        self.assertEqual(m['sentence_zh'], {ss[0]: '第一句的中文', ss[1]: '第二句的中文'})  # this level's first; only this text's
        __import__('ability_radar').record(self.c, 1, 'vocab', 30, {'estimate': 1500})  # 测词汇量 taken
        self.assertFalse(nx.home(self.c, 1, 'B1')['level_guess'])
        meta = nx.meta()
        self.assertEqual({t['id']: t['label'] for t in meta['targets']},
                         {'A2': '能看懂简单句子', 'B1': '能读日常短文', 'B2': '能读一般文章、开会交流', 'C1': '能读专业和长文章'})
        self.assertEqual(next(l for l in meta['levels'] if l['id'] == 'A2')['plain'], '能看懂简单句子')

    def test_zero_start_begins_at_a1_lesson_one_with_chinese_under_every_sentence(self):
        """PRODUCT-CHANGES 3, step two: 「我是零基础，从头开始」 sends target A2 with level A1 (09-start.js ZERO_LEVEL):
        A1, 起步. 今日's first text is lesson 1 of the A1 starter dialogues, and its listening page has the Chinese of every
        sentence from the text itself, with no AI asked and no AI 讲解 kept."""
        p = nx.save_profile(self.c, 1, {'goals': ['daily'], 'target': 'A2', 'level': nx.ZERO, 'level_source': 'guess'})[0]['profile']
        self.assertEqual((p['level'], p['target'], p['level_source']), ('A1', 'A2', 'guess'))
        nx.set_prefs(self.c, 1, {'zh': 'on'})
        h = nx.home(self.c, 1)
        self.assertEqual((h['level'], h['level_label'], h['level_up'], h['level_guess']), ('A1', '起步', 'A2', True))
        self.assertTrue(all(x['level'] == 'A1' and x['featured'] for x in h['today']), h['today'])
        lessons = {r['id']: json.loads(r['content']).get('lesson') for r in self.c.execute("SELECT id, content FROM lab_packs WHERE id LIKE 'v5-%-a1-%'")}
        self.assertGreaterEqual(len(lessons), 10); self.assertLessEqual(len(lessons), 20)
        self.assertEqual(sorted(lessons.values()), list(range(1, len(lessons) + 1)))
        self.assertEqual([lessons[x['id']] for x in h['today']], [1, 2, 3])  # a course, in order
        with patch('chat_service.request_model', side_effect=AssertionError('no AI when the page opens')):
            m, st = nx.material(self.c, 1, h['today'][0]['id'])
        self.assertEqual(st, 200)
        self.assertEqual(set(m['sentence_zh']), set(m['sentences']))  # 听: Chinese under every line
        self.assertTrue(all(re.search('[\u4e00-\u9fff]', z) for z in m['sentence_zh'].values()), m['sentence_zh'])
        self.assertEqual(m['origin']['ai'], 'AI 辅助编写'); self.assertFalse(m['origin']['reviewed_by_human'])  # for a person to read
        self.assertEqual(m['audio']['voices'], [])  # no recordings: the page reads it sentence by sentence (AI 朗读)
        nx.mark(self.c, 1, h['today'][0]['id'], 'check')
        self.assertEqual([lessons[x['id']] for x in nx.home(self.c, 1)['today']], [2, 3, 4])
        # a learner who works for 工作沟通 starts with the workplace lesson, then the course in order
        nx.save_profile(self.c, 2, {'goals': ['work'], 'target': 'A2', 'level': nx.ZERO, 'level_source': 'guess'})
        first = nx.home(self.c, 2)['today']
        self.assertEqual(first[0]['id'], 'v5-work-a1-first-day-at-work'); self.assertEqual(lessons[first[1]['id']], 1)

    def test_target_a2_without_zero_start_still_starts_at_a2(self):
        """A1 is where 「我是零基础」, a test or the learner's own choice puts them, never a guess from the target alone:
        a 中考 learner (target A2) and any other target-A2 learner start at A2 as before the A1 band; 今日 gives A2 texts."""
        zk = nx.TARGET_FOR['zk']; self.assertEqual(zk, 'A2')
        p = nx.save_profile(self.c, 1, {'goals': ['exam'], 'target': zk, 'exam': 'zk'})[0]['profile']
        self.assertEqual((p['level'], p['target'], p['level_source']), ('A2', 'A2', 'guess'))
        self.assertTrue(all(x['level'] == 'A2' for x in nx.home(self.c, 1)['today']))
        p = nx.save_profile(self.c, 2, {'goals': ['daily'], 'target': 'A2'})[0]['profile']
        self.assertEqual(p['level'], 'A2')
        self.assertEqual(nx.save_profile(self.c, 2, {**p, 'level': 'A1', 'level_source': 'placed'})[0]['profile']['level'], 'A1')  # a test
        self.assertEqual(nx.save_profile(self.c, 2, {'level': 'A1'})[0]['profile']['level_source'], 'self')  # chosen in 我的

    def test_a1_band_and_its_bounds(self):
        """A1 is the first band: nothing is guessed, suggested or placed below it, and it is no target to reach."""
        self.assertEqual(nx.BANDS, ('A1', 'A2', 'B1', 'B2', 'C1')); self.assertEqual(tuple(nx.LEVELS), nx.BANDS)
        self.assertEqual([nx.below(t) for t in ('A1', 'A2', 'B1', 'B2', 'C1', 'Z9', None)], ['A2', 'A2', 'A2', 'B1', 'B2', 'B1', 'B1'])
        self.assertEqual(set(nx.TARGET_FOR.values()) - set(nx.TARGETS), set())
        self.assertNotIn('A1', nx.TARGETS)
        meta = nx.meta()
        self.assertEqual([l['id'] for l in meta['levels']], list(nx.BANDS))
        self.assertEqual(next(l for l in meta['levels'] if l['id'] == 'A1')['plain'], '能听懂、会说最简单的几句')
        self.assertNotIn('A1', [t['id'] for t in meta['targets']])
        p = nx.save_profile(self.c, 1, {'goals': ['daily'], 'target': 'B1'})[0]['profile']
        self.assertEqual(nx.save_profile(self.c, 1, {**p, 'target': 'A1'})[0]['profile']['target'], 'B1')  # not a target
        self.assertEqual(nx.save_profile(self.c, 2, {'target': 'A1'})[1], 400)
        self.assertEqual(nx.save_profile(self.c, 2, {'level': 'A1'})[0]['profile']['level'], 'A1')  # chosen by hand: fine
        self.assertEqual(nx.UP_LEVEL['A1'], 'A2'); self.assertNotIn('A1', nx.UP_LEVEL.values())
        sk = __import__('skills_service')
        self.assertIsNone(sk._easier(self.c, 2, 'A1', time.time()))  # 回归模式: nothing one level below A1
        self.assertEqual(sk._easier(self.c, 2, 'A2', time.time())['easier'], 'A1')
        self.assertEqual(sk._vocab_level(600), 'A1'); self.assertEqual(sk._vocab_level(1500), 'A2')
        now = time.time()
        for score in (0.2, 0.95):  # a struggling A1 learner is never moved down; a strong one is moved up to A2
            self.c.execute('DELETE FROM next_skill_events')
            for k in range(6):
                self.c.execute('INSERT INTO next_skill_events(user_id,skill,kind,score,level,pack,created) VALUES(2,?,?,?,?,?,?)',
                               ('reading', 'check', score, 'A1', 'v5-life-a1-nice-to-meet-you', now - k * 60))
            self.c.commit()
            got = sk.suggest_level(self.c, 2, now)
            self.assertEqual(got and got['to'], None if score < 0.5 else 'A2')
        self.assertEqual(next(x for x in sk.ability(self.c, 2, now)['skills'] if x['id'] == 'reading')['level'], 'A1')  # 阅读 measured at A1
        er = __import__('easy_reading')
        self.assertEqual([er._target('A1', o) for o in (-1, 0, 1)], ['A1', 'A1', 'A2'])
        self.assertEqual(__import__('ability_radar').goals(self.c, 2)[0]['reading'], 'A2')  # a default one level up
        vs = __import__('vocab_service')
        self.assertTrue(set(nx.BANDS) <= set(vs.LEVEL_BOOK) and set(nx.BANDS) <= set(vs.LEVEL_ORDER))
        self.assertEqual(vs.LEVEL_BOOK['A1'], 'core')

    def test_every_band_opens_every_page(self):
        """Every place that looks a level up in a table or by its index (BANDS.index, LEVELS[level], the AI's level lines)
        works for every band, A1 included: 今日 with its plan, a material, the graph, a point, the library, 轻松读, the
        skills, the radar's goals and the rewrite prompt."""
        import output_service, two_lines, ai_lang
        for k in nx.BANDS:
            for table in (nx.LEVEL_NODES, nx.PLAIN, output_service.LEVEL_NOTE, two_lines.LEVEL_NOTE, ai_lang.VOICE):
                self.assertIn(k, table, (k, table))
            self.assertTrue(nx._level_voice(k))
        pid = 'v5-life-a1-nice-to-meet-you'
        for uid, k in enumerate(nx.BANDS, start=1):
            if uid > 2:
                self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (f'u{uid}', 'h'))
            self.c.commit()
            self.assertEqual(nx.save_profile(self.c, uid, {'level': k, 'goals': ['exam'], 'minutes': 10})[1], 200, k)
            h = nx.home(self.c, uid)
            self.assertEqual(h['level'], k); self.assertEqual(len(h['today']), 3, k)
            self.assertTrue(h['path']['steps'], k)
            self.assertEqual(nx.material(self.c, uid, pid)[1], 200, k)
            g = nx.graph(self.c, uid)
            self.assertTrue(g['route']); self.assertTrue(any(n['focus'] for t in g['topics'] for n in t['nodes']), k)
            self.assertEqual(nx.node(self.c, uid, 'tense-present')[1], 200, k)
            self.assertEqual(nx.library(self.c, uid, k)['total'] > 0, True, k)
            self.assertEqual(__import__('easy_reading').listing(self.c, uid)[1], 200, k)
            __import__('skills_service').ability(self.c, uid)
            __import__('ability_radar').goals(self.c, uid)
        sounds = next(s for s in nx.home(self.c, 1)['path']['steps'] if s['key'] in ('sounds', 'retell', 'essay', 'dictate', 'translate', 'model'))
        self.assertEqual(sounds['key'], 'sounds')  # A1 at 10 minutes: 发音入门, the starter dialogues after it
        def short(msgs):  # an A1 rewrite of the length the prompt asks for, in short sentences
            lo, hi = map(int, re.search(r'(\d+)–(\d+) 个英文单词', msgs[1]['content']).groups())
            return json.dumps({'body': ' '.join(['I like it.'] * ((lo + hi) // 6)), 'notes': []}), 'stop'
        with patch('chat_service.request_model', side_effect=short) as model:
            self.assertEqual(nx.variant(self.c, 3, {'pack': self.pid('B1'), 'level': 'A1', 'request_id': 'next-var-a1-0001'})[1], 200)
        self.assertIn('CEFR A1 难度（起步）', model.call_args[0][0][1]['content'])

    def test_daily_picks_are_stable_within_a_day_and_skip_finished_material(self):
        a = [x['id'] for x in nx.home(self.c, 1, 'B1')['today']]
        self.assertEqual(a, [x['id'] for x in nx.home(self.c, 1, 'B1')['today']])
        nx.mark(self.c, 1, a[0], 'check')
        self.assertNotIn(a[0], [x['id'] for x in nx.home(self.c, 1, 'B1')['today']])

    def test_material_hides_answers_and_marks_words_above_level(self):
        pid = self.pid('B2')
        m, s = nx.material(self.c, None, pid, 'A2')
        self.assertEqual(s, 200); self.assertGreaterEqual(len(m['sentences']), 2)
        self.assertNotIn('answer', json.dumps(m['questions']))
        hard_a2 = set(m['hard'])
        m2, _ = nx.material(self.c, None, pid, 'C1')
        self.assertGreater(len(hard_a2), len(m2['hard']))
        self.assertTrue(m['can_variant']); self.assertIn('prompt', m['task'])
        self.assertEqual(nx.material(self.c, None, 'nope', 'B1')[1], 404)

    def test_lookup_handles_inflections(self):
        for w, lemma in [('decisions', 'decision'), ('stopped', 'stop'), ('arrived', 'arrive'), ('Cities', 'city'), ('news', 'news'),
                         ('hoping', 'hope'), ('biggest', 'big'), ('explained', 'explain')]:
            self.assertEqual(nx.lookup(w)['lemma'], lemma, w)
        self.assertIsNone(nx.lookup('qwzxv'))

    def test_lookup_handles_irregular_forms(self):
        for w, lemma in (('went', 'go'), ('bought', 'buy'), ('mice', 'mouse'), ('taught', 'teach'), ('were', 'be'), ('are', 'be'), ('geese', 'goose')):
            self.assertEqual(nx.lookup(w)['lemma'], lemma, w)
        for w in ('left', 'found', 'saw'):  # also words of their own: they keep their own entries
            self.assertEqual(nx.lookup(w)['lemma'], w)
        self.assertEqual(nx.easiest_rank('went'), nx.easiest_rank('go'))

    def test_check_records_evidence_only_for_members_and_marks_step(self):
        pid = self.pid()
        pack = json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (pid,)).fetchone()[0])
        last = len(pack['questions']) - 1
        out, s = nx.check(self.c, None, {'pack': pid, 'index': 0, 'choice': pack['questions'][0]['answer']})
        self.assertEqual((s, out['correct']), (200, True))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM learning_events').fetchone()[0], 0)
        nx.check(self.c, 1, {'pack': pid, 'index': last, 'choice': 0})
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM learning_events WHERE user_id=1 AND kind='next-check'").fetchone()[0], 1)
        self.assertIn('check', nx.material(self.c, 1, pid)[0]['steps'])
        self.assertEqual(nx.check(self.c, 1, {'pack': pid, 'index': 99, 'choice': 0})[1], 400)

    def test_a_word_saved_today_is_first_reviewed_tomorrow(self):
        # the owner, 2026-11-26 (语流 B1): from tomorrow 00:00 Beijing time; saving it again keeps the card's schedule
        at = datetime.datetime(2026, 11, 26, 23, 30, tzinfo=nx.TZ).timestamp()
        with patch('next_service.time.time', return_value=at):
            card = nx.save_card(self.c, 1, {'text': 'ponder'})[0]['card']
        due = self.c.execute('SELECT due FROM next_cards WHERE id=?', (card['id'],)).fetchone()[0]
        self.assertEqual(due, datetime.datetime(2026, 11, 27, tzinfo=nx.TZ).timestamp())
        self.c.execute('UPDATE next_cards SET due=? WHERE id=?', (at - 60, card['id'])); self.c.commit()  # due again later on
        with patch('next_service.time.time', return_value=at + 3600):
            nx.save_card(self.c, 1, {'text': 'Ponder', 'meaning': '沉思'})
        self.assertEqual(self.c.execute('SELECT due FROM next_cards WHERE id=?', (card['id'],)).fetchone()[0], at - 60)

    def test_cards_save_dedupe_scope_and_delete(self):
        out, s = nx.save_card(self.c, 1, {'text': 'decisions', 'context': 'We need to explain our decisions.', 'pack': 'x'})
        self.assertEqual(s, 200); self.assertEqual(out['card']['kind'], 'word'); self.assertIn('决定', out['card']['meaning'])
        again, _ = nx.save_card(self.c, 1, {'text': 'Decisions!', 'meaning': '决策'})
        self.assertTrue(again['existing']); self.assertEqual(again['card']['meaning'], '决策')
        self.assertEqual(nx.save_card(self.c, 1, {'text': 'a long way to go'})[0]['card']['kind'], 'phrase')
        self.assertEqual(nx.save_card(self.c, 1, {'text': '中文'})[1], 400)
        self.assertEqual(nx.cards(self.c, 2)['total'], 0); self.assertEqual(nx.cards(self.c, 1, 'way')['total'], 1)
        cid = out['card']['id']
        self.assertEqual(nx.delete_card(self.c, 2, {'id': cid})[1], 404)
        self.assertEqual(nx.delete_card(self.c, 1, {'id': cid})[1], 200)

    def test_rewrite_is_validated_quota_counted_and_marks_output(self):
        pid = self.pid()
        with patch.dict(os.environ, {'FLOW_AI_USER_DAILY_LIMIT': '1'}), patch('chat_service.request_model', return_value=(json.dumps(REWRITE), 'stop')) as model:
            out, s = nx.rewrite(self.c, 1, {'pack': pid, 'text': 'If I left earlier I would catch the bus.', 'request_id': 'next-rw-0001'})
            self.assertEqual(s, 200); r = out['result']
            self.assertEqual(len(r['versions']), 3); self.assertEqual(r['keep']['text'], 'make the bus')
            self.assertIn('output', nx.material(self.c, 1, pid)[0]['steps'])
            self.assertEqual(nx.rewrite(self.c, 1, {'pack': pid, 'text': 'If I left earlier I would catch the bus.', 'request_id': 'next-rw-0001'})[1], 200)
            self.assertEqual(nx.rewrite(self.c, 1, {'pack': pid, 'text': 'Another try at the sentence.', 'request_id': 'next-rw-0002'})[1], 429)
            self.assertEqual(model.call_count, 1)
        self.assertEqual(nx.rewrite(self.c, 1, {'pack': pid, 'text': '只有中文', 'request_id': 'next-rw-0003'})[1], 400)
        with patch('chat_service.request_model', return_value=(json.dumps({'summary': 'x', 'corrected': 'y'}), 'stop')):
            self.assertEqual(nx.rewrite(self.c, 1, {'pack': pid, 'text': 'Valid english text here.', 'request_id': 'next-rw-0004'})[1], 502)

    def test_variant_generated_once_then_shared(self):
        pid = self.pid('B2')
        body = json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (pid,)).fetchone()[0])['body']
        simple = ' '.join(['I went to the hall late.'] * max(2, len(body.split()) // 7))
        with patch('chat_service.request_model', return_value=(json.dumps({'body': simple, 'notes': [{'text': 'go late', 'meaning': '晚到'}]}), 'stop')) as model:
            out, s = nx.variant(self.c, 1, {'pack': pid, 'level': 'A2', 'request_id': 'next-var-0001'})
            self.assertEqual((s, out['cached']), (200, False))
            out2, s2 = nx.variant(self.c, 2, {'pack': pid, 'level': 'A2', 'request_id': 'next-var-0002'})
            self.assertEqual((s2, out2['cached']), (200, True)); self.assertEqual(model.call_count, 1)
        nx.save_profile(self.c, 2, {'level': 'A2'})
        m = nx.material(self.c, 2, pid)[0]
        self.assertEqual(m['variant']['level'], 'A2'); self.assertEqual(' '.join(m['sentences']), simple)
        with patch('chat_service.request_model', return_value=(json.dumps({'body': 'Too short.'}), 'stop')):
            self.assertEqual(nx.variant(self.c, 1, {'pack': pid, 'level': 'C1', 'request_id': 'next-var-0003'})[1], 502)


class NextHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'h.db'); self.p.start()
        self.env = patch.dict(os.environ, {'FLOW_COOKIE_SECURE': '0'}); self.env.start()
        app.SECURE = False
        app.init()
        with app.db() as c:
            c.execute('INSERT INTO users(username,password,storage_ok,terms_version) VALUES(?,?,1,?)', ('learner', app.password('correct horse battery'), __import__('privacy_service').CONSENT_VERSION))  # agreed to 数据存放在香港
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler); threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.cookie = ''

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def call(self, path, data=None, csrf=None):
        h = {'Content-Type': 'application/json', 'Cookie': self.cookie}
        if csrf: h['X-CSRF-Token'] = csrf
        req = urllib.request.Request(f'http://127.0.0.1:{self.srv.server_address[1]}{path}', data=json.dumps(data).encode() if data is not None else None, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                if r.headers.get('Set-Cookie'): self.cookie = r.headers['Set-Cookie'].split(';')[0]
                return r.status, r.read()
        except urllib.error.HTTPError as e: return e.code, e.read()

    def test_page_guest_routes_and_member_routes(self):
        s, body = self.call('/next'); self.assertEqual(s, 200); self.assertIn(b'/next.js', body)
        for a in ('/next.js', '/next.css'): self.assertEqual(self.call(a)[0], 200)
        self.assertEqual(json.loads(self.call('/api/next/meta')[1])['levels'][0]['id'], 'A1')  # 起步 first
        home = json.loads(self.call('/api/next/home?level=B1')[1]); pid = home['today'][0]['id']
        self.assertEqual(self.call('/api/next/material?id=' + pid)[0], 200)
        self.assertEqual(json.loads(self.call('/api/next/lookup?w=decisions')[1])['entry']['lemma'], 'decision')
        self.assertEqual(self.call('/api/next/check', {'pack': pid, 'index': 0, 'choice': 0})[0], 200)
        self.assertEqual(self.call('/api/next/cards')[0], 401)
        self.assertEqual(self.call('/api/next/cards', {'text': 'hello'})[0], 401)
        self.assertEqual(self.call('/api/login', {'username': 'learner', 'password': 'correct horse battery'})[0], 200)
        csrf = json.loads(self.call('/api/session')[1])['user']['csrf']
        self.assertEqual(self.call('/api/next/cards', {'text': 'hello there'})[0], 403)
        self.assertEqual(self.call('/api/next/profile', {'level': 'B2', 'themes': ['science']}, csrf)[0], 200)
        self.assertEqual(self.call('/api/next/cards', {'text': 'hello there'}, csrf)[0], 200)
        q = json.loads(self.call('/api/next/review')[1]); self.assertEqual((q['due'], q['new'], len(q['items'])), (0, 0, 0))  # saved today, reviewed from tomorrow
        self.assertEqual(json.loads(self.call('/api/next/home')[1])['level'], 'B2')
        self.assertEqual(self.call('/api/next/nothing')[0], 404)

    def test_the_word_index_for_the_phones_search_is_the_learners_own_words_in_one_go(self):
        # 语流 C1 (iOS 专属 7): the whole list at once, versioned; not the mistakes, saved sentences or sentence patterns
        self.assertEqual(self.call('/api/next/cards/index')[0], 401)
        self.assertEqual(self.call('/api/login', {'username': 'learner', 'password': 'correct horse battery'})[0], 200)
        csrf = json.loads(self.call('/api/session')[1])['user']['csrf']
        self.assertEqual(self.call('/api/next/profile', {'level': 'B2', 'themes': ['science']}, csrf)[0], 200)
        long = '确认' * 30
        with app.db() as c:
            uid = c.execute("SELECT id FROM users WHERE username='learner'").fetchone()[0]
            for k, (text, kind, meaning, source) in enumerate([('confirm', 'word', 'v. 确认, 证实；批准', 'book'), ('make up for', 'phrase', '弥补', ''),
                                                               ('lengthy', 'word', long, 'book'), ('q:1', 'word', '阅读理解错题', 'mistake'),
                                                               ('I wish I could go.', 'sentence', '我希望我能去。', ''), ('so … that', 'phrase', '句型｜例：so tired that…', '')]):
                c.execute('INSERT INTO next_cards(user_id,text,norm,meaning,kind,source,created,due) VALUES(?,?,?,?,?,?,?,?)',
                          (uid, text, text.lower(), meaning, kind, source, 1000 + k, 0))
            c.commit()
        st, body = self.call('/api/next/cards/index'); got = json.loads(body)
        self.assertEqual(st, 200)
        self.assertEqual([(w['text'], w['zh']) for w in got['words']], [('lengthy', '确认' * 19 + '确…'), ('make up for', '弥补'), ('confirm', 'v. 确认, 证实')])
        self.assertTrue(all(isinstance(w['id'], int) for w in got['words']))
        self.assertEqual(json.loads(self.call('/api/next/cards/index?v=' + got['v'])[1]), {'v': got['v'], 'same': True})  # unchanged: no list
        self.assertEqual(self.call('/api/next/cards', {'text': 'ponder'}, csrf)[0], 200)
        again = json.loads(self.call('/api/next/cards/index?v=' + got['v'])[1])
        self.assertNotEqual(again['v'], got['v']); self.assertEqual(again['words'][0]['text'], 'ponder')

    def test_home_carries_the_session_so_the_page_starts_with_one_request(self):
        guest = json.loads(self.call('/api/next/home?level=A2')[1])
        self.assertEqual(guest['session']['user'], None); self.assertEqual(guest['level'], 'A2')
        self.assertEqual(self.call('/api/login', {'username': 'learner', 'password': 'correct horse battery'})[0], 200)
        # The page asks before it knows who is signed in, so it sends the guest's level: signed in, that is ignored.
        member = json.loads(self.call('/api/next/home?level=A2&themes=science')[1])
        session = json.loads(self.call('/api/session')[1])
        self.assertEqual(member['session'], session); self.assertEqual(member['session']['user']['username'], 'learner')
        self.assertEqual(member['level'], json.loads(self.call('/api/next/home')[1])['level'])
        self.assertEqual(self.call('/api/next/profile', {'level': 'C1', 'themes': ['work']}, session['user']['csrf'])[0], 200)
        member = json.loads(self.call('/api/next/home?level=A2&themes=science')[1])
        self.assertEqual((member['level'], member['profile']['themes']), ('C1', ['work']))

    def test_versioned_script_and_styles_are_cached_for_a_year_everything_else_is_checked(self):
        def cache(path):
            with urllib.request.urlopen(f'http://127.0.0.1:{self.srv.server_address[1]}{path}', timeout=10) as r:
                return r.headers['Cache-Control']
        v = app.asset_version()
        self.assertIn(f'/next.js?v={v}'.encode(), self.call('/')[1])
        for name in ('next.js', 'next.css'):
            self.assertEqual(cache(f'/{name}?v={v}'), 'public, max-age=31536000, immutable', name)
            self.assertEqual(cache(f'/{name}?v=0000000000'), 'no-cache', name)  # an old page's version: today's file, checked again
            self.assertEqual(cache(f'/{name}'), 'no-cache', name)
        # the page itself opens from the browser's copy at once and is fetched again in the background (iPhone WeChat
        # has no service worker); the service worker and the manifest are checked every time
        self.assertEqual(cache('/'), app.PAGE_CACHE)
        self.assertIn('stale-while-revalidate', app.PAGE_CACHE)
        for path in ('/sw.js', '/manifest.webmanifest'):
            self.assertEqual(cache(path), 'no-cache', path)

    def test_app_files_calendar_and_audio_aliases(self):
        for path in ('/sw.js', '/manifest.webmanifest', '/icon-192.png', '/icon-512.png', '/apple-touch-icon.png'):
            self.assertEqual(self.call(path)[0], 200, path)
        self.assertIn(b'"start_url": "/"', self.call('/manifest.webmanifest')[1])
        s, body = self.call('/api/next/vocab/reminder.ics?hour=7')
        self.assertEqual(s, 200); self.assertIn(b'RRULE:FREQ=DAILY', body)
        self.assertEqual(self.call('/api/next/vocab/reminder.ics?hour=x')[0], 200)  # falls back to 20:00
        self.assertEqual(self.call('/audio/words/us/../index.json')[0], 404)
        self.assertEqual(self.call('/audio/words/zz/w000.mp4')[0], 404)
        self.assertEqual(self.call('/api/next/shadow', {'pack': 'x'})[0], 401)


class NextGraphTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'g.db'); self.p.start()
        self.env = patch.dict(os.environ, {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
                                           'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0'}); self.env.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other'): self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()

    def tearDown(self):
        self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def pack_with(self, node):
        for r in self.c.execute('SELECT id, content FROM lab_packs WHERE owner IS NULL'):
            p = json.loads(r['content'])
            if node in p.get('grammar', []) and p.get('knowledge'):
                return p
        self.skipTest('no material for ' + node)

    def test_new_grammar_points_have_a_page_four_questions_and_real_sentences(self):
        import grammar_more as gm, content_subskills as cs
        self.assertEqual(len(gm.NODES_MORE), 26)
        self.assertEqual([a for a in cs.audit(self.c) if a['issues']], [])  # every page, guided item and question bank checks out
        with_sentences = 0
        for n in gm.NODES_MORE:
            page, code = nx.node(self.c, None, n['id'], 'B1')
            self.assertEqual(code, 200)
            self.assertEqual(page['page']['status'], 'ready', n['id']); self.assertEqual(len(page['practice']), 4, n['id'])
            self.assertTrue(all('answer' not in q for q in page['practice']))  # answers stay on the server
            with_sentences += bool(page['examples'])
        self.assertGreaterEqual(with_sentences, 22)  # found in the materials' own text

    def test_finder_tags_clear_forms_and_leaves_lookalikes_alone(self):
        import grammar_more as gm
        cases = {
            'The letter was written by a student.': 'voice-basic', 'The road is being repaired this week.': 'voice-tenses',
            'By the time we arrived, the film had already started.': 'tense-past-perfect', 'My sister, who lives in Hangzhou, is a nurse.': 'clause-nondefining',
            'Never have I seen such a beautiful sunset.': 'emph-inversion', 'It was in 2019 that we first met.': 'emph-cleft',
            'It was so cold that the lake froze.': 'link-purpose', 'She must have missed the train.': 'modal-past',
            'Having finished the report, he went for lunch.': 'nonfinite-clause', 'I wish I knew the answer to that.': 'subjunctive-wish',
            'She is interested in starting a business.': 'prep-pattern', 'We had our kitchen painted last spring.': 'voice-causative'}
        for sentence, point in cases.items():
            self.assertIn(point, gm.find(sentence), sentence)
        not_cases = {'She is interested in art and music.': 'voice-basic', 'We used to live near the sea.': 'prep-pattern',
                     'During the long winter, we read a lot.': 'nonfinite-clause', 'It is important that you rest.': 'emph-cleft',
                     'She had a long day at work.': 'tense-past-perfect', 'This is rather than a guess.': 'compare-basic'}
        for sentence, point in not_cases.items():
            self.assertNotIn(point, gm.find(sentence), sentence)

    def test_practice_on_a_point_page_is_evidence_and_wrong_answers_go_to_the_mistake_book(self):
        qs = nx.practice(self.c, 'voice-basic')
        right = {r['id']: r['answer'] for r in self.c.execute("SELECT id, answer FROM questions WHERE node='voice-basic'")}
        guest, code = nx.node_answer(self.c, None, {'question': qs[0]['id'], 'choice': right[qs[0]['id']]})
        self.assertEqual(code, 200); self.assertTrue(guest['correct']); self.assertNotIn('status', guest)  # a guest is told, nothing stored
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM learning_events WHERE node=?', ('voice-basic',)).fetchone()[0], 0)
        wrong = (right[qs[0]['id']] + 1) % len(qs[0]['options'])
        r, _ = nx.node_answer(self.c, 1, {'question': qs[0]['id'], 'choice': wrong})
        self.assertFalse(r['correct']); self.assertEqual(r['status'], 'watch')
        card = self.c.execute("SELECT kind, node, source FROM next_cards WHERE user_id=1 AND norm=?", (f"gq:{qs[0]['id']}",)).fetchone()
        self.assertEqual((card['kind'], card['node'], card['source']), ('question', 'voice-basic', 'mistake'))
        r, _ = nx.node_answer(self.c, 1, {'question': qs[1]['id'], 'choice': right[qs[1]['id']]})
        self.assertTrue(r['correct']); self.assertEqual(r['status'], 'tried')  # right after a wrong one: 做对过 (已验证: test_grammar_proof)
        self.assertEqual(r['proof'], {'right': 1, 'need': 2, 'later_day': False})
        self.assertEqual(nx.node_answer(self.c, 1, {'question': 999999, 'choice': 0})[1], 404)
        self.assertEqual(nx.node_answer(self.c, 1, {'question': qs[1]['id'], 'choice': 9})[1], 400)

    def test_a_point_got_wrong_becomes_a_short_step_in_todays_plan_and_stays_ticked(self):
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'work', 'themes': ['work'], 'minutes': 15})
        self.assertNotIn('grammar', [s['key'] for s in nx.home(self.c, 1)['path']['steps']])
        qs = nx.practice(self.c, 'modal-obligation')
        answers = {r['id']: r['answer'] for r in self.c.execute("SELECT id, answer FROM questions WHERE node='modal-obligation'")}
        nx.node_answer(self.c, 1, {'question': qs[0]['id'], 'choice': (answers[qs[0]['id']] + 1) % 4})
        step = next(s for s in nx.home(self.c, 1)['path']['steps'] if s['key'] == 'grammar')
        self.assertEqual((step['href'], step['done']), ('#/mix', False)); self.assertIn('必须、禁止', step['title'])
        for q in qs[1:4]:  # a round's worth answered today: the step is done, whatever the score
            nx.node_answer(self.c, 1, {'question': q['id'], 'choice': answers[q['id']]})
        step = next(s for s in nx.home(self.c, 1)['path']['steps'] if s['key'] == 'grammar')
        self.assertEqual((step['href'], step['done']), ('#/mix', True))

    def test_read_step_shows_points_found_in_the_text(self):
        p = next(p for _, p in nx._public_packs(self.c) if 'voice-basic' in nx._found(p))
        m, code = nx.material(self.c, None, p['id'])
        self.assertEqual(code, 200)
        found = [k for k in m['notes'] if k['node'] in __import__('grammar_more').BY_ID]
        self.assertTrue(1 <= len(found) <= 2)
        self.assertTrue(all(k['quote'] in p['body'] for k in found))

    def test_graph_has_44_points_in_13_topics_and_reading_lights_nodes(self):
        g = nx.graph(self.c, 1)
        self.assertEqual(len(g['topics']), 13); self.assertEqual(sum(len(t['nodes']) for t in g['topics']), 44)
        self.assertEqual(g['summary']['untouched'], 44)
        self.assertTrue(all(n['level'] in ('A2', 'B1', 'B2', 'C1') for t in g['topics'] for n in t['nodes']))
        p = self.pack_with('tense-past')
        nx.mark(self.c, 1, p['id'], 'read')
        st = nx.graph_states(self.c, 1)
        self.assertEqual(st['tense-past']['status'], 'met')
        nx.mark(self.c, 1, p['id'], 'output')
        self.assertEqual(nx.graph_states(self.c, 1)['tense-past']['status'], 'used')
        self.assertEqual(nx.graph_states(self.c, 2)['tense-past']['status'], 'untouched')

    def test_node_detail_lists_examples_materials_and_neighbours(self):
        out, s = nx.node(self.c, None, 'subjunctive-past', 'B2')
        self.assertEqual(s, 200); self.assertTrue(out['examples']); self.assertTrue(out['materials'])
        self.assertTrue(all(e['quote'] for e in out['examples']))
        self.assertEqual(nx.node(self.c, None, 'nope')[1], 404)

    def test_rewrite_flags_map_to_graph_and_steer_recommendations(self):
        p = self.pack_with('subjunctive-past')
        nx.save_profile(self.c, 1, {'level': 'B2'})
        reply = dict(REWRITE); reply['changes'] = [dict(REWRITE['changes'][0], node='subjunctive-past')]; reply['used_well'] = ['clause-relative', 'bogus']
        with patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            out, s = nx.rewrite(self.c, 1, {'pack': p['id'], 'text': 'If I left earlier I would catch the bus.', 'request_id': 'next-rw-g001'})
            self.assertEqual(s, 200)
            self.assertEqual(out['result']['changes'][0]['node'], 'subjunctive-past')
            self.assertEqual([n['id'] for n in out['result']['used_well']], ['clause-relative'])
            nx.rewrite(self.c, 1, {'pack': p['id'], 'text': 'If I left earlier I would catch the bus.', 'request_id': 'next-rw-g001'})
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_node_notes WHERE user_id=1 AND kind='flag'").fetchone()[0], 1)
        self.assertEqual(nx.graph_states(self.c, 1)['subjunctive-past']['status'], 'watch')
        h = nx.home(self.c, 1)
        self.assertIn('subjunctive-past', [w['id'] for w in h['graph']['watch']])
        self.assertTrue(any('虚拟' in r or '过去事实' in r for x in h['today'] for r in x.get('reasons', [])) or
                        any('subjunctive-past' in x['grammar'] for x in h['today']))

    def test_saved_expression_reappearing_is_a_recommendation_reason(self):
        nx.save_profile(self.c, 1, {'level': 'B1'})
        first = nx.home(self.c, 1)['today'][2]
        body = json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (first['id'],)).fetchone()[0])['body']
        word = max(nx.WORD.findall(body), key=len)
        nx.save_card(self.c, 1, {'text': word})
        top = nx.home(self.c, 1)['today']
        self.assertTrue(any(word in r for x in top for r in x['reasons']))

    def test_explain_is_grounded_cached_and_limited_to_material_sentences(self):
        p = self.pack_with('clause-relative')
        sentence = nx.sentences(p['body'])[0]
        good = {'translation': '中文', 'structure': '主干', 'points': [{'text': sentence.split()[0], 'note': '讲解', 'node': 'clause-relative'}, {'text': 'x', 'note': 'y', 'node': 'bad-node'}],
                'pattern': {'frame': 'A so much as B', 'example': 'Not luck so much as practice.'}}
        with patch('chat_service.request_model', return_value=(json.dumps(good), 'stop')) as model:
            out, s = nx.explain(self.c, 1, {'pack': p['id'], 'sentence': sentence, 'request_id': 'next-ex-0001'})
            self.assertEqual(s, 200); self.assertFalse(out['cached'])
            self.assertEqual(out['result']['points'][0]['node_title'], nx.nodes_meta(self.c)['clause-relative']['title'])
            self.assertIsNone(out['result']['points'][1]['node'])
            again, _ = nx.explain(self.c, 2, {'pack': p['id'], 'sentence': sentence, 'request_id': 'next-ex-0002'})
            self.assertTrue(again['cached']); self.assertEqual(model.call_count, 1)
        self.assertEqual(nx.explain(self.c, 1, {'pack': p['id'], 'sentence': 'Not in the text at all.', 'request_id': 'next-ex-0003'})[1], 400)


class NextAudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'); self.p.start()
        self.audio = Path(self.tmp.name) / 'audio'
        self.a = patch.object(nx, 'AUDIO_DIR', self.audio); self.a.start()
        nx._AUDIO.update(mtime=None, index={})
        app.init()
        with app.db() as c:
            c.execute('INSERT INTO users(username,password,storage_ok,terms_version) VALUES(?,?,1,?)', ('learner', app.password('correct horse battery'), __import__('privacy_service').CONSENT_VERSION))  # agreed to 数据存放在香港
        self.pid = 'v5-science-b2-noise-cancelling'
        (self.audio / 'uk-m').mkdir(parents=True)
        (self.audio / 'uk-m' / (self.pid + '.m4a')).write_bytes(bytes(range(256)) * 4)
        (self.audio / 'uk-m' / (self.pid + '.json')).write_text('{"v":1,"sentences":[]}')
        (self.audio / 'index.json').write_text(json.dumps({self.pid: ['uk-m', 'bogus']}))
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler); threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close(); self.a.stop(); self.p.stop(); self.tmp.cleanup()

    def get(self, path, headers=None):
        req = urllib.request.Request(f'http://127.0.0.1:{self.srv.server_address[1]}{path}', headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=10) as r: return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e: return e.code, e.read(), dict(e.headers)

    def test_material_lists_available_voices_and_meta_lists_all(self):
        with app.db() as c:
            m, _ = nx.material(c, None, self.pid, 'B2')
            self.assertEqual(m['audio']['voices'], ['uk-m']); self.assertGreater(m['audio']['version'], 0)
            other = nx.home(c, None, 'A2')['today'][0]['id']
            self.assertEqual(nx.material(c, None, other, 'A2')[0]['audio']['voices'], [])
        self.assertEqual([v['id'] for v in nx.meta()['voices']], ['us-f', 'us-m', 'uk-f', 'uk-m'])

    def test_audio_is_served_with_ranges_and_paths_are_validated(self):
        s, body, h = self.get(f'/audio/uk-m/{self.pid}.m4a')
        self.assertEqual((s, len(body), h['Accept-Ranges'], h['Content-Type']), (200, 1024, 'bytes', 'audio/mp4'))
        s, body, h = self.get(f'/audio/uk-m/{self.pid}.m4a', {'Range': 'bytes=100-199'})
        self.assertEqual((s, len(body), h['Content-Range']), (206, 100, 'bytes 100-199/1024')); self.assertEqual(body[0], 100)
        s, body, h = self.get(f'/audio/uk-m/{self.pid}.m4a', {'Range': 'bytes=-24'})
        self.assertEqual((s, len(body)), (206, 24))
        self.assertEqual(self.get(f'/audio/uk-m/{self.pid}.m4a', {'Range': 'bytes=5000-'})[0], 416)
        self.assertEqual(self.get(f'/audio/uk-m/{self.pid}.json')[0], 200)
        for bad in (f'/audio/us-f/{self.pid}.m4a', '/audio/uk-m/../app.py', '/audio/uk-m/x.py', '/audio/evil/a.m4a', f'/audio/uk-m/{self.pid}.wav'):
            self.assertEqual(self.get(bad)[0], 404, bad)

    def test_voice_preference_is_saved_with_profile(self):
        with app.db() as c:
            self.assertEqual(nx.set_voice(c, 1, {'voice': 'xx'})[1], 400)
            nx.save_profile(c, 1, {'level': 'B1'})
            self.assertEqual(nx.profile(c, 1)['voice'], 'us-f')
            self.assertEqual(nx.set_voice(c, 1, {'voice': 'uk-f'})[1], 200)
            self.assertEqual(nx.profile(c, 1)['voice'], 'uk-f')
            nx.save_profile(c, 1, {'level': 'B2'})
            self.assertEqual(nx.profile(c, 1)['voice'], 'uk-f')

    def test_the_look_of_today_is_kept_with_the_account(self):
        with app.db() as c:
            self.assertEqual(nx.set_today_view(c, 1, {'view': 'cards'})[1], 400)  # no profile yet: nothing to keep it on
            nx.save_profile(c, 1, {'level': 'B1'})
            self.assertEqual(nx.profile(c, 1)['today_view'], 'list')  # 列表 by default (the user, 2026-11-26)
            self.assertEqual(nx.set_today_view(c, 1, {'view': 'grid'})[1], 400)
            st = nx.post(c, 1, '/api/next/today-view', {'view': 'cards'})
            self.assertEqual((st[1], st[0]['today_view']), (200, 'cards'))
            nx.save_profile(c, 1, {'level': 'B2'})  # other settings saved later keep it
            self.assertEqual(nx.profile(c, 1)['today_view'], 'cards')
            # 调整顺序: 今天的计划 first by default; the learner's order kept, every block once
            self.assertEqual(nx.profile(c, 1)['today_order'], ['plan', 'week', 'line', 'mine', 'news', 'extra'])
            order = ['week', 'line', 'plan', 'mine', 'extra', 'news']
            self.assertEqual(nx.set_today_view(c, 1, {'order': order})[0]['today_order'], order)
            self.assertEqual(nx.profile(c, 1)['today_view'], 'cards')  # the look stays
            for bad in (['plan', 'plan', 'line', 'mine', 'news', 'extra'], ['plan', 'week'], 'plan', ['plan', 'week', 'line', 'mine', 'news', 'radar']):
                self.assertEqual(nx.set_today_view(c, 1, {'order': bad})[1], 400, bad)
            self.assertEqual(nx.profile(c, 1)['today_order'], order)
            # a block added later (here 我的材料, saved before it was there): it goes in where the default has it
            self.assertEqual(nx._today_order('["week", "plan", "line", "news", "extra"]'), ['week', 'plan', 'line', 'mine', 'news', 'extra'])
            self.assertEqual(nx._today_order('not json'), list(nx.TODAY_KEYS))

    def test_more_than_one_goal_the_first_the_main_one(self):
        """学英语为了什么 (2026-11-26): up to three goals; goal is the first, as every reader of the profile expects."""
        with app.db() as c:
            nx.save_profile(c, 1, {'goal': 'work', 'target': 'B2'})
            c.execute('UPDATE next_profiles SET goals=NULL WHERE user_id=1')  # an account from before: one goal
            self.assertEqual(nx.profile(c, 1)['goals'], ['work'])
            nx.save_profile(c, 1, {'goals': ['exam', 'daily', 'exam', 'nope', 'work', 'media'], 'target': 'B2'})
            p = nx.profile(c, 1)
            self.assertEqual((p['goal'], p['goals']), ('exam', ['exam', 'daily', 'work']))  # known ones, once each, three at most
            nx.save_profile(c, 1, {'goal': 'daily', 'target': 'B2'})  # an older page sends goal alone: the others stay behind it
            p = nx.profile(c, 1)
            self.assertEqual((p['goal'], p['goals']), ('daily', ['daily', 'exam', 'work']))
            nx.save_profile(c, 1, {'level': 'B1'})  # nothing about goals: kept
            self.assertEqual(nx.profile(c, 1)['goals'], ['daily', 'exam', 'work'])

    def test_stats_say_how_many_skills_are_due_to_be_measured(self):
        """底栏「能力」 (2026-11-26): its dot counts the skills measured before and due again (B9: not the ones never
        measured, which the radar says 去测 by; nothing before the radar's goals are set)."""
        ar, now = __import__('ability_radar'), time.time()
        with app.db() as c:
            nx.save_profile(c, 1, {'level': 'B1'})
            self.assertEqual(nx.stats(c, 1)['radar_due'], 0)
            ar.set_goals(c, 1, {'goals': {k: 'B2' for k, _ in ar.DIMS}})
            self.assertEqual(nx.stats(c, 1)['radar_due'], 0)  # nothing measured yet: no dot
            ar.record(c, 1, 'reading', 50, now=now - 30 * 86400); ar.record(c, 1, 'listening', 60, now=now - 3 * 86400); c.commit()
            self.assertEqual(nx.stats(c, 1)['radar_due'], 1)  # reading a month ago: due again; listening this week: not

    def test_accent_is_kept_with_the_account(self):
        with app.db() as c:
            nx.save_profile(c, 1, {'level': 'B1'})
            self.assertEqual(nx.profile(c, 1)['accent'], 'green')  # 配色 A by default
            self.assertEqual(nx.set_accent(c, 1, {'accent': 'purple'})[1], 400)
            self.assertEqual(nx.set_accent(c, 1, {'accent': 'indigo'}), ({'accent': 'indigo'}, 200))
            self.assertEqual(nx.profile(c, 1)['accent'], 'indigo')
            nx.save_profile(c, 1, {'level': 'B2'})  # other settings saved later keep it
            self.assertEqual(nx.profile(c, 1)['accent'], 'indigo')
            self.assertEqual(nx.post(c, 1, '/api/next/accent', {'accent': 'green'}), ({'accent': 'green'}, 200))  # the route

    def test_prefs_are_kept_with_the_account(self):
        """使用习惯 (2026-11-26): 「认识」 side, the card views, tapping the card, text size and line height, with the account."""
        with app.db() as c:
            self.assertEqual(nx.set_prefs(c, 1, {'know': 'left'}), ({'prefs': {}}, 200))  # no profile yet: nothing kept
            nx.save_profile(c, 1, {'level': 'B1'})
            self.assertEqual(nx.profile(c, 1)['prefs'], {})  # nothing chosen: the pages' defaults
            self.assertEqual(nx.set_prefs(c, 1, {'know': 'middle'})[1], 400)
            self.assertEqual(nx.set_prefs(c, 1, {'colour': 'red'})[1], 400)
            self.assertEqual(nx.set_prefs(c, 1, {})[1], 400)
            self.assertEqual(nx.set_prefs(c, 1, {'know': 'left', 'size': 'xl'}), ({'prefs': {'know': 'left', 'size': 'xl'}}, 200))
            self.assertEqual(nx.set_prefs(c, 1, {'size': 'l'})[0]['prefs'], {'know': 'left', 'size': 'l'})  # one changed, the rest kept
            nx.save_profile(c, 1, {'level': 'B2'})  # other settings saved later keep them
            self.assertEqual(nx.profile(c, 1)['prefs'], {'know': 'left', 'size': 'l'})
            c.execute("UPDATE next_profiles SET prefs='{\"know\": \"up\", \"lh\": \"w\"}' WHERE user_id=1")
            self.assertEqual(nx.profile(c, 1)['prefs'], {'lh': 'w'})  # an unknown value is not passed on
            self.assertEqual(nx.post(c, 1, '/api/next/prefs', {'card_new': 'simple'})[0]['prefs'], {'lh': 'w', 'card_new': 'simple'})  # the route

    def test_the_first_phase_is_on_on_the_beta_only(self):
        """路径 × 场景 第一期: on where FLOW_CHANNEL=beta, off elsewhere; a cookie turns it on only where the UI tests'
        server set PHASE1_TEST_COOKIE; each request sets its own."""
        from unittest.mock import patch
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('1'); self.assertFalse(nx.phase1())  # no test cookie configured: the cookie means nothing
            with patch.object(nx, 'PHASE1_TEST_COOKIE', 'flow_phase1'):
                nx.phase1_use('1'); self.assertTrue(nx.phase1())
                nx.phase1_use(''); self.assertFalse(nx.phase1())
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
            nx.phase1_use(''); self.assertTrue(nx.phase1())
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use(''); self.assertFalse(nx.phase1())

    def test_who_the_learner_is_on_the_beta_only(self):
        """你现在是…… (第一期 1a): kept with the account on the 内测版 only, optional (null = 不想说), the 年级段 with the day
        it was chosen, so it moves up in September (no year of entry, D2); a year past 大四 it is not known any more;
        中学生 with an adult age band asks to check it; off: a 404, no fields."""
        from unittest.mock import patch
        sep = datetime.datetime(2026, 9, 2, 10, tzinfo=nx.TZ).timestamp()
        with app.db() as c:
            nx.save_profile(c, 1, {'level': 'B1'})
            with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
                nx.phase1_use('')
                self.assertEqual(nx.post(c, 1, '/api/next/identity', {'identity': 'tem', 'grade': 2})[1], 404)
                self.assertNotIn('identity', nx.profile(c, 1))
                nx.save_profile(c, 1, {'level': 'B1', 'identity': 'school'})  # off: the field is not kept either
                self.assertIsNone(c.execute('SELECT identity FROM next_profiles WHERE user_id=1').fetchone()[0])
            with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
                nx.phase1_use('')
                self.assertEqual(nx.profile(c, 1)['identity'], None)
                self.assertEqual(nx.set_identity(c, 1, {'identity': 'tem', 'grade': 2}, now=sep), ({'identity': 'tem', 'grade': 2, 'check_age': False}, 200))
                self.assertEqual(tuple(c.execute('SELECT grade, grade_set FROM next_profiles WHERE user_id=1').fetchone()), (2, '2026-09-02'))
                row = c.execute('SELECT * FROM next_profiles WHERE user_id=1').fetchone()
                at = lambda y, m: datetime.datetime(y, m, 2, 10, tzinfo=nx.TZ).timestamp()
                self.assertEqual(nx._identity(row, at(2027, 8))['grade'], 2)  # the same school year
                self.assertEqual(nx._identity(row, at(2027, 9))['grade'], 3)  # September: up one
                self.assertEqual(nx._identity(row, at(2029, 9)), {'identity': None, 'grade': None})  # past 大四: not known
                self.assertEqual(nx.set_identity(c, 1, {'identity': 'work', 'grade': 2})[0]['grade'], None)  # no grade at work
                self.assertEqual(nx.set_identity(c, 1, {'identity': None})[0]['identity'], None)  # 不想说: nothing kept
                self.assertEqual(tuple(c.execute('SELECT identity, grade, grade_set FROM next_profiles WHERE user_id=1').fetchone()), (None, None, None))
                self.assertEqual(nx.set_identity(c, 1, {'identity': 'pilot'})[1], 400)
                self.assertEqual(nx.set_identity(c, 2, {'identity': 'work'})[1], 400)  # no profile yet
                cols = [r[1] for r in c.execute('PRAGMA table_info(users)')]
                if 'age_band' in cols:
                    c.execute("UPDATE users SET age_band='18+' WHERE id=1"); c.commit()
                    self.assertTrue(nx.set_identity(c, 1, {'identity': 'school'})[0]['check_age'])
                # with the other settings (选方向和目标, a guest's choices at sign-in)
                nx.save_profile(c, 1, {'target': 'B2', 'goals': ['exam'], 'identity': 'college', 'grade': 3})
                self.assertEqual({k: nx.profile(c, 1)[k] for k in ('identity', 'grade')}, {'identity': 'college', 'grade': 3})
            nx.phase1_use('')

    def test_two_prefs_a_moment_apart_are_both_kept(self):
        """Two choices a moment apart (复习卡 详细, then 字号 大) are two requests; on a busy server both read the kept
        prefs before either wrote, and the second write dropped the first (the nightly check, 2026-11-27). Here both
        requests read, then wait for each other before writing: the account must end up with both."""
        from unittest.mock import patch
        with app.db() as c:
            nx.save_profile(c, 1, {'level': 'B1'})
        real, gate = nx._prefs, threading.Barrier(2, timeout=1)

        def read_then_wait(raw):
            out = real(raw)
            try:
                gate.wait()
            except threading.BrokenBarrierError:
                pass
            return out
        results = {}

        def choose(key, value):
            with app.db() as c2:
                results[key] = nx.set_prefs(c2, 1, {key: value})
        with patch.object(nx, '_prefs', read_then_wait):
            ts = [threading.Thread(target=choose, args=kv) for kv in (('card_review', 'detailed'), ('size', 'l'))]
            [t.start() for t in ts]; [t.join(10) for t in ts]
        self.assertEqual({k: v[1] for k, v in results.items()}, {'card_review': 200, 'size': 200})
        with app.db() as c:
            self.assertEqual(nx.profile(c, 1)['prefs'], {'card_review': 'detailed', 'size': 'l'})


if __name__ == '__main__':
    unittest.main()


class AssetVersionTests(unittest.TestCase):
    def test_shell_and_service_worker_carry_the_same_content_version(self):
        import re as _re
        html, sw = app.shell_file('next.html').decode(), app.shell_file('sw.js').decode()
        v = _re.search(r'/next\.js\?v=([0-9a-f]{10})', html).group(1)
        self.assertIn(f'/next.css?v={v}', html); self.assertIn(f"flow-shell-{v}", sw); self.assertIn(f'/next.js?v={v}', sw)
        self.assertNotIn('__ASSET__', html + sw)
        self.assertEqual(app.shell_file('survey.js'), (Path(app.ROOT) / 'public' / 'survey.js').read_bytes())  # other files untouched
        import slim  # next.js and next.css go out slimmed (tests/test_slim.py)
        self.assertEqual(app.shell_file('next.js'), slim.js((Path(app.ROOT) / 'public' / 'next.js').read_text(encoding='utf-8')).encode())


    def test_the_service_worker_asks_the_server_for_the_page_past_the_browsers_copy(self):
        """The browser may keep the page to open at once (app.PAGE_CACHE); the service worker must not install or keep
        that old copy, or a phone with it would get a new release one opening later than before."""
        import re as _re
        sw = app.shell_file('sw.js').decode()
        self.assertRegex(sw, r"u === '/' \? new Request\(u, \{ cache: 'no-cache' \}\)")  # installing a release
        nav = sw[sw.index("req.mode === 'navigate'"):]
        self.assertRegex(nav[:nav.index('respondWith')], r"fetch\(req\.url, \{ cache: 'no-cache'")  # the copy for next time
        self.assertFalse(_re.search(r"addAll\(SHELL_FILES\)", sw))

class FrontSourceTests(unittest.TestCase):
    def test_front_bands_match_the_server(self):
        """The level pickers and 「从头开始」 (09-start.js: 零基础 sends A1; below never guesses under A2), 我的 and the library list
        the same bands as next_service.BANDS, A1 first."""
        import re as _re
        src = Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next'
        start = (src / '09-start.js').read_text(encoding='utf-8')
        self.assertEqual(_re.findall(r"'(\w\d)'", _re.search(r'const BANDS = \[(.*?)\]', start).group(1)), list(nx.BANDS))
        self.assertIn("const below = t => BANDS[Math.max(1, BANDS.indexOf(t) - 1)];", start)  # a guess never below A2
        self.assertIn("const ZERO_LEVEL = 'A1';", start); self.assertEqual(nx.ZERO, 'A1')
        self.assertIn("zero ? ZERO_LEVEL : below(st.target)", start)  # 我是零基础 starts at A1
        intro = (src / '08-intro.js').read_text(encoding='utf-8')
        self.assertIn("(st.zero ? ZERO_LEVEL : below(st.target))", intro)
        lib = (src / '80-library.js').read_text(encoding='utf-8')
        self.assertTrue(all(f"'{b}'" in lib for b in nx.BANDS))

    def test_next_js_and_css_are_built_from_their_parts(self):
        """flow/public/src/next/* are the source; next.js and next.css must be their exact join (tools/build_front.py)."""
        import subprocess
        tool = Path(__file__).resolve().parents[2] / 'tools' / 'build_front.py'
        r = subprocess.run([sys.executable, str(tool), '--check'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr or r.stdout)


class DictionaryBuildTests(unittest.TestCase):
    def test_prebuilt_dictionary_matches_its_sources(self):
        """corpus_data/dictionary-flow.json must be what tools/build_dictionary.py makes from the sources."""
        import subprocess
        tool = Path(__file__).resolve().parents[2] / 'tools' / 'build_dictionary.py'
        r = subprocess.run([sys.executable, str(tool), '--check'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr or r.stdout)

    def test_restart_does_not_reparse_the_reference_list(self):
        import reference_service as ref
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        with patch.object(app, 'DB', Path(tmp.name) / 'r.db'):
            app.init()
            with patch.object(ref, 'dataset', side_effect=AssertionError('parsed again')):
                app.init()  # same file already imported: no parse


class ServerErrorTests(NextAudioTests):
    """An unexpected exception is recorded (path only), counted in /api/deploy-status and listed for the operator."""

    def test_crash_is_recorded_without_the_query_and_shown(self):
        import ops_errors, flow_admin
        with patch.object(nx, 'get', side_effect=RuntimeError('boom in get')):
            st, body, _ = self.get('/api/next/home?level=B1&secret=abc')
        self.assertEqual(st, 500); self.assertNotIn(b'boom', body)  # the learner sees the friendly message only
        with app.db() as c:
            row = c.execute('SELECT method, path, kind, message, trace FROM server_errors').fetchone()
            self.assertEqual((row['method'], row['path'], row['kind'], row['message']), ('GET', '/api/next/home', 'RuntimeError', 'boom in get'))
            self.assertIn('Traceback', row['trace'])
            with patch.object(nx, 'get', side_effect=RuntimeError('boom in get')):
                self.get('/api/next/home?level=A2')
            rec = ops_errors.recent(c)
            self.assertEqual((rec['total'], len(rec['groups']), rec['groups'][0]['count']), (2, 1, 2))  # same place: one group
        st, body, _ = self.get('/api/deploy-status')
        live = json.loads(body)['live']
        self.assertEqual(live['errors_24h'], 2); self.assertIn('uptime_min', live)


class SentenceSplitTests(unittest.TestCase):
    """A full stop after Mr., Dr., e.g. … is not a sentence's end, in next_service.sentences and in the page's splitSentences."""
    CASES = {'Hi Mr. Chen, I hope you are well. See you soon.': ['Hi Mr. Chen, I hope you are well.', 'See you soon.'],
             'Dr. Smith met Mrs. Jones at 9 a.m. on Monday. They talked.': ['Dr. Smith met Mrs. Jones at 9 a.m. on Monday.', 'They talked.'],
             'We start at 9 a.m. Please be on time.': ['We start at 9 a.m.', 'Please be on time.'],
             'Use a tool, e.g. a hammer, etc. and some nails. Done!': ['Use a tool, e.g. a hammer, etc. and some nails.', 'Done!'],
             'He said "Stop." Then he left.': ['He said "Stop."', 'Then he left.']}

    def test_python(self):
        for text, want in self.CASES.items():
            self.assertEqual(nx.sentences(text), want)

    def test_page(self):
        import re as _re, shutil, subprocess
        if not shutil.which('node'):
            self.skipTest('no node')
        src = (Path(app.ROOT) / 'public' / 'src' / 'next' / '30-lookup.js').read_text(encoding='utf-8')
        fn = _re.search(r'  const SENT_NO_END.*?\n  function splitSentences.*?\n  }\n', src, _re.S).group(0)
        js = fn + f'console.log(JSON.stringify(Object.keys({json.dumps(self.CASES)}).map(splitSentences)));'
        out = subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), list(self.CASES.values()))


class GoalFrontTests(unittest.TestCase):
    """PRODUCT-CHANGES 1: 全部材料's 话题 starts at the main 学习目的's theme until the learner picks one (05-data.js
    libDefault, 80-library.js), and a guest's goal goes with the home request (00-head.js guestQuery, 02-shell.js)."""

    def run_js(self, body):
        import re as _re, shutil, subprocess
        if not shutil.which('node'):
            self.skipTest('no node')
        src = Path(app.ROOT) / 'public' / 'src' / 'next'
        data, head = (src / '05-data.js').read_text(encoding='utf-8'), (src / '00-head.js').read_text(encoding='utf-8')
        fns = (_re.search(r'  const GOAL_THEME = .*?;\n', data).group(0) + _re.search(r'  function libDefault\(.*?\n  }\n', data, _re.S).group(0)
               + _re.search(r'  function libraryPath\(.*?\n  }\n', data, _re.S).group(0) + _re.search(r'  function guestQuery\(.*?\n  }\n', head, _re.S).group(0))
        js = ('let S = {}, stored = {}; const load = k => k in stored ? JSON.parse(stored[k]) : null; const sessionStorage = {getItem: () => null};'
              'const hasProfile = () => true, level = () => "B1";' + fns + body)
        return json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)

    def test_library_topic_follows_the_goal_until_picked(self):
        out = self.run_js('const r = []; for (const g of ["work", "exam", "daily", "media", ""]) { S = {guest: {level: "B1", goal: g}}; r.push(libDefault().theme); }'
                          'S = {user: {id: 1}, home: {profile: {goal: "work"}}}; r.push(libraryPath());'
                          'stored["flow-next-lib-theme"] = JSON.stringify(""); r.push(libDefault().theme);'  # picked 全部话题: kept
                          'stored["flow-next-lib-theme"] = JSON.stringify("travel"); r.push(libDefault().theme);'
                          'console.log(JSON.stringify(r));')
        self.assertEqual(out, ['work', 'campus', 'life', '', '', '/api/next/library?level=B1&theme=work&page=1&featured=1', '', 'travel'])
        for k in ('work', 'campus', 'life'):
            self.assertIn(k, nx.THEMES)
        lib = (Path(app.ROOT) / 'public' / 'src' / 'next' / '80-library.js').read_text(encoding='utf-8')
        self.assertIn('f = f || saved || libDefault();', lib)  # the page and the preload ask the same address
        self.assertIn("save('flow-next-lib-theme', e.target.value)", lib)  # the learner's pick is kept

    def test_guest_goal_goes_with_the_home_request(self):
        out = self.run_js('S = {guest: {level: "A2", goal: "work"}}; const a = [guestQuery(true, true), guestQuery(true), guestQuery(false)];'
                          'S = {user: {id: 1}, guest: {goal: "work"}}; a.push(guestQuery(true, true)); console.log(JSON.stringify(a));')
        self.assertEqual(out, ['?level=A2&goal=work', '?level=A2', '&level=A2', ''])
        shell = (Path(app.ROOT) / 'public' / 'src' / 'next' / '02-shell.js').read_text(encoding='utf-8')
        self.assertIn("api('/api/next/home' + guestQuery(true, true))", shell)
        self.assertIn("'level','themes','goal'", (Path(app.ROOT) / 'app.py').read_text(encoding='utf-8'))  # signed in, the profile decides


class EmailLinesTests(unittest.TestCase):
    """读 shows an email's greeting and sign-off on their own lines (22-study-read.js emailLines, wordSpans' <br>)."""

    def test_built_in_email_greeting_and_sign_off(self):
        import re as _re, shutil, subprocess
        if not shutil.which('node'):
            self.skipTest('no node')
        src = Path(app.ROOT) / 'public' / 'src' / 'next'
        fn = _re.search(r'    function emailLines\(.*?\n    }\n', (src / '22-study-read.js').read_text(encoding='utf-8'), _re.S).group(0)
        spans = _re.search(r'  function wordSpans\(.*?\n  }\n', (src / '01-audio-offline.js').read_text(encoding='utf-8'), _re.S).group(0)
        packs = json.loads((Path(app.ROOT) / 'corpus_data' / 'v5' / 'work.B1.json').read_text(encoding='utf-8'))
        ls = nx.sentences(next(x for x in packs if x['id'] == 'v5-work-b1-holiday-handover')['body'])  # the 交接邮件
        js = ('const esc = s => s; let m = {genre: "email"};' + fn + spans +
              f'const ls = {json.dumps(ls)}; const out = ls.map((s, i) => emailLines(s, i, ls));'
              'm = {genre: "article"}; const art = emailLines(ls[0], 0, ls);'
              'console.log(JSON.stringify([out[0], out[1], out[ls.length - 1], art, wordSpans(out[0][0], () => "w")]));')
        first, middle, last, article, html = json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)
        self.assertTrue(first[0].startswith('Hi Daniel,\nAs you know')); self.assertFalse(first[1])
        self.assertEqual(middle, [ls[1], False])
        self.assertEqual(last, ['Best wishes,\nElif', True])  # its own line, the name under it
        self.assertEqual(article, [ls[0], False])  # only emails
        self.assertIn('Daniel</span>,<br><span', html)
        self.assertEqual(len(first[0]), len(ls[0]))  # word offsets unchanged


class AuthSheetTests(unittest.TestCase):
    """登录和注册 (PRODUCT-CHANGES 8, 02-shell.js): a device that never signed in opens the sheet on 注册, one that has on
    登录; switching tabs or an error keeps the email and username typed, never the password or the code."""
    SRC = Path(app.ROOT) / 'public' / 'src' / 'next'

    def node(self, js):
        import re as _re, shutil, subprocess
        if not shutil.which('node'):
            self.skipTest('no node')
        shell = (self.SRC / '02-shell.js').read_text(encoding='utf-8')
        parts = [_re.search(r"  const SIGNED_IN = .*?\n", shell).group(0), _re.search(r"  const authTabFirst = .*?\n", shell).group(0),
                 _re.search(r"  const AUTH_KEEP = .*?\n", shell).group(0), _re.search(r"  function authKeep\(.*?\n  }\n", shell, _re.S).group(0)]
        head = ('const store = {}; const load = k => (k in store ? JSON.parse(store[k]) : null);'
                'const save = (k, v) => { if (v == null) delete store[k]; else store[k] = JSON.stringify(v); };'
                # a form as the sheet draws it: its fields by name, and the input listener authKeep adds
                'function form(names) { const f = { elements: {}, on: [], addEventListener(t, fn) { this.on.push(fn); } };'
                ' names.forEach(n => { f.elements[n] = { value: "" }; }); return f; }'
                'function type(f, vals) { Object.keys(vals).forEach(n => { f.elements[n].value = vals[n]; }); f.on.forEach(fn => fn()); }'
                'const vals = f => { const o = {}; Object.keys(f.elements).forEach(n => { o[n] = f.elements[n].value; }); return o; };')
        return json.loads(subprocess.run(['node', '-e', head + ''.join(parts) + js], capture_output=True, text=True, check=True).stdout)

    def test_first_tab_new_and_returning_device(self):
        got = self.node('const a = authTabFirst(); save(SIGNED_IN, 1); console.log(JSON.stringify([a, authTabFirst()]));')
        self.assertEqual(got, ['reg', 'pw'])
        shell = (self.SRC / '02-shell.js').read_text(encoding='utf-8')
        self.assertIn("tab = teacher ? 'reg' : tab || authTabFirst();", shell)  # no tab named (登录 / 注册, an AI feature): the device decides
        self.assertIn('if (S.user && !load(SIGNED_IN)) save(SIGNED_IN, 1);', shell)  # set whenever someone is signed in
        self.assertIn('function needLogin(reason) { openLogin(reason); return false; }', shell)  # AI features for a guest
        # the buttons that say just 登录 still open 登录
        self.assertIn("login.onclick = () => openLogin('', 'pw')", (self.SRC / '09-start.js').read_text(encoding='utf-8'))
        self.assertIn("openLogin('', a === 'reg' ? 'reg' : 'pw')", (self.SRC / '08-intro.js').read_text(encoding='utf-8'))
        self.assertNotIn("openLogin('')", (self.SRC / '82-class.js').read_text(encoding='utf-8'))

    def test_tab_switch_keeps_email_and_username_only(self):
        got = self.node(
            'const reg = form(["email", "code", "username", "password"]); authKeep(reg, "reg");'
            'type(reg, {email: "li@example.com", code: "123456", username: "小李", password: "a secret phrase"});'
            'const pw = form(["username", "password"]); authKeep(pw, "pw");'          # 注册 → 登录
            'const code = form(["email", "code"]); authKeep(code, "code");'           # → 用邮箱验证码登录
            'const back = form(["email", "code", "username", "password"]); authKeep(back, "reg");'  # → 注册 again
            'const pw2 = form(["username", "password"]); authKeep(pw2, "pw"); type(pw2, {username: "wang@example.com"});'
            'const reg2 = form(["email", "code", "username", "password"]); authKeep(reg2, "reg");'
            'console.log(JSON.stringify([vals(pw), vals(code), vals(back), vals(reg2)]));')
        pw, code, back, reg2 = got
        self.assertEqual(pw, {'username': '小李', 'password': ''})
        self.assertEqual(code, {'email': 'li@example.com', 'code': ''})
        self.assertEqual(back, {'email': 'li@example.com', 'code': '', 'username': '小李', 'password': ''})
        self.assertEqual(reg2['email'], 'wang@example.com')  # 登录's box held an email: kept as the email
        self.assertEqual(reg2['password'], ''); self.assertEqual(reg2['code'], '')
        shell = (self.SRC / '02-shell.js').read_text(encoding='utf-8')
        self.assertIn("closeSheet(); AUTH_KEEP.email = AUTH_KEEP.username = '';", shell)  # emptied once signed in
        self.assertIn('authKeep(form, tab);', shell)


class SignOutClearTests(unittest.TestCase):
    """退出登录后目标还在设备上 (PRODUCT-CHANGES 10, 81-me.js): 退出登录 and 退出所有设备 ask whether this device's learning
    settings go too; ticked, the guest's goal and level and the rest go, the device's own choices stay, and the app's
    review reminders are turned off where the app has them (docs/native-bridge.md §5), nothing native without FlowApp."""
    SRC = Path(app.ROOT) / 'public' / 'src' / 'next'

    def page(self, app_js):
        import re as _re, shutil, subprocess
        if not shutil.which('node'):
            self.skipTest('no node')
        me = (self.SRC / '81-me.js').read_text(encoding='utf-8')
        parts = [_re.search(r"  const appNotifyHere = .*?\n", me).group(0), _re.search(r"  function clearStudyHere\(.*?\n  }\n", me, _re.S).group(0)]
        head = ('const store = {"flow-next-guest": "{}", "flow-next-guest-test": "{}", "flow-next-lib-theme": "1", "flow-accent-guest": "1",'
                ' "flow-lang-guest": "1", "flow-level-hint-later": "1", "flow-next-voice": "1", "flow-next-text": "1", "flow-signed-in": "1"};'
                'const save = (k, v) => { if (v == null) delete store[k]; else store[k] = JSON.stringify(v); };'
                'const S = { guest: { goal: "work", level: "B2" }, placed: "x" }; const calls = [];' + app_js)
        out = subprocess.run(['node', '-e', head + ''.join(parts) + 'clearStudyHere(); setTimeout(() => console.log(JSON.stringify({ keys: Object.keys(store).sort(), guest: S.guest, calls })), 0);'],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_ticked_clears_the_guests_settings_and_keeps_the_devices_choices(self):
        got = self.page('')
        self.assertEqual(got['keys'], ['flow-next-text', 'flow-next-voice'])  # 登录过的记号 goes too (D2 12-01)
        self.assertIsNone(got['guest']); self.assertEqual(got['calls'], [])

    def test_the_apps_reminders_go_off_only_where_the_app_has_them(self):
        off = self.page('window = globalThis; FlowApp = { has: f => f === "notify", notify: { off() { calls.push("off"); return Promise.resolve(); }, sync(r) { calls.push(["sync", r]); } } };')
        self.assertEqual(off['calls'], ['off'])
        old = self.page('window = globalThis; FlowApp = { has: f => f === "notify", notify: { sync(r) { calls.push(["sync", r]); } } };')  # an app without off()
        self.assertEqual(old['calls'], [['sync', None]])
        harmony = self.page('window = globalThis; FlowApp = { has: () => false, notify: { off() { calls.push("off"); } } };')  # HarmonyOS: no notify
        self.assertEqual(harmony['calls'], [])
        broken = self.page('window = globalThis; FlowApp = { has: () => true, notify: { off() { throw new Error("no"); } } };')  # the app's trouble is not the page's
        self.assertEqual(broken['keys'], ['flow-next-text', 'flow-next-voice'])

    def test_both_ways_of_signing_out_ask_and_unticked_is_as_before(self):
        me = (self.SRC / '81-me.js').read_text(encoding='utf-8')
        self.assertIn("document.getElementById('out').onclick = () => signOutSheet(false);", me)
        self.assertIn('function signOutEverywhere() { signOutSheet(true); }', me)
        sheet = me[me.index('function signOutSheet('):me.index('const appNotifyHere')]
        self.assertIn("tickbox('clear')", sheet); self.assertNotIn('checked', sheet.split("tickbox('clear')")[0][-80:])  # never ticked beforehand
        self.assertIn("api('/api/logout', all ? { all: true } : {})", sheet)
        self.assertIn('if (clear) { clearStudyHere(); forgetAccountHere(); }', sheet)  # ticked: as much as deleting the account clears here
        self.assertIn("setAttribute('aria-describedby', 'soWhat')", sheet)  # what goes is read with the box
        data = (self.SRC / '05-data.js').read_text(encoding='utf-8')
        self.assertIn("'flow-next-review-other'", data[data.index('function snapClear'):])  # 错题和句型's offline copy goes at sign-out
        doc = (self.SRC / '81-privacy.js').read_text(encoding='utf-8')
        doc = doc[doc.index('function docOver('):]
        self.assertIn('pageBehind(el, true)', doc); self.assertIn('pageBehind(el, false)', doc)  # a dialog like the others
        self.assertIn('e.preventDefault(); fs[to].focus();', doc)  # Tab goes round inside it
        self.assertIn('accountChanged();', sheet); self.assertIn('snapClear();', sheet)


class DialogPageBehindTests(unittest.TestCase):
    """欢迎页无障碍 (PRODUCT-CHANGES 10): every dialog (the sheet, 新手引导, the tour, WeChat's first-visit guide) is
    role=dialog + aria-modal, takes the focus and keeps it, Esc closes it and the focus goes back; while one is open the
    page behind is inert and aria-hidden (TalkBack does not go by aria-modal), one helper for all (02-shell.js pageBehind)."""
    SRC = Path(app.ROOT) / 'public' / 'src' / 'next'

    def page(self, js):
        import re as _re, shutil, subprocess
        if not shutil.which('node'):
            self.skipTest('no node')
        shell = (self.SRC / '02-shell.js').read_text(encoding='utf-8')
        start = shell.index('  const BEHIND = '); end = shell.index('  function openSheet(')
        head = ('function el(sel, hidden) { const a = {}; if (hidden) a["aria-hidden"] = hidden; return { sel, a, inert: false,'
                ' hasAttribute(k) { return k in this.a; }, getAttribute(k) { return k in this.a ? this.a[k] : null; },'
                ' setAttribute(k, v) { this.a[k] = String(v); }, removeAttribute(k) { delete this.a[k]; } }; }'
                'const all = [el(".skip"), el("#bar"), el(".tabs"), el("#view"), el(".mini-player", "false")];'
                'const document = { querySelectorAll: q => all.filter(x => q.split(", ").includes(x.sel)) };'
                'const show = () => all.map(x => [x.sel, x.inert, x.getAttribute("aria-hidden")]);')
        return json.loads(subprocess.run(['node', '-e', head + shell[start:end] + js], capture_output=True, text=True, check=True).stdout)

    def test_the_page_behind_is_out_of_reach_until_the_last_dialog_closes(self):
        got = self.page('const out = []; pageBehind("sheet", true); out.push(show()); pageBehind("intro", true); pageBehind("sheet", false); out.push(show());'
                        'pageBehind("intro", false); out.push(show()); pageBehind("intro", false); out.push(show()); console.log(JSON.stringify(out));')
        opened, one_left, closed, again = got
        self.assertTrue(all(inert and hidden == 'true' for _, inert, hidden in opened), opened)
        self.assertEqual(one_left, opened)  # the intro still open: the page stays behind
        self.assertEqual(closed, [['.skip', False, None], ['#bar', False, None], ['.tabs', False, None], ['#view', False, None], ['.mini-player', False, 'false']])
        self.assertEqual(again, closed)  # closing twice changes nothing

    def test_a_dialog_taken_away_without_closing_does_not_keep_the_page_out_of_reach(self):
        got = self.page('const g = { isConnected: true }; pageBehind(g, true); const a = show(); g.isConnected = false;'
                        'pageBehind(null, false); console.log(JSON.stringify([a, show()]));')
        opened, after = got
        self.assertTrue(all(inert for _, inert, _ in opened), opened)
        self.assertFalse(any(inert for _, inert, _ in after), after)
        shell = (self.SRC / '02-shell.js').read_text(encoding='utf-8')
        route = shell[shell.index('  async function route('):]
        self.assertIn('pageBehind(null, false);', route[:route.index('LONG.stop();')])  # every page change checks

    def test_every_dialog_says_when_it_opens_and_closes(self):
        shell = (self.SRC / '02-shell.js').read_text(encoding='utf-8')
        sheet_open = shell[shell.index('  function openSheet('):shell.index('  function sheetGhost(')]
        self.assertIn('pageBehind(sheetEl, true);', sheet_open)
        self.assertLess(sheet_open.index('sheetReturn = document.activeElement'), sheet_open.index('pageBehind(sheetEl, true)'))
        close = shell[shell.index('  function closeSheet('):shell.index('  const sheetLocked')]
        self.assertLess(close.index('pageBehind(sheetEl, false)'), close.index('sheetReturn.focus('))  # released before the focus goes back
        html = (Path(app.ROOT) / 'public' / 'next.html').read_text(encoding='utf-8')
        self.assertIn('class="sheet-card" role="dialog" aria-modal="true" aria-labelledby="sheetTitle"', html)
        intro = (self.SRC / '08-intro.js').read_text(encoding='utf-8')
        self.assertIn("el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true');", intro)
        self.assertIn('pageBehind(el, true);', intro)
        end = intro[intro.index('  function introEnd('):intro.index('  const COACH')]
        self.assertLess(end.index('pageBehind(el, false)'), end.index('back.focus('))
        self.assertIn("if (e.key === 'Escape') { e.preventDefault(); introEnd('skip'); return; }", intro)
        self.assertIn('INTRO.prev !== document.body ? INTRO.prev : view', end)  # on the first screen: back to the page
        tour = (self.SRC / '08-tour.js').read_text(encoding='utf-8')
        self.assertIn('pageBehind(el, true);', tour); self.assertIn('pageBehind(TOUR.el, false); TOUR.el.remove();', tour)
        wx = shell[shell.index('  function wechatBar('):shell.index('  function bindMailNudge(')]
        self.assertIn("g.setAttribute('aria-modal', 'true')", wx); self.assertIn('pageBehind(g, true)', wx); self.assertIn("e.key === 'Escape'", wx)

    def test_the_terms_over_the_sign_up_sheet_hold_the_focus(self):
        # 《用户协议》 / 《隐私和数据》 opened from 注册 (81-privacy.js docOver): the sheet's focus guard pulled the focus back
        # out of the layer. Now the layer is a dialog of its own: the page and the sheet behind it are out of reach while it
        # is open, the guard lets the focus into it, and both come back before the focus goes back to the link.
        priv = (self.SRC / '81-privacy.js').read_text(encoding='utf-8')
        over = priv[priv.index('  function docOver('):priv.index("  document.addEventListener('click', e => {\n    const a = e.target.closest && e.target.closest('a[data-doc]')")]
        self.assertIn("el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true');", over)
        opened = over[over.index('document.body.appendChild(el);'):]
        self.assertLess(opened.index('pageBehind(el, true);'), opened.index('show(id);'))
        self.assertIn("under.setAttribute('aria-hidden', 'true'); under.inert = true;", opened)
        close = over[over.index('    const close = () => {'):over.index('    // over the sign-up sheet: Esc')]
        self.assertLess(close.index('under.inert = false'), close.index('back.focus()'))
        self.assertLess(close.index('pageBehind(el, false)'), close.index('back.focus()'))
        shell = (self.SRC / '02-shell.js').read_text(encoding='utf-8')
        guard = shell[shell.index("  document.addEventListener('focusin', e => {\n    if (!sheetEl.hidden"):]
        guard = guard[:guard.index('  });') + 5]
        self.assertIn('[...DIALOGS].some(d => d !== sheetEl && d.contains && d.contains(e.target))', guard)


class IntroStepsTests(unittest.TestCase):
    """新手引导缩短 (PRODUCT-CHANGES 2, 08-intro.js): the setting steps end on 都设好了, the places only when asked for;
    the profile they save carries the minutes and exam date chosen; 我的 says 还没设 for minutes never chosen."""
    SRC = Path(app.ROOT) / 'public' / 'src' / 'next'

    def node(self, js):
        import shutil, subprocess
        if not shutil.which('node'):
            self.skipTest('no node')
        return json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)

    def test_which_steps_are_played(self):
        import re as _re
        src = (self.SRC / '08-intro.js').read_text(encoding='utf-8')
        fn = _re.search(r'  function introSteps\(.*?\n  }\n', src, _re.S).group(0)
        tour = _re.search(r'  const introTour = .*?\n', src).group(0)
        js = ('const INTRO_ART = new Proxy({}, { get: () => () => "" }); const KNOW = { side: () => "right" }; const zhEn = zh => zh; const phase1On = () => false;' + tour + fn +
              'const ids = a => a.map(s => s.id); console.log(JSON.stringify([ids(introSteps(true)), ids(introSteps(false)), ids(introSteps(false, true)), ids(introSteps(false, false, "exam"))]));')
        setup, first, again, half = self.node(js)
        self.assertEqual(setup, ['hello', 'goals', 'aim', 'pace', 'ready'])  # a new learner: the choices, then 都设好了
        self.assertEqual(first, ['ready'])  # an account with its goals already
        self.assertEqual(len(again), 10); self.assertNotIn('ready', again)  # 我的 → 帮助: the places
        self.assertEqual(half, ['ready'] + again)  # left on a place half way: the places after 都设好了 again
        self.assertIn('data-intro="places"', src); self.assertIn('看看各个地方（1 分钟）', src)

    def test_the_steps_save_what_was_chosen(self):
        src = (self.SRC / '08-intro.js').read_text(encoding='utf-8')
        self.assertNotIn('minutes: 10', src); self.assertNotIn("exam_date: ''", src)
        self.assertIn("exam_date: exam ? st.date : ''", src)
        self.assertIn('...(st.minutes ? { minutes: st.minutes } : {})', src)
        self.assertIn('data-im="${m}"', src)  # 每天大概多久: 5 / 10 / 20 / 30
        self.assertIn('const INTRO_MINUTES = [5, 10, 20, 30];', src)

    def test_me_says_minutes_not_set_and_the_exam(self):
        import re as _re
        start = (self.SRC / '09-start.js').read_text(encoding='utf-8')
        fn = _re.search(r'  const minutesSet = .*?\n', start).group(0)
        got = self.node(fn + 'console.log(JSON.stringify([minutesSet({minutes: 10, minutes_set: false}), minutesSet({minutes: 20, minutes_set: true}), minutesSet({minutes: 20}), minutesSet({}), minutesSet(null)]));')
        self.assertEqual(got, [False, True, True, False, False])
        me = (self.SRC / '81-me.js').read_text(encoding='utf-8')
        self.assertIn("minutesSet(p) ? `每天 ${p.minutes} 分钟` : '每天多久还没设'", me)
        self.assertIn('p.exam && examShort(p.exam)', me)
        self.assertNotIn('每天 ${p.minutes || 10} 分钟', me)
        self.assertIn("'每天多久还没设': 'Daily time not set'", (self.SRC / '01-en-me.js').read_text(encoding='utf-8'))


class ZhHelpPageTests(IntroStepsTests):
    """中文辅助 on the pages (PRODUCT-CHANGES 3): kept like the other 使用习惯 (07-prefs.js), the zero start turning it on,
    each sentence's Chinese under it on 听 and 读 when on (and nothing when off), 还没测 and 测词汇量 for a level never measured."""

    def test_sentence_chinese_only_when_on(self):
        import re as _re
        src = (self.SRC / '21-study-listen.js').read_text(encoding='utf-8')
        fns = _re.search(r'    const sentZh = .*?\n    const zhHelpNote = .*?\n.*?\n', src, _re.S).group(0)
        js = ('const esc = s => s; let on = false; const zhHelp = () => on; const m = {sentence_zh: {"A b.": "甲乙。"}};' + fns +
              'const off = [sentZh("A b.", "line-zh"), zhHelpNote(["A b.", "C d."])]; on = true;'
              'console.log(JSON.stringify([off, sentZh("A b.", "line-zh"), sentZh("C d.", "sent-zh"), zhHelpNote(["A b.", "C d."]), zhHelpNote(["A b."])]));')
        off, one, none, note, full = self.node(js)
        self.assertEqual(off, ['', ''])
        self.assertEqual(one, '<span class="line-zh" data-zh lang="zh-CN">甲乙。</span>')
        self.assertEqual(none, '')
        self.assertIn('有的句子还没有中文', note); self.assertEqual(full, '')
        self.assertIn("${wordSpans(s, () => 'kw')}${sentZh(s, 'line-zh')}</div>", src)  # 听: in the line (blurred in 只听不看)
        read = (self.SRC / '22-study-read.js').read_text(encoding='utf-8')
        self.assertIn("${sentZh(s, 'sent-zh')}", read); self.assertIn("zhHelp() ? ' zh-help' : ''", read)
        # 只听不看 blurs the line: its Chinese too, whose own colour came after the blur's and kept it readable
        css = (self.SRC / '10-pages.css').read_text(encoding='utf-8')
        self.assertGreater(css.index('.line .txt.blind .line-zh{color:transparent}'), css.index('.line-zh,.sent-zh{'))
        self.assertIn('.line-zh,.sent-zh{-webkit-user-select:none;user-select:none;', css)  # a selection to save never takes the Chinese line

    def test_kept_like_the_other_habits_and_turned_on_by_the_zero_start(self):
        prefs = (self.SRC / '07-prefs.js').read_text(encoding='utf-8')
        self.assertIn("localStorage.getItem('flow-zh-help')", prefs)
        self.assertIn("function setZhHelp(on) { PREF_IO.zh.put(on ? 'on' : 'off'); prefSave('zh', on ? 'on' : 'off'); }", prefs)
        self.assertIn("['zh', '中文辅助（每句下面有中文）'", (self.SRC / '81-habits.js').read_text(encoding='utf-8'))
        intro = (self.SRC / '08-intro.js').read_text(encoding='utf-8')
        self.assertIn("if (st.zero) { st.target = 'A2'; st.picked = true; }", intro)
        self.assertIn('if (st.zero) setZhHelp(true);', intro)
        self.assertIn("'我是零基础，从头开始'", intro)
        self.assertIn('if (zero) setZhHelp(true);', (self.SRC / '09-start.js').read_text(encoding='utf-8'))

    def test_a_level_never_measured_says_so(self):
        import re as _re
        start = (self.SRC / '09-start.js').read_text(encoding='utf-8')
        un = _re.search(r'  const levelUntested = .*?\n', start).group(0)
        guess = _re.search(r'  function levelGuessHTML\(h\) \{.*?\n  }\n', start, _re.S).group(0)
        js = ('const esc = s => s; const load = () => 0; let S = {user: null};' + un + guess +
              'const g = [levelUntested({level_source: "guess"}), levelUntested({level_source: "self"})];'
              'S = {user: {id: 1}, home: {level_guess: true}}; g.push(levelUntested({level_source: "placed"})); S.home.level_guess = false; g.push(levelUntested({level_source: "guess"}));'
              'console.log(JSON.stringify([g, levelGuessHTML({level_guess: true, level: "A2"}), levelGuessHTML({level_guess: false, level: "A2"})]));')
        un_, notice, none = self.node(js)
        self.assertEqual(un_, [True, False, True, False])
        self.assertIn('现在的水平还没测，文章先按 A2 挑', notice); self.assertIn('href="#/vocab/test"', notice); self.assertIn('测词汇量（约 3 分钟）', notice)
        self.assertEqual(none, '')
        me = (self.SRC / '81-me.js').read_text(encoding='utf-8')
        self.assertIn("untested ? '水平还没测'", me); self.assertIn("(untested ? '还没测' : lv.id)", me)
