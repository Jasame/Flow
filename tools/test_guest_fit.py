"""Guest welcome on a short screen. Tap the actual center, never scroll a locator into view."""
import io
import json
import unittest
import wave
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from quiet import silent


PUBLIC = Path(__file__).resolve().parents[1] / 'flow/public'
SRC = PUBLIC / 'src/next'
CSS = '\n'.join(p.read_text() for p in sorted(SRC.glob('*.css')))
SOURCE = '\n'.join(p.read_text() for p in sorted(SRC.glob('*.js')) if p.name != '99-boot.js')
JS = SOURCE + """
S.user=null; S.meta={goals:[{id:'work',label:'Work'}]}; S.home={today:[{id:'demo',title:'降噪耳机为什么能消音',title_en:'How noise-cancelling headphones work',ai:true}],
 guest_sample:{id:'demo',voice:'us-f',version:'fixture'}};
DATA.ok(); SPLASH.done(); introStart({setup:true},()=>{});
})();"""


class GuestFit(unittest.TestCase):
    def respond(self, route):
        path = urlsplit(route.request.url).path
        if path == '/':
            return route.fulfill(content_type='text/html', body=(PUBLIC / 'next.html').read_text())
        if path == '/next.js':
            return route.fulfill(content_type='application/javascript', body=JS)
        if path == '/next.css':
            return route.fulfill(content_type='text/css', body=CSS)
        if path.startswith('/audio/'):
            self.audio.append(path)
            return route.fulfill(content_type='audio/wav', body=self.clip)
        return route.abort()

    def point(self, action):
        center = self.page.locator(f'[data-intro="{action}"]').evaluate("""button => {
          const b = button.getBoundingClientRect(), x = b.x + b.width/2, y = b.y + b.height/2;
          const hit = document.elementFromPoint(x,y), go = document.querySelector('.intro-go').getBoundingClientRect();
          return [x, y, button.contains(hit), hit?.dataset.intro, b.top, b.bottom, go.top, b.width, b.height];
        }""")
        x, y, hit, _, top, bottom, start, width, height = center
        self.assertTrue(hit and top >= 0 and min(width,height) >= 44, (action, center))
        if action != 'next':
            self.assertLessEqual(bottom, start, (action, center))
        return x, y

    def check_fit(self, lang, look, width, height):
        with self.browser.new_context(viewport=dict(width=width, height=height), is_mobile=True,
                                      has_touch=True, service_workers='block', reduced_motion='reduce') as ctx:
            self.audio = []
            ctx.route('**/*', self.respond)
            ctx.add_init_script(f"""localStorage.setItem('flow-lang', JSON.stringify({json.dumps(lang)}));
              localStorage.setItem('flow-next-text', JSON.stringify({{look:{json.dumps(look)}}}));""")
            p = self.page = ctx.new_page()
            p.set_default_timeout(3000)
            p.goto('http://127.0.0.1/#/')
            p.wait_for_selector('.intro.in [data-intro=sample]')
            self.assertEqual(p.locator('[data-intro=sample]').inner_text(), '先听一篇' if lang == 'zh' else 'Try listening')
            self.assertEqual(p.locator('html').get_attribute('data-look') or 'std', look)
            if (width, height) == (568, 320):
                p.evaluate("document.documentElement.style.setProperty('--sab','20px')")
            self.assertTrue(p.locator('.intro-hello .intro-d').evaluate('e => e.scrollHeight <= e.clientHeight + 1'))
            self.point('next')
            p.touchscreen.tap(*self.point('sample'))
            self.assertFalse(self.audio)
            if (width, height) == (375, 480):
                p.set_viewport_size(dict(width=320, height=320))
            self.assertEqual(p.locator('.intro-hello').evaluate('e => e.scrollTop'), 0)
            self.assertTrue(p.locator('.intro-listen p').evaluate('e => e.scrollHeight <= e.clientHeight + 1'))
            self.point('close-sample')
            self.point('next')
            # The pause label may render before the media request reaches our route handler.
            with p.expect_response(lambda response: urlsplit(response.url).path == '/audio/us-f/demo.mp4'):
                p.touchscreen.tap(*self.point('play'))
            paused_label = '暂停' if lang == 'zh' else 'Pause'
            p.wait_for_selector(f'.intro-listen [data-intro=play]:text-is("{paused_label}")')
            self.assertEqual(self.audio, ['/audio/us-f/demo.mp4'])
            p.touchscreen.tap(*self.point('close-sample'))
            self.point('sample')
            p.touchscreen.tap(*self.point('next'))
            p.wait_for_selector('.intro-step.cur [data-ig=work]')

    def test_registration_documents(self):
        for touch in (False, True):
            for look in ('std', 'big'):
                with self.subTest(touch=touch, look=look):
                    self.check_documents(touch, look)

    def check_documents(self, touch, look):
        size = dict(width=390, height=844) if touch else dict(width=1366, height=900)
        with self.browser.new_context(viewport=size, is_mobile=touch, has_touch=touch,
                                      service_workers='block', reduced_motion='reduce') as ctx:
            ctx.route('**/*', self.respond)
            ctx.route('**/next.js*', lambda route: route.fulfill(content_type='application/javascript',
                body=SOURCE + """S.user=null; S.home={session:{mail:true,invite:false}};
                DATA.ok(); SPLASH.done(); openLogin(null,'reg');})();"""))
            pending = []
            ctx.route('**/api/next/guide?*', lambda route: pending.append(route))
            ctx.add_init_script(f"""localStorage.setItem('flow-next-text', JSON.stringify({{look:'{look}'}}));
                window.submits=0; document.addEventListener('submit', e=>{{
                  e.preventDefault(); e.stopImmediatePropagation(); window.submits++;
                }},true);""")
            p = ctx.new_page()
            p.set_default_timeout(3000)
            p.goto('http://127.0.0.1/#/me')
            p.wait_for_selector('#authForm')
            p.wait_for_function("document.querySelector('#sheet').contains(document.activeElement)")
            self.assertEqual(p.locator('html').get_attribute('data-look') or 'std', look)

            def focused(selector):
                self.assertTrue(p.evaluate('s=>document.activeElement.matches(s)', selector),
                                (selector, p.evaluate('document.activeElement.id')))

            # 5.13: while a dialog is open the page behind it is out of reach (no focus, not read out), the toast is not
            behind = "() => ['view', 'bar', 'sheet', 'toast'].map(id => { const e = document.getElementById(id); return [id, e.hasAttribute('inert'), e.getAttribute('aria-hidden')]; })"
            self.assertEqual(p.evaluate(behind), [['view', True, 'true'], ['bar', True, 'true'], ['sheet', False, None], ['toast', False, None]])

            for chapter in ('terms', 'privacy'):
                source = f'#authForm a[data-doc={chapter}]'
                link = p.locator(source)
                with p.expect_request('**/api/next/guide?*'):
                    if touch:
                        link.tap()
                    else:
                        link.focus()
                        p.keyboard.press('Enter')
                top, bottom = '.doc-bar button', '.doc-foot button'
                focused(top)
                # the form under the layer is out of reach too, and focus put behind (a script, an older screen reader) comes back
                self.assertEqual(p.evaluate(behind)[:3], [['view', True, 'true'], ['bar', True, 'true'], ['sheet', True, None]])
                p.evaluate("document.querySelector('#authForm a[data-doc]').focus(); document.getElementById('view').focus()")
                focused(top)
                p.keyboard.press('Shift+Tab')
                focused(bottom)
                if chapter == 'privacy':
                    pending.pop().fulfill(status=404, json={})
                    p.wait_for_selector('[data-doc-retry]')
                    focused(top)
                    p.keyboard.press('Tab')
                    focused('[data-doc-retry]')
                    with p.expect_request('**/api/next/guide?*'):
                        p.keyboard.press('Enter')
                    focused(top)
                pending.pop().fulfill(json={'chapter': dict(title=chapter,
                    html='<a href="#same">说明</a>' + '<p>条款</p>' * 30)})
                p.wait_for_selector('.doc-body a')
                focused(top)
                for key, target in [('Tab', '.doc-body a'), ('Tab', bottom), ('Tab', top),
                                    ('Shift+Tab', bottom), ('Shift+Tab', '.doc-body a'), ('Shift+Tab', top)]:
                    p.keyboard.press(key)
                    focused(target)
                if touch:
                    p.locator(top).tap()
                else:
                    p.keyboard.press('Escape')
                self.assertEqual(p.locator('.doc-over').count(), 0)
                focused(source)
                self.assertFalse(p.locator('#authForm [name=consent]').is_checked())
                self.assertEqual(p.evaluate('window.submits'), 0)
                self.assertEqual(p.evaluate(behind), [['view', True, 'true'], ['bar', True, 'true'], ['sheet', False, None], ['toast', False, None]])
            p.keyboard.press('Escape')  # the sheet closed: the page as it was
            p.wait_for_function("document.getElementById('sheet').hidden")
            self.assertEqual(p.evaluate(behind), [['view', False, None], ['bar', False, None], ['sheet', False, None], ['toast', False, None]])

    def test_positions(self):
        audio = io.BytesIO()
        with wave.open(audio, 'wb') as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(8000)
            f.writeframes(bytes(80000))
        self.clip = audio.getvalue()
        for lang in ('zh', 'en'):
            for look in ('big', 'std'):
                for w, h in ((480, 320), (568, 320), (320, 320), (375, 480), (320, 568), (844, 390),
                             (960, 540), (320, 441), (390, 844), (720, 740), (320, 360), (360, 640)):
                    with self.subTest(lang=lang, look=look, size=(w,h)):
                        self.check_fit(lang, look, w, h)


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        GuestFit.browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        unittest.main()
