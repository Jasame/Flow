"""A retry after a lost AI reply is charged once (A2 2026-12-15; the page keeps the request_id: sameRid, 00-head.js).

Uses tools/ui_server.py (throwaway database, simulated AI) with Playwright 1.49.1 and installed Chrome. The first essay
request reaches the server, which grades and charges it; the reply is then dropped, as on a weak connection. The
learner taps 批改 again with the same text: the server must replay the first job (same request_id, no second use).
Then the text changes: that is a new request with a new request_id. Then the same text is handed in again after its
answer came (再练一次): a new practice, with a new request_id, counted (A0/Q1 12-15: only a lost reply reuses the id).
Last, 仿写: the reply to the first try is lost, the learner's level changes, and the same sentence is sent again. The
server's job includes the level, so the page must not send the old request_id (that was a 409 for good).
"""
import json, socket, subprocess, sys, tempfile, time
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from quiet import silent  # every browser it starts makes no sound (tools/quiet.py)

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(tempfile.mkdtemp(prefix='flow-ai-retry-'))
with socket.socket() as s:
    s.bind(('127.0.0.1', 0))
    PORT = s.getsockname()[1]
server = subprocess.Popen([sys.executable, str(ROOT / 'tools' / 'ui_server.py'), str(PORT), str(STATE)],
                          stdout=subprocess.DEVNULL, stderr=open(STATE / 'server.log', 'wb'))
try:
    deadline = time.time() + 120
    while not (STATE / 'sessions.json').exists():
        if server.poll() is not None or time.time() > deadline:
            sys.exit('server did not start: ' + (STATE / 'server.log').read_text(errors='replace')[-2000:])
        time.sleep(.25)
    time.sleep(.5)
    cfg = json.loads((STATE / 'sessions.json').read_text())
    base, pid = cfg['base'], cfg['pid']
    sent, served = [], []
    rw_sent, rw_served = [], []

    def rewrite(route):
        rw_sent.append(route.request.post_data_json)
        reply = route.fetch()
        rw_served.append((reply.status, reply.json()))
        if len(rw_sent) == 1:
            route.abort('connectionreset')
        else:
            route.fulfill(response=reply)

    def until(rows, n):
        for _ in range(80):
            if len(rows) >= n:
                return
            page.wait_for_timeout(250)

    def essay(route):
        sent.append(route.request.post_data_json)
        reply = route.fetch()          # the server does the whole job
        served.append((reply.status, reply.json()))
        if len(sent) == 1:
            route.abort('connectionreset')   # ... and the answer never arrives
        else:
            route.fulfill(response=reply)

    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome', headless=True, args=['--mute-audio'])
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, locale='zh-CN',
                                  bypass_csp=True, service_workers='block')
        ctx.add_cookies([{'name': 'flow_session', 'value': cfg['learners']['b1']['token'], 'url': base}])
        page = ctx.new_page()
        page.route('**/api/next/essay', essay)
        page.goto(f'{base}/#/m/{pid}/output/essay', wait_until='networkidle')
        page.wait_for_selector('#esIn', timeout=15000)
        page.fill('#esIn', ' '.join(['The train is noisy but my headphones help me focus on my work every morning.'] * 4))
        page.click('#esGo')
        page.wait_for_function("() => { const b = document.getElementById('esGo'); return b && !b.disabled; }", timeout=20000)
        page.click('#esGo')
        page.wait_for_selector('#esOut .result', timeout=20000)
        page.fill('#esIn', ' '.join(['The bus is quiet and I read a short story on my phone every evening.'] * 4))
        page.click('#esGo')
        until(served, 3)
        page.wait_for_function("() => { const b = document.getElementById('esGo'); return b && !b.disabled; }", timeout=20000)
        page.click('#esGo')  # 再练一次: the same words again, after the answer came
        until(served, 4)

        page.route('**/api/next/rewrite', rewrite)
        page.goto(f'{base}/#/m/{pid}/output', wait_until='networkidle')
        page.wait_for_selector('#ans', timeout=15000)
        page.fill('#ans', 'My headphones help me focus when the train is noisy.')
        page.click('#go')
        until(rw_served, 1)
        page.wait_for_function("() => { const b = document.getElementById('go'); return b && !b.disabled; }", timeout=20000)
        # the learner changes level in this same page (no reload: the page's memory of request ids stays) and comes back
        page.evaluate("""csrf => fetch('/api/next/profile', {method: 'POST', credentials: 'same-origin', body: JSON.stringify({level: 'B2', level_source: 'self'}),
                         headers: {'Content-Type': 'application/json', 'X-Requested-With': 'flow', 'X-CSRF-Token': csrf}}).then(r => { if (!r.ok) throw new Error(r.status); })""",
                      cfg['learners']['b1']['csrf'])
        page.evaluate("location.hash = '#/'"); page.wait_for_load_state('networkidle')
        page.evaluate(f"location.hash = '#/m/{pid}/output'"); page.wait_for_selector('#ans', timeout=15000)
        page.fill('#ans', 'My headphones help me focus when the train is noisy.')
        page.click('#go')
        until(rw_served, 2)
        browser.close()

    ids = [b['request_id'] for b in sent]
    left = [j.get('remaining') for _, j in served]
    print('same text sent twice:', sent[0]['text'] == sent[1]['text'])
    print('statuses:', [st for st, _ in served])
    print('request_id:', ids)
    print('remaining after each:', left)
    assert len(sent) == 4, len(sent)
    assert sent[0]['text'] == sent[1]['text'] and ids[0] == ids[1], ids  # the retry keeps its request_id
    assert served[0][0] == served[1][0] == 200 and left[0] == left[1], (served, left)  # ... and is not charged again
    assert sent[2]['text'] != sent[1]['text'] and ids[2] != ids[1], ids  # changed text: a new request
    assert served[2][0] == 200 and left[2] == left[1] - 1, left
    assert sent[3]['text'] == sent[2]['text'] and ids[3] != ids[2], ids  # 再练一次 after an answer: a new practice
    assert served[3][0] == 200 and left[3] == left[2] - 1 and not served[3][1].get('replayed'), (served[3], left)
    rw = [b['request_id'] for b in rw_sent]
    print('rewrite request_id:', rw, 'statuses:', [st for st, _ in rw_served])
    assert rw_sent[0]['text'] == rw_sent[1]['text'] and rw[0] != rw[1], rw  # the level changed: another request
    assert [st for st, _ in rw_served] == [200, 200], rw_served
    print('ok: a lost reply retried is charged once; changed text, 再练一次 and a new level are new requests')
finally:
    server.terminate()
