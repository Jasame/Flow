"""雅思口语和写作练习的题目（corpus_data/ielts_speaking.json、ielts_writing.json，B4）：现有题目的 id 不变，题卡格式完整，
不碰新闻时政，不出现 D2 列的禁用词。Counts come from the file."""
import json, re, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ielts_speaking as sp, topic_guard as tg

DATA = Path(__file__).resolve().parents[1] / 'corpus_data'
BANNED = ('Cambridge', 'official', '剑桥', '官方', '授权', '合作', '剑桥雅思', '真题', '机经', '题库', '前考官', '雅思考官', '提分', '保分', '预测分', '和考试一致')


class SpeakingBankTests(unittest.TestCase):
    def setUp(self):
        self.d = json.loads((DATA / 'ielts_speaking.json').read_text(encoding='utf-8'))

    def test_existing_ids_kept(self):  # practice history finds them by ielts-p1-<id> / ielts-p2-<id>
        p1 = {t['id'] for t in self.d['part1']}
        p2 = {c['id'] for c in self.d['part2']}
        self.assertLessEqual({'study-work', 'hometown', 'mornings', 'phones', 'food', 'weather', 'music', 'getting-around'}, p1)
        self.assertLessEqual({'skill', 'place', 'helped', 'object', 'teacher', 'journey', 'advice', 'routine'}, p2)
        if isinstance(getattr(sp, 'PART1', None), dict) and all(isinstance(v, tuple) for v in sp.PART1.values()):
            for k, (zh, en, qs) in sp.PART1.items():  # while the old tables still live in the module, they must match
                self.assertEqual((self.d['part1'][[t['id'] for t in self.d['part1']].index(k)]['questions']), list(qs), k)

    def test_shape(self):
        for part in ('part1', 'part2'):
            ids = [x['id'] for x in self.d[part]]
            self.assertEqual(len(ids), len(set(ids)), part)
            self.assertTrue(all(re.fullmatch(r'[a-z]+(?:-[a-z]+)*', i) for i in ids), part)
        for t in self.d['part1']:
            self.assertTrue(t['title'] and t['title_en'] and 4 <= len(t['questions']) <= 5, t['id'])
            self.assertTrue(all(q.endswith('?') for q in t['questions']), t['id'])
        for c in self.d['part2']:
            self.assertTrue(c['title'] and c['card'].startswith('Describe ') and c['explain'].startswith('and explain'), c['id'])
            self.assertEqual((len(c['points']), len(c['part3'])), (3, 4), c['id'])
            self.assertTrue(all(q.endswith('?') for q in c['part3']), c['id'])
        p3 = [q for c in self.d['part2'] for q in c['part3']]
        self.assertEqual(len(p3), len(set(p3)), 'a Part 3 question repeats')

    def test_wording_and_topics(self):
        text = json.dumps(self.d, ensure_ascii=False)
        for w in BANNED:
            self.assertNotIn(w, text)
        for t in self.d['part1']:
            self.assertEqual(tg.hits({'title': t['title'], 'title_en': t['title_en'], 'body': ' '.join(t['questions'])}), [], t['id'])
        for c in self.d['part2']:
            body = ' '.join([c['card'], *c['points'], c['explain'], *c['part3']])
            self.assertEqual(tg.hits({'title': c['title'], 'body': body}), [], c['id'])



class WritingPromptTests(unittest.TestCase):
    """Task 2 never asks about governments (用户 12-08 第 6 条); Task 1 carries the data its chart is drawn from and
    the marking checks figures against; charts use no years, so the dated-report check stays on."""
    def setUp(self):
        self.d = json.loads((DATA / 'ielts_writing.json').read_text(encoding='utf-8'))

    def test_shape(self):
        ids = [p['id'] for p in self.d]
        self.assertTrue(ids)
        self.assertEqual(len(ids), len(set(ids)))
        for p in self.d:
            self.assertTrue(re.fullmatch(r'[a-z0-9-]{1,40}', p['id']), p['id'])  # writing_service.ielts_prompts drops what breaks these (B9)
            self.assertTrue(20 <= len(p['prompt']) <= 600, p['id'])
            self.assertIn(p['task'], (1, 2), p['id'])
            self.assertEqual((p['min_words'], p['minutes']), (150, 20) if p['task'] == 1 else (250, 40), p['id'])
            self.assertTrue(p['topic'] and p['prompt'], p['id'])
            self.assertEqual('chart' in p, p['task'] == 1, p['id'])
            if p['task'] == 1:
                c = p['chart']
                self.assertIn(c['type'], ('line', 'bar', 'pie', 'table'), p['id'])
                self.assertTrue(c['title'] and c['x'] and c['series'], p['id'])
                self.assertTrue(2 <= len(c['x']) <= 12 and 1 <= len(c['series']) <= 6, p['id'])
                self.assertFalse(any(re.search(r'\b(1[6-9]|20)\d\d\b', str(x)) for x in c['x']), p['id'])  # no years on the axis
                if c['type'] != 'pie':
                    self.assertTrue(all(ser['name'] for ser in c['series']), p['id'])
                for ser in c['series']:
                    self.assertEqual(len(ser['values']), len(c['x']), p['id'])
                    self.assertTrue(all(isinstance(v, (int, float)) for v in ser['values']), p['id'])
                if c['type'] == 'pie':
                    self.assertEqual((len(c['series']), sum(c['series'][0]['values'])), (1, 100), p['id'])

    def test_wording_and_topics(self):
        text = json.dumps(self.d, ensure_ascii=False)
        for w in BANNED:
            self.assertNotIn(w, text)
        for p in self.d:
            self.assertNotIn('government', p['prompt'].lower(), p['id'])
            body = p['prompt'] + ' ' + json.dumps(p.get('chart', {}), ensure_ascii=False)
            self.assertEqual(tg.hits({'title': p['topic'], 'body': body}), [], p['id'])

if __name__ == '__main__':
    unittest.main()
