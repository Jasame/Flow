"""More grammar questions (B4 and G1, 2026-12-15): corpus_data/grammar-questions.json, grammar_bank.install_more and
tools/grammar_guess.py."""
import collections, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / 'tools'))
import app, grammar_bank as GB, grammar_guess as G

DATA = json.loads(GB.MORE.read_text(encoding='utf-8'))
FORM_ONLY = ('agreement-', 'det-', 'prep-')  # points with no two meanings to compare: context questions instead


class Questions(unittest.TestCase):
    def points(self):
        return [p for b in DATA['batches'] for p in b['points']]

    def test_ten_a_point_in_the_agreed_mix(self):
        seen = collections.Counter(p['node'] for p in self.points())
        self.assertEqual(set(seen.values()), {1})
        for p in self.points():
            with self.subTest(p['node']):
                form = p['node'].startswith(FORM_ONLY)
                self.assertEqual(collections.Counter(q['kind'] for q in p['questions']),
                                 {'gap': 6, 'context': 4} if form else {'gap': 6, 'context': 2, 'meaning': 2})
                self.assertEqual(collections.Counter(q['band'] for q in p['questions']), {'low': 2, 'level': 6, 'high': 2})
                self.assertGreaterEqual(len({q['use'] for q in p['questions']}), 3)

    def test_each_question_is_whole(self):
        for p in self.points():
            for q in p['questions']:
                with self.subTest(q['prompt']):
                    options = [q['answer']] + [w['text'] for w in q['wrong']]
                    self.assertEqual(len({o.lower() for o in options}), 4)
                    self.assertTrue(q['explanation'] and all(w['why'] for w in q['wrong']))
                    if q['kind'] != 'meaning':
                        self.assertIn('____', q['prompt'])
                    self.assertLessEqual(len(q['prompt']), 170)  # one screen on the smallest phone


