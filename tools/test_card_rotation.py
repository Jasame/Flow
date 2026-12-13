"""Offline Chrome exercise of the real word review page. Run with Playwright and Chrome."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from quiet import silent

PUBLIC = Path(__file__).resolve().parents[1] / 'flow/public'
ORIGIN = 'http://localhost'
HTML = (PUBLIC / 'next.html').read_text().replace('__CHANNEL__', 'beta')
ASSETS = {f'/next.{ext}': ''.join(f.read_text() for f in sorted((PUBLIC / 'src/next').glob('*.' + ext)))
          for ext in ('js', 'css')}
IMAGE = '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512"><rect width="512" height="512" fill="green"/></svg>'
CARD = dict(id=1, text='internationalization', phonetic='/ˌɪntənæʃənəlaɪˈzeɪʃən/',
            meaning='n. 国际化；使产品、服务或软件适应不同语言、文字和地区习惯的过程',
            meaning_en='n. Designing a product so it can be adapted to different languages and cultures without changing its core design.',
            kind='word', mode='recognize', state='review', reps=2, extras=[], more={}, roots=[], examples=[])


LONG = dict(CARD, text='antidisestablishmentarianism',
            phonetic='/ˌæn.ti.dɪs.ɪˌstæb.lɪʃ.mənˈteə.ri.ə.nɪ.zəm/',
            meaning='n. 反对废除国教制度的主张；反对取消国教地位的政治立场',
            meaning_en='n. Opposition to removing the official status of a church established by the state.')
SIZES = [(320, 568), (568, 320), (320, 320), (390, 390), (480, 320), (520, 320), (568, 280),
         (480, 280), (519, 320), (639, 320), (640, 320), (667, 375), (844, 390), (512, 540),
         (600, 600), (720, 720), (1024, 768), (320, 568)]


def exercise(browser, lang, defs, pic, word):
    ctx = browser.new_context(viewport=dict(width=320, height=568), has_touch=True, is_mobile=True,
                              reduced_motion='reduce', service_workers='block', offline=True)
    errors, grades = [], []
    session = dict(word_img=True, user=dict(id=1, name='Synthetic', age='18+', storage='ok', terms='ok'))
    prefs = dict(look='big', def_lang=defs, lang=lang)
    card = dict(word, image=dict(w=word['text'], v='test') if pic else None)

    following = dict(CARD, id=2, text='worm', phonetic='/wɜːm/', meaning='蠕虫', meaning_en='a small soft animal')

    def respond(route):
        req = route.request
        if not req.url.startswith(ORIGIN + '/'):
            return route.abort()
        path = urlsplit(req.url).path
        if path == '/':
            return route.fulfill(content_type='text/html; charset=utf-8', body=HTML)
        if path in ASSETS:
            return route.fulfill(content_type='text/css' if path.endswith('css') else 'application/javascript', body=ASSETS[path])
        if path.startswith('/img/words/'):
            return route.fulfill(content_type='image/svg+xml', body=IMAGE)
        if path == '/api/next/review' and req.method == 'POST':
            grades.append(req.post_data_json)
            return route.fulfill(json=dict(card=card, due=1, new=0))
        if path.startswith('/api/'):
            return route.fulfill(json={
                '/api/next/home': dict(session=session, profile=dict(level='B1', **prefs), stats=dict(new=0, due=2)),
                '/api/next/tips': dict(seen=['beta-note', 'review-zones', 'review-zones-back', 'review-zones-tablet', 'swipe-tip']),
                '/api/session': session, '/api/next/prefs': dict(prefs=prefs),
                '/api/next/review': dict(items=[card, following], due=2, new=0),
            }.get(path, {}))
        route.abort()

    ctx.route('**/*', respond)
    ctx.add_init_script(f"""
      localStorage.setItem('flow-channel', JSON.stringify('beta'));
      localStorage.setItem('flow-lang', JSON.stringify('{lang}'));
      localStorage.setItem('flow-def-lang', JSON.stringify('{defs}'));
      localStorage.setItem('flow-next-text', JSON.stringify({{look:'big'}}));
      localStorage.setItem('flow-card-view-review','detailed');
    """)
    pg = ctx.new_page()
    pg.set_default_timeout(3500)
    pg.on('pageerror', lambda e: errors.append(str(e)))
    pg.goto(ORIGIN + '/#/review')
    pg.wait_for_selector('[data-claim=know]')
    pg.wait_for_function("document.documentElement.dataset.look === 'big'")
    assert pg.locator('html').get_attribute('lang').startswith(lang)
    pg.wait_for_function("!document.querySelector('#zoneGuide, #betaBar')")
    pg.evaluate('document.fonts.ready')
    pg.wait_for_timeout(225)
    assert pg.evaluate('''() => {''' + HIT + '''
      const claims = [...document.querySelectorAll('[data-claim]')];
      return claims.length === 3 && claims.every(hit) && hit(document.querySelector('#sayW'));
    }''')
    pg.tap('[data-claim=know]')
    pg.wait_for_selector('.mean-pos .def-en')
    assert bool(pg.locator('.def-both').count()) == (defs == 'both')
    if pic:
        pg.wait_for_function("document.querySelector('.wpic-hi')?.naturalWidth > 0")
    else:
        assert not pg.locator('.wpic').count()
    pg.evaluate("document.fonts.ready")
    pg.evaluate("window.originalPic = document.querySelector('.wpic-hi')")
    failures = []
    for w, h in SIZES:
        pg.set_viewport_size(dict(width=w, height=h))
        # fitWords runs 120 ms after resize. Test first-screen clearance separately from scroll reach.
        pg.wait_for_timeout(225)
        result = pg.evaluate(MEASURE)
        print(lang, defs, 'pic' if pic else 'plain', w, h, result['font'], result['imageGap'], result['senseGap'],
              result['overflow'], flush=True)
        if (result['imageGap'] < -1 or result['senseGap'] < -1 or result['overflow'] > 1
                or result['endGap'] < -1 or not result['controls'] or not result['stable']):
            failures.append((lang, defs, pic, w, h, result))
    assert not grades
    pg.tap('[data-rate=good]')
    pg.wait_for_function("document.querySelector('.wordbig')?.textContent.trim() === 'worm'")
    assert len(grades) == 1 and grades[0]['id'] == 1 and grades[0]['rating'] == 'good'
    assert not errors, errors
    ctx.close()
    return failures


HIT = """
  const hit = e => {
    const r = e.getBoundingClientRect();
    return r.width >= 44 && r.height >= 44 && r.left >= 0 && r.right <= innerWidth + 1 &&
      r.top >= 0 && r.bottom <= innerHeight + 1 && e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
  };
