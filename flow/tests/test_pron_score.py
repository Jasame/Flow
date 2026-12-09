"""发音打分 (pron_score.py): the client stays out of the way unless turned on, gives up quickly and rests after
failures; the tree models read as scikit-learn wrote them; the engine (numpy, skipped where numpy is missing: CI is
stdlib only; B7 runs it with the real model on the MSI) aligns and scores."""
import base64, json, os, socket, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pron_score as ps  # noqa: E402

try:
    import numpy as np
except ImportError:  # CI
    np = None

TREE = {'base': 1.0, 'trees': [{'f': [0, 0, 0], 't': [0.5, 0, 0], 'l': [1, 0, 0], 'r': [2, 0, 0], 'm': [1, 0, 0], 'leaf': [0, 1, 1], 'v': [0, -1.0, 2.0]}]}


class ClientTests(unittest.TestCase):
    def setUp(self):
        ps._STATE.update(fails=0, until=0.0, trial=False)

    def test_off_unless_turned_on(self):
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': ''}), patch.object(ps, 'decode', side_effect=AssertionError('called')):
            self.assertIsNone(ps.score(b'x', 'Hello there.'))

    def test_three_failures_and_it_rests_ten_minutes(self):
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1', 'FLOW_PRON_SOCKET': '/nonexistent/pron.sock'}), \
                patch.object(ps, 'decode', return_value=b'\0\0' * 16000), patch('builtins.print'):
            for _ in range(3):
                self.assertIsNone(ps.score(b'x', 'Hello.'))       # no service: None, the caller uses Omni
            self.assertGreater(ps._STATE['until'], time.time() + 500)
            with patch.object(ps, 'decode', side_effect=AssertionError('asked while resting')):
                self.assertIsNone(ps.score(b'x', 'Hello.'))

    def serve_once(self, status, payload, n=1):
        import socketserver
        got = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                got.append(body['text'])
                data = json.dumps(payload).encode()
                self.send_response(status); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)

        class S(socketserver.UnixStreamServer):
            def get_request(self):
                req, _ = super().get_request()
                return req, ('local', 0)
        d = tempfile.mkdtemp(); path = os.path.join(d, 'p.sock')
        srv = S(path, H)
        t = threading.Thread(target=lambda: [srv.handle_request() for _ in range(n)], daemon=True); t.start()
        self.addCleanup(srv.server_close)
        return path, got

    def test_busy_or_bad_input_is_not_a_failure(self):  # independent review: three short taps must not switch it off
        path, got = self.serve_once(503, {'error': 'busy'}, n=4)
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1', 'FLOW_PRON_SOCKET': path}), patch.object(ps, 'decode', return_value=b'\1\0' * 8000):
            for _ in range(4):
                self.assertIsNone(ps.score(b'x', 'Hello.'))
        self.assertEqual((len(got), ps._STATE['fails'], ps._STATE['until']), (4, 0, 0.0))
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1'}), patch.object(ps, 'decode', return_value=b'\1\0' * 100):  # 0.006 s
            self.assertIsNone(ps.score(b'x', 'Hello.'))
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1'}), patch.object(ps, 'decode', side_effect=AssertionError('decoded')):
            self.assertIsNone(ps.score(b'x', 'x' * 601))
        self.assertEqual(ps._STATE['fails'], 0)

    def test_a_long_sentence_gets_longer_to_be_scored(self):  # A1 12-09: 10.6 s took 4.4 s and always ran past 4 s
        got = []
        class Conn:
            def __init__(self, path, timeout):
                got.append(timeout)
            def request(self, *a, **k):
                pass
            def getresponse(self):
                class R:
                    status = 200
                    def read(self):
                        return b'{"accuracy": 80}'
                return R()
            def close(self):
                pass
        for secs in (2, 10.6, 30):
            with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1', 'FLOW_PRON_TIMEOUT': '4'}), patch.object(ps, '_Conn', Conn), \
                    patch.object(ps, 'decode', return_value=b'\1\0' * int(16000 * secs)):
                self.assertEqual(ps.score(b'x', 'hello there'), {'accuracy': 80})  # a 10 s sentence is scored too
        self.assertTrue(3.5 < got[0] <= 4.0, got)    # short: the usual 4 s
        self.assertTrue(6.0 < got[1] <= 6.36, got)   # 0.6 x 10.6 = 6.36 s
        self.assertTrue(11.5 < got[2] <= 12.0, got)  # at most 12 s

    def test_long_recordings_running_out_of_time_do_not_switch_scoring_off(self):  # A0 12-09
        class Slow:
            def __init__(self, path, timeout):
                pass
            def request(self, *a, **k):
                raise TimeoutError('timed out')
            def close(self):
                pass
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1', 'FLOW_PRON_TIMEOUT': '4'}), patch.object(ps, '_Conn', Slow), \
                patch.object(ps, 'decode', return_value=b'\1\0' * int(16000 * 10.6)):
            for _ in range(5):
                self.assertIsNone(ps.score(b'x', 'a long sentence'))
        self.assertEqual(ps._STATE['until'], 0.0)  # no rest
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1'}), patch.object(ps, 'decode', side_effect=ps.Skip('asked')) as d:
            ps.score(b'x', 'short')
        d.assert_called_once()  # the next short recording is still asked
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1', 'FLOW_PRON_TIMEOUT': '4'}), patch.object(ps, '_Conn', Slow), \
                patch.object(ps, 'decode', return_value=b'\1\0' * int(16000 * 3)), patch('builtins.print'):
            for _ in range(3):
                ps.score(b'x', 'short')
        self.assertGreater(ps._STATE['until'], 0.0)  # a short one timing out three times still means the service is in trouble

    def test_after_a_rest_one_request_tries_first(self):
        ps._STATE.update(until=time.time() - 1)
        self.assertTrue(ps._admit(time.time()))      # the trial
        self.assertFalse(ps._admit(time.time()))     # the others wait for it
        ps._outcome(False, time.time())
        self.assertGreater(ps._STATE['until'], time.time() + 500)  # the trial failed: another 10 minutes
        ps._STATE.update(until=time.time() - 1)
        self.assertTrue(ps._admit(time.time())); ps._outcome(True, time.time())
        self.assertTrue(ps._admit(time.time()) and ps._admit(time.time()))  # back to normal

    def test_a_score_comes_back_over_the_socket(self):
        got = {}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                got.update(text=body['text'], n=len(base64.b64decode(body['pcm'])))
                data = json.dumps({'total': 87, 'words': [], 'unknown': []}).encode()
                self.send_response(200); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
        import socketserver

        class S(socketserver.UnixStreamServer):
            def get_request(self):
                req, _ = super().get_request()
                return req, ('local', 0)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'p.sock')
            srv = S(path, H)
            threading.Thread(target=srv.handle_request, daemon=True).start()
            with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1', 'FLOW_PRON_SOCKET': path}), patch.object(ps, 'decode', return_value=b'\1\0' * 8000):
                self.assertEqual(ps.score(b'x', 'Good morning.')['total'], 87)
            srv.server_close()
        self.assertEqual(got, {'text': 'Good morning.', 'n': 16000})

    def test_trees_read_as_written(self):
        self.assertEqual(ps.predict(TREE, [[0.2], [0.9], [float('nan')]]), [0.0, 3.0, 0.0])  # missing goes left here

    def test_the_scorer_knows_phones_without_stress(self):  # independent review: AH0 was read as the first phone
        self.assertEqual((ps.plain('AH0'), ps.plain('ER1'), ps.base('AH0'), ps.base('TH')), ('AH', 'ER', 'AH0', 'TH'))

    def test_the_dictionary_keeps_the_first_pronunciation(self):
        with tempfile.NamedTemporaryFile('w', suffix='.dict', delete=False) as f:
            f.write("think TH IH1 NG K\nread R IY1 D\nread(2) R EH1 D\n")
        try:
            self.assertEqual(ps.read_dict(f.name), {'think': ['TH', 'IH1', 'NG', 'K'], 'read': ['R', 'IY1', 'D']})
        finally:
            os.unlink(f.name)


