/* Flow service worker.
   - The app shell (page, script, styles, icons) opens from the cache at once, without waiting on the network
     (from mainland China a page request to the server takes about two seconds). The page is fetched again in the
     background for next time; a new release arrives with a new service worker (the asset version is in this
     file), so a phone runs it from the next time the app is opened.
   - Audio (/audio/…) is fetched whole once and kept, then any byte range is served from the cache, so
     word pronunciations and example sentences play instantly on a weak connection and work offline.
   - Word pictures and animations (/img/words/…, /img/words-anim/… with ?v=, the drawing's version) are kept once
     fetched, the latest 400: a picture seen before opens from the phone (the URL changes when the drawing does).
   - API calls always go to the network; the page keeps its own small offline queue for reviews. */
'use strict';
const SHELL = 'flow-shell-__ASSET__-__ENGLISH_UI__';  // filled in by the server: changes whenever next.js or next.css does
const AUDIO = 'flow-audio-v1';
const OWN = 'flow-own-v2-';  // private import narration, detached by OFF.clear on account changes
const LESSON = 'flow-lesson-v1';  // 随身听's lesson, kept by the page itself (27-walk.js)
const SHELL_FILES = ['/', '/next.css?v=__ASSET__', '/next.js?v=__ASSET__', '/manifest.webmanifest', '/icon-192.png', '/apple-touch-icon.png'];
const AUDIO_MAX = 160;
const WORDIMG = 'flow-wordimg-v1';
const WORDIMG_MAX = 400;

self.addEventListener('install', e => {
  // The page is asked of the server itself ('no-cache'): the browser may keep a copy of it to open at once
  // (stale-while-revalidate, app.py), and a new release must not install that old copy. The versioned files may come
  // from the browser's cache: they never change under their ?v=.
  const files = SHELL_FILES.map(u => (u === '/' ? new Request(u, { cache: 'no-cache' }) : u));
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(files)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== SHELL && k !== AUDIO && !k.startsWith(OWN) && k !== LESSON && k !== WORDIMG).map(k => caches.delete(k))))
    .then(() => caches.open(AUDIO))
    // Earlier workers cached private files here. Their original owner is unknown.
    .then(c => c.keys().then(list => Promise.all(list.filter(r => privateAudio(new URL(r.url))).map(r => c.delete(r)))))
    .then(() => self.clients.claim()));
});

// Neither private lessons nor imports belong in the shared cache or generic prefetch queue.
function privateAudio(url) {
  return url.pathname.startsWith('/audio/listen/') || url.pathname.startsWith('/audio/own/');
}
function sharedAudio(url) {
  return url.origin === self.location.origin && url.pathname.startsWith('/audio/') && !privateAudio(url);
}

// Ask the requesting page, not another open tab. An old page can be claimed by this worker
// without having the matching sign-out cleanup. No reply means network only, never a cache hit.
async function privateOwner(clientId) {
  if (!clientId) return null;
  try {
    const page = await self.clients.get(clientId);
    if (!page) return null;
    return await new Promise(resolve => {
      const channel = new MessageChannel();
      const finish = value => {
        clearTimeout(timer);
        channel.port1.close();
        resolve(typeof value === 'string' && /^u[1-9][0-9]*$/.test(value) ? value : null);
      };
      const timer = setTimeout(() => finish(null), 500);
      channel.port1.onmessage = e => finish(e.data);
      try { page.postMessage({ type: 'import-audio-owner' }, [channel.port2]); }
      catch (err) { finish(null); }
    });
  } catch (err) { return null; }
}

async function audioStored(urls) {
  if (!urls.length) return false;
  const cache = await caches.open(AUDIO);
  const hits = await Promise.all(urls.map(href => cache.match(href)));
  return hits.every(hit => hit && hit.status === 200);
}

