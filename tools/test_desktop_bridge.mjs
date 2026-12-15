import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const script = readFileSync(new URL('../desktop/src-tauri/src/bridge.js', import.meta.url),'utf8')
  .replace('__FLOW_ORIGIN__','"site"').replace(/__FLOW_\w+__/g,'false');

function bridge(due, vocab, accepted = true, onWrite = () => {}) {
  const plans = [];
  let periodic;
  const timers = [];
  const window = {__TAURI_INTERNALS__:{invoke:async (name,args)=>{
    if (name === 'notify_due') return due;
    if (name === 'notify_plan') plans.push(args.v.hour);
    const result = await onWrite(name, args);
    if (result && typeof result === "object") return result;
    return {ok:accepted,planned:plans.length};
  }}};
  vm.runInNewContext(script,{
    window,location:{origin:'site'},document:{addEventListener(){}},navigator:{},HTMLMediaElement:class{},
    addEventListener(){},setTimeout(f,ms){timers.push({f,ms});},setInterval(f){periodic=f;},
    fetch:async path=>path.endsWith('vocab') ? {ok:true,json:vocab} : {ok:false},
  });
  return {periodic,plans,timers,off:()=>window.FlowApp.notify.sync(null),change:()=>window.FlowApp.call('account.changed'),sync:()=>window.FlowApp.notify.sync({hour:19})};
}

test('an explicit sync survives a simultaneous skipped background check', async()=>{
  const check = Promise.withResolvers();
  const {periodic,plans,sync} = bridge(check.promise, async()=>({hour:19}));
  const background = periodic();
  await Promise.resolve();
  const a = sync(), b = sync();
  check.resolve(false);
  assert.equal((await background).why,'off');
  assert.equal((await a).planned,1);
  assert.equal((await b).planned,1);
  assert.deepEqual(plans,[19]);
});

test('changing the hour while fetching triggers a second fresh fetch',async()=>{
  const first = Promise.withResolvers(),entered = Promise.withResolvers();
  let count = 0;
  const {plans,sync} = bridge(true,async()=>{
    if (++count === 1) { entered.resolve(); return first.promise; }
    return {hour:19};
  });
  const before = sync();
  await entered.promise;
  const after = sync();
  first.resolve({hour:8});
  await before;
  assert.equal((await after).planned,2);
  assert.deepEqual(plans,[8,19]);
});

test('a rejected schedule retries once and checks whether it is still due',async()=>{
  for (const due of [false,true]) {
    const {timers,sync,plans} = bridge(due,async()=>({hour:19}),false);
    assert.equal((await sync()).ok,false);
    assert.equal(timers[0].ms,60000);
    await timers[0].f();
    assert.equal(timers.length,1);
    assert.equal(plans.length,due ? 2 : 1);
  }
});

test('account change drops both an old fetch and its queued forced refresh', async()=>{
  const old = Promise.withResolvers(), fresh = Promise.withResolvers();
  const entered = Promise.withResolvers(), second = Promise.withResolvers();
  const writes = [];
  let count = 0;
  const {sync,change,plans} = bridge(true,async()=>{
    if (++count === 1) { entered.resolve(); return old.promise; }
    second.resolve();
    return fresh.promise;
  },true,name=>writes.push(name));
  const running = sync();
  await entered.promise;
  const queued = sync();
  const next = change();
  old.resolve({hour:8});
  await second.promise;
  await running;
  assert.deepEqual(writes,['notify_account']);
  fresh.resolve({hour:19});
  assert.equal((await queued).why,'cancelled');
  await next;
  assert.deepEqual(plans,[19]);
  assert.equal(count,2);
});

for (const disable of [false,true]) {
  test('forward reset immediately during a pending write, device off=' + disable,async()=>{
    const entered = Promise.withResolvers(), done = Promise.withResolvers();
    const sent = [], completed = [];
    let count = 0;
    let nativeTail = Promise.resolve();
    const {sync,change,off} = bridge(true,async()=>({hour:++count === 1 ? 8 : 19}),true,(name,args)=>{
      sent.push(name);
      // Rust owns the serial queue, which must survive webview teardown.
      nativeTail = nativeTail.then(async()=>{
        if (args.v?.hour === 8) { entered.resolve(); await done.promise; }
        completed.push(args.v?.hour ?? name);
      });
      return nativeTail;
    });
    const old = sync();
    await entered.promise;
    const disabled = disable ? off() : null;
    const next = change();
    // No JS continuation can be assumed to run after the page navigates.
    const device = disable ? ['notify_off'] : [];
    assert.deepEqual(sent,['notify_plan',...device,'notify_account']);
    done.resolve();
    await Promise.all([old,next,disabled]);
    assert.deepEqual(completed,[8,...device,'notify_account',19]);
  });
}

test('a failed account clear retries and gates new plans until it succeeds',async()=>{
  for (const mode of ['error','rejection']) {
    const calls = [];
    let failures = 2;
    const {change,plans,sync} = bridge(true,async()=>({hour:19}),true,name=>{
      calls.push(name);
      if (name === 'notify_account' && failures-- > 0) {
        if (mode === 'rejection') throw Error('transport failed');
        return {ok:false,why:'cleanup failed'};
      }
    });
    assert.equal((await change()).ok,false);
    assert.deepEqual(calls,['notify_account','notify_account']);
    assert.deepEqual(plans,[]);
    assert.equal((await sync()).ok,true);
    assert.deepEqual(calls,['notify_account','notify_account','notify_account','notify_plan']);
    assert.deepEqual(plans,[19]);
  }
});
