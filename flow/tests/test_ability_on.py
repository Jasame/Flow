"""能力页新版's switch (evidence_rules.ASSISTED_FROM_SUPPORT; G1-rules §6.1): on the 内测版 a grammar point's status, what
counts as 已掌握, the skill to work on and when to test again all go by the new rule; on the 正式版 nothing moved."""
import json, sys, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ability_radar as ar, evidence_rules as ER, exam_sprint, grammar_bank as GB, growth_report, next_service as nx, skills_service as sk, ui_lang  # noqa: E402
from test_ability_api import DAY, Db, NOW, P  # noqa: E402

OTHER = 'tense-past'


class OnTests(Db):
    def point(self, node=P):
        return next(v for t in self.get('graph')['topics'] for v in t['nodes'] if v['id'] == node)

    def passed(self, *nodes):
        """做题已验证 by the old rule, before the switch: two questions on one day, a third on a later one."""
        self.beta.return_value = False
        for node in nodes:
            for n, at in ((0, NOW - 9 * DAY), (1, NOW - 9 * DAY), (2, NOW - 5 * DAY)):
                self.answer(n, at=at, node=node)
        self.beta.return_value = True; self.clock.return_value = NOW

    def goals(self, *skills):
        self.assertEqual(ar.set_goals(self.c, self.uid, {'goals': {k: 'B2' for k in skills}})[1], 200)

    def lit(self):
        return sum(m['have'] for m in growth_report._milestones(self.c, self.uid) if m['key'].startswith('grammar-'))

    def milestone(self, level):
        m = next(m for m in growth_report._milestones(self.c, self.uid) if m['key'] == 'grammar-' + level)
        return m['title'], m['have'], m['need'], m['done']

    def learned(self, node=P):
        for n in range(3):
            self.answer(n, at=NOW + n, node=node)
        self.answer(3, at=NOW + DAY, node=node)

    def test_the_lessons_page_no_longer_proves_a_point(self):
        for day in range(3):
            self.clock.return_value = NOW + day * DAY
            for x in self.get('node', id=P)['practice'][:2]:
                key = self.c.execute('SELECT answer FROM questions WHERE id=?', (x['id'],)).fetchone()[0]
                out = nx.node_answer(self.c, self.uid, {'question': x['id'], 'choice': key, 'assisted': False})[0]
        self.assertEqual({r[0] for r in self.c.execute('SELECT assisted FROM learning_events')}, {1})
        self.assertEqual((out['status'], out['label'], out['state']['key']), ('tried', '做对过', 'tried'))

    def test_learned_is_on_ones_own_and_again_on_a_later_day(self):
        self.answer(0)
        self.assertEqual((self.point()['status'], self.point()['label']), ('tried', '做对过'))
        for n in (1, 2):
            self.answer(n, at=NOW + n)
        self.assertEqual((self.point()['status'], self.point()['label']), ('tried', '独立答对'))
        out = self.answer(3, at=NOW + DAY)
        self.assertEqual((out['status'], out['label']), ('solid', '隔天换题也对'))
        g = self.get('graph')
        self.assertEqual((g['summary']['solid'], g['points']['mastered'], g['summary']['used']), (1, 1, 0))
        self.assertEqual(self.lit(), 1)
        self.assertEqual((self.get('node', id=P)['label'], self.get('mix', node=P)['nodes'][0]['label']), ('隔天换题也对', '隔天换题也对'))

    def test_one_miss_steps_back_and_is_no_longer_learned(self):
        self.learned()
        out = self.answer(4, False, at=NOW + DAY + 9)
        self.assertEqual((out['status'], out['label'], out['state']['highest'] is not None), ('tried', '独立答对', True))
        self.assertEqual((self.get('graph')['points']['mastered'], self.lit()), (0, 1))  # 我的进步: what was reached stays reached

    def test_a_level_finished_by_the_old_rule_keeps_its_tick_and_its_name(self):
        nodes = [n for n in nx.LEVEL_NODES['A2'] if nx.node_level(n) == 'A2'][:3]
        with patch.dict(nx.LEVEL_NODES, {'A2': tuple(nodes)}):
            self.passed(*nodes[:2])
            self.assertEqual(self.milestone('A2'), ('A2 语法点全部掌握', 0, 3, False))  # one short of it at the switch
            with patch.object(nx, 'phase1', return_value=False):  # two right on one day were 做对过 then, no more
                self.answer(0, node=nodes[2], at=NOW - 20 * DAY); self.answer(1, node=nodes[2], at=NOW - 20 * DAY + 1)
            self.assertEqual(self.milestone('A2'), ('A2 语法点全部掌握', 0, 3, False))
            self.passed(nodes[2])
            self.assertEqual(self.milestone('A2'), ('A2 语法点全部验证', 3, 3, True))
            self.answer(4, False, node=nodes[0]); self.answer(5, False, node=nodes[0], at=NOW + 1)
            self.assertEqual(self.milestone('A2'), ('A2 语法点全部验证', 3, 3, True))  # misses since do not take it back

    def test_switched_back_the_beta_counts_as_before(self):
        self.passed(OTHER); self.learned()
        with patch.object(ER, 'ASSISTED_FROM_SUPPORT', False):
            for n in range(5, 8):
                self.answer(n, False, at=NOW + 2 * DAY + n)
            g = self.get('graph')
            p = next(v for t in g['topics'] for v in t['nodes'] if v['id'] == P)
            self.assertEqual((p['status'], p['label'], g['labels']['solid'], ar.test_again(NOW - 29 * DAY, NOW)), ('watch', '需要留意', '做题已验证', True))
            old = nx.proved_states(self.c, self.uid, True)[0][OTHER]  # its state is there for the page that asks, and no more
            self.assertEqual((old['status'], old['label'], old['state']['key']), ('solid', '做题已验证', 'tried'))

    def test_two_misses_are_said_beside_the_name_and_take_it_out_of_the_count(self):
        self.learned()
        for n in (4, 5):
            out = self.answer(n, False, at=NOW + DAY + n)
        self.assertEqual((out['status'], out['label']), ('watch', out['label'].split(' · ')[0] + ' · 需要巩固'))
        self.assertEqual(self.get('graph')['summary']['solid'], 0)
        self.assertIn(P, GB.mix_nodes(self.c, self.uid))
        ui_lang.use('en'); self.addCleanup(ui_lang.use, 'zh')
        self.assertTrue(self.point()['label'].endswith(' · Needs work'))

    def test_written_with_the_point_in_it_is_only_met(self):
        pack = next(p['id'] for _, p in nx._public_packs(self.c) if P in nx.pack_grammar(p))
        for step in ('read', 'output'):
            self.c.execute('INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,?,?)', (self.uid, pack, step, NOW)); self.c.commit()
        self.assertEqual((self.point()['status'], self.point()['label']), ('met', '读到过'))
        self.beta.return_value = False
        self.assertEqual((self.point()['status'], self.point()['label']), ('used', '用出来过'))

    def test_what_the_old_rule_passed_goes_into_the_review_last_and_once(self):
        self.passed(P, OTHER)
        self.assertEqual((self.point()['status'], self.point()['state']['recheck']), ('tried', True))
        self.answer(0, False, node='conditional-real')  # a miss today: back tomorrow
        self.clock.return_value = NOW + 2 * DAY
        self.assertEqual(sorted(GB.mix_nodes(self.c, self.uid)), sorted([P, OTHER, 'conditional-real']))  # each once, due or not
        with patch.object(GB, 'due', return_value=['conditional-real']):
            nodes = GB.mix_nodes(self.c, self.uid)
            self.assertEqual((nodes[0], sorted(nodes[1:])), ('conditional-real', sorted([P, OTHER])))  # the ones to confirm come last
            self.get('node', id=OTHER)  # its lesson read today, then three right: 独立答对, and the next level takes a later day
            for n in (4, 5, 6):
                self.answer(n, node=OTHER, at=NOW + 2 * DAY + n)
            self.assertEqual((nx.graph_states(self.c, self.uid)[OTHER]['label'], GB.mix_nodes(self.c, self.uid)), ('独立答对', ['conditional-real', P]))
            # asked for by name: last, though first on the map, and not gone
            self.assertEqual([x['id'] for x in self.get('mix', set='recheck')['nodes']], [P, OTHER])
            self.clock.return_value = NOW + 3 * DAY
            self.assertIn(OTHER, GB.mix_nodes(self.c, self.uid))
        day = sk.daily_path(self.c, self.uid, self.get('home'))
        self.assertIn('"grammar"', json.dumps(day))
        self.beta.return_value = False
        self.assertNotIn(P, [n for n in GB.mix_nodes(self.c, self.uid) if n not in GB.due(self.c, self.uid)])

    def test_the_stable_site_stays_as_it_was(self):
        self.beta.return_value = False
        for n, at in ((0, NOW), (1, NOW + 1), (2, NOW + 2 * DAY)):
            qid, key = self.questions()[n]
            self.clock.return_value = at
            out = nx.node_answer(self.c, self.uid, {'question': qid, 'choice': key, 'assisted': False, 'support': 0})[0]
        self.assertEqual((out['status'], out['label']), ('solid', '做题已验证'))
        self.assertEqual({r[0] for r in self.c.execute('SELECT assisted FROM learning_events')}, {0})
        g = self.get('graph')
        self.assertEqual((g['summary']['solid'], g['labels']['solid'], ar.test_again(NOW - 29 * DAY, NOW)), (1, '做题已验证', True))
        self.assertEqual(next(m['title'] for m in growth_report._milestones(self.c, self.uid) if m['key'] == 'grammar-B1'), 'B1 语法点全部验证')

    def test_tested_again_after_45_days_wherever_it_is_said(self):
        self.goals('reading')
        self.record('reading', {'A2': (4, 4), 'B1': (8, 8), 'B2': (4, 8)}, at=NOW - 40 * DAY)
        said = lambda: (ar.retest_due(self.c, self.uid), 'reading' in ar.due_today(self.c, self.uid), next(d['due'] for d in self.get('radar')['dims'] if d['id'] == 'reading'),
                        self.dim('reading')['due'] if nx.phase1() else None)
        self.assertEqual(said(), (0, False, False, False))
        self.clock.return_value = NOW + 5.5 * DAY  # whole days, as the range counts them: no hours when one page says it and another does not
        self.assertEqual(said(), (0, False, False, False))
        self.clock.return_value = NOW + 6 * DAY
        self.assertEqual(said(), (1, True, True, True))
        self.clock.return_value = NOW; self.beta.return_value = False
        self.assertEqual(said()[:3], (1, True, True))

    def test_the_skill_to_work_on_is_the_one_the_ranges_put_furthest(self):
        self.goals(*ar.LABEL)
        self.record('reading', {'A2': (8, 8), 'B1': (8, 8), 'B2': (8, 8)})
        self.assertNotEqual(ar.furthest(self.c, self.uid), None)  # at its goal, nothing else tested: practice still chooses
        self.record('listening', {'A2': (7, 8), 'B1': (1, 8), 'B2': (0, 8)})
        self.assertEqual((ar.furthest(self.c, self.uid), ar.weakest(self.c, self.uid), ar.todays_focus(self.c, self.uid)), ('listening',) * 3)
        self.record('grammar', {'A2': (1, 8), 'B1': (0, 8), 'B2': (0, 8)})
        self.assertEqual((ar.furthest(self.c, self.uid), ar.weakest(self.c, self.uid)), ('grammar', 'listening'))  # of the four today's step can practise

    def test_one_due_for_a_test_is_no_reason_to_practise_it(self):
        self.goals(*ar.LABEL)
        self.record('reading', {'A2': (8, 8), 'B1': (8, 8), 'B2': (8, 8)}, at=NOW - 50 * DAY)
        self.record('listening', {'A2': (8, 8), 'B1': (8, 8), 'B2': (6, 8)})
        dims = ar.ranges(self.c, self.uid)
        self.assertEqual(ar.focus_of({k: dims[k] for k in ('listening', 'reading')}, ar.goals(self.c, self.uid)[0]), {'dim': 'reading', 'why': 'due'})
        self.assertEqual(ar.weakest(self.c, self.uid), 'listening')  # both at their goal: the lower of the two

    def test_two_judgements_of_one_skill_count_together(self):
        self.goals(*ar.LABEL)
        for skill in ('listening', 'reading'):
            self.record(skill, {'A2': (8, 8), 'B1': (8, 8), 'B2': (4, 8)})
        ar.record(self.c, self.uid, 'writing', 38, {'level': 'A2'}, now=NOW - DAY); ar.record(self.c, self.uid, 'writing', 38, {'level': 'A2'}, now=NOW)
        ar.record(self.c, self.uid, 'speaking', 20, {'level': 'A2'}, now=NOW - DAY); ar.record(self.c, self.uid, 'speaking', 20, {'level': 'B2'}, now=NOW)
        self.assertEqual(ar.weakest(self.c, self.uid), 'writing')  # A2 twice; speaking may be B2 already, whatever its last number
        self.beta.return_value = False
        self.assertEqual(ar.weakest(self.c, self.uid), 'speaking')

    def test_the_week_says_test_first_then_names_the_skill(self):
        self.assertIn('词汇还没有可用的测评，先到「能力」里测一次', self.week_focus())
        self.goals(*ar.LABEL)
        real = ar.ranges

        def all_known(c, uid, now=None, tests=None, lately=None):
            out = real(c, uid, now, tests, lately)
            for k in out:
                out[k] = {**out[k], 'state': 'ok', 'range': ['B1', 'B1'] if k != 'writing' else ['A2', 'A2'], 'lo': 40, 'hi': 44, 'due': False, 'basis': 'test'}
            return out
        with patch.object(ar, 'ranges', all_known):
            self.assertEqual(self.week_focus(), '写作离目标最远，接下来几天写一段短文让 AI 批改。')
            with patch.object(ar, 'focus_of', return_value={'dim': 'vocab', 'why': 'due'}):
                self.assertEqual(self.week_focus(), '词汇该再测了，先到「能力」里测一次。')
            with patch.object(ar, 'focus_of', return_value=None):
                self.assertIsNone(self.week_focus())
        self.beta.return_value = False
        self.assertNotIn('测评', self.week_focus() or '')

    def test_points_verified_are_no_level_so_grammar_is_tested_first(self):
        for s, kind in (('listening', 'dictation'), ('reading', 'check'), ('speaking', 'retell'), ('writing', 'essay')):
            for i in range(6):
                sk.log(self.c, self.uid, s, kind, 0.7, 'B1', at=NOW - 2 * DAY - i)
        self.passed(*list(nx.nodes_meta(self.c))[:4])  # four points, every answer right
        self.beta.return_value = False
        page = ar.radar(self.c, self.uid, NOW)
        scores = {d['id']: d['score'] for d in page['dims'] if d['score'] is not None}
        self.assertEqual((page['gap'], min(scores, key=scores.get), set(scores)), ('grammar', 'grammar', {'listening', 'reading', 'grammar', 'speaking', 'writing'}))
        self.assertEqual(page['gap_say'], {'say': 'test', 'skill': 'grammar', 'all': False})
        self.assertEqual(self.week_focus(), '语法要先测一测，才知道离目标多远（约 5 分钟）。')
        self.assertIn(ar.weakest(self.c, self.uid, NOW), ('listening', 'reading', 'speaking', 'writing'))  # the plan has its exercise all the same
        ar.record(self.c, self.uid, 'grammar', 30, now=NOW - DAY)
        self.assertEqual(ar.gap_say(self.c, self.uid, NOW), {'say': 'name', 'skill': 'grammar', 'all': False})  # a test says it

    def test_by_the_new_rule_the_pages_name_a_skill_only_after_a_test(self):
        say = lambda: ar.radar(self.c, self.uid, NOW)['gap_say']
        self.assertIsNone(say())  # nothing on record: the pages keep their plain suggestion
        for i in range(6):
            sk.log(self.c, self.uid, 'writing', 'essay', 0.3, 'A2', at=NOW - 2 * DAY - i)
        self.assertEqual(say(), {'say': 'test', 'skill': 'vocab', 'all': False})  # by practice writing is low; no test says so
        self.goals(*ar.LABEL)
        for d in (2, 1):
            ar.record(self.c, self.uid, 'writing', 25, {'level': 'A2'}, now=NOW - d * DAY)
        self.assertEqual(say(), {'say': 'name', 'skill': 'writing', 'all': False})
        self.assertEqual(ar.furthest(self.c, self.uid, NOW), 'writing')
        with patch.object(ar, 'focus_of', return_value=None):
            self.assertIsNone(say())  # all well
        with patch.object(ar, 'focus_of', return_value={'dim': 'vocab', 'why': 'due'}):
            self.assertIsNone(say())  # at its goal and due again: the page's own 该测了 says it

    def week_focus(self):
        self.c.execute("INSERT OR IGNORE INTO next_progress(user_id,pack,step,created) VALUES(?,?,'read',?)", (self.uid, 'p-week', NOW - 60)); self.c.commit()
        return sk.report(self.c, self.uid)['focus']

    def test_the_routes_levels_are_the_radars(self):
        self.goals(*ar.LABEL)
        step = lambda: ar._milestone(self.c, self.uid, 'radar', None, {'radar': {'writing': 'B2'}}, {}, NOW)['n']
        ar.record(self.c, self.uid, 'writing', 80, {'level': 'B2'}, now=NOW - DAY)
        self.assertEqual((self.dim('writing')['goal_status'], step()), ('maybe', 0))  # one judgement alone does not settle it
        self.beta.return_value = False
        self.assertEqual(step(), 1)  # the 正式版 goes by the number
        self.beta.return_value = True
        ar.record(self.c, self.uid, 'writing', 80, {'level': 'B2'}, now=NOW)
        self.assertEqual((self.dim('writing')['goal_status'], step()), ('reached', 1))

    def test_exam_points_follow_the_new_status(self):
        self.learned(OTHER); self.passed(P)
        self.c.execute('DELETE FROM next_grammar_review'); self.c.commit()  # none due: by status alone
        order = exam_sprint.grammar_nodes(self.c, self.uid, 'cet4')
        self.assertEqual(order[-2:], [P, OTHER])  # right once by the new rule, then the one that is learned
        self.beta.return_value = False
        self.assertEqual(set(exam_sprint.grammar_nodes(self.c, self.uid, 'cet4')[-2:]), {P, OTHER})  # both 已验证 there
        self.assertIsNone(exam_sprint.grammar_nodes(self.c, self.uid, 'nope') or None)

    def test_the_estimate_from_practice_does_not_move_with_the_switch(self):
        nodes = list(nx.nodes_meta(self.c))
        self.passed(*nodes[:8])
        before = ar._practice(self.c, self.uid, NOW)['grammar']
        self.beta.return_value = False
        self.assertEqual(ar._practice(self.c, self.uid, NOW)['grammar'], before)
        self.beta.return_value = True
        for k, n in enumerate(nodes[10:26]):  # one answer to each of sixteen points, four of them right
            self.answer(0, k < 4, node=n)
        self.c.execute('DELETE FROM learning_events WHERE node IN (%s)' % ','.join('?' * 8), nodes[:8]); self.c.commit()
        grammar = lambda: next((s['level'], s['count'], s['watch']) for s in sk.ability(self.c, self.uid, NOW)['skills'] if s['id'] == 'grammar')
        self.assertEqual(grammar(), ('A2', 4, 12))  # a miss is a miss, though the point is only 读到过
        pack = next(p for _, p in nx._public_packs(self.c) if set(nx.pack_grammar(p)) & set(nodes) - set(nodes[10:26]))
        self.c.execute("INSERT INTO next_progress(user_id,pack,step,created) VALUES(?,?,'read',?)", (self.uid, pack['id'], NOW)); self.c.commit()
        self.assertIn('met', [nx.graph_states(self.c, self.uid)[n]['status'] for n in set(nx.pack_grammar(pack)) & set(nodes) - set(nodes[10:26])])
        self.assertEqual(grammar(), ('A2', 4, 12))  # met in a text and never asked: says nothing

    def test_only_a_test_makes_a_weak_spot(self):
        nx.save_profile(self.c, self.uid, {'level': 'B1', 'goal': 'abroad', 'themes': [], 'minutes': 20})
        weak = lambda: next((s['title'].split('：')[0], s['weak']) for s in sk.daily_path(self.c, self.uid, self.get('home'))['steps'] if s.get('weak'))
        sk.log(self.c, self.uid, 'listening', 'dictation', .2, 'A2'); sk.log(self.c, self.uid, 'listening', 'dictation', .2, 'A2'); sk.log(self.c, self.uid, 'listening', 'dictation', .2, 'A2')
        self.assertEqual(weak(), ('加练', 'listening'))
        self.goals(*ar.LABEL); self.record('listening', {'A2': (4, 8), 'B1': (1, 8)})
        self.assertEqual(weak(), ('弱项', 'listening'))

    def test_after_a_text_a_point_once_right_goes_to_a_round_without_its_lesson(self):
        import progress_service as ps
        p = next(p for _, p in nx._public_packs(self.c) if len([n for n in nx.pack_grammar(p) if n in nx.nodes_meta(self.c)]) == 1)
        n = nx.pack_grammar(p)[0]
        self.assertNotIn('mix', ps.grammar_next(self.c, self.uid, p))
        self.answer(0, node=n)
        self.assertEqual(ps.grammar_next(self.c, self.uid, p), {'id': n, 'title': nx.nodes_meta(self.c)[n]['title'], 'why': 'check', 'mix': True})
        self.beta.return_value = False
        self.assertNotIn('mix', ps.grammar_next(self.c, self.uid, p))


if __name__ == '__main__':
    unittest.main()
