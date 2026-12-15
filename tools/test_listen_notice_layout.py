"""Short listening windows must keep the study tabs tappable after a speech failure."""
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from quiet import silent
import test_player_continuity as player


def check_controls(page, lang, width, height):
    assert page.evaluate("""() => {
        const tabs = [...document.querySelectorAll('.steps button')];
        const player = document.querySelector('.mini-player').getBoundingClientRect();
        // 325 high or less and wider than tall (99-zz-study-short.css): the bottom tabs step aside on a material's steps,
        // and the player stands at the foot of the screen; everywhere else it stays above the tabs
        const nav = document.querySelector('.tabs'), shown = getComputedStyle(nav).display !== 'none';
        const short = innerHeight <= 325 && innerWidth > innerHeight;
        const end = shown ? nav.getBoundingClientRect().top : innerHeight;
        return shown === !short && player.bottom <= end && tabs.length === 4 && tabs.every(b => {
            const r = b.getBoundingClientRect();
            return r.bottom <= player.top && [.1,.5,.9].every(x => [.1,.5,.9].every(y =>
                b.contains(document.elementFromPoint(r.x+x*r.width, r.y+y*r.height))));
        });
    }"""), (lang, width, height)
    assert page.evaluate("""() => {
        const slider = document.querySelector('.mp-seek');
        const r = slider.getBoundingClientRect();
        return document.elementFromPoint(r.x + r.width/2, r.y + r.height/2) === slider;
    }""")


def check(browser, lang, width, height, motion):
    page = browser.new_page(viewport=dict(width=width, height=height), is_mobile=True,
                            has_touch=True, reduced_motion=motion, service_workers='block')
    page.set_default_timeout(5000)
    calls = []

    def serve(route):
        path = urlsplit(route.request.url).path
        if path == '/api/next/tts/have':
            return route.fulfill(json={'urls': []})
        if path == '/api/next/tts':
            calls.append(path)
            return route.fulfill(status=429, json={'code': 'busy'})
        return player.respond(route)

    page.route('**/*', serve)
    page.add_init_script(f"""window.testSpeech = true;
        localStorage.setItem('flow-lang', JSON.stringify('{lang}'));
        localStorage.setItem('flow-next-text', JSON.stringify({{look:'big'}}));""")
    page.goto('https://flow.invalid/#/m/sample/listen')
    page.wait_for_selector(player.TOGGLE)
    page.evaluate('window.fixtureSpeech.ok = false')
    page.tap(player.TOGGLE)
    reason = 'Browser speech unavailable' if lang == 'en' else '此浏览器无法朗读'
    paused = "text => document.querySelector('#lsPrep').innerText.includes(text)"
    page.wait_for_function(paused, arg=reason)
    assert not page.is_visible('#toast.show')
    assert page.evaluate("getComputedStyle(document.querySelector('#lsPrep')).whiteSpace === 'normal'")
    page.tap('.mp-expand')
    page.wait_for_selector('#playAll')
    check_controls(page, lang, width, height)
    page.set_viewport_size(dict(width=390, height=844))
    page.wait_for_function("getComputedStyle(document.querySelector('#lsPrep')).position === 'fixed'")
    if motion == 'no-preference':
        page.wait_for_timeout(800)  # let the portrait layout and scroll restoration settle
    page.set_viewport_size(dict(width=width, height=height))
    page.wait_for_function("getComputedStyle(document.querySelector('#lsPrep')).position === 'static'")
    if motion == 'no-preference':
        page.wait_for_timeout(950)
        check_controls(page, lang, width, height)
        read = page.locator('.steps button').nth(1).bounding_box()
        page.touchscreen.tap(read['x'] + read['width']/2, read['y'] + read['height'] - 2)
        page.wait_for_url('**/sample/read')
        page.close()
        print('PASS rotation', lang, width, height)
        return
    # On a 220px screen the whole message cannot fit above the expanded player.
    page.evaluate("""() => {
        const note = document.querySelector('#lsPrep').getBoundingClientRect();
        const top = document.querySelector('.mini-player').getBoundingClientRect().top;
        window.scrollBy({top: note.bottom - top + 2, behavior:'instant'});
    }""")
    page.wait_for_function("""() => {
        const note = document.querySelector('#lsPrep');
        const r = note.getBoundingClientRect();
        return document.elementFromPoint(r.x+r.width/2, r.bottom-10) === note;
    }""")
    before = len(calls)
    page.tap('#playAll')
    page.wait_for_function(paused, arg=reason)
    assert len(calls) > before
    page.evaluate("window.fixtureToast('Other notification')")
    assert page.is_visible('#toast.show')
    read = page.locator('.steps button').nth(1).bounding_box()
    page.touchscreen.tap(read['x'] + read['width']/2, read['y'] + read['height'] - 5)
    page.wait_for_url('**/sample/read')
    page.close()
    print('PASS', lang, width, height)


if __name__ == '__main__':
    player.MATERIAL.update(hard={}, audio={}, vocabulary=[], notes=[], mine=[], body=' '.join(player.LINES))
    player.HTML = player.HTML.replace('__ENGLISH_UI__', 'on')
    player.JS = player.JS.replace('DATA.ok();', 'window.fixtureSpeech = TTS; window.fixtureToast = toast; DATA.ok();')
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome')
        for size in [(480, 220), (320, 320)]:
            for language in ['en', 'zh']:
                check(browser, language, *size, 'reduce')
        for size in [(320, 361), (320, 375), (480, 220)]:
            for language in ['en', 'zh']:
                check(browser, language, *size, 'no-preference')
        browser.close()