self.addEventListener('fetch', e => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return;
  if (url.pathname.startsWith('/audio/own/')) { e.respondWith(audio(req, url, e.clientId)); return; }
  if (sharedAudio(url)) {
    const response = audio(req, url);
    e.respondWith(response);
    // Switching languages reloads the page. Notify the replacement client, without sending article data.
    if (req.headers.get('X-Flow-Offline') === 'retry') {
      e.waitUntil(response.then(async r => {
        if (r.status !== 200 || !(await audioStored([url.href]))) return;
        const pages = await self.clients.matchAll({ type: 'window' });
        for (const page of pages) page.postMessage({ type: 'offline-prefetched' });
      }).catch(() => {}));
    }
    return;
  }
  if (/^\/img\/words(-anim)?\//.test(url.pathname) && url.searchParams.get('v')) { e.respondWith(wordImg(req)); return; }
  if (req.mode === 'navigate') {
    if (url.pathname !== '/' || url.search) return;  // old links with a query string and other pages stay network-only
    let saved;
    const net = fetch(req.url, { cache: 'no-cache', credentials: 'same-origin' }).then(r => {  // past the browser's copy of the page
      if (r.ok) { const copy = r.clone(); saved = caches.open(SHELL).then(c => c.put('/', copy)); }  // cloned before the page reads it
      return r;
    });
    e.waitUntil(net.then(() => saved).catch(() => {}));
    e.respondWith(caches.open(SHELL).then(c => c.match('/')).then(hit => hit || net).catch(() => net));
    return;
  }
  if (/^\/(next\.(js|css)|manifest\.webmanifest|icon-\d+\.png|apple-touch-icon\.png)$/.test(url.pathname)) {
    e.respondWith(caches.match(req).then(hit => hit || fetch(req).then(r => {
      if (r.ok) { const copy = r.clone(); caches.open(SHELL).then(c => c.put(req, copy)); }
      return r;
    })));
  }
});

self.addEventListener('message', e => {
  if (e.data && e.data.type === 'prefetch' && Array.isArray(e.data.urls)) {
    e.waitUntil((async () => {
      const requested = e.data.urls.slice(0, 40).map(u => new URL(u, self.location.origin)).filter(sharedAudio);
      if (!requested.length) return;
      let cache = await caches.open(AUDIO), complete = true;
      for (const url of requested) {
        if (isNarration(url)) {
          const full = await narrationFile(url);
          if (full.status === 504) return;
          if (full.status !== 200) complete = false;
          continue;
        }
        if (await cache.match(url.href)) continue;
        try {
          const r = await fetch(url.href);
          if (r.status === 200) cache = await storeAudio(url.href, r);
        } catch (err) { return; }
      }
      await trim(cache);
      if (complete && e.data.notifyOffline && e.source && await audioStored(requested.map(url => url.href))) {
        e.source.postMessage({ type: 'offline-prefetched' });
      }
    })().catch(() => { /* Cache Storage can be blocked or reclaimed during a prefetch. */ }));
  }
});

// A player Range, a full preload and an offline retry can all miss at once. Share only
// public narration files, including their exact version. Each reader gets its own body.
const narrationLoads = new Map();
function isNarration(url) {
  return /^\/audio\/(?:s0(?:60|75)\/)?(?:us|uk)-[fm]\/[^/]+\.(?:json|mp4)$/.test(url.pathname);
}
async function narrationFile(url) {
  const key = url.href, current = narrationLoads.get(key);
  // A page stops waiting after 30 seconds. A later manual retry must be able to start afresh.
  if (current && Date.now() - current.started < 30000) return (await current.response).clone();
  const job = { started: Date.now(), response: fullAudio(url) };
  narrationLoads.set(key, job);
  try { return await job.response; }
  finally { if (narrationLoads.get(key) === job) narrationLoads.delete(key); }
}

// A handle opened before the download can point to an evicted cache. Resolve the name at write time.
async function storeAudio(href, response) {
  const cache = await caches.open(AUDIO);
  await cache.put(href, response);
  return cache;
}

