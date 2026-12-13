"""Compact player with real silent WAV playback and local synthetic material only."""
import io
import wave
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from quiet import silent

PUBLIC = Path(__file__).resolve().parents[1] / 'flow/public'
SRC = PUBLIC / 'src/next'
HTML = (PUBLIC / 'next.html').read_text()
CSS = '\n'.join(f.read_text() for f in sorted(SRC.glob('*.css')))
JS = '\n'.join(f.read_text() for f in sorted(SRC.glob('*.js')) if f.name != '99-boot.js') + """
S.user={id:7,storage:'ok',terms:'ok'}; S.csrf='fixture'; S.home={session:{user:S.user}};
window.track=NAR.audio;
DATA.ok(); SPLASH.done(); route();
})();"""
N = 12
LINES = [f'This is a short local example for sentence {i + 1}.' for i in range(N)]
MATERIAL = dict(id='sample', title='本地测试', level='A2', user_level='A2', steps=[], expressions=[], questions=[],
                sentences=LINES, audio=dict(voices=['us-f'], version=1))
TIMING = dict(v=1, voice='us-f', duration=N*2, sentences=[
    dict(s=i*2, e=i*2+1.8, w=[[0, i*2, i*2+0.2], [16, i*2+0.2, i*2+1.8]]) for i in range(N)])
buf = io.BytesIO()
with wave.open(buf, 'wb') as wav:
    wav.setparams((1, 2, 8000, 0, 'NONE', 'NONE'))
    wav.writeframes(b'\x00\x00' * 8000 * N * 2)


def respond(route):
    path = urlsplit(route.request.url).path
    if path == '/':
        return route.fulfill(content_type='text/html', body=HTML)
    if path == '/next.js':
        return route.fulfill(content_type='application/javascript', body=JS)
    if path == '/next.css':
        return route.fulfill(content_type='text/css', body=CSS)
    if path == '/api/next/material':
        return route.fulfill(json=MATERIAL)
    if path.startswith('/audio/'):
        if path.endswith('.json'):
            return route.fulfill(json=TIMING)
        return route.fulfill(content_type='audio/wav', body=buf.getvalue())
    if path.startswith('/api/'):
        return route.fulfill(json={})
    return route.abort()


TOGGLE = '.mp-toolbar .mp-compact-toggle'
MIC = """
localStorage.setItem('flow-mic-explained', '1');
window.closedTracks = 0;
navigator.mediaDevices.getUserMedia = async () => ({getTracks: () => [{stop() {closedTracks++}}]});
window.MediaRecorder = class {
    start() {this.state = 'recording'}
    stop() {this.state = 'inactive'; this.onstop()}
};
"""
VISIBILITY = """visible => {
    Object.defineProperty(document, 'hidden', {value:!visible, configurable:true});
    Object.defineProperty(document, 'visibilityState', {value:visible?'visible':'hidden', configurable:true});
    document.dispatchEvent(new Event('visibilitychange'));
}"""
HIT = """e => {
    const r=e.getBoundingClientRect();
    return e.contains(document.elementFromPoint(r.left+r.width/2, r.top+r.height/2));
}"""


def start(browser, record=False):
    p = browser.new_page(viewport=dict(width=390, height=844), has_touch=True, reduced_motion='reduce',
                         service_workers='block')
    p.add_init_script(MIC)
    if record:
        p.add_init_script("localStorage.setItem('flow-next-loop', JSON.stringify({rec:true, fx:2.5}))")
    p.route('**/*', respond)
    p.set_default_timeout(4500)
    p.on('pageerror', lambda error: errors.append(str(error)))
    p.goto('https://flow.invalid/#/m/sample/listen')
    p.click('#playAll')
    p.wait_for_function('track.currentTime > 0 && !track.paused')
    p.click('.mp-collapse')
    p.wait_for_selector(TOGGLE)
    return p


def resize(p, w, h):
    p.set_viewport_size(dict(width=w, height=h))
    p.wait_for_timeout(320)  # include delayed study scroll restoration


