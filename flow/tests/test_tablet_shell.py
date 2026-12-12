"""The shell (B8, 2026-12-09; 99-zz-shell.css, 02-shell.js): a tablet sideways has a column of icons on every page; from 600
to 959 wide and not wider than 7:4 (an iPad upright, an opened fold, a narrow window) the tabs are in a row in the top bar; phones keep
the bottom tabs. tools/ui_test.py's devices run checks the screens; these keep the pieces in step."""
import json, re, shutil, subprocess, unittest
from pathlib import Path

NEXT = Path(__file__).resolve().parents[1] / 'public'
SRC = NEXT / 'src' / 'next'
SHELL = (SRC / '99-zz-shell.css').read_text(encoding='utf-8')
TOP_TABS = '(min-width:600px) and (max-width:959px) and (max-aspect-ratio:7/4)'
RAIL = '(min-width:960px) and (pointer:coarse)'
# placed above the bottom tabs, but on a page that has no tabs anyway (复习: body.reviewing, its buttons at the bottom)
NO_TABS_THERE = {'body.reviewing .toast'}


def block(css, query):
    """The text inside `@media <query>{…}`."""
    i = css.index('@media ' + query + '{') + len('@media ' + query + '{')
    depth, j = 1, i
    while depth:
        depth += {'{': 1, '}': -1}.get(css[j], 0); j += 1
    return css[i:j - 1]


def phone_rules(css):
    """(selector, body) outside any @media, and inside @media (max-width:959px): what a tablet upright had too."""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    out, i = [], 0
    while i < len(css):
        m = re.match(r'\s*@(media|supports|keyframes)([^{]*)\{', css[i:])
        if m:
            j, depth = i + m.end(), 1
            while depth and j < len(css):
                depth += {'{': 1, '}': -1}.get(css[j], 0); j += 1
            if m.group(2).strip() == '(max-width:959px)':
                out += re.findall(r'([^{}]+)\{([^{}]*)\}', css[i + m.end():j - 1])
            i = j; continue
        k = css.find('}', i)
        if k < 0: break
        out += re.findall(r'([^{}]+)\{([^{}]*)\}', css[i:k + 1]); i = k + 1
    return out


