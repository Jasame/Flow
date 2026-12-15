"""看中文 (31-ex-zh.js) on AI text outside the result pages: 练习记录, 查词's AI explanations, the level test's correction
reasons, a dialog's hint. English on an English page is marked; a Chinese page, and Chinese kept from one, stay plain."""
import json, shutil, subprocess, unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next'


def src(name):
    return (SRC / name).read_text(encoding='utf-8')


def cut(name, head, tail='\n  }\n'):
    s = src(name)
    a = s.index(head)
    return s[a:s.index(tail, a) + len(tail)]


def node(lang, body):
    if not shutil.which('node'):
        raise unittest.SkipTest('no node')
    ex = src('31-ex-zh.js')
    helpers = ex[ex.index('  const exEn = '):ex.index('  const exZhLines = ')]
    js = (f'const uiLang = () => {json.dumps(lang)}, ZH_CHAR = /[\\u3400-\\u9fff]/, esc = s => String(s);\n' + helpers
          + '(async () => {' + body + '})();')
    return json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)


def record(lang, rec):
    stubs = ('const view = { innerHTML: "", querySelectorAll: () => [] }, document = { getElementById: () => null };\n'
             'const api = async () => (' + json.dumps(rec, ensure_ascii=False) + ');\n'
             'const aiMark = () => "", histDate = () => "", redoOffer = () => {}, redoSayOffer = () => {};\n'
             'const HIST_KEEP = "", HIST_MARK = "", HIST_GO = "", HIST_DOWN = "", IELTS_TM = "";\n')
    return node(lang, stubs + cut('86-history.js', '  async function historyRecord(id)')
                + 'await historyRecord("j1"); console.log(JSON.stringify(view.innerHTML));')


def feedback(zh=False):
    t = (lambda s: '中文讲解 ' + s) if zh else (lambda s: s)
    return {'id': 'j1', 'kind': 'dialog', 'label': 'x', 'day': '2026-12-01', 'again': '#/speak', 'lang': 'zh' if zh else 'en',
            'result': {'summary': t('sum'), 'strength': t('strong'), 'next': [t('nxt')], 'points': [{'point': t('pnt'), 'covered': True}],
                       'fixes': [{'from': 'a', 'to': 'b', 'why': t('why')}], 'better': [{'to': 'c', 'why': t('better')}],
                       'versions': [{'text': 'd', 'why': t('version')}]}}


class HistoryTests(unittest.TestCase):
    def test_english_feedback_is_one_block_with_its_lines_marked(self):
        h = record('en', feedback())
        for t in ('sum', 'strong', 'nxt', 'pnt', 'why', 'better', 'version'):
            self.assertIn(f'<span data-ex>{t}</span>', h)
        self.assertEqual(h.count('data-ex-block'), 1)
        self.assertLess(h.index('data-ex-block'), h.index('hist-main'))  # 再练一次 after the block and its button

    def test_a_chinese_record_and_a_chinese_page_are_plain(self):
        for h in (record('en', feedback(zh=True)), record('zh', feedback())):
            self.assertNotIn('data-ex', h)

    def test_read_aloud_and_two_lines_notes(self):
        base = {'id': 'j1', 'label': 'x', 'day': '2026-12-01', 'result': {}, 'lang': 'en'}
        h = record('en', {**base, 'kind': 'shadow', 'items': [{'sentence': 'Go.', 'sounds': [{'word': 'Go', 'sound': '/g/', 'note': 'soft'}], 'tip': 'slow down'}]})
        self.assertIn('/g/：<span data-ex>soft</span>', h); self.assertIn('<span data-ex>slow down</span>', h)
        h = record('en', {**base, 'kind': 'two', 'items': [{'note': 'clear', 'question_zh': '问题', 'question': 'Q?'}]})
        self.assertIn('<span data-ex>clear</span>', h); self.assertIn('<p class="z">问题</p>', h)


class QuotedChineseTests(unittest.TestCase):
    def test_english_that_quotes_chinese_is_marked_and_chinese_that_quotes_english_is_not(self):
        texts = ['Here “打算” is better said with plan to.', '这里应该用 plan to，因为后面接动词', '用 a lot of 更自然', '—', '']
        run = f'console.log(JSON.stringify({json.dumps(texts, ensure_ascii=False)}.map(exEn)));'
        self.assertEqual(node('en', run), [True, False, False, False, False])
        self.assertEqual(node('zh', run), [False] * 5)


