"""身份和年级 (next_profiles.identity, grade, grade_set; 路径 × 场景 第一期, the 内测版): the learner's own. 导出我的数据
carries them and 注销账号 deletes them with the profile; the console and a teacher never see them: no page or CSV of
xmc.hk/flow shows them, and the code behind those pages and the class pages does not read them at all, so a change
that would has to change this test first (and ask D2: the 隐私说明 says they are not shown to teachers)."""
import json, os, re, sys, tempfile, threading, time, unittest, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import account_data, app, flow_admin, next_service as nx  # noqa: E402

FLOW = Path(__file__).resolve().parents[1]
BOSS = 'boss@example.com'
WORDS = re.compile(r'identit|grade_set|\bgrade\b|\bGRADES\b', re.I)  # the columns, and the labels' helpers (_identity, IDENTITIES)
# what the console and a teacher's pages are built from (the console's own page, xmc-admin, only shows what these send)
STAFF_CODE = ('console_data.py', 'flow_admin.py', 'class_service.py', 'teacher_service.py')


class IdentityPrivacy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                  patch.dict(os.environ, {'FLOW_ADMIN_EMAILS': BOSS, 'FLOW_DATA_DIR': self.tmp.name, 'FLOW_CHANNEL': 'beta'})):
            p.start(); self.addCleanup(p.stop)
        nx.phase1_use('')  # as on the 内测版, where they are kept and next_service.profile() carries them
        app.init()
        now = time.time()
        with app.db() as c:
            self.uid = c.execute("INSERT INTO users(username,password,email,admin,created) VALUES('id-learner','x','id@example.com',0,?)",
                                 (now,)).lastrowid
            c.execute("INSERT INTO next_profiles(user_id, level, created, updated) VALUES(?, 'B1', ?, ?)", (self.uid, now, now))
            self.day = time.strftime('%Y-%m-%d', time.gmtime(now + 8 * 3600))  # chosen today: 大二 as it is now
            c.execute("UPDATE next_profiles SET identity='tem', grade=2, grade_set=? WHERE user_id=?", (self.day, self.uid))
            c.commit()

    def test_the_code_behind_the_console_and_the_class_pages_never_reads_them(self):
        for name in STAFF_CODE:
            text = (FLOW / name).read_text(encoding='utf-8')
            self.assertIsNone(WORDS.search(text), (name, WORDS.findall(text)[:3]))

    def test_no_console_page_or_csv_shows_them(self):
        site = ThreadingHTTPServer(('127.0.0.1', 0), flow_admin.AdminHandler)
        threading.Thread(target=site.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (site.shutdown(), site.server_close()))

        def get(path):
            req = urllib.request.Request(f'http://127.0.0.1:{site.server_address[1]}/flow/api{path}', headers={'Cf-Access-Authenticated-User-Email': BOSS})
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.read().decode('utf-8')

        for path in (f'/learner?id={self.uid}', '/learners', '/export/learners.csv'):
            body = get(path)
            self.assertIn('id-learner', body, path)  # the learner is on the page: what is missing is these, not the learner
            for word in ('identity', 'grade_set', '"grade"', nx.IDENTITIES['tem'], nx.GRADES[2]):
                self.assertNotIn(word, body, (path, word))  # the columns, or their labels as the pages would write them

    def test_export_carries_them_and_deleting_the_account_removes_them(self):
        with app.db() as c:
            u = c.execute('SELECT * FROM users WHERE id=?', (self.uid,)).fetchone()
            out = json.loads(account_data.records(c, u))
            prof = out['tables']['next_profiles'][0]
            self.assertEqual((prof['identity'], prof['grade'], prof['grade_set']), ('tem', 2, self.day))
            self.assertIn('身份和年级', out['目录']['next_profiles'])
            account_data.forget(c, self.uid)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM next_profiles WHERE user_id=?', (self.uid,)).fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
