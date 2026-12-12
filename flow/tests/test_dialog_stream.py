"""口语提速 (2026-12-09): 情景对话 answers a scene's turn as named SSE events when the page asks for them (Accept:
text/event-stream, FLOW_DIALOG_STREAM on; unset = the 内测版 only): heard, each reply sentence as soon as it is whole with
its voice started at once, audio when a sentence's voice is made, then result (the same JSON as without the header).
Without the header, with the switch off, for a material's dialogue or the end of a round: the one JSON answer as before."""
import base64, io, json, os, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from email.message import Message
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, ai_stream, chat_service, output_service as out, privacy_service as pv, scenarios as SC  # noqa: E402

PW = 'a long password here'
ENV = {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
       'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '20', 'FLOW_AI_AUDIO': '1', 'FLOW_COOKIE_SECURE': '0',
       'FLOW_DIALOG_STREAM': 'on'}
WEBM = {'mime_type': 'audio/webm', 'data': base64.b64encode(b'\x1aE\xdf\xa3' + b'\0' * 64).decode()}
HIST = [{'role': 'ai', 'text': 'Hi there! What can I get you?'}]
TURN = {'heard': 'I would like a latte please', 'reply': 'Sure thing. Hot or iced?',
        'correction': {'original': 'I would like a latte please', 'better': "I'd like a latte, please.", 'why': '口语里常用缩写'},
        'hint': '说你要冷的还是热的', 'say': ''}


class Model:
    """A model that writes its answer a few characters at a time (ai_stream.partial, as chat_service's streamed paths do),
    noting what the voice had been asked for at each step."""
    def __init__(self, test, answers):
        self.t, self.answers, self.calls, self.voice_at = test, list(answers), [], []

    def __call__(self, msgs, audio=None):
        self.calls.append(msgs)
        raw = self.answers.pop(0)
        exc = None
        if isinstance(raw, tuple):
            raw, exc = raw
        text = json.dumps(raw, ensure_ascii=False) if isinstance(raw, dict) else raw
        for k in range(4, len(text) + 4, 4):
            ai_stream.partial(text[:k])
            self.voice_at.append((k >= len(text), len(self.t.spoken)))
        if exc:
            raise exc
        return text, 'stop'


class Thread:
    def join(self, timeout=None):
        pass


