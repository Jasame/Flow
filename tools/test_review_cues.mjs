import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = name => readFileSync(new URL('../flow/public/src/next/' + name + '.js', import.meta.url), 'utf8');
const words = source('50-words'), review = source('60-review');
function part(src, start, end) {
  const a = src.indexOf(start), b = src.indexOf(end, a);
  assert.ok(a >= 0 && b > a, start);
  return src.slice(a, b);
}
// Run the real front rendering and rating through the network/offline fork, stopping before statistics.
async function card(data, offline = false, lang = 'both') {
  const empty = () => '', view = { querySelector: () => ({ classList: { contains: () => false }, querySelector: empty }) }, calls = [], queue = [];
  const item = { id: 1, kind: 'word', mode: 'recall', ...data };
  const ctx = {
    reviewOwner: 1, items: [item], i: 0, view, HERE: '#review', location: { hash: '#review' }, document: {},
    esc: s => s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;'),
    zhEn: (zh, en) => lang === "en" ? en : zh, definitionLang: () => lang, aiTag: () => '[AI]', KNOW: { order: x => x }, actions: x => x,
    wideCard: empty, top: empty, foot: empty, detailed: () => false, wordHTML: () => item.text,
    picHTML: x => x.pic ? '<img alt="' + x.text + '">' : '', picNudgeHTML: empty,
    heldHTML: empty, wordRootsHTML: empty, moreHTML: empty, examplesHTML: x => x.context || '',
    keyHint: empty, picWarm: empty, sayBtn: empty, rid: () => 'op', snapOwner: () => 1,
    peek: null, busy: false, doneIds: new Set(), missed: new Map(), knownRun: 0, left: null,
    api: async (_, body) => { calls.push(body); if (offline) throw { network: true }; },
    OUTBOX: { push: action => queue.push(action.body) },
  };
  await vm.runInNewContext([
    part(words, 'function aiUpto', 'const pct ='),
    part(review, 'async function saveLearningAction', 'async function reviewView'),
    part(review, 'const selfRated =', 'const OUTCOME ='),
    part(review, 'let c, t0', '// wrongHere:'),
    part(review, 'const frameCloze', '// Mistakes come'),
    part(review, 'function ask(quiet)', 'if (m !== \'spell\' && first.veteran'), '}',
    part(review, 'function answerHTML()', 'function detailed()'),
    part(review, 'async function rate(r, ms)', 'tally[r]++'), '} finally {} }',
    'ask(true); view.back = answerHTML(); rate("good", 100);',
  ].join('\n'), ctx);
  assert.equal(calls.length, 1);
  assert.equal(queue.length, Number(offline));
  if (offline) assert.equal(queue[0], calls[0]);
  assert.equal(item.mode, data.mode || 'recall');
  return { html: view.innerHTML, back: view.back, mode: calls[0].mode };
}
const gaps = html => (html.match(/aria-label="空格"/g) || []).length;
for (const mode of ['recall', 'spell']) test('repeated history in ' + mode, async () => {
  const { html } = await card({ mode, text: 'history', context: 'A history student might learn more from a basic coding course than from yet another HISTORY module.' });
  assert.doesNotMatch(html, /history|<img/i);
  assert.equal(gaps(html), 2);
});
test('prefer a single match and skip substrings', async () => {
  const { html } = await card({ text: 'plan', context: 'Plan a plan.', examples: [{ text: 'Planning.', form: 'plan' }, { text: '<One> plan.' }] });
  assert.match(html, /&lt;One&gt;/);
  assert.equal(gaps(html), 1);
});
test('known inflection and lemma are hidden together', async () => {
  const { html } = await card({ text: 'go', examples: [{ form: 'went', text: 'We went, then we go.' }] });
  assert.doesNotMatch(html, /\b(go|went)\b/i);
  assert.equal(gaps(html), 2);
});
test('phrase spacing, punctuation and bilingual gloss', async () => {
  const { html, mode } = await card({ kind: 'phrase', mode: 'cloze', text: 'look after', context: 'Look after cats, LOOK  AFTER dogs.', meaning: '照顾（look after）', meaning_en: 'look after someone' });
  assert.doesNotMatch(html, /look\s+after/i);
  assert.equal(gaps(html), 2);
  assert.equal(mode, 'cloze');
});
for (const offline of [true, false]) test('actual mode, offline=' + offline, async () => {
  assert.equal((await card({ text: 'plan', context: 'Planning.' }, offline)).mode, 'recognize');
  assert.equal((await card({ kind: 'phrase', text: 'take off', mode: 'cloze', meaning: '起飞' }, offline)).mode, 'recall');
  assert.equal((await card({ text: 'plan', mode: 'spell' }, offline)).mode, 'spell');
});
test('a repeated pattern hides both frames, a failed frame falls back', async () => {
  const pattern = { kind: 'phrase', text: 'so … that', mode: 'recall' };
  const { html } = await card({ ...pattern, meaning: '句型｜例：So hot that we left, so cold that we ran.' });
  assert.doesNotMatch(html, /\b(so|that)\b/i);
  assert.equal(gaps(html), 4);
  assert.equal((await card({ ...pattern, meaning: '句型｜例：So hot.' })).mode, 'recognize');
});
test('a gloss containing only the answer cannot support recall', async () => {
  assert.equal((await card({ text: 'history', meaning: 'HISTORY' })).mode, 'recognize');
});
test('English blank label, literal punctuation and original back with picture', async () => {
  const { html, back } = await card({ text: 'C++', context: 'C++ and C++.', pic: true, meaning: '语言', meaning_en: 'Learn C++.' }, true, 'en');
  assert.doesNotMatch(html, /C\+\+|<img/);
  assert.equal((html.match(/aria-label="Blank"/g) || []).length, 2);
  assert.match(back, /<img alt="C\+\+">/);
  assert.match(back, /Learn C\+\+\./);
  assert.match(back, /C\+\+ and C\+\+\./);
});
test('gloss fallback uses the visible language and preserves AI attribution', async () => {
  const item = { text: 'plan', meaning: '计划', meaning_ai: 2, meaning_en: 'Plan' };
  assert.equal((await card(item, false, 'en')).mode, 'recognize');
  const zh = await card(item, false, 'zh');
  assert.equal(zh.mode, 'recall');
  assert.match(zh.html, /计划 \[AI\]/);
  assert.equal((await card({ ...item, meaning: 'Plan', meaning_en: 'a proposal' })).mode, 'recall');
});
// The English definition says the word in other forms: offering, using, reasoning.
for (const [text, meaning_en, hidden] of [
  ['offer', 'the verbal act of offering; an offered price', ['offering', 'offered']],
  ['use', 'the act of using; a user uses it', ['using', 'user', 'uses']],
  ['reason', 'logical reasoning', ['reasoning']],
  ['plan', 'a planned step for planners', ['planned', 'planners']],
  ['study', 'what one studies or has studied', ['studies', 'studied']],
]) for (const mode of ['recall', 'spell']) test('inflected forms in the English definition: ' + text + ' ' + mode, async () => {
  const { html } = await card({ mode, text, meaning: '意思', meaning_en }, false, 'en');
  for (const form of hidden) assert.doesNotMatch(html, new RegExp('\\b' + form + '\\b', 'i'));
  assert.match(html, /___/);
});
