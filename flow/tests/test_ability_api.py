"""能力页新版's data (G1-rules §6.4): GET /api/next/radar?v=2, and the new state of a grammar point in the graph, on its
page and after an answer. The 内测版 only, and only for a page that asks; the rules themselves are in test_ability_rules."""
import datetime, itertools, json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, ability_radar as ar, evidence_rules as ER, event_service as ev, grammar_bank as GB, history_service as hs, next_service as nx  # noqa: E402

HOUR, DAY = 3600, 86400
NOW = 1797300000.0  # 2026-12-15 10:00 in China
P = 'tense-perfect'
SKILLS = ['listening', 'reading', 'vocab', 'grammar', 'speaking', 'writing']


class Db(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.beta = patch.object(nx, 'phase1', return_value=True).start()
        for p in (patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name))):
            p.start()
        self.addCleanup(patch.stopall)
        self.clock = patch('time.time', return_value=NOW).start()
        app.init()
        self.c = app.db(); self.addCleanup(self.c.close)
        self.c.execute("INSERT INTO users(username,password) VALUES('lin','x')"); self.c.commit()
        self.uid = 1
        nx.save_profile(self.c, self.uid, {'level': 'B1', 'goal': 'abroad', 'themes': [], 'minutes': 20})

    def get(self, path, uid=1, **q):
        out, code = nx.get(self.c, uid, '/api/next/' + path, {k: [v] for k, v in q.items()})
        self.assertEqual(code, 200)
        return out

    def radar(self):
        return self.get('radar', v='2')

    def dim(self, skill):
        return next(d for d in self.radar()['dims'] if d['id'] == skill)

    def questions(self, node=P):
        return [(r['id'], r['answer']) for r in self.c.execute("SELECT id, answer FROM questions WHERE node=? AND status='published' ORDER BY id", (node,))]

    def answer(self, n, right=True, at=NOW, node=P, **more):
        """The n-th question of a point, given in a mixed round and answered there with no help."""
        self.clock.return_value = at
        qid, key = self.questions(node)[n]
        ev.issue(self.c, self.uid, 'mix', [GB.keys(qid)])
        out, code = nx.node_answer(self.c, self.uid, {'question': qid, 'choice': key if right else (key + 1) % 4, 'from': 'mix', 'assisted': False, **more})
        self.assertEqual((code, out['correct']), (200, right))
        return out

    def state(self, node=P):
        return next(v for t in self.get('graph')['topics'] for v in t['nodes'] if v['id'] == node)['state']

    def record(self, skill, levels, at=NOW):
        idx = ar.ladder_index({b: r / n for b, (r, n) in levels.items()})
        ar.record(self.c, self.uid, skill, idx, {'levels': {b: {'right': r, 'of': n} for b, (r, n) in levels.items()}}, now=at)


class SwitchTests(Db):
    def test_only_the_beta_and_only_a_page_that_asks_gets_the_new_shape(self):
        self.assertNotIn('v', self.get('radar'))          # an older page on the 内测版
        self.assertEqual(self.radar()['v'], 2)
        self.beta.return_value = False
        old = self.get('radar', v='2')
        self.assertNotIn('v', old); self.assertIn('score', old['dims'][0])
        g = self.get('graph')
        self.assertNotIn('points', g)
        self.assertFalse([v for t in g['topics'] for v in t['nodes'] if 'state' in v] + [v for b in g['route'] for v in b['nodes'] if 'state' in v])
        self.assertNotIn('state', self.get('node', id=P))
        self.assertNotIn('state', self.answer(0))

    def test_no_number_out_of_100_and_no_sentence_leaves_the_server(self):
        self.record('reading', {'A2': (3, 4), 'B1': (2, 4)}); self.answer(0)
        seen = []

        def walk(x, path):
            if isinstance(x, dict):
                for k, v in x.items():
                    self.assertNotIn(k, ('score', 'index', 'idx', 'prev_score', 'history', 'note', 'tip'), path)
                    self.assertFalse(k in ('lo', 'hi') and path[-1] != 'size', path)
                    walk(v, path + [k])
            elif isinstance(x, (list, tuple)):
                for v in x:
                    walk(v, path)
            elif isinstance(x, str) and any('一' <= ch <= '鿿' for ch in x):
                seen.append(path[-1])
        walk(self.radar(), [''])
        self.assertEqual(set(seen), {'label'})  # the skills' names, as before