class TabletShellTests(unittest.TestCase):
    def test_the_script_and_the_style_use_the_same_queries(self):
        js = (SRC / '02-shell.js').read_text(encoding='utf-8')
        self.assertIn(f"matchMedia('{TOP_TABS}')", js)
        self.assertIn(f"matchMedia('{RAIL}')", js)
        self.assertIn('@media ' + TOP_TABS + '{', SHELL)
        self.assertIn('@media ' + RAIL + '{', SHELL)

    def test_the_bar_has_find_and_fold_and_the_page_a_way_back(self):
        html = (NEXT / 'next.html').read_text(encoding='utf-8')
        header = re.search(r'<header class="bar".*?</header>', html, re.S).group(0)
        self.assertRegex(header, r'<a class="bar-find" href="#/lookup"')
        self.assertIn('id="railFold"', header)
        self.assertNotIn('id="railShow"', header, 'the button that brings the column back is outside it (the column is hidden then)')
        self.assertIn('id="railShow"', html)

    def test_sideways_every_page_has_the_column_of_icons(self):
        rail = block(SHELL, RAIL)
        self.assertIn(':root{--side:88px}', rail)
        self.assertRegex(rail, r'body\.reviewing,body\.focus,body\.rail-off\{--side:0px;padding-left:0\}')
        wide = (SRC / '99-wide.css').read_text(encoding='utf-8')
        self.assertNotIn('body.side-aside{--side', wide, 'the 88 column is every page\'s now, not only 听 and 读\'s')

    def test_top_tabs_nothing_waits_for_bottom_tabs_that_are_gone(self):
        """From 600 to 959 wide the tabs are at the top: everything placed above the phone's bottom tabs (bottom or scroll-margin of
        60 px and more over the home bar) is placed again in the top-tabs block, or it floats 70 px over nothing."""
        up = re.sub(r'/\*.*?\*/', '', block(SHELL, TOP_TABS), flags=re.S)
        listed = {s.strip() for sel, _ in re.findall(r'([^{}]+)\{([^{}]*)\}', up) for s in sel.split(',')}
        missing = []
        for f in sorted(SRC.glob('*.css')):
            if f.name == SHELL_NAME:
                continue
            for sel, body in phone_rules(f.read_text(encoding='utf-8')):
                if not re.search(r'(?:bottom|scroll-margin-bottom):calc\((?:[6-9]\d|\d{3})px \+ var\(--sab', body):
                    continue
                for s in sel.split(','):
                    s = s.strip()
                    if s and s not in listed and s not in NO_TABS_THERE:
                        missing.append(f'{f.name}: {s}')
        self.assertEqual(missing, [])
        self.assertRegex(up, r'body\{padding-bottom:calc\(16px \+ var\(--sab\)\)\}')

    def test_top_tabs_the_bar_stays_where_phones_drop_it(self):
        up = block(SHELL, TOP_TABS)
        self.assertIn('.bar,html.bar-off .bar{display:grid', up)  # 04-home-app.js sets bar-off under 960
        self.assertIn('body.typing:not(.onboarding) .tabs{display:flex}', up)  # phones hide their bottom tabs while typing; the first visit has none

    def test_the_shape_not_the_height(self):
        """In the apps the keyboard makes the page shorter: a query on the height would send an opened fold to the phone's
        layout while typing."""
        for q in re.findall(r'@media ([^{]*)\{', SHELL):
            self.assertNotIn('height', q.replace('aspect-ratio', ''), q)

    def test_folded_the_bottom_bars_keep_clear_of_the_button(self):
        rail = block(SHELL, RAIL)
        for s in ('.mini-player', '.selbar', '.toast', '.easy-bar'):
            self.assertRegex(rail, r'body\.rail-off:not\(\.reviewing\):not\(\.focus\):not\(\.onboarding\) ' + re.escape(s) + r'[,{][^}]*?--side:76px', s)

    def test_every_column_that_scrolls_on_a_tablet_keeps_its_scroll(self):
        """The user's iPad, 2026-12-10: 单词's word scrolled to its end took the list beside it along. On a tablet the
        page itself does not bounce, and every block that scrolls on its own inside a tablet's layout (a column of 单词,
        查词, 考试, 雅思写作, 口语, 我的; a card of 今日) has overscroll-behavior-y:contain, from the shell's one list or
        from its own rule. A new column that scrolls fails here until it is on the list."""
        lists = []
        for q in (RAIL, TOP_TABS):
            b = block(SHELL, q)
            self.assertIn('html{overscroll-behavior-y:none}', b, q)
            m = re.search(r'\n  ([^{}\n]+)\{overscroll-behavior-y:contain\}', b)
            self.assertTrue(m, q)
            lists.append(m.group(1))
        self.assertEqual(lists[0], lists[1], 'the same list sideways and upright')
        own = [x.strip() for x in lists[0].split(',')]
        for want in ('.wd-l', '.wd-r', '.lk-side', '#lkOut', '.iw-side', '.sp-side', '.exam-paged .gq', '.exam-paged .xp-text', '.exam-paged .xp-list'):
            self.assertIn(want, own)
        # 我的's column says so in its own sheet (tests/test_tablet_b5.py: no other sheet styles a part of that batch)
        self.assertNotIn('.me-pane', own)
        for q in (RAIL, TOP_TABS):
            self.assertRegex(block((SRC / '99-zz-tablet-b5.css').read_text(encoding='utf-8'), q), r'body\.wide-me \.me-cols>\.me-pane\{[^}]*overflow-y:auto;overscroll-behavior:contain', q)
        missing = []
        for f in sorted(SRC.glob('99-z*.css')) + [SRC / '97-today-views.css']:
            css = re.sub(r'/\*.*?\*/', '', f.read_text(encoding='utf-8'), flags=re.S)
            for sel, body in re.findall(r'([^{}@]+)\{([^{}]*)\}', css):
                if not re.search(r'overflow(-y)?:(auto|scroll)', body) or 'overscroll-behavior' in body:
                    continue
                for one in sel.split(','):
                    one = re.sub(r':not\([^)]*\)', '', one.strip())
                    if not any(re.search(re.escape(o.split()[-1]) + r'(?![\w-])', one) for o in own):
                        missing.append(f'{f.name}: {one}')
        self.assertEqual(missing, [], 'these scroll on their own on a tablet without overscroll-behavior-y:contain')
        # 单词 and 查词 sideways: the page stays, both columns scroll on their own
        words = (SRC / '99-zy-words-tab.css').read_text(encoding='utf-8')
        side = block(words, '(pointer:coarse) and (min-width:960px) and (min-height:600px)')
        self.assertIn('body.wide-wtab,body.wide-lktab{overflow:hidden;padding-bottom:0}', side)
        self.assertIn('body.wide-wtab #view,body.wide-lktab #view{padding-bottom:0}', side)
        for sel in ('.wd-l', '.wd-r', '.lk-side', 'body.wide-lktab #lkOut'):
            self.assertRegex(side, r'\n  ' + re.escape(sel) + r'\{[^}]*overflow(-y)?:auto;overscroll-behavior(-y)?:contain', sel)
        self.assertIn("if (side) { pane.scrollTop = 0; pane.parentNode.scrollTop = 0; }", (SRC / '50-words.js').read_text(encoding='utf-8'))


