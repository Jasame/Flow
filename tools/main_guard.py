#!/usr/bin/env python3
"""Stop the line when main is red, and name the pull requests that may have turned it red.

    python3 tools/main_guard.py check        # tests.yml 'changes' job, on a pull request: fails while main is red
    python3 tools/main_guard.py after-main   # main-guard.yml, after each Tests run on main finishes
    python3 tools/main_guard.py after-main --run-id 45874382676 --dry-run   # what it would do for that run; no writes

Why (2026-11-26): pull requests are tested on the main they branched from, not on the main they merge into. #528 and
#531 each passed and touched no file in common; merged together, main was red from 18:14 to 19:04, and every pull
request merged in those 50 minutes landed on a red main. A merge queue would catch this, but a personal account's
repository has none.

check: reads main's latest finished Tests run (runs cancelled or skipped are passed over). When it failed, this prints
the link and fails, so the pull request's run stops in its first job, takes no machine, and auto-merge waits. A pull
request with the label fix-main is not stopped (tests.yml skips the step; the label is also read live, so adding it and
re-running works): that is how the fix gets in. Anything that cannot be asked (an API error) lets the run go on.

after-main: when a run on main fails and the one before it passed, this finds the last green commit, the pull requests
merged since then (the suspects), and the failing tests (the FAIL/ERROR lines of the failed jobs' logs), and comments
on each suspect once. When a run on main passes and the one before it failed, this re-runs each pull request's newest
run that `check` stopped while main was red, so auto-merge goes on by itself.

Only the run's own token is used (tests.yml: actions read; main-guard.yml: actions write to re-run, pull-requests write
to comment). No secret is involved.
"""
import argparse, json, os, re, sys, urllib.error, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ci_runner import api_for  # noqa: E402

WORKFLOW = 'tests.yml'
LABEL = 'fix-main'
STEP = 'main is green'  # the start of the tests.yml step name `check` runs in
MARK = '<!-- main-guard:{} -->'
MAX_LINES = 12          # failing-test lines quoted in a comment
MAX_LOGS = 4            # failed job logs read


def main_runs(api, pages=2):
    """main's finished push runs of Tests, newest first."""
    runs = []
    for page in range(1, pages + 1):
        got = api('GET', f'actions/workflows/{WORKFLOW}/runs?branch=main&event=push&status=completed'
                         f'&per_page=50&page={page}').get('workflow_runs', [])
        runs += got
        if len(got) < 50:
            break
    runs.sort(key=lambda r: (r['created_at'], r['id']), reverse=True)
    return runs


def settled(runs):
    """Only runs that passed or failed say whether main is green: cancelled (a newer merge took its place, the MSI
    watch stopped it) and skipped runs say nothing."""
    return [r for r in runs if r.get('conclusion') in ('success', 'failure')]


# ---------------------------------------------------------------- check (a pull request's run)

def check(api, pr=None, out=print):
    try:
        if pr and any(l['name'] == LABEL for l in api('GET', f'issues/{pr}/labels')):
            out(f'main-guard: #{pr} has the label {LABEL}; going on')
            return 0
        runs = settled(main_runs(api, pages=1))
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        out(f'main-guard: could not read main\'s runs ({e}); going on')
        return 0
    if not runs:
        out('main-guard: no finished run on main yet; going on')
        return 0
    last = runs[0]
    if last['conclusion'] == 'success':
        out(f"main-guard: main is green ({last['head_sha'][:8]}, {last['html_url']})")
        return 0
    out(f"::error title=main is red::main's tests failed at {last['head_sha'][:8]}: {last['html_url']}")
    out('This run stops here, so nothing more lands on a red main. It starts again by itself when main is green.')
    out(f'A pull request that fixes main: add the label {LABEL}, then re-run this run (or push again).')
    return 1


# ---------------------------------------------------------------- after-main (main-guard.yml)

def neighbours(runs, run_id):
    """The run, the settled run before it, the last green run before it, and the first run of its red streak."""
    by_id = {r['id']: r for r in runs}
    run = by_id.get(run_id)
    if run is None:
        raise KeyError(f'run {run_id} is not among main\'s finished runs')
    older = [r for r in settled(runs) if (r['created_at'], r['id']) < (run['created_at'], run['id'])]
    previous = older[0] if older else None
    green = next((r for r in older if r['conclusion'] == 'success'), None)
    streak = [run] + [r for r in older if green is None or (r['created_at'], r['id']) > (green['created_at'], green['id'])]
    return run, previous, green, streak[-1]