class DialogStream(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        for p in (patch.object(app, 'DB', Path(self.tmp.name) / 'd.db'), patch.dict(os.environ, ENV)):
            p.start(); self.addCleanup(p.stop)
        app.SECURE = False; app.RATE.clear(); app.init()
        with app.db() as c:
            self.uid = c.execute('INSERT INTO users(username,password,email,storage_ok,terms_ok,terms_version,age_band) VALUES(?,?,?,?,?,?,?)',
                                 ('lin', app.password(PW), 'lin@example.com', time.time(), time.time(), pv.CONSENT_VERSION, '18+')).lastrowid
            c.commit()
        self.site = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        threading.Thread(target=self.site.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.site.shutdown(), self.site.server_close()))
        self.jar = {}
        import tts_service
        self.real_file, self.real_start = tts_service.file, tts_service.start
        self.spoken = []  # (text, voice) the voice was asked to make, in order

        def start(uid, text, voice, wait=False, done=None):
            self.spoken.append((text, voice))
            if done:
                done('/audio/tts/%s/%032x.mp3' % (voice, len(self.spoken)))
            return Thread()
        for p in (patch('tts_service.enabled', return_value=True), patch('tts_service.file', return_value=None),
                  patch('tts_service.start', side_effect=start)):
            p.start(); self.addCleanup(p.stop)
        self.login()

    # ---------- a browser ----------
    def raw(self, path, data, accept=None):
        h = {'Content-Type': 'application/json', 'X-Requested-With': 'flow', 'Cookie': '; '.join(f'{k}={v}' for k, v in self.jar.items())}
        if self.jar:
            h['X-CSRF-Token'] = self.csrf
        if accept:
            h['Accept'] = accept
        req = urllib.request.Request(f'http://127.0.0.1:{self.site.server_address[1]}{path}', data=json.dumps(data).encode(), headers=h)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.headers, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read().decode()

    def login(self):
        st, hd, body = self.raw('/api/login', {'username': 'lin', 'password': PW})
        self.assertEqual(st, 200, body)
        for line in hd.get_all('Set-Cookie') or []:
            k, v = line.split(';')[0].split('=', 1); self.jar[k] = v
        req = urllib.request.Request(f'http://127.0.0.1:{self.site.server_address[1]}/api/session',
                                     headers={'Cookie': '; '.join(f'{k}={v}' for k, v in self.jar.items())})
        with urllib.request.urlopen(req, timeout=10) as r:
            self.csrf = json.loads(r.read())['user']['csrf']

    def events(self, body):
        found = []
        for block in body.split('\n\n'):
            lines = [x for x in block.split('\n') if x and not x.startswith(':')]
            if not lines:
                continue
            name = next(x[7:] for x in lines if x.startswith('event: '))
            found.append((name, json.loads(next(x[6:] for x in lines if x.startswith('data: ')))))
        return found

    def turn(self, rid, accept='text/event-stream', **kw):
        body = {'scenario': 'cafe-order', 'history': HIST, 'audio': WEBM, 'request_id': rid, **kw}
        if 'text' in kw:
            body.pop('audio')
        return self.raw('/api/next/dialog', body, accept)

    # ---------- the stream ----------
    def test_events_come_in_order_and_the_first_voice_starts_before_the_model_is_done(self):
        model = Model(self, [TURN])
        with patch('chat_service.request_model', side_effect=model):
            st, hd, body = self.turn('stream-req-00001')
        self.assertEqual(st, 200); self.assertIn('text/event-stream', hd['Content-Type'])
        ev = self.events(body)
        self.assertEqual([n for n, _ in ev], ['heard', 'sentence', 'audio', 'sentence', 'audio', 'result'])
        self.assertEqual(ev[0][1], {'text': TURN['heard']})
        self.assertEqual([d for n, d in ev if n == 'sentence'], [{'i': 0, 'text': 'Sure thing.'}, {'i': 1, 'text': 'Hot or iced?'}])
        voice = SC.voice_for('cafe-order', 'first', 'us-f')
        self.assertEqual([d['i'] for n, d in ev if n == 'audio'], [0, 1])
        self.assertTrue(all(d['url'].startswith(f'/audio/tts/{voice}/') for n, d in ev if n == 'audio'))
        self.assertEqual(self.spoken, [('Sure thing.', voice), ('Hot or iced?', voice)])  # each sentence, not the whole reply again
        # sentence 0's voice was asked for while the model was still writing (correction and hint still to come)
        self.assertTrue(any(n >= 1 and not last for last, n in model.voice_at))
        r = ev[-1][1]
        self.assertEqual(r['result']['reply'], TURN['reply']); self.assertEqual(r['result']['heard'], TURN['heard'])
        self.assertEqual(r['result']['correction']['better'], TURN['correction']['better'])
        self.assertEqual((r['result']['hint'], r['result']['voice'], r['request_id']), (TURN['hint'], voice, 'stream-req-00001'))
        self.assertIn('pace', r['result']); self.assertIn('say', r['result']); self.assertIn('remaining', r)

    def test_without_the_header_or_with_the_switch_off_the_answer_is_the_one_json_as_before(self):
        model = Model(self, [TURN, TURN, TURN])
        with patch('chat_service.request_model', side_effect=model), patch('tts_service.start') as soon:
            plain = [self.turn('plain-req-00001', accept=None)]
            soon.assert_called_once_with(self.uid, TURN['reply'], SC.voice_for('cafe-order', 'first', 'us-f'))
            repeated = json.loads(self.turn('plain-req-00001', accept=None)[2])
            self.assertTrue(repeated['replayed'])
            self.assertEqual(repeated['result'], json.loads(plain[0][2])['result'])
            self.assertEqual(soon.call_count, 1)
            with patch.dict(os.environ, {'FLOW_DIALOG_STREAM': 'off'}):
                plain.append(self.turn('plain-req-00002'))
            with patch.dict(os.environ, {'FLOW_DIALOG_STREAM': '', 'FLOW_CHANNEL': ''}):  # unset: the 内测版 only
                plain.append(self.turn('plain-req-00003'))
        results = []
        for st, hd, body in plain:
            self.assertEqual(st, 200); self.assertIn('application/json', hd['Content-Type'])
            d = json.loads(body); results.append(d['result'])
            self.assertEqual(set(d), {'result', 'request_id', 'remaining'})
        self.assertEqual(results[0], results[1]); self.assertEqual(results[0], results[2])
        self.assertEqual(results[0]['reply'], TURN['reply'])
        soon.assert_called_with(self.uid, TURN['reply'], SC.voice_for('cafe-order', 'first', 'us-f'))  # the whole line, as before
        self.assertEqual(self.spoken, [])
        with patch.dict(os.environ, {'FLOW_DIALOG_STREAM': '', 'FLOW_CHANNEL': 'beta'}):
            self.assertTrue(ai_stream.dialog_on())

    def test_a_materials_opening_and_the_end_of_a_round_stay_one_json(self):
        self.assertFalse(ai_stream.wants('/api/next/dialog', 'text/event-stream', {'pack': 'x', 'history': []}))  # a material's opening
        self.assertFalse(ai_stream.wants('/api/next/dialog', 'text/event-stream', {'pack': 'x', 'history': HIST, 'end': True}))
        self.assertTrue(ai_stream.wants('/api/next/dialog', 'text/event-stream', {'pack': 'x', 'history': HIST}))  # its answers stream
        self.assertFalse(ai_stream.wants('/api/next/dialog', 'text/event-stream', {'scenario': 'cafe-order', 'history': HIST, 'end': True}))
        self.assertTrue(ai_stream.wants('/api/next/dialog', 'text/event-stream', {'scenario': 'cafe-order', 'history': HIST}))
        self.assertTrue(ai_stream.wants('/api/chat', 'text/event-stream', {}))  # the others as before
        self.assertFalse(ai_stream.wants('/api/next/retell', 'text/event-stream', {}))
        summary = {'summary': '敢开口。', 'good': [], 'fixes': [], 'expressions': [], 'score': 0.6}
        with patch('chat_service.request_model', side_effect=Model(self, [summary])):
            st, hd, body = self.turn('stream-end-00001', end=True)
        self.assertIn('application/json', hd['Content-Type']); self.assertEqual(json.loads(body)['result']['summary'], '敢开口。')

    def test_a_materials_dialogue_streams_its_answers_the_same_way(self):
        pack = {'id': 'mat-1', 'title': 'A trip to the market', 'body': 'We went to the market and bought apples.', 'speaking': 'Talk about a market.'}
        typed = {'reply': 'Sounds fun. What did you buy?', 'correction': None, 'hint': 'Say what you bought'}
        with patch.object(out, '_material', return_value=(pack, 'B1')), patch('chat_service.request_model', side_effect=Model(self, [typed])):
            st, hd, body = self.raw('/api/next/dialog', {'pack': 'mat-1', 'history': HIST, 'text': 'We bought apples', 'request_id': 'mat-req-000001'}, 'text/event-stream')
        self.assertIn('text/event-stream', hd['Content-Type'], body)
        ev = self.events(body)
        self.assertEqual([n for n, _ in ev], ['sentence', 'audio', 'sentence', 'audio', 'result'])
        r = ev[-1][1]['result']
        self.assertEqual((r['heard'], r['reply']), ('We bought apples', 'Sounds fun. What did you buy?'))
        self.assertNotIn('pace', r)  # a scene's pacing note is for scenes only

    def test_a_shadowing_turn_sends_the_local_score_before_the_ai_result(self):
        import next_service as nx
        pack = {'id': 'mat-1', 'title': 'Market', 'body': 'We went to the market. It was fun.', 'cefr': 'B1'}
        row = {'content': json.dumps(pack), 'id': 'mat-1'}
        ai = {'transcript': 'We went to the market', 'accuracy': 70, 'fluency_score': 70, 'fluency': 'ok', 'sounds': [], 'issues': [], 'tip': 'Good.'}
        local = {'total': 65, 'words': [{'w': 'went', 'ok': False, 'phones': [{'ph': 'EH', 'ok': False, 'heard': 'ɪ'}]}]}
        body_in = {'pack': 'mat-1', 'i': 0, 'audio': WEBM, 'request_id': 'shadow-req-00001'}
        with patch.object(nx, '_pack_row', return_value=row), patch.object(nx, 'local_pron', return_value=lambda full=False: local), \
                patch('chat_service.request_model', side_effect=Model(self, [ai])):
            st, hd, body = self.raw('/api/next/shadow', body_in, 'text/event-stream')
        self.assertIn('text/event-stream', hd['Content-Type'], body)
        ev = self.events(body)
        self.assertEqual([n for n, _ in ev], ['local', 'result'])
        self.assertEqual(ev[0][1]['total'], 65)
        self.assertEqual(ev[1][1]['result']['score']['accuracy'], 65)  # the local accuracy is the result's, as without a stream
        with patch.object(nx, '_pack_row', return_value=row), patch.object(nx, 'local_pron', return_value=lambda full=False: local), \
                patch('chat_service.request_model', side_effect=Model(self, [ai])):
            st, hd, body = self.raw('/api/next/shadow', {**body_in, 'request_id': 'shadow-req-00002'})  # no header: one JSON
        self.assertIn('application/json', hd['Content-Type']); self.assertEqual(json.loads(body)['result']['score']['accuracy'], 65)

    def test_a_replay_is_one_result_without_asking_the_model_and_counts_once(self):
        model = Model(self, [TURN, TURN])
        with patch('chat_service.request_model', side_effect=model):
            _, _, first = self.turn('replay-req-0001')
            r1 = self.events(first)[-1][1]
            _, _, again = self.turn('replay-req-0001')
            ev = self.events(again)
            self.assertEqual([n for n, _ in ev], ['result'])
            self.assertEqual(ev[0][1]['result'], r1['result']); self.assertEqual(len(model.calls), 1)
            st, hd, plain = self.turn('replay-req-0001', accept=None)  # the stream broke: the page asks again without it
            self.assertEqual(json.loads(plain)['result'], r1['result']); self.assertEqual(len(model.calls), 1)
            self.assertEqual(ev[0][1]['remaining'], r1['remaining'])
            changed = {**WEBM, 'data': base64.b64encode(base64.b64decode(WEBM['data'])[:-1] + b'x').decode()}
            _, _, conflict = self.turn('replay-req-0001', audio=changed)
            events = self.events(conflict)
            self.assertEqual([name for name, _ in events], ['error'])
            self.assertEqual(events[0][1]['status'], 409)
            self.assertEqual(len(model.calls), 1)
            self.assertEqual([text for text, _ in self.spoken], ['Sure thing.', 'Hot or iced?'])
            _, _, other = self.turn('replay-req-0002')
        self.assertEqual(self.events(other)[-1][1]['remaining'], r1['remaining'] - 1)
        self.assertEqual(r1['remaining'], 19)  # one turn, one call off the day's 20
        with app.db() as c:
            self.assertEqual(c.execute('SELECT count FROM ai_usage WHERE user_id=?', (self.uid,)).fetchone()[0], 2)

    def test_stream_replay_reuses_audio_without_billing_the_whole_reply(self):
        import tts_service as ts
        model = Model(self, [TURN])
        rid = 'voice-replay-001'
        folder = Path(self.tmp.name) / 'audio'
        mp3 = (bytes.fromhex('fffb9064') + bytes(413)) * 16  # silent MPEG-1 Layer III frames, 44.1 kHz

        def start(*args, **kwargs):
            return self.real_start(*args, **kwargs, wait=True)  # settle billing before each snapshot

        def check_usage():
            with app.db() as c:
                rows = c.execute('SELECT who,chars,files FROM tts_usage ORDER BY who').fetchall()
                self.assertEqual([tuple(row) for row in rows], [(0, 23, 2), (self.uid, 23, 2)])
                self.assertEqual(c.execute('SELECT count FROM ai_usage WHERE user_id=?', (self.uid,)).fetchone()[0], 1)
            self.assertEqual(len(list(folder.rglob('*.mp3'))), 2)
            self.assertEqual(speak.call_count, 2)
            self.assertEqual(len(model.calls), 1)

        with patch('chat_service.request_model', side_effect=model), patch.object(ts, 'directory', return_value=folder), \
                patch.object(ts, 'file', self.real_file), patch.object(ts, 'start', start), \
                patch.object(ts, '_speak', return_value=mp3) as speak:
            first = self.events(self.turn(rid)[2])
            urls = {d['i']: d['url'] for name, d in first if name == 'audio'}
            self.assertEqual(set(urls), {0, 1})
            check_usage()
            plain = json.loads(self.turn(rid, accept=None)[2])
            self.assertTrue(plain['replayed'])
            self.assertEqual([clip['url'] for clip in plain['replay_audio']], [urls[0], urls[1]])
            with patch.object(ts, 'file', return_value=None):
                self.assertEqual(json.loads(self.turn(rid, accept=None)[2])['replay_audio'], [])
            self.assertEqual(plain['result'], first[-1][1]['result'])
            check_usage()
            replay = self.events(self.turn(rid)[2])
            self.assertEqual([name for name, _ in replay], ['sentence', 'audio', 'sentence', 'audio', 'result'])
            self.assertEqual({d['i']: d['url'] for name, d in replay if name == 'audio'}, urls)
            self.assertEqual(replay[-1][1]['result'], plain['result'])
            for url in urls.values():
                with urllib.request.urlopen(f'http://127.0.0.1:{self.site.server_port}{url}', timeout=10) as response:
                    self.assertEqual(response.headers.get_content_type(), 'audio/mpeg')
                    self.assertIn(mp3, response.read())
            check_usage()

    def test_a_retry_after_a_sentence_keeps_the_reply_and_fills_the_rest(self):
        broken = json.dumps(TURN, ensure_ascii=False)[:-30]  # cut off in the hint: the JSON does not parse
        second = {**TURN, 'reply': 'Okay! Anything else for you today?', 'hint': '第二次的提示'}
        model = Model(self, [broken, second])
        with patch('chat_service.request_model', side_effect=model):
            _, _, body = self.turn('retry-req-00001')
        ev = self.events(body)
        self.assertEqual(len(model.calls), 2)
        self.assertEqual([d['text'] for n, d in ev if n == 'sentence'], ['Sure thing.', 'Hot or iced?'])  # only the first try's
        r = ev[-1][1]['result']
        self.assertEqual((r['reply'], r['hint']), (TURN['reply'], '第二次的提示'))
        # no try gives a whole answer: the reply said stands, the rest as an answer without them
        model = Model(self, [broken, broken, broken])
        with patch('chat_service.request_model', side_effect=model):
            _, _, body = self.turn('retry-req-00002')
        ev = self.events(body)
        self.assertEqual(ev[-1][0], 'result'); r = ev[-1][1]['result']
        self.assertEqual((r['reply'], r['heard'], r['correction'], r['hint'], r['say']), (TURN['reply'], TURN['heard'], None, '', ''))
        # the service breaks after the first sentence: that sentence is the reply
        model = Model(self, [('{"heard":"Hello","reply":"Sure thing. Hot or i', TimeoutError('late'))])
        with patch('chat_service.request_model', side_effect=model):
            _, _, body = self.turn('retry-req-00003')
        ev = self.events(body)
        self.assertEqual([n for n, _ in ev], ['heard', 'sentence', 'audio', 'result'])
        self.assertEqual(ev[-1][1]['result']['reply'], 'Sure thing.')
        # nothing said yet when it breaks: an error, as before
        model = Model(self, [('{"heard":"Hello","reply":"Sure thi', TimeoutError('late'))])
        with patch('chat_service.request_model', side_effect=model):
            _, _, body = self.turn('retry-req-00004')
        ev = self.events(body)
        self.assertEqual(ev[-1][0], 'error'); self.assertEqual(ev[-1][1]['status'], 504)

    def test_a_typed_turn_streams_without_heard(self):
        typed = {k: v for k, v in TURN.items() if k != 'heard'}
        with patch('chat_service.request_model', side_effect=Model(self, [typed])):
            _, _, body = self.turn('typed-req-00001', text='I would like a latte please')
        ev = self.events(body)
        self.assertEqual([n for n, _ in ev], ['sentence', 'audio', 'sentence', 'audio', 'result'])
        self.assertEqual(ev[-1][1]['result']['heard'], 'I would like a latte please')

    def test_the_prompt_asks_for_a_short_first_sentence_and_the_keys_in_order(self):
        model = Model(self, [TURN, {k: v for k, v in TURN.items() if k != 'heard'}])
        with patch('chat_service.request_model', side_effect=model):
            self.turn('prompt-req-0001'); self.turn('prompt-req-0002', text='A latte, please.')
        for (system, user), audio in zip(model.calls, (True, False)):
            for rule in ('1–2 句', '不超过 20 个英文词', '第一句不超过 10 个词', '用一个追问结束', '情景任务已经完成，就自然地收尾', '先接住对方刚说的内容',
                         '一次只问一个问题', '不纠错'):
                self.assertIn(rule, system['content'])
            self.assertIn('先 heard，再 reply' if audio else '先 reply', user['content'])
            self.assertIn('然后才是 correction、hint、say', user['content'])
            u = user['content']
            if audio:
                self.assertLess(u.index('"heard"'), u.index('"reply"'))
            self.assertLess(u.index('"reply"'), u.index('"correction"'))

    # ---------- after the independent review ----------
    def test_an_escaped_emoji_is_one_character_and_the_turn_still_ends_with_its_result(self):
        answer = json.dumps({**TURN, 'reply': 'Nice \U0001F600. Ok?'})  # ensure_ascii: the emoji as a \\ud83d\\ude00 pair
        model = Model(self, [answer])
        with patch('chat_service.request_model', side_effect=model):
            st, _, body = self.turn('emoji-req-00001')
        ev = self.events(body)
        self.assertEqual(st, 200); self.assertEqual(ev[-1][0], 'result')
        self.assertEqual([d['text'] for n, d in ev if n == 'sentence'], ['Nice \U0001F600.', 'Ok?'])
        self.assertEqual(ev[-1][1]['result']['reply'], 'Nice \U0001F600. Ok?'); self.assertEqual(len(model.calls), 1)
        for k in range(len(answer) + 1):  # never half a pair, whatever the cut
            v, _ = out.field(answer[:k], 'reply')
            (v or '').encode('utf-8')

    def test_a_service_failure_after_a_sentence_is_filled_without_asking_again(self):
        def broken(msgs, audio=None):
            __import__('ai_routes').CTX.last_service = 'audio'  # Omni answered nothing heard: a Shape if asked to convert
            ai_stream.partial('{"reply":"Sure thing. Hot or')
            broken.n += 1
            raise TimeoutError('late')
        broken.n = 0
        with patch('chat_service.request_model', side_effect=broken):
            _, _, body = self.turn('broke-req-00001')
        ev = self.events(body)
        self.assertEqual(broken.n, 1)
        r = ev[-1][1]['result']
        self.assertEqual((r['reply'], r['correction'], r['hint'], r['say']), ('Sure thing.', None, '', ''))

    def test_the_learners_next_ai_request_does_not_wait_for_the_voices(self):
        go, asked = threading.Event(), threading.Event()

        class Slow:
            def join(self, timeout=None):
                asked.set(); go.wait(timeout)

        def start(uid, text, voice, wait=False, done=None):
            self.spoken.append((text, voice)); return Slow()
        firsts = []
        with patch('tts_service.start', side_effect=start), patch('chat_service.request_model', side_effect=Model(self, [TURN, TURN])):
            t = threading.Thread(target=lambda: firsts.append(self.turn('wait-req-00001'))); t.start()
            self.assertTrue(asked.wait(10))  # the first turn is waiting for its voices
            began = time.monotonic()
            st, hd, body = self.turn('wait-req-00002', accept=None)
            self.assertEqual(st, 200, body); self.assertLess(time.monotonic() - began, 3)
            self.assertTrue(t.is_alive()); go.set(); t.join(10)
        self.assertEqual(self.events(firsts[0][2])[-1][0], 'result')
        self.assertEqual(out._Turn.WAIT, 4)


