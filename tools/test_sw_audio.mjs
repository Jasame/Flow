// node --test tools/test_sw_audio.mjs — exercise the actual worker with isolated cache handles.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../flow/public/sw.js', import.meta.url), 'utf8');
const url = new URL('https://flow.invalid/audio/us-f/demo.mp4?v=3');
function worker() {
  const handlers = {}, messages = [];
  let files = new Map(), requests = 0;
  const context = {
    URL, Response,
    self: {
      location: url,
      addEventListener(name, fn) { handlers[name] = fn; },
      clients: { matchAll: async () => [0, 1].map(i => ({ postMessage: m => messages.push([i, m.type, files.has(url.href)]) })) },
    },
    caches: {
      async open(name) {
        assert.equal(name, 'flow-audio-v1');
        const handle = files; // deleting a cache does not retarget existing handles
        return {
          match: async key => handle.get(key)?.clone(),
          put: async (key, response) => handle.set(key, response),
          keys: async () => [...handle.keys()],
        };
      },
    },
    async fetch() {
      requests++;
      files = new Map(); // reclaim the cache between lookup and the network response
      return new Response('abcdefgh');
    },
  };
  vm.runInNewContext(source, context);
  return {
    handlers, messages, context, requests: () => requests,
    read: headers => context.audio(new Request(url, { headers }), url),
  };
}

test('retry writes to the live cache before notifying both pages', async () => {
  const w = worker();
  let response, done;
  w.handlers.fetch({
    request: new Request(url, { headers: { 'X-Flow-Offline': 'retry' } }),
    respondWith(p) { response = p; }, waitUntil(p) { done = p; },
  });
  assert.equal(await (await response).text(), 'abcdefgh');
  await done;
  assert.deepEqual(w.messages, [[0, 'offline-prefetched', true], [1, 'offline-prefetched', true]]);
  w.context.fetch = async () => { throw Error('offline'); };
  assert.equal(await (await w.read({ Range: 'bytes=-3' })).text(), 'fgh');
  assert.equal(w.requests(), 1);
});

test('prefetch also survives reclamation before the response', async () => {
  const w = worker();
  let done;
  w.handlers.message({ data: { type: 'prefetch', urls: [url.href] }, waitUntil(p) { done = p; } });
  await done;
  w.context.fetch = async () => { throw Error('offline'); };
  assert.equal((await w.read()).status, 200);
});

test('single byte ranges are exact and unsupported ranges never produce a misleading 206', async () => {
  const w = worker();
  for (const [Range, status, contentRange, body] of [
    ['bytes=0-0', 206, 'bytes 0-0/8', 'a'],
    ['bytes=6-', 206, 'bytes 6-7/8', 'gh'],
    ['bytes=6-99', 206, 'bytes 6-7/8', 'gh'],
    ['bytes=-3', 206, 'bytes 5-7/8', 'fgh'],
    ['Bytes=2-3', 206, 'bytes 2-3/8', 'cd'],
    ['bytes=8-', 416, 'bytes */8', ''],
    ['bytes=-0', 416, 'bytes */8', ''],
    ['bytes=0-1,4-5', 200, null, 'abcdefgh'],
    ['bytes=-', 200, null, 'abcdefgh'],
    ['unknown=2-4', 200, null, 'abcdefgh'],
  ]) {
    const r = await w.read({ Range });
    assert.equal(r.status, status, Range);
    assert.equal(r.headers.get('Content-Range'), contentRange, Range);
    assert.equal(await r.text(), body, Range);
  }
});

test('prefetch, retry and range share one download even when the cache is reclaimed', async () => {
  const w = worker();
  let done;
  w.handlers.message({ data: { type: 'prefetch', urls: [url.href] }, waitUntil(p) { done = p; } });
  const [, retry, range] = await Promise.all([done, w.read({ 'X-Flow-Offline': 'retry' }), w.read({ Range: 'bytes=2-5' })]);
  assert.equal(await retry.text(), 'abcdefgh');
  assert.equal(await range.text(), 'cdef');
  assert.equal(w.requests(), 1);
  w.context.fetch = async () => { throw Error('offline'); };
  assert.equal(await (await w.read()).text(), 'abcdefgh');
});

async function prefetch(w, urls) {
  let done;
  w.handlers.message({
    data: { type: 'prefetch', urls, notifyOffline: true },
    source: { postMessage: m => w.messages.push(m.type) },
    waitUntil(p) { done = p; },
  });
  await done;
}

test('private lessons never enter the generic audio prefetch queue, including mixed batches', async () => {
  const w = worker();
  const lesson = new URL('/audio/listen/course.mp4?v=1', url);
  await prefetch(w, [lesson.href, lesson.pathname]);
  assert.equal(w.requests(), 0);
  assert.deepEqual(w.messages, []);
  await prefetch(w, [lesson.href, url.href]);
  assert.equal(w.requests(), 1);
  assert.deepEqual(w.messages, ['offline-prefetched']);
  const cache = await w.context.caches.open('flow-audio-v1');
  assert.equal(await cache.match(lesson.href), undefined);
  assert.equal((await cache.match(url.href)).status, 200);
});

test('failed cache opens settle prefetch without announcing offline availability', async () => {
  for (const stage of ['initial', 'write']) {
    const w = worker(), open = w.context.caches.open;
    w.context.caches.open = async name => {
      if (stage === 'initial' || w.requests() > 0) throw Error('cache unavailable');
      return open(name);
    };
    await prefetch(w, [url.href]);
    assert.deepEqual(w.messages, []);
    assert.equal(w.requests(), stage === 'initial' ? 0 : 1);
  }
});

test('retry can play online when storage fails without advertising a cache hit', async () => {
  const w = worker();
  w.context.caches.open = async () => { throw Error('cache unavailable'); };
  let response, done;
  w.handlers.fetch({
    request: new Request(url, { headers: { 'X-Flow-Offline': 'retry' } }),
    respondWith(p) { response = p; }, waitUntil(p) { done = p; },
  });
  assert.equal(await (await response).text(), 'abcdefgh');
  await done;
  assert.deepEqual(w.messages, []);
});
