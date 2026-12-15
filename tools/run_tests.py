#!/usr/bin/env python3
"""Runs the test suites in parallel: the same split CI uses, and the quick runs to make before pushing.

    python3 tools/run_tests.py                        # every website test (flow/tests), several files at once (~3 min on a laptop)
    python3 tools/run_tests.py test_vocab test_next   # these test files only (names as in flow/tests)
    python3 tools/run_tests.py --changed              # the test files for what this branch changed (against origin/main)
    python3 tools/run_tests.py --changed --checks     # before pushing: that, and CI's checks that need no browser (~15 s)
    python3 tools/run_tests.py --shard 1/2            # CI: one share of the website tests, balanced by measured time
    python3 tools/run_tests.py --ui [groups…]         # tools/ui_test.py, its groups in parallel (needs Playwright)
    python3 tools/run_tests.py --ui --shard 3/6       # CI: one share of the UI groups, in 2 processes at once (--procs N)
    python3 tools/run_tests.py --list [--ui] [--shard K/N]   # print what would run, run nothing
    git diff --name-only … | python3 tools/run_tests.py --ui-needed   # CI: ui=true unless no path can change the UI
    git diff --name-only … | python3 tools/run_tests.py --needs       # CI: ui= and web= (web=false: only the native apps)
    options: --jobs N (processes at once; default: the number of CPUs, at most 8)
             --out DIR (UI screenshots and ui-report.json, one folder per process; default /tmp/flow-ui-out)

Each website test file runs in its own process, loaded the way `python -m unittest discover -s tests` loads it (the
tests folder is on the import path, so one test file can import another), each with its own temporary database.
The front end is built first (tools/build_front.py), because a few tests read next.js and next.css.

The UI groups are the switches of tools/ui_test.py (phone, about, sprint …); UI_SHARDS puts each in one CI job, and
tests/test_ci.py fails when a group of ui_test.py is in none of them. Each UI process starts its own local server.
Everything CI runs is still run by CI on every pull request; this only makes the same runs shorter.
"""
import os, re, shutil, subprocess, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / 'flow'
TESTS = FLOW / 'tests'
# Seconds each file took in CI with 4 files at once on a 4-CPU hosted runner (PR #60, 2026-11-24): only used to
# balance the shares. A file not listed (new, or under 3 s) counts as DEFAULT_SECONDS; a wrong guess only makes one
# share a little longer.
SECONDS = {
    'test_ability_radar': 37, 'test_account_data': 28, 'test_adaptive': 124, 'test_admin_roles': 53,
    'test_ai_eval': 37, 'test_ai_stream': 3, 'test_atlas': 23, 'test_channels': 12, 'test_chat': 15, 'test_coach': 64,
    'test_continuity': 67, 'test_corpus': 34, 'test_corpus_v5': 3, 'test_daily_knowledge': 42, 'test_daily_line': 21,
    'test_exam_sprint': 21, 'test_feedback': 43, 'test_field': 76, 'test_fill_examples': 52,
    'test_flow_admin_console': 90, 'test_foundation': 52, 'test_growth': 118, 'test_guide': 7,
    'test_ielts_speaking': 33, 'test_lab': 46, 'test_learner': 116, 'test_learner_round': 15, 'test_learning': 26,
    'test_learning_loop': 36, 'test_learning_more': 42, 'test_learning_system': 39, 'test_login': 74, 'test_loop': 31,
    'test_media': 12, 'test_migration': 4, 'test_next': 169, 'test_pedagogy': 30, 'test_practice': 61,
    'test_practice_hub': 8, 'test_progress': 55, 'test_quota': 31, 'test_reference': 51, 'test_reliability': 49,
    'test_relisten': 37, 'test_rewrite_minimal': 26, 'test_survey': 33, 'test_ux_round': 15, 'test_vocab': 114,
    'test_welcome': 18, 'test_wordbook_registry': 19,
}
DEFAULT_SECONDS = 30
# The groups of tools/ui_test.py, one list per CI job. Seconds each group took alone on the MSI, 5 at a time
# (2026-11-25, tools/msi-run.sh): about 412, layout 269, home-app 168, phone 144, listen-speak 137, desktop 135,
# tablet 133, phone-land 131, sprint 118, a11y 114, start 72, progress 59, ux 53, ios-audio 48, wechat 34, backlog 33,
# platforms 32, swipe 28, wait 26, review-side 25, class 21, learner 20, privacy 20, updates 18, trial-survey 13.
# (2026-11-25: each of 5 shares came to about 450 s; 'about' alone is 412, the floor of a share.) Every group
# ui_test.py has must be in one (tests/test_ci.py checks): a new group goes into the shortest share.
UI_SHARDS = [
    # On the MSI, #840 took 590s here vs 1077s in share 6. Move the two short independent groups.
    # 2026-12-15: a11y (~160 s) here from share 6, the slowest share's UI step; this one finished 3 min before the rest.
    ['about', 'review-side', 'trial-survey', 'swipe', 'app-audio', 'a11y'],
    ['layout', 'sprint', 'platforms', 'class', 'devices', 'recite'],                # ~570 s + devices (B8, ~70 s) + recite (背稿, ~40 s)
    ['home-app', 'phone-land', 'progress', 'backlog', 'tour', 'privacy'],           # ~575 s
    ['english', 'tablet', 'ux', 'ios-audio', 'wait', 'updates'],                    # ~580 s
    ['one-screen', 'desktop', 'start', 'wechat', 'shell', 'learner'],               # ~570 s
    ['phone', 'listen-speak'],
]
# Seconds each group took alone on a laptop (2026-12-15, tools/ui_test.py with one group, 4 at a time; the groups wait
# more than they compute: one uses 0.15-0.4 of a core), only to split a share between its processes. A group not listed
# counts as UI_DEFAULT_SECONDS; wrong numbers make the split uneven, never a group missing (tests/test_ci.py).
UI_GROUP_SECONDS = {
    'about': 366, 'phone': 362, 'phone-land': 364, 'tablet': 362, 'desktop': 361, 'one-screen': 354, 'home-app': 347,
    'devices': 271, 'review-side': 210, 'shell': 176, 'tour': 162, 'ios-audio': 141, 'a11y': 132, 'layout': 93, 'wechat': 95,
    'backlog': 88, 'updates': 83, 'listen-speak': 82, 'privacy': 80, 'learner': 73, 'platforms': 71, 'ux': 70, 'class': 69,
    'app-audio': 69, 'recite': 67, 'english': 65, 'wait': 63, 'start': 61, 'progress': 56, 'trial-survey': 51, 'sprint': 49,
    'swipe': 49,
}
UI_DEFAULT_SECONDS = 100
UI_PROCESSES = 2  # processes one CI share runs at once (--procs N), each with its own server, database and out folder


