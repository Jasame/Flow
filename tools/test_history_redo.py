"""Offline two-tab regression for history redo. No microphone, audio, or API access."""
import unittest
from test_learn_queue import browser_session, section


SCRIPT = """
const S = {user:{id:1}}, notices = [], posts = [], done = [];
let english = true, status = 0;
function closeSheet() { sheetEl.hidden=true; }
const toast = t => notices.push(t), zhEn = (zh, en) => english ? en : zh, esc = String;
const sheetEl = document.querySelector('#sheet'), sheetCard = sheetEl, host = document.querySelector('#host');
function openSheet(html, bind) { sheetCard.innerHTML = html; bind(sheetCard); }
const stop = () => {}, TTS = {stop}, CLIP = {stop}, micReady = () => true, aiVoiceNote = () => '';
const recBtn = () => '<button id="rsRec">record</button>';
const MIC = {stop, busy:()=>false, toggle:(_,s,callback)=>{window.finish=()=>callback(new Blob());}};
const DATA = {ready:Promise.resolve()}, dataForget = stop;
let say, hold, online;
async function dataGet() {
  return {id:'j7', say, done, items:[{i:2, text:'I went.', from:'goed', to:'went'}]};
}
async function request(path, body) {
  posts.push({path, body});
  if (hold) await new Promise(resolve=>window.release=resolve);
  if (status) throw {status};
  if (!online) throw {network:true};
  return {j:{ok:true}};
}
""" + section('00-head', 'function localKey', '// .up:') + section(
    '60-review', 'async function saveLearningAction', 'async function reviewView') + section('00-head', 'async function api(', 'const ICON =') + section('05-data', 'const SNAP =', 'function snapGet') + section(
    '01-audio-offline', 'const OUTBOX =', '// sent when the phone') + section(
    '86-history', 'const redoNorm =', 'async function historyWeekRow') + """
window.offer = kind => {
  say = kind === 'say';
  return say ? redoSayOffer(host,{id:'j7'}) : redoOffer(host,{id:'j7'},'I goed.');
};
window.queues = () => [OUTBOX.list('u1'),OUTBOX.list('u2')];
"""


