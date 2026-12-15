"""单词插图 (the 内测版, B2 2026-12-09): a checked picture per word, kept beside the word audio (words-img: index.tsv,
512/, thumb/), shown on the back of a word card and in the word list only on the 内测版, only for listed words, only
when the card shows the dictionary's meaning; 「这张图不合适」 hides it for that learner (放回 undoes it) with a cleaned
note and a daily cap; the console lists the marks without names and takes a picture down for everyone; the files are
served with the AIGC header and nothing outside the index is served."""
import json
import re, os, shutil, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, flow_admin, next_service as nx, vocab_service as vs  # noqa: E402

WEBP = b'RIFF\x1a\x00\x00\x00WEBPVP8L\x0d\x00\x00\x00/\x00\x00\x00\x10\x07\x10\x11\x11\x88\x88\xfe\x07\x00'
BOSS, PEEK = 'boss@example.com', 'peek@example.com'


class WordImageBase(unittest.TestCase):
    on = True

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        img = Path(self.tmp.name) / 'words-img'
        for size in vs.IMG_SIZES:
            (img / size).mkdir(parents=True)
            for w in ('apple', 'river', 'ghost'):  # ghost: a file on disk but not in the index
                (img / size / f'{w}.webp').write_bytes(WEBP)
        (img / 'index.tsv').write_text('# word\tversion\napple\tabc1234567\nriver\t0123abcdef\nBAD\tabc123\nx/y\tabc123\n', encoding='utf-8')
        for p in (patch.object(vs, 'WORD_IMG_DIR', img), patch.object(vs, 'images_on', lambda: self.on),
                  patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                  patch.dict(os.environ, {'FLOW_ADMIN_EMAILS': BOSS, 'FLOW_DATA_DIR': self.tmp.name})):
            p.start(); self.addCleanup(p.stop)
        vs._WI.update(mtime=None); self.addCleanup(lambda: vs._WI.update(mtime=None, index={}))
        app.init()
        self.c = app.db(); self.addCleanup(self.c.close)
        for n in ('learner', 'other'):
            self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()
        self.cid = nx.save_card(self.c, 1, {'text': 'apple'})[0]['card']['id']
        nx.save_card(self.c, 2, {'text': 'apple'})

    def card(self, uid=1, word='apple'):
        r = self.c.execute('SELECT * FROM next_cards WHERE user_id=? AND norm=?', (uid, word)).fetchone()
        return vs.card_out(r, rich=True, c=self.c)


