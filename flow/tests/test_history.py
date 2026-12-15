"""练习记录 (history_service): the records are made by the practice code itself (a model stands in), then read back,
paged, and deleted, for the learner's own rows only."""
import json, os, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, skills_service as sk, history_service as hs, output_service as out

T0 = time.time() - 3 * 86400
END = {'summary': '说得清楚，点单顺利。', 'good': ['Could I have a latte, please?'],
       'fixes': [{'from': 'big one', 'to': 'a large one', 'why': '点大杯说 a large one', 'node': None}],
       'expressions': [{'text': 'Is it for here or to go?', 'meaning': '在这儿喝还是带走？'}], 'score': 0.78}


def fake(messages, audio=None, grounding=False):
    system, user = messages[0]['content'], messages[-1]['content']
    if '对话结束' in user:
        return json.dumps(fake.end), 'stop'
    if '开始对话' in user:
        return json.dumps({'scene': '你走进咖啡店。', 'role': '店员', 'reply': 'Hi! What can I get you?'}), 'stop'
    if '考官问了一个问题' in system:
        return json.dumps({'better': None, 'note': '流利'}), 'stop'
    if '雅思口语 Part 1 · 话题' in user:
        return json.dumps({'bands': {'fc': 6, 'lr': 6, 'gra': 6, 'p': None}, 'notes': {}, 'summary': '回答直接。',
                           'fixes': [{'from': 'I am study', 'to': 'I am studying', 'why': '进行时'}], 'model': 'I study law.', 'model_q': 1}), 'stop'
    if '"points"' in user or 'points' in system:
        return json.dumps({'points': [{'point': '主角', 'covered': True}, {'point': '结局', 'covered': False}], 'used': [],
                           'fixes': [{'from': 'he goed', 'to': 'he went', 'why': '过去式'}], 'comment': '要点讲到一半。', 'model': ''}), 'stop'
    return json.dumps({'reply': 'Sure. Anything else?', 'correction': None, 'hint': ''}), 'stop'