class LocalWait(unittest.TestCase):
    def test_the_result_waits_for_the_local_score_only_up_to_the_usual_time_but_the_early_event_longer(self):  # A1 12-10
        import next_service as nx, pron_score as ps
        took = {}
        def slow(raw, text):
            time.sleep(took['s'])
            return {'total': 80}
        with patch.object(ps, 'enabled', return_value=True), patch.object(ps, 'score', side_effect=slow), \
                patch.object(nx, 'LOCAL_GRACE', 0.2), patch.dict(os.environ, {'FLOW_PRON_TIMEOUT': '0.5'}):  # _timeout() floors at 0.5 s
            took['s'] = 0.65  # the local score comes just after the usual time (a 10 s sentence: 4.2–4.7 s)
            get = nx.local_pron(b'x', 'hello')
            time.sleep(0.35)  # the AI answers before the usual time (b297: ~3 s in)
            self.assertEqual(get(), {'total': 80})  # usual time + grace: the result keeps it
            took['s'] = 1.2  # far too slow
            get = nx.local_pron(b'x', 'hello')
            t = time.time()
            self.assertIsNone(get())  # the AI's result: no later than the usual time + the grace
            self.assertLess(time.time() - t, 0.85)
            self.assertEqual(get(full=True), {'total': 80})  # the early event: until the score is made
            self.assertEqual(get(), {'total': 80})  # once made, the result has it at once


