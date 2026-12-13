"""Real Chrome recorder, synthetic input only. No sound card, model or server."""
from playwright.sync_api import sync_playwright
from quiet import silent
from test_player_continuity import respond


INPUT = """
localStorage.setItem('flow-mic-explained','1');
window.clips = [];
navigator.mediaDevices.getUserMedia = async () => {
    const ac = window.ac || (window.ac = new AudioContext());
    await ac.resume();
    const sink = window.sink = ac.createMediaStreamDestination();
    const src = ac.createOscillator(), gain = window.gain = ac.createGain();
    gain.gain.value = 0;
    src.connect(gain).connect(sink);
    src.start();
    const input = window.input = sink.stream.getAudioTracks()[0];
    input.addEventListener('ended', () => src.stop());
    src.stop(ac.currentTime + 12);
    if (window.frozen) Object.defineProperty(input, 'stats', {value:{deliveredFrames:0}});
    if (window.noStats) Object.defineProperty(input, 'stats', {get(){throw Error('unavailable')}});
    return sink.stream;
};
window.tap = seconds => testMic.toggle(document.querySelector('#toRead'), seconds, clip => clips.push(clip));
"""


def check(browser):
    p = browser.new_page(service_workers='block')
    p.set_default_timeout(4500)
    errors, calls = [], []
    p.on('pageerror', lambda e: errors.append(str(e)))
    p.add_init_script(INPUT)
    p.route('**/*', respond)

    def feedback(route):
        calls.append(route.request.post_data_json['request_id'])
        route.fulfill(json={'result': dict(transcript='test', words=[], matched=0, issues=[])})

    p.route('**/api/next/shadow', feedback)
    p.goto('https://flow.invalid/#/m/sample/listen')
    p.click('[data-mode=shadow]')
    button = p.locator('[data-r="0"]')
    button.click()
    p.wait_for_function('window.input && input.stats && input.stats.deliveredFrames > 12000')
    p.evaluate('gain.gain.value = 0.2')
    p.wait_for_timeout(220)
    p.evaluate('gain.disconnect()')
    p.wait_for_timeout(120)
    baseline = p.evaluate('input.stats.deliveredFrames')
    assert p.evaluate("input.readyState === 'live'")
    p.wait_for_timeout(850)
    assert p.evaluate("input.readyState === 'live' && input.stats.deliveredFrames") == baseline
    button.click()
    p.wait_for_timeout(200)
    assert not calls and p.is_disabled('[data-c="0"]'), ('partial shadow submitted', calls, baseline)
    assert p.evaluate("input.readyState === 'ended'")

    # Silence is still a sequence of samples. A brief switch must not lose the take.
    button.click()
    p.wait_for_function("input.readyState === 'live' && input.stats.deliveredFrames > 12000")
    first = p.evaluate('input.stats.deliveredFrames')
    p.evaluate("gain.disconnect(); navigator.mediaDevices.dispatchEvent(new Event('devicechange'))")
    p.wait_for_timeout(100)
    p.evaluate('gain.connect(sink); void 0')
    p.wait_for_timeout(1000)
    assert p.evaluate('input.stats.deliveredFrames') > first
    assert button.get_attribute('aria-pressed') == 'true'
    button.click()
    p.wait_for_selector('.sh-heard')
    assert len(calls) == 1

    # Common microphone: timeout after a live track loses its source.
    p.evaluate('tap(1.6)')
    p.wait_for_function('input.stats.deliveredFrames > 14000')
    p.evaluate('gain.disconnect()')
    p.wait_for_timeout(1750)
    assert p.evaluate("!testMic.busy() && clips.length === 0 && input.readyState === 'ended'")
    p.evaluate('tap(1.1)')
    p.wait_for_function('!testMic.busy() && clips.length === 1')
    assert p.evaluate('clips[0].size > 0')
    # Full-length timeout reproducer: no stop tap, no track-ended or recorder-error event.
    p.evaluate('tap(12)')
    p.wait_for_function('input.stats.deliveredFrames > 18000')
    p.evaluate("gain.disconnect(); navigator.mediaDevices.dispatchEvent(new Event('devicechange'))")
    p.wait_for_timeout(250)
    count = p.evaluate('input.stats.deliveredFrames')
    p.wait_for_timeout(10000)
    assert p.evaluate("input.readyState === 'live' && input.stats.deliveredFrames") == count
    p.wait_for_function('!testMic.busy()')
    assert p.evaluate("clips.length === 1 && input.readyState === 'ended'"), count

    # A stalled counter is inconclusive if it has never advanced.
    p.evaluate('window.frozen = true; tap(1.1)')
    p.wait_for_function('!testMic.busy() && clips.length === 2')
    p.evaluate('window.frozen = false; window.noStats = true; tap(1.1)')
    p.wait_for_function('!testMic.busy() && clips.length === 3')
    assert not errors, errors
    print('stalled input discarded, silent capture, recovery and stats fallback OK')
    p.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        try:
            check(browser)
        finally:
            browser.close()
