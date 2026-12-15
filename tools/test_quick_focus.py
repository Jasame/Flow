"""Local mobile regression for language undo and disappearing quick accounts."""
from playwright.sync_api import sync_playwright
from quiet import silent
from test_quick_layout import serve

FIRST = '[data-quick-id="7"]'


def check(browser, width, height, lang):
    ctx = browser.new_context(viewport=dict(width=width, height=height), has_touch=True,
                              is_mobile=True, service_workers='block', reduced_motion='reduce')
    ctx.route('**/*', serve)
    posts = []

    def expired(route):
        posts.append(route.request.post_data_json)
        route.fulfill(status=409, json=dict(code='switch_gone', error='Expired'))

    ctx.route('https://flow.invalid/api/account/switch', expired)
    # its accounts are remembered, so it has signed in before: the sheet opens on 登录 (handoff 5.15)
    ctx.add_init_script("""localStorage.setItem('flow-channel','"beta"');
        localStorage.setItem('flow-signed-in','1');
        localStorage.setItem('flow-next-text','{"look":"big"}');""")
    p = ctx.new_page()
    p.set_default_timeout(4000)

    def switch_language():
        p.tap(f'[data-lang={lang}]')
        if lang == 'en':
            p.tap('#langGo')
        p.wait_for_selector(f'html[lang^={lang}] [data-lang={lang}][aria-checked=true]')

    try:
        p.goto('https://flow.invalid/#/me/habits')
        if lang == 'zh':
            p.evaluate("""localStorage.setItem('flow-lang','"en"')""")
            p.reload()
        switch_language()
        p.wait_for_selector('.lang-undo button')
        p.goto('https://flow.invalid/#/import')
        p.tap('#quickLogin')
        p.wait_for_selector(FIRST)
        hits = p.locator(FIRST).evaluate("""el => {
            const r = el.getBoundingClientRect();
            return [.1,.5,.9].flatMap(x => [.1,.5,.9].map(y =>
                el.contains(document.elementFromPoint(r.left+r.width*x, r.top+r.height*y)))).filter(Boolean).length;
        }""")
        print(width, lang, 'hits', hits, flush=True)
        assert hits == 9 and not p.locator('.lang-undo').is_visible()
        p.keyboard.press('Escape')
        p.keyboard.press('Escape')
        p.tap('.lang-undo button')
        previous = 'zh' if lang == 'en' else 'en'
        p.wait_for_selector(f'html[lang^={previous}] #quickLogin')
        # Switch back through settings to check the failed-login message in this locale.
        p.keyboard.press('Escape')
        p.goto('https://flow.invalid/#/me/habits')
        switch_language()
        p.goto('https://flow.invalid/#/import')
        p.tap('#quickLogin')
        p.wait_for_selector(FIRST)
        assert p.locator(FIRST).evaluate('el => el === document.activeElement')
        ctx.set_offline(True)
        p.wait_for_selector('#username')
        assert p.evaluate('document.activeElement === sheetCard && sheetCard.scrollTop === 0')
        ctx.set_offline(False)
        p.wait_for_selector('#quickLogin')
        assert p.evaluate('document.activeElement === sheetCard')
        p.tap('#quickLogin')
        p.tap(FIRST)
        p.wait_for_function("""expected => {
            const err = document.querySelector('#authErr');
            return err && err.textContent.includes(expected) && document.activeElement === err;
        }""", arg='已过期' if lang == 'zh' else 'expired')
        p.wait_for_selector('#username')
        assert p.locator('#authErr').evaluate("""el => {
            const r = el.getBoundingClientRect();
            return document.activeElement === el && el.getAttribute('role') === 'alert' &&
                el.contains(document.elementFromPoint(r.left+r.width/2, r.top+r.height/2));
        }""")
        assert ('已过期' if lang == 'zh' else 'expired') in p.inner_text('#authErr')
        assert posts == [{'id': 7}]
        p.fill('#username', 'Sample')
        ctx.set_offline(True)
        p.wait_for_function('!navigator.onLine')
        ctx.set_offline(False)
        p.wait_for_function('navigator.onLine')
        assert p.evaluate('document.activeElement === username && username.value === "Sample"')
        print(width, lang, 'PASS', flush=True)
    finally:
        ctx.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking',
                                     '--disable-sync', '--host-resolver-rules=MAP * ~NOTFOUND'])
        for size in [(480, 220), (320, 568), (390, 844)]:
            for language in ['en', 'zh']:
                check(browser, *size, language)
        browser.close()
