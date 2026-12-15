"""从 PDF 导入 (71-import-pdf.js, public/pdfjs-<version>) in a real browser: made-up PDFs, intercepted requests only.

CVE-2024-4367: pdf.js before 4.2.67 runs script hidden in a font's FontMatrix unless isEvalSupported is false. evil_font()
is a harmless one of our own: all its script does is set window.flowPdfRan. The first test shows that it does run with the
option left out (so the fixture is a real one), the next that it does not with the option off."""
import json
import re
import struct
import sys
import unittest
import zlib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from quiet import silent

import test_journey_import as journey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'flow'))
import app  # the site's own Content-Security-Policy

LIB = f'/pdfjs-{app.PDFJS}/'
PDFJS = ROOT / f'flow/public{LIB}'
ONE = ['The bus was late again this morning. Nobody at the stop', 'seemed surprised, and a woman next to me said that it',
       'happens every week when it rains.']
TWO = ['I decided to walk instead. It took twenty minutes, but', 'the weather was lovely and I saw a fox by the river,',
       'so I might walk again tomorrow.']
THREE = ['My private notes are on this page and I will not choose', 'them. They must stay on this device, whatever happens',
         'to the rest of the file.']


def tiny_ttf():
    """A TrueType font with one drawn glyph, for the letter A. Its own units are 0, so pdf.js takes the PDF's FontMatrix."""
    glyph = struct.pack('>hhhhh', 1, 0, 0, 500, 700) + struct.pack('>HH', 2, 0) + bytes([1, 1, 1]) + struct.pack('>hhh', 0, 500, -250) + struct.pack('>hhh', 0, 0, 700)
    glyph += b'\0' * (-len(glyph) % 4)
    cmap = struct.pack('>HHHHI', 0, 1, 1, 0, 12) + struct.pack('>HHH', 0, 262, 0) + bytes(1 if i == 65 else 0 for i in range(256))
    tables = {
        b'OS/2': struct.pack('>HhHHH', 1, 500, 400, 5, 0) + struct.pack('>11h', *[0] * 11) + b'\0' * 10 + b'\0' * 16 + b'FLOW' + struct.pack('>HHHhhhHH', 64, 65, 65, 700, 0, 0, 700, 0) + b'\0' * 8,
        b'cmap': cmap,
        b'glyf': glyph,
        b'head': struct.pack('>IIIIHHQQhhhhHHhhh', 0x10000, 0x10000, 0, 0x5F0F3CF5, 0, 0, 0, 0, 0, 0, 500, 700, 0, 8, 2, 1, 0),
        b'hhea': struct.pack('>IhhhHhhhhhhhhhhhH', 0x10000, 700, 0, 0, 600, 0, 0, 500, 1, 0, 0, 0, 0, 0, 0, 0, 2),
        b'hmtx': struct.pack('>HhHh', 600, 0, 600, 0),
        b'loca': struct.pack('>III', 0, 0, len(glyph)),
        b'maxp': struct.pack('>IHHHHHHHHHHHHHH', 0x10000, 2, 3, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0),
        b'name': struct.pack('>HHH', 0, 0, 6),
        b'post': struct.pack('>IIhhIIIII', 0x30000, 0, 0, 0, 0, 0, 0, 0, 0),
    }
    head, body, at = struct.pack('>IHHHH', 0x10000, len(tables), 128, 3, len(tables) * 16 - 128), b'', 12 + 16 * len(tables)
    for tag, data in sorted(tables.items()):
        head += tag + struct.pack('>III', 0, at + len(body), len(data))
        body += data + b'\0' * (-len(data) % 4)
    return head + body


def evil_font():
    """(the font's dictionary, its other objects): a FontMatrix whose last number is a piece of script."""
    return (b'<< /Type /Font /Subtype /TrueType /BaseFont /Flow /FirstChar 65 /LastChar 65 /Widths [600] /Encoding /WinAnsiEncoding '
            b'/FontDescriptor %d 0 R /FontMatrix [0.001 0 0 0.001 0 (0\\); window.flowPdfRan = true; \\(0)] >>')


