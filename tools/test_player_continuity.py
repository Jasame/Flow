"""Compact player with real silent WAV playback and local synthetic material only."""
import io
import time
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
S.user={id:7,storage:'ok',terms:'ok'}; S.csrf='fixture'; S.home={session:{user:S.user,tts:!!window.testSpeech}};
window.testMic=MIC; window.track=NAR.audio; window.switchListener=() => { S.user={id:8}; };
DATA.ok(); SPLASH.done(); route();
})();"""
N = 12
LINES = [f'This is a short local example for sentence {i + 1}.' for i in range(N)]
MATERIAL = dict(id='sample', shadow_version='v1', title='本地测试', level='A2', user_level='A2', steps=[], expressions=[], questions=[],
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
    if path == '/api/next/import':
        return route.fulfill(json=dict(items=[], max=20))
    if path == '/api/next/meta':
        return route.fulfill(json=dict(themes=[]))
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
window.closedTracks = window.openedTracks = 0;
navigator.mediaDevices.getUserMedia = async () => {
    if (window.fail === 'denied') throw new Error('denied');
    if (window.fail === 'pending') await new Promise(resolve => window.allow = resolve);
    openedTracks++;
    const track = window.inputTrack = new EventTarget();
    track.readyState = 'live';
    track.stop = () => { track.readyState = 'ended'; closedTracks++; };
    return {getTracks: () => [track]};
};
window.MediaRecorder = class {
    constructor() {if (window.fail === 'constructor') throw Error('constructor'); window.lastRecorder = this}
    start() {if (window.fail === 'start') throw Error('start'); this.state = 'recording'}
    stop() {if (window.fail === 'stop') throw Error('stop'); this.state = 'inactive'; this.onstop()}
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


def start(browser, legacy_record=False, english=False):
    p = browser.new_page(viewport=dict(width=390, height=844), has_touch=True, reduced_motion='reduce',
                         service_workers='block')
    p.add_init_script(MIC)
    if legacy_record:
        p.add_init_script("localStorage.setItem('flow-next-loop', JSON.stringify({rec:true, gap:-1, fx:2.5}))")
    p.route('**/*', respond)
    if english:
        p.emulate_media(color_scheme='dark')
        p.add_init_script("localStorage.setItem('flow-lang', JSON.stringify('en'))")
        p.route('https://flow.invalid/', lambda r: r.fulfill(
            content_type='text/html', body=HTML.replace('__ENGLISH_UI__', 'on')))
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


def immediate_scroll(browser):
    for gesture in ('wheel', 'wheel-en', 'drag', 'key', 'none'):
        p = start(browser, english=gesture == 'wheel-en')
        p.evaluate('track.currentTime=8.35')
        p.wait_for_selector('.line.now[data-i="4"]')
        p.click(TOGGLE)
        p.wait_for_function('track.paused')
        paused = p.evaluate('track.currentTime')
        p.wait_for_timeout(600)
        client = p.context.new_cdp_session(p)
        p.set_viewport_size(dict(width=844, height=390))
        p.wait_for_timeout(28)
        start_y = p.evaluate('scrollY')
        if gesture.startswith('wheel'):
            p.mouse.wheel(0, 800)
        elif gesture == 'drag':
            # CDP round trips are not finger samples. A 1 ms first move followed by
            # a 34 ms move can fling Chrome backwards on release even on a blank page.
            # Keep a uniform 60 Hz drag and a stationary release, independent of load.
            stamp = time.time()
            for i, y in enumerate((305, 210, 110)):
                client.send('Input.dispatchTouchEvent', dict(
                    type='touchMove' if i else 'touchStart', timestamp=stamp + i / 60,
                    touchPoints=[dict(x=416, y=y)]))
        elif gesture == 'key':
            p.keyboard.press('End')
        p.wait_for_timeout(45)
        early = p.evaluate('scrollY')
        if gesture == 'drag':
            client.send('Input.dispatchTouchEvent', dict(type='touchEnd', timestamp=stamp + 0.120, touchPoints=[]))
        p.wait_for_timeout(330)
        final = p.evaluate('scrollY')
        print('rotation', gesture, start_y, early, final)
        if gesture == 'none':
            check_line(p)
        else:
            assert final > start_y + 90 and final >= early - 3, (gesture, start_y, early, final)
            if gesture == 'key':
                assert p.evaluate('Math.abs(document.scrollingElement.scrollHeight-innerHeight-scrollY) < 2')
        assert p.evaluate('track.paused && track.currentTime') == paused
        assert '5 / 12' in p.inner_text('.mp-compact-label')
        if gesture == 'wheel-en':
            assert 'Sentence' in p.inner_text('.mp-compact-label')
        p.close()


def quiet_period(browser):
    # A scroll after the delayed restore but inside the 500 ms quiet period must become the next anchor.
    p = start(browser)
    p.evaluate('track.currentTime=8.35')
    p.wait_for_selector('.line.now[data-i="4"]')
    p.click(TOGGLE)
    p.wait_for_timeout(600)
    resize(p, 720, 320)
    p.mouse.wheel(0, 1000)
    p.wait_for_timeout(750)
    assert not p.locator('.line.now').evaluate(HIT)
    resize(p, 390, 844)
    print('return after user scroll', p.evaluate('scrollY'), p.locator('.line.now').bounding_box())
    assert not p.locator('.line.now').evaluate(HIT)
    assert p.locator('.line[data-i="11"]').evaluate(HIT)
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


def check_stop(p, stop, w, h):
    resize(p, w, h)
    r = stop.bounding_box()
    print('stop', w, h, r, 'hit', stop.evaluate(HIT))
    assert stop.get_attribute('aria-label') == '停止录音'
    assert stop.evaluate(HIT)
    assert stop.evaluate("""e => {
        // 325 high or less and wider than tall (99-zz-study-short.css): no bottom tabs on a material's steps, the screen's
        // own edge is the limit; everywhere else the button stays above the tabs
        const r=e.getBoundingClientRect(), nav=document.querySelector('.tabs'), shown=getComputedStyle(nav).display !== 'none';
        const short = innerHeight <= 325 && innerWidth > innerHeight;
        const end = shown ? nav.getBoundingClientRect().top : innerHeight;
        return shown === !short && r.top >= document.querySelector('.steps').getBoundingClientRect().bottom - 1 && r.bottom <= end + 1;
    }""")


def tap_stop(p, stop):
    r = stop.bounding_box()  # no locator auto-scroll
    p.touchscreen.tap(r['x'] + r['width']/2, r['y'] + r['height']/2)
    p.wait_for_function("openedTracks === closedTracks && !document.querySelector('.rec.on')")


def shadow(browser):
    p = start(browser)
    p.click('[data-mode=shadow]')
    stop = p.locator('[data-r="0"]')
    stop.click()
    p.wait_for_selector('[data-r="0"][aria-pressed=true]')
    return p, stop


def switch_during_recording(browser):
    p, _ = shadow(browser)
    # Measure in the same task, before the detached-button polling fallback can run.
    assert p.evaluate("""() => {
        localStorage.setItem('flow-snap-epoch', JSON.stringify('other-session'));
        dispatchEvent(new StorageEvent('storage', {key: 'flow-snap-epoch'}));
        return !!document.querySelector('#reloadStudy') && lastRecorder.state === 'inactive'
            && openedTracks === 1 && closedTracks === 1;
    }""")
    p.close()


def turns(browser):
    p, stop = shadow(browser)
    check_stop(p, stop, 740, 320)
    tap_stop(p, stop)
    p.close()
    p, stop = shadow(browser)
    for w, h in [(844, 390), (740, 320), (390, 844)]:
        check_stop(p, stop, w, h)
    tap_stop(p, stop)
    p.close()


def voice_fallback(browser):
    # Every sentence has a valid server URL, but its media download fails.
    def fixture(route):
        path = urlsplit(route.request.url).path
        if path == '/api/next/material':
            return route.fulfill(json=dict(MATERIAL, hard={}, audio={}, notes=[], vocabulary=[], mine=[], body=' '.join(LINES)))
        if path == '/api/next/tts/have':
            return route.fulfill(json={'urls': []})
        if path == '/api/next/tts':
            i = LINES.index(route.request.post_data_json['text'])
            return route.fulfill(json={'url': f'/audio/tts/{i}.mp3'})
        if path.startswith('/audio/'):
            return route.abort('internetdisconnected')
        if path == '/':
            return route.fulfill(content_type='text/html', body=HTML.replace('__ENGLISH_UI__', 'on'))
        return respond(route)

    for mode, button, reason in [('read', '#readAlong', '#svPrep'), ('listen', '#playAll', '#lsPrep')]:
        for lang in ('zh', 'en'):
            p = browser.new_page(viewport=dict(width=390, height=844), has_touch=True, service_workers='block')
            p.set_default_timeout(4500)
            p.on('pageerror', lambda error: errors.append(str(error)))
            p.route('**/*', fixture)
            p.add_init_script("""
                localStorage.setItem('flow-lang', JSON.stringify('%s'));
                window.testSpeech = [];
                Object.defineProperty(speechSynthesis, 'speaking', {get: () => !!window.currentVoice});
                speechSynthesis.speak = u => {
                    if (!u.text.trim()) return;
                    testSpeech.push(u.text); window.currentVoice = u; u.onstart();
                };
                speechSynthesis.cancel = () => { window.currentVoice = null; };
                window.endVoice = () => {
                    const u = currentVoice; window.currentVoice = null; u.onend();
                };
            """ % lang)
            p.goto(f'https://flow.invalid/#/m/sample/{mode}')
            p.click(button)
            p.wait_for_function('window.currentVoice')
            assert ('暂停' if lang == 'zh' else 'Pause') in p.inner_text(button), p.inner_text(button)
            message = '网络不好，这句先用浏览器的声音' if lang == 'zh' else 'Weak connection. Using the browser voice for this sentence'
            assert p.is_visible(reason) and p.inner_text(reason) == message
            p.evaluate('endVoice()')
            p.wait_for_function('testSpeech.length === 2')
            assert p.evaluate('testSpeech') == LINES[:2]
            assert p.is_visible(reason) and p.inner_text(reason) == message
            p.evaluate('window.previousVoice = currentVoice')
            p.click(button)
            assert p.evaluate('!currentVoice')
            p.click(button)
            p.wait_for_function('testSpeech.length === 3')
            p.evaluate('previousVoice.onend(); window.previousVoice = currentVoice; location.hash = "#/import"')
            p.wait_for_function('!window.currentVoice')
            p.evaluate('previousVoice.onend()')
            assert p.evaluate('testSpeech') == [LINES[0], LINES[1], LINES[1]]
            p.close()


def leave(browser):
    p, stop = shadow(browser)
    p.mouse.wheel(0, 1300)
    p.wait_for_timeout(260)
    assert not stop.evaluate(HIT)
    resize(p, 844, 390)
    assert not stop.evaluate(HIT)
    p.evaluate("location.hash='#/import'")
    p.wait_for_function('closedTracks === 1 && openedTracks === 1')
    p.close()


def failures(browser):
    p = start(browser)
    p.click('[data-mode=shadow]')
    stop = p.locator('[data-r="0"]')
    for failure in ['denied', 'constructor', 'start', 'error', 'stop', 'pending']:
        p.evaluate('mode=>window.fail=mode', failure)
        stop.click()
        if failure == 'pending':
            p.wait_for_function('!!window.allow')
            p.click('[data-mode=listen]')
            p.evaluate('allow()')
        if failure == 'error':
            p.evaluate('lastRecorder.onerror()')
            assert p.evaluate('openedTracks === closedTracks')
            p.evaluate('lastRecorder.onstop()')  # several browsers dispatch stop after error
        if failure == 'stop':
            stop.click()
        p.wait_for_timeout(100)
        assert p.evaluate("openedTracks === closedTracks && !document.querySelector('.rec.on')"), failure
        assert not errors, errors
    assert p.evaluate('openedTracks') == 5  # denial never acquired a track
    print('cleanup OK', p.evaluate('[openedTracks,closedTracks]'))
    p.close()


def interruptions(browser):
    p, stop = shadow(browser)
    calls = []
    def check(route):
        calls.append(route.request.post_data_json)
        route.fulfill(json={'result': dict(transcript='Test', words=[], matched=0, issues=[])})
    p.route('**/api/next/shadow', check)
    p.evaluate("""() => {
        window.chunk = (r = lastRecorder, text = 'partial') => r.ondataavailable({data:new Blob([text])});
        window.cut = reason => {
            const r = lastRecorder;
            chunk(r);
            if (reason === 'ended') {
                inputTrack.readyState = 'ended';
                inputTrack.dispatchEvent(new Event('ended'));
            }
            r.state = 'inactive';
            if (reason === 'error') r.onerror();
            chunk(r);
            r.onstop();
        };
        window.received = [];
        window.tap = (seconds = 30) => testMic.toggle(document.querySelector('#toRead'), seconds, b => received.push(b.size));
    }""")
    for reason in ['ended', 'error', 'unexpected-stop']:
        if reason != 'ended':
            stop.click()
        p.evaluate('cut', reason)
        assert stop.get_attribute('aria-pressed') == 'false'
        assert p.is_disabled('[data-c="0"]') and p.is_disabled('[data-ai="0"]'), reason
        assert p.evaluate('openedTracks === closedTracks')
    stop.click()
    p.evaluate("chunk(lastRecorder, 'complete')")
    stop.click()
    p.wait_for_selector('.sh-heard')
    assert len(calls) == 1
    stop.click()
    p.evaluate("cut('ended')")
    p.click('[data-ai="0"]')
    p.wait_for_function("!document.querySelector('[data-ai]').disabled")
    assert len(calls) == 2 and calls[0] == calls[1]  # earlier complete clip still available
    for reason in ['ended', 'error', 'unexpected-stop']:
        p.evaluate('tap()')
        p.evaluate('cut', reason)
        assert p.evaluate('!testMic.busy() && !received.length && openedTracks === closedTracks'), reason
    p.evaluate("async () => { await tap(); chunk(); await tap(); }")
    assert p.evaluate('received.length === 1')
    p.evaluate("async () => { await tap(0.1); chunk(); }")
    p.wait_for_function('received.length === 2')
    p.evaluate("async () => { await tap(60); chunk(lastRecorder, 'x'.repeat(testMic.FULL+1)); }")
    assert p.evaluate('received.length === 3 && openedTracks === closedTracks')
    p.evaluate("""async () => {
        window.FlowApp = {has:k=>k==='rec', on:(k,f)=>{window.nativeDone=f;return ()=>{}},
            rec:{ask:async()=>true, start:async()=>({ok:true}), stop:async()=>({ok:true,mime_type:'audio/wav',data:btoa('app')})}};
        await tap(); nativeDone({state:'done'});
    }""")
    p.wait_for_function('received.length === 4 && received[3] === 3')
    p.close()
    print('interrupted clips discarded, manual/timeout/size/native completion OK')


def recording_boundaries(browser):
    for change in ('hidden', 'pagehide', 'switched'):
        p, stop = shadow(browser)
        if change == 'hidden':
            p.evaluate(VISIBILITY, False)
            p.evaluate(VISIBILITY, True)
        elif change == 'pagehide':
            p.evaluate("window.dispatchEvent(new Event('pagehide'))")
        else:
            p.evaluate('switchListener()')
        p.wait_for_function('openedTracks === closedTracks', timeout=1200)
        assert stop.get_attribute('aria-pressed') == 'false'
        p.close()
    p = armed(browser)
    p.evaluate(VISIBILITY, False)
    p.wait_for_function('closedTracks === 2', timeout=1200)
    p.evaluate(VISIBILITY, True)
    p.wait_for_function('track.currentTime > 4.1', timeout=7000)
    assert p.evaluate('openedTracks === 2 && closedTracks === 2')
    p.close()
    print('hidden, resumed, pagehide and switched manual recording OK')


def follow_settings(p):
    p.click('.mp-expand')
    p.click('.mini-player .speed-set')
    p.wait_for_selector('#psRec[aria-pressed=false]')


def consent(browser):
    p = start(browser, legacy_record=True, english=True)
    # An older build saved rec=true for a previous listener. The ordinary pause must still work.
    p.wait_for_function("document.querySelector('#lsFollowSay').textContent.includes('2.5×')")
    assert '录' not in p.inner_text('#lsFollowSay')
    p.wait_for_function("track.currentTime > 2.1", timeout=9000)
    assert p.evaluate("openedTracks === 0 && !('rec' in JSON.parse(localStorage.getItem('flow-next-loop')))")
    p.click(TOGGLE)
    follow_settings(p)
    p.evaluate("window.fail = 'pending'")
    p.click('#psRec')
    p.wait_for_function("!!window.allow")
    p.click('#psFollow')
    p.click('#psFollow')
    p.evaluate('allow()')
    p.wait_for_function('closedTracks === 1')
    assert p.get_attribute('#psRec', 'aria-pressed') == 'false'
    p.evaluate("window.allow = null")
    p.click('#psRec')
    p.wait_for_function("!!window.allow")
    p.evaluate(VISIBILITY, False)
    p.evaluate(VISIBILITY, True)
    p.evaluate('allow()')
    p.wait_for_function('closedTracks === 2')
    assert p.get_attribute('#psRec', 'aria-pressed') == 'false'
    p.evaluate("window.fail = ''")
    p.click('#psRec')
    p.wait_for_selector('#psRec[aria-pressed=true]')
    p.wait_for_function("document.querySelector('#lsFollowSay').textContent.includes('your recording')")
    p.click('[data-fx="2"]')
    assert p.evaluate("!('rec' in JSON.parse(localStorage.getItem('flow-next-loop')))")
    p.click('#psFollow')
    p.click('#psFollow')
    assert p.get_attribute('#psRec', 'aria-pressed') == 'false'
    p.close()
    p = armed(browser)
    p.evaluate("switchListener()")
    p.wait_for_function('closedTracks === 2')
    assert not p.locator('.rec-now').count()
    p.wait_for_function('track.currentTime > 4.1', timeout=7000)
    assert p.evaluate('openedTracks === closedTracks && openedTracks === 2')
    p.close()
    print('old preferences, late permission, explicit opt-in and listener change OK')


def armed(browser):
    p = start(browser)
    p.click('#lsFollow')
    p.click(TOGGLE)
    follow_settings(p)
    p.click('#psRec')
    p.wait_for_selector('#psRec[aria-pressed=true]')
    p.click('#psDone')
    p.click('.mp-collapse')
    p.click(TOGGLE)
    p.wait_for_selector('.rec-now')
    assert p.locator(TOGGLE).evaluate(HIT)
    return p


def modes(browser):
    p = armed(browser)
    p.click(TOGGLE)
    p.wait_for_function('closedTracks === 2')
    assert not p.locator('.rec-now').count()
    p.click('#lsFollow')
    p.click('[data-mode=shadow]')
    assert not p.is_visible('.mini-player') and not p.locator('.mp-toolbar').count()
    stop = p.locator('[data-r="0"]')
    stop.click()
    p.wait_for_selector('[data-r="0"][aria-pressed=true]')
    check_stop(p, stop, 844, 390)
    tap_stop(p, stop)
    p.wait_for_function('closedTracks === 3')
    p.evaluate('scrollTo(0,0)')
    p.click('[data-mode=listen]')
    p.wait_for_selector(TOGGLE)
    assert p.locator('.mp-toolbar').count() == 1 and not p.is_visible('.mini-player')
    print('recording pause, manual stop and mode return OK')
    p.close()


def follow_off(browser):
    """Ending 跟读模式 on the page it was opened from leaves the other modes working (6c67345: from a /follow address the
    address stayed /follow and 听写 could not be chosen). Four ways in: 精听 or 跟读, from /listen or /follow."""
    def open_page(start):
        p = browser.new_page(viewport=dict(width=390, height=844), has_touch=True, reduced_motion='reduce', service_workers='block')
        p.add_init_script(MIC)
        p.route('**/*', respond)
        p.set_default_timeout(4500)
        p.on('pageerror', lambda error: errors.append(str(error)))
        p.goto('https://flow.invalid/#/m/sample/' + start)
        p.wait_for_selector('#playAll')
        return p

    def dictate_then_play(p):
        p.click('[data-mode=dictate]')
        p.wait_for_selector('[data-mode=dictate][aria-selected=true]')
        p.click('[data-mode=listen]')
        p.click('#playAll')
        p.wait_for_function('track.currentTime > 0.3 && !track.paused', timeout=6000)
        assert not p.locator('#reloadStudy').count()
        p.close()

    p = open_page('listen')  # 精听's button, on and off again
    p.click('#lsFollow'); p.wait_for_selector('#lsFollow[aria-pressed=true]')
    p.click('#lsFollow'); p.wait_for_selector('#lsFollow[aria-pressed=false]')
    assert p.evaluate('location.hash') == '#/m/sample/listen'
    dictate_then_play(p)

    p = open_page('listen/follow')
    p.wait_for_selector('#lsFollow[aria-pressed=true]'); p.click('#lsFollow'); p.wait_for_selector('#lsFollow[aria-pressed=false]')
    assert p.evaluate('location.hash') == '#/m/sample/listen'
    dictate_then_play(p)

    p = open_page('listen/follow')  # the 跟读 tab's button
    p.click('[data-mode=shadow]'); p.wait_for_selector('#shFollow[aria-pressed=true]')
    p.click('#shFollow'); p.wait_for_selector('#shFollow[aria-pressed=false]')
    dictate_then_play(p)

    p = open_page('listen')
    p.click('[data-mode=shadow]'); p.wait_for_selector('#shFollow'); p.click('#shFollow'); p.wait_for_timeout(400)
    if p.locator('#shFollow').count():
        p.click('#shFollow')
    elif p.locator('#lsFollow[aria-pressed=true]').count():
        p.click('#lsFollow')
    p.wait_for_timeout(400)
    dictate_then_play(p)
    print('follow mode ended, modes and playback still work OK')


if __name__ == '__main__':
    errors = []
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        for scenario in (voice_fallback, immediate_scroll, quiet_period, turns, switch_during_recording, leave, failures, interruptions, consent, modes, recording_boundaries, playback, browsing, follow_off):
            scenario(browser)
            assert not errors, errors
        browser.close()
