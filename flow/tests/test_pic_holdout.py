"""有图 / 无图对照 (the user 12-15 「全部按推荐」 via A0; handoff-1215/B2.md 第 8 节问题 2): on the 内测版, with a key on the
server, a share of (learner, word) pairs shows no picture anywhere; every rating says whether its back showed one and
whether the pair was held out. Off by default, on the main site, and without the key."""
import os, sys, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import next_service as nx, vocab_service as vs  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_word_images import WordImageBase  # noqa: E402


def salt_for(uid, name, held, pct=10):
    """A key under which this pair is (or is not) held out, so the cases do not hang on one value."""
    for k in range(1000):
        with patch.dict(os.environ, {'FLOW_EXP_SALT': f'k{k}'}):
            if vs.pic_held(uid, name, pct) == held:
                return f'k{k}'
    raise AssertionError('no key found')


class HoldOutTests(WordImageBase):
    def setUp(self):
        super().setUp()
        p = patch.object(nx, 'phase1', lambda: self.beta); p.start(); self.addCleanup(p.stop)
        self.beta = True

    def env(self, **kw):
        p = patch.dict(os.environ, kw); p.start(); self.addCleanup(p.stop)

    def test_off_unless_the_beta_has_both_the_share_and_the_key(self):
        self.assertEqual(vs.pic_holdout(), 0)                                    # nothing set: off
        self.env(FLOW_PIC_HOLDOUT='10')
        self.assertEqual(vs.pic_holdout(), 0)                                    # no key: off
        self.env(FLOW_EXP_SALT='k')
        self.assertEqual(vs.pic_holdout(), 10)
        self.beta = False
        self.assertEqual(vs.pic_holdout(), 0)                                    # the main site: off
        self.beta = True
        for bad in ('0', '25', 'ten', ''):
            with patch.dict(os.environ, {'FLOW_PIC_HOLDOUT': bad}):
                self.assertEqual(vs.pic_holdout(), 0, bad)

    def test_about_the_share_of_pairs_and_the_same_on_every_call(self):
        self.env(FLOW_PIC_HOLDOUT='10', FLOW_EXP_SALT='a-key')
        held = [vs.pic_held(1, f'w{k}') for k in range(4000)]
        self.assertTrue(0.08 < sum(held) / len(held) < 0.12, sum(held))
        self.assertEqual(held, [vs.pic_held(1, f'w{k}') for k in range(4000)])  # a word stays in or out
        self.assertNotEqual(held, [vs.pic_held(2, f'w{k}') for k in range(4000)])  # by learner and word, not by word

    def test_a_held_pair_shows_no_picture_anywhere(self):
        self.env(FLOW_PIC_HOLDOUT='10', FLOW_EXP_SALT=salt_for(1, 'apple', True))
        self.assertIsNone(self.card()['image'])                                  # the back and the list's square
        self.assertIsNone(vs.lookup_more(self.c, 1, 'apple').get('image'))      # 查词
        self.env(FLOW_EXP_SALT=salt_for(1, 'apple', False))
        self.assertEqual(self.card()['image']['w'], 'apple')

    def rating(self, **body):
        vs.rate(self.c, 1, {'id': self.cid, 'rating': 'good', **body})
        return self.c.execute('SELECT pic, pic_held FROM next_reviews ORDER BY id DESC LIMIT 1').fetchone()

    def test_each_rating_says_what_the_back_showed_and_whether_the_pair_was_held_out(self):
        self.assertEqual(tuple(self.rating(pic=1)), (1, None))                  # hold-out off: pic_held unknown
        self.assertEqual(tuple(self.rating()), (None, None))                    # an older page says nothing
        self.assertEqual(tuple(self.rating(pic=True)), (None, None))            # only 0 or 1
        self.env(FLOW_PIC_HOLDOUT='10', FLOW_EXP_SALT=salt_for(1, 'apple', True))
        self.assertEqual(tuple(self.rating(pic=0)), (0, 1))
        self.env(FLOW_EXP_SALT=salt_for(1, 'apple', False))
        self.assertEqual(tuple(self.rating(pic=1)), (1, 0))

    def test_the_page_sends_what_its_back_drew(self):
        js = (Path(vs.__file__).resolve().parent / 'public' / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8')
        self.assertIn("picShown = picHTML(c) ? 1 : 0;", js)
        self.assertIn('pic: picShown };', js)


if __name__ == '__main__':
    unittest.main()
