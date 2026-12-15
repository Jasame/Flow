"""Local Chrome regression for the guest password sheet. Run python tools/test_quick_login.py."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from quiet import silent

ORIGIN = 'https://flow.invalid'
# Exceed the writing form's ten-word minimum so accidental submissions hit the POST guard.
TEXT = 'This synthetic quick login essay should remain in the editor until I submit it.'
ACCOUNT = '#quickAccounts [data-quick-id="7"]'
USER = '#authForm [name=username]'
PASSWORD = '#authForm [name=password]'
FAILURES = ('mismatch', 'gone', 'offline-switch', 'offline-home')
CANCEL = ('cancel-switch', 'cancel-home')
CHOICES = ('touch', 'keyboard', 'repeat') + FAILURES + CANCEL
RECONNECT = ('reconnect-open', 'reconnect-same-name', 'reconnect-empty', 'reconnect-late',
             'reconnect-typing', 'start-offline')
CASES = CHOICES + RECONNECT + ('offline-list', 'collapse', 'late', 'empty', 'staff', 'reg', 'code', 'reset', 'teacher', 'add')


def tab_to(page, selector):
    for _ in range(20):
        if page.evaluate('s => document.activeElement.matches(s)', selector):
            return
        page.keyboard.press('Tab')
    raise AssertionError('Tab did not reach ' + selector)


def check(browser, assets, case):
    uid = 8 if case == 'add' else 0
    items = [dict(id=7, username='Sample', current=False, teacher=False)]
    if case == 'add':
        items.insert(0, dict(id=8, username='Current', current=True, teacher=False))
    if case == 'keyboard':
        items.append(dict(id=8, username='Second', current=False, teacher=False))
    if case == 'empty':
        items.clear()
    listing = dict(items=items, staff=case == 'staff')
    events, errors, held = [], [], []
    ctx = browser.new_context(service_workers='block', reduced_motion='reduce',
                              has_touch=case == 'touch', viewport=dict(width=390, height=844))
    ctx.set_default_timeout(4000)
    # this device has signed in before (its accounts are remembered): the sheet opens on 登录 (handoff 5.15)
    ctx.add_init_script("try { localStorage.setItem('flow-signed-in', '1'); } catch (e) {}")

    def serve(route):
        nonlocal uid
        req = route.request
        url = urlsplit(req.url)
        path = url.path
        if url.netloc != 'flow.invalid' or url.scheme != 'https':
            return route.abort()
        if req.method == 'GET' and path in assets:
            mime, body = assets[path]
            return route.fulfill(content_type=mime, body=body)
        if req.method == 'POST':
            if path == '/api/next/opentime':
                return route.fulfill(json={'ok': True})
            if case == 'teacher' and path == '/api/teacher/check':
                return route.fulfill(json=dict(ok=True, expires='fixture'))
            if path == '/api/next/vocab/test':
                if req.post_data_json != {'answers': {'fixture': True}}:
                    errors.append('unexpected vocabulary payload')
                if not uid and 'switch' not in events:
                    events.append('quiz')
                    return route.fulfill(json=dict(estimate=1200, bands={}, suggest='basic', titles={}))
                events.append('sync')
                return route.fulfill(json={'ok': True})
            if path == '/api/account/switch':
                events.append('switch')
                if req.post_data_json != {'id': 8 if case in RECONNECT else 7}:
                    errors.append('unexpected switch payload')
                if case == 'offline-switch':
                    events.append(case)
                    return route.abort('internetdisconnected')
                if case == 'gone':
                    items.clear()
                    return route.fulfill(status=404, json=dict(code='switch_gone', error='请重新登录'))
                uid = 8 if case == 'mismatch' or case in RECONNECT else 7
                if case in ('repeat', 'cancel-switch') and events.count('switch') == 1:
                    held.append(route)
                    return
                return route.fulfill(json=dict(ok=True, username='Sample'))
            if path == '/api/login' and case in ('collapse', 'late'):
                events.append('password')
                uid = 7
                return route.fulfill(json=dict(ok=True, username='Sample', user_id=7))
        if req.method != 'GET':
            errors.append('unexpected ' + req.method + ' ' + path)
            return route.abort()
        if path == '/api/account/list':
            events.append('list')
            if case == 'offline-list':
                events.append(case)
                return route.abort('internetdisconnected')
            if case == 'late' and events.count('list') == 1:
                held.append(route)
                return
            return route.fulfill(json=listing)
        user = dict(id=uid, username='Current' if case == 'add' else 'Sample', age='18+',
                    storage='ok', terms='ok', csrf='fixture') if uid else None
        session = dict(user=user, mail=True, invite=False)
        data = {'/api/next/vocab/test': dict(items=['fixture']),
                '/api/next/home': dict(session=session, profile=dict(lang='zh')),
                '/api/session': session, '/api/next/meta': dict(levels=[], goals=[], themes=[]),
                '/api/health': dict(mail=True, invite=False)}
        if path == '/api/next/home':
            if case == 'offline-home' and uid == 7:
                events.append(case)
                return route.abort('internetdisconnected')
            if case in ('touch', 'cancel-home') and uid == 7 and 'home7' not in events:
                held.append((route, data[path]))
                return
            events.append('home' + str(uid))
        return route.fulfill(json=data[path]) if path in data else route.abort()

    def release(reply=None):
        for _ in range(80):
            if held:
                if case in CANCEL:
                    # Cancel only once the precise request is in flight, then return success.
                    page.click('.auth [data-close]')
                    page.wait_for_selector('#authForm', state='detached')
                    check_writing()
                    no_transfer()
                if reply is None:
                    request, home = held.pop()
                    page.wait_for_timeout(150)
                    no_transfer()
                    events.append('home7')
                    request.fulfill(json=home)
                else:
                    held.pop().fulfill(json=reply)
                return
            page.wait_for_timeout(25)
        raise AssertionError('missing delayed request')

    def no_transfer():
        assert 'sync' not in events and not page.locator('.draft-transfer').count()
        assert not page.evaluate("""() => [7,8].some(id =>
            localStorage.getItem('flow-next-draft-box-u' + id + ':write-free'))"""), 'unverified draft transfer'

    def check_writing():
        assert page.url == writing_url, ('lost writing route', writing_url, page.url)
        assert page.locator('#wrIn[data-draft="write-free"]').is_visible(), 'not free writing'
        assert page.locator('.wr-types [href="#/write/free"][aria-selected="true"]').is_visible()
        assert page.input_value('#wrIn') == TEXT, 'lost writing text'

    def reconnect():
        quick = page.locator('#quickLogin')
        if case == 'reconnect-late':
            page.wait_for_function("typeof window.releaseList === 'function'")
        elif case != 'start-offline':
            quick.wait_for()
            if case == 'reconnect-open':
                quick.click()
                page.wait_for_selector(ACCOUNT)
        ctx.set_offline(True)
        page.wait_for_function('!navigator.onLine')
        page.wait_for_timeout(100)
        assert not quick.is_visible() and page.locator(USER).is_visible(), 'stale picker offline'
        assert 'Sample' not in page.locator('.auth').inner_html(), 'name left offline'
        items[:] = [] if case == 'reconnect-empty' else [
            dict(id=8, username='Sample', current=False, teacher=False)]
        if case == 'reconnect-typing':
            page.fill(USER, 'Manual')
            page.fill(PASSWORD, 'synthetic-input')
        count = events.count('list')
        ctx.set_offline(False)
        page.wait_for_function('navigator.onLine')
        if case in ('reconnect-empty', 'reconnect-typing'):
            page.wait_for_timeout(500)
            assert not quick.is_visible()
            if case == 'reconnect-empty':
                assert events.count('list') == count + 1, events
            else:
                assert page.evaluate('s => document.activeElement.matches(s)', PASSWORD)
                assert page.input_value(USER) == 'Manual' and page.input_value(PASSWORD) == 'synthetic-input'
            page.click('.auth [data-close]')
            page.wait_for_selector('#authForm', state='detached')
            count = events.count('list')
            ctx.set_offline(True)
            ctx.set_offline(False)
            page.wait_for_timeout(250)
            assert events.count('list') == count and 'switch' not in events
            return
        quick.wait_for()
        assert events.count('list') == count + 1 and 'switch' not in events, events
        if case == 'reconnect-late':
            page.evaluate('window.releaseList()')
            page.wait_for_timeout(200)
        assert 'Sample' not in page.locator('.auth').inner_html()
        quick.click()
        new = page.locator('#quickAccounts [data-quick-id="8"]')
        new.wait_for()
        assert not page.locator(ACCOUNT).count() and 'switch' not in events
        new.click()
        page.wait_for_selector('#authForm', state='detached')
        page.wait_for_function("text => document.querySelector('#wrIn')?.value === text", arg=TEXT)
        assert events.count('switch') == 1 and 'home8' in events, events
        check_writing()

    ctx.route('**/*', serve)
    page = ctx.new_page()
    page.on('pageerror', lambda e: errors.append(type(e).__name__))
    try:
        route = {'teacher': 'teacher/fixture', 'add': 'me'}.get(case, 'write')
        page.goto(ORIGIN + '/#/' + route)
        if case == 'add':
            page.click('#meSwitchTop')
            page.click('#swAdd')
        elif case != 'teacher':
            page.wait_for_selector('#wrIn')
            if case in CHOICES:
                page.evaluate("location.hash='#/vocab/test'")
                page.click('.vtest [data-a="1"]')
                page.wait_for_selector('#useBook')
                page.evaluate("location.hash='#/write'")
            page.fill('#wrIn', TEXT)
            page.wait_for_function("""text => Object.values(localStorage).some(raw => {
              try { return JSON.parse(raw)?.v === text; } catch { return false; }
            })""", arg=TEXT)
            # writeView canonicalizes #/write before the login sheet opens.
            writing_url = page.url
            assert writing_url == ORIGIN + '/#/write/free', writing_url
            check_writing()
            if case == 'start-offline':
                ctx.set_offline(True)
                page.wait_for_function('!navigator.onLine')
            if case == 'reconnect-late':
                # Hold an already received response so even transport cancellation cannot hide a stale render.
                page.evaluate("""() => {
                  const fetch = window.fetch;
                  let first = true;
                  window.fetch = async (...args) => {
                    const response = await fetch(...args);
                    if (first && new URL(response.url).pathname === '/api/account/list') {
                      first = false;
                      const saved = new Response(await response.text());
                      await new Promise(resolve => window.releaseList = resolve);
                      return saved;
                    }
                    return response;
                  };
                }""")
            if case in ('offline-list', 'empty', 'staff'):
                # A busy runner can delay dispatch past a fixed sleep. Check
                # that the actual request has finished (or failed offline).
                event = 'requestfailed' if case == 'offline-list' else 'requestfinished'
                with page.expect_event(event, predicate=lambda req: urlsplit(req.url).path == '/api/account/list'):
                    page.click('#wrGo')
            else:
                page.click('#wrGo')
        page.wait_for_selector('#authForm')
        if case in RECONNECT:
            reconnect()
            assert not errors, errors
            print(case, 'PASS', *events, flush=True)
            return
        if case in ('reg', 'reset', 'code'):
            page.click(f'[data-tab="{case}"]')
            page.wait_for_selector('#authForm [name=email]')
        quick = page.locator('#quickLogin')
        if case in ('offline-list', 'empty', 'staff', 'reg', 'reset', 'code', 'teacher', 'add'):
            page.wait_for_timeout(450)
            if case in ('offline-list', 'empty', 'staff'):
                assert 'list' in events, 'list response never exercised'
            if case == 'offline-list':
                assert case in events and page.locator(PASSWORD).is_editable()
                check_writing()
            assert not quick.is_visible() and not page.locator(ACCOUNT).is_visible(), 'unexpected quick option'
        elif case == 'late':
            page.fill(USER, 'Sample')
            page.fill(PASSWORD, 'synthetic-input')
            release(listing)
            page.wait_for_timeout(450)
            assert page.evaluate('s => document.activeElement.matches(s)', PASSWORD), 'focus stolen'
            assert page.input_value(USER) == 'Sample' and page.input_value(PASSWORD) == 'synthetic-input'
        else:
            quick.wait_for(timeout=3000)
            assert 'list' in events and 'Sample' not in page.locator('.auth').inner_html(), 'name before expand'
            assert 'switch' not in events and not errors, (events, errors)
            account = page.locator(ACCOUNT)
            if case == 'keyboard':
                tab_to(page, '#quickLogin')
                page.keyboard.press('Enter')
            elif case == 'touch':
                quick.tap()
            else:
                quick.click()
            account.wait_for()
            assert 'Sample' in account.inner_text() and 'switch' not in events
            if case == 'collapse':
                quick.click()
                account.wait_for(state='hidden')
                page.fill(USER, 'Sample')
                page.fill(PASSWORD, 'synthetic-input')
            elif case == 'keyboard':
                # Synthetic Tab has no browser traversal. Require the picker itself to move
                # focus when WebKit skips buttons with full keyboard access off.
                assert account.evaluate("""el => document.activeElement === el &&
                    !el.dispatchEvent(new KeyboardEvent('keydown', {key:'Tab', bubbles:true, cancelable:true}))""")
                second = '#quickAccounts [data-quick-id="8"]'
                assert page.locator(second).evaluate('el => document.activeElement === el')
                for key, target in [('Tab', '.auth [data-close]'), ('Tab', '[data-tab=reg]'),
                                    ('Shift+Tab', '.auth [data-close]'), ('Shift+Tab', second),
                                    ('Shift+Tab', ACCOUNT), ('Shift+Tab', '#quickLogin'), ('Tab', ACCOUNT),
                                    ('Escape', '#quickLogin'), ('Tab', USER), ('Shift+Tab', '#quickLogin'),
                                    ('Enter', ACCOUNT)]:
                    page.keyboard.press(key)
                    assert page.evaluate('s => document.activeElement.matches(s)', target), (key, target)
                assert 'switch' not in events
                page.keyboard.press('Enter')
            elif case == 'touch':
                account.tap()
                release()
            elif case in CANCEL:
                account.click()
                release(None if case == 'cancel-home' else dict(ok=True, username='Sample'))
            elif case == 'repeat':
                account.evaluate('button => { button.click(); button.click(); }')
                release(dict(ok=True, username='Sample'))
            else:
                account.click()

        if case in ('collapse', 'late'):
            assert 'password' not in events
            page.click('#authForm [type=submit]')
            page.wait_for_selector('#authForm', state='detached')
            assert events.count('password') == 1 and 'home7' in events
        if case in CHOICES:
            if case in CANCEL:
                page.wait_for_timeout(650)
                no_transfer()
                assert not page.locator('#authForm').count()
                assert 'home7' not in events if case == 'cancel-switch' else events.count('home7') == 1
                assert not page.locator('#toast.show').count(), 'unexpected toast after cancellation'
            elif case in FAILURES:
                page.wait_for_selector('#authErr:not(:empty)')
                page.wait_for_selector('#authForm [type=submit]:enabled')
                page.wait_for_timeout(350)
                no_transfer()
                assert page.locator('#authErr').is_visible()
                if case.startswith('offline-'):
                    assert case in events and page.locator(PASSWORD).is_editable()
                if case == 'mismatch':
                    assert 'home8' in events[events.index('switch') + 1:]
            else:
                page.wait_for_selector('#authForm', state='detached')
                page.wait_for_function("text => document.querySelector('#wrIn')?.value === text", arg=TEXT)
                page.wait_for_timeout(400)
                assert events.count('sync') == 1 and events.index('switch') < events.index('home7') < events.index('sync')
                check_writing()
                page.reload()
                page.wait_for_function("text => document.querySelector('#wrIn')?.value === text", arg=TEXT)
                assert events.count('home7') >= 2 and events.count('sync') == 1
            check_writing()
            assert events.count('quiz') == 1 and events.count('switch') == 1, events
        else:
            assert 'switch' not in events, events
        assert not errors, errors
        print(case, 'PASS', *events, flush=True)
    finally:
        ctx.close()


def main():
    root = Path(__file__).resolve().parents[1] / 'flow/public'
    assets = {'/': ('text/html', (root / 'next.html').read_text().replace('__ENGLISH_UI__', 'on'))}
    for ext, mime in [('js', 'application/javascript'), ('css', 'text/css')]:
        files = sorted((root / 'src/next').glob('*.' + ext))
        assets['/next.' + ext] = (mime, '\n'.join(f.read_text() for f in files))
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome', args=[
            '--disable-background-networking', '--disable-sync', '--host-resolver-rules=MAP * ~NOTFOUND'])
        passed = 0
        for case in CASES:
            try:
                check(browser, assets, case)
                passed += 1
            except Exception as exc:
                detail = (str(exc) or 'assertion').splitlines()[0][:140]
                print(case, 'FAIL', type(exc).__name__, exc.__traceback__.tb_next.tb_lineno, detail, flush=True)
        browser.close()
    print(f'{passed}/{len(CASES)} passed')
    return int(passed != len(CASES))


if __name__ == '__main__':
    raise SystemExit(main())
