"""内置材料分段 (B4, A2.md 5.12, 2026-12-15): the built-in texts of seven sentences or more (精选 v5, 简版 graded and
revised, 专四词组短文) are written in paragraphs: blank lines only, the sentences exactly as recorded (no single line
break, nothing else changed), a dialogue's every turn its own paragraph. A running site takes the new breaks at start
(content_v50.sync, paragraphs_only); a change of words never goes through that way."""
import json, re, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app, content_v50
import next_service as nx

LABEL = re.compile(r"([A-Z][A-Za-z.' ]{0,20}): ")


def builtin():
    for p in content_v50.all_materials():
        if p['id'].startswith(('v5-', 'graded-')):
            yield p


def wordgroup_texts():
    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get('body'), str) and x.get('id'):
                yield x
                return
            for v in x.values():
                yield from walk(v)
        elif isinstance(x, list):
            for v in x:
                yield from walk(v)
    yield from walk(json.loads((ROOT / 'corpus_data/wordgroups.json').read_text(encoding='utf-8')))


class ParagraphTests(unittest.TestCase):
    def test_long_texts_are_in_paragraphs(self):
        for p in list(builtin()) + list(wordgroup_texts()):
            body = p['body']
            self.assertNotIn('\n', body.replace('\n\n', ''), p['id'])  # blank lines only
            self.assertNotIn('\n\n\n', body, p['id'])
            if len(nx.sentences(body)) >= 7:
                self.assertGreaterEqual(len(body.split('\n\n')), 2, p['id'])
            # breaks only between sentences: every paragraph starts a sentence
            ss = nx.sentences(body)
            self.assertEqual(nx.sentences(' '.join(body.split('\n\n'))), ss, p['id'])

    def test_every_turn_of_a_dialogue_is_a_paragraph(self):
        n = 0
        for p in builtin():
            if p.get('genre') not in ('dialogue', 'interview'):
                continue
            n += 1
            for para in p['body'].split('\n\n')[1:]:
                self.assertTrue(LABEL.match(para), (p['id'], para[:40]))
        self.assertGreater(n, 30)


class SyncTests(unittest.TestCase):
    def test_an_earlier_material_takes_paragraph_breaks_and_nothing_else(self):
        """简版 (not v5): a copy in the database that also lacks a question is left as it is, though its body differs only
        by paragraph breaks (a v5 material would take the added question as additive)."""
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'DB', Path(tmp) / 'early.db'):
            app.init()
            pid = next(p['id'] for p in builtin() if p['id'].startswith('graded-') and '\n\n' in p['body'] and len(p.get('questions') or []) > 1)
            with app.db() as c:
                old = json.loads(c.execute('SELECT content FROM lab_packs WHERE id=?', (pid,)).fetchone()[0])
                old['body'] = ' '.join(old['body'].split())
                old['questions'] = old['questions'][:-1]
                stored = json.dumps(old, ensure_ascii=False)
                c.execute('UPDATE lab_packs SET content=? WHERE id=?', (stored, pid))
                c.commit()
                self.assertNotIn(pid, content_v50.sync(c))
                self.assertEqual(c.execute('SELECT content FROM lab_packs WHERE id=?', (pid,)).fetchone()[0], stored)

    def test_paragraph_breaks_reach_a_running_database_and_words_do_not(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'DB', Path(tmp) / 'paras.db'):
            app.init()
            ids = [next(p['id'] for p in builtin() if p['id'].startswith('v5-')),
                   next(p['id'] for p in builtin() if p['id'].startswith('graded-') and '\n\n' in p['body'])]
            with app.db() as c:
                for i in ids:  # the site as it was before: one block
                    old = json.loads(c.execute('SELECT content FROM lab_packs WHERE id=?', (i,)).fetchone()[0])
                    self.assertIn('\n\n', old['body'])
                    old['body'] = ' '.join(old['body'].split())
                    c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(old, ensure_ascii=False), i))
                c.commit()
                self.assertEqual(sorted(content_v50.sync(c)), sorted(ids))
                for i in ids:
                    self.assertIn('\n\n', json.loads(c.execute('SELECT content FROM lab_packs WHERE id=?', (i,)).fetchone()[0])['body'])
                self.assertEqual(content_v50.sync(c), [])
        self.assertFalse(content_v50.paragraphs_only('One. Two.', 'One.\nTwo.'))       # a single line break
        self.assertFalse(content_v50.paragraphs_only('One. Two.', 'One.\n\nThree.'))   # other words
        self.assertTrue(content_v50.paragraphs_only('One. Two.', 'One.\n\nTwo.'))


if __name__ == '__main__':
    unittest.main()
