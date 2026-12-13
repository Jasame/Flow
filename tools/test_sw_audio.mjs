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
      return new Response('abcdftyp');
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
  assert.equal(await (await response).text(), 'abcdftyp');
  await done;
  assert.deepEqual(w.messages, [[0, 'offline-prefetched', true], [1, 'offline-prefetched', true]]);
  w.context.fetch = async () => { throw Error('offline'); };
  assert.equal(await (await w.read({ Range: 'bytes=-3' })).text(), 'typ');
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
    ['bytes=6-', 206, 'bytes 6-7/8', 'yp'],
    ['bytes=6-99', 206, 'bytes 6-7/8', 'yp'],
    ['bytes=-3', 206, 'bytes 5-7/8', 'typ'],
    ['Bytes=2-3', 206, 'bytes 2-3/8', 'cd'],
    ['bytes=8-', 416, 'bytes */8', ''],
    ['bytes=-0', 416, 'bytes */8', ''],
    ['bytes=0-1,4-5', 200, null, 'abcdftyp'],
    ['bytes=-', 200, null, 'abcdftyp'],
    ['unknown=2-4', 200, null, 'abcdftyp'],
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
  assert.equal(await retry.text(), 'abcdftyp');
  assert.equal(await range.text(), 'cdft');
  assert.equal(w.requests(), 1);
  w.context.fetch = async () => { throw Error('offline'); };
  assert.equal(await (await w.read()).text(), 'abcdftyp');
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
  assert.equal(await (await response).text(), 'abcdftyp');
  await done;
  assert.deepEqual(w.messages, []);
});

test('200 errors, empty bodies and malformed timing never become offline narration', async () => {
  for (const [ext, type, body] of [
    ['mp4', 'text/html', '<html>login</html>'], ['mp4', 'audio/mp4', ''], ['mp4', 'audio/mp4', '<html>oops</html>'],
    ['json', 'text/html', '<html>error</html>'], ['json', 'application/json', ''], ['json', 'application/json', '{"sentences":[]}'],
  ]) {
    const w = worker(), href = url.href.replace('.mp4', '.' + ext);
    w.context.fetch = async () => new Response(body, { headers: { 'Content-Type': type } });
    await prefetch(w, [href]);
    assert.deepEqual(w.messages, []);
    const cache = await w.context.caches.open('flow-audio-v1');
    assert.equal(await cache.match(href), undefined);
    assert.equal((await w.context.audio(new Request(href), new URL(href))).status, 502);
  }
});

test('a corrupt cached timeline is replaced once, then works without network', async () => {
  const w = worker(), href = url.href.replace('.mp4', '.json');
  const cache = await w.context.caches.open('flow-audio-v1');
  await cache.put(href, new Response('{"error":"bad"}'));
  let calls = 0;
  const timing = '{"sentences":[{"s":0,"e":1}]}';
  w.context.fetch = async () => { calls++; return new Response(timing); };
  await prefetch(w, [href]);
  assert.equal(await (await cache.match(href)).text(), timing);
  assert.equal((await w.context.audio(new Request(href), new URL(href))).status, 200);
  assert.equal(calls, 1);
});

test('page and worker inspect a split MP4 header without consuming the remaining audio', async () => {
  const w = worker();
  const page = readFileSync(new URL('../flow/public/src/next/06-offline.js', import.meta.url), 'utf8');
  const start = page.indexOf('async function validRecordingPart(');
  const pageCheck = page.slice(start, page.indexOf('  async function offMissing(', start)).trim();
  assert.equal(pageCheck.replace(/^  /gm, ''), w.context.validRecordingPart.toString());
  let reads = 0, cancelled = false;
  const chunks = [Uint8Array.of(0, 0, 0, 28, 102), Uint8Array.of(116, 121, 112)];
  const response = {
    status: 200, headers: new Headers(),
    body: { getReader: () => ({
      read: async () => ({ value: chunks[reads++], done: reads > 2 }),
      cancel: async () => { cancelled = true; },
    }) },
  };
  assert.equal(await w.context.validRecordingPart(url.href, response), true);
  assert.equal(reads, 2);
  assert.equal(cancelled, true);
});

