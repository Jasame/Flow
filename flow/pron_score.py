"""发音打分，本地模型加云端 (the owner's pick 2026-12-01; A0 approved the plan in the shared notes msi-gpu/pron-deploy-plan.md).
Scores and the sounds read wrong come from a model on our own server; Qwen-Omni still writes down what was said and
gives the tip (output_service / next_service, unchanged until they use this).

Two halves in one file:

- The engine and its service (`python3 pron_score.py serve`, systemd unit flow-pron on 香港, user www, memory and CPU
  capped): wav2vec2-xlsr-53-espeak (int8 ONNX, onnxruntime, no torch) gives frame log posteriors; a CTC forced alignment
  to the sentence's phones (CMU pronouncing dictionary) gives each phone's GOP features (log posterior of the right
  phone, of the best one, their difference, frames); three small tree models trained on speechocean762's train split
  (CC BY 4.0; never on learners' recordings: D2's rule) score each phone, word and the sentence. The model (303 MB)
  is FLOW_PRON_DIR/model.onnx (/opt/b7-pron); the rest ships with the site in corpus_data: pron-scorer.json (the
  trees, scorer_export.py on the int8 model's features), pron-vocab.json (the model's tokens), cmudict.dict with
  CMUDICT-LICENSE.txt (BSD). It listens on a unix socket only.
  Nothing is kept: a recording is scored and dropped.
- The client (score()): off unless FLOW_PRON_LOCAL=1 (the 内测版 first). The recording is decoded to 16 kHz mono by ffmpeg
  (at most 61 s) and sent to the socket, all within one deadline: FLOW_PRON_TIMEOUT seconds (4), or 0.6 x the
  recording's length when that is longer, at most 12 s (scoring takes ~0.4 x the length: 10.6 s took 4.4 s, A1 12-09; A0
  12-09). A long recording that still runs past it is not counted as the service failing; past it, the service
  missing or busy, or an error: None, and the caller goes on with Omni alone. A recording too short or too long, or a
  sentence with a word the dictionary does not have, is simply not scored here (not a failure). Three failures in a row
  (timeouts, no service, 5xx) and it is not asked for 10 minutes; then one request tries it before the others do.

Measured on 香港 2026-12-01 (2 cores, 1.2 GB cap): 1.31 s a sentence on average, P90 1.74 s, 0.81 GB.
"""
import base64, http.client, io, json, math, os, re, socket, subprocess, sys, threading, time, wave

SOCKET = '/run/flow-pron/pron.sock'
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'corpus_data')
MAX_SECONDS = 60
MAX_BODY = 4 * 1024 * 1024    # 60 s of 16 kHz 16-bit audio is 1.9 MB, 2.6 MB as base64
# ARPAbet (stress dropped, except AH0 / ER0) -> eSpeak IPA tokens of the model to try, in order (as the eval, gop.py)
IPA = {'AA': ['ɑː', 'ɑ'], 'AE': ['æ'], 'AH': ['ʌ'], 'AH0': ['ə'], 'AO': ['ɔː', 'ɔ'], 'AW': ['aʊ'], 'AY': ['aɪ'], 'B': ['b'],
       'CH': ['tʃ'], 'D': ['d'], 'DH': ['ð'], 'EH': ['ɛ'], 'ER': ['ɜː', 'ɝ'], 'ER0': ['ɚ', 'ə'], 'EY': ['eɪ'], 'F': ['f'],
       'G': ['ɡ', 'g'], 'HH': ['h'], 'IH': ['ɪ'], 'IY': ['iː', 'i'], 'JH': ['dʒ'], 'K': ['k'], 'L': ['l'], 'M': ['m'],
       'N': ['n'], 'NG': ['ŋ'], 'OW': ['oʊ'], 'OY': ['ɔɪ'], 'P': ['p'], 'R': ['ɹ', 'r'], 'S': ['s'], 'SH': ['ʃ'], 'T': ['t'],
       'TH': ['θ'], 'UH': ['ʊ'], 'UW': ['uː', 'u'], 'V': ['v'], 'W': ['w'], 'Y': ['j'], 'Z': ['z'], 'ZH': ['ʒ']}
WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")


# ---------------------------------------------------------------- the engine (numpy; onnxruntime only in Engine.load)

def base(ph):
    p = ''.join(ch for ch in ph if not ch.isdigit()).upper()
    return p + '0' if p in ('AH', 'ER') and ph.endswith('0') else p


def plain(ph):
    """The phone as the scorer's phone_ids know it: every stress digit dropped (evaluate.base in scorer_export.py)."""
    return ''.join(ch for ch in ph if not ch.isdigit()).upper()


def token_map(vocab):
    return {arpa: next((vocab[c] for c in cands if c in vocab), None) for arpa, cands in IPA.items()}


