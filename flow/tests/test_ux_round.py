"""The experience round: 撤销 of the latest review rating, and the page parts of instant pages and preloading, 复读,
字号和行距 and the first visit (their behaviour in a browser is checked by tools/ui_test.py)."""
import json, os, sqlite3, sys, tempfile, threading, time, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, vocab_service as vs  # noqa: E402

JS = (Path(app.ROOT) / 'public' / 'next.js').read_text(encoding='utf-8')
CSS = (Path(app.ROOT) / 'public' / 'next.css').read_text(encoding='utf-8')


class UndoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                        patch.dict(os.environ, {'FLOW_COOKIE_SECURE': '0'})]
        for p in self.patches:
            p.start()
        app.init()
        with app.db() as c:
            c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('lin', 'x'))
            self.uid = c.execute("SELECT id FROM users WHERE username='lin'").fetchone()[0]
            now = time.time()
            for w in ('harbour', 'ledger'):
                c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due,state) VALUES(?,?,?,?,?,?,'new')", (self.uid, w, w, 'word', now, now - 60))
            c.commit()
            self.cards = [r[0] for r in c.execute('SELECT id FROM next_cards ORDER BY id')]

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def card(self, c, cid):
        return {k: c.execute('SELECT * FROM next_cards WHERE id=?', (cid,)).fetchone()[k] for k in vs.UNDO_FIELDS}

    def test_the_latest_rating_is_taken_back_as_if_it_never_happened(self):
        with app.db() as c:
            before = self.card(c, self.cards[0])
            self.assertEqual(vs.rate(c, self.uid, {'id': self.cards[0], 'rating': 'again'})[1], 200)
            self.assertNotEqual(self.card(c, self.cards[0]), before)
            body, st = vs.undo(c, self.uid, {'id': self.cards[0]})
            self.assertEqual(st, 200)
            self.assertEqual(self.card(c, self.cards[0]), before)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM next_reviews WHERE card=?', (self.cards[0],)).fetchone()[0], 0)
            self.assertIn('due', body)
            self.assertEqual(vs.undo(c, self.uid, {'id': self.cards[0]})[1], 409)  # once

    def test_only_the_latest_and_only_for_ten_minutes(self):
        with app.db() as c:
            vs.rate(c, self.uid, {'id': self.cards[0], 'rating': 'good'})
            vs.rate(c, self.uid, {'id': self.cards[1], 'rating': 'good'})
            self.assertEqual(vs.undo(c, self.uid, {'id': self.cards[0]})[1], 409)  # not the latest any more
            c.execute('UPDATE next_undo SET created=created-?', (vs.UNDO_SECONDS + 1,)); c.commit()
            self.assertEqual(vs.undo(c, self.uid, {'id': self.cards[1]})[1], 409)
            self.assertEqual(vs.undo(c, self.uid, {'id': 'nonsense'})[1], 409)

    def test_one_learner_cannot_undo_for_another(self):
        with app.db() as c:
            c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('ma', 'x')); c.commit()
            other = c.execute("SELECT id FROM users WHERE username='ma'").fetchone()[0]
            vs.rate(c, self.uid, {'id': self.cards[0], 'rating': 'again'})
            self.assertEqual(vs.undo(c, other, {'id': self.cards[0]})[1], 409)

    def test_replayed_rating_same_second_new_answer_and_late_retry_after_undo(self):
        cid = self.cards[0]
        a = dict(id=cid, operation_id='review-a', at=int(time.time()), rating='again', mode='recognize', ms=2300)
        b = dict(a, operation_id='review-b')
        with app.db() as c:
            first, st = vs.rate(c, self.uid, a)
            self.assertEqual((st, first['card']['reps'], first['outcome']), (200, 1, None))
            once = self.card(c, cid)
            self.assertTrue(vs.rate(c, self.uid, a)[0]['replayed'])
            self.assertEqual(self.card(c, cid), once)
            self.assertEqual(vs.rate(c, self.uid, dict(a, rating='good'))[1], 409)
            self.assertEqual(vs.rate(c, self.uid, dict(a, id=self.cards[1]))[1], 409)
            self.assertEqual(vs.rate(c, self.uid, b)[0]['outcome'], 'tomorrow')
            self.assertEqual(vs.undo(c, self.uid, a)[1], 409)
            self.assertEqual(vs.undo(c, self.uid, b)[1], 200)
            self.assertTrue(vs.rate(c, self.uid, b)[0]['replayed'])
            self.assertEqual(self.card(c, cid), once)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM next_reviews WHERE card=?', (cid,)).fetchone()[0], 1)
            # the same undo sent again (a lost reply) is done, not refused; it writes nothing (2026-12-15, Q1)
            once = self.card(c, cid)
            self.assertEqual(vs.undo(c, self.uid, b)[1], 200)
            self.assertEqual(self.card(c, cid), once)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM next_reviews WHERE card=?', (cid,)).fetchone()[0], 1)
            self.assertEqual(vs.undo(c, self.uid, dict(b, rating='good'))[1], 409)  # not the answer this number was given

    def test_two_flushes_commit_once_and_a_failed_receipt_rolls_back_the_rating(self):
        cid = self.cards[0]
        a = dict(id=cid, operation_id='review-concurrent', rating='good')
        with app.db() as c:
            before = self.card(c, cid)
            c.execute("CREATE TEMP TRIGGER fail BEFORE INSERT ON next_review_operations BEGIN SELECT RAISE(ABORT,'test'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                vs.rate(c, self.uid, a)
            self.assertEqual(self.card(c, cid), before)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM next_reviews WHERE card=?', (cid,)).fetchone()[0], 0)
            c.execute('DROP TRIGGER fail')
        start = threading.Barrier(2)

        def send(_):
            with app.db() as c:
                start.wait(timeout=10)
                return vs.rate(c, self.uid, a)[0]['replayed']

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(send, range(2))), [False, True])
        with app.db() as c:
            self.assertEqual(self.card(c, cid)['reps'], 1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM next_reviews WHERE card=?', (cid,)).fetchone()[0], 1)

    def test_deleted_card_undo_does_not_touch_reused_id_or_unlinked_history(self):
        cid = self.cards[-1]
        a = dict(id=cid, operation_id='review-old', rating='again')
        with app.db() as c:
            vs.rate(c, self.uid, a)
            nx.delete_card(c, self.uid, {'id': cid})
            self.assertIsNone(c.execute('SELECT 1 FROM next_undo WHERE user_id=?', (self.uid,)).fetchone())
            self.assertEqual(vs.undo(c, self.uid, a)[1], 409)
            now = time.time()
            new = c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due) VALUES(?,'new','new','word',?,?)",
                            (self.uid, now, now)).lastrowid
            self.assertEqual(new, cid)
            before = self.card(c, new)
            self.assertEqual(vs.undo(c, self.uid, a)[1], 409)
            self.assertTrue(vs.rate(c, self.uid, a)[0]['replayed'])
            self.assertEqual(self.card(c, new), before)
            self.assertEqual(c.execute('SELECT card FROM next_reviews WHERE user_id=?', (self.uid,)).fetchone()[0], -cid)

    def test_undo_checks_review_link_and_post_rating_state(self):
        with app.db() as c:
            for cid, sql in zip(self.cards, ('UPDATE next_cards SET known=1 WHERE id=?',
                                            'UPDATE next_reviews SET card=-card WHERE card=?')):
                vs.rate(c, self.uid, {'id': cid, 'rating': 'good'})
                c.execute(sql, (cid,)); c.commit()
                before = self.card(c, cid)
                self.assertEqual(vs.undo(c, self.uid, {'id': cid})[1], 409)
                self.assertEqual(self.card(c, cid), before)


