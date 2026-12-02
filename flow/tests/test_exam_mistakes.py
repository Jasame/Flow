"""考试练习也算阅读，没认出的词也回来 (product-audit loop.md P9①, 2026-12-01), on top of 0009 / 0010 (exam_sprint._mistake,
exam_service.submit): the reading questions of 考试整套, 阅读一篇 and the reading types of 题型专练 count as reading
(next_skill_events: the radar's estimate, 建议换水平), a word missed in 整套 becomes a card, and every card from an exam
says so (extra.exam: 「错题 · 考试练习」 in review)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import exam_service as ex
import exam_sprint as sp
import exam_types as T
import next_service as nx
import vocab_service as vs

SRC = Path(app.ROOT) / 'public' / 'src' / 'next'


def options_of(t, s, it):
    k = t['kind']
    return len(s['bank']) if k in ('bank', 'headings') else len(s['paras']) if k == 'match' else 3 if k == 'tfng' else len(it['options'])


class ExamReadingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'em.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute("INSERT INTO users(username,password) VALUES('learner','h')"); self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'daily', 'themes': [], 'minutes': 15})

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def events(self):
        return [dict(r) for r in self.c.execute('SELECT skill, kind, score, level, pack FROM next_skill_events WHERE user_id=1 ORDER BY id')]

    def cards(self):
        return [dict(r) for r in self.c.execute("SELECT * FROM next_cards WHERE user_id=1 AND source='mistake' ORDER BY id")]

    def test_the_reading_types_count_as_reading_and_the_others_do_not(self):
        for exam, types in T.TYPES.items():
            for t in types:
                s = t['sets'][0]
                before = len(self.events())
                answers = [None] + [(it['answer'] + 1) % options_of(t, s, it) if t['kind'] != 'proof' else 'zzz' for it in s['items'][1:]]
                sp.type_submit(self.c, 1, {'exam': exam, 'type': t['id'], 'set': s['id'], 'answers': answers})
                new = self.events()[before:]
                want = len(s['items']) - 1 if t['kind'] in sp.READING_KINDS else 0  # the blank first one is no evidence
                self.assertEqual(len(new), want, (exam, t['id']))
                self.assertTrue(all((e['skill'], e['kind'], e['score'], e['level']) == ('reading', 'exam', 0.0, ex.EXAMS[exam]['reading']) for e in new))
        self.assertTrue(all(json.loads(c['extra']).get('exam') for c in self.cards()))

    def test_reading_one(self):
        s, _ = sp.type_set(self.c, 1, 'cet6', 'reading')
        pack = next(p for p in sp._reading_packs(self.c, 'cet6') if p['id'] == s['set']['id'])
        qs = pack['questions'][:4]
        answers = [(qs[0]['answer'] + 1) % 4] + [q['answer'] for q in qs[1:-1]] + [None]
        sp.type_submit(self.c, 1, {'exam': 'cet6', 'type': 'reading', 'set': pack['id'], 'answers': answers})
        self.assertEqual([(e['score'], e['level'], e['pack']) for e in self.events()],
                         [(0.0, 'B2', pack['id'])] + [(1.0, 'B2', pack['id'])] * (len(qs) - 2))
        self.assertEqual(json.loads(self.cards()[0]['extra'])['exam'], 'cet6')
        r = vs.card_out(self.c.execute("SELECT * FROM next_cards WHERE user_id=1").fetchone(), rich=True, c=self.c)
        self.assertEqual(r['passage']['pack'], pack['id'])

    def test_full_set_words_and_reading(self):
        # (考研: its 整套 is words, grammar and reading; 四六级's is the exam's own order since 0029, the test after this)
        p, _ = ex.paper(self.c, 1, 'ky')
        key = json.loads(self.c.execute('SELECT content FROM next_exam_papers WHERE id=?', (p['paper'],)).fetchone()['content'])
        vocab = [(v['answer'] + 1) % 4 for v in key['vocab'][:2]] + [v['answer'] for v in key['vocab'][2:-1]] + [None]
        reading = [(r['answer'] + 1) % 4 for r in key['reading']]
        with patch.object(vs, 'word_audio', lambda w: None):
            r, _ = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': {'vocab': vocab, 'reading': reading}, 'seconds': 60})
        words = [c for c in self.cards() if c['norm'].startswith('xq:ky:word:')]
        self.assertEqual([c['text'] for c in words], [v['word'] for v in key['vocab'][:2]])  # the blank last word is not one
        for c in words:
            extra = json.loads(c['extra'])
            self.assertEqual((extra['options'][extra['answer']], extra['exam']), (c['meaning'], 'ky'))
        self.assertEqual(len([c for c in self.cards() if c['norm'].startswith('q:')]), len(key['reading']))
        self.assertEqual([e['level'] for e in self.events()], [ex.EXAMS['ky']['reading']] * len(key['reading']))
        # a guest keeps nothing
        g, _ = ex.paper(self.c, None, 'ky')
        ex.submit(self.c, None, {'paper': g['paper'], 'answers': {'vocab': [9] * 30}, 'seconds': 60})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_skill_events').fetchone()[0], len(key['reading']))

    def test_a_full_cet_set_counts_its_reading_and_keeps_its_mistakes(self):
        # 四六级整套 (0029, the exam's order): 仔细阅读 and 长篇匹配 answered are reading evidence, as in 题型专练 and the
        # other sets (#586); a missed 仔细阅读 question is a card with its exam; a blank is neither
        p, _ = ex.paper(self.c, 1, 'cet4')
        key = json.loads(self.c.execute('SELECT content FROM next_exam_papers WHERE id=?', (p['paper'],)).fetchone()['content'])
        self.assertIn('reading', key['full']); self.assertIn('match', key['full'])
        reading = [(r['answer'] + 1) % 4 for r in key['reading'][:-1]] + [None]
        t = sp._type('cet4', 'match'); st = next(x for x in t['sets'] if x['id'] == key['match'])
        n = len(st['paras'])
        match = [(st['items'][0]['answer'] + 1) % n, None] + [it['answer'] for it in st['items'][2:]]  # one wrong, one blank
        ex.submit(self.c, 1, {'paper': p['paper'], 'answers': {'reading': reading, 'match': match}, 'seconds': 60})
        level = ex.EXAMS['cet4']['reading']
        self.assertEqual([(e['skill'], e['score'], e['level']) for e in self.events()],  # 长篇匹配 comes first; blanks are no evidence
                         [('reading', 0.0, level)] + [('reading', 1.0, level)] * (len(st['items']) - 2) + [('reading', 0.0, level)] * (len(key['reading']) - 1))
        q = [c for c in self.cards() if c['norm'].startswith('q:')]
        self.assertEqual(len(q), len(key['reading']) - 1)
        self.assertTrue(all(json.loads(c['extra']).get('exam') == 'cet4' for c in q))
        m = [c for c in self.cards() if c['norm'].startswith(f"xq:cet4:{st['id']}:")]
        self.assertEqual([(c['norm'], json.loads(c['extra'])['exam']) for c in m], [(f"xq:cet4:{st['id']}:0", 'cet4')])  # the blank one is not a card
        # a guest's 四六级整套 keeps nothing
        counts = lambda: [self.c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('next_skill_events', 'next_cards', 'next_exam_type_results')]
        before = counts()
        g, _ = ex.paper(self.c, None, 'cet4')
        gk = json.loads(self.c.execute('SELECT content FROM next_exam_papers WHERE id=?', (g['paper'],)).fetchone()['content'])
        ex.submit(self.c, None, {'paper': g['paper'], 'answers': {'reading': [(r['answer'] + 1) % 4 for r in gk['reading']], 'match': [0] * len(st['items'])}, 'seconds': 60})
        self.assertEqual(counts(), before)

    def test_review_says_where_a_card_came_from(self):
        self.assertIn("src = ex.exam ? '考试练习' :", (SRC / '60-review.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
