import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../flow/public/src/next/01-audio-offline.js', import.meta.url), 'utf8');
const part = source.slice(source.indexOf('function mediaAlt('), source.indexOf('function mediaSrc('));
const path = '/audio/us-f/demo.json?v=1';
const other = 'https://media.invalid/audio/us-f/demo.json?v=2';
const tick = () => new Promise(resolve => setImmediate(resolve));
const good = { ok: true, json: async () => 'ok' };
function fixture(reply, online = true) {
  const timers = new Map(), calls = [];
  const env = {
    S: { home: { session: { media: { base: 'https://media.invalid/audio', version: 2 } } } },
    navigator: { onLine: online }, AbortController,
    fetch(url, { signal } = {}) { calls.push({ url, signal }); return Promise.resolve(reply(url)); },
    setTimeout(fn, ms) { timers.set(fn, ms); return fn; },
    clearTimeout(fn) { timers.delete(fn); },
  };
  vm.runInNewContext(part, env);
  return { calls, timers, network: env.navigator, load: env.mediaJSON, async expire() {
    await tick();
    assert.equal(timers.size, 1);
    const [[fn, ms]] = timers;
    assert.ok(ms > 0 && ms <= 8000);
    fn();
    await tick();
  } };
}

for (const stage of ['headers', 'body']) {
  test('a stalled timing ' + stage + ' switches once and ignores late data', async () => {
    let finish;
    const pending = new Promise(resolve => { finish = resolve; });
    const f = fixture(url => url === other ? good :
      stage === 'headers' ? pending : { ok: true, json: () => pending });
    const result = f.load(path);
    await f.expire();
    assert.equal(await result, 'ok');
    assert.ok(f.calls[0].signal.aborted);
    finish(stage === 'headers' ? good : 'stale');
    await tick();
    assert.deepEqual(f.calls.map(c => c.url), [path, other]);
    assert.equal(f.timers.size, 0);
  });
}

test('offline and private timing never goes to the alternate host', async () => {
  for (const url of [path, '/audio/own/demo.json', '/audio/tts/demo.json']) {
    const f = fixture(() => new Promise(() => {}), url !== path);
    const failure = assert.rejects(f.load(url), /no audio timing/);
    await f.expire();
    await failure;
    assert.deepEqual(f.calls.map(c => c.url), [url]);
    assert.equal(f.timers.size, 0);
  }
});

test('the backup is bounded too and a healthy response leaves no timer', async () => {
  const f = fixture(url => url === path ? { ok: false } : new Promise(() => {}));
  const failure = assert.rejects(f.load(path), /no audio timing/);
  await f.expire();
  await failure;
  assert.deepEqual(f.calls.map(c => c.url), [path, other]);
  assert.equal(f.timers.size, 0);
  const h = fixture(() => good);
  assert.equal(await h.load(path), 'ok');
  assert.equal(h.timers.size, 0);
  assert.equal(h.calls.length, 1);
});

test('disconnect during the first request suppresses network failover', async () => {
  const f = fixture(() => new Promise(() => {}));
  const failure = assert.rejects(f.load(path), /no audio timing/);
  f.network.onLine = false;
  await f.expire();
  await failure;
  assert.deepEqual(f.calls.map(c => c.url), [path]);
});
