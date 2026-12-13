"""Exact UK/US spellings in dictation. The review page uses the same pairs offline."""
import ast
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import skills_service as sk
import vocab_service as vs


class SpellingVariants(unittest.TestCase):
    def test_client_and_server_lists_match(self):
        js = (ROOT / 'public/src/next/60-review.js').read_text(encoding='utf-8')
        pairs = ast.literal_eval(js.split('const SPELLING_PAIRS = ', 1)[1].split(';', 1)[0])
        self.assertEqual(dict(pairs), sk._DICT_SPELLING)
        self.assertEqual(len({w for pair in pairs for w in pair}), len(pairs) * 2)

    def test_exact_forms_in_both_directions(self):
        for a, b in [('centre', 'center'), ('colour', 'color'), ('organise', 'organize'), ('travelling', 'traveling')]:
            self.assertEqual(sk._DICT_SPELLING[a], b)
        for a, b in sk._DICT_SPELLING.items():
            for target, typed in [(a, b), (b, a)]:
                with self.subTest(target=target, typed=typed):
                    m = sk.dictation_marks(target, typed.upper())
                    self.assertEqual(m['score'], 1)
                    self.assertEqual(m['words'], [{'w': target, 'ok': True}])

    def test_keep_wrong_forms_distinct(self):
        for target, typed in [('colour', 'colur'), ('colour', 'colors'), ('centre', 'centers'),
                              ('organise', 'organized'), ('travelling', 'traveled'), ('analyses', 'analyzes'),
                              ('meter', 'metre'), ('check', 'cheque'), ('program', 'programme'),
                              ('practice', 'practise'), ('story', 'storey'), ('tire', 'tyre'),
                              ('their', 'there'), ('advice', 'advise')]:
            with self.subTest(target=target, typed=typed):
                self.assertEqual(sk.dictation_marks(target, typed)['score'], 0)
        m = sk.dictation_marks('Their favourite colour', 'there favorite colur')
        self.assertEqual((m['right'], m['of']), (1, 3))
        self.assertEqual(m['words'][0]['why'], 'same')
        self.assertEqual(m['words'][2], {'w': 'colour', 'ok': False, 'why': 'spelling', 'wrote': 'colur'})

    def test_alignment_and_original_text(self):
        m = sk.dictation_marks('Colour and colour.', 'color and')
        self.assertEqual((m['right'], m['of']), (2, 3))
        self.assertEqual([x['w'] for x in m['words']], ['Colour', 'and', 'colour'])
        self.assertEqual(sk.dictation_marks('Town centre', 'center town')['right'], 1)

    def test_word_hidden_until_check_and_extra_guesses_penalised(self):
        c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory = sqlite3.Row
        c.executescript("""
            CREATE TABLE next_reviews(card, user_id, rating, created);
            CREATE TABLE next_cards(id, user_id, kind, norm, due, known);
            INSERT INTO next_cards VALUES(1, 1, 'word', 'centre', 0, 0);
        """)
        with patch.object(vs, 'word_audio', return_value={'us': ['w001', 0.0, 0.5]}):
            items = sk._dictation_words(c, 1)
        self.assertEqual(len(items), 1)
        self.assertNotRegex(json.dumps(items), 'centre|center')
        for typed, score in [('center', 1), ('center centre', 0.5)]:
            r, status = sk.dictation_check(c, 1, {'level': 'word', 'id': 1, 'typed': typed})
            self.assertEqual((status, r['text'], r['score']), (200, 'centre', score))


if __name__ == '__main__':
    unittest.main()
