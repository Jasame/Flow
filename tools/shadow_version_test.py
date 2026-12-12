"""Run the manual shadowing UI in Chromium with synthetic audio and simulated feedback. No server."""
from pathlib import Path

from playwright.sync_api import sync_playwright
from quiet import silent


def main():
    src = Path(__file__).resolve().parents[1] / 'flow/public/src/next'
    listen = (src / '21-study-listen.js').read_text()
    manual = listen[listen.index('    function shAvgHTML'):listen.index('    async function dictateMode')]
    history = (src / '86-history.js').read_text()
    again = history[history.index('    const again = r.kind'):history.index('    const head =', history.index('    const again = r.kind'))]
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome')
        page = browser.new_page()
        page.set_default_timeout(4000)
        page.route('**/*', lambda route: route.abort())
        page.set_content('<main></main>')
        page.add_script_tag(content="""
          const pane = document.querySelector('main'), id = 'demo', S = {user: true}, st = {}, LOOP = {};
          const m = {original: ['One.', 'Two.'], sentences: ['A.', 'B.', 'C.'],
                     shadow_version: 'original-v1', variant: {level: 'B1', shadow_version: 'B1-v1'}};
          const lines = () => st.showOriginal ? m.original : m.sentences;
          const noop = () => {}, empty = () => '', esc = x => x, zhEn = (zh, en) => en;
          const paintVersion = noop, followLast = noop, bindListenHead = noop, listenHead = empty, fi = empty;
          const ICON = {play: ''}, REC_MARK = '', SV = {on: () => false}, narration = noop;
          const micReady = () => true, micOpen = noop, micClose = noop, stripLabel = esc;
          const TTS = {stop: noop, say: (_, done) => done()}, NAR = {stop: noop};
          const CLIP = {stop: noop, mine: url => window.played = url};
          const recorderFor = () => ({start() { this.state = 'recording'; }, stop() {
            this.state = 'inactive'; this.ondataavailable({data: new Blob(['sample'])}); this.onstop();
          }});
          const historyFold = (_, kind, pack, version) => window.fold = version;
          const calls = [], rid = () => crypto.randomUUID ? crypto.randomUUID() : String(Math.random());
          const requestStream = async (_, body) => {
            calls.push(body);
            throw Object.assign(new Error('stale'), {code: 'shadow_version'});
          };
          const parts = () => window.path.split('/');
          async function reopen(version) {
            const r = {kind: 'shadow', again: '#/m/demo/listen'}, x = {shadow_version: version};
            """ + again + """
            window.path = again.slice(2);
            await shadowMode();
          }
        """ + manual)
        page.evaluate("reopen('B1-v1')")
        assert page.evaluate('fold') == 'B1-v1'
        assert page.locator('.txt').all_text_contents() == ['A.', 'B.', 'C.']

        def record(i, count):
            button = page.locator(f'[data-r="{i}"]')
            button.click()
            button.click()
            page.wait_for_function('n => calls.length >= n', arg=count)

        record(1, 1)
        page.locator('[data-ai="1"]').click()
        page.wait_for_function('calls.length === 2')
        assert page.evaluate('calls[0].request_id === calls[1].request_id')
        assert page.evaluate("calls[0].variant_level === 'B1' && calls[0].shadow_version === 'B1-v1' && calls[0].i === 1")
        assert 'Play back' in page.locator('.sh-out').nth(1).inner_text()
        page.locator('[data-c="1"]').click()
        assert page.evaluate("played.startsWith('blob:')")
        page.evaluate("m._shScores['B1-v1'][1] = 92; reopen('original-v1')")
        assert page.evaluate("fold === 'original-v1'")
        assert page.locator('.txt').all_text_contents() == ['One.', 'Two.']
        assert not page.locator('[data-sc="1"]').is_visible()
        record(1, 3)
        assert page.evaluate("!('variant_level' in calls[2]) && calls[2].shadow_version === 'original-v1'")
        page.evaluate("reopen('B1-old')")
        assert 'expired' in page.locator('main').inner_text() and not page.locator('[data-r]').count()
        # A pre-upgrade material may still be in the phone cache. Keep local comparison only.
        page.evaluate("delete m.variant.shadow_version; window.path = 'm/demo/listen/shadow'; st.showOriginal = false; shadowMode()")
        record(1, 3)
        assert 'Play back' in page.locator('.sh-out').nth(1).inner_text()
        assert page.evaluate("calls.length === 3")
        assert page.locator('[data-c="1"]').is_enabled()
        browser.close()
    print('Manual shadowing versions, retry and playback OK')


if __name__ == '__main__':
    main()
