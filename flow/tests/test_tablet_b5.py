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
             # sideways on a tall screen (1366 × 1024) the rows grow with the height; upright the name card and the voices stack
             'body.wide-practice .pc-row', '.pc-more>.tv-row,.pc-more>.line-row>.tv-row', '#pSuggest>.pc-tip', '.rd-six', '.me-pane .voices', '.me-pane .mv-cards',
             '.me-pane .glist>.grow:not(.gi):not(.gswitch):not(.danger)', '.me-pane .glist>.grow:not(.gi):not(.gswitch) .v', '.me-pane .glist>.grow:not(.gi) .v:empty', '.me-pane .glist>.grow:not(.gi) .go',
             'body.wide-me .me-head', 'body.wide-me .me-head .avatar', 'body.wide-me .me-head .t', 'body.wide-me .me-head .sw-nameline', 'body.wide-me .me-head .me-line',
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
        self.assertEqual(rules(OUTSIDE), [('.rd-left,.mv-card', 'display:contents'), (','.join(TABLET_ONLY), 'display:none')])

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
            # the column's small things too: chips, the two- and three-way switches (their buttons reach the edge), 调整目标
            self.assertRegex(body_of(q, '.me-pane .chip'), r'min-height:56px', q)
            self.assertRegex(body_of(q, '.me-pane .hb-seg'), r'height:56px', q)
            self.assertIn('top:-4px;bottom:-4px', body_of(q, '.me-pane .hb-seg button::after,.me-pane .lang-seg button::after'), q)
            self.assertRegex(body_of(q, '.rd-h .radar-goals'), r'min-height:56px', q)
            self.assertNotIn('.me-pane .btn.small', [s for s, _ in BY_QUERY[q]], q)
            self.assertNotRegex(';'.join(b for s, b in BY_QUERY[q] if '.hb-seg' in s), r'(?<![-\w])height:(?:4\d|3\d)px', q)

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
        # the column: 我的's own, on screen, inside the two ranges; anything else has none
        self.assertIn("function paneCol() { const el = document.getElementById('mePane'); return el && paneOn() && view.contains(el) ? el : null; }", me)
        # closing asks the column first. Without one (a phone, a computer, any other page) paneDone() says no at once,
        # nothing touched, and the sheet closes as before
        self.assertRegex(shell, r"function closeSheet\(\) \{\s*if \(sheetEl\.hidden && paneDone\(\)\) return;")
        self.assertRegex(me, r"function paneDone\(\) \{\s*const el = paneCol\(\);\s*if \(!el \|\| !el\.firstChild\) return false;\s*PANE\.stale = true;")
        self.assertIn('<div class="me-pane" id="mePane"></div>', me)
        self.assertIn("audioBusy() || paneFilling()) return;", shell, 'a quiet redraw leaves a form being filled in alone')
        self.assertIn("function paneFilling() { return [].some.call(document.querySelectorAll('#mePane form input:not([type=checkbox]):not([type=radio]):not([type=hidden]),#mePane form textarea'), x => x.value); }", me)
        for q in (RAIL, TOP_TABS):  # a row's own 完成 has nothing to close there
            self.assertEqual(body_of(q, '.me-pane-in:not([data-nested]) button[data-close]'), 'display:none', q)
        # what was opened from inside the column has its 完成 / 取消, and that leads back to the row's own (the sheet's
        # own listener is on the sheet); done, focus goes back to the row
        self.assertIn("pane.addEventListener('click', e => { const c = e.target.closest('[data-close]'); if (c && !c.getAttribute('href') && sheetEl.hidden) paneDone(); });", me)
        self.assertIn("else if (back && lost) row.focus({ preventScroll: true });", me)
        # opened by hand, focus goes into the column: its box, never a field (a touch screen's keyboard stays down)
        self.assertIn("if (at.hand) box.focus({ preventScroll: true });", me)
        self.assertNotRegex(me[me.index('function paneOpen('):me.index('function paneDone(')], r"querySelector\('(?:input|\[autofocus)")
        # one #sheetTitle on the page: in the column the heading is #paneTitle, and the column is named by it
        self.assertIn('<div class="me-pane-in" tabindex="-1" role="region" aria-labelledby="paneTitle">${html}</div>', me)
        self.assertIn("title = paneTitle(box, 'sheetTitle', 'paneTitle')", me)
        habits = (SRC / '81-habits.js').read_text(encoding='utf-8')
        self.assertIn("""${into ? '<h2 class="h1 hb-h" id="paneTitle">使用习惯</h2>' : '<h1 class="h1 hb-h">""", habits, 'one h1 on 我的')
        self.assertIn("""const row = into && document.querySelector('.me-side a[href="#/me/habits"] .v'); if (row) row.textContent = habitsLabel();""", habits)

    def test_only_the_sheets_of_mes_rows_go_to_the_column(self):
        """The shell's openSheet() knows nothing of the column (the shell's owner, 2026-12-09): signing in, a word
        looked up, a notice, a question asked once are sheets on a tablet too, 我的 on screen or not. The sheets a row of
        我的 opens (and what those open) call meSheet() instead, and the ones that ask the server first take their place
        before they wait (meSheetLater); these two lists are all of them."""
        shell = (SRC / '02-shell.js').read_text(encoding='utf-8')
        body = shell[shell.index('function openSheet(html, onMount, opts) {'):shell.index('function sheetGhost()')]
        self.assertNotRegex(body, r'pane|mePane|meSheet')
        want = {'02-shell.js': ['shortcutHelp'], '10-welcome-today.js': ['habitSheet'], '11-progress.js': ['weeklyMailSheet'],
                '81-me.js': ['moreSheet', 'remindMailSheet', 'soundSheet', 'voiceSheet', 'remindSheet', 'installSheet', 'bindEmailSheet',
                             'changePasswordSheet', 'dataSheet', 'deleteAccountSheet', 'signOutEverywhere'],
                '81-privacy.js': ['ageSheet', 'permissionsSheet', 'storageSheet'], '81-switch.js': ['forgetSheet', 'addAccount'], '82-class.js': ['classMemberSheet']}
        later = {'42-sprint.js': ['examGoalSheet'], '81-me.js': ['aiUsageSheet', 'remindAllSheet'], '81-switch.js': ['switchSheet'], '82-class.js': ['classSheet']}
        got, got_later, opened = {}, {}, {}
        for f in sorted(SRC.glob('*.js')):
            fn = ''
            for line in f.read_text(encoding='utf-8').split('\n'):
                m = re.match(r'  (?:async )?function (\w+)\(', line)
                if m: fn = m.group(1)
                if re.search(r'\bmeSheet\)?\(`', line): got.setdefault(f.name, []).append(fn)  # meSheet(`…  (locked ? openSheet : meSheet)(`…  (open || meSheet)(`…
                if re.search(r'^    const open = meSheetLater\(', line): got_later.setdefault(f.name, []).append(fn)
                if re.match(r'    open\(`', line): opened.setdefault(f.name, []).append(fn)
        self.assertEqual(got, want)
        self.assertEqual(got_later, later)
        self.assertEqual(opened, later)
        for name, fns in later.items():  # the place is taken before the first await, and the answer goes there
            text = (SRC / name).read_text(encoding='utf-8')
            for fn in fns:
                part = text[re.search(r'  (?:async )?function ' + fn + r'\(', text).start():]
                part = part[:re.search(r'\n  (?:async )?function ', part[10:]).start() + 10]
                self.assertLess(part.index('meSheetLater('), part.index('await '), fn)
                self.assertRegex(part, r'\bopen\(`|classMemberSheet\(k, open\)', fn)
        # asked once at sign-in (locked), it is a sheet; from its row, the column
        self.assertIn("(locked ? openSheet : meSheet)(`<div class=\"stack\"${locked ? ' data-lock' : ''}>", (SRC / '81-privacy.js').read_text(encoding='utf-8'))
        self.assertIn("(open || meSheet)(`", (SRC / '82-class.js').read_text(encoding='utf-8'))

    def test_the_column_is_addressed_by_the_tap_never_by_the_clock(self):
        """No time window (a review, 2026-12-09): a row's sheet goes to the column because a tap on a row or in the column
        is being handled, or because it took its place then; a late answer is dropped once another row was tapped or the
        page left; a key or a tap elsewhere gets a sheet."""
        me = (SRC / '81-me.js').read_text(encoding='utf-8')
        pane = me[me.index('  const PANE = {'):me.index('  async function meView')]
        self.assertNotRegex(pane, r'Date\.now|performance\.now|\b8000\b|PANE\.want')
        self.assertRegex(pane, r"function paneAt\(own\) \{\s*if \(PANE\.off\) return null;\s*const t = PANE\.tap;\s*const col = paneCol\(\);\s*if \(t \|\| own\) return col \? \{ seq: PANE\.seq, row: t \? t\.row : own, hand: !!\(t && t\.hand\) \} : null;")
        self.assertIn("if (PANE.from < 0 || !sheetEl.hidden || (!col && el && view.contains(el))) return null;", pane)
        self.assertIn("return { seq: PANE.from, row: '', hand: false };", pane)
        self.assertIn("if (!paneOn()) PANE.from = -1;  // a phone's shape has no column to answer to", pane)
        self.assertRegex(pane, r"function meSheet\(html, onMount, opts\) \{\s*const at = opts && 'at' in opts \? opts\.at : paneAt\(\);\s*if \(!at\) \{ openSheet\(html, onMount, opts\); return; \}\s*if \(at\.seq !== PANE\.seq\) return;")
        self.assertRegex(pane, r"function meSheetLater\(own\) \{\s*if \(own && paneCol\(\)\) PANE\.seq\+\+;[^\n]*\n\s*const at = paneAt\(own\); return \(html, onMount\) => meSheet\(html, onMount, \{ at \}\);\s*\}")
        # a row the page opens itself is no tap of the learner's (not counted), and nothing opens again once signed out
        self.assertRegex(pane, r"function paneTap\(row\) \{\s*const k = row\.getAttribute\('data-tap'\); if \(k\) row\.removeAttribute\('data-tap'\);\s*row\.click\(\); if \(k\) row\.setAttribute\('data-tap', k\);")
        self.assertIn("if (el && PANE.stale && S.user) paneAgain(el, true);", pane)
        # the ticket: a row (its id) or the column (''), for as long as the tap is handled; another row ends what was waited for
        self.assertIn("if (inPane) PANE.from = PANE.seq; else PANE.seq++;", pane)
        self.assertIn("const t = PANE.tap = { row: inPane ? '' : row.id === 'meSwitchTop' ? '#meSwitch' : '#' + row.id, hand: e.isTrusted };", pane)
        self.assertIn("setTimeout(() => { if (PANE.tap === t) PANE.tap = null; }, 0);", pane)
        self.assertIn("document.addEventListener('keydown', e => { if (e.key !== 'Enter') paneOff(); }, true);", pane)
        self.assertIn("document.addEventListener('click', e => { if (!(e.target.closest && e.target.closest('.me-cols'))) paneOff(); }, true);", pane)
        # the page left: once for each change of address, whichever comes first, its event or 我的 being drawn
        self.assertRegex(pane, r"function paneWhere\(\) \{\s*if \(PANE\.at === location\.hash\) return;\s*PANE\.at = location\.hash; PANE\.seq\+\+;")
        self.assertIn("window.addEventListener('hashchange', paneWhere);", pane)
        self.assertRegex(pane, r"function paneSetup\(kept\) \{\s*const cols = [^\n]*\n\s*paneWhere\(\);")
        # the invite link asks for 班级's row; the row's own tap needs no name
        self.assertIn("const open = meSheetLater(code && '#meClass');", (SRC / '82-class.js').read_text(encoding='utf-8'))

    def test_the_column_forgets_with_the_account_and_never_opens_on_a_one_time_row(self):
        me = (SRC / '81-me.js').read_text(encoding='utf-8')
        self.assertIn("once: ['#chPw', '#outAll', '#meDelete'] }", me)
        self.assertIn("if (PANE.left) { PANE.left = false; if (PANE.once.indexOf(PANE.sel) >= 0) PANE.sel = ''; }", me)
        self.assertIn("if (!same) { PANE.who = who; PANE.sel = ''; PANE.title = ''; PANE.stale = false; PANE.wait = null; PANE.from = -1; PANE.seq++; }", me)
        self.assertIn("kept = same && paneWas && view.contains(paneWas) ? [...paneWas.childNodes] : null;", me)
        # nothing chosen yet: 使用习惯 (it fills the column), 朗读声音 only if that row is not there
        self.assertIn("if (!row) row = paneRow(PANE.habits) || paneRow(PANE.spare);", me)
        # a row that cannot be opened yet (邮箱 before the account's answer): 使用习惯 for now, the row when it is ready
        self.assertIn("if (row && row.disabled) { wait = PANE.sel; row = null; }", me)
        self.assertIn("b.onclick = () => bindEmailSheet(a.email); paneReady('#bindMail'); }", me)

    def test_turning_the_screen_draws_nothing_again(self):
        """A form half filled in keeps what was typed (a review, 2026-12-09): the layout's change moves the column, it
        does not draw the page again; to a phone's shape the form goes on in a sheet."""
        me = (SRC / '81-me.js').read_text(encoding='utf-8')
        self.assertIn("[RAIL, TOP_TABS].forEach(q => { if (q.addEventListener) q.addEventListener('change', paneTurn); else if (q.addListener) q.addListener(paneTurn); });", me)
        turn = me[me.index('  function paneTurn() {'):me.index('  [RAIL, TOP_TABS].forEach(q =>')]
        self.assertNotRegex(turn, r'\broute\(|meView\(')
        self.assertIn("if (!pane.firstChild) paneAgain(pane, false);", turn)
        self.assertIn("openSheet('', card => card.appendChild(box), typing ? { focus: false } : null); PANE.moved = box;", turn)
        shell = (SRC / '02-shell.js').read_text(encoding='utf-8')
        sheet = shell[shell.index('function openSheet(html, onMount, opts) {'):shell.index('function sheetGhost()')]
        # The delayed initial focus must respect both the original focus:false
        # and any field the user has reached since the sheet opened.
        start = sheet.index("if (!(opts && opts.focus === false)) setTimeout(() => {")
        focus = sheet[start:sheet.index("}, 30);", start)]
        guard = focus.index("if (!content.isConnected || sheetEl.hidden || sheetCard.contains(document.activeElement)) return;")
        self.assertLess(guard, focus.index("(f || sheetCard).focus({ preventScroll: true });"))
        self.assertIn("PANE.nested = box.hasAttribute('data-nested');", turn)
        # the field that had the focus until the column was hidden still counts as being typed in
        self.assertIn("if (!typing && f && box.contains(f) && (!at || at === document.body)) { at = f; typing = true; }", turn)
        self.assertIn("if (PANE.nested) m.setAttribute('data-nested', '');", turn)
        # wide again with that sheet still open: the same form goes back into the column (never two of it on the page)
        self.assertIn("if (m && !sheetEl.hidden && sheetEl.contains(m)) {", turn)
        self.assertIn("pane.appendChild(m); closeSheet(); paneMark();", turn)
        # the groups: open and not a Tab stop on a tablet, the learner's own on a phone; 账号和隐私 a fold on a tablet too
        # (A0 2026-12-15), folded at first, its own memory apart from a phone's, open while the column shows one of its rows
        self.assertIn("function foldFixed(d) { return !!S.user && paneOn() && d.dataset.fold !== 'account'; }", me)
        self.assertIn("d.open = on || !!(tab ? TAB_OPEN : ME_OPEN)[d.dataset.fold] || !!(lit && d.contains(lit));", me)
        self.assertIn("(u && paneOn() ? TAB_OPEN : ME_OPEN)[d.dataset.fold] = d.open;", me)
        self.assertIn("const fold = row && row.closest('details.me-fold'); if (fold && !fold.open) fold.open = true;", me)
        self.assertIn("if (on) s.setAttribute('tabindex', '-1'); else s.removeAttribute('tabindex');", me)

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
        for words in ('横着拿排三列、竖着拿排两列', '进度条上的竖线是你定的目标', '左边是上面这些分组', '平板上「设置」里多一行「键盘快捷键」', '右边先显示「使用习惯」',
                      '平板上的「六项」每行只写等级和日期', '点它直接去练', '填的字还在'):
            self.assertIn(words, guide, words)


if __name__ == '__main__':
    unittest.main()
