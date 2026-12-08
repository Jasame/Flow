"""慢速朗读 (按场景学 第一期 播放条第二批, the 内测版 only): the narrations read slower by the voice itself are served from
audio/s075/<voice>/<id>.(m4a|mp4|json|aac) and audio/s060/…, listed in audio/index-slow.json, offered in a material's
audio.slow. Off the beta none of it is there."""
import json, os, sys, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx  # noqa: E402


class SlowAudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.root = Path(self.tmp.name)
        audio = root / 'audio'
        self.patches = [patch.object(app, 'DB', root / 't.db'), patch.object(app, 'DATA', root / 'data'), patch.object(nx, 'AUDIO_DIR', audio),
                        patch.dict(os.environ, {'FLOW_CHANNEL': 'beta', 'FLOW_COOKIE_SECURE': '0', 'FLOW_MEDIA_BASE': ''})]
        for p in self.patches:
            p.start()
        nx.phase1_use('')
        nx._SLOW.update(mtime=None, index={})
        for d in ('us-f', 's075/us-f', 's060/us-f', 's075/uk-m'):
            (audio / d).mkdir(parents=True)
        self.pack = 'campus-a2'
        (audio / 'us-f' / f'{self.pack}.m4a').write_bytes(b'\0\0\0\x18ftypM4A normal')
        (audio / 'us-f' / f'{self.pack}.json').write_text(json.dumps({'sentences': [{'s': 0, 'e': 1}]}))
        (audio / 'index.json').write_text(json.dumps({self.pack: ['us-f']}))
        (audio / 's075' / 'us-f' / f'{self.pack}.m4a').write_bytes(b'\0\0\0\x18ftypM4A slow75')
        (audio / 's075' / 'us-f' / f'{self.pack}.json').write_text(json.dumps({'sentences': [{'s': 0, 'e': 1.4}], 'speed': 0.75}))
        (audio / 's060' / 'us-f' / f'{self.pack}.m4a').write_bytes(b'\0\0\0\x18ftypM4A slow60')
        (audio / 'index-slow.json').write_text(json.dumps({self.pack: {'s075': ['us-f', 'uk-m', 'nope'], 's060': ['us-f']}, '../x': {'s075': ['us-f']}}))
        app.init()
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()
        for p in reversed(self.patches):
            p.stop()
        nx._SLOW.update(mtime=None, index={})
        self.tmp.cleanup()

    def call(self, path, headers=None):
        req = urllib.request.Request(f'http://127.0.0.1:{self.srv.server_address[1]}{path}', headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_the_index_lists_only_voices_that_exist_and_safe_names(self):
        self.assertEqual(nx.slow_index(), {self.pack: {'s075': ['us-f', 'uk-m'], 's060': ['us-f']}})

    def test_the_slow_files_are_served_like_the_normal_ones(self):
        st, body, h = self.call(f'/audio/s075/us-f/{self.pack}.m4a', {'Range': 'bytes=4-7'})
        self.assertEqual((st, body, h['Content-Type']), (206, b'ftyp', 'audio/mp4'))
        st, body, _ = self.call(f'/audio/s075/us-f/{self.pack}.mp4')
        self.assertEqual((st, body[-6:]), (200, b'slow75'))  # .mp4 is the same file, as narration has both
        self.assertEqual(self.call(f'/audio/s060/us-f/{self.pack}.m4a')[1][-6:], b'slow60')
        st, body, h = self.call(f'/audio/s075/us-f/{self.pack}.json')
        self.assertEqual((st, json.loads(body)['speed']), (200, 0.75))
        self.assertEqual(self.call(f'/audio/us-f/{self.pack}.m4a')[1][-6:], b'normal')  # the normal one is as before

    def test_what_is_not_there_or_not_a_name_is_404(self):
        for path in (f'/audio/s075/uk-f/{self.pack}.m4a', f'/audio/s075/us-f/nope.m4a', f'/audio/s060/uk-m/{self.pack}.m4a',
                     f'/audio/s090/us-f/{self.pack}.m4a', f'/audio/s075/us-f/..%2F{self.pack}.m4a', '/audio/s075/words/x.m4a'):
            self.assertEqual(self.call(path)[0], 404, path)

    def test_off_the_beta_there_is_none(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('')
            self.assertEqual(self.call(f'/audio/s075/us-f/{self.pack}.m4a')[0], 404)
            self.assertEqual(self.call(f'/audio/s075/us-f/{self.pack}.json')[0], 404)
            self.assertIsNone(nx.audio_file('us-f', self.pack, 'm4a', 's075'))
            self.assertEqual(self.call(f'/audio/us-f/{self.pack}.m4a')[0], 200)

    def test_a_material_offers_them_on_the_beta_only(self):
        c = app.db()
        try:
            body, st = nx.material(c, None, self.pack)
            self.assertEqual(st, 200)
            self.assertEqual(body['audio']['slow'], {'s075': ['us-f', 'uk-m'], 's060': ['us-f']})
            with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
                nx.phase1_use('')
                self.assertNotIn('slow', nx.material(c, None, self.pack)[0]['audio'])
        finally:
            c.close()


if __name__ == '__main__':
    unittest.main()
