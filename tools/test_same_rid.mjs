// node --test tools/test_same_rid.mjs — a retried AI request keeps its request_id (sameRid, 00-head.js; A2 2026-12-15)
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
function fixture(replies = []) {
  const e = {
    S: { user: { id: 1 }, csrf: 'fixture' }, lang: 'zh', uiLang: () => e.lang, zhEn: s => s, sent: [],
    snapOwner: () => 'u1', DATA: { ready: Promise.resolve() }, OUTBOX: { owners: new Map() }, dataForget() {}, dataGet() {},
    request: async (path, body) => {
      e.sent.push(body);
      const r = replies.shift();
      if (r instanceof Error) throw r;
      return { j: r || { ok: true } };
    },
  };
  vm.runInNewContext([
    part('00-head', 'function rid(', '// .up:'),
    part('00-head', 'function hasId(', 'const ICON ='),
  ].join('\n'), e);
  return e;
}
const reused = () => Object.assign(new Error('请求标识已用于其他内容'), { status: 409, code: 'request_reused' });

test('the same content keeps its id; anything else is a new one', () => {
  const e = fixture();
  const a = e.sameRid('es', ['pack', 'my essay']);
  assert.match(a, /^es-[a-z0-9]+-[a-z0-9]+$/);
  assert.equal(e.sameRid('es', ['pack', 'my essay']), a);
  assert.notEqual(e.sameRid('es', ['pack', 'my essay!']), a);
  assert.notEqual(e.sameRid('tr', ['pack', 'my essay']), a);  // another task
  e.lang = 'en';
  assert.notEqual(e.sameRid('es', ['pack', 'my essay']), a);  // an English page's request is another request
});

