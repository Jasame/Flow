// Run the shipped drawer against manually released responses, without an admin server.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../xmc-admin/admin.js', import.meta.url), 'utf8')
  .replace('whoAmI().then(route);', 'window.identity = whoAmI; window.list = () => { ST.tab = "learners"; return learnersView(); }; window.openClass = openClass; window.openLearner = openLearner; window.closeDrawer = closeDrawer;');
const tick = () => new Promise(resolve => setImmediate(resolve));

function fixture() {
  const calls = [], alerts = [], controls = {}, fields = {};
  const drawer = {
    dataset: { set uid(v) { this.id = String(v); }, get uid() { return this.id; } }, hidden: true,
    querySelector(key) { return controls[key] ??= { focus() {} }; },
    set innerHTML(html) {
      this.html = html;
      for (const key of ['voiceDaily', 'voiceImports', 'voiceWhy', 'voiceQuota', 'qtF', 'qtMode', 'qtVal', 'qtDays', 'qtWhy', 'qtClear', 'clName']) {
        const input = html.match(new RegExp('id="' + key + '"[^>]*'));
        const value = input?.[0].match(/value="([^"]*)"/)?.[1] || '';
        const button = {};
        fields[key] = input && { value, valueAsNumber: Number(value), querySelector: () => button };
      }
    },
  };
  fields.drawer = drawer;
  const document = { body: { style: {} }, addEventListener() {}, getElementById: id => Object.hasOwn(fields, id) ? fields[id] : (fields[id] = {}) };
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
    ai: { days: [], kinds: [], quota: { override: { daily: 10 }, voice: { override: { daily, imports: null } } } },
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

async function aiForm(clear) {
  const f = fixture();
  f.openLearner('1');
  await f.calls[0].reply(f.detail(1));
  const { qtMode, qtDays, qtVal, qtWhy, qtF, qtClear } = f.fields;
  qtMode.value = 'factor';
  qtVal.value = '1.5';
  qtDays.value = '0';
  qtWhy.value = ' test ';
  const save = () => qtF.onsubmit({ preventDefault() {} });
  return { ...f, run: clear ? qtClear.onclick : save, other: clear ? save : qtClear.onclick };
}

for (const clear of [false, true]) {
  const action = clear ? 'clear' : 'save';
  test(action + ' AI quota excludes concurrent changes, retries unconfirmed writes and reloads only detail', async () => {
    const f = await aiForm(clear);
    f.run();
    f.run();
    f.other();
    f.submit();
    assert.equal(f.calls.length, 2);
    assert.ok(f.calls[1].url.endsWith('/learner/ai-quota' + (clear ? '/clear' : '')));
    assert.deepEqual(f.calls[1].body, clear ? { id: 1 } : { id: 1, mode: 'factor', value: 1.5, days: 0, reason: 'test' });
    await f.calls[1].reply({});
    assert.match(f.alerts[0], /student1.*AI 额度.*未确认/);
    assert.equal(f.fields.qtWhy.value, ' test ');
    assert.equal(f.fields.qtF.querySelector('button').disabled, false);
    assert.equal(f.fields.qtClear.disabled, false);
    f.run();
    assert.deepEqual(f.calls[2].body, f.calls[1].body);
    await f.calls[2].reply({ ok: true });
    await f.calls[3].reply({ error: 'read failure' }, false);
    assert.match(f.drawer.html, clear ? /student1.*已恢复普通 AI 额度.*刷新.*失败/ : /student1.*AI 额度已保存.*刷新.*失败/);
    f.controls['[data-reload]'].onclick();
    assert.equal(f.calls[4].body, undefined);
    assert.match(f.calls[4].url, /learner\?id=1$/);
  });

  test(action + ' AI quota closes on current permission loss only', async () => {
    for (const status of [401, 403]) {
      const f = await aiForm(clear);
      f.run();
      await f.calls[1].reply(status === 401 ? undefined : { error: 'denied' }, false, status);
      assert.equal(f.drawer.hidden, true);
      assert.equal(f.fields.reloaded, true);
      assert.match(f.alerts[0], /管理员权限/);
    }
  });

  test(action + ' AI quota ignores late responses and stale controls', async () => {
    for (const next of [null, 1, 2]) for (const status of [200, 403, 500]) {
      const f = await aiForm(clear);
      f.run();
      f.closeDrawer();
      if (next) {
        f.openLearner(String(next));
        await f.calls[2].reply(f.detail(next));
        f.fields.qtWhy.value = 'draft';
      }
      await f.calls[1].reply({ ok: status === 200 }, status === 200, status);
      f.run();
      assert.equal(f.calls.length, next ? 3 : 2);
      assert.equal(f.drawer.hidden, !next);
      if (next) assert.equal(f.fields.qtWhy.value, 'draft');
      assert.deepEqual(f.alerts, []);
      assert.equal(f.fields.reloaded, undefined);
    }
  });
}

test('first AI pause works without a clear button and waits for a pending voice save', async () => {
  const f = fixture();
  f.openLearner('1');
  const detail = f.detail(1);
  delete detail.ai.quota.override;
  await f.calls[0].reply(detail);
  const { qtF, qtClear, qtMode, qtDays, qtWhy } = f.fields;
  assert.ok(!qtClear);
  qtMode.value = 'pause';
  qtDays.value = '7';
  qtWhy.value = 'test';
  const pause = () => qtF.onsubmit({ preventDefault() {} });
  f.submit();
  pause();
  assert.equal(f.calls.length, 2);
  await f.calls[1].reply({ error: 'offline' }, false);
  pause();
  assert.deepEqual(f.calls[2].body, { id: 1, mode: 'pause', value: null, days: 7, reason: 'test' });
  await f.calls[2].reply({ ok: true });
  await f.calls[3].reply(f.detail(1));
  assert.ok(f.fields.qtClear);
});

