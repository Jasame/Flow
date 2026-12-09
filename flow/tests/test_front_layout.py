"""Layout faults found on phones, kept out at the source (tools/ui_test.py's layout run looks for the symptoms):
- two unrelated components with the same class name: the later style file won, and squeezed the vocabulary result
  into four narrow columns (.bands, r20);
- grid tracks that can grow past the screen: a bare `fr` has its content's size as its minimum, and iOS Safari sized
  the squares of the 单词 calendar so that the page slid sideways (r20);
- the bottom tab bar inside the sticky top bar: iOS Safari carries a fixed element along with a sticky ancestor."""
import re, unittest
from pathlib import Path

NEXT = Path(__file__).resolve().parents[1] / 'public'
PARTS = sorted((NEXT / 'src' / 'next').glob('*.css'))
LAYOUT = ('display', 'grid-template-columns', 'grid-template-rows', 'flex-direction', 'position', 'width', 'min-height', 'columns')
# Classes whose layout is set in more than one file on purpose: one component, adjusted for phones or restyled.
SAME_COMPONENT = {
    'ab': 'ability rows; 70-input-devices.css fits the name column to touch screens',
    'choice': 'answer buttons; 30-words.css makes the bare list three across (review), variants say .two/.three/.opts',
    'expr': 'expressions on 读; 85-phone.css stacks them on phones',
    'filters': 'library filters; 50-phone.css lays the three selects in a row',
    'hero': "今日's card; 80-flat.css spaces it as a grid",
    'mini': 'material rows; 85-phone.css stacks them on phones',
    'pr': 'word rows on 听; 85-phone.css widens the first column',
    'steps': 'the step bar of a material; 20-motion-graph.css makes it sticky',
}


def top_level_rules(css):
    """(selector, body) of rules outside @media/@supports/@keyframes: deliberate overrides live in those."""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    out, i = [], 0
    while i < len(css):
        m = re.match(r'@(media|supports|keyframes)[^{]*\{', css[i:])
        if m:
            j, depth = i + m.end(), 1
            while depth and j < len(css):
                depth += {'{': 1, '}': -1}.get(css[j], 0); j += 1
            i = j; continue
        out.append(css[i]); i += 1
    return re.findall(r'([^{}]+)\{([^{}]*)\}', ''.join(out))


