"""从 PDF 导入 (B4, 2026-12-15): the PDF is read in the browser by pdf.js (public/pdfjs-<version>, 71-import-pdf.js). Here: the library
is the file that was checked, the option that stops CVE-2024-4367 is on every call, and lines become paragraphs. What the
page does, and the malicious font itself, are in tools/test_pdf_import.py (a browser)."""
import hashlib, json, re, shutil, subprocess, sys, threading, unittest, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app

PUBLIC = Path(__file__).resolve().parents[1] / 'public'
LIB = PUBLIC / f'pdfjs-{app.PDFJS}'
SRC = PUBLIC / 'src/next'
JS = SRC / '71-import-pdf.js'


def run_js(expr):
    if not shutil.which('node'):
        raise unittest.SkipTest('no node')
    src = JS.read_text(encoding='utf-8')
    prog = src[src.index('  function pdfLines('):src.index('  function pdfError(')] + f'\nprocess.stdout.write(JSON.stringify({expr}));'
    return json.loads(subprocess.run(['node', '-e', prog], capture_output=True, text=True, check=True).stdout)


def item(text, x, y, h=12, width=None, eol=False, turn=None):
    return {'str': text, 'transform': turn or [h, 0, 0, h, x, y], 'width': width if width is not None else len(text) * h / 2, 'height': h, 'hasEOL': eol}


def line(text, y, x=72, r=400, h=12):
    return {'t': text, 'x': x, 'r': r, 'y': y, 'h': h}


class LibraryTests(unittest.TestCase):
    def test_the_files_are_the_ones_the_notice_names(self):
        notice = (LIB / 'NOTICE.txt').read_text(encoding='utf-8')
        named = re.findall(r'^([0-9a-f]{64})  (\S+)', notice, re.M)
        self.assertEqual({n for _, n in named}, {'pdf.min.js', 'pdf.worker.min.js', 'LICENSE.txt'})
        for want, name in named:
            self.assertEqual(hashlib.sha256((LIB / name).read_bytes()).hexdigest(), want, name)
        self.assertIn('Apache License', (LIB / 'LICENSE.txt').read_text(encoding='utf-8'))

    def test_one_version_everywhere(self):
        self.assertIn(f"const PDFJS = '{app.PDFJS}'", JS.read_text(encoding='utf-8'))
        self.assertIn(f'(pdfjs-dist) {app.PDFJS},', (LIB / 'NOTICE.txt').read_text(encoding='utf-8'))

    def test_every_getDocument_turns_eval_off(self):
        """CVE-2024-4367: without isEvalSupported: false a font in a PDF can run script in the page."""
        calls = []
        for f in [*SRC.glob('*.js'), *PUBLIC.glob('*.js')]:
            if f.name == 'next.js':
                continue  # the parts joined
            code = re.sub(r'/\*.*?\*/|//[^\n]*', '', f.read_text(encoding='utf-8'), flags=re.S)
            for m in re.finditer(r'getDocument\b', code):
                calls.append((f.name, code[m.start():m.start() + 200].split(';')[0]))
        self.assertTrue(calls)
        for name, call in calls:
            self.assertRegex(call, r'^getDocument\(\{[^}]*\bisEvalSupported: false\b', name)

    def test_the_policy_gives_no_eval(self):
        self.assertIn("script-src 'self';", app.csp())
        self.assertNotIn('unsafe', app.csp())

    def test_the_site_serves_it(self):
        srv = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        for f in sorted(LIB.iterdir()):
            with self.subTest(f.name), urllib.request.urlopen(f'http://127.0.0.1:{srv.server_port}/{LIB.name}/{f.name}') as r:
                self.assertEqual(r.read(), f.read_bytes())
                self.assertIn('javascript' if f.suffix == '.js' else 'text/plain', r.headers['Content-Type'])
                self.assertEqual(r.headers['Cache-Control'], 'public, max-age=31536000, immutable' if f.name.startswith('pdf.') else 'no-cache')

    def test_the_first_page_does_not_load_it(self):
        self.assertNotIn('pdfjs', (PUBLIC / 'next.html').read_text(encoding='utf-8'))
        self.assertNotIn('pdfjs', (PUBLIC / 'sw.js').read_text(encoding='utf-8'))


