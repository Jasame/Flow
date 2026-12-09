"""练习, 能力 and 我的 on a tablet (平板第 5 批, 2026-12-09; 99-zz-tablet-b5.css, 02-shell.js, 48-radar.js, 81-me.js): the groups in
columns, the radar beside its six rows, 我的 as a list with the row tapped open on the right. All of it lives inside the
shell's two ranges (tests/test_tablet_shell.py); a phone and a computer with a mouse see the pages as they were. The
screens themselves are looked at by hand and by tools/ui_test.py's tablet run; these keep the pieces in step."""
import re, unittest
from pathlib import Path

NEXT = Path(__file__).resolve().parents[1] / 'public'
SRC = NEXT / 'src' / 'next'
NAME = '99-zz-tablet-b5.css'
CSS = re.sub(r'/\*.*?\*/', '', (SRC / NAME).read_text(encoding='utf-8'), flags=re.S)
TOP_TABS = '(min-width:600px) and (max-width:959px) and (max-aspect-ratio:7/4)'
RAIL = '(min-width:960px) and (pointer:coarse)'
# drawn for every screen, shown on a tablet only
TABLET_ONLY = ('.rd-stats', '.rd-right', '.me-pane', '.tb-only')
# class names this batch brought in: no other sheet may style them (a phone would get that rule too)
OWN = ('rd-left', 'rd-stats', 'rd-stat', 'rd-right', 'rd-card', 'rd-six', 'rd-row', 'rd-bar', 'rd-go', 'rd-mv', 'rd-next', 'rd-btn',
       'me-pane', 'me-pane-in', 'me-on', 'tb-only', 'wide-practice', 'wide-radar')
# the two ranges differ in these only: how wide the page is and how many columns it has
PER_RANGE = {'body.wide-practice #view,body.wide-radar #view,body.wide-me #view', 'body.wide-practice #view', 'body.wide-me #view',
             'body.wide-practice .pc-cols', 'body.wide-radar .radar-page', '.radar-page>.rd-left', '.radar-page>.rd-left>:first-child',
             '.radar-page>.rd-right', '.radar-page>:not(.rd-left):not(.rd-right)', '.radar-page .rdr', '.rd-stats', 'body.wide-me .me-cols', 'body.wide-me .me-cols>.me-pane'}


def split(css):
    """([(query, text inside)], the text outside every @media)."""
    inside, outside, i = [], '', 0
    for m in re.finditer(r'@media ([^{]*)\{', css):
        if m.start() < i:
            continue
        j, depth = m.end(), 1
        while depth:
            depth += {'{': 1, '}': -1}.get(css[j], 0); j += 1
        inside.append((m.group(1).strip(), css[m.end():j - 1])); outside += css[i:m.start()]; i = j
    return inside, outside + css[i:]


def rules(text):
    """[(selector, body)], in order."""
    return [(s.strip(), b.strip()) for s, b in re.findall(r'([^{}]+)\{([^{}]*)\}', text)]


BLOCKS, OUTSIDE = split(CSS)
BY_QUERY = {q: rules(t) for q, t in BLOCKS}


def body_of(query, selector):
    """Everything the range says for one selector (a selector may be written more than once)."""
    return ';'.join(b for s, b in BY_QUERY[query] if s == selector)