class RadarTests(Db):
    def test_a_new_learner_is_offered_one_test_first(self):
        r = self.radar()
        self.assertEqual([(d['id'], d['state'], d['range'], d['goal_status'], d['change']) for d in r['dims']], [(k, 'untested', None, None, None) for k in SKILLS])
        self.assertEqual((r['focus'], r['next']), ({'dim': 'vocab', 'why': 'untested'}, [{'kind': 'test', 'dim': 'vocab', 'count': None, 'href': '#/vocab/test'}]))
        self.assertEqual((r['had_scores'], r['goals_chosen'], r['grammar']['mastered'], r['grammar']['old_mastered']), (False, False, 0, None))
        guest = self.get('graph', uid=None)['points']  # the graph is open to guests
        self.assertEqual((guest['by']['untouched'], guest['mastered'], guest['old_mastered']), (guest['total'], 0, None))

    def test_a_test_gives_a_range_what_it_rests_on_and_where_the_goal_is(self):
        self.record('reading', {'A2': (3, 4), 'B1': (2, 4)}, NOW - 50 * DAY)
        d = self.dim('reading')
        self.assertEqual({k: d[k] for k in ('state', 'range', 'basis', 'n', 'unit', 'tests', 'assessed', 'age', 'due', 'goal', 'goal_status', 'change', 'why', 'test')},
                         {'state': 'ok', 'range': ['A2', 'B1'], 'basis': 'test', 'n': 8, 'unit': 'item', 'tests': 1, 'assessed': NOW - 50 * DAY, 'age': 50, 'due': True,
                          'goal': 'B2', 'goal_status': 'not_yet', 'change': None, 'why': None, 'test': '#/radar/test/reading'})
        self.assertEqual(d['by_band'], [{'band': 'A2', 'right': 3, 'n': 4}, {'band': 'B1', 'right': 2, 'n': 4}])
        self.assertTrue(self.radar()['had_scores'])
        ar.set_goals(self.c, self.uid, {'goals': {'reading': 'B1'}})
        self.assertEqual(self.dim('reading')['goal_status'], 'maybe')

    def test_up_only_when_the_two_tests_do_not_meet(self):
        self.record('reading', {'A2': (8, 8), 'B1': (2, 8)}, NOW - 9 * DAY)
        self.assertEqual((self.dim('reading')['change'], self.dim('reading')['prev_range']), (None, None))
        self.record('reading', {'A2': (8, 8), 'B1': (8, 8), 'B2': (7, 8), 'C1': (3, 8)}, NOW - DAY)
        self.assertEqual((self.dim('reading')['change'], self.dim('reading')['prev_range']), ('up', ['A2', 'B1']))
        self.record('reading', {'B1': (4, 4), 'B2': (2, 4)}, NOW)  # too little to say: nothing moved, nothing to compare
        self.assertEqual([self.dim('reading')[k] for k in ('state', 'range', 'change', 'prev_range')], ['ok', ['B2', 'C1'], None, None])
        self.assertEqual(self.dim('reading')['tests'], 3)

    def test_what_moved_is_between_the_last_two_as_each_stood_then(self):
        low, high = {'A2': (8, 8), 'B1': (2, 8)}, {'A2': (8, 8), 'B1': (8, 8), 'B2': (7, 8), 'C1': (3, 8)}
        moved = lambda: (self.dim('reading')['change'], self.dim('reading')['prev_range'])
        self.record('reading', low, NOW - 130 * DAY); self.record('reading', high, NOW - 125 * DAY)
        self.assertEqual((self.dim('reading')['state'], moved()), ('expired', (None, None)))
        self.record('reading', low, NOW - 124 * DAY); self.record('reading', high, NOW - 2 * DAY)
        self.assertEqual(moved(), ('up', ['A2', 'B1']))
        self.record('reading', high, NOW - DAY)
        self.assertEqual(moved(), ('same', ['B2', 'C1']))

    def test_an_old_test_is_past_its_time_and_practice_is_only_a_fact(self):
        with patch('skills_service.ability', return_value={'skills': [{'id': 'reading', 'level': 'B1', 'count': 23}, {'id': 'listening', 'level': None, 'count': 0},
                                                                      {'id': 'vocab', 'level': 'B2', 'count': 9}, {'id': 'writing', 'level': 'A2', 'count': 1},
                                                                      {'id': 'speaking', 'level': 'B1', 'count': 0}]}):
            self.record('reading', {'A2': (3, 4), 'B1': (2, 4)}, NOW - 121 * DAY)
            got = {d['id']: (d['state'], d['practice']) for d in self.radar()['dims']}
        self.assertEqual(got, {'reading': ('expired', {'level': 'B1', 'count': 23}), 'writing': ('untested', {'level': 'A2', 'count': 1}),
                               **{k: ('untested', None) for k in ('listening', 'vocab', 'grammar', 'speaking')}})

    def test_the_next_steps_carry_where_to_go(self):
        lists = ('core', 'mid', 'high', 'adv', 'ext', 'beyond')
        ar.record(self.c, self.uid, 'vocab', 90, {'per': {k: [8, 8] for k in lists}, 'fake': [0, 6], 'sizes': {k: 3000 for k in lists}})
        for k in SKILLS:
            if k in ar.AI_JUDGED:
                [ar.record(self.c, self.uid, k, 90, {'level': 'C1'}) for _ in range(2)]
            elif k != 'vocab':
                self.record(k, {'A2': (8, 8), 'B1': (8, 8), 'B2': (8, 8), 'C1': (8, 8)})
        self.assertEqual((self.radar()['focus'], self.radar()['next']), (None, []))
        self.c.execute("UPDATE next_assess SET created=? WHERE skill='reading'", (NOW - 50 * DAY,)); self.c.commit()
        self.assertEqual(self.radar()['next'], [{'kind': 'retest', 'dim': 'reading', 'count': None, 'href': '#/radar/test/reading'}])
        self.record('reading', {'A2': (3, 4), 'B1': (1, 4)}, NOW + 1)
        for n in (0, 1):
            self.answer(n, right=False, at=NOW + 9 + n)
        self.assertEqual(self.radar()['next'], [{'kind': 'firm', 'dim': 'grammar', 'count': 1, 'href': '#/mix/firm'}, {'kind': 'practice', 'dim': 'reading', 'count': None, 'href': '#/easy'}])


