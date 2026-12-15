import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = name => readFileSync(new URL('../flow/public/src/next/' + name + '.js', import.meta.url), 'utf8');
function part(src, start, end) {
  const i = src.indexOf(start), j = src.indexOf(end, i);
  assert.ok(i >= 0 && j > i, start);
  return src.slice(i, j);
}
const review = source('60-review');
const { pairs, key, rate, front, wordDiff } = vm.runInNewContext([
  part(source('50-words'), 'function cuePattern', 'function definitionHTML'),
  part(review, 'const SPELLING_PAIRS', 'async function reviewView'),
  'function rate(text, v) { const c = {text}, t0 = 0;',
  part(review, 'function spellResult(v)', 'wrongHere = '),  // up to the line after the rating (spellRating since 12-15)
  'return r; } return spellResult(v); }',
  'function front(c) { const pattern = false;',
  part(review, "const re = c.mode === 'recognize'", 'if (!sent &&'),
  'return [sent, cue.meaning, cue.meaning_en].join(" "); }',
  part(source('21-study-listen'), 'function wordDiff', 'const wordsHTML'),
  '({pairs: SPELLING_PAIRS, key: spellingKey, rate, front, wordDiff})',
].join('\n'), { esc: String, zhEn: s => s });

test('exact pairs work both ways, before edit distance', () => {
  for (const [uk, us] of pairs) {
    assert.equal(rate(uk, us.toUpperCase()), 'good', uk);
    assert.equal(rate(us, uk), 'good', us);
    assert.equal(key(uk), key(us));
  }
  for (const [uk, us] of [['colour', 'color'], ['centre', 'center'], ['organise', 'organize'], ['travelling', 'traveling']])
    assert.equal(rate(uk, us), 'good');
});

test('keep wrong forms, homophones, sense-dependent words and near misses distinct', () => {
  for (const [a, b] of [['colour', 'colors'], ['centre', 'centers'], ['organise', 'organized'],
    ['travelling', 'traveled'], ['analyses', 'analyzes'], ['meter', 'metre'], ['check', 'cheque'],
    ['program', 'programme'], ['practice', 'practise'], ['story', 'storey'], ['tire', 'tyre'],
    ['their', 'there'], ['advice', 'advise'], ['colour', 'color blue']]) {
    assert.notEqual(key(a), key(b));
    assert.notEqual(rate(a, b), 'good', a);
  }
  assert.equal(rate('colour', 'colur'), 'hard');
  assert.equal(rate('centre', ''), 'again');
  assert.equal(rate('centre', 'CENTRE'), 'good');
});

test('no alternate spelling on the spelling front, including example forms', () => {
  for (const text of ['centre', 'center']) {
    const c = { mode: 'spell', text, context: 'Town centre and town CENTER.',
      meaning: '中心 (centre)', meaning_en: 'a center', examples: [{ form: 'centred', text: 'Centered and centred.' }] };
    const original = structuredClone(c);
    const shown = front(c);
    assert.doesNotMatch(shown, /centre|center/i);
    assert.match(shown, /Town/);
    assert.deepEqual(c, original);
    assert.doesNotMatch(front({ ...c, context: '' }), /centre|center/i);
  }
});

test('sentence dictation aligns equivalent spellings without changing the original words', () => {
  for (const [a, b] of pairs) {
    for (const [target, typed] of [[a, b], [b, a]]) {
      const words = wordDiff('a ' + target + ' today', 'a ' + typed.toUpperCase() + ' today');
      assert.equal(words.map(w => w.w).join(' '), 'a ' + target + ' today');
      assert.ok(words.every(w => w.ok), typed);
    }
  }
  const mixed = wordDiff('the colour centre sees a check', 'the color centres sees a cheque');
  assert.deepEqual(Array.from(mixed, w => w.ok), [true, true, false, true, true, false]);
});