PR_MERGE = re.compile(r'^Merge pull request #(\d+) ')


def suspects(api, green_sha, head_sha):
    """The pull requests merged into main after green_sha, up to and with head_sha (merge commits, newest first)."""
    cmp = api('GET', f'compare/{green_sha}...{head_sha}')
    found = []
    for c in cmp.get('commits', []):
        m = PR_MERGE.match(c['commit']['message'])
        if m and int(m.group(1)) not in found:
            found.append(int(m.group(1)))
    # Only when no merge commit is found at all are squash/rebase merges looked up (via the head commit). Today every
    # pull request lands as a merge commit; if merges and squashes are ever mixed, squashed ones in the range are missed.
    if not found:  # a squash or rebase merge has no merge commit: ask which pull request the head commit came from
        found = [p['number'] for p in api('GET', f'commits/{head_sha}/pulls') if p.get('merged_at')]
    return list(reversed(found))


FAIL_LINE = re.compile(r'^(FAIL[: ]|ERROR: |FAILED |AssertionError|✗ |✘ )')
STAMP = re.compile(r'^\d{4}-\d\d-\d\dT[\d:.]+Z ')


def failing_lines(log_text, limit=MAX_LINES):
    lines = []
    for raw in log_text.splitlines():
        line = STAMP.sub('', raw).strip()
        if FAIL_LINE.match(line) and line not in lines:
            lines.append(line[:200])
        if len(lines) >= limit:
            break
    return lines


def job_log(env, job_id):
    """A job's log text. The API answers with a redirect to a storage address that must not get the token."""
    base, repo = env.get('GITHUB_API_URL', 'https://api.github.com'), env['GITHUB_REPOSITORY']

    class Keep(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    req = urllib.request.Request(f'{base}/repos/{repo}/actions/jobs/{job_id}/logs', headers={
        'Authorization': f"Bearer {env['GITHUB_TOKEN']}", 'Accept': 'application/vnd.github+json', 'User-Agent': 'flow-ci'})
    try:
        with urllib.request.build_opener(Keep).open(req, timeout=20) as r:
            return r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307) or not e.headers.get('Location'):
            raise
        with urllib.request.urlopen(urllib.request.Request(e.headers['Location'], headers={'User-Agent': 'flow-ci'}),
                                    timeout=60) as r:
            return r.read().decode('utf-8', 'replace')


def failures(api, run_id, read_log):
    """[(job name, job url, [failing lines])] for the run's failed jobs; the gate jobs (backend, ui) only repeat
    their shares' failure, so they are left out when a share failed."""
    jobs = api('GET', f'actions/runs/{run_id}/jobs?per_page=100').get('jobs', [])
    failed = [j for j in jobs if j.get('conclusion') == 'failure']
    shares = [j for j in failed if '/' in j['name'] or j['name'] not in ('backend', 'ui')]
    out = []
    for j in (shares or failed)[:MAX_LOGS]:
        try:
            lines = failing_lines(read_log(j['id']))
        except (urllib.error.URLError, OSError) as e:
            lines = [f'(log not readable: {e})']
        out.append((j['name'], j['html_url'], lines))
    return out


def comment_body(run, green, prs, failed, pr):
    others = [f'#{n}' for n in prs if n != pr]
    lines = [MARK.format(run['id']),
             f"**main turned red after this pull request was merged** (it is one of {len(prs)} merged since main was "
             f"last green). The tests on main failed at {run['head_sha'][:8]}: {run['html_url']}",
             '',
             f"- Last green commit: {green['head_sha'][:8]} ({green['html_url']})" if green else '- Last green commit: none found',
             f"- Merged since then: {', '.join('#%d' % n for n in prs)}" + (f' (the others: {", ".join(others)})' if others else ''),
             '- Failing:']
    for name, url, fails in failed:
        lines.append(f'  - [{name}]({url})')
        lines += [f'    `{f}`' for f in fails] or ['    (no FAIL line found; see the log)']
    lines += ['',
              'Pull requests are stopped in their first job while main is red, and start again by themselves when it '
              f'is green. Fix it with a pull request labelled `{LABEL}` (or revert the one at fault). If the failure '
              "is a flake, re-run the failed jobs of main's run."]
    return '\n'.join(lines)


