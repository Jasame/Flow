"""G1's learning-evidence contract, batch 1 (handoff-1215/G1-events.md §1, G1-rules.md §2; B6's privacy notes §8 items
1–6): the help an answer had (evidence_rules.support_level, G1's SUP cases as written in g1_rules_ref.py), the new
learning_events columns, item_exposures and item_ledger, kept 180 days / with the account, gone with 删除全部记录,
in 导出我的数据, and never read by a teacher's view."""
import os, re, sqlite3, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import app, ai_routes, account_data as ad, event_service as ev, evidence_rules as ER, history_service as hs  # noqa: E402
import progress_service as ps  # noqa: E402

DAY = 86400


class SupportCases(unittest.TestCase):
    """G1-rules.md §2: the cases of g1_rules_ref.py (A0 2026-12-15: the acceptance tests), word for word."""

    def test_g1_support_cases(self):
        L = ER.support_level
        cases = [
            ('SUP-01 语法页默认 1', L('node-page'), 1),
            ('SUP-02 语法页客户端报 0 不能压低', L('node-page', 0), 1),
            ('SUP-03 阅读题点开译文', L('check', 2), 2),
            ('SUP-04 阅读题旧页面什么都没报：未知', L('check', None), None),
            ('SUP-15 阅读题新页面报 0（没用帮助）', L('check', 0), 0),
            ('SUP-16 阅读题页面没报，但服务器记了看原文', L('check', None, server_events=[2]), 2),
            ('SUP-17 语法点页旧页面没报，仍按默认 1', L('node-page', None), 1),
            ('SUP-18 混合练习旧页面没报，仍按默认 0（作答前没有可点的帮助）', L('mix', None), 0),
            ('SUP-05 未登记的界面，客户端报 0', L('somewhere-new', 0), None),
            ('SUP-06 未登记的界面，客户端报 2', L('somewhere-new', 2), 2),
            ('SUP-07 服务器自己记的示范优先', L('task', 0, server_events=[3]), 3),
            ('SUP-08 旧记录', L('legacy'), None),
            ('SUP-09 mix 普通回合默认 0', L('mix'), 0),
            ('SUP-10 mix 点开讲解', L('mix', 2), 2),
            ('SUP-11 辨析回合默认 1', L('mix-pair', 0), 1),
            ('SUP-12 错题换题点名语法点', L('review-retry'), 1),
            ('SUP-13 模拟考试', L('exam', None), 0),
        ]
        for cid, got, want in cases:
            with self.subTest(cid):
                self.assertEqual(got, want)

    def test_the_seven_parameters_are_the_defaults_a0_set(self):
        self.assertEqual((ER.SAME_SITTING, ER.DELAY, ER.NEW_SCENE_DELAY, ER.STALE, ER.ALPHA, ER.RECENT, ER.LISTEN_WINDOW),
                         (6 * 3600, 12 * 3600, 7 * DAY, 90 * DAY, 0.05, 5, 14 * DAY))

    def test_what_a_page_reports_as_a_level(self):
        lv = ER.client_level
        self.assertIsNone(lv({}))  # an older page: said nothing
        self.assertIsNone(lv({'assisted': 'no'}))  # nothing that makes sense
        self.assertEqual(lv({'assisted': False}), 0)
        self.assertEqual((lv({'assisted': 0}), lv({'assisted': 1}), lv({'assisted': 2})), (0, 1, None))  # 0/1 as numbers too, nothing else
        self.assertEqual(lv({'assisted': False, 'support': []}), 0)
        self.assertEqual(lv({'assisted': True, 'support': ['lookup']}), 1)  # a word looked up: a cue
        self.assertEqual(lv({'assisted': True, 'support': ['lookup', 'zh']}), 2)  # 中文辅助: a translation
        self.assertEqual(lv({'assisted': True, 'support': ['made-up']}), 1)  # help it cannot name is still help
        self.assertEqual(lv({'support': 3}), 3)  # a later page may say the level itself
        self.assertIsNone(lv({'support': True}))  # not a level
        self.assertIsNone(lv({'support': 7}))

    def test_assisted_keeps_its_meaning_until_the_owner_decides(self):
        self.assertFalse(ER.ASSISTED_FROM_SUPPORT)  # G1.md §7 item 1 is the owner's call
        self.assertEqual([ER.assisted(x, 1) for x in (None, 0, 1)], [None, 0, 1])
        with patch.object(ER, 'ASSISTED_FROM_SUPPORT', True):
            self.assertEqual([ER.assisted(0, s) for s in (None, 0, 1, 3)], [None, 0, 1, 1])


