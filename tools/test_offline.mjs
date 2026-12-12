// node --test tools/test_offline.mjs — exercise the shipped offline part with isolated storage.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../flow/public/src/next/06-offline.js', import.meta.url), 'utf8');
function fixture() {
  const items = new Map(), messages = [], notices = [];
  const m = { id: 'a', sentences: ['Hello'], answers: [], audio: { voices: ['v'], version: 3 } };
  const env = {
    m, messages, notices, owner: 'one', snapOwner: () => env.owner, S: {}, MAT: {},
    materialPath: id => id, dataGet: async () => env.m, toast: t => notices.push(t),
    localStorage: { setItem: (k, v) => items.set(k, v), getItem: k => items.get(k) },
    load: k => JSON.parse(items.get(k) || 'null'), addEventListener() {},
    navigator: { serviceWorker: { controller: { postMessage: d => messages.push(d) }, addEventListener() {} } },
  };
  vm.runInNewContext(source + '\nthis.store = OFF;', vm.createContext(env));
  return env;
}

test('failed replacement keeps old copy and never reports success or starts prefetch', async () => {
  const e = fixture();
  e.store.put('a', { id: 'a', old: true });
  for (const write of [() => { throw Error('quota'); }, () => {}]) {
    e.localStorage.setItem = write;
    assert.equal(await e.keepOffline('a'), false);
    assert.equal(e.store.get('a').old, true);
    assert.match(e.notices.at(-1), /保存失败/);
    assert.equal(e.messages.length, 0);
  }
});

test('owner switch during fetch discards response and hides cached copy', async () => {
  const e = fixture();
  e.store.put('a', e.m);
  const result = e.keepOffline('a');
  e.owner = 'two';
  assert.equal(await result, false);
  assert.equal(e.store.get('a'), null);
  assert.deepEqual(e.notices, []);
  assert.deepEqual(e.messages, []);
});

test('audio status requires controller and both current voice files, even for existing materials', async () => {
  const e = fixture(), b = { isConnected: true };
  assert.equal(await e.keepOffline('a'), true);
  assert.deepEqual([...e.messages[0].urls], ['/audio/v/a.json?v=3', '/audio/v/a.mp4?v=3']);
  const cached = new Set(e.messages[0].urls);
  e.caches = { match: async u => cached.has(u) ? { status: 200 } : undefined };
  await e.offAudioStatus('a', b);
  assert.match(b.textContent, /正文和音频已存/);
  cached.delete('/audio/v/a.json?v=3');
  await e.offAudioStatus('a', b);
  assert.match(b.textContent, /音频未齐/);
  e.navigator.serviceWorker.controller = null;
  await e.offAudioStatus('a', b);
  assert.match(b.textContent, /音频未确认/);
});

test('broken worker does not undo text, invalid response cannot replace it', async () => {
  const e = fixture();
  e.navigator.serviceWorker.controller.postMessage = () => { throw Error('detached'); };
  assert.equal(await e.keepOffline('a'), true);
  e.m = {};
  assert.equal(await e.keepOffline('a'), false);
  assert.equal(e.store.get('a').sentences[0], 'Hello');
});