def stopped_by_guard(api, run):
    """Whether a pull request's run failed only because `check` stopped it."""
    jobs = api('GET', f"actions/runs/{run['id']}/jobs?per_page=100").get('jobs', [])
    failed = [j for j in jobs if j.get('conclusion') == 'failure']
    for j in failed:
        if j['name'] == 'changes' and any(s['name'].startswith(STEP) and s.get('conclusion') == 'failure'
                                          for s in j.get('steps', [])):
            return True
    return False


def restart(api, since, dry_run, out):
    """Re-run each pull request's newest run that the guard stopped since `since` (the red streak's first run)."""
    runs = api('GET', f'actions/workflows/{WORKFLOW}/runs?event=pull_request&status=failure&per_page=100'
                      f'&created=%3E%3D{since}').get('workflow_runs', [])
    newest = {}
    for r in sorted(runs, key=lambda r: (r['created_at'], r['id']), reverse=True):
        newest.setdefault((r.get('head_repository') or {}).get('full_name', '') + ':' + r['head_branch'], r)
    done = []
    for r in newest.values():
        if not stopped_by_guard(api, r):
            continue
        out(f"re-run {r['html_url']} ({r['head_branch']})" + (' [dry run]' if dry_run else ''))
        if not dry_run:
            api('POST', f"actions/runs/{r['id']}/rerun")
        done.append(r['id'])
    return done


def after_main(api, run_id, read_log, dry_run=False, out=print):
    runs = main_runs(api)
    run, previous, green, first_red = neighbours(runs, run_id)
    if run['conclusion'] == 'success':
        if previous is None or previous['conclusion'] != 'failure':
            out('main stays green: nothing to do')
            return {'restarted': []}
        _, _, _, streak_start = neighbours(runs, previous['id'])
        out(f"main is green again at {run['head_sha'][:8]}: re-running the pull requests stopped since {streak_start['created_at']}")
        return {'restarted': restart(api, streak_start['created_at'], dry_run, out)}
    if run['conclusion'] != 'failure':
        out(f"run {run_id} ended {run['conclusion']}: nothing to do")
        return {}
    if previous is not None and previous['conclusion'] == 'failure':
        out(f"main was already red (since {first_red['head_sha'][:8]}, {first_red['html_url']}): the suspects were named then")
        return {'commented': []}
    prs = suspects(api, green['head_sha'], run['head_sha']) if green else []
    failed = failures(api, run_id, read_log)
    commented = []
    for pr in prs:
        body = comment_body(run, green, prs, failed, pr)
        if dry_run:
            out(f'--- comment on #{pr} [dry run] ---\n{body}\n')
            commented.append(pr)
            continue
        existing = api('GET', f'issues/{pr}/comments?per_page=100')
        if any(MARK.format(run['id']) in (c.get('body') or '') for c in existing):
            continue
        api('POST', f'issues/{pr}/comments', {'body': body})
        out(f'commented on #{pr}')
        commented.append(pr)
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary and prs:
        with open(summary, 'a') as f:
            f.write(comment_body(run, green, prs, failed, None).replace(MARK.format(run['id']), '') + '\n')
    if not prs:
        out('no suspect pull request found')
    return {'commented': commented, 'suspects': prs}


def main(argv):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('what', choices=['check', 'after-main'])
    p.add_argument('--run-id', type=int, default=int(os.environ.get('RUN_ID') or 0))
    p.add_argument('--dry-run', action='store_true', help='print what after-main would do; comment and re-run nothing')
    a = p.parse_args(argv)
    env = dict(os.environ)
    api = api_for(env)
    if a.what == 'check':
        return check(api, pr=os.environ.get('PR'))
    if not a.run_id:
        p.error('after-main needs --run-id (or RUN_ID)')
    after_main(api, a.run_id, lambda job: job_log(env, job), dry_run=a.dry_run)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
