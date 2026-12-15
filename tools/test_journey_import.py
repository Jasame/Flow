"""Journey regressions with in-memory source, synthetic accounts and intercepted requests only."""
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect
from quiet import silent


PUBLIC = Path(__file__).resolve().parents[1] / 'flow/public'
SRC = PUBLIC / 'src/next'
HTML = (PUBLIC / 'next.html').read_text()
CSS = '\n'.join(f.read_text() for f in sorted(SRC.glob('*.css')))
PARTS = '\n'.join(f.read_text() for f in sorted(SRC.glob('*.js')) if f.name != '99-boot.js')
JS = PARTS + """
S.user={id:window.fixtureId || 7,storage:'ok',terms:'ok'}; S.csrf='fixture'; S.home={session:{user:S.user}};
window.captureDraft = submittedDraft; window.logoutDrafts = draftClearAll;
window.changeOwner = () => {S.user={...S.user,id:8}};
DATA.ok(); SPLASH.done(); route();
})();"""
CARD = dict(id=1, kind='word', text='first', meaning='第一', state='new', examples=[dict(text='First example.')])
CARDS = [CARD, dict(CARD, id=2, text='second')]
DATA = {
    '/api/next/vocab': dict(total=2, due=0, new=1, forecast=[1], calendar=[], done_today=0, learning=1, mastered=0),
    '/api/next/cards': dict(items=CARDS, total=2, per=20),
    '/api/next/import': dict(items=[], max=20),
    '/api/next/meta': dict(themes=[dict(id='a', label='新闻')]),
}
ANSWER = dict(added=1, skipped=0, id='article', level='B2')


def guest_signin(page, name, seed, uid=7, claimed=None):
    """Only this document may hand off its slots. Reload and other tabs use the ordinary bundle."""
    bundle = PARTS + """
    window.signInFixture = async (seed, uid, claimed) => {
      S.user=null; S.csrf='';
      const slot = key => draftSlot(key, 'guest');
      const src = slot('import');
      seed(slot, src);
      const handoff = takeGuestDrafts();
      S.user={id:uid,storage:'ok',terms:'ok'}; S.csrf='fixture'; S.home={session:{user:S.user}};
      await handoff(claimed);
      DATA.ok(); SPLASH.done(); await route();
      return src;
    };
    })();"""
    page.route('**/next.js*', lambda r: r.fulfill(content_type='application/javascript', body=bundle), times=1)
    page.goto('https://flow.invalid/#/' + name)
    return page.evaluate('([uid,claimed]) => signInFixture((slot,src)=>{' + seed + '},uid,claimed)',
                         [uid, uid if claimed is None else claimed])


