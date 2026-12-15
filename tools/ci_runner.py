#!/usr/bin/env python3
"""Where a Tests run's heavy jobs (the website and UI shares) run: on the owner's MSI, or on GitHub's machines.

    python3 tools/ci_runner.py pick    # the 'changes' job: writes msi_web=, msi_ui=, where=, reason= to $GITHUB_OUTPUT
    python3 tools/ci_runner.py watch   # the 'msi-watch' job: cancels the run if its MSI jobs never get a machine

GitHub never moves a queued job to another machine, so the choice is made before the jobs are queued, share by
share: the first msi_web of the 2 website shares and the first msi_ui of the 6 UI shares go to the MSI, the rest to
GitHub's machines (tests.yml reads the two numbers). Before 2026-12-09 a run went to one side whole, and any run that
would not fit in what the MSI had left went to GitHub whole: with GitHub's 40 or so jobs full and queueing, 8 of the
MSI's 10 runners stood idle. The MSI takes shares only when
1. the switch is on: the repository variable MSI_RUNNER is "on" (unset or anything else: GitHub's machines);
2. the run is main's (push, Run workflow) or a pull request from this repository, never one from a fork, whose code
   would then run on the owner's machine;
3. the MSI has room: of its MSI_SLOTS, the jobs of other runs queued or running there now are taken off, and the
   run's shares fill what is left, website shares first. A run that has the MSI to itself takes all its shares even
   when they are more than the runners: the last one starts when the first ends. Shares that do not fit go to
   GitHub's machines, so no share waits behind another run's long enough for `watch` to cancel the run;
4. the MSI is there: a probe (.github/workflows/msi-probe.yml) dispatched now starts within MSI_PROBE_WAIT seconds.
Anything that cannot be asked (an API error, no probe workflow on main yet) means GitHub's machines for every share.

If the MSI goes away in the seconds between the probe and the jobs, they would wait for it for up to a day, and on
main (whose runs are never cancelled by the next merge) every later run would wait behind them. `watch` stops that: when
a job sent to the MSI has not started after MSI_WATCH minutes, it cancels the run, and for main asks for a new Tests
run on main, which finds the MSI gone and uses GitHub's machines.

Only the run's own token is used (actions: read and write, in jobs on GitHub's machines). No secret is involved, and
nothing reaches the MSI but the code under test.
"""
import datetime, http.client, json, os, sys, time, urllib.error, urllib.request

HOSTED = 'ubuntu-24.04'
MSI = ['self-hosted', 'msi']  # tests.yml's runs-on for the shares that go there
# how many jobs the MSI runs at once: its runner count, the repository variable MSI_SLOTS (empty or unset: 6;
# tools/msi-setup.sh RUNNERS, which also says how many fit its processors)
SLOTS = int(os.getenv('MSI_SLOTS') or 6)
PROBE_WAIT = int(os.getenv('MSI_PROBE_WAIT', '45'))
WATCH_MINUTES = int(os.getenv('MSI_WATCH', '20'))  # 10 until 2026-12-09: two runs that picked the MSI within the same minute (neither saw the other's shares yet) left the second one's last shares waiting past 10 min, and it was cancelled; a share takes 9-15 min there
# main waits in the MSI's queue behind running shares (each at most ~12 min) instead of going to GitHub's machines,
# whose 20 jobs pull requests fill up (2026-12-01: main runs took 30–50 min there and the 内测版 stood still for an
# hour); so main's watch only gives up after this long
MAIN_WATCH_MINUTES = int(os.getenv('MSI_MAIN_WATCH', '25'))
WEB_SHARES, UI_SHARES = 2, 6  # tests.yml's backend-share and ui-share matrices (tests/test_ci.py checks)
PROBE = 'msi-probe.yml'

