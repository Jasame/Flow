// node --test tools/test_private_voice.mjs — exercise the voice URL cache without fetching audio.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const privateUrl = '/audio/own/us-f/a.mp3';
const publicUrl = '/audio/tts/us-f/p.mp3';
const firstImport = { pack: 'imp-one' };
const secondImport = { pack: 'imp-two' };
const publicBook = { pack: 'book' };

function part(file, start, end) {
  const path = new URL('../flow/public/src/next/' + file + '.js', import.meta.url);
  const source = readFileSync(path, 'utf8');
  const from = source.indexOf(start);
  const to = source.indexOf(end, from);
  assert.ok(from >= 0 && to > from, file + ': expected ' + start + ' before ' + end);
  return source.slice(from, to);
}

const source = [
  part('00-head', 'function localKey', 'function rid('),
  part('01-audio-offline', 'const SV =', 'function wordSpans('),
  part('05-data', 'const DATA =', '// ---- preloading'),
  'Object.assign(this, { SV, DATA, snapClear }); DATA.ok();',
].join('\n');

// Let requests pass DATA.ready independently of the delayed localStorage writes.
const tick = () => new Promise(resolve => setImmediate(resolve));

function fixture() {
  const storage = new Map();
  const timers = new Set();
  const calls = [];
  const env = {
    S: { user: { id: 1 }, voice: 'us-f', home: { session: { tts: true } } },
    navigator: { onLine: true },
    MAT: {}, OUTBOX: {}, OFF: { clear() {} }, draftClearAll() {}, walkForget() {},
    localStorage: {
      getItem: key => storage.get(key) ?? null,
      removeItem: key => storage.delete(key),
      setItem: (key, value) => storage.set(key, value),
    },
    setTimeout(callback) {
      timers.add(callback);
      return callback;
    },
    clearTimeout: callback => timers.delete(callback),
    request(url, data) {
      return new Promise((resolve, reject) => {
        calls.push({
          url, data, reject,
          reply: address => resolve({ j: { url: address, urls: [address] } }),
        });
      });
    },
  };
  vm.runInNewContext(source, env);
  return {
    voice: env.SV, data: env.DATA, navigator: env.navigator, storage, calls,
    saved: () => storage.get('flow-sv-urls') || '',
    switchTo(id) {
      env.snapClear();
      env.S.user = { id };
    },
    flushWrites() {
      for (const callback of timers) callback();
      timers.clear();
    },
  };
}

test('switching accounts drops private URLs and pending writes but retains public book hits', async () => {
  const { voice, calls, switchTo, flushWrites, saved } = fixture();
  const own = voice.url('A', firstImport);
  const book = voice.url('P', publicBook);
  await tick();
  calls[0].reply(privateUrl);
  calls[1].reply(publicUrl);
  await Promise.all([own, book]);
  flushWrites();
  assert.ok(saved().includes(privateUrl));

  const batch = voice.have(['B'], firstImport);
  await tick();
  calls[2].reply(privateUrl);
  await batch;
  switchTo(2);
  flushWrites();

  assert.equal(voice.urls.has(voice.key('A', firstImport)), false);
  assert.equal(voice.urls.has(voice.key('B', firstImport)), false);
  assert.ok(!saved().includes(privateUrl));
  assert.ok(saved().includes(publicUrl));
  assert.equal(voice.url('P', publicBook), book);
});

test('identical text in another account’s import triggers a fresh request', async () => {
  const { voice, calls, switchTo } = fixture();
  const first = voice.url('Same', firstImport);
  await tick();
  calls[0].reply(privateUrl);
  await first;

  switchTo(2);
  const second = voice.url('Same', secondImport);
  await tick();
  assert.equal(calls.length, 2);
  calls[1].reply(privateUrl);
  await second;
});

test('late private single and batch replies cannot repopulate either cache after a switch', async () => {
  const { voice, calls, switchTo, flushWrites, saved } = fixture();
  const single = voice.url('A', firstImport);
  const batch = voice.have(['B'], firstImport);
  await tick();
  switchTo(2);
  calls[0].reply(privateUrl);
  calls[1].reply(privateUrl);
  const [singleResult, batchResult] = await Promise.allSettled([single, batch]);
  flushWrites();

  assert.equal(singleResult.status, 'rejected');
  assert.equal(batchResult.value, 0);
  assert.ok(!saved().includes(privateUrl));
  assert.equal(voice.urls.size, 0);
});

test('switching away and back protects the new promise from an old network failure', async () => {
  const { voice, calls, switchTo } = fixture();
  const old = voice.url('A', firstImport);
  await tick();
  switchTo(2);
  switchTo(1);
  const current = voice.url('A', firstImport);
  await tick();
  assert.equal(calls.length, 2);

  calls[0].reject({ network: true });
  await Promise.allSettled([old]);
  assert.equal(voice.urls.get(voice.key('A', firstImport)), current);
  calls[1].reply(privateUrl);
  assert.equal(await current, privateUrl);
});

test('offline fallback after a switch can use only public entries from disk', async () => {
  const { voice, storage, navigator, switchTo, saved } = fixture();
  storage.set(voice.KEY, JSON.stringify({
    [voice.hash(voice.key('A', firstImport))]: [privateUrl, Date.now()],
    [voice.hash(voice.key('P'))]: [publicUrl, Date.now()],
  }));
  switchTo(2);
  navigator.onLine = false;

  assert.ok(!saved().includes(privateUrl));
  await assert.rejects(voice.url('A', firstImport));
  assert.equal(await voice.url('P'), publicUrl);
});

test('switching before DATA.ready prevents private single and batch requests from starting', async () => {
  const { voice, data, switchTo, calls } = fixture();
  let ready;
  data.ready = new Promise(resolve => { ready = resolve; });
  const single = voice.url('A', firstImport);
  const batch = voice.have(['B'], firstImport);
  switchTo(2);
  ready();
  await tick();

  assert.equal(calls.length, 0);
  await assert.rejects(single);
  assert.equal(await batch, 0);
});

test('a pending public sentence survives a switch while an absolute private native URL is removed', async () => {
  const { voice, calls, flushWrites, switchTo, saved } = fixture();
  const pending = voice.url('Public');
  await tick();
  voice.keep(voice.key('Native', firstImport), 'https://flow.invalid' + privateUrl);
  switchTo(2);

  assert.equal(voice.url('Public'), pending);
  calls[0].reply(publicUrl);
  assert.equal(await pending, publicUrl);
  flushWrites();
  assert.ok(!saved().includes(privateUrl));
  assert.ok(saved().includes(publicUrl));
});

test('switching away and back protects the new promise and disk entry from a late success', async () => {
  const { voice, calls, flushWrites, switchTo, saved } = fixture();
  const old = voice.url('A', firstImport);
  await tick();
  switchTo(2);
  switchTo(1);
  const current = voice.url('A', firstImport);
  await tick();
  assert.equal(calls.length, 2);

  calls[1].reply(privateUrl + '?new');
  await current;
  calls[0].reply(privateUrl + '?old');
  await assert.rejects(old);
  flushWrites();
  assert.equal(voice.url('A', firstImport), current);
  assert.ok(!saved().includes('?old'));
  assert.ok(saved().includes('?new'));
});