class Transport(unittest.TestCase):
    def test_nothing_after_the_result_and_a_lone_surrogate_is_no_closed_socket(self):
        class Handler:
            wfile = io.BytesIO(); close_connection = False
            def send_response(self, *a): pass
            def headers_common(self, *a): pass
            def send_header(self, *a): pass
            def end_headers(self): pass
        h = Handler()
        t = ai_stream.DialogTransport(h, '/api/next/dialog')
        t.write({'event': 'sentence', 'data': {'i': 0, 'text': 'Bad \ud83d half.'}})
        self.assertFalse(t.closed)
        t.finish({'result': {'reply': 'Bad half.'}}, 200)
        t.write({'event': 'audio', 'data': {'i': 0, 'url': '/audio/tts/us-f/late.mp3'}})
        text = h.wfile.getvalue().decode()
        self.assertIn('event: result', text); self.assertNotIn('late.mp3', text)
        self.assertEqual(text.rstrip().split('\n\n')[-1].split('\n')[0], 'event: result')


class Sentences(unittest.TestCase):
    def test_cut_after_whole_sentences_only(self):
        self.assertEqual(out.sentences('Sure, Mr. Lee. What time works for y'), ['Sure, Mr. Lee.'])
        self.assertEqual(out.sentences('It costs 3.5 dollars, e.g. a small one. Want it?', True), ['It costs 3.5 dollars, e.g. a small one.', 'Want it?'])
        self.assertEqual(out.sentences('Hmm... let me check. Okay!', True), ['Hmm... let me check.', 'Okay!'])
        self.assertEqual(out.sentences('Oh no! "Really?" Tell me more', True), ['Oh no!', '"Really?"', 'Tell me more'])
        self.assertEqual(out.sentences('See you at 9 a.m. tomorrow?', False), [])

    def test_a_field_while_it_is_written(self):
        self.assertEqual(out.field('{"heard":"I \\"like\\" it","reply":"Sure. Wh', 'reply'), ('Sure. Wh', False))
        self.assertEqual(out.field('{"heard":"I \\"like\\" it","reply":"Sure', 'heard'), ('I "like" it', True))
        self.assertEqual(out.field('{"heard":"I', 'reply'), (None, False))


