"""Two offline tabs, one real localStorage. Synthetic material responses only."""
import unittest
from playwright.sync_api import sync_playwright
from quiet import silent
from test_learn_queue import SRC, section

SCRIPT = """
const S={user:{id:7}}, MAT={}, OUTBOX={}, notices=[], posted=[];
const load=k=>JSON.parse(localStorage.getItem(k)), save=(k,v)=>v==null?localStorage.removeItem(k):localStorage.setItem(k,JSON.stringify(v));
const toast=x=>notices.push(x), zhEn=z=>z;
Object.defineProperty(navigator,'serviceWorker',{value:{controller:{postMessage:x=>posted.push(x)},addEventListener(){}}});
let reads=0, release, refresh;
function request(){reads++;return new Promise(resolve=>release=m=>resolve({t:JSON.stringify(m)}))}
const api=()=>new Promise(resolve=>refresh=resolve);
const pack=(v,id='p')=>({id,questions:[{prompt:'X',options:['A','B']}],sentences:[v],answers:[{answer:v==='v2'?1:0}],
  check_version:v,audio:{version:v,voices:['en']}});
function mount(){document.body.innerHTML=offChip('p');bindOffChip('p')}
function begin(){window.result=keepOffline('p',false)}
""" + section('05-data','  const DATA =','  // 全部材料') + section(
    '05-data',"  const SNAP =","  // Copying out") + (SRC/'06-offline.js').read_text() + section(
    '20-study','  function refreshStudyCopy','    const studyOwner =') + '\n}'


class OfflineTabs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = cls.enterClassContext(sync_playwright())
        silent(pw)
        cls.browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        c = self.browser.new_context(offline=True, service_workers='block')
        self.addCleanup(c.close)
        url = 'https://fixture.invalid/'
        c.route('**/*', lambda r: r.fulfill(body='<body></body>', content_type='text/html')
                if r.request.url == url else r.abort())
        self.a, self.b = c.new_page(), c.new_page()
        for p in (self.a, self.b):
            p.goto(url)
            p.add_script_tag(content=SCRIPT)
        self.a.evaluate('snapHome()')

    def newer(self, switch=False):
        if switch:
            self.b.evaluate("OFF.clear();save(SNAP,null);S.user.id=8;snapHome()")
        self.assertTrue(self.b.evaluate("OFF.put('r',pack('v2','r'))"))
        self.assertTrue(self.b.evaluate("begin();release(pack('v2'));result"))
        return self.b.evaluate("[localStorage['flow-offline'],localStorage['flow-snap']]")

    def unchanged(self, before):
        self.assertEqual(self.b.evaluate("[localStorage['flow-offline'],localStorage['flow-snap']]"), before)
        self.assertEqual(self.b.evaluate("OFF.get('p').answers[0].answer"), 1)
        self.assertEqual(self.a.evaluate('posted.length'), 0)
        self.assertFalse(self.a.evaluate("notices.some(x=>x.includes('正文已存'))"))

    def manual(self, switch):
        self.a.evaluate('mount()')
        self.a.click('button#keepOff')
        before = self.newer(switch)
        self.a.evaluate("release(pack('v1'))")
        self.a.wait_for_selector('#keepOff:not(:disabled)')
        self.unchanged(before)

    def test_same_owner(self):
        self.manual(False)

    def test_other_owner(self):
        self.manual(True)

    def test_cached_redownload(self):
        self.assertTrue(self.a.evaluate("begin();release(pack('v1'));result"))
        self.a.evaluate("localStorage.removeItem(OFF.key);posted.length=notices.length=0;mount()")
        self.newer()
        self.a.click('button#keepOff')
        self.a.evaluate("release(pack('v2'))")
        self.assertEqual(self.b.evaluate("OFF.get('p').check_version"), 'v2')

    def background(self, switch=False, key=False):
        self.a.evaluate("OFF.put('p',pack('v0'));study('p')")
        if key:
            self.a.evaluate("refresh({...pack('v1'),answers:undefined})")
            self.assertEqual(self.a.evaluate("reads"), 1)
        before = self.newer(switch)
        self.a.evaluate("release(pack('v1'))" if key else "refresh({...pack('v0'),answers:undefined})")
        self.unchanged(before)

    def test_public_refresh(self):
        self.background()

    def test_key_refresh(self):
        self.background(key=True)

    def test_switched_snapshot(self):
        self.background(switch=True)

    def test_switch_clear_window(self):
        self.a.evaluate("begin()")
        self.b.evaluate("OFF.clear();save(SNAP,null)")
        self.assertFalse(self.a.evaluate("release(pack('v1'));result"))
        self.assertIsNone(self.b.evaluate("load(OFF.key)"))

    def test_unreadable_slot(self):
        self.a.evaluate("begin()")
        before = self.newer()
        self.a.evaluate("() => { Storage.prototype.getItem=()=>{throw Error('denied')} }")
        self.assertFalse(self.a.evaluate("release(pack('v1'));result"))
        self.unchanged(before)

    def test_stale_page_cannot_recreate_previous_owner(self):
        before = self.newer(switch=True)
        self.a.evaluate("snapMaterial(materialPath('p'),pack('v0'))")
        self.assertFalse(self.a.evaluate("keepOffline('p',false)"))
        self.assertEqual(self.a.evaluate('reads'), 0)
        self.unchanged(before)

    def test_normal_refresh_updates_key(self):
        self.a.evaluate("OFF.put('p',pack('v0'));study('p')")
        self.a.evaluate("refresh({...pack('v2'),answers:undefined})")
        self.a.evaluate("release(pack('v2'))")
        self.assertEqual(self.b.evaluate("OFF.get('p').check_version"), 'v2')
        self.assertEqual(self.b.evaluate("OFF.get('p').answers[0].answer"), 1)

    def test_login_replaces_only_guest_cache(self):
        self.assertTrue(self.a.evaluate("S.user=null;snapHome();OFF.put('g',pack('v1','g'))"))
        self.assertTrue(self.b.evaluate("snapHome();begin();release(pack('v2'));result"))
        self.assertEqual(self.b.evaluate("Object.keys(OFF.all().mats)"), ['p'])
        self.assertFalse(self.a.evaluate("OFF.put('g',pack('v1','g'))"))
        self.assertEqual(self.b.evaluate("OFF.get('p').check_version"), 'v2')

    def test_unrelated_entry_can_merge(self):
        self.a.evaluate("begin()")
        self.b.evaluate("OFF.put('r',pack('v2','r'))")
        self.assertTrue(self.a.evaluate("release(pack('v1'));result"))
        self.assertEqual(self.b.evaluate("OFF.count()"), 2)


if __name__ == '__main__':
    unittest.main()
