"""Render the review summary with the real rating, undo and English translation code."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

SRC = Path(__file__).resolve().parents[1] / 'public/src/next'


@unittest.skipUnless(shutil.which('node'), 'requires Node.js')
class ReviewSummary(unittest.TestCase):
    def render(self, actions):
        review = (SRC / '60-review.js').read_text()
        i18n = (SRC / '00-i18n.js').read_text()
        script = i18n[:i18n.index('  function enTextNode')] + '\n'.join(p.read_text() for p in sorted(SRC.glob('01-en-*.js')))
        script += """
        async function run(actions) {
          const first = {items: []}, view = {querySelector: s => s === '.review' ? {querySelector: () => null, classList: {contains: () => false, add() {}}} : null}, HERE = '/review', location = {hash: HERE};
          const document = {body: {classList: {remove() {}}}, getElementById: () => null};
          const other = false, NAME = '', doneRing = '', REDUCED = true;
          const noop = () => {}, ask = noop, badge = noop, wideCard = noop, swipeOff = noop, activity = noop,
            haptic = noop, keys = noop, wordCounts = noop, tipSeen = noop, setTimeout = noop, easyBar = noop;
          const snapOwner = () => 1, rid = () => 'test', refreshHome = async () => {}, toast = msg => {
            if (!['已撤销，再答一次这一张'].includes(msg)) throw Error(msg);
          };
          const R = '/test', api = async () => ({items: [], card: {state: 'review'}, due: 0, new: 0});
          let c, shownMode, claim = null, picShown = null, undo = null, peek = null;
          const detailed = () => false;
        """
        script += review[review.index('  async function saveLearningAction'):review.index('  async function reviewView')]
        start = review.index('    const items = first.items.slice()')
        script += review[start:review.index('    const pos = () =>', start)]
        script += review[review.index('    const reviewOwner = snapOwner()'):review.index('    function easyBar(')]
        script += review[review.index('    async function more()'):review.index('    ask();\n  }', review.index('    async function more()'))]
        script += """
          for (const [id, mode, rating] of actions) {
            shownMode = mode;
            c = {id, mode, kind: 'word', state: 'review'};
            if (rating === 'undo') await takeBack();
            else if (rating === 'known') await known();
            else await rate(rating, 1000);
          }
          await more();
          const lines = view.innerHTML.split(/<[^>]*>/).map(x => x.trim()).filter(Boolean);
          console.log(JSON.stringify([lines.join(' '), lines.map(enText).join(' ')]));
        }
        run(""" + json.dumps(actions) + """).catch(e => {console.error(e); process.exitCode = 1;});
        """
        p = subprocess.run(['node'], input=script, capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_retry_known_and_spelling(self):
        zh, en = self.render([[1, 'spell', 'again'], [1, 'recognize', 'good'], [2, 'spell', 'hard'],
                              [3, 'spell', 'good'], [4, 'recognize', 'known']])
        self.assertIn('本轮答题 4 次', zh)
        self.assertIn('自评记得 1/1', zh)
        self.assertIn('拼对 1/3', zh)
        self.assertIn('手动标为熟知 1 次', zh)
        self.assertIn('4 attempts this round', en)
        self.assertIn('Recalled (self-rated) 1/1', en)
        self.assertIn('Spelled correctly 1/3', en)
        self.assertNotRegex(en, r'[一-鿿]')
        self.assertNotIn('%', zh)

    def test_undo_and_small_sample(self):
        zh, en = self.render([[1, 'spell', 'good'], [1, 'spell', 'undo'], [1, 'recognize', 'known'],
                              [1, 'recognize', 'undo'], [1, 'recall', 'hard']])
        self.assertIn('本轮答题 1 次', zh)
        self.assertIn('自评记得 0/1', zh)
        self.assertIn('1 attempt this round', en)
        self.assertIn('隔天', zh)
        self.assertNotRegex(zh, '熟知|拼对|全都记得|%')
        self.assertNotRegex(en, r'[一-鿿]')

    def test_one_spelling_attempt_only_counts_for_this_round(self):
        zh, en = self.render([[1, 'spell', 'good']])
        self.assertIn('拼对 1/1', zh)
        self.assertNotRegex(zh, '自评|记住了|全都记得|%')
        self.assertIn('Try again another day', en)

    def test_self_ratings_and_repeat(self):
        zh, en = self.render([[1, 'recall', 'again'], [1, 'recognize', 'hard'],
                              [2, 'cloze', 'easy'], [3, 'recognize', 'again']])
        self.assertIn('这一轮复习了 3 个', zh)
        self.assertIn('本轮答题 4 次', zh)
        self.assertIn('自评记得 1/4', zh)
        self.assertIn('1 card returns soon', en)
        self.assertNotRegex(en, r'[一-鿿]|%')

    def test_only_known(self):
        zh, en = self.render([[1, 'recognize', 'known']])
        self.assertIn('手动标为熟知 1 次', zh)
        self.assertNotRegex(zh, '答题|记住|隔天|/0|%')
        self.assertNotRegex(en, r'[一-鿿]|/0|%')

    def test_other_practice_is_not_spelling_or_self_rating(self):
        zh, en = self.render([[2, 'question', 'good']])
        self.assertIn('本轮答题 1 次', zh)
        self.assertNotRegex(zh, '自评|拼对|全都记得|%')
        self.assertNotRegex(en, r'[一-鿿]')