// Keep this check identical in 06-offline.js and sw.js. Consume only a disposable response.
// Inspect the first ISO BMFF box, never decode or buffer the entire recording for a status check.
async function validRecordingPart(url, response) {
  if (!response || response.status !== 200 || response.headers.get('Content-Length') === '0' ||
      /^(text\/html|application\/xhtml)/i.test(response.headers.get('Content-Type') || '')) return false;
  try {
    if (url.split('?')[0].endsWith('.json')) {
      const data = await response.json(), rows = data && data.sentences;
      return Array.isArray(rows) && rows.length > 0 && rows.every(row =>
        row && Number.isFinite(row.s) && Number.isFinite(row.e) && row.s >= 0 && row.e >= row.s);
    }
    if (!response.body) return false;
    const reader = response.body.getReader();
    try {
      let box = '', offset = 0;
      while (offset < 8) {
        const { done, value } = await reader.read();
        if (done) return false;
        for (let i = 0; i < value.length && offset < 8; i++, offset++) {
          if (offset >= 4) box += String.fromCharCode(value[i]);
        }
      }
      return ['ftyp', 'moov', 'mdat', 'free', 'wide'].includes(box);
    } finally { reader.cancel().catch(() => {}); }
  } catch (err) { return false; }
}

async function fullAudio(url, clientId) {
  const own = url.pathname.startsWith('/audio/own/');
  const owner = own && await privateOwner(clientId);
  let cache, full;
  if (!own || owner) {
    try {
      cache = await caches.open(own ? OWN + owner : AUDIO);
      const hit = await cache.match(url.href);
      if (hit && (!isNarration(url) || await validRecordingPart(url.href, hit.clone()))) full = hit;
    } catch (err) { /* storage unavailable: still try the network */ }
  }
  if (full && own && await privateOwner(clientId) !== owner) return new Response('', { status: 409 });
  if (!full) {
    try { full = await fetch(url.href, own ? { cache: 'no-store' } : undefined); }  // download the whole file so Range also works on a cache miss
    catch (err) { return new Response('', { status: 504, statusText: 'offline' }); }
    if (full.status !== 200) return full;
    // A switch can complete while the server is sending the file. Do not publish or play it.
    if (owner && await privateOwner(clientId) !== owner) return new Response('', { status: 409 });
    if (isNarration(url) && !(await validRecordingPart(url.href, full.clone()))) {
      return new Response('', { status: 502, statusText: 'Invalid narration' });
    }
    if (cache) {
      try {
        // Only public assets may reopen a reclaimed cache. An in-flight private fetch must
        // finish on its original handle, which is no longer visible after an account change.
        if (own) await cache.put(url.href, full.clone());
        else cache = await storeAudio(url.href, full.clone());
        trim(cache).catch(() => {});
      } catch (err) { /* full storage should not break online playback */ }
    }
  }
  return full;
}

async function audio(req, url, clientId) {
  const full = await (isNarration(url) ? narrationFile(url) : fullAudio(url, clientId));
  if (full.status !== 200) return full;
  const range = req.headers.get('Range');
  // Only one byte range is supported. Ignore other ranges and return the original 200 intact.
  const m = range && /^bytes=(\d*)-(\d*)$/i.exec(range);
  if (!m || (!m[1] && !m[2])) return full;
  const buf = await full.arrayBuffer();
  const size = buf.byteLength;
  let start = m[1] ? Number(m[1]) : 0;
  let end = m[2] ? Number(m[2]) : size - 1;
  if (!m[1]) { start = Math.max(0, size - Number(m[2])); end = size - 1; }
  end = Math.min(end, size - 1);
  if (start > end || start >= size) return new Response('', { status: 416, headers: { 'Content-Range': `bytes */${size}` } });
  return new Response(buf.slice(start, end + 1), {
    status: 206,
    headers: { 'Content-Type': full.headers.get('Content-Type') || 'audio/mp4', 'Content-Range': `bytes ${start}-${end}/${size}`,
               'Content-Length': String(end - start + 1), 'Accept-Ranges': 'bytes' },
  });
}

async function trim(cache, max) {
  const keys = await cache.keys();
  for (let k = 0; k < keys.length - (max || AUDIO_MAX); k++) await cache.delete(keys[k]);
}

// a word's picture or animation: from the phone when kept, else fetched and kept (only a whole, good answer)
async function wordImg(req) {
  const cache = await caches.open(WORDIMG);
  const hit = await cache.match(req.url);
  if (hit) return hit;
  const r = await fetch(req);
  if (r.ok && r.status === 200) { const copy = r.clone(); cache.put(req.url, copy).then(() => trim(cache, WORDIMG_MAX)).catch(() => {}); }
  return r;
}