def api_for(env):
    base, repo, token = env.get('GITHUB_API_URL', 'https://api.github.com'), env['GITHUB_REPOSITORY'], env['GITHUB_TOKEN']

    def api(method, path, body=None):
        url = f"{base}/repos/{repo}/{path.lstrip('/')}"
        req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                                              'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'flow-ci'})
        with urllib.request.urlopen(req, timeout=20) as r:
            text = r.read()
        return json.loads(text) if text else {}
    return api


def on_msi(job):
    return 'msi' in (job.get('labels') or []) and job.get('name') != 'probe'


FRESH_MINUTES = 15  # a share's own limit is 15-20 min: a job "running" longer than this may be left over from a lost MSI


def fresh(job, now=None):
    """Whether a running job started within FRESH_MINUTES: proof the MSI is there now, not a stale entry."""
    try:
        started = datetime.datetime.fromisoformat((job.get('started_at') or '').replace('Z', '+00:00'))
    except ValueError:
        return False
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return (now - started).total_seconds() < FRESH_MINUTES * 60


def msi_jobs(api, own_run=None):
    """(queued or running, running and started within FRESH_MINUTES): jobs of other runs on the MSI now."""
    n = running = 0
    for status in ('in_progress', 'queued'):
        for run in api('GET', f'actions/runs?status={status}&per_page=30').get('workflow_runs', []):
            if str(run['id']) == str(own_run):
                continue
            jobs = api('GET', f"actions/runs/{run['id']}/jobs?per_page=100").get('jobs', [])
            n += sum(1 for j in jobs if on_msi(j) and j.get('status') in ('queued', 'in_progress'))
            running += sum(1 for j in jobs if on_msi(j) and j.get('status') == 'in_progress' and fresh(j))
    return n, running


def msi_load(api, own_run=None):
    """Jobs of other runs that are queued or running on the MSI now."""
    return msi_jobs(api, own_run)[0]


def is_main(env):
    """A run of main itself (a merge, or Run workflow on main): the one the 内测版 waits for."""
    return (env.get('GITHUB_EVENT_NAME') in ('push', 'workflow_dispatch')
            and (env.get('GITHUB_REF_NAME') or 'main') == (env.get('DEFAULT_BRANCH') or 'main'))


def probe(api, nonce, ref, wait=None, sleep=time.sleep):
    """Dispatch the probe and say whether a machine labelled msi picked it up within `wait` (PROBE_WAIT) seconds."""
    api('POST', f'actions/workflows/{PROBE}/dispatches', {'ref': ref, 'inputs': {'nonce': nonce}})
    deadline = time.monotonic() + (PROBE_WAIT if wait is None else wait)
    while time.monotonic() < deadline:
        sleep(3)
        for run in api('GET', f'actions/workflows/{PROBE}/runs?event=workflow_dispatch&per_page=10').get('workflow_runs', []):
            if nonce not in (run.get('display_title') or ''):
                continue
            for j in api('GET', f"actions/runs/{run['id']}/jobs").get('jobs', []):
                if j.get('status') == 'in_progress' or (j.get('status') == 'completed' and j.get('conclusion') == 'success'):
                    return True
    return False


def shares(env):
    """(website shares, UI shares) this run has, from what the changes job found; neither said: all of them."""
    web, ui = env.get('NEED_WEB'), env.get('NEED_UI')
    if web is None and ui is None:
        return WEB_SHARES, UI_SHARES
    return WEB_SHARES * (web == 'true'), UI_SHARES * (ui == 'true')