def ui_processes(groups, n=UI_PROCESSES):
    """A share's groups split between n processes, the longest first into the one with least so far; every group once."""
    parts = [[] for _ in range(max(1, min(n, len(groups))))]
    load = [0] * len(parts)
    for g in sorted(groups, key=lambda g: (-UI_GROUP_SECONDS.get(g, UI_DEFAULT_SECONDS), g)):
        k = load.index(min(load))
        parts[k].append(g); load[k] += UI_GROUP_SECONDS.get(g, UI_DEFAULT_SECONDS)
    return [[g for g in groups if g in part] for part in parts]  # each keeps the share's own order


# Six shares since 2026-12-01 (the user's OK; tests.yml's ui-share matrix and ci_runner.UI_SHARES follow). The times are
# estimates on the MSI from main run 46609279738 (five shares: 609, 821, 787, 628, 590 s), each group's share of its total
# taken from the times above scaled by 1.3 (english ~217 s, one-screen ~195 s). On GitHub's machines a share takes about
# 1.4 times as long: about 10 minutes, under the job's limit. #576's own run on GitHub's machines (before devices): 539, 313,
# 639, 695, 403, 521 s; devices went into the lightest, share 2.


# What the UI tests depend on: the website (flow/, its pages, guide.md, corpus) and the tools that serve and drive it.
# A pull request that changes none of these (docs, the release and evaluation tools, …) skips the UI shares; any doubt
# (no list of paths, a path under flow/) runs them.
UI_INPUTS = ('flow/', 'tools/ui_test.py', 'tools/ui_server.py', 'tools/ui-fixtures/', 'tools/build_front.py',
             'tools/run_tests.py', 'tools/quiet.py', '.github/workflows/tests.yml')


# The native apps' folders and their own workflows (iOS 语流 20, desktop 语流 22, Android 语流 21), and native/, the
# FlowApp wrapper the apps share (docs/native-bridge.md §2; the site never loads it): nothing of the website is in them,
# so a pull request that changes only these needs neither the website nor the UI tests; the apps' workflows test them.
NATIVE_APPS = ('ios/', 'android/', 'desktop/', 'native/', '.github/workflows/ios.yml', '.github/workflows/android.yml',
               '.github/workflows/desktop.yml')


