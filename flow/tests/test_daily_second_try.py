"""今日一读 tries again by itself (2026-12-15). The timer runs once a day and the job stopped at the first text that did
not pass, so 12-01 and 12-03 had none. Asked here through a stand-in gateway over HTTP, as the job asks the real one."""
import copy, http.server, json, os, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_routes, app, chat_service, console_ops, daily_service as daily, lab_service as lab
from content_v07 import all_materials

CLEAN = json.dumps({k: False for k in daily.SELF_CHECK})


class Gateway(http.server.BaseHTTPRequestHandler):
    answers, asked = [], []

    def log_message(self, *a):
        pass

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.asked.append((d['model'], d['messages'][-1]['content']))
        a = self.answers.pop(0) if self.answers else 500
        if a == 'slow':
            time.sleep(.8)
            a = 500
        body = json.dumps({'model': 'deepseek-v4.1-flash-1017', 'choices': [{'message': {'content': a}, 'finish_reason': 'stop'}],
                           'usage': {'prompt_tokens': 1200, 'completion_tokens': 600}} if isinstance(a, str) else {'error': 'x'}).encode()
        try:
            self.send_response(200 if isinstance(a, str) else a)
            self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body)))
            self.end_headers(); self.wfile.write(body)
        except OSError:
            pass  # the caller stopped waiting


