"""tools/main_guard.py: a pull request's run stops while main is red (unless labelled fix-main); when main turns red
the pull requests merged since the last green commit are named once; when it turns green the stopped runs re-run."""
import sys, unittest, urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import main_guard  # noqa: E402


def run(i, conclusion, sha, when):
    return {'id': i, 'conclusion': conclusion, 'head_sha': sha * 8, 'created_at': f'2026-11-26T{when}:00Z',
            'html_url': f'https://example.com/runs/{i}'}


class FakeApi:
    def __init__(self, main=(), pr_runs=(), jobs=None, labels=(), commits=(), comments=None):
        self.main, self.pr_runs, self.jobs = list(main), list(pr_runs), jobs or {}
        self.labels, self.commits, self.comments = list(labels), list(commits), comments or {}
        self.posts = []

    def __call__(self, method, path, body=None):
        if method == 'POST':
            self.posts.append((path, body))
            return {}
        if path.startswith('issues/') and path.endswith('/labels'):
            return [{'name': n} for n in self.labels]
        if path.startswith('issues/') and '/comments' in path:
            return self.comments.get(int(path.split('/')[1]), [])
        if 'event=push' in path:
            return {'workflow_runs': self.main if 'page=1' in path else []}
        if 'event=pull_request' in path:
            return {'workflow_runs': self.pr_runs}
        if path.startswith('actions/runs/') and '/jobs' in path:
            return {'jobs': self.jobs.get(int(path.split('/')[2]), [])}
        if path.startswith('compare/'):
            return {'commits': [{'commit': {'message': m}} for m in self.commits]}
        if path.startswith('commits/'):
            return []
        raise AssertionError(path)


GREEN, RED = run(1, 'success', 'a', '18:10'), run(2, 'failure', 'b', '18:14')
SHARE_FAIL = {2: [{'id': 20, 'name': 'backend 1/2', 'conclusion': 'failure', 'html_url': 'https://example.com/j/20'},
                  {'id': 21, 'name': 'backend', 'conclusion': 'failure', 'html_url': 'https://example.com/j/21'},
                  {'id': 22, 'name': 'ui 1/5', 'conclusion': 'success', 'html_url': 'https://example.com/j/22'}]}
LOG = ('2026-11-26T10:14:00.1Z ok test_vocab   10 tests\n'
       '2026-11-26T10:14:00.2Z FAIL test_history                   13 tests   35.5s\n'
       '2026-11-26T10:14:00.3Z FAIL: test_an_old_card (test_history.HistoryTests.test_an_old_card)\n')


class CheckTests(unittest.TestCase):
    def check(self, api, pr=None):
        said = []
        return main_guard.check(api, pr=pr, out=said.append), '\n'.join(said)

    def test_green_main_goes_on(self):
        self.assertEqual(self.check(FakeApi(main=[RED, run(3, 'success', 'c', '19:04')]))[0], 0)

    def test_red_main_stops_the_pull_request(self):
        code, said = self.check(FakeApi(main=[GREEN, RED]))
        self.assertEqual(code, 1)
        self.assertIn('main is red', said)
        self.assertIn(RED['html_url'], said)

    def test_cancelled_runs_say_nothing(self):
        cancelled = run(3, 'cancelled', 'c', '18:20')
        self.assertEqual(self.check(FakeApi(main=[GREEN, cancelled]))[0], 0)
        self.assertEqual(self.check(FakeApi(main=[RED, cancelled]))[0], 1)

    def test_fix_main_label_goes_on(self):
        self.assertEqual(self.check(FakeApi(main=[RED], labels=['fix-main']), pr='7')[0], 0)
        self.assertEqual(self.check(FakeApi(main=[RED], labels=['other']), pr='7')[0], 1)

    def test_api_error_goes_on(self):
        def broken(*a, **k):
            raise urllib.error.URLError('down')
        self.assertEqual(self.check(broken)[0], 0)


