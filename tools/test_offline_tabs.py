"""Two offline tabs, one real localStorage. Synthetic material responses only."""
import unittest
from test_learn_queue import SRC, section, browser_session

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
        cls.browser = cls.enterClassContext(browser_session())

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

    def test_late_cold_snapshot(self):
        self.a.evaluate("void study('p')")
        self.b.evaluate("void study('p');refresh({...pack('v2'),answers:undefined})")
        before = self.b.evaluate("localStorage['flow-snap']")
        self.assertEqual(self.b.evaluate("snapMaterialGet(materialPath('p')).check_version"), 'v2')
        self.a.evaluate("refresh({...pack('v1'),answers:undefined})")
        self.assertEqual(self.b.evaluate("localStorage['flow-snap']"), before)

    def test_late_preload(self):
        self.a.add_script_tag(content="const PRELOAD={frugal:()=>false,warm:()=>{}};" +
                               section('01-audio-offline','  async function preloadMaterial','  /* ---------- unlocking'))
        self.a.evaluate("void preloadMaterial('p')")
        self.b.evaluate("snapMaterial(materialPath('p'),pack('v2'))")
        self.a.evaluate("refresh(pack('v1'))")
        self.assertEqual(self.b.evaluate("snapMaterialGet(materialPath('p')).check_version"), 'v2')
        self.assertFalse(self.a.evaluate("!!MAT.p"))

    def test_recent_merge_unrelated(self):
        self.a.evaluate("void study('p')")
        self.b.evaluate("snapMaterial(materialPath('r'),pack('v2','r'))")
        self.a.evaluate("refresh(pack('v1'))")
        self.assertEqual(self.b.evaluate("snapMaterialGet(materialPath('p')).check_version"), 'v1')
        self.assertEqual(self.b.evaluate("snapMaterialGet(materialPath('r')).check_version"), 'v2')

    def mount_reader(self):
        toggle = section('22-study-read', "      pane.querySelectorAll('[data-ver]')", '      bindParasSwitch(')
        rewrite = section('22-study-read', "      const mk = pane.querySelector('#mkVar')", '      reader.onclick =')
        self.a.evaluate("""() => {
          document.body.innerHTML='<button id="mkVar">rewrite</button><button data-ver="o" aria-selected="true">original</button>';
          const pane=document.body,id='p',st={},rid=()=>'test',stopAlong=()=>{},read=()=>{};
          let m=MAT.p={...pack('v1'),answers:undefined,user_level:'A2'};
        """ + toggle + rewrite + "}")

    def test_late_rewrite_after_download(self):
        self.mount_reader()
        self.a.click('#mkVar')
        self.assertTrue(self.b.evaluate("begin();release(pack('v1'));result"))
        before = self.b.evaluate("localStorage['flow-offline']")
        self.a.evaluate("refresh({sentences:['rewrite'],cached:true})")
        self.assertEqual(self.a.evaluate("MAT.p.sentences"), ['rewrite'])
        self.assertEqual(self.b.evaluate("localStorage['flow-offline']"), before)
        self.assertEqual(self.b.evaluate("OFF.get('p').answers"), [{'answer':0}])

    def test_rewrite_and_toggle_keep_saved_key(self):
        self.mount_reader()
        self.assertTrue(self.b.evaluate("begin();release(pack('v1'));result"))
        self.b.evaluate("OFF.put('p',{...OFF.get('p'),title:'keep'})")
        self.a.click('#mkVar')
        self.a.evaluate("refresh({sentences:['rewrite'],cached:true})")
        saved = self.b.evaluate("OFF.get('p')")
        self.assertEqual(saved['title'], 'keep')
        self.assertEqual(saved['answers'], [{'answer':0}])
        self.assertEqual(saved['sentences'], ['rewrite'])
        self.b.evaluate("OFF.put('p',{...OFF.get('p'),title:'updated'})")
        self.a.click('[data-ver]')
        self.assertEqual(self.b.evaluate("OFF.get('p')"), dict(saved,title='updated',_showOriginal=True))

    def test_rewrite_rejects_different_options(self):
        self.mount_reader()
        self.b.evaluate("const other=pack('v1'); other.questions[0].options.reverse(); OFF.put('p',other)")
        before = self.b.evaluate("localStorage['flow-offline']")
        self.a.click('#mkVar')
        self.a.evaluate("refresh({sentences:['rewrite'],cached:true})")
        self.a.click('[data-ver]')
        self.assertEqual(self.b.evaluate("localStorage['flow-offline']"), before)

    def test_same_owner(self):
        self.manual(False)

    def test_other_owner(self):
        self.manual(True)

    def saved_chip(self):
        self.a.evaluate("""async () => {
          OFF.put('p',pack('v1'));
          const cache=await caches.open('flow-audio-v1');
          const [json,mp4]=offAudioUrls('p',OFF.get('p'));
          await cache.put(json,new Response('{"sentences":[{"s":0,"e":1}]}'));
          await cache.put(mp4,new Response('0000ftyp'));
          mount();
        }""")
        self.a.wait_for_function("document.querySelector('#offStatus')?.textContent.includes('正文和音频已存')",
                                 timeout=2500)

    def assert_unsaved_chip(self):
        self.a.wait_for_selector('button#keepOff', timeout=2500)
        self.assertEqual(self.a.inner_text('#keepOff'), '存到本机')
        self.assertEqual(self.a.evaluate("[OFF.has('p'),reads,posted.length]"), [False, 0, 0])

    def test_save_asks_to_keep_storage_once(self):
        # 存到本机 asks the browser not to reclaim the site's storage (B5 handoff 1215), on the learner's tap only
        for kept, want in ((False, 1), (True, 0)):
            self.a.evaluate("""kept => { window.asked = 0; Object.defineProperty(navigator, 'storage', { configurable: true,
              value: { persisted: () => Promise.resolve(kept), persist: () => { window.asked++; return Promise.resolve(true); } } }); }""", kept)
            self.a.evaluate('mount()')
            self.assertEqual(self.a.evaluate('asked'), 0)  # not when the page is only drawn
            self.a.click('button#keepOff')
            self.a.evaluate("release(pack('v1'))")
            self.a.wait_for_function('asked === %d' % want if want else 'true', timeout=2500)
            self.a.wait_for_timeout(100)
            self.assertEqual(self.a.evaluate('asked'), want)
            self.a.evaluate("OFF.clear()")

    def test_clear_removes_saved_chip(self):
        self.saved_chip()
        self.a.evaluate('OFF.clear()')
        self.assert_unsaved_chip()

    def test_eviction_removes_saved_chip(self):
        self.saved_chip()
        self.assertTrue(self.a.evaluate("OFF.max=1;OFF.put('q',pack('v2','q'))"))
        self.assert_unsaved_chip()
        self.assertTrue(self.a.evaluate("OFF.has('q')"))

    def test_other_tab_clears_saved_chip(self):
        for clear in ('localStorage.removeItem(OFF.key)', 'localStorage.clear()'):
            with self.subTest(clear=clear):
                self.saved_chip()
                self.b.wait_for_function("OFF.has('p')", timeout=2500)
                self.b.evaluate(clear)
                self.assert_unsaved_chip()

    def test_restored_page_rechecks_evicted_audio(self):
        self.saved_chip()
        self.assertTrue(self.a.evaluate("caches.delete('flow-audio-v1')"))
        self.a.evaluate("dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
        self.a.wait_for_function("document.querySelector('#offStatus').textContent.includes('音频未齐')",
                                 timeout=2500)
        self.assertEqual(self.a.evaluate("[OFF.has('p'),reads,posted.length]"), [True, 0, 0])

    def test_cached_redownload(self):
        self.assertTrue(self.a.evaluate("begin();release(pack('v1'));result"))
        self.a.evaluate("localStorage.removeItem(OFF.key);posted.length=notices.length=0;mount()")
        self.newer()
        self.a.click('button#keepOff')
        self.a.evaluate("release(pack('v2'))")
        self.assertEqual(self.b.evaluate("OFF.get('p').check_version"), 'v2')

    def background(self, switch=False, key=False):
        self.assertTrue(self.a.evaluate("OFF.put('p',pack('v0'))"))
        self.a.evaluate("study('p')")
        if switch:
            # Establish the old copy in both renderers before B clears it.
            self.b.wait_for_function("snapGet()?.owner==='u7' && OFF.get('p')?.check_version==='v0'", timeout=2500)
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

    def test_late_previous_cache_cannot_be_overwritten(self):
        self.assertTrue(self.a.evaluate("OFF.put('p',pack('v0'))"))
        self.b.wait_for_function("OFF.get('p')?.check_version==='v0'", timeout=2500)
        before = self.b.evaluate("save(SNAP,null);S.user.id=8;snapHome();localStorage[OFF.key]")
        self.assertIsNone(self.b.evaluate("OFF.get('p')"))
        self.assertFalse(self.b.evaluate("OFF.put('r',pack('v2','r'))"))
        self.assertEqual(self.b.evaluate("localStorage[OFF.key]"), before)

    def test_old_tab_cannot_refill_cleared_cache_while_new_home_is_loading(self):
        self.b.evaluate("OFF.clear();save(SNAP,null);save(SNAP_EPOCH,'next');pageEpoch=load(SNAP_EPOCH);S.user.id=8")
        self.a.wait_for_function("snapInvalidated()")
        self.assertFalse(self.a.evaluate("keepOffline('p',false)"))
        self.assertEqual(self.a.evaluate("reads"), 0)
        self.assertFalse(self.a.evaluate("OFF.put('p',pack('v1'))"))
        self.assertIsNone(self.b.evaluate("load(OFF.key)"))
        self.assertTrue(self.b.evaluate("snapHome();OFF.put('p',pack('v2'))"))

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