SHELL_NAME = '99-zz-shell.css'


class FoldLayoutTests(unittest.TestCase):
    def test_today_caption_cannot_resize_review_word(self):
        css = (SRC / '97-today-one.css').read_text(encoding='utf-8')
        # Review adds one-line while measuring the headword. A bare rule made it 14.5px.
        self.assertNotRegex(css, r'(?:^|[{},])\s*\.one-line\s*\{')
        self.assertIn('.one-foot .one-line', css)

    def test_short_cards_keep_their_actions_reachable(self):
        css = (SRC / '97-today-views.css').read_text(encoding='utf-8')
        # Even the week card's action can fall below the 136px height on a sideways phone.
        for selector in ('.tv-dc:not(.tv-plan)', '.tv-plan .tv-items', '.tv-plan .tv-summary'):
            self.assertRegex(css, re.escape(selector) + r'\s*\{[^}]*overflow(?:-y)?:auto', selector)

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_expanding_in_place_restores_neighbours(self):
        source = (SRC / '13-today-views.js').read_text(encoding='utf-8')
        mount = re.search(r'  function mountDeck\(start\).*?\n  }', source, re.S).group()
        js = """
const cards = Array.from({length: 3}, () => ({offsetWidth: 340, style: {}}));
const dk = {children: cards, isConnected: true, clientWidth: 390, style: {setProperty(){}},
            getBoundingClientRect: () => ({top: 95}), addEventListener(){}};
let resize, innerWidth = 390, innerHeight = 844, scrollY = 0;
const window = {}, document = {getElementById: id => id === 'tvDeck' ? dk : null,
                               querySelector: () => null, querySelectorAll: () => []};
const matchMedia = () => ({matches: false}), getComputedStyle = () => ({columnGap: 10, paddingLeft: 25});
function addEventListener(type, callback) { if (type === 'resize') resize = callback; }
mountDeck(0);
const dim = Number(cards[1].style.opacity);
dk.clientWidth = innerWidth = 1180;
resize();
console.log(JSON.stringify([dim, cards.map(c => [c.style.opacity, c.style.transform])]));
"""
        result = subprocess.check_output(['node', '-e', mount + js], text=True)
        opacity, styles = json.loads(result)
        self.assertGreater(opacity, 0)
        self.assertLess(opacity, 1)
        self.assertEqual(styles, [['', '']] * 3)


if __name__ == '__main__':
    unittest.main()
