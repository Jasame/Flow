"""The exam tags on a word card's 详细 front (A2.md 5.6, 0039): the page shows the first three, so the learner's own exam
goes first — the plan's exam book, else the exam in the profile — and a word of 专四 / 专八 (not ECDICT tags) gets the
tag from the book itself."""
import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, vocab_service as vs  # noqa: E402


class GoalTagTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 't.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h'))
        self.c.commit()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def due(self, *words):
        for w in words:
            cid = nx.save_card(self.c, 1, {'text': w})[0]['card']['id']
            self.c.execute('UPDATE next_cards SET due=0 WHERE id=?', (cid,))
        self.c.commit()

    def tags(self, word):
        return next(it['tags'] for it in vs.queue(self.c, 1, limit=200)['items'] if it['text'] == word)

    def test_the_plans_exam_comes_first(self):
        self.assertEqual(nx.dictionary()['dairy']['tags'][:3], ['cet4', 'cet6', 'ky'])  # 雅思 fifth: not on the front
        self.due('dairy')
        self.assertEqual(vs.save_plan(self.c, 1, {'book': 'ielts', 'daily_new': 1})[1], 200)
        self.assertEqual(self.tags('dairy'), ['ielts', 'cet4', 'cet6', 'ky', 'toefl'])

    def test_without_an_exam_book_the_profile_exam_comes_first(self):
        self.due('dairy')
        self.assertEqual(vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 1})[1], 200)
        self.assertEqual(self.tags('dairy'), nx.dictionary()['dairy']['tags'])  # no exam: as the dictionary has them
        self.assertEqual(nx.save_profile(self.c, 1, {'level': 'B1'})[1], 200)  # the profile row 考试冲刺 keeps its exam in
        self.c.execute("UPDATE next_profiles SET exam='cet6' WHERE user_id=1"); self.c.commit()
        self.assertEqual(self.tags('dairy')[:2], ['cet6', 'cet4'])

    def test_a_word_of_tem4_gets_the_tag_from_the_book(self):
        inbook = {w for _, w in vs.book_words()['tem4']}
        word = next(w for w in ('dairy', 'abandon', 'ability', 'absorb') if w in inbook)
        other = next(w for w, e in nx.dictionary().items() if e.get('tags') and w.isalpha() and w.islower() and w not in inbook)
        self.due(word, other)
        self.assertEqual(vs.save_plan(self.c, 1, {'book': 'tem4', 'daily_new': 1})[1], 200)
        self.assertEqual(self.tags(word)[0], 'tem4')
        self.assertNotIn('tem4', self.tags(other))


if __name__ == '__main__':
    unittest.main()
