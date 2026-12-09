"""The shell (B8, 2026-12-09; 99-zz-shell.css, 02-shell.js): a tablet sideways has a column of icons on every page; from 600
to 959 wide and not wider than 7:4 (an iPad upright, an opened fold, a narrow window) the tabs are in a row in the top bar; phones keep
the bottom tabs. tools/ui_test.py's devices run checks the screens; these keep the pieces in step."""
import re, unittest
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


SHELL_NAME = '99-zz-shell.css'

if __name__ == '__main__':
    unittest.main()