class PointTests(Db):
    def test_from_never_tried_to_a_later_day(self):
        self.assertEqual(self.state(), {'key': 'untouched', 'level': 0, 'highest': None, 'notes': [], 'watch': False, 'mastered': False, 'recheck': False,
                                        'proof': {'to': 'independent', 'kind': 'beat_chance', 'need': 3}})
        ev.issue(self.c, self.uid, 'mix', [GB.keys(self.questions()[9][0])])
        self.assertEqual(self.state()['key'], 'met')
        needs = [self.answer(n, at=NOW + n)['state'] for n in range(3)]
        self.assertEqual([(s['key'], s['proof']['need']) for s in needs], [('tried', 2), ('tried', 1), ('independent', 1)])
        self.assertEqual(needs[-1]['proof'], {'to': 'later_day', 'kind': 'new_next_day', 'need': 1, 'ready': False})
        self.clock.return_value = NOW + DAY
        self.assertTrue(self.state()['proof']['ready'])
        self.assertEqual(self.answer(0, at=NOW + DAY)['state']['key'], 'independent')  # the same question again is no new one
        self.assertEqual(self.answer(3, at=NOW + 2 * DAY)['state'], {'key': 'later_day', 'level': 4, 'highest': None, 'notes': [], 'watch': False, 'mastered': True,
                                                                     'recheck': False, 'proof': None})
        self.assertEqual(self.get('node', id=P)['state'], self.state())
        s = self.get('graph')['points']
        self.assertEqual((s['mastered'], s['by']['later_day'], sum(s['by'].values())), (1, 1, s['total']))
        self.assertEqual(s, self.radar()['grammar'])
        one, two = self.answer(4, False, NOW + 2 * DAY + 9)['state'], self.answer(5, False, NOW + 2 * DAY + 19)['state']
        self.assertEqual([(x['key'], x['highest'], x['watch'], x['mastered'], x['proof']['need']) for x in (one, two)],
                         [('independent', 'later_day', False, False, 1), ('tried', 'later_day', True, False, 2)])

    def test_the_lesson_opened_that_day_makes_it_no_later_day(self):
        for way in ('node', 'mix', 'exam', 'read', 'given'):
            with self.subTest(way):
                for t in ('learning_events', 'item_ledger', 'item_exposures'):
                    self.c.execute(f'DELETE FROM {t}')
                self.c.commit()
                for n in range(3):
                    self.answer(n, at=NOW + n)
                self.clock.return_value = NOW + DAY
                self.assertTrue(self.state()['proof']['ready'])
                if way == 'node':
                    self.get('node', id=P)
                elif way == 'mix':
                    import graph_links as GL
                    other = next(b if a == P else a for a, b, _ in GL.CONFUSABLE if P in (a, b))
                    self.get('mix', pair=f'{P},{other}')
                elif way == 'exam':  # the answer to another of its questions, shown on an exam's result page (Q1)
                    ev.expose(self.c, self.uid, 'revealed', 'exam', [GB.keys(self.questions()[9][0])], NOW + DAY); self.c.commit()
                elif way == 'given':  # given in a round and left there
                    ev.issue(self.c, self.uid, 'mix', [GB.keys(self.questions()[9][0])])
                else:  # reading a text that has it is not touching the rule
                    pack = next(p for _, p in nx._public_packs(self.c) if P in nx.pack_grammar(p))
                    self.c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,'read',?)", (self.uid, pack['id'], NOW + DAY)); self.c.commit()
                self.assertEqual(self.state()['proof']['ready'], way in ('read', 'given'))
                self.assertEqual(self.answer(3, at=NOW + DAY + 60)['state']['level'], 4 if way in ('read', 'given') else 3)

    def test_help_and_a_seen_answer_do_not_prove_it(self):
        for n in range(3):
            self.answer(n, at=NOW + n, support=['explain'])
        self.assertEqual((self.state()['key'], self.state()['proof']['need']), ('tried', 3))
        of = len(self.questions())
        ev.expose(self.c, self.uid, 'revealed', 'exam', [GB.keys(q) for q, _ in self.questions()[3:of - 4]], NOW + 9)
        for n in range(3, 6):
            self.answer(n, at=NOW + 10 + n)
        self.assertEqual(self.state()['key'], 'tried')
        self.assertEqual(self.state()['proof'], {'to': 'independent', 'kind': 'beat_chance', 'need': 3})  # four of its questions are left
        for n in (of - 4, of - 3):
            self.answer(n, False, at=NOW + 30 + n)
        self.assertEqual(self.state()['proof']['kind'], 'no_new')

    def test_new_questions_are_the_published_ones_whose_answer_was_not_seen(self):
        most = [q for q, _ in self.questions()[:-2]]
        ev.expose(self.c, self.uid, 'revealed', 'exam', [GB.keys(q) for q in most], NOW); self.c.commit()
        self.assertEqual(self.state()['proof']['kind'], 'no_new')  # two left, and it takes three
        for t in ('item_ledger', 'item_exposures'):
            self.c.execute(f'DELETE FROM {t}')
        self.assertEqual(self.state()['proof']['kind'], 'beat_chance')
        self.c.executemany("UPDATE questions SET status='retired' WHERE id=?", [(q,) for q in most]); self.c.commit()
        self.assertEqual(self.state()['proof']['kind'], 'no_new')

    def test_the_route_says_the_same_as_the_topics(self):
        self.answer(0)
        g = self.get('graph')
        by = {v['id']: v['state'] for t in g['topics'] for v in t['nodes']}
        self.assertEqual({v['id']: v['state'] for b in g['route'] for v in b['nodes']}, by)
        self.assertEqual(by[P]['key'], 'tried')

    def test_what_the_old_rule_did_not_call_passed_is_no_old_pass(self):
        self.beta.return_value = False
        for n in (0, 1, 2):
            self.answer(n, at=NOW - 9 * DAY + n)  # all in one go
        old = lambda: (GB.point_states(self.c, self.uid, NOW)[1]['old_mastered'], GB.point_states(self.c, self.uid, NOW)[0][P]['notes'])
        self.assertEqual(old(), (None, []))
        self.answer(3, at=NOW - 5 * DAY)
        self.assertEqual(old(), (1, ['old_solid']))
        for n in (4, 5):
            self.answer(n, False, at=NOW - 4 * DAY + n)
        self.assertEqual(old(), (None, []))

    def test_what_came_after_the_switch_is_no_old_pass_and_no_old_radar(self):
        switch = lambda at: self.c.execute("INSERT OR REPLACE INTO next_switches(name,at) VALUES('evidence',?)", (at,))
        self.beta.return_value = False  # answers from before the contract: 做题已验证 by the old rule, 做对过 by the new one
        for n, at in ((0, NOW - 9 * DAY), (1, NOW - 9 * DAY), (2, NOW - 5 * DAY)):
            self.answer(n, at=at)
        self.beta.return_value = True
        self.c.execute("INSERT INTO next_radar(user_id,scores,source,created) VALUES(?,'{}','day',?)", (self.uid, NOW - 7 * DAY))
        self.clock.return_value = NOW
        old = lambda: (self.radar()['grammar']['old_mastered'], self.radar()['had_scores'], self.state()['notes'])
        self.assertEqual(old(), (1, True, ['old_solid']))
        switch(NOW - DAY)
        self.assertEqual(old(), (1, True, ['old_solid']))
        switch(NOW - 6 * DAY)  # the third answer, a later day's, came after it
        self.assertEqual(old(), (None, True, []))
        switch(NOW - 8 * DAY)
        self.assertEqual(old(), (None, False, []))

    def test_questions_done_stay_done_after_the_records_are_deleted(self):
        for n in range(len(self.questions())):
            self.answer(n, right=n % 2 == 0, at=NOW + n)
        self.assertEqual(self.state()['proof']['kind'], 'no_new')
        self.assertEqual(hs.delete_all(self.c, self.uid, {'mistakes': False})[1], 200)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM item_ledger').fetchone()[0], 0)
        self.assertEqual(self.state()['proof']['kind'], 'no_new')

    def test_answers_from_before_the_contract_count_by_the_old_rule_only(self):
        self.beta.return_value = False  # as they were written before it
        for n, at in ((0, NOW - 9 * DAY), (1, NOW - 9 * DAY), (2, NOW - 5 * DAY)):
            self.answer(n, at=at)
        self.beta.return_value = True; self.clock.return_value = NOW
        s = self.state()
        self.assertEqual((s['key'], s['notes'], s['recheck'], s['mastered']), ('tried', ['old_solid'], True, False))
        r = self.radar()
        self.assertEqual((r['grammar']['old_mastered'], r['grammar']['recheck'], r['grammar']['mastered']), (1, 1, 0))
        self.assertEqual(r['next'][1], {'kind': 'recheck', 'dim': 'grammar', 'count': 1, 'href': '#/mix/recheck'})
        self.assertFalse(self.answer(0)['state']['key'] == 'independent')
        for n in range(3, 6):
            self.answer(n, at=NOW + n)
        self.answer(6, at=NOW + DAY)
        self.assertEqual((self.state()['key'], self.state()['notes'], self.radar()['grammar']['old_mastered']), ('later_day', [], 1))

    def test_contrast_questions_once_they_are_marked(self):
        if not any(r['name'] == 'contrast' for r in self.c.execute('PRAGMA table_info(questions)')):
            self.c.execute('ALTER TABLE questions ADD COLUMN contrast INTEGER')
        qs = self.questions()
        self.c.execute('UPDATE questions SET contrast=1 WHERE id=?', (qs[9][0],)); self.c.commit()
        for n in range(3):
            self.answer(n, at=NOW + n)
        self.assertEqual(self.answer(3, at=NOW + DAY)['state']['level'], 3)
        self.assertEqual(self.answer(9, at=NOW + 2 * DAY)['state']['level'], 4)

    def test_marked_by_the_learner_and_read_in_a_text(self):
        pack = next(p for _, p in nx._public_packs(self.c) if P in nx.pack_grammar(p))
        self.c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,'read',?)", (self.uid, pack['id'], NOW)); self.c.commit()
        self.assertEqual(self.state()['key'], 'met')
        self.c.execute("INSERT INTO next_node_notes(user_id,node,pack,kind,detail,created) VALUES(?,?,?,'flag','',?)", (self.uid, P, pack['id'], NOW)); self.c.commit()
        self.assertEqual((self.state()['key'], self.state()['watch']), ('met', True))

    def test_another_learners_answers_are_not_mine(self):
        self.c.execute("INSERT INTO users(username,password) VALUES('wei','x')"); self.c.commit()
        self.uid = 2
        for n in range(3):
            self.answer(n, at=NOW + n)
        self.assertEqual((self.state()['key'], self.get('graph', uid=2)['points']['by']['independent']), ('untouched', 1))


