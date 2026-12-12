"""tools/changelog.py: the release ledger's drafts come from git (tags, REQUEST, merge commits), and each release is
appended once to LOG.md on its release branch (.github/workflows/beta.yml does it after every 内测版 release)."""
import importlib.util, json, os, subprocess, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('changelog', ROOT / 'tools' / 'changelog.py')
cl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cl)

ENV = {'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.invalid', 'GIT_COMMITTER_NAME': 't',
       'GIT_COMMITTER_EMAIL': 't@example.invalid', 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
MAN = 'a' * 64


class AreaTests(unittest.TestCase):
    def test_areas_follow_the_area_owners(self):
        self.assertEqual(cl.areas(['flow/vocab_service.py', 'flow/public/src/next/50-words.js']), ['单词'])
        self.assertEqual(cl.areas(['flow/corpus_data/wordbooks.json', 'flow/corpus_data/v5/x.json']), ['单词', '内容'])
        self.assertEqual(cl.areas(['xmc-admin/admin.js', 'flow/tests/test_classes.py', 'flow/app.py']), ['后台和班级'])
        self.assertEqual(cl.areas(['flow/tests/test_x.py']), ['测试'])  # only tests: then it counts
        self.assertEqual(cl.areas(['flow/app.py']), ['网站其他'])
        self.assertEqual(cl.areas(['flow/upgrade.sh', 'tools/release-files.txt', 'flow/tts_service.py']), ['听和说'])
        self.assertEqual(cl.areas(['.github/workflows/beta.yml', 'tools/changelog.py', 'docs/releases.md']), ['发版和构建'])


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, ENV)
        self.env.start()
        for k in ('GITHUB_RUN_ID', 'GITHUB_REPOSITORY'):
            os.environ.pop(k, None)
        self.remote, self.repo = base / 'origin.git', base / 'repo'
        self.sh('git', 'init', '-q', '--bare', str(self.remote), cwd=base)
        self.sh('git', 'init', '-q', '-b', 'main', str(self.repo), cwd=base)
        self.sh('git', 'remote', 'add', 'origin', str(self.remote))
        self.commit('flow/app.py', 'start')
        self.first = self.sha('HEAD')
        self.m5 = self.merge(5, 'words', {'flow/vocab_service.py': 'x'}, '单词：积压时停新词')
        self.m6 = self.merge(6, 'console', {'xmc-admin/admin.js': 'x', 'flow/tests/test_c.py': 'x'}, '后台：学员详情')
        # 内测版 b1 = the first commit itself; b2 = a build commit of m6 (main + the files a release builds)
        self.sh('git', 'checkout', '-q', '-b', 'build', self.m6)
        self.commit('flow/public/next.js', 'release build of m6')
        self.build = self.sha('HEAD')
        self.sh('git', 'checkout', '-q', 'main')
        # the request branches hold only REQUEST, one commit per release, each tagged (as tools/deploy.sh writes them)
        self.request('release-beta', 'b1', f'{self.first} {MAN} e2e light', f'release b1: {self.first[:12]} (main)')
        self.request('release-beta', 'b2', f'{self.build} {MAN} e2e light',
                     f'release b2: {self.build[:12]} = build of {self.m6[:12]} (main)')
        self.request('release', 'r1', f'{self.build} {MAN} e2e', f'release r1: {self.build[:12]} = build of {self.m6[:12]} (main)')
        self.sh('git', 'push', '-q', 'origin', 'main', 'release', 'release-beta', '--tags')
        self.root = mock.patch.object(cl, 'ROOT', str(self.repo))
        self.root.start()

    def tearDown(self):
        self.root.stop()
        self.env.stop()
        self.tmp.cleanup()

    def sh(self, *cmd, cwd=None):
        return subprocess.run(cmd, cwd=cwd or self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def request(self, branch, tag, line, subject):
        blob = subprocess.run(['git', 'hash-object', '-w', '--stdin'], cwd=self.repo, input=line + '\n', check=True,
                              capture_output=True, text=True).stdout.strip()
        tree = subprocess.run(['git', 'mktree'], cwd=self.repo, input=f'100644 blob {blob}\tREQUEST\n', check=True,
                              capture_output=True, text=True).stdout.strip()
        parent = subprocess.run(['git', 'rev-parse', '-q', '--verify', f'refs/heads/{branch}'], cwd=self.repo,
                                capture_output=True, text=True).stdout.strip()
        commit = self.sh('git', 'commit-tree', tree, *(['-p', parent] if parent else []), '-m', subject)
        self.sh('git', 'update-ref', f'refs/heads/{branch}', commit)
        self.sh('git', 'tag', tag, commit)

    def sha(self, ref):
        return self.sh('git', 'rev-parse', ref)

    def commit(self, path, msg):
        f = self.repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(msg)
        self.sh('git', 'add', path)
        self.sh('git', 'commit', '-qm', msg)

    def merge(self, num, branch, files, title):
        self.sh('git', 'checkout', '-q', '-b', branch)
        for path, text in files.items():
            self.commit(path, f'{branch}: {path}')
        self.sh('git', 'checkout', '-q', 'main')
        self.sh('git', 'merge', '-q', '--no-ff', branch, '-m', f'Merge pull request #{num} from Jasame/{branch}', '-m', title)
        return self.sha('HEAD')

    def status(self, tag, failed=0):
        return {'tag': tag, 'result': 'DEPLOYED', 'files': '8 files to install (1 new)', 'e2e_requested': True,
                'e2e': {'checks': 149, 'failed': failed, 'failed_names': ['b1: dialog end gives feedback'][:failed],
                        'server_errors': 0, 'light': True, 'cleanup_ok': True}}

    def test_a_build_tag_resolves_to_its_main_commit_and_lists_the_prs_since_the_last_one(self):
        self.assertEqual(cl.release('b2')['main'], self.m6)
        self.assertEqual(cl.release('b2')['build'], self.build)
        self.assertEqual(cl.release('b1')['main'], self.first)
        self.assertEqual(cl.previous('b2'), 'b1')
        got = cl.prs(self.first, self.m6)
        self.assertEqual([(p['num'], p['title'], p['areas']) for p in got],
                         [(5, '单词：积压时停新词', ['单词']), (6, '后台：学员详情', ['后台和班级'])])
        self.assertEqual(cl.tag_for_main(self.m6), 'b2')
        self.assertIsNone(cl.tag_for_main(self.m5))

    def test_entries_carry_the_e2e_result_and_production_ones_ask_for_what_only_people_can_write(self):
        beta = cl.entry('b2', self.status('b2', failed=1))
        self.assertIn('### b2 · ', beta)
        self.assertIn(f'main `{self.m6[:7]}`，构建 `{self.build[:7]}`', beta)
        self.assertIn('#5 单词：积压时停新词（单词）', beta)
        self.assertIn('轻量 e2e 148/149，没过：b1: dialog end gives feedback', beta)
        self.assertNotIn('用户放行', beta)
        prod = cl.entry('r1', None)
        self.assertIn('内测版上同一个构建：b2', prod)
        for todo in ('学员能看到的变化', '用户放行的原话', '出过的问题和处理'):
            self.assertIn(todo, prod)
        self.assertIn('没取到', prod)  # no deploy-status for this tag

    def test_record_appends_once_to_the_branch_log_and_rows_read_it_back(self):
        cl.record('b2', self.status('b2'), push=True)
        cl.record('b2', self.status('b2'), push=True)  # a second run (a rerun of the workflow) adds nothing
        log = self.sh('git', '--git-dir', str(self.remote), 'show', 'release-beta:LOG.md')
        self.assertEqual(log.count('### b2 '), 1)
        self.assertIn('- 自检：DEPLOYED，装了 8 个文件（1 个新的）；轻量 e2e 149/149，服务器报错 0', log)
        # the request file and the tags are untouched: the server and deploy.sh read only those
        self.assertEqual(self.sh('git', '--git-dir', str(self.remote), 'show', 'b2:REQUEST'),
                         f'{self.build} {MAN} e2e light')
        row = cl.rows('b1', 'b2').splitlines()[0]  # newest first, like the table
        self.assertTrue(row.startswith(f'| b2 | '), row)
        self.assertIn(f'| `{self.m6[:7]}` | #5 #6 | 轻量 e2e 149/149，服务器报错 0 |', row)

    def test_a_hotfix_tag_lists_the_commit_it_added_and_the_next_main_release_lists_prs_again(self):
        # r34 on 2026-11-25: a fix picked onto the last release's main commit, released from a branch, not from main
        self.sh('git', 'checkout', '-q', '-b', 'hotfix', self.m6)
        self.commit('flow/public/src/next/30-lookup.js', 'iPhones before iOS 16.4: no regex lookbehind')
        fix = self.sha('HEAD')
        self.commit('flow/public/next.js', 'release build of the hotfix')
        hot_build = self.sha('HEAD')
        self.sh('git', 'checkout', '-q', 'main')
        m7 = self.merge(7, 'words2', {'flow/vocab_service.py': 'y'}, '单词卡居中')
        self.request('release-beta', 'b3', f'{hot_build} {MAN} e2e light',
                     f'release b3: {hot_build[:12]} = build of {fix[:12]} (hotfix)')
        self.request('release', 'r2', f'{hot_build} {MAN} e2e', f'release r2: {hot_build[:12]} = build of {fix[:12]} (hotfix)')
        self.request('release', 'r3', f'{m7} {MAN} e2e', f'release r3: {m7[:12]} (main)')
        self.assertFalse(cl.on_main(fix))
        self.assertTrue(cl.on_main(m7))
        hot = cl.entry('r2', None)
        self.assertIn(f'- 热修：`{fix[:7]}` 不在 main 上，是从 main 的 `{self.m6[:7]}` 分出来的，构建 `{hot_build[:7]}`', hot)
        self.assertIn(f'  - `{fix[:7]}` iPhones before iOS 16.4: no regex lookbehind', hot)
        self.assertNotIn('没有新合并的 PR', hot)
        self.assertNotIn(f'main `{fix[:7]}`', hot)
        self.assertIn('内测版上同一个构建：b3', hot)
        after = cl.entry('r3', None)  # from main again: the PRs since the hotfix's fork point
        self.assertIn(f'main `{m7[:7]}`', after)
        self.assertIn('#7 单词卡居中（单词）', after)
        row = cl.rows('b3', 'b3')
        self.assertIn(f'| `{fix[:7]}` | 热修：在 `{self.m6[:7]}` 上加了 `{fix[:7]}` |', row)

    def test_an_update_log_release_lists_the_tried_main_commit_and_its_beta_builds(self):
        # 更新记录发布 (2026-12-01): 语流 gets b3's main commit plus one commit that changes only the update log
        m7 = self.merge(7, 'words2', {'flow/vocab_service.py': 'y'}, '单词卡居中')
        self.request('release-beta', 'b3', f'{m7} {MAN} e2e light', f'release b3: {m7[:12]} (main)')
        self.sh('git', 'checkout', '-q', '-b', 'notes', m7)
        self.commit('flow/corpus_data/updates.json', 'r2 的更新记录')
        notes = self.sha('HEAD')
        self.commit('flow/public/next.js', 'build of the update log commit')
        build = self.sha('HEAD')
        self.sh('git', 'checkout', '-q', 'main')
        self.request('release', 'r2', f'{build} {MAN} e2e', f'release r2: {build[:12]} = build of {notes[:12]} (notes)')
        self.assertEqual(cl.notes_base(notes), m7)
        self.assertIsNone(cl.notes_base(m7))  # a merge commit
        for merged in (False, True):  # the update log commit reaches main after the release: the entry reads the same
            got = cl.entry('r2', None)
            self.assertIn(f'- main `{m7[:7]}` + 更新记录 `{notes[:7]}`（只改 flow/corpus_data/updates.json），构建 `{build[:7]}`', got)
            self.assertIn('#7 单词卡居中（单词）', got)
            self.assertIn('- 内测版上同一份程序：b3（只差更新记录）', got)
            self.assertNotIn('热修', got)
            if not merged:
                self.sh('git', 'merge', '-q', '--no-ff', notes, '-m', 'Merge pull request #8 from Jasame/notes', '-m', 'r2 的更新记录')
                self.assertTrue(cl.on_main(notes))
        after = self.merge(9, 'words3', {'flow/vocab_service.py': 'z'}, '单词卡字号')
        self.request('release', 'r3', f'{after} {MAN} e2e', f'release r3: {after[:12]} (main)')
        nxt = cl.entry('r3', None)  # from main again: what came after the update log commit
        self.assertIn('#8 r2 的更新记录', nxt)
        self.assertIn('#9 单词卡字号（单词）', nxt)
        self.assertNotIn('#7 ', nxt)
        # a hotfix that also changes code is still a hotfix
        self.sh('git', 'checkout', '-q', '-b', 'hot2', m7)
        self.commit('flow/corpus_data/updates.json', 'log')
        self.commit('flow/app.py', 'fix')
        self.assertIsNone(cl.notes_base(self.sha('HEAD')))
        # an update-log-only commit whose parent the 内测版 never ran (--skip-beta) is no 更新记录发布
        self.sh('git', 'checkout', '-q', '-b', 'hot3', after)
        self.commit('flow/corpus_data/updates.json', 'log text fixed')
        only_log = self.sha('HEAD')
        self.sh('git', 'checkout', '-q', 'main')
        self.request('release', 'r4', f'{only_log} {MAN} e2e', f'release r4: {only_log[:12]} (hot3)')
        r4 = cl.entry('r4', None)
        self.assertIn('热修', r4)
        self.assertNotIn('更新记录 `', r4)

    def test_a_squash_merged_pr_counts_but_a_branch_commit_with_a_number_does_not(self):
        # #461 on 2026-11-26: 「Squash and merge」 left one plain commit on main, and r39 / b138 missed it
        self.sh('git', 'checkout', '-q', '-b', 'desktop')
        self.commit('desktop/src-tauri/src/bridge.rs', 'desktop: account.changed')
        self.sh('git', 'checkout', '-q', 'main')
        self.sh('git', 'merge', '-q', '--squash', 'desktop')
        self.sh('git', 'commit', '-qm', '桌面版：切换账号以后提醒跟着现在的账号 (#8)', '-m', '* desktop: account.changed')
        squash = self.sha('HEAD')
        self.sh('git', 'checkout', '-q', '-b', 'words3')
        self.commit('flow/vocab_service.py', '单词：另一个 PR 的提交 (#9)')  # on a PR branch: not a PR of its own
        self.sh('git', 'checkout', '-q', 'main')
        self.sh('git', 'merge', '-q', '--no-ff', 'words3', '-m', 'Merge pull request #10 from Jasame/words3', '-m', '单词：长词缩小')
        got = cl.prs(self.m6, self.sha('HEAD'))
        self.assertEqual([(p['num'], p['title'], p['areas']) for p in got],
                         [(8, '桌面版：切换账号以后提醒跟着现在的账号', cl.areas(['desktop/src-tauri/src/bridge.rs'])), (10, '单词：长词缩小', ['单词'])])
        self.assertEqual([p['num'] for p in cl.prs(None, squash)], [8])

    def test_the_reason_a_check_failed_is_logged_when_the_server_gives_it(self):
        d = self.status('b2', failed=1)
        self.assertIn('没过：b1: dialog end gives feedback，', cl.checks(d))  # an older autodeploy: names only
        d['e2e']['failed_details'] = ['b1: dialog end gives feedback: AI returned no summary (502)']
        self.assertIn('没过：b1: dialog end gives feedback: AI returned no summary (502)，', cl.checks(d))

    def test_status_must_be_for_the_same_tag(self):
        f = Path(self.tmp.name) / 'status.json'
        f.write_text(json.dumps(self.status('b3')))
        self.assertIsNone(cl.status('b2', str(f)))
        f.write_text(json.dumps(self.status('b2')))
        self.assertEqual(cl.status('b2', str(f))['tag'], 'b2')


if __name__ == '__main__':
    unittest.main()
