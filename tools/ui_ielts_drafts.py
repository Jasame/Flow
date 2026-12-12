"""Run with python3 tools/ui_ielts_drafts.py. Local seeded data and intercepted marking responses only."""
from ui_test import BASE, CFG, IELTS_COOKIE, IW_BANK, go, sync_playwright
from quiet import silent

SPEAK = '#/speak/ielts/p2-place'
WRITE = '#/write/ielts/t2-uniforms'
ANSWER = '  I remember the park where I used to play as a child with all of my friends from school every weekend.  '
P2 = 'ielts-p2-place'
ESSAY = 'write-ielts-t2-uniforms'
CLOCK = 'iw-clock-t2-uniforms'


def run(browser):
    ctx = browser.new_context(service_workers='block', bypass_csp=True)
    ctx.add_cookies([IELTS_COOKIE, {'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
    pending, failures, errors = [], [], []

    def intercept(route):
        if route.request.method == 'POST':
            pending.append(route)
        else:
            route.continue_()

    ctx.route('**/api/next/ielts', intercept)
    ctx.route('**/api/next/ielts/writing', lambda route: route.fulfill(json={'ready': True, 'tasks': IW_BANK}))
    ctx.route('**/api/next/writing', intercept)

    def page():
        p = ctx.new_page()
        p.on('pageerror', lambda e: errors.append(str(e)))
        p.set_default_timeout(5000)
        p.goto(BASE + '/', wait_until='networkidle')
        return p

    def open_write(tab):
        tab.evaluate('hash => location.hash = hash', WRITE)
        tab.wait_for_selector('#iwIn')

    def check(name, ok):
        print('PASS' if ok else 'FAIL', name, flush=True)
        if not ok:
            failures.append(name)

    p = page()

    def stored(*keys):
        return p.evaluate("""keys => {
            const prefix = 'flow-next-draft-box-' + JSON.parse(localStorage.getItem('flow-snap')).owner + ':';
            return keys.map(k => localStorage.getItem(prefix + k));
        }""", list(keys))

    def release(success=True):
        with p.expect_request_finished(lambda r: r.method == 'POST' and r.url.endswith(('/ielts', '/writing'))):
            if not pending:
                raise AssertionError('No intercepted submission')
            pending.pop(0).fulfill(status=200 if success else 400,
                                   json={'result': {'criteria': [], 'fixes': []}} if success else {'error': 'retry'})
        p.wait_for_timeout(120)

    def submit(button):
        with p.expect_request(lambda r: r.method == 'POST' and r.url.endswith(('/ielts', '/writing'))):
            p.click(button)
        p.wait_for_timeout(50)

    go(p, SPEAK)
    p.click('#p2Type')
    p.fill('#p2Txt', ANSWER)
    submit('#p2Send')
    go(p, '#/practice')
    go(p, SPEAK)
    p.click('#p2Type')
    p.fill('#p2Txt', 'A new answer')
    newer = stored(P2)
    release()
    check('returning to the same cue card protects the new answer', newer[0] and stored(P2) == newer)
    p.fill('#p2Txt', ANSWER)
    submit('#p2Send')
    release(False)
    p.wait_for_selector('#p2Retry')
    check('failed submission retains the draft', stored(P2)[0])
    submit('#p2Retry')
    release()
    p.wait_for_selector('#ieAgain')
    check('successful retry clears the submitted draft', stored(P2) == [None])

    open_write(p)
    # Invoke the old clock tick after a page change, without relying on browser timer throttling.
    p.evaluate("""() => {
        const original = window.setInterval;
        window.setInterval = (fn, ms, ...args) => {
          if (ms !== 1000) return original(fn, ms, ...args);
          window.oldTick = fn;
          window.setInterval = original;
          return 0;
        };
    }""")
    p.fill('#iwIn', ANSWER)
    go(p, '#/practice')
    open_write(p)
    p.fill('#iwIn', ANSWER + 'Revised.')
    revised = stored(ESSAY, CLOCK)
    p.evaluate('oldTick()')
    check('detached timer cannot overwrite a reopened essay clock', all(revised) and stored(ESSAY, CLOCK) == revised)

    submit('#iwGo')
    other = page()
    open_write(other)
    other.fill('#iwIn', ANSWER + 'New tab.')
    revised = stored(ESSAY, CLOCK)
    release()
    p.wait_for_selector('#iwOut .result')
    check('marking does not remove text or clock from another tab', all(revised) and stored(ESSAY, CLOCK) == revised)
    submit('#iwGo')
    check('resubmitting stale text does not overwrite another clock', stored(ESSAY, CLOCK) == revised)
    release()
    p.wait_for_selector('#iwGo:enabled')
    check('a stale resubmission preserves both records', stored(ESSAY, CLOCK) == revised)
    other.close()
    p.fill('#iwIn', ANSWER + 'Final.')
    submit('#iwGo')
    release()
    p.wait_for_selector('#iwGo:enabled')
    check('successful writing submission clears its own text and clock', stored(ESSAY, CLOCK) == [None, None])
    # A restored note can still change the textarea during a pending request.
    p.fill('#iwIn', ANSWER + 'Second.')
    submit('#iwGo')
    p.evaluate("""() => {
        const t = document.querySelector('#iwIn');
        t.value += 'Still editing.'; t.dispatchEvent(new Event('input', {bubbles: true}));
    }""")
    edited = stored(ESSAY, CLOCK)
    release()
    p.wait_for_selector('#iwGo:enabled')
    check('editing while waiting keeps the new draft and unlocks the field',
          all(edited) and stored(ESSAY, CLOCK) == edited and p.is_editable('#iwIn'))

    submit('#iwGo')
    ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['tablet']['token'], 'url': BASE}])
    other = page()
    open_write(other)
    check('second learner does not inherit the first essay', not other.input_value('#iwIn'))
    other.fill('#iwIn', ANSWER + 'Another learner.')
    foreign = stored(ESSAY, CLOCK)
    release()
    p.wait_for_selector('#iwGo:enabled')
    check('first learner response cannot erase the second learner’s draft or time',
          all(foreign) and stored(ESSAY, CLOCK) == foreign)
    check('no page errors or pending requests', not errors and not pending)
    ctx.close()
    if failures:
        raise AssertionError((failures, errors))


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        chrome = pw.chromium.launch(channel='chrome')
        try:
            run(chrome)
        finally:
            chrome.close()
