// node --test tools/test_learner_state.mjs — exercise the shipped functions without network or device access.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

function part(file, start, stop) {
  const src = readFileSync(new URL('../flow/public/src/next/' + file + '.js', import.meta.url), 'utf8');
  const a = src.indexOf(start), b = src.indexOf(stop, a + 1);
  assert.ok(a >= 0 && b > a, file);
  return src.slice(a, b);
}
function fixture(storage) {
  const e = {
    S: { user: { id: 1 }, csrf: 'fixture' }, uiLang: () => 'zh', navigator: { onLine: true }, notices: [], zhEn: s => s, MAT: {},
    toast: s => e.notices.push(s), refreshHome: async () => {}, request: async () => ({ j: { ok: true } }),
    OFF: { clear() {} }, draftClearAll() {}, walkForget() {}, closeSheet() {}, accountChanged() {}, route() {},
    localStorage: storage || {
      getItem(k) { return this[k]; }, setItem(k, v) { this[k] = v; }, removeItem(k) { delete this[k]; },
    },
  };
  vm.runInNewContext([
    part('00-head', 'function localKey', 'function rid('),
    part('00-head', 'function rid(', '// .up:'),  // the request ids api() lets go of once answered
    part('00-head', 'function hasId(', 'const ICON ='),
    part('01-audio-offline', 'const OUTBOX =', '// sent when the phone'),
    part('05-data', 'const DATA =', '// ---- preloading'),
    part('81-me', 'function forgetAccountHere', 'function signOutEverywhere'),
    'DATA.ok(); this.q = OUTBOX;',
  ].join('\n'), e);
  return e;
}
const entry = () => ({ path: '/api/next/review', body: { id: 1, rating: 'good', operation_id: 'stable' } });

test('account deletion keeps the old owner pin when removal fails', () => {
  const e = fixture();
  e.save('flow-next-outbox-owner', 'u1');
  e.save('flow-next-outbox', [entry()]);
  const remove = e.localStorage.removeItem;
  e.localStorage.removeItem = function (key) {
    if (key === 'flow-next-outbox') throw new Error('storage unavailable');
    remove.call(this, key);
  };
  e.forgetAccountHere();
  assert.equal(e.load('flow-next-outbox-owner'), 'u1');
  e.S.user = { id: 2 };
  e.q.migrate({ owner: 'u2', home: { session: { user: e.S.user } } });
  assert.equal(e.q.list('u2').length, 0);
});

test('retryable errors keep the original body and never count as sent', async () => {
  for (const status of [401, 403, 408, 409, 429, 500, 502, 503, undefined]) {
    const e = fixture();
    e.q.push(entry());
    e.request = async () => { if (status === 401) e.S.user = null; throw { status, network: !status }; };
    assert.equal(await e.q.flush(), 0);
    assert.equal(e.notices.length, 0);
    e.S.user = { id: 1 };
    e.request = async (path, body) => { assert.deepEqual({ path, body: structuredClone(body) }, entry()); return { j: {} }; };
    assert.equal(await e.q.flush(), 1);
    assert.equal(e.q.list().length, 0);
  }
});

test('coalesced flush waits for the actual send and keeps later items with their account', async () => {
  const e = fixture(), gate = Promise.withResolvers();
  e.q.push(entry()); e.q.push({ ...entry(), body: { id: 2 } });
  e.request = () => gate.promise;
  const job = e.q.flush();
  assert.equal(e.q.flush(), job);
  await new Promise(setImmediate);
  e.snapClear(); e.S.user = { id: 2 };
  gate.resolve({ j: {} });
  assert.equal(await job, 1);
  assert.equal(await e.q.flush(), 0);
  assert.equal(e.q.list().length, 0);
  e.S.user = { id: 1 };
  assert.equal(e.q.list()[0].body.id, 2);
});

test('expired entries are not counted, undo and storage failure cannot loop', async () => {
  const e = fixture();
  e.q.push(entry());
  e.request = async () => { throw { status: 410, ours: false }; };  // nginx or a proxy says it, not our server: it stays (2026-12-15)
  assert.equal(await e.q.flush(), 0);
  assert.equal(e.q.list().length, 1);
  e.request = async () => { throw { status: 410, ours: true }; };
  assert.equal(await e.q.flush(), 0);
  assert.equal(e.q.list().length, 0);
  e.q.push(entry()); assert.ok(e.q.unpush(entry()));
  e.q.push(entry());
  e.localStorage.removeItem = () => {};
  let calls = 0;
  e.request = async () => { calls++; return { j: {} }; };
  await e.q.flush();
  assert.equal(calls, 1);
});

test('a refusal that is not the server\'s own keeps every record, in order, and all go when it is back', async () => {
  for (const status of [400, 404, 410, 413, 422]) {
    const e = fixture(), tried = [];
    for (const id of [1, 2, 3]) e.q.push({ ...entry(), body: { ...entry().body, id } });
    e.request = async (path, body) => { tried.push(body.id); throw { status, ours: false }; };
    assert.equal(await e.q.flush(), 0);
    assert.deepEqual(tried, [1]);  // what comes after does not overtake it
    assert.equal(e.q.list().length, 3);
    tried.length = 0; e.request = async (path, body) => { tried.push(body.id); return { j: {} }; };
    assert.equal(await e.q.flush(), 3);
    assert.deepEqual(tried, [1, 2, 3]);
  }
});

test('「接口不存在」 waits 7 days from the first time it was met, then makes way; being offline never counts', async () => {
  const e = fixture(), day = 86400000; let now = Date.now(); const real = Date.now;
  vm.runInNewContext('Date.now = () => clock()', Object.assign(e, { clock: () => now }));
  try {
    const first = { ...entry(), body: { ...entry().body, id: 1 } }, second = { ...entry(), body: { ...entry().body, id: 2 } };
    e.q.push(first); e.q.push(second);
    e.request = async () => { throw { network: true }; };
    await e.q.flush(); now += 30 * day;
    e.request = async (path, body) => { if (body.id === 1) throw { status: 404, ours: true, noRoute: true }; return { j: {} }; };
    assert.equal(await e.q.flush(), 0);  // met for the first time, a month after it was made
    assert.equal(e.q.list().length, 2);
    assert.equal(JSON.stringify(e.q.list()[0].body), JSON.stringify(first.body));  // what is sent has not changed
    now += 7 * day - 1000;
    assert.equal(await e.q.flush(), 0);
    assert.equal(e.q.list().length, 2);
    now += 2000;
    assert.equal(await e.q.flush(), 1);
    assert.equal(e.q.list().length, 0);
    assert.ok(e.notices.some(x => /失效/.test(x)));
    // a record so marked is still the one 撤销 takes out
    e.q.push(first); e.request = async () => { throw { status: 404, ours: true, noRoute: true }; };
    await e.q.flush();
    assert.ok(e.q.unpush(first));
    assert.equal(e.q.list().length, 0);
  } finally { Date.now = real; }
});

test('several records for a missing 「接口」 wait the same 7 days, not 7 days each, and the rest goes that day', async () => {
  const e = fixture(), day = 86400000; let now = Date.now();
  vm.runInNewContext('Date.now = () => clock()', Object.assign(e, { clock: () => now }));
  const gone = id => ({ path: '/api/next/relisten', body: { pack: 'p', id } }), sent = [];
  for (const id of [1, 2, 3]) e.q.push(gone(id));
  e.q.push(entry());
  e.request = async (path, body) => { if (path === '/api/next/relisten') throw { status: 404, ours: true, noRoute: true }; sent.push(path); return { j: {} }; };
  await e.q.flush();
  now += 5 * day; e.q.push(gone(5)); e.q.push({ ...entry(), body: { ...entry().body, operation_id: 'later' } }); await e.q.flush();
  assert.equal(e.q.list().length, 6);
  now += 2 * day + 1000;
  assert.equal(await e.q.flush(), 1);
  assert.deepEqual(sent, [entry().path]);
  // one made on the fifth day has its own 7 days, from that day
  assert.deepEqual(Array.from(e.q.list(), x => x.body.id === 5 ? 5 : x.body.operation_id), [5, 'later']);
  now += 5 * day;
  assert.equal(await e.q.flush(), 1);
  assert.equal(e.q.list().length, 0);
});

test('「听完了」: a web page with 404 in answer leaves the record on the device, a refusal of ours takes it away', async () => {
  for (const [refusal, left] of [[{ status: 404 }, 1], [{ status: 404, ours: true, noRoute: true }, 1], [{ status: 404, ours: true }, 0]]) {
    const e = fixture();
    vm.runInNewContext(part('27-walk', 'function walkMerge(', '\n  }\n') + '\n}' + '\nthis.W = { ' + part('27-walk', '    report() {', '    draw(all) {') + ' };', e);
    Object.assign(e.W, { s: { user: 'me', spans: [[0, 60]], data: { lesson: 'l1' }, heardAt: 1700000000 }, mine: () => 'me', valid: () => true, sent: '' });
    e.request = async () => { throw refusal; };
    e.W.report();
    assert.equal(e.q.list().length, 1);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(e.q.list().length, left, JSON.stringify(refusal));
    assert.equal(e.W.sent === '', left === 1);  // what stays may be reported again
  }
});

