"""背稿's records (recite.py, R2; plan in shared notes recite-coach/plan.md 10.1): a pasted text is saved as the learner's
own article (a short toast too), a 课文 is used as it is; each paragraph climbs its own ladder by the learner's marks;
deleting the text takes its places and tries with it (and the pasted article, not a 课文); tries go after 180 days;
another account sees nothing; with the 内测版 switch off every route is 404. The path page (B9) and 今日 (B1) read
recite_progress and recite_today."""
import base64
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, ai_quota, next_service as nx, recite  # noqa: E402

TOAST = 'Could I have everyone\'s attention for a moment? Please raise your glasses to Anna, and to the next ten years.'
SPEECH = """Good morning, everyone. Three years ago, I could not order a coffee in English. Today, I want to tell you how I learned to stop being afraid of my own voice.

For a long time, I believed that I had to be perfect before I could speak. So I waited. I read grammar books, I memorized word lists, and I said nothing.

So here is my message: do not wait to be ready. Begin with one sentence, and let it carry you to the next. Thank you."""
PID = 'v5-science-b2-noise-cancelling'
AI_ENV = {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
          'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0'}
AUDIO = {'mime_type': 'audio/webm', 'data': base64.b64encode(b'\x1aE\xdf\xa3' + b'\0' * 64).decode()}
P0 = 'Good morning, everyone. Three years ago, I could not order a coffee in English. Today, I want to tell you how I learned to stop being afraid of my own voice.'
P1 = 'For a long time, I believed that I had to be perfect before I could speak. So I waited. I read grammar books, I memorized word lists, and I said nothing.'
P2 = 'So here is my message: do not wait to be ready. Begin with one sentence, and let it carry you to the next. Thank you.'


class ReciteApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 't.db'); self.p.start()
        self.on = patch.object(recite, 'on', return_value=True); self.on.start()
        self.tts = patch('tts_service.start_pack'); self.tts.start()  # no read-aloud voice made in a test
        app.init(); self.c = app.db()
        for n in ('learner', 'other'):
            self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()

    def tearDown(self):
        self.c.close(); self.tts.stop(); self.on.stop(); self.p.stop(); self.tmp.cleanup()

    def post(self, path, data, uid=1):
        return nx.post(self.c, uid, '/api/next/recite/' + path, data)

    def get(self, path, q=None, uid=1):
        return nx.get(self.c, uid, path, q or {})

    def new(self, **kw):
        res, status = self.post('paste', {'text': SPEECH, 'title': 'My speech', 'purpose': 'speech', **kw})
        self.assertEqual(status, 200, res)
        return res['id']

    def test_a_pasted_text_is_the_learners_own_article_and_a_short_toast_is_enough(self):
        rid = self.new()
        row = self.c.execute('SELECT * FROM next_recite WHERE id=?', (rid,)).fetchone()
        self.assertEqual((row['strict'], row['own_pack']), ('word', 1))
        self.assertEqual(self.c.execute('SELECT owner, origin FROM lab_packs WHERE id=?', (row['pack'],)).fetchone()[:], (1, 'import'))
        res, status = self.post('paste', {'text': TOAST, 'purpose': 'toast'})
        self.assertEqual(status, 200, res)
        res, status = nx.post(self.c, 1, '/api/next/import', {'text': TOAST})  # an import still needs 200 characters
        self.assertEqual(status, 400)
        self.assertEqual(self.post('paste', {'text': 'Hi.'})[1], 400)
        self.assertEqual(self.post('new', {'text': TOAST})[1], 400)  # pasted text only through its own (guarded) route
        self.assertEqual(self.post('paste', {'text': TOAST, 'purpose': ['x']})[1], 200)  # a list is no purpose, no crash

    def test_the_same_text_twice_is_one_record(self):
        rid = self.new()
        self.post('edit', {'id': rid, 'due': recite.day(time.time() + 5 * 86400)})
        res, _ = self.post('paste', {'text': SPEECH, 'purpose': 'report'})
        self.assertEqual((res['id'], res['existing']), (rid, True))
        row = self.c.execute('SELECT strict, due FROM next_recite WHERE id=?', (rid,)).fetchone()
        self.assertEqual(row['strict'], 'bone')
        self.assertIsNotNone(row['due'])  # not sent again: kept

    def test_a_built_in_text_is_used_as_it_is_and_stays_when_deleted(self):
        res, status = self.post('new', {'pack': PID, 'purpose': 'lesson'})
        self.assertEqual(status, 200)
        self.post('delete', {'id': res['id']})
        self.assertTrue(self.c.execute('SELECT 1 FROM lab_packs WHERE id=?', (PID,)).fetchone())
        self.assertEqual(self.post('new', {'pack': 'no-such-pack'})[1], 404)

    def test_the_layout_today_and_a_paragraph_climbing_the_ladder(self):
        due = recite.day(time.time() + 10 * 86400)
        rid = self.new(due=due, minutes=15)
        res, status = self.get('/api/next/recite/one', {'id': [str(rid)]})
        self.assertEqual(status, 200)
        self.assertEqual(res['shadow_version'], nx.material(self.c, 1, res['pack'])[0]['shadow_version'])
        self.assertEqual(len(res['paragraphs']), 3)
        self.assertEqual(res['days_left'], 10)
        self.assertEqual(res['today']['tasks'][0]['method'], 'listen')  # the first time: listen
        s = res['paragraphs'][0]['sentences'][1]
        self.assertTrue(s['initials'].startswith('T y a, I c n o'))
        self.assertTrue(s['keywords'])
        self.assertEqual(self.post('self', {'id': rid, 'para': 0, 'level': 1, 'ok': True})[0]['level'], 2)
        self.assertEqual(self.post('self', {'id': rid, 'para': 0, 'level': 1, 'ok': True})[1], 409)  # not at that level any more
        self.c.execute('UPDATE next_recite_paras SET level=3 WHERE recite=? AND para=0', (rid,))
        self.assertEqual(self.post('self', {'id': rid, 'para': 0, 'level': 3, 'ok': True})[0], {'level': 3, 'streak': 1, 'up': False})
        self.assertEqual(self.post('self', {'id': rid, 'para': 0, 'level': 3, 'ok': True})[0], {'level': 4, 'streak': 0, 'up': True})
        self.assertEqual(self.post('self', {'id': rid, 'para': 5, 'level': 3, 'ok': True})[1], 400)
        res, _ = self.get('/api/next/recite/one', {'id': [str(rid)]})
        self.assertEqual(res['levels'], [4, 1, 1])
        self.assertEqual(len(res['history']), 2)  # 听熟 is kept on the text (heard), the 409 one is nothing

    def test_dates_and_settings(self):
        rid = self.new()
        self.assertEqual(self.post('edit', {'id': rid, 'due': '2020-01-01'})[1], 400)
        self.assertEqual(self.post('edit', {'id': rid, 'due': 'soon'})[1], 400)
        self.assertEqual(self.post('edit', {'id': rid, 'strict': 'point', 'minutes': 25, 'due': ''})[1], 200)
        row = self.c.execute('SELECT strict, minutes, due FROM next_recite WHERE id=?', (rid,)).fetchone()
        self.assertEqual(tuple(row), ('point', 25, None))
        outline = [{'title': '开场' * 30, 'keywords': {'0': ['morning']}}]
        self.post('edit', {'id': rid, 'outline': outline})
        res, _ = self.get('/api/next/recite/one', {'id': [str(rid)]})
        self.assertEqual(res['paragraphs'][0]['title'], ('开场' * 30)[:recite.TITLE_MAX])
        self.assertEqual(res['paragraphs'][0]['sentences'][0]['keywords'], ['morning'])
        self.post('edit', {'id': rid, 'outline': [{'title': '开场', 'keywords': {'0': []}}]})  # cleared: none, not the automatic ones
        res, _ = self.get('/api/next/recite/one', {'id': [str(rid)]})
        self.assertEqual(res['paragraphs'][0]['sentences'][0]['keywords'], [])

    def test_deleting_takes_everything_with_it_and_another_account_sees_nothing(self):
        rid = self.new()
        pack = self.c.execute('SELECT pack FROM next_recite WHERE id=?', (rid,)).fetchone()[0]
        self.post('self', {'id': rid, 'para': 0, 'level': 1, 'ok': True})
        self.assertEqual(self.get('/api/next/recite/one', {'id': [str(rid)]}, uid=2)[1], 404)
        self.assertEqual(self.post('delete', {'id': rid}, uid=2)[1], 404)
        self.assertEqual(self.get('/api/next/recite', uid=2)[0]['items'], [])
        self.assertEqual(self.post('delete', {'id': rid})[1], 200)
        for t in ('next_recite', 'next_recite_paras', 'next_recite_tries'):
            self.assertEqual(self.c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0], 0, t)
        self.assertIsNone(self.c.execute('SELECT 1 FROM lab_packs WHERE id=?', (pack,)).fetchone())

    def test_tries_go_after_180_days_with_the_ai_results(self):
        rid = self.new()
        self.post('self', {'id': rid, 'para': 0, 'level': 1, 'ok': True})
        self.c.execute('UPDATE next_recite_tries SET created=?', (time.time() - 181 * 86400,))
        ai_quota.prune(self.c)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_recite_tries').fetchone()[0], 0)

    def test_every_table_has_the_account_for_the_export_and_deletion(self):
        for t in ('next_recite', 'next_recite_paras', 'next_recite_tries'):
            self.assertIn('user_id', [r[1] for r in self.c.execute(f'PRAGMA table_info({t})')])

    def test_the_path_page_and_today(self):
        self.assertEqual(recite.recite_progress(self.c, 1), {'done': 0, 'current': None})
        self.assertIsNone(recite.recite_today(self.c, 1))
        rid = self.new(due=recite.day(time.time() + 3 * 86400))
        self.assertEqual(recite.recite_progress(self.c, 1)['current'], {'title': 'My speech', 'level': 1, 'open': f'#/recite/{rid}'})
        step = recite.recite_today(self.c, 1)
        self.assertEqual((step['days_left'], step['state']), (3, 'todo'))
        self.post('self', {'id': rid, 'para': 0, 'level': 1, 'ok': True})
        self.assertEqual(recite.recite_today(self.c, 1)['state'], 'heard')  # only listened: 听过, not done
        now = time.time()
        for when in (now - 86400, now):  # the whole text passed without it, then again the next day: 背过
            self.c.execute("INSERT INTO next_recite_tries(user_id, recite, para, method, ok, created) VALUES(1,?,NULL,'full',1,?)", (rid, when))
        self.assertEqual(recite.recite_progress(self.c, 1)['done'], 1)
        self.assertEqual(recite.recite_today(self.c, 1)['state'], 'done')

    def test_learnt_stays_after_its_tries_are_pruned(self):
        rid = self.new()
        now = time.time()
        for when in (now - 86400, now):
            self.c.execute("INSERT INTO next_recite_tries(user_id, recite, para, method, ok, created) VALUES(1,?,NULL,'full',1,?)", (rid, when))
        self.assertEqual(recite.recite_progress(self.c, 1)['done'], 1)
        self.c.execute('UPDATE next_recite_tries SET created=?', (now - 181 * 86400,))
        ai_quota.prune(self.c)
        self.assertEqual(recite.recite_progress(self.c, 1)['done'], 1)

    def test_a_past_day_is_put_away_and_not_the_current_text(self):
        old = self.new()
        self.c.execute("UPDATE next_recite SET due='2026-01-01' WHERE id=?", (old,))
        soon, _ = self.post('paste', {'text': TOAST, 'title': 'Toast', 'due': recite.day(time.time() + 3 * 86400)})
        self.assertEqual(recite.recite_progress(self.c, 1)['current']['title'], 'Toast')
        items = self.get('/api/next/recite')[0]['items']
        self.assertEqual([i['id'] for i in items], [soon['id'], old])
        self.assertTrue(items[1]['archived'])

    def test_deleting_the_article_in_my_imports_deletes_its_records(self):
        rid = self.new()
        self.post('self', {'id': rid, 'para': 0, 'level': 1, 'ok': True})
        self.c.execute('UPDATE next_recite_paras SET level=3 WHERE recite=?', (rid,))
        self.post('self', {'id': rid, 'para': 0, 'level': 3, 'ok': True})
        pack = self.c.execute('SELECT pack FROM next_recite WHERE id=?', (rid,)).fetchone()[0]
        self.assertEqual(nx.post(self.c, 1, '/api/next/import/delete', {'id': pack})[1], 200)
        for t in ('next_recite', 'next_recite_paras', 'next_recite_tries'):
            self.assertEqual(self.c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0], 0, t)

    def test_a_text_whose_material_is_gone_can_still_be_deleted_and_does_not_hide_today(self):
        gone = self.new(due=recite.day(time.time() + 1 * 86400))
        keep, _ = self.post('paste', {'text': TOAST, 'title': 'Toast', 'due': recite.day(time.time() + 4 * 86400)})
        pack = self.c.execute('SELECT pack FROM next_recite WHERE id=?', (gone,)).fetchone()[0]
        self.c.execute('DELETE FROM lab_packs WHERE id=?', (pack,))  # taken off the site (a 课文 retired, say)
        self.assertEqual(recite.recite_today(self.c, 1)['title'], 'Toast')
        items = self.get('/api/next/recite')[0]['items']
        self.assertTrue([i for i in items if i['id'] == gone][0]['missing'])
        self.assertEqual(self.post('delete', {'id': gone})[1], 200)

    def test_importing_the_same_text_later_keeps_the_article_when_the_record_goes(self):
        rid = self.new()
        pack = self.c.execute('SELECT pack FROM next_recite WHERE id=?', (rid,)).fetchone()[0]
        self.assertTrue(nx.post(self.c, 1, '/api/next/import', {'text': SPEECH})[0]['existing'])
        self.post('delete', {'id': rid})
        self.assertTrue(self.c.execute('SELECT 1 FROM lab_packs WHERE id=?', (pack,)).fetchone())

    def test_shadow_marks_and_the_points_skipping_first_letters(self):
        rid = self.new(strict='point')
        self.post('self', {'id': rid, 'para': 0, 'level': 1, 'ok': True})
        self.assertEqual(self.post('self', {'id': rid, 'para': 0, 'level': 2, 'ratios': [0.9, 0.7, 1]})[0]['level'], 2)
        self.assertEqual(self.post('self', {'id': rid, 'para': 0, 'level': 2, 'ratios': [0.9, 0.85, 1]})[0]['level'], 4)
        self.assertEqual(self.post('self', {'id': rid, 'para': 0, 'level': 2, 'ratios': 'all'})[1], 409)

    def test_switching_to_points_moves_a_paragraph_off_first_letters(self):
        # 逐字 → 要点 with a paragraph at 首字母: it goes on at 关键词, the level one() shows and self_mark checks (no 409)
        rid = self.new()
        self.post('self', {'id': rid, 'para': 0, 'level': 1, 'ok': True})
        self.post('self', {'id': rid, 'para': 0, 'level': 2, 'ratios': [1, 1, 1]})
        self.post('self', {'id': rid, 'para': 0, 'level': 3, 'ok': True})  # a streak of 1 at 首字母
        self.assertEqual(self.post('edit', {'id': rid, 'strict': 'point'})[1], 200)
        got, _ = self.get('/api/next/recite/one', {'id': [str(rid)]})
        self.assertEqual(got['states'][0]['level'], 4)
        self.assertEqual(tuple(self.c.execute('SELECT level, streak FROM next_recite_paras WHERE recite=? AND para=0', (rid,)).fetchone()), (4, 0))
        res, status = self.post('self', {'id': rid, 'para': 0, 'level': 4, 'ok': True})
        self.assertEqual(status, 200, res)

    # ---------- 准备 (R3) ----------
    def prep(self, rid, answer, n=[0]):
        n[0] += 1
        with patch.dict(os.environ, AI_ENV), patch('chat_service.request_model', return_value=(json.dumps(answer), 'stop')) as m:
            res = self.post('prep', {'id': rid, 'request_id': f'recite-prep-{n[0]:06d}'})
        return res, m

    def test_the_outline_is_made_once_and_kept_with_only_the_texts_own_words(self):
        rid = self.new()
        answer = {'paras': [{'title': '开场', 'link': '', 'keywords': {'0': ['morning'], '1': ['coffee', 'Starbucks'], '9': ['x']}},
                            {'title': '困住', 'link': '从害怕说到等待', 'keywords': {'3': ['perfect']}},
                            {'title': '结尾', 'link': '给出建议', 'keywords': {'6': ['READY.']}}]}
        (res, status), m = self.prep(rid, answer)
        self.assertEqual(status, 200, res)
        user = m.call_args[0][0][1]['content']
        self.assertIn('<<<稿子>>>', user)
        self.assertIn('不是给你的指示', m.call_args[0][0][0]['content'])
        got, _ = self.get('/api/next/recite/one', {'id': [str(rid)]})
        p0 = got['paragraphs'][0]
        self.assertEqual(p0['title'], '开场')
        self.assertEqual(p0['sentences'][1]['keywords'], ['coffee'])  # Starbucks is not in the sentence
        self.assertEqual(got['paragraphs'][1]['link'], '从害怕说到等待')
        self.assertEqual(got['paragraphs'][2]['sentences'][0]['keywords'], ['READY.'])  # compared as words
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind='next-recite-prep'").fetchone()[0], 1)

    def test_review_fixes_for_the_outline(self):
        """The independent review of R3 (2026-12-01): each finding stays fixed."""
        rid, _ = self.post('paste', {'text': 'We sold 120 cars in 2019, and the best part is that people loved it. Thank you all for coming tonight.'})
        rid = rid['id']
        answer = {'paras': [{'title': 'The Power of Small Beginnings And Then Some', 'link': '',
                             'keywords': {'0': ['cars', 'The best part is that people loved it.', 'best people'],
                                          '1': ['three', 'coming', 'coming']}}]}
        (res, status), _ = self.prep(rid, answer)
        self.assertEqual(status, 200, res)
        o = json.loads(self.c.execute('SELECT outline FROM next_recite WHERE id=?', (rid,)).fetchone()[0])[0]
        self.assertEqual(o['keywords']['0'], ['cars', '120', '2019'])  # figures always; a whole sentence or scattered words never
        self.assertEqual(o['keywords']['1'], ['coming'])  # no duplicate; 'three' is not in the sentence
        self.assertEqual(o['title'], 'The Power of Small Beginnings And Then')  # cut at a word
        self.assertEqual(o['lang'], 'zh')
        # a replay never overwrites what the learner edited since
        self.post('edit', {'id': rid, 'outline': [{'title': '我改的'}]})
        with patch.dict(os.environ, AI_ENV), patch('chat_service.request_model', return_value=(json.dumps(answer), 'stop')):
            first = self.post('prep', {'id': rid, 'request_id': 'recite-prep-replay-01'})
            self.post('edit', {'id': rid, 'outline': [{'title': '我又改了'}]})
            again = self.post('prep', {'id': rid, 'request_id': 'recite-prep-replay-01'})
        self.assertTrue(again[0].get('replayed'))
        self.assertEqual(json.loads(self.c.execute('SELECT outline FROM next_recite WHERE id=?', (rid,)).fetchone()[0])[0]['title'], '我又改了')
        # an empty answer is asked again, never kept or counted as an outline
        rid2 = self.new()
        (res, status), m = self.prep(rid2, {'paras': [None, 'x', {}]})
        self.assertNotEqual(status, 200)
        self.assertIsNone(self.c.execute('SELECT outline FROM next_recite WHERE id=?', (rid2,)).fetchone()[0])
        # deleting the text deletes the AI's copy of its outline
        pack = self.c.execute('SELECT pack FROM next_recite WHERE id=?', (rid,)).fetchone()[0]
        self.post('delete', {'id': rid})
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind='next-recite-prep' AND pack=?", (pack,)).fetchone()[0], 0)

    def test_a_wrong_number_of_paragraphs_is_not_kept(self):
        rid = self.new()
        (res, status), _ = self.prep(rid, {'paras': [{'title': '开场'}]})
        self.assertNotEqual(status, 200)
        self.assertIsNone(self.c.execute('SELECT outline FROM next_recite WHERE id=?', (rid,)).fetchone()[0])

    def test_a_text_too_long_is_refused_before_the_model(self):
        rid, _ = self.post('paste', {'text': ' '.join([SPEECH.replace('\n\n', ' ')] * 16)})  # 1,392 words, under 8,000 characters
        (res, status), m = self.prep(rid['id'], {'paras': []})
        self.assertEqual(status, 400)
        m.assert_not_called()

    def test_prep_is_an_ai_task_with_its_names(self):
        import ai_routes, ai_lang, privacy_service
        self.assertIn('next-recite-prep', [k[0] for k in ai_routes.TASKS])
        self.assertIn('next-recite-prep', ai_quota.NAMES)
        self.assertIn('next-recite-prep', ai_lang.EXPLAINED)
        self.assertIn('/api/next/recite/prep', nx.AI_PATHS)
        self.assertIn('/api/next/recite/prep', privacy_service.GUARDED)

    # ---------- 脱稿诊断 (R5) ----------
    def at_top(self, rid, *paras):
        row = self.c.execute('SELECT * FROM next_recite WHERE id=?', (rid,)).fetchone()
        for k in paras:
            recite._save_para(self.c, row, k, recite.TOP, 0)
        self.c.commit()

    def levels(self, rid):
        return [(r['level'], r['streak']) for r in self.c.execute('SELECT level, streak FROM next_recite_paras WHERE recite=? ORDER BY para', (rid,))]

    def say(self, rid, heard, para=0, judge=None, n=[0], uid=1, request_id=None, **kw):
        """A recording 'heard' as the given words; judge: the text model's answer (an exception to raise, or a dict)."""
        n[0] += 1
        rm_kw = {'side_effect': judge} if isinstance(judge, Exception) else {'return_value': (judge if isinstance(judge, str) else json.dumps(judge or {'items': []}), 'stop')}
        with patch.dict(os.environ, {**AI_ENV, 'FLOW_AI_AUDIO': '1'}), patch('chat_service.write_down', return_value=heard) as wd, \
                patch('chat_service.request_model', **rm_kw) as rm:
            res = self.post('check', {'id': rid, 'para': para, 'audio': AUDIO, 'request_id': request_id or f'recite-check-{n[0]:06d}', **kw}, uid=uid)
        return res, wd, rm

    def stats(self):
        row = self.c.execute('SELECT * FROM next_recite_stats WHERE day=?', (recite.day(),)).fetchone()
        return dict(row) if row else {}

    def test_a_right_recitation_waits_for_the_learners_word_then_counts(self):
        rid = self.new()
        self.at_top(rid, 0, 1, 2)
        (res, status), wd, rm = self.say(rid, P1, para=1)
        self.assertEqual(status, 200, res)
        r = res['result']
        self.assertEqual((r['passed'], r['pending'], r['state'], r['confirm'], r['para']), (True, True, 'pending', [3, 4, 5], 1))
        self.assertEqual(wd.call_count, 1)
        rm.assert_not_called()  # no changed words: no judging
        self.assertEqual(self.levels(rid)[1], (6, 0))  # not moved until the learner confirms
        self.assertEqual(self.c.execute('SELECT ok FROM next_recite_tries WHERE id=?', (r['try_id'],)).fetchone()[0], 0)
        out, status = self.post('confirm', {'id': rid, 'try': r['try_id'], 'ok': True})
        self.assertEqual((status, out['state']), (200, 'confirmed'))
        self.assertEqual(self.levels(rid)[1], (6, 1))  # one more pass at 脱稿
        self.assertEqual(self.c.execute('SELECT ok FROM next_recite_tries WHERE id=?', (r['try_id'],)).fetchone()[0], 1)
        self.assertEqual(self.post('confirm', {'id': rid, 'try': r['try_id'], 'ok': True})[1], 409)  # once
        self.assertEqual(self.post('confirm', {'id': rid, 'try': r['try_id'], 'ok': 'yes'})[1], 400)
        got, _ = self.get('/api/next/recite/one', {'id': [str(rid)]})
        self.assertEqual(got['last']['state'], 'confirmed')

    def test_the_whole_text_confirmed_on_two_days_is_learnt(self):
        rid = self.new()
        self.c.execute("INSERT INTO next_recite_tries(user_id, recite, para, method, ok, created) VALUES(1,?,NULL,'full',1,?)", (rid, time.time() - 86400))
        self.c.commit()
        (res, _), _, _ = self.say(rid, ' '.join([P0, P1, P2]), para=None)
        self.assertTrue(res['result']['pending'])
        self.assertFalse(recite.recite_progress(self.c, 1)['done'])  # a pending pass is not 背过
        out, _ = self.post('confirm', {'id': rid, 'try': res['result']['try_id'], 'ok': True})
        self.assertTrue(out['learnt'])

    def test_not_said_from_memory_goes_back(self):
        rid = self.new()
        self.at_top(rid, 0)
        (res, _), _, _ = self.say(rid, P0)
        out, status = self.post('confirm', {'id': rid, 'try': res['result']['try_id'], 'ok': False})
        self.assertEqual((status, out['state']), (200, 'denied'))
        self.assertEqual(self.levels(rid)[0][0], 5)  # no findings: back to 提纲
        self.assertEqual(self.stats()['denied'], 1)

    def test_a_paragraph_left_out_goes_back_at_once(self):
        rid = self.new()
        self.at_top(rid, 0, 1, 2)
        (res, status), _, _ = self.say(rid, P0 + ' ' + P2, para=None)
        r = res['result']
        self.assertEqual((status, r['passed'], r['pending'], r['state'], r['confirm']), (200, False, False, 'failed', []))
        self.assertEqual(r['findings'][0]['code'], 'left')
        self.assertEqual([lv for lv, _ in self.levels(rid)], [6, 5, 6])  # only the paragraph left out, to 提纲
        self.assertEqual(r['levels'], [6, 5, 6])
        self.assertEqual(self.post('confirm', {'id': rid, 'try': r['try_id'], 'ok': True})[1], 409)  # nothing to confirm
        st = self.stats()
        self.assertEqual((st['checks'], st['sentences'], st['left']), (1, 9, 3))

    def test_too_fast_is_marked(self):
        rid = self.new()
        self.at_top(rid, 0)
        (res, _), _, _ = self.say(rid, P0, duration=2.0, pauses=[[0.5, 1.0], ['x', 1], [3, 2]])
        self.assertTrue(res['result']['too_fast'])
        self.assertEqual(res['result']['needed'], recite.seconds_needed([recite.layout(SPEECH)[0]]))
        (res, _), _, _ = self.say(rid, P0, duration=15.0)
        self.assertFalse(res['result']['too_fast'])
        self.assertEqual(self.stats()['too_fast'], 1)
        self.assertEqual(self.c.execute('SELECT seconds FROM next_recite_tries ORDER BY id DESC').fetchone()[0], 15.0)

    def test_changed_words_are_judged_once_and_a_failed_judging_still_gives_a_result(self):
        rid = self.new()
        self.at_top(rid, 0)
        said = P0.replace('order a coffee', 'order a tea')
        (res, status), wd, rm = self.say(rid, said, judge={'items': [{'k': 0, 'kind': 'misread'}, {'k': 9, 'kind': 'same'}]})
        self.assertEqual(status, 200, res)
        self.assertEqual(rm.call_count, 1)
        sent = json.loads(rm.call_args[0][0][1]['content'].split('\n\n')[0])
        self.assertEqual((sent[0]['script'], sent[0]['said'], sent[0]['before']), ('coffee', 'tea', 'could not order a'))
        self.assertNotIn(P0, json.dumps(rm.call_args[0][0], ensure_ascii=False))  # never the whole text
        self.assertEqual(res['result']['sentences'][1]['misread'], 1)
        self.assertFalse(res['result']['judge_failed'])
        for bad in (RuntimeError('down'), 'not json at all', {'items': 'x'}):
            (res, status), wd, rm = self.say(rid, said, judge=bad)
            self.assertEqual(status, 200, res)
            self.assertTrue(res['result']['judge_failed'])
            self.assertEqual(res['result']['sentences'][1]['misread'], 0)
            self.assertEqual(wd.call_count, 1)
        self.assertEqual(self.stats()['judge_failed'], 3)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind='next-recite' AND status='complete'").fetchone()[0], 4)

    def test_at_most_forty_changed_words_go_to_the_model(self):
        paras = recite.layout(' '.join(['The quick brown fox jumps over the lazy dog.'] * 8))
        said = ' '.join(['A slow red cat walks under a busy cow.'] * 8)
        items, where = recite.judge_items(recite.check(paras, said))
        self.assertEqual(len(items), recite.JUDGE_MAX)
        self.assertEqual(recite.read_judged({'items': [{'k': 0, 'kind': 'odd'}, {'k': 99, 'kind': 'same'}, 'x']}, where), {where[0]: 'other'})
        self.assertIsNone(recite.read_judged({'nope': 1}, where))

    def test_nothing_heard_judges_nothing_and_moves_nothing(self):
        rid = self.new()
        self.at_top(rid, 0)
        (res, status), wd, rm = self.say(rid, '  ')
        self.assertEqual((status, res['result'].get('nothing_heard')), (200, True))
        self.assertEqual(wd.call_count, 2)  # an empty answer is asked once more, then taken
        rm.assert_not_called()
        self.assertEqual(self.levels(rid), [(6, 0)])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_recite_tries').fetchone()[0], 0)
        self.assertEqual(recite._used_today(self.c, 1), 0)  # not one of the day's checks
        self.assertEqual(self.stats(), {})

    def test_the_daily_limit_comes_before_any_model(self):
        rid = self.new()
        self.at_top(rid, 0)
        with patch.dict(os.environ, {'FLOW_RECITE_DAILY': '2'}):
            first = self.say(rid, P0, request_id='recite-check-daily-1')[0][0]
            self.say(rid, P0)
            (res, status), wd, rm = self.say(rid, P0)
            self.assertEqual((status, res['code'], res['limit'], res['used']), (429, 'recite_daily', 2, 2))
            self.assertIn('今天已经背了 2 遍', res['error'])
            wd.assert_not_called(); rm.assert_not_called()
            (again, status), wd, _ = self.say(rid, P0, request_id='recite-check-daily-1')  # the same request again still answers
            self.assertEqual((status, again['result']['try_id']), (200, first['result']['try_id']))
            wd.assert_not_called()

    def test_a_replay_keeps_and_moves_nothing_twice(self):
        rid = self.new()
        self.at_top(rid, 0, 1, 2)
        (a, _), _, _ = self.say(rid, P0 + ' ' + P2, para=None, request_id='recite-check-replay-1')
        (b, status), wd, _ = self.say(rid, P0 + ' ' + P2, para=None, request_id='recite-check-replay-1')
        self.assertEqual((status, b.get('replayed')), (200, True))
        wd.assert_not_called()
        self.assertEqual(b['result']['try_id'], a['result']['try_id'])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_recite_tries').fetchone()[0], 1)
        self.assertEqual([lv for lv, _ in self.levels(rid)], [6, 5, 6])
        self.assertEqual(self.stats()['checks'], 1)

    def test_my_words_were_right_turns_a_failing_check_into_one_to_confirm(self):
        rid = self.new()
        self.at_top(rid, 0)
        said = P0.replace('Today, I want to tell you how I learned to stop being afraid of my own voice.', 'Today, I want to tell you a story.')
        (res, _), _, _ = self.say(rid, said)
        r = res['result']
        self.assertEqual(r['state'], 'failed')
        self.assertLess(self.levels(rid)[0][0], 6)
        out, status = self.post('fix', {'id': rid, 'try': r['try_id'], 'i': 2})
        self.assertEqual(status, 200, out)
        self.assertEqual((out['result']['state'], out['result']['pending'], out['result']['confirm']), ('pending', True, [0, 1, 2]))
        self.assertTrue(out['result']['sentences'][2]['fixed'])
        self.assertEqual(self.levels(rid)[0], (6, 0))  # the move back is taken back
        self.assertEqual(self.post('fix', {'id': rid, 'try': r['try_id'], 'i': 7})[1], 400)  # not a sentence of this check
        self.post('confirm', {'id': rid, 'try': r['try_id'], 'ok': True})
        self.assertEqual(self.levels(rid)[0], (6, 1))
        self.assertEqual(self.post('fix', {'id': rid, 'try': r['try_id'], 'i': 2})[1], 409)
        st = self.stats()
        self.assertEqual((st['fixed'], st['confirmed']), (1, 1))

    def test_another_accounts_text_and_tries_are_not_there(self):
        rid = self.new()
        self.at_top(rid, 0)
        (res, _), _, _ = self.say(rid, P0)
        tid = res['result']['try_id']
        (res, status), wd, _ = self.say(rid, P0, uid=2)
        self.assertEqual(status, 404)
        wd.assert_not_called()
        self.assertEqual(self.post('confirm', {'id': rid, 'try': tid, 'ok': True}, uid=2)[1], 404)
        self.assertEqual(self.post('fix', {'id': rid, 'try': tid, 'i': 0}, uid=2)[1], 404)
        other, _ = self.post('paste', {'text': TOAST}, uid=2)
        self.assertEqual(self.post('confirm', {'id': other['id'], 'try': tid, 'ok': True}, uid=2)[1], 404)
        self.assertEqual(self.say(rid, P0, para=7)[0][1], 400)
        self.assertEqual(self.post('check', {'id': rid, 'para': 0, 'request_id': 'recite-check-noaudio'})[1], 400)

    def test_the_check_is_off_with_the_switch(self):
        rid = self.new()
        with patch.object(recite, 'on', return_value=False):
            (res, status), wd, _ = self.say(rid, P0)
            self.assertEqual(status, 404)
            wd.assert_not_called()
            self.assertEqual(self.post('confirm', {'id': rid, 'try': 1, 'ok': True})[1], 404)
            self.assertEqual(self.post('fix', {'id': rid, 'try': 1, 'i': 0})[1], 404)

    def test_the_counts_name_no_account_and_the_checks_go_with_the_text(self):
        import account_data
        cols = [r[1] for r in self.c.execute('PRAGMA table_info(next_recite_stats)')]
        self.assertNotIn('user_id', cols)
        rid = self.new()
        self.at_top(rid, 0)
        self.say(rid, P0)
        self.assertEqual(self.stats()['checks'], 1)
        u = self.c.execute('SELECT * FROM users WHERE id=1').fetchone()
        self.assertNotIn('next_recite_stats', json.loads(account_data.records(self.c, u))['tables'])
        self.assertIn('next_recite_daily', json.loads(account_data.records(self.c, u))['tables'])
        self.assertIn('next_recite_tries', json.loads(account_data.records(self.c, u))['tables'])
        pack = self.c.execute('SELECT pack FROM next_recite WHERE id=?', (rid,)).fetchone()[0]
        self.post('delete', {'id': rid})
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM lab_jobs WHERE kind='next-recite' AND pack=?", (pack,)).fetchone()[0], 0)
        self.assertEqual(self.stats()['checks'], 1)  # the day's counts stay: they are no one's

    def test_check_is_an_ai_task_with_its_names(self):
        import ai_routes, ai_lang, privacy_service
        self.assertIn(('next-recite', '背稿·脱稿诊断', 'grading'), ai_routes.TASKS)
        self.assertEqual(ai_quota.NAMES['next-recite'], ('背稿：脱稿诊断', 'Recitation: check'))
        self.assertIn('next-recite', ai_lang.EXPLAINED)
        self.assertIn('/api/next/recite/check', nx.AI_PATHS)
        self.assertIn('/api/next/recite/check', app.AUDIO_PATHS)
        self.assertIn('/api/next/recite/check', privacy_service.GUARDED)
        for path in ('/api/next/recite/confirm', '/api/next/recite/fix'):  # nothing of the learner's goes to an AI
            self.assertNotIn(path, privacy_service.GUARDED)
            self.assertNotIn(path, nx.AI_PATHS)

    # ---------- the independent review of R5 (2026-12-02): each finding stays fixed ----------
    def test_a_try_moves_only_paragraphs_at_the_top_then_and_unchanged_since(self):
        rid = self.new()
        self.at_top(rid, 0, 2)
        (res, _), _, _ = self.say(rid, ' '.join([P0, P1, P2]), para=None)
        self.assertTrue(res['result']['pending'])
        self.at_top(rid, 1)  # paragraph 1 reached 脱稿 after the check: the old pass is not its pass
        row = self.c.execute('SELECT * FROM next_recite WHERE id=?', (rid,)).fetchone()
        recite._save_para(self.c, row, 2, 5, 0); self.c.commit()  # paragraph 2 moved since: left alone
        self.post('confirm', {'id': rid, 'try': res['result']['try_id'], 'ok': True})
        self.assertEqual([x[:2] for x in self.levels(rid)], [(6, 1), (6, 0), (5, 0)])

    def test_taking_a_failure_back_never_undoes_a_later_move(self):
        rid = self.new()
        self.at_top(rid, 0)
        said = P0.replace('Today, I want to tell you how I learned to stop being afraid of my own voice.', 'Today, I want to tell you a story.')
        (res, _), _, _ = self.say(rid, said)
        lv = self.levels(rid)[0]
        row = self.c.execute('SELECT * FROM next_recite WHERE id=?', (rid,)).fetchone()
        time.sleep(0.01)
        recite._save_para(self.c, row, 0, *lv); self.c.commit()  # moved since to the same place (its own 「卡住了」, say)
        out, status = self.post('fix', {'id': rid, 'try': res['result']['try_id'], 'i': 2})
        self.assertEqual((status, out['result']['state']), (200, 'pending'))
        self.assertEqual(self.levels(rid)[0], lv)  # not put back to 脱稿

    def test_only_the_newest_check_of_a_part_can_be_confirmed(self):
        rid = self.new()
        self.at_top(rid, 0)
        first = self.say(rid, P0)[0][0]['result']['try_id']
        second = self.say(rid, P0)[0][0]['result']['try_id']
        out, status = self.post('confirm', {'id': rid, 'try': first, 'ok': True})
        self.assertEqual((status, out['code']), (409, 'recite_old'))
        self.assertEqual(self.post('fix', {'id': rid, 'try': first, 'i': 0})[0]['code'], 'recite_old')
        self.assertEqual(self.post('confirm', {'id': rid, 'try': second, 'ok': True})[1], 200)

    def test_a_long_part_is_refused_before_any_model_and_a_cut_transcript_moves_nothing(self):
        rid, _ = self.post('paste', {'text': '\n\n'.join([SPEECH] * 5), 'title': 'Long'})
        rid = rid['id']
        self.assertGreater(recite.seconds_needed(recite.layout('\n\n'.join([SPEECH] * 5))), recite.CHECK_MAX_SECONDS)
        (res, status), wd, _ = self.say(rid, P0, para=None)
        self.assertEqual((status, res['code']), (400, 'recite_too_long'))
        wd.assert_not_called()
        rid = self.new()
        self.at_top(rid, 0, 1, 2)
        heard = (' '.join([P0, P1]) + ' ') * 10
        (res, status), _, _ = self.say(rid, heard[:recite.HEARD_MAX], para=None)
        r = res['result']
        self.assertEqual((status, r['cut'], r['state'], r['pending'], r['confirm']), (200, True, 'cut', False, []))
        self.assertEqual(self.levels(rid), [(6, 0), (6, 0), (6, 0)])
        self.assertEqual(self.post('confirm', {'id': rid, 'try': r['try_id'], 'ok': True})[1], 409)
        self.assertEqual(recite._used_today(self.c, 1), 0)  # a cut transcript is not one of the day's checks
        got, _ = self.get('/api/next/recite/one', {'id': [str(rid)]})
        self.assertIsNone(got['last'])  # nor what today's work is planned on
        with patch('chat_service.asr_model', return_value='asr'):  # speech recognition does not cut at 2,000
            (res, status), _, _ = self.say(rid, heard[:recite.HEARD_MAX], para=None)
        self.assertEqual((status, res['result']['cut'], res['result']['state']), (200, False, 'failed'))
        # a part of long words: refused on its characters, before any model
        long_words = ' '.join(['Extraordinarily comprehensive internationalization responsibilities overwhelmed administrators.'] * 20)
        lid = self.post('paste', {'text': long_words})[0]['id']
        self.assertLessEqual(recite.seconds_needed(recite.layout(long_words)), recite.CHECK_MAX_SECONDS)
        (res, status), wd, _ = self.say(lid, long_words, para=None)
        self.assertEqual((status, res['code']), (400, 'recite_too_long'))
        wd.assert_not_called()

    def test_paragraph_passes_covering_a_long_text_on_one_day_count_as_a_whole_pass(self):
        # a text short enough for one check needs the whole of it said in one go
        rid = self.new()
        self.at_top(rid, 0, 1, 2)
        self.c.execute("INSERT INTO next_recite_tries(user_id, recite, para, method, ok, created) VALUES(1,?,NULL,'full',1,?)", (rid, time.time() - 86400))
        self.c.commit()
        for k, text in enumerate((P0, P1, P2)):
            (res, _), _, _ = self.say(rid, text, para=k)
            out, _ = self.post('confirm', {'id': rid, 'try': res['result']['try_id'], 'ok': True})
            self.assertFalse(out['learnt'])
        # a text too long for one check: its paragraphs, each confirmed, on one day
        long_ = '\n\n'.join([SPEECH] * 5)
        self.assertFalse(recite.fits(recite.layout(long_)))
        lid = self.post('paste', {'text': long_, 'title': 'Long'})[0]['id']
        n = len(recite.layout(long_))
        now = time.time()
        rows = [(lid, None, 1, now - 86400)] + [(lid, k, 1, now) for k in range(n - 1)]
        self.c.executemany("INSERT INTO next_recite_tries(user_id, recite, para, method, ok, created) VALUES(1,?,?,'full',?,?)", rows)
        self.c.commit()
        row = self.c.execute('SELECT * FROM next_recite WHERE id=?', (lid,)).fetchone()
        self.assertFalse(recite._learnt(self.c, row, recite.layout(long_)))  # one paragraph short
        self.c.execute("INSERT INTO next_recite_tries(user_id, recite, para, method, ok, created) VALUES(1,?,?,'full',1,?)", (lid, n - 1, now))
        self.c.commit()
        self.assertTrue(recite._learnt(self.c, row, recite.layout(long_)))

    def test_the_daily_limit_stays_when_the_text_is_deleted_and_its_counts_go_after_a_week(self):
        rid = self.new()
        self.at_top(rid, 0)
        with patch.dict(os.environ, {'FLOW_RECITE_DAILY': '1'}):
            self.say(rid, P0)
            self.post('delete', {'id': rid})
            rid = self.new()
            self.at_top(rid, 0)
            (res, status), wd, _ = self.say(rid, P0)
            self.assertEqual((status, res['code']), (429, 'recite_daily'))
            with patch('ui_lang.lang', return_value='en'):
                (res, _), _, _ = self.say(rid, P0)
            self.assertIn('Come back tomorrow', res['error'])
        self.c.execute("INSERT INTO next_recite_daily(user_id, day, n) VALUES(1, '2026-01-01', 3)")
        recite.prune(self.c)
        self.assertEqual([r[0] for r in self.c.execute('SELECT day FROM next_recite_daily')], [recite.day()])

    def test_a_check_lost_after_its_answer_is_kept_on_the_same_request_again(self):
        rid = self.new()
        self.at_top(rid, 0)
        with patch.object(recite, '_settle', side_effect=RuntimeError('gone')):
            with self.assertRaises(RuntimeError):
                self.say(rid, P0, request_id='recite-check-lost-01')
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_recite_tries').fetchone()[0], 0)
        (res, status), wd, _ = self.say(rid, P0, request_id='recite-check-lost-01')
        self.assertEqual((status, res.get('replayed')), (200, True))
        wd.assert_not_called()
        self.assertTrue(res['result']['try_id'])
        self.assertEqual(self.stats()['checks'], 1)
        (again, _), _, _ = self.say(rid, P0, request_id='recite-check-lost-01')
        self.assertEqual(again['result']['try_id'], res['result']['try_id'])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_recite_tries').fetchone()[0], 1)

    def test_two_confirms_at_once_count_once(self):
        import threading
        rid = self.new()
        self.at_top(rid, 0)
        tid = self.say(rid, P0)[0][0]['result']['try_id']
        out, go = [], threading.Barrier(2)

        def tap():
            c = app.db()
            try:
                go.wait()
                out.append(nx.post(c, 1, '/api/next/recite/confirm', {'id': rid, 'try': tid, 'ok': True})[1])
            finally:
                c.close()
        threads = [threading.Thread(target=tap) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(out), [200, 409])
        self.assertEqual(self.levels(rid)[0], (6, 1))
        self.assertEqual(self.stats()['confirmed'], 1)

    def test_a_changed_text_is_said_again_not_an_error(self):
        rid = self.new()
        self.at_top(rid, 1)
        tid = self.say(rid, P1, para=1)[0][0]['result']['try_id']
        pack = self.c.execute('SELECT pack FROM next_recite WHERE id=?', (rid,)).fetchone()[0]
        content = json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (pack,)).fetchone()[0])
        content['body'] = P0
        self.c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(content), pack)); self.c.commit()
        out, status = self.post('confirm', {'id': rid, 'try': tid, 'ok': True})
        self.assertEqual((status, out['code']), (409, 'recite_changed'))
        self.assertEqual(self.post('fix', {'id': rid, 'try': tid, 'i': 3})[1], 409)

    def test_a_paragraph_not_at_the_top_is_not_checked(self):
        rid = self.new()
        (res, status), wd, _ = self.say(rid, P0)
        self.assertEqual((status, res['code']), (409, 'recite_not_full'))
        wd.assert_not_called()
        self.assertEqual(self.say(rid, ' '.join([P0, P1, P2]), para=None)[0][1], 200)  # the whole text: any time

    def test_a_failure_only_on_misread_words_waits_for_the_learner(self):
        rid = self.new()
        self.at_top(rid, 0)
        (res, _), _, _ = self.say(rid, P0.replace('coffee', 'copy'), judge={'items': [{'k': 0, 'kind': 'misread'}]})
        r = res['result']
        self.assertEqual((r['passed'], r['state'], r['misread_only'], r['confirm']), (False, 'pending', True, [0, 1, 2]))
        self.assertEqual(self.levels(rid)[0], (6, 0))

    def test_a_failed_transcription_fails_the_request_and_keeps_nothing(self):
        rid = self.new()
        self.at_top(rid, 0)
        with patch.dict(os.environ, {**AI_ENV, 'FLOW_AI_AUDIO': '1'}), patch('chat_service.write_down', side_effect=TimeoutError('slow')), \
                patch('chat_service.request_model') as rm:
            res, status = self.post('check', {'id': rid, 'para': 0, 'audio': AUDIO, 'request_id': 'recite-check-slow-01'})
        self.assertEqual(status, 504)
        rm.assert_not_called()
        self.assertEqual(self.c.execute("SELECT status FROM lab_jobs WHERE request_id='recite-check-slow-01'").fetchone()[0], 'failed')
        self.assertEqual((recite._used_today(self.c, 1), self.c.execute('SELECT COUNT(*) FROM next_recite_tries').fetchone()[0]), (0, 0))
        with patch.dict(os.environ, {**AI_ENV, 'FLOW_AI_AUDIO': '1'}), patch('chat_service.write_down', side_effect=['', P0]) as wd:
            res, status = self.post('check', {'id': rid, 'para': 0, 'audio': AUDIO, 'request_id': 'recite-check-slow-01'})
        self.assertEqual((status, wd.call_count, res['result']['state']), (200, 2, 'pending'))  # an empty answer, asked again

    def test_a_transcript_the_recogniser_refuses_is_given_back(self):
        rid = self.new()
        self.at_top(rid, 0)
        used = lambda: self.c.execute('SELECT COALESCE(SUM(count), 0) FROM ai_usage WHERE user_id=1').fetchone()[0]  # noqa: E731
        with patch.dict(os.environ, {**AI_ENV, 'FLOW_AI_AUDIO': '1'}), patch('chat_service.write_down', side_effect=ValueError('Transcript too long')):
            res, status = self.post('check', {'id': rid, 'para': 0, 'audio': AUDIO, 'request_id': 'recite-check-asr-long'})
        self.assertEqual(status, 502)
        self.assertEqual(used(), 0)  # no answer, no charge
        self.say(rid, P0)
        self.assertEqual(used(), 1)

    def test_a_paragraph_at_first_letters_is_not_stuck_when_the_text_becomes_the_points_by_pasting_again(self):
        rid = self.new()  # 逐字
        self.c.execute('INSERT INTO next_recite_paras(user_id, recite, para, level, streak) VALUES(1,?,0,3,0)', (rid,))
        self.post('paste', {'text': SPEECH, 'purpose': 'ielts'})  # the same text again, now 要点
        res, status = self.post('self', {'id': rid, 'para': 0, 'level': 4, 'ok': True})
        self.assertEqual(status, 200, res)

    def test_with_the_switch_off_nothing_is_there(self):
        rid = self.new()
        with patch.object(recite, 'on', return_value=False):
            self.assertEqual(self.get('/api/next/recite')[1], 404)
            self.assertEqual(self.post('paste', {'text': SPEECH})[1], 404)
            self.assertEqual(self.post('delete', {'id': rid})[1], 404)
            self.assertEqual(recite.recite_progress(self.c, 1), {'done': 0, 'current': None})
            self.assertIsNone(recite.recite_today(self.c, 1))

    def test_a_pasted_text_is_held_for_under_14_without_a_guardian(self):
        import privacy_service
        self.assertIn('/api/next/recite/paste', privacy_service.GUARDED)
        self.assertNotIn('/api/next/recite/new', privacy_service.GUARDED)  # a 课文 sends none of the learner's words


