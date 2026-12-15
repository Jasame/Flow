"""G1's learning-evidence contract, batch 1 (handoff-1215/G1-events.md §1, G1-rules.md §2; B6's privacy notes §8 items
1–6): the help an answer had (evidence_rules.support_level, G1's SUP cases as written in g1_rules_ref.py), the new
learning_events columns, item_exposures and item_ledger, kept 180 days / with the account, gone with 删除全部记录,
in 导出我的数据, and never read by a teacher's view."""
import json, os, re, sqlite3, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import app, ai_routes, account_data as ad, event_service as ev, evidence_rules as ER, history_service as hs  # noqa: E402
import progress_service as ps, next_service as nx, grammar_bank as GB, vocab_service as vs  # noqa: E402

DAY = 86400
NOW = 1797300000.0  # 2026-12-15 10:00 in China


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

    def test_assisted_follows_the_help_since_the_owner_decided(self):
        self.assertTrue(ER.ASSISTED_FROM_SUPPORT)  # G1.md §7 item 1, 2026-12-15; the 正式版 has no support to go by
        self.assertEqual([ER.assisted(0, s) for s in (None, 0, 1, 3)], [0, 0, 1, 1])  # help not known: the old value stays (ASS-06)
        self.assertEqual([ER.assisted(x, None) for x in (None, 0, 1)], [None, 0, 1])
        with patch.object(ER, 'ASSISTED_FROM_SUPPORT', False):  # switched back: its old meaning again
            self.assertEqual([ER.assisted(x, 1) for x in (None, 0, 1)], [None, 0, 1])


class Db(unittest.TestCase):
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


class EvidenceTables(Db):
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
        # written on the 内测版 only, as the chapter says: GrammarWrites.test_the_production_site_keeps_nothing_new


