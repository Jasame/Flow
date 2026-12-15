"""A retry after a lost AI reply is charged once (A2 2026-12-15; the page keeps the request_id: sameRid, 00-head.js).

Uses tools/ui_server.py (throwaway database, simulated AI) with Playwright 1.49.1 and installed Chrome. The first essay
request reaches the server, which grades and charges it; the reply is then dropped, as on a weak connection. The
learner taps 批改 again with the same text: the server must replay the first job (same request_id, no second use).
Then the text changes: that is a new request with a new request_id.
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
        for _ in range(80):  # until the third request has been answered
            if len(served) == 3:
                break
            page.wait_for_timeout(250)
        browser.close()

    ids = [b['request_id'] for b in sent]
    left = [j.get('remaining') for _, j in served]
    print('same text sent twice:', sent[0]['text'] == sent[1]['text'])
    print('statuses:', [st for st, _ in served])
    print('request_id:', ids)
    print('remaining after each:', left)
    assert len(sent) == 3, len(sent)
    assert sent[0]['text'] == sent[1]['text'] and ids[0] == ids[1], ids  # the retry keeps its request_id
    assert served[0][0] == served[1][0] == 200 and left[0] == left[1], (served, left)  # ... and is not charged again
    assert sent[2]['text'] != sent[1]['text'] and ids[2] != ids[1], ids  # changed text: a new request
    assert served[2][0] == 200 and left[2] == left[1] - 1, left
    print('ok: a lost reply retried is charged once; changed text is a new request')
finally:
    server.terminate()
