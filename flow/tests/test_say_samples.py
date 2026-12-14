"""「这句话用英语怎么说」 samples (corpus_data/say_samples.json, B4): each intent asks one question and offers senses;
each sense gives one line to say, a next line, other acceptable lines and literal translations to avoid; its practice
scenes never show the target line, and keep the communicative goal and the target apart; every line has a recording.
Field names agreed with B2 (P04): the learning unit is say:<intent id>/<sense id>, with rev; practice ids tell seen scenes from new ones."""
import hashlib, json, re, sys, unittest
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
        self.assertRegex(self.d['version'], r'^\d{4}-\d{2}-\d{2}$')
        intents = self.d['intents']
        self.assertTrue(intents)
        self.assertEqual(len({i['id'] for i in intents}), len(intents))
        for it in intents:
            self.assertTrue(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', it['id']) and HAN.search(it['zh']) and it['ask'], it['id'])
            self.assertTrue(2 <= len(it['senses']) <= 6, it['id'])
            self.assertEqual(len({s['id'] for s in it['senses']}), len(it['senses']), it['id'])
            for s in it['senses']:
                self.assertTrue(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', s['id']), s['id'])
                self.assertTrue(isinstance(s['rev'], int) and s['rev'] >= 1, s['id'])  # evidence records the rev it was earned on
                self.assertTrue(s['label'] and s['say'] and s['next'] and s['register'], s['id'])
                self.assertFalse({low(a) for a in s['also_ok']} & {low(x['text']) for x in s['avoid']}, s['id'])  # a line is either fine or not
                self.assertTrue(s['also_ok'] and all(a and low(a) != low(s['say']) for a in s['also_ok']), s['id'])
                self.assertTrue(all(x['text'] and x['why'] for x in s['avoid']), s['id'])
                self.assertTrue(s['practice'], s['id'])
                ids = [p['id'] for p in s['practice']]
                self.assertEqual(len(ids), len(set(ids)), s['id'])
                self.assertTrue(all(p.get('mode', 'speak') in ('speak', 'type', 'listen') for p in s['practice']), s['id'])

    def test_practice_never_shows_the_target(self):
        for it in self.d['intents']:
            for s in it['senses']:
                for p in s['practice']:
                    self.assertTrue(p['scene_zh'] and p['goal_zh'] and p['success'] and p['target'], s['id'])
                    shown = low(p['scene_zh'] + ' ' + p.get('other_en', '') + ' ' + p['goal_zh'] + ' ' + ' '.join(p['success']))
                    self.assertNotIn(low(p['target']), shown, (s['id'], p['scene_zh']))
                    self.assertNotIn(low(s['say']), shown, (s['id'], p['scene_zh']))
                    if p.get('mode', 'speak') != 'type':
                        self.assertTrue(p['other_en'], (s['id'], p['scene_zh']))

    def test_goal_and_success_are_in_chinese_only(self):
        """Any English word in what the learner reads before answering could give the target away."""
        for it in self.d['intents']:
            for s in it['senses']:
                for p in s['practice']:
                    self.assertEqual(p['target'], s['say'], (s['id'], p['id']))  # graded against say and also_ok
                    for x in [p['scene_zh'], p['goal_zh'], p['goal_outcome_zh'], *p['success']]:
                        self.assertNotRegex(x, r'[A-Za-z]', (s['id'], p['id']))

    # Words that turn a retest into a translation task: the retest shows the outcome to reach, never how to say it
    # (G1 review B1). Kept by the editor: add the key words of every new sense here.
    GIVEAWAY = ('不急', '一点时间', '再说一遍', '重复', '没听清', '没意识到', '没准备好', '突然', '放一放', '看情况',
                '不想谈', '马上回', '有空', '理解对方忙', '期限')

    SCENE_GIVEAWAY = ('你想', '你还在', '再说', '再聊', '没想过', '慢慢理', '琢磨', '换个时间', '到时候')

    def test_retest_shows_the_outcome_not_the_words(self):
        for it in self.d['intents']:
            for s in it['senses']:
                self.assertGreaterEqual(len(s['practice']), 3, s['id'])  # one for the day, two or more for the retest
                for p in s['practice']:
                    o = p['goal_outcome_zh']
                    self.assertTrue(o and o != p['goal_zh'], (s['id'], p['id']))
                    self.assertFalse([w for w in self.GIVEAWAY if w in o], (s['id'], p['id'], o))
                    if p.get('retest'):  # B2 12-15: the scene of a retest gives no words away either, nor the learner's
                        # intent or state (Q1 12-15: 「你想…」「你还在…」 say what the learner should come up with)
                        self.assertFalse([w for w in self.GIVEAWAY + self.SCENE_GIVEAWAY if w in p['scene_zh']], (s['id'], p['id'], p['scene_zh']))

    def test_grading_fields(self):
        """Field names agreed with B2 and G1 (12-15): avoid kind, retest scenes, one not_target scene per intent,
        grading examples kept apart from also_ok."""
        for it in self.d['intents']:
            self.assertTrue(any(p.get('expect') == 'not_target' for s in it['senses'] for p in s['practice']), it['id'])
            for s in it['senses']:
                self.assertTrue(all(a['kind'] in ('wrong', 'differs') and a['why'] for a in s['avoid']), s['id'])
                self.assertFalse(s['practice'][0].get('retest'), s['id'])  # the first scene is the day's practice
                self.assertGreaterEqual(sum(1 for p in s['practice'] if p.get('retest') and 'expect' not in p), 2, s['id'])
                self.assertTrue(all(p.get('expect', 'target') in ('target', 'not_target') for p in s['practice']), s['id'])
                ok = {low(x) for x in [s['say'], *s['also_ok']]}
                self.assertFalse(ok & {low(x) for x in s.get('succeeds_without_target', [])}, s['id'])

    def test_each_line_belongs_to_one_sense(self):
        """Within an intent a line names one sense only, so an answer that hits another sense's line is a sense_mismatch,
        not a wrong answer (G1 review A2)."""
        for it in self.d['intents']:
            owner = {}
            for s in it['senses']:
                for line in [s['say'], *s['also_ok']]:
                    key = re.sub(r'[^a-z ]', '', low(line).replace("n't", ' not')).split()
                    key = ' '.join(key[1:] if key[:1] in (['sorry'], ['oh']) else key)
                    self.assertNotIn(key, owner, (it['id'], s['id'], owner.get(key)))
                    owner[key] = s['id']

    def test_every_line_has_a_recording(self):
        clips = self.d['clips']
        self.assertTrue(set(clips['voices']) <= set(nx.VOICES))
        ids = clips['ids']
        self.assertEqual(len(set(ids.values())), len(ids))
        self.assertTrue(all(nx.NARRATION_ID.fullmatch(i) and i.startswith('say-') for i in ids.values()))
        for text, i in ids.items():  # the recording is of this very line (synth_say: say-<md5 of the text, 8>)
            self.assertEqual(i, 'say-' + hashlib.md5(text.encode()).hexdigest()[:8], text)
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
