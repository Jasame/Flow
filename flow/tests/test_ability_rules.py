"""能力页新版's rules (handoff-1215/G1-rules.md §3 and §6): what a grammar point's answers prove, what its page is told,
and a skill as a range of levels. The cases and their names are g1_rules_ref.py's (A0 2026-12-15: the acceptance tests),
with learning_events and next_assess rows for its events. Left out: words (VOC), other forms (LAD-09, CH-07) and new
situations (LAD-12 to 17), which no grammar question can reach, and the listening diagnosis (B3)."""
import itertools, sys, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ability_radar as ar, evidence_rules as ER  # noqa: E402

H, D = 3600, 24               # the reference counts in hours; here D of them make a day
ZERO = 1797264000.0           # hour 0: midnight in China, 2026-12-15
at = lambda hour: ZERO + hour * H


def A(t, item, correct, support=0, ev='rule', options=4, **more):
    return {'created': at(t), 'item': item, 'correct': correct, 'support': support, 'evaluator': ev, 'options': options, **more}


def rows(answers, contract_start=0):
    """The answers with first and seen_answer as event_service.firsts writes them: every reply shows the answer."""
    out, seen = [], set()
    for a in sorted(answers, key=lambda a: a['created']):
        known = a['created'] >= at(contract_start)
        out.append({**a, 'first': int(a['item'] not in seen) if known else None, 'seen_answer': int(a['item'] in seen) if known else None})
        seen.add(a['item'])
    return out


def G(*answers, now=40 * D, **more):
    return ER.ladder(rows(answers, more.pop('contract_start', 0)), at(now), **more)


L3 = [A(0, 'a', 1), A(.1, 'b', 1), A(.2, 'c', 1)]
L4 = L3 + [A(D + 1, 'd', 1)]


class Cases(unittest.TestCase):
    def check(self, *cases):
        for name, got, want in cases:
            with self.subTest(name):
                self.assertEqual(got, want)