test('only a matching snapshot can migrate an old queue, and review data cannot cross accounts', async () => {
  const e = fixture();
  e.save('flow-next-outbox', [entry()]);
  e.q.migrate(null);
  const snap = { owner: 'u1', home: { session: { user: { id: 1 } } } };
  e.q.migrate(snap);
  assert.equal(e.q.list().length, 0);
  assert.equal(e.load('flow-next-outbox-owner'), 'unknown');
  e.save('flow-next-outbox-owner', null);
  e.save('flow-next-outbox', [entry()]);
  e.q.migrate(snap); e.q.migrate(snap);
  assert.equal(e.q.list().length, 1);
  e.save('flow-next-review-other', { at: 1 });
  e.save('flow-next-steps-u1:pack', ['listen']);
  const pending = e.dataGet('/api/next/review');
  e.S.user = { id: 2 };
  await assert.rejects(pending, /账号已切换/);
  assert.equal(e.load('flow-next-review-other'), null);
  e.S.user = { id: 1 }; e.snapClear();
  assert.equal(e.load('flow-next-review-other'), null);
  assert.equal(e.load('flow-next-steps-u1:pack'), null);
});

test('logout requires server confirmation before reporting success', async () => {
  for (const all of [true, false]) {
    const e = fixture(), button = {};
    for (const reply of [null, {}, { ok: false }]) {
      e.request = async () => { if (!reply) throw Error('503'); return { j: reply }; };
      await e.logoutHere(button, all, false);
      assert.equal(e.S.user.id, 1);
      assert.equal(button.disabled, false);
      assert.doesNotMatch(e.notices.at(-1), /已在所有设备上退出|已退出/);
    }
    e.request = async (path, body) => {
      assert.equal(path, '/api/logout'); assert.equal(body.all, all || undefined); return { j: { ok: true } };
    };
    await e.logoutHere(button, all, false);
    assert.equal(e.S.user, null);
    assert.equal(e.notices.at(-1), all ? '已在所有设备上退出' : '已退出');
  }
});

function microphone() {
  const btn = { isConnected: true, classList: { add() {}, remove() {} }, setAttribute() {} };
  const noop = { stop() {}, other() {} }, recorders = [];
  const e = {
    MIC: null, btn, recorders, Blob, owner: 'u1', snapOwner: () => e.owner, micReady: () => true, closed: 0, delivered: 0,
    LONG: noop, TTS: noop, NAR: noop, CLIP: noop, micOpen: async () => ({ app: true }), micClose: () => e.closed++,
    setTimeout: cb => { e.timer = cb; }, clearTimeout() {}, toast() {}, zhEn: s => s,
    recorderFor: () => {
      const mr = {
        start() { this.state = 'recording'; },
        stop() { this.state = 'inactive'; },
        finish() { this.ondataavailable({ data: new Blob(['sample']) }); this.onstop(); },
      };
      recorders.push(mr); return mr;
    },
  };
  vm.runInNewContext(part('70-learner', 'const MIC =', "addEventListener('pagehide'") + 'this.m = MIC;', e);
  e.tap = () => e.m.toggle(btn, 30, () => e.delivered++);
  return e;
}

test('navigation during permission prompt releases stream and never starts recording', async () => {
  const e = microphone(), gate = Promise.withResolvers();
  e.micOpen = () => gate.promise;
  const pending = e.tap(); await e.tap(); e.m.stop(); gate.resolve({});
  await pending;
  assert.equal(e.closed, 1); assert.equal(e.recorders.length, 0); assert.equal(e.m.busy(), false);
});

test('cancel drops late audio without touching a new capture, explicit stop still delivers', async () => {
  const e = microphone();
  await e.tap(); const oldTimer = e.timer;
  e.m.stop(); await e.tap(); oldTimer(); e.recorders[0].finish();
  assert.equal(e.delivered, 0); assert.equal(e.recorders[1].state, 'recording');
  await e.tap(); e.recorders[1].finish();
  assert.equal(e.delivered, 1); assert.equal(e.closed, 2);
  await e.tap(); e.timer(); e.owner = 'u2'; e.recorders[2].finish();
  assert.equal(e.delivered, 1); assert.equal(e.closed, 3);
});

test('a late import error cannot replace or focus a newer route', async () => {
  const gate = Promise.withResolvers(), noop = () => {};
  const player = { stop: noop, undock: noop, hide: noop, leave: noop };
  const e = {
    DATA: { opening: false }, LONG: player, TTS: player, NAR: player, CLIP: player, MIC: player, MINI: player, WALK: player,
    rcLeave: noop, hideSelbar: noop, swipeOff: noop, clearWide: noop, hasProfile: () => true, setNav: noop,
    S: { lastRoute: '', home: {} }, bar: { classList: { remove: noop } }, document: { body: { classList: { remove: noop } } },
    view: { removeAttribute: noop, focus: () => assert.fail('stale focus') }, location: { hash: '#/import' },
    parts: () => ['import'], importView: () => gate.promise, skeleton: () => 'loading', landing: null, routeTurn: 0,
  };
  e.addEventListener = noop;
  vm.runInNewContext(part('02-shell', 'function stopPageMedia(', '// How the page changed'), e);
  const pending = e.route();
  e.location.hash = '#/me'; e.view.innerHTML = 'me';
  gate.reject(Error('stale')); await pending;
  assert.equal(e.view.innerHTML, 'me');
});

const refreshSource = part('06-offline', 'function matchesReadingKey(', 'function offAudioUrls(') +
  part('20-study', 'function refreshStudyCopy(', 'async function study(');

test('changed question choices cannot inherit the old answer index', async () => {
  const gate = Promise.withResolvers(), writes = [];
  const kept = { check_version: 'v1', questions: [{ options: ['a', 'b'] }], answers: [{ answer: 0 }] };
  const fresh = { check_version: 'v2', questions: [{ options: ['b', 'a'] }] };
  const e = {
    MAT: { a: kept }, snapOwner: () => 'u1', snapMaterial() {}, dataGet: () => gate.promise,
    OFF: { has: () => true, put: (_, m) => writes.push(m) },
  };
  vm.runInNewContext(refreshSource, e);
  e.refreshStudyCopy('a', 'url', 'u1', kept, fresh);
  assert.equal(fresh.answers, undefined); assert.equal(writes.length, 0);
  gate.resolve({ id: 'a', check_version: 'v2', questions: fresh.questions, answers: [{ answer: 1 }] });
  await new Promise(setImmediate);
  assert.equal(writes[0].answers[0].answer, 1);
});

test('audio plays whole or ranged when cache open, lookup or write fails', async () => {
  const source = readFileSync(new URL('../flow/public/sw.js', import.meta.url), 'utf8');
  const url = new URL('https://example.invalid/audio/v/a.mp4');
  for (const failure of ['open', 'match', 'put']) {
    const fail = async () => { throw Error('storage'); };
    const cache = { match: async () => undefined, put: fail };
    cache[failure] = fail;
    const e = {
      caches: { open: failure === 'open' ? fail : async () => cache },
      self: { addEventListener() {} }, Response, fetch: async () => new Response('abcdefgh'),
    };
    vm.runInNewContext(source, e);
    const full = await e.audio(new Request(url), url);
    assert.equal(full.status, 200); assert.equal(await full.text(), 'abcdefgh');
    const range = await e.audio(new Request(url, { headers: { Range: 'bytes=2-4' } }), url);
    assert.equal(range.status, 206); assert.equal(await range.text(), 'cde');
    e.fetch = fail;
    assert.equal((await e.audio(new Request(url), url)).status, 504);
  }
});

test('Today reconciles shared home responses after review or retry without interrupting another page', async () => {
  for (const action of ['summary', 'synced', 'failed', 'left', 'switched', 'playing', 'unchanged']) {
    const e = fixture(), gate = Promise.withResolvers();
    let draws = 0, reads = 0;
    e.S.home = { path: { line: { next: 'review' } } };
    Object.assign(e, {
      location: { hash: '#/' }, addEventListener() {}, sheetEl: { hidden: true }, document: {},
      route: () => draws++, paneFilling: () => false, LONG: { r: null }, audioBusy: () => action === 'playing',
      refreshHome: async () => { reads++; await gate.promise; return false; },
    });
    e.q.flush = async () => action === 'failed' ? 0 : 1;
    vm.runInNewContext(part('02-shell', 'function redrawQuietly(', '// Back in front') +
      part('10-welcome-today', 'async function refreshTodayPlan(', 'async function today('), e);
    const waiting = e.refreshTodayPlan(action !== 'summary');
    await new Promise(resolve => setImmediate(resolve));
    // A separate consumer already applied the shared response. The second sees changed=false.
    if (action !== 'unchanged') e.S.home = { path: { line: { next: 'read' } } };
    if (action === 'left') e.location.hash = '#/review';
    if (action === 'switched') e.S.user = { id: 2 };
    gate.resolve();
    await waiting;
    assert.equal(reads, action === 'failed' ? 0 : 1, action);
    assert.equal(draws, ['summary', 'synced'].includes(action) ? 1 : 0, action);
  }
});

