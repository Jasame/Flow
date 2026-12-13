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
    ('handoff', 7, 7, 'none', 'essay', [(7, 'essay'), (8, 'blank')]),
    ('other-first', 7, 7, 'none', 'essay', [(8, 'blank'), (7, 'essay')]),
    ('cold-unbound', None, 0, 'none', None, [(7, 'blank')]),
    ('both-other', 7, 7, 'both', None, [(8, 'blank')]),
    ('both-guest', 7, 7, 'both', None, [(0, 'blank')]),
    ('local-only', 7, 7, 'local', None, [(8, 'blank'), (7, 'essay')]),
    ('mismatch', 7, 8, 'none', 'blank', [(8, 'blank'), (7, 'blank')]),
    ('missing-id', None, 7, 'none', 'blank', [(7, 'blank')]),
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
            events.append('login')
            uid = home_id
            reply = dict(ok=True, username='Sample')
            if login_id is not None:
                reply['user_id'] = login_id
            return route.fulfill(json=reply)
        if req.method != 'GET':
            errors.append('unexpected ' + req.method + ' ' + path)
            return route.abort()
        user = dict(id=uid, username='Sample', age='18+', storage='ok',
                    terms='ok', csrf='fixture') if uid else None
        session = dict(user=user, mail=False, invite=False)
        data = {'/api/next/home': dict(session=session, profile=dict(lang='zh')),
                '/api/session': session, '/api/next/meta': dict(levels=[], goals=[], themes=[]),
                '/api/account/list': dict(items=[]), '/api/health': dict(mail=False, invite=False)}
        if path == '/api/next/home':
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

    ctx.route('**/*', serve)
    try:
        page = open_editor()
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
            page.fill('#authForm [name=username]', 'Sample')
            page.fill('#authForm [name=password]', 'synthetic-input')
            page.evaluate(FAULT, fault)
            start = len(events)
            page.click('#authForm [type=submit]')
            rejected = name in ('mismatch', 'missing-id')
            if rejected:
                page.wait_for_selector('#authErr:not(:empty)')
                if not page.locator('#authForm').is_visible():
                    errors.append('unverified login accepted')
            else:
                page.wait_for_selector('#authForm', state='detached')
                ready(page, start, home_id)
            if events.count('login') != 1 or home_id not in events[events.index('login') + 1:]:
                raise RuntimeError('sign-in not confirmed')
            if rejected:
                for other in (7, 8):
                    if page.evaluate("id => localStorage.getItem('flow-next-draft-box-u' + id + ':write-free')", other):
                        errors.append('unverified transfer')
            else:
                observe(page, 'login', first)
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
