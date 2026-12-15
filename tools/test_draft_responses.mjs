// node --test tools/test_draft_responses.mjs — real page handlers, local drafts and deferred replies.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = name => readFileSync(new URL('../flow/public/src/next/' + name + '.js', import.meta.url), 'utf8');
const routes = { radar: 'radar/test/writing', feedback: 'feedback', recite: 'recite/new' };
async function open(page) {
  const nodes = {}, store = new Map(), posts = [], messages = [];
  const el = id => nodes[id] ||= { value: '', innerHTML: '', dataset: {}, isConnected: true, setAttribute() {}, querySelectorAll: () => [] };
  const view = el('view'), paper = el('pack');
  paper.dataset.pack = 'p1';
  view.querySelector = s => el(s.slice(1));
  view.querySelectorAll = s => s === '[data-pack]' ? [paper] : [];
  el('rcMine').hidden = true;
  const e = {
    document: { getElementById: el, querySelector: () => null, querySelectorAll: () => [] }, view,
    routeTurn: 1, location: { hash: '#/' + routes[page] }, S: { user: { id: 1 } },
    snapOwner: () => 'u' + e.S.user.id, load: k => store.get(k), save: (k, v) => v ? store.set(k, v) : store.delete(k),
    localKey: k => k, localStorage: { getItem: k => store.has(k) ? JSON.stringify(store.get(k)) : null, removeItem: k => store.delete(k) },
    CSS: { escape: String }, zhEn: s => s, esc: String, listJoin: a => a.join(', '), toast: s => messages.push(s),
    BETA: false, navigator: {}, innerWidth: 390, innerHeight: 844, devicePixelRatio: 1, matchMedia: () => ({}),
    STANDALONE: () => false, IN_WECHAT: false, ERRS: [], rid: () => 'id', sameRid: () => 'id', doneRing: '', aiScoreNote: () => '',
    requestAnimationFrame() {}, refreshHome: async () => {},
    api(path, body) {
      if (!body) return Promise.resolve({ question: 'Why?', items: [{ id: 'p1', title: 'Paper' }] });
      posts.push({ path, body });
      return new Promise((resolve, reject) => { e.ok = () => resolve({ id: 42, result: { scores: {} } }); e.fail = () => reject(Error('retry')); });
    },
  };
  vm.runInNewContext([source('08-drafts').split('function draftClearAll')[0], source('48-radar'), source('53-recite'), source('83-feedback')].join('\n'), e);
  const [id, btn] = { radar: ['aText', 'aGo'], feedback: ['fbText', 'fbSend'], recite: ['rcText', 'rcGo'] }[page];
  if (page === 'radar') await e.assessJudged('writing');
  if (page === 'feedback') await e.feedbackView();
  if (page === 'recite') await e.reciteNew(false, e.location.hash);
  const input = el(id), key = view.innerHTML.match(/data-draft="([^"]+)"/)[1];
  input.dataset.draft = key;
  const slot = 'flow-next-draft-box-u1:' + key;
  let at = 0;
  const edit = v => { input.value = v; store.set(slot, { v, who: e.snapOwner(), at: ++at }); };
  const submit = () => page === 'feedback' ? el('fbForm').onsubmit({ preventDefault() {} }) : el(btn).onclick();
  edit('My original answer has more than sixty characters so it can be used for reciting.');
  return { e, view, nodes, posts, messages, input, edit, submit, go: el(btn), draft: () => store.get(slot) };
}

for (const page of Object.keys(routes)) {
  test(page + ' clears only a successful unmodified draft and ignores double submit', async () => {
    const f = await open(page), sent = f.submit();
    f.submit();
    assert.equal(f.posts.length, 1);
    f.e.ok(); await sent;
    assert.equal(f.draft(), undefined);
    if (page === 'recite') assert.equal(f.e.location.hash, '#/recite/42');
    else assert.doesNotMatch(f.view.innerHTML, /data-draft=/);
  });
  test(page + ' preserves edits, keeps the input on screen and allows retry after failure', async () => {
    const f = await open(page), sent = f.submit(), form = f.view.innerHTML;
    f.edit('A new draft that should still be available for the user after this request.');
    f.e.ok(); await sent;
    assert.equal(f.draft()?.v, f.input.value);
    assert.equal(f.view.innerHTML, form);
    if (page === 'radar') assert.match(f.nodes.aOut.innerHTML, /测评结果/);
    assert.equal(f.e.location.hash, '#/' + routes[page]);
    assert.equal(f.go.disabled, false);
    const retry = f.submit(); f.e.fail(); await retry;
    assert.equal(f.draft()?.v, f.input.value);
    assert.equal(f.go.disabled, false);
  });
  test(page + ' drops late errors after navigation', async () => {
    const f = await open(page), sent = f.submit();
    f.e.location.hash = '#/';
    f.e.fail(); await sent;
    assert.equal(f.draft()?.v, f.input.value);
    assert.deepEqual(f.messages, []);
    assert.equal(f.nodes.fbErr?.textContent ?? f.nodes.rcErr?.textContent ?? '', '');
  });
  for (const change of ['owner', 'remount', 'other tab']) test(page + ' ignores stale draft after ' + change, async () => {
    const f = await open(page), sent = f.submit(), form = f.view.innerHTML;
    if (change === 'owner') f.e.S.user.id = 2;
    if (change === 'remount') {
      f.e.routeTurn++;
      Object.values(f.nodes).forEach(n => { n.isConnected = false; });
    }
    // Same text, newer saved version.
    f.edit(f.input.value);
    f.e.ok(); await sent;
    assert.equal(f.draft()?.at, 2);
    if (change !== 'other tab') {
      assert.equal(f.view.innerHTML, form);
      assert.equal(f.e.location.hash, '#/' + routes[page]);
    }
  });
}

test('switching from an imported paper back to pasted text never clears the unsent paste', async () => {
  const f = await open('recite');
  f.nodes.rcMineBtn.onclick(); f.nodes.pack.onclick();
  const sent = f.submit();
  assert.equal(f.posts[0].body.pack, 'p1');
  f.nodes.rcMineBtn.onclick();
  f.e.ok(); await sent;
  assert.equal(f.draft()?.v, f.input.value);
  assert.equal(f.e.location.hash, '#/recite/new');
});