test('day boundary expires home and review GETs, not materials or same-day reads', async () => {
  const e = fixture();
  let now = Date.parse('2026-12-14T23:59:30+08:00'), requests = 0;
  e.Date = { now: () => now };
  e.request = async () => ({ t: JSON.stringify(++requests) });
  const paths = ['/api/next/home', '/api/next/review', '/api/next/review?more=1', '/api/next/material?id=a'];
  const get = () => Promise.all(paths.map(path => e.dataGet(path)));
  assert.deepEqual(await get(), [1, 2, 3, 4]);
  now += 20000;
  assert.deepEqual(await get(), [1, 2, 3, 4]);
  now += 20000;
  assert.deepEqual(await get(), [5, 6, 7, 4]);
});

test('a pre-midnight home response cannot overwrite a new day', async () => {
  const e = fixture(), old = Promise.withResolvers();
  let now = Date.parse('2026-12-14T23:59:30+08:00');
  e.Date = { now: () => now };
  e.request = () => old.promise;
  const first = e.dataGet('/api/next/home');
  now += 60000;
  e.request = async () => ({ t: '2' });
  const current = e.dataGet('/api/next/home');
  old.resolve({ t: '1' });
  await assert.rejects(first);
  assert.equal(await current, 2);
});

test('POST cache eviction cannot revive yesterday’s delayed home response', async () => {
  const e = fixture(), old = Promise.withResolvers();
  let now = Date.parse('2026-12-14T23:59:30+08:00');
  e.Date = { now: () => now };
  e.request = () => old.promise;
  const first = e.api('/api/next/home');
  now += 45000;
  e.request = async () => ({ t: '2', j: { ok: true } });
  assert.equal(await e.api('/api/next/home'), 2);
  await e.api('/api/next/import', { text: 'fixture' });
  old.resolve({ t: '1' });
  await assert.rejects(first);
});

test('offline rollover retries even with an empty queue, only until the owner refreshes', async () => {
  const e = fixture();
  let now = Date.parse('2026-12-14T23:59:30+08:00'), reads = 0, draws = 0;
  e.S.home = { path: { line: { next: 'read' } } };
  Object.assign(e, { Date: { now: () => now }, checkOpenStudy: null, location: { hash: '#/' },
    parts: () => [''], refreshHome: async () => {
      if (++reads < 3) throw Error('offline');
      e.S.home = { path: { line: { next: 'review' } } };
      return true;
    }, redrawQuietly: () => draws++, document: { addEventListener(type, fn) { e.resume = fn; } },
    addEventListener(type, fn) { e.online = fn; } });
  e.q.flush = async () => 0;
  vm.runInNewContext(part('02-shell', 'const AWAY =', 'function needLogin(') +
    part('10-welcome-today', 'async function refreshTodayPlan(', 'async function today('), e);
  const tick = () => new Promise(resolve => setImmediate(resolve));
  e.document.visibilityState = 'hidden'; e.resume(); now += 45000;
  e.document.visibilityState = 'visible'; e.resume(); await tick();
  e.S.user = { id: 2 }; e.online(); await tick();
  assert.equal(reads, 1);
  e.S.user = { id: 1 }; e.online(); await tick();
  assert.deepEqual([reads, draws], [2, 0]);
  e.online(); await tick();
  assert.deepEqual([reads, draws], [3, 1]);
  e.online(); await tick();
  assert.deepEqual([reads, draws], [3, 1]);
});

test('short midnight resume refreshes Today without redrawing an active review', async () => {
  const e = fixture();
  let now = Date.parse('2026-12-14T23:59:30+08:00'), reads = 0, draws = 0;
  e.S.home = {};
  Object.assign(e, { Date: { now: () => now }, checkOpenStudy: null, location: { hash: '#/' },
    parts: () => [e.location.hash.slice(2)], refreshHome: async () => { reads++; return true; },
    redrawQuietly: () => draws++, document: { addEventListener(type, fn) { e.resume = fn; } } });
  vm.runInNewContext(part('02-shell', 'const AWAY =', 'function needLogin('), e);
  const away = async ms => {
    e.document.visibilityState = 'hidden'; e.resume(); now += ms;
    e.document.visibilityState = 'visible'; e.resume(); await Promise.resolve();
  };
  await away(10000);
  assert.deepEqual([reads, draws], [0, 0]);
  await away(30000);
  assert.deepEqual([reads, draws], [1, 1]);
  e.location.hash = '#/review';
  now += 86370000;
  await away(40000);
  assert.equal(draws, 1);
});

function todayLine(readHref = '#/m/demo') {
  const steps = ['review', 'read', 'listen', 'speak'].map((key, i) => ({
    key, title: key, href: ['#/review', readHref, '#/m/demo/listen', '#/two/demo'][i],
    state: key === 'read' ? 'todo' : 'done', minutes: 3,
  }));
  const line = { steps, stage: 'regular', minutes_left: 3 };
  const home = { path: { steps: [], line } };
  const nodes = new Set();
  const element = () => ({ remove() { nodes.delete(this); } });
  const env = {
    S: { user: { id: 7 }, home }, location: { hash: '#/m/demo/check' },
    view: { querySelector: () => [...nodes].find(n => n.className === 'one-flow'),
      insertBefore: n => nodes.add(n), appendChild: n => nodes.add(n) },
    document: { body: { contains: n => nodes.has(n) }, createElement: element,
      getElementById: id => [...nodes].find(n => n.id === id) },
    phase1On: () => true, sceneDay: () => 'today', load: () => ({ day: 'today' }),
    zhEn: zh => zh, esc: String, greeting: () => '', todayScene: () => 'desk',
    sceneOffered: () => false, announceHTML: () => '', updateCardHTML: () => '', trialSurveyHTML: () => '', phrasesRow: () => null,
    clearInterval() {}, setInterval(fn) { env.poll = fn; }, refreshHome: async () => {},
  };
  vm.runInNewContext([
    part('15-today-one', 'const ONE_STEP_NAME', "document.body.classList.toggle('wide-one'") + '}',
    part('15-today-one', 'function oneMoreDayHTML', '// the opening two sentences'),
    readFileSync(new URL('../flow/public/src/next/16-today-one-flow.js', import.meta.url), 'utf8'),
  ].join('\n'), env);
  return { env, steps, line, home, go: () => env.document.getElementById('oneFlowGo') };
}

test('fixed plan completion uses estimated activity, never the step budget', () => {
  for (const english of [false, true]) {
    const { env, home, line, steps } = todayLine();
    env.zhEn = (zh, en) => english ? en : zh;
    steps.forEach((s, i) => { s.state = 'done'; s.minutes = [0, 10, 2, 3][i]; });
    line.done = true;
    for (const n of [7, 27, 0, undefined, -1, '15']) {
      home.path.studied = n;
      env.renderOne(home);
      const summary = english ? '4 plan steps complete' : '计划完成 4 步';
      const time = [7, 27].includes(n) ? (english ? ' · About ' + n + ' min studied today' : ' · 今天学了约 ' + n + ' 分钟') : '';
      assert.equal(env.view.innerHTML.split('>' + summary + time + '<').length, 3);
      assert.doesNotMatch(env.view.innerHTML, /15 min|15 分钟/);
    }
    line.done = false;
    steps[1].state = 'todo';
    home.path.studied = 27;
    env.renderOne(home);
    assert.match(env.view.innerHTML, /还要约 3 分钟/);
    assert.doesNotMatch(env.view.innerHTML, /27 min|27 分钟/);
  }
});

for (const href of ['#/m/demo', '#/m/demo/read']) {
  test('fixed plan renders reading links and keeps exact step boundaries for ' + href, () => {
    const { env, line, steps, home } = todayLine(href);
    env.renderOne(home);
    const html = env.view.innerHTML;
    for (const tap of ['one-step-read', 'one-start', 'one-go']) {
      assert.ok(html.includes('href="#/m/demo/read" data-tap="' + tap + '"'), tap);
    }
    assert.equal(steps[1].href, href);
    assert.match(env.oneRow(steps[1], 1, true), /href="#\/walk"/);
    assert.match(env.oneMoreDayHTML(home, line, null, steps[1]), /href="#\/m\/demo\/read" data-tap="one-again-read"/);
    for (const [hash, expected] of [['#/m/demo/read', 'read'], ['#/m/demo/check', 'read'],
      ['#/m/demo/check?from=today', 'read'], ['#/m/demo/listen', 'listen'], ['#/m/demo', 'listen'],
      ['#/m/demo/output', null], ['#/m/demo/check/extra', null], ['#/m/demo2/check', null],
      ['#/m/demo/listen/again', null], ['#/review', 'review'], ['#/two/demo', 'speak']]) {
      env.location.hash = hash;
      assert.equal(env.flowStepNow(line)?.key ?? null, expected, hash);
    }
  });
}