def web_needed(paths):
    paths = [p.strip() for p in paths if p.strip()]
    return not paths or any(not p.startswith(NATIVE_APPS) for p in paths)


def ui_needed(paths):
    paths = [p.strip() for p in paths if p.strip()]
    return not paths or any(p.startswith(UI_INPUTS) or (p.startswith('tools/test_') and p.endswith('.py')) for p in paths)


def test_files():
    return sorted(p.stem for p in TESTS.glob('test_*.py'))


def shares(names, n):
    """names split into n shares of about the same measured time: longest first, each into the lightest share."""
    out = [[] for _ in range(n)]
    load = [0] * n
    for name in sorted(names, key=lambda m: (-SECONDS.get(m, DEFAULT_SECONDS), m)):
        k = load.index(min(load))
        out[k].append(name)
        load[k] += SECONDS.get(name, DEFAULT_SECONDS)
    return [sorted(s) for s in out]


def shard_arg(argv):
    if '--shard' not in argv:
        return None
    m = re.fullmatch(r'(\d+)/(\d+)', argv[argv.index('--shard') + 1])
    if not m or not 1 <= int(m.group(1)) <= int(m.group(2)):
        sys.exit('--shard K/N with 1 <= K <= N')
    return int(m.group(1)), int(m.group(2))


def changed_files(base=None):
    # FLOW_CHANGED_BASE: what to compare with instead of origin/main (tools/msi-run.sh: the Mac's origin/main, as a ref of the run's own)
    base = base or os.getenv('FLOW_CHANGED_BASE') or 'origin/main'
    def git(*a):
        return subprocess.run(['git', *a], cwd=ROOT, capture_output=True, text=True).stdout.split('\n')
    merge_base = (git('merge-base', base, 'HEAD') or [''])[0].strip()
    names = git('diff', '--name-only', merge_base) if merge_base else []
    names += git('ls-files', '--others', '--exclude-standard')
    return sorted({n for n in names if n})


def tests_for(paths):
    """The website test files that check what these paths changed: a changed test file itself, and every test file
    that imports a changed module of flow/ by name (one level: app.py imports nearly everything, so following
    imports through app would select the whole suite). Front-end parts select the tests that read next.js / next.css."""
    files = test_files()
    text = {m: (TESTS / f'{m}.py').read_text(encoding='utf-8') for m in files}
    pick = set()
    for p in paths:
        path = Path(p)
        if p.startswith('flow/tests/test_') and path.stem in text:
            pick.add(path.stem)
        elif p.startswith('flow/') and path.suffix == '.py' and path.parent.name == 'flow':
            mod = re.escape(path.stem)
            pick |= {m for m, t in text.items() if re.search(rf'^\s*(?:import [\w ,]*\b{mod}\b|from {mod} import)', t, re.M)}
        elif p.startswith('flow/public/'):
            pick |= {m for m, t in text.items() if re.search(r'next\.(?:js|css)|src/next|public/', t)}
        elif p.startswith('flow/corpus_data/'):
            pick |= {m for m, t in text.items() if 'corpus_data' in t} | {'test_corpus_v5', 'test_package'} & set(files)
        elif p.startswith(('tools/release-files.txt', 'flow/upgrade.sh')):
            pick |= {'test_package', 'test_guide', 'test_wordbooks_open'} & set(files)
    return sorted(pick)


# CI's checks that need no browser and take seconds (tests.yml: the frontend job, and the policy tests of backend 1/2):
# the repository's own tests (tests/: every shipped file in tools/release-files.txt, the CI setup, the ledger), the
# front end built from its parts, the dictionary matching its sources, every script the site serves parsing (when node
# is there), and the guide's test (test_guide, added to the test files). Before pushing they catch what used to fail a
# whole CI round (PR #240: a file missing from release-files.txt).
SERVED_JS = ['flow/public/next.js', 'flow/public/sw.js', 'flow/public/survey.js', 'flow/public/about.js', 'xmc-admin/admin.js']


# tests/ as CI runs them, less the classes that need the files a release builds (the guide PDF: tools/release.py
# check's part, after build_release.py --here); tools/release-files.txt's own checks (ReleaseListTests) stay
NEEDS_BUILT = {'ReleaseTests'}
POLICY_TESTS = f"""import sys, unittest
def flat(s):
    for t in s:
        yield from (flat(t) if isinstance(t, unittest.TestSuite) else [t])
tests = [t for t in flat(unittest.defaultTestLoader.discover('tests', top_level_dir='tests')) if type(t).__name__ not in {NEEDS_BUILT!r}]
sys.exit(not unittest.TextTestRunner(verbosity=0).run(unittest.TestSuite(tests)).wasSuccessful())
"""


