import shutil, subprocess, unittest, tempfile, sys, os, time, json, base64, datetime
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, vocab_service as vs, skills_service as sk, output_service as out, import_service as imp, sounds
import db_seed

AI_ENV = {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
          'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0', 'FLOW_AI_AUDIO': '1'}
PID = 'v5-science-b2-noise-cancelling'
AUDIO = {'mime_type': 'audio/webm', 'data': base64.b64encode(b'\x1aE\xdf\xa3' + b'\0' * 64).decode()}
ARTICLE = ('Scientists have long wondered why some birds migrate at night. One idea is that the cooler air saves energy on long flights. '
           'Another is that darkness protects small birds from predators that hunt by sight. Recent observations suggest both reasons matter, '
           'and that the stars may help the birds keep their direction when the sky is clear. On cloudy nights, they seem to rely on other cues.')


def ai(obj):
    return patch('chat_service.request_model', return_value=(json.dumps(obj, ensure_ascii=False), 'stop'))


class LearnerModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'l.db'); self.p.start()
        self.env = patch.dict(os.environ, AI_ENV); self.env.start()
        db_seed.init(); self.c = app.db()
        for n in ('learner', 'other'): self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B2', 'goal': 'exam', 'themes': ['science'], 'minutes': 15})
        self.n = 0

    def tearDown(self):
        self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def rid(self):
        self.n += 1
        return f'next-test-{self.n:06d}'

    def test_wrong_answers_become_question_cards_and_reading_evidence(self):
        q = json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (PID,)).fetchone()[0])['questions'][0]
        wrong = (q['answer'] + 1) % 4
        self.assertFalse(nx.check(self.c, 1, {'pack': PID, 'index': 0, 'choice': wrong})[0]['correct'])
        card = self.c.execute("SELECT * FROM next_cards WHERE user_id=1 AND source='mistake'").fetchone()
        self.assertEqual((card['kind'], card['skill']), ('question', 'reading'))
        item = vs.queue(self.c, 1, part='other')['items'][0]  # a mistake: 其他复习 (练习 → 复习), not the word queue
        self.assertEqual(item['mode'], 'question'); self.assertEqual(item['extra']['answer'], q['answer'])
        version = nx.material(self.c, 1, PID)[0]['check_version']
        nx.check(self.c, 1, {'pack': PID, 'round_id': 'retry', 'check_version': version,
                             'index': 0, 'choice': wrong})  # the same mistake again: still one card
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE source='mistake'").fetchone()[0], 1)
        self.assertEqual(sk.ability(self.c, 1)['skills'][3]['count'], 2)

    def test_profile_estimates_levels_and_suggests_moving_up(self):
        for _ in range(4):
            sk.log(self.c, 1, 'listening', 'dictation', 0.95, 'B2'); sk.log(self.c, 1, 'reading', 'question', 1.0, 'B2')
        sk.log(self.c, 1, 'speaking', 'shadow', 0.4, 'B2'); sk.log(self.c, 1, 'speaking', 'shadow', 0.45, 'B2'); sk.log(self.c, 1, 'speaking', 'shadow', 0.4, 'B2')
        ab = sk.ability(self.c, 1)
        lv = {s['id']: s['level'] for s in ab['skills']}
        self.assertEqual((lv['listening'], lv['reading'], lv['speaking']), ('B2', 'B2', 'B1'))
        self.assertEqual(ab['weakest'], 'speaking')
        self.assertEqual(sk.suggest_level(self.c, 1)['to'], 'C1')
        self.assertIsNone(sk.suggest_level(self.c, 2))
        sk.log(self.c, 1, 'grammar', 'x', 1.0)  # not an event skill: ignored
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE skill='grammar'").fetchone()[0], 0)

    def test_daily_path_follows_the_weak_skill(self):
        for _ in range(3):
            sk.log(self.c, 1, 'speaking', 'shadow', 0.3, 'B2'); sk.log(self.c, 1, 'reading', 'question', 1.0, 'B2')
        home = nx.home(self.c, 1)
        keys = [s['key'] for s in home['path']['steps']]
        self.assertEqual(keys[:2], ['review', 'read']); self.assertIn('retell', keys); self.assertIn('dictate', keys)
        sk.log(self.c, 1, 'writing', 'retell', 0.8, 'B2')
        retell = next(s for s in nx.home(self.c, 1)['path']['steps'] if s['key'] == 'retell')
        self.assertTrue(retell['done']); self.assertIn('/output/retell', retell['href'])

    def test_rewrite_corrections_become_fix_cards(self):
        reply = {'verdict': 'minor', 'summary': '不错。', 'corrected': 'If I had left earlier, I would have caught the bus.',
                 'changes': [{'from': 'would catch', 'to': 'would have caught', 'why': '与过去事实相反', 'node': 'subjunctive-past'}],
                 'versions': [{'label': '更自然', 'text': 'Had I left earlier, I would have made the bus.', 'why': '倒装'}], 'used_well': []}
        with ai(reply):
            self.assertEqual(nx.rewrite(self.c, 1, {'pack': PID, 'text': 'If I left earlier I would catch the bus.', 'request_id': self.rid()})[1], 200)
        card = self.c.execute("SELECT * FROM next_cards WHERE source='mistake'").fetchone()
        self.assertEqual((card['kind'], card['text'], card['node']), ('fix', 'would have caught', 'subjunctive-past'))
        item = next(i for i in vs.queue(self.c, 1, part='other')['items'] if i['id'] == card['id'])
        self.assertEqual(item['mode'], 'fix'); self.assertEqual(item['extra']['from'], 'would catch'); self.assertEqual(item['node']['id'], 'subjunctive-past')
        self.assertEqual(self.c.execute("SELECT skill, kind FROM next_skill_events").fetchone()[:], ('writing', 'rewrite'))

    def test_recording_replay_requires_same_audio(self):
        import ai_quota
        other = {**AUDIO, 'data': base64.b64encode(base64.b64decode(AUDIO['data'])[:-1] + b'x').decode()}
        cases = [('retell', {'pack': PID}),
                 ('dialog', {'pack': PID, 'history': [{'role': 'ai', 'text': 'What do you like?'}]}),
                 ('ielts', {'step': 'answer', 'topic': 'mornings', 'q': 0}),
                 ('ielts', {'step': 'part2', 'card': 'skill', 'seconds': 95})]
        reply = {'heard': 'I like music.', 'reply': 'Me too.', 'transcript': 'I like music.',
                 'points': [{'point': 'music', 'covered': True}], 'bands': dict.fromkeys(('fc', 'lr', 'gra', 'p'), 6)}
        for route, fields in cases:
            with self.subTest(route=route, step=fields.get('step')), ai(reply) as model, patch.object(out, '_say_soon'):
                path = '/api/next/' + route
                data = dict(fields, request_id=self.rid(), audio=AUDIO)
                before = ai_quota.used(self.c, 1)
                first, status = nx.post(self.c, 1, path, data)
                self.assertEqual(status, 200, first)
                replay, status = nx.post(self.c, 1, path, data)
                self.assertEqual(status, 200)
                self.assertTrue(replay['replayed'])
                self.assertEqual(replay['result'], first['result'])
                conflict, status = nx.post(self.c, 1, path, dict(data, audio=other))
                self.assertEqual(status, 409)
                self.assertNotIn('result', conflict)
                self.assertEqual(model.call_count, 1)
                self.assertEqual(ai_quota.used(self.c, 1), before + 1)
                self.assertEqual(nx.post(self.c, 1, path, dict(data, audio=other, request_id=self.rid()))[1], 200)
                self.assertEqual(model.call_count, 2)

    def test_legacy_audio_history_readable_but_not_replayed(self):
        import ai_quota, history_service as hs, lab_service as lab
        data = {'pack': PID, 'request_id': self.rid(), 'audio': AUDIO}
        with ai({'transcript': 'Old recording.', 'points': [{'point': 'music', 'covered': True}]}) as model:
            self.assertEqual(out.retell(self.c, 1, data)[1], 200)
            legacy = lab.fingerprint({'pack': PID, 'text': '', 'audio': True})
            self.c.execute('UPDATE lab_jobs SET fingerprint=? WHERE request_id=?', (legacy, data['request_id']))
            self.c.commit()
            before = ai_quota.used(self.c, 1)
            conflict, status = out.retell(self.c, 1, data)
            self.assertEqual(status, 409)
            self.assertNotIn('result', conflict)
            self.assertEqual(model.call_count, 1)
            self.assertEqual(ai_quota.used(self.c, 1), before)
            record = hs.record_id(self.c, 1, request_id=data['request_id'])
            self.assertEqual(hs.one(self.c, 1, record)[0]['result']['transcript'], 'Old recording.')

    def test_retell_dialogue_essay_translation(self):
        with ai({'points': [{'point': '降噪靠反相声波', 'covered': True}, {'point': '对低频最有效', 'covered': False}], 'used': ['fight fire with fire'],
                 'fixes': [{'from': 'it make', 'to': 'it makes', 'why': '三单', 'node': 'agreement-head'}], 'comment': '要点清楚', 'model': 'Noise-cancelling headphones...'}):
            r, s = out.retell(self.c, 1, {'pack': PID, 'text': 'The headphones listen to the noise and it make an opposite wave so we hear less.', 'request_id': self.rid()})
        self.assertEqual(s, 200); self.assertAlmostEqual(r['result']['score'], 0.47, places=2)
        self.assertEqual(out.retell(self.c, 1, {'pack': PID, 'text': 'too short'})[1], 400)
        with ai({'scene': '你在耳机店', 'role': '店员', 'reply': 'Hi! Looking for headphones?'}):
            first = out.dialog(self.c, 1, {'pack': PID, 'history': [], 'request_id': self.rid()})[0]['result']
        self.assertEqual(first['role'], '店员')
        hist = [{'role': 'ai', 'text': first['reply']}]
        with ai({'reply': 'Great choice.', 'correction': {'original': 'I want buy', 'better': 'I want to buy', 'why': 'want to do'}, 'hint': '问问价格'}):
            turn = out.dialog(self.c, 1, {'pack': PID, 'history': hist, 'text': 'I want buy quiet ones.', 'request_id': self.rid()})[0]['result']
        self.assertEqual(turn['correction']['better'], 'I want to buy')
        hist += [{'role': 'me', 'text': 'I want buy quiet ones.'}, {'role': 'ai', 'text': turn['reply']}]
        with ai({'summary': '敢说', 'good': ['Looking for quiet ones.'], 'fixes': [{'from': 'want buy', 'to': 'want to buy', 'why': 'want to do'}],
                 'expressions': [{'text': 'shop around', 'meaning': '货比三家'}], 'score': 0.7}):
            end = out.dialog(self.c, 1, {'pack': PID, 'history': hist, 'end': True, 'request_id': self.rid()})[0]['result']
        self.assertEqual(end['score'], 0.7)
        self.assertEqual(out.dialog(self.c, 1, {'pack': PID, 'history': [{'role': 'x', 'text': 'y'}]})[1], 400)
        essay = ' '.join(['I think noise cancelling headphones are useful for students who study in busy places.'] * 5)
        with ai({'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 2}, 'level': 'B1', 'comment': '观点清楚',
                 'paragraphs': [{'para': 1, 'note': '重复较多'}], 'fixes': [], 'better': [], 'model': 'Model.'}):
            e = out.essay(self.c, 1, {'pack': PID, 'text': essay, 'request_id': self.rid()})[0]['result']
        self.assertEqual(e['score'], 0.6); self.assertEqual(out.essay(self.c, 1, {'pack': PID, 'text': 'Too short.'})[1], 400)
        with ai({'zh': '你第一次在火车上戴上降噪耳机时，效果几乎像魔法。'}):
            src = out.translate_source(self.c, 1, {'pack': PID, 'i': 0, 'request_id': self.rid()})[0]
        self.assertFalse(src['cached']); self.assertTrue(out.translate_source(self.c, 1, {'pack': PID, 'i': 0})[0]['cached'])
        with ai({'score': 0.8, 'accuracy': '基本准确', 'fluency': '自然', 'fixes': [], 'reference': 'The first time...'}):
            t = out.translate(self.c, 1, {'pack': PID, 'i': 0, 'direction': 'zh2en', 'text': 'When you first wear them on a train it feels like magic.',
                                          'request_id': self.rid()})[0]['result']
        self.assertEqual(t['score'], 0.8)
        skills = {r[0] for r in self.c.execute('SELECT DISTINCT skill FROM next_skill_events')}
        self.assertEqual(skills, {'writing', 'speaking', 'translation'})
        self.assertGreaterEqual(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE source='mistake' AND kind='fix'").fetchone()[0], 2)

    def test_failed_translation_save_retries_with_one_answer_and_one_score(self):
        data = {'pack': PID, 'i': 0, 'direction': 'zh2en', 'text': 'When you wear them it feel like magic.', 'request_id': self.rid()}
        with ai({'zh': '第一次戴上它们时感觉很神奇。'}):
            self.assertEqual(out.translate_source(self.c, 1, dict(data, request_id=self.rid()))[1], 200)
        reply = {'score': 0.8, 'accuracy': '基本准确', 'fluency': '自然', 'reference': 'It feels like magic.',
                 'fixes': [{'from': 'it feel', 'to': 'it feels', 'why': '三单'}]}
        with ai(reply) as model:
            with patch('skills_service.mistakes_from_changes', side_effect=RuntimeError('write interrupted')):
                self.assertEqual(out.translate(self.c, 1, data)[1], 502)
            self.assertEqual(tuple(self.c.execute("SELECT status,answer FROM lab_jobs WHERE kind='next-translate'").fetchone()), ('failed', None))
            self.assertEqual(out.translate(self.c, 1, data)[1], 200)
            self.assertTrue(out.translate(self.c, 1, data)[0]['replayed'])
            self.assertEqual(model.call_count, 2)
        self.assertEqual(self.c.execute("SELECT answer FROM lab_jobs WHERE kind='next-translate'").fetchone()[0], data['text'])
        self.assertEqual(self.c.execute("SELECT count(*) FROM next_skill_events WHERE kind='translate'").fetchone()[0], 1)
        self.assertEqual(self.c.execute("SELECT count(*) FROM next_cards WHERE source='mistake'").fetchone()[0], 1)

    def test_translation_uses_the_version_on_screen_for_source_and_grading(self):
        pid = 'v5-campus-b1-a-new-term-1'
        en = 'The new semester starts next week at our local university.'
        req = {'pack': pid, 'i': 0, 'variant_level': 'B2'}
        self.assertEqual(out.translate_source(self.c, 1, req)[1], 404)
        self.c.execute("INSERT INTO next_variants VALUES(?, ?, ?, '[]', ?)", (pid, 'B2', 'A: ' + en, time.time()))
        self.c.commit()
        self.assertEqual(out.translate_source(self.c, 1, dict(req, variant_level='C1'))[1], 404)
        with ai({'zh': '新学期下周开始。'}):
            self.assertEqual(out.translate_source(self.c, 1, dict(req, request_id=self.rid()))[1], 200)
        self.assertEqual(self.c.execute('SELECT sentence FROM next_translations WHERE pack=?', (pid,)).fetchone()[0], en)
        with ai({'score': 0.8, 'accuracy': '基本准确', 'fluency': '自然', 'fixes': [], 'reference': en}):
            result, status = out.translate(self.c, 1, dict(req, direction='zh2en', text=en, request_id=self.rid()))
        self.assertEqual(status, 200)
        self.assertEqual(result['result']['original'], en)
        original = {'pack': pid, 'i': 0, 'direction': 'zh2en', 'text': en, 'request_id': self.rid()}
        self.assertEqual(out.translate(self.c, 1, original)[1], 400)  # no translation cached for the original

    def test_pronunciation_sets_and_say(self):
        self.assertGreaterEqual(len(sounds.listing()['sets']), 10)
        self.assertIn('/θ/', sounds.focus_of('think'))
        miss = {'heard': 'sink', 'ok': False, 'note': '/θ/ 读成了 /s/', 'tip': '舌尖放在上下齿之间'}
        with ai(miss):
            r = out.say(self.c, 1, {'text': 'think', 'audio': AUDIO, 'request_id': self.rid()})[0]['result']
        self.assertFalse(r['ok']); self.assertFalse(r['confirmed'])  # one verdict on one short word: just try again
        kept = json.loads(self.c.execute("SELECT result FROM lab_jobs WHERE kind='next-say' ORDER BY id DESC").fetchone()[0])
        self.assertEqual(kept['text'], 'think')  # 练习记录: the kept result says which word was practised
        self.assertIsNone(self.c.execute("SELECT 1 FROM next_cards WHERE source='mistake'").fetchone())
        with ai({**miss, 'ok': True}):
            out.say(self.c, 1, {'text': 'think', 'audio': AUDIO, 'request_id': self.rid()})
        with ai(miss):
            self.assertFalse(out.say(self.c, 1, {'text': 'think', 'audio': AUDIO, 'request_id': self.rid()})[0]['result']['confirmed'])  # after a success
            attempt = {'text': 'think', 'audio': AUDIO, 'request_id': self.rid()}
            r = out.say(self.c, 1, attempt)[0]['result']
            self.assertTrue(out.say(self.c, 1, attempt)[0]['result']['confirmed'])
        self.assertTrue(r['confirmed'])  # two misses in a row: now it is a pronunciation card
        card = self.c.execute("SELECT kind, text FROM next_cards WHERE source='mistake'").fetchone()
        self.assertEqual(tuple(card), ('sound', 'think'))
        self.assertEqual(out.say(self.c, 1, {'text': 'zzzqqq', 'audio': AUDIO})[1], 400)

    def test_a_word_judged_by_qwen_omni_is_a_reference_only(self):
        # owner 2026-11-25: 跟读 and 发音 off Gemini (「延迟太高了」); Omni once heard a correct "think" as "zink" 3 times in 3,
        # so its verdict on one word is shown as maybe wrong, counted as practice and never filed as a mistake
        import ai_routes
        miss = {'heard': 'zink', 'ok': False, 'note': '/θ/ 读成了 /z/', 'tip': '舌尖放在上下齿之间'}

        def answered_by(service, reply):
            def fake(msgs, audio=None):
                ai_routes.CTX.last_service = service  # as ai_routes.record notes it for the call that answered
                return json.dumps(reply, ensure_ascii=False), 'stop'
            return patch('chat_service.request_model', side_effect=fake)
        for _ in range(3):
            with answered_by('audio', miss):
                r = out.say(self.c, 1, {'text': 'think', 'audio': AUDIO, 'request_id': self.rid()})[0]['result']
            self.assertEqual((r['ok'], r['tentative'], r['confirmed']), (False, True, False))
        self.assertIsNone(self.c.execute("SELECT 1 FROM next_cards WHERE source='mistake'").fetchone())
        self.assertEqual({x[0] for x in self.c.execute("SELECT score FROM next_skill_events WHERE kind='say'")}, {0.5})  # practice, not judged
        with answered_by('main', miss):  # Gemini answered (the backup): judged as before
            r = out.say(self.c, 1, {'text': 'think', 'audio': AUDIO, 'request_id': self.rid()})[0]['result']
        self.assertEqual((r['tentative'], r['confirmed']), (False, False))  # the Omni misses before it were not misses
        with answered_by('main', miss):
            self.assertTrue(out.say(self.c, 1, {'text': 'think', 'audio': AUDIO, 'request_id': self.rid()})[0]['result']['confirmed'])

    def test_import_article_study_and_enrich(self):
        r = imp.save(self.c, 1, {'title': 'Night migration', 'text': ARTICLE})[0]
        pid = r['id']; self.assertTrue(pid.startswith('imp-'))
        self.assertTrue(imp.save(self.c, 1, {'text': ARTICLE})[0]['existing'])
        self.assertEqual(imp.save(self.c, 1, {'text': '这不是英文。' * 50})[1], 400)
        m, s = nx.material(self.c, 1, pid)
        self.assertEqual(s, 200); self.assertTrue(m['imported']); self.assertGreaterEqual(len(m['sentences']), 4)
        self.assertEqual(nx.material(self.c, 2, pid)[1], 404)  # private
        self.assertNotIn(pid, [x['id'] for x in nx.library(self.c, 1)['items']])
        with ai({'summary_zh': '候鸟为什么夜里迁徙', 'level': 'B2',
                 'questions': [{'prompt': 'Why might birds fly at night?', 'options': ['To save energy', 'To sing', 'To sleep', 'To eat'], 'answer': 0,
                                'evidence': 'the cooler air saves energy on long flights'},
                               {'prompt': 'Bad?', 'options': ['a', 'b', 'c', 'd'], 'answer': 1, 'evidence': 'not in the text'}],
                 'expressions': [{'text': 'keep their direction', 'meaning': '保持方向'}, {'text': 'made up', 'meaning': 'x'}],
                 'vocabulary': [{'term': 'predators', 'meaning': '捕食者'}]}):
            self.assertEqual(imp.enrich(self.c, 1, {'id': pid, 'request_id': self.rid()})[1], 200)
        m = nx.material(self.c, 1, pid)[0]
        self.assertEqual(len(m['questions']), 1); self.assertEqual([e['text'] for e in m['expressions']], ['keep their direction'])
        self.assertEqual(imp.articles(self.c, 1)['items'][0]['enriched'], True)
        self.assertEqual(imp.delete(self.c, 2, {'id': pid})[1], 404)
        self.assertEqual(imp.delete(self.c, 1, {'id': pid})[1], 200)

    def test_import_keeps_line_breaks(self):
        email = ('Hi Mr. Chen,\n\nI hope you are well. I am writing about the handover for the client workshop next week.\n'
                 'The room is booked and the invitations have gone out. Tom still has to send his slides, so please remind him on Wednesday.\n'
                 'Thanks so much for covering for me while I am away.\n\nBest wishes,\nElif')
        pid = imp.save(self.c, 1, {'title': 'Handover', 'text': email})[0]['id']
        m = nx.material(self.c, 1, pid)[0]
        # its paragraphs (the blank lines: the greeting is one, no cut at Mr.) and its lines (自然分段: test_paragraphs)
        self.assertEqual(m['sentences'][:2], ['Hi Mr. Chen,', 'I hope you are well.'])
        self.assertEqual(m['sentences'][-1], 'Best wishes,\nElif')  # the sign-off's name a line under it
        self.assertEqual([m['sentences'][i][:8] for i in m['paras']], ['I hope y', 'Best wis'])
        self.assertEqual([m['sentences'][i][:8] for i in m['breaks']], ['I hope y', 'The room', 'Thanks s', 'Best wis'])
        self.assertIn('Hi Mr. Chen,\n\nI hope you are well.', json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (pid,)).fetchone()[0])['body'])
        own = nx.material(self.c, 1, PID)[0]
        # Flow's own texts: the editor's paragraphs since 5.12 (blank lines between sentences), never a single line break
        self.assertEqual(own['breaks'], own['paras'])

    def test_weekly_report_and_email(self):
        nx.mark(self.c, 1, PID, 'check')
        sk.log(self.c, 1, 'listening', 'dictation', 0.9, 'B2')
        cid = nx.save_card(self.c, 1, {'text': 'serendipity'})[0]['card']['id']
        vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})
        rp = sk.report(self.c, 1)
        self.assertEqual((rp['days'], rp['materials'], rp['reviews']), (1, 1, 1))
        self.assertTrue(any(s['id'] == 'listening' and s['now'] == 0.9 for s in rp['skills']))
        self.c.execute("UPDATE users SET email='l@example.test' WHERE id=1"); self.c.commit()
        vs.set_reminder(self.c, 1, {'enabled': True, 'hour': 20})
        now = datetime.datetime.now(nx.TZ)
        sunday = (now + datetime.timedelta(days=(6 - now.weekday()) % 7)).replace(hour=20, minute=3).timestamp()
        sent = []
        self.assertEqual(sk.send_weekly(self.c, sunday, lambda *a: sent.append(a)), 1)
        self.assertIn('这周', sent[0][1]); self.assertEqual(sk.send_weekly(self.c, sunday + 60, lambda *a: sent.append(a)), 0)
        self.assertEqual(sk.send_weekly(self.c, sunday - 86400, lambda *a: sent.append(a)), 0)  # Saturday

    def test_weekly_report_days_stay_within_its_dates(self):
        # Every day for 8 days, at 21:00; the report is opened at 09:00, so the 8th day back (21:00) is within 7×24 hours
        # but before the first date the page shows: the report is the last 7 calendar days, so 7 days, never 8.
        now = datetime.datetime.now(nx.TZ).replace(hour=9, minute=0, second=0, microsecond=0)
        for k in range(8):
            sk.log(self.c, 1, 'listening', 'dictation', 0.8, 'B1')
            at = (now - datetime.timedelta(days=k)).replace(hour=21) if k else now - datetime.timedelta(minutes=5)
            self.c.execute('UPDATE next_skill_events SET created=? WHERE id=(SELECT MAX(id) FROM next_skill_events)', (at.timestamp(),))
        self.c.commit()
        rp = sk.report(self.c, 1, now.timestamp())
        self.assertEqual(rp['from'], (now - datetime.timedelta(days=6)).date().isoformat())
        self.assertEqual(rp['days'], 7)
        # the other counts cover the same dates: the 8th day's practice is not in this report's numbers
        self.assertEqual(sum(s['count'] for s in rp['skills']), 7)

    def test_client_scored_practice(self):
        self.assertEqual(sk.post_skill(self.c, 1, {'kind': 'dictation', 'score': 0.8, 'pack': PID})[1], 200)
        self.assertEqual(sk.post_skill(self.c, 1, {'kind': 'essay', 'score': 1})[1], 400)
        self.assertEqual(self.c.execute('SELECT skill, level FROM next_skill_events').fetchone()[:], ('listening', 'B2'))