class RoundTests(Db):
    """Where a point can be proved (G1-rules §6.2 题不够用): its page has the lesson above and keeps half its questions back;
    a round from the point, and what 能力 sends people to, has none and asks other points too."""

    def ids(self, node=P):
        return [q for q, _ in self.questions(node)]

    def had(self, qs):
        ev.expose(self.c, self.uid, 'revealed', 'exam', [GB.keys(q) for q in qs], self.clock.return_value - 1); self.c.commit()

    def mark(self, qs):
        if not any(r['name'] == 'contrast' for r in self.c.execute('PRAGMA table_info(questions)')):
            self.c.execute('ALTER TABLE questions ADD COLUMN contrast INTEGER')
        self.c.execute('UPDATE questions SET contrast=0 WHERE node=?', (P,))
        self.c.executemany('UPDATE questions SET contrast=1 WHERE id=?', [(q,) for q in qs]); self.c.commit()

    def drawn(self, k=4, times=12, **how):
        return [[x['id'] for x in GB.draw(self.c, P, k, uid=self.uid, **how)] for _ in range(times)]

    def test_new_questions_first_then_the_others(self):
        ids = self.ids(); self.had(ids[:-2])
        for got in self.drawn():
            self.assertEqual((len(set(got)), set(ids[-2:]) <= set(got)), (4, True))
        self.assertGreater(len({tuple(x) for x in self.drawn()}), 1)  # in no fixed order
        self.had(ids)
        self.assertEqual([len(set(x)) for x in self.drawn()], [4] * 12)  # none new: old ones rather than none
        self.assertGreater(len({q for x in self.drawn() for q in x}), 4)  # and not the same four every time

    def test_only_the_learners_own_and_only_on_the_beta(self):
        self.had(self.ids()[:-4])
        left = set(self.ids()[-4:])
        self.assertEqual({frozenset(x) for x in self.drawn()}, {frozenset(left)})
        for uid, beta in ((None, True), (self.uid, False)):
            self.beta.return_value = beta
            self.assertTrue(any(set(x['id'] for x in GB.draw(self.c, P, 4, uid=uid)) != left for _ in range(12)), (uid, beta))

    def test_a_points_page_never_uses_up_more_than_half(self):
        for day in range(8):
            self.clock.return_value = NOW + day * DAY
            page = self.get('node', id=P)['practice']
            self.assertEqual(len({x['id'] for x in page}), 4)
            for x in page:
                nx.node_answer(self.c, self.uid, {'question': x['id'], 'choice': dict(self.questions())[x['id']], 'assisted': False})
        self.assertEqual(len(GB.seen(self.c, self.uid)), len(self.ids()) // 2)
        self.assertEqual(self.state()['proof']['kind'], 'beat_chance')  # there is a way on, where no lesson is above the questions
        new = [q for q in self.ids() if str(q) not in GB.seen(self.c, self.uid)]
        self.had(new[:2])  # elsewhere too many are gone already: the page takes no new one
        self.assertFalse(set(new[2:]) & {q for x in self.drawn(keep=True) for q in x})

    def test_a_pairs_note_is_help_so_it_leaves_half_too(self):
        pair = P + ',tense-past'
        for _ in range(6):
            r = self.get('mix', pair=pair)
            self.assertTrue(r['note'])
            self.had([x['id'] for x in r['items']])
        self.assertEqual([len(set(map(str, self.ids(n))) - GB.seen(self.c, self.uid)) for n in pair.split(',')], [len(self.ids(n)) // 2 for n in pair.split(',')])

    def test_contrast_questions_are_asked_and_half_of_them_kept(self):
        ids = self.ids(); self.mark(ids[:4])
        two = [len(set(x) & set(ids[:4])) for x in self.drawn(k=2, times=60)]
        self.assertEqual(set(two), {1, 2})  # always one, and no more than chance brings
        self.assertEqual({len(set(x) & set(ids[:4])) for x in self.drawn(k=1, times=60)}, {0, 1})  # a single question: no rule
        for _ in range(8):  # however often the page is opened and done
            self.had(self.drawn(keep=True, times=1)[0])
        self.assertEqual((len(set(map(str, ids[:4])) - GB.seen(self.c, self.uid)), len(set(map(str, ids[4:])) - GB.seen(self.c, self.uid))), (2, (len(ids) - 4) // 2))

    def test_a_mistakes_other_questions_take_turns_and_never_use_up_the_new(self):
        """G1's walks: one mistake reviewed eight times, the point named above each, had left one new question of nine; with
        old ones only, twelve reviews all asked the same one."""
        ids = self.ids(); missed, asked = ids[0], []
        pick = lambda k: GB.variant(self.c, P, missed, k, self.uid)['id']
        self.mark(ids[1:3]); self.had([missed])
        for k in range(12):
            q = pick(k); self.had([q]); asked.append(q)
            self.assertEqual(pick(k), q)  # loaded again after the answer: the same one
        self.assertEqual((asked, set(asked) & {missed, *ids[1:3]}), (asked[:3] * 4, set()))  # three in turn, not the one missed nor a contrast one
        self.assertEqual((len(set(asked)), len(set(map(str, ids)) - GB.seen(self.c, self.uid))), (3, len(ids) - 4))
        self.had(ids[6:8])
        self.assertEqual(sorted({pick(k) for k in range(10)}), sorted({*asked, *ids[6:8]}))  # enough old ones: those, and no new one
        self.c.execute('DELETE FROM item_ledger'); self.had([missed, ids[8]])
        self.assertEqual(len({pick(k) for k in range(9)}), 3)  # one old one: two new ones join it
        self.c.executemany("UPDATE questions SET status='draft' WHERE id=?", [(q,) for q in ids[3:8] + ids[9:]]); self.c.commit()
        self.assertEqual({pick(k) for k in range(9)}, {ids[8]})  # four left to the point, two of them new: those stay
        self.c.execute('DELETE FROM item_ledger'); self.had([missed])
        self.assertEqual({pick(k) for k in range(9)}, {ids[8]})  # nothing old at all, two of four stay: no contrast one
        self.c.execute("UPDATE questions SET status='draft' WHERE id IN (?,?)", ids[1:3]); self.c.commit()
        self.assertEqual({pick(k) for k in range(9)}, {ids[8]})  # a point of two: something is asked all the same
        self.c.execute("UPDATE questions SET status='published' WHERE node=?", (P,)); self.c.commit()
        self.beta.return_value = False
        self.assertEqual([GB.variant(self.c, P, missed, k, self.uid)['id'] for k in range(len(ids) - 1)], ids[1:])  # the 正式版: as it was

    def test_the_exams_paper_takes_new_questions_first(self):
        import exam_service as es, random
        nodes = [n for n in nx.nodes_meta(self.c) if nx.node_level(n) == 'A2']
        for n in nodes:
            self.had(self.ids(n)[:-1])
        new = lambda uid: [q['id'] == self.ids(q_node)[-1] for q in es._grammar(self.c, uid, random.Random(7), ('A2',), 8)
                           for q_node in [self.c.execute('SELECT node FROM questions WHERE id=?', (q['id'],)).fetchone()[0]]]
        self.assertEqual(new(self.uid), [True] * 8)
        self.assertNotEqual(new(None), [True] * 8)  # nobody signed in: at random

    def test_the_review_asks_for_the_learners_own(self):
        import vocab_service as vs
        ids = self.ids(); self.answer(0, False, **{'from': None}); self.had(ids[7:8])  # missed on the point's page: into 错题
        self.clock.return_value = NOW + 2 * DAY
        card = lambda: next(x for x in vs.queue(self.c, self.uid, part='other')['items'] if x.get('variant'))
        asked = []
        for n in range(6):  # six reviews, each missed, as the page does them
            now = card(); q = now['variant']['id']; asked.append(q)
            nx.node_answer(self.c, self.uid, {'question': q, 'choice': (dict(self.questions())[q] + 1) % 4, 'from': 'review', 'assisted': False})
            self.assertEqual(card()['variant'], now['variant'])  # loaded again between the answer and the rating
            self.clock.return_value += 1
            vs.rate(self.c, self.uid, {'id': now['id'], 'rating': 'again'})
            if n == 3:  # more done elsewhere before the next review: the turns shift, here right back to the one asked last
                k = self.c.execute('SELECT reps FROM next_cards WHERE id=?', (now['id'],)).fetchone()[0]
                self.had(next(e for m in (1, 2, 3) for e in itertools.combinations([i for i in ids[1:] if i not in asked], m)
                              if sorted({*asked, *e})[k % len({*asked, *e})] == q))
                self.assertEqual(GB.variant(self.c, P, ids[0], k, self.uid)['id'], q)
            self.clock.return_value += 3 * DAY
        self.assertEqual([a for a, b in zip(asked, asked[1:]) if a == b], [])
        self.assertTrue(len(set(asked)) >= 3 and ids[7] in asked and ids[0] not in asked, asked)

    def test_review_turns_across_midnight(self):
        self._review_turns('16T23:30', '17T00:30', '17T07:30')

    def test_review_turns_same_day(self):
        self._review_turns('17T08:05', '17T08:30', '17T09:30')

    def test_review_turns_simultaneous_ratings(self):
        self._review_turns('17T08:05', '17T08:30', '17T09:30', spacing=0)

    def _review_turns(self, start, first, second, spacing=10):
        import vocab_service as vs
        node = 'det-article'
        at = lambda t: datetime.datetime.fromisoformat('2026-12-' + t + ':00+08:00').timestamp()
        answers = dict(self.questions(node))
        for i in range(3):
            self.answer(i - 3, False, at(start) + i * spacing, node=node, **{'from': None})

        def batch(t):
            self.clock.return_value = at(t)
            return {x['id']: x['variant']['id'] for x in vs.queue(self.c, self.uid, part='other')['items']}

        before = batch(first)
        self.assertEqual(len(set(before.values())), 3)
        for i, (card, q) in enumerate(before.items()):
            when = at(first) + i * spacing
            self.clock.return_value = when
            self.assertEqual(nx.node_answer(self.c, self.uid, {'question': q, 'choice': (answers[q] + 1) % 4,
                                                              'from': 'review', 'assisted': False})[1], 200)
            self.clock.return_value = when + 2
            self.assertEqual(vs.rate(self.c, self.uid, {'id': card, 'rating': 'again', 'at': when + 1})[1], 200)
        after = batch(second)
        self.assertEqual(set(after), set(before))
        self.assertEqual(len(set(after.values())), 3, after)
        self.assertTrue(all(after[k] != before[k] for k in before))

    def test_mistake_turns_wrap_without_changing_progress(self):
        import vocab_service as vs
        ids = self.ids()
        for n in (0, 1, 3, len(ids) - 1):
            self.answer(n, False, **{'from': None})
        self.had(ids)  # no unseen questions left
        self.clock.return_value += 2 * DAY

        def progress():
            return [tuple(row) for row in self.c.execute('SELECT id, reps, last, due, known FROM next_cards ORDER BY id')]

        before = progress()
        self.assertEqual(len(before), 4)
        for beta in (True, False):
            self.beta.return_value = beta
            cards = vs.queue(self.c, self.uid, part='other')['items']
            self.assertCountEqual([card['variant']['id'] for card in cards], [ids[1], ids[2], ids[4], ids[0]])
            for missed in ids:
                turns = [GB.variant(self.c, P, missed, k, self.uid)['id'] for k in range(2 * (len(ids) - 1))]
                expected = ids[ids.index(missed) + 1:] + ids[:ids.index(missed)]
                self.assertEqual(turns, expected * 2)
            self.assertEqual(progress(), before)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_reviews').fetchone()[0], 0)

    def test_mistake_without_an_alternative_never_reuses_itself(self):
        only = self.ids()[0]
        self.c.execute("UPDATE questions SET status='draft' WHERE node=? AND id!=?", (P, only))
        for beta in (True, False):
            self.beta.return_value = beta
            self.assertIsNone(GB.variant(self.c, P, only, 5, self.uid))

    def test_mistakes_on_one_point_never_ask_the_same_in_one_round(self):
        """G1: two mistakes on a point, reviewed as often, were given the same other question in half of the rounds."""
        import vocab_service as vs
        for beta, missed in ((True, (1, 4)), (True, (7, 0, 3)), (False, (4, 1)), (False, (2, 3, 9))):
            with self.subTest(beta=beta, missed=missed):
                for t in ('next_undo', 'next_reviews', 'next_cards', 'learning_events', 'item_ledger', 'item_exposures'):
                    self.c.execute(f'DELETE FROM {t}')
                self.c.commit(); self.beta.return_value = beta; self.clock.return_value = NOW
                for n in missed:
                    self.answer(n, False, **{'from': None})
                for _ in range(6):
                    self.clock.return_value += 3 * DAY
                    cards = [x for x in vs.queue(self.c, self.uid, part='other')['items'] if x.get('variant')]
                    asked = [x['variant']['id'] for x in cards]
                    self.assertEqual((len(cards), len(set(asked))), (len(missed), len(missed)), asked)
                    for x, q in zip(cards, asked):
                        nx.node_answer(self.c, self.uid, {'question': q, 'choice': (dict(self.questions())[q] + 1) % 4, 'from': 'review', 'assisted': False})
                        vs.rate(self.c, self.uid, {'id': x['id'], 'rating': 'again'})

    def test_the_one_asked_last_is_not_asked_twice_running(self):
        ids = self.ids(); self.had(ids[1:4])
        turn = [GB.variant(self.c, P, ids[0], k, self.uid)['id'] for k in range(3)]
        self.answer(ids.index(turn[2]), False, at=NOW - DAY); self.answer(ids.index(turn[1]), False, at=NOW)  # the last two reviews
        for k in range(3):
            q = GB.variant(self.c, P, ids[0], k, self.uid, NOW)['id']
            self.assertEqual(q, turn[2] if k == 1 else turn[k])
        self.assertEqual(GB.variant(self.c, P, ids[0], 1, self.uid, NOW - 1)['id'], turn[1])  # answered since the last review: this one's own
        self.beta.return_value = False
        self.assertEqual(GB.variant(self.c, P, ids[0], ids.index(turn[1]) - 1, self.uid, NOW)['id'], turn[1])  # the 正式版: in turn, as it was

    def test_a_round_from_a_point_hides_it_among_others(self):
        self.had(self.ids()[:-3])
        self.assertEqual({b for b, _ in __import__('graph_links').confusable(P)}, {'tense-past', 'tense-present', 'tense-perfect-continuous'})
        for _ in range(6):
            r = self.get('mix', node=P)
            by = [x['node'] for x in r['items']]
            self.assertEqual((r['kind'], len(by), by.count(P), len(set(by)), r['note']), ('point', 6, 3, 4, None))
            self.assertEqual({x['id'] for x in r['items'] if x['node'] == P}, set(self.ids()[-3:]))  # its three new ones
            self.assertLess({'tense-past', 'tense-present'}, set(by))  # the ones easily taken for it, and not the B2 one
            self.assertNotIn('tense-perfect-continuous', by)
            self.assertEqual({x['id'] for x in r['nodes']}, set(by))
        rows = {(r[0], r[1]) for r in self.c.execute("SELECT item, surface FROM item_exposures WHERE event='issued'")}
        self.assertEqual({s for _, s in rows}, {'mix'})  # no lesson, no note: an answer there is one's own
        self.assertEqual(nx.get(self.c, self.uid, '/api/next/mix', {'node': ['nope']})[1], 404)

    def test_every_point_has_others_to_hide_among(self):
        meta = nx.nodes_meta(self.c)
        for n in meta:
            by = [x['node'] for x in self.get('mix', node=n)['items']]
            self.assertEqual((by.count(n), len(set(by) - {n})), (3, 3), n)
            up = ('A2', 'B1', 'B2', 'C1').index
            self.assertLess(max(up(nx.node_level(x)) for x in by) - up(nx.node_level(n)), 2, n)

    def test_what_ability_sends_people_to_is_made_of_those_points(self):
        self.assertEqual([self.get('mix', set=s)['items'] for s in ('firm', 'recheck')], [[], []])
        self.beta.return_value = False  # two points passed by the old rule
        for node in (P, 'tense-past'):
            for n, at in ((0, NOW - 9 * DAY), (1, NOW - 9 * DAY), (2, NOW - 5 * DAY)):
                self.answer(n, at=at, node=node)
        self.beta.return_value = True; self.clock.return_value = NOW
        r = self.get('mix', set='recheck')
        self.assertEqual((r['kind'], sorted({x['node'] for x in r['items']}), len(r['items'])), ('recheck', sorted([P, 'tense-past']), 6))
        self.assertFalse({str(x['id']) for x in r['items']} & GB.seen(self.c, self.uid))
        for n in (3, 4):
            self.answer(n, False, at=NOW + n)
        r = self.get('mix', set='firm')  # one point alone would give its rule away
        by = [x['node'] for x in r['items']]
        self.assertEqual((r['kind'], by.count(P), len(set(by))), ('firm', 3, 4))
        self.assertEqual(nx.get(self.c, self.uid, '/api/next/mix', {'set': ['all']})[1], 404)
        self.beta.return_value = False
        self.assertIn(self.get('mix', set='firm')['kind'], ('due', 'practice'))  # the 正式版: today's round, as ever

    def test_many_points_make_a_round_of_eight(self):
        meta = list(nx.nodes_meta(self.c))[:6]
        with patch.object(GB, 'point_states', return_value=({n: {'watch': True, 'recheck': False} for n in meta}, {})):
            r = self.get('mix', set='firm')
        self.assertEqual((len(r['items']), len({x['node'] for x in r['items']}), r['left']), (8, 4, 2))

    def test_two_days_of_rounds_get_there(self):
        """G1's walk: ten days on the page alone and all right stays 做对过; the round from the point gets to 隔天换题也对."""
        for day in range(2):
            self.clock.return_value = NOW + day * DAY
            for x in self.get('mix', node=P)['items']:
                key = self.c.execute('SELECT answer FROM questions WHERE id=?', (x['id'],)).fetchone()[0]
                nx.node_answer(self.c, self.uid, {'question': x['id'], 'choice': key, 'from': 'mix', 'assisted': False})
        self.assertEqual(self.state()['key'], 'later_day')


if __name__ == '__main__':
    unittest.main()
