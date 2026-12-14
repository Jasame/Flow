"""自然分段 (the owner, 2026-11-28: 「自然分段，包括粘贴过来的内容，要识别格式并分段」): what a learner pastes into
我的文章 is read for its format (import_service.layout: blank lines, single lines, an email, a dialogue, a list, headings,
lines a PDF or a web page wrapped, Windows line ends and stray spaces), its sentences know where a paragraph begins
(next_service.paragraph_starts, and the page's splitSentences splits the same way), and 读 / 听 / 轻松读 show the
paragraphs with the sentences as they were (✦, word taps, read-along). Flow's own texts carry the editor's paragraphs
(5.12, 2026-12-15: blank lines between the recorded sentences), never split at view time."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
import app
import import_service as imp
import next_service as nx

SRC = Path(app.ROOT) / 'public' / 'src' / 'next'

# realistic pastes, each with what it becomes (\n\n a paragraph, \n a line of its own, a space where a wrap is joined)
SAMPLES = {
    'blank lines (a blog post)': (
        'Why We Sleep\n\nMost adults need seven to nine hours of sleep a night. Yet many of us get far less, and we rarely notice the cost.'
        '\n\n\nDuring deep sleep the brain clears out waste.   It also stores what we learned during the day.\n\nSo the next time you stay up late, think twice.',
        'Why We Sleep\n\nMost adults need seven to nine hours of sleep a night. Yet many of us get far less, and we rarely notice the cost.'
        '\n\nDuring deep sleep the brain clears out waste. It also stores what we learned during the day.\n\nSo the next time you stay up late, think twice.'),
    'single line breaks (a notes app)': (
        "I moved to Leeds in March.\nThe first weeks were hard because I didn't know anyone.\nThen I joined a running club and everything changed.\n"
        'Now I run with them every Saturday morning.',
        "I moved to Leeds in March.\n\nThe first weeks were hard because I didn't know anyone.\n\nThen I joined a running club and everything changed.\n\n"
        'Now I run with them every Saturday morning.'),
    'an email with Windows line ends': (
        'Dear Ms Lee,\r\n\r\nThank you for your email. I am happy to confirm the meeting on Friday at 10 a.m.\r\n'
        'Please let me know if you need anything else before then.\r\n\r\nKind regards,\r\nTom Chen',
        'Dear Ms Lee,\n\nThank you for your email. I am happy to confirm the meeting on Friday at 10 a.m.\n'
        'Please let me know if you need anything else before then.\n\nKind regards,\nTom Chen'),
    'an email without blank lines': (
        'Hi Daniel,\nThanks for sending the slides so quickly. I have added two charts to the last part.\nCould you check them before Monday?\nBest wishes,\nMei',
        'Hi Daniel,\n\nThanks for sending the slides so quickly. I have added two charts to the last part.\n\nCould you check them before Monday?\n\nBest wishes,\nMei'),
    'a dialogue': (
        'Anna: Have you finished the report yet?\nBen: Almost. I just need to check the numbers.\nAnna: Great. Can you send it by five?\nBen: Sure, no problem.',
        'Anna: Have you finished the report yet?\nBen: Almost. I just need to check the numbers.\nAnna: Great. Can you send it by five?\nBen: Sure, no problem.'),
    'a heading and two lists': (
        'How to Prepare for an Interview\n\nBefore the day:\n- Read about the company.\n- Practise your answers out loud\n- Choose your clothes the night before.\n\n'
        'On the day:\n1. Arrive ten minutes early.\n2. Turn off your phone.\n3. Smile and make eye contact.',
        'How to Prepare for an Interview\n\nBefore the day:\n- Read about the company.\n- Practise your answers out loud\n- Choose your clothes the night before.\n\n'
        'On the day:\n1. Arrive ten minutes early.\n2. Turn off your phone.\n3. Smile and make eye contact.'),
    'a heading over its text, no blank line': (
        'A Quieter City\nThe council has voted to close three streets to cars. The change starts in May.',
        'A Quieter City\n\nThe council has voted to close three streets to cars. The change starts in May.'),
    'a PDF: wrapped lines, hyphens, an indented paragraph': (
        'Scientists have long wondered why some birds migrate at night. A new study sug-\n'
        'gests that the cooler air saves energy on long flights, and that the stars help\n'
        'them keep their direction. The researchers followed more than two hundred\nwell-\n'
        'known songbirds across Europe over three years.\n'
        '    In the second part of the study, the team looked at fos-\n'
        'sil records to see how old this habit might be. They found that night flying\nis probably millions of years old.',
        'Scientists have long wondered why some birds migrate at night. A new study suggests that the cooler air saves energy on long '
        'flights, and that the stars help them keep their direction. The researchers followed more than two hundred well-known songbirds '
        'across Europe over three years.\n\nIn the second part of the study, the team looked at fossil records to see how old this habit '
        'might be. They found that night flying is probably millions of years old.'),
    'a web page: no-break spaces, tabs, invisible characters': (
        'The city council has approved a new plan to reduce traffic in the centre.  From next year, cars will​ not be allowed on three '
        'main streets.\n\tLocal shops are worried that fewer people will visit.\n\nThe council says buses will run more often.﻿',
        'The city council has approved a new plan to reduce traffic in the centre. From next year, cars will not be allowed on three '
        'main streets.\nLocal shops are worried that fewer people will visit.\n\nThe council says buses will run more often.'),
    'one paragraph stays one': (
        'Recent observations suggest both reasons matter. On cloudy nights, birds seem to rely on other cues.',
        'Recent observations suggest both reasons matter. On cloudy nights, birds seem to rely on other cues.'),
}


def node(js):
    if not shutil.which('node'):
        raise unittest.SkipTest('no node')
    return json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)


class LayoutTests(unittest.TestCase):
    def test_each_format(self):
        for name, (pasted, want) in SAMPLES.items():
            self.assertEqual(imp.layout(pasted), want, name)
            self.assertEqual(imp.layout(want), want, name)  # saved once, the same again

    def test_sentences_and_paragraphs(self):
        parts = lambda name: nx._sentence_parts(SAMPLES[name][1])
        self.assertEqual(parts('a heading and two lists'), [
            ('How to Prepare for an Interview', 0), ('Before the day:', 2), ('- Read about the company.', 1),
            ('- Practise your answers out loud', 1), ('- Choose your clothes the night before.', 1), ('On the day:', 2),
            ('1. Arrive ten minutes early.', 1), ('2. Turn off your phone.', 1), ('3. Smile and make eye contact.', 1)])  # 1. never a sentence
        self.assertEqual(parts('an email with Windows line ends'), [
            ('Dear Ms Lee,', 0), ('Thank you for your email.', 2), ('I am happy to confirm the meeting on Friday at 10 a.m.', 0),
            ('Please let me know if you need anything else before then.', 1), ('Kind regards,\nTom Chen', 2)])
        self.assertEqual([nl for _, nl in parts('a PDF: wrapped lines, hyphens, an indented paragraph')], [0, 0, 0, 2, 0])
        body = SAMPLES['a dialogue'][1]
        self.assertEqual((nx.line_starts(body), nx.paragraph_starts(body)), ([1, 3, 5], []))
        self.assertEqual(nx.sentences('We start at 9 a.m. Please be on time.\n\nDr. Smith will lead.'),
                         ['We start at 9 a.m.', 'Please be on time.', 'Dr. Smith will lead.'])
        self.assertEqual(nx.paragraph_starts('Hello there. How are you?'), [])

    def test_page_splits_the_same(self):
        """The page's splitSentences (30-lookup.js; no lookbehind, for Safari 15) gives the server's sentences."""
        src = (SRC / '30-lookup.js').read_text(encoding='utf-8')
        fn = re.search(r'  const SENT_NO_END.*?\n  function splitSentences.*?\n  }\n', src, re.S).group(0)
        self.assertNotIn('(?<', fn)
        bodies = [w for _, w in SAMPLES.values()] + ['Tips:\n- Sleep early\n- Eat well. Really.\n\nGood luck!', 'a) one thing\nb) another. Done.']
        got = node(fn + f'console.log(JSON.stringify({json.dumps(bodies)}.map(splitSentences)));')
        self.assertEqual(got, [nx.sentences(b) for b in bodies])


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'p.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute("INSERT INTO users(username,password) VALUES('learner','h')"); self.c.commit()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def test_a_pasted_pdf_is_studied_in_its_paragraphs(self):
        pasted = SAMPLES['a PDF: wrapped lines, hyphens, an indented paragraph'][0].replace('\n', '\r\n')
        pid = imp.save(self.c, 1, {'title': 'Night birds', 'text': pasted})[0]['id']
        m = nx.material(self.c, 1, pid)[0]
        self.assertEqual(len(m['sentences']), 5)
        self.assertIn('A new study suggests that', m['sentences'][1])  # sug- / gests one word again
        self.assertEqual((m['breaks'], m['paras']), ([3], [3]))
        self.assertTrue(m['sentences'][3].startswith('In the second part'))

    def test_flow_texts_keep_their_sentences_in_paragraphs(self):
        """A built-in material's paragraphs (5.12, 2026-12-15: written by the editor into the corpus files, never by AI
        at view time) are blank lines between its sentences: the sentences are those of the text in one block."""
        rows = self.c.execute('SELECT id, content FROM lab_packs').fetchall()
        self.assertGreater(len(rows), 200)
        for r in rows:
            body = json.loads(r['content']).get('body') or ''
            self.assertEqual(nx.sentences(body), nx.sentences(' '.join(body.split('\n\n'))), r['id'])
            self.assertEqual(nx.line_starts(body), nx.paragraph_starts(body), r['id'])  # every new line begins a paragraph

    def test_corpus_check_takes_blank_line_paragraphs_only(self):
        import corpus_validate as cv
        pack = json.loads((Path(app.ROOT) / 'corpus_data' / 'v5' / 'EXAMPLE.science.B2.json').read_text(encoding='utf-8'))
        pack = pack[0] if isinstance(pack, list) else pack.get('packs', [pack])[0]
        theme, cefr = pack['theme'], pack['cefr']
        one = cv.check_pack(dict(pack), theme, cefr, {})[0]
        s = nx.sentences(pack['body'])
        two = cv.check_pack({**pack, 'body': ' '.join(s[:3]) + '\n\n' + ' '.join(s[3:])}, theme, cefr, {})[0]
        bad = cv.check_pack({**pack, 'body': ' '.join(s[:3]) + '\n' + ' '.join(s[3:])}, theme, cefr, {})[0]
        msg = 'body 必须是字符串，分段只能用一个空行（\\n\\n）'
        self.assertNotIn(msg, one); self.assertNotIn(msg, two); self.assertIn(msg, bad)


class PageTests(unittest.TestCase):
    def test_read_page_marks_a_paragraph(self):
        src = (SRC / '22-study-read.js').read_text(encoding='utf-8')
        fns = ((SRC / '29-paras.js').read_text(encoding='utf-8') + re.search(r'    function emailLines\(.*?\n    }\n', src, re.S).group(0)
               + re.search(r'    function sentenceHTML\(.*?\n    }\n', src, re.S).group(0))
        ls = nx.sentences(SAMPLES['an email with Windows line ends'][1])
        js = ('const wordSpans = (s, c, a) => `<span class="w"${a}>${s}</span>`, wordClass = null, sentZh = () => "", PREF_IO = {paras: {get: () => null}};'
              f'let m = {{breaks: [1, 3, 4], paras: [1, 4], variant: null}}, st = {{}};' + fns
              + f'const ls = {json.dumps(ls)}; const a = ls.map((s, i) => sentenceHTML(s, i, ls));'
              'm.variant = {level: "B1", auto_paras: [2]}; const b = ls.map((s, i) => sentenceHTML(s, i, ls)); console.log(JSON.stringify([a, b]));')
        orig, variant = node(js)
        cls = lambda h: re.match(r'<span class="([^"]*)"', h).group(1)
        self.assertEqual([cls(h) for h in orig], ['sent', 'sent turn para', 'sent', 'sent turn', 'sent turn para'])
        self.assertEqual([h.count('data-ex=') for h in orig], [1] * 5)  # ✦ on every sentence still
        self.assertEqual([i for i,h in enumerate(variant) if 'para' in cls(h)], [2])

    def test_listen_and_easy_reading_and_styles(self):
        listen = (SRC / '21-study-listen.js').read_text(encoding='utf-8')
        self.assertIn("i && textParas(st.showOriginal ? m : m.variant || m).includes(i) ? ' para' : ''", listen)  # m.paras and 自动分段 (29-paras.js)
        self.assertIn("k && textParas(m.variant || m).includes(k) ? ' para' : ''", (SRC / '44-easy.js').read_text(encoding='utf-8'))
        css = (SRC / '70-input-devices.css').read_text(encoding='utf-8')
        for rule in ('.sent.para::before{', '.lines .line.para{', '.easy-reader .s.para::before{'):
            self.assertIn(rule, css)


if __name__ == '__main__':
    unittest.main()