class LadderCases(Cases):
    def test_beyond_chance(self):
        B = lambda marks, options=4: ER.beyond_chance([A(i, str(i), ok, options=options) for i, ok in enumerate(marks)])
        self.check(('CH-01', B([1, 1]), False), ('CH-02', B([1, 1, 1]), True), ('CH-03', B([1, 1, 0, 1, 1]), True),
                   ('CH-04', B([1, 1, 0, 1]), False), ('CH-05', B([1, 1, 1], 3), True), ('CH-06', B([1, 1, 1, 1], 2), False),
                   ('two choices, five right', B([1] * 5, 2), True), ('only the latest five', B([1, 1, 1, 0, 0, 0]), False), ('none right', B([0]), False))

    def test_levels(self):
        flawed = lambda n: [A(i * D, f'r{i}', 1, flawed=True) for i in range(n)]
        self.check(
            ('LAD-00', ER.ladder([], at(0))['level'], 0), ('LAD-01 only given out', ER.ladder([], at(0), met=True)['level'], 1),
            ('only its answer shown', ER.ladder([], at(1), reveals=[at(0)])['level'], 1),
            ('LAD-02', G(A(0, 'a', 1, support=1))['level'], 2), ('LAD-03', G(A(0, 'a', 1, support=None))['level'], 2), ('a miss', G(A(0, 'a', 0))['level'], 1),
            ('LAD-04', G(*L3)['level'], 3), ('LAD-05', G(*L3[:2])['level'], 2),
            ('LAD-06 the same question again', G(*L3, A(D, 'a', 1))['level'], 3), ('LAD-07', G(*L4)['level'], 4),
            ('LAD-08 20 hours on, the same day', G(*L3, A(20, 'd', 1))['level'], 3),
            ('LAD-08b the same time every day', G(*(A(x, k, 1) for x, k in ((10, 'a'), (10.1, 'b'), (10.2, 'c'), (D + 10.1, 'd'))))['level'], 4),
            ('LAD-08c past midnight, 3 hours on', G(*(A(x, k, 1) for x, k in ((22, 'a'), (22.1, 'b'), (22.2, 'c'), (D + 1, 'd'))))['level'], 3),
            ('an answer shown that morning is no later day', G(*L4, reveals=[at(D)])['level'], 3),
            ('LAD-18 self-marked', G(A(0, 'a', 1, ev='self'), A(D, 'a', 1, ev='self'))['level'], 2),
            ('LAD-20 before the contract', G(*L3, now=D, contract_start=10)['level'], 2),
            ('LAD-21', G(*flawed(3))['level'], 2), ('LAD-22', G(*flawed(2), A(2 * D, 'r2', 1))['level'], 2),
            ('LAD-23 reworded, still an old question', ER.independent(rows([A(0, 'r0', 1, flawed=True), A(5 * D, 'r0', 1)])[1]), False),
            ('SUP-14', G(A(0, 'a', 1, support=ER.support_level('review-retry')))['level'], 2),
            ('LATE-01', G(*L3, A(2 * D, 'd', 1))['level'], 4), ('LATE-02', G(*L3, A(9 * D, 'd', 1, late=True))['level'], 3),
            ('LATE-03', G(*L3[:2], A(9 * D, 'c', 1, late=True))['level'], 3))

    def test_what_counts_as_an_answer_on_ones_own(self):
        one = {**A(0, 'a', 1), 'first': 1, 'seen_answer': 0}
        self.check(*((k, ER.independent({**one, **change}), want) for k, change, want in (
            ('new, no help', {}, True), ('a miss counts too', {'correct': 0}, True), ('help', {'support': 1}, False), ('help not known', {'support': None}, False),
            ('answered before', {'first': 0}, False), ('not known whether', {'first': None}, False), ('its answer seen before, never answered', {'seen_answer': 1}, False),
            ('not known whether seen', {'seen_answer': None}, False), ('skipped', {'correct': None}, False), ('marked by the learner', {'evaluator': 'self'}, False),
            ('marked by the AI', {'evaluator': 'ai'}, False), ('its length gives it away', {'flawed': True}, False))))

    def test_the_latest_misses_move_what_is_shown_not_what_was_reached(self):
        once, twice = G(*L4, A(D + 2, 'e', 0)), G(*L4, A(D + 2, 'e', 0), A(D + 3, 'f', 0))
        self.check(('LAD-10', (once['level'], once['shown']), (4, 3)), ('LAD-11 and 11c', (twice['level'], twice['shown']), (4, 2)),
                   ('LAD-11b', (once['needs_work'], twice['needs_work']), (False, True)),
                   ('an old question right again brings it back', G(*L4, A(D + 2, 'e', 0), A(D + 3, 'e', 1))['shown'], 4),
                   ('a miss with help moves nothing', G(*L4, A(D + 2, 'e', 0, support=1))['shown'], 4),
                   ('LAD-19', (G(*L3, now=100 * D)['stale'], G(*L3, now=89 * D)['stale']), (True, False)))

    def test_a_point_with_contrast_questions_takes_one_of_each_kind(self):
        C = lambda *xs, **k: G(*(A(d * D + i * .01, f'c{i}', ok, contrast=c) for i, (d, ok, c) in enumerate(xs)), **k)['level']
        same = ((0, 1, 0), (0, 1, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 1, 0))
        self.check(('CON-01', C(*same, contrast=True), 3), ('CON-02', C(*same), 4),
                   ('CON-03', C((0, 1, 0), (0, 1, 0), (0, 1, 1), (1, 1, 0), contrast=True), 4),
                   ('CON-04', C((0, 1, 0), (0, 1, 0), (0, 1, 0), (1, 1, 1), contrast=True), 4))