class GrammarWrites(Db):
    """Batch 2, grammar: every question given, answered and shown with its answer is on record, on the 内测版 only."""

    def setUp(self):
        super().setUp()
        self.uid = 1
        self.nid = self.c.execute("SELECT node FROM questions WHERE status='published' AND node IS NOT NULL GROUP BY node HAVING COUNT(*)>=8 ORDER BY node").fetchone()[0]
        p = patch.object(nx, 'phase1', return_value=True); self.beta = p.start(); self.addCleanup(p.stop)

    def right(self, qid):
        return self.c.execute('SELECT answer FROM questions WHERE id=?', (qid,)).fetchone()[0]

    def answer(self, qid, at=None, wrong=False, **data):
        n = self.right(qid)
        with patch('time.time', return_value=at or NOW):
            body, status = nx.node_answer(self.c, self.uid, {'question': qid, 'choice': (n + 1) % 2 if wrong else n, 'assisted': False, **data})
        self.assertEqual(status, 200)
        return dict(self.c.execute('SELECT * FROM learning_events WHERE item=? ORDER BY id DESC', (str(qid),)).fetchone())

    def given(self, event='issued'):
        return [(r['item'], r['surface']) for r in self.c.execute('SELECT * FROM item_exposures WHERE event=? ORDER BY id', (event,))]

    def test_a_points_page_gives_its_questions_once_a_day_and_the_answer_is_first(self):
        with patch('time.time', return_value=NOW):
            qs = [x['id'] for x in nx.node(self.c, self.uid, self.nid)[0]['practice']]
        self.assertEqual(self.given(), [(f'gq:{q}', 'node-page') for q in qs])
        e = self.answer(qs[0], NOW + 60)
        self.assertEqual((e['support'], e['first'], e['seen_answer'], e['family'], e['format'], e['assisted']), (1, 1, 0, f'gf:{qs[0]}', 'choice', 1))
        self.assertEqual(self.given('revealed'), [(f'gq:{qs[0]}', 'node-page')])
        led = dict(self.c.execute('SELECT * FROM item_ledger WHERE family=?', (f'gf:{qs[0]}',)).fetchone())
        self.assertEqual((led['first_issued'], led['first_attempt'], led['first_revealed'], led['max_support']), (NOW, NOW + 60, NOW + 60, 1))
        e = self.answer(qs[0], NOW + 3 * DAY)  # days later: not its first answer, and its answer was shown before
        self.assertEqual((e['first'], e['seen_answer']), (0, 1))
        self.assertEqual(e['assisted'], 1)  # the lesson is on that page, whatever the page says
        with patch.object(ER, 'ASSISTED_FROM_SUPPORT', False):
            self.assertEqual(self.answer(qs[1], NOW + 60)['assisted'], 0)  # without the switch: as the page says
        self.assertEqual(self.c.execute('SELECT first_attempt FROM item_ledger WHERE family=?', (f'gf:{qs[0]}',)).fetchone()[0], NOW + 60)

    def test_a_question_answered_before_the_ledger_is_not_new(self):
        q = self.c.execute("SELECT id FROM questions WHERE node=? AND status='published'", (self.nid,)).fetchone()[0]
        self.beta.return_value = False
        self.answer(q)
        self.beta.return_value = True
        e = self.answer(q, NOW + 5 * DAY)
        self.assertEqual((e['first'], e['seen_answer']), (0, 1))

    def test_the_help_goes_by_where_the_question_was_given_not_by_what_the_page_says(self):
        with patch('time.time', return_value=NOW):
            qs = [x['id'] for x in nx.node(self.c, self.uid, self.nid)[0]['practice']]
        self.assertEqual(self.answer(qs[0], NOW + 60, **{'from': 'mix'})['support'], 1)  # given on the point's page: 1, not mix's 0
        with patch('time.time', return_value=NOW + 100):
            ev.issue(self.c, self.uid, 'mix', [GB.keys(qs[1])])
        self.assertEqual(self.answer(qs[1], NOW + 160, **{'from': 'mix'})['support'], 0)  # given there too
        other = self.c.execute("SELECT id FROM questions WHERE status='published' AND node IS NOT NULL AND node!=?", (self.nid,)).fetchone()[0]
        self.assertEqual(self.answer(other, NOW + 200, **{'from': 'mix'})['support'], 0)  # nothing on record: an older page's word

    def test_only_a_page_it_was_given_on_within_a_day_is_taken_at_its_word(self):
        q = self.c.execute("SELECT id FROM questions WHERE node=? AND status='published'", (self.nid,)).fetchone()[0]
        item = GB.keys(q)[0]
        for at, surface in ((NOW - 3 * DAY, 'node-page'), (NOW - 2 * DAY, 'mix')):
            ev.expose(self.c, self.uid, 'issued', surface, [GB.keys(q)], at)
        with patch('time.time', return_value=NOW):
            said = lambda x: ev.surface_of(self.c, self.uid, item, x)
            self.assertEqual([said(x) for x in ('node-page', 'mix', 'review')], ['mix'] * 3)  # none today: the last one
            ev.expose(self.c, self.uid, 'issued', 'node-page', [GB.keys(q)], NOW - 3600)
            self.assertEqual([said(x) for x in ('node-page', 'mix')], ['node-page'] * 2)  # mix was two days ago
            ev.expose(self.c, self.uid, 'issued', 'exam', [GB.keys(q)], NOW - 60)
            self.assertEqual([said(x) for x in ('node-page', 'mix', 'exam')], ['node-page', 'exam', 'exam'])

    def test_an_answer_seen_within_a_day_is_help_wherever_it_is_answered(self):
        import exam_service as es
        switched = lambda: patch.object(ER, 'ASSISTED_FROM_SUPPORT', True)
        ids = [r[0] for r in self.c.execute("SELECT id FROM questions WHERE node=? AND status='published' ORDER BY id", (self.nid,))]
        show = lambda qs, at: ev.expose(self.c, self.uid, 'revealed', 'exam', [GB.keys(q) for q in qs], at)
        show(ids[:2], NOW - 3600); show(ids[2:3], NOW - DAY - 60)
        with patch.object(ER, 'ASSISTED_FROM_SUPPORT', False):
            self.assertEqual(self.answer(ids[0], **{'from': 'mix'})['assisted'], 0)  # without the switch: as the page says
        with switched():
            self.assertEqual([self.answer(q, **{'from': 'mix'})['assisted'] for q in ids[1:4]], [1, 0, 0])  # an hour ago, over a day ago, never
            self.assertEqual(self.answer(ids[4])['assisted'], 1)  # the point's page has the lesson on it
        with patch('time.time', return_value=NOW):  # the exam's page and the starting check say nothing about it: the server looks
            paper = es.paper(self.c, self.uid, next(k for k in es.EXAMS if es.EXAMS[k]['book'] in vs.book_words()))[0]
            grammar = [x['id'] for x in next(p for p in paper['parts'] if p['key'] == 'grammar')['items']]
            items = [x['id'] for x in nx.get(self.c, self.uid, '/api/next/placement', {})[0]['items']]
            placed = next(i for i in items if i not in grammar)  # both are drawn at random; one in both would be answered twice at one instant
            show([grammar[0], placed], NOW - 60)
            with switched():
                es.submit(self.c, self.uid, {'paper': paper['paper'], 'answers': {'grammar': [self.right(i) for i in grammar]}, 'seconds': 60})
                GB.placement_score(self.c, self.uid, {'answers': [{'question': i, 'choice': self.right(i)} for i in items], 'final': True}, NOW)
        for src, first in (('next-exam', grammar[0]), ('next-place', placed)):
            rows = {r['item']: r['assisted'] for r in self.c.execute('SELECT item, assisted FROM learning_events WHERE source LIKE ?', (src + ':%',))}
            self.assertGreater(len(rows), 1)
            self.assertEqual(rows.pop(str(first)), 1, src)
            self.assertIn(0, rows.values(), src)

    def test_the_production_site_keeps_the_old_meaning_after_the_switch(self):
        self.beta.return_value = False
        with patch.object(ER, 'ASSISTED_FROM_SUPPORT', True), patch('time.time', return_value=NOW):
            q = nx.node(self.c, self.uid, self.nid)[0]['practice'][0]['id']
            ev.schema(self.c)
            self.assertEqual((self.answer(q)['assisted'], ev.switched_at(self.c)), (0, None))

    def test_the_first_start_after_the_switch_is_kept(self):
        self.c.execute('DELETE FROM next_switches'); self.c.commit()  # the database's first start was on the 内测版 already
        with patch.object(ER, 'ASSISTED_FROM_SUPPORT', False):
            ev.schema(self.c)
        self.beta.return_value = False; ev.schema(self.c)  # the 正式版 has the code and no switch
        self.assertIsNone(ev.switched_at(self.c))
        for t in (NOW, NOW + DAY):  # every later start leaves it
            with patch.object(nx, 'phase1', return_value=True), patch.object(ER, 'ASSISTED_FROM_SUPPORT', True), patch('time.time', return_value=t):
                ev.schema(self.c)
        self.assertEqual(ev.switched_at(self.c), NOW)

    def test_rounds_the_starting_check_and_the_exam_are_on_record(self):
        items = nx.GB.mix(self.c, self.uid, topic=nx.nodes_meta(self.c)[self.nid]['topic'])[0]['items']
        self.assertEqual(self.given(), [(f"gq:{x['id']}", 'mix') for x in items])
        pair = next((a, b) for a in nx.nodes_meta(self.c) for b, _ in __import__('graph_links').confusable(a) if b in nx.nodes_meta(self.c))
        items = nx.GB.mix(self.c, self.uid, pair=','.join(pair))[0]['items']
        self.assertLessEqual({(f"gq:{x['id']}", 'mix-pair') for x in items}, set(self.given()))
        items = nx.get(self.c, self.uid, '/api/next/placement', {})[0]['items']
        self.assertLessEqual({(f"gq:{x['id']}", 'placement') for x in items}, set(self.given()))
        done = nx.GB.placement_score(self.c, self.uid, {'answers': [{'question': x['id'], 'choice': self.right(x['id'])} for x in items], 'final': True})[0]
        self.assertTrue(done['done'])
        rows = self.c.execute("SELECT support,format,family FROM learning_events WHERE source LIKE 'next-place:%'").fetchall()
        self.assertTrue(rows)
        self.assertEqual({(r['support'], r['format']) for r in rows}, {(0, 'choice')})

    def test_the_starting_check_keeps_every_question_whose_answer_it_gave(self):
        items = nx.get(self.c, self.uid, '/api/next/placement', {})[0]['items']
        bands = [[x for x in items if nx.node_level(self.c.execute('SELECT node FROM questions WHERE id=?', (x['id'],)).fetchone()[0]) == b] for b in GB.BANDS[:2]]
        wrong = lambda xs: [{'question': x['id'], 'choice': (self.right(x['id']) + 1) % 2} for x in xs]
        right = lambda xs: [{'question': x['id'], 'choice': self.right(x['id'])} for x in xs]
        out = GB.placement_score(self.c, self.uid, {'answers': right(bands[0])}, NOW)[0]
        self.assertEqual((out, self.given('revealed')), ({'done': False}, []))  # no answer given yet, nothing to keep
        out = GB.placement_score(self.c, self.uid, {'answers': right(bands[0]) + wrong(bands[1])}, NOW)[0]
        self.assertEqual((out['done'], out['level']), (True, GB.BANDS[0]))
        told = {f"gq:{x['id']}" for x in out['results']}
        self.assertEqual({i for i, _ in self.given('revealed')}, told)
        self.assertEqual(len(told), 2 * GB.PER_BAND)
        # the misses above the level are no evidence about their points, as before; the questions are old ones all the same
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM learning_events WHERE source LIKE 'next-place:%'").fetchone()[0], GB.PER_BAND)
        e = self.answer(bands[1][0]['id'], NOW + 2 * DAY)
        self.assertEqual((e['first'], e['seen_answer']), (0, 1))

    def test_a_question_answered_once_stays_an_old_one_after_the_records_are_deleted(self):
        import history_service as hs
        with patch('time.time', return_value=NOW):
            qs = [x['id'] for x in nx.node(self.c, self.uid, self.nid)[0]['practice']]
        self.answer(qs[0], NOW + 60)
        self.assertEqual(hs.delete_all(self.c, self.uid, {'mistakes': False})[1], 200)
        with patch('time.time', return_value=NOW + DAY):
            nx.node(self.c, self.uid, self.nid)  # given again: a line in the ledger with no answer in it
        e = self.answer(qs[0], NOW + DAY + 60)
        self.assertEqual((e['first'], e['seen_answer']), (0, 1))
        e = self.answer(qs[1], NOW + DAY + 60)  # never answered
        self.assertEqual((e['first'], e['seen_answer']), (1, 0))

    def test_any_familys_answers_are_found_after_the_ledger_is_gone(self):
        ev.record(self.c, self.uid, 'card:1', 'review:1', 'card', 'card:1', correct=1, created=NOW, family='cf:cat:recall')
        self.assertEqual(ev.firsts(self.c, self.uid, 'cf:cat:recall', 1, NOW + 60), (0, 1))
        self.assertEqual(ev.firsts(self.c, self.uid, 'cf:cat:spell', 0, NOW + 60), (1, 0))
        self.assertEqual(ev.firsts(self.c, self.uid + 1, 'cf:cat:recall', 1, NOW + 60), (1, 0))  # another learner's

    def test_a_mistake_back_as_another_question_is_on_record(self):
        q = self.c.execute("SELECT id FROM questions WHERE node=? AND status='published'", (self.nid,)).fetchone()[0]
        self.answer(q, NOW, wrong=True)
        with patch('time.time', return_value=NOW + 2 * DAY):
            card = next(x for x in vs.queue(self.c, self.uid, part='other')['items'] if x.get('variant'))
        self.assertIn((f"gq:{card['variant']['id']}", 'review-retry'), self.given())
        self.assertNotEqual(card['variant']['id'], q)
        self.assertEqual(self.answer(card['variant']['id'], NOW + 2 * DAY + 60, **{'from': 'mix'})['support'], 1)  # the point is named above it

    def test_the_exam_paper(self):
        import exam_service as es
        exam = next(k for k in es.EXAMS if es.EXAMS[k]['book'] in vs.book_words())
        paper = es.paper(self.c, self.uid, exam)[0]
        ids = [x['id'] for x in next(p for p in paper['parts'] if p['key'] == 'grammar')['items']]
        texts = [(p['pack'], len(p['items'])) for p in next(p for p in paper['parts'] if p['key'] == 'reading')['passages']]
        read = [f'rq:{pid}:{i}' for pid, n in texts for i in range(n)]
        self.assertTrue(read)
        self.assertEqual(self.given(), [(f'gq:{i}', 'exam') for i in ids] + [(q, 'exam') for q in read])
        picks = [self.right(i) for i in ids]
        picks[-1] = None  # left blank
        self.assertEqual(es.submit(self.c, self.uid, {'paper': paper['paper'], 'answers': {'grammar': picks, 'reading': [0] + [None] * (len(read) - 1)},
                                                      'seconds': 60})[1], 200)
        rows = [dict(r) for r in self.c.execute("SELECT * FROM learning_events WHERE source LIKE 'next-exam:%' ORDER BY id")]
        self.assertEqual([r['item'] for r in rows], [str(i) for i in ids[:-1]])
        self.assertEqual({(r['support'], r['assisted'], r['first'], r['seen_answer'], r['format']) for r in rows}, {(0, 0, 1, 0, 'choice')})
        self.assertEqual({i for i, _ in self.given('revealed')}, {f'gq:{i}' for i in ids} | set(read))  # the blank ones' answers were shown too
        tried = [r[0] is not None for r in self.c.execute("SELECT first_attempt FROM item_ledger WHERE family LIKE 'rf:%' ORDER BY rowid")]
        self.assertEqual(sum(tried), 1)  # a question left blank was not tried
        self.assertEqual(self.answer(ids[-1], NOW + 30 * DAY)['seen_answer'], 1)

    def test_a_busy_database_does_not_cost_the_page(self):
        with patch.object(ev, 'expose', side_effect=sqlite3.OperationalError('database is locked')):
            self.assertEqual(nx.node(self.c, self.uid, self.nid)[1], 200)

    def test_a_locked_database_does_not_hold_the_page_up(self):
        waits = lambda: self.c.execute('PRAGMA busy_timeout').fetchone()[0]
        usual, other = waits(), sqlite3.connect(app.DB, isolation_level=None)
        self.addCleanup(other.close)
        other.execute('BEGIN IMMEDIATE')  # another request is writing, and takes its time
        began = time.monotonic()
        self.assertEqual(nx.node(self.c, self.uid, self.nid)[1], 200)
        self.assertLess(time.monotonic() - began, 5)  # not the 15 seconds an answer may wait
        other.execute('ROLLBACK')
        self.assertEqual((self.given(), waits()), ([], usual))  # the next answer waits as long as before
        nx.node(self.c, self.uid, self.nid)
        self.assertTrue(self.given())

    def test_an_answer_shown_again_the_same_day_counts_from_the_later_time(self):
        show = lambda event, at: ev.expose(self.c, self.uid, event, 'mix', [('gq:1', 'gf:1')], at)
        times = lambda event: [r[0] for r in self.c.execute('SELECT created FROM item_exposures WHERE event=? ORDER BY id', (event,))]
        for event in ('issued', 'revealed'):
            for at in (NOW, NOW + 600, NOW + 60):  # the last one arrives late
                show(event, at)
        self.assertEqual((times('issued'), times('revealed')), ([NOW], [NOW + 600]))
        self.assertEqual(self.c.execute('SELECT first_revealed FROM item_ledger').fetchone()[0], NOW)

    def test_an_earlier_answer_that_arrives_last_takes_the_first(self):
        other = self.c.execute("INSERT INTO users(username,password) VALUES('ma','x')").lastrowid
        def answer(uid, family, at):
            first, seen = ev.firsts(self.c, uid, family, 0, at)
            ev.record(self.c, uid, 'n', f'{family}{at}', 'choice', family, created=at, first=first, seen_answer=seen, family=family)
            ev.expose(self.c, uid, 'revealed', 'check', [(family, family)], at)
        for uid, family, at in ((1, 'a', NOW + DAY), (1, 'b', NOW + DAY), (other, 'a', NOW + DAY), (1, 'a', NOW)):
            answer(uid, family, at)
        ev.record(self.c, 1, 'n', 'said', 'retell', 'c', created=NOW + DAY, first=1, family='c')  # no answer to see: that stays unknown
        answer(1, 'c', NOW)
        rows = {(r['user_id'], r['family'], r['created'] - NOW): (r['first'], r['seen_answer']) for r in self.c.execute('SELECT * FROM learning_events')}
        self.assertEqual(rows, {(1, 'a', 0): (1, 0), (1, 'a', DAY): (0, 1), (1, 'b', DAY): (1, 0), (other, 'a', DAY): (1, 0),
                                (1, 'c', 0): (1, 0), (1, 'c', DAY): (0, None)})

    def test_a_guest_leaves_nothing(self):
        nx.node(self.c, None, self.nid)
        self.assertEqual(self.given(), [])

    def test_the_production_site_keeps_nothing_new(self):
        self.beta.return_value = False
        q = nx.node(self.c, self.uid, self.nid)[0]['practice'][0]['id']
        e = self.answer(q)
        self.assertEqual([e[k] for k, _ in ev.ATTEMPT_COLUMNS], [None] * 7)
        for t in ('item_exposures', 'item_ledger'):
            self.assertEqual(self.c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0], 0)