class TextTests(unittest.TestCase):
    def test_items_become_lines(self):
        got = run_js('pdfLines(%s)' % json.dumps([
            item('The bus', 72, 700, width=40), item('was', 116, 700, width=18), item(' late', 134, 700, width=24, eol=True),
            item('again.', 72, 685, width=30), item('DRAFT', 300, 400, turn=[8, 8, -8, 8, 300, 400]), item('Next', 72, 670, width=24)]))
        self.assertEqual([x['t'] for x in got], ['The bus was late', 'again.', 'Next'])

    def test_a_raised_note_number_stays_on_its_line(self):
        got = run_js('pdfLines(%s)' % json.dumps([item('sleep', 72, 700, width=30), item('2', 102, 705, h=7, width=4), item(' matters.', 106, 700, width=50)]))
        self.assertEqual([x['t'] for x in got], ['sleep2 matters.'])

    def body(self, here, *near, n=2):
        """pdfBody of page n; near: the pages after it. → the words kept, and those listed under the page instead"""
        got = run_js('pdfBody(%s, %d, %s)' % (json.dumps(here), n, json.dumps([{'n': n + i, 'lines': p} for i, p in enumerate(near, 1)])))
        return tuple([x['t'] for x in got[k]] for k in ('body', 'top', 'foot'))

    def test_page_numbers_and_repeated_headers_go(self):
        def page(n, text):  # the last line of the text is on both pages, but not in the same place
            return [line('Travel Stories', 810), line(text, 700), line('In 2019 we left.', 685 - 15 * n), line(f'{n}', 30)]
        self.assertEqual(self.body(page(12, 'One text.'), page(13, 'Another text.')), (['One text.', 'In 2019 we left.'], ['Travel Stories'], []))
        self.assertEqual(self.body(page(2, 'One text.')), (['Travel Stories', 'One text.', 'In 2019 we left.'], [], []))  # no page to compare with
        for form in ('Page {}', '{}/10', 'Page {} of 10', '- {} -'):
            self.assertEqual(self.body([line('Text.', 700), line(form.format(2), 30)], [line('More.', 700), line(form.format(3), 30)]), (['Text.'], [], []), form)

    def test_titles_that_differ_by_a_number_stay(self):
        """Q1 on #946: workbooks and exam papers number their titles, one on each page."""
        self.assertEqual(self.body([line('Passage 1', 810), line('Text.', 700)], [line('Passage 2', 810), line('More.', 700)]), (['Passage 1', 'Text.'], [], []))
        self.assertEqual(self.body([line('Unit 3', 810), line('Exercise 1', 790), line('Text.', 700)], [line('Unit 4', 810), line('Exercise 2', 790), line('More.', 700)]),
                         (['Unit 3', 'Exercise 1', 'Text.'], [], []))

    def test_instructions_on_every_page_are_listed_not_lost(self):
        here = [line('Read the text and answer.', 810), line('Text.', 700), line('Turn over', 30)]
        self.assertEqual(self.body(here, [line('Read the text and answer.', 810), line('More.', 700), line('Turn over', 30)]),
                         (['Text.'], ['Read the text and answer.'], ['Turn over']))

    def test_a_year_at_the_end_of_a_page_stays(self):
        here = [line('He was born in', 45), line('1984', 30)]
        for after in ([line('More.', 700), line('2', 30)], [line('More.', 700)], [line('He died in', 45), line('2019', 30)]):
            self.assertEqual(self.body(here, after)[0], ['He was born in', '1984'])
        self.assertEqual(self.body(here)[0], ['He was born in', '1984'])

    def test_lines_become_paragraphs(self):
        lines = [line('A Walk Home', 760, h=18), line('I decided to walk instead. It took twenty minutes of infor-', 730),
                 line('mation and the weather was lovely. I saw', 715), line('a fox.', 700, r=110), line('The next day it rained, so I took the bus and', 685),
                 line('read a book.', 670, r=140), line('After that I stayed in.', 640)]
        self.assertEqual(run_js('pdfParas(%s)' % json.dumps(lines)), [
            'A Walk Home', 'I decided to walk instead. It took twenty minutes of infor-\nmation and the weather was lovely. I saw a fox.',
            'The next day it rained, so I took the bus and read a book.', 'After that I stayed in.'])

    def test_a_sentence_goes_on_in_the_next_column(self):
        lines = [line('The left column ends in the', 60), line('middle of a sentence.', 700, x=320, r=560), line('12', 685), line('一段中文。', 670)]
        self.assertEqual(run_js('pdfParas(%s)' % json.dumps(lines))[0], 'The left column ends in the middle of a sentence. 12 一段中文。')

    def test_paragraphs_join_across_pages(self):
        self.assertEqual(run_js("pdfJoin(['First one.', 'It goes on over', 'the page.', 'Last.'])"), 'First one.\n\nIt goes on over the page.\n\nLast.')

    def test_the_server_mends_a_cut_word(self):
        import import_service as imp
        self.assertEqual(imp.layout('We need more infor-\nmation about it.'), 'We need more information about it.')


if __name__ == '__main__':
    unittest.main()