class QARoundTests(LearnerModelTests):
    """Behaviour fixed after the QA round (walkthroughs at three levels and the production end-to-end run)."""

    def test_retried_request_returns_the_same_result_and_counts_once(self):
        reply = {'points': [{'point': '要点', 'covered': True}], 'used': [], 'fixes': [{'from': 'it make', 'to': 'it makes', 'why': '三单'}],
                 'comment': '好。', 'model': 'x'}
        body = {'pack': PID, 'text': 'The article says it make an opposite wave so the noise goes away quickly.', 'request_id': self.rid()}
        with ai(reply) as model:
            a = out.retell(self.c, 1, dict(body)); b = out.retell(self.c, 1, dict(body))
        self.assertEqual(model.call_count, 1); self.assertTrue(b[0].get('replayed'))
        self.assertEqual(a[0]['result'], b[0]['result'])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE kind='retell'").fetchone()[0], 1)
        card = self.c.execute("SELECT context FROM next_cards WHERE source='mistake'").fetchone()
        self.assertEqual(card['context'], body['text'])  # the sentence with the mistake

    def test_rewrite_retry_has_the_same_display_fields(self):
        reply = {'verdict': 'minor', 'summary': '好。', 'corrected': 'If I had left earlier, I would have caught it.', 'changes': [{'from': 'would catch', 'to': 'would have caught', 'why': '虚拟', 'node': 'subjunctive-past'}],
                 'versions': [{'label': '更自然', 'text': 'x', 'why': 'y'}], 'used_well': ['clause-adverb']}
        body = {'pack': PID, 'text': 'If I left earlier, I would catch it.', 'request_id': self.rid()}
        with ai(reply):
            a = nx.rewrite(self.c, 1, dict(body))[0]['result']; b = nx.rewrite(self.c, 1, dict(body))[0]['result']
        self.assertEqual(a, b); self.assertEqual(a['used_well'][0]['id'], 'clause-adverb'); self.assertTrue(a['changes'][0]['node_title'])

    def test_failed_call_gives_the_quota_back(self):
        import socket, chat_service
        with patch('chat_service.request_model', side_effect=socket.timeout('slow')):
            r, st = out.retell(self.c, 1, {'pack': PID, 'text': 'The headphones make an opposite sound wave to cancel the noise.', 'request_id': self.rid()})
        self.assertEqual(st, 504); self.assertNotIn('Gemini', r['error'])
        self.assertEqual(self.c.execute('SELECT COALESCE(SUM(count),0) FROM ai_usage WHERE user_id=1').fetchone()[0], 0)
        with ai({'nonsense': True}):  # Unusable output refunds the learner, independent of provider costs.
            r, st = out.retell(self.c, 1, {'pack': PID, 'text': 'The headphones make an opposite sound wave to cancel the noise.', 'request_id': self.rid()})
        self.assertEqual(st, 502)
        self.assertEqual(self.c.execute('SELECT COALESCE(SUM(count),0) FROM ai_usage WHERE user_id=1').fetchone()[0], 0)

    def test_deleted_card_history_is_unlinked(self):
        cid = nx.save_card(self.c, 1, {'text': 'devise'})[0]['card']['id']
        vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})
        nx.delete_card(self.c, 1, {'id': cid})
        self.assertEqual(self.c.execute('SELECT card FROM next_reviews WHERE user_id=1').fetchone()[0], -cid)
        new = nx.save_card(self.c, 1, {'text': 'contrive'})[0]['card']['id']  # SQLite may hand out the same id again
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_reviews WHERE card=?', (new,)).fetchone()[0], 0)

    def test_switching_books_replaces_unstudied_words(self):
        vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5, 'retention': 0.9}); vs.queue(self.c, 1)
        core = {r[0]: r[1] for r in self.c.execute("SELECT id, norm FROM next_cards WHERE source='book'")}
        self.assertNotIn('the', core.values())  # the everyday words of 基础词汇 are skipped
        vs.save_plan(self.c, 1, {'book': 'gre', 'daily_new': 5, 'retention': 0.9}); vs.queue(self.c, 1)
        now = {r[0]: r[1] for r in self.c.execute("SELECT id, norm FROM next_cards WHERE source='book'")}
        gre = {w for _, w in vs.book_words()['gre']}
        self.assertEqual(len(now), 5); self.assertTrue(set(now.values()) <= gre)  # the old book's unstudied words made way
        self.assertFalse({w for w in core.values() if w not in gre} & set(now.values()))

    def test_daily_plan_keeps_todays_article_and_counts_three_dictations(self):
        first = nx.home(self.c, 1)['today'][0]['id']
        for step in ('listen', 'read', 'check'):
            nx.mark(self.c, 1, first, step)
        for k in range(2):
            sk.log(self.c, 1, 'listening', 'dictation', 0.9, 'B2', first)
        path = nx.home(self.c, 1)['path']
        read = next(s for s in path['steps'] if s['key'] == 'read')
        self.assertTrue(read['done']); self.assertIn(first, read['href'])
        dic = next((s for s in path['steps'] if s['key'] == 'dictate'), None)
        if dic:
            self.assertFalse(dic['done'])
            sk.log(self.c, 1, 'listening', 'dictation', 0.9, 'B2', first)
            self.assertTrue(next(s for s in nx.home(self.c, 1)['path']['steps'] if s['key'] == 'dictate')['done'])

    def test_report_covers_seven_days(self):
        r = sk.report(self.c, 1)
        d = lambda s: datetime.date.fromisoformat(s)
        self.assertEqual((d(r['to']) - d(r['from'])).days, 6)

    def test_sounds_know_the_contrast_word(self):
        self.assertEqual(sounds.partner_of('think'), 'sink'); self.assertEqual(sounds.partner_of('Sink'), 'think')
        s = sounds.listing()['sets'][0]
        self.assertTrue(s['listen']); self.assertTrue(s['pairs'][0][0]['phonetic'].startswith('['))
        self.assertNotIn("'", nx.lookup('ticket')['phonetic'])  # one phonetic style: ˈ not '


