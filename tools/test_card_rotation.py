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


def exercise(browser, lang, defs, pic, word, batch=2, remaining=0):
    ctx = browser.new_context(viewport=dict(width=320, height=568), has_touch=True, is_mobile=True,
                              reduced_motion='reduce', service_workers='block', offline=True)
    errors, grades = [], []
    session = dict(word_img=True, user=dict(id=1, name='Synthetic', age='18+', storage='ok', terms='ok'))
    prefs = dict(look='big', def_lang=defs, lang=lang)
    card = dict(word, image=dict(w=word['text'], v='test') if pic else None)

    following = dict(CARD, id=2, text='worm', phonetic='/wɜːm/', meaning='蠕虫', meaning_en='a small soft animal')

    items = [card, following] + [dict(following, id=i, text=f'test{i}') for i in range(3, batch+1)]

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
                '/api/next/home': dict(session=session, profile=dict(level='B1', **prefs), stats=dict(new=0, due=batch + remaining)),
                '/api/next/tips': dict(seen=['beta-note', 'review-zones', 'review-zones-back', 'review-zones-tablet', 'swipe-tip']),
                '/api/session': session, '/api/next/prefs': dict(prefs=prefs),
                '/api/next/review': dict(items=items, due=batch + remaining, new=0),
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
    if word is READING and pic:
        shallow_checks(pg)
    if word is COMMON:
        narrow_checks(pg, pic)
        failures = []
    elif word is LONG_READING:
        if pic:
            feedback_checks(pg, lang, batch, remaining)
        else:
            speaker_checks(pg, lang)
        failures = []
    else:
        failures = continuity(pg, pic) if word is READING else layout_checks(pg, lang, defs, pic)
    assert not grades
    pg.tap('[data-rate=good]')
    pg.wait_for_function("document.querySelector('.wordbig')?.textContent.trim() === 'worm'")
    if word is READING:
        pg.wait_for_timeout(200)
        assert pg.evaluate("scrollY === 0 && !document.querySelector('.open-card')")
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
  const rect = r => [r.left, r.top, r.right, r.bottom].map(n => Math.round(n * 100) / 100);
  const startHits = grades.map(hit);
  const speakerHit = hit(q('#sayW'));
  const headerBottom = box(q('.rhead')).bottom;
  const result = {
    font: getComputedStyle(word).fontSize,
    overflow: Math.max(word.scrollWidth-word.clientWidth, document.documentElement.scrollWidth-innerWidth),
    imageGap: pic ? rail.top-box(pic).bottom : 0,
    senseGap: rail.top-first.bottom,
    stable: originalPic === q('.wpic-hi') && (!originalPic || originalPic.naturalWidth > 0),
    controls: separate && first.height > 0 && first.top >= headerBottom && speakerHit &&
      grades.length === 3 && startHits.every(Boolean)
  };
  scrollTo(0,document.documentElement.scrollHeight);
  result.endGap = box(q('.ractions')).top-box(q('.def-en')).bottom;
  const endHits = grades.map(hit);
  result.controls &&= endHits.every(Boolean);
  if (!result.controls || result.senseGap < -1) {
    result.geometry = {headerBottom, railTop:rail.top, word:rect(letters), ipa:pronunciation.map(rect),
      separate:!!separate, sense:rect(first), speaker:rect(say), speakerHit, startHits, endHits};
  }
  scrollTo(0,0);
  return result;
}"""


def speaker_edges(pg):
    # Tap at viewport coordinates, before any locator can scroll the answer.
    button = pg.locator('#sayW').bounding_box()
    rail = pg.locator('.ractions').bounding_box()
    header = pg.locator('.rhead').bounding_box()
    geometry = (pg.viewport_size, button, rail, header)
    assert header['y'] >= 32 and button['height'] >= 44 and button['width'] >= 44, geometry
    assert button['y'] + button['height'] <= rail['y'], geometry
    pg.evaluate("""() => {
      window.edgeClicks = 0;
      document.querySelector('#sayW').addEventListener('click', e => {
        if (e.isTrusted) edgeClicks++;
      });
    }""")
    for count, inset in enumerate((5, 1), 1):
        pg.touchscreen.tap(button['x'] + button['width']/2, button['y'] + button['height'] - inset)
        pg.wait_for_function('n => edgeClicks === n', arg=count)


def speaker_checks(pg, lang):
    assert '9999' in pg.inner_text('.rfoot')
    pg.add_style_tag(content=':root{--sat:32px;--sab:20px}')
    pg.evaluate("""() => {
      window.speakerClicks = 0;
      document.querySelector('#sayW').addEventListener('click', e => {
        if (e.isTrusted) speakerClicks++;
      });
    }""")
    for count, (w, h) in enumerate([(480, 220), (320, 280), (320, 301)], 1):
        pg.set_viewport_size(dict(width=w, height=h))
        pg.wait_for_timeout(250)
        pg.evaluate('scrollTo(0,0)')
        assert pg.evaluate("""() => {""" + HIT + """
          const rates = [...document.querySelectorAll('[data-rate]')];
          return rates.length === 3 && rates.every(hit) && hit(document.querySelector('#sayW'))
            && document.documentElement.scrollWidth <= innerWidth + 1;
        }""")
        button = pg.locator('#sayW').bounding_box()
        gap = pg.locator('.ractions').bounding_box()['y'] - button['y'] - button['height']
        print('speaker', lang, w, h, gap, flush=True)
        assert gap >= 0
        pg.touchscreen.tap(button['x'] + button['width']/2, button['y'] + button['height']/2)
        pg.wait_for_function("n => speakerClicks === n", arg=count)
        if (w, h) == (320, 301):
            pg.wait_for_timeout(250)  # measure the resting 44px box after the center tap
            speaker_edges(pg)


def feedback_checks(pg, lang, batch, remaining):
    pg.add_style_tag(content=':root{--sat:32px;--sab:20px}')
    pg.evaluate("""() => {
      window.feedbackClicks = 0;
      document.addEventListener('click', e => {
        if (e.isTrusted && e.target.closest('.wpic-bad')) feedbackClicks++;
      }, true);
    }""")
    sizes = [(568, 320), (480, 280), (740, 320), (568, 321), (568, 324), (568, 360)]
    if batch == 40:
        assert '40' in pg.inner_text('.rfoot')
        sizes = [(480, 361), (568, 375), (480, 390), (740, 414), (480, 430), (640, 430), (568, 460), (568, 461)]
    if remaining:
        assert str(remaining) in pg.inner_text('.rfoot')
        sizes = [(280, 320), (320, 280), (320, 320), (320, 361), (480, 220),
                 (320, 461), (480, 461), (568, 461)]
    for count, (w, h) in enumerate(sizes, 1):
        pg.set_viewport_size(dict(width=w, height=h))
        pg.wait_for_timeout(250)
        result = pg.evaluate(MEASURE)
        print('feedback', lang, w, h, result, flush=True)
        assert result['stable'] and result['overflow'] <= 1
        if remaining:
            # The sense or IPA can continue below the fold. Keep every action reachable.
            assert pg.evaluate('''() => {''' + HIT + '''
              const rates = [...document.querySelectorAll('[data-rate]')];
              return rates.length === 3 && rates.every(hit) && hit(document.querySelector('#sayW'))
                  && hit(document.querySelector('.wpic-bad'));
            }''')
        else:
            assert result['controls'] and result['imageGap'] >= 0 and result['senseGap'] >= 0
            assert float(result['font'][:-2]) >= (26 if w == 480 else 30)
        assert pg.locator('.rhead').bounding_box()['y'] >= 0
        button = pg.locator('.wpic-bad').bounding_box()
        assert button['y'] + button['height'] <= pg.locator('.ractions').bounding_box()['y']
        # A locator tap can auto-scroll and mask the overlap with Good.
        pg.touchscreen.tap(button['x'] + button['width']/2, button['y'] + button['height']/2)
        pg.wait_for_function("n => feedbackClicks === n", arg=count)
        if pg.locator('#sheet:not([hidden])').count():
            pg.keyboard.press('Escape')
        assert pg.locator('.wordbig').first.inner_text() == LONG['text']


def narrow_checks(pg, pic):
    # B8 2026-12-15: at 280 wide the picture and its caption left the phonetics 60px, and they broke inside the brackets;
    # on a text card the count beside the grades broke 记错了 onto two lines. Widths, not lines: the IPA font differs by system.
    for w, h in [(280, 320), (280, 280), (320, 280), (360, 290), (460, 290)]:
        pg.set_viewport_size(dict(width=w, height=h))
        pg.wait_for_timeout(225)
        got = pg.evaluate("""() => {""" + HIT + """
          scrollTo(0,0);
          const q = s => document.querySelector(s).getBoundingClientRect();
          const grades = [...document.querySelectorAll('[data-rate]')], share = q('.ractions').width * .24;
          return {phonetics: q('.ph').width, count: q('.rfoot').top >= grades[0].getBoundingClientRect().bottom - 2,
                  wide: grades.every(b => b.getBoundingClientRect().width >= share),
                  hits: grades.every(hit) && hit(document.querySelector('#sayW')) &&
                    (!document.querySelector('.wpic-bad') || hit(document.querySelector('.wpic-bad')))};
        }""")
        print('narrow', 'pic' if pic else 'plain', w, h, got, flush=True)
        assert got['count'] and got['wide'] and got['hits'] and (not pic or got['phonetics'] >= 120), (w, h, got)


TALL_IPA = """
      @font-face{font-family:CardTall;src:local("DejaVu Serif"),local("Liberation Serif"),
        local("Times New Roman"),local("Georgia"),local("Noto Serif CJK SC");
        ascent-override:116%;descent-override:29%}
      .review .review-term .ph{font-family:CardTall,serif}
    """

def shallow_checks(pg):
    # A clipped picture or speaker can send its intended tap to a grade instead.
    # Exercise tall fallback metrics without requiring a particular Linux font package.
    for top, bottom, font in [(0, 0, ''), (32, 20, ''), (0, 0, TALL_IPA)]:
        style = pg.add_style_tag(content=f':root{{--sat:{top}px;--sab:{bottom}px}}' + font)
        for w, h in [(480, 220), (320, 320)]:
            pg.set_viewport_size(dict(width=w, height=h))
            pg.evaluate('document.fonts.ready')
            pg.wait_for_timeout(225)
            result = pg.evaluate(MEASURE)
            case = (w, h, top, bottom, 'tall' if font else 'default', result)
            print('short', *case, flush=True)
            assert result['imageGap'] >= -1 and result['stable'] and result['overflow'] <= 1, case
            if not top:
                assert result['senseGap'] >= -1 and result['controls'], case
            assert pg.evaluate("""() => {""" + HIT + """
              const el = s => document.querySelector(s);
              return ['.wpic-box', '.wpic-bad', '#sayW'].every(s => hit(el(s))) &&
                [...document.querySelectorAll('[data-rate]')].every(hit) &&
                el('.wpic-bad').getBoundingClientRect().bottom <= el('.ractions').getBoundingClientRect().top + 1;
            }"""), case
            if top and w == 480:
                speaker_edges(pg)
        style.evaluate('el => el.remove()')
    pg.set_viewport_size(dict(width=320, height=568))
    pg.wait_for_timeout(225)


def layout_checks(pg, lang, defs, pic):
    failures = []
    # A split iPad window reserves the status bar even at phone widths.
    splits = [(480, 280), (320, 320)] if not pic and defs == 'both' else []
    sizes = SIZES + ([(320, 361), (480, 220)] if pic else [])
    for i, (w, h) in enumerate(sizes + splits + splits[:1]):
        if i == len(sizes):
            pg.add_style_tag(content=':root{--sat:32px}')
            assert pg.evaluate("getComputedStyle(document.body).paddingTop === '32px'")
        pg.set_viewport_size(dict(width=w, height=h))
        if i == len(sizes) + len(splits):
            pg.add_style_tag(content=TALL_IPA)
            pg.evaluate('document.fonts.ready')
        # fitWords runs 120 ms after resize. Test first-screen clearance separately from scroll reach.
        pg.wait_for_timeout(225)
        result = pg.evaluate(MEASURE)
        print(lang, defs, 'pic' if pic else 'plain', w, h, result['font'], result['imageGap'], result['senseGap'],
              result['overflow'], flush=True)
        if pic and lang == 'en' and (w, h) == (480, 320):
            assert float(result['font'][:-2]) >= 25, result
        if (result['imageGap'] < -1 or result['senseGap'] < -1 or result['overflow'] > 1
                or result['endGap'] < -1 or not result['controls'] or not result['stable']):
            failures.append((lang, defs, pic, w, h, result))
    return failures


READING = dict(CARD, meaning_en=(
    'n. The process of designing software so that it can be used in different countries without major changes. '
    'Teams usually start by separating text from code and planning for longer translations. '
    'For example, a calendar may start the week on a different day depending on a local convention. '
    'A payment form may display the currency before or after a number, use different decimal marks, '
    'and accept more than one date format.'),
    examples=[dict(text='The team planned internationalization before releasing the app, so readers could choose '
                        'their language and see familiar dates and local prices without changing their phone settings.'),
              dict(text='During internationalization, the designer checked longer labels on a small screen and made sure '
                        'every important button was still easy to reach after the screen was rotated.')])

COMMON = dict(CARD, text='commute', phonetic='[kəˈmjuːt]', meaning='v. 通勤，上下班往返', meaning_en='v. to travel to work and back')
LONG_READING = dict(READING, text=LONG['text'], phonetic=LONG['phonetic'])

TARGET = """word => {""" + HIT + """
  const walker = document.createTreeWalker(document.querySelector('.open-card'), NodeFilter.SHOW_TEXT);
  let t;
  while ((t = walker.nextNode())) {
    const i = t.data.indexOf(word);
    if (i < 0) continue;
    const range = document.createRange();
    range.setStart(t, i); range.setEnd(t, i+word.length);
    const r = range.getBoundingClientRect(), q = s => document.querySelector(s).getBoundingClientRect();
    const top = Math.max(0, q('.rhead').bottom + 6), bottom = q('.ractions').top;
    const grades = [...document.querySelectorAll('[data-rate]')];
    return {top, bottom, y: r.top, scroll: scrollY, delta: (r.top+r.bottom-top-bottom)/2,
            visible: r.top >= top && r.bottom <= bottom && t.parentElement.contains(document.elementFromPoint(
              r.left + r.width/2, r.top + r.height/2)),
            same: document.querySelector('.wordbig') === originalWord && originalWord.textContent === 'internationalization' &&
              document.querySelector('.wpic-hi') === originalPic && (!originalPic || originalPic.naturalWidth > 0),
            buttons: grades.length === 3 && grades.every(hit)};
  }
  throw new Error(word);
}"""


def continuity(pg, pic):
    pg.evaluate("""() => {
      window.originalWord = document.querySelector('.wordbig');
      window.rotation = {resize:0, fitted:0, scroll:0};
      addEventListener('resize', () => rotation.resize++);
      addEventListener('scroll', () => rotation.scroll++);
      // fitWords sets the inline font size and minimum height after the last resize.
      new MutationObserver(() => rotation.fitted = rotation.resize)
        .observe(originalWord, {attributes:true, attributeFilter:['style']});
    }""")

    def settle():
        # Wait for a stable layout, never for the condition being tested
        # (visibility). A missing reading position must still fail below.
        pg.evaluate("rotation.last = null")
        pg.wait_for_function("""() => {
          const stamp = [rotation.resize, rotation.fitted, rotation.scroll, innerWidth, innerHeight,
            scrollY, document.documentElement.scrollHeight, originalWord.style.fontSize].join('/');
          rotation.frames = stamp === rotation.last ? rotation.frames + 1 : 1;
          rotation.last = stamp;
          return rotation.frames >= 3 && rotation.resize === rotation.fitted;
        }""")

    def resize(size):
        w, h = size
        if pg.viewport_size != dict(width=w, height=h):
            before = pg.evaluate('rotation.resize')
            pg.set_viewport_size(dict(width=w, height=h))
            pg.wait_for_function("""([n,w,h]) => rotation.resize > n && rotation.resize === rotation.fitted
                                  && innerWidth === w && innerHeight === h""", arg=[before, w, h])
        settle()

    def center(word):
        count, moved = pg.evaluate("""d => {
          const before = scrollY, count = rotation.scroll;
          scrollBy(0,d);
          return [count, before !== scrollY];
        }""", pg.evaluate(TARGET, word)['delta'])
        if moved:
            pg.wait_for_function('n => rotation.scroll > n', arg=count)
        settle()

    failures = []
    changes = [((320, 568), (568, 320)), ((390, 844), (844, 390)), ((360, 720), (720, 720)),
               ((720, 720), (360, 720)), ((512, 540), (780, 540)), ((780, 540), (512, 540))]
    for before, after in changes:
        for word in ('calendar', 'readers'):
            resize(before)
            # Center the word where possible. A short page may already be at the end.
            for _ in range(2):
                center(word)
            start = pg.evaluate(TARGET, word)
            assert start['visible'] and start['same'] and start['buttons'], start
            resize(after)
            end = pg.evaluate(TARGET, word)
            print(pic, before, after, word, round(start['scroll']), round(end['scroll']), round(end['y']),
                  round(end['top']), round(end['bottom']), 'ok' if end['visible'] else 'FAIL', flush=True)
            if not (end['visible'] and end['same'] and end['buttons']):
                failures.append((pic, before, after, word, end))

    if not pic:
        # More content below the example changes which line or gap is under
        # the reading point at the scroll limit, even for the same word.
        spacer = pg.add_style_tag(content='@media (width:720px){body::after{content:"";display:block;height:90px}}')
        resize((720, 720))
        center('readers')
        center('readers')
        assert pg.evaluate(TARGET, 'readers')['visible']
        resize((360, 720))
        end = pg.evaluate(TARGET, 'readers')
        assert end['visible'] and end['same'] and end['buttons'], end
        spacer.evaluate('el => el.remove()')

    # A user scrolling back to the top during the pending refit must stay there.
    resize((320, 568))
    center('readers')
    assert pg.evaluate(TARGET, 'readers')['visible']
    pg.evaluate("""() => window.addEventListener('resize', () => {
      window.dispatchEvent(new WheelEvent('wheel', {deltaY: -500}));
      window.scrollTo(0, 0);
    }, {once: true})""")
    resize((568, 320))
    assert pg.evaluate('scrollY === 0')
    # Grade while reading the example. The next word must not inherit this position.
    center('readers')
    assert pg.evaluate(TARGET, 'readers')['visible']
    return failures


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        chrome = pw.chromium.launch(channel='chrome', args=['--mute-audio', '--disable-background-networking'])
        failures = []
        for args in [('en', 'en', True, LONG), ('en', 'both', False, LONG),
                     ('zh', 'both', True, CARD), ('en', 'en', False, CARD)]:
            failures.extend(exercise(chrome, *args))
        for pic in (True, False):
            failures.extend(exercise(chrome, 'en', 'both', pic, READING))
            failures.extend(exercise(chrome, 'zh', 'both', pic, COMMON, batch=10))
        for lang in ('en', 'zh'):
            failures.extend(exercise(chrome, lang, 'en' if lang == 'en' else 'both', True, LONG_READING))
            failures.extend(exercise(chrome, lang, 'en' if lang == 'en' else 'both', True, LONG_READING, batch=40))
            failures.extend(exercise(chrome, lang, 'en' if lang == 'en' else 'both', True,
                                     LONG_READING, batch=40, remaining=9999))
            failures.extend(exercise(chrome, lang, 'en' if lang == 'en' else 'both', False,
                                     LONG_READING, batch=40, remaining=9999))
        chrome.close()
        assert not failures, failures
        print(f'{4 * len(SIZES) + 13} layout checks, 25 reading checks, two scroll overrides, 44 feedback taps, twelve speaker taps, ten narrow windows and sixteen grades passed')