def decide(env, api, sleep=time.sleep):
    """(website shares on the MSI, UI shares on the MSI, 'msi' if any share goes there else 'hosted', reason)."""
    def hosted(why):
        return 0, 0, 'hosted', why
    if env.get('MSI_RUNNER') != 'on':
        return hosted('the switch MSI_RUNNER is not on')
    event = env.get('GITHUB_EVENT_NAME')
    if event == 'pull_request':
        if not env.get('HEAD_REPO') or env.get('HEAD_REPO') != env.get('GITHUB_REPOSITORY'):
            return hosted('a pull request from a fork runs on GitHub\'s machines only')
    elif event not in ('push', 'workflow_dispatch'):
        return hosted(f'a {event} run')
    if api is None:
        return hosted('no token to ask GitHub with')
    web, ui = shares(env)
    if not web + ui:
        return hosted('this run has no shares')
    try:
        busy, running = msi_jobs(api, env.get('GITHUB_RUN_ID'))
        if is_main(env) and running:
            # main goes first: the MSI is plainly there (jobs of other runs are running on it), so main queues there
            # instead of waiting for GitHub's machines that pull requests fill; no probe (it would find no free runner)
            return web, ui, 'msi', f'main goes to the MSI ({busy} jobs of other runs on it, {running} running): it queues there'
        if busy == 0:
            take_web, take_ui, room = web, ui, 'to itself'
        else:
            free = SLOTS - busy
            if free <= 0:
                return hosted(f'the MSI is full ({busy} jobs queued or running there)')
            take_web = min(web, free)
            take_ui = min(ui, free - take_web)
            room = f'room for {free} more jobs'
        nonce = f"{env.get('GITHUB_RUN_ID', '0')}-{env.get('GITHUB_RUN_ATTEMPT', '1')}"
        if not probe(api, nonce, env.get('DEFAULT_BRANCH') or 'main', sleep=sleep):
            return hosted(f'the MSI did not answer within {PROBE_WAIT} s (off, or all its runners busy)')
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        return hosted(f'could not ask GitHub ({str(e)[:120]})')
    return take_web, take_ui, 'msi', (f'{take_web} of {web} website and {take_ui} of {ui} UI shares go to the MSI '
                                      f'({busy} jobs of other runs on it, {room}); the rest to GitHub\'s machines')


RETRY_SECONDS = 20  # between two questions when GitHub did not say how long to wait
TOO_LONG = 'GitHub asked for a longer wait than there is time'


def retry_in(e, now=None):
    """Seconds to wait before asking again after the error `e`, or None when asking again cannot help.
    An answer GitHub did not give (a 5xx, a timeout, no network, a half-sent or garbled body, bad JSON): RETRY_SECONDS.
    A rate limit (429, or a 403 that carries retry-after or x-ratelimit-remaining: 0): as long as GitHub says
    (retry-after, else x-ratelimit-reset), at least RETRY_SECONDS. Any other refusal (401, 403, 404 …) is a mistake in
    the setup and stays an error."""
    if isinstance(e, urllib.error.HTTPError):
        h = e.headers or {}
        after, remaining, reset = h.get('retry-after'), h.get('x-ratelimit-remaining'), h.get('x-ratelimit-reset')
        if e.code >= 500:
            return RETRY_SECONDS
        if e.code in (429, 403) and (after or (remaining is not None and str(remaining).strip() == '0') or e.code == 429):
            try:
                wait = float(after) if after else float(reset) - (now if now is not None else time.time())
            except (TypeError, ValueError):
                wait = RETRY_SECONDS
            return max(RETRY_SECONDS, wait)
        return None
    return RETRY_SECONDS if isinstance(e, (urllib.error.URLError, OSError, ValueError, http.client.HTTPException)) else None


def ask(api, method, path, body=None, tries=1, sleep=time.sleep, until=None):
    """api(...), asked again when GitHub gave no answer, after the wait it asked for (RETRY_SECONDS otherwise); None
    when it still gave none after `tries`. TOO_LONG when it asked for a wait that would end after `until` (a time of
    time.monotonic()): it is not asked in the meantime, since that only lengthens a limit."""
    for k in range(tries):
        try:
            return api(method, path, body)
        except Exception as e:  # noqa: BLE001 - what cannot be asked again is raised again below
            wait = retry_in(e)
            if wait is None:
                raise
            if until is not None and time.monotonic() + wait > until:
                return TOO_LONG
            if k + 1 < tries:
                sleep(wait)
            elif wait > RETRY_SECONDS:
                sleep(wait - RETRY_SECONDS)  # the caller's own pause follows
    return None