test('heard alone keeps listening open on Today, re-entry and refresh until the plan confirms it', async () => {
  const { env, steps, line, home, go } = todayLine();
  steps[1].state = 'done';
  steps[2].state = 'heard';
  line.next = 'listen';
  line.done = false;
  env.renderOne(home);
  assert.match(env.view.innerHTML, /href="#\/m\/demo\/listen" data-tap="one-go"/);
  for (const ear of [false, true]) {
    const row = env.oneRow(steps[2], 2, ear, true);
    assert.match(row, /听过/);
    assert.doesNotMatch(row, /做完了|✓|one-step done|读的时候听过了/);
  }
  env.oneFlowMount();
  assert.equal(go().href, '#/m/demo/listen');
  env.location.hash = go().href;
  for (let visit = 0; visit < 2; visit++) {
    env.oneFlowMount();
    await env.poll();
    assert.equal(go(), undefined);
    assert.match(env.view.querySelector().innerHTML, /class="cur"/);
  }
  steps[2].state = 'done';
  line.done = true;
  line.next = null;
  await env.poll();
  assert.equal(go().textContent, '今天完成');
  assert.equal(go().href, '#/');
  env.renderOne(home);
  assert.doesNotMatch(env.view.innerHTML, /<a class="one-(go|start)"/);
  for (const step of steps) {
    env.location.hash = step.href;
    env.oneFlowMount();
    assert.equal(go().href, '#/');
  }
});

test('a listening visit marked only heard cannot skip ahead to speaking', async () => {
  const { env, steps, go } = todayLine();
  steps[1].state = 'done';
  steps[2].state = 'heard';
  steps[3].state = 'todo';
  env.location.hash = '#/m/demo/listen';
  env.oneFlowMount();
  assert.equal(go(), undefined);
  steps[2].state = 'done';
  await env.poll();
  assert.equal(go().href, '#/two/demo');
});

test('hands-free offers close listening only when heard is the final open step', () => {
  for (const english of [false, true]) {
    const { env, steps, home, line } = todayLine();
    env.zhEn = (zh, en) => english ? en : zh;
    env.todayScene = () => 'listen';
    env.sceneMinutes = () => 12;
    env.sceneOffered = () => true;
    env.sceneHTML = () => '<button data-scene="desk"></button><button data-scene="listen"></button>';
    steps[1].state = 'done';
    steps[2].state = 'heard';
    env.renderOne(home);
    const html = env.view.innerHTML;
    for (const tap of ['one-go', 'one-start', 'one-step-listen']) {
      assert.ok(html.includes('href="#/m/demo/listen/close" data-tap="' + tap + '"'), tap);
    }
    assert.ok(html.includes(english ? 'Close listening' : '去精听完成'));
    assert.ok(html.includes(english ? 'Play all' : '播放全文'));
    assert.match(html, /data-scene="desk"/);
    assert.match(html, /data-scene="listen"/);
    assert.doesNotMatch(html, /data-walk-min|不用看屏幕|no need to look/);
    for (const [listen, speak] of [['todo', 'done'], ['heard', 'todo']]) {
      steps[2].state = listen; steps[3].state = speak;
      env.renderOne(home);
      assert.match(env.view.innerHTML, /href="#\/walk" data-walk-min="12"/);
      assert.doesNotMatch(env.view.innerHTML, /去精听完成|Close listening/);
    }
    steps[3].state = 'done';
    line.stage = 'first-week';
    env.renderOne(home);
    assert.doesNotMatch(env.view.innerHTML, /去精听完成|Close listening|data-walk-min/);
  }
});

test('close listening deep link keeps the plan step on reload and leaves normal listening preferences alone', () => {
  const { env, line, steps, go } = todayLine();
  steps[1].state = 'done';
  steps[2].state = 'heard';
  const init = part('21-study-listen', 'const MODES =', 'const stripLabel =');
  const today = part('15-today-one', 'function renderOne(', 'function oneMoreDayHTML(');
  assert.doesNotMatch(today, /flow-next-listen-mode/);
  for (const mode of ['shadow', 'dictate']) {
    for (const [path, expected] of [['listen/close', 'listen'], ['listen/close', 'listen'], ['listen', mode]]) {
      env.location.hash = '#/m/demo/' + path;
      const e = { st: {}, parts: () => env.location.hash.slice(2).split('/'), load: () => mode };
      vm.runInNewContext(init, e);
      assert.equal(e.st.mode, expected);
      env.oneFlowMount();
      assert.match(env.view.querySelector().innerHTML, /3 \/ 4 · 听/);
      assert.equal(go(), undefined);
    }
  }
  for (const hash of ['#/m/other/listen/close', '#/m/demo/listen/close/extra', '#/m/demo/read/close']) {
    env.location.hash = hash;
    assert.equal(env.flowStepNow(line), null);
  }
});

test('only speaking left in hands-free mode does not restart the completed listening steps', () => {
  const { env, steps, home } = todayLine();
  env.todayScene = () => 'listen';
  env.sceneMinutes = () => 12;
  steps[1].state = 'done';
  steps[3].state = 'todo';
  env.renderOne(home);
  for (const tap of ['one-go', 'one-start']) {
    assert.ok(env.view.innerHTML.includes('href="#/two/demo" data-tap="' + tap + '">继续：说两句'), tap);
  }
  assert.doesNotMatch(env.view.innerHTML, /不用看屏幕/);
  steps[2].state = 'todo';
  env.renderOne(home);
  assert.match(env.view.innerHTML, /href="#\/walk" data-walk-min="12"/);
  assert.match(env.view.innerHTML, /href="#\/walk" data-tap="one-start">开始听/);
});

test('fixed plan polls check completion and removes stale actions on same-material navigation', async () => {
  const { env, steps, go } = todayLine();
  env.oneFlowMount();
  assert.match(env.view.querySelector().innerHTML, /2 \/ 4 · 读/);
  assert.equal(go(), undefined);
  env.refreshHome = async () => { steps[1].state = 'done'; };
  await env.poll();
  assert.equal(go().textContent, '今天完成');
  assert.equal(go().href, '#/');
  steps[2].state = 'todo';
  await env.poll();
  assert.equal(go().href, '#/m/demo/listen');
  env.location.hash = '#/m/demo/output';
  env.oneFlowMount();
  assert.equal(env.view.querySelector(), undefined);
  assert.equal(go(), undefined);
  steps[1].state = 'todo';
  env.location.hash = '#/review';
  env.oneFlowMount();
  assert.equal(go().href, '#/m/demo/read');
});

test('a previous reading poll cannot recreate the action on another step', async () => {
  const { env, steps, go } = todayLine();
  const gate = Promise.withResolvers();
  env.refreshHome = () => gate.promise;
  env.oneFlowMount();
  const pending = env.poll();
  env.location.hash = '#/m/demo/listen';
  steps[2].state = 'todo';
  env.oneFlowMount();
  steps[2].state = 'done';
  gate.resolve();
  await pending;
  assert.equal(go(), undefined);
});

test('public grading cannot acknowledge a replay under a guest or different account', async () => {
  const e = fixture(), action = { path: '/api/next/check', body: { choice: 0, operation_id: 'keep' } };
  e.q.push(action);
  let posted = 0;
  for (const id of [null, 2, 1]) {
    e.request = async (path, body) => {
      if (path === '/api/session') return { j: { user: id && { id, csrf: 'fixture', storage: 'ok', terms: 'ok' } } };
      posted++;
      assert.deepEqual(structuredClone(body), action.body);
      return { j: { correct: false } };
    };
    assert.equal(await e.q.flush(), id === 1 ? 1 : 0);
  }
  assert.equal(posted, 1);
});

test('full storage during migration cannot reassign an old queue on next launch', () => {
  const e = fixture(), snapshot = id => ({ owner: 'u' + id, home: { session: { user: { id } } } });
  e.save('flow-next-outbox', [entry()]);
  const write = e.localStorage.setItem;
  e.localStorage.setItem = function (k, v) { if (k.includes(':u')) throw Error('quota'); write.call(this, k, v); };
  e.q.migrate(snapshot(1)); e.snapClear(); e.S.user = { id: 2 };
  e.localStorage.setItem = write;
  e.q.migrate(snapshot(2));
  assert.equal(e.q.list().length, 0);
  assert.equal(e.q.list('u1').length, 1);
});