def check_line(p):
    line = p.locator('.line.now')
    assert line.get_attribute('data-i') == '4'
    assert p.inner_text('.line.now .cur') == 'local'
    assert p.input_value('.mp-seek') == '4'
    assert '5 / 12' in p.inner_text('.mp-compact-label')
    assert not p.is_visible('.mini-player') and p.locator('.mp-toolbar').count() == 1
    assert p.locator(TOGGLE).evaluate(HIT)
    assert line.evaluate(HIT) and p.locator('.line.now .cur').evaluate(HIT)
    assert line.evaluate('''e => {
        const r = e.getBoundingClientRect(), nav = document.querySelector('.tabs').getBoundingClientRect();
        const end = nav.width > innerWidth/2 && nav.top > 0 ? nav.top : innerHeight;
        return r.top >= document.querySelector('.mp-toolbar').getBoundingClientRect().bottom - 1 && r.bottom <= end + 1;
    }''')
    r = line.bounding_box()
    print('sentence 5', p.viewport_size, round(r['y']), round(r['y'] + r['height']))


def playback(browser):
    p = start(browser)
    p.evaluate('track.currentTime=8.35')
    p.wait_for_selector('.line.now[data-i="4"] .cur[data-c="16"]')
    resize(p, 844, 390)
    check_line(p)
    p.click(TOGGLE)
    p.wait_for_function('track.paused')
    paused = p.evaluate('track.currentTime')
    assert p.get_attribute(TOGGLE, 'aria-label') == '继续'
    for w, h in [(740, 320), (520, 335), (320, 568), (768, 1024), (1024, 768), (390, 844)]:
        resize(p, w, h)
        check_line(p)
        assert p.evaluate('track.paused && track.currentTime') == paused
    p.evaluate(VISIBILITY, False)
    resize(p, 740, 320)
    p.evaluate(VISIBILITY, True)
    p.wait_for_timeout(300)
    check_line(p)
    assert p.evaluate('track.currentTime') == paused
    assert p.evaluate("JSON.parse(localStorage.getItem('flow-progress:u7'))['listen:sample'].i") == 4
    p.click(TOGGLE)
    p.wait_for_function('t => !track.paused && track.currentTime > t', arg=paused)
    assert p.evaluate('track.currentTime') < paused + 1
    p.evaluate('track.currentTime=23.4')
    p.wait_for_function('track.ended')
    p.wait_for_selector(TOGGLE + '[aria-label="播放全文"]')
    assert p.input_value('.mp-seek') == '0' and not p.locator('.line.now').count()
    assert p.evaluate("!JSON.parse(localStorage.getItem('flow-progress:u7'))['listen:sample']")
    assert p.locator(TOGGLE).evaluate(HIT) and not p.is_visible('.mini-player')
    print('paused at', round(paused, 2), 'resume and end OK')
    p.close()


def browsing(browser):
    p = start(browser)
    p.evaluate('track.currentTime=8.35')
    p.wait_for_selector('.line.now[data-i="4"]')
    p.click(TOGGLE)
    p.mouse.wheel(0, 1500)
    p.wait_for_timeout(300)
    assert not p.locator('.line.now').evaluate(HIT)
    resize(p, 844, 390)
    assert not p.locator('.line.now').evaluate(HIT)
    p.evaluate(VISIBILITY, False)
    p.evaluate(VISIBILITY, True)
    p.wait_for_timeout(300)
    assert not p.locator('.line.now').evaluate(HIT)
    print('manual scroll preserved')
    p.close()


def modes(browser):
    p = start(browser, record=True)
    p.click('#lsFollow')
    p.wait_for_selector('.rec-now')
    assert p.locator(TOGGLE).evaluate(HIT)
    p.click(TOGGLE)
    p.wait_for_function('closedTracks === 1')
    assert not p.locator('.rec-now').count()
    p.click('#lsFollow')
    p.click('[data-mode=shadow]')
    assert not p.is_visible('.mini-player') and not p.locator('.mp-toolbar').count()
    stop = p.locator('[data-r="0"]')
    stop.click()
    p.wait_for_selector('[data-r="0"][aria-pressed=true]')
    resize(p, 844, 390)
    print('shadow stop before scroll', stop.bounding_box(), 'hit', stop.evaluate(HIT))
    stop.evaluate("el=>el.scrollIntoView({block:'center'})")
    stop.click()
    p.wait_for_function('closedTracks === 2')
    p.evaluate('scrollTo(0,0)')
    p.click('[data-mode=listen]')
    p.wait_for_selector(TOGGLE)
    assert p.locator('.mp-toolbar').count() == 1 and not p.is_visible('.mini-player')
    print('recording pause, manual stop and mode return OK')
    p.close()


if __name__ == '__main__':
    errors = []
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        for scenario in (playback, browsing, modes):
            scenario(browser)
            assert not errors, errors
        browser.close()
