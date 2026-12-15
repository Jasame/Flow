"""db_seed: the copies tests work on are what app.init() builds, and each is the test's own."""
import os, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

import app
import db_seed


def contents(path):
    """Every table and index, and every table's row count and first column (times and tokens differ per build)."""
    c = sqlite3.connect(path)
    try:
        schema = sorted(c.execute('SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL').fetchall())
        rows = {n: sorted(repr(r[0]) for r in c.execute(f'SELECT * FROM "{n}"')) for t, n, _ in schema if t == 'table'}
        return schema, rows
    finally:
        c.close()


def users(path):
    c = sqlite3.connect(path)
    try:
        return [r[0] for r in c.execute('SELECT username FROM users')]
    finally:
        c.close()


class SeedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        saved = dict(db_seed._templates); db_seed._templates.clear()
        self.addCleanup(lambda: (db_seed._templates.clear(), db_seed._templates.update(saved)))

    def build(self, name, how=db_seed.init):
        with patch.object(app, 'DB', self.dir / name), patch.object(app, 'DATA', self.dir):
            how()
        return self.dir / name

    def test_a_copy_holds_what_a_build_from_scratch_holds(self):
        first, copy, scratch = self.build('a.db'), self.build('b.db'), self.build('c.db', app.init)
        self.assertEqual(len(db_seed._templates), 1)
        self.assertEqual(contents(copy), contents(scratch))
        self.assertEqual(contents(first), contents(scratch))
        c = sqlite3.connect(copy)
        self.assertEqual(c.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
        c.close()

    def test_writing_in_one_copy_changes_neither_the_template_nor_another(self):
        first, second = self.build('a.db'), self.build('b.db')
        template = next(iter(db_seed._templates.values()))
        for path in (first, second):
            c = sqlite3.connect(path)
            c.execute('INSERT INTO users(username,password) VALUES(?,?)', (path.stem, 'h')); c.commit(); c.close()
        self.assertEqual((users(first), users(second), users(template)), (['a'], ['b'], []))
        self.assertEqual(users(self.build('c.db')), [])

    def test_another_environment_has_a_template_of_its_own(self):
        self.build('a.db')
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta' if os.getenv('FLOW_CHANNEL') != 'beta' else ''}):
            self.build('b.db')
        self.build('c.db')
        self.assertEqual(len(db_seed._templates), 2)

    def test_a_patched_clock_and_an_existing_database_are_built_by_app_init(self):
        with patch('time.time', return_value=1_800_000_000.0):
            self.build('a.db')
        self.assertEqual(db_seed._templates, {})
        self.build('b.db')
        with patch.object(app, 'init', wraps=app.init) as real:
            self.build('b.db')
        real.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
