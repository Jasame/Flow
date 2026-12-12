// node --test tools/test_playback_owner.mjs — real web player logic with a controllable local bridge.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

function part(file, start, end) {
  const s = readFileSync(new URL('../flow/public/src/next/' + file + '.js', import.meta.url), 'utf8');
  const a = s.indexOf(start), b = s.indexOf(end, a);
  assert.ok(a >= 0 && b > a);
  return s.slice(a, b);
}
const flush = () => new Promise(resolve => setImmediate(resolve));
const listen = 'listen:article', read = 'read:article';
function fixture() {
  const handlers = {}, plays = [], kept = [], labels = [];
  const audio = {
    state: async () => null, progress: async () => null, stop: async () => {}, set: async () => {},
    play: async o => { plays.push(o); return { ok: true }; },
  };
  const e = {
    S: { user: { id: 1 } }, audio, handlers, plays, kept, labels, setTimeout, clearTimeout,
    FlowApp: { has: () => true, on: (name, cb) => { handlers[name] = cb; }, audio },
    localStorage: { getItem(k) { return this[k]; }, setItem(k, v) { this[k] = v; }, removeItem(k) { delete this[k]; } },
    TTS: { rate: 1, stop() {} }, NAR: { stop() {} }, CLIP: { stop() {} }, MS: { release() {} },
    SV: { on: () => false, kept: () => ({}), hash: x => x, key: x => x, keep: (...args) => kept.push(args) },
    MINI: { show: s => labels.push(s), update() {}, hide() {}, paused() {}, ai() {} },
    cancelAnimationFrame() {}, MAT: {}, OUTBOX: { key: o => 'outbox:' + o }, OFF: { clear() {} }, draftClearAll() {}, walkForget() {},
  };
  e.window = e;
  vm.runInNewContext([
    part('00-head', 'function localKey', 'function rid('),
    part('01-audio-offline', 'const PROG =', '/* ---------- offline: reviews'),
    part('05-data', 'const DATA =', '// ---- preloading'),
    part('81-me', 'function forgetAccountHere', 'function signOutEverywhere'),
    'Object.assign(this, { PROG, NATIVE, LONG, DATA, snapClear }); DATA.ok();',
  ].join('\n'), e);
  e.start = (key = listen) => {
    e.LONG.start({ key, texts: Array(10).fill('test') }, 0);
    return plays.at(-1).key;
  };
  e.change = id => { e.snapClear(); e.S.user = id ? { id } : null; e.DATA.ok(); };
  return e;
}

test('legacy positions are unowned; every account and guest has separate modes and versions', () => {
  const e = fixture(), keys = [listen, read, listen + ':variant:A2', read + ':variant:B1'];
  e.localStorage['flow-progress'] = JSON.stringify({ [listen]: { i: 9, at: Date.now() } });
  for (const id of [1, 2, 0]) {
    e.change(id);
    keys.forEach((k, i) => { assert.equal(e.PROG.at(k, 12), 0); e.PROG.set(k, i + id + 1); });
  }
  for (const id of [1, 0, 2]) {
    e.change(id);
    keys.forEach((k, i) => assert.equal(e.PROG.at(k, 12), i + id + 1));
  }
});

test('late native progress and watcher paints cannot cross a switch, even A to B to A', async () => {
  const e = fixture();
  for (const next of [2, 1]) {
    let resolve, paints = 0;
    e.audio.progress = () => new Promise(r => { resolve = r; });
    e.NATIVE.follow(read, () => paints++);
    e.change(next);
    e.PROG.set(read, 3);
    resolve({ at: Date.now() + 5000, i: 8 });
    await flush();
    assert.equal(e.PROG.at(read, 10), 3);
    assert.equal(paints, 0);
  }
});

test('events from another owner never adopt a player, end a turn or save generated audio', async () => {
  const e = fixture();
  await flush();
  const key = e.start();
  e.handlers.audio({ key, state: 'playing', i: 4 });
  e.change(2);
  const shown = e.labels.length;
  for (const k of [listen, key]) e.handlers.audio({ key: k, state: 'playing', i: 7, title: 'old title' });
  assert.equal(e.labels.length, shown);
  assert.equal(e.PROG.at(listen, 10), 0);
  const second = e.start();
  assert.notEqual(second, key);
  e.handlers['audio-tick']({ key: second, i: 2 });
  e.handlers['audio-tick']({ key, i: 8 });
  e.handlers['audio-made']({ key, i: 8, url: '/wrong' });
  e.handlers.audio({ key, state: 'idle', why: 'ended' });
  assert.equal(e.LONG.of(listen).i, 2);
  assert.equal(e.kept.length, 0);
  e.handlers.audio({ key: second, state: 'idle', why: 'ended' });
  assert.equal(e.PROG.at(listen, 10), 0);
  e.change(1);
  assert.equal(e.PROG.at(listen, 10), 4);
});

