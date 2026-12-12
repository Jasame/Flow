"""Lost responses and offline replay through the relisten POST route, using only temporary SQLite."""
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import next_service as nx
import relisten_service as rl
import vocab_service as vs

PATH = '/api/next/relisten'
BODY = dict(operation_id='relisten-lost', pack='private-material', understood=2)


class RelistenRetry(unittest.TestCase):
    def connect(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        return c

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'retry.sqlite'
        self.c = self.connect()
        self.addCleanup(self.c.close)
        self.c.executescript("""
            CREATE TABLE users(id INTEGER PRIMARY KEY);
            INSERT INTO users VALUES(1),(2);
            CREATE TABLE next_cards(id INTEGER PRIMARY KEY, user_id, interval, ease, reps, created);
            CREATE TABLE next_reviews(id INTEGER PRIMARY KEY, user_id, card, created);
            CREATE TABLE next_progress(user_id, pack, step, created);
        """)
        vs.schema(self.c)
        rl.schema(self.c)
        packs = patch.object(nx, '_pack_row', return_value=True)
        packs.start()
        self.addCleanup(packs.stop)

    def post(self, at, body=BODY, uid=1):
        with patch.object(rl.time, 'time', return_value=at):
            self.assertIsNone(nx.post_public(self.c, uid, PATH, body))
            return nx.post(self.c, uid, PATH, body)

    def rows(self):
        return list(map(tuple, self.c.execute('SELECT user_id, understood, created FROM next_relisten ORDER BY id')))

    def test_lost_response_after_window(self):
        first, status = self.post(1000)
        self.assertEqual(status, 200)
        reply, status = self.post(1601)
        self.assertEqual(self.rows(), [(1, 2, 1000)])
        self.assertEqual((status, reply['good'], reply['known']), (200, first['good'], first['known']))

    def test_previous_answer_does_not_reverse_a_correction(self):
        self.post(1000)
        self.post(1010, dict(BODY, operation_id='new', understood=0))
        reply, status = self.post(1020)
        self.assertEqual((status, reply['label'], reply['known']), (200, rl.LABELS[0], False))
        self.assertEqual(self.rows(), [(1, 0, 1000)])
        self.post(1700, dict(BODY, operation_id='later'))
        self.assertEqual(self.rows(), [(1, 0, 1000), (1, 2, 1700)])

    def test_no_id_keeps_legacy_window(self):
        old = dict(pack=BODY['pack'], understood=1)
        self.post(1000, old)
        self.post(1010, dict(old, understood=3))
        self.post(1601, old)
        self.assertEqual(self.rows(), [(1, 3, 1000), (1, 1, 1601)])

    def test_user_and_review_isolation(self):
        self.c.execute('INSERT INTO next_review_operations VALUES(1,?,?,NULL)', (BODY['operation_id'], 'word'))
        self.post(1000)
        self.post(1700, uid=2)
        self.assertEqual(self.rows(), [(1, 2, 1000), (2, 2, 1700)])
        receipts = list(self.c.execute("SELECT operation_id,fingerprint,outcome FROM next_review_operations WHERE fingerprint != 'word'"))
        self.assertEqual(len(receipts), 2)
        self.assertNotEqual(receipts[0][0], receipts[1][0])
        self.assertNotEqual(receipts[0][1], receipts[1][1])
        for key, fingerprint, outcome in receipts:
            self.assertFalse(vs._valid_review_id(key))
            self.assertNotIn(BODY['operation_id'], key)
            self.assertNotIn(BODY['pack'], fingerprint)
            self.assertIsNone(outcome)
        self.c.execute('DELETE FROM next_relisten WHERE user_id=1')
        self.c.execute('DELETE FROM users WHERE id=1')
        self.assertEqual([r[0] for r in self.c.execute('SELECT user_id FROM next_review_operations')], [2])

    def test_conflict_and_bad_ids(self):
        self.post(1000)
        for change in [dict(understood=1), dict(pack='another')]:
            self.assertEqual(self.post(1700, dict(BODY, **change))[1], 409)
        for op in [None, '', [], 'x'*129, 'a/b']:
            self.assertEqual(self.post(1800, dict(BODY, operation_id=op))[1], 400)
        self.assertEqual(self.rows(), [(1, 2, 1000)])

    def test_atomic_on_failure(self):
        self.c.execute("CREATE TEMP TRIGGER fail BEFORE INSERT ON next_review_operations BEGIN SELECT RAISE(ABORT,'test'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.post(1000)
        self.assertEqual(self.rows(), [])
        self.c.execute('DROP TRIGGER fail')
        self.assertEqual(self.post(1601)[1], 200)
        self.assertEqual(self.rows(), [(1, 2, 1601)])

    def test_two_connections(self):
        ready = Barrier(2)
        def send(at):
            c = self.connect()
            try:
                ready.wait(timeout=5)
                return rl.record(c, 1, BODY, now=at)[1]
            finally:
                c.close()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(send, [1000, 1700])), [200, 200])
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_review_operations').fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