def watch(env, api, sleep=time.sleep, minutes=WATCH_MINUTES):
    """Wait until every job of this run sent to the MSI has started; past `minutes`, cancel the run (and for main, ask
    for a new Tests run there). Returns what it did.
    The watch only guards against a lost MSI, so its own trouble never decides a run: when GitHub gives no answer (a
    502 on 2026-12-15 turned a green main red) it asks again until its time is up, and if the last question got none,
    it ends and says so, without cancelling anything. A refusal (401, 403 …) is still an error."""
    run = env['GITHUB_RUN_ID']
    if is_main(env) and minutes == WATCH_MINUTES:
        minutes = MAIN_WATCH_MINUTES  # main may wait in the MSI's queue (decide): give it longer before calling the MSI gone
    start = time.monotonic()
    deadline = start + minutes * 60
    unanswered = 0
    while True:
        answer = ask(api, 'GET', f'actions/runs/{run}/jobs?per_page=100', sleep=sleep, until=deadline)
        if answer == TOO_LONG:
            return (f'not asked: GitHub asked for a longer wait than the watch has ({minutes} min), so it ends without a '
                    f'verdict (nothing cancelled; the tests decide this run)')
        if answer is None:
            unanswered += 1
            waiting = None
        else:
            jobs = [j for j in answer.get('jobs', []) if on_msi(j)]
            waiting = [j['name'] for j in jobs if j.get('status') in ('queued', 'waiting', 'pending', 'requested')]
            if jobs and not waiting:
                return 'every MSI job has a machine'
            if not jobs and time.monotonic() - start > 60:
                return 'no job of this run went to the MSI'
        if time.monotonic() >= deadline:
            break
        sleep(RETRY_SECONDS)
    if waiting is None:
        return (f'not asked: GitHub gave no answer to the last of {unanswered} questions in {minutes} min, so the watch '
                f'ends without a verdict (nothing cancelled; the tests decide this run)')
    if env.get('GITHUB_EVENT_NAME') in ('push', 'workflow_dispatch') and env.get('GITHUB_REF_NAME') == (env.get('DEFAULT_BRANCH') or 'main'):
        again = ('a new Tests run on main was asked for'
                 if ask(api, 'POST', f"actions/workflows/{env.get('WORKFLOW_FILE', 'tests.yml')}/dispatches",
                        {'ref': env.get('GITHUB_REF_NAME')}, tries=3, sleep=sleep, until=time.monotonic() + 120) not in (None, TOO_LONG) else
                 'a new Tests run on main could not be asked for (GitHub gave no answer)')
    else:
        again = 'run it again: the next one finds the MSI gone'
    cancelled = ask(api, 'POST', f'actions/runs/{run}/cancel', tries=3, sleep=sleep, until=time.monotonic() + 120) not in (None, TOO_LONG)
    return (f'MSI jobs {waiting or "(none listed)"} found no machine in {minutes} min: '
            + ('run cancelled' if cancelled else 'run NOT cancelled (GitHub gave no answer)') + f'; {again}')


def main(argv):
    env = dict(os.environ)
    if argv[:1] == ['pick']:
        api = api_for(env) if env.get('GITHUB_TOKEN') else None
        msi_web, msi_ui, where, reason = decide(env, api)
        print(f'{where}: {reason}')
        out = env.get('GITHUB_OUTPUT')
        lines = f'msi_web={msi_web}\nmsi_ui={msi_ui}\nwhere={where}\nreason={reason}\n'
        if out:
            with open(out, 'a') as f:
                f.write(lines)
        else:
            print(lines, end='')
        return 0
    if argv[:1] == ['watch']:
        print(watch(env, api_for(env)))
        return 0
    raise SystemExit(__doc__)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
