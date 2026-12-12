// node --test harmony/tests/lifecycle.test.mjs (Node 22.13+). Simulate platform I/O, run the real ArkTS logic.
import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { stripTypeScriptTypes } from 'node:module';
import { readFileSync } from 'node:fs';
import { webcrypto } from 'node:crypto';
const read = file => readFileSync(new URL('../entry/src/main/' + file, import.meta.url), 'utf8');
function load(files, env, names) {
  const src = files.map(f => read('ets/' + f + '.ets').replace(/^import .*$/gm, '').replace(/^export /gm, '')).join('\n');
  return vm.runInNewContext(stripTypeScriptTypes(src) + '\n;({' + names + '})', env);
}

test('a reply from the previous document cannot complete a request in this document', async () => {
  const script = read('resources/rawfile/flowapp-harmony.js').replace('__FLOW_CONFIG__','{recv:"receive"}') +
    '\n' + readFileSync(new URL('../../native/flowapp.js', import.meta.url), 'utf8');
  function page() {
    const posts = [];
    const window = {flowNative:{post:s => posts.push(JSON.parse(s))}};
    vm.runInNewContext(script, {window, crypto:webcrypto, document:{addEventListener(){}}, location:{}});
    return {window, posts};
  }
  const a = page(), b = page();
  a.window.FlowApp.rec.stop();
  const response = b.window.FlowApp.rec.permission();
  assert.equal(a.posts[1].id, b.posts[1].id);
  b.window.receive({...a.posts[1],ok:true,result:'old'});
  b.window.receive({...b.posts[1],ok:true,result:'current'});
  assert.equal(await response, 'current');
});

function recorder() {
  const entered = Promise.withResolvers(), created = Promise.withResolvers(), events = [], closed = [];
  const create = () => { entered.resolve(); return created.promise; };
  const AppState = {context:{cacheDir:'/mock'},onForeground:[],onBackground:[],log(){},warn(){},emit:(_,x)=>events.push(x.state)};
  const audio = new Proxy({createAudioCapturer:create}, {get:(o,k)=>o[k] ?? {}});
  const media = {createAVRecorder:create,AudioSourceType:{},CodecMimeType:{},ContainerFormatType:{}};
  const fileIo = {OpenMode:{},openSync:()=>({fd:closed.length+1}),statSync:()=>({size:50}),
    readSync(){throw Error('read');},closeSync:fd=>closed.push(fd),unlinkSync(){}};
  const {Recorder} = load(['rec/Wav','rec/Recorder'],{AppState,audio,media,fileIo,FlowAudio:{pause(){}},setTimeout,clearTimeout},'Recorder');
  Recorder.init();
  const device = {
    on(){},prepare(){},stop(){},start(){events.push('start');},release(){events.push('release');},
  };
  return {Recorder,entered,created,events,closed,device,background:()=>AppState.onBackground[0]()};
}

for (const format of ['wav','m4a']) {
  for (const action of ['stop','cancel','background']) {
    test(format + ' pending creation followed by ' + action, async () => {
      const {Recorder,entered,created,device,events,background} = recorder();
      const start = Recorder.start(10,format,Recorder.begin());
      await entered.promise;
      const end = action === 'background' ? background() : Recorder[action]();
      created.resolve(device);
      assert.equal((await start).why,'cancelled');
      await end;
      assert.deepEqual(events,['release']);
    });
  }
  test(format + ' empty capture or read error is not a successful recording', async () => {
    const {Recorder,created,device,closed} = recorder();
    created.resolve(device);
    assert.equal((await Recorder.start(10,format,Recorder.begin())).ok,true);
    assert.equal((await Recorder.stop()).why,'empty');
    if (format === 'm4a') assert.equal(closed.length,2);
  });
}
