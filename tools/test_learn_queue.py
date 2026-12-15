"""Isolated Chrome regression for learning actions. Run with Python + Playwright + Chrome."""
from pathlib import Path
from contextlib import contextmanager
from quiet import silent
import unittest
from playwright.sync_api import sync_playwright

SRC = Path(__file__).resolve().parents[1] / 'flow/public/src/next'


def section(name, start, end):
    text = (SRC / (name + '.js')).read_text()
    pos = text.index(start)
    return text[pos:text.index(end, pos)]


review = '60-review'
helper = 'async function saveLearningAction'
script = """
const view = document.body, pane = document.querySelector('#pane'), st = {blind:true};
let owner = 'a', studyOwner = owner, marked = 0, online = false, denied = true;
const snapOwner = () => owner, id = 'pack', esc = String;
""" + section('00-head', '  function rid(', '  // .up:') + section('00-head', '  function optionOrder(', '  function hasProfile(') + """
const zhEn = (zh,en) => en, toast = msg => { if (/Could not save sync records/.test(msg)) window.syncWarning = msg; }, markStep = () => marked++;
const m = {id, questions:[{prompt:'Test',options:['one','two']}], answers:[{answer:1}], check_version:'v1'};
const MAT = {pack:m}, OFF = {get:()=>m};
const STUDY_TABLET = {addEventListener(_,f){window.layout=f}}, lines=()=>[], studySide=()=>{};
const calls = [], store = new Map(), load = k => JSON.parse(store.get(k)||'null');
const save = (k,v) => {if (!denied) store.set(k,JSON.stringify(v))};
async function api(path,body) {
  calls.push(structuredClone({owner,path,body}));
  if (window.pause) await new Promise(resolve => window.resume = resolve);
  if (!online) throw {network:true};
  return {card:{state:'review'},correct:true,answer:1,label:'ok',known:true};
}
const shownMode='recognize', picShown=0, claim='know', detailed=()=>false;
let peek, left, undo, i=0, spent=0, doneN=0;
const c={id:1,mode:'recognize',state:'review'}, other=true, doneIds=new Set(), missed=new Map();
const tally={good:0}, tipSeen=()=>{}, keys=()=>{}, badge=()=>{}, haptic=()=>{}, ask=()=>{}, REDUCED=true;
""" + section('01-audio-offline','const OUTBOX =','\n  };') + '\n};\n' + (
    section(review,'const selfRated =','const OUTCOME =') + section(review,helper,'async function reviewView') if helper in (SRC/'60-review.js').read_text() else ''
) + section('21-study-listen','const RELISTEN =','// 先盲听') + section('20-study','const HELP = {','// Under the title') + (SRC/'23-study-check.js').read_text() + section(
    review,'const reviewOwner = snapOwner()','// 撤销: the latest') + """
window.start = kind => {
  if(kind==='check') check();
  if(kind==='relisten'){pane.innerHTML=relistenHTML();bindRelisten()}
  if(kind==='review') pane.innerHTML='<div class="review"><div class="ractions"><button onclick="rate(\\'good\\',100)">rate</button></div></div>';
};
window.state = () => [Number(!!st.relistened)+marked+doneN, calls, OUTBOX.list('a'), OUTBOX.list('b')];
"""
selectors = {'check':'[data-o="1"]','relisten':'[data-und="2"]','review':'.ractions button'}


@contextmanager
def browser_session():
    with sync_playwright() as pw:
        silent(pw)
        browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        try:
            yield browser
        finally:
            browser.close()