test('first legacy read failure preserves the original account through switch and restart', async () => {
  for (const fault of ['once', 'source', 'marker', 'all', 'malformed']) {
    const a = fixture(), storage = a.localStorage, calls = [];
    const source = 'flow-next-outbox', old = { path: '/api/next/relisten', body: { pack: 'article-A', understood: 1 } };
    const home = (e, id) => {
      e.S.user = { id }; e.S.csrf = 'fixture'; e.S.home = { session: { user: e.S.user } }; e.snapHome();
    };
    const wire = e => {
      e.localStorage = storage;
      e.request = async (path, body) => {
        if (path === old.path) calls.push(e.S.user.id);
        else assert.equal(path, '/api/account/switch');
        return { j: {} };
      };
    };
    wire(a); home(a, 1); a.save(source, [old]);
    const read = storage.getItem;
    let denied = true;
    storage.getItem = function (k) {
      if (denied && (fault === 'all' || k === (fault === 'marker' ? source + '-owner' : source))) {
        if (fault === 'malformed') return '[';
        if (fault === 'once') denied = false;
        throw Error('read denied');
      }
      return read.call(this, k);
    };
    await a.q.recover(a.snapGet());
    a.refreshHome = async () => home(a, 2); a.location = { hash: '#/' }; a.switchedBar = () => {};
    vm.runInContext(part('81-switch', 'async function switchTo', 'function forgetSheet'), a);
    if (fault === 'all') denied = false;
    await a.switchTo({ id: 2, username: 'b' }, {});
    if (denied) {
      assert.equal(a.S.user.id, 1, fault);
      assert.equal(a.snapGet().owner, 'u1');
      denied = false;
      await a.switchTo({ id: 2, username: 'b' }, {});
    }
    assert.equal(a.S.user.id, 2);
    for (const id of [2, 2, 1]) {
      const next = fixture(storage); wire(next); next.S.user = { id };
      await next.q.recover(next.snapGet()); await next.q.flush();
    }
    assert.deepEqual(calls, [1], fault);
  }
});

test('unknown legacy work stays isolated when its first read fails without a snapshot', async () => {
  const e = fixture(), read = e.localStorage.getItem;
  e.save('flow-next-outbox', [entry()]);
  e.q.fallbackOwner = async () => undefined;
  e.localStorage.getItem = function (k) {
    if (k === 'flow-next-outbox') { this.getItem = read; throw Error('denied'); }
    return read.call(this, k);
  };
  await e.q.recover(null);
  e.S.home = { session: { user: e.S.user } }; e.snapHome();
  await e.q.beforeAccountChange();
  assert.equal(e.load('flow-next-outbox-owner'), 'unknown');
  assert.equal(e.q.list().length, 0);
  assert.equal(e.load('flow-next-outbox').length, 1);
});

test('legacy removal failures never replay a migrated action after restart or account switch', async () => {
  for (const failure of ['once', 'twice', 'always', 'silent']) {
    const first = fixture(), storage = first.localStorage, sent = [];
    const old = { path: '/api/next/relisten', body: { pack: 'article', understood: 1 } };
    first.save('flow-next-outbox', [old]);
    first.save('unrelated', 'keep');
    first.q.push(entry(), 'u2');
    const remove = storage.removeItem;
    let left = failure === 'once' ? 1 : failure === 'twice' ? 2 : Infinity;
    storage.removeItem = function (key) {
      if (key === 'flow-next-outbox' && left-- > 0) {
        if (failure === 'silent') return;
        throw Error('refused');
      }
      remove.call(this, key);
    };
    const open = async id => {
      const e = fixture(storage);
      e.S.user = { id }; e.S.home = { session: { user: e.S.user } };
      e.request = async (path, body) => { sent.push([id, path, structuredClone(body)]); return { j: {} }; };
      await e.q.recover(e.snapGet());
      await e.q.flush();
      return e;
    };
    first.S.home = { session: { user: first.S.user } };
    first.snapHome();
    const a = await open(1);
    await a.q.beforeAccountChange(); a.snapClear();
    a.S.user = { id: 2 }; a.S.home = { session: { user: a.S.user } }; a.snapHome();
    await open(2); await open(2); await open(1);
    assert.deepEqual(sent, [[1, old.path, old.body], [2, entry().path, entry().body]], failure);
    assert.equal(first.load('unrelated'), 'keep');
  }
});

test('a read-only legacy source blocks only its copied batch until retirement is verified', async () => {
  const e = fixture(), storage = e.localStorage, key = 'flow-next-outbox';
  const old = { path: '/api/next/relisten', body: { pack: 'article', understood: 1 } };
  e.save(key, [old, old]);  // identical legacy actions are not necessarily duplicates
  e.q.push(entry());
  const { removeItem, setItem } = storage;
  storage.removeItem = function (k) { if (k !== key) removeItem.call(this, k); };
  storage.setItem = function (k, v) { if (k !== key) setItem.call(this, k, v); };
  const snapshot = id => ({ owner: 'u' + id, home: { session: { user: { id } } } });
  await e.q.recover(snapshot(1));
  assert.equal(await e.q.flush(), 0);
  assert.equal(e.load('flow-next-outbox-owner'), 'u1');
  await e.q.beforeAccountChange(); e.snapClear();
  const next = fixture(storage);
  next.S.user = { id: 2 };
  await next.q.recover(snapshot(2));
  assert.equal(next.q.list('u1').length, 3);
  assert.equal(await next.q.flush(), 0);
  storage.removeItem = removeItem; storage.setItem = setItem;
  await next.q.recover(snapshot(2));
  assert.equal(next.load(key), null);
  assert.equal(next.q.list('u2').length, 0);
  assert.deepEqual(structuredClone(next.q.list('u1')), [old, old, entry()]);
  next.S.user = { id: 1 };
  assert.equal(await next.q.flush(), 3);
  await next.q.recover(snapshot(1));
  assert.equal(await next.q.flush(), 0);
});

test('migration waits for a readable destination instead of replacing other pending work', async () => {
  const e = fixture(), read = e.localStorage.getItem;
  const snap = { owner: 'u1', home: { session: { user: { id: 1 } } } };
  const old = { path: '/api/next/relisten', body: { pack: 'article', understood: 0 } };
  e.q.push(entry()); e.save('flow-next-outbox', [old]);
  e.localStorage.getItem = function (k) {
    if (k === e.q.key('u1')) throw Error('unavailable');
    return read.call(this, k);
  };
  await e.q.recover(snap);
  e.localStorage.getItem = read;
  assert.deepEqual(structuredClone(e.q.list()), [entry()]);
  assert.deepEqual(structuredClone(e.load('flow-next-outbox')), [old]);
  await e.q.recover(snap);
  assert.deepEqual(structuredClone(e.q.list()), [old, entry()]);
});

test('emptying a partition survives denied deletes without resending after restart', async () => {
  const e = fixture();
  e.q.push(entry());
  e.localStorage.removeItem = () => { throw Error('refused'); };
  assert.equal(await e.q.flush(), 1);
  const reopened = fixture();
  reopened.localStorage = e.localStorage;
  assert.equal(await reopened.q.flush(), 0);
});

function fullLegacyStore() {
  const e = fixture(), snap = { v: 1, owner: 'u1', home: { session: { user: { id: 1 } } } };
  e.save('flow-snap', snap); e.save('flow-next-outbox', [entry()]);
  e.restore = e.localStorage.setItem;
  e.localStorage.setItem = () => { throw Error('quota'); };
  e.q.migrate(e.snapGet());
  return e;
}

test('all local writes fail: logout clears private snapshots and a new page recovers the original owner', async () => {
  const e = fullLegacyStore();
  let marker;
  const fallback = async value => { if (value !== undefined) marker = value; return marker; };
  e.q.fallbackOwner = fallback;
  await e.logoutHere({}, true, false);
  assert.equal(e.S.user, null);
  assert.equal(e.snapGet(), null);
  assert.equal(marker, 'u1');
  assert.equal(e.load('flow-next-outbox').length, 1);
  const next = fixture();
  next.localStorage = e.localStorage; next.localStorage.setItem = e.restore;
  next.S.user = { id: 2 }; next.q.fallbackOwner = fallback;
  await next.q.recover(next.snapGet());
  assert.equal(next.snapGet(), null);
  assert.equal(next.q.list().length, 0); assert.equal(next.q.list('u1').length, 1);
  assert.equal(next.load('flow-next-outbox'), null);
  assert.equal(marker, null);
});

test('both stores unavailable: retry before changing accounts, never adopt the next login', async () => {
  const e = fullLegacyStore(), calls = [];
  e.request = async path => { calls.push(path); return { j: { ok: true } }; };
  await e.logoutHere({}, true, false);
  assert.equal(calls.length, 0);
  assert.match(e.notices.at(-1), /重试/);
  assert.equal(e.load('flow-next-outbox').length, 1);
  e.S.user = { id: 2 }; e.localStorage.setItem = e.restore;
  e.q.migrate({ v: 1, owner: 'u2', home: { session: { user: { id: 2 } } } });
  assert.equal(e.q.list('u1').length, 1); assert.equal(e.q.list().length, 0);
  assert.equal(e.q.unpinned, false);
});