class EvidenceTables(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (patch.object(app, 'DB', Path(self.tmp.name) / 'e.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                  patch.dict(os.environ, {'FLOW_DATA_DIR': self.tmp.name})):
            p.start(); self.addCleanup(p.stop)
        app.init()
        self.c = app.db(); self.addCleanup(self.c.close)
        for n in ('lin', 'mei'):
            self.c.execute("INSERT INTO users(username,password,age_band) VALUES(?,?,'18+')", (n, 'h'))
        self.c.commit()

    def expose(self, uid, item, event, created, op='op-1'):
        self.c.execute('INSERT OR IGNORE INTO item_exposures(user_id,item,family,event,level,surface,op,created) VALUES(?,?,?,?,?,?,?,?)',
                       (uid, item, 'gf:' + item, event, None, 'node-page', op, created))

    def test_an_older_database_gets_the_new_columns_and_its_rows_stay_unknown(self):
        db = sqlite3.connect(':memory:'); db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE users(id INTEGER PRIMARY KEY)')
        db.execute('''CREATE TABLE learning_events(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,node TEXT NOT NULL,source TEXT NOT NULL,
            kind TEXT NOT NULL,item TEXT NOT NULL,context TEXT NOT NULL DEFAULT '',correct INTEGER,assisted INTEGER,evaluator TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '{}',created REAL NOT NULL,UNIQUE(user_id,node,source))''')
        db.execute("INSERT INTO learning_events(user_id,node,source,kind,item,correct,assisted,evaluator,created) VALUES(1,'n','s','choice','1',1,0,'rule',1)")
        ev.schema(db); ev.schema(db)  # twice: nothing added the second time
        cols = [r[1] for r in db.execute('PRAGMA table_info(learning_events)')]
        self.assertEqual(cols[-7:], [n for n, _ in ev.ATTEMPT_COLUMNS])
        row = db.execute('SELECT * FROM learning_events').fetchone()
        self.assertEqual([row[n] for n, _ in ev.ATTEMPT_COLUMNS], [None] * 7)  # history is not filled in as independent

    def test_record_keeps_what_it_is_given_and_leaves_the_rest_unknown(self):
        ev.record(self.c, 1, 'n', 's1', 'choice', '1', correct=True, assisted=0)
        ev.record(self.c, 1, 'n', 's2', 'choice', '2', correct=False, assisted=1, support=2, first=True, family='gf:2', format='choice',
                  channel='tap', ms=4200, seen_answer=False)
        rows = {r['source']: r for r in self.c.execute('SELECT * FROM learning_events WHERE user_id=1')}
        self.assertEqual([rows['s1'][n] for n, _ in ev.ATTEMPT_COLUMNS], [None] * 7)
        self.assertEqual([rows['s2'][n] for n, _ in ev.ATTEMPT_COLUMNS], [2, 1, 'gf:2', 'choice', 'tap', 4200, 0])

    def test_one_request_giving_several_items_keeps_each_and_a_replay_keeps_one(self):
        # B6 item 6: one op for a request that gives several questions must not swallow all but one
        for item in ('gq:1', 'gq:2', 'gq:3'):
            self.expose(1, item, 'issued', 100)
        self.expose(1, 'gq:1', 'revealed', 101)
        self.expose(1, 'gq:1', 'issued', 102)  # the same op again (a retry): ignored
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM item_exposures').fetchone()[0], 4)

    def test_exposures_go_after_180_days_and_the_ledger_stays(self):
        now = 1_800_000_000
        self.expose(1, 'gq:1', 'issued', now - 181 * DAY, op='old')
        self.expose(1, 'gq:2', 'issued', now - 179 * DAY, op='new')
        self.c.execute('INSERT INTO item_ledger(user_id,family,first_issued) VALUES(1,?,?)', ('gf:1', now - 400 * DAY))
        self.c.commit()
        self.assertEqual(ev.exposures_prune(self.c, now), 1)
        self.assertEqual([r[0] for r in self.c.execute('SELECT item FROM item_exposures')], ['gq:2'])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM item_ledger').fetchone()[0], 1)

    def test_the_prune_runs_once_a_day_from_the_sites_loop(self):
        day = (1796000000 // DAY) * DAY
        with patch.object(ev, 'exposures_prune') as prune, patch.object(ai_routes, 'check_budget'), patch.object(ai_routes, 'nightly'), \
                patch.object(ai_routes, 'prune'):
            ai_routes.tick(self.c, day + 300)
            prune.assert_not_called()
            ai_routes.tick(self.c, day)
        prune.assert_called_once_with(self.c, day)

    def test_delete_all_takes_the_learners_item_records_and_no_one_elses(self):
        for uid in (1, 2):
            self.expose(uid, 'gq:1', 'issued', 100)
            self.c.execute('INSERT INTO item_ledger(user_id,family,first_issued) VALUES(?,?,?)', (uid, 'gf:1', 100))
        self.c.commit()
        self.assertEqual(hs.delete_all(self.c, 1, {'mistakes': False})[1], 200)
        for t in ('item_exposures', 'item_ledger'):
            self.assertEqual([r[0] for r in self.c.execute(f'SELECT user_id FROM {t}')], [2], t)

    def test_the_export_explains_each_table(self):
        for t in ('item_exposures', 'item_ledger', 'learning_events'):
            self.assertIn(t, ad.GUIDE)
        self.assertIn('180 天后删', ad.GUIDE['item_exposures'])
        tables = {r[0] for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertLessEqual({'item_exposures', 'item_ledger'}, tables)

    def test_a_teachers_view_reads_none_of_the_new_tables(self):
        # B6 item 5: class_service reads progress_service.DAY_TABLES and learning_events only
        for t in ('item_exposures', 'item_ledger', 'task_outcomes', 'exp_assignments'):
            self.assertNotIn(t, ps.DAY_TABLES)
            self.assertNotIn(t, (HERE / 'class_service.py').read_text(encoding='utf-8'))

    def test_the_privacy_chapter_says_it_and_says_beta(self):
        text = (HERE / 'public' / 'guide' / 'guide.md').read_text(encoding='utf-8')
        chapter = text[text.index('# 隐私和数据 {#privacy}'):]
        chapter = chapter[:chapter.index('\n# ', 1)]
        self.assertIn('- **做题记录（内测版）**', chapter)  # 个人信息收集清单
        self.assertTrue(re.search(r'^- 做题记录（内测版）：.*180 天', chapter, re.M))  # 保存多久
        # written on the 内测版 only, as the chapter says (next_service: support=… if phase1())
        src = (HERE / 'next_service.py').read_text(encoding='utf-8')
        self.assertEqual(len(re.findall(r'support=level if phase1\(\) else None', src)), 2)


if __name__ == '__main__':
    unittest.main()
