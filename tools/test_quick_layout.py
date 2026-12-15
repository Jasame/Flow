"""Local beta guest import sheet, with the channel bar still visible."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from quiet import silent

PUBLIC = Path(__file__).resolve().parents[1] / 'flow/public'
HTML = ((PUBLIC / 'next.html').read_text().replace('__CHANNEL__', 'beta')
        .replace('__ENGLISH_UI__', 'auto').replace('__ASSET__', 'local')
        .replace('/apple-touch-icon.png', '/apple-touch-icon-beta.png')
        .replace("fill='%231f9d55'", "fill='%23e8590c'"))
ASSETS = {'/': ('text/html', HTML)}
for ext, mime in [('js', 'application/javascript'), ('css', 'text/css')]:
    ASSETS['/next.' + ext] = (mime, '\n'.join(f.read_text() for f in sorted((PUBLIC / 'src/next').glob('*.' + ext))))


def serve(route):
    url = urlsplit(route.request.url)
    if url.hostname != 'flow.invalid':
        return route.abort()
    if url.path in ASSETS:
        mime, body = ASSETS[url.path]
        return route.fulfill(content_type=mime, body=body)
    session = dict(user=None, mail=True, invite=True)
    return route.fulfill(json={
        '/api/session': session, '/api/next/home': dict(session=session, stats=dict(new=0, due=0)),
        '/api/next/tips': dict(seen=['beta-hello']),
        '/api/account/list': dict(staff=False, items=[
            dict(id=i, username=name, teacher=False, current=False) for i, name in [(7, 'Sample'), (8, 'W' * 40)]]),
    }.get(url.path, {}))


def check(browser, lang, w, h, look):
    ctx = browser.new_context(viewport=dict(width=w, height=h), has_touch=True, is_mobile=True,
                              service_workers='block', reduced_motion='reduce')
    ctx.route('**/*', serve)
    # its accounts are remembered, so it has signed in before: the sheet opens on 登录 (handoff 5.15)
    ctx.add_init_script(f"""localStorage.setItem('flow-channel','"beta"');
        localStorage.setItem('flow-signed-in','1');
        localStorage.setItem('flow-lang','"{lang}"');
        localStorage.setItem('flow-next-text',JSON.stringify({{look:'{look}'}}));""")
    # Keep navigator.onLine true so the account chooser is offered. All requests are intercepted.
    p = ctx.new_page()
    p.set_default_timeout(3000)
    p.goto('https://flow.invalid/#/import')
    p.wait_for_selector('#quickLogin')
    p.wait_for_selector('#betaBar')
    p.wait_for_function("lang => document.documentElement.lang.startsWith(lang)", arg=lang)
    p.evaluate('document.fonts.ready')
    p.wait_for_function("!document.getAnimations().some(a => a.playState === 'running' && a.effect.target === sheetCard)")
    p.wait_for_function("lang => quickLogin.textContent.includes(lang === 'en' ? 'Quick sign-in' : '本机账号快速登录')",
                        arg=lang)
    p.wait_for_selector('#sheetCard .auth')
    # Sample before any interaction can scroll the sheet.
    result = p.evaluate("""() => {
        const card = document.querySelector('#sheetCard'), auth = card.querySelector('.auth');
        const notice = getComputedStyle(auth, '::before');
        const buttons = [...auth.querySelectorAll('[role=tab], #quickLogin')];
        const hit = e => {
            const r = e.getBoundingClientRect();
            return r.height >= 44 && r.width >= 44 && [.1,.5,.9].every(x => [.1,.5,.9].every(y =>
                e.contains(document.elementFromPoint(r.x+x*r.width, r.y+y*r.height))));
        };
        const r = quickLogin.getBoundingClientRect();
        return {top:r.top, bottom:r.bottom, hit:buttons.length === 3 && buttons.every(hit),
                notice:notice.display !== 'none' && notice.content.includes('flowlang.cn'),
                scroll:card.scrollTop, overflow:card.scrollWidth - card.clientWidth};
    }""")
    print(lang, look, w, h, result, flush=True)
    assert result['notice'] and result['hit'] and not result['overflow'] and not result['scroll']
    assert result['bottom'] <= h
    p.tap('#quickLogin')
    p.wait_for_selector('[data-quick-id="7"]')
    assert p.evaluate("document.activeElement.dataset.quickId === '7' && sheetCard.scrollWidth === sheetCard.clientWidth")
    p.keyboard.press('Tab')
    assert p.evaluate("document.activeElement.dataset.quickId === '8'")
    p.keyboard.press('Escape')
    assert p.evaluate("document.activeElement === quickLogin && !authForm.hidden")
    p.keyboard.press('Tab')
    assert p.evaluate("document.activeElement.id === 'username'")
    if (w, h) == (320, 320):
        # The condensed sheet still needs room to scroll to the password submit button.
        posts = []

        def reject(route):
            posts.append(route.request.method)
            route.fulfill(status=400, json=dict(error='Synthetic rejection'))

        p.route('https://flow.invalid/api/login', reject)
        p.fill('#username', 'Sample')
        p.fill('#current-password', 'synthetic-input')
        submit = p.locator('#authForm [type=submit]')
        submit.scroll_into_view_if_needed()
        x, y = submit.evaluate("""el => {
            const r = el.getBoundingClientRect(), card = document.querySelector('#sheetCard');
            const x = r.left+r.width/2, y = r.top+r.height/2;
            if (!card.scrollTop || r.height < 44 || r.top < card.getBoundingClientRect().top ||
                r.bottom > innerHeight || !el.contains(document.elementFromPoint(x,y))) return [];
            return [x,y];
        }""")
        assert not posts
        p.touchscreen.tap(x, y)
        p.wait_for_selector('#authErr:not(:empty)')
        assert posts == ['POST']
    p.tap('[data-tab="reg"]')
    p.wait_for_selector('#suggestName')
    # Exercise the legend after shrinking from a wider split, then restore the link checks.
    sizes = [(507, 760), (320, 740), (674, 720), (480, 280), (320, 320)] if w == 320 else []
    for width, height in sizes + [(w, h)]:
        if sizes:
            p.set_viewport_size(dict(width=width, height=height))
            p.wait_for_function('([w, h]) => innerWidth === w && innerHeight === h', arg=[width, height])
        assert p.locator('#authForm .agefs legend .hint').evaluate('''hint => {
            const sheet = document.querySelector('#sheetCard');
            const box = sheet.getBoundingClientRect(), r = hint.getBoundingClientRect();
            return r.width > 0 && r.left >= box.left - 1 && r.right <= box.right + 1 &&
              sheet.scrollWidth <= sheet.clientWidth + 1;
        }'''), (lang, look, width, height)
    links = p.locator('.auth .doc-link')
    assert links.count() == 2
    for link in links.all():
        link.scroll_into_view_if_needed()
        assert link.evaluate("""e => {
            const r = e.getBoundingClientRect();
            return r.height >= 44 && e.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
        }""")
    ctx.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        b = pw.chromium.launch(channel='chrome', args=['--disable-background-networking',
                                                     '--host-resolver-rules=MAP * ~NOTFOUND'])
        for lang in ('en', 'zh'):
            for look in ('normal', 'big'):
                for w, h in [(480, 280), (480, 220), (320, 568), (568, 320), (320, 320)]:
                    check(b, lang, w, h, look)
        b.close()