class QARound2Tests(LearnerModelTests):
    """Second round: dictionary senses, roots in Chinese, a harder test band, the skip toggle, import topics."""

    def test_reviewed_senses_and_chinese_roots(self):
        self.assertTrue(nx.lookup('mean')['meaning'].startswith('v. 意思是'))
        self.assertIn('利益相关者', nx.lookup('stakeholder')['meaning'])
        r = vs.roots('abbreviate')
        self.assertTrue(r and all(not any(ch.isdigit() for ch in x['part']) for x in r))
        self.assertTrue(any('一' <= ch <= '鿿' for ch in r[0]['meaning'])); self.assertIn(r[0]['kind'], ('动词后缀', '前缀', '词根'))

    def test_vocabulary_test_reaches_past_twenty_thousand(self):
        items = vs.test_items(7)['items']
        deep = set(vs.beyond_words())
        self.assertGreaterEqual(sum(w in deep for w in items), 6)
        answers = {w: w not in vs.PSEUDO for w in items}  # knows every real word, rejects the made-up ones
        vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5, 'retention': 0.9})
        r = vs.score_test(self.c, 1, {'answers': answers})[0]
        self.assertTrue(r['ceiling']); self.assertEqual(r['suggest'], 'gre')
        self.assertGreater(r['estimate'], sum(len(vs.book_words()[k]) for k in vs.BOOKS))  # past the old cap of the frequency books
        self.assertIn('beyond', r['bands'])
        # skipping known words can be switched off and on again
        vs.save_plan(self.c, 1, {'book': 'ielts', 'daily_new': 10, 'retention': 0.9, 'skip_known': False})
        self.assertEqual(vs.plan(self.c, 1)['skip_rank'], 0)
        vs.save_plan(self.c, 1, {'book': 'ielts', 'daily_new': 10, 'retention': 0.9, 'skip_known': True})
        self.assertEqual(vs.plan(self.c, 1)['skip_rank'], vs.plan(self.c, 1)['test_skip']); self.assertGreater(vs.plan(self.c, 1)['skip_rank'], 0)

    def test_import_topic_is_guessed_or_chosen(self):
        work = ('Our team meeting with the client moved to Monday. The manager said the project deadline is Friday, so every colleague '
                'must send an email update today. The company wants the customer to see progress before the next business review.')
        self.assertEqual(imp.save(self.c, 1, {'title': 'Work', 'text': work})[1], 200)
        self.assertEqual(json.loads(self.c.execute("SELECT content FROM lab_packs WHERE origin='import'").fetchone()[0])['theme'], 'work')
        self.assertEqual(imp.guess_theme(ARTICLE), 'science')
        pid = imp.save(self.c, 1, {'title': 'Birds', 'text': ARTICLE, 'theme': 'culture'})[0]['id']
        self.assertEqual(json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (pid,)).fetchone()[0])['theme'], 'culture')

    def test_greetings_inflections_and_typos_are_not_above_level(self):
        text = ('Hi Anna, hello again. I felt reluctant to use the toilet on the train because it was so inconvinient. '
                'We said goodbye at the station and I thought about it all the way home. Bye for now, see you on Monday.')
        pid = imp.save(self.c, 1, {'title': 'Train', 'text': text})[0]['id']
        nx.save_profile(self.c, 1, {'level': 'A2', 'goal': 'exam', 'themes': ['science'], 'minutes': 15})
        hard = nx.material(self.c, 1, pid)[0]['hard']
        for w in ('hi', 'hello', 'felt', 'toilet', 'goodbye', 'bye', 'thought', 'inconvinient'):
            self.assertNotIn(w, hard)
        self.assertIn('reluctant', hard)  # a word that is above A2 still is
        self.assertEqual(nx.easiest_rank('felt'), nx.easiest_rank('feel'))

    def test_beginner_hard_words_and_stable_picks(self):
        self.assertNotIn('forty', nx.material(self.c, None, PID, 'A2')[0]['hard'])
        guest = nx.home(self.c, None, 'B2', ['science'])['today'][0]['id']
        # same level and topics: signing in keeps today's pick, unless the learner's 学习目的 put another text first (learner 1
        # prepares for an exam in 15 minutes a day: some days a text of an exam's kind goes first, with that reason). Which day
        # it is decides that, so the test says what may differ and not which text comes first.
        mine = nx.home(self.c, 1)['today']
        if mine[0]['id'] != guest:
            self.assertEqual(mine[0]['reasons'][:1], [nx.GOAL_REASON['exam']])
            self.assertIn(guest, [x['id'] for x in mine])


