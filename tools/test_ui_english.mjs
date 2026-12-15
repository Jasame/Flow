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

// The lines as the page builds them (00-head.js aiQuotaSeen, aiQuotaLeft, api(); 01-audio-offline.js why()): the resets moved to 00:00
test('every line about a used-up AI allowance has English and says midnight', () => {
  for (const [zh, en] of [
    ['今天的 AI 次数用完了，北京时间 00:00 重置；学材料、背单词和做题照常能用', /^Today's AI requests are used up\. They reset at midnight Beijing time;/],
    ['今天的 30 次 AI 用完了，北京时间 00:00 重置；学材料、背单词和做题照常能用', /^You've used today's 30 AI requests\. They reset at midnight Beijing time;/],
    ['今天的 AI 还剩 5 次，北京时间 00:00 重置', /^5 AI requests left today\. They reset at midnight Beijing time$/],
    ['今天的 AI 用量已满，北京时间 00:00 恢复。', /^Today's AI use is full\. It comes back at midnight Beijing time\.$/],
    ['今天的 AI 用量已满，北京时间 00:00 恢复。学材料、背单词、复习和做题照常能用。', /comes back at midnight Beijing time\. Texts, words, review and exercises still work\.$/],
    ['今天的 AI 用量已满，北京时间 00:00 恢复；新的句子先用浏览器的声音，已经生成过的照常放', /midnight Beijing time\. New sentences use the browser voice for now; ones already made still play$/],
  ]) {
    const got = String(ctx.look(zh));
    assert.match(got, en, zh); assert.doesNotMatch(got, /[{}\u4e00-\u9fff]/, zh);
  }
  // no text of the page, the server or the tables still names the old hour as the learners' reset
  for (const f of readdirSync(dir).filter(f => f.endsWith('.js'))) assert.doesNotMatch(source(f), /北京时间(早上 (8|\{n\}) 点|\s*08:00)/, f);
});