class Reply(io.BytesIO):
    def __init__(self, body):
        super().__init__(body); self.headers = Message(); self.headers['Content-Type'] = 'text/event-stream'


class FirstToken(unittest.TestCase):
    def test_ai_calls_keeps_the_time_to_the_first_token_and_no_text(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        for p in (patch.object(app, 'DB', Path(tmp.name) / 'f.db'), patch.dict(os.environ, ENV)):
            p.start(); self.addCleanup(p.stop)
        app.init()
        frames = ''.join('data: ' + json.dumps({'choices': [{'delta': {'content': t}, 'finish_reason': f}]}) + '\n\n'
                         for t, f in (('{"reply":"Sure', None), ('. Hot?"}', 'stop'))) + 'data: [DONE]\n\n'
        seen = []
        with patch.object(chat_service.urllib.request, 'urlopen', return_value=Reply(frames.encode())), \
                ai_stream.observe(lambda e: None), ai_stream.watch(seen.append):
            reply, _ = chat_service.request_model([{'role': 'user', 'content': 'Secret learner words'}])
        self.assertEqual(seen, ['{"reply":"Sure', '{"reply":"Sure. Hot?"}'])
        with app.db() as c:
            cols = {r[1] for r in c.execute('PRAGMA table_info(ai_calls)')}
            row = c.execute('SELECT * FROM ai_calls ORDER BY id DESC LIMIT 1').fetchone()
        self.assertIn('first_ms', cols)
        self.assertIsNotNone(row['first_ms']); self.assertGreaterEqual(row['first_ms'], 0); self.assertLessEqual(row['first_ms'], row['ms'])
        self.assertNotIn('Secret', json.dumps(dict(row)))
        # a call that does not stream has none
        with patch.object(chat_service.urllib.request, 'urlopen', return_value=io.BytesIO(json.dumps(
                {'choices': [{'message': {'content': '{"reply":"Hi."}'}, 'finish_reason': 'stop'}]}).encode())):
            chat_service.request_model([{'role': 'user', 'content': 'Hi'}])
        with app.db() as c:
            self.assertIsNone(c.execute('SELECT first_ms FROM ai_calls ORDER BY id DESC LIMIT 1').fetchone()[0])
        with app.db() as c:  # the column is added to an existing table once
            __import__('ai_routes').schema(c); __import__('ai_routes').schema(c)

        class Racing:  # another process added the column between the look and the ALTER
            def __init__(self, c): self.c = c
            def executescript(self, q): return self.c.executescript(q)
            def execute(self, q, *a): return iter(()) if q.startswith('PRAGMA') else self.c.execute(q, *a)
        with app.db() as c:
            __import__('ai_routes').schema(Racing(c))

    def test_the_written_down_fallback_records_the_text_models_first_token(self):
        seen = {}
        def write_down(audio):
            chat_service.INFO.first = time.monotonic(); return 'hello there'
        def text(msgs, model, extra=None):
            seen['first'] = hasattr(chat_service.INFO, 'first'); return '{}', 'stop'
        with patch('chat_service.write_down', side_effect=write_down), patch('chat_service._request_text_service', side_effect=text):
            chat_service._request_heard_then_text([{'role': 'user', 'content': 'x'}], {}, 'm')
        self.assertEqual(seen, {'first': False})


if __name__ == '__main__':
    unittest.main()
