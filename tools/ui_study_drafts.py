"""Run with python3 tools/ui_study_drafts.py. Test local study drafts with intercepted grading."""
from quiet import silent
from ui_test import BASE, CFG, PID, sync_playwright

CASES = (
    ('essay', '/essay', '#esIn', '#esGo', '#esOut .result', 'flow-next-essay-',
     {'scores': {'content': 3, 'organization': 3, 'accuracy': 3, 'range': 3},
      'paragraphs': [], 'fixes': [], 'better': [], 'comment': 'Done.'}),
    ('rewrite', '', '#ans', '#go', '#result .result', 'flow-next-draft-',
     {'corrected': 'A corrected sentence.', 'summary': 'Done.', 'changes': [], 'versions': []}),
)


def run(browser):
    ctx = browser.new_context(service_workers='block', reduced_motion='reduce')
    pending, failures, errors = [], [], []
    for path in ('essay', 'rewrite'):
        ctx.route('**/api/next/' + path, lambda route: pending.append(route))

    def check(label, condition):
        print('PASS' if condition else 'FAIL', kind, label, flush=True)
        if not condition:
            failures.append((kind, label))

    def login(account):
        ctx.add_cookies([{'name': 'flow_session', 'url': BASE, 'value': CFG['learners'][account]['token']}])

    def page():
        p = ctx.new_page()
        p.on('pageerror', lambda e: errors.append(str(e)))
        p.set_default_timeout(6000)
        p.goto(BASE + '/', wait_until='networkidle')
        return p

    def visit(p):
        p.evaluate('hash => location.hash = hash', f'#/m/{PID}/output{suffix}')
        p.wait_for_selector(field)

    def submit(p):
        with p.expect_request(lambda r: r.url.endswith('/api/next/' + kind) and r.method == 'POST'):
            p.click(button)

    def release(p, success=True):
        with p.expect_request_finished(lambda r: r.url.endswith('/api/next/' + kind) and r.method == 'POST'):
            pending.pop(0).fulfill(status=200 if success else 400,
                                   json={'result': result} if success else {'error': 'try again'})
        p.wait_for_selector(button + ':enabled')

    for kind, suffix, field, button, output, legacy, result in CASES:
        login('phone')
        a = page()
        old = legacy + PID
        a.evaluate("key => localStorage.setItem(key, JSON.stringify('Unattributed old text.'))", old)
        visit(a)
        check('unattributed draft is not displayed', not a.input_value(field))
        mine = 'My first answer. ' + 'A daily walk gives me a chance to think. ' * 5
        theirs = 'A different learner wrote this sentence.'
        a.fill(field, mine)
        login('tablet')
        b = page()
        visit(b)
        check('second account cannot read first account text', not b.input_value(field))
        b.fill(field, theirs)
        b.close()
        login('phone')
        a.reload(wait_until='networkidle')
        check('returning account gets its own draft', a.input_value(field) == mine)
        counter = '#esN' if kind == 'essay' else '#cnt'
        expected = len(mine.split()) if kind == 'essay' else len(mine)
        check('restored answer updates the counter', a.inner_text(counter).startswith(str(expected)))
        a.fill(field, mine)
        submit(a)
        a.fill(field, mine + 'Edit during grading.')
        release(a)
        check('late feedback does not replace the current work', not a.is_visible(output))
        a.reload(wait_until='networkidle')
        check('newer input survives a successful response', a.input_value(field) == mine + 'Edit during grading.')
        submit(a)
        other = page()
        visit(other)
        other.fill(field, mine + 'Changed in another tab.')
        release(a)
        other.close()
        a.reload(wait_until='networkidle')
        check('a later draft in another tab survives', a.input_value(field) == mine + 'Changed in another tab.')
        submit(a)
        a.evaluate("location.hash = '#/practice'")
        a.wait_for_selector(field, state='detached')
        visit(a)
        a.fill(field, mine + 'Reopened.')
        release(a)
        a.reload(wait_until='networkidle')
        check('late response after leaving and reopening protects the new answer',
              a.input_value(field) == mine + 'Reopened.' and not a.is_visible(output))

        submit(a)
        other = page()
        visit(other)
        other.fill(field, mine + 'Temporary.')
        other.fill(field, mine + 'Reopened.')
        release(a)
        other.close()
        a.reload(wait_until='networkidle')
        check('same text saved again in another tab is a new draft', a.input_value(field) == mine + 'Reopened.')
        submit(a)
        release(a, False)
        a.reload(wait_until='networkidle')
        check('a failed submission preserves the draft', a.input_value(field) == mine + 'Reopened.')
        submit(a)
        release(a)
        check('current feedback is shown', a.is_visible(output))
        a.reload(wait_until='networkidle')
        check('successful submission clears only the saved copy', not a.input_value(field))
        login('tablet')
        a.reload(wait_until='networkidle')
        check('second account still has its own draft', a.input_value(field) == theirs)
        check('unattributed storage was not overwritten or deleted',
              a.evaluate('key => JSON.parse(localStorage.getItem(key))', old) == 'Unattributed old text.')
        a.close()
    ctx.close()
    if failures or errors or pending:
        raise AssertionError((failures, errors, len(pending)))


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        chrome = pw.chromium.launch(channel='chrome')
        try:
            run(chrome)
        finally:
            chrome.close()
