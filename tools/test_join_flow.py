"""Local Chrome regression for sign-in and registration. Run python tools/test_join_flow.py."""
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from quiet import silent

EMAIL = 'fixture-orchid@example.invalid'
PASSWORD = 'synthetic-only-pass'
USER = 'SampleOrchid'
FORM = '#authForm '
SUBMIT = FORM + '[type=submit]'


def field(page, name):
    return page.locator(FORM + f'[name="{name}"]')


def tab(page, name):
    page.locator(f'.auth [data-tab="{name}"]:visible').first.click()
    page.locator({'pw': FORM + '[name=username]', 'code': FORM + '[name=code]',
                  'reg': FORM + '[name=consent]', 'reset': FORM + '[name=password]'}[name]).wait_for(state='attached')


def paste(page, text):
    # No system clipboard. Untrusted paste events don't insert text by default.
    code = field(page, 'code')
    code.fill('')
    default = code.evaluate("""(el, text) => {
        const data = new DataTransfer();
        data.setData('text/plain', text);
        return el.dispatchEvent(new ClipboardEvent('paste', {clipboardData:data, bubbles:true, cancelable:true}));
    }""", text)
    if default:
        page.keyboard.insert_text(text)


def check(browser, assets, lang, case, mail):
    posts, errors, pending = [], [], []
    session = dict(user=None, mail=mail, invite=False)
    data = {'/api/next/home': dict(session=session, profile=None), '/api/session': session,
            '/api/next/meta': dict(levels=[], goals=[], themes=[]), '/api/account/list': dict(items=[], staff=False),
            '/api/health': dict(mail=mail, invite=False)}

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        path = url.path
        if url.scheme != 'https' or url.netloc != 'flow.invalid':
            return route.abort()
        if req.method == 'GET':
            if path in assets:
                mime, body = assets[path]
                return route.fulfill(content_type=mime, body=body)
            return route.fulfill(json=data[path]) if path in data else route.abort()
        if req.method == 'POST' and path == '/api/next/opentime':
            return route.fulfill(json={'ok': True})
        if req.method == 'POST' and path == '/api/auth/code' and case.startswith('refill-'):
            posts.append((path, req.post_data_json))
            return route.fulfill(json={'ok': True})
        if req.method == 'POST' and path == '/api/auth/code' and case.startswith('late-'):
            pending.append(route)
            return
        if req.method == 'POST' and path in ('/api/login', '/api/register', '/api/auth/reset'):
            posts.append((path, req.post_data_json))
            if case == 'interrupted':
                return route.abort('connectionreset')
            return route.fulfill(status=400, json={'error': 'Synthetic refusal'})
        errors.append(req.method + ' ' + path)
        return route.abort()

    ctx = browser.new_context(service_workers='block', reduced_motion='reduce', viewport=dict(width=390, height=844))
    ctx.set_default_timeout(3000)
    ctx.route('**/*', serve)
    if lang == 'en':
        ctx.add_init_script("localStorage.setItem('flow-lang', JSON.stringify('en'))")
    page = ctx.new_page()
    page.on('pageerror', lambda exc: errors.append(str(exc)[:100]))
    user, password, email, code, consent = [field(page, k) for k in ('username', 'password', 'email', 'code', 'consent')]

    def untouched():
        assert not page.locator(FORM + '[name=age]:checked').count(), 'age selected'
        assert not consent.is_checked(), 'consent selected'

    def blocked():
        page.click(SUBMIT)
        page.wait_for_function("document.querySelector('#authErr').textContent.trim().length > 0")
        assert not posts, 'validation bypassed'

    try:
        if case == 'reset-link':
            page.goto('https://flow.invalid/#reset=synthetic')
            page.wait_for_selector('#rlForm')
            detail = page.locator('#rlForm').locator('..').inner_text()
            terms = ('30 分钟', '24 小时', '管理员', '邮件') if lang == 'zh' else (
                '30 minutes', '24 hours', 'admin', 'email')
            assert all(term in detail.lower() for term in terms), detail
            assert not errors and not posts
            return
        if case == 'interrupted':
            page.goto('https://flow.invalid/#/write')
            page.fill('#wrIn', 'Synthetic guest draft')
            page.click('#wrGo')
        else:
            page.goto('https://flow.invalid/#/me')
            page.click('#lg')
        tab(page, 'pw')  # a device never signed in opens on 注册 (handoff 5.15); the cases below start from 登录
        user.wait_for()
        assert page.locator('html').get_attribute('lang').split('-')[0] == lang
        page.evaluate("""() => {
          window.submits = 0;
          document.addEventListener('submit', e => { if (e.target.id === 'authForm') window.submits++; }, true);
        }""")
        if not mail:
            assert not page.locator('.auth [data-tab=code], .auth [data-tab=reset]').count()
        if case == 'interrupted':
            warning = page.locator('#guestWarning')
            assert not warning.is_visible()
            user.fill(USER)
            password.fill(PASSWORD)
            page.click(SUBMIT)
            warning.wait_for()
            detail = warning.inner_text().lower()
            terms = ('只关闭登录框', '另存草稿', '刷新', '关闭网页') if lang == 'zh' else (
                'only the sign-in dialog', 'save a copy', 'refresh', 'close the page')
            assert all(term in detail for term in terms), detail
            page.click('.auth [data-close]')
            assert page.input_value('#wrIn') == 'Synthetic guest draft'
            assert len(posts) == 1 and posts[0][0] == '/api/login'
        elif case == 'password-fields':
            def missing(field, zh, en):
                assert not posts, 'incomplete sign-in sent'
                assert field.evaluate('el => el === document.activeElement')
                assert field.get_attribute('aria-invalid') == 'true'
                assert page.inner_text('#authErr') == (en if lang == 'en' else zh)

            user.fill(USER)
            user.press('Enter')
            page.wait_for_selector('#authErr:not(:empty)')
            missing(password, '请输入密码', 'Enter your password')
            user.fill('   ')
            password.fill(PASSWORD)
            page.click(SUBMIT)
            missing(user, '请输入用户名或邮箱', 'Enter your username or email')
            user.fill(' ' + USER + ' ')
            with page.expect_response('**/api/login'):
                password.press('Enter')
            assert len(posts) == 1 and posts[0][0] == '/api/login'
            assert posts[0][1]['username'] == USER and posts[0][1]['password'] == PASSWORD
        elif case.startswith('refill-'):
            # The initial email can come from the password tab, without an input event.
            user.fill(EMAIL)
            tab(page, case.split('-')[1])
            assert email.input_value() == EMAIL
            send = page.locator(FORM + '[data-send]')
            send.click()
            page.wait_for_function("document.activeElement === document.querySelector('#authForm [name=code]')")
            code.fill('012345')
            email.fill(EMAIL)
            assert code.input_value() == '012345' and send.is_disabled(), 'same email reset code or countdown'
            email.fill('other@example.invalid')
            assert not code.input_value() and send.is_enabled(), 'new email retained code or countdown'
            email.fill(EMAIL)
            assert not code.input_value() and send.is_enabled(), 'old code restored'
            assert len(posts) == 1 and posts[0][0] == '/api/auth/code' and posts[0][1]['email'] == EMAIL
            assert page.evaluate('window.submits') == 0
        elif case == 'late-initial':
            # Refill and send in the first frame, before the sheet's delayed initial focus.
            user.fill(EMAIL)
            with page.expect_request('**/api/auth/code'):
                page.evaluate("""() => {
                    const watch = new MutationObserver(() => {
                        const send = document.querySelector('#authForm [data-send]');
                        if (!send) return;
                        watch.disconnect();
                        send.focus(); send.click();
                    });
                    watch.observe(document.body, {childList: true, subtree: true});
                    document.querySelector('.auth [data-tab="reset"]').click();
                }""")
            page.wait_for_timeout(80)
            assert len(pending) == 1
            pending.pop().fulfill(json={'ok': True})
            page.wait_for_function("document.activeElement === document.querySelector('#authForm [name=code]')")
        elif case.startswith('late-'):
            tab(page, 'reg')
            send = page.locator(FORM + '[data-send]')
            email.fill('invalid')
            send.click()
            assert not pending and email.get_attribute('aria-invalid') == 'true'
            email.fill(EMAIL)
            with page.expect_request('**/api/auth/code'):
                send.click()
            password.click()
            page.keyboard.type('abc1')
            assert len(pending) == 1
            if case == 'late-success':
                pending.pop().fulfill(json={'ok': True})
                page.wait_for_function("!document.querySelector('#authForm [data-send]').textContent.match(/发送验证码|Send code/)")
            else:
                pending.pop().fulfill(status=429, json={'error': 'Retry', 'field': 'email'})
                page.wait_for_function("!document.querySelector('#authForm [data-send]').disabled")
            page.keyboard.type('def2')
            assert password.input_value() == 'abc1def2'
            assert not code.input_value() and email.input_value() == EMAIL
            code.fill('123456')
            email.fill('other@example.invalid')
            assert not code.input_value() and send.is_enabled() and not posts
        elif case.startswith('carry-'):
            target = case.split('-')[1]
            user.fill(EMAIL)
            password.fill(PASSWORD)
            tab(page, target)
            assert email.input_value() == EMAIL, target + ' lost email'
            assert code.input_value() == ''
            code.fill('123456')
            if target != 'code':
                assert password.input_value() == ''
                password.fill(PASSWORD)
            tab(page, 'pw')
            assert user.input_value() == EMAIL and password.input_value() == '', 'password tab'
            tab(page, target)
            assert not code.input_value(), 'code survived tab change'
        elif case == 'identity':
            user.fill(USER)
            password.fill(PASSWORD)
            tab(page, 'reg')
            assert not email.count() or not email.input_value()
            assert not password.input_value()
            tab(page, 'pw')
            assert user.input_value() == USER and not password.input_value(), 'lost username'
        elif case == 'close':
            tab(page, 'reg')
            user.fill(USER)
            password.fill(PASSWORD)
            if mail:
                email.fill(EMAIL)
                code.fill('123456')
            consent.check()
            tab(page, 'pw')
            assert not password.input_value()
            tab(page, 'reg')
            assert not password.input_value() and (not mail or not code.input_value())
            untouched()
            user.fill(USER)
            password.fill(PASSWORD)
            if mail:
                email.fill(EMAIL)
                code.fill('123456')
            consent.check()
            page.click('.auth [data-close]')
            page.click('#lg')
            assert not user.input_value() and not password.input_value(), 'identity survived close'
            tab(page, 'reg')
            assert not user.input_value() and not password.input_value()
            assert not mail or not (email.input_value() or code.input_value())
            untouched()
        elif case == 'suggest':
            tab(page, 'reg')
            if mail:
                email.fill(EMAIL)
            else:
                assert not email.count() and not code.count() and not page.locator('[data-send]').count()
            button = page.locator('#suggestName')
            assert button.is_visible(), 'missing #suggestName'
            button.click()
            name = user.input_value()
            assert re.fullmatch(r"""[^\s@<>"'\\/]{2,40}""", name), 'invalid suggestion'
            assert not re.search('orchid|fixture|example|invalid', name, re.I), 'derived from email'
            untouched()
            user.fill(USER)
            assert user.input_value() == USER
            if lang == 'en':
                assert not re.search('[一-鿿]', button.inner_text()), 'untranslated suggestion'
        elif case == 'validation':
            tab(page, 'reg')
            if lang == 'en':
                page.locator('.agechip:has([value=u14])').click()
                assert not re.search('[一-鿿]', page.locator('#authForm').inner_text())
                assert page.locator('[role=radiogroup]').get_attribute('aria-label') == 'Age group'
                tab(page, 'pw')
                tab(page, 'reg')
            if mail:
                email.fill(EMAIL)
                code.fill('123456')
            user.fill('bad name')
            password.fill(PASSWORD)
            blocked()
            user.fill(USER)
            password.fill('short')
            blocked()
            password.fill(PASSWORD)
            blocked()  # no age
            page.locator('.agechip:has([value="18+"])').click()
            blocked()  # no consent
            consent.check()
            with page.expect_response('**/api/register'):
                page.click(SUBMIT)
            assert len(posts) == 1 and posts[0][0] == '/api/register'
            payload = posts[0][1]
            assert payload['username'] == USER and payload['age'] == '18+'
            assert payload['terms'] is True and payload['storage'] is True
        else:
            tab(page, case)
            email.fill(EMAIL)
            if case != 'code':
                password.fill(PASSWORD)
            if case == 'reg':
                user.fill(USER)
                page.locator('.agechip:has([value="18+"])').click()
                consent.check()
            paste(page, '12-345')
            blocked()
            paste(page, '1234567')
            assert not code.input_value(), 'long code silently truncated'
            blocked()
            before = page.evaluate('window.submits')
            paste(page, '12 34-56')
            assert re.sub(r'[ -]', '', code.input_value()) == '123456', 'formatted paste lost digits'
            assert page.evaluate('window.submits') == before and not posts, 'auto-submit'
            path = {'code': '/api/login', 'reg': '/api/register', 'reset': '/api/auth/reset'}[case]
            with page.expect_response('**' + path):
                page.click(SUBMIT)
            assert len(posts) == 1 and posts[0][0] == path
            assert posts[0][1]['code'] == '123456' and posts[0][1]['email'] == EMAIL
        if case.startswith('carry-') or case in ('identity', 'close', 'suggest'):
            assert not posts and page.evaluate('window.submits') == 0, 'unexpected submit'
        assert not errors, errors
    finally:
        ctx.close()