class TabletB5Tests(unittest.TestCase):
    def test_only_the_shells_two_ranges(self):
        self.assertEqual([q for q, _ in BLOCKS], [RAIL, TOP_TABS])
        shell = (SRC / '99-zz-shell.css').read_text(encoding='utf-8')
        for q in (RAIL, TOP_TABS):
            self.assertIn('@media ' + q + '{', shell, 'the shell and this sheet split the screens at the same place')

    def test_outside_the_ranges_it_only_hides_what_a_tablet_draws(self):
        """A phone's and a computer's pages are as they were: the wrapper lays nothing out, the tablet's blocks are not shown."""
        self.assertEqual(rules(OUTSIDE), [('.rd-left', 'display:contents'), (','.join(TABLET_ONLY), 'display:none')])

    def test_what_is_hidden_outside_is_shown_in_both_ranges(self):
        for q in (RAIL, TOP_TABS):
            self.assertRegex(body_of(q, '.rd-stats'), r'display:grid', q)
            self.assertRegex(body_of(q, '.rd-right'), r'display:grid', q)
            self.assertRegex(body_of(q, '.radar-page>.rd-left'), r'display:grid', q)
            self.assertRegex(body_of(q, 'body.wide-me .me-cols>.me-pane'), r'display:block', q)
            self.assertEqual(body_of(q, 'body.wide-me .me-cols .grow.tb-only'), 'display:grid', q)
            # and the phone's own button and its list of the six skills give way to the tablet's
            hidden = next(s for s, b in BY_QUERY[q] if b == 'display:none' and '#radarGo' in s)
            self.assertIn('.radar-page .radar-each', hidden, q)

    def test_no_other_sheet_styles_the_tablet_parts(self):
        found = []
        for f in sorted(SRC.glob('*.css')):
            if f.name == NAME:
                continue
            text = f.read_text(encoding='utf-8')
            found += [f'{f.name}: .{c}' for c in OWN if re.search(r'\.' + re.escape(c) + r'(?![\w-])', text)]
        self.assertEqual(found, [])

    def test_the_two_ranges_differ_only_in_width_and_columns(self):
        rail, top = BY_QUERY[RAIL], BY_QUERY[TOP_TABS]
        odd = sorted({s for s, b in rail if (s, b) not in top} | {s for s, b in top if (s, b) not in rail})
        self.assertEqual([s for s in odd if s not in PER_RANGE], [])
        self.assertRegex(body_of(RAIL, 'body.wide-practice .pc-cols'), r'columns:3')
        self.assertRegex(body_of(TOP_TABS, 'body.wide-practice .pc-cols'), r'columns:2')
        for q in (RAIL, TOP_TABS):  # 我的: two columns both ways up
            self.assertRegex(body_of(q, 'body.wide-me .me-cols'), r'grid-template-columns:clamp\([^)]*\) minmax\(0,1fr\)', q)

    def test_rows_are_56_high_or_more(self):
        for q in (RAIL, TOP_TABS):
            for sel, least in (('body.wide-practice .pc-row', 56), ('.pc-more>.tv-row,.pc-more>.line-row>.tv-row', 56), ('.rd-go', 56), ('.rd-btn', 56),
                               ('body.wide-me .me-cols .grow', 56), ('body.wide-me .me-cols .me-tile', 56), ('.me-pane .grow', 58), ('.me-pane .opt', 58), ('.me-pane .hb-row', 58), ('.me-pane .btn', 56)):
                m = re.search(r'min-height:(\d+)px', body_of(q, sel))
                self.assertTrue(m and int(m.group(1)) >= least, f'{q}: {sel} {body_of(q, sel)!r}')
            self.assertRegex(body_of(q, '.rd-six'), r'grid-auto-rows:minmax\(58px,auto\)', q)

    def test_type_comes_from_the_tokens_and_is_never_small(self):
        sizes = re.findall(r'font-size:([^;}]+)', CSS)
        self.assertGreater(len(sizes), 20)
        for v in sizes:
            m = re.fullmatch(r'calc\((\d+)px\*var\(--tz\)\)', v)
            self.assertTrue(v in ('var(--t-note)', 'var(--t-sub)', 'var(--t-body)') or (m and int(m.group(1)) >= 17), v)

    def test_one_solid_button_on_the_radar_none_on_practice(self):
        for q in (RAIL, TOP_TABS):
            solid = [s for s, b in BY_QUERY[q] if 'background:var(--fill)' in b]
            self.assertEqual(solid, ['.rd-btn'], q)
            self.assertIn('color:var(--on-fill)', body_of(q, '.rd-btn'), q)
            self.assertIn('background:var(--green-soft)', body_of(q, '#pSuggest>.pc-go'), q)
            # beside 今天建议, as wide as its words: .btn.block's whole width would squeeze the card to a sliver
            self.assertRegex(body_of(q, '#pSuggest>.pc-go'), r'flex:none;[^}]*width:auto;', q)
        radar = (SRC / '48-radar.js').read_text(encoding='utf-8')
        self.assertIn('<a class="rd-btn" href=', radar)
        self.assertNotIn('rd-btn btn', radar, 'not a second .btn.primary: the page keeps one (its own button is hidden on a tablet)')

    def test_no_lines_between_rows(self):
        self.assertIsNone(re.search(r'border-(?:top|bottom):1px|box-shadow:(?:inset )?0 -?1px 0', CSS))

    def test_the_pages_say_they_are_wide_and_the_route_takes_it_back(self):
        shell = (SRC / '02-shell.js').read_text(encoding='utf-8')
        self.assertRegex(shell, r"name === 'practice'\) \{ setNav\('practice'\); document\.body\.classList\.add\('wide-practice'\); await practiceView\(fresh\); \}")
        self.assertIn("document.body.classList.add('wide-radar')", (SRC / '48-radar.js').read_text(encoding='utf-8'))
        self.assertIn("function clearWide() { [...document.body.classList].filter(c => c.indexOf('wide-') === 0)", shell)
        self.assertNotIn('wide-practice', (SRC / '49-practice.js').read_text(encoding='utf-8'), 'the page itself is not touched: the route marks it')

    def test_me_opens_rows_in_the_column_only_inside_the_two_ranges(self):
        me = (SRC / '81-me.js').read_text(encoding='utf-8')
        shell = (SRC / '02-shell.js').read_text(encoding='utf-8')
        self.assertIn('const paneOn = () => RAIL.matches || TOP_TABS.matches;', me)
        self.assertRegex(me, r"function paneHost\(\) \{\s*const el = document\.getElementById\('mePane'\);\s*return el && paneOn\(\) && Date\.now\(\) - PANE\.want < 8000 \? el : null;")
        # the sheet's two doors ask the column first; without one (a phone, a computer, any other page) they go on as before
        self.assertRegex(shell, r"function openSheet\(html, onMount, opts\) \{\s*const pane = paneHost\(\);[^\n]*\n\s*if \(pane\) \{ paneOpen\(pane, html, onMount\); return; \}")
        self.assertRegex(shell, r"function closeSheet\(\) \{\s*if \(sheetEl\.hidden && paneDone\(\)\) return;")
        self.assertIn('<div class="me-pane" id="mePane"></div>', me)
        self.assertIn("document.querySelector('#mePane form')", shell, 'a quiet redraw leaves a form being filled in alone')
        for q in (RAIL, TOP_TABS):  # the sheet's ✕ and 使用习惯's ‹ have nothing to close or go back to there
            self.assertEqual(body_of(q, '.me-pane button[data-close],.me-pane .hb-back'), 'display:none', q)

    def test_not_signed_in_me_keeps_the_phones_page(self):
        """body.wide-me is set for a learner signed in (81-me.js): every rule that lays the list out waits for it, so the
        page of someone not signed in (no column to open rows in) is not squeezed into the left."""
        self.assertIn("document.body.classList.toggle('wide-me', !!u);", (SRC / '81-me.js').read_text(encoding='utf-8'))
        for q in (RAIL, TOP_TABS):
            loose = [s for sel, _ in BY_QUERY[q] for s in sel.split(',') if re.search(r'\.me-(?:cols|main|side|tile|fold)|\.fold-', s) and not s.strip().startswith('body.wide-me ')]
            self.assertEqual(loose, [], q)

    def test_keyboard_shortcuts_row_is_the_tablets_and_shows_the_same_list(self):
        me = (SRC / '81-me.js').read_text(encoding='utf-8')
        self.assertIn("grow('meKeys', '键盘快捷键', '', '', '', 'keys').replace('class=\"grow gi\"', 'class=\"grow gi tb-only\"')", me)
        self.assertIn("if (mk) mk.onclick = shortcutHelp;", me)
        self.assertRegex((SRC / '00-icons.js').read_text(encoding='utf-8'), r"\n\s*keys: '")
        self.assertIn("'键盘快捷键': 'Keyboard shortcuts'", (SRC / '01-en-shell.js').read_text(encoding='utf-8'))

    def test_the_radars_tablet_words_have_english(self):
        en = (SRC / '01-en-exam.js').read_text(encoding='utf-8')
        for zh in ('现在大约', '还没测', '测过', '最该补', '六项', '平时练习', '和上次比', '差不多', '先补{x}', '离目标最远', '去测{x}'):
            self.assertIn(f"'{zh}': '", en, zh)

    def test_it_sorts_after_the_shell_and_before_the_review(self):
        names = [p.name for p in sorted(SRC.glob('*.css'))]
        self.assertLess(names.index('99-zz-shell.css'), names.index(NAME))
        self.assertEqual(names[-2:], [NAME, '99-zz-tablet.css'], 'the review on a tablet stays the last sheet (tests/test_front_layout.py)')

    def test_the_guide_says_what_a_tablet_shows(self):
        guide = (NEXT / 'guide' / 'guide.md').read_text(encoding='utf-8')
        for words in ('横着拿排三列、竖着拿排两列', '进度条上的竖线是你定的目标', '左边是上面这些分组', '平板上「设置」里多一行「键盘快捷键」'):
            self.assertIn(words, guide, words)


if __name__ == '__main__':
    unittest.main()