class HistoryRedo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browser = cls.enterClassContext(browser_session())

    def pages(self, kind):
        ctx = self.browser.new_context(offline=True, service_workers='block')
        self.addCleanup(ctx.close)
        url = 'https://fixture.invalid/'
        ctx.route('**/*', lambda r: r.fulfill(content_type='text/html', body='<div id="host"></div><div id="sheet"></div>')
                  if r.request.url == url else r.abort())
        p, other = ctx.new_page(), ctx.new_page()
        for tab in (p, other):
            tab.set_default_timeout(1800)
            tab.goto(url)
        p.add_script_tag(content=SCRIPT)
        p.evaluate('offer', kind)
        p.click('#resayGo' if kind == 'say' else '#redoGo')
        if kind == 'write':
            p.fill('#redoIn', 'went')
        return p, other

    def act(self, p, kind):
        if kind == 'write':
            p.press('#redoIn', 'Enter')
        else:
            p.click('#rsRec')
            p.evaluate('if (window.finish) finish()')

    def test_switch(self):
        for kind in ('write', 'say'):
            for when in ('before', 'epoch', 'same-tab', 'pending'):
                with self.subTest(kind=kind, when=when):
                    p, other = self.pages(kind)
                    if when == 'pending':
                        p.evaluate('hold=true')
                        self.act(p, kind)
                    if when == 'epoch':
                        other.evaluate("localStorage.setItem('flow-snap-epoch',JSON.stringify('new'))")
                    elif when == 'same-tab':
                        p.evaluate('S.user={id:2}')
                    else:
                        other.evaluate("localStorage.setItem('flow-snap',JSON.stringify({v:1,owner:'u2'}))")
                    if when == 'pending':
                        p.evaluate('release()')
                    else:
                        self.act(p, kind)
                    self.assertEqual(p.evaluate('queues()'), [[], []])
                    if when != 'pending':
                        self.assertEqual(p.evaluate('done'), [])
                    self.assertEqual(p.evaluate('posts.length'), int(when == 'pending'))
                    self.assertIn('Account changed', p.evaluate('notices.join()'))

    def test_recording_completion_and_payload_after_switch(self):
        for stage in ('recording', 'payload'):
            with self.subTest(stage=stage):
                p, other = self.pages('say')
                p.evaluate('online=true')
                p.click('#rsRec')
                if stage == 'payload':
                    p.evaluate('finish(); MIC.payload = () => new Promise(resolve=>window.ready=resolve); void 0')
                    p.click('#rsAI')
                other.evaluate("localStorage.setItem('flow-snap-epoch',JSON.stringify('switched'))")
                p.evaluate('finish()' if stage == 'recording' else "ready('synthetic')")
                self.assertEqual(p.evaluate('posts.map(x=>x.path)'), [] if stage == 'recording'
                                 else ['/api/next/history/redo'])
                self.assertIn('Account changed', p.evaluate('notices.join()'))
                self.assertEqual(p.evaluate('queues()'), [[], []])

    def test_unconfirmed_keeps_previous_result_and_retries_once(self):
        for kind in ('write', 'say'):
            for mode in ('403', '503', 'quota', 'silent'):
                with self.subTest(kind=kind, mode=mode):
                    p, _ = self.pages(kind)
                    en = mode in ('403', 'quota')
                    p.evaluate('x=>english=x', en)
                    if kind == 'write':
                        p.evaluate("done.push({i:2,how:'write',ok:true})")
                        p.fill('#redoIn', 'wrong')
                    prior = p.evaluate('done')
                    if mode.isdigit():
                        p.evaluate('x=>status=x', int(mode))
                    elif mode == 'quota':
                        p.evaluate("Storage.prototype.setItem=()=>{throw new DOMException('full','QuotaExceededError')};void 0")
                    else:
                        p.evaluate("Storage.prototype.setItem=()=>{};void 0")
                    self.act(p, kind)
                    next_button = '#redoCheck' if kind == 'write' else '#rsNext'
                    self.assertEqual(p.evaluate('done'), prior)
                    self.assertEqual(p.evaluate('queues()'), [[], []])
                    self.assertTrue(p.is_disabled(next_button))
                    self.assertIn('Retry saving' if en else '重试保存', p.inner_text('[data-save-retry]'))
                    self.assertIn('还差一点' if kind == 'write' else '录好了', p.inner_text('.redo-res'))
                    if kind == 'write':
                        p.press('#redoIn', 'Enter')
                    else:
                        self.act(p, kind)
                    self.assertEqual(p.evaluate('posts.length'), 1)
                    p.evaluate('status=0;online=true;hold=true')
                    p.evaluate('''const retry=document.querySelector('[data-save-retry]');retry.click();retry.click()''')
                    self.assertEqual(p.evaluate('posts.length'), 2)
                    self.assertEqual(p.evaluate('done'), prior)
                    p.evaluate('release()')
                    p.wait_for_selector('[data-save-retry]', state='detached')
                    self.assertEqual(p.evaluate('posts[0]'), p.evaluate('posts[1]'))
                    self.assertEqual(p.evaluate('done'), [dict(i=2, how=kind, ok=False if kind == 'write' else None)])
                    self.assertTrue(p.is_enabled(next_button))

    def test_retry_after_switch_does_not_post(self):
        for kind in ('write', 'say'):
            with self.subTest(kind=kind):
                p, other = self.pages(kind)
                p.evaluate('status=403')
                self.act(p, kind)
                other.evaluate("localStorage.setItem('flow-snap-epoch',JSON.stringify('new'))")
                p.click('[data-save-retry]')
                self.assertIn('Account changed', p.inner_text('[data-redo-status]'))
                self.assertEqual(p.evaluate('posts.length'), 1)
                self.assertEqual(p.evaluate('queues()'), [[], []])
                self.assertEqual(p.evaluate('done'), [])

    def test_pending_result_preserves_prior_history_on_reopen(self):
        p, _ = self.pages('write')
        p.evaluate("done.push({i:2,how:'write',ok:true})")
        p.fill('#redoIn', 'wrong')
        self.act(p, 'write')
        p.click('#redoCheck')
        p.evaluate("offer('write')")
        self.assertIn('Pending sync', p.inner_text('#host'))
        self.assertEqual(p.inner_text('.redo-done'), '自己改对了 1 处')
        self.assertEqual(p.evaluate('OUTBOX.list().map(x=>x.body.ok)'), [False])
        self.assertEqual(p.evaluate('posts.length'), 1)
        p.evaluate("offer('say')")
        self.assertNotIn('Pending sync', p.inner_text('#host'))

    def test_current_owner(self):
        for kind in ('write', 'say'):
            for online in (False, True):
                with self.subTest(kind=kind, online=online):
                    p, _ = self.pages(kind)
                    p.evaluate('x=>online=x', online)
                    self.act(p, kind)
                    row = dict(i=2, how=kind, ok=True if kind == 'write' else None)
                    item = dict(path='/api/next/history/redo', body=dict(id='j7', **row))
                    self.assertEqual(p.evaluate('done'), [row] if online else [])
                    self.assertIn('Saved' if online else 'Pending sync', p.inner_text('[data-redo-status]'))
                    p.click('#redoCheck' if kind == 'write' else '#rsNext')
                    self.assertEqual(p.locator('.redo-done').count(), int(online))
                    self.assertEqual('Pending sync' in p.inner_text('#host'), not online)
                    self.assertEqual(p.evaluate('posts'), [item])
                    self.assertEqual(p.evaluate('queues()'), [[], []] if online else [[item], []])


if __name__ == '__main__':
    unittest.main()