class ShippedDataTests(unittest.TestCase):  # corpus_data: what the service loads besides the model (no numpy needed)
    def test_the_scorer_dictionary_and_tokens_load_and_fit_together(self):
        d = Path(ps.DATA)
        sc = json.loads((d / 'pron-scorer.json').read_text())
        self.assertEqual({k for k in ('phone_ids', 'threshold', 'phone', 'word', 'sentence') if k in sc}, {'phone_ids', 'threshold', 'phone', 'word', 'sentence'})
        self.assertIn('speechocean762', sc['data'])
        n = 11 + len(sc['phone_ids'])
        self.assertTrue(all(f < n for t in sc['phone']['trees'] for f, leaf in zip(t['f'], t['leaf']) if not leaf))  # features in range
        self.assertTrue(0.0 <= ps.predict(sc['phone'], [[0.0] * n])[0] <= 3.0)
        self.assertEqual(len(ps.predict(sc['word'], [[1.9, 1.8, 0.0, 0.0, 3]])), 1)
        words = ps.read_dict(d / 'cmudict.dict')
        self.assertGreater(len(words), 100000)
        self.assertEqual(words['think'], ['TH', 'IH1', 'NG', 'K'])
        vocab = json.loads((d / 'pron-vocab.json').read_text())
        tmap = ps.token_map(vocab)
        self.assertTrue(all(tmap[ps.base(p)] is not None for p in ('TH', 'DH', 'V', 'W', 'L', 'N', 'R', 'IY', 'IH', 'AE', 'EH')))
        self.assertIn('Carnegie Mellon', (d / 'CMUDICT-LICENSE.txt').read_text())
        self.assertIn('Apache License', (d / 'PRON-MODEL-LICENSE-Apache-2.0.txt').read_text())  # the public repo carries each licence
        notice = (d / 'PRON-NOTICE.txt').read_text()
        self.assertTrue(all(x in notice for x in ('pron-vocab.json', 'pron-scorer.json', 'cmudict.dict', 'speechocean762', 'CC BY 4.0', 'Apache')))


