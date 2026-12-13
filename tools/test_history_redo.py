"""Offline two-tab regression for history redo. No microphone, audio, or API access."""
import unittest
from test_learn_queue import browser_session, section


SCRIPT = """
const S = {user:{id:1}}, notices = [], posts = [], done = [];
const load = k => JSON.parse(localStorage.getItem(k)), save = (k,v) => localStorage.setItem(k,JSON.stringify(v));
const toast = t => notices.push(t), zhEn = (_, en) => en, esc = String;
const sheetEl = document.querySelector('#sheet'), sheetCard = sheetEl, host = document.querySelector('#host');
function openSheet(html, bind) { sheetCard.innerHTML = html; bind(sheetCard); }
const stop = () => {}, TTS = {stop}, CLIP = {stop}, micReady = () => true, aiVoiceNote = () => '';
const recBtn = () => '<button id="rsRec">record</button>';
const MIC = {stop, busy:()=>false, toggle:(_,s,callback)=>{window.finish=()=>callback(new Blob());}};
const DATA = {ready:Promise.resolve()}, dataForget = stop, rid = () => 'fixture';
let say, hold, online;
async function dataGet() {
  return {id:'j7', say, done, items:[{i:2, text:'I went.', from:'goed', to:'went'}]};
}
async function request(path, body) {
  posts.push({path, body});
  if (hold) await new Promise(resolve=>window.release=resolve);
  if (!online) throw {network:true};
  return {j:{}};
}
""" + section('00-head', 'async function api(', 'const ICON =') + section('05-data', 'const SNAP =', 'function snapGet') + section(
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

    def test_current_owner(self):
        for kind in ('write', 'say'):
            for online in (False, True):
                with self.subTest(kind=kind, online=online):
                    p, _ = self.pages(kind)
                    p.evaluate('x=>online=x', online)
                    self.act(p, kind)
                    row = dict(i=2, how=kind, ok=True if kind == 'write' else None)
                    item = dict(path='/api/next/history/redo', body=dict(id='j7', **row))
                    self.assertEqual(p.evaluate('done'), [row])
                    self.assertEqual(p.evaluate('posts'), [item])
                    self.assertEqual(p.evaluate('queues()'), [[], []] if online else [[item], []])


if __name__ == '__main__':
    unittest.main()
