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

    def test_todays_greeting_stays_clear_of_the_status_bar_without_the_top_bar(self):
        # PRODUCT-CHANGES 10: 「早上好」 clipped at the top on a phone. With html.bar-off (phones, 04-home-app.js) the page
        # starts under the status bar and its strip keeps the page's colour, so nothing scrolled shows through the notch.
        css = (NEXT / 'src' / 'next' / '98-home-app.css').read_text(encoding='utf-8')
        phone = css[css.index('@media (max-width:959px){'):]  # phones and big phones (B8 12-01: tabs at the foot up to 959)
        phone = phone[:phone.index('\n}') + 2]
        self.assertIn('html.bar-off body{padding-top:var(--sat)}', phone)
        strip = re.search(r'html\.bar-off body::before\{([^}]*)\}', phone).group(1)
        for need in ('position:fixed', 'top:0', 'height:var(--sat)', 'background:var(--bg)', 'pointer-events:none'):
            self.assertIn(need, strip)
        self.assertLess(int(re.search(r'z-index:(\d+)', strip).group(1)), 59)  # under the sheets, the update line and the tips
        self.assertIn('html.bar-off{scroll-padding-top:var(--sat)}', phone)
        self.assertIn('html.bar-off #view>.greet-row:first-child{padding-top:', phone)
        today = (NEXT / 'src' / 'next' / '10-welcome-today.js').read_text(encoding='utf-8')
        self.assertIn('view.innerHTML = `<div class="greet-row">', today)  # the greeting is the page's first thing
        self.assertIn('viewport-fit=cover', (NEXT / 'next.html').read_text(encoding='utf-8'))


