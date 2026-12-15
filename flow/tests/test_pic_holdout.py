"""有图 / 无图对照 (the user 12-15 「全部按推荐」 via A0; Q1's review of #916): a comparison of 效果对比 (experiments.py)
within each learner — a share of their words goes without its picture everywhere, the rest keeps it. Who takes part is
experiments' alone: under 14, no age, a teacher, the switch off, after its end, or nothing listed — every picture.
Each rating says whether its back showed one (pic) and whether the pair was left out (pic_held)."""
import os, sys, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import experiments as ex, next_service as nx, vocab_service as vs  # noqa: E402
from test_word_images import WordImageBase  # noqa: E402

DAY = 86400


class HoldOutTests(WordImageBase):
    def setUp(self):
        super().setUp()
        self.beta = True
        self.now = time.time()
        self.entry = {'start': self.now - DAY, 'end': self.now + 30 * DAY, 'arms': ('within',), 'version': 1, 'share': 10}
        for p in (patch.object(nx, 'phase1', lambda: self.beta), patch.dict(ex.EXPERIMENTS, {vs.PIC_HOLDOUT: self.entry}),
                  patch.dict(os.environ, {'FLOW_EXPERIMENT_SALT': 'k0'})):
            p.start(); self.addCleanup(p.stop)
        self.c.execute("UPDATE users SET age_band='18+' WHERE id IN (1, 2)"); self.c.commit()

    def salt(self, held, uid=1, name='apple'):
        """A key under which this pair is (or is not) left out, so the cases do not hang on one value."""
        for k in range(1000):
            os.environ['FLOW_EXPERIMENT_SALT'] = f'k{k}'
            if vs.pic_pair(self.c, uid, name) == int(held):
                return
        raise AssertionError('no key found')

    def test_a_left_out_pair_shows_no_picture_anywhere_and_the_rest_do(self):
        self.salt(True)
        self.assertIsNone(self.card()['image'])                               # the back, the list's square, the details
        self.assertIsNone(vs.lookup_more(self.c, 1, 'apple').get('image'))    # 查词
        self.salt(False)
        self.assertEqual(self.card()['image']['w'], 'apple')

    def test_about_the_share_and_by_learner_and_word(self):
        mine = [vs.pic_pair(self.c, 1, f'w{k}') for k in range(3000)]
        self.assertTrue(0.07 < sum(mine) / len(mine) < 0.13, sum(mine))
        self.assertEqual(mine, [vs.pic_pair(self.c, 1, f'w{k}') for k in range(3000)])     # on every device the same
        self.assertNotEqual(mine, [vs.pic_pair(self.c, 2, f'w{k}') for k in range(3000)])  # not the same words for all
        self.entry['share'] = 60
        self.assertLess(sum(vs.pic_pair(self.c, 1, f'w{k}') for k in range(3000)) / 3000, 0.13)  # PIC_SHARE_MAX

    def everyone_keeps_the_picture(self, why):
        self.assertIsNone(vs.pic_pair(self.c, 1, 'apple'), why)
        self.assertEqual(self.card()['image']['w'], 'apple', why)
        self.assertIsNotNone(vs.lookup_more(self.c, 1, 'apple').get('image'), why)

    def test_who_does_not_take_part_sees_every_picture(self):
        self.salt(True)  # the pair that would be left out for someone taking part
        self.c.execute('INSERT INTO exp_optout(user_id, created) VALUES(1, ?)', (self.now,)); self.c.commit()
        self.everyone_keeps_the_picture('「参加效果对比」 switched off')
        self.c.execute('DELETE FROM exp_optout'); self.c.commit()
        for band in ('under14', None):
            self.c.execute('UPDATE users SET age_band=? WHERE id=1', (band,)); self.c.commit()
            self.everyone_keeps_the_picture(band or 'no age on record')
        self.c.execute("UPDATE users SET age_band='18+', role='teacher' WHERE id=1"); self.c.commit()
        self.everyone_keeps_the_picture('a teacher')
        self.c.execute("UPDATE users SET role='learner' WHERE id=1"); self.c.commit()
        self.entry['end'] = self.now - 1
        self.everyone_keeps_the_picture('it has ended')
        self.entry.update(start=self.now + DAY, end=self.now + 30 * DAY)
        self.everyone_keeps_the_picture('it has not begun')
        self.entry['start'] = self.now - DAY
        self.beta = False
        self.everyone_keeps_the_picture('the main site')
        self.beta = True
        with patch.dict(os.environ, {'FLOW_EXPERIMENT_SALT': ''}):
            self.assertIsNone(vs.pic_pair(self.c, 1, 'apple'))               # no key on the server
        with patch.dict(ex.EXPERIMENTS, {}, clear=True):
            self.everyone_keeps_the_picture('not listed: off (as it ships)')
        self.assertEqual(vs.pic_pair(self.c, 1, 'apple'), 1)                  # and taking part again: left out

    def test_it_ships_switched_off(self):
        src = Path(ex.__file__).read_text(encoding='utf-8')
        self.assertIn('EXPERIMENTS = {}', src)  # listing it, with its dates and share, is a change of its own

    def test_a_word_rated_before_it_began_keeps_its_picture(self):  # G1: only words new to the learner
        self.salt(True)
        self.rating()  # rated now; the comparison is made to begin after that
        self.entry['start'] = time.time() + 0.001; time.sleep(0.01)
        self.everyone_keeps_the_picture('rated before the start')
        self.assertEqual(self.rating(pic=1)[:2], (1, None))            # in the results as neither side
        self.c.execute('DELETE FROM next_reviews'); self.c.commit()
        self.assertEqual(vs.pic_pair(self.c, 1, 'apple'), 1)            # never rated before it: the pair counts

    def rating(self, **body):
        vs.rate(self.c, 1, {'id': self.cid, 'rating': 'good', **body})
        return tuple(self.c.execute('SELECT pic, pic_held, claim, view FROM next_reviews ORDER BY id DESC LIMIT 1').fetchone())

    def test_each_rating_says_what_the_back_showed_and_whether_the_pair_was_left_out(self):
        self.salt(True)
        self.assertEqual(self.rating(pic=0, claim='know', view='simple', mode='recognize'), (0, 1, 'know', 'simple'))
        self.salt(False)
        self.assertEqual(self.rating(pic=1, claim='fuzzy', view='detailed', mode='recall'), (1, 0, 'fuzzy', 'detailed'))
        self.assertEqual(self.rating(), (None, 0, None, None))          # an older page does not say
        self.assertEqual(self.rating(pic=True, claim='yes', view=1), (None, 0, None, None))  # only the options
        self.assertEqual(self.rating(claim='know', view='simple', mode='spell')[2:], (None, 'simple'))  # a spelling has no choice before it
        # not taking part: neither is kept (隐私和数据「多记什么」)
        self.c.execute('INSERT INTO exp_optout(user_id, created) VALUES(1, ?)', (self.now,)); self.c.commit()
        self.assertEqual(self.rating(pic=1, claim='know', view='simple'), (None, None, None, None))
        self.c.execute('DELETE FROM exp_optout')
        self.c.execute("UPDATE users SET age_band='under14' WHERE id=1"); self.c.commit()
        self.assertEqual(self.rating(pic=0, claim='know', view='simple'), (None, None, None, None))
        self.c.execute("UPDATE users SET age_band='18+' WHERE id=1"); self.c.commit()
        with patch.dict(ex.EXPERIMENTS, {}, clear=True):    # and as it ships, with no comparison listed
            self.assertEqual(self.rating(pic=1, claim='know', view='simple'), (None, None, None, None))

    def test_switching_off_empties_the_learners_own_groups_at_once(self):  # 隐私和数据「可以关掉」, B6
        self.salt(True)
        self.rating(pic=0, claim='know', view='simple', mode='recognize')
        self.c.execute('INSERT INTO next_reviews(user_id, card, rating, created, pic, pic_held) '
                       'SELECT 2, card, rating, created, 1, 0 FROM next_reviews'); self.c.commit()
        held = lambda uid: [tuple(r) for r in self.c.execute('SELECT pic, pic_held FROM next_reviews WHERE user_id=?', (uid,))]
        self.assertEqual(ex.set_switch(self.c, 1, {'on': True}), ({'on': True}, 200))
        self.assertEqual((held(1), held(2)), ([(0, 1)], [(1, 0)]))     # on: nothing changes
        self.assertEqual(ex.set_switch(self.c, 1, {'on': False}), ({'on': False}, 200))
        self.assertEqual((held(1), held(2)), ([(0, None)], [(1, 0)]))  # off: one's own, nobody else's; the review stays
        self.everyone_keeps_the_picture('switched off from the page')
        self.assertEqual(ex.set_switch(self.c, 1, {'on': True}), ({'on': True}, 200))
        self.assertEqual(held(1), [(0, None)])                         # on again: not brought back

    def test_a_round_writes_the_group_row_and_a_rating_does_not(self):
        self.rating(pic=1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM exp_assignments').fetchone()[0], 0)
        vs.queue(self.c, 1)
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT exp, arm, version FROM exp_assignments')], [('pic-holdout', 'within', 1)])

    def test_the_page_sends_what_its_back_drew(self):
        js = (Path(vs.__file__).resolve().parent / 'public' / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8')
        self.assertIn('picShown = picHTML(c) ? 1 : 0;', js)
        self.assertIn("pic: picShown,\n          claim: shownMode === 'spell' ? null : claim, view: detailed() ? 'detailed' : 'simple' }", js)


if __name__ == '__main__':
    unittest.main()