test('deleting an account clears its unpinned legacy queue, never another account’s', async () => {
  for (const id of [1, 2]) {
    const e = fullLegacyStore();
    e.S.user = { id };
    e.forgetAccountHere();
    assert.equal(e.snapGet(), null);
    assert.equal(e.load('flow-next-outbox') === null, id === 1);
    e.localStorage.setItem = e.restore;
    e.q.migrate(null);
    assert.equal(e.q.list('u1').length, id === 1 ? 0 : 1);
    assert.equal(e.q.list('u2').length, 0);
  }
});

test('weekly report and shared image qualify the stability count in both languages', async () => {
  const src = readFileSync(new URL('../flow/public/src/next/73-report.js', import.meta.url), 'utf8');
  for (const en of [false, true]) for (const mastered of [0, 1, 123456]) {
    const r = { mastered, days: 1, minutes: 10, materials: 2, learned: 3, outputs: 4, skills: [], watch: [] };
    const lines = [], view = {}, empty = () => '';
    const g = { fillRect() {}, fillText: (s, x, y, max) => lines.push({ s, x, y, max }) };
    const ctx = {
      S: { user: {} }, view, api: async () => r, uiLang: () => en ? 'en' : 'zh',
      zhEn: (zh, english) => en ? english : zh, qty: (n, zh, unit) => n + ' ' + unit,
      dayMonth: empty, esc: empty, requestAnimationFrame: empty, historyWeekRow: empty, fiTile: empty,
      brandFoot: empty, habitNote: empty, document: { getElementById: () => ({}),
        createElement: () => ({ getContext: () => g, toDataURL: empty }) },
    };
    vm.runInNewContext(src, ctx);
    await ctx.reportView();
    ctx.shareImage(r);
    const hero = view.innerHTML.split('</section>')[0];
    for (const text of [hero, lines.map(l => l.s).join(' ')]) {
      assert.doesNotMatch(text, /长期记忆|记牢|long-term memory|mastered/i);
      assert.match(text, en ? /≥21 days/ : /≥21 天/);
      assert.match(text, en ? /estimated memory stability/i : /算法估计/);
      assert.match(text, en ? /older words/ : /旧词/);
    }
    assert.ok(hero.includes(String(mastered)));
    const cell = lines.filter(l => l.x === 430 && l.y >= 540 && l.y < 730);
    assert.equal(cell[0].s, String(mastered));
    assert.ok(cell.length === 2 && cell.every(l => l.max <= 240));
    assert.equal(lines.filter(l => l.y > 730 && l.y < 830 && l.max <= 920).length, 2);
  }
});

test('identical visible questions require a matching version for both inherited and downloaded keys', async () => {
  const questions = [{ prompt: 'Where?', options: ['park', 'library'] }];
  for (const [old, now, fetched, expected] of [
    ['v1', 'v1', null, 1], ['v1', 'v2', 'v2', 0], ['v1', 'v2', 'v1', null],
    [undefined, undefined, undefined, null], ['', '', '', null], ['v1', undefined, 'v1', null],
    [undefined, 'v2', undefined, null], ['v1', 'v2', undefined, null],
  ]) {
    const kept = { questions, check_version: old, answers: [{ answer: 1, evidence: 'library' }] };
    const fresh = { questions, check_version: now }, writes = [];
    const e = {
      MAT: { a: kept }, snapOwner: () => 'u1', snapMaterial() {},
      OFF: { has: () => true, put: (_, m) => writes.push(m.answers) },
      dataGet: async () => ({ id: 'a', questions, check_version: fetched, answers: [{ answer: 0, evidence: 'park' }] }),
    };
    vm.runInNewContext(refreshSource, e);
    e.refreshStudyCopy('a', 'url', 'u1', kept, fresh);
    await new Promise(setImmediate);
    assert.equal(fresh.answers?.[0].answer ?? null, expected);
    assert.deepEqual(writes, expected == null ? [] : [expected ? kept.answers : [{ answer: 0, evidence: 'park' }]]);
  }
});

test('only explicit reading version expiry allows later work to pass a conflict', async () => {
  const path = '/api/next/check', expired = 'check_version_expired';
  for (const [endpoint, code, drop] of [[path, expired, true], [path, undefined, false],
    [path, 'round_conflict', false], ['/api/next/review', expired, false]]) {
    const e = fixture(), seen = [];
    const old = { path: endpoint, body: { pack: 'a', check_version: 'old', round_id: 'first' } };
    const progress = { path: '/api/next/progress', body: { pack: 'a', step: 'check' } };
    const next = { path, body: { pack: 'a', check_version: 'new', round_id: 'second' } };
    for (const item of [old, progress, next]) e.q.push(item);
    e.q.push(entry(), 'u2');
    e.request = async (url, body) => {
      if (url === '/api/session') return { j: { user: { id: 1, csrf: 'fixture', storage: 'ok', terms: 'ok' } } };
      seen.push(body.round_id || body.step);
      if (body.round_id === 'first') throw { status: 409, code };
      return { j: { ok: true } };
    };
    assert.equal(await e.q.flush(), drop ? 1 : 0);
    assert.deepEqual(seen, drop ? ['first', 'check', 'second'] : ['first']);
    assert.deepEqual(structuredClone(e.q.list()), drop ? [] : [old, progress, next]);
    assert.deepEqual(structuredClone(e.q.list('u2')), [entry()]);
    assert.equal(e.notices.some(s => s.includes('重新练习')), drop);
    assert.ok(!e.notices.some(s => /[23] 项已同步/.test(s)));
  }
});

test('an expired check alone is not a success, and a late refusal cannot change another account', async () => {
  for (const switched of [false, true]) {
    const e = fixture(), old = { path: '/api/next/check', body: { pack: 'a', check_version: 'v1' } };
    e.q.push(old);
    e.q.push(entry(), 'u2');
    e.request = async path => {
      if (path === '/api/session') return { j: { user: { id: 1, csrf: 'fixture', storage: 'ok', terms: 'ok' } } };
      if (switched) e.S.user = { id: 2 };
      throw { status: 409, code: 'check_version_expired' };
    };
    assert.equal(await e.q.flush(), 0);
    assert.deepEqual(structuredClone(e.q.list('u1')), switched ? [old] : []);
    assert.deepEqual(structuredClone(e.q.list('u2')), [entry()]);
    assert.equal(e.notices.length, switched ? 0 : 1);
    if (!switched) assert.match(e.notices[0], /未计分.*重新练习/);
  }
});

test('one failed snapshot read does not strand the original owner’s queue', async () => {
  const e = fixture();
  e.save('flow-snap', { v: 1, owner: 'u1', home: { session: { user: { id: 1 } } } });
  e.save('flow-next-outbox', [entry()]);
  e.q.fallbackOwner = async () => undefined;
  const read = e.localStorage.getItem;
  e.localStorage.getItem = function (key) {
    if (key === 'flow-snap') { this.getItem = read; throw new Error('temporarily unavailable'); }
    return read.call(this, key);
  };
  await e.q.recover(e.snapGet());
  assert.equal(e.q.list('u1').length, 1);
  assert.equal(e.q.list('u2').length, 0);
});

test('voice balances show remaining characters even during a site import pause', () => {
  const voice = { enabled: true, remaining: 80, limit: 100, import_remaining: 20, import_limit: 20, imports_busy: true };
  for (const en of [false, true]) {
    const e = { window: {}, zhEn: (zh, english) => en ? english : zh };
    vm.runInNewContext(part('81-me', 'function voiceUsageStatus(', 'let usageTurn'), e);
    const html = e.voiceUsageHTML({ voice });
    assert.match(html, /80 \/ 100/);
    assert.match(html, /20 \/ 20/);
    assert.match(html, en ? /on hold across the site/ : /全站今天暂停/);
    assert.match(html, en ? /if a local voice is available/ : /有可用语音/);
    assert.equal(e.voiceUsageStatus({ voice: { ...voice, imports_busy: false } }), '');
    assert.equal(e.voiceUsageHTML({}), '');
  }
});

test('offline expiry invalidates only the matching saved reading round', async () => {
  for (const change of [{}, { owner: 'u2' }, { pack: 'b' }, { version: 'new' }, { round: 'other' }]) {
    const e = fixture(), key = 'flow-next-steps-check:u1:a';
    const meta = { owner: 'u1', pack: 'a', version: 'old', round: 'first' };
    const saved = { ...meta, marks: [false, null], ...change };
    e.save(key, saved);
    e.q.push({ path: '/api/next/check', body: { pack: 'a', check_version: 'old', round_id: 'first' } });
    e.request = async url => {
      if (url === '/api/session') return { j: { user: { id: 1, csrf: 'fixture', storage: 'ok', terms: 'ok' } } };
      throw { status: 409, code: 'check_version_expired' };
    };
    assert.equal(await e.q.flush(), 0);
    assert.deepEqual(structuredClone(e.load(key)), Object.keys(change).length ? saved : { ...meta, expired: true });
  }
});

