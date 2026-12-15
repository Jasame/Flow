// The console's tabs against manually released responses: a lost sign-in locks every page, a late answer paints nothing.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../xmc-admin/admin.js', import.meta.url), 'utf8').replace('whoAmI().then(route);',
  'window.st = ST; window.tabs = Object.keys(VIEWS); window.go = tab => { ST.tab = tab; return VIEWS[tab](); }; ' +
  'window.route = route; window.busy = busy; window.post = postJSON;');
const tick = () => new Promise(resolve => setImmediate(resolve));

// An answer that stands in for any of the console's: every field is there, lists are empty, numbers are 0.
const any = new Proxy(() => any, {
  get(_, key) {
    if (key === 'then') return undefined;
    if (key === Symbol.toPrimitive) return () => 0;
    if (key === Symbol.iterator) return [][Symbol.iterator].bind([]);
    if (key === 'length') return 0;
    if (['map', 'filter', 'slice', 'concat', 'sort'].includes(key)) return () => [];
    if (key === 'forEach') return () => {};
    if (key === 'reduce') return (_f, start) => start ?? 0;
    if (key === 'join') return () => '';
    return any;
  },
  ownKeys: () => ['length', 'name'].slice(2),
});

function fixture() {
  const calls = [], alerts = [], elements = {};
  const element = () => ({ dataset: {}, style: {}, classList: { toggle() {}, add() {}, remove() {} }, hidden: true,
    querySelector: () => element(), querySelectorAll: () => [], addEventListener() {}, setAttribute() {}, removeAttribute() {}, focus() {} });
  const document = { body: { style: {} }, documentElement: { dataset: {} }, addEventListener() {},
    querySelector: () => null, querySelectorAll: () => [], getElementById: id => (elements[id] ??= element()) };
  const window = { confirm: () => true, addEventListener() {} };
  const location = { pathname: '/flow/', hash: '', reload() {} };
  const fetch = url => new Promise(resolve => calls.push({
    url,
    async reply(data, ok = true, status = ok ? 200 : 500) {
      resolve({ ok, status, json: async () => data });
      await tick(); await tick();
    },
  }));
  vm.runInNewContext(source, { document, window, fetch, location, history: { replaceState() {} }, alert: v => alerts.push(v),
    setTimeout: () => 0, clearTimeout() {}, localStorage: { getItem: () => null, setItem() {} }, navigator: {} });
  // the beta console: its own two tabs ask the server too (正式版 only says they are not here)
  window.st.me = { env: 'beta', role: 'admin', site: 'flow.jasa.hk' };
  const main = () => document.getElementById('main');
  return { ...window, calls, alerts, location, main };
}

const TABS = fixture().tabs.filter(tab => tab !== 'learners' && tab !== 'classes');  // test_admin_drawer.mjs has those two
const locked = f => /管理员权限/.test(f.main().innerHTML);

test('there are the tabs this file is about', () => assert.ok(TABS.length >= 21, TABS.join()));

for (const status of [401, 403]) {
  test(status + ' on any tab locks the page, and answers still on the way paint nothing', async () => {
    for (const tab of TABS) {
      const f = fixture();
      f.go(tab);
      const sent = f.calls.length;
      assert.ok(sent, tab + ' asks the server');
      await f.calls[0].reply({ error: 'denied' }, false, status);
      for (const call of f.calls.slice(1)) await call.reply(any);
      assert.ok(locked(f), tab);
      assert.equal(f.st.denied, true, tab);
      const shown = f.main().innerHTML, count = f.calls.length;
      f.go(tab);
      assert.equal(f.calls.length, count, tab + ' asks nothing more');
      assert.equal(f.main().innerHTML, shown, tab);
    }
  });
}

async function answerAll(f, from, data, ok) {
  for (let i = from; i < f.calls.length; i++) await f.calls[i].reply(data, ok);  // a view may ask again after its first answer
}

test('a late answer for a tab left behind paints nothing', async () => {
  for (const tab of TABS) for (const ok of [true, false]) {
    const f = fixture();
    f.go(tab);
    f.st.tab = 'somewhere else';
    f.main().innerHTML = 'the page now';
    await answerAll(f, 0, ok ? any : { error: 'late' }, ok);
    assert.equal(f.main().innerHTML, 'the page now', tab + (ok ? '' : ' (a failure)'));
  }
});

test('of two paintings of one tab (another filter, another page) only the later one writes', async () => {
  for (const tab of TABS) for (const ok of [true, false]) {
    const f = fixture();
    f.go(tab);
    const older = f.calls.length;
    f.go(tab);
    const both = f.calls.length;
    f.main().innerHTML = 'the newer painting';
    for (let i = 0; i < older; i++) await f.calls[i].reply(ok ? any : { error: 'late' }, ok);
    assert.equal(f.main().innerHTML, 'the newer painting', tab);
    assert.equal(f.calls.length, both, tab + ': the older one asks nothing further');
  }
});

test('the current answer does paint (so the two tests above mean something)', async () => {
  const painted = [];
  for (const tab of TABS) {
    const f = fixture();
    f.go(tab);
    f.main().innerHTML = '';
    await answerAll(f, 0, any, true);
    if (f.main().innerHTML && !/没有启动管理端口/.test(f.main().innerHTML)) painted.push(tab);
  }
  assert.equal(TABS.filter(tab => !painted.includes(tab)).join(), "");
});

for (const status of [401, 403]) {
  test(status + ' on an operation from a tab locks the page without offering a retry', async () => {
    const f = fixture();
    f.st.tab = 'content';
    f.main().innerHTML = 'personal data on screen';
    const button = {};
    f.busy(button, f.post('/material/hide', {})).catch(() => {});
    await f.calls[0].reply({ error: 'denied' }, false, status);
    assert.ok(locked(f));
    assert.deepEqual(f.alerts, []);
  });
}

test('a missing POST marker on a tab is an operation error, not loss of the session', async () => {
  const f = fixture();
  f.busy({}, f.post('/material/hide', {})).catch(() => {});
  await f.calls[0].reply({ error: '缺少请求标记' }, false, 403);
  assert.equal(f.st.denied, undefined);
  assert.deepEqual(f.alerts, ['缺少请求标记']);
});

test('只看数据 typing the address of a manager tab lands on 概览', () => {
  for (const tab of ['extras', 'images', 'lookups', 'feedback', 'responses']) {
    const f = fixture();
    f.st.me.role = 'viewer';
    f.location.hash = '#' + tab;
    f.route();
    assert.equal(f.st.tab, 'overview', tab);
    assert.match(f.calls[0].url, /\/overview$/);
  }
});
