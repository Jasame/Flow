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
        self.enterContext(patch.dict('os.environ', {'FLOW_CHANNEL': 'beta'}))  # 雅思's new reading types show on the beta only
        for exam, types in T.TYPES.items():
            for t in types:
                s = t['sets'][0]
                before = len(self.events())
                answers = [None] + [(it['answer'] + 1) % options_of(t, s, it) if t['kind'] not in ('proof', 'gap') else 'zzz' for it in s['items'][1:]]
                sp.type_submit(self.c, 1, {'exam': exam, 'type': t['id'], 'set': s['id'], 'answers': answers})
                new = self.events()[before:]
                reading = t['kind'] in sp.READING_KINDS or (exam == 'ielts' and t['kind'] in ('choice', 'bank'))
                want = len(s['items']) - 1 if reading else 0  # the blank first one is no evidence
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
        p, _ = ex.paper(self.c, 1, 'cet4')
        key = json.loads(self.c.execute('SELECT content FROM next_exam_papers WHERE id=?', (p['paper'],)).fetchone()['content'])
        vocab = [(v['answer'] + 1) % 4 for v in key['vocab'][:2]] + [v['answer'] for v in key['vocab'][2:-1]] + [None]
        reading = [(r['answer'] + 1) % 4 for r in key['reading']]
        with patch.object(vs, 'word_audio', lambda w: None):
            r, _ = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': {'vocab': vocab, 'reading': reading}, 'seconds': 60})
        self.assertEqual(r['mistakes'], {'attempted_wrong': 2 + len(reading), 'logged': 2 + len(reading)})
        words = [c for c in self.cards() if c['norm'].startswith('xq:cet4:word:')]
        self.assertEqual([c['text'] for c in words], [v['word'] for v in key['vocab'][:2]])  # the blank last word is not one
        for c in words:
            extra = json.loads(c['extra'])
            self.assertEqual((extra['options'][extra['answer']], extra['exam']), (c['meaning'], 'cet4'))
        self.assertEqual(len([c for c in self.cards() if c['norm'].startswith('q:')]), len(key['reading']))
        self.assertEqual([e['level'] for e in self.events()], [ex.EXAMS['cet4']['reading']] * len(key['reading']))
        # a guest keeps nothing
        g, _ = ex.paper(self.c, None, 'cet4')
        ex.submit(self.c, None, {'paper': g['paper'], 'answers': {'vocab': [9] * 30}, 'seconds': 60})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_skill_events').fetchone()[0], len(key['reading']))

    def test_elapsed_time_distinguishes_zero_from_out_of_range(self):
        for seconds, valid in ((0, True), (901, True), (21600, True), (21601, False), (-1, False), (True, False), (None, False)):
            with self.subTest(seconds=seconds), patch.object(vs, 'word_audio', return_value=None):
                p, _ = ex.paper(self.c, None, 'cet4')
                r, status = ex.submit(self.c, None, {'paper': p['paper'], 'seconds': seconds})
                self.assertEqual(status, 200)
                self.assertEqual((r['seconds'], r['seconds_valid']), (seconds if valid else 0, valid))
                self.assertFalse(r['saved'])

    def test_disabled_after_start_grades_original_but_skips_card(self):
        import quality_service
        p, _ = ex.paper(self.c, 1, 'cet4')
        key = json.loads(self.c.execute('SELECT content FROM next_exam_papers WHERE id=?', (p['paper'],)).fetchone()['content'])
        first = key['reading'][0]
        pack = json.loads(nx._pack_row(self.c, 1, first['pack'])['content'])
        self.c.execute("INSERT INTO material_reviews(pack,content_hash,status) VALUES(?,?,'disabled')",
                       (first['pack'], quality_service.digest(pack)))
        g = key['grammar'][0]['id']
        answer = self.c.execute('SELECT answer FROM questions WHERE id=?', (g,)).fetchone()['answer']
        answers = {'grammar': [(answer + 1) % 4], 'reading': [(first['answer'] + 1) % 4]}
        with patch.object(vs, 'word_audio', return_value=None):
            r, status = ex.submit(self.c, 1, {'paper': p['paper'], 'answers': answers, 'seconds': 21601})
        self.assertEqual(status, 200)
        self.assertFalse(r['seconds_valid'])
        self.assertEqual(r['mistakes'], {'attempted_wrong': 2, 'logged': 1})
        self.assertEqual([card['norm'] for card in self.cards()], [f'gq:{g}'])
        self.assertFalse(r['reading'][0]['correct'])
        self.assertEqual(r['reading'][0]['answer'], first['answer'])
        self.assertEqual([e['score'] for e in self.events() if e['skill'] == 'reading'], [0.0])

    def test_review_says_where_a_card_came_from(self):
        self.assertIn("src = ex.exam ? '考试练习' :", (SRC / '60-review.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
