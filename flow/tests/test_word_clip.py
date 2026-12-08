"""A word cut from its sprite as a small ADTS file with silence in front (word_clip.py, 2026-11-24): an iPhone waking its
audio lost the start of a word played from the middle of its sprite. The fixture sprite is tools/ui-fixtures; the
placement on a real sprite was measured in Chrome (the word starts 0.3 s in, plus its own onset; see the PR)."""
import json, shutil, sys, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app, vocab_service as vs, word_clip as wc  # noqa: E402

FIXTURE = ROOT.parent / 'tools' / 'ui-fixtures' / 'audio' / 'words'


def frames(data):
    """The ADTS frames of a clip: (header fields, payload); fails on anything that is not a clean ADTS stream."""
    out, i = [], 0
    while i < len(data):
        h = data[i:i + 7]
        assert h[0] == 0xFF and h[1] & 0xF6 == 0xF0, f'no ADTS sync at {i}'
        n = (h[3] & 3) << 11 | h[4] << 3 | h[5] >> 5
        out.append(({'profile': h[2] >> 6, 'sfi': h[2] >> 2 & 15, 'ch': (h[2] & 1) << 2 | h[3] >> 6, 'crc': not h[1] & 1}, data[i + 7:i + n]))
        i += n
    assert i == len(data)
    return out


