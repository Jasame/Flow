// Run the shipped drawer against manually released responses, without an admin server.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../xmc-admin/admin.js', import.meta.url), 'utf8')
  .replace('whoAmI().then(route);', 'window.openClass = openClass; window.openLearner = openLearner; window.closeDrawer = closeDrawer;');
const tick = () => new Promise(resolve => setImmediate(resolve));

function fixture() {
  const calls = [], alerts = [], controls = {}, fields = {};
  const drawer = {
    dataset: { set uid(v) { this.id = String(v); }, get uid() { return this.id; } }, hidden: true,
    querySelector(key) { return controls[key] ??= { focus() {} }; },
    set innerHTML(html) {
      this.html = html;
      for (const key of ['voiceDaily', 'voiceImports', 'voiceWhy', 'voiceQuota']) {
        const input = html.match(new RegExp('id="' + key + '"[^>]*'));
        const value = input?.[0].match(/value="([^"]*)"/)?.[1] || '';
        const button = {};
        fields[key] = input && { value, valueAsNumber: Number(value), querySelector: () => button };
      }
    },
  };
  fields.drawer = drawer;
  const document = { body: { style: {} }, addEventListener() {}, getElementById: id => fields[id] ??= {} };
  const window = { confirm: () => true, addEventListener() {} };
  const fetch = (url, options) => new Promise(resolve => {
    calls.push({
      url, body: options.body && JSON.parse(options.body),
      async reply(data, ok = true, status = ok ? 200 : 500) {
        resolve({ ok, status, json: async () => { if (data === undefined) throw new SyntaxError(); return data; } });
        await tick();
      },
    });
  });
  vm.runInNewContext(source, { document, window, fetch, location: { pathname: '/flow/', reload() { fields.reloaded = true; } }, alert: v => alerts.push(v) });
  const detail = (id, daily = 0) => ({
    account: { id, username: 'student' + id }, study: { calendar: [] }, materials: [], exams: [], feedback: [], log: [],
    ai: { days: [], kinds: [], quota: { voice: { override: { daily, imports: null } } } },
  });
  function submit() {
    fields.voiceWhy.value = 'test';
    fields.voiceQuota.onsubmit({ preventDefault() {} });
  }
  return { ...window, calls, alerts, controls, fields, drawer, detail, submit };
}

test('late detail success and failure cannot overwrite a different or reopened learner', async () => {
  for (const id of [1, 2]) for (const ok of [true, false]) {
    const f = fixture();
    f.openLearner('1');
    f.closeDrawer();
    f.openLearner(String(id));
    await f.calls[1].reply(f.detail(id, 205));
    await f.calls[0].reply(ok ? f.detail(1, 160) : { error: 'late' }, ok);
    assert.equal(f.fields.voiceDaily.value, '205');
    f.submit();
    assert.equal(f.calls[2].body.id, id);
  }
});

test('late save cannot reopen a closed drawer, replace another form or alert its owner', async () => {
  for (const next of [null, 2, 1]) for (const ok of [true, false]) {
    const f = fixture();
    f.openLearner('1');
    await f.calls[0].reply(f.detail(1));
    f.submit();
    f.closeDrawer();
    if (next) {
      f.openLearner(String(next));
      await f.calls[2].reply(f.detail(next, 205));
    }
    await f.calls[1].reply(ok ? { ok } : { error: 'late' }, ok);
    assert.equal(f.drawer.hidden, !next);
    if (next) assert.equal(f.fields.voiceDaily.value, '205');
    assert.equal(f.calls.length, next ? 3 : 2);
    assert.deepEqual(f.alerts, []);
  }
});

test('zero and blank survive rejection, duplicate submit is ignored and refresh retries only GET', async () => {
  const f = fixture();
  f.openLearner('1');
  await f.calls[0].reply(f.detail(1));
  f.submit();
  f.submit();
  assert.equal(f.calls.length, 2);
  assert.deepEqual(f.calls[1].body, { id: 1, daily: 0, imports: null, reason: 'test' });
  await f.calls[1].reply({ error: 'denied' }, false);
  assert.match(f.alerts[0], /student1.*未确认.*denied/);
  assert.equal(f.fields.voiceWhy.value, 'test');
  assert.equal(f.fields.voiceQuota.querySelector('button').disabled, false);
  f.submit();
  assert.deepEqual(f.calls[2].body, f.calls[1].body);
  await f.calls[2].reply({ ok: true });
  await f.calls[3].reply({ error: 'read failure' }, false);
  assert.match(f.drawer.html, /student1.*已保存.*刷新.*失败/);
  f.controls['[data-reload]'].onclick();
  assert.equal(f.calls[4].body, undefined);
  assert.match(f.calls[4].url, /learner\?id=1$/);
  await f.calls[4].reply(f.detail(1));
  assert.equal(f.fields.voiceDaily.value, '0');
  assert.equal(f.fields.voiceWhy.value, '');
});

test('a late class response cannot replace a learner in the shared drawer', async () => {
  for (const ok of [true, false]) {
    const f = fixture();
    f.openClass('1');
    f.openLearner('2');
    await f.calls[1].reply(f.detail(2, 205));
    await f.calls[0].reply(ok ? { id: 1, name: 'late', weeks: [], log: [] } : { error: 'late' }, ok);
    assert.equal(f.fields.voiceDaily?.value, '205');
    f.submit();
    assert.equal(f.calls[2].body.id, 2);
  }
});

for (const body of [undefined, {error:'denied'}]) test('lost quota permission (' + (body ? 'JSON' : 'HTML') + ') closes the stale form and asks to recheck identity', async () => {
  const f = fixture();
  f.openLearner('1');
  await f.calls[0].reply(f.detail(1));
  f.submit();
  await f.calls[1].reply(body, false, 403);
  assert.equal(f.drawer.hidden, true);
  assert.equal(f.fields.reloaded, true);
  assert.match(f.alerts[0], /管理员权限/);
  assert.doesNotMatch(f.alerts[0], /重试/);
});
