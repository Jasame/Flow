"""tools/build_release.py --beta-build / --notes / --log-check: 更新记录发布 (2026-12-01, main is not frozen for a 语流
release). 语流 gets the build the 内测版 ran as b<K> plus one commit that changes only the learner update log, and every
语流 release keeps the update log entries learners have already read. Each refusal below is a way the wrong bytes
could reach 语流. A throwaway repository with a bare origin stands in for GitHub."""
import importlib.util, json, os, subprocess, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_release_notes', ROOT / 'tools' / 'build_release.py')
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)

ENV = {'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.invalid', 'GIT_COMMITTER_NAME': 't',
       'GIT_COMMITTER_EMAIL': 't@example.invalid', 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
LOG = 'flow/corpus_data/updates.json'
MAN = 'a' * 64


def log_text(*ids):
    return json.dumps({'released': [{'id': i, 'title': f'{i} 的变化'} for i in ids]}, ensure_ascii=False)


class NotesReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, ENV)
        self.env.start()
        self.quiet = mock.patch.object(br, 'log', lambda *a: None)
        self.quiet.start()
        self.remote, self.repo = base / 'origin.git', base / 'repo'
        self.sh('git', 'init', '-q', '--bare', str(self.remote), cwd=base)
        self.sh('git', 'init', '-q', '-b', 'main', str(self.repo), cwd=base)
        self.sh('git', 'remote', 'add', 'origin', str(self.remote))
        # git() takes the checkout as a default argument, bound when the module loaded: point it at this repository
        self.defaults = br.git.__kwdefaults__
        br.git.__kwdefaults__ = {**self.defaults, 'cwd': self.repo}
        self.write({'flow/app.py': 'app', LOG: log_text('r41', 'r40')}, 'start')
        self.main = self.sha('HEAD')  # M: the main commit the 内测版 ran as b5
        self.tried = self.build_of(self.main)
        self.sh('git', 'push', '-q', 'origin', 'main', f'build-{self.main[:12]}')
        self.request('b4', 'f' * 40)  # an older request: in the history, never this build
        self.request('b5', self.tried)
        self.sh('git', 'push', '-q', 'origin', 'release-beta', '--tags')

    def tearDown(self):
        br.git.__kwdefaults__ = self.defaults
        self.quiet.stop()
        self.env.stop()
        self.tmp.cleanup()

    def sh(self, *cmd, cwd=None):
        return subprocess.run(cmd, cwd=cwd or self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def sha(self, ref):
        return self.sh('git', 'rev-parse', ref)

    def write(self, files, msg):
        for path, text in files.items():
            f = self.repo / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
            self.sh('git', 'add', path)
        self.sh('git', 'commit', '-qm', msg)

    def build_of(self, sha):
        """What tools/build_release.py <sha> pushes: sha plus the generated files, tagged build-<sha12>."""
        self.sh('git', 'checkout', '-q', '--detach', sha)
        self.write({n: f'{n} of {sha[:7]}' for n in br.GENERATED}, f'build {sha[:12]}: the files a release builds')
        build = self.sha('HEAD')
        self.sh('git', 'tag', f'build-{sha[:12]}', build)
        self.sh('git', 'checkout', '-q', 'main')
        return build

    def request(self, tag, first, ref='', branch='release-beta'):
        """One commit on a request branch holding only REQUEST, tagged, as tools/deploy.sh writes it."""
        line = f'{first} {MAN} e2e light' + (f' ref={ref}' if ref else '') + f' tag={tag}'
        blob = subprocess.run(['git', 'hash-object', '-w', '--stdin'], cwd=self.repo, input=line + '\n',
                              check=True, capture_output=True, text=True).stdout.strip()
        tree = subprocess.run(['git', 'mktree'], cwd=self.repo, input=f'100644 blob {blob}\tREQUEST\n', check=True,
                              capture_output=True, text=True).stdout.strip()
        parent = subprocess.run(['git', 'rev-parse', '-q', '--verify', f'refs/heads/{branch}'], cwd=self.repo,
                                capture_output=True, text=True).stdout.strip()
        commit = self.sh('git', 'commit-tree', tree, *(['-p', parent] if parent else []), '-m', f'release {tag}')
        self.sh('git', 'update-ref', f'refs/heads/{branch}', commit)
        self.sh('git', 'tag', tag, commit)
        return commit

    def notes_commit(self, on, files, branch):
        self.sh('git', 'checkout', '-q', '-b', branch, on)
        self.write(files, 'r42 的更新记录')
        sha = self.sha('HEAD')
        self.sh('git', 'checkout', '-q', 'main')
        self.sh('git', 'push', '-q', 'origin', branch)
        return sha

    def refused(self, fn, *args, says, **kw):
        with self.assertRaises(SystemExit) as e:
            fn(*args, **kw)
        self.assertIn(says, str(e.exception))

    def test_the_build_copies_what_the_beta_ran_and_changes_only_the_update_log(self):
        self.assertEqual(br.beta_build('b5'), self.tried)
        notes = self.notes_commit(self.main, {LOG: log_text('r42', 'r41', 'r40')}, 'notes-r42')
        built = br.notes_release(self.tried, notes)
        self.assertEqual(self.sh('git', 'rev-parse', f'{built}^'), notes)
        self.assertEqual(self.sh('git', 'diff', '--name-only', self.tried, built).split(), [LOG])
        for name in br.GENERATED:  # the generated files are the 内测版's bytes, not printed again
            self.assertEqual(self.sh('git', 'show', f'{built}:{name}'), self.sh('git', 'show', f'{self.tried}:{name}'))
        self.assertTrue(self.sh('git', 'ls-remote', '--tags', 'origin', f'refs/tags/build-{notes[:12]}'))
        self.assertEqual(br.notes_release(self.tried, notes), built)  # a retried release installs the same build
        self.assertEqual(br.release(notes, reuse_only=True), built)  # what deploy.sh --reuse then finds

    def test_a_commit_that_changes_more_than_the_update_log_is_refused(self):
        notes = self.notes_commit(self.main, {LOG: log_text('r42', 'r41', 'r40'), 'flow/app.py': 'changed'}, 'notes-more')
        self.refused(br.notes_release, self.tried, notes, says='may change only flow/corpus_data/updates.json')
        same = self.notes_commit(self.main, {'flow/app.py': 'changed'}, 'notes-none')
        self.refused(br.notes_release, self.tried, same, says='may change only')

    def test_a_commit_whose_parent_is_not_the_tried_main_commit_is_refused(self):
        self.write({'flow/later.py': 'x'}, 'merged after b5')  # main moved on: its newer commits were never tried
        later = self.sha('HEAD')
        self.sh('git', 'push', '-q', 'origin', 'main')
        notes = self.notes_commit(later, {LOG: log_text('r42', 'r41', 'r40')}, 'notes-later')
        self.refused(br.notes_release, self.tried, notes, says=f'must have one parent, {self.main[:12]}')
        # two commits on top of M: the first may change anything
        self.sh('git', 'checkout', '-q', '-b', 'two', self.main)
        self.write({'flow/app.py': 'changed'}, 'something else')
        self.write({LOG: log_text('r42', 'r41', 'r40')}, 'r42 的更新记录')
        self.refused(br.notes_release, self.tried, self.sha('HEAD'), says='must have one parent')
        # and the build to start from must be a release build, not the main commit itself
        self.refused(br.notes_release, self.main, notes, says='is not the release build of a main commit')
        self.refused(br.notes_release, notes, notes, says='is not the release build of a main commit')  # M has its own build

    def test_only_a_build_the_beta_was_asked_to_install_counts(self):
        for bad, says in (('r5', 'takes a 内测版 tag'), ('b99', 'not a tag on GitHub'), ('5', 'takes a 内测版 tag')):
            self.refused(br.beta_build, bad, says=says)
        # a b tag pushed beside the branch: never a 内测版 request
        self.sh('git', 'checkout', '-q', '--orphan', 'side')
        self.write({'REQUEST': f'{self.tried} {MAN} e2e light\n'}, 'not a release')
        self.sh('git', 'tag', 'b6')
        self.sh('git', 'push', '-q', 'origin', 'b6')
        self.sh('git', 'checkout', '-q', '-f', 'main')
        self.refused(br.beta_build, 'b6', says='not on the release-beta branch')
        # an empty request (r1, r2 tested the channel) installs nothing
        self.request('b7', '')
        self.sh('git', 'push', '-q', 'origin', 'release-beta', 'b7')
        self.refused(br.beta_build, 'b7', says='names no build')
        # requested on the branch, but the tag push failed: the 内测版 never picked it up
        self.request('b8', self.tried)
        self.sh('git', 'push', '-q', 'origin', 'release-beta')
        self.refused(br.beta_build, 'b8', says='not a tag on GitHub')
        self.refused(br.beta_build, 'b4', says='is not on GitHub')  # requested, but no such build anywhere

    def test_the_update_log_learners_read_is_never_dropped(self):
        notes = self.notes_commit(self.main, {LOG: log_text('r42', 'r41', 'r40')}, 'notes-r42')
        built = br.notes_release(self.tried, notes)
        # a --notes release brings one newer entry, numbered after the last one and at most as this release
        self.assertEqual(br.check_update_log(self.tried, built, 'r42', notes=True), ['r42', 'r41', 'r40'])
        # r42 was requested with this build and failed: the retry (r43) sends the same build, whose entry is still new
        self.assertEqual(br.check_update_log(built, built, 'r43', notes=True)[0], 'r42')
        self.assertEqual(br.check_update_log(self.tried, built, 'r43', notes=True)[0], 'r42')  # a tag used up otherwise
        # r42 failed and the wording is changed: a new 更新记录 commit on the same M keeps the id r42
        reworded = br.notes_release(self.tried, self.notes_commit(
            self.main, {LOG: log_text('r42', 'r41', 'r40').replace('r42 的变化', 'r42 改过的说法')}, 'notes-reworded'))
        self.assertEqual(br.check_update_log(built, reworded, 'r43', notes=True)[0], 'r42')
        self.assertFalse(br.notes_on(self.tried, self.main))  # an ordinary build is no 更新记录 build
        self.refused(br.check_update_log, built, self.tried, 'r43', notes=True, says='drops r42')  # back to b5 itself
        self.refused(br.check_update_log, self.tried, built, 'r41', notes=True, says='numbered at most r41')
        same = br.notes_release(self.tried, self.notes_commit(self.main, {LOG: log_text('r41', 'r40') + ' '}, 'notes-same'))
        self.refused(br.check_update_log, self.tried, same, 'r42', notes=True, says='needs a new one after r41')
        # the next release from main, cut before the update log commit reached main, would drop r42
        self.write({'flow/next.py': 'x'}, 'merged later')
        stale = self.build_of(self.sha('HEAD'))
        self.refused(br.check_update_log, built, stale, 'r43', says='drops r42')
        self.assertEqual(br.check_update_log(self.tried, stale, 'r42'), ['r41', 'r40'])  # nothing lost, nothing new: fine
        # an entry renumbered or removed is a drop too
        self.refused(br.check_update_log, '0' * 40, built, 'r42', says='is not on GitHub')  # never fails open
        gone = self.notes_commit(self.main, {LOG: log_text('r42', 'r40')}, 'notes-gone')
        self.refused(br.check_update_log, self.tried, gone, 'r42', notes=True, says='drops r41')


    def test_wrong_words_never_fall_through_to_a_build(self):
        notes = self.notes_commit(self.main, {LOG: log_text('r42', 'r41', 'r40')}, 'notes-r42')
        # e.g. `--notes $(--beta-build b<typo>) N`: the substitution is empty
        for argv in (['--notes', notes], ['--notes', self.tried, notes, 'x'], ['--log-check', self.tried, notes],
                     ['--beta-build', 'b5', '--notes', notes], ['--log-check', self.tried, notes, '42']):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                br.main(argv)
        self.assertFalse(self.sh('git', 'ls-remote', '--tags', 'origin', f'refs/tags/build-{notes[:12]}'))

    def test_the_last_request_with_a_build_is_the_one_compared(self):
        notes = self.notes_commit(self.main, {LOG: log_text('r42', 'r41', 'r40')}, 'notes-r42')
        built = br.notes_release(self.tried, notes)
        self.request('r1', '', branch='release')  # the channel test: an empty request
        self.request('r41', self.tried, ref=f'build-{self.main[:12]}', branch='release')
        self.request('r42', '', branch='release')
        self.sh('git', 'push', '-q', 'origin', 'release', '--tags')
        self.sh('git', 'tag', '-d', 'r41', f'build-{self.main[:12]}')  # fetched again from GitHub, not taken from here
        self.assertEqual(br.last_release_build('r42'), self.tried)
        self.assertIsNone(br.last_release_build('r1'))
        self.assertEqual(br.main(['--log-check', 'r42', built, 'r43', '--notes']), 0)
        same = br.notes_release(self.tried, self.notes_commit(self.main, {LOG: log_text('r41', 'r40') + ' '}, 'notes-same'))
        self.refused(br.main, ['--log-check', 'r42', same, 'r43', '--notes'], says='needs a new one after r41')
        self.assertEqual(br.main(['--log-check', 'r42', self.tried, 'r43', '--notes']), 0)  # the same build again: a retry

    def test_a_clone_that_never_saw_the_beta_build_fetches_it(self):
        # beta.yml pushes build-<M12> and b<K> from a GitHub runner; the Mac's clone has neither
        clone = Path(self.tmp.name) / 'clone'
        self.sh('git', 'clone', '-q', str(self.remote), str(clone), cwd=self.tmp.name)
        self.write({'flow/later.py': 'x'}, 'merged after b5')
        m2 = self.sha('HEAD')
        tried2 = self.build_of(m2)
        self.request('b9', tried2, ref=f'build-{m2[:12]}')
        self.sh('git', 'push', '-q', 'origin', 'main', 'release-beta', 'b9', f'build-{m2[:12]}')
        notes = self.notes_commit(m2, {LOG: log_text('r42', 'r41', 'r40')}, 'notes-m2')
        self.sh('git', 'fetch', '-q', 'origin', cwd=clone)  # what deploy.sh does: branches only
        br.git.__kwdefaults__ = {**self.defaults, 'cwd': clone}
        self.assertEqual(br.beta_build('b9'), tried2)
        built = br.notes_release(tried2, notes)
        self.assertEqual(self.sh('git', 'diff', '--name-only', tried2, built, cwd=clone).split(), [LOG])

    def test_the_command_line_the_deploy_script_runs(self):
        notes = self.notes_commit(self.main, {LOG: log_text('r42', 'r41', 'r40')}, 'notes-r42')
        with mock.patch('builtins.print') as out:
            self.assertEqual(br.main(['--beta-build', 'b5']), 0)
            self.assertEqual(br.main(['--notes', self.tried, notes]), 0)
            self.assertEqual(br.main(['--log-check', self.tried, f'build-{notes[:12]}', 'r42', '--notes']), 0)
        printed = [c.args[0] for c in out.call_args_list if 'file' not in c.kwargs]  # stdout only: log() writes to stderr
        self.assertEqual(printed[0], self.tried)
        self.assertEqual(printed[1], self.sha(f'build-{notes[:12]}'))
        with self.assertRaises(SystemExit):
            br.main(['--log-check', f'build-{notes[:12]}', self.tried, 'r43'])  # going back to b5 drops r42


if __name__ == '__main__':
    unittest.main()
