// node --test tools/test_help_support.mjs — help seen before an answer (G1 review, 2026-12-15): the shipped HELP log
// (20-study.js) and the answer requests that carry it to next_service._support.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import vm from 'node:vm';

const DIR = new URL('../flow/public/src/next/', import.meta.url);
const src = f => readFileSync(new URL(f, DIR), 'utf8');
function part(file, start, stop) {
  const s = src(file + '.js'), a = s.indexOf(start), b = s.indexOf(stop, a + 1);
  assert.ok(a >= 0 && b > a, file);
  return s.slice(a, b);
}
function fixture({ user = { id: 1 }, broken = false } = {}) {
  const store = {}, e = {
    S: { user }, clock: 1e12,
    localStorage: {
      getItem(k) { if (broken) throw new Error('private mode'); return k in store ? store[k] : null; },
      setItem(k, v) { if (broken) throw new Error('private mode'); store[k] = String(v); },
      removeItem(k) { delete store[k]; },
    },
  };
  e.Date = { now: () => e.clock };
  vm.runInNewContext([
    "const snapOwner = () => (S.user ? 'u' + S.user.id : 'guest');",
    part('20-study', 'const HELP = {', '// Under the title'),
    'this.HELP = HELP;',
  ].join('\n'), e);
  return { e, store };
}

test('help on a text is kept for that text and that account only', () => {
  const { e } = fixture();
  e.HELP.use('lookup', 'p1'); e.HELP.use('zh', 'p1'); e.HELP.use('lookup', 'p1');
  assert.deepEqual([...e.HELP.of('p1')], ['lookup', 'zh']);
  assert.deepEqual([...e.HELP.of('p2')], []);
  e.S.user = { id: 2 };
  assert.deepEqual([...e.HELP.of('p1')], [], 'another account on this device does not inherit it');
});

test('help survives a reload for a day, then lapses', () => {
  const { e, store } = fixture();
  e.HELP.use('explain', 'p1');
  const again = fixture(); Object.assign(again.store, store); again.e.clock = e.clock + 3600e3;
  assert.deepEqual([...again.e.HELP.of('p1')], ['explain'], 'a reload between 读 and 理解 keeps it');
  again.e.clock = e.clock + 864e5 + 1;
  assert.deepEqual([...again.e.HELP.of('p1')], []);
});

test('a browser that keeps nothing still reports help used on this page', () => {
  const { e } = fixture({ broken: true });
  e.HELP.use('zh', 'p1');
  assert.deepEqual([...e.HELP.of('p1')], ['zh']);
});

test('a guest or a call without a text records nothing', () => {
  const { e, store } = fixture({ user: null });
  e.HELP.use('lookup', 'p1');
  assert.deepEqual(store, {});
  const signed = fixture();
  signed.e.HELP.use('lookup', null);
  assert.deepEqual(signed.store, {});
});

test('every answer that becomes evidence says whether help was seen', () => {
  // an answer without the field is stored as unknown (next_service._support), never as done unaided
  let calls = 0;
  for (const f of readdirSync(DIR).filter(f => f.endsWith('.js'))) {
    for (const m of src(f).matchAll(/api\('\/api\/next\/node\/answer', (\{[^}]*\})/g)) {
      calls++; assert.match(m[1], /assisted: false/, f);
    }
  }
  assert.ok(calls >= 3, 'point page, mixed round and review');
  const check = part('23-study-check', 'const help = HELP.of(id)', ';\n');
  assert.match(check, /assisted: help\.length > 0, support: help/);
  assert.match(part('30-lookup', 'async function lookupSheet(', 'openSheet('), /HELP\.use\('lookup', pack\)/);
  assert.match(part('30-lookup', 'async function explainSheet(', 'openSheet('), /HELP\.use\('explain', pack\)/);
  assert.match(part('21-study-listen', 'const sentZh =', 'return zh ?'), /HELP\.use\('zh', id\)/);
});