class Journey(unittest.TestCase):
    def setUp(self):
        self.pending = []
        self.errors = []
        self.context = self.browser.new_context(viewport={'width': 360, 'height': 640}, has_touch=True,
                                                service_workers='block', reduced_motion='reduce')
        self.addCleanup(self.context.close)
        self.context.route('**/*', self.respond)
        self.page = self.context.new_page()
        self.page.set_default_timeout(3000)
        self.page.on('pageerror', lambda e: self.errors.append(str(e)))

    def respond(self, route):
        req = route.request
        u = urlsplit(req.url)
        if u.path == '/':
            return route.fulfill(content_type='text/html', body=HTML)
        if u.path == '/next.js':
            return route.fulfill(content_type='application/javascript', body=getattr(self, 'bundle', JS))
        if u.path == '/next.css':
            return route.fulfill(content_type='text/css', body=CSS)
        if req.method == 'POST' and u.path in ('/api/next/import', '/api/next/vocab/import', '/api/next/vocab/known'):
            self.pending.append(route)
            return
        if u.path == '/api/next/vocab/card':
            if u.query == 'id=1':
                self.pending.append(route)
                return
            return route.fulfill(json=dict(card=CARDS[1], history=[]))
        if u.path == '/api/next/home' and hasattr(self, 'bundle'):
            self.pending.append(route)
            return
        if u.path in DATA:
            return route.fulfill(json=DATA[u.path])
        return route.abort()

    def open(self, name):
        self.page.goto('https://flow.invalid/#/' + name)
        # The full boot can finish its client storage checks after the load event.
        if hasattr(self, 'bundle'):
            for _ in range(100):
                if self.pending:
                    break
                self.page.wait_for_timeout(20)
            self.assertEqual(len(self.pending), 1, 'expected one intercepted initial home request')

    def guest_import(self, lang):
        p = self.page
        self.bundle = '\n'.join(f.read_text() for f in sorted(SRC.glob('*.js')))
        p.add_init_script(f"""localStorage.setItem('flow-lang', JSON.stringify('{lang}'));
          localStorage.setItem('flow-next-text', JSON.stringify({{look:'big'}}));""")
        p.route('https://flow.invalid/', lambda r: r.fulfill(
            content_type='text/html', body=HTML.replace('__ENGLISH_UI__', 'on')))
        session = dict(user=None, mail=True, invite=False)
        private = []

        def login(route):
            session['user'] = dict(id=7, csrf='fixture', storage='ok', terms='ok', age='18+')
            route.fulfill(json=dict(ok=True, user_id=7))

        p.route('**/api/session', lambda r: r.fulfill(json=session))
        p.route('**/api/next/home*', lambda r: r.fulfill(json=dict(session=session, stats=dict(new=0, due=0))))
        p.route('**/api/next/library*', lambda r: r.fulfill(json=dict(total=0, per=20, items=[], themes={})))
        p.route('**/api/next/tips*', lambda r: r.fulfill(json=dict(seen=['beta-note'])))
        p.route('**/api/login', login)
        p.on('request', lambda r: private.append(r.url) if urlsplit(r.url).path in
             ('/api/next/import', '/api/account/ai') and not session['user'] else None)
        return private

    def test_import_gives_up_when_no_answer_comes(self):
        """A weak network that never answers (A2 2026-12-15): the button comes back after 30 s and says the article may
        not be saved; nothing is sent again by itself. Before, it waited for ever."""
        p = self.page
        p.clock.install()
        self.open('import')
        p.fill('#impF textarea', ' '.join(['The train was late again this morning, so I read for a while.'] * 6))
        button = p.locator('#impF button[type="submit"]')
        # Stop the fake clock before the request starts: installed, it also ticks by itself in real time, and a tick still
        # under way when run_for returns puts the old time back, so the 29 s are lost (1-2 in 40 on main, 2026-12-15).
        p.clock.pause_at(p.evaluate('Date.now()') + 10000)
        button.click()
        for _ in range(100):
            if self.pending:
                break
            p.wait_for_timeout(20)
        self.assertEqual(len(self.pending), 1)
        p.clock.run_for(29000)
        expect(button).to_be_disabled()
        p.clock.run_for(2000)
        expect(button).to_be_enabled()
        expect(p.locator('#impF [role=alert]')).to_have_text('未能确认文章已保存，请联网后重试。')
        self.assertEqual(len(self.pending), 1)
        self.assertFalse(self.errors)

    def test_guest_import_retry(self):
        p = self.page
        private = self.guest_import('en')
        p.set_viewport_size(dict(width=568, height=320))
        p.goto('https://flow.invalid/#/import')
        p.wait_for_selector('#authForm')
        p.keyboard.press('Escape')
        retry = p.get_by_role('button', name='Sign in', exact=True)
        expect(retry).to_be_visible()
        expect(p.locator('#view .skeleton, #impF')).to_have_count(0)
        p.keyboard.press('Tab')
        expect(retry).to_be_focused()
        p.keyboard.press('Enter')
        # a device never signed in opens on 注册 (handoff 5.15): this learner has an account
        p.click('.auth [data-tab=pw]'); p.wait_for_selector('.auth [role=tab][data-tab=pw][aria-selected=true]')
        p.fill('#username', 'fixture')
        p.fill('#current-password', 'synthetic-only')
        p.press('#current-password', 'Enter')
        expect(p.locator('#impF textarea')).to_be_visible()
        self.assertTrue(p.url.endswith('#/import'))
        self.assertEqual(private, [])
        self.assertFalse(self.errors)

    def test_guest_import_library_and_privacy(self):
        p = self.page
        private = self.guest_import('zh')
        p.goto('https://flow.invalid/#/library')
        entry = '.lib-way[href="#/import"]'
        p.tap(entry)
        p.tap('.auth [data-close]')
        back = '#view a[href="#/library"]'
        p.tap(back)
        p.wait_for_selector(entry)
        p.evaluate("""() => {
          window.asks = 0;
          window.FlowApp = {has: k => k === 'privacy', call: async k => {
            if (k === 'privacy.state') return {state:'basic'};
            if (k === 'privacy.ask') { asks++; return 'basic'; }
          }};
        }""")
        p.tap(entry)
        p.wait_for_function('asks === 1')
        p.tap('#impLogin')
        p.wait_for_function('asks === 2')
        expect(p.locator('#authForm, #impF, #view .skeleton')).to_have_count(0)
        p.tap(back)
        p.wait_for_selector(entry)
        self.assertEqual(private, [])
        self.assertFalse(self.errors)

    def cached_account(self):
        self.bundle = '\n'.join(f.read_text() for f in sorted(SRC.glob('*.js')))
        self.page.add_init_script("""if (!localStorage.getItem('flow-snap')) {
          const user = {id:7, storage:'ok', terms:'ok'};
          localStorage.setItem('flow-snap', JSON.stringify({v:1, owner:'u7', home:{session:{user}}, mats:{}}));
          localStorage.setItem('flow-next-draft-box-import', JSON.stringify({who:'u7', at:Date.now(), v:'private text'}));
        }""")

    def stale_home(self, home_first):
        self.cached_account()
        sessions = []
        self.page.route('**/api/session', lambda r: sessions.append(r))
        self.open('')
        for _ in range(60):
            if sessions and self.pending:
                break
            self.page.wait_for_timeout(50)
        home, session = self.pending.pop(), sessions.pop()
        current = dict(user=dict(id=8, csrf='fixture', storage='ok', terms='ok'))
        old = dict(user=dict(id=7, csrf='fixture', storage='ok', terms='ok'))
        self.page.evaluate("location.hash = '#/import'")
        field = self.page.locator('#impF textarea')
        deliveries = [lambda: home.fulfill(json=dict(session=old)), lambda: session.fulfill(json=current)]
        for release in deliveries if home_first else reversed(deliveries):
            release()
            self.page.wait_for_timeout(160)
            self.assertEqual(field.count(), 0)
        self.pending.pop().fulfill(json=dict(session=current))
        expect(field).to_have_value('')
        self.assertEqual(self.errors, [])

    def test_old_home_first(self):
        self.stale_home(True)

    def test_changed_session_first(self):
        self.stale_home(False)

    def cold(self, account):
        self.cached_account()
        self.open('import')
        field = self.page.locator('#impF textarea')
        self.page.wait_for_timeout(300)
        self.assertEqual(field.count(), 0, 'No editable cached form before the session check')
        req = self.pending.pop()
        if account is None:
            self.page.route('**/api/session', lambda r: r.fulfill(json=dict(user=dict(id=7, csrf='fixture', storage='ok', terms='ok'))))
            req.abort()
        elif account == 'offline':
            req.abort()
            expect(self.page.locator('#retry')).to_be_visible()
            self.assertEqual(field.count(), 0)
            self.page.evaluate("window.dispatchEvent(new Event('online'))")
            self.page.wait_for_timeout(450)
            self.pending.pop().fulfill(json=dict(session=dict(user=dict(id=8, csrf='fixture', storage='ok', terms='ok'))))
            expect(field).to_have_value('')
            return
        elif account == 'mismatch':
            self.page.route('**/api/session', lambda r: r.fulfill(json=dict(user=dict(id=8, csrf='fixture', storage='ok', terms='ok'))))
            req.abort()
            self.page.wait_for_timeout(350)
            self.assertEqual(field.count(), 0)
            self.pending.pop().fulfill(json=dict(session=dict(user=dict(id=8, csrf='fixture', storage='ok', terms='ok'))))
            expect(field).to_have_value('')
            return
        else:
            req.fulfill(json=dict(session=dict(user=dict(id=account, csrf='fixture', storage='ok', terms='ok'))))
        expect(field).to_have_value('' if account == 8 else 'private text', timeout=3000)
        self.assertEqual(self.errors, [])
        return field

    def test_boot_upgrade_after_http_rejection(self):
        self.bundle = '\n'.join(f.read_text() for f in sorted(SRC.glob('*.js')))
        pg = self.page
        loads = []
        pg.on('load', lambda _: loads.append(1))
        pg.route('https://flow.invalid/', lambda r: r.fulfill(
            content_type='text/html', body=HTML.replace('__ASSET__', 'old')))
        pg.route('**/api/version', lambda r: r.fulfill(json=dict(asset='new')))
        pg.route('**/api/next/home*', lambda r: r.fulfill(status=403, json=dict(error='请先同意新的用户协议')))
        pg.goto('https://flow.invalid/#/')  # this test owns the home response
        expect(pg.locator('#updateBar')).to_be_visible(timeout=11500)
        self.assertEqual(len(loads), 2)
        pg.locator('#retry').click()
        pg.wait_for_function("() => document.querySelector('#retry') && !document.querySelector('#retry').disabled")
        expect(pg.locator('#updateBar')).to_be_visible(timeout=6000)
        self.assertEqual(len(loads), 3)
        self.assertFalse(self.errors)

    def test_boot_lost_connection_retry_in_place(self):
        self.cached_account()
        self.open('import')
        self.page.evaluate("window.bootMarker = 'same-document'")
        self.pending.pop().abort()
        retry = self.page.locator('#retry')
        expect(retry).to_be_visible()
        self.assertEqual(self.page.locator('#impF textarea').count(), 0)
        self.page.evaluate("""() => {
            const retry = document.querySelector('#retry');
            retry.click(); retry.click(); window.dispatchEvent(new Event('online'));
        }""")
        self.page.wait_for_timeout(350)
        self.assertEqual(len(self.pending), 1)
        self.assertEqual(self.page.evaluate('window.bootMarker'), 'same-document')
        self.pending.pop().fulfill(json=dict(session=dict(user=dict(id=7, csrf='fixture', storage='ok', terms='ok'))))
        expect(self.page.locator('#impF textarea')).to_have_value('private text')
        self.page.evaluate("window.dispatchEvent(new Event('online'))")
        self.page.wait_for_timeout(150)
        self.assertEqual(self.pending, [])
        self.assertEqual(self.errors, [])

    def test_boot_interrupted_response(self):
        self.cached_account()
        self.open('import')
        self.pending.pop().fulfill(status=200, body='{"session":')
        expect(self.page.locator('#retry')).to_be_visible(timeout=1800)
        self.assertEqual(self.page.locator('#impF textarea').count(), 0)
        self.assertEqual(self.errors, [])

    def test_boot_deadline(self):
        self.cached_account()
        self.open('import')
        # Neither the plan nor the session check ever responds.
        self.page.route('**/api/session', lambda r: self.pending.append(r))
        expect(self.page.locator('#retry')).to_be_visible(timeout=14000)
        for held in self.pending:
            held.abort()
        self.page.wait_for_timeout(100)
        self.assertEqual(self.page.locator('#impF textarea').count(), 0)
        self.assertEqual(self.errors, [])

    def test_boot_missing_check_cannot_restore_obsolete_home(self):
        self.cached_account()
        self.open('')
        self.page.wait_for_timeout(450)
        self.page.evaluate("location.hash = '#/import'")
        self.pending.pop().fulfill(json=dict(session=dict(user=dict(id=7, csrf='fixture', storage='ok', terms='ok'))))
        self.page.wait_for_timeout(300)
        self.assertEqual(self.page.locator('#impF textarea').count(), 0)
        self.assertEqual(len(self.pending), 1)
        self.pending.pop().fulfill(json=dict(session=dict(user=dict(id=8, csrf='fixture', storage='ok', terms='ok'))))
        expect(self.page.locator('#impF textarea')).to_have_value('')
        self.assertEqual(self.errors, [])

    def test_boot_storage_switch_while_waiting(self):
        self.cached_account()
        self.open('import')
        other = self.context.new_page()
        other.route('**/static', lambda r: r.fulfill(content_type='text/html', body='<main></main>'))
        other.goto('https://flow.invalid/static', wait_until='commit')
        other.evaluate("""() => {
          const snap = JSON.parse(localStorage.getItem('flow-snap'));
          snap.owner = 'u8';
          snap.home.session.user.id = 8;
          localStorage.setItem('flow-snap', JSON.stringify(snap));
        }""")
        self.pending.pop().fulfill(json=dict(session=dict(user=dict(id=7, csrf='fixture', storage='ok', terms='ok'))))
        self.page.wait_for_timeout(300)
        self.assertEqual(self.page.locator('#impF textarea').count(), 0)
        self.assertEqual(other.evaluate("JSON.parse(localStorage.getItem('flow-snap')).owner"), 'u8')
        self.assertEqual(len(self.pending), 1)
        self.pending.pop().fulfill(json=dict(session=dict(user=dict(id=8, csrf='fixture', storage='ok', terms='ok'))))
        expect(self.page.locator('#impF textarea')).to_have_value('')
        self.assertEqual(self.errors, [])

    def test_boot_online_during_failure(self):
        self.cached_account()
        sessions = []
        self.page.route('**/api/session', lambda r: sessions.append(r))
        self.open('import')
        self.pending.pop().abort()
        self.page.wait_for_timeout(200)
        self.page.evaluate("window.dispatchEvent(new Event('online'))")
        sessions.pop().abort()
        self.page.wait_for_timeout(300)
        self.assertEqual(len(self.pending), 1)
        self.pending.pop().fulfill(json=dict(session=dict(user=dict(id=8, csrf='fixture', storage='ok', terms='ok'))))
        expect(self.page.locator('#impF textarea')).to_have_value('')
        self.assertEqual(self.errors, [])

    def test_restored_article_safe_area(self):
        p = self.page
        p.route('https://flow.invalid/', lambda r: r.fulfill(
            content_type='text/html', body=HTML.replace('__ENGLISH_UI__', 'on')))
        p.route('**/api/account/ai', lambda route: route.fulfill(json={
            'voice': dict(enabled=True, remaining=8000, import_remaining=8000)}))
        p.add_init_script("""localStorage.setItem('flow-lang', '"en"');
          localStorage.setItem('flow-next-text', JSON.stringify({look:'big'}));
          localStorage.setItem('flow-next-draft-box-u7:import', JSON.stringify({
            who:'u7', at:Date.now(), v:'A sentence. '.repeat(100)}));""")
        for w, h, top, bottom, side in [(375, 812, 44, 34, 0), (390, 844, 47, 34, 0),
                                        (844, 390, 0, 21, 47), (568, 320, 0, 0, 0)]:
            with self.subTest(size=(w, h)):
                p.set_viewport_size(dict(width=w, height=h))
                self.open('import')
                p.add_style_tag(content=f':root{{--sat:{top}px;--sab:{bottom}px;--sal:{side}px;--sar:{side}px}}')
                expect(p.locator('html')).to_have_attribute('data-look', 'big')
                expect(p.locator('#impBalance b')).to_contain_text('8000')
                btn = p.locator('#impF .draft-note button')
                field = p.locator('#impF textarea')
                for label, text in [('Clear', ''), ('Undo', 'A sentence. ' * 100)]:
                    expect(btn).to_have_text(label)
                    x, y, gap = btn.evaluate("""el=>{
                      const r=el.getBoundingClientRect(), tabs=document.querySelector('nav.tabs').getBoundingClientRect();
                      return [r.x+r.width/2, r.y+r.height/2, tabs.top-(r.y+r.height/2+22)];
                    }""")
                    self.assertGreaterEqual(gap, 0)
                    p.touchscreen.tap(x, y + 21)
                    expect(field).to_have_value(text)
                if h > w:
                    gap = p.locator('#impF [type=submit]').evaluate("""el=>
                      document.querySelector('nav.tabs').getBoundingClientRect().top-el.getBoundingClientRect().bottom""")
                    self.assertGreaterEqual(gap, 0)
                self.assertEqual(p.evaluate('scrollY'), 0)
                self.assertEqual(self.errors, [])

    def test_restored_article_with_landscape_keyboard(self):
        p = self.page
        p.set_viewport_size(dict(width=390, height=844))
        p.add_init_script("""const vv = new EventTarget();
          Object.defineProperty(window, 'visualViewport', {value: vv});
          Object.assign(vv, {height:844, offsetTop:0, scale:1});
          Object.defineProperty(vv,'pageTop',{get:()=>scrollY + vv.offsetTop});
          window.resizeKeyboard = (height, offsetTop) => {
            Object.assign(vv,{height,offsetTop});
            vv.dispatchEvent(new Event('resize'));
          };""")
        self.open('import')
        field = p.locator('#impF textarea')
        text = 'A sentence. ' * 100
        field.fill(text)
        p.reload()
        expect(field).to_have_value(text)
        expect(p.locator('#impF .draft-note')).to_be_visible()
        field.focus()
        p.evaluate('resizeKeyboard(422,0)')
        p.wait_for_timeout(400)
        p.set_viewport_size(dict(width=740, height=390))
        p.evaluate('resizeKeyboard(218,20)')
        p.wait_for_timeout(400)
        x, y, bottom, hit = p.locator('#impF [type=submit]').evaluate("""el=>{
          const r=el.getBoundingClientRect(), x=r.x+r.width/2, y=r.y+r.height/2;
          return [x,y,r.bottom-visualViewport.offsetTop,el.contains(document.elementFromPoint(x,y))];
        }""")
        self.assertTrue(hit and bottom <= 218, (x, y, bottom))
        p.touchscreen.tap(x, y)
        p.wait_for_timeout(200)
        self.assertEqual(len(self.pending), 1)
        req = self.pending.pop()
        self.assertEqual(req.request.post_data_json['text'], text)
        req.abort()
        p.wait_for_timeout(100)

    def test_cold_switch(self):
        field = self.cold(8)
        field.fill('own text')
        self.page.reload()
        self.page.wait_for_timeout(300)
        self.pending.pop().fulfill(json=dict(session=dict(user=dict(id=8, csrf='fixture', storage='ok', terms='ok'))))
        expect(field).to_have_value('own text', timeout=3000)

    def test_cold_unverified_reconnect(self):
        self.cold('offline')

    def test_cold_failed_home_changed_session(self):
        self.cold('mismatch')

    def test_cold_same(self):
        self.cold(7)

    def test_cold_network_failure(self):
        self.cold(None)

    def second_account(self):
        tab = self.context.new_page()
        tab.add_init_script('window.fixtureId=8')
        tab.goto('https://flow.invalid/#/import')
        return tab

    def test_separate_tabs(self):
        self.open('import')
        first = self.page.locator('#impF textarea')
        first.fill('first')
        tab = self.second_account()
        second = tab.locator('#impF textarea')
        expect(second).to_have_value('')
        second.fill('second')
        first.fill('first edited')
        tab.reload()
        expect(second).to_have_value('second', timeout=1000)
        self.page.reload()
        expect(first).to_have_value('first edited')

    def test_upgrade_by_owner_and_expiry(self):
        self.page.add_init_script("""if (!sessionStorage.seeded) {
          sessionStorage.seeded = '1';
          const put = (k, who, v, age=0) => localStorage.setItem('flow-next-draft-box-' + k,
            JSON.stringify({who, v, at:Date.now()-age*86400000}, null, 2));
          put('import', 'u8', 'other');
          put('words-import', 'u7', 'old', 2);
          put('u7:words-import', 'u7', 'new');
          put('stale', 'u7', 'expired', 15);
          put('u8:stale', 'u8', 'expired', 15);
          localStorage.setItem('flow-next-draft-box-iw-clock-test', JSON.stringify({who:'u7',at:Date.now(),s:33}));
        }""")
        self.open('import')
        first = self.page.locator('#impF textarea')
        expect(first).to_have_value('')
        first.fill('mine')
        records = self.page.evaluate("""() => Object.fromEntries(Object.keys(localStorage)
          .filter(k=>k.startsWith('flow-next-draft-box-')).map(k=>{
            const d=JSON.parse(localStorage[k]); return [k.split('box-')[1], d.v || d.s];
          }))""")
        self.assertEqual(records, {'u7:import':'mine', 'u8:import':'other',
                                   'u7:words-import':'new', 'u7:iw-clock-test':33})
        expect(self.second_account().locator('#impF textarea')).to_have_value('other')
        self.page.evaluate('logoutDrafts()')
        self.assertFalse(self.page.evaluate("Object.keys(localStorage).some(k=>k.startsWith('flow-next-draft-'))"))

    def test_guest_goes_to_first_signin_even_on_other_page(self):
        src = guest_signin(self.page, 'cards', """
          for (const k of ['import','words-import'])
            localStorage.setItem(slot(k), JSON.stringify({who:'guest',at:Date.now(),v:'guest work'}));
        """)
        self.assertRegex(src, r'^flow-next-draft-box-guest:g[0-9a-fA-F]{32}:import$')
        self.page.wait_for_selector('#imp')
        expect(self.second_account().locator('#impF textarea')).to_have_value('')
        self.key = 'flow-next-draft-box-u7:words-import'
        self.assertEqual(self.draft(), 'guest work')
        self.open('import')
        expect(self.page.locator('#impF textarea')).to_have_value('guest work')

    def test_interrupted_guest_move_stays_with_first_signin(self):
        guest_signin(self.page, 'cards', """
          localStorage.setItem(src, JSON.stringify({who:'guest',at:Date.now(),v:'recover'}));
          const write = Storage.prototype.setItem;
          Storage.prototype.setItem = function(k, v) {
            if (k === 'flow-next-draft-box-u7:import') throw Error('full');
            return write.call(this, k, v);
          };
        """)
        self.page.wait_for_selector('#imp')
        expect(self.second_account().locator('#impF textarea')).to_have_value('')
        self.open('import')
        expect(self.page.locator('#impF textarea')).to_have_value('recover')

    def test_failed_upgrade_keeps_original(self):
        self.page.add_init_script("""if (!sessionStorage.seeded) {
          sessionStorage.seeded = '1';
          localStorage.setItem('flow-next-draft-box-import', JSON.stringify({who:'u7',at:Date.now(),v:'recover'}));
          Storage.prototype.setItem = () => { throw Error('full') };
        }""")
        self.open('import')
        self.key = 'flow-next-draft-box-import'
        self.assertEqual(self.draft(), 'recover')
        self.page.reload()
        expect(self.page.locator('#impF textarea')).to_have_value('recover')

    def test_old_field_cannot_write_as_new_user(self):
        self.open('import')
        field = self.page.locator('#impF textarea')
        field.fill('original')
        self.page.evaluate('changeOwner()')
        field.fill('original plus edit')
        self.key = 'flow-next-draft-box-u7:import'
        self.assertEqual(self.draft(), 'original')

    def send(self, words):
        self.open('cards' if words else 'import')
        if words:
            self.page.click('#imp')
        self.key = 'flow-next-draft-box-u7:' + ('words-import' if words else 'import')
        self.field = self.page.locator('#impText' if words else '#impF textarea')
        self.go = self.page.locator('#impGo' if words else '#impF [type=submit]')
        self.field.fill('book' if words else 'A sample article. ' * 20)
        self.go.click()
        self.go.evaluate('b=>b.click()')
        self.page.wait_for_timeout(80)
        self.assertEqual(len(self.pending), 1)
        self.assertTrue(self.go.is_disabled())

    def finish(self, failure=False):
        request = self.pending.pop(0)
        if failure:
            request.abort()
        else:
            request.fulfill(json=ANSWER)
        self.page.wait_for_timeout(160)
        self.assertEqual(self.errors, [])

    def draft(self):
        return self.page.evaluate('key=>JSON.parse(localStorage.getItem(key))?.v', self.key)

    def edited(self, words):
        self.send(words)
        new = 'book\nhouse' if words else 'Another article. ' * 20
        self.field.fill(new)
        self.finish()
        self.assertEqual(self.draft(), new)
        self.assertEqual(self.field.input_value(), new)
        self.assertTrue(self.go.is_enabled())

    def test_clear_sent(self):
        self.open('import')
        field = self.page.locator('#impF textarea')
        field.fill('timer')
        result = field.evaluate("""t => {
          const key = 'flow-next-draft-box-u7:import', clear = captureDraft(t);
          const saved = localStorage.getItem(key), remove = Storage.prototype.removeItem, read = Storage.prototype.getItem;
          const results = [];
          Storage.prototype.removeItem = () => {};
          results.push(clear());
          Storage.prototype.removeItem = () => { throw Error('denied') };
          results.push(clear());
          Storage.prototype.removeItem = remove;
          let reads = 0;
          Storage.prototype.getItem = function(k) {
            if (++reads === 2) throw Error('readback denied');
            return read.call(this, k);
          };
          results.push(clear());
          Storage.prototype.getItem = read;
          localStorage.setItem(key, saved);
          const newer = JSON.parse(saved); newer.at++;
          localStorage.setItem(key, JSON.stringify(newer));
          results.push(clear());
          const current = captureDraft(t);
          t.remove();
          results.push(current(), current(), localStorage.getItem(key));
          return results;
        }""")
        self.assertEqual(result, [False, False, False, False, True, False, None])

    def test_english_retry(self):
        self.page.add_init_script("localStorage.setItem('flow-lang', JSON.stringify('en'))")
        self.page.route('https://flow.invalid/', lambda r: r.fulfill(
            content_type='text/html', body=HTML.replace('__ENGLISH_UI__', 'on')))
        self.send(False)
        self.finish(True)
        self.assertIn('Reconnect and retry', self.page.inner_text('#impF [role=alert]'))
        self.assertIn('requires a connection', self.page.inner_text('#impBalance'))

    def test_new_words(self):
        self.edited(True)

    def test_new_article(self):
        self.edited(False)

    def test_changed_title_and_theme(self):
        self.send(False)
        self.page.fill('[name=title]', 'Revised')
        self.page.select_option('select', 'a')
        self.finish()
        self.assertTrue(self.draft())
        self.assertEqual(self.page.input_value('[name=title]'), 'Revised')
        self.assertEqual(self.page.input_value('select'), 'a')

    def test_retry_words(self):
        self.send(True)
        self.finish(True)
        self.assertTrue(self.go.is_enabled())
        self.assertEqual(self.draft(), 'book')
        self.go.press('Enter')
        self.page.wait_for_timeout(80)
        self.finish()
        self.assertIsNone(self.draft())
        self.assertTrue(self.page.locator('#sheet').is_hidden())

    def test_reopen_words(self):
        self.send(True)
        self.page.keyboard.press('Escape')
        self.page.click('#imp')
        self.field.fill('another')
        self.finish()
        self.assertEqual(self.draft(), 'another')
        self.assertTrue(self.go.is_visible())

    def test_other_tab(self):
        self.send(False)
        tab = self.context.new_page()
        tab.goto(self.page.url)
        tab.fill('#impF textarea', 'More words. ' * 22)
        self.finish()
        self.assertEqual(self.draft(), 'More words. ' * 22)

    def new_owner_form(self):
        # Leave the old request and its original textarea untouched. The next account
        # writes into a newly mounted form with the same draft key.
        self.page.evaluate('changeOwner()')
        self.key = self.key.replace('u7:', 'u8:')
        self.field.evaluate('''old => {
            const fresh = old.cloneNode(false);
            fresh.value = '';
            old.replaceWith(fresh);
        }''')

    def test_account(self):
        self.send(True)
        self.new_owner_form()
        self.field.fill('second account')
        self.finish()
        self.assertEqual(self.draft(), 'second account')

    @staticmethod
    def material(key):
        return dict(id=key, imported=True, title='Sample ' + key, level='B2', theme_label='导入',
                    origin=dict(kind='import', label='导入'), sentences=['A sample sentence.'],
                    steps=[], questions=[], vocabulary=[], expressions=[], notes=[], hard={})

    def test_imported_listen_network_retry(self):
        p = self.page
        requests, versions = [], []
        p.route('https://flow.invalid/', lambda r: r.fulfill(
            content_type='text/html', body=HTML.replace('__ASSET__', 'fixture')))
        p.route('**/api/version', lambda r: versions.append(r))

        def material(r):
            requests.append(r.request.url)
            if len(requests) == 1:
                return r.abort('internetdisconnected')
            r.fulfill(json=self.material('imp-a'))

        p.route('**/api/next/material?*', material)
        self.open('m/imp-a/listen')
        p.locator('#retry').evaluate('button => {button.click();button.click()}')
        expect(p.locator('#pane .lines')).to_be_visible(timeout=1600)
        self.assertEqual(len(versions), 0)
        expect(p.locator('.study-head h1')).to_have_text('Sample imp-a')
        expect(p.locator('[data-step=listen]')).to_have_attribute('aria-selected', 'true')
        self.assertEqual(len(requests), 2)
        self.assertTrue(p.url.endswith('#/m/imp-a/listen'))
        self.assertFalse(self.errors)

    def test_article_material_retry_keeps_read_and_can_open_listen(self):
        p = self.page
        p.route('**/api/next/material?*', lambda r: r.fulfill(json=self.material('article')))
        p.route('**/api/next/material?*', lambda r: r.abort('internetdisconnected'), times=1)
        self.send(False)
        self.finish()
        p.locator('#retry').click()
        expect(p.locator('#reader')).to_be_visible()
        self.assertTrue(p.url.endswith('#/m/article/read'))
        p.locator('[data-step=listen]').click()
        expect(p.locator('#pane .lines')).to_be_visible()
        self.assertTrue(p.url.endswith('#/m/article/listen'))
        self.assertIsNone(self.draft())
        self.assertEqual(self.pending, [])
        self.assertFalse(self.errors)

    def test_playing_article_switch_from_me(self):
        p = self.page
        article = self.material('imp-a')
        article['sentences'] = ['Private sentence %d.' % n for n in range(8)]
        p.route('**/api/next/material?*', lambda r: r.fulfill(json=article))
        p.add_init_script("""
          window.said = []; window.atSwitch = null;
          addEventListener('storage', e => {
            if (e.key === 'flow-snap-epoch') window.atSwitch = said.length;
          });
          speechSynthesis.getVoices = () => [];
          speechSynthesis.speak = u => {
            if (!u.text.trim()) return;
            said.push(u.text);
            window.speechTimer = setTimeout(() => { u.onstart?.(); u.onend?.(); }, 350);
          };
          speechSynthesis.cancel = () => clearTimeout(window.speechTimer);
        """)
        self.open('m/imp-a/listen')
        other = self.context.new_page()
        other.on('pageerror', lambda e: self.errors.append(str(e)))
        accounts = [dict(id=7, username='First', current=True), dict(id=8, username='Second', current=False)]
        other.route('**/api/next/meta', lambda r: r.fulfill(json=dict(levels=[], goals=[], themes=[])))
        other.route('**/next.js*', lambda r: r.fulfill(content_type='application/javascript',
                    body=JS.replace("id:window.fixtureId || 7", "id:7,username:'First',age:'18+'")))
        other.route('**/api/account/list', lambda r: r.fulfill(json=dict(items=accounts)))
        user = dict(id=7, username='First', age='18+', storage='ok', terms='ok', csrf='fixture')

        def switch_account(r):
            user.update(id=8, username='Second')
            r.fulfill(json=dict(ok=True, username='Second'))

        other.route('**/api/account/switch', switch_account)
        other.route('**/api/next/home*', lambda r: r.fulfill(json=dict(session=dict(user=user))))
        other.goto('https://flow.invalid/#/me')
        other.locator('#meSwitchTop').click(timeout=2000)
        p.locator('[data-mode=listen]').click()
        p.locator('#playAll').click()
        p.wait_for_function('said.length >= 2', timeout=3000)
        with other.expect_request('**/api/account/switch') as switch:
            other.locator('[data-sw="8"]').click()
        self.assertEqual(switch.value.post_data_json['id'], 8)
        expect(p.locator('#reloadStudy')).to_be_visible(timeout=1500)
        other.wait_for_function("JSON.parse(localStorage.getItem('flow-snap'))?.owner === 'u8'", timeout=1500)
        p.wait_for_timeout(950)
        self.assertGreaterEqual(p.evaluate('atSwitch'), 2)
        self.assertEqual(p.evaluate('said.length'), p.evaluate('atSwitch'))
        expect(p.locator('#playAll')).not_to_be_visible()
        self.assertNotIn('Private sentence', p.inner_text('body'))
        self.assertFalse(self.errors)

    def test_background_native_walk_invalidated_outside_walk_route(self):
        p = self.page
        bundle = JS.replace('DATA.ok(); SPLASH.done(); route();', """
            S.user.username = 'first';
            window.walkState = WALK;
            DATA.ok(); SPLASH.done(); route();
        """)
        p.route('**/next.js*', lambda r: r.fulfill(content_type='application/javascript', body=bundle))
        p.route('**/api/next/material?*', lambda r: r.fulfill(json=self.material('demo')))
        self.open('m/demo/read')
        expect(p.locator('.study-head h1')).to_be_visible()
        p.evaluate("""() => {
          window.nativeStops = 0;
          walkState.shell = () => ({stop: () => nativeStops++});
          walkState.app = {started:true};
          walkState.s = {user:'first',data:{lesson:'a'},spans:[]};
          localStorage.setItem('flow-snap', JSON.stringify({v:1,owner:'u7'}));
          window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
          if (nativeStops) throw Error('same owner interrupted');
          localStorage.setItem('flow-snap-epoch', JSON.stringify('next'));
          window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
        }""")
        self.assertEqual(p.evaluate('nativeStops'), 1)
        self.assertTrue(p.evaluate('!walkState.s && !walkState.app'))

    def test_waiting_timing_after_account_change(self):
        p = self.page
        bundle = JS.replace('DATA.ok(); SPLASH.done(); route();', """
            NAR.load = () => new Promise(resolve => { window.finishTiming = () => resolve(false); });
            DATA.ok(); SPLASH.done(); route();
        """)
        p.route('**/next.js*', lambda r: r.fulfill(content_type='application/javascript', body=bundle))
        item = dict(self.material('demo'), imported=False, audio=dict(voices=['us-f'], version=1))
        p.route('**/api/next/material?*', lambda r: r.fulfill(json=item))
        self.open('m/demo/listen')
        p.wait_for_function('!!window.finishTiming')
        p.evaluate("""() => {
          localStorage.setItem('flow-snap-epoch', JSON.stringify('next'));
          window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
          finishTiming();
        }""")
        expect(p.locator('#reloadStudy')).to_be_visible()
        self.assertFalse(p.locator('#playAll,.mp-toolbar').count())
        self.assertFalse(self.errors)

    def test_walk_switch_during_download(self):
        p = self.page
        bundle = JS.replace('DATA.ok(); SPLASH.done(); route();', """
            S.user.username = 'first';
            S.home.session.paths = true;
            window.walkState = WALK;
            window.finishFile = null;
            WALK.file = () => new Promise(resolve => {
              window.finishFile = () => resolve({blob:walkSilence(), cache:null});
            });
            DATA.ok(); SPLASH.done(); route();
        """)
        p.route('**/next.js*', lambda r: r.fulfill(content_type='application/javascript', body=bundle))
        p.route('**/api/next/listen-session?*', lambda r: r.fulfill(json=dict(
            audio='/audio/listen/demo', lesson='demo', expires=4000000000, chapters=[], duration=10)))
        self.open('walk/new')
        p.click('#wkGo')
        p.wait_for_function('!!window.finishFile')
        p.evaluate("""() => {
          localStorage.setItem('flow-snap', JSON.stringify({v:1, owner:'u7'}));
          window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
          if (!walkState.primed) throw Error('same owner interrupted');
          localStorage.setItem('flow-walk', JSON.stringify({user:'second'}));
          localStorage.setItem('flow-snap', JSON.stringify({v:1, owner:'u8'}));
          window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
          finishFile();
        }""")
        expect(p.locator('#reloadStudy')).to_be_visible(timeout=1200)
        self.assertTrue(p.evaluate('!walkState.audio && !walkState.s && !walkState.primed'))
        self.assertEqual(p.evaluate("JSON.parse(localStorage.getItem('flow-walk')).user"), 'second')
        self.assertFalse(self.errors)

    def test_walk_late_download_leaves_the_new_accounts_lesson_cached(self):
        p = self.page
        bundle = JS.replace('DATA.ok(); SPLASH.done(); route();', """
            S.user.username = 'first';
            S.home.session.paths = true;
            window.walkState = WALK;
            DATA.ok(); SPLASH.done(); route();
        """)
        p.route('**/next.js*', lambda r: r.fulfill(content_type='application/javascript', body=bundle))
        p.route('**/api/next/listen-session?*', lambda r: r.fulfill(json=dict(
            audio='/audio/listen/first-lesson', lesson='demo', expires=4000000000, chapters=[], duration=10)))
        held = []
        p.route('**/audio/listen/first-lesson', lambda r: held.append(r))
        self.open('walk/new')
        p.click('#wkGo')
        for _ in range(100):
            if held:
                break
            p.wait_for_timeout(50)
        self.assertTrue(held, 'the first account never asked for its audio')
        # the next account signs in while the file is on its way, and its own lesson is kept on the phone
        p.evaluate("""async () => {
          localStorage.setItem('flow-snap', JSON.stringify({v:1, owner:'u8'}));
          const cache = await caches.open('flow-lesson-v1');
          await cache.put('/audio/listen/second-lesson', new Response('second'));
          window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
        }""")
        held[0].fulfill(content_type='audio/mp4', body=b'first-lesson-audio')
        p.wait_for_timeout(600)
        kept = p.evaluate("async () => (await (await caches.open('flow-lesson-v1')).keys()).map(k => new URL(k.url).pathname)")
        self.assertEqual(kept, ['/audio/listen/second-lesson'])
        self.assertFalse(self.errors)

    def test_open_article_storage_switch(self):
        self.open_article_switch('storage', 'listen')

    def test_open_article_pageshow_epoch(self):
        self.open_article_switch('pageshow', 'read')

    def test_open_article_visible_switch(self):
        self.open_article_switch('visibilitychange', 'listen')

    def open_article_switch(self, event, step):
        p = self.page
        calls = []

        def material(r):
            calls.append(r.request.url)
            r.fulfill(json=self.material('imp-a'))

        bundle = JS.replace('DATA.ok(); SPLASH.done(); route();', """
            window.queueTitle = () => {
              window.staleTitle = false;
              new MutationObserver(records => {
                for (const r of records) for (const node of r.addedNodes)
                  if (node.textContent.includes('Sample imp-a')) window.staleTitle = true;
              }).observe(document.getElementById('sr'), {childList:true});
              announce(document.querySelector('.study-head h1').textContent);
            };
            window.watchStops = () => {
              window.stopped = [];
              window.nativeGeneration = () => NATIVE.generation;
              for (const [name, obj] of Object.entries({LONG,TTS,NAR,CLIP,MIC})) {
                const stop = obj.stop.bind(obj);
                obj.stop = (...args) => { stopped.push(name); return stop(...args); };
              }
              openSheet('<div id="privateNote">Sample imp-a</div>');
            };
            DATA.ok(); SPLASH.done(); route();
        """)
        p.route('**/next.js*', lambda r: r.fulfill(content_type='application/javascript', body=bundle))
        p.route('**/api/next/material?*', material)
        self.open('m/imp-a/' + step)
        expect(p.locator('.study-head h1')).to_have_text('Sample imp-a')
        keys = ['flow-next-draft-box-u7:essay', 'flow-next-outbox:u7']
        saved = p.evaluate("""keys => {
          watchStops();
          return keys.map((k,i) => {
            localStorage.setItem(k, JSON.stringify(i ? [{path:'/api/next/progress'}] : {v:'draft'}));
            return localStorage.getItem(k);
          });
        }""", keys)
        generation = p.evaluate('nativeGeneration()')
        if event == 'storage':
            other = self.context.new_page()
            other.route('https://flow.invalid/', lambda r: r.fulfill(content_type='text/html', body='<body></body>'))
            other.goto('https://flow.invalid/')
            p.evaluate("addEventListener('storage', e => { if (e.key === 'flow-snap') window.sameSeen = true; })")
            other.evaluate("localStorage.setItem('flow-snap',JSON.stringify({v:1,owner:'u7',mats:{}}))")
            p.wait_for_function('window.sameSeen')
            self.assertEqual(p.evaluate('stopped'), [])
            expect(p.locator('.study-head h1')).to_have_text('Sample imp-a')
            other.evaluate("localStorage.setItem('flow-snap',JSON.stringify({v:1,owner:'u8',mats:{}}))")
        else:
            p.evaluate("""event => {
              const resume = () => event === 'pageshow'
                ? window.dispatchEvent(new PageTransitionEvent(event,{persisted:true}))
                : document.dispatchEvent(new Event(event));
              localStorage.removeItem('flow-snap');
              resume();
              if (!document.querySelector('#pane') || stopped.length) throw Error('missing snapshot blocked');
              if (event === 'pageshow') {
                queueTitle();  // The previous title's announcement is still pending when the account changes.
                localStorage.setItem('flow-snap-epoch',JSON.stringify('next'));
              }
              else localStorage.setItem('flow-snap',JSON.stringify({v:1,owner:'u8',mats:{}}));
              resume();
            }""", event)
        expect(p.locator('#reloadStudy')).to_be_visible(timeout=1200)
        self.assertNotIn('Sample imp-a', p.locator('body').inner_text())
        if event == 'pageshow':
            expect(p.locator('#sr')).to_have_text(p.locator('#view [role=alert]').inner_text())
            self.assertFalse(p.evaluate('staleTitle'))
        self.assertFalse(p.locator('#pane,.study-head,#privateNote').count())
        self.assertGreater(p.evaluate('nativeGeneration()'), generation)
        self.assertTrue({'LONG', 'TTS', 'NAR', 'CLIP', 'MIC'} <= set(p.evaluate('stopped')))
        self.assertEqual(saved, p.evaluate('keys=>keys.map(k=>localStorage.getItem(k))', keys))
        p.evaluate("location.hash='#/m/imp-a/check'")
        p.wait_for_timeout(120)
        expect(p.locator('#reloadStudy')).to_be_visible()
        self.assertEqual(len(calls), 1)
        self.assertFalse(self.errors)

    def test_imported_retry_after_switch(self):
        self.switched_material('before')

    def test_imported_retry_switch_during_request(self):
        self.switched_material('during')

    def test_imported_switch_before_late_error(self):
        self.switched_material('late_error')

    def test_imported_retry_switch_without_snapshot(self):
        self.switched_material('epoch')

    def switched_material(self, when):
        p = self.page
        held = []
        p.route('**/api/next/material?*', lambda r: held.append(r))
        p.route('**/api/next/material?*', lambda r: r.abort('internetdisconnected'), times=1)
        self.open('m/imp-a/listen')
        expect(p.locator('#retry')).to_be_visible()
        other = self.context.new_page()
        other.route('https://flow.invalid/', lambda r: r.fulfill(content_type='text/html', body='<body></body>'))
        other.goto('https://flow.invalid/')
        if when != 'before':
            with p.expect_request('**/api/next/material?*'):
                p.click('#retry')
        other.evaluate("""epoch=>{
          if (epoch) localStorage.setItem('flow-snap-epoch', JSON.stringify('new'));
          else localStorage.setItem('flow-snap', JSON.stringify({v:1,owner:'u8',mats:{}}));
        }""", when == 'epoch')
        if when == 'before':
            p.click('#retry')
        else:
            self.assertEqual(len(held), 1)
            if when == 'late_error':
                expect(p.locator('#reloadStudy')).to_be_visible(timeout=1200)
                with p.expect_event('requestfailed', predicate=lambda req: '/api/next/material?' in req.url):
                    held.pop().abort('internetdisconnected')
                p.wait_for_timeout(100)
                self.assertFalse(p.locator('#retry').count())
            else:
                held.pop().fulfill(json=self.material('imp-a'))
        expect(p.locator('#view')).to_contain_text('账号已切换', timeout=1500)
        self.assertEqual(held, [])
        self.assertFalse(p.locator('#pane,.study-head').count())
        self.assertNotIn('Sample imp-a', p.inner_text('#view'))
        self.assertFalse(other.evaluate("localStorage.getItem('flow-snap')?.includes('imp-a')"))
        self.assertFalse(self.errors)

    def test_imported_late_material_cannot_replace_new_page(self):
        p = self.page
        slow = []

        def material(r):
            if 'id=article' in r.request.url:
                slow.append(r)
                return
            r.fulfill(json=self.material('imp-b'))

        p.route('**/api/next/material?*', material)
        self.send(False)
        self.finish()
        self.assertEqual(len(slow), 1)
        p.evaluate("location.hash='#/m/imp-b/listen'")
        expect(p.locator('#pane .lines')).to_be_visible()
        expect(p.locator('.study-head h1')).to_have_text('Sample imp-b')
        slow.pop().fulfill(json=self.material('article'))
        p.wait_for_timeout(200)
        self.assertEqual(p.inner_text('.study-head h1'), 'Sample imp-b')
        self.assertTrue(p.is_visible('#pane .lines'))
        self.assertTrue(p.url.endswith('#/m/imp-b/listen'))
        self.assertFalse(self.errors)

    def test_article_retry(self):
        self.send(False)
        self.finish(True)
        self.assertTrue(self.go.is_enabled())
        self.assertTrue(self.draft())
        self.assertNotIn('仍可保存', self.page.inner_text('#impBalance'))
        self.assertIn('重试', self.page.inner_text('#impF [role=alert]'))
        self.go.click()
        self.page.wait_for_timeout(80)
        self.finish()
        self.assertIsNone(self.draft())
        self.assertIn('#/m/article/read', self.page.url)

    def test_long_word(self):
        self.open('cards')
        self.page.click('[data-card="1"]')
        self.page.wait_for_selector('#sheet .loading')
        long = dict(CARD, text='internationalization', phonetic='/ˌɪntəˌnæʃənəlaɪˈzeɪʃən/')
        self.pending.pop().fulfill(json=dict(card=long, history=[]))
        self.page.wait_for_selector('#sheetTitle')
        for width in (320, 360, 390):
            self.page.set_viewport_size(dict(width=width, height=640))
            self.assertTrue(self.page.eval_on_selector('#sheetCard', 'x=>x.scrollWidth <= x.clientWidth'), width)
            self.assertTrue(self.page.eval_on_selector('#sheetTitle', 'x=>x.getBoundingClientRect().right <= innerWidth'))

    def test_article_return(self):
        self.send(False)
        self.page.evaluate("location.hash='#/cards'")
        self.page.wait_for_selector('#imp')
        self.page.evaluate("location.hash='#/import'")
        self.field.fill('Next draft')
        self.finish()
        self.assertEqual(self.draft(), 'Next draft')
        self.assertTrue(self.go.is_enabled())

    def test_detail_account(self):
        self.open('cards')
        self.page.click('[data-card="1"]')
        self.page.wait_for_selector('#sheet .loading')
        self.page.evaluate('changeOwner()')
        self.pending.pop().fulfill(json=dict(card=CARD, history=[]))
        self.page.wait_for_timeout(160)
        self.assertFalse(self.page.locator('#sheetTitle').count())

    def test_tablet_account(self):
        self.page.set_viewport_size(dict(width=1024, height=768))
        self.open('cards')
        self.page.click('[data-card="1"]')
        self.page.wait_for_selector('#wdPane .loading')
        self.page.evaluate('changeOwner()')
        self.pending.pop().fulfill(json=dict(card=CARD, history=[]))
        self.page.wait_for_timeout(160)
        self.assertFalse(self.page.locator('#sheetTitle').count())

    def test_late_known_cannot_close_new_sheet(self):
        self.open('cards')
        self.page.click('[data-card="2"]')
        self.page.click('#known')
        self.page.keyboard.press('Escape')
        self.page.click('#imp')
        self.finish()
        self.assertTrue(self.page.locator('#impGo').is_visible())

    def test_failure_without_storage(self):
        self.page.add_init_script("Storage.prototype.setItem=()=>{throw new Error('full')}")
        self.send(True)
        self.finish(True)
        self.assertIsNone(self.draft())
        self.assertTrue(self.go.is_enabled())
        self.assertEqual(self.field.input_value(), 'book')
        self.assertIn('重试', self.page.inner_text('#sheet [role=alert]'))

    def test_other_account_article(self):
        self.send(False)
        self.new_owner_form()
        self.field.fill('other user')
        self.finish()
        self.assertEqual(self.draft(), 'other user')
        self.assertIn('#/import', self.page.url)

    def overdue(self, failure):
        self.open('cards')
        self.page.click('[data-card="1"]')
        self.page.wait_for_selector('#sheet .loading')
        self.page.keyboard.press('Escape')
        self.page.click('[data-card="2"]')
        expect(self.page.locator('#sheetTitle')).to_have_text('second')
        if failure:
            self.finish(True)
        else:
            self.pending.pop().fulfill(json=dict(card=CARD, history=[]))
            self.page.wait_for_timeout(160)
        self.assertEqual(self.page.locator('#sheetTitle').all_text_contents(), ['second'])

    def test_old_card_success(self):
        self.overdue(False)

    def test_old_card_failure(self):
        self.overdue(True)


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        Journey.browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        unittest.main()