class StateCases(Cases):
    def lad(self, level, shown=None, last=(), own=(), **flags):
        return {'level': level, 'shown': level if shown is None else shown, 'last': list(last), 'own': rows(own), 'needs_work': False, 'stale': False, **flags}

    def test_states(self):
        V = lambda level, shown=None, lad=None, **k: ER.state(self.lad(level, shown, **(lad or {})), **k)
        keys = lambda v, *names: [v[k] for k in names]
        self.check(
            ('UI-01', V(0)['key'], 'untouched'), ('UI-02', V(1)['key'], 'met'), ('UI-03', keys(V(2), 'key', 'mastered'), ['tried', False]),
            ('UI-04', keys(V(3), 'key', 'mastered'), ['independent', False]), ('UI-05', keys(V(4), 'key', 'mastered', 'highest'), ['later_day', True, None]),
            ('UI-06', keys(V(4, 3), 'key', 'highest', 'mastered', 'watch'), ['independent', 'later_day', False, False]),
            ('UI-07', keys(V(4, 2), 'watch', 'mastered'), [True, False]), ('UI-08', (V(2, flags=2, clean=1)['watch'], V(2, flags=1, clean=1)['watch']), (True, False)),
            ('UI-09', V(4, lad={'stale': True})['notes'], ['stale']),
            ('UI-10', keys(V(2, old_solid=True, left=5), 'notes', 'recheck'), [['old_solid'], True]),
            ('UI-11', keys(V(4, old_solid=True), 'notes', 'recheck'), [[], False]),
            ('UI-12', keys(V(2, old_solid=True, left=0), 'notes', 'recheck'), [['old_solid'], False]),
            ('UI-13', V(4, lad={'needs_work': True})['mastered'], False))

    def test_what_is_missing_for_the_next_level(self):
        own = lambda *marks: [A(i, str(i), ok) for i, ok in enumerate(marks)]
        P = lambda level, left, shown=None, ready=True, **lad: ER.proof(self.lad(level, shown, **lad), left, ready)
        self.check(
            ('PRF-01', P(0, 10), {'to': 'independent', 'kind': 'beat_chance', 'need': 3}), ('PRF-02', P(2, 8, own=own(1, 1))['need'], 1),
            ('PRF-03', P(1, 9, own=own(0))['need'], 4), ('PRF-04', P(2, 8, own=own(1, 0))['need'], 3), ('PRF-05', P(1, 2, own=own(0))['kind'], 'no_new'),
            ('PRF-06', P(3, 7, ready=False, own=own(1, 1, 1)), {'to': 'later_day', 'kind': 'new_next_day', 'need': 1, 'ready': False}),
            ('PRF-07', P(3, 0, own=own(1, 1, 1))['kind'], 'no_new'),
            ('PRF-08', P(4, 0, 3, last=(1, 1, 0)), {'to': 'later_day', 'kind': 'recover', 'need': 1}), ('PRF-09', P(4, 5), None),
            ('PRF-10', P(4, 0, 2, last=(1, 0, 0), needs_work=True)['need'], 2),
            ('PRF-11', P(4, 0, last=(0, 0, 1), needs_work=True), {'to': 'later_day', 'kind': 'recover', 'need': 1}))

    def test_the_need_it_tells_is_the_need_there_is(self):
        """Whatever was answered: so many more right, and the point is where it said; one fewer, and it is not."""
        for marks in itertools.chain(*(itertools.product((0, 1), repeat=n) for n in range(6))):
            done = [A(i * .1, str(i), ok) for i, ok in enumerate(marks)]
            p = ER.proof(G(*done, now=D), 10)
            start = 2 * D if p['kind'] == 'new_next_day' else 1
            there = lambda k: ER.state(G(*done, *(A(start + i * .1, f'n{i}', 1) for i in range(k)), now=3 * D))
            with self.subTest(marks=marks, proof=p):
                after, before = there(p['need']), there(p['need'] - 1)
                self.assertEqual(after['key'], p['to'])
                self.assertTrue(before['key'] != p['to'] or before['watch'])
                self.assertFalse(p['kind'] == 'recover' and after['watch'])


class AssistedCases(Cases):
    def test_assisted_from_support(self):
        with patch.object(ER, 'ASSISTED_FROM_SUPPORT', True):
            F, S = ER.assisted, ER.support_level
            self.check(('ASS-01', F(0, S('node-page', 0)), 1), ('ASS-02', F(0, S('mix', 0)), 0), ('ASS-03', F(1, 0, seen_24h=True), 1),
                       ('its answer seen within 24 hours, the page silent', F(0, 0, seen_24h=True), 1),
                       ('the page says 1', F(1, 0), 1), ('not known: as it was', [F(x, None) for x in (0, 1, None)], [0, 1, None]),
                       ('help of level 2', F(None, 2), 1), ('none', F(None, 0), 0))
        with patch.object(ER, 'ASSISTED_FROM_SUPPORT', False):
            self.assertEqual([ER.assisted(x, 1) for x in (0, 1, None)], [0, 1, None])  # off: as it was