class PageTests(unittest.TestCase):
    def test_rating_keeps_its_identity_and_original_owner_on_retry(self):
        rate = JS.split('async function rate(r, ms)', 1)[1].split('async function known()', 1)[0]
        send = rate.index("await saveLearningAction(owner, '/api/next/review', body,")
        self.assertLess(rate.index('const owner = snapOwner()'), send)
        self.assertLess(rate.index("operation_id: rid('review')"), send)
        helper = JS.split('async function saveLearningAction(', 1)[1].split('async function reviewView', 1)[0]
        self.assertIn('while (owner === snapOwner())', helper)
        self.assertIn('await api(path, body)', helper)
        self.assertIn('if (OUTBOX.push({ path, body }, owner))', helper)
        self.assertLess(rate.index('if (!saved || owner !== snapOwner()) return'), rate.index('tally[r]++'))
        self.assertIn("api('/api/next/review/undo', { ...u.body })", rate)  # its operation_id in it: run below

    def test_offline_undo_when_a_second_tab_already_sent_or_is_sending_the_rating(self):
        import shutil, subprocess
        if not shutil.which('node'):
            self.skipTest('no node')
        fn = JS[JS.index('async function takeBack()'):JS.index('async function known()')]
        js = fn + """
          const assert = require('node:assert/strict');
          const body = {id: 7, operation_id: 'review-7', rating: 'good', at: 100};
          const calls = [], notices = [], missed = new Map(), doneIds = new Set(), tally = {good: 1};
          const badge = () => {}, haptic = () => {}, ask = () => {}, snapOwner = () => 'u1';
          const toast = x => notices.push(x), zhEn = s => s;
          let busy = false, peek = null, undo, left, knownRun, i, doneN, offline = false, writable = true;
          const api = async (path, b) => {
            calls.push(['post', path, b]);
            if (offline) throw {network: true};
            return {card: {id: 7}, done_today: 0};
          };
          const OUTBOX = {
            push(item, owner) { calls.push(['push', item, owner]); return writable; },
            unpush(item, owner) { calls.push(['remove', item, owner]); return false; }
          };
          function reset() {
            calls.length = notices.length = 0; doneN = 1;
            undo = {body, owner: 'u1', offline: true, c: {id: 7}, r: 'good', i: 0, inserted: -1, left: {}};
          }
          (async () => {
            reset(); await takeBack();
            const path = '/api/next/review/undo', cancel = {...body, cancel_pending: true};
            assert.deepEqual(calls[0], ['post', path, cancel]);
            assert.equal(left.done_today, 0); assert.equal(doneN, 0);
            offline = true; reset(); await takeBack();
            assert.deepEqual(calls[1], ['push', {path, body: cancel}, 'u1']);
            assert.deepEqual(calls[2], ['remove', {path: '/api/next/review', body}, 'u1']);
            assert.match(notices[0], /联网后同步/);
            writable = false; reset(); await takeBack();
            assert.equal(calls.length, 2); assert.equal(doneN, 1); assert.ok(undo);
            // a rating that was sent: the undo carries that same answer, its operation_id and all, and nothing is queued
            offline = false; writable = true; reset(); undo.offline = false; await takeBack();
            assert.deepEqual(calls, [['post', path, body]]);
            assert.ok(body.operation_id && !('cancel_pending' in calls[0][2])); assert.equal(doneN, 0);
          })().catch(e => { console.error(e); process.exitCode = 1; });
        """
        subprocess.run(['node', '-e', js], check=True)

    def test_instant_pages_and_preloading(self):
        for s in ("const SNAP = 'flow-snap'", 'delete h.session.user.csrf', 'await DATA.ready', 'dataForget()', "addEventListener('pointerdown'",
                  'function prefetchTabs', 'requestIdleCallback', 'snapClear();', 'function redrawQuietly', 'snapMaterialGet(path)',
                  "[/^#\\/review$/, () => (S.user ? ['/api/next/review'] : [])]"):
            self.assertIn(s, JS)
        # the review queue brings in today's new words: never preloaded while idle
        idle = JS[JS.index('function prefetchTabs'):JS.index('// A link\'s page')]
        self.assertNotIn('/api/next/review', idle)

    def test_repeat_undo_text_size_and_first_visit(self):
        for s in ('data-rep="${n}"', 'data-gap="${n}"', "save('flow-next-loop', LOOP)", 'function takeBack', "api('/api/next/review/undo'",
                  'OUTBOX.unpush', 'function habitsView', "save('flow-next-text', TEXT)", 'data-tap="welcome-start"', 'data-tap="trial-level"',  # r27: the one start page took the place of 先试读一篇
                  "load('flow-wx-guide')"):
            self.assertIn(s, JS)
        self.assertIn(':root[data-look=big]{--read-zoom:1.14}', CSS)

    def test_the_top_undo_takes_back_too_easy_as_well(self):
        # 太简单 (a learner, 2026-11-27): the top 「↶ 撤销」 stayed grey after it, only the bar's own 撤销 worked. 太简单 is
        # now the latest thing to take back, and both ways go through one function
        known = JS[JS.index('async function known()'):JS.index('async function unknown(')]
        self.assertIn('undo = was;', known)
        self.assertIn('if (u.known) return await unknown(u);', JS[JS.index('async function takeBack()'):JS.index('async function known()')])
        bar = JS[JS.index('function easyBar(was)'):JS.index('async function more()')]
        self.assertIn('await unknown(was)', bar); self.assertNotIn("api('/api/next/vocab/known'", bar)

    def test_too_easy_is_taken_back_once_when_both_undos_are_tapped(self):
        # the top 撤销 then the bar's 撤销 while the first waits for the server: one step back, the card put back once
        import re, shutil, subprocess
        if not shutil.which('node'):
            self.skipTest('no node')
        fn = re.search(r'    async function unknown\(was\) \{.*?\n    \}\n', JS, re.S).group(0)
        js = ('let calls = 0, undo = null, left = 0, i = 0, doneN = 1; const tally = {known: 1}, doneIds = new Set([7]), missed = new Map(), items = [];'
              'const api = () => { calls++; return new Promise(r => setTimeout(() => r(3), 20)); }, haptic = () => {}, toast = () => {}, ask = () => {};'
              + fn + 'const was = {c: {id: 7}, i: 0, had: false, known: true}; undo = was;'
              'Promise.all([unknown(was), unknown(was)]).then(() => console.log(JSON.stringify([calls, items.length, tally.known, doneN, undo])));')
        out = json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out, [1, 1, 0, 0, None])
        bar = JS[JS.index('function easyBar(was)'):JS.index('async function more()')]
        self.assertIn('if (busy) return; busy = true;', bar)
        # the server not reached: 太简单 stays the latest step, and the top 撤销 stays to try again
        back = JS[JS.index('async function takeBack()'):JS.index('async function known()')]
        self.assertIn("if (!(u.known && undo === u)) { undo = null;", back)


if __name__ == '__main__':
    unittest.main()