@unittest.skipUnless(shutil.which('node'), 'requires Node.js')
class TranslationSourceUI(unittest.TestCase):
    def test_retry_and_late_response(self):
        src = (Path(__file__).resolve().parents[1] / 'public/src/next/24-study-output.js').read_text(encoding='utf-8')
        start = src.index('async function loadSource(')
        loader = src[start:src.index('function render()', start)]
        script = """
const assert = require('assert').strict;
const id = 'pack', variant = {variant_level: 'B1'}, esc = s => s, zhEn = (zh, en) => en, enLookup = () => null;
const calls = [], sameRid = () => String(calls.length);
const api = (path, body) => new Promise((resolve, reject) => calls.push({body, resolve, reject}));
const retry = {}, source = {isConnected: true, querySelector: () => retry}, button = {};
""" + loader + """
(async () => {
  let wait = loadSource(source, button, 2);
  assert.equal(button.disabled, true);
  calls[0].reject(new Error('offline'));
  await wait;
  assert.equal(button.disabled, true);
  assert.ok(source.innerHTML.includes('Retry'));
  wait = retry.onclick();
  calls[1].resolve({zh:'   '});
  await wait;
  assert.equal(button.disabled, true);
  wait = retry.onclick();
  calls[2].resolve({zh:'原句'});
  await wait;
  assert.equal(source.textContent, '原句');
  assert.equal(button.disabled, false);
  assert.ok(calls.every(c => c.body.i === 2 && c.body.variant_level === 'B1'));
  wait = loadSource(source, button, 3);
  source.isConnected = false;
  calls[3].resolve({zh:'迟到的答复'});
  await wait;
  assert.equal(button.disabled, true);
  assert.notEqual(source.textContent, '迟到的答复');
})().catch(e => {console.error(e); process.exitCode = 1;});
"""
        result = subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