class OnTheCardTests(WordImageBase):
    def test_a_listed_word_carries_its_picture_and_the_index_skips_bad_rows(self):
        self.assertEqual(self.card()['image'], {'w': 'apple', 'v': 'abc1234567', 'k': 'img'})
        self.assertEqual(set(vs.image_index()), {'apple', 'river'})  # BAD and x/y are not names
        r = self.c.execute('SELECT * FROM next_cards WHERE id=?', (self.cid,)).fetchone()
        self.assertEqual(vs.card_out(r, c=self.c)['image'], {'w': 'apple', 'v': 'abc1234567', 'k': 'img'})  # the list's rows too

    def test_a_word_not_in_the_index_or_a_card_with_a_meaning_of_its_own_has_none(self):
        nx.save_card(self.c, 1, {'text': 'banana'})
        self.assertIsNone(self.card(word='banana')['image'])
        self.c.execute("UPDATE next_cards SET meaning='（这篇里）苹果公司', source='reading' WHERE id=?", (self.cid,)); self.c.commit()
        self.assertIsNone(self.card()['image'])  # another sense: the picture was checked against the dictionary's
        self.c.execute("UPDATE next_cards SET source='book' WHERE id=?", (self.cid,)); self.c.commit()
        self.assertIsNotNone(self.card()['image'])  # a book card shows the dictionary's meaning whatever it saved

    def test_this_picture_is_not_right_hides_it_for_that_learner_and_put_back_shows_it(self):
        self.assertEqual(vs.flag_image(self.c, 1, {'w': 'apple', 'why': 'wrong', 'note': '  像梨\x00‮  '})[1], 200)
        self.assertIsNone(self.card(1)['image'])
        self.assertIsNotNone(self.card(2)['image'])  # the other learner still sees it
        self.assertEqual(vs.detail(self.c, 1, self.cid)[0]['image_marked'], {'w': 'apple', 'v': 'abc1234567', 'k': 'img'})
        self.assertEqual(self.c.execute('SELECT why, note FROM vocab_image_flags WHERE user_id=1').fetchone()[:], ('wrong', '像梨'))
        self.assertEqual(vs.unflag_image(self.c, 1, {'w': 'apple'})[1], 200)
        self.assertIsNotNone(self.card(1)['image'])
        self.assertIsNone(vs.detail(self.c, 1, self.cid)[0]['image_marked'])

    def test_an_unreadable_index_keeps_the_last_good_one(self):
        self.assertIn('apple', vs.image_index())
        f = vs.WORD_IMG_DIR / 'index.tsv'
        f.write_bytes(b'apple\tabc1234567\n\xff\xfe broken')
        os.utime(f, (time.time() + 5, time.time() + 5))
        self.assertIn('apple', vs.image_index())  # half-copied: the cards keep working
        self.assertIsNotNone(self.card()['image'])

    def test_a_dictionary_meaning_with_odd_spaces_still_counts(self):
        m = nx.dictionary()['apple']['meaning']
        self.c.execute("UPDATE next_cards SET meaning=?, source='reading' WHERE id=?", ('  ' + m.replace(' ', '  ') + ' ', self.cid)); self.c.commit()
        self.assertIsNotNone(self.card()['image'])

    def test_odd_marks_are_refused_and_a_day_has_a_cap(self):
        self.assertEqual(vs.flag_image(self.c, 1, {'w': 'apple', 'why': 'ugly'})[1], 400)
        self.assertEqual(vs.flag_image(self.c, 1, {'w': '../apple', 'why': 'wrong'})[1], 400)
        self.assertEqual(vs.flag_image(self.c, 1, {'w': 'banana', 'why': 'wrong'})[1], 404)
        now = time.time()
        self.c.executemany('INSERT INTO vocab_image_flags(user_id, norm, created) VALUES(1,?,?)', [(f'w{i}', now) for i in range(vs.IMG_FLAG_DAY)])
        self.c.commit()
        self.assertEqual(vs.flag_image(self.c, 1, {'w': 'apple', 'why': 'other'})[1], 429)
        self.assertEqual(vs.flag_image(self.c, 2, {'w': 'apple', 'why': 'other'})[1], 200)  # another learner's own count

    def test_the_routes_and_the_setting(self):
        self.assertEqual(vs.post(self.c, 1, '/api/next/vocab/image-flag', {'w': 'apple', 'why': 'unclear'})[1], 200)
        self.assertEqual(vs.post(self.c, 1, '/api/next/vocab/image-unflag', {'w': 'apple'})[1], 200)
        self.assertIn('pic', nx.PREFS)
        self.assertEqual(nx.PREFS['pic'], ('on', 'off'))


class SwitchTests(unittest.TestCase):
    def test_on_for_both_sites_and_the_server_env_can_turn_it_off(self):  # 语流 since r43 (the owner 12-09)
        for env, on in (({}, True), ({'FLOW_CHANNEL': 'beta'}, True), ({'FLOW_WORD_IMAGES': 'off'}, False),
                        ({'FLOW_CHANNEL': 'beta', 'FLOW_WORD_IMAGES': '0'}, False), ({'FLOW_WORD_IMAGES': 'on'}, True)):
            with patch.dict(os.environ, env, clear=False):
                for k in ('FLOW_CHANNEL', 'FLOW_WORD_IMAGES'):
                    if k not in env:
                        os.environ.pop(k, None)
                self.assertEqual(vs.images_on(), on, env)


