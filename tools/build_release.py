#!/usr/bin/env python3
"""The files a release installs that git does not keep: made from their sources, once per commit, when it is released.

    python3 tools/build_release.py --here           # build them in this checkout (tests, the local site); the PDF
                                                    #   only when guide.md or a screenshot changed since it was made
    python3 tools/build_release.py --front          # only next.js and next.css (no browser needed)
    python3 tools/build_release.py <commit>         # a release build (tools/deploy.sh --beta): prints the commit to deploy
    python3 tools/build_release.py --reuse <commit> # the release build made earlier for <commit> (tools/deploy.sh for 语流)
    python3 tools/build_release.py --dry-run <commit>  # build and check, commit locally, push and tag nothing
    python3 tools/build_release.py --beta-build b<K>   # the build the 内测版 installed as b<K>, checked (deploy.sh --notes)
    python3 tools/build_release.py --notes <build> <commit>  # 更新记录发布: <commit> = the main commit <build> was made from
                                                    #   + only flow/corpus_data/updates.json; its build copies <build>'s
                                                    #   generated files as they are (deploy.sh --notes=b<K>)
    python3 tools/build_release.py --log-check r<last> <build> r<N> [--notes]  # 语流's update log keeps every entry
                                                    #   (r<last>: the newest request that names a build, failed or not)

GENERATED are next.js and next.css (tools/build_front.py joins flow/public/src/next/*) and the 操作指南 PDF with its
manifest.json (tools/build_guide.py prints guide.md and its screenshots with Chrome). They are listed in
tools/release-files.txt like every other file the server installs, but .gitignore keeps them out of commits, so two
pull requests can no longer conflict over them.

A release build of <commit>
1. checks <commit> out in a temporary worktree and builds the generated files there;
2. checks them the way the tests checked them while they were committed: tools/build_front.py --check, the guide's
   manifest matches guide.md and every screenshot and the PDF's hash, header and size (flow/tests/test_guide.py with
   FLOW_REQUIRE_BUILT=1), and node --check on next.js when Node is installed; and the PDF embeds a Chinese font (a
   machine without one prints boxes: .github/workflows/beta.yml installs Noto Sans CJK on the runner);
3. commits them on top of <commit>: one commit whose parent is <commit> and which adds only these files, pushed as
   the tag build-<first 12 hex of commit>.
deploy.sh then deploys that build commit like any other commit: the server's flow-pull.sh fetches it through jsDelivr and
checks every file against the manifest computed from git (tools/release_manifest.py), unchanged. The 内测版 gets the
build first; 语流 later gets the same build commit (--reuse), so both sites install the same bytes. Building the same
commit again reuses its tag, so a retried release installs the same bytes too.

A commit from before this (the generated files still in git) is released as it is, after the same checks.

更新记录发布 (the owner, 2026-12-01: main is no longer frozen for a 语流 release). When the owner says 「发」 for a build the
内测版 has run (b<K>), the learner update log (flow/corpus_data/updates.json) for that release is written afterwards, as
one commit N whose only parent is the main commit M that b<K> was built from and which changes only that file. Its
release build copies M's generated files from the build b<K> installed (build-<M12>) instead of building them again:
none of them is made from updates.json, and the PDF is not printed byte for byte the same twice. So 语流 installs the
bytes the 内测版 ran, except the update log. The build is still a commit whose parent is N and which adds only the
generated files, tagged build-<N12>, so the server checks it like any other.
Every 语流 release keeps the update log's earlier entries (--log-check): a build cut from main before N reached main
would otherwise drop the entry learners just read.
Output: the commit to deploy on stdout, everything else on stderr.
"""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONT = ('flow/public/next.js', 'flow/public/next.css')
GUIDE = ('flow/public/guide/flow-guide.pdf', 'flow/public/guide/manifest.json')
GENERATED = FRONT + GUIDE
NOTES_FILES = ('flow/corpus_data/updates.json',)  # all a 更新记录 release may change on top of a build the 内测版 ran


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def git(*a, cwd=ROOT, check=True):
    r = subprocess.run(['git', *a], cwd=str(cwd), capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"git {' '.join(a)}: {r.stderr.strip()}")
    return r.stdout.strip() if r.returncode == 0 else None


