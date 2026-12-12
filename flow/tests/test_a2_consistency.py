"""Regression checks for historical learning labels, question rollback and error totals."""
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import migration_35, ops_errors, state_service


class ConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row

    def test_history_distinguishes_one_question_from_two(self):
        def event(i, item, correct=1, assisted=0, when=None):
            return dict(id=i, source=str(i), item=item, kind='choice', context=item, created=when or i,
                        correct=correct, assisted=assisted, evaluator='rule', details='{}')

        def project(*rows):
            return state_service.project('grammar', rows)

        a, again, b = event(1, 'a'), event(2, 'a'), event(3, 'b')
        wrong = event(4, 'c', correct=0)
        self.assertIsNone(project(wrong)['history_best'])
        single = project(a, wrong)
        self.assertEqual(single['history_best'], '独立完成一次')
        self.assertNotIn('不同的题', single['label'])
        self.assertEqual(project(a, again, event(3, 'b', assisted=1))['history_best'], '独立完成一次')
        self.assertEqual(project(a, b, wrong)['history_best'], '独立完成')
        self.assertEqual(project(a, event(2, 'a', when=86401))['history_best'], '延迟记得')
        self.assertEqual(project(a, event(2, 'b', when=86401))['history_best'], '迁移已有证据')

    def test_revert_only_audited_questions_still_matching_migration(self):
        c = self.c
        c.executescript('''CREATE TABLE questions(id INTEGER PRIMARY KEY,prompt TEXT,node TEXT);
            CREATE TABLE content_audit(id INTEGER PRIMARY KEY,actor INTEGER,action TEXT,question_id INTEGER,created REAL);''')
        prompt, old, new = migration_35.RELABEL[0]
        c.executemany('INSERT INTO questions VALUES(?,?,?)',
                      [(1, prompt, new), (2, prompt, new), (3, prompt, 'edited'), (4, 'edited', new)])
        c.executemany('INSERT INTO content_audit(actor,action,question_id) VALUES(NULL,?,?)',
                      [('relabel:' + old + '->' + new, i) for i in (1, 3, 4)])
        migration_35.rollback_labels(c)
        self.assertEqual([r[0] for r in c.execute('SELECT node FROM questions ORDER BY id')], [old, new, 'edited', new])
        c.execute('UPDATE questions SET node=? WHERE id=1', (new,))
        migration_35.rollback_labels(c)
        self.assertEqual(c.execute('SELECT node FROM questions WHERE id=1').fetchone()[0], new)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM content_audit WHERE action LIKE 'rollback:%'").fetchone()[0], 1)

    def test_total_counts_every_signature_but_displays_only_fifty(self):
        ops_errors.schema(self.c)
        rows = [(100 + i, str(i)) for i in range(51)] + [(151, '50'), (200 - 7 * 86400, 'old')]
        self.c.executemany("INSERT INTO server_errors(created,sig,method,path,kind,message,trace) VALUES(?,?,'GET','/','x','','')", rows)
        with patch.object(ops_errors.time, 'time', return_value=200):
            report = ops_errors.recent(self.c)
        self.assertEqual((report['total'], report['last_24h'], len(report['groups'])), (52, 52, 50))
        self.assertEqual(report['groups'][0]['count'], 2)
