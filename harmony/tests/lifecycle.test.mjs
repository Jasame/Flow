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
  return vm.runInNewContext(stripTypeScriptTypes(src.replace(/^enum (\w+) \{ ([\w, ]+) \}/gm,
    (_, name, items) => 'const ' + name + ' = {' + items.split(', ').map((item,i) => item + ':' + i).join(',') + '};')) + '\n;({' + names + '})', env);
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
  const util = {Base64Helper:class { encodeToStringSync(bytes) { return Buffer.from(bytes).toString('base64'); } }};
  const {Recorder} = load(['rec/Wav','rec/Recorder'],{AppState,audio,media,fileIo,util,FlowAudio:{pause(){}},setTimeout,clearTimeout},'Recorder');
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

test('TTS response after account reset cannot seed the next playback or emit audio-made', async () => {
  const pending = Promise.withResolvers(), events = [];
  let count = 0;
  const AppState = {emit:type=>events.push(type),request:async()=>{count++;return pending.promise;}};
  const {FlowAudio, Job} = load(['audio/FlowAudio'],
    {AppState,LessonStore:{clear(){}},http:{RequestMethod:{}},clearTimeout,clearInterval},'FlowAudio,Job');
  const old = FlowAudio.job = new Job();
  old.texts = ['hello'];
  old.urls.set('old','old');
  const response = FlowAudio.ttsUrl(old,0);
  await FlowAudio.forget();
  assert.equal(old.urls.size,0);
  const fresh = FlowAudio.job = new Job();
  fresh.texts = ['hello'];
  pending.resolve({ok:()=>true,json:()=>({url:'/mock'})});
  await assert.rejects(response,/cancelled/);
  assert.equal(events.includes('audio-made'),false);
  await FlowAudio.ttsUrl(fresh,0);
  assert.equal(count,2);
});

test('account reset waits out an old publication before clearing even when offline', async () => {
  const db = new Map(), scheduled = [], entered = Promise.withResolvers(), publishing = Promise.withResolvers();
  const prefs = {putSync:(k,v)=>db.set(k,v), getSync:(k,d)=>db.get(k)??d, flush(){},clearSync:()=>db.clear()};
  const env = {
    AppState:{context:{},request:async()=>{throw Error('offline');},warn(){}},
    preferences:{getPreferencesSync:()=>prefs},Permissions:{notifyAllowed:()=>true},
    notificationManager:{SlotType:{}},bundleManager:{getBundleInfoForSelfSync:()=>({}),BundleFlag:{}},
    reminderAgentManager:{ReminderType:{},cancelAllReminders:async()=>{scheduled.length=0;},
      publishReminder:async r=>{entered.resolve();await publishing.promise;scheduled.push(r);}},
  };
  const {Reminders} = load(['notify/Planner','notify/Reminders'],env,'Reminders');
  db.set('input',JSON.stringify({app:true,planHour:9,due:8,onceSeen:1234}));
  const old = Reminders.schedule();
  await entered.promise;
  const reset = Reminders.forget(true);
  publishing.resolve();
  await Promise.all([old,reset]);
  await Reminders.refresh(true);
  assert.equal(scheduled.length,0);
  assert.equal(Reminders.scheduled().length,0);
  assert.equal(Reminders.input().app,true);
  assert.equal(Reminders.input().onceSeen,null);
  assert.equal(Reminders.input().due,0);
});

test('concurrent lesson saves retain the three latest expiries',async()=>{
  const files = new Map();
  const fs = {OpenMode:{},accessSync:p=>files.has(p),mkdirSync(){},listFileSync:d=>[...files.keys()].map(p=>p.slice(d.length+1)),
    unlinkSync:p=>files.delete(p),statSync:p=>({size:files.get(p).byteLength}),readTextSync:p=>files.get(p),
    openSync:p=>({fd:p}),closeSync(){},writeSync:(p,v)=>files.set(p,v),renameSync:(p,q)=>{files.set(q,files.get(p));files.delete(p);}};
  const http = {RequestMethod:{},HttpDataType:{},createHttp:()=>({request:async()=>({responseCode:200,result:new ArrayBuffer(32)}),destroy(){}})};
  const {LessonStore} = load(['audio/LessonRules','audio/LessonStore'],
    {fs,http,ArrayBuffer,Site:{abs:s=>s,isOwn:()=>true},AppState:{context:{filesDir:'/mock'},warn(){}},webview:{}},'LessonStore');
  await Promise.all(['1','2','3','4'].map(s=>LessonStore.pin(s,Math.floor(Date.now()/1000)+Number(s)*3600)));
  assert.deepEqual(['1','2','3','4'].map(s=>!!LessonStore.file(s)),[false,true,true,true]);
});

for (const phase of ['stop','release','before-reply','no-switch']) {
  test('same document rec.stop and account change at ' + phase, async () => {
    const {Recorder,created,events,device} = recorder();
    const held = Promise.withResolvers(), entered = Promise.withResolvers();
    let push;
    device.on = (event, fn) => { if (event === 'readData') push = fn; };
    if (phase === 'stop' || phase === 'release') {
      device[phase] = () => { entered.resolve(); return held.promise; };
    }
    const {Bridge} = load(['bridge/Bridge'],{
      Recorder, Site:{isOwn:()=>true}, util:{generateRandomUUID:()=> 'mock'},
      AppState:{saveCookies(){},warn(){}},Reminders:{forget(){}},FlowAudio:{forget(){}},
      ConsentGate:{current:()=> 'basic'},Consent:{AGREED:'agreed'},
    },'Bridge');
    const bridge = new Bridge({getUrl:()=> 'mock'});
    const stop = Promise.withResolvers(), changed = Promise.withResolvers();
    bridge.reply = msg => (msg.id === 1 ? stop : changed).resolve(msg.result);
    const post = (id, cmd) => bridge.onPost(JSON.stringify({id,cmd,page:'same'}));
    created.resolve(device);
    await Recorder.start(10,'wav',Recorder.begin());
    push(new ArrayBuffer(3200)); // 100 ms mono PCM
    if (phase === 'before-reply') {
      const original = Recorder.stop.bind(Recorder);
      Recorder.stop = async () => {
        const result = await original();
        entered.resolve();
        await held.promise;
        return result;
      };
    }
    post(1,'rec.stop');
    if (phase === 'no-switch') {
      const result = await stop.promise;
      assert.equal(result.ms,100);
      assert.equal(Buffer.from(result.data,'base64').length,3244);
      return;
    }
    await entered.promise;
    post(2,'account.changed');
    held.resolve();
    const result = await stop.promise;
    assert.equal(result.ok,false);
    assert.equal(result.why,'cancelled');
    assert.equal('data' in result,false);
    assert.equal(await changed.promise,true);
    if (phase === 'stop') assert.equal(events.includes('done'),false);
  });
}