@unittest.skipIf(np is None, 'numpy is not installed (CI is stdlib only)')
class EngineTests(unittest.TestCase):
    def engine(self, logits):
        vocab = {'<pad>': 0, 'θ': 1, 'ɪ': 2, 'ŋ': 3, 'k': 4, 's': 5}
        flat = {'base': 0.0, 'trees': [{'f': [2], 't': [0.0], 'l': [0], 'r': [0], 'm': [0], 'leaf': [1], 'v': [0.0]}]}
        lpr_tree = {'base': 2.0, 'trees': [{'f': [2, 0, 0], 't': [-1.0, 0, 0], 'l': [1, 0, 0], 'r': [2, 0, 0], 'm': [0, 0, 0], 'leaf': [0, 1, 1], 'v': [0, -1.5, 0.0]}]}
        scorer = {'phone_ids': {'TH': 0, 'IH': 1, 'NG': 2, 'K': 3}, 'threshold': 1.0, 'phone': lpr_tree, 'word': {'base': 8.0, 'trees': []},
                  'sentence': {'base': 9.0, 'trees': []}}
        return ps.Engine(lambda wav: logits, vocab, scorer, {'think': ['TH', 'IH1', 'NG', 'K']})

    def frames(self, seq):  # logits that put each token on its frames, blanks between
        lg = np.full((len(seq), 6), -8.0)
        for t, k in enumerate(seq):
            lg[t, k] = 4.0
        return lg

    def test_a_word_read_right_is_ok_and_one_read_as_sink_is_not(self):
        good = self.engine(self.frames([0, 1, 1, 0, 2, 2, 0, 3, 3, 0, 4, 4, 0])).score(np.zeros(16000, np.float32), 'Think.')
        self.assertEqual((good['total'], good['words'][0]['ok'], good['words'][0]['score']), (90, True, 80))
        bad = self.engine(self.frames([0, 5, 5, 0, 2, 2, 0, 3, 3, 0, 4, 4, 0])).score(np.zeros(16000, np.float32), 'Think.')
        th = bad['words'][0]['phones'][0]
        self.assertEqual((th['ph'], th['ok'], th['heard'], bad['words'][0]['ok']), ('TH', False, 's', False))  # θ heard as s

    def test_a_sentence_with_a_word_not_in_the_dictionary_or_a_number_is_left_to_omni(self):
        lg = self.frames([0, 1, 1, 0, 2, 2, 0, 3, 3, 0, 4, 4, 0])
        out = self.engine(lg).score(np.zeros(16000, np.float32), 'Think Zyxq')
        self.assertEqual((out['total'], out['unknown']), (None, ['Zyxq']))
        self.assertIsNone(self.engine(lg).score(np.zeros(16000, np.float32), 'Think 3 times')['total'])


if __name__ == '__main__':
    unittest.main()