for (const status of [401, 403]) {
  test(status + ' blocks re-entry until a fresh document, including a delayed reload', async () => {
    for (const source of ['save', 'list', 'readback', 'identity']) {
      const f = await aiForm(false);
      const oldVoice = f.fields.voiceQuota.onsubmit;
      if (source === 'list') f.list();
      else if (source === 'identity') f.identity();
      else f.run();
      if (source === 'readback') await f.calls[1].reply({ ok: true });
      await f.calls.at(-1).reply(status === 401 ? undefined : { error: 'denied' }, false, status);
      const count = f.calls.length;
      f.run();
      f.other();
      oldVoice({ preventDefault() {} });
      f.openLearner('1');
      f.openLearner('2');
      assert.equal(f.calls.length, count, source);
      assert.equal(f.drawer.hidden, true, source);
      assert.doesNotMatch(f.drawer.html, /student1|voiceQuota|qtClear/);
      assert.match(f.fields.main.innerHTML, /管理员权限/);
      if (source === 'readback') assert.match(f.fields.main.innerHTML, /已保存/);
    }
    const fresh = await aiForm(false);
    fresh.run();
    assert.equal(fresh.calls.length, 2);
  });

  test(status + ' list denial invalidates pending learner detail', async () => {
    const f = fixture();
    f.list();
    f.openLearner('1');
    await f.calls[0].reply(null, false, status);
    await f.calls[1].reply(f.detail(1));
    assert.equal(f.drawer.hidden, true);
    assert.ok(!f.fields.qtF);
  });
}

test('obsolete list denial cannot revoke a newer view and ordinary detail failure permits retry', async () => {
  const f = fixture();
  f.list();
  f.list();
  f.openLearner('2');
  await f.calls[2].reply({ error: 'temporary' }, false, 500);
  f.controls['[data-reload]'].onclick();
  await f.calls[3].reply(f.detail(2));
  await f.calls[0].reply({ error: 'old denial' }, false, 403);
  f.submit();
  assert.equal(f.calls[4].body.id, 2);
  assert.equal(f.fields.reloaded, undefined);
});

for (const status of [401, 403]) {
  test(status + ' current learner action or class denial blocks both drawer types', async () => {
    for (const target of ['signout', 'class', 'rename']) {
      const f = fixture();
      if (target === 'signout') {
        f.openLearner('1');
        const d = f.detail(1);
        d.account.sessions = 1;
        await f.calls[0].reply(d);
        f.controls['[data-act="signout"]'].onclick();
      } else {
        f.openClass('1');
        if (target === 'rename') {
          await f.calls[0].reply({ id: 1, name: 'old', weeks: [], log: [] });
          f.fields.clName.value = 'new';
          f.controls['[data-act="rename"]'].onclick();
        }
      }
      await f.calls.at(-1).reply(status === 401 ? undefined : { error: 'denied' }, false, status);
      const n = f.calls.length;
      f.openLearner('2');
      f.openClass('2');
      assert.equal(f.calls.length, n, target);
      assert.equal(f.drawer.hidden, true);
      assert.match(f.fields.main.innerHTML, /管理员权限/);
    }
  });

  test(status + ' stale learner action and class detail leave the new drawer usable', async () => {
    for (const target of ['signout', 'class']) {
      const f = fixture();
      if (target === 'signout') {
        f.openLearner('1');
        await f.calls[0].reply(f.detail(1));
        f.controls['[data-act="signout"]'].onclick();
      } else f.openClass('1');
      const old = f.calls.at(-1);
      f.openLearner('2');
      await f.calls.at(-1).reply(f.detail(2));
      await old.reply({error: 'denied'}, false, status);
      f.submit();
      assert.equal(f.calls.at(-1).body.id, 2);
      assert.deepEqual(f.alerts, []);
    }
  });
}

test('a missing POST marker is an operation error, not loss of the session', async () => {
  const f = await aiForm(false);
  f.run();
  await f.calls[1].reply({ error: '缺少请求标记' }, false, 403);
  assert.equal(f.fields.reloaded, undefined);
  assert.equal(f.drawer.hidden, false);
  assert.match(f.alerts[0], /缺少请求标记/);
  f.run();
  assert.equal(f.calls.length, 3);
});

test('operation-only failures permit retry and only current success refreshes the learner', async () => {
  const f = fixture();
  f.openLearner('1');
  await f.calls[0].reply(f.detail(1));
  const signout = f.controls['[data-act="signout"]'].onclick;
  signout();
  await f.calls[1].reply({ error: '缺少请求标记' }, false, 403);
  assert.match(f.alerts[0], /缺少请求标记/);
  signout();
  await f.calls[2].reply({ sessions_ended: 2 });
  assert.match(f.alerts[1], /已退出 2/);
  assert.match(f.calls[3].url, /learner\?id=1$/);
  signout();
  assert.equal(f.calls.length, 4);
});

test('late action success cannot display a previous learner’s result in a new drawer', async () => {
  for (const action of ['reset', 'signout']) {
    const f = fixture();
    f.openLearner('1');
    await f.calls[0].reply(f.detail(1));
    f.controls['[data-act="' + action + '"]'].onclick();
    f.openLearner('2');
    await f.calls[2].reply(f.detail(2));
    await f.calls[1].reply({ link: 'synthetic', sessions_ended: 1 });
    assert.equal(f.fields.drOut, undefined);
    assert.deepEqual(f.alerts, []);
    assert.equal(f.calls.length, 3);
  }
});
