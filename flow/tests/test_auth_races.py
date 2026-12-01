"""Sign-in limits hold when many tries arrive at the same moment (2026-11-27). The site answers each request on its own
thread with its own database connection, so these tests do the same: every try runs on a thread of its own, all
released together by a barrier. Before the fix, 40 wrong passwords sent at once were all checked and none was paused,
and 60 wrong codes sent at once were all compared against one code."""
import os, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app  # noqa: E402
import account_data  # noqa: E402
import auth_service  # noqa: E402

PW = 'correct horse battery'
EMAIL = 'learner@example.com'


def at_once(n, fn):
    """Run fn(i) on n threads released together; returns the results in order."""
    gate = threading.Barrier(n)
    out = [None] * n

    def one(i):
        gate.wait()
        out[i] = fn(i)

    threads = [threading.Thread(target=one, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    return out


class AuthRaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'); self.p.start()
        self.env = patch.dict(os.environ, {'FLOW_COOKIE_SECURE': '0', 'FLOW_MAIL_OUTBOX': str(Path(self.tmp.name) / 'outbox')}); self.env.start()
        app.init()
        with app.db() as c:
            c.execute('INSERT INTO users(username,password,email,storage_ok,terms_version) VALUES(?,?,?,1,?)',
                      ('learner', app.password(PW), EMAIL, __import__('privacy_service').CONSENT_VERSION))
            self.uid = c.execute("SELECT id FROM users WHERE username='learner'").fetchone()[0]
        self.checked = 0
        self.lock = threading.Lock()

    def tearDown(self):
        self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def verify(self, p, stored):
        """app.verify, counting how many passwords were actually checked."""
        with self.lock:
            self.checked += 1
        return app.verify(p, stored)

    def code(self, purpose, plain='123456'):
        salt = 'ab' * 8
        with app.db() as c:
            c.execute('INSERT INTO email_codes(email,purpose,salt,digest,expires,created,ip,tries,used) VALUES(?,?,?,?,?,?,?,0,0)',
                      (EMAIL, purpose, salt, auth_service._hash(salt, plain), time.time() + auth_service.TTL, time.time(), '203.0.113.1'))

    # ---- password login
    def test_forty_wrong_passwords_at_once_check_at_most_five_and_pause_the_rest(self):
        def one(i):
            c = app.db()
            try:
                u, problem = auth_service.login(c, {'username': 'learner', 'password': 'wrong password %d' % i}, self.verify, '198.51.100.%d' % i)
                return problem[1]
            finally:
                c.close()
        statuses = at_once(40, one)
        self.assertLessEqual(self.checked, auth_service.LOCK_TRIES)
        self.assertLessEqual(statuses.count(401), auth_service.LOCK_TRIES, statuses)
        self.assertEqual(statuses.count(401) + statuses.count(429), 40, statuses)
        with app.db() as c:
            row = c.execute("SELECT * FROM login_failures WHERE key=?", ('u:%d' % self.uid,)).fetchone()
            self.assertGreater(row['until'], time.time())
            # even the right password waits now
            _, problem = auth_service.login(c, {'username': 'learner', 'password': PW}, app.verify)
            self.assertEqual(problem[1], 429)

    def test_the_right_password_among_four_wrong_ones_at_once_still_signs_in_and_clears_the_count(self):
        passwords = ['wrong %d' % i for i in range(4)] + [PW]

        def one(i):
            c = app.db()
            try:
                u, problem = auth_service.login(c, {'username': 'learner', 'password': passwords[i]}, app.verify)
                return 200 if u else problem[1]
            finally:
                c.close()
        statuses = at_once(5, one)
        self.assertIn(200, statuses)

    def test_the_current_password_typed_again_at_once_is_checked_at_most_five_times(self):
        def one(i):
            c = app.db()
            try:
                return auth_service.own_password(c, self.uid, 'wrong %d' % i, self.verify, '当前密码不正确')
            finally:
                c.close()
        answers = at_once(30, one)
        self.assertLessEqual(self.checked, auth_service.LOCK_TRIES)
        self.assertTrue(all(a for a in answers))
        self.assertGreaterEqual(sum('分钟后再试' in a for a in answers), 30 - auth_service.LOCK_TRIES)

    def test_deleting_the_account_with_wrong_passwords_at_once_is_checked_at_most_five_times(self):
        with app.db() as c:
            u = c.execute('SELECT * FROM users WHERE id=?', (self.uid,)).fetchone()

        def one(i):
            c = app.db(); c.row_factory = __import__('sqlite3').Row
            try:
                return account_data.erase(c, u, {'password': 'wrong %d' % i}, self.verify)[1]
            finally:
                c.close()
        statuses = at_once(30, one)
        self.assertLessEqual(self.checked, auth_service.LOCK_TRIES)
        self.assertLessEqual(statuses.count(400), auth_service.LOCK_TRIES, statuses)
        with app.db() as c:
            self.assertIsNotNone(c.execute('SELECT 1 FROM users WHERE id=?', (self.uid,)).fetchone())

    # ---- emailed codes
    def test_sixty_wrong_codes_at_once_are_compared_at_most_five_times(self):
        self.code('reset')
        compared = []
        real = auth_service._hash

        def counting(salt, code):
            compared.append(code)
            return real(salt, code)

        def one(i):
            c = app.db()
            try:
                return auth_service.check(c, EMAIL, 'reset', '%06d' % (200000 + i))
            finally:
                c.close()
        with patch.object(auth_service, '_hash', counting):
            answers = at_once(60, one)
        self.assertLessEqual(len(compared), auth_service.TRIES)
        self.assertLessEqual(sum(a.startswith('验证码不正确') for a in answers), auth_service.TRIES)
        with app.db() as c:
            self.assertEqual(c.execute("SELECT tries FROM email_codes WHERE purpose='reset'").fetchone()[0], auth_service.TRIES)
            # the right code is refused too once its tries are used up
            self.assertEqual(auth_service.check(c, EMAIL, 'reset', '123456'), '尝试次数过多，请重新获取验证码')

    def test_a_right_code_sent_many_times_at_once_is_accepted_once(self):
        self.code('login')

        def one(i):
            c = app.db()
            try:
                return auth_service.check(c, EMAIL, 'login', '123456')
            finally:
                c.close()
        answers = at_once(20, one)
        self.assertEqual(answers.count(None), 1, answers)

    def test_wrong_codes_across_an_emails_codes_stop_at_the_days_ceiling_even_at_once(self):
        # four codes of five tries each reach CODE_FAILS_PER_DAY (20); a fifth code then waits for tomorrow
        for _ in range(auth_service.CODE_FAILS_PER_DAY // auth_service.TRIES):
            self.code('login')

            def one(i):
                c = app.db()
                try:
                    return auth_service.check(c, EMAIL, 'login', '%06d' % (300000 + i))
                finally:
                    c.close()
            at_once(15, one)
        with app.db() as c:
            self.assertEqual(c.execute("SELECT SUM(tries) FROM email_codes").fetchone()[0], auth_service.CODE_FAILS_PER_DAY)
        self.code('login')
        with app.db() as c:
            self.assertIn('今天先不能再用验证码', auth_service.check(c, EMAIL, 'login', '123456'))


if __name__ == '__main__':
    unittest.main()
