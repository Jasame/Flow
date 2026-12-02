"""英式、美式拼法都算对 (the owner, 2026-11-28; spelling.py and the page's 07-spelling.js): every checker of a learner's
words takes the other spelling of a word as right, and only that: hour is not hor, tire (for tired) is not tyre."""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import spelling as S

SRC = Path(app.ROOT) / 'public' / 'src' / 'next'
RIGHT = [('center', 'centre'), ('centre', 'center'), ('colors', 'colours'), ('colourful', 'colorful'), ('traveled', 'travelled'),
         ('travellers', 'travelers'), ('organization', 'organisation'), ('organised', 'organized'), ('realize', 'realise'),
         ('analyzed', 'analysed'), ('gray', 'grey'), ('program', 'programme'), ('programmes', 'programs'), ('learned', 'learnt'),
         ('inquiries', 'enquiries'), ('centered', 'centred'), ('theaters', 'theatres'), ('favorite', 'favourite'),
         ('honorable', 'honourable'), ('neighborhood', 'neighbourhood'), ('behavioral', 'behavioural'), ('fulfill', 'fulfil'),
         ('enroll', 'enrol'), ('canceled', 'cancelled'), ('modeling', 'modelling'), ('kilometers', 'kilometres'),
         ('meter', 'metre'), ('catalog', 'catalogue'), ('defense', 'defence'), ('judgment', 'judgement'),
         ('toward', 'towards'), ('pajamas', 'pyjamas'), ('jewelry', 'jewellery'), ('apologizing', 'apologising'),
         # one way: the American spelling is right for the British word
         ('tire', 'tyre'), ('check', 'cheque'), ('story', 'storey'), ('practiced', 'practised'), ('license', 'licence'),
         ('meters', 'metres')]
WRONG = [('hor', 'hour'), ('for', 'four'), ('yor', 'your'), ('advize', 'advise'), ('rize', 'rise'), ('sise', 'size'),
         ('prise', 'prize'), ('seise', 'seize'), ('tyre', 'tire'), ('cheque', 'check'), ('storey', 'story'),
         ('practised', 'practiced'), ('centr', 'centre'), ('colur', 'colour'), ('travel', 'travelled'), ('organism', 'organise'),
         ('flower', 'flour'), ('meat', 'meet'), ('', 'centre'),
         ('metre', 'meter'), ('metres', 'meters'),  # a gas meter is never a metre
         ('humourous', 'humorous'), ('vigourous', 'vigorous'), ('rigourous', 'rigorous'), ('glamourous', 'glamorous'),
         ('centeral', 'central'), ('fiberous', 'fibrous')]  # misspellings, not British ones (review 12-01)


