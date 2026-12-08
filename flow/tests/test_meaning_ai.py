"""The AI mark on a card's meaning (vocab_service.meaning_ai): what the pages and the exports treat as AI's writing."""
import json, sqlite3, sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import listen_words as lw, next_service as nx, vocab_service as vs


def row(**k):
    r = {'id': 1, 'text': 'cancel', 'norm': 'cancel', 'meaning': '', 'context': '', 'pack': '', 'kind': 'word',
         'source': '', 'extra': '{}'}
    r.update(k)
    return r


class MeaningAiTests(unittest.TestCase):
    def setUp(self):
        vs._GLOSSES.clear()
        self.c = sqlite3.connect(':memory:')
        self.c.execute('CREATE TABLE lab_packs(id TEXT PRIMARY KEY, owner INTEGER, origin TEXT, content TEXT, created REAL)')
        self.c.execute("INSERT INTO lab_packs VALUES('noise',NULL,'daily',?,1)", (json.dumps({'vocabulary': [{'term': 'cancel', 'meaning': '抵消'}, {'term': 'muffles', 'meaning': '使减弱'}],
                       'expressions': [{'text': 'drain away', 'meaning': '渐渐消失'}]}),))

    def tearDown(self):
        vs._GLOSSES.clear()

    def test_saved_marked_as_ai(self):
        r = row(meaning='抵消', extra=json.dumps({'ai_meaning': 1}))
        self.assertTrue(vs.meaning_ai(r, r['meaning']))

    def test_the_dictionary_meaning_shown_instead_is_not(self):
        r = row(meaning='抵消', extra=json.dumps({'ai_meaning': 1}))
        self.assertFalse(vs.meaning_ai(r, 'v. 取消'))
        self.assertFalse(vs.meaning_ai(row(meaning=''), ''))

    def test_an_older_card_still_holding_its_texts_gloss(self):
        self.assertTrue(vs.meaning_ai(row(meaning='抵消；v. 取消', pack='noise'), '抵消；v. 取消', self.c))
        r = row(text='drain away', norm='drain away', kind='phrase', meaning='渐渐消失｜常和 noise 连用', pack='noise')
        self.assertTrue(vs.meaning_ai(r, r['meaning'], self.c))
        self.assertFalse(vs.meaning_ai(row(meaning='取消', pack='noise'), '取消', self.c))  # the learner's own words since
        self.assertFalse(vs.meaning_ai(row(meaning='抵消', pack='gone'), '抵消', self.c))  # a text no longer there
        self.assertFalse(vs.meaning_ai(row(meaning='抵消', pack='noise'), '抵消'))  # no database: not guessed

    def test_only_the_texts_gloss_before_the_dictionarys_senses(self):
        r = row(meaning='抵消；v. 取消', pack='noise', extra=json.dumps({'ai_meaning': 1}))
        self.assertEqual(vs.meaning_ai(r, r['meaning'], self.c), 2)  # saved marked from reading's look-up
        self.assertEqual(vs.meaning_ai(row(meaning='抵消；v. 取消', pack='noise'), '抵消；v. 取消', self.c), 2)  # an older card
        self.assertEqual(vs.meaning_ai(row(meaning='抵消', pack='noise'), '抵消', self.c), 2)  # all of it
        self.assertEqual(vs.meaning_ai(row(meaning='抵消；', pack='noise'), '抵消；', self.c), 3)  # no dictionary part after it
        r = row(meaning='安静；v. 取消', pack='noise', extra=json.dumps({'ai_meaning': 1}))
        self.assertEqual(vs.meaning_ai(r, r['meaning'], self.c), 8)  # marked, no gloss to split by: all of it

    def test_the_page_counts_as_a_page_does(self):
        r = row(meaning='𝔸抵消', extra=json.dumps({'ai_meaning': 1}))
        self.assertEqual(vs.meaning_ai(r, r['meaning']), 3)
        self.assertEqual(vs.card_out({**r, 'created': 1, 'due': 1, 'reps': 0, 'lapses': 0, 'state': 'new', 'stability': 0,
                                      'difficulty': 0, 'last': None, 'known': 0}, 1)['meaning_ai'], 4)  # UTF-16, as JS counts

    def test_a_gloss_on_another_form_of_the_word(self):
        self.assertEqual(vs.meaning_ai(row(text='muffle', norm='muffle', meaning='使减弱', pack='noise'), '使减弱', self.c), 3)

    def test_a_pattern_kept_from_ai_explaining(self):
        r = row(text='not only … but also', norm='not only … but also', kind='phrase', meaning='句型｜例：Not only cheap but also good.')
        self.assertTrue(vs.meaning_ai(r, r['meaning']))

    def test_mistakes_a_corrections_reason_and_a_read_aloud_note(self):
        self.assertTrue(vs.meaning_ai(row(source='mistake', kind='fix', meaning='时态'), '时态'))
        self.assertTrue(vs.meaning_ai(row(source='mistake', kind='sound', meaning='th：舌尖', context='Think.'), 'th：舌尖'))
        self.assertFalse(vs.meaning_ai(row(source='mistake', kind='sound', meaning='听起来像 sink'), '听起来像 sink'))  # fixed tips
        r = row(source='mistake', kind='sound', meaning='舌尖放上齿', extra=json.dumps({'focus': 'th', 'ai_note': 1}))
        self.assertTrue(vs.meaning_ai(r, r['meaning']))  # the model judged it
        self.assertFalse(vs.meaning_ai(row(source='mistake', kind='question', meaning='evidence'), 'evidence'))

    def test_glosses_are_read_again_after_a_while(self):
        self.assertEqual(vs.pack_glosses(self.c, 'noise')['cancel'], ['抵消'])
        self.assertEqual(vs.pack_glosses(self.c, 'noise')['muffle'], ['使减弱'])
        self.c.execute("UPDATE lab_packs SET content='{}' WHERE id='noise'")
        self.assertEqual(vs.pack_glosses(self.c, 'noise')['cancel'], ['抵消'])
        vs._GLOSSES['noise'] = (time.time() - vs.GLOSS_KEEP - 1, vs._GLOSSES['noise'][1])
        self.assertEqual(vs.pack_glosses(self.c, 'noise'), {})

    def test_quick_recall_never_offers_an_ai_meaning(self):
        # one option marked AI生成 of three would give the answer away: the dictionary's, or no question
        word = next(w for w, e in nx.dictionary().items() if e['meaning'] and ' ' not in w)
        r = row(text=word, norm=word, meaning='AI 写的意思', extra=json.dumps({'ai_meaning': 1}), state='review', known=0,
                created=1, due=1, reps=1, lapses=0, stability=3.0, difficulty=5.0, last=1)
        self.assertEqual(lw._meaning(self.c, r, time.time()), lw.spoken_zh(nx.dictionary()[word]['meaning']))
        r2 = dict(r, text='zzqx', norm='zzqx')
        self.assertEqual(lw._meaning(self.c, r2, time.time()), '')


if __name__ == '__main__':
    unittest.main()