class AfterMainTests(unittest.TestCase):
    def after(self, api, run_id, dry_run=False):
        said = []
        return main_guard.after_main(api, run_id, lambda job: LOG, dry_run=dry_run, out=said.append), '\n'.join(said)

    def test_turning_red_names_the_suspects_once_each(self):
        api = FakeApi(main=[GREEN, RED], jobs=SHARE_FAIL,
                      commits=['Merge pull request #528 from x/a', 'history', 'Merge pull request #531 from x/b', 'vocab'])
        result, _ = self.after(api, 2)
        self.assertEqual(result['suspects'], [531, 528])
        self.assertEqual([p for p, _ in api.posts], ['issues/531/comments', 'issues/528/comments'])
        body = api.posts[0][1]['body']
        self.assertIn('<!-- main-guard:2 -->', body)
        self.assertIn('Last green commit: aaaaaaaa', body)
        self.assertIn('#528', body)
        self.assertIn('FAIL: test_an_old_card', body)
        self.assertIn('backend 1/2', body)
        self.assertNotIn('[backend](', body)  # the gate only repeats its share's failure
        self.assertNotIn('ok test_vocab', body)

    def test_a_second_run_of_the_guard_does_not_comment_again(self):
        api = FakeApi(main=[GREEN, RED], jobs=SHARE_FAIL, commits=['Merge pull request #531 from x/b'],
                      comments={531: [{'body': 'x <!-- main-guard:2 --> y'}]})
        self.after(api, 2)
        self.assertEqual(api.posts, [])

    def test_still_red_names_nobody(self):
        api = FakeApi(main=[GREEN, RED, run(3, 'failure', 'c', '18:30')], jobs=SHARE_FAIL,
                      commits=['Merge pull request #540 from x/c'])
        result, said = self.after(api, 3)
        self.assertEqual(api.posts, [])
        self.assertIn('already red', said)

    def test_dry_run_writes_nothing(self):
        api = FakeApi(main=[GREEN, RED], jobs=SHARE_FAIL, commits=['Merge pull request #531 from x/b'])
        result, said = self.after(api, 2, dry_run=True)
        self.assertEqual(api.posts, [])
        self.assertIn('comment on #531 [dry run]', said)

    def test_turning_green_reruns_only_the_newest_stopped_runs(self):
        stopped = [{'name': 'changes', 'conclusion': 'failure',
                    'steps': [{'name': 'main is green (tools/main_guard.py check)', 'conclusion': 'failure'}]}]
        real_fail = [{'name': 'changes', 'conclusion': 'success', 'steps': []},
                     {'name': 'backend 1/2', 'conclusion': 'failure', 'steps': []}]

        def pr_run(i, branch, when):
            return {**run(i, 'failure', 'p', when), 'head_branch': branch, 'head_repository': {'full_name': 'J/F'}}
        api = FakeApi(main=[GREEN, RED, run(3, 'success', 'c', '19:04')],
                      pr_runs=[pr_run(10, 'a', '18:20'), pr_run(11, 'a', '18:40'), pr_run(12, 'b', '18:30')],
                      jobs={10: stopped, 11: stopped, 12: real_fail})
        result, _ = self.after(api, 3)
        self.assertEqual(result['restarted'], [11])
        self.assertEqual(api.posts, [('actions/runs/11/rerun', None)])

    def test_green_after_green_does_nothing(self):
        api = FakeApi(main=[GREEN, run(3, 'success', 'c', '19:04')])
        result, _ = self.after(api, 3)
        self.assertEqual(result, {'restarted': []})
        self.assertEqual(api.posts, [])


class WorkflowTests(unittest.TestCase):
    def test_the_guard_runs_main_s_own_code_with_no_secret(self):
        root = Path(__file__).resolve().parents[1] / '.github' / 'workflows'
        guard = (root / 'main-guard.yml').read_text()
        self.assertNotIn('secrets.', guard)
        self.assertNotIn('ref:', guard)  # checks out main, never the code of a pull request
        self.assertIn("github.event.workflow_run.event == 'push'", guard)
        self.assertIn('branches: [main]', guard)
        tests = (root / 'tests.yml').read_text()
        self.assertIn("!contains(github.event.pull_request.labels.*.name, 'fix-main')", tests)
        self.assertIn('run: python3 tools/main_guard.py check', tests)
        self.assertTrue(tests.index('main_guard.py check') < tests.index('check_undo.py --head'))  # stops first


if __name__ == '__main__':
    unittest.main()
