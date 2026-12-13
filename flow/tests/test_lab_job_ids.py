"""A saved j-number must not point at a future practice after deletion."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import history_service as hs
import lab_service as lab


class LabJobIds(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = patch.object(app, 'DB', Path(tmp.name) / 'jobs.sqlite')
        db.start()
        self.addCleanup(db.stop)
        self.connect()

    def connect(self):
        self.c = app.db()
        self.addCleanup(self.c.close)

    def legacy(self):
        self.c.executescript("""
          CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT UNIQUE NOT NULL,password TEXT NOT NULL,admin INTEGER DEFAULT 0);
          CREATE TABLE lab_jobs(id INTEGER PRIMARY KEY,user_id INTEGER REFERENCES users(id),request_id TEXT,
            kind TEXT,pack TEXT,skill TEXT,fingerprint TEXT,status TEXT,result TEXT DEFAULT '',error TEXT DEFAULT '',
            created REAL,updated REAL,UNIQUE(user_id,request_id));
          INSERT INTO lab_jobs(id,request_id) VALUES(11,'earlier');
        """)

    def initialize(self):
        app.init()
        with self.c:
            self.c.execute("INSERT INTO users(username,password) VALUES('synthetic','h')")

    def high(self):
        return self.c.execute('SELECT high FROM lab_job_sequence').fetchone()[0]

    def job(self, name):
        return self.c.execute('SELECT id FROM lab_jobs WHERE user_id=1 AND request_id=?', (name,)).fetchone()[0]

    def test_existing_table_old_writer_and_restart(self):
        self.legacy()
        self.c.executescript("""
          CREATE TABLE children(job INTEGER REFERENCES lab_jobs(id) ON DELETE CASCADE);
          INSERT INTO children VALUES(11);
          CREATE TABLE removed(job INTEGER);
          CREATE TRIGGER cleanup AFTER DELETE ON lab_jobs BEGIN INSERT INTO removed VALUES(OLD.id); END;
        """)
        root = self.c.execute("SELECT rootpage FROM sqlite_master WHERE name='lab_jobs'").fetchone()[0]
        self.initialize()
        self.assertEqual(self.high(), 1_000_000_000_000)
        self.assertEqual(self.c.execute("SELECT rootpage FROM sqlite_master WHERE name='lab_jobs'").fetchone()[0], root)
        self.assertEqual(self.c.execute('SELECT job FROM children').fetchone()[0], 11)
        self.assertEqual(self.c.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.c.execute('DELETE FROM lab_jobs')
        self.c.commit()
        self.assertEqual(self.c.execute('SELECT count(*) FROM children').fetchone()[0], 0)
        self.assertEqual(self.c.execute('SELECT job FROM removed').fetchone()[0], 11)
        self.c.close()
        self.connect()
        # Old run_job locates the row by request ID after inserting without an ID.
        self.c.execute("INSERT INTO lab_jobs(user_id,request_id) VALUES(1,'old-writer')")
        self.assertEqual(self.job('old-writer'), 1_000_000_000_001)
        self.c.execute('DELETE FROM lab_jobs')
        self.c.commit()
        with self.c, patch.object(lab, 'all_materials', return_value=[]):
            lab.schema(self.c)
        self.assertEqual(self.high(), 1_000_000_000_001)
        self.c.execute("INSERT INTO lab_jobs(id,user_id,request_id) VALUES(11,1,'direct')")
        self.assertEqual(self.job('direct'), 1_000_000_000_002)
        self.c.rollback()
        self.assertEqual(self.high(), 1_000_000_000_001)

    def test_new_database_delete_highest_then_empty(self):
        self.initialize()
        for i in range(1, 4):
            with self.c:
                name = 'job-%d' % i
                cur = self.c.execute('INSERT INTO lab_jobs(user_id,request_id) VALUES(1,?)', (name,))
                self.assertEqual((cur.lastrowid, self.job(name), self.high()), (i, i, i))
                if i == 2:
                    self.c.execute('DELETE FROM lab_jobs WHERE id=2')
        self.c.execute('DELETE FROM lab_jobs')
        self.c.commit()
        self.c.close()
        self.connect()
        self.assertEqual(self.c.execute('INSERT INTO lab_jobs DEFAULT VALUES').lastrowid, 4)

    def test_existing_database_production_writer_and_replay(self):
        self.legacy()
        self.initialize()
        self.c.execute('DELETE FROM lab_jobs')
        self.c.commit()
        seen = []

        def invoke():
            seen.append(self.c.execute('SELECT last_insert_rowid()').fetchone()[0])
            return '{"ok":true}', 'stop'

        with patch.object(lab, 'ai_enabled', return_value=True), patch.object(lab, 'reserve_with_day', return_value=(None, None)), \
                patch.object(lab, 'remaining', return_value=None):
            for replay in (False, True):
                result, code = lab.run_job(self.c, 1, 'job-after-deletion', 'test', '', '', {}, invoke, dict, mark_replay=True)
                self.assertEqual((code, result.get('replayed', False)), (200, replay))
        self.assertEqual(seen, [1_000_000_000_001])
        self.assertEqual((self.high(), self.job('job-after-deletion')), (1_000_000_000_001, 1_000_000_000_001))
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.execute("INSERT INTO lab_jobs(user_id,request_id) VALUES(1,'job-after-deletion')")
        self.assertEqual(self.high(), 1_000_000_000_001)

    def test_deletion_before_upgrade_with_empty_legacy_table(self):
        self.legacy()
        self.c.executescript('DELETE FROM lab_jobs;')
        self.initialize()
        self.c.execute("INSERT INTO lab_jobs(user_id,request_id) VALUES(1,'replacement')")
        self.assertEqual(self.job('replacement'), 1_000_000_000_001)
        for op in ({}, {'operation_id': 'old'}):
            data = dict(id='j1', i=0, how='write', ok=False, **op)
            self.assertEqual(hs.redo(self.c, 1, data)[1], 404)

    def test_old_queue_cannot_grade_a_replacement(self):
        self.legacy()
        self.initialize()

        def practice(name):
            data = json.dumps({'type': 'cet', 'text': name, 'fixes': [{'from': 'a', 'to': name}]})
            with self.c:
                self.c.execute("INSERT INTO lab_jobs(user_id,request_id,kind,pack,skill,status,result,created) "
                               "VALUES(1,?,'next-writing','write-cet','writing','complete',?,1)", (name, data))
            return 'j%d' % self.job(name)

        old = dict(id=practice('first'), i=0, how='write', ok=False, operation_id='old')
        self.assertEqual(hs.redo(self.c, 1, old)[1], 200)
        self.assertEqual(hs.delete(self.c, 1, dict(id=old['id'], mistakes=False))[1], 200)
        new = dict(old, id=practice('replacement'), ok=True, operation_id='fresh')
        self.assertEqual(hs.redo(self.c, 1, old)[1], 404)
        self.assertEqual(self.c.execute('SELECT count(*) FROM next_review_operations').fetchone()[0], 0)
        self.assertEqual(hs.redo(self.c, 1, new)[1], 200)
        for replay in (old, {k: v for k, v in old.items() if k != 'operation_id'}):
            self.assertEqual(hs.redo(self.c, 1, replay)[1], 404)
        self.assertEqual(self.c.execute('SELECT ok FROM next_redo').fetchone()[0], 1)
        self.assertEqual(self.c.execute('SELECT count(*) FROM next_review_operations').fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