test('a committed answer takes precedence over a different queued choice without blocking later work', async () => {
  for (const round of ['first', 'newer']) {
    const e = fixture(), key = 'flow-next-steps-check:u1:a', calls = [];
    e.save(key, { owner: 'u1', pack: 'a', version: 'v', round, marks: [false, null] });
    e.q.push({ path: '/api/next/check', body: { pack: 'a', check_version: 'v', round_id: 'first', index: 0, choice: 1 } });
    e.q.push({ path: '/api/next/relisten', body: { pack: 'a' } });
    e.request = async url => {
      if (url === '/api/session') return { j: { user: { id: 1, csrf: 'fixture', storage: 'ok', terms: 'ok' } } };
      calls.push(url);
      if (url === '/api/next/check') throw { status: 409, code: 'check_already_answered', firstCorrect: true };
      return { j: {} };
    };
    assert.equal(await e.q.flush(), 1);
    assert.equal(await e.q.flush(), 0);
    assert.equal(e.q.list().length, 0);
    assert.equal(e.load(key).marks[0], round === 'first');
    assert.deepEqual(calls, ['/api/next/check', '/api/next/relisten']);
    assert.match(e.notices[0], /最先同步成功/);
  }
});

test('concurrent tabs share a non-blocking flush per account and retry once the holder leaves', async () => {
  const a = fixture(), b = fixture(), held = new Set(), calls = [], gate = Promise.withResolvers();
  b.localStorage = a.localStorage;
  a.navigator.locks = b.navigator.locks = {
    async request(name, options, fn) {
      assert.equal(options.ifAvailable, true);
      if (held.has(name)) return fn(null);
      held.add(name);
      try { return await fn({ name }); } finally { held.delete(name); }
    },
  };
  a.q.push(entry());
  a.request = () => { calls.push('a'); return gate.promise; };
  b.request = async () => { calls.push('b'); return { j: {} }; };
  const first = a.q.flush();
  await new Promise(setImmediate);
  assert.equal(await b.q.flush(), 0);
  assert.deepEqual(calls, ['a']);
  b.S.user = { id: 2 };
  b.q.push(entry());
  assert.equal(await b.q.flush(), 1);
  b.S.user = { id: 1 };
  gate.reject({ network: true });
  assert.equal(await first, 0);
  assert.equal(await b.q.flush(), 1);
  assert.deepEqual(calls, ['a', 'b', 'b']);
  assert.equal(a.q.list().length, 0);
});

test('denied locks fall back before sending but never replay after the callback ran', async () => {
  for (const mode of ['getter', 'denied', 'after']) {
    const e = fixture();
    let calls = 0;
    e.q.push(entry());
    e.request = async () => { calls++; throw { network: true }; };
    Object.defineProperty(e.navigator, 'locks', { get() {
      if (mode === 'getter') throw Error('unavailable');
      return { async request(name, opts, fn) {
        if (mode === 'after') await fn({ name });
        throw Error('denied');
      } };
    } });
    assert.equal(await e.q.flush(), 0);
    assert.equal(calls, 1);
    assert.equal(e.q.list().length, 1);
  }
});

test('a stale tab cannot rate or report listening, even before a network request', async () => {
  const e = fixture();
  const chip = { dataset: { und: '2' }, closest: () => e.pane, setAttribute() {}, removeAttribute() {} };
  const card = { classList: { contains: () => false }, querySelector: () => null };
  Object.assign(e, {
    chip, pane: { querySelectorAll: () => [chip] }, view: { querySelector: () => card },
    studyOwner: 'u1', tipSeen() {}, document: {}, id: 'pack', rid: s => s, keys() {},
    peek: null, undo: { owner: 'u1', offline: true, body: entry().body }, c: { id: 1 }, shownMode: 'recognize', i: 0, doneIds: new Set(), left: null, missed: new Map(),
    saveLearningAction: (owner, path, body) => e.request(path, body),
  });
  vm.runInNewContext([
    part('21-study-listen', 'const RELISTEN =', '// 先盲听'),
    part('60-review', 'const reviewOwner = snapOwner()', 'async function known()'),
    'bindRelisten();',
  ].join('\n'), e);
  e.save('flow-snap', { v: 1, owner: 'u2' });
  let requests = 0;
  e.request = async () => { requests++; throw { network: true }; };
  await chip.onclick();
  await e.rate('good', 50);
  await e.takeBack();
  assert.ok(e.undo);
  assert.equal(requests, 0);
  assert.equal(e.notices.length, 3);
  for (const notice of e.notices) assert.match(notice, /账号.*刷新/);
  assert.equal(e.q.list('u1').length + e.q.list('u2').length, 0);
});

test('an explicit account change blocks late offline saves and reconnect until the owner returns', async () => {
  const listen = { path: '/api/next/relisten', body: { pack: 'pack', understood: 2, operation_id: 'listen' } };
  for (const actions of [[entry(), listen], [listen, entry()]]) {
    const e = fixture(), sent = [];
    e.request = async (path, body) => { sent.push({ path, body: structuredClone(body) }); return { j: {} }; };
    assert.equal(e.q.push(actions[0]), true); // no snapshot yet
    e.snapHome();
    assert.equal(e.q.push(actions[1]), true);
    e.save('flow-snap', { v: 1, owner: 'u2' });
    for (const item of actions) assert.equal(e.q.push(item), false);
    assert.equal(await e.q.flush(), 0);
    assert.deepEqual(sent, []);
    assert.deepEqual(structuredClone(e.q.list()), actions);
    assert.equal(e.q.list('u2').length, 0);
    e.snapHome();
    assert.equal(await e.q.flush(), 2);
    assert.equal(await e.q.flush(), 0);
    assert.deepEqual(sent, actions);
  }
});

test('switch during replay keeps the unsent tail and skips stale home refresh', async () => {
  const e = fixture();
  e.q.push(entry()); e.q.push({ ...entry(), body: { id: 2 } });
  let refreshed = 0;
  e.refreshHome = async () => { refreshed++; };
  e.request = async () => { e.save('flow-snap', { v: 1, owner: 'u2' }); return { j: {} }; };
  assert.equal(await e.q.flush(), 1);
  assert.equal(refreshed, 0);
  assert.deepEqual(structuredClone(e.q.list()).map(x => x.body.id), [2]);
});

test('a session reply arriving after another tab switched cannot resume a cold queue', async () => {
  const e = fixture(), calls = [];
  e.S.csrf = '';
  e.q.push(entry());
  e.request = async path => {
    calls.push(path);
    e.save('flow-snap', { v: 1, owner: 'u2' });
    return { j: { user: { id: 1, storage: 'ok', terms: 'ok', csrf: 'fixture' } } };
  };
  assert.equal(await e.q.flush(), 0);
  assert.deepEqual(calls, ['/api/session']);
  assert.equal(e.S.csrf, '');
  assert.deepEqual(structuredClone(e.q.list()), [entry()]);
  assert.match(e.notices.at(-1), /切回原账号/);
});

test('switch invalidates the old page even if the new snapshot cannot be stored', async () => {
  for (const retained of [false, true]) {
    const old = fixture(), next = fixture();
    next.localStorage = old.localStorage;
    old.snapHome();
    const original = old.load('flow-snap');
    old.q.push(entry());
    next.snapClear();
    next.S.user = { id: 2 };
    const write = next.localStorage.setItem;
    next.localStorage.setItem = function (k, v) {
      if (k === 'flow-snap') throw Error('quota');
      write.call(this, k, v);
    };
    next.snapHome();
    if (retained) write.call(next.localStorage, 'flow-snap', JSON.stringify(original));
    let calls = 0;
    old.request = async () => { calls++; return { j: {} }; };
    assert.equal(old.q.push(entry()), false);
    assert.equal(await old.q.flush(), 0);
    assert.equal(calls, 0);
    assert.deepEqual(structuredClone(old.q.list()), [entry()]);
    assert.equal(next.q.push(entry()), !retained);
  }
});

test('late failure and a visible retry both stop on account switch without another request', async () => {
  for (const path of ['/api/next/relisten', '/api/next/review']) {
    for (const mode of ['late', 'storage', 'click']) {
      const e = fixture(), gate = Promise.withResolvers(), button = {};
      let calls = 0, shown = 0, listener;
      Object.assign(e, {
        document: { createElement: () => ({ querySelector: () => button, remove: () => shown-- }) },
        addEventListener: (name, cb) => { listener = cb; },
        removeEventListener: () => { listener = null; },
        request: () => { calls++; return gate.promise; },
      });
      vm.runInContext(part('60-review', 'async function saveLearningAction', 'async function reviewView'), e);
      const job = e.saveLearningAction('u1', path, entry().body, { append() { shown++; } });
      await new Promise(setImmediate);
      if (mode !== 'late') e.q.push = () => false;
      const change = () => e.save('flow-snap', { v: 1, owner: 'u2' });
      if (mode === 'late') change();
      gate.reject({ network: true });
      await new Promise(setImmediate);
      if (mode !== 'late') {
        assert.equal(shown, 1);
        change();
        if (mode === 'storage') listener({ key: 'flow-snap' });
        else button.onclick();
        await new Promise(setImmediate);
      }
      assert.equal(shown, 0);
      assert.equal(await job, null);
      assert.equal(calls, 1);
      assert.equal(e.q.list().length, 0);
      assert.match(e.notices.at(-1), /账号.*刷新/);
    }
  }
});