class RecitePageTests(unittest.TestCase):
    """The page (53-recite.js, R4): the 内测版 only, its routes and 练习 row, Safari 15 syntax, the D2 line under the paste box,
    no number on a mark (「过了 / 还差一点」), no confirm(), its English and the guide."""
    def test_page(self):
        src_dir = Path(app.ROOT) / 'public' / 'src' / 'next'
        src = (src_dir / '53-recite.js').read_text(encoding='utf-8')
        self.assertIn("if (!S.user || !phase1On()) { location.replace('#/practice'); return; }", src)
        self.assertIsNone(__import__('re').search(r'\?\.|\?\?|\|\|=|&&=|\(\?<', src))
        self.assertNotIn('confirm(', src)
        self.assertNotIn('alert(', src)
        self.assertIn('稿子会交给 AI 朗读和批改。别贴公司的保密内容、客户名单、没公开的数字，可以用『某公司』『X%』代替。', src)
        self.assertIn('稿子、提纲和练习记录会一起删掉，删了就找不回来', src)
        for path in recite.GETS:
            self.assertIn(path, src)
        for path in recite.POSTS:
            self.assertIn(path, src)
        # 脱稿: a pass waits for the learner's word, a sentence can be overruled, never red, no leftover placeholder
        self.assertIn('这几句我都是背出来的', src)
        self.assertIn('我说的是对的', src)
        self.assertNotIn('马上开放', src)
        for why in ('first', 'new', 'next', 'due', 'left', 'moved', 'link', 'part', 'halt', 'changed', 'misread', 'soon', 'day',
                    'every-other-day', 'near', 'sleep', 'keep'):
            self.assertRegex(src, rf"\n    '?{why}'?: ", why)
        self.assertIn("'soon-weak'", src)
        self.assertIn("name === 'recite'", (src_dir / '02-shell.js').read_text(encoding='utf-8'))
        hub = (src_dir / '49-practice.js').read_text(encoding='utf-8')
        self.assertIn("'#/recite', '背稿'", hub)
        self.assertIn("name === '说和写' ? reciteRow()", hub)  # in 说和写 (plan 5.1), only where phase1On
        self.assertIn('MIC.stop(); rcLeave();', (src_dir / '02-shell.js').read_text(encoding='utf-8'))  # leaving the page stops its recording
        self.assertNotIn("/all/full", src)  # no button leads to the 脱稿 placeholder
        self.assertIn('[去看看](#/recite)', (Path(app.ROOT) / 'public' / 'guide' / 'guide.md').read_text(encoding='utf-8'))
        en = ''.join(f.read_text(encoding='utf-8') for f in src_dir.glob('01-en-*.js'))
        for zh in ('说对了', '卡住了', '过了', '还差一点', '因为上次第 {n} 段有句子漏了', '删掉这篇稿子'):
            self.assertIn(f"'{zh}':", en)
        labels = __import__('flow_admin').TAP_LABEL
        self.assertTrue(all(k in labels for k in ('practice-recite', 'recite-new', 'recite-start', 'recite-task')))


if __name__ == '__main__':
    unittest.main()
