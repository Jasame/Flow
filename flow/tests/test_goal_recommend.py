"""今日 by 学习目的 (r28 第 5 段, audit 7.1/7.2, PRODUCT-CHANGES 1): the first text suits the learner's goal when this
tier has one, on a short day one that fits the time first; two of the three suit it when the tier has that many, the
third is ranked as before; no level is skipped for a goal; a guest's goal (kept on the device, sent with the request)
ranks the same and is stored nowhere; 今日热点 is the newest at the learner's level, or one below. Counts come from the
corpus, never hard-coded."""
import copy, json, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx


class GoalRecommendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'g.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute("INSERT INTO users(id,username,password) VALUES(1,'learner','x')"); self.c.commit()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def learner(self, level, goal, minutes=30):
        nx.save_profile(self.c, 1, {'level': level, 'goal': goal, 'themes': [], 'minutes': minutes})

    def featured(self, level):
        return [p for _, p in nx._public_packs(self.c, level) if nx.featured(p) and not p.get('series')]

    def learn(self, ids):
        for i, pid in enumerate(ids):
            self.c.execute('INSERT OR IGNORE INTO next_progress VALUES(?,?,?,?)', (1, pid, 'check', time.time() - i))
        self.c.commit()

    def test_first_text_suits_the_goal_at_every_level(self):
        for goal in nx.GOAL_PURPOSES:
            for level in ('A2', 'B1', 'B2', 'C1'):
                self.learner(level, goal)
                suit = [p['id'] for p in self.featured(level) if nx.suits_goal(p, goal)]
                h = nx.home(self.c, 1)
                first = h['today'][0]
                self.assertEqual(first['level'], level, (goal, level))
                if suit:
                    self.assertIn(first['id'], suit, (goal, level))
                    self.assertEqual(first['reasons'][0], nx.GOAL_REASON[goal])
                self.assertEqual(len(h['today']), 3)
                self.assertFalse(any(nx.GOAL_REASON[goal] in m['reasons'] for m in h['today'][1:]))  # only the first says so

    def suited(self, h, level, goal):
        packs = {p['id']: p for _, p in nx._public_packs(self.c, level)}
        return sum(nx.suits_goal(packs[m['id']], goal) for m in h['today'])

    def test_two_of_three_suit_the_goal(self):
        self.learner('B1', 'work')  # learner3's case: 工作沟通 was shown no workplace text
        h = nx.home(self.c, 1)
        self.assertGreaterEqual(self.suited(h, 'B1', 'work'), 2)
        self.assertTrue(all(m['level'] == 'B1' for m in h['today']))
        self.assertTrue(all('workplace' in p['purposes'] for p in [next(p for _, p in nx._public_packs(self.c, 'B1') if p['id'] == m['id'])
                                                                     for m in h['today'][:2]]))
        for goal in nx.GOAL_PURPOSES:
            for level in ('A2', 'B1', 'B2', 'C1'):
                self.learner(level, goal)
                n = sum(nx.suits_goal(p, goal) for p in self.featured(level))
                self.assertGreaterEqual(self.suited(nx.home(self.c, 1), level, goal), min(2, n), (goal, level))

    def test_with_按学习记录推荐_off_today_reads_no_records(self):
        # B1 12-01: with the switch off today is ranked as before (featured first, newest first: the chosen level only),
        # not by the goal either; nothing from the records is read (the saved words, the serials) and what was learned
        # does not move the three (follows_records)
        self.learner('B1', 'work')
        nx.set_personalize(self.c, 1, {'on': False})
        with patch.object(nx, '_card_norms', side_effect=AssertionError('saved words read')), \
                patch.object(nx, 'series_list', side_effect=AssertionError('serials read')):
            before = [m['id'] for m in nx.home(self.c, 1)['today']]
        self.learn(before[:2])
        after = nx.home(self.c, 1)
        self.assertEqual([m['id'] for m in after['today']], before)
        nx.set_personalize(self.c, 1, {'on': True}); nx.set_personalize(self.c, 1, {'on': False})
        self.learner('B1', 'abroad')  # another goal: the same three, the goal does not rank them with the switch off
        self.assertEqual([m['id'] for m in nx.home(self.c, 1)['today']], before)

    def test_a_guests_goal_ranks_the_same_and_is_stored_nowhere(self):
        h = nx.home(self.c, None, 'B1', None, 'work')
        self.assertGreaterEqual(self.suited(h, 'B1', 'work'), 2)
        self.assertEqual(h['today'][0]['reasons'][0], nx.GOAL_REASON['work'])
        self.assertIsNone(h['profile'])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_profiles').fetchone()[0], 0)
        # through the address the page asks (02-shell.js refreshHome → guestQuery(true, true)); an unknown goal ranks as before
        q = lambda **k: nx.get(self.c, None, '/api/next/home', {k_: [v] for k_, v in k.items()})[0]
        self.assertEqual([m['id'] for m in q(level='B1', goal='work')['today']], [m['id'] for m in h['today']])
        self.assertEqual([m['id'] for m in q(level='B1', goal='bogus')['today']], [m['id'] for m in nx.home(self.c, None, 'B1')['today']])
        # signed in, the profile decides: the query's goal is not read (app.py drops it with the guest's level and themes)
        self.learner('B1', 'media')
        self.assertEqual(nx.home(self.c, 1, None, None, 'work')['today'][0]['reasons'][0], nx.GOAL_REASON['media'])

    def test_the_third_stays_at_the_level_when_one_text_suits(self):
        self.learner('A2', 'work')
        suit = [p['id'] for p in self.featured('A2') if nx.suits_goal(p, 'work')]
        self.learn(suit[1:])  # one A2 workplace text left: it comes first, the other two are A2 texts too, not B1 workplace ones
        h = nx.home(self.c, 1)
        self.assertEqual(h['today'][0]['id'], suit[0])
        self.assertTrue(all(m['level'] == 'A2' for m in h['today']))
        self.assertEqual(self.suited(h, 'A2', 'work'), 1)

    def test_no_level_is_skipped_for_a_goal(self):
        self.learner('A2', 'media')
        suit = [p['id'] for p in self.featured('A2') if nx.suits_goal(p, 'media')]
        self.assertTrue(suit)
        self.learn(suit)  # every A2 text for 影视新闻 learned: the next A2 text, not a B1 one that suits the goal
        first = nx.home(self.c, 1)['today'][0]
        self.assertEqual(first['level'], 'A2')
        self.assertNotIn(first['id'], suit)
        self.assertNotIn(nx.GOAL_REASON['media'], first['reasons'])

    def test_short_day_puts_a_text_that_fits_first(self):
        for minutes in (5, 10, 15):
            self.learner('B2', 'abroad', minutes)
            suit = [p for p in self.featured('B2') if nx.suits_goal(p, 'abroad')]
            fit = [p['id'] for p in suit if nx.read_fits(len(p['body'].split()), minutes)]
            first = nx.home(self.c, 1)['today'][0]
            if fit:
                self.assertIn(first['id'], fit, minutes)
            self.assertIn(first['id'], [p['id'] for p in suit])  # the goal still comes before the time

    def test_read_fits_follows_the_time_budget(self):
        # 今天这篇: 5 min → a glance (2), 10 → 6, 15 → 8 (core = words / 30 + 2); one minute over still fits
        self.assertTrue(nx.read_fits(380, 5))
        self.assertTrue(nx.read_fits(100, 10)); self.assertFalse(nx.read_fits(200, 10))
        self.assertTrue(nx.read_fits(200, 15)); self.assertFalse(nx.read_fits(300, 15))
        # 20 minutes and more: home() does not ask, the length does not decide there

    def test_guest_has_no_goal_line(self):
        h = nx.home(self.c, None, level='B1')
        self.assertEqual(len(h['today']), 3)
        self.assertFalse(any(r in nx.GOAL_REASON.values() for m in h['today'] for r in m['reasons']))

    def daily(self, day, level, purpose, age_days, kind='topic'):
        # the daily piece of the kind that replaces news (kind 'topic'); a news text from before the pause is shown nowhere
        p = copy.deepcopy(self.featured('B1')[0])
        p.update(id='daily-' + day, daily_day=day, purposes=[purpose], level='B2' if level == 'C1' else level, title='热点 ' + day)
        if kind:
            p['kind'] = kind
        p.pop('cefr', None)
        if level == 'C1':
            p['cefr'] = 'C1'
        self.c.execute('INSERT INTO lab_packs VALUES(?,NULL,?,?,?)', (p['id'], 'daily', json.dumps(p), time.time() - age_days * 86400))
        self.c.commit()

    def test_hotspot_is_at_the_learners_level(self):
        self.daily('2026-11-25', 'C1', 'news-commentary', 0)
        self.daily('2026-11-24', 'B2', 'expository', 1)
        self.daily('2026-11-23', 'B1', 'film-culture', 2)
        self.daily('2026-11-20', 'B1', 'workplace', 5)  # too old
        self.daily('2026-11-22', 'B1', 'film-culture', 3, kind=None)  # news, from before the pause: never shown
        self.learner('B1', 'media')
        news = nx.home(self.c, 1)['news']
        self.assertEqual(news['id'], 'daily-2026-11-23')
        self.assertEqual(news['reasons'], ['和你的目标相关'])
        self.learner('C1', 'work')
        news = nx.home(self.c, 1)['news']
        self.assertEqual(news['id'], 'daily-2026-11-25'); self.assertNotIn('和你的目标相关', news.get('reasons') or [])
        self.learner('A2', 'daily')  # nothing at A2 and nothing below it: no card
        self.assertIsNone(nx.home(self.c, 1)['news'])
        self.c.execute("DELETE FROM lab_packs WHERE id='daily-2026-11-24'"); self.c.commit()
        self.learner('B2', 'exam')  # this level's day failed: one level below
        self.assertEqual(nx.home(self.c, 1)['news']['id'], 'daily-2026-11-23')


if __name__ == '__main__':
    unittest.main()