test('study progress respects account changes before marking and on late network failure', async () => {
  for (const mode of ['before', 'late', 'same-tab', 'offline', 'quiz']) {
    const e = fixture();
    let reject;
    e.posts = [];
    e.api = (path, body) => new Promise((_, fail) => { e.posts.push(path); reject = fail; });
    vm.runInContext(`
      const studyOwner = snapOwner(), stepKey = 'steps', done = new Set(), id = 'p';
      const m = {questions:[{}]}, view = {querySelector: () => null};
      ${part('20-study', 'function markStep(s)', 'function go(s)')}
    `, e);
    const switchTab = () => e.localStorage.setItem('flow-snap-epoch', JSON.stringify('switched'));
    if (mode === 'before') switchTab();
    e.markStep(mode === 'quiz' ? 'check' : 'read');
    assert.equal(e.posts.length, ['before', 'quiz'].includes(mode) ? 0 : 1, mode);
    if (mode === 'before') assert.equal(e.load('steps'), null);
    if (mode === 'late') switchTab();
    if (mode === 'same-tab') e.S.user.id = 2;
    if (reject) reject({network:true});
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(e.q.list('u1').length, mode === 'offline' ? 1 : 0, mode);
    assert.equal(e.q.list('u2').length, 0);
  }
});

test('a late home or article response cannot restore a snapshot cleared in another tab', () => {
  for (const replacement of [false, true]) {
    const old = fixture(), current = fixture(old.localStorage);
    old.snapHome();
    current.snapClear();
    current.S.user = { id: 2 };
    if (replacement) current.snapHome();
    old.snapHome();
    old.snapMaterial('a', {id:'a'});
    assert.equal(current.snapGet()?.owner, replacement ? 'u2' : undefined);
    assert.equal(old.snapMaterialGet('a'), null);
    current.snapHome();
    current.snapMaterial('b', {id:'b'});
    assert.equal(current.snapMaterialGet('b').id, 'b');
  }
});

test('zero voice allowance is not daily exhaustion, and shared balance is not usage', () => {
  for (const en of [false, true]) {
    const e = { window: {}, zhEn: (zh, english) => en ? english : zh };
    vm.runInNewContext(part('81-me', 'function voiceUsageStatus(', 'let usageTurn'), e);
    const voice = { enabled: true, remaining: 0, limit: 0, import_limit: 0, import_remaining: 0 };
    const status = patch => e.voiceUsageStatus({ voice: { ...voice, ...patch } });
    assert.match(status({}), en ? /No daily voice allowance/ : /未分配每日朗读额度/);
    assert.match(status({ limit: 100 }), en ? /Personal voice allowance used up/ : /个人朗读额度已用完/);
    assert.match(status({ limit: 100, remaining: 50 }), en ? /No daily import allowance/ : /未分配每日导入朗读额度/);
    assert.match(status({ limit: 100, remaining: 50, import_limit: 20 }), en ? /Import allowance used up/ : /导入朗读额度已用完/);
    assert.match(status({ site_full: true }), en ? /Site voice/ : /全站朗读/);
    const html = e.voiceUsageHTML({ voice: { ...voice, limit: 100, remaining: 5, used: 95,
      import_limit: 50, import_remaining: 5, import_used: 0 } });
    assert.match(html, /5 \/ 50/);
    assert.match(html, en ? /Used today: 95/ : /今日已用 95/);
    assert.match(html, en ? /Imports: 0/ : /其中导入 0/);
    assert.doesNotMatch(e.voiceUsageHTML({ voice }), /undefined|NaN/);
  }
});

test('online during a pending version check retries a late failure once and ignores stale failures', async () => {
  const pending = [];
  let online, updates = 0;
  const env = {
    document: { querySelector: () => ({ src: '/next.js?v=old' }) },
    addEventListener: (name, callback) => { if (name === 'online') online = callback; },
    fetch: () => new Promise((resolve, reject) => pending.push({ resolve, reject })),
    navigator: {}, updateWhenSafe: () => updates++,
  };
  vm.runInNewContext(part('04-home-app', 'const MY_ASSET =', '// Something playing or recording'), env);
  const first = env.checkVersion(true);
  online(); online();
  assert.equal(pending.length, 1);
  pending[0].reject(new Error('disconnected'));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(pending.length, 2);
  pending[1].resolve({ ok: true, json: () => ({ asset: 'new' }) });
  await first;
  online();
  assert.equal(updates, 1);
  assert.equal(pending.length, 2);
  const older = env.checkVersion(true), newer = env.checkVersion(true);
  pending[3].resolve({ ok: true, json: () => ({ asset: 'old' }) });
  await newer;
  pending[2].reject(new Error('disconnected'));
  await older;
  online();
  assert.equal(pending.length, 4);
});

function listenFixture(steps = []) {
  const e = fixture();
  let now = Date.parse('2026-12-13T15:59:59Z');
  e.Date = { now: () => now };
  e.midnight = () => { now += 1000; };
  e.m = { steps, questions: [] };
  e.view = { querySelector: () => null };
  e.sent = [];
  e.settle = () => new Promise(resolve => setImmediate(resolve));
  e.request = async (path, body) => { e.sent.push({path, body: structuredClone(body)}); return { j: {} }; };
  vm.runInContext(`
    ${part('20-study', 'let selbar', 'function hideSelbar')}
    this.openStudy = (id = 'demo') => {
      ${part('20-study', 'const studyOwner = snapOwner(), stepKey', 'const st = { step:')}
      ${part('20-study', 'function markStep(s)', 'function go(s)')}
      return () => markStep('listen');
    };
  `, e);
  return e;
}

test('listening counts once per learning day even with historical server or local ticks', async () => {
  for (const source of ['first', 'server', 'local']) {
    const e = listenFixture(source === 'server' ? ['listen'] : []);
    if (source === 'local') e.save('flow-next-steps-u1:demo', ['listen']);
    const finish = e.openStudy();
    await e.settle();
    assert.equal(e.sent.length, 0);
    finish(); e.openStudy()();
    await e.settle();
    e.openStudy()();
    await e.settle();
    assert.deepEqual(e.sent, [{path:'/api/next/progress', body:{pack:'demo', step:'listen', at: Date.parse('2026-12-13T15:59:59Z') / 1000}}], source);
    e.midnight();
    finish(); finish();
    await e.settle();
    e.openStudy()();
    await e.settle();
    assert.equal(e.sent.length, 2, source);
    e.openStudy('another')();
    await e.settle();
    assert.equal(e.sent.length, 3);
    e.S.user.id = 2;
    finish(); e.openStudy()();
    await e.settle();
    assert.equal(e.sent.length, 4);
  }
});

test('offline listening retries failed storage and syncs one daily receipt for the original owner', async () => {
  const e = listenFixture(['listen']);
  const online = e.request, write = e.q.write;
  e.request = async () => { throw {network:true}; };
  e.q.write = () => false;
  const finish = e.openStudy();
  finish();
  await e.settle();
  e.q.write = write;
  finish(); finish();
  await e.settle();
  e.openStudy()();
  await e.settle();
  assert.equal(e.q.list('u1').length, 1);
  e.request = online;
  assert.equal(await e.q.flush(), 1);
  e.openStudy()();
  await e.settle();
  assert.deepEqual(e.sent, [{path:'/api/next/progress', body:{pack:'demo', step:'listen', at: Date.parse('2026-12-13T15:59:59Z') / 1000}}]);
  e.midnight();
  e.request = async () => { throw {network:true}; };
  finish();
  e.S.user.id = 2;
  await e.settle();
  assert.equal(e.q.list('u1').length + e.q.list('u2').length, 0);
});

test('offline listening keeps the original learning day on next-day replay', async () => {
  const e = listenFixture(['listen']);
  const online = e.request;
  e.request = async () => { throw {network:true}; };
  e.openStudy()();
  await e.settle();
  e.midnight();
  e.request = online;
  assert.equal(await e.q.flush(), 1);
  e.openStudy()();
  await e.settle();
  assert.deepEqual(e.sent.map(x => x.body.at), [Date.parse('2026-12-13T15:59:59Z') / 1000,
    Date.parse('2026-12-13T16:00:00Z') / 1000]);
});
