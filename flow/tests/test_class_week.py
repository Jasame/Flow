"""班级本周练 (class_service, 路径 × 场景 第一期: the 内测版 only): a class's teacher picks one 精选 or one grammar point for
the week; its members get it in 今日 and, like the teacher, numbers for the whole class only — never under 5, never the
number who did not (so no total beside it), 「全班」 when everyone did; everyone's numbers stop at yesterday. Off (正式版)
every new route is a 404 and the class pages are as before. Times are fixed (a Wednesday), so no day of the week breaks it."""
import datetime, os, sys, unittest
from urllib.parse import quote
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import app, class_service as cs, next_service as nx  # noqa: E402
from test_classes import Classes, DAY  # noqa: E402

TZ = datetime.timezone(datetime.timedelta(hours=8))
WED = datetime.datetime(2026, 12, 2, 15, 0, tzinfo=TZ).timestamp()  # a Wednesday, 15:00 in Beijing
MON = datetime.datetime(2026, 11, 30, tzinfo=TZ).timestamp()
TODAY = datetime.datetime(2026, 12, 2, tzinfo=TZ).timestamp()


class WeekTests(Classes):
    def setUp(self):
        super().setUp()
        self.beta = patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'})

    def on(self):
        self.beta.start()
        self.addCleanup(self.beta.stop)
        nx.phase1_use('')

    def klass(self, size=6):
        self.person('wanglaoshi')
        cid, code = self.make()
        names = self.joined_class(size, code)
        return cid, [self.people[n][2] for n in names], names

    def node(self):
        return self.nodes[0][0], self.nodes[0][1]

    def pack(self):
        with app.db() as c:
            return next((p['id'], nx._titles(p)[0]) for _, p in nx._public_packs(c) if nx.featured(p))

    def answers(self, uid, node, when, n=cs.NODE_DONE):
        for i in range(n):
            self.wrong(uid, node, when + i, n=i)

    def test_off_the_routes_are_not_there_and_the_pages_are_as_before(self):
        cid, uids, names = self.klass()
        node = self.node()[0]
        self.assertEqual(self.me('wanglaoshi', f'/api/next/class/picks?id={cid}')[0], 404)
        self.assertEqual(self.me('wanglaoshi', '/api/next/class/week', {'id': cid, 'kind': 'node', 'ref': node})[0], 404)
        self.assertNotIn('week', self.me('wanglaoshi', f'/api/next/class/teach?id={cid}')[1])
        member = self.me(names[0], '/api/next/class')[1]['member']
        self.assertNotIn('week', member)
        self.assertNotIn('studied', member)
        with app.db() as c:
            self.assertIsNone(cs.week_item(c, uids[0]))

    def test_only_the_teacher_picks_and_only_from_the_lists(self):
        self.on()
        cid, uids, names = self.klass()
        node, title = self.node()
        self.assertEqual(self.me(names[0], '/api/next/class/week', {'id': cid, 'kind': 'node', 'ref': node})[0], 404)
        self.assertEqual(self.me(names[0], f'/api/next/class/picks?id={cid}')[0], 404)
        for bad in ({'kind': 'node', 'ref': 'no-such-node'}, {'kind': 'pack', 'ref': 'no-such-pack'}, {'kind': 'text', 'ref': node}):
            self.assertEqual(self.me('wanglaoshi', '/api/next/class/week', {'id': cid, **bad})[0], 400, bad)
        st, picks = self.me('wanglaoshi', f'/api/next/class/picks?id={cid}')
        self.assertEqual(st, 200)
        self.assertTrue(picks['packs'] and picks['nodes'])
        self.assertTrue(all(p['id'].startswith('v5-') for p in picks['packs']))  # 精选 only
        st, picks = self.me('wanglaoshi', f'/api/next/class/picks?id={cid}&q={quote(title[:2])}')
        self.assertIn(node, [n['id'] for n in picks['nodes']])
        st, body = self.me('wanglaoshi', '/api/next/class/week', {'id': cid, 'kind': 'node', 'ref': node})
        self.assertEqual((st, body['week']['title']), (200, title))
        self.assertEqual(self.me('wanglaoshi', f'/api/next/class/teach?id={cid}')[1]['week']['id'], node)
        self.assertEqual(self.me(names[0], '/api/next/class')[1]['member']['week']['title'], title)
        st, body = self.me('wanglaoshi', '/api/next/class/week', {'id': cid, 'clear': True})
        self.assertEqual((st, body['week']), (200, None))
        self.assertIsNone(self.me(names[0], '/api/next/class')[1]['member']['week'])

    def test_the_class_and_the_teacher_see_numbers_up_to_yesterday_and_ones_own_at_once(self):
        self.on()
        cid, uids, names = self.klass(20)
        node = self.node()[0]
        with app.db() as c:
            self.assertEqual(cs.set_week(c, self.people['wanglaoshi'][2], {'id': cid, 'kind': 'node', 'ref': node}, now=MON + 3600)[1], 200)
            for u in uids[:12]:
                self.answers(u, node, MON + DAY)          # Tuesday
            for u in uids[12:14]:
                self.answers(u, node, TODAY + 3600)       # today: counted for no one until tomorrow; their own 已练 at once
            self.answers(uids[14], node, TODAY - DAY, n=cs.NODE_DONE - 1)  # 4 answers: not practised
            k = cs._class(c, cid)
            self.assertEqual(cs._week(c, k, WED, WED)['practised'], {'key': 'n', 'n': 14})   # up to now: today's two too
            self.assertEqual(cs._week(c, k, WED, TODAY)['practised'], {'key': 'n', 'n': 12})  # what the teacher sees: up to yesterday
            mine = cs.member_week(c, uids[0], now=WED)
            self.assertEqual(mine['week']['practised'], {'key': 'n', 'n': 12})
            self.assertTrue(mine['week']['done'])
            self.assertEqual(mine['studied'], {'key': 'n', 'n': 13})  # the 12 and the one with 4 answers, before today
            today_one = cs.member_week(c, uids[12], now=WED)['week']
            self.assertTrue(today_one['done'])                         # their own 已练 is at once
            self.assertFalse(cs.member_week(c, uids[19], now=WED)['week']['done'])

    def test_on_monday_a_member_waits_for_tomorrow_and_a_small_class_gets_no_number(self):
        self.on()
        cid, uids, names = self.klass(4)
        node = self.node()[0]
        with app.db() as c:
            cs.set_week(c, self.people['wanglaoshi'][2], {'id': cid, 'kind': 'node', 'ref': node}, now=MON + 3600)
            k = cs._class(c, cid)
            self.assertNotIn('practised', cs._week(c, k, WED, WED))      # 4 members: no number at all
            mine = cs.member_week(c, uids[0], now=WED)
            self.assertFalse(mine['ready'])
            self.assertNotIn('studied', mine)
        names += [self.person('late')[2] and 'late']
        self.assertEqual(self.me('late', '/api/next/class/join', {'code': self.console(f'/class?id={cid}')[1]['code']})[0], 200)
        with app.db() as c:
            mine = cs.member_week(c, uids[0], now=MON + 7200)
            self.assertTrue(mine['ready'])
            self.assertIsNone(mine['studied'])               # Monday: nothing up to yesterday this week yet
            self.assertIsNone(mine['week']['practised'])

    def test_a_featured_text_is_practised_once_its_comprehension_step_is_done(self):
        self.on()
        cid, uids, names = self.klass(10)
        pid, title = self.pack()
        with app.db() as c:
            cs.set_week(c, self.people['wanglaoshi'][2], {'id': cid, 'kind': 'pack', 'ref': pid}, now=MON + 3600)
        for u in uids[:5]:
            self.step(u, MON - 20 * DAY, pack=pid, step='check')   # read before: read is read
        self.step(uids[5], MON + DAY, pack=pid, step='listen')     # only listened: not yet
        with app.db() as c:
            mine = cs.member_week(c, uids[0], now=WED)
            self.assertEqual(mine['week']['practised'], {'key': 'n', 'n': 5})
            self.assertEqual((mine['week']['kind'], mine['week']['id'], mine['week']['title']), ('pack', pid, title))
            self.assertFalse(cs.member_week(c, uids[5], now=WED)['week']['done'])

    def test_a_text_taken_off_the_lists_is_not_picked_and_leaves_the_week(self):
        self.on()
        cid, uids, names = self.klass()
        pid, title = self.pack()
        self.assertEqual(self.me('wanglaoshi', '/api/next/class/week', {'id': cid, 'kind': 'pack', 'ref': pid})[0], 200)
        with app.db() as c:
            c.execute("INSERT INTO material_hidden(pack, by, at) VALUES(?, 'ops', ?)", (pid, 0))
            c.commit()
            nx._PACKS['key'] = None  # the material list is read again
            self.assertIsNone(cs.week_item(c, uids[0]))
        self.assertEqual(self.me('wanglaoshi', '/api/next/class/week', {'id': cid, 'kind': 'pack', 'ref': pid})[0], 400)

    def test_todays_row_for_a_member_and_none_for_others(self):
        self.on()
        cid, uids, names = self.klass()
        node, title = self.node()
        self.person('outsider')
        self.me('wanglaoshi', '/api/next/class/week', {'id': cid, 'kind': 'node', 'ref': node})
        with app.db() as c:
            self.assertEqual(cs.week_item(c, uids[0]), {'kind': 'node', 'id': node, 'title': title, 'done': False})
            import next_service as nx
            nx.save_profile(c, uids[0], {'level': 'B1', 'goal': 'work', 'themes': [], 'minutes': 15})
            home = nx.home(c, uids[0])  # 今日 gets it beside the plan, not as one of its steps
            self.assertEqual(home['class_week'], cs.week_item(c, uids[0]))
            self.assertNotIn(node, ' '.join(s['href'] for s in home['path']['steps'] if 'class' in s['key']))
            self.assertIsNone(cs.week_item(c, self.people['outsider'][2]))
            self.assertIsNone(cs.week_item(c, self.people['wanglaoshi'][2]))
        self.console('/class/active', {'id': cid, 'active': False})
        with app.db() as c:
            self.assertIsNone(cs.week_item(c, uids[0]))     # a stopped class has no 本周练

    def test_the_answers_never_name_a_learner(self):
        self.on()
        cid, uids, names = self.klass(12)
        node = self.node()[0]
        self.me('wanglaoshi', '/api/next/class/week', {'id': cid, 'kind': 'node', 'ref': node})
        for u in uids[:6]:
            self.answers(u, node, MON + 60)
        for who, path in (('wanglaoshi', f'/api/next/class/teach?id={cid}'), (names[0], '/api/next/class')):
            text = str(self.me(who, path)[1])
            for n in names[1:]:
                self.assertNotIn(n, text)
            for u in uids[1:]:
                self.assertNotIn(f"'user_id': {u}", text)

    def test_deleting_the_teacher_keeps_the_class_pick_without_them(self):
        self.on()
        cid, uids, names = self.klass()
        self.me('wanglaoshi', '/api/next/class/week', {'id': cid, 'kind': 'node', 'ref': self.node()[0]})
        import account_data
        with app.db() as c:
            account_data.forget(c, self.people['wanglaoshi'][2])
            self.assertEqual([r[0] for r in c.execute('SELECT by FROM class_week')], [None])


if __name__ == '__main__':
    unittest.main()
