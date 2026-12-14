"""Offline and flush notices over a paused lesson. Synthetic, silent and fully intercepted."""
from playwright.sync_api import sync_playwright
from quiet import silent
import test_player_continuity as player


def check(p, phase):
    p.wait_for_timeout(310)
    result = p.evaluate("""() => {
      const t = document.querySelector('#toast'), a = t.getBoundingClientRect();
      const hits = [...document.querySelectorAll('.steps button,.mp-toolbar button,.mini-player button,#readAlong,#toFollow,.tabs a')]
        .filter(e => {
          const r = e.getBoundingClientRect();
          return r.width && r.height && r.left < a.right && r.right > a.left && r.top < a.bottom && r.bottom > a.top;
        }).map(e => e.id || e.className || e.innerText);
      return [t.innerText, a.top, a.bottom, hits, t.matches('.show:not([hidden])')];
    }""")
    print(phase, p.viewport_size, result)
    text, top, bottom, hits, shown = result
    assert shown and text and not hits and 0 <= top < bottom <= p.viewport_size['height'], result
    if phase == 'sync':
        assert 'Synced' in text or '已同步' in text, result


def run(browser, english):
    p = player.start(browser, english=english)
    p.evaluate('track.currentTime=8.35')
    p.wait_for_selector('.line.now[data-i="4"]')
    p.tap(player.TOGGLE)
    p.wait_for_function('track.paused')
    for w, h in [(390, 844), (480, 220), (320, 320), (568, 320)]:
        if w in (390, 320):
            p.evaluate("dispatchEvent(new Event('offline'))")
        p.set_viewport_size(dict(width=w, height=h))
        check(p, 'rotate')
        assert p.locator(player.TOGGLE).evaluate(player.HIT)
    for w, h in [(320, 320), (480, 220)]:
        player.resize(p, w, h)
        p.evaluate('scrollTo(0,0)')
        p.wait_for_timeout(200)
        p.evaluate("dispatchEvent(new Event('offline'))")
        check(p, 'offline')
        assert '5 / 12' in p.inner_text('.mp-compact-label')
        p.evaluate("""() => {
          queue.push({path:'/api/next/progress', body:{pack:'sample',step:'listen'}});
          dispatchEvent(new Event('online'));
        }""")
        check(p, 'sync')
        p.tap(player.TOGGLE)
        p.wait_for_function('!track.paused')
        p.tap(player.TOGGLE)
        p.wait_for_function('track.paused')
    p.tap('.mp-expand')
    p.wait_for_selector('#playAll')
    p.evaluate("scrollTo(0,0); dispatchEvent(new Event('offline'))")
    check(p, 'expanded')
    p.evaluate("notice('Ordinary notice')")
    assert p.inner_text('#toast') == 'Ordinary notice' and p.is_visible('#toast')
    p.goto('https://flow.invalid/#/m/sample/read')
    p.wait_for_selector('#readAlong')
    for w, h in [(480, 220), (320, 320), (568, 280)]:
        player.resize(p, w, h)
        p.evaluate("scrollTo(0,0); dispatchEvent(new Event('offline'))")
        check(p, 'read')
    p.close()


if __name__ == '__main__':
    player.errors = []
    player.MATERIAL.update(hard={}, vocabulary=[], notes=[], mine=[], body=' '.join(player.LINES))
    player.JS = player.JS.replace('DATA.ok();', 'window.queue=OUTBOX;window.notice=toast;DATA.ok();')
    player.HTML = player.HTML.replace('<head>', """<head><script>localStorage.setItem('flow-next-text',
        JSON.stringify({look:'big'}))</script>""")
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        for en in (True, False):
            run(browser, en)
        browser.close()
        assert not player.errors, player.errors