def main():
    root = Path(__file__).resolve().parents[1] / 'flow/public'
    assets = {'/': ('text/html', (root / 'next.html').read_text().replace('__ENGLISH_UI__', 'on'))}
    for ext, mime in [('js', 'application/javascript'), ('css', 'text/css')]:
        files = sorted((root / 'src/next').glob('*.' + ext))
        assets['/next.' + ext] = (mime, ''.join(f.read_text() for f in files))
    passed = total = 0
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome', args=[
            '--disable-background-networking', '--disable-sync', '--host-resolver-rules=MAP * ~NOTFOUND'])
        for lang in ('zh', 'en'):
            for mail in (True, False):
                cases = ('interrupted', 'reset-link', 'password-fields', 'identity', 'close', 'suggest', 'validation')
                if mail:
                    cases += ('refill-code', 'refill-reg', 'refill-reset')
                    cases += ('carry-code', 'carry-reg', 'carry-reset', 'code', 'reg', 'reset', 'late-initial', 'late-success', 'late-error')
                for case in cases:
                    total += 1
                    label = (lang, 'mail' if mail else 'no-mail', case)
                    try:
                        check(browser, assets, lang, case, mail)
                    except Exception as exc:
                        print(*label, 'FAIL', exc.__traceback__.tb_next.tb_lineno,
                              (str(exc) or 'assertion').splitlines()[0][:120], flush=True)
                    else:
                        passed += 1
                        print(*label, 'PASS', flush=True)
        browser.close()
    print(f'{passed}/{total} passed')
    return int(passed != total)


if __name__ == '__main__':
    raise SystemExit(main())
