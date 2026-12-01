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
        ps._STATE.update(fails=0, until=0.0)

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

    def test_the_dictionary_keeps_the_first_pronunciation(self):
        with tempfile.NamedTemporaryFile('w', suffix='.dict', delete=False) as f:
            f.write("think TH IH1 NG K\nread R IY1 D\nread(2) R EH1 D\n")
        try:
            self.assertEqual(ps.read_dict(f.name), {'think': ['TH', 'IH1', 'NG', 'K'], 'read': ['R', 'IY1', 'D']})
        finally:
            os.unlink(f.name)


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

    def test_words_not_in_the_dictionary_are_left_out(self):
        out = self.engine(self.frames([0, 1, 0])).score(np.zeros(8000, np.float32), 'Zyxq')
        self.assertEqual((out['total'], out['unknown']), (None, ['Zyxq']))


if __name__ == '__main__':
    unittest.main()
