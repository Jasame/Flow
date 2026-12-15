"""拼写题的评分 (A0 12-15; B2.md 第 2 节发现 7): written but wrong is hard, not again — not spelling a word is not
forgetting what it means; right (either spelling of a UK/US pair) is good; nothing written (不会) is again. The page
grades it (60-review.js spellRating); run here in node with the page's own pairs and spellingKey."""
import json, shutil, subprocess, unittest
from pathlib import Path

JS = Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next' / '60-review.js'


def part(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i)]


class SpellRatingTests(unittest.TestCase):
    def test_a_wrong_spelling_is_hard_and_only_nothing_written_is_again(self):
        if not shutil.which('node'):
            self.skipTest('no node')
        src = JS.read_text(encoding='utf-8')
        prog = (part(src, 'const SPELLING_PAIRS = [', '  function spellCuePattern(') +
                'const cases = ' + json.dumps([['commute', 'commute'], ['Commute', 'commute'], ['colour', 'color'],
                                               ['color', 'colour'], ['comute', 'commute'], ['banana', 'commute'],
                                               ['practise', 'practice'], ['', 'commute']]) + ';\n'
                'console.log(JSON.stringify(cases.map(([g, w]) => spellRating(g.toLowerCase(), w))));')
        got = json.loads(subprocess.run(['node', '-e', prog], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got, ['good', 'good', 'good', 'good', 'hard', 'hard', 'hard', 'again'])
        # the result page grades with it, nothing else decides the rating
        self.assertIn('const r = spellRating(got, want)', src)


if __name__ == '__main__':
    unittest.main()