def run(cmd, cwd, env=None):
    r = subprocess.run(cmd, cwd=str(cwd), env=env, stdout=sys.stderr, stderr=sys.stderr)
    if r.returncode:
        raise SystemExit(f"failed ({r.returncode}): {' '.join(map(str, cmd))}")


def tag_of(sha):
    return 'build-' + sha[:12]


def python_with_playwright():
    """Python 3.11+ with Playwright: build_guide.py prints with it, and the guide's tests import the app."""
    seen = []
    for c in (os.environ.get('FLOW_PLAYWRIGHT_PYTHON'), sys.executable, shutil.which('python3.11'), shutil.which('python3')):
        if c and c not in seen:
            seen.append(c)
            ok = subprocess.run([c, '-c', 'import sys, playwright.sync_api; assert sys.version_info >= (3, 11)'], capture_output=True)
            if ok.returncode == 0:
                return c
    raise SystemExit('no Python 3.11 with Playwright to print the guide PDF: python3.11 -m pip install playwright==1.49.1 '
                     '(it drives the installed Google Chrome), or set FLOW_PLAYWRIGHT_PYTHON to one')


def guide_is_current(tree):
    """The PDF and manifest in `tree` were made from its guide.md and screenshots as they are now."""
    d = Path(tree) / 'flow/public/guide'
    try:
        m = json.loads((d / 'manifest.json').read_text())
        pdf = (d / 'flow-guide.pdf').read_bytes()
    except (OSError, ValueError):
        return False
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    shots = {p.stem for p in d.glob('*.jpg')}
    return (m.get('source_sha256') == sha(d / 'guide.md') and m.get('pdf_sha256') == hashlib.sha256(pdf).hexdigest()
            and set(m.get('shots', {})) <= shots and all(sha(d / f'{s}.jpg') == h for s, h in m.get('shots', {}).items()))


def build(tree, front=True, guide=True):
    if front:
        run([sys.executable, 'tools/build_front.py'], tree)
    if guide:
        run([python_with_playwright(), 'tools/build_guide.py'], tree)


def pdf_fonts(path):
    """The font names a PDF embeds (Chrome writes most of them inside compressed streams)."""
    data = Path(path).read_bytes()
    blobs = [data]
    for m in re.finditer(rb'stream\r?\n', data):
        try:
            blobs.append(zlib.decompress(data[m.end():data.find(b'endstream', m.end())]))
        except zlib.error:
            pass
    return sorted({n.split(b'+')[-1].decode('latin1') for b in blobs for n in re.findall(rb'/(?:BaseFont|FontName)\s*/([^\s/>\]]+)', b)})


CHINESE_FONTS = ('PingFang', 'Hiragino', 'CJK', 'SourceHan', 'NotoSansSC', 'NotoSerifSC', 'YaHei', 'WenQuanYi')


def verify(tree):
    """The checks the tests made on these files while they were committed, made on the files about to ship."""
    pdf = Path(tree) / GUIDE[0]
    fonts = pdf_fonts(pdf)
    log(f'guide PDF: {pdf.stat().st_size // 1024} KB, fonts: {", ".join(fonts)}')
    if not any(c.lower() in f.lower() for f in fonts for c in CHINESE_FONTS):
        raise SystemExit('the guide PDF embeds no Chinese font (its text would print as boxes): install one, e.g. fonts-noto-cjk')
    run([sys.executable, 'tools/build_front.py', '--check'], tree)
    if (Path(tree) / 'tools' / 'check_compat.py').exists():  # the scripts still run in Safari 15.0 (from 2026-11-25)
        run([sys.executable, 'tools/check_compat.py'], tree)
    if shutil.which('node'):
        for name in FRONT:
            if name.endswith('.js'):
                run(['node', '--check', name], tree)
    env = {**os.environ, 'FLOW_REQUIRE_BUILT': '1'}  # test_guide: a missing PDF fails instead of being skipped
    run([python_with_playwright(), '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_guide.py'], Path(tree) / 'flow', env)


def existing_build(sha):
    """The build commit tagged for sha on GitHub, checked: its parent is sha and it adds only generated files."""
    tag = tag_of(sha)
    if not git('ls-remote', '--tags', 'origin', f'refs/tags/{tag}'):
        return None
    git('fetch', '-q', 'origin', f'+refs/tags/{tag}:refs/tags/{tag}')
    build_sha = git('rev-parse', f'{tag}^{{commit}}')
    parent = git('rev-parse', f'{build_sha}^')
    extra = set(git('diff', '--no-renames', '--name-only', sha, build_sha).split()) - set(GENERATED)
    if parent != sha or extra:
        raise SystemExit(f'tag {tag} is not a build of {sha[:12]} (parent {parent[:12]}, other files {sorted(extra)[:5]}): '
                         f'delete the tag on GitHub and release again')
    return build_sha