class RangeCases(Cases):
    ALL = ('listening', 'reading', 'vocab', 'grammar', 'speaking', 'writing')
    VP = {'core': [8, 8], 'mid': [6, 8], 'high': [3, 8], 'adv': [1, 8], 'ext': [1, 8], 'beyond': [0, 8]}
    VS = {'core': 1751, 'mid': 2538, 'high': 2531, 'adv': 4266, 'ext': 6238, 'beyond': 2309}
    W1 = {'B1': (4, 4), 'B2': (2, 4)}

    def ladder(self, now, *tests, skill='reading'):
        return ar.skill_range(skill, [{'created': at(d * D), 'idx': 50, 'level': 'B1', 'detail': {'levels': {b: {'right': r, 'of': n} for b, (r, n) in lv.items()}}}
                                      for d, lv in tests], at(now * D))

    def vocab(self, now, *tests):
        return ar.skill_range('vocab', [{'created': at(d * D), 'idx': 50, 'level': 'B1', 'detail': {'per': per, 'fake': fake, 'sizes': sizes}}
                                        for d, per, fake, sizes in tests], at(now * D))

    def judged(self, now, *levels):
        return ar.skill_range('speaking', [{'created': at(i * D), 'idx': 50, 'level': 'A1', 'detail': {'level': lv}} for i, lv in enumerate(levels)], at(now * D))

    def test_reading_listening_and_grammar(self):
        one, old, W1 = {'A2': (3, 4), 'B1': (2, 4)}, {'created': at(0), 'idx': 50, 'level': 'B1', 'detail': {}}, self.W1
        K = lambda d, *k: tuple(d[x] for x in k)
        never = ar.skill_range('reading', [], at(0), {'level': 'B1', 'count': 23})
        self.check(
            ('RAD-01', K(never, 'state', 'range', 'n', 'practice'), ('untested', None, None, {'level': 'B1', 'count': 23})),
            ('practice is told only without a test', ar.skill_range('reading', [old], at(D), {'level': 'B1', 'count': 23})['practice'], None),
            ('RAD-02', K(self.ladder(1, (0, one)), 'state', 'range', 'n', 'unit', 'basis', 'tests', 'age'), ('ok', ['A2', 'B1'], 8, 'item', 'test', 1, 1)),
            ('RAD-03', K(self.ladder(1, (0, W1)), 'state', 'range', 'why', 'by_band'),
             ('wide', None, None, [{'band': 'B1', 'right': 4, 'n': 4}, {'band': 'B2', 'right': 2, 'n': 4}])),
            ('RAD-04', self.ladder(1, (0, {'A2': (8, 8), 'B1': (7, 8), 'B2': (3, 8)}))['range'], ['B1', 'B2']),
            ('RAD-05 and 21', K(self.ladder(121, (0, one)), 'state', 'range', 'assessed', 'age'), ('expired', None, at(0), 121)),
            ('the last day it counts', self.ladder(120, (0, one))['state'], 'ok'),
            ('RAD-06', (self.ladder(50, (0, one))['due'], self.ladder(45, (0, one))['due']), (True, False)),
            ('RAD-09', K(ar.skill_range('reading', [old], at(D)), 'state', 'range', 'basis', 'n', 'by_band'), ('ok', ['B1', 'B1'], 'old', None, None)),
            ('all right is not certainty: 5 each way', K(self.ladder(1, (0, {'B1': (8, 8)})), 'lo', 'hi', 'range'), (55, 65, ['B1', 'B2'])),
            ('RAD-18', K(self.ladder(4, (0, W1), (3, W1)), 'state', 'n', 'tests', 'by_band'),
             ('ok', 16, 2, [{'band': 'B1', 'right': 8, 'n': 8}, {'band': 'B2', 'right': 4, 'n': 8}])),
            ('RAD-19', K(self.ladder(51, (0, W1), (50, W1)), 'state', 'tests'), ('wide', 1)),
            ('RAD-20', self.ladder(4, (0, W1), (3, one))['tests'], 1))

    def test_vocabulary(self):
        sizes = {'b1': 2000, 'b2': 2000, 'c1': 3000, 'beyond': 3000}
        VT = lambda day=0, fake=(0, 6), per=self.VP: (day, per, list(fake), self.VS)
        every = {k: [8, 8] for k in self.VS}
        K = lambda d, *k: tuple(d[x] for x in k)
        self.check(
            ('RAD-10', K(self.vocab(1, (0, {'b1': [9, 10], 'b2': [6, 10], 'c1': [3, 10], 'beyond': [1, 8]}, [0, 6], sizes)), 'range', 'n', 'unit', 'by_band'),
             (['B1', 'B2'], 38, 'word', None)),
            ('RAD-23', (ar._words(47), ar._words(57), ar._words(85)), (2700, 3700, 7800)),
            ('RAD-27', K(self.vocab(1, VT(fake=(6, 6), per=every)), 'state', 'why', 'range', 'size'), ('wide', 'fake', None, None)),
            ('RAD-28', self.vocab(1, VT(fake=(5, 6), per=every))['why'], 'fake'),
            ('RAD-29', (self.vocab(1, VT(fake=(2, 6)))['why'], self.vocab(1, VT(fake=(1, 6)))['why']), ('fake', None)),
            ('RAD-30', [K(self.vocab(4, *x), 'state', 'n', 'tests') for x in ([VT()], [VT(), VT(3)])], [('wide', 48, 1), ('ok', 96, 2)]),
            ('RAD-31', self.vocab(4, VT(0, (3, 6), every), VT(3))['tests'], 1), ('RAD-32', self.vocab(1, VT(fake=(0, 0)))['why'], 'fake'),
            ('the size says the same as the range', self.vocab(4, VT(), VT(3))['size'], {'lo': 4500, 'hi': 7400}),
            ('made-up words 「认识」 come off', K(self.vocab(4, VT(fake=(1, 6)), VT(3, (1, 6))), 'range', 'size'), (['B1', 'B2'], {'lo': 2400, 'hi': 6700})),
            ('the lists as long as in the latest', self.vocab(4, (0, self.VP, [0, 6], {k: 2 * n for k, n in self.VS.items()}), VT(3))['size'], {'lo': 4500, 'hi': 7400}),
            ('all known: so many or more', self.vocab(1, VT(per=every))['size']['hi'], None))

    def test_what_the_ai_judged(self):
        K = lambda d: (d['range'], d['n'], d['unit'], d['basis'])
        self.check(('RAD-07', K(self.judged(1, 'B1')), (['B1', 'B1'], 1, 'time', 'ai')), ('RAD-08', K(self.judged(10, 'B1', 'B2')), (['B1', 'B2'], 2, 'time', 'ai')),
                   ('RAD-24', [ar.goal_status(self.judged(9, b), 'B1') for b in ('B1', 'B2')], ['maybe', 'maybe']),
                   ('RAD-25', ar.goal_status(self.judged(9, 'B1', 'B2'), 'B1'), 'reached'),
                   ('RAD-26', ar.range_change(self.judged(9, 'B1'), self.judged(9, 'B2', 'B2')), None))

    def test_the_goal_and_what_moved(self):
        d = self.ladder(1, (0, {'A2': (8, 8), 'B1': (7, 8), 'B2': (3, 8)}))
        low, high = self.ladder(1, (0, {'A2': (8, 8), 'B1': (2, 8)})), self.ladder(1, (0, {'A2': (8, 8), 'B1': (8, 8), 'B2': (7, 8), 'C1': (3, 8)}))
        self.check(('RAD-11 to 13', [ar.goal_status(d, g) for g in ('B1', 'B2', 'C1')], ['reached', 'maybe', 'not_yet']),
                   ('no range, no word on the goal', ar.goal_status(self.ladder(1, (0, self.W1)), 'A2'), None),
                   ('RAD-14', (ar.range_change(low, high), ar.range_change(high, low)), ('up', 'down')),
                   ('RAD-15', ar.range_change(d, self.ladder(1, (0, {'A2': (8, 8), 'B1': (8, 8), 'B2': (5, 8)}))), 'same'),
                   ('RAD-16', ar.range_change(None, d), None), ('RAD-17', ar.range_change(self.ladder(1, (0, self.W1)), d), None),
                   ('and the other way', ar.range_change(d, self.ladder(1, (0, self.W1))), None))

    def test_at_the_goal_takes_its_questions_right(self):
        GS = lambda lv, g='B2': ar.goal_status(self.ladder(1, (0, lv)), g)
        half, old = {'B1': (8, 8), 'B2': (4, 8)}, {'created': at(0), 'idx': 90, 'level': 'C1', 'detail': {}}
        self.check(
            ('RAD-33', (self.ladder(1, (0, half))['range'], GS(half)), (['B2', 'B2'], 'maybe')),
            ('RAD-34', GS({'B1': (8, 8), 'B2': (6, 8)}), 'reached'),
            ('just under 75%', GS({'B1': (8, 8), 'B2': (14, 20)}), 'maybe'),
            ('nothing asked at the goal or above', ar.goal_status({'range': ['B2', 'B2'], 'basis': 'test', 'n': 8, 'by_band': [{'band': 'B1', 'right': 8, 'n': 8}]}, 'B2'), 'maybe'),
            ('RAD-35', GS({'B1': (8, 8), 'B2': (5, 8), 'C1': (6, 8)}), 'reached'),
            ('RAD-36', GS({'B1': (8, 8), 'B2': (5, 8), 'C1': (4, 8)}), 'maybe'),
            ('RAD-37', GS({'B2': (4, 8), 'C1': (0, 8)}, 'B1'), 'reached'),
            ('a test that starts at the goal: half is not enough', GS({'B2': (4, 8), 'C1': (0, 8)}), 'maybe'),
            ('a level below the goal does not show it', GS({'A2': (8, 8), 'B1': (8, 8), 'B2': (5, 8)}), 'maybe'),
            ('RAD-38', [ar.goal_status(ar.skill_range(k, [old], at(D)), 'B1') for k in ('reading', 'vocab')], ['maybe', 'maybe']),
            ('RAD-39', ar.goal_status(self.vocab(1, (0, {**{k: [8, 8] for k in self.VS}, 'adv': [4, 8], 'ext': [0, 8], 'beyond': [0, 8]}, [0, 6], self.VS)), 'B1'), 'reached'),
            ('two tests together by their counts together', ar.goal_status(self.ladder(4, (0, {'B1': (4, 4), 'B2': (2, 4)}), (3, {'B1': (4, 4), 'B2': (4, 4)})), 'B2'), 'reached'))

    def test_the_focus_and_the_next_steps(self):
        R = lambda a, b, due=False: {'range': [a, b], 'state': 'ok', 'basis': 'test', 'n': 12, 'due': due}
        N = lambda state='untested': {'range': None, 'state': state, 'basis': None, 'n': None, 'due': False}
        dims = lambda **k: {**{x: R('B2', 'B2') for x in self.ALL}, **k}
        goal = {x: 'B2' for x in self.ALL}
        F, S = lambda **k: ar.focus_of(dims(**k), goal), lambda firm=0, recheck=0, **k: ar.next_steps(dims(**k), goal, firm, recheck)
        self.check(
            ('NXT-01', F(reading=R('A2', 'A2'), writing=N()), {'dim': 'writing', 'why': 'untested'}),
            ('NXT-02', F(listening=R('B1', 'B1'), grammar=R('A2', 'A2')), {'dim': 'grammar', 'why': 'not_yet'}),
            ('as far off: in their order', F(writing=R('B1', 'B1'), reading=R('B1', 'B1'))['dim'], 'reading'),
            ('maybe before due', F(listening=R('B2', 'B2', True), writing=R('B1', 'B2')), {'dim': 'writing', 'why': 'maybe'}),
            ('due', F(writing=R('B2', 'B2', True)), {'dim': 'writing', 'why': 'due'}),
            ('NXT-03', (F(), S()), (None, [])), ('NXT-04', S(**{x: N() for x in self.ALL}), [('test', 'vocab', None)]),
            ('NXT-05', S(3, 37, speaking=N(), reading=R('B1', 'B1')), [('test', 'speaking', None), ('firm', 'grammar', 3), ('practice', 'reading', None)]),
            ('NXT-06', [x[0] for x in S(3, 37, reading=R('B1', 'B1'))], ['firm', 'practice', 'recheck']),
            ('no point to firm up: the old ones', S(0, 37), [('recheck', 'grammar', 37)]),
            ('NXT-07', S(vocab=R('B2', 'B2', True)), [('retest', 'vocab', None)]),
            ('one test at most', [x[0] for x in S(writing=N(), vocab=R('B2', 'B2', True))], ['test']),
            ('NXT-08', F(listening=N(), speaking=N('expired'), reading=N('wide')), {'dim': 'reading', 'why': 'wide'}))


if __name__ == '__main__':
    unittest.main()