class AnimTests(WordImageBase):
    """单词动画 (the 内测版): in the picture's place and before it, the same switch, 「这张图不合适」 and the console."""
    SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><style>.a{animation:s 3s infinite}'
           '@keyframes s{50%{opacity:.2}}@media (prefers-reduced-motion: reduce){*{animation:none !important}}</style>'
           '<rect class="a" width="200" height="200"/></svg>')

    def setUp(self):
        super().setUp()
        self.anim = {'apple': ('a1b2c3d4e5', self.SVG), 'leap': ('0f0f0f0f0f', self.SVG)}
        for p in (patch.object(vs, 'word_anim_index', lambda: self.anim), patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'})):
            p.start(); self.addCleanup(p.stop)

    def test_the_switch_beta_only_unless_the_server_says_and_off_with_pictures_off(self):
        for env, on in (({'FLOW_CHANNEL': 'beta'}, True), ({'FLOW_CHANNEL': ''}, False), ({'FLOW_WORD_ANIM': 'on'}, True),
                        ({'FLOW_CHANNEL': 'beta', 'FLOW_WORD_ANIM': 'off'}, False)):
            with patch.dict(os.environ, {'FLOW_CHANNEL': '', 'FLOW_WORD_ANIM': '', **env}):
                self.assertEqual(vs.anim_on(), on, env)
        self.on = False
        self.assertFalse(vs.anim_on())  # 单词插图 off: the animations too

    def test_an_animation_comes_before_the_picture_and_is_marked_like_one(self):
        self.assertEqual(self.card()['image'], {'w': 'apple', 'v': 'a1b2c3d4e5', 'k': 'anim', 'img_v': 'abc1234567'})
        nx.save_card(self.c, 1, {'text': 'leap'})
        self.assertEqual(self.card(word='leap')['image']['k'], 'anim')
        self.assertNotIn('img_v', self.card(word='leap')['image'])
        self.assertEqual(vs.flag_image(self.c, 1, {'w': 'leap', 'why': 'unclear'})[1], 200)
        self.assertIsNone(self.card(word='leap')['image'])
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):  # 语流: the picture as before, no animation served
            self.assertEqual(self.card()['image']['k'], 'img')
            self.assertIsNone(vs.word_anim_svg('apple'))
        self.assertTrue(vs.image_take_down(self.c, 'apple', 'test', 'boss'))
        self.assertIsNone(self.card()['image'])
        self.assertIsNone(vs.word_anim_svg('apple', self.c))

    def test_the_drawing_and_its_still_frame(self):
        self.assertEqual(vs.word_anim_svg('leap'), self.SVG)
        still = vs.word_anim_svg('leap', still=True)
        self.assertIn('*{animation:none !important}</style>', still)
        for bad in ('river', 'LEAP', '../x', None):
            self.assertIsNone(vs.word_anim_svg(bad))

    def test_the_real_file_is_plain_drawing_with_a_still_frame(self):
        words = json.loads((Path(__file__).resolve().parents[1] / 'corpus_data' / 'word-anim.json').read_text(encoding='utf-8'))['words']
        self.assertGreaterEqual(len(words), 100)
        for w, svg in words.items():
            self.assertRegex(w, r'^[a-z][a-z-]{0,39}$')
            self.assertTrue(svg.startswith('<svg') and 'prefers-reduced-motion' in svg, w)
            self.assertNotRegex(svg, r'(?i)<script|<foreignObject|<image|<animate|<set\b|\bon[a-z]+\s*=|href|url\(|@import', w)
        d = nx.dictionary()
        self.assertEqual([w for w in words if w not in d], [])


class OffTests(WordImageBase):
    on = False

    def test_off_nothing_shows_and_nothing_is_served(self):
        self.assertEqual(vs.flag_image(self.c, 1, {'w': 'apple', 'why': 'wrong'})[1], 404)  # nothing kept while off
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM vocab_image_flags').fetchone()[0], 0)
        self.assertIsNone(self.card()['image'])
        self.assertIsNone(vs.word_image_file('512', 'apple'))
        self.assertIsNone(vs.detail(self.c, 1, self.cid)[0]['image_marked'])


