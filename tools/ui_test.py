#!/usr/bin/env python3
"""Multi-device UI tests for Flow /next: phone, phone sideways, tablet and desktop; touch, keyboard and mouse.

    python3 tools/ui_test.py [out dir] [phone|phone-land|tablet|desktop|progress|listen-speak|sprint|start …]   # needs: pip install playwright

Starts its own local server (tools/ui_server.py: throwaway database, simulated AI, one signed-in learner per device),
so every run begins from the same state, and drives the installed Google Chrome.

Checks layout (no sideways scrolling, nothing hidden under the bottom tabs, touch targets), and the input paths that
learners reported problems with: keyboard shortcuts, Enter in answer boxes, swipes in review, closing sheets, the
playback stop button, step switching, list filters. Screenshots of every page per device go to the out dir.
"""
import atexit, base64, json, os, re, socket, subprocess, sys, tempfile, time, traceback
import wave
import io
from pathlib import Path
from playwright.sync_api import sync_playwright
from quiet import silent  # every browser it starts makes no sound (tools/quiet.py)

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix='flow-ui-out-'))
OUT.mkdir(parents=True, exist_ok=True)
ONLY = sys.argv[2:]
STATE = Path(tempfile.mkdtemp(prefix='flow-ui-state-'))
with socket.socket() as _s:
    _s.bind(('127.0.0.1', 0)); PORT = _s.getsockname()[1]


def wait_for_server(state, srv, seconds=120):
    """The server writes sessions.json once its learners are seeded. On a busy test machine that took over 30 s
    (2026-12-08, the MSI with two runs at once); a server that died says so at once, with its own error output."""
    deadline = time.monotonic() + seconds
    while not (state / 'sessions.json').exists():
        if srv.poll() is not None:
            log = state / 'server.log'
            raise SystemExit(f'ui_server.py exited with {srv.returncode} before writing sessions.json:\n'
                             + (log.read_text(errors='replace')[-3000:] if log.exists() else '(no output)'))
        if time.monotonic() > deadline:
            raise SystemExit(f'ui_server.py wrote no sessions.json in {seconds} s')
        time.sleep(0.25)
    time.sleep(0.5)
    return json.loads((state / 'sessions.json').read_text())


def server_log(state):
    return open(state / 'server.log', 'wb')


SERVER = subprocess.Popen([sys.executable, str(Path(__file__).with_name('ui_server.py')), str(PORT), str(STATE)], stdout=subprocess.DEVNULL, stderr=server_log(STATE))
atexit.register(SERVER.terminate)
CFG = wait_for_server(STATE, SERVER)
BASE, PID = CFG['base'], CFG['pid']
DEVICES = {
    'phone': dict(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2),
    'phone-land': dict(viewport={'width': 844, 'height': 390}, is_mobile=True, has_touch=True, device_scale_factor=2),
    'tablet': dict(viewport={'width': 820, 'height': 1180}, is_mobile=True, has_touch=True, device_scale_factor=2),
    'desktop': dict(viewport={'width': 1440, 'height': 900}, is_mobile=False, has_touch=False, device_scale_factor=1),
}
PAGES = ['#/', '#/library', f'#/m/{PID}/listen', f'#/m/{PID}/read', f'#/m/{PID}/check', f'#/m/{PID}/output', f'#/m/{PID}/output/retell',
         f'#/m/{PID}/output/dialog', f'#/m/{PID}/output/translate', f'#/m/{PID}/output/essay', '#/cards', '#/cards/mistake', '#/vocab/plan',
         '#/vocab/test', '#/review', '#/sounds', '#/sounds/th-s', '#/write/email', '#/write/zh2en', '#/report', '#/me', '#/import', '#/graph', '#/graph/voice-basic', '#/graph/emph-inversion', '#/welcome/edit',
         '#/placement', '#/exam', '#/exam/cet6', '#/series/lighthouse-ledger', '#/m/v5-culture-c1-lighthouse-ledger-1/read',
         '#/mix', '#/mix/pair/tense-past,tense-perfect', '#/graph/link-contrast',
         '#/easy', '#/words/confuse', '#/words/confuse/borrow-lend,make-do', '#/speak', '#/speak/cafe-order', '#/speak/ielts', '#/speak/ielts/p1-mornings', '#/speak/ielts/p2-skill', '#/growth', '#/series/a-new-term',
         '#/radar', '#/radar/goals', '#/radar/test', '#/radar/test/reading', '#/radar/test/writing',
         '#/practice', '#/guide', '#/guide/words', '#/feedback', '#/weekly-off/not-a-real-link-0123456789']
RESULTS = []
NEXT_PARTS = sorted((Path(__file__).resolve().parent.parent / 'flow/public/src/next').glob('*.js'))


def page_error(pg, e):
    """A script error with where it happened: the route, and the part file and line of the first frame in next.js
    (next.js is the parts joined byte for byte, so a line number maps back to one part)."""
    where = ''
    m = re.search(r'next\.js[^:\s]*:(\d+):\d+', getattr(e, 'stack', '') or '')
    if m:
        n = int(m.group(1))
        for part in NEXT_PARTS:
            k = part.read_text().count('\n')
            if n <= k:
                where = f' at {part.name}:{n}'
                break
            n -= k
    route = pg.url.split('#', 1)[1] if '#' in pg.url else '/'
    return f'{getattr(e, "message", e)} (#{route}{where})'


def png(w=60, h=120, rgb=(31, 157, 85)):
    """A small real PNG (a screenshot stand-in the page can draw and shrink)."""
    import struct, zlib
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    raw = b''.join(b'\x00' + bytes(rgb) * w for _ in range(h))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')


def check(dev, name, ok, detail=''):
    RESULTS.append({'device': dev, 'check': name, 'ok': bool(ok), 'detail': str(detail)[:400]})
    print(f"{'PASS' if ok else 'FAIL'} [{dev}] {name}{'' if ok else '  ' + str(detail)[:300]}", flush=True)
    return ok


def settle(pg, sel='#view h1, #view .review, #view .empty, #view .done-card', timeout=8000):
    # waits that poll without eval, so they work under the page's CSP in WebKit too (it does not honour bypass_csp)
    pg.wait_for_selector('#view .skeleton', state='detached', timeout=timeout)
    # a page seen before has no skeleton: the page left stays, marked, until that one is drawn (02-shell.js route)
    pg.wait_for_selector('#view[data-busy]', state='detached', timeout=timeout)
    pg.wait_for_selector('#splash', state='detached', timeout=timeout)  # 启动动画 (09-start.js) has left
    try:
        pg.wait_for_selector(sel, timeout=timeout)
    except Exception:
        pass
    pg.wait_for_timeout(350)  # entrance animations


# 使用习惯 kept with the account (07-prefs.js): set there, as 我的 → 使用习惯 would; the page takes it at its next load
PREF_SET = """async p => { const s = await (await fetch('/api/session')).json(); if (!s.user) return;
  await fetch('/api/next/prefs', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': s.user.csrf }, body: JSON.stringify(p) }); }"""
# a one-time entry this account has put away (08-tips.js), brought back on the account and on this phone (the page
# keeps its own copy until it loads again: reload after it)
TIP_BACK = """async name => { const s = await (await fetch('/api/session')).json(); if (!s.user) return;
  await fetch('/api/next/tips', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': s.user.csrf }, body: JSON.stringify({ tip: name, seen: false }) });
  Object.keys(localStorage).filter(k => k.startsWith('flow-tips-')).forEach(k => { try { localStorage.setItem(k, JSON.stringify((JSON.parse(localStorage.getItem(k)) || []).filter(n => n !== name))); } catch (e) {} }); }"""


# 第一周 (今天这一件, 49-practice.js): a first-week learner's 练习 folds everything but three rows under 「全部练习 N 项」;
# tests that open a row by its link unfold it first (the test learners are all days old)
OPEN_FOLDS = "document.querySelectorAll('#view details.pc-fold').forEach(d => { d.open = true; })"
def go(pg, hash_):
    pg.evaluate("h => { location.hash = h; }", hash_)
    pg.wait_for_timeout(50)
    settle(pg)


def me_box(pg):
    """Where 我的 opens the row tapped: the sheet, or on a tablet the column on the right (81-me.js PANE, 99-zz-tablet-b5.css)."""
    return '#mePane' if pg.evaluate("() => { const p = document.getElementById('mePane'); return !!p && getComputedStyle(p).display !== 'none'; }") else '#sheetCard'


def typing(pg):
    """口语情景 on a tablet (46-speak-tablet.js): the record key is alone under the talk and the box to type in comes with
    「打字」. A phone and a computer have the box at once, and this does nothing there."""
    if pg.evaluate("() => { const b = document.querySelector('#dlgIn .sp-type'); return !!b && b.offsetParent !== null && b.getAttribute('aria-pressed') !== 'true'; }"):
        pg.click('#dlgIn .sp-type'); pg.wait_for_timeout(150)


def answer_all(pg, pick=0):
    """理解 is one question a screen (23-study-check.js): answer each (pick 0 = the first option on screen, -1 = the last),
    then 下一题, and 看结果 after the last. Returns what each screen showed after its answer."""
    seen = []
    for _ in range(12):
        opts = pg.query_selector_all('#pane .q .ans:not([disabled])')
        if not opts:
            break
        opts[pick].click(); pg.wait_for_selector('#chkGo', timeout=6000); pg.wait_for_timeout(350)
        seen.append(pg.evaluate("""() => { const b = document.getElementById('chkGo').getBoundingClientRect(), tabs = document.querySelector('nav.tabs'), t = tabs ? tabs.getBoundingClientRect() : null;
          return { qs: document.querySelectorAll('#pane .q').length, left: document.querySelectorAll('#pane .chk-o:not(.gone)').length, right: document.querySelectorAll('#pane .ans.right').length,
                   mine: document.querySelectorAll('#pane .ans .me').length, wrong: document.querySelectorAll('#pane .ans.wrong').length, go: document.getElementById('chkGo').textContent,
                   head: document.querySelector('#pane .chk-h b').textContent, rightK: (document.querySelector('#pane .ans.right .k') || {}).textContent, dots: document.querySelectorAll('#pane .chk-dots i').length, on: document.querySelectorAll('#pane .chk-dots i.on').length,
                   goBottom: Math.round(b.bottom), floor: t && getComputedStyle(tabs).position === 'fixed' && t.top > innerHeight / 2 ? Math.round(t.top) : innerHeight }; }"""))
        h = seen[-1]['head']
        if h[-1:] in 'ABCD' and h[-2:-1] == ' ':  # 「正确答案是 X」 names the letter shown on the right answer (5.11: options shown in their own order)
            assert h[-1] == seen[-1]['rightK'], seen[-1]
        pg.click('#chkGo'); pg.wait_for_timeout(300)
    return seen


def touch_swipe(pg, sel, dx, dy=0):
    """A one-finger swipe made of real TouchEvents (Playwright only taps)."""
    pg.evaluate("""([sel, dx, dy]) => {
      const el = document.querySelector(sel); const r = el.getBoundingClientRect();
      const x = r.left + r.width / 2, y = r.top + Math.min(r.height / 2, 120);
      const mk = (type, X, Y) => { const t = new Touch({ identifier: 1, target: el, clientX: X, clientY: Y });
        el.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: type === 'touchend' ? [] : [t], changedTouches: [t] })); };
      mk('touchstart', x, y); for (let k = 1; k <= 6; k++) mk('touchmove', x + dx * k / 6, y + dy * k / 6); mk('touchend', x + dx, y + dy);
    }""", [sel, dx, dy])


LAYOUT_JS = """(touch) => {
  const W = innerWidth, H = innerHeight, out = {};
  out.overflow = document.scrollingElement.scrollWidth - W;
  const wide = [...document.querySelectorAll('#view *')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.right > W + 1 && getComputedStyle(e).position !== 'fixed'; })
    .slice(0, 5).map(e => e.tagName + '.' + e.className + ' ' + Math.round(e.getBoundingClientRect().right));
  out.wide = wide;
  // squeezed text: a run of words forced into a sliver, one word per line (a layout bug the eye catches at once)
  out.squeezed = [...document.querySelectorAll('#view span, #view p, #view div')].filter(e => e.offsetParent !== null && e.children.length === 0)
    .filter(e => { const t = (e.textContent || '').trim(); const r = e.getBoundingClientRect(); return t.split(/\s+/).length >= 6 && r.width > 0 && r.width < 90 && r.height > 120; })
    .slice(0, 5).map(e => e.tagName + '.' + e.className + ' ' + Math.round(e.getBoundingClientRect().width) + 'px "' + e.textContent.trim().slice(0, 30) + '"');
  // touch targets: interactive controls smaller than 32x32 (inline word spans and links inside running text excluded;
  // the guide's list items and table cells are running text too, e.g. 用户协议's 「详见『隐私和数据』」)
  if (touch) {
    out.small = [...document.querySelectorAll('#view button, #view a, #view select, #view input:not([type=hidden]), .tabs a')]
      .filter(e => e.offsetParent !== null && !e.closest('.text, .p, .ctx, .small p, .muted, .tiny, p, .legend, .guide-body li, .guide-body td') && !(e.tagName === 'INPUT' && e.closest('label')))
      .map(e => { const r = e.getBoundingClientRect(); return [e, r]; })
      .filter(([e, r]) => r.width && (r.width < 32 || r.height < 32))
      .slice(0, 8).map(([e, r]) => `${e.tagName}${e.id ? '#' + e.id : ''}.${[...e.classList].join('.')} "${(e.textContent || e.getAttribute('aria-label') || '').trim().slice(0, 14)}" ${Math.round(r.width)}x${Math.round(r.height)}`);
    // fields under 16px make iOS Safari zoom in on focus and stay zoomed
    out.smallFields = [...document.querySelectorAll('input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=hidden]), select, textarea')]
      .filter(e => e.offsetParent !== null && parseFloat(getComputedStyle(e).fontSize) < 16).slice(0, 5)
      .map(e => `${e.tagName}${e.id ? '#' + e.id : ''} ${getComputedStyle(e).fontSize}`);
    // 99-tap.css (UI audit, 2026-11-25): small buttons, chips, icon and segmented buttons, standalone links and fold titles
    // reach 44x44 to a finger, the invisible ::after (::before on a fold title) included; the layout stays as it was
    const hit = e => { const r = e.getBoundingClientRect(); let w = r.width, h = r.height;
      for (const ps of ['::after', '::before']) { const p = getComputedStyle(e, ps);
        if (p.content !== 'none' && p.position === 'absolute') { w = Math.max(w, parseFloat(p.minWidth) || 0); h = Math.max(h, parseFloat(p.minHeight) || 0); } }
      return [Math.round(w), Math.round(h)]; };
    out.tap44 = [...document.querySelectorAll('#view :is(.btn.small, .chip, .icon-btn, .node-chip, .seg>button, .seg>a, .steps button, .wk.habit, a.ai-link, button.link, a.link, details:not(.better)>summary)')]
      .filter(e => e.offsetParent !== null && !e.closest('.sr-only, [hidden]') && !(e.matches('a.link') && e.closest('p, li, summary, label'))
        && !(e.tagName === 'SUMMARY' && e.querySelector('a, button, input, select')))
      .map(e => [e, hit(e)]).filter(([e, [w, h]]) => w < 44 || h < 44)
      .slice(0, 6).map(([e, [w, h]]) => `${e.tagName}${e.id ? '#' + e.id : ''}.${[...e.classList].join('.')} "${(e.textContent || '').trim().slice(0, 14)}" ${w}x${h}`);
    // <select> drawn by the page, not the system: Safari ignores height and colours on a system-drawn one (22 px, grey)
    out.sysSelect = [...document.querySelectorAll('#view select')].filter(e => e.offsetParent !== null)
      .filter(e => getComputedStyle(e).appearance !== 'none' || e.getBoundingClientRect().height < 43.5)
      .slice(0, 4).map(e => `${e.id || e.name || 'select'} ${getComputedStyle(e).appearance} ${Math.round(e.getBoundingClientRect().height)}px`);
  }
  return out;
}"""

COVER_JS = """() => {
  // After scrolling to the bottom: is the last control on the page covered by the bottom tabs or another fixed layer?
  scrollTo(0, document.scrollingElement.scrollHeight);
  // (a control inside a folded <details> is not on the page until it is opened)
  const els = [...document.querySelectorAll('#view button:not([disabled]), #view a.btn, #view a.link')].filter(e => e.offsetParent !== null && !(e.closest('details:not([open])') && !e.closest('summary')));
  const last = els[els.length - 1]; if (!last) return null;
  let r = last.getBoundingClientRect();
  const b = document.getElementById('bar').getBoundingClientRect(), head = b.width && b.width < innerWidth / 2 ? 0 : b.bottom;  // from 960 the bar is the left column
  if (r.top < head) { scrollBy(0, r.top - head - 12); r = last.getBoundingClientRect(); }  // a short page: it was under the top bar
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  if (y > innerHeight || y < 0) return 'offscreen ' + Math.round(y) + ' of ' + innerHeight;
  const hit = document.elementFromPoint(x, y);
  return hit && (hit === last || last.contains(hit)) ? 'ok' : 'covered by ' + (hit ? hit.tagName + '.' + hit.className : 'nothing');
}"""


def expand_listen_bar(pg):
    """Use the visible control on short screens before testing the full player's buttons."""
    pg.wait_for_selector('#playAll', state='attached', timeout=8000)
    if pg.is_visible('.mp-toolbar .mp-expand'):
        pg.click('.mp-toolbar .mp-expand', timeout=4000)
    pg.wait_for_selector('#playAll', timeout=5000)


def retell_retry_check(browser):
    """A local stub keeps the learner's newer draft in place while feedback is pending."""
    ctx = browser.new_context(**DEVICES['phone'], locale='zh-CN', service_workers='block')
    ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
    pg = ctx.new_page()
    held = []
    try:
        pg.set_default_timeout(5000)
        pg.route('**/api/next/retell', lambda route: held.append(route))
        pg.goto(BASE + f'/#/m/{PID}/output/retell', wait_until='networkidle')
        settle(pg, '#rtText')
        first = 'The headphones make a second sound to cancel noise.'
        second = first + ' They work well on planes.'
        pg.fill('#rtText', first)
        pg.click('#rtGo')
        for _ in range(50):
            if held:
                break
            pg.wait_for_timeout(50)
        pg.fill('#rtText', second)
        held[0].fulfill(json={'result': {'points': [{'covered': False, 'point': 'Noise'}],
                                        'comment': 'Try again', 'used': [], 'fixes': [], 'model': first}})
        pg.wait_for_selector('#rtOut .result')
        saved = pg.evaluate("""() => JSON.parse(localStorage.getItem('flow-next-draft-box-' + JSON.parse(localStorage.getItem('flow-snap')).owner + ':' + document.querySelector('#rtText').dataset.draft))?.v""")
        check('phone', 'retell: later edits survive feedback', saved == second)
        hidden = not pg.is_visible('#rtSay')
        pg.click('#rtOut summary')
        shown = pg.is_visible('#rtSay')
        pg.click('#rtRetry')
        check('phone', 'retell: sample optional, retry keeps draft without submitting', hidden and shown
              and pg.evaluate("document.activeElement.id") == 'rtText' and pg.input_value('#rtText') == second and len(held) == 1)
    finally:
        ctx.close()


def compact_listen_check(browser):
    """Exercise real media on the local test server. No speech service or microphone is needed."""
    dev = 'phone'
    ctx = browser.new_context(**DEVICES[dev], locale='zh-CN', service_workers='block', bypass_csp=True)
    ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][dev]['token'], 'url': BASE}])
    pg = ctx.new_page()
    errors = []
    pg.on('pageerror', lambda e: errors.append(page_error(pg, e)))
    pg.set_default_timeout(6000)
    timing = (Path(__file__).with_name('ui-fixtures') / 'audio' / 'us-f' / f'{PID}.json').read_bytes()
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b'\0\0' * 8000 * 90)

    def material(route):
        response = route.fetch()
        body = response.json()
        body['audio'] = {'voices': ['us-f'], 'version': 1}
        route.fulfill(response=response, json=body)

    def narration(route):
        meta = route.request.url.split('?')[0].endswith('.json')
        route.fulfill(content_type='application/json' if meta else 'audio/wav', body=timing if meta else buf.getvalue())

    def compact(label):
        pg.wait_for_selector(f'body.mp-collapsed .steps + .mp-toolbar .mp-compact-toggle[aria-label="{label}"]')
        return pg.evaluate("""() => {
          const bar = document.querySelector('.mini-player'), toolbar = document.querySelector('.mp-toolbar');
          const fits = el => { const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && r.left >= -1 && r.right <= innerWidth + 1 && r.top >= -1 && r.bottom <= innerHeight + 1; };
          return getComputedStyle(bar).display === 'none' && document.querySelectorAll('.mp-toolbar').length === 1
            && ['.mp-compact-toggle', '.mp-compact-label', '.mp-expand'].every(s => fits(toolbar.querySelector(s)))
            && toolbar.querySelector('.mp-compact-label').textContent.trim().length > 0;
        }""")

    try:
        pg.route('**/api/next/material?id=' + PID + '*', material)
        pg.route('**/audio/**/' + PID + '.*', narration)
        pg.goto(BASE + f'/#/m/{PID}/listen', wait_until='networkidle')
        settle(pg, '#playAll')
        full = '.mini-player .mp-collapse'
        toggle = '.mp-toolbar .mp-compact-toggle'
        for w, h, folded in [(844, 390, True), (844, 500, True), (844, 501, False),
                             (360, 600, True), (360, 601, False), (390, 844, False)]:
            pg.set_viewport_size({'width': w, 'height': h})
            if folded:
                ok = compact('播放全文')
            else:
                pg.wait_for_selector(full)
                ok = not pg.is_visible('.mp-toolbar') and not pg.is_visible('body.mp-collapsed')
            check(dev, f'listen {w}×{h}: default readiness and one visible player', ok)
        # a very short sideways screen (99-zz-study-short.css; B8's device run, 2026-12-15): on a material's steps the bottom
        # tabs step aside for the text, the folded player's row still fits; one pixel taller and the tabs are back
        short = {}
        for w, h in [(568, 320), (480, 220), (568, 326)]:
            pg.set_viewport_size({'width': w, 'height': h})
            fits = compact('播放全文')
            short[h] = pg.evaluate("""() => { const tabs = document.querySelector('nav.tabs'), on = getComputedStyle(tabs).display !== 'none';
              return { tabs: on, studying: document.body.classList.contains('studying'), pad: parseFloat(getComputedStyle(document.body).paddingBottom),
                wide: document.documentElement.scrollWidth > innerWidth }; }""")
            short[h]['fits'] = fits
        check(dev, 'listen on a screen 325 high or less, sideways: no bottom tabs, the folded player fits; 326 high keeps the tabs',
              all(short[h]['fits'] and short[h]['studying'] and not short[h]['wide'] for h in short)
              and not short[320]['tabs'] and not short[220]['tabs'] and short[320]['pad'] < 20 and short[326]['tabs'] and short[326]['pad'] >= 48, short)
        pg.set_viewport_size({'width': 390, 'height': 844})
        pg.wait_for_selector(full)
        pg.click(full)
        check(dev, 'listen: fold while idle, controls move below the steps', compact('播放全文'))
        pg.click(toggle)
        pg.wait_for_function("""() => {
            const a = [...document.querySelectorAll('audio')].find(a => a.duration === 90 && !a.paused && a.currentTime > 0);
            if (a) window.__listenTrack = a;
            return !!a;
        }""")
        check(dev, 'listen: compact play starts the recording', compact('暂停'))
        pg.click(toggle)
        pg.wait_for_function('window.__listenTrack.paused')
        check(dev, 'listen: compact pause offers resume', compact('继续'))
        paused_at = pg.evaluate('window.__listenTrack.currentTime')
        expand_listen_bar(pg)
        check(dev, 'listen: expanding keeps the recording paused at the same position',
              pg.is_visible('.mini-player.paused #playAll') and not pg.is_visible('.mp-toolbar')
              and pg.evaluate('t => __listenTrack.paused && __listenTrack.currentTime === t', paused_at))
        pg.click(full)
        pg.click(toggle)
        pg.wait_for_function('t => !__listenTrack.paused && __listenTrack.currentTime > t', arg=paused_at)
        expand_listen_bar(pg)
        check(dev, 'listen: expanding during playback keeps the same recording running',
              '暂停' in pg.inner_text('#playAll') and pg.evaluate('!__listenTrack.paused'))
        pg.click(full)
        check(dev, 'listen: folding during playback keeps pause available', compact('暂停') and pg.evaluate('!__listenTrack.paused'))
        expand_listen_bar(pg)
        pg.click('.mini-player .close')
        pg.wait_for_selector('.mini-player.idle #playAll')
        pg.press('#mpLoop', 'Space')
        pg.click(full)
        check(dev, 'listen: Space operates the focused loop button and its state survives folding',
              compact('播放全文') and '单句循环' in pg.inner_text('.mp-compact-label'))
        expand_listen_bar(pg)
        pg.press('#mpLoop', 'Space')
        check(dev, 'listen: Space turns the loop off without starting playback',
              pg.get_attribute('#mpLoop', 'aria-pressed') == 'false' and pg.is_visible('.mini-player.idle'))
        pg.click(full)
        go(pg, '#/library')
        check(dev, 'leaving study removes the compact player and its layout state',
              not pg.is_visible('.mp-toolbar') and not pg.is_visible('body.mp-collapsed') and not errors, errors)
        pg.set_viewport_size({'width': 568, 'height': 320}); pg.wait_for_timeout(300)
        check(dev, 'a short sideways screen away from the material: the bottom tabs are there', pg.is_visible('nav.tabs') and not pg.is_visible('body.studying'))
    finally:
        ctx.close()


def run_device(pw, dev, opts):
    ctx = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv).new_context(**opts, locale='zh-CN', bypass_csp=True)
    ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][dev]['token'], 'url': BASE}])
    pg = ctx.new_page()
    errors = []
    pg.on('pageerror', lambda e: errors.append(page_error(pg, e)))
    pg.on('console', lambda m: errors.append(m.text) if m.type == 'error' and 'favicon' not in m.text and '/audio/' not in m.text else None)
    touch = opts['has_touch']
    starts = []  # each one a round trip; from mainland China about a second
    pg.on('request', lambda r: starts.append(r.url.split('?')[0].split(BASE, 1)[-1]) if r.url.split('?')[0].endswith(('/api/session', '/api/next/home')) else None)
    pg.goto(BASE + '/', wait_until='networkidle')
    settle(pg)

    # ---- start-up: the home data carries the session, so the first screen needs one request; the next time the
    # app is opened the page itself comes from the service worker's cache, without waiting on the network
    check(dev, 'start: one request for session and home', starts == ['/api/next/home'], starts)
    pg.evaluate('navigator.serviceWorker.ready.then(() => true)')
    starts.clear()
    resp = pg.reload(wait_until='networkidle'); settle(pg)
    cached = bool(resp and resp.from_service_worker)
    check(dev, 'reopen: page from the cache, still one request', cached and starts == ['/api/next/home'], (cached, starts))
    k = pg.text_content('#view .greet') or ''
    check(dev, 'reopen: signed in from that one request', f'ui-{dev}' in k, k)

    # ---- every page: no sideways scroll, controls reachable, screenshot
    for h in PAGES:
        try:
            go(pg, h)
            lay = pg.evaluate(LAYOUT_JS, touch)
            check(dev, f'{h} no sideways scroll', lay['overflow'] <= 1, f"{lay['overflow']}px {lay['wide']}")
            check(dev, f'{h} no squeezed text', not lay['squeezed'], lay['squeezed'])
            if touch:
                check(dev, f'{h} touch targets ≥ 32px', not lay['small'], lay['small'])
                check(dev, f'{h} fields ≥ 16px (no zoom on focus)', not lay['smallFields'], lay['smallFields'])
                check(dev, f'{h} small buttons, chips, standalone links and folds: tap area ≥ 44px', not lay['tap44'], lay['tap44'])
                check(dev, f'{h} drop-downs drawn by the page (not the system), ≥ 44px', not lay['sysSelect'], lay['sysSelect'])
            cov = pg.evaluate(COVER_JS)
            check(dev, f'{h} last control not covered', cov in (None, 'ok'), cov)
            pg.evaluate('scrollTo(0, 0)')
            pg.screenshot(path=str(OUT / f"{dev}-{h.strip('#/').replace('/', '_') or 'home'}.png"), full_page=False)
        except Exception as e:
            check(dev, f'{h} renders', False, repr(e)[:300])

    # ---- home: one clear next action that goes to the plan's next step
    go(pg, '#/')
    first = pg.evaluate("() => { const b = document.querySelector('#view .go-next'); const r = b && b.getBoundingClientRect(); return b ? [b.getAttribute('href'), Math.round(r.top), innerHeight, document.querySelectorAll('#view .go-next').length] : null; }")
    check(dev, 'home: one primary next-step button, on the first screen', first and first[3] == 1 and first[1] < first[2], first)
    nexthref = pg.evaluate("() => (document.querySelector('.tv-step.next') || {}).getAttribute ? document.querySelector('.tv-step.next').getAttribute('href') : null")
    check(dev, 'home: the button goes to the highlighted next step', first and nexthref == first[0], (first, nexthref))
    k = pg.text_content('#view .greet') or ''
    check(dev, 'greeting shows the username as written', f'ui-{dev}' in k, k)
    hm = pg.evaluate("() => ({notices: document.querySelectorAll('#notice > *').length, tabs: [...document.querySelectorAll('.tabs a span')].map(s => s.textContent), map: !!document.querySelector('#view .graph-mini'), rows: document.querySelectorAll('#view .mlist .mrow').length, more: (document.querySelector('#view .mrow.more') || {}).getAttribute ? document.querySelector('#view .mrow.more').getAttribute('href') : ''})")
    check(dev, 'home: five tabs (能力 in the middle), at most one notice, materials as rows ending in 更多材料', hm['tabs'] == ['今日', '练习', '能力', '单词', '我的'] and hm['notices'] <= 1 and not hm['map'] and hm['rows'] >= 2 and hm['more'] == '#/library', hm)

    # ---- study steps: the green indicator sits under the selected step after moving between steps
    for st in ('read', 'check', 'output', 'listen'):
        go(pg, f'#/m/{PID}/{st}'); pg.wait_for_timeout(450)
        off = pg.evaluate("() => { const i = document.querySelector('.steps .ind').getBoundingClientRect(), a = document.querySelector('.steps [aria-selected=true]').getBoundingClientRect(); return Math.round(Math.abs(i.left - a.left) + Math.abs(i.width - a.width)); }")
        check(dev, f'step indicator under the selected step ({st})', off <= 2, f'{off}px off')

    # ---- knowledge graph: one next point to practise, 13 topic tiles, a tile takes you to its points
    go(pg, '#/graph')
    pg.evaluate("() => { try { localStorage.removeItem('flow-graph-view'); } catch (e) {} }"); go(pg, '#/'); go(pg, '#/graph'); pg.wait_for_timeout(900)
    rt = pg.evaluate("() => ({nodes: document.querySelectorAll('#gRoute .rnode').length, bands: document.querySelectorAll('#gRoute .rband').length, here: document.querySelectorAll('#gRoute .rnode.here').length, drawn: document.querySelectorAll('#gRoute .rnode.drawn').length, shown: !document.getElementById('gRoute').hidden})")
    check(dev, 'graph: the learning route shows 44 points on 4 lines, one marked as next', rt['shown'] and rt['nodes'] == 44 and rt['bands'] == 4 and rt['here'] == 1 and rt['drawn'] == 44, rt)
    fold = pg.evaluate("() => { const o = [...document.querySelectorAll('#gRoute details.rband[open]')]; return [o.length, o.length === 1 && !!o[0].querySelector('.rnode.here'), !!document.querySelector('.tabs [data-nav=practice][aria-current=page]')]; }")
    check(dev, 'graph: only the level with the next stop is open, under the 练习 tab', fold[0] == 1 and fold[1] and fold[2], fold)
    pg.click('#gRoute details.rband:not([open]) > summary >> nth=0'); pg.wait_for_timeout(300)
    check(dev, 'graph: a folded level opens', pg.evaluate("() => document.querySelectorAll('#gRoute details.rband[open]').length") == 2)
    pg.click('[data-gv="all"]'); pg.wait_for_timeout(300)
    g = pg.evaluate("() => ({next: document.querySelectorAll('#view .go-next').length, href: (document.querySelector('#view .go-next') || {}).getAttribute ? document.querySelector('#view .go-next').getAttribute('href') : '', tiles: document.querySelectorAll('.tgrid .tile').length, rows: document.querySelectorAll('.nrow').length})")
    check(dev, 'graph: one next point and 13 topics with 44 points', g['next'] == 1 and g['href'].startswith('#/graph/') and g['tiles'] == 13 and g['rows'] == 44, g)
    pg.click('.tgrid .tile >> nth=9'); pg.wait_for_timeout(900)
    top = pg.evaluate("() => Math.round(document.getElementById('topic-compare').getBoundingClientRect().top)")
    check(dev, 'graph: a topic tile scrolls to its points', 0 <= top < pg.viewport_size['height'] / 2, top)

    # ---- a point's page: the teaching page, then practice that is checked and lights the point
    go(pg, '#/graph/voice-basic')
    parts = pg.evaluate("() => ({steps: document.querySelectorAll('.steps-list li').length, pits: document.querySelectorAll('.pit').length, qs: document.querySelectorAll('#practice .gq').length})")
    check(dev, 'point page: steps, mistakes and 4 practice questions', parts['steps'] >= 3 and parts['pits'] >= 2 and parts['qs'] == 4, parts)
    rel = pg.evaluate("() => ({l1: document.querySelectorAll('.l1 .l1-rows > div').length, flow: document.querySelectorAll('.rel-flow .rel-step').length, confuse: document.querySelectorAll('.confuse a.btn').length})")
    check(dev, 'point page: the Chinese-speaker trap and the points it connects to', rel['l1'] == 3 and rel['flow'] >= 2 and rel['confuse'] >= 1, rel)
    pg.click('#toPractice'); pg.wait_for_timeout(700)
    # Rounds are drawn at random with shuffled options, so the test does not know the answer: either way the right
    # option is shown, and the point lights up (right) or is marked to fix with a re-check tomorrow (wrong).
    pg.click('#practice .gq >> nth=0 >> .ans >> nth=0'); pg.wait_for_timeout(800)
    fb = pg.evaluate("() => ({fb: document.querySelector('#practice .gq .fb').textContent, right: !!document.querySelector('#practice .gq .ans.right'), status: document.getElementById('nodeStatus').textContent, review: document.getElementById('nodeReview').textContent})")
    ok = fb['fb'].startswith('✓') and fb['status'] in ('做对过', '做题已验证') and '下次复习' in fb['review'] or fb['fb'].startswith('✗') and fb['status'] == '需要留意' and '明天' in fb['review']
    check(dev, 'point page: an answer is checked, the point changes and its next re-check is shown', fb['right'] and ok, fb)
    for k in range(1, 4):
        pg.click(f'#practice .gq >> nth={k} >> .ans >> nth=0'); pg.wait_for_timeout(500)
    try:
        pg.wait_for_selector('#again', state='visible', timeout=5000)  # each answer is checked on the server first
    except Exception:
        pass  # the check below says so
    check(dev, 'point page: after the round, another round of 4 is offered', pg.is_visible('#again'))
    before = pg.evaluate("() => [...document.querySelectorAll('#practice .gq .prompt')].map(x => x.textContent).join('|')")
    pg.click('#again'); settle(pg); pg.wait_for_timeout(300)
    after = pg.evaluate("() => ({qs: document.querySelectorAll('#practice .gq').length, p: [...document.querySelectorAll('#practice .gq .prompt')].map(x => x.textContent).join('|')})")
    check(dev, 'point page: the next round is a new draw', after['qs'] == 4 and after['p'] != before, after['qs'])

    # ---- starting check: band by band until it is decided, then a level and the points to fix
    go(pg, '#/placement')
    pg.click('#pStart'); pg.wait_for_timeout(300)
    asked = 0
    while asked < 16 and not pg.query_selector('#pUse'):
        pg.click('.place .ans >> nth=0' if asked % 3 else '#pSkip'); asked += 1
        pg.wait_for_timeout(450)
    res = pg.evaluate("() => ({h: (document.querySelector('#view h1') || {}).textContent || '', bands: document.querySelectorAll('.pl-bands .pl-band').length})")
    check(dev, 'starting check: ends with a level and band scores', res['h'].startswith('建议从') and 1 <= res['bands'] <= 4 and asked % 4 == 0, (res, asked))

    # ---- exam practice: a timed paper (its size set by the learner's minutes a day), handed in once, scored by part
    # 考试练习 (B9's batch 3): the note as it was, small and grey; 我的考试 a white card and the one green button; the
    # exams one white card, a row each with 「约 N 分钟 ›」
    go(pg, '#/exam'); pg.wait_for_timeout(300)
    ev = pg.evaluate("""() => { const n = document.querySelector('#view .ex-note'); return { hub: !!document.getElementById('spTypesH'), note: n ? [n.textContent, getComputedStyle(n).fontSize] : null,
      cards: document.querySelectorAll('#view .ex-list').length, rows: document.querySelectorAll('#view .ex-list > .ex-row').length,
      mins: [...document.querySelectorAll('#view .ex-row .m')].every(m => /^约 \\d+ 分钟 ›$/.test(m.textContent)), greens: document.querySelectorAll('#view .btn.primary').length,
      invite: !!document.getElementById('exInvite'), wide: document.scrollingElement.scrollWidth - innerWidth }; }""")
    if not ev['hub']:
        check(dev, 'exam: the note under the title in the small-sentence size (13 px), the exams in one white card with 「约 N 分钟 ›」, 设定我的考试 the one green button',
              ev['note'] and '不是真题' in ev['note'][0] and ev['note'][1] == '13px' and ev['cards'] == 1 and ev['rows'] >= 7 and ev['mins']
              and ev['invite'] and ev['greens'] == 1 and ev['wide'] <= 0, ev)
    go(pg, '#/exam/cet4')
    ex = pg.evaluate("""() => { const c = document.querySelector('#view .ex-row[aria-pressed=true]'), d = document.getElementById('examCur');
      return c && d ? [Math.round(d.getBoundingClientRect().top - c.getBoundingClientRect().bottom), getComputedStyle(document.getElementById('exStart')).backgroundColor !== getComputedStyle(document.querySelector('#view .ex-row:not([aria-pressed=true])')).backgroundColor,
        document.querySelectorAll('#view .btn.primary').length] : null; }""")
    check(dev, 'exam: the chosen exam opens right under its row, 开始一套 in the primary style and the only one', ex and 0 <= ex[0] <= 40 and ex[1] and ex[2] == 1, ex)
    with pg.expect_response(lambda r: r.url.endswith('/api/next/exam/paper')) as got:
        pg.click('#exStart')
    paper = got.value.json()
    want = sum(len(p.get('items', [])) + sum(len(x['items']) for x in p.get('passages', [])) for p in paper['parts'])
    pg.wait_for_selector('.exam-bar', timeout=8000); pg.wait_for_timeout(300)
    n = pg.evaluate("() => document.querySelectorAll('.exam-part .gq').length")
    check(dev, 'exam: every question of the paper (as the server sizes it) in three parts with a clock',
          n == want and n >= 18 and pg.evaluate("() => document.querySelectorAll('.exam-part').length") == len(paper['parts']) == 3, (n, want))
    marks = pg.evaluate("""() => ({ passages: [...document.querySelectorAll('.exam-part article h3')].map(h => !!h.querySelector('.ai-mark')),
      grammar: [...document.querySelectorAll('.exam-part')].filter(s => s.querySelector('h2').textContent.startsWith('语法')).map(s => { const m = s.querySelector('.ai-line .ai-mark'); return m ? m.textContent + ' ' + m.title : ''; }) })""")
    check(dev, 'exam: no AI mark by the passages or on 语法 (marks are off in the test stage)',
          marks['passages'] and not any(marks['passages']) and marks['grammar'] == [''], marks)
    # a tablet (examPaged, 99-zz-tablet-b4.css): one question at a time over the whole screen, its number in the row at the top
    paged = pg.evaluate("() => !!document.querySelector('.exam-paged')")
    check(dev, 'exam: one question at a time on a tablet and only there', paged == (dev == 'tablet'), paged)
    if paged:
        one = pg.evaluate("""() => { const vis = e => !!e && e.offsetParent !== null, q = [...document.querySelectorAll('.exam-part .gq')].filter(vis);
          return { shown: q.length, chips: document.querySelectorAll('.xp-nav button').length, cur: (document.querySelector('.xp-nav [aria-current]') || {}).textContent,
            focus: document.body.classList.contains('focus'), tabs: vis(document.querySelector('.bar')), next: vis(document.querySelector('.xp-next')), done: vis(document.getElementById('exDone')),
            prev: getComputedStyle(document.querySelector('.xp-prev')).visibility, solid: [...document.querySelectorAll('#view .btn.primary')].filter(vis).length,
            wide: document.documentElement.scrollWidth - innerWidth }; }""")
        check(dev, 'exam on a tablet: the first question alone, a number for each, no tabs, 下一题 the one solid button, 交卷 not yet, no 上一题 on the first',
              one['shown'] == 1 and one['chips'] == n and one['cur'] == '1' and one['focus'] and not one['tabs'] and one['next'] and not one['done']
              and one['prev'] == 'hidden' and one['solid'] == 1 and one['wide'] <= 0, one)
    for k in range(n):
        if paged and k:
            pg.click('.xp-next' if k < 3 else f'.xp-nav button >> nth={k}')  # 下一题 for the first few, then by the numbers
        pg.click(f'.exam-part .gq >> nth={k} >> .ans >> nth=0')
    if paged:
        last = pg.evaluate("""() => { const vis = e => !!e && e.offsetParent !== null;
          return { done: document.querySelectorAll('.xp-nav button.done').length, next: vis(document.querySelector('.xp-next')), hand: vis(document.getElementById('exDone')),
            top: vis(document.querySelector('.xp-hand')), solid: [...document.querySelectorAll('#view .btn.primary')].filter(vis).length }; }""")
        check(dev, 'exam on a tablet: every number answered is marked, and on the last question 交卷 takes the place of 下一题',
              last['done'] == n and not last['next'] and last['hand'] and not last['top'] and last['solid'] == 1, last)
    # 成绩走势 on the result page, with an earlier set handed in at 00:30 in China (still the day before on UTC)
    def early(route):
        got = route.fetch(); o = got.json(); last = o['history'][-1]
        o['history'] = [{**last, 'created': 1793809800, 'day': '2026-11-05'}, {**last, 'created': 1793896200, 'day': '2026-11-06'}]  # 00:30 on 11-05 and 11-06
        route.fulfill(response=got, json=o)
    pg.route('**/api/next/exam/submit', early)
    pg.click('#exDone'); pg.wait_for_timeout(900)
    pg.unroute('**/api/next/exam/submit', early)
    if paged:
        after = pg.evaluate("""() => ({ score: !!document.querySelector('.exam-score'), cls: document.body.className, bar: document.querySelector('.bar').getClientRects().length > 0, keys: document.onkeydown === null })""")
        check(dev, 'exam on a tablet: handed in, the result has the tabs again and the paper\'s keys are off',
              after['score'] and 'focus' not in after['cls'].split() and 'wide-exam' not in after['cls'].split() and after['bar'] and after['keys'], after)
    span = pg.evaluate("() => (document.querySelector('.trend > p.tiny') || {}).textContent || ''")
    check(dev, 'exam result: 成绩走势 dates a set handed in at 00:30 by China, not UTC', '从 11月5日 到 11月6日' in span, span)
    res = pg.evaluate("() => ({h: (document.querySelector('#view h1') || {}).textContent || '', parts: document.querySelectorAll('.exam-score div').length})")
    check(dev, 'exam: handed in, scored by part', '题做对' in res['h'] and res['parts'] == 3, res)
    missed = pg.evaluate("() => [...document.querySelectorAll('#view h2')].filter(h => h.textContent.startsWith('没认出')).map(h => { const n = h.nextElementSibling; return !!n && n.classList.contains('ai-voice-note') || !!h.parentElement.querySelector('.crow .ai-badge'); })")
    check(dev, 'exam: 没认出的词: no 「读音由 AI 合成」 line, no 「AI」 on the speakers (marks off)', missed in ([], [False]), missed)

    # ---- serial: six episodes in order, an episode names its place in the series
    go(pg, '#/series/lighthouse-ledger')
    eps = pg.evaluate("() => document.querySelectorAll('.serial .ep').length")
    check(dev, 'serial: six episodes and a way to carry on', eps == 6 and pg.is_visible('#view .btn.primary'), eps)
    go(pg, '#/m/v5-culture-c1-lighthouse-ledger-2/read')
    check(dev, 'serial: an episode shows its place in the series', '第 2 / 6 集' in (pg.text_content('.study-head .kicker') or ''))

    # ---- listen (精听): 播放全文, 「AI 合成」, the speed and 👁 in the bar above the tabs (the user's pick of B9's design,
    # 2026-11-25; 👁 moved in by B9's r36 audit F1, no row above the sentences); 播放设置 opens from 「1×」, 从头开始 in it
    go(pg, f'#/m/{PID}/listen')
    expand_listen_bar(pg)
    lp = pg.evaluate("""() => { const b = document.getElementById('playAll'), bar = document.querySelector('.mini-player'), l = document.querySelector('#view .line[data-i="0"]'), w = document.querySelector('#view .preread');
      const r = b ? b.getBoundingClientRect() : null, q = s => (bar && bar.querySelector(s)) || {};
      return { inBar: !!(b && bar && bar.contains(b)), docked: !!(bar && !bar.hidden && bar.classList.contains('docked') && bar.classList.contains('idle')),
        onScreen: !!r && r.top >= 0 && r.bottom <= innerHeight, first: l ? Math.round(l.getBoundingClientRect().top) : null, barTop: bar ? Math.round(bar.getBoundingClientRect().top) : null,
        h: innerHeight, folded: w ? !w.open : true, ai: q('.ai-voice-note').textContent || '', rate: q('.speed-set').textContent || '', eye: !!(bar && bar.querySelector('#blind')),
        row: !!document.querySelector('#view .ls-head, #view .ls-tools, #view #blind, #view #playRestart') }; }""")
    check(dev, 'listen: 播放全文 in the bar above the tabs with the speed and 👁 (no 「AI 合成」: marks off); no row of tools above the sentences',
          lp['inBar'] and lp['docked'] and lp['onScreen'] and not lp['ai'] and lp['rate'].endswith('×') and lp['eye'] and not lp['row'] and lp['folded'], lp)
    # 先盲听 (2026-12-01): a B1 learner's first listen of a text starts with it hidden; questions only after listening;
    # 「先看原文」 shows it (the questions themselves: tests/test_listen_first.py)
    if dev == 'phone':
        bf = pg.evaluate("() => [!!document.querySelector('#bf #bfGo'), document.querySelectorAll('#view .line .txt.blind').length, document.querySelectorAll('#view .line').length, document.getElementById('blind').getAttribute('aria-pressed')]")
        band = pg.evaluate("() => { const b = document.querySelector('#lsTipHost #tip-listen-bf'), l = document.querySelector('#view .line'); return b ? [b.getBoundingClientRect().top < l.getBoundingClientRect().top, !!b.querySelector('#bfTipSkip'), (b.textContent || '').includes('先只听')] : null; }")
        check(dev, 'listen: 先盲听 — the hint sits above the sentences with 「先看原文」 (P2)', band == [True, True, True], band)
        pg.click('#bfGo'); pg.wait_for_timeout(300)
        early = pg.evaluate("() => [!!document.querySelector('#bf [data-bf]'), (document.querySelector('.toast') || {}).textContent || '']")
        check(dev, 'listen: 先盲听 — a first listen starts hidden, and no questions before half of it was heard',
              bf[0] and bf[1] == bf[2] > 0 and bf[3] == 'true' and not early[0] and '一半' in early[1], [bf, early])
    if pg.query_selector('#bfSkip'):
        pg.click('#bfSkip'); pg.wait_for_timeout(200)
    if dev == 'phone':
        shown = pg.evaluate("() => [document.querySelectorAll('#view .line .txt.blind').length, (document.querySelector('#bf') || {}).textContent || '']")
        check(dev, 'listen: 先盲听 — 「先看原文」 shows the text', shown[0] == 0 and '原文出来了' in shown[1], shown)
        gone = pg.evaluate("() => !document.querySelector('#tip-listen-bf')")
        check(dev, 'listen: 先盲听 — the hint above the text is put away once the text is shown', gone)
    pg.click('.mini-player #blind'); pg.wait_for_timeout(200)
    bl = pg.evaluate("() => [document.querySelectorAll('#view .line .txt.blind').length, document.querySelectorAll('#view .line').length, document.getElementById('blind').getAttribute('aria-pressed')]")
    pg.click('.mini-player #blind'); pg.wait_for_timeout(200)
    check(dev, 'listen: 👁 in the bar hides every sentence and shows them again',
          bl[0] == bl[1] > 0 and bl[2] == 'true' and not pg.query_selector('#view .line .txt.blind'), bl)
    if dev == 'phone':
        check(dev, 'listen: the first sentence starts on the first screen of a phone, above the bar', lp['first'] is not None and lp['barTop'] is not None and lp['first'] < lp['barTop'], lp)
    pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet [data-rate="1.25"]', timeout=4000); pg.click('#sheet [data-rate="1.25"]')
    s125 = pg.text_content('.mini-player .speed-set') or ''
    pg.click('#sheet [data-rate="1"]'); pg.click('#psDone'); pg.wait_for_timeout(300)
    check(dev, 'listen: 「1×」 opens 播放设置 (语速, 每句, 句后) and the bar follows the speed', s125 == '1.25×' and (pg.text_content('.mini-player .speed-set') or '') == '1×', s125)
    if dev == 'phone-land':
        bh = pg.evaluate("() => { const b = document.querySelector('.mini-player').getBoundingClientRect(); return [Math.round(b.height), innerHeight, [...document.querySelectorAll('.mini-player button, .mini-player .mp-seek')].every(e => { const r = e.getBoundingClientRect(); return r.left >= b.left && r.right <= b.right + 1 && r.bottom <= b.bottom + 1; })]; }")
        check(dev, 'listen: sideways the bar is short (80 px or less) with everything inside it', 0 < bh[0] <= 80 and bh[2], bh)
        pa = pg.evaluate("() => { const r = document.getElementById('playAll').getBoundingClientRect(); return [Math.round(r.bottom), innerHeight]; }")
        check(dev, 'listen: a phone held sideways shows 播放全文 on the first screen (a short study header)', pa[0] <= pa[1], pa)
    pg.click('#view [data-mode="shadow"]'); pg.wait_for_selector('#view .line.sh', timeout=5000)
    def shadow_tools():
        return pg.evaluate("""() => [...document.querySelectorAll('#view .line.sh')].map(l => [l.classList.contains('cur'), !!(l.querySelector('[data-r]') || {}).offsetParent, !!(l.querySelector('[data-o]') || {}).offsetParent])""")
    t0 = shadow_tools()
    pg.click('#view .line.sh[data-i="2"] .txt'); t2 = shadow_tools()
    check(dev, '跟读: ● 对比 AI 点评 under the sentence being practised only, ▶ on every one; a tap picks another',
          [x[1] for x in t0].count(True) == 1 and t0[0][1] and all(x[2] for x in t0) and t2[2][0] and t2[2][1] and [x[1] for x in t2].count(True) == 1, (t0[:3], t2[:3]))
    pg.click('#view [data-mode="listen"]'); expand_listen_bar(pg)
    pg.click('#playAll')
    pg.wait_for_timeout(250)
    mini = pg.evaluate("() => { const m = document.querySelector('.mini-player'); if (!m || m.hidden) return null; const r = m.getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; }")
    check(dev, 'playing shows the floating stop control in view', mini and mini[0] >= 0 and mini[1] <= mini[2], mini)
    btn = pg.inner_html('#playAll')
    check(dev, 'play button turns into a pause button', '暂停' in btn and '<rect' in btn, btn[:120])
    if mini:
        pg.click('.mini-player .stop')
        pg.wait_for_timeout(150)
    check(dev, 'stop: the player goes, and the 精听 bar is back to its start button', pg.evaluate("() => { const m = document.querySelector('.mini-player'); return !m || m.hidden || (m.classList.contains('idle') && !!document.getElementById('playAll')); }"))
    if not touch:
        pg.keyboard.press('Space'); pg.wait_for_timeout(200)
        check(dev, 'Space starts playback (desktop)', '暂停' in pg.inner_html('#playAll'))
        pg.keyboard.press('Space'); pg.wait_for_timeout(150)

    # ---- audio: when this server cannot send a material's narration, the page fetches it from the media domain itself
    hits = []
    def media_origin(route):
        hits.append(route.request.url)
        cors = {'Access-Control-Allow-Origin': '*'}
        if route.request.url.split('?')[0].endswith('.json'):
            route.fulfill(status=200, content_type='application/json', headers=cors,
                          body=json.dumps({'v': 1, 'duration': 2, 'sentences': [{'s': 0, 'e': 2, 'w': [[0, 0, 1]]}]}))
        else:
            route.fulfill(status=200, content_type='audio/mp4', headers=cors, body=b'not really audio')
    pg.route('http://127.0.0.1:9/**', media_origin)
    go(pg, '#/m/v5-culture-c1-lighthouse-ledger-3/listen')
    expand_listen_bar(pg)
    pg.click('#playAll'); pg.wait_for_timeout(2500)
    check(dev, 'audio: timings and sound come from the media domain when this server cannot send them',
          any('/audio/' in h and '.json?v=uitest000001' in h for h in hits) and any('/audio/' in h and '.m4a?v=uitest000001' in h for h in hits), hits[:4])
    pg.evaluate("() => { const s = document.querySelector('.mini-player .stop'); if (s && !s.closest('[hidden]')) s.click(); }")
    pg.unroute('http://127.0.0.1:9/**')
    # ---- audio: this server sends the timings, but its sound file fails while play() is waiting. The page switches to
    # the media domain inside the file's error event, and play() reports its failure only after that, so the report
    # must not end the playback with a false alarm. (A context without the service worker, so requests can be held.)
    # The page uses a recording only when its timings have one entry per sentence of the text (else the browser voice).
    sound = (Path(__file__).with_name('ui-fixtures') / 'audio' / 'words' / 'us' / 'w000.m4a').read_bytes()  # 2 s
    mctx = ctx.browser.new_context(**opts, locale='zh-CN', bypass_csp=True, service_workers='block')
    mctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][dev]['token'], 'url': BASE}])
    n = len(mctx.request.get(BASE + '/api/next/material?id=v5-culture-c1-lighthouse-ledger-3').json()['sentences'])
    timing = json.dumps({'v': 1, 'duration': 2, 'sentences': [{'s': 2 * i / n, 'e': 2 * (i + 1) / n, 'w': [[0, 2 * i / n, 2 * (i + 1) / n]]} for i in range(n)]})
    mp, held, alt = mctx.new_page(), [], []
    mp.route(BASE + '/audio/**', lambda r: r.fulfill(status=200, content_type='application/json', body=timing) if '.json' in r.request.url else held.append(r))
    mp.route('http://127.0.0.1:9/**', lambda r: (alt.append(r.request.url), r.fulfill(status=200, content_type='audio/mp4', headers={'Access-Control-Allow-Origin': '*'}, body=sound)))
    mp.goto(BASE + '/#/m/v5-culture-c1-lighthouse-ledger-3/listen', wait_until='domcontentloaded'); settle(mp, '#view .line'); expand_listen_bar(mp)
    mp.click('#playAll'); mp.wait_for_timeout(150)
    for r in held:
        r.fulfill(status=404, body='')
    mp.wait_for_timeout(600)
    toast = mp.evaluate("() => { const t = document.getElementById('toast'); return t && t.classList.contains('show') ? t.textContent : ''; }")
    media = mp.evaluate("[...document.querySelectorAll('audio')].some(a => a.src.startsWith('http://127.0.0.1:9/') && !a.paused)")
    check(dev, "audio: this server's sound failing while play() waits, the media domain's plays on, with no false alarm",
          held and media and '没加载出来' not in toast and '无法播放' not in toast and mp.evaluate("document.body.classList.contains('playing')"),
          {'held': len(held), 'alt': alt[:2], 'playing from the media domain': media, 'toast': toast})
    mctx.close()

    # ---- read: the ✦ of every sentence sits on the same line as the sentence's last word
    go(pg, f'#/m/{PID}/read')
    bad = pg.evaluate("""() => [...document.querySelectorAll('#reader [data-ex]')].filter(b => {
        const w = b.parentElement.querySelector('.w'); if (!w) return false;
        return Math.abs(b.getBoundingClientRect().top - w.getBoundingClientRect().top) > 12; }).length""")
    check(dev, '✦ never wraps away from its sentence', bad == 0, f'{bad} detached')
    rd2 = pg.evaluate("() => { const r = document.getElementById('reader').getBoundingClientRect(), t = document.getElementById('toCheck'), g = document.getElementById('gains'); return {gap: Math.round(t.getBoundingClientRect().top - r.bottom), primary: t.classList.contains('primary'), folded: g ? !g.open : null, tabs: g ? g.querySelectorAll('[data-gt]').length : 0}; }")
    check(dev, 'read: the next step comes right after the text; the extras fold into one card with tabs', rd2['gap'] < 120 and rd2['primary'] and rd2['folded'] and rd2['tabs'] >= 2, rd2)
    pg.evaluate("document.getElementById('gains').open = true"); pg.click('#gains [data-gt="words"]'); pg.wait_for_timeout(200)
    shown = pg.evaluate("() => [...document.querySelectorAll('#gains [data-gp]')].filter(p => !p.hidden).map(p => p.dataset.gp)")
    check(dev, 'read: a tab of 这篇的收获 shows only its own part', shown == ['words'], shown)
    pg.evaluate("document.getElementById('gains').open = false")
    # a move of 2 px or less (a finger resting on the glass, a rubber-band settling) leaves the bar as it is; more than that
    # hides it on the way down and shows it on the way up (handoff 5.16: it flickered). Each move is followed by its own
    # scroll event, so nothing depends on how long the machine takes. The page is made taller for it:
    # on the upright tablet, where this bar is drawn, the text alone scrolls less than the 140 px the bar stays for.
    bar_seq = pg.evaluate("""async () => {
        const bar = document.querySelector('.bar'), out = [], page = document.getElementById('view'), was = page.style.paddingBottom;
        page.style.paddingBottom = '1200px'; scrollTo(0, 0); await new Promise(r => setTimeout(r, 100));
        for (const y of [200, 201, 203, 202, 200, 190, 191, 189, 220, 218, 219, 100]) {
          const done = new Promise((yes, no) => { addEventListener('scroll', () => yes(), { once: true }); setTimeout(() => no(new Error('no scroll event at ' + y)), 5000); });
          scrollTo(0, y); await done; out.push([Math.round(scrollY), bar.classList.contains('hide')]);
        }
        page.style.paddingBottom = was; return out; }""")
    check(dev, 'read: the bar hides on the way down, shows on the way up, and a move of 1–2 px changes nothing',
          bar_seq == [[200, True], [201, True], [203, True], [202, True], [200, True], [190, False], [191, False], [189, False], [220, True], [218, True], [219, True], [100, False]], bar_seq)
    # step switch from far down the page: the first question is visible right under the step bar
    pg.evaluate("scrollTo(0, document.scrollingElement.scrollHeight)")
    pg.wait_for_timeout(200)
    pg.click('#toCheck')
    settle(pg, '.q')
    pg.wait_for_timeout(300)
    pos = pg.evaluate("""() => { const q = document.querySelector('.q .prompt'), s = document.querySelector('.steps');
        return [Math.round(q.getBoundingClientRect().top), Math.round(s.getBoundingClientRect().bottom), innerHeight]; }""")
    check(dev, 'after 读完了 the first question is visible below the step bar', pos[0] >= pos[1] - 2 and pos[0] < pos[2] - 40, pos)

    # ---- lookup sheet: opens on a word; Esc closes and gives focus back (keyboard); dragging down closes (touch)
    go(pg, f'#/m/{PID}/read')
    pg.click('#reader .w >> nth=3')
    pg.wait_for_selector('#sheetCard .word', timeout=5000)
    if touch:
        touch_swipe(pg, '#sheetCard', 0, 160)
        pg.wait_for_timeout(250)
        check(dev, 'dragging the sheet down closes it', pg.is_hidden('#sheet'))
    else:
        if pg.evaluate("document.getElementById('sheet').classList.contains('side')"):
            # from 1200 wide a word looked up opens in a panel beside the text (99-wide.css): it has the focus first, and is
            # not modal (Tab may go on to the text). The Tab trap is checked on a sheet that is still modal: 怎么写的
            pg.wait_for_timeout(150)
            side = pg.evaluate("() => [document.getElementById('sheetCard').contains(document.activeElement), document.getElementById('sheetCard').getAttribute('aria-modal')]")
            check(dev, 'the word looked up opens in a panel beside the text: focus in it, not modal', side == [True, 'false'], side)
            pg.keyboard.press('Escape'); pg.wait_for_timeout(150)
            check(dev, 'Esc closes the panel', pg.is_hidden('#sheet'))
            pg.evaluate("scrollTo(0, 0)"); pg.click('#originMore'); pg.wait_for_selector('#sheetCard [data-close]', timeout=5000); pg.wait_for_timeout(100)
        for _ in range(7):
            pg.keyboard.press('Tab')
        inside = pg.evaluate("() => document.getElementById('sheetCard').contains(document.activeElement)")
        check(dev, 'Tab stays inside the open sheet', inside)
        pg.keyboard.press('Escape'); pg.wait_for_timeout(150)
        check(dev, 'Esc closes the sheet', pg.is_hidden('#sheet'))
        # keyboard reading: focus the text, → moves a word cursor, ↵ opens it; Esc brings focus back to the text
        pg.focus('#reader'); pg.keyboard.press('ArrowRight'); pg.keyboard.press('ArrowRight'); pg.keyboard.press('Enter')
        pg.wait_for_selector('#sheetCard .word', timeout=5000)
        check(dev, 'arrow keys + Enter look up a word', pg.is_visible('#sheetCard .word'))
        pg.keyboard.press('Escape'); pg.wait_for_timeout(150)
        check(dev, 'focus returns to the text after closing', pg.evaluate("() => document.activeElement && document.activeElement.id === 'reader'"))
        pg.keyboard.press('?'); pg.wait_for_timeout(200)
        check(dev, '? shows the shortcut list', '键盘快捷键' in (pg.text_content('#sheetCard') or ''))
        pg.keyboard.press('Escape')

    # ---- saving from the sheet keeps it open and marks the word in the text
    pg.click('#reader .w >> nth=5')
    pg.wait_for_selector('#saveW', timeout=5000)
    w = (pg.text_content('#sheetCard .word') or '').strip().lower()
    full = pg.evaluate("({ href: (document.getElementById('fullW') || {}).getAttribute ? document.getElementById('fullW').getAttribute('href') : '', save: document.getElementById('saveW').textContent })")
    check(dev, '查词 1.1: the word card links to the full entry (#/lookup/<词>) and its button says 加进复习', full['href'].startswith('#/lookup/') and '加进复习' in full['save'], full)
    asked = []
    pg.route('**/api/next/lookup/sense', lambda r: (asked.append(r.request.post_data_json), r.fulfill(json={'sense': {'sense': '推迟', 'pos': 'phr.', 'phrase': 'put off', 'note': ''}, 'shared': True})))
    pg.click('#senseAsk'); pg.wait_for_selector('#senseBox .card', timeout=5000)
    sb = pg.text_content('#senseBox')
    check(dev, '查词 1.1: 「这个词在这句里是什么意思」 sends the word and its sentence, shows the meaning (no AI mark: marks off), the phrase and 这条不对',
          len(asked) == 1 and asked[0]['word'].lower() == w and asked[0]['sentence'] and 'AI生成' not in sb and '词组「put off」' in sb and bool(pg.query_selector('#senseWrong')), [asked, sb[:120]])
    pg.unroute('**/api/next/lookup/sense')
    pg.click('#saveW'); pg.wait_for_timeout(900)
    check(dev, 'sheet stays open after saving a word', pg.is_visible('#sheet') and '已' in (pg.text_content('#saveW') or ''), pg.text_content('#saveW'))
    pg.evaluate("document.querySelector('#sheet [data-close]').click()")

    # ---- typing on a phone hides the bottom tabs; ⌘/Ctrl+Enter submits on desktop
    go(pg, f'#/m/{PID}/output/essay')
    pg.click('#esIn')
    pg.wait_for_timeout(200)
    if touch and (opts['viewport']['width'] < 600 or opts['viewport']['width'] > opts['viewport']['height'] * 1.75):
        check(dev, 'bottom tabs step aside while typing', not pg.is_visible('.tabs'))
    elif touch and opts['viewport']['width'] < 960:  # 600 to 959: the tabs are in the top bar, nothing to step aside (B8's shell)
        check(dev, 'the tabs stay in the top bar while typing', pg.is_visible('#bar .tabs'))
    pg.fill('#esIn', ' '.join(['The train is noisy but my headphones help me focus on my work every morning.'] * 4))
    if not touch:
        pg.keyboard.press('Meta+Enter' if sys.platform == 'darwin' else 'Control+Enter')
        pg.wait_for_selector('#esOut .result', timeout=8000)
        check(dev, '⌘/Ctrl+Enter submits the essay', pg.is_visible('#esOut .result'))
    pg.evaluate('document.activeElement && document.activeElement.blur()')

    # ---- dialogue: after the AI's line the answer box is on screen, above the tabs
    go(pg, f'#/m/{PID}/output/dialog')
    pg.click('#dlgStart')
    pg.wait_for_selector('#dlgIn:not([hidden])', timeout=8000)
    pg.wait_for_timeout(700)
    vis = pg.evaluate("""() => { const t = document.querySelector('#dlgText').getBoundingClientRect(), tabs = document.querySelector('.tabs').getBoundingClientRect();
        const tabTop = getComputedStyle(document.querySelector('.tabs')).position === 'fixed' && document.querySelector('.tabs').offsetParent !== null ? tabs.top : innerHeight;
        return [Math.round(t.top), Math.round(t.bottom), Math.round(tabTop)]; }""")
    check(dev, 'dialogue answer box is visible above the tabs', vis[0] >= 0 and vis[1] <= vis[2] + 1, vis)

    # ---- 读: 中文导读、改写 and 伴读 in one row, the key and hints in one line, the text on a phone's first screen
    go(pg, f'#/m/{PID}/read')
    # 使用提示 (08-tips.js, 学优秀 UI 第一批): 「点词查词…」 said once above the text, 知道了 puts it away and the account
    # keeps that (not after a reload either); 我的 → 帮助 → 更多 →「重新显示使用提示」 brings it back
    # the server's list and the phone's copy of it (08-tips.js keeps one per account, so the tip is drawn with the page)
    tips_reset = """async () => { const s = await (await fetch('/api/session')).json();
        await fetch('/api/next/tips', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': s.user.csrf }, body: JSON.stringify({ reset: true }) });
        Object.keys(localStorage).filter(k => k.startsWith('flow-tips')).forEach(k => localStorage.removeItem(k));
        [s.user.id, s.user.username].filter(Boolean).forEach(w => localStorage.setItem('flow-tips-' + w, '[]')); }"""
    pg.evaluate(tips_reset); pg.reload(wait_until='load'); settle(pg)
    shown = bool(pg.wait_for_selector('#tip-read', timeout=6000)); text = pg.text_content('#tip-read') or ''
    leg = pg.evaluate("() => { const t = document.querySelector('#tip-read'); return t ? [!!t.querySelector('.legend'), !!document.querySelector('.read-line'), !!document.querySelector('.read-ai')] : null; }")
    check(dev, 'read: the colour key is the tip\'s second line (P2), no separate line under the tools', leg == [True, False, False], leg)
    y0 = pg.evaluate("Math.round(document.getElementById('reader').getBoundingClientRect().top)"); pg.wait_for_timeout(1500)
    y1 = pg.evaluate("Math.round(document.getElementById('reader').getBoundingClientRect().top)")
    check(dev, 'read: the first-time tip is drawn with the page (kept on the phone), the text does not move when the server answers', y0 == y1, (y0, y1))
    pg.click('#tip-read button'); pg.wait_for_timeout(300); gone = pg.query_selector('#tip-read') is None
    pg.reload(wait_until='load'); settle(pg); pg.wait_for_timeout(800)
    again = pg.query_selector('#tip-read') is not None
    seen = pg.evaluate("fetch('/api/next/tips').then(r => r.json())")
    check(dev, 'read: 「点词查词…」 is a first-time tip: shown once above the text, 知道了 puts it away, the account keeps it',
          shown and '点词查词' in text and gone and not again and 'read' in seen.get('seen', []), (text[:30], gone, again, seen))
    if dev == 'phone':
        go(pg, '#/me/help'); pg.click('#meMore'); pg.wait_for_selector('#meTips', timeout=4000); pg.click('#meTips'); pg.wait_for_timeout(500)
        go(pg, f'#/m/{PID}/read'); back = bool(pg.wait_for_selector('#tip-read', timeout=6000))
        check(dev, '我的 → 帮助 → 更多 →「重新显示使用提示」 brings the 读 tip back', back)
        pg.click('#tip-read button'); pg.wait_for_timeout(300); go(pg, f'#/m/{PID}/read')
    rd = pg.evaluate("""() => { const r = document.getElementById('reader'), t = document.querySelector('#view .read-tools');
      return {tools: t ? [...t.querySelectorAll('button')].map(b => b.id) : [], top: r ? Math.round(r.getBoundingClientRect().top) : null, h: innerHeight}; }""")
    check(dev, 'read: the tools sit in one row above the text', 'readAlong' in rd['tools'], rd)
    kinds = pg.evaluate("() => [...document.querySelectorAll('#view .read-tools button:not([hidden])')].map(b => b.className.includes('btn small') ? 'btn' : b.id)")
    check(dev, 'read: one kind of button in the row, no 「朗读由 AI 合成」 line under it (marks off)',
          all(k == 'btn' for k in kinds) and not pg.query_selector('#view .ai-voice-note'), kinds)
    if dev == 'phone':
        check(dev, 'read: the text starts on the first screen of a phone', rd['top'] is not None and rd['top'] < rd['h'] * 0.6, rd)
    if pg.query_selector('#zhGuide'):
        pg.click('#zhGuide'); opened = pg.is_visible('#zhText'); pg.click('#zhGuide')
        check(dev, 'read: 中文导读 opens under the row and closes again', opened and not pg.is_visible('#zhText'))

    # ---- 用出来: the sub-tab names the exercise, the card does not repeat it
    go(pg, f'#/m/{PID}/output/retell')
    k = pg.evaluate("() => [...document.querySelectorAll('#pane .task .kicker')].map(e => e.textContent.trim())")
    check(dev, '用出来: no heading under the tabs that repeats the tab (复述、对话、用出来)', not set(k) & {'复述', '情景对话', '用出来'}, k)

    # ---- 练习 (B9's batch 1, 2026-11-26): the suggestion and the page's one green button, then the groups as white cards
    # in two columns, one row per practice with its icon; 知识图谱 first in 语法. A tablet (平板第 5 批, 99-zz-tablet-b5.css):
    # every row 56 high with room for a finger, and no solid button on the page (the suggestion's button is a soft one)
    go(pg, '#/practice')
    pr = pg.evaluate("""lim => { const rows = [...document.querySelectorAll('#view .pc-row')], g = [...document.querySelectorAll('#view .pc-card')].find(c => c.querySelector('.pc-h').textContent === '语法');
      return { rows: rows.length, noicon: rows.filter(r => !r.querySelector('svg.fi') || !r.querySelector('svg.fi').children.length).length,
               wide: rows.filter(e => e.getBoundingClientRect().right > innerWidth + 1).length,
               tall: rows.filter(r => !r.querySelector('.pc-sub:not(.tb-only)') && r.getBoundingClientRect().height > lim).length,
               subs: rows.filter(r => { const s = r.querySelector('.pc-sub'); return s && s.getBoundingClientRect().height > 0 && s.textContent.trim(); }).length,
               ai: rows.filter(r => r.querySelector('.pc-sub:not(.tb-only)')).length,
               wrapped: rows.map(r => r.querySelector('.pc-sub')).filter(s => s && s.getBoundingClientRect().height > 1.6 * parseFloat(getComputedStyle(s).lineHeight)).map(s => s.textContent),
               low: rows.filter(r => r.getBoundingClientRect().height < 56).length,
               solid: (() => { const i = document.createElement('i'); i.style.background = 'var(--fill)'; document.body.appendChild(i); const fill = getComputedStyle(i).backgroundColor; i.remove();
                 return [...document.querySelectorAll('#view a, #view button')].filter(e => e.getBoundingClientRect().height > 0 && getComputedStyle(e).backgroundColor === fill).length; })(),
               greens: document.querySelectorAll('#view .btn.primary').length, map: g ? (g.querySelector('.pc-row') || {}).getAttribute('href') : null,
               cols: new Set([...document.querySelectorAll('#view .pc-card')].map(c => Math.round(c.getBoundingClientRect().left))).size }; }""", 56 if dev == 'tablet' else 48)
    check(dev, '练习: one row per practice, each with an icon (a note only where it says what AI does), inside the screen; one green button; 知识图谱 first in 语法',
          pr['rows'] >= 13 and pr['noicon'] == 0 and pr['wide'] == 0 and pr['tall'] == 0 and pr['greens'] == 1 and pr['map'] == '#/graph' and pr['cols'] == 2, pr)
    if dev == 'tablet':
        check(dev, '练习 on a tablet: every row 56 high, no solid button on the page', pr['low'] == 0 and pr['solid'] == 0, pr)
        # B8, 2026-12-09: every row says under its name what the page knows (3 道该复习了) or what it is for, on one line
        check(dev, '练习 on a tablet: every row has its second line, none of them wrapped', pr['subs'] == pr['rows'] and pr['wrapped'] == [], pr)
    else:
        check(dev, '练习: a second line only where it says what AI does (a tablet has one on every row)', pr['subs'] == pr['ai'], pr)
    # r20: a tap on a counted entry point sends its key only (the console compares releases with these counts)
    with pg.expect_request(lambda r: r.url.endswith('/api/next/tap'), timeout=4000) as tap:
        pg.click('#view .pc-go')
    check(dev, 'a counted entry point sends its key and nothing else', json.loads(tap.value.post_data or '{}') == {'k': 'practice-tip'}, tap.value.post_data)
    settle(pg)

    # ---- words page: five tools, the stats folded, one short row per word
    go(pg, '#/cards')
    wd = pg.evaluate("() => { const rows = [...document.querySelectorAll('#clist .xrow')]; return {tools: document.querySelectorAll('#view .tools a, #view .tools button').length, folded: !document.getElementById('vStats').open, rows: rows.length, tallest: Math.max(0, ...rows.map(r => Math.round(r.getBoundingClientRect().height)))}; }")
    check(dev, 'words: four tools (错题本 moved to 练习 → 复习), the stats folded, one short row per word', wd['tools'] == 4 and wd['folded'] and wd['rows'] >= 10 and wd['tallest'] <= 80, wd)
    # ---- words page: a filter swaps only the list (the header element survives, no flash)
    pg.evaluate("document.querySelector('#view h1').dataset.keep = '1'")
    pg.click('[data-f="phrase"]')
    pg.wait_for_timeout(600)
    check(dev, 'filter swaps only the list', pg.evaluate("() => document.querySelector('#view h1').dataset.keep === '1'"))
    check(dev, 'the word page lists no mistakes (they are in 练习 → 复习 → 错题本), and no 错题 filter',
          not pg.query_selector('[data-f="mistake"]') and '错题 ·' not in (pg.text_content('#listSlot') or ''))

    # ---- review: stable total; keyboard (desktop) or swipes (touch); Enter submits a fix card
    # #344: the words and the rest have their own reviews — the fix cards and reading questions are in 练习 → 复习 (#/review/other)
    seen_fix = seen_passage = False
    for page in ('#/review', '#/review/other'):
        go(pg, page)
        foot0 = pg.text_content('.rfoot') or ''
        total0 = foot0.split('/')[-1].split('·')[0].strip()
        for step in range(16):
            card_still(pg)
            if pg.query_selector('.done-card'):
                break
            if pg.query_selector('#fixIn'):
                seen_fix = True
                # the card before may still be sending its answer: wait for the box to take input (2026-11-26, tablet,
                # MSI fully loaded: it was filled while still disabled and timed out), then for the answer's buttons
                pg.wait_for_selector('#fixIn:not([disabled])', timeout=8000)
                pg.fill('#fixIn', 'would have arrived')
                pg.press('#fixIn', 'Enter')
                try:
                    pg.wait_for_selector('#go, #fixMiss', timeout=8000)
                except Exception:
                    pass  # the check below says what is missing
                # Right: one "next" button. Other words than the reference: the learner says whether it means the same.
                nxt = pg.query_selector('#go') or pg.query_selector('#fixMiss')
                check(dev, 'Enter submits a fix card', nxt is not None and (pg.query_selector('#go') or pg.query_selector('#fixSame')))
                nxt.click(); pg.wait_for_timeout(350); continue
            if pg.query_selector('.qopt'):
                seen_passage = seen_passage or bool(pg.query_selector('.passage-q .ptext'))
                pg.click('.qopt >> nth=0'); pg.wait_for_selector('#go', timeout=5000); pg.click('#go'); pg.wait_for_timeout(350); continue
            if pg.query_selector('#spellIn'):
                pg.wait_for_selector('#spellIn:not([disabled])', timeout=8000)  # as the fix card: the card before may still be sending
                pg.fill('#spellIn', 'x'); pg.press('#spellIn', 'Enter'); pg.wait_for_timeout(250); pg.click('#go'); pg.wait_for_timeout(350); continue
            if pg.query_selector('[data-claim]'):
                if touch:
                    touch_swipe(pg, '.review', 160)
                else:
                    pg.keyboard.press('3')  # 1 2 3 by place: 「认识」 is on the right (KNOW, 50-words.js)
                try:
                    pg.wait_for_selector('#view .open-card', timeout=3000)
                except Exception:
                    pass  # the check below says so
                card_still(pg)
                check(dev, 'know (swipe right / key 3, the right button) reveals the answer', pg.query_selector('.open-card') is not None) if step < 2 else None
                if touch:
                    touch_swipe(pg, '.review', 160)
                else:
                    pg.keyboard.press('Enter')
                pg.wait_for_timeout(400)
                foot = pg.text_content('.rfoot') if pg.query_selector('.rfoot') else ''
                if foot and '/' in foot:
                    check(dev, 'review total does not grow after a right answer', foot.split('/')[-1].split('·')[0].strip() == total0, f'{foot0} -> {foot}') if step < 3 else None
                continue
            if pg.query_selector('[data-self]'):
                pg.click('[data-self="good"]'); pg.wait_for_timeout(350); continue
            break
    check(dev, 'review reached a fix card', seen_fix)
    check(dev, 'a reading mistake comes back with its part of the text', seen_passage)

    # ---- mixed grammar round: a confusable pair, interleaved, ends with a result
    go(pg, '#/mix/pair/tense-past,tense-perfect')
    n = 0
    while n < 8 and pg.query_selector('#mixQ .ans'):
        pg.click('#mixQ .ans >> nth=0'); pg.wait_for_selector('#mixNext', timeout=5000); pg.click('#mixNext'); pg.wait_for_timeout(250); n += 1
    pg.wait_for_timeout(500)
    res = pg.evaluate("() => ({h: (document.querySelector('#view h1') || {}).textContent || '', rows: document.querySelectorAll('.mix-done .nrow').length})")
    check(dev, 'mixed round: six interleaved questions, then a result per point', n == 6 and '6 题做对' in res['h'] and res['rows'] == 2, (n, res))

    # ---- easy reading: a text one level down, tap a word, say how it felt, see words and speed
    go(pg, '#/easy')
    pg.click('#view .grid-list a.mini >> nth=0'); settle(pg); pg.wait_for_timeout(300)
    pg.click('#easyText .w >> nth=3'); pg.wait_for_timeout(600)
    looked = pg.is_visible('#sheet')
    if looked:
        pg.keyboard.press('Escape') if not touch else pg.click('#sheet [data-close] >> nth=-1'); pg.wait_for_timeout(400)
    pg.click('[data-r="ok"]'); pg.wait_for_selector('.easy-done', timeout=5000)
    res = pg.evaluate("() => [...document.querySelectorAll('.easy-done .easy-stats b')].map(b => b.textContent)")
    check(dev, 'easy reading: a word looks up, and reading gives words and speed', looked and len(res) == 3 and res[0].isdigit(), (looked, res))

    # ---- word confusables: pick two groups, an interleaved round, a result
    go(pg, '#/words/confuse')
    pg.click('.cf-row input >> nth=0'); pg.click('.cf-row input >> nth=1'); pg.wait_for_timeout(100)
    pg.click('#cfMix'); settle(pg)
    n = 0
    while n < 8 and pg.query_selector('#mixQ .ans'):
        pg.click('#mixQ .ans >> nth=0'); pg.wait_for_selector('#mixNext', timeout=5000); pg.click('#mixNext'); pg.wait_for_timeout(250); n += 1
    h = pg.text_content('#view h1') or ''
    check(dev, 'word confusables: two groups mixed into one round', n == 4 and '4 题做对' in h, (n, h))

    # ---- 口语情景 on a tablet (46-speak-tablet.js): the whole screen, the record key alone, the box behind 「打字」; a phone
    # and a computer as they were. A scene of its own, so the check below is the same on every device: 「打字」 is
    # remembered, and the box is there when that scene opens.
    go(pg, '#/speak/ask-way'); pg.click('#dlgStart'); pg.wait_for_selector('#chat .msg.ai', timeout=8000)
    if dev == 'tablet':  # the whole screen, the record key large and alone, the box behind 「打字」 (46-speak-tablet.js)
        sp = pg.evaluate("""() => { const vis = e => !!e && e.offsetParent !== null, r = document.getElementById('dlgMic').getBoundingClientRect();
          return { focus: document.body.classList.contains('focus'), tabs: document.querySelector('.bar').getClientRects().length > 0, box: vis(document.getElementById('dlgText')), send: vis(document.getElementById('dlgSend')),
            type: vis(document.querySelector('#dlgIn .sp-type')), mic: [Math.round(r.width), Math.round(r.height)], back: vis(document.querySelector('#view a[href="#/speak"]')),
            wide: document.documentElement.scrollWidth - innerWidth }; }""")
        check(dev, '口语情景 on a tablet: no tabs, a way back, the record key 76 px and alone, 「打字」 beside it, no sideways scroll',
              sp['focus'] and not sp['tabs'] and not sp['box'] and not sp['send'] and sp['type'] and sp['mic'] == [76, 76] and sp['back'] and sp['wide'] <= 0, sp)
    else:
        check(dev, '口语情景: the box to type in is there at once on a phone and a computer, and no 「打字」 key',
              pg.is_visible('#dlgText') and not pg.is_visible('#dlgIn .sp-type') and not pg.evaluate("document.body.classList.contains('focus')"))
    if dev == 'tablet':
        typing(pg)
        ty = pg.evaluate("""() => { const vis = e => !!e && e.offsetParent !== null, r = document.getElementById('dlgMic').getBoundingClientRect();
          return { box: vis(document.getElementById('dlgText')), send: vis(document.getElementById('dlgSend')), key: document.querySelector('#dlgIn .sp-type').textContent.trim(), mic: Math.round(r.width),
            kept: localStorage.getItem('flow-sp-type'), solid: [...document.querySelectorAll('#view .btn.primary')].filter(vis).length, wide: document.documentElement.scrollWidth - innerWidth }; }""")
        check(dev, '口语情景 on a tablet: 「打字」 brings the box and 发送 (the one solid button), the record key small beside them, the key now says 「用说的」, and the choice is kept',
              ty['box'] and ty['send'] and ty['key'] == '用说的' and ty['mic'] == 56 and ty['kept'] == '1' and ty['solid'] == 1 and ty['wide'] <= 0, ty)

    # ---- speaking route: twelve scenes, a scene opens a role-play
    go(pg, '#/speak')
    sc = pg.evaluate("() => ({rows: document.querySelectorAll('#view .nrow').length, next: !!document.querySelector('#view a.btn.primary')})")
    check(dev, 'speaking route: twelve scenes and the next one to do', sc['rows'] == 12 and sc['next'], sc)
    go(pg, '#/speak/cafe-order')
    pg.click('#dlgStart'); pg.wait_for_selector('#chat .msg.ai', timeout=8000)
    pg.fill('#dlgText', 'Could I have a large latte, please?'); pg.click('#dlgSend'); pg.wait_for_function("document.querySelectorAll('#chat .msg').length >= 3 && !document.querySelector('#chat .dlg-wait .spin')", timeout=8000)
    check(dev, 'speaking route: the AI answers in the scene', pg.evaluate("() => document.querySelectorAll('#chat .msg').length") >= 3)

    # ---- my progress: this month, last month, milestones
    go(pg, '#/growth')
    gw = pg.evaluate("""() => { const vis = e => !e.closest('details:not([open])'), all = document.querySelector('.grow-all');
      return { tiles: document.querySelectorAll('.gtile').length, miles: document.querySelectorAll('.mile').length, rows: document.querySelectorAll('.grow-row').length,
               icons: document.querySelectorAll('.grow-row .fi').length, hero: (document.querySelector('.grow-hero h2') || {}).textContent, near: [...document.querySelectorAll('.mile')].filter(vis).length,
               fold: !!all && !all.open, prev: !!document.querySelector('.grow-mon a[aria-label="上个月"]'), next: !!document.querySelector('.grow-mon a[aria-label="下个月"]'),
               report: (document.querySelector('.grow-link') || {}).getAttribute ? document.querySelector('.grow-link').getAttribute('href') : null, wide: document.documentElement.scrollWidth > innerWidth }; }""")
    check(dev, 'my progress: eight figures and the milestones', gw['tiles'] == 8 and gw['miles'] >= 10, gw)
    # (in sight = not inside a closed fold: Chrome keeps the boxes of a folded <details>, so a height says nothing)
    # one sentence for the month, seven rows with an icon each, the three nearest milestones (the rest folded), the month
    # changed with the arrows (no next month from this one), the way to 周报
    check(dev, 'my progress: the month in one sentence, seven rows, three milestones in sight with the rest folded',
          gw['rows'] == 7 and gw['icons'] == 7 and ('天' in (gw['hero'] or '') or gw['hero'] == '还没有记录') and gw['near'] <= 3 and gw['fold'] and gw['prev'] and not gw['next']
          and gw['report'] == '#/report' and not gw['wide'], gw)
    pg.click('.grow-all > summary'); pg.wait_for_timeout(300)
    opened = pg.evaluate("() => [...document.querySelectorAll('.mile')].filter(e => !e.closest('details:not([open])')).length")
    pg.click('.grow-mon a[aria-label="上个月"]'); pg.wait_for_timeout(600)
    back = pg.evaluate("() => ({ next: !!document.querySelector('.grow-mon a[aria-label=\"下个月\"]'), home: !!document.querySelector('.grow-top a[href=\"#/growth\"]'), tiles: document.querySelectorAll('.gtile').length })")
    check(dev, 'my progress: 全部 opens the other milestones in place; last month has a way forward and back to this month',
          opened == gw['miles'] and back == {'next': True, 'home': True, 'tiles': 8}, (opened, back))
    # a device whose clock is in another month than the server's (abroad on the 1st, or a clock set wrong): this month
    # still has no way forward, and the month before it still has one, with the way home
    other = pg.context.new_page(); other.clock.set_fixed_time(time.time() - 40 * 86400)
    other.goto(BASE + '/#/growth'); other.wait_for_selector('.grow-mon', timeout=8000)
    js = """() => [!!document.querySelector('.grow-mon a[aria-label="下个月"]'), !!document.querySelector('.grow-top a[href="#/growth"]')]"""
    here = other.evaluate(js)
    other.click('.grow-mon a[aria-label="上个月"]'); other.wait_for_selector('.grow-top a[href="#/growth"]', timeout=8000)
    before = other.evaluate(js); other.close()
    check(dev, 'my progress on a device in another month: this month and last are still told apart', here == [False, False] and before == [True, True], (here, before))
    # 随身听，记住了多少 (第一期 2f; the figures are B2's, stood in here): under 30 checks only how many so far, never a
    # percentage; with enough, a row for each form beside the words not heard, a row with too few of its own says so,
    # and a winner is named only when both sides have 15 and are 10 points apart; nothing without the key
    def grow_with(listen):
        def handle(route):
            r = route.fetch(); j = r.json()
            if listen is not None: j['listen'] = listen
            route.fulfill(json=j)
        url = lambda u: '/api/next/growth' in u
        # a page seen before is shown from what it had: a reload asks again
        pg.route(url, handle); go(pg, '#/growth'); pg.reload(wait_until='networkidle'); settle(pg); pg.wait_for_selector('.grow-mon', timeout=8000); pg.wait_for_timeout(500)
        out = pg.evaluate("""() => { const b = document.querySelector('.grow-listen'); return b ? { text: b.textContent.replace(/\\s+/g, ' ').trim(), rows: [...b.querySelectorAll('.gl-row')].map(r => r.textContent.replace(/\\s+/g, ' ').trim()),
          bars: [...b.querySelectorAll('.vbar i')].map(i => i.dataset.w), sideways: document.documentElement.scrollWidth > innerWidth } : null; }""")
        pg.unroute(url)
        return out
    none = grow_with(None)
    few = grow_with({'heard': {'days': 3, 'minutes': 32}, 'probes': 12, 'need': 30, 'enough': False, 'forms': [{'key': 'recall', 'label': '回想练习', 'n': 9, 'right': 7}], 'control': {'n': 3, 'right': 1}})
    full = grow_with({'heard': {'days': 14, 'minutes': 190}, 'probes': 46, 'need': 30, 'enough': True,
                      'forms': [{'key': 'recall', 'label': '回想练习', 'n': 25, 'right': 18}, {'key': 'story', 'label': '故事', 'n': 6, 'right': 5}], 'control': {'n': 15, 'right': 9}})
    check(dev, '我的进步: without the figures there is no 随身听 block', none is None, none)
    check(dev, '我的进步, 随身听 under 30 checks: 还在攒数据 with the count and a bar, no percentage anywhere',
          bool(few) and '还在攒数据：抽查了 12 次，到 30 次再告诉你。' in few['text'] and '近半年听了 3 天 · 32 分钟' in few['text'] and '%' not in few['text'] and few['bars'] == ['40'] and not few['sideways'], few)
    check(dev, '我的进步, 随身听 with enough: 单词回想 72% beside 没听过 60%, a form with 6 checks says 次数还少, the winner named (15 each, 12 points apart), the count and 语流估算',
          bool(full) and full['rows'] == ['单词回想第二天 72%', '故事次数还少', '没听过、只在桌前背的第二天 60%'] and '单词回想对你管用。' in full['text'] and '按 46 次抽查算（语流估算）。' in full['text']
          and '近半年听了 14 天 · 3 小时 10 分' in full['text'] and full['bars'] == ['72', '0', '60'] and not full['sideways'], full)

    # ---- ability radar: set goals, take the reading check, the radar draws the skill against the goal
    go(pg, '#/radar/goals')
    pg.click('[data-all="B2"]'); pg.wait_for_timeout(150); pg.click('[data-d="speaking"][data-l="B1"]'); pg.wait_for_timeout(150)
    pg.click('#gSave'); pg.wait_for_selector('.rdr', timeout=8000); pg.wait_for_timeout(300)
    go(pg, '#/radar/test/reading')
    check(dev, 'radar: the reading passage\'s title carries no AI mark (marks off)', pg.evaluate("!document.querySelector('#view h2 .ai-mark')"))
    for _ in range(3):
        if not pg.query_selector('#aNext'):
            break
        for box in range(2):
            pg.click(f'.gq >> nth={box} >> .ans >> nth=0')
        pg.click('#aNext'); pg.wait_for_timeout(600)
    h = pg.text_content('#view h1') or ''
    check(dev, 'radar: the reading check ends with a level and a score', '分' in h and '约' in h, h)
    if dev == 'phone':
        # the listening check without a recording: the server's natural voice sentence by sentence (the whole passage
        # at once took 10 s and more before a sound, and fell back to the browser voice past 1500 characters, unsaid);
        # ✕ on the player counts as a play heard, the questions then shown
        asked = []
        on_req = lambda q: asked.append((q.post_data_json or {}).get('text')) if q.url.endswith('/api/next/tts') and q.method == 'POST' else None
        pg.on('request', on_req)
        go(pg, '#/radar/test/listening'); pg.wait_for_selector('#aPlay')
        pg.evaluate("""() => { window.__rspeaks = []; if (window.speechSynthesis) { const s = speechSynthesis.speak.bind(speechSynthesis);
          speechSynthesis.speak = u => { window.__rspeaks.push(u && u.text); return s(u); }; } }""")
        pg.click('#aPlay'); pg.wait_for_selector('.mini-player:not([hidden])', timeout=8000)
        pg.wait_for_timeout(1500)
        got = pg.evaluate("() => ({ speaks: window.__rspeaks.slice(), btn: document.getElementById('aPlay').textContent, status: document.getElementById('aNote').getAttribute('role') })")
        pg.remove_listener('request', on_req)
        check(dev, 'radar: assessment player stays expanded without study controls',
              pg.is_visible('.mini-player .close') and not pg.is_visible('.mini-player .mp-collapse')
              and not pg.is_visible('.mp-toolbar') and not pg.is_visible('body.mp-collapsed'))
        check(dev, 'radar: no 「录音由 AI 合成」 line above the player (marks off)', pg.evaluate("!document.querySelector('#view .ai-voice-note')"))
        check(dev, 'radar: listening without a recording is the server voice sentence by sentence, not the browser voice, a status line for the wait',
              len(asked) >= 2 and all(t and len(t) < 300 and not re.search(r'[.!?]\s+[A-Z]', t[:-1]) for t in asked) and not got['speaks'] and got['status'] == 'status', (asked[:3], got))
        pg.click('.mini-player .close'); pg.wait_for_timeout(300)
        after = pg.evaluate("() => ({ qs: !document.getElementById('aQs').hidden, plays: document.getElementById('aPlays').textContent, btn: document.getElementById('aPlay').textContent, off: document.getElementById('aPlay').disabled })")
        check(dev, 'radar: ✕ on the player counts as one play: the questions show, 再听一遍 left', after['qs'] and after['plays'] == '已听 1 / 2 遍' and '再听一遍' in after['btn'] and not after['off'], after)
    go(pg, '#/radar'); pg.wait_for_timeout(900)
    # the radar as one part (48-radar.js radarChart): six names around it, each a link to that skill's check; a skill with
    # no score says 去测, one with a score shows it and has a dot; one green button, on the first screen above the tab bar
    rd = pg.evaluate("""() => { const names = [...document.querySelectorAll('.rdr-ax')], go = document.getElementById('radarGo'), tabs = document.querySelector('nav.tabs');
      const box = e => e.getBoundingClientRect(), shown = e => !!e && getComputedStyle(e).display !== 'none' && box(e).height > 0;
      const green = getComputedStyle(go).backgroundColor;
      return { hrefs: names.map(a => a.getAttribute('href')), small: names.map(a => a.querySelector('small').textContent), tap: names.map(a => Math.round(Math.min(box(a).width, box(a).height))),
        dots: document.querySelectorAll('.rdr .dt').length, shown: document.querySelector('.rdr .cur').classList.contains('on'), rows: document.querySelectorAll('.rdim').length,
        go: go.textContent, goBottom: Math.round(box(go).bottom), floor: shown(tabs) && getComputedStyle(tabs).position === 'fixed' && box(tabs).top > innerHeight / 2 ? Math.round(box(tabs).top) : innerHeight,
        greens: [...document.querySelectorAll('#view a, #view button')].filter(e => shown(e) && getComputedStyle(e).backgroundColor === green).length,
        wide: document.documentElement.scrollWidth > innerWidth }; }""")
    tests = ['#/radar/test/listening', '#/radar/test/reading', '#/vocab/test', '#/placement', '#/radar/test/speaking', '#/radar/test/writing']
    check(dev, 'radar: six names around the radar, each a link to its own check, 去测 or the score under it, 44px to tap',
          rd['hrefs'] == tests and all(re.fullmatch(r'去测|\d{1,3}', t) for t in rd['small']) and min(rd['tap'] or [0]) >= 44, rd)
    check(dev, 'radar: the measured skill is drawn (a dot on it), six rows under it', rd['dots'] >= 1 and rd['dots'] == sum(t != '去测' for t in rd['small']) and rd['shown'] and rd['rows'] == 6, rd)
    # an upright phone shows the title, the radar and the button without scrolling (a phone on its side and wider screens are not held to it)
    first = rd['goBottom'] <= rd['floor'] if dev in ('phone', 'phone-360') else True
    check(dev, 'radar: one green button, on the first screen above the tab bar, nothing wider than the screen', rd['greens'] == 1 and first and not rd['wide'], rd)
    # 每一项 (the list under the radar): no two links take the same spot, the invisible 44 px of 99-tap.css counted
    # (B8's device run, 2026-12-15: 去测 and 「差距最大：…」 under it shared 15 px)
    lap = pg.evaluate("""() => { const hit = e => { const r = e.getBoundingClientRect(), p = getComputedStyle(e, '::after'), on = p.content !== 'none' && p.position === 'absolute';
        const w = Math.max(r.width, on ? parseFloat(p.minWidth) || 0 : 0), h = Math.max(r.height, on ? parseFloat(p.minHeight) || 0 : 0), x = r.left + r.width / 2, y = r.top + r.height / 2;
        return { n: e.textContent.trim().slice(0, 8), l: x - w / 2, t: y - h / 2, r: x + w / 2, b: y + h / 2 }; };
      const ls = [...document.querySelectorAll('.radar-each a')].filter(e => e.offsetParent !== null).map(hit), over = [];
      ls.forEach((a, i) => ls.slice(i + 1).forEach(b => { const x = Math.min(a.r, b.r) - Math.max(a.l, b.l), y = Math.min(a.b, b.b) - Math.max(a.t, b.t);
        if (x > 0.5 && y > 0.5) over.push(a.n + ' × ' + b.n + ' ' + Math.round(x) + 'x' + Math.round(y)); }));
      const each = document.querySelector('.radar-each');
      return { shown: !!each && each.offsetParent !== null, links: ls.length, over }; }""")
    # a tablet shows its own rows instead of this list (99-zz-tablet-b5.css): nothing to measure there
    check(dev, 'radar: in 每一项 no two links share a tap area', lap['over'] == [] and (lap['links'] >= 7 if lap['shown'] else dev not in ('phone', 'phone-land', 'desktop')), lap)
    if dev == 'tablet':
        # 平板第 5 批 (48-radar.js radarSide, 99-zz-tablet-b5.css): three figures by the radar, the six skills a row each (a line
        # on the bar where the goal is, 去测 / 重测 56 high), and the one solid button is the tablet's; the phone's button and list give way
        rt = pg.evaluate("""() => { const box = e => e.getBoundingClientRect(), shown = e => !!e && box(e).height > 0, btn = document.querySelector('.rd-btn'), radar = box(document.querySelector('.radar-card'));
          return { stats: [...document.querySelectorAll('.rd-stat')].filter(shown).length, rows: document.querySelectorAll('.rd-six .rd-row').length, bars: [...document.querySelectorAll('.rd-bar')].filter(shown).length,
            go: [...document.querySelectorAll('.rd-go')].map(a => [a.textContent, Math.round(box(a).height)]), btn: shown(btn) ? [btn.textContent.slice(0, 2), Math.round(box(btn).height), btn.getAttribute('href')] : null,
            beside: [...document.querySelectorAll('.rd-stat')].every(x => box(x).left >= radar.right - 1), phone: [document.getElementById('radarGo'), document.querySelector('.radar-each')].filter(shown).length }; }""")
        check(dev, '能力 on a tablet: three figures beside the radar, six rows each with 去测 or 重测 56 high, one solid button to a check; the phone\'s button and list are not shown',
              rt['stats'] == 3 and rt['rows'] == 6 and rt['bars'] == 6 and len(rt['go']) == 6 and all(re.fullmatch(r'去测|重测|该测了', t) and h >= 56 for t, h in rt['go'])
              and rt['btn'] and rt['btn'][1] >= 56 and rt['btn'][2].startswith('#/') and rt['beside'] and rt['phone'] == 0, rt)
        tip = pg.evaluate("() => { const a = document.querySelector('a.rd-next-t'), g = document.querySelector('.rd-h .radar-goals').getBoundingClientRect(); return { href: a && a.getAttribute('href'), tip: a && (a.querySelector('.rd-tip') || {}).textContent, h: a && Math.round(a.getBoundingClientRect().height), goals: Math.round(g.height) }; }")
        check(dev, '能力 on a tablet: beside the button, the practice suggested for the weakest skill is a link 56 high; 调整目标 56 high too',
              tip['goals'] >= 56 and (tip['href'] is None or (tip['href'].startswith('#/') and tip['tip'] and tip['h'] >= 56)), tip)
    else:
        off = pg.evaluate("() => ['.rd-stats', '.rd-right', '.rd-btn'].filter(s => { const e = document.querySelector(s); return e && e.getClientRects().length; })")
        check(dev, 'radar: the tablet\'s figures, rows and button are not shown here', off == [] and pg.is_visible('#radarGo'), off)
    pg.click('.rdr-ax.k1'); pg.wait_for_timeout(500)
    check(dev, 'radar: a tap on 「阅读」 on the radar opens the reading check', pg.evaluate('location.hash') == '#/radar/test/reading', pg.evaluate('location.hash'))
    go(pg, '#/radar'); pg.wait_for_timeout(600)
    pg.evaluate("document.getElementById('abFold').open = true"); pg.wait_for_selector('#abFold .ab', timeout=5000)
    check(dev, 'radar: the folded estimate from practice lists 8 skills (was 能力画像 on 我的)', pg.evaluate("() => document.querySelectorAll('#abFold .ab').length") == 8)
    go(pg, '#/radar/test/writing')
    pg.fill('#aText', 'I would like to learn to cook because I live alone now and I want to eat better food every day. ' * 3)
    pg.click('#aGo'); pg.wait_for_timeout(1200)
    h = pg.text_content('#view h1') or ''
    check(dev, 'radar: a short text is judged and recorded', '约 B1' in h, h)

    # ---- 学习目标和水平 (the start page from 我的): goals two across on phones, three on wide screens; 保存 reachable
    go(pg, '#/welcome/edit')
    cols = pg.evaluate("() => getComputedStyle(document.querySelector('.wg-goals')).gridTemplateColumns.split(' ').length")
    check(dev, 'welcome: goals in 2 columns on phones, 3 on wide screens', cols == (2 if opts['viewport']['width'] < 768 else 3), cols)
    nb = pg.evaluate("() => { const b = document.getElementById('wgGo'); b.scrollIntoView({ block: 'center' }); const r = b.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.bottom), innerHeight]; }")
    check(dev, 'welcome: 保存 can be brought on screen above the tabs', nb[0] >= 0 and nb[1] <= nb[2], nb)

    # ---- account email, exam word lists, import topic
    # 我的 (B9's batch 1): 账号和隐私 and 帮助 are folds; on #/me both are shut, #/me/account opens its own (the guide's link)
    # A tablet (平板第 5 批, 81-me.js PANE): the list on the left has every group open, no folds, and the row tapped opens in
    # the column on the right, not in a sheet; 使用习惯 is open there to begin with (it fills the column); a 键盘快捷键 row lists the keys
    go(pg, '#/me'); pg.reload(); settle(pg); pg.wait_for_timeout(300)  # a fold opened earlier stays open while the page lives
    shut = pg.evaluate("() => [...document.querySelectorAll('#view details.me-fold')].map(d => [d.dataset.fold, d.open])")
    box = me_box(pg)
    if dev == 'tablet':
        tb = pg.evaluate("""() => { const p = document.getElementById('mePane'), l = document.querySelector('.me-main').getBoundingClientRect(), r = p.getBoundingClientRect(), on = [...document.querySelectorAll('.me-cols .me-on')];
          return { title: (p.querySelector('h1,h2') || {}).textContent, on: on.map(e => e.id || e.getAttribute('href')), fill: Math.round(100 * (p.firstElementChild ? p.firstElementChild.getBoundingClientRect().bottom : 0) / innerHeight), right: r.left >= l.right && r.width > l.width, sheet: !document.getElementById('sheet').hidden,
            x: [...p.querySelectorAll('button[data-close]')].filter(b => getComputedStyle(b).display !== 'none').length, keys: getComputedStyle(document.getElementById('meKeys')).display !== 'none',
            low: [...document.querySelectorAll('.me-main .grow, .me-side .grow, .me-main .me-tile')].filter(e => e.getBoundingClientRect().height < 56).length, wide: document.documentElement.scrollWidth > innerWidth }; }""")
        # upright, 账号和隐私 starts folded as on a phone (A0 2026-12-15: 退出登录 not two screens down); 帮助 is a heading
        check(dev, 'me on a tablet: 帮助 open on the left, 账号和隐私 folded (upright), 使用习惯 open on the right with its row lit (the column is not left bare), no sheet and no ✕, rows 56 high',
              box == '#mePane' and shut == [['account', False], ['help', True]] and not pg.is_visible('#chPw') and pg.is_visible('[data-tap="me-guide"]') and tb['title'] == '使用习惯' and tb['on'] == ['#/me/habits'] and tb['fill'] >= 55
              and tb['right'] and not tb['sheet'] and tb['x'] == 0 and tb['keys'] and tb['low'] == 0 and not tb['wide'], (box, shut, tb))
        pg.click('#meKeys'); pg.wait_for_selector('#mePane dl.keys', timeout=4000)
        keys = pg.evaluate("() => [document.querySelector('#mePane h2').textContent, document.querySelectorAll('#mePane dl.keys dt').length, [...document.querySelectorAll('.me-cols .me-on')].map(e => e.id), !document.getElementById('sheet').hidden]")
        check(dev, 'me on a tablet: 键盘快捷键 lists the keys on the right', keys[0] == '键盘快捷键' and keys[1] >= 10 and keys[2] == ['meKeys'] and not keys[3], keys)
        # only what a row of 我的 opens goes to the column (the shell's owner, 2026-12-09): the same list from the ? key, and a
        # sheet that is no row's (了解更多) right after a tap on a row that opened nothing, are sheets as everywhere
        ME_PANE = """() => { const p = document.getElementById('mePane'), sh = document.getElementById('sheet'), a = document.activeElement, t = el => (el.querySelector('#sheetTitle,#paneTitle') || {}).textContent || '';
          return { pane: t(p), sheet: sh.hidden ? null : t(sh), ids: document.querySelectorAll('#sheetTitle').length, h1: document.querySelectorAll('#view h1').length, on: [...document.querySelectorAll('.me-cols .me-on')].map(e => e.id), act: a ? a.tagName + '#' + a.id : '', field: !!a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName),
            nested: !!p.querySelector('[data-nested]'), close: [...p.querySelectorAll('button[data-close]')].filter(b => getComputedStyle(b).display !== 'none').length }; }"""
        pg.click('#meHabit'); pg.wait_for_selector('#mePane [data-goal]', timeout=4000)
        pg.keyboard.press('?'); pg.wait_for_timeout(300); q = pg.evaluate(ME_PANE)
        check(dev, 'me on a tablet: the ? key opens its list as a sheet, the column stays on 每周目标; one #sheetTitle on the page', q['sheet'] == '键盘快捷键' and q['pane'] == '每周目标' and q['on'] == ['meHabit'] and q['ids'] == 1, q)
        pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
        pg.evaluate("document.getElementById('meMore').onclick = null"); pg.click('#meMore'); pg.evaluate("document.getElementById('mePersInfo').click()"); pg.wait_for_timeout(300); q = pg.evaluate(ME_PANE)
        check(dev, 'me on a tablet: a sheet that is not a row\'s (了解更多) stays a sheet right after a tap on a row', q['sheet'] == '按我的学习记录推荐' and q['pane'] == '每周目标', q)
        pg.click('#sheetCard [data-close]'); pg.wait_for_timeout(300); q = pg.evaluate(ME_PANE)
        check(dev, 'me on a tablet: closing that sheet leaves the column as it was', q['sheet'] is None and q['pane'] == '每周目标' and q['on'] == ['meHabit'], q)
        # 修改密码 opened by a tap: no field focused (a finger would get the keyboard over the page); 账号和隐私 is folded at
        # first (A0 2026-12-15), so it is tapped open first; it stays open from here on
        pg.click('#meFold-account summary'); pg.wait_for_timeout(300)
        pg.click('#chPw'); pg.wait_for_selector('#mePane #cp', timeout=4000); q = pg.evaluate(ME_PANE)
        check(dev, 'me on a tablet: 修改密码 opens in the column, focus on the column itself (no field), nothing to close', q['pane'] == '修改密码' and not q['field'] and q['act'] == 'DIV#' and q['close'] == 0 and not q['nested'] and q['sheet'] is None, q)
        # what is opened from inside the column has its 完成, which leads back to the row's own; focus back on the row
        pg.click('#meRemind'); pg.wait_for_selector('#mePane #rmMailW, #mePane #rmMail', timeout=4000)
        pg.click('#mePane #rmMailW, #mePane #rmMail'); pg.wait_for_function("() => (document.querySelector('#mePane #paneTitle') || {}).textContent === '每周进度邮件'", timeout=4000); q = pg.evaluate(ME_PANE)
        check(dev, 'me on a tablet: 每周进度邮件 from inside the column opens there, 提醒 still lit, one button back', q['nested'] and q['close'] == 1 and q['on'] == ['meRemind'] and q['sheet'] is None, q)
        pg.click('#mePane button[data-close]'); pg.wait_for_function("() => (document.querySelector('#mePane #paneTitle') || {}).textContent === '提醒和每周邮件'", timeout=4000); pg.wait_for_timeout(200); q = pg.evaluate(ME_PANE)
        check(dev, 'me on a tablet: that button leads back to 提醒和每周邮件, focus on its row', not q['nested'] and q['close'] == 0 and q['act'] == 'BUTTON#meRemind' and q['sheet'] is None, q)
        # a review, 2026-12-09. An answer that comes late goes under its own row or nowhere: never under the row tapped
        # since, never a sheet over another page (no time window: the tap itself says where)
        # the answer is held until the second thing has been done (a sleep in the handler would hold the test itself)
        held = []
        def late(route): held.append(route)
        def let_go():
            n = len(held)
            while held: held.pop(0).continue_()
            pg.wait_for_timeout(900); return n
        if pg.query_selector('#meAi'):
            pg.route('**/api/account/ai*', late)
            pg.click('#meAi'); pg.wait_for_timeout(250); pg.click('#meHabit'); pg.wait_for_timeout(300); n = let_go(); q = pg.evaluate(ME_PANE)
            check(dev, 'me on a tablet: AI 用量 still waiting when 每周目标 is tapped: 每周目标 stays, the late answer is dropped', n >= 1 and q['pane'] == '每周目标' and q['on'] == ['meHabit'] and q['sheet'] is None and not q['nested'], (n, q))
            pg.click('#meAi'); pg.wait_for_timeout(250); pg.evaluate("location.hash = '#/practice'"); pg.wait_for_timeout(300); n = let_go()
            check(dev, 'me on a tablet: AI 用量 still waiting when the page is left: nothing opens over the other page', n >= 1 and pg.evaluate("document.getElementById('sheet').hidden && location.hash === '#/practice'"), n)
            pg.unroute('**/api/account/ai*'); go(pg, '#/me'); pg.wait_for_timeout(600)
        pg.route('**/api/account/list*', late)
        pg.click('#meSwitch'); pg.wait_for_timeout(250); pg.evaluate("location.hash = '#/'"); pg.wait_for_timeout(300); n = let_go(); pg.wait_for_timeout(500)
        check(dev, 'me on a tablet: 切换账号 still waiting when the page changes (as a switch does): no sheet over 今日', n >= 1 and pg.evaluate("document.getElementById('sheet').hidden && location.hash === '#/'"), n)
        # the second review, 2026-12-09: the row the page opens itself on coming to 我的 is not counted as a tap; a tap is
        pg.unroute('**/api/account/list*'); taps = []
        seen = lambda r: taps.append(r.post_data or '') if r.url.endswith('/api/next/tap') else None
        pg.on('request', seen); go(pg, '#/practice'); go(pg, '#/me'); pg.wait_for_timeout(900); keys = lambda: [k for k in (json.loads(t or '{}').get('k', '') for t in taps) if k.startswith('me-')]; auto = keys()
        pg.click('#meRemind'); pg.wait_for_timeout(500); pg.remove_listener('request', seen)
        check(dev, 'me on a tablet: the row opened by the page itself sends no tap, the row tapped sends its own', auto == [] and keys() == ['me-remind'], (auto, taps))
        pg.unroute('**/api/account/list*'); go(pg, '#/me'); pg.wait_for_timeout(900)
        pg.click('#meSwitch'); pg.wait_for_function("() => (document.querySelector('#mePane #paneTitle') || {}).textContent === '切换账号'", timeout=4000); q = pg.evaluate(ME_PANE)
        check(dev, 'me on a tablet: 切换账号 by its row opens in the column', q['on'] == ['meSwitch'] and q['sheet'] is None, q)
        # back on 我的: the row opened last is open again, also one that cannot be tapped the moment the page is drawn (邮箱
        # waits for the account's answer); 修改密码 is not opened by itself
        if pg.evaluate("!document.getElementById('bindMail').disabled"):
            pg.click('#bindMail'); pg.wait_for_function("() => /邮箱/.test((document.querySelector('#mePane #paneTitle') || {}).textContent || '')", timeout=4000)
            go(pg, '#/practice'); pg.wait_for_timeout(300); go(pg, '#/me'); pg.wait_for_timeout(900); q = pg.evaluate(ME_PANE)
            check(dev, 'me on a tablet: back on 我的 with 邮箱 open last: 邮箱 again, not an empty column', '邮箱' in q['pane'] and q['on'] == ['bindMail'] and q['sheet'] is None, q)
        pg.click('#chPw'); pg.wait_for_selector('#mePane #cp', timeout=4000)
        go(pg, '#/practice'); pg.wait_for_timeout(300); go(pg, '#/me'); pg.wait_for_timeout(900); q = pg.evaluate(ME_PANE)
        check(dev, 'me on a tablet: back on 我的 with 修改密码 open last: 使用习惯, not the password form again', q['pane'] == '使用习惯' and q['on'] == [''], q)
        # 使用习惯 on the right: a heading of the column (the page keeps one h1), every switch 56 to tap, and its row on the
        # left says what is chosen now
        pg.click('.me-side a[href="#/me/habits"]'); pg.wait_for_selector('#mePane .hb-grid', timeout=4000); q = pg.evaluate(ME_PANE)
        hb = pg.evaluate("""() => { const row = () => document.querySelector('.me-side a[href="#/me/habits"] .v').textContent, was = row();
          const low = [...document.querySelectorAll('#mePane button, #mePane a')].filter(b => b.getClientRects().length).map(b => { const x = getComputedStyle(b, '::after'), more = x.content !== 'none' && x.position === 'absolute' ? -(parseFloat(x.top) || 0) - (parseFloat(x.bottom) || 0) : 0;
            return [b.textContent.trim().slice(0, 8), Math.round(b.getBoundingClientRect().height + more)]; }).filter(x => x[1] < 56);
          document.querySelector('#mePane [data-hb=look][aria-checked=false]').click(); const now = row();
          document.querySelector('#mePane [data-hb=look][data-v=std]').click(); return { was, now, back: row(), low }; }""")
        check(dev, 'me on a tablet: 使用习惯 opens on the right under one h1, its switches 56 to tap', q['pane'] == '使用习惯' and q['h1'] == 1 and q['sheet'] is None and pg.evaluate('location.hash') == '#/me' and not hb['low'], (q, hb['low']))
        check(dev, 'me on a tablet: 显示 changed on the right, the row on the left says so at once', hb['was'] != hb['now'] and hb['back'] == hb['was'], hb)
        # 帮助 is a heading there: not a Tab stop, and a click does not fold it; 账号和隐私 (upright) a fold a tap opens
        pg.evaluate("document.querySelector('#meFold-help summary').click()"); pg.wait_for_timeout(300)
        fs = pg.evaluate("() => [...document.querySelectorAll('#view details.me-fold')].map(d => [d.open, d.querySelector('summary').getAttribute('tabindex')])")
        check(dev, 'me on a tablet: 帮助 stays open and is no Tab stop; 账号和隐私, tapped open above, is still open and is one', fs == [[True, None], [True, '-1']] and pg.is_visible('#chPw'), fs)
        # 常用 under who (A0 2026-12-15): 设置、AI 用量、切换账号、退出登录 on the first screen
        qk = pg.evaluate("() => [...document.querySelectorAll('.me-quick .me-q')].filter(b => b.getBoundingClientRect().bottom <= innerHeight).map(b => b.textContent.trim())")
        check(dev, 'me on a tablet: 设置、AI 用量、切换账号、退出登录 on the first screen', qk == ['设置', 'AI 用量', '切换账号', '退出登录'], qk)
        # turned with a form half filled in: nothing is drawn again; at a phone's width the form goes on in a sheet
        vp = pg.viewport_size
        pg.click('#chPw'); pg.wait_for_selector('#mePane #cp', timeout=4000); pg.fill('#cp [name=old]', 'old one'); pg.fill('#cp [name=new]', 'half typed'); pg.focus('#cp [name=new]')
        typed = "() => { const f = document.getElementById('cp'), a = document.activeElement; return f ? [f.old.value, f.new.value, a ? a.name || '' : '', f.closest('#mePane') ? 'column' : f.closest('#sheetCard') ? 'sheet' : '?'] : null; }"
        pg.set_viewport_size({'width': 1180, 'height': 820}); pg.wait_for_timeout(500); t1 = pg.evaluate(typed)
        pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(600); t2 = pg.evaluate(typed); q = pg.evaluate(ME_PANE)
        pg.set_viewport_size(vp); pg.wait_for_timeout(600); t3 = pg.evaluate(typed); q3 = pg.evaluate(ME_PANE); forms = pg.evaluate("document.querySelectorAll('#cp').length")
        check(dev, 'me on a tablet: wide again with that sheet open: the same form is back in the column with what was typed, no sheet, one form on the page',
              t3 == ['old one', 'half typed', 'new', 'column'] and q3['sheet'] is None and q3['pane'] == '修改密码' and forms == 1, (t3, q3, forms))
        # narrow once more: the sheet closed, a row tapped opens its sheet as on a phone (not lost to a column that is not there)
        pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(600)
        pg.keyboard.press('Escape'); pg.wait_for_timeout(400); pg.click('#meHabit'); pg.wait_for_timeout(500); narrow = pg.evaluate(ME_PANE)
        pg.set_viewport_size(vp); pg.wait_for_timeout(600); q3 = pg.evaluate(ME_PANE)
        fs = pg.evaluate("() => [...document.querySelectorAll('#view details.me-fold')].map(d => d.open)")
        check(dev, 'me on a tablet: turned sideways with 修改密码 half filled in: the same column, what was typed and the cursor kept', t1 == ['old one', 'half typed', 'new', 'column'], t1)
        check(dev, 'me on a tablet: narrowed to a phone\'s width: the form goes on in a sheet with what was typed, one #sheetTitle', t2 == ['old one', 'half typed', 'new', 'sheet'] and q['sheet'] == '修改密码' and q['ids'] == 1, (t2, q))
        check(dev, 'me on a tablet: still narrow, a row tapped opens its sheet as on a phone', narrow['sheet'] == '每周目标' and narrow['pane'] == '', narrow)
        check(dev, 'me on a tablet: wide again with that sheet open: the sheet stays, the groups are open and the column is filled behind it',
              q3['sheet'] == '每周目标' and fs == [True, True] and q3['pane'] != '' and q3['ids'] == 1, (fs, q3))
        pg.keyboard.press('Escape'); pg.wait_for_timeout(400)
        check(dev, 'me on a tablet: that sheet closed, the column is there', pg.evaluate("document.getElementById('sheet').hidden") and pg.evaluate(ME_PANE)['pane'] != '')
    else:
        check(dev, 'me: 账号和隐私 and 帮助 are two folds, shut until tapped', shut == [['account', False], ['help', False]] and not pg.is_visible('#chPw'), shut)
        check(dev, 'me: no column on the right, no 键盘快捷键 row', box == '#sheetCard' and not pg.is_visible('#meKeys') and not pg.is_visible('#mePane'), box)
        qk = pg.evaluate("() => [...document.querySelectorAll('.me-quick .me-q')].filter(b => b.getBoundingClientRect().bottom <= innerHeight).map(b => b.textContent.trim())")
        check(dev, 'me: 设置、AI 用量、切换账号、退出登录 on the first screen (A0 2026-12-15)', qk == ['设置', 'AI 用量', '切换账号', '退出登录'], qk)
        pg.click('#meFold-help summary'); pg.wait_for_timeout(300)
        check(dev, 'me: a tap on 帮助 opens it in place', pg.is_visible('[data-tap="me-guide"]') and not pg.is_visible('#chPw'))
    go(pg, '#/me/account'); pg.wait_for_function("() => !document.querySelector('#acctEmail .spin')", timeout=5000)
    check(dev, 'me: email row says whether one is bound', len((pg.text_content('#acctEmail') or '').strip()) > 0, pg.text_content('#acctEmail'))
    # ---- account and security: change the password (the eye shows what was typed; a mismatch is said at once)
    check(dev, 'me: account card offers change password and sign out everywhere', pg.is_visible('#chPw') and pg.is_visible('#outAll'))
    me = pg.evaluate("""tablet => ({groups: [...document.querySelectorAll('#view .me-sec > .me-h')].map(h => h.textContent), tiles: [...document.querySelectorAll('#view .me-tile b')].map(b => b.textContent),
      folds: [...document.querySelectorAll('#view details.me-fold')].map(d => [d.querySelector('.fold-n').textContent, d.querySelector('.fold-v').textContent, d.open, getComputedStyle(d.querySelector('.fold-n')).color === getComputedStyle(document.querySelector(tablet ? '.me-sec > .me-h' : '#meVoice .t')).color]),
      account: [...document.querySelectorAll('#meFold-account .grow .t')].map(t => t.textContent), icons: [...document.querySelectorAll('.me-list > .grow')].every(r => r.querySelector('.fi-tile')),
      ability: !!document.querySelector('#view #ability'), out: !!document.querySelector('#view #out'), classic: /经典版|classic/.test(document.getElementById('view').innerHTML)})""", dev == 'tablet')  # a tablet: the folds' names are group headings (the grey of 进步 and 设置)
    check(dev, 'me: 进步 (four tiles, 练习记录 the fourth) and 设置 (an icon on every row), then the folds 账号和隐私 (open from #/me/account) and 帮助 (still open from the tap), then 退出登录; no ability card, no way to the classic site',
          me['groups'] == ['进步', '设置'] and me['tiles'] == ['我的进步', '周报', '错题本', '练习记录'] and me['icons'] and not me['ability'] and me['out'] and not me['classic']
          and me['folds'] == [['账号和隐私', '导出、注销、数据存放', True, True], ['帮助', '指南、隐私说明、反馈', True, True]], me)  # 帮助: opened above, still open
    check(dev, 'me: 账号和隐私 has its ten rows, 切换账号 first, 隐私说明 next to 用户协议 (D2)', me['account'] == ['切换账号', '邮箱', '修改密码', '退出所有设备', '年龄段', '数据存放', '用户协议', '隐私说明', '导出我的数据', '注销账号'], me['account'])
    close = "(document.querySelector('#sheet [data-close]') || { click() {} }).click()"  # a tablet's column has nothing to close
    pg.click('#meVoice'); pg.wait_for_selector(box + ' [data-voice]', timeout=4000)
    vc = pg.evaluate("""box => { const seen = e => e.getBoundingClientRect().height > 0, cards = [...document.querySelectorAll(box + ' .mv-card')];
      return { cards: cards.filter(c => getComputedStyle(c).display !== 'contents').length, voices: document.querySelectorAll(box + ' [data-voice]').length, keys: document.querySelectorAll(box + ' [data-try]').length,
               tries: [...document.querySelectorAll(box + ' [data-try]')].filter(seen).length, low: [...document.querySelectorAll(box + ' [data-try]')].filter(e => seen(e) && e.getBoundingClientRect().height < 56).length,
               on: cards.filter(c => c.classList.contains('on')).map(c => c.querySelector('[data-voice]').dataset.voice), now: [...document.querySelectorAll(box + ' .mv-now')].filter(seen).length,
               row: new Set(cards.map(c => Math.round(c.getBoundingClientRect().top))).size }; }""", box)
    if dev == 'tablet':  # B8, 2026-12-09: a card a voice with 试听 on it, the one in use marked (upright two by two)
        check(dev, 'me on a tablet: 朗读声音 is four cards two by two, each with 试听 (56 to tap), the one in use marked 正在用',
              vc['cards'] == 4 and vc['voices'] == 4 and vc['tries'] == vc['keys'] and vc['low'] == 0 and vc['on'] == ['us-f'] and vc['now'] == 1 and vc['row'] == 2, vc)
        # Exercise the same narrow tracks as four landscape cards without triggering a viewport rerender.
        layout = pg.evaluate("""box => {
          const sample = document.querySelector(box + ' .mv-cards').cloneNode(true);
          sample.style.cssText = 'position:fixed;left:0;top:0;width:492px;grid-template-columns:repeat(4,minmax(0,1fr));visibility:hidden;--t-body:17.5px;--t-note:14.5px';
          document.querySelector(box).append(sample);
          try {
            const card = sample.querySelector('.mv-card.on'), voice = card.querySelector('[data-voice]'), now = card.querySelector('.mv-now');
            return [['美音 · 女', '正在用'], ['American · female', 'In use']].map(([label, status]) => {
              voice.textContent = label; now.textContent = status;
              const range = document.createRange(); range.selectNodeContents(voice);
              const n = now.getBoundingClientRect();
              return n.height > 0 && card.scrollWidth <= card.clientWidth &&
                [...range.getClientRects()].every(t => t.bottom <= n.top || t.top >= n.bottom || t.right <= n.left || t.left >= n.right) &&
                [...card.querySelectorAll('button')].every(b => b.offsetWidth >= 56 && b.offsetHeight >= 56);
            });
          } finally { sample.remove(); }
        }""", box)
        check(dev, 'me: large Chinese and English voice labels clear the active marker in four narrow columns', all(layout), layout)
        if vc['keys']:
            pg.click(box + ' [data-try="uk-f"]'); pg.wait_for_timeout(300)
            check(dev, 'me on a tablet: 试听 does not choose the voice', pg.evaluate("box => [...document.querySelectorAll(box + ' .mv-card.on [data-voice]')].map(b => b.dataset.voice)", box) == ['us-f'] and '美音 · 女' in (pg.text_content('#meVoiceV') or ''))
    else:
        check(dev, 'me: 朗读声音 in a sheet is its four chips as before (no cards, no 试听)', vc['cards'] == 0 and vc['voices'] == 4 and vc['tries'] == 0 and vc['now'] == 0, vc)
    pg.click(box + ' [data-voice="uk-m"]'); pg.wait_for_timeout(300)
    check(dev, 'me: the voice row opens a sheet (a tablet: in the column on the right), and the row shows the new voice',
          '英音 · 男' in (pg.text_content('#meVoiceV') or '') and pg.is_visible('#sheet') == (box == '#sheetCard'), pg.text_content('#meVoiceV'))
    pg.wait_for_selector(box + ' [data-voice="us-f"]', timeout=4000)  # a tablet draws the row again once the voice is kept
    pg.click(box + ' [data-voice="us-f"]'); pg.wait_for_timeout(200); pg.evaluate(close); pg.wait_for_timeout(300)
    pg.click('#chPw'); pg.wait_for_selector('#cp', timeout=4000)
    pg.click('#cp [data-eye] >> nth=0')
    check(dev, 'change password: the eye shows the password', pg.get_attribute('#cp [name=old]', 'type') == 'text')
    pg.fill('#cp [name=new]', 'a long new password'); pg.fill('#cp [name=again]', 'something else'); pg.click('#cp [type=submit]')
    check(dev, 'change password: a mismatch is marked on the field', pg.get_attribute('#cp [name=again]', 'aria-invalid') == 'true' and '不一样' in (pg.text_content('#cpErr') or ''))
    if dev == 'tablet':
        check(dev, 'me on a tablet: 修改密码 is open in the column, its row lit, still no sheet', pg.evaluate("() => !!document.querySelector('#mePane #cp') && document.querySelector('.me-cols .me-on').id === 'chPw' && document.getElementById('sheet').hidden"))
    pg.evaluate(close)
    # ---- 问题反馈: from 我的, a few words and a screenshot (shrunk on the page before it is sent), then 已收到
    go(pg, '#/me/help'); pg.click('[data-tap="me-feedback"]'); pg.wait_for_selector('#fbForm', timeout=5000)
    pg.click('#fbForm [data-k="broken"]')
    pg.fill('#fbText', '单词页往下滑，底部按钮跑到了中间')
    pg.set_input_files('#fbFile', files=[{'name': 'shot.png', 'mimeType': 'image/png', 'buffer': png()}])
    pg.wait_for_selector('#fbShots img', timeout=5000)
    shot = pg.evaluate("document.querySelector('#fbShots img').src.slice(0, 23)")
    pg.click('#fbSend'); pg.wait_for_selector('.fb-done', timeout=8000)
    check(dev, '问题反馈: a screenshot goes as a shrunk JPEG with the words, and 已收到 counts it',
          shot == 'data:image/jpeg;base64,' and '1 张截图' in (pg.text_content('#view') or ''), shot)
    # ---- signed out: the sign-in sheet, a forgotten password, sign-up checks said before any request
    gctx = ctx.browser.new_context(**opts, locale='zh-CN', bypass_csp=True); gp = gctx.new_page()
    gp.goto(BASE + '/#/me'); settle(gp)
    gp.click('#lg'); gp.wait_for_selector('#authForm', timeout=4000)
    tabs = gp.evaluate("() => [...document.querySelectorAll('#sheet [role=tab]')].map(b => b.textContent.trim() + (b.getAttribute('aria-selected') === 'true' ? '*' : ''))")
    check(dev, 'sign-in: 注册 and 登录 are the two tabs, one level; a device never signed in opens on 注册 (titled 注册语流, handoff 5.15)', tabs == ['注册*', '登录'] and gp.text_content('#sheetTitle') == '注册语流', tabs)
    # a device that has signed in before (the mark refreshHome sets) opens on 登录
    gp.evaluate("() => { document.querySelector('#sheet [data-close]').click(); localStorage.setItem('flow-signed-in', '1'); }"); gp.wait_for_timeout(300)
    gp.click('#lg'); gp.wait_for_selector('#authForm [name=password]', timeout=4000)
    tabs = gp.evaluate("() => [...document.querySelectorAll('#sheet [role=tab]')].map(b => b.textContent.trim() + (b.getAttribute('aria-selected') === 'true' ? '*' : ''))")
    check(dev, 'sign-in: a device signed in before opens on 登录 (titled 登录语流)', tabs == ['注册', '登录*'] and gp.text_content('#sheetTitle') == '登录语流', tabs)
    # a device signed out before the mark existed: a trace signing out keeps opens it on 登录 at once; with only accounts
    # remembered on the server it opens on 注册, does not jump, and opens on 登录 the next time
    old, known = [], {}
    gp.route('**/api/account/list', lambda r: r.fulfill(json=known))
    for trace, items in (({'flow-progress:u7': '{}'}, []), ({'flow-goal-lower': '"2026-11-02"'}, []), ({}, [{'id': 7, 'username': 'Old', 'current': False, 'teacher': False}])):
        known = {'items': items, 'staff': False}
        gp.evaluate("t => { document.querySelector('#sheet [data-close]').click(); ['flow-signed-in', 'flow-progress:u7', 'flow-goal-lower'].forEach(k => localStorage.removeItem(k)); Object.keys(t).forEach(k => localStorage.setItem(k, t[k])); }", trace); gp.wait_for_timeout(300)
        for again in range(2):
            gp.click('#lg'); gp.wait_for_selector('#authForm', timeout=4000); gp.wait_for_timeout(400)
            old.append(gp.evaluate("() => document.querySelector('#sheet [role=tab][aria-selected=true]').textContent.trim() + ' ' + localStorage.getItem('flow-signed-in')"))
            if not again: gp.evaluate("() => document.querySelector('#sheet [data-close]').click()"); gp.wait_for_timeout(300)
    gp.unroute('**/api/account/list')
    check(dev, 'sign-in: a device signed out before the mark existed opens on 登录 from what its account left; with only remembered accounts, from the next time', old == ['登录 1'] * 4 + ['注册 1', '登录 1'], old)
    gp.click('#authForm [data-tab=code]'); gp.wait_for_selector('#authForm [name=email]', timeout=4000)
    way = gp.evaluate("() => ({title: document.getElementById('sheetTitle').textContent, on: (document.querySelector('#sheet [role=tab][aria-selected=true]') || {}).textContent, back: !!document.querySelector('#authForm [data-tab=pw]')})")
    check(dev, 'sign-in: 用邮箱验证码登录 is a choice inside 登录 (登录 still the open tab), with 用密码登录 to go back', way == {'title': '登录语流', 'on': '登录', 'back': True}, way)
    gp.click('#authForm [data-tab=pw]'); gp.wait_for_selector('#authForm [name=password]', timeout=4000)
    gp.click('[data-tab=reset]'); gp.wait_for_selector('#authForm [name=code]', timeout=4000)
    check(dev, 'sign-in: 忘记密码 opens email, code and new password', all(gp.is_visible(f'#authForm [name={n}]') for n in ('email', 'code', 'password')))
    gp.click('[data-tab=pw]'); gp.click('[data-tab=reg]'); gp.wait_for_selector('#authForm [name=username]', timeout=4000)
    gp.fill('#authForm [name=username]', 'a b'); gp.click('#authForm [type=submit]')
    check(dev, 'sign-up: a username with a space is refused on the field', gp.get_attribute('#authForm [name=username]', 'aria-invalid') == 'true')
    wide = gp.evaluate("() => document.getElementById('sheetCard').scrollWidth <= document.getElementById('sheetCard').clientWidth + 1")
    check(dev, 'sign-in sheet fits the width', wide)
    gctx.close()
    # ---- the word-book picker: books under group headings; 专四、专八、中考、学术 come from the data files
    # (tools/ui-fixtures/wordbooks*.json here), each with how it was made; picking one is plain to see
    go(pg, '#/vocab/plan')
    pick = pg.evaluate("""() => ({groups: [...document.querySelectorAll('#view .bookgroup > .kicker')].map(e => e.textContent.trim()),
      tem: [...document.querySelectorAll('#view .bookgroup')].filter(g => g.querySelector('.kicker').textContent.trim() === '英语专业')
        .flatMap(g => [...g.querySelectorAll('[data-book]')].map(b => b.dataset.book)),
      count: (document.querySelector('#view [data-book=tem4] .bk-n') || {}).textContent,
      basis: !!document.querySelector('#view [data-book=tem4] ~ details.basis > summary'),
      wide: [...document.querySelectorAll('#view .bookc, #view details.basis')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).length})""")
    check(dev, 'plan: books grouped 按词频 → 中学 → 大学 → 英语专业 → 出国 → 学术与职场, then 自己的词表',
          pick['groups'] == ['按词频', '中学英语', '大学英语', '英语专业', '出国留学', '学术与职场'], pick['groups'])
    check(dev, 'plan: 专四 and 专八 from the data file, with a word count and a 怎么来的 note, inside the width',
          pick['tem'] == ['tem4', 'tem8'] and pick['count'] == '30 词' and pick['basis'] and not pick['wide'], pick)
    # 减负 (P1): one white card of two rows on top; 词书 opens the layer of exams and books (open at once on a first plan)
    fold = pg.evaluate("""() => ({hidden: document.getElementById('bookLayer').hidden, now: document.getElementById('bookNow').textContent,
      imp: !!document.getElementById('impBook') && document.getElementById('impBook').offsetParent !== null,
      chips: [...document.querySelectorAll('#view .chip')].filter(e => e.offsetParent !== null).length})""")
    check(dev, 'plan: the chosen book is named on the top row (《…》 · N 词), the word-list import beside it',
          fold['now'].startswith('《') and ' · ' in fold['now'] and fold['imp'], fold)
    if fold['hidden']:
        check(dev, 'plan: with the layer closed, at most 14 chips are in view (were 18 and more)', fold['chips'] <= 14, fold)
        pg.click('#bookRow')
    check(dev, 'plan: 词书 opens every book', pg.is_visible('[data-book=tem4]') and pg.get_attribute('#bookRow', 'aria-expanded') == 'true')
    pg.click('[data-book=tem4]')
    sel = pg.evaluate("""() => ({pressed: [...document.querySelectorAll('#view [data-book][aria-pressed=true]')].map(b => b.dataset.book),
      tag: getComputedStyle(document.querySelector('#view [data-book=tem4] .bk-on')).display, now: document.getElementById('bookNow').textContent})""")
    check(dev, 'plan: choosing 专四 marks only that card 已选 and names it', sel['pressed'] == ['tem4'] and sel['tag'] != 'none' and '专四词汇' in sel['now'], sel)
    own = pg.evaluate("""() => ({card: (document.querySelector('#view [data-book=tem4] .bk-own') || {}).textContent, top: document.getElementById('bookNote').textContent})""")
    check(dev, 'plan: 专四 says 「不是官方词表」 on its card and under the top row, without a tap', own['card'] == '语流自编，不是官方词表' and '不是官方词表' in own['top'], own)
    goal = lambda: pg.evaluate("""() => ({goal: [...document.querySelectorAll('#goal [aria-pressed=true]')].map(b => b.textContent.trim()),
      book: [...document.querySelectorAll('#view [data-book][aria-pressed=true]')].map(b => b.dataset.book), now: document.getElementById('bookNow').textContent})""")
    g = goal()
    check(dev, 'plan: 你在准备什么考试？ follows the chosen book (专四 lit after picking the 专四 card)', g['goal'] == ['专四'] and g['book'] == ['tem4'], g)
    pg.click('#goal [data-goal=tem8]'); g = goal()
    check(dev, 'plan: tapping the 专八 exam chip picks the 专八 book and says so', g['goal'] == ['专八'] and g['book'] == ['tem8'] and '专八词汇' in g['now'], g)
    pg.click('#goal [data-goal=""]'); g = goal()
    check(dev, 'plan: 不考试 goes back to the suggested book by frequency', g['goal'] == ['不考试'] and g['book'] == ['mid'], g)
    wide = pg.evaluate("() => [...document.querySelectorAll('#goal .chip')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).length")
    check(dev, 'plan: the exam chips wrap inside the screen', wide == 0, wide)
    pg.click('[data-book=tem4]')
    pg.click('[data-book=tem4] ~ details.basis > summary'); pg.wait_for_timeout(200)
    check(dev, 'plan: 这份词书怎么来的 opens the note', pg.is_visible('[data-book=tem4] ~ details.basis > p') and
          '不是官方词表' in (pg.text_content('[data-book=tem4] ~ details.basis > p') or ''))
    if dev == 'phone':
        pg.evaluate("document.querySelector('[data-book=tem4]').scrollIntoView({block: 'center'})"); pg.wait_for_timeout(200)
        pg.screenshot(path=str(OUT / 'phone-vocab_plan-wordbooks.png'))
        pg.click('#savePlan'); pg.wait_for_function("() => location.hash === '#/cards'", timeout=5000); settle(pg)
        check(dev, 'plan: a 专四 plan is saved and the 单词 page shows it', '《专四词汇》' in (pg.text_content('#view .vtoday') or ''))
        go(pg, '#/vocab/plan')
    pg.click('#dnMine')
    dn = pg.evaluate("() => ({row: !document.getElementById('dnOwnRow').hidden, focus: document.activeElement && document.activeElement.id, on: document.getElementById('dnMine').getAttribute('aria-pressed')})")
    check(dev, 'plan: 自己定 shows its number field (only then) and puts the cursor in it', dn['row'] and dn['focus'] == 'dnOwn' and dn['on'] == 'true', dn)
    pg.click('#dn [data-v="10"]')
    check(dev, 'plan: a count chip folds 自己定 away again', pg.evaluate("() => document.getElementById('dnOwnRow').hidden && document.getElementById('dnMine').getAttribute('aria-pressed') === 'false'"))
    if pg.evaluate("() => !!document.getElementById('wmMore') && !document.getElementById('wmMore').hidden"):
        pg.click('#wmMore')
        check(dev, 'plan: 更多 shows the other word times', pg.evaluate("() => [...document.querySelectorAll('#wm [data-more]')].every(e => e.offsetParent !== null)"))
    pg.click('#impBook'); pg.wait_for_selector('#impText', timeout=4000)
    check(dev, 'plan: the 自己的词表 row opens the word-list import', pg.is_visible('#impText'))
    pg.evaluate("document.querySelector('#sheet [data-close]').click()")
    go(pg, '#/import')
    check(dev, 'import: a topic can be chosen', pg.evaluate("() => document.querySelectorAll('#impF select[name=theme] option').length") >= 7)

    # ---- library: one row per material; filters are remembered after opening a material and coming back
    go(pg, '#/library')
    lib = pg.evaluate("() => { const rows = [...document.querySelectorAll('#lib .mrow')]; return [rows.length, Math.max(0, ...rows.map(r => Math.round(r.getBoundingClientRect().height)))]; }")
    check(dev, 'library: one short row per material', lib[0] >= 3 and lib[1] <= 80, lib)
    # the page's parts: two ways out on top, the serial stories side by side (the second one peeks in on a phone), 单篇
    # with its two small filters on the same line as its count, the level as a five-cell switch; nothing wider than the screen
    lay = pg.evaluate("""() => { const r = s => { const e = document.querySelector(s); return e ? e.getBoundingClientRect() : null; }, cap = r('.lib-caprow .lib-cap'), ft = r('#ft'), ff = r('#ff');
      return { ways: document.querySelectorAll('.lib-way').length, sers: document.querySelectorAll('.lib-ser').length, levels: [...document.querySelectorAll('#fl [role=radio]')].map(b => b.textContent),
               oneLine: !!cap && !!ft && !!ff && ft.top < cap.bottom && ff.top < cap.bottom && ff.right <= innerWidth, tall: Math.round(Math.min(ft.height, ff.height)),
               wide: document.documentElement.scrollWidth > innerWidth }; }""")
    check(dev, 'library: two ways out, the stories as cards, 单篇 with its filters on one line and the level as a switch',
          lay['ways'] == 2 and lay['sers'] >= 1 and lay['levels'] == ['全部', 'A2', 'B1', 'B2', 'C1'] and lay['oneLine'] and lay['tall'] >= 44 and not lay['wide'], lay)
    pg.click('#fl [data-l="B2"]'); pg.wait_for_timeout(500)
    pg.click('#lib a >> nth=0'); settle(pg)
    pg.go_back(); settle(pg)
    kept = pg.evaluate("(document.querySelector('#fl [aria-checked=true]') || {}).textContent")
    check(dev, 'library keeps its filter after going back', kept == 'B2', kept)

    check(dev, 'no script errors', not [e for e in errors if 'Failed to load resource' not in e], errors[:5])
    if dev == 'phone':
        compact_listen_check(ctx.browser)
        retell_retry_check(ctx.browser)
    ctx.browser.close()


# ---- the phone in hand: how to put Flow on the home screen (iPhone, Android with and without the browser's own
# install offer), where a text comes from, and a 360-pixel-wide phone
IPHONE_UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1'
ANDROID_UA = 'Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36'
HARMONY_UA = 'Mozilla/5.0 (Phone; OpenHarmony 5.0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36 ArkWeb/4.1.6.1 Mobile HuaweiBrowser/5.0.4.300'
OFFER = """window.__prompted = 0; addEventListener('load', () => { const e = new Event('beforeinstallprompt');
  e.prompt = () => { window.__prompted++; }; e.userChoice = Promise.resolve({ outcome: 'accepted' }); dispatchEvent(e); });"""


def platform_run(pw):
    dev = 'platforms'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    token = CFG['learners']['phone']['token']

    def page(ua, width=390, init=None):
        ctx = browser.new_context(viewport={'width': width, 'height': 800}, is_mobile=True, has_touch=True, device_scale_factor=2, user_agent=ua, locale='zh-CN', bypass_csp=True)
        ctx.add_cookies([{'name': 'flow_session', 'value': token, 'url': BASE}])
        if init:
            ctx.add_init_script(init)
        pg = ctx.new_page(); pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
        return ctx, pg

    def install_text(pg):
        go(pg, '#/me'); pg.click('#meInstall'); pg.wait_for_selector('#sheetCard h2', timeout=4000); pg.wait_for_timeout(200)
        return pg.text_content('#sheetCard') or ''
    try:
        # iPhone (Safari): two steps from the share button; the source line under a title, and its sheet
        ctx, pg = page(IPHONE_UA)
        t = install_text(pg)
        check(dev, 'iPhone: share button at the bottom, then 添加到主屏幕', '底部中间' in t and '添加到主屏幕' in t and not pg.query_selector('#doInstall'), t[:120])
        pg.evaluate("document.querySelector('#sheet [data-close]').click()")
        go(pg, f'#/m/{PID}/read')
        o = pg.text_content('#view .origin') or ''
        mark = pg.evaluate("(() => { const m = document.querySelector('#view .study-head .ai-mark'); return m ? m.textContent + ' ' + m.title : ''; })()")  # 「AI生成」 under the title, what it means in its title
        check(dev, 'a text says where it comes from, no AI mark under the title (marks off)', '来源：' in o and mark == '', (o, mark))
        pg.click('#originMore'); pg.wait_for_selector('#sheetCard .origin-rules', timeout=4000)
        check(dev, 'the source line opens the writing rules', '在原文里找得到依据' in (pg.text_content('#sheetCard') or ''))
        pg.evaluate("document.querySelector('#sheet [data-close]').click()")
        # the 今日 notice, for a learner who has studied once: after the email notice is put off, 放到桌面 comes next
        # A progress notification alone cannot complete a quiz. Answer the whole round as the learner would.
        go(pg, f'#/m/{PID}/check')
        pg.wait_for_selector('#pane .q .ans', timeout=6000)
        answers = answer_all(pg)
        pg.wait_for_selector('#toOut', timeout=6000)
        completed = pg.evaluate("""async pid => {
            const m = await (await fetch('/api/next/material?id=' + encodeURIComponent(pid))).json();
            const h = await (await fetch('/api/next/home')).json();
            return {questions: m.questions.length, checked: m.steps.includes('check'), done: h.stats.materials_done};
        }""", PID)
        check(dev, '今日: all comprehension answers completed the material',
              len(answers) == completed['questions'] > 0 and completed['checked'] and completed['done'] >= 1, (len(answers), completed))
        go(pg, '#/')
        if pg.query_selector('#mnLater'):
            pg.click('#mnLater'); pg.wait_for_timeout(200)
        check(dev, '今日: after the email notice, one about the home screen', pg.query_selector('#installNudge') is not None and pg.query_selector('#notice > *:nth-child(2)') is None,
              pg.text_content('#notice')[:80] if pg.query_selector('#notice') else '')
        if pg.query_selector('#inGo'):
            pg.click('#inGo'); pg.wait_for_selector('#sheetCard .isteps', timeout=4000)
            check(dev, '今日: 怎么放 opens the same two steps', '添加到主屏幕' in (pg.text_content('#sheetCard') or ''))
        ctx.close()
        # Android without the browser's offer: the menu, two steps
        ctx, pg = page(ANDROID_UA)
        t = install_text(pg)
        check(dev, 'Android: the browser menu, then 添加到主屏幕 / 安装应用', '⋮' in t and '安装应用' in t, t[:120])
        ctx.close()
        # HarmonyOS NEXT (华为浏览器, ArkWeb: OpenHarmony and no Android in its user agent): its menu, not a computer's Chrome
        ctx, pg = page(HARMONY_UA)
        t = install_text(pg)
        check(dev, 'HarmonyOS: the browser menu, then 添加到桌面 (not Chrome or Edge)', '≡' in t and '添加到桌面' in t and 'Chrome' not in t, t[:120])
        ctx.close()
        # Android with the offer (beforeinstallprompt): one button, the browser's own install
        ctx, pg = page(ANDROID_UA, init=OFFER)
        install_text(pg)
        has = pg.query_selector('#doInstall') is not None
        if has:
            pg.click('#doInstall'); pg.wait_for_timeout(400)
        check(dev, "Android: one tap uses the browser's own install", has and pg.evaluate('window.__prompted') == 1)
        ctx.close()
        # a 360-pixel-wide phone: nothing wider than the screen on the pages changed here
        ctx, pg = page(ANDROID_UA, width=360)
        wide = {}
        for h in ('#/', f'#/m/{PID}/read', f'#/m/{PID}/listen', '#/me'):
            go(pg, h); pg.wait_for_timeout(300)
            wide[h] = pg.evaluate('document.scrollingElement.scrollWidth - innerWidth')
        check(dev, '360 px wide: no page scrolls sideways', all(v <= 0 for v in wide.values()), wide)
        ctx.close()
        # what the browser reports about the site: the opening time once the first page is drawn, and page errors
        # (a script error, a picture that did not load) when the page is left
        ctx = browser.new_context(viewport={'width': 390, 'height': 800}, is_mobile=True, has_touch=True, user_agent=IPHONE_UA, locale='zh-CN', bypass_csp=True)
        ctx.add_cookies([{'name': 'flow_session', 'value': token, 'url': BASE}])
        pg = ctx.new_page(); sent = {}
        pg.on('request', lambda r: sent.setdefault(r.url.split('/api/next/')[-1], []).append(r.post_data) if r.url.endswith(('/api/next/issues', '/api/next/opentime')) else None)
        pg.goto(BASE + '/#/cards', wait_until='networkidle'); settle(pg); pg.wait_for_timeout(2200)
        ot = json.loads((sent.get('opentime') or ['{}'])[0])
        check(dev, 'the opening time is sent once the first page is drawn', len(sent.get('opentime', [])) == 1 and (ot.get('first_view') or 0) > 0 and ot.get('ttfb') is not None, ot)
        check(dev, 'the opening time says when the page asked, when the script ran, and which page it opened on',
              ot.get('startup') is not None and ot.get('boot') is not None and ot.get('hidden') is False and ot.get('page') == 'other', ot)  # opened on #/cards
        pg.evaluate("() => { setTimeout(() => { throw new Error('ui-test boom'); }, 0); const i = new Image(); i.src = '/no-such-picture.png'; document.body.appendChild(i); }")
        pg.wait_for_timeout(600); pg.evaluate("() => dispatchEvent(new Event('pagehide'))"); pg.wait_for_timeout(400)
        items = [x for body in sent.get('issues', []) for x in json.loads(body)['items']]
        check(dev, 'page errors are sent when the page is left: a script error and a picture that did not load',
              any(x['kind'] == 'js' and 'ui-test boom' in x['message'] for x in items) and any(x['kind'] == 'resource' and '/no-such-picture.png' in x['message'] for x in items), items[:4])
        ctx.close()
        # instant pages and preloading (05-data.js): the second visit draws 今日 from the copy kept on the phone while the
        # server is still answering; idle time preloads the other tabs; a touch on a link starts that page's request
        ctx = browser.new_context(viewport={'width': 390, 'height': 800}, is_mobile=True, has_touch=True, user_agent=IPHONE_UA, locale='zh-CN', bypass_csp=True)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['b1']['token'], 'url': BASE}])  # signed out at the end
        pg = ctx.new_page(); asked = []
        pg.on('request', lambda r: asked.append(r.url.split(BASE, 1)[-1]) if '/api/' in r.url else None)
        pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg); pg.wait_for_timeout(1500)
        snap = pg.evaluate("() => JSON.parse(localStorage.getItem('flow-snap') || 'null')")
        check(dev, 'preload: 今日 is kept on the phone, without the session token', bool(snap and snap.get('home')) and 'csrf' not in json.dumps(snap), (snap or {}).keys())
        check(dev, 'preload: idle time fetched 单词 before it was opened', any(a.startswith('/api/next/vocab') for a in asked), [a for a in asked][:8])
        held = []
        pg.route('**/api/next/home*', lambda r: held.append(r))
        t0 = time.time(); pg.reload(wait_until='domcontentloaded')
        pg.wait_for_selector('#view .today-plan, #view .hello', timeout=4000); quick = time.time() - t0
        check(dev, 'preload: the second visit draws 今日 at once, while the server is still answering', quick < 2.5 and held, f'{quick:.2f}s, home held: {len(held)}')
        for r in held:
            r.continue_()
        pg.unroute('**/api/next/home*'); pg.wait_for_timeout(800)
        go(pg, '#/library'); pg.wait_for_timeout(300)
        # a material this visit has not asked for yet: one already fetched is in memory for two minutes and needs no new
        # request (2026-12-09: 今日一读 was the list's last link that day, and the touch rightly sent nothing)
        seen = {a.split('id=', 1)[1].split('&', 1)[0] for a in asked if a.startswith('/api/next/material?id=')}
        asked.clear()
        links = [a for a in pg.query_selector_all('#view a[href^="#/m/"]') if a.get_attribute('href')[4:].split('?')[0] not in seen]
        link = links[-1] if links else None
        if link:
            link.dispatch_event('pointerdown'); pg.wait_for_timeout(250)
        check(dev, 'preload: touching a material link starts its request before the tap ends', link is not None and any(a.startswith('/api/next/material?id=') for a in asked), asked[:5])
        # 退出登录 asks first, with 「也清掉这台设备上的学习设置」 (handoff 5.14). Left unticked, signing out is as before: the
        # settings stay. (A page of its own, its /api/logout answered here, so the learner's session is still there below.)
        SEED = """() => { localStorage.setItem('flow-next-guest', JSON.stringify({ goal: 'work', level: 'B2', minutes: 20 })); localStorage.setItem('flow-next-lib-theme', JSON.stringify('work'));
          localStorage.setItem('flow-next-review-other', JSON.stringify({ at: 1 })); }"""
        uctx, up = page(IPHONE_UA)
        up.route('**/api/logout', lambda r: r.fulfill(json={'ok': True}))
        up.evaluate(SEED); go(up, '#/me'); up.click('#out'); up.wait_for_selector('#sheet #soGo', timeout=4000)
        up.click('#soGo'); up.wait_for_timeout(800)
        kept = up.evaluate("() => [(document.getElementById('toast') || {}).textContent || ''].concat(['flow-next-guest', 'flow-next-lib-theme'].map(k => localStorage.getItem(k) !== null))")
        check(dev, 'sign out: left unticked, it only signs out (已退出); this device\'s learning settings (goal and level, topic) stay', kept == ['已退出', True, True], kept)
        uctx.close()
        # ticked, what a signed-out visitor would see of this learner goes (the device's own voice stays)
        pg.evaluate("""() => { localStorage.setItem('flow-next-guest', JSON.stringify({ goal: 'work', level: 'B2', minutes: 20 })); localStorage.setItem('flow-next-lib-theme', JSON.stringify('work'));
          localStorage.setItem('flow-next-review-other', JSON.stringify({ at: 1 })); }""")
        go(pg, '#/me'); voice = pg.evaluate("() => localStorage.getItem('flow-next-voice')")  # this device's voice, as it is now
        pg.click('#out'); pg.wait_for_selector('#sheet #soGo', timeout=4000)
        ask = pg.evaluate("() => [document.getElementById('sheetTitle').textContent, !!document.querySelector('#sheet input[name=clear]:not(:checked)'), !!document.getElementById('out')]")
        check(dev, 'sign out: asks first (退出登录？), the box to clear this device unticked, still signed in until confirmed', ask == ['退出登录？', True, True], ask)
        pg.check('#sheet input[name=clear]'); pg.click('#soGo'); pg.wait_for_timeout(800)
        kept = pg.evaluate("() => ['flow-next-guest', 'flow-next-lib-theme', 'flow-next-review-other', 'flow-next-voice'].map(k => localStorage.getItem(k))")
        check(dev, 'sign out: ticked, this device\'s learning settings go (goal and level, topic, both review copies), its voice stays',
              kept[:3] == [None, None, None] and kept[3] == voice and voice is not None, (kept, voice))
        left = pg.evaluate("() => localStorage.getItem('flow-snap') || ''")
        check(dev, 'preload: signing out clears the copy kept on the phone (a guest\'s 今日 may follow, nothing of the account)',
              '"owner":"u' not in left and 'username' not in left, left[:120])
        ctx.close()
    finally:
        browser.close()


# ---- WeChat's built-in browser: sound only when it starts inside a tap (or on a player an earlier tap unlocked), and
# no browser voice. Chrome allows more, so the page gets a play() that refuses the way WeChat's does. Its own server,
# with the narration timings and a word index from tools/ui-fixtures (no sound files: what is checked is that every
# play() is one WeChat would allow, and that the bar telling how to open the page in the browser is there).
WECHAT_UA = ('Mozilla/5.0 (Linux; Android 13; V2241A Build/TP1A.220624.014; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 '
             'Chrome/116.0.0.0 Mobile Safari/537.36 XWEB/1160065 MMWEBSDK/20231202 MicroMessenger/8.0.47.2560(0x28002F30) WeChat/arm64 Weixin NetType/WIFI Language/zh_CN ABI/arm64')
IPHONE_WECHAT_UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 '
                    'MicroMessenger/8.0.47(0x18002f2c) NetType/WIFI Language/zh_CN')
WECHAT_RULES = """(() => {
  let tap = false;
  const on = () => { tap = true; setTimeout(() => { tap = false; }, 0); };
  ['click', 'touchend', 'keydown'].forEach(t => window.addEventListener(t, on, true));
  window.__plays = [];
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    const ok = tap || !!this.__unlocked;
    window.__plays.push({ src: String(this.getAttribute('src') || '').slice(0, 90), tap, ok });
    if (!ok) return Promise.reject(new DOMException('play() can only be initiated by a user gesture.', 'NotAllowedError'));
    this.__unlocked = true;
    return play.call(this);
  };
  for (const o of [window, Window.prototype]) { try { delete o.speechSynthesis; delete o.SpeechSynthesisUtterance; } catch (e) {} }
})();"""


# iPhones and iPads: short sounds on Web Audio (01-audio-offline.js AUDIO). A stand-in AudioContext records what is
# started (offset, length, rate), the audio session type asked for, and the lock-screen handlers (navigator.mediaSession).
IOS_AUDIO_FAKE = """(() => {
  const W = window.__wa = { created: 0, resumed: 0, suspended: 0, closed: 0, starts: [], stops: 0, types: [], failDecode: false, refuse: false, ms: {} };
  class Src { constructor() { this.playbackRate = { value: 1 }; this.buffer = null; this.onended = null; }
    connect() {} start(when, off, dur) { W.starts.push({ when, off, dur, rate: this.playbackRate.value }); setTimeout(() => { if (this.onended) this.onended(); }, 250); }
    stop() { W.stops++; } }
  class Ctx { constructor() { W.created++; this.state = 'suspended'; this.currentTime = 0; this.destination = {}; this.onstatechange = null; }
    resume() { W.resumed++; this.state = 'running'; return Promise.resolve(); }
    suspend() { W.suspended++; this.state = 'suspended'; return Promise.resolve(); }
    close() { W.closed++; this.state = 'closed'; return Promise.resolve(); }
    createBufferSource() { return new Src(); }
    decodeAudioData(buf, ok, no) { if (W.failDecode) { const e = new Error('cannot decode'); if (no) no(e); return Promise.reject(e); } const b = { duration: 5 }; if (ok) ok(b); return Promise.resolve(b); } }
  window.AudioContext = Ctx; window.webkitAudioContext = Ctx;
  let type = 'auto';
  Object.defineProperty(navigator, 'audioSession', { configurable: true, value: { get type() { return type; }, set type(v) { W.types.push(v); if (!W.refuse) type = v; } } });
  if (navigator.mediaSession) { const set = navigator.mediaSession.setActionHandler.bind(navigator.mediaSession); navigator.mediaSession.setActionHandler = (k, f) => { W.ms[k] = f; try { set(k, f); } catch (e) {} }; }
})();"""


# 语流's iOS / Android app as the page sees it (docs/native-bridge.md §2–3): the apps' own native/flowapp.js behind a
# made-up transport that writes down every command and answers like the app (what it plays survives a reload, in
# localStorage); the test sends the app's news (FlowApp._emit) itself.
APP_AUDIO_FAKE = """(() => {
  const KEEP = 'ui-fake-app';
  const st = () => { try { return JSON.parse(localStorage.getItem(KEEP)) || {}; } catch (e) { return {}; } };
  const put = o => localStorage.setItem(KEEP, JSON.stringify(Object.assign(st(), o)));
  window.__cmds = []; window.__fakeApp = { st, put }; window.__said = [];
  if (window.speechSynthesis) { const s = speechSynthesis.speak.bind(speechSynthesis); speechSynthesis.speak = u => { if (u && u.text && u.text.trim()) window.__said.push(u.text); return s(u); }; }
  window.__flowAppTransport = {
    cfg: { v: 1, app: '1.0.0', build: 'ui', beta: true, platform: 'ios', features: ['audio'] },
    send(cmd, args) {
      window.__cmds.push([cmd, args]);
      const s = st();
      if (cmd === 'audio.play') {
        put({ playing: { key: args.key, state: 'playing', i: args.from || 0, n: (args.texts || args.sentences || []).length, title: args.title } });
        return Promise.resolve({ ok: true, state: 'playing' });
      }
      if (cmd === 'audio.state') return Promise.resolve(s.playing || { state: 'idle' });
      if (cmd === 'audio.progress') return Promise.resolve((s.progress || {})[args.key] || null);
      if (cmd === 'audio.resume') return Promise.resolve(Object.assign({ ok: true }, s.playing || {}));
      if (cmd === 'rec.ask') return Promise.resolve(true);
      if (cmd === 'rec.permission') return Promise.resolve('granted');
      if (cmd === 'rec.start') return Promise.resolve({ ok: true, format: 'wav', max: args.max });
      if (cmd === 'rec.stop') return Promise.resolve({ ok: true, mime_type: 'audio/wav', data: 'UklGRqQMAABXQVZFZm10IBAAAAABAAEAgD4AAAB9AAACABAAZGF0YYAMAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA==', ms: 100, bytes: 3244, cut: false });
      return Promise.resolve({ ok: true });
    },
  };
})();
""" + (Path(__file__).resolve().parents[1] / 'native' / 'flowapp.js').read_text()


PROGRESS_STORE = "('flow-progress:' + JSON.parse(localStorage.getItem('flow-snap')).owner)"


def clear_progress(pg):
    pg.evaluate(f"localStorage.removeItem({PROGRESS_STORE})")


def app_audio_run(pw):
    """In 语流's iOS / Android app (window.FlowApp has 'audio'), 听's 播放全文 and 读's 伴读 are played by the app: the page
    sends play / pause / set and follows the app's news: the button, the mini player, the lit sentence and where it got
    to (PROG). Loaded again while the app plays, the page takes the text back without starting it over; the app's newer
    place counts, its 读完 clears this phone's (docs/native-bridge.md §3; 语流 B3's review of PR #152)."""
    dev = 'app-audio'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    try:
        ctx = browser.new_context(**DEVICES['phone'], locale='zh-CN', bypass_csp=True, service_workers='block')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['app-audio']['token'], 'url': BASE}])
        ctx.add_init_script(APP_AUDIO_FAKE)
        pg = ctx.new_page(); errs = []; tts = []
        pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.on('request', lambda r: tts.append(r.url) if '/api/next/tts' in r.url else None)
        owner = 'u' + str(CFG['learners'][dev]['id'])
        local_key = f'listen:{PID}'
        key = f'v2:{owner}:{local_key}'
        store = 'flow-progress:' + owner
        cmds = lambda: pg.evaluate('window.__cmds.map(c => c[0])')
        last = lambda name: pg.evaluate("n => { const c = window.__cmds.filter(x => x[0] === n); return c.length ? c[c.length - 1][1] : null; }", name)
        emit = lambda typ, d: pg.evaluate('([t, d]) => FlowApp._emit(t, d)', [typ, d])
        prog = lambda: pg.evaluate("([store, k]) => JSON.parse(localStorage.getItem(store) || '{}')[k]?.i", [store, local_key])
        btn = lambda sel='#playAll': (pg.text_content(sel) or '').strip()
        mini = lambda: pg.evaluate("(() => { const m = document.querySelector('.mini-player'), l = m && !m.hidden && m.querySelector('.lbl'); return l ? l.textContent : null; })()")  # 精听's idle bar has no label
        lit = lambda: pg.evaluate("(() => { const l = document.querySelector('.line.now'); return l ? l.dataset.i : null; })()")
        listen = lambda: (go(pg, f'#/m/{PID}/listen'), pg.wait_for_selector('#playAll'), pg.wait_for_timeout(400))

        pg.goto(BASE + '/', wait_until='load'); settle(pg)
        listen()
        n = pg.evaluate("document.querySelectorAll('.line[data-i]').length")
        pg.click('#playAll'); pg.wait_for_timeout(300)
        play = last('audio.play')
        check(dev, '播放全文: the app plays it (audio.play with the key, the sentences, 复读 and 语速)',
              bool(play) and play.get('key') == key and play.get('from') == 0 and len(play.get('items') or play.get('sentences') or []) == n
              and play.get('rate') == 1 and 'rep' in play and len(play.get('gap') or []) == n, play)
        check(dev, '播放全文: the page plays nothing itself (no server voice asked, no browser voice)', not tts and not pg.evaluate('window.__said.length'), tts[:3])
        emit('audio', {'key': key, 'state': 'playing', 'i': 2, 'n': n, 'title': 't'}); pg.wait_for_timeout(200)
        check(dev, "the app's news moves the page: 暂停 on the button, 第 3 句 on the mini player, that line lit, 第 3 句 kept",
              btn().endswith('暂停') and (mini() or '').startswith('第 3 /') and lit() == '2' and prog() == 2, (btn(), mini(), lit(), prog()))
        pg.evaluate("k => FlowApp._emit('audio-tick', { key: k, i: 3, t: 12.5, at: Date.now(), rate: 1 })", key); pg.wait_for_timeout(200)
        check(dev, 'a tick from the next sentence moves the page on too (第 4 句)', (mini() or '').startswith('第 4 /') and lit() == '3' and prog() == 3, (mini(), lit(), prog()))
        # the app reads a sentence in the phone's own voice (offline): the page says why, as everywhere on the site, once
        pg.evaluate(TOASTS_JS)
        emit('audio', {'key': key, 'state': 'playing', 'i': 3, 'n': n, 'title': 't', 'fail': {'code': 'offline', 'server': ''}}); pg.wait_for_timeout(200)
        line = (pg.text_content('#lsPrep') or '').strip() if pg.is_visible('#lsPrep') else ''
        emit('audio', {'key': key, 'state': 'playing', 'i': 3, 'n': n, 'title': 't', 'fail': {'code': 'offline', 'server': ''}}); pg.wait_for_timeout(200)
        said = [x for x in (pg.evaluate('window.__toasts') or []) if x.startswith('离线中')]
        check(dev, "the app fell back to the phone's voice (offline): the line under 播放全文 and one toast say why, in the app's words (系统自带的声音)",
              line == '离线中，这句还没存到本机，先用系统自带的声音' and len(said) == 1, (line, said))
        emit('audio', {'key': key, 'state': 'playing', 'i': 3, 'n': n, 'title': 't'}); pg.wait_for_timeout(200)
        check(dev, 'the next sentence in the AI voice again: the line goes', not pg.is_visible('#lsPrep') or not (pg.text_content('#lsPrep') or '').strip(), pg.text_content('#lsPrep'))
        pg.evaluate("document.querySelector('.mini-player .speed-set').click()")  # 播放设置 from 「1×」 (kept while playing, F3)
        pg.wait_for_selector('#sheet [data-rate="0.75"]', timeout=4000); pg.click('#sheet [data-rate="0.75"]'); pg.wait_for_timeout(200)
        s = last('audio.set')
        check(dev, '语速 0.75× while the app plays: it gets it at once (audio.set)', bool(s) and s.get('rate') == 0.75, s)
        pg.click('#sheet [data-rate="1"]'); pg.click('#psDone'); pg.wait_for_timeout(200)
        pg.click('#playAll'); pg.wait_for_timeout(200)
        check(dev, '暂停 goes to the app, the button says 继续', 'audio.pause' in cmds()[-2:] and btn().endswith('继续'), (cmds()[-3:], btn()))
        pg.click('#playAll'); pg.wait_for_timeout(200)
        check(dev, '继续 goes to the app', 'audio.resume' in cmds()[-2:] and btn().endswith('暂停'), (cmds()[-3:], btn()))

        # the app made sentence 2 (the page had no address for it): kept in the SV address book, sent along next time (§3)
        emit('audio-made', {'key': key, 'i': 1, 'url': '/audio/tts/us-f/made-by-app.mp3'}); pg.wait_for_timeout(150)
        pg.evaluate("document.querySelector('.mini-player .speed-set').click()"); pg.wait_for_selector('#playRestart:not([hidden])', timeout=4000)
        pg.click('#playRestart'); pg.wait_for_timeout(300)  # 从头开始, in 播放设置 (B9's r36 audit F1)
        items = (last('audio.play') or {}).get('items') or []
        check(dev, "audio-made: the app's new address is kept and the next play sends it (items)",
              len(items) == n and items[1].get('url') == '/audio/tts/us-f/made-by-app.mp3' and items[0].get('url') is None, items[:2])
        # loaded again while the app plays on (第 5 句): 精听's one bar takes the text back by itself (B3, the user's pick of
        # B9's bar, 2026-11-25): no new start, 复读 and 语速 sent, the bar is that text's player on 第 5 句, the place kept
        pg.evaluate(f"k => window.__fakeApp.put({{ playing: {{ key: k, state: 'playing', i: 4, n: {n}, title: 't' }} }})", key)
        pg.evaluate('window.__cmds = []')
        pg.reload(wait_until='load'); settle(pg); pg.wait_for_selector('#playAll'); pg.wait_for_timeout(500)
        back = cmds()
        check(dev, "loaded again while the app plays: the bar takes the app's text back on 第 5 句 (no new audio.play, 复读 and 语速 sent), the place kept",
              (mini() or '').startswith('第 5 /') and prog() == 4 and btn().endswith('暂停') and 'audio.play' not in back and 'audio.set' in back, (mini(), prog(), btn(), back))
        emit('audio', {'key': key, 'state': 'playing', 'i': 5, 'n': n, 'title': 't'}); pg.wait_for_timeout(200)
        check(dev, '…and while the app reads on, the bar and the kept place follow it (第 6 句)', prog() == 5 and (mini() or '').startswith('第 6 /') and lit() == '5', (btn(), prog(), mini(), lit()))
        pg.click('#playAll'); pg.wait_for_timeout(300)
        check(dev, '…and 暂停 on that bar goes to the app', 'audio.pause' in cmds()[-2:] and btn().endswith('继续'), (cmds()[-3:], btn()))
        pg.click('#playAll'); pg.wait_for_timeout(300)
        # 语速 and 单句循环 changed on the lock screen (iOS 27, C1's #335: rate, rep, loop with why 'remote'): the page takes
        # them, the bar's 1× follows, and it pushes nothing back (a set would put 1× back); turned off, the page's own come back
        pg.evaluate('window.__cmds = []')
        emit('audio', {'key': key, 'state': 'playing', 'i': 5, 'n': n, 'title': 't', 'why': 'remote', 'rate': 1.25, 'rep': 0, 'loop': True}); pg.wait_for_timeout(200)
        kn = pg.evaluate("() => ({ rate: JSON.parse(localStorage.getItem('flow-next-rate')), rep: (JSON.parse(localStorage.getItem('flow-next-loop') || '{}')).rep, bar: (document.querySelector('.mini-player .speed-set') || {}).textContent || '' })")
        check(dev, '语速 1.25× and 单句循环 from the lock screen: the page takes them, the bar says 1.25×, nothing pushed back',
              kn['rate'] == 1.25 and kn['rep'] == 0 and kn['bar'] == '1.25×' and 'audio.set' not in cmds(), (kn, cmds()))
        emit('audio', {'key': key, 'state': 'playing', 'i': 5, 'n': n, 'title': 't', 'why': 'remote', 'rate': 1, 'rep': 1, 'loop': False}); pg.wait_for_timeout(200)
        kn = pg.evaluate("() => ({ rate: JSON.parse(localStorage.getItem('flow-next-rate')), rep: (JSON.parse(localStorage.getItem('flow-next-loop') || '{}')).rep })")
        check(dev, '…and turned off there, the page is back to 1× and 每句 1 遍, still nothing pushed', kn['rate'] == 1 and kn['rep'] == 1 and 'audio.set' not in cmds(), (kn, cmds()))
        emit('audio', {'key': key, 'state': 'idle', 'why': 'ended', 'i': n - 1, 'n': n}); pg.wait_for_timeout(200)
        check(dev, 'read to the end: the kept place cleared, the mini player gone, 播放全文 again',
              prog() is None and mini() is None and btn().endswith('播放全文'), (prog(), mini(), btn()))

        # the app played on while this page slept: its newer place counts; its 读完 clears this phone's
        k = max(1, n - 2)
        pg.evaluate("([key, k, store, localKey]) => { window.__fakeApp.put({ playing: null, progress: { [key]: { i: k, t: 30, at: Date.now() } } });"
                    " const o = JSON.parse(localStorage.getItem(store) || '{}'); o[localKey] = { i: 1, at: Date.now() - 60000 };"
                    " localStorage.setItem(store, JSON.stringify(o)); }", [key, k, store, local_key])
        pg.reload(wait_until='load'); settle(pg); pg.wait_for_selector('#playAll'); pg.wait_for_timeout(500)
        check(dev, f"the app's newer place counts: 从第 {k + 1} 句继续", btn().endswith(f'从第 {k + 1} 句继续') and prog() == k, (btn(), prog()))
        pg.evaluate("key => window.__fakeApp.put({ progress: { [key]: { i: 0, ended: true, at: Date.now() } } })", key)
        pg.reload(wait_until='load'); settle(pg); pg.wait_for_selector('#playAll'); pg.wait_for_timeout(500)
        check(dev, "the app read it to the end since: 播放全文 again", btn().endswith('播放全文') and prog() is None, (btn(), prog()))

        # 跟读 in the app (PR #164): the app records (rec.ask, rec.start, rec.stop), never getUserMedia; its WAV goes up as audio/wav
        rctx = browser.new_context(**DEVICES['phone'], locale='zh-CN', bypass_csp=True, service_workers='block')
        rctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['app-audio']['token'], 'url': BASE}])
        rctx.add_init_script("try { localStorage.setItem('flow-mic-explained', '1'); } catch (e) {}")
        rctx.add_init_script("window.__gum = 0; if (navigator.mediaDevices) { const g = navigator.mediaDevices.getUserMedia && navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices); navigator.mediaDevices.getUserMedia = c => { window.__gum++; return g(c); }; }")
        rctx.add_init_script(APP_AUDIO_FAKE.replace("features: ['audio']", "features: ['audio', 'rec']"))
        rpg = rctx.new_page(); posted = []
        rpg.on('request', lambda r: posted.append(r.post_data or '') if r.method == 'POST' and '/api/' in r.url else None)
        rpg.goto(BASE + '/', wait_until='load'); settle(rpg)
        go(rpg, f'#/m/{PID}/listen'); rpg.click('[data-mode="shadow"]'); rpg.wait_for_selector('.line.sh.cur [data-r="0"]')
        rpg.click('[data-r="0"]'); rpg.wait_for_timeout(500); rpg.click('[data-r="0"]')
        rpg.wait_for_selector('[data-c="0"]:not([disabled])', timeout=5000); rpg.wait_for_timeout(1500)  # the score is asked for by itself
        rc = rpg.evaluate("window.__cmds.map(c => c[0]).filter(c => c.startsWith('rec.'))")
        wav = any('"audio/wav"' in (b or '') for b in posted)
        check(dev, '跟读 in the app: recorded by the app (rec.ask, rec.start, rec.stop), no getUserMedia, sent as audio/wav',
              rc[:3] == ['rec.ask', 'rec.start', 'rec.stop'] and rpg.evaluate('window.__gum') == 0 and wav, (rc, rpg.evaluate('window.__gum'), wav))
        rctx.close()

        # 读's 伴读 goes to the app the same way
        go(pg, f'#/m/{PID}/read'); pg.wait_for_selector('#readAlong'); pg.wait_for_timeout(300)
        pg.click('#readAlong'); pg.wait_for_timeout(600)
        p = last('audio.play')
        check(dev, '伴读: the app plays it too', bool(p) and p.get('key') == f'v2:{owner}:read:{PID}' and btn('#readAlong').endswith('暂停'), (p and p.get('key'), btn('#readAlong')))
        check(dev, 'no server voice asked, no browser voice, no script errors', not tts and not pg.evaluate('window.__said.length') and not errs, (tts[:3], errs[:3]))
        ctx.close()
    finally:
        browser.close()


def ios_audio_run(pw):
    """iPhone (Safari / the home-screen app): a word, an example sentence and the learner's recording play on Web Audio
    from their first sound, under a 'playback' audio session (the ringer switch does not mute it) and named 「语流 · …」
    on the lock screen; where that cannot be (decoding fails, the type is refused, ?audio=element) the <audio> clip
    plays; a whole text keeps its <audio>, with the lock screen's controls and a page that follows a pause from outside."""
    dev = 'ios-audio'
    state = Path(tempfile.mkdtemp(prefix='flow-ui-ios-'))
    with socket.socket() as so:
        so.bind(('127.0.0.1', 0)); port = so.getsockname()[1]
    srv = subprocess.Popen([sys.executable, str(Path(__file__).with_name('ui_server.py')), str(port), str(state)], stdout=subprocess.DEVNULL, stderr=server_log(state),
                           env={**os.environ, 'FLOW_AUDIO_DIR': str(Path(__file__).with_name('ui-fixtures') / 'audio')})
    browser = None
    try:
        cfg = wait_for_server(state, srv); base, pid = cfg['base'], cfg['pid']
        word = json.loads((Path(__file__).with_name('ui-fixtures') / 'audio' / 'words' / 'index.json').read_text())['us']['drain']
        browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)

        sample = (Path(__file__).with_name('ui-fixtures') / 'tts-sample.mp3').read_bytes()

        def page(query='', refuse=False, undecodable=False, narration=False):
            ctx = browser.new_context(**DEVICES['phone'], user_agent=IPHONE_UA, locale='zh-CN', bypass_csp=True, service_workers='block')
            ctx.add_cookies([{'name': 'flow_session', 'value': cfg['learners']['phone']['token'], 'url': base}])
            ctx.add_init_script(IOS_AUDIO_FAKE + ('window.__wa.refuse = true;' if refuse else '') + ('window.__wa.failDecode = true;' if undecodable else ''))
            pg = ctx.new_page(); errs = []; asked = []
            pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
            pg.on('request', lambda r: asked.append(r.url.split(base, 1)[-1]) if '/audio/' in r.url else None)
            if narration:  # this server has the narration's timings, not its sound: a short mp3 stands in, before the page asks
                pg.route(f'**/audio/*/{pid}.mp4*', lambda r: r.fulfill(status=200, content_type='audio/mpeg', body=sample))
            pg.goto(base + '/' + query + '#/m/' + pid + '/read', wait_until='load'); settle(pg, '#reader'); pg.wait_for_timeout(500)
            return ctx, pg, errs, asked

        def tap_word(pg):
            pg.click('#reader .w:text-is("drains")'); pg.wait_for_selector('#sheetCard .word', timeout=5000); pg.wait_for_timeout(600)

        elements = "[...document.querySelectorAll('audio')].map(a => a.getAttribute('src') || '').filter(s => s.includes('/audio/words/'))"
        length = word[2] - word[1]
        clip_url = f"/audio/words/us/{word[0]}.aac?s={word[1]}&e={word[2]}&l=0.2"
        # 自动 (the default): Web Audio, from just before the word, under a 'playback' session, named on the lock screen
        ctx, pg, errs, asked = page()
        tap_word(pg)
        wa = pg.evaluate('window.__wa')
        st = wa['starts'][-1] if wa['starts'] else {}
        check(dev, 'by default a word plays on Web Audio from its clip: from just before the word for its length, at the reading speed',
              st and abs(st['off'] - 0.18) < 0.005 and abs(st['dur'] - (length + 0.06)) < 0.005 and st['rate'] == 1
              and any(clip_url in u for u in asked) and not pg.evaluate(elements), (st, asked[-3:]))
        check(dev, "the audio session is 'playback' (the ringer switch does not mute it), and the context was started inside the first tap",
              'playback' in wa['types'] and wa['created'] == 1 and wa['resumed'] >= 1, wa)
        title = pg.evaluate("navigator.mediaSession && navigator.mediaSession.metadata && navigator.mediaSession.metadata.title")
        check(dev, 'the lock screen and the Dynamic Island say 「语流 · 单词」, not an address', title == '语流 · 单词', title)
        pg.evaluate("Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true }); document.dispatchEvent(new Event('visibilitychange'))")
        wa = pg.evaluate('window.__wa')
        check(dev, 'leaving the page closes the context (iOS 26 home-screen apps went silent with an old one) and clears the lock screen',
              wa['closed'] == 1 and pg.evaluate("!(navigator.mediaSession && navigator.mediaSession.metadata)"), wa)
        pg.evaluate("Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true }); document.dispatchEvent(new Event('visibilitychange'))")
        # 我的 → 设置 → 单词读音方式: the switch the home-screen app can reach (no address bar there), kept on the phone
        pg.evaluate("document.querySelector('#sheet [data-close]').click()"); pg.wait_for_timeout(300)  # the word's card
        pg.evaluate("location.hash = '#/me'"); settle(pg); pg.wait_for_timeout(300)
        row = pg.text_content('#meSound') if pg.query_selector('#meSound') else ''
        pg.click('#meSound'); pg.wait_for_selector('#sheetCard [data-sound="compat"]', timeout=4000); pg.click('#sheetCard [data-sound="compat"]'); pg.wait_for_timeout(200)
        picked = pg.text_content('#meSoundV')
        pg.click('#sheetCard [data-lead="0.15"]'); pg.wait_for_timeout(200)
        leaded = pg.text_content('#meSoundV')
        pg.evaluate("document.querySelector('#sheet [data-close]').click()")
        pg.reload(wait_until='load'); settle(pg); pg.wait_for_timeout(300)
        kept = pg.text_content('#meSoundV') if pg.query_selector('#meSoundV') else ''
        check(dev, '我的 → 设置 has 单词读音方式 (连续 by default); 标准 and 0.15 s chosen there stay after the app is opened again',
              '单词读音方式' in row and '连续' in row and picked == '标准 · 前面 0.2 秒' and leaded == kept == '标准 · 前面 0.15 秒', (row, picked, leaded, kept))
        n = len(pg.evaluate('window.__wa.starts')); pg.evaluate("location.hash = '#/m/" + pid + "/read'"); settle(pg, '#reader'); pg.wait_for_timeout(400)
        asked.clear(); tap_word(pg)
        check(dev, '标准: the word plays its <audio> clip with the silence chosen (0.15 s), not Web Audio',
              any(clip_url.replace('l=0.2', 'l=0.15') in u for u in asked) and len(pg.evaluate('window.__wa.starts')) == n, asked[-3:])
        pg.wait_for_timeout(1500)
        check(dev, '标准: a clip that has ended lets its source go (WebKit then stops counting it for Now Playing)', not pg.evaluate(elements), pg.evaluate(elements))
        check(dev, 'no script errors (连续 and 标准)', not errs, errs[:3])
        ctx.close()
        # ?audio=element in Safari: the same 兼容模式; ?lead=: the silence in front (0.05–0.4 s)
        ctx, pg, errs, asked = page('?audio=element&lead=0.15')
        tap_word(pg)
        check(dev, '?audio=element is 标准, and ?lead=0.15 asks for a clip with 0.15 s of silence',
              not pg.evaluate('window.__wa.starts') and any(clip_url.replace('l=0.2', 'l=0.15') in u for u in asked), asked[-3:])
        pg.goto(base + '/?audio=auto&lead=auto#/m/' + pid + '/read', wait_until='load'); settle(pg, '#reader'); pg.wait_for_timeout(400)
        tap_word(pg)
        check(dev, '?audio=auto: Web Audio again', len(pg.evaluate('window.__wa.starts')) >= 1, pg.evaluate('window.__wa'))
        ctx.close()
        # decoding fails: the <audio> clip instead
        ctx, pg, errs, asked = page(undecodable=True)
        tap_word(pg)
        check(dev, 'a clip Web Audio cannot decode plays on an <audio> instead',
              not pg.evaluate('window.__wa.starts') and sum(clip_url in u for u in asked) >= 2, asked[-3:])  # fetched for Web Audio, then by the <audio>
        ctx.close()
        # neither the clip nor the sprite (audio-inventory.md, 语流 9): one line saying why, then the browser voice
        for off, line in ((False, '网络不好，这个词的读音没加载出来，先用浏览器的声音'), (True, '离线中，这个词的读音还没存到本机，先用浏览器的声音')):
            ctx, pg, errs, asked = page()
            pg.route('**/audio/words/**', lambda r: r.fulfill(status=404, content_type='application/json', body='{}'))
            pg.evaluate(TOASTS_JS)
            if off:
                pg.evaluate("Object.defineProperty(navigator, 'onLine', { get: () => false, configurable: true })")
            tap_word(pg); pg.wait_for_timeout(1500)
            said = pg.evaluate('window.__toasts') or []
            check(dev, f"no word sound at all{' (offline)' if off else ''}: it says why, then the browser voice reads it", line in said, said)
            ctx.close()
        # the type refused (a browser that does not let the page set it): <audio> clips, which the ringer switch does not mute
        ctx, pg, errs, asked = page(refuse=True)
        tap_word(pg)
        wa = pg.evaluate('window.__wa')
        check(dev, "where 'playback' is refused, words play their <audio> clip (no Web Audio, so the ringer switch cannot mute them)",
              not wa['starts'] and 'playback' in wa['types'] and any(clip_url in u for u in asked), (wa, asked[-3:]))
        ctx.close()
        # 语速 1.5× (the owner, 2026-11-26: at 1.5× a tapped word came out fast too): a word plays at 1×, on Web Audio and
        # on its <audio> clip, in 读 and in 精听; 播放全文 before and after it reads at 1.5×
        sped = "[...document.querySelectorAll('audio')].find(a => !a.paused && a.currentTime > 0)"
        rates = "(() => { window.__rates = []; const p = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = function () { window.__rates.push([this.getAttribute('src') || '', this.playbackRate]); return p.apply(this, arguments); }; })()"
        word_rates = "(window.__rates || []).filter(x => x[0].includes('/audio/words/')).map(x => x[1])"
        for query in ('', '?audio=element'):
            ctx, pg, errs, asked = page(query, narration=True)
            pg.evaluate("localStorage.setItem('flow-next-rate', '1.5')"); pg.reload(wait_until='load'); settle(pg, '#reader'); pg.wait_for_timeout(400)
            pg.evaluate(rates); n = len(pg.evaluate('window.__wa.starts'))
            tap_word(pg)
            read = [x['rate'] for x in pg.evaluate('window.__wa.starts')[n:]] + pg.evaluate(word_rates)
            pg.evaluate("document.querySelector('#sheet [data-close]').click()"); pg.wait_for_timeout(300)
            pg.evaluate("location.hash = '#/m/" + pid + "/listen'"); settle(pg, '#playAll'); pg.wait_for_timeout(600)
            bar = pg.text_content('.mini-player .speed-set') or ''
            pg.click('#playAll'); pg.wait_for_function(f"!!{sped}", timeout=8000); before = pg.evaluate(f"{sped}.playbackRate")
            pg.evaluate(rates); n = len(pg.evaluate('window.__wa.starts'))
            if pg.query_selector('#bfSkip'):  # 先盲听 (a B1 learner's first listen): the text shown, so a word can be tapped
                pg.click('#bfSkip'); pg.wait_for_timeout(200)
            pg.click('#view .line .txt [data-w="drains"]'); pg.wait_for_selector('#sheetCard .word', timeout=5000); pg.wait_for_timeout(600)
            heard = [x['rate'] for x in pg.evaluate('window.__wa.starts')[n:]] + pg.evaluate(word_rates)
            pg.evaluate("document.querySelector('#sheet [data-close]').click()"); pg.wait_for_timeout(300)
            pg.evaluate("(m => { const b = m && !m.hidden && m.querySelector('.stop'); if (b) b.click(); })(document.querySelector('.mini-player'))"); pg.wait_for_timeout(300)
            pg.click('#playAll'); pg.wait_for_function(f"!!{sped}", timeout=8000); after = pg.evaluate(f"{sped}.playbackRate")
            check(dev, f"语速 1.5×{' (标准)' if query else ''}: a tapped word plays at 1× in 读 and in 精听; 播放全文 reads at 1.5× before and after it",
                  bar == '1.5×' and read and heard and set(read + heard) == {1} and before == after == 1.5, (bar, read, heard, before, after))
            check(dev, f"no script errors (语速 1.5×{', 标准' if query else ''})", not errs, errs[:3])
            pg.evaluate("(m => { const b = m && !m.hidden && m.querySelector('.stop'); if (b) b.click(); })(document.querySelector('.mini-player'))")
            ctx.close()
        # 语速 0.75× on an iPhone, AI 朗读 sentence by sentence (the user, 2026-12-01: 「变速声音不对」): never through Web
        # Audio, whose speed moves the pitch; the <audio>, pitch kept, and still 0.75× on the next sentence's new file
        # Do not log raw import replies, browser exceptions, URLs or material text.
        ctx = None
        stage, diag = 'fixture', {'material': []}
        try:
            ctx, pg, errs, asked = page()
            stage = 'import'
            status, pack = pg.evaluate("([t, csrf]) => fetch('/api/next/import', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, "
                              "body: JSON.stringify({title: '慢速', text: t})}).then(async r => [r.status, (await r.json().catch(() => null))?.id])",
                              ['The small café opens at seven every morning. I order the same cup of tea each day. The owner knows my name and my favourite seat. We rarely talk for very long. Outside, the buses are already full of people. By eight the room is warm and loud.', cfg['learners']['phone']['csrf']])
            diag['import'] = status
            if not (200 <= status < 300 and isinstance(pack, str) and pack):
                raise AssertionError
            # Rate is read at startup. A fresh page shares storage and opens the target once,
            # without racing a same-document hash navigation against a reload.
            stage = 'open'
            pg.evaluate("localStorage.setItem('flow-next-rate', '0.75')")
            pg.close()
            pg = ctx.new_page()
            pg.on('pageerror', lambda _: errs.append(True))
            material = base + '/api/next/material?id=' + pack
            pg.on('response', lambda r: diag['material'].append(r.status) if r.url == material else None)
            target = base + '/#/m/' + pack + '/listen'
            pg.goto(target, wait_until='load')
            stage = 'listen'
            mode = '#view [data-mode="listen"]'
            pg.wait_for_selector(mode + ', #view #retry')
            diag['target'] = pg.url == target and pg.evaluate("document.querySelector('.study-head h1')?.textContent === '慢速'")
            diag['retry'] = pg.is_visible('#view #retry')
            if not diag['target'] or diag['retry'] or 200 not in diag['material']:
                raise AssertionError
            pg.wait_for_selector('#splash', state='detached')
            pg.click(mode)
            pg.wait_for_selector('#playAll')
            stage = 'play'
            pg.evaluate("(() => { window.__rates = []; const p = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = function () { const a = this; setTimeout(() => { if (/\\/audio\\/(own|tts)\\/|^blob:/.test(a.src) && a.duration > 0.5) window.__rates.push([a.src, a.playbackRate, a.preservesPitch]); }, 120); return p.apply(this, arguments); }; })()")
            n = len(pg.evaluate('window.__wa.starts')); pg.click('#playAll')
            pg.wait_for_function("new Set(window.__rates.map(x => x[0])).size >= 2", timeout=15000)
            got = pg.evaluate('window.__rates')
            wa = pg.evaluate('window.__wa.starts')[n:]
            diag.update(sources=len({x[0] for x in got}), rate_ok=all(x[1] == 0.75 for x in got),
                        pitch_ok=all(x[2] for x in got), web_rate_ok=all(w['rate'] == 1 for w in wa))
            check(dev, '语速 0.75×, AI 朗读: each sentence on its <audio> at 0.75× with the pitch kept, nothing through Web Audio',
                  diag['sources'] >= 2 and diag['rate_ok'] and diag['pitch_ok'] and diag['web_rate_ok'], diag)
            check(dev, 'no script errors (语速 0.75×)', not errs, len(errs))
            pg.evaluate("localStorage.removeItem('flow-next-rate')"); clear_progress(pg)
        except Exception as exc:
            check(dev, '语速 0.75×: imported material and playback', False,
                  dict(stage=stage, error=type(exc).__name__, **diag))
        finally:
            if ctx:
                ctx.close()
        # a whole text: <audio> (the lock screen controls it), named, and a pause from outside shows on the page
        ctx, pg, errs, asked = page(narration=True)
        pg.evaluate("location.hash = '#/m/" + pid + "/listen'"); settle(pg, '#playAll'); pg.wait_for_timeout(600)
        pg.click('#playAll')
        playing = "[...document.querySelectorAll('audio')].find(a => !a.paused && a.currentTime > 0)"  # the narration (its preloaded copy is a blob: URL)
        pg.wait_for_function(f"!!{playing}", timeout=8000)
        pg.evaluate(f"window.__nar = {playing}")
        ms = pg.evaluate("({ title: navigator.mediaSession.metadata && navigator.mediaSession.metadata.title, artist: navigator.mediaSession.metadata && navigator.mediaSession.metadata.artist, state: navigator.mediaSession.playbackState, acts: Object.keys(window.__wa.ms).filter(k => window.__wa.ms[k]) })")
        check(dev, 'a whole text: the lock screen shows 「语流 · 标题」 and 「语流 Flow」 with play, pause, previous and next sentence',
              (ms['title'] or '').startswith('语流 · ') and (ms['artist'] or '') == '语流 Flow' and ms['state'] == 'playing' and {'play', 'pause', 'previoustrack', 'nexttrack'} <= set(ms['acts']), ms)
        nar = "window.__nar"
        pg.evaluate(f"{nar}.pause()"); pg.wait_for_timeout(300)  # what a call does
        mini = pg.evaluate("({ label: document.querySelector('.mini-player .lbl').textContent, resume: !!document.querySelector('.mini-player .resume'), state: navigator.mediaSession.playbackState })")
        check(dev, 'paused by a call: the page says 已暂停 with 继续 (not still playing), and so does the lock screen',
              mini['label'] == '已暂停' and mini['resume'] and mini['state'] == 'paused', mini)
        pg.click('.mini-player .resume'); pg.wait_for_timeout(400)
        mini = pg.evaluate(f"({{ resume: !!document.querySelector('.mini-player .resume'), playing: !{nar}.paused, state: navigator.mediaSession.playbackState }})")
        check(dev, '继续 plays on from where it was', mini['playing'] and not mini['resume'] and mini['state'] == 'playing', mini)
        t0 = pg.evaluate(f"{nar}.currentTime"); pg.evaluate('window.__wa.ms.nexttrack()'); pg.wait_for_timeout(200)
        check(dev, "the lock screen's next goes to the next sentence", pg.evaluate(f"{nar}.currentTime") > t0, (t0, pg.evaluate(f"{nar}.currentTime")))
        pg.evaluate("(m => { const b = m && !m.hidden && m.querySelector('.stop'); if (b) b.click(); })(document.querySelector('.mini-player'))"); pg.wait_for_timeout(300)  # or the short sample ended
        check(dev, '停止 (or the end) clears the lock screen', pg.evaluate("!navigator.mediaSession.metadata && navigator.mediaSession.playbackState === 'none'"), pg.evaluate("navigator.mediaSession.playbackState"))
        check(dev, 'no script errors (a whole text)', not errs, errs[:3])
        ctx.close()
    finally:
        if browser:
            browser.close()
        srv.terminate()

# every toast as it is set (two in a row replace each other on screen); window.__toasts
TOASTS_JS = """() => { const el = document.getElementById('toast'), d = Object.getOwnPropertyDescriptor(Node.prototype, 'textContent'); window.__toasts = [];
  Object.defineProperty(el, 'textContent', { configurable: true, get() { return d.get.call(this); }, set(v) { window.__toasts.push(v); d.set.call(this, v); } }); }"""


def wechat_run(pw):
    dev = 'wechat'
    state = Path(tempfile.mkdtemp(prefix='flow-ui-wx-'))
    with socket.socket() as so:
        so.bind(('127.0.0.1', 0)); port = so.getsockname()[1]
    srv = subprocess.Popen([sys.executable, str(Path(__file__).with_name('ui_server.py')), str(port), str(state)], stdout=subprocess.DEVNULL, stderr=server_log(state),
                           env={**os.environ, 'FLOW_AUDIO_DIR': str(Path(__file__).with_name('ui-fixtures') / 'audio')})
    try:
        cfg = wait_for_server(state, srv); base, pid = cfg['base'], cfg['pid']
        browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
        ctx = browser.new_context(**DEVICES['phone'], user_agent=WECHAT_UA, locale='zh-CN', bypass_csp=True)
        ctx.add_cookies([{'name': 'flow_session', 'value': cfg['learners']['phone']['token'], 'url': base}])
        ctx.add_init_script(WECHAT_RULES)
        pg = ctx.new_page(); errors = []
        pg.on('pageerror', lambda e: errors.append(page_error(pg, e)))
        pg.goto(base + '/#/', wait_until='networkidle'); settle(pg)
        guide = pg.text_content('.wx-guide') if pg.query_selector('.wx-guide') else ''
        check(dev, 'the first visit points at the ··· menu: two steps, and a way to copy the address', '「···」' in guide and '在浏览器打开' in guide and pg.is_visible('#wxCopy'), guide[:80])
        pg.click('#wxStay'); pg.wait_for_timeout(150)
        bar = pg.text_content('.wx-bar') if pg.query_selector('.wx-bar') else ''
        check(dev, 'a slim bar says how to open the page in the browser', '在浏览器打开' in bar and pg.is_visible('.wx-bar .wx-x'), bar[:80])
        pg.click('.wx-bar .wx-x'); pg.reload(); settle(pg)
        check(dev, 'the bar, once closed, stays away', pg.query_selector('.wx-bar') is None)
        plays = lambda: pg.evaluate('window.__plays')
        # listen: the first tap unlocks both players; 播放全文 starts the narration inside the tap
        pg.evaluate("location.hash = '#/m/" + pid + "/listen'"); settle(pg, '#playAll'); pg.wait_for_timeout(400)
        pg.click('#playAll'); pg.wait_for_timeout(300)
        nar = [x for x in plays() if pid in x['src']]
        check(dev, '播放全文 starts the recording inside the tap', nar and nar[-1]['ok'] and nar[-1]['tap'], plays()[-3:])
        if pg.is_visible('.mini-player .stop'):
            pg.click('.mini-player .stop')
        # read: 伴读 starts inside the tap, because the timings were fetched when the page opened
        pg.evaluate("location.hash = '#/m/" + pid + "/read'"); settle(pg, '#reader'); pg.wait_for_timeout(500)
        n0 = len(plays()); pg.click('#readAlong'); pg.wait_for_timeout(300)
        new = plays()[n0:]
        check(dev, '伴读 starts the recording inside the tap', new and new[0]['ok'] and new[0]['tap'], new)
        pg.click('#readAlong'); pg.wait_for_timeout(200)
        # a word: its recorded pronunciation, started after the look-up arrives, on the player the first tap unlocked
        n0 = len(plays()); pg.click('#reader .w:text-is("drains")'); pg.wait_for_selector('#sheetCard .word', timeout=5000); pg.wait_for_timeout(400)
        new = [x for x in plays()[n0:] if '/audio/words/' in x['src']]
        check(dev, 'a looked-up word plays its recording (no browser voice here)', new and all(x['ok'] for x in new), plays()[n0:])
        pg.evaluate("document.querySelector('#sheet [data-close]').click()"); pg.wait_for_timeout(200)
        # review: a card says its word when it appears (after the queue arrives) and again on the speaker button
        n0 = len(plays()); pg.evaluate("location.hash = '#/review'"); settle(pg); pg.wait_for_timeout(800)
        if pg.query_selector('#sayW'):
            pg.click('#sayW'); pg.wait_for_timeout(400)
        new = [x for x in plays()[n0:] if '/audio/words/' in x['src']]
        check(dev, 'a review card says its word, by itself and on the speaker button', new and all(x['ok'] for x in new), plays()[n0:])
        # 雅思口语 Part 1: WeChat has no browser voice, so the examiner's question is on screen, with no "cannot play" notice
        pg.evaluate("location.hash = '#/speak/ielts/p1-mornings'"); settle(pg, '#ieStart'); pg.wait_for_timeout(2600)  # an earlier notice has gone
        n0 = len(plays())
        pg.evaluate("document.getElementById('toast').classList.remove('show')"); pg.click('#ieStart'); pg.wait_for_timeout(1500)
        note = pg.evaluate("(document.querySelector('.toast.show') || {}).textContent || ''")
        check(dev, '雅思口语 Part 1 starts: the question on screen, no notice about sound', pg.is_visible('#chat .msg.ai') and not note, note)
        # the server voice (tts_service): WeChat has no browser voice, so the examiner is heard through a stored mp3
        said = [x for x in plays()[n0:] if '/audio/tts/' in x['src']]
        check(dev, 'the examiner is heard in WeChat: the server voice, on the player the first tap unlocked', said and all(x['ok'] for x in said), plays()[n0:])
        check(dev, 'every sound started was one WeChat allows', all(x['ok'] for x in plays()), [x for x in plays() if not x['ok']][:3])
        check(dev, 'Android: words play from their sprite, as before (no clip)', all('.aac' not in x['src'] for x in plays() if '/audio/words/' in x['src']),
              [x['src'] for x in plays() if '/audio/words/' in x['src']][:3])
        check(dev, 'no script errors', not errors, errors[:3])
        # iPhone (Safari, the app on the home screen, WeChat): a word is its own small clip with 0.3 s of silence in front,
        # played from its start (word_clip.py: an iPhone waking its audio lost the start of a word played inside its sprite)
        ictx = browser.new_context(**DEVICES['phone'], user_agent=IPHONE_WECHAT_UA, locale='zh-CN', bypass_csp=True, service_workers='block')
        ictx.add_cookies([{'name': 'flow_session', 'value': cfg['learners']['phone']['token'], 'url': base}])
        ictx.add_init_script(WECHAT_RULES)
        ip = ictx.new_page(); ierrors = []
        ip.on('pageerror', lambda e: ierrors.append(page_error(ip, e)))
        iplays = lambda: ip.evaluate('window.__plays')
        word = lambda: (ip.click('#reader .w:text-is("drains")'), ip.wait_for_selector('#sheetCard .word', timeout=5000), ip.wait_for_timeout(700))
        ip.goto(base + '/#/m/' + pid + '/read', wait_until='load'); settle(ip, '#reader'); ip.wait_for_timeout(600)
        away = lambda: [ip.click(sel) for sel in ('#wxStay', '.wx-bar .wx-x') if ip.query_selector(sel) and ip.is_visible(sel)]  # WeChat's first-visit guide
        away(); ip.wait_for_timeout(200)
        word()
        new = [x for x in iplays() if '/audio/words/' in x['src']]
        check(dev, 'iPhone: a looked-up word plays its own clip (.aac, from its start), as WeChat allows',
              new and all(x['ok'] and '.aac?s=' in x['src'] for x in new), new)
        clip = next(x['src'] for x in new if '.aac?s=' in x['src']) if new else ''
        # it plays to its end, then lets its source go (no Now Playing for it after that)
        ip.wait_for_function("![...document.querySelectorAll('audio')].some(x => (x.getAttribute('src') || '').includes('.aac'))", timeout=5000)
        info = ip.evaluate("""async u => { const r = await fetch(u); const b = await r.arrayBuffer();
          const buf = await new OfflineAudioContext(1, 1, 44100).decodeAudioData(b);
          return { type: r.headers.get('content-type'), dur: buf.duration, ended: true }; }""", clip)
        idx = json.loads((Path(__file__).with_name('ui-fixtures') / 'audio' / 'words' / 'index.json').read_text())['us']['drain']
        want = 0.2 + (idx[2] - idx[1])  # silence, then the word (its quiet tail trimmed, to the end of a frame)
        check(dev, 'iPhone: the clip is audio/aac with 0.2 s of silence and the whole word, and it plays to its end',
              info and info['type'].startswith('audio/aac') and want - 0.12 <= info['dur'] <= want + 0.15 and info['ended'], (info, want))
        # no clip from the server (an older server, an error): the word plays from its sprite, as before
        ip.route('**/*.aac*', lambda r: r.fulfill(status=404, content_type='application/json', body='{}'))
        ip.reload(wait_until='load'); settle(ip, '#reader'); ip.wait_for_timeout(600); away()
        n0 = len(iplays()); word()
        new = [x for x in iplays()[n0:] if '/audio/words/' in x['src']]
        check(dev, 'iPhone: without a clip, the sprite plays instead', any('.aac' not in x['src'] and x['ok'] for x in new), new)
        # neither the clip nor the sprite, and WeChat has no browser voice either: how to hear it, nothing about a voice
        ip.route('**/audio/words/**', lambda r: r.fulfill(status=404, content_type='application/json', body='{}'))
        ip.reload(wait_until='load'); settle(ip, '#reader'); ip.wait_for_timeout(600); away(); ip.evaluate(TOASTS_JS)
        word(); ip.wait_for_timeout(800)
        said = ip.evaluate('window.__toasts') or []
        check(dev, 'iPhone WeChat: no word sound and no browser voice: it says how to hear it, not 「先用浏览器的声音」',
              any('在浏览器打开' in t for t in said) and not any('先用浏览器的声音' in t for t in said), said)
        check(dev, 'iPhone: no script errors', not ierrors, ierrors[:3])
        ictx.close()
        browser.close()
    finally:
        srv.terminate()


# ---- layout on every page and in the states learners reach (a test's result, an open fold, each kind of review card),
# on a phone and a small phone, dark and light, in Chrome and (when installed) WebKit, the engine of iPhone Safari.
# Each check is a kind of fault found on phones, looked for everywhere at once:
#   wide      the page is wider than the screen, so it slides sideways (and iOS lets it zoom out, carrying the bars);
#   beyond    something reaches past the screen's edge (cut off, or pushing the page wider);
#   squeezed  text squeezed into a column about one character wide (two layouts fighting over one class name);
#   fixed-in  a fixed bar inside a box that moves or transforms (it is carried along instead of staying put);
#   tabs      after scrolling a long page to the end, the tab bar is still at the bottom of the screen;
#   q-top     a review question without a word to show starts near the top, not under a screen of empty space.
AUDIT_JS = r"""() => {
  const W = innerWidth, H = innerHeight, out = { wide: document.scrollingElement.scrollWidth - W, beyond: [], squeezed: [], fixedIn: [] };
  const name = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.classList.length ? '.' + [...el.classList].slice(0, 3).join('.') : '');
  // a scroller or a clipping box of its own (not the page's main column) holds what reaches past it on purpose
  const held = el => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
    if (p.tagName === 'MAIN') continue; const ox = getComputedStyle(p).overflowX; if (ox !== 'visible') return true; } return false; };
  const flagged = [];
  for (const el of document.querySelectorAll('body *')) {
    if (el.closest('.skip, .sr-only, [hidden], #sheet[hidden]')) continue;
    const r = el.getBoundingClientRect(); if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    const straddles = (r.left < -1 && r.right > 0) || (r.right > W + 1 && r.left < W);
    if (straddles && cs.position !== 'fixed' && !held(el) && !flagged.some(f => f.contains(el))) { flagged.push(el); out.beyond.push(name(el) + ' ' + Math.round(r.left) + '…' + Math.round(r.right)); }
    const own = [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join('');
    if (own.length >= 2) { const fs = parseFloat(cs.fontSize) || 16, lh = parseFloat(cs.lineHeight) || fs * 1.5;
      if (r.width < fs * 1.6 && r.height > lh * 2.5) out.squeezed.push(name(el) + ' "' + own.slice(0, 12) + '"'); }
    if (cs.position === 'fixed') for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      const ps = getComputedStyle(p), bf = ps.backdropFilter || ps.webkitBackdropFilter || 'none';
      if (ps.position === 'sticky' || ps.transform !== 'none' || ps.filter !== 'none' || bf !== 'none' || ps.perspective !== 'none' || /paint|layout|strict|content/.test(ps.contain || '') || /transform|filter/.test(ps.willChange || '')) {
        out.fixedIn.push(name(el) + ' inside ' + name(p)); break; } }
  }
  return out;
}"""
TABS_JS = """() => { const t = document.querySelector('.tabs'); if (!t) return null; const cs = getComputedStyle(t);
  if (cs.position !== 'fixed' || cs.display === 'none') return null; return Math.round(innerHeight - t.getBoundingClientRect().bottom); }"""
CARD_STILL_JS = """() => { if (document.querySelector('#view .review.out')) return false;
  const r = document.querySelector('#view .review'); if (!r) return true;
  return !r.getAnimations({ subtree: true }).some(a => a.playState === 'running' && isFinite(a.effect.getComputedTiming().endTime))
    && getComputedStyle(r).transform === 'none'; }"""
def card_still(pg, timeout=4000):
    """The card that left (.review.out slides 24 px over .22 s) is gone and the one on screen has stopped moving. A slow
    runner otherwise acts on, or measures, a card still on its way (CI 12-09: layout card 2 at -5 px, phone-land
    review steps lost). A card that never settles is left to the checks."""
    try:
        pg.wait_for_function(CARD_STILL_JS, timeout=timeout, polling=50)
    except Exception:
        pass


QTOP_JS = """() => { const r = document.querySelector('#view .review'); if (!r || !r.querySelector('.qopts, #fixIn') || r.querySelector('.wordbig')) return null;
  const f = r.querySelector('.rtag') || r.firstElementChild; return f ? Math.round(f.getBoundingClientRect().top / innerHeight * 100) : null; }"""


def layout_run(pw, engine):
    dev = 'layout-' + engine
    try:
        browser = pw.webkit.launch() if engine == 'webkit' else pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    except Exception as e:
        if engine == 'webkit' and 'webkit' not in ONLY:  # not installed here (CI): the Chrome run still covers the rest
            print(f'SKIP [{dev}] WebKit is not installed (python -m playwright install webkit)'); return
        raise
    found = {}  # (size, theme, kind) -> [where: what]

    def note(where, size, theme, res):
        for kind in ('beyond', 'squeezed', 'fixedIn'):
            for x in res[kind][:4]:
                found.setdefault((size, theme, kind), []).append(f'{where}: {x}')
        if res['wide'] > 1:
            found.setdefault((size, theme, 'wide'), []).append(f"{where}: +{res['wide']} px")
    try:
        for (w, h), theme in ((390, 844), 'dark'), ((360, 780), 'light'), ((390, 844), 'light'), ((360, 780), 'dark'):
            size = f'{w}'
            opts = dict(viewport={'width': w, 'height': h}, has_touch=True, device_scale_factor=2, color_scheme=theme, locale='zh-CN', bypass_csp=True)
            if engine != 'webkit':
                opts['is_mobile'] = True
            ctx = browser.new_context(**opts)
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
            pg = ctx.new_page(); pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
            audit = lambda where: note(where, size, theme, pg.evaluate(AUDIT_JS))
            for p in PAGES:
                go(pg, p); audit(p)
            # the states behind a tap: the statistics fold on 单词, the end of the vocabulary test, the placement result
            go(pg, '#/cards'); pg.evaluate("() => { const d = document.getElementById('vStats'); if (d) d.open = true; }"); pg.wait_for_timeout(250); audit('#/cards (统计 open)')
            go(pg, '#/vocab/test')
            for _ in range(240):
                if not pg.query_selector('[data-a="1"]'):
                    break
                pg.click('[data-a="1"]')
            pg.wait_for_selector('#view .done-card', timeout=8000); pg.wait_for_timeout(300); audit('#/vocab/test (result)')
            go(pg, '#/placement')
            if pg.query_selector('#pStart'):
                pg.click('#pStart'); pg.wait_for_timeout(300)
            placed = lambda: pg.evaluate("() => [...document.querySelectorAll('#view .place .kicker')].some(k => k.textContent.includes('小测结果'))")
            for _ in range(60):  # 「不会」 to every question: the test ends early, at the result
                if placed():
                    break
                s = pg.query_selector('#pSkip:not([disabled])')
                if s:
                    s.click()
                pg.wait_for_timeout(350)
            if placed():
                audit('#/placement (result)')
            else:
                found.setdefault((size, theme, 'beyond'), []).append('#/placement: the result was not reached, so not checked')
            # review: each card as it comes, answered so the next one shows; questions start near the top
            go(pg, '#/review/other'); pg.wait_for_timeout(300); asked = 0
            for k in range(40):  # 错题和句型 (#344): questions, and saved sentences or patterns before them
                card_still(pg)
                if not pg.query_selector('#view .review') or asked:
                    break  # a question is checked and left unanswered, so it is still due for the next run
                audit(f'#/review card {k + 1}')
                top = pg.evaluate(QTOP_JS)
                asked += top is not None
                if top is not None and top > 40:
                    found.setdefault((size, theme, 'q-top'), []).append(f'#/review card {k + 1}: question starts {top}% down the screen')
                if top is not None:
                    continue
                b = pg.query_selector('.qopt:not([disabled])') or pg.query_selector('#fixNo') or pg.query_selector('#giveup') or pg.query_selector('.choice button[data-claim="forgot"]') or pg.query_selector('.choice button[data-self]')
                if not b:
                    break
                b.click(); pg.wait_for_timeout(250)
                for sel in ('#view #go', '#view [data-rate="again"]', '#view [data-rate]'):  # the answer side: 下一个, or a rating
                    nb = pg.query_selector(sel)
                    if nb and nb.is_visible():
                        nb.click(); pg.wait_for_timeout(250); break
            if not asked:
                found.setdefault((size, theme, 'q-top'), []).append('#/review/other: no question card came up, so none was checked')
            # the tab bar stays at the bottom of the screen when a long page is scrolled to its end
            for p in ('#/library', '#/cards', '#/guide'):
                go(pg, p); pg.evaluate('window.scrollTo(0, document.scrollingElement.scrollHeight)'); pg.wait_for_timeout(500)
                gap = pg.evaluate(TABS_JS)
                if gap is not None and abs(gap) > 2:
                    found.setdefault((size, theme, 'tabs'), []).append(f'{p}: tab bar {gap} px above the bottom')
                pg.evaluate('window.scrollTo(0, 0)')
            ctx.close()
        for kind, label in (('wide', 'no page is wider than the screen'), ('beyond', 'nothing reaches past the edge of the screen'),
                            ('squeezed', 'no text squeezed into a narrow column'), ('fixedIn', 'fixed bars are not carried by a moving box'),
                            ('tabs', 'the tab bar stays at the bottom of long pages'), ('q-top', 'review questions start near the top')):
            bad = {f'{s}px {t}': v for (s, t, k), v in found.items() if k == kind}
            check(dev, label, not bad, json.dumps(bad, ensure_ascii=False)[:380])
    finally:
        browser.close()


# ---- the experience round: 复读 in 听, 撤销 in review, 字号和行距, and a first visit that can start with an article
FAKE_TTS = """(() => { window.__said = []; if (!window.speechSynthesis) return;
  speechSynthesis.speak = u => { window.__said.push(u.text); setTimeout(() => { u.onstart && u.onstart(); u.onend && u.onend(); }, 40); };
  speechSynthesis.cancel = () => {}; speechSynthesis.getVoices = () => []; })();"""


def ux_run(pw):
    dev = 'ux'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    phone = dict(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True)
    try:
        ctx = browser.new_context(**phone)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['a2']['token'], 'url': BASE}])
        ctx.add_init_script(FAKE_TTS)
        pg = ctx.new_page(); pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
        # the server out of order with no message of ours (nginx's 502 page while it restarts): plain words, no status code
        pg.route('**/api/next/report*', lambda r: r.fulfill(status=502, content_type='text/html', body='<html><body><h1>502 Bad Gateway</h1>nginx</body></html>'))
        go(pg, '#/report'); pg.wait_for_selector('#view .empty', timeout=5000)
        said = pg.text_content('#view .empty') or ''
        check(dev, 'a server error without a message of ours reads 「服务暂时有点忙，请稍后重试」, no status code', '服务暂时有点忙' in said and '502' not in said and '请求失败' not in said, said[:80])
        pg.unroute('**/api/next/report*')
        # 复读: 3 遍, no pause: one tap on a sentence says it three times. The server voice is off on this page (the server's
        # own answer when it is), so the browser voice, faked to end at once, says it and the three times can be counted
        pg.route('**/api/next/tts', lambda r: r.fulfill(status=503, json={'error': '服务器朗读没有开启', 'code': 'off'}))
        go(pg, f'#/m/{PID}/listen'); pg.wait_for_selector('.mini-player .speed-set', timeout=5000)
        pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet [data-rep="3"]', timeout=4000)  # 播放设置 from 「1×」 in 精听's bar
        pg.click('#sheet [data-rep="3"]'); pg.click('#psDone'); pg.wait_for_timeout(200); pg.evaluate('window.__said = []')
        pg.click('[data-say="0"]'); pg.wait_for_timeout(30)
        mini = pg.is_visible('.mini-player:not(.idle)')  # the stop button while it repeats (the bar goes back to 播放全文 after the last time)
        pg.wait_for_timeout(900)
        said = pg.evaluate('window.__said')
        check(dev, '复读: a sentence is said three times, with a stop button on screen meanwhile', len(said) == 3 and len(set(said)) == 1 and mini, (len(said), mini))
        pg.unroute('**/api/next/tts')
        # 复读 on the path learners hear: the server voice. A 0.3 s silent WAV for the sentence (its own page with the service
        # worker held off, so the test answers the file), each play() of it counted: three, and the stop button meanwhile
        import io, wave
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b'\0\0' * 4800)
        short = buf.getvalue()
        c2 = browser.new_context(**phone, service_workers='block')
        c2.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['a2']['token'], 'url': BASE}])
        c2.add_init_script(FAKE_TTS)
        c2.add_init_script("""(() => { window.__plays = []; const p = HTMLMediaElement.prototype.play;
            HTMLMediaElement.prototype.play = function () { window.__plays.push(this.getAttribute('src') || ''); return p.apply(this, arguments); }; })()""")
        p2 = c2.new_page()
        p2.route('**/api/next/tts', lambda r: r.fulfill(json={'url': '/audio/tts/us-f/ux-short-0001.wav', 'made': False}))
        p2.route('**/audio/tts/us-f/ux-short-0001.wav', lambda r: r.fulfill(status=200, content_type='audio/wav', body=short))
        p2.goto(BASE + f'/#/m/{PID}/listen', wait_until='networkidle'); settle(p2, '.mini-player .speed-set')
        p2.click('.mini-player .speed-set'); p2.wait_for_selector('#sheet [data-rep="3"]', timeout=4000)
        p2.click('#sheet [data-rep="3"]'); p2.click('#psDone'); p2.wait_for_timeout(200); p2.evaluate('window.__plays = []; window.__said = []')
        p2.click('[data-say="0"]'); p2.wait_for_timeout(60)
        mini2 = p2.is_visible('.mini-player:not(.idle)')
        p2.wait_for_function("window.__plays.filter(s => s.includes('ux-short')).length >= 3", timeout=8000)
        p2.wait_for_timeout(900)  # a fourth would have started by now
        got = p2.evaluate("({ plays: window.__plays.filter(s => s.includes('ux-short')).length, said: window.__said.length, mini: !!document.querySelector('.mini-player:not([hidden]):not(.idle)') })")
        check(dev, '复读 in the server voice: the sentence is played three times (each time it ends, the next), not the browser voice, a stop button meanwhile',
              got['plays'] == 3 and got['said'] == 0 and mini2 and not got['mini'], {**got, 'mini_while': mini2})
        # A refused sentence uses local speech without disabling a previous recording on this page.
        p2.route('**/api/next/tts', lambda r: r.fulfill(status=429, json={'code': 'cap', 'error': '个人朗读额度不足'}))
        p2.evaluate("window.__plays = []; window.__said = []")
        p2.click('[data-say="1"]')
        p2.wait_for_function("window.__said.some(x => x.trim())", timeout=5000)
        p2.wait_for_timeout(700)
        p2.click('[data-say="0"]')
        p2.wait_for_function("window.__plays.some(s => s.includes('ux-short'))", timeout=5000)
        check(dev, '朗读额度不足时改用本机声音，仍能听已生成的句子', True)
        p2.goto(BASE + '/#/me', wait_until='networkidle')
        p2.click('#meAi')
        p2.wait_for_selector('[data-voice-usage]')
        check(dev, 'AI 用量分别显示朗读总量和导入余额',
              p2.locator('.voice-balance').count() == 2 and '00:00' in p2.inner_text('[data-voice-usage]'))
        c2.close()
        # the browser voice as iOS sometimes treats it (语流 07, iPhone 17e and iPad simulators): an utterance spoken right
        # after cancel() ends at once without starting, or never starts. 播放全文 with the server voice off: dropped once,
        # the sentence is said again and the text goes on; dropped every time, or never started, the text waits paused at
        # that sentence with why, instead of racing to its end (marked heard) or sitting there "playing". The blank
        # utterance the first tap speaks to unlock the voice is left out
        drops = {
            'once': "let n = 0; speechSynthesis.speak = u => { if (!u.text.trim()) return; window.__said.push(u.text); const k = n++; setTimeout(() => { if (k > 0 && u.onstart) u.onstart(); u.onend && u.onend(); }, 30); };",
            'always': "speechSynthesis.speak = u => { if (!u.text.trim()) return; window.__said.push(u.text); setTimeout(() => { u.onend && u.onend(); }, 30); };",
            'never': "speechSynthesis.speak = u => { if (!u.text.trim()) return; window.__said.push(u.text); };",
            'throws': "speechSynthesis.speak = u => { if (!u.text.trim()) return; window.__said.push(u.text); throw new Error('refused'); };",
            'no-end': "speechSynthesis.speak = u => { if (!u.text.trim()) return; window.__said.push(u.text); setTimeout(() => { u.onstart && u.onstart(); }, 30); };",
            # 'speaking' for ever, no end (语流 B5's boundary probe, 2026-11-25): an iPad reports two words, then nothing;
            # a voice that reports every word but never the end
            'stuck': "let on = false; Object.defineProperty(speechSynthesis, 'speaking', { get: () => on, configurable: true }); speechSynthesis.cancel = () => { on = false; }; "
                     "speechSynthesis.speak = u => { if (!u.text.trim()) return; window.__said.push(u.text); on = true; const ws = [...u.text.matchAll(/\\S+/g)]; "
                     "setTimeout(() => { u.onstart && u.onstart(); }, 30); setTimeout(() => ws.slice(0, 2).forEach(w => u.onboundary && u.onboundary({ name: 'word', charIndex: w.index })), 400); };",
            # voices there, but this sentence never started (an iPad offline, 语流 B5): no 「换 Safari 或 Chrome」, only why at the sentence
            'never-voices': "speechSynthesis.speak = u => { if (!u.text.trim()) return; window.__said.push(u.text); }; "
                            "speechSynthesis.getVoices = () => [{ name: 'Amélie', lang: 'fr-CA', voiceURI: 'Amélie' }]; window.__toasts = []; "  # a voice list, none the page assigns (a plain object as u.voice would throw)
                            "document.addEventListener('DOMContentLoaded', () => new MutationObserver(() => { const t = document.querySelector('.toast'); "
                            "if (t && t.textContent) window.__toasts.push(t.textContent); }).observe(document.body, { subtree: true, childList: true, characterData: true }));",
            'all-words': "let on = false; Object.defineProperty(speechSynthesis, 'speaking', { get: () => on, configurable: true }); speechSynthesis.cancel = () => { on = false; }; "
                         "speechSynthesis.speak = u => { if (!u.text.trim()) return; window.__said.push(u.text); on = true; const ws = [...u.text.matchAll(/\\S+/g)]; "
                         "setTimeout(() => { u.onstart && u.onstart(); }, 30); ws.forEach((w, k) => setTimeout(() => u.onboundary && u.onboundary({ name: 'word', charIndex: w.index }), 60 + k * 40)); };",
        }
        seen = {}
        for kind, js in drops.items():
            c3 = browser.new_context(**phone)
            c3.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['a2']['token'], 'url': BASE}])
            c3.add_init_script("(() => { window.__said = []; if (!window.speechSynthesis) return; speechSynthesis.cancel = () => {}; speechSynthesis.getVoices = () => []; " + js + " })()")
            p3 = c3.new_page()
            p3.route('**/api/next/tts', lambda r: r.fulfill(status=503, json={'error': '服务器朗读没有开启', 'code': 'off'}))
            p3.route('**/api/next/tts/have', lambda r: r.fulfill(status=503, json={'error': '服务器朗读没有开启', 'code': 'off'}))
            p3.goto(BASE + f'/#/m/{PID}/listen', wait_until='networkidle'); settle(p3, '#playAll')
            clear_progress(p3)
            p3.click('#playAll'); p3.wait_for_timeout({'never': 3400, 'never-voices': 3400, 'stuck': 4200, 'all-words': 5200}.get(kind, 1500))
            seen[kind] = p3.evaluate("""() => ({ said: window.__said.slice(), n: document.querySelectorAll('#view .line').length, toasts: (window.__toasts || []).join(' | '),
                ai: !!document.querySelector('.mini-player:not([hidden]) .ai-voice-note:not([hidden])'),
                btn: document.querySelector('#playAll').textContent.trim(), now: (document.querySelector('#view .line.now') || {dataset: {}}).dataset.i,
                note: (document.querySelector('#lsPrep') || {}).textContent || '', mini: (document.querySelector('.mini-player:not([hidden]) .lbl') || {}).textContent || '' })""")
            c3.close()
        # 「留时间跟说」 in 播放全文: the pause after a sentence is as long as that sentence (to say it back), not the next one.
        # A two-word sentence before a long one: the next starts after the 1.5 s minimum, not the ~11 s the long one gets
        c4 = browser.new_context(**phone)
        c4.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['a2']['token'], 'url': BASE}])
        c4.add_init_script("(() => { window.__said = []; localStorage.setItem('flow-next-loop', JSON.stringify({rep: 1, gap: -1})); if (!window.speechSynthesis) return; "
                           "speechSynthesis.cancel = () => {}; speechSynthesis.getVoices = () => []; speechSynthesis.speak = u => { if (!u.text.trim()) return; "
                           "window.__said.push([u.text, performance.now()]); setTimeout(() => { u.onstart && u.onstart(); u.onend && u.onend(); }, 30); }; })()")
        p4 = c4.new_page()
        p4.route('**/api/next/tts', lambda r: r.fulfill(status=503, json={'error': '服务器朗读没有开启', 'code': 'off'}))
        p4.route('**/api/next/tts/have', lambda r: r.fulfill(status=503, json={'error': '服务器朗读没有开启', 'code': 'off'}))
        p4.goto(BASE + '/', wait_until='networkidle'); settle(p4)
        body = ('Stop here. The old harbour town grew slowly around a single stone pier that fishermen had built by hand more than '
                'two hundred years ago, long before the railway came. Today the pier is quiet in the mornings, and visitors walk along '
                'it slowly to watch the small boats come back with their catch.')
        art = p4.evaluate("([t, csrf]) => fetch('/api/next/import', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, "
                          "body: JSON.stringify({title: '停顿', text: t})}).then(r => r.json())", [body, CFG['learners']['a2']['csrf']])
        p4.goto(BASE + f"/#/m/{art['id']}/listen", wait_until='networkidle'); settle(p4, '#playAll')
        p4.click('#playAll'); p4.wait_for_timeout(3200)
        said = p4.evaluate('window.__said')
        gap0 = round(said[1][1] - said[0][1]) if len(said) >= 2 else None
        check(dev, '留时间跟说: the pause after a sentence is as long as that sentence (2 words: the 1.5 s minimum), not the next one',
              said and said[0][0] == 'Stop here.' and gap0 is not None and 1400 <= gap0 <= 2600, {'said': len(said), 'gap_after_first_ms': gap0})
        c4.close()
        # opened straight at an article (the page drawn from the 今日 kept on the phone), 播放全文 tapped at once, the
        # server's fresher 今日 arriving a moment later: the page is not redrawn under the reading (it was, and the reading
        # was gone as if read to its end: 语流 07, iPhone 17e)
        c5 = browser.new_context(**phone)
        c5.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['a2']['token'], 'url': BASE}])
        c5.add_init_script("(() => { window.__said = []; if (!window.speechSynthesis) return; speechSynthesis.cancel = () => {}; speechSynthesis.getVoices = () => []; "
                           "speechSynthesis.speak = u => { if (!u.text.trim()) return; window.__said.push(u.text); setTimeout(() => u.onstart && u.onstart(), 10); "
                           "setTimeout(() => u.onend && u.onend(), 800); }; })()")
        p5 = c5.new_page()
        p5.route('**/api/next/tts', lambda r: r.fulfill(status=503, json={'error': '服务器朗读没有开启', 'code': 'off'}))
        p5.route('**/api/next/tts/have', lambda r: r.fulfill(status=503, json={'error': '服务器朗读没有开启', 'code': 'off'}))
        # the server's 今日 a moment after the page is drawn from the copy, and not the same (a page-level delay: a blocking
        # route would stall Playwright); only on the second load, so the copy kept by the first stays the server's own
        c5.add_init_script("""(() => { if (sessionStorage.getItem('lateHome') !== '1') return; const f = window.fetch.bind(window);
            window.fetch = (u, o) => !String(u).includes('/api/next/home') ? f(u, o) : new Promise(ok => setTimeout(ok, 3500)).then(() => f(u, o)).then(async res => {
              const j = await res.clone().json().catch(() => null); if (!j || !j.stats) return res;
              j.stats.due = (j.stats.due || 0) + 7; return new Response(JSON.stringify(j), { status: res.status, headers: res.headers }); }); })()""")
        p5.goto(BASE + '/', wait_until='networkidle'); settle(p5); p5.wait_for_timeout(300)  # the 今日 copy kept on the phone
        p5.evaluate("sessionStorage.setItem('lateHome', '1')")
        p5.goto(BASE + f'/?again=1#/m/{PID}/listen', wait_until='domcontentloaded'); p5.wait_for_selector('#playAll', timeout=8000)  # a real load (a new query): the page starts again from the copy
        p5.click('#playAll'); p5.wait_for_timeout(4500)
        kept = p5.evaluate("""() => ({ btn: document.querySelector('#playAll').textContent.trim(), mini: !!document.querySelector('.mini-player:not([hidden]):not(.idle)'),
            said: window.__said.length, now: (document.querySelector('#view .line.now') || {dataset: {}}).dataset.i })""")
        check(dev, '播放全文 right after opening an article: the fresher 今日 coming in does not stop the reading',
              kept['btn'] == '暂停' and kept['mini'] and kept['said'] >= 2, kept)
        c5.close()
        # a device that cannot decode AAC (a Linux desktop without its codec, 语流 C3): a text with a recording is read
        # sentence by sentence in AI 朗读, the recording never fetched, the reason said once on the page and in a toast;
        # not 「音频暂时没加载出来，稍后再点一次」 for a file that can never play there
        c6 = browser.new_context(**phone, service_workers='block')
        c6.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['a2']['token'], 'url': BASE}])
        # WebKitGTK without libav (C3): the container is known ('maybe'), only the codec question answers ''
        c6.add_init_script("HTMLMediaElement.prototype.canPlayType = t => (/mp4a\\.40\\.2/.test(t) ? '' : 'maybe'); window.__toasts = []; "
                           "document.addEventListener('DOMContentLoaded', () => new MutationObserver(() => { const t = document.querySelector('.toast'); "
                           "if (t && t.textContent && window.__toasts[window.__toasts.length - 1] !== t.textContent) window.__toasts.push(t.textContent); }).observe(document.body, { subtree: true, childList: true, characterData: true }));")
        p6 = c6.new_page(); got6 = []
        p6.on('request', lambda q: got6.append(q.url) if ('/audio/' in q.url and 'lighthouse-ledger-3' in q.url) or q.url.endswith('/api/next/tts') else None)
        p6.route('**/api/next/tts', lambda r: r.fulfill(json={'url': '/audio/tts/us-f/no-aac-0001.wav', 'made': False}))
        p6.route('**/audio/tts/us-f/no-aac-0001.wav', lambda r: r.fulfill(status=200, content_type='audio/wav', body=short))
        p6.goto(BASE + '/#/m/v5-culture-c1-lighthouse-ledger-3/listen', wait_until='networkidle'); settle(p6, '#playAll'); p6.wait_for_timeout(300)
        lead = p6.text_content('#view .listen-tip') or ''
        p6.click('#playAll')
        for _ in range(40):  # the first AI 朗读 request: a moment on a busy CI runner (1.5 s was too short on the MSI)
            p6.wait_for_timeout(200)
            if any(u.endswith('/api/next/tts') for u in got6): break
        p6.wait_for_timeout(300)
        six = p6.evaluate("() => ({ toasts: window.__toasts.filter(t => t.includes('放不了录音的格式')).length, btn: document.getElementById('playAll') ? document.getElementById('playAll').textContent.trim() : '' })")
        rec = [u for u in got6 if '/audio/' in u and 'lighthouse-ledger-3' in u]
        check(dev, 'no AAC on this device: the recording is never fetched, the text is read sentence by sentence in AI 朗读, why said once',
              not rec and any(u.endswith('/api/next/tts') for u in got6) and '放不了录音的格式' in lead and six['toasts'] == 1 and six['btn'] == '暂停',
              {'lead': lead, 'recording_asked': rec[:2], 'tts': sum(u.endswith('/api/next/tts') for u in got6), **six})
        c6.close()
        # canPlayType said yes, but the recording the server has will not decode (code 4 with the file there): the text goes
        # on sentence by sentence in AI 朗读 from where it was, why said once; a file that is missing still says 没加载出来
        med = 'v5-culture-c1-lighthouse-ledger-3'  # listed with a recording (ui_server.py MEDIA_PID)
        c8 = browser.new_context(**phone, service_workers='block')
        c8.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['a2']['token'], 'url': BASE}])
        n8 = len(c8.request.get(BASE + f'/api/next/material?id={med}').json()['sentences'])
        meta = {'sentences': [{'s': k * 2.0, 'e': k * 2.0 + 1.8, 'w': [[0, k * 2.0]]} for k in range(n8)], 'duration': n8 * 2.0}
        c8.add_init_script("window.__toasts = []; document.addEventListener('DOMContentLoaded', () => new MutationObserver(() => { const t = document.querySelector('.toast'); "
                           "if (t && t.textContent && window.__toasts[window.__toasts.length - 1] !== t.textContent) window.__toasts.push(t.textContent); }).observe(document.body, { subtree: true, childList: true, characterData: true }));")
        p8 = c8.new_page(); tts8 = []
        p8.on('request', lambda q: tts8.append(q.url) if q.url.endswith('/api/next/tts') else None)
        p8.route(f'**/{med}.json*', lambda r: r.fulfill(json=meta))
        p8.route(f'**/{med}.m*', lambda r: r.fulfill(status=200, content_type='audio/mp4', body=b'this is not audio at all ' * 40))
        p8.route('**/api/next/tts', lambda r: r.fulfill(json={'url': '/audio/tts/us-f/no-aac-0001.wav', 'made': False}))
        p8.route('**/audio/tts/us-f/no-aac-0001.wav', lambda r: r.fulfill(status=200, content_type='audio/wav', body=short))
        p8.goto(BASE + f'/#/m/{med}/listen', wait_until='networkidle'); settle(p8, '#playAll'); p8.wait_for_timeout(300)
        p8.click('#playAll')
        for _ in range(50):  # up to 10 s for the switch to AI 朗读 (2026-11-26: a fixed 2.5 s was too short on a busy MSI)
            p8.wait_for_timeout(200)
            if tts8 and p8.evaluate("() => ((document.getElementById('playAll') || {}).textContent || '').trim() === '暂停'"):
                break
        p8.wait_for_timeout(300)
        eight = p8.evaluate("() => ({ toasts: window.__toasts.filter(t => t.includes('放不了录音的格式')).length, missing: window.__toasts.filter(t => t.includes('没加载出来')).length, btn: (document.getElementById('playAll') || {}).textContent || '' })")
        check(dev, 'a recording that will not decode here (code 4, the file there): the text goes on in AI 朗读 sentence by sentence, why said once',
              eight['toasts'] == 1 and eight['missing'] == 0 and len(tts8) >= 1 and eight['btn'].strip() == '暂停', {**eight, 'tts': len(tts8)})
        c8.close()
        # no connection, a text never read (B5's offline runs; B3's repro 2026-11-26): each sentence goes to the browser
        # voice at once, saying 「离线中…」, not after 1–2 s of 「正在准备朗读第 N 句…」 for a request that cannot go out
        c7 = browser.new_context(**phone, service_workers='block')
        c7.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['a2']['token'], 'url': BASE}])
        c7.add_init_script("(() => { window.__said = []; window.__preps = []; if (!window.speechSynthesis) return; speechSynthesis.cancel = () => {}; speechSynthesis.getVoices = () => []; "
                           "speechSynthesis.speak = u => { if (!u.text.trim()) return; window.__said.push([u.text, performance.now()]); setTimeout(() => u.onstart && u.onstart(), 10); setTimeout(() => u.onend && u.onend(), 300); }; })()")
        p7 = c7.new_page(); asked7 = []
        p7.on('request', lambda q: asked7.append(q.url) if q.url.endswith('/api/next/tts') else None)
        p7.goto(BASE + f'/#/m/{PID}/listen', wait_until='networkidle'); settle(p7, '#playAll')
        clear_progress(p7); p7.evaluate("localStorage.removeItem('flow-sv-urls')")
        c7.set_offline(True); p7.route('**/api/next/tts**', lambda r: r.abort('internetdisconnected'))
        go(p7, '#/'); go(p7, f'#/m/{PID}/listen'); p7.wait_for_selector('#playAll', timeout=8000)  # opened with no connection (the text kept from before)
        p7.evaluate("window.__t0 = performance.now(); new MutationObserver(() => { const p = document.getElementById('lsPrep'); if (p && !p.hidden && p.textContent) window.__preps.push(p.textContent); }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true })")
        asked7.clear(); p7.click('#playAll'); p7.wait_for_timeout(1600)
        off = p7.evaluate("() => ({ said: window.__said.length, first: window.__said.length ? Math.round(window.__said[0][1] - window.__t0) : null, preparing: window.__preps.filter(x => x.includes('正在准备')).length, offline: window.__preps.some(x => x.includes('离线中')) })")
        off['tts_asked'] = len(asked7)
        check(dev, 'no connection: no AI-voice request that cannot go out; the browser voice reads each sentence at once with 「离线中…」, never 「正在准备朗读」',
              off['tts_asked'] == 0 and off['said'] >= 2 and off['first'] is not None and off['first'] < 700 and off['preparing'] == 0 and off['offline'], off)
        c7.close()
        o, al, nv, th, ne, sk, aw = seen['once'], seen['always'], seen['never'], seen['throws'], seen['no-end'], seen['stuck'], seen['all-words']
        nvv = seen['never-voices']
        check(dev, 'browser voice with voices but not starting (an iPad offline): the text waits at that sentence saying why, and never says 「换 Safari 或 Chrome」',
              nvv['btn'] == '继续' and nvv['now'] == '0' and '没有读出' in nvv['note'] and '此浏览器无法朗读' not in nvv['note'] and '换 Safari' not in nvv['toasts'], nvv)
        check(dev, 'browser voice stuck part-way (an iPad: two words, then "speaking" for ever): within seconds the text waits at that sentence and says why',
              len(sk['said']) == 1 and sk['btn'] == '继续' and sk['now'] == '0' and '没有读出' in sk['note'], sk)
        check(dev, 'the server voice off, the browser voice reading: the bar does not say 「AI 合成」 (the voice is the device\'s own)', not aw['ai'], {k: aw[k] for k in ('ai', 'note')})
        check(dev, 'browser voice saying every word but never the end: the sentence counts as said and the text reads on',
              len(aw['said']) >= 2 and aw['said'][0] != aw['said'][1] and '没有读出' not in aw['note'], {k: aw[k] for k in ('btn', 'now', 'note')} | {'said': len(aw['said'])})
        check(dev, 'browser voice dropped once (iOS): that sentence is said again and the text reads on to its end',
              len(o['said']) == o['n'] + 1 and o['said'][0] == o['said'][1] and o['btn'] == '播放全文', {k: o[k] for k in ('n', 'btn', 'now')} | {'said': len(o['said'])})
        check(dev, 'browser voice dropped every time: tried twice, then the text waits paused at that sentence and says why (not "read")',
              len(al['said']) == 2 and al['btn'] == '继续' and al['now'] == '0' and '没有读出' in al['note'] and al['mini'] == '已暂停', al)
        check(dev, 'browser voice never starting with no installed voices: pause at this sentence and explain how to continue',
              len(nv['said']) == 1 and nv['btn'] == '继续' and nv['now'] == '0' and nv['mini'] == '已暂停'
              and '此浏览器无法朗读' in nv['note'] and '换浏览器或直接阅读' in nv['note'] and '再试一次' not in nv['note'], nv)
        check(dev, 'browser voice refusing outright (speak throws): tried twice, then the text waits paused there and says why',
              len(th['said']) == 2 and th['btn'] == '继续' and th['now'] == '0' and '没有读出' in th['note'], th)
        # started, then no end and no error, the voice quiet (an iPad simulator, offline: 语流 B5's [flowdbg] log): the
        # sentence counts as said once the voice has been quiet a moment, and the text reads on instead of sticking
        check(dev, 'browser voice starting a sentence but never saying it ended: the text reads on (not stuck "playing")',
              len(ne['said']) >= 2 and ne['said'][0] != ne['said'][1] and '没有读出' not in ne['note'], {k: ne[k] for k in ('btn', 'now', 'note')} | {'said': len(ne['said'])})
        pg.reload(); settle(pg, '.mini-player .speed-set')
        pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet [data-rep="3"]', timeout=4000)
        check(dev, '复读: the choice is remembered', pg.get_attribute('#sheet [data-rep="3"]', 'aria-pressed') == 'true')
        pg.click('#sheet [data-rep="1"]'); pg.click('#psDone'); pg.wait_for_timeout(200)
        # 显示: 大字舒展 makes the reading text larger with more room, and a 360-pixel phone still does not scroll sideways
        go(pg, '#/me/habits'); pg.wait_for_selector('[data-hb="look"]', timeout=4000)  # 我的 → 使用习惯 (81-habits.js)
        pg.click('[data-hb="look"][data-v="big"]')
        pg.set_viewport_size({'width': 360, 'height': 780}); go(pg, f'#/m/{PID}/read'); pg.wait_for_timeout(400)
        z = pg.evaluate("() => { const t = document.querySelector('#view .text'); return t ? [getComputedStyle(t).zoom, getComputedStyle(t).lineHeight] : null; }")
        wide = pg.evaluate('document.scrollingElement.scrollWidth - innerWidth')
        fs = pg.evaluate("() => parseFloat(getComputedStyle(document.querySelector('#view .text')).fontSize)")
        check(dev, '显示: 大字舒展 applies to the reading text (zoom 1.14, line height 1.75), and the page stays within the screen',
              z and float(z[0]) == 1.14 and abs(float(z[1].replace('px', '')) / fs - 1.75) < .02 and wide <= 0, (z, fs, wide))
        pg.set_viewport_size({'width': 390, 'height': 844}); go(pg, '#/me/habits'); pg.wait_for_selector('[data-hb="look"]', timeout=4000)
        pg.click('[data-hb="look"][data-v="std"]')
        # 撤销: a rating taken back brings the same card up again
        go(pg, '#/review'); pg.wait_for_timeout(400)
        first = pg.text_content('#view .review') or ''
        b = pg.query_selector('.choice button[data-claim="forgot"]')
        if b:
            b.click(); pg.wait_for_timeout(300)
            r = pg.query_selector('#view [data-rate="again"]') or pg.query_selector('#view [data-rate]')
            if r:
                r.click(); pg.wait_for_timeout(500)
        has = pg.query_selector('#undo:not([disabled])') is not None
        if has:
            pg.click('#undo'); pg.wait_for_timeout(600)
        again = pg.text_content('#view .review') or ''
        check(dev, '撤销: the latest rating is taken back and the same card comes up again', has and again[:40] == first[:40], (has, first[:40], again[:40]))
        ctx.close()
        # a first visit: the start page with 新手引导 v2 over it (欢迎, 日常交流, the level suggested; tour_run checks the
        # rest), then 今日; a shared material still opens without it
        ctx = browser.new_context(**phone); pg = ctx.new_page()
        pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
        start = pg.evaluate('location.hash')
        nx = INTRO_NEXT
        pg.wait_for_selector('.intro.in', timeout=8000); pg.click(nx); pg.wait_for_timeout(450)
        pg.click('[data-ig="daily"]'); pg.click(nx); pg.wait_for_timeout(450); pg.click(nx); pg.wait_for_timeout(450); pg.click(nx)  # 想达到什么水平, 一周几天
        pg.wait_for_function("() => location.hash === '#/'", timeout=6000); pg.click('.intro [data-intro=skip]'); settle(pg)
        today = pg.query_selector('#view .hello') is not None
        pg.goto(BASE + f'/#/m/{PID}/read'); settle(pg)
        check(dev, 'first visit: the start page and its choices, then 今日 for the level chosen; a link to a material opens it directly', start == '#/welcome' and today and pg.query_selector('#view .steps') is not None,
              (start, today))
        ctx.close()
        # 语法混合 and 辨析练习 while answering (43-mix.js, body.reviewing): no tabs, the question and its four answers on one
        # screen in the home-screen app, 375×667 and 390×844 (UI audit 2026-11-25: 17–133 px past it on the smallest iPhone)
        for (w, h, t, b) in ((375, 667, 20, 0), (390, 844, 47, 34)):
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True)
            ctx.add_init_script(HOME_INIT % json.dumps([t, b, 0]))
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['a2']['token'], 'url': BASE}])
            pg = ctx.new_page(); pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
            for page in ('#/mix', '#/mix/pair/tense-past,tense-perfect'):
                go(pg, page); pg.wait_for_selector('#mixQ .ans', timeout=8000); pg.wait_for_timeout(500)
                got = pg.evaluate("[document.scrollingElement.scrollHeight - innerHeight, getComputedStyle(document.querySelector('.tabs')).display]")
                check(dev, f'{w}×{h} home-screen app {page}: no tabs while answering, the question and its answers on one screen', got[0] <= 1 and got[1] == 'none', got)
            go(pg, '#/practice')
            check(dev, f'{w}×{h}: the tabs come back on the next page', pg.evaluate("getComputedStyle(document.querySelector('.tabs')).display") != 'none')
            ctx.close()
    finally:
        browser.close()


# ---- the learner round (r22): 每周目标, 存到手机 (study without a connection), 分享卡片, 导出我的数据 and 注销账号
QR_READ = """async sel => { if (!('BarcodeDetector' in window)) return null;
  const f = await new BarcodeDetector({ formats: ['qr_code'] }).detect(document.querySelector(sel)); return f.map(x => x.rawValue); }"""


def translation_versions(browser):
    ctx = browser.new_context(**DEVICES['phone'], locale='zh-CN', service_workers='block')
    ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['exam']['token'], 'url': BASE}])
    pg = ctx.new_page()
    old = ['Many families spend their holidays travelling to the mountains together.', 'The old town is close enough to reach by bus.']
    new = ['They all went for a long walk in the mountains.', 'A small town stands on the other side of the hill.']

    def material(route):
        response = route.fetch()
        body = response.json()
        body.update(original=old, sentences=new, variant={'level': 'B1', 'notes': [], 'sentences': new}, dictation_index=1)
        route.fulfill(response=response, json=body)

    pg.route('**/api/next/material?id=' + PID + '*', material)
    pg.add_init_script("""localStorage.setItem('flow-next-trans-dir', JSON.stringify('en2zh'))""")
    page = f'#/m/{PID}/output/translate'
    pg.goto(BASE + '/' + page, wait_until='networkidle')
    pg.wait_for_selector('#trSrc')
    check('learner', 'Translation starts on the first suitable rewrite sentence', pg.text_content('#trSrc') == new[0])
    pg.click('#trNext')
    pg.fill('#trIn', '改写版草稿')
    go(pg, f'#/m/{PID}/read')
    pg.click('[data-ver="o"]')
    go(pg, page)
    pg.wait_for_selector('#trSrc')
    check('learner', 'The original uses its own index and draft', pg.text_content('#trSrc') == old[1] and not pg.input_value('#trIn'))
    go(pg, f'#/m/{PID}/read')
    pg.click('[data-ver="v"]')
    go(pg, page)
    pg.route('**/api/next/translate/source', lambda route: route.fulfill(json={'zh': '他们在山里散了很久的步。'}))
    with pg.expect_request('**/api/next/translate/source') as request:
        pg.click('[data-dir="zh2en"]')
    data = request.value.post_data_json
    check('learner', 'Translation requests the rewrite by level and sentence', data.get('variant_level') == 'B1' and data['i'] == 0)
    ctx.close()


def learner_run(pw):
    dev = 'learner'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    phone = dict(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, accept_downloads=True)
    closing = "document.querySelector('#sheet [data-close]').click()"
    try:
        translation_versions(browser)
        ctx = browser.new_context(**phone)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['exam']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
        # 每周目标: from the 这周进步 card on 今日 (r27: it replaced the chip), 改每周目标 opens its sheet, and the goal
        # chosen there shows on the card at once
        pg.click('#weekCard'); pg.wait_for_selector('#wkGoal', timeout=6000); pg.click('#wkGoal')
        pg.wait_for_selector('#sheetCard [data-goal="3"]', timeout=4000)
        pg.click('#sheetCard [data-goal="3"]'); pg.wait_for_timeout(600); pg.evaluate(closing)
        goal = (pg.text_content('#weekCard .tv-hd b') or '').replace('\xa0', ' ').strip()  # a number and its word joined by a no-break space (13-today-views.js numGlue)
        hb = pg.evaluate("fetch('/api/next/home').then(r => r.json()).then(h => h.stats.habit)")
        want = f"这周学了 {hb['done']} 天，目标达成" if hb['met'] else f"这周学了 {hb['done']} 天，目标 3 天" if hb['done'] else '这周还没开始，目标 3 天'
        chip = pg.query_selector('#habitBtn')
        check(dev, '每周目标: the goal set from 今日 shows on its 这周 line at once (the week said there only, not by the greeting)', hb['goal'] == 3 and goal == want and chip is None, (goal, want))
        # 草稿 (08-drafts.js): a writing box keeps what was typed when the page is left, its counter too; sending forgets it
        draft = 'A paragraph pasted here, and then the learner tapped another tab by mistake. ' * 4
        go(pg, '#/import'); pg.fill('#impF textarea[name=text]', draft); go(pg, '#/practice'); go(pg, '#/import')
        kept, count = pg.input_value('#impF textarea[name=text]'), (pg.text_content('#impN') or '').strip()
        note = (pg.text_content('#impF .draft-note') or '').strip() if pg.locator('#impF .draft-note').count() else ''
        # 查看用量 shares the import form with Save. Opening it must not submit the restored draft.
        pg.fill('#impF [name=title]', 'My draft')
        topic = pg.select_option('#impF select', index=1)[0]
        pg.wait_for_selector('#impBalance b', timeout=6000)
        posts = []

        def watch_import(req):
            if req.method == 'POST' and req.url.split('?')[0].endswith('/api/next/import'):
                posts.append(req.method)

        pg.on('request', watch_import)
        try:
            pg.click('#impUsage[type=button]', timeout=6000)
            pg.wait_for_selector('#sheetCard [data-voice-usage]', timeout=6000)
            pg.click('#sheetCard button[data-close]')
            pg.wait_for_selector('#sheet', state='hidden')
        finally:
            pg.remove_listener('request', watch_import)
        check(dev, '导入朗读: 查看用量 opens voice details without submitting or losing the draft',
              not posts and pg.url.endswith('#/import') and pg.input_value('#impF [name=title]') == 'My draft'
              and pg.input_value('#impF textarea') == draft and pg.input_value('#impF select') == topic
              and pg.is_enabled('#impF button[type=submit]') and '00:00' in pg.inner_text('#impBalance'), posts)
        go(pg, '#/feedback'); pg.fill('#fbText', 'The word page shows the wrong count.'); go(pg, '#/practice'); go(pg, '#/feedback')
        fb = pg.input_value('#fbText'); pg.click('#fbSend'); pg.wait_for_selector('.fb-done', timeout=6000)
        go(pg, '#/practice'); go(pg, '#/feedback'); after = pg.input_value('#fbText')
        check(dev, '草稿: 我的文章 and 问题反馈 keep what was typed after leaving the page (with the counter and 「已恢复…清空」); sent feedback starts empty',
              kept == draft and count == f'{len(draft)} 字符' and note.startswith('已恢复上次没写完的内容') and fb == 'The word page shows the wrong count.' and after == '',
              (len(kept), count, note, fb[:24], after[:24]))
        # 分享卡片: after the questions, a learned expression becomes a picture with a QR code back to the site
        go(pg, f'#/m/{PID}/check'); pg.wait_for_selector('#pane .q', timeout=6000)
        # 理解: one question a screen. After an answer only the pick and the right option stay, the block under them names
        # the right one and has the one button, on screen above the tab bar; the last one says 看结果; the result page
        # lists every question, and a tap on one shows it again as it was answered.
        first = pg.evaluate("() => ({ qs: document.querySelectorAll('#pane .q').length, opts: document.querySelectorAll('#pane .q .ans').length, res: document.querySelector('#pane .fb').childElementCount, dots: document.querySelectorAll('#pane .chk-dots i').length })")
        seen = answer_all(pg, 0)
        pg.wait_for_selector('#toOut', timeout=6000)
        n = len(seen)
        ok_each = n >= 2 and all(s['qs'] == 1 and s['right'] == 1 and s['left'] == (1 if s['wrong'] == 0 else 2) and s['mine'] == s['wrong'] and s['dots'] == n and s['on'] == k + 1
                                 and (s['head'] == '答对了' if s['wrong'] == 0 else s['head'].startswith('正确答案是 ')) and s['goBottom'] <= s['floor'] for k, s in enumerate(seen))
        check(dev, '理解: one question a screen; after the answer the pick and the right option stay, with 下一题 on screen',
              first['qs'] == 1 and first['opts'] >= 2 and first['res'] == 0 and first['dots'] == n and ok_each and [s['go'] for s in seen] == ['下一题'] * (n - 1) + ['看结果'], (first, seen))
        end = pg.evaluate("() => ({ score: document.querySelector('.chk-score').textContent, rows: document.querySelectorAll('.chk-it').length, marks: [...document.querySelectorAll('.chk-it .k')].map(k => k.textContent).join(''), out: !!document.getElementById('toOut') })")
        rights = sum(1 for s in seen if s['wrong'] == 0)
        pg.click('.chk-it >> nth=0'); pg.wait_for_selector('#pane .q[data-q="0"] #chkGo', timeout=4000)
        again = pg.evaluate("() => ({ right: document.querySelectorAll('#pane .ans.right').length, off: [...document.querySelectorAll('#pane .ans')].every(b => b.disabled), go: document.getElementById('chkGo').textContent })")
        pg.click('#chkGo'); pg.wait_for_selector('#toOut', timeout=4000)
        check(dev, '理解: the result page says how many were right, lists each question, and opens one again as it was answered',
              end['score'].replace(' ', '') == f'{rights}/{n}题答对' and end['rows'] == n and end['marks'].count('✓') == rights and end['out'] and again == {'right': 1, 'off': True, 'go': '看结果'}, (end, again))
        pg.wait_for_selector('#shareX', timeout=6000); pg.click('#shareX')
        pg.wait_for_selector('#shareImg[src^="data:image/png"]', timeout=6000); pg.wait_for_timeout(300)
        size = pg.evaluate("[document.getElementById('shareImg').naturalWidth, document.getElementById('shareImg').naturalHeight]")
        read = pg.evaluate(QR_READ, '#shareImg')
        fits = pg.evaluate("() => { const r = document.querySelector('#sheetCard [data-close]').getBoundingClientRect(); return r.bottom <= innerHeight; }")
        check(dev, '分享卡片: a 1080×1440 picture, its QR code leads back to the site, and the sheet\'s buttons are on screen',
              size == [1080, 1440] and read in (None, ['https://flowlang.cn/?f=card']) and fits, (size, read if read is not None else 'no BarcodeDetector here (Linux): read on macOS', fits))
        pg.screenshot(path=str(OUT / 'learner-share.png')); pg.evaluate(closing)
        # 存到手机: a material kept on the phone opens and is graded without a connection; the answer is sent once online
        lib = pg.evaluate("fetch('/api/next/library?level=&theme=&page=1&featured=').then(r => r.json())")
        other = next((m['id'] for m in lib.get('items', []) if m['id'] != PID), None)
        if other:
            go(pg, f'#/m/{other}/read'); pg.wait_for_selector('#keepOff', timeout=6000)
            if pg.get_attribute('#keepOff', 'class').find(' on') < 0:
                pg.click('#keepOff')
            pg.wait_for_selector('.offk.on', timeout=8000); go(pg, '#/')
            late = []; pg.on('request', lambda r: late.append(r.post_data_json) if r.url.endswith('/api/next/check') else None)
            ctx.set_offline(True); pg.wait_for_timeout(300)
            go(pg, f'#/m/{other}/check')
            shown = pg.query_selector('#pane .q .ans') is not None
            if shown:
                pg.click('#pane .q .ans'); pg.wait_for_timeout(400)
            graded = pg.query_selector('#pane .q .ans.right') is not None
            waiting = pg.evaluate("JSON.parse(localStorage.getItem('flow-next-outbox:' + JSON.parse(localStorage.getItem('flow-snap')).owner) || '[]').filter(x => x.path === '/api/next/check').length")
            late.clear(); ctx.set_offline(False); pg.wait_for_timeout(1500)
            sent = pg.evaluate("JSON.parse(localStorage.getItem('flow-next-outbox:' + JSON.parse(localStorage.getItem('flow-snap')).owner) || '[]').length")
            check(dev, '存到手机: a kept material opens and is graded offline, and the answer is sent once back online',
                  shown and graded and waiting >= 1 and sent == 0, (shown, graded, waiting, sent))
            waited = late[0]['sent'] - late[0]['at'] if late and 'sent' in late[0] else None  # both by this device's clock (next_service._answered_at)
            check(dev, '存到手机: the answer sent later says when it was tapped and when it was sent', waited is not None and 0.3 < waited < 30, late)
        else:
            check(dev, '存到手机: a second material to keep', False, 'no other material in the library')
        # 复听: from 今日, the text hidden at first; the answer to 听懂了多少 shows it and says whether it comes back
        go(pg, f'#/m/{PID}/listen/again'); pg.wait_for_selector('#relisten [data-und]', timeout=6000)
        hidden = pg.evaluate("document.querySelectorAll('#pane .line .txt.blind').length")
        pg.wait_for_timeout(300); pg.screenshot(path=str(OUT / 'learner-relisten.png'))
        pg.click('#relisten [data-und="2"]'); pg.wait_for_function("() => !document.querySelector('#relisten [data-und]')", timeout=6000)
        said = (pg.text_content('#relisten') or '').strip()
        shown = pg.evaluate("document.querySelectorAll('#pane .line .txt.blind').length")
        check(dev, '复听: the text is hidden until 听懂了多少 is answered, then shown; understood mostly, it is not brought back again (r27)', hidden > 0 and shown == 0 and '这篇已经听熟了，以后不再安排复听' in said, (hidden, shown, said[:60]))
        # 导出我的数据: the word book as a table for Excel (UTF-8 with a BOM), from 我的
        go(pg, '#/me/account'); pg.click('#meData'); pg.wait_for_selector('#sheetCard a[href$="cards.csv"]', timeout=4000)
        with pg.expect_download(timeout=8000) as dl:
            pg.click('#sheetCard a[href$="cards.csv"]')
        f = dl.value; body = Path(f.path()).read_bytes()
        check(dev, '导出: the word book downloads as 语流单词本-<day>.csv, readable by Excel', f.suggested_filename.startswith('语流单词本-') and body.startswith('\ufeff英文,中文意思'.encode()),
              (f.suggested_filename, body[:30]))
        pg.evaluate(closing)
        # 输出练习: an AI answer that comes back after the learner moved on is dropped (A0/A2, 2026-11-26). Switching
        # 汉译英 → 写作 before the Chinese source came back threw on #trGo (a UI share went red now and then), and after
        # 换一句 a late source gave the new sentence's 提交 to the old one. The answers are held here, the page changes,
        # then they are let through.
        n0, held, src, ess = len(errs), [], '**/api/next/translate/source', '**/api/next/essay'
        def hold(n):
            for _ in range(120):
                if len(held) >= n:
                    return True
                pg.wait_for_timeout(50)
            return False
        def let_through(k, part):  # until the answer has reached the page, not a guess at how long the AI takes
            with pg.expect_response(lambda x: part in x.url, timeout=15000) as got:
                held[k].continue_()
            pg.wait_for_timeout(250)
            return got.value.status
        pg.route(src, lambda r: held.append(r)); pg.route(ess, lambda r: held.append(r))
        go(pg, f'#/m/{PID}/output/translate'); a = hold(1)
        pg.click('#pane #trNext'); b = hold(2)  # 换一句 while the first sentence's source is still out
        let_through(1, '/translate/source'); let_through(0, '/translate/source')  # the second sentence's source first, the first one's late
        pg.fill('#trIn', 'Noise is quieter now.')
        with pg.expect_response(lambda x: x.url.endswith('/api/next/translate'), timeout=15000) as tr:
            pg.click('#pane #trGo')
        same = json.loads(tr.value.request.post_data)['i'] == json.loads(held[1].request.post_data)['i']  # graded against the sentence on screen
        pg.wait_for_timeout(250)
        go(pg, f'#/m/{PID}/output/essay'); go(pg, f'#/m/{PID}/output/translate'); c = hold(3)
        go(pg, f'#/m/{PID}/output/essay'); let_through(2, '/translate/source')
        essay = pg.evaluate("() => !!document.querySelector('#pane #esIn') && !document.querySelector('#pane #trSrc')")
        pg.fill('#esIn', ' '.join(['Reading a little every day helps me learn new words.'] * 5))
        pg.click('#esGo'); d = hold(4)
        go(pg, f'#/m/{PID}/output/retell'); pg.evaluate("document.getElementById('toast').classList.remove('show')")
        graded = let_through(3, '/api/next/essay'); pg.unroute(src); pg.unroute(ess)
        # nothing of the essay on 复述: no result, and no toast either (the old code's TypeError was caught and shown as one)
        retell = pg.evaluate("() => [!!document.querySelector('#pane #rtText') && !document.querySelector('#pane .result'), (document.querySelector('#toast.show') || {}).textContent || '']")
        check(dev, '输出练习: a late AI answer (汉译英 source after 换一句 or 写作; essay grading after 复述) is dropped, no script error',
              a and b and c and d and same and essay and retell[0] and not retell[1] and graded == 200 and len(errs) == n0, (a, b, c, d, same, essay, retell, graded, errs[n0:][:2]))
        # 一次性入口 (the user, 2026-11-26): 「第一次用？看操作指南」 under 练习 is there until used once; then it is gone, also
        # after a reload and on another device of the same account (08-tips.js: kept with the account's tips)
        pg.evaluate(TIP_BACK, 'guide'); pg.reload(wait_until='load'); settle(pg); go(pg, '#/practice')
        before = pg.locator('#view .guide-cta').count()
        if before:
            pg.click('#view .guide-cta'); pg.wait_for_selector('#gtoc', timeout=8000)
        go(pg, '#/practice'); after = pg.locator('#view .guide-cta').count()
        c2 = browser.new_context(**phone); c2.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['exam']['token'], 'url': BASE}])
        p2 = c2.new_page(); p2.goto(BASE + '/#/practice', wait_until='networkidle'); settle(p2); go(p2, '#/'); go(p2, '#/practice')
        other = p2.locator('#view .guide-cta').count(); kept = p2.evaluate("Object.keys(localStorage).some(k => k.startsWith('flow-tips-') && (localStorage.getItem(k) || '').includes('guide'))"); c2.close()
        check(dev, '一次性入口: 练习「第一次用？看操作指南」 shows until used once, then not again here or on another device',
              before == 1 and after == 0 and other == 0 and kept, (before, after, other, kept))
        check(dev, 'no script errors on these pages', not errs, errs[:3])
        ctx.close()
        # 注销账号: a wrong password is refused; the right one deletes the account, and this phone forgets it
        ctx = browser.new_context(**phone)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['leaver']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.goto(BASE + '/#/me/account', wait_until='networkidle'); settle(pg)
        pg.click('#meDelete'); pg.wait_for_selector('#sheetCard #da', timeout=4000); pg.wait_for_timeout(400)
        pg.screenshot(path=str(OUT / 'learner-delete.png'))
        pg.fill('#da input[name=password]', 'not the password'); pg.click('#da [type=submit]'); pg.wait_for_timeout(700)
        refused = (pg.text_content('#daErr') or '').strip()
        pg.fill('#da input[name=password]', CFG['learners']['leaver']['password']); pg.click('#da [type=submit]')
        pg.wait_for_function("() => ['#/', '#/welcome'].includes(location.hash) && document.getElementById('sheet').hidden", timeout=8000); settle(pg)
        who = pg.evaluate("fetch('/api/session').then(r => r.json()).then(j => j.user || null)")
        # (a guest's own copy of 今日 may be there again: the page after the deletion is a guest's)
        kept = pg.evaluate("""['flow-snap', 'flow-offline', 'flow-next-outbox', 'flow-next-review-cache'].filter(k => {
          const v = JSON.parse(localStorage.getItem(k) || 'null'); return v && !(k === 'flow-snap' && v.owner === 'guest'); })""")
        check(dev, '注销账号: a wrong password is refused, the right one deletes the account and signs out, and this phone keeps none of it',
              '密码不正确' in refused and who is None and not kept, (refused, who, kept))
        ctx.close()
    finally:
        browser.close()


# ---- screen readers and colour: every page, light and dark. A control without a name, an image without alt text, a
# field without a label, an id used twice, text below WCAG AA contrast (4.5:1; 3:1 for large text; disabled controls
# exempt), English not marked lang="en" (a screen reader would read it with a Chinese voice), and right/wrong answers
# told apart by colour alone. Pictures of the answered questions as a red-green colour-blind learner sees them are
# saved for a look (a11y-deuteranopia.png, a11y-protanopia.png).
A11Y_JS = """() => {
  // entrance animations and fades played to their end: what is measured is what stays on screen
  document.getAnimations().forEach(a => { try { if (isFinite(a.effect.getComputedTiming().endTime)) a.finish(); } catch (e) { /* not finishable */ } });
  const out = { unnamed: [], noalt: [], unlabeled: [], contrast: [], lang: [], dupid: [] };
  const visible = el => { if (!el.getClientRects().length) return false; const cs = getComputedStyle(el); return cs.visibility !== 'hidden' && cs.display !== 'none'; };
  const hidden = el => !!el.closest('[aria-hidden="true"], [hidden], .sr-only') && !el.closest('.sr-only');
  const sig = el => (el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '') + ' ' + (el.outerHTML || '').slice(0, 90)).replace(/\s+/g, ' ');
  const nameOf = el => {
    const al = el.getAttribute('aria-label'); if (al && al.trim()) return al.trim();
    const lb = el.getAttribute('aria-labelledby'); if (lb) { const t = lb.split(/\s+/).map(id => (document.getElementById(id) || {}).textContent || '').join(' ').trim(); if (t) return t; }
    if (el.labels && el.labels.length) { const t = [...el.labels].map(l => l.textContent).join(' ').trim(); if (t) return t; }
    if (!/^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName)) { const t = (el.innerText || el.textContent || '').trim(); if (t) return t; }
    const img = el.querySelector && el.querySelector('img[alt]'); if (img && img.alt.trim()) return img.alt.trim();
    if (el.title && el.title.trim()) return el.title.trim();
    return '';
  };
  const ids = {};
  document.querySelectorAll('[id]').forEach(e => { ids[e.id] = (ids[e.id] || 0) + 1; });
  out.dupid = Object.keys(ids).filter(k => ids[k] > 1);
  document.querySelectorAll('button, a[href], [role=button], [role=radio], [role=tab], [role=checkbox], [role=switch], summary').forEach(el => {
    if (!visible(el) || hidden(el)) return;
    if (!nameOf(el)) out.unnamed.push(sig(el));
  });
  document.querySelectorAll('img').forEach(el => { if (!el.hasAttribute('alt') && !hidden(el) && el.getAttribute('role') !== 'presentation') out.noalt.push(sig(el)); });
  document.querySelectorAll('input, select, textarea').forEach(el => {
    if (el.type === 'hidden' || !visible(el) || hidden(el)) return;
    if (!nameOf(el)) out.unlabeled.push(sig(el) + (el.placeholder ? ' [placeholder only]' : ''));
  });
  // contrast (WCAG 2): 4.5 for text, 3 for large text (24px, or 18.66px bold); disabled controls are exempt
  const parse = s => { const m = s && s.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[\s,\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const over = (top, bottom) => { const a = top[3]; return [0, 1, 2].map(i => top[i] * a + bottom[i] * (1 - a)).concat(1); };
  // The colour behind a text: the backgrounds up to the first solid one (the current study step's comes from its sliding
  // indicator, a separate layer), and the opacity of what lies between (the layer with the background fading with
  // its text changes nothing between them).
  const bgOf = el => {
    const layers = []; let e = el, op = 1;
    while (e && e.nodeType === 1) {
      const cs = getComputedStyle(e);
      if (cs.backgroundImage && cs.backgroundImage !== 'none' && !/gradient/.test(cs.backgroundImage)) return null;  // a picture behind: skip
      let c = parse(cs.backgroundColor);
      if (/gradient/.test(cs.backgroundImage)) { const m = cs.backgroundImage.match(/rgba?\([^)]+\)/); if (m) c = parse(m[0]); }
      if (c && c[3] > 0) { layers.push(c); if (c[3] >= 1) break; }
      op *= Number(cs.opacity); e = e.parentElement;
    }
    let bg = [255, 255, 255, 1]; for (let i = layers.length - 1; i >= 0; i--) bg = over(layers[i], bg);
    return { bg, op };
  };
  const seen = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walker.nextNode())) {
    const t = n.nodeValue.trim(); if (!t || t.length < 1) continue;
    const el = n.parentElement; if (!el || seen.has(el)) continue; seen.add(el);
    // .blind: 听's 只听不看 hides the sentences on purpose (先盲听, 复听), blurred, not meant to be read
    if (!visible(el) || hidden(el) || el.closest('[disabled], [aria-disabled="true"], .sheet[hidden], svg, canvas, option, .txt.blind')) continue;
    const r = el.getBoundingClientRect(); if (r.width < 1 || r.height < 1) continue;
    const cs = getComputedStyle(el); const fg = parse(cs.color); const b = bgOf(el); if (!fg || !b) continue;
    const { bg, op } = b; if (op < 0.05) continue;
    const eff = over([fg[0], fg[1], fg[2], fg[3] * op], bg);
    const size = parseFloat(cs.fontSize), bold = Number(cs.fontWeight) >= 700, large = size >= 24 || (bold && size >= 18.66);
    const need = large ? 3 : 4.5, got = ratio(eff, bg);
    if (got < need - 0.05) out.contrast.push({ text: t.slice(0, 40), ratio: Math.round(got * 100) / 100, need, size, fg: cs.color, bg: 'rgb(' + bg.slice(0, 3).map(Math.round).join(',') + ')', sel: sig(el).slice(0, 80) });
  }
  // English that a screen reader would read with a Chinese voice: blocks of English words not inside lang="en"
  const seenL = new Set();
  const w2 = document.createTreeWalker(document.getElementById('view') || document.body, NodeFilter.SHOW_TEXT);
  while ((n = w2.nextNode())) {
    const t = n.nodeValue.trim(); const el = n.parentElement;
    if (!el || seenL.has(el) || !visible(el) || hidden(el)) continue;
    const words = t.match(/[A-Za-z][A-Za-z'’-]+/g) || [];
    if (words.length < 3 || /[㐀-鿿]/.test(t)) continue;
    seenL.add(el);
    if (/[\u3400-\u9fff]/.test(el.textContent)) continue;  // a block mixing both stays Chinese (screen readers switch for Latin letters)
    const l = (el.closest('[lang]') || {}).lang || '';
    if (!/^en/i.test(l)) out.lang.push(t.slice(0, 50) + '  <' + sig(el).slice(0, 60) + '>');
  }
  return out;
}"""

# ---- r27 听和说: the 跟读 pronunciation score and 雅思口语 Part 1 / Part 2, on phone (390 and 360), phone sideways, tablet
# and desktop, with Chrome's fake microphone (a tone) so recording, the timers and the AI round trip really run.
LS_SIZES = {'phone': ('phone', DEVICES['phone']), 'phone-360': ('phone-360', dict(viewport={'width': 360, 'height': 780}, is_mobile=True, has_touch=True, device_scale_factor=2)),
            'phone-land': ('phone-land', DEVICES['phone-land']), 'tablet': ('tablet', DEVICES['tablet']), 'desktop': ('desktop', DEVICES['desktop'])}


# 雅思写作练习's stand-ins (49-write-ielts.js): the questions as GET /api/next/ielts/writing lists them, one of each chart
# type, and a marking as POST /api/next/writing answers for ielts1 / ielts2 (ielts_writing.py; the marking itself:
# tests/test_ielts_writing.py). The page is checked against these, whatever questions and AI the checkout has.
IW_BANK = [
    {'id': 't2-uniforms', 'task': 2, 'type': 'ielts2', 'topic': '教育', 'min_words': 250, 'minutes': 40,
     'prompt': 'Some people think schools should require students to wear uniforms, while others believe students should be free to choose their own clothes. Discuss both views and give your own opinion.'},
    {'id': 't1-library-visits', 'task': 1, 'type': 'ielts1', 'topic': '学习', 'min_words': 150, 'minutes': 20,
     'prompt': 'The line graph shows the average number of daily visitors to three libraries in one city over a six-month period. Summarise the main features and make comparisons where relevant.',
     'chart': {'type': 'line', 'title': 'Average daily visitors to three libraries', 'unit': 'visitors', 'x': ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun'],
               'series': [{'name': 'Central Library', 'values': [820, 790, 860, 910, 760, 640]}, {'name': 'Riverside Library', 'values': [310, 340, 380, 420, 450, 470]},
                          {'name': 'University Library', 'values': [1200, 1350, 1300, 1450, 980, 520]}]}},
    {'id': 't1-commute', 'task': 1, 'type': 'ielts1', 'topic': '交通', 'min_words': 150, 'minutes': 20, 'prompt': 'The bar chart shows how employees at two sites of one company travel to work. Summarise the main features.',
     'chart': {'type': 'bar', 'title': 'How employees travel to work', 'unit': '% of employees', 'x': ['Car', 'Bus', 'Train', 'Bicycle', 'On foot from the station'],
               'series': [{'name': 'Head office', 'values': [22, 18, 40, 12, 8]}, {'name': 'Factory site', 'values': [55, 25, 5, 10, 5]}]}},
    {'id': 't1-energy-home', 'task': 1, 'type': 'ielts1', 'topic': '环境', 'min_words': 150, 'minutes': 20, 'prompt': 'The pie chart shows how energy is used in an average home. Summarise the main features.',
     'chart': {'type': 'pie', 'title': 'Energy use in an average home', 'unit': '%', 'x': ['Heating', 'Hot water', 'Cooking', 'Lighting', 'Appliances'], 'series': [{'name': '', 'values': [45, 20, 8, 7, 20]}]}},
    {'id': 't1-cinema-prices', 'task': 1, 'type': 'ielts1', 'topic': '文化', 'min_words': 150, 'minutes': 20, 'prompt': 'The table shows the price of a cinema ticket and the average number of visitors per day at three cinemas. Summarise the main features.',
     'chart': {'type': 'table', 'title': 'Ticket prices and daily visitors at three cinemas', 'unit': '', 'x': ['Star Cinema', 'Riverside Screen', 'City Plaza'],
               'series': [{'name': 'Ticket price (dollars)', 'values': [12, 8, 15]}, {'name': 'Visitors per day', 'values': [640, 910, 420]}, {'name': 'Screens', 'values': [6, 4, 9]}]}},
]
# ten groups with names too long to sit under their bars, one of them markup: numbered under the chart, each name listed
IW_LONG = {'id': 't1-city-spending', 'task': 1, 'type': 'ielts1', 'topic': '城市', 'min_words': 150, 'minutes': 20, 'prompt': 'The bar chart shows what ten city departments spent in two years. Summarise the main features.',
           'chart': {'type': 'bar', 'title': 'Spending by department <img src=x onerror="window.iwBad=1">', 'unit': 'million dollars',
                     'x': ['Public transport and roads', 'Schools and libraries', 'Parks and open spaces', 'Waste and recycling', 'Housing support', 'Health centres', 'Street lighting',
                           'Sports and leisure <img src=x onerror="window.iwBad=1">', 'Museums and galleries', 'Emergency services'],
                     'series': [{'name': '2019', 'values': [42.5, 61, 12.25, 18, 33, 47, 6.125, 9, 7, 52]}, {'name': '2024', 'values': [55, 58, 14, 21, 40, 49, 5, 11, 6, 60]}]}}
IW_BAD = '<img src=x onerror="window.iwBad=1">'
IW_TEXT = ('The line graph compares how many people visited three libraries each day. Overall, Riverside Library grew steadily. '
           'In January the University Library had 1,200 visitors. Riverside Library started at 350 and rise every month to 470 in June.')


def iw_marking(body, en=False):
    """A stand-in marking of what the page sent: no estimate for a text under 12 words, a second draft's comparison with prev."""
    item = next(i for i in IW_BANK if i['id'] == body['prompt'])
    short = len(body['text'].split()) < 12
    crit = [('task', ('Task Achievement' if item['task'] == 1 else 'Task Response') if en else ('任务完成' if item['task'] == 1 else '任务回应'), [6.0, 6.5]),
            ('coherence', 'Coherence and Cohesion' if en else '连贯与衔接', [6.0, 6.5]), ('lexical', 'Lexical Resource' if en else '词汇', [5.5, 6.0]),
            ('grammar', 'Grammatical Range and Accuracy' if en else '语法', [5.5, 6.0])]
    r = {'type': body['type'], 'prompt': item['id'], 'task': item['prompt'], 'text': body['text'], 'comment': 'Clear structure.' if en else '结构清楚，有概述。', 'level': None if short else 'B2',
         'fixes': [{'from': 'rise every month', 'to': 'rose every month', 'why': 'Past data takes the past tense.' if en else '讲过去的数据用一般过去时。', 'node': None}],
         'sentences': [{'original': 'Riverside Library started at 350 and rise every month to 470 in June.', 'better': 'Riverside Library started at 310 and rose every month to 470 in June.', 'fixes': [0]}],
         'corrected': body['text'].replace('rise every', 'rose every'), 'range': None if short else [6.0, 6.5], 'words': len(body['text'].split()), 'seconds': body.get('seconds'),
         'reason': ('Too short to estimate a band.' if en else '字数太少，这次不估分（这一题至少要写 150 词）。') if short else None,
         'notice': 'This is under the words asked for.' if en else '这篇少于题目要求的 150 词；字数不够会影响「任务完成」这一项。',
         'criteria': [{'key': k, 'title': t, 'range': None if short else rng, 'good': 'A clear overview.' if en else '有清楚的概述。', 'why': 'Key features are not fully covered.' if en else '关键特征写得不够充分。'} for k, t, rng in crit],
         'figures': [{'said': '1,200 visitors', 'series': 'University Library', 'x': 'Jan', 'value': 1200, 'real': 1200, 'ok': True},
                     {'said': 'started at 350', 'series': 'Riverside Library', 'x': 'Jan', 'value': 350, 'real': 310, 'ok': False}] if item['task'] == 1 else []}
    if body.get('prev'):
        r.update(prev=body['prev'], prev_range=[5.5, 6.0], prev_fixed=1, fixes=[], sentences=[])
    if 'markup' in body['text']:  # everything the AI writes, and the numbers, as markup: the page shows it as text or leaves it out
        r.update(comment=IW_BAD, notice=IW_BAD, words=IW_BAD, prev_fixed=IW_BAD, prev_range=[5.5, 6.0], range=[6.0, 6.0],
                 criteria=[dict(c, title=IW_BAD, good=IW_BAD, why=IW_BAD) for c in r['criteria']],
                 figures=[{'said': IW_BAD, 'series': IW_BAD, 'x': IW_BAD, 'value': 1, 'real': 42.4375, 'ok': False}])
    return r


def ielts_write_check(browser):
    """雅思写作练习 (49-write-ielts.js; 雅思备考 第一期 1e, the 内测版 only), on a phone: off, nothing of it; on but with no
    questions or marking on the server, nothing either; on, the way in from 写作批改, the two lists, each kind of chart,
    the clock and the word count, the draft with its seconds, the estimate as a range with its four criteria and the
    figures, 写第二稿 with the two estimates, the record in 练习记录, and the English page."""
    dev = 'ielts-write'
    opts = LS_SIZES['phone'][1]
    me = CFG['learners'][LS_SIZES['phone'][0]]
    sideways = 'document.documentElement.scrollWidth > innerWidth + 1'

    def open_(cookie, bank, who=me, en=False):
        ctx = browser.new_context(**opts, locale='zh-CN', service_workers='block', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies(([IELTS_COOKIE] if cookie else []) + [{'name': 'flow_session', 'value': who['token'], 'url': BASE}])
        if en:
            ctx.add_init_script(EN_ONCE)
        posts = []
        if bank is not None:
            ctx.route(lambda u: u.endswith('/api/next/ielts/writing'), lambda route: route.fulfill(json={'ready': True, 'tasks': bank}))

            def marking(route):
                body = json.loads(route.request.post_data or '{}'); posts.append(body)
                route.fulfill(json={'result': iw_marking(body, en), 'request_id': body.get('request_id')})
            ctx.route(lambda u: u.endswith('/api/next/writing'), marking)
        pg = ctx.new_page(); errors = []
        pg.on('pageerror', lambda e: errors.append(page_error(pg, e)))
        return ctx, pg, posts, errors

    # off (as on 语流), and on with nothing behind it (this checkout's own answer): no way in, the routes are 写作批改's
    seen = []
    for cookie in (False, True):
        ctx, pg, _, errors = open_(cookie, None)
        pg.goto(BASE + '/#/write/free', wait_until='networkidle'); settle(pg); pg.wait_for_timeout(500)
        entry = pg.locator('#view .iw-entry').count()
        ready = pg.evaluate("fetch('/api/next/ielts/writing').then(r => r.status === 200 ? r.json().then(d => d.ready && d.tasks.length > 0) : r.status)")
        go(pg, '#/write/ielts'); pg.wait_for_timeout(600)
        seen.append((entry, ready, pg.url.split('#')[1], not errors))
        ctx.close()
    check(dev, 'off: no 雅思写作练习 on 写作批改, the list answers 404 and #/write/ielts is 写作批改', seen[0][0] == 0 and seen[0][1] == 404 and seen[0][2].startswith('/write/') and 'ielts' not in seen[0][2] and seen[0][3], seen[0])
    check(dev, 'on, but no questions or marking here: still no way in and no empty page', seen[1][1] is True or (seen[1][0] == 0 and 'ielts' not in seen[1][2] and seen[1][3]), seen[1])

    # this checkout's own questions (corpus_data/ielts_writing.json, as its own route lists them; only the marking stands
    # in): both lists have them all, and every Task 1 chart is drawn inside its card with every group named
    ctx, pg, _, errors = open_(True, None)
    pg.goto(BASE + '/#/write/free', wait_until='networkidle'); settle(pg)
    own = pg.evaluate("fetch('/api/next/ielts/writing').then(r => r.ok ? r.json() : {}).then(d => d.tasks || [])")
    ctx.close()
    ctx, pg, _, errors = open_(True, own)
    pg.goto(BASE + '/#/write/ielts', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#view .iw-row', timeout=8000); pg.wait_for_timeout(300)
    rows = [pg.locator('#view .iw-row').count()]
    pg.click('#view .iw-tabs button[data-k="1"]'); pg.wait_for_timeout(200); rows.append(pg.locator('#view .iw-row').count())
    off = []
    for q in [t for t in own if t['task'] == 1]:
        go(pg, '#/write/ielts/' + q['id']); pg.wait_for_selector('#view .iw-chart', timeout=8000); pg.wait_for_timeout(150)
        got = pg.evaluate("""() => { const c = document.querySelector('#view .iw-chart'), svg = c.querySelector('svg'), box = svg && svg.getBoundingClientRect(), edge = c.getBoundingClientRect().right + 1;
          const texts = svg ? [...svg.querySelectorAll('text')] : [], names = texts.filter(t => t.getAttribute('text-anchor') === 'middle').map(t => t.getBoundingClientRect());
          return { drawn: !!(svg || c.querySelector('.iw-table')), out: texts.some(t => { const b = t.getBoundingClientRect(); return b.left < box.left - 1 || b.right > box.right + 1; }),
            over: names.some((b, i) => i && b.left < names[i - 1].right - 0.5 && b.top < names[i - 1].bottom && names[i - 1].top < b.bottom),
            wide: [...c.querySelectorAll('svg, table, .iw-keys span, .iw-cats li')].some(e => e.getBoundingClientRect().right > edge && !e.closest('.iw-scroll')), sideways: %s }; }""" % sideways)
        if not got['drawn'] or got['out'] or got['over'] or got['wide'] or got['sideways']:
            off.append((q['id'], got))
    check(dev, 'the questions of this checkout: all in the two lists, every Task 1 chart drawn inside its card with no names on top of each other',
          len(own) > 0 and rows == [sum(t['task'] == 2 for t in own), sum(t['task'] == 1 for t in own)] and rows[1] > 0 and not off and not errors, (len(own), rows, off[:3], errors[:2]))
    ctx.close()

    ctx, pg, posts, errors = open_(True, IW_BANK)
    pg.goto(BASE + '/#/write/free', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#view .iw-entry', timeout=8000)
    pg.click('#view .iw-entry'); pg.wait_for_selector('#view .iw-row', timeout=8000); pg.wait_for_timeout(300)
    lst = pg.evaluate("""() => ({ h1: document.querySelector('#view h1').textContent.trim(), tab: document.querySelector('#view .iw-tabs [aria-selected=true]').textContent.trim(),
      rows: [...document.querySelectorAll('#view .iw-row')].map(a => [a.getAttribute('href'), a.querySelector('.tiny').textContent.trim()]),
      tm: !!document.querySelector('#view .ielts-tm'), sideways: %s })""" % sideways)
    check(dev, 'the list: from 写作批改, Task 2 first, each question with its topic, words and minutes, the trademark line',
          lst['h1'] == '雅思写作练习' and lst['tab'] == 'Task 2 · 议论文' and lst['rows'] == [['#/write/ielts/t2-uniforms', '教育 · 至少 250 词 · 40 分钟']] and lst['tm'] and not lst['sideways'], lst)
    pg.click('#view .iw-tabs button[data-k="1"]'); pg.wait_for_timeout(200)
    t1 = pg.evaluate("[...document.querySelectorAll('#view .iw-row')].map(a => [a.querySelector('.iw-q').textContent.trim(), a.querySelector('.tiny').textContent.trim()])")
    check(dev, 'the list, Task 1: a row is named by its chart, with the kind of chart',
          [r[1].split(' · ')[1] for r in t1] == ['折线图', '柱状图', '饼图', '表格'] and t1[0][0] == 'Average daily visitors to three libraries' and '至少 150 词 · 20 分钟' in t1[0][1], t1)

    # each kind of chart is drawn from the question's own numbers, and 看数字 has them all as text
    charts = {}
    for pid in ('t1-library-visits', 't1-commute', 't1-energy-home', 't1-cinema-prices'):
        go(pg, '#/write/ielts/' + pid); pg.wait_for_selector('#view .iw-chart', timeout=8000)
        charts[pid] = pg.evaluate("""() => { const c = document.querySelector('#view .iw-chart'), svg = c.querySelector('svg'), q = s => c.querySelectorAll(s).length;
          const box = svg && svg.getBoundingClientRect(), out = svg ? [...svg.querySelectorAll('text')].some(t => { const b = t.getBoundingClientRect(); return b.left < box.left - 1 || b.right > box.right + 1; }) : false;
          return { lines: q('polyline'), dots: q('circle'), bars: q('rect'), slices: q('path'), keys: [...c.querySelectorAll('.iw-keys span')].map(x => x.textContent.trim()),
            cells: [...c.querySelectorAll('.iw-table td')].map(x => x.textContent.trim()), fold: !!c.querySelector('details.iw-nums'), made: /数据为虚构/.test(c.textContent), out,
            dash: [...c.querySelectorAll('.iw-keys svg .iw-ln')].map(l => getComputedStyle(l).strokeDasharray !== 'none').join(), open: [...c.querySelectorAll('.iw-ln')].every(l => getComputedStyle(l).fill === 'none'), names: svg ? [...svg.querySelectorAll('text')].map(t => t.textContent).filter(t => !/^[\d.]+$/.test(t)) : [],
            ticks: svg ? [...svg.querySelectorAll('text')].map(t => t.textContent).filter(t => /^[\\d.]+$/.test(t)) : [], sideways: %s }; }""" % sideways)
    ln, bar, pie, tb = (charts[k] for k in ('t1-library-visits', 't1-commute', 't1-energy-home', 't1-cinema-prices'))
    check(dev, 'Task 1, a line graph: a line and a legend entry per series, a dot per value, round steps on the axis, 看数字 with every value',
          ln['lines'] == 3 and ln['dots'] == 18 and ln['keys'] == ['Central Library', 'Riverside Library', 'University Library'] and ln['ticks'] == ['0', '500', '1000', '1500']
          and ln['dash'] == 'false,true,true' and ln['open'] and ln['names'][:6] == ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun']
          and ln['fold'] and len(ln['cells']) == 18 and '1450' in ln['cells'] and ln['made'] and not ln['out'] and not ln['sideways'], ln)
    check(dev, 'Task 1, a bar chart: a bar per value, round steps, every group named (a long name on lines of its own, inside the chart)',
          bar['bars'] == 10 and bar['keys'] == ['Head office', 'Factory site'] and bar['ticks'] == ['0', '20', '40', '60'] and ''.join(bar['names']).replace(' ', '').startswith('CarBusTrainBicycleOnfootfromthestation')
          and not bar['out'] and not bar['sideways'], bar)
    check(dev, 'Task 1, a pie chart: a slice per part, the legend has the chart\'s own values', pie['slices'] == 5 and pie['keys'][0] == 'Heating 45%' and pie['keys'][3] == 'Lighting 7%' and not pie['sideways'], pie)
    check(dev, 'Task 1, a table: the table itself, nothing drawn, no sideways scroll of the page', tb['lines'] + tb['bars'] + tb['slices'] == 0 and not tb['fold'] and tb['cells'] == ['12', '640', '6', '8', '910', '4', '15', '420', '9'] and not tb['sideways'], tb)

    # the box, the clock, the count
    go(pg, '#/write/ielts/t1-library-visits'); pg.wait_for_selector('#iwIn', timeout=8000); pg.wait_for_timeout(300)
    box = pg.evaluate("""() => { const t = document.getElementById('iwIn'); return { off: ['spellcheck', 'autocorrect', 'autocapitalize', 'autocomplete'].map(a => t.getAttribute(a)).join(' '),
      clock: document.getElementById('iwClock').textContent, n: document.getElementById('iwN').textContent, solid: document.querySelectorAll('#view .btn.primary').length, tm: !!document.querySelector('#view .ielts-tm') }; }""")
    check(dev, 'a question: auto-correction off in the box, the clock waits for the first letter, one solid button, the trademark line',
          box == {'off': 'false off off off', 'clock': '限时 20 分钟，写下第一个字开始计时', 'n': '0 词 · 至少 150', 'solid': 1, 'tm': True}, box)
    pg.locator('#iwIn').press_sequentially('In 2020 there were 1,200 visitors', delay=5); pg.wait_for_timeout(2200)
    run = pg.evaluate("[document.getElementById('iwClock').textContent, document.getElementById('iwN').textContent]")
    pg.wait_for_timeout(2100); run.append(pg.evaluate("document.getElementById('iwClock').textContent"))
    tick = [int(m.group(1)) if m else -1 for m in (re.fullmatch(r'限时 20 分钟 · 已用 0:0(\d)', t) for t in (run[0], run[2]))]
    check(dev, 'typing starts the clock and it goes on; a number counts as a word, as the marking counts', 2 <= tick[0] <= 4 and 2 <= tick[1] - tick[0] <= 3 and run[1] == '6 词 · 至少 150', run)
    pg.locator('#iwIn').press_sequentially('. ' + IW_TEXT, delay=0)
    go(pg, '#/write/ielts'); pg.wait_for_selector('#view .iw-row', timeout=8000)
    go(pg, '#/write/ielts/t1-library-visits'); pg.wait_for_selector('#iwIn', timeout=8000); pg.wait_for_timeout(1500)
    back = pg.evaluate("[document.getElementById('iwClock').textContent, document.getElementById('iwIn').value.length, !!document.querySelector('#view .draft-note')]")
    check(dev, 'left and back: the draft is there with the time used on it, and the clock waits for the next letter', re.fullmatch(r'限时 20 分钟 · 已用 0:0[4-8]', back[0]) and back[1] > 200 and back[2], back)

    # the marking: a range and its caveat, the four criteria, the figures against the chart, the sentences, 写第二稿
    pg.locator('#iwIn').press_sequentially(' ', delay=0)
    pg.click('#iwGo'); pg.wait_for_selector('#iwOut .result', timeout=8000); pg.wait_for_timeout(300)
    res = pg.evaluate("""() => { const o = document.getElementById('iwOut'), t = s => [...o.querySelectorAll(s)].map(x => x.textContent.trim().replace(/\\s+/g, ' '));
      return { big: t('.iw-big'), est: o.querySelector('.iw-est').textContent.replace(/\\s+/g, ' '), crit: t('.iw-crit b'), ranges: t('.iw-crit .iw-r'), figs: t('.card.flat .small').filter(x => /^[✓✗]/.test(x)),
        red: [...o.querySelectorAll('.iw-off')].map(x => getComputedStyle(x).color === getComputedStyle(o.querySelector('.tiny.muted')).color), sents: o.querySelectorAll('.wr-sent').length,
        copy: !!o.querySelector('#wrCopy'), second: !!o.querySelector('#iwSecond'), solid: document.querySelectorAll('#view .btn.primary').length, sideways: %s,
        hint: /看数字/.test((o.querySelector('.iw-off') || o).closest('.card').textContent), clock: document.getElementById('iwClock').textContent, go: document.getElementById('iwGo').textContent.trim(),
        tip: document.getElementById('iwDraft').textContent.trim(), ro: document.getElementById('iwIn').readOnly }; }""" % sideways)
    sent = posts[-1] if posts else {}
    check(dev, 'what is sent: the type, the question, the seconds used, no first draft', sent.get('type') == 'ielts1' and sent.get('prompt') == 't1-library-visits' and 4 <= (sent.get('seconds') or 0) <= 15 and not sent.get('prev') and sent.get('request_id'), {k: v for k, v in sent.items() if k != 'text'})
    check(dev, 'the estimate is a range with 「语流估算，不是官方成绩」, never one number', res['big'] == ['AI 估计 6.0–6.5'] and '语流估算，不是官方成绩' in res['est'] and '少于题目要求' in res['est'], res)
    check(dev, 'the four criteria by the marking\'s own names, each a range', res['crit'] == ['任务完成', '连贯与衔接', '词汇', '语法'] and res['ranges'] == ['6.0–6.5', '6.0–6.5', '5.5–6.0', '5.5–6.0'], res)
    check(dev, 'Task 1: the figures written against the chart\'s, a wrong one in grey with what the chart has', res['figs'] == ['✓ 1,200 visitors', '✗ started at 350 图里是 310'] and res['red'] == [True] and res['hint'], res)
    check(dev, 'the corrected sentences and text as 写作批改 shows them, 写第二稿 offered, one solid button, no sideways scroll', res['sents'] == 1 and res['copy'] and res['second'] and res['solid'] == 1 and not res['sideways'], res)
    # 查词 1.1: a word of the corrected sentence opens the word card (the same one a text's words open); a struck-out or own
    # sentence, the figures and the criteria are not words to tap
    tap = pg.evaluate("""() => { const o = document.getElementById('iwOut'); return { fixed: o.querySelectorAll('.wr-sent .fixed .wt').length, text: o.querySelectorAll('.wr-fixed .wt').length,
        stray: [...document.querySelectorAll('#view .wt')].filter(w => !w.closest('.wr-sent .fixed, .wr-fixed')).length, hint: o.querySelectorAll('.wr-tap').length }; }""")
    pg.click('#iwOut .wr-sent .fixed .wt[data-w="rose"]'); pg.wait_for_function("() => !document.getElementById('sheet').hidden && !document.querySelector('#sheetCard .loading')", timeout=8000)
    tap['card'] = 'rose' in (pg.text_content('#sheetCard') or '')
    pg.keyboard.press('Escape'); pg.wait_for_function("document.getElementById('sheet').hidden", timeout=5000); pg.wait_for_timeout(250)
    check(dev, 'the corrected English taps word by word and a word opens its card; one grey line says so; nothing else on the page can be tapped as a word',
          tap['fixed'] == 11 and tap['text'] > 20 and tap['stray'] == 0 and tap['hint'] == 1 and tap['card'], tap)
    check(dev, 'once marked, what is handed in next is the second draft: the button says so, the clock starts again, the box can be written in',
          res['go'] == '交第二稿' and res['tip'] == '第二稿：在上面直接改，改完再交。' and res['clock'] == '限时 20 分钟，写下第一个字开始计时' and not res['ro'], res)
    first = sent.get('request_id')
    pg.click('#iwSecond'); pg.wait_for_timeout(200)
    second = [pg.evaluate("!!document.getElementById('iwSecond')")]
    pg.locator('#iwIn').press_sequentially(' Central Library also', delay=5); pg.wait_for_timeout(2200); pg.locator('#iwIn').press_sequentially(' went down.', delay=5)
    # left half-way and back: it is still the second draft of the same first one
    go(pg, '#/write/ielts'); pg.wait_for_selector('#view .iw-row', timeout=8000)
    go(pg, '#/write/ielts/t1-library-visits'); pg.wait_for_selector('#iwIn', timeout=8000); pg.wait_for_timeout(1500)
    second += pg.evaluate("[document.getElementById('iwGo').textContent.trim(), document.getElementById('iwDraft').textContent.trim(), /Central Library also went down/.test(document.getElementById('iwIn').value)]")
    pg.locator('#iwIn').press_sequentially(' ', delay=0)
    pg.click('#iwGo'); pg.wait_for_selector('#iwOut .iw-est .small', timeout=8000); pg.wait_for_timeout(300)
    two = pg.evaluate("[document.querySelector('#iwOut .iw-est').textContent.replace(/\\s+/g, ' '), !!document.getElementById('iwSecond'), document.getElementById('iwGo').textContent.trim(), document.getElementById('iwDraft').textContent.trim()]")
    check(dev, '写第二稿: written in the same box (also after leaving and coming back), sent with the first draft\'s id and its own seconds, the two estimates side by side and how many points are gone',
          second == [False, '交第二稿', '第二稿：在上面直接改，改完再交。', True] and posts[-1].get('prev') == first and 2 <= (posts[-1].get('seconds') or 0) <= 4
          and '第一稿 5.5–6.0 → 这一稿 6.0–6.5' in two[0] and '这一稿改掉了 1 处' in two[0] and not two[1] and two[2:] == ['再批改一次', ''], (second, two, {k: v for k, v in posts[-1].items() if k != 'text'}, first))

    # too little to judge by: said so, no number anywhere
    go(pg, '#/write/ielts/t2-uniforms'); pg.wait_for_selector('#iwIn', timeout=8000)
    pg.locator('#iwIn').press_sequentially('I think uniforms are good for all the students at school.', delay=0)
    pg.click('#iwGo'); pg.wait_for_selector('#iwOut .result', timeout=8000); pg.wait_for_timeout(300)
    none = pg.evaluate("[document.querySelector('#iwOut .iw-est').textContent.replace(/\\s+/g, ' '), document.querySelectorAll('#iwOut .iw-big, #iwOut .iw-r').length, document.querySelectorAll('#iwOut .iw-crit').length]")
    check(dev, 'too little to judge by: 「这次样本不够，不估」 with the reason, no band on the page, the criteria still say why',
          none[0].startswith('这次样本不够，不估') and '字数太少' in none[0] and none[1] == 0 and none[2] == 4 and posts[-1].get('type') == 'ielts2', none)
    short = posts[-1].get('request_id')
    pg.locator('#iwIn').press_sequentially(' Here is some markup too.', delay=0)
    pg.click('#iwGo'); pg.wait_for_selector('#iwOut .iw-big', timeout=8000); pg.wait_for_timeout(400)
    bad = pg.evaluate("""() => { const o = document.getElementById('iwOut'); return { ran: !!window.iwBad, tags: o.querySelectorAll('img').length, shown: o.textContent.split('<img src=x').length - 1,
      big: o.querySelector('.iw-big').textContent, est: o.querySelector('.iw-est').textContent.replace(/\\s+/g, ' '), real: /图里是 42\\.4375/.test(o.textContent), sideways: %s }; }""" % sideways)
    check(dev, 'handed in again without 写第二稿: still sent as the next draft of the first', posts[-1].get('prev') == short and bool(short), (posts[-1].get('prev'), short))
    check(dev, 'markup in what the AI wrote is shown as text, a number that is not one is left out, one band is still shown as a range, a chart value keeps its decimals',
          not bad['ran'] and bad['tags'] == 0 and bad['shown'] >= 10 and bad['big'] == 'AI 估计 5.5–6.0' and '第一稿 5.5–6.0 → 这一稿 5.5–6.0' in bad['est'] and ' 词' not in bad['est'].replace('至少', '') and '改掉了' not in bad['est']
          and bad['real'] and not bad['sideways'], bad)
    go(pg, '#/write/ielts/not-a-question'); pg.wait_for_selector('#view .iw-row', timeout=8000)
    check(dev, 'a question that is not there goes to the list', pg.url.endswith('#/write/ielts'), pg.url)

    # its record in 练习记录: the same marking, the question, 再练一次 to that question
    today = time.strftime('%Y-%m-%d', time.gmtime(time.time() + 8 * 3600))
    rec = {'id': 'j77', 'kind': 'write', 'type': 'writing', 'title': '雅思写作练习 Task 1', 'label': '写作批改', 'at': int(time.time()), 'day': today, 'score': 'AI 估计 6.0–6.5', 'note': '改了 1 处',
           'round': None, 'lang': 'zh', 'minutes': 18, 'answer': None, 'said': None, 'fixes': {'total': 1, 'kept': 1}, 'saved': [], 'again': '#/write/ielts1',
           'result': iw_marking({'type': 'ielts1', 'prompt': 't1-library-visits', 'text': IW_TEXT, 'seconds': 1080})}
    pg.route(lambda u: '/api/next/history/j77' in u, lambda route: route.fulfill(json=rec))
    go(pg, '#/history/j77'); pg.wait_for_selector('#view .hist-foot', timeout=8000); pg.wait_for_timeout(300)
    hist = pg.evaluate("""() => ({ big: (document.querySelector('#view .iw-big') || {}).textContent, crit: document.querySelectorAll('#view .iw-crit').length, bars: document.querySelectorAll('#view .wr-bars').length,
      again: (document.querySelector('#view .hist-main') || { getAttribute: () => '' }).getAttribute('href'), q: [...document.querySelectorAll('#view h2')].map(h => h.textContent.trim()).includes('题目'),
      tm: !!document.querySelector('#view .ielts-tm'), solid: document.querySelectorAll('#view .btn.primary').length, sideways: %s })""" % sideways)
    check(dev, '练习记录: the record shows the range and the four criteria (not 写作批改\'s four scores), the question, 再练一次 to that question',
          hist == {'big': 'AI 估计 6.0–6.5', 'crit': 4, 'bars': 0, 'again': '#/write/ielts/t1-library-visits', 'q': True, 'tm': True, 'solid': 1, 'sideways': False}, hist)
    go(pg, '#/write/ielts1'); pg.wait_for_selector('#view .iw-row', timeout=8000)
    check(dev, '#/write/ielts1 (a record\'s own link) is the Task 1 list', pg.evaluate("document.querySelector('#view .iw-tabs [aria-selected=true]').dataset.k") == '1')
    lists = []
    for k in ('2', '1'):  # the week's plan opens the list of one task (exam_sprint.OPEN)
        go(pg, '#/write/ielts/' + k); pg.wait_for_selector('#view .iw-row', timeout=8000); pg.wait_for_timeout(200)
        lists.append(pg.evaluate("[document.querySelector('#view .iw-tabs [aria-selected=true]').dataset.k, !!document.getElementById('iwIn'), location.hash]"))
    check(dev, '#/write/ielts/2 and /1 (今天这一篇) are the two lists, not a question', lists == [['2', False, '#/write/ielts/2'], ['1', False, '#/write/ielts/1']], lists)
    check(dev, 'no script errors', not errors, errors[:3])
    ctx.close()

    # 全英文界面: nothing Chinese left on the list, a question or its marking (a question's topic word is left out; the AI
    # label keeps both languages: 「AI 生成 · AI-generated」)
    ctx, pg, posts, errors = open_(True, IW_BANK, CFG['learners']['english'], en=True)
    left = """() => [...document.querySelectorAll('#view *')].filter(e => !e.closest('[data-zh],[translate=no],textarea') && [...e.childNodes].some(n => n.nodeType === 3 && /[\\u3400-\\u9fff]/.test(n.textContent) && !/^AI 生成 · AI-generated$/.test(n.textContent.trim())))
      .map(e => e.textContent.trim().slice(0, 30)).concat([...document.querySelectorAll('#view [aria-label],#view [placeholder]')].map(e => (e.getAttribute('aria-label') || '') + (e.getAttribute('placeholder') || '')).filter(t => /[\\u3400-\\u9fff]/.test(t)))"""
    pg.goto(BASE + '/#/write/ielts', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#view .iw-row', timeout=8000); pg.wait_for_timeout(300)
    en = {'list': pg.evaluate(left), 'row': pg.evaluate("document.querySelector('#view .iw-row .tiny').textContent.trim()")}
    go(pg, '#/write/ielts/t1-library-visits'); pg.wait_for_selector('#iwIn', timeout=8000)
    pg.locator('#iwIn').press_sequentially(IW_TEXT, delay=0); pg.wait_for_timeout(1100)
    en['clock'] = pg.evaluate("[document.getElementById('iwClock').textContent, document.getElementById('iwN').textContent]")
    pg.click('#iwGo'); pg.wait_for_selector('#iwOut .result', timeout=8000); pg.wait_for_timeout(300)
    en['page'] = pg.evaluate(left); en['big'] = pg.evaluate("document.querySelector('#iwOut .iw-big').textContent + ' | ' + document.querySelector('#iwOut .iw-est .tiny').textContent")
    en['sideways'] = pg.evaluate(sideways)
    pg.locator('#iwIn').press_sequentially(' More.', delay=0); pg.click('#iwGo'); pg.wait_for_selector('#iwOut .iw-est .small', timeout=8000); pg.wait_for_timeout(300)
    en['second'] = pg.evaluate(left); en['two'] = pg.evaluate("document.querySelector('#iwOut .iw-est').textContent.replace(/\\s+/g, ' ')")
    go(pg, '#/write/ielts1'); pg.wait_for_selector('#view .iw-row', timeout=8000); pg.wait_for_timeout(300)
    en['task1'] = pg.evaluate(left); en['kinds'] = pg.evaluate("[...document.querySelectorAll('#view .iw-row .tiny')].map(x => x.textContent.trim().split(' · ')[0])")
    go(pg, '#/write/ielts/t2-uniforms'); pg.wait_for_selector('#iwIn', timeout=8000)
    pg.locator('#iwIn').press_sequentially('I think uniforms are good for all the students at school.', delay=0)
    pg.click('#iwGo'); pg.wait_for_selector('#iwOut .result', timeout=8000); pg.wait_for_timeout(300)
    en['none'] = pg.evaluate(left); en['why'] = pg.evaluate("document.querySelector('#iwOut .iw-est').textContent.trim().slice(0, 40)")
    check(dev, 'English: the list, a question and its marking have no Chinese left, the estimate reads as a range with its caveat',
          not en['list'] and not en['page'] and en['row'] == 'at least 250 words · 40 min' and re.fullmatch(r'20 minutes · used 0:0\d', en['clock'][0]) and en['clock'][1].endswith('words · at least 150')
          and en['big'].startswith("AI estimate 6.0–6.5 | Flow's estimate, not an official score") and not en['sideways'] and not errors, (en, errors[:2]))
    check(dev, 'English: the Task 1 list, a second draft and a text too short to estimate have no Chinese left either',
          not en['second'] and 'First draft 5.5–6.0 → this draft 6.0–6.5' in en['two'] and not en['task1'] and len(en['kinds']) == 4 and not en['none'] and bool(en['why']) and not errors, (en, errors[:2]))
    ctx.close()

    # a narrow phone in the dark, ten groups with long names (one of them markup): numbered under the bars, every name listed, nothing run
    ctx, pg, posts, errors = open_(True, IW_BANK + [IW_LONG])
    pg.set_viewport_size({'width': 360, 'height': 740}); pg.emulate_media(color_scheme='dark')
    pg.goto(BASE + '/#/write/ielts/t1-city-spending', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#view .iw-chart svg', timeout=8000); pg.wait_for_timeout(300)
    many = pg.evaluate("""() => { const c = document.querySelector('#view .iw-chart'), svg = c.querySelector('svg'), box = svg.getBoundingClientRect();
      const texts = [...svg.querySelectorAll('text')], names = texts.filter(t => t.getAttribute('text-anchor') === 'middle'), r = names.map(t => t.getBoundingClientRect());
      return { bars: c.querySelectorAll('rect').length, nums: names.map(t => t.textContent).join(), cats: [...c.querySelectorAll('.iw-cats li')].map(l => l.textContent.trim().slice(0, 12)),
        over: r.some((b, i) => i && b.left < r[i - 1].right - 0.5), out: texts.some(t => { const b = t.getBoundingClientRect(); return b.left < box.left - 1 || b.right > box.right + 1; }),
        wide: [svg, ...c.querySelectorAll('.iw-cats li, .iw-keys span')].some(e => e.getBoundingClientRect().right > c.getBoundingClientRect().right + 1 || e.getBoundingClientRect().right > innerWidth),
        ran: !!window.iwBad, tags: c.querySelectorAll('img').length, cell: [...c.querySelectorAll('.iw-table td')].map(x => x.textContent.trim()).includes('6.125'),
        dark: getComputedStyle(c).getPropertyValue('--c0').trim(), sideways: %s }; }""" % sideways)
    check(dev, '360 px, dark: ten long group names are numbered under their bars and listed below, none dropped or overlapping, markup in a name is text, a value keeps its decimals, the dark colours',
          many['bars'] == 20 and many['nums'] == '1,2,3,4,5,6,7,8,9,10' and len(many['cats']) == 10 and many['cats'][0] == 'Public trans' and not many['over'] and not many['out'] and not many['wide'] and not many['ran'] and many['tags'] == 0
          and many['cell'] and many['dark'] == '#338ced' and not many['sideways'] and not errors, (many, errors[:2]))
    ctx.close()


def dictation_check(browser):
    """听写三级 (52-dictation.js; the 内测版 only), one size: off, no row on 练习 and #/dictation goes back; on, 练习 → 听写
    lists the levels with their numbers, a 句子 is written with autocorrect off and the text never on the page, and
    对一下 shows the words marked and why (the marking itself: tests/test_dictation.py)."""
    dev = 'dictation'
    opts = LS_SIZES['phone'][1]
    ctx = browser.new_context(**opts, locale='zh-CN', service_workers='block', bypass_csp=True)
    ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][LS_SIZES['phone'][0]]['token'], 'url': BASE}])
    pg = ctx.new_page(); errors = []
    pg.on('pageerror', lambda e: errors.append(str(e)))
    pg.goto(BASE + '/#/practice', wait_until='networkidle'); settle(pg)
    off = pg.query_selector('#view a[href="#/dictation"]') is None
    pg.goto(BASE + '/#/dictation'); pg.wait_for_timeout(1200)
    check(dev, '听写 off (正式版): no row on 练习, #/dictation goes back to 练习', off and pg.url.endswith('#/practice'), pg.url)
    ctx.add_cookies([PHASE1_COOKIE])
    pg.goto(BASE + '/#/practice'); pg.reload(wait_until='networkidle'); settle(pg)
    pg.evaluate(OPEN_FOLDS); pg.click('#view a[href="#/dictation"]'); pg.wait_for_selector('#view .dict-levels', timeout=8000)
    rows = pg.evaluate("() => [...document.querySelectorAll('#view .dict-levels .pc-row')].map(a => [a.getAttribute('href'), a.querySelector('.dict-n').textContent])")
    check(dev, '听写: the levels that have something today, each with its number', any(h == '#/dictation/sentence' for h, _ in rows) and all(n for _, n in rows), rows)
    pg.click('#view a[href="#/dictation/sentence"]'); pg.wait_for_selector('#dIn', timeout=8000)
    box = pg.evaluate("() => { const i = document.getElementById('dIn'); return [i.getAttribute('autocorrect'), i.getAttribute('autocapitalize'), i.getAttribute('spellcheck'), document.querySelectorAll('#view .btn.primary').length, !!document.querySelector('#dPlay.primary')]; }")
    check(dev, '听写: autocorrect, capitals and spell check off; one solid button, 播放', box == ['off', 'off', 'false', 1, True], box)
    pg.fill('#dIn', 'the people'); pg.wait_for_timeout(100)
    swap = pg.evaluate("() => [!!document.querySelector('#dCheck.primary'), !!document.querySelector('#dPlay.primary')]")
    pg.click('#dCheck'); pg.wait_for_selector('#dRes .dict-res', timeout=8000)
    res = pg.evaluate("() => { const r = document.querySelector('#dRes'); return [r.querySelector('.dict-pct').textContent, r.querySelectorAll('.dict-w').length, r.querySelectorAll('.dict-why li').length, getComputedStyle(r.querySelector('.dict-w')).color === getComputedStyle(document.body).color, document.getElementById('dBox').hidden]; }")
    check(dev, '听写: written, 对一下 becomes the solid button; then the score, the missed words on grey with a reason each, the box put away',
          swap == [True, False] and res[0].endswith('%') and res[1] > 0 and res[2] >= res[1] and res[3] and res[4], [swap, res])
    l = pg.evaluate(LAYOUT_JS, True)
    check(dev, '听写: no sideways scroll on a phone', l['overflow'] <= 1, l['overflow'])
    check(dev, 'no script errors', not errors, errors[:3])
    ctx.close()


def recite_check(browser):
    """背稿 (53-recite.js; the 内测版 only), one phone: off, no row on 练习 and #/recite goes back; on, 练习 → 背稿 opens the
    paste screen (the D2 line under the box, one solid button), a pasted speech opens its page (today's task with its
    reason, each paragraph's six-step bar), level 1 marked 「我听了两遍」 says 过了 (no number) and moves the paragraph to
    跟读; 删掉这篇稿子 asks on the page (no dialog) and goes back to the paste screen (the records: tests/test_recite_api.py)."""
    dev = 'recite'
    opts = LS_SIZES['phone'][1]
    ctx = browser.new_context(**opts, locale='zh-CN', service_workers='block', bypass_csp=True)
    ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][LS_SIZES['phone'][0]]['token'], 'url': BASE}])
    ctx.add_init_script(FAKE_TTS)
    pg = ctx.new_page(); errors = []
    pg.on('pageerror', lambda e: errors.append(str(e)))
    dialogs = []
    pg.on('dialog', lambda d: (dialogs.append(d.message), d.dismiss()))
    pg.goto(BASE + '/#/practice', wait_until='networkidle'); settle(pg)
    off = pg.query_selector('#view a[href="#/recite"]') is None
    pg.goto(BASE + '/#/recite'); pg.wait_for_timeout(1200)
    check(dev, '背稿 off (正式版): no row on 练习, #/recite goes back to 练习', off and pg.url.endswith('#/practice'), pg.url)
    ctx.add_cookies([PHASE1_COOKIE])
    pg.goto(BASE + '/#/practice'); pg.reload(wait_until='networkidle'); settle(pg)
    pg.wait_for_selector('#view a[href="#/recite"]', state='attached', timeout=8000); pg.evaluate(OPEN_FOLDS)
    pg.click('#view a[href="#/recite"]'); pg.wait_for_selector('#rcText, #view .rc-list', timeout=8000)
    if pg.query_selector('#view .rc-list'):  # a text left from another run in this server: start a new one from the list
        pg.click('#view a[href="#/recite/new"]'); pg.wait_for_selector('#rcText', timeout=8000)
    paste = pg.evaluate("() => [document.querySelectorAll('#view .btn.primary').length, document.querySelector('#rcPasteBox').textContent.includes('别贴公司的保密内容'), document.querySelectorAll('#view [data-pur]').length]")
    check(dev, '背稿: the paste screen with the D2 line, 用在哪 chips and one solid button', paste == [1, True, 8], paste)
    pin = pg.evaluate("""() => { const g = document.getElementById('rcGo').getBoundingClientRect(), t = document.querySelector('.tabs');
      return {inView: g.bottom <= innerHeight + 1 && g.top >= 0, aboveTabs: !t || t.offsetParent === null || g.bottom <= t.getBoundingClientRect().top + 1,
              seg: document.querySelectorAll('#view .rc-new .seg').length, how: !!document.getElementById('rcHow'), howShut: document.getElementById('rcHowBody').hidden}; }""")
    check(dev, '背稿: 「开始」 is on the first screen (above the tab bar), 要背到 and 每天练 are segmented, 怎么用 is folded', pin['inView'] and pin['aboveTabs'] and pin['seg'] == 2 and pin['how'] and pin['howShut'], pin)
    speech = ("Good morning, everyone. Three years ago, I could not order a coffee in English. Today, I want to tell you how I learned to stop being afraid.\n\n"
              "For a long time, I believed that I had to be perfect before I could speak. So I waited, and I said nothing.\n\n"
              f"So here is my message: do not wait to be ready. Begin with one sentence today, number {int(time.time() * 1000) % 1000000}. Thank you.")  # never a text saved before
    pg.fill('#rcText', speech); pg.click('#view [data-pur="report"]')
    strict = pg.evaluate("() => document.querySelector('#view [data-str][aria-checked=true]').dataset.str")
    pg.click('#rcGo'); pg.wait_for_selector('#view .rc-today', timeout=8000)
    one = pg.evaluate("() => [document.querySelectorAll('#view .rc-para').length, document.querySelectorAll('#view .rc-para .rc-bar').length, document.querySelectorAll('#view .btn.primary').length, document.querySelector('#view .rc-today').textContent]")
    check(dev, '背稿: 汇报 picks 骨架; the text page: today\'s task and why, each paragraph with its bar, one solid button',
          strict == 'bone' and one[0] == 3 and one[1] == 3 and one[2] == 1 and '第一次打开这篇' in one[3], [strict, one])
    # 听熟: 「我听了两遍」 only after two plays (the browser voice here, faked: FAKE_TTS)
    pg.route('**/api/next/tts', lambda q: q.fulfill(status=503, json={'error': '服务器朗读没有开启', 'code': 'off'}))
    pg.click('#view a.rc-para >> nth=0'); pg.wait_for_selector('#rcHeard', timeout=8000)
    early = pg.evaluate("() => document.getElementById('rcHeard').disabled")
    pg.click('#rcPlay'); pg.wait_for_function("() => /1/.test(document.getElementById('rcTimes').textContent)", timeout=8000)
    pg.click('#rcPlay'); pg.wait_for_function("() => !document.getElementById('rcHeard').disabled", timeout=8000)
    solid = pg.evaluate("() => [...document.querySelectorAll('#view .btn.primary')].map(b => b.id)")
    check(dev, '背稿: 「我听了两遍」 opens after two plays and is then the one solid button', early and solid == ['rcHeard'], [early, solid])
    pg.click('#rcHeard'); pg.wait_for_selector('#rcRes .rc-res', timeout=8000)
    res = pg.evaluate("() => document.querySelector('#rcRes').textContent")
    check(dev, '背稿: 听熟 marked 「我听了两遍」: 过了, up to 跟读, no number', '过了' in res and '跟读' in res and not re.search(r'\d', res), res)
    pg.click('#rcRes a[href^="#/recite/"] >> nth=0'); pg.wait_for_selector('#view .rc-today', timeout=8000)
    lv = pg.evaluate("() => document.querySelectorAll('#view .rc-para')[0].querySelectorAll('.rc-bar i.on').length")
    check(dev, '背稿: the first paragraph now shows two steps', lv == 2, lv)
    # 脱稿 (R6): a faked microphone and a faked check (no AI here): failed → one sentence overruled → pending → confirmed
    rid_ = re.search(r'#/recite/(\d+)', pg.url).group(1)
    pg.evaluate("""() => {
      navigator.mediaDevices.getUserMedia = async () => ({ getTracks: () => [] });
      window.MediaRecorder = class { constructor() { this.state = 'inactive'; this.mimeType = 'audio/webm'; }
        start() { this.state = 'recording'; }
        stop() { this.state = 'inactive'; setTimeout(() => { this.ondataavailable({ data: new Blob([new Uint8Array(2000)], { type: 'audio/webm' }) }); this.onstop(); }, 20); }
        static isTypeSupported() { return true; } };
    }""")
    row = lambda i, heat, **kw: {'i': i, 'heat': heat, 'n': 6, 'said': 6 if heat == 4 else 0, 'changed': [], 'left': [0, 1] if heat == 0 else [],
                                 'extra': [], 'halts': 0, 'moved': False, 'misread': 0, 'same': 0, **kw}
    sheet = lambda state, rows, finds: {'sentences': rows, 'words': ['good', 'morning'], 'heard': [], 'ratio': 0.9, 'halts': 0, 'findings': finds, 'passed': state == 'pending',
                                        'state': state, 'pending': state == 'pending', 'try_id': 7, 'too_fast': False, 'judge_failed': False, 'seconds': 40, 'needed': 45}
    bad = [row(i, 0 if i == 1 else 4) for i in range(8)]
    good = [row(i, 4) for i in range(8)]
    pg.route('**/api/next/recite/check', lambda q: q.fulfill(json={'result': sheet('failed', bad, [{'code': 'left', 'para': 0, 'sentences': [1], 'n': 6, 'said': 0}])}))
    pg.route('**/api/next/recite/fix', lambda q: q.fulfill(json={'result': sheet('pending', good, [{'code': 'fine'}]), 'levels': [6, 6, 6]}))
    pg.route('**/api/next/recite/confirm', lambda q: q.fulfill(json={'ok': True, 'state': 'confirmed', 'levels': [6, 6, 6], 'learnt': False}))
    pg.goto(BASE + f'/#/recite/{rid_}/all/full'); pg.wait_for_selector('#rcSay', timeout=8000)
    one_ = pg.evaluate("() => [document.querySelectorAll('#view .btn.primary').length, document.querySelector('#view').textContent]")
    check(dev, '背稿 脱稿: one solid button, says the AI cost, no placeholder', one_[0] == 1 and '每天最多 20 遍' in one_[1] and '马上开放' not in one_[1], one_[0])
    pg.click('#rcSay')
    if pg.query_selector('#micGo'): pg.click('#micGo')
    pg.wait_for_function("() => document.getElementById('rcSay').textContent.trim() === '说完了'", timeout=8000)
    pg.wait_for_timeout(900); pg.click('#rcSay'); pg.wait_for_selector('#view .rc-heat', timeout=8000)
    heat = pg.evaluate("() => [document.querySelectorAll('#view .rc-heat .rc-cell').length, document.querySelectorAll('#view .rc-heat .rc-cell.h0').length, document.querySelector('#rcRes').textContent]")
    check(dev, '背稿 脱稿: a cell a sentence, the missed one empty, the finding says what was missed, no percentage', heat[0] == 8 and heat[1] == 1 and '漏了第 2 句' in heat[2] and '%' not in heat[2], heat[:2])
    pg.click('#view .rc-heat .rc-cell.h0'); pg.wait_for_selector('#rcFix', timeout=4000)
    pg.click('#rcFix'); pg.wait_for_selector('#view [data-yes="1"]', timeout=4000)
    pend = pg.evaluate("() => [...document.querySelectorAll('#view .btn.primary')].map(b => b.textContent.trim())")
    check(dev, '背稿 脱稿: 「我说的是对的」 turns it into a pass that waits for the learner', pend == ['这几句我都是背出来的'], pend)
    pg.click('#view [data-yes="1"]'); pg.wait_for_function("() => document.querySelector('.rc-verdict').textContent === '过了'", timeout=4000)
    l = pg.evaluate(LAYOUT_JS, True)
    check(dev, '背稿 脱稿: confirmed, no sideways scroll on a phone', l['overflow'] <= 1, l['overflow'])
    pg.unroute('**/api/next/recite/check')
    pg.goto(BASE + f'/#/recite/{rid_}'); pg.wait_for_selector('#view .rc-today', timeout=8000)
    l = pg.evaluate(LAYOUT_JS, True)
    check(dev, '背稿: no sideways scroll on a phone', l['overflow'] <= 1, l['overflow'])
    pg.click('#rcDel'); pg.wait_for_selector('#rcDelHost [data-rc-yes]', timeout=4000)
    ask = pg.evaluate("() => document.querySelector('#rcDelHost').textContent")
    pg.click('#rcDelHost [data-rc-yes]'); pg.wait_for_selector('#rcText, #view .rc-list', timeout=8000)
    check(dev, '背稿: 删掉 asks on the page (no dialog), then back to the list (the paste screen when it was the only one)',
          '删了就找不回来' in ask and not dialogs and pg.url.endswith('#/recite'), [ask, dialogs, pg.url])
    check(dev, 'no script errors', not errors, errors[:3])
    ctx.close()


def walk_check(browser):
    """随身听's player (27-walk.js) with a made-up lesson: the lesson's two calls are answered here (a silent file), the
    听过 report goes to the server. One phone only (the group's time)."""
    dev = 'ls-walk'
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b'\0\0' * 8000 * 30)
    word = lambda a, card, text, zh: {'start': a, 'end': a + 4, 'card': card, 'word': text, 'zh': zh}
    lesson = {'lesson': '2026-12-02-10-uitest01', 'audio': '/audio/listen/' + 'a' * 32 + '.m4a', 'duration': 30, 'size': 480044,
              'minutes': 10, 'words': 2, 'ai': True, 'expires': int(time.time()) + 3 * 86400,
              'left_out': [{'card': 3, 'text': 'serendipity', 'why': 'no_zh'}],
              'chapters': [{'kind': 'intro', 'title': '开始', 'start': 0, 'end': 2, 'items': [{'start': 0, 'end': 2}]},
                           {'kind': 'words', 'title': '单词 第 1 组', 'start': 2, 'end': 12,
                            'items': [word(2, 900001, 'commute', '通勤'), word(7, 900002, 'thorough', '彻底的')]},
                           {'kind': 'listen', 'title': '精听', 'start': 12, 'end': 30, 'items': [
                               {'start': 12, 'end': 20, 'pack': 'campus-a2', 'i': 0, 'speed': 1, 'text': 'Where does the bus to the library stop?'},
                               {'start': 20, 'end': 26, 'pack': 'campus-a2', 'i': 1, 'speed': 1, 'text': 'It stops outside the main gate.'}]},
                           {'kind': 'own', 'title': '你导入的文章', 'start': 26, 'end': 30,
                            'items': [{'start': 26, 'end': 30, 'pack': 'import-uitest', 'i': 1, 'own': True}]}]}
    asked, files, heard, listened = [], [], [], []
    def session(route):
        asked.append(route.request.url)
        wait = len(asked) == 1
        route.fulfill(status=202 if wait else 200, content_type='application/json', body=json.dumps(
            {'lesson': lesson['lesson'], 'status': 'preparing', 'ready': 1, 'total': 3, 'again': '/api/next/listen-session?minutes=10'} if wait else lesson))
    def audio(route):
        files.append(1); route.fulfill(status=200, content_type='audio/wav', body=buf.getvalue())
    def relisten(route):
        listened.append(route.request.post_data_json)
        route.fulfill(status=200, content_type='application/json', body=json.dumps({'ok': True, 'label': '大部分', 'known': False, 'good': True, 'next_days': 5}))
    opts = LS_SIZES['phone'][1]
    token = CFG['learners'][LS_SIZES['phone'][0]]['token']
    ctx = browser.new_context(**opts, locale='zh-CN', service_workers='block', bypass_csp=True)
    ctx.add_cookies([{'name': 'flow_session', 'value': token, 'url': BASE}])
    # as on an iPhone: play() works only for a player a tap started (during the tap itself, not after an await)
    ctx.add_init_script("""(() => { const p = HTMLMediaElement.prototype.play, ok = new WeakSet(); window.__refused = 0;
        HTMLMediaElement.prototype.play = function () { if (window.event && window.event.type === 'click') ok.add(this);
          if (ok.has(this)) return p.call(this); window.__refused++; return Promise.reject(new DOMException('no tap', 'NotAllowedError')); }; })()""")
    pg = ctx.new_page(); errors = []
    pg.on('pageerror', lambda e: errors.append(str(e)))
    pg.goto(BASE + '/#/practice', wait_until='networkidle'); settle(pg)
    off = pg.query_selector('#view a[href="#/walk"]') is None
    pg.goto(BASE + '/#/walk'); pg.wait_for_timeout(1200)
    check(dev, '随身听 off (正式版): no row on 练习, #/walk goes to 今日', off and pg.query_selector('#wkGo') is None, pg.url)
    ctx.add_cookies([PHASE1_COOKIE])
    pg.route('**/api/next/listen-session**', session)
    pg.route('**/audio/listen/**', audio)
    pg.route('**/api/next/relisten', relisten)
    pg.route('**/api/next/material?id=import-uitest', lambda route: route.fulfill(
        status=200, content_type='application/json', body=json.dumps({'sentences': ['My first line.', 'My own second line.']})))
    pg.on('request', lambda r: heard.append(r.post_data_json) if r.url.endswith('/api/next/listen/heard') else None)
    pg.goto(BASE + '/#/practice'); pg.reload(wait_until='networkidle'); settle(pg)
    pg.click('#view a[href="#/walk"]'); pg.wait_for_selector('#wkGo', timeout=8000)
    check(dev, '随身听: no 今天这篇 row while the server has none', pg.query_selector('#wkTodayGo') is None)
    # 今天这篇 (单词一根线 · 做法 1): its row, the lesson asked by id, 听完那一问, 「这段不合适」
    today = {'lesson': 'pt-1-2026-12-09', 'audio': '/audio/listen/' + 'b' * 32 + '.m4a', 'duration': 30, 'size': 480044, 'minutes': 3, 'ai': True, 'expires': int(time.time()) + 7 * 86400,
             'chapters': [{'kind': 'listen', 'title': '今天这篇', 'start': 0, 'end': 30, 'items': [{'start': 0, 'end': 30, 'text': 'I commute by bus.'}]}]}
    posted = []
    def today_api(route):
        route.fulfill(status=200, content_type='application/json', body=json.dumps({'ready': True, 'id': today['lesson'], 'title': 'A thorough commute', 'minutes': 3,
                      'words': [{'card': 900001, 'word': 'commute'}, {'card': 900002, 'word': 'thorough'}], 'sentences': 1, 'expires': today['expires']}))
    def today_session(route):
        asked.append(route.request.url); route.fulfill(status=200, content_type='application/json', body=json.dumps(today))
    def today_post(route):
        posted.append([route.request.url.split('/api/next/')[1], route.request.post_data_json])
        route.fulfill(status=200, content_type='application/json', body=json.dumps({'ok': True}))
    pg.route('**/api/next/listen/today', today_api); pg.route('**/api/next/listen-session?lesson=**', today_session)
    pg.route('**/api/next/listen/today/flag', today_post); pg.route('**/api/next/listen/words-check', today_post)
    pg.goto(BASE + '/#/walk/new'); pg.wait_for_selector('#wkGo', timeout=8000); pg.goto(BASE + '/#/walk/new')
    pg.reload(wait_until='networkidle'); pg.wait_for_selector('#wkTodayGo', timeout=8000)
    row = pg.text_content('#wkToday')
    check(dev, '随身听: 今天这篇 is a row above the usual lesson, with its title, minutes and word count', '用你的生词写的' in row and 'A thorough commute' in row and '3 分钟' in row and '2 个词' in row, row)
    pg.click('#wkTodayGo'); pg.wait_for_selector('#walkPlayer', timeout=12000)
    check(dev, '随身听: 今天这篇 is asked by its id and plays as a lesson, with 「这段不合适」', any('lesson=pt-1-2026-12-09' in a for a in asked) and pg.query_selector('#wkFlag') is not None, asked[-2:])
    pg.click('#wkFlag'); pg.wait_for_timeout(300)
    pg.evaluate("(() => { const k = document.querySelector('#wkSeek'); k.value = '29'; k.dispatchEvent(new Event('change')); })()"); pg.wait_for_selector('#wkWords', timeout=12000)
    pg.click('[data-miss="900002"]'); pg.click('#wkMissGo'); pg.wait_for_timeout(500)
    check(dev, '随身听: 今天这篇 listen-done question sends the missed words by card, the flag goes with the id',
          ['listen/today/flag', {'id': 'pt-1-2026-12-09'}] in posted and ['listen/words-check', {'lesson': 'pt-1-2026-12-09', 'ok': [], 'missed': [900002]}] in posted, posted)
    pg.unroute('**/api/next/listen/today'); pg.unroute('**/api/next/listen-session?lesson=**')
    pg.goto(BASE + '/#/walk/new'); pg.wait_for_selector('#wkGo', timeout=8000)
    asked.clear(); files.clear()
    pg.click('#wkGo'); pg.wait_for_selector('#walkPlayer', timeout=12000)
    pg.wait_for_function("document.querySelector('#wkPlay').dataset.on === 'true'", timeout=6000)
    check(dev, '随身听: 开始 asks until the sound is ready, fetches the file once and plays it', len(asked) == 2 and len(files) == 1
          and '已存到本机' in pg.text_content('.wk-sub'), (asked, len(files)))
    pg.wait_for_function("document.querySelector('#wkBig').textContent === 'commute'", timeout=8000)
    seen = pg.evaluate("[document.querySelector('#wkHead').textContent, document.querySelector('#wkSmall').textContent, navigator.mediaSession.metadata.title, navigator.mediaSession.metadata.artist]")
    check(dev, '随身听: the word, its meaning and its number, the same on the lock screen',
          seen[0] == '单词 第 1 组 · 第 1 个，共 2 个' and seen[1] == '通勤' and seen[2] == 'commute' and seen[3].startswith('语流') and 'AI' not in seen[3], seen)
    l = pg.evaluate(LAYOUT_JS, True)
    check(dev, '随身听: no sideways scroll, no squeezed text', l['overflow'] <= 1 and not l['squeezed'], l)
    pg.screenshot(path=str(OUT / f'{dev}-player.png'))
    pg.click('[data-ch="1"]'); pg.wait_for_function("document.querySelector('#wkBig').textContent.startsWith('Where does')", timeout=6000)
    pg.wait_for_timeout(1500); pg.click('#wkPlay'); pg.wait_for_function("document.querySelector('#wkPlay').dataset.on === 'false'", timeout=4000)
    check(dev, '随身听: a chapter button jumps there', '精听 · 第 1 句，共 2 句' == pg.text_content('#wkHead') and pg.get_attribute('[data-ch="1"]', 'aria-current') == 'true', pg.text_content('#wkHead'))
    pg.wait_for_timeout(800)
    last = heard[-1] if heard else {}
    check(dev, '随身听: what was played is reported as 听过, as stretches of the file (the server works out the words)',
          last.get('lesson') == lesson['lesson'] and 'items' not in last and any(11.9 <= a < 13 and b > a for a, b in last.get('played', []))
          and any(a < 1 and b > 1.5 for a, b in last.get('played', [])), last)
    pg.reload(wait_until='networkidle'); pg.wait_for_selector('#walkPlayer', timeout=10000); pg.wait_for_timeout(800)
    at = int(pg.input_value('#wkSeek'))
    check(dev, '随身听: opened again it waits where it stopped, 2 s earlier, from the file on the phone',
          10 <= at <= 14 and len(files) == 1 and len(asked) == 2 and '上次停在' in pg.text_content('#view'), (at, len(files), len(asked)))
    pg.click('[data-ch="2"]'); pg.wait_for_function("document.querySelector('#wkBig').textContent === 'My own second line.'", timeout=6000)
    check(dev, '随身听: an imported text shows its sentence, taken from the text itself', pg.text_content('#wkHead') == '你导入的文章 · 第 1 句，共 1 句', pg.text_content('#wkHead'))
    pg.wait_for_selector('#wkEnd', timeout=10000)
    check(dev, '随身听: nothing was played that a tap had not started', pg.evaluate('window.__refused') == 0, pg.evaluate('window.__refused'))
    text = pg.text_content('#view')
    check(dev, '随身听 听完了: counts, 听过 not 背过, what was left out', '单词 2 个' in text and '精听 2 句' in text and '导入的文章 1 句' in text and '不算背过' in text and 'serendipity' in text, text[:200])
    pg.click('#wkAsk [data-und="2"]'); pg.wait_for_function("document.querySelector('#wkAsk').textContent.includes('5 天后')", timeout=6000)
    check(dev, '随身听: 听过 never names the imported text or a word', bool(heard) and 'import-uitest' not in json.dumps(heard) and '900001' not in json.dumps(heard), heard[-1:])
    check(dev, '随身听 听完了: the answer about the text goes to 复听', listened == [{'pack': 'campus-a2', 'understood': 2}], listened)
    pg.screenshot(path=str(OUT / f'{dev}-end.png'), full_page=True)
    pg.goto(BASE + '/#/practice'); pg.wait_for_timeout(600)
    check(dev, '随身听: no script errors', not errors, errors[:3])
    ctx.close()


def walk_tablet_check(browser):
    """平板 随身听 (B8, the user's tablet design and 「不留空」): sideways (1180×820, touch) the chapters a list on the left with
    「接下来要听」 under them, the player on the right reaching the bottom with the word's example in it; upright (820×1180) the
    player as on a phone with the example, 「接下来要听」 under it; a phone (390) none of that and no card asked."""
    dev = 'tablet-walk'
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b'\0\0' * 8000 * 30)
    word = lambda a, card, text, zh: {'start': a, 'end': a + 4, 'card': card, 'word': text, 'zh': zh}
    line = lambda a, i, text: {'start': a, 'end': a + 4, 'pack': 'campus-a2', 'i': i, 'speed': 1, 'text': text}
    lesson = {'lesson': '2026-12-09-10-uitest03', 'audio': '/audio/listen/' + 'c' * 32 + '.m4a', 'duration': 30, 'size': 480044,
              'minutes': 10, 'words': 2, 'ai': True, 'expires': int(time.time()) + 3 * 86400, 'left_out': [],
              'chapters': [{'kind': 'intro', 'title': '开始', 'start': 0, 'end': 2, 'items': [{'start': 0, 'end': 2}]},
                           {'kind': 'words', 'title': '单词 第 1 组', 'start': 2, 'end': 12,
                            'items': [word(2, 900001, 'commute', '通勤'), word(7, 900002, 'thorough', '彻底的')]},
                           {'kind': 'listen', 'title': '精听', 'start': 12, 'end': 30, 'items': [
                               line(12, 0, 'Where does the bus to the library stop?'), line(16, 1, 'It stops outside the main gate.'),
                               line(20, 2, 'How often does it come?'), line(24, 3, 'About every ten minutes.')]}]}
    cards = []
    def card(route):
        cid = int(route.request.url.split('id=')[1].split('&')[0]); cards.append(cid)
        route.fulfill(status=200, content_type='application/json', body=json.dumps({'card': {'id': cid, 'kind': 'word', 'text': 'commute' if cid == 900001 else 'thorough',
            'examples': [{'text': 'I commute to work by train.' if cid == 900001 else 'They did a thorough check.', 'zh': '例句的中文。'}]}}))
    def open_player(viewport):
        ctx = browser.new_context(viewport=viewport, is_mobile=True, has_touch=True, locale='zh-CN', service_workers='block', bypass_csp=True)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['guide']['token'], 'url': BASE}, PHASE1_COOKIE])
        ctx.route('**/api/next/listen-session**', lambda route: route.fulfill(status=200, content_type='application/json', body=json.dumps(lesson)))
        ctx.route('**/audio/listen/**', lambda route: route.fulfill(status=200, content_type='audio/wav', body=buf.getvalue()))
        ctx.route('**/api/next/vocab/card?id=*', card)
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.goto(BASE + '/#/walk', wait_until='networkidle'); pg.wait_for_selector('#wkGo', timeout=8000)
        pg.click('#wkGo'); pg.wait_for_selector('#walkPlayer', timeout=10000); pg.wait_for_timeout(1000)
        return ctx, pg
    errors = []
    ctx, pg = open_player({'width': 1180, 'height': 820})
    box = lambda sel: pg.evaluate("s => { const e = document.querySelector(s); if (!e || !e.offsetParent) return null; const r = e.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.right), Math.round(r.bottom)]; }", sel)
    q, card_box, nxt, new = box('.wk-q'), box('#walkPlayer'), box('#wkUpNext'), box('.wk-new')
    check(dev, '随身听 横放: chapters on the left with 接下来要听 under them and 换一节 at the foot, the player on the right as tall, the card\'s own row hidden',
          bool(q and card_box and nxt and new) and card_box[0] > q[2] and abs(card_box[1] - q[1]) < 4 and nxt[1] > q[3] and new[1] >= nxt[3]
          and abs(new[3] - card_box[3]) < 30 and card_box[3] > 760 and box('#walkPlayer .wk-chs') is None, (q, card_box, nxt, new))
    pg.wait_for_function("!!document.querySelector('#wkExtra .wk-ex')", timeout=6000)
    up = pg.evaluate("[...document.querySelectorAll('#wkUpNext li')].map(l => l.textContent)")
    check(dev, '随身听 横放: the word\'s example in the player, the next word and lines in 接下来要听, none cut off',
          'commute' in (pg.text_content('#wkExtra .wk-ex') or '') and bool(up) and 'thorough' in up[0]
          and pg.evaluate("(() => { const n = document.querySelector('#wkUpNext'), l = n.querySelector('li:last-child').getBoundingClientRect(); return l.bottom <= n.getBoundingClientRect().bottom + 1; })()"), up)
    pg.click('.wk-q [data-ch="1"]'); pg.wait_for_function("document.querySelector('#wkBig').textContent.startsWith('Where does')", timeout=6000)
    check(dev, '随身听 横放: a chapter in the list plays from there and is marked', pg.get_attribute('.wk-q [data-ch="1"]', 'aria-current') == 'true'
          and pg.get_attribute('#walkPlayer [data-ch="1"]', 'aria-current') == 'true', pg.get_attribute('.wk-q [data-ch="1"]', 'aria-current'))
    pg.click('#wkNext'); pg.wait_for_timeout(300)
    pg.evaluate("(() => { const e = document.querySelector('#wkSeek'); e.value = '17'; e.dispatchEvent(new Event('change')); })()"); pg.wait_for_timeout(600)
    check(dev, '随身听 横放: in a text the line heard just before is in the player, the next ones in 接下来要听',
          'Where does the bus' in (pg.text_content('#wkExtra .wk-ctx') or '') and 'How often' in (pg.text_content('#wkUpNext li') or ''),
          (pg.text_content('#wkExtra'), pg.text_content('#wkUpNext')))
    pg.screenshot(path=str(OUT / 'tablet-walk-1180.png'))
    pg.set_viewport_size({'width': 820, 'height': 1180}); pg.wait_for_timeout(500)
    card_box, nxt = box('#walkPlayer'), box('#wkUpNext')
    check(dev, '随身听 竖放: the card\'s own row of chapters again, the left list gone, 接下来要听 under the player',
          box('#walkPlayer .wk-chs') is not None and box('.wk-q') is None and bool(card_box and nxt) and nxt[1] > card_box[3], (card_box, nxt))
    pg.screenshot(path=str(OUT / 'tablet-walk-820.png'))
    pg.goto(BASE + '/#/practice'); pg.wait_for_timeout(500)
    check(dev, '随身听 left: the two-column class goes with the page', pg.evaluate("!document.body.classList.contains('wide-walk')"), None)
    ctx.close()
    cards.clear()
    ctx, pg = open_player({'width': 390, 'height': 844})
    check(dev, '随身听 on a phone: no picture, example or 接下来要听, and no card asked', pg.evaluate("['#wkExtra', '#wkUpNext', '.wk-q'].every(s => getComputedStyle(document.querySelector(s)).display === 'none')")
          and not cards, cards)
    ctx.close()
    check(dev, 'no script errors', not errors, errors[:3])


def walk_shell_check(browser):
    """随身听 inside 语流's apps (27-walk.js, docs/native-bridge.md §3 lesson): the app plays and pins the lesson, the page
    draws from the app's news. A made-up FlowApp records the commands; its news is sent from here."""
    dev = 'ls-walk-app'
    word = lambda a, card, text, zh: {'start': a, 'end': a + 4, 'card': card, 'word': text, 'zh': zh}
    lesson = {'lesson': '2026-12-02-10-uitest02', 'audio': '/audio/listen/' + 'b' * 32 + '.m4a', 'duration': 30, 'size': 480044,
              'minutes': 10, 'words': 2, 'ai': True, 'expires': int(time.time()) + 3 * 86400, 'left_out': [],
              'chapters': [{'kind': 'intro', 'title': '开始', 'start': 0, 'end': 2, 'items': [{'start': 0, 'end': 2}]},
                           {'kind': 'words', 'title': '单词 第 1 组', 'start': 2, 'end': 12,
                            'items': [word(2, 900001, 'commute', '通勤'), word(7, 900002, 'thorough', '彻底的')]},
                           {'kind': 'listen', 'title': '精听', 'start': 12, 'end': 30, 'items': [
                               {'start': 12, 'end': 20, 'pack': 'campus-a2', 'i': 0, 'speed': 1, 'text': 'Where does the bus to the library stop?'}]}]}
    files, heard = [], []
    opts = LS_SIZES['phone'][1]
    token = CFG['learners'][LS_SIZES['phone'][0]]['token']
    ctx = browser.new_context(**opts, locale='zh-CN', service_workers='block', bypass_csp=True)
    ctx.add_cookies([{'name': 'flow_session', 'value': token, 'url': BASE}, PHASE1_COOKIE])
    ctx.add_init_script("""(() => { const subs = {}, calls = []; window.__app = { calls };
        const rec = name => (...a) => { calls.push([name, ...a]); return Promise.resolve({ ok: true, state: 'waiting' }); };
        window.FlowApp = { v: 1, platform: 'android', features: ['lesson', 'audio'], has: f => f === 'lesson' || f === 'audio', call: rec('call'),
          on: (t, fn) => { (subs[t] = subs[t] || []).push(fn); return () => {}; }, off() {},
          audio: { play: rec('play'), pause: rec('pause'), resume: rec('resume'), stop: rec('stop'), step: rec('step'), seek: rec('seek'),
                   seekTo: rec('seekTo'), set: rec('set'), state: () => Promise.resolve({ state: 'idle' }), progress: () => Promise.resolve(null) } };
        window.__emit = (t, d) => (subs[t] || []).forEach(fn => fn(d)); })()""")
    pg = ctx.new_page(); errors = []
    pg.on('pageerror', lambda e: errors.append(str(e)))
    pg.route('**/api/next/listen-session**', lambda route: route.fulfill(status=200, content_type='application/json', body=json.dumps(lesson)))
    pg.route('**/audio/listen/**', lambda route: (files.append(1), route.abort()))
    pg.on('request', lambda r: heard.append(r.post_data_json) if r.url.endswith('/api/next/listen/heard') else None)
    pg.goto(BASE + '/#/walk', wait_until='networkidle'); pg.wait_for_selector('#wkGo', timeout=8000)
    pg.click('#wkGo'); pg.wait_for_selector('#walkPlayer', timeout=10000)
    calls = pg.evaluate('window.__app.calls')
    play = next((c for c in calls if c[0] == 'play'), None) or [0, {}]
    p = play[1]
    check(dev, '随身听 in an app: 开始 hands the lesson to the app (key, chapters with the opening in the first, pinned until it expires, csrf)',
          p.get('key') == 'walk:' + lesson['lesson'] and p.get('src', '').endswith(lesson['audio']) and p.get('src', '').startswith('http')
          and [c['title'] for c in p.get('chapters', [])] == ['单词 第 1 组', '精听'] and p['chapters'][0]['start'] == 0 and p['chapters'][1]['start'] == 12
          and p.get('pin') == {'until': lesson['expires']} and p.get('at') == 0 and bool(p.get('csrf')), p)
    check(dev, '随身听 in an app: the page does not fetch the file or start a player of its own',
          not files and pg.evaluate("[...document.querySelectorAll('audio')].every(a => !a.src) && !navigator.mediaSession.metadata"), (files, pg.evaluate("[...document.querySelectorAll('audio')].map(a => a.src)")))
    pg.evaluate("window.__emit('audio', {key: 'walk:%s', state: 'playing', i: 0, n: 2, t: 2.2})" % lesson['lesson'])
    pg.evaluate("[2.2, 2.5, 2.8, 3.1].forEach(t => window.__emit('audio-tick', {key: 'walk:%s', i: 0, t, at: Date.now(), rate: 1}))" % lesson['lesson'])
    pg.wait_for_function("document.querySelector('#wkBig').textContent === 'commute' && document.querySelector('#wkPlay').dataset.on === 'true'", timeout=4000)
    check(dev, '随身听 in an app: the word and the play state are drawn from the app\'s news', pg.text_content('#wkHead') == '单词 第 1 组 · 第 1 个，共 2 个', pg.text_content('#wkHead'))
    pg.click('[data-ch="1"]')
    check(dev, '随身听 in an app: a chapter button asks the app to seek there', ['seekTo', 12] in [c[:2] for c in pg.evaluate('window.__app.calls')], pg.evaluate('window.__app.calls')[-2:])
    pg.evaluate("[12.1, 12.4, 12.7].forEach(t => window.__emit('audio-tick', {key: 'walk:%s', i: 1, t, at: Date.now(), rate: 1}))" % lesson['lesson'])
    pg.evaluate("window.__emit('audio', {key: 'walk:%s', state: 'paused', i: 1, n: 2, t: 12.7, why: 'remote'})" % lesson['lesson'])
    pg.wait_for_function("document.querySelector('#wkPlay').dataset.on === 'false'", timeout=4000)
    pg.wait_for_timeout(600)
    last = heard[-1] if heard else {}
    check(dev, '随身听 in an app: the app\'s ticks are reported as 听过 stretches (what it played, in the file\'s seconds)',
          last.get('lesson') == lesson['lesson'] and 'items' not in last and any(a < 3.5 and b > 3 for a, b in last.get('played', []))
          and any(11.9 <= a < 13 and b > 12.5 for a, b in last.get('played', [])), last)
    pg.click('#wkPlay')
    check(dev, '随身听 in an app: play after a pause resumes the app\'s player (no second play)', [c[0] for c in pg.evaluate('window.__app.calls')].count('play') == 1
          and pg.evaluate('window.__app.calls')[-1][0] == 'resume', pg.evaluate('window.__app.calls')[-1:])
    pg.evaluate("window.__emit('audio', {key: 'walk:%s', state: 'idle', i: 1, n: 2, t: 0, why: 'ended'})" % lesson['lesson'])
    pg.wait_for_selector('#wkEnd', timeout=6000)
    pg.goto(BASE + '/#/practice'); pg.wait_for_timeout(600)
    check(dev, '随身听 in an app: leaving the page does not stop the lesson', ['stop'] not in [c[:1] for c in pg.evaluate('window.__app.calls')], pg.evaluate('window.__app.calls')[-1:])
    check(dev, '随身听 in an app: no script errors', not errors, errors[:3])
    ctx.close()


def slow_check(browser):
    """精听's 播放设置 on the 内测版 (21-study-listen.js): 0.6× and 0.75× play the voice's own slower recordings, the 跟读
    switch, 整篇 and 段落循环; the 正式版 has none of it. The material's narration is made up here: the normal file's timing
    served under each speed's address, and a silent file for the sound."""
    dev = 'ls-slow'
    fix = Path(__file__).with_name('ui-fixtures') / 'audio' / 'us-f' / f'{PID}.json'
    timing = json.loads(fix.read_text())
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b'\0\0' * 8000 * 3)
    asked = []
    def narration(route):
        asked.append(route.request.url.split('?')[0].replace(BASE, ''))
        if route.request.url.split('?')[0].endswith('.json'):
            route.fulfill(status=200, content_type='application/json', body=json.dumps(timing))
        else:
            route.fulfill(status=200, content_type='audio/mp4', body=buf.getvalue())
    def material(route):
        r = route.fetch(); body = r.json()
        body['audio'] = {'voices': ['us-f'], 'version': 1, 'slow': {'s075': ['us-f'], 's060': ['us-f']}}
        route.fulfill(response=r, json=body)
    opts = LS_SIZES['phone'][1]
    token = CFG['learners'][LS_SIZES['phone'][0]]['token']
    for beta, native in ((True, True), (True, False), (False, False)):
        asked.clear()
        ctx = browser.new_context(**opts, locale='zh-CN', service_workers='block', bypass_csp=True)
        ctx.add_cookies([{'name': 'flow_session', 'value': token, 'url': BASE}] + ([PHASE1_COOKIE] if beta else []))
        if native:
            ctx.add_init_script(APP_AUDIO_FAKE)
            ctx.add_init_script("localStorage.setItem('flow-next-rate', '0.75')")
        pg = ctx.new_page(); errors = []
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.route('**/api/next/material?id=' + PID + '*', material)
        pg.route('**/audio/**/' + PID + '.*', narration)
        pg.route('**/audio/' + PID + '.*', narration)
        pg.goto(BASE + f'/#/m/{PID}/listen', wait_until='networkidle'); pg.wait_for_selector('#playAll', timeout=8000)
        if native:
            # The app applies the selected rate itself, including changes from the lock screen.
            pg.click('#playAll')
            pg.wait_for_function("window.__cmds.some(([cmd]) => cmd === 'audio.play')", timeout=4000)
            play = pg.evaluate("window.__cmds.find(([cmd]) => cmd === 'audio.play')[1]")
            check(dev, 'App 0.75× starts with normal audio and its timings',
                  play.get('rate') == 0.75 and '/audio/us-f/' + PID + '.mp4' in play.get('src', '')
                  and len(play.get('sentences', [])) == len(timing['sentences']), (play.get('src'), play.get('rate')))
            pg.click('.mini-player .speed-set')
            pg.click('#sheet [data-rate="0.6"]')
            pg.wait_for_function("window.__cmds.some(([cmd, o]) => cmd === 'audio.set' && o.rate === 0.6)", timeout=4000)
            check(dev, 'App 0.6× retunes without a second slowdown', not any('/audio/s0' in a for a in asked), asked)
            check(dev, 'App speed changes have no script errors', not errors, errors[:3])
            ctx.close(); continue
        pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet [data-rate]', timeout=4000)
        chips = pg.evaluate("[...document.querySelectorAll('#sheet [data-rate]')].map(b => b.dataset.rate)")
        extras = pg.evaluate("['#psFollow', '#psAll', '#psA', '#psB'].map(s => !!document.querySelector('#sheet ' + s))")
        if not beta:
            check(dev, '正式版: 语速 is 0.75 / 1 / 1.25, 跟读模式 is there (2026-12-09), 整篇 and 段落 are not', chips == ['0.75', '1', '1.25'] and extras == [True, False, False, False], (chips, extras))
            pg.click('#psDone'); pg.wait_for_timeout(200)
            has = pg.evaluate("[!!document.querySelector('#lsFollow')]")
            pg.goto(BASE + '/#/practice'); pg.wait_for_selector('.pc-row[href=\"#/follow\"]', state='attached', timeout=8000)
            check(dev, '正式版: 精听 has 「跟读模式」 and 练习 has the 跟读 row', has == [True], has)
            ctx.close(); continue
        check(dev, '内测版: 语速 has 0.6 / 0.75 / 0.9 / 1 / 1.25, and the 跟读 switch, 整篇 and 段落循环 are there',
              chips == ['0.6', '0.75', '0.9', '1', '1.25'] and all(extras), (chips, extras))
        pg.click('#sheet [data-rate="0.75"]'); pg.wait_for_timeout(1200)
        pg.click('#sheet [data-rate="0.6"]'); pg.wait_for_timeout(1200)
        pg.click('#sheet [data-rate="0.9"]'); pg.wait_for_timeout(800)
        check(dev, '内测版: 0.75× and 0.6× fetch the slower recordings, 0.9× goes back to the normal one',
              any('/audio/s075/us-f/' + PID + '.json' in a for a in asked) and any('/audio/s060/us-f/' + PID + '.json' in a for a in asked)
              and asked[-1].startswith('/audio/us-f/' + PID), asked)
        pg.click('#sheet #psFollow'); pg.click('#sheet #psAll')
        st = pg.evaluate("[document.querySelector('#sheet #psFollow').getAttribute('aria-pressed'), document.querySelector('#sheet #psAll').getAttribute('aria-pressed'), document.querySelector('#sheet [data-gap=\"-1\"]').getAttribute('aria-pressed')]")
        check(dev, '内测版: the 跟读 switch is 句后 「留时间跟说」, 整篇 is on', st == ['true', 'true', 'true'], st)
        fx = pg.evaluate("[...document.querySelectorAll('#sheet .follow-more')].every(e => !e.hidden) && !!document.querySelector('#sheet #psRec') && document.querySelector('#sheet [data-fx=\"1.5\"]').getAttribute('aria-pressed')")
        pg.click('#sheet [data-fx="2"]'); pg.wait_for_timeout(100)
        bar = pg.evaluate("[document.querySelector('#lsFollow').getAttribute('aria-pressed'), document.querySelector('#lsFollowSay').textContent, document.querySelector('#sheet [data-fx=\"2\"]').getAttribute('aria-pressed')]")
        check(dev, '内测版: 跟读模式 shows 停多久 (1.5 倍 first) and 录下来回放; 2 倍 is said under the text', fx == 'true' and bar[0] == 'true' and '2 倍' in bar[1] and bar[2] == 'true', (fx, bar))
        pg.click('#psDone'); pg.wait_for_timeout(300)
        pg.click('#mpNext'); pg.wait_for_timeout(500)  # 下一句: reading sentence 2
        pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet #psA', timeout=4000); pg.click('#sheet #psA'); pg.wait_for_timeout(300)
        pg.click('#mpNext'); pg.wait_for_timeout(300); pg.click('#mpNext'); pg.wait_for_timeout(500)  # sentence 4
        pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet #psB', timeout=4000); pg.click('#sheet #psB'); pg.wait_for_timeout(600)
        mark = pg.evaluate("(() => { const e = document.querySelector('.mini-player .mp-top .one'); return e ? [e.hidden, e.textContent] : null; })()")
        ok = bool(mark) and mark[0] is False and bool(re.fullmatch(r'(\d+)–(\d+) 句循环', mark[1] or '')) and int(mark[1].split('–')[0]) < int(mark[1].split('–')[1].split(' ')[0])
        check(dev, '内测版: 段落循环 from a start to a later end says so on the bar (「N–M 句循环」)', ok, mark)  # the reader moves on meanwhile: which sentences depends on timing
        pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet #psAbOff', timeout=4000); pg.click('#sheet #psAbOff'); pg.wait_for_timeout(400)
        mark = pg.evaluate("(() => { const e = document.querySelector('.mini-player .mp-top .one'); return e ? e.hidden : null; })()")
        check(dev, '内测版: 取消 takes the stretch loop away', mark is not False, mark)
        # 跟读 (the learner's ask 2026-12-09): 读's button opens 精听 with 跟读模式 on; 练习 → 跟读 offers the text again
        pg.evaluate("(() => { const l = JSON.parse(localStorage.getItem('flow-next-loop') || '{}'); l.gap = 0; localStorage.setItem('flow-next-loop', JSON.stringify(l)); })()")
        pg.goto(BASE + f'/#/m/{PID}/read'); pg.wait_for_selector('#toFollow', timeout=8000); pg.click('#toFollow'); pg.wait_for_selector('#lsFollow', timeout=8000)
        on = pg.evaluate("document.querySelector('#lsFollow').getAttribute('aria-pressed')")
        check(dev, '内测版: 读 has 「跟读」, and it opens 精听 with 跟读模式 on', on == 'true' and pg.url.endswith('/listen/follow'), (on, pg.url))
        pg.click('#lsFollow')
        off = pg.evaluate("document.querySelector('#lsFollow').getAttribute('aria-pressed') === 'false' && JSON.parse(localStorage.getItem('flow-next-loop')).gap === 0")
        check(dev, '关闭跟读后刷新不应重新开启', off and not pg.url.endswith('/follow'), pg.url)
        pg.click('[data-mode="shadow"]'); pg.click('#shFollow')
        pg.wait_for_selector('#lsFollow[aria-pressed="true"]')
        pg.click('[data-mode="shadow"]'); pg.click('#shFollow')
        check(dev, '跟读页也能关闭自动跟读', pg.get_attribute('#shFollow', 'aria-pressed') == 'false')
        pg.goto(BASE + '/#/practice'); pg.wait_for_selector('.pc-row[href="#/follow"]', state='attached', timeout=8000)
        settle(pg); pg.wait_for_timeout(1000); pg.evaluate(OPEN_FOLDS)
        folded = pg.evaluate("document.querySelectorAll('#view details.pc-fold').length")
        pg.evaluate("window.dispatchEvent(new HashChangeEvent('hashchange'))"); pg.wait_for_timeout(1500)  # the page drawn again
        closed = pg.evaluate("document.querySelectorAll('#view details.pc-fold:not([open])').length")
        check(dev, '内测版: 练习 drawn again keeps 全部练习 open', closed == 0, (folded, closed))
        pg.click('.pc-row[href="#/follow"]')
        pg.wait_for_selector('#flList .mrow, #flList p', timeout=8000); pg.wait_for_timeout(1500)
        got = pg.evaluate("[!!document.querySelector('[data-tap=\"follow-last\"][href$=\"/listen/follow\"]'), document.querySelectorAll('#flList .mrow').length]")
        check(dev, '内测版: 练习 → 跟读 has 「接着上次」 and texts to pick', got[0] and got[1] > 0, got)
        check(dev, '内测版: no script errors', not errors, errors[:3])
        ctx.close()


# 雅思备考's stand-ins (47-ielts-home.js): GET /api/next/ielts/home as exam_sprint.ielts_home answers it (tests/test_exam_sprint.py)
IH_FULL = {'exam': True, 'target': {'overall': 7.0, 'skills': {'speaking': 6.5, 'writing': 7.0, 'listening': 7.0, 'reading': 7.0}}, 'date': '2027-02-08', 'days': 62,
           'skills': [{'key': 'speaking', 'range': [6.0, 6.5], 'kind': 'ai'}, {'key': 'writing', 'range': [5.0, 5.0], 'kind': 'ai'}, {'key': 'reading', 'range': None, 'kind': 'practice', 'rate': 0.62, 'need': 8}],
           'week': {'done': 3, 'total': 8, 'items': [{'key': 'speaking', 'n': 3, 'done': 3, 'open': '#/speak/ielts'}, {'key': 'writing', 'n': 2, 'done': 0, 'open': '#/write/ielts'},
                                                      {'key': 'reading', 'n': 3, 'done': 0, 'open': '#/exam/ielts'}]},
           'today': {'key': 'writing', 'title': '写一篇 Task 2', 'minutes': 40, 'open': '#/write/ielts/2'}}
IH_NONE = {'exam': False, 'target': None, 'date': None, 'days': None, 'week': None, 'today': None,
           'skills': [{'key': 'speaking', 'range': None, 'kind': 'ai', 'need': '还没练过'}, {'key': 'reading', 'range': None, 'kind': 'practice', 'rate': None, 'need': 20}]}


def ielts_home_check(browser):
    """雅思备考 (47-ielts-home.js; 雅思备考 第一期 1h, the 内测版 only), on a phone: off, no row on 练习 and #/ielts is 今日; on,
    the row on 练习, the page from this server's own numbers, and from stand-ins: the target and days, each skill's
    estimate as a range on its strip with the target's line, reading as a rate, the week, today's piece as the one green
    button; without IELTS as 我的考试 the offer to set it; a guest; the English page."""
    dev = 'ielts-home'
    opts = LS_SIZES['phone'][1]
    me = CFG['learners'][LS_SIZES['phone'][0]]
    sideways = 'document.documentElement.scrollWidth > innerWidth + 1'

    def open_(cookie=True, data=None, who=me, en=False):
        ctx = browser.new_context(**opts, locale='zh-CN', service_workers='block', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies(([IELTS_COOKIE] if cookie else []) + ([{'name': 'flow_session', 'value': who['token'], 'url': BASE}] if who else []))
        if en:
            ctx.add_init_script(EN_ONCE)
        if data is not None:
            ctx.route(lambda u: u.endswith('/api/next/ielts/home'), lambda route: route.fulfill(json=data))
        pg = ctx.new_page(); errors = []
        pg.on('pageerror', lambda e: errors.append(page_error(pg, e)))
        return ctx, pg, errors

    read = """() => { const v = document.querySelector('#view'), t = s => [...v.querySelectorAll(s)].map(x => x.textContent.trim().replace(/\\s+/g, ' '));
      return { h1: t('h1')[0], sub: t('h1 + p')[0] || '', skills: [...v.querySelectorAll('.ih-skill')].map(a => [a.getAttribute('href'), a.querySelector('b').textContent, a.querySelector('.ih-top span').textContent.trim(),
          a.querySelectorAll('.ih-est').length, a.querySelectorAll('.ih-goal').length, Math.round(a.getBoundingClientRect().height) >= 44]),
        week: [...v.querySelectorAll('.ih-week .nrow')].map(a => [a.getAttribute('href'), a.classList.contains('st-solid'), [...a.querySelectorAll('b, .small')].map(x => x.textContent.trim()).join(' | ')]), count: t('#ihWeekH + span')[0] || '',
        solid: [...v.querySelectorAll('.btn.primary')].map(b => [b.textContent.trim(), b.getAttribute('href')]), note: t('.ih-card .tiny.muted').join(' '), tm: !!v.querySelector('.ielts-tm'), sideways: %s }; }""" % sideways

    # off (as on 语流): no row on 练习, #/ielts is 今日, the numbers answer 404
    ctx, pg, errors = open_(cookie=False)
    pg.goto(BASE + '/#/practice', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#view .pc-card', timeout=8000)
    off = [pg.locator('#view a[href="#/ielts"]').count(), pg.evaluate("fetch('/api/next/ielts/home').then(r => r.status)")]
    go(pg, '#/ielts'); pg.wait_for_timeout(600); off.append(pg.locator('#view .ih').count())
    check(dev, 'off: no 雅思备考 on 练习, its numbers answer 404, #/ielts shows nothing of it', off == [0, 404, 0] and not errors, (off, errors[:2]))
    ctx.close()

    # on: the row on 练习, and the page from this server's own numbers (no IELTS goal for this learner: the offer to set it)
    ctx, pg, errors = open_()
    pg.goto(BASE + '/#/practice', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#view a[href="#/ielts"]', state='attached', timeout=8000)
    pg.evaluate(OPEN_FOLDS); pg.click('#view a[href="#/ielts"]'); pg.wait_for_selector('#view .ih .ih-skill', timeout=8000); pg.wait_for_timeout(300)
    own = pg.evaluate(read)
    check(dev, 'on: 练习 → 雅思备考, from this server\'s own numbers: a row for each skill there is practice for, each opening it, the trademark line, one green button',
          own['h1'] == '雅思备考' and len(own['skills']) >= 2 and all(s[0] in ('#/speak/ielts', '#/write/ielts', '#/exam/ielts') and s[5] for s in own['skills']) and own['tm'] and len(own['solid']) == 1
          and not own['sideways'] and not errors, (own, errors[:2]))
    if own['solid'] and own['solid'][0][0] == '设成我的考试':
        pg.click('#ihSet'); pg.wait_for_selector('#sheetTitle', timeout=8000)
        check(dev, '设成我的考试 opens 我的考试', pg.inner_text('#sheetTitle') == '我的考试')
    ctx.close()

    # with a target, a date and practice behind it
    ctx, pg, errors = open_(data=IH_FULL)
    pg.goto(BASE + '/#/ielts', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#view .ih .ih-skill', timeout=8000); pg.wait_for_timeout(300)
    full = pg.evaluate(read)
    bar = pg.evaluate("""() => { const a = document.querySelector('#view .ih-skill'), s = a.querySelector('.ih-strip').getBoundingClientRect(), e = a.querySelector('.ih-est').getBoundingClientRect(), g = a.querySelector('.ih-goal').getBoundingClientRect();
      return [Math.round((e.left - s.left) / s.width * 100), Math.round((e.right - s.left) / s.width * 100), Math.round((g.left + g.width / 2 - s.left) / s.width * 100)]; }""")
    check(dev, 'the head and where each skill is: the target and the days; an estimate is a range (one band given twice still reads as one), reading is its practice rate',
          full['sub'] == '目标 7.0 · 离考试 62 天' and full['skills'] == [['#/speak/ielts', '口语', '6.0–6.5', 1, 1, True], ['#/write/ielts', '写作', '4.5–5.0', 1, 1, True], ['#/exam/ielts', '阅读', '练习正确率 62%', 0, 0, True]]
          and '竖线是你的目标' in full['note'] and '语流估算，不是官方成绩' in full['note'], full)
    check(dev, 'the strip: bands 1 to 9 from left to right, the estimate\'s block and the line of that skill\'s own target', abs(bar[0] - 62) <= 2 and abs(bar[1] - 69) <= 2 and abs(bar[2] - 69) <= 2, bar)
    check(dev, 'this week: each skill\'s count and what is done, the dot filled only when it is; today\'s piece is the one green button',
          full['count'] == '3 / 8' and full['week'] == [['#/speak/ielts', True, '口语 3 次 | 做完了'], ['#/write/ielts', False, '写作 2 篇 | 做了 0 篇'], ['#/exam/ielts', False, '阅读 3 组 | 做了 0 组']]
          and full['solid'] == [['今天：写一篇 Task 2 · 约 40 分钟', '#/write/ielts/2']] and full['tm'] and not full['sideways'] and not errors, (full, errors[:2]))
    ctx.close()

    # IELTS not the learner's exam; the week done; a guest
    ctx, pg, errors = open_(data=IH_NONE)
    pg.goto(BASE + '/#/ielts', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#view .ih .ih-skill', timeout=8000); pg.wait_for_timeout(300)
    none = pg.evaluate(read)
    check(dev, 'IELTS not set as 我的考试: no target line, no week, what each skill still needs, and the offer to set it as the one green button',
          none['sub'] == '' and [s[2:5] for s in none['skills']] == [['还没练过', 0, 0], ['还没做过', 0, 0]] and none['week'] == [] and [b[0] for b in none['solid']] == ['设成我的考试']
          and '竖线' not in none['note'] and not errors, (none, errors[:2]))
    ctx.close()
    done = dict(IH_FULL, today=None, week={'done': 8, 'total': 8, 'items': [dict(i, done=i['n']) for i in IH_FULL['week']['items']]})
    ctx, pg, errors = open_(data=done)
    pg.goto(BASE + '/#/ielts', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#view .ih .ih-skill', timeout=8000); pg.wait_for_timeout(300)
    fin = pg.evaluate(read)
    check(dev, 'the week done: every dot filled, no green button, a line saying so', fin['solid'] == [] and all(w[1] for w in fin['week']) and pg.locator('#view .ih-done').count() == 1 and not errors, (fin, errors[:2]))
    ctx.close()
    ctx, pg, errors = open_(who=None)
    pg.goto(BASE + '/#/ielts', wait_until='networkidle'); settle(pg)  # a first visit starts at 开局; the page is asked for after it
    go(pg, '#/ielts'); pg.wait_for_selector('#view .ih', timeout=8000); pg.wait_for_timeout(300)
    guest = pg.evaluate("[[...document.querySelectorAll('#view .ih .nrow')].map(a => a.getAttribute('href')), [...document.querySelectorAll('#view .btn.primary')].map(b => b.textContent.trim()), !!document.querySelector('#view .ielts-tm')]")
    check(dev, 'a guest: the three practices and 登录, no numbers asked for', guest == [['#/speak/ielts', '#/write/ielts', '#/exam/ielts'], ['登录'], True] and not errors, (guest, errors[:2]))
    # each of the three opens its own page for a guest too (the server's own answers, nothing stood in: on the 内测版 the
    # writing questions asked for an account, and 写作 led back to 写作批改, 2026-12-08); handing a text in asks to sign in
    there = []
    for href in guest[0]:
        go(pg, href); pg.wait_for_timeout(900); there.append(pg.evaluate("location.hash"))
    go(pg, '#/write/ielts'); pg.wait_for_timeout(900)
    wrote = [pg.locator('#view .iw-row').count()]
    if wrote[0]:
        pg.click('#view .iw-row'); pg.wait_for_selector('#iwIn', timeout=8000)
        pg.locator('#iwIn').press_sequentially('Some people think that school uniforms are useful.', delay=0); pg.click('#iwGo'); pg.wait_for_timeout(600)
        wrote += [pg.evaluate("!document.getElementById('sheet').hidden && /登录/.test(document.getElementById('sheetCard').textContent)"), pg.evaluate("location.hash").startswith('#/write/ielts/')]
    check(dev, 'a guest: 口语, 写作 and 阅读 each open their own page; a question can be read and written, and handing it in asks to sign in',
          there == guest[0] and wrote[0] > 0 and wrote[1:] == [True, True] and not errors, (there, wrote, errors[:2]))
    ctx.close()

    # 全英文界面 (today's piece and what a skill needs come from the server in the page's language)
    data = dict(IH_FULL, today=dict(IH_FULL['today'], title='Write a Task 2'))
    ctx, pg, errors = open_(data=data, who=CFG['learners']['english'], en=True)
    pg.goto(BASE + '/#/ielts', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#view .ih .ih-skill', timeout=8000); pg.wait_for_timeout(300)
    left = pg.evaluate("""() => [...document.querySelectorAll('#view *')].filter(e => !e.closest('[data-zh],[translate=no]') && [...e.childNodes].some(n => n.nodeType === 3 && /[\\u3400-\\u9fff]/.test(n.textContent))).map(e => e.textContent.trim().slice(0, 30))""")
    en = pg.evaluate(read)
    check(dev, 'English: no Chinese left, the head, the week and today\'s piece read in English',
          not left and en['sub'] == 'Target 7.0 · 62 days to the test' and en['week'][1][2] == 'Writing × 2 | 0 done' and en['solid'] == [['Today: Write a Task 2 · About 40 min', '#/write/ielts/2']] and not en['sideways'] and not errors,
          (left, en, errors[:2]))
    ctx.close()


class ImportListenFailure(AssertionError):
    """Only fixed labels and numeric observations may reach the UI report."""


def imported_step(pg, errors, path, *, title=None, text=None, csrf=None, previous=None):
    """Observe only the import and the transition under test. Never replay a failed action."""
    from urllib.parse import urlsplit, parse_qs
    from playwright.sync_api import TimeoutError as BrowserTimeout, Error as BrowserError

    if path not in ('direct', 'read', 'after-read'):
        raise ImportListenFailure('invalid import-listen path')
    start, first_error = time.monotonic(), len(errors)
    stage, pid, status = 'import', None, 0
    requests = failures = material_status = 0
    target = None

    def material(req):
        url = urlsplit(req.url)
        return url.path == '/api/next/material' and pid and pid in parse_qs(url.query).get('id', [])

    def requested(req):
        nonlocal requests
        if material(req):
            requests += 1

    def failed(req):
        nonlocal failures
        if material(req):
            failures += 1

    def response(res):
        nonlocal material_status
        if material(res.request):
            material_status = res.status

    listeners = [('request', requested), ('requestfailed', failed), ('response', response)]
    registered = []
    completed = False
    try:
        stage = 'register'
        for event, handler in listeners:
            registered.append((event, handler))
            pg.on(event, handler)
        stage = 'import'
        if previous is None:
            status, pid = pg.evaluate("""async ([title, text, csrf]) => {
                const r = await fetch('/api/next/import', {method:'POST', headers:{'Content-Type':'application/json',
                    'X-CSRF-Token':csrf}, body:JSON.stringify({title, text})});
                const body = await r.json().catch(() => null);
                return [r.status, body?.id];
            }""", [title, text, csrf])
            stage = 'http'
            if type(status) is not int or not 200 <= status < 300:
                raise ValueError()
            stage = 'id'
            if not isinstance(pid, str) or not re.fullmatch(r'imp-[A-Za-z0-9_-]+', pid):
                raise ValueError()
        else:
            pid, status = previous['id'], previous['status']
        stage = 'route'
        target = f"#/m/{pid}/{'read' if path == 'read' else 'listen'}"
        go(pg, target)
        if not pg.url.endswith(target):
            raise ValueError()
        if path == 'read':
            stage = 'read-along'
            pg.wait_for_selector('#readAlong')
        else:
            stage = 'mode'
            pg.wait_for_selector('[data-mode="listen"]')
            stage = 'click'
            pg.click('[data-mode="listen"]')
            stage = 'lines' if path == 'direct' else 'play'
            pg.wait_for_selector('#view .line.jump' if path == 'direct' else '#playAll')
        completed = True
        return {'id': pid, 'status': status}
    except Exception as exc:
        kind = 'timeout' if isinstance(exc, BrowserTimeout) else 'browser' if isinstance(exc, BrowserError) else 'invalid' if isinstance(exc, ValueError) else 'other'
        ms = int((time.monotonic() - start) * 1000)
        same = busy = retry = None
        try:
            same = pg.url.endswith(target) if target else None
            busy = pg.is_visible('#view[data-busy], #view .skeleton, #splash')
            retry = pg.is_visible('#retry')
        except Exception:
            pass
        raise ImportListenFailure(
            f'import-listen path={path} stage={stage} error={kind} ms={ms} http={status if type(status) is int else 0} '
            f'same={same} requests={requests} failed={failures} material={material_status} busy={busy} retry={retry}') from None
    finally:
        cleanup_errors = 0
        for event, handler in registered:
            try:
                pg.remove_listener(event, handler)
            except Exception:
                cleanup_errors += 1
        errors[first_error:] = ['import-listen script error'] * (len(errors) - first_error)
        if completed and cleanup_errors:
            raise ImportListenFailure(f'import-listen path={path} stage=cleanup failed={cleanup_errors}') from None


def _listen_cleanup(fn, *args):
    # Preserve a pending failure. Cleanup on its own must still fail the run.
    pending = sys.exc_info()[0] is not None
    try:
        fn(*args)
    except Exception:
        if not pending:
            raise ImportListenFailure('listen-speak stage=' + ('remove-listener' if args else 'browser-close')) from None


def speak_bar_check(browser):
    """口语情景 on a tablet (46-speak-tablet.js; B8, 2026-12-15): the bar under the talk is stuck to the foot of the screen,
    and from the 2nd to 4th line on the AI's new answer lay under it. After every line the last thing in the talk is clear
    of the bar and can be touched in its middle: sideways and upright, speaking (the large key) and typing (the box), the
    bar as tall as it is then (upright the hint is in it), a long answer (its first words in sight), the screen turned,
    English with 「看中文」 under a correction; reading back, the page is not pulled down. A phone, where the box is not
    stuck, is as it was. The answers are fixed here, so the lines and the bar are the same every run."""
    dev = 'tablet-speak'
    long_reply = ' '.join(['Of course, I can help you with that, and here is a little more to read.'] * 16)
    def serve(route, long_at):
        req = json.loads(route.request.post_data or '{}'); said = sum(1 for h in req.get('history', []) if h.get('role') == 'me')
        if not req.get('text'):
            return route.fulfill(json={'result': {'reply': 'Hi there! What can I get for you today?', 'scene': 'You are at the counter of a café.', 'role': 'barista'}})
        route.fulfill(json={'result': {'reply': long_reply if said + 1 == long_at else f'Line {said + 1}: sure. Would you like anything else with that?',
                                       'hint': 'Say what size you would like.', 'say': 'A large one, please.', 'pace': 'easier',
                                       'corrections': [{'original': 'I want', 'better': "I'd like", 'why': 'Softer and more polite when you order.'}]}})
    READ = """() => { const chat = document.getElementById('chat'), m = chat.lastElementChild, box = document.getElementById('dlgIn');
      const r = m.getBoundingClientRect(), bar = box.getBoundingClientRect(), b = (m.querySelector('.b') || m).getBoundingClientRect();
      const mid = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2), head = document.elementFromPoint(b.left + 24, b.top + 14);
      const zh = [...chat.querySelectorAll('.ex-zh-row button')].pop(), z = zh && zh.getBoundingClientRect();
      return { stuck: getComputedStyle(box).position === 'sticky', ai: m.classList.contains('ai'), top: Math.round(r.top), bottom: Math.round(r.bottom), bar: Math.round(bar.top), barH: Math.round(bar.height),
               mid: !!mid && m.contains(mid), head: !!head && m.contains(head), y: Math.round(scrollY), h: innerHeight,
               zh: zh ? [Math.round(z.bottom), zh.contains(document.elementFromPoint(z.left + z.width / 2, z.top + z.height / 2))] : null }; }"""
    def talk(w, h, typed, lines=4, long_at=0, en=False, motion='reduce', touch=True):
        ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, locale='zh-CN', service_workers='block', bypass_csp=True, reduced_motion=motion)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['english' if en else 'guide']['token'], 'url': BASE}])
        if en:
            ctx.add_init_script(EN_ONCE)
        pg = ctx.new_page(); errors = []
        pg.on('pageerror', lambda e: errors.append(page_error(pg, e)))
        pg.route('**/api/next/dialog', lambda route: serve(route, long_at))
        pg.goto(BASE + '/#/speak/cafe-order', wait_until='networkidle'); settle(pg)
        pg.click('#dlgStart'); pg.wait_for_selector('#chat .msg.ai', timeout=8000)
        if typed:
            typing(pg)
        seen = []
        for k in range(1, lines + 1):
            if typed:
                pg.fill('#dlgText', 'I want a large latte, please.'); pg.click('#dlgSend')
            else:  # the box is behind 「打字」: the line goes the way a recording's does once it is heard
                pg.evaluate("() => { document.getElementById('dlgText').value = 'I want a large latte, please.'; document.getElementById('dlgSend').click(); }")
            pg.wait_for_function("n => document.querySelectorAll('#chat .msg.ai').length > n && !document.querySelector('#chat .dlg-wait') && !document.getElementById('dlgEnd').disabled", arg=k, timeout=8000)
            pg.wait_for_timeout(300 if motion == 'reduce' else 1100)
            seen.append(pg.evaluate(READ))
        return ctx, pg, seen, errors
    clear = lambda x: x['ai'] and x['bottom'] <= x['bar'] + 1 and x['mid']
    for name, w, h in (('upright 820×1180', 820, 1180), ('upright 768×1024', 768, 1024), ('sideways 1024×768', 1024, 768), ('sideways 1180×820', 1180, 820)):
        for typed in (False, True):
            ctx, pg, seen, errors = talk(w, h, typed)
            how = 'typing' if typed else 'speaking'
            check(dev, f'口语情景 {name}, {how}: after each of 4 lines the AI\'s new answer is above the bar stuck to the foot of the screen, and its middle can be touched',
                  len(seen) == 4 and all(x['stuck'] and clear(x) for x in seen) and not errors, (seen, errors[:1]))
            if (w, typed) == (1024, True):  # the screen turned: the bar is another height (upright the hint is in it), the last answer still clear of it
                pg.screenshot(path=str(OUT / 'tablet-speak-1024-typing.png'))
                # the keyboard up in one of Flow's apps (the page itself gets shorter, 04-home-app.js): what is left over the bar still shows the answer
                pg.set_viewport_size({'width': 1024, 'height': 430}); pg.wait_for_timeout(500)
                x = pg.evaluate(READ)
                check(dev, '口语情景: the page made shorter by a keyboard (1024×430), the last answer is still above the bar', x['stuck'] and clear(x) and x['top'] >= 0, x)
                pg.set_viewport_size({'width': 768, 'height': 1024}); pg.wait_for_timeout(500)
                x = pg.evaluate(READ)
                check(dev, '口语情景: turned upright in the middle of a talk, the last answer is still above the bar', x['stuck'] and clear(x), x)
                # reading back: an earlier line that grows (看中文 opened under it) does not pull the page down to the end
                pg.evaluate("scrollTo(0, 0)"); pg.wait_for_timeout(200)
                pg.evaluate("() => { const b = document.querySelector('#chat .msg .b'); b.textContent += ' ' + 'and a few more words here '.repeat(8); }"); pg.wait_for_timeout(400)
                check(dev, '口语情景: reading back at the top, an earlier line that grows does not pull the page down', pg.evaluate('scrollY') == 0, pg.evaluate('scrollY'))
            if (w, typed) == (820, False):
                pg.screenshot(path=str(OUT / 'tablet-speak-820-speaking.png'))
            ctx.close()
    # a long answer: more than the room over the bar, so its first words are what is in sight
    for name, w, h, typed in (('sideways 1024×768, typing', 1024, 768, True), ('upright 820×1180, speaking', 820, 1180, False)):
        ctx, pg, seen, errors = talk(w, h, typed, lines=3, long_at=3)
        x = seen[-1]
        check(dev, f'口语情景 {name}: a long answer starts in sight (its first words can be touched, over the bar)', x['ai'] and 0 <= x['top'] < x['bar'] - 40 and x['head'] and not errors, (x, errors[:1]))
        ctx.close()
    # with the page's own smooth scrolling (no 减少动态效果)
    ctx, pg, seen, errors = talk(1180, 820, False, motion='no-preference')
    check(dev, '口语情景 sideways 1180×820, scrolling smoothly: the 4th answer ends up above the bar', clear(seen[-1]) and not errors, (seen[-1], errors[:1]))
    ctx.close()
    # English: 「Show Chinese · 看中文」 comes under the correction on the learner's line; it and the answer after it are above the bar
    ctx, pg, seen, errors = talk(1024, 768, True, en=True)
    x = seen[-1]
    check(dev, '口语情景 in English: the 4th answer and the 「看中文」 key over it are above the bar, and both can be touched',
          clear(x) and bool(x['zh']) and x['zh'][0] <= x['bar'] and x['zh'][1] and not errors, (x, errors[:1]))
    pg.screenshot(path=str(OUT / 'tablet-speak-1024-en.png')); ctx.close()
    # a phone: the box is in the page, not stuck, and the end of the talk is on the screen as before
    ctx, pg, seen, errors = talk(390, 844, True)
    x = seen[-1]
    check(dev, '口语情景 on a phone: the box is not stuck, the 4th answer is on the screen', not x['stuck'] and x['ai'] and x['bottom'] <= x['h'] and x['mid'] and not errors, (x, errors[:1]))
    ctx.close()


def listen_speak_run(pw):
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv,
                                 args=['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'])
    try:
        for size, (learner, opts) in LS_SIZES.items():
            dev = 'ls-' + size
            ctx = browser.new_context(**opts, locale='zh-CN', bypass_csp=True)
            ctx.grant_permissions(['microphone'], origin=BASE)
            # every microphone stream the page opens, to check each one is let go when its recording ends (an iPhone
            # plays everything through the earpiece while one is open); the one-time 「要用一下麦克风」 sheet: on the phone
            ctx.add_init_script("""(() => { const md = navigator.mediaDevices; if (!md || !md.getUserMedia) return; window.__mics = [];
                const g = md.getUserMedia.bind(md); md.getUserMedia = c => g(c).then(s => { window.__mics.push(s); return s; }); })()""")
            ctx.add_init_script("""(() => { window.__speaks = []; if (!window.speechSynthesis) return; const s = speechSynthesis.speak.bind(speechSynthesis);
                speechSynthesis.speak = u => { if (u && u.text && u.text.trim()) window.__speaks.push(u.text); return s(u); }; })()""")
            # Chrome has no navigator.audioSession (iOS 16.4+): a stand-in that remembers what the page set it to
            ctx.add_init_script("""(() => { if (navigator.audioSession) return; let t = 'auto';
                Object.defineProperty(navigator, 'audioSession', { configurable: true, value: { get type() { return t; }, set type(v) { t = v; } } }); })()""")
            if size != 'phone':
                ctx.add_init_script("try { localStorage.setItem('flow-mic-explained', '1'); } catch (e) {}")
            mic_free = "window.__mics.length > 0 && window.__mics.every(s => s.getTracks().every(t => t.readyState === 'ended'))"
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][learner]['token'], 'url': BASE}])
            pg = ctx.new_page(); errors = []
            pg.on('pageerror', lambda e: errors.append(1))
            touch = opts['has_touch']
            lay = lambda what: (lambda l: (check(dev, f'{what}: no sideways scroll', l['overflow'] <= 1, f"{l['overflow']}px {l['wide']}"),
                                           check(dev, f'{what}: no squeezed text', not l['squeezed'], l['squeezed'])))(pg.evaluate(LAYOUT_JS, touch))
            shot = lambda name: pg.screenshot(path=str(OUT / f'{dev}-{name}.png'), full_page=False)
            pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)

            # 听写: skipping to the end (or checking an empty box) is not listening; writing on half the sentences is
            go(pg, f'#/m/{PID}/listen'); pg.click('[data-mode="dictate"]'); pg.wait_for_selector('#dSkip', timeout=5000)
            dictated = []
            on_progress = lambda r: dictated.append(r.post_data or '') if r.url.endswith('/api/next/progress') else None
            pg.on('request', on_progress)
            toast_text = lambda: pg.text_content('#toast') or ''
            def through(write):
                pg.evaluate("document.querySelector('#toast').textContent = ''")
                for _ in range(80):
                    if write is not None:
                        pg.fill('#dIn', write); pg.click('#dCheck'); pg.wait_for_selector('#dNext', timeout=4000); pg.click('#dNext')
                    else:
                        pg.click('#dSkip')
                    pg.wait_for_timeout(60)
                    if '听写完了' in toast_text() or '还没打勾' in toast_text():
                        return toast_text()
                return toast_text()
            said = through(None)
            check(dev, '听写: skipped to the end leaves 听 unticked and says why', '还没打勾' in said and not any('"listen"' in x for x in dictated), (said, dictated[:2]))
            pg.fill('#dIn', ''); pg.click('#dCheck'); pg.wait_for_selector('#dNext', timeout=4000)
            check(dev, '听写: an empty box checked is not a tick either', not any('"listen"' in x for x in dictated), dictated[:2])
            pg.click('#dNext')
            said = through('the')
            check(dev, '听写: written on the sentences, the end says it is done', '听写完了' in said, said)
            pg.remove_listener('request', on_progress)
            # 跟读: record the first sentence, AI 点评 -> 发音分 with 准确 / 流利 / 完整 and the sound to practise
            go(pg, f'#/m/{PID}/listen'); pg.click('[data-mode="shadow"]'); pg.wait_for_selector('.line.sh.cur [data-r="0"]')
            # 去读 without having played anything here is not listening: no tick, and it says so
            progress = []
            pg.on('request', lambda r: progress.append(r.post_data or '') if r.url.endswith('/api/next/progress') else None)
            pg.click('#toRead'); pg.wait_for_timeout(800)
            said = pg.text_content('#toast') or ''
            check(dev, '跟读: 去读 with nothing played leaves 听 unticked and says why', '听过一半以上' in said and not any('"listen"' in x for x in progress), (said, progress[:2]))
            # 精听: tapping ▶ is not hearing a sentence — more than half of it has to play
            go(pg, f'#/m/{PID}/listen'); pg.click('[data-mode="listen"]'); pg.wait_for_selector('[data-say]')
            progress.clear(); pg.evaluate("document.querySelector('#toast').textContent = ''")
            pg.evaluate("document.querySelectorAll('[data-say]').forEach(b => b.click()); document.querySelector('#toRead').click()")
            pg.wait_for_timeout(800)
            said = pg.text_content('#toast') or ''
            check(dev, '精听: ▶ tapped on every sentence and left at once is not listening', '听过一半以上' in said and not any('"listen"' in x for x in progress), (said, progress[:2]))
            go(pg, f'#/m/{PID}/listen'); pg.wait_for_selector('[data-say]')
            n = pg.locator('[data-say]').count()
            # as a hidden page or a locked phone runs timers: once a second at most, while the sound goes on
            pg.evaluate('window.__si = window.setInterval; window.setInterval = (f, t, ...a) => window.__si(f, Math.max(1000, t || 0), ...a)')
            for k in range((n + 1) // 2):
                pg.locator('[data-say]').nth(k).click()
                pg.wait_for_function("!document.querySelector('.line.now')", timeout=20000)
            # 听 is already ticked by the 听写 above, so no request is sent again: what is checked is that nothing is refused
            pg.evaluate("document.querySelector('#toast').textContent = ''"); pg.click('#toRead'); pg.wait_for_timeout(800)
            said = pg.text_content('#toast') or ''
            pg.evaluate('window.setInterval = window.__si')
            check(dev, '精听: half the sentences played through counts as listened, with timers slowed to once a second', '还没打勾' not in said and pg.evaluate('location.hash').endswith('/read'), (n, said, pg.evaluate('location.hash')))
            go(pg, f'#/m/{PID}/listen'); pg.click('[data-mode="shadow"]'); pg.wait_for_selector('.line.sh.cur [data-r="0"]')
            pg.click('[data-r="0"]')
            if size == 'phone':  # the first time on a device: why the microphone is asked for, then a fresh tap records
                pg.wait_for_selector('#micGo', timeout=3000)
                sh = pg.text_content('#sheetCard') or ''
                check(dev, '麦克风: the first time, a sheet says when it is open and that iPhones ask again', '只在你点' in sh and 'iOS 的规定' in sh, sh[:90])
                pg.click('#micGo')
            pg.wait_for_selector('[data-r="0"].on', timeout=5000); pg.wait_for_timeout(1200)
            during = pg.evaluate('navigator.audioSession.type'); pg.click('[data-r="0"]')
            pg.wait_for_selector('[data-c="0"]:not([disabled])', timeout=5000)
            check(dev, '跟读: the microphone is let go when the recording ends', pg.evaluate(mic_free), pg.evaluate('window.__mics.length'))
            after = pg.evaluate('navigator.audioSession.type')
            check(dev, '跟读: iPhone audio session is play-and-record while recording, playback after', (during, after) == ('play-and-record', 'playback'), (during, after))
            pg.wait_for_selector('.line[data-i="0"] .sh-res .pron', timeout=10000); pg.wait_for_timeout(400)
            r = pg.evaluate("""() => { const o = document.querySelector('.line[data-i="0"] .sh-res'), n = o.querySelector('.pron-n'), chip = document.querySelector('[data-sc="0"]');
                const link = o.querySelector('.snd a'); return {n: n && n.textContent, est: o.textContent.includes('仅供参考') && !o.textContent.includes('由 AI 估计') && !o.textContent.includes('AI 听录音给的估计'), bars: [...o.querySelectorAll('.pron .ab .nm')].map(x => x.textContent),
                  widths: [...o.querySelectorAll('.pron .vbar i')].map(i => parseFloat(i.style.width) || 0), link: link && link.getAttribute('href'), chip: chip && !chip.hidden && chip.textContent,
                  avg: (document.querySelector('#shAvg') || {}).textContent || '', heard: o.textContent.includes('AI 听到：') }; }""")
            check(dev, '跟读: 发音分 says it is a guide only (「仅供参考」, no AI mark)', r['n'] and r['n'].isdigit() and r['est'], r)
            check(dev, '跟读: 准确 / 流利 / 完整 as three filled bars', r['bars'] == ['准确', '流利', '完整'] and len(r['widths']) == 3 and all(w > 0 for w in r['widths']), r)
            check(dev, '跟读: the sound to practise links to 发音入门', (r['link'] or '').startswith('#/sounds/'), r['link'])
            check(dev, '跟读: the sentence row keeps its score, and the text an average', r['chip'] == r['n'] and ('平均 ' + r['n']) in r['avg'] and r['heard'], r)
            lay('跟读 result'); pg.evaluate("document.querySelector('.line[data-i=\"0\"] .sh-res').scrollIntoView({block: 'center'})"); shot('shadow')
            if size == 'phone':
                pg.click('.line[data-i="0"] .snd a'); pg.wait_for_timeout(600)
                check(dev, '跟读: 去练 opens that 发音入门 set', pg.evaluate("location.hash").startswith('#/sounds/') and bool(pg.query_selector('#view h1')), pg.evaluate('location.hash'))
                # 练习记录 (phase 2 step 4): that reading is a record: 之前练过 under the 跟读 tab, the sentence with its score on the record,
                # and 再练一次 comes back to the 跟读 tab
                go(pg, f'#/m/{PID}/listen/shadow'); pg.wait_for_selector('#pane .hist-fold', timeout=8000)
                fold = (pg.text_content('#pane .hist-fold summary') or '').replace('\n', ' ')
                pg.click('#pane .hist-fold summary'); pg.click('#pane .hist-fold .hist-row'); pg.wait_for_selector('#histDel', timeout=8000); pg.wait_for_timeout(300)
                rec = pg.evaluate("""() => ({ blocks: [...document.querySelectorAll('#view .hist-blk h2')].map(h => h.textContent.trim()), read: document.querySelectorAll('#view .hist-read').length,
                  m: (document.querySelector('#view .hist-read .m') || {textContent: ''}).textContent, again: (document.querySelector('#view .hist-main') || {getAttribute: () => ''}).getAttribute('href'),
                  heard: (document.querySelector('#view details.hist-fold summary') || {textContent: ''}).textContent, sideways: document.documentElement.scrollWidth > innerWidth })""")
                check(dev, '跟读 → 练习记录: 之前练过 under the 跟读 tab; the record shows the sentence read, its score and words read right; what AI heard is folded; 再练一次 goes to the 跟读 tab',
                      '之前练过' in fold and '1 次' in fold and rec['blocks'] == ['这次的结果', '读过的句子'] and rec['read'] >= 1 and '读对' in rec['m'] and 'AI 听到的' in rec['heard']
                      and re.fullmatch(rf'#/m/{re.escape(PID)}/listen/shadow/original-[0-9a-f]{{64}}', rec['again']) and not rec['sideways'], (fold, rec))
                pg.click('#view .hist-main'); pg.wait_for_selector('.line.sh', timeout=8000)
                check(dev, '跟读 → 练习记录: 再练一次 opens the 跟读 tab', bool(pg.query_selector('[data-mode="shadow"][aria-selected="true"], .line.sh')), pg.evaluate('location.hash'))

            # 精听: a tap on a sentence's blank reads on from there (the user, 2026-12-01); a word is still looked up
            if size == 'phone':  # one size only: every size would cost the CI share its 15 minutes
                jt = ' '.join(['The market opens at eight in the morning.', 'My neighbour sells fresh bread near the gate.', 'She always saves two warm loaves for me.',
                               'On Sundays the queue reaches the old bridge.', 'We talk about the weather while we wait.', 'Then I walk home before the rain starts.'])
                ji = imported_step(pg, errors, 'direct', title='早市', text=jt, csrf=CFG['learners'][learner]['csrf'])
                clear_progress(pg); pg.wait_for_timeout(200)
                NOW = "(() => { const l = document.querySelector('#view .line.now'); return l ? Number(l.dataset.i) : -1; })()"
                def point(i, what):  # a spot on screen in line i: its blank (the padding beside the text) or its first word
                    pg.evaluate(f"document.querySelector('#view .line[data-i=\"{i}\"]').scrollIntoView({{block: 'center', behavior: 'instant'}})"); pg.wait_for_timeout(250)
                    return pg.evaluate("""([i, what]) => { const l = document.querySelector(`#view .line[data-i="${i}"]`);
                        if (what === 'word') { const r = l.querySelector('[data-w]').getClientRects()[0]; return [r.left + r.width / 2, r.top + r.height / 2]; }
                        const r = l.getBoundingClientRect(); return [r.right - 2, r.top + r.height / 2]; }""", [i, what])
                def state():
                    return pg.evaluate(f"() => ({{ now: {NOW}, btn: (document.getElementById('playAll') || {{}}).textContent || '', sheet: !document.getElementById('sheet').hidden }})")
                def reading(i):
                    try: pg.wait_for_function(f"{NOW} === {i} && /暂停/.test(document.getElementById('playAll').textContent)", timeout=8000)
                    except Exception: pass
                    return state()
                pg.mouse.click(*point(2, 'blank')); s1 = reading(2)
                check(dev, '精听: a tap on a sentence\'s blank, nothing playing, reads on from that sentence', s1['now'] == 2 and '暂停' in s1['btn'] and not s1['sheet'], s1)
                try: pg.wait_for_function(f"{NOW} === 3", timeout=20000)
                except Exception: pass
                s1b = state()
                check(dev, '精听: after that sentence it goes on to the next one', s1b['now'] == 3 and '暂停' in s1b['btn'], s1b)
                pg.mouse.click(*point(4, 'blank')); s2 = reading(4)
                check(dev, '精听: while it reads, a tap on another sentence\'s blank jumps there and goes on', s2['now'] == 4 and '暂停' in s2['btn'], s2)
                pg.click('#playAll'); pg.wait_for_timeout(250)
                pg.mouse.click(*point(1, 'blank')); s3 = reading(1)
                check(dev, '精听: paused, a tap on a sentence\'s blank reads on from there', s3['now'] == 1 and '暂停' in s3['btn'], s3)
                xy = point(3, 'word'); at = pg.evaluate(NOW); pg.mouse.click(*xy)
                pg.wait_for_selector('#sheet:not([hidden])', timeout=5000); pg.wait_for_timeout(300); s4 = state()
                check(dev, '精听: a tap on a word looks it up and the reading waits where it was, no jump', s4['sheet'] and s4['now'] != 3 and '继续' in s4['btn'], (at, s4))
                pg.keyboard.press('Escape'); pg.wait_for_function("document.getElementById('sheet').hidden", timeout=5000); pg.wait_for_timeout(250)
                x, y = point(4, 'blank'); before = state()
                pg.mouse.move(x - 40, y); pg.mouse.down(); pg.mouse.move(x, y, steps=4); pg.mouse.up(); pg.wait_for_timeout(500); s5 = state()
                check(dev, '精听: a press that moved (scrolling) is not a tap', s5['now'] == before['now'] and s5['btn'] == before['btn'], (before, s5))
                pg.evaluate("getSelection().removeAllRanges()")
                pg.click('#view .line[data-i="5"] [data-say]'); pg.wait_for_timeout(500); s6 = state()
                check(dev, '精听: the speaker still says that one sentence, not the whole text', '暂停' not in s6['btn'], s6)
                pg.click('.mini-player #blind'); pg.wait_for_timeout(200)
                pg.mouse.click(*point(3, 'word')); s7 = reading(3)
                check(dev, '精听 盲听: a tap anywhere on a hidden sentence reads from it, no lookup', s7['now'] == 3 and not s7['sheet'], s7)
                pg.click('.mini-player #playAll'); pg.wait_for_timeout(200); pg.click('.mini-player .close'); pg.wait_for_timeout(200)
                pg.click('.mini-player #blind'); pg.wait_for_timeout(200)  # the text shown again
                pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet [data-rep="0"]', timeout=4000); pg.click('#sheet [data-rep="0"]'); pg.click('#psDone'); pg.wait_for_timeout(300)
                pg.mouse.click(*point(1, 'blank')); l1 = reading(1); pg.wait_for_timeout(4500); l2 = state()
                pg.mouse.click(*point(4, 'blank')); l3 = reading(4)
                check(dev, '精听 单句循环: a tap loops that sentence, another tap moves the loop there', l1['now'] == 1 and l2['now'] == 1 and l3['now'] == 4 and '暂停' in l3['btn'], (l1, l2, l3))
                pg.click('.mini-player .close'); pg.wait_for_timeout(200)
                pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet [data-rep="1"]', timeout=4000); pg.click('#sheet [data-rep="1"]'); pg.click('#psDone'); pg.wait_for_timeout(300)
                pg.evaluate("getSelection().removeAllRanges()")
                # the bar's second row (the user, 2026-12-01): 上一句, 下一句, 单句循环, the progress line dragged
                pg.mouse.click(*point(2, 'blank')); reading(2)
                pg.click('#mpNext'); b1 = reading(3); pg.wait_for_timeout(200); pg.click('#mpPrev'); b2 = reading(2)
                check(dev, '精听 bar: 下一句 and 上一句 move one sentence and read on', b1['now'] == 3 and b2['now'] == 2 and '暂停' in b2['btn'], (b1, b2))
                pg.click('#mpLoop'); pg.wait_for_timeout(4000); b3 = state()
                kept = pg.evaluate("[document.getElementById('mpLoop').getAttribute('aria-pressed'), (JSON.parse(localStorage.getItem('flow-next-loop') || '{}')).rep || 1, !document.querySelector('.mp-top .one').hidden]")
                check(dev, '精听 bar: 单句循环 repeats the sentence, says so, and leaves 播放设置 as it was', b3['now'] == 2 and kept == ['true', 1, True] and '暂停' in b3['btn'], (b3, kept))
                pg.click('#mpLoop'); pg.wait_for_function(f"{NOW} >= 3", timeout=20000)
                check(dev, '精听 bar: pressed again, it goes on to the next sentence', pg.get_attribute('#mpLoop', 'aria-pressed') == 'false', state())
                pg.evaluate("() => { const r = document.querySelector('.mp-seek'); r.value = '5'; r.dispatchEvent(new Event('input')); r.dispatchEvent(new Event('change')); }")
                b4 = reading(5)
                check(dev, '精听 bar: the progress line dragged to a sentence reads from it', b4['now'] == 5 and '暂停' in b4['btn'], b4)
                pg.click('.mini-player .close'); pg.wait_for_timeout(250)
                idle = pg.evaluate("[document.querySelector('.mp-top .pos').textContent, !!document.querySelector('.mini-player.idle #mpPrev'), document.querySelector('.mp-seek').value]")
                check(dev, '精听 bar: closed, the same buttons, 「从第 N 句继续」 and the line at that place', idle[0].startswith('从第 ') and idle[1] and idle[2] == '5', idle)
                clear_progress(pg)
                lay('精听 点空白处')
                # 语速 while the AI voice reads: the sentence being read takes it at once; 听写's 慢速 is slow there too
                clear_progress(pg)
                pg.evaluate("(() => { window.__rates = []; const p = HTMLMediaElement.prototype.play; if (p.__spy) return; const f = function () { const a = this; setTimeout(() => { if (a.duration > 0.5) window.__rates.push(a.playbackRate); }, 150); return p.apply(this, arguments); }; f.__spy = 1; HTMLMediaElement.prototype.play = f; })()")
                pg.click('#playAll'); reading(0); pg.wait_for_timeout(500)
                pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet [data-rate="0.75"]', timeout=4000); pg.evaluate('window.__rates = []'); pg.click('#sheet [data-rate="0.75"]'); pg.wait_for_timeout(900)
                r1 = pg.evaluate('window.__rates'); pg.click('#sheet [data-rate="1"]'); pg.click('#psDone'); pg.wait_for_timeout(300)
                check(dev, '精听: 语速 changed while the AI voice reads counts for the sentence being read', 0.75 in r1, r1)
                pg.click('.mini-player .close'); pg.wait_for_timeout(200)
                pg.click('[data-mode="dictate"]'); pg.wait_for_selector('#dSlow', timeout=4000); pg.evaluate('window.__rates = []'); pg.click('#dSlow'); pg.wait_for_timeout(1500)
                r2 = pg.evaluate('window.__rates')
                check(dev, '听写 慢速 without a recording plays at 0.75×', r2 and set(r2) == {0.75}, r2)
                pg.click('[data-mode="listen"]'); pg.wait_for_selector('#playAll', timeout=4000); clear_progress(pg)
                # 单句循环 on a recording: the lock screen's 上一句 / 下一句 stay, and move the text
                go(pg, f'#/m/{PID}/listen'); pg.wait_for_selector('#mpLoop', timeout=5000); clear_progress(pg)
                pg.evaluate("(() => { window.__ms = {}; const set = navigator.mediaSession.setActionHandler.bind(navigator.mediaSession); navigator.mediaSession.setActionHandler = (k, f) => { window.__ms[k] = f; try { set(k, f); } catch (e) {} }; })()")
                if pg.evaluate(f"fetch('/audio/us-f/{PID}.json').then(r => r.ok)"):
                    pg.click('#mpLoop'); pg.click('#playAll'); pg.wait_for_timeout(1500)
                    has = pg.evaluate("[!!window.__ms.previoustrack, !!window.__ms.nexttrack]")
                    pg.evaluate("() => window.__ms.nexttrack && window.__ms.nexttrack()"); pg.wait_for_timeout(800); at = pg.evaluate(NOW)
                    check(dev, '单句循环: the lock screen keeps 上一句 / 下一句, and 下一句 moves on', has == [True, True] and at == 1, (has, at))
                    pg.click('.mini-player .close'); pg.click('#mpLoop'); clear_progress(pg)
                # 继续 right after a word was looked up: the word stops, one sound at a time, and the bar says it is reading
                go(pg, f"#/m/{ji['id']}/listen"); pg.wait_for_selector('#playAll', timeout=5000); clear_progress(pg)
                pg.evaluate("(() => { window.__au2 = []; const p = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = function () { if (!window.__au2.includes(this)) window.__au2.push(this); return p.apply(this, arguments); }; })()")
                pg.click('#playAll'); reading(0); pg.wait_for_timeout(600); pg.click('#view .line[data-i="2"] [data-w]'); pg.wait_for_timeout(700)
                pg.keyboard.press('Escape'); pg.wait_for_function("document.getElementById('sheet').hidden", timeout=4000); pg.click('#playAll'); pg.wait_for_timeout(900)
                one = pg.evaluate("({ playing: window.__au2.filter(a => !a.paused && a.duration > 0.5).length, btn: document.getElementById('playAll').textContent })")
                check(dev, '继续 after a look-up: one sound only, the button says 暂停', one['playing'] <= 1 and '暂停' in one['btn'], one)
                pg.click('.mini-player .close'); clear_progress(pg)
                # a sentence's speaker with 每句 3 遍: the two rows stay, the big button stops
                go(pg, f"#/m/{ji['id']}/listen"); pg.wait_for_selector('#mpLoop', timeout=5000)
                pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet [data-rep="3"]', timeout=4000); pg.click('#sheet [data-rep="3"]'); pg.click('#psDone'); pg.wait_for_timeout(300)
                pg.click('#view .line[data-i="2"] [data-say]'); pg.wait_for_timeout(700)
                rb = pg.evaluate("({ two: !!document.querySelector('.mini-player.two'), lbl: (document.querySelector('.mini-player .lbl') || {}).textContent, main: (document.getElementById('playAll') || {}).textContent, steps: !!document.querySelector('.mini-player #mpNext') })")
                check(dev, '复读 one sentence: the bar keeps its two rows, says 「复读第 3 句」, the big button is 停止', rb['two'] and rb['steps'] and rb['lbl'] == '复读第 3 句' and rb['main'].strip() == '停止', rb)
                pg.click('#playAll'); pg.wait_for_timeout(400)
                check(dev, '停止 ends the repeat and the bar is idle again', pg.evaluate("!!document.querySelector('.mini-player.idle')"), pg.evaluate(NOW))
                pg.click('.mini-player .speed-set'); pg.wait_for_selector('#sheet [data-rep="1"]', timeout=4000); pg.click('#sheet [data-rep="1"]'); pg.click('#psDone'); pg.wait_for_timeout(300)
                go(pg, '#/')
                pg.evaluate('performance.clearResourceTimings(); window.__speaks = []')  # the checks below look for their own audio

            if size == 'phone':  # 伴读 of an imported article: the server voice, sentence by sentence, its files its owner's only
                text = ' '.join(['The library opens early on weekdays.', 'Students meet there before their first class.', 'Some of them read quietly in the corner.',
                                 'Others work on group projects at the long tables.', 'By noon most seats are taken.', 'In the evening it is quiet again.'])
                imp = imported_step(pg, errors, 'read', title='图书馆的一天', text=text, csrf=CFG['learners'][learner]['csrf'])
                pg.wait_for_timeout(300)
                pg.click('#readAlong'); pg.wait_for_selector('#reader .sent.now', timeout=5000)
                pg.wait_for_function("performance.getEntriesByType('resource').some(e => e.name.includes('/audio/own/'))", timeout=8000)
                got = pg.evaluate("""() => { const r = performance.getEntriesByType('resource').map(e => e.name);
                    return {have: r.some(n => n.includes('/api/next/tts/have')), own: r.filter(n => n.includes('/audio/own/')).map(n => n.split(location.host)[1]),
                            first: (document.querySelector('#reader .sent.now') || {}).dataset.si}; }""")
                check(dev, '伴读 of an import: read by the server voice from the learner\'s own files, the sentence lit',
                      got['have'] and got['own'] and got['own'][0].startswith('/audio/own/us-f/') and got['first'] == '0',
                      {'have': bool(got['have']), 'files': len(got['own']), 'first': got['first'] == '0'})
                marks = pg.evaluate("() => [!!document.querySelector('#view .read-ai.ai-voice-note'), !!document.querySelector('.mini-player:not([hidden]) .ai-voice-note'), (document.querySelector('.mini-player .lbl') || {}).textContent]")
                check(dev, '伴读: no AI marks under the button or in the mini player (marks off), the label just 第 N / M 句',
                      not marks[0] and not marks[1] and (marks[2] or '').startswith('第 ') and '伴读' not in (marks[2] or ''), marks)
                pg.click('#readAlong')
                other = browser.new_context(); op = other.new_page()
                st = op.goto(BASE + got['own'][0]).status if got['own'] else 0
                other.close()
                check(dev, '伴读 of an import: someone else (signed out) cannot fetch its voice', st == 404, st)

                # 自然分段 (2026-11-28): a paste with a blank line and a list is shown in its paragraphs and lines, the
                # sentences as they were (✦ on each)
                para_text = ('Packing for a Long Trip\n\nMost people pack far more than they need. A good rule is to lay everything out on the bed '
                             'and then put half of it back.\n\nBefore you close the case:\n- Check your passport.\n- Charge your phone.\n- Pack a light jacket.')
                pimp = pg.evaluate("([t, csrf]) => fetch('/api/next/import', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, "
                                   "body: JSON.stringify({title: '分段', text: t})}).then(r => r.json())", [para_text, CFG['learners'][learner]['csrf']])
                go(pg, f"#/m/{pimp['id']}/read"); pg.wait_for_selector('#reader .sent')
                shape = pg.evaluate("() => [document.querySelectorAll('#reader .sent').length, document.querySelectorAll('#reader .sent.para').length, "
                                  "document.querySelectorAll('#reader .sent.turn:not(.para)').length, document.querySelectorAll('#reader [data-ex]').length]")
                check(dev, '读 of a pasted text: its 2 paragraphs after the heading spaced apart, the list items on lines, ✦ on every sentence', shape == [7, 2, 3, 7], shape)  # not lay: the layout check above

                # 自动分段 (the owner, 2026-12-01): a paste in one block is shown in paragraphs (However / In addition /
                # In conclusion: tests/test_auto_paras.py), 「按原文显示」 puts it back in one block and is remembered
                block = ('Many students wonder whether they should take a gap year before university. There are good reasons on both sides. '
                         'A year away from study can help young people grow up. They learn to manage money and look after themselves. '
                         'However, a gap year can also be expensive. Not every family can afford to let a child travel for twelve months. '
                         'Some students also find it hard to return to study after a long break. In addition, friends move on to university '
                         'without them. This can feel lonely. In conclusion, a gap year is a good choice for some students but not for everyone.')
                bimp = pg.evaluate("([t, csrf]) => fetch('/api/next/import', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, "
                                   "body: JSON.stringify({title: '自动分段', text: t})}).then(r => r.json())", [block, CFG['learners'][learner]['csrf']])
                go(pg, f"#/m/{bimp['id']}/read"); pg.wait_for_selector('#reader .sent')
                count = "() => [document.querySelectorAll('#reader .sent').length, document.querySelectorAll('#reader .sent.para').length, document.querySelectorAll('#reader [data-ex]').length, (document.querySelector('[data-paras]') || {}).textContent || '']"
                auto = pg.evaluate(count)
                check(dev, '读 of a pasted block: 自动分段 into 4 paragraphs, 10 sentences with ✦ each, 「按原文显示」 offered', auto == [10, 3, 10, '按原文显示'], auto)
                pg.click('[data-paras]'); pg.wait_for_timeout(300)
                one = pg.evaluate(count)
                pg.reload(); pg.wait_for_selector('#reader .sent'); pg.wait_for_timeout(300)
                kept = pg.evaluate(count)
                check(dev, '「按原文显示」: one block, the same sentences, and still so after a reload', one == kept == [10, 0, 10, '自动分段'], [one, kept])
                pg.click('[data-paras]'); pg.wait_for_timeout(300)
                check(dev, '「自动分段」 again: the paragraphs back', pg.evaluate(count) == auto, pg.evaluate(count))

                # 听 of the same import (no recording): 播放全文 in the server voice, never the browser's (the owner's bug,
                # 2026-11-25: the browser voice, a robot to them, whenever the sentence had not been made before); the
                # sentences 伴读 made are the same files (one address book); 暂停 / 继续 goes on in the same sentence, not
                # from the top; leaving and coming back offers 「从第 N 句继续」 and 从头开始
                pg.evaluate("window.__speaks = []")
                imported_step(pg, errors, 'after-read', previous=imp)
                asked = []
                def on_req(q):
                    if q.url.endswith('/api/next/tts') and q.method == 'POST':
                        asked.append((q.post_data_json or {}).get('text') == 'The library opens early on weekdays.')
                try:
                    pg.on('request', on_req)
                    pg.click('#playAll')
                    now = "(() => { const l = document.querySelector('#view .line.now'); return l ? Number(l.dataset.i) : -1; })()"
                    pg.wait_for_function(f"{now} >= 1", timeout=20000)
                    got = pg.evaluate(f"() => ({{ speaks: window.__speaks.length, paused: document.querySelector('#playAll').textContent.includes('暂停'), now: {now} }})")
                    check(dev, '听 without a recording: 播放全文 is the server voice sentence by sentence, the browser voice never asked',
                          not got['speaks'] and got['paused'] and got['now'] >= 1, got)
                finally:
                    _listen_cleanup(pg.remove_listener, 'request', on_req)
                check(dev, '听 and 读 share one address book: the sentence 伴读 made is not asked for again',
                      not any(asked), {'requests': len(asked), 'repeated': any(asked)})
                pg.click('#playAll'); pg.wait_for_timeout(300)
                k = pg.evaluate(now)
                paused = pg.evaluate("({ btn: document.querySelector('#playAll').textContent, mini: (document.querySelector('.mini-player .lbl') || {}).textContent, ms: navigator.mediaSession.playbackState })")
                pg.wait_for_timeout(1500)
                check(dev, '暂停: the button says 继续, the mini player 已暂停, the lock screen paused, and the reading waits',
                      '继续' in paused['btn'] and paused['mini'] == '已暂停' and paused['ms'] == 'paused' and pg.evaluate(now) == k, (paused, k, pg.evaluate(now)))
                pg.click('#playAll'); pg.wait_for_timeout(400)
                check(dev, '继续 goes on in the sentence it stopped in, not from the first', pg.evaluate(now) >= k >= 1 and '暂停' in pg.text_content('#playAll'), (k, pg.evaluate(now)))
                pg.click('.mini-player .toggle'); pg.wait_for_timeout(200)  # the mini player's 暂停 too
                k = pg.evaluate(now)
                go(pg, '#/')
                kept = pg.evaluate(f"k => JSON.parse(localStorage.getItem({PROGRESS_STORE}) || '{{}}')[k]?.i", 'listen:' + imp['id'])
                check(dev, 'leaving the page keeps where 听 was, on this phone, under 听 (读 keeps its own)', kept == k, (k, kept))
                go(pg, f"#/m/{imp['id']}/listen"); pg.wait_for_selector('#playAll')
                back = pg.evaluate("({ btn: document.querySelector('#playAll').textContent, mini: !!document.querySelector('.mini-player:not([hidden]):not(.idle)') })")
                pg.click('.mini-player .speed-set'); pg.wait_for_selector('#psDone', timeout=4000)
                back['restart'] = pg.evaluate("(b => !!b && !b.hidden)(document.getElementById('playRestart'))"); pg.click('#psDone'); pg.wait_for_timeout(250)
                check(dev, 'back on the page: 「从第 N 句继续」 where it was left, 从头开始 in 播放设置, nothing playing',
                      back['btn'].strip() == f'从第 {k + 1} 句继续' and back['restart'] and not back['mini'], (k, back))
                lay('听 从第 N 句继续')
                pg.click('#playAll'); pg.wait_for_function(f"{now} >= 0", timeout=10000)
                check(dev, '从第 N 句继续 starts there', pg.evaluate(now) == k, (k, pg.evaluate(now)))
                # the mini player fits its words: the label whole, 暂停 on one line, at 390 and 360 px (it was half the screen
                # wide, 「第 4 / 1…」 and 暂停 one character per line: 语流 20's iPhone screenshot)
                fits = []
                for w in (390, 360):
                    pg.set_viewport_size({'width': w, 'height': 780}); pg.wait_for_timeout(150)
                    fits.append(pg.evaluate("""() => { const m = document.querySelector('.mini-player'), l = m.querySelector('.lbl'), t = m.querySelector('.toggle'), x = m.querySelector('.close');
                        const one = el => { const r = el.getBoundingClientRect(); return r.height <= 48; };
                        const sp = m.querySelector('.speed-set');
                        return { w: innerWidth, label: l.textContent, whole: l.scrollWidth <= l.clientWidth + 1, toggle: one(t), close: one(x), mark: !!m.querySelector('.ai-voice-note:not([hidden])'),
                                 speed: !!sp && getComputedStyle(sp).display !== 'none' && one(sp), twoRows: m.getBoundingClientRect().height < 150,
                                 steps: ['#mpPrev', '#mpNext', '#mpLoop', '#blind', '.mp-seek'].every(q => { const r = (m.querySelector(q) || {getBoundingClientRect: () => ({width: 0})}).getBoundingClientRect(); return r.width >= 44 && r.right <= innerWidth; }),
                                 tip: document.querySelectorAll('#view .ai-voice-note').length,
                                 inside: m.getBoundingClientRect().left >= 0 && m.getBoundingClientRect().right <= innerWidth }; }"""))
                pg.set_viewport_size(opts['viewport']); pg.wait_for_timeout(150)
                check(dev, '精听 bar fits (390 and 360 px): two rows, the label whole, 1×, 上一句, play, 下一句, 单句循环, 👁, the progress line and ✕ inside the screen',
                      all(f['whole'] and f['close'] and f['speed'] and f['twoRows'] and f['steps'] and f['inside'] for f in fits), fits)
                check(dev, 'the bar says 「第 N / M 句」 at 390 and 360 px', all(re.fullmatch(r'第 \d+ / \d+ 句', f['label']) for f in fits), fits)
                check(dev, '听: no 「AI 合成」 in the bar or on the page (marks off)', all(f['tip'] == 0 and not f['mark'] for f in fits), fits)
                pg.click('.mini-player .close'); pg.wait_for_timeout(200)
                pg.click('.mini-player .speed-set'); pg.wait_for_selector('#playRestart:not([hidden])', timeout=4000)
                pg.click('#playRestart'); pg.wait_for_function(f"{now} >= 0", timeout=10000)
                check(dev, '从头开始 starts at the first sentence', pg.evaluate(now) == 0, pg.evaluate(now))
                pg.click('.mini-player .close'); pg.wait_for_timeout(200)
                spoken = pg.evaluate('window.__speaks.length')
                check(dev, 'no browser voice anywhere in this', not spoken, spoken)
                # the server out of reach (offline): a sentence heard before plays from the address kept on this phone, not the
                # browser voice; one it cannot make: the browser voice for that sentence, and the reason said, on the page too
                p4 = ctx.new_page(); p4.on('pageerror', lambda e: errors.append(1))
                p4.route('**/api/next/tts', lambda r: r.abort()); p4.route('**/api/next/tts/have', lambda r: r.abort())
                p4.goto(BASE + f"/#/m/{imp['id']}/listen", wait_until='networkidle'); settle(p4)
                p4.click('[data-mode="listen"]'); p4.wait_for_selector('#playAll'); p4.evaluate("window.__speaks = []")
                p4.click('#playAll'); p4.wait_for_function(f"{now} >= 0", timeout=10000); p4.wait_for_timeout(1200)
                off = p4.evaluate(f"({{ speaks: window.__speaks.length, now: {now}, prep: !!document.querySelector('#lsPrep').textContent }})")
                check(dev, 'offline: a sentence heard before plays from the address kept on the phone (no browser voice)', not off['speaks'] and not off['prep'], off)
                p4.click('.mini-player .close'); p4.wait_for_timeout(200)
                p4.unroute('**/api/next/tts'); p4.unroute('**/api/next/tts/have')
                p4.route('**/api/next/tts', lambda r: r.fulfill(status=502, json={'error': 'AI 朗读暂时没有生成出来', 'code': 'gateway'}))
                p4.route('**/api/next/tts/have', lambda r: r.fulfill(json={'urls': [None] * 6}))
                p4.evaluate("localStorage.removeItem('flow-sv-urls')"); clear_progress(p4); p4.reload(wait_until='networkidle'); settle(p4)
                p4.click('[data-mode="listen"]'); p4.wait_for_selector('#playAll'); p4.evaluate("window.__speaks = []")
                p4.click('#playAll'); p4.wait_for_function("window.__speaks.length > 0", timeout=25000)
                fail = p4.evaluate("({ speaks: window.__speaks.slice(0, 1), prep: document.querySelector('#lsPrep').textContent, toast: document.getElementById('toast').textContent })")
                matches = {'first': fail['speaks'] == ['The library opens early on weekdays.'],
                           'prep': '没有生成出来' in fail['prep'], 'toast': '没有生成出来' in fail['toast']}
                check(dev, 'a sentence the server cannot make: the browser voice reads it, and the page says why',
                      all(matches.values()), matches)
                p4.close()

            if size == 'phone':  # 留学: today's speaking step is the next 雅思口语 Part 1 topic, and it opens that topic
                # its own learner: by now the device learners have set radar goals and spoken, which changes today's steps
                me = CFG['learners']['abroad']
                c2 = browser.new_context(**opts, locale='zh-CN', bypass_csp=True)
                c2.add_cookies([{'name': 'flow_session', 'value': me['token'], 'url': BASE}])
                p2 = c2.new_page(); p2.goto(BASE + '/', wait_until='networkidle'); settle(p2)
                st = p2.evaluate("([csrf]) => fetch('/api/next/profile', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, "
                                 "body: JSON.stringify({level: 'B1', goal: 'abroad', themes: ['campus'], minutes: 20})}).then(r => r.status)", [me['csrf']])
                p2.goto(BASE + '/#/', wait_until='networkidle'); settle(p2); p2.wait_for_timeout(500)
                step = p2.evaluate("() => { const a = [...document.querySelectorAll('#view a[href^=\"#/speak/ielts/p1-\"]')][0]; return a ? [a.getAttribute('href'), a.textContent.replace(/\\s+/g, ' ')] : null; }")
                check(dev, '留学: 今日 speaks 雅思 Part 1, the next topic', st == 200 and step and step[0] == '#/speak/ielts/p1-study-work' and '雅思 Part 1 · 学习还是工作' in step[1], (st, step))
                if step:  # at 20 minutes a day the speaking step is under 还有时间的话 (r28 time budget): open it first
                    p2.evaluate("h => { const a = document.querySelector(`#view a[href=\"${h}\"]`), d = a && a.closest('details'); if (d) d.open = true; }", step[0])
                    p2.click(f'#view a[href="{step[0]}"]'); settle(p2)
                    check(dev, '留学: the step opens that Part 1 topic', p2.evaluate('location.hash') == step[0] and bool(p2.query_selector('#ieStart')), p2.evaluate('location.hash'))
                c2.close()

            # 口语路线: the 雅思口语 entry is on the first screen; the list says the bands are estimates
            go(pg, '#/speak')
            e = pg.evaluate("() => { const a = document.querySelector('#view .ielts-entry'); const r = a && a.getBoundingClientRect(); return a ? [a.getAttribute('href'), Math.round(r.bottom), innerHeight] : null; }")
            check(dev, '口语路线: 雅思口语 entry', e and e[0] == '#/speak/ielts' and (e[1] <= e[2] or size == 'phone-land'), e)
            pg.click('#view .ielts-entry'); settle(pg)
            li = pg.evaluate("() => ({rows: document.querySelectorAll('#view .plist .nrow').length, note: (document.querySelector('#view .ielts-note') || {}).textContent || ''})")
            check(dev, '雅思口语: the Part 1 topics and cue cards of the bank, an honest note', li['rows'] >= 16 and '不是官方成绩' in li['note'] and '不是真题' in li['note'], li)
            lay('雅思口语 list'); shot('ielts')

            # Part 1: four questions, typed; each answer has a folded 「这句可以更好」; then the four criteria
            go(pg, '#/speak/ielts/p1-mornings'); pg.click('#ieStart'); pg.wait_for_selector('#ieText')
            for k in range(4):
                pg.fill('#ieText', 'I am more of a morning person, because I feel more fresh in the morning.')
                if k == 0:
                    pg.press('#ieText', 'Enter')
                else:
                    pg.click('#ieSend')
                pg.wait_for_function(f"document.querySelectorAll('#chat .msg.me').length >= {k + 1} && !document.querySelector('#chat .dlg-wait .spin')", timeout=8000)
                if k == 0:
                    q = pg.evaluate("() => [document.querySelectorAll('#chat .msg.ai').length, !!document.querySelector('#chat .msg.me details.better'), document.querySelector('#ieQn').textContent]")
                    check(dev, 'Part 1: the examiner asks the next question; a better way to say it is folded', q[0] == 2 and q[1] and '第 2 / 4 题' in q[2], q)
                    em = pg.evaluate("(document.querySelector('#view .ai-partner') || {textContent: ''}).textContent")
                    check(dev, 'Part 1: no 「对面是 AI」 line on the first screen (marks off)', em == '', em)
                    pg.click('#chat .msg.me details.better summary'); lay('Part 1 chat'); shot('ielts-p1-chat')
            pg.wait_for_selector('#ieOut .ielts-fb', timeout=10000); pg.wait_for_timeout(400)
            f = pg.evaluate("""() => { const o = document.querySelector('#ieOut'); return {overall: o.querySelector('.ielts-overall b').textContent, crit: [...o.querySelectorAll('.crit .nm')].map(x => x.textContent),
                note: o.querySelector('.ielts-note').textContent, bands: [...o.querySelectorAll('.crit .lv')].map(x => x.textContent), model: !!o.querySelector('#ieModel'), fix: !!o.querySelector('.change'), input: !document.querySelector('#ieIn').hidden}; }""")
            check(dev, 'Part 1 feedback: the estimate as a range, and the four criteria', f['overall'] == 'AI 估计 5.5–6.0' and f['crit'] == ['流利与连贯', '词汇', '语法', '发音'] and f['bands'][:3] == ['5.5–6.0', '6.0–6.5', '5.0–5.5'], f)
            check(dev, 'Part 1 feedback: says it is an estimate, has a model answer and the fixes', '不是官方成绩' in f['note'] and f['model'] and f['fix'] and not f['input'], f)
            check(dev, 'Part 1: typed only, so 发音 is not judged', f['bands'][3] == '—', f['bands'])
            lay('Part 1 feedback'); pg.evaluate("document.querySelector('#ieOut').scrollIntoView()"); shot('ielts-p1-feedback')

            # Part 2: 开始准备 -> the one-minute clock and notes -> 提前开始说 -> recording -> 说完了 -> feedback
            go(pg, '#/speak/ielts/p2-skill')
            cue = pg.evaluate("() => { const c = document.querySelector('#cue'); return c && [c.querySelectorAll('li').length, c.textContent.includes('You should say')]; }")
            check(dev, 'Part 2: the cue card with three points and the last one', cue == [3, True], cue)
            pg.click('#p2Start'); pg.wait_for_selector('.p2-clock.prep', timeout=5000); pg.wait_for_timeout(1200)
            t = pg.text_content('#p2T')
            check(dev, 'Part 2: one minute to prepare, counting down', t in ('0:59', '0:58'), t)
            pg.fill('#p2Notes', 'cooking · grandma · one year · saves money'); lay('Part 2 preparing'); shot('ielts-p2-prep')
            pg.click('#p2Go'); pg.wait_for_selector('.p2-clock.talk', timeout=3000)
            check(dev, 'Part 2: recording starts with a two-minute clock and the notes kept', pg.text_content('#p2T') in ('2:00', '1:59') and 'grandma' in (pg.text_content('.p2-kept') or ''))
            pg.wait_for_timeout(5600); lay('Part 2 recording'); shot('ielts-p2-talk'); pg.click('#p2Done')
            pg.wait_for_selector('#ieOut .ielts-fb', timeout=15000); pg.wait_for_timeout(400)
            check(dev, 'Part 2: the microphone is let go when the talk ends', pg.evaluate(mic_free), pg.evaluate('window.__mics.length'))
            check(dev, 'Part 2: the audio session is back to playback for the feedback', pg.evaluate('navigator.audioSession.type') == 'playback')
            f = pg.evaluate("""() => { const o = document.querySelector('#ieOut'); return {overall: o.querySelector('.ielts-overall b').textContent, p: [...o.querySelectorAll('.crit .lv')].map(x => x.textContent)[3],
                said: (o.querySelector('details summary') || {}).textContent || '', cov: o.querySelectorAll('.ok-mark, .bad-mark').length}; }""")
            check(dev, 'Part 2 feedback: spoken, so 发音 is judged (a word, no band); what was said, with its length', f['overall'] == 'AI 估计 5.5–6.0' and f['p'] == '一般' and 'AI 转写' in f['said'] and '0:0' in f['said'], f)
            lay('Part 2 feedback'); pg.evaluate("document.querySelector('#ieOut').scrollIntoView()"); shot('ielts-p2-feedback')
            # 查词 1.1 (tapToLookup): the model answer's words tap, the Chinese explanations stay whole, one line says so
            tp = pg.evaluate("""() => { const o = document.querySelector('#ieOut'); return {note: !!o.querySelector('.tap-note'), model: o.querySelectorAll('.ielts-model .wt').length,
                said: o.querySelectorAll('.fold p.text .wt').length, ex: o.querySelectorAll('[data-ex] .wt').length}; }""")
            check(dev, '雅思 feedback: the model answer and what was said tap like a text (查词), explanations stay whole', tp['note'] and tp['model'] > 5 and tp['said'] > 5 and tp['ex'] == 0, tp)
            pg.click('#ieOut .ielts-model .wt >> nth=2'); pg.wait_for_selector('#sheetCard .word', timeout=5000)
            check(dev, '雅思 feedback: a tapped word opens its card', bool(pg.text_content('#sheetCard .word')))
            pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
            if size == 'desktop':  # no microphone: typed answer, 发音 not judged
                go(pg, '#/speak/ielts/p2-place'); pg.click('#p2Type')
                pg.fill('#p2Txt', ' '.join(['I often go to the small park near my flat after work because it is quiet and green.'] * 2)); pg.click('#p2Send')
                pg.wait_for_selector('#ieOut .ielts-fb', timeout=10000)
                check(dev, 'Part 2 typed: feedback without 发音', '不评发音' in pg.text_content('#ieOut'))
            # 口语情景 r28: a scene done before comes back as round 2 with one more requirement; each answer sets the AI's pace
            me3 = CFG['learners']['rounds']
            c3 = browser.new_context(**opts, locale='zh-CN', bypass_csp=True)
            c3.add_cookies([{'name': 'flow_session', 'value': me3['token'], 'url': BASE}])
            p3 = c3.new_page(); p3.on('pageerror', lambda e: errors.append(1))
            waits = []; p3.on('request', lambda r: waits.append(r.post_data) if r.url.endswith('/api/next/speakwait') else None)
            p3.goto(BASE + '/#/speak', wait_until='networkidle'); settle(p3)
            row = p3.evaluate("() => { const a = document.querySelector('#view a.nrow[href=\"#/speak/cafe-order\"]'); return a ? a.textContent.replace(/\\s+/g, ' ') : ''; }")
            check(dev, '口语情景: a scene done once says so on the route', '练过 1 轮' in row, row)
            p3.goto(BASE + '/#/speak/cafe-order', wait_until='networkidle'); settle(p3)
            hd = p3.evaluate("() => [document.querySelector('#view .kicker').textContent, (document.querySelector('#view .round-extra') || {}).textContent || '']")
            check(dev, '口语情景: round 2 shows the round and its extra requirement', '第 2 轮' in hd[0] and '这一轮多一条' in hd[1], hd)
            vm = p3.evaluate("(document.querySelector('#view .ai-partner') || {textContent: ''}).textContent")
            check(dev, '口语情景: no 「对面是 AI」 line on the first screen (marks off)', vm == '', vm)
            if size == 'phone':  # B8's audit: on a small phone, Safari's toolbars showing, 「开始对话」 sat under the tab bar
                vp = p3.viewport_size; p3.set_viewport_size({'width': 375, 'height': 553})
                go_at = p3.evaluate("() => { const b = document.getElementById('dlgStart').getBoundingClientRect(), t = document.querySelector('.tabs').getBoundingClientRect(); return [Math.round(b.top), Math.round(b.bottom), Math.round(t.top)]; }")
                check(dev, '口语情景 round 2 at 375×553: 「开始对话」 on the first screen, above the tab bar', 0 < go_at[0] and go_at[1] <= go_at[2], go_at)
                p3.set_viewport_size(vp)
            l3 = p3.evaluate(LAYOUT_JS, touch); check(dev, '口语情景 round 2: no sideways scroll', l3['overflow'] <= 1, f"{l3['overflow']}px {l3['wide']}")
            p3.click('#dlgStart'); p3.wait_for_selector('#chat .msg.ai', timeout=8000); typing(p3)
            if size == 'phone':  # the AI's line is said by the server voice (an mp3 made once and stored), not the browser voice,
                # in its role's voice: the barista is a woman, the accent is the learner's (set to uk-m for this check, then back)
                p3.wait_for_function("performance.getEntriesByType('resource').some(e => e.name.includes('/api/next/tts'))", timeout=8000)
                src = p3.evaluate("new Promise(r => setTimeout(() => r(performance.getEntriesByType('resource').filter(e => e.name.includes('/audio/tts/')).map(e => e.name.split('/audio/')[1])), 1200))")
                check(dev, '口语情景: the AI line is spoken by the server voice', bool(src) and src[0].startswith('tts/us-f/') and src[0].endswith('.mp3'), src)
                set_voice = "([v, csrf]) => fetch('/api/next/voice', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, body: JSON.stringify({voice: v})}).then(r => r.status)"
                p3.evaluate(set_voice, ['uk-m', me3['csrf']])
                rv = p3.evaluate("([csrf]) => fetch('/api/next/dialog', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, "
                                 "body: JSON.stringify({scenario: 'cafe-order', history: [], request_id: 'ui-role-voice-01'})}).then(r => r.json()).then(j => j.result.voice)", [me3['csrf']])
                p3.evaluate(set_voice, ['us-f', me3['csrf']])
                check(dev, '口语情景: the role has its own voice, in the learner\'s accent (barista: uk-f for a uk-m learner)', rv == 'uk-f', rv)
            p3.fill('#dlgText', 'yes'); p3.click('#dlgSend'); p3.wait_for_selector('#chat .msg.me .pace', timeout=8000)
            sl = p3.evaluate("() => [document.querySelector('#chat .msg.me .pace').dataset.pace, document.querySelector('#chat .msg.me .pace').textContent, (document.querySelector('#dlgHint .say-line b') || {}).textContent || '']")
            check(dev, '口语情景: a one-word answer slows the AI down, says so, and offers a sentence to use', sl[0] == 'easier' and '放慢' in sl[1] and len(sl[2].split()) >= 3, sl)
            p3.fill('#dlgText', 'I usually take the early train, so I want headphones that block the engine noise.'); p3.click('#dlgSend')
            p3.wait_for_function("document.querySelectorAll('#chat .msg.me').length >= 2 && !document.querySelector('#chat .dlg-wait .spin')", timeout=8000)
            pc = p3.evaluate("() => [...document.querySelectorAll('#chat .msg.me')].map(m => (m.querySelector('.pace') || {dataset: {}}).dataset.pace || '')")
            check(dev, '口语情景: a long, correct answer makes the AI go deeper', pc == ['easier', 'harder'], pc)
            p3.wait_for_timeout(1500)
            ww = [json.loads(x) for x in waits if x]
            if size == 'phone' and src:  # 口语提速: the same turn as a stream (heard of nothing for a typed line; sentences, an audio address, the result)
                def sse(route):
                    rq = route.request; data = rq.post_data_json or {}
                    if 'text/event-stream' not in (rq.headers.get('accept') or '') or not data.get('history') or data.get('end'):
                        route.continue_(); return
                    ev = lambda n, d: f'event: {n}\ndata: {json.dumps(d)}\n\n'
                    full = {'result': {'heard': data.get('text') or '', 'reply': 'Sure, one tea. Anything else for you?', 'voice': 'us-f', 'pace': 'same',
                            'correction': {'original': 'I want tea', 'better': 'I would like a tea', 'why': 'politer'}, 'hint': 'Say what else you want.', 'say': ''},
                            'remaining': 9, 'request_id': data.get('request_id')}
                    route.fulfill(status=200, content_type='text/event-stream', headers={'Cache-Control': 'no-cache'},
                                  body=ev('sentence', {'i': 0, 'text': 'Sure, one tea.'}) + ev('audio', {'i': 0, 'url': '/audio/' + src[0]}) +
                                       ev('sentence', {'i': 1, 'text': 'Anything else for you?'}) + ev('result', full))
                p3.route('**/api/next/dialog', sse)
                tts_asked = []; seen_req = []; p3.on('request', lambda r: (tts_asked.append(r.post_data or '') if r.url.endswith('/api/next/tts') else None, seen_req.append(r.url.split('/api/')[-1][:50]) if ('tts' in r.url or 'audio' in r.url) else None))
                n0, w0 = len(p3.query_selector_all('#chat .msg.ai')), len(waits)
                p3.fill('#dlgText', 'I want tea'); p3.click('#dlgSend')
                p3.wait_for_function(f"document.querySelectorAll('#chat .msg.ai').length > {n0} && document.querySelector('#chat .msg.ai:last-child .b') && document.querySelector('#chat .msg.ai:last-child .b').textContent.includes('Anything else')", timeout=8000)
                p3.wait_for_timeout(1200)
                st = p3.evaluate("() => { const m = [...document.querySelectorAll('#chat .msg')]; const me = m.filter(x => x.classList.contains('me')).pop(), ai = m.filter(x => x.classList.contains('ai')).pop(); return {ai: ai.querySelector('.b').textContent, fix: !!me.querySelector('.fix'), n: document.querySelectorAll('#chat .msg.ai').length, wait: !!document.querySelector('.dlg-wait .spin'), hint: document.getElementById('dlgHint').textContent}; }")
                check(dev, '口语提速: a streamed turn shows the sentences as one AI line with the correction, nothing left waiting, and the hint',
                      st['ai'] == 'Sure, one tea. Anything else for you?' and st['fix'] and st['n'] == n0 + 1 and not st['wait'] and 'Say what else' in st['hint'], st)
                new = [json.loads(x) for x in waits[w0:] if x]
                check(dev, '口语提速: its wait is recorded once, the voice began from the stream\'s address', len(new) == 1 and new[0]['voice'] == 'server' and new[0]['sound'] is not None, new)
                # a turn whose sentences came with no audio address (the server waited its few seconds): each is asked for the usual way
                def sse2(route):
                    rq = route.request; data = rq.post_data_json or {}
                    if 'text/event-stream' not in (rq.headers.get('accept') or '') or not data.get('history') or data.get('end'):
                        route.continue_(); return
                    ev = lambda n, d: f'event: {n}\ndata: {json.dumps(d)}\n\n'
                    full = {'result': {'heard': data.get('text') or '', 'reply': 'Fine, a second cup then.', 'voice': 'us-f', 'pace': 'same', 'correction': None, 'hint': '', 'say': ''},
                            'remaining': 8, 'request_id': data.get('request_id')}
                    route.fulfill(status=200, content_type='text/event-stream', body=': ping\n\n' + ev('sentence', {'i': 0, 'text': 'Fine, a second cup then.'}) + ev('result', full))
                p3.unroute('**/api/next/dialog', sse); p3.route('**/api/next/dialog', sse2)
                tts_asked.clear()
                p3.fill('#dlgText', 'One more please'); p3.click('#dlgSend')
                for _ in range(24):
                    if tts_asked: break
                    p3.wait_for_timeout(250)
                check(dev, '口语提速: a sentence that came without an audio address is asked for the usual way (the server voice, per sentence)', any('second cup' in x for x in tts_asked), {'requests': len(tts_asked)})
                p3.unroute('**/api/next/dialog', sse2)

            check(dev, '口语等待: each typed turn sends numbers only (mode, voice, ai, sound, total), nothing of what was said',
                  len(ww) >= 2 and all(set(x) == {'mode', 'voice', 'ai', 'sound', 'total'} and x['mode'] == 'typed' and x['total'] >= x['ai'] >= 0 for x in ww), ww)
            l3 = p3.evaluate(LAYOUT_JS, touch); check(dev, '口语情景 with pace notes: no sideways scroll', l3['overflow'] <= 1, f"{l3['overflow']}px {l3['wide']}")
            p3.screenshot(path=str(OUT / f'{dev}-scene-round2.png'), full_page=False)
            if size == 'desktop':  # 说完就显示进度: a slow reply shows what is happening and for how long; a failed one gives the answer back
                # the reply held back 2.2 s in the page (a blocking route handler would stall the test's own event loop)
                p3.evaluate("""() => { const f = window.fetch; window.__slow = true;
                    window.fetch = (u, o) => (window.__slow && String(u).includes('/api/next/dialog')) ? new Promise(r => setTimeout(r, 2200)).then(() => f(u, o)) : f(u, o); }""")
                p3.fill('#dlgText', 'And a small croissant, please.'); p3.click('#dlgSend')
                p3.wait_for_selector('#chat .dlg-wait', timeout=3000); p3.wait_for_timeout(1300)
                wt = p3.text_content('#chat .dlg-wait') or ''
                p3.wait_for_function("document.querySelectorAll('#chat .msg.me').length >= 3 && !document.querySelector('#chat .dlg-wait .spin')", timeout=8000)
                check(dev, '口语情景: while the reply is on its way, a line says so with the seconds, gone when it comes',
                      '对方正在回' in wt and '1 秒' in wt and not p3.query_selector('#chat .dlg-wait'), wt)
                p3.evaluate('window.__slow = false')
                p3.route('**/api/next/dialog', lambda route: route.fulfill(status=502, json={'error': 'AI 服务暂时繁忙'}))
                p3.fill('#dlgText', 'Can I pay by card?'); p3.click('#dlgSend'); p3.wait_for_timeout(800)
                check(dev, '口语情景: an answer that did not get through goes back into the box', p3.input_value('#dlgText') == 'Can I pay by card?' and not p3.query_selector('#chat .dlg-wait'))
                p3.unroute('**/api/next/dialog'); p3.fill('#dlgText', '')
            if size == 'desktop':  # the end of the round: whether the requirement was met, and how often the AI adjusted
                p3.click('#dlgEnd'); p3.wait_for_selector('#dlgOut .result', timeout=10000)
                end = p3.text_content('#dlgOut') or ''
                check(dev, '口语情景: the feedback says the requirement was met and how the AI adjusted', '这一轮的要求' in end and '做到了' in end and '放慢了 1 次' in end and '加深了 1 次' in end, end[:160])
                check(dev, '口语情景: 「放进错题本」 said once, not twice', end.count('放进错题本') <= 1, end.count('放进错题本'))
                # 改完再说一遍 (the user, 2026-12-01): under 要改的地方 a plain button; the sheet shows the corrected sentence
                # with 听示范, the record key and 听我说的 (off until something is recorded); the AI line is there; closing
                # without recording keeps nothing
                p3.wait_for_selector('#resayGo', timeout=8000)
                rs_offer = [(p3.text_content('#resayGo') or '').strip(), p3.evaluate("document.querySelectorAll('#view .btn.primary').length")]
                p3.click('#resayGo'); p3.wait_for_selector('#sheetCard #rsRec', timeout=4000); p3.wait_for_timeout(300)
                rs = p3.evaluate("""() => ({ s: document.querySelector('#sheetCard .redo-s').textContent.trim(), mine: document.getElementById('rsMine').disabled, ai: document.getElementById('rsAI').hidden,
                  note: !!document.querySelector('#sheetCard .ai-voice-note'), next: document.getElementById('rsNext').textContent.trim(),
                  rec: Math.round(document.getElementById('rsRec').getBoundingClientRect().height), sideways: document.documentElement.scrollWidth > innerWidth })""")
                p3.click('#rsNext'); p3.wait_for_timeout(700)
                kept_say = p3.evaluate("fetch('/api/next/history?kind=dialog&limit=1').then(r => r.json()).then(j => fetch('/api/next/history/redo?id=' + j.items[0].id)).then(r => r.json()).then(j => [j.say, j.items.length, j.done.length])")
                check(dev, '改完再说一遍: after a talk, a plain button 把改过的 1 句再说一遍; the sheet has the corrected sentence, 听示范, the record key, 听我说的 off until recorded, the AI voice line',
                      rs_offer[0] == '把改过的 1 句再说一遍' and 'I want to buy' in rs['s'] and rs['mine'] and rs['ai'] and not rs['note'] and rs['next'] == '说完了' and rs['rec'] >= 44 and not rs['sideways'], (rs_offer, rs))
                check(dev, '改完再说一遍: closed without a recording, nothing is kept as said again', kept_say == [True, 1, 0] and not p3.query_selector('#sheet:not([hidden]) #rsRec'), kept_say)
            # a full round (the owner, 2026-11-26: after 8 lines 「对话太长了，先结束这一轮吧」, then 结束并看反馈 went nowhere,
            # refused by the same limit): at 8 lines the box, 发送 and the mic stop, the line says so, and 结束并看反馈 gives the
            # feedback; 读后对话's 结束并总结 the same
            FULL_JS = """() => { const q = id => document.getElementById(id); return { count: (q('dlgCount') || {}).textContent || '', hint: (q('dlgHint') || {}).textContent || '',
                send: q('dlgSend').disabled, box: q('dlgText').disabled, mic: q('dlgMic').disabled, end: q('dlgEnd').disabled,
                toasts: [...document.querySelectorAll('.toast')].map(t => t.textContent).join(' ') }; }"""
            for where, start, label in ((f'#/speak/{"ask-way" if size == "phone" else "hotel-check-in"}', '口语情景', '结束并看反馈'), (f'#/m/{PID}/output/dialog', '读后对话', '结束并总结')):
                if start == '读后对话' and size != 'desktop':
                    continue
                p5 = c3.new_page(); p5.on('pageerror', lambda e: errors.append(1))
                p5.goto(BASE + '/' + where, wait_until='networkidle'); settle(p5)
                p5.click('#dlgStart'); p5.wait_for_selector('#chat .msg.ai', timeout=8000); typing(p5)
                for k in range(8):
                    p5.fill('#dlgText', f'This is my answer number {k + 1}, and I would like to say a little more.'); p5.click('#dlgSend')
                    p5.wait_for_function(f"document.querySelectorAll('#chat .msg.me').length >= {k + 1} && !document.querySelector('#chat .dlg-wait .spin') && !document.getElementById('dlgEnd').disabled", timeout=12000)
                full = p5.evaluate(FULL_JS)
                check(dev, f'{start}: 8 lines fill the round: the box, 发送 and the mic stop, 「{label}」 stays, a line says so',
                      full['send'] and full['box'] and full['mic'] and not full['end'] and '说满 8 句' in (full['count'] + full['hint']), full)
                p5.click('#dlgEnd')
                try:
                    p5.wait_for_selector('#dlgOut .result', timeout=12000)
                except Exception:  # no feedback: said as a failed check, the rest of the group goes on
                    pass
                p5.wait_for_timeout(200)
                res = p5.evaluate("() => ({ out: document.getElementById('dlgOut').textContent.slice(0, 120), toasts: [...document.querySelectorAll('.toast')].map(t => t.textContent).join(' ') })")
                check(dev, f'{start}: after 8 lines 「{label}」 gives the feedback, no 「对话太长了」',
                      res['out'].strip() and 'AI生成' not in res['out'] and '对话太长' not in res['toasts'] + full['toasts'], res)
                p5.close()
            c3.close()
            if size == 'desktop':  # 能力测评的口语题 (2026-11-25): every real recording got 「请求大小不正确」 (the route had the 20 KB limit)
                pr = ctx.new_page(); pr.on('pageerror', lambda e: errors.append(1))
                pr.goto(BASE + '/#/radar/test/speaking', wait_until='networkidle'); settle(pr); pr.wait_for_selector('#aMic', timeout=8000)
                pr.evaluate("""() => { try { localStorage.setItem('flow-mic-explained', '1'); } catch (e) {} window.__recOpts = []; const R = window.MediaRecorder;
                  window.MediaRecorder = class extends R { constructor(st, o) { super(st, o); window.__recOpts.push(o || {}); } }; }""")
                with pr.expect_response(lambda r: '/api/next/assess/speaking' in r.url, timeout=20000) as rs:
                    pr.click('#aMic'); pr.wait_for_timeout(4000); pr.click('#aMic')
                resp = rs.value; sent = len(resp.request.post_data_buffer or b'')
                check(dev, '能力测评 口语: a 4-second recording is taken, not refused for its size', resp.status == 200 and sent > 20000, (resp.status, sent, resp.text()[:100]))
                opts = pr.evaluate('window.__recOpts')
                check(dev, '能力测评 口语: the 75-second answer is recorded at 48 kb/s (an iPhone would make 1.7 MB at its own rate)', any(o.get('audioBitsPerSecond') == 48000 for o in opts), opts)
                pr.wait_for_selector('#view .ab-list', timeout=10000)
                pr.close()
            check(dev, 'no script errors', not errors, {'count': len(errors)})
            ctx.close()
        walk_check(browser)
        ielts_home_check(browser)
        slow_check(browser)
        walk_shell_check(browser)
        dictation_check(browser)
        ielts_write_check(browser)
        walk_tablet_check(browser)
        speak_bar_check(browser)
    finally:
        _listen_cleanup(browser.close)


def class_run(pw):
    """班级试用: a learner opens the teacher's link, reads what the teacher sees and not, joins and leaves again; the
    teacher's page shows the class's numbers only (no member's name), its bars, and a QR code that reads back as the link."""
    dev = 'class'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    phone = dict(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN')
    k = CFG['class']
    wide = "document.documentElement.scrollWidth <= innerWidth + 1"
    try:
        ctx = browser.new_context(**phone)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['student']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/invite/' + k['code'].lower(), wait_until='networkidle')
        pg.wait_for_selector('#clsJoin', timeout=8000)
        terms, found = pg.text_content('#sheetCard .cls-terms') or '', pg.text_content('#clsFound') or ''
        fits = pg.evaluate("() => document.getElementById('clsJoin').getBoundingClientRect().bottom <= innerHeight")
        check(dev, '加入班级: the link opens the sheet with the code filled in, says what the teacher sees and not, and finds the class',
              '老师看不到' in terms and '你的名字' in terms and k['name'] in found and fits, (found[:60], fits))
        pg.screenshot(path=str(OUT / 'class-join.png'))
        pg.click('#clsJoin'); pg.wait_for_timeout(900); settle(pg)
        pg.wait_for_function("document.getElementById('meClassV') && document.getElementById('meClassV').textContent.length > 1", timeout=6000)
        val = pg.text_content('#meClassV') or ''
        check(dev, '加入班级: after joining, 我的 → 班级 shows the class', k['name'] in val, val)
        pg.click('#meClass'); pg.wait_for_selector('#clsOut', timeout=4000); pg.click('#clsOut')
        pg.wait_for_selector('#clsOutYes', timeout=4000); pg.click('#clsOutYes'); pg.wait_for_timeout(900)
        val = pg.text_content('#meClassV') or ''
        check(dev, '退出班级: confirmed once, and 班级 says 未加入 again', val == '未加入', val)
        ctx.close()
        ctx = browser.new_context(**phone)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['teacher']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/me', wait_until='networkidle'); settle(pg)
        pg.wait_for_selector('#meTeach a[href="#/class/%d"]' % k['id'], timeout=6000)
        pg.click('#meTeach a[href="#/class/%d"]' % k['id']); pg.wait_for_selector('.cls-weeks', timeout=6000)
        heights = pg.evaluate("[...document.querySelectorAll('.cls-weeks i')].map(i => i.getBoundingClientRect().height)")
        text = pg.text_content('#view') or ''
        points = pg.evaluate("document.querySelectorAll('.cls-points li').length")
        check(dev, '老师: the summary has the bars and the grammar points, and no member\'s name', len(heights) == 4 and heights[-1] > 10 and points >= 1
              and 'ui-member' not in text and pg.evaluate(wide), (heights, points))
        check(dev, '班级本周练 off (正式版): no 本周练 on the teacher\'s page', pg.query_selector('#clsWeek') is None and pg.query_selector('[data-week-node]') is None)
        pg.click('#clsQr'); pg.wait_for_timeout(300)
        read = pg.evaluate(QR_READ, '#clsQrC')
        check(dev, '老师: the QR code reads back as the class\'s join link', read in (None, [BASE + '/#/invite/' + k['code']]),
              read if read is not None else 'no BarcodeDetector here (Linux): read on macOS')
        pg.screenshot(path=str(OUT / 'class-teacher.png'), full_page=True)
        ctx.close()
        # 班级本周练 (第一期, on as on the 内测版): the teacher picks a grammar point from the 5; a member sees it with whole-class words only
        ctx = browser.new_context(**phone)
        ctx.add_cookies([PHASE1_COOKIE, {'name': 'flow_session', 'value': CFG['learners']['teacher']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/class/%d' % k['id'], wait_until='networkidle'); pg.wait_for_selector('#clsWeek', timeout=8000)
        empty = pg.text_content('#clsWeek') or ''
        pg.click('[data-week-node]'); pg.wait_for_selector('#clsWeek .cls-week-pick', timeout=6000); settle(pg)
        picked, text = pg.text_content('#clsWeek') or '', pg.text_content('#view') or ''
        check(dev, '班级本周练: the teacher sets a grammar point from the 5 in one tap; the count never names or totals anyone',
              '挑本周练' in empty and '语法点' in picked and '练过' in picked and 'ui-member' not in text and pg.evaluate(wide)
              and '/ ' not in picked, picked[:80])
        pg.screenshot(path=str(OUT / 'class-week-teacher.png'), full_page=True)
        pg.click('#clsWeekPick'); pg.wait_for_selector('#sheetCard .cls-week-item', timeout=6000)
        n_packs = pg.evaluate("document.querySelectorAll('#sheetCard .cls-week-item').length")
        pg.click('#sheetCard [data-wt=node]'); pg.wait_for_timeout(600)
        n_nodes = pg.evaluate("document.querySelectorAll('#sheetCard .cls-week-item').length")
        check(dev, '班级本周练: the picker lists 精选 and grammar points', n_packs >= 1 and n_nodes >= 1, (n_packs, n_nodes))
        pg.screenshot(path=str(OUT / 'class-week-picker.png'))
        pg.click('#sheetCard [data-close]'); pg.wait_for_timeout(400)
        ctx.close()
        ctx = browser.new_context(**phone)
        ctx.add_cookies([PHASE1_COOKIE, {'name': 'flow_session', 'value': CFG['learners']['veteran']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/me', wait_until='networkidle'); settle(pg)
        # 让老师看到我练没练 (第一期): a member from before is asked once, neither answer chosen; 同意 with a name of their own
        pg.wait_for_selector('#sheetCard #clsShow', timeout=6000)
        pressed = pg.evaluate("[...document.querySelectorAll('#sheetCard [data-show]')].map(b => b.getAttribute('aria-pressed'))")
        pg.click('#clsShowOk'); pg.wait_for_timeout(200)
        needs = pg.text_content('#clsShowErr') or ''
        pg.fill('#sheetCard [name=alias]', '老学员'); pg.click('#sheetCard [data-show="1"]'); pg.click('#clsShowOk')
        pg.wait_for_selector('#sheetCard #clsShow', state='detached', timeout=6000)
        check(dev, '让老师看到我练没练: asked once with neither button chosen, an answer needed, then saved with the name',
              pressed == ['false', 'false'] and '同意' in needs, (pressed, needs))
        pg.goto(BASE + '/#/me', wait_until='networkidle'); settle(pg); pg.wait_for_timeout(600)
        check(dev, '让老师看到我练没练: not asked again once answered', pg.query_selector('#sheetCard #clsShow') is None)
        pg.wait_for_selector('#meClass', timeout=6000); pg.click('#meClass'); pg.wait_for_selector('#sheetCard .cls-week', timeout=6000)
        on = pg.evaluate("(document.querySelector('#clsShowSet [name=show_on]') || {}).checked")
        check(dev, '让老师看到我练没练: 我的 → 班级 has the switch, on', on is True, on)
        week = pg.text_content('#sheetCard .cls-week') or ''
        check(dev, '班级本周练: a member sees the pick, their own 还没练, and the class in words up to yesterday, no names',
              '本周练' in week and '你：还没练' in week and '只算到昨天' in week and 'ui-member' not in week, week[:120])
        pg.screenshot(path=str(OUT / 'class-week-member.png'))
        # on 练习 (今天还可以练, where 今日 sent what it no longer carries): the first row is the class's pick, to the grammar point
        pg.goto(BASE + '/#/practice', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#pSuggest .tv-row', timeout=8000)
        row = pg.evaluate("""() => { const r = document.querySelector('#pSuggest .tv-row'); return r ? { text: r.textContent, href: r.getAttribute('href'),
          n: document.querySelectorAll('[data-tap=home-class-week]').length } : null; }""")
        check(dev, '班级本周练 on 练习: the first of 今天还可以练, to the grammar point', bool(row) and '班级本周练：语法点' in row['text'] and row['href'].startswith('#/graph/') and row['n'] == 1, row)
        pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
        # 快速回想 (2e): a line above the plan when the server has questions, a sheet that asks one by one; 跳过 is sent too
        sent = []
        pg.route('**/api/next/recall', lambda route: (sent.append(route.request.post_data) or route.fulfill(status=200, content_type='application/json',
                 body=json.dumps({'ok': True, 'correct': True, 'answer': 'x'} if route.request.method == 'POST' else {'items': [{'key': 'k1', 'text': 'reliable', 'options': ['可靠的', '昂贵的', '危险的']}, {'key': 'k2', 'text': 'priority', 'options': ['优先事项', '预算', '会议']}]}))))
        # the page is on 今日 already, where going to #/ again draws nothing anew: reload, so 今日 asks for the questions
        pg.reload(wait_until='networkidle'); settle(pg); pg.wait_for_selector('#rcGo', timeout=8000)
        line = pg.text_content('.recall-line') or ''
        pg.click('#rcGo'); pg.wait_for_selector('#rcBox .rc-opt', timeout=4000)
        first = pg.text_content('#rcBox h2') or ''
        pg.click('#rcBox .rc-opt'); pg.wait_for_selector('#rcNext', timeout=4000); pg.click('#rcNext')
        pg.wait_for_selector('#rcSkip', timeout=4000); pg.click('#rcSkip'); pg.wait_for_selector('#rcBox .btn.primary[data-close]', timeout=4000)
        done = pg.text_content('#rcBox') or ''
        check(dev, '快速回想: a line above the plan, a sheet asking each word, 跳过 sent as null, the end says how many were right',
              '昨天听过的词' in line and first == 'reliable' and '2 道里答对 1 道' in done and any('"choice": null' in (s or '') or '"choice":null' in (s or '') for s in sent), (line, first, done, sent))
        pg.click('#rcBox .btn.primary[data-close]'); pg.wait_for_selector('#sheet', state='hidden', timeout=4000)
        pg.unroute('**/api/next/recall')
        pg.reload(wait_until='networkidle'); settle(pg)
        # 今天这一件 (今日 in the 内测版): a button, four steps, 在桌前 | 随身听; 随身听 makes the button 开始听, to the player; at
        # 320 wide the button is whole above the tabs
        one_js = """() => { const q = s => document.querySelector(s), b = q('#view .one-go'), r = b && b.getBoundingClientRect(), tabs = q('.tabs');
          return { btn: b ? b.textContent.trim() : '', href: b ? b.getAttribute('href') : '', on: [...document.querySelectorAll('.vt-scene button')].map(x => x.textContent + (x.getAttribute('aria-checked') === 'true' ? '*' : '')),
            steps: [...document.querySelectorAll('.one-step')].map(a => a.querySelector('.t b').textContent.trim()), hrefs: [...document.querySelectorAll('.one-step')].map(a => a.getAttribute('href')),
            onScreen: !!r && r.bottom <= (tabs ? tabs.getBoundingClientRect().top : innerHeight), gap: r && tabs ? Math.round(tabs.getBoundingClientRect().top - r.bottom) : null,
            how: !!q('.one-card .one-how .vt-scene') && (q('.one-how .k') || {}).textContent === '今天怎么学', earLine: !!q('.one-card.ear .one-ear'),
            wide: document.scrollingElement.scrollWidth - innerWidth }; }"""
        pg.wait_for_selector('#view .one-go', timeout=8000)
        if pg.query_selector('#tsClose'):
            pg.click('#tsClose')  # the one-off survey line would push anything down a small screen
        desk = pg.evaluate(one_js)
        check(dev, '今天这一件: a button and the four steps in order, 在桌前 chosen to begin with, the steps open their own pages',
              desk['steps'][1:] == ['读一篇', '听「今天这篇」', '开口说两句'] and desk['steps'][0] in ('复习到期的词', '认新词') and (desk['btn'] == '开始今天' or desk['btn'].startswith('继续：')) and desk['on'] == ['在桌前*', '随身听']
              and '#/walk' not in desk['hrefs'] and desk['href'] != '#/walk', desk)
        # the user's pick (12-09): the button at the foot of a phone's screen, just above the tabs, whatever the page's length;
        # 在桌前 | 随身听 named 今天怎么学 at the head of the steps' card (A0 12-09)
        check(dev, '今天这一件 (390): the button and its line just above the tabs on a short page, 今天怎么学 at the head of the card', desk['how'] and desk['gap'] is not None and 0 <= desk['gap'] <= 60, desk)  # its minutes line between
        for width in (390, 320):
            pg.set_viewport_size({'width': width, 'height': 844 if width == 390 else 640}); pg.wait_for_timeout(200)
            if pg.query_selector('.vt-scene [data-scene=listen].on') is None:
                pg.click('.vt-scene [data-scene=listen]'); pg.wait_for_timeout(400); settle(pg)
            ear = pg.evaluate(one_js)
            check(dev, f'今天这一件 随身听 ({width}): the button starts the player, 说两句 waits for the desk, the button whole above the tabs',
                  ear['on'] == ['在桌前', '随身听*'] and ear['btn'] == '开始听' and ear['href'] == '#/walk' and ear['steps'][-1] == '开口说两句' and ear['onScreen'] and ear['earLine'] and ear['wide'] <= 0, ear)
            pg.screenshot(path=str(OUT / f'one-{width}.png'))
        pg.set_viewport_size({'width': 1180, 'height': 820}); pg.wait_for_timeout(300); settle(pg)
        oneL = pg.evaluate("""() => { const R = s => { const e = document.querySelector(s); return e && e.getBoundingClientRect(); }, side = R('.one-side'), st = R('.one-start'), go = R('.one-go');
          return { cols: side ? Math.round(side.width) : 0, start: st ? [Math.round(st.right), Math.round(st.bottom)] : null, goHidden: !go || go.width === 0, prev: !!document.querySelector('.one-prev'),
            wide: document.scrollingElement.scrollWidth - innerWidth, h: document.scrollingElement.scrollHeight - innerHeight }; }""")
        pg.screenshot(path=str(OUT / 'one-1180.png'))
        check(dev, '今天这一件 横屏 1180: steps in a 440 column, the text for today and the button at the right, nothing sideways',
              oneL['cols'] == 440 and oneL['start'] and oneL['start'][0] > 700 and oneL['goHidden'] and oneL['prev'] and oneL['wide'] <= 0, oneL)
        # a phone held sideways (12-15): the button just above the 48px tabs, nothing of the page showing between them
        for w, h in ((844, 390), (667, 375), (480, 220)):
            pg.set_viewport_size({'width': w, 'height': h}); pg.evaluate('scrollTo(0, 0)'); pg.wait_for_timeout(300)
            side = pg.evaluate("""() => { const R = s => { const e = document.querySelector(s), r = e && e.getBoundingClientRect(); return r && r.width ? r : null; };
              const go = R('.one-go'), foot = R('.one-foot'), tabs = R('body>.tabs'), st = R('.one-start');
              return { top: go && Math.round(go.top), gap: go && Math.round(tabs.top - go.bottom), strip: foot && Math.round(tabs.top - foot.bottom), two: !!(go && st) }; }""")
            check(dev, f'今天这一件 手机横屏 ({w}×{h}): one start button, whole, right above the tabs', side['top'] is not None and side['top'] >= 0 and 0 <= side['gap'] <= 24 and side['strip'] <= 0 and not side['two'], side)
        pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(200)
        pg.reload(wait_until='networkidle'); settle(pg)
        check(dev, '场景: today\'s choice kept on this phone', pg.query_selector('.vt-scene [data-scene=listen].on') is not None)
        # 清空随身听记录 (B6 12-15): at the foot of 练习记录 while there is something to clear, its own sheet, gone afterwards
        pg.evaluate("""async () => { const s = await (await fetch('/api/session')).json();
          await fetch('/api/next/listen/heard', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': s.user.csrf },
            body: JSON.stringify({ lesson: 'lesson-ui-clear-1', items: [{ kind: 'own', count: 1, seconds: 60 }] }) }); }""")
        pg.goto(BASE + '/#/history', wait_until='networkidle'); pg.wait_for_selector('#histHeard', timeout=8000)
        pg.click('#histHeard'); pg.wait_for_selector('#heardClearGo', timeout=4000); asked = pg.inner_text('.hist-del p')
        pg.click('#heardClearGo'); pg.wait_for_selector('#histHeard', state='detached', timeout=8000)
        left = pg.evaluate("fetch('/api/next/history').then(r => r.json()).then(r => r.heard)")
        check(dev, '练习记录: 清空随身听记录 says what goes and what stays, and after it there is nothing left to clear', '找不回来' in asked and '已经达成的周不受影响' in asked and left is False, (asked, left))
        pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
        pg.click('.vt-scene [data-scene=desk]'); pg.wait_for_timeout(300)
        # 流程里的进度条: opened from the button, a step's page has ✕ and four segments; 「下一步」 only once the plan says it is done
        pg.click('#view .one-go'); pg.wait_for_selector('.one-flow', timeout=8000)
        bar = pg.evaluate("() => { const b = document.querySelector('.one-flow'); return { x: b.querySelector('.of-x').getAttribute('href'), segs: b.querySelectorAll('.of-seg i').length, t: b.querySelector('.of-t').textContent, go: !!document.getElementById('oneFlowGo') }; }")
        check(dev, '今天这一件 流程: ✕ back to 今日, four segments, 「n / 4」, no 下一步 while the step is open', bar['x'] == '#/' and bar['segs'] == 4 and '/ 4' in bar['t'] and not bar['go'], bar)
        pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
        pg.set_viewport_size({'width': 390, 'height': 844})
        # 学完了 (A0 12-09, a learner: 「学完再点学习的时候会重复上次的」): the day done, the button's place says so and leads
        # nowhere; 再学一点 starts with what is new (not today's steps), 再练一遍今天的 apart; on a tablet the next text at the right
        # 内测版 b288 at 1180×820: 「语流更新了」 (223 px) in the right column put 开始今天 half under the screen's edge
        pg.set_viewport_size({'width': 1180, 'height': 820}); pg.wait_for_timeout(300)
        low = pg.evaluate("""() => { const n = document.querySelector('.one-main .one-notes'), st = document.querySelector('.one-start'); if (!n || !st) return 'none';
          const d = document.createElement('div'); d.style.height = '320px'; n.appendChild(d);
          return new Promise(r => requestAnimationFrame(() => { const b = st.getBoundingClientRect().bottom; d.remove(); r(Math.round(b - innerHeight)); })); }""")
        check(dev, '今天这一件 (1180×820): a long notice above 开始今天 never pushes it under the screen\'s edge', low != 'none' and low <= 0, low)
        pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(300)
        def done_home(route):
            r = route.fetch(); j = r.json(); L = (j.get('path') or {}).get('line')
            if L:
                for s in L['steps']:
                    s['state'] = 'done'
                L.update(done=True, next=None, minutes_left=0, again=3)
            route.fulfill(response=r, json=j)
        pg.route('**/api/next/home*', done_home)
        pg.goto(BASE + '/#/', wait_until='networkidle'); pg.reload(wait_until='networkidle'); settle(pg)
        fin_js = """() => { const q = s => document.querySelector(s), steps = [...document.querySelectorAll('.one-step')].map(a => a.getAttribute('href'));
          const rows = [...document.querySelectorAll('.one-moreday .om-row')].map(a => a.getAttribute('href') || a.id), k = q('.one-moreday .k');
          return { link: !!q('#view a.one-go, #view a.one-start'), fin: ((q('.one-foot .one-fin') || q('.one-start.one-fin') || {}).textContent || '').trim(), steps, rows,
                   again: k ? k.textContent : '', prev: !!q('.one-prev'), main: !!q('.one-main .one-moreday'), notes: document.querySelectorAll('#view .one-notes').length, wide: document.scrollingElement.scrollWidth - innerWidth }; }"""
        fin = pg.evaluate(fin_js)
        check(dev, '今天这一件 学完了 (390): 「今天学完了」 where the button was, no link back into the day; 再学一点 begins with something new, 再练一遍今天的 apart',
              not fin['link'] and fin['fin'] == '✓ 今天学完了' and fin['rows'] and fin['rows'][0] not in fin['steps'] and 'oneMoreWords' in fin['rows']
              and fin['again'] == '再练一遍今天的' and '#/review' in fin['rows'] and fin['wide'] <= 0, fin)
        pg.screenshot(path=str(OUT / 'one-done-390.png'))
        pg.set_viewport_size({'width': 1180, 'height': 820}); pg.wait_for_timeout(300)
        fin = pg.evaluate(fin_js)
        check(dev, '今天这一件 学完了 (1180): 「今天学完了」 at the right, 再学一点 above it in place of the preview, the notices once (the page was drawn more than once at 390)',
              not fin['link'] and fin['fin'] == '✓ 今天学完了' and fin['main'] and not fin['prev'] and fin['notes'] == 1, fin)
        pg.screenshot(path=str(OUT / 'one-done-1180.png'))
        pg.unroute('**/api/next/home*'); pg.set_viewport_size({'width': 390, 'height': 844})
        ctx.close()
        ctx = browser.new_context(**phone)
        ctx.add_cookies([PHASE1_COOKIE, {'name': 'flow_session', 'value': CFG['learners']['teacher']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/class/%d' % k['id'], wait_until='networkidle'); pg.wait_for_selector('#clsWeekOff', timeout=8000)
        roster = pg.text_content('.cls-roster') or ''
        check(dev, '让老师看到我练没练: the teacher sees the one who agreed by name, the rest only as how many, no member names',
              '老学员' in roster and '人没开' in roster and 'ui-member' not in roster and pg.evaluate(wide), roster[:120])
        pg.screenshot(path=str(OUT / 'class-roster.png'), full_page=True)
        pg.click('#clsWeekOff'); pg.wait_for_selector('#clsWeek button#clsWeekPick.primary', timeout=6000)
        check(dev, '班级本周练: 这周不练了 takes it away', pg.query_selector('#clsWeek .cls-week-pick') is None)
        ctx.close()
        # 老师模式: a 管理员 makes a 老师注册链接 on the console page (班级 → 老师注册链接), shown once and listed 未使用
        ctx = browser.new_context(viewport={'width': 1280, 'height': 900}, locale='zh-CN')
        cp = ctx.new_page(); cp.on('pageerror', lambda e: errs.append('console: ' + str(e)))
        asked = []  # the test site's console is 语流's (正式版): a change asks first, naming the site (#402)
        cp.on('dialog', lambda d: (asked.append(d.message), d.accept()))
        cp.goto(CFG['console'] + '#classes', wait_until='networkidle'); cp.wait_for_selector('#tlF', timeout=8000)
        cp.fill('#tlF [name=note]', 'UI 测试 王老师'); cp.fill('#tlF [name=days]', '3'); cp.click('#tlF button')
        cp.wait_for_selector('#tlNew code', timeout=8000); cp.wait_for_selector('#tlList tbody tr', timeout=8000)
        made, row = cp.text_content('#tlNew code') or '', cp.text_content('#tlList tbody tr') or ''
        check(dev, '后台: 生成老师注册链接 shows the link once and lists it as 未使用', '/#/teacher/' in made and 'UI 测试 王老师' in row and '未使用' in row, (made[-20:], row[:60]))
        check(dev, '后台（正式版）: the change asks first, and the question names 正式版', any('这是正式版' in m and '老师注册链接' in m for m in asked), asked)
        cp.screenshot(path=str(OUT / 'class-console-link.png'), full_page=True)
        # the link signs up a 老师账号 (no 年龄段); its home is its classes, and it makes one
        pctx = browser.new_context(**phone)
        pg = pctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/teacher/' + made.rsplit('/#/teacher/', 1)[1], wait_until='networkidle')
        pg.wait_for_selector('#authForm [name=username]', timeout=8000)
        bar, ages = pg.evaluate('location.hash'), pg.locator('#authForm [name=age]').count()
        check(dev, '老师注册链接: the sign-up opens, the token leaves the address bar, and no 年龄段 is asked', bar == '#/teacher' and ages == 0, (bar, ages))
        pg.fill('#authForm [name=email]', 'ui-teacher-new@example.com'); pg.click('#authForm [data-send]'); pg.wait_for_timeout(800)
        mail = sorted(Path(CFG['outbox']).glob('*.txt'), key=lambda f: f.stat().st_mtime)[-1].read_text(encoding='utf-8')
        pg.fill('#authForm [name=code]', re.search(r'验证码：(\d{6})', mail).group(1))
        pg.fill('#authForm [name=username]', 'ui-new-teacher'); pg.fill('#authForm [name=password]', 'correct horse 1'); pg.check('#authForm [name=consent]')
        pg.click('#authForm [type=submit]'); pg.wait_for_selector('#tNew', timeout=8000); settle(pg)
        tab = pg.text_content('[data-nav="today"] span') or ''
        check(dev, '老师账号: after signing up, the home is 我的班级 and the first tab says 班级', '我的班级' in (pg.text_content('h1') or '') and tab == '班级', tab)
        pg.fill('#tNew [name=name]', '周三晚英语口语课'); pg.click('#tNew [type=submit]'); pg.wait_for_selector('.cls-code', timeout=8000)
        code = (pg.text_content('.cls-code') or '').strip()
        check(dev, '老师账号: a new class opens on its page with a 6-character invite code', re.fullmatch(r'[A-Z2-9]{6}', code) is not None and pg.evaluate(wide), code)
        pg.screenshot(path=str(OUT / 'class-new-teacher.png'), full_page=True)
        cp.reload(wait_until='networkidle'); cp.wait_for_selector('#tlList tbody tr', timeout=8000)
        row = cp.text_content('#tlList tbody tr') or ''
        check(dev, '后台: the used link now says 已注册 and names the new teacher account', '已注册' in row and 'ui-new-teacher' in row, row[:80])
        pctx.close()
        check(dev, 'no page errors', not errs, errs[:3])
    finally:
        browser.close()


def wait_run(pw):
    """A slow AI answer (the gateway queueing, the model busy): after 15 s a line under the button says the AI is still
    thinking, inside the screen, gone when the answer comes. The page's fetch is held back here, so no server change."""
    dev = 'wait'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    phone = dict(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN')
    try:
        ctx = browser.new_context(**phone)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/', wait_until='networkidle')
        go(pg, f'#/m/{PID}/output'); pg.wait_for_selector('#ans', timeout=8000)
        pg.evaluate("""() => { const f = window.fetch; window.fetch = (u, o) => /\\/api\\/next\\/rewrite/.test(String(u))
            ? new Promise(r => setTimeout(() => r(f(u, o)), 17500)) : f(u, o); }""")
        pg.fill('#ans', 'I usually wear headphones on the train, so the noise is less.'); pg.click('#go')
        pg.wait_for_timeout(9000)
        early = pg.evaluate("!!document.querySelector('.ai-wait')")
        pg.wait_for_selector('.ai-wait', timeout=9000)
        line = pg.evaluate("""() => { const l = document.querySelector('.ai-wait'), b = document.getElementById('go'), r = l.getBoundingClientRect();
            return { text: l.textContent, status: l.getAttribute('role'), below: r.top >= b.getBoundingClientRect().bottom - 1,
                     inside: r.left >= 0 && r.right <= innerWidth + 1, wide: document.scrollingElement.scrollWidth - innerWidth }; }""")
        check(dev, 'a slow AI answer: nothing in the first 15 s, then 「AI 还在想」 under the button, read out, inside the screen',
              not early and line['text'].startswith('AI 还在想') and line['status'] == 'status' and line['below'] and line['inside'] and line['wide'] <= 0, (early, line))
        pg.evaluate("document.querySelector('.ai-wait').scrollIntoView({ block: 'center' })"); pg.wait_for_timeout(200)
        pg.screenshot(path=str(OUT / 'ai-wait.png'))
        pg.wait_for_selector('#finSum .fin-row', timeout=20000); pg.wait_for_timeout(400)
        check(dev, 'the line goes once the answer comes', not pg.evaluate("!!document.querySelector('.ai-wait')"))
        check(dev, 'no script errors', not errs, errs[:3])
        ctx.close()
    finally:
        browser.close()


def privacy_run(pw):
    """年龄段 and a guardian's agreement (privacy_service): the sign-up form asks a band and, under 14, the tick, before any
    request; an older account is asked once and cannot dismiss the question; under 14 without the agreement, the AI on
    the learner's own words asks for it and then goes on; the 隐私说明 opens from 我的."""
    dev = 'privacy'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    phone = dict(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN')
    try:
        errs = []
        ctx = browser.new_context(**phone); gp = ctx.new_page(); gp.on('pageerror', lambda e: errs.append(str(e)))
        gp.goto(BASE + '/#/me', wait_until='networkidle'); settle(gp)
        gp.click('#lg'); gp.wait_for_selector('#authForm', timeout=4000); gp.click('[data-tab=reg]'); gp.wait_for_selector('#authForm .agefs', timeout=4000)
        chips = gp.evaluate("[...document.querySelectorAll('#authForm .agechip')].map(c => c.textContent.trim())")
        guard_hidden = gp.evaluate("document.querySelector('#authForm .guard').hidden")
        for name, val in (('email', 'young@example.com'), ('code', '123456'), ('username', 'xiaomei'), ('password', 'a long password 1')):
            if gp.query_selector(f'#authForm [name={name}]'):
                gp.fill(f'#authForm [name={name}]', val)
        gp.click('#authForm [type=submit]'); gp.wait_for_timeout(200)
        no_age = gp.text_content('#authErr') or ''
        gp.click('#authForm .agechip:has-text("不满 14 岁")'); gp.wait_for_timeout(150)
        shown = gp.is_visible('#authForm .guard')
        gp.click('#authForm [type=submit]'); gp.wait_for_timeout(200)
        no_tick = gp.text_content('#authErr') or ''
        check(dev, '注册: three bands, the tick only under 14, and each said before any request',
              chips == ['不满 14 岁', '14–17 岁', '18 岁及以上'] and guard_hidden and '年龄段' in no_age and shown and '家长' in no_tick, (chips, no_age, no_tick))
        gp.screenshot(path=str(OUT / 'privacy-signup.png'))
        gp.click('#authForm .agechip:has-text("14–17 岁")'); gp.wait_for_timeout(150)
        check(dev, '注册: another band hides the tick again', not gp.is_visible('#authForm .guard'))
        gp.click('#authForm [type=submit]'); gp.wait_for_timeout(200)
        no_tick = gp.text_content('#authErr') or ''
        links = gp.evaluate("[...document.querySelectorAll('#authForm .storagefs a')].map(a => a.getAttribute('href'))")
        lead = gp.text_content('#authForm .storagefs b') or ''
        # D2's plan B, the owner's pick (2026-11-26): one tick, led in bold by the separate consent to the storage in Hong
        # Kong, then the two texts (both names open them); required, said before any request, never ticked beforehand
        check(dev, '注册: one tick led by the separate 香港 consent in bold, then 《用户协议》《隐私和数据》; required and not pre-ticked',
              '香港' in no_tick and '用户协议' in no_tick and '/#/guide/terms' in links and '/#/guide/privacy' in links
              and lead.startswith('我单独同意') and '香港' in lead and not gp.is_checked('#authForm [name=consent]')
              and gp.locator('#authForm [name=storage], #authForm [name=terms]').count() == 0, (no_tick, links, lead))
        ctx.close()
        # 数据存放在香港 (privacy_service): an older account is asked on a page of its own, before any other page;
        # 不同意 pauses it (export, delete, sign out, agree again), and ticking goes on
        ctx = browser.new_context(**phone)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['unasked']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/', wait_until='networkidle'); pg.wait_for_selector('#stoF', timeout=8000)
        asked = '补一个同意' in (pg.text_content('h1') or '') and pg.is_visible('#stoNo')
        pg.screenshot(path=str(OUT / 'privacy-storage-ask.png'))
        # not agreed yet, the names still open the text, over the page; 返回 leaves the form as it was
        pg.check('#stoF [name=consent]')
        pg.click('#stoF a[data-doc=terms]'); pg.wait_for_selector('.doc-over .doc-body h3', timeout=8000)
        over = '语流用户协议' in (pg.text_content('.doc-over .doc-bar') or '') and len(pg.text_content('.doc-over .doc-body') or '') > 500
        pg.screenshot(path=str(OUT / 'privacy-terms-over.png'))
        pg.click('.doc-over .doc-bar [data-doc-close]'); pg.wait_for_timeout(200)
        over = over and pg.query_selector('.doc-over') is None and pg.is_checked('#stoF [name=consent]')
        pg.uncheck('#stoF [name=consent]')
        check(dev, '补勾页: 《用户协议》 opens over the page before agreeing, 返回 keeps the ticks', over)
        pg.goto(BASE + '/#/cards', wait_until='networkidle'); pg.wait_for_selector('#stoF', timeout=8000)
        other = '补一个同意' in (pg.text_content('h1') or '')
        pg.click('#stoNo'); pg.wait_for_selector('h1:has-text("这个账号已暂停")', timeout=8000)
        paused = pg.is_visible('a[href="/api/next/export/records.json"]') and pg.is_visible('#stoDel') and pg.is_visible('#stoOut')
        pg.screenshot(path=str(OUT / 'privacy-storage-paused.png'))
        pg.click('#stoF [type=submit]'); pg.wait_for_timeout(200)
        err = pg.text_content('#stoErr') or ''
        both = pg.is_visible('#stoF [name=consent]') and pg.locator('#stoF [name=storage], #stoF [name=terms]').count() == 0  # one tick for both
        pg.check('#stoF [name=consent]'); pg.click('#stoF [type=submit]'); pg.wait_for_timeout(1500); settle(pg)
        back = pg.query_selector('#stoF') is None
        check(dev, '数据存放: an older account is asked first on every page, 不同意 pauses it, ticking goes on',
              asked and other and paused and '勾选' in err and '用户协议' in err and both and back, (asked, other, paused, err, both, back))
        # feedback #1 (2026-11-25): the page open while the consent goes (another device withdrew it): the next page that
        # asks the server (我的进步; 单词 was preloaded and shows from the copy until its next request) is the consent page,
        # not 「重试」 alone; one line, the tick and one button, the rest in small type
        pg.evaluate("""async () => { const s = await (await fetch('/api/session', {credentials: 'same-origin'})).json();
            await fetch('/api/account/storage', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json',
              'X-CSRF-Token': s.user.csrf}, body: JSON.stringify({agree: false})}); location.hash = '#/growth'; }""")
        pg.wait_for_selector('#stoF', timeout=8000); settle(pg)
        calm = ('这个账号已暂停' in (pg.text_content('h1') or '') and pg.is_visible('#stoF [type=submit]') and not pg.is_visible('text=重试')
                and pg.is_visible('#stoDel') and pg.locator('.sto-why').count() == 1 and not pg.is_visible('.sto-why .hint >> nth=1'))
        pg.screenshot(path=str(OUT / 'privacy-storage-withdrawn-open.png'))
        check(dev, '数据存放: withdrawn while a page is open, the next page is the short consent page, never 「重试」 alone', calm)
        ctx.close()
        # an older account without a band: asked once, the question stays until answered
        ctx = browser.new_context(**phone)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['ageless']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/', wait_until='networkidle'); pg.wait_for_selector('#ageF', timeout=8000)
        pg.keyboard.press('Escape'); pg.wait_for_timeout(200); pg.click('.sheet-scrim', position={'x': 20, 'y': 20}, force=True); pg.wait_for_timeout(200)
        stays = pg.is_visible('#ageF')
        pg.screenshot(path=str(OUT / 'privacy-ask.png'))
        pg.click('#ageF .agechip:has-text("18 岁及以上")'); pg.click('#ageF [type=submit]'); pg.wait_for_timeout(600)
        gone = pg.evaluate("document.getElementById('sheet').hidden")
        pg.goto(BASE + '/#/me', wait_until='networkidle'); settle(pg); pg.wait_for_timeout(800)
        again = pg.query_selector('#ageF') is not None
        val = (pg.text_content('#meAgeV') or '').strip()
        check(dev, '老账号: asked once, Esc and the backdrop do not dismiss it, answered it is not asked again', stays and gone and not again and val == '18 岁及以上',
              (stays, gone, again, val))
        pg.evaluate("() => { const d = document.getElementById('meFold-account'); if (!d.open) d.querySelector('summary').click(); }"); pg.wait_for_timeout(300)  # 我的 → 账号和隐私 → 隐私说明: three taps from the tab (D2); a fold opened earlier stays open
        pg.click('#meFold-account a[href="#/guide/privacy"]'); pg.wait_for_timeout(1200)
        text = pg.text_content('#view') or ''
        check(dev, '我的 → 账号和隐私 → 隐私说明 opens the chapter', '香港的服务器' in text and '阿里云百炼' in text, text[:60])
        ctx.close()
        # 不满 14 岁 without the agreement: 仿写 asks for it, then goes on
        ctx = browser.new_context(**phone)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['young']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + f'/#/m/{PID}/output', wait_until='networkidle'); pg.wait_for_selector('#ans', timeout=10000)
        pg.fill('#ans', 'I usually wear headphones on the train, so the noise is less.'); pg.click('#go')
        pg.wait_for_selector('#guardF', timeout=8000)
        pg.screenshot(path=str(OUT / 'privacy-guardian.png'))
        pg.click('#guardF [type=submit]'); pg.wait_for_timeout(200)
        unticked = pg.text_content('#guardErr') or ''
        pg.check('#guardF [name=guardian]'); pg.click('#guardF [type=submit]'); pg.wait_for_timeout(600)
        pg.click('#go'); pg.wait_for_selector('#finSum, .rw-result, .fb', timeout=15000)
        check(dev, '不满 14 岁: 仿写 waits for the tick, then goes on', '勾选' in unticked and pg.evaluate("document.getElementById('sheet').hidden"), unticked)
        ctx.close()
        # 切换账号 (account_switch.py, the owner 2026-11-26): two accounts remembered here; 我的 says so and puts 「切换 ›» by
        # the name; the sheet ticks the one in use; a tap switches without a password (the server's account changes too)
        ctx = browser.new_context(**phone)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['student']['token'], 'url': BASE},
                         {'name': 'flow_more', 'value': CFG['learners']['teacher']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/me', wait_until='networkidle'); settle(pg)
        pg.wait_for_function("document.getElementById('meSwitchV') && !document.querySelector('#meSwitchV .spin')", timeout=8000)
        row = (pg.text_content('#meSwitchV') or '').strip()
        pg.click('#meSwitchTop'); pg.wait_for_selector('.sw-sheet', timeout=8000)
        ticked = pg.locator('.sw-main[aria-current]').count() == 1 and pg.locator('.sw-more').count() == 1 and '公用电脑' in (pg.text_content('.sw-note') or '')
        pg.screenshot(path=str(OUT / 'privacy-switch-sheet.png'))
        pg.click('.sw-main:not([aria-current]):not(.sw-add)'); pg.wait_for_timeout(2000)
        now = pg.evaluate("fetch('/api/session', {credentials: 'same-origin'}).then(r => r.json()).then(j => j.user && j.user.username)")
        bar = pg.is_visible('.easy-bar') and '已切换到' in (pg.text_content('.easy-bar') or '')
        check(dev, '切换账号: two remembered, 我的 says so, the sheet ticks the one in use, a tap switches', row == '这台设备 2 个账号'
              and ticked and now == 'ui-teacher' and bar, (row, ticked, now, bar))
        check(dev, 'no page errors', not errs, errs[:3])
    finally:
        browser.close()


def trial_survey_run(pw):
    """班级试用问卷: three weeks in a class, 今日 offers the anonymous survey once; 「不用了」 puts it away for good on that
    phone; the survey opens as the trial one, takes the answers and says thanks, and 今日 stops offering it."""
    dev = 'trial-survey'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    phone = dict(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN')
    cookie = [{'name': 'flow_session', 'value': CFG['learners']['veteran']['token'], 'url': BASE}]
    try:
        errs = []
        ctx = browser.new_context(**phone); ctx.add_cookies(cookie)
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#trialSv', timeout=8000)
        text = pg.text_content('#trialSv') or ''
        pg.screenshot(path=str(OUT / 'trial-survey-today.png'))
        pg.click('#tsClose'); pg.wait_for_timeout(200)
        gone = pg.query_selector('#trialSv') is None
        pg.reload(wait_until='networkidle'); settle(pg); pg.wait_for_timeout(500)
        check(dev, '今日: three weeks in, one quiet line; 「不用了」 puts it away for good', '匿名问卷' in text and gone and pg.query_selector('#trialSv') is None, text[:40])
        ctx.close()
        ctx = browser.new_context(**phone); ctx.add_cookies(cookie)
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#trialSv a', timeout=8000)
        pg.click('#trialSv a'); pg.wait_for_selector('.sv-hero h1', timeout=8000)
        title = pg.text_content('.sv-hero h1') or ''
        # as if the survey had been open for a minute (it refuses answers sent within 20 seconds)
        pg.evaluate("""() => { sessionStorage.setItem('flow-survey-draft:id', 'trial-2026-12'); sessionStorage.setItem('flow-survey-draft:start', String(Date.now() - 60000)); }""")
        pg.reload(wait_until='networkidle'); pg.wait_for_selector('#sv-form', timeout=8000)
        for q in pg.query_selector_all('#sv-form [data-q]'):
            first = q.query_selector('input')
            if first:
                first.click()
        pg.fill('#sv-form textarea', '希望多一些考试题')
        pg.click('#sv-form .sv-btn'); pg.wait_for_selector('.sv-done', timeout=8000)
        thanks = pg.text_content('.sv-done') or ''
        pg.screenshot(path=str(OUT / 'trial-survey-done.png'))
        pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg); pg.wait_for_timeout(500)
        check(dev, '问卷: the trial survey takes the answers, thanks, and 今日 stops offering it',
              '班级试用' in title and '结项' in thanks and pg.query_selector('#trialSv') is None, (title, thanks[:40]))
        check(dev, 'no page errors', not errs, errs[:3])
    finally:
        browser.close()


def updates_run(pw):
    """更新记录: 「语流更新了」 is the first card of 今日 (where a 公告 would be), once per release on a phone that saw an
    earlier one; 「知道了」 and 「查看全部变化」 both put it away; a phone new to 语流 just notes the release; at 360 px it fits
    without sideways scroll and takes well under a screen; 我的 → 帮助 opens the record, newest first, 用法变了 first and
    marked, then 新功能 / 改进 / 修好的问题, 「去看看」 where a sentence has a page."""
    dev = 'updates'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv, args=['--mute-audio'])
    # service workers blocked: page.route sees the page's own requests only when no worker answers them
    phone = dict(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', service_workers='block')
    cookie = [{'name': 'flow_session', 'value': CFG['learners']['veteran']['token'], 'url': BASE}]
    release = {'id': 't1'}
    data = {'released': [
        {'id': 't2', 'date': '2026-11-26', 'label': '11 月 26 日晚上', 'changed': [{'text': '单词复习：「认识」挪到了右边，想换回去在「我的 → 设置」。', 'link': '#/me'}],
         'new': [{'text': '今日计划多了一步。', 'link': '#/'}], 'better': [{'text': '朗读更自然了。'}], 'fixed': [{'text': '修好了一个按钮。'}], 'note': '某个练习暂时停用。'},
        {'id': 't1', 'date': '2026-11-25', 'label': '11 月 25 日下午', 'changed': [], 'new': [{'text': '每天一份考试小练。'}], 'better': [], 'fixed': [{'text': '同时保存两次不再出错。'}]}],
        'beta': None}

    def home(route):
        resp = route.fetch()
        body = resp.json()
        e = next(x for x in data['released'] if x['id'] == release['id'])
        body['update'] = {'id': e['id'], 'label': e['label'], 'highlights': ['第一条要点', '第二条要点，写得长一些看看会不会换行', '第三条要点']}
        route.fulfill(response=resp, json=body)

    def wire(pg):
        pg.route('**/api/next/home*', home)
        pg.route('**/api/next/updates', lambda r: r.fulfill(json=data))

    def card(pg):
        pg.goto(BASE + '/#/', wait_until='networkidle'); pg.reload(wait_until='networkidle'); settle(pg); pg.wait_for_timeout(400)
        return pg.evaluate("""() => { const c = document.getElementById('updCard'); if (!c) return null; const r = c.getBoundingClientRect();
            return {text: c.textContent, items: c.querySelectorAll('li').length, h: Math.round(r.height), vh: innerHeight,
                    wide: document.documentElement.scrollWidth > innerWidth + 1, first: document.querySelector('#view .card') === c,
                    all: (document.getElementById('updAll') || {}).textContent}; }""")
    try:
        errs = []
        ctx = browser.new_context(**phone); ctx.add_cookies(cookie)
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e))); wire(pg)
        # a phone that opened an earlier release
        pg.goto(BASE + '/#/', wait_until='networkidle'); pg.evaluate("() => localStorage.setItem('flow-update-seen', JSON.stringify('t0'))")
        c = card(pg)
        pg.evaluate("() => { const c = document.getElementById('updCard'); if (c) c.scrollIntoView({ block: 'center' }); }")
        pg.screenshot(path=str(OUT / 'updates-today-card.png'))
        check(dev, '今日: 「语流更新了」 is the first card at the top, three highlights and 「查看全部变化」', bool(c) and '语流更新了' in c['text'] and c['items'] == 3 and c['first'] and c['all'] == '查看全部变化', c)
        check(dev, '360 px: the card fits, no sideways scroll, well under a screen', bool(c) and not c['wide'] and c['h'] < c['vh'] * 0.45, c and (c['h'], c['vh'], c['wide']))
        pg.click('#updOk'); pg.wait_for_timeout(200)
        gone = pg.query_selector('#updCard') is None
        check(dev, '「知道了」 puts it away, the same release does not come back', gone and card(pg) is None)
        release['id'] = 't2'
        c = card(pg)
        check(dev, 'the next release shows once more', bool(c) and '11 月 26 日晚上' in c['text'], c)
        pg.click('#updAll'); pg.wait_for_selector('.upd-page', timeout=8000)
        page = pg.evaluate("""() => { const first = document.querySelector('.upd'); return {h: [...document.querySelectorAll('.upd h2')].map(x => x.textContent),
            groups: [...first.querySelectorAll('.upd-h')].map(x => x.textContent.replace('⚠︎ ', '')), note: !!document.querySelector('.upd-note'),
            go: [...first.querySelectorAll('.upd-go')].map(a => a.getAttribute('href')), marked: !!first.querySelector('.upd-changed'),
            wide: document.documentElement.scrollWidth > innerWidth + 1, beta: !!document.querySelector('.upd-beta')}; }""")
        pg.screenshot(path=str(OUT / 'updates-page.png'), full_page=True)
        check(dev, '更新记录: newest first, 用法变了 first and marked, then 新功能 / 改进 / 修好的问题, 「去看看」 links, the note; no 内测中 on 语流, no sideways scroll',
              page['h'] == ['11 月 26 日晚上', '11 月 25 日下午'] and page['groups'] == ['用法变了', '新功能', '改进', '修好的问题'] and page['marked']
              and page['go'] == ['#/me', '#/'] and page['note'] and not page['beta'] and not page['wide'], page)
        check(dev, '「查看全部」 marks it seen: 今日 does not offer it again', card(pg) is None)
        pg.goto(BASE + '/#/me', wait_until='networkidle'); settle(pg)
        row = pg.query_selector('#view a[href="#/updates"]')
        check(dev, '我的 → 帮助 has 更新记录', bool(row) and '更新记录' in (row.text_content() or ''), row and row.text_content())
        ctx.close()
        # a learner who has studied (小林, the guide's pictures), on a phone that has noted no release yet: it shows
        ctx = browser.new_context(**phone); ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['guide']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e))); wire(pg)
        c = card(pg)
        check(dev, 'a learner who has studied, nothing noted on this phone yet: the card shows', bool(c) and '11 月 26 日晚上' in c['text'], c)
        ctx.close()
        # someone new to 语流: nothing new to them, so no card
        ctx = browser.new_context(**phone)
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e))); wire(pg)
        check(dev, 'someone new to 语流: no card', card(pg) is None)
        ctx.close()
        check(dev, 'no page errors', not errs, errs[:3])
    finally:
        browser.close()


# ---- 新手引导 v2 (08-intro.js, 08-tour.js, tour_service.py): one step at a time over the whole screen; a new learner
# first 欢迎, 学英语为了什么 and 想到什么水平 (with 每天大概多久), then 都设好了; from there, if asked (「看看各个地方」),
# one step per place of the app with a copy of the tab bar walking along (PRODUCT-CHANGES 2, 2026-11-27)
INTRO_JS = """() => { const t = document.querySelector('.intro'); if (!t) return null;
  const s = t.querySelector('.intro-step.cur'), b = t.querySelector('.intro-go .intro-next'), r = b ? b.getBoundingClientRect() : null;
  return {title: s && s.querySelector('.intro-t').textContent, next: b && b.textContent.trim(), dis: !!b && b.disabled,
          role: t.getAttribute('role'), modal: t.getAttribute('aria-modal'), named: !!document.getElementById(t.getAttribute('aria-labelledby') || '-'),
          focus: t.contains(document.activeElement), btn: r && Math.round(r.top), H: innerHeight,
          inside: !!r && r.top >= 0 && r.bottom <= innerHeight - 56, wide: document.scrollingElement.scrollWidth > innerWidth + 1,
          tab: [...t.querySelectorAll('.intro-tab.on')].map(x => x.textContent.trim()).join(''), pill: getComputedStyle(t.querySelector('.intro-pill')).opacity,
          bar: t.querySelector('.intro-tabs').classList.contains('show'), back: !t.querySelector('.intro-back').hidden,
          art: !!s.querySelector('.intro-art svg'), wait: !!s.querySelector('.intro-wait'), acct: [...t.querySelectorAll('.intro-under .intro-acct button')].map(x => x.textContent),
          bg: getComputedStyle(t).backgroundColor, motion: getComputedStyle(t).transitionDuration,
          day: document.documentElement.classList.contains('tour-day')}; }"""
# the places, in the order of the tab bar (今日, 周报 and 使用习惯 wait for their pull requests: a plain 等合并 there)
INTRO_PLACES = ['底下五个地方', '每天从「今日」开始', '练习：想练哪样点哪样', '考试练习', '能力：看看差在哪', '单词和错题本', '我的', '我的进步', '周报', '使用习惯']
INTRO_TABS = ['', '今日', '练习', '练习', '能力', '单词', '我的', '我的', '我的', '我的']
INTRO_READY, INTRO_PLACES_BTN = '都设好了', '看看各个地方（1 分钟）'  # the last of the setting steps, and what it offers under its button
TOUR_JS = """() => { const t = document.querySelector('.tour'); if (!t) return null;
  const tip = t.querySelector('.tour-tip'), hole = t.querySelector('.tour-hole'), r = tip.getBoundingClientRect(), h = hole.getBoundingClientRect();
  return {n: (t.querySelector('.tour-n') || {}).textContent, title: (t.querySelector('#tourT') || {}).textContent, text: (t.querySelector('#tourD') || {}).textContent,
          inside: r.left >= 0 && r.top >= 0 && r.right <= innerWidth + 0.5 && r.bottom <= innerHeight + 0.5,
          hole: [Math.round(h.left), Math.round(h.top), Math.round(h.width), Math.round(h.height)]}; }"""
# the button that goes on: one for every step, in one place (B9)
INTRO_NEXT = '.intro-go .intro-next'
# a guest who has seen (or skipped) the steps: the checks of the one-page start form (start_run and others)
NO_INTRO = "try { localStorage.setItem('flow-intro', JSON.stringify('skip')); } catch (e) {}"


def tour_run(pw):
    """新手引导 v2: a new account sees it on 今日 at once (375 px, a small iPhone): 都设好了, which offers the places
    (「看看各个地方（1 分钟）」): ten steps from 底下五个地方, the button in one place on every step, the tab bar's copy marking each step's place (all five alike on the first); closed half
    way, it goes on from that step; the last button puts a ring round today's first task; it does not come back (not on
    reload, not on another phone); an older account never sees it; 我的 → 帮助 → 「再看一遍新手引导」 plays it again
    at 390 px (← → and 跳过) and on a computer, dark, with reduced motion; the focus stays in it. A guest's first opening
    starts with 欢迎, 学英语为了什么 and 想到什么水平, which save the choices as the one-page form does (每天 20 分钟 then
    shows in 我的), then 都设好了; 跳过 on 欢迎 leaves that form. A 老师账号 keeps its own three on 我的班级, and 跳过 ends it for good."""
    dev = 'tour'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv, args=['--mute-audio'])
    small = dict(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN')
    phone = dict(DEVICES['phone'], locale='zh-CN')
    errs = []

    def open_(who, size, hash_='#/', **kw):
        ctx = browser.new_context(**size, **kw)
        if who:
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][who]['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(f'{who}: {e}'))
        pg.goto(BASE + '/' + hash_, wait_until='load')
        if who:
            settle(pg)
        return ctx, pg

    def shown(pg, timeout=6000):
        try:
            pg.wait_for_selector('.intro.in', timeout=timeout); pg.wait_for_timeout(500)
        except Exception:
            return None
        return pg.evaluate(INTRO_JS)

    def shown_t(pg, timeout=6000):  # a 老师账号's three steps on 我的班级 (08-tour.js)
        try:
            pg.wait_for_selector('.tour .tour-tip', timeout=timeout); pg.wait_for_timeout(350)
        except Exception:
            return None
        return pg.evaluate(TOUR_JS)

    def due(pg):
        return pg.evaluate("() => fetch('/api/next/tour', {credentials: 'same-origin'}).then(r => r.json())")

    def nxt(pg):
        pg.click(INTRO_NEXT); pg.wait_for_timeout(450)

    def tour_run_tour(pg, tag, frm=0, to=None, shots=False):
        """the places from step frm, 下一步 up to (not past) the last; what each one showed"""
        seen, to = [], len(INTRO_PLACES) if to is None else to
        for k in range(frm, to):
            pg.wait_for_timeout(3400 if k == 0 else 500)  # the first: the mark goes along all five, then fades
            st = pg.evaluate(INTRO_JS); seen.append(st)
            if shots:
                pg.screenshot(path=str(OUT / f'intro-{tag}-{k + 1}.png'))
            if k < len(INTRO_PLACES) - 1:  # (a part of the way ends on step `to`)
                nxt(pg)
        return seen

    try:
        # a new account, a small iPhone: it shows by itself, 都设好了 alone (the account has its goals already), the places
        # one tap away under the button
        ctx, pg = open_('tour', small)
        first = shown(pg)
        check(dev, '375 px: a new account sees it on 今日 by itself, a modal dialog with its title, the focus in it: 都设好了, the places offered',
              bool(first) and first['role'] == 'dialog' and first['modal'] == 'true' and first['named'] and first['focus'] and first['title'] == INTRO_READY
              and first['next'] == '开始学习' and first['acct'] == [INTRO_PLACES_BTN] and not first['bar'], first)
        check(dev, 'one notice at a time: the first day 「语流更新了」 and the reminders step aside, a 公告 while it is open',
              bool(first) and first['day'] and pg.evaluate("""() => { const v = document.getElementById('view'), x = [];
                for (const [id, cls] of [['notice', 'notice'], ['updCard', 'notice'], ['announce', 'notice']]) {
                  let e = document.getElementById(id); if (!e) { e = document.createElement('div'); e.id = id; e.className = cls; e.textContent = 'x'; v.appendChild(e); x.push(e); }
                  if (getComputedStyle(e).display !== 'none') return false; }
                x.forEach(e => e.remove()); return true; }"""))
        if first:
            pg.click('.intro [data-intro=places]'); pg.wait_for_timeout(450)
        steps = tour_run_tour(pg, '375', 0, 3, shots=True) if first else []
        # closed half way (on 考试练习): the next opening goes on from there
        pg.goto(BASE + '/#/', wait_until='load'); pg.reload(wait_until='load'); settle(pg)
        back = shown(pg)
        check(dev, 'closed half way: the next opening goes on from that step', bool(back) and back['title'] == INTRO_PLACES[3], back and back['title'])
        steps += tour_run_tour(pg, '375', 3, shots=True) if back else []
        check(dev, '375 px: ten steps, the places in the order of the tab bar, the last button 「开始学习」',
              [x['title'] for x in steps] == INTRO_PLACES and steps[-1]['next'] == '开始学习' and all(x['next'] == '下一步' for x in steps[:-1]), [x and (x['title'], x['next']) for x in steps])
        check(dev, '375 px: the tab bar\'s copy marks each step\'s place; on 底下五个地方 all five alike (the mark gone after it went along them)',
              [x['tab'] for x in steps] == INTRO_TABS and steps[0]['pill'] == '0' and all(x['bar'] for x in steps), [(x['tab'], x['pill']) for x in steps])
        check(dev, '375 px: the button in one place on every step, on screen above the tab bar, no sideways scroll; a picture (or 等合并) on each',
              len(steps) == 10 and len({x['btn'] for x in steps}) == 1 and all(x['inside'] and not x['wide'] and (x['art'] or x['wait']) for x in steps),
              [(x['title'], x['btn'], x['inside'], x['wide']) for x in steps])
        check(dev, '375 px: back from every place (from the first, to 都设好了)', bool(steps) and all(x['back'] for x in steps))
        if steps:
            pg.keyboard.press('Tab'); pg.keyboard.press('Tab'); pg.keyboard.press('Tab'); pg.keyboard.press('Tab')
            check(dev, 'Tab keeps the focus in it while it is open', pg.evaluate("() => !!document.activeElement.closest('.intro')"))
        with pg.expect_response(lambda r: r.url.endswith('/api/next/tour') and r.request.method == 'POST', timeout=6000) as resp:
            pg.click(INTRO_NEXT)
        pg.wait_for_timeout(1000)
        ring = pg.evaluate("""() => { const c = document.querySelector('.coach'), a = document.querySelector('#view .go-next');
          return c && a ? [c.querySelector('.coach-tip b').textContent, a.getAttribute('href')] : null; }""")
        check(dev, 'the last button: it goes, counted once; a soft ring round today\'s first task, 「从这里开始」',
              pg.query_selector('.intro') is None and resp.value.json().get('counted') is True and bool(ring) and ring[0] == '从这里开始', (ring, resp.value.json()))
        if ring:
            pg.click('#view .go-next'); pg.wait_for_timeout(900)
            check(dev, 'tapping it opens that task and the ring goes', pg.evaluate('location.hash') == ring[1] and not pg.evaluate("!!document.querySelector('.coach-tip b') && document.querySelector('.coach-tip b').textContent === '从这里开始'"),
                  pg.evaluate('location.hash'))
        check(dev, 'kept on the server: not due any more', due(pg) == {'learner': False, 'teacher': False}, due(pg))
        pg.goto(BASE + '/#/', wait_until='load'); settle(pg)
        check(dev, 'reload: it does not come back', shown(pg, 2500) is None)
        ctx.close()
        # the same account on another phone: nothing either
        ctx, pg = open_('tour', phone)
        check(dev, 'another phone, same account: it does not come back', shown(pg, 2500) is None)
        # 我的 → 帮助 → 更多 → 「再看一遍新手引导」 (390 px; in the 更多 sheet): ← → turn the steps, 跳过 is not counted
        go(pg, '#/me/help'); pg.click('#meMore'); pg.wait_for_selector('#sheetCard #meTour', timeout=4000); pg.click('#meTour')
        again = shown(pg)
        check(dev, '390 px: 我的 → 帮助 → 更多 → 「再看一遍新手引导」 opens it on 今日 from 底下五个地方',
              bool(again) and pg.evaluate('location.hash') in ('#/', '') and again['title'] == INTRO_PLACES[0] and again['inside'], again)
        if again:
            pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(450); r1 = pg.evaluate(INTRO_JS)['title']
            pg.keyboard.press('ArrowLeft'); pg.wait_for_timeout(450); l1 = pg.evaluate(INTRO_JS)['title']
            check(dev, '→ and ← turn the steps', (r1, l1) == (INTRO_PLACES[1], INTRO_PLACES[0]), (r1, l1))
            with pg.expect_response(lambda r: r.url.endswith('/api/next/tour') and r.request.method == 'POST', timeout=6000) as resp:
                pg.click('.intro [data-intro=skip]')
            pg.wait_for_timeout(600)
            check(dev, '再看一遍 and 跳过: it goes, not counted again, no ring', pg.query_selector('.intro') is None and resp.value.json().get('counted') is False
                  and pg.query_selector('.coach') is None, resp.value.json())
        ctx.close()
        # a computer, dark, reduced motion
        ctx, pg = open_('tour', dict(viewport={'width': 1280, 'height': 800}, locale='zh-CN'), '#/me/help', color_scheme='dark', reduced_motion='reduce')
        pg.click('#meMore'); pg.wait_for_selector('#sheetCard #meTour', timeout=4000); pg.click('#meTour')
        st = shown(pg)
        steps = tour_run_tour(pg, 'desktop-dark', shots=True) if st else []
        lum = (lambda c: sum(int(x) for x in re.findall(r'\d+', c)[:3]) / 3)(st['bg']) if st else 255
        check(dev, '1280 px, dark: ten steps, each button on screen, no sideways scroll; the last 「看完了」',
              [x['title'] for x in steps] == INTRO_PLACES and all(x['inside'] and not x['wide'] for x in steps) and steps[-1]['next'] == '看完了', [(x['title'], x['inside'], x['wide'], x['next']) for x in steps])
        check(dev, 'dark: dark too; reduced motion: nothing glides, and on 底下五个地方 no place is marked',
              lum < 90 and float(st['motion'].rstrip('s') or 1) < 0.01 and bool(steps) and steps[0]['pill'] == '0', st and (st['bg'], st['motion'], steps and steps[0]['pill']))
        pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
        check(dev, 'Escape closes it', pg.query_selector('.intro') is None)
        ctx.close()
        # Guest preview: a public recording only. No study player, synthesis or saved goal.
        for lang in ('zh', 'en'):
            ctx = browser.new_context(**small, service_workers='block')
            if lang == 'en':
                ctx.add_init_script(EN_ONCE)
            pg = ctx.new_page()
            pg.on('pageerror', lambda e: errs.append(str(e)))
            calls = []

            def sample_home(route):
                data = route.fetch().json()
                data['guest_sample'] = {'id': data['today'][0]['id'], 'voice': 'us-f', 'version': 'sample'}
                route.fulfill(json=data)

            pg.route('**/api/next/home*', sample_home)
            pg.route('**/api/next/tts*', lambda r: (calls.append('tts'), r.abort()))
            def sample_audio(route):
                calls.append('recording')
                if lang == 'en':
                    return route.abort()
                buf = io.BytesIO()
                with wave.open(buf, 'wb') as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(bytes(160000))
                route.fulfill(body=buf.getvalue(), content_type='audio/wav')

            pg.route('**/audio/us-f/*.mp4?v=sample', sample_audio)
            pg.set_default_timeout(6000)
            pg.add_init_script("const A = window.Audio; window.Audio = class extends A { constructor() { super(); window.sampleAudio = this; } };")
            pg.goto(BASE + '/#/')
            shown(pg, 8000)
            preview = pg.locator('[data-intro="sample"]')
            play = pg.locator('[data-intro="play"]')
            check(dev, lang + ' guest preview offered', preview.inner_text() == ('先听一篇' if lang == 'zh' else 'Try listening'))
            preview.click()
            pg.screenshot(path=str(OUT / f'intro-preview-{lang}.png'))
            check(dev, lang + ' preview waits for Play', not calls and play.inner_text() == ('播放全文' if lang == 'zh' else 'Play all'))
            pg.click('[data-intro="close-sample"]')
            check(dev, lang + ' back to the same setup without starting', preview.is_visible() and not calls)
            preview.click()
            play.click()
            if lang == 'zh':
                for _ in range(40):
                    if pg.evaluate('window.sampleAudio.currentTime > 0'):
                        break
                    pg.wait_for_timeout(100)
                check(dev, 'second click plays recorded audio', pg.evaluate('window.sampleAudio.currentTime > 0'))
                pg.keyboard.press('Escape')
                check(dev, 'Escape stops playback and restores focus', pg.evaluate("sampleAudio.paused && document.activeElement.dataset.intro === 'sample'"))
            play.wait_for(state='hidden', timeout=4000)
            if lang == 'en':
                check(dev, 'audio error is visible inside the welcome dialog', 'Audio unavailable' in pg.inner_text('.intro-sample'))
            check(dev, lang + ' recording or playback failure leaves setup available without synthesis',
                  calls == ['recording'] and pg.is_enabled(INTRO_NEXT) and not pg.evaluate("localStorage.getItem('flow-next-guest')"), calls)
            nxt(pg)
            check(dev, lang + ' goal choices still available', pg.is_visible('.intro-step.cur [data-ig="work"]'))
            ctx.close()

        ctx = browser.new_context(**small)
        ctx.add_cookies([PHASE1_COOKIE, {'name': 'flow_session', 'value': CFG['learners']['tour']['token'], 'url': BASE}])
        pg = ctx.new_page()
        pg.route('**/api/next/tour', lambda r: r.fulfill(json={'learner': True, 'teacher': False}))
        pg.goto(BASE + '/#/')
        shown(pg, 8000)
        nxt(pg)
        pg.wait_for_timeout(800)
        check(dev, 'beta first task has a coach ring', pg.is_visible('#view a.one-go:visible, #view a.one-start:visible') and pg.is_visible('.coach-ring'))
        ctx.close()

        # a guest's first opening: 欢迎, then the choices one at a time; they are saved as the one-page form saves them
        ctx, pg = open_(None, small)
        hello = shown(pg, 8000)
        check(dev, 'a guest\'s first opening: 欢迎 over the start page, with 开始 and 注册账号 / 已有账号？登录 side by side',
              bool(hello) and pg.evaluate('location.hash') == '#/welcome' and hello['title'] == '欢迎来到语流' and hello['next'] == '开始' and hello['acct'] == ['注册账号', '已有账号？登录']
              and not hello['bar'] and not hello['back'], hello)
        if hello:
            nxt(pg); g0 = pg.evaluate(INTRO_JS)
            pg.click('[data-ig="exam"]'); pg.wait_for_timeout(150); g1 = pg.evaluate(INTRO_JS)
            pg.click('[data-ie="cet4"]'); pg.wait_for_timeout(150); g2 = pg.evaluate(INTRO_JS)
            check(dev, '学英语为了什么: 下一步 waits for a goal, and with 考试 for the exam', g0['title'] == '你学英语主要为了什么？' and g0['dis'] and g1['dis'] and not g2['dis'], (g0, g1['dis'], g2['dis']))
            nxt(pg)
            # 想达到什么水平, then 一周几天、每天多久 (and the exam's date) on a step of their own: one step had no room for them on a small phone
            aim = pg.evaluate("() => [...document.querySelectorAll('.intro-step.cur [data-it]')].filter(b => !b.querySelector('.rec').hidden).map(b => b.dataset.it)")
            nxt(pg)
            aim = [aim, pg.evaluate("() => [...document.querySelectorAll('.intro-step.cur [data-id][aria-checked=true]')].map(b => b.dataset.id)")]
            check(dev, '想达到什么水平: 四级 suggests B1, an exam 5 days a week', aim == [['B1'], ['5']], aim)
            # 每天大概多久: none chosen until tapped; with an exam, its date (optional) under it
            pick = pg.evaluate("() => [[...document.querySelectorAll('.intro-step.cur [data-im][aria-checked=true]')].length, !document.querySelector('.intro-step.cur .intro-date').hidden]")
            pg.click('.intro-step.cur [data-im="20"]'); pg.wait_for_timeout(150)
            check(dev, '每天大概多久: nothing chosen at first; 考试日期 asked with an exam', pick == [0, True], pick)
            nxt(pg); pg.wait_for_function("() => location.hash === '#/'", timeout=6000); pg.wait_for_timeout(500)
            kept = pg.evaluate("(g => g && [g.goals, g.exam, g.target, g.weekly_goal, g.minutes])(JSON.parse(localStorage.getItem('flow-next-guest') || 'null'))")
            after = pg.evaluate(INTRO_JS)
            check(dev, 'saved as the one-page form saves them (and 20 minutes), then 都设好了 over 今日, the places offered (no way back to the choices)',
                  kept == [['exam'], 'cet4', 'B1', 5, 20] and after and after['title'] == INTRO_READY and not after['back'] and after['acct'] == [INTRO_PLACES_BTN], (kept, after))
            pg.click('.intro [data-intro=skip]'); pg.wait_for_timeout(500); pg.reload(wait_until='load'); settle(pg); pg.wait_for_timeout(1500)
            check(dev, 'a guest\'s 跳过: kept on this phone, not shown again', pg.query_selector('.intro') is None and pg.evaluate("localStorage.getItem('flow-intro')") == '"skip"'
                  and pg.query_selector('#view .hello') is not None)
            go(pg, '#/me'); line = pg.text_content('#view .me-head .me-line') or ''
            check(dev, '我的 says the minutes chosen there and the exam: 每天 20 分钟 · 四级', '每天 20 分钟' in line and '四级' in line, line)
        ctx.close()
        ctx, pg = open_(None, small)
        if shown(pg, 8000):
            pg.keyboard.press('Escape'); pg.wait_for_timeout(500)
        check(dev, '跳过 on 欢迎: the one-page start form under it, as before', pg.query_selector('.intro') is None and pg.evaluate('location.hash') == '#/welcome'
              and pg.query_selector('#wgGo') is not None)
        ctx.close()
        # an older account (made before the tour): never
        ctx, pg = open_('phone', small)
        check(dev, 'an older account never sees it', shown(pg, 2500) is None and due(pg) == {'learner': False, 'teacher': False})
        ctx.close()
        # a 老师账号: three steps on 我的班级, 跳过 ends it for good
        ctx, pg = open_('tour-teacher', small)
        t1 = shown_t(pg)
        pg.screenshot(path=str(OUT / 'tour-teacher-1.png'))
        tnew = pg.evaluate("() => { const r = document.getElementById('tNew').getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width)]; }") if t1 else None
        check(dev, '老师账号: its own tour on 我的班级, step 1 at 「新建班级」',
              bool(t1) and t1['title'] == '建一个班' and t1['n'] == '第 1 步，共 3 步' and tnew and abs(t1['hole'][0] + 6 - tnew[0]) <= 2 and abs(t1['hole'][2] - 12 - tnew[2]) <= 2 and t1['inside'], (t1, tnew))
        t2 = None
        if t1:
            pg.click('.tour [data-tour=next]'); pg.wait_for_timeout(350); t2 = pg.evaluate(TOUR_JS)
            pg.screenshot(path=str(OUT / 'tour-teacher-2.png'))
        check(dev, '老师账号, no class yet: step 2 says where the 6-digit code will be, mid-screen',
              bool(t2) and t2['title'] == '把邀请码发给学生' and '建好班以后' in t2['text'] and t2['hole'][2] == 0 and t2['inside'], t2)
        if t2:
            pg.click('.tour [data-tour=skip]'); pg.wait_for_timeout(300)
        pg.goto(BASE + '/#/', wait_until='load'); settle(pg)
        check(dev, '老师账号: 跳过 ends it for good', shown_t(pg, 2500) is None and due(pg) == {'learner': False, 'teacher': False})
        ctx.close()
        check(dev, 'no page errors', not errs, errs[:3])
    finally:
        browser.close()


def a11y_run(pw):
    dev = 'a11y'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    try:
        found = {}
        me = CFG['learners']['a11y']
        # 主题色 (07-accent.js): every page in both accents, light and dark; the accent is kept with the account, so it is set there
        for accent, theme in (('green', 'light'), ('green', 'dark'), ('indigo', 'light'), ('indigo', 'dark')):
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', color_scheme=theme, bypass_csp=True)
            ctx.add_cookies([{'name': 'flow_session', 'value': me['token'], 'url': BASE}])
            ctx.request.post(BASE + '/api/next/accent', data={'accent': accent}, headers={'X-CSRF-Token': me['csrf']})
            pg = ctx.new_page(); pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
            if accent != 'green':
                check(dev, f'主题色: {accent} is drawn ({theme})', pg.evaluate("document.documentElement.dataset.accent") == accent, pg.evaluate("document.documentElement.dataset.accent"))
            for p in PAGES:
                go(pg, p); pg.wait_for_timeout(250)
                for kind, items in pg.evaluate(A11Y_JS).items():
                    for x in items:
                        found.setdefault((kind, theme, accent), []).append(f'{p}: {x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)}')
            if accent != 'green':
                ctx.request.post(BASE + '/api/next/accent', data={'accent': 'green'}, headers={'X-CSRF-Token': me['csrf']})
            if theme == 'light' and accent == 'green':
                # a sheet is a dialog with a title, and the focus goes into it
                go(pg, '#/me'); pg.click('#meVoice')
                # openSheet moves the focus in 30 ms after drawing it (02-shell.js): wait for that, up to 2 s, instead of a
                # fixed 200 ms that a busy runner overran once (main 49d610b, 2026-11-24); a focus that never moves in still fails
                try:
                    pg.wait_for_function("() => !document.getElementById('sheet').hidden && document.getElementById('sheetCard').contains(document.activeElement)", timeout=2000)
                except Exception:
                    pass  # the check below says what was there
                dlg = pg.evaluate("""() => { const c = document.getElementById('sheetCard'), t = document.getElementById(c.getAttribute('aria-labelledby'));
                  return [c.getAttribute('role'), c.getAttribute('aria-modal'), !!(t && t.textContent.trim()), c.contains(document.activeElement)]; }""")
                check(dev, 'a sheet is a modal dialog with its title, and the focus moves into it', dlg == ['dialog', 'true', True, True], dlg)
                pg.evaluate("document.querySelector('#sheet [data-close]').click()")
                # right and wrong answers: a mark as well as a colour
                go(pg, f'#/m/{PID}/check'); pg.wait_for_selector('#pane .q', timeout=6000)
                pg.query_selector_all('#pane .q .ans')[-1].click(); pg.wait_for_selector('#chkGo', timeout=6000); pg.wait_for_timeout(250)
                marks = pg.evaluate("""() => ['.ans.right', '.ans.wrong'].map(s => { const e = document.querySelector(s); return e ? getComputedStyle(e, '::after').content : null; })""")
                live = pg.evaluate("[...document.querySelectorAll('#pane .fb')].every(f => f.getAttribute('aria-live') === 'polite')")
                check(dev, 'right and wrong answers carry ✓ and ✗, not only green and red, and the result is announced', marks[0] == '"✓"' and marks[1] in ('"✗"', None) and live, (marks, live))
                cdp = ctx.new_cdp_session(pg)
                for vision in ('deuteranopia', 'protanopia'):
                    cdp.send('Emulation.setEmulatedVisionDeficiency', {'type': vision})
                    pg.evaluate("document.querySelector('#pane .q').scrollIntoView()"); pg.wait_for_timeout(200)
                    pg.screenshot(path=str(OUT / f'a11y-{vision}.png'))
                cdp.send('Emulation.setEmulatedVisionDeficiency', {'type': 'none'})
            ctx.close()
        for kind, label in (('unnamed', 'every button and link has a name a screen reader can say'), ('noalt', 'every image has alt text'),
                            ('unlabeled', 'every field has a label (not only a placeholder)'), ('dupid', 'no id is used twice on a page'),
                            ('contrast', 'text contrast meets WCAG AA'), ('lang', 'English is marked lang="en", so it is read with an English voice')):
            for theme in ('light', 'dark'):
                for accent in (('green', 'indigo') if kind == 'contrast' else ('green',)):  # only the colours change with the accent
                    bad = found.get((kind, theme, accent), [])
                    check(dev, f'{label} ({theme}{"" if accent == "green" else ", 主题色 " + accent})', not bad, f'{len(bad)}: ' + ' | '.join(bad[:4]))
    finally:
        browser.close()


# ---- 考试冲刺 (r27): the exam hub, the line on 今日, question-type practice, my exam and its date; five sizes, light and dark
SPRINT_PAGES = ['#/exam', '#/', '#/exam/cet4/banked', '#/exam/cet4/match', '#/exam/ielts/headings', '#/exam/ielts/tfng', '#/exam/tem8/proof',
                '#/exam/gk/seven', '#/exam/ky/cloze', '#/exam/tem4/choice', '#/vocab/plan', '#/mix/exam/cet4']
SPRINT_SIZES = {'phone': (390, 844, True), 'phone-360': (360, 780, True), 'phone-land': (844, 390, True), 'tablet': (820, 1180, True), 'desktop': (1440, 900, False)}


def sprint_run(pw):
    dev = 'sprint'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    tok = CFG['learners']['sprint']['token']

    def context(w, h, touch, theme='light'):
        ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, device_scale_factor=2, locale='zh-CN',
                                  color_scheme=theme, bypass_csp=True)
        ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
        pg = ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
        return ctx, pg, errs

    def pick_all(pg, n):  # gap i takes option i (one option per gap)
        for i in range(n):
            pg.click(f'button.gap[data-gap="{i}"]'); pg.wait_for_selector('#sheetCard [data-pick]'); pg.click(f'#sheetCard [data-pick="{i}"]'); pg.wait_for_timeout(120)
    try:
        # every page at every size: nothing wider than the screen, no squeezed text, controls big enough to tap
        for size, (w, h, touch) in SPRINT_SIZES.items():
            ctx, pg, errs = context(w, h, touch)
            for page in SPRINT_PAGES:
                go(pg, page); pg.wait_for_timeout(250)
                lay = pg.evaluate(LAYOUT_JS, touch)
                check(dev, f'{size} {page}: no sideways scroll, no squeezed text', lay['overflow'] <= 1 and not lay['squeezed'], (lay['overflow'], lay['wide'], lay['squeezed']))
                if touch:
                    check(dev, f'{size} {page}: controls at least 32×32, fields 16px', not lay.get('small') and not lay.get('smallFields'), (lay.get('small'), lay.get('smallFields')))
                if page == '#/' and h > w:  # with 这周进步 on top and the exam line under the title, the next step is still on the first screen
                    b = pg.evaluate("Math.round(document.querySelector('#view .go-next').getBoundingClientRect().bottom)")
                    check(dev, f'{size} 今日: the next-step button is on the first screen', b <= h, (b, h))
                pg.screenshot(path=str(OUT / f"sprint-{size}-{page.strip('#/').replace('/', '_') or 'today'}.png"))
            # the hub at this size: the trend is drawn to the width it has, inside the screen
            go(pg, '#/exam'); pg.wait_for_timeout(300)
            tr = pg.evaluate("""() => { const s = document.querySelector('.trend-chart.big svg'); if (!s) return null; const r = s.getBoundingClientRect();
              return [document.querySelectorAll('.trend-chart.big circle').length, Math.round(r.right) <= innerWidth, document.querySelectorAll('.trend-parts .tp').length]; }""")
            check(dev, f'{size} hub: the score trend has four sets and three parts, inside the screen', tr == [4, True, 3], tr)
            check(dev, f'{size}: no script errors', not errs, errs[:3])
            ctx.close()
        # 练习's 复习单词 (B9's audit 第 1 条): today's new words are said as new, not 「到期」 (this learner: new words,
        # few or no reviews), the dot there while today's words wait; a tip about words says the same
        ctx, pg, errs = context(390, 844, True)
        st = pg.evaluate("fetch('/api/next/home').then(r => r.json())").get('stats') or {}
        go(pg, '#/practice'); pg.wait_for_timeout(400)
        pr = pg.evaluate("""() => { const r = document.querySelector('#view .pc-row[href="#/review"]'), g = document.querySelector('#pSuggest .pc-go');
          return { label: r && r.getAttribute('aria-label'), dot: !!(r && r.querySelector('.pc-dot')), tip: (document.querySelector('#pSuggest .pc-tip-b') || {}).textContent || '', go: g ? g.getAttribute('href') : '' }; }""")
        d, n = st.get('due') or 0, st.get('new') or 0
        want = f'复习单词，{d} 个到期，{n} 个新词' if d and n else f'复习单词，有 {d} 项到期' if d else f'复习单词，今天还有 {n} 个新词' if n else None
        tip_ok = pr['go'] != '#/review' or ('等你复习' in pr['tip'] if d else pr['tip'] == f'今天还有 {n} 个新词')
        check(dev, "练习: 复习单词 says today's new words as new words (not 「到期」), with its dot; a tip about words says the same",
              n > 0 and pr['label'] == want and pr['dot'] and tip_ok, (d, n, pr))
        check(dev, 'no script errors (练习 with new words)', not errs, errs[:3])
        ctx.close()
        # light and dark: contrast, names and labels on the new pages
        for theme in ('light', 'dark'):
            ctx, pg, errs = context(390, 844, True, theme)
            bad = []
            for page in ('#/exam', '#/exam/cet4/banked', '#/exam/ielts/headings', '#/exam/tem8/proof', '#/exam/ielts/tfng'):
                go(pg, page); pg.wait_for_timeout(250)
                for kind, items in pg.evaluate(A11Y_JS).items():
                    bad += [f'{page} {kind}: {x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)}' for x in items]
            check(dev, f'{theme}: contrast, names and labels on the exam pages', not bad, f'{len(bad)}: ' + ' | '.join(bad[:4]))
            pg.screenshot(path=str(OUT / f'sprint-{theme}-tfng.png'))
            ctx.close()

        ctx, pg, errs = context(390, 844, True)
        # the hub
        go(pg, '#/exam'); pg.wait_for_timeout(300)
        hub = pg.evaluate("""() => ({h: document.querySelector('#view h1').textContent, pace: (document.querySelector('.sp-pace') || {}).textContent || '',
          types: [...document.querySelectorAll('#spTypesH ~ .mlist .mrow b')].map(b => b.textContent), start: !!document.getElementById('exStart'),
          note: document.querySelector('#spTypesH + p').textContent})""")
        hub['api'] = pg.evaluate("fetch('/api/next/exam').then(r => r.json()).then(o => o.exams.find(e => e.id === 'cet4').types.map(t => t.title))")  # from the data
        check(dev, 'hub: my exam on top, the pace said plainly, two question types labelled original, the full set',
              hub['h'] == '大学英语四级' and '背词节奏：跟不上' in hub['pace'] and '每天 40 个' in hub['pace'] and hub['types'] == hub['api'] + ['阅读一篇']
              and hub['start'] and '不是真题' in hub['note'], hub)
        pg.screenshot(path=str(OUT / 'sprint-hub.png'))
        pg.click('.sp-pace [data-daily]')
        pg.wait_for_function("() => (document.querySelector('.sp-pace') || {}).textContent && document.querySelector('.sp-pace').textContent.includes('现在每天 40 个')", timeout=6000)
        check(dev, 'hub: one tap sets the suggested number of new words a day', True)
        # 今日: one line under the plan's title; in the last four weeks the plan has the exam's set and its grammar points
        go(pg, '#/'); pg.wait_for_timeout(300)
        t = pg.evaluate("""() => ({line: (document.querySelector('.today-plan .sprint-line') || {}).textContent || '',
          steps: [...document.querySelectorAll('.today-plan .tv-step, .today-plan .tv-row')].map(a => a.getAttribute('href'))})""")
        # the days left to the seeded exam date, counted in China time now: 19, or 18 once a run has crossed midnight there
        import datetime
        left = (datetime.date.fromisoformat(CFG['sprint_day']) - datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date()).days
        check(dev, f'今日: 「四级 还有 {left} 天」 under the title; the plan has the exam set and 考点语法',
              '四级' in t['line'] and f'还有 {left} 天' in t['line'] and '#/exam/cet4' in t['steps'] and '#/mix/exam/cet4' in t['steps'], t)
        go(pg, '#/mix/exam/cet4'); pg.wait_for_selector('#mixQ .ans', timeout=6000)
        check(dev, "考点语法: a mixed round on the exam's points", '考点语法' in (pg.text_content('#view .kicker') or ''), pg.text_content('#view .kicker'))
        # 选词填空: a gap opens the options, one option fills one gap (picked again, it moves), then every answer with its reason
        go(pg, '#/exam/cet4/banked'); pg.wait_for_selector('button.gap', timeout=6000)
        pg.click('button.gap[data-gap="0"]'); pg.wait_for_selector('#sheetCard [data-pick]'); pg.click('#sheetCard [data-pick="0"]'); pg.wait_for_timeout(200)
        first = pg.text_content('button.gap[data-gap="0"] .gv')
        pg.click('button.gap[data-gap="1"]'); pg.wait_for_selector('#sheetCard [data-pick]')
        note = pg.text_content('#sheetCard [data-pick="0"]') or ''
        pg.screenshot(path=str(OUT / 'sprint-banked-sheet.png'))
        pg.click('#sheetCard [data-pick="0"]'); pg.wait_for_timeout(200)
        moved = (pg.text_content('button.gap[data-gap="0"] .gv'), pg.text_content('button.gap[data-gap="1"] .gv'))
        check(dev, '选词填空: a picked option fills its gap, and picked for another gap it moves there',
              first.startswith('A.') and '已用在第 1 空' in note and moved[0] == '＿＿＿' and moved[1].startswith('A.'), (first, note[-12:], moved))
        pick_all(pg, 10)
        used = pg.evaluate("document.querySelectorAll('.xt-banklist li.used').length")
        pg.click('#xtDone'); pg.wait_for_selector('.xt .pit', timeout=6000)
        res = pg.evaluate("""() => ({h: document.querySelector('#view h1').textContent, n: document.querySelectorAll('.xt .pit').length,
          why: [...document.querySelectorAll('.xt .pit .tiny')].every(x => x.textContent.trim().length > 4)})""")
        check(dev, '选词填空: ten gaps marked used, handed in, ten answers each with its reason', used == 10 and '题做对' in res['h'] and res['n'] == 10 and res['why'], (used, res))
        pg.screenshot(path=str(OUT / 'sprint-banked-result.png'))
        # the other kinds: the first choice everywhere, handed in
        for page, n in (('#/exam/cet4/match', 10), ('#/exam/ielts/tfng', 7), ('#/exam/tem4/choice', 10), ('#/exam/ky/cloze', 10), ('#/exam/cet4/reading', None)):
            go(pg, page); pg.wait_for_selector('.xt-q', timeout=6000)
            n = n or pg.evaluate("document.querySelectorAll('.xt-q').length")  # 阅读一篇 (考试小练): as many as the passage has, 2–4
            mark = pg.evaluate("({ line: (m => m ? m.textContent + ' ' + m.title : '')(document.querySelector('.xt .ai-line .ai-mark')), tag: !!document.querySelector('.xt .row .ai-mark') })")
            check(dev, f'{page}: no AI mark (marks off)', not mark['tag'] and mark['line'] == '', mark)
            pg.evaluate("() => document.querySelectorAll('.xt-q').forEach(q => q.querySelector('.ans').click())")
            pg.click('#xtDone'); pg.wait_for_selector('.xt .pit', timeout=6000)
            got = pg.evaluate("document.querySelectorAll('.xt .pit').length")
            check(dev, f'{page}: answered and handed in, {n} answers explained', got == n, got)
        go(pg, '#/exam/tem8/proof'); pg.wait_for_selector('.xw', timeout=6000)
        pg.click('.xt-line[data-q="0"] .xw[data-w="1"]'); pg.wait_for_timeout(100)
        pressed = pg.get_attribute('.xt-line[data-q="0"] .xw[data-w="1"]', 'aria-pressed')
        pg.evaluate("() => document.querySelectorAll('.xt-line').forEach(l => l.querySelector('.xw').click())")
        pg.click('#xtDone'); pg.wait_for_selector('.xt .pit', timeout=6000)
        fix = pg.text_content('.xt .pit') or ''
        check(dev, '改错: a tapped word is marked, and the result gives each correction', pressed == 'true' and '→' in fix, (pressed, fix[:60]))
        go(pg, '#/exam/ielts/headings'); pg.wait_for_selector('button.gap', timeout=6000)
        pick_all(pg, pg.evaluate("document.querySelectorAll('button.gap').length"))
        pg.click('#xtDone'); pg.wait_for_selector('.xt .pit', timeout=6000)
        check(dev, '段落标题匹配: every paragraph gets a heading, then the answers', pg.evaluate("document.querySelectorAll('.xt .pit').length") == 7)
        go(pg, '#/exam'); pg.wait_for_timeout(300)
        last = pg.evaluate("[...document.querySelectorAll('#spTypesH ~ .mlist .mrow .tiny')].map(x => x.textContent)")
        check(dev, 'hub: the question types show the last result', any('上次' in x for x in last), last)
        # 我的 → 我的考试: another exam and date; 考试练习 and 背词计划 follow
        go(pg, '#/me'); pg.click('#meExam'); pg.wait_for_selector('#egSave')
        pg.click('#sheetCard [data-exam="ielts"]')
        checked = pg.get_attribute('#sheetCard [data-exam="ielts"]', 'aria-checked')
        import datetime
        china = lambda: datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date()  # exam days are counted there
        exam_day = china() + datetime.timedelta(days=60)
        pg.fill('#egIn', exam_day.isoformat())
        pg.click('#egSave'); pg.wait_for_function("() => document.getElementById('sheet').hidden", timeout=6000); settle(pg)
        val = pg.text_content('#meExamV') or ''
        go(pg, '#/exam'); h1 = pg.text_content('#view h1')
        go(pg, '#/vocab/plan'); pg.wait_for_timeout(300)
        plan = pg.evaluate("""() => ({on: [...document.querySelectorAll('#goal [aria-pressed=true]')].map(x => x.textContent), row: !document.getElementById('pxRow').hidden,
          hint: document.getElementById('pxHint').textContent})""")
        left = (exam_day - china()).days  # 60, or 59 once the run has crossed midnight in China
        check(dev, f'我的考试: 雅思 in {left} days; 我的, 考试练习 and 背词计划 all follow',
              checked == 'true' and '雅思' in val and h1 == '雅思' and plan['on'] == ['雅思'] and plan['row'] and f'离考试还有 {left} 天' in plan['hint'], (checked, val, h1, plan))
        # a device a few days off China's date (another time zone, a clock set wrong): 背词计划 still counts from China's
        # today, and both exam date fields start there
        for off in (-3, 3):
            for _ in range(2):  # read again if China's midnight passed while the pages were being read
                day = china()
                ctx2, other, errs2 = context(390, 844, True)  # its own context: a fixed clock holds for all of one
                other.clock.set_fixed_time(time.time() + off * 86400)
                other.goto(BASE + '/#/vocab/plan'); other.reload(wait_until='load'); other.wait_for_selector('#pxRow:not([hidden])', state='attached', timeout=8000); other.wait_for_timeout(300)
                seen = other.evaluate("() => ({hint: document.getElementById('pxHint').textContent, min: document.getElementById('pxDate').min, device: new Date().toLocaleDateString('sv-SE')})")
                go(other, '#/me'); other.click('#meExam'); other.wait_for_selector('#egSave')
                seen['sheet'] = other.get_attribute('#egIn', 'min')
                go(other, '#/welcome/edit'); other.wait_for_selector('#wgDateIn', state='attached')
                seen['goals'] = other.get_attribute('#wgDateIn', 'min'); ctx2.close()
                if day == china():
                    break
            left, today = (exam_day - china()).days, china().isoformat()
            check(dev, f'背词计划 on a device {abs(off)} days {"behind" if off < 0 else "ahead"}: the days left and the date fields follow China',
                  f'离考试还有 {left} 天' in seen['hint'] and seen['min'] == seen['sheet'] == today and seen['device'] != today
                  # 学习目标和水平 works its first day out on the device (China's time zone): the device's own wrong day here
                  and seen['goals'] == (china() + datetime.timedelta(days=off)).isoformat() and not errs2, (seen, left, today, errs2[:2]))
        pg.evaluate("document.getElementById('goal').scrollIntoView()"); pg.wait_for_timeout(200)
        pg.screenshot(path=str(OUT / 'sprint-plan.png'))
        check(dev, 'no script errors in the flows', not errs, errs[:3])
        ctx.close()
    finally:
        browser.close()


def about_run(pw):
    """认识语流 (/about), the introduction page: on every device and at 360 px, light and dark, under the page's own CSP:
    nothing scrolls sideways, every part comes in as it is scrolled to, the screenshots load, no errors; then the demos
    (tap a word, the word-book shelf, the questions), the ways in from the learning site, and the page with less motion
    (screen readers, contrast)."""
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    sizes = {**DEVICES, 'phone-360': dict(viewport={'width': 360, 'height': 780}, is_mobile=True, has_touch=True, device_scale_factor=2)}
    try:
        for dev, opts in sizes.items():
            for theme in ('light', 'dark'):
                tag = f'about-{dev}-{theme}'
                ctx = browser.new_context(**opts, locale='zh-CN', color_scheme=theme)
                pg = ctx.new_page(); errors, bad = [], []
                pg.on('pageerror', lambda e: errors.append(str(e)))
                pg.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
                pg.on('response', lambda r: bad.append(f'{r.status} {r.url}') if r.status >= 400 else None)
                pg.goto(BASE + '/about', wait_until='networkidle')
                vh, y, wide = opts['viewport']['height'], 0, []
                while y < pg.evaluate('document.scrollingElement.scrollHeight'):
                    pg.evaluate(f'window.scrollTo(0, {y})'); pg.wait_for_timeout(110)
                    wide.append(pg.evaluate('document.scrollingElement.scrollWidth - innerWidth'))
                    y += int(vh * 0.6)
                pg.wait_for_timeout(1400)
                check(tag, 'no sideways scrolling anywhere on the page', max(wide) <= 0, max(wide))
                left = pg.evaluate("[...document.querySelectorAll('.rv')].filter(e => !e.classList.contains('in')).map(e => e.className)")
                check(tag, 'every part came in as it was scrolled to', not left, left[:4])
                imgs = pg.evaluate("[...document.images].filter(i => i.getClientRects().length && !(i.complete && i.naturalWidth)).map(i => i.currentSrc || i.src)")
                check(tag, 'every screenshot on the page has loaded', not imgs, imgs[:4])
                dark_pics = pg.evaluate("[...document.images].filter(i => i.getClientRects().length && i.closest('picture')).every(i => /-d\\.jpg/.test(i.currentSrc) === matchMedia('(prefers-color-scheme: dark)').matches)")
                check(tag, 'the screenshots follow light and dark', dark_pics)
                check(tag, 'no page errors, CSP refusals or failed requests', not errors and not bad, errors[:3] + bad[:3])
                pg.evaluate('window.scrollTo(0, 0)'); pg.wait_for_timeout(300)
                pg.screenshot(path=str(OUT / f'{tag}.jpg'), type='jpeg', quality=60, full_page=True)
                if theme == 'light':
                    pg.evaluate("document.getElementById('lookup').scrollIntoView()"); pg.wait_for_timeout(600)
                    pg.click('#demoSentence .wd[data-k="roar"]'); pg.wait_for_timeout(250)
                    roar = pg.evaluate("[document.getElementById('lcWord').textContent, !!document.querySelector('#lcSrc mark')]")
                    pg.click('#demoSentence .wd[data-k="drains"]'); pg.wait_for_timeout(250)
                    drain = pg.evaluate("[document.getElementById('lcWord').textContent, document.getElementById('lcPh').textContent]")
                    check(tag, 'tapping a word in the demo shows its dictionary entry (drains → drain, 原形)', roar == ['roar', True] and drain[0] == 'drain' and '原形 drain' in drain[1], (roar, drain))
                    pg.evaluate("document.getElementById('books').scrollIntoView()"); pg.wait_for_timeout(300)
                    pg.click('#shelfTabs .tab:has-text("英语专业")'); pg.wait_for_timeout(400)
                    shelf = pg.evaluate("document.getElementById('shelfPanel').innerText + ' | ' + document.getElementById('shelfBasis').innerText")
                    check(tag, 'the word-book shelf switches groups and says 专四、专八 are not official lists', '专四词汇' in shelf and '6,161' in shelf and '不是官方词表' in shelf, shelf[:160])
                    pg.click('#faq .qa:first-child summary'); pg.wait_for_timeout(600)
                    check(tag, 'a question opens', pg.evaluate("document.querySelector('#faq .qa').open"))
                    # 一分钟看懂语流: plays by itself once on screen, a bar jumps to its part, the button pauses
                    pg.evaluate("document.getElementById('fmStage').scrollIntoView({block: 'center', behavior: 'instant'})"); pg.wait_for_timeout(1600)
                    t1 = pg.evaluate("document.getElementById('fmTime').textContent"); pg.wait_for_timeout(1200)
                    t2 = pg.evaluate("document.getElementById('fmTime').textContent")
                    check(tag, 'the one-minute film plays by itself once it is on screen', t1 != t2 and pg.evaluate("document.getElementById('fmPlayL').textContent") == '暂停', (t1, t2))
                    pg.click('#fmCh .fm-cb:nth-child(2)'); pg.wait_for_timeout(500)
                    now = pg.evaluate("[document.getElementById('fmNow').textContent, document.querySelector('.fm-sc[data-seg=daily]').classList.contains('on')]")
                    # The button pauses it. Playwright scrolls the button into view before clicking; on a phone held sideways
                    # that scroll could take the film under half on screen, the page paused it by itself, and the click then
                    # played it again (2026-12-02, #617: 0:38 kept moving). So: the button in view first, the film settled
                    # and playing, then the click, then the time must hold.
                    pg.evaluate("document.getElementById('fmPlay').scrollIntoView({block: 'nearest', behavior: 'instant'})"); pg.wait_for_timeout(400)
                    if pg.evaluate("document.getElementById('fmPlayL').textContent") != '暂停':
                        pg.click('#fmPlay'); pg.wait_for_function("document.getElementById('fmPlayL').textContent === '暂停'", timeout=5000)
                    pg.click('#fmPlay')
                    pg.wait_for_function("document.getElementById('fmPlayL').textContent !== '暂停'", timeout=5000); pg.wait_for_timeout(300)
                    t3 = pg.evaluate("document.getElementById('fmTime').textContent"); pg.wait_for_timeout(1000)
                    check(tag, 'a bar under the film jumps to its part (2 · 每天一篇) and the button pauses it', now == ['2 / 8 · 每天一篇', True] and t3 == pg.evaluate("document.getElementById('fmTime').textContent"), (now, t3))
                    if dev == 'desktop':
                        pg.evaluate("document.querySelector('.step[data-step=\"2\"]').scrollIntoView({block: 'center', behavior: 'instant'})"); pg.wait_for_timeout(900)
                        on = pg.evaluate("[document.querySelector('.layer.on') && document.querySelector('.layer.on').dataset.i, getComputedStyle(document.querySelector('.stage-in')).position]")
                        check(tag, 'the phone beside the four steps follows the step being read', on == ['2', 'sticky'], on)
                ctx.close()
        # the ways in from the learning site, as a first-time guest
        ctx = browser.new_context(**DEVICES['phone'], locale='zh-CN')
        pg = ctx.new_page(); pg.goto(BASE + '/#/welcome', wait_until='networkidle'); settle(pg)
        pg.wait_for_selector('.intro.in', timeout=8000)
        check('about', 'a first visit gets 新手引导 v2, which says what the line to 认识语流 under the starting questions said (the line is gone)',
              pg.query_selector('#view a[href="/about"]') is None)
        pg.keyboard.press('Escape'); pg.wait_for_timeout(400)
        pg.goto(BASE + '/#/me/help'); settle(pg)
        pg.click('#meMore'); pg.wait_for_selector('#sheetCard a.grow[href="/about"]', timeout=4000)  # 简洁化: in 帮助 → 更多
        check('about', '我的 → 帮助 → 更多 has 认识语流', pg.query_selector('#sheetCard a.grow[href="/about"]') is not None)
        pg.evaluate("document.querySelector('#sheet [data-close]').click()")
        pg.goto(BASE + '/#/about'); pg.wait_for_url('**/about', timeout=6000)
        check('about', '#/about (the guide links there) opens the page', pg.url.endswith('/about'))
        pg.click('a[href="/#/join"]'); pg.wait_for_selector('#sheetCard', timeout=8000); pg.wait_for_timeout(400)
        sheet = pg.evaluate("[document.getElementById('sheetTitle') && document.getElementById('sheetTitle').textContent, location.hash]")
        check('about', '「注册账号」 opens the learning site with the sign-up sheet', sheet[0] == '注册语流' and sheet[1] in ('#/', '#/welcome'), sheet)
        ctx.close()
        # less motion: everything is there at once; names, alt text, contrast and lang in both themes
        found = {}
        for theme in ('light', 'dark'):
            ctx = browser.new_context(**DEVICES['phone'], locale='zh-CN', color_scheme=theme, reduced_motion='reduce')
            pg = ctx.new_page(); pg.goto(BASE + '/about', wait_until='networkidle'); pg.wait_for_timeout(300)
            shown = pg.evaluate("[...document.querySelectorAll('.rv, .display .w')].every(e => getComputedStyle(e).opacity === '1')")
            check('about', f'with less motion every part is shown at once ({theme})', shown)
            pg.evaluate("document.getElementById('fmStage').scrollIntoView({block: 'center', behavior: 'instant'})"); pg.wait_for_timeout(1500)
            still = pg.evaluate("[document.getElementById('fmPlayL').textContent, document.getElementById('fmNow').textContent, document.querySelector('.fm-sc[data-seg=speak]').classList.contains('on')]")
            check('about', f'with less motion the film does not play by itself and shows the café conversation ({theme})', still == ['播放', '6 / 8 · 口语情景', True], still)
            for kind, items in pg.evaluate(A11Y_JS).items():
                found.setdefault((kind, theme), []).extend(items)
            ctx.close()
        # the film's recording view: the stage alone, the long and short cuts, and only the words the server allows
        ctx = browser.new_context(viewport={'width': 1280, 'height': 720}, locale='zh-CN')
        pg = ctx.new_page()
        pg.goto(BASE + '/about?record=1&cut=long', wait_until='networkidle')  # the test server reads with the server voice, not on 百炼
        rec = pg.evaluate("""(() => { const said = FILM.caps.map(c => c[2]).join(' ');
          return [Math.round(FILM.dur * 100) / 100, FILM.segs.map(s => s.id).join(' '), getComputedStyle(document.getElementById('fmStage')).position,
                  /AI 朗读|AI 估计|AI 扮演|一两秒|更像真人/.test(said), /查词|配了图/.test(said)]; })()""")
        check('about', 'the film records: one cut of 73.9 s in 8 parts, the stage fills the window, no 「AI …」 label or server-dependent wording in the captions',
              rec == [73.9, 'open daily lookup images words speak exam end', 'fixed', False, True], rec)
        ctx.close()
        for kind, label in (('unnamed', 'every button and link has a name'), ('noalt', 'every image has alt text'), ('dupid', 'no id is used twice'),
                            ('contrast', 'text contrast meets WCAG AA'), ('lang', 'English is marked lang="en"')):
            for theme in ('light', 'dark'):
                items = [x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in found.get((kind, theme), [])]
                check('about', f'{label} ({theme})', not items, f'{len(items)}: ' + ' | '.join(items[:4]))
    finally:
        browser.close()


# ---- 这周进步 (r27): the card at the top of 今日 on phones (390 and 360 px), a phone held sideways, a tablet and a
# computer, in light and dark; its details; the three lines after a text; 每周进度邮件 in 我的; the mail's link
# 调整顺序: hold a tile by its middle and drag it a little; the lifted tile's middle against the pointer (it must stay
# under the finger: a page's entry animation left on the grid once moved it off by the grid's distance from the corner)
def drag_tile(pg, k, to):
    b = pg.locator(f'#tvGrid .tv-tile[data-k="{k}"]').bounding_box()
    x0, y0 = b['x'] + b['width'] / 2, b['y'] + b['height'] / 2
    x1, y1 = to if isinstance(to, tuple) else (to['x'] + to['width'] / 2, to['y'] + to['height'] / 2)
    pg.mouse.move(x0, y0); pg.mouse.down()
    for i in range(1, 11):
        pg.mouse.move(x0 + (x1 - x0) * i / 10, y0 + (y1 - y0) * i / 10); pg.wait_for_timeout(16)
    c = pg.evaluate("() => { const t = document.querySelector('#tvGrid .tv-tile.lift'); if (!t) return null; const r = t.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
    lifted = pg.evaluate("[!!document.querySelector('#tvGrid .tv-tile.lift'), !!document.querySelector('#tvGrid .tv-slot')]")
    return lifted, (None if c is None else round(max(abs(c[0] - x1), abs(c[1] - y1)), 1))


PROGRESS_SIZES = {'phone-390': (390, 844), 'phone-360': (360, 780), 'phone-land': (844, 390), 'tablet': (820, 1180), 'desktop': (1440, 900)}
# 今日 (r39, the user's picks 2026-11-26, B9's v3): 这周, 今天的计划, then the rest under 还有时间的话 (列表), or the same
# order as cards side by side, 今天的计划 in the middle (卡片). The greeting has the 列表 | 卡片 switch.
WEEK_JS = r"""() => {
  const c = document.getElementById('weekCard'); if (!c) return null;
  const r = el => el.getBoundingClientRect();
  const rgb = s => (s.match(/[\d.]+/g) || []).slice(0, 3).map(Number);
  const lum = s => { const [R, G, B] = rgb(s).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); }); return .2126 * R + .7152 * G + .0722 * B; };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
  const bg = getComputedStyle(c).backgroundColor, sub = c.querySelector('.tv-sub');
  const t = e => e.textContent.replace(/\u00a0/g, ' ').trim();  // a number and its word joined by a no-break space (numGlue)
  return { title: t(c.querySelector('.tv-hd b')), sub: sub ? t(sub) : '', days: c.querySelectorAll('.tv-days i').length,
    on: c.querySelectorAll('.tv-days i.on').length, inView: r(c).left >= 0 && r(c).right <= innerWidth, oneLine: r(c.querySelector('.tv-hd b')).height < 30,
    surface: bg !== getComputedStyle(document.body).backgroundColor, label: c.getAttribute('aria-label') || '',
    contrast: Math.min(ratio(getComputedStyle(c.querySelector('.tv-hd b')).color, bg), sub ? ratio(getComputedStyle(sub).color, bg) : 21) };
}"""
LIST_JS = r"""() => { const q = s => document.querySelector(s), r = e => e.getBoundingClientRect();
  const tabs = q('.tabs'), cs = tabs && getComputedStyle(tabs), tabTop = tabs && cs.position === 'fixed' && cs.display !== 'none' ? r(tabs).top : innerHeight;
  const blocks = [['week', '#weekCard'], ['plan', '#view .tv-plan'], ['go', '#view .today-plan .go-next'], ['fold', '#view .tv-fold']]
    .map(([k, sel]) => [k, q(sel)]).filter(([, el]) => el).sort((a, b) => r(a[1]).top - r(b[1]).top).map(([k]) => k);
  const go = q('#view .today-plan .go-next'), sw = [...document.querySelectorAll('.greet-row .vt-today [role=radio]')];
  return { order: blocks, goBottom: go ? Math.round(r(go).bottom) : null, goH: go ? Math.round(r(go).height) : 0, tabTop: Math.round(tabTop),
    wide: document.scrollingElement.scrollWidth - innerWidth, old: !!q('#view .line-card, #view .news-card, #view .mine-card'),
    sw: sw.map(b => [b.textContent, b.getAttribute('aria-checked')]), swH: sw.length ? Math.round(r(sw[0]).height) : 0 }; }"""
DECK_JS = r"""() => { const q = s => document.querySelector(s), r = e => e.getBoundingClientRect(), dk = q('#tvDeck'); if (!dk) return null;
  const cards = [...dk.children], mid = innerWidth / 2, side = dk.clientWidth > cards[0].offsetWidth * 1.6;
  // the card being looked at: the one in the middle on a phone; the first whole one from the left when they sit side by side
  const at = side ? cards.findIndex(c => r(c).left >= r(dk).left - 1) : cards.findIndex(c => { const b = r(c); return b.left < mid && b.right > mid; });
  const tabs = q('.tabs'), cs = tabs && getComputedStyle(tabs), tabTop = tabs && cs.position === 'fixed' && cs.display !== 'none' ? r(tabs).top : innerHeight;
  const go = cards[at] && cards[at].querySelector('.go-next');
  return { keys: cards.map(c => c.dataset.card), names: cards.map(c => c.getAttribute('aria-label')), at, dots: document.querySelectorAll('.tv-dots i').length,
    dotOn: [...document.querySelectorAll('.tv-dots i')].findIndex(d => d.classList.contains('on')), role: dk.getAttribute('role'),
    go: go ? [Math.round(r(go).top), Math.round(r(go).bottom), Math.round(r(go).left), Math.round(r(go).right)] : null, tabTop: Math.round(tabTop),
    cardBottom: cards[at] ? Math.round(r(cards[at]).bottom) : null, wide: document.scrollingElement.scrollWidth - innerWidth,
    arrows: [...document.querySelectorAll('.tv-arrow')].filter(a => a.offsetParent !== null).length,
    rest: !!q('#view #mTitle'), snap: getComputedStyle(dk).scrollSnapType, stop: getComputedStyle(cards[0]).scrollSnapStop,
    edit: (q('.tv-under .tv-edit') || { getAttribute: () => null }).getAttribute('href'),
    heights: [...new Set(cards.map(c => c.offsetHeight))], under: q('.tv-under') ? Math.round(r(q('.tv-under')).top) : null }; }"""

SWIPE_SIZES = {'ipad-land': (1180, 820), 'ipad-mini-land': (1133, 744), 'phone': (390, 844)}
SWIPE_AT = """([x, y, dx, dy]) => {
  const el = document.elementFromPoint(x, y) || document.documentElement;  // a finger's touches go to what is under it
  const mk = (type, X, Y) => { const t = new Touch({ identifier: 1, target: el, clientX: X, clientY: Y });
    el.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: type === 'touchend' ? [] : [t], changedTouches: [t] })); };
  mk('touchstart', x, y); for (let k = 1; k <= 6; k++) mk('touchmove', x + dx * k / 6, y + dy * k / 6); mk('touchend', x + dx, y + dy);
  return el.tagName + (el.id ? '#' + el.id : '');
}"""
CARD_STATE = """() => ({ front: !!document.querySelector('[data-claim]'), back: !!document.querySelector('.open-card'), def: (document.querySelector('.ractions [data-rate].def') || {dataset: {}}).dataset.rate || null, 
  rates: [...document.querySelectorAll('[data-rate]')].map(b => b.dataset.rate), foot: ((document.querySelector('.rfoot, .vtest .tc') || {}).textContent || '').trim(),
  word: ((document.querySelector('.wordbig') || {}).textContent || '').trim() })"""


def swipe_run(pw):
    """认识 / 不认识 by swiping, from anywhere on the screen: on an iPad sideways the card is a column in the middle and
    a swipe that started beside it or below it did nothing (r27). Not from a button, and not a scroll."""
    dev = 'swipe'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    try:
        for size, (w, h) in SWIPE_SIZES.items():
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True)
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][f'swipe-{size}']['token'], 'url': BASE}])
            pg = ctx.new_page(); errors = []; pg.on('pageerror', lambda e: errors.append(page_error(pg, e)))
            sw = lambda x, y, dx, dy=0: (pg.evaluate(SWIPE_AT, [x, y, dx, dy]), pg.wait_for_timeout(450))[0]
            state = lambda: pg.evaluate(CARD_STATE)
            pg.goto(BASE + f'/?swipe={size}#/review', wait_until='networkidle'); pg.wait_for_selector('[data-claim]', timeout=8000)
            box = pg.evaluate("() => { const r = document.querySelector('.review').getBoundingClientRect(); return [r.left, r.right, r.bottom]; }")
            s0 = state()
            sw(int(w / 2), int(h * 0.45), 0, 0)  # a touch that does not move: nothing
            check(f'{dev} {size}', 'a touch that does not move rates nothing', state() == s0, state())
            sw(int(w / 2), int(h * 0.4), 90, 220)  # mostly down: a scroll, not a swipe
            check(f'{dev} {size}', 'a mostly-down drag is a scroll, not 认识', state() == s0, state())
            end = pg.evaluate("() => { const b = document.querySelector('.rtop a'); const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
            sw(int(end[0]), int(end[1]), 160)
            check(f'{dev} {size}', 'a swipe that starts on a link (结束) is left to the link', state() == s0, state())
            x = max(12, int(box[0] / 2)) if box[0] > 40 else 24  # beside the card where there is room, else near its edge
            tgt = sw(x, int(h / 2), 160)
            s1 = state()
            check(f'{dev} {size}', f'swipe right from beside the card ({tgt}) is 认识: the answer shows (没错 framed)', s1['back'] and s1['rates'] == ['again', 'hard', 'good'] and s1['def'] == 'good', s1)
            tgt = sw(int(w / 2), h - 24, 160)  # below the card, near the bottom of the screen
            s2 = state()
            check(f'{dev} {size}', f'on the answer, swipe right from below the card ({tgt}) is 没错，下一个', s2['front'] and s2['foot'] != s1['foot'], [s1['foot'], s2['foot']])
            tgt = sw(w - (max(12, int((w - box[1]) / 2)) if w - box[1] > 40 else 24), int(h / 2), -160)
            s3 = state()
            check(f'{dev} {size}', f'swipe left from the other side ({tgt}) is 不认识 (不认识 framed)', s3['back'] and s3['def'] == 'again', s3)
            btn = pg.evaluate("() => { const b = document.querySelector('[data-rate]'); const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
            tgt = sw(int(btn[0]) - 60 if btn[0] > w / 2 else int(btn[0]), int(btn[1]), 160)
            s4 = state()
            check(f'{dev} {size}', f'a swipe that starts on an answer button ({tgt}) counts: on a phone the thumb rests there', s4['foot'] != s3['foot'] and not s4['back'], [s3['foot'], s4['foot']])
            # the vocabulary test: the buttons say ← 不认识 and 认识 →, and the swipe does what they say
            pg.goto(BASE + f'/?swipe={size}-t#/vocab/test', wait_until='networkidle'); pg.wait_for_selector('.vtest', timeout=8000)
            t0 = state()['foot']; sw(24, int(h / 2), 160); t1 = state()['foot']; sw(w // 2, h - 24, -160); t2 = state()['foot']
            check(f'{dev} {size}', 'vocabulary test: swipe right, then left, answers two words', t0.startswith('1 /') and t1.startswith('2 /') and t2.startswith('3 /'), [t0, t1, t2])
            pg.goto(BASE + f'/?swipe={size}-u#/cards', wait_until='networkidle'); settle(pg)
            before = pg.url; sw(w // 2, int(h / 2), 160)
            check(f'{dev} {size}', 'away from the card pages a swipe does nothing', pg.url == before and pg.evaluate("() => !document.body.classList.contains('reviewing')"), pg.url)
            check(f'{dev} {size}', 'no script errors', not errors, errors[:3])
            ctx.close()
    finally:
        browser.close()


# 按时间打包 (r28): today's plan in its groups, as the page draws them
PLAN_JS = r"""() => {
  const s = document.querySelector('#view .today-plan'); if (!s) return null;
  const fold = s.querySelector('.tv-fold'), sum = fold && fold.querySelector(':scope > summary'), head = s.querySelector('.tv-plan .tv-hd > span'), over = s.querySelector('.tp-over');
  const extra = fold ? [...fold.querySelectorAll('.tv-row:not(.named)')] : [];
  return { must: s.querySelectorAll('.tv-plan .tv-step').length, extra: extra.length, named: fold ? [...fold.querySelectorAll('.tv-row.named .t')].map(t => t.textContent) : [],
           week: s.querySelectorAll('.tp-week .tv-row').length, head: head ? head.textContent.trim() : '', open: fold ? fold.open : null,
           summaryH: sum ? Math.round(sum.getBoundingClientRect().height) : null, wide: s.scrollWidth - s.clientWidth, over: !!over,
           shown: extra.every(r => r.getBoundingClientRect().height > 0) };
}"""


# 今日's plan rows (必做, 还有时间的话, 本周任务), each as it is and once marked done (#241: 本周任务's row once took the
# week-days bar's class and its spans became 6 px grey bars): one line each, its title and grey side inside the row, no
# filled bar except the step's number, 44 px or more to tap
PLAN_ROWS_JS = """() => { const bad = [], seen = [];
  const fill = el => { const c = getComputedStyle(el).backgroundColor; return c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent'; };
  const one = (r, state) => { const rr = r.getBoundingClientRect(), t = r.querySelector('.t'), m = r.querySelector('.m');
    const name = (t ? t.textContent : '').trim().slice(0, 10) + ' (' + state + ')'; seen.push(name);
    if (!t) { bad.push(name + ': no title'); return; }
    const tr = t.getBoundingClientRect();
    if (tr.height < 16 || tr.height > 30) bad.push(name + ': title ' + Math.round(tr.height) + 'px tall (one line)');
    if (tr.top < rr.top - 1 || tr.bottom > rr.bottom + 1 || tr.right > rr.right + 1) bad.push(name + ': title outside the row');
    if (m && m.textContent.trim()) { const mr = m.getBoundingClientRect(); if (mr.right > rr.right + 1 || mr.bottom > rr.bottom + 1) bad.push(name + ': grey side outside the row'); }
    [...r.querySelectorAll('span, b, i')].filter(e => !e.classList.contains('n') && !e.closest('.n') && !e.classList.contains('ai-mark') && fill(e)).forEach(e => bad.push(name + ': a filled bar ' + e.className + ' ' + Math.round(e.getBoundingClientRect().width) + 'x' + Math.round(e.getBoundingClientRect().height)));
    if (rr.height < 44) bad.push(name + ': row ' + Math.round(rr.height) + 'px tall'); };
  const folds = [...document.querySelectorAll('#view .today-plan details:not([open])')]; folds.forEach(d => { d.open = true; });  // 还有时间的话 too
  const rows = [...document.querySelectorAll('#view .today-plan .tv-step, #view .today-plan .tv-row')];
  rows.forEach(r => one(r, r.classList.contains('done') ? 'done' : 'to do'));
  rows.filter(r => !r.classList.contains('done')).forEach(r => { r.classList.add('done'); one(r, 'marked done'); r.classList.remove('done'); });
  folds.forEach(d => { d.open = false; });
  return { bad, seen, week: document.querySelectorAll('#view .tp-week .tv-row').length }; }"""

TODAY_VIEW_SET = "([v, c]) => fetch('/api/next/today-view', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': c}, body: JSON.stringify({view: v})}).then(r => r.status)"


def progress_run(pw):
    dev = 'progress'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    try:
        for size, (w, h) in PROGRESS_SIZES.items():
            for theme in ('light', 'dark'):
                tag = f'{size} {theme}'
                touch = w < 1000
                ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, device_scale_factor=2 if touch else 1,
                                          color_scheme=theme, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
                ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['guide']['token'], 'url': BASE}])
                pg = ctx.new_page(); errors = []
                pg.on('pageerror', lambda e: errors.append(str(e)))
                me = CFG['learners']['guide']
                pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#weekCard', timeout=8000)
                home = pg.evaluate("fetch('/api/next/home').then(r => r.json())")
                pr, hb = home['stats']['progress'], home['stats']['habit']
                acc = pr['accuracy']['now']
                # 列表 (the default): 这周 in one line, 今天的计划, the green button under them, 还有时间的话 folded below
                week = pg.evaluate(WEEK_JS)
                title = f"这周学了 {hb['done']} 天，目标达成" if hb['met'] else f"这周学了 {hb['done']} 天，目标 {hb['goal']} 天" if hb['done'] else f"这周还没开始，目标 {hb['goal']} 天"
                sub = [f"记住 {pr['remembered']['now']} 个新词", f"学完 {pr['finished']['now']} 篇"] + ([f"正确率 {acc['rate']}%"] if acc['rate'] is not None else [])
                check(dev, f'{tag}: 这周 is one line from the learner\'s own numbers (the server\'s), the days as seven dots, read out whole to a screen reader',
                      week and week['title'] == title and week['sub'] == ' · '.join(sub) and week['days'] == 7 and week['on'] == sum(1 for d in hb['days'] if d['active'])
                      and week['oneLine'] and week['inView'] and title in week['label'], (week, title, sub))
                check(dev, f'{tag}: 这周 has a surface of its own; text contrast at least 4.5:1', week and week['surface'] and week['contrast'] >= 4.5, week and round(week['contrast'], 2))
                lst = pg.evaluate(LIST_JS)
                check(dev, f'{tag}: 列表 runs 这周, 今天的计划, its button, 还有时间的话 from the top; none of the old cards above the plan; nothing wider than the screen; the 列表 | 卡片 switch by the greeting',
                      lst['order'] == ['week', 'plan', 'go', 'fold'] and not lst['old'] and lst['wide'] <= 0 and lst['sw'] == [['列表', 'true'], ['卡片', 'false']] and lst['goH'] >= 56, lst)
                if h >= 700:  # phones held upright, iPad, computer: the button on the first screen
                    check(dev, f'{tag}: the plan\'s button on the first screen', lst['goBottom'] is not None and lst['goBottom'] <= lst['tabTop'], lst)
                if w < 600:  # a window 220 high (B8 12-15): 这周 and the button do not both fit, the button comes first
                    pg.set_viewport_size({'width': 480, 'height': 220}); pg.evaluate('scrollTo(0, 0)'); pg.wait_for_timeout(300)
                    low = pg.evaluate(LIST_JS)
                    check(dev, f'{tag}: turned into 480×220, the plan\'s button is whole above the tabs', low['goBottom'] is not None and low['goBottom'] <= low['tabTop'], low)
                    pg.set_viewport_size({'width': w, 'height': h}); pg.wait_for_timeout(300)
                first_h = pg.evaluate("(() => { const h = document.querySelector('#view h1, #view h2, #view h3'); return h ? h.tagName + ' ' + h.textContent.trim() : null; })()")
                check(dev, f'{tag}: 今日\'s first heading is its h1, 今天的计划', bool(first_h) and first_h.startswith('H1 今天的计划'), first_h)
                # under 还有时间的话: 今日好句, 我的材料, 今日一读 (marked AI 生成), then the plan's own extra steps
                pg.click('#view .tv-fold > summary'); pg.wait_for_timeout(150)
                more = pg.evaluate("""() => [...document.querySelectorAll('#view .tv-fold .tv-row.named')].map(r => ({ t: r.querySelector('.t').textContent, m: r.querySelector('.m').textContent.trim(),
                  href: r.getAttribute('href'), ai: !!r.querySelector('.ai-mark') }))""")
                names = [x['t'] for x in more]
                mine = next((x for x in more if x['t'] == '我的材料'), None); news = next((x for x in more if x['t'] == '今日一读'), None)
                check(dev, f'{tag}: 还有时间的话 starts with 今日好句, 我的材料 and 今日一读; 我的材料 asks for a text to paste in; 今日一读 (no AI mark), the one the server picked, never an old 今日热点',
                      names == [n for n in ('今日好句', '我的材料', '今日一读') if n in names] and names[:2] == ['今日好句', '我的材料'] and mine and mine['href'] == '#/import'
                      and mine['m'] == '贴课本或讲义进来练' and (not home.get('news') or (news and not news['ai'] and 'AI生成' not in news['m'] and home['news']['id'] != 'daily-ui-old-news'
                      and news['href'] == '#/m/' + __import__('urllib.parse').parse.quote(home['news']['id'], safe=''))) and not pg.query_selector('#view a[href="#/m/daily-ui-old-news"]'), more)
                pg.click('#view .tv-fold > summary'); pg.wait_for_timeout(100)
                # the plan's rows, 本周任务 included (an exam learner has one): one line each, nothing squashed, filled or out of its row
                ec = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, device_scale_factor=2 if touch else 1,
                                         color_scheme=theme, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
                ec.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['exam']['token'], 'url': BASE}])
                ex = ec.new_page(); ex.goto(BASE + '/#/', wait_until='networkidle'); settle(ex); ex.wait_for_selector('#view .today-plan .tv-step', timeout=8000)
                rows = ex.evaluate(PLAN_ROWS_JS)
                check(dev, f'{tag}: 今日 plan rows, 本周任务 too, to do and done: one line, title and time inside the row, no grey bars', rows['week'] >= 1 and not rows['bad'], rows)
                ec.close()
                path = home['path']; plan = pg.evaluate(PLAN_JS)
                ring = pg.get_attribute('#view .today-plan .tp-count', 'aria-label') or ''
                check(dev, f'{tag}: done / total beside the title says the steps done to a screen reader (the line gives the minutes)',
                      ring == f"今天的计划，已完成 {path['done']} 步，共 {path['total']} 步", ring)
                grp = {g: [x for x in path['steps'] if x.get('group', 'must') == g] for g in ('must', 'extra', 'week')}
                head = (f"约 {path['must_minutes']} 分钟" if not path['done'] else ('今天学了约' if path.get('studied') else '都做完了') if path['done'] >= path['total'] else f"还要约 {path['left_minutes']} 分钟")
                check(dev, f'{tag}: the plan shows 必做 (counted), 还有时间的话 folded and 本周任务 as the server packs them, its title the real minutes of 必做',
                      plan and (plan['must'], plan['extra'], plan['week']) == (path['total'], len(grp['extra']), len(grp['week'])) and head in plan['head']
                      and plan['wide'] <= 0 and (plan['summaryH'] is None or (plan['summaryH'] >= 44 and plan['open'] == (path['done'] >= path['total']))), (plan, head))
                if plan['summaryH'] and not plan['open']:
                    pg.click('#view .tv-fold > summary'); pg.wait_for_timeout(150)
                    check(dev, f'{tag}: 还有时间的话 opens with a tap and its rows show', pg.evaluate(PLAN_JS)['shown'] and pg.evaluate(PLAN_JS)['open'], pg.evaluate(PLAN_JS))
                    if size == 'phone-390':
                        pg.screenshot(path=str(OUT / f'progress-plan-extra-{theme}.png'))
                    pg.click('#view .tv-fold > summary'); pg.wait_for_timeout(100)
                pg.screenshot(path=str(OUT / f'progress-today-{size}-{theme}.png'))
                # the details: the numbers, the words behind them, closes with Escape (or a tap on 关闭)
                want = [str(pr['remembered']['now']), str(pr['finished']['now']), f"{acc['rate']}%" if acc['rate'] is not None else (f"{acc['right']}/{acc['total']}" if acc['total'] else '—')]
                pg.click('#weekCard'); pg.wait_for_selector('.wk-sheet', timeout=8000); pg.wait_for_timeout(250)
                sheet = pg.evaluate("""() => { const s = document.querySelector('.wk-sheet'), c = document.getElementById('sheetCard');
                  return { nums: [...s.querySelectorAll('.wk-num')].map(n => n.textContent.trim()), words: s.querySelectorAll('.wk-words .pill').length,
                           days: s.querySelectorAll('.wk-days > span').length, wide: c.scrollWidth - c.clientWidth }; }""")
                check(dev, f'{tag}: the details show the same numbers and the words remembered',
                      sheet['nums'][:3] == want and sheet['words'] == min(40, pr['remembered']['now']) and sheet['days'] == 7 and sheet['wide'] <= 0, (sheet, want))
                if size == 'phone-390' and theme == 'light':
                    pg.screenshot(path=str(OUT / 'progress-sheet.png'))
                pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
                check(dev, f'{tag}: the details close', pg.evaluate("document.getElementById('sheet').hidden"))
                # 卡片: the same order as cards side by side (今天的计划 first by default), the first in the middle when
                # 今日 opens, its button on the screen
                with pg.expect_response(lambda r: '/api/next/today-view' in r.url):
                    pg.click('.vt-today [data-today-view="cards"]')
                pg.wait_for_selector('#tvDeck', timeout=8000); pg.wait_for_timeout(300)
                deck = pg.evaluate(DECK_JS)
                keys = [k for k in ('plan', 'week', 'line', 'mine', 'news', 'extra') if k in deck['keys']]
                n = len(deck['keys']); k_plan = 0
                check(dev, f'{tag}: 卡片 in the default order (今天的计划, 这周, 好句, 我的材料, 今日一读, 还有时间的话), one card a swipe, a list to a screen reader with each card named',
                      deck['keys'] == keys and deck['keys'][:2] == ['plan', 'week'] and deck['role'] == 'list' and 'x mandatory' in deck['snap'] and deck['stop'] == 'always'
                      and deck['names'][0] == f'第 1 张，共 {n} 张，今天的计划' and deck['dots'] == n and not deck['rest'] and deck['edit'] == '#/today/edit', deck)
                check(dev, f'{tag}: 卡片 opens on 今天的计划 in the middle, its dot lit, its button whole on the screen, nothing wider than the screen',
                      deck['at'] == k_plan and deck['dotOn'] == k_plan and deck['go'] and deck['go'][1] <= deck['tabTop'] and deck['go'][2] >= 0 and deck['go'][3] <= w and deck['wide'] <= 0, deck)
                if w >= 960:
                    check(dev, f'{tag}: 卡片 on a wide screen: arrows on both sides', deck['arrows'] == 2, deck['arrows'])
                pg.focus('#tvDeck'); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(500)
                moved = pg.evaluate(DECK_JS)
                check(dev, f'{tag}: → turns to the next card (这周), and its dot lights', moved['at'] == 1 and moved['dotOn'] == 1 and moved['keys'][1] == 'week', (moved['at'], moved['dotOn']))
                ys = []
                for k in range(len(deck['keys'])):  # every card in turn: one height for all, the dots and 编辑 never move
                    pg.evaluate("k => { const d = document.getElementById('tvDeck'); d.scrollLeft = k * (d.children[0].offsetWidth + 10); }", k); pg.wait_for_timeout(120)
                    ys.append(pg.evaluate(DECK_JS)['under'])
                check(dev, f'{tag}: the six cards are one height and the dots stay put while the cards are swiped', len(deck['heights']) == 1 and len(set(ys)) == 1, (deck['heights'], ys))
                if size == 'phone-390' and theme == 'light':
                    # 调整顺序: 编辑 opens it; 好句 dragged to the front, 我的材料 moved with the keys; 完成 keeps it with the
                    # account and 今日 opens on the new first card. Put back after.
                    pg.click('.tv-under .tv-edit'); pg.wait_for_selector('#tvGrid .tv-tile', timeout=6000)
                    tiles = lambda: pg.evaluate("[...document.querySelectorAll('#tvGrid .tv-tile')].map(t => t.dataset.k)")
                    first = tiles(); labels = pg.evaluate("[...document.querySelectorAll('#tvGrid .tv-tile')].map(t => t.getAttribute('aria-label'))")
                    lifted, off = drag_tile(pg, 'line', pg.locator('#tvGrid .tv-tile[data-k="plan"]').bounding_box())
                    pg.mouse.up(); pg.wait_for_timeout(150)
                    dragged = tiles()
                    pg.focus('#tvGrid .tv-tile[data-k="mine"]'); pg.keyboard.press('ArrowUp'); pg.wait_for_timeout(100)
                    keyed = tiles()
                    pg.screenshot(path=str(OUT / 'progress-today-edit.png'))
                    pg.click('#tvDone'); pg.wait_for_selector('#tvDeck', timeout=8000); pg.wait_for_timeout(300)
                    saved = pg.evaluate("fetch('/api/next/home').then(r => r.json()).then(h => h.profile.today_order)"); after = pg.evaluate(DECK_JS)
                    want = ['line', 'plan', 'week', 'mine', 'news', 'extra']; want_keyed = ['line', 'plan', 'mine', 'week', 'news', 'extra']
                    check(dev, '调整顺序: 编辑 shows the six blocks in order, each named with its place; a dragged tile lifts with a space left behind',
                          first == ['plan', 'week', 'line', 'mine', 'news', 'extra'] and labels[0] == '今天的计划，第 1 个，共 6 个' and lifted == [True, True], (first, labels[:1], lifted))
                    check(dev, f'{tag}: 调整顺序: the tile held stays under the finger while it is dragged', off is not None and off <= 3, off)
                    check(dev, '调整顺序: dropped where it was dragged, moved up with the arrow key; 完成 keeps it and 今日 opens on the new first card',
                          dragged == want and keyed == want_keyed and saved == want_keyed and after['keys'][0] == 'line' and after['at'] == 0, (dragged, keyed, saved, after['keys']))
                    pg.evaluate("([o, c]) => fetch('/api/next/today-view', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': c}, body: JSON.stringify({order: o})})",
                                [['plan', 'week', 'line', 'mine', 'news', 'extra'], me['csrf']])
                    pg.evaluate("() => { try { localStorage.removeItem('flow-snap'); } catch (e) {} }"); pg.reload(wait_until='networkidle'); settle(pg); pg.wait_for_selector('#tvDeck', timeout=8000)
                elif size == 'desktop' and theme == 'light':  # a wide grid far from the screen's corner: the tile under the mouse all the same
                    pg.click('.tv-under .tv-edit'); pg.wait_for_selector('#tvGrid .tv-tile', timeout=6000)
                    g = pg.locator('#tvGrid').bounding_box()
                    lifted, off = drag_tile(pg, 'week', (g['x'] + g['width'] * 0.3, g['y'] + g['height'] * 0.7))
                    pg.mouse.up(); pg.wait_for_timeout(150)
                    check(dev, f'{tag}: 调整顺序: the tile held stays under the mouse while it is dragged', lifted == [True, True] and off is not None and off <= 3, (lifted, off))
                    go(pg, '#/'); pg.wait_for_selector('#tvDeck', timeout=8000); pg.wait_for_timeout(300)  # left without 完成: nothing kept
                pg.screenshot(path=str(OUT / f'progress-cards-{size}-{theme}.png'))
                go(pg, '#/me'); go(pg, '#/'); pg.wait_for_selector('#tvDeck', timeout=8000); pg.wait_for_timeout(300)
                back = pg.evaluate(DECK_JS)
                check(dev, f'{tag}: back on 今日, 卡片 is kept and opens on its first card again', back['at'] == 0 and back['keys'][0] == 'plan', (back['at'], back['keys'][:1]))
                with pg.expect_response(lambda r: '/api/next/today-view' in r.url):  # drawn at once; kept once the server answers
                    pg.click('.vt-today [data-today-view="list"]')
                pg.wait_for_selector('#view .tv-plan', timeout=8000)
                kept = pg.evaluate("fetch('/api/next/home').then(r => r.json()).then(h => h.profile.today_view)")
                check(dev, f'{tag}: 列表 again from the switch, kept with the account', kept == 'list' and not pg.query_selector('#tvDeck'), kept)
                # the three lines after a text, each going on to its work
                go(pg, f'#/m/{PID}/output'); pg.wait_for_selector('#ans', timeout=8000)
                pg.fill('#ans', 'I usually wear headphones on the train, so the noise is less.'); pg.click('#go')
                pg.wait_for_selector('#finSum .fin-row', timeout=15000); pg.wait_for_timeout(250)
                fin = pg.evaluate("""() => { const b = document.getElementById('finSum'), c = document.getElementById('finCard');
                  return { rows: [...b.querySelectorAll('.fin-row')].map(r => [r.querySelector('.k').textContent, r.getAttribute('href') || '']),
                           inside: b.getBoundingClientRect().right <= c.getBoundingClientRect().right + 1, wide: document.scrollingElement.scrollWidth - innerWidth,
                           share: !!document.getElementById('shareDone') }; }""")
                check(dev, f'{tag}: 这篇完成了 has three lines (expressions, words, a grammar point), each with where to go',
                      [r[0] for r in fin['rows']] == ['表达', '新词', '语法'] and fin['rows'][2][1] == '#/graph/agreement-head' and fin['rows'][1][1] == '#/cards/word'
                      and fin['inside'] and fin['wide'] <= 0 and fin['share'], fin)
                pg.evaluate("document.getElementById('finCard').scrollIntoView({ block: 'center' })"); pg.wait_for_timeout(200)
                pg.screenshot(path=str(OUT / f'progress-finish-{size}-{theme}.png'))
                if theme == 'light':
                    # 提醒和每周邮件 (B9's batch 1: 每天提醒 and 每周进度邮件 one row): the mail's state on the row, a tap the two
                    go(pg, '#/me'); pg.wait_for_selector('#meRemind', timeout=6000); pg.wait_for_timeout(300)
                    row = pg.inner_text('#meRemind'); box = me_box(pg)  # a tablet: the column on the right, not the sheet
                    pg.click('#meRemind'); pg.wait_for_selector(box + ' #rmMail', timeout=4000)
                    two = pg.evaluate("b => [...document.querySelectorAll(b + ' .grow .t')].map(t => t.textContent)", box)
                    pg.click(box + ' #rmMail'); pg.wait_for_timeout(250)
                    title = pg.evaluate("b => (document.querySelector(b + ' #sheetTitle, ' + b + ' #paneTitle') || {}).textContent", box)  # the column's heading is #paneTitle
                    pg.keyboard.press('Escape')
                    check(dev, f'{tag}: 我的 → 提醒和每周邮件 says how the mail stands and opens 每天提醒 and 每周进度邮件, the second its switch', '提醒和每周邮件' in row and '绑定邮箱' in row and two == ['每天提醒', '每周进度邮件'] and title == '每周进度邮件', (row, two, title))
                check(dev, f'{tag}: no page errors', not errors, errors[:3])
                ctx.close()
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, service_workers='block')
        ctx.add_init_script(FAKE_TTS)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['guide']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg); pg.wait_for_selector('#lineCard', state='attached', timeout=8000)
        line = pg.evaluate("fetch('/api/next/home').then(r => r.json()).then(h => h.line)")
        voiced = []  # the server voice (tts_service) says it now; the browser voice when that is off
        pg.on('request', lambda r: voiced.append(json.loads(r.post_data or '{}').get('text')) if '/api/next/tts' in r.url else None)
        pg.click('#view .tv-fold > summary'); pg.click('#lcFold'); pg.wait_for_timeout(250)  # a row under 还有时间的话 (列表): open them first
        check(dev, '好句: its row under 还有时间的话 opens it in place, and says so', pg.get_attribute('#lcFold', 'aria-expanded') == 'true' and pg.is_visible('#lcSay'))
        pg.click('#lcSay'); pg.wait_for_timeout(600)
        said = pg.evaluate('window.__said || []') + voiced
        mark = pg.evaluate("() => { const m = document.querySelector('#lineCard .lc-acts .ai-voice-note'), b = document.getElementById('lcSay'); "
                           "return m && [m.textContent.trim(), Math.abs(m.getBoundingClientRect().top + m.offsetHeight / 2 - b.getBoundingClientRect().top - b.offsetHeight / 2) < 8, !!m.title, parseFloat(getComputedStyle(m).fontSize) >= 12]; }")
        check(dev, '好句: no 「AI 合成」 at the end of 听一遍\'s row (marks off)', mark is None, mark)
        pg.click('#lcShadow'); pg.wait_for_timeout(200)
        panel = pg.evaluate("() => { const p = document.getElementById('lcPanel'); return [p.hidden, !!p.querySelector('#lsRec'), document.getElementById('lsBack').disabled, document.getElementById('lcShadow').getAttribute('aria-expanded')]; }")
        pg.click('#lcShadow'); pg.wait_for_timeout(150)
        closed = pg.evaluate("document.getElementById('lcPanel').hidden")
        check(dev, '好句: 听一遍 says the line (verse without its line marks), 跟读 opens a recorder and closes again',
              (said[-1:] == [line['say']] or line['kind'] == 'text') and panel == [False, True, True, 'true'] and closed, (said[-1:], line['say'], panel, closed))
        pg.click('#lcKeep'); pg.wait_for_timeout(700)
        cards = pg.evaluate("fetch('/api/next/cards?q=&page=1&f=').then(r => r.json())")
        kept = line['say'] if line['kind'] == 'quote' else line['expression']
        check(dev, '好句: 收藏 puts it into the word book, for review', any(x.get('text') == kept for x in cards.get('items', [])), kept)
        # a sentence from a 语流 text: its expression marked, its meaning, where it comes from, a link to the text
        m = pg.evaluate(f"fetch('/api/next/material?id={PID}').then(r => r.json())")
        ex = m['expressions'][0]; k = next(i for i, x in enumerate(m['sentences']) if ex['text'].lower() in x.lower())
        fake = {'kind': 'text', 'id': f'm:{PID}:{k}', 'label': '语流文章', 'en': m['sentences'][k], 'say': m['sentences'][k], 'zh': f"「{ex['text']}」：{ex['meaning']}",
                'note': ex.get('note', ''), 'expression': ex['text'], 'meaning': ex['meaning'], 'source': f"出自《{m['title']}》 · B2", 'pack': PID, 'i': k,
                'title': m['title'], 'level': 'B2', 'audio': 0, 'href': f'#/m/{PID}/read', 'day': '2026-11-25'}
        pg.route('**/api/next/home*', lambda route: (lambda r: route.fulfill(response=r, json={**r.json(), 'line': fake}))(route.fetch()))
        pg.evaluate("() => { localStorage.removeItem('flow-snap'); }"); pg.reload(wait_until='networkidle'); settle(pg); pg.wait_for_selector('#lcFold', state='attached', timeout=8000)
        pg.click('#view .tv-fold > summary'); pg.click('#lcFold'); pg.wait_for_selector('#lineCard .lc-en b', timeout=8000)  # another line: closed again until opened
        shown = pg.evaluate("() => { const c = document.getElementById('lineCard'); return [c.querySelector('.lc-en b').textContent, c.querySelector('.lc-src a').getAttribute('href'), c.querySelector('.lc-src').textContent.includes('语流文章')]; }")
        check(dev, '好句 from a 语流 text: its expression marked, a link to the text, labelled as 语流文章', shown == [ex['text'], f'#/m/{PID}/read', True], shown)
        pg.screenshot(path=str(OUT / 'progress-line-text.png'))
        # No recorded narration: hold only this sentence's server voice until the wait notice appears.
        held = []
        def hold_line(route):
            if route.request.post_data_json.get('text') == fake['say']:
                held.append(route)
            else:
                route.continue_()
        pg.route('**/api/next/tts*', hold_line)
        pg.evaluate("window.__said = []")
        pg.click('#lcSay')
        try:
            pg.wait_for_selector('#svWait', state='visible', timeout=5000)
            check(dev, '好句: a recording-free line requests its own server voice and shows a wait notice',
                  bool(held) and '正在准备朗读' in pg.inner_text('#svWait'))
        finally:
            for route in held:
                route.continue_()
        pg.wait_for_selector('#svWait', state='hidden', timeout=5000)
        # The first tap can unlock the browser voice with a blank utterance.
        spoken = pg.evaluate("window.__said.filter(t => t && t.trim())")
        check(dev, '好句: after the server voice arrives the browser voice has stayed silent', not spoken, spoken)
        ctx.close()
        # the link in the mail opens without signing in, asks before it turns anything off, and says when a link is wrong
        ctx = browser.new_context(viewport={'width': 360, 'height': 780}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
        pg = ctx.new_page(); pg.goto(BASE + '/#/weekly-off/not-a-real-link-0123456789', wait_until='networkidle'); settle(pg)
        first = (pg.evaluate('location.hash'), pg.inner_text('#view h1'))
        pg.click('#offGo'); pg.wait_for_timeout(600)
        err = pg.inner_text('#view .err')
        check(dev, 'the unsubscribe link opens signed out, asks first, and explains a link that no longer works',
              first == ('#/weekly-off/not-a-real-link-0123456789', '退订每周进度邮件') and '失效' in err, (first, err))
        ctx.close()
        # 小彩蛋: holding 今日's greeting plays one of four little shows over the page, never in the way of a tap and gone
        # after 1.5 s; with 减少动态效果 nothing plays
        for motion in ('no-preference', 'reduce'):
            ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True, reduced_motion=motion)
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['guide']['token'], 'url': BASE}])
            pg = ctx.new_page(); errors = []; pg.on('pageerror', lambda e: errors.append(str(e)))
            pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
            box = pg.locator('.greet-row .greet').bounding_box()
            pg.mouse.move(box['x'] + 20, box['y'] + box['height'] / 2); pg.mouse.down(); pg.wait_for_timeout(560); pg.mouse.up(); pg.wait_for_timeout(250)
            shown = pg.evaluate("(c => c && [c.dataset.kind, getComputedStyle(c).pointerEvents])(document.querySelector('canvas.egg-layer'))")
            pg.wait_for_timeout(1500)
            after = pg.evaluate("[!!document.querySelector('canvas.egg-layer'), String(getSelection())]")
            if motion == 'reduce':
                check(dev, '小彩蛋: with 减少动态效果 holding the greeting plays nothing', shown is None and not errors, (shown, errors))
            else:
                check(dev, '小彩蛋: holding the greeting plays one of the four, over the page but taking no tap, gone after 1.5 s, nothing selected',
                      shown and shown[0] in ('wave', 'rings', 'burst', 'hello') and shown[1] == 'none' and after == [False, ''] and not errors, (shown, after, errors))
            ctx.close()
        # 听两句、答一句 (r29 第 2 项, the 5-minute 表达日): two sentences of the text to hear, a question the AI wrote (marked
        # AI 生成, one grey line for the voice), 说出来 the one big button; 给我一点提示 marks the answer as helped. Typed here:
        # met keeps the phrase in the word book with 撤销 and offers 再说一次 / 下一步; not yet gives 再说一次 and 先跳过 only.
        for theme in ('light', 'dark'):
            ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, color_scheme=theme,
                                      locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['guide']['token'], 'url': BASE}])
            pg = ctx.new_page(); errors = []
            pg.on('pageerror', lambda e: errors.append(str(e)))
            pg.goto(BASE + f'/#/two/{PID}', wait_until='networkidle'); settle(pg)
            pg.wait_for_function("() => { const q = document.getElementById('twQen'); return q && !q.querySelector('.spin') && q.textContent.trim(); }", timeout=8000)
            ask = pg.evaluate("""() => ({ q: document.getElementById('twQen').textContent, zh: document.getElementById('twQzh').textContent,
              ai: !!document.querySelector('#twQ .ai-mark'), voice: document.querySelectorAll('#view .ai-voice-note').length,
              big: [...document.querySelectorAll('#view .btn.primary')].filter(b => !b.hidden).map(b => b.textContent.trim()),
              hint: document.getElementById('twHint').hidden, wide: document.documentElement.scrollWidth - innerWidth })""")
            check(dev, f'{theme}: 听两句、答一句 asks the AI\'s question in English and Chinese, no AI marks, 说出来 the one big button',
                  ask['q'].endswith('?') and ask['zh'] and not ask['ai'] and ask['voice'] == 0 and ask['big'] == ['说出来'] and ask['hint'] and ask['wide'] <= 0, ask)
            pg.screenshot(path=str(OUT / f'progress-two-ask-{theme}.png'))
            pg.click('#twHelp'); pg.click('#twType'); pg.fill('#twText', "Sorry, I can't on Saturday. Can we do Sunday?")
            with pg.expect_response(lambda r: '/api/next/two/check' in r.url) as resp:
                pg.click('#twSend')
            sent = json.loads(resp.value.request.post_data or '{}')
            pg.wait_for_selector('#twAgain', timeout=8000); pg.wait_for_selector('#twUndo', timeout=8000)
            met = pg.evaluate("""() => ({ h1: document.querySelector('#view h1').textContent, b: (document.querySelector('.two-fb b') || {}).textContent,
              saved: document.getElementById('twSaved').textContent, next: !!document.querySelector('a[data-tap="two-next"]'),
              hidden: ['#twAns', '#twQ'].every(s => document.querySelector(s).hidden) })""")
            check(dev, f'{theme}: a helped, typed answer goes as assisted; met says so, bolds the phrase, keeps it in the word book with 撤销, offers 下一步',
                  sent.get('assisted') is True and met['h1'] == '说到了' and met['b'] == "doesn't work for me" and '看了提示' in met['saved'] and '已存进单词本' in met['saved']
                  and met['next'] and met['hidden'], (sent.get('assisted'), met))
            pg.screenshot(path=str(OUT / f'progress-two-met-{theme}.png'))
            pg.click('#twUndo'); pg.wait_for_function("() => !document.getElementById('twUndo')", timeout=8000)
            cards = pg.evaluate("fetch('/api/next/cards?q=&page=1&f=').then(r => r.json())")
            check(dev, f'{theme}: 撤销 takes the phrase out of the word book again', not any(x.get('text') == "doesn't work for me" for x in cards.get('items', [])), len(cards.get('items', [])))
            pg.click('#twAgain'); pg.wait_for_function("() => { const q = document.getElementById('twQen'); return q && !q.querySelector('.spin') && q.textContent.trim(); }", timeout=8000)
            pg.click('#twType'); pg.fill('#twText', 'On Saturday I will go to the library.'); pg.click('#twSend')
            pg.wait_for_selector('.two-skip', timeout=8000)
            no = pg.evaluate("""() => ({ h1: document.querySelector('#view h1').textContent, again: !!document.getElementById('twAgain'),
              next: !!document.querySelector('a[data-tap="two-next"]'), undo: !!document.getElementById('twUndo'), saved: document.getElementById('twSaved').textContent })""")
            check(dev, f'{theme}: not yet: 意思还没到, only 再说一次 and 先跳过，明天再练, nothing put in the word book, no hint seen this time',
                  no['h1'] == '意思还没到' and no['again'] and not no['next'] and not no['undo'] and no['saved'] == '没看提示，自己说的', no)
            pg.screenshot(path=str(OUT / f'progress-two-notyet-{theme}.png'))
            check(dev, f'{theme}: 听两句、答一句 has no script errors', not errors, errors)
            ctx.close()
    finally:
        browser.close()


# The area that takes a tap around an element: true when points 20 px out from its centre, on all four sides, land on it
# (44 x 44 at least, even where the text itself is smaller: .hit44 in 70-input-devices.css).
TAP44_JS = """sel => { const el = document.querySelector(sel); if (!el) return null; el.scrollIntoView({block: 'center'});
  const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
  const hit = (dx, dy) => { const t = document.elementFromPoint(x + dx, y + dy); return !!t && (t === el || el.contains(t)); };
  return { ok: [[-20, 0], [20, 0], [0, -20], [0, 20]].every(([a, b]) => hit(a, b)), w: Math.round(r.width), h: Math.round(r.height) }; }"""


SIDE_STATE = """() => ({ claims: [...document.querySelectorAll('.choice [data-claim]')].map(b => b.dataset.claim),
  keys: [...document.querySelectorAll('.choice [data-claim] small')].map(s => s.textContent),
  rates: [...document.querySelectorAll('[data-rate]')].map(b => b.dataset.rate), back: !!document.querySelector('.open-card'), def: (document.querySelector('.ractions [data-rate].def') || {dataset: {}}).dataset.rate || null, 
  foot: (document.querySelector('.rfoot') || {}).textContent || '', tip: !!document.getElementById('knowTip') })"""


def review_side_run(pw):
    """「认识」放在 (a trial student and the owner, 2026-11-25): on the right by default, as in most word apps; 我的 → 设置
    moves it to the left. The buttons, the keys (1 2 3 and ← → by place), the swipe and the vocabulary test follow it; one
    who reviewed on this device before sees once that it moved. 这次什么时候复习: a time today or tomorrow is the next
    reminder, then the daily hour again."""
    dev = 'review-side'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    try:
        ctx = browser.new_context(viewport={'width': 1280, 'height': 900}, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        st = lambda: pg.evaluate(SIDE_STATE)
        pg.goto(BASE + '/#/cards', wait_until='load'); settle(pg)
        pg.evaluate("localStorage.setItem('flow-next-review-cache:' + JSON.parse(localStorage.getItem('flow-snap')).owner, JSON.stringify({at: Date.now(), q: {items: []}}))")  # this device reviewed before
        go(pg, '#/review'); pg.wait_for_selector('[data-claim]', timeout=8000); pg.wait_for_timeout(200)
        s = st()
        check(dev, 'by default 不认识 / 模糊 / 认识 from left to right, keys ← ↓ → by place (1 2 3 too)',
              s['claims'] == ['forgot', 'fuzzy', 'know'] and s['keys'] == ['←', '↓', '→'], s)
        tip = pg.text_content('#knowTip') if s['tip'] else ''
        check(dev, 'one who reviewed before is told once that 认识 moved, and where to move it back', '「认识」换到右边了，想换回去：我的 → 使用习惯' in tip, tip)
        pg.click('#knowTipOk'); pg.wait_for_timeout(100)
        gone = not st()['tip']
        go(pg, '#/cards'); go(pg, '#/review'); pg.wait_for_selector('[data-claim]', timeout=8000)
        check(dev, '知道了 puts the tip away for good', gone and not st()['tip'], st())
        pg.keyboard.press('3'); pg.wait_for_timeout(250); s = st()
        check(dev, 'key 3 (the right button) is 认识; on the answer 记错了 · 模糊 · 没错, 没错 framed', s['back'] and s['rates'] == ['again', 'hard', 'good'] and s['def'] == 'good', s)
        f0 = s['foot']; pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(450); s = st()
        check(dev, '→ is the right button there: 没错，下一个', not s['back'] and s['claims'] and s['foot'] != f0, [f0, s])
        pg.keyboard.press('ArrowLeft'); pg.wait_for_timeout(250); s = st()
        check(dev, '← on the card is the left button: 不认识', s['back'] and s['def'] == 'again', s)
        pg.keyboard.press('Enter'); pg.wait_for_timeout(450)
        # 我的 → 设置 → 「认识」放在 → 左边
        go(pg, '#/me/habits'); pg.wait_for_selector('[data-hb="know"]'); pg.click('[data-hb="know"][data-v="left"]'); pg.wait_for_timeout(150)
        label = '认识在左' if pg.get_attribute('[data-hb="know"][data-v="left"]', 'aria-checked') == 'true' else ''  # 我的 → 使用习惯
        go(pg, '#/review'); pg.wait_for_selector('[data-claim]', timeout=8000); s = st()
        check(dev, '我的 → 设置: 「认识」放在左边, and the card says 认识 / 模糊 / 不认识', label.startswith('认识在左') and s['claims'] == ['know', 'fuzzy', 'forgot'] and not s['tip'], (label, s))
        pg.keyboard.press('1'); pg.wait_for_timeout(250); s = st()
        check(dev, 'left: key 1 is 认识, and on the answer 没错 · 模糊 · 记错了 from the left', s['back'] and s['rates'] == ['good', 'hard', 'again'] and s['def'] == 'good', s)
        f0 = s['foot']; pg.keyboard.press('ArrowLeft'); pg.wait_for_timeout(450); s = st()
        check(dev, 'left: ← is 没错，下一个', not s['back'] and s['foot'] != f0, [f0, s])
        go(pg, '#/vocab/test'); pg.wait_for_selector('.vtest', timeout=8000)
        btns = pg.evaluate("[...document.querySelectorAll('.vtest [data-a]')].map(b => b.dataset.a + ':' + b.textContent)")
        t0 = pg.text_content('.bar-progress') or ''
        pg.keyboard.press('ArrowLeft'); pg.wait_for_timeout(300)
        check(dev, 'left: the vocabulary test says 认识 ← and 不认识 →', btns == ['1:认识←', '0:不认识→'], btns)
        # 这次什么时候复习: the next reminder at a time picked today or tomorrow
        go(pg, '#/vocab/plan'); pg.click('#onceBtn'); pg.wait_for_selector('#oncePicks [data-at]', timeout=5000)
        pick = pg.get_attribute('#oncePicks [data-at]', 'data-at'); name = pg.text_content('#oncePicks [data-at]')
        pg.click('#oncePicks [data-at]'); pg.wait_for_selector('#onceOk', timeout=5000)
        ok = pg.text_content('#onceOk') or ''; cal = pg.get_attribute('#onceOk a', 'href') or ''
        r = pg.evaluate("fetch('/api/next/vocab').then(r => r.json()).then(o => o.reminder)")
        check(dev, f'这次什么时候复习: 「{name}」 is the next reminder, said so, with a calendar event for that time',
              r['once'] == float(pick) and ok.startswith('好，') and '提醒你复习' in ok and cal.endswith(f'at={int(float(pick))}'), (pick, r, ok, cal))
        pg.click('#sheetCard [data-close]'); pg.wait_for_timeout(150)
        check(dev, 'the plan page says when the next reminder is', (pg.text_content('#onceNow') or '').startswith('下一次：'), pg.text_content('#onceNow'))
        ics = pg.evaluate("u => fetch(u).then(r => r.text())", cal)
        check(dev, 'the calendar file is one event, not a daily one', 'BEGIN:VEVENT' in ics and 'RRULE' not in ics, ics[:200])
        pg.click('#onceBtn'); pg.wait_for_selector('#onceOff', timeout=5000); pg.click('#onceOff'); pg.wait_for_timeout(300)
        r = pg.evaluate("fetch('/api/next/vocab').then(r => r.json()).then(o => o.reminder)")
        check(dev, '取消这次: back to every day at the hour', r['once'] is None, r)
        # 「认识」 back on the right: since 2026-11-26 the side is kept with the account (07-prefs.js), and the next devices start fresh
        go(pg, '#/me/habits'); pg.wait_for_selector('[data-hb="know"]'); pg.click('[data-hb="know"][data-v="right"]'); pg.wait_for_timeout(300)
        check(dev, 'no script errors (computer)', not errs, errs[:3])
        ctx.close()
        # in an app (iOS, Android, desktop; FlowApp before the page): the reminder goes to its notifications, said for its device
        ctx = browser.new_context(viewport={'width': 1280, 'height': 900}, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
        ctx.add_init_script("window.__synced = []; window.__perm = 'undetermined'; window.FlowApp = { v: 1, platform: 'macos', has: k => k === 'notify', notify: { ask: () => { window.__perm = 'granted'; return Promise.resolve(true); }, sync: r => { window.__synced.push(r); return Promise.resolve({}); }, permission: () => Promise.resolve(window.__perm), settings: () => { window.__settings = 1; return Promise.resolve(); } } };")  # every call a Promise, as the real apps (native-bridge.md 2)
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/#/vocab/plan', wait_until='load'); settle(pg); pg.wait_for_selector('#rApp', timeout=5000)
        note = pg.text_content('#rAppNote') or ''
        pg.click('#rApp'); pg.wait_for_timeout(500)
        synced = pg.evaluate('window.__synced')
        check(dev, 'in the desktop app on a Mac: 到点用 App 通知提醒 says 这台 Mac, and hands the reminder (with the forecast) to the app',
              note.startswith('在这台 Mac 上') and synced and synced[-1].get('hour') == 20 and isinstance(synced[-1].get('forecast'), list), (note, synced[-1:]))
        on = pg.text_content('#rAppOn') if pg.query_selector('#rAppOn') else ''
        pg.click('#rAppSet') if pg.query_selector('#rAppSet') else None
        check(dev, 'once on, the row says so, and 通知设置 opens the system settings (no 关闭 where the app cannot turn it off)',
              on.startswith('已开启：在这台 Mac 上') and not pg.query_selector('#rAppOff') and pg.evaluate('window.__settings') == 1, on)
        pg.click('#onceBtn'); pg.wait_for_selector('#oncePicks [data-at]', timeout=5000); pick = pg.get_attribute('#oncePicks [data-at]', 'data-at')
        pg.click('#oncePicks [data-at]'); pg.wait_for_selector('#onceOk', timeout=5000)
        synced = pg.evaluate('window.__synced')
        check(dev, 'in the app: a time picked for the next review goes to its notifications too', synced and synced[-1].get('once') == float(pick), synced[-1:])
        pg.click('#sheetCard [data-close]'); pg.wait_for_timeout(200); pg.click('#onceBtn')  # opened again: 取消这次 is there now
        pg.wait_for_selector('#sheetCard #onceOff', timeout=5000); pg.click('#sheetCard #onceOff'); pg.wait_for_timeout(300)
        check(dev, 'in the app: 取消这次 too', pg.evaluate('window.__synced')[-1].get('once') is None, pg.evaluate('window.__synced')[-1:])
        check(dev, 'no script errors (app)', not errs, errs[:3])
        ctx.close()
        # the Android app: on already (permission granted), and it can turn its notifications off itself (notify.off)
        ctx = browser.new_context(viewport={'width': 412, 'height': 900}, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
        ctx.add_init_script("window.__perm = 'granted'; window.FlowApp = { v: 1, platform: 'android', has: k => k === 'notify', notify: { ask: () => { window.__perm = 'granted'; return Promise.resolve(true); }, sync: () => Promise.resolve({ exact: false }), permission: () => Promise.resolve(window.__perm), off: () => { window.__perm = 'undetermined'; window.__off = 1; return Promise.resolve(); }, settings: () => Promise.resolve() } };")
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/#/vocab/plan', wait_until='load'); settle(pg); pg.wait_for_selector('#rAppOn', timeout=5000)  # once the app has answered
        on = pg.text_content('#rAppOn') if pg.query_selector('#rAppOn') else ''
        pg.click('#rAppOff'); pg.wait_for_timeout(300)
        pg.click('#rApp'); pg.wait_for_selector('#rAppOn', timeout=5000)  # on again: ask() true turns it back on
        check(dev, 'Android app: 已开启：在这台手机上…, 关闭 turns it off, and the button turns it on again',
              on.startswith('已开启：在这台手机上') and pg.evaluate('window.__off') == 1 and pg.query_selector('#rAppOn') is not None, on)
        check(dev, 'no script errors (Android app)', not errs, errs[:3])
        ctx.close()
        # the iOS app on a narrow iPhone: 「已开启：在这台 iPhone 上…」 wraps before 关闭, which stays at the end of its line (语流 C1)
        for w in (375, 320):
            ctx = browser.new_context(viewport={'width': w, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
            ctx.add_init_script("window.FlowApp = { v: 1, platform: 'ios', has: k => k === 'notify', notify: { ask: () => Promise.resolve(true), sync: () => Promise.resolve({}), permission: () => Promise.resolve('granted'), off: () => Promise.resolve() } };")
            pg = ctx.new_page()
            pg.goto(BASE + '/#/vocab/plan', wait_until='load'); settle(pg); pg.wait_for_selector('#rAppOn', timeout=5000)
            box = pg.evaluate("() => { const t = document.getElementById('rAppOn').getBoundingClientRect(), o = document.getElementById('rAppOff').getBoundingClientRect(); "
                              "return { textTop: Math.round(t.top), textBottom: Math.round(t.bottom), textRight: Math.round(t.right), offTop: Math.round(o.top), offBottom: Math.round(o.bottom), offLeft: Math.round(o.left), vw: innerWidth, offRight: Math.round(o.right) }; }")
            check(dev, f'iOS app at {w}px: 关闭 stays beside 「已开启：在这台 iPhone 上…」, not on a line of its own',
                  box['offTop'] < box['textBottom'] and box['offBottom'] > box['textTop'] and box['offLeft'] >= box['textRight'] and box['offRight'] <= box['vw'], box)
            ctx.close()
        # 我的 → 设置 → 「iOS 专属功能」 (语流 C1, 2026-11-25): only in an app that has its own settings page (FlowApp.has('settings')),
        # one line at 375 px, and a tap asks the app to open it; not in a browser, nor in an app without one
        rows = {}
        for name, init in (('iOS app', "window.__calls = []; window.FlowApp = { v: 1, platform: 'ios', has: k => k === 'settings', call: c => { window.__calls.push(c); return Promise.resolve(true); } };"),
                           ('Android app without one', "window.FlowApp = { v: 1, platform: 'android', has: k => k === 'notify', call: () => Promise.resolve() };"), ('browser', '')):
            ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
            if init:
                ctx.add_init_script(init)
            pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
            pg.goto(BASE + '/#/me', wait_until='load'); settle(pg); pg.wait_for_timeout(300)
            row = pg.evaluate("() => { const r = document.getElementById('meApp'); if (!r) return null; const t = r.querySelector('.t').getBoundingClientRect(), v = r.querySelector('.v').getBoundingClientRect(); "
                              "return { text: r.innerText.replace(/\\s+/g, ' ').trim(), group: r.closest('.me-sec').getAttribute('aria-label'), one: Math.abs(t.top - v.top) < 6 && r.getBoundingClientRect().height <= 64 }; }")
            if row:
                pg.click('#meApp'); pg.wait_for_timeout(200); row['calls'] = pg.evaluate('window.__calls || []')
            rows[name] = [row, errs[:2]]
            ctx.close()
        # the microphone refused in an app: the way to turn it on in that system's own settings (HarmonyOS: 语流 C4); a
        # platform not listed gets no other system's path (it once fell back to the iPhone's)
        said = {}
        for plat in ('harmony', 'ios', 'someos'):
            ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True)
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
            ctx.add_init_script("try { localStorage.setItem('flow-mic-explained', '1'); } catch (e) {} window.FlowApp = { v: 1, platform: '" + plat + "', has: k => k === 'rec', "
                                "rec: { ask: () => Promise.resolve(false) }, on: () => () => {}, call: () => Promise.resolve(null) };")
            pg = ctx.new_page(); pg.goto(BASE + '/#/sounds/th-s', wait_until='load'); settle(pg); pg.wait_for_selector('#view .icon-btn.rec', timeout=8000)
            pg.click('#view .icon-btn.rec'); pg.wait_for_timeout(600)
            said[plat] = pg.evaluate("(document.querySelector('.toast') || {}).textContent || ''")
            ctx.close()
        check(dev, 'the microphone refused in an app: HarmonyOS gets its own settings path, iOS its own, an unknown system no other one',
              '应用和元服务 → 语流 → 麦克风' in said['harmony'] and 'iPhone 的「设置 → 语流 → 麦克风」' in said['ios'] and 'iPhone' not in said['someos'] and '系统设置里找到语流' in said['someos'], said)
        # 语流's iOS app saving power (低电量模式, iOS 27: FlowApp 'frugal', C1): 今日 fetches nothing ahead (the other tabs,
        # today's texts kept offline), as with Save-Data; the app not saving: it does
        ahead = {}
        for name, on in (('saving', 'true'), ('not saving', 'false')):
            ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True)
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
            ctx.add_init_script("window.FlowApp = { v: 1, platform: 'ios', has: k => k === 'frugal', call: c => Promise.resolve(c === 'app.frugal' ? { on: " + on + " } : null), on: () => () => {} };")
            pg = ctx.new_page(); seen = []
            pg.on('request', lambda q: seen.append(q.url) if '/api/next/vocab' in q.url or '/api/next/material' in q.url else None)
            pg.goto(BASE + '/', wait_until='load'); settle(pg); pg.wait_for_timeout(4000)
            ahead[name] = len(seen)
            ctx.close()
        check(dev, 'the iOS app saving power: 今日 fetches nothing ahead; not saving, it does', ahead['saving'] == 0 and ahead['not saving'] > 0, ahead)
        ios = rows['iOS app'][0] or {}
        check(dev, '我的 → 设置: 「iOS 专属功能 · 锁屏、小组件、Siri 等」 in the iOS app, one line at 375 px, a tap opens the app\'s own page (app.settings)',
              ios.get('group') == '设置' and 'iOS 专属功能' in ios.get('text', '') and '锁屏、小组件、Siri 等' in ios.get('text', '') and ios.get('one') and ios.get('calls') == ['app.settings'], rows)
        check(dev, '我的: no 「专属功能」 row in a browser, or in an app without a settings page of its own; no script errors',
              rows['browser'][0] is None and rows['Android app without one'][0] is None and not any(e for _, e in rows.values()), rows)
        # 语流 B8's audit: 知道了 on one line on a phone; 复习 and 测词汇量 name themselves to a screen reader (a hidden h1);
        # 词汇辨析's round is one screen like 复习, 怎么区分 folded from the second question; a word page with no words yet
        # shows how to start, not counts of 0, a search box and filters
        for w in (375, 390):
            ctx = browser.new_context(viewport={'width': w, 'height': 667 if w == 375 else 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
            pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
            pg.goto(BASE + '/#/cards', wait_until='load'); settle(pg)
            pg.evaluate("localStorage.setItem('flow-next-review-cache:' + JSON.parse(localStorage.getItem('flow-snap')).owner, JSON.stringify({at: Date.now(), q: {items: []}})); localStorage.removeItem('flow-know-tip')")
            pg.evaluate(TIP_BACK, 'know-side')  # put away above, and kept on the account since 2026-11-26 (08-tips.js)
            pg.reload(wait_until='load'); settle(pg)  # the page's own copy of the list is read once
            go(pg, '#/review'); pg.wait_for_selector('#knowTipOk', timeout=8000)
            ok = pg.evaluate("(() => { const b = document.getElementById('knowTipOk'), g = document.createRange(); g.selectNodeContents(b); return { lines: new Set([...g.getClientRects()].map(x => Math.round(x.top))).size, h: Math.round(b.getBoundingClientRect().height), text: b.textContent }; })()")
            check(dev, f'{w}px: 知道了 on one line, not 知道 / 了', ok['lines'] <= 1, ok)
            h1 = pg.evaluate("[...document.querySelectorAll('main h1')].map(h => h.textContent)")
            go(pg, '#/vocab/test'); pg.wait_for_selector('.vtest [data-a]', timeout=8000)
            h1t = pg.evaluate("[...document.querySelectorAll('main h1')].map(h => h.textContent)")
            if w == 375:
                check(dev, '复习 and 测词汇量 have a heading for a screen reader: 复习单词, 测词汇量', h1 == ['复习单词'] and h1t == ['测词汇量'], [h1, h1t])
            ctx.close()
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/#/words/confuse', wait_until='load'); settle(pg)
        grp = pg.evaluate("(() => { const a = document.querySelector('#view a.btn[href^=\"#/words/confuse/\"]'); return a ? a.getAttribute('href') : null; })()")
        if grp:
            go(pg, grp); pg.wait_for_selector('#mixQ .ans', timeout=8000); pg.wait_for_timeout(300)
            cf = lambda: pg.evaluate("({ page: document.scrollingElement.scrollHeight, H: innerHeight, tabs: !!document.querySelector('.tabs') && getComputedStyle(document.querySelector('.tabs')).display !== 'none', how: document.getElementById('cfHow').open, last: Math.round(Math.max(...[...document.querySelectorAll('#mixQ .ans')].map(b => b.getBoundingClientRect().bottom))) })")
            a1 = cf()
            pg.click('#mixQ .ans'); pg.wait_for_selector('#mixNext', timeout=4000); pg.click('#mixNext'); pg.wait_for_selector('#mixQ .ans:not([disabled])', timeout=4000); pg.wait_for_timeout(300)
            a2 = cf()
            check(dev, '词汇辨析 on a phone (390×844): no tabs while answering, 怎么区分 open for the first question and folded from the second',
                  not a1['tabs'] and a1['how'] and not a2['how'], [a1, a2])
            check(dev, '词汇辨析 at 390×844: both questions one screen, the last answer on it', a1['page'] <= a1['H'] and a2['page'] <= a2['H'] and a2['last'] <= a2['H'], [a1, a2])
            pg.click('#cfHow summary'); pg.wait_for_timeout(150)
            check(dev, '词汇辨析: a tap on 怎么区分 opens it again', pg.evaluate("document.getElementById('cfHow').open"), None)
            # a short screen (Safari's bars showing on an iPhone SE, 375×553; borrow / lend and make / do, the longest two):
            # the first question starts folded, as it would not fit open, and fits
            pg.set_viewport_size({'width': 375, 'height': 553}); go(pg, '#/words/confuse'); go(pg, '#/words/confuse/borrow-lend,make-do')
            pg.wait_for_selector('#mixQ .ans', timeout=8000); pg.wait_for_timeout(300)
            a0 = cf()
            check(dev, '词汇辨析 at 375×553: 怎么区分 starts folded on the first question (it would not fit open), which fits one screen', not a0['how'] and a0['page'] <= a0['H'] and a0['last'] <= a0['H'], a0)
        else:
            check(dev, '词汇辨析: a group to practise', False, 'no group on #/words/confuse')
        check(dev, 'no script errors (B8 audit pages)', not errs, errs[:3])
        ctx.close()
        ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['nowords']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/#/cards', wait_until='load'); settle(pg)
        e = pg.evaluate("({ start: !!document.querySelector('#view a[href=\"#/vocab/plan\"].btn'), stats: !!document.getElementById('vStats'), search: !!document.getElementById('sf'), chips: !!document.querySelector('#view [data-f]'), count: /共 0 个/.test(document.getElementById('view').textContent) })")
        check(dev, 'no words yet: the word page shows how to start, without counts of 0, the search box or the filters',
              e['start'] and not e['stats'] and not e['search'] and not e['chips'] and not e['count'], e)
        check(dev, 'no script errors (no words yet)', not errs, errs[:3])
        ctx.close()
        # 点卡片作答 (the owner, 2026-11-25): the front card's left, middle and right thirds are the three buttons below, 认识 on
        # its side; only the front, which sends nothing (撤销 turns the card back); the word plays and answers nothing; the
        # back's card answers nothing; on by default with a finger, off with a mouse; a first-time guide, put away by a tap
        ZONE_JS = """() => ({ front: !!document.querySelector('.ractions [data-claim]'), back: !!document.querySelector('.open-card'),
          rates: [...document.querySelectorAll('.ractions [data-rate]')].map(b => b.dataset.rate), guide: !!document.getElementById('zoneGuide'),
          undo: !!document.querySelector('#undo:not([disabled])') })"""
        def steady(pg):  # the card drawn and left as it is for 700 ms: a new or redrawn card takes no tap for 600 ms (60-review.js)
            for _ in range(8):
                pg.wait_for_selector('#view .review [data-claim], #view .review.zoned', timeout=8000)
                pg.evaluate("window.__steady = document.querySelector('#view .review')"); pg.wait_for_timeout(700)
                if pg.evaluate("!!(window.__steady && window.__steady.isConnected)"):
                    return
        def tap_card(pg, third, down=None):  # a third of the card (0 left, 1 middle, 2 right): just under the word's phonetics
            # (the word stays at the top of the card, its letters play it), or `down` of the card's height
            r = pg.evaluate("""() => { const r = document.querySelector('.review').getBoundingClientRect(), p = document.querySelector('.review .ph');
              return [r.left, r.top, r.width, r.height, p ? p.getBoundingClientRect().bottom - r.top + 28 : 24]; }""")
            pg.touchscreen.tap(r[0] + r[2] * (third * 2 + 1) / 6, r[1] + (r[3] * down if down else r[4])); pg.wait_for_timeout(350)
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['zones']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        posts = []; pg.on('request', lambda r: posts.append(r.url) if r.method == 'POST' and re.search(r'/api/next/review(/undo)?$', r.url) else None)
        pg.goto(BASE + '/#/cards', wait_until='load'); settle(pg)
        go(pg, '#/review'); steady(pg)  # a new card takes no tap in its first 600 ms
        z0 = pg.evaluate(ZONE_JS)
        labels = pg.evaluate("[...document.querySelectorAll('#zoneGuide span')].map(s => s.textContent)")
        pg.screenshot(path=str(OUT / 'review-side-zone-guide.png'))
        tap_card(pg, 2); pg.wait_for_timeout(300); z1 = pg.evaluate(ZONE_JS)
        check(dev, '点卡片作答 on a phone by default: the first time the three parts are drawn (不认识 / 模糊 / 认识), and a tap puts it away without answering',
              z0['guide'] and labels == ['不认识', '模糊', '认识'] and not z1['guide'] and z1['front'], [z0, labels, z1])
        pg.touchscreen.tap(*pg.evaluate("(() => { const r = document.querySelector('.review .tapsay').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")); pg.wait_for_timeout(350)
        check(dev, '点卡片作答: a tap on the word plays it and answers nothing', pg.evaluate(ZONE_JS)['front'], pg.evaluate(ZONE_JS))
        def tap_part(pg, part):  # a third (0 left, 1 middle, 2 right) of the back, at its meaning line
            r = pg.evaluate("() => { const r = document.querySelector('.review').getBoundingClientRect(), m = document.querySelector('.open-card .mean-a, .open-card .ph').getBoundingClientRect(); return [r.left, r.width, m.top + m.height / 2]; }")
            pg.touchscreen.tap(r[0] + r[1] * (part * 2 + 1) / 6, r[2]); pg.wait_for_timeout(450)
        DEF_JS = "(() => { const b = document.querySelector('.ractions [data-rate].def'); return b ? b.dataset.rate : null; })()"
        LAB_JS = "[...document.querySelectorAll('.ractions [data-rate]')].map(b => b.firstChild.textContent)"
        bodies = []; pg.on('request', lambda r: bodies.append(r.post_data_json) if r.method == 'POST' and r.url.endswith('/api/next/review') else None)
        tap_card(pg, 2); pg.wait_for_timeout(300); z2 = pg.evaluate(ZONE_JS)
        bl = pg.evaluate("[...document.querySelectorAll('#zoneGuide span')].map(s => s.textContent)")
        pg.screenshot(path=str(OUT / 'review-side-zone-back.png'))
        check(dev, '一以贯之: 认识 (right third) → the back has the same three parts, 记错了 · 模糊 · 没错, 没错 framed; nothing sent; its parts drawn the first time',
              z2['back'] and z2['rates'] == ['again', 'hard', 'good'] and pg.evaluate(DEF_JS) == 'good' and not posts and bl == ['记错了', '模糊', '没错'], [z2, bl, pg.evaluate(DEF_JS), posts])
        pg.touchscreen.tap(*pg.evaluate("(() => { const r = document.querySelector('.review').getBoundingClientRect(); return [r.left + 20, r.top + 40]; })()")); pg.wait_for_timeout(700)  # puts the guide away
        pg.click('#undo'); pg.wait_for_timeout(300); z4 = pg.evaluate(ZONE_JS)
        check(dev, '撤销 on the back turns the card back to its front, nothing sent', z4['front'] and not z4['back'] and not posts, [z4, posts])
        pg.wait_for_timeout(500); tap_card(pg, 2); pg.wait_for_timeout(500)
        tap_part(pg, 2); z5 = pg.evaluate(ZONE_JS)
        check(dev, '一以贯之: on the back the right third is 没错 — rated good, the next card comes', [b.get('rating') for b in bodies] == ['good'] and z5['front'], [bodies, z5])
        pg.wait_for_timeout(500); tap_card(pg, 0); pg.wait_for_timeout(500)
        lab, df = pg.evaluate(LAB_JS), pg.evaluate(DEF_JS)
        tap_part(pg, 0); z7 = pg.evaluate(ZONE_JS)
        check(dev, '一以贯之: 不认识 (left) → 不认识 · 模糊 · 其实认识, 不认识 framed; the left third rates again',
              lab == ['不认识', '模糊', '其实认识'] and df == 'again' and [b.get('rating') for b in bodies] == ['good', 'again'] and z7['front'], [lab, df, bodies, z7])
        pg.wait_for_timeout(500); tap_card(pg, 1); pg.wait_for_timeout(500)
        df2 = pg.evaluate(DEF_JS)
        touch_swipe(pg, '.review', -160); pg.wait_for_timeout(500)
        check(dev, '一以贯之: 模糊 (middle) frames 模糊 on the back; a left swipe there is the left part (记错了: again), as on the front',
              df2 == 'hard' and [b.get('rating') for b in bodies] == ['good', 'again', 'again'], [df2, bodies])
        pg.wait_for_timeout(500)
        w0 = (pg.text_content('.review .wordbig') or '').strip()
        pg.click('#easyBtn'); pg.wait_for_timeout(500)
        bar = pg.text_content('.easy-bar') or ''; w1 = (pg.text_content('.review .wordbig') or '').strip()
        pg.click('.easy-bar button'); pg.wait_for_timeout(600); w2 = (pg.text_content('.review .wordbig') or '').strip()
        check(dev, '太简单 (under the bar, right end, out of the three parts): the card leaves at once, 「已标为太简单 … 撤销」 for six seconds, 撤销 brings it back',
              w0 and w1 != w0 and '已标为太简单' in bar and w2 == w0 and not pg.query_selector('.easy-bar'), [w0, w1, bar, w2])
        # 太简单's 44 px reach past its 32-px box onto the card's top edge (B9, 2026-11-26): the card comes later in the page
        # and is positioned, so it used to cover that part — a tap 3 px low turned the card over as 认识
        pg.wait_for_timeout(700)
        below = pg.evaluate("""() => { const b = document.getElementById('easyBtn').getBoundingClientRect(), x = b.left + b.width / 2, y = b.bottom + 6;
          const e = document.elementFromPoint(x, y); return { x, y, hit: e ? (e.closest('#easyBtn') ? 'easyBtn' : (e.id || e.className || e.tagName).toString().slice(0, 30)) : null }; }""")
        n_rated = len(bodies); pg.touchscreen.tap(below['x'], below['y']); pg.wait_for_timeout(500)
        bar3, turned = bool(pg.query_selector('.easy-bar')), bool(pg.query_selector('#view .open-card'))
        check(dev, '太简单: a tap 6 px under its box is still 太简单 (its 44 px), not the card\'s 认识', below['hit'] == 'easyBtn' and bar3 and not turned and len(bodies) == n_rated, [below, bar3, turned])
        if bar3:
            pg.click('.easy-bar button'); pg.wait_for_timeout(700)
        # leaving while an answer is being saved (the save made slow here): nothing of the review is drawn over the next page
        pg.evaluate("""() => { const f = window.fetch; window.fetch = (u, o) => String(u).endsWith('/api/next/review') && o && o.method === 'POST'
          ? new Promise(r => setTimeout(r, 900)).then(() => f(u, o)) : f(u, o); }""")
        pg.wait_for_timeout(700); pg.click('.ractions [data-claim="know"]'); pg.wait_for_timeout(700); pg.click('.ractions [data-rate="good"]')
        pg.evaluate("location.hash = '#/cards'"); pg.wait_for_timeout(1800)
        left_ok = pg.evaluate("() => [!!document.querySelector('#listSlot'), !document.querySelector('#view .review'), (document.querySelector('#view h1') || {}).textContent]")
        check(dev, 'leaving while an answer is saved: the next page stays, no review card drawn over it', left_ok[0] and left_ok[1], left_ok)
        go(pg, '#/review'); pg.wait_for_selector('[data-claim]', timeout=8000)
        pg.evaluate(PREF_SET, {'know': 'left'}); pg.reload(wait_until='load'); steady(pg)  # kept with the account since 2026-11-26
        tap_card(pg, 0); z6 = pg.evaluate(ZONE_JS)
        check(dev, '点卡片作答 with 「认识」 on the left: the left third is 认识, and the back is mirrored too (没错 · 模糊 · 记错了)', z6['back'] and z6['rates'] == ['good', 'hard', 'again'], z6)
        if pg.query_selector('#undo:not([disabled])'):  # nothing to take back if the tap above did not answer (that check says so)
            pg.click('#undo'); pg.wait_for_timeout(300)
        pg.evaluate("localStorage.setItem('flow-tap-zones', '0')"); pg.reload(wait_until='load'); steady(pg)
        tap_card(pg, 0)
        check(dev, '点卡片作答 off (我的 → 设置): a tap on the card does nothing', pg.evaluate(ZONE_JS)['front'], pg.evaluate(ZONE_JS))
        check(dev, 'no script errors (点卡片作答)', not errs, errs[:3])
        pg.evaluate(PREF_SET, {'know': 'right'})  # the next device of this account starts from the default
        ctx.close()
        ctx = browser.new_context(viewport={'width': 1280, 'height': 900}, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['zones']['token'], 'url': BASE}])
        pg = ctx.new_page()
        pg.goto(BASE + '/#/review', wait_until='load'); pg.wait_for_selector('[data-claim]', timeout=8000); pg.wait_for_timeout(300)
        r = pg.evaluate("(() => { const r = document.querySelector('.review').getBoundingClientRect(); return [r.left + r.width * 5 / 6, r.top + 24]; })()")
        pg.mouse.click(*r); pg.wait_for_timeout(300)
        check(dev, '点卡片作答 with a mouse: off by default, a click into the card answers nothing, no guide', pg.evaluate(ZONE_JS)['front'] and not pg.evaluate(ZONE_JS)['guide'], pg.evaluate(ZONE_JS))
        pg.keyboard.press('ArrowDown'); pg.wait_for_timeout(300); k1 = pg.evaluate(ZONE_JS); d1 = pg.evaluate("(() => { const b = document.querySelector('.ractions [data-rate].def'); return b ? b.dataset.rate : null; })()")
        pg.keyboard.press('Enter'); pg.wait_for_timeout(500); k2 = pg.evaluate(ZONE_JS)
        pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(300); k3 = pg.evaluate(ZONE_JS)
        check(dev, 'keys, one rule: ↓ is 模糊 (its back frames 模糊, ↵ takes it), → is 认识, the back again ← · ↓ · →',
              k1['back'] and k1['rates'] == ['again', 'hard', 'good'] and d1 == 'hard' and k2['front'] and k3['back'] and k3['rates'] == ['again', 'hard', 'good'], [k1, d1, k2, k3])
        # the owner's Mac (2026-11-28, 「下面认不认识那个栏目要固定，中间可以上下滑动」): on a computer too the buttons stay at
        # the bottom of the window, in the same place on both sides, and the line on top (结束 · 撤销 · 简|详) under the top
        # bar; a long 详细 answer scrolls between them, and at its end nothing of it is behind the buttons
        # 540 high: the 详细 answer longer than the window (from 960 there is no top bar, so 600 held it all); above 500,
        # where a short landscape screen lets the line on top scroll away (80-flat.css)
        pg.set_viewport_size({'width': 1280, 'height': 540})
        pg.evaluate("localStorage.setItem('flow-card-view-review', 'detailed'); localStorage.setItem('flow-card-view-new', 'detailed')")
        go(pg, '#/cards'); go(pg, '#/review'); pg.wait_for_selector('.ractions [data-claim]', timeout=8000); pg.wait_for_timeout(400)
        f = pg.evaluate(FIXED_BAR_JS)
        pg.keyboard.press('ArrowRight'); pg.wait_for_selector('#view .open-card', timeout=4000); pg.wait_for_timeout(400)
        b0 = pg.evaluate(FIXED_BAR_JS)
        pg.evaluate("window.scrollTo(0, document.scrollingElement.scrollHeight)"); pg.wait_for_timeout(300); b1 = pg.evaluate(FIXED_BAR_JS)
        check(dev, 'a computer (1280×540): the buttons at the bottom of the window on both sides, the same place, before and after scrolling the answer',
              f['bottom'] == b0['bottom'] == b1['bottom'] and b1['bottom'] <= b1['H'] and b1['bottom'] >= b1['H'] - 60, [f, b0, b1])  # the 1 / 12 line is under them
        check(dev, 'a computer: the line on top stays under the top bar while the answer scrolls, and nothing of the answer is behind the buttons at its end',
              b1['scrolled'] > 0 and abs(b1['head'] - b1['barH']) <= 1 and b1['last'] <= b1['top'] + 1, [b0, b1])
        ctx.close()
        # 平板 (B8, 2026-12-09; the user: 「横屏的界面左边右边都是空白……点右边它就是没错，点左边就是记错了」): on an iPad
        # the whole width is the three parts, nothing drawn at the edges (the user 12-09: 「平板左右都不要显示这种条条」) —
        # the part under a finger lights up while it is down, fades when it lifts, goes at once when it moves; sideways the back is two columns,
        # upright one, and turning keeps the card and its side; the keys show on the buttons once a key is pressed; the
        # tablet's own guide once, even where the phone's was seen
        TAB_JS = """() => { const c = document.querySelector('#view .review'), r = c.getBoundingClientRect(), w = c.querySelector('.wordbig');
          const sp = c.querySelector('.tsplit'), kh = document.querySelector('.ractions small.kh'), cls = x => x.className.split(' ')[0];
          return { left: Math.round(r.left), right: Math.round(innerWidth - r.right), guide: (document.querySelector('#zoneGuide p') || {}).textContent || '',
                   rails: [...c.querySelectorAll('.zrail')].map(z => [z.classList.contains('zl') ? 'L' : 'R', z.textContent, getComputedStyle(z).display]),
                   parts: [...document.querySelectorAll('.zone-part')].map(z => [z.className, Math.round(z.getBoundingClientRect().left), Math.round(z.getBoundingClientRect().width), +getComputedStyle(z).opacity, +getComputedStyle(z).zIndex]),
                   pressed: [...document.querySelectorAll('.ractions .zone-on')].map(b => b.dataset.rate || b.textContent.trim()),
                   front: !!document.querySelector('.ractions [data-claim]'), back: c.classList.contains('open-card'), word: w ? w.textContent.trim() : '',
                   wtop: w ? Math.round(w.getBoundingClientRect().top) : null, def: (document.querySelector('.ractions [data-rate].def') || {dataset: {}}).dataset.rate || null,
                   cols: sp ? [...sp.children].map(k => [...k.children].map(cls)) : null, order: [...c.querySelectorAll('.mean-a, .exs, .ex-wrap, .wmore')].map(cls),
                   kh: kh ? getComputedStyle(kh).display : null, kbd: document.documentElement.classList.contains('kbd'), wide: document.scrollingElement.scrollWidth - innerWidth }; }"""
        TIP_SEEN = """async name => { const s = await (await fetch('/api/session')).json();
          await fetch('/api/next/tips', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': s.user.csrf }, body: JSON.stringify({ tip: name }) }); }"""
        ctx = browser.new_context(viewport={'width': 1180, 'height': 820}, is_mobile=True, has_touch=True, device_scale_factor=1, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['tablet-zones']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/#/cards', wait_until='load'); settle(pg)
        pg.evaluate(TIP_SEEN, 'review-zones'); pg.evaluate("localStorage.setItem('flow-card-view-review', 'detailed'); localStorage.setItem('flow-tap-guide', '1')")  # the phone's guide seen
        pg.reload(wait_until='load'); settle(pg); go(pg, '#/review'); steady(pg)
        t0 = pg.evaluate(TAB_JS)
        check(dev, 'iPad sideways (1180×820): the card is the whole width, no strips at its edges, no part lit before a finger is down, nothing wider than the screen',
              t0['left'] <= 24 and t0['right'] <= 24 and t0['rails'] == [] and t0['parts'] == [] and t0['wide'] <= 0, t0)
        check(dev, 'iPad: its own guide once, though the phone\'s was seen (the whole screen is three parts, keys too)', t0['guide'].startswith('整个屏幕分左、中、右三块') and '←' in t0['guide'], t0['guide'])
        pg.touchscreen.tap(590, 420); pg.wait_for_timeout(300)  # puts the guide away, answers nothing
        cdp = ctx.new_cdp_session(pg); touch = lambda kind, x=0, y=0: cdp.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': [] if kind == 'touchEnd' else [{'x': x, 'y': y}]})
        steady(pg); touch('touchStart', 1150, 560); tm0 = pg.evaluate(TAB_JS); touch('touchMove', 1150, 470); pg.wait_for_timeout(100); tm1 = pg.evaluate(TAB_JS)
        touch('touchEnd'); pg.wait_for_timeout(500); tm2 = pg.evaluate(TAB_JS)
        check(dev, 'iPad: a finger down at the right edge lights the right third (认识) at once; moving it (a scroll) takes it away, and it answers nothing',
              len(tm0['parts']) == 1 and 'good' in tm0['parts'][0][0] and tm0['parts'][0][1] >= 760 and tm0['parts'][0][3] >= .3 and len(tm0['pressed']) == 1
              and tm1['parts'] == [] and tm1['pressed'] == [] and tm2['front'] and not tm2['back'], [tm0, tm1, tm2])
        steady(pg); touch('touchStart', 30, 420); pg.wait_for_timeout(150); th = pg.evaluate(TAB_JS)  # on the left edge, beside where the old card ended
        check(dev, 'iPad: while a finger is down at the left edge, the left third is lit red (不认识) under the words, the whole third, its button pressed with it, and nothing is answered yet',
              len(th['parts']) == 1 and 'again' in th['parts'][0][0] and th['parts'][0][1] <= 24 and 340 <= th['parts'][0][2] <= 420 and .3 <= th['parts'][0][3] <= .6
              and th['parts'][0][4] < 0 and len(th['pressed']) == 1 and th['front'] and not th['back'], th)
        touch('touchEnd'); pg.wait_for_timeout(500)
        t1 = pg.evaluate(TAB_JS)
        check(dev, 'iPad: lifting it there (outside the old 560 card) is 不认识: the back shows, 不认识 framed, the lit part gone, no button left pressed', t1['back'] and t1['def'] == 'again' and t1['parts'] == [] and t1['pressed'] == [], t1)
        check(dev, 'iPad sideways: the back is two columns (the meaning on the left), the word where it was on the front',
              t1['cols'] is not None and 'mean-a' in t1['cols'][0] and len(t1['cols'][1]) > 0 and t1['wtop'] == t0['wtop'], t1)
        pg.wait_for_selector('#zoneGuide', timeout=4000); g = pg.evaluate(TAB_JS)['guide']  # the back's own guide, the first time
        steady(pg); pg.touchscreen.tap(590, 300); pg.wait_for_timeout(300); tg = pg.evaluate(TAB_JS)  # a turned card takes no tap for 600 ms
        check(dev, 'iPad: the back\'s guide once, put away by a tap that answers nothing', g.startswith('翻面也是这三块') and not tg['guide'] and tg['back'] and tg['def'] == 'again', [g, tg])
        pg.set_viewport_size({'width': 820, 'height': 1180}); pg.wait_for_timeout(400); t2 = pg.evaluate(TAB_JS)
        check(dev, 'iPad turned upright: the same card and side, one column again, the meaning before the examples',
              t2['back'] and t2['word'] == t1['word'] and t2['def'] == 'again' and t2['cols'] is None and t2['order'][:1] == ['mean-a'] and t2['wide'] <= 0, t2)
        pg.set_viewport_size({'width': 1180, 'height': 820}); pg.wait_for_timeout(400); t3 = pg.evaluate(TAB_JS)
        check(dev, 'iPad sideways again: two columns again, still that card', t3['back'] and t3['word'] == t1['word'] and t3['cols'] == t1['cols'], [t1['cols'], t3['cols']])
        check(dev, 'iPad, no key pressed yet: no key hints on the buttons', t3['kh'] == 'none' and not t3['kbd'], t3)
        steady(pg); pg.touchscreen.tap(1150, 420); pg.wait_for_timeout(500); t4 = pg.evaluate(TAB_JS)
        check(dev, 'iPad: on the back a tap at the right edge is 没错: the next card', t4['front'] and t4['word'] != t1['word'], t4)
        steady(pg); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(500); t5 = pg.evaluate(TAB_JS)
        check(dev, 'iPad with a keyboard: → is 认识, and from then on the buttons show ← ↓ →', t5['back'] and t5['def'] == 'good' and t5['kbd'] and t5['kh'] == 'block', t5)
        pg.reload(wait_until='load'); settle(pg); go(pg, '#/review'); steady(pg); t6 = pg.evaluate(TAB_JS)
        check(dev, 'iPad, next time: the guide is not drawn again; the keys still known on this tablet', not t6['guide'] and t6['kbd'], t6)
        pg.set_viewport_size({'width': 600, 'height': 820}); pg.wait_for_timeout(400); t7 = pg.evaluate(TAB_JS)
        check(dev, 'iPad in Split View narrower than a tablet: nothing at the edges, nothing wider than the screen', t7['rails'] == [] and t7['parts'] == [] and t7['wide'] <= 0, t7)
        pg.set_viewport_size({'width': 1180, 'height': 820}); go(pg, '#/vocab/test'); pg.wait_for_selector('.vtest', timeout=8000)
        mw = pg.evaluate("Math.round(document.querySelector('main').getBoundingClientRect().width)")
        check(dev, 'iPad: 测词汇量 keeps its own width (only the word review takes the whole screen)', mw <= 800, mw)
        check(dev, 'no script errors (平板复习)', not errs, errs[:3])
        ctx.close()
        # A real image element (served locally) on one card throughout folding and rotation.
        ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True,
                                  locale='zh-CN', service_workers='block', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['screen']['token'], 'url': BASE}])
        ctx.add_init_script("""localStorage.setItem('flow-def-lang', JSON.stringify('both'));
          localStorage.setItem('flow-next-text', JSON.stringify({look:'big'}))""")
        pg = ctx.new_page()
        pg.route('**/api/next/prefs', lambda r: r.fulfill(json={'prefs': {'def_lang':'both','look':'big'}}))
        picture = {'w':'worm','v':'test'}
        long_card = False
        def illustrated(r):
            res = r.fetch()
            row = res.json()
            row['items'][0].update(text='worm', phonetic='[wɜːm]', meaning='n. 蠕虫；v. 蠕动',
                meaning_en='n. a small animal with a long soft body and no legs\nv. to move by twisting the body',
                image=picture, kind='word', mode='recognize', extras=[], more={}, roots=[])
            if long_card:
                row['items'][0].update(text='internationalization', phonetic='/ˌɪntənæʃənəlaɪˈzeɪʃən/',
                    meaning='n. 国际化；使产品、服务或软件适应不同语言、文字和地区习惯的过程',
                    meaning_en='n. Designing a product so it can be adapted to different languages and cultures without changing its core design.')
            r.fulfill(response=res, json=row)
        pg.route('**/api/next/review', illustrated)
        pg.route('**/img/words/**', lambda r: r.fulfill(content_type='image/svg+xml',
            body='<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512"><circle cx="256" cy="256" r="120"/></svg>'))
        pg.goto(BASE + '/#/review')
        pg.wait_for_selector('.wordbig')
        if pg.query_selector('#zoneGuide'):
            pg.eval_on_selector('#zoneGuide', 'e=>e.click()')
        pg.click('[data-claim=know]')
        pg.wait_for_selector('.wpic-hi')
        pg.wait_for_timeout(700)
        if pg.query_selector('#zoneGuide'):
            pg.eval_on_selector('#zoneGuide', 'e=>e.click()')
        pg.evaluate("window.testPic = document.querySelector('.wpic-hi')")
        for w, h in [(320,568), (568,320), (720,740), (1180,820), (390,844)]:
            pg.set_viewport_size({'width': w, 'height': h})
            pg.evaluate('scrollTo(0,0)')
            pg.wait_for_timeout(400)
            fit = pg.evaluate("""() => {
              const box = s => document.querySelector(s).getBoundingClientRect();
              const d = box('.def-en'), i = box('.wpic-box'), a = box('.ractions .choice');
              return [testPic === document.querySelector('.wpic-hi') && testPic.naturalWidth > 0,
                d.left >= 0 && d.right <= innerWidth + 1, i.bottom <= a.top + 1, a.bottom <= innerHeight + 1,
                // In shallow landscape the pronunciation sits beside the image and definitions span the next row.
                innerWidth >= 480 && innerHeight <= 460
                  ? d.top >= i.bottom && box('.review-term .ph').right <= i.left + 1
                  : innerWidth >= 520 ? d.right <= i.left : d.top >= i.bottom,
                document.documentElement.scrollWidth <= innerWidth]; }""")
            pg.evaluate('scrollTo(0,document.documentElement.scrollHeight)')
            pg.wait_for_timeout(250)
            end = pg.evaluate("document.querySelector('.def-en').getBoundingClientRect().bottom <= document.querySelector('.ractions .choice').getBoundingClientRect().top + 1")
            check(dev, f'图文词卡 {w}×{h}: image retained, bilingual text reachable, controls clear', all(fit) and end, [fit, end])
        # A long headword and its pronunciation compete for the same row. The gradient starts
        # above the buttons, so measuring against .choice alone misses part of the illustration.
        long_card = True
        pg.evaluate("localStorage.setItem('flow-card-view-review','detailed')")
        for illustrated_card in (True, False):
            picture = {'w':'internationalization','v':'test'} if illustrated_card else None
            pg.set_viewport_size({'width':480, 'height':320})
            pg.reload()
            pg.wait_for_selector('.wordbig')
            if pg.query_selector('#zoneGuide'):
                pg.eval_on_selector('#zoneGuide', 'e=>e.click()')
            pg.tap('[data-claim=know]')
            pg.wait_for_selector('.mean-pos .def-en')
            if illustrated_card:
                pg.wait_for_function("() => document.querySelector('.wpic-hi')?.naturalWidth > 0")
            pg.evaluate("document.fonts.ready")
            for w in (480, 519, 520, 568, 520, 480):
                pg.set_viewport_size({'width':w, 'height':320})
                # The previous check reads the last line. Let resize restore that
                # position first, then explicitly return to the top to test the
                # first screen. test_card_rotation separately checks restoration.
                pg.wait_for_timeout(300)  # fitWords debounces resize by 120 ms
                pg.evaluate("scrollTo(0,0)")
                pg.wait_for_function("scrollY === 0")
                if pg.query_selector('#zoneGuide'):
                    pg.eval_on_selector('#zoneGuide', 'e=>e.click()')
                fit = pg.evaluate("""pictured => {
                  const el = s => document.querySelector(s), box = s => el(s).getBoundingClientRect();
                  const top = box('.rhead').bottom, limit = box('.ractions').top;
                  const word = el('.wordbig'), img = el('.wpic-hi'), range = document.createRange();
                  range.selectNodeContents(el('.mean-pos > span:not(.def-en)'));
                  const hit = b => {
                    const r = b.getBoundingClientRect();
                    return r.width >= 44 && r.height >= 44 && r.bottom <= innerHeight &&
                      b.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2));
                  };
                  const keys = [...document.querySelectorAll('.ractions [data-rate]')];
                  return {
                    word: word.scrollWidth <= word.clientWidth + 1 && box('.wordbig').top >= top - 1,
                    page: document.documentElement.scrollWidth <= innerWidth,
                    meaning: [...range.getClientRects()].some(r => r.width && r.top >= top && r.bottom <= limit),
                    picture: pictured ? !!(img && img.naturalWidth && img.offsetWidth && box('.wpic-box').top >= top &&
                      box('.wpic-box').bottom <= limit) : !el('.wpic,.picture-pair'),
                    controls: scrollY === 0 && keys.length === 3 && keys.every(hit) && hit(el('#sayW'))
                  };
                }""", illustrated_card)
                pg.evaluate('scrollTo(0,document.documentElement.scrollHeight)')
                pg.wait_for_timeout(100)
                fit['end'] = pg.evaluate("""() => {
                  const r = document.querySelector('.def-en').getBoundingClientRect();
                  return r.bottom > document.querySelector('.rhead').getBoundingClientRect().bottom &&
                    r.bottom <= document.querySelector('.ractions').getBoundingClientRect().top + 1;
                }""")
                check(dev, f'长词音标 {w}×320 picture={illustrated_card}: first sense and last line clear', all(fit.values()), fit)
        long_card = False
        pg.set_viewport_size({'width':390, 'height':844})
        # A broken animation can use only its own indexed still, with a separate cache version.
        pg.route('**/img/words-anim/**', lambda r: r.abort())
        for version in ('with-still', 'anim-only'):
            picture = {'w':'worm', 'k':'anim', 'v':version}
            if version == 'with-still':
                picture['img_v'] = 'still'
            pg.reload()
            pg.wait_for_selector('.wordbig')
            if pg.query_selector('#zoneGuide'):
                pg.eval_on_selector('#zoneGuide', 'e=>e.click()')
            pg.click('[data-claim=know]')
            pg.wait_for_selector('.open-card .def-en')
            if version == 'with-still':
                pg.wait_for_selector('.wpic-hi[src$="/512/worm.webp?v=still"]')
                pg.evaluate("window.testPic = document.querySelector('.wpic-hi')")
            else:
                pg.wait_for_selector('.wpic', state='detached')
            pg.set_viewport_size({'width':720, 'height':740})
            pg.wait_for_timeout(400)
            if version == 'with-still':
                check(dev, '图文词卡: failed animation keeps labelled still across rotation',
                      pg.evaluate("""testPic === document.querySelector('.picture-pair .wpic-hi') &&
                        testPic.naturalWidth > 0 && testPic.alt.includes('插图')"""))
            else:
                check(dev, '图文词卡: animation without still leaves no empty column after rotation',
                      not pg.query_selector('.picture-pair') and pg.is_visible('.open-card .def-en'))
            pg.set_viewport_size({'width':390, 'height':844})
        # The cached thumb is all an intermittent connection may leave us. A different
        # version each time avoids reusing a decoded image from the previous answer.
        pg.route('**/img/words/512/**', lambda r: r.abort())
        for picture_version in ('thumb-only', 'neither'):
            picture = {'w':'worm','v':picture_version}
            if picture_version == 'neither':
                pg.route('**/img/words/thumb/**', lambda r: r.abort())
            pg.reload()
            pg.wait_for_selector('.wordbig')
            if pg.query_selector('#zoneGuide'):
                pg.eval_on_selector('#zoneGuide', 'e=>e.click()')
            pg.click('[data-claim=know]')
            pg.wait_for_selector('.open-card .def-en')
            pg.wait_for_selector('.wpic-hi', state='detached')
            if picture_version == 'thumb-only':
                pg.set_viewport_size({'width':720, 'height':740})
                pg.wait_for_function("() => !document.querySelector('.wpic-lo') || document.querySelector('.wpic-lo').complete")
                pg.wait_for_timeout(300)
                ok = pg.evaluate("""() => {
                  const i = document.querySelector('.picture-pair .wpic-lo');
                  return !!(i && i.naturalWidth && i.alt && !i.hasAttribute('aria-hidden') && i.offsetWidth);
                }""")
                check(dev, '图文词卡: thumb still visible and labelled after full image fails and phone unfolds', ok)
            else:
                pg.wait_for_selector('.wpic', state='detached')
                check(dev, '图文词卡: no empty picture column when both sizes fail',
                      not pg.query_selector('.picture-pair') and pg.is_visible('.open-card .def-en'))
        ctx.close()
        # 复习卡 简洁 / 详细 (words-modes-plan.md; the owner, 2026-11-25): new words detailed, reviews simple by default; the
        # front asks the same (detailed adds a grey line of tags and history, no meaning); the back adds the meaning by part
        # of speech, examples beyond the first one tap away, the 词汇辨析 group and how well it is held; 简 / 详 at the top
        # switches it for that kind of card and keeps it, without answering; 我的 → 设置 → 背词 sets both
        MODE_JS = """() => ({ front: !!document.querySelector('.ractions [data-claim]'), back: !!document.querySelector('.open-card'), word: (document.querySelector('.review .wordbig') || {}).textContent,
          meta: (document.querySelector('.review .detail-line') || {}).textContent || '', pos: document.querySelectorAll('.mean-pos b').length, fold: !!document.querySelector('.ex-wrap.fold'),
          shown: [...document.querySelectorAll('.exs .ex')].filter(e => e.offsetParent !== null).length, all: document.querySelectorAll('.exs .ex').length,
          confuse: (document.querySelector('.conf-line') || {}).textContent || '', state: (document.querySelector('.mem-line') || {}).textContent || '',
          on: (document.querySelector('#vmode .on') || {}).textContent || '', mean: (document.querySelector('.review .mean-a') || {}).textContent || '' })"""
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['modes']['token'], 'url': BASE}])
        ctx.add_init_script("try { localStorage.setItem('flow-tap-guide', '1'); localStorage.setItem('flow-next-swipe-tip', '1'); } catch (e) {}")
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        posts = []; pg.on('request', lambda r: posts.append(r.url) if r.method == 'POST' and '/api/next/review' in r.url else None)
        pg.goto(BASE + '/#/cards', wait_until='load'); settle(pg)
        go(pg, '#/review'); pg.wait_for_selector('[data-claim]', timeout=8000); pg.wait_for_timeout(300)
        m1 = pg.evaluate(MODE_JS)
        check(dev, '复习卡: a review is 简洁 by default (no grey line, 简 marked)', m1['word'] == 'borrow' and not m1['meta'] and m1['on'] == '简', m1)
        pg.click('#vmode [data-v="detailed"]'); pg.wait_for_timeout(300); m2 = pg.evaluate(MODE_JS)
        check(dev, '简 / 详 at the top: the card turns 详细 in place, not an answer; the front gains tags and history only, no meaning',
              m2['front'] and m2['on'] == '详' and '第 3 次见' in m2['meta'] and '借' not in m2['meta'] and not m2['mean'] and not posts and pg.evaluate("localStorage.getItem('flow-card-view-review')") == 'detailed', m2)
        pg.click('.ractions [data-claim="know"]'); pg.wait_for_timeout(400); m3 = pg.evaluate(MODE_JS)
        check(dev, '详细 back: the meaning by part of speech, as many examples open as 简洁 (two) and the rest one tap away, borrow / lend from 词汇辨析, how well it is held',
              m3['back'] and m3['pos'] >= 2 and m3['shown'] == min(2, m3['all']) and (m3['all'] <= 2 or m3['fold']) and 'borrow / lend' in m3['confuse'] and '记得的把握' in m3['state'], m3)
        if pg.query_selector('#exMore'):
            pg.click('#exMore'); pg.wait_for_timeout(200); m4 = pg.evaluate(MODE_JS)
            check(dev, '详细 back: 再看 N 句 shows the other examples', not m4['fold'] and m4['shown'] == m4['all'], m4)
        pg.click('#vmode [data-v="simple"]'); pg.wait_for_timeout(300); m5 = pg.evaluate(MODE_JS)
        check(dev, '简 / 详 on the back: 简洁 again, the same back (no rating), at most two examples, no 词汇辨析 line',
              m5['back'] and m5['on'] == '简' and m5['all'] <= 3 and not m5['confuse'] and not m5['state'] and not posts, m5)
        pg.click('.ractions [data-rate="good"]'); pg.wait_for_timeout(600); m6 = pg.evaluate(MODE_JS)
        check(dev, '复习卡: a new word is 详细 by default (its own setting)', m6['word'] == 'lend' and m6['on'] == '详' and '新词' in m6['meta'], m6)
        go(pg, '#/me/habits'); pg.wait_for_selector('[data-hb="card_new"]')
        pg.click('[data-hb="card_new"][data-v="simple"]'); pg.wait_for_timeout(200)
        lab = '新词简洁' if pg.get_attribute('[data-hb="card_new"][data-v="simple"]', 'aria-checked') == 'true' else ''
        check(dev, '我的 → 使用习惯: 新词卡 / 复习卡 each 简洁 or 详细, and the switch says so', pg.evaluate("localStorage.getItem('flow-card-view-new')") == 'simple' and '新词简洁' in lab, lab)
        check(dev, 'no script errors (简洁 / 详细)', not errs, errs[:3])
        ctx.close()
        # 单词 and 其他复习 apart (the owner, 2026-11-25; review-split-plan.md): the 单词 badge and its review hold words only;
        # #/review/other holds the mistakes, sentences and patterns, answered there without touching the 单词 badge
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['split']['token'], 'url': BASE}])
        ctx.add_init_script("try { localStorage.setItem('flow-tap-guide', '1'); localStorage.setItem('flow-next-swipe-tip', '1'); } catch (e) {}")
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/#/cards', wait_until='load'); settle(pg)
        home = pg.evaluate("fetch('/api/next/home').then(r => r.json())")
        stt = home.get('stats') or {}
        # 底栏: a small ink dot, no number (the user, 2026-11-26); the count is in the tab's name for a screen reader
        badge = pg.evaluate("(b => ({ label: b.closest('a').getAttribute('aria-label'), text: b.textContent, shown: !b.hidden, w: Math.round(b.getBoundingClientRect().width) }))(document.getElementById('dueBadge'))")
        extra = [x for x in (home.get('path') or {}).get('steps', []) if x.get('group') == 'extra']
        check(dev, '单词 counts words only (2), 其他复习 apart (2): the 单词 badge, home.stats.other_due, and 错题和句型复习 first in 还有时间的话',
              stt.get('due') == 2 and stt.get('other_due') == 2 and badge['label'] == '单词，有 2 项' and badge['text'] == '' and badge['shown'] and badge['w'] == 8 and extra and extra[0].get('key') == 'review-other' and '2 道' in extra[0].get('title', ''),
              [stt.get('due'), stt.get('other_due'), badge, extra[:1]])
        # 练习 → 复习 (语流 B9): a block of its own on top, 错题和句型复习 with its number, 错题本 beside it (moved from 单词:
        # one way in, not two); the 「练习」 tab carries the same number
        go(pg, '#/practice'); pg.wait_for_selector('#view .pc-card[aria-label="复习"]', timeout=6000)
        rb = pg.evaluate("""() => { const b = document.querySelector('#view .pc-card[aria-label="复习"]'), rows = [...b.querySelectorAll('.pc-row')], first = b === document.querySelector('#view .pc-card');
          return { first, rows: rows.map(r => [r.getAttribute('href'), [...r.querySelector('.pc-name').childNodes].filter(c => c.nodeType === 3 || getComputedStyle(c).display !== 'none').map(c => c.textContent).join('').replace(/\\s+/g, ' ').trim(), r.getAttribute('aria-label'), !!r.querySelector('.pc-dot')]),
                   mistake: document.querySelectorAll('#view a[href="#/cards/mistake"]').length, tab: document.getElementById('otherBadge').closest('a').getAttribute('aria-label') || '', dotText: document.getElementById('otherBadge').textContent,
                   tabShown: !document.getElementById('otherBadge').hidden }; }""")
        check(dev, '练习 → 复习 first: 错题和句型 with a dot (2 due, said to a screen reader) and 错题本 (only there); the 「练习」 tab has a dot, and says 2',
              rb['first'] and rb['rows'] == [['#/review/other', '错题和句型', '错题和句型，有 2 项到期', True], ['#/cards/mistake', '错题本', None, False]] and rb['mistake'] == 1 and rb['tab'] == '练习，有 2 项' and rb['dotText'] == '' and rb['tabShown'], rb)
        # 「复习单词」's dot (the owner, 2026-11-26: it stayed with nothing left to review): there while words are due, gone
        # the moment the last one is done, with the 「单词」 tab's, from the review's own counts (home blocked meanwhile)
        dots = """() => { const r = document.querySelector('#view .pc-row[href="#/review"]'), b = document.getElementById('dueBadge');
          return { row: !!(r && r.querySelector('.pc-dot')), label: r ? r.getAttribute('aria-label') : null, tab: !b.hidden }; }"""
        d0 = pg.evaluate(dots)
        check(dev, '练习: 复习单词 has a dot while words are due (2, said to a screen reader), and so has the 「单词」 tab',
              d0 == {'row': True, 'label': '复习单词，有 2 项到期', 'tab': True}, d0)
        pg.route('**/api/next/home*', lambda r: r.abort())
        go(pg, '#/review'); pg.wait_for_selector('[data-claim]', timeout=8000)
        seen = set()
        for k in range(6):
            if not pg.query_selector('[data-claim]'): break
            seen.add((pg.text_content('.review .wordbig') or '').strip()); pg.click('.ractions [data-claim="know"]'); pg.wait_for_selector('[data-rate="good"]', timeout=4000)
            pg.click('[data-rate="good"]'); pg.wait_for_timeout(500)
        check(dev, '复习 (单词) shows the words only', seen == {'borrow', 'lend'}, sorted(seen))
        pg.wait_for_selector('.done-card', timeout=6000)
        go(pg, '#/practice'); pg.wait_for_selector('#view .pc-row[href="#/review"]', state='attached', timeout=6000)
        d1 = pg.evaluate(dots); pg.unroute('**/api/next/home*')
        check(dev, '练习 right after the last word: no dot on 复习单词 nor on the 「单词」 tab (no fresh home data needed)',
              d1 == {'row': False, 'label': None, 'tab': False}, d1)
        go(pg, '#/review/other'); pg.wait_for_timeout(600)
        o = pg.evaluate("({ h1: (document.querySelector('main h1') || {}).textContent, nav: (document.querySelector('.tabs a.on, .tabs a[aria-current]') || {}).textContent || '', text: document.getElementById('view').textContent })")
        check(dev, '#/review/other: 复习错题和句型, under 练习, a mistake or the pattern first', o['h1'] == '复习错题和句型' and '练习' in o['nav'] and ('划线' in o['text'] or '回忆这个句型' in o['text'] or 'went' in o['text']), {k: v[:120] for k, v in o.items()})
        # 错题本 (练习 → 复习 → 错题本): a page of its own, not the word page with a filter (语流 B9, A0)
        go(pg, '#/cards'); go(pg, '#/cards/mistake'); pg.wait_for_timeout(500)
        mb = pg.evaluate("({ h1: (document.querySelector('main h1') || {}).textContent, back: !!document.querySelector('#view a[href=\"#/practice\"]'), nav: (document.querySelector('.tabs a.on, .tabs a[aria-current]') || {}).textContent || '', review: (document.getElementById('mbReview') || {}).textContent || '', rows: [...document.querySelectorAll('#listSlot .xrow .x')].map(x => x.textContent), wordPage: !!(document.getElementById('vStats') || document.querySelector('#view .tools') || document.querySelector('#view [data-f]')) })")
        check(dev, '错题本 is its own page: ← 练习, 错题本, 练习 lit, 复习到期的 1 道 (the mistakes due, as its 共 1 道), the mistakes only, no word page around it',
              mb['h1'] == '错题本' and mb['back'] and '练习' in mb['nav'] and '复习到期的 1 道' in mb['review'] and mb['rows'] == ['went'] and not mb['wordPage'], mb)
        # the mistake that is due says so, not the card state 待学 (B9's audit 第 9 条); › apart for the English table
        mst = pg.evaluate("[...document.querySelectorAll('#clist .xrow .st')].map(x => [x.textContent.trim(), x.firstChild && x.firstChild.nodeType === 3 ? x.firstChild.textContent : ''])")
        check(dev, '错题本: the mistake due says 该复习了 (not 待学), its words in a text of their own', mst == [['该复习了 ›', '该复习了']], mst)
        # 练习记录 (B9's sheet A): the mistake came from an essay two days ago; its sheet ends with one grey line
        # 「来自 … · 作文批改：… ›」 (44 px to tap, 14.5 px, muted) that closes the sheet and opens #/history/<id>
        FROM_JS = """() => { const a = document.querySelector('#sheetCard .from-line, #view .from-line'); if (!a) return null; const r = a.getBoundingClientRect(), st = getComputedStyle(a);
          return { text: a.textContent.replace(/\\s+/g, ' ').trim(), href: a.getAttribute('href'), h: Math.round(r.height), size: st.fontSize, last: a === a.parentElement.lastElementChild }; }"""
        pg.click('#clist .xrow'); pg.wait_for_selector('#sheetCard .from-line', timeout=5000)
        fl = pg.evaluate(FROM_JS)
        pg.screenshot(path=str(OUT / 'mistake-sheet-from.png'))
        d2 = __import__('datetime').date.fromtimestamp(CFG['learners']['split']['essay_created'])
        check(dev, '错题本 → a mistake: the last line says where it came from (来自 <day> · 作文批改：<title> ›), 44 px high, 14.5 px',
              fl and fl['text'].startswith(f'来自 {d2.month}月{d2.day}日 · 作文批改：') and fl['text'].endswith(' ›') and fl['href'].startswith('#/history/j') and fl['h'] >= 44 and fl['size'] == '14.5px' and fl['last'], fl)
        pg.click('#sheetCard .from-line'); pg.wait_for_timeout(400)
        gone = pg.evaluate("[location.hash, document.getElementById('sheet').hidden]")
        check(dev, '「来自 … ›」 closes the sheet and opens that record', gone[0] == fl['href'] and gone[1], gone)
        # and on the back of the card in 复习错题和句型: under 下一个, never on its own (no pop-up)
        go(pg, '#/review/other'); pg.wait_for_timeout(500); pre = None
        for k in range(3):
            if pg.query_selector('#fixNo'):
                pre = pg.evaluate("!!document.querySelector('#view .from-line')")
                pg.click('#fixNo'); pg.wait_for_selector('#view .from-line', timeout=4000); break
            if not pg.query_selector('[data-claim]'): break
            pg.click('.ractions [data-claim="know"]'); pg.wait_for_selector('[data-rate="good"]', timeout=4000); pg.click('[data-rate="good"]'); pg.wait_for_timeout(500)
        fb = pg.evaluate(FROM_JS)
        pg.screenshot(path=str(OUT / 'review-mistake-from.png'))
        check(dev, "复习 → the mistake's back ends with the same 「来自 … ›」 line, under 下一个 (not on the question side)",
              fb and not pre and fb['text'] == fl['text'] and fb['last'] and fb['h'] >= 44, fb)
        check(dev, 'no script errors (单词 and 其他复习 apart)', not errs, errs[:3])
        ctx.close()
        # 错题换语境再考 (内测版; the server sends `again` from a correction's second review, test_vocab): two such cards,
        # served in place of the real queue, on the narrowest phone
        ctx = browser.new_context(viewport={'width': 320, 'height': 568}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['screen']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e))); sent = []
        base = {'kind': 'fix', 'mode': 'fix', 'source': 'mistake', 'state': 'review', 'reps': 1, 'skill': 'writing', 'node': None, 'meaning': '过去发生的事用过去式', 'examples': [], 'audio': {}}
        cards = [{**base, 'id': 900001, 'text': "didn't go", 'context': 'I not go yesterday.', 'extra': {'from': 'not go'},
                  'again': {'kind': 'zh', 'prompt': '昨天 7 点他没来。', 'answer': "He didn't come at 7 yesterday."}},
                 {**base, 'id': 900002, 'text': 'goes', 'context': 'He go home.', 'extra': {'from': 'go'},
                  'again': {'kind': 'cloze', 'prompt': 'She ___ (watch) TV at night.', 'answer': 'watches'}},
                 {**base, 'id': 900003, 'text': 'goes', 'context': 'He go home.', 'extra': {'from': 'go'},
                  'again': {'kind': 'cloze', 'prompt': 'She ___ to school.', 'answer': 'walks'}}]

        def two(route):
            got = route.fetch().json()
            route.fulfill(json={**got, 'items': cards, 'due': 3, 'new': 0})

        def rated(route):
            sent.append(route.request.post_data_json)
            route.fulfill(json={'card': {'state': 'review', 'due': time.time() + 86400}, 'due': max(0, 3 - len(sent)), 'new': 0})
        pg.route('**/api/next/review?part=other*', two)
        pg.route(re.compile(r'.*/api/next/review$'), rated)
        pg.goto(BASE + '/#/review/other', wait_until='load'); pg.wait_for_selector('#fixIn', timeout=8000)
        ASK = "({ text: document.querySelector('#view .review').textContent.replace(/\\s+/g, ' '), hint: document.getElementById('fixIn').placeholder, wide: document.documentElement.scrollWidth <= innerWidth })"
        q1 = pg.evaluate(ASK); pg.screenshot(path=str(OUT / 'review-again-zh.png'))
        pg.fill('#fixIn', 'he didn\u2019t come at 7 yesterday'); pg.press('#fixIn', 'Enter'); pg.wait_for_selector('#go', timeout=5000)
        a1 = pg.text_content('#view .review')
        check(dev, '错题换语境: a new sentence to say in English, the old one not shown; a phone’s ’ and no full stop count as right, the earlier mistake shown after',
              '换个句子考一次：用英语写出来' in q1['text'] and '昨天 7 点他没来。' in q1['text'] and 'not go' not in q1['text'] and "didn't" not in q1['text'] and q1['hint'] == '整句英文' and q1['wide']
              and '换了一句也写对了' in a1 and 'not go' in a1, [q1, a1[-200:]])
        pg.click('#go'); pg.wait_for_function("(document.getElementById('fixIn') || {}).placeholder === '空格里填什么？' && !document.getElementById('fixIn').disabled", timeout=8000)
        q2 = pg.evaluate(ASK)
        pg.fill('#fixIn', 'watch'); pg.press('#fixIn', 'Enter'); pg.wait_for_selector('#fixMiss', timeout=5000)
        a2 = pg.text_content('#view .review'); pg.screenshot(path=str(OUT / 'review-again-cloze.png'))
        pg.keyboard.press('Enter'); pg.wait_for_timeout(200); blocks = pg.evaluate("document.querySelectorAll('#view #fixMiss').length")
        pg.focus('#fixMiss'); pg.keyboard.press('Enter'); pg.wait_for_function("(document.querySelector('#view .prompt-q') || {}).textContent === 'She ___ to school.' && !document.getElementById('fixIn').disabled", timeout=8000)
        check(dev, '错题换语境: a gap; other words than the answer show it and the earlier mistake, and the learner judges (Enter on the button; a second Enter adds nothing)',
              'She ___ (watch) TV at night.' in q2['text'] and q2['wide'] and '参考答案：watches' in a2.replace(' ', '').replace('\n', '') and blocks == 1 and [x['rating'] for x in sent] == ['good', 'again'], [q2, a2[-200:], blocks, sent])
        pg.fill('#fixIn', 'She walks to school.'); pg.press('#fixIn', 'Enter'); pg.wait_for_selector('#go, #fixMiss', timeout=5000)
        check(dev, '错题换语境: the whole sentence typed into a gap counts', bool(pg.query_selector('#go')) and '换了一句也写对了' in pg.text_content('#view .review'), pg.text_content('#view .review')[-200:])
        check(dev, 'no script errors (错题换语境)', not errs, errs[:3])
        ctx.close()
        # 雅思书开头太简单 (12-08): a book not by frequency and no vocabulary test → 「先测 3 分钟」 on 单词 and in 背词计划;
        # five new words known in a row → the 「太简单？」 tip, once
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['screen']['token'], 'url': BASE}])
        ctx.add_init_script("window.__toasts = []; document.addEventListener('DOMContentLoaded', () => new MutationObserver(() => { const t = document.querySelector('.toast'); "
                            "if (t && t.classList.contains('show') && window.__toasts[window.__toasts.length - 1] !== t.textContent) window.__toasts.push(t.textContent); }).observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true }));")
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e))); posted = []

        def ielts(route):
            got = route.fetch().json()
            plan = {**(got.get('plan') or {'daily_new': 10, 'retention': 0.9, 'word_minutes': 0}), 'book': 'ielts', 'estimate': None, 'skip_rank': 0, 'test_skip': 0}
            book = {**(got.get('book') or {}), 'id': 'ielts', 'title': '雅思词汇', 'size': 4705, 'started': 3, 'skipped': 0, 'done': False, 'soon': False, 'left': 4702, 'finish': None, 'next': None}
            route.fulfill(json={**got, 'plan': plan, 'book': book, 'test': None})
        pg.route(re.compile(r'.*/api/next/vocab$'), ielts)
        pg.goto(BASE + '/#/cards', wait_until='load'); pg.wait_for_selector('#testFirst', timeout=8000)
        w1 = pg.evaluate("({ text: document.getElementById('testFirst').textContent, href: document.querySelector('#testFirst a').getAttribute('href') })")
        go(pg, '#/vocab/plan'); pg.wait_for_selector('#savePlan', timeout=8000)
        w2 = pg.evaluate("({ hint: (document.getElementById('testFirst') || {}).textContent || '', box: !!document.getElementById('skipKnown') })")
        check(dev, '雅思书、没测过: 单词 and 背词计划 point to the 3-minute test, no skip box yet',
              '先测 3 分钟' in w1['text'] and w1['href'] == '#/vocab/test' and '先测 3 分钟' in w2['hint'] and not w2['box'], [w1, w2])
        pg.unroute(re.compile(r'.*/api/next/vocab$'))
        cards = [{'id': 910000 + k, 'text': w, 'kind': 'word', 'mode': 'recognize', 'state': 'new', 'source': 'book', 'reps': 0, 'meaning': 'n. 词', 'examples': [], 'audio': {}, 'context': ''}
                 for k, w in enumerate(['because', 'people', 'little', 'number', 'always', 'family'])]

        def queue(route):
            got = route.fetch().json()
            route.fulfill(json={**got, 'items': cards, 'due': 0, 'new': 6})

        def rated(route):
            posted.append(route.request.post_data_json)
            route.fulfill(json={'card': {'state': 'learning', 'due': time.time() + 600}, 'due': 0, 'new': max(0, 6 - len(posted))})
        pg.route(re.compile(r'.*/api/next/review(\?.*)?$'), lambda r: queue(r) if r.request.method == 'GET' else rated(r))
        go(pg, '#/review'); pg.wait_for_selector('[data-claim]', timeout=8000)
        for k in range(5):
            pg.click('.ractions [data-claim="know"]'); pg.wait_for_selector('[data-rate="good"]', timeout=4000); pg.click('[data-rate="good"]'); pg.wait_for_timeout(450)
        pg.wait_for_timeout(600)
        toasts = pg.evaluate('window.__toasts')
        check(dev, '五个新词连着认识: the 「太简单？」 tip once, pointing to 太简单 and the test',
              len(posted) == 5 and sum('太简单？' in t for t in toasts) == 1 and '测词汇量' in next((t for t in toasts if '太简单？' in t), ''), [len(posted), toasts])
        check(dev, 'no script errors (先测再背)', not errs, errs[:3])
        ctx.close()
        # 查词 (51-lookup.js, word_lookup.py): the box on 单词 offers words while typing; a form opens its word; a misspelling
        # gets near words and an AI explanation asked by itself (served here); Chinese finds words; the last ones stay on this device, 清空 clears them
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['screen']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e))); asked = []
        # just the word goes, with an opaque retry id (lk-…, 00-head.js sameRid): a resend after a lost reply is not counted twice
        word_only = lambda b: (b.pop('request_id', None) or '').startswith('lk-') and b
        pg.route('**/api/next/lookup/ai', lambda r: (asked.append(word_only(dict(r.request.post_data_json))), r.fulfill(json={'ai': {'known': True, 'pos': ['v.'], 'senses': ['收到'], 'example': 'Did you recieve it?', 'translation': '你收到了吗？'}})))
        pg.goto(BASE + '/#/cards', wait_until='load'); pg.wait_for_selector('#wpLookup .lk-in', timeout=8000)
        pg.fill('#wpLookup .lk-in', 'comm'); pg.wait_for_selector('#wpLookup .lk-opt', timeout=6000)
        opts = pg.evaluate("[...document.querySelectorAll('#wpLookup .lk-opt b')].map(b => b.textContent)")
        typed = list(asked)  # typing (the suggestions) asks AI nothing
        pg.press('#wpLookup .lk-in', 'Enter'); pg.wait_for_timeout(200)
        check(dev, '查词: the box on 单词 offers words starting with what is typed; Enter opens #/lookup/<词>',
              opts and all(w.startswith('comm') for w in opts) and pg.evaluate('location.hash') == '#/lookup/comm' and typed == [], [opts, pg.evaluate('location.hash'), typed])
        go(pg, '#/lookup/cities'); pg.wait_for_selector('.lk-hw', timeout=8000)
        e1 = pg.evaluate("({ hw: document.querySelector('.lk-hw').textContent, text: document.getElementById('lkOut').textContent, add: !!document.getElementById('lkAdd'), wide: document.documentElement.scrollWidth <= innerWidth })")
        check(dev, '查词: a form opens its word (cities → city), says so, and offers 加入复习; nothing wider than the phone',
              e1['hw'] == 'city' and '「cities」是 city 的变形' in e1['text'] and e1['add'] and e1['wide'], e1)
        go(pg, '#/lookup/recieve'); pg.wait_for_selector('.lk-ai', timeout=8000)  # asked by itself (the owner 12-09), no button
        near = pg.evaluate("[...document.querySelectorAll('#lkOut .lk-row b')].map(b => b.textContent)")
        ai = pg.text_content('.lk-ai')
        below = pg.evaluate("(() => { const a = document.querySelector('.lk-ai'), r = document.querySelector('#lkOut .lk-row'); return !!(a && r && (a.compareDocumentPosition(r) & Node.DOCUMENT_POSITION_FOLLOWING)); })()")
        check(dev, '查词: a misspelling asks AI by itself once Enter or 查 opened it (typing asked nothing): just the word goes, the explanation (no AI mark: marks off) with 这条不对, the near words under it',
              'receive' in near and asked == [{'q': 'comm'}, {'q': 'recieve'}] and 'AI生成' not in ai and '收到' in ai and bool(pg.query_selector('#lkWrong')) and below and not pg.query_selector('#lkAsk'), [near, asked, ai[:120], below])
        pg.unroute('**/api/next/lookup/ai')
        pg.route('**/api/next/lookup/ai', lambda r: r.fulfill(status=429, json={'error': '今天的 AI 解释次数用完了，北京时间 00:00 重置', 'code': 'lookup_day'}))
        go(pg, '#/lookup/recieev'); pg.wait_for_selector('#lkAsk', timeout=8000)
        check(dev, '查词: today\'s AI explanations used up: back to 让 AI 解释 with why', '北京时间 00:00 以后可以再点' in (pg.text_content('#lkAi') or ''), pg.text_content('#lkAi'))
        go(pg, '#/lookup/' + __import__('urllib.parse').parse.quote('通勤')); pg.wait_for_selector('#lkOut .lk-row', timeout=8000)
        zh = pg.evaluate("[...document.querySelectorAll('#lkOut .lk-row b')].map(b => b.textContent)")
        go(pg, '#/lookup'); pg.wait_for_selector('#lkRecent', timeout=6000)
        recent = pg.evaluate("[...document.querySelectorAll('#lkRecent .chip')].map(b => b.textContent)")
        pg.click('#lkClear'); pg.wait_for_timeout(200)
        check(dev, '查词: Chinese finds words by meaning; the last words looked up are listed (this device only) and 清空 clears them',
              'commute' in zh and recent[:2] == ['recieve', 'city'] and not pg.query_selector('#lkRecent') and pg.evaluate("localStorage.getItem('flow-lookup-recent')") is None, [zh[:5], recent])
        for mode in ('en', 'both', 'zh', 'auto'):
            go(pg, '#/me/habits')
            pg.select_option('#hb-def-lang', mode)
            go(pg, '#/lookup/worm')
            pg.wait_for_selector('.lk-senses')
            defs = pg.inner_text('.lk-senses')
            check(dev, '单词释义: ' + mode, ('animal' in defs) == (mode in ('en', 'both')) and
                  ('虫' in defs) == (mode != 'en') and pg.evaluate('document.documentElement.scrollWidth <= innerWidth'), defs)
        # a new guest (no level questions answered) opening #/lookup/<词> from another app gets the word, not the welcome pages (C2)
        g = browser.new_context(viewport={'width': 390, 'height': 844}, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        gp = g.new_page(); gp.goto(BASE + '/#/lookup/commute', wait_until='load'); gp.wait_for_selector('.lk-hw, .welcome, #view h1', timeout=8000); gp.wait_for_timeout(400)
        check(dev, '查词: a new guest opening #/lookup/<词> stays on the word (not sent to the first questions)',
              gp.evaluate('location.hash') == '#/lookup/commute' and (gp.text_content('.lk-hw') or '') == 'commute', gp.evaluate('location.hash'))
        g.close()
        check(dev, 'no script errors (查词)', not errs, errs[:3])
        ctx.close()
        # 「这句话用英语怎么说」 (55-say.js, say_service.py; 内测版): a whole sentence asks which meaning first, with no English
        # until one is picked; a kept line is asked from the next day on, once a day, and 删除 takes it off. Not on 语流.
        from urllib.parse import quote
        said = '/#/lookup/' + quote('我刚才没反应过来')
        for beta in (False, True):
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['screen']['token'], 'url': BASE}] + ([PHASE1_COOKIE] if beta else []))
            pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
            pg.goto(BASE + said, wait_until='load'); pg.wait_for_selector('#lkOut .sy-opt' if beta else '#lkOut > *', timeout=8000); pg.wait_for_timeout(200)
            opts = pg.evaluate("[...document.querySelectorAll('#lkOut .sy-opt')].map(b => b.textContent)")
            if not beta:
                check(dev, '怎么说: nothing of it on 语流', opts == [] and '这句话用英语怎么说' not in pg.inner_text('#lkOut'), opts)
                ctx.close(); continue
            check(dev, '怎么说: a sentence asks which meaning first, with no English yet',
                  len(opts) == 4 and 'catch' not in pg.inner_text('#lkOut'), [opts, pg.inner_text('#lkOut')[:200]])
            pg.click('#lkOut .sy-opt >> nth=0'); pg.wait_for_selector('#syKeepB', timeout=6000)
            line = pg.inner_text('#view')
            pg.click('#syKeepB'); pg.wait_for_selector('.sy-kept', timeout=6000)
            check(dev, '怎么说: the line with its tone and what may follow, then 存下来练',
                  "I didn't catch that." in line and '日常、工作都可以' in line and 'Could you say it again?' in line, line[:300])
            go(pg, '#/phrases'); pg.wait_for_selector('.sy-row', timeout=6000)
            first = [pg.inner_text('.sy-row'), bool(pg.query_selector('.sy-go'))]
            check(dev, '怎么说: kept today, asked from tomorrow', "I didn't catch that." in first[0] and not first[1], first)
            db = __import__('sqlite3').connect(Path(CFG['outbox']).parent / 'flow.sqlite3', timeout=20)  # a day later
            db.execute("UPDATE next_cards SET created=created-86400, due=due-86400 WHERE user_id=? AND kind='unit'", (CFG['learners']['screen']['id'],))
            db.commit(); db.close()
            pg.goto('about:blank'); pg.goto(BASE + '/#/phrases', wait_until='load'); pg.wait_for_selector('.sy-go', timeout=8000)
            hid = pg.inner_text('.sy-row')
            pg.click('.sy-go'); pg.wait_for_selector('.sy-q .sy-opt', timeout=6000)
            pg.keyboard.press('?'); pg.wait_for_selector('#sheet:not([hidden])', timeout=4000); pg.keyboard.press('1'); pg.wait_for_timeout(500)
            check(dev, '怎么说: a number key with a sheet open answers nothing behind it', pg.inner_text('#syRes') == '', pg.inner_text('#syRes')[:80])
            pg.keyboard.press('Escape'); pg.wait_for_selector('#sheet', state='hidden', timeout=4000)
            other = ctx.new_page(); other.goto(BASE + '/#/phrases/go', wait_until='load'); other.wait_for_selector('.sy-q .sy-opt', timeout=8000)  # the same question on another device
            pg.click('.sy-q .sy-opt:has-text("没听清对方的话")'); pg.wait_for_selector('#syGo', timeout=6000)
            other.click('.sy-q .sy-opt >> nth=0'); other.wait_for_selector('.sy-end', timeout=6000)
            check(dev, '怎么说: a question answered elsewhere gives way to what is left', '今天没有要问的' in other.inner_text('.sy-end'), other.inner_text('#view')[:120]); other.close()
            right = pg.inner_text('#syRes'); pg.click('#syGo'); pg.wait_for_selector('.sy-end', timeout=6000)
            check(dev, '怎么说: the list keeps the English back while it is asked; one answer a day, then done',
                  'catch' not in hid and '✓' in right and '今天' in pg.inner_text('.sy-end'), [hid, right[:120], pg.inner_text('.sy-end')[:80]])
            go(pg, '#/phrases'); pg.wait_for_selector('.sy-row', timeout=6000)
            pg.click('[data-del]'); pg.click('#syYes'); pg.wait_for_selector('.sy-row', state='detached', timeout=6000)
            check(dev, '怎么说: 删除 takes the line off; nothing wider than the phone; no script errors',
                  not errs and pg.evaluate('document.documentElement.scrollWidth <= innerWidth'), errs[:3])
            ctx.close()
        # every button and row of it is tall enough for a finger: 44 on a phone, 56 on a tablet (B9, 2026-12-15); three kept lines
        # or more are two columns on a tablet sideways. The typed question and its self-check come from a set reply
        TALL = """([sel, least]) => [...document.querySelectorAll(sel)].map(e => [e.textContent.trim().slice(0, 12), Math.round(e.getBoundingClientRect().height)]).filter(x => x[1] > 0)
          .map(x => x[1] < least ? ['LOW', ...x] : x)"""
        MINE = '#view .sy-opt, #view .btn, #view .sy-del'
        for (w, h, least), keep in zip([(390, 844, 44), (1180, 820, 56)], ['didnt-react', 'put-on-hold']):
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['screen']['token'], 'url': BASE}, PHASE1_COOKIE])
            pg = ctx.new_page(); seen = {}; note = lambda name, sel=MINE: seen.__setitem__(name, pg.evaluate(TALL, [sel, least]))
            pg.goto(BASE + '/#/lookup', wait_until='load'); pg.wait_for_selector('.lk-mine', timeout=8000); note('查词', '#view .lk-mine')
            for k in range(3):
                go(pg, f'#/say/{keep}/{k}'); pg.wait_for_selector('#syKeepB', timeout=6000); note('说法')
                pg.click('#syKeepB'); pg.wait_for_selector('.sy-kept', timeout=6000); note('存好了')
            db = __import__('sqlite3').connect(Path(CFG['outbox']).parent / 'flow.sqlite3', timeout=20)  # a day later
            db.execute("UPDATE next_cards SET created=created-86400, due=due-86400 WHERE user_id=? AND kind='unit'", (CFG['learners']['screen']['id'],))
            db.commit(); db.close()
            pg.goto('about:blank'); pg.goto(BASE + '/#/', wait_until='load'); pg.wait_for_selector('[data-tap=home-phrases]', timeout=8000); note('今日', '[data-tap=home-phrases]')
            go(pg, '#/phrases'); pg.wait_for_selector('.sy-go', timeout=6000); note('我的说法')
            cols = pg.evaluate("new Set([...document.querySelectorAll('.sy-row')].map(r => Math.round(r.getBoundingClientRect().left))).size")
            pg.click('.sy-go'); pg.wait_for_selector('.sy-q .sy-opt', timeout=6000); note('认意思')
            say = {'unit': 'x', 'zh': '我刚才没反应过来', 'label': '没听清对方的话', 'say': "I didn't catch that.", 'next': 'Could you say it again?', 'register': '日常、工作都可以', 'audio': None, 'next_audio': None}
            pg.route('**/api/next/phrases/round', lambda r: r.fulfill(json={'due': 1, 'items': [{'card': 1, 'ability': 'recall', 'scene': 'p1', 'scene_zh': '车站广播', 'other_en': 'Gate four.', 'outcome_zh': '拿到号码'}]}))
            pg.route('**/api/next/phrases/answer', lambda r: r.fulfill(json={'match': 'none', 'self': True, 'ability': 'recall', 'line': say, 'also': [], 'left': 0}))
            pg.goto('about:blank'); pg.goto(BASE + '/#/phrases/go', wait_until='load'); pg.wait_for_selector('#syText', timeout=8000); note('自己说')
            pg.fill('#syText', 'What?'); pg.click('#sySend'); pg.wait_for_selector('.sy-self .btn', timeout=6000); note('自己对')
            check(dev, f'怎么说: {least} or more to tap, every button and row ({w} wide)', len(seen) == 8 and all(seen.values()) and not any(x[0] == 'LOW' for v in seen.values() for x in v),
                  {k: [x for x in v if x[0] == 'LOW'] or len(v) for k, v in seen.items()})
            check(dev, f'怎么说: the kept lines in {1 if w < 900 else 2} column(s) ({w} wide), nothing off the screen', cols == (1 if w < 900 else 2) and pg.evaluate('document.documentElement.scrollWidth <= innerWidth'), cols)
            ctx.close()
        db = __import__('sqlite3').connect(Path(CFG['outbox']).parent / 'flow.sqlite3', timeout=20)
        db.execute("DELETE FROM next_cards WHERE user_id=? AND kind='unit'", (CFG['learners']['screen']['id'],)); db.commit(); db.close()
        # 复习时的轻触震动 (语流 C1): in the app (has('haptic')), turning a card is 'select' and the rating says how it went;
        # in a browser nothing is called
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['screen']['token'], 'url': BASE}])
        ctx.add_init_script("window.__hap = []; window.__act = []; window.FlowApp = { v: 1, platform: 'ios', has: k => k === 'haptic' || k === 'activity', call: (m, a) => { if (m === 'app.haptic') window.__hap.push(a.kind); else if (m.startsWith('activity.')) window.__act.push([m, a.done, a.total]); return Promise.resolve({ ok: true }); } }; try { localStorage.setItem('flow-tap-guide', '1'); localStorage.setItem('flow-next-swipe-tip', '1'); } catch (e) {}")
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/#/review', wait_until='load'); pg.wait_for_selector('[data-claim]', timeout=8000)
        pg.click('.ractions [data-claim="know"]'); pg.wait_for_selector('[data-rate="again"]', timeout=4000); pg.click('[data-rate="again"]'); pg.wait_for_timeout(600)
        check(dev, 'in the iOS app: turning a card taps lightly (select), 记错了 a warning (never error)', pg.evaluate('window.__hap') == ['select', 'warning'], pg.evaluate('window.__hap'))
        go(pg, '#/cards'); pg.wait_for_timeout(300); act = pg.evaluate('window.__act')
        check(dev, '复习进度的实时活动 (语流 C1): each rating sends activity.review (done / total of the round), leaving the page activity.end',
              len(act) == 2 and act[0][0] == 'activity.review' and act[0][1] == 1 and act[0][2] >= 1 and act[1][0] == 'activity.end' and act[1][1:] == act[0][1:], act)
        check(dev, 'no script errors (haptics)', not errs, errs[:3])
        ctx.close()
        # a search that finds nothing says what was searched and offers a way out (语流 B9): 清除搜索, and with a filter on, 在全部里找
        ctx = browser.new_context(viewport={'width': 1280, 'height': 900}, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/#/cards', wait_until='load'); settle(pg)
        n0 = pg.evaluate("document.querySelectorAll('#listSlot [data-card]').length")
        pg.fill('#sf input', 'zzqx'); pg.press('#sf input', 'Enter'); pg.wait_for_selector('#sfClear', timeout=5000)
        msg = pg.text_content('#listSlot .empty p')
        pg.click('#sfClear'); pg.wait_for_selector('#listSlot [data-card]', timeout=5000)
        back = [pg.input_value('#sf input'), pg.evaluate("document.querySelectorAll('#listSlot [data-card]').length")]
        check(dev, '单词 search with no result: 没找到「zzqx」 and 清除搜索 brings the whole list back', '没找到「zzqx」' in msg and back == ['', n0] and n0 > 0, [msg, back, n0])
        # #/cards/find/<词> (the iPhone's system search opens a word this way, 语流 C1): the list with that word searched
        w = (pg.text_content('#listSlot [data-card] .x') or '').strip()
        found = []
        for href in ('#/cards/find/' + __import__('urllib.parse').parse.quote(w, safe=''), '#/cards/find/' + w):  # encoded, and as typed (a 「/」 in borrow / lend)
            go(pg, href); pg.wait_for_selector('#listSlot [data-card]', timeout=5000)
            found.append([pg.input_value('#sf input'), pg.evaluate("[...document.querySelectorAll('#listSlot [data-card] .x')].map(e => e.textContent)")])
        check(dev, '#/cards/find/<词> opens 单词 with that word searched', w and all(f[0] == w and w in f[1] for f in found), [w, found])
        # 第 4 步 AI 常用搭配和近义、易混词 in a word's sheet (ui_server seeds commute's): the fold marked AI 生成; 「这条不对」 with a
        # note hides that item for this learner (B7's reported() counts it), the word's detail lists it, 放回 brings it back
        go(pg, '#/cards/find/commute'); pg.wait_for_selector('#listSlot [data-card]', timeout=5000)
        pg.click('#listSlot [data-card] >> nth=0'); pg.wait_for_selector('#xtraSlot .xtra-wrap', timeout=8000)
        ai = not pg.query_selector('#xtraSlot .ai-mark')  # no badge on its heading line (marks off, 2026-12-09)
        first = pg.text_content('#xtraSlot .xtra li b') or ''
        pg.click('#xtraSlot .xbad-open'); pg.wait_for_selector('[name=xpick]', timeout=4000)
        hint = pg.text_content('#sheet') or ''
        pg.check('[name=xpick] >> nth=0'); pg.fill('#xNote', '不常这样说'); pg.click('#xGo'); pg.wait_for_timeout(600)
        bar = pg.text_content('.easy-bar') or ''
        go(pg, '#/cards/find/commute'); pg.wait_for_selector('#listSlot [data-card]', timeout=5000)
        pg.click('#listSlot [data-card] >> nth=0'); pg.wait_for_selector('#xtraSlot', timeout=8000); pg.wait_for_timeout(300)
        shown = pg.evaluate("[...document.querySelectorAll('#xtraSlot .xtra li b')].map(b => b.textContent)")
        marked = pg.text_content('.xtra-marked') or ''
        pg.click('[data-xback]'); pg.wait_for_selector('#xtraSlot .xtra-wrap', timeout=8000); pg.wait_for_timeout(300)
        back = pg.evaluate("[...document.querySelectorAll('#xtraSlot .xtra li b')].map(b => b.textContent)")
        check(dev, '搭配和近义、易混词 (AI 生成): 这条不对 with a note hides it for this learner, the word lists it, 放回 brings it back',
              ai and first and '不显示你的名字' in hint and first in bar and first not in shown and first in marked and first in back and not pg.query_selector('.xtra-marked'),
              [ai, first, hint[-80:], bar, shown, marked, back])
        pg.click('#sheet button[data-close] >> nth=0'); pg.wait_for_timeout(300); go(pg, '#/cards'); pg.wait_for_selector('#listSlot [data-card]', timeout=5000)
        pg.click('[data-f="phrase"]'); pg.wait_for_timeout(300)
        pg.fill('#sf input', 'zzqx'); pg.press('#sf input', 'Enter'); pg.wait_for_selector('#sfAll', timeout=5000)
        msg2 = pg.text_content('#listSlot .empty p')
        pg.click('#sfAll'); pg.wait_for_timeout(400)
        all_on = pg.get_attribute('[data-f=""]', 'aria-pressed')
        check(dev, 'with a filter on: says where it looked (只在「表达」里找了); 在全部里找 searches all of them',
              '只在「表达」里找了' in msg2 and all_on == 'true' and '只在' not in (pg.text_content('#listSlot .empty p') or ''), [msg2, all_on])
        check(dev, 'no script errors (search)', not errs, errs[:3])
        ctx.close()
        # a phone: the swipe follows the side
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['side']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        st = lambda: pg.evaluate(SIDE_STATE)
        pg.goto(BASE + '/#/review', wait_until='load'); pg.wait_for_selector('[data-claim]', timeout=8000); pg.wait_for_timeout(700)
        touch_swipe(pg, '.review', 160); pg.wait_for_timeout(400); s = st()
        check(dev, 'phone, by default: swipe right is 认识', s['back'] and s['rates'] == ['again', 'hard', 'good'] and s['def'] == 'good', s)
        f0 = s['foot']; touch_swipe(pg, '.review', 160); pg.wait_for_timeout(500); s = st()
        check(dev, 'phone: swipe right again is 没错，下一个', not s['back'] and s['foot'] != f0, [f0, s])
        touch_swipe(pg, '.review', -160); pg.wait_for_timeout(400); s = st()
        check(dev, 'phone: swipe left is 不认识', s['back'] and s['def'] == 'again', s)
        pg.evaluate(PREF_SET, {'know': 'left'})  # kept with the account since 2026-11-26 (07-prefs.js)
        pg.reload(wait_until='load'); pg.wait_for_selector('[data-claim]', timeout=8000); pg.wait_for_timeout(500)
        touch_swipe(pg, '.review', -160); pg.wait_for_timeout(400); s = st()
        check(dev, 'phone, 「认识」放在左边: swipe left is 认识', s['back'] and s['rates'] == ['good', 'hard', 'again'] and s['def'] == 'good', s)
        f0 = s['foot']; touch_swipe(pg, '.review', -160); pg.wait_for_timeout(500); s = st()
        check(dev, 'phone, left: swipe left again is 没错，下一个', not s['back'] and s['foot'] != f0, [f0, s])
        check(dev, 'no script errors (phone)', not errs, errs[:3])
        pg.evaluate(PREF_SET, {'know': 'right'})
        ctx.close()
        # 搭配和近义、易混词 on the 详细 back (B9, 2026-11-26): 「更多 N 条」 and the line under the block are 44 px to a finger,
        # one way in at each end; a tap at their edge opens them and never answers the card (taps on the back answer)
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_init_script("try { for (const k of ['flow-tap-guide','flow-tap-guide-back','flow-next-swipe-tip']) localStorage.setItem(k,'1'); "
                            "localStorage.setItem('flow-card-view-review','detailed'); localStorage.setItem('flow-card-view-new','detailed'); } catch (e) {}")
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['xtra']['token'], 'url': BASE}])
        pg = ctx.new_page(); posts = []; pg.on('request', lambda r: posts.append(r.url) if r.method == 'POST' and r.url.endswith('/api/next/review') else None)
        pg.goto(BASE + '/#/review', wait_until='load'); pg.wait_for_selector('[data-claim]', timeout=8000); pg.wait_for_timeout(800)
        for _ in range(10):  # to a card whose back has the block (ui_server seeds lucky's, commute's, deadline's, decision's)
            pg.click('.ractions [data-claim="know"]'); pg.wait_for_selector('#view .open-card', timeout=8000); pg.wait_for_timeout(800)
            if pg.query_selector('#view .open-card .xtra-more'):
                break
            pg.click('.ractions [data-rate="good"]'); pg.wait_for_selector('[data-claim]', timeout=8000); pg.wait_for_timeout(800)
        posts.clear()
        pg.evaluate("document.querySelector('.xtra-wrap').scrollIntoView({block: 'center'})"); pg.wait_for_timeout(300)
        box = pg.evaluate("""() => Object.fromEntries([['more', '.xtra-more>summary'], ['bad', '.xbad-open'], ['svc', '.xtra-foot a']].map(([k, sel]) => {
          const e = document.querySelector(sel); if (!e) return [k, null]; const r = e.getBoundingClientRect(); return [k, [r.left, r.top, r.width, r.height, r.right]]; }))""")
        ends = pg.evaluate("(() => { const f = document.querySelector('.xtra-foot').getBoundingClientRect(), a = document.querySelector('.xbad-open').getBoundingClientRect(), b = document.querySelector('.xtra-foot a').getBoundingClientRect(); return [Math.round(a.left - f.left), Math.round(f.right - b.right)]; })()")
        b = box['bad']; pg.touchscreen.tap(b[0] + b[2] / 2, b[1] + 3); pg.wait_for_timeout(500)  # 3 px inside its top edge
        sheet = pg.evaluate("(() => { const rows = [...document.querySelectorAll('.xpick')].map(r => Math.round(r.getBoundingClientRect().height)); const go = document.getElementById('xGo'), sh = document.getElementById('sheet');"
                            " return { open: !!document.querySelector('[name=xpick]'), rows, goFull: go ? Math.round(go.getBoundingClientRect().width) >= Math.round(sh.querySelector('.stack').getBoundingClientRect().width) - 1 : false,"
                            " typing: document.activeElement && document.activeElement.tagName === 'TEXTAREA' }; })()")
        if sheet['open']:
            pg.click('.xcancel'); pg.wait_for_timeout(400)
        m = box['more']
        if m:
            pg.touchscreen.tap(m[0] + 30, m[1] + m[3] - 3); pg.wait_for_timeout(400)  # 3 px inside its bottom edge
        opened = pg.evaluate("!!document.querySelector('.xtra-more[open]')")
        still = pg.evaluate("!!document.querySelector('#view .open-card')")
        check(dev, '搭配和近义、易混词: 更多 and 有不对的？ are 44 px high, at the two ends of the line; a tap at their edge opens them and answers nothing',
              m and m[3] >= 44 and b[3] >= 44 and box['svc'][3] >= 44 and ends == [0, 0] and sheet['open'] and opened and still and not posts,
              [box, ends, sheet, opened, still, posts])
        check(dev, '「哪一条不对？」: each choice 44 px or more, 提交 the full width, nothing to type in until tapped',
              sheet['rows'] and min(sheet['rows']) >= 44 and sheet['goFull'] and not sheet['typing'], sheet)
        ctx.close()
    finally:
        browser.close()


# 复习 and 测词汇量 on a phone are one screen: the card below the top bar, the answers at the bottom where the thumb is,
# nothing to scroll. On an iPhone's home-screen app the back button (r30) and the status bar / Dynamic Island made the top
# bar taller and the page ran past the screen (the owner, 2026-11-25). Sizes: an iPhone SE (its status bar 20px in the
# home-screen app), an iPhone 14 (notch 47, home bar 34) and an iPhone 15 Pro (Dynamic Island 59, home bar 34), each in
# Safari and from the home screen.
ONE_SCREEN_JS = """() => { const H = innerHeight, m = document.querySelector('main').getBoundingClientRect(), bar = document.getElementById('bar').getBoundingClientRect();
  const sab = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--sab')) || 0;
  const answers = [...document.querySelectorAll('.review .choice button, #mixQ .ans')].map(b => Math.round(b.getBoundingClientRect().bottom));
  const last = (document.querySelector('.review') || document.querySelector('#mixQ .q')).lastElementChild.getBoundingClientRect();
  return { H, page: document.scrollingElement.scrollHeight, bar: Math.round(bar.height), barH: getComputedStyle(document.documentElement).getPropertyValue('--bar-h').trim(),
           mainBottom: Math.round(m.bottom), answers, lastBottom: Math.round(last.bottom), sab, tip: !!document.getElementById('knowTip') }; }"""


# 复习: where the buttons (.ractions) and the line on top (.rhead) are, and where the card's last line ends (80-flat.css)
FIXED_BAR_JS = """() => { const ra = document.querySelector('.review .ractions'), ch = ra.querySelector('.choice').getBoundingClientRect(), kids = [...document.querySelector('.review').children].filter(e => e !== ra && e.offsetParent !== null);
  return { H: innerHeight, bottom: Math.round(ch.bottom), top: Math.round(ra.getBoundingClientRect().top), head: Math.round(document.querySelector('.rhead').getBoundingClientRect().top),
           barH: parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--bar-h')), scrolled: Math.round(document.scrollingElement.scrollTop),
           last: Math.round(Math.max(...kids.map(e => e.getBoundingClientRect().bottom))) }; }"""


REVIEW_BAR_JS = """() => { const c = document.querySelector('.review .ractions .choice'), r = c.getBoundingClientRect(), n = document.querySelector('.review .ph .rvoice, .rtop + .rsub .rvoice, .rtop + .rvoice');
  const wb = document.querySelector('.review .wordbig');
  return { bottom: Math.round(r.bottom), n: c.querySelectorAll('button').length, word: !!document.querySelector('.review .tapsay'),
           wtop: wb ? Math.round(wb.getBoundingClientRect().top) : null, wfits: wb ? wb.scrollWidth <= wb.clientWidth : null,
           note: n ? [n.textContent, parseFloat(getComputedStyle(n).fontSize) >= 12] : null }; }"""


def one_screen_run(pw):
    dev = 'one-screen'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    tok = CFG['learners']['screen']['token']
    sizes = {'iphone-se': (375, 667, 20, 0), 'iphone-14': (390, 844, 47, 34), 'iphone-15-pro': HOME_SIZES['iphone-15-pro'][:4], 'iphone-15-pro-max': (430, 932, 59, 34)}
    try:
      # each of the three looks (显示, 舒适度 S1: 02-shell.js setLook): 标准 as it was, then 大字舒展 and 紧凑 chosen on this
      # device only (the account keeps none: /api/next/prefs is answered here, so the next look's device is not overruled)
      for look in ('std', 'big', 'tight'):
        sfx = '' if look == 'std' else f'-{look}'
        for size, (w, h, top, bottom) in sizes.items():
            for home in (False, True):
                where = f"{size} {'home-screen app' if home else 'Safari'}" + ('' if look == 'std' else f' [{look}]')
                ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, device_scale_factor=3, locale='zh-CN',
                                          bypass_csp=True, reduced_motion='reduce')
                if home:
                    ctx.add_init_script(HOME_INIT % json.dumps([top, bottom, 0]))
                if look != 'std':
                    ctx.add_init_script("try { localStorage.setItem('flow-next-text', JSON.stringify({ look: %s })); } catch (e) {}" % json.dumps(look))
                    ctx.route('**/api/next/prefs', lambda r: r.fulfill(json={'prefs': {}}))
                ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
                pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
                pg.goto(BASE + '/#/cards', wait_until='load'); settle(pg)
                # this device reviewed before, so the one-time 「认识」换到右边了 tip shows too: the tallest the card gets
                pg.evaluate("localStorage.setItem('flow-next-review-cache:' + JSON.parse(localStorage.getItem('flow-snap')).owner, JSON.stringify({at: Date.now(), q: {items: []}}))")
                for page, wait in (('#/review', '[data-claim]'), ('#/vocab/test', '.vtest [data-a]')):
                    go(pg, page); pg.wait_for_selector(wait, timeout=8000); pg.wait_for_timeout(400)
                    s = pg.evaluate(ONE_SCREEN_JS)
                    name = '复习卡' if page == '#/review' else '测词汇量'
                    pg.screenshot(path=str(OUT / f"one-screen-{size}{sfx}-{'home' if home else 'safari'}-{page.strip('#/').replace('/', '_')}.png"))
                    check(dev, f'{where} {name}: one screen, nothing to scroll ({s["page"]} of {s["H"]}px)', s['page'] <= s['H'], s)
                    check(dev, f'{where} {name}: the page fills the screen, the answers at the bottom', abs(s['mainBottom'] - s['H']) <= 1 and min(s['answers'] or [0]) > s['H'] * 0.6, s)
                    check(dev, f'{where} {name}: the answers and the line below them clear the home bar', s['answers'] and max(s['answers'] + [s['lastBottom']]) <= s['H'] - s['sab'], s)
                    if page == '#/review':
                        check(dev, f'{where}: the 「认识」换到右边了 tip is on the card (the tallest it gets)', s['tip'], s)
                        # the answer side (the user, 2026-11-25: 「把操作的按钮全都放在底部」): its buttons where the front's
                        # three were, at the bottom whatever the answer's length; 「读音由 AI 合成」 one grey line under the progress bar
                        f = pg.evaluate(REVIEW_BAR_JS)
                        pg.click('[data-claim="know"]'); pg.wait_for_selector('#view .open-card', timeout=4000); pg.wait_for_timeout(400)
                        b = pg.evaluate(REVIEW_BAR_JS)
                        pg.screenshot(path=str(OUT / f"one-screen-{size}{sfx}-{'home' if home else 'safari'}-review-back.png"))
                        check(dev, f'{where} 复习卡翻面: the buttons in the front\'s place at the bottom, clear of the home bar', b['bottom'] == f['bottom'] and b['bottom'] <= s['H'] - s['sab'] and b['n'] in (1, 2, 3), [f, b])
                        check(dev, f'{where} 复习卡: the word at the same height on both sides, on one line (the owner, 2026-11-26)',
                              f['wtop'] is None or (b['wtop'] == f['wtop'] and f['wfits'] and b['wfits']), [f, b])
                        check(dev, f'{where} 复习卡: no 「AI合成」 by the speaker or under the progress bar (marks off)',
                              b['note'] is None and f['note'] is None, [f, b])
                    if home:
                        check(dev, f'{where} {name}: --bar-h is the top bar\'s height', s['barH'] == f"{s['bar']}px", s)
                # 详细's front (words-modes-plan.md): one grey line more than 简洁, still one screen, the answers clear of the home bar
                pg.evaluate("localStorage.setItem('flow-card-view-review', 'detailed')"); go(pg, '#/cards'); go(pg, '#/review')
                pg.wait_for_selector('[data-claim]', timeout=8000); pg.wait_for_timeout(400); s = pg.evaluate(ONE_SCREEN_JS)
                pg.screenshot(path=str(OUT / f"one-screen-{size}{sfx}-{'home' if home else 'safari'}-review-detailed.png"))
                check(dev, f'{where} 复习卡（详细）: one screen, nothing to scroll ({s["page"]} of {s["H"]}px)',
                      s['page'] <= s['H'] and pg.query_selector('.review .detail-line') is not None and s['answers'] and max(s['answers'] + [s['lastBottom']]) <= s['H'] - s['sab'], s)
                if size == 'iphone-se' and not home:  # Safari with its bars showing (375×553): 详细's front still fits
                    pg.set_viewport_size({'width': 375, 'height': 553}); go(pg, '#/cards'); go(pg, '#/review')
                    pg.wait_for_selector('[data-claim]', timeout=8000); pg.wait_for_timeout(400); s = pg.evaluate(ONE_SCREEN_JS)
                    check(dev, f'375×553 Safari 复习卡（详细）: one screen ({s["page"]} of {s["H"]}px)', s['page'] <= s['H'] and s['answers'] and max(s['answers']) <= s['H'], s)
                    pg.set_viewport_size({'width': 375, 'height': 667})
                pg.evaluate("localStorage.removeItem('flow-card-view-review')")
                # 词汇辨析's round (语流 B8's audit: 119-213 px past the screen): no tabs, 怎么区分 open for the first question,
                # one line from the second; both questions one screen, the answers at the bottom and clear of the home bar
                if size == 'iphone-se' and not home:  # Safari with its bars showing: 375×553 (语流 B8 on r33)
                    for H in (553, 667):
                        pg.set_viewport_size({'width': 375, 'height': H}); go(pg, '#/words/confuse'); go(pg, '#/words/confuse/borrow-lend,make-do')
                        pg.wait_for_selector('#mixQ .ans', timeout=8000); pg.wait_for_timeout(400); s = pg.evaluate(ONE_SCREEN_JS)
                        check(dev, f'375×{H} Safari 词汇辨析第 1 题: one screen whatever the toolbar ({s["page"]} of {s["H"]}px)', s['page'] <= s['H'] and s['answers'] and max(s['answers']) <= s['H'], s)
                go(pg, '#/words/confuse'); go(pg, '#/words/confuse/borrow-lend,make-do'); pg.wait_for_selector('#mixQ .ans', timeout=8000); pg.wait_for_timeout(400)
                for k in (1, 2):
                    if k == 2:
                        pg.click('#mixQ .ans'); pg.wait_for_selector('#mixNext', timeout=4000); pg.click('#mixNext')
                        pg.wait_for_selector('#mixQ .ans:not([disabled])', timeout=4000); pg.wait_for_timeout(400)
                    s = pg.evaluate(ONE_SCREEN_JS)
                    pg.screenshot(path=str(OUT / f"one-screen-{size}{sfx}-{'home' if home else 'safari'}-confuse-q{k}.png"))
                    check(dev, f'{where} 词汇辨析第 {k} 题: one screen, nothing to scroll ({s["page"]} of {s["H"]}px)', s['page'] <= s['H'], s)
                    check(dev, f'{where} 词汇辨析第 {k} 题: the answers at the bottom, clear of the home bar',
                          abs(s['mainBottom'] - s['H']) <= 1 and s['answers'] and min(s['answers']) > s['H'] * 0.6 and max(s['answers']) <= s['H'] - s['sab'], s)
                # 精听 (B9's r36 audit F1: the first sentence started at 65% of an SE, 74% with the first-use tip): 👁 in the
                # bar, no row of tools, 读前先认识 without a card: the first sentence at 58% or higher up once the tip is put away,
                # above the bar with it; the bar one line
                go(pg, f'#/m/{PID}/listen'); pg.wait_for_selector('#playAll', timeout=8000); pg.wait_for_timeout(400)
                LS1 = """() => { const l = document.querySelector('#view .line'), bar = document.querySelector('.mini-player');
                    return { first: Math.round(l.getBoundingClientRect().top), H: innerHeight, barTop: Math.round(bar.getBoundingClientRect().top), barH: Math.round(bar.getBoundingClientRect().height),
                             tip: !!document.querySelector('#view .tip-once'), band: !!document.querySelector('#tip-listen-bf') }; }"""
                ls = pg.evaluate(LS1); tipped = None
                if ls['tip'] and not ls['band']:  # 先盲听's band has no 知道了 (P2): it stays while the text is hidden, one line, so a little more room
                    tipped = ls; pg.click('#view .tip-once .link'); pg.wait_for_timeout(300); ls = pg.evaluate(LS1)
                pg.screenshot(path=str(OUT / f"one-screen-{size}{sfx}-{'home' if home else 'safari'}-listen.png"))
                # 大字舒展's larger type and room take the first sentence a little lower: there it is above the bar
                check(dev, f'{where} 精听: the first sentence at {round(ls["first"] / ls["H"] * 100)}% of the screen (58% or higher up; 大字舒展 64%), above the bar, the bar one line',
                      ls['first'] <= ls['H'] * ((0.64 if look == 'big' else 0.58) + (0.06 if ls['band'] else 0)) and ls['first'] < ls['barTop'] and ls['barH'] < 150 and (tipped is None or tipped['first'] < tipped['barTop']), [tipped, ls])
                if size == 'iphone-se' and home:
                    go(pg, f'#/m/{PID}/listen/follow')
                    pg.wait_for_selector('#lsFollow[aria-pressed="true"]')
                    pg.wait_for_timeout(400)
                    follow = pg.evaluate(LS1)
                    stop = pg.locator('#lsFollow').bounding_box()
                    check(dev, where + ' 跟读: Stop and the first line clear the player',
                          stop and stop['y'] >= 0 and stop['y'] + stop['height'] <= follow['barTop']
                          and follow['first'] + 40 < follow['barTop'], [stop, follow])
                    pg.click('#lsFollow')
                if size == 'iphone-se' and not home:  # 我的 → 使用习惯 itself: one screen in every look, above the tabs
                    go(pg, '#/me/habits'); pg.wait_for_selector('[data-hb="look"]', timeout=8000); pg.wait_for_timeout(300)
                    hb = pg.evaluate("""() => ({ look: document.documentElement.dataset.look, scroll: document.scrollingElement.scrollHeight - innerHeight,
                      bottom: Math.round(document.querySelector('.hb-size').getBoundingClientRect().bottom), tabs: Math.round(document.querySelector('.tabs').getBoundingClientRect().top),
                      wide: document.scrollingElement.scrollWidth - innerWidth })""")
                    pg.screenshot(path=str(OUT / f"one-screen-{size}{sfx}-habits.png"))
                    check(dev, f'{where} 使用习惯: one screen in this look, above the tabs, nothing sideways', hb['look'] == look and hb['scroll'] <= 0 and hb['bottom'] <= hb['tabs'] and hb['wide'] <= 0, hb)
                check(dev, f'{where}: no script errors', not errs, errs[:3])
                ctx.close()
      # 今日 on a small phone with the 班级试用问卷 line there: it sits under the plan, and the plan's button is whole above
      # the tabs, at the desk and in 随身听 (场景, on as on the 内测版)
      # also in 大字舒展 (显示, 舒适度 S1), where a long step name takes two lines (B1: the green button stays on the first screen)
      for look, w, h in (('std', 320, 640), ('big', 320, 640), ('big', 375, 667)):
        ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        if look != 'std':
            ctx.add_init_script("try { localStorage.setItem('flow-next-text', JSON.stringify({ look: %s })); } catch (e) {}" % json.dumps(look))
            ctx.route('**/api/next/prefs', lambda r: r.fulfill(json={'prefs': {}}))
        ctx.add_cookies([PHASE1_COOKIE, {'name': 'flow_session', 'value': CFG['learners']['veteran']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/#/', wait_until='load'); settle(pg); pg.wait_for_selector('#trialSv', timeout=8000)
        small = """() => { const R = s => document.querySelector(s).getBoundingClientRect(), tabs = document.querySelector('.tabs').getBoundingClientRect();
          return { go: Math.round(R('#view .one-go').bottom), tabs: Math.round(tabs.top), card: Math.round(R('#view .one-card').bottom), survey: Math.round(R('#trialSv').top),
            wide: document.scrollingElement.scrollWidth - innerWidth }; }"""
        for scene in ('desk', 'listen'):
            pg.click(f'.vt-scene [data-scene={scene}]') if pg.query_selector(f'.vt-scene [data-scene={scene}]:not(.on)') else None
            pg.wait_for_timeout(400); settle(pg); s = pg.evaluate(small)
            pg.screenshot(path=str(OUT / f"one-screen-{w}-today-survey-{scene}{'' if look == 'std' else '-' + look}.png"))
            check(dev, f'{w}×{h} 今日 ({scene}{"" if look == "std" else ", " + look}) with the 问卷 line: the button whole above the tabs, the line under the steps',
                  s['go'] <= s['tabs'] and s['survey'] >= s['card'] and s['wide'] <= 0 and not errs, (s, errs[:2]))
        ctx.close()
    finally:
        browser.close()


# 路径 × 场景 第一期 on for one browser (next_service.phase1; the local UI server only): ctx.add_cookies([PHASE1_COOKIE])
PHASE1_COOKIE = {'name': 'flow_phase1', 'value': '1', 'url': BASE}
# 雅思备考 on for one browser (next_service.ielts; the local UI server only): ctx.add_cookies([IELTS_COOKIE])
IELTS_COOKIE = {'name': 'flow_ielts', 'value': '1', 'url': BASE}


def round2_checks(browser, errs):
    """Four things found on an iPad when the day's changes were tried together (B8's second round, 2026-12-15): 理解's 下一题
    in the column, the word list's filter when the window becomes a narrow one, the filters' words in English, and 全部练习
    on the way back from one of its rows."""
    dev = 'tablet-pages'
    sizes = ((1024, 768), (1180, 688), (1180, 820))

    def open_(w, h, hash_, en=False, big=False, first_week=False):
        ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True,
                                  service_workers='block', reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['english' if en else 'tablet']['token'], 'url': BASE}] + ([PHASE1_COOKIE] if first_week else []))
        if en:
            ctx.add_init_script(EN_ONCE)
        if big:
            ctx.add_init_script("localStorage.setItem('flow-next-text', JSON.stringify({ look: 'big' }))")
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        if big:  # this page only: the account's other pages keep their size
            pg.route('**/api/next/prefs', lambda r: r.fulfill(json={'prefs': {'look': 'big'}}))
        if first_week:  # changed in the page, not by a route that asks the server again: that one has no second try when a connection is refused
            pg.add_init_script("""(() => { const real = window.fetch; window.fetch = (u, o) => real(u, o).then(r => !String(u && u.url || u).includes('/api/next/home') ? r : r.clone().json().then(b => {
              if (b && b.path && b.path.line) b.path.line.stage = 'first-week';
              return new Response(JSON.stringify(b), { status: r.status, headers: { 'Content-Type': 'application/json' } }); }, () => r)); })()""")
        pg.goto(BASE + '/' + hash_, wait_until='load'); settle(pg); pg.wait_for_timeout(400)
        return ctx, pg

    # ---- 理解 sideways: after an answer 下一题 is on screen without scrolling the column, and what the learner chose still shows
    for w, h, en in [(*x, False) for x in sizes] + [(1024, 768, True)]:  # English in large text: the longest
        ctx, pg = open_(w, h, f'#/m/{PID}/check', en=en, big=en)
        pg.wait_for_selector('#studySide .ans', timeout=8000)
        bad = []
        for k in range(12):
            pg.evaluate("""() => { const key = [...document.querySelectorAll('#studySide .ans')]; key[key.length - 1].click(); }""")
            pg.wait_for_selector('#studySide #chkGo', timeout=6000); pg.wait_for_timeout(400)
            got = pg.evaluate("""() => { const col = document.querySelector('#studySide'), c = col.getBoundingClientRect(), b = document.querySelector('#chkGo').getBoundingClientRect(),
                res = document.querySelector('#studySide .chk-res').getBoundingClientRect(), at = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
              const kept = [...document.querySelectorAll('#studySide .chk-o:not(.gone) .ans')].map(x => x.getBoundingClientRect().bottom);
              col.scrollTop = 1e5; const last = [...document.querySelectorAll('#studySide .chk-it')].pop().getBoundingClientRect(), under = document.querySelector('#studySide .chk-res').getBoundingClientRect();
              const reach = last.bottom <= under.top + 1; col.scrollTop = 0;
              return { button: [Math.round(b.top), Math.round(b.bottom)], column: [Math.round(c.top), Math.round(c.bottom)], hit: !!at && at.id === 'chkGo', answers: Math.max(...kept) <= res.top + 1, reach, go: document.querySelector('#chkGo').textContent }; }""")
            if not (got['hit'] and got['button'][1] <= got['column'][1] and (got['answers'] or en) and got['reach']):
                bad.append((k + 1, got))
            if got['go'] in ('看结果', 'See results'):
                break
            pg.click('#chkGo'); pg.wait_for_timeout(300)
        check(dev, f'理解 sideways, {w}×{h}{", English, large text" if en else ""}: after each answer 下一题 can be tapped without scrolling the column{"" if en else ", the answers stay in sight"} and the list of questions can be scrolled clear of it',
              not bad and got['go'] in ('看结果', 'See results'), bad[:2])
        ctx.close()

    # ---- the word list: a filter of the wide page stays chosen, and named, when the window becomes a narrow one
    pressed = "[...document.querySelectorAll('.wp-filt [data-f]')].filter(b => b.getAttribute('aria-pressed') === 'true').map(b => b.dataset.f)"
    for f in ('known', 'new'):
        ctx, pg = open_(1024, 768, '#/cards')
        asked, rows = [], "document.querySelectorAll('#listSlot [data-card]').length"
        pg.on('request', lambda r: asked.append(re.search(r'[?&]f=([a-z]*)', r.url).group(1)) if '/api/next/cards?' in r.url else None)
        whole = pg.evaluate(rows)
        pg.click(f'.wp-filt [data-f="{f}"]'); pg.wait_for_timeout(600)
        pg.set_viewport_size({'width': 507, 'height': 768}); pg.wait_for_timeout(1200)
        narrow = pg.evaluate(pressed); drawn = asked[-1:]
        wide = pg.evaluate("document.documentElement.scrollWidth - innerWidth")
        pg.click('.wp-filt [data-f=""]'); pg.wait_for_timeout(500)
        every = (pg.evaluate(pressed), pg.evaluate(rows))
        check(dev, f'单词 from 1024 to a split window of 507 with the filter "{f}": the filter in force is the one shown as chosen, and 全部 takes it off',
              narrow == drawn == [f] and wide <= 0 and every == ([''], whole) and whole > 0, (narrow, drawn, wide, every))
        ctx.close()
    ctx, pg = open_(507, 768, '#/cards/word')
    pg.set_viewport_size({'width': 1024, 'height': 768}); pg.wait_for_timeout(1200)
    check(dev, '单词 from a split window with the filter 单词 to the whole screen: 单词 is still the one chosen', pg.evaluate(pressed) == ['word'], pg.evaluate(pressed))
    ctx.close()

    # ---- the filters in English: no word runs out of its own button
    for w, h, big, f in ((1024, 768, False, ''), (1180, 820, False, ''), (1366, 1024, False, ''), (1024, 768, False, 'word'), (820, 1180, False, ''), (507, 768, False, 'known'), (320, 768, False, 'known'), (1024, 768, True, ''), (320, 768, True, 'known')):
        ctx, pg = open_(w, h, '#/cards' + ('/' + f if f else ''), en=True, big=big)
        got = pg.evaluate("""() => { const all = [...document.querySelectorAll('.wp-filt button')].map(b => { const r = document.createRange(); r.selectNodeContents(b);
            const t = r.getBoundingClientRect(), x = b.getBoundingClientRect(); return { t: b.textContent, spill: Math.round(Math.max(x.left - t.left, t.right - x.right)), h: Math.round(x.height), lines: r.getClientRects().length }; });
          const box = document.querySelector('.wp-filt').getBoundingClientRect(), last = [...document.querySelectorAll('.wp-filt button')].map(b => b.getBoundingClientRect().right);
          return { look: document.documentElement.dataset.look, on: [...document.querySelectorAll('.wp-filt [aria-pressed="true"]')].map(b => b.dataset.f), all, out: Math.max(...last) > box.right + 1, wide: document.documentElement.scrollWidth - innerWidth }; }""")
        check(dev, f'the word filters in English, {w}×{h}{", large text" if big else ""}{", " + f if f else ""}: every word inside its own button on one line, the one in force chosen',
              got['look'] == ('big' if big else 'std') and got['on'] == [f] and len(got['all']) >= 3 and all(x['spill'] <= 0 and x['lines'] == 1 for x in got['all']) and not got['out'] and got['wide'] <= 0, got)
        ctx.close()

    # ---- 练习 in the first week: 全部练习 opened, a row of it, then back: open still, where it was left
    for w, h in ((1024, 768), (768, 1024), (390, 844)):
        for how in ('back', 'link') if w == 1024 else ('back',):
            ctx, pg = open_(w, h, '#/practice', first_week=True)
            pg.wait_for_selector('details.pc-fold', state='attached', timeout=8000); pg.wait_for_timeout(800)
            first = pg.evaluate("document.querySelector('details.pc-fold').open")
            pg.click('details.pc-fold > summary'); pg.wait_for_timeout(200)
            row = pg.locator('details.pc-fold .pc-row[href="#/follow"]'); row.scroll_into_view_if_needed(); pg.wait_for_timeout(200)
            before = pg.evaluate("Math.round(scrollY)"); row.click()
            pg.wait_for_function("location.hash === '#/follow'"); settle(pg); pg.wait_for_timeout(600)
            if how == 'back':
                pg.go_back()
            else:
                pg.evaluate("location.hash = '#/practice'")
            pg.wait_for_selector('details.pc-fold', state='attached', timeout=8000); settle(pg); pg.wait_for_timeout(1200)
            after = pg.evaluate("({ open: document.querySelector('details.pc-fold').open, y: Math.round(scrollY), row: (r => r.top >= 0 && r.bottom <= innerHeight)(document.querySelector('details.pc-fold .pc-row[href=\"#/follow\"]').getBoundingClientRect()) })")
            pg.click('details.pc-fold > summary') if after['open'] else None
            pg.wait_for_timeout(200); go(pg, '#/follow'); go(pg, '#/practice'); pg.wait_for_timeout(600)
            shut = pg.evaluate("document.querySelector('details.pc-fold').open")
            check(dev, f'全部练习 opened, a row of it and back ({how}), {w}×{h}: still open, the page where it was left; folded by the learner it stays folded',
                  not first and after['open'] and abs(after['y'] - before) <= 2 and after['row'] and not shut, (first, before, after, shut))
            ctx.close()


def tablet_pages_run(pw):
    """考试做题、雅思写作、口语情景 on a tablet held sideways (B9, 2026-12-09; 99-zz-tablet-b4.css, examPaged, speakTablet): the
    run of devices has a tablet upright only. Sideways the question is beside its options and the text beside its
    questions; 结束 goes back although the paper has no address of its own; the keys choose and move; the essay is
    beside the chart, the criteria and a draft's line; the scene has its right column, gives it up upright and is a
    phone's page again when the window is a phone's; and in the home-screen app the scene keeps its own way back."""
    dev = 'tablet-pages'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv, args=['--mute-audio'])
    tok = CFG['learners']['tablet']['token']
    errs = []
    JS = "const vis = e => !!e && e.getClientRects().length > 0, box = e => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]; };"

    def open_(w, h, hash_, home=False):
        ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True,
                                  service_workers='block', reduced_motion='reduce')
        if home:
            ctx.add_init_script(HOME_INIT % json.dumps([0, 0, 0]))
        ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}, IELTS_COOKIE])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/' + hash_, wait_until='load'); settle(pg); pg.wait_for_timeout(400)
        return ctx, pg

    try:
        ctx, pg = open_(1180, 820, '#/speak')
        scenes = pg.locator('.speak-path > .section > .plist').first
        count_columns = "el => getComputedStyle(el).gridTemplateColumns.split(' ').length"
        check(dev, 'speaking choices use two columns on a wide touch screen', scenes.evaluate(count_columns) == 2)
        pg.set_viewport_size({'width': 820, 'height': 1180})
        settle(pg)
        check(dev, 'speaking choices return to one column upright', scenes.evaluate(count_columns) == 1)
        ctx.close()

        # ---- 考试做题, sideways
        ctx, pg = open_(1180, 820, '#/exam/cet4')
        check(dev, 'exam picker has two columns with details across both beneath the choice',
              pg.locator('.ex-page > .ex-list').evaluate(count_columns) == 2 and
              pg.locator('#examCur').evaluate("""el => el.clientWidth >= el.parentElement.clientWidth - 32 &&
                el.getBoundingClientRect().top >= el.previousElementSibling.getBoundingClientRect().bottom"""))
        pg.click('#exStart'); pg.wait_for_selector('.exam-paged .xp-next', timeout=10000); pg.wait_for_timeout(300)
        ex = pg.evaluate("""() => { %s const q = [...document.querySelectorAll('.exam-part .gq')].find(vis), list = q.querySelector('.xp-list');
          return { ask: box(q.querySelector('.q-ask')), a: box(q.querySelector('.ans')), list: vis(list) ? box(list) : null, rows: list ? list.querySelectorAll('.xp-it').length : 0,
            part: q.parentElement.querySelectorAll('.gq').length, cur: list ? [...list.querySelectorAll('.xp-it')].findIndex(b => b.getAttribute('aria-current')) : -1,
            foot: box(document.querySelector('.xp-foot')), column: vis(document.querySelector('.bar')),
            tall: document.documentElement.scrollHeight - innerHeight, wide: document.documentElement.scrollWidth - innerWidth, keys: vis(document.querySelector('.xp-keys')) }; }""" % JS)
        check(dev, 'exam sideways, a question with no text: its options under it on the left; in a 384 column on the right the questions of its part (this one lit), over 下一题; no column of icons, nothing to scroll, no key hints before a key',
              ex['list'] and ex['a'][1] >= ex['ask'][3] and ex['a'][2] <= ex['list'][0] and ex['list'][2] - ex['list'][0] == 384 and ex['rows'] == ex['part'] > 1 and ex['cur'] == 0
              and ex['list'][3] <= ex['foot'][1] and ex['foot'][3] <= 820 and not ex['column'] and ex['tall'] <= 1 and ex['wide'] <= 0 and not ex['keys'], ex)
        pg.keyboard.press('b'); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(200)
        ks = pg.evaluate("""() => { %s const qs = [...document.querySelectorAll('.exam-part .gq')];
          return { chosen: [...qs[0].querySelectorAll('.ans')].findIndex(b => b.classList.contains('chosen')), cur: document.querySelector('.xp-nav [aria-current]').textContent,
            done: document.querySelectorAll('.xp-nav .done').length, shown: qs.filter(vis).length, keys: vis(document.querySelector('.xp-keys')) }; }""" % JS)
        check(dev, 'exam sideways: B chooses the second option, → goes to question 2, the first number is marked, and the keys are named from then on',
              ks == {'chosen': 1, 'cur': '2', 'done': 1, 'shown': 1, 'keys': True}, ks)
        pg.click('.xp-flag'); pg.wait_for_timeout(100)
        li = pg.evaluate("""() => { const r = [...document.querySelectorAll('.exam-paged .xp-list .xp-it')].map(b => [b.querySelector('.a').textContent, !!b.getAttribute('aria-current'), !!b.querySelector('.f')]); return r.slice(0, 3); }""")
        pg.click('.exam-paged .xp-list .xp-it[data-n="2"]'); pg.wait_for_timeout(200)
        li3 = pg.text_content('.xp-nav [aria-current]')
        pg.click('.exam-paged .xp-list .xp-it[data-n="1"]'); pg.wait_for_timeout(200); pg.click('.xp-flag'); pg.wait_for_timeout(100)
        check(dev, 'exam sideways: the list says B for the first, 未答 for the others, the star of the one marked, lights the one on screen, and a tap on a line goes to that question',
              li == [['B', False, False], ['未答', True, True], ['未答', False, False]] and li3 == '3' and pg.text_content('.xp-nav [aria-current]') == '2', (li, li3))
        ri = pg.evaluate("() => [...document.querySelectorAll('.exam-part .gq')].findIndex(x => !!x.closest('article'))")
        pg.click(f'.xp-nav button >> nth={ri}'); pg.wait_for_timeout(250)
        rd = pg.evaluate("""() => { %s const q = [...document.querySelectorAll('.exam-part .gq')].find(vis);
          return { text: box(q.closest('article').querySelector('.xp-text')), a: box(q.querySelector('.ans')), list: !!document.querySelector('.exam-paged .xp-list'), tall: document.documentElement.scrollHeight - innerHeight }; }""" % JS)
        check(dev, 'exam sideways, a question on a text: the text on the left, the options in a 384 column on the right, no list', ri > 0 and rd['text'][2] <= rd['a'][0] and rd['a'][2] - rd['a'][0] == 384 and not rd['list'] and rd['tall'] <= 1, rd)
        pg.click('.xp-nav button >> nth=1'); pg.wait_for_timeout(250)
        left = lambda: int((re.search(r'还有 (\d+) 题没做', pg.text_content('.xp-hand') or '') or [0, -1])[1])
        pg.click('.xp-hand'); n1 = left(); pg.keyboard.press('a'); pg.wait_for_timeout(150); n2 = left()
        check(dev, 'exam sideways: 交卷 at the top says how many are not done, and the number follows the next answer', n1 > 1 and n2 == n1 - 1 and pg.evaluate("!!document.querySelector('.exam-paged')"), (n1, n2))
        pg.click('.xp-quit'); asked = [(pg.text_content('.xp-quit') or '').strip(), pg.evaluate("!!document.querySelector('.exam-paged')")]
        pg.click('.xp-quit'); pg.wait_for_selector('#exStart', timeout=8000); pg.wait_for_timeout(300)
        out = pg.evaluate("() => ({ hash: location.hash, cls: document.body.className, column: document.querySelector('.bar').getClientRects().length > 0, keys: document.onkeydown === null })")
        check(dev, 'exam sideways: 结束 with an answer on the page asks once, then the exam\'s own page (the same address) with the column of icons and the keys given back',
              '再点一次离开' in asked[0] and asked[1] and out['hash'] == '#/exam/cet4' and 'focus' not in out['cls'].split() and 'wide-exam' not in out['cls'].split() and out['column'] and out['keys'], (asked, out))
        ctx.close()

        # ---- 雅思写作, sideways: two columns of questions; the box beside the chart and the four criteria; a draft's line under the box
        ctx, pg = open_(1180, 820, '#/write/ielts')
        pg.wait_for_selector('#view .iw-row', timeout=8000)
        pg.click('#view .iw-tabs button[data-k="1"]'); pg.wait_for_timeout(300)
        rows = pg.evaluate("() => [...document.querySelectorAll('#view .iw-row')].slice(0, 2).map(r => Math.round(r.getBoundingClientRect().top))")
        check(dev, '雅思写作 sideways: the questions two to a row', len(rows) == 2 and rows[0] == rows[1], rows)
        pg.click('#view .iw-row >> nth=0'); pg.wait_for_selector('#iwIn', timeout=8000); pg.wait_for_timeout(400)
        IW = """() => { %s const side = document.querySelector('.iw-side'), chart = document.querySelector('.iw-chart'), note = document.querySelector('.draft-note');
          const hit = e => { const r = e.getBoundingClientRect(), at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !!at && (at === e || e.contains(at)); };
          return { side: box(side), ta: box(document.getElementById('iwIn')), chart: !!chart && side.contains(chart), rubric: vis(document.querySelector('.iw-rubric')), go: box(document.getElementById('iwGo')),
            note: note && vis(note) ? box(note) : null, clear: note && vis(note) ? hit(note.querySelector('button, a') || note) : null,
            solid: [...document.querySelectorAll('#view .btn.primary')].filter(vis).length, wide: document.documentElement.scrollWidth - innerWidth }; }""" % JS
        iw = pg.evaluate(IW)
        check(dev, '雅思写作 sideways: the box on the left; on the right, 384 wide, the chart and the four criteria; 交给 AI 批改 on screen and the one solid button',
              iw['side'][0] >= iw['ta'][2] and iw['side'][2] - iw['side'][0] == 384 and iw['chart'] and iw['rubric'] and iw['go'][3] <= 820 and iw['solid'] == 1 and iw['wide'] <= 0, iw)
        at = pg.evaluate('location.hash')
        pg.locator('#iwIn').press_sequentially('The line graph compares three libraries over six months.', delay=5); pg.wait_for_timeout(2200)
        go(pg, '#/write/ielts'); pg.wait_for_selector('#view .iw-row', timeout=8000)
        go(pg, at); pg.wait_for_selector('#iwIn', timeout=8000); pg.wait_for_timeout(1500)
        dn = pg.evaluate(IW)
        check(dev, '雅思写作 sideways: the line of a draft brought back is under the box, not behind it, and its key can be tapped',
              dn['note'] and dn['note'][1] >= dn['ta'][3] and dn['note'][3] <= dn['go'][1] and dn['clear'], dn)
        pg.set_viewport_size({'width': 820, 'height': 1180}); pg.wait_for_timeout(500)
        up = pg.evaluate("""() => { %s const chart = document.querySelector('.iw-chart'), side = document.querySelector('.iw-side');
          const tops = [...document.querySelectorAll('.iw-rub')].map(e => Math.round(e.getBoundingClientRect().top));
          return { chart: chart.parentElement.id, rubric: vis(document.querySelector('.iw-rubric')), under: box(side)[1] >= box(document.getElementById('iwIn'))[3], cols: tops.filter(t => t === tops[0]).length,
            wide: document.documentElement.scrollWidth - innerWidth }; }""" % JS)
        check(dev, '雅思写作 upright: the chart is back under the question, the rest under the box (the four criteria two to a row)', up == {'chart': 'view', 'rubric': True, 'under': True, 'cols': 2, 'wide': up['wide']} and up['wide'] <= 0, up)
        plan1 = pg.evaluate("!!document.querySelector('.iw-rub-plan')")
        pg.set_viewport_size({'width': 1180, 'height': 820}); go(pg, '#/write/ielts'); pg.wait_for_selector('#view .iw-row', timeout=8000)
        pg.click('#view .iw-tabs button[data-k="2"]'); pg.wait_for_timeout(300)
        pg.click('#view .iw-row >> nth=0'); pg.wait_for_selector('#iwIn', timeout=8000); pg.wait_for_timeout(400)
        t2 = pg.evaluate("""() => { %s const side = document.querySelector('.iw-side'), p = document.querySelector('.iw-rub-plan'), r = document.querySelector('.iw-rubric');
          return { plan: vis(p) && side.contains(p), rows: p ? p.querySelectorAll('.iw-rub').length : 0, kind: p ? p.querySelector('b [lang=en]').textContent : '', under: p ? box(p)[1] >= box(r)[3] : false,
            on: box(side)[3] <= innerHeight, wide: document.documentElement.scrollWidth - innerWidth }; }""" % JS)
        check(dev, '雅思写作 sideways, a Task 2: under the four criteria, how this kind of question is laid out in four lines, named by its kind; a Task 1 (its chart is there) has none',
              not plan1 and t2['plan'] and t2['rows'] == 4 and t2['kind'] and t2['under'] and t2['on'] and t2['wide'] <= 0, (plan1, t2))
        ctx.close()

        # ---- 口语情景, sideways: the right column; upright and at a phone's width it gives everything back
        ctx, pg = open_(1180, 820, '#/speak/cafe-order')
        SP = """() => { %s const side = document.querySelector('.sp-side'), q = s => document.querySelector(s), mic = q('#dlgMic'), start = q('#dlgStart');
          return { side: vis(side) ? box(side) : null, goals: q('.scene-goals').parentElement.className, hint: q('#dlgHint').parentElement.id || q('#dlgHint').parentElement.className,
            useful: [q('details.useful').parentElement.className, q('details.useful').open], start: start ? box(start) : null, mic: vis(mic) ? box(mic) : null,
            how: vis(q('.sp-how')) ? box(q('.sp-how')) : null, past: !!q('#histFold details[open]'),
            ai: q('.msg.ai') ? box(q('.msg.ai')) : null, focus: document.body.classList.contains('focus'), column: vis(q('.bar')), back: vis(q('#view a[href="#/speak"]')),
            box: vis(q('#dlgText')), type: vis(q('#dlgIn .sp-type')), keys: document.onkeydown === null, wide: document.documentElement.scrollWidth - innerWidth }; }""" % JS
        s0 = pg.evaluate(SP)
        check(dev, '口语情景 sideways: the whole screen with a way back; on the right, 384 wide, the tasks and 用得上的说法 (open); the scene and 开始对话 in the middle of the left side',
              s0['focus'] and not s0['column'] and s0['back'] and s0['side'] and s0['side'][2] - s0['side'][0] == 384 and s0['goals'] == 'sp-side' and s0['useful'] == ['sp-side', True]
              and s0['start'] and s0['start'][2] <= s0['side'][0] and 250 < s0['start'][1] < 600 and s0['wide'] <= 0, s0)
        check(dev, '口语情景 sideways, before the talk: under 开始对话, how a round goes (a first round) or the earlier rounds opened, on screen',
              (s0['past'] and not s0['how']) or (s0['how'] and s0['how'][1] >= s0['start'][3] and s0['how'][3] <= 820 and s0['how'][2] <= s0['side'][0]), s0)
        pg.click('#dlgStart'); pg.wait_for_selector('#chat .msg.ai', timeout=8000); pg.wait_for_timeout(400)
        s1 = pg.evaluate(SP)
        check(dev, '口语情景 sideways, talking: the hint\'s place is the right column, the talk stays left of it, the record key 76 px and on screen',
              s1['hint'] == 'sp-side' and s1['ai'] and s1['ai'][2] <= s1['side'][0] and s1['mic'] and s1['mic'][2] - s1['mic'][0] == 76 and s1['mic'][3] <= 820 and not s1['box'] and s1['type'] and not s1['how'] and not s1['past'], s1)
        pg.set_viewport_size({'width': 820, 'height': 1180}); pg.wait_for_timeout(500)
        s2 = pg.evaluate(SP)
        check(dev, '口语情景 turned upright: no right column, the tasks and the fold are over the talk again (the fold shut), the hint by the record key, still the whole screen',
              s2['side'] is None and 'sp-page' in s2['goals'] and s2['useful'][1] is False and 'sp-page' in s2['useful'][0] and s2['hint'] == 'dlgIn' and s2['focus'] and s2['mic'] and s2['wide'] <= 0, s2)
        pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(500)
        s3 = pg.evaluate(SP)
        check(dev, '口语情景 at a phone\'s width: a phone\'s page (the tabs, the box to type in, no 「打字」 key) and the space bar is nobody\'s',
              not s3['focus'] and s3['box'] and not s3['type'] and s3['keys'] and s3['side'] is None and s3['wide'] <= 0, s3)
        ctx.close()
        # the home-screen app hides a page's own 「← 口语路线」 for the top bar's 返回; this page has no top bar on a tablet
        for w, h in ((1180, 820), (820, 1180)):
            ctx, pg = open_(w, h, '#/speak/cafe-order', home=True)
            back = pg.evaluate("""() => { const a = document.querySelector('#view a[href="#/speak"]'), r = a ? a.getBoundingClientRect() : null;
              return { shown: !!a && a.offsetParent !== null, tall: r ? Math.round(r.height) : 0, focus: document.body.classList.contains('focus'), bar: document.querySelector('.bar').getClientRects().length > 0 }; }""")
            check(dev, f'口语情景 in the home-screen app, {w}×{h}: no bar, so the page\'s own 「← 口语路线」 stays, 44 px to tap', back['focus'] and not back['bar'] and back['shown'] and back['tall'] >= 44, back)
            ctx.close()
        round2_checks(browser, errs)
        check(dev, 'no script errors', not errs, errs[:3])
    finally:
        browser.close()


def shell_run(pw):
    """The app shell (B8's audit, 2026-11-25): in the home-screen app a sub-page's own 「← 口语路线」 line gives way to the
    top bar's 返回, which goes there when the app has no page before (Safari keeps the line); a sheet closes with its page
    (a link, or the browser's back); 开局's four level tiles stay one row at 375 px, 推荐 a corner badge; 听力测评 and
    阅读测评 have a title a screen reader says."""
    dev = 'shell'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv, args=['--mute-audio'])
    tok = CFG['learners']['phone']['token']
    errs = []

    def open_(home, w=375, h=667, hash_='#/'):
        ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True)
        if home:
            ctx.add_init_script(HOME_INIT % json.dumps([0, 0, 0]))
        ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/' + hash_, wait_until='load'); settle(pg); pg.wait_for_timeout(400)
        return ctx, pg

    BACK = """() => { const b = document.getElementById('backBtn'), a = [...document.querySelectorAll('#view a.link.small')].find(x => /^←/.test(x.textContent.trim()));
      return {btn: !!b && !b.hidden, label: b && !b.hidden ? b.textContent.trim() : null, line: !!a && a.offsetParent !== null, hash: location.hash}; }"""
    try:
        # the home-screen app, opened straight on a sub-page (no page before it in the app)
        ctx, pg = open_(True, hash_='#/speak/cafe-order')
        s = pg.evaluate(BACK)
        pg.screenshot(path=str(OUT / 'shell-home-sub-page.png'))
        check(dev, 'home-screen app, a sub-page: one 返回 only — the page\'s own 「← 口语路线」 line is hidden, the bar\'s button says where it goes',
              s['btn'] and not s['line'] and s['label'] == '口语路线', s)
        pg.click('#backBtn'); pg.wait_for_timeout(500)
        check(dev, 'home-screen app: that 返回, with no page before, goes where the line went (#/speak), not to the tab', pg.evaluate('location.hash') == '#/speak', pg.evaluate('location.hash'))
        go(pg, '#/speak/cafe-order'); pg.wait_for_timeout(300); s = pg.evaluate(BACK)
        check(dev, 'home-screen app: with a page before it, the button says 返回 and the line stays hidden', s['btn'] and not s['line'] and s['label'] == '返回', s)
        ctx.close()
        # Safari: no 返回 in the bar, the line is the way back
        ctx, pg = open_(False, hash_='#/speak/cafe-order'); s = pg.evaluate(BACK)
        check(dev, 'Safari, a sub-page: the page\'s own 「← 口语路线」 line is there (no 返回 in the bar)', not s['btn'] and s['line'], s)
        # back in front after a while (B9's audit, 2026-11-26: yesterday's 今日 the next morning, dots that no longer hold):
        # the home numbers are asked for again; a short look away asks nothing
        homes = []; pg.on('request', lambda r: homes.append(r.url) if '/api/next/home' in r.url else None)
        AWAY = """mins => { const st = v => { Object.defineProperty(document, 'visibilityState', { get: () => v, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); };
          st('hidden'); const n = Date.now; Date.now = () => n() + mins * 60000; st('visible'); Date.now = n; }"""
        pg.evaluate(AWAY, 1); pg.wait_for_timeout(400); short = len(homes)
        pg.evaluate(AWAY, 6); pg.wait_for_timeout(700)
        check(dev, 'back in front after more than five minutes: the home numbers are asked for again (a minute away: not)', short == 0 and len(homes) == 1, (short, len(homes)))
        # 错题本 with nothing due says so, not 「都复习完了」 (nothing was reviewed); with no mistake at all, no such block
        go(pg, '#/cards/mistake'); mb = pg.evaluate("(() => { const b = document.querySelector('#view .wp-blk .wp-big'), sub = document.querySelector('#view .wp-sub'); return [sub ? sub.textContent.trim() : '', b ? b.textContent.trim() : null]; })()")
        none = mb[0].startswith('共 0 道')
        check(dev, '错题本: no mistake → no 「到期要复习的」 block; mistakes but none due → 「现在没有到期的」', (mb[1] is None) if none else (mb[1] == '现在没有到期的' or mb[1].endswith('道')), mb)
        # 我的's second line: this week's days, completed texts in total, and the current word page's 共 N 个
        # (words and expressions), not every card (B9's audit, 2026-11-26: mistakes and patterns were counted as 词)
        go(pg, '#/me')
        ml = pg.evaluate("""async () => { const h = await (await fetch('/api/next/home')).json(), o = await (await fetch('/api/next/vocab')).json(), st = h.stats;
          return { line: [...document.querySelectorAll('#view .me-head .me-line')].map(e => e.textContent.trim())[1], days: st.habit.done, texts: st.materials_done, words: st.word_cards, total: o.total, cards: st.cards }; }""")
        check(dev, '我的: 「这周学了 N 天 · 累计 N 篇 · 单词本现有 N 个」 (现有: the word list now, not a running total — it goes down when a word is deleted), the words as many as the word page says (not every card)',
              ml['words'] == ml['total'] and ml['line'] == f"这周学了 {ml['days']} 天 · 累计 {ml['texts']} 篇 · 单词本现有 {ml['words']} 个", ml)
        # 练习记录 (the user, 2026-11-27: 「现在看过这个记录就消失了…留存下来，下次复习的时候还能再看一看」): after a 仿写
        # its feedback is kept: under the practice itself (之前练过), in 我的 → 进步 → 练习记录, and as a page of its own;
        # deleting says what goes and what stays, and the record is gone from all three
        go(pg, f'#/m/{PID}/output'); pg.wait_for_selector('#ans', timeout=8000); pg.wait_for_timeout(600)
        none_yet = pg.locator('#pane .hist-fold').count() == 0
        pg.fill('#ans', 'I think noise cancelling headphones are useful for work.'); pg.click('#go')
        pg.wait_for_selector('#finSum, .rw-result, .fb', timeout=15000); pg.wait_for_timeout(600)
        go(pg, '#/history'); pg.wait_for_selector('#view .hist-row, #view .empty', timeout=8000)
        rows = pg.evaluate("[...document.querySelectorAll('#view .hist-row')].map(a => [a.getAttribute('href'), a.textContent.replace(/\\s+/g, ' ').trim()])")
        mine = [r for r in rows if r[0].startswith('#/history/j')]
        check(dev, '练习记录: nothing under a practice not done before; after a 仿写 the list has it, newest first, under 今天',
              none_yet and len(mine) == 1 and rows[0] == mine[0] and '仿写' in mine[0][1] and (pg.text_content('#view .hist-day') or '').strip() == '今天', (none_yet, rows[:3]))
        pg.click('#view .hist-row'); pg.wait_for_selector('#histDel', timeout=8000); pg.wait_for_timeout(300)
        rec = pg.evaluate("""() => ({ h1: document.querySelector('#view h1').textContent.trim(), ai: !!document.querySelector('#view .ai-mark'), blocks: [...document.querySelectorAll('#view .hist-blk h2')].map(h => h.textContent.trim()),
          own: (document.querySelector('#view .hist-own') || {textContent: ''}).textContent.trim(),
          again: (document.querySelector('#view .hist-main') || {getAttribute: () => ''}).getAttribute('href'), solid: document.querySelectorAll('#view .btn.primary').length,
          foot: document.querySelector('#view .hist-foot').textContent.replace(/\\s+/g, ' ').trim(), sideways: document.documentElement.scrollWidth > innerWidth })""")
        check(dev, '练习记录, one record: 今天的练习, no AI mark, the result first, then 你写的 (what was typed, kept with it), one solid button (再练一次, back to that practice), how long it is kept',
              rec['h1'] == '今天的练习' and not rec['ai'] and rec['blocks'][:2] == ['这次的结果', '你写的'] and rec['own'] == 'I think noise cancelling headphones are useful for work.' and rec['again'].endswith('/output') and rec['solid'] == 1
              and rec['foot'].startswith('练习记录保存 180 天；录音不保存。') and not rec['sideways'], rec)
        # a correction that is not in 错题本 can be added from the record (phase 2): its card deleted, the record offers
        # 加进错题本; after a tap the count says it is there again
        added = pg.evaluate("""async id => { const s = await (await fetch('/api/session')).json(), post = (p, b) => fetch(p, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': s.user.csrf }, body: JSON.stringify(b) }).then(r => r.json());
          const one = await (await fetch('/api/next/history/' + id)).json(); return { each: one.fixes.each, total: one.fixes.total }; }""", mine[0][0].split('/')[-1])
        check(dev, '练习记录: a record says for each correction whether it is in 错题本 (as many states as corrections)', len(added['each']) == added['total'], added)
        go(pg, '#/report'); pg.wait_for_selector('#view .rep-row[href="#/history"]', timeout=8000)
        week_row = (pg.text_content('#view .rep-row[href="#/history"]') or '').strip()
        check(dev, '周报: with AI feedback in these 7 days, a row 练习记录 says how many and goes to the list', '练习记录' in week_row and '这 7 天有 1 次 AI 反馈' in week_row, week_row)
        # 单词读音 as a record (phase 2 step 4; the record itself is a stand-in, the page's drawing is what is checked): each
        # word with 读准了 / 没读准 / 拿不准, a reference verdict never drawn as a miss, 再练一次 back to 发音入门
        say_rec = {'id': 'j77', 'kind': 'say', 'type': 'speaking', 'title': '3 个词', 'label': '单词读音', 'at': int(time.time()), 'day': time.strftime('%Y-%m-%d', time.gmtime(time.time() + 8 * 3600)),
                   'score': '', 'note': '1 个没读准', 'round': None, 'lang': 'zh', 'minutes': 2, 'result': {}, 'answer': None, 'said': None, 'fixes': {'total': 1, 'kept': 1}, 'saved': [], 'again': '#/sounds',
                   'items': [{'text': 'ship', 'ok': True, 'tentative': False, 'heard': 'ship', 'note': '', 'tip': '', 'tries': 1}, {'text': 'think', 'ok': False, 'tentative': False, 'heard': 'sink', 'note': '开头读成了 /s/。', 'tip': '', 'tries': 2},
                             {'text': 'very', 'ok': False, 'tentative': True, 'heard': 'wery', 'note': '', 'tip': '', 'tries': 1}]}
        say_url = lambda url: '/api/next/history/j77' in url
        pg.route(say_url, lambda route: route.fulfill(json=say_rec))
        go(pg, '#/history/j77'); pg.wait_for_selector('#view .hist-word', timeout=8000); pg.wait_for_timeout(300)
        sr = pg.evaluate("""() => ({ head: document.querySelector('#view .hist-word').closest('.hist-blk').querySelector('.hist-blk-h').textContent.replace(/\\s+/g, ' ').trim(), st: [...document.querySelectorAll('#view .hist-word .st')].map(x => x.textContent.trim()),
          like: [...document.querySelectorAll('#view .hist-word')].map(w => w.textContent.includes('听起来像')), again: document.querySelector('#view .hist-main').getAttribute('href'),
          solid: document.querySelectorAll('#view .btn.primary').length, sideways: document.documentElement.scrollWidth > innerWidth })""")
        pg.unroute(say_url)
        check(dev, '练习记录, 单词读音: each word says 读准了 / 没读准 / 拿不准 (a reference verdict is not a miss), what it sounded like when it differs, the count in 错题本, 再练一次 to 发音入门',
              sr['st'] == ['读准了', '没读准', '拿不准'] and sr['like'] == [False, True, True] and '1 个没读准 · 都在错题本里' in sr['head'] and sr['again'] == '#/sounds' and sr['solid'] == 1 and not sr['sideways'], sr)
        # 改完再写一遍 (the user, 2026-12-01): on an essay's record (the real one of the learner `split`: 「they go」 → 「they went」
        # in 「Yesterday they go to the park.」), under 改过的地方, a plain button; the sheet shows the learner's own sentence
        # with a gap; a wrong try is told and shown the correction, a right one counts, and the server keeps the latest
        rctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        rctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['split']['token'], 'url': BASE}])
        rp = rctx.new_page(); rerrs = []; rp.on('pageerror', lambda e: rerrs.append(page_error(rp, e)))
        rp.goto(BASE + '/#/', wait_until='networkidle'); settle(rp)
        rec_id = rp.evaluate("fetch('/api/next/history?kind=essay&pack=' + encodeURIComponent('%s')).then(r => r.json()).then(j => j.items[0].id)" % PID)
        go(rp, '#/history/' + rec_id); rp.wait_for_selector('#redoGo', timeout=8000); rp.wait_for_timeout(300)
        offer = [(rp.text_content('#redoGo') or '').strip(), rp.evaluate("document.querySelectorAll('#view .btn.primary').length"), rp.evaluate("document.getElementById('redoGo').getBoundingClientRect().height >= 44")]
        rp.click('#redoGo'); rp.wait_for_selector('#redoIn', timeout=4000)
        gap = rp.evaluate("[document.querySelector('.redo-s').textContent.replace(/\\s+/g, ' ').trim(), document.getElementById('redoIn').getAttribute('autocorrect'), document.getElementById('redoIn').getAttribute('spellcheck')]")
        rp.fill('#redoIn', 'they goes'); rp.click('#redoCheck'); rp.wait_for_timeout(300)
        wrong = (rp.text_content('#redoRes') or '').strip()
        rp.click('#redoCheck'); rp.wait_for_timeout(600)
        rp.click('#redoGo'); rp.wait_for_selector('#redoIn', timeout=4000); rp.fill('#redoIn', 'They went.'); rp.press('#redoIn', 'Enter'); rp.wait_for_timeout(300)
        right = (rp.text_content('#redoRes') or '').strip()
        # 写完了 is off until the server has the try, and Enter does nothing meanwhile: a slow save lost this press (CI 2026-12-15)
        rp.wait_for_selector('#redoCheck:enabled', timeout=8000)
        rp.press('#redoIn', 'Enter'); rp.wait_for_timeout(700)
        line = (rp.text_content('#histRedo .redo-done') or '').strip()
        kept = rp.evaluate("fetch('/api/next/history/redo?id=%s').then(r => r.json()).then(j => j.done)" % rec_id)
        rctx.close()
        check(dev, '改完再写一遍: on the record, a plain button 把改过的 1 处自己再写一遍 (one solid button stays); the sheet shows the sentence with a gap, autocorrect off',
              offer == ['把改过的 1 处自己再写一遍', 1, True] and gap == ['Yesterday to the park.', 'off', 'false'] and not rerrs, (offer, gap, rerrs[:2]))
        check(dev, '改完再写一遍: a wrong try is shown the correction, a right one says 对了; the page then says 自己改对了 1 处 and the server keeps the latest try',
              wrong == '还差一点。这里是：they went' and right == '对了' and line == '自己改对了 1 处' and [(d['i'], d['how'], d['ok']) for d in kept] == [(0, 'write', True)], (wrong, right, line, kept))
        # 听两句、答一句 as a record (a stand-in record too): the question, 说到了 / 意思还没到, the note, a better way with the
        # phrase to learn in bold and 收藏; the learner's own answer is not there (it is not kept)
        two_rec = {'id': 'j88', 'kind': 'two', 'type': 'speaking', 'title': 'A weekend I remember', 'label': '听两句答一句', 'at': int(time.time()), 'day': time.strftime('%Y-%m-%d', time.gmtime(time.time() + 8 * 3600)),
                   'score': '答到了 1 / 2', 'note': '', 'round': None, 'lang': 'zh', 'minutes': 3, 'result': {}, 'answer': None, 'said': None, 'fixes': {'total': 0, 'kept': 0}, 'saved': [], 'again': f'#/two/{PID}',
                   'items': [{'question': 'What do you usually do on a train?', 'question_zh': '你在火车上通常做什么？', 'met': 'met', 'note': '意思清楚。', 'better': 'I usually [[catch up on]] reading.', 'save': 'catch up on', 'assisted': False, 'tries': 1},
                             {'met': 'not_yet', 'note': '还没说到原因。', 'better': 'I like it because ...', 'save': '', 'assisted': True, 'tries': 2}]}
        two_url = lambda url: '/api/next/history/j88' in url
        pg.route(two_url, lambda route: route.fulfill(json=two_rec))
        go(pg, '#/history/j88'); pg.wait_for_selector('#view .hist-q', timeout=8000); pg.wait_for_timeout(300)
        tr = pg.evaluate("""() => ({ q: [...document.querySelectorAll('#view .hist-q')].map(x => !!x.querySelector('.q')), st: [...document.querySelectorAll('#view .hist-q .st')].map(x => x.textContent.trim()),
          bold: (document.querySelector('#view .hist-q .b b') || {textContent: ''}).textContent, keep: document.querySelectorAll('#view .hist-q [data-keep]').length, hint: document.querySelectorAll('#view .hist-q')[1].textContent.includes('看了提示'),
          own: !!document.querySelector('#view .hist-own'), again: document.querySelector('#view .hist-main').getAttribute('href'), solid: document.querySelectorAll('#view .btn.primary').length, sideways: document.documentElement.scrollWidth > innerWidth })""")
        pg.unroute(two_url)
        check(dev, '练习记录, 听两句答一句: the question when it was kept, 说到了 / 意思还没到, the phrase to learn in bold with 收藏, 看了提示 where the hint was used, no 你写的, 再练一次 to that practice',
              tr['q'] == [True, False] and tr['st'] == ['说到了', '意思还没到'] and tr['bold'] == 'catch up on' and tr['keep'] == 1 and tr['hint'] and not tr['own'] and tr['again'] == f'#/two/{PID}' and tr['solid'] == 1 and not tr['sideways'], tr)
        # 写作批改 and 口语测评 as records (stand-ins; B9 12-01: nobody watched these two): the title, no sideways scroll, one
        # solid button (再练一次); 写作批改 shows the marking with what was written folded; a 测评 with feedback can be deleted
        today = time.strftime('%Y-%m-%d', time.gmtime(time.time() + 8 * 3600))
        write_rec = {'id': 'j66', 'kind': 'write', 'type': 'writing', 'title': '工作邮件', 'label': '写作批改', 'at': int(time.time()), 'day': today, 'score': '', 'note': '改了 1 处',
                     'round': None, 'lang': 'zh', 'minutes': 5, 'answer': None, 'said': None, 'fixes': {'total': 1, 'kept': 1}, 'saved': [], 'again': '#/write/email',
                     'result': {'type': 'email', 'task': '告诉客户发货晚一周', 'text': 'Dear Mr. Chen,\n\nThe delivery will be late one week.\n\nBest regards,\nLi Hua',
                                'comment': '结构清楚。', 'level': 'B1', 'scores': {'content': 4, 'organization': 4, 'accuracy': 3, 'range': 3},
                                'fixes': [{'from': 'late one week', 'to': 'a week late', 'why': '时间放在 late 前面'}],
                                'sentences': [{'original': 'The delivery will be late one week.', 'better': 'The delivery will be a week late.', 'fixes': [0]}],
                                'corrected': 'Dear Mr. Chen,\n\nThe delivery will be a week late.\n\nBest regards,\nLi Hua'}}
        assess_rec = {'id': 'a55', 'kind': 'assess', 'type': 'assess', 'title': '口语', 'label': '能力测评', 'at': int(time.time()), 'day': today, 'score': 'B1', 'note': '',
                      'round': None, 'lang': 'zh', 'minutes': None, 'answer': None, 'said': None, 'fixes': {'total': 1, 'kept': 1}, 'saved': [], 'again': '#/radar/test/speaking',
                      'result': {'strength': '说得流利。', 'next': ['多用连接词'], 'transcript': 'I very like my hometown.',
                                 'fixes': [{'from': 'I very like', 'to': 'I really like', 'why': 'very 不修饰动词'}]}}
        for rec_id, stand in (('j66', write_rec), ('a55', assess_rec)):
            # (one-argument callables: Playwright hands a two-argument route handler the request as its second)
            url = (lambda rid: lambda u: '/api/next/history/' + rid in u)(rec_id)
            pg.route(url, (lambda body: lambda route: route.fulfill(json=body))(stand))
            go(pg, '#/history/' + rec_id); pg.wait_for_selector('#view .hist-foot', timeout=8000); pg.wait_for_timeout(300)
            got = pg.evaluate("""() => ({ h1: document.querySelector('#view h1').textContent.trim(), blocks: [...document.querySelectorAll('#view .hist-blk h2, #view h2')].map(h => h.textContent.trim()),
              folds: [...document.querySelectorAll('#view .hist-fold summary span:first-child')].map(x => x.textContent.trim()), del: !!document.getElementById('histDel'),
              solid: document.querySelectorAll('#view .btn.primary').length, again: (document.querySelector('#view .hist-main') || {getAttribute: () => ''}).getAttribute('href'),
              sideways: document.documentElement.scrollWidth > innerWidth,
              tap: { fixed: document.querySelectorAll('#view .wr-sent .fixed .wt').length, text: document.querySelectorAll('#view .wr-fixed .wt').length,
                stray: [...document.querySelectorAll('#view .wt')].filter(w => !w.closest('.wr-sent .fixed, .wr-fixed')).length, hint: document.querySelectorAll('#view .wr-tap').length,
                bars: [...document.querySelectorAll('#view .wr-bars i')].map(i => i.style.width), whole: (document.querySelector('#view .wr-fixed') || {}).textContent || '' } })""")
            pg.unroute(url)
            if rec_id == 'j66':
                # 查词 1.1 (B2's tapToLookup): the corrected English taps like a text's words; the learner's own sentence, the
                # scores, the task and 你写的 do not; nothing of the text changes and the score bars keep their widths
                check(dev, '练习记录, 写作批改: the corrected sentence and text can be tapped word by word (one grey line says so), nothing else can, the text and the bars are as they were',
                      got['tap']['fixed'] == 7 and got['tap']['text'] >= 10 and got['tap']['stray'] == 0 and got['tap']['hint'] == 1 and got['tap']['bars'] == ['80%', '80%', '60%', '60%']
                      and got['tap']['whole'] == write_rec['result']['corrected'], got['tap'])
                check(dev, '练习记录, 写作批改: the marking (逐句改错) with what was written folded under 你写的, one solid button (再练一次 to that type), can be deleted',
                      got['h1'] == '今天的练习' and '逐句改错' in got['blocks'] and '你写的' in got['folds'] and got['solid'] == 1 and got['again'] == '#/write/email' and got['del'] and not got['sideways'], got)
            else:
                check(dev, '练习记录, 口语测评: 做得好的地方 and 改进建议, one solid button (再练一次 to that test), can be deleted (its level stays)',
                      got['h1'] == '今天的练习' and '做得好的地方' in got['blocks'] and '改进建议' in got['blocks'] and got['solid'] == 1 and got['del'] and not got['sideways'], got)
        go(pg, f'#/m/{PID}/output'); pg.wait_for_selector('#pane .hist-fold', timeout=8000)
        fold = (pg.text_content('#pane .hist-fold summary') or '').replace('\n', ' ').strip()
        go(pg, '#/me'); pg.wait_for_function("document.getElementById('meHistV') && document.getElementById('meHistV').textContent.trim()", timeout=8000)
        tile = pg.text_content('#meHistV').strip()
        check(dev, '练习记录: the practice page says 之前练过 1 次 · 最近 今天 (folded), 我的 → 进步 has a fourth tile that says 最近 今天',
              fold.startswith('之前练过') and '1 次 · 最近 今天' in fold and tile == '最近 今天' and pg.locator('#view .me-tiles .me-tile').count() == 4, (fold, tile))
        go(pg, mine[0][0]); pg.wait_for_selector('#histDel', timeout=8000); pg.click('#histDel'); pg.wait_for_selector('#sheet:not([hidden]) [data-m]', timeout=4000)
        ask = pg.evaluate("({ text: document.getElementById('sheet').innerText.replace(/\\s+/g, ' '), choices: [...document.querySelectorAll('#sheet [data-m]')].map(b => b.textContent.trim()), green: document.querySelectorAll('#sheet .btn.primary').length })")
        pg.locator('#sheet [data-m="0"]').first.click(); pg.wait_for_selector('#view .hist-chips', timeout=8000); pg.wait_for_timeout(400)
        left = pg.locator('#view .hist-row[href^="#/history/j"]').count()
        go(pg, f'#/m/{PID}/output'); pg.wait_for_selector('#ans', timeout=8000); pg.wait_for_timeout(700)
        check(dev, '练习记录, 删除这一次: says it cannot be undone and that the score stays; no accent button; then gone from the list and from under the practice',
              '不能恢复；分数会留着，用来算进步' in ask['text'] and ask['choices'] in (['删除'], ['一起删', '只删这条记录']) and ask['green'] == 0 and left == 0
              and pg.locator('#pane .hist-fold').count() == 0, (ask, left))
        # a sheet goes with its page: a link, and the browser's back
        go(pg, '#/me'); pg.click('#meVoice'); pg.wait_for_selector('#sheet:not([hidden])', timeout=4000); pg.wait_for_timeout(300)
        # closing slides away (B9): the sheet itself is shut at once, a copy without ids, out of reach, goes down and is gone
        g = pg.evaluate("""async () => { document.querySelector('#sheet [data-close]').click(); const g = document.querySelector('.sheet-ghost');
          const at = g && {shut: document.getElementById('sheet').hidden, ids: g.querySelectorAll('[id]').length + (g.id ? 1 : 0), hidden: g.getAttribute('aria-hidden'), inert: g.inert,
                           anim: getComputedStyle(g.querySelector('.sheet-card')).animationName};
          await new Promise(r => setTimeout(r, 400)); return {at, gone: !document.querySelector('.sheet-ghost')}; }""")
        check(dev, 'closing a sheet: shut at once, a copy (no ids, inert, hidden from screen readers) slides down and is gone',
              bool(g['at']) and g['at']['shut'] and g['at']['ids'] == 0 and g['at']['hidden'] == 'true' and g['at']['inert'] and g['at']['anim'] == 'sheet-down' and g['gone'], g)
        pg.click('#meVoice'); pg.wait_for_selector('#sheet:not([hidden])', timeout=4000)
        pg.evaluate("location.hash = '#/practice'"); pg.wait_for_timeout(400)
        check(dev, 'a sheet open, another page: the sheet closes with its page', pg.evaluate("document.getElementById('sheet').hidden"))
        go(pg, '#/me'); pg.click('#meVoice'); pg.wait_for_selector('#sheet:not([hidden])', timeout=4000)
        pg.go_back(); pg.wait_for_timeout(500)
        check(dev, 'a sheet open, the browser\'s back: the page before, and no sheet over it', pg.evaluate("document.getElementById('sheet').hidden") and pg.evaluate('location.hash') == '#/practice', pg.evaluate('location.hash'))
        # 开局: four level tiles in one row at 375 px, all one height, 推荐 on one as a corner badge
        go(pg, '#/welcome/edit'); pg.wait_for_selector('.wg-targets .opt', timeout=6000)
        t = pg.evaluate("""() => [...document.querySelectorAll('.wg-targets .opt')].map(o => { const r = o.getBoundingClientRect(), rec = o.querySelector('.rec');
          return [Math.round(r.top), Math.round(r.height), !!rec && !rec.hidden && getComputedStyle(rec).position === 'absolute']; })""")
        check(dev, '开局 at 375 px: the four levels in one row, one height (no third line for 推荐), 推荐 a corner badge',
              len(t) == 4 and len({x[0] for x in t}) == 1 and len({x[1] for x in t}) == 1 and t[0][1] <= 90 and sum(x[2] for x in t) == 1, t)
        # 能力测评: a title a screen reader says
        for kind, name in (('listening', '听力测评'), ('reading', '阅读测评')):
            go(pg, f'#/radar/test/{kind}'); pg.wait_for_timeout(600)
            h1 = pg.evaluate("(h => h && h.textContent.trim())(document.querySelector('#view h1'))")
            check(dev, f'{name}: the page has its h1 (for a screen reader)', h1 == name, h1)
        ctx.close()
        # an older front end than the server's (B8, 2026-11-25: a copy cached before the terms check got the same error on
        # every 重试): an error page takes the new version at once, once; its 重试 takes it again rather than repeat
        ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True, service_workers='block')
        ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
        pg = ctx.new_page(); loads = []
        pg.on('load', lambda _: loads.append(1))
        pg.route('**/api/version', lambda r: r.fulfill(json={'asset': 'zzz-newer'}))
        pg.route('**/api/next/home*', lambda r: r.fulfill(status=403, json={'error': '请先同意新的用户协议'}))
        pg.goto(BASE + '/#/', wait_until='load')
        try:
            pg.wait_for_function("() => localStorage.getItem('flow-update-tried') === JSON.stringify('zzz-newer')", timeout=10000)
        except Exception:
            pass
        pg.wait_for_timeout(6000)  # a loop would reload again and again by now
        first = (len(loads), pg.evaluate("localStorage.getItem('flow-update-tried')"), bool(pg.query_selector('#view #retry')), bool(pg.query_selector('#updateBar')))
        check(dev, 'an error page with a newer version on the server takes it at once, once (no reload loop), then offers it',
              first[0] == 2 and first[1] == '"zzz-newer"' and first[2] and first[3], first)
        pg.click('#view #retry'); pg.wait_for_timeout(5000)
        check(dev, 'and its 重试 takes the new version again instead of repeating the same error', len(loads) == 3, len(loads))
        ctx.close()
        # the Android app's basic mode (1.0.4: the agreement not accepted; it blocks sign-in and sign-up with 403 app-consent):
        # 注册 or 登录 asks the app to ask again instead of opening a form the app would then refuse (C2, native-bridge §10)
        app = """(() => { const asked = window.__asked = []; let state = 'basic';
          window.FlowApp = { features: ['privacy'], has: f => f === 'privacy', on: () => () => {}, off: () => {},
            call: (cmd) => { asked.push(cmd); if (cmd === 'privacy.state') return Promise.resolve({ state, version: '1' }); if (cmd === 'privacy.ask') { const r = window.__answer || 'agreed'; if (r === 'agreed') state = 'agreed'; return Promise.resolve(r); } return Promise.reject(new Error('no')); } }; })()"""
        ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
        ctx.add_init_script(app); ctx.add_init_script(NO_INTRO)
        pg = ctx.new_page(); pg.goto(BASE + '/#/welcome', wait_until='load'); pg.wait_for_selector('#wgReg', timeout=8000)
        # still 'basic' after the app asked: no form
        pg.evaluate("window.__answer = 'basic'"); pg.click('#wgReg'); pg.wait_for_timeout(600)
        no = (pg.evaluate("document.getElementById('sheet').hidden"), pg.evaluate('window.__asked.slice()'))
        # 'agreed': the form opens at once, no second tap
        pg.evaluate("window.__answer = 'agreed'; window.__asked.length = 0"); pg.click('#wgReg')
        try:
            pg.wait_for_selector('#authForm', timeout=4000)
        except Exception:
            pass
        yes = (pg.is_visible('#authForm'), pg.evaluate('window.__asked'))
        check(dev, "the Android app's basic mode: 注册 asks the app first; still not agreed → no form, agreed → the form opens at once",
              no == (True, ['privacy.state', 'privacy.ask']) and yes == (True, ['privacy.state', 'privacy.ask']), (no, yes))
        ctx.close()
        # 底栏「能力」 (the user, 2026-11-26: A, an ordinary tab): five tabs, 能力 in the middle, lit on #/radar; a small dot
        # when skills are due to be measured, the number said to a screen reader; on a 320-pixel phone all five fit
        ctx, pg = open_(False, w=320, h=568, hash_='#/radar'); pg.wait_for_timeout(600)
        # goals set on the radar (nothing is due before that, ability_radar.due_today), then 今日's data again
        pg.evaluate("""async () => { const s = await (await fetch('/api/session')).json();
          await fetch('/api/next/radar/goals', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': s.user.csrf }, body: JSON.stringify({ goals: { reading: 'B2', listening: 'B2' } }) }); }""")
        pg.reload(wait_until='load'); settle(pg); pg.wait_for_timeout(600)
        tb = pg.evaluate("""() => { const as = [...document.querySelectorAll('.tabs a')];
          return { names: as.map(a => a.querySelector('span').textContent), current: (document.querySelector('.tabs a[aria-current=page] span') || {}).textContent,
                   label: document.querySelector('.tabs a[data-nav=radar]').getAttribute('aria-label'), dot: !document.getElementById('radarBadge').hidden,
                   widths: as.map(a => Math.round(a.getBoundingClientRect().width)), lines: as.map(a => Math.round(a.querySelector('span').getBoundingClientRect().height)),
                   sideways: document.scrollingElement.scrollWidth > innerWidth }; }""")
        due = pg.evaluate("fetch('/api/next/home').then(r => r.json()).then(h => (h.stats || {}).radar_due)")
        go(pg, '#/me'); me_radar = pg.locator('#view a[href="#/radar"]').count(); ctx.close()
        # the dot only for a skill measured before and due again (B9, 2026-11-26): goals set, nothing measured yet → none
        check(dev, '底栏: five tabs, 能力 in the middle and lit on #/radar; no dot for skills never measured; 我的 has no second way in',
              tb['names'] == ['今日', '练习', '能力', '单词', '我的'] and tb['current'] == '能力' and due == 0 and not tb['dot'] and tb['label'] is None and me_radar == 0, (tb, due, me_radar))
        check(dev, '底栏 at 320 px: five tabs of 44 px or more, one line each, nothing sideways',
              min(tb['widths']) >= 44 and max(tb['lines']) <= 20 and not tb['sideways'], tb)
        # Coming to a page seen before (the user, 2026-11-26: 从一个页面返回到另外一个页面的时候，整个页面就会稍微抖动一下……
        # 没必要抖动): no skeleton in between, no rise, and 返回 puts the page where it was left, all in one frame.
        # One record a frame: how far down, the title, where the title is, rises running, #view marked busy, its opacity.
        WATCH = """() => { const view = document.getElementById('view'), R = window.__nav = { f: [], skel: 0, shift: 0, on: true };
          new MutationObserver(() => { if (R.on && view.querySelector('.skeleton')) R.skel++; }).observe(view, { childList: true, subtree: true });
          try { new PerformanceObserver(l => { for (const e of l.getEntries()) if (R.on) R.shift += e.value; }).observe({ type: 'layout-shift' }); } catch (e) { R.shift = -1; }
          const tick = () => { if (!R.on) return; const h = view.querySelector('h1');
            R.f.push([Math.round(scrollY), h ? h.textContent.trim() : '', h ? Math.round(h.getBoundingClientRect().top) : -1,
                      document.getAnimations().filter(a => a.animationName === 'rise' && a.playState === 'running').length,
                      view.hasAttribute('data-busy') ? 1 : 0, +getComputedStyle(view).opacity]);
            requestAnimationFrame(tick); };
          requestAnimationFrame(tick); }"""
        WATCHED = "() => { const R = window.__nav; R.on = false; return R; }"
        title = "(h => h ? h.textContent.trim() : '')(document.querySelector('#view h1'))"

        def watched(act, wait=700):
            pg.evaluate(WATCH); pg.wait_for_timeout(120); act(); pg.wait_for_timeout(wait)
            return pg.evaluate(WATCHED)

        def calm(r, name, y, others):  # the page called `name` is at y from its first frame on, still, and no other page or skeleton came between
            mine = [f for f in r['f'] if f[1] == name]
            return (r['skel'] == 0 and bool(mine) and all(f[0] == y and f[3] == 0 for f in mine) and len({f[2] for f in mine}) == 1
                    and {f[1] for f in r['f']} <= {name, *others} and r['f'][-1][1] == name and r['f'][-1][4:] == [0, 1])
        ctx, pg = open_(False, 375, 560, '#/library'); lib = pg.evaluate(title)
        y = pg.evaluate("(() => { scrollTo(0, 160); return Math.round(scrollY); })()")
        go(pg, '#/practice'); prac = pg.evaluate(title)
        check(dev, 'a page opened for the first time comes in as before (the rise)', pg.evaluate("document.getElementById('view').classList.contains('enter')") and pg.evaluate('scrollY') == 0)
        r = watched(lambda: pg.go_back())
        check(dev, '返回 to the page before: no skeleton in between, it is where it was left from its first frame, it does not rise, nothing shifts',
              y >= 60 and lib and prac and lib != prac and calm(r, lib, y, [prac]) and 0 <= r['shift'] < 0.02, (y, r['skel'], r['shift'], r['f'][:3], r['f'][-3:]))
        r = watched(lambda: pg.evaluate("location.hash = '#/practice'"))
        check(dev, 'a page seen before, by a link or a tab: no skeleton, no rise, from the top', calm(r, prac, 0, [lib]) and 0 <= r['shift'] < 0.02, (r['skel'], r['shift'], r['f'][:3], r['f'][-3:]))
        # its data late (answers kept two minutes are now too old, the server takes 0.9 s): the page left goes pale, still no skeleton
        pg.evaluate("(() => { const n = Date.now; Date.now = () => n() + 180000; const f = window.fetch; window.fetch = (...a) => new Promise(r => setTimeout(r, 900)).then(() => f(...a)); })()")
        r = watched(lambda: pg.go_back(), 2000)
        pale = [f for f in r['f'] if f[1] == prac and f[4] and f[5] < 0.8]
        check(dev, '返回 with slow data: the page left stays, marked busy, and goes pale; then the page before, where it was left; no skeleton at any time',
              calm(r, lib, y, [prac]) and bool(pale), (r['skel'], len(pale), r['f'][:2], r['f'][-2:]))
        ctx.close()
        # 我的 → 使用习惯 (the user and B9, 2026-11-26): one screen on an iPhone SE, nothing to scroll and no sheet; each
        # two-choice setting a radio group with one chosen, 显示 one of three (舒适度 S1); a choice takes effect at once and
        # is kept with the account, so another device has it (07-prefs.js)
        ctx, pg = open_(False, hash_='#/me'); pg.click('[data-tap="me-habits"]'); pg.wait_for_selector('[data-hb="look"]', timeout=6000); pg.wait_for_timeout(300)
        hb = pg.evaluate("""() => ({ hash: location.hash, scroll: document.scrollingElement.scrollHeight - innerHeight, sheet: !document.getElementById('sheet').hidden,
          bottom: Math.round(document.querySelector('.hb-size').getBoundingClientRect().bottom), tabs: Math.round(document.querySelector('.tabs').getBoundingClientRect().top),
          groups: [...document.querySelectorAll('.hb-seg')].map(g => [g.getAttribute('role'), document.getElementById(g.getAttribute('aria-labelledby')).textContent, g.querySelectorAll('[role=radio][aria-checked=true]').length]),
          look: [...document.querySelectorAll('[data-hb="look"]')].map(b => b.textContent + (b.getAttribute('aria-checked') === 'true' ? '*' : '')) })""")
        pg.click('[data-hb="card_review"][data-v="detailed"]'); pg.click('[data-hb="look"][data-v="tight"]'); pg.wait_for_timeout(600)
        look_now = pg.evaluate("[document.documentElement.dataset.look, getComputedStyle(document.documentElement).getPropertyValue('--d').trim()]"); ctx.close()
        ctx, pg = open_(False, hash_='#/me/habits'); pg.wait_for_selector('[data-hb="look"]', timeout=6000)  # another device, the same account
        other = pg.evaluate("""() => ({ review: (document.querySelector('[data-hb="card_review"][aria-checked="true"]') || {dataset: {}}).dataset.v,
          look: document.documentElement.dataset.look, chosen: (document.querySelector('[data-hb="look"][aria-checked="true"]') || {dataset: {}}).dataset.v })""")
        pg.click('[data-hb="card_review"][data-v="simple"]'); pg.click('[data-hb="look"][data-v="std"]'); pg.wait_for_timeout(500); ctx.close()
        check(dev, '我的 → 使用习惯: one screen at 375×667 (no scrolling, above the tabs, no sheet), each switch a radio group with one chosen, 显示 标准 of three',
              hb['hash'] == '#/me/habits' and hb['scroll'] <= 0 and hb['bottom'] <= hb['tabs'] and not hb['sheet'] and len(hb['groups']) >= 6
              and all(g[0] == 'radiogroup' and g[2] == 1 for g in hb['groups']) and hb['look'] == ['标准*', '大字舒展', '紧凑'], hb)
        check(dev, '使用习惯 takes effect at once and is kept with the account: another device has 复习卡 详细 and 显示 紧凑',
              look_now[0] == 'tight' and float(look_now[1]) == .8 and other == {'review': 'detailed', 'look': 'tight', 'chosen': 'tight'}, (look_now, other))
        # 路径 × 场景 第一期's switch: off as on 语流 (no cookie), on as on the 内测版 (PHASE1_COOKIE); a guest and an account
        seen = []
        for on in (False, True):
            for signed in (False, True):
                ctx = browser.new_context(viewport={'width': 375, 'height': 667}, locale='zh-CN')
                ctx.add_cookies(([PHASE1_COOKIE] if on else []) + ([{'name': 'flow_session', 'value': tok, 'url': BASE}] if signed else []))
                pg = ctx.new_page(); pg.goto(BASE + '/robots.txt')  # a page of the site, so fetch has its origin (not about:blank)
                seen.append(pg.evaluate("""async () => [(await (await fetch('/api/session')).json()).paths,
                  ((await (await fetch('/api/next/home')).json()).session || {}).paths]"""))
                ctx.close()
        check(dev, '第一期 switch: off without the test cookie (as on 语流), on with it (as on the 内测版), in the session and the home data',
              seen == [[False, False], [False, False], [True, True], [True, True]], seen)
        # 雅思备考's switch: its own cookie, independent of 第一期's (IELTS_COOKIE alone, PHASE1_COOKIE alone)
        seen = []
        for cookies in ([], [IELTS_COOKIE], [PHASE1_COOKIE]):
            ctx = browser.new_context(viewport={'width': 375, 'height': 667}, locale='zh-CN')
            ctx.add_cookies(cookies + [{'name': 'flow_session', 'value': tok, 'url': BASE}])
            pg = ctx.new_page(); pg.goto(BASE + '/robots.txt')
            seen.append(pg.evaluate("""async () => { const s = await (await fetch('/api/session')).json(), h = (await (await fetch('/api/next/home')).json()).session || {};
              return [s.ielts, h.ielts, s.paths]; }"""))
            ctx.close()
        check(dev, '雅思备考 switch: off without its cookie, on with it, apart from 第一期 (in the session and the home data)',
              seen == [[False, False, False], [True, True, False], [False, False, True]], seen)
        # 舒适度 F0 (2026-12-08): a row, a bottom-bar cell and a tappable white card answer a press. Pressed with the
        # pointer over them, as Chrome on Android sets :hover together with :active: later files clear a row's :hover
        # shade on touch screens, and the press has to win over that. Under reduced motion the card changes shade.
        PRESSED = """s => { const e = [...document.querySelectorAll(s)].find(x => x.offsetParent && x.getBoundingClientRect().height > 0); if (!e) return null;
          e.scrollIntoView({ block: 'center' }); const cs = getComputedStyle(e), r = e.getBoundingClientRect(); return [cs.backgroundColor, cs.transform, r.x + r.width / 2, r.y + r.height / 2]; }"""

        def press(pg, sel):
            if not pg.evaluate(PRESSED, sel):
                return None
            pg.wait_for_timeout(80); rest = pg.evaluate(PRESSED, sel)
            pg.mouse.move(rest[2], rest[3]); pg.mouse.down(); pg.wait_for_timeout(260)
            held = pg.evaluate(PRESSED, sel); pg.mouse.move(1, 1); pg.mouse.up(); pg.wait_for_timeout(120)
            return [rest[0] != held[0], held[1] != 'none']  # [the shade changed, it shrank]

        for motion, card in (('no-preference', [False, True]), ('reduce', [True, False])):
            ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True, reduced_motion=motion)
            ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
            pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
            pg.goto(BASE + '/#/', wait_until='load'); settle(pg); pg.wait_for_timeout(400)
            got = {'tab': press(pg, '.tabs a:not([aria-current=page])'), 'tab-on': press(pg, '.tabs a[aria-current=page]')}
            go(pg, '#/me'); pg.wait_for_selector('#view a.grow', timeout=8000); pg.wait_for_timeout(300)
            got.update({'row': press(pg, '#view a.grow'), 'button-row': press(pg, '#view button.grow'), 'out': press(pg, '#view .me-out .grow.danger')})
            go(pg, '#/library'); pg.wait_for_selector('#view .lib-way', timeout=8000); pg.wait_for_timeout(300)
            got['card'] = press(pg, '#view .lib-way')
            check(dev, f'按下去有反应 (motion {motion}): a row and a bottom-bar cell go a shade darker, the tab one is on stays, a white card ' + ('changes shade' if motion == 'reduce' else 'shrinks a hair'),
                  got['tab'] == [True, False] and got['tab-on'] == [False, False] and got['row'] == [True, False] and got['button-row'] in (None, [True, False])
                  and got['out'] in (None, [True, False]) and got['card'] == card, got)
            ctx.close()
        # 平板 理解 (B8, 2026-12-09, the user's tablet design): held sideways the text stays where 读 had it and the
        # question is in the column on the right, so the header does not move from 读 to 理解; an answer marks its
        # sentence in the text and 下一题 is at the column's foot. Turned upright the question is back in the page with
        # the answer kept, and turned back the column has it again.
        CHK = """() => { const a = document.querySelector('#studySide'), q = document.querySelector('#pane .q, #studySide:not([hidden]) .q'), go = document.querySelector('#studySide:not([hidden]) #chkGo');
          const r = go && go.getBoundingClientRect(), c = a && a.getBoundingClientRect();
          return { col: !!(a && !a.hidden && a.querySelector('.q')), page: !!document.querySelector('#pane .q'), text: !!document.querySelector('#pane .chk-text'),
            ev: document.querySelectorAll('.chk-text .sent.ev').length, answered: !!(q && q.querySelector('.ans.right')), q: q ? q.dataset.q : null,
            foot: !!(r && c && c.bottom - r.bottom < 40), x: Math.round(document.querySelector('.study-head').getBoundingClientRect().left),
            wide: document.documentElement.scrollWidth > innerWidth + 1, dots: !!document.querySelector('#pane .chk-dots'), nav: !!document.querySelector('#pane .chk-nav'),
            list: [...document.querySelectorAll('#studySide:not([hidden]) .chk-nav [data-k]')].map(b => [b.querySelector('.k').textContent, b.getAttribute('aria-current') === 'true',
              b.getBoundingClientRect().right <= c.right + 1]), coldots: !!document.querySelector('#studySide:not([hidden]) .chk-dots') }; }"""
        ctx = browser.new_context(viewport={'width': 1180, 'height': 820}, is_mobile=True, has_touch=True, device_scale_factor=1, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + '/#/m/v5-work-b1-to-do-list-that-works/read', wait_until='load'); settle(pg); pg.wait_for_selector('#reader', timeout=8000)
        x_read = pg.evaluate("Math.round(document.querySelector('.study-head').getBoundingClientRect().left)")
        pg.click('[data-step=check]'); pg.wait_for_selector('#studySide .q', timeout=8000); pg.wait_for_timeout(300)
        t0 = pg.evaluate(CHK)
        pg.click('#studySide .ans[data-o="0"]'); pg.wait_for_selector('#studySide #chkGo', timeout=8000); pg.wait_for_timeout(300)
        t1 = pg.evaluate(CHK); pg.screenshot(path=str(OUT / 'tablet-check-1180.png'))
        pg.set_viewport_size({'width': 820, 'height': 1180}); pg.wait_for_timeout(500); t2 = pg.evaluate(CHK)
        pg.set_viewport_size({'width': 1180, 'height': 820}); pg.wait_for_timeout(500); t3 = pg.evaluate(CHK)
        check(dev, '平板 理解 sideways: the text on the left, the question in the column, the header where 读 had it',
              t0['col'] and not t0['page'] and t0['text'] and t0['x'] == x_read and not t0['wide'], [x_read, t0])
        check(dev, '平板 理解: an answer marks its sentence in the text, 下一题 at the column\'s foot', t1['answered'] and t1['ev'] >= 1 and t1['foot'], t1)
        check(dev, '平板 理解 turned upright: the question in the page, answered as before; turned back, in the column again',
              t2['page'] and not t2['col'] and not t2['text'] and t2['answered'] and t3['col'] and t3['text'] and t3['answered'] and t3['q'] == t1['q'], [t2, t3])
        pg.click('#studySide .chk-nav [data-k="2"]'); pg.wait_for_selector('#studySide .q[data-q="2"]', timeout=4000); t4 = pg.evaluate(CHK)
        check(dev, '平板 理解: the column lists the questions in place of the dots (the answered one ticked or crossed, the one on screen marked, '
              'inside the column); a tap goes to that question; upright the dots as on a phone',
              len(t3['list']) >= 3 and t3['list'][0][0] in ('✓', '✕') and t3['list'][0][1] and t3['list'][1][0] == '2' and all(x[2] for x in t3['list'])
              and not t3['coldots'] and t4['q'] == '2' and t4['list'][2][1] and not t4['answered'] and t2['dots'] and not t2['nav'], [t3['list'], t4['list'], t4['q'], t2['dots'], t2['nav']])
        ctx.close()
        check(dev, 'no page errors', not errs, errs[:3])
    finally:
        browser.close()


def backlog_run(pw):
    """Reviews piled up after a break (ux-longterm-audit 1.1, 11, 16, 2026-11-24): no new words today and the word page
    says so; the review page says 「先做 40 个（还有 N 个）」 and, after those 40, offers a place to stop; the small links
    a finger needs (结束, 去读, 去练, 按 B1 挑选 · 调整, 怎么写的) take a tap 44 px around them. r28 section 3: 单词每天
    (a cap in minutes: done at the cap, 继续复习 past it, the new words a day it keeps up with) and a finished book's next."""
    dev = 'backlog'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    try:
        ctx = browser.new_context(viewport={'width': 1280, 'height': 900}, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['pile']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/#/cards', wait_until='networkidle'); settle(pg)
        o = pg.evaluate("fetch('/api/next/vocab').then(r => r.json())")
        note = pg.text_content('#newPaused') if pg.query_selector('#newPaused') else ''
        # the 新词 row still holds the learner's own saved words (3): the line says it is the book's new words that wait
        # (B9's audit 第 6 条: 「新词 3 个」 beside 「新词明天继续」)
        newrow = pg.evaluate("[...document.querySelectorAll('#view .wp-today .wp-row')].map(r => r.textContent.replace(/\\s+/g, '')).find(t => t.startsWith('新词')) || ''")
        check(dev, 'reviews piled up (60 > 3 x 10): no new book words today, and the word page says the book\'s new words wait (saved ones still come)',
              o['new_paused'] and o['due'] >= 60 and note.strip() == '到期的词比较多，今天先复习，词书的新词明天继续。' and newrow == f"新词{o['new']}个", (o['due'], o['new'], o['new_paused'], note, newrow))
        home = pg.evaluate("fetch('/api/next/home').then(r => r.json())")
        step = next((x for x in (home.get('path') or {}).get('steps', []) if x.get('key') == 'review'), {})
        check(dev, "today's word step says new words wait", '新词明天继续' in step.get('sub', ''), step)
        go(pg, '#/review'); pg.wait_for_timeout(300)
        total = o['due'] + o['new']
        foot = pg.text_content('.rfoot') or ''
        check(dev, 'the review page says 先做 40 个（还有 N 个）, not 1 / 40 alone', f'先做 40 个（还有 {total - 40} 个）' in foot and '1 / 40' in foot, foot)
        check(dev, '结束 on the review page takes a tap 44 px around it', (pg.evaluate(TAP44_JS, '.rtop a.link') or {}).get('ok'), pg.evaluate(TAP44_JS, '.rtop a.link'))
        for k in range(60):
            # the next card or the end page, whichever comes: after the 40th answer the end page first asks the server
            # what is left (60-review.js), which on a slow runner outlasts a fixed pause (A2: two misses on GitHub)
            try:
                pg.wait_for_selector('#view .done-card, #view [data-claim], #view [data-self]', timeout=10000)
            except Exception:
                break
            if pg.query_selector('.done-card'):
                break
            if pg.query_selector('[data-claim]'):
                pg.click('[data-claim="know"]'); card = pg.wait_for_selector('#view .open-card', timeout=4000); pg.keyboard.press('Enter')
                card.wait_for_element_state('hidden', timeout=10000); continue  # this answer has gone: the next card is drawn
            el = pg.query_selector('[data-self="good"]'); el.click(); el.wait_for_element_state('hidden', timeout=10000)
        try:
            pg.wait_for_selector('.done-card #stopOk', timeout=10000)
        except Exception:
            pass
        head = pg.text_content('.done-card h2') if pg.query_selector('.done-card') else ''
        stop = pg.text_content('#stopOk') if pg.query_selector('#stopOk') else ''
        again = pg.text_content('#again') if pg.query_selector('#again') else ''
        check(dev, 'after the 40: a place to stop, 今天做到这里也行 as the main button, 再做 beside it', head.startswith('这一轮复习了 40 个') and '今天做到这里也行' in stop
              and again.startswith('再做') and 'primary' not in (pg.get_attribute('#again', 'class') or '')
              and (pg.text_content('.done-card a.btn.primary[href="#/"]') or '').strip() == '今天就到这里', (head, stop, again))
        for page, sel, name in (('#/report', '.rep-row[href="#/easy"]', '周报「轻松读」那一行'), ('#/report', '.rep-row[href="#/speak"]', '周报「口语情景」那一行'), ('#/report', '.rep-more[href="#/radar"]', '周报「看雷达」'),
                                ('#/', '.section-head a.link[href="#/welcome/edit"]', '今日「按 B1 挑选 · 调整」'), (f'#/m/{PID}/listen', '#originMore', '材料的「怎么写的」')):
            go(pg, page); pg.wait_for_timeout(300)
            t = pg.evaluate(TAP44_JS, sel)
            check(dev, f'{name} takes a tap 44 px around it', t is not None and t['ok'], t)
        # 背词计划: 20 new words a day at 90 % comes to over half an hour a month in: the number, the way out, and one tap to 10
        go(pg, '#/vocab/plan'); pg.click('#dn [data-v="20"]'); pg.wait_for_timeout(200)
        hint = pg.text_content('#dnHint') or ''
        # every learner has the day's word time now (time_budget, r28 第 1 段: 15 minutes at 60 a day), so the way out is the
        # number of new words that time keeps up with (单词每天, r28 第 3 段), not a flat 10
        wmh = pg.text_content('#wmHint') or ''
        fit = pg.get_attribute('#wmFit', 'data-n')
        check(dev, 'plan: more than the day\'s word time says the minutes and offers the number that fits, one tap away',
              '一个月后每天约' in hint and '按单词每天 15 分钟' in wmh and '比 15 分钟多' in wmh and pg.is_visible('#wmFit') and not pg.is_visible('#dnTen'), (hint, wmh))
        pg.click('#wmFit'); pg.wait_for_timeout(200)
        check(dev, 'plan: after the tap, that number is chosen and the offer is gone',
              fit and pg.input_value('#dnOwn') == fit and not pg.is_visible('#wmFit'), (fit, pg.input_value('#dnOwn'), pg.text_content('#wmHint')))
        # r28 section 3: 单词每天 5 分钟. The 40 answered above are past it: today's words are done, the rest waits for the
        # coming days, 继续复习 goes on past the cap
        csrf = CFG['learners']['pile']['csrf']
        plan = pg.evaluate("fetch('/api/next/vocab').then(r => r.json()).then(o => o.plan)")
        st = pg.evaluate("([p, csrf]) => fetch('/api/next/vocab/plan', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, "
                         "body: JSON.stringify({book: p.book, daily_new: 10, retention: p.retention, word_minutes: 5})}).then(r => r.status)", [plan, csrf])
        fresh = lambda: (pg.reload(wait_until='load'), settle(pg), go(pg, '#/cards'), pg.wait_for_timeout(300))  # the page keeps API answers in memory (05-data.js)
        fresh()
        o = pg.evaluate("fetch('/api/next/vocab').then(r => r.json())")
        later = pg.text_content('#laterLine') if pg.query_selector('#laterLine') else ''
        check(dev, 'a cap of 5 minutes already used: 今天的单词做完了, the rest waits, 继续复习 one tap away',
              st == 200 and o['cap'] == 5 and o['due'] + o['new'] == 0 and o['later'] > 0 and f"还有 {o['later']} 个复习留到之后几天" in later
              and '单词每天 5 分钟' in later and pg.is_visible('#moreRev'), (st, o.get('cap'), o.get('due'), o.get('later'), later))
        pg.click('#moreRev'); pg.wait_for_timeout(500)
        check(dev, '继续复习 goes on past the cap', 'review/more' in pg.url and bool(pg.query_selector('[data-claim], [data-self]')), pg.url)
        # the plan page: 5 minutes keep up with about 3 new words a day; 10 a day is more: the number that fits, one tap away
        go(pg, '#/vocab/plan'); pg.wait_for_timeout(300)
        wmh = pg.text_content('#wmHint') or ''
        check(dev, 'plan: 单词每天 5 分钟 says the new words a day it keeps up with, and offers that number',
              pg.get_attribute('#wm [data-m="5"]', 'aria-pressed') == 'true' and '按单词每天 5 分钟，每天大约能学 3 个新词' in wmh and pg.is_visible('#wmFit'), wmh)
        pg.click('#wmFit'); pg.wait_for_timeout(200)
        check(dev, 'plan: after the tap, 3 new words a day and no more offer', pg.input_value('#dnOwn') == '3' and not pg.is_visible('#wmFit'),
              (pg.input_value('#dnOwn'), pg.text_content('#wmHint')))
        # a book nearly done, then done: what comes next, one tap away (the API's answer is changed here; test_vocab tests vocab_service)
        def book(route, kind):
            r = route.fetch(); o = r.json()
            o['book'].update(left=12, days=2, soon=kind == 'soon', done=kind == 'done', finish=None if kind == 'done' else o['book'].get('finish'),
                             next={'id': 'high', 'title': '高阶词汇', 'new': 2400}, exam_first=False)
            route.fulfill(response=r, json=o)
        pg.route('**/api/next/vocab', lambda route: book(route, 'soon'))
        fresh()
        soon = pg.text_content('#bookSoon') if pg.query_selector('#bookSoon') else ''
        check(dev, 'a book nearly done: the new words left, the days, and the next book with its new words',
              '还剩 12 个新词，大约 2 天背完' in soon and '接下来推荐《高阶词汇》' in soon and '还剩约 2,400 个新词' in soon, soon)
        pg.unroute('**/api/next/vocab'); pg.route('**/api/next/vocab', lambda route: book(route, 'done'))
        fresh()
        done = pg.text_content('#bookDone') if pg.query_selector('#bookDone') else ''
        # (B9's 第一批: a page has one main button — today's 开始背单词 — so 换成 is a plain button beside 先只复习)
        check(dev, 'a finished book: 背完了, 换成 the next one, 先只复习 beside it; still one main button on the page',
              '背完了' in done and (pg.text_content('#bookNext') or '') == '换成《高阶词汇》' and pg.is_visible('#bookRest')
              and len(pg.query_selector_all('#view .btn.primary')) == 1, done)
        pg.click('#bookRest'); pg.wait_for_timeout(100)
        gone = not pg.query_selector('#bookDone')
        fresh()
        check(dev, '先只复习 puts the card away, and it stays away', gone and not pg.query_selector('#bookDone'), gone)
        pg.unroute('**/api/next/vocab')
        check(dev, 'no script errors', not errs, errs[:3])
        ctx.close()
    finally:
        browser.close()


# ---- 启动动画 and 选方向和目标 (r27): the mark on every opening, the one page a new learner answers once, the same page
# from 我的; five sizes, light and dark
START_SIZES = {'phone': (390, 844, True), 'phone-360': (360, 780, True), 'phone-land': (844, 390, True), 'tablet': (820, 1180, True), 'desktop': (1440, 900, False)}
SPLASH_JS = "() => { const s = document.getElementById('splash'); return s ? [s.className, getComputedStyle(s).visibility] : null; }"


def start_run(pw):
    dev = 'start'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    try:
        for size, (w, h, touch) in START_SIZES.items():
            for theme in ('light', 'dark'):
                tag = f'{size} {theme}'
                ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, device_scale_factor=2, locale='zh-CN',
                                          color_scheme=theme, bypass_csp=True)
                ctx.add_init_script(NO_INTRO)  # the one-page form itself; 新手引导 v2 over it is tour_run's
                pg = ctx.new_page(); errs = []
                pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
                # a first visit: the full mark (name and line), about a second, then the page, which is the one-page start
                pg.goto(BASE + '/', wait_until='commit'); pg.wait_for_selector('#splash', state='attached', timeout=5000)
                # read the mark once next.js has run (it sets <html data-look> in the same go as the mark's 「first」): a
                # fixed 120 ms was before that on a busy runner, and the mark was read as if it were not a first visit
                pg.wait_for_function("() => !!document.documentElement.dataset.look || !document.getElementById('splash')", timeout=5000)
                first = pg.evaluate(SPLASH_JS)
                if size == 'phone':
                    pg.wait_for_timeout(500); pg.screenshot(path=str(OUT / f'start-splash-{theme}.png'))
                pg.wait_for_selector('#splash', state='detached', timeout=5000)
                gone = pg.evaluate('Math.round(performance.now())')
                check(dev, f'{tag}: a first visit shows the full mark for about a second, then the start page', first and 'first' in first[0] and 900 <= gone <= 2500
                      and pg.evaluate('location.hash') == '#/welcome', (first, gone, pg.evaluate('location.hash')))
                settle(pg); pg.wait_for_timeout(200)
                lay = pg.evaluate(LAYOUT_JS, touch)
                tabs = pg.evaluate("getComputedStyle(document.querySelector('.tabs')).display")
                check(dev, f'{tag}: the start page fits (no sideways scroll, nothing squeezed, controls big enough), without the tabs',
                      lay['overflow'] <= 1 and not lay['squeezed'] and not lay.get('small') and not lay.get('smallFields') and tabs == 'none',
                      (lay['overflow'], lay['squeezed'], lay.get('small'), lay.get('smallFields'), tabs))
                bad = []
                for kind, items in pg.evaluate(A11Y_JS).items():
                    bad += [f'{kind}: {x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)}' for x in items]
                check(dev, f'{tag}: contrast, names and labels on the start page', not bad, f'{len(bad)}: ' + ' | '.join(bad[:4]))
                # 注册 and 登录 one level (the owner on WeChat, 2026-11-25: 「注册一般和登录是一级的」): two equal buttons under
                # 开始学习, and the sheet each opens says which it is, with the other one tab away
                acct = pg.evaluate("""() => { const r = document.getElementById('wgReg'), l = document.getElementById('wgLogin'); if (!r || !l) return null;
                  const a = r.getBoundingClientRect(), b = l.getBoundingClientRect(), cr = getComputedStyle(r), cl = getComputedStyle(l), go = document.getElementById('wgGo').getBoundingClientRect();
                  return {reg: r.textContent.trim(), login: l.textContent.trim(), row: Math.abs(a.top - b.top) < 1 && a.top > go.bottom, h: Math.round(a.height),
                          same: Math.abs(a.width - b.width) < 1 && Math.abs(a.height - b.height) < 1 && ['backgroundColor', 'color', 'fontSize', 'fontWeight', 'borderTopColor'].every(k => cr[k] === cl[k])}; }""")
                check(dev, f'{tag}: 「注册账号」 and 「已有账号？登录」 side by side under 开始学习, the same size and look',
                      bool(acct) and acct['reg'] == '注册账号' and acct['login'] == '已有账号？登录' and acct['row'] and acct['same'] and acct['h'] >= 40, acct)
                if size == 'phone':
                    sheet = "() => ({title: document.getElementById('sheetTitle').textContent, tabs: [...document.querySelectorAll('#sheet [role=tab]')].map(b => b.textContent.trim() + (b.getAttribute('aria-selected') === 'true' ? '*' : ''))})"
                    pg.click('#wgReg'); pg.wait_for_selector('#authForm [name=username]', timeout=4000); pg.wait_for_timeout(300); a = pg.evaluate(sheet)
                    pg.screenshot(path=str(OUT / f'start-sheet-register-{theme}.png'))
                    pg.click('#sheet button[data-close]'); pg.wait_for_selector('#sheet', state='hidden', timeout=4000)
                    pg.click('#wgLogin'); pg.wait_for_selector('#authForm [name=password]', timeout=4000); pg.wait_for_timeout(300); b = pg.evaluate(sheet)
                    pg.screenshot(path=str(OUT / f'start-sheet-login-{theme}.png'))
                    pg.click('#sheet button[data-close]'); pg.wait_for_selector('#sheet', state='hidden', timeout=4000)
                    check(dev, f'{tag}: 注册账号 opens 注册语流 on 注册, 已有账号？登录 opens 登录语流 on 登录; 注册｜登录 the only tabs',
                          a == {'title': '注册语流', 'tabs': ['注册*', '登录']} and b == {'title': '登录语流', 'tabs': ['注册', '登录*']}, (a, b))
                # 考试 opens the exams; an exam suggests a level (推荐), picked unless one was chosen by hand
                pg.click('[data-goal="exam"]'); pg.click('[data-exam="cet4"]'); pg.wait_for_timeout(150)
                rec = pg.evaluate("[...document.querySelectorAll('[data-target]')].filter(b => !b.querySelector('.rec').hidden).map(b => [b.dataset.target, b.getAttribute('aria-checked')])")
                pg.click('[data-exam="cet6"]'); pg.wait_for_timeout(100)
                rec6 = pg.evaluate("document.querySelector('[data-target][aria-checked=true]').dataset.target")
                pg.click('[data-target="C1"]'); pg.click('[data-exam="ielts"]'); pg.wait_for_timeout(100)
                kept = pg.evaluate("document.querySelector('[data-target][aria-checked=true]').dataset.target")
                check(dev, f'{tag}: 考试 opens the exams; 四级 suggests B1, 六级 B2; a level picked by hand stays', rec == [['B1', 'true']] and rec6 == 'B2' and kept == 'C1', (rec, rec6, kept))
                # 一周学几天 (每周目标): 5 for an exam, 4 otherwise, until picked by hand
                days = lambda: pg.evaluate("(b => b && +b.dataset.days)(document.querySelector('[data-days][aria-checked=true]'))")
                # (goals are chosen more than one since 2026-11-26: a tap adds or takes away one)
                d_exam = days(); pg.click('[data-goal="exam"]'); pg.click('[data-goal="daily"]'); d_daily = days()
                pg.click('[data-days="6"]'); pg.click('[data-goal="exam"]'); pg.click('[data-goal="daily"]'); d_kept = days()
                row = pg.evaluate("new Set([...document.querySelectorAll('[data-days]')].map(b => Math.round(b.getBoundingClientRect().top))).size")
                check(dev, f'{tag}: 一周学几天: 5 days for an exam, 4 otherwise, 2–7 in one row; a number picked by hand stays', (d_exam, d_daily, d_kept, row) == (5, 4, 6, 1), (d_exam, d_daily, d_kept, row))
                # 学英语为了什么, more than one (the user, 2026-11-26): up to three, the first is 主要; a fourth is not taken
                pg.click('[data-goal="work"]'); pg.click('[data-goal="daily"]'); pg.click('[data-goal="media"]'); pg.wait_for_timeout(150)
                mg = pg.evaluate("""() => ({ on: [...document.querySelectorAll('[data-goal][aria-pressed=true]')].map(b => b.dataset.goal),
                  main: [...document.querySelectorAll('[data-goal]')].filter(b => !b.querySelector('.main').hidden).map(b => b.dataset.goal),
                  role: document.querySelector('.wg-goals').getAttribute('role'), toast: (document.getElementById('toast') || {}).textContent || '' })""")
                pg.click('[data-goal="work"]'); pg.click('[data-goal="daily"]')  # back to 考试 alone for what follows
                check(dev, f'{tag}: 学英语为了什么: more than one (a group of toggles), the first 主要, three at most',
                      sorted(mg['on']) == ['daily', 'exam', 'work'] and mg['main'] == ['exam'] and mg['role'] == 'group' and '最多选 3 个' in mg['toast'], mg)
                if size == 'phone':
                    pg.click('[data-target="B2"]'); pg.wait_for_timeout(100)
                    pg.screenshot(path=str(OUT / f'start-page-{theme}.png'), full_page=True)
                pg.fill('#wgDateIn', (__import__('datetime').date.today() + __import__('datetime').timedelta(days=60)).isoformat())
                pg.click('#wgGo'); pg.wait_for_function("() => location.hash === '#/'", timeout=6000); settle(pg)
                guest = pg.evaluate("JSON.parse(localStorage.getItem('flow-next-guest'))")
                check(dev, f'{tag}: started as a guest: the choices kept on the phone, materials one band below the target, today shown',
                      guest['goal'] == 'exam' and guest['goals'] == ['exam'] and guest['exam'] == 'ielts' and guest['level_source'] == 'guess' and guest['level'] == {'C1': 'B2', 'B2': 'B1'}[guest['target']] and guest['weekly_goal'] == 6
                      and pg.query_selector('#view .hello, #view .today-plan') is not None, guest)
                # the next opening: the mark alone and short; never the start page again
                pg.reload(wait_until='commit'); pg.wait_for_selector('#splash', state='attached', timeout=5000)
                again = pg.evaluate(SPLASH_JS)
                pg.wait_for_selector('#splash', state='detached', timeout=5000); settle(pg)
                check(dev, f'{tag}: opened again: the short mark only, then 今日 (the start page does not come back)', again and 'first' not in again[0] and pg.evaluate('location.hash') in ('', '#/'),
                      (again, pg.evaluate('location.hash')))
                check(dev, f'{tag}: no script errors', not errs, errs[:3])
                ctx.close()
        # an older account (goal only), signed out, opens the site (/, or 认识语流's 「免费开始学」 → /#/join), lands on the
        # start page and signs in there: 今日 follows, not the questions again (the owner, 2026-11-26)
        back = []
        for start in ('/', '/#/join'):
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
            if 'NO_INTRO' in globals():  # (新手引导 v2 over the start page: this check is about signing in under it)
                ctx.add_init_script(NO_INTRO)
            pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
            pg.goto(BASE + start, wait_until='networkidle'); settle(pg); pg.wait_for_timeout(400)
            landed = pg.evaluate('location.hash')
            if pg.evaluate("document.getElementById('sheet').hidden"):
                pg.click('#wgLogin'); pg.wait_for_selector('#authForm', timeout=4000)
            tab = pg.query_selector('#sheetCard [role=tab]:has-text("登录")')
            if tab and tab.get_attribute('aria-selected') != 'true':
                tab.click(); pg.wait_for_timeout(250)
            pg.fill('#authForm [name=username]', 'ui-returning'); pg.fill('#authForm [name=password]', CFG['learners']['returning']['password'])
            pg.click('#authForm [type=submit]')
            pg.wait_for_function("() => document.getElementById('sheet').hidden", timeout=8000); settle(pg); pg.wait_for_timeout(500)
            back.append((start, landed, pg.evaluate('location.hash'), pg.query_selector('#view .hello, #view .today-plan') is not None,
                         pg.query_selector('[data-goal]') is None, errs[:2]))
            ctx.close()
        check(dev, 'an older account signed out opens / or /#/join, lands on the start page, signs in there: 今日, not the questions again',
              all(l == '#/welcome' and h in ('#/', '') and today and gone and not e for (_, l, h, today, gone, e) in back), back)
        # 你现在是…… (路径 × 场景 第一期 1a): off (as on 语流) nothing of it; on (PHASE1_COOKIE, as on the 内测版) 今日 asks once,
        # the sheet keeps it, 学习目标和水平 shows it; a guest's 开局 has the step before 学英语为了什么, and the choice gives
        # that step its start
        def who_page(on, hash_='#/'):
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
            ctx.add_init_script(NO_INTRO)
            ctx.add_cookies(([PHASE1_COOKIE] if on else []) + [{'name': 'flow_session', 'value': CFG['learners']['who']['token'], 'url': BASE}])
            pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
            pg.goto(BASE + '/' + hash_, wait_until='networkidle'); settle(pg); pg.wait_for_timeout(600)
            return ctx, pg, errs
        post_who = """t => fetch('/api/next/identity', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': t},
          body: JSON.stringify({identity: 'work'})}).then(r => r.status)"""
        prof = "fetch('/api/next/home').then(r => r.json()).then(h => h.profile)"
        ctx, pg, errs = who_page(False)
        off = (pg.query_selector('#idAsk') is None, pg.evaluate(post_who, CFG['learners']['who']['csrf']), 'identity' in (pg.evaluate(prof) or {}))
        go(pg, '#/welcome/edit'); off += (pg.query_selector('[data-iv]') is None,)
        ctx.close()
        check(dev, '你现在是…… off (as on 语流): no notice on 今日, the route a 404, nothing in the profile, nothing on 学习目标和水平',
              off == (True, 404, False, True) and not errs, (off, errs[:2]))
        ctx, pg, errs = who_page(True)
        # a one-time notice waits until this phone knows the account's tips (08-tips.js: the next visit), as 看操作指南 does
        pg.wait_for_function("() => Object.keys(localStorage).some(k => k.startsWith('flow-tips-'))", timeout=6000); pg.reload(wait_until='networkidle'); settle(pg); pg.wait_for_timeout(600)
        asked = pg.query_selector('#idAsk') is not None
        if asked:
            pg.click('#idAskGo'); pg.wait_for_selector('#sheetCard [data-iv="college"]', timeout=4000)
            pg.click('#sheetCard [data-iv="college"]'); pg.click('#sheetCard [data-ig2="3"]'); pg.click('#idSave')
            pg.wait_for_selector('#sheet', state='hidden', timeout=4000); pg.wait_for_timeout(400)
        kept = pg.evaluate(prof) or {}
        gone = pg.query_selector('#idAsk') is None
        go(pg, '#/welcome/edit'); pg.wait_for_timeout(300)
        shown = pg.evaluate("[(document.querySelector('[data-iv][aria-checked=true]') || {dataset: {}}).dataset.iv, (document.querySelector('[data-ig2][aria-checked=true]') || {}).textContent]")
        ctx.close()
        check(dev, '你现在是…… on (as on the 内测版): 今日 asks once, the sheet keeps 其他专业大学生 · 大三 with the account, 学习目标和水平 shows it',
              asked and gone and kept.get('identity') == 'college' and kept.get('grade') == 3 and shown == ['college', '大三'] and not errs, (asked, gone, kept.get('identity'), kept.get('grade'), shown, errs[:2]))
        # 路径 (第一期 2d): off, 能力 is as it was and the route a 404; on, an English major (大二) sees the route's four
        # stages with 备考专四 as 现在 and its milestones, each a real count that opens where it is practised; the radar and
        # its one green button stay the first screen; 换一段 keeps the learner's own pick
        ctx, pg, errs = who_page(False, '#/radar'); pg.wait_for_selector('#radarGo', timeout=8000); pg.wait_for_timeout(500)
        off = (pg.query_selector('.path-card') is None, pg.evaluate("fetch('/api/next/path').then(r => r.status)"))
        ctx.close()
        check(dev, '路径 off (as on 语流): 能力 has no route, the route a 404', off == (True, 404) and not errs, (off, errs[:2]))
        ctx, pg, errs = who_page(True)
        said = pg.evaluate("""t => fetch('/api/next/identity', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': t},
          body: JSON.stringify({identity: 'tem', grade: 2})}).then(r => r.status)""", CFG['learners']['who']['csrf'])
        check(dev, '路径 on: 英语专业 · 大二 is kept (the route needs it)', said == 200, said)
        pg.goto(BASE + '/#/', wait_until='networkidle'); pg.reload(wait_until='networkidle'); settle(pg); pg.wait_for_timeout(500)
        line = pg.evaluate("(document.querySelector('.route-line') || {textContent: ''}).textContent.trim()")
        check(dev, '路径 on: at the foot of 今日\'s steps, 本阶段：备考专四 · 小目标 n / 5 (or 6), to 能力', bool(re.fullmatch(r'本阶段：备考专四 · 小目标 \d / [56]\s*›?', line)), line)  # 6 where this server has 段落听写 to practise
        go(pg, '#/radar'); pg.wait_for_selector('.path-row', timeout=8000); pg.wait_for_timeout(400)
        route = pg.evaluate("""() => ({ title: document.querySelector('.path-card h2').textContent.trim(), stages: [...document.querySelectorAll('.path-stages li')].map(l => l.className + ':' + l.querySelector('b').textContent.trim()),
          rows: [...document.querySelectorAll('.path-row')].map(r => [r.querySelector('.t').textContent.trim(), /^\\d+ \\/ \\d+$|^做到了$/.test(r.querySelector('.r').textContent.trim()), (r.getAttribute('href') || '').startsWith('#/')]),
          first: document.getElementById('radarGo').getBoundingClientRect().bottom <= innerHeight, solid: document.querySelectorAll('#view .btn.primary').length,
          small: [...document.querySelectorAll('.path-row, #pathPick')].filter(e => e.getBoundingClientRect().height < 44).length, sideways: document.documentElement.scrollWidth > innerWidth })""")
        pg.click('#pathPick'); pg.wait_for_selector('#sheetCard [data-stage="express"]', timeout=4000); pg.click('#sheetCard [data-stage="express"]'); pg.wait_for_timeout(900)
        picked = pg.evaluate("[document.querySelector('.path-stages .now b').textContent.trim(), document.querySelector('.path-ms h2').textContent.trim(), !!document.querySelector('.path-wait')]")
        # 按年级来 puts it back (and leaves this learner as it was found, for a run against a kept server)
        pg.click('#pathPick'); pg.wait_for_selector('#sheetCard [data-stage=""]', timeout=4000); back_label = (pg.text_content('#sheetCard [data-stage=""]') or '').strip()
        pg.click('#sheetCard [data-stage=""]'); pg.wait_for_timeout(900)
        back = [back_label, pg.evaluate("document.querySelector('.path-stages .now b').textContent.trim()")]
        ctx.close()
        check(dev, '路径 on (as on the 内测版): under the radar, 给英语专业同学的练习路线 with 备考专四 as 现在 and five milestones (背过 5 篇 among them), each a count and a link; the radar button still on the first screen, one solid button, 44px rows',
              route['title'] == '给英语专业同学的练习路线' and route['stages'][:2] == ['open:打基础', 'now:备考专四'] and len(route['rows']) in (5, 6) and any(r[0] == '背过 5 篇' for r in route['rows']) and all(r[1] and r[2] for r in route['rows'])
              and '语流自编' in route['rows'][1][0] and route['first'] and route['solid'] == 1 and not route['small'] and not route['sideways'] and not errs, (route, errs[:2]))
        check(dev, '路径: 换一段 → 练表达 is 现在; its practice is not written yet, so the page says so and shows 备考专四\'s milestones',
              picked == ['练表达', '先把前面这一段补齐', True], picked)
        check(dev, '路径: 按年级来 puts the stage back to the year\'s (备考专四)', back == ['按年级来', '备考专四'], back)
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
        ctx.add_cookies([PHASE1_COOKIE]); pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/', wait_until='networkidle'); pg.wait_for_selector('.intro.in', timeout=8000); pg.wait_for_timeout(500)
        nxt = '.intro-go .intro-next'
        pg.click(nxt); pg.wait_for_timeout(500)
        t2 = pg.evaluate("document.querySelector('.intro-step.cur .intro-t').textContent")
        pg.click('.intro-step.cur [data-iv="tem"]'); pg.click('.intro-step.cur [data-ig2="2"]'); pg.click(nxt); pg.wait_for_timeout(600)
        start = pg.evaluate("""() => [document.querySelector('.intro-step.cur .intro-t').textContent,
          [...document.querySelectorAll('.intro-step.cur [data-ig][aria-pressed=true]')].map(b => b.dataset.ig),
          (document.querySelector('.intro-step.cur [data-ie][aria-checked=true]') || {dataset: {}}).dataset.ie]""")
        pg.click('[data-intro="back"]'); pg.wait_for_timeout(600)  # back, now 中学生: the start 英语专业 gave is taken back (D2: none for 中学生)
        pg.click('.intro-step.cur [data-iv="school"]'); pg.click(nxt); pg.wait_for_timeout(600)
        again = pg.evaluate("() => [...document.querySelectorAll('.intro-step.cur [data-ig][aria-pressed=true]')].map(b => b.dataset.ig)")
        ctx.close()
        check(dev, '开局 on: 你现在是…… after 欢迎; 英语专业 · 大二 starts 学英语为了什么 at 考试 · 专四 (the learner can change it); changed to 中学生, nothing is picked for them',
              t2 == '你现在是……' and start == ['你学英语主要为了什么？', ['exam'], 'tem4'] and again == [] and not errs, (t2, start, again, errs[:2]))
        # 测评能改难度、也要测得准 (第一期, loop.md P1 ① P3 ①): on, the reading check is one text of four questions at a time,
        # two or three texts; a result a band away offers 用 B2 学 (the result is set here: the answers are not known to the page)
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
        ctx.add_init_script(NO_INTRO)
        ctx.add_cookies([PHASE1_COOKIE, {'name': 'flow_session', 'value': CFG['learners']['adapt']['token'], 'url': BASE}])
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        def offer(route):
            res = route.fetch(); o = res.json(); o['use_level'] = {'level': 'B2', 'now': 'B1'}; route.fulfill(response=res, json=o)
        pg.route('**/api/next/assess/comprehension', offer)
        pg.goto(BASE + '/#/radar/test/reading', wait_until='networkidle'); pg.wait_for_selector('#aNext', state='attached', timeout=8000)
        seen = []
        for _ in range(4):
            if not pg.query_selector('#aNext'):
                break
            seen.append([pg.text_content('#view .kicker') or '', len(pg.query_selector_all('.gq')), pg.text_content('#aNext')])
            pg.evaluate("() => document.querySelectorAll('.gq').forEach(q => q.querySelector('.ans').click())")
            pg.click('#aNext'); pg.wait_for_timeout(700)
        pg.wait_for_selector('#useLvGo', timeout=8000)
        btn = pg.text_content('#useLvGo')
        pg.click('#useLvGo'); pg.wait_for_selector('#useLv', state='detached', timeout=6000)
        kept = pg.evaluate("fetch('/api/next/home').then(r => r.json()).then(h => [h.profile.level, h.profile.level_source])")
        ctx.close()
        check(dev, '测评 on: the reading check goes one text of four questions at a time (2–3 texts), and 用 B2 学（现在 B1） makes B2 the measured level',
              2 <= len(seen) <= 3 and all(x[1] == 4 and '最多 3 段' in x[0] for x in seen)
              and [x[2] for x in seen] == ['下一段'] * (len(seen) - 1) + (['交卷，看结果'] if len(seen) == 3 else ['下一段']) and btn == '用 B2 学（现在 B1）'
              and kept == ['B2', 'placed'] and not errs, (seen, btn, kept, errs[:2]))
        # 雅思目标分 (雅思备考 1a): off, 我的考试 has no band row; on, choosing 雅思 shows it, 7.0 is kept with the exam and the
        # IELTS home data has it with a week of practice
        band = []
        for on in (False, True):
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
            ctx.add_init_script(NO_INTRO)
            ctx.add_cookies(([IELTS_COOKIE] if on else []) + [{'name': 'flow_session', 'value': CFG['learners']['band']['token'], 'url': BASE}])
            pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
            pg.goto(BASE + '/#/me', wait_until='networkidle'); settle(pg)
            pg.click('#meExam'); pg.wait_for_selector('#egSave', timeout=6000)
            pg.click('#sheetCard [data-exam="ielts"]'); pg.wait_for_timeout(200)
            shown = pg.is_visible('#egBand')
            if shown:
                pg.click('#egBand [data-ib="7"]')
            pg.click('#egSave'); pg.wait_for_function("() => document.getElementById('sheet').hidden", timeout=6000)
            home = pg.evaluate("fetch('/api/next/ielts/home').then(r => r.status === 200 ? r.json() : r.status)")
            band.append((shown, home if not on else (home['target']['overall'], [i['key'] for i in home['week']['items']], bool(home['today'])), not errs))
            ctx.close()
        check(dev, '雅思目标分: off, no band row and the IELTS home data is a 404; on, 雅思 shows the row, 7.0 is kept, the week has speaking, writing and reading',
              band == [(False, 404, True), (True, (7.0, ['speaking', 'writing', 'reading'], True), True)], band)
        # 提醒统一 (第一期 1e): 我的 → 提醒和每周邮件 is one screen on (when, the hour in it, where, mail, calendar, weekly
        # mail), the two rows as before off
        rem = []
        for on in (False, True):
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
            ctx.add_init_script(NO_INTRO)
            ctx.add_cookies(([PHASE1_COOKIE] if on else []) + [{'name': 'flow_session', 'value': CFG['learners']['remind']['token'], 'url': BASE}])
            pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
            pg.goto(BASE + '/#/me', wait_until='networkidle'); settle(pg)
            pg.click('#meRemind'); pg.wait_for_selector('#sheetCard', timeout=6000); pg.wait_for_timeout(400)
            if not on:
                rem.append((bool(pg.query_selector('#rmDay')), not pg.query_selector('[data-rs]'), not errs))
            else:
                pg.click('#sheetCard [data-rs="evening"]'); pg.wait_for_selector('#rmHour', timeout=4000)
                hours = pg.evaluate("[...document.querySelectorAll('#rmHour option')].map(o => Number(o.value))")
                pg.click('#sheetCard [data-rp="walk"]'); pg.wait_for_timeout(500)
                kept = pg.evaluate("fetch('/api/next/remind').then(r => r.json()).then(r => [r.slot, r.place, r.hour])")
                said = pg.text_content('#rmBody') or ''
                pg.click('#sheetCard [data-rs="off"]'); pg.wait_for_timeout(500)
                rem.append((hours, kept, '随身听' in said, bool(pg.query_selector('#rmHour')), bool(pg.query_selector('#rmMailW')), not errs))
            ctx.close()
        check(dev, '提醒统一: off, 我的 → 提醒 has its two rows as before; on, one screen: 晚上 gives 17–20 with 19 chosen, 在路上 says 随身听 and is kept; 不用提醒 leaves only the weekly mail',
              rem == [(True, True, True), ([17, 18, 19, 20], ['evening', 'walk', 19], True, False, True, True)], rem)
        # a new account without settings: the page, written to the account in one call; 今日 then suggests a test
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['fresh']['token'], 'url': BASE}])
        ctx.add_init_script(NO_INTRO)
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
        check(dev, 'a signed-in account without settings gets the start page (no 注册 or 登录 there)', pg.evaluate('location.hash') == '#/welcome' and not pg.query_selector('#wgLogin') and not pg.query_selector('#wgReg'), pg.evaluate('location.hash'))
        pg.click('[data-goal="exam"]'); pg.click('[data-exam="cet6"]'); pg.wait_for_timeout(100)
        said = pg.evaluate("(el => el && !el.hidden ? el.textContent : '')(document.getElementById('wgPlan'))")
        pg.screenshot(path=str(OUT / 'start-plan-note.png'), full_page=True)
        pg.click('#wgGo')
        pg.wait_for_function("() => location.hash === '#/'", timeout=6000); settle(pg); pg.wait_for_timeout(300)
        vp = pg.evaluate("fetch('/api/next/vocab').then(r => r.json()).then(o => o.plan && [o.plan.book, o.plan.daily_new])")
        check(dev, 'with an exam, the page says a word plan will be made, and starting makes it: the exam\'s book, 10 a day',
              '《六级词汇》每天 10 个新词' in said and vp == ['cet6', 10], (said, vp))
        prof = pg.evaluate("fetch('/api/next/home').then(r => r.json()).then(h => [h.profile, h.level_guess])")
        note = pg.evaluate("(document.getElementById('levelGuess') || {}).textContent || ''")
        # (PRODUCT-CHANGES 3, 0024: the 3-minute 测词汇量 first, 能力's tests beside it)
        links = pg.evaluate("[...document.querySelectorAll('#levelGuess a')].map(a => a.getAttribute('href'))")
        check(dev, 'the account keeps goal, exam (the exam goal of 考试冲刺), target and a guessed level; 今日 suggests a test: 测词汇量 first, 能力 beside it',
              prof[0]['goal'] == 'exam' and prof[0]['exam'] == 'cet6' and prof[0]['target'] == 'B2' and prof[0]['level'] == 'B1' and prof[0]['weekly_goal'] == 5 and prof[1]
              and '测词汇量' in note and links == ['#/vocab/test', '#/radar/test'], (prof, note[:40], links))
        pg.screenshot(path=str(OUT / 'start-today-hint.png'))
        pg.click('#lgLater'); pg.wait_for_timeout(200)
        check(dev, '「以后再说」 puts the suggestion away', pg.query_selector('#levelGuess') is None)
        # 我的 → 学习目标和水平: the same page, with the current level, minutes and topics; saved, it goes back to 我的
        go(pg, '#/me'); pg.click('a[href="#/welcome/edit"]'); settle(pg)
        edit = pg.evaluate("""() => ({goal: (document.querySelector('[data-goal][aria-checked=true]') || {}).dataset, level: (document.querySelector('[data-level][aria-checked=true]') || {}).textContent,
          exam: (document.querySelector('[data-exam][aria-checked=true]') || {}).textContent, tabs: getComputedStyle(document.querySelector('.tabs')).display})""")
        pg.click('[data-level="B2"]'); pg.click('[data-min="20"]'); pg.click('#wgGo')
        pg.wait_for_function("() => location.hash === '#/me'", timeout=6000); settle(pg)
        p2 = pg.evaluate("fetch('/api/next/home').then(r => r.json()).then(h => h.profile)")
        check(dev, '我的 opens the same page with what was chosen (tabs shown); a level chosen there counts as the learner choice',
              edit['level'] and edit['level'].startswith('B1') and edit['exam'] == '六级' and edit['tabs'] != 'none'
              and (p2['level'], p2['level_source'], p2['minutes'], p2['exam']) == ('B2', 'self', 20, 'cet6'), (edit, p2))
        check(dev, 'no script errors (account)', not errs, errs[:3])
        ctx.close()
        # no word plan yet: 今日's first step asks for a book (not ticked); with an exam set, 背词计划 opens with its book chosen
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['fresh2']['token'], 'url': BASE}])
        ctx.add_init_script(NO_INTRO)
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
        pg.click('[data-goal="daily"]'); pg.click('#wgGo'); pg.wait_for_function("() => location.hash === '#/'", timeout=6000); settle(pg)
        step = pg.evaluate("(a => a && [a.querySelector('.t').textContent, a.getAttribute('href'), a.classList.contains('done')])(document.querySelector('.today-plan .tv-step'))")
        pg.screenshot(path=str(OUT / 'start-choose-book.png'))
        csrf = CFG['learners']['fresh2']['csrf']
        pg.evaluate("t => fetch('/api/next/exam/goal', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': t}, body: JSON.stringify({exam: 'cet4', date: ''})})", csrf)
        go(pg, '#/vocab/plan'); pg.wait_for_timeout(300)
        chosen = pg.evaluate("[document.getElementById('bookNow').textContent, [...document.querySelectorAll('#goal [aria-pressed=true]')].map(x => x.textContent)]")
        check(dev, 'no word plan: 今日 starts with 选一本词书 (not ticked, to 背词计划), which opens with the exam\'s book chosen',
              step == ['选一本词书', '#/vocab/plan', False] and '《四级词汇》' in chosen[0] and chosen[1] == ['四级'], (step, chosen))
        check(dev, 'no script errors (no word plan)', not errs, errs[:3])
        ctx.close()
        # reduced motion: no rising bars, the mark only fades
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_init_script("document.addEventListener('DOMContentLoaded', () => { const i = document.querySelector('.sp-mark i'); window.__spAnim = i ? getComputedStyle(i).animationName : 'gone'; })")
        pg = ctx.new_page(); pg.goto(BASE + '/', wait_until='domcontentloaded')
        anim = pg.evaluate('window.__spAnim')
        pg.wait_for_selector('#splash', state='detached', timeout=5000)
        check(dev, 'reduced motion: the bars do not move and the mark leaves once the page is drawn', anim == 'none', anim)
        ctx.close()
    finally:
        browser.close()


# ---- 全英文界面 (docs/english-ui.md; 语流 E1): the pages of the daily path in English, page by page: no script error, no
# Chinese left that is not meant to stay (LEAK_JS: data-zh, translate="no", the name 语流 Flow and the AI marks, which
# carry both languages, Chinese first), one phone screen where the Chinese one is; the account's choice followed on
# another device, and the line that undoes a switch. EN_DONE lists the pages whose English is done: those must have no
# Chinese left; the rest print what is left (全英文界面 第 1 段 adds them one by one). An iPhone SE, light and dark.
LEAK_JS = r"""() => {
  const HAN = /[㐀-鿿豈-﫿]/, out = new Set();
  const KEEP = /语流|AI 生成(?= · AI-generated)|AI 朗读(?= · AI voice)|读音由 AI 合成(?= · AI voice)|朗读由 AI 合成(?= · AI voice)|录音由 AI 合成(?= · AI voice)|AI 合成(?= · AI voice)/g;
  const left = v => HAN.test(v.replace(KEEP, ''));
  const skip = el => !el || !!el.closest('[data-zh],[translate="no"],script,style,noscript,template,[hidden],[aria-hidden="true"]');
  const seen = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) {
    const el = n.parentElement, v = n.nodeValue.replace(/\s+/g, ' ').trim();
    if (!left(v) || skip(el) || !seen(el) || (el.closest('details:not([open])') && !el.closest('summary'))) continue;
    out.add(v);
  }
  document.querySelectorAll('[aria-label],[placeholder],[title],[alt]').forEach(el => {
    if (skip(el)) return;
    ['aria-label', 'placeholder', 'title', 'alt'].forEach(a => { const v = el.getAttribute(a); if (v && left(v)) out.add('@' + a + ': ' + v); });
  });
  return [...out];
}"""
EN_PAGES = ['#/', f'#/m/{PID}/listen', f'#/m/{PID}/read', f'#/m/{PID}/check', f'#/m/{PID}/output', f'#/m/{PID}/output/retell',
            f'#/m/{PID}/output/dialog', f'#/m/{PID}/output/translate', f'#/m/{PID}/output/essay', '#/library', '#/cards', '#/vocab/plan',
            '#/vocab/test', '#/review', '#/me', '#/me/habits', '#/practice', '#/today/edit', '#/growth', '#/report', '#/feedback',
            '#/exam', '#/exam/cet6', '#/exam/cet4/banked', '#/exam/ielts/headings', '#/exam/cet4/reading',
            '#/radar', '#/radar/goals', '#/radar/test', '#/radar/test/reading', '#/radar/test/listening', '#/radar/test/speaking', '#/radar/test/writing',
            # the speaking pages and 发音入门
            '#/sounds', '#/sounds/th-s', '#/speak', '#/speak/cafe-order', '#/speak/ielts', '#/speak/ielts/p1-mornings', '#/speak/ielts/p2-skill',
            '#/graph', '#/graph/voice-basic', '#/graph/tense-past', '#/placement', '#/mix', '#/mix/pair/tense-past,tense-perfect', '#/cards/mistake',
            '#/import', '#/easy', '#/words/confuse', '#/words/confuse/borrow-lend,make-do']
EN_DONE = set(EN_PAGES)
EN_ONCE = "try { if (!sessionStorage.getItem('en-set')) { sessionStorage.setItem('en-set', '1'); localStorage.setItem('flow-lang', JSON.stringify('en')); } } catch (e) {}"


def english_progress_walk(browser, dev):
    """全英文界面, the progress pages: 我的进步 and its months, 周报 and its picture, 这周进步, 问题反馈, 班级 (a student and a
    teacher) and 新手引导, each state on an iPhone SE: no Chinese left but what is meant to stay, no sideways scroll."""
    errs = []

    def open_(who, wait_h='#/', h=667):
        ctx = browser.new_context(viewport={'width': 375, 'height': h}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True, reduced_motion='reduce',
                                  service_workers='block')
        if who:
            me = CFG['learners'][who]
            ctx.add_cookies([{'name': 'flow_session', 'value': me['token'], 'url': BASE}])
            ctx.request.post(BASE + '/api/next/lang', data={'lang': 'en'}, headers={'X-CSRF-Token': me['csrf']})
        ctx.add_init_script(EN_ONCE)
        pg = ctx.new_page()
        pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/' + wait_h, wait_until='load')
        return ctx, pg

    def close(ctx, who):  # other groups read these accounts in Chinese
        me = CFG['learners'][who]
        ctx.request.post(BASE + '/api/next/lang', data={'lang': 'zh'}, headers={'X-CSRF-Token': me['csrf']})
        ctx.close()

    def state(pg, name, keep=()):  # keep: Chinese this walk expects (a typed class name, a text with a Chinese title only)
        pg.wait_for_timeout(250)
        left = pg.evaluate(LEAK_JS)
        for k in keep:
            left = [x.replace(k, '') for x in left]
        left = [x for x in left if re.search('[㐀-鿿]', x)]
        wide = pg.evaluate("Math.max(document.scrollingElement.scrollWidth - innerWidth, (c => c && c.offsetParent ? c.scrollWidth - c.clientWidth : 0)(document.getElementById('sheetCard')))")
        pg.screenshot(path=str(OUT / f'english-progress-{name}.png'), full_page=True)
        check(dev, f'{name} in English: no Chinese left, no sideways scroll', not left and wide <= 1, [wide] + left[:8])

    who = 'english-progress'
    ctx, pg = open_(who); settle(pg)
    go(pg, '#/growth'); pg.click('.grow-mon a'); pg.wait_for_selector('.grow-top a.link'); settle(pg); state(pg, 'growth-last-month')
    if pg.query_selector('.grow-all summary'):
        pg.click('.grow-all summary'); state(pg, 'growth-milestones')
    go(pg, '#/report'); state(pg, 'report')
    pg.click('#share'); pg.wait_for_selector('#shareImg[src^="data:"]'); state(pg, 'report-share')
    (OUT / 'english-progress-share-picture.png').write_bytes(base64.b64decode(pg.get_attribute('#shareImg', 'src').split(',')[1]))
    pg.click('#sheetCard [data-close]'); go(pg, '#/')
    pg.click('#weekCard'); pg.wait_for_selector('.wk-sheet')
    # a seeded text with a Chinese title only (nothing to show in English): on Today behind the sheet, and marked in it
    untitled = ['校园里的第一次学习小组']
    marked = pg.evaluate("[...document.querySelectorAll('.wk-list a')].filter(a => /[\\u3400-\\u9fff]/.test(a.textContent) && !a.hasAttribute('data-zh')).map(a => a.textContent)")
    check(dev, 'week-sheet in English: a Chinese-only text title is marked to stay Chinese', not marked, marked)
    state(pg, 'week-sheet', untitled)
    pg.click('#wkGoal'); pg.wait_for_timeout(400); state(pg, 'week-goal', untitled)
    pg.keyboard.press('Escape'); go(pg, '#/weekly-off/not-a-real-link-0123456789'); state(pg, 'weekly-off')
    pg.click('#offGo'); pg.wait_for_timeout(500); state(pg, 'weekly-off-bad')
    go(pg, '#/feedback'); pg.click('#fbSend'); state(pg, 'feedback-too-short')
    pg.set_input_files('#fbFile', files=[{'name': 'x.png', 'mimeType': 'image/png', 'buffer': b'broken'}]); pg.wait_for_timeout(500); state(pg, 'feedback-bad-picture')
    pg.set_input_files('#fbFile', files=[{'name': 'a.png', 'mimeType': 'image/png', 'buffer': pg.screenshot()}]); pg.wait_for_selector('.fb-shot img'); state(pg, 'feedback-picture')
    pg.fill('#fbText', 'The button moved to the middle of the screen.'); pg.click('#fbSend'); pg.wait_for_selector('.fb-done'); state(pg, 'feedback-sent')
    close(ctx, who)
    # 班级: joining (what the learner agrees to stays Chinese, English under it) and leaving; the class name is as typed
    cls = '大学英语（2）班'
    ctx, pg = open_(who, '#/invite/' + CFG['class']['code']); pg.wait_for_selector('#clsJoin', timeout=10000); state(pg, 'class-join', [cls])
    consent = pg.evaluate("[...document.querySelectorAll('#sheetCard .cls-terms li')].map(li => [!!li.querySelector('[data-zh]'), !!li.querySelector('[lang=en]')])")
    check(dev, 'joining a class: what the teacher sees stays in Chinese, English under each line', len(consent) == 4 and all(z and e for z, e in consent), consent)
    pg.click('#clsJoin'); pg.wait_for_selector('#sheetCard', state='hidden'); settle(pg); pg.wait_for_selector('#meClass'); state(pg, 'class-joined', [cls])
    pg.click('#meClass'); pg.wait_for_selector('#clsOut'); state(pg, 'class-member', [cls])
    pg.click('#clsOut'); pg.wait_for_selector('#clsOutYes'); state(pg, 'class-leave', [cls])
    pg.click('#clsOutYes'); pg.wait_for_selector('#sheetCard', state='hidden'); state(pg, 'class-left', [cls])
    close(ctx, who)
    ctx, pg = open_('teacher'); settle(pg)
    go(pg, '#/class/%d' % CFG['class']['id']); pg.wait_for_selector('.cls-weeks'); state(pg, 'class-teacher', [cls])
    asked = []

    def dialog(d):
        asked.append(d.message); d.dismiss()
    pg.on('dialog', dialog)
    pg.click('#clsRename'); pg.click('#clsQr'); pg.wait_for_timeout(300); state(pg, 'class-teacher-qr', [cls])
    check(dev, 'renaming a class asks in English', asked[:1] == ['New class name (2–30 characters)'], asked)
    go(pg, '#/teach'); pg.wait_for_selector('.cls-row'); state(pg, 'teach-home', [cls])
    close(ctx, 'teacher')
    ctx, pg = open_(None, '#/teacher/' + 'x' * 43); pg.wait_for_selector('#view .card'); pg.wait_for_timeout(600); state(pg, 'teacher-bad-link')
    ctx.close()
    # 新手引导: a guest's first opening, every step and the ring after it, each fitting a small phone with Safari's bars
    ctx, pg = open_(None, '', 553)
    pg.wait_for_selector('.intro.in', timeout=8000)
    seen = []
    for k in range(16):
        pg.wait_for_timeout(450)
        if not pg.query_selector('.intro'):
            break
        over = pg.evaluate("(() => { const p = document.querySelector('.intro-step.cur'); return p.scrollHeight - p.clientHeight; })()")
        pg.screenshot(path=str(OUT / f'english-progress-intro-{k:02d}.png'))
        seen.append((pg.evaluate(LEAK_JS), over))
        if pg.query_selector('.intro-step.cur [data-ig]'):
            pg.click('.intro-step.cur [data-ig="work"]')
        if pg.query_selector('.intro [data-intro="places"]'):  # 都设好了: the places play only when asked for (0023)
            pg.click('.intro [data-intro="places"]'); pg.wait_for_timeout(350)
            continue
        pg.click(INTRO_NEXT); pg.wait_for_timeout(350)
    pg.wait_for_selector('.coach.in', timeout=8000); pg.wait_for_timeout(300)
    pg.screenshot(path=str(OUT / 'english-progress-intro-ring.png'))
    seen.append((pg.evaluate(LEAK_JS), 0))
    check(dev, '新手引导 in English: every step and the ring after it, no Chinese left', len(seen) >= 10 and not any(x for x, _ in seen), [x for x, _ in seen if x][:4])
    check(dev, '新手引导 in English, 375×553: no step needs scrolling', all(o <= 0 for _, o in seen), [o for _, o in seen])
    ctx.close()
    english_progress_more(open_, close, state)
    check(dev, 'the progress pages in English: no script errors', not errs, errs[:3])


def english_progress_more(open_, close, state):
    """english_progress_walk, the states its first learners do not reach by themselves: the report's before / after and
    waiting blocks (filled into the server's answer here), the card from a text, the weekly mail's link, a new teacher,
    joining under 14, signed out, more of 新手引导, and 320 px."""
    dev = 'english'
    who = 'english-progress'
    cls = '大学英语（2）班'
    ctx, pg = open_(who); settle(pg)
    graph = ctx.request.get(BASE + '/api/next/graph').json()
    names = sorted({x for t in graph['topics'] for x in re.findall(r"'title': '([^']+)'", repr(t))}, key=len, reverse=True)
    node, title = 'n', names[0]  # a real grammar point name, as the server would send it
    fix = {'sentence': 'I go to school yesterday.', 'from': 'go', 'to': 'went'}
    progress = [{'pair': {'node': node, 'title': title, 'before': {**fix, 'kind': 'translate', 'label': '翻译', 'date': 'Nov 20'},
                          'after': {'sentence': 'She went home early.', 'kind': 'rewrite', 'label': '仿写', 'date': 'Nov 28', 'assisted': 1}},
                 'waiting': None, 'recurring': [{'node': node, 'title': title, 'outputs': 3, 'days': 2}]},
                {'pair': None, 'recurring': [], 'waiting': {**fix, 'node': node, 'title': title, 'date': 'Nov 20', 'kind': 'translate', 'label': '翻译', 'pack': PID}}]
    turn = [0]

    def report(route):
        r = route.fetch()
        d = r.json()
        d.update(progress=progress[turn[0]], relisten={'count': 1 + 2 * turn[0], 'label': '几乎都懂', 'avg': 3},
                 focus='翻译是现在最弱的一项，接下来几天多练这一项。')
        d['skills'] = [s for s in d['skills'] if s['id'] != 'translation'] + [{'id': 'translation', 'label': '翻译', 'now': 0.5, 'before': 0.8, 'count': 1}]
        route.fulfill(response=r, json=d)
    pg.route('**/api/next/report', report)
    for k in (0, 1):
        turn[0] = k
        if k:  # the page keeps an answer for two minutes: loaded afresh
            pg.reload(); settle(pg)
        else:
            go(pg, '#/report')
        pg.wait_for_selector('#wpTry' if k else '.rep-page .wp-s b'); state(pg, f'report-pair-{k}')
        text = pg.text_content('.rep-page')
        check(dev, 'the report in English calls the 翻译 skill "Translation"', 'Translation is your weakest' in text and not re.search(r'Translate(?![a-z])', text), text[:300])
    pg.click('#share'); pg.wait_for_selector('#shareImg[src^="data:"]')
    (OUT / 'english-progress-share-translation.png').write_bytes(base64.b64decode(pg.get_attribute('#shareImg', 'src').split(',')[1]))
    pg.click('#sheetCard [data-close]'); pg.click('#wpTry'); pg.wait_for_selector('.try-node')
    hint = pg.text_content('.try-node')
    check(dev, '现在用它写一句: the hint over 仿写 is in English', hint.startswith('Try to use “'), hint)
    pg.unroute('**/api/next/report')
    go(pg, f'#/m/{PID}/check'); answer_all(pg); pg.wait_for_selector('#shareX'); pg.click('#shareX'); pg.wait_for_selector('#shareImg[src^="data:"]')
    state(pg, 'share-line')
    (OUT / 'english-progress-share-line.png').write_bytes(base64.b64decode(pg.get_attribute('#shareImg', 'src').split(',')[1]))
    pg.click('#sheetCard [data-close]')
    go(pg, '#/weekly-off/' + CFG['weekly_off']); pg.click('#offGo'); pg.wait_for_selector('#offUndo'); state(pg, 'weekly-off-done')
    pg.click('#offUndo'); pg.wait_for_selector('#offGo'); state(pg, 'weekly-off-undone')
    go(pg, '#/me'); pg.click('#meRemind'); pg.wait_for_selector('#rmMail'); pg.click('#rmMail'); pg.wait_for_selector('#wmBind'); state(pg, 'weekly-mail-sheet', [cls])
    pg.keyboard.press('Escape'); pg.wait_for_selector('#sheetCard', state='hidden')
    go(pg, '#/teacher/' + CFG['teacher_link']); pg.wait_for_selector('#tOut'); state(pg, 'teacher-link-student')
    pg.set_viewport_size({'width': 320, 'height': 568})
    for hash_, name in (('#/growth', 'growth'), ('#/report', 'report'), ('#/feedback', 'feedback')):
        go(pg, hash_); state(pg, name + '-320')
    go(pg, '#/'); pg.click('#weekCard'); pg.wait_for_selector('.wk-sheet'); state(pg, 'week-sheet-320', ['校园里的第一次学习小组'])
    close(ctx, who)
    # a new 老师账号: its three tour cards, the empty home, a first class that has no numbers yet
    ctx, pg = open_('english-teacher', '#/teach'); settle(pg)
    pg.on('dialog', lambda d: d.dismiss())
    for k in range(3):
        pg.wait_for_selector('.tour-tip [data-tour=next]', timeout=8000); state(pg, f'teacher-tour-{k}')
        pg.click('.tour-tip [data-tour=next]'); pg.wait_for_timeout(200)
    state(pg, 'teach-empty')
    pg.click('#tNew [type=submit]'); state(pg, 'teach-name-short')
    pg.fill('#tNew input', '走查班'); pg.click('#tNew [type=submit]'); pg.wait_for_selector('#clsCopy'); state(pg, 'class-new', ['走查班'])
    code = pg.text_content('.cls-code').strip()
    pg.click('#clsCopy'); pg.wait_for_timeout(300); state(pg, 'class-copied', ['走查班'])
    go(pg, '#/invite/' + code); pg.wait_for_selector('#clsFound .cls-found'); state(pg, 'class-own-code', ['走查班'])
    close(ctx, 'english-teacher')
    # joining under 14 with no agreement yet: a wrong code, none, then the age question (Chinese, as everything agreed to)
    ctx, pg = open_('english-young', '#/invite/ZZZZZZ'); pg.wait_for_selector('#sheetCard #clsF'); pg.wait_for_timeout(600); state(pg, 'class-wrong-code')
    pg.fill('#clsF input[name=code]', ''); pg.click('#clsF [type=submit]'); pg.wait_for_timeout(300); state(pg, 'class-no-code')
    pg.fill('#clsF input[name=code]', CFG['class']['code']); pg.click('#clsF [type=submit]'); pg.wait_for_selector('#clsJoin')
    pg.click('#clsJoin'); pg.wait_for_timeout(300); state(pg, 'class-under-14', [cls])
    zh = pg.evaluate("[!!document.querySelector('#clsFound .agefs').closest('[data-zh]'), document.getElementById('clsErr').hasAttribute('data-zh'), document.getElementById('clsErr').textContent]")
    check(dev, 'joining under 14: the age question, the tick and its error stay Chinese as a whole', zh[0] and zh[1] and '同意' in zh[2], zh)
    close(ctx, 'english-young')
    # signed out
    ctx, pg = open_(None, '#/feedback'); ctx.add_init_script(NO_INTRO); pg.reload(); pg.wait_for_selector('#fbContact'); settle(pg); state(pg, 'out-feedback')
    pg.fill('#fbText', 'The page did not load.'); pg.click('#fbSend'); pg.wait_for_selector('.fb-done'); state(pg, 'out-feedback-sent')
    for hash_, name, sel in (('#/growth', 'out-growth', '#sheetCard'), ('#/report', 'out-report', '#sheetCard'), ('#/teach', 'out-teach', '#lg'),
                             (f"#/class/{CFG['class']['id']}", 'out-class', '#lg')):
        pg.evaluate("h => { location.hash = h; }", hash_); pg.wait_for_selector(sel, timeout=8000); pg.wait_for_timeout(400); state(pg, name)
        pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
    pg.evaluate("h => { location.hash = h; }", '#/teacher/' + CFG['teacher_link']); pg.wait_for_selector('#sheetCard', timeout=8000); pg.keyboard.press('Escape')
    pg.wait_for_selector('#sheetCard', state='hidden'); state(pg, 'out-teacher-link')
    ctx.close()
    # 新手引导's other states: an exam among the goals, a fourth goal refused, the second ring on 听
    ctx, pg = open_(None, '', 553)
    pg.wait_for_selector('.intro.in', timeout=8000); pg.click(INTRO_NEXT); pg.wait_for_selector('.intro-step.cur [data-ig="exam"]'); pg.wait_for_timeout(400)
    pg.click('.intro-step.cur [data-ig="exam"]'); pg.wait_for_timeout(300); state(pg, 'intro-exam')
    for g in ('work', 'daily', 'abroad'):
        pg.click(f'.intro-step.cur [data-ig="{g}"]')
    pg.wait_for_timeout(200); state(pg, 'intro-too-many')
    pg.click('.intro-step.cur [data-ie="cet4"]')
    for _ in range(16):
        if not pg.query_selector('.intro'):
            break
        pg.click(INTRO_NEXT); pg.wait_for_timeout(700)
    pg.wait_for_selector('.coach.in', timeout=8000); pg.click('#view .go-next'); pg.wait_for_selector('.coach.in b:text("Listen first")', timeout=8000)
    pg.wait_for_timeout(300); state(pg, 'intro-ring-listen')
    ctx.close()

def english_progress_run(pw):
    """english_progress_walk on a browser of its own (called with the 'tour' group)."""
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv, args=['--mute-audio'])
    try:
        english_progress_walk(browser, 'english')
    finally:
        browser.close()


def english_exam_walk(pw):
    """备考, 考试冲刺 and 能力雷达 in English (42-exam.js 42-sprint.js 48-radar.js), state by state on an iPhone SE: my exam's page
    in every word-pace state (the answer of /api/next/exam changed on the way), one set of each kind of question type
    handed in, a practice paper, my exam's sheet and the word plan's date line, the four skill tests through their
    results (Chrome's fake microphone for 口语), and signed out."""
    dev = 'english'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv,
                                 args=['--mute-audio', '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'])

    def context(who):
        ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN',
                                  bypass_csp=True, reduced_motion='reduce', service_workers='block')
        ctx.add_init_script(EN_ONCE)
        ctx.add_init_script("try { localStorage.setItem('flow-mic-explained', '1'); } catch (e) {}")
        if who:
            ctx.grant_permissions(['microphone'], origin=BASE)
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][who]['token'], 'url': BASE}])
        else:
            ctx.add_init_script(NO_INTRO)
        pg = ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + '/', wait_until='load'); settle(pg)
        return ctx, pg, errs

    def state(pg, name, also=True, shot=True):
        pg.wait_for_timeout(150)
        left = pg.evaluate(LEAK_JS)
        toast = pg.evaluate("(document.querySelector('.toast.show') || {}).textContent || ''")
        if re.search('[\u3400-\u9fff]', toast):
            left.append('toast: ' + toast)
        wide = pg.evaluate('document.scrollingElement.scrollWidth - innerWidth')
        if shot:
            pg.screenshot(path=str(OUT / f'english-exam-{name}.png'), full_page=True)
        check(dev, f'exam walk, {name}: English, nothing wider than the screen', also and not left and wide <= 1, (also, left[:8], wide))

    def said(pg, sel):
        return pg.evaluate('s => (document.querySelector(s) || {}).textContent || ""', sel)

    try:
        ctx, pg, errs = context('english-exam')
        state(pg, 'today', 'CET-4' in said(pg, '.sprint-line') and 'left' in said(pg, '.sprint-line'))
        # my exam's page, then each state of the countdown word plan (the page's own words for it)
        go(pg, '#/exam'); pg.wait_for_selector('.sp-pace')
        pg.click('.sp-others summary')
        state(pg, 'mine')
        change = {}

        def paced(route):
            res = route.fetch(); o = res.json()
            if change and o.get('countdown'):
                o['countdown'].update(change['cd'])
                for e in o['exams']:
                    if 'trend' in change:
                        e['trend'] = e['trend'][:change['trend']]
            route.fulfill(response=res, json=o)
        mine = lambda url: url.split('?')[0].endswith('/api/next/exam')
        pg.route(mine, paced)
        base = dict(daily=40, left=3818, size=4500, need=60, suggest=40, suggest_reach=640, reach=600, review_days=1, too_many=False,
                    plan_days=14, week_avg=12, days=19, plan_book_title='进阶词汇')
        cases = [('past', {}, 0), ('today', {'days': 0}, 1), ('done', {}, None), ('no_date', {'date': None, 'days': None}, None),
                 ('no_plan', {'too_many': True}, None), ('other_book', {'too_many': True, 'need': 1909}, None), ('on_time', {}, None),
                 ('behind', {}, None)]
        for status, more, sets in cases:
            change.clear(); change['cd'] = {**base, 'last_new': '2026-12-20', 'finish': '2027-03-07', 'status': status, **more}
            if sets is not None:
                change['trend'] = sets
            pg.reload(wait_until='load'); settle(pg); pg.wait_for_selector('.sp-pace.st-' + status, timeout=8000)  # (reloaded: the page keeps an answer two minutes)
            state(pg, 'pace-' + status, shot=status in ('no_plan', 'on_time'))
        pg.unroute(mine)
        pg.reload(wait_until='load'); settle(pg); pg.wait_for_selector('.sp-pace [data-daily]', timeout=8000)
        pg.click('.sp-pace [data-daily]'); pg.wait_for_selector('.toast.show'); state(pg, 'pace-changed', shot=False)
        # a practice paper of another exam: the list with it open, answered in part, warned, the result with the explanations
        go(pg, '#/exam/cet6'); pg.wait_for_selector('#exStart'); state(pg, 'list-open')
        pg.click('#exStart'); pg.wait_for_selector('#exDone', timeout=10000); state(pg, 'paper')
        pg.evaluate("() => [...document.querySelectorAll('.gq')].filter((q, i) => i % 3).forEach((q, i) => q.querySelectorAll('.ans')[i % 3].click())")
        pg.click('#exDone'); state(pg, 'paper-warned', 'not answered' in said(pg, '#exDone'), shot=False)
        pg.click('#exDone'); pg.wait_for_selector('.exam-score', timeout=10000)
        pg.evaluate("() => document.querySelectorAll('#view details').forEach(d => { d.open = true; })")
        state(pg, 'paper-result', pg.query_selector('.pit [data-zh]') is not None)
        if pg.query_selector('#exAdd'):
            pg.click('#exAdd'); pg.wait_for_function("() => !/[\u3400-\u9fff]/.test(document.getElementById('exAdd').textContent)", timeout=8000)
            state(pg, 'paper-added', shot=False)
        # one set of each kind of question type: as opened, the choosing sheet, warned, the result
        for exam, tid in (('zk', 'cloze'), ('zk', 'dialog'), ('cet4', 'match'), ('ielts', 'headings'), ('ielts', 'tfng'), ('tem4', 'choice'),
                          ('tem8', 'proof'), ('cet4', 'reading')):
            go(pg, f'#/exam/{exam}/{tid}'); pg.wait_for_selector('#xtDone', timeout=8000)
            state(pg, f'type-{exam}-{tid}')
            if pg.query_selector('button.gap'):
                pg.click('button.gap[data-gap="0"]'); pg.wait_for_selector('#sheetCard [data-pick]'); pg.click('#sheetCard [data-pick="0"]')
                pg.wait_for_selector('#sheetCard [data-pick]', state='hidden')
                pg.click('button.gap[data-gap="1"]'); pg.wait_for_selector('#sheetCard [data-pick="0"]')
                state(pg, f'type-{exam}-{tid}-sheet', shot=tid in ('dialog', 'headings'))
                pg.click('#sheetCard [data-close]'); pg.wait_for_selector('#sheetCard [data-pick]', state='hidden')
            pg.evaluate("""() => { const lines = [...document.querySelectorAll('.xt-line')];
                (lines.length ? lines.slice(1).map(l => l.querySelector('.xw')) : [...document.querySelectorAll('.xt-q')].slice(1).map(q => q.querySelector('.ans'))).forEach(b => b.click()); }""")
            pg.click('#xtDone')
            if not pg.query_selector('.xt .pit'):
                state(pg, f'type-{exam}-{tid}-warned', shot=False)
                pg.click('#xtDone')
            pg.wait_for_selector('.xt .pit', timeout=8000)
            pg.evaluate("() => document.querySelectorAll('#view details').forEach(d => { d.open = true; })")
            state(pg, f'type-{exam}-{tid}-result', shot=tid in ('dialog', 'proof', 'reading'))
        # the skill tests through their results, then the radar with them
        go(pg, '#/radar/goals'); pg.click('[data-all="B2"]'); pg.click('#gSave'); pg.wait_for_selector('.toast.show'); state(pg, 'goals-saved', shot=False)
        for kind in ('reading', 'listening'):
            go(pg, '#/radar/test/' + kind); pg.wait_for_selector('#aNext', state='attached')
            state(pg, f'test-{kind}')
            for k in range(3):
                if not pg.query_selector('#aNext'):
                    break
                if kind == 'listening':
                    pg.click('#aPlay'); pg.wait_for_selector('.mini-player:not([hidden])', timeout=8000)
                    state(pg, f'test-listening-playing-{k}', shot=k == 0)
                    pg.click('.mini-player .close'); pg.wait_for_selector('#aQs', state='visible')
                    state(pg, f'test-listening-questions-{k}', shot=k == 0)
                pg.evaluate("() => document.querySelectorAll('.gq').forEach(q => q.querySelector('.ans').click())")
                pg.click('#aNext'); pg.wait_for_timeout(500)
            pg.wait_for_selector('.done-burst', timeout=8000); state(pg, f'test-{kind}-result')
        go(pg, '#/radar/test/writing'); pg.click('#aGo'); pg.wait_for_selector('.toast.show'); state(pg, 'test-writing-short', shot=False)
        pg.fill('#aText', ' '.join(['I write to say that I cannot come to class next week because I must visit my family.'] * 4))
        pg.click('#aGo'); pg.wait_for_selector('.done-burst', timeout=15000); state(pg, 'test-writing-result')
        go(pg, '#/radar/test/speaking'); pg.wait_for_selector('#aMic'); state(pg, 'test-speaking')
        pg.click('#aMic'); pg.wait_for_timeout(1800); state(pg, 'test-speaking-recording', shot=False)
        pg.click('#aMic'); pg.wait_for_selector('.done-burst', timeout=20000); state(pg, 'test-speaking-result')
        go(pg, '#/radar'); pg.wait_for_selector('.rdr'); pg.click('#abFold summary'); pg.wait_for_selector('#abSlot .ab', timeout=8000)
        state(pg, 'radar-tested')
        go(pg, '#/radar/test'); state(pg, 'tests-after')
        # the radar and the list of tests as they are weeks later (the answer changed on the way): due again, nothing measured
        radar = lambda url: url.split('?')[0].endswith('/api/next/radar')
        for name, one in (('due', {'assessed': time.time() - 40 * 86400, 'due': True, 'confidence': 'medium', 'score': 50, 'level': 'B1'}),
                          ('fresh', {'assessed': time.time(), 'due': False, 'confidence': 'high', 'score': 100, 'level': 'B2'}),
                          ('none', {'assessed': None, 'due': True, 'confidence': None, 'score': None, 'level': None, 'prev_score': None})):
            def aged(route):
                res = route.fetch(); o = res.json()
                for d in o['dims']:
                    d.update(one)
                o['due'] = [d['id'] for d in o['dims'] if d['due']]
                if name == 'none':
                    o.update(gap=None, before=None, history=[], goals_chosen=False)
                route.fulfill(response=res, json=o)
            pg.route(radar, aged)
            for h in ('#/radar', '#/radar/test'):
                pg.goto(BASE + '/' + h, wait_until='load'); pg.reload(wait_until='load'); settle(pg)
                state(pg, f"radar-{name}{'-tests' if h.endswith('test') else ''}", shot=name == 'due')
            pg.unroute(radar)
        # a listening test whose text has no recording (read sentence by sentence), and a test with no text to give
        test = lambda url: url.split('?')[0].endswith('/api/next/assess/test')

        def silent(route):
            res = route.fetch(); o = res.json()
            for x in o['passages']:
                x['audio']['voices'] = []
            route.fulfill(response=res, json=o)
        pg.route(test, silent)
        pg.goto(BASE + '/#/radar/test/listening', wait_until='load'); pg.reload(wait_until='load'); settle(pg)
        pg.click('#aPlay'); pg.wait_for_timeout(1500); state(pg, 'test-listening-no-recording', shot=False)
        pg.unroute(test)
        pg.route(test, lambda route: route.fulfill(json={'kind': 'reading', 'passages': [], 'minutes': 6}))
        pg.goto(BASE + '/#/radar/test/reading', wait_until='load'); pg.reload(wait_until='load'); settle(pg)
        state(pg, 'test-empty', pg.query_selector('#view .empty') is not None, shot=False)
        pg.unroute(test)
        # my exam's sheet (from 我的), the word plan's date line, and no exam chosen
        go(pg, '#/me'); state(pg, 'me', 'CET-4' in said(pg, '#meExamV'), shot=False)
        pg.click('#meExam'); pg.wait_for_selector('#egSave'); state(pg, 'sheet')
        pg.click('#sheetCard [data-close]'); pg.wait_for_selector('#egSave', state='hidden')
        go(pg, '#/vocab/plan'); pg.wait_for_selector('#bookRow')
        pg.evaluate("() => { const b = document.getElementById('bookRow'); if (b.getAttribute('aria-expanded') !== 'true') b.click(); }")  # the exams are in 词书's layer
        pg.wait_for_selector('#pxDate')
        for name, days in (('far', 300), ('near', 30), ('close', 5), ('today', 0), ('past', -4), ('none', None)):
            pg.evaluate("""d => { const e = document.getElementById('pxDate'); e.value = d == null ? '' : new Date(Date.now() + 8 * 36e5 + d * 864e5).toISOString().slice(0, 10);
                e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); }""", days)
            state(pg, 'plan-' + name, shot=name == 'close')
        go(pg, '#/me'); pg.click('#meExam'); pg.wait_for_selector('#egSave'); pg.click('#sheetCard [data-exam=""]'); pg.click('#egSave')
        pg.wait_for_selector('.toast.show'); state(pg, 'no-exam-saved', shot=False)
        go(pg, '#/exam'); pg.wait_for_selector('#exInvite'); state(pg, 'no-exam')
        # from the list: another exam's word book taken, then that exam set as mine
        go(pg, '#/exam/cet6'); pg.wait_for_selector('#exBook'); pg.click('#exBook')
        pg.wait_for_selector('.toast.show'); state(pg, 'list-book-changed', 'new words a day' in said(pg, '.toast.show'), shot=False)
        pg.wait_for_selector('#exGoal'); pg.click('#exGoal'); pg.wait_for_selector('.sp-pace'); state(pg, 'list-goal-set', shot=False)
        check(dev, 'exam walk: no script errors', not errs, errs[:3])
        ctx.close()
        ctx, pg, errs = context(None)
        for h in ('#/exam', '#/exam/cet4'):
            go(pg, h); state(pg, 'out' + h[1:].replace('/', '-'), shot=h == '#/exam/cet4')
        for h in ('#/radar', '#/radar/goals', '#/radar/test', '#/radar/test/reading', '#/radar/test/speaking'):
            pg.goto(BASE + '/' + h, wait_until='load'); pg.wait_for_selector('#sheetCard', state='visible', timeout=8000)  # the sign-in sheet says why
            state(pg, 'out' + h[1:].replace('/', '-'), shot=h == '#/radar')
        go(pg, '#/exam/cet4/banked'); pg.click('#xtDone'); pg.click('#xtDone'); pg.wait_for_selector('.xt .pit'); state(pg, 'out-type-result', shot=False)
        go(pg, '#/exam/cet4'); pg.click('#exStart'); pg.wait_for_selector('#exDone', timeout=10000); pg.click('#exDone'); pg.click('#exDone')
        pg.wait_for_selector('.exam-score'); state(pg, 'out-paper-result', shot=False)
        check(dev, 'exam walk, signed out: no script errors', not errs, errs[:3])
        ctx.close()
    finally:
        browser.close()


def english_speak_walk(pw, dev):
    """全英文界面, the speaking pages in use: round 2 and swapped roles, a scene to its summary, 雅思 Part 1 and 2 to their
    estimates, 听辨练习 and a spoken word, the errors, signed out. A fake microphone; muted."""
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv,
                                 args=['--mute-audio', '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'])
    errs = []

    def open_page(learner):
        ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True,
                                  reduced_motion='reduce', permissions=['microphone'])
        if learner:
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][learner]['token'], 'url': BASE}])
        ctx.add_init_script(EN_ONCE)
        pg = ctx.new_page()
        pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        return ctx, pg

    def state(pg, name):
        pg.wait_for_timeout(300)
        left = pg.evaluate(LEAK_JS)
        wide = pg.evaluate("document.scrollingElement.scrollWidth - innerWidth")
        pg.screenshot(path=str(OUT / f"english-speak-{re.sub('[^a-z0-9]+', '-', name.lower()).strip('-')}.png"), full_page=True)
        check(dev, f'speaking, {name}: no Chinese left, no sideways scrolling', not left and wide <= 1, (left[:8], wide))

    def answer(res):  # a route's handler (one argument: Playwright hands a second one the request)
        return lambda r: r.fulfill(json={'result': res})

    def talk(pg, name):
        pg.click('#dlgStart'); pg.wait_for_selector('.msg.ai', timeout=15000)
        pg.fill('#dlgText', 'Small'); pg.click('#dlgSend'); pg.wait_for_selector('.msg.me', timeout=15000)
        pg.wait_for_selector('#dlgSend:not([disabled])'); state(pg, f'{name} under way')
        pg.click('#dlgEnd'); pg.wait_for_selector('#dlgOut .result', timeout=15000); state(pg, f'{name}, the summary')

    try:
        ctx, pg = open_page('english-speak')
        pg.goto(BASE + '/#/speak', wait_until='load'); settle(pg); state(pg, 'the route after some rounds')
        go(pg, '#/speak/cafe-order'); state(pg, 'round 2')
        talk(pg, 'round 2')
        go(pg, '#/speak/ask-way'); state(pg, 'swapped roles')
        pg.route('**/api/next/dialog', lambda r: r.fulfill(status=400, json={'error': 'The conversation is too long. End this round first'}))
        pg.click('#dlgStart'); pg.wait_for_selector('#toast.show'); state(pg, 'a scene that does not start')
        pg.unroute('**/api/next/dialog')
        go(pg, '#/speak/nothing'); state(pg, 'no such scene')
        go(pg, '#/speak/ielts'); state(pg, 'the IELTS list after a score')
        go(pg, '#/speak/ielts/p1-mornings'); pg.click('#ieStart'); pg.wait_for_selector('.msg.ai')
        pg.click('#ieEnd'); pg.wait_for_selector('#toast.show'); state(pg, 'IELTS Part 1, ending too early')
        for n in range(1, 5):
            pg.wait_for_selector('#ieSend:not([disabled])')
            pg.fill('#ieText', 'I usually make coffee first, because it wakes me up.'); pg.click('#ieSend')
            pg.wait_for_function("document.querySelectorAll('.msg.me').length >= %d && !document.querySelector('.dlg-wait .spin')" % n, timeout=15000)
        pg.wait_for_selector('.ielts-fb', timeout=15000)
        pg.evaluate("document.querySelectorAll('#view details').forEach(d => { d.open = true; })"); state(pg, 'IELTS Part 1 feedback')
        go(pg, '#/speak/ielts/p2-skill'); pg.click('#p2Start'); pg.wait_for_selector('#micGo'); state(pg, 'the microphone sheet')
        pg.click('#micGo'); pg.wait_for_selector('#p2Notes', timeout=10000); state(pg, 'IELTS Part 2 preparing')
        pg.click('#p2Go'); pg.wait_for_selector('#p2Done'); state(pg, 'IELTS Part 2 recording')
        pg.wait_for_timeout(6000); pg.click('#p2Done'); pg.wait_for_selector('.ielts-fb', timeout=20000); state(pg, 'IELTS Part 2 feedback')
        go(pg, '#/speak/ielts/p2-place'); pg.click('#p2Type'); pg.fill('#p2Txt', 'Too short.'); pg.click('#p2Send')
        pg.wait_for_selector('#toast.show'); state(pg, 'IELTS Part 2 typing too little')
        pg.fill('#p2Txt', 'I like the small park near my home. ' * 4); pg.click('#p2Send')
        pg.wait_for_selector('.ielts-fb', timeout=20000); state(pg, 'IELTS Part 2 typed feedback')
        go(pg, '#/sounds/th-s'); pg.click('#r0-0'); pg.wait_for_timeout(900); pg.click('#r0-0')
        pg.wait_for_selector('#o0-0 .ok-mark, #o0-0 .bad-mark', timeout=15000); state(pg, 'a word said')
        pg.click('#quiz'); pg.wait_for_selector('.review'); state(pg, 'a listening quiz round')
        for n in range(10):
            pg.wait_for_selector('.review [data-k]:not([disabled])'); pg.click('.review [data-k="0"]'); pg.wait_for_timeout(1250)
        pg.wait_for_selector('.done-card'); state(pg, 'the listening quiz result')
        pg.evaluate("window.__random = Math.random; Math.random = () => 0.1")  # the first word of a pair is always the one played
        for k, name in ((0, 'all right'), (1, 'all wrong')):  # then: the words missed, what to listen for
            pg.click('#again')
            for n in range(10):
                pg.wait_for_selector('.review [data-k]:not([disabled])'); pg.click(f'.review [data-k="{k}"]'); pg.wait_for_timeout(1200 if k else 600)
            pg.wait_for_selector('.done-card'); state(pg, f'the listening quiz, {name}')
        pg.evaluate("Math.random = window.__random")
        # a word said wrong: the three lines under the button's toast (a reference, once, twice and filed)
        go(pg, '#/sounds'); go(pg, '#/sounds/th-s')  # the quiz was drawn on the group's own address
        for name, extra in (('a reference', {'tentative': True}), ('once', {}), ('twice', {'confirmed': True}),
                            ('twice, the tip in Chinese', {'confirmed': True, 'tip': '舌尖放在上下齿之间', 'note': '听起来像 sink，不像 think'})):
            res = {'heard': 'sink', 'ok': False, 'note': 'It sounded like sink.', 'tip': 'Put your tongue between your teeth.', 'tentative': False, 'confirmed': False, **extra}
            pg.route('**/api/next/say', answer(res))
            pg.click('#r0-0'); pg.wait_for_timeout(700); pg.click('#r0-0'); pg.wait_for_selector('#toast.show'); state(pg, f'a word said wrong, {name}')
            pg.unroute('**/api/next/say'); pg.evaluate("document.querySelector('#toast').classList.remove('show')")
        # a scene's other turns: a recording that does not go through, slower and harder, a full round, a task not met
        go(pg, '#/speak/cafe-order'); pg.click('#dlgStart'); pg.wait_for_selector('.msg.ai', timeout=15000)
        pg.click('#dlgEnd'); pg.wait_for_selector('#toast.show'); state(pg, 'ending a scene before saying anything')
        held = []
        pg.route('**/api/next/dialog', lambda r: held.append(r))
        pg.click('#dlgMic'); pg.wait_for_timeout(900); pg.click('#dlgMic'); pg.wait_for_selector('.dlg-wait'); pg.wait_for_timeout(1200); state(pg, 'waiting for a reply')
        held.pop().fulfill(status=503, json={'error': 'The AI service is busy. Try again later'})
        pg.wait_for_selector('.dlg-wait button'); state(pg, 'a recording not sent')
        pg.unroute('**/api/next/dialog')
        turn = {'heard': 'Small one.', 'reply': 'Sure. Anything else?', 'correction': {'original': 'Small one', 'better': 'A small one, please', 'why': 'Add an article.'}, 'hint': '', 'say': 'A small one, please.', 'pace': 'easier'}
        for n in range(1, 9):
            res = turn if n % 2 else {**turn, 'correction': None, 'hint': 'Say if it is to go.', 'say': '' if n == 2 else turn['say'], 'pace': 'harder'}
            pg.route('**/api/next/dialog', answer(res))
            pg.fill('#dlgText', 'Small one.'); pg.click('#dlgSend'); pg.wait_for_function("document.querySelectorAll('.msg.me').length >= %d && !document.querySelector('.dlg-wait .spin')" % n)
            pg.unroute('**/api/next/dialog')
            if n in (1, 2, 5, 8):
                pg.wait_for_timeout(2500 if n == 8 else 0); state(pg, f'a scene, line {n}')
        end = {'summary': 'You did well.', 'good': ['A small one, please.'], 'fixes': [{'from': 'Small one', 'to': 'A small one', 'why': 'Article.'}],
               'expressions': [{'text': 'to go', 'meaning': '带走'}], 'score': 0.7, 'challenge': '问店员一个关于菜单的问题', 'challenge_met': False}
        pg.route('**/api/next/dialog', lambda r: r.fulfill(json={'result': end}))
        pg.click('#dlgEnd'); pg.wait_for_selector('#dlgOut .result'); state(pg, 'a full round, the task not met')
        pg.unroute('**/api/next/dialog')
        # the AI not answering: 雅思 Part 1 and Part 2 offer another try; a recording too short; no microphone
        busy = lambda r: r.fulfill(status=503, json={'error': 'The AI service is busy. Try again later'})
        go(pg, '#/speak/ielts/p1-food'); pg.click('#ieStart'); pg.wait_for_selector('.msg.ai')
        pg.fill('#ieText', 'Yes, I cook at home.'); pg.click('#ieSend'); pg.wait_for_selector('.msg.me', timeout=15000); pg.wait_for_selector('#ieSend:not([disabled])')
        pg.route('**/api/next/ielts', lambda r: busy(r) if r.request.method == 'POST' else r.continue_())
        pg.click('#ieEnd'); pg.wait_for_selector('#ieRetry'); state(pg, 'IELTS Part 1, no feedback')
        pg.unroute('**/api/next/ielts')
        go(pg, '#/speak/ielts/p2-object'); pg.click('#p2Start'); pg.wait_for_selector('#p2Notes'); pg.fill('#p2Notes', 'watch')
        pg.click('#p2Go'); pg.wait_for_selector('#p2Done'); state(pg, 'IELTS Part 2 recording with notes')
        pg.click('#p2Done'); pg.wait_for_selector('#p2Re'); state(pg, 'IELTS Part 2, too short')
        pg.click('#p2Re'); pg.wait_for_selector('#p2Type')
        pg.route('**/api/next/ielts', lambda r: busy(r) if r.request.method == 'POST' else r.continue_())
        pg.click('#p2Type'); pg.fill('#p2Txt', 'I like my old watch very much. ' * 4); pg.click('#p2Send'); pg.wait_for_selector('#p2Retry'); state(pg, 'IELTS Part 2, no feedback')
        pg.unroute('**/api/next/ielts')
        go(pg, '#/speak/ielts/p2-place'); pg.evaluate("() => { navigator.mediaDevices.getUserMedia = () => Promise.reject(new Error('no')); }")
        pg.click('#p2Start'); pg.wait_for_selector('#toast.show'); state(pg, 'no microphone access')
        go(pg, '#/speak/ielts/nothing'); state(pg, 'no such IELTS practice')
        # 70-learner.js on other pages: the level suggestion and the ability list
        go(pg, '#/radar'); pg.click('#abFold summary'); pg.wait_for_selector('#ability')
        left = pg.evaluate(LEAK_JS.replace('document.body, NodeFilter', "document.querySelector('#abSlot'), NodeFilter").replace("document.querySelectorAll('[aria-label]", "document.querySelectorAll('#abSlot [aria-label]"))
        check(dev, 'speaking, the ability list: no Chinese left', not left, left[:8])
        # an iPhone SE of 320 px: the speaking pages stay inside it
        pg.set_viewport_size({'width': 320, 'height': 568})
        for h in ('#/speak', '#/speak/ask-way', '#/speak/ielts', '#/speak/ielts/p1-mornings', '#/speak/ielts/p2-skill', '#/sounds', '#/sounds/th-z', '#/sounds/final-voicing'):
            go(pg, h); state(pg, f'320 wide {h}')
        ctx.close()
        ctx, pg = open_page(None)
        pg.goto(BASE + '/#/speak/cafe-order', wait_until='load'); settle(pg)
        pg.click('#dlgStart'); pg.wait_for_timeout(700); state(pg, 'signed out, starting a scene')
        for h, sel in (('#/speak/ielts/p1-mornings', '#ieStart'), ('#/speak/ielts/p2-skill', '#p2Start'), ('#/speak/ielts/p2-skill', '#p2Type')):
            pg.goto(BASE + '/' + h, wait_until='load'); pg.reload(); settle(pg)
            pg.click(sel); pg.wait_for_timeout(700); state(pg, f'signed out, {sel[1:]}')
        pg.goto(BASE + '/#/sounds/v-w', wait_until='load'); pg.reload(); settle(pg); state(pg, 'signed out, a sound group')
        check(dev, 'speaking in English: no script errors', not errs, errs[:3])
        ctx.close()
    finally:
        browser.close()


def english_grammar_walk(browser):
    """The grammar batch's pages in use, in English, on an iPhone SE: the map in both views, all 44 points, a point's
    questions, the level check, mixed rounds, word-pair rounds, easy reading, the mistake log, one's own texts; signed
    out too. What the toasts, the screen reader's line and a confirm() say is checked as well."""
    dev = 'english'
    watch = """document.addEventListener('DOMContentLoaded', () => { window.__said = []; ['toast', 'sr'].forEach(id => { const el = document.getElementById(id);
      if (el) new MutationObserver(() => { if (el.textContent) window.__said.push(el.textContent); }).observe(el, { childList: true, subtree: true, characterData: true }); }); });"""
    wraps = """() => [...document.querySelectorAll('.rnode .t, .nrow .t b, .tile .tl, .gsum span, .easy-stats span, .choice .l, .go-next, .imp .btn, .glegend span')].filter(e => {
      if (!e.offsetParent) return false; const r = document.createRange(); r.selectNodeContents(e);
      return new Set([...r.getClientRects()].map(q => Math.round(q.top / 12))).size > 1 && e.getBoundingClientRect().height > 1.9 * parseFloat(getComputedStyle(e).fontSize); }).map(e => e.textContent.trim())"""
    for who in ('english-grammar', None):
        ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        if who:
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners'][who]['token'], 'url': BASE}])
        else:
            ctx.add_init_script("try { localStorage.setItem('flow-next-guest', JSON.stringify({ level: 'B1', themes: ['work'] })); } catch (e) {}")
        ctx.add_init_script(EN_ONCE)
        ctx.add_init_script(watch)
        pg = ctx.new_page(); errs = []; asked = []; wrapped = set()
        pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.on('dialog', lambda d: (asked.append(d.message), d.dismiss()))
        pg.goto(BASE + '/#/practice', wait_until='load'); settle(pg)
        tag = 'signed in' if who else 'signed out'

        def clean(what, shot=None):
            pg.wait_for_timeout(150)
            left = pg.evaluate(LEAK_JS)
            check(dev, f'{tag}, {what}: no Chinese left in English mode', not left, left[:8])
            wide = pg.evaluate("document.scrollingElement.scrollWidth - innerWidth")
            check(dev, f'{tag}, {what}: no sideways scrolling in English', wide <= 1, wide)
            wrapped.update(pg.evaluate(wraps))
            if shot:
                pg.screenshot(path=str(OUT / f"english-grammar-{'in' if who else 'out'}-{shot}.png"), full_page=True)

        def one_screen(what):
            over = pg.evaluate("document.scrollingElement.scrollHeight - innerHeight")
            check(dev, f'{tag}, {what}: one screen in English (375×667)', over <= 1, over)

        def rounds(what, shot, fits=False):
            settle(pg); pg.wait_for_selector('#mixQ .ans'); clean(f'{what}, a question', shot + '-question')
            if fits:
                one_screen(f'{what}, a question')
            n = 0
            while pg.query_selector('#mixQ .ans:not([disabled])'):
                pg.click('#mixQ .ans >> nth=0'); pg.wait_for_selector('#mixNext')
                if n < 2:
                    clean(f'{what}, an answer', f'{shot}-answer' if not n else None)
                pg.click('#mixNext'); pg.wait_for_timeout(120); n += 1
            pg.wait_for_selector('.mix-done'); settle(pg); clean(f'{what}, the result', shot + '-result')

        # the map: the route with every level open, then all 44 points
        go(pg, '#/graph'); pg.evaluate("document.querySelectorAll('#view details').forEach(d => d.open = true)"); clean('the grammar map, the route', 'map-route')
        pg.click('[data-gv="all"]'); clean('the grammar map, all points', 'map-all')
        pg.click('[data-gv="route"]')
        ids = pg.evaluate("fetch('/api/next/graph').then(r => r.json()).then(g => g.topics.flatMap(t => t.nodes.map(n => n.id)))")
        bad = {}
        for nid in (ids if who else ids[:3]):
            go(pg, '#/graph/' + nid); pg.wait_for_selector('.node-head')
            left = pg.evaluate(LEAK_JS)
            wide = pg.evaluate("document.scrollingElement.scrollWidth - innerWidth")
            if left or wide > 1:
                bad[nid] = (left[:4], wide)
            wrapped.update(pg.evaluate(wraps))
        check(dev, f'{tag}: the grammar points ({len(ids)}): no Chinese left, no sideways scrolling in English', len(ids) == 44 and not bad, (len(ids), list(bad.items())[:5]))
        go(pg, '#/graph/agreement-head'); clean('a point', 'point')
        go(pg, '#/graph/voice-tenses')
        pg.wait_for_selector('.gq[data-kind="guided"]')
        for k in range(4):  # the first try: a hint after a miss, then the right one
            if pg.query_selector('.gq[data-kind="guided"] .ans:not([disabled]):not(.wrong)'):
                pg.click('.gq[data-kind="guided"] .ans:not([disabled]):not(.wrong) >> nth=0'); pg.wait_for_timeout(100); clean('a point, the first try')
        for k in range(pg.eval_on_selector_all('.gq[data-kind="check"]', 'x => x.length')):
            pg.click(f'.gq[data-kind="check"] >> nth={k} >> .ans >> nth=0')
            pg.wait_for_function('k => document.querySelectorAll(".gq[data-kind=check]")[k].dataset.done', arg=k)
        clean('a point, all answered', 'point-answered')
        # the level check
        go(pg, '#/placement'); clean('the level check, the start', 'check-start'); one_screen('the level check, the start')
        pg.click('#pStart'); clean('the level check, a question', 'check-question')
        for k in range(20):
            if not pg.query_selector('#pSkip'):
                break
            pg.wait_for_selector('#pSkip:not([disabled])')
            pg.click('.ans >> nth=0' if k < 4 else '#pSkip'); pg.wait_for_timeout(350)
        pg.wait_for_selector('#pUse'); settle(pg); pg.evaluate("document.querySelectorAll('#view details').forEach(d => d.open = true)"); clean('the level check, the result', 'check-result')
        # mixed rounds: today's (or practice when signed out), a topic, a pair, an exam's grammar
        go(pg, '#/mix'); rounds("today's mixed round", 'mix-due', fits=True)
        go(pg, '#/mix/topic/voice'); rounds('a topic round', 'mix-topic')
        go(pg, '#/mix/pair/tense-past,tense-perfect'); rounds('a compare drill', 'mix-pair')
        go(pg, '#/mix/exam/cet4'); rounds("an exam's grammar", 'mix-exam')
        # word pairs: choosing sets, too many, a round
        go(pg, '#/words/confuse'); clean('word pairs', 'pairs')
        for k in range(7):
            pg.click(f'.cf-row >> nth={k} >> input')
            if k == 1:
                clean('word pairs, two chosen')
        pg.wait_for_timeout(150); clean('word pairs, a seventh set', 'pairs-chosen')
        pg.click('#cfMix'); rounds('a word-pair round', 'pairs-mixed')
        go(pg, '#/words/confuse/borrow-lend'); rounds('one word pair', 'pairs-one', fits=True)
        # easy reading
        go(pg, '#/easy'); clean('easy reading, the list', 'easy')
        pg.click('a.mini >> nth=0'); pg.wait_for_selector('#easyText'); settle(pg); clean('easy reading, a text', 'easy-text')
        pg.click('[data-r="hard"]')
        if who:
            pg.wait_for_selector('.easy-done'); clean('easy reading, finished', 'easy-done')
        else:
            pg.wait_for_timeout(500); clean('easy reading, finished signed out', 'easy-done')
        # the mistake log and one's own texts
        if who:
            go(pg, '#/cards/mistake'); clean('the mistake log', 'mistakes')
            pg.fill('#sf input', 'qqqq'); pg.press('#sf input', 'Enter'); pg.wait_for_selector('#sfClear'); clean('the mistake log, nothing found', 'mistakes-none')
            pg.click('#sfClear'); pg.wait_for_selector('#listSlot [data-card]')
            pg.click('#listSlot [data-card] >> nth=0'); pg.wait_for_selector('.sheet .wd-meta, dialog .wd-meta'); pg.wait_for_timeout(300); clean('a mistake, its sheet', 'mistake-sheet')
            go(pg, '#/practice'); go(pg, '#/review/other'); pg.wait_for_selector('#view .review'); kinds = set()
            for k in range(24):  # 错题和句型: each kind of card once (a question again, a sentence to fix, a pattern, a word pair)
                b = (pg.query_selector('.qopt:not([disabled])') or pg.query_selector('#fixNo') or pg.query_selector('#go') or pg.query_selector('#giveup')
                     or pg.query_selector('.choice button[data-claim="forgot"]') or pg.query_selector('.choice button[data-self]') or pg.query_selector('[data-rate]'))
                if not b:
                    break
                kind = pg.evaluate("((document.querySelector('.review .rtag') || {}).textContent || '') + '|' + !!document.getElementById('go')")
                if kind not in kinds:
                    kinds.add(kind); clean(f'mistakes and patterns, card {len(kinds)}', f'again-{len(kinds)}')
                b.click(); pg.wait_for_timeout(350)
            go(pg, '#/practice'); go(pg, '#/import'); clean('my texts, none yet', 'import')
            pg.fill('#impF textarea', 'Too short.'); pg.click('#impF .btn.primary'); pg.wait_for_timeout(500); clean('my texts, an error', 'import-error')
            body = ('The city library opened a new reading room last week. Students can borrow books and use the computers for free. '
                    'Many people say it is a quiet place to study after work. The staff plan to add evening classes next month.')
            pg.fill('#impF textarea', body); clean('my texts, filled in')
            pg.click('#impF .btn.primary'); pg.wait_for_function("location.hash.startsWith('#/m/')"); settle(pg); clean('my text, opened', 'import-opened')
            go(pg, '#/import'); pg.wait_for_selector('[data-del]'); clean('my texts, one saved', 'import-saved')
            pg.fill('#impF textarea', body); pg.click('#impF .btn.primary'); pg.wait_for_function("location.hash.startsWith('#/m/')"); settle(pg)
            go(pg, '#/import'); pg.wait_for_selector('[data-del]')
            pg.click('[data-del]'); pg.wait_for_timeout(300)
            check(dev, 'deleting a text of one\'s own asks in English', asked and not re.search('[㐀-鿿]', asked[-1]), asked)
            pg.click('[data-enrich]'); pg.wait_for_timeout(1500); settle(pg); clean('my texts, questions asked for', 'import-enrich')
        else:
            for h, what in (('#/cards/mistake', 'the mistake log'), ('#/import', 'my texts')):  # both ask to sign in: a sheet over the page
                go(pg, '#/practice'); pg.evaluate("h => { location.hash = h; }", h)
                pg.wait_for_selector('.sheet-card .auth'); pg.wait_for_timeout(400); clean(f'{what}, signed out', what.split()[-1] + '-signed-out')
                pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
        # addresses that lead nowhere: what the server answers is in English too
        for h in ('#/graph/nope', '#/mix/pair/tense-past,nope', '#/mix/topic/nope', '#/mix/exam/nope', '#/words/confuse/nope', '#/easy/nope'):
            go(pg, '#/practice'); go(pg, h); pg.wait_for_timeout(200); clean(f'a wrong address {h}')
        # the narrowest phones: nothing scrolls sideways at 320
        pg.set_viewport_size({'width': 320, 'height': 568})
        for k, h in enumerate(('#/graph', '#/graph/agreement-head', '#/placement', '#/mix/pair/tense-past,tense-perfect', '#/words/confuse', '#/easy', '#/import', '#/cards/mistake')):
            if who or h not in ('#/import', '#/cards/mistake'):
                go(pg, '#/practice'); go(pg, h); clean(f'{h} at 320', f'narrow-{k}')
        said = sorted({t for t in pg.evaluate('window.__said || []') if re.search('[㐀-鿿]', t.replace('语流', ''))})
        check(dev, f'{tag}: toasts and the screen reader line on the grammar pages are in English', not said, said[:8])
        print(f'INFO [{dev}] {tag}: on two lines: {sorted(wrapped)}', flush=True)
        check(dev, f'{tag}: no script errors on the grammar pages', not errs, errs[:3])
        ctx.close()


WORDS_NARROW_JS = """() => {
  const q = document.querySelector('.wp-search input'); q.scrollIntoView({ block: 'center' });
  const r = q.getBoundingClientRect(), cut = [...document.querySelectorAll('.wp-tools > *')].filter(t => {
    const text = document.createRange(); text.selectNodeContents(t.querySelector('span'));
    const a = text.getBoundingClientRect(), b = t.getBoundingClientRect();
    return a.left < b.left || a.right > b.right || a.bottom > b.bottom;
  }).map(t => t.textContent.trim());
  return { search: Math.round(r.width), tap: document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === q, cut,
           wide: document.scrollingElement.scrollWidth - innerWidth };
}"""


def english_run(pw):
    dev = 'english'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv, args=['--mute-audio'])
    try:
        for scheme in ('light', 'dark'):
            ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN',
                                      bypass_csp=True, reduced_motion='reduce', color_scheme=scheme)
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['english']['token'], 'url': BASE}])
            ctx.add_init_script(EN_ONCE)
            pg = ctx.new_page(); errs = []
            pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
            pg.goto(BASE + '/', wait_until='load'); settle(pg)
            if scheme == 'light':
                tabs = pg.evaluate("[...document.querySelectorAll('.tabs a span')].map(x => x.textContent)")
                check(dev, 'the page is in English (html lang, the tabs)', pg.evaluate("document.documentElement.lang") == 'en' and tabs[:1] == ['Today']
                      and 'Me' in tabs and not any(re.search('[\u3400-\u9fff]', x) for x in tabs), tabs)
            for h in EN_PAGES:
                go(pg, '#/cards' if h == '#/review' else h)
                if h == '#/review':
                    go(pg, h)
                pg.wait_for_timeout(300)
                name = h.strip('#/').replace('/', '_').replace(PID, 'text') or 'today'
                pg.screenshot(path=str(OUT / f'english-se-{scheme}-{name}.png'))
                if scheme == 'dark':
                    continue
                left = pg.evaluate(LEAK_JS)
                if h in EN_DONE:
                    check(dev, f'{h}: no Chinese left in English mode', not left, left[:8])
                else:
                    print(f'INFO [{dev}] {h}: {len(left)} pieces of Chinese left: {left[:6]}', flush=True)
                wide = pg.evaluate("document.scrollingElement.scrollWidth - innerWidth")
                check(dev, f'{h}: no sideways scrolling in English', wide <= 1, wide)
                if h == '#/cards':  # B8 2026-12-15: narrow windows squeezed the search to 26-62px and cut the tools' names
                    for w in (280, 320, 360):
                        pg.set_viewport_size({'width': w, 'height': 667}); pg.wait_for_timeout(150)
                        got = pg.evaluate(WORDS_NARROW_JS)
                        pg.screenshot(path=str(OUT / f'english-{w}-cards.png'))
                        check(dev, f'#/cards at {w} wide: the search has room and takes a tap, each tool shows its whole name',
                              got['search'] >= 130 and got['tap'] and got['cut'] == [] and got['wide'] <= 1, got)
                    pg.set_viewport_size({'width': 375, 'height': 667})
            check(dev, f'{scheme}: no script errors on the English pages', not errs, errs[:3])
            ctx.close()
        english_exam_walk(pw)
        english_grammar_walk(browser)
        # 看中文 under an AI explanation (31-ex-zh.js): the rewrite's result, its button in both languages, the Chinese under each line
        ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['english']['token'], 'url': BASE}])
        ctx.add_init_script(EN_ONCE)
        pg = ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        pg.goto(BASE + f'/#/m/{PID}/output', wait_until='load'); settle(pg)
        pg.fill('#ans', 'If I had left earlier, I would catch the bus.'); pg.click('#go')
        pg.wait_for_selector('.result [data-ex]', timeout=15000); pg.wait_for_timeout(300)
        btn = pg.query_selector('.result + .ex-zh-row button')
        check(dev, '看中文: a 「Show Chinese · 看中文」 button right under the AI feedback', btn is not None and 'Show Chinese' in btn.text_content() and '看中文' in btn.text_content(),
              btn.text_content() if btn else None)
        if btn:
            n = pg.evaluate("document.querySelectorAll('.result [data-ex]').length")
            btn.click(); pg.wait_for_selector('.result .ex-zh', timeout=10000); pg.wait_for_timeout(200)
            got = pg.evaluate("[...document.querySelectorAll('.result .ex-zh')].map(x => [x.textContent, x.hasAttribute('data-zh'), x.lang])")
            check(dev, '看中文: each explanation line gets its Chinese under it, marked to stay Chinese', len(got) == n and all(z.startswith('（中文）') and k and l == 'zh-CN' for z, k, l in got), got[:3])
            check(dev, '看中文: no AI mark on the row (marks off) and the button now hides it',
                  pg.evaluate("!document.querySelector('.ex-zh-row .ai-mark') && document.querySelector('.ex-zh-row button').textContent.includes('Hide Chinese')"))
            pg.click('.ex-zh-row button'); pg.wait_for_timeout(200)
            check(dev, '看中文: tapped again, the Chinese is hidden', pg.evaluate("[...document.querySelectorAll('.result .ex-zh')].every(x => !x.offsetParent)"))
        check(dev, '看中文: no script errors', not errs, errs[:3])
        ctx.close()
        english_speak_walk(pw, dev)
        # a new account's first page (选方向和目标, nothing set yet) in English: the device's choice, no profile to keep it
        ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['english-fresh']['token'], 'url': BASE}])
        ctx.add_init_script(EN_ONCE)
        pg = ctx.new_page()
        pg.goto(BASE + '/', wait_until='load'); settle(pg); pg.wait_for_timeout(400)
        left = pg.evaluate(LEAK_JS)
        pg.screenshot(path=str(OUT / 'english-se-light-first-page.png'))
        check(dev, "a new account's first page (goals): no Chinese left in English mode", not left, left[:8])
        ctx.close()
        # (english_progress_walk, the progress pages, runs with the 'tour' group: this group's share of CI has no room)
        # one screen in English where the Chinese page is one (the review card, 测词汇量): English is longer
        for H in (667, 553):
            ctx = browser.new_context(viewport={'width': 375, 'height': H}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN',
                                      bypass_csp=True, reduced_motion='reduce')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['english-screen']['token'], 'url': BASE}])
            ctx.add_init_script(EN_ONCE)
            pg = ctx.new_page()
            pg.goto(BASE + '/#/cards', wait_until='load'); settle(pg)
            for page, wait in (('#/review', '[data-claim]'), ('#/vocab/test', '.vtest [data-a]')):
                go(pg, page); pg.wait_for_selector(wait, timeout=8000); pg.wait_for_timeout(400)
                s = pg.evaluate(ONE_SCREEN_JS)
                pg.screenshot(path=str(OUT / f"english-one-screen-375x{H}-{page.strip('#/').replace('/', '_')}.png"))
                check(dev, f'375×{H} {page} in English: one screen ({s["page"]} of {s["H"]}px), the answers on it', s['page'] <= s['H'] and s['answers'] and max(s['answers']) <= s['H'], s)
            ctx.close()
        # another device follows the account; the line after a switch undoes it
        ctx = browser.new_context(viewport={'width': 375, 'height': 667}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True, reduced_motion='reduce')
        me = CFG['learners']['english-switch']
        ctx.add_cookies([{'name': 'flow_session', 'value': me['token'], 'url': BASE}])
        pg = ctx.new_page()
        pg.goto(BASE + '/', wait_until='load'); settle(pg)
        check(dev, 'a Chinese account opens in Chinese', pg.evaluate("document.documentElement.lang") == 'zh-CN')
        ctx.request.post(BASE + '/api/next/lang', data={'lang': 'en'}, headers={'X-CSRF-Token': me['csrf']})
        pg.reload(wait_until='load'); pg.wait_for_function("document.documentElement.lang === 'en'", timeout=10000); settle(pg)
        check(dev, 'chosen on another device: this one opens in English too', pg.evaluate("document.documentElement.lang") == 'en')
        pg.evaluate("localStorage.setItem('flow-lang-undo', JSON.stringify({ from: 'zh', at: Date.now() }))")
        pg.reload(wait_until='load'); settle(pg)
        undo = pg.query_selector('.lang-undo button')
        check(dev, 'right after a switch: a line to undo it, in both languages', undo is not None and 'Undo' in (undo.text_content() or '') and '撤销' in (undo.text_content() or ''))
        if undo:
            undo.click(); pg.wait_for_function("document.documentElement.lang === 'zh-CN'", timeout=10000); settle(pg)
            prof = ctx.request.get(BASE + '/api/next/home').json().get('profile') or {}
            check(dev, 'undone: back in Chinese, on the account too', pg.evaluate("document.documentElement.lang") == 'zh-CN' and prof.get('lang') == 'zh', prof.get('lang'))
        ctx.close()
    finally:
        browser.close()


# ---- 主屏 App (Safari 「添加到主屏幕」, 04-home-app.js): opened from the home screen there is no browser back, the
# Dynamic Island and the home bar take the screen's edges, the keyboard covers what is fixed, and the app may sleep for
# days. Chrome stands in for the iPhone: navigator.standalone, the safe areas set through --sat/--sab/--sal/--sar
# (00-base.css), and a visualViewport whose height the test sets as a keyboard would.
HOME_SIZES = {  # name -> (width, height, top, bottom, left/right inset)
    'iphone-15-pro': (393, 852, 59, 34, 0), 'iphone-15-pro-land': (852, 393, 0, 21, 59), 'iphone-se': (375, 667, 0, 0, 0)}
HOME_INIT = """(([t, b, s]) => {
  Object.defineProperty(Navigator.prototype, 'standalone', { get: () => true, configurable: true });
  const vv = new EventTarget(); let h = null;
  Object.defineProperties(vv, { height: { get: () => h == null ? innerHeight : h }, offsetTop: { get: () => 0 }, offsetLeft: { get: () => 0 },
    width: { get: () => innerWidth }, scale: { get: () => 1 }, pageTop: { get: () => scrollY } });
  Object.defineProperty(window, 'visualViewport', { value: vv, configurable: true });
  window.__kb = px => { h = px ? innerHeight - px : null; vv.dispatchEvent(new Event('resize')); };
  document.addEventListener('DOMContentLoaded', () => { const r = document.documentElement.style;
    r.setProperty('--sat', t + 'px'); r.setProperty('--sab', b + 'px'); r.setProperty('--sal', s + 'px'); r.setProperty('--sar', s + 'px'); });
})(%s)"""
HOME_SUB = ['#/m/{pid}/listen', '#/m/{pid}/read', '#/m/{pid}/output/essay', '#/review', '#/vocab/test', '#/vocab/plan', '#/exam/cet4', '#/exam/cet4/banked',
            '#/graph', '#/graph/voice-basic', '#/import', '#/report', '#/growth', '#/radar/test', '#/guide', '#/guide/words', '#/feedback',
            '#/library', '#/welcome/edit', '#/speak', '#/easy', '#/sounds', '#/placement', '#/mix', '#/words/confuse']
BACK_JS = """() => { const b = document.getElementById('backBtn'); if (!b || b.hidden || b.offsetParent === null) return null; const r = b.getBoundingClientRect();
  return { top: Math.round(r.top), bottom: Math.round(r.bottom), w: Math.round(r.width), h: Math.round(r.height), label: b.textContent.trim(),
           brand: !document.querySelector('.bar .brand').hidden }; }"""


def home_app_run(pw):
    dev = 'home-app'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    tok = CFG['learners']['home-app']['token']

    def context(size, theme='light', signed=True):
        w, h, t, b, s = HOME_SIZES[size]
        ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, device_scale_factor=3, locale='zh-CN',
                                  color_scheme=theme, bypass_csp=True)
        ctx.add_init_script(HOME_INIT % json.dumps([t, b, s]))
        if signed:
            ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
        pg = ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(page_error(pg, e)))
        return ctx, pg, errs
    try:
        for size, (w, h, top, bottom, side) in HOME_SIZES.items():
            ctx, pg, errs = context(size)
            pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
            check(dev, f'{size}: the page knows it is a home-screen app', pg.evaluate("document.documentElement.classList.contains('home-app')"))
            phone = w < 960  # phones and big phones have no 「语流 Flow」 bar in the app (2026-11-26): only 返回's, on the pages that have one
            for page in ('#/', f'#/m/{PID}/read'):  # --bar-h, for pages that fill one screen: what is above the page, back button or not
                go(pg, page); pg.wait_for_timeout(150)
                bh = pg.evaluate("[parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--bar-h')), Math.round(document.getElementById('bar').getBoundingClientRect().height)]")
                if phone and page == '#/':
                    check(dev, f'{size} {page}: no top bar; --bar-h is the status bar\'s room ({top}px)', bh[1] == 0 and bh[0] == top, bh)
                else:
                    # a phone held sideways has the compact bar (70-input-devices.css, max-height:500px): 44, not 48
                    check(dev, f'{size} {page}: --bar-h is the top bar\'s height ({bh[1]}px, the inset included)', bh[0] == bh[1] and bh[1] >= (44 if h <= 500 else 48) + top, bh)
            # the five tabs: no back button; a phone has no bar, the page itself clears the Dynamic Island (a wider screen: the
            # logo does); every tab above the home bar
            for page in ('#/', '#/practice', '#/radar', '#/cards', '#/me'):
                go(pg, page)
                tabs = pg.evaluate("""() => { const t = [...document.querySelectorAll('.tabs a')].filter(a => a.offsetParent !== null).map(a => a.getBoundingClientRect());
                  const bar = document.getElementById('bar'), brand = document.querySelector('.bar .brand').getBoundingClientRect(), first = document.querySelector('#view > *');
                  return { n: t.length, low: t.length ? Math.round(Math.max(...t.map(r => r.bottom))) : null, bar: bar.offsetParent !== null || getComputedStyle(bar).display !== 'none',
                           brandTop: Math.round(brand.top), pageTop: first ? Math.round(first.getBoundingClientRect().top + scrollY) : null, back: !document.getElementById('backBtn').hidden }; }""")
                top_ok = (not tabs['bar'] and tabs['pageTop'] is not None and tabs['pageTop'] >= top) if phone else tabs['brandTop'] >= top
                check(dev, f'{size} {page}: no back button; ' + ('no top bar, the page clears the top inset' if phone else 'the logo clears the top inset') + '; the tabs clear the home bar',
                      not tabs['back'] and top_ok and (tabs['n'] == 0 or tabs['low'] <= h - bottom), tabs)
            # every other page: a back button in the first screen, below the Dynamic Island, big enough to tap
            pid = PID
            for page in HOME_SUB:
                page = page.format(pid=pid)
                go(pg, page); pg.wait_for_timeout(150)
                bk = pg.evaluate(BACK_JS)
                check(dev, f'{size} {page}: a back button at the top, clear of the inset, at least 44×40',
                      bk and bk['top'] >= top and bk['bottom'] <= top + 80 and bk['w'] >= 44 and bk['h'] >= 40 and not bk['brand'], bk)
                if size == 'iphone-15-pro' and page in (f'#/m/{pid}/read', '#/vocab/test', '#/review'):
                    pg.screenshot(path=str(OUT / f"home-app-{page.strip('#/').replace('/', '_')}.png"))
            # review (the tabs hidden): its answers clear the home bar
            go(pg, '#/review'); pg.wait_for_timeout(300)
            low = pg.evaluate("() => { scrollTo(0, document.scrollingElement.scrollHeight); const b = [...document.querySelectorAll('#view .review button, #view .review a')].filter(x => x.offsetParent !== null).map(x => x.getBoundingClientRect().bottom); return b.length ? Math.round(Math.max(...b)) : null; }")
            check(dev, f'{size} review: with the tabs hidden, its controls clear the home bar', low is None or low <= h - bottom, (low, h - bottom))
            check(dev, f'{size}: no script errors', not errs, errs[:3])
            ctx.close()

        ctx, pg, errs = context('iphone-15-pro')
        # back goes to the page before when the app has one; opened straight on a page, to that page's tab
        pg.goto(BASE + f'/#/m/{PID}/read', wait_until='networkidle'); settle(pg)
        first = pg.evaluate(BACK_JS)
        pg.click('#backBtn'); settle(pg)
        to_tab = pg.evaluate('location.hash')
        go(pg, '#/library'); go(pg, f'#/m/{PID}/listen')
        second = pg.evaluate(BACK_JS)
        pg.click('#backBtn'); settle(pg)
        check(dev, 'back: opened straight on a material it says 今日 and goes there; after 全部材料 it says 返回 and goes back to it',
              first and first['label'] == '今日' and to_tab in ('#/', '') and second and second['label'] == '返回' and pg.evaluate('location.hash') == '#/library',
              (first, to_tab, second, pg.evaluate('location.hash')))
        go(pg, '#/exam/cet4/banked')
        bk = pg.evaluate(BACK_JS); pg.click('#backBtn'); settle(pg)
        check(dev, 'back from 题型专练 (exam area) returns to the page before (全部材料)', bk and bk['label'] == '返回' and pg.evaluate('location.hash') == '#/library',
              (bk, pg.evaluate('location.hash')))
        # light and dark: the back button and the new-version line are named and readable
        for theme in ('light', 'dark'):
            c2, p2, e2 = context('iphone-15-pro', theme)
            p2.route('**/api/version', lambda r: r.fulfill(status=200, content_type='application/json', body='{"asset": "a11y-version"}'))
            p2.goto(BASE + f'/#/m/{PID}/check', wait_until='networkidle'); settle(p2)
            p2.wait_for_selector('#updateBar', timeout=9000)
            bad = []
            for kind, items in p2.evaluate(A11Y_JS).items():
                bad += [f'{kind}: {x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)}' for x in items if 'backBtn' in str(x) or 'update' in str(x) or 'ub-' in str(x)]
            check(dev, f'{theme}: the back button and the new-version line have names and contrast', not bad, f'{len(bad)}: ' + ' | '.join(bad[:4]))
            p2.screenshot(path=str(OUT / f'home-app-update-{theme}.png'))
            c2.close()
        check(dev, 'no script errors (back)', not errs, errs[:3])
        ctx.close()

        # the keyboard: a field and its button stay above it (iPhone SE: the smallest screen); a sheet stands on it
        for size, kb in (('iphone-se', 260), ('iphone-15-pro', 336)):
            ctx, pg, errs = context(size)
            hh = HOME_SIZES[size][1]
            pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
            for page, field, button, start in ((f'#/m/{PID}/output', '#ans', '#go', None), (f'#/m/{PID}/output/essay', '#esIn', '#esGo', None),
                                               (f'#/m/{PID}/output/dialog', '#dlgText', '#dlgSend', '#dlgStart'), ('#/import', 'textarea[name=text]', '#view form .btn.primary', None)):
                go(pg, page)
                if start:
                    pg.click(start); pg.wait_for_selector(field, state='visible', timeout=8000)
                pg.wait_for_selector(field, state='visible', timeout=8000)
                pg.focus(field); pg.wait_for_timeout(100)
                pg.evaluate(f'__kb({kb})'); pg.wait_for_timeout(500)
                got = pg.evaluate("""([f, b]) => { const r = document.querySelector(f).getBoundingClientRect(), s = document.querySelector(b).getBoundingClientRect();
                  return [Math.round(r.top), Math.round(r.bottom), Math.round(s.bottom)]; }""", [field, button])
                check(dev, f'{size} keyboard {kb}px on {page}: the field and its button stay above it', got[0] >= 0 and got[1] <= hh - kb and got[2] <= hh - kb, (got, hh - kb))
                if size == 'iphone-se' and field == '#ans':
                    pg.screenshot(path=str(OUT / 'home-app-keyboard-se.png'))
                pg.evaluate('__kb(0)'); pg.evaluate('document.activeElement.blur()'); pg.wait_for_timeout(150)
            go(pg, '#/vocab/plan'); pg.click('#impBook'); pg.wait_for_selector('#impText', timeout=6000); pg.wait_for_timeout(300)
            pg.focus('#impText'); pg.evaluate(f'__kb({kb})'); pg.wait_for_timeout(500)
            sh = pg.evaluate("""() => { const c = document.getElementById('sheetCard').getBoundingClientRect(), t = document.getElementById('impText').getBoundingClientRect(),
              g = document.getElementById('impGo').getBoundingClientRect(); return [Math.round(c.bottom), Math.round(t.top), Math.round(g.bottom), Math.round(c.top)]; }""")
            check(dev, f'{size} keyboard {kb}px in a sheet: the sheet stands on the keyboard, its field and button in sight',
                  sh[0] <= hh - kb + 1 and sh[1] >= sh[3] and sh[2] <= hh - kb, (sh, hh - kb))
            pg.evaluate('__kb(0)')
            check(dev, f'{size}: no script errors (keyboard)', not errs, errs[:3])
            ctx.close()

        # a new version on the server: taken at once on a resting page (and tried once only); elsewhere one line offers it
        ctx, pg, errs = context('iphone-15-pro')
        pg.route('**/api/version', lambda r: r.fulfill(status=200, content_type='application/json', body='{"asset": "newer-version"}'))
        loads = []
        pg.on('load', lambda: loads.append(1))
        pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
        pg.wait_for_timeout(9000)  # the check 4 s after opening, the reload, the check after it
        bar_after = pg.query_selector('#updateBar') is not None
        check(dev, 'new version on 今日: reloaded once to take it; when the page is still old after that, only the line offers it (no reload loop)',
              len(loads) == 2 and bar_after, (len(loads), bar_after))
        ctx.close()
        # the new service worker takes over just after opening (controllerchange): reloaded once (sessionStorage), then only the line
        ctx, pg, errs = context('iphone-15-pro')
        pg.route('**/api/version', lambda r: r.fulfill(status=200, content_type='application/json', body='{"asset": "newer-version"}'))
        loads = []
        pg.on('load', lambda: loads.append(1))
        pg.goto(BASE + '/', wait_until='load'); pg.wait_for_timeout(300)
        pg.evaluate("navigator.serviceWorker.dispatchEvent(new Event('controllerchange'))"); pg.wait_for_timeout(1800)
        once = len(loads)
        pg.evaluate("navigator.serviceWorker.dispatchEvent(new Event('controllerchange'))"); pg.wait_for_timeout(1500)
        bar = (pg.text_content('#updateBar .ub-go') or '') if pg.query_selector('#updateBar') else ''
        check(dev, 'service worker took over early: the page reloads once for the new version, never again; then the line says 新版已就绪',
              once == 2 and len(loads) == 2 and bar == '新版已就绪，点一下刷新', (once, len(loads), bar))
        ctx.close()
        ctx, pg, errs = context('iphone-15-pro')
        pg.route('**/api/version', lambda r: r.fulfill(status=200, content_type='application/json', body='{"asset": "newer-version"}'))
        loads = []
        pg.on('load', lambda: loads.append(1))
        pg.goto(BASE + f'/#/m/{PID}/check', wait_until='networkidle'); settle(pg)
        pg.wait_for_selector('#updateBar', timeout=9000)
        stayed = len(loads) == 1
        pg.click('#updateBar .ub-go'); pg.wait_for_timeout(5500)  # here no new worker comes, so the full 4 s wait
        check(dev, 'new version while answering questions: no reload, one line; a tap on it reloads', stayed and len(loads) == 2, (stayed, len(loads)))
        ctx.close()
        # on 今日 but something playing (the mini player, 好句, shadowing): no reload, only the line
        ctx, pg, errs = context('iphone-15-pro')
        ctx.add_init_script("Object.defineProperty(HTMLMediaElement.prototype, 'paused', { get: () => false, configurable: true })")
        pg.route('**/api/version', lambda r: r.fulfill(status=200, content_type='application/json', body='{"asset": "newer-version"}'))
        loads = []
        pg.on('load', lambda: loads.append(1))
        pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
        pg.wait_for_selector('#updateBar', timeout=9000); pg.wait_for_timeout(1000)
        check(dev, 'new version on 今日 while audio plays: no reload, only the line', len(loads) == 1, len(loads))
        ctx.close()
        # on 今日 when the new version is found, but the learner opens a text during the wait for the new worker (up to
        # 4 s): no reload under them (it cut 播放全文 before its first sentence), the line offers it instead
        ctx, pg, errs = context('iphone-15-pro')
        pg.goto(BASE + '/', wait_until='networkidle'); settle(pg)
        pg.wait_for_function('!!(navigator.serviceWorker && navigator.serviceWorker.controller)', timeout=10000)  # a worker in charge: the wait happens
        pg.route('**/api/version', lambda r: r.fulfill(status=200, content_type='application/json', body='{"asset": "newer-version"}'))
        pg.reload(wait_until='networkidle'); settle(pg)
        loads = []
        pg.on('load', lambda: loads.append(1))
        pg.wait_for_function("localStorage.getItem('flow-update-tried') !== null", timeout=9000)  # the check after 4 s, the wait begun
        go(pg, f'#/m/{PID}/check'); pg.wait_for_timeout(5500)
        got = {'loads': len(loads), 'bar': pg.query_selector('#updateBar') is not None, 'tried': pg.evaluate("localStorage.getItem('flow-update-tried')")}
        check(dev, 'new version found on 今日, a text opened during the 4-second wait: no reload under it, the line offers it',
              got['loads'] == 0 and got['bar'] and got['tried'] in (None, 'null'), got)
        ctx.close()
        ctx, pg, errs = context('iphone-15-pro')
        loads = []
        pg.on('load', lambda: loads.append(1))
        pg.goto(BASE + '/', wait_until='networkidle'); settle(pg); pg.wait_for_timeout(5500)
        ver = pg.evaluate("fetch('/api/version').then(r => r.json())")
        check(dev, 'the same version: /api/version answers it, and nothing reloads or shows', ver.get('asset') and len(loads) == 1 and pg.query_selector('#updateBar') is None, (ver, len(loads)))
        ctx.close()
        # A failed opening lookup must not suppress the first reconnect for 30 seconds.
        ctx, pg, errs = context('iphone-15-pro')
        calls, loads = [], []
        def version_after_reconnect(r):
            calls.append(1)
            if len(calls) == 1:
                return r.abort('internetdisconnected')
            r.fulfill(json={'asset': 'after-reconnect'})
        pg.route('**/api/version', version_after_reconnect)
        pg.on('load', lambda: loads.append(1))
        pg.add_init_script("""(() => {
            const original = window.fetch;
            window.fetch = function (...args) {
                const result = original.apply(this, args);
                if (args[0] === '/api/version') result.catch(() => { window.firstLookupFailed = true; });
                return result;
            };
        })()""")
        pg.goto(BASE + f'/#/m/{PID}/listen', wait_until='networkidle'); settle(pg)
        pg.wait_for_function("window.firstLookupFailed", timeout=10000)
        pg.evaluate("for(let i=0;i<3;i++) window.dispatchEvent(new Event('online'))")
        pg.wait_for_selector('#updateBar', timeout=4000)
        check(dev, 'reconnect after a failed version lookup offers one update without reloading the lesson',
              len(calls) == 2 and len(loads) == 1 and pg.query_selector('#updateBar') is not None and not errs,
              (len(calls), len(loads), len(errs)))
        ctx.close()
        # light → dark while open (an iPhone keeps the status-bar strip of the page's load: a white band): no reload while
        # answering questions; the next tab page reloads to repaint it (tools/ios_sim_check.py checks the strip itself)
        ctx, pg, errs = context('iphone-15-pro')
        loads = []
        pg.on('load', lambda: loads.append(1))
        pg.goto(BASE + f'/#/m/{PID}/check', wait_until='networkidle'); settle(pg)
        pg.emulate_media(color_scheme='dark'); pg.wait_for_timeout(1200)
        stayed = len(loads) == 1
        go(pg, '#/'); pg.wait_for_timeout(1500)
        check(dev, 'light → dark while answering: no reload there; the next tab page reloads once (the status-bar strip)', stayed and len(loads) == 2, (stayed, len(loads)))
        pg.wait_for_timeout(1500)
        check(dev, 'after that reload: no second one', len(loads) == 2, len(loads))
        ctx.close()
        # the iOS app (语流 20: a WKWebView, the user agent ending in FlowiOS/<version>; navigator.standalone is not set
        # there): a home app too, back buttons and all; nothing to add to the desktop; the keyboard left to the app (its
        # web view ends at the keyboard), so no room made below the page for one
        ctx = browser.new_context(viewport={'width': 393, 'height': 852}, is_mobile=True, has_touch=True, device_scale_factor=3, locale='zh-CN', bypass_csp=True,
                                  user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 26_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 FlowiOS/1.0')
        ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
        pg = ctx.new_page()
        pg.goto(BASE + f'/#/m/{PID}/read', wait_until='networkidle'); settle(pg)
        app = pg.evaluate("() => ({ home: document.documentElement.classList.contains('home-app'), standalone: navigator.standalone === true })")
        bk = pg.evaluate(BACK_JS)
        go(pg, '#/me'); pg.wait_for_timeout(200)
        install = pg.evaluate("() => !!document.getElementById('meInstall')")
        go(pg, '#/import'); pg.wait_for_selector('#view textarea'); pg.focus('#view textarea'); pg.wait_for_timeout(200)
        room = pg.evaluate("() => document.body.classList.contains('kb-room')")
        check(dev, 'the iOS app (FlowiOS in the user agent): a home app with back buttons, no 「添加到桌面」, the keyboard left to the app',
              app['home'] and not app['standalone'] and bk and bk['label'] and not install and not room, (app, bk, install, room))
        ctx.close()
        # the desktop app (语流 22: Windows and macOS, FlowDesktop/<version> in the user agent), and any app that says so
        # only by window.FlowApp: a home app too (返回 on a sub-page, the logo on a tab page), nothing to add to the desktop
        for label, ua, init in (('the desktop app (FlowDesktop)', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) FlowDesktop/0.1 (macOS)', None),
                                ('an app known by window.FlowApp only', None, "window.FlowApp = { platform: 'windows' }")):
            ctx = browser.new_context(viewport={'width': 1280, 'height': 800}, locale='zh-CN', bypass_csp=True, **({'user_agent': ua} if ua else {}))
            if init:
                ctx.add_init_script(init)
            ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
            pg = ctx.new_page()
            pg.goto(BASE + f'/#/m/{PID}/read', wait_until='networkidle'); settle(pg)
            home, bk = pg.evaluate("document.documentElement.classList.contains('home-app')"), pg.evaluate(BACK_JS)
            go(pg, '#/me'); pg.wait_for_timeout(200)
            tab = pg.evaluate(BACK_JS); install = pg.evaluate("() => !!document.getElementById('meInstall')")
            check(dev, f'{label}: a home app — 返回 on a sub-page, the logo on a tab page, no 「添加到桌面」',
                  home and bk and bk['label'] and tab is None and not install, (home, bk, tab, install))
            ctx.close()
        # the Android app (语流 21): its WebView gets shorter for the keyboard, nothing is covered, so a field near the end
        # and its button would sit below the page's end (登录 under the keyboard): both are brought into sight
        android = dict(viewport={'width': 393, 'height': 852}, is_mobile=True, has_touch=True, device_scale_factor=3, locale='zh-CN', bypass_csp=True,
                       user_agent='Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Mobile Safari/537.36 FlowAndroid/1.0')
        SIGHT = """([f, b]) => { const r = document.querySelector(f).getBoundingClientRect(), bt = document.querySelector(b), q = bt && bt.getBoundingClientRect();
          return { field: [Math.round(r.top), Math.round(r.bottom)], button: q ? Math.round(q.bottom) : null, h: innerHeight, open: document.body.classList.contains('kb-open') }; }"""
        for where, page, opener, field, button in (('导入文章', '#/import', None, '#view textarea', '#view .btn.primary'),
                                                   ('背词计划 → 导入词表 (a sheet)', '#/vocab/plan', '#impBook', '#impText', '#impGo')):
            ctx = browser.new_context(**android); ctx.add_init_script("window.FlowApp = { platform: 'android' }")
            ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
            pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
            go(pg, page)
            if opener:
                pg.wait_for_selector(opener, timeout=8000); pg.click(opener)
            pg.wait_for_selector(field, timeout=8000); pg.wait_for_timeout(300)
            pg.evaluate(f"document.querySelector({json.dumps(field)}).scrollIntoView({{block: 'start'}})"); pg.focus(field); pg.wait_for_timeout(200)
            pg.set_viewport_size({'width': 393, 'height': 852 - 330}); pg.wait_for_timeout(600)  # the keyboard: the WebView 330 px shorter
            got = pg.evaluate(SIGHT, [field, button])
            check(dev, f'the Android app, {where}: with the page shorter for the keyboard, the field and its button in sight',
                  got['button'] is not None and got['button'] <= got['h'] and got['field'][0] >= 0 and got['field'][1] <= got['h'] and got['open'], got)
            ctx.close()
        # one-screen pages (复习's card, 测词汇量, 起点小测) fit one screen whatever sits above them: the top bar with
        # 返回 (it made the bar 12 px taller), the 内测版's line, the safe area — the owner's iPhone, 2026-11-25. The
        # home-screen app and Safari, 375×667 and 390×844, 语流 and its 内测版: no vertical scroll.
        # Safari with its address bar and toolbar showing leaves 553 / 664 px (B8's audit): those are Safari only
        ONE = {'375x667': (375, 667, 20, 0), '390x844': (390, 844, 47, 34), '375x553': (375, 553, None, None), '390x664': (390, 664, None, None)}
        BETA_CH = "new MutationObserver((m, o) => { if (document.documentElement) { document.documentElement.dataset.channel = 'beta'; o.disconnect(); } }).observe(document, {childList: true, subtree: true})"
        over = {}
        for size, (w, h, t, b) in ONE.items():
            for env in (('Safari',) if t is None else ('home app', 'Safari')):
                for ch in ('语流', '内测版'):
                    ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='zh-CN', bypass_csp=True)
                    if env == 'home app':
                        ctx.add_init_script(HOME_INIT % json.dumps([t, b, 0]))
                    if ch == '内测版':
                        ctx.add_init_script(BETA_CH)
                    ctx.add_init_script("try { localStorage.setItem('flow-channel', '\"beta\"') } catch (e) {}")  # no once-per-phone sheet
                    ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
                    pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
                    for page, sel in (('#/review', '.review'), ('#/vocab/test', '.review.vtest'), ('#/placement', '#view')):
                        # the card's way in (its parts slide up, a tip comes and goes) can show a few px past the screen for a moment:
                        # what counts is the page at rest, given up to 4 s to settle
                        go(pg, page); pg.wait_for_selector(sel, timeout=8000); pg.wait_for_timeout(600)
                        try:
                            pg.wait_for_function("document.scrollingElement.scrollHeight - innerHeight <= 0", timeout=4000)
                        except Exception:
                            pg.screenshot(path=str(OUT / f"one-screen-{page.strip('#/').replace('/', '_')}-{size}-{'home' if env == 'home app' else 'safari'}-{'beta' if ch == '内测版' else 'main'}.png"), full_page=True)
                        over[(size, env, ch, page)] = pg.evaluate("document.scrollingElement.scrollHeight - innerHeight")
                    ctx.close()
        for page in ('#/review', '#/vocab/test', '#/placement'):
            got = {f'{s} {e} {c}': v for (s, e, c, p), v in over.items() if p == page}
            check(dev, f'one screen: {page} — no vertical scroll in the home-screen app or Safari (375×667, 390×844; toolbars showing 375×553, 390×664), 语流 and 内测版',
                  all(v <= 0 for v in got.values()), {k: v for k, v in got.items() if v > 0} or got)
        # the 内测版 in one of Flow's apps: the learner installed it on purpose, and flowlang.cn would open the system
        # browser — the line stays without its link, the once-per-phone sheet is not shown (a browser still gets both)
        BETA = "new MutationObserver((m, o) => { if (document.documentElement) { document.documentElement.dataset.channel = 'beta'; o.disconnect(); } }).observe(document, {childList: true, subtree: true})"
        seen = {}
        for label, app in (('in an app', True), ('in a browser', False)):
            ctx = browser.new_context(viewport={'width': 393, 'height': 852}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
            ctx.add_init_script(BETA)
            if app:
                ctx.add_init_script("window.FlowApp = { platform: 'android' }")
            ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
            pg = ctx.new_page()
            pg.goto(BASE + '/api/session'); pg.evaluate(TIP_BACK, 'beta-note'); pg.evaluate(TIP_BACK, 'beta-hello')  # one device each: start fresh
            # the ledger's beta entry as the 内测版 server gives it (this test server is 语流's: it answers beta: null)
            pg.route('**/api/next/updates', lambda r: r.fulfill(status=200, content_type='application/json', body=json.dumps({'released': [], 'beta': {
                'date': '2026-11-25', 'changed': [{'text': '「认识」可以放在右边', 'link': '#/me'}], 'new': ['今日的计划按时间排'], 'better': [{'text': '复习卡正好一屏'}], 'fixed': []}}, ensure_ascii=False)))
            pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg); pg.wait_for_timeout(1200)
            LINE = "() => ({ bar: !!document.getElementById('betaBar'), link: !!document.querySelector('#betaBar a'), pill: !!document.querySelector('#bar .beta-pill'), h: Math.round((document.getElementById('betaBar') || {getBoundingClientRect: () => ({height: 0})}).getBoundingClientRect().height), sheet: !document.getElementById('sheet').hidden && /内测版/.test(document.getElementById('sheetCard').innerText) })"
            seen[label] = pg.evaluate(LINE)
            pg.evaluate("document.querySelector('#sheet:not([hidden]) [data-close]')?.click()")
            go(pg, '#/me'); pg.wait_for_timeout(300)
            seen[label]['me'] = pg.evaluate("""() => ({ section: [...document.querySelectorAll('.me-sec h2')].some(h => h.textContent === '内测版'), main: !!document.querySelector('[data-tap=me-beta-main]'), feedback: !!document.querySelector('[data-tap=me-beta-feedback]'),
              changes: [...document.querySelectorAll('#meBetaNew li')].map(li => (li.classList.contains('beta-changed') ? '!' : '') + li.textContent.trim()), go: (document.querySelector('#meBetaNew a') || {}).hash || null })""")
            pg.evaluate("document.querySelector('#betaBar .bb-x').click()"); pg.wait_for_timeout(200)
            pg.reload(wait_until='load'); settle(pg); pg.wait_for_timeout(800)  # 我的 keeps asking (no network idle)
            seen[label]['after ✕ and a reload'] = pg.evaluate(LINE)
            ctx.close()
        # closed in the browser above: another device of the same account shows neither the line nor the sheet (08-tips.js)
        ctx = browser.new_context(viewport={'width': 393, 'height': 852}, is_mobile=True, has_touch=True, locale='zh-CN', bypass_csp=True)
        ctx.add_init_script(BETA); ctx.add_cookies([{'name': 'flow_session', 'value': tok, 'url': BASE}])
        pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg); pg.wait_for_timeout(1500)
        other = pg.evaluate("() => ({ bar: !!document.getElementById('betaBar'), sheet: !document.getElementById('sheet').hidden })"); ctx.close()
        check(dev, 'the 内测版: closed on one device, the line and the once-only sheet do not come back on another (kept on the account)',
              not other['bar'] and not other['sheet'], other)
        a, b = seen['in an app'], seen['in a browser']
        check(dev, 'the 内测版: one thin line (no link: 去正式版 is in 我的), 「内测」 by the logo, ✕ closes it for good on this device',
              a['bar'] and b['bar'] and not a['link'] and not b['link'] and a['pill'] and b['pill'] and b['h'] <= 34
              and not a['after ✕ and a reload']['bar'] and not b['after ✕ and a reload']['bar'] and b['after ✕ and a reload']['pill'], seen)
        check(dev, 'the 内测版: 我的 has 内测版 (feedback; 去正式版 in a browser, not in an app); the once-per-phone sheet in a browser only',
              a['me']['section'] and b['me']['section'] and a['me']['feedback'] and b['me']['main'] and not a['me']['main'] and not a['sheet'] and b['sheet'], seen)
        ch = b['me']['changes']
        check(dev, 'the 内测版 in 我的: what changed in this version, 「用法变了」 first and marked, a link inside the site',
              len(ch) == 3 and ch[0].startswith('!用法变了') and '去看看' in ch[0] and b['me']['go'] == '#/me', b['me'])
    finally:
        browser.close()


# 各种尺寸 (the user, 2026-12-01; B8's shared notes ui-audit/devices/): a phone as small as 320, a fold's outer screen, a
# split screen, folds opened near square, laptops and large screens. Name: (width, height, touch).
DEVICE_SIZES = {'w320': (320, 568, True), 'fold-cover': (344, 882, True), 'split': (507, 900, True), 'fold-717': (717, 800, True),
                'fold-884': (884, 1104, True), 'laptop': (1366, 768, False), 'fhd': (1920, 1080, False), 'qhd': (2560, 1440, False)}
DEVICE_JS = r"""() => {
  const r = e => { if (!e) return null; const b = e.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top), Math.round(b.width), Math.round(b.height)]; };
  const tabs = document.querySelector('.tabs'), bar = document.getElementById('bar'), view = document.getElementById('view');
  const links = [...document.querySelectorAll('.tabs a')].filter(a => a.getClientRects().length).map(a => Math.round(a.getBoundingClientRect().height));
  return { W: innerWidth, H: innerHeight, side: document.scrollingElement.scrollWidth - innerWidth, tabs: r(tabs), inBar: !!(tabs && bar && bar.contains(tabs)),
           tabsPos: tabs ? getComputedStyle(tabs).position : null, bar: r(bar), view: r(view), links, zoom: getComputedStyle(document.body).zoom }; }"""


TODAY_COLS_JS = r"""() => { const q = s => document.querySelector(s), R = e => e.getBoundingClientRect();
  const m = q('.today-main'), s = q('.today-side'), g = q('.greet-row'), v = q('#view'); if (!m || !s || !g) return null;
  const a = R(m), b = R(s), cs = getComputedStyle(v), go = q('#view .today-plan .go-next');
  const first = s.querySelector('#notice > *') || s.querySelector('.section'), ft = first ? R(first).top : b.top;
  return { two: b.left >= a.right - 1 && Math.abs(ft - a.top) <= 2, sideTop: Math.round(ft), main: [Math.round(a.left), Math.round(a.right)], side: [Math.round(b.left), Math.round(b.right), Math.round(b.top)],
           mainBottom: Math.round(a.bottom), greet: Math.round(R(g).width), inner: Math.round(R(v).width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)),
           goBottom: go ? Math.round(R(go).bottom) : null, H: innerHeight }; }"""


def devices_run(pw):
    """Every size a learner uses (B8's ui-audit/devices/plan.md, the user's picks 2026-12-01 and 2026-12-09): under 600
    wide or wider than 7:4 the phone's bottom tabs; 600 to 959 wide and not wider than 7:4 (an opened fold, an iPad upright) the tabs in a row
    in the top bar and the page in a column of 736 in the middle (我的: a list and a column beside it, the whole width);
    from 960 the bar a column down the left and the page beside it; from 2200 everything 1.15 times as large. Nothing wider than the screen anywhere."""
    dev = 'devices'
    browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
    pages = ['#/', '#/practice', '#/cards', '#/me', '#/library', f'#/m/{PID}/read', f'#/m/{PID}/listen']
    try:
        for name, (w, h, touch) in DEVICE_SIZES.items():
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, device_scale_factor=1, locale='zh-CN')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
            pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
            pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
            bad_side, bad_nav, bad_col = [], [], []
            for p in pages:
                go(pg, p); pg.wait_for_timeout(200)
                m = pg.evaluate(DEVICE_JS)
                if m['side'] > 0: bad_side.append((p, m['side']))
                if 600 <= w < 960 and w <= h * 1.75:  # the tabs in the top bar (B8's shell, the user 2026-12-09)
                    if not (m['inBar'] and m['tabs'] and m['tabs'][1] < 80 and abs(m['tabs'][0] + m['tabs'][2] / 2 - w / 2) <= 2): bad_nav.append((p, m['tabs'], m['inBar']))
                    # 我的 there is a list and the row tapped open beside it, across the whole width (平板第 5 批, 99-zz-tablet-b5.css)
                    if not ((m['view'][2] <= 736 or p == '#/me') and abs(m['view'][0] - (w - m['view'][0] - m['view'][2])) <= 2): bad_col.append((p, m['view']))
                elif w < 960:
                    if not (m['tabsPos'] == 'fixed' and not m['inBar'] and m['tabs'] and m['tabs'][1] + m['tabs'][3] >= h - 1): bad_nav.append((p, m['tabs'], m['tabsPos']))
                    if w >= 600 and not (m['view'][2] <= 640 and abs(m['view'][0] - (w - m['view'][0] - m['view'][2])) <= 2): bad_col.append((p, m['view']))
                else:
                    z = 1.15 if w >= 2200 else 1
                    if not (m['inBar'] and m['bar'][0] == 0 and abs(m['bar'][2] - 208 * z) <= 2 and m['bar'][3] >= h - 2 and m['view'][0] >= m['bar'][2]): bad_nav.append((p, m['bar'], m['view']))
                if p == '#/' and touch and min(m['links'] or [0]) < 44: bad_nav.append(('tab height', m['links']))
            check(dev, f'{name} ({w}×{h}): nothing wider than the screen on {len(pages)} pages', not bad_side, bad_side)
            top = 600 <= w < 960 and w <= h * 1.75
            check(dev, f'{name}: the tabs where they belong ({"a row in the middle of the top bar, 44 high" if top else "bottom, 44 high" if w < 960 else "a column down the left, the page beside it"})', not bad_nav, bad_nav[:3])
            if 600 <= w < 960:
                check(dev, f'{name}: the page in a column of at most {736 if top else 640} in the middle', not bad_col, bad_col[:3])
            if w >= 2200:
                check(dev, f'{name}: 1.15 times as large', pg.evaluate('getComputedStyle(document.body).zoom') in ('1.15', 1.15), pg.evaluate('getComputedStyle(document.body).zoom'))
            go(pg, '#/'); pg.wait_for_timeout(300); pg.screenshot(path=str(OUT / f'devices-{name}-today.png'))
            # 今日 (列表 with a plan): from 1200 two columns, 这周 and the plan on the left, 也可以读 on the right, the greeting
            # across both (the user's pick, B1's terms); narrower one column, 也可以读 under the plan as on a phone
            t = pg.evaluate(TODAY_COLS_JS)
            if t is None:
                check(dev, f'{name}: 今日 shows the plan in 列表', False, 'no .today-main / .today-side')
            elif w >= 1200:
                check(dev, f'{name}: 今日 in two columns: the plan on the left, 也可以读 on the right, the greeting across both, the plan\'s button on the first screen',
                      t['two'] and t['greet'] >= t['inner'] - 8 and abs(t['side'][1] - t['main'][0] - t['inner']) <= 8 and t['goBottom'] is not None and t['goBottom'] <= t['H'], t)
            else:
                check(dev, f'{name}: 今日 in one column, 也可以读 under the plan', not t['two'] and t['side'][2] >= t['mainBottom'], t)
            if name == 'w320':
                # 「目标 4 天」「正确率 74%」: a number never on another line than the word beside it (B8's audit, 10)
                nb = pg.evaluate("""() => { const out = []; document.querySelectorAll('#weekCard .tv-hd b, #weekCard .tv-sub').forEach(el => {
                    const t = el.firstChild; if (!t || t.nodeType !== 3 || !el.getClientRects().length) return; const re = /.\u00a0\d+(?:%|\u00a0.)?|目标|正确率|学了|记住|学完|新词/g; let mm;
                    while ((mm = re.exec(t.textContent))) { const r = document.createRange(); r.setStart(t, mm.index); r.setEnd(t, mm.index + mm[0].length); out.push([mm[0], r.getClientRects().length]); } }); return out; }""")
                check(dev, 'w320: 这周\'s numbers stay on one line with their words, and no word is split (目标 4 天, 正确率 74%)', bool(nb) and all(n == 1 for _, n in nb), nb)
                # the same card in English (a learner with the English interface): nothing sticks out of it
                ectx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, device_scale_factor=1, locale='zh-CN')
                ectx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['english']['token'], 'url': BASE}])
                epg = ectx.new_page(); epg.goto(BASE + '/#/', wait_until='networkidle'); settle(epg); epg.wait_for_timeout(300)
                en = epg.evaluate("""() => { const c = document.getElementById('weekCard'); if (!c) return null; const b = c.getBoundingClientRect();
                    return { lang: document.documentElement.lang, out: [...c.querySelectorAll('b, .tv-sub')].filter(e => e.getClientRects().length).map(e => Math.round(e.getBoundingClientRect().right - b.right)).filter(x => x > 0),
                             side: document.scrollingElement.scrollWidth - innerWidth, text: c.querySelector('.tv-hd b').textContent }; }""")
                if en:
                    check(dev, 'w320 in English: 这周 stays inside its card, nothing wider than the screen', en['lang'] == 'en' and not en['out'] and en['side'] <= 0, en)
                ectx.close()
            # 我的 and 单词: from 1200 two columns (who and progress | settings; 今天要背 | tools and the list), narrower one
            for hsh, a_sel, b_sel, label in (('#/me', '.me-main', '.me-side', '我的'), ('#/cards', '.vtoday', '#listSlot', '单词')):
                go(pg, hsh); pg.wait_for_timeout(300)
                c = pg.evaluate("""([a, b]) => { const x = document.querySelector(a), y = document.querySelector(b); if (!x || !y) return null;
                    const r = x.getBoundingClientRect(), q = y.getBoundingClientRect();
                    return { a: [Math.round(r.left), Math.round(r.right), Math.round(r.top), Math.round(r.bottom)], b: [Math.round(q.left), Math.round(q.right), Math.round(q.top)] }; }""", [a_sel, b_sel])
                if c is None:
                    check(dev, f'{name}: {label} has {a_sel} and {b_sel}', False, None); continue
                two = c['b'][0] >= c['a'][1] - 1
                if label == '我的' and (top or (w >= 960 and touch)):
                    # a tablet, upright and sideways (平板第 5 批): who, progress and settings one list on the left, the row tapped open on the right
                    pane = pg.evaluate("() => { const p = document.getElementById('mePane'), r = p.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.width), !!p.firstChild, document.querySelectorAll('.me-cols .me-on').length]; }")
                    check(dev, f'{name}: {label} a list on the left, the row tapped open in a wider column on the right',
                          not two and c['b'][2] >= c['a'][3] - 1 and pane[0] >= c['a'][1] and pane[1] > c['a'][1] - c['a'][0] and pane[2] and pane[3] == 1, (c, pane))
                    pg.screenshot(path=str(OUT / f'devices-{name}-{hsh.strip("#/")}.png'))
                elif w >= 1200:
                    check(dev, f'{name}: {label} in two columns ({a_sel} on the left, {b_sel} on the right)', two, c)
                    pg.screenshot(path=str(OUT / f'devices-{name}-{hsh.strip("#/")}.png'))
                else:
                    check(dev, f'{name}: {label} in one column', not two and c['b'][2] >= c['a'][3] - 1, c)
            check(dev, f'{name}: no script errors', not errs, errs[:3])
            ctx.close()
        # 复习: on a touch screen the three buttons at the bottom of the screen whatever its width (they went up under the
        # word from 760 before); with a mouse the card in the middle of the page and the word larger; 简 | 详 44 across
        for name in ('fold-884', 'laptop'):
            w, h, touch = DEVICE_SIZES[name]
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, locale='zh-CN')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['guide']['token'], 'url': BASE}])
            pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
            go(pg, '#/review'); pg.wait_for_timeout(500)
            rv = pg.evaluate("""() => { const a = document.querySelector('.review .ractions'), wd = document.querySelector('.review .wordbig');
                if (!a || !wd) return null; const ar = a.getBoundingClientRect(), wr = wd.getBoundingClientRect();
                const vt = [...document.querySelectorAll('#vmode button')].map(b => { const r = b.getBoundingClientRect(), x = getComputedStyle(b, '::after');
                  return Math.round(r.width - (parseFloat(x.left) || 0) - (parseFloat(x.right) || 0)); });
                return { btnBottom: Math.round(ar.bottom), wordMid: Math.round(wr.top + wr.height / 2), wordSize: parseFloat(getComputedStyle(wd).fontSize), vt, H: innerHeight }; }""")
            if rv is None:
                check(dev, f'{name}: 复习 has a word card to show', False, 'no .ractions / .wordbig on #/review')
            elif touch:
                check(dev, f'{name}: 复习\'s three buttons at the bottom of the screen (thumbs), 简 | 详 44 across',
                      rv['btnBottom'] >= rv['H'] - 40 and rv['btnBottom'] <= rv['H'] and min(rv['vt'] or [0]) >= 44, rv)
            else:
                # the owner's rules (2026-11-25/26): the word in one place at the top on both sides and from card to card,
                # the buttons in one place on both sides; here they are not in the top corner of an empty screen either
                spot = "(() => { const a = document.querySelector('.review .ractions .choice'), w = document.querySelector('.review .wordbig'); return a && w ? [Math.round(w.getBoundingClientRect().top), Math.round(a.getBoundingClientRect().top)] : null; })()"
                front = pg.evaluate(spot); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(500)
                back = pg.evaluate(spot); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(600)
                nxt = pg.evaluate(spot)
                same = bool(front and back and nxt) and abs(front[0] - back[0]) <= 2 and abs(front[0] - nxt[0]) <= 2 and abs(front[1] - back[1]) <= 2
                check(dev, f'{name}: 复习 with a mouse: the word larger and in one place (front, back, next card), the buttons in one place, on the screen',
                      rv['wordSize'] >= 54 and rv['btnBottom'] <= rv['H'] and rv['btnBottom'] >= 0.6 * rv['H'] and same, (rv, front, back, nxt))
            pg.screenshot(path=str(OUT / f'devices-{name}-review.png')); ctx.close()
        # 测词汇量 with a mouse on a laptop: its two buttons at the foot of the window as on a phone (F3's audit, G)
        w, h, touch = DEVICE_SIZES['laptop']
        ctx = browser.new_context(viewport={'width': w, 'height': h}, locale='zh-CN')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
        go(pg, '#/vocab/test'); pg.wait_for_timeout(500)
        vt = pg.evaluate("(() => { const c = document.querySelector('.review.vtest .choice'); return c ? [Math.round(c.getBoundingClientRect().bottom), innerHeight] : null; })()")
        check(dev, 'laptop: 测词汇量\'s buttons at the foot of the window', bool(vt) and vt[0] >= vt[1] - 90 and vt[0] <= vt[1], vt)
        pg.screenshot(path=str(OUT / 'devices-laptop-vtest.png')); ctx.close()
        # 详 cards: the word marked in an example sentence as wide as the word (+ its 3 px each side), not a 4 em box that
        # spilled over the next word on short words like off, a, to (the user's report, 2026-12-01; light and dark)
        for name, theme in (('w320', 'light'), ('laptop', 'dark')):
            w, h, touch = DEVICE_SIZES[name]
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, locale='zh-CN', color_scheme=theme)
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['guide']['token'], 'url': BASE}])
            pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
            go(pg, '#/review'); pg.wait_for_timeout(500)
            if pg.is_visible('#vmode [data-v="detailed"]'): pg.click('#vmode [data-v="detailed"]'); pg.wait_for_timeout(400)
            pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(600)
            marks = pg.evaluate("""() => [...document.querySelectorAll('.review .gap.open')].filter(e => e.getClientRects().length).map(e => {
                const r = document.createRange(); r.selectNodeContents(e); const t = r.getBoundingClientRect().width;
                return [e.textContent, Math.round(e.getBoundingClientRect().width - t)]; })""")
            check(dev, f'{name} {theme}: 详 card: each word marked in a sentence is as wide as the word (≤ 10 px more)',
                  bool(marks) and max(x[1] for x in marks) <= 10, marks)
            pg.screenshot(path=str(OUT / f'devices-{name}-{theme}-marks.png')); ctx.close()
        # a word looked up from 1200 wide: a panel on the right, the text beside it (no dimming, the page not locked); with
        # 伴读 going the player stays on the screen clear of the panel (B3's rule: the reading stops at that sentence, the
        # bar says so); on 听 the last line is not under the docked player
        for name in ('laptop', 'fhd'):
            w, h, touch = DEVICE_SIZES[name]
            ctx = browser.new_context(viewport={'width': w, 'height': h}, locale='zh-CN')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
            pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
            go(pg, f'#/m/{PID}/read'); pg.wait_for_selector('#reader .w', timeout=8000); pg.wait_for_timeout(300)
            # 本篇词汇 in the column on the right while no word is looked up; on a laptop the text starts high enough (the
            # header is shorter under 860 high; it began half way down before, B8's audit item 5)
            SIDE_JS = """() => { const s = document.getElementById('studySide'), r = document.getElementById('reader') || document.querySelector('#pane');
                if (!s || !s.getClientRects().length) return { shown: false, cls: document.body.classList.contains('side-aside') };
                const b = s.getBoundingClientRect(), t = r.getBoundingClientRect();
                return { shown: true, side: [Math.round(b.left), Math.round(b.right)], rows: s.querySelectorAll('.ss-row').length, text: [Math.round(t.right), Math.round(t.top)] }; }"""
            a = pg.evaluate(SIDE_JS)
            check(dev, f'{name}: 读 has 本篇词汇 in a column on the right, the text beside it',
                  a['shown'] and a['rows'] > 0 and abs(a['side'][1] - (w - 24)) <= 2 and a['text'][0] <= a['side'][0], a)
            if name == 'laptop':
                check(dev, 'laptop 1366×768: 读\'s text starts in the top 42 % of the screen', a['shown'] and a['text'][1] <= h * 0.42, a)
            pg.screenshot(path=str(OUT / f'devices-{name}-read-side.png'))
            if pg.is_visible('#readAlong'):
                pg.click('#readAlong'); pg.wait_for_timeout(900)
            pg.evaluate("document.querySelector('#reader .w').scrollIntoView({ block: 'center' })")
            pg.click('#reader .w'); pg.wait_for_timeout(1200)
            p = pg.evaluate("""() => { const sh = document.getElementById('sheet'), c = document.getElementById('sheetCard'), r = document.getElementById('reader');
                const R = e => { const b = e.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top), Math.round(b.right), Math.round(b.bottom)]; };
                const mp = [...document.querySelectorAll('.mini-player')].find(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');
                return { side: sh.classList.contains('side'), open: !sh.hidden, card: R(c), reader: R(r), scrim: getComputedStyle(document.querySelector('#sheet .sheet-scrim')).display,
                         locked: document.body.classList.contains('sheet-open'), modal: c.getAttribute('aria-modal'), player: mp ? R(mp) : null }; }""")
            ok = p['open'] and p['side'] and abs(p['card'][2] - (w - 24)) <= 2 and p['reader'][2] <= p['card'][0] and p['scrim'] == 'none' and not p['locked'] and p['modal'] == 'false'
            check(dev, f'{name}: a word looked up opens in a panel on the right, the text beside it, no dimming', ok, p)
            if p['player']:
                pl, cd = p['player'], p['card']
                check(dev, f'{name}: with 伴读 going, the player stays on the screen and clear of the panel',
                      pl[2] <= cd[0] and pl[3] <= h and pl[0] >= 0, p)
            pg.screenshot(path=str(OUT / f'devices-{name}-lookup.png'))
            pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
            check(dev, f'{name}: Escape closes the panel and the text has the page again', pg.evaluate("document.getElementById('sheet').hidden && !document.body.classList.contains('side-sheet')"))
            a = pg.evaluate(SIDE_JS)
            check(dev, f'{name}: the panel closed, 本篇词汇 is back', a['shown'] and a['rows'] > 0, a)
            pg.click('#studySide .ss-row'); pg.wait_for_timeout(1200)
            check(dev, f'{name}: a word in 本篇词汇 opens its entry in the same column',
                  pg.evaluate("!document.getElementById('sheet').hidden && document.getElementById('sheet').classList.contains('side')"))
            pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
            go(pg, f'#/m/{PID}/check'); pg.wait_for_timeout(800)
            a = pg.evaluate(SIDE_JS)
            check(dev, f'{name}: 理解 has no column on the right', not a['shown'] and not a['cls'], a)
            go(pg, f'#/m/{PID}/listen')
            if pg.is_visible('#view [data-mode="listen"]'): pg.click('#view [data-mode="listen"]')
            pg.wait_for_selector('#playAll', timeout=8000); pg.click('#playAll'); pg.wait_for_timeout(900)
            pg.evaluate('window.scrollTo(0, document.scrollingElement.scrollHeight)'); pg.wait_for_timeout(400)
            last = pg.evaluate("""() => { const ls = [...document.querySelectorAll('.line')].filter(e => e.getClientRects().length), mp = document.querySelector('.mini-player.docked');
                if (!ls.length || !mp || !mp.getClientRects().length) return null; return [Math.round(ls[ls.length - 1].getBoundingClientRect().bottom), Math.round(mp.getBoundingClientRect().top)]; }""")
            if last:
                check(dev, f'{name}: 听 scrolled to the end: the last line above the docked player', last[0] <= last[1] + 1, last)
            a = pg.evaluate(SIDE_JS)
            check(dev, f'{name}: 听 has 本篇词汇 on the right too', a['shown'] and a['rows'] > 0, a)
            go(pg, '#/'); pg.wait_for_timeout(800)
            check(dev, f'{name}: 今日 has the page back (no room kept on the right)', not pg.evaluate("document.body.classList.contains('side-aside') || !!document.getElementById('studySide')"))
            ctx.close()
        # 听 and 读 on a tablet sideways (B8, 「按建议做」 2026-12-09): the left column folds to icons (88 px), the column on the right
        # with 本篇词汇 (also under 1200: an iPad 11" is 1194), a word opens in it; turned upright the open word becomes the usual
        # sheet and nothing overflows; 今日 has the same column of icons (every page since B8's tablet shell); a mouse on a laptop
        # keeps the full column on 读
        for (w, h) in ((1194, 834), (1080, 810), (1366, 1024)):
            name = f'ipad-{w}'
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, locale='zh-CN')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
            pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
            bw0 = pg.evaluate("Math.round(document.getElementById('bar').getBoundingClientRect().width)")
            check(dev, f'{name}: 今日 has the column of icons too (88 px)', bw0 == 88, bw0)
            go(pg, f'#/m/{PID}/read'); pg.wait_for_selector('#reader .w', timeout=8000); pg.wait_for_timeout(400)
            T = pg.evaluate("""() => { const R = e => { e = typeof e === 'string' ? document.querySelector(e) : e; if (!e) return null; const b = e.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.right), Math.round(b.top), Math.round(b.bottom)]; };
                const tabs = [...document.querySelectorAll('.tabs a')].map(a => R(a)), s = document.getElementById('studySide');
                return { bar: R('#bar'), side: s && s.getClientRects().length ? R(s) : null, text: R('#reader'), tabs, over: document.documentElement.scrollWidth > innerWidth,
                         label: getComputedStyle(document.querySelector('.tabs a span')).fontSize, brandText: getComputedStyle(document.querySelector('.bar .brand span')).display }; }""")
            check(dev, f'{name}: 读 folds the left column to icons (88 px, tabs inside it, 60 px to tap)',
                  T['bar'][1] == 88 and all(t[0] >= 0 and t[1] <= 88 and t[3] - t[2] >= 56 for t in T['tabs']) and T['brandText'] == 'none', T)
            check(dev, f'{name}: 读 has 本篇词汇 on the right (24 px from the edge), the text between, nothing overflows',
                  T['side'] and abs(T['side'][1] - (w - 24)) <= 2 and T['text'][1] <= T['side'][0] and T['text'][0] >= 88 and not T['over'], T)
            check(dev, f'{name}: 读\'s text is at least 560 px wide', T['text'][1] - T['text'][0] >= 560, T['text'])
            pg.screenshot(path=str(OUT / f'devices-{name}-read-rail.png'))
            pg.click('#reader .w'); pg.wait_for_timeout(1200)
            check(dev, f'{name}: a word opens in the column on the right, no dimming',
                  pg.evaluate("(() => { const sh = document.getElementById('sheet'); return !sh.hidden && sh.classList.contains('side') && !document.body.classList.contains('sheet-open'); })()"))
            if w == 1194:
                pg.set_viewport_size({'width': 834, 'height': 1194}); pg.wait_for_timeout(900)
                U = pg.evaluate("""() => { const sh = document.getElementById('sheet'); return { open: !sh.hidden, side: sh.classList.contains('side'), locked: document.body.classList.contains('sheet-open'),
                    sideSheet: document.body.classList.contains('side-sheet'), over: document.documentElement.scrollWidth > innerWidth, bar: Math.round(document.getElementById('bar').getBoundingClientRect().width) }; }""")
                check(dev, f'{name}: turned upright, the open word is the usual sheet (nothing lost, nothing left half laid out)',
                      U['open'] and not U['side'] and U['locked'] and not U['sideSheet'] and not U['over'], U)
                pg.screenshot(path=str(OUT / f'devices-{name}-read-upright.png'))
                pg.set_viewport_size({'width': w, 'height': h}); pg.wait_for_timeout(600)
                pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
                pg.evaluate("window.scrollTo(0, 170); window.dispatchEvent(new Event('scroll'))"); pg.wait_for_timeout(300)
                y0 = pg.evaluate("(() => { const e = document.querySelector('#view [data-si]'); return Math.round(e.getBoundingClientRect().top); })()")
                pg.set_viewport_size({'width': 1180, 'height': 820}); pg.wait_for_timeout(700)
                y1 = pg.evaluate("(() => { const e = document.querySelector('#view [data-si]'); return Math.round(e.getBoundingClientRect().top); })()")
                check(dev, f'{name}: after a resize the line at the top of the screen is still there (±40 px)', abs(y1 - y0) <= 40, [y0, y1])
            go(pg, f'#/m/{PID}/listen'); pg.wait_for_timeout(900)
            L = pg.evaluate("(() => { const s = document.getElementById('studySide'); return { bar: Math.round(document.getElementById('bar').getBoundingClientRect().width), side: !!(s && s.getClientRects().length) }; })()")
            check(dev, f'{name}: 听 has the folded column and 本篇词汇 too', L['bar'] <= 90 and L['side'], L)
            go(pg, '#/'); pg.wait_for_timeout(800)
            bw1 = pg.evaluate("Math.round(document.getElementById('bar').getBoundingClientRect().width)")
            check(dev, f'{name}: back on 今日 the column of icons stays (88 px)', bw1 == 88, bw1)
            ctx.close()
        ctx = browser.new_context(viewport={'width': 1366, 'height': 1024}, locale='zh-CN')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.goto(BASE + f'/#/m/{PID}/read', wait_until='networkidle'); pg.wait_for_selector('#reader .w', timeout=8000); pg.wait_for_timeout(400)
        bw = pg.evaluate("Math.round(document.getElementById('bar').getBoundingClientRect().width)")
        check(dev, 'a mouse at 1366: 读 keeps the full left column (208 px), as before', bw >= 200, bw); ctx.close()
        # the tablet shell (B8, 2026-12-09; the user approved the design, upright pick A). Sideways: the column of icons on every
        # page, 查词 and 收起 at its foot; 收起 / ⌘\ folds it, the corner button brings it back, the choice is kept; 复习 has no
        # column; ⌘K opens 查词 with the cursor in its box; in Flow's app Esc goes back like 返回. Upright: the tabs in a row in the
        # middle of the top bar, 查词 on the right, nothing at the bottom (the player near the bottom edge); the chosen tab stands
        # out in dark mode too; English fits. An opened fold and a narrow window have the same top row (the user 2026-12-09); a
        # phone, upright or sideways, keeps the bottom tabs.
        SHELL_JS = """() => { const R = e => { e = typeof e === 'string' ? document.querySelector(e) : e; if (!e || !e.getClientRects().length) return null; const b = e.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top), Math.round(b.right), Math.round(b.bottom)]; };
            const t = document.querySelector('.tabs'), on = t.querySelector('[aria-current=page]'), mp = [...document.querySelectorAll('.mini-player')].find(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');
            return { bar: R('#bar'), inBar: t.parentElement.id === 'bar', row: R(t), tabs: [...t.querySelectorAll('a')].map(R), find: R('.bar-find'), fold: R('.bar-fold'), show: R('#railShow'), brand: R('.bar .brand'),
                     padL: parseFloat(getComputedStyle(document.body).paddingLeft), padB: parseFloat(getComputedStyle(document.body).paddingBottom), over: document.documentElement.scrollWidth > innerWidth,
                     bg: [getComputedStyle(t).backgroundColor, on ? getComputedStyle(on).backgroundColor : ''], player: mp ? R(mp) : null }; }"""
        for (w, h) in ((1180, 820), (1133, 744)):
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, locale='zh-CN')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
            pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
            for hsh in ('#/', '#/practice', '#/me'):
                go(pg, hsh); pg.wait_for_timeout(500)
                T = pg.evaluate(SHELL_JS)
                check(dev, f'ipad {w}×{h} {hsh}: the column of icons (88), five tabs 60 high, 查词 and 收起 at its foot, nothing overflows',
                      bool(T['bar']) and T['bar'][2] == 88 and T['inBar'] and all(t and t[3] - t[1] >= 56 and t[2] <= 88 for t in T['tabs']) and bool(T['find']) and bool(T['fold'])
                      and T['fold'][3] <= h and T['find'][1] > T['tabs'][-1][3] and T['padL'] == 88 and not T['over'], T)
            pg.screenshot(path=str(OUT / f'devices-ipad-{w}-shell.png'))
            if w == 1180:
                pg.tap('#railFold'); pg.wait_for_timeout(300)
                T = pg.evaluate(SHELL_JS)
                check(dev, 'ipad sideways: 收起 folds the column away, the page takes the width, a button at the bottom left brings it back',
                      not T['bar'] and T['padL'] == 0 and bool(T['show']) and T['show'][0] <= 24 and T['show'][3] >= h - 24 and not T['over'], T)
                pg.screenshot(path=str(OUT / 'devices-ipad-rail-off.png'))
                pg.reload(wait_until='networkidle'); settle(pg)
                check(dev, 'ipad sideways: folded stays folded when opened again', pg.evaluate(SHELL_JS)['bar'] is None)
                go(pg, f'#/m/{PID}/listen')
                if pg.is_visible('#view [data-mode="listen"]'): pg.click('#view [data-mode="listen"]')
                pg.wait_for_selector('#playAll', timeout=8000); pg.click('#playAll'); pg.wait_for_timeout(900)
                T = pg.evaluate(SHELL_JS)
                check(dev, 'ipad sideways, folded: 听\'s player keeps clear of the button that brings the column back',
                      bool(T['player']) and bool(T['show']) and T['player'][0] >= T['show'][2] + 8, [T['player'], T['show']])
                pg.screenshot(path=str(OUT / 'devices-ipad-rail-off-listen.png'))
                go(pg, '#/'); pg.wait_for_timeout(500)
                pg.tap('#railShow'); pg.wait_for_timeout(300)
                check(dev, 'ipad sideways: the corner button brings the column back', (pg.evaluate(SHELL_JS)['bar'] or [0, 0, 0])[2] == 88)
                pg.keyboard.press('Meta+Backslash'); pg.wait_for_timeout(300); a = pg.evaluate(SHELL_JS)['bar']
                pg.keyboard.press('Meta+Backslash'); pg.wait_for_timeout(300); b = pg.evaluate(SHELL_JS)['bar']
                check(dev, 'ipad sideways: ⌘\\ folds the column and brings it back', a is None and bool(b) and b[2] == 88, [a, b])
                go(pg, '#/review'); pg.wait_for_timeout(800)
                check(dev, 'ipad sideways: 复习 has no column', pg.evaluate(SHELL_JS)['bar'] is None)
                go(pg, '#/'); pg.wait_for_timeout(500)
                pg.keyboard.press('Meta+k'); pg.wait_for_timeout(1200); pg.keyboard.type('apple'); pg.wait_for_timeout(200)
                check(dev, 'ipad with a keyboard: ⌘K opens 查词 with the cursor in its box',
                      pg.evaluate("location.hash === '#/lookup' && document.querySelector('.lk-in').value === 'apple'"))
                go(pg, '#/lookup/apple'); pg.wait_for_timeout(1200); pg.keyboard.press('Meta+k'); pg.wait_for_timeout(300)
                check(dev, 'ipad with a keyboard: ⌘K on a word looked up keeps it and puts the cursor in the box',
                      pg.evaluate("location.hash === '#/lookup/apple' && document.activeElement === document.querySelector('#view .lk-in')"), pg.evaluate('location.hash'))
            ctx.close()
        ctx = browser.new_context(viewport={'width': 1180, 'height': 820}, is_mobile=True, has_touch=True, locale='zh-CN',
                                  user_agent='Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 FlowiOS/1.3')
        ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
        pg = ctx.new_page(); pg.goto(BASE + '/#/practice', wait_until='networkidle'); settle(pg)
        go(pg, f'#/m/{PID}/read'); pg.wait_for_selector('#reader .w', timeout=8000); pg.wait_for_timeout(400)
        back = pg.evaluate("(b => !b.hidden && b.getClientRects().length > 0)(document.getElementById('backBtn'))")
        pg.keyboard.press('Escape'); pg.wait_for_timeout(900)
        check(dev, 'ipad in Flow\'s app: 返回 at the top of the column, Esc goes back like it', back and pg.evaluate('location.hash') == '#/practice', [back, pg.evaluate('location.hash')])
        pg.tap('#railFold'); pg.wait_for_timeout(300)
        go(pg, f'#/m/{PID}/read'); pg.wait_for_selector('#reader .w', timeout=8000); pg.wait_for_timeout(400)
        pg.keyboard.press('Escape'); pg.wait_for_timeout(900)
        check(dev, 'ipad in Flow\'s app, the column folded: Esc still goes back', pg.evaluate('location.hash') == '#/practice', pg.evaluate('location.hash'))
        ctx.close()
        for (w, h, theme, lang) in ((834, 1194, 'light', 'zh'), (744, 1133, 'dark', 'zh'), (820, 1180, 'light', 'en')):
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, locale='zh-CN', color_scheme=theme)
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
            me = CFG['learners']['phone']
            if lang == 'en':  # the account and this device both in English (as english_progress_walk), back to Chinese below
                ctx.request.post(BASE + '/api/next/lang', data={'lang': 'en'}, headers={'X-CSRF-Token': me['csrf']}); ctx.add_init_script(EN_ONCE)
            pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
            name = f'ipad upright {w}×{h} {theme}{" English" if lang == "en" else ""}'
            if lang == 'en':
                tabs = pg.evaluate("[...document.querySelectorAll('.tabs a span')].map(s => s.textContent.trim())")
                check(dev, f'{name}: the tabs are in English', not any(re.search(r'[\u4e00-\u9fff]', t) for t in tabs), tabs)
            for hsh in ('#/', '#/cards'):
                go(pg, hsh); pg.wait_for_timeout(500)
                T = pg.evaluate(SHELL_JS)
                mid = (T['row'][0] + T['row'][2]) / 2 if T['row'] else 0
                check(dev, f'{name} {hsh}: the tabs in a row in the middle of the top bar (44 to tap), 查词 on the right, nothing at the bottom',
                      bool(T['bar']) and T['inBar'] and T['bar'][3] - T['bar'][1] <= 76 and abs(mid - w / 2) <= 2 and all(t and t[3] - t[1] >= 44 for t in T['tabs'])
                      and bool(T['find']) and T['find'][2] >= w - 24 and T['row'][2] < T['find'][0] and T['row'][0] > T['brand'][2] and T['padB'] <= 40 and not T['fold'] and not T['over'], T)
                check(dev, f'{name} {hsh}: the chosen tab stands out from the row', T['bg'][0] != T['bg'][1], T['bg'])
            pg.screenshot(path=str(OUT / f'devices-upright-{w}-{theme}-{lang}.png'))
            if lang == 'zh' and theme == 'light':
                go(pg, f'#/m/{PID}/listen')
                if pg.is_visible('#view [data-mode="listen"]'): pg.click('#view [data-mode="listen"]')
                pg.wait_for_selector('#playAll', timeout=8000); pg.click('#playAll'); pg.wait_for_timeout(900)
                T = pg.evaluate(SHELL_JS)
                check(dev, f'{name}: 听\'s player sits near the bottom edge, not where the bottom tabs were', bool(T['player']) and h - T['player'][3] <= 40, T['player'])
                go(pg, '#/review'); pg.wait_for_timeout(800)
                check(dev, f'{name}: 复习 has no top bar', pg.evaluate(SHELL_JS)['bar'] is None)
            if lang == 'en':
                ctx.request.post(BASE + '/api/next/lang', data={'lang': 'zh'}, headers={'X-CSRF-Token': me['csrf']})
            ctx.close()
        for (name, w, h, touch, top) in (('fold-884', 884, 1104, True, True), ('fold-717', 717, 800, True, True), ('a window 800×900', 800, 900, False, True),
                                         ('a fold 640×700', 640, 700, True, True), ('a fold in an app with the keyboard up 717×420', 717, 420, True, True),
                                         ('a phone sideways 844×390', 844, 390, True, False), ('a small phone sideways 667×375', 667, 375, True, False), ('a phone 390×844', 390, 844, True, False)):
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, locale='zh-CN')
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['phone']['token'], 'url': BASE}])
            pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
            T = pg.evaluate(SHELL_JS)
            if top:
                mid = (T['row'][0] + T['row'][2]) / 2 if T['row'] else 0
                check(dev, f'{name}: the tabs in a row in the middle of the top bar, 查词 on the right, the logo on one line, nothing at the bottom',
                      T['inBar'] and abs(mid - w / 2) <= 2 and bool(T['find']) and T['row'][2] < T['find'][0] and T['row'][0] > T['brand'][2] and T['brand'][3] - T['brand'][1] <= 32
                      and T['padB'] <= 40 and not T['over'], T)
            else:
                check(dev, f'{name}: the bottom tabs, as before', not T['inBar'] and T['row'][3] == h and T['padB'] >= 50 and not T['find'], T)
            pg.screenshot(path=str(OUT / f'devices-shell-{w}x{h}.png'))
            ctx.close()
        # the first visit: on a phone its progress line in the middle of the top row (it had slid off the left edge); on a
        # wide screen the steps in a card in the middle, its progress line and 跳过 in it
        for name in ('w320', 'fold-884', 'laptop'):
            w, h, touch = DEVICE_SIZES[name]
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=touch, has_touch=touch, locale='zh-CN')
            pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); pg.wait_for_selector('.intro', timeout=8000); pg.wait_for_timeout(600)
            c = pg.evaluate("""() => { const i = document.querySelector('.intro').getBoundingClientRect(), p = document.querySelector('.intro-prog'), k = document.querySelector('.intro-skip');
                const inside = e => { if (!e) return true; const b = e.getBoundingClientRect(); return b.left >= i.left && b.right <= i.right && b.top >= i.top && b.bottom <= i.bottom; };
                const pb = p.getBoundingClientRect();
                return { card: [Math.round(i.left), Math.round(i.width)], inside: inside(p) && inside(k), mid: Math.round(pb.left + pb.width / 2 - (i.left + i.width / 2)) }; }""")
            if w >= 760:
                check(dev, f'{name}: the first visit is a card of 600 in the middle, its progress line and 跳过 inside it',
                      c['card'][1] == 600 and abs(c['card'][0] - (w - 600) / 2) <= 2 and c['inside'] and abs(c['mid']) <= 8, c)
            else:
                check(dev, f'{name}: the first visit\'s progress line in the middle of the top row, on the screen', c['inside'] and abs(c['mid']) <= 8, c)
            pg.screenshot(path=str(OUT / f'devices-{name}-intro.png')); ctx.close()
        # 内测版 in English (B8, 2026-12-15): the 「Beta」 mark by the logo lay under the row of tabs at 768 wide (7 px) and 700
        # (16 px), with 大字 or without. The mark is clear of the row and can be touched across its width; in Chinese the
        # name still stands beside the logo
        BETA = "new MutationObserver((m, o) => { if (document.documentElement) { document.documentElement.dataset.channel = 'beta'; o.disconnect(); } }).observe(document, {childList: true, subtree: true})"
        MARK = """() => { const p = document.querySelector('#bar .beta-pill'), t = document.querySelector('#bar .tabs').getBoundingClientRect(), b = p.getBoundingClientRect();
          return { mark: p.textContent, gap: Math.round(t.left - b.right), hit: [0.1, 0.5, 0.9].every(x => document.elementFromPoint(b.left + b.width * x, b.top + b.height / 2) === p),
                   name: [...document.querySelectorAll('#bar .brand span:not(.beta-pill)')].some(e => e.getClientRects().length > 0), look: document.documentElement.dataset.look, tz: getComputedStyle(document.documentElement).getPropertyValue('--tz').trim(), over: document.documentElement.scrollWidth - innerWidth }; }"""
        for w, h in ((700, 1000), (744, 1133), (768, 1024), (799, 1100), (820, 1180)):
            for en, big in ((True, True), (True, False), (False, True)):
                ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, locale='zh-CN', service_workers='block', bypass_csp=True)
                ctx.add_init_script(BETA)
                if en:
                    ctx.add_init_script(EN_ONCE)
                ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['english' if en else 'phone']['token'], 'url': BASE}])
                pg = ctx.new_page(); pg.goto(BASE + '/#/', wait_until='networkidle'); settle(pg)
                pg.evaluate("() => { const s = document.getElementById('sheet'); if (s && !s.hidden) { const x = s.querySelector('.sheet-x, [data-close]'); if (x) x.click(); } }"); pg.wait_for_timeout(400)
                if big:  # 显示 → 大字舒展, as 02-shell.js applyText() sets it
                    pg.evaluate("document.documentElement.dataset.look = 'big'"); pg.wait_for_timeout(200)
                m = pg.evaluate(MARK)
                check(dev, f'内测版 {w} wide, {"English" if en else "Chinese"}{", 大字" if big else ""}: the mark by the logo is clear of the row of tabs and can be touched'
                      + ('' if en and w < 800 else '; the name is beside the logo'),
                      m['mark'] == ('Beta' if en else '内测') and m['gap'] >= 4 and m['hit'] and m['over'] <= 0 and (m['name'] or (en and w < 800)) and (m['tz'] == '1.1') == big, m)
                if (w, en, big) == (768, True, True):
                    pg.screenshot(path=str(OUT / 'devices-beta-768-en-big.png'), clip={'x': 0, 'y': 0, 'width': w, 'height': 110})
                ctx.close()
        # 能力 at 280 wide (B8, 2026-12-15): 「和上次差不多」 beside a skill's number broke into three lines. One line, and the
        # bar it shares the row with keeps its length
        for w, en in ((280, False), (320, False), (280, True), (390, False)):
            ctx = browser.new_context(viewport={'width': w, 'height': 653}, is_mobile=True, has_touch=True, locale='zh-CN', service_workers='block', bypass_csp=True)
            if en:
                ctx.add_init_script(EN_ONCE)
            ctx.add_cookies([{'name': 'flow_session', 'value': CFG['learners']['english' if en else 'phone']['token'], 'url': BASE}])
            def same(route):
                j = route.fetch().json()
                for k, d in enumerate(j.get('dims', [])):
                    d.update(score=40 + 7 * k, prev_score=40 + 7 * k, change='same', level=d.get('level') or 'B1', assessed=d.get('assessed') or int(time.time()) - 5 * 86400)
                j['history'] = [{'scores': {d['id']: 38 + 7 * k for k, d in enumerate(j.get('dims', []))}}, {'scores': {d['id']: 40 + 7 * k for k, d in enumerate(j.get('dims', []))}}]
                route.fulfill(json=j)
            pg = ctx.new_page(); pg.route('**/api/next/radar', same)
            pg.goto(BASE + '/#/radar', wait_until='networkidle'); settle(pg); pg.wait_for_timeout(300)
            rows = pg.evaluate("""() => [...document.querySelectorAll('#view .radar-each .rbar')].filter(r => r.offsetParent !== null).map(r => { const s = r.querySelector('.tiny'), v = r.querySelector('.vbar');
              return s ? [Math.round(s.getBoundingClientRect().height / parseFloat(getComputedStyle(s).lineHeight)), Math.round(v.getBoundingClientRect().width), s.textContent] : null; })""")
            wide = pg.evaluate('document.documentElement.scrollWidth - innerWidth')
            check(dev, f'能力 {w} wide{", English" if en else ""}: 「和上次差不多」 on one line by each skill, its bar still 60 px or more, no sideways scroll',
                  len(rows) == 6 and all(r and r[0] == 1 and r[1] >= 60 for r in rows) and wide <= 0, (rows[:2], wide))
            if w == 280:
                pg.evaluate("document.querySelector('#view .radar-each').scrollIntoView()"); pg.screenshot(path=str(OUT / f'devices-radar-280{"-en" if en else ""}.png'))
            ctx.close()
    finally:
        browser.close()


def main():
    with sync_playwright() as pw:
        silent(pw)
        if not ONLY or 'about' in ONLY:
            try:
                about_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('about', 'run finished', False, traceback.format_exc()[-600:])
        for dev, opts in DEVICES.items():
            if ONLY and dev not in ONLY:
                continue
            try:
                run_device(pw, dev, opts)
            except Exception:
                check(dev, 'device run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'platforms' in ONLY:
            try:
                platform_run(pw)
            except Exception:
                check('platforms', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'wechat' in ONLY:
            try:
                wechat_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('wechat', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'ios-audio' in ONLY:
            try:
                ios_audio_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('ios-audio', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'app-audio' in ONLY:
            try:
                app_audio_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('app-audio', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'ux' in ONLY:
            try:
                ux_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('ux', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'learner' in ONLY:
            try:
                learner_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('learner', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'progress' in ONLY:
            try:
                progress_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('progress', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'swipe' in ONLY:
            try:
                swipe_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('swipe', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'recite' in ONLY:  # 背稿: its own group (UI share 2)
            try:
                browser = pw.chromium.launch(channel='chrome', headless='--headed' not in sys.argv)
                try:
                    recite_check(browser)
                finally:
                    browser.close()
            except Exception:
                print(traceback.format_exc())
                check('recite', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'listen-speak' in ONLY:
            try:
                listen_speak_run(pw)
            except ImportListenFailure as exc:
                check('listen-speak', 'run finished', False, str(exc))
            except Exception as exc:
                from playwright.sync_api import TimeoutError as BrowserTimeout, Error as BrowserError
                kind = 'timeout' if isinstance(exc, BrowserTimeout) else 'browser' if isinstance(exc, BrowserError) else 'assertion' if isinstance(exc, AssertionError) else 'other'
                line = next((n for frame, n in reversed(list(traceback.walk_tb(exc.__traceback__)))
                             if frame.f_code.co_filename == __file__), 0)
                check('listen-speak', 'run finished', False, f'stage=outer error={kind} line={line}')
        if not ONLY or 'home-app' in ONLY:
            try:
                home_app_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('home-app', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'start' in ONLY:
            try:
                start_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('start', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'sprint' in ONLY:
            try:
                sprint_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('sprint', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'review-side' in ONLY:
            try:
                review_side_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('review-side', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'shell' in ONLY:
            try:
                shell_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('shell', 'run finished', False, traceback.format_exc()[-600:])
            try:  # with the shell: the pages that take its whole screen or add a right column on a tablet sideways
                tablet_pages_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('tablet-pages', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'one-screen' in ONLY:
            try:
                one_screen_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('one-screen', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'backlog' in ONLY:
            try:
                backlog_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('backlog', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'trial-survey' in ONLY:
            try:
                trial_survey_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('trial-survey', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'updates' in ONLY:
            try:
                updates_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('updates', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'english' in ONLY:
            try:
                english_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('english', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'tour' in ONLY:
            try:
                tour_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('tour', 'run finished', False, traceback.format_exc()[-600:])
            try:
                english_progress_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('english', 'progress pages finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'privacy' in ONLY:
            try:
                privacy_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('privacy', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'class' in ONLY:
            try:
                class_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('class', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'wait' in ONLY:
            try:
                wait_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('wait', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'devices' in ONLY:
            try:
                devices_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('devices', 'run finished', False, traceback.format_exc()[-600:])
        if not ONLY or 'a11y' in ONLY:
            try:
                a11y_run(pw)
            except Exception:
                print(traceback.format_exc())
                check('a11y', 'run finished', False, traceback.format_exc()[-600:])
        for engine in ('chrome', 'webkit'):  # last: it takes the vocabulary test and answers review cards
            if not ONLY or 'layout' in ONLY or engine in ONLY:
                try:
                    layout_run(pw, engine)
                except Exception:
                    print(traceback.format_exc())
                    check('layout-' + engine, 'run finished', False, traceback.format_exc()[-600:])
    failed = [r for r in RESULTS if not r['ok']]
    (OUT / 'ui-report.json').write_text(json.dumps({'total': len(RESULTS), 'failed': failed, 'results': RESULTS}, ensure_ascii=False, indent=1))
    print(f'\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed; screenshots and ui-report.json in {OUT}')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