class ClipTests(unittest.TestCase):
    def setUp(self):
        self.sprite = FIXTURE / 'us' / 'w000.m4a'
        self.word = json.loads((FIXTURE / 'index.json').read_text())['us']['drain']

    def test_a_words_quiet_tail_can_be_trimmed(self):
        full, trimmed = frames(wc.clip(self.sprite, self.word[1], self.word[2])), frames(wc.clip(self.sprite, self.word[1], self.word[2], trim=wc.TRIM))
        self.assertLessEqual(len(trimmed), len(full)); self.assertGreaterEqual(len(trimmed), len(full) - 1)  # at most one frame less
        self.assertEqual(wc.TRIM, 0.03)

    def test_a_clip_is_the_sprites_own_frames_as_adts_with_silence_in_front(self):
        buf, scale, offsets, sizes, starts, durs, prime, aot, sfi, ch = wc._tables(str(self.sprite), self.sprite.stat().st_mtime_ns)
        data = wc.clip(self.sprite, self.word[1], self.word[2])
        fs = frames(data)
        self.assertTrue(all(f[0] == {'profile': aot - 1, 'sfi': sfi, 'ch': ch, 'crc': False} for f in fs))
        payloads = {buf[o:o + n] for o, n in zip(offsets, sizes)}
        self.assertTrue(all(p in payloads for _, p in fs))  # nothing re-encoded: every frame is one of the sprite's
        seconds, frame = len(fs) * durs[0] / scale, durs[0] / scale
        length = self.word[2] - self.word[1]
        # the silence in front, the word, and at most the rest of the frame holding its end: short, for the 0.95 s rule
        self.assertGreaterEqual(seconds, wc.LEAD + length - frame)
        self.assertLessEqual(seconds, wc.LEAD + length + 2 * frame)
        shorter = frames(wc.clip(self.sprite, self.word[1], self.word[2], lead=0.1))
        self.assertAlmostEqual((len(fs) - len(shorter)) * frame, wc.LEAD - 0.1, delta=frame)  # ?lead= changes only the silence
        lead = 0
        while lead + 1 < len(fs) and fs[lead + 1][1] == fs[0][1]:
            lead += 1
        self.assertGreater(lead, 0)  # copies of one quiet frame make the silence in front

    def test_the_priming_note_is_read(self):
        self.assertEqual(wc._tables(str(self.sprite), self.sprite.stat().st_mtime_ns)[6], 2112)  # iTunSMPB, no edit list

    def test_odd_requests_are_refused(self):
        for s, e in ((0.9, 0.2), (0.5, 0.5), (-1, 0.5), (0, 9)):
            with self.assertRaises(ValueError):
                wc.clip(self.sprite, s, e)
        for lead in (0, 0.01, 0.5, 2):
            with self.assertRaises(ValueError):
                wc.clip(self.sprite, 0.2, 0.9, lead=lead)


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        words = Path(self.tmp.name) / 'words'
        shutil.copytree(FIXTURE, words)
        self.patches = [patch.object(vs, 'WORD_AUDIO_DIR', words), patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'),
                        patch.object(app, 'DATA', Path(self.tmp.name))]
        for p in self.patches:
            p.start()
        vs._WA.update(mtime=None); app.SECURE = False; app.init()
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()
        for p in reversed(self.patches):
            p.stop()
        vs._WA.update(mtime=None); self.tmp.cleanup()

    def get(self, path, headers=None):
        req = urllib.request.Request(f'http://127.0.0.1:{self.srv.server_address[1]}{path}', headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_the_audio_route_serves_a_clip(self):
        st, h, body = self.get('/audio/words/us/w000.aac?s=0.2&e=0.9')
        self.assertEqual((st, h['Content-Type']), (200, 'audio/aac'))
        self.assertEqual(body, wc.clip(vs.WORD_AUDIO_DIR / 'us' / 'w000.m4a', 0.2, 0.9, trim=wc.TRIM))  # the word's quiet tail trimmed
        self.assertIn('max-age', h['Cache-Control'])
        st, h, part = self.get('/audio/words/us/w000.aac?s=0.2&e=0.9', {'Range': 'bytes=0-1'})  # Safari asks for a range first
        self.assertEqual((st, part, h['Content-Range']), (206, body[:2], f'bytes 0-1/{len(body)}'))
        self.assertEqual(self.get('/audio/words/us/w000.mp4')[0], 200)  # the sprite itself, as before
        st, h, short = self.get('/audio/words/us/w000.aac?s=0.2&e=0.9&l=0.1')
        self.assertEqual((st, short), (200, wc.clip(vs.WORD_AUDIO_DIR / 'us' / 'w000.m4a', 0.2, 0.9, lead=0.1, trim=wc.TRIM)))
        self.assertLess(len(short), len(body))
        tag = json.loads(h['AIGC'])  # 隐式标识 of a cut clip: aigc_label.value() (its other fields are that module's own business)
        self.assertEqual((tag['Label'], tag['ContentProducer'], tag['ProduceID']), ('1', 'FlowLang', 'flow-words-us-w000'))

    def test_a_sentence_of_a_narration_is_cut_the_same_way(self):
        import next_service as nx
        voices = Path(self.tmp.name) / 'audio'; (voices / 'us-f').mkdir(parents=True)
        shutil.copy(FIXTURE / 'us' / 'w000.m4a', voices / 'us-f' / 'v5-science-b2-noise-cancelling.m4a')  # AAC in MP4, as narrations are
        with patch.object(nx, 'AUDIO_DIR', voices):
            st, h, body = self.get('/audio/us-f/v5-science-b2-noise-cancelling.aac?v=1&s=0.2&e=0.9')
            self.assertEqual((st, h['Content-Type']), (200, 'audio/aac'))
            self.assertTrue(frames(body))
            self.assertEqual(self.get('/audio/us-f/v5-science-b2-noise-cancelling.aac?v=1&s=0.2&e=60')[0], 404)  # longer than a sentence
            self.assertEqual(self.get('/audio/zz/v5-science-b2-noise-cancelling.aac?v=1&s=0.2&e=0.9')[0], 404)

    def test_a_whole_narration_says_it_is_synthetic_in_a_header(self):
        """隐式标识 of a whole narration, its .mp4 name and its slower copy: an AIGC header (the file is served as it is);
        the timing .json is not audio and has none."""
        import next_service as nx
        pid = 'v5-science-b2-noise-cancelling'
        voices = Path(self.tmp.name) / 'audio'
        for d in (voices / 'us-f', voices / 's075' / 'us-f'):
            d.mkdir(parents=True)
            shutil.copy(FIXTURE / 'us' / 'w000.m4a', d / (pid + '.m4a'))
        (voices / 'us-f' / (pid + '.json')).write_text('{"v":1}')
        with patch.object(nx, 'AUDIO_DIR', voices), patch.object(nx, 'phase1', lambda: True):
            for path, want in (('/audio/us-f/%s.m4a' % pid, 'flow-narration-us-f-' + pid),
                               ('/audio/us-f/%s.mp4' % pid, 'flow-narration-us-f-' + pid),
                               ('/audio/s075/us-f/%s.m4a' % pid, 'flow-narration-s075-us-f-' + pid)):
                st, h, body = self.get(path)
                self.assertEqual(st, 200, path)
                self.assertEqual(body, (FIXTURE / 'us' / 'w000.m4a').read_bytes(), path)  # bytes untouched
                tag = json.loads(h['AIGC'])
                self.assertEqual((tag['Label'], tag['ContentProducer'], tag['ProduceID']), ('1', 'FlowLang', want), path)
            st, h, _ = self.get('/audio/us-f/%s.json' % pid)
            self.assertEqual(st, 200)
            self.assertNotIn('AIGC', h)
            st, h, _ = self.get('/audio/us-f/v5-science-b2-missing.m4a')
            self.assertEqual(st, 404)
            self.assertNotIn('AIGC', h)

    def test_a_clip_that_cannot_be_cut_is_not_found(self):
        for path in ('/audio/words/us/w000.aac', '/audio/words/us/w000.aac?s=x&e=1', '/audio/words/us/w000.aac?s=0.9&e=0.2', '/audio/words/us/w000.aac?s=0.2&e=0.9&l=1',
                     '/audio/words/us/w999.aac?s=0.2&e=0.9', '/audio/words/zz/w000.aac?s=0.2&e=0.9', '/audio/words/us/../w000.aac?s=0.2&e=0.9'):
            self.assertEqual(self.get(path)[0], 404, path)


class AigcLabelTests(unittest.TestCase):
    """隐式标识 (aigc_label.mp4, 语流 12's format, 2026-11-25): a word sprite says in its own file that its voice is
    synthetic, and nothing of its audio changes: the same frames, the same clips cut from it."""
    def setUp(self):
        import aigc_label
        self.al = aigc_label
        self.tmp = tempfile.TemporaryDirectory()
        self.src = (FIXTURE / 'us' / 'w000.m4a').read_bytes()
        self.word = json.loads((FIXTURE / 'index.json').read_text())['us']['drain']

    def tearDown(self):
        self.tmp.cleanup()

    def file(self, name, data):
        p = Path(self.tmp.name) / name
        p.write_bytes(data)
        return p

    def same_audio(self, a, b):
        ta, tb = (wc._tables(str(p), p.stat().st_mtime_ns) for p in (a, b))
        frames = lambda t: [t[0][o:o + n] for o, n in zip(t[2], t[3])]
        self.assertEqual(frames(ta), frames(tb)); self.assertEqual(ta[6], tb[6])  # every frame, and the priming note
        self.assertEqual(wc.clip(a, self.word[1], self.word[2]), wc.clip(b, self.word[1], self.word[2]))

    def test_a_sprite_gets_the_label_in_its_free_space_and_keeps_its_audio(self):
        lab = self.al.mp4(self.src, 'flow-words-us-w000')
        tag = self.al.read_mp4(lab)
        self.assertEqual((tag['Label'], tag['ContentProducer'], tag['ProduceID']), ('1', 'FlowLang', 'flow-words-us-w000'))
        self.assertEqual(json.dumps(tag, separators=(',', ':')).encode('ascii'), self.al.value('flow-words-us-w000'))  # the value, as it is
        self.assertIsNone(self.al.read_mp4(self.src))
        self.assertEqual(len(lab), len(self.src))  # the free box after moov gave up the bytes: mdat did not move
        self.assertEqual(self.al.mp4(lab, 'other'), lab)  # once only
        self.same_audio(self.file('a.m4a', self.src), self.file('b.m4a', lab))

    def test_without_room_after_moov_the_chunk_offsets_move_with_the_audio(self):
        import struct
        data = bytearray(self.src)
        moov = next(k for k in self.al._kids(self.src, 0, len(self.src)) if k[0] == b'moov')
        free = next(k for k in self.al._kids(self.src, 0, len(self.src)) if k[0] == b'free')
        n = free[3] - free[1]
        del data[free[1]:free[3]]  # no free box: mdat right after moov
        stco = data.find(b'stco', moov[1], moov[3])
        count = struct.unpack('>I', data[stco + 8:stco + 12])[0]
        for k in range(count):
            p = stco + 12 + 4 * k
            data[p:p + 4] = (struct.unpack('>I', data[p:p + 4])[0] - n).to_bytes(4, 'big')
        tight = bytes(data)
        self.same_audio(self.file('a.m4a', self.src), self.file('t.m4a', tight))  # the stand-in is the same sprite
        lab = self.al.mp4(tight, 'flow-words-us-w000')
        self.assertGreater(len(lab), len(tight)); self.assertEqual(self.al.read_mp4(lab)['ProduceID'], 'flow-words-us-w000')
        self.same_audio(self.file('a2.m4a', self.src), self.file('l.m4a', lab))

    def test_a_file_whose_boxes_cannot_be_read_is_left_as_it_is(self):
        for bad in (b'', b'not an mp4 at all', self.src[:100]):
            self.assertEqual(self.al.mp4(bad, 'x'), bad)

    def test_the_old_sprites_are_labelled_by_a_script_and_once(self):
        import shutil, subprocess
        words = Path(self.tmp.name) / 'words'
        shutil.copytree(FIXTURE, words)
        tool = [sys.executable, str(ROOT.parent / 'tools' / 'label_word_audio.py'), str(words)]
        count = len(list(words.glob('*/*.m4a')))
        self.assertIn(f'to label: {count}', subprocess.run(tool, capture_output=True, text=True).stdout)
        self.assertIsNone(self.al.read_mp4((words / 'us' / 'w000.m4a').read_bytes()))  # counting writes nothing
        self.assertIn(f'labelled: {count}', subprocess.run(tool + ['--write'], capture_output=True, text=True).stdout)
        self.assertEqual(self.al.read_mp4((words / 'us' / 'w000.m4a').read_bytes())['ProduceID'], 'flow-words-us-w000')
        self.assertIn(f'already labelled: {count}', subprocess.run(tool, capture_output=True, text=True).stdout)


class FrontEndTests(unittest.TestCase):
    def test_iphones_play_the_clip_and_keep_the_sprite_to_fall_back_on(self):
        js = (ROOT / 'public' / 'src' / 'next' / '01-audio-offline.js').read_text(encoding='utf-8')
        self.assertIn("const WORD_CLIPS = /iPhone|iPad|iPod/.test(navigator.userAgent)", js)
        self.assertIn("`/audio/words/${ac}/${w[0]}.aac?s=${w[1]}&e=${w[2]}&l=${clipLead()}`", js)
        self.assertIn('if (w.fallback) { const n = CLIP.want = { ...w, fallback: null }; CLIP.element(w.fallback[0], w.fallback[1], w.fallback[2], w.text, w.onend, null, n); return; }', js)
        self.assertIn('/\\.aac(\\?|$)/.test(url)) return', js)  # never looked for in R2
        # Web Audio on iPhones: a 'playback' session (the ringer switch), named on the lock screen, rested after 20 s;
        # the browser voice stays the last resort of a failed clip (not TTS.say: that may be the server voice again)
        self.assertIn("if (this.session('playback') !== 'playback') { this.off = true; return false; }", js)
        self.assertIn("MS.claim('short', zhEn(title || '语流')", js)  # the lock screen's title in the page's language; self.assertIn('}, 20000);', js)
        # both lines failed: why first (SV.why, a word's own two lines; nothing about a voice where there is none), then the browser voice
        self.assertIn("if (TTS.ok) SV.why(/\\/audio\\/words\\//.test(w.src || '')", js)
        self.assertIn("code: off ? 'word_offline' : 'word_net'", js); self.assertIn('TTS.browser(w.text, w.onend);  // not TTS.say', js)
        self.assertIn("LEAD_DEFAULT = 0.2;", js); self.assertEqual((wc.LEAD, wc.LEADS), (0.2, (0.05, 0.4)))  # the page and the server agree
        self.assertIn("const LEADS = [0.1, 0.15, 0.2, 0.25, 0.3]", js)  # the choices in 我的 → 设置, all inside the server's range
        self.assertIn("this.mode() !== 'compat'", js)  # Web Audio unless 兼容模式 (我的 → 设置) is chosen
        me = (ROOT / 'public' / 'src' / 'next' / '81-me.js').read_text(encoding='utf-8')
        self.assertIn("WORD_CLIPS ? grow('meSound', '单词读音方式'", me)  # the switch the home-screen app can reach
        self.assertIn('this.letGo(); MS.release', js)  # a word clip lets its source go when it ends (Now Playing)
        # the learner's recordings (对比回放 of 今日好句 and of 跟读) play through it, beside the original
        for part in ('12-daily-line.js', '21-study-listen.js'):
            src = (ROOT / 'public' / 'src' / 'next' / part).read_text(encoding='utf-8')
            self.assertIn('CLIP.mine(', src, part); self.assertNotIn('new Audio(url)', src.replace('CLIP.mine(url)', ''), part)
        review = (ROOT / 'public' / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8')
        self.assertIn('CLIP.wordSrc(x)', review)  # the review prefetches the file a word will play


if __name__ == '__main__':
    unittest.main()
