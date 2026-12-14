"""「这句话用英语怎么说」 samples (corpus_data/say_samples.json, B4): each intent asks one question and offers senses;
each sense gives one line to say, a next line, other acceptable lines and literal translations to avoid; its practice
scenes never show the target line, and keep the communicative goal and the target apart; every line has a recording."""
import json, re, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import next_service as nx, topic_guard as tg

DATA = Path(__file__).resolve().parents[1] / 'corpus_data' / 'say_samples.json'
HAN = re.compile(r'[一-鿿]')


def low(t):
    return re.sub(r"[^a-z' ]", '', t.lower()).strip()


class SaySampleTests(unittest.TestCase):
    def setUp(self):
        self.d = json.loads(DATA.read_text(encoding='utf-8'))

    def test_shape(self):
        intents = self.d['intents']
        self.assertTrue(intents)
        self.assertEqual(len({i['id'] for i in intents}), len(intents))
        for it in intents:
            self.assertTrue(re.fullmatch(r'say-[a-z-]+', it['id']) and HAN.search(it['zh']) and it['ask'], it['id'])
            self.assertTrue(2 <= len(it['senses']) <= 6, it['id'])
            self.assertEqual(len({s['id'] for s in it['senses']}), len(it['senses']), it['id'])
            for s in it['senses']:
                self.assertTrue(s['label'] and s['say'] and s['next'] and s['register'], s['id'])
                self.assertTrue(s['also_ok'] and all(a and low(a) != low(s['say']) for a in s['also_ok']), s['id'])
                self.assertTrue(all(x['text'] and x['why'] for x in s['avoid']), s['id'])
                self.assertTrue(s['practice'], s['id'])

    def test_practice_never_shows_the_target(self):
        for it in self.d['intents']:
            for s in it['senses']:
                for p in s['practice']:
                    self.assertTrue(p['scene_zh'] and p['goal_zh'] and p['success'] and p['target'], s['id'])
                    shown = low(p['scene_zh'] + ' ' + p.get('other_en', '') + ' ' + p['goal_zh'] + ' ' + ' '.join(p['success']))
                    self.assertNotIn(low(p['target']), shown, (s['id'], p['scene_zh']))
                    self.assertNotIn(low(s['say']), shown, (s['id'], p['scene_zh']))
                    if p.get('mode') != 'text':
                        self.assertTrue(p['other_en'], (s['id'], p['scene_zh']))

    def test_every_line_has_a_recording(self):
        clips = self.d['clips']
        self.assertTrue(set(clips['voices']) <= set(nx.VOICES))
        ids = clips['ids']
        self.assertEqual(len(set(ids.values())), len(ids))
        self.assertTrue(all(nx.NARRATION_ID.fullmatch(i) and i.startswith('say-') for i in ids.values()))
        for it in self.d['intents']:
            for s in it['senses']:
                self.assertIn(s['say'], ids, s['id'])
                self.assertIn(s['next'], ids, s['id'])

    def test_wording_and_topics(self):
        text = json.dumps(self.d, ensure_ascii=False)
        for w in ('官方', '真题', '保过'):
            self.assertNotIn(w, text)
        for it in self.d['intents']:
            body = ' '.join(x for s in it['senses'] for x in [s['say'], s['next'], *s['also_ok'], *(p.get('other_en', '') for p in s['practice'])])
            notes = ' '.join(x for s in it['senses'] for x in [s['label'], *(p['scene_zh'] for p in s['practice'])])
            self.assertEqual(tg.hits({'title': it['zh'], 'summary_zh': notes, 'body': body}), [], it['id'])


if __name__ == '__main__':
    unittest.main()
