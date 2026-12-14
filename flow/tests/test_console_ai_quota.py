"""AI 额度 in the consoles (2026-11-26, the owner in A0: both consoles change an account's quota and see each person's
use; read-only accounts see the totals only): a 管理员 sets an account's calls a day, a factor or a pause, for a time or
until changed, always with a reason, and puts it back; each change is in the operator log and in the learner drawer;
「AI 额度」 lists one row a person; 只看数据 sees none of it. No AI is called."""
import json, os, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, ai_quota as q, ai_routes, chat_service as cs, flow_admin  # noqa: E402

BOSS, PEEK = 'boss@example.com', 'peek@example.com'


class ConsoleAiQuota(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                  patch.dict(os.environ, {'FLOW_ADMIN_EMAILS': BOSS, 'FLOW_DATA_DIR': self.tmp.name, 'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '10'}),
                  patch('console_ops.limit_override', lambda name: None), patch.object(ai_routes, 'day_full', lambda c=None, now=None: False)):
            p.start(); self.addCleanup(p.stop)
        app.init()
        with app.db() as c:
            self.lin = c.execute("INSERT INTO users(username,password) VALUES('lin','x')").lastrowid
            self.ma = c.execute("INSERT INTO users(username,password) VALUES('ma','x')").lastrowid
            for _ in range(8):
                cs.reserve(c, self.lin, 'next-essay')
            cs.reserve(c, self.ma, 'chat')
            c.commit()
        self.admin = ThreadingHTTPServer(('127.0.0.1', 0), flow_admin.AdminHandler)
        threading.Thread(target=self.admin.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.admin.shutdown(), self.admin.server_close()))

    def call(self, path, data=None, who=BOSS):
        h = {'Content-Type': 'application/json', 'Cf-Access-Authenticated-User-Email': who}
        if data is not None:
            h['X-Requested-With'] = 'xmc'
        req = urllib.request.Request(f'http://127.0.0.1:{self.admin.server_address[1]}/flow/api{path}',
                                     data=json.dumps(data).encode() if data is not None else None, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b'{}')

    def test_quota_readback_failure_rolls_back_change_and_logs(self):
        import console_data
        voice = '/learner/tts-quota'
        ai = '/learner/ai-quota'
        v = dict(id=self.lin, daily=55, imports=22, reason='调整')
        a = dict(id=self.lin, mode='daily', value=24, reason='调整')
        for path, data in [(voice, v), (ai, a)]:
            self.assertEqual(self.call(path, data)[0], 200)

        def snapshot():
            with app.db() as c:
                return [list(map(tuple, c.execute('SELECT * FROM ' + table)))
                        for table in ('tts_quota', 'ai_quota_log', 'flow_admin_log')]

        before = snapshot()
        with patch.object(console_data, 'ai_quota_view', side_effect=RuntimeError('readback')):
            for path, data in [(voice, dict(v, daily=88)), (voice, dict(v, daily=None, imports=None)),
                               (ai, dict(a, value=55)), (ai + '/clear', dict(id=self.lin))]:
                self.assertEqual(self.call(path, data)[0], 500)
                self.assertEqual(snapshot(), before)
        with patch.object(console_data, 'ai_quota_view', return_value={'invalid': object()}):
            self.assertEqual(self.call(voice, dict(v, daily=88))[0], 400)
            self.assertEqual(snapshot(), before)
        result = self.call(f'/learner?id={self.lin}')[1]['ai']['quota']
        self.assertEqual((result['limit'], result['voice']['limit']), (24, 55))

    def test_quota_does_not_truncate_values_or_turn_invalid_days_into_permanent_limits(self):
        path = '/learner/ai-quota'
        change = dict(id=self.lin, mode='daily', value='25', days='7', reason='调整')
        for bad in ({'value': True}, {'value': 1.9}, {'mode': 'factor', 'value': True},
                    {'days': 1.9}, {'days': -0.1}, {'days': False}, {'days': []}, {'days': None}):
            self.assertEqual(self.call(path, dict(change, **bad))[0], 400)
        self.assertEqual(self.call(path, change)[1]['quota']['limit'], 25)

    def test_quota_rejects_invalid_account_before_lookup(self):
        for uid in (True, 1.5, 0, -1, 2**63):
            for path in ('/learner/tts-quota', '/learner/ai-quota', '/learner/ai-quota/clear'):
                self.assertEqual(self.call(path, dict(id=uid, mode='pause', reason='调整', daily=1, imports=1))[0], 400)

    def test_voice_only_accounts_appear_once_and_match_the_drawer(self):
        import tts_service as voice
        with app.db() as c:
            reader = c.execute("INSERT INTO users(username,password) VALUES('reader','x')").lastrowid
            other = c.execute("INSERT INTO users(username,password) VALUES('other','x')").lastrowid
            voice._count(c, reader, 30, 1, True)
            voice._count(c, self.lin, 12, 1, False)
            voice._count(c, -1, 200, 1, False)
            c.commit()
        for uid, daily in [(self.lin, 20), (other, 0)]:
            self.assertEqual(self.call('/learner/tts-quota', {'id': uid, 'daily': daily, 'imports': 60, 'reason': '调整'})[0], 200)
        items = self.call('/ai-people')[1]['items']
        self.assertCountEqual([r['user_id'] for r in items], [self.lin, self.ma, reader, other])
        rows = {r['user_id']: r['voice'] for r in items}
        self.assertEqual((rows[reader]['used'], rows[reader]['import_used'], rows[reader]['adjusted']), (30, 30, False))
        self.assertEqual((rows[other]['limit'], rows[other]['import_remaining'], rows[other]['adjusted']), (0, 0, True))
        self.assertEqual(rows[self.lin]['import_remaining'], 8)
        self.assertNotIn('reason', rows[self.lin])
        drawer = self.call(f'/learner?id={self.lin}')[1]['ai']['quota']['voice']
        for key in ('used', 'remaining', 'limit', 'import_used', 'import_limit', 'import_remaining'):
            self.assertEqual(rows[self.lin][key], drawer[key])

    def test_site_import_stop_does_not_zero_personal_balances(self):
        import tts_service as voice
        with patch.dict(os.environ, {'FLOW_TTS_DAILY_CHARS': '200', 'FLOW_TTS_IMPORT_PERCENT': '50'}):
            with app.db() as c:
                voice._count(c, self.lin, 20, 1, True)
                voice._count(c, self.ma, 80, 1, False)
                c.commit()
                self.assertEqual(voice._over(c, self.lin, 1, True, None, voice._caps()), 'busy')
            data = self.call('/ai-people')[1]
            self.assertTrue(data['voice_status']['imports_busy'])
            self.assertFalse(data['voice_status']['site_full'])
            self.assertGreater(data['items'][0]['voice']['import_remaining'], 0)

    def test_effective_limits_in_both_admin_summaries(self):
        with app.db() as c:
            c.execute('UPDATE users SET admin=NULL WHERE id=?', (self.lin,))
            c.commit()
        self.call('/learner/ai-quota', {'id': self.lin, 'mode': 'factor', 'value': 0.8, 'reason': '测试'})
        self.call('/learner/ai-quota', {'id': self.ma, 'mode': 'daily', 'value': 1, 'reason': '测试'})
        self.assertEqual(self.call('/overview')[1]['ai']['users_at_limit'], 2)
        self.assertEqual(self.call('/ai')[1]['users_at_limit'], 2)
        with app.db() as c:
            c.execute('UPDATE users SET admin=1 WHERE id=?', (self.ma,))
            c.execute('UPDATE ai_quota SET until=1 WHERE user_id=?', (self.lin,))
            c.commit()
        self.assertEqual(self.call('/ai')[1]['users_at_limit'], 0)

    def test_voice_override_is_independent_and_cannot_bypass_site_or_erase_usage(self):
        import tts_service as voice
        path = '/learner/tts-quota'
        change = {'id': self.lin, 'daily': 100, 'imports': 40, 'reason': '测试朗读'}
        self.assertEqual(self.call(path, change, who=PEEK)[0], 403)
        for bad in ({'imports': True}, {'daily': -1}, {'daily': 0.5}, {'reason': '  '}, {'imports': 10000001}):
            self.assertEqual(self.call(path, {**change, **bad})[0], 400)
        self.assertEqual(self.call(path, change)[0], 200)
        self.assertEqual(self.call('/log')[1]['items'][0]['action'], 'tts-quota')
        with app.db() as c:
            caps = voice._caps()
            voice._reserve(c, self.lin, 40, True, None, caps)
            self.assertEqual(voice._over(c, self.lin, 1, True, None, caps), 'import_cap')
            self.assertIsNone(voice._over(c, self.lin, 60, False, None, caps))
            self.assertEqual(voice._over(c, self.lin, 61, False, None, caps), 'cap')
            self.assertEqual(voice._over(c, self.lin, 1, False, None, {**caps, 'FLOW_TTS_DAILY_CHARS': 40}), 'site_cap')
            self.assertEqual(voice.personal_limits(c, self.ma), {})
            self.assertNotIn('override', voice.allowance(c, self.lin, time.time()))
        drawer = self.call(f'/learner?id={self.lin}')[1]['ai']['quota']
        self.assertEqual((drawer['limit'], drawer['voice']['remaining'], drawer['voice']['import_remaining']), (10, 60, 0))
        self.assertEqual(self.call(path, {**change, 'daily': 0, 'imports': None})[1]['quota']['voice']['remaining'], 0)
        reset = self.call(path, {**change, 'daily': None, 'imports': None})[1]['quota']['voice']
        self.assertEqual((reset['used'], reset['limit'], reset['override']), (40, caps['FLOW_TTS_USER_CHARS'], {}))

    def test_site_limit_also_applies_to_daily_generation(self):
        import daily_service
        with app.db() as c, patch.object(cs, 'site_limit', return_value=9):
            with self.assertRaisesRegex(ValueError, 'quota exhausted'):
                daily_service.reserve_call(c)
            self.assertFalse(c.in_transaction)

    def test_an_account_gets_its_own_calls_a_day_then_the_usual_again(self):
        st, body = self.call('/learner/ai-quota', {'id': self.lin, 'mode': 'daily', 'value': 30, 'days': 7, 'reason': '期末前多练'})
        self.assertEqual(st, 200, body)
        self.assertEqual((body['quota']['limit'], body['quota']['source'], body['quota']['today']), (30, 'override', 8))
        with app.db() as c:
            o = q.get(c, self.lin)
            self.assertEqual((o['daily'], o['reason'], o['by']), (30, '期末前多练', BOSS))
            self.assertAlmostEqual(o['until'], time.time() + 7 * 86400, delta=60)
        drawer = self.call(f'/learner?id={self.lin}')[1]['ai']['quota']
        self.assertEqual((drawer['override']['daily'], drawer['history'][0]['change']['reason'], drawer['usual']), (30, '期末前多练', 10))
        self.assertEqual([k['label'] for k in drawer['by_kind']['d30']], ['作文批改'])
        log = self.call('/log')[1]['items'][0]
        self.assertEqual((log['action'], log['target']), ('ai-quota', f'lin #{self.lin}'))
        self.assertIn('每天 30 次', log['detail']); self.assertIn('期末前多练', log['detail'])
        st, body = self.call('/learner/ai-quota/clear', {'id': self.lin})
        self.assertEqual((st, body['quota']['source'], body['quota']['override']), (200, 'usual', None))
        self.assertEqual(self.call('/log')[1]['items'][0]['action'], 'ai-quota-clear')
        self.assertIn('调整 AI 额度', [r['action_label'] for r in self.call(f'/learner?id={self.lin}')[1]['log']])

    def test_a_pause_and_a_factor_and_what_is_refused(self):
        self.assertEqual(self.call('/learner/ai-quota', {'id': self.ma, 'mode': 'pause', 'days': 0, 'reason': '一天内调用 300 次，疑似脚本'})[0], 200)
        with app.db() as c:
            self.assertTrue(q.paused(c, self.ma)); self.assertIsNone(q.get(c, self.ma)['until'])
        self.assertEqual(self.call('/learner/ai-quota', {'id': self.ma, 'mode': 'factor', 'value': 0.5, 'days': 30, 'reason': '用得太多'})[1]['quota']['limit'], 5)
        bad = [({'mode': 'daily', 'value': 30, 'days': 7, 'reason': ''}, 'reason'),
               ({'mode': 'daily', 'value': 'abc', 'days': 7, 'reason': 'x'}, 'value'),
               ({'mode': 'daily', 'value': 5000, 'days': 7, 'reason': 'x'}, 'value'),
               ({'mode': 'daily', 'value': 30, 'days': 5, 'reason': 'x'}, 'days'),
               ({'mode': 'other', 'value': 30, 'days': 7, 'reason': 'x'}, 'mode')]
        for data, field in bad:
            st, body = self.call('/learner/ai-quota', {'id': self.ma, **data})
            self.assertEqual((st, body.get('field')), (400, field), data)
        self.assertEqual(self.call('/learner/ai-quota', {'id': 99999, 'mode': 'pause', 'reason': 'x'})[0], 404)

    def test_one_row_a_person_for_administrators_only(self):
        self.call('/learner/ai-quota', {'id': self.ma, 'mode': 'pause', 'days': 7, 'reason': '测试'})
        d = self.call('/ai-people')[1]
        rows = {r['username']: r for r in d['items']}
        self.assertEqual([r['username'] for r in d['items']][:2], ['lin', 'ma'])  # most used first
        self.assertEqual((rows['lin']['d30'], rows['lin']['limit'], rows['ma']['paused']), (8, 10, True))
        self.assertEqual(d['usual'], 10)
        self.assertEqual(self.call('/ai-people', who=PEEK)[0], 403)  # 只看数据: the totals on the AI page only
        self.assertEqual(self.call(f'/learner?id={self.lin}', who=PEEK)[0], 403)
        self.assertEqual(self.call('/learner/ai-quota', {'id': self.lin, 'mode': 'pause', 'reason': 'x'}, who=PEEK)[0], 403)
        self.assertNotIn('top', self.call('/ai', who=PEEK)[1])

    def test_the_page_asks_on_the_prod_console_and_says_facts_only(self):
        js = (Path(app.ROOT).parent / 'xmc-admin' / 'admin.js').read_text(encoding='utf-8')
        self.assertIn("'/learner/ai-quota': '改这个学员的 AI 额度'", js)
        self.assertIn("'/learner/ai-quota/clear'", js)
        self.assertIn('只写事实，不写对人的评价', js)
        self.assertIn('href="#aiquota"', (Path(app.ROOT).parent / 'xmc-admin' / 'index.html').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
