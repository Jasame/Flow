"""The experience round: 撤销 of the latest review rating, and the page parts of instant pages and preloading, 复读,
字号和行距 and the first visit (their behaviour in a browser is checked by tools/ui_test.py)."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, vocab_service as vs  # noqa: E402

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


class PageTests(unittest.TestCase):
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