def tracked_at(sha):
    return set(git('ls-tree', '-r', '--name-only', sha, '--', *GENERATED).split())


def release(sha, reuse_only=False, push=True):
    sha = git('rev-parse', f'{sha}^{{commit}}')
    found = existing_build(sha) if push else None
    if found:
        log(f'{tag_of(sha)}: the build of {sha[:12]} made earlier ({found[:12]}), installed as it is')
        return found
    missing = [n for n in GENERATED if n not in tracked_at(sha)]
    if reuse_only and missing:
        raise SystemExit(f'no release build of {sha[:12]} yet (tag {tag_of(sha)}): it is made by tools/deploy.sh --beta {sha[:12]}')
    tmp = tempfile.mkdtemp(prefix='flow-build-')
    tree = Path(tmp) / 'tree'
    try:
        git('worktree', 'add', '-q', '--detach', str(tree), sha)
        if not missing:
            log(f'{sha[:12]} still has the generated files in git: checking them, then it is released as it is')
            verify(tree)
            return sha
        log(f'building for {sha[:12]}: {", ".join(Path(n).name for n in missing)}')
        build(tree, front=any(n in FRONT for n in missing), guide=any(n in GUIDE for n in missing))
        verify(tree)
        git('add', '-f', '--', *missing, cwd=tree)
        subject = git('log', '-1', '--format=%s', sha)
        git('commit', '-q', '--no-verify', '-m', f'build {sha[:12]}: the files a release builds ({subject})'[:200], '-m',
            f'Source: {sha}\nBuilt by tools/build_release.py: {", ".join(missing)}', cwd=tree)
        build_sha = git('rev-parse', 'HEAD', cwd=tree)
        if not push:
            log(f'dry run: build {build_sha[:12]} made and checked, not pushed: {git("diff", "--stat", sha, build_sha, cwd=tree)}')
            return build_sha
        git('push', '-q', 'origin', f'{build_sha}:refs/tags/{tag_of(sha)}', cwd=tree)
        git('tag', '-f', tag_of(sha), build_sha)
        log(f'pushed {tag_of(sha)} = {build_sha[:12]} (adds {len(missing)} files to {sha[:12]})')
        return build_sha
    finally:
        git('worktree', 'remove', '--force', str(tree), check=False)
        shutil.rmtree(tmp, ignore_errors=True)


def beta_build(btag):
    """The build the 内测版 installed as b<K>: the first word of that tag's REQUEST, which must be a tag on the
    release-beta branch and a request in its REQUEST history (what tools/deploy.sh checks before any 语流 release)."""
    if not re.fullmatch(r'b\d+', btag or ''):
        raise SystemExit(f'{btag!r}: --notes takes a 内测版 tag, b<N>')
    if not git('ls-remote', '--tags', 'origin', f'refs/tags/{btag}'):  # GitHub, not a tag left on this Mac
        raise SystemExit(f'{btag} is not a tag on GitHub: the 内测版 never ran it')
    git('fetch', '-q', 'origin', '+refs/heads/release-beta:refs/remotes/origin/release-beta', f'+refs/tags/{btag}:refs/tags/{btag}')
    if git('merge-base', '--is-ancestor', btag, 'origin/release-beta', check=False) is None:
        raise SystemExit(f'{btag} is not on the release-beta branch: it is no 内测版 release')
    line = (git('show', f'{btag}:REQUEST', check=False) or '').split('\n')[0]
    first = line.split()
    if not first or not re.fullmatch(r'[0-9a-f]{40}', first[0]):
        raise SystemExit(f'{btag} names no build in its REQUEST (an empty request installs nothing)')
    history = git('log', '-p', '--format=', 'origin/release-beta', '--', 'REQUEST')
    if not re.search(rf'^\+{first[0]} ', history, re.M):
        raise SystemExit(f'{first[0][:12]} ({btag}) was never requested on the 内测版')
    have(first[0], re.search(r'\bref=(build-[0-9a-f]{12})\b', line))
    return first[0]


