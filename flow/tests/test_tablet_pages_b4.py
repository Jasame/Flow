"""考试做题、雅思写作、口语情景 on a tablet (B9, 2026-12-09; 99-zz-tablet-b4.css, examPaged in 42-exam.js, 46-speak-tablet.js,
49-write-ielts.js): batch 4 of the tablet pages. A phone and a computer with a mouse must not see any of it, so the style
is held to the shell's two widths and to what the scripts set there. tools/ui_test.py's tablet run checks the screens."""
import re, unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next'
CSS = re.sub(r'/\*.*?\*/', '', (SRC / '99-zz-tablet-b4.css').read_text(encoding='utf-8'), flags=re.S)
TOP_TABS = '(min-width:600px) and (max-width:959px) and (max-aspect-ratio:7/4)'
RAIL = '(min-width:960px) and (pointer:coarse)'
# what a rule inside the two widths has to hang on: a class a script sets on a tablet only, or a piece only a tablet shows
HOOKS = ('.exam-paged', 'body.wide-exam', 'body.wide-iw', 'body.wide-iwl', 'body.wide-speak', '.xp-', '.iw-rub', '.sp-side')


def split(css):
    """([(query, body)], what is outside any @media)."""
    blocks, rest, i = [], '', 0
    while True:
        m = re.search(r'@media\s*([^{]*)\{', css[i:])
        if not m:
            return blocks, rest + css[i:]
        rest += css[i:i + m.start()]
        j, depth = i + m.end(), 1
        while depth:
            depth += {'{': 1, '}': -1}.get(css[j], 0); j += 1
        blocks.append((m.group(1).strip(), css[i + m.end():j - 1])); i = j


class TabletBatch4Tests(unittest.TestCase):
    def test_only_the_shells_two_widths(self):
        shell = (SRC / '02-shell.js').read_text(encoding='utf-8')
        self.assertIn(f"const TOP_TABS = matchMedia('{TOP_TABS}')", shell)
        self.assertIn(f"const RAIL = matchMedia('{RAIL}')", shell)
        blocks, _ = split(CSS)
        self.assertGreaterEqual(len(blocks), 6)
        for query, _body in blocks:
            self.assertIn(query, (RAIL, TOP_TABS, RAIL + ',' + TOP_TABS), 'a width the shell does not have')

    def test_outside_them_nothing_is_drawn(self):
        _, rest = split(CSS)
        rules = dict((sel.strip(), body.strip()) for sel, body in re.findall(r'([^{}]+)\{([^{}]*)\}', rest))
        self.assertEqual(rules.pop('.q-ask,.xp-text'), 'display:contents', 'the wrappers are no box of their own on a phone')
        self.assertEqual(rules.pop('.xp-only,.iw-rubric,.sp-only,.sp-side'), 'display:none', 'what only a tablet shows')
        # the gap 之前写过 had from the page (main>*+*) before it was put inside the side column
        self.assertEqual(rules.pop('.iw-side>.hist-host'), 'margin-top:calc(14px*var(--d))')
        self.assertEqual(rules, {}, 'a rule here reaches phones and computers')

    def test_every_rule_hangs_on_what_a_tablet_sets(self):
        for _query, body in split(CSS)[0]:
            for sels, _ in re.findall(r'([^{}]+)\{([^{}]*)\}', body):
                for sel in sels.split(','):
                    self.assertTrue(any(h in sel for h in HOOKS), f'{sel.strip()!r} would style another page')

    def test_the_scripts_ask_the_shell_for_the_width(self):
        for name, fn in (('42-exam.js', 'examPaged'), ('46-speak-tablet.js', 'speakTablet'), ('49-write-ielts.js', 'ieltsWriteView')):
            js = (SRC / name).read_text(encoding='utf-8')
            self.assertIn(fn, js)
            self.assertIn('RAIL.matches', js, name)
            self.assertNotIn('matchMedia(', js, f'{name}: its own query would drift from the shell and the style')
        for name in ('42-exam.js', '46-speak-tablet.js'):
            self.assertIn('TOP_TABS.matches', (SRC / name).read_text(encoding='utf-8'), name)
        self.assertEqual((SRC / '46-speak.js').read_text(encoding='utf-8').count('speakTablet(view, before0);'), 1)

    def test_the_whole_screen_is_given_back_by_the_router(self):
        # body.focus and body.wide-* are the page's to set and route()'s to drop: these scripts never take them off a page that stays
        shell = (SRC / '02-shell.js').read_text(encoding='utf-8')
        self.assertRegex(shell, r"classList\.remove\([^)]*'focus'")
        self.assertIn("c.indexOf('wide-') === 0", shell)
        self.assertIn('document.onkeydown = null', shell)

    def test_a_paper_handed_in_or_ended_gives_the_screen_back_itself(self):
        # the result is drawn with no route(), and 结束 may go to the address the page is already at
        exam = (SRC / '42-exam.js').read_text(encoding='utf-8')
        end = re.search(r'function end\(\) \{(.*?)\}\n', exam, re.S).group(1)
        for part in ("classList.remove('exam-paged')", "classList.remove('focus', 'wide-exam')", 'document.onkeydown = null'):
            self.assertIn(part, end)
        self.assertIn('paged.end(); window.scrollTo(0, 0); examResult(p, r);', exam)
        self.assertRegex(exam, r"end\(\); if \(!samePage\('#/exam/' \+ exam\)\) root\.hidden = true")
        self.assertIn("if (same) { window.scrollTo(0, 0); route(); } else location.hash = hash; return same;", exam)
        self.assertIn('examResultBack();', exam)

    def test_a_scene_drawn_after_its_page_was_left_takes_no_screen(self):
        self.assertIn("if (location.hash.indexOf('#/speak/') !== 0) return;", (SRC / '46-speak-tablet.js').read_text(encoding='utf-8'))

    def test_the_style_is_joined_after_the_shell_and_before_the_last_part(self):
        names = sorted(p.name for p in SRC.glob('*.css'))
        at = names.index('99-zz-tablet-b4.css')
        self.assertLess(names.index('99-zz-shell.css'), at)
        self.assertLess(at, names.index('99-zz-tablet.css'))

    def test_the_new_words_have_their_english(self):
        en = ''.join(p.read_text(encoding='utf-8') for p in SRC.glob('01-en-*.js'))
        for zh in ('上一题', '共 {n} 题', '标记，交卷前再看', '再点一次离开，答案不保存', '按 A–D 选 · ← → 换题', '题号', '批改看这四项', '打字', '用说的', '按空格开始说，再按一下说完'):
            self.assertIn(f"'{zh}':", en, zh)

    def test_old_iphones_and_ipads_can_read_the_new_script(self):
        for name in ('46-speak-tablet.js',):
            js = re.sub(r'//[^\n]*', '', re.sub(r'/\*.*?\*/', '', (SRC / name).read_text(encoding='utf-8'), flags=re.S))
            for bad in ('?.', '??', '||=', '&&='):
                self.assertNotIn(bad, js, f'{name}: {bad} stops iOS before 16.4 reading the whole file')


if __name__ == '__main__':
    unittest.main()
