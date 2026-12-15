"""内置题选项均衡 (B4, A2.md 5.11, 2026-12-15).

Position: the built-in reading questions put the answer at B in 38% of the v5 questions (chance is 25%). The data keeps
its order (learners' old answers are option numbers), and the page shows each question's options in an order fixed by
the text's id and the question's number (00-head.js optionOrder): here the answer's place on screen comes out even.
Length: an answer much longer than every other option gives itself away. Editors rewrite those in batches; until they
are done the count may only go down (LONG_NOW)."""
import collections, glob, json, shutil, subprocess, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

HEAD = ROOT / 'public/src/next/00-head.js'


def questions():
    """(group, pack id, index, question) of every built-in four-option reading question."""
    def packs(x):
        if isinstance(x, dict):
            if isinstance(x.get('questions'), list) and x.get('id'):
                yield x
            for v in x.values():
                yield from packs(v)
        elif isinstance(x, list):
            for v in x:
                yield from packs(v)
    groups = {'v5': [f for f in glob.glob(str(ROOT / 'corpus_data/v5/*.json')) if 'EXAMPLE' not in f],
              'graded': [str(ROOT / 'corpus_data/graded-packs.json')], 'revised': [str(ROOT / 'corpus_data/revised-packs.json')]}
    for g, fs in groups.items():
        for f in sorted(fs):
            for p in packs(json.loads(Path(f).read_text(encoding='utf-8'))):
                for k, q in enumerate(p['questions']):
                    if isinstance(q, dict) and isinstance(q.get('answer'), int) and len(q.get('options') or []) == 4:
                        yield g, p['id'], k, q


def long_answer(q):
    lens = [len(o) for o in q['options']]
    a = lens.pop(q['answer'])
    return a >= 1.3 * max(lens)


class PositionTests(unittest.TestCase):
    def orders(self, keys):
        if not shutil.which('node'):
            raise unittest.SkipTest('no node')
        src = HEAD.read_text(encoding='utf-8')
        start = src.index('  function optionOrder(')
        end = src.index('\n  }\n', start) + 4
        prog = src[start:end] + f'\nprocess.stdout.write(JSON.stringify({json.dumps(keys)}.map(k => optionOrder(k, 4))));'
        return json.loads(subprocess.run(['node', '-e', prog], capture_output=True, text=True, check=True).stdout)

    def test_order_is_a_fixed_permutation(self):
        a, b = self.orders(['v5-x:0', 'v5-x:0'])
        self.assertEqual(a, b)
        self.assertEqual(sorted(a), [0, 1, 2, 3])

    def test_answers_land_evenly_on_screen(self):
        qs = list(questions())
        orders = self.orders([f'{pid}:{k}' for _, pid, k, _ in qs])
        for g in ('v5', 'graded', 'revised'):
            at = collections.Counter(o.index(q['answer']) for (gg, _, _, q), o in zip(qs, orders) if gg == g)
            n = sum(at.values())
            for pos in range(4):
                # a fair shuffle of n answers lands within three standard deviations of a quarter at every letter
                self.assertLess(abs(at[pos] / n - 0.25), 3 * (0.25 * 0.75 / n) ** 0.5, (g, dict(at)))


class PagesTests(unittest.TestCase):
    # every page that shows the built-in reading and listening questions: 理解, 先盲听, a reading mistake in review, the
    # 能力 test; each must show them through optionOrder and send the option's own number
    PAGES = {'23-study-check.js': 'data-o="${j}"', '21-study-listen.js': 'data-bf="${j}"',
             '60-review.js': 'data-o="${k}"', '48-radar.js': 'data-o="${j}"'}

    def test_pages_use_the_fixed_order(self):
        for name, button in self.PAGES.items():
            src = (ROOT / 'public/src/next' / name).read_text(encoding='utf-8')
            line = next((l for l in src.splitlines() if 'optionOrder(' in l and button in l), None)
            self.assertIsNotNone(line, name)
            self.assertNotIn("'ABCD'[j]", line, name)  # the letter is the place on screen, not the option's number


class LengthTests(unittest.TestCase):
    # how many answers are 30%+ longer than every other option (569 v5 on 12-15, less batch 1's 50, batch 2's 104, batch 3's 106, batch 4's 105, batch 5's 104 and batch 6's 100: none left); lower these as batches land
    LONG_NOW = {'v5': 0, 'graded': 36, 'revised': 39}

    def test_long_answers_only_go_down(self):
        got = collections.Counter(g for g, _, _, q in questions() if long_answer(q))
        for g, most in self.LONG_NOW.items():
            self.assertLessEqual(got[g], most, g)


class GuesserTests(unittest.TestCase):
    """G1 12-15: a guesser who only takes the longest, the shortest or a middle-length option does no better than chance (plus 1.96
    standard errors) on the rewritten questions (tools/guess_check.py; the whole bank is over until the batches land)."""
    def setUp(self):
        sys.path.insert(0, str(ROOT.parent / 'tools'))
        import guess_check
        self.g = guess_check

    def test_rewritten_questions_cannot_be_guessed_by_length(self):
        rows = [r for r in self.g.bank() if r[2].get('rev', 1) > 1]
        self.assertGreaterEqual(len(rows), 569)
        for kind, part in {'all': rows, **self.g.by_type(rows)}.items():  # each type too: main-idea answers must not all be the longest
            if kind != 'all' and len(part) < self.g.MIN_TYPE:
                continue
            got = self.g.report(part)
            for guesser in ('longest', 'shortest', 'middle'):
                rate, limit = got[guesser]
                self.assertLessEqual(rate, limit, (kind, guesser))

    def test_the_guessers(self):
        q = {'options': ['aa', 'bbbb', 'cccc', 'd'], 'answer': 1}
        self.assertEqual(self.g.hits(q, 'the bbbb')['longest'], 0.5)  # two equally long: half a hit
        self.assertEqual(self.g.hits(q, 'the bbbb')['shortest'], 0)
        self.assertEqual(self.g.hits(q, 'the bbbb')['overlap'], 1)
        self.assertEqual(self.g.hits(q, '')['middle'], 0)
        self.assertEqual(self.g.hits({**q, 'answer': 0}, '')['middle'], 1)
        self.assertEqual(self.g.hits({'options': ['a', 'b', 'c', 'd'], 'answer': 0}, '')['middle'], 0.25)  # all equal: at random
        self.assertGreater(*self.g.report([('p', 0, {'options': ['a', 'b', 'c', 'dddd'], 'answer': 3}, '')] * 50)['longest'])


if __name__ == '__main__':
    unittest.main()