def align(lp, tokens, blank):
    """CTC Viterbi: for log posteriors lp (T x V) and the target tokens, the frames of each target."""
    import numpy as np
    T, L = lp.shape[0], len(tokens)
    S = 2 * L + 1
    ext = np.full(S, blank); ext[1::2] = tokens
    neg = -1e30
    dp = np.full((T, S), neg); bp = np.zeros((T, S), dtype=np.int8)
    dp[0, 0] = lp[0, blank]
    if S > 1:
        dp[0, 1] = lp[0, ext[1]]
    skip = np.zeros(S, dtype=bool)
    skip[3::2] = ext[3::2] != ext[1:-2:2]
    for t in range(1, T):
        prev = dp[t - 1]
        stack = np.vstack((prev, np.concatenate(([neg], prev[:-1])), np.where(skip, np.concatenate(([neg, neg], prev[:-2])), neg)))
        k = stack.argmax(0)
        dp[t] = stack[k, np.arange(S)] + lp[t, ext]
        bp[t] = k
    s = S - 1 if S == 1 or dp[T - 1, S - 1] >= dp[T - 1, S - 2] else S - 2
    frames = [[] for _ in range(L)]
    for t in range(T - 1, -1, -1):
        if s % 2 == 1:
            frames[s // 2].append(t)
        s -= int(bp[t, s])
    return [f[::-1] for f in frames]


def phone_features(lp, frames, tok, blank):
    if not frames:
        return None
    seg = lp[frames]
    nb = seg.copy(); nb[:, blank] = -1e30
    lpc = float(seg[:, tok].mean()); lpm = float(nb.max(1).mean())
    other = nb.copy(); other[:, tok] = -1e30
    o = int(other.mean(0).argmax())
    return {'lpc': lpc, 'lpm': lpm, 'lpr': lpc - lpm, 'dur': len(frames), 'other': o, 'other_lp': float(seg[:, o].mean())}


def predict(model, rows):
    """A tree model exported from scikit-learn's HistGradientBoostingRegressor (scorer_export.py): the sum of the trees."""
    out = []
    for x in rows:
        y = model['base']
        for t in model['trees']:
            k = 0
            while not t['leaf'][k]:
                v = x[t['f'][k]]
                k = (t['l'][k] if t['m'][k] else t['r'][k]) if v != v else (t['l'][k] if v <= t['t'][k] else t['r'][k])
            y += t['v'][k]
        out.append(y)
    return out


def read_dict(path):
    """CMU pronouncing dictionary (cmudict.dict: 'word P R O N', variants as word(2)): {word: first pronunciation}."""
    out = {}
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            parts = line.split('#', 1)[0].split()
            if len(parts) > 1 and '(' not in parts[0]:
                out.setdefault(parts[0].lower(), parts[1:])
    return out


class Engine:
    def __init__(self, logits, vocab, scorer, pron):
        """logits: wav (float32, 16 kHz) -> T x V logits; vocab: the model's {token: id}; scorer: scorer.json;
        pron: {word: [ARPAbet phones]}."""
        self.logits, self.scorer, self.pron = logits, scorer, pron
        self.blank = vocab.get('<pad>')
        self.inv = {v: k for k, v in vocab.items()}
        self.tmap = token_map(vocab)

    @classmethod
    def load(cls, folder, threads=2):
        import numpy as np, onnxruntime as ort
        try:  # onnxruntime has a telemetry component: nothing about a learner leaves this server (the unit also has no network)
            ort.disable_telemetry_events()
        except AttributeError:
            pass
        so = ort.SessionOptions(); so.intra_op_num_threads = threads; so.inter_op_num_threads = 1
        sess = ort.InferenceSession(os.path.join(folder, 'model.onnx'), sess_options=so, providers=['CPUExecutionProvider'])

        def logits(wav):
            x = (wav - wav.mean()) / np.sqrt(wav.var() + 1e-7)
            return sess.run(['logits'], {'input_values': x[None, :].astype(np.float32)})[0][0]
        read = lambda name: json.load(open(os.path.join(DATA, name), encoding='utf-8'))  # noqa: E731
        return cls(logits, read('pron-vocab.json'), read('pron-scorer.json'), read_dict(os.path.join(DATA, 'cmudict.dict')))

    def score(self, wav, text):
        """{total: 0-100 | None, words: [{w, score (0-100) | None, ok, phones: [{ph, ok, heard}]}], unknown: [words not
        in the dictionary]}. A word not in the dictionary is left out of the score (None)."""
        import numpy as np
        words = WORD.findall(text or '')
        lg = self.logits(np.asarray(wav, np.float32))
        lp = lg - lg.max(-1, keepdims=True); lp = lp - np.log(np.exp(lp).sum(-1, keepdims=True))
        seq, where, unknown = [], [], []
        for wi, w in enumerate(words):
            phs = self.pron.get(w.lower())
            if not phs:
                unknown.append(w)
                continue
            for pi, ph in enumerate(phs):
                t = self.tmap.get(base(ph))
                if t is not None:
                    seq.append(t); where.append((wi, pi, plain(ph), len(phs)))
        out = {'total': None, 'words': [{'w': w, 'score': None, 'ok': True, 'phones': []} for w in words], 'unknown': unknown}
        if unknown or re.search(r'\d', text or '') or not seq or lp.shape[0] < len(seq):
            return out  # a word the model cannot be aligned to would pull its neighbours' sounds off: Omni alone
        feats = [phone_features(lp, fr, tok, self.blank) for fr, tok in zip(align(lp, seq, self.blank), seq)]
        lprs = [f['lpr'] for f in feats if f]
        if not lprs:
            return out
        um, umin = float(np.mean(lprs)), float(np.min(lprs))
        ids, sc = self.scorer['phone_ids'], self.scorer
        rows, keep = [], []
        for (wi, pi, ph, wlen), f in zip(where, feats):
            if not f:
                continue
            one = [0.0] * len(ids); one[ids.get(ph, 0)] = 1.0
            rows.append([f['lpc'], f['lpm'], f['lpr'], f['dur'], math.log1p(f['dur']), f['other_lp'], pi, wlen, float(pi == wlen - 1), um, umin] + one)
            keep.append((wi, ph, f))
        c = predict(sc['phone'], rows)
        per_word = {}
        for (wi, ph, f), ci in zip(keep, c):
            per_word.setdefault(wi, []).append((ph, f, ci))
        wrows, wkeys = [], []
        for wi, items in sorted(per_word.items()):
            cs, ls = [x[2] for x in items], [x[1]['lpr'] for x in items]
            wrows.append([float(np.mean(cs)), float(np.min(cs)), float(np.mean(ls)), float(np.min(ls)), len(items)]); wkeys.append(wi)
            out['words'][wi]['phones'] = [{'ph': ph, 'ok': ci >= sc['threshold'],
                                           'heard': None if ci >= sc['threshold'] else self.inv.get(f['other'])} for ph, f, ci in items]
            out['words'][wi]['ok'] = all(p['ok'] for p in out['words'][wi]['phones'])
        wp = predict(sc['word'], wrows)
        for wi, v in zip(wkeys, wp):
            out['words'][wi]['score'] = int(round(max(0.0, min(10.0, v)) * 10))
        srow = [float(np.mean(c)), float(np.min(c)), float(np.mean(wp)), float(np.min(wp)), len(wav) / 16000, lp.shape[0] / max(1, len(c))]
        out['total'] = int(round(max(0.0, min(10.0, predict(sc['sentence'], [srow])[0])) * 10))
        return out


# ---------------------------------------------------------------- the service: a unix socket, one sentence at a time

def serve(folder, path):
    import socketserver
    from http.server import BaseHTTPRequestHandler
    import numpy as np
    engine, lock, room = Engine.load(folder), threading.Lock(), threading.BoundedSemaphore(2)  # one scoring, one waiting

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # nothing about a learner's sentence is written anywhere
            pass

        def do_POST(self):
            if self.path != '/score':
                return self._send(404, {'error': 'not found'})
            try:
                n = int(self.headers.get('Content-Length') or 0)
                if not 0 < n <= MAX_BODY:
                    return self._send(413, {'error': 'too large'})
                body = json.loads(self.rfile.read(n))
                pcm = np.frombuffer(base64.b64decode(body['pcm']), dtype='<i2').astype(np.float32) / 32768.0
                if not 0.2 * 16000 <= len(pcm) <= MAX_SECONDS * 16000 or not isinstance(body.get('text'), str) or len(body['text']) > 600:
                    return self._send(400, {'error': 'bad input'})
            except (ValueError, KeyError, TypeError):
                return self._send(400, {'error': 'bad input'})
            if not room.acquire(blocking=False):  # busy: the caller goes on with Omni rather than queue
                return self._send(503, {'error': 'busy'})
            try:
                with lock:  # one sentence at a time: the 2 cores are its whole share
                    result = engine.score(pcm, body['text'])
            except Exception as exc:  # noqa: BLE001 - an answer, not a dropped connection; no learner text in it
                print('pron_score engine:', type(exc).__name__, flush=True)
                return self._send(500, {'error': 'engine'})
            finally:
                room.release()
            return self._send(200, result)

        def _send(self, code, obj):
            data = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code); self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)

    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True

        def get_request(self):
            req, _ = super().get_request()
            return req, ('local', 0)  # BaseHTTPRequestHandler wants an address
    if os.path.exists(path):
        os.unlink(path)
    with Server(path, Handler) as srv:
        os.chmod(path, 0o660)
        srv.serve_forever()