class ReadingWrites(Db):
    """Batch 2, reading: a text's questions given, answered and shown with their answers, on the 内测版 only."""

    PACK = 'graded-quiet-room-a2'  # a text of a family: its B1 and B2 versions ask the same questions

    def setUp(self):
        super().setUp()
        self.uid = 1
        p = patch.object(nx, 'phase1', return_value=True); self.beta = p.start(); self.addCleanup(p.stop)

    def pack(self, pid=None):
        return json.loads(nx._pack_row(self.c, self.uid, pid or self.PACK)['content'])

    def fam(self, i, pid=None):
        import practice_service as pr
        return pr.asked(self.pack(pid), i)

    def give(self, at=NOW, pid=None, **k):
        with patch('time.time', return_value=at):
            body, status = nx.material(self.c, self.uid, pid or self.PACK, **k)
        self.assertEqual(status, 200)
        return body

    def answer(self, now=NOW + 60, pid=None, i=0, wrong=False, **data):
        """What 23-study-check.js sends (at, sent: when it was answered and sent, by the device's clock), its answer event back."""
        pid = pid or self.PACK
        q = self.pack(pid)['questions'][i]
        body = {'pack': pid, 'index': i, 'choice': (q['answer'] + wrong) % len(q['options']), 'assisted': False, 'support': [], **data}
        with patch('time.time', return_value=now):
            out, status = nx.check(self.c, self.uid, {k: v for k, v in body.items() if v is not None})
        self.assertEqual((status, out['correct']), (200, not wrong))
        return dict(self.c.execute('SELECT * FROM learning_events WHERE source=?', (f'next:{pid}:q{i}',)).fetchone())

    def rows(self, event):
        return [(r['item'], r['family'], r['surface'], r['version']) for r in self.c.execute('SELECT * FROM item_exposures WHERE event=? ORDER BY id', (event,))]

    def led(self, family):
        r = self.c.execute('SELECT * FROM item_ledger WHERE user_id=? AND family=?', (self.uid, family)).fetchone()
        return dict(r) if r else None

    def test_a_text_gives_its_questions_and_the_answer_is_first(self):
        self.give()
        n = len(self.pack()['questions'])
        self.assertEqual(self.rows('issued'), [(f'rq:{self.PACK}:{i}', self.fam(i), 'check', '1') for i in range(n)])
        self.assertEqual(self.rows('revealed'), [])
        e = self.answer()
        self.assertEqual((e['support'], e['first'], e['seen_answer'], e['family'], e['format'], e['assisted'], e['created']),
                         (0, 1, 0, self.fam(0), 'choice', 0, NOW + 60))
        self.assertEqual(self.rows('revealed'), [(f'rq:{self.PACK}:0', self.fam(0), 'check', '1')])
        led = self.led(self.fam(0))
        self.assertEqual((led['first_issued'], led['first_attempt'], led['first_revealed'], led['max_support']), (NOW, NOW + 60, NOW + 60, 0))
        self.assertIsNone(self.led(self.fam(1))['first_attempt'])

    def test_another_version_of_the_text_is_the_same_question(self):
        self.answer()
        e = self.answer(NOW + 2 * DAY, 'graded-quiet-room-b1')
        self.assertEqual((e['family'], e['first'], e['seen_answer']), (self.fam(0), 0, 1))
        self.assertEqual(self.answer(NOW + 2 * DAY, 'graded-quiet-room-b1', 1)['first'], 1)  # its second question is still new

    def test_help_and_an_older_page(self):
        self.assertEqual(self.answer(support=['lookup'], assisted=True)['support'], 1)
        self.assertEqual(self.answer(i=1, support=['zh'], assisted=True)['support'], 2)
        e = self.answer(pid='graded-deadline-a2', support=None, assisted=None)  # said nothing: unknown, not 0
        self.assertEqual((e['support'], e['first'], e['channel'], e['ms']), (None, 1, None, None))

    def test_the_same_answer_sent_again_is_one_answer(self):
        version = self.give()['check_version']
        body = {'round_id': 'r1', 'check_version': version}
        self.answer(**body)
        before = [tuple(r) for t in ('learning_events', 'item_exposures', 'item_ledger') for r in self.c.execute(f'SELECT * FROM {t}')]
        e = self.answer(NOW + DAY, **body)
        self.assertEqual((e['first'], e['created']), (1, NOW + 60))
        self.assertEqual([tuple(r) for t in ('learning_events', 'item_exposures', 'item_ledger') for r in self.c.execute(f'SELECT * FROM {t}')], before)

    def test_an_answer_sent_late_belongs_to_its_own_day(self):
        self.answer(NOW + 3 * DAY, 'graded-quiet-room-b1')  # on the computer, on the fourth day
        e = self.answer(NOW + 4 * DAY, at=NOW + 60)  # on the phone, on the first day, without a network until the fifth
        self.assertEqual((e['created'], e['first'], e['seen_answer']), (NOW + 60, 1, 0))
        self.assertNotIn('late', json.loads(e['details']))
        self.assertEqual(self.led(self.fam(0))['first_attempt'], NOW + 60)
        later = self.c.execute("SELECT * FROM learning_events WHERE item='graded-quiet-room-b1'").fetchone()
        self.assertEqual((later['first'], later['seen_answer']), (0, 1))  # the fourth day's answer was not the first after all
        for k, at in ((0, NOW + 60 - 7.1 * DAY), (1, NOW + 2 * DAY)):  # too old, or a clock far ahead: counted when it came
            e = self.answer(pid='graded-deadline-a2', i=k, at=at)
            self.assertEqual((e['created'], json.loads(e['details'])['late']), (NOW + 60, 1))
        for k, at, when in ((0, NOW + 60 - 6.9 * DAY, NOW + 60 - 6.9 * DAY), (1, NOW + 70, NOW + 60)):  # within the window; a little ahead
            e = self.answer(pid='graded-club-budget-a2', i=k, at=at)
            self.assertEqual((e['created'], json.loads(e['details']).get('late')), (when, None))

    def test_a_wrong_clock_does_not_move_an_answer(self):
        for off in (-2 * DAY, -120, 3600, 30 * DAY):  # how far the device's clock is from the right time
            at = NOW + off
            self.answer(NOW + 1, at=at, sent=at + 1)  # answered and sent at once
            e = self.answer(NOW + 2 * DAY, 'graded-quiet-room-b1', at=at + DAY, sent=at + 2 * DAY)  # the next day, sent a day later
            self.assertEqual((e['created'], e['first'], e['seen_answer'], json.loads(e['details']).get('late')), (NOW + DAY, 0, 1, None), off)
            self.assertEqual(self.led(self.fam(0))['first_attempt'], NOW)
            for t in ('learning_events', 'next_check_answers', 'item_ledger', 'item_exposures'):
                self.c.execute('DELETE FROM ' + t)
        for k, (at, sent) in enumerate(((True, 5), ('9', 5), (float('nan'), NOW), (-5, NOW), (10 ** 400, NOW), (None, NOW))):  # nothing to go by: now
            self.assertEqual(nx._answered_at({'at': at, 'sent': sent})[1], False, k)
        with patch('time.time', return_value=NOW):
            for sent in ('x', True, 10 ** 400, float('inf')):  # no telling when it was sent: at as it is
                self.assertEqual(nx._answered_at({'at': NOW - 100, 'sent': sent}), (NOW - 100, False))

    def test_an_answer_sent_late_is_one_study_day(self):
        n = len(self.pack()['questions'])
        for k in range(n):
            self.answer(NOW + 2 * DAY, i=k, at=NOW + k)
        self.assertEqual(len(ps.study_days(self.c, self.uid)), 1)
        self.assertEqual(self.c.execute("SELECT created FROM next_progress WHERE step='check'").fetchone()[0], NOW + n - 1)

    def test_nobody_elses_records_count(self):
        mine, self.uid = self.uid, 2
        row = nx._pack_row(self.c, 2, self.PACK)
        p = json.loads(row['content']); p['questions'][0]['rev'] = 2
        self.give()
        self.beta.return_value = False
        self.answer(NOW, 'graded-quiet-room-b1')  # in the records from before the ledger
        self.beta.return_value, self.uid = True, mine
        self.assertFalse(hs.listing(self.c, mine, {})[0]['marks'])
        self.c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(p, ensure_ascii=False), self.PACK)); self.c.commit()
        e = self.answer()
        self.assertEqual((e['first'], e['seen_answer'], json.loads(e['details'])['rev']), (1, 0, 2))

    def test_a_copy_on_the_phone_is_sent_not_seen(self):
        """The app keeps today's texts on the phone by itself, answers and all (99-boot.js keepTodayOffline)."""
        self.assertIn('answers', self.give(offline=True))
        n = len(self.pack()['questions'])
        self.assertEqual(self.rows('issued'), [(f'rq:{self.PACK}:{i}', self.fam(i), 'offline', '1') for i in range(n)])
        self.assertEqual((self.rows('revealed'), self.led(self.fam(0))), ([], None))
        self.assertTrue(hs.listing(self.c, self.uid, {})[0]['marks'])  # kept all the same, so it can be deleted
        e = self.answer(NOW + 3 * DAY, at=NOW + DAY)  # answered without a network, sent two days later
        self.assertEqual((e['first'], e['seen_answer'], e['created']), (1, 0, NOW + DAY))
        led = self.led(self.fam(0))
        self.assertEqual((led['first_issued'], led['first_attempt'], led['first_revealed']), (None, NOW + DAY, NOW + DAY))
        self.assertEqual([r[0] for r in self.c.execute("SELECT created FROM item_exposures WHERE event='revealed'")], [NOW + DAY])
        e = self.answer(NOW + 4 * DAY, 'graded-quiet-room-b1')
        self.assertEqual((e['first'], e['seen_answer']), (0, 1))

    def test_a_question_answered_once_stays_an_old_one_after_the_records_are_deleted(self):
        self.answer()
        self.assertEqual(hs.delete_all(self.c, self.uid, {'mistakes': False})[1], 200)
        self.give(NOW + DAY, 'graded-quiet-room-b1')
        e = self.answer(NOW + DAY + 60, 'graded-quiet-room-b1')
        self.assertEqual((e['first'], e['seen_answer']), (0, 1))
        self.assertEqual(self.answer(NOW + DAY + 60, 'graded-quiet-room-b1', 1)['first'], 1)

    def test_a_question_answered_by_listening_first_is_an_old_one_in_the_text(self):
        pid = 'graded-quiet-room-b1'
        i = nx.listen_questions(self.pack(pid))[0]
        with patch('time.time', return_value=NOW):
            self.assertEqual(nx.listen_check(self.c, self.uid, {'pack': pid, 'index': i, 'choice': 0, 'support': 0})[1], 200)
        e = self.answer(NOW + 60, pid, i)
        self.assertEqual((e['family'], e['first'], e['seen_answer']), (self.fam(i), 0, 1))

    def test_a_question_answered_before_the_ledger_is_not_new(self):
        self.beta.return_value = False
        self.answer()
        self.answer(pid='graded-deadline-a2')
        self.beta.return_value = True
        e = self.answer(NOW + DAY, 'graded-quiet-room-b1')
        self.assertEqual((e['first'], e['seen_answer']), (0, 1))
        self.assertEqual(self.answer(NOW + DAY, 'graded-club-budget-a2')['first'], 1)  # another family
        self.assertEqual(self.answer(NOW + DAY, 'graded-deadline-a2', 1)['first'], 1)  # the same text's other question

    def test_another_version_is_the_same_question_only_if_it_asks_the_same(self):
        a2, b1, b2 = (f'graded-quiet-room-{x}-r30' for x in ('a2', 'b1', 'b2'))  # the versions on the site
        self.assertTrue(self.fam(0, a2).startswith('rf:family:graded-quiet-room:'))
        self.assertEqual(self.fam(0, a2), self.fam(0, b1))
        self.assertEqual(len({self.fam(0, a2), self.fam(0, b2), *(self.fam(1, x) for x in (a2, b1, b2))}), 5)
        for old in (True, False):  # in the records from before the ledger, then in the ledger
            self.beta.return_value = not old
            self.answer(NOW, a2); self.answer(NOW, a2, 1)
            self.beta.return_value = True
            got = [(e['first'], e['seen_answer']) for e in (self.answer(NOW + DAY, b1), self.answer(NOW + DAY, b1, 1), self.answer(NOW + DAY, b2))]
            self.assertEqual(got, [(0, 1), (1, 0), (1, 0)], old)
            for t in ('learning_events', 'next_check_answers', 'item_ledger', 'item_exposures'):
                self.c.execute('DELETE FROM ' + t)

    def test_a_reworded_prompt_and_an_imported_text(self):
        import practice_service as pr
        ask = lambda q, **p: pr.asked({'id': 'x', 'family': 'f', 'questions': [q], **p}, 0)
        was = ask({'prompt': 'What\'s  the "main" idea?'})
        self.assertEqual(was, ask({'prompt': 'what’s the main idea'}))  # case, spaces and punctuation are one
        self.assertNotEqual(was, ask({'prompt': 'What is the main point?'}))
        self.assertEqual(was, ask({'prompt': 'What is the main point?', 'fam': was}))  # reworded: the family it had
        self.assertEqual(ask({'prompt': 'Why?'}, family=None), 'rf:x:0')  # the learner's own text: by its number

    def test_the_prompts_on_the_site_tell_the_questions_apart(self):
        import practice_service as pr
        right, many = {}, 0
        for r in self.c.execute('SELECT id, content FROM lab_packs WHERE owner IS NULL').fetchall():
            p = json.loads(r['content'])
            keys = [pr.asked(p, i) for i in range(len(p.get('questions') or []))]
            self.assertEqual(len(set(keys)), len(keys), r['id'])  # no text asks one thing twice
            for k, q in zip(keys, p.get('questions') or []):
                many += k in right
                self.assertEqual(right.setdefault(k, q['options'][q['answer']]), q['options'][q['answer']], (r['id'], k))
        self.assertGreater(many, 100)  # versions that do ask the same

    def test_a_wording_whose_length_gives_the_answer_away(self):
        import practice_service as pr
        pid = 'graded-average-journey-a2'
        self.assertEqual(pr.flaws()[pid], {'1': [1]})
        row = nx._pack_row(self.c, self.uid, pid)
        def wording(k):  # B4's rewording counts up, the question stays
            p = json.loads(row['content']); p['questions'][1]['rev'] = k
            self.c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(p, ensure_ascii=False), pid)); self.c.commit()
        wording(1); self.give(NOW, pid)
        wording(2)
        d = json.loads(self.answer(NOW + 60, pid, 1)['details'])  # the page still showed the first wording
        self.assertEqual((d['rev'], d.get('flawed')), (1, 1))
        self.assertEqual([v for *_, v in self.rows('revealed')], ['1'])
        self.c.execute('DELETE FROM learning_events'); self.c.execute('DELETE FROM next_check_answers')
        self.give(NOW + 120, pid)  # the same day, the page opened again: the second wording is on record too
        self.assertEqual([v for q, _, _, v in self.rows('issued') if q == f'rq:{pid}:1'], ['1', '2'])
        d = json.loads(self.answer(NOW + 180, pid, 1)['details'])
        self.assertEqual((d['rev'], d.get('flawed')), (2, None))

    def test_an_answer_seen_within_a_day_is_help_in_any_version_of_the_text(self):
        with patch.object(ER, 'ASSISTED_FROM_SUPPORT', True):
            self.assertEqual(self.answer()['assisted'], 0)
            self.assertEqual(self.answer(NOW + 3600, 'graded-quiet-room-b1')['assisted'], 1)  # the same question, an hour later
            self.c.execute('DELETE FROM learning_events'); self.c.execute('DELETE FROM next_check_answers')
            self.assertEqual(self.answer(NOW + 7200)['assisted'], 1)  # this reply shows the answer too: not the one that counts
            self.c.execute('DELETE FROM learning_events'); self.c.execute('DELETE FROM next_check_answers')
            self.assertEqual(self.answer(NOW + 3 * DAY)['assisted'], 0)
            self.assertIsNone(self.answer(NOW + 3 * DAY + 60, 'graded-quiet-room-b1', support=None, assisted=None)['assisted'])  # help not known
            ev.expose(self.c, self.uid, 'revealed', 'listen', [('lq:x', self.fam(1))], NOW + 9 * DAY + 7200)  # after it was answered offline
            late = self.answer(NOW + 9 * DAY + 10800, i=1, at=NOW + 9 * DAY + 3600, sent=NOW + 9 * DAY + 10800)
            self.assertEqual((late['created'], late['assisted']), (NOW + 9 * DAY + 3600, 0))

    def test_the_days_exam_text_and_the_starting_check(self):
        import exam_sprint as sp, ability_radar as ar
        exam = sp.available()[0] if isinstance(sp.available(), (list, tuple)) else sorted(sp.available())[0]
        s = sp.reading_set(self.c, self.uid, exam, sp.READING)[0]['set']
        ids = [f"rq:{s['id']}:{i}" for i in range(len(s['items']))]
        self.assertEqual([(q, f) for q, _, f, _ in self.rows('issued')], [(q, 'exam') for q in ids])
        self.assertEqual(sp.reading_submit(self.c, self.uid, {'exam': exam, 'type': sp.READING, 'set': s['id'], 'answers': [0]})[1], 200)
        self.assertEqual([q for q, *_ in self.rows('revealed')], ids)
        fam = [f for _, f, *_ in self.rows('revealed')]
        self.assertEqual([self.led(f)['first_attempt'] is not None for f in fam], [True] + [False] * (len(ids) - 1))
        self.c.execute('DELETE FROM item_exposures')
        p = ar.comprehension_test(self.c, self.uid, 'reading', seed=1)[0]['passages'][0]
        ids = [f"rq:{p['pack']}:{q['i']}" for q in p['questions']]
        self.assertEqual([(q, f) for q, _, f, _ in self.rows('issued')], [(q, 'assess') for q in ids])
        self.assertEqual(ar.comprehension_score(self.c, self.uid, {'kind': 'reading', 'answers': [{'pack': p['pack'], 'i': q['i'], 'choice': 0} for q in p['questions']]})[1], 200)
        self.assertEqual([(q, f) for q, _, f, _ in self.rows('revealed')], [(q, 'assess') for q in ids])

    def test_the_page_offers_to_delete_the_question_records_alone(self):
        self.assertFalse(hs.listing(self.c, self.uid, {})[0]['marks'])
        self.answer()
        r = hs.listing(self.c, self.uid, {})[0]
        self.assertEqual((r['total'], r['marks']), (0, True))
        self.assertEqual(hs.delete_all(self.c, self.uid, {'mistakes': False})[1], 200)
        self.assertFalse(hs.listing(self.c, self.uid, {})[0]['marks'])
        self.beta.return_value = False  # the 正式版's answer is as it was
        self.assertEqual(hs.listing(self.c, self.uid, {})[0], {'items': [], 'more': False, 'total': 0, 'last': None})

    def test_a_guest_and_the_production_site_keep_nothing_new(self):
        with patch('time.time', return_value=NOW):
            nx.material(self.c, None, self.PACK)
        self.beta.return_value = False
        self.give(); self.give(offline=True)
        e = self.answer(NOW + DAY, at=NOW)
        self.assertEqual([e[k] for k, _ in ev.ATTEMPT_COLUMNS], [None] * 7)
        self.assertEqual((e['created'], json.loads(e['details'])), (NOW + DAY, {'choice': self.pack()['questions'][0]['answer'], 'rev': 1}))
        for t in ('item_exposures', 'item_ledger'):
            self.assertEqual(self.c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
