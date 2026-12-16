"""Run python tools/test_guest_handoff.py with Playwright and Chrome. No server required."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from quiet import silent

ORIGIN = 'https://flow.invalid'
TEXT = 'Synthetic guest essay C1.'
# Keep first reopens independent. A successful read can migrate or consume the source.
# name, login response ID, home ID, storage fault, expected editor after login, reopens
CASES = [
    ('guessing', 7, 7, 'none', 'essay', [(7, 'essay')]),
    ('handoff', 7, 7, 'none', 'essay', [(7, 'essay'), (8, 'blank')]),
    ('other-first', 7, 7, 'none', 'essay', [(8, 'blank'), (7, 'essay')]),
    ('cold-unbound', None, 0, 'none', None, [(7, 'blank')]),
    ('both-other', 7, 7, 'both', None, [(8, 'blank')]),
    ('both-guest', 7, 7, 'both', None, [(0, 'blank')]),
    ('local-only', 7, 7, 'local', None, [(8, 'blank'), (7, 'essay')]),
    ('mismatch', 7, 8, 'none', 'blank', [(8, 'blank'), (7, 'blank')]),
    ('missing-id', None, 7, 'none', 'blank', [(7, 'blank')]),
    ('missing-id-no-draft', None, 8, 'none', 'blank', [(8, 'blank')]),
    ('login-lost-other', 8, 8, 'none', 'blank', [(8, 'blank'), (7, 'blank')]),
    ('home-lost-same', 7, 7, 'none', 'essay', [(7, 'essay'), (8, 'blank')]),
    ('login-401-same', 7, 7, 'none', 'essay', [(7, 'essay'), (8, 'blank')]),
    ('offline-before-send', 7, 7, 'none', 'essay', [(7, 'essay'), (8, 'blank')]),
    ('signed-refresh', None, 7, 'none', None, [(8, 'blank')]),
]

# Inject only on the submitting page, after the guest draft has landed.
FAULT = """mode=>{
  window.denied={local:0,idb:0};
  const deny=kind=>{denied[kind]++;throw new DOMException('synthetic','QuotaExceededError')};
  if(mode==='none')return;
  for(const m of ['setItem','removeItem','clear']){
    const native=Storage.prototype[m];
    Storage.prototype[m]=function(...args){
      if(this===localStorage)deny('local');
      return native.apply(this,args);
    };
  }
  if(mode==='both'){
    const tx=IDBDatabase.prototype.transaction;
    IDBDatabase.prototype.transaction=function(names,mode,...rest){
      if(mode==='readwrite')deny('idb');
      return tx.call(this,names,mode,...rest);
    };
  }
}"""


def check(browser, assets, case):
    name, login_id, home_id, fault, first, reopens = case
    retry = name in ('login-lost-other', 'home-lost-same', 'login-401-same')
    rejected = name in ('mismatch', 'missing-id', 'missing-id-no-draft')
    sync_probe = rejected or retry or name in ('handoff', 'offline-before-send', 'guessing')
    uid = 7 if name == 'signed-refresh' else 0
    events, errors, observations = [], [], []
    ctx = browser.new_context(service_workers='block', reduced_motion='reduce')
    ctx.set_default_timeout(5000)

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
        if req.method == 'POST' and path == '/api/next/opentime':
            return route.fulfill(json={'ok': True})
        if req.method == 'POST' and path == '/api/login':
            username = req.post_data_json.get('username')
            expected = 'Other' if events.count('login') and name == 'login-lost-other' else 'Sample'
            if username != expected:
                errors.append('unexpected login identity')
            events.append('login')
            if events.count('login') == 1:
                if name == 'login-lost-other':
                    # The server may have changed its session before the response was lost.
                    uid = 7
                    return route.abort('connectionreset')
                if name == 'login-401-same':
                    return route.fulfill(status=401, json={'error': 'Synthetic refusal'})
            uid = home_id
            reply = dict(ok=True, username=username)
            if login_id is not None:
                reply['user_id'] = login_id
            return route.fulfill(json=reply)
        if sync_probe and req.method == 'POST' and path == '/api/next/vocab/test':
            if uid == 0:
                if req.post_data_json['answers'] == {'fixture': False}:
                    return route.fulfill(json=dict(guessing=True, estimate=0, bands={}, suggest='core'))
                return route.fulfill(json=dict(estimate=1200, bands={}, suggest='basic', titles={}))
            events.append('sync')
            if req.post_data_json != {'answers': {'fixture': True}}:
                errors.append('unexpected sync payload')
            return route.fulfill(json={'ok': True})
        if req.method != 'GET':
            errors.append('unexpected ' + req.method + ' ' + path)
            return route.abort()
        account = 'Other' if uid == 8 and name == 'login-lost-other' else 'Sample'
        user = dict(id=uid, username=account, age='18+', storage='ok',
                    terms='ok', csrf='fixture') if uid else None
        session = dict(user=user, mail=False, invite=False)
        data = {'/api/next/vocab/test': dict(items=['fixture']), '/api/next/home': dict(session=session, profile=dict(lang='zh')),
                '/api/session': session, '/api/next/meta': dict(levels=[], goals=[], themes=[]),
                '/api/account/list': dict(items=[]), '/api/health': dict(mail=False, invite=False)}
        if path == '/api/next/home':
            if name == 'home-lost-same' and events.count('login') == 1:
                events.append('home-lost')
                return route.abort('internetdisconnected')
            events.append(uid)
        return route.fulfill(json=data[path]) if path in data else route.abort()

    def ready(page, start, expected_id):
        page.wait_for_selector('#wrIn')
        # Allow asynchronous IndexedDB fallback and deferred draft restoration to settle.
        page.wait_for_timeout(550)
        if expected_id not in events[start:]:
            raise RuntimeError('missing fresh home for u' + str(expected_id))

    def open_editor():
        page = ctx.new_page()
        page.on('pageerror', lambda e: errors.append(type(e).__name__))
        start = len(events)
        page.goto(ORIGIN + '/#/write')
        ready(page, start, uid)
        return page

    def observe(page, step, expected):
        value = page.input_value('#wrIn')
        actual = 'essay' if value == TEXT else ('blank' if not value else 'other')
        observations.append(f'{step}/u{uid}={actual}')
        if expected and actual != expected:
            errors.append(f'{step}/u{uid} expected {expected}')

    def check_refusal(page):
        page.wait_for_selector('#authErr:not(:empty)')
        page.wait_for_selector('#authForm [type=submit]:enabled')
        page.wait_for_timeout(300)
        if not page.locator('#authForm').is_visible():
            errors.append('unverified login accepted')
        if page.evaluate('window.welcomed'):
            errors.append('unverified welcome toast')
        if 'sync' in events or page.locator('.draft-transfer').count():
            errors.append('unverified sync or transfer action')
        for other in (7, 8):
            if page.evaluate("id => localStorage.getItem('flow-next-draft-box-u' + id + ':write-free')", other):
                errors.append('unverified transfer')

    ctx.route('**/*', serve)
    try:
        page = open_editor()
        if sync_probe:
            # A different unbound result on disk must never replace the test
            # taken here or be sent after the original login response was lost.
            page.evaluate("location.hash = '#/vocab/test'")
            if name != 'guessing':
                page.click('.vtest [data-a="1"]')
                page.wait_for_selector('#useBook')
            if name in ('guessing', 'handoff'):
                # A rejected first attempt transfers nothing. A rejected retest
                # must leave the earlier valid guest answers intact.
                if name == 'handoff':
                    page.click('#retest')
                page.click('.vtest [data-a="0"]')
                page.wait_for_selector('.done-card #retest')
                assert not page.locator('#useBook, .vt-bands, .done-card .huge').count()
                page.click('#retest')
                page.wait_for_selector('.vtest [data-a]')
            page.evaluate("location.hash = '#/write'")
            page.wait_for_selector('#wrIn')
        if name != 'missing-id-no-draft':
            page.fill('#wrIn', TEXT)
            page.wait_for_function("""text => Object.values(localStorage).some(raw => {
              try { return JSON.parse(raw)?.v === text; } catch { return false; }
            })""", arg=TEXT)
            observe(page, 'typed', 'essay')
        if name == 'signed-refresh':
            start = len(events)
            page.reload()
            ready(page, start, 7)
            observe(page, 'refresh', 'essay')
        elif name != 'cold-unbound':
            page.click('#wrGo')
            page.click('.auth [data-tab=pw]')  # a device never signed in opens on 注册 (handoff 5.15): this learner has an account
            page.wait_for_selector('.auth [role=tab][data-tab=pw][aria-selected=true]')
            page.fill('#authForm [name=username]', 'Sample')
            page.fill('#authForm [name=password]', 'synthetic-input')
            # A pre-upgrade, unowned result is not a fallback.
            if sync_probe:
                page.evaluate("""localStorage.setItem('flow-next-guest-test',
                  JSON.stringify({answers: {unowned: true}, at: Date.now()}))""")
            page.evaluate("""() => {
              const toast = document.querySelector('#toast');
              window.welcomed = false;
              new MutationObserver(() => {
                if (/欢迎回来|Welcome back/i.test(toast.textContent)) window.welcomed = true;
              }).observe(toast, {subtree: true, childList: true, characterData: true});
            }""")
            page.evaluate(FAULT, fault)
            if name == 'offline-before-send':
                page.evaluate("Object.defineProperty(navigator, 'onLine', {value:false, configurable:true})")
                page.click('#authForm [type=submit]')
                check_refusal(page)
                if 'login' in events or page.locator('#guestWarning').is_visible():
                    errors.append('an offline attempt must not send or reserve the draft')
                page.evaluate("delete navigator.onLine")
            if retry:
                before = len(events)
                page.click('#authForm [type=submit]')
                check_refusal(page)
                if page.locator('#guestWarning').is_visible() != (name == 'login-lost-other'):
                    errors.append('incorrect same-form warning after interrupted sign-in')
                expected = ['login', 'home-lost'] if name == 'home-lost-same' else ['login']
                if events[before:] != expected:
                    errors.append('unexpected first attempt')
                observations.append('first=' + name.rsplit('-', 1)[0])
                username = 'Other' if name == 'login-lost-other' else 'Sample'
                page.fill('#authForm [name=username]', username)
                page.fill('#authForm [name=password]', 'synthetic-retry')
            start = len(events)
            page.click('#authForm [type=submit]')
            if rejected:
                check_refusal(page)
            else:
                page.wait_for_selector('#authForm', state='detached')
                ready(page, start, home_id)
                observe(page, 'login', first)
            attempt = events[start:]
            if (events.count('login') != 1 + int(retry) or attempt.count('login') != 1
                    or home_id not in attempt[attempt.index('login') + 1:]):
                raise RuntimeError('sign-in not confirmed')
            if sync_probe:
                observations.append(f"sync={events.count('sync')} welcome={page.evaluate('window.welcomed')}")
                if rejected and not page.evaluate("localStorage.getItem('flow-next-guest-test')"):
                    errors.append('unverified login discarded pending sync')
                expected_sync = 0 if rejected or name in ('login-lost-other', 'guessing') else 1
                if events.count('sync') != expected_sync:
                    errors.append('incorrect vocabulary handoff count')
                if not rejected and not page.evaluate('window.welcomed'):
                    errors.append('verified login did not exercise welcome probe')
            if fault != 'none':
                page.evaluate("""Object.defineProperty(navigator, 'clipboard', {configurable: true,
                  value: {writeText: async text => { window.copiedDraft = text; }}})""")
                page.locator('.draft-transfer button').click(timeout=2500)
                if page.evaluate('window.copiedDraft') != TEXT:
                    errors.append('verified author cannot copy the untransferred text')
            elif page.locator('.draft-transfer').count():
                errors.append('unexpected transfer action')
            denied = page.evaluate('window.denied')
            observations.append(f"denied={denied['local']}/{denied['idb']}")
            if fault != 'none' and not denied['local']:
                errors.append('local denial not exercised')
            if fault == 'both' and not denied['idb']:
                errors.append('IDB denial not exercised')
        page.close()
        for uid, expected in reopens:
            page = open_editor()
            observe(page, 'reopen', expected)
            if page.locator('.draft-transfer').count():
                errors.append('transfer exposed on a cold page')
            page.close()
        print(name, *observations, 'FAIL' if errors else 'PASS', *errors, flush=True)
        return not errors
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
                passed += check(browser, assets, case)
            except Exception as exc:
                print(case[0], 'ERROR', type(exc).__name__, str(exc).splitlines()[0][:140], flush=True)
        browser.close()
    print(f'{passed}/{len(CASES)} passed')
    return int(passed != len(CASES))


if __name__ == '__main__':
    raise SystemExit(main())
