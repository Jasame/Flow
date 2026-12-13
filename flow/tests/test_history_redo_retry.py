"""History redo replay over temporary SQLite, without a model or external service."""
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import account_data
import ai_quota
import app
import history_service as hs
import next_service as nx


class RedoRetry(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        db = patch.object(app, 'DB', self.root / 'history.sqlite')
        db.start()
        self.addCleanup(db.stop)
        app.init()
        self.c = app.db()
        self.addCleanup(self.c.close)
        self.c.executemany('INSERT INTO users(username,password) VALUES(?,?)', [('a', 'h'), ('b', 'h')])
        result = json.dumps({'type': 'cet', 'text': 'Synthetic text', 'fixes': [
            {'from': 'He go', 'to': 'He goes'}, {'from': 'She run', 'to': 'She runs'}]})
        for job, uid in [(1, 1), (10, 1), (11, 2)]:
            self.c.execute("INSERT INTO lab_jobs(id,user_id,request_id,kind,pack,skill,status,result,created) "
                           "VALUES(?,?,?,'next-writing','write-cet','writing','complete',?,?)",
                           (job, uid, 'request-%d' % job, result, time.time()))
        self.c.commit()
        self.body = dict(id='j1', i=0, how='write', ok=False, operation_id='redo-private-attempt')

    def post(self, body, uid=1, c=None):
        return nx.post(c or self.c, uid, '/api/next/history/redo', body)

    def state(self):
        return tuple(self.c.execute("SELECT ok,created FROM next_redo WHERE user_id=1 AND job=1 AND i=0 AND how='write'").fetchone())

    def test_late_replay_does_not_replace_new_answer(self):
        self.assertEqual(self.post(self.body), ({'ok': True}, 200))
        self.assertEqual(self.post(dict(self.body, operation_id='new', ok=True))[1], 200)
        latest = self.state()
        self.assertEqual(latest[0], 1)
        self.assertEqual(self.post(self.body), ({'ok': True}, 200))
        self.assertEqual(self.state(), latest)

    def receipts(self):
        return list(map(tuple, self.c.execute("SELECT user_id,operation_id,fingerprint,outcome "
                                              "FROM next_review_operations ORDER BY user_id,operation_id")))

    def test_same_operation_scope_and_payload(self):
        for op in (None, True, 1, '', 'x/y', 'x' * 129):
            self.assertEqual(self.post(dict(self.body, operation_id=op))[1], 400)
        self.assertEqual(self.post(self.body, uid=2)[1], 404)
        self.assertEqual(self.receipts(), [])
        for body, uid in [(self.body, 1), (dict(self.body, i=1), 1), (dict(self.body, how='say'), 1),
                          (dict(self.body, id='j10'), 1), (dict(self.body, id='j11'), 2)]:
            self.assertEqual(self.post(body, uid)[1], 200)
        alias = dict(self.body, rid='request-1')
        del alias['id']
        self.assertEqual(self.post(alias)[1], 200)
        self.assertEqual(self.post(dict(alias, ok=True))[1], 409)
        self.assertEqual(self.state()[0], 0)
        self.assertEqual(len(self.receipts()), 5)
        for _, key, fingerprint, outcome in self.receipts():
            self.assertRegex(key, r'^redo/[0-9]+/[0-9a-f]{64}$')
            self.assertRegex(fingerprint, r'^[0-9a-f]{64}$')
            self.assertIsNone(outcome)

    def test_legacy_and_resay(self):
        legacy = dict(id='j1', i=0, how='write', ok=True)
        self.assertEqual(self.post(legacy)[1], 200)
        self.assertEqual(self.post(dict(legacy, ok=False))[1], 200)
        self.assertEqual(self.state()[0], 0)
        self.assertEqual(self.receipts(), [])
        heard = dict(self.body, how='say', ok=None)
        self.assertEqual(self.post(heard)[1], 200)
        hs._note_redo(self.c, 1, 1, 0, 'say', True)  # a later assessment
        self.c.commit()
        self.assertEqual(self.post(heard)[1], 200)
        self.assertEqual(self.c.execute("SELECT ok FROM next_redo WHERE how='say'").fetchone()[0], 1)

    def test_cleanup(self):
        self.c.execute("INSERT INTO next_review_operations VALUES(1,'relisten/other','hash',NULL)")
        for job, uid in [(1, 1), (10, 1), (11, 2)]:
            self.assertEqual(self.post(dict(self.body, id='j%d' % job), uid)[1], 200)
        self.assertEqual(hs.delete(self.c, 1, dict(id='j1', mistakes=False))[1], 200)
        self.assertEqual(self.post(self.body)[1], 404)
        self.assertEqual([r[1].split('/')[:2] for r in self.receipts()],
                         [['redo', '10'], ['relisten', 'other'], ['redo', '11']])
        self.assertEqual(hs.delete_all(self.c, 1, dict(mistakes=False))[1], 200)
        self.assertEqual([r[0] for r in self.receipts()], [1, 2])
        account_data.forget(self.c, 2, self.root)
        self.assertEqual(self.receipts(), [(1, 'relisten/other', 'hash', None)])

    def test_prune_without_foreign_keys(self):
        self.assertEqual(self.post(self.body)[1], 200)
        self.c.execute('UPDATE lab_jobs SET created=created-200*86400 WHERE id=1')
        self.c.commit()
        self.c.execute('PRAGMA foreign_keys=OFF')
        ai_quota.prune(self.c)
        self.assertEqual(self.receipts(), [])

    def test_deleted_record_cannot_acquire_a_receipt(self):
        lookup = hs._redo_items

        def remove_after_lookup(c, uid, rid):
            found = lookup(c, uid, rid)
            with closing(app.db()) as other:
                self.assertEqual(hs.delete(other, uid, dict(id=rid, mistakes=False))[1], 200)
            return found

        with patch.object(hs, '_redo_items', side_effect=remove_after_lookup):
            self.assertEqual(self.post(self.body)[1], 404)
        self.assertEqual(self.receipts(), [])

    def test_failed_score_rolls_back_receipt(self):
        hs._redo_table(self.c)
        self.c.execute("CREATE TEMP TRIGGER fail BEFORE INSERT ON next_redo BEGIN SELECT RAISE(ABORT,'test'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.post(self.body)
        self.assertEqual(self.receipts(), [])
        self.c.execute('DROP TRIGGER fail')
        self.assertEqual(self.post(self.body)[1], 200)
        self.assertEqual(self.state()[0], 0)

    def test_concurrent_duplicate_writes_only_once(self):
        hs._redo_table(self.c)
        self.c.executescript("""
          CREATE TABLE writes(v);
          CREATE TRIGGER added AFTER INSERT ON next_redo BEGIN INSERT INTO writes VALUES(1); END;
          CREATE TRIGGER changed AFTER UPDATE ON next_redo BEGIN INSERT INTO writes VALUES(2); END;
        """)
        barrier = Barrier(2)

        def attempt():
            with closing(app.db()) as c:
                barrier.wait(timeout=5)
                return self.post(self.body, c=c)[1]

        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(attempt) for _ in range(2)]
            self.assertEqual([job.result() for job in jobs], [200, 200])
        self.assertEqual([r[0] for r in self.c.execute('SELECT v FROM writes')], [1])
        self.assertEqual(len(self.receipts()), 1)


if __name__ == '__main__':
    unittest.main()
