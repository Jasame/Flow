"""备考专四的练习内容（B4，2026-12-01）：corpus_data/tem4.json 的听写段落和语音小课，corpus_data/wordgroups.json 的「每 20 个词一篇短文」。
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



class PronLessonTests(unittest.TestCase):
    """语音小课：每节一条规律、6 条示范、3 句跟读、3 道听辨题；答案的位置不全一样；不碰新闻时政，也不说成考试原题。"""
    def setUp(self):
        self.lessons = json.loads((DATA / 'tem4.json').read_text(encoding='utf-8'))['pron_lessons']

    def test_shape(self):
        self.assertTrue(self.lessons)
        ids = [l['id'] for l in self.lessons]
        self.assertEqual(len(ids), len(set(ids)))
        for l in self.lessons:
            self.assertTrue(re.fullmatch(r'pron-[a-z]+-\d', l['id']), l['id'])
            self.assertTrue(l['group'] and l['title'] and l['rule'] and l['tip'], l['id'])
            self.assertEqual(l['ai'], 'AI 辅助编写')
            self.assertEqual((len(l['demos']), len(l['shadow']), len(l['quiz'])), (6, 3, 3), l['id'])
            self.assertTrue(all(WORD.search(s) for s in l['shadow']), l['id'])
            self.assertTrue(all(WORD.search(d['text']) and d['mark'] for d in l['demos']), l['id'])
            for q in l['quiz']:
                self.assertTrue(WORD.search(q['audio']) and q['prompt'], l['id'])
                self.assertTrue(len(q['options']) >= 2 and 0 <= q['answer'] < len(q['options']), l['id'])
                self.assertEqual(len(set(q['options'])), len(q['options']), l['id'])
                if q['prompt'].startswith('听录音，选出你听到的'):  # the key is the recording itself
                    self.assertEqual(q['options'][q['answer']].rstrip('.?!'), q['audio'].rstrip('.?!'), l['id'])
                if q['prompt'] == '听录音，你听到了几个词？':
                    self.assertEqual(q['options'][q['answer']], f"{len(WORD.findall(q['audio']))} 个", l['id'])
            self.assertGreater(len({q['answer'] for q in l['quiz']}), 1, l['id'])  # the right answer is not always in one place

    def test_every_line_has_a_recording_id(self):
        clips = json.loads((DATA / 'tem4.json').read_text(encoding='utf-8'))['pron_clips']
        self.assertTrue(clips['voices'] and set(clips['voices']) <= set(nx.VOICES))
        ids = clips['ids']
        self.assertEqual(len(set(ids.values())), len(ids))
        self.assertTrue(all(nx.NARRATION_ID.fullmatch(i) and i.startswith('tem4-pron-') for i in ids.values()))  # served by /audio/<voice>/<id>
        for l in self.lessons:
            for text in [d['text'] for d in l['demos']] + l['shadow'] + [q['audio'] for q in l['quiz']]:
                self.assertIn(text, ids, l['id'])

    def test_wording_and_topics(self):
        for l in self.lessons:
            text = json.dumps(l, ensure_ascii=False)
            for bad in ('官方', '真题', '保过', '原题', '考题'):
                self.assertNotIn(bad, text, l['id'])
            body = ' '.join([d['text'] for d in l['demos']] + l['shadow'] + [q['audio'] for q in l['quiz']])
            notes = ' '.join(d['note'] for d in l['demos'])
            self.assertEqual(tg.hits({'title': l['title'], 'summary_zh': l['rule'] + l['tip'] + notes, 'body': body,
                                      'questions': l['quiz']}), [], l['id'])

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
