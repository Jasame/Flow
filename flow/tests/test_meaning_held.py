"""释义核对: dictionary meanings not checked yet are not shown (next_service.meanings_held, corpus_data/meaning-unverified.txt)."""
import random, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, exam_service, listen_words as lw, next_service as nx, vocab_service as vs, word_lookup as wl

ROOT = Path(__file__).resolve().parents[1]
WORD = 'abandon'


class Held(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = Path(self.dir.name) / 'held.txt'
        self.p = patch.object(nx, 'HELD_FILE', self.file); self.p.start()
        nx._HELD['stamp'] = None
        self.hold(WORD)

    def tearDown(self):
        self.p.stop(); nx._HELD['stamp'] = None; lw._POOL.clear(); self.dir.cleanup()

    def hold(self, *words):
        self.file.write_text('# comment\n' + ''.join(w + '\n' for w in words), encoding='utf-8')
        nx._HELD['stamp'] = None


class FileTests(Held):
    def test_shipped_file_holds_nothing_until_the_check_has_run_or_lists_dictionary_words(self):
        words = [x.strip() for x in (ROOT / 'corpus_data' / 'meaning-unverified.txt').read_text(encoding='utf-8').splitlines()
                 if x.strip() and not x.startswith('#')]
        d = nx.dictionary()
        self.assertEqual([w for w in words if w not in d], [])

    def test_missing_or_changed_file(self):
        self.assertTrue(nx.meaning_held(WORD)); self.assertTrue(nx.meaning_held(' Abandon '))
        self.hold('ability'); self.assertFalse(nx.meaning_held(WORD)); self.assertTrue(nx.meaning_held('ability'))
        self.file.unlink(); self.assertEqual(nx.meanings_held(), frozenset())

    def test_held_copy_only_for_the_dictionarys_own_text(self):
        m = nx.dictionary()[WORD]['meaning']
        self.assertTrue(nx.held_copy(WORD, m)); self.assertTrue(nx.held_copy(WORD, m[:20]))
        self.assertFalse(nx.held_copy(WORD, '我自己写的意思')); self.assertFalse(nx.held_copy('ability', nx.dictionary()['ability']['meaning']))


class ServeTests(Held):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.db = patch.object(app, 'DB', Path(self.tmp.name) / 'v.db'); self.db.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h')); self.c.commit()

    def tearDown(self):
        self.c.close(); self.db.stop(); self.tmp.cleanup(); super().tearDown()

    def card(self, word, source, meaning):
        self.c.execute('DELETE FROM next_cards WHERE norm=?', (word,))
        cid = self.c.execute('INSERT INTO next_cards(user_id,text,norm,meaning,context,pack,kind,created,due,source) VALUES(1,?,?,?,?,?,?,?,?,?)',
                             (word, word, meaning, '', '', 'word', time.time(), time.time(), source)).lastrowid
        return self.c.execute('SELECT * FROM next_cards WHERE id=?', (cid,)).fetchone()

    def test_cards_hide_the_dictionary_text_but_not_the_learners_own(self):
        m = nx.dictionary()[WORD]['meaning']
        for src in ('book', 'saved'):
            out = vs.card_out(self.card(WORD, src, m), c=self.c)
            self.assertEqual((out['meaning'], out.get('meaning_held')), ('', True), src)
            self.assertNotIn('image', out)
        own = vs.card_out(self.card(WORD, 'saved', '放弃这件事'), c=self.c)
        self.assertEqual(own['meaning'], '放弃这件事'); self.assertNotIn('meaning_held', own)
        other = vs.card_out(self.card('ability', 'book', ''), c=self.c)
        self.assertTrue(other['meaning']); self.assertNotIn('meaning_held', other)

    def test_lookup_routes(self):
        out, code = nx.get(self.c, 1, '/api/next/lookup', {'w': [WORD]}) if hasattr(nx, 'get') else (None, None)
        if out is not None:
            self.assertEqual((out['entry']['meaning'], out['entry']['meaning_held']), ('', True))
        f = wl.find(self.c, 1, {'q': WORD})[0]
        self.assertEqual((f['entry']['meaning'], f['entry'].get('meaning_held')), ('', True))
        self.assertEqual(wl.brief(nx.dictionary()[WORD]), '')
        zh = nx.dictionary()[WORD]['meaning'].split('；')[0].split('. ')[-1].split(',')[0].strip()
        self.assertNotIn(WORD, [w['word'] for w in wl.by_meaning(zh)])

    def test_no_gloss_and_no_quiz_use(self):
        self.assertIsNone(nx.above_level(WORD, 0))
        self.assertNotIn(WORD, [r[1] for r in lw._pool()])
        self.hold(); lw._POOL.clear()
        self.assertIn(WORD, [r[1] for r in lw._pool()])


class PageTests(unittest.TestCase):
    def test_label_drawn_outside_data_zh_and_in_the_english_table(self):
        src = ROOT / 'public' / 'src' / 'next'
        words, review = (src / '50-words.js').read_text(), (src / '60-review.js').read_text()
        self.assertIn('function heldHTML', words); self.assertIn("|| c.meaning_held ? '' : ' data-zh'", words)
        self.assertEqual(review.count('heldHTML(c)'), 2)
        self.assertIn('e.meaning_held', (src / '30-lookup.js').read_text()); self.assertIn('e.meaning_held', (src / '51-lookup.js').read_text())
        self.assertIn("'释义核对中': 'Meaning being checked'", (src / '01-en-words.js').read_text())

    def test_file_is_shipped(self):
        self.assertIn('corpus_data/meaning-unverified.txt', (ROOT / 'upgrade.sh').read_text())
        self.assertIn('flow/corpus_data/meaning-unverified.txt', (ROOT.parent / 'tools' / 'release-files.txt').read_text())


if __name__ == '__main__':
    unittest.main()