def run_checks():
    steps = [('policy tests (tests/)', [sys.executable, '-c', POLICY_TESTS]),
             ('front end built from its parts', [sys.executable, 'tools/build_front.py']),
             ('dictionary matches its sources', [sys.executable, 'tools/build_dictionary.py', '--check']),
             ('scripts and styles run in Safari 15.0', [sys.executable, 'tools/check_compat.py'])]
    node = shutil.which('node')
    steps += [(f'{js} parses', [node, '--check', js]) for js in SERVED_JS] if node else []
    bad = []
    for label, cmd in steps:
        t0 = time.time()
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        print(f"{'ok  ' if r.returncode == 0 else 'FAIL'} check  {label:<34} {time.time() - t0:5.1f}s", flush=True)
        if r.returncode:
            bad.append(label)
            print('\n'.join((r.stdout + r.stderr).strip().splitlines()[-25:]))
    if not node:
        print('     check  (no node here: the served scripts are not parsed; CI does that)')
    return bad


def jobs(argv):
    if '--jobs' in argv:
        return max(1, int(argv[argv.index('--jobs') + 1]))
    return max(1, min(8, os.cpu_count() or 2))


# In CI a test that skips because the machine lacks a program it needs is a test that did not run: it fails the share
MISSING_TOOL = re.compile(r'\bnode\b|\bno (?:age|ssh-keygen)\b', re.I)


def skip_reasons(out):
    """The reasons of the tests unittest -v reports as skipped."""
    return [m[1] if m[1] is not None else m[2] for m in re.finditer(r"""\bskipped (?:'([^']*)'|"([^"]*)")""", out)]


def run_files(names, workers):
    """Each file in its own process; prints one line per file as it finishes and the full output of a failed one."""
    def one(m):
        t = time.time()
        r = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', f'{m}.py', '-v'],
                           cwd=FLOW, capture_output=True, text=True)
        out = r.stdout + r.stderr
        ran = re.search(r'^Ran (\d+) tests?', out, re.M)
        return m, r.returncode, time.time() - t, int(ran.group(1)) if ran else 0, out, skip_reasons(out)
    t0, results = time.time(), []
    order = sorted(names, key=lambda m: -SECONDS.get(m, DEFAULT_SECONDS))  # the long ones first, so none is left for last
    ci = os.environ.get('GITHUB_ACTIONS') == 'true'
    with ThreadPoolExecutor(workers) as ex:
        for m, rc, dt, ran, out, skipped in ex.map(one, order):
            missing = [why for why in skipped if ci and MISSING_TOOL.search(why)]
            bad = bool(rc or ran == 0 or missing)
            results.append((m, bad, ran, skipped))
            print(f"{'FAIL' if bad else 'ok  '} {m:<28} {ran:4d} tests {dt:6.1f}s"
                  + (f'  {len(skipped)} skipped' if skipped else ''), flush=True)
            if missing:
                print(f'     {len(missing)} skipped for a missing tool, which fails in CI: {", ".join(sorted(set(missing)))}')
            if rc or ran == 0:
                print(out[-12000:], flush=True)
    failed = [m for m, bad, _, _ in results if bad]
    total = sum(ran for _, _, ran, _ in results)
    reasons = Counter(why for *_, skipped in results for why in skipped)
    if reasons:
        print('\nskipped: ' + '; '.join(f'{n} × {why}' for why, n in reasons.most_common()))
    print(f'\n{total} tests in {len(results)} files ({sum(reasons.values())} skipped), {time.time() - t0:.0f}s with {workers} at once; '
          + (f'FAILED: {" ".join(failed)}' if failed else 'all passed'), flush=True)
    return 1 if failed else 0


UI_TEST = ROOT / 'tools' / 'ui_test.py'
UI_PROCESS_SECONDS = 30 * 60  # one process that has not ended by then is killed, and its share fails


