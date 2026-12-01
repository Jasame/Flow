"""备考专四的练习内容（B4，2026-12-01）：corpus_data/tem4.json 的听写段落，corpus_data/wordgroups.json 的「每 20 个词一篇短文」。
Counts come from the files, never hard-coded. A group's words must be exactly that group of vocab_service.book_words()
(B2: a dictionary or word-list change that shifts the groups shows up here, not as a text pointing at the wrong words)."""
import json, re, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import next_service as nx, topic_guard as tg, vocab_service as vs

DATA = Path(__file__).resolve().parents[1] / 'corpus_data'
WORD = re.compile(r"[A-Za-z]+(?:['-][A-Za-z]+)*")


class Tem4DictationTests(unittest.TestCase):
    def setUp(self):
        self.paras = json.loads((DATA / 'tem4.json').read_text(encoding='utf-8'))['dictation']

    def test_ids_and_levels(self):
        ids = [p['id'] for p in self.paras]
        self.assertTrue(ids)
        self.assertTrue(all(p['ai'] == 'AI 辅助编写' for p in self.paras))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(re.fullmatch(r'tem4-dict-\d{2}', i) for i in ids))
        self.assertEqual({p['level'] for p in self.paras}, {'B1', 'B2'})
        self.assertTrue(all(p['title'] and p['title_en'] for p in self.paras))

    def test_sense_groups_make_the_text(self):
        for p in self.paras:
            self.assertEqual(' '.join(p['chunks']), p['text'], p['id'])
            self.assertTrue(all(c and c == c.strip() for c in p['chunks']), p['id'])
            self.assertEqual(p['words'], len(WORD.findall(p['text'])), p['id'])
            self.assertTrue(60 <= p['words'] <= 90, (p['id'], p['words']))
            self.assertLessEqual(max(len(WORD.findall(c)) for c in p['chunks']), 8, p['id'])  # one group is written from memory

    def test_no_news_or_politics(self):
        for p in self.paras:
            self.assertEqual(tg.hits({'title': p['title'], 'title_en': p['title_en'], 'body': p['text']}), [], p['id'])


class WordGroupTextTests(unittest.TestCase):
    def setUp(self):
        self.books = json.loads((DATA / 'wordgroups.json').read_text(encoding='utf-8'))['books']

    def test_words_are_exactly_the_books_group(self):
        book_words = vs.book_words()
        self.assertTrue(self.books)
        for book, texts in self.books.items():
            self.assertIn(book, book_words)
            self.assertTrue(texts, book)
            words = [w for _, w in book_words[book]]
            for t in texts:
                self.assertEqual((t['id'], t['book']), (f"wg-{book}-{t['group']}", book))
                self.assertGreaterEqual(t['group'], 1, t['id'])
                self.assertEqual(len(t['words']), 20, t['id'])  # a group past the end of the book would slice short
                self.assertEqual(t['words'], words[20 * (t['group'] - 1):20 * t['group']], t['id'])

    def test_every_word_is_used_or_its_absence_explained(self):
        for texts in self.books.values():
            for t in texts:
                seen = set()
                for tok in WORD.findall(t['body']):
                    seen.add(tok.lower())
                    seen.update(nx.lemma_candidates(tok))
                self.assertLessEqual(set(t['left_out']), set(t['words']), t['id'])
                self.assertLessEqual(len(t['left_out']), 4, t['id'])
                for w in t['words']:
                    if w in t['left_out']:
                        self.assertTrue(t['left_out'][w].strip(), (t['id'], w))
                    else:
                        self.assertIn(w, seen, (t['id'], w))

    def test_length_label_and_topics(self):
        for texts in self.books.values():
            self.assertEqual(len({t['id'] for t in texts}), len(texts))
            for t in texts:
                n = len(WORD.findall(t['body']))
                self.assertTrue(150 <= n <= 200, (t['id'], n))
                self.assertEqual(t['ai'], 'AI 辅助编写')
                self.assertIn(t['level'], ('B1', 'B2'))
                self.assertEqual(tg.hits({'title': t['title'], 'title_en': t['title_en'], 'body': t['body']}), [], t['id'])


if __name__ == '__main__':
    unittest.main()