class ServedTests(WordImageBase):
    def setUp(self):
        super().setUp()
        app.SECURE = False
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.srv.shutdown(), self.srv.server_close()))

    def get(self, path):
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{self.srv.server_address[1]}{path}', timeout=10) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_a_listed_picture_is_served_with_its_label_and_kept_while_its_version_holds(self):
        st, h, body = self.get('/img/words/512/apple.webp?v=abc1234567')
        self.assertEqual((st, h['Content-Type'], body), (200, 'image/webp', WEBP))
        self.assertIn('immutable', h['Cache-Control'])
        aigc = json.loads(h['AIGC'])
        self.assertEqual((aigc['Label'], aigc['ProduceID']), ('1', 'flow-wordimg-apple'))
        self.assertEqual(self.get('/img/words/thumb/river.webp')[0], 200)
        self.assertNotIn('immutable', self.get('/img/words/thumb/river.webp')[1]['Cache-Control'])

    def test_nothing_else_is_served(self):
        for path in ('/img/words/512/ghost.webp', '/img/words/1024/apple.webp', '/img/words/512/Apple.webp',
                     '/img/words/512/..%2Fapple.webp', '/img/words/512/apple.png', '/img/words/512/apple', '/img/words/x/512/apple.webp'):
            self.assertEqual(self.get(path)[0], 404, path)

    def test_taken_down_is_not_shown_or_served_any_more(self):
        self.assertTrue(vs.image_take_down(self.c, 'apple', '画得不像', 'boss'))
        self.assertIsNone(self.card()['image'])
        self.assertEqual(self.get('/img/words/512/apple.webp')[0], 404)
        self.assertTrue(vs.image_put_back(self.c, 'apple'))
        self.assertEqual(self.get('/img/words/512/apple.webp')[0], 200)

    def test_a_mark_can_be_taken_back_after_the_picture_was_taken_down(self):
        vs.flag_image(self.c, 1, {'w': 'apple', 'why': 'wrong'})
        vs.image_take_down(self.c, 'apple', '画得不像', 'boss')
        self.assertEqual(vs.detail(self.c, 1, self.cid)[0]['image_marked']['w'], 'apple')  # 放回 still offered
        vs.unflag_image(self.c, 1, {'w': 'apple'})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM vocab_image_flags WHERE user_id=1').fetchone()[0], 0)


class AnimServedTests(ServedTests):
    def test_an_animation_is_served_as_a_locked_svg_on_the_beta_only(self):
        anim = {'leap': ('0f0f0f0f0f', AnimTests.SVG)}
        with patch.object(vs, 'word_anim_index', lambda: anim), patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
            st, h, body = self.get('/img/words-anim/leap.svg?v=0f0f0f0f0f')
            self.assertEqual(st, 200)
            self.assertEqual(h['Content-Type'], 'image/svg+xml; charset=utf-8')
            self.assertEqual(h['Content-Security-Policy'], "default-src 'none'; style-src 'unsafe-inline'")
            self.assertIn('immutable', h['Cache-Control'])
            self.assertEqual(body.decode(), AnimTests.SVG)
            self.assertIn(b'animation:none !important', self.get('/img/words-anim/leap.svg?v=0f0f0f0f0f&still=1')[2])
            for bad in ('/img/words-anim/river.svg', '/img/words-anim/leap.png', '/img/words-anim/x/leap.svg'):
                self.assertEqual(self.get(bad)[0], 404, bad)
        with patch.object(vs, 'word_anim_index', lambda: anim), patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            self.assertEqual(self.get('/img/words-anim/leap.svg')[0], 404)  # 语流: not yet


class ConsoleTests(WordImageBase):
    def setUp(self):
        super().setUp()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('third', 'h')); self.c.commit()
        for uid, w, why, note in ((1, 'apple', 'wrong', '像梨'), (2, 'apple', 'unclear', ''), (3, 'river', 'upsetting', '')):
            vs.flag_image(self.c, uid, {'w': w, 'why': why, 'note': note})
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

    def test_the_marks_most_learners_first_without_names_and_viewers_see_none(self):
        st, d = self.call('/word-images')
        self.assertEqual(st, 200, d)
        first = d['items'][0]
        self.assertEqual((first['norm'], first['users'], first['notes']), ('apple', 2, ['像梨']))
        self.assertEqual(first['why_label'], {'画的不是这个词': 1, '看不出画的是什么': 1})
        text = json.dumps(d, ensure_ascii=False)
        for leak in ('user_id', 'username', 'learner', 'other', 'third'):
            self.assertNotIn(leak, text)
        self.assertEqual(self.call('/word-images', who=PEEK)[0], 403)
        self.assertEqual(self.call('/word-images/take-down', {'w': 'apple', 'why': 'x'}, who=PEEK)[0], 403)

    def test_take_down_for_everyone_and_put_back_both_logged(self):
        nx.save_card(self.c, 3, {'text': 'apple'})  # learner 3 never marked apple
        self.assertIsNotNone(self.card(3)['image'])
        self.assertEqual(self.call('/word-images/take-down', {'w': 'apple', 'why': ''})[0], 400)  # a reason is needed
        self.assertEqual(self.call('/word-images/take-down', {'w': 'apple', 'why': '画成了梨'})[0], 200)
        self.assertEqual(self.call('/word-images/take-down', {'w': 'apple', 'why': '再来'})[0], 409)
        self.assertIsNone(self.card(3)['image'])
        self.assertTrue(self.call('/word-images')[1]['items'][0]['hidden'])
        self.assertEqual(self.call('/word-images/put-back', {'w': 'apple'})[0], 200)
        self.assertEqual(self.call('/word-images/put-back', {'w': 'apple'})[0], 409)
        self.assertIsNotNone(self.card(3)['image'])
        acts = [r[0] for r in self.c.execute("SELECT action FROM flow_admin_log WHERE action LIKE 'image-%' ORDER BY id")]
        self.assertEqual(acts, ['image-down', 'image-up'])

    def test_the_lookup_reports_page_opens_over_http(self):  # it was missing from the handler's list (#687's page)
        self.assertEqual(self.call('/lookup-flagged')[0], 200)


