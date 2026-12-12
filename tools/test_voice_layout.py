"""Run with python3 tools/test_voice_layout.py after tools/build_front.py.

Chrome touch layout with local assets and synthetic responses. No server or audio.
"""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from quiet import silent

PUBLIC = Path(__file__).resolve().parents[1] / 'flow' / 'public'
ORIGIN = 'http://localhost'
HOME = {'session': {'tts': True, 'user': {'id': 1, 'username': 'layout', 'storage': 'ok',
                                           'terms': 'ok', 'age': 'adult'}}}


def local(route):
    url = urlsplit(route.request.url)
    if url.netloc != 'localhost' or route.request.method != 'GET':
        return route.abort()
    if url.path == '/':
        html = (PUBLIC / 'next.html').read_text(encoding='utf-8')
        html = html.replace('__CHANNEL__', 'prod').replace('__ENGLISH_UI__', 'on')
        return route.fulfill(body=html, content_type='text/html')
    if url.path in ('/next.js', '/next.css', '/literata.woff2'):
        return route.fulfill(path=str(PUBLIC / url.path[1:]))
    if url.path == '/api/next/home':
        return route.fulfill(json=HOME)
    if url.path == '/api/next/meta':
        return route.fulfill(json={'levels': [], 'goals': []})
    if url.path == '/api/next/prefs':
        return route.fulfill(json={'prefs': {'look': 'big'}})
    return route.abort()


MEASURE = """() => {
  const pane = document.querySelector('#mePane'), cards = [...pane.querySelectorAll('.mv-card')];
  const rect = e => e.getBoundingClientRect();
  const lines = e => {
    const range = document.createRange();
    range.selectNodeContents(e);
    return [...range.getClientRects()].filter(r => r.width > 0);
  };
  const bad = [];
  const rows = new Set(cards.map(c => Math.round(rect(c).top)));
  if (rows.size !== (innerWidth >= 960 ? 1 : 2)) bad.push('grid rows');
  for (const c of cards) {
    const v = c.querySelector('[data-voice]'), t = c.querySelector('[data-try]');
    const marker = c.querySelector('.mv-now'), label = t.querySelector('span');
    const key = v.dataset.voice;
    if (c.scrollWidth > c.clientWidth + 1 || c.scrollHeight > c.clientHeight + 1)
      bad.push(key + ' overflow');
    if (lines(label).length !== 1) bad.push(key + ' split preview');
    if (lines(v).some(r => r.left < rect(c).left - 1 || r.right > rect(c).right + 1 ||
        r.bottom > (marker.offsetHeight ? rect(marker) : rect(t)).top + 1))
      bad.push(key + ' name overlap');
    if (marker.offsetHeight && rect(marker).bottom > rect(t).top + 1)
      bad.push(key + ' marker overlap');
    for (const b of [v, t]) {
      b.scrollIntoView({block:'center', behavior:'instant'});
      const r = rect(b);
      if (r.width < 56 || r.height < 56 ||
          !b.contains(document.elementFromPoint(r.left + r.width/2, r.top + r.height/2)))
        bad.push(key + ' target ' + b.className);
    }
  }
  if (cards.length !== 4 || cards.filter(c => c.querySelector('.mv-now').offsetHeight).length !== 1)
    bad.push('cards or active marker');
  if (pane.scrollWidth > pane.clientWidth + 1 || document.documentElement.scrollWidth > innerWidth)
    bad.push('horizontal overflow');
  return bad;
}"""


def run(browser, lang, theme):
    page = browser.new_page(viewport={'width': 600, 'height': 850}, is_mobile=True, has_touch=True,
                            service_workers='block', reduced_motion='reduce', color_scheme=theme)
    page.set_default_timeout(5000)
    page.route('**/*', local)
    page.add_init_script(f"""localStorage.setItem('flow-next-text', JSON.stringify({{look:'big'}}));
        localStorage.setItem('flow-lang', JSON.stringify('{lang}'));""")
    page.goto(ORIGIN + '/#/me')
    page.locator('#meVoice').tap()
    page.wait_for_selector('#mePane [data-try]')
    page.evaluate('document.fonts.ready')
    assert page.locator('[data-try] span').first.inner_text() == ('Listen' if lang == 'en' else '试听')
    assert page.locator('html').get_attribute('data-look') == 'big'
    failures = []
    for w, h in [(600, 850), (600, 350), (820, 1180), (960, 540), (960, 320),
                 (1024, 768), (1180, 820), (600, 850)]:
        page.set_viewport_size({'width': w, 'height': h})
        page.wait_for_timeout(250)
        bad = page.evaluate(MEASURE)
        if bad:
            failures.append((lang, theme, w, h, bad))
    # Stress both the long label and the marker without changing application data.
    for w, h in [(600, 400), (960, 540)]:
        page.set_viewport_size({'width': w, 'height': h})
        page.wait_for_timeout(250)
        page.evaluate("""() => {
          const cards = document.querySelector('.mv-cards');
          for (const [name, value] of [['body',22],['sub',20],['note',18]])
            cards.style.setProperty('--t-' + name, value + 'px');
          cards.querySelector('[data-voice]').textContent =
            document.documentElement.lang === 'en' ? 'American English · female voice' : '美式英语 · 自然朗读女声';
        }""")
        bad = page.evaluate(MEASURE)
        if bad:
            failures.append((lang, theme, w, h, 'large', bad))
    # Below the tablet breakpoint the same picker uses four chips, without preview keys.
    for w, h in [(599, 850), (568, 320), (320, 568)]:
        page.set_viewport_size({'width': w, 'height': h})
        page.wait_for_timeout(250)
        if not page.locator('#sheet [data-voice]').first.is_visible():
            page.locator('#meVoice').tap()
        page.wait_for_selector('#sheet [data-voice]')
        chips = page.locator('#sheet [data-voice]')
        assert chips.count() == 4 and not page.locator('#sheet [data-try]:visible').count()
        for chip in chips.all():
            chip.tap(trial=True)
        if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
            failures.append((lang, theme, w, h, 'sheet overflow'))
    page.close()
    return failures


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome')
        failures = [failure for lang in ('en', 'zh') for theme in ('light', 'dark')
                    for failure in run(browser, lang, theme)]
        browser.close()
    assert not failures, failures
    print('Voice cards: 52 layouts passed')
