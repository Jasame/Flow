import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import vm from 'node:vm';

// The front end's own look-up (00-i18n.js) over its own tables.
const dir = new URL('../flow/public/src/next/', import.meta.url);
const source = name => readFileSync(new URL(name, dir), 'utf8');
const core = source('00-i18n.js');
const part = core.slice(core.indexOf('function enTable'), core.indexOf('const enSkip') > 0 ? core.indexOf('const enSkip') : core.length);
const ctx = {};
vm.runInNewContext(part + readdirSync(dir).filter(f => /^01-en-.*\.js$/.test(f)).sort().map(source).join('\n') + ';this.look = enLookup;', ctx);

test('pieces found by the 2026-12-15 audit have English', () => {
  for (const [zh, en] of [
    ['建议：', 'Tip: '],
    ['每天 10 个新词 · 预计 3月4日学完 · 跳过 20 个常用词 · 目标记住率 90%', /20 common words skipped/],
    ['「备考专四」的里程碑：近 60 天听写 3 段、每段八成以上，现在 2 段。', 'TEM-4 milestone: 3 passages at 80% or better in 60 days; you have 2.'],
    ['口语对话', 'Conversation'],
    ['听写的三级', 'Three dictation levels'], ['听到的词', 'The word you heard'], ['听到的内容', 'What you heard'],
    ['这周，第 2 个', 'This week, position 2'],
    ['搜单词、意思（按 / 跳到这里）', 'Search words or meanings (press / to jump here)'],
  ]) {
    const got = ctx.look(zh);
    if (en instanceof RegExp) assert.match(String(got), en, zh); else assert.equal(got, en, zh);
  }
});
test('the delete-word confirm goes through the table', () => {
  assert.match(source('50-words.js'), /confirm\(zhEn\('删除这个词和它的复习记录？'\)\)/);
  assert.ok(ctx.look('删除这个词和它的复习记录？'));
});
