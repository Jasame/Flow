"""Under 14 with no guardian's agreement on record, nothing the learner wrote, pasted or imported reaches an AI model or
the voice service (privacy_service.GUARDED and own_text_refused). This test does not trust a hand-kept list of routes:
it marks an imported article and every text field with a word nobody else uses, posts to every /api/next route the
code names, and records what would leave the server through the three ways out (chat_service._openai_compatible for
every text, audio and search model, vertex_native.request_native, tts_service._speak). A new route that sends the
learner's words without the check fails here the day it is added."""
import json, os, re, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, chat_service, tts_service, vertex_native  # noqa: E402

FLOW = Path(__file__).resolve().parents[1]
MARK = 'Qzxmarkle'
TEXT = (f'{MARK} walked to the old harbour every morning before school. {MARK} counted the fishing boats and wrote '
        f'their names in a small notebook. One windy day {MARK} saw a boat that had no name at all. {MARK} asked the '
        f'harbour master, who only laughed and pointed at the sea. That evening {MARK} gave the boat a name of her own.')
SKIP = ('delete', 'clear', 'leave', 'logout', 'reset', '/account/')  # would take away the article or the session mid-sweep


def routes():
    """Every /api/next path the backend names (a literal in any module), POST or GET alike: the sweep posts to all."""
    found = set()
    for f in FLOW.glob('*.py'):
        found |= set(re.findall(r"'(/api/next/[a-z0-9/_-]+)'", f.read_text(encoding='utf-8')))
    return sorted(p for p in found if not p.endswith('/') and not any(s in p for s in SKIP))


class GuardianSweep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {'FLOW_COOKIE_SECURE': '0', 'FLOW_AI_URL': 'http://127.0.0.1:9/v1', 'FLOW_AI_KEY': 'k', 'FLOW_TTS_MODEL': 'flow-tts',
               'FLOW_DATA_DIR': self.tmp.name, 'FLOW_CHANNEL': 'beta'}  # every switch on: the 内测版's routes too
        for p in (patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                  patch.dict(os.environ, env)):
            p.start(); self.addCleanup(p.stop)
        self.out = []
        lock = threading.Lock()

        def record(*a, **k):
            with lock:
                self.out.append(json.dumps([str(x) for x in a] + [str(v) for v in k.values()], ensure_ascii=False))
            raise OSError('no network in this test')
        for target, name in ((chat_service, '_openai_compatible'), (vertex_native, 'request_native'), (tts_service, '_speak')):
            p = patch.object(target, name, record); p.start(); self.addCleanup(p.stop)
        app.init()
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.srv.shutdown(), self.srv.server_close()))
        # an account from before 14-year-olds needed the agreement to sign up: under 14, none on record
        st, body, h = self.call('/api/register', {'username': 'xiaoyu', 'password': 'correct horse 1', 'age': '18+', 'storage': True, 'terms': True})
        self.assertEqual(st, 200, body)
        cookie = h['Set-Cookie'].split(';')[0]
        me = self.call('/api/session', headers={'Cookie': cookie})[1]['user']
        self.h = {'Cookie': cookie, 'X-CSRF-Token': me['csrf']}
        with app.db() as c:
            c.execute("UPDATE users SET age_band='u14', guardian_ok=NULL WHERE id=?", (me['id'],)); c.commit()
            import import_service
            with patch.object(tts_service, 'start_pack'):  # imported first, as an older account may have done
                r, st = import_service.save(c, me['id'], {'title': f'{MARK} at the harbour', 'text': TEXT})
            self.assertEqual(st, 200, r)
        self.pid = r['id']

    def call(self, path, data=None, headers=None):
        req = urllib.request.Request(f'http://127.0.0.1:{self.srv.server_address[1]}{path}', data=None if data is None else json.dumps(data).encode(),
                                     headers={'Content-Type': 'application/json', **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b'{}'), dict(r.headers)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b'{}'), dict(e.headers)
            except ValueError:
                return e.code, {}, dict(e.headers)

    def test_no_route_sends_the_learners_own_words_out(self):
        sentence = TEXT.split('. ')[0] + '.'
        body = {'pack': self.pid, 'id': self.pid, 'text': sentence, 'sentence': sentence, 'answer': sentence, 'essay': TEXT,
                'transcript': sentence, 'question': sentence, 'texts': [sentence], 'title': f'{MARK} story', 'i': 0, 'index': 0,
                'level': 'B1', 'voice': 'us-f', 'kind': 'essay', 'task': sentence, 'prompt': sentence, 'reply': sentence, 'message': sentence}
        tried = routes()
        self.assertGreater(len(tried), 40)  # the parse found the routes
        for n, path in enumerate(tried):
            self.call(path, {**body, 'request_id': f'sweep-request-{n:06d}'}, self.h)  # an AI route needs one of its own
        time.sleep(1.5)  # background jobs a request started (narration after an import, AI jobs) have their turn
        leaked = [o[:160] for o in self.out if MARK.lower() in o.lower()]
        self.assertEqual(leaked, [], 'under 14 with no agreement: the learner\'s own words reached an AI or the voice service')

    def test_the_agreement_opens_it_and_the_taps_see_the_calls(self):
        ask = {'pack': self.pid, 'sentence': TEXT.split('. ')[0] + '.', 'request_id': 'sweep-explain-000001'}
        st, body, _ = self.call('/api/next/explain', ask, self.h)
        self.assertEqual((st, body.get('code')), (403, 'guardian'))
        self.assertEqual(self.out, [])
        with app.db() as c:
            c.execute('UPDATE users SET guardian_ok=?', (time.time(),)); c.commit()
        self.call('/api/next/explain', {**ask, 'request_id': 'sweep-explain-000002'}, self.h)
        # with the agreement on record it is asked as before: this also proves the sweep's three taps really see the calls
        self.assertTrue(any(MARK in o for o in self.out), 'the patched way out was never reached: the sweep would prove nothing')


if __name__ == '__main__':
    unittest.main()