test('same owner can reconcile, resume and clear a newer native position on the same version', async () => {
  const e = fixture(), key = read + ':variant:A2';
  const wire = e.start(key);
  e.LONG.stop();
  e.audio.progress = async k => {
    assert.equal(k, wire);
    return { i: 5, at: Date.now() + 1000 };
  };
  assert.equal(await e.NATIVE.reconcile(key), true);
  assert.equal(e.PROG.at(key, 10), 5);
  assert.equal(e.PROG.at(read, 10), 0);
  e.audio.progress = async () => ({ ended: true, at: Date.now() + 1000 });
  assert.equal(await e.NATIVE.reconcile(key), true);
  assert.equal(e.PROG.at(key, 10), 0);
});

test('stale state and progress promises cannot land after switching away and back', async () => {
  const e = fixture(), key = e.start();
  let returnState, returnProgress;
  e.audio.state = () => new Promise(resolve => { returnState = resolve; });
  e.change(1);
  e.audio.state = async () => null;
  e.audio.progress = () => new Promise(resolve => { returnProgress = resolve; });
  const pending = e.NATIVE.reconcile(listen);
  e.change(2); e.change(1);
  e.PROG.set(listen, 3);
  returnState({ key, state: 'playing', i: 6 });
  returnProgress({ ended: true, at: Date.now() + 5000 });
  assert.equal(await pending, false);
  await flush();
  assert.equal(e.NATIVE.lone, null);
  assert.equal(e.PROG.at(listen, 10), 3);
});

test('deleting the account clears its saved position after stopping playback, retaining other owners', () => {
  const e = fixture();
  e.PROG.set(read, 6);
  e.change(2);
  const key = e.start();
  e.handlers.audio({ key, state: 'playing', i: 5 });
  e.forgetAccountHere();
  assert.equal(e.PROG.at(listen, 10), 0);
  e.change(1);
  assert.equal(e.PROG.at(read, 10), 6);
});

test('without a bridge, expiry, capacity, out-of-range and storage denial stay local', () => {
  const e = fixture();
  e.FlowApp = null;
  e.localStorage[e.PROG.KEY] = JSON.stringify({ [read]: { i: 4, at: Date.now() - 31 * 864e5 } });
  assert.equal(e.PROG.at(read, 10), 0);
  for (let i = 0; i < 101; i++) e.PROG.set('read:' + i, 5);
  assert.equal(Object.keys(e.PROG.all()).length, 100);
  assert.equal(e.PROG.at('read:100', 5), 0);
  e.localStorage.setItem = () => { throw Error('full'); };
  e.PROG.set(listen, 7);
  assert.equal(e.PROG.at(listen, 10), 0);
});

test('a signed-in reload adopts only the matching native player and ignores walk lessons', async () => {
  const e = fixture(), key = e.start();
  e.change(2);
  e.audio.state = async () => ({ key, state: 'paused', i: 5, title: 'test' });
  e.change(1);
  await flush();
  assert.equal(e.NATIVE.lone, listen);
  assert.equal(e.PROG.at(listen, 10), 5);
  e.handlers.audio({ key: 'walk:lesson', i: 9, state: 'playing' });
  assert.equal(e.NATIVE.lone, listen);
  e.change(2);
  await flush();
  assert.equal(e.NATIVE.lone, null);
  assert.equal(e.PROG.at(listen, 10), 0);
});

test('a late stop after a session refresh never saves the previous account into the current one', () => {
  const e = fixture(), key = e.start();
  e.handlers.audio({ key, state: 'playing', i: 4 });
  e.S.user = { id: 2 };
  assert.equal(e.LONG.of(listen), null);
  e.DATA.ok();
  assert.equal(e.LONG.r, null);
  assert.equal(e.PROG.at(listen, 10), 0);
  e.change(1);
  assert.equal(e.PROG.at(listen, 10), 4);
});
