"""Synthetic visual viewport events on local input fixtures. No OS keyboard, accounts or server."""
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright
from quiet import silent

SRC = Path(__file__).resolve().parents[1] / 'flow/public/src/next'
SOURCE = (SRC / '04-home-app.js').read_text()
KEYBOARD = SOURCE[SOURCE.index('  // ---- 键盘'):SOURCE.index('  // ---- 新版本')]
TYPING = next(line for line in (SRC / '00-head.js').read_text().splitlines() if 'const isTyping =' in line)
CSS = '\n'.join(path.read_text() for path in sorted(SRC.glob('*.css')))
# Match the controls and their ancestors, without booting the application or sending any requests.
FORMS = {
    'import': '''<form class="card flat stack" id="impF"><textarea name="text" rows="8"></textarea>
        <select><option>Topic</option></select><div class="row"><button class="btn primary" type="submit">Save</button></div></form>''',
    'sheet': '''<div class="sheet" id="sheet"><div class="sheet-card" id="sheetCard"><div class="stack">
        <p>Import words</p><textarea id="impText" rows="8"></textarea>
        <div class="row"><button class="btn primary" id="impGo">Import</button></div></div></div></div>''',
    'write': '''<div class="stack"><textarea id="iwIn" rows="14"></textarea><p class="tiny">Notes</p>
        <div class="row"><button class="btn primary" id="iwGo">Submit</button></div></div>''',
    'dict': '''<div class="card flat dict stack"><button class="btn primary" id="dPlay">Play</button>
        <textarea id="dIn" rows="3"></textarea><div class="row"><button class="btn" id="dCheck">Check</button></div></div>''',
}
INIT = """
const v = new EventTarget(), bar = document.querySelector('#bar');
const IN_IOS_APP = navigator.userAgent.includes('FlowiOS/');
Object.defineProperty(window, 'visualViewport', {value:v});
Object.defineProperties(v, {height:{get:()=>v.h || innerHeight},pageTop:{get:()=>scrollY + v.pan}});
Object.assign(v,{h:0,pan:0,offsetTop:0,scale:1});
const field = document.querySelector('textarea'), button = document.querySelector('button:last-child');
window.adjust = (h=0, offset=0, pan=offset, scale=1, event='resize')=>{
    Object.assign(v,{h,pan,offsetTop:offset,scale});
    v.dispatchEvent(new Event(event));
};
window.metrics = () => {
    const box = document.querySelector('#sheetCard');
    const y = el=>Math.round(el.getBoundingClientRect().bottom-v.pan);
    return {kb:parseFloat(document.documentElement.style.getPropertyValue('--kb'))||0,
        room:document.body.classList.contains('kb-room'),open:document.body.classList.contains('kb-open'),
        field:Math.round(field.getBoundingClientRect().top-v.pan),end:y(field),button:y(button),
        sheet:box&&y(box),height:v.height,focus:document.activeElement===field};
};
"""


