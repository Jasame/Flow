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
    part('00-head', 'async function api(', 'const ICON ='),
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
