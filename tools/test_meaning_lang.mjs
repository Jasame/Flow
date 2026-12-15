import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = name => readFileSync(new URL('../flow/public/src/next/' + name + '.js', import.meta.url), 'utf8');
const lookup = source('51-lookup');
const code = lookup.slice(lookup.indexOf('function lookupBrief'), lookup.indexOf('function lookupRecentHTML'));
const row = (lang, x) => vm.runInNewContext(code + ';lookupRow(x)', { x, definitionLang: () => lang, esc: s => s, aiTag: () => '', lookupHref: w => '#/lookup/' + w });

test('a 查词 row follows the meaning language', () => {
  const x = { word: 'abandon', brief: '放弃；抛弃', meaning_en: 'v. leave behind' };
  assert.match(row('zh', x), /<span class="muted small" data-zh>放弃；抛弃<\/span>/);
  assert.doesNotMatch(row('zh', x), /leave behind/);
  assert.doesNotMatch(row('en', x), /放弃/);
  assert.match(row('en', x), /<span lang="en" translate="no">v. leave behind<\/span>/);
  assert.match(row('both', x), /<span data-zh>放弃<\/span> · <span lang="en"/);
  assert.match(row('en', { word: 'abandon', brief: '放弃' }), /data-zh>放弃/);
  assert.match(lookup, /\$\{lookupBrief\(x\)\}<\/a>`\)\.join/);
});
// A Chinese meaning that equals a UI label (开始, 对话, 删除) must not be swapped for that label's English.
test('Chinese meanings stay out of the English table', () => {
  assert.match(source('13-today-views'), /class="btn block rc-opt"[^>]* data-zh>/);
  assert.match(source('13-today-views'), /'<span data-zh>' \+ esc\(\(res && res\.answer\)/);
  assert.match(source('27-walk'), /small\.textContent = n\.small/);
  assert.doesNotMatch(source('27-walk'), /put\('#wkSmall'/);
  assert.match(source('15-today-one'), /<span data-zh>\$\{esc\(w\.meaning\)\}/);
});