class LearningQueue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browser = cls.enterClassContext(browser_session())

    def test_offline_notice_yields_only_to_short_reading_retry(self):
        page = self.browser.new_page(viewport={'width':320,'height':320}, has_touch=True)
        self.addCleanup(page.close)
        page.route('**/*', lambda r: r.abort())
        page.set_default_timeout(3000)
        page.set_content('<div id="pane"></div><div class="toast" id="toast" role="status"></div>')
        page.add_style_tag(content='\n'.join(css.read_text() for css in sorted(SRC.glob('*.css'))))
        source = script.replace('toast = msg =>', 'unusedToast = msg =>')
        source += section('06-offline', '  function matchesReadingKey', '  function offAudioUrls')
        source += """
          const toastEl=document.querySelector('#toast'),offDownloads=new Map();
          OFF.count=()=>1;
          let refreshed=0;
          function refreshOffChip(){refreshed++}
          window.disconnect=()=>dispatchEvent(new Event('offline'));
        """ + section('00-head', '  function toast(', '  // An AI request') + section(
            '06-offline', "  function shortReadingRetry(", "  addEventListener('online',")
        page.add_script_tag(content=source)
        run = page.evaluate
        run("start('check'); disconnect()")
        visible = "toastEl.classList.contains('show') && !toastEl.hidden"
        self.assertTrue(run(visible))
        page.tap('[data-o="1"]')
        page.wait_for_selector('[data-save-retry]')
        self.assertFalse(run(visible))
        run('disconnect()')
        self.assertFalse(run(visible))
        self.assertEqual(run('refreshed'), 2)
        page.set_viewport_size({'width':320,'height':401})
        run('disconnect()')
        self.assertTrue(run(visible))
        run("document.querySelector('.chk-res').style.marginTop='650px'")
        page.set_viewport_size({'width':480,'height':400})
        page.wait_for_function("!toastEl.classList.contains('show') || toastEl.hidden", timeout=1200)
        self.assertTrue(run("""() => {
          const r = document.querySelector('[data-save-retry]').getBoundingClientRect();
          return r.top >= 0 && r.bottom <= innerHeight;
        }"""))
        run("toast('Ordinary notice'); disconnect()")
        page.set_viewport_size({'width':320,'height':320})
        page.wait_for_function('innerHeight === 320')
        page.tap('[data-save-retry]')
        self.assertTrue(run(visible))
        self.assertEqual(run('toastEl.textContent'), 'Ordinary notice')
        self.assertEqual(run('calls.length'), 2)
        run("denied=false")
        page.tap('[data-save-retry]')
        page.wait_for_selector('#chkGo')
        run('disconnect()')
        self.assertTrue(run(visible))
        self.assertNotEqual(run('toastEl.textContent'), 'Ordinary notice')
        run("toast('Newer notice')")
        page.set_viewport_size({'width':480,'height':220})
        self.assertTrue(run(visible))
        self.assertEqual(run('toastEl.textContent'), 'Newer notice')

    def scenario(self, kind, mode):
        page = self.browser.new_page(viewport={'width':340,'height':540}, has_touch=True)
        self.addCleanup(page.close)
        page.route('**/*', lambda route: route.abort())
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.set_content('<div class="study-head" data-at="check"></div><div id="pane"></div>')
        page.add_style_tag(content='\n'.join(css.read_text() for css in sorted(SRC.glob('*.css'))))
        page.add_script_tag(content=script + section('06-offline','  function matchesReadingKey','  function offAudioUrls'))
        run = page.evaluate
        run('start', kind)
        if mode == 'during':
            run('window.pause=true')
        if mode == 'stale':
            run("owner='b';denied=false")
        if mode == 'guest':
            run("owner=studyOwner='guest'")
        if mode == 'no-key':
            run('delete m.answers')
        if mode in ('no-version','offline-legacy','blank-version'):
            run('delete m.check_version; denied=false')
            if mode != 'offline-legacy':
                run('online=true')
            if mode == 'blank-version':
                run("m.check_version='  '")
            page.locator(selectors[kind]).tap()
            self.assertFalse(errors, errors)
            self.assertEqual(run('state()'), [0, [], [], []])
            self.assertIn('reload', page.locator('.fb').inner_text())
            self.assertTrue(page.locator('.fb').is_visible())
            return
        if mode == 'different-version':
            run("OFF.get=()=>({check_version:'v2'}); denied=false")
        page.locator(selectors[kind]).tap()
        if mode in ('guest','no-key','different-version','stale'):
            self.assertFalse(errors, errors)
            self.assertEqual(run('state().map(x=>x.length??x)'), [int(mode=='guest'),int(mode!='stale'),0,0])
            return
        if mode == 'during':
            run("owner='b';denied=false;resume()")
            self.assertEqual(run('state().map(x=>x.length??x)'), [0,1,0,0])
            return
        self.assertFalse(errors, errors)
        self.assertEqual(run('state()[0]'), 0)
        retry = page.locator('[data-save-retry]')
        self.assertTrue(retry.is_visible())
        self.assertGreaterEqual(retry.bounding_box()['height'], 44)
        self.assertEqual(retry.inner_text().lower(), 'retry saving')
        self.assertTrue(run("document.activeElement.matches('[data-save-retry]')"))
        if kind == 'check':
            self.assertFalse(run('!!window.syncWarning'))
            self.assertIn('Save not confirmed', page.locator('[role="alert"]').last.inner_text())
            run('layout()')
        if kind == 'relisten':
            run('pane.innerHTML=relistenHTML();bindRelisten()')
        if mode == 'switch':
            run("owner='b';denied=false")
            retry.tap()
            self.assertEqual(run('state().map(x=>x.length??x)'), [0,1,0,0])
            return
        retry.press('Enter')
        self.assertEqual(run('state()[0]'), 0)
        run("window.pause=true;denied=false;online="+str(mode=='online').lower())
        retry.tap()
        retry.evaluate('b=>b.click()')
        run('resume()')
        if kind == 'review':
            run("document.querySelector('.ractions button').click()")
        done, calls, queue, foreign = run('state()')
        self.assertFalse(errors, errors)
        self.assertEqual(done, 1)
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls, [calls[0]]*3)
        body = calls[0]['body']
        self.assertTrue(body.get('operation_id') or body.get('round_id'))
        self.assertEqual(queue, [] if mode=='online' else [{'path':'/api/next/'+kind,'body':body}])
        self.assertFalse(foreign)
        self.assertEqual(retry.count(), 0)

    def test_manual_download_key_after_cache_loss(self):
        source = script.replace('const MAT = {pack:m}, OFF = {get:()=>m};', 'const MAT = {pack:m};')
        source += section('06-offline', 'const OFF =', '  function offAudioUrls')
        source += section('06-offline', '  async function keepOffline', '  function keepTodayOffline')
        source += """
          const materialPath=x=>x, offAudioUrls=()=>[], dataGet=async()=>download;
          const download = {id, sentences:[], ...structuredClone(m)};
          Object.defineProperty(window,'localStorage',{value:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)}});
          delete m.answers; denied=false; start('check');
        """
        for loss in ('evict', 'unreadable'):
            for key in ('missing', 'older', 'changed', 'extra', 'same'):
                with self.subTest(loss=loss, key=key):
                    page = self.browser.new_page()
                    self.addCleanup(page.close)
                    page.route('**/*', lambda route: route.abort())
                    page.set_content('<div class="study-head" data-at="check"></div><div id="pane"></div>')
                    page.add_script_tag(content=source)
                    page.evaluate("""async ([loss,key]) => {
                      if (key==='missing') delete download.check_version;
                      if (key==='older') download.check_version='v0';
                      if (key==='changed') download.questions[0].options.reverse();
                      if (key==='extra') download.answers.push({answer:0});
                      if (!await keepOffline(id,true) || !OFF.has(id)) throw Error('download failed');
                      if (loss==='evict') {
                        let now=Date.now();
                        Date.now=()=>++now;
                        for(let i=0;i<OFF.max;i++) OFF.put('other'+i,{id:'other'+i});
                      } else store.get=k=>k===OFF.key ? undefined : Map.prototype.get.call(store,k);
                    }""", [loss,key])
                    self.assertFalse(page.evaluate('OFF.has(id)'))
                    self.assertEqual(page.evaluate('!!m.answers'), key=='same')
                    page.locator(selectors['check']).click()
                    done, calls, queue, foreign = page.evaluate('state()')
                    self.assertEqual(done, int(key=='same'))
                    self.assertEqual(len(calls), 1)
                    self.assertEqual(calls[0]['body']['check_version'], 'v1')
                    self.assertEqual(queue, [{'path':'/api/next/check','body':calls[0]['body']}] if key=='same' else [])
                    self.assertFalse(foreign)
                    page.close()

    def test_resave_after_background_refresh(self):
        source = script.replace('const MAT = {pack:m}, OFF = {get:()=>m};', 'const MAT = {pack:m};')
        source += (SRC/'06-offline.js').read_text() + """
          const materialPath=x=>x, dataGet=async()=>download;
          const download = {id, sentences:[], ...structuredClone(m)};
          Object.defineProperty(window,'localStorage',{value:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)}});
          denied=false; delete m.answers; start('check');
          MAT[id]=structuredClone(m);
          if (!OFF.put(id,download)) throw Error('initial save failed');
          pane.insertAdjacentHTML('beforebegin',offChip(id)); bindOffChip(id);
        """
        for mode in ('reclaim','same','older','missing','changed','extra','foreign','wrong-id',
                     'expired','new-options','switch','stale-button'):
            with self.subTest(mode=mode):
                page = self.browser.new_page()
                self.addCleanup(page.close)
                page.route('**/*', lambda route: route.abort())
                page.set_content('<div class="study-head" data-at="check"></div><div id="pane"></div>')
                page.add_script_tag(content=source)
                self.assertIn('正文已存', page.inner_text('#keepOff'))
                page.evaluate("""mode=>{
                  store.delete(OFF.key);
                  window.dispatchEvent(new Event('focus'));
                  if (mode==='older') download.check_version='v0';
                  if (mode==='missing') delete download.check_version;
                  if (mode==='changed') download.questions[0].options.reverse();
                  if (mode==='extra') download.answers.push({answer:0});
                }""",mode)
                if mode=='stale-button':
                    page.evaluate("owner='b'")
                    page.click('#keepOff')
                    self.assertFalse(page.evaluate('OFF.has(id)'))
                    self.assertIn('存到本机', page.inner_text('#keepOff'))
                    page.close()
                    continue
                if mode=='reclaim':
                    self.assertEqual(page.locator('button#keepOff').count(), 1)
                    self.assertIn('存到本机', page.inner_text('#keepOff'))
                    page.click('#keepOff')
                    self.assertIn('正文已存', page.inner_text('#keepOff'))
                else:
                    self.assertTrue(page.evaluate("keepOffline(id,true)"))
                page.evaluate("""mode=>{
                  if(mode==='wrong-id') OFF.put(id,{...download,id:'other'});
                  if(mode==='foreign') save(OFF.key,{...OFF.all(),owner:'b'});
                  if(mode==='expired') MAT[id].check_version='v2';
                  if(mode==='new-options') MAT[id].questions[0].options.reverse();
                  if(mode==='switch') owner='b';
                }""",mode)
                self.assertFalse(page.evaluate('!!m.answers'))
                page.locator(selectors['check']).click()
                done, calls, queue, foreign = page.evaluate('state()')
                ok = mode in ('reclaim','same')
                self.assertEqual(done, int(ok))
                self.assertEqual(len(calls), int(mode!='switch'))
                self.assertFalse(foreign)
                self.assertEqual(queue, [{'path':'/api/next/check','body':calls[0]['body']}] if ok else [])
                if ok:
                    self.assertEqual(queue[0]['body']['check_version'],'v1')
                    self.assertIn('答对了',page.inner_text('.fb'))
                page.close()

    def reading_page(self, owner='u7', version='v1', offline=False):
        if not hasattr(self, 'reading_context'):
            self.reading_context = self.browser.new_context(service_workers='block')
            self.addCleanup(self.reading_context.close)
            self.reading_context.route('**/*', lambda r: r.fulfill(content_type='text/html',
                body='<div class="study-head" data-at="check"></div><div id="pane"></div>')
                if r.request.url == 'https://quiz.invalid/' else r.abort())
        page = self.reading_context.new_page()
        page.set_default_timeout(2500)
        page.goto('https://quiz.invalid/')
        # Use the shipped storage helpers so both pages see the same queue, including read failures.
        source = script[:script.index('const calls =')] + 'const calls=[];' + section(
            '00-head','  function localKey','  function rid(') + script[script.index('async function api('):]
        page.add_script_tag(content=source + section('05-data', '  const SNAP_EPOCH', '  const snapOwner') + section('06-offline','  function matchesReadingKey','  function offAudioUrls'))
        page.evaluate("""([who,version,offline])=>{
          window.S={user:who==='guest'?null:{id:Number(who.slice(1))}};
          owner=studyOwner=who; denied=false;online=!offline;
          m.check_version=version;
          m.questions.push({prompt:'Second prompt',options:['A','B']});
          m.answers.push({answer:1,evidence:'Private evidence'});
          api=async(path,body)=>{
            calls.push(structuredClone({owner,path,body}));
            if (!online) throw {network:true};
            return {correct:body.choice===1,answer:1,evidence:'Private evidence'};
          };
          start('check');
        }""", [owner,version,offline])
        return page

    def interrupted(self, **kwargs):
        page = self.reading_page(**kwargs)
        page.click('[data-o="0"]')
        page.click('#chkGo')
        self.assertEqual(page.locator('.q').get_attribute('data-q'), '1')
        body = page.evaluate('calls[0].body')
        page.close()
        return body

    def test_resume_reading_without_resubmission(self):
        first = self.interrupted()
        p = self.reading_page()
        self.assertEqual(p.locator('.q').get_attribute('data-q'), '1')
        self.assertEqual(p.evaluate('calls'), [])
        p.evaluate('layout()')
        p.click('[data-o="1"]')
        p.click('#chkGo')
        self.assertEqual(p.inner_text('.chk-score b'), '1 / 2')
        self.assertEqual(p.evaluate('calls.map(x=>x.body.index)'), [1])
        self.assertEqual(p.evaluate('calls[0].body.round_id'), first['round_id'])
        p.click('.chk-it[data-k="0"]')
        self.assertIn('incorrect', p.inner_text('.fb').lower())
        self.assertNotIn('undefined', p.inner_text('.fb'))
        self.assertEqual(p.evaluate('calls.length'), 1)
        p.evaluate("start('check')")
        self.assertEqual(p.locator('.q').get_attribute('data-q'), '0')
        p.click('[data-o="1"]')
        self.assertNotEqual(p.evaluate('calls[1].body.round_id'), first['round_id'])

    def test_short_reading_review_keeps_feedback_below_text(self):
        self.interrupted()
        p = self.reading_page()
        p.add_style_tag(content='\n'.join(css.read_text() for css in sorted(SRC.glob('*.css'))))
        p.evaluate("""() => {
          document.documentElement.lang = 'en';
          document.documentElement.dataset.look = 'big';
          m.questions.forEach(q => {
            q.prompt = 'Which place was open for readers who needed a quiet place to study on Saturday morning?';
            q.options = ['The park near the station was closed while the benches were being repaired.',
                         'The library was open to students who wanted to borrow books for the weekend.'];
          });
          layout();
        }""")
        p.click('[data-o="0"]')
        p.click('#chkGo')
        for k in (0, 1):
            p.click(f'.chk-it[data-k="{k}"]')
            p.set_viewport_size(dict(width=320, height=568))
            self.assertEqual(p.locator('.chk-res').evaluate('e => getComputedStyle(e).position'), 'sticky')
            for w, h in [(568, 320), (320, 320), (480, 220)]:
                p.set_viewport_size(dict(width=w, height=h))
                self.assertTrue(p.evaluate("""() => {
                  window.scrollTo(0, 0);
                  const top = document.querySelector('.chk-res').getBoundingClientRect().top;
                  return [...document.querySelectorAll('.prompt, .chk-o:not(.gone) .ans')]
                    .every(el => el.getBoundingClientRect().bottom <= top);
                }"""), (k, w, h))
            p.click('#chkGo')
        self.assertEqual(p.evaluate('calls.map(x=>x.body.index)'), [1])

    def test_reading_resume_is_scoped(self):
        self.interrupted()
        for owner,version in [('u8','v1'),('guest','v1'),('u7','v2'),('u7',None),('u7','  ')]:
            p=self.reading_page(owner,version)
            self.assertEqual(p.locator('.q').get_attribute('data-q'),'0')
            self.assertEqual(p.evaluate('calls'),[])
            if not version or not version.strip():
                p.click('[data-o="1"]')
                self.assertEqual(p.evaluate('calls'),[])
            p.close()

    def test_resume_data_and_corruption(self):
        body = self.interrupted()
        p = self.reading_page()
        key = 'flow-next-steps-check:u7:pack'
        expected = dict(owner='u7', pack='pack', version='v1', round=body['round_id'], marks=[False,None])
        self.assertEqual(p.evaluate('key=>JSON.parse(localStorage.getItem(key))', key), expected)
        for bad in [None, dict(expected, marks=[False,True]), dict(expected, marks=['yes',None]),
                    dict(expected, marks=[False]), dict(expected, round='invalid!'), dict(expected, pack='other'),
                    dict(expected, owner='u8'), dict(expected, version='')]:
            p.evaluate("""([key,item])=>{
              localStorage.setItem(key,item?JSON.stringify(item):'{'); start('check');
            }""", [key,bad])
            self.assertEqual(p.locator('.q').get_attribute('data-q'), '0')
        self.assertFalse(p.evaluate('calls.length'))
        p.click('[data-o="1"]')
        p.click('#chkGo')
        self.assertNotEqual(p.evaluate('calls[0].body.round_id'), body['round_id'])

    def test_offline_resume_and_guest(self):
        first = self.interrupted(offline=True)
        p = self.reading_page(offline=True)
        self.assertEqual(p.locator('.q').get_attribute('data-q'), '1')
        self.assertEqual(p.evaluate('calls'), [])
        p.click('[data-o="1"]')
        p.click('#chkGo')
        self.assertEqual(p.inner_text('.chk-score b'), '1 / 2')
        self.assertEqual(p.evaluate('calls[0].body.round_id'), first['round_id'])
        self.assertIsNone(p.evaluate("localStorage.getItem('flow-next-steps-check:u7:pack')"))
        self.interrupted(owner='guest')
        guest = self.reading_page(owner='guest')
        self.assertEqual(guest.locator('.q').get_attribute('data-q'), '0')

    def test_unavailable_resume_storage_does_not_block_grading(self):
        p = self.reading_page()
        p.evaluate("""() => {
          Storage.prototype.setItem=()=>{throw Error('quota')};
          Storage.prototype.getItem=()=>{throw Error('denied')};
          start('check');
        }""")
        for choice in (0,1):
            p.click(f'[data-o="{choice}"]')
            p.click('#chkGo')
        self.assertEqual(p.inner_text('.chk-score b'), '1 / 2')

    def test_resumed_account_switch_and_denied_removal(self):
        self.interrupted()
        p = self.reading_page()
        p.evaluate("localStorage.setItem('flow-snap', JSON.stringify({v:1,owner:'u8'}))")
        p.click('[data-o="1"]')
        self.assertFalse(p.evaluate('calls.length'))
        self.assertIn('Account changed', p.inner_text('.fb'))
        p.evaluate("""() => {
          localStorage.removeItem('flow-snap');
          Storage.prototype.removeItem=()=>{throw Error('denied')};
        }""")
        p.click('[data-o="1"]')
        p.click('#chkGo')
        self.assertEqual(p.inner_text('.chk-score b'), '1 / 2')
        p.close()
        self.assertEqual(self.reading_page().locator('.q').get_attribute('data-q'), '0')

    def test_saved_version_mismatch_guidance(self):
        p = self.reading_page(offline=True)
        p.evaluate("OFF.get=()=>({...m,check_version:'v2'})")
        p.click('[data-o="0"]')
        self.assertIn('reopen', p.inner_text('.fb'))
        self.assertTrue(p.locator('[data-o="0"]').is_enabled())
        self.assertEqual(p.evaluate("[marked,OUTBOX.list('u7').length]"), [0,0])
        self.assertIsNone(p.evaluate("localStorage.getItem('flow-next-steps-check:u7:pack')"))

    def test_concurrent_flush_in_separate_tabs(self):
        a, b = self.reading_page(), self.reading_page()
        for page in (a, b):
            page.evaluate("""() => {
              window.DATA={ready:Promise.resolve()}; S.csrf='fixture'; window.refreshHome=async()=>{};
              api=async path=>{calls.push(path); if(window.hold) await window.hold};
            }""")
        a.evaluate("""() => {
          OUTBOX.push({path:'/api/next/relisten',body:{pack:id,understood:1}});
          window.hold=new Promise(resolve=>window.release=resolve);
          window.job=OUTBOX.flush();
        }""")
        a.wait_for_function('calls.length === 1')
        b.wait_for_function('OUTBOX.list().length === 1')
        b.evaluate('window.other=OUTBOX.flush().then(n=>window.done=n); void 0')
        b.wait_for_function('window.done === 0')
        self.assertEqual(b.evaluate('calls'), [])
        a.evaluate('release()')
        self.assertEqual(a.evaluate('window.job'), 1)
        b.wait_for_function('OUTBOX.list().length === 0')
        self.assertEqual(b.evaluate('OUTBOX.flush()'), 0)
        self.assertEqual(a.evaluate('calls'), ['/api/next/relisten'])

    def test_concurrent_offline_answers_share_one_queue_slot(self):
        first = self.interrupted()
        pages = [self.reading_page(offline=True) for _ in range(2)]
        key = 'flow-next-steps-check:u7:pack'
        initial = pages[0].evaluate('k=>localStorage.getItem(k)', key)
        for p in pages:
            p.evaluate("""() => {
              // Both submissions must enter the network path before either can enqueue.
              api = () => new Promise((_, reject) => { window.fail = () => reject({network:true}); });
            }""")
        faults = ('throw', 'error', 'blocked')
        for mode in ('native', 'missing', 'denied', 'mixed', *faults):
            for turn in range(5):
                with self.subTest(mode=mode, turn=turn):
                    # Each race is a new attempt. Both pages resume exactly the same round.
                    first['round_id'] = f'check-{mode}-{turn}'
                    initial = pages[0].evaluate("([s,r])=>JSON.stringify({...JSON.parse(s),round:r})", [initial,first['round_id']])
                    pages[0].evaluate("""([k,v]) => {
                      localStorage.removeItem(OUTBOX.key(owner)); localStorage.setItem(k,v);
                    }""", [key, initial])
                    clicked = pages[0].evaluate('Math.floor(Date.now()/1000)')
                    for i, p in enumerate(pages):
                        p.wait_for_function('([k,v])=>localStorage.getItem(k)===v && !OUTBOX.list().length',
                                            arg=[key, initial])
                        p.evaluate("""([mode,i]) => {
                          delete navigator.locks;
                          delete indexedDB.open;
                          // A still has Web Locks but no usable IDB. B has only IDB.
                          if (!i && ['throw','error','blocked'].includes(mode)) {
                            indexedDB.open=()=>{
                              if (mode==='throw') throw new DOMException('denied','SecurityError');
                              const req={};
                              setTimeout(()=>req['on'+mode](),0);
                              return req;
                            };
                          }
                          if (mode==='missing' || (i && ['mixed','throw','error','blocked'].includes(mode)))
                            Object.defineProperty(navigator,'locks',{value:undefined,configurable:true});
                          if (mode==='denied') Object.defineProperty(navigator,'locks',{configurable:true,
                            value:{request:()=>Promise.reject(new Error('denied'))}});
                          marked=0; window.fail=null; start('check');
                          document.querySelector('[data-o="'+i+'"]').onclick();
                        }""", [mode, i])
                        p.wait_for_function('!!window.fail')
                    at = pages[0].evaluate('Date.now()+60')
                    for p in pages:
                        p.evaluate('t=>{setTimeout(fail, t-Date.now())}', at)
                    for i, p in enumerate(pages):
                        if mode in faults and not i:
                            p.wait_for_selector('[data-save-retry]', timeout=1500)
                            self.assertIn('Save not confirmed', p.inner_text('.fb'))
                            self.assertTrue(p.is_enabled('[data-save-retry]'))
                        else:
                            p.wait_for_function("document.querySelector('#chkGo') || document.querySelector('.fb').textContent.includes('Reopen')")
                    wins = [p.evaluate('marked') for p in pages]
                    self.assertEqual(sorted(wins), [0, 1])
                    winner = wins.index(1)
                    if mode in faults:
                        self.assertEqual(winner, 1)
                        pages[0].evaluate('delete indexedDB.open')
                        pages[0].click('[data-save-retry]')
                        pages[0].wait_for_function("document.querySelector('.fb').textContent.includes('Reopen')")
                        self.assertEqual(pages[0].evaluate('marked'), 0)
                    self.assertIn('Reopen', pages[1-winner].inner_text('.fb'))
                    for p in pages:
                        p.wait_for_function('OUTBOX.list().length===1')
                        body = p.evaluate('OUTBOX.list()[0].body')
                        # when it was answered, not when it was queued or sent (G1 batch 2): the winner's own click
                        self.assertTrue(clicked <= body['at'] <= pages[0].evaluate('Date.now()/1000'), (clicked, body['at']))
                        self.assertEqual(body, dict(first, index=1, choice=winner, at=body['at']))
        stamps = pages[0].evaluate("""() => new Promise((resolve,reject)=>{
          const req=indexedDB.open('flow-reading-queue');
          req.onsuccess=()=>{const db=req.result, read=db.transaction('mutex').objectStore('mutex').getAll();
            read.onsuccess=()=>resolve(read.result); db.close()};
          req.onerror=reject;
        })""")
        self.assertEqual(len(stamps), 1)
        self.assertEqual(len(stamps[0]), 32)
        for stamp in stamps[0]:
            self.assertRegex(stamp, r'^[0-9a-f]{64}$')

    def test_stale_renderer_cannot_confirm_an_already_queued_answer(self):
        first = self.interrupted()
        a, b = (self.reading_page(offline=True) for _ in range(2))
        # Adjacent minute buckets must still agree when the first commit is just before the boundary.
        a.evaluate('() => { Date.now = () => 119999; }')
        b.evaluate('() => { Date.now = () => 120001; }')
        # Freeze only B's view of progress and queue until after its submit.
        b.evaluate("""() => {
          const get = Storage.prototype.getItem, keys = [OUTBOX.key(owner),'flow-next-steps-check:u7:pack'];
          const old = new Map(keys.map(k=>[k,localStorage.getItem(k)]));
          Storage.prototype.getItem=function(k){ return old.has(k) ? old.get(k) : get.call(this,k); };
          window.restore=()=>Storage.prototype.getItem=get;
        }""")
        a.click('[data-o="0"]')
        a.wait_for_selector('#chkGo')
        b.click('[data-o="1"]')
        b.wait_for_function("document.querySelector('.fb').textContent.includes('Reopen')")
        b.evaluate("restore();void 0")
        self.assertEqual(b.evaluate('marked'), 0)
        self.assertEqual(a.evaluate('OUTBOX.list().map(x=>x.body)'), [dict(first,index=1,choice=0,at=119.999)])  # a's clock

    def test_aborted_claim_does_not_queue_or_confirm_and_can_retry(self):
        self.interrupted()
        p = self.reading_page(offline=True)
        p.evaluate("""() => {
          const put = IDBObjectStore.prototype.put;
          IDBObjectStore.prototype.put = function(...args) {
            const req = put.apply(this, args);
            IDBObjectStore.prototype.put = put;
            this.transaction.abort();
            return req;
          };
        }""")
        p.click('[data-o="1"]')
        p.wait_for_selector('[data-save-retry]')
        self.assertEqual(p.evaluate('[marked, OUTBOX.list()]'), [0, []])
        p.click('[data-save-retry]')
        p.wait_for_selector('#chkGo')
        self.assertEqual(p.evaluate('[marked, OUTBOX.list().length]'), [1, 1])

    def delay_queue_open(self, p):
        p.evaluate("""() => {
          const open = indexedDB.open.bind(indexedDB);
          indexedDB.open=(...args)=>{
            const handlers={};
            window.grant=()=>new Promise(resolve=>{
              const req=open(...args);
              req.onupgradeneeded=()=>{ handlers.result=req.result; handlers.onupgradeneeded(); };
              req.onsuccess=()=>{ handlers.result=req.result; handlers.onsuccess(); resolve(); };
            });
            return handlers;
          };
        }""")

    def test_account_change_while_waiting_for_queue_lock(self):
        self.interrupted()
        p = self.reading_page(offline=True)
        self.delay_queue_open(p)
        p.evaluate("""() => {
          window.finished=document.querySelector('[data-o="1"]').onclick();
        }""")
        p.wait_for_function('!!window.grant')
        p.evaluate("async()=>{owner='u8'; S.user.id=8; grant(); await finished}")
        self.assertEqual(p.evaluate("[marked,OUTBOX.list('u7'),OUTBOX.list('u8')]"), [0, [], []])
        self.assertEqual(p.locator('[data-save-retry]').count(), 0)

    def test_account_epoch_without_snapshot_stops_old_reading_page(self):
        for stage in ('before', 'retry', 'response'):
            with self.subTest(stage=stage):
                p = self.reading_page(offline=True)
                other = self.reading_page()
                if stage == 'retry':
                    p.evaluate("() => { indexedDB.open=()=>{throw Error('denied')} }")
                    p.click('[data-o="1"]')
                    p.wait_for_selector('[data-save-retry]')
                if stage == 'response':
                    p.evaluate("() => { api=async()=>{ calls.push(1); return new Promise(r=>window.finish=()=>r({correct:true,answer:1})) } }")
                    p.click('[data-o="1"]')
                other.evaluate("v=>localStorage.setItem('flow-snap-epoch',JSON.stringify(v))", stage)
                p.wait_for_function('snapInvalidated()')
                if stage == 'before':
                    p.click('[data-o="1"]')
                if stage == 'response':
                    p.evaluate('finish()')
                p.wait_for_function("document.querySelector('.fb').textContent.includes('Account changed')")
                self.assertEqual(p.locator('[data-save-retry]').count(), 0)
                self.assertEqual(p.evaluate('[calls.length,marked,OUTBOX.list()]'), [int(stage!='before'),0,[]])
                p.close()
                other.close()

    def test_unavailable_queue_lock_requires_explicit_retry(self):
        self.interrupted()
        p = self.reading_page(offline=True)
        p.evaluate("""() => {
          Object.defineProperty(navigator,'locks',{value:undefined,configurable:true});
          indexedDB.open=()=>{throw Error('denied')};
        }""")
        p.click('[data-o="1"]')
        retry = p.locator('[data-save-retry]')
        retry.wait_for()
        self.assertEqual(p.evaluate('[marked,OUTBOX.list()]'), [0, []])
        p.evaluate('delete indexedDB.open')
        self.delay_queue_open(p)
        retry.click()
        p.wait_for_function('!!window.grant && !document.querySelector("[data-save-retry]").disabled',timeout=4000)
        p.evaluate('grant()')
        self.assertEqual(p.evaluate('[marked,OUTBOX.list()]'), [0, []])
        p.evaluate('delete indexedDB.open')
        retry.click()
        p.wait_for_selector('#chkGo')
        self.assertEqual(p.evaluate('[marked,OUTBOX.list().length]'), [1, 1])

    def test_two_resumed_tabs_keep_first_offline_choice(self):
        for choice in (0, 1):
            with self.subTest(choice=choice):
                self.interrupted()
                a = self.reading_page(offline=True)
                b = self.reading_page(offline=True)
                a.click('[data-o="0"]')
                a.wait_for_selector('#chkGo')
                b.click(f'[data-o="{choice}"]')
                self.assertIn('Reopen', b.inner_text('.fb'))
                self.assertEqual(b.evaluate('calls'), [])
                self.assertEqual(b.evaluate('marked'), 0)
                a.click('#chkGo')
                self.assertIn('first answer synced', a.inner_text('.chk-local'))
                self.assertEqual(b.evaluate('OUTBOX.list().map(x=>x.body.choice)'), [0])
                a.evaluate("""() => {
                  window.S.csrf='fixture';window.DATA={ready:Promise.resolve()};
                  window.request=async()=>({j:{user:{id:7,csrf:'fixture',storage:'ok',terms:'ok'}}});
                  window.refreshHome=async()=>{};online=true;
                  OUTBOX.push({path:'/api/next/relisten',body:{pack:id,understood:1}});
                }""")
                self.assertEqual(a.evaluate('OUTBOX.flush()'), 2)
                self.assertEqual(a.evaluate('calls.map(c=>c.path.split("/").pop())'), ['check','check','relisten'])
                # The writer must be empty immediately. Other renderer processes
                # receive the localStorage update asynchronously.
                self.assertEqual(a.evaluate('OUTBOX.list()'), [])
                b.wait_for_function('OUTBOX.list().length === 0', timeout=3000)
                self.assertEqual(b.evaluate('OUTBOX.list()'), [])
                a.close()
                b.close()

    def test_late_network_failure_rechecks_progress_and_owner(self):
        for change in ('answer', 'account', 'pending'):
            with self.subTest(change=change):
                first = self.interrupted()
                a = self.reading_page(offline=True)
                b = self.reading_page()
                b.evaluate("""() => {
                  api=async(path,body)=>{
                    calls.push({path,body});
                    await new Promise(resolve=>window.release=resolve);
                    throw {network:true};
                  };
                }""")
                b.click('[data-o="1"]')
                b.wait_for_function('!!window.release')
                if change == 'answer':
                    a.click('[data-o="0"]')
                    a.wait_for_selector('#chkGo')
                elif change == 'account':
                    a.evaluate("localStorage.setItem('flow-snap',JSON.stringify({v:1,owner:'u8'}))")
                else:
                    a.evaluate("body=>OUTBOX.push({path:'/api/next/check',body})",dict(first,index=1,choice=0))
                b.evaluate('release()')
                b.wait_for_selector('.fb:not(:empty)')
                self.assertIn('Reopen', b.inner_text('.fb'))
                self.assertEqual(b.evaluate('marked'), 0)
                self.assertEqual(b.evaluate('OUTBOX.list().map(x=>x.body.choice)'), [] if change=='account' else [0])
                a.evaluate('localStorage.clear()')
                a.close()
                b.close()

    def test_only_explicit_expiry_bypasses_stale_material(self):
        first = self.interrupted()
        p = self.reading_page()
        key = 'flow-next-steps-check:u7:pack'
        original = p.evaluate('key=>localStorage.getItem(key)', key)
        p.evaluate("""() => {
          api=async()=>{ throw {status:409,code:'other',message:'conflict'} };
        }""")
        p.click('[data-o="1"]')
        self.assertEqual(p.evaluate('key=>localStorage.getItem(key)', key), original)
        p.evaluate("""() => {
          api=async()=>{calls.push('expired');throw {status:409,code:'check_version_expired'}};
        }""")
        p.click('[data-o="1"]')
        self.assertIn('reload', p.inner_text('.fb'))
        p.click('[data-o="1"]')
        self.assertEqual(p.evaluate('calls'), ['expired'])
        self.assertEqual(p.evaluate('marked'), 0)
        self.assertEqual(p.evaluate('key=>JSON.parse(localStorage.getItem(key)).round',key), first['round_id'])
        p.close()
        p = self.reading_page()
        p.add_script_tag(content="""
            const materialPath=id=>'/material?id='+id,watchRecent=()=>()=>true;
            const snapMaterial=(path,m)=>window.saved=m;
            OFF.watch=()=>()=>true;OFF.has=()=>false;
            const request=async path=>{calls.push(path);return {j:{...m,check_version:'v2'}}};
        """ + section('20-study','  async function study(', '    const studyOwner =') + """
            checkFresh(m);
          }
          function checkFresh(fresh){ m.check_version=fresh.check_version;start('check') }
        """)
        p.evaluate("study(id,'check',true)")
        self.assertEqual(p.evaluate('saved.check_version'), 'v2')
        self.assertEqual(p.evaluate('calls'), ['/material?id=pack'])
        self.assertEqual(p.locator('.q').get_attribute('data-q'), '0')

    def test_refreshed_offline_copy_reopens_before_first_answer(self):
        p = self.reading_page()
        p.add_script_tag(content="""
          const materialPath=id=>'/material?id='+id, watchRecent=()=>()=>true;
          const snapMaterial=()=>{}, slot='flow-next-steps-check:u7:pack';
          const rejected={owner:'u7',pack:id,version:'v1',round:'check-old',expired:true};
          const fresh={...m,check_version:'v2',sentences:['updated']};
          let mode, copy;
          OFF.watch=()=>()=>true;
          OFF.has=()=>true;
          OFF.get=()=>copy;
          OFF.put=(id,item)=>{
            if(mode==='denied') return false;
            copy=structuredClone(item);
            if(mode==='missing') copy=null;
            if(mode==='wrong-id') copy.id='other';
            if(mode==='wrong-key') copy.answers[0].answer=0;
            if(mode==='changed') copy.questions[0].options.reverse();
            if(mode==='other-round') save(slot,{...rejected,round:'check-other'});
            if(mode==='new-progress') save(slot,{owner:'u7',pack:id,version:'v2',round:'check-new',marks:[true,null]});
            if(mode==='switch') owner='u8';
            return true;
          };
          const request=async path=>{
            calls.push(path);
            if(!online) throw Error('unexpected offline fetch');
            return {j:fresh};
          };
        """ + section('20-study','  async function study(', '    const studyOwner =') + """
            return m.check_version;
          }
        """)
        for case in ('denied','missing','wrong-id','wrong-key','changed','other-round','new-progress','switch','saved'):
            with self.subTest(case=case):
                record = p.evaluate("""async name=>{
                  mode=name; owner='u7'; online=true; copy=null; calls.length=0;
                  save(slot,rejected);
                  await study(id,'check',true);
                  return load(slot);
                }""",case)
                if case=='saved':
                    self.assertIsNone(record)
                    self.assertEqual(p.evaluate("online=false;study(id,'check',true)"), 'v2')
                    self.assertEqual(p.evaluate('calls'), ['/material?id=pack&offline=1'])
                elif case=='new-progress':
                    self.assertEqual(record['marks'], [True,None])
                else:
                    self.assertTrue(record['expired'])
                    self.assertEqual(record['round'], 'check-other' if case=='other-round' else 'check-old')

    def test_reading_retake_waits_for_the_offline_answer(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.route('**/*', lambda r: r.fulfill(content_type='text/html',
            body='<div class="study-head" data-at="check"></div><div id="pane"></div>')
            if r.request.url == 'https://quiz.invalid/' else r.abort())
        page.goto('https://quiz.invalid/')
        page.add_script_tag(content=script + section('06-offline','  function matchesReadingKey','  function offAudioUrls'))
        page.evaluate("""() => {
          denied = false;
          window.S = {user:{id:1}, csrf:'fixture'};
          window.DATA = {ready:Promise.resolve()};
          window.refreshHome = async () => {};
          window.request = () => new Promise(resolve => {
            window.release = () => resolve({j:{user:{id:1,csrf:'fixture',storage:'ok',terms:'ok'}}});
          });
          owner = studyOwner = 'u1';
          start('check');
        }""")
        page.click('[data-o="0"]')
        page.wait_for_selector('#chkGo')
        page.evaluate("online=true; start('check')")
        page.click('[data-o="1"]')
        page.wait_for_function("!!window.release")
        self.assertEqual(page.evaluate('calls.length'), 1)
        page.evaluate('release()')
        page.wait_for_selector('#chkGo')
        answers = page.evaluate('calls.map(c => c.body)')
        self.assertEqual([a['choice'] for a in answers], [0, 0, 1])
        self.assertEqual(answers[0], answers[1])
        self.assertNotEqual(answers[1]['round_id'], answers[2]['round_id'])
        self.assertEqual(page.evaluate('OUTBOX.list()'), [])

    def test_actions(self):
        for kind in selectors:
            modes = ['queue','online','switch','during','stale']
            if kind == 'check':
                modes.extend(['guest','no-key','no-version','offline-legacy','blank-version','different-version'])
            for mode in modes:
                with self.subTest(kind=kind, mode=mode):
                    self.scenario(kind, mode)


if __name__ == '__main__':
    unittest.main()
