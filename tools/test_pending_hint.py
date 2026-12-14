"""还有 N 条没上传 (06-pending.js): shown only when the queue has something, lists it, and 现在重试 sends it. Synthetic."""
import unittest
from test_learn_queue import SRC, browser_session

SCRIPT = """
const S={user:{id:7}}, OFF={get:id=>id==='p1'?{title:'Bread'}:null};
let queue=[], flushes=0, sendable=true;
const OUTBOX={list:()=>queue.slice(), flush:async()=>{flushes++; if(!sendable) return 0; const n=queue.length; queue=[]; return n}};
const zhEn=z=>z, fi=n=>'<i></i>', esc=s=>String(s);
function openSheet(html,onMount){const c=document.createElement('div');c.id='sheet';c.innerHTML=html;document.body.appendChild(c);onMount(c)}
""" + (SRC / '06-pending.js').read_text() + """
document.body.innerHTML='<nav class="tabs"><a data-nav="me">我的</a></nav><a data-nav="me" class="side">我的</a><div id="mePendingSlot" hidden></div>';
"""


class PendingHint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browser = cls.enterClassContext(browser_session())

    def setUp(self):
        c = self.browser.new_context(service_workers='block')
        self.addCleanup(c.close)
        url = 'https://fixture.invalid/'
        c.route('**/*', lambda r: r.fulfill(body='<body></body>', content_type='text/html')
                if r.request.url == url else r.abort())
        self.p = c.new_page()
        self.p.goto(url)
        self.p.add_script_tag(content=SCRIPT)

    def state(self):
        return self.p.evaluate("""() => ({
          counts: [...document.querySelectorAll('[data-nav="me"] .nav-up')].map(b => [b.textContent, b.getAttribute('aria-label')]),
          slotHidden: document.getElementById('mePendingSlot').hidden,
          row: (document.getElementById('mePending') || {}).innerText || null })""")

    def fill(self):
        self.p.evaluate("""() => { queue = [{path:'/api/next/review',body:{id:1}}, {path:'/api/next/review',body:{id:2}},
          {path:'/api/next/progress',body:{pack:'p1',step:'read'}}, {path:'/api/next/odd',body:{}}]; pendingShow(); }""")

    def test_nothing_queued_shows_nothing(self):
        self.p.evaluate('pendingShow()')
        s = self.state()
        self.assertEqual(s['counts'], [])
        self.assertTrue(s['slotHidden'])
        self.assertIsNone(s['row'])

    def test_count_on_every_me_entry_and_row(self):
        self.fill()
        s = self.state()
        self.assertEqual(s['counts'], [['4', '还有 4 条没上传']] * 2)
        self.assertFalse(s['slotHidden'])
        self.assertIn('还有 4 条没上传', s['row'])
        self.assertIn('查看', s['row'])
        # shown again (setNav calls it on every page) keeps one count per entry
        self.p.evaluate('pendingShow()')
        self.assertEqual(len(self.state()['counts']), 2)

    def test_signed_out_shows_nothing(self):
        self.fill()
        self.p.evaluate('S.user = null; pendingShow()')
        self.assertEqual(self.state()['counts'], [])

    def test_list_groups_by_kind_and_material(self):
        self.fill()
        self.p.evaluate("document.getElementById('mePending').click()")
        rows = self.p.evaluate("[...document.querySelectorAll('#pendingList .grow')].map(r => [...r.children].map(c => c.textContent).join(' ').trim())")
        self.assertEqual(rows, ['复习单词 2 条', '学习步骤 · Bread 1 条', '其他记录 1 条'])

    def test_retry_sends_and_clears(self):
        self.fill()
        self.p.evaluate("document.getElementById('mePending').click()")
        self.p.click('#pendingRetry')
        self.p.wait_for_function("document.getElementById('pendingNote').textContent === '都上传了。'")
        s = self.state()
        self.assertEqual(s['counts'], [])
        self.assertTrue(s['slotHidden'])
        self.assertEqual(self.p.evaluate('flushes'), 1)
        self.assertIn('没有了', self.p.inner_text('#pendingList'))

    def test_retry_that_fails_keeps_everything(self):
        self.fill()
        self.p.evaluate("sendable = false; document.getElementById('mePending').click()")
        self.p.click('#pendingRetry')
        self.p.wait_for_function("document.getElementById('pendingNote').textContent.indexOf('没传上去') >= 0")
        self.assertEqual(self.state()['counts'][0][0], '4')

    def test_offline_retry_does_not_send(self):
        self.fill()
        self.p.context.set_offline(True)
        self.p.wait_for_function("navigator.onLine === false")
        self.p.wait_for_function("document.getElementById('mePending').innerText.indexOf('联网后自动上传') >= 0")
        self.p.evaluate("document.getElementById('mePending').click()")
        self.p.click('#pendingRetry')
        self.assertIn('现在没网', self.p.inner_text('#pendingNote'))
        self.assertEqual(self.p.evaluate('flushes'), 0)


if __name__ == '__main__':
    unittest.main()