class ChromeAroundThePageTests(unittest.TestCase):
    """Display faults found by reading the code (polish q3): the bars around the page as tall as they really are."""
    SRC = NEXT / 'src' / 'next'

    def css(self, name):
        return re.sub(r'/\*.*?\*/', '', (self.SRC / name).read_text(encoding='utf-8'), flags=re.S)

    def all_css(self):
        return '\n'.join(self.css(f.name) for f in PARTS)

    def test_the_reading_bar_hides_and_comes_back_only_on_a_real_move(self):
        # a trackpad's 1-2 px events at the end of a fling took the bar away and back again
        js = (self.SRC / '02-shell.js').read_text(encoding='utf-8')
        h = js[js.index("window.addEventListener('scroll', () => {\n    const y = window.scrollY, reading"):]
        h = h[:h.index('}, { passive: true });')]
        self.assertIn("if (!reading || y <= 140 || y < lastY - 2) bar.classList.remove('hide');", h)
        self.assertIn("else if (y > lastY + 2) bar.classList.add('hide');", h)
        self.assertNotIn("toggle('hide'", h)

    def test_the_step_tabs_stick_under_the_measured_bar(self):
        css = self.all_css()
        self.assertIn('.steps{position:sticky;top:var(--bar-h);', self.css('10-pages.css'))
        self.assertNotRegex(css, r'(?<![\w-])\.steps\{top:(?:\d|calc)')  # no guessed heights (57 px, 46 px) left over
        self.assertIn('.bar.hide~main .steps{top:var(--sat)}', self.css('20-motion-graph.css'))
        self.assertIn("r.setProperty('--bar-h', b + 'px')", (self.SRC / '04-home-app.js').read_text(encoding='utf-8'))
        strip = re.search(r'\.bar\.hide::after\{([^}]*)\}', self.css('98-home-app.css')).group(1)
        for need in ('position:fixed', 'top:0', 'height:var(--sat)', 'background:var(--bg)', 'pointer-events:none'):
            self.assertIn(need, strip)

    def test_the_page_has_room_for_the_player_whenever_it_shows(self):
        css = self.css('97-listen-speak.css')
        self.assertIn('body.playing #view,body.docked #view{padding-bottom:76px}', css)
        audio = (self.SRC / '01-audio-offline.js').read_text(encoding='utf-8')
        self.assertGreaterEqual(audio.count("document.body.classList.add('playing')"), 2)  # idle (精听) and show (any whole text)

    def test_bars_above_the_tabs_stand_on_their_real_height(self):
        base, inp = self.css('00-base.css'), self.css('70-input-devices.css')
        self.assertIn(':root{--tabs-room:calc(72px + var(--sab))}', base)
        wide = base[base.index('@media (min-width:960px){'):]  # from 960 the tabs are in the bar on the left (B8 12-01)
        self.assertIn(':root{--tabs-room:var(--sab)}', wide[:wide.index('\n}')])
        self.assertIn('@media (max-width:959px) and (max-height:500px) and (orientation:landscape){:root{--tabs-room:calc(54px + var(--sab))}}', inp)
        self.assertIn('.chk-res{position:sticky;bottom:var(--tabs-room);', self.css('97-check-one.css'))
        # 保存 / 开始对话 on screen at every width (they sat below the fold on a computer)
        for name, sel in (('96-tidy.css', '.savebar'), ('97-listen-speak.css', '.dlg-go')):
            rule = re.search(re.escape(sel) + r'\{([^}]*)\}', self.css(name)).group(1)
            self.assertIn('position:sticky', rule); self.assertIn('bottom:var(--tabs-room)', rule)
            self.assertIn(sel, [x.strip() for x, _ in top_level_rules(self.css(name))], f'{sel}: sticky outside any @media')
        start = (self.SRC / '09-start.js').read_text(encoding='utf-8')
        self.assertIn("<div class=\"wg-go stack-s${edit ? ' savebar' : ''}\">", start)  # 学习目标's 保存 in edit mode
        self.assertNotIn('wnav', self.all_css())  # gone with the old onboarding

    def test_a_tip_stands_above_the_keyboard(self):
        pages = self.css('10-pages.css')
        toast = re.search(r'\.toast\{([^}]*)\}', pages).group(1)
        self.assertIn('bottom:max(calc(90px + var(--sab)),calc(var(--kb,0px) + 16px))', toast)
        self.assertLess(toast.index('bottom:calc(90px'), toast.index('bottom:max('))  # a plain value first
        self.assertIn('border-radius:16px', toast)
        for m in re.finditer(r'([^{}]*)\.toast\{([^}]*)\}', self.all_css()):
            if 'bottom:' in m.group(2) and 'reviewing' not in m.group(1):  # 复习 has its own (80-flat.css, the review card's)
                self.assertIn('var(--kb,0px)', m.group(2), m.group(0))

    def test_the_status_bar_colour_is_the_page_colour(self):
        html = (NEXT / 'next.html').read_text(encoding='utf-8')
        light = re.search(r'--bg:(#[0-9a-f]{6})', self.css('80-flat.css')).group(1)
        dark = re.search(r'prefers-color-scheme:dark\)\{:root\{\s*--bg:(#[0-9a-f]{6})', self.css('00-base.css')).group(1)
        self.assertIn(f'<meta name="theme-color" content="{light}" media="(prefers-color-scheme: light)">', html)
        self.assertIn(f'<meta name="theme-color" content="{dark}" media="(prefers-color-scheme: dark)">', html)

    def test_one_breakpoint_for_wide_screens_on_the_start_page(self):
        self.assertNotIn('768px', self.css('05-start.css'))


class KeyHintTests(unittest.TestCase):
    def test_keyboard_hints_are_left_out_on_touch_screens(self):
        """空格, 回车, Tab and the ← → labels on buttons tell a phone user nothing: each is shown only when not TOUCH.
        The shortcut sheet (02-shell.js) opens from the ? key only; 01-en-*.js are the English tables."""
        hint = re.compile(r"回车或空格|空格键|空格再听|Tab 进入正文|<small>\$\{(?:k \?|\[')")
        bare = [f'{f.name}:{n}' for f in sorted((NEXT / 'src' / 'next').glob('*.js')) if not f.name.startswith(('01-en', '02-shell'))
                for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1) if hint.search(line) and 'TOUCH ?' not in line]
        self.assertEqual(bare, [])


if __name__ == '__main__':
    unittest.main()
