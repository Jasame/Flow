"""先盲听 (product-audit input.md 4a, the owner's OK 2026-12-01): from B1 up, 听 first plays a text hidden and asks one or
two of its questions by ear (the gist, then a detail) before the text is shown; they are graded as listening. And
「听完了」 ticks the step only when the text was played."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import next_service as nx

SRC = Path(app.ROOT) / 'public' / 'src' / 'next'


class ListenFirstTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'lf.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute("INSERT INTO users(username,password) VALUES('learner','h')"); self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'daily', 'themes': [], 'minutes': 15})
        self.pack = next(p for _, p in nx._public_packs(self.c) if str(p['id']).startswith('v5-') and len(p.get('questions') or []) >= 4); self.pid = self.pack['id']

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def test_the_gist_then_a_detail(self):
        qs = self.pack['questions']
        got = nx.listen_questions(self.pack)
        types = [qs[i].get('type') for i in got]
        if any(q.get('type') == 'main' for q in qs):
            self.assertEqual(types[0], 'main')
        self.assertTrue(1 <= len(got) <= 2 and len(set(got)) == len(got))
        self.assertEqual(nx.material(self.c, 1, self.pid)[0]['listen_qs'], got)
        self.assertEqual(nx.listen_questions({'questions': [{'prompt': 'a'}, {'prompt': 'b'}, {'prompt': 'c'}]}), [0, 1])  # no types: the first two
        self.assertEqual(nx.listen_questions({}), [])

    def test_graded_as_listening(self):
        i = nx.listen_questions(self.pack)[0]
        q = self.pack['questions'][i]
        r, code = nx.listen_check(self.c, 1, {'pack': self.pid, 'index': i, 'choice': q['answer']})
        self.assertEqual((code, r['correct'], r['answer']), (200, True, q['answer']))
        r, _ = nx.listen_check(self.c, 1, {'pack': self.pid, 'index': i, 'choice': (q['answer'] + 1) % len(q['options'])})
        self.assertFalse(r['correct'])
        ev = [tuple(x) for x in self.c.execute('SELECT skill, kind, score, pack FROM next_skill_events WHERE user_id=1')]
        self.assertEqual(ev, [('listening', 'gist', 1.0, self.pid), ('listening', 'gist', 0.0, self.pid)])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_cards WHERE source='mistake'").fetchone()[0], 0)  # 读 asks it again
        other = next(k for k in range(len(self.pack['questions'])) if k not in nx.listen_questions(self.pack))
        self.assertEqual(nx.listen_check(self.c, 1, {'pack': self.pid, 'index': other, 'choice': 0})[1], 400)  # only the ones asked by ear
        self.assertEqual(nx.listen_check(self.c, 1, {'pack': 'nope', 'index': i, 'choice': 0})[1], 404)
        self.assertEqual(nx.listen_check(self.c, None, {'pack': self.pid, 'index': i, 'choice': 0})[1], 200)  # a guest is told, nothing kept
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_skill_events').fetchone()[0], 2)
        self.assertIsNotNone(nx.post_public(self.c, None, '/api/next/listen-check', {'pack': self.pid, 'index': i, 'choice': 0}))

    def test_the_page(self):
        src = (SRC / '21-study-listen.js').read_text(encoding='utf-8')
        self.assertIn("const BF_LEVELS = ['B1', 'B2', 'C1'];", src)
        self.assertIn("if (S.user && BF_LEVELS.includes(m.user_level) && !(m.steps || []).includes('listen') && (m.listen_qs || []).length && !m.variant) { st.bf = { k: null }; st.blind = true; }", src)
        self.assertIn("api('/api/next/listen-check'", src)
        # 听完了 ticks the step only when at least half of it was played (or all of it)
        self.assertIn("if (st.heardAll || heardEnough()) markStep('listen'); else toast(", src)
        self.assertNotIn("pane.querySelector('#toRead').onclick = () => { stopAll(); markStep('listen'); go('read'); };", src)
        self.assertIsNone(re.search(r'\?\.|\?\?|\|\|=|&&=|\(\?<', src))  # Safari 15
        en = ''.join(f.read_text(encoding='utf-8') for f in SRC.glob('01-en-*.js'))
        for zh in ('先只听，不看原文：听完答 {n} 道题，原文就出来。', '听完了，答题', '先看原文', '这一步还没打勾：听过一半以上才算听完'):
            self.assertIn(f"'{zh}':", en)


if __name__ == '__main__':
    unittest.main()