class FrontLayoutTests(unittest.TestCase):
    def test_one_class_name_one_component(self):
        files = {}
        for f in PARTS:
            for sel, body in top_level_rules(f.read_text(encoding='utf-8')):
                props = {p.split(':')[0].strip() for p in body.split(';') if ':' in p}
                if not props & set(LAYOUT):
                    continue
                for s in sel.split(','):
                    m = re.fullmatch(r'\.([a-zA-Z][\w-]*)', s.strip())
                    if m:
                        files.setdefault(m.group(1), set()).add(f.name)
        clashes = {k: sorted(v) for k, v in files.items() if len(v) > 1 and k not in SAME_COMPONENT}
        self.assertEqual(clashes, {}, 'a class laid out in two files: rename one of them (vt-bands / pl-bands), or list it with the reason')

    def test_grid_columns_cannot_outgrow_the_screen(self):
        bare = []
        for f in PARTS:
            for v in re.findall(r'grid-template-columns:([^;}]*)', f.read_text(encoding='utf-8')):
                rest = re.sub(r'(?:minmax|fit-content)\([^()]*\)', '', v)
                if re.search(r'(?<![\w.-])\d*\.?\d+fr\b', rest) or re.search(r'(?<![\w(-])max-content', rest):
                    bare.append(f'{f.name}: {v.strip()}')
        self.assertEqual(bare, [], 'use minmax(0, …fr): a bare fr (or max-content) track grows with its content')

    def test_the_tab_bar_is_not_inside_the_sticky_top_bar(self):
        html = (NEXT / 'next.html').read_text(encoding='utf-8')
        header = re.search(r'<header class="bar".*?</header>', html, re.S).group(0)
        self.assertNotIn('class="tabs"', header)
        self.assertIn('<nav class="tabs"', html)
        js = (NEXT / 'next.js').read_text(encoding='utf-8')
        self.assertIn("matchMedia('(min-width:960px)')", js)  # wide screens put it back in the bar, a list down the left

    def test_review_keeps_its_buttons_at_the_bottom_on_every_screen(self):
        """The owner, 2026-11-28, on a Mac: the answer buttons were cut off at the bottom of a desktop window, and a dark
        panel stood over the answer. On every screen (no @media) the buttons stick to the bottom and the line on top under
        the top bar; the card between scrolls with the page; a tap's flash covers the button it stands for, not the card."""
        css = (NEXT / 'src' / 'next' / '80-flat.css').read_text(encoding='utf-8')
        rules = dict((sel.strip(), body) for sel, body in top_level_rules(css))
        bar = rules['body.reviewing .review:not(.q)>.ractions']
        for need in ('position:sticky', 'bottom:calc(12px + var(--sab))', 'margin-top:auto', 'background:var(--bg)'):
            self.assertIn(need, bar)
        head = rules['body.reviewing .rhead']
        for need in ('position:sticky', 'top:var(--bar-h,48px)', 'background:var(--bg)'):
            self.assertIn(need, head)
        self.assertIn('min-height:calc(100dvh - var(--bar-h,48px))', rules['body.reviewing main'])  # one screen at least
        self.assertIn('flex:1 0 auto', rules['body.reviewing .review:not(.q):not(.vtest)'])
        # the answer's fade is the bar's own padding, so at the end of the page nothing of the answer is under it
        self.assertIn('padding-top:22px', rules['body.reviewing .review.open-card>.ractions'])
        self.assertNotIn('.ractions::before', css)
        review = (NEXT / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8')
        self.assertIn('<div class="rhead"><div class="rtop">', review)
        self.assertIn("${viewBtn()}</div>${sub(voice)}</div>`;", review)  # the grey line under the bar is in .rhead too
        self.assertIn('.know-tip,.rhead,.rvoice,.sheet', review)  # a tap there is not a tap on the card
        flash = re.search(r'    function flash\(btn\) \{.*?\n    }\n', review, re.S).group(0)
        self.assertIn('btn.getBoundingClientRect()', flash)
        self.assertNotIn('card', flash)  # sized by the button, never by the card
        words = (NEXT / 'src' / 'next' / '30-words.css').read_text(encoding='utf-8')
        self.assertIn('.zone-flash.good{background:var(--green-soft);box-shadow', words)  # solid: nothing shows through

    def test_the_study_page_on_a_tablet_folds_the_left_column_and_uses_the_side_panel(self):
        """听 and 读 on a touch screen from 960 (an iPad sideways, 1194 for the 11"): the column on the right and the lookup panel work
        from there, not only from 1200 (02-shell.js SIDE and 99-wide.css use the same two conditions), and the left column folds to
        icons only while body.side-aside is on (listen / read), so every other page and every phone or computer keeps its layout."""
        wide = (NEXT / 'src' / 'next' / '99-wide.css').read_text(encoding='utf-8')
        shell = (NEXT / 'src' / 'next' / '02-shell.js').read_text(encoding='utf-8')
        cond = '(min-width:1200px),(min-width:960px) and (pointer:coarse)'
        self.assertIn('@media ' + cond + '{\n  :root{--panel:384px}', wide)
        self.assertIn("matchMedia('" + cond.replace(',', ', ', 1) + "')", shell)
        m = re.search(r'@media \(min-width:960px\) and \(pointer:coarse\)\{\s*body\.side-aside\{--side:88px\}(.*?)\n\}', wide, re.S)
        self.assertTrue(m, 'the tablet rule for 听 / 读 is missing')
        rules = re.findall(r'(?m)^\s*([^{}]+)\{', m.group(1))
        stray = [r for r in rules if 'side-aside' not in r and '.ss-row' not in r]
        self.assertEqual(stray, [], 'every rule of the folded column must be under body.side-aside')

    def test_the_left_column_tabs_line_up_with_the_logo(self):
        """From 960 the tabs are a column under the logo: left-aligned with it, not centred by the touch rule (70-input-devices.css
        centres .tabs a for the bottom tabs) or narrowed by the home-screen app's side padding (98-home-app.css). Measured by
        tools/ui_test.py's tablet checks; here: the later rule in 99-tap.css is there."""
        css = (NEXT / 'src' / 'next' / '99-tap.css').read_text(encoding='utf-8')
        m = re.search(r'@media \(min-width:960px\)\{\s*\.tabs\{([^}]*)\}\s*\.tabs a\{([^}]*)\}', css)
        self.assertTrue(m, 'the left column rule is missing from 99-tap.css')
        self.assertIn('padding-left:0', m.group(1)); self.assertIn('padding-right:0', m.group(1))
        self.assertIn('justify-content:flex-start', m.group(2))
        self.assertTrue(PARTS.index(NEXT / 'src' / 'next' / '99-tap.css') > PARTS.index(NEXT / 'src' / 'next' / '70-input-devices.css'))

    def test_the_result_lists_have_their_own_names(self):
        js = (NEXT / 'next.js').read_text(encoding='utf-8')
        self.assertIn('class="vt-bands"', js); self.assertIn('class="pl-bands"', js)
        self.assertNotIn('class="bands"', js)


class OldSafariTests(unittest.TestCase):
    """iPhones and iPads before iOS 16.4 (Safari 16.3 and older) cannot parse a regular expression with lookbehind
    ((?<= or (?<!), nor a class static block. One of them anywhere in next.js and none of it runs: the page stays at
    next.html's 「正在打开…」 with the tab bar, and nothing reports it (the error reporter is in next.js too). Learners
    on iOS 16.1 met it on 2026-11-25 (30-lookup.js splitSentences, there since 2026-11-22)."""

    def test_no_syntax_older_iphones_cannot_parse(self):
        found = []
        for f in sorted((NEXT / 'src' / 'next').glob('*.js')) + [NEXT / 'sw.js']:
            for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1):
                if '(?<=' in line or '(?<!' in line or re.search(r'\bstatic\s*\{', line):
                    found.append(f'{f.name}:{n}')
        self.assertEqual(found, [], 'iOS before 16.4 cannot parse these (lookbehind, class static block): write them without')

    @staticmethod
    def _code(text):
        """The script with comments, strings and template text blanked out (the code a parser sees as syntax)."""
        out, i, n = [], 0, len(text)
        while i < n:
            c, d = text[i], text[i + 1] if i + 1 < n else ''
            if c == '/' and d == '/':
                while i < n and text[i] != '\n': i += 1
                continue
            if c == '/' and d == '*':
                j = text.find('*/', i + 2); j = n if j < 0 else j + 2
                out.append('\n' * text.count('\n', i, j)); i = j; continue
            if c in '\'"':
                i += 1
                while i < n and text[i] != c and text[i] != '\n':
                    i += 2 if text[i] == '\\' else 1
                out.append('""'); i += 1; continue
            if c == '`':
                i += 1; depth = 0
                while i < n:
                    if text[i] == '\\': i += 2; continue
                    if text[i] == '`' and depth == 0: break
                    if text[i] == '$' and i + 1 < n and text[i + 1] == '{': depth += 1; out.append('${'); i += 2; continue
                    if text[i] == '}' and depth: depth -= 1; out.append('}'); i += 1; continue
                    out.append(text[i] if depth or text[i] == '\n' else ''); i += 1
                out.append('``'); i += 1; continue
            out.append(c); i += 1
        return ''.join(out)

    def test_no_optional_chaining_or_nullish_for_ios_before_13_4(self):
        # iOS 12–14 is supported as far as it goes (A0, 2026-11-25): ?. and ?? stop all of next.js before iOS 13.4
        found = []
        for f in sorted((NEXT / 'src' / 'next').glob('*.js')):
            for n, line in enumerate(self._code(f.read_text(encoding='utf-8')).splitlines(), 1):
                if re.search(r'\?\.(?!\d)|\?\?', line):
                    found.append(f'{f.name}:{n}')
        self.assertEqual(found, [], 'iOS before 13.4 cannot parse ?. or ??: write them out (if (x) x.f(), x != null ? x : y)')

    def test_a_browser_that_cannot_run_next_js_is_told_what_to_do(self):
        # next.html's 「正在打开…」 gets a few lines after 12 s, shown by CSS alone (the CSP blocks inline scripts, and the
        # point is a browser where next.js does not run); the first page drawn replaces all of #view, the help too
        html = (NEXT / 'next.html').read_text(encoding='utf-8')
        view = re.search(r'<main id="view"[^>]*>(.*?)</main>', html, re.S).group(1)
        self.assertIn('class="boot-help"', view)
        self.assertIn('iOS 15', view)
        self.assertNotRegex(html, r'<script(?![^>]*\bsrc=)[^>]*>', 'no inline script: the CSP (script-src self) blocks it')
        css = '\n'.join(f.read_text(encoding='utf-8') for f in sorted((NEXT / 'src' / 'next').glob('*.css')))
        rule = re.search(r'\.boot-help\{([^}]*)\}', css).group(1)
        self.assertIn('visibility:hidden', rule)
        self.assertRegex(rule, r'animation:boot-help [.\d]+s 12s forwards')
        self.assertRegex(css, r'@keyframes boot-help\{to\{visibility:visible')

    def test_the_top_bar_and_full_height_pages_have_a_fallback_for_older_safari(self):
        # color-mix() needs Safari 16.2, dvh 15.4: without a plain value first the top bar was see-through on iOS 16.1
        css = {f.name: f.read_text(encoding='utf-8') for f in sorted((NEXT / 'src' / 'next').glob('*.css'))}
        bar = re.search(r'\.bar::before\{([^}]*)\}', css['80-flat.css']).group(1)
        self.assertLess(bar.index('background:var(--bg)'), bar.index('background:color-mix('), bar)
        for name, text in css.items():
            for m in re.finditer(r'\{([^{}]*)\}', text):
                decls = [d.strip() for d in m.group(1).split(';')]
                for k, d in enumerate(decls):
                    if 'dvh' in d:
                        prop = d.split(':', 1)[0]
                        self.assertTrue(any(e.startswith(prop + ':') and 'dvh' not in e for e in decls[:k]),
                                        f'{name}: {d} needs a vh value for the same property first (iOS before 15.4)')


