"""单词 and 查词 on a tablet (语流 B2, B8's 平板 design 第 3 批, 2026-12-09): the list's filters by where a word is, and the
tablet's styles kept to the same conditions as the script's TABLET / TABLET_WIDE (00-head.js), so phones and computers
keep their pages."""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402
import next_service as nx  # noqa: E402

SRC = Path(__file__).resolve().parent.parent / 'public' / 'src' / 'next'


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'w.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h'))
        now = time.time()
        for text, state, stab, known, source in (('apple', 'new', None, 0, 'book'), ('river', 'review', 3.0, 0, 'book'),
                                                 ('stone', 'review', 40.0, 0, 'book'), ('cloud', 'new', None, 1, 'saved'),
                                                 ('wrong one', 'new', None, 0, 'mistake')):
            self.c.execute("INSERT INTO next_cards(user_id,text,norm,meaning,context,kind,created,due,state,stability,known,source) VALUES(1,?,?,?,?,?,?,?,?,?,?,?)",
                           (text, text, '意思', '', 'word', now, now, state, stab, known, source))
        self.c.commit()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def words(self, f):
        return sorted(x['text'] for x in nx.cards(self.c, 1, f=f)['items'])

    def test_new_learning_and_held(self):
        self.assertEqual(self.words('new'), ['apple'])           # not started, not marked 熟知
        self.assertEqual(self.words('learning'), ['river'])      # started, not held 3 weeks yet
        self.assertEqual(self.words('known'), ['cloud', 'stone'])  # marked 熟知, or held 3 weeks (card_out's mastered)
        self.assertEqual(self.words(''), ['apple', 'cloud', 'river', 'stone'])  # mistakes stay on 错题本

    def test_each_word_is_in_one_of_the_three(self):
        both = self.words('new') + self.words('learning') + self.words('known')
        self.assertEqual(sorted(both), self.words(''))


class StyleTests(unittest.TestCase):
    def test_the_tablet_styles_use_the_scripts_conditions(self):
        head = (SRC / '00-head.js').read_text(encoding='utf-8')
        css = re.sub(r'\s+', '', (SRC / '99-zy-words-tab.css').read_text(encoding='utf-8'))
        tablet = re.search(r"const TABLET = matchMedia\('([^']+)'\)", head).group(1)
        self.assertIn('@media' + tablet.replace(' ', '') + '{', css)
        self.assertIn('@media(pointer:coarse)and(min-width:960px)and(min-height:600px){', css)  # TABLET_WIDE

    def test_only_a_tablet_gets_the_tablet_markup(self):
        words = (SRC / '50-words.js').read_text(encoding='utf-8')
        look = (SRC / '51-lookup.js').read_text(encoding='utf-8')
        self.assertIn('const tab = TABLET.matches && !none, side = tab && TABLET_WIDE.matches;', words)
        self.assertIn("(tab ? wordPane : cardSheet)", words)  # phones and computers: the sheet, as before
        self.assertIn('const tab = TABLET.matches', look)
        # every rule of the file is for the tablet's classes, or inside a tablet's @media
        css = (SRC / '99-zy-words-tab.css').read_text(encoding='utf-8')
        outside = re.sub(r'@media[^{]+\{(?:[^{}]*\{[^{}]*\})*\s*\}', '', re.sub(r'/\*.*?\*/', '', css, flags=re.S))
        self.assertEqual([x.strip() for x in re.findall(r'([^{}]+)\{', outside)], ['.vh', '.wst'], outside)


class TileTests(unittest.TestCase):
    """The list's square of text (rowTile, the owner's 方案 A) never shows the word cut in two (A0 12-09: volunteer as
    「volunt / eer」): a word up to 6 letters whole, a longer one its longest piece if that is up to 5 letters, otherwise
    its first two letters; real roots stay as they were."""
    def tiles(self, cards):
        if not shutil.which('node'):
            raise unittest.SkipTest('no node')
        js = (SRC / '50-words.js').read_text(encoding='utf-8')
        f = js[js.index('  function rowTile(c) {'):]
        f = f[:f.index('\n  }\n') + 4]
        prog = ('const esc = s => String(s), TILE_TONE = () => "wtx-o", picOn = () => false, picSrc = () => "", picOf = () => null;\n' + f +
                f'\nconsole.log(JSON.stringify({json.dumps(cards)}.map(c => [...rowTile(c).matchAll(/<b>([^<]*)<\\/b>|wtx-one">([^<]*)</g)].map(m => m[1] || m[2]))));')
        return json.loads(subprocess.run(['node', '-e', prog], capture_output=True, text=True, check=True).stdout)

    def test_a_word_is_never_cut_in_two(self):
        got = self.tiles([{'kind': 'word', 'text': 'volunteer', 'tile_roots': ['volunt', 'eer']},
                          {'kind': 'word', 'text': 'account', 'tile_roots': ['ac', 'count']},
                          {'kind': 'word', 'text': 'Deadline', 'tile_roots': ['dead', 'line']},
                          {'kind': 'word', 'text': 'perspective', 'tile_roots': ['per', 'spect']},
                          {'kind': 'word', 'text': 'quietly', 'tile_roots': ['quiet']},
                          {'kind': 'word', 'text': 'useful', 'tile_roots': []},
                          {'kind': 'word', 'text': 'upset', 'tile_roots': ['up', 'set']},
                          {'kind': 'word', 'text': 'command', 'tile_roots': ['com', 'mand']},
                          {'kind': 'word', 'text': 'announce', 'tile_roots': ['an', 'nounce']}])
        self.assertEqual(got, [['Vo'], ['count'], ['dead'], ['per', 'spect'], ['quiet'], ['Us'], ['upset'], ['mand'], ['An']])


if __name__ == '__main__':
    unittest.main()
