"""词根 · 搭配 · 反义词 on the back of a word card (B7's checked word-extras, the 内测版; A0 12-09): corpus_data/word-more.tsv
holds only checked parts, one line per word; vocab_service.word_more reads one line on demand, only on the 内测版
(FLOW_WORD_MORE turns it on or off); a rich card carries it as 'more'; the page puts B7's roots where the dictionary's
were and the collocations and antonyms after the examples, more of it on 简洁 for a word without a picture."""
import json
import os, re, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, vocab_service as vs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TSV = ROOT / 'corpus_data' / 'word-more.tsv'


class FileTests(unittest.TestCase):
    def test_one_sorted_line_per_word_with_only_what_the_card_shows(self):
        words = []
        for line in TSV.read_text(encoding='utf-8').splitlines():
            w, _, js = line.partition('\t')
            self.assertRegex(w, r'^[a-z][a-z-]{0,39}$')
            e = json.loads(js)
            self.assertTrue(e and set(e) <= {'r', 'rs', 'rc', 'c', 'a'}, (w, e))
            for k, n in (('r', 2), ('rc', 2), ('c', 4), ('a', 2)):
                for x in e.get(k, []):
                    self.assertTrue(len(x) == n and all(isinstance(y, str) and '\t' not in y and '\n' not in y for y in x) and x[0], (w, k, x))
            words.append(w)
        self.assertEqual(words, sorted(set(words)))
        self.assertGreater(len(words), 15000)


class ServeTests(unittest.TestCase):
    def setUp(self):
        vs._MORE.clear(); self.addCleanup(vs._MORE.clear)

    def test_the_beta_reads_one_word_and_the_main_site_nothing(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta', 'FLOW_WORD_MORE': ''}):
            m = vs.word_more('inspector')
            self.assertEqual([r['part'] for r in m['roots']], ['in-', 'spect', '-or'])
            self.assertTrue(m['story'] and m['cognates'] and m['colloc'])
            self.assertEqual(set(m['colloc'][0]), {'en', 'zh', 'ex', 'ex_zh'})
            for bad in ('nonexistentword', '', 'Inspector', '../etc', None, 3):
                self.assertIsNone(vs.word_more(bad))
            with patch.dict(os.environ, {'FLOW_WORD_MORE': 'off'}):
                self.assertIsNone(vs.word_more('inspector'))
        with patch.dict(os.environ, {'FLOW_CHANNEL': '', 'FLOW_WORD_MORE': ''}):
            self.assertIsNone(vs.word_more('inspector'))
            with patch.dict(os.environ, {'FLOW_WORD_MORE': 'on'}):
                self.assertTrue(vs.word_more('inspector'))

    def test_a_new_file_in_its_place_is_read_again(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}), \
                patch.object(vs, '__file__', str(Path(d) / 'vocab_service.py')):
            f = Path(d) / 'corpus_data' / 'word-more.tsv'; f.parent.mkdir()
            f.write_text('apple\t{"a":[["pear","梨"]]}\nbanana\t{"a":[["kiwi","猕猴桃"]]}\n', encoding='utf-8')
            self.assertEqual(vs.word_more('banana')['ant'], [{'en': 'kiwi', 'zh': '猕猴桃'}])
            f.write_text('banana\t{"a":[["plum","李子"]]}\n', encoding='utf-8')
            os.utime(f, ns=(1, 1))
            self.assertEqual(vs.word_more('banana')['ant'], [{'en': 'plum', 'zh': '李子'}])
            self.assertIsNone(vs.word_more('apple'))

    def test_a_missing_file_is_nothing_not_an_error(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}), patch.object(vs, '__file__', '/nonexistent/vocab_service.py'):
            self.assertIsNone(vs.word_more('inspector'))


class CardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        for p in (patch.object(app, 'DB', Path(self.tmp.name) / 'a.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                  patch.dict(os.environ, {'FLOW_DATA_DIR': self.tmp.name})):
            p.start(); self.addCleanup(p.stop)
        app.init()
        self.c = app.db(); self.addCleanup(self.c.close)
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h')); self.c.commit()
        nx.save_card(self.c, 1, {'text': 'apple'})

    def card(self, rich=True):
        return vs.card_out(self.c.execute('SELECT * FROM next_cards WHERE user_id=1').fetchone(), rich=rich, c=self.c)

    def test_a_rich_card_carries_it_and_a_list_row_does_not(self):
        m = {'ant': [{'en': 'pear', 'zh': '梨'}]}
        with patch.object(vs, 'word_more', lambda norm: m if norm == 'apple' else None):
            self.assertEqual(self.card()['more'], m)
            self.assertNotIn('more', self.card(rich=False))
        with patch.object(vs, 'word_more', lambda norm: None):
            self.assertNotIn('more', self.card())


class PageTests(unittest.TestCase):
    words = (ROOT / 'public' / 'src' / 'next' / '50-words.js').read_text(encoding='utf-8')
    review = (ROOT / 'public' / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8')
    css = (ROOT / 'public' / 'src' / 'next' / '99-word-card.css').read_text(encoding='utf-8')

    def test_roots_where_the_dictionarys_were_and_the_rest_after_the_examples(self):
        self.assertIn('if (!rs.length) return rootsHTML(c);', self.words)  # no B7 roots: the dictionary's as before
        self.assertIn('${wordRootsHTML(c, true)}', self.words)  # the word's details
        self.assertIn('${moreHTML(c, 3, true)}<div id="xtraSlot">', self.words)
        self.assertNotIn('${rootsHTML(c)}', self.review)
        self.assertIn('${wordRootsHTML(c, !pic)}', self.review)  # 简洁: the whole of the roots when there is no picture
        self.assertIn("${pic ? '' : moreHTML(c, 2, false, true)}", self.review)  # and two collocations, nothing folded
        self.assertIn('${moreHTML(c, 3, true)}${extrasHTML(c)}', self.review)  # 详细

    def test_the_nightly_collocations_win_and_everything_is_escaped(self):
        f = self.words[self.words.index('function wordRootsHTML'):self.words.index('function rootsHTML')]
        self.assertIn("const own = !simple && ((c && c.extras) || []).some(x => x.kind === 'colloc');", f)  # 简洁 has no extrasHTML
        self.assertIn("root.querySelector('.xtra-wrap:not(.wmore)')", self.words)  # the last 「这条不对」 takes the nightly block away, not this one
        for field in re.findall(r'\$\{([a-z]+\.(?:part|zh|en|ex|ex_zh|story))\}', f):
            self.fail('not escaped: ' + field)
        self.assertNotIn('style=', f)

    def test_two_blocks_a_side_column_can_take(self):
        for sel in ('.wroots{', '.wmore .wm-ex{', '.wmore .wm-ant{'):
            self.assertIn(sel, self.css)
        self.assertIn('class="xtra-wrap wmore"', self.words)


if __name__ == '__main__':
    unittest.main()
