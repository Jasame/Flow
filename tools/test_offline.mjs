// node --test tools/test_offline.mjs — exercise the shipped offline part with isolated storage.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../flow/public/src/next/06-offline.js', import.meta.url), 'utf8');
function validFile(url) {
  return new Response(url.includes('.json?') ? '{"sentences":[{"s":0,"e":1}]}' : '\x00\x00\x00\x10ftypM4A     ');
}
function fixture() {
  const items = new Map(), messages = [], notices = [];
  const m = { id: 'a', sentences: ['Hello'], answers: [], audio: { voices: ['v'], version: 3 } };
  const env = {
    m, messages, notices, owner: 'one', snapOwner: () => env.owner, S: {}, MAT: {},
    materialPath: id => id, dataGet: async () => env.m, toast: t => notices.push(t),
    localStorage: { setItem: (k, v) => items.set(k, v), getItem: k => items.get(k) },
    load: k => JSON.parse(items.get(k) || 'null'), events: {}, addEventListener(name, fn) { env.events[name] = fn; },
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
  e.caches = { match: async u => cached.has(u) ? validFile(u) : undefined };
  await e.offAudioStatus('a', b);
  assert.match(b.textContent, /正文和音频已存（原文常速）/);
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

function retryFixture() {
  const e = fixture(), chip = { isConnected: true }, cache = new Set(), requests = [];
  e.store.put('a', e.m);
  e.AbortController = AbortController;
  e.document = { getElementById: () => chip };
  chip.refreshOffline = key => e.offAudioStatus('a', chip, key);
  e.caches = { match: async u => cache.has(u) ? validFile(u) : undefined };
  e.fetch = async url => { requests.push(url); cache.add(url); };
  return { e, chip, cache, requests };
}

test('retries only missing original files, deduplicates and waits for cache confirmation', async () => {
  const { e, chip, cache, requests } = retryFixture();
  const urls = [...e.offAudioUrls('a', e.m)];
  cache.add(urls[0]);
  await chip.refreshOffline();
  const fetch = e.fetch;
  e.fetch = async u => { requests.push(u); return { status: 200 }; };
  await Promise.all([e.retryOffAudio('a', chip), e.retryOffAudio('a', chip)]);
  await chip.refreshOffline();
  assert.deepEqual(requests, [urls[1]]);
  assert.match(chip.textContent, /下载失败/);
  e.fetch = fetch;
  await e.retryOffAudio('a', chip);
  await chip.refreshOffline();
  assert.deepEqual(requests, [urls[1], urls[1]]);
  assert.match(chip.textContent, /已存（原文常速）/);
  assert.deepEqual(e.store.get('a').answers, []);
});

test('offline, unavailable storage and stale versions never start a download', async () => {
  const { e, chip, requests } = retryFixture();
  e.navigator.onLine = false;
  await chip.refreshOffline();
  await e.retryOffAudio('a', chip);
  assert.match(chip.textContent, /联网后重试/);
  e.navigator.onLine = true;
  const job = e.retryOffAudio('a', chip);
  e.m.audio.version++;
  e.store.put('a', e.m);
  await job;
  await chip.refreshOffline();
  assert.match(chip.textContent, /音频未齐/);
  e.caches.match = async () => { throw Error('denied'); };
  await chip.refreshOffline();
  assert.match(chip.textContent, /未确认/);
  assert.deepEqual(requests, []);
});

test('a delayed miss from an earlier voice cannot replace the current result', async () => {
  const { e, chip } = retryFixture();
  e.m.audio.voices.push('alt');
  e.store.put('a', e.m);
  let finish;
  const pending = new Promise(resolve => { finish = resolve; });
  e.caches.match = u => u.includes('/alt/') ? validFile(u) : pending;
  const earlier = chip.refreshOffline();
  e.S.voice = 'alt';
  await chip.refreshOffline();
  finish();
  await earlier;
  assert.match(chip.textContent, /已存（原文常速）/);
});

test('switching steps during a retry continues on the replacement header for this article', async () => {
  const { e, chip, requests } = retryFixture();
  await chip.refreshOffline();
  const job = e.retryOffAudio('a', chip);
  chip.isConnected = false;
  const next = { isConnected: true, refreshOffline: key => e.offAudioStatus('a', next, key) };
  e.document.getElementById = () => next;
  await next.refreshOffline();
  await job;
  assert.deepEqual(requests.sort(), [...e.offAudioUrls('a', e.m)].sort());
  assert.match(next.textContent, /已存（原文常速）/);
});

test('foreground check only verifies, retry replaces the single invalid part', async () => {
  for (const bad of [0, 1]) {
    const { e, chip, cache, requests } = retryFixture();
    const urls = [...e.offAudioUrls('a', e.m)];
    urls.forEach(u => cache.add(u));
    await chip.refreshOffline();
    assert.match(chip.textContent, /正文和音频已存/);
    cache.delete(urls[bad]);
    e.caches.match = async u => cache.has(u) ? validFile(u) : new Response(bad ? '' : '<html>oops</html>');
    await e.events.focus();
    assert.match(chip.textContent, /音频未齐/);
    assert.deepEqual(requests, []);
    await e.retryOffAudio('a', chip);
    assert.deepEqual(requests, [urls[bad]]);
    assert.match(chip.textContent, /正文和音频已存/);
  }
});
