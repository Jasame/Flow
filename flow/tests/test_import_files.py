"""导入文件 (B4, 2026-12-15): a subtitle file is read in the browser into the paste box (71-import.js subtitleText /
subtitleParts) and the saved article remembers where it came from (import_service._origin), never the file itself.
The button shows on the 内测版 only (next_service.import_files, session.import_files)."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import import_service as imp
import next_service as nx

JS = Path(__file__).resolve().parents[1] / 'public/src/next/71-import.js'
BODY = ('The bus was late again this morning. Nobody at the stop seemed surprised. A woman next to me said it happens every '
        'week. I decided to walk instead. It took twenty minutes, but the weather was lovely. I might walk tomorrow too.')


def run_js(expr):
    if not shutil.which('node'):
        raise unittest.SkipTest('no node')
    src = JS.read_text(encoding='utf-8')
    start = src.index('  function subtitleText(')
    end = src.index('  function bindSubtitleFile(')
    prog = src[start:end] + f'\nprocess.stdout.write(JSON.stringify({expr}));'
    return json.loads(subprocess.run(['node', '-e', prog], capture_output=True, text=True, check=True).stdout)


class SubtitleParseTests(unittest.TestCase):
    SRT = ('\ufeff1\r\n00:00:01,000 --> 00:00:03,000\r\n<i>Hello there.</i>\r\n\r\n2\r\n00:00:03,500 --> 00:00:05,000\r\n'
           '- How are you?\r\n- [LAUGHS] Fine, thanks.\r\n\r\n3\r\n00:00:05,000 --> 00:00:06,000\r\nFine, thanks.\r\n\r\n'
           '4\r\n00:00:06,000 --> 00:00:08,000\r\n♪ Some words of a song ♪\r\n{\\an8}See you later.\r\n')
    VTT = ('WEBVTT\nKind: captions\nLanguage: en\n\nNOTE written by hand\nsecond line of the note\n\n'
           '00:01.000 --> 00:02.000 align:start\n<v Anna>Let&apos;s go now.</v>\n\ncue-2\n00:02.000 --> 00:03.500\n<c.yellow>It&amp;s late</c>, isn&#39;t it?\n')

    def test_srt(self):
        self.assertEqual(run_js(f'subtitleText({json.dumps(self.SRT)})'), 'Hello there. How are you? Fine, thanks. See you later.')

    def test_vtt_header_notes_and_tags(self):
        got = run_js(f'subtitleText({json.dumps(self.VTT)})')
        self.assertNotIn('WEBVTT', got); self.assertNotIn('note', got.lower()); self.assertNotIn('-->', got)
        self.assertIn('go now.', got); self.assertNotIn('<', got)

    def test_parts_keep_every_sentence_and_the_limit(self):
        text = ' '.join(f'Sentence number {i} is here.' for i in range(600))
        parts = run_js(f'subtitleParts({json.dumps(text)})')
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(x) <= 8000 for x in parts))
        self.assertEqual(' '.join(parts), text)
        self.assertTrue(all(x.endswith('.') for x in parts))


class OriginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'o.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute("INSERT INTO users(username,password) VALUES('learner','h')"); self.c.commit()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def save(self, origin):
        with patch('tts_service.start_pack'):
            return imp.save(self.c, 1, {'title': 'Buses', 'text': BODY, 'origin': origin})[0]

    def stored(self, pid):
        return json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (pid,)).fetchone()[0]).get('from')

    def test_origin_is_kept_with_the_file_name_only(self):
        r = self.save({'kind': 'subtitle', 'name': 'C:\\Users\\me\\films/Episode 1.srt'})
        self.assertEqual(self.stored(r['id']), {'kind': 'subtitle', 'name': 'Episode 1.srt'})
        self.assertEqual(imp.articles(self.c, 1)['items'][0]['from'], {'kind': 'subtitle', 'name': 'Episode 1.srt'})

    def test_unknown_origin_is_ignored(self):
        for bad in ({'kind': 'url', 'name': 'x'}, 'subtitle', None, {'name': 'a.srt'}):
            self.c.execute('DELETE FROM lab_packs'); self.c.commit()
            self.assertIsNone(self.stored(self.save(bad)['id']), bad)

    def test_switch_follows_the_channel(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
            self.assertTrue(nx.import_files())
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'prod'}):
            self.assertFalse(nx.import_files())


if __name__ == '__main__':
    unittest.main()