class KeyHintTests(unittest.TestCase):
    def test_keyboard_hints_are_left_out_on_touch_screens(self):
        """空格, 回车, Tab and the ← → labels on buttons tell a phone user nothing: each is shown only when not TOUCH.
        The shortcut sheet (02-shell.js) opens from the ? key only; 01-en-*.js are the English tables."""
        hint = re.compile(r"回车或空格|空格键|空格再听|Tab 进入正文|<small>\$\{(?:k \?|\[')")
        bare = [f'{f.name}:{n}' for f in sorted((NEXT / 'src' / 'next').glob('*.js')) if not f.name.startswith(('01-en', '02-shell'))
                for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1) if hint.search(line) and 'TOUCH ?' not in line and 'keyHint(' not in line]
        self.assertEqual(bare, [])
        # keyHint (60-review.js): a computer's keys always, a tablet's once a key has been pressed there (99-zz-tablet.css), a phone's never
        js = (NEXT / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8')
        self.assertRegex(js, r"const keyHint = k => !TOUCH \? .+ : TABLET\.matches \? .+ : '';")



class TabletReviewTests(unittest.TestCase):
    """The review on a tablet (B8, 2026-12-09): 00-head.js decides in script what 99-zz-tablet.css decides in style."""
    def test_the_script_and_the_style_ask_the_same_question(self):
        head = (NEXT / 'src' / 'next' / '00-head.js').read_text(encoding='utf-8')
        css = (NEXT / 'src' / 'next' / '99-zz-tablet.css').read_text(encoding='utf-8')
        norm = lambda q: re.sub(r'\s+', '', q)
        for name in ('TABLET', 'TABLET_WIDE'):
            q = re.search(rf"const {name} = matchMedia\('([^']+)'\)", head).group(1)
            self.assertIn('@media' + norm(q) + '{', norm(css), f'{name}: {q} has no rule of the same conditions in 99-zz-tablet.css')

    def test_the_tablet_rules_come_after_the_card_sizes_they_replace(self):
        self.assertEqual(PARTS[-1].name, '99-zz-tablet.css', [p.name for p in PARTS[-3:]])

    def test_turning_the_tablet_is_heard_on_older_safari_too(self):
        # MediaQueryList.addEventListener came in Safari 14: before it only addListener
        js = (NEXT / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8')
        self.assertRegex(js, r"TABLET_WIDE\.addEventListener\) TABLET_WIDE\.addEventListener\('change', tabSplit\); else if \(TABLET_WIDE\.addListener\) TABLET_WIDE\.addListener\(tabSplit\)")

    def test_the_tablet_guide_is_a_tip_the_server_keeps(self):
        import sys
        sys.path.insert(0, str(NEXT.parent))
        import tour_service
        self.assertIn('review-zones-tablet', tour_service.TIPS)
        self.assertIn("'review-zones-tablet'", (NEXT / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8'))

if __name__ == '__main__':
    unittest.main()