"""

MEASURE = """() => {""" + HIT + """
  scrollTo(0,0);
  const q = s => document.querySelector(s), box = e => e.getBoundingClientRect();
  const word = q('.wordbig'), rail = box(q('.ractions')), pic = q('.wpic-box');
  const range = document.createRange();
  range.selectNodeContents(q('.mean-a > span:not(.def-en)') || q('.def-en span:last-child'));
  const first = range.getClientRects()[0];
  const ipa = document.createRange();
  ipa.selectNodeContents(q('.ph').firstChild);
  const pronunciation = [...ipa.getClientRects()];
  const say = box(q('#sayW')), letters = box(q('.tapsay'));
  const separate = pronunciation.length && pronunciation.every(r =>
    r.left >= 0 && r.right <= say.left + 1 && r.bottom <= rail.top &&
    (r.left >= letters.right - 1 || r.top >= letters.bottom - 1));
  const grades = [...document.querySelectorAll('[data-rate]')];
  const result = {
    font: getComputedStyle(word).fontSize,
    overflow: Math.max(word.scrollWidth-word.clientWidth, document.documentElement.scrollWidth-innerWidth),
    imageGap: pic ? rail.top-box(pic).bottom : 0,
    senseGap: rail.top-first.bottom,
    stable: originalPic === q('.wpic-hi') && (!originalPic || originalPic.naturalWidth > 0),
    controls: separate && first.height > 0 && first.top >= box(q('.rhead')).bottom && hit(q('#sayW')) &&
      grades.length === 3 && grades.every(hit)
  };
  scrollTo(0,document.documentElement.scrollHeight);
  result.endGap = box(q('.ractions')).top-box(q('.def-en')).bottom;
  result.controls &&= grades.every(hit);
  scrollTo(0,0);
  return result;
}"""


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        chrome = pw.chromium.launch(channel='chrome', args=['--mute-audio', '--disable-background-networking'])
        failures = []
        for args in [('en', 'en', True, LONG), ('en', 'both', False, LONG),
                     ('zh', 'both', True, CARD), ('en', 'en', False, CARD)]:
            failures.extend(exercise(chrome, *args))
        chrome.close()
        assert not failures, failures
        print(f'{4 * len(SIZES)} rotation checks and four grades passed')
