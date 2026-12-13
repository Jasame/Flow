"""Run with Playwright and installed Chrome. Actual worker/cache/player, only a loopback fixture server."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread, Event
import json
from playwright.sync_api import sync_playwright
from quiet import silent

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / 'flow/public'
PARTS = PUBLIC / 'src/next'
BASE = '/audio/us-f/sample'
MP4 = BASE + '.mp4?v=1'
JSON = BASE + '.json?v=1'


def fixture():
    def part(name):
        return (PARTS / name).read_text(encoding='utf-8')
    audio = part('01-audio-offline.js')
    listen = part('21-study-listen.js')
    return """
    const id='sample', S={voice:'us-f',home:{session:{tts:true}}},
      TTS={rate:1,browser:(text,end,word,fail,start)=>{start();window.spoken=text;}},
      MINI={show(){},update(){},ai(){}}, SYS_VOICE=()=>'browser', noteIssue=()=>{},
      DATA={ready:Promise.resolve()}, request=async url=>{window.apiCalls.push(url);throw Error('mock');}, st={showOriginal:true},
      m={id,variant:{},sentences:['Rewrite'],original:['Original'],answers:[],
         audio:{version:1,voices:['us-f'],slow:{s075:['us-f'],s060:['us-f']}}},
      load=k=>JSON.parse(localStorage.getItem(k)), snapOwner=()=>1,
      NATIVE={on:()=>false}, phase1On=()=>true, MS={release(){}}, toast=()=>{};
    """ + part('00-i18n.js') + part('01-en-shell.js') + part('06-offline.js') + \
        audio[audio.index('  const SV ='):audio.index('  function wordSpans(')] + \
        audio[audio.index('  const LONG ='):audio.index('  /* ---------- offline: reviews')] + \
        audio[audio.index('  function mediaAlt('):audio.index("  NAR.audio.addEventListener('error'")] + \
        audio[audio.index('  const PRELOAD ='):audio.index('  if (window.FlowApp', audio.index('  const PRELOAD ='))] + \
        listen[listen.index('    const slowSpeed ='):listen.index('    const LOOP =')] + """
    NAR.audio.muted=true;
    OFF.put(id,m);
    document.body.innerHTML=offChip(id);
    bindOffChip(id);
    window.selectRecording=async (rate,original=true)=>{
      TTS.rate=rate; st.showOriginal=original;
      const meta=await narration(original?m.original:m.sentences,true);
      return meta && [meta.speed,NAR.speed,NAR.net];
    };
    window.check=refreshOffChip;
    window.player=NAR;
    window.apiCalls=[];
    window.readRewrite=()=>LONG.start({key:'variant',texts:m.sentences,pack:id},0);
    window.useBackup=()=>{S.mediaMainDown=Date.now();S.home.session.media={base:location.origin+'/backup',version:1};};
    window.cached=()=>caches.open('flow-audio-v1');
    """


class Mock(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path
        status, mime, data = 200, 'text/html', b'<!doctype html><body></body>'
        if path == '/sw.js':
            mime, data = 'text/javascript', (PUBLIC / 'sw.js').read_bytes()
        elif path.startswith(('/audio/', '/api/')):
            self.server.calls.append(path)
            account = getattr(self.server, "account", None)
            if path == self.server.delay:
                self.server.started.set()
                self.server.release.wait(5)
            if path.startswith('/api/') or path == self.server.fail:
                status = 503
            elif path.startswith('/audio/own/'):
                status, mime, data = (200 if account else 403), 'audio/mpeg', account or b''
            elif path == self.server.bad:
                mime, data = ('text/html', b'<html>oops</html>') if path == JSON else ('audio/mp4', b'')
            elif '.json?' in path:
                speed = .75 if '/s075/' in path else .6 if '/s060/' in path else 1
                mime = 'application/json'
                data = json.dumps(dict(speed=speed, sentences=[dict(s=0, e=1)])).encode()
            else:
                mime = 'audio/mp4'
                data = (ROOT / 'tools/qa-audio/think_ok.m4a').read_bytes()
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_GET


def check(browser, server, lang):
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(7000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    server.calls, server.delay, server.fail, server.bad = [], None, None, None
    server.started, server.release = Event(), Event()
    page.goto(f'http://127.0.0.1:{server.server_port}/')
    js = page.evaluate
    js("async lang=>{localStorage.setItem('flow-lang',JSON.stringify(lang));await navigator.serviceWorker.register('/sw.js');await navigator.serviceWorker.ready}", lang)
    page.wait_for_function('!!navigator.serviceWorker.controller')
    page.add_script_tag(content=fixture())
    js('check()')
    retry = page.locator('.off-retry')

    def wait_saved():
        # The worker's offline-prefetched event can supersede the status check
        # awaited by onclick. Only the latest check may update the chip.
        page.wait_for_function("s => document.querySelector('#offStatus').textContent.includes(s)",
                               arg='正文和音频已存' if lang == 'zh' else 'original audio (1×) saved')
        retry.wait_for(state='hidden')

    def wait_failed():
        # Even a partial download can trigger offline-prefetched for the successful part.
        # Wait for the latest cache check to report failure and allow the next retry.
        failed = '下载失败' if lang == 'zh' else 'download failed'
        page.wait_for_function("""s => document.querySelector('#offStatus').textContent.includes(s) &&
                                   document.querySelector('.off-retry').getAttribute('aria-disabled') === 'false'""",
                               arg=failed)
        assert failed in page.locator('#offStatus').inner_text()
        assert retry.is_visible()

    assert retry.inner_text() == ('重试下载音频' if lang == 'zh' else 'Retry audio download')
    server.fail = MP4
    js('document.querySelector(".off-retry").onclick()')
    assert sorted(server.calls) == [JSON, MP4], server.calls
    wait_failed()
    server.fail = None
    server.calls.clear()
    server.delay = MP4
    js("url=>navigator.serviceWorker.controller.postMessage({type:'prefetch',urls:[url]})", MP4)
    assert server.started.wait(3)
    js("""url=>{
      const retry=document.querySelector('.off-retry');
      window.pending=Promise.all([retry.onclick(),retry.onclick(),fetch(url,{headers:{Range:'bytes=2-5'}})
        .then(async r=>[r.status,(await r.arrayBuffer()).byteLength])]);
    }""", MP4)
    page.wait_for_timeout(200)
    server.release.set()
    assert js('pending')[2] == [206, 4]
    js('check()')
    wait_saved()
    assert retry.is_hidden()
    assert ('原文常速' if lang == 'zh' else 'original audio (1×) saved') in page.locator('#offStatus').inner_text()
    concurrent = list(server.calls)
    server.calls.clear()
    assert js('selectRecording(1,false)') is None and not server.calls
    assert js('selectRecording(1)') == [1, 1, MP4]
    js('player.audio.play()')
    js('player.audio.pause()')
    assert not server.calls
    assert js('apiCalls') == []
    js('cached().then(c=>c.delete("/audio/us-f/sample.json?v=1"))')
    js('check()')
    js('document.querySelector(".off-retry").onclick()')
    wait_saved()
    assert server.calls == [JSON] and retry.is_hidden(), server.calls
    server.calls.clear()
    # Older workers could cache a 200 error page or empty audio. Foregrounding is read-only.
    for url, event in [(JSON, 'focus'), (MP4, 'visibilitychange')]:
        js("""async ([url,event])=>{
          const cache=await cached();
          await cache.put(url, new Response(url.includes('.json') ? '<html>login</html>' : ''));
          (event==='focus' ? window : document).dispatchEvent(new Event(event,{bubbles:true}));
        }""", [url, event])
        retry.wait_for(state='visible')
        assert not server.calls
        server.bad = url
        js('document.querySelector(".off-retry").onclick()')
        assert retry.is_visible() and server.calls == [url], server.calls
        wait_failed()
        server.bad = None
        js('document.querySelector(".off-retry").onclick()')
        wait_saved()
        assert retry.is_hidden() and server.calls == [url, url], server.calls
        assert js('apiCalls') == []
        server.calls.clear()
    server.delay = '/audio/s075/us-f/sample.json?v=1'
    server.started.clear()
    server.release.clear()
    js('void (window.late=selectRecording(.75))')
    assert server.started.wait(3)
    assert js('selectRecording(.6)') == [.6, .6, '/audio/s060/us-f/sample.mp4?v=1']
    server.release.set()
    js('late')
    winner = js('[player.meta.speed,player.speed,player.net]')
    assert js('selectRecording(.75)')[0] == .75
    js('player.audio.play()')
    js('player.audio.pause()')
    assert js('selectRecording(1)')[0] == 1
    page.wait_for_function("async () => !!(await (await cached()).match('/audio/s060/us-f/sample.mp4?v=1'))")
    assert js('apiCalls') == []
    js("cached().then(c=>c.delete('/audio/s075/us-f/sample.mp4?v=1'))")
    context.set_offline(True)
    page.wait_for_function('!navigator.onLine')
    # Reload with no in-memory recording. Only slow timing survives, both original files remain.
    page.reload()
    page.add_script_tag(content=fixture())
    js('check()')
    js('useBackup()')
    assert js('selectRecording(.6)') == [.6, .6, '/audio/s060/us-f/sample.mp4?v=1']
    js('player.audio.play()')
    js('player.audio.pause()')
    fallback = js('selectRecording(.75)')
    assert js('player.eff()') == .75
    js('player.audio.play()')
    js('player.audio.pause()')
    assert js('selectRecording(1,false)') is None
    js('readRewrite()')
    page.wait_for_function("window.spoken === 'Rewrite'")
    calls = js('apiCalls')
    print('offline API', calls)
    print(lang, 'concurrent', concurrent, 'winner', winner, 'offline', fallback, 'requests', server.calls, 'errors', errors, flush=True)
    context.close()
    return (concurrent == [MP4] and winner == [.6, .6, '/audio/s060/us-f/sample.mp4?v=1']
            and fallback == [1, 1, MP4] and not errors and not calls
            and sorted(server.calls) == sorted(f'/audio/{rate}/us-f/sample.{ext}?v=1'
                                               for rate in ['s060', 's075'] for ext in ['json', 'mp4']))


def check_switch(browser, server, legacy=False, logout=False):
    """Real read-along preload and switch-sheet handlers, synthetic accounts and no audio output."""
    def part(name, start, end):
        src = (PARTS / name).read_text(encoding='utf-8')
        return src[src.index(start):src.index(end, src.index(start))]

    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(5000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    private = '/audio/own/us-f/'
    server.account = b'AAA'
    # A pre-upgrade page has neither a private-audio message handler nor private cache cleanup.
    offline = "const OFF={clear(){save('flow-offline', null)}};" if legacy else (PARTS / '06-offline.js').read_text()
    server.calls, server.delay, server.fail, server.bad = [], private + 'late.mp3', None, None
    server.started, server.release = Event(), Event()
    page.goto(f'http://127.0.0.1:{server.server_port}/')
    js = page.evaluate
    js("async()=>{await navigator.serviceWorker.register('/sw.js');await navigator.serviceWorker.ready}")
    page.wait_for_function('!!navigator.serviceWorker.controller')
    page.add_script_tag(content="""
      const S={user:{id:1},voice:'us-f',home:{session:{tts:true,user:{id:1}}}},
        load=k=>JSON.parse(localStorage.getItem(k)), save=(k,v)=>localStorage.setItem(k,JSON.stringify(v)),
        DATA={ready:Promise.resolve(),mem:new Map()},MAT={},OUTBOX={flush(){},beforeAccountChange(){}},
        draftClearAll=()=>{},esc=x=>x,closeSheet=()=>{},route=()=>LONG.stop(),toast=()=>{},
        meSheetLater=()=> (html,bind)=>{document.body.insertAdjacentHTML('beforeend',html);bind(document.body);},
        refreshHome=async()=>{S.user={id:2};S.home={session:{user:S.user}};snapHome();},
        api=async path=>{if(path==='/api/logout')return {ok:true};if(path!='/api/account/switch')throw Error(path);},
        request=async path=>{
          if(path==='/api/account/list')return {j:{items:[{id:2,username:'Sample'}]}};
          if(path==='/api/next/tts/have')return {j:{urls:['first','ready','late'].map(x=>'/audio/own/us-f/'+x+'.mp3')}};
          throw Error(path);
        },
        MS={release(){},claim(){}},MINI={show(){},update(){},ai(){},hide(){}},NATIVE={on:()=>false,reset(){}},
        PROG={at:()=>0,set(){}},TTS={stop(){}},NAR={stop(){}},CLIP={play(){},stop(){}},
        reader=document.body,prep=document.createElement('span'),usage={},sentEl=()=>null,setRa=()=>{},
        RKEY='read',id='sample',m={id},ls=['One','Two','Three'],ra=document.createElement('button'),narration=async()=>null;
      let nmNow=null,alongShown=-1;
      const note=document.createElement('div'); note.append(prep);reader.append(ra,note);
    """ + offline +
        part('05-data.js', '  const SNAP =', '  function snapMaterial(') +
        part('81-me.js', '  async function logoutHere(', '  function signOutEverywhere(') +
        part('01-audio-offline.js', '  const SV =', '  function wordSpans(') +
        part('01-audio-offline.js', '  const LONG =', '  /* ---------- offline: reviews') +
        part('01-audio-offline.js', '  const PRELOAD =', '  if (window.FlowApp') +
        part('22-study-read.js', '      const readAlong =', '      restart.onclick') +
        part('05-data.js', '  function snapClear()', '  // ---- preloading') +
        part('27-walk.js', '  const WALK_CACHE', '  const walkClock') +
        part('81-switch.js', '  const SWITCH =', '  function forgetSheet') + """
      snapHome();
      const exit=document.createElement('button');exit.id='exit';exit.onclick=()=>logoutHere(exit,false,false);reader.append(exit);
      window.readRange=async url=>{const r=await fetch(url,{headers:{Range:'bytes=0-2'}});return [r.status,await r.text()]};
      ra.id='start'; window.stored=async name=>!!(await caches.match('/audio/own/us-f/'+name+'.mp3'));
    """)
    try:
        assert js("async url=>(await fetch(url)).ok", MP4)
        page.click('#start')
        assert server.started.wait(3), (server.calls, errors)
        page.wait_for_function("PRELOAD.done.has('/audio/own/us-f/ready.mp3')")
        if not legacy:
            assert js("stored('ready')")
            assert not js("async url=>!!(await caches.match(url,{cacheName:'flow-audio-v1'}))", private + 'ready.mp3')
            assert js('url=>readRange(url)', private + 'ready.mp3') == [206, 'AAA']
            assert server.calls.count(private + 'ready.mp3') == 1
        if logout:
            page.click('#exit')
            page.wait_for_function("S.user===null")
        else:
            js("switchSheet(false)")
            page.click('[data-sw="2"]')
            page.wait_for_function("S.user.id===2")
        server.account = None if logout else b'BBB'
        server.release.set()
        page.wait_for_function("!PRELOAD.going.size")
        assert not errors, errors
        remaining = js("Promise.all(['ready','late'].map(stored))")
        reads = [js('url=>readRange(url)', private + name + '.mp3') for name in ('ready','late')]
        print('legacy', legacy, 'logout', logout, 'remaining', remaining, 'reads', reads, flush=True)
        assert reads == ([[403, '']] if logout else [[206, 'BBB']]) * 2
        assert remaining == [False, False]
        if legacy or logout:
            assert not js("stored('ready')")
        else:
            assert not js("caches.has('flow-own-v2-u1')")
            assert js("caches.has('flow-own-v2-u2')")
            before = list(server.calls)
            context.set_offline(True)
            page.wait_for_function('!navigator.onLine')
            assert js('url=>readRange(url)', private + 'ready.mp3') == [206, 'BBB']
            assert server.calls == before
        assert js("async url=>!!(await caches.match(url,{cacheName:'flow-audio-v1'}))", MP4)
        assert server.calls.count(MP4) == 1
        assert not errors, errors
    finally:
        server.release.set()
        context.close()


if __name__ == '__main__':
    with ThreadingHTTPServer(('127.0.0.1', 0), Mock) as server:
        with sync_playwright() as p:
            silent(p)
            Thread(target=server.serve_forever, daemon=True).start()
            browser = p.chromium.launch(channel='chrome', args=['--autoplay-policy=no-user-gesture-required'])
            try:
                assert all([check(browser, server, lang) for lang in ('zh', 'en')])
                for legacy in (True, False):
                    for logout in (True, False):
                        check_switch(browser, server, legacy, logout)
            finally:
                browser.close()
                server.shutdown()