def have(sha, ref=None):
    """Make sure the commit is here: a build commit is reachable only from its build-<sha12> tag, which a plain
    `git fetch` does not bring along."""
    if ref:
        git('fetch', '-q', 'origin', f'+refs/tags/{ref.group(1)}:refs/tags/{ref.group(1)}', check=False)
    if git('cat-file', '-e', f'{sha}^{{commit}}', check=False) is None:
        git('fetch', '-q', 'origin', sha, check=False)
    if git('cat-file', '-e', f'{sha}^{{commit}}', check=False) is None:
        raise SystemExit(f'{sha[:12]} is not on GitHub (fetched its tag and the commit itself)')
    return sha


def notes_release(tried, sha, push=True):
    """The release build of sha, a 更新记录 commit on top of the main commit `tried` was built from: checked, then
    tried's generated files copied onto sha as they are (see above), pushed as build-<sha12>."""
    tried = git('rev-parse', f'{have(tried)}^{{commit}}')
    sha = git('rev-parse', f'{sha}^{{commit}}')
    base = git('rev-parse', f'{tried}^', check=False)
    if not base or existing_build(base) != tried:
        raise SystemExit(f'{tried[:12]} is not the release build of a main commit (tag {tag_of(base or tried)}): '
                         f'pick a 内测版 build made by tools/build_release.py')
    parents = git('rev-list', '--parents', '-n1', sha).split()[1:]
    if parents != [base]:
        raise SystemExit(f'{sha[:12]} must have one parent, {base[:12]} (the main commit {tried[:12]} was built from); '
                         f'it has {", ".join(p[:12] for p in parents) or "none"}')
    changed = set(git('diff', '--no-renames', '--name-only', base, sha).split())
    if changed != set(NOTES_FILES):
        raise SystemExit(f'{sha[:12]} may change only {", ".join(NOTES_FILES)} on top of {base[:12]}; it also changes '
                         f'{", ".join(sorted(changed - set(NOTES_FILES))[:8]) or "nothing"}')
    if tracked_at(sha):
        raise SystemExit(f'{sha[:12]} keeps generated files in git: release it the usual way')
    found = existing_build(sha) if push else None
    if not found:
        tmp = tempfile.mkdtemp(prefix='flow-notes-')
        tree = Path(tmp) / 'tree'
        try:
            git('worktree', 'add', '-q', '--detach', str(tree), sha)
            git('checkout', tried, '--', *GENERATED, cwd=tree)  # the bytes the 内测版 installed, staged as they are
            if (tree / 'flow/tests/test_updates.py').exists():  # the update log's own rules, on the commit itself
                run([python_with_playwright(), '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_updates.py'], tree / 'flow')
            subject = git('log', '-1', '--format=%s', sha)
            git('commit', '-q', '--no-verify', '-m', f'build {sha[:12]}: the files a release builds ({subject})'[:200], '-m',
                f'Source: {sha}\nCopied from {tag_of(base)} ({tried[:12]}), the build the 内测版 ran, by tools/build_release.py '
                f'--notes: {", ".join(GENERATED)}', cwd=tree)
            found = git('rev-parse', 'HEAD', cwd=tree)
            if push:
                git('push', '-q', 'origin', f'{found}:refs/tags/{tag_of(sha)}', cwd=tree)
                git('tag', '-f', tag_of(sha), found)
                log(f'pushed {tag_of(sha)} = {found[:12]} ({tag_of(base)} with only the update log changed)')
            else:
                log(f'dry run: build {found[:12]} made, not pushed')
        finally:
            git('worktree', 'remove', '--force', str(tree), check=False)
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        log(f'{tag_of(sha)}: the build of {sha[:12]} made earlier ({found[:12]})')
    diff = set(git('diff', '--no-renames', '--name-only', tried, found).split())
    if diff != set(NOTES_FILES):  # what 语流 gets differs from what the 内测版 ran in the update log and nothing else
        raise SystemExit(f'{found[:12]} differs from {tried[:12]} in {", ".join(sorted(diff)) or "nothing"}, '
                         f'not only {", ".join(NOTES_FILES)}')
    return found