class SpellingTests(unittest.TestCase):
    def test_variants_right_and_others_not(self):
        for typed, want in RIGHT:
            self.assertEqual(S.same(typed, want), 'variant', (typed, want))
        for typed, want in WRONG:
            self.assertIsNone(S.same(typed, want), (typed, want))
        self.assertEqual(S.same('centre', 'centre'), 'exact')
        self.assertEqual(S.same_words(['city', 'center'], ['city', 'centre']), 'variant')
        self.assertEqual(S.same_words(['city', 'centre'], ['city', 'centre']), 'exact')
        self.assertIsNone(S.same_words(['city'], ['city', 'centre']))
        self.assertTrue(S.only_spelling('the city center', 'the city centre'))
        self.assertFalse(S.only_spelling('I go there', 'I went there'))
        self.assertFalse(S.only_spelling('a tyre', 'a tire'))  # tire may be tired: a real correction

    def test_every_listed_word_is_in_the_dictionary(self):
        root = Path(app.ROOT) / 'corpus_data'
        words = set(json.loads((root / 'dictionary-flow.json').read_text(encoding='utf-8'))['words'])
        words |= set(json.loads((root / 'ecdict-flow.json').read_text(encoding='utf-8'))['words'])
        for z in S.IZE:  # the -ize verbs come from the dictionary (globalize: its globalization)
            self.assertTrue(z in words or z[:-1] + 'ation' in words, z)
        for p in S.PAIRS + S.ONE_WAY:  # each pair: one of its spellings at least (learnt / learned: the verb)
            br, am = p.split(':')
            self.assertTrue(br in words or am in words or am.endswith('ed') and am[:-2] in words, p)
        for w in S.DOUBLE_L:
            self.assertTrue(w in words, w)
        for z in ('size', 'seize', 'prize', 'capsize', 'maize'):  # no -ise spelling
            self.assertNotIn(z, S.IZE)

    def node(self, js):
        if not shutil.which('node'):
            self.skipTest('no node')
        return json.loads(subprocess.run(['node', '-e', (SRC / '07-spelling.js').read_text(encoding='utf-8') + js],
                                         capture_output=True, text=True, check=True).stdout)

    def test_page_has_the_same_list_and_answers(self):
        got = self.node('console.log(JSON.stringify([[...SPELL.both], [...SPELL.expected], [...SPELL.doubleL].sort(), SPELL.sufs]));')
        both, expected, double, sufs = got
        self.assertEqual(dict(both), S.BOTH)
        self.assertEqual(dict(expected), S.EXPECTED)
        self.assertEqual(double, sorted(S.DOUBLE_L))
        self.assertEqual(sorted(sufs), sorted(S.SUFFIXES))
        self.assertEqual([len(x) for x in sufs], sorted((len(x) for x in sufs), reverse=True))  # longest first, as S.SUFFIXES
        pairs = RIGHT + WRONG + [('centre', 'centre'), ('organisational', 'organizational'), ('colours', 'colors')]
        got = self.node(f'console.log(JSON.stringify({json.dumps(pairs)}.map(([a, b]) => spellSame(a, b))));')
        self.assertEqual(got, [S.same(a, b) or '' for a, b in pairs])
        got = self.node('console.log(JSON.stringify([spellWords(["city", "center"], ["city", "centre"]), spellWords(["city"], ["city", "centre"]),'
                        ' spellNote("centre", "center"), spellNote("color", "colour")]));')
        self.assertEqual(got, ['variant', '', '英式拼法 centre、美式拼法 center 都对', '英式拼法 colour、美式拼法 color 都对'])

    def test_dictation_on_the_page(self):
        """听写 (21-study-listen.js wordDiff): the owner's screenshot, 「city center」 for the text's centre."""
        src = (SRC / '21-study-listen.js').read_text(encoding='utf-8')
        fns = (re.search(r'    function wordDiff\(.*?\n    }\n', src, re.S).group(0) + re.search(r'    const altNote = .*?\n', src).group(0)
               + re.search(r'    const wordsHTML = .*?\n', src).group(0))
        target = 'Since June, there has been a new bus from the city centre to Calder Bay.'
        typed = 'Since june there have been a new bus from the city center to calter bay'
        out = self.node('const esc = s => s;' + fns + f'const ws = wordDiff({json.dumps(target)}, {json.dumps(typed)});'
                        'console.log(JSON.stringify([ws, altNote(ws), wordsHTML(ws), wordDiff("It’s cheaper.", "it\'s cheaper")]));')
        ws, note, html, apos = out
        self.assertEqual([w['w'] for w in ws if not w['ok']], ['has', 'Calder'])  # June and the comma: case and punctuation never count
        self.assertEqual([w for w in ws if w.get('alt')], [{'w': 'centre', 'ok': True, 'alt': 'center'}])
        self.assertEqual(ws[1], {'w': 'June', 'ok': True})  # the text's own word shown
        self.assertIn('英式拼法 centre、美式拼法 center 都对', note)
        self.assertIn('class="ok alt">centre<', html)  # right, not red
        self.assertTrue(all(w['ok'] for w in apos))  # it’s typed as it's
        self.assertIn("'英式拼法 {x}、美式拼法 {x} 都对'", (SRC / '01-en-study.js').read_text(encoding='utf-8'))
        self.assertIn('.wdiff .alt{', (SRC / '40-listen.css').read_text(encoding='utf-8'))

    def test_review_spell_and_fix_take_the_other_spelling(self):
        src = (SRC / '60-review.js').read_text(encoding='utf-8')
        self.assertIn("r = !got ? 'again' : same ? 'good'", src)  # 拼写: spellWords decides 拼对了
        self.assertIn('spellWords(words(v), words(c.text))', src)
        self.assertIn("wanted.map(w => spellWords(norm(v).split(' '), norm(w).split(' ')))", src)  # 改错 (and B2's 换语境: each answer it takes)
        self.assertEqual(src.count('spellNote('), 2)

    def test_server_checkers(self):
        import next_service as nx
        import foundation_service as fd
        ws = nx.compare_words('The city centre is busy.', 'the city center is busy')
        self.assertTrue(all(w['ok'] for w in ws))
        self.assertEqual([w for w in ws if w.get('alt')], [{'w': 'centre', 'ok': True, 'alt': 'center'}])
        self.assertEqual([w['ok'] for w in nx.compare_words('Wait an hour.', 'wait a hor')], [True, False, False])
        self.assertTrue(fd.same('My favorite color is gray!', 'My favourite colour is grey.'))
        self.assertFalse(fd.same('My favorite color is blue.', 'My favourite colour is grey.'))


if __name__ == '__main__':
    unittest.main()