# ---------------------------------------------------------------- the client (in the site's process)

_STATE = {'fails': 0, 'until': 0.0, 'trial': False}
_LOCK = threading.Lock()


def enabled():
    return os.getenv('FLOW_PRON_LOCAL', '').strip() == '1'


LONG_CAP = 12.0  # seconds a long recording may take to be scored


def _timeout():
    try:
        return max(0.5, float(os.getenv('FLOW_PRON_TIMEOUT', '4')))
    except ValueError:
        return 4.0


class _Conn(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__('localhost', timeout=timeout)
        self.unix_path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.unix_path)


class Skip(Exception):
    """Not scored here, and not the service's fault: the caller uses Omni alone."""


def decode(raw, timeout=5):
    """Any recording the site accepts (webm, ogg, mp4, wav, mp3) -> 16 kHz mono 16-bit PCM (ffmpeg, through pipes, at
    most MAX_SECONDS + 1 of it, reading nothing but the pipe)."""
    p = subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-protocol_whitelist', 'pipe', '-i', 'pipe:0',
                        '-t', str(MAX_SECONDS + 1), '-ac', '1', '-ar', '16000', '-f', 's16le', 'pipe:1'],
                       input=raw, capture_output=True, timeout=timeout)
    if p.returncode or not p.stdout:
        raise Skip('decode')
    return p.stdout