fake.end = END
REWRITE = {'verdict': 'minor', 'summary': '意思清楚，时态需要统一。', 'corrected': 'If I had left earlier, I would have caught the bus.',
           'changes': [{'from': 'would catch', 'to': 'would have caught', 'why': '与过去事实相反要用 would have done'}],
           'versions': [{'label': '更自然', 'text': 'Had I left earlier, I would have made the bus.', 'why': '倒装更紧凑'}],
           'keep': {'text': 'make the bus', 'meaning': '赶上公交'}}


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'h.db'); self.p.start()
        self.env = patch.dict(os.environ, {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
                                           'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0'}); self.env.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other'):
            self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'daily', 'themes': [], 'minutes': 30})
        self.model = patch('chat_service.request_model', fake); self.model.start()
        fake.end = END

    def tearDown(self):
        self.model.stop(); self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def at(self, rid, t):
        self.assertEqual(self.c.execute('UPDATE lab_jobs SET created=? WHERE request_id=?', (t, rid)).rowcount, 1); self.c.commit()

    def say(self, rid, hist, text=None, end=False, t=None, uid=1, sid='cafe-order'):
        data = {'scenario': sid, 'history': hist, 'request_id': rid, **({'text': text} if text else {}), **({'end': True} if end else {})}
        r, code = out.dialog(self.c, uid, data)
        self.assertEqual(code, 200, r)
        if t is not None:
            self.at(rid, t)
        return r

    def cafe(self, uid=1, start=T0, tag='a'):
        """One scene dialog: the opening, two lines, the end."""
        hist = [{'role': 'ai', 'text': 'Hi! What can I get you?'}]
        self.say('hist-open-000' + tag, [], t=start if not self.c.execute('SELECT 1 FROM next_dialog_openers').fetchone() else None, uid=uid)
        self.say('hist-turn-001' + tag, hist, 'I want a latte, big one.', t=start + 60, uid=uid)
        hist += [{'role': 'me', 'text': 'I want a latte, big one.'}, {'role': 'ai', 'text': 'Sure. Anything else?'}]
        self.say('hist-turn-002' + tag, hist, 'For here please.', t=start + 120, uid=uid)
        hist += [{'role': 'me', 'text': 'For here please.'}, {'role': 'ai', 'text': 'Sure. Anything else?'}]
        self.say('hist-end-0000' + tag, hist, end=True, t=start + 200, uid=uid)

    def items(self, uid=1, **q):
        body, code = hs.listing(self.c, uid, {k: [str(v)] for k, v in q.items()})
        self.assertEqual(code, 200, body)
        return body

    def test_a_dialog_is_one_record_with_its_rounds_and_a_second_go_is_round_2(self):
        self.cafe()
        hist = [{'role': 'ai', 'text': 'Hi! What can I get you?'}]
        self.say('hist-turn-stray', hist, 'Hello there.', t=T0 + 3000)  # left without an end, well before the next go
        fake.end = {**END, 'fixes': [], 'expressions': []}
        self.say('hist-turn-003b', hist, 'A tea, please.', t=T0 + 5000)  # the opening is kept for everyone now: no row
        self.say('hist-end-0000b', hist + [{'role': 'me', 'text': 'A tea, please.'}, {'role': 'ai', 'text': 'Sure.'}], end=True, t=T0 + 5100)
        body = self.items()
        self.assertEqual((body['total'], body['more'], body['last']), (2, False, int(T0 + 5100)))
        new, old = body['items']
        self.assertEqual((new['kind'], new['type'], new['label'], new['title'], new['round']), ('dialog', 'speaking', '口语情景', '在咖啡店点单', 2))
        self.assertEqual((old['score'], old['note'], old['round']), ('78 分', '说了 2 句 · 改了 1 处', 1))
        self.assertEqual(new['note'], '说了 1 句 · 没有要改的')
        self.assertEqual(old['day'], time.strftime('%Y-%m-%d', time.gmtime(T0 + 200 + 8 * 3600)))
        d, code = hs.one(self.c, 1, old['id'])
        self.assertEqual(code, 200)
        self.assertEqual(d['said'], ['I want a latte, big one.', 'For here please.'])
        self.assertEqual((d['fixes'], d['saved'], d['minutes'], d['again'], d['lang']), ({'total': 1, 'kept': 1, 'each': ['kept']}, [], 4, '#/speak/cafe-order', 'zh'))
        self.assertEqual(d['result']['summary'], END['summary'])
        self.assertEqual(nx.save_card(self.c, 1, {'text': 'Is it for here or to go?', 'meaning': '在这儿喝还是带走？'})[1], 200)
        self.assertEqual(hs.one(self.c, 1, old['id'])[0]['saved'], ['Is it for here or to go?'])
        self.assertEqual(hs.one(self.c, 1, new['id'])[0]['said'], ['A tea, please.'])
        with patch('ui_lang.lang', return_value='en'):  # 全英文界面: the words the server writes come in English
            en = self.items()['items'][1]
            refused = [hs.one(self.c, 1, 'j999999')[0], hs.listing(self.c, 1, {'type': 'nope'})[0], hs.delete(self.c, 1, {'id': new['id']})[0],
                       hs.delete(self.c, 1, {'id': 'x1', 'mistakes': False})[0], hs.keep(self.c, 1, {'id': new['id'], 'i': 99})[0]]
        self.assertEqual([x['error'] for x in refused], ['This record does not exist', 'That filter is not valid', 'Choose whether the mistakes go too',
                                                         'Test and exam results are not deleted here', 'This one cannot be added to the mistake log'])  # a refusal too
        self.assertEqual((en['label'], en['title'], en['score'], en['note']), ('Speaking scene', 'Ordering at a café', '78/100', '2 lines · 1 fix'))

    def test_a_card_finds_the_record_it_came_from(self):
        self.cafe()
        item = self.items()['items'][0]
        self.assertEqual(hs.origin(self.c, 1, 'hist-end-0000a'), {'id': item['id'], 'label': '口语情景', 'title': '在咖啡店点单', 'at': item['at']})
        for uid, rid in ((2, 'hist-end-0000a'), (1, 'hist-turn-001a'), (1, ''), (1, None)):
            self.assertIsNone(hs.origin(self.c, uid, rid), (uid, rid))  # not yours, a round, none

    def test_an_old_card_without_a_request_id_finds_its_record_by_its_text(self):
        self.cafe(start=time.time() - 300)  # the card is made just after the end (now); the end row says when it was asked
        item = self.items()['items'][0]
        want = {'id': item['id'], 'label': '口语情景', 'title': '在咖啡店点单', 'at': item['at']}
        made = self.c.execute("SELECT * FROM next_cards WHERE source='mistake'").fetchone()
        self.assertEqual(json.loads(made['extra']).get('rid'), 'hist-end-0000a')  # a new card keeps the end's request id (B2, #531)
        self.assertEqual(hs.source_of(self.c, 1, made), want)
        self.c.execute("UPDATE next_cards SET extra=json_remove(extra, '$.rid')"); self.c.commit()  # a card from before that
        card = self.c.execute("SELECT * FROM next_cards WHERE source='mistake'").fetchone()
        self.assertNotIn('rid', json.loads(card['extra']))
        self.assertEqual(hs.source_of(self.c, 1, card), want)
        self.assertEqual(hs.source_of(self.c, 1, {**dict(card), 'extra': json.dumps({'rid': 'hist-end-0000a'})}), hs.origin(self.c, 1, 'hist-end-0000a'))
        self.assertIsNone(hs.source_of(self.c, 2, card))
        self.assertIsNone(hs.source_of(self.c, 1, {**dict(card), 'norm': 'fix:something else'}))
        self.assertIsNone(hs.source_of(self.c, 1, {**dict(card), 'created': card['created'] + 3600}))
        self.assertIsNone(hs.source_of(self.c, 1, {**dict(card), 'source': 'word'}))
        hs.delete(self.c, 1, {'id': item['id'], 'mistakes': False})
        self.assertIsNone(hs.source_of(self.c, 1, card))  # the record is gone; the card stays

    def test_only_your_own_records_and_ids_from_elsewhere_are_not_found(self):
        self.cafe()
        rid = self.items()['items'][0]['id']
        self.assertEqual(self.items(uid=2)['total'], 0)
        self.assertEqual(hs.one(self.c, 2, rid)[1], 404)
        self.assertEqual(hs.delete(self.c, 2, {'id': rid, 'mistakes': True})[1], 404)
        turn = self.c.execute("SELECT id FROM lab_jobs WHERE request_id='hist-turn-001a'").fetchone()['id']
        for bad in ('j%d' % turn, 'j999999', 'zzz', '', 'j1; DROP'):
            self.assertEqual(hs.one(self.c, 1, bad)[1], 404, bad)  # a round is not a record of its own
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs').fetchone()[0], 4)

    def test_delete_needs_the_mistakes_choice_and_takes_the_rounds_and_its_mistakes(self):
        self.cafe()
        rid = self.items()['items'][0]['id']
        self.assertEqual(nx.save_card(self.c, 1, {'text': 'Is it for here or to go?'})[1], 200)
        events = self.c.execute('SELECT COUNT(*) FROM next_skill_events').fetchone()[0]
        job = int(rid[1:])
        self.c.execute('INSERT INTO feedback_disputes VALUES(1,?,?,?)', (job, '我觉得没错', time.time()))
        self.c.execute("INSERT INTO teaching_corrections(user_id,kind,ref,original,correction,created) VALUES(1,'feedback',?,'{}','我觉得没错',?)", (job, time.time()))
        self.c.commit()
        for data in ({'id': rid}, {'id': rid, 'mistakes': 'yes'}, {'id': rid, 'mistakes': 1}):
            self.assertEqual(hs.delete(self.c, 1, data)[1], 400, data)
        self.assertEqual(hs.delete(self.c, 1, {'id': rid, 'mistakes': True}), ({'ok': True, 'mistakes': 1}, 200))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs').fetchone()[0], 0)  # the end, both lines and the opening
        self.assertEqual([self.c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('feedback_disputes', 'teaching_corrections')], [0, 0])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE source='mistake'").fetchone()[0], 0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE source!='mistake'").fetchone()[0], 1)  # 收藏 stays
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_skill_events').fetchone()[0], events)  # the scores stay
        self.assertEqual(hs.delete(self.c, 1, {'id': rid, 'mistakes': True})[1], 404)

    def test_keeping_the_mistakes_keeps_the_card(self):
        self.cafe()
        rid = self.items()['items'][0]['id']
        self.assertEqual(hs.delete(self.c, 1, {'id': rid, 'mistakes': False}), ({'ok': True, 'mistakes': 0}, 200))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE source='mistake'").fetchone()[0], 1)

    def test_ielts_part1_is_its_feedback_with_the_answers_before_it(self):
        ie = __import__('ielts_speaking')
        for i, (rid, text) in enumerate((('hist-ie-ans-001', 'I am study law.'), ('hist-ie-ans-002', 'Yes, I like it a lot.'))):
            r, code = ie.post(self.c, 1, {'step': 'answer', 'topic': 'study-work', 'q': i, 'text': text, 'request_id': rid})
            self.assertEqual(code, 200, r); self.at(rid, T0 + 30 * i)
        r, code = ie.post(self.c, 1, {'step': 'part1', 'topic': 'study-work', 'request_id': 'hist-ie-feedback',
                                      'answers': [{'q': 0, 'text': 'I am study law.'}, {'q': 1, 'text': 'Yes, I like it a lot.'}]})
        self.assertEqual(code, 200, r); self.at('hist-ie-feedback', T0 + 90)
        item = self.items(type='speaking')['items'][0]
        self.assertEqual((item['kind'], item['label'], item['title'], item['score'], item['note']),
                         ('ielts', '雅思口语练习', 'Part 1 · 学习还是工作', '样本不够，不估', '答了 2 题 · 改了 1 处'))  # nine words said
        d = hs.one(self.c, 1, item['id'])[0]
        self.assertEqual((d['score'], d['result']['thin']), ('样本不够，不估', 'short'))
        # the estimate is a range, never one number: as the page gave it; a record from before the ranges, from its band
        job = self.c.execute("SELECT id, result FROM lab_jobs WHERE request_id='hist-ie-feedback'").fetchone()
        kept = json.loads(job['result'])
        for change, score, en in (({'thin': '', 'range': [6.0, 6.5]}, 'AI 估计 6.0–6.5', 'AI estimate 6.0–6.5'),
                                  ({'thin': '', 'range': None, 'overall': 6.6}, 'AI 估计 6.5–7.0', 'AI estimate 6.5–7.0'),
                                  ({'thin': '', 'range': None, 'overall': None}, '', '')):
            r = {**kept, **change}
            if change['range'] is None:
                del r['thin'], r['range']  # as it was kept before the ranges
            self.c.execute('UPDATE lab_jobs SET result=? WHERE id=?', (json.dumps(r), job['id']))
            self.assertEqual(self.items(type='speaking')['items'][0]['score'], score)
            self.assertEqual(hs.one(self.c, 1, item['id'])[0]['score'], score)
            with patch('ui_lang.lang', return_value='en'):
                self.assertEqual(self.items(type='speaking')['items'][0]['score'], en)
        self.c.execute('UPDATE lab_jobs SET result=? WHERE id=?', (json.dumps(kept), job['id']))
        self.assertEqual((d['said'], d['again'], d['fixes']), (['I am study law.', 'Yes, I like it a lot.'], '#/speak/ielts/p1-study-work', {'total': 1, 'kept': 1, 'each': ['kept']}))
        self.assertEqual(hs.delete(self.c, 1, {'id': item['id'], 'mistakes': False})[0]['ok'], True)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs').fetchone()[0], 0)

    def test_retell_and_rewrite_read_back_as_the_page_showed_them(self):
        pid = nx.home(self.c, 1, 'B1')['today'][0]['id']
        r, code = out.retell(self.c, 1, {'pack': pid, 'text': 'The man goes home and he goed to sleep early that night.', 'request_id': 'hist-retell-0001'})
        self.assertEqual(code, 200, r)
        with patch('chat_service.request_model', return_value=(json.dumps(REWRITE), 'stop')):
            self.assertEqual(nx.rewrite(self.c, 1, {'pack': pid, 'text': 'If I left earlier I would catch the bus.', 'request_id': 'hist-rewrite-001'})[1], 200)
        self.assertEqual(nx.save_card(self.c, 1, {'text': 'make the bus'})[1], 200)
        rw, rt = self.items(type='writing')['items']
        self.assertEqual((rt['kind'], rt['label'], rt['score'], rt['note']), ('retell', '复述', '%d 分' % round(r['result']['score'] * 100), '讲到 1/2 个要点 · 改了 1 处'))
        self.assertEqual((rw['kind'], rw['label'], rw['score'], rw['note']), ('rewrite', '仿写', '小改', '改了 1 处'))
        self.assertEqual(hs.one(self.c, 1, rt['id'])[0]['result']['score'], r['result']['score'])
        d = hs.one(self.c, 1, rw['id'])[0]
        self.assertEqual((d['saved'], d['again'], d['said']), (['make the bus'], '#/m/%s/output' % pid, None))
        self.assertEqual(hs.one(self.c, 1, rt['id'])[0]['again'], '#/m/%s/output/retell' % pid)
        self.assertEqual(self.items(type='speaking')['total'], 0)  # a typed retelling is writing

    def test_rewrite_rolls_back_before_retry_and_replay(self):
        pid = nx.home(self.c, 1, 'B1')['today'][0]['id']
        data = {'pack': pid, 'text': 'If I left earlier I would catch the bus.', 'request_id': 'hist-rewrite-atomic1'}
        with patch('chat_service.request_model', return_value=(json.dumps(REWRITE), 'stop')) as model:
            with patch.object(nx, 'mark', side_effect=RuntimeError('write interrupted')):
                self.assertEqual(nx.rewrite(self.c, 1, data)[1], 502)
            self.assertEqual(tuple(self.c.execute("SELECT status, answer FROM lab_jobs WHERE request_id=?", (data['request_id'],)).fetchone()), ('failed', None))
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE kind='rewrite'").fetchone()[0], 0)
            self.assertEqual(self.c.execute("SELECT COALESCE(SUM(count),0) FROM ai_usage WHERE user_id=1").fetchone()[0], 0)
            saved, status = nx.rewrite(self.c, 1, data)
            self.assertEqual(status, 200, saved)
            with patch.object(nx, 'mark', side_effect=AssertionError('a replay is not new practice')):
                replay, status = nx.rewrite(self.c, 1, data)
            self.assertEqual((status, replay['replayed'], replay['result'], model.call_count), (200, True, saved['result'], 2))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE kind='rewrite'").fetchone()[0], 1)
        self.assertEqual(self.c.execute("SELECT SUM(count) FROM ai_usage WHERE user_id=1").fetchone()[0], 1)

    def test_shadow_rolls_back_the_score_if_a_mistake_cannot_be_saved(self):
        pid = nx.home(self.c, 1, 'B1')['today'][0]['id']
        sentence = nx.sentences(json.loads(nx._pack_row(self.c, 1, pid)['content'])['body'])[0]
        missed = nx._words(sentence)[-1]
        reply = {'transcript': 'xyzzy', 'tip': '再慢一点', 'fluency': 'ok', 'accuracy': 80, 'fluency_score': 76, 'sounds': [],
                 'issues': [{'word': missed, 'note': '没读出来'}]}
        data = {'pack': pid, 'i': 0, 'audio': {'mime_type': 'audio/webm', 'data': 'eA=='}, 'request_id': 'hist-shadow-atomic1'}
        with patch('lab_service.audio_enabled', return_value=True), patch('audio_validation.validate_audio', return_value=b'x' * 2000), \
                patch.dict(os.environ, {'FLOW_AI_AUDIO': '1'}), patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')) as model:
            with patch.object(sk, 'add_mistake', side_effect=RuntimeError('write interrupted')):
                self.assertEqual(nx.shadow(self.c, 1, data)[1], 502)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE kind LIKE 'shadow%'").fetchone()[0], 0)
            saved, status = nx.shadow(self.c, 1, data)
            self.assertEqual(status, 200, saved)
            replay, status = nx.shadow(self.c, 1, data)
            self.assertEqual((status, replay['replayed'], replay['result'], model.call_count), (200, True, saved['result'], 2))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE kind='shadow'").fetchone()[0], 1)
        self.assertEqual(self.c.execute("SELECT SUM(count) FROM ai_usage WHERE user_id=1").fetchone()[0], 1)

    def test_what_the_learner_typed_is_kept_with_the_result_and_goes_with_it(self):  # 二期, the owner 2026-12-01
        pid = nx.home(self.c, 1, 'B1')['today'][0]['id']
        retold = 'The man goes home and he goed to sleep early that night.'
        self.assertEqual(out.retell(self.c, 1, {'pack': pid, 'text': retold, 'request_id': 'hist-ans-retell1'})[1], 200)
        with patch('chat_service.request_model', return_value=(json.dumps(REWRITE), 'stop')):
            self.assertEqual(nx.rewrite(self.c, 1, {'pack': pid, 'text': 'If I left earlier I would catch the bus.', 'request_id': 'hist-ans-rewrite1'})[1], 200)
        essay = ' '.join(['I like reading books in the evening because it helps me relax.'] * 5)
        marked = {'scores': {'content': 4, 'organization': 4, 'accuracy': 3, 'range': 3}, 'level': 'B1', 'comment': '清楚。',
                  'paragraphs': [], 'fixes': [], 'better': [], 'model': ''}
        with patch('chat_service.request_model', return_value=(json.dumps(marked), 'stop')):
            r, code = out.essay(self.c, 1, {'pack': pid, 'text': essay, 'request_id': 'hist-ans-essay01'})
        self.assertEqual(code, 200, r)
        self.cafe(start=T0)  # spoken: nothing typed to keep
        got = {x['kind']: hs.one(self.c, 1, x['id'])[0]['answer'] for x in self.items()['items']}
        self.assertEqual(got, {'retell': retold, 'rewrite': 'If I left earlier I would catch the bus.', 'essay': essay, 'dialog': None})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs WHERE answer IS NOT NULL').fetchone()[0], 3)
        rid = next(x['id'] for x in self.items()['items'] if x['kind'] == 'essay')
        self.assertEqual(hs.one(self.c, 2, rid)[1], 404)
        import account_data
        rows = json.loads(account_data.records(self.c, {'id': 1}).decode('utf-8'))['tables']['lab_jobs']
        self.assertIn(essay, [x.get('answer') for x in rows])  # the export has it
        hs.delete(self.c, 1, {'id': rid, 'mistakes': False})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs WHERE answer=?', (essay,)).fetchone()[0], 0)
        hs.keep_answer(self.c, 1, 'hist-end-0000a', 'not a typed practice')  # a dialog's row never takes one
        self.assertIsNone(self.c.execute("SELECT answer FROM lab_jobs WHERE request_id='hist-end-0000a'").fetchone()[0])

    def shadow(self, pid, i, heard, rid, t, missed_note=None):
        import lab_service
        reply = {'transcript': heard, 'tip': '再慢一点', 'fluency': 'ok', 'accuracy': 80, 'fluency_score': 76, 'sounds': [],
                 'issues': [{'word': missed_note, 'note': '没读出来'}] if missed_note else []}
        with patch.object(lab_service, 'audio_enabled', return_value=True), patch('audio_validation.validate_audio', return_value=b'x' * 2000), \
                patch.dict(os.environ, {'FLOW_AI_AUDIO': '1'}), patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            r, code = nx.shadow(self.c, 1, {'pack': pid, 'i': i, 'audio': {'mime_type': 'audio/webm', 'data': 'eA=='}, 'request_id': rid})
        self.assertEqual(code, 200, r)
        self.at(rid, t)
        return r['result']

    def test_shadow_revisions_replay_history_and_expiry(self):
        import ai_quota
        c = self.c
        pid = nx.home(c, 1, 'B1')['today'][0]['id']
        pack = json.loads(nx._pack_row(c, 1, pid)['content'])
        pack.update(cefr='B2', body='I live in Paris. We leave tomorrow.')
        c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(pack), pid))
        c.execute("INSERT INTO next_variants VALUES(?, 'B1', ?, '[]', ?)",
                  (pid, 'I live in France. We take the train. We leave on Friday.', time.time()))
        c.commit()
        m = nx.material(c, 1, pid)[0]
        original = dict(pack=pid, i=1, audio={'mime_type': 'audio/webm', 'data': 'eA=='},
                        request_id='shadow-original-01', shadow_version=m['shadow_version'])
        rewrite = dict(original, variant_level='B1', shadow_version=m['variant']['shadow_version'], request_id='shadow-rewrite-01')
        third = dict(rewrite, i=2, request_id='shadow-rewrite-02')
        before = ai_quota.used(c, 1)
        with patch('lab_service.audio_enabled', return_value=True), patch('audio_validation.validate_audio', return_value=b'x'*2000), \
                patch('next_service.local_pron', return_value=None) as local, \
                patch('chat_service.request_model', return_value=(json.dumps({'transcript': 'We take the train.'}), 'stop')) as model:
            for data, sentence in [(rewrite, 'We take the train.'), (original, 'We leave tomorrow.'), (third, 'We leave on Friday.')]:
                out, code = nx.shadow(c, 1, data)
                self.assertEqual(code, 200, out)
                self.assertEqual(out['result']['sentence'], sentence)
                self.assertEqual(local.call_args.args[1], sentence)
                self.assertIn(sentence, str(model.call_args))
            for data in (original, rewrite, third):
                self.assertTrue(nx.shadow(c, 1, data)[0]['replayed'])
            self.assertEqual(nx.shadow(c, 1, dict(original, request_id=rewrite['request_id']))[1], 409)
            self.assertEqual(nx.shadow(c, 1, dict(original, i=2))[1], 400)
            for bad in (dict(rewrite, variant_level='A1'), dict(rewrite, shadow_version=m['shadow_version']),
                        {k: v for k, v in original.items() if k != 'shadow_version'}):
                self.assertEqual(nx.shadow(c, 1, bad)[1], 409)
            c.execute('UPDATE lab_packs SET owner=2 WHERE id=?', (pid,))
            self.assertEqual(nx.shadow(c, 1, rewrite)[1], 404)
            c.execute('UPDATE lab_packs SET owner=NULL WHERE id=?', (pid,))
            c.execute("UPDATE next_variants SET body='New sentence.' WHERE pack=?", (pid,))
            stale, status = nx.shadow(c, 1, dict(rewrite, request_id='shadow-expired-01'))
            self.assertEqual((status, stale['code']), (409, 'shadow_version'))
            c.execute('DELETE FROM next_variants WHERE pack=?', (pid,))
            self.assertEqual(nx.shadow(c, 1, rewrite)[1], 409)
            self.assertEqual((local.call_count, model.call_count, ai_quota.used(c, 1) - before), (3, 3, 3))
        self.assertEqual(self.items(kind='shadow', pack=pid)['total'], 2)
        for data, sentences in [(rewrite, ['We take the train.', 'We leave on Friday.']), (original, ['We leave tomorrow.'])]:
            group = self.items(kind='shadow', pack=pid, shadow_version=data['shadow_version'])
            self.assertEqual(group['total'], 1)
            rid = hs.record_id(c, 1, request_id=data['request_id'])
            self.assertEqual(group['items'][0]['id'], rid)
            self.assertEqual([x['sentence'] for x in hs.one(c, 1, rid)[0]['items']], sentences)
        self.assertEqual(hs.delete(c, 1, {'id': rid, 'mistakes': False})[1], 200)
        self.assertEqual(self.items(kind='shadow', pack=pid)['total'], 1)
        self.assertEqual(len(hs.one(c, 1, hs.record_id(c, 1, request_id=third['request_id']))[0]['items']), 2)

    def test_paragraphs_added_keep_the_old_version_number_working(self):
        """12-15: breaks were added to 452 of 570 texts (blank lines where there were spaces). The number a text had before
        names it still: an open page, a record, a 再练一次 link. A reworded text, a rewrite, a text with no breaks and the
        new number work as before."""
        c = self.c
        pid = nx.home(c, 1, 'B1')['today'][0]['id']
        pack = json.loads(nx._pack_row(c, 1, pid)['content'])
        flat = 'I live in Paris. We leave tomorrow.'
        pack.update(cefr='B2', body='I live in Paris.\n\nWe leave tomorrow.')
        c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(pack), pid))
        c.execute("INSERT INTO next_variants VALUES(?, 'B1', ?, '[]', ?)", (pid, 'I live in France. We leave on Friday.', time.time()))
        c.commit()
        m = nx.material(c, 1, pid)[0]
        old, new = nx._shadow_version(flat), nx._shadow_version(pack['body'])
        self.assertNotEqual(old, new)
        self.assertEqual((m['shadow_version'], m['shadow_alias']), (new, [old]))
        self.assertEqual((m['variant']['shadow_alias'], nx._shadow_versions('No breaks here.')), ([], (nx._shadow_version('No breaks here.'),)))
        data = lambda v, rid, **k: dict(pack=pid, i=1, audio={'mime_type': 'audio/webm', 'data': 'eA=='}, request_id=rid, shadow_version=v, **k)
        with patch('lab_service.audio_enabled', return_value=True), patch('audio_validation.validate_audio', return_value=b'x' * 2000), \
                patch('next_service.local_pron', return_value=None), \
                patch('chat_service.request_model', return_value=(json.dumps({'transcript': 'We leave tomorrow.'}), 'stop')):
            for v, rid in ((old, 'para-old-0001'), (new, 'para-new-0001')):  # an open old page and a new one
                out, code = nx.shadow(c, 1, data(v, rid))
                self.assertEqual((code, out['result']['sentence']), (200, 'We leave tomorrow.'), v)
            reworded = nx._shadow_version('I live in Rome. We leave tomorrow.')  # a changed word is a new version
            self.assertEqual(nx.shadow(c, 1, data(reworded, 'para-word-0001'))[1], 409)
            rewrite = data(m['variant']['shadow_version'], 'para-rewr-0001', variant_level='B1')
            self.assertEqual(nx.shadow(c, 1, rewrite)[1], 200)
            self.assertEqual(nx.shadow(c, 1, dict(rewrite, shadow_version=old, request_id='para-rewr-0002'))[1], 409)
        # the history of the text, asked by either number, holds what was made under each: one record for the day (test_a_day_read_under_both_...)
        self.assertEqual(self.items(kind='shadow', pack=pid, shadow_version=old)['total'],
                         self.items(kind='shadow', pack=pid, shadow_version=new)['total'])
        self.assertEqual(self.items(kind='shadow', pack=pid, shadow_version=old)['total'], 1)
        self.assertEqual(self.items(kind='shadow', pack=pid, shadow_version=reworded)['total'], 0)
        flat_pack = dict(pack, body=flat)  # a text that never had breaks: one number, as before
        c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(flat_pack), pid)); c.commit()
        m2 = nx.material(c, 1, pid)[0]
        self.assertEqual((m2['shadow_version'], m2['shadow_alias']), (old, []))

    def test_a_day_read_under_both_version_numbers_is_one_record(self):
        """After paragraph breaks were added (12-15) a text has two numbers. A day's 跟读 made under either or both is one
        record, read together, deleted together; another day is another record; a reworded text is not merged."""
        c = self.c
        today = nx.home(c, 1, 'B1')['today']
        pid, pid2 = today[0]['id'], today[1]['id']
        flat, broken = 'I live in Paris. We leave tomorrow.', 'I live in Paris.\n\nWe leave tomorrow.'

        def text(pack, body):
            p = json.loads(nx._pack_row(c, 1, pack)['content']); p.update(cefr='B2', body=body)
            c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(p), pack)); c.commit()

        text(pid, broken)
        old, new = nx._shadow_version(flat), nx._shadow_version(broken)
        day = T0 - (T0 + 8 * 3600) % 86400 + 3600  # 01:00 Beijing on T0's day

        def read(pack, version, rid, t, i=1):
            with patch('lab_service.audio_enabled', return_value=True), patch('audio_validation.validate_audio', return_value=b'x' * 2000), \
                    patch('next_service.local_pron', return_value=None), \
                    patch('chat_service.request_model', return_value=(json.dumps({'transcript': 'We leave tomorrow.'}), 'stop')):
                out, code = nx.shadow(c, 1, dict(pack=pack, i=i, audio={'mime_type': 'audio/webm', 'data': 'eA=='}, request_id=rid, shadow_version=version))
            self.assertEqual(code, 200, out)
            self.at(rid, t)

        read(pid, old, 'para-day1-old1', day + 60)  # a day with both numbers
        read(pid, new, 'para-day1-new1', day + 120)
        read(pid, old, 'para-day2-old1', day + 86400 + 60)  # a day with the old number only
        read(pid, new, 'para-day3-new1', day + 2 * 86400 + 60)  # a day with the new number only
        body = self.items(kind='shadow', pack=pid)
        self.assertEqual((body['total'], len(body['items'])), (3, 3))
        self.assertEqual(self.items(kind='shadow', pack=pid, shadow_version=old)['total'], 3)  # asked by either number
        self.assertEqual(self.items(kind='shadow', pack=pid, shadow_version=new)['total'], 3)
        self.assertEqual(len(self.items(kind='shadow', pack=pid, limit=2)['items']), 2)  # paging counts records
        both = next(x for x in body['items'] if x['day'] == time.strftime('%Y-%m-%d', time.gmtime(day + 8 * 3600)))
        d = hs.one(c, 1, both['id'])[0]
        self.assertEqual([(x['i'], x['tries']) for x in d['items']], [(1, 2)])  # the two readings together
        self.assertEqual(d['again'], '#/m/%s/listen' % pid)
        self.assertEqual(hs.delete(c, 1, {'id': both['id'], 'mistakes': False})[1], 200)
        left = [r[0] for r in c.execute("SELECT request_id FROM lab_jobs WHERE kind='next-shadow' ORDER BY id")]
        self.assertEqual(left, ['para-day2-old1', 'para-day3-new1'])
        self.assertEqual(self.items(kind='shadow', pack=pid)['total'], 2)
        # a reworded text is another text: its number is not the same one, so the day stays two records
        text(pid2, 'A cat sat.\n\nIt ran away.')
        v1 = nx._shadow_version('A cat sat.\n\nIt ran away.')
        read(pid2, v1, 'word-before-001', day + 60, i=0)
        text(pid2, 'A cat sat.\n\nIt ran home.')
        v2 = nx._shadow_version('A cat sat.\n\nIt ran home.')
        read(pid2, v2, 'word-after-0001', day + 120, i=0)
        self.assertEqual(self.items(kind='shadow', pack=pid2)['total'], 2)

    def test_the_record_query_picks_the_same_rows_as_the_look_back_per_row_it_replaced(self):
        """_rec(uid) finds each day's newest row of a text in one pass. Against the earlier text of the query (a look-back
        per row), on random mixed rows: every kind, two learners, a row with no text, rows that are not JSON or not
        complete, a day's end, a text under both of its numbers."""
        import random
        c = self.c
        pid = nx.home(c, 1, 'B1')['today'][0]['id']
        p = json.loads(nx._pack_row(c, 1, pid)['content']); p.update(body='I live in Paris.\n\nWe leave tomorrow.')
        c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(p), pid)); c.commit()
        vers = list(nx._shadow_versions(p['body'])) + [nx._shadow_version('Another text.'), '']
        old = lambda uid: (
            "(kind IN ('next-retell','next-essay','next-translate','next-rewrite','next-writing')"
            " OR (kind='next-dialog' AND " + hs._JSON % 'summary' + ")"
            " OR (kind='next-ielts' AND " + hs._JSON % 'criteria' + ")"
            + ''.join(" OR (kind='%s' AND %s AND id=(SELECT MAX(g.id) FROM lab_jobs g WHERE g.user_id=lab_jobs.user_id"
                      " AND g.kind='%s' AND g.pack=lab_jobs.pack AND g.status='complete' AND %s%s"
                      " AND date(g.created+28800,'unixepoch')=date(lab_jobs.created+28800,'unixepoch')))"
                      % (k, hs._daily('result', k), k, hs._daily('g.result', k),
                         ' AND shadow_rev(g.pack,' + hs._shadow_key('g.result') + ')=shadow_rev(lab_jobs.pack,' + hs._shadow_key('lab_jobs.result') + ')'
                         if k == 'next-shadow' else '') for k in hs.DAILY) + ")")
        rnd = random.Random(1215)
        kinds = ['next-retell', 'next-essay', 'next-dialog', 'next-ielts', 'next-shadow', 'next-shadow', 'next-shadow', 'next-say',
                 'next-two-check', 'next-two-check', 'next-translate']
        day = T0 - (T0 + 8 * 3600) % 86400  # 00:00 Beijing
        for n in range(400):
            k = rnd.choice(kinds)
            res = {'sentence': 's', 'text': 't', 'question': 'q', 'summary': 'x', 'criteria': {}}
            for f in list(res):
                if rnd.random() < 0.3:
                    del res[f]
            if rnd.random() < 0.15:
                res['heard_nothing'] = True
            res['shadow_version'] = rnd.choice(vers)
            body = json.dumps(res) if rnd.random() > 0.05 else 'not json'
            t = day + rnd.choice([0, 1, 3600, 86399, 86400 - 28800 - 1, 86400 - 28800, 2 * 86400]) + rnd.randrange(0, 5) * 7
            c.execute("INSERT INTO lab_jobs(user_id,request_id,kind,pack,skill,fingerprint,status,result,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (rnd.choice([1, 1, 2]), 'rand%05d' % n, k, rnd.choice([pid, pid, 'other-pack', None]), 'speaking', 'f',
                       'complete' if rnd.random() > 0.1 else 'failed', body, t, t))
        c.commit()
        hs._fns(c)
        for uid in (1, 2):
            sql = "SELECT id FROM lab_jobs WHERE user_id=? AND status='complete' AND "
            a = [r[0] for r in c.execute(sql + old(uid) + ' ORDER BY id', (uid,))]
            b = [r[0] for r in c.execute(sql + hs._rec(uid) + ' ORDER BY id', (uid,))]
            self.assertGreater(len(a), 50)
            self.assertEqual(b, a, uid)
            self.assertLess(len(a), c.execute("SELECT COUNT(*) FROM lab_jobs WHERE user_id=? AND status='complete'", (uid,)).fetchone()[0])

    def test_shadowing_is_one_record_per_text_and_day(self):  # step 4 (B9's step4.md)
        pid = nx.home(self.c, 1, 'B1')['today'][0]['id']
        import re
        clean = lambda x: re.sub(r'^(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?|[A-Z]):\s+', '', x)
        s0, s1 = (clean(x) for x in nx.sentences(json.loads(nx._pack_row(self.c, 1, pid)['content'])['body'])[:2])
        last1 = re.findall(r"[A-Za-z']+", s1)[-1]
        day = T0 - (T0 + 8 * 3600) % 86400 + 3600  # 01:00 Beijing on T0's day
        self.c.execute("INSERT INTO lab_jobs(user_id,request_id,kind,pack,skill,fingerprint,status,result,created,updated) "
                       "VALUES(1,'hist-sh-old0001','next-shadow',?,'speaking','f','complete',?,?,?)",
                       (pid, json.dumps({'transcript': 'x', 'accuracy': 70, 'issues': [], 'sounds': []}), day, day))  # from before #557
        self.c.commit()
        self.shadow(pid, 0, 'something else entirely', 'hist-sh-00000001', day + 60)
        self.shadow(pid, 1, s1[:s1.rindex(last1)], 'hist-sh-00000002', day + 120, missed_note=last1)  # only the last word: 12-10's ended in thumbs-up
        self.shadow(pid, 0, s0, 'hist-sh-00000003', day + 180)  # the same sentence again: the newer reading counts
        self.shadow(pid, 0, s0, 'hist-sh-00000004', day + 86400)  # the next day: another record
        body = self.items(type='speaking')
        self.assertEqual((body['total'], [x['kind'] for x in body['items']]), (2, ['shadow', 'shadow']))
        new, old = body['items']
        self.assertNotIn('items', old)
        self.assertEqual((old['label'], old['round'], old['note']), ('跟读', None, '读了 2 句 · 1 个词没读准'))
        self.assertTrue(old['score'].startswith('平均 '))
        self.assertEqual(new['note'], '读了 1 句 · 都读准了')
        d = hs.one(self.c, 1, old['id'])[0]
        self.assertEqual([(it['i'], it['tries'], it['missed']) for it in d['items']], [(0, 2, []), (1, 1, [last1.lower()])])
        self.assertEqual((d['items'][0]['sentence'], d['items'][0]['heard'], d['said'], d['minutes']), (s0, s0, None, 2))
        self.assertEqual(d['items'][1]['words'][-1], {'w': last1.lower(), 'ok': False})  # where the missed word is, not only which
        self.assertTrue(all(w['ok'] for w in d['items'][1]['words'][:-1]))
        self.assertEqual((d['fixes'], d['again']), ({'total': 1, 'kept': 1}, '#/m/%s/listen' % pid))
        self.assertEqual(self.items(kind='shadow', pack=pid, limit=1)['total'], 2)  # 「之前练过」 on the 跟读 page
        self.assertEqual(hs.delete(self.c, 1, {'id': old['id'], 'mistakes': True}), ({'ok': True, 'mistakes': 1}, 200))
        left = [r[0] for r in self.c.execute("SELECT request_id FROM lab_jobs WHERE kind='next-shadow' ORDER BY id")]
        self.assertEqual(left, ['hist-sh-old0001', 'hist-sh-00000004'])  # the day's three readings went; the old row is not a record
        self.assertEqual(self.items()['total'], 1)
        self.assertEqual(hs.delete_all(self.c, 1, {'mistakes': False}), ({'ok': True, 'records': 1, 'mistakes': 0}, 200))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind='next-shadow'").fetchone()[0], 0)

    def word(self, text, heard, rid, t):
        import lab_service
        with patch.object(lab_service, 'audio_enabled', return_value=True), patch('audio_validation.validate_audio', return_value=b'x' * 2000), \
                patch.dict(os.environ, {'FLOW_AI_AUDIO': '1'}), patch.object(out, 'say_judge', return_value='omni'), \
                patch('chat_service.hear_word', return_value=heard):
            r, code = out.say(self.c, 1, {'text': text, 'audio': {'mime_type': 'audio/webm', 'data': 'eA=='}, 'request_id': rid})
        self.assertEqual(code, 200, r)
        self.at(rid, t)
        return r['result']

    def test_word_sounds_are_one_record_per_day(self):  # step 4: 单词读音 (kind say, pack sounds)
        day = T0 - (T0 + 8 * 3600) % 86400 + 3600  # 01:00 Beijing on T0's day
        row = "INSERT INTO lab_jobs(user_id,request_id,kind,pack,skill,fingerprint,status,result,created,updated) VALUES(1,?,'next-say','sounds','speaking','f','complete',?,?,?)"
        self.c.execute(row, ('hist-say-old001', json.dumps({'heard': 'x', 'ok': True, 'note': '', 'tip': '', 'tentative': False}), day, day))  # from before #557
        self.c.commit()
        self.assertEqual(self.word('think', 'sink', 'hist-say-0000001', day + 60)['ok'], False)
        self.assertEqual(self.word('think', 'sink', 'hist-say-0000002', day + 120)['confirmed'], True)  # the second miss files the card
        self.word('sheep', 'sheep', 'hist-say-0000003', day + 180)
        self.assertEqual(self.word('thick', '', 'hist-say-0000004', day + 190)['tentative'], True)  # nothing heard: a reference
        self.c.execute(row, ('hist-say-0000005', json.dumps({'heard': 'pass', 'ok': False, 'note': '像 pass', 'tip': '', 'tentative': True, 'text': 'path'}),
                             day + 200, day + 200))  # not sure: not counted as a miss
        self.c.commit()
        self.word('sheep', 'sheep', 'hist-say-0000006', day + 86400)  # the next day: another record
        body = self.items(type='speaking')
        self.assertEqual((body['total'], [x['kind'] for x in body['items']]), (2, ['say', 'say']))
        new, old = body['items']
        self.assertNotIn('items', old)
        self.assertEqual((old['label'], old['title'], old['score'], old['round'], old['note']), ('单词读音', '4 个词', '', None, '1 个没读准'))
        self.assertEqual((new['title'], new['note']), ('1 个词', '都读准了'))
        d = hs.one(self.c, 1, old['id'])[0]
        self.assertEqual([(it['text'], it['ok'], it['tentative'], it['tries']) for it in d['items']],
                         [('think', False, False, 2), ('sheep', True, False, 1), ('thick', True, True, 1), ('path', False, True, 1)])
        self.assertEqual((d['items'][0]['heard'], d['items'][0]['at'], d['said'], d['minutes']), ('sink', int(day + 120), None, 3))
        self.assertTrue(d['items'][0]['tip'])
        self.assertEqual((d['fixes'], d['again']), ({'total': 1, 'kept': 1}, '#/sounds'))
        self.assertEqual(self.items(kind='say')['total'], 2)
        self.assertEqual(hs.delete(self.c, 1, {'id': old['id'], 'mistakes': True}), ({'ok': True, 'mistakes': 1}, 200))
        left = [r[0] for r in self.c.execute("SELECT request_id FROM lab_jobs WHERE kind='next-say' ORDER BY id")]
        self.assertEqual(left, ['hist-say-old001', 'hist-say-0000006'])  # the day's five went; the old row is not a record
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE source='mistake'").fetchone()[0], 0)
        self.assertEqual(hs.delete_all(self.c, 1, {'mistakes': False}), ({'ok': True, 'records': 1, 'mistakes': 0}, 200))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind='next-say'").fetchone()[0], 0)

    def test_two_lines_one_reply_is_one_record_per_text_and_day(self):  # step 4: 听两句答一句 (B1's #556 keeps the question)
        import two_lines as tl
        pid = nx.home(self.c, 1, 'B1')['today'][0]['id']
        day = T0 - (T0 + 8 * 3600) % 86400 + 3600  # 01:00 Beijing on T0's day
        q1 = {'question': 'When do you need some quiet in your day?', 'zh': '你一天里什么时候需要安静？'}
        q2 = {'question': 'Where do you like to read?', 'zh': '你喜欢在哪儿看书？'}
        good = {'met': 'met', 'note': '说清楚了在图书馆需要安静。', 'better': 'I need some quiet when I [[focus on]] my homework.', 'save': 'focus on'}
        rows = [('hist-two-old001', 'writing', tl.convert_check(good, False), day),  # from before #556: no question
                ('hist-two-000001', 'writing', {**tl.convert_check({**good, 'met': 'not_yet'}, False), **q1}, day + 60),
                ('hist-two-000002', 'writing', {**tl.convert_check(good, True), **q1}, day + 120),  # the same question again
                ('hist-two-000003', 'speaking', {**tl.convert_check(good, False), **q2}, day + 180),
                ('hist-two-000004', 'speaking', {**tl.convert_check({'nothing_heard': True}, False), **q2}, day + 200),  # 没听清
                ('hist-two-000005', 'writing', {**tl.convert_check(good, False), **q1}, day + 86400)]  # the next day
        for rid, skill, r, t in rows:
            self.c.execute("INSERT INTO lab_jobs(user_id,request_id,kind,pack,skill,fingerprint,status,result,created,updated) "
                           "VALUES(1,?,'next-two-check',?,?,'f','complete',?,?,?)", (rid, pid, skill, json.dumps(r, ensure_ascii=False), t, t))
        self.c.commit()
        nx.save_card(self.c, 1, {'text': 'focus on', 'meaning': '', 'context': '', 'pack': pid})
        body = self.items()
        self.assertEqual((body['total'], [x['kind'] for x in body['items']]), (2, ['two', 'two']))
        new, old = body['items']
        self.assertNotIn('items', old)
        self.assertEqual((old['label'], old['type'], old['score'], old['note'], old['round']), ('听两句答一句', 'speaking', '答到了 2 / 2', '', None))
        self.assertEqual((new['type'], new['score']), ('writing', '答到了 1 / 1'))  # spoken or typed: the newest answer
        self.assertTrue(old['title'])
        self.assertEqual((self.items(type='speaking')['total'], self.items(type='writing')['total'], self.items(kind='two', pack=pid)['total']), (1, 1, 2))
        d = hs.one(self.c, 1, old['id'])[0]
        self.assertEqual([(it['question'], it['question_zh'], it['met'], it['assisted'], it['tries']) for it in d['items']],
                         [(q1['question'], q1['zh'], 'met', True, 2), (q2['question'], q2['zh'], 'met', False, 1)])
        self.assertEqual((d['items'][0]['save'], d['items'][0]['better'], d['items'][0]['at']), ('focus on', good['better'], int(day + 120)))
        self.assertEqual((d['fixes'], d['saved'], d['said'], d['answer'], d['again']), ({'total': 0, 'kept': 0}, ['focus on'], None, None, '#/two/' + pid))
        self.assertEqual(hs.delete(self.c, 1, {'id': old['id'], 'mistakes': True}), ({'ok': True, 'mistakes': 0}, 200))
        left = [r[0] for r in self.c.execute("SELECT request_id FROM lab_jobs WHERE kind='next-two-check' ORDER BY id")]
        self.assertEqual(left, ['hist-two-old001', 'hist-two-000005'])  # the day's answers went, 没听清 too; the old row is not a record
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE text='focus on'").fetchone()[0], 1)  # 单词本 stays
        self.assertEqual(hs.delete_all(self.c, 1, {'mistakes': True}), ({'ok': True, 'records': 1, 'mistakes': 0}, 200))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind='next-two-check'").fetchone()[0], 0)

    def test_a_correction_is_done_again_and_the_tries_go_with_the_record(self):  # 改完马上再写、再说 (scenes/redo-api.md)
        import lab_service, chat_service
        self.assertEqual(len(hs.types()[0]['types']), 12)
        self.cafe()
        rid = self.items()['items'][0]['id']
        got, code = hs.redo_get(self.c, 1, {'id': [rid]})
        self.assertEqual((code, got['kind'], got['say'], got['done']), (200, 'dialog', True, []))
        self.assertEqual(got['items'], [{'i': 0, 'text': 'I want a latte, a large one.', 'from': 'big one', 'to': 'a large one'}])  # the learner's own line, corrected
        self.assertEqual(hs.redo_get(self.c, 2, {'id': [rid]})[1], 404)  # another learner's record
        self.assertEqual(hs.redo_get(self.c, 1, {'rid': ['hist-end-0000a']})[0]['id'], rid)  # right after the practice: its request id
        self.assertEqual(hs.redo_get(self.c, 1, {'rid': ['nope']})[1], 404)
        self.assertEqual(hs.redo_get(self.c, 2, {'rid': ['hist-end-0000a']})[1], 404)  # another learner's request id
        for bad in ({'id': rid, 'i': 1, 'how': 'say'}, {'id': rid, 'i': 0, 'how': 'sing'}, {'id': rid, 'i': True, 'how': 'say'},
                    {'id': rid, 'i': 0, 'how': 'say', 'ok': 'yes'}):
            self.assertEqual(hs.redo(self.c, 1, bad)[1], 400, bad)
        self.assertEqual(hs.redo(self.c, 1, {'id': rid, 'i': 0, 'how': 'say', 'ok': None}), ({'ok': True}, 200))  # heard by the learner
        self.assertEqual(hs.redo(self.c, 1, {'id': rid, 'i': 0, 'how': 'write', 'ok': False}), ({'ok': True}, 200))
        self.assertEqual(hs.redo(self.c, 1, {'id': rid, 'i': 0, 'how': 'write', 'ok': True}), ({'ok': True}, 200))  # the latest try counts
        self.assertEqual([(d['how'], d['ok']) for d in hs.redo_get(self.c, 1, {'id': [rid]})[0]['done']], [('say', None), ('write', True)])
        self.assertEqual(hs.resay(self.c, 1, {'id': rid, 'i': 0})[1], 400)  # no recording
        with patch.object(lab_service, 'audio_enabled', return_value=True), patch('audio_validation.validate_audio', return_value=b'x' * 2000), \
                patch.object(chat_service, 'write_down', return_value='I want a latte, a large one'):
            r, code = hs.resay(self.c, 1, {'id': rid, 'i': 0, 'audio': {'mime_type': 'audio/webm', 'data': 'eA=='}, 'request_id': 'hist-resay-0001'})
        self.assertEqual(code, 200, r)
        self.assertEqual((r['result']['ok'], r['result']['target'], r['result']['record']), (True, 'I want a latte, a large one.', rid))
        self.assertTrue(all(w['ok'] for w in r['result']['words']))
        self.assertEqual([(d['how'], d['ok']) for d in hs.redo_get(self.c, 1, {'id': [rid]})[0]['done']], [('say', True), ('write', True)])
        self.assertEqual(self.items()['total'], 1)  # the AI try is not a record of its own
        self.assertEqual(hs.delete(self.c, 1, {'id': rid, 'mistakes': False})[1], 200)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind='next-resay'").fetchone()[0], 0)  # it held the learner's line
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_redo').fetchone()[0], 0)  # the tries went with the record

    def test_the_sentence_to_say_again_is_corrected_by_whole_words(self):
        self.assertEqual(hs._corrected(['I have a apple.'], 'a', 'an'), 'I have an apple.')  # not the 'a' in 'have'
        self.assertEqual(hs._corrected(['This is my books.', 'They is late.'], 'is', 'are'), 'This are my books.')  # not 'Th-is'
        self.assertEqual(hs._corrected(['They goes home.'], 'goes', 'go'), 'They go home.')
        self.assertEqual(hs._corrected(['Something else.'], 'big one', 'a large one'), 'a large one')  # no line: the corrected part

    def _resay(self, rid, write_down='I want a latte, a large one'):
        import lab_service, chat_service
        with patch.object(lab_service, 'audio_enabled', return_value=True), patch('audio_validation.validate_audio', return_value=b'x' * 2000), \
                patch.object(chat_service, 'write_down', side_effect=write_down if callable(write_down) else (lambda a: write_down)):
            return hs.resay(self.c, 1, {'id': rid, 'i': 0, 'audio': {'mime_type': 'audio/webm', 'data': 'eA=='}, 'request_id': 'hist-resay-%04d' % self.n_resay()})

    def n_resay(self):
        self._n = getattr(self, '_n', 0) + 1
        return self._n

    def test_an_ai_try_goes_with_its_record_at_180_days_and_when_deleted_meanwhile(self):
        import ai_quota
        self.cafe()
        rid = self.items()['items'][0]['id']
        self.assertEqual(self._resay(rid)[1], 200)
        self.c.execute("UPDATE lab_jobs SET created=created-179*86400 WHERE kind!='next-resay'"); self.c.commit()  # the try: a day before
        self.c.execute("UPDATE lab_jobs SET created=created-2*86400 WHERE kind!='next-resay'"); self.c.commit()
        ai_quota.prune(self.c)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs').fetchone()[0], 0)  # the recent AI try went with its old record
        self.cafe(start=time.time() - 3600, tag='b')
        rid = self.items()['items'][0]['id']

        def gone_meanwhile(audio):  # the record deleted in another tab while the AI listens
            hs.delete(self.c, 1, {'id': rid, 'mistakes': False})
            return 'I want a latte, a large one'
        self.assertEqual(self._resay(rid, gone_meanwhile)[1], 404)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs').fetchone()[0], 0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_redo').fetchone()[0], 0)

    def test_the_tries_go_at_180_days_too(self):  # ai_quota.prune: with foreign keys off as well, so not only by the cascade
        import ai_quota
        self.cafe()
        rid = self.items()['items'][0]['id']
        hs.redo(self.c, 1, {'id': rid, 'i': 0, 'how': 'write', 'ok': True})
        self.c.execute('UPDATE lab_jobs SET created=created-200*86400'); self.c.commit()
        self.c.execute('PRAGMA foreign_keys=OFF')
        ai_quota.prune(self.c)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_redo').fetchone()[0], 0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs').fetchone()[0], 0)

    def test_a_writing_feedback_record_can_be_written_again(self):  # 0025's kind write (B9: the page blanks its own copy)
        r = {'type': 'cet', 'text': 'He go to school every day. It is good.', 'level': None,
             'fixes': [{'from': 'He go', 'to': 'He goes', 'why': '第三人称单数', 'node': None}]}
        self.c.execute("INSERT INTO lab_jobs(user_id,request_id,kind,pack,skill,fingerprint,status,result,created,updated) "
                       "VALUES(1,'hist-write-00001','next-writing','write-cet','writing','f','complete',?,?,?)", (json.dumps(r), T0, T0))
        self.c.commit()
        got, code = hs.redo_get(self.c, 1, {'rid': ['hist-write-00001']})
        self.assertEqual((code, got['kind'], got['say']), (200, 'write', False))
        self.assertEqual(got['items'], [{'i': 0, 'text': 'He goes', 'from': 'He go', 'to': 'He goes'}])
        self.assertEqual(hs.redo(self.c, 1, {'id': got['id'], 'i': 0, 'how': 'write', 'ok': True}), ({'ok': True}, 200))

    def test_tests_and_exams_are_listed_but_not_deleted_here(self):
        self.c.execute("INSERT INTO next_assess(user_id,skill,idx,level,detail,created) VALUES(1,'listening',0.5,'B1','{}',?)", (T0,))
        self.c.execute("INSERT INTO next_exam_results(user_id,exam,paper,score,total,parts,seconds,created) VALUES(1,'cet4','p1',8,10,'{}',600,?)", (T0 + 10,))
        self.c.execute("INSERT INTO next_exam_results(user_id,exam,paper,score,total,parts,seconds,created) VALUES(2,'cet4','p2',3,10,'{}',60,?)", (T0 + 20,))
        self.c.commit()
        self.cafe(start=T0 + 100)
        body = self.items()
        self.assertEqual([x['kind'] for x in body['items']], ['dialog', 'exam', 'assess'])
        ex, a = body['items'][1:]
        self.assertEqual((ex['title'], ex['score'], ex['note'], ex['open']), ('大学英语四级', '8/10', '用时 10 分钟', '#/exam/cet4'))
        self.assertEqual((a['title'], a['score'], a['label'], a['open']), ('听力', 'B1', '能力测评', '#/radar'))
        self.assertEqual(self.items(type='exam')['total'], 1)
        self.assertEqual(self.items(kind='assess', pack='listening')['total'], 1)
        self.assertEqual(self.items(type='speaking', kind='exam')['total'], 0)
        self.assertEqual(hs.delete(self.c, 1, {'id': ex['id'], 'mistakes': False})[1], 400)  # an exam's score: no feedback to delete
        self.assertEqual(hs.delete(self.c, 1, {'id': a['id'], 'mistakes': False})[1], 404)  # 听力测评: none either (no AI)
        self.assertEqual(hs.delete_all(self.c, 1, {'mistakes': True}), ({'ok': True, 'records': 1, 'mistakes': 1}, 200))
        self.assertEqual([x['kind'] for x in self.items()['items']], ['exam', 'assess'])

    def test_a_writing_test_opens_its_own_feedback(self):
        # 练习记录's 能力测评：写作 opened the radar, not the feedback kept for it (a learner, 2026-11-27)
        AR = __import__('ability_radar')
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3}, 'strength': '例子具体。',
                 'next': ['多用连接词'], 'fixes': [{'from': 'I very like', 'to': 'I really like', 'why': 'very 不修饰动词'}]}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        # (its correction into 错题本 too, as it will be again: ASSESS_FIXES_TO_MISTAKES is off for now)
        with patch.object(AR, 'ASSESS_FIXES_TO_MISTAKES', True), patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            self.assertEqual(AR.judged(self.c, 1, 'writing', {'question': q, 'text': 'I very like cooking because it is cheap and fun. ' * 5,
                                                              'request_id': 'hist-assess-0001'})[1], 200)
        self.c.execute("INSERT INTO next_assess(user_id,skill,idx,level,detail,created) VALUES(1,'reading',50,'B1','{}',?)", (T0,)); self.c.commit()
        w, rd = self.items(type='assess')['items']
        self.assertEqual((w['title'], w['open'], rd['open']), ('写作', '', '#/radar'))  # reading has no AI feedback: the radar
        d, code = hs.one(self.c, 1, w['id'])
        self.assertEqual(code, 200)
        self.assertEqual((d['result']['strength'], d['result']['next'], d['fixes']), ('例子具体。', ['多用连接词'], {'total': 1, 'kept': 1}))
        self.assertEqual(d['again'], '#/radar/test/writing')
        self.assertIsNone(hs.one(self.c, 1, rd['id'])[0]['result'])
        card = self.c.execute("SELECT * FROM next_cards WHERE source='mistake' AND user_id=1").fetchone()
        self.assertEqual(hs.source_of(self.c, 1, card)['id'], w['id'])  # the mistake card's 「来自 …」 is this test
        self.c.execute("UPDATE next_assess SET detail='{}' WHERE skill='writing'"); self.c.commit()  # a test from before the rid was kept
        self.assertEqual(hs.one(self.c, 1, w['id'])[0]['result']['strength'], '例子具体。')
        # it shows what was written, so it can be deleted like any record (B9 / the owner's rule of 11-27): the feedback goes,
        # with its mistake if chosen; the level stays in next_assess for 进步 and the radar
        self.assertEqual(hs.delete(self.c, 1, {'id': w['id'], 'mistakes': True}), ({'ok': True, 'mistakes': 1}, 200))
        self.assertIsNone(hs.one(self.c, 1, w['id'])[0]['result'])
        page = (Path(app.ROOT) / 'public' / 'src' / 'next' / '86-history.js').read_text(encoding='utf-8')
        self.assertIn("r.kind === 'assess' && !r.result", page); self.assertIn('当时的反馈已删除或已过期。', page)  # says why it is bare (B9)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind='next-assess-writing'").fetchone()[0], 0)
        self.assertEqual(self.c.execute("SELECT level FROM next_assess WHERE skill='writing'").fetchone()[0], 'B1')
        self.assertIsNone(self.c.execute("SELECT 1 FROM next_cards WHERE source='mistake' AND user_id=1").fetchone())
        self.assertEqual(hs.delete(self.c, 1, {'id': w['id'], 'mistakes': True})[1], 404)  # nothing left to delete
        with patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            AR.judged(self.c, 1, 'writing', {'question': q, 'text': 'I very like tea. ' * 12, 'request_id': 'hist-assess-0002'})
        self.assertEqual(hs.delete_all(self.c, 1, {'mistakes': False})[1], 200)  # 全部删除 takes a test's feedback too
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind LIKE 'next-assess-%'").fetchone()[0], 0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_assess WHERE skill='writing'").fetchone()[0], 2)

    def test_an_older_tests_feedback_is_never_another_tests(self):
        # two 写作测评 saved before the rid was kept, minutes apart: each opens its own feedback, and once the second's is
        # deleted it has none (it never shows, nor deletes again, the first's) (review 12-01)
        AR = __import__('ability_radar')
        reply = {'level': 'B1', 'position': 0.5, 'scores': {'content': 4, 'organization': 3, 'accuracy': 3, 'range': 3}, 'strength': 'S1', 'next': [], 'fixes': []}
        q = AR.task(self.c, 1, 'writing', seed=1)[0]['question']
        for k, word in ((1, 'S1'), (2, 'S2')):
            with patch('chat_service.request_model', return_value=(json.dumps(dict(reply, strength=word)), 'stop')):
                AR.judged(self.c, 1, 'writing', {'question': q, 'text': 'I like cooking because it is cheap and fun. ' * 5, 'request_id': f'hist-old-000{k}'})
        self.c.execute("UPDATE next_assess SET detail='{}' WHERE skill='writing'"); self.c.commit()
        first, second = sorted(self.items(type='assess')['items'], key=lambda x: int(x['id'][1:]))
        self.assertEqual([hs.one(self.c, 1, x['id'])[0]['result']['strength'] for x in (first, second)], ['S1', 'S2'])
        self.assertEqual(hs.delete(self.c, 1, {'id': second['id'], 'mistakes': False})[1], 200)
        self.assertIsNone(hs.one(self.c, 1, second['id'])[0]['result'])
        self.assertEqual(hs.delete(self.c, 1, {'id': second['id'], 'mistakes': False})[1], 404)
        self.assertEqual(hs.one(self.c, 1, first['id'])[0]['result']['strength'], 'S1')

    def test_delete_all_takes_every_practice_row_and_leaves_the_other_learner(self):
        self.cafe()
        self.cafe(uid=2, tag='z')
        hist = [{'role': 'ai', 'text': 'Hi! What can I get you?'}]
        self.say('hist-turn-left1', hist, 'Just looking.', t=T0 + 9000)  # a dialog left before its end
        self.assertEqual(hs.delete_all(self.c, 1, {}), ({'error': '请选择错题要不要一起删', 'code': 'mistakes'}, 400))
        self.assertEqual(hs.delete_all(self.c, 1, {'mistakes': False}), ({'ok': True, 'records': 1, 'mistakes': 0}, 200))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs WHERE user_id=1').fetchone()[0], 0)
        self.assertEqual(self.items(uid=2)['total'], 1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE source='mistake' AND user_id=1").fetchone()[0], 1)

    def test_paging_goes_back_with_before(self):
        for i in range(5):
            rid = 'hist-essay-%04d' % i
            self.c.execute("INSERT INTO lab_jobs(user_id,request_id,kind,pack,skill,fingerprint,status,result,created,updated) VALUES(1,?,'next-essay','none','writing','f','complete',?,?,?)",
                           (rid, json.dumps({'scores': {'content': 4, 'organization': 4, 'accuracy': 3, 'range': 3}, 'level': None, 'comment': 'ok', 'fixes': []}), T0 + i, T0 + i))
        self.c.execute("INSERT INTO lab_jobs(user_id,request_id,kind,pack,skill,status,result,created) VALUES(1,'hist-essay-fail','next-essay','none','writing','failed','',?)", (T0 + 9,))
        self.c.commit()
        a = self.items(limit=2)
        self.assertEqual((len(a['items']), a['more'], a['total']), (2, True, 5))
        self.assertEqual(a['items'][0]['score'], '14/20')
        b = self.items(limit=2, before=a['items'][-1]['at'])
        c = self.items(limit=2, before=b['items'][-1]['at'])
        self.assertEqual((len(b['items']), b['more'], len(c['items']), c['more']), (2, True, 1, False))
        self.assertEqual(len({x['id'] for x in a['items'] + b['items'] + c['items']}), 5)
        self.assertEqual(self.items(limit=999)['total'], 5)
        for q in ({'type': 'video'}, {'kind': 'chat'}, {'pack': 'x'}, {'limit': 'ten'}, {'before': 'yesterday'}):
            self.assertEqual(hs.listing(self.c, 1, {k: [v] for k, v in q.items()})[1], 400, q)

    def test_a_correction_that_is_not_a_card_can_be_added_and_then_counts_as_kept(self):
        # B9, practice history phase 2: AI may correct more than the first few that become cards, and a learner may
        # have deleted a card; a record says which is which, and 加进错题本 makes the card the usual way
        self.cafe()
        rid = self.items()['items'][0]['id']
        one = hs.one(self.c, 1, rid)[0]
        total = one['fixes']['total']
        self.assertEqual(one['fixes']['each'], ['kept'] * total)
        self.c.execute("DELETE FROM next_cards WHERE source='mistake'"); self.c.commit()  # the learner deleted them
        one = hs.one(self.c, 1, rid)[0]
        self.assertEqual((one['fixes']['kept'], one['fixes']['each']), (0, ['add'] * total))
        for bad in ({'id': rid}, {'id': rid, 'i': total}, {'id': rid, 'i': -1}, {'id': rid, 'i': True}, {'id': rid, 'i': '0'}):
            self.assertEqual(hs.keep(self.c, 1, bad)[1], 400, bad)
        self.assertEqual(hs.keep(self.c, 2, {'id': rid, 'i': 0})[1], 404)  # another learner's record
        self.assertEqual(hs.keep(self.c, 1, {'id': 'a1', 'i': 0})[1], 404)
        got, status = hs.keep(self.c, 1, {'id': rid, 'i': 0})
        self.assertEqual((status, got['fixes']['kept'], got['fixes']['each'][0]), (200, 1, 'kept'))
        card = self.c.execute("SELECT * FROM next_cards WHERE user_id=1 AND source='mistake'").fetchone()
        self.assertEqual(json.loads(card['extra']).get('rid'), 'hist-end-0000a')
        self.assertEqual(hs.source_of(self.c, 1, card)['id'], rid)  # the card says where it came from
        self.assertLessEqual(len(card['context'] or ''), 600)  # the sentence it was in at most, never the whole text
        self.c.execute("UPDATE next_cards SET due=due+86400*9 WHERE id=?", (card['id'],)); self.c.commit()
        due = self.c.execute('SELECT due FROM next_cards WHERE id=?', (card['id'],)).fetchone()[0]
        self.assertEqual(hs.keep(self.c, 1, {'id': rid, 'i': 0})[0]['fixes']['kept'], 1)  # again: still one card
        self.assertEqual(self.c.execute('SELECT due FROM next_cards WHERE id=?', (card['id'],)).fetchone()[0], due)  # and left as it was
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE source='mistake'").fetchone()[0], 1)

    def test_the_mistake_cards_are_found_by_the_rule_that_made_them(self):
        fixes = [{'from': 'He go to School!', 'to': 'He goes to school!', 'why': ''}, {'from': '—', 'to': 'x', 'why': ''},
                 {'from': 'Same', 'to': 'same', 'why': ''}]
        sk.mistakes_from_changes(self.c, 1, fixes, 'He go to School!', 'writing', 'p', kind='essay')
        made = {r['id'] for r in self.c.execute("SELECT id FROM next_cards WHERE source='mistake'")}
        self.assertEqual(len(made), 1)
        self.assertEqual(set(hs._cards(self.c, 1, hs._norms({'fixes': fixes}))), made)
        self.assertEqual(hs._cards(self.c, 2, hs._norms({'fixes': fixes})), [])


class HistoryHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'h.db'); self.p.start()
        self.env = patch.dict(os.environ, {'FLOW_COOKIE_SECURE': '0'}); self.env.start()
        app.SECURE = False
        app.init()
        with app.db() as c:
            c.execute('INSERT INTO users(username,password,storage_ok,terms_version) VALUES(?,?,1,?)',
                      ('learner', app.password('correct horse battery'), __import__('privacy_service').CONSENT_VERSION))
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
                return r.status, json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b'{}')

    def test_signed_out_is_401_and_signed_in_reads_and_deletes_its_own(self):
        for path, data in (('/api/next/history', None), ('/api/next/history/j1', None),
                           ('/api/next/history/delete', {'id': 'j1', 'mistakes': True}), ('/api/next/history/delete-all', {'mistakes': True})):
            self.assertEqual(self.call(path, data)[0], 401, path)
        self.assertEqual(self.call('/api/login', {'username': 'learner', 'password': 'correct horse battery'})[0], 200)
        csrf = self.call('/api/session')[1]['user']['csrf']
        self.assertEqual(self.call('/api/next/history'), (200, {'items': [], 'more': False, 'total': 0, 'last': None}))
        self.assertEqual(self.call('/api/next/history?limit=1')[1]['total'], 0)
        self.assertEqual(self.call('/api/next/history/j1')[0], 404)
        self.assertEqual(self.call('/api/next/history/delete-all', {'mistakes': True})[0], 403)  # no CSRF token
        self.assertEqual(self.call('/api/next/history/delete', {'id': 'j1'}, csrf)[0], 400)
        self.assertEqual(self.call('/api/next/history/delete', {'id': 'x1', 'mistakes': False}, csrf)[0], 400)  # an exam's score
        self.assertEqual(self.call('/api/next/history/delete-all', {'mistakes': True}, csrf), (200, {'ok': True, 'records': 0, 'mistakes': 0}))


if __name__ == '__main__':
    unittest.main()