test('a long recording is keyed quickly, a change near its end still counts, and the memory stays small', () => {
  const e = fixture();
  const noise = n => { let x = 7, o = ''; for (let i = 0; i < n; i++) { x = (x * 1103515245 + 12345) & 0x7fffffff; o += 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'[x % 64]; } return o; };
  const data = noise(1_400_000), other = noise(1_399_000) + 'Z'.repeat(1000);  // another recording: another id
  // the characters it reads are counted, not the time it takes: a busy CI machine is slow whatever the code does
  vm.runInNewContext('var reads = 0; { const real = String.prototype.charCodeAt; String.prototype.charCodeAt = function (i) { reads++; return real.call(this, i); }; }', e);
  const a = e.sameRid('rs', ['p', 1, data]);
  assert.ok(e.reads > 30_000 && e.reads <= 2 * 65536, `${e.reads} of 1.4 million characters read: a spread sample, so quick on a phone too`);
  assert.equal(e.sameRid('rs', ['p', 1, data]), a);
  assert.notEqual(e.sameRid('rs', ['p', 1, other]), a);
  for (let i = 0; i < 60; i++) e.sameRid('x', [i]);
  assert.notEqual(e.sameRid('rs', ['p', 1, data]), a);  // forgotten after forty newer ones: at worst a new request
});

test('after dropRid the same content is a new request (重新整理提纲)', () => {
  const e = fixture();
  const a = e.sameRid('rp', ['r1', true]);
  e.dropRid(a);
  assert.notEqual(e.sameRid('rp', ['r1', true]), a);
});

test('an id the server says was used for other content is replaced once, and kept replaced', async () => {
  const e = fixture([reused(), { result: { ok: 1 } }]);
  const q = e.sameRid('rp', ['r1', false]);
  const out = await e.api('/api/next/recite/prep', { id: 'r1', request_id: q });
  assert.deepEqual(JSON.parse(JSON.stringify(out)), { result: { ok: 1 } });
  assert.equal(e.sent.length, 2);
  assert.equal(e.sent[0].request_id, q);
  assert.notEqual(e.sent[1].request_id, q);
  assert.match(e.sent[1].request_id, /^rp-/);
  assert.equal(e.sent[1].id, 'r1');
  assert.notEqual(e.sameRid('rp', ['r1', false]), q);
});

test('other errors are not retried', async () => {
  const busy = Object.assign(new Error('busy'), { status: 409, code: 'busy' });
  const e = fixture([busy]);
  await assert.rejects(e.api('/api/next/essay', { text: 't', request_id: e.sameRid('es', ['t']) }), /busy/);
  assert.equal(e.sent.length, 1);
  const f = fixture([reused(), reused()]);
  await assert.rejects(f.api('/api/next/essay', { text: 't', request_id: 'es-1-2' }), /请求标识/);
  assert.equal(f.sent.length, 2);  // once, never a loop
});

test('the request_reused resend is never sent after the account changed', async () => {
  const e = fixture([reused(), { result: { ok: 1 } }]);
  const first = e.request;
  e.request = async (path, body) => { const r = first(path, body); e.snapOwner = () => 'u2'; return r; };
  await assert.rejects(e.api('/api/next/essay', { text: 't', request_id: 'es-1-2' }), /账号已切换/);
  assert.equal(e.sent.length, 1);
});

// Replies that do not arrive whole (B5, 2026-12-15). wire: what each fetch brings: a JSON body, 'cut' (a 200 that breaks
// off half way), or { status, body }.
function wired(wire) {
  const e = {
    S: { user: { id: 1 }, csrf: 'fixture' }, uiLang: () => 'zh', zhEn: s => s, sent: [], issues: [], owner: 'u1',
    snapOwner: () => e.owner, DATA: { ready: Promise.resolve() }, OUTBOX: { owners: new Map() }, dataForget() {}, dataGet: p => e.request(p).then(x => x.j),
    navigator: { onLine: true }, noteIssue: (kind, message) => e.issues.push(message), aiWait: () => () => {}, aiQuotaSeen() {}, setTimeout, clearTimeout, AbortController,
    fetch: async (path, opt) => {
      e.sent.push(opt.body && JSON.parse(opt.body));
      const w = wire.shift();
      if (e.onAnswer) e.onAnswer();
      if (w === 'lost') throw new TypeError('Failed to fetch');
      if (w === 'cut') return { ok: true, status: 200, headers: new Map(), text: () => Promise.reject(new TypeError('network error')) };
      const { status = 200, body } = w;
      return { ok: status < 400, status, headers: new Map(), text: async () => (typeof body === 'string' ? body : JSON.stringify(body)) };
    },
  };
  vm.runInNewContext([
    part('00-head', 'function rid(', '// .up:'),
    part('00-head', 'const NO_REPLY =', '// A streamed answer has no'),
    part('00-head', 'function hasId(', 'const ICON ='),
  ].join('\n') + '\nthis.request = request;', e);
  return e;
}
const PAGE = { body: '<html>Wi-Fi</html>' };

for (const [what, first] of [['broken off half way', 'cut'], ['a 200 web page', PAGE], ['an empty 200', { body: '' }]]) {
  test(`${what}: what has an id goes once more, the same, and its id is let go only when an answer came`, async () => {
    const e = wired([first, { body: { result: 1 } }]), id = e.sameRid('es', ['t']);
    assert.equal((await e.api('/api/next/essay', { text: 't', request_id: id })).result, 1);
    assert.equal(e.sent.length, 2);
    assert.deepEqual(e.sent[0], e.sent[1]);
    assert.notEqual(e.sameRid('es', ['t']), id);

    const twice = wired([first, first, { body: {} }]), kept = twice.sameRid('es', ['t']);
    await assert.rejects(twice.api('/api/next/essay', { text: 't', request_id: kept }), x => x.network && x.unsure);
    assert.equal(twice.sent.length, 2);  // once more only
    assert.equal(twice.sameRid('es', ['t']), kept);  // the next tap is the same request
  });

  test(`${what}: without an id it is not sent again, and reading says the network failed`, async () => {
    const e = wired([first, { body: {} }]);
    await assert.rejects(e.api('/api/feedback', { text: 't' }), x => x.network && /可能已经成功/.test(x.message));
    assert.equal(e.sent.length, 1);
    await assert.rejects(wired([first]).request('/api/next/home'), x => x.network && /网络连接失败/.test(x.message));
  });
}

test('the second try refused as still being done: that is said, and the id stays', async () => {
  const e = wired(['cut', { status: 409, body: { error: '正在处理，请稍候再刷新记录' } }]), id = e.sameRid('es', ['t']);
  await assert.rejects(e.api('/api/next/essay', { request_id: id }), x => x.status === 409 && /正在处理/.test(x.message));
  assert.equal(e.sent.length, 2);
  assert.equal(e.sameRid('es', ['t']), id);
});

test('never sent again for the next account', async () => {
  const e = wired(['cut', { body: {} }]);
  e.onAnswer = () => { e.owner = 'u2'; };
  await assert.rejects(e.api('/api/next/review', { operation_id: 'review-1' }));
  assert.equal(e.sent.length, 1);
});

test('let go by the page while the answer was being read: not sent again, and no 「网络连接失败」 in the site\'s own record', async () => {
  for (const body of [undefined, { operation_id: 'review-1' }]) {
    const e = wired(['cut', { body: {} }]), ctl = new AbortController();
    e.onAnswer = () => ctl.abort();
    await assert.rejects(body ? e.api('/api/next/review', body, ctl.signal) : e.request('/api/next/home', undefined, true, ctl.signal), x => !x.network);
    assert.equal(e.sent.length, 1);
    assert.deepEqual(e.issues, []);
  }
});

test('only the server\'s own words are its refusal', async () => {
  for (const [body, ours] of [[{ error: '材料不存在' }, true], ['<html>404 Not Found</html>', false], ['', false], [{ message: 'proxy' }, false]]) {
    await assert.rejects(wired([{ status: 404, body }]).api('/api/next/relisten', { operation_id: 'a' }), x => x.status === 404 && x.ours === ours);
  }
});

test('the second try met by request_reused: no new id, two requests in all, and the practice history is named', async () => {
  const e = wired(['cut', { status: 409, body: { error: '请求标识已用于其他内容', code: 'request_reused' } }, { body: { result: 'charged again' } }]), id = e.sameRid('sp', ['end']);
  await assert.rejects(e.api('/api/next/dialog', { end: true, request_id: id }), x => /练习记录/.test(x.message));
  assert.deepEqual(e.sent.map(b => b.request_id), [id, id]);
});

test('no answer at all: not sent again by itself; without an id the learner is told it may have gone through', async () => {
  const said = async (path, body, offline) => {
    const e = wired(['lost', { body: {} }]); e.navigator.onLine = !offline;
    let m; await assert.rejects(e.api(path, body), x => { m = x; return x.network && !x.unsure; });
    assert.equal(e.sent.length, 1);
    return m.message;
  };
  assert.match(await said('/api/feedback', { text: 't' }), /可能已经成功/);
  assert.match(await said('/api/next/exam/submit', { paper: 1 }), /可能已经成功/);
  for (const x of [await said('/api/next/essay', { request_id: 'es-1' }), await said('/api/login', { name: 'a' }), await said('/api/feedback', { text: 't' }, true)]) assert.match(x, /网络连接失败/);
});

test('waited too long: an AI request is not sent again by itself', async () => {
  const e = wired([]);
  e.setTimeout = f => { setTimeout(f, 5); return 1; }; e.clearTimeout = () => {};
  e.fetch = (path, opt) => { e.sent.push(opt.body); return new Promise((ok, no) => opt.signal.addEventListener('abort', () => no(new Error('aborted')))); };
  await assert.rejects(e.api('/api/next/essay', { request_id: 'es-1' }), x => x.timeout && x.network);
  assert.equal(e.sent.length, 1);
});

test('「接口不存在」 is told from other 404s, in both languages', async () => {
  for (const [error, noRoute] of [['接口不存在', true], ['Not found', true], ['材料不存在', false]]) {
    await assert.rejects(wired([{ status: 404, body: { error } }]).api('/api/next/relisten', { operation_id: 'a' }), x => x.noRoute === noRoute);
  }
});

test('broken off, then the server is away (a release, a proxy): still 「no reply came」, so a review waits in the queue with its id', async () => {
  for (const second of [{ status: 502, body: '<html>502 Bad Gateway</html>' }, { status: 503, body: '' }, { status: 404, body: '<html>404</html>' }, { status: 500, body: { error: '服务暂时有点忙' } }]) {
    const e = wired(['cut', second]);
    await assert.rejects(e.api('/api/next/review', { operation_id: 'review-1' }), x => x.network === true && x.unsure === true);
    assert.equal(e.sent.length, 2);
  }
  // the server's own refusal of the second try is said as it is
  await assert.rejects(wired(['cut', { status: 422, body: { error: '这张卡已经不在了' } }]).api('/api/next/review', { operation_id: 'review-1' }), x => x.status === 422 && !x.network);
});