class SecondTryTests(unittest.TestCase):
    def setUp(self):
        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Gateway)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        Gateway.answers, Gateway.asked = [], []
        self.tmp = tempfile.TemporaryDirectory()
        kept = {k: v for k, v in os.environ.items() if not k.startswith(('FLOW_', 'GOOGLE_'))}
        url = f'http://127.0.0.1:{self.srv.server_port}/v1/chat/completions'
        self.ps = [patch.object(app, 'DB', Path(self.tmp.name) / 'd.db'), patch.object(chat_service, 'text_timeout', lambda: .3),
                   patch.dict(os.environ, {**kept, 'FLOW_DATA_DIR': self.tmp.name, 'FLOW_AI_GROUNDING': '1', 'FLOW_AI_DAILY_LIMIT': '100',
                              'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'test', 'FLOW_AI_URL': url, 'FLOW_TEXT_AI_MODEL': 'flow-text',
                              'FLOW_AI_ROUTES': 'flow-text-ds-flash', 'FLOW_MAIN_AI': 'off', 'FLOW_BACKUP_AI_MODEL': 'flow-text-qwen-plus'}, clear=True)]
        for p in self.ps:
            p.start()
        app.init(); self.c = app.db()

    def tearDown(self):
        self.c.close()
        for p in reversed(self.ps):
            p.stop()
        self.srv.shutdown(); self.srv.server_close(); self.tmp.cleanup()

    def text(self, **change):
        p = copy.deepcopy(all_materials()[0]); level = daily.plan(daily.today())[0]
        p.update(level='B2' if level == 'C1' else level, theme='campus',
                 knowledge=[{'node': 'tense-present', 'quote': lab.sentences(p['body'])[0], 'explanation': '说明该句的用法'}])
        return json.dumps({**p, **change})

    def go(self, *answers):
        Gateway.answers, Gateway.asked = list(answers), []
        d = daily.run(self.c)
        self.assertEqual(Gateway.answers, [], 'an answer was never asked for')
        return d

    def published(self):
        return self.c.execute("SELECT COUNT(*) FROM lab_packs WHERE origin='daily'").fetchone()[0]

    def calls(self):
        return self.c.execute('SELECT COALESCE(SUM(count),0) FROM ai_usage').fetchone()[0]

    MISQUOTED = [{'node': 'tense-present', 'quote': 'This never appeared.', 'explanation': '说明'}]

    def test_bad_json_then_a_good_text(self):
        d = self.go('Sure! Here is the text', self.text(), CLEAN)
        self.assertEqual((d['status'], d['attempts'], d['error']), ('complete', 2, ''))
        self.assertEqual((self.published(), self.calls()), (1, 3))
        self.assertNotIn('没有通过检查', Gateway.asked[0][1])
        self.assertIn('上一次写的没有通过检查，原因：写出来的格式不对（不是完整的 JSON）', Gateway.asked[1][1])
        self.assertIn('严禁：时政', Gateway.asked[1][1])  # the same rules as the first time
        daily.run(self.c)
        self.assertEqual(len(Gateway.asked), 3)  # done: nothing is asked again

    def test_a_broken_rule_of_the_format_is_named(self):
        qs = json.loads(self.text())['questions']; qs[0]['evidence'] = 'Not a sentence of it.'
        self.go(self.text(questions=qs), self.text(), CLEAN)
        self.assertIn('阅读题证据不在原文中', Gateway.asked[1][1]); self.assertNotIn('Not a sentence of it', Gateway.asked[1][1])

    def test_a_quote_not_in_the_text_then_a_good_text(self):
        d = self.go(self.text(knowledge=self.MISQUOTED), self.text(), CLEAN)
        self.assertEqual((d['status'], d['attempts'], self.published()), ('complete', 2, 1))
        self.assertIn('语法点的例句不在正文里', Gateway.asked[1][1])

    def test_the_self_check_says_yes_then_a_good_text(self):
        d = self.go(self.text(), json.dumps({**json.loads(CLEAN), 'dated': True}), self.text(), CLEAN)
        self.assertEqual((d['status'], self.published()), ('complete', 1))
        self.assertIn('具体日期或数字', Gateway.asked[2][1])

    def test_both_wrong_publishes_nothing_and_the_console_reads_both_reasons(self):
        d = self.go('not json', self.text(knowledge=self.MISQUOTED))
        self.assertEqual((d['status'], d['attempts'], self.published(), self.calls()), ('failed', 2, 0, 2))
        self.assertIn('第一次，写出来的格式不对（不是完整的 JSON）；第二次，语法点的例句不在正文里', d['error'])
        daily.run(self.c)
        self.assertEqual(len(Gateway.asked), 2)  # two a day at most
        self.assertTrue(console_ops.daily_again(self.c))  # the console's 重新生成 still gives one more round
        self.assertEqual(self.go(self.text(), CLEAN)['status'], 'complete')

    def test_the_first_times_out_on_both_models_then_a_good_text(self):
        d = self.go('slow', 'slow', self.text(), CLEAN)
        self.assertEqual((d['status'], d['attempts'], self.published()), ('complete', 2, 1))
        self.assertEqual([m for m, _ in Gateway.asked], ['flow-text-ds-flash', 'flow-text-qwen-plus', 'flow-text-ds-flash', 'flow-text-ds-flash'])
        self.assertIn('AI 没有及时回答', Gateway.asked[2][1])

    def test_one_try_already_used_leaves_one(self):
        self.c.execute("INSERT INTO daily_runs(day,status,attempts,updated,error) VALUES(?,'failed',1,?,'x')", (daily.today(), time.time())); self.c.commit()
        d = self.go('not json')
        self.assertEqual((d['status'], d['attempts'], len(Gateway.asked), self.published()), ('failed', 2, 1, 0))
        self.assertNotIn('第二次，', d['error'])

    def test_money_or_quota_gone_is_not_tried_again(self):
        with patch.object(ai_routes, 'batch_stop', return_value=True):
            d = self.go()
        self.assertEqual((d['status'], d['attempts']), ('failed', 1)); self.assertIn(daily.NO_MONEY, d['error'])
        with patch.object(ai_routes, 'batch_stop', side_effect=[False, True]):  # reached by the first text: the second is not written
            self.c.execute('DELETE FROM daily_runs'); self.c.commit()
            d = self.go('not json')
        self.assertEqual((d['status'], len(Gateway.asked)), ('failed', 1)); self.assertIn(daily.NO_MONEY, d['error'])

    def test_no_second_try_that_the_service_would_cut_off(self):
        unit = (Path(__file__).resolve().parents[1] / 'flow-daily.service').read_text()
        limit = int(unit.split('TimeoutStartSec=')[1].split()[0])
        self.assertLessEqual(daily.AGAIN_WITHIN + 4 * 45, limit)  # a round: two calls, each 45 s on two models
        with patch.object(daily, 'AGAIN_WITHIN', -1):
            d = self.go('not json')
        self.assertEqual((d['status'], d['attempts']), ('failed', 1)); self.assertIn('时间不够，没有再试', d['error'])

    def test_while_it_tries_again_nobody_else_starts_one(self):
        seen = []
        real = daily.compose

        def compose(c, *a):
            other = app.db()
            try:
                seen.append(daily.run(other)['status'])
            finally:
                other.close()
            return real(c, *a)
        with patch.object(daily, 'compose', compose):
            self.go('not json', self.text(), CLEAN)
        self.assertEqual(seen, ['running', 'running'])

    def test_our_own_error_is_not_tried_again(self):
        with patch.object(daily, 'compose', side_effect=KeyError('x')) as m:
            d = daily.run(self.c)
        self.assertEqual((d['status'], d['attempts'], m.call_count), ('failed', 1, 1)); self.assertIn('出错了', d['error'])


if __name__ == '__main__':
    unittest.main()
