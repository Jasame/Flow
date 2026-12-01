"""背稿's records (recite.py, R2; plan in shared notes recite-coach/plan.md 10.1): a pasted text is saved as the learner's
own article (a short toast too), a 课文 is used as it is; each paragraph climbs its own ladder by the learner's marks;
deleting the text takes its places and tries with it (and the pasted article, not a 课文); tries go after 180 days;
another account sees nothing; with the 内测版 switch off every route is 404. The path page (B9) and 今日 (B1) read
recite_progress and recite_today."""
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


if __name__ == '__main__':
    unittest.main()