class Installed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'g.db')
        self.p.start()
        app.init()
        self.c = app.db()

    def tearDown(self):
        self.c.close()
        self.p.stop()
        self.tmp.cleanup()

    def test_twenty_on_a_written_point_ten_on_the_others(self):
        new = G.new_questions()
        every = G.all_questions(self.c)
        self.assertEqual(len(every), 44)
        self.assertEqual({n: len(q) for n, q in every.items()}, {n: 20 if n in new else 10 for n in every})
        # the point's page says how many it draws from
        import next_service as nx
        for n in (next(iter(new)), next(n for n in every if n not in new)):
            self.assertEqual(nx.node(self.c, None, n)[0]['bank'], len(every[n]))
        prompts = [(n, p) for n, p in self.c.execute("SELECT node, prompt FROM questions WHERE node IS NOT NULL")]
        self.assertEqual(len(prompts), len(set(prompts)))

    def test_each_batch_once(self):
        rows = lambda: [tuple(r) for r in self.c.execute('SELECT id, prompt, options, answer FROM questions ORDER BY id')]
        before = rows()
        app.init()
        GB.install_more(self.c)
        self.assertEqual(rows(), before)
        # once is once: a question taken out later is not brought back at the next start
        done = {r[0] for r in self.c.execute("SELECT version FROM migrations WHERE version LIKE 'grammar-more-%'")}
        self.assertEqual(done & {f"grammar-more-{b['batch']}" for b in DATA['batches']}, {f'grammar-more-{i}' for i in (1, 2, 3, 4)})
        for b in DATA['batches']:
            self.c.execute('DELETE FROM questions WHERE prompt=?', (b['points'][0]['questions'][0]['prompt'],))
        self.c.commit()
        fewer = rows()
        self.assertEqual(len(fewer), len(before) - 4)
        GB.install_more(self.c)
        self.assertEqual(rows(), fewer)

    def test_a_later_batch_leaves_the_first_alone(self):
        rows = lambda: [tuple(r) for r in self.c.execute('SELECT id, prompt, options, answer FROM questions ORDER BY id')]
        before = rows()
        q = {'prompt': 'A new one ____.', 'answer': 'a', 'wrong': [{'text': t, 'why': 'x'} for t in 'bcd'], 'explanation': 'x'}
        path = Path(self.tmp.name) / 'more.json'
        path.write_text(json.dumps({'batches': DATA['batches'] + [{'batch': 99, 'points': [{'node': 'tense-past', 'questions': [q]}]}]}), encoding='utf-8')
        with patch.object(GB, 'MORE', path):
            GB.install_more(self.c)
        after = rows()
        self.assertEqual(after[:-1], before)
        self.assertEqual(json.loads(after[-1][2])[after[-1][3]], 'a')

    def test_installers_that_run_again_change_nothing(self):
        rows = lambda: [tuple(r) for r in self.c.execute('SELECT * FROM questions ORDER BY id')]
        before = rows()
        self.c.execute("DELETE FROM migrations WHERE version LIKE 'grammar-%'")
        self.c.commit()
        app.init()
        self.assertEqual(rows(), before)

    def marks(self):
        return {(r[0], r[1]): r[2] for r in self.c.execute('SELECT node, prompt, contrast FROM questions WHERE node IS NOT NULL')}

    def test_contrast_is_on_both_sides_of_each_marked_point_and_nowhere_else(self):
        want = {p['node']: {q['prompt'] for q in p['questions'] if q.get('contrast')} for b in DATA['batches'] for p in b['points']}
        nodes = DATA['contrast']['nodes']
        self.assertEqual(len(nodes), 13)
        marks = self.marks()
        for node, prompts in DATA['contrast']['first_ten'].items():
            for prompt in prompts:
                self.assertIn((node, prompt), marks)  # a mark that finds no question would be lost without a word
        for node in {n for n, _ in marks}:
            got = {p: v for (n, p), v in marks.items() if n == node}
            if node in nodes:
                ones = want[node] | set(DATA['contrast']['first_ten'].get(node, []))
                self.assertEqual({p for p, v in got.items() if v == 1}, ones, node)
                self.assertEqual({p for p, v in got.items() if v == 0}, set(got) - ones, node)
                self.assertGreaterEqual(len(ones), 3, node)
                self.assertGreaterEqual(len(got) - len(ones), 3, node)
            else:
                self.assertEqual(set(got.values()), {None}, node)

    def test_a_database_in_use_ends_the_same(self):
        rows = lambda: [tuple(r) for r in self.c.execute('SELECT id, node, prompt, options, answer, explanation, difficulty, contrast FROM questions ORDER BY id')]
        fresh = rows()
        # back to the database before this file: ten a point, no column
        new = [q['prompt'] for b in DATA['batches'] for p in b['points'] for q in p['questions']]
        self.c.execute('DELETE FROM questions WHERE prompt IN (%s)' % ','.join('?' * len(new)), new)
        self.c.execute("DELETE FROM migrations WHERE version LIKE 'grammar-more-%'")
        self.c.execute('ALTER TABLE questions DROP COLUMN contrast')
        self.assertEqual(self.c.execute('SELECT count(*) FROM questions').fetchone()[0], len(fresh) - len(new))
        self.c.commit()
        app.init()
        self.assertEqual(rows(), fresh)

    def test_the_right_option_is_the_stored_answer(self):
        for b in DATA['batches']:
            for p in b['points']:
                for q in p['questions']:
                    r = self.c.execute('SELECT options, answer FROM questions WHERE node=? AND prompt=?', (p['node'], q['prompt'])).fetchone()
                    self.assertEqual(json.loads(r['options'])[r['answer']], q['answer'], q['prompt'])

    def test_no_single_word_passes_a_point(self):
        """agreement-head had "is" right in 7.5 of 10, enough to be shown as mastered (G1)."""
        every = G.all_questions(self.c)
        for node, qs in G.new_questions().items():
            with self.subTest(node):
                self.assertLessEqual(G.one_word(qs)[0], G.NEW_MOST)
                self.assertLessEqual(G.one_word(every[node])[0], G.ALL_MOST)

    def test_length_gives_nothing_away(self):
        qs = [q for v in G.new_questions().values() for q in v]
        for way, share in G.by_length(qs).items():
            self.assertLessEqual(share, G.limit(len(qs)), way)


class TheCheck(unittest.TestCase):
    def test_one_word(self):
        four = lambda a, *o: (a, [a, *o])
        self.assertEqual(G.one_word([four('is', 'are', 'was', 'were')] * 3 + [four('has', 'have', 'had', 'x')]), (3.25, 'is'))
        self.assertEqual(G.one_word([four('is', 'are', 'was', 'were'), four('are', 'is', 'was', 'were')])[0], 1)

    def test_by_length(self):
        got = G.by_length([('abcd', ['abcd', 'a', 'bb', 'cc'])] * 2 + [('a', ['a', 'b', 'cc', 'dd'])])
        self.assertAlmostEqual(got['longest'], 2 / 3)
        self.assertAlmostEqual(got['shortest'], 1 / 6)


if __name__ == '__main__':
    unittest.main()
