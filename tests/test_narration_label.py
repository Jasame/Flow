"""隐式标识 on narration recordings (A0 12-08): new ones are labelled by tools/gen_audio.py, old ones by
tools/label_narration_audio.py (dry run by default, --write only with a backup), and tools/narration_pack.py refuses to
pack a recording without the label. ProduceID: flow-pack-<id>, slow ones flow-pack-<s075|s060>-<id>."""
import importlib.util, io, shutil, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'flow'))
import aigc_label  # noqa: E402

SAMPLE = ROOT / 'tools/qa-audio/dialog.m4a'


def load(name, argv=None):
    s = importlib.util.spec_from_file_location(name, ROOT / 'tools' / f'{name}.py')
    m = importlib.util.module_from_spec(s)
    with patch.object(sys, 'argv', argv or [name]):
        s.loader.exec_module(m)
    return m


class NarrationLabelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.audio = Path(self.tmp.name) / 'audio'
        for rel in ('us-f/v5-life-b2-food-photos.m4a', 'uk-m/tem4-dict-01.m4a', 's075/us-f/v5-life-b2-food-photos.m4a'):
            (self.audio / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SAMPLE, self.audio / rel)
        (self.audio / 'us-f/v5-life-b2-food-photos.json').write_text('{}')
        self.lab = load('label_narration_audio')

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = self.lab.main([str(self.audio), *args])
        return code, out.getvalue()

    def test_dry_run_changes_nothing(self):
        before = {f: f.read_bytes() for f in self.audio.rglob('*.m4a')}
        code, out = self.run_main('--dry-run')
        self.assertEqual(code, 0)
        self.assertIn('to label: 3', out)
        self.assertEqual(before, {f: f.read_bytes() for f in self.audio.rglob('*.m4a')})

    def test_write_needs_a_backup(self):
        with self.assertRaises(SystemExit):
            self.run_main('--write')

    def test_write_labels_keeps_a_backup_and_skips_next_time(self):
        backup = Path(self.tmp.name) / 'backup'
        code, out = self.run_main('--write', '--backup', str(backup))
        self.assertEqual(code, 0, out)
        got = {f.relative_to(self.audio).as_posix(): aigc_label.read_mp4(f.read_bytes())['ProduceID'] for f in self.audio.rglob('*.m4a')}
        self.assertEqual(got, {'us-f/v5-life-b2-food-photos.m4a': 'flow-pack-v5-life-b2-food-photos',
                               'uk-m/tem4-dict-01.m4a': 'flow-pack-tem4-dict-01',
                               's075/us-f/v5-life-b2-food-photos.m4a': 'flow-pack-s075-v5-life-b2-food-photos'})
        self.assertEqual((backup / 's075/us-f/v5-life-b2-food-photos.m4a').read_bytes(), SAMPLE.read_bytes())
        self.assertEqual((self.audio / 'us-f/v5-life-b2-food-photos.json').read_text(), '{}')  # timings untouched
        self.assertIn('already labelled: 3', self.run_main('--dry-run')[1])

    def test_gen_audio_uses_the_same_produce_id(self):
        gen = load('gen_audio', ['gen_audio.py', str(ROOT / 'flow'), '/nowhere', '/nowhere'])
        for pid, slow in (('v5-a-b', ''), ('v5-a-b', 's060')):
            self.assertEqual(gen.produce_id(pid, slow), self.lab.produce_id(pid, slow))

    def test_pack_refuses_unlabelled_recordings(self):
        pack = load('narration_pack')
        out = Path(self.tmp.name) / 'pack'
        with self.assertRaises(SystemExit) as e:
            pack.main(['--voices', 'us-f', str(self.audio), str(out), 'test-pack', 'v5-life-b2-food-photos'])
        self.assertIn('no AIGC label', str(e.exception))


if __name__ == '__main__':
    unittest.main()