def released_ids(commit):
    """The ids of the released entries in a commit's learner update log, newest first ([] when it has none)."""
    have(commit)
    raw = git('show', f'{commit}:{NOTES_FILES[0]}', check=False)  # None: no update log in that commit yet
    if not raw:
        return []
    try:
        entries = json.loads(raw).get('released') or []
    except (ValueError, AttributeError):
        raise SystemExit(f'{commit[:12]}: {NOTES_FILES[0]} is not the update log (JSON with "released")')
    return [e['id'] for e in entries if isinstance(e, dict) and e.get('id')]


def id_number(i):
    m = re.fullmatch(r'r(\d+)', i or '')
    return int(m.group(1)) if m else None


def notes_on(build, main):
    """build is a 更新记录 build on main: build^ has main as its only parent and changes only the update log."""
    note = git('rev-parse', f'{build}^', check=False)
    if not main or not note or git('rev-list', '--parents', '-n1', note).split()[1:] != [main]:
        return False
    return set(git('diff', '--no-renames', '--name-only', main, note).split()) == set(NOTES_FILES)


def last_release_build(tag):
    """The build in the newest r<N> request at or before `tag` that names one (r1, r2 tested the channel with empty
    requests), fetched; None before the first. A request that failed still counts: it is what 语流 was last asked for."""
    for n in range(id_number(tag), 0, -1):
        git('fetch', '-q', 'origin', f'+refs/tags/r{n}:refs/tags/r{n}', check=False)
        line = (git('show', f'r{n}:REQUEST', check=False) or '').split('\n')[0]
        first = line.split()
        if first and re.fullmatch(r'[0-9a-f]{40}', first[0]):
            return have(first[0], re.search(r'\bref=(build-[0-9a-f]{12})\b', line))
    return None


def check_update_log(before, build, tag, notes=False):
    """语流's update log may only grow: build has every released entry the build before (the last r<N> request) had.
    A 更新记录 release (notes) also brings a newer entry, numbered at most as this release (a request that fails still
    uses its tag up on the server, so a later try may keep the entry's id). Trying again after a failed request needs
    no newer entry: the same build again, or a 更新记录 build on the same main commit (its wording changed)."""
    old, new = released_ids(before), released_ids(build)
    lost = [i for i in old if i not in new]
    if lost:
        raise SystemExit(f'{build[:12]} drops {", ".join(lost)} from the update log that 语流 shows now ({before[:12]}): '
                         f'merge the update log commit into main first, or release a build that has it')
    if notes and build != before and not notes_on(before, git('rev-parse', f'{build}^^', check=False)):
        top = max([id_number(i) or 0 for i in old] or [0])
        newest = id_number(new[0]) if new else None
        if newest is None or not top < newest <= (id_number(tag) or 0):
            raise SystemExit(f'{build[:12]}: the newest update log entry is {new[0] if new else "none"}; a 更新记录 release '
                             f'{tag} needs a new one after r{top}, numbered at most {tag}')
    return new


def main(argv):
    if '--here' in argv or '--front' in argv:
        guide = '--here' in argv and not guide_is_current(ROOT)
        build(ROOT, front=True, guide=guide)
        log('next.js, next.css built' + ('; guide PDF printed' if guide else '; guide PDF already matches guide.md' if '--here' in argv else ''))
        return 0
    words = [a for a in argv if not a.startswith('--')]
    # each of these takes its own words, or nothing runs: a wrong count must never fall through to a build and push
    if '--log-check' in argv:
        if len(words) != 3 or '--beta-build' in argv or not re.fullmatch(r'r\d+', words[2]):
            raise SystemExit(__doc__)
        before = last_release_build(words[0]) if re.fullmatch(r'r\d+', words[0]) else have(words[0])
        if before:
            check_update_log(git('rev-parse', f'{before}^{{commit}}'), git('rev-parse', f'{words[1]}^{{commit}}'), words[2],
                             notes='--notes' in argv)
        return 0
    if '--beta-build' in argv:
        if len(words) != 1 or '--notes' in argv:
            raise SystemExit(__doc__)
        print(beta_build(words[0]))
        return 0
    if '--notes' in argv:
        if len(words) != 2:
            raise SystemExit(__doc__)
        print(notes_release(words[0], words[1], push='--dry-run' not in argv))
        return 0
    if len(words) != 1:
        raise SystemExit(__doc__)
    print(release(words[0], reuse_only='--reuse' in argv, push='--dry-run' not in argv))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
