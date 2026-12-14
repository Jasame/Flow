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
    navigator: { onLine: true }, document: { getElementById: () => null },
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
          batch: urls => resolve({ j: { urls } }),
          reply: address => resolve({ j: { url: address, urls: [address] } }),
        });
      });
    },
  };
  vm.runInNewContext(source, env);
  return {
    env, voice: env.SV, data: env.DATA, navigator: env.navigator, storage, calls,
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

function prefetchFixture() {
  const { env, voice } = fixture();
  const events = {}, posts = [], gets = [];
  let now = 0, failure = '';
  Object.assign(env, {
    LONG: { r: null }, Date: { now: () => now }, URL: { createObjectURL: () => 'blob:audio' },
    addEventListener(name, fn) { events[name] = fn; },
    async request(path, { text }) {
      posts.push(text);
      if (failure === 'post') throw Object.assign(Error('lost'), { network: true });
      return { j: { url: '/audio/tts/' + text } };
    },
    async fetch(url) {
      gets.push(url);
      if (failure === 'media') throw Error('lost');
      return { ok: true, blob: async () => ({ size: 1 }) };
    },
  });
  vm.runInNewContext(part('01-audio-offline', 'const PRELOAD =', '  if (window.FlowApp') +
    'this.preload = PRELOAD;', env);
  const start = () => { env.LONG.r = { texts: ['A', 'B', 'C', 'D'], i: 0, tok: 1 }; };
  start();
  return {
    env, voice, posts, gets, start, events,
    advance(ms) { now += ms; },
    async ahead(i, fail) {
      const r = env.LONG.r;
      r.i = i; failure = fail;
      await env.preload.ahead(r, ++r.tok);
    },
  };
}

for (const fail of ['post', 'media']) {
  test('overlapping ' + fail + ' failures spare the second prefetch but keep playback live', async () => {
    const { ahead, posts, gets, voice, env } = prefetchFixture();
    await ahead(0, fail);
    await ahead(1, fail);
    assert.deepEqual(posts, ['B', 'C', 'D']);
    if (fail === 'media') assert.deepEqual(gets, posts.map(t => '/audio/tts/' + t));
    if (fail === 'post') {
      await assert.rejects(voice.url('C', env.LONG.r));
      assert.deepEqual(posts, ['B', 'C', 'D', 'C']);
    } else {
      await env.preload.warm(await voice.url('C', env.LONG.r));
      assert.equal(gets.length, 4);
    }
  });

  test('a successful neighbour restores the deferred ' + fail + ' prefetch before another outage', async () => {
    const { ahead, env, posts, gets } = prefetchFixture();
    await ahead(0, fail);
    await ahead(1, '');
    assert.ok(env.preload.done.has('/audio/tts/C'));
    assert.deepEqual(fail === 'media' ? gets.map(u => u.at(-1)) : posts, ['B', 'C', 'D', 'C']);
  });
}

test('online, expiry or a new run releases a failed prefetch without any background timer', async () => {
  for (const reset of [f => f.events.online(), f => f.advance(11000), f => f.start()]) {
    const f = prefetchFixture();
    await f.ahead(0, 'post');
    reset(f);
    assert.equal(f.posts.length, 2);
    await f.ahead(0, '');
    assert.deepEqual(f.posts, ['B', 'C', 'B', 'C']);
  }
});

test('a late neighbouring response cannot restart a deferred request after leaving the sentence', async () => {
  for (const replaceRun of [false, true]) {
    const f = prefetchFixture();
    await f.ahead(0, 'post');
    let release;
    f.env.fetch = () => new Promise(resolve => { release = () => resolve({ ok: true, blob: async () => ({ size: 1 }) }); });
    const active = f.ahead(1, '');
    await tick();
    if (replaceRun) f.start();
    else f.env.LONG.r.tok++;
    release();
    await active;
    assert.equal(f.posts.filter(t => t === 'C').length, 1);
  }
});

function waitFixture(mode, realReason = false) {
  const f = fixture(), { env, voice } = f;
  const timers = new Map(), notes = [], played = [];
  let now = 0;
  const advance = ms => {
    now += ms;
    for (const [fn, at] of timers) if (at <= now) { timers.delete(fn); fn(); }
  };
  Object.assign(env, {
    setTimeout(fn, ms) { timers.set(fn, now + ms); return fn; },
    clearTimeout(fn) { timers.delete(fn); },
    zhEn: zh => zh, PRELOAD: { ahead() {} }, MINI: { update() {}, ai() {}, paused() {}, hide() {} },
    TTS: { token: 0, browser(text) { played.push(text); }, stop() { this.token++; voice.note(''); } },
    CLIP: { play(url) { played.push(url); }, stop() {} }, NAR: { stop() {} },
    MS: { claim() {}, state() {}, release() {} },
  });
  vm.runInNewContext(part('01-audio-offline', 'const LONG =', '/* ---------- offline: reviews') +
    'this.player = LONG;', env);
  voice.note = text => notes.push(text);
  if (!realReason) voice.why = () => 'unexpected fallback';
  const player = env.player;
  player.r = { ...firstImport, i: 1, texts: ['A', 'B'], tok: 1, state: 'playing',
    onState: (state, i, note) => notes.push(note) };
  const play = () => mode === 'short' ? voice.say('B', null, firstImport) : player.sentence(1);
  return { ...f, advance, notes, played, player, play };
}

function jumpFixture() {
  const f = waitFixture('long');
  const { env, player } = f;
  player.r = null;
  env.NATIVE = { on: () => false, reset() {} };
  env.MINI.show = () => {};
  env.addEventListener = () => {};
  vm.runInNewContext(part('01-audio-offline', 'const PRELOAD =', '  if (window.FlowApp'), env);
  const start = i => player.start({ ...firstImport, texts: ['A', 'B'] }, i);
  return { ...f, start };
}

for (const outcome of ['success', 'off', 'network', 'switch']) {
  test('jump to a confirmed clip beats pending lookahead and ignores late ' + outcome, async () => {
    const f = jumpFixture();
    f.start(0);
    await tick();
    f.calls[0].batch([privateUrl, null]);
    await tick();
    assert.equal(f.calls[1].data.text, 'B');
    const hit = privateUrl + '?B';
    f.start(1);
    await tick();
    f.calls[2].batch([privateUrl, hit]);
    await tick();
    assert.deepEqual(f.played, [privateUrl, hit]);
    assert.equal(f.calls.length, 3);
    if (outcome === 'switch') f.switchTo(2);
    if (outcome === 'off') f.calls[1].reject({ code: 'off' });
    else if (outcome === 'network') f.calls[1].reject({ network: true });
    else f.calls[1].reply(privateUrl + '?late');
    await tick();
    f.advance(21000);
    await tick();
    assert.deepEqual(f.played, [privateUrl, hit]);
    assert.ok(f.voice.on());
    assert.ok(!f.saved().includes('?late'));
    if (outcome === 'switch') {
      assert.equal(f.voice.urls.size, 0);
      assert.ok(!f.saved().includes(hit));
    } else {
      assert.equal(await f.voice.url('B', firstImport), hit);
      assert.ok(f.saved().includes(hit));
    }
    assert.equal(f.calls.length, 3);
  });
}

test('batch lookup uses the requested voice, pack and original sentence across awaits', async () => {
  const f = fixture();
  const opts = { ...firstImport, voice: 'uk-f' }, texts = ['B'];
  const batch = f.voice.have(texts, opts);
  await tick();
  assert.equal(f.calls[0].data.voice, 'uk-f');
  opts.pack = secondImport.pack;
  opts.voice = 'us-f';
  texts[0] = 'C';
  f.calls[0].reply(privateUrl);
  assert.equal(await batch, 1);
  assert.equal(f.voice.urls.size, 1);
  assert.equal(await f.voice.urls.get(f.voice.key('B', { ...firstImport, voice: 'uk-f' })), privateUrl);
});

test('a hit for another pack or voice never displaces the prior request', async () => {
  const f = fixture();
  const pending = f.voice.url('B', firstImport);
  const otherVoice = f.voice.have(['B'], { ...firstImport, voice: 'uk-f' });
  const otherPack = f.voice.have(['B'], secondImport);
  await tick();
  f.calls[1].reply(privateUrl + '?uk');
  f.calls[2].reply(privateUrl + '?other');
  await Promise.all([otherVoice, otherPack]);
  assert.equal(f.voice.url('B', firstImport), pending);
  f.calls[0].reply(privateUrl);
  assert.equal(await pending, privateUrl);
});

for (const signal of ['flow-snap', 'flow-snap-epoch']) {
  test('a cross-tab ' + signal + ' change invalidates the batch before explicit playback', async () => {
    const f = jumpFixture();
    const old = f.voice.url('B', firstImport);
    f.start(1);
    await tick();
    f.storage.set(signal, JSON.stringify(signal === 'flow-snap' ? {v: 1, owner: 'u2'} : 'switched'));
    f.calls[1].batch([privateUrl, privateUrl + '?B']);
    await tick();
    f.calls[0].reply(privateUrl + '?late');
    await assert.rejects(old);
    assert.equal(f.calls.length, 2);
    assert.deepEqual(f.played, []);
    assert.equal(f.voice.urls.size, 0);
    assert.equal(f.player.r, null);
  });
}

test('a missed batch keeps sharing the original pending request', async () => {
  const f = jumpFixture();
  f.start(0);
  await tick();
  f.calls[0].batch([privateUrl, null]);
  await tick();
  f.start(1);
  await tick();
  f.calls[2].batch([privateUrl, null]);
  await tick();
  assert.deepEqual(f.played, [privateUrl]);
  f.calls[1].reply(privateUrl + '?B');
  await tick();
  assert.deepEqual(f.played, [privateUrl, privateUrl + '?B']);
  assert.equal(f.calls.length, 3);
});

test('account change while jumping cannot resume a previous batch or its single', async () => {
  const f = jumpFixture();
  f.start(0);
  await tick();
  f.calls[0].batch([privateUrl, null]);
  await tick();
  f.start(1);
  await tick();
  f.switchTo(2);
  f.calls[2].batch([privateUrl, privateUrl + '?B']);
  f.calls[1].reply(privateUrl + '?late');
  await tick();
  assert.deepEqual(f.played, [privateUrl]);
  assert.equal(f.calls.length, 3);
  assert.equal(f.voice.urls.size, 0);
});

for (const [mode, delay, label] of [['short', 600, '正在准备朗读…'], ['long', 400, '正在准备朗读第 2 句…']]) {
  test(mode + ' shows pending reuse only after the delay, without requesting twice or flashing on replay', async () => {
    const f = waitFixture(mode);
    const pending = f.voice.url('B', firstImport);
    await tick();
    const playing = f.play();
    f.advance(delay - 1);
    assert.deepEqual(f.notes.filter(Boolean), []);
    f.advance(2);
    assert.deepEqual(f.notes.filter(Boolean), [label]);
    f.calls[0].reply(privateUrl);
    await Promise.all([pending, playing]);
    assert.equal(f.notes.at(-1), '');
    await f.play();
    f.advance(delay + 1);
    assert.deepEqual(f.notes.filter(Boolean), [label]);
    assert.deepEqual(f.played, [privateUrl, privateUrl]);
    assert.equal(f.calls.length, 1);
  });

  test(mode + ' suppresses stale waits and audio on stop, pause or account change', async () => {
    for (const action of ['stop', 'switch', ...(mode === 'long' ? ['pause'] : [])]) {
      const f = waitFixture(mode);
      const pending = f.voice.url('B', firstImport);
      await tick();
      const playing = f.play();
      f.advance(delay - 1);
      if (action === 'switch') f.switchTo(2);
      else if (mode === 'short') f.env.TTS.stop();
      else f.player[action]();
      f.advance(2);
      f.calls[0].reply(privateUrl);
      await Promise.allSettled([pending]);
      await playing;
      assert.deepEqual(f.notes.filter(Boolean), [], action);
      assert.deepEqual(f.played, [], action);
      assert.equal(f.calls.length, 1);
    }
  });
}

test('switching after the short wait is visible clears it without reviving the old clip', async () => {
  const f = waitFixture('short');
  const playing = f.play();
  await tick();
  f.advance(601);
  assert.equal(f.notes.at(-1), '正在准备朗读…');
  f.switchTo(2);
  assert.equal(f.notes.at(-1), '');
  f.calls[0].reply(privateUrl);
  await playing;
  assert.deepEqual(f.played, []);
});

test('an unavailable browser voice pauses without announcing playback or exhausting the entire site budget', async () => {
  for (const english of [true, false]) {
    const f = waitFixture('long', true);
    Object.assign(f.env, {
      window: {}, SYS_VOICE: () => 'browser', toast() {}, noteIssue() {},
      zhEn: (zh, en) => english ? en : zh,
    });
    f.env.TTS.ok = false;
    f.voice.url = async () => { throw {code:'busy'}; };
    f.player.save = () => {};
    await f.play();
    assert.equal(f.player.r.state, 'paused');
    assert.match(f.player.r.note, english ? /site import voice credit for this sentence/ : /全站导入朗读余额不够读这句/);
    assert.match(f.player.r.note, english ? /Browser speech unavailable/ : /此浏览器无法朗读/);
    assert.match(f.player.r.note, english ? /Resets at midnight Beijing time/ : /北京时间 00:00 重置/);  // when it comes back (A0 12-15)
    assert.deepEqual(f.played, []);
  }
});

test('a voice quota line says when it resets, and what the app does: HarmonyOS pauses, the others use the phone voice', () => {
  for (const [platform, says] of [['ios', /设备支持时改用系统朗读/], ['android', /设备支持时改用系统朗读/], ['harmony', /先暂停，点「继续」再试/]]) {
    const f = waitFixture('long', true);
    Object.assign(f.env, { window: { FlowApp: { platform } }, SYS_VOICE: () => 'browser', toast() {}, noteIssue() {}, zhEn: zh => zh });
    for (const code of ['cap', 'site_cap', 'import_cap', 'busy']) {
      const line = vm.runInContext('SV', f.ctx || f.env).why({ code });
      assert.match(line, /北京时间 00:00 重置/, code);
      assert.match(line, says, platform + ' ' + code);
      if (platform === 'harmony') assert.doesNotMatch(line, /系统朗读|浏览器/);
    }
  }
});

test('a missing voice discovered while speaking replaces the cached fallback and retry hint', async () => {
  for (const code of ['cap', 'offline', 'slow', 'ai_day_full', 'unknown']) {
    const f = waitFixture('long', true);
    Object.assign(f.env, {window:{}, SYS_VOICE: () => 'browser', toast() {}, noteIssue() {}, zhEn: (zh,en) => en});
    f.env.TTS.ok = true;
    f.env.TTS.browser = (text, done, word, fail) => { f.env.TTS.ok = false; fail(); };
    f.voice.url = async () => { throw {code}; };
    f.player.save = () => {};
    await f.play();
    assert.equal(f.player.r.state, 'paused');
    assert.match(f.player.r.note, /Browser speech unavailable/);
    assert.equal(f.voice.why({code}), f.player.r.note);
    assert.doesNotMatch(f.player.r.note, /Trying|继续/);
  }
});

test('a verified sentence starts during a stalled batch without synthesizing neighbours', async () => {
  const f = jumpFixture();
  const known = f.voice.url('A', firstImport);
  await tick();
  f.calls[0].reply(privateUrl);
  await known;
  f.start(0);
  await tick();
  assert.deepEqual(f.played, [privateUrl]);
  f.advance(30000);
  f.calls[1].batch([privateUrl, null]);
  await tick();
  assert.deepEqual(f.played, [privateUrl]);
  assert.equal(f.calls.length, 2);
});

test('cold batch timeout pauses with retry, never starts a paid request or plays late', async () => {
  for (const late of [true, false]) {
    const f = jumpFixture();
    f.navigator.connection = { saveData: true };
    f.start(0);
    await tick();
    f.advance(5000);
    await tick();
    assert.equal(f.player.r.state, 'paused');
    assert.match(f.player.r.note, /超时.*继续/);
    assert.equal(f.calls.length, 1);
    if (late) f.calls[0].batch([privateUrl, publicUrl]);
    await tick();
    assert.deepEqual(f.played, []);
    f.player.resume();
    f.player.resume();
    await tick();
    if (!late) {
      assert.equal(f.calls[1].url, '/api/next/tts/have');
      f.calls[1].batch([privateUrl, publicUrl]);
      await tick();
      f.calls[0].batch([privateUrl, publicUrl]);
    }
    await tick();
    assert.deepEqual(f.played, [privateUrl]);
    assert.ok(f.calls.every(c => c.url.endsWith('/have')));
  }
});

test('resume and skip share the batch; only the current sentence plays', async () => {
  const f = jumpFixture();
  f.start(0);
  await tick();
  f.player.pause();
  f.player.resume();
  f.player.step(1);
  await tick();
  assert.equal(f.calls.length, 1);
  f.calls[0].batch([privateUrl, publicUrl]);
  await tick();
  assert.deepEqual(f.played, [publicUrl]);
  assert.equal(f.calls.length, 1);
});

test('a pending sentence can finish first but cannot bypass pause, stop or changed scope', async () => {
  for (const action of ['play', 'pause', 'stop', 'voice', 'pack', 'text', 'owner']) {
    const f = jumpFixture();
    const old = f.voice.url('A', firstImport);
    f.start(0);
    await tick();
    assert.deepEqual(f.played, []);
    if (action === 'pause') f.player.pause();
    if (action === 'stop') f.player.stop();
    if (action === 'voice') f.env.S.voice = 'uk-f';
    if (action === 'pack') f.player.r.pack = secondImport.pack;
    if (action === 'text') f.player.r.texts[0] = 'C';
    if (action === 'owner') f.switchTo(2);
    f.calls[0].reply(privateUrl);
    if (action === 'owner') await assert.rejects(old);
    else await old;
    await tick();
    const expected = action === 'play' ? [privateUrl] : [];
    assert.deepEqual(f.played, expected, action);
    f.calls[1].batch([privateUrl, publicUrl]);
    await tick();
    f.advance(30000);
    await tick();
    assert.deepEqual(f.played, expected, action);
    assert.equal(f.calls.length, 2);
    if (action === 'pause') assert.equal(f.player.r.state, 'paused');
  }
});

test('a stopped batch cannot start a new run; an explicit resume can reuse its verified hit', async () => {
  const f = jumpFixture();
  f.start(0);
  await tick();
  f.player.stop();
  f.start(0);
  await tick();
  f.calls[0].batch([privateUrl, null]);
  await tick();
  assert.deepEqual(f.played, []);
  f.player.pause();
  f.player.resume();
  await tick();
  assert.deepEqual(f.played, [privateUrl]);
  f.player.step(1);
  await tick();
  assert.equal(f.calls.length, 2);
  f.player.pause();
  f.calls[1].batch([privateUrl, publicUrl]);
  await tick();
  f.advance(30000);
  assert.deepEqual(f.played, [privateUrl]);
  assert.equal(f.player.r.state, 'paused');
  assert.equal(f.player.r.note, '');
  f.player.resume();
  await tick();
  assert.deepEqual(f.played, [privateUrl, publicUrl]);
  assert.equal(f.calls.length, 2);
});

test('an active retry accepts a late verified hit from the same batch without replay', async () => {
  for (const pause of [false, true]) {
    const f = jumpFixture();
    f.start(0);
    await tick();
    f.advance(5000);
    f.player.resume();
    await tick();
    assert.equal(f.calls.length, 2);
    if (pause) f.player.pause();
    f.calls[0].batch([privateUrl, null]);
    await tick();
    const expected = pause ? [] : [privateUrl];
    assert.deepEqual(f.played, expected);
    f.calls[1].batch([privateUrl, publicUrl]);
    await tick();
    f.advance(5000);
    assert.deepEqual(f.played, expected);
    assert.equal(f.calls.length, 2);
  }
});

test('player timeout label follows the current sentence and clears on explicit retry', async () => {
  for (const en of [false, true]) {
    const f = jumpFixture();
    let controls;
    f.env.MINI.show = (_, h) => { controls = h; };
    f.env.zhEn = (zh, english) => en ? english : zh;
    f.start(1);
    await tick();
    assert.ok(!controls.timeoutLabel());
    f.advance(5000);
    assert.equal(controls.timeoutLabel(), en ? 'Timeout · 2/2' : '超时 · 2/2');
    f.player.resume();
    await tick();
    assert.ok(!controls.timeoutLabel());
    f.player.pause();
    assert.ok(!controls.timeoutLabel());
  }
});