def pdf(pages, evil=False, extra=b''):
    """pages: lists of paragraphs (lists of lines); [] is a page with no text, as a scan is. evil: the last page also draws
    an A in evil_font()."""
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'', b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>']

    def add(o):
        objs.append(o)
        return len(objs)

    def stream(d, more=b''):
        z = zlib.compress(d)
        return b'<< /Length %d /Filter /FlateDecode%s >>\nstream\n' % (len(z), more) + z + b'\nendstream'
    font = b''
    if evil:
        ttf = tiny_ttf()
        ff = add(stream(ttf, b' /Length1 %d' % len(ttf)))
        fd = add(b'<< /Type /FontDescriptor /FontName /Flow /Flags 32 /FontBBox [0 0 500 700] /ItalicAngle 0 /Ascent 700 /Descent 0 '
                 b'/CapHeight 700 /StemV 80 /FontFile2 %d 0 R >>' % ff)
        font = b' /F2 %d 0 R' % add(evil_font() % fd)
    kids = []
    for n, paras in enumerate(pages):
        out, y = [], 780
        if paras:
            out.append(b'BT /F1 9 Tf 72 810 Td (Travel Stories) Tj ET')
            out.append(b'BT /F1 9 Tf 300 30 Td (%d) Tj ET' % (n + 1))
        for para in paras:
            for line in para:
                esc = re.sub(r'([()\\])', r'\\\1', line).encode('latin-1')
                out.append(b'BT /F1 12 Tf 72 %d Td (%s) Tj ET' % (y, esc))
                y -= 15
            y -= 15
        if evil and n == len(pages) - 1:
            out.append(b'BT /F2 40 Tf 72 100 Td (A) Tj ET')
        c = add(stream(b'\n'.join(out) or b' '))
        kids.append(add(b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R /Resources << /Font << /F1 3 0 R%s >> >> >>' % (c, font)))
    objs[1] = b'<< /Type /Pages /Count %d /Kids [%s] >>' % (len(kids), b' '.join(b'%d 0 R' % k for k in kids))
    out, at = b'%PDF-1.7\n', []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += b'%d 0 obj\n' % i + o + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1) + b''.join(b'%010d 00000 n \n' % a for a in at)
    return out + b'trailer\n<< /Size %d /Root 1 0 R%s >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, extra, xref)


LOCKED = b' /ID [<00112233445566778899aabbccddeeff> <00112233445566778899aabbccddeeff>] /Encrypt << /Filter /Standard /V 1 /R 2 /Length 40 /P -44 /O <' + b'5a' * 32 + b'> /U <' + b'a5' * 32 + b'> >>'
# what Safari 15.0 has not got (tools/check_compat.py): pdf.js's legacy build must bring its own
SAFARI_15 = """for (const k of ['at', 'findLast', 'findLastIndex', 'toSorted', 'toReversed', 'toSpliced', 'with']) delete Array.prototype[k];
  delete String.prototype.at; delete Object.hasOwn; delete Object.groupBy; delete Map.groupBy; delete Promise.withResolvers; delete Promise.try;
  delete Object.getPrototypeOf(Int8Array.prototype).at; delete Object.getPrototypeOf(Int8Array.prototype).findLast;
  for (const k of ['union', 'intersection', 'difference', 'symmetricDifference', 'isSubsetOf', 'isSupersetOf', 'isDisjointFrom']) delete Set.prototype[k];
  delete globalThis.structuredClone; delete globalThis.OffscreenCanvas;\n"""


class Pdf(journey.Journey):
    def setUp(self):
        super().setUp()
        self.asked, self.sent, self.worker_first = [], [], ''
        self.page.on('request', lambda r: self.asked.append(urlpath(r.url)))

    def tearDown(self):
        for route in self.pending:  # requests held open by Journey: answer them before the page goes
            route.abort()
        self.pending.clear()
        super().tearDown()

    def respond(self, route):
        path = urlpath(route.request.url)
        if route.request.method == 'POST':
            self.sent.append((path, route.request.post_data or ''))
        if path == '/':
            return route.fulfill(content_type='text/html', body=journey.HTML, headers={'Content-Security-Policy': app.csp()})
        if path == '/next.js':
            return route.fulfill(content_type='text/javascript', body=journey.JS.replace(
                'S.home={session:{user:S.user}}', 'S.home={session:{user:S.user,import_files:true}}'))
        if path.startswith(LIB):
            body = (PDFJS / path[len(LIB):]).read_text(encoding='utf-8')
            return route.fulfill(content_type='text/javascript', body=(self.worker_first if path == LIB + 'worker.js' else '') + body)
        if path == '/bare':
            return route.fulfill(content_type='text/html', body=f'<!doctype html><title>bare</title><script src="{LIB}pdf.min.js"></script>')
        return super().respond(route)

    def choose(self, data, name='My trip.pdf'):
        self.page.set_input_files('#impPdf input[type=file]', {'name': name, 'mimeType': 'application/pdf', 'buffer': data})

    def note(self):
        return self.page.locator('#impPdf [data-pdf-note]')

    def drawn(self, options):
        """Draws a page of the malicious PDF on a page of its own, without the site's policy: did its script run?"""
        self.page.goto('https://flow.invalid/bare')
        return self.page.evaluate("""async ([bytes, options, lib]) => {
          pdfjsLib.GlobalWorkerOptions.workerSrc = lib + 'pdf.worker.min.js';
          const doc = await pdfjsLib.getDocument(Object.assign({ data: new Uint8Array(bytes), disableFontFace: true }, options)).promise;
          const page = await doc.getPage(1), viewport = page.getViewport({ scale: 1 }), c = document.createElement('canvas');
          c.width = viewport.width; c.height = viewport.height;
          await page.render({ canvasContext: c.getContext('2d'), viewport }).promise.catch(() => {});
          return window.flowPdfRan === true;
        }""", [list(pdf([[ONE]], evil=True)), options, LIB])

    def test_the_malicious_font_is_a_real_one(self):
        self.assertTrue(self.drawn({}), 'without isEvalSupported: false the script in the font runs (CVE-2024-4367)')

    def test_the_option_stops_the_malicious_font(self):
        self.assertFalse(self.drawn({'isEvalSupported': False}))

    def import_two_of_three(self):
        p = self.page
        self.open('import')
        self.assertFalse([a for a in self.asked if a.startswith('/pdfjs')], 'pdf.js waits until a PDF is chosen')
        self.choose(pdf([[ONE, TWO], [THREE]], evil=True))
        rows = p.locator('.pdf-p')
        expect(rows).to_have_count(3)
        expect(rows.nth(2)).to_have_text('Travel Stories')  # on both pages: listed last, unticked
        expect(rows.nth(0)).to_have_text(' '.join(ONE))  # its lines joined
        expect(rows.nth(1)).to_have_text(' '.join(TWO))
        use = p.locator('.pdf-pick [data-use]')
        expect(use).to_be_disabled()
        rows.nth(0).click()
        expect(use).to_be_disabled()  # under 200 characters
        rows.nth(1).click()
        expect(use).to_be_enabled()
        p.click('.pdf-pick [data-go="1"]')
        expect(rows).to_have_count(3)  # the A of the malicious font, and the header
        expect(rows.nth(0)).to_have_text(' '.join(THREE))
        self.assertEqual(self.sent, [], 'nothing is sent while choosing')
        use.click()
        expect(p.locator('#sheet')).to_be_hidden()
        expect(p.locator('#impF textarea')).to_have_value(' '.join(ONE) + '\n\n' + ' '.join(TWO))
        expect(p.locator('#impF [name=title]')).to_have_value('My trip')
        p.click('#impF button[type=submit]')
        for _ in range(100):
            if self.sent:
                break
            p.wait_for_timeout(20)
        (path, body), = self.sent
        self.assertEqual(path, '/api/next/import')
        self.assertEqual(json.loads(body)['origin'], {'kind': 'pdf', 'name': 'My trip.pdf'})
        self.assertNotIn('private', body)
        self.assertFalse(p.evaluate('window.flowPdfRan === true'))
        self.assertEqual(self.errors, [])

    def test_only_the_chosen_paragraphs_leave_the_device(self):
        self.import_two_of_three()

    def test_without_the_built_ins_safari_15_lacks(self):
        self.worker_first = SAFARI_15
        self.page.add_init_script(SAFARI_15)
        self.import_two_of_three()
        self.assertIn(LIB + 'worker.js', self.asked)

    def test_whole_page_and_the_limit(self):
        p = self.page
        self.open('import')
        long = [[f'On page {n} sentence {i} of a long text is here to be read now.' for i in range(40)] for n in 'ABCD']
        self.choose(pdf([[x[:20], x[20:]] for x in long]))
        expect(p.locator('.pdf-p')).to_have_count(3)  # two paragraphs, and the header under them
        for n in range(4):
            if n:
                p.click('.pdf-pick [data-go="1"]')
            expect(p.locator('.pdf-pick select')).to_have_value(str(n + 1))
            expect(p.locator('.pdf-p')).to_have_count(3)
            p.click('.pdf-pick [data-all]')
        expect(p.locator('.pdf-pick [data-count]')).to_contain_text('太长了')
        expect(p.locator('.pdf-pick [data-use]')).to_be_disabled()
        p.click('.pdf-pick [data-all]')
        expect(p.locator('.pdf-pick [data-use]')).to_be_enabled()
        p.select_option('.pdf-pick select', '1')
        expect(p.locator('.pdf-p input:checked')).to_have_count(2)  # kept while turning pages

    def test_a_line_left_out_can_be_ticked(self):
        p = self.page
        self.open('import')
        self.choose(pdf([[ONE, TWO], [THREE]]))
        p.click('.pdf-pick [data-all]')
        expect(p.locator('.pdf-p input:checked')).to_have_count(2)  # 选整页 leaves the header out
        p.locator('.pdf-p', has_text='Travel Stories').click()
        expect(p.locator('.pdf-pick [data-all]')).to_have_text('取消整页')
        p.click('.pdf-pick [data-use]')
        expect(p.locator('#impF textarea')).to_have_value('\n\n'.join(['Travel Stories', ' '.join(ONE), ' '.join(TWO)]))  # where it stood

    def test_text_typed_before_is_not_lost_without_asking(self):
        p = self.page
        self.open('import')
        p.fill('#impF textarea', 'My own words.')
        p.on('dialog', lambda d: d.dismiss())
        self.choose(pdf([[ONE, TWO]]))
        p.click('.pdf-pick [data-all]')
        p.click('.pdf-pick [data-use]')
        expect(p.locator('#sheet')).to_be_hidden()
        expect(p.locator('#impF textarea')).to_have_value('My own words.')

    def test_words_cut_at_the_end_of_a_line(self):
        p = self.page
        self.open('import')
        self.choose(pdf([[ONE, TWO[:1] + ['the weather was lovely, with no infor-', 'mation about rain, and I saw a fox by the river.']]]))
        p.click('.pdf-pick [data-all]')
        p.click('.pdf-pick [data-use]')
        expect(self.note()).to_contain_text('保存时会自动接好')
        import import_service
        self.assertIn('with no information about rain', import_service.layout(p.input_value('#impF textarea')))

    def test_files_that_cannot_be_read_say_why(self):
        self.open('import')
        for data, name, words in ((pdf([[], []]), 'scan.pdf', '扫描版'), (pdf([[ONE]], extra=LOCKED), 'locked.pdf', '有密码'),
                                  (b'not a pdf at all', 'broken.pdf', '损坏'), (pdf([[ONE]]), 'notes.docx', '只能选 PDF')):
            with self.subTest(name):
                self.choose(data, name)
                expect(self.note()).to_contain_text(words)
                expect(self.page.locator('#impPdf [data-pdf-pick]')).to_be_enabled()
        self.assertEqual(self.sent, [])

    def test_no_network_then_again(self):
        """The file stays chosen: 重试 reads it once the reader can be fetched, whether the library or its worker failed."""
        for name in ('pdf.min.js', 'pdf.worker.min.js'):
            with self.subTest(name):
                self.open('import')
                self.page.reload()
                self.page.route('**/' + name, lambda r: r.abort())
                self.choose(pdf([[ONE, TWO]]))
                expect(self.note()).to_contain_text('没能下载')
                self.page.unroute('**/' + name)
                self.note().get_by_role('button', name='重试').click()
                expect(self.page.locator('.pdf-p')).to_have_count(3)  # one page: its heading is not known to repeat

    def test_a_reader_that_never_arrives(self):
        """Either file may hang: pdf.js itself, or its worker, the larger one (B5 on #946). 重试 asks at another address:
        at the same one Chrome waits for the request that hangs (a route here does not show that, so the address is
        checked)."""
        self.hang('pdf.min.js', 'pdf.worker.min.js')

    def test_a_worker_that_never_arrives_in_safari_15(self):
        self.worker_first = SAFARI_15
        self.page.add_init_script(SAFARI_15)
        self.hang('pdf.worker.min.js')
        self.assertEqual(self.asked.count(LIB + 'worker.js'), 2)  # 重试 starts it again, though the page has .at() by now

    def hang(self, *names):
        p = self.page
        urls = []
        p.on('request', lambda r: urls.append(r.url))
        p.clock.install()
        held = []
        hold = lambda r: held.append(r)
        for name in names:
            with self.subTest(name):
                self.open('import')
                p.route('**/' + name, hold)
                p.clock.pause_at(p.evaluate('Date.now()') + 10000)  # else the clock also runs by itself and may lose run_for's time
                self.choose(pdf([[ONE, TWO]]))
                for _ in range(100):
                    if held:
                        break
                    p.wait_for_timeout(20)
                self.assertTrue(held)
                p.clock.run_for(25000)
                expect(self.note()).to_contain_text('正在准备')
                p.clock.run_for(6000)
                expect(self.note()).to_contain_text('没能下载')
                expect(p.locator('#impPdf [data-pdf-pick]')).to_be_enabled()
                p.unroute('**/' + name, hold)
                self.pending.extend(held)
                held.clear()
                p.clock.resume()
                self.note().locator('button').click()  # 重试
                expect(p.locator('.pdf-p')).to_have_count(3)
                asked = [u.rsplit('/', 1)[1] for u in urls if '/' + name in u]
                self.assertEqual(asked, [name, name + '?again=1'])
                urls.clear()
                p.reload()

    def test_no_worker_is_left_running(self):
        p = self.page
        self.open('import')
        self.choose(pdf([[ONE, TWO]]))
        expect(p.locator('.pdf-p')).to_have_count(3)
        self.assertEqual(len(p.workers), 1)
        p.keyboard.press('Escape')
        expect(p.locator('.pdf-p')).to_have_count(0)
        self.choose(pdf([[]]), 'scan.pdf')
        expect(self.note()).to_contain_text('读不出英文文字')
        for _ in range(100):
            if not p.workers:
                break
            p.wait_for_timeout(20)
        self.assertEqual(p.workers, [])

    def test_not_in_the_harmony_app_yet(self):
        self.page.add_init_script("window.FlowApp = { platform: 'harmony', has: () => false, call: () => Promise.resolve() }")
        self.open('import')
        expect(self.page.locator('#impF textarea')).to_be_visible()
        expect(self.page.locator('#impPdf, #impFile')).to_have_count(0)

    def test_offline_says_so_before_choosing(self):
        self.open('import')
        self.page.evaluate("Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => false })")
        self.page.click('#impPdf [data-pdf-pick]')
        expect(self.note()).to_contain_text('现在没有网络')

    def test_a_browser_too_old_to_parse_it(self):
        self.open('import')
        self.page.route('**/pdf.min.js', lambda r: r.fulfill(content_type='text/javascript', body='class { this is not read'))
        self.choose(pdf([[ONE, TWO]]))
        expect(self.note()).to_contain_text('系统较旧')


def urlpath(url):
    return journey.urlsplit(url).path


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        Pdf.browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        suite = unittest.TestSuite(Pdf(n) for n in unittest.TestLoader().getTestCaseNames(Pdf) if n in Pdf.__dict__)
        failed = not unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful()
        Pdf.browser.close()
    sys.exit(failed)
