"""内测版反馈每日摘要 (feedback_digest.py; the owner 2026-12-01, D2's option A): the words of a report reach the digest
only when the learner ticked the box on the 内测版's form, is signed in and is not 不满 14 岁; older reports, guests and
the unticked get the facts only. The digest never shows the account, a username, an email or the contact left, masks
e-mail addresses and phone numbers in the words, and opens the database read-only."""
import os, sqlite3, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, feedback_digest as fd, feedback_service as fs  # noqa: E402


class FeedbackDigest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'a.db'
        for p in (patch.object(app, 'DB', self.db), patch.dict(os.environ, {'FLOW_DATA_DIR': self.tmp.name, 'FLOW_CHANNEL': 'beta'})):
            p.start(); self.addCleanup(p.stop)
        app.init()
        with app.db() as c:
            fs.schema(c)
            self.ids = {n: c.execute("INSERT INTO users(username,password,email,age_band,created) VALUES(?,?,?,?,?)",
                                     (n, 'x', n + '@example.com', band, time.time())).lastrowid
                        for n, band in (('adult-li', '18+'), ('teen-wu', '14-17'), ('kid-zhao', 'u14'), ('old-qian', None))}
            c.commit()

    def send(self, text, who=None, tick=True, contact=''):
        with app.db() as c:
            body, st = fs.submit(c, {'kind': 'broken', 'text': text, 'page': '#/words', 'contact': contact, 'ai_ok': tick,
                                     'device': {'ua': 'Mozilla/5.0 (iPhone) FlowiOS/1.2', 'w': 390, 'h': 844}},
                                 '203.0.113.9', self.ids.get(who))
        self.assertEqual(st, 200, body)
        return body['id']

    def run_digest(self, after=0):
        c = sqlite3.connect(f'file:{self.db}?mode=ro', uri=True); c.row_factory = sqlite3.Row
        return fd.digest(c, after)

    def test_words_only_with_the_tick_signed_in_and_not_under_14(self):
        self.send('成年人勾了：底部按钮跑到中间', 'adult-li')
        self.send('青少年勾了：朗读没声音', 'teen-wu')
        self.send('成年人没勾：这句不能出现', 'adult-li', tick=False)
        self.send('不满十四岁勾了：这句也不能出现', 'kid-zhao')
        self.send('没登录的勾了：这句也不能出现', None, contact='guest@example.com')
        self.send('没填年龄的勾了：这句也不能出现', 'old-qian')
        self.send('勾的是字符串：不算', 'adult-li', tick='true')
        out = self.run_digest()
        self.assertIn('成年人勾了', out); self.assertIn('青少年勾了', out)
        for no in ('这句不能出现', '这句也不能出现', '勾的是字符串'):
            self.assertNotIn(no, out)
        self.assertEqual(out.count(fd.WITHHELD), 5)
        for who in ('adult-li', 'teen-wu', 'kid-zhao', 'old-qian', '@example.com', 'guest'):
            self.assertNotIn(who, out)  # no account, name, email or contact
        self.assertIn('iPhone · iOS App · 390×844', out)
        self.assertIn('联系方式：留了（在后台看）', out)

    def test_the_server_keeps_no_tick_without_an_age_band_of_14_or_more(self):
        self.send('没填年龄的勾了', 'old-qian'); self.send('不满十四岁的勾了', 'kid-zhao'); self.send('成年人勾了', 'adult-li')
        with app.db() as c:
            kept = {r[0]: bool(r[1]) for r in c.execute('SELECT text, ai_ok FROM feedback')}
        self.assertEqual(kept, {'没填年龄的勾了': False, '不满十四岁的勾了': False, '成年人勾了': True})

    def test_the_title_names_the_site(self):
        self.assertTrue(self.run_digest().startswith('# 内测版反馈摘要'))
        c = sqlite3.connect(f'file:{self.db}?mode=ro', uri=True); c.row_factory = sqlite3.Row
        self.assertTrue(fd.digest(c, 0, '正式版').startswith('# 正式版反馈摘要'))

    def test_the_tick_counts_only_on_the_beta(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            self.send('正式版上勾了也不算', 'adult-li')
        self.assertIn(fd.WITHHELD, self.run_digest())

    def test_older_reports_count_as_not_ticked_and_after_skips_what_was_seen(self):
        with app.db() as c:  # a report from before the box: ai_ok empty
            c.execute("INSERT INTO feedback(created,day,user_id,kind,text) VALUES(?,?,?,'idea','旧反馈的正文')", (time.time(), '2026-11-30', self.ids['adult-li'])); c.commit()
        first = self.send('新的一条', 'adult-li')
        out = self.run_digest()
        self.assertNotIn('旧反馈的正文', out); self.assertIn('新的一条', out)
        self.assertNotIn('新的一条', self.run_digest(after=first))

    def test_mail_and_phone_in_the_words_are_masked(self):
        self.send('请联系 someone@school.cn 或 138 1234 5678，谢谢', 'adult-li')
        out = self.run_digest()
        self.assertIn('〔邮箱〕', out); self.assertIn('〔手机号〕', out)
        self.assertNotIn('someone@', out); self.assertNotIn('5678', out)

    def test_read_only(self):
        self.send('只读检查', 'adult-li')
        c = sqlite3.connect(f'file:{self.db}?mode=ro', uri=True)
        with self.assertRaises(sqlite3.OperationalError):
            c.execute("UPDATE feedback SET status='done'")
        self.assertIn('只读检查', self.run_digest())


if __name__ == '__main__':
    unittest.main()