test('activation removes only legacy private audio from the shared cache', async () => {
  const w = worker(), removed = [];
  const files = [url, new URL('/audio/own/us-f/sentence.mp3', url), new URL('/audio/listen/demo.m4a', url)];
  w.context.caches = {
    keys: async () => ['flow-audio-v1', 'flow-own-v1', 'flow-own-v2-u1', 'flow-lesson-v1'],
    delete: async name => removed.push(name),
    open: async name => {
      assert.equal(name, 'flow-audio-v1');
      return { keys: async () => files.map(u => new Request(u)), delete: async r => removed.push(r.url) };
    },
  };
  w.context.self.clients.claim = async () => {};
  let done;
  w.handlers.activate({ waitUntil(p) { done = p; } });
  await done;
  assert.deepEqual(removed, ['flow-own-v1', ...files.slice(1).map(u => u.href)]);
});

test('private imports skip generic prefetch and keep offline ranges until the account changes', async () => {
  const w = worker(), own = new URL('/audio/own/us-f/one.mp3', url);
  await prefetch(w, [own.href, url.href]);
  assert.equal(w.requests(), 1);
  assert.deepEqual(w.messages, ['offline-prefetched']);
  let owner = 'u1', requests = 0;
  const partitions = new Map();
  w.context.privateOwner = async () => owner;
  w.context.caches.open = async name => {
    assert.equal(name, 'flow-own-v2-' + owner);
    if (!partitions.has(name)) partitions.set(name, new Map());
    const files = partitions.get(name);
    return {
      match: async k => files.get(k)?.clone(), keys: async () => [...files.keys()],
      put: async (k, v) => files.set(k, v),
    };
  };
  w.context.fetch = async (href, opts) => {
    requests++;
    assert.equal(href, own.href);
    assert.equal(opts.cache, 'no-store');
    return new Response('sample', { headers: { 'Content-Type': 'audio/mpeg' } });
  };
  assert.equal(await (await w.context.audio(new Request(own), own)).text(), 'sample');
  w.context.fetch = async () => { throw Error('offline'); };
  const partial = await w.context.audio(new Request(own, { headers: { Range: 'bytes=1-3' } }), own);
  assert.equal(partial.status, 206);
  assert.equal(partial.headers.get('Content-Type'), 'audio/mpeg');
  assert.equal(await partial.text(), 'amp');
  assert.equal(requests, 1);
  owner = 'u2';  // even if A's cache deletion failed, B must not hit it
  assert.equal((await w.context.audio(new Request(own), own)).status, 504);
});

test('unknown clients bypass all private caches and use no-store, even for Range', async () => {
  const w = worker(), own = new URL('/audio/own/us-f/one.mp3', url);
  let opens = 0, calls = 0;
  w.context.caches.open = async () => { opens++; throw Error('unexpected cache lookup'); };
  w.context.fetch = async (href, opts) => {
    calls++;
    assert.equal(opts.cache, 'no-store');
    return new Response('BBB', { headers: { 'Content-Type': 'audio/mpeg' } });
  };
  const response = await w.context.audio(new Request(own, { headers: { Range: 'bytes=0-2' } }), own);
  assert.equal(response.status, 206);
  assert.equal(await response.text(), 'BBB');
  assert.deepEqual([opens, calls], [0, 1]);
});

test('a changed owner cannot use a stale hit or publish a late private download', async () => {
  for (const hit of [true, false]) {
    const w = worker(), own = new URL('/audio/own/us-f/one.mp3', url);
    let writes = 0, checks = 0;
    w.context.privateOwner = async id => {
      assert.equal(id, 'reader');
      return ++checks === 1 ? 'u1' : 'u2';
    };
    w.context.caches.open = async () => ({
      match: async () => hit ? new Response('AAA') : undefined,
      put: async () => { writes++; },
    });
    w.context.fetch = async () => new Response('AAA');
    let answer;
    w.handlers.fetch({ clientId: 'reader', request: new Request(own), respondWith(p) { answer = p; } });
    assert.equal((await answer).status, 409);
    assert.equal(writes, 0);
  }
});
