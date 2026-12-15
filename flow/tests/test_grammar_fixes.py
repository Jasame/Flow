"""Grammar questions that had two right answers (grammar_bank.FIXES; B4 and G1, 2026-12-15)."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app, grammar_bank as GB


class Fixes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'g.db')
        self.p.start()
        with patch.object(GB, 'fix_questions', lambda c: None):  # the database as it was
            app.init()
        self.c = app.db()

    def tearDown(self):
        self.c.close()
        self.p.stop()
        self.tmp.cleanup()

    def rows(self):
        return {r['id']: dict(r) for r in self.c.execute('SELECT * FROM questions')}

    def test_only_what_was_agreed_changes(self):
        before = self.rows()
        GB.fix_questions(self.c)
        after = self.rows()
        self.assertEqual(before.keys(), after.keys())
        changed = {i: (before[i], after[i]) for i in before if before[i] != after[i]}
        self.assertEqual(len(changed), 16)
        self.assertEqual(sum(a['explanation'] != b['explanation'] for b, a in changed.values()), 2)
        self.assertEqual(sum(a['prompt'] != b['prompt'] for b, a in changed.values()), 3)
        for b, a in changed.values():
            old, new = json.loads(b['options']), json.loads(a['options'])
            self.assertEqual(a['answer'], b['answer'])
            self.assertEqual(old[b['answer']], new[a['answer']])  # the right answer and its place stay
            self.assertEqual(len(set(new)), 4)
            self.assertLessEqual(sum(x != y for x, y in zip(old, new)), 1)
            self.assertIn('____', a['prompt'])

    def test_every_fix_finds_its_question(self):
        for node, prompt, swap, _, _ in GB.FIXES:
            r = self.c.execute('SELECT options FROM questions WHERE node=? AND prompt=?', (node, prompt)).fetchall()
            self.assertEqual(len(r), 1, prompt)
            self.assertTrue(set(swap) <= set(json.loads(r[0]['options'])), prompt)

    def test_once(self):
        GB.fix_questions(self.c)
        self.c.commit()
        one = self.rows()
        app.init()
        GB.fix_questions(self.c)
        self.assertEqual(self.rows(), one)
        # once is once: a question edited later (the console can) is not changed back at the next start
        self.assertTrue(self.c.execute("SELECT 1 FROM migrations WHERE version='grammar-fix-1'").fetchone())
        node, prompt, swap, new, _ = next(f for f in GB.FIXES if f[2])
        self.c.execute('UPDATE questions SET options=? WHERE node=? AND prompt=?', (json.dumps(list(swap) + ['x', 'y', 'z']), node, new or prompt))
        self.c.commit()
        edited = self.rows()
        self.assertNotEqual(edited, one)
        GB.fix_questions(self.c)
        self.assertEqual(self.rows(), edited)

    def test_installers_that_run_again_change_nothing(self):
        """Without its list of finished migrations a database gets every installer again (test_migration)."""
        GB.fix_questions(self.c)
        self.c.commit()
        one = self.rows()
        self.c.execute("DELETE FROM migrations WHERE version LIKE 'grammar-%'")
        self.c.commit()
        app.init()
        self.assertEqual(self.rows(), one)


if __name__ == '__main__':
    unittest.main()
