"""让老师看到我练没练 (class_service, 第一期: the 内测版 only): asked once when joining (〔同意〕〔先不〕), joining either
way, switched on or off any time. The teacher sees, for those who agreed, the name they chose and two ticks for this week
(to yesterday) and last: studied a step, practised 本周练; nothing else. Under 14 a guardian also agrees. The rest are
only a count ("N 人没开"), and the class numbers on the teacher's page are over the rest alone, none under 5 of them.
Off (正式版) the route is a 404 and the pages are as before. Times are fixed (a Wednesday)."""
import datetime, json, os, sys, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import app, class_service as cs, next_service as nx  # noqa: E402
from test_classes import Classes, DAY  # noqa: E402

TZ = datetime.timezone(datetime.timedelta(hours=8))
WED = datetime.datetime(2026, 12, 9, 15, 0, tzinfo=TZ).timestamp()   # a Wednesday, 15:00 in Beijing
MON = datetime.datetime(2026, 12, 7, tzinfo=TZ).timestamp()
TODAY = datetime.datetime(2026, 12, 9, tzinfo=TZ).timestamp()


class ShowTests(Classes):
    def setUp(self):
        super().setUp()
        self.beta = patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'})

    def on(self):
        self.beta.start()
        self.addCleanup(self.beta.stop)
        nx.phase1_use('')

    def klass(self, size, back=60 * DAY):
        self.person('wanglaoshi')
        cid, code = self.make()
        names = self.joined_class(size, code, back=back)
        return cid, code, names, [self.people[n][2] for n in names]

    def teach(self, cid, now=WED):
        with app.db() as c:
            return cs.teach(c, self.people['wanglaoshi'][2], cid, now=now)[0]

    def test_off_nothing_new(self):
        cid, code, names, ids = self.klass(5)
        self.assertEqual(self.me(names[0], '/api/next/class/show', {'on': True})[0], 404)
        self.assertNotIn('roster', self.me('wanglaoshi', f'/api/next/class/teach?id={cid}')[1])
        self.assertNotIn('show', self.me(names[0], '/api/next/class')[1]['member'])

    def test_asked_at_join_either_answer_joins_and_the_switch_changes_it(self):
        self.on()
        self.person('wanglaoshi')
        cid, code = self.make()
        self.person('xiaoli'); self.person('xiaozhang')
        st, body = self.me('xiaoli', '/api/next/class/join', {'code': code, 'show': True, 'alias': '李同学'})
        self.assertEqual(st, 200, body)
        self.assertEqual(body['member']['show'], {'on': True, 'shown': True, 'asked': True, 'alias': '李同学', 'under14': False, 'guardian': False, 'no_age': False, 'active': True})
        st, body = self.me('xiaozhang', '/api/next/class/join', {'code': code, 'show': False})
        self.assertEqual((st, body['member']['show']['on'], body['member']['show']['asked']), (200, False, True))  # 先不: in the class all the same
        t = self.teach(cid)
        self.assertEqual([r['name'] for r in t['roster']], ['李同学'])
        self.assertIsNone(t['hidden'])  # 2 members: never how many have it off under 5 (it would say who joined)
        self.assertNotIn('xiaozhang', json.dumps(t, ensure_ascii=False))
        self.assertEqual(self.me('xiaozhang', '/api/next/class/show', {'on': True})[0], 200)
        self.assertEqual(sorted(r['name'] for r in self.teach(cid)['roster']), ['xiaozhang', '李同学'])  # the user name until they choose one
        self.me('xiaoli', '/api/next/class/show', {'on': False})
        self.assertEqual([r['name'] for r in self.teach(cid)['roster']], ['xiaozhang'])
        self.me('xiaozhang', '/api/next/class/leave', {})
        self.assertEqual(self.teach(cid)['roster'], [])  # leaving: off the list at once
        self.assertEqual(self.me('xiaoli', '/api/next/class/show', {'alias': 'x' * 21})[0], 400)

    def test_an_older_member_is_asked_once(self):
        self.on()
        cid, code, names, ids = self.klass(5)
        show = self.me(names[0], '/api/next/class')[1]['member']['show']
        self.assertEqual((show['on'], show['asked']), (False, False))
        self.me(names[0], '/api/next/class/show', {'on': False})  # 先不
        show = self.me(names[0], '/api/next/class')[1]['member']['show']
        self.assertEqual((show['on'], show['asked']), (False, True))  # answered: not asked again

    def test_under_14_needs_a_guardian_too(self):
        self.on()
        cid, code, names, ids = self.klass(5)
        with app.db() as c:
            c.execute("UPDATE users SET age_band='u14', guardian_ok=? WHERE id=?", (MON, ids[0])); c.commit()
        self.me(names[0], '/api/next/class/show', {'on': True})
        self.assertEqual(self.teach(cid)['roster'], [])  # agreed, but no guardian's tick for this: not shown
        self.assertFalse(self.me(names[0], '/api/next/class')[1]['member']['show']['shown'])
        self.me(names[0], '/api/next/class/show', {'on': True, 'guardian': True})
        self.assertEqual(len(self.teach(cid)['roster']), 1)
        self.me(names[0], '/api/next/class/show', {'on': False})
        self.me(names[0], '/api/next/class/show', {'on': True})
        self.assertEqual(self.teach(cid)['roster'], [])  # off clears the guardian's too: asked again
        self.me(names[0], '/api/next/class/show', {'on': True, 'guardian': True})
        self.assertEqual(len(self.teach(cid)['roster']), 1)
        with app.db() as c:  # the band changed away and back: a new guardian agreement, the old tick does not carry over
            c.execute('UPDATE users SET guardian_ok=? WHERE id=?', (WED + DAY * 30, ids[0])); c.commit()
        self.assertEqual(self.teach(cid)['roster'], [])

    def test_the_guardian_unticking_takes_it_back_and_no_band_is_shown_to_nobody(self):
        self.on()
        cid, code, names, ids = self.klass(5)
        with app.db() as c:
            c.execute("UPDATE users SET age_band='u14', guardian_ok=? WHERE id=?", (MON, ids[0]))
            c.execute("UPDATE users SET age_band=NULL WHERE id=?", (ids[1],)); c.commit()
        self.me(names[0], '/api/next/class/show', {'on': True, 'guardian': True})
        self.me(names[1], '/api/next/class/show', {'on': True})
        t = self.teach(cid)
        self.assertEqual([r['name'] for r in t['roster']], [names[0]])  # no 年龄段 on record: not shown
        self.assertTrue(self.me(names[1], '/api/next/class')[1]['member']['show']['no_age'])
        self.me(names[0], '/api/next/class/show', {'on': True, 'guardian': False})  # the parent unticks it
        self.assertEqual(self.teach(cid)['roster'], [])
        self.assertEqual(self.teach(cid)['hidden'], 5)  # 5 members: how many have it off may show

    def test_classmates_see_the_class_numbers_only_when_they_tell_nothing_about_those_with_it_off(self):
        self.on()
        cid, code, names, ids = self.klass(10)
        for u in ids:
            self.step(u, MON + DAY)
        with app.db() as c:
            mine = lambda: cs.member_week(c, ids[0], now=WED)
            self.assertEqual(mine()['studied'], {'key': 'all'})          # 10 off (nobody shown): as before
            for n in names[:7]:
                self.me(n, '/api/next/class/show', {'on': True})
            m = mine()                                                  # 3 off: the class line held back
            self.assertTrue(m.get('paused')); self.assertNotIn('studied', m)
            for n in names[7:]:
                self.me(n, '/api/next/class/show', {'on': True})
            m = mine()                                                  # 0 off: the list tells it all anyway
            self.assertFalse(m.get('paused')); self.assertEqual(m['studied'], {'key': 'all'})
            for n in names[:5]:
                self.me(n, '/api/next/class/show', {'on': False})
            m = mine()                                                  # 5 off: shown as a number on the teacher's page too
            self.assertFalse(m.get('paused')); self.assertEqual(m['studied'], {'key': 'all'})

    def test_the_class_number_less_the_list_never_gives_a_masked_number(self):
        # the review's case: 10, 5 agreed and studied, 5 off and none studied. The teacher's page shows the 5 off as
        # 「不到 5」; the class's 5 less the list's 5 would give exactly 0 of them: so the classmates' line is held back
        self.on()
        cid, code, names, ids = self.klass(10)
        for u in ids[:5]:
            self.step(u, MON + DAY)
        for n in names[:5]:
            self.me(n, '/api/next/class/show', {'on': True})
        with app.db() as c:
            self.assertEqual(cs._class(c, cid) is not None, True)
            m = cs.member_week(c, ids[0], now=WED)
            self.assertTrue(m.get('paused')); self.assertNotIn('studied', m)

    def test_a_week_without_a_pick_has_no_practice_column(self):
        self.on()
        cid, code, names, ids = self.klass(5)
        self.me(names[0], '/api/next/class/show', {'on': True})
        self.assertEqual(self.teach(cid)['roster_weeks'], {'this': False, 'last': False})
        with app.db() as c:
            cs.set_week(c, self.people['wanglaoshi'][2], {'id': cid, 'kind': 'node', 'ref': self.nodes[0][0]}, now=MON + 3600)
        self.assertEqual(self.teach(cid)['roster_weeks'], {'this': True, 'last': False})

    def test_two_ticks_this_week_to_yesterday_and_last_week_nothing_more(self):
        self.on()
        cid, code, names, ids = self.klass(6)
        node = self.nodes[0][0]
        for n in names[:3]:
            self.me(n, '/api/next/class/show', {'on': True})
        with app.db() as c:
            cs.set_week(c, self.people['wanglaoshi'][2], {'id': cid, 'kind': 'node', 'ref': node}, now=MON + 3600)
            c.execute('INSERT INTO class_week VALUES(?,?,?,?,?,?)', (cid, cs._monday(WED - 7 * DAY)[0], 'node', node, None, MON - 7 * DAY + 60))
            c.commit()
        self.step(ids[0], MON + DAY)                     # this week, before today
        for i in range(cs.NODE_DONE):
            self.wrong(ids[0], node, MON + DAY + i, n=i)  # and 本周练
        self.step(ids[1], TODAY + 3600)                  # only today: counted tomorrow
        self.step(ids[2], MON - 3 * DAY)                 # last week
        rows = {r['name']: r for r in self.teach(cid)['roster']}
        self.assertEqual(rows[names[0]]['this'], {'studied': True, 'practised': True})
        self.assertEqual(rows[names[1]]['this'], {'studied': False, 'practised': False})
        self.assertEqual(rows[names[2]]['last'], {'studied': True, 'practised': False})
        for r in rows.values():
            self.assertEqual(set(r), {'name', 'this', 'last'})
            self.assertEqual(set(r['this']), {'studied', 'practised'})
        on_monday = {r['name']: r for r in self.teach(cid, now=MON + 3600)['roster']}
        self.assertIsNone(on_monday[names[0]]['this']['studied'])  # Monday: nothing up to yesterday yet

    def test_class_numbers_cover_only_the_rest_and_none_under_5_of_them(self):
        self.on()
        cid, code, names, ids = self.klass(6)
        for u in ids:
            self.step(u, MON + DAY)
        self.me(names[0], '/api/next/class/show', {'on': True}); self.me(names[1], '/api/next/class/show', {'on': True})
        t = self.teach(cid)
        self.assertEqual((t['hidden'], t['active_7d']), (4, None))  # 4 not shown: no number, else 6 less the 2 named tells
        self.assertTrue(all(w['studied'] is None for w in t['weeks']))
        cid2 = None
        self.me(names[1], '/api/next/class/show', {'on': False})
        t = self.teach(cid)
        self.assertEqual((t['hidden'], t['active_7d']), (5, {'key': 'all'}))  # 5 not shown, all studied

    def test_export_carries_it_deleting_the_account_removes_it_and_the_console_has_none(self):
        self.on()
        cid, code, names, ids = self.klass(5)
        self.me(names[0], '/api/next/class/show', {'on': True, 'alias': '小李'})
        import account_data
        with app.db() as c:
            u = c.execute('SELECT * FROM users WHERE id=?', (ids[0],)).fetchone()
            row = json.loads(account_data.records(c, u))['tables']['class_members'][0]
            self.assertEqual(row['alias'], '小李')
            self.assertTrue(row['show_ok'])
        detail = json.dumps(self.console(f'/class?id={cid}')[1], ensure_ascii=False)
        self.assertNotIn('小李', detail)
        for f in ('console_data.py', 'flow_admin.py'):
            text = (Path(app.ROOT) / f).read_text(encoding='utf-8')
            self.assertNotIn('show_ok', text); self.assertNotIn('roster(', text)
        with app.db() as c:
            account_data.forget(c, ids[0])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM class_members WHERE alias='小李'").fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