class LookupTests(unittest.TestCase):
    def sense(self, lang):
        stubs = ('const S = { user: 1 }, aiMark = () => "", needLogin = () => {}, toast = () => {}, sameRid = () => "ls-1";\n'
                 'const b = {}, box = { innerHTML: "", querySelector: s => s === "#senseAsk" ? b : null };\n'
                 f'const api = async () => ({{ lang: {json.dumps(lang)}, sense: {{ pos: "n.", sense: "meaning", note: "note" }} }});\n')
        return node(lang, stubs + cut('30-lookup.js', '  async function senseAsk(') + 'await senseAsk(box, "w", "s", null); console.log(JSON.stringify(box.innerHTML));')

    def senses(self, lang):
        stubs = ('const box = { innerHTML: "" }, document = { getElementById: () => ({}) }, aiMark = () => "";\n'
                 'const lookupRemember = () => {}, lookupMine = () => "", bindAdd = () => {};\n')
        return node(lang, stubs + cut('51-lookup.js', '  function lookupAi(') + 'lookupAi(box, { q: "w" }, { known: true, senses: ["first"], example: "e" }); console.log(JSON.stringify(box.innerHTML));')

    def test_the_word_in_this_sentence(self):
        h = self.sense('en')
        self.assertIn('data-ex-block', h); self.assertIn('data-ex>meaning</span>', h); self.assertIn('data-ex>note</p>', h); self.assertNotIn('data-zh', h)
        h = self.sense('zh')
        self.assertNotIn('data-ex', h); self.assertIn('<span data-zh>meaning</span>', h)

    def test_a_word_the_dictionary_lacks(self):
        h = self.senses('en')
        self.assertIn('data-ex-block', h); self.assertIn('<div class="lk-senses" data-ex-block><p data-ex>first</p></div>', h)
        h = self.senses('zh')
        self.assertNotIn('data-ex', h); self.assertIn('<div class="lk-senses" data-zh><p>first</p></div>', h)


class HintAndRadarTests(unittest.TestCase):
    def test_a_dialogs_hint(self):
        run = 'console.log(JSON.stringify([exHint("Say why.", "+say"), exHint("说说为什么", "+say")]));'
        self.assertEqual(node('en', run), ['<div data-ex-block><span>提示：<span data-ex>Say why.</span></span>+say</div>', '提示：说说为什么+say'])
        self.assertEqual(node('zh', run)[0], '提示：Say why.+say')
        self.assertIn('exHint(r.hint,', src('46-speak.js'))
        self.assertIn('exHint(x.hint)', src('24-study-output.js'))

    def test_the_level_tests_correction_reasons_are_in_the_block(self):
        detail = cut('48-radar.js', '<div class="stack" data-ex-block>', '`, null, edited')
        self.assertIn('<span class="muted" data-ex>${esc(f.why)}</span>', detail)
        self.assertEqual(detail.count('<div'), detail.count('</div>'))  # the block closes after the corrections


class ButtonPlaceTests(unittest.TestCase):
    def test_a_chats_button_follows_its_last_explanation_and_other_blocks_keep_it_after_them(self):
        # a stand-in DOM: a list of siblings, and the block's explanation lines
        run = """
const list = [], el = name => ({ name, dataset: {}, get previousElementSibling() { return list[list.indexOf(this) - 1] || null; }, classList: { contains: c => c === name }, closest() { return this.line; },
  querySelector: () => ({}), setAttribute() {}, get nextElementSibling() { return list[list.indexOf(this) + 1] || null; },
  insertAdjacentElement(where, x) { if (list.includes(x)) list.splice(list.indexOf(x), 1); list.splice(list.indexOf(this) + (where === 'beforebegin' ? 0 : 1), 0, x); } });
const EXZH_SHOW = '', exZhToggle = () => {}, document = { createElement: () => el('row') };
""" + cut('31-ex-zh.js', '  function exZhRow(block) {') + """
const names = () => list.map(x => x.name).join(' '), out = [];
const fix = (n) => { const f = el(n); f.line = f; return { closest: () => f, f }; };
const lines = [], chat = el('chat'); chat.querySelectorAll = () => lines;
const one = fix('fix1'), two = fix('fix2');
list.push(chat, one.f, el('ai1'));
exZhRow(chat); out.push(names());
lines.push(one); exZhRow(chat); out.push(names());
list.push(two.f, el('ai2')); lines.push(two); exZhRow(chat); exZhRow(chat); out.push(names());
list.length = 0;
const card = el('card'); card.querySelectorAll = () => [one]; list.push(card, el('button'));
exZhRow(card); exZhRow(card); out.push(names());
list.length = 0;
const kept = el('kept'); kept.dataset.exTop = '1'; kept.querySelectorAll = () => [one]; list.push(el('head'), kept, el('again'));
exZhRow(kept); exZhRow(kept); out.push(names());
console.log(JSON.stringify(out));
"""
        self.assertEqual(node('en', run), ['chat row fix1 ai1', 'chat fix1 row ai1', 'chat fix1 ai1 fix2 row ai2', 'card row button', 'head row kept again'])

    def test_a_kept_records_button_is_above_its_feedback(self):
        self.assertEqual(src('86-history.js').count("view.querySelectorAll('[data-ex-block]').forEach(b => { b.dataset.exTop = '1'; })"), 2)  # 写作批改, and the rest

    def test_a_sentences_explanation_has_its_own_block_above_the_pattern_and_close(self):
        js = src('30-lookup.js'); sheet = js[js.index('class="stack explain enter"'):]
        self.assertNotIn('data-ex-block', sheet[:sheet.index('${why.trim()')])
        self.assertLess(sheet.index('data-ex-block>${why}'), sheet.index('可模仿的句型'))
        self.assertLess(sheet.index('data-ex-block>${why}'), sheet.index('data-close>关闭'))

    def test_the_scene_line_and_the_dictionarys_senses_are_each_their_own_piece(self):
        self.assertIn('<div class="scene small"${r.scene ? \' data-ex\' : \'\'}>', src('46-speak.js'))  # the Chinese after the role note too
        self.assertNotIn('<div class="lk-ai stack-s"${', src('51-lookup.js'))  # the button under the senses, not the card's actions


if __name__ == '__main__':
    unittest.main()
