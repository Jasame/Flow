"""The learner site answers only the /api paths its pages, the four apps and the checks use (app.OPEN_API, since r20 when
the classic site was archived). Every other /api path the code still names (the classic site's: lab, coach, growth,
attempt, meeting, …) answers 404 for GET and POST, so nothing can be written through them. The groups that are open are
listed here: opening a new one means adding it below with the reason."""
import json, os, re, sys, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

FLOW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FLOW))
import app  # noqa: E402

# the first part of every open /api path, and what it is for
OPEN_GROUPS = {
    'account': '账号：会话、隐私设置、导出、注销、切换账号', 'auth': '验证码登录和重设密码', 'deploy-status': '发版后的自检',
    'feedback': '问题反馈', 'health': '服务健康检查', 'login': '登录', 'logout': '退出登录', 'next': '学习网站本身',
    'password': '修改密码', 'recovery': '找回密码', 'register': '注册', 'session': '当前会话', 'survey': '匿名问卷',
    'teacher': '老师注册链接', 'version': '页面版本'}


def group(path):
    return path.split('/')[2]


class ApiGate(unittest.TestCase):
    def test_only_the_listed_groups_are_open(self):
        seen = {group(p) for m in app.OPEN_API for p in app.OPEN_API[m]}
        self.assertEqual(seen, set(OPEN_GROUPS), 'a new open /api group: add it to OPEN_GROUPS with what it is for')

    def test_every_other_path_the_code_names_answers_404(self):
        names = set()
        for f in FLOW.glob('*.py'):
            names |= set(re.findall(r"""['"](/api/[A-Za-z0-9_/\-.]+)['"]""", f.read_text(errors='replace')))
        closed = sorted(p for p in names if not app.api_open('GET', p) and not app.api_open('POST', p))
        self.assertGreater(len(closed), 100)  # the classic site's routes are still in the code
        for p in ('/api/lab/feedback/dispute', '/api/growth/correct', '/api/attempt/dispute', '/api/submit', '/api/meeting/start'):
            self.assertIn(p, closed)
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        with patch.object(app, 'DB', Path(tmp.name) / 'a.db'), patch.dict(os.environ, {'FLOW_DATA_DIR': tmp.name}):
            app.init()
            site = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
            threading.Thread(target=site.serve_forever, daemon=True).start()
            try:
                for p in closed:
                    for method in ('GET', 'POST'):
                        req = urllib.request.Request(f'http://127.0.0.1:{site.server_address[1]}{p}', method=method,
                                                     data=b'{}' if method == 'POST' else None,
                                                     headers={'Content-Type': 'application/json', 'X-Requested-With': 'flow'})
                        try:
                            with urllib.request.urlopen(req, timeout=10) as r:
                                st = r.status
                        except urllib.error.HTTPError as e:
                            st = e.code
                        self.assertEqual(st, 404, f'{method} {p}')
            finally:
                site.shutdown(); site.server_close()


if __name__ == '__main__':
    unittest.main()