class PhraseNameTests(WordImageBase):
    """词组的配图 (A0 12-09): a picture goes by one name everywhere — lower case, a space or a slash a hyphen, an
    apostrophe dropped — in index.tsv and the files (B7's 11th set), the URL the page asks for, a learner's mark and the
    console's takedown; a phrase card (2 to 6 words) shows its picture as a word card does."""
    A0 = {'account for': 'account-for', 'his/her': 'his-her', "o'clock": 'oclock', 'per capita': 'per-capita'}

    def add_picture(self, name):
        img = vs.WORD_IMG_DIR
        for size in vs.IMG_SIZES:
            (img / size / f'{name}.webp').write_bytes(WEBP)
        with open(img / 'index.tsv', 'a', encoding='utf-8') as f:
            f.write(f'{name}\t5555aaaa55\n')
        vs._WI.update(mtime=None)

    def test_the_rule(self):
        for text, name in {**self.A0, "o''clock": 'oclock', 'O’Clock': 'oclock', 'Ice Cream': 'ice-cream', 'ice-cream': 'ice-cream',
                           'and/or': 'and-or', 'apple': 'apple', '': ''}.items():
            self.assertEqual(vs.pic_name(text), name, text)
            self.assertEqual(vs.pic_name(name), name)  # a name stays itself
        self.assertEqual(vs.pic_name(nx._norm('his/her')), 'his-her')  # a card's norm (his her) gives the same name

    def test_the_page_uses_the_same_rule(self):
        if not shutil.which('node'):
            self.skipTest('no node')
        import subprocess
        js = (Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next' / '50-words.js').read_text(encoding='utf-8')
        line = next(x for x in js.splitlines() if x.strip().startswith('const picFile = '))
        cases = [*self.A0, "o''clock", 'O’Clock', 'Ice Cream', 'ice-cream', 'and/or', 'apple', "y''all", 'In Spite Of']
        prog = line + f'\nconsole.log(JSON.stringify({json.dumps(cases)}.map(picFile)));'
        got = json.loads(subprocess.run(['node', '-e', prog], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got, [vs.pic_name(x) for x in cases])
        self.assertIn('encodeURIComponent(picFile(p.w))', js)  # both URLs: the picture's and the animation's
        self.assertEqual(js.count('encodeURIComponent(picFile(p.w))'), 2)
        self.assertIn("const picOf = c => c && (c.kind === 'word' || c.kind === 'phrase') && c.image;", js)
        self.assertNotIn("c.kind === 'word' && c.image", js)  # every picture place goes through picOf
        walk = (Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next' / '27-walk.js').read_text(encoding='utf-8')
        self.assertIn('p = picOf(c) && picOn() ? c.image : null', walk)

    def test_every_dictionary_entry_gets_a_name_the_server_takes_and_only_ice_cream_shares_one(self):
        names = {}
        for k in nx.dictionary():
            n = vs.pic_name(k)
            self.assertTrue(vs.IMG_NAME.fullmatch(n), (k, n))
            names.setdefault(n, []).append(k)
        # a phrase and a hyphenated word that are one thing share one picture; any other pair would need B7 to tell
        # them apart before drawing either
        self.assertEqual({n: sorted(ks) for n, ks in names.items() if len(ks) > 1}, {'ice-cream': ['ice cream', 'ice-cream']})
        for text, name in self.A0.items():
            self.assertEqual(vs.pic_entry(name), next(k for k in nx.dictionary() if vs.pic_name(k) == name), text)

    def test_a_phrase_card_shows_its_picture_and_is_marked_and_taken_down_by_its_name(self):
        self.add_picture('account-for')
        cid = nx.save_card(self.c, 1, {'text': 'account for'})[0]['card']['id']
        r = self.c.execute('SELECT * FROM next_cards WHERE id=?', (cid,)).fetchone()
        self.assertEqual((r['kind'], r['norm']), ('phrase', 'account for'))
        self.c.execute("UPDATE next_cards SET meaning=? WHERE id=?", (nx.dictionary()['account for']['meaning'], cid)); self.c.commit()
        self.assertEqual(self.card(word='account for')['image'], {'w': 'account-for', 'v': '5555aaaa55', 'k': 'img'})
        self.assertIsNotNone(vs.word_image_file('512', 'account-for', self.c))
        self.assertIsNone(vs.word_image_file('512', 'account for', self.c))  # the URL carries the name, nothing else
        # 这张图不合适 with the name the page has (and with the phrase as typed: the same row), 放回 the same
        self.assertEqual(vs.flag_image(self.c, 1, {'w': 'account-for', 'why': 'wrong'})[1], 200)
        self.assertEqual(vs.flag_image(self.c, 1, {'w': 'Account for', 'why': 'unclear'})[1], 200)
        self.assertEqual([r[0] for r in self.c.execute('SELECT norm FROM vocab_image_flags WHERE user_id=1')], ['account-for'])
        self.assertIsNone(self.card(word='account for')['image'])
        self.assertEqual(vs.detail(self.c, 1, cid)[0]['image_marked'], {'w': 'account-for', 'v': '5555aaaa55', 'k': 'img'})
        self.assertEqual(vs.lookup_more(self.c, 1, 'account for').get('image_marked'), {'w': 'account-for', 'v': '5555aaaa55', 'k': 'img'})
        self.assertEqual(vs.unflag_image(self.c, 1, {'w': 'account-for'})[1], 200)
        self.assertEqual(self.card(word='account for')['image']['w'], 'account-for')
        # 查词 shows it too; the console's list names the phrase's meaning; a takedown hides it for everyone
        self.assertEqual(vs.lookup_more(self.c, 2, 'account for')['image'], {'w': 'account-for', 'v': '5555aaaa55', 'k': 'img'})
        vs.flag_image(self.c, 2, {'w': 'account-for', 'why': 'wrong'})
        item = next(x for x in vs.image_reports(self.c) if x['norm'] == 'account-for')
        self.assertEqual(item['meaning'], nx.dictionary()['account for']['meaning'][:80])
        self.assertEqual(flow_admin.word_images_post(self.c, '/word-images/take-down', {'w': 'account for', 'why': '画错了'}, {'email': BOSS, 'role': 'admin'}, BOSS)[1], 200)
        self.assertIsNone(self.card(word='account for')['image'])
        self.assertIsNone(vs.word_image_file('512', 'account-for', self.c))

    def test_a_card_that_only_folds_onto_another_name_shows_nothing(self):
        # the names a card looks up come from what learners type too (review 12-09): an imported she'll is not shell,
        # carry on is not carry-on, it's is not its — none shows that picture or offers 放回 for its mark
        for n in ('shell', 'carry-on', 'take-out', 'well', 'its'):
            self.add_picture(n)
        vs.import_words(self.c, 1, {'text': "she'll\ncarry on\ntake out\nwe'll\nit's\nshell"})
        for norm in ("she'll", 'carry on', 'take out', "we'll", "it's"):
            self.assertIsNone(self.card(word=norm)['image'], norm)
        self.assertEqual(self.card(word='shell')['image']['w'], 'shell')  # the word itself keeps it
        vs.flag_image(self.c, 1, {'w': 'shell', 'why': 'wrong'})
        cid = self.c.execute("SELECT id FROM next_cards WHERE user_id=1 AND norm=?", ("she'll",)).fetchone()[0]
        self.assertIsNone(vs.detail(self.c, 1, cid)[0]['image_marked'])
        self.assertIsNotNone(vs.image_marked(self.c, 1, 'shell'))

    def test_an_imported_phrase_keeps_its_own_meaning_so_no_picture_until_it_is_the_dictionarys(self):
        self.add_picture('account-for')
        vs.import_words(self.c, 1, {'text': 'account for'})
        r = self.c.execute("SELECT * FROM next_cards WHERE user_id=1 AND norm='account for'").fetchone()
        self.assertEqual((r['kind'], r['source']), ('phrase', 'import'))
        out = self.card(word='account for')
        self.assertIsNone(out['image'], out['meaning'])  # the card does not show the dictionary's meaning
        self.c.execute('UPDATE next_cards SET meaning=? WHERE id=?', (nx.dictionary()['account for']['meaning'], r['id'])); self.c.commit()
        self.assertEqual(self.card(word='account for')['image']['w'], 'account-for')

    def test_entries_spelled_another_way_find_their_picture(self):
        # his/her saved is 'his her'; o'clock saved is o'clock while the dictionary has o''clock: both are that entry
        for n in ('his-her', 'oclock'):
            self.add_picture(n)
        for text, key, name in (('his/her', 'his/her', 'his-her'), ("o'clock", "o''clock", 'oclock')):
            cid = nx.save_card(self.c, 1, {'text': text})[0]['card']['id']
            self.c.execute('UPDATE next_cards SET meaning=? WHERE id=?', (nx.dictionary()[key]['meaning'], cid)); self.c.commit()
            norm = self.c.execute('SELECT norm FROM next_cards WHERE id=?', (cid,)).fetchone()[0]
            self.assertEqual(vs.pic_entry_of(norm), key, text)
            self.assertEqual(self.card(word=norm)['image']['w'], name, text)

    def test_a_sentence_card_never_shows_one(self):
        self.add_picture('i-like-it-very-much-indeed-today')
        nx.save_card(self.c, 1, {'text': 'I like it very much indeed today'})
        r = self.c.execute("SELECT * FROM next_cards WHERE user_id=1 AND kind='sentence'").fetchone()
        self.assertIsNotNone(r)
        self.assertNotIn('image', vs.card_out(r, rich=True, c=self.c))


class NudgeTests(unittest.TestCase):
    """关了单词插图的学员答错一个有图的词: one small line on the back (a learner's idea), at most weekly, never after 不再提示."""
    SRC = Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next'

    def test_the_line_is_shown_only_when_it_should_be(self):
        words = (self.SRC / '50-words.js').read_text(encoding='utf-8')
        body = words[words.index('function picNudgeHTML'):words.index('function bindPic')]
        self.assertIn("if (!missed || !picOf(c) || !picHere() || picOn()) return '';", body)
        self.assertIn('PIC_NUDGE.off', body); self.assertIn('Date.now() - at < PIC_NUDGE.gap', body)
        self.assertIn('gap: 7 * 864e5', words)  # a week
        self.assertIn('setPic(true)', words[words.index('function bindPic'):])
        review = (self.SRC / '60-review.js').read_text(encoding='utf-8')
        self.assertEqual(review.count('picHTML(c) || picNudgeHTML(c, wrongHere)') + review.count('const pic = picHTML(c); return `${wordHTML()}${pic || picNudgeHTML(c, wrongHere)}'), 2)  # 简洁 and 详细
        self.assertIn("wrongHere = how === 'forgot';", review); self.assertIn("const r = spellRating(got, want), ok = r === 'good'", review); self.assertIn("wrongHere = !ok;", review)  # a spelling not right (hard since 12-15) still offers it

    def test_its_words_have_english(self):
        en = (self.SRC / '01-en-words.js').read_text(encoding='utf-8')
        for zh in ('单词记不住？试试打开单词插图', '不再提示', '已打开单词插图'):
            self.assertIn(f"'{zh}':", en)


class SpeedTests(unittest.TestCase):
    """图片和动画提速 (A0 12-09): fetched ahead in the review, small first then big, kept by the home-screen app."""
    SRC = Path(__file__).resolve().parents[1] / 'public'

    def test_the_review_fetches_the_next_cards_ahead_but_not_on_a_saving_or_2g_line(self):
        words = (self.SRC / 'src' / 'next' / '50-words.js').read_text(encoding='utf-8')
        review = (self.SRC / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8')
        self.assertIn('picWarm(items.slice(i, i + 6))', review)
        warm = words[words.index('function picWarm'):]
        self.assertIn('if (!picOn() || PRELOAD.frugal()) return;', warm[:200])  # 省流量, 2G, the iOS app saving power

    def test_the_card_shows_the_small_one_under_the_big_one_until_it_comes(self):
        words = (self.SRC / 'src' / 'next' / '50-words.js').read_text(encoding='utf-8')
        html = words[words.index('function picHTML'):words.index('const TILE_TONE')]
        self.assertLess(html.index("picSrc(p, 'thumb')"), html.index("picSrc(p, '512')"))  # the small one underneath
        self.assertIn('alt="${esc(p.k', html)  # the big one keeps its description
        css = (self.SRC / 'src' / 'next' / '99-word-card.css').read_text(encoding='utf-8')
        self.assertIn('.wpic-box{display:grid;width:100%;aspect-ratio:1/1', css)  # its place kept: nothing moves
        self.assertIn('.wpic-hi.wait{opacity:0}', css)

    def test_the_service_worker_keeps_versioned_pictures_and_animations_only(self):
        sw = (self.SRC / 'sw.js').read_text(encoding='utf-8')
        self.assertIn("/^\\/img\\/words(-anim)?\\//.test(url.pathname) && url.searchParams.get('v')", sw)
        self.assertIn('k !== WORDIMG)', sw)  # kept over a new release
        self.assertIn('trim(cache, WORDIMG_MAX)', sw)



class ListTileTests(WordImageBase):
    """单词总览的小方块 (the owner 12-09, 方案 A): every list row ends in the same square; roots come later."""
    def test_a_card_carries_its_checked_roots_and_none_without(self):
        self.assertEqual(vs.tile_roots('perspective'), ['per', 'spect'])  # the real file
        self.assertEqual(vs.tile_roots('nonexistentword'), [])
        r = self.c.execute('SELECT * FROM next_cards WHERE id=?', (self.cid,)).fetchone()
        with patch.object(vs, 'tile_roots', lambda norm: []):
            self.assertNotIn('tile_roots', vs.card_out(r, c=self.c))
        with patch.object(vs, 'tile_roots', lambda norm: ['ap', 'ple']):
            self.assertEqual(vs.card_out(r, c=self.c)['tile_roots'], ['ap', 'ple'])

    def test_the_roots_file_holds_only_what_the_square_shows(self):
        words = json.loads((Path(__file__).resolve().parents[1] / 'corpus_data' / 'word-tile-roots.json').read_text(encoding='utf-8'))['words']
        self.assertGreater(len(words), 5000)
        for w, parts in words.items():
            self.assertRegex(w, r'^[a-z][a-z-]{0,39}$')
            self.assertTrue(1 <= len(parts) <= 2 and all(re.fullmatch(r'[a-z]{1,7}', p) for p in parts), (w, parts))

    def test_every_row_gets_a_square_of_one_size(self):
        js = (Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next' / '50-words.js').read_text(encoding='utf-8')
        tile = js[js.index('function rowTile'):js.index('function picHTML') if js.index('function picHTML') > js.index('function rowTile') else None]
        self.assertIn("const th = mistakes ? '' : rowTile(c);", js)
        self.assertIn('<i class="wplay"', tile)  # an animation's still frame carries the play mark
        self.assertIn('c.tile_roots', tile)
        self.assertIn('t.outerHTML = rowTile(c)', js)  # 这张图不合适 and its undo swap the square, the row keeps its shape
        css = (Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next' / '99-word-card.css').read_text(encoding='utf-8')
        self.assertIn('.wthumb{position:relative;flex:none;width:44px;height:44px', css)
        for tone in ('.wtx-n{background:var(--green-soft)', '.wtx-v{background:var(--amber-soft)', '.wtx-o{background:var(--sunk)'):
            self.assertIn(tone, css)


if __name__ == '__main__':
    unittest.main()