def run_ui(out, groups_per_process, workers, show_all=False):
    """tools/ui_test.py once per list of groups, each process with its own server and out dir. Every process is waited
    for; one that failed, crashed, was killed or checked nothing fails the whole run, named by its groups."""
    import json, signal

    def one(k_groups):
        k, groups = k_groups
        d = Path(out) / f'shard-{k}'
        t = time.time()
        # its own process group: on a timeout the browsers and the server it started go with it
        p = subprocess.Popen([sys.executable, str(UI_TEST), str(d), *groups], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try:
            text, _ = p.communicate(timeout=UI_PROCESS_SECONDS)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            text = (p.communicate()[0] or '') + f'\nTIMED OUT: killed after {UI_PROCESS_SECONDS // 60} minutes\n'
        else:
            try:
                os.killpg(p.pid, signal.SIGKILL)  # what the process left behind (a server, a browser)
            except OSError:
                pass
        try:
            rep = json.loads((d / 'ui-report.json').read_text())
        except (OSError, ValueError):
            rep = {'total': 0, 'failed': []}
        return k, groups, p.returncode, time.time() - t, rep, text
    bad = []
    with ThreadPoolExecutor(workers) as ex:
        for k, groups, rc, dt, rep, text in ex.map(one, list(enumerate(groups_per_process, 1))):
            ok = rc == 0 and rep['total'] > 0  # a share that checked nothing is a mistake, not a pass
            print(text if not ok or show_all else '', end='')
            print(f"{'ok  ' if ok else 'FAIL'} ui {' '.join(groups)}: {rep['total'] - len(rep['failed'])}/{rep['total']} checks, {dt:.0f}s"
                  + ('' if ok or rc == 0 else f' (exit {rc})'), flush=True)
            if not ok:
                bad.append(' '.join(groups))
                for f in rep['failed'][:40]:
                    print(f"  FAIL [{f.get('device')}] {f.get('check')}: {str(f.get('detail', ''))[:300]}")
    print('UI: ' + (f'FAILED: {"; ".join(bad)}' if bad else 'all passed') + f' (screenshots and ui-report.json in {out}/shard-*)')
    return 1 if bad else 0


def main(argv):
    if '--needs' in argv:
        paths = sys.stdin.read().splitlines()
        print(f"ui={'true' if ui_needed(paths) else 'false'}\nweb={'true' if web_needed(paths) else 'false'}")
        return 0
    if '--ui-needed' in argv:
        print('ui=' + ('true' if ui_needed(sys.stdin.read().splitlines()) else 'false'))
        return 0
    shard, listing = shard_arg(argv), '--list' in argv
    words = [a for k, a in enumerate(argv) if not a.startswith('--') and (k == 0 or argv[k - 1] not in ('--shard', '--jobs', '--out', '--procs'))]
    if '--ui' in argv:
        out = argv[argv.index('--out') + 1] if '--out' in argv else '/tmp/flow-ui-out'
        if shard:
            if shard[1] != len(UI_SHARDS):
                sys.exit(f'--ui --shard K/{len(UI_SHARDS)}')
            procs = int(argv[argv.index('--procs') + 1]) if '--procs' in argv else UI_PROCESSES
            plan = ui_processes(UI_SHARDS[shard[0] - 1], procs)
        else:
            plan = [[g] for g in words] if words else UI_SHARDS
        if listing:
            print('\n'.join(' '.join(p) for p in plan)); return 0
        workers = len(plan) if shard else min(jobs(argv), len(plan))
        # built once here, so the servers the processes start (tools/ui_server.py builds too) find it current
        subprocess.run([sys.executable, str(ROOT / 'tools' / 'build_front.py')], check=True, stdout=subprocess.DEVNULL)
        return run_ui(out, plan, workers, show_all=bool(shard))
    bad = run_checks() if '--checks' in argv else []
    if '--changed' in argv:
        paths = changed_files()
        names = tests_for(paths)
        print(f'{len(paths)} changed files -> {len(names)} test files: {" ".join(names) or "(none)"}')
    elif words:
        names = [w if w.startswith('test_') else 'test_' + w for w in words]
        unknown = [n for n in names if not (TESTS / f'{n}.py').exists()]
        if unknown:
            sys.exit(f'no such test file in flow/tests: {unknown}')
    else:
        names = test_files()
    if '--checks' in argv and 'test_guide' not in names:
        names = [*names, 'test_guide']
    if shard:
        names = shares(names, shard[1])[shard[0] - 1]
    if listing:
        print('\n'.join(names)); return 0
    rc = 0
    if names:
        subprocess.run([sys.executable, str(ROOT / 'tools' / 'build_front.py')], check=True, stdout=subprocess.DEVNULL)
        rc = run_files(names, jobs(argv))
    if bad:
        print(f'checks FAILED: {"; ".join(bad)}')
    return rc or (1 if bad else 0)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
