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
function fixture() {
  const e = {
    S: { user: { id: 1 } }, navigator: { onLine: true }, notices: [], zhEn: s => s, MAT: {},
    toast: s => e.notices.push(s), refreshHome: async () => {}, request: async () => ({ j: { ok: true } }),
    OFF: { clear() {} }, draftClearAll() {}, walkForget() {}, closeSheet() {}, accountChanged() {}, route() {},
    localStorage: {
      getItem(k) { return this[k]; }, setItem(k, v) { this[k] = v; }, removeItem(k) { delete this[k]; },
    },
  };
  vm.runInNewContext([
    part('00-head', 'function localKey', 'function rid('),
    part('00-head', 'async function api(', 'const ICON ='),
    part('01-audio-offline', 'const OUTBOX =', '// sent when the phone'),
    part('05-data', 'const DATA =', '// ---- preloading'),
    part('81-me', 'async function logoutHere', 'function signOutEverywhere'),
    'DATA.ok(); this.q = OUTBOX;',
  ].join('\n'), e);
  return e;
}
const entry = () => ({ path: '/api/next/review', body: { id: 1, rating: 'good', operation_id: 'stable' } });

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
  e.request = async () => { throw { status: 410 }; };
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

test('only a matching snapshot can migrate an old queue, and review data cannot cross accounts', async () => {
  const e = fixture();
  e.save('flow-next-outbox', [entry()]);
  e.q.migrate(null);
  const snap = { owner: 'u1', home: { session: { user: { id: 1 } } } };
  e.q.migrate(snap);
  assert.equal(e.q.list().length, 0);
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