def _admit(now):
    """May this request ask the service? Not while resting; after a rest, one request tries before the others."""
    with _LOCK:
        if now < _STATE['until']:
            return False
        if _STATE['until']:  # the rest is over: this one is the trial, the rest wait for its answer
            if _STATE['trial']:
                return False
            _STATE['trial'] = True
        return True


def _outcome(ok, now):
    with _LOCK:
        if ok:
            _STATE.update(fails=0, until=0.0, trial=False)
            return
        _STATE['fails'] += 1
        if _STATE['trial'] or _STATE['fails'] >= 3:
            _STATE.update(fails=0, until=now + 600, trial=False)


def score(raw, text):
    """The local score of a recording (raw bytes) of text, or None (off, resting after failures, busy, not a recording
    or sentence it scores, or no answer within the deadline): the caller then uses Omni's alone."""
    now = time.time()
    if not enabled() or not isinstance(text, str) or len(text) > 600 or not _admit(now):
        return None
    deadline = now + _timeout()
    long = False
    try:
        pcm = decode(raw, timeout=max(0.5, deadline - time.time()))
        if not 0.2 * 16000 * 2 <= len(pcm) <= MAX_SECONDS * 16000 * 2:
            raise Skip('length')
        secs = len(pcm) / 32000
        long = 0.6 * secs > _timeout()
        deadline = max(deadline, now + min(LONG_CAP, 0.6 * secs))  # a long sentence takes longer to score
        body = json.dumps({'text': text, 'pcm': base64.b64encode(pcm).decode()})
        left = deadline - time.time()
        if left <= 0:
            raise TimeoutError('deadline')
        conn = _Conn(os.getenv('FLOW_PRON_SOCKET', SOCKET), left)
        try:
            conn.request('POST', '/score', body, {'Content-Type': 'application/json'})
            r = conn.getresponse()
            data = json.loads(r.read())
        finally:
            conn.close()
        if r.status in (400, 413, 503):  # the input, or busy: not the service failing
            raise Skip('status %s' % r.status)
        if r.status != 200 or not isinstance(data, dict):
            raise ValueError('status %s' % r.status)
        _outcome(True, now)
        return data
    except TimeoutError as exc:
        if not long:
            _outcome(False, now)
            print('pron_score:', type(exc).__name__, str(exc)[:80], flush=True)
            return None
        with _LOCK:  # a long recording ran out of time: not the service failing, no rest (A0 12-09)
            if _STATE['trial']:
                _STATE['trial'] = False
        return None
    except Skip:
        with _LOCK:
            if _STATE['trial']:  # a trial that could not tell: let the next request try
                _STATE['trial'] = False
        return None
    except (OSError, ValueError, subprocess.SubprocessError, http.client.HTTPException) as exc:
        _outcome(False, now)
        print('pron_score:', type(exc).__name__, str(exc)[:80], flush=True)
        return None


if __name__ == '__main__':
    if sys.argv[1:2] == ['serve']:
        serve(os.getenv('FLOW_PRON_DIR', '/opt/b7-pron'), os.getenv('FLOW_PRON_SOCKET', SOCKET))
    else:
        print(__doc__)