class Viewport(unittest.TestCase):
    def start(self, kind, width=390, height=844, ua='iPhone'):
        self.errors = []
        p = self.browser.new_page(viewport={'width': width, 'height': height}, user_agent=ua,
                                  has_touch=True, service_workers='block', reduced_motion='reduce')
        self.addCleanup(p.close)
        p.on('pageerror', lambda e: self.errors.append(str(e)))
        p.route('**/*', lambda r: r.abort())
        p.set_content('<!doctype html><div id="bar"></div><main id="view"><div style="height:420px"></div>'
                      + FORMS[kind] + '<div style="height:500px"></div></main>')
        if kind == 'write':
            p.evaluate("document.body.classList.add('wide-iw')")
        p.add_style_tag(content=CSS)
        p.add_script_tag(content=INIT + TYPING + '\n' + KEYBOARD)
        self.p = p
        self.settle()

    def settle(self, code=''):
        if code:
            self.p.evaluate(code)
        self.p.evaluate('new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok()))))')
        self.assertFalse(self.errors, self.errors)
        return self.p.evaluate('metrics()')

    def clean(self, m):
        self.assertEqual((m['kb'], m['room'], m['open']), (0, False, False), m)

    def test_hide_while_focused(self):
        self.start('import')
        m = self.settle('field.focus({preventScroll:true});adjust(484)')
        self.assertTrue(m['open'] and m['field'] >= 0 and m['button'] <= 484, m)
        m = self.settle('adjust()')
        self.assertTrue(m['focus'])
        self.clean(m)

    def test_sheet_pan(self):
        self.start('sheet')
        m = self.settle('field.focus();adjust(440,78)')
        self.assertEqual(m['sheet'], 440, m)
        m = self.settle("adjust(440,102,102,1,'scroll')")
        self.assertEqual(m['sheet'], 440, m)
        m = self.settle('adjust(440,102,0)')
        self.assertEqual(m['sheet'], 440, m)
        self.assertLessEqual(m['button'], 440, m)

    def test_split_before_typing(self):
        self.start('write', ua='FlowAndroid/1.0')
        self.p.set_viewport_size(dict(width=390, height=530))
        self.settle('adjust()')
        self.clean(self.settle('field.focus();adjust()'))

    def test_webview_blur(self):
        self.start('import', ua='FlowAndroid/1.0')
        self.settle('field.focus()')
        self.p.set_viewport_size(dict(width=390, height=510))
        m = self.settle('adjust()')
        self.assertTrue(m['open'] and not m['kb'] and m['button'] <= 510, m)
        self.clean(self.settle('field.blur()'))

    def test_turn_and_hide(self):
        self.start('dict')
        self.settle('field.focus();adjust(480)')
        self.p.set_viewport_size(dict(width=740, height=390))
        m = self.settle('adjust(218,20)')
        self.assertTrue(m['field'] >= 0 and m['button'] <= 218, m)
        self.clean(self.settle('adjust();field.blur()'))

    def test_turn_closes_overlay_with_focus(self):
        self.start('write')
        self.settle('field.focus();adjust(470)')
        self.p.evaluate('v.h=0')  # window resize delivers both changes
        self.p.set_viewport_size(dict(width=740, height=390))
        self.clean(self.settle())

    def test_follow_switch(self):
        self.start('dict')
        self.settle('field.focus();adjust(450)')
        self.clean(self.settle("field.replaceWith(document.createElement('button'));adjust()"))

    def test_shallow_rotation(self):
        for kind in ('write', 'import', 'sheet'):
            with self.subTest(kind=kind):
                self.start(kind)
                self.settle("field.value = 'A sentence. '.repeat(100);field.setSelectionRange(35,40);field.focus();adjust(470)")
                self.p.set_viewport_size(dict(width=740, height=390))
                m = self.settle('adjust(218,20)')
                self.assertTrue(m['focus'] and m['field'] >= 0 and m['button'] <= 218, m)
                self.assertGreaterEqual(m['end'] - m['field'], 80)
                self.clean(self.settle('adjust()'))
                self.assertEqual(self.p.evaluate('[field.value.length, field.selectionStart, field.selectionEnd, '
                                                 'field.style.minHeight, field.style.maxHeight]'), [1200, 35, 40, '', ''])

    def test_resized_webview_rotation(self):
        self.start('dict', ua='FlowAndroid/1.0')
        self.settle('field.focus()')
        self.p.set_viewport_size(dict(width=390, height=540))
        self.assertTrue(self.settle()['open'])
        self.p.set_viewport_size(dict(width=720, height=270))
        m = self.settle()
        self.assertTrue(m['field'] >= 0 and m['button'] <= 270, m)
        self.p.set_viewport_size(dict(width=720, height=390))
        self.clean(self.settle())

    def test_composition_during_rotation(self):
        self.start('import', width=375, height=667)
        self.settle('field.focus();adjust(407)')
        client = self.p.context.new_cdp_session(self.p)
        self.p.evaluate("window.ends=[];field.addEventListener('compositionend', e=>ends.push(e.data))")
        client.send('Input.imeSetComposition', dict(text='zhong', selectionStart=5, selectionEnd=5))
        self.p.set_viewport_size(dict(width=667, height=375))
        self.settle('adjust(218,20)')
        self.p.wait_for_timeout(350)  # include the delayed focus adjustment
        self.assertEqual(self.p.evaluate('[field.value,ends,document.activeElement===field]'), ['zhong', [], True])
        client.send('Input.insertText', dict(text='中'))
        self.assertEqual(self.p.evaluate('[field.value,ends]'), ['中', ['中']])
        self.clean(self.settle('adjust()'))

    def test_zoom_is_not_keyboard(self):
        self.start('import')
        self.clean(self.settle('adjust(422,25,25,2)'))

    def test_window_resize_only(self):
        self.start('write', ua='FlowAndroid/1.0')
        self.settle('field.focus()')
        self.p.set_viewport_size(dict(width=390, height=560))
        m = self.settle()
        self.assertTrue(m['open'] and m['button'] <= 560 and m['field'] >= 0, m)
        self.p.set_viewport_size(dict(width=390, height=844))
        self.clean(self.settle())


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        Viewport.browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        unittest.main()
