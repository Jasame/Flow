"""The server's three ways to list a release's files (2026-12-08).

Both listings (tools/flow-autodeploy.py's, which takes the tools, and tools/flow-pull.sh's, which takes the release
files) first ask jsDelivr (data.jsdelivr.com) for the commit's files. After a 404 (b34, 2026-11-25), a 403 (a
repository over jsDelivr's 50 MB package limit: b271, 2026-12-09), a 5xx or a timeout
(b231: 503 "first byte timeout", b232: read timeout, 2026-12-08) they ask for the same tree by the build's tag,
build-<sha12>; when that fails the same way too (or there is no tag), GitHub's tree of the commit (api.github.com, git's
blob sha1 per file). Each file is then fetched from jsDelivr's mirrors or GitHub's own copy (raw.githubusercontent.com,
first when GitHub listed it) and checked against the listing; flow-pull.sh still checks the whole manifest, which is the
same whichever way the files came. When all three fail they give up as before (ABORT_FETCH). Any other error is asked
again, the same way, after a pause.
"""
import base64, hashlib, importlib.util, io, json, os, re, subprocess, sys, tempfile, types, unittest, urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SHA = '0123456789abcdef0123456789abcdef01234567'
TAG = 'build-0123456789ab'
GITHUB = 'github'
CONTENT = {'flow/app.py': b'print("hi")\n', 'flow/public/next.js': b'var a = 1;\n',
           'xmc-admin/index.html': b'<!doctype html>\n', 'tools/release-files.txt': b'flow/app.py\nflow/public/next.js\nflow/tests/x.py\n',
           'flow/tests/x.py': b'# a test, never installed\n'}
TAMPERED = b'print("ho")\n'  # as long as flow/app.py's real bytes: only the hash can tell them apart
assert len(TAMPERED) == len(CONTENT['flow/app.py'])


def http(code):
    return urllib.error.HTTPError('https://example/x', code, 'err', {}, io.BytesIO(b''))


# what a way's listing does -> whether the next way is asked
NEXT_ERRORS = {
    'read timeout': lambda: TimeoutError('The read operation timed out'),
    'connect timeout': lambda: urllib.error.URLError(TimeoutError('timed out')),
    '503': lambda: http(503),
    '500': lambda: http(500),
    '504': lambda: http(504),
    '404': lambda: http(404),
    '403': lambda: http(403),  # jsDelivr: "Package size exceeded the configured limit of 50 MB" (b271, 2026-12-09)
}
OTHER_ERRORS = {
    '429': lambda: http(429),
    'connection reset': lambda: ConnectionResetError(104, 'reset'),
    'dns': lambda: urllib.error.URLError(OSError(-2, 'Name or service not known')),
    'bad json': lambda: ValueError('Expecting value'),
}


def sha256_b64(b):
    return base64.b64encode(hashlib.sha256(b).digest()).decode()


def git_sha1(b):
    """git's blob id, as git itself computes it."""
    return subprocess.run(['git', 'hash-object', '--stdin'], input=b, capture_output=True, check=True).stdout.decode().strip()


def jsdelivr_list(files):
    return json.dumps({'files': [{'name': '/' + p, 'hash': sha256_b64(b), 'size': len(b), 'time': '2026-12-08T00:00:00.000Z'}
                                 for p, b in files.items()]}).encode()


def github_tree(files, truncated=False):
    tree = [{'path': 'flow', 'type': 'tree', 'sha': 'f' * 40, 'mode': '040000'},
            {'path': 'vendored', 'type': 'commit', 'sha': 'e' * 40, 'mode': '160000'}]
    tree += [{'path': p, 'type': 'blob', 'sha': git_sha1(b), 'size': len(b), 'mode': '100644'} for p, b in files.items()]
    return json.dumps({'sha': 'd' * 40, 'tree': tree, 'truncated': truncated}).encode()


class Fake:
    """The network as the server sees it. `ways` says what each listing does ({SHA, TAG, GITHUB}: an error factory, or
    None for the list); `cdn` and `raw` are the files jsDelivr's mirrors and GitHub serve by the commit (None: 404)."""

    def __init__(self, commit=None, tag=None, github=None, cdn=CONTENT, raw=CONTENT, truncated=False, listed=CONTENT):
        self.ways = {SHA: commit, TAG: tag, GITHUB: github}
        self.cdn, self.raw, self.truncated, self.listed = cdn, raw, truncated, listed
        self.asked, self.files_asked = [], []

    def __call__(self, url, *a, **k):
        m = re.fullmatch(r'https://data\.jsdelivr\.com/v1/package/gh/Jasame/Flow@([^/]+)/flat', url)
        g = re.fullmatch(rf'https://api\.github\.com/repos/Jasame/Flow/git/trees/{SHA}\?recursive=1', url)
        if m or g:
            way = m.group(1) if m else GITHUB
            self.asked.append(way)
            if self.ways[way] is not None:
                raise self.ways[way]()
            return github_tree(self.listed, self.truncated) if g else jsdelivr_list(self.listed)
        self.files_asked.append(url)
        c = re.fullmatch(rf'https://[a-z]+\.jsdelivr\.net/gh/Jasame/Flow@{SHA}/(.+)', url)
        r = re.fullmatch(rf'https://raw\.githubusercontent\.com/Jasame/Flow/{SHA}/(.+)', url)
        assert c or r, url
        served = self.cdn if c else self.raw
        path = (c or r).group(1)
        if served is None or path not in served:
            raise http(404)
        return served[path]


def load_autodeploy():
    with mock.patch.object(sys, 'argv', ['flow-autodeploy.py']):
        spec = importlib.util.spec_from_file_location('flow_autodeploy', ROOT / 'tools' / 'flow-autodeploy.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return mod


def pull_body():
    text = (ROOT / 'tools' / 'flow-pull.sh').read_text()
    body = re.search(r"<<'PYEOF' \|\| \{ echo ABORT_FETCH; exit 1; \}\n(.*?)^PYEOF$", text, re.S | re.M)
    assert body, 'flow-pull.sh: the Python part (<<PYEOF, ABORT_FETCH when it fails) moved'
    return body.group(1)


def run_pull(fake, tree_ref, argv, upto=None, then=None):
    """flow-pull.sh's Python as the server runs it (up to `upto`, when given), its network answered by `fake`; then,
    still answered by it, `then(ns)` when given."""
    body = pull_body()
    if upto:
        body, sep, _ = body.partition(upto)
        assert sep, f'flow-pull.sh: {upto!r} moved'
    ns = {'__name__': '__main__'}
    env = {k: v for k, v in os.environ.items() if k != 'FLOW_TREE_REF'}
    if tree_ref:
        env['FLOW_TREE_REF'] = tree_ref

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout=None):
        return Answer(fake(req.full_url))
    with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sys, 'argv', argv), \
            mock.patch('urllib.request.urlopen', urlopen), mock.patch('time.sleep', lambda s: None):
        exec(compile(body, 'flow-pull.sh', 'exec'), ns)
        if then:
            ns['then'] = then(ns)
    return ns


class Listing:
    """The same cases for both listings; a subclass says how to run one and how many rounds it makes."""
    ROUNDS = None

    def list_with(self, fake, alt=TAG):
        """(files as [{name, ...}], the way that answered)"""
        raise NotImplementedError

    def test_the_commit_listed_first_time_asks_nothing_else(self):
        fake = Fake(tag=NEXT_ERRORS['503'], github=NEXT_ERRORS['503'])
        files, way = self.list_with(fake)
        self.assertEqual((way, fake.asked), (SHA, [SHA]))
        self.assertEqual({f['name'] for f in files}, {'/' + p for p in CONTENT})

    def test_a_timeout_a_5xx_or_a_404_for_the_commit_lists_by_the_tag(self):
        for name, error in NEXT_ERRORS.items():
            with self.subTest(name):
                fake = Fake(commit=error, github=NEXT_ERRORS['503'])
                files, way = self.list_with(fake)
                self.assertEqual((way, fake.asked), (TAG, [SHA, TAG]))

    def test_when_the_tag_fails_too_github_lists_the_commit(self):
        for name, error in NEXT_ERRORS.items():
            with self.subTest(name):
                fake = Fake(commit=error, tag=error)
                files, way = self.list_with(fake)
                self.assertEqual((way, fake.asked), (GITHUB, [SHA, TAG, GITHUB]))
                self.assertEqual({f['name']: (f['size'], f['git']) for f in files},
                                 {'/' + p: (len(b), git_sha1(b)) for p, b in CONTENT.items()})  # blobs only

    def test_without_a_tag_github_comes_right_after_the_commit(self):
        fake = Fake(commit=NEXT_ERRORS['read timeout'])
        files, way = self.list_with(fake, alt=None)
        self.assertEqual((way, fake.asked), (GITHUB, [SHA, GITHUB]))

    def test_when_all_three_fail_it_gives_up_after_every_round(self):
        for name, error in NEXT_ERRORS.items():
            with self.subTest(name):
                fake = Fake(commit=error, tag=error, github=error)
                with self.assertRaisesRegex(RuntimeError, '^listing: '):
                    self.list_with(fake)
                self.assertEqual(fake.asked, [SHA, TAG, GITHUB] * self.ROUNDS)
        fake = Fake(commit=NEXT_ERRORS['404'], tag=NEXT_ERRORS['503'], github=NEXT_ERRORS['read timeout'])
        with self.assertRaisesRegex(RuntimeError, '^listing: '):
            self.list_with(fake)

    def test_a_tree_github_cut_short_is_not_taken(self):
        fake = Fake(commit=NEXT_ERRORS['503'], tag=NEXT_ERRORS['503'], truncated=True)
        with self.assertRaisesRegex(RuntimeError, 'only part of the tree'):
            self.list_with(fake)

    def test_other_errors_ask_the_same_way_again_not_the_next(self):
        for name, error in OTHER_ERRORS.items():
            with self.subTest(name):
                fake = Fake(commit=error)
                with self.assertRaisesRegex(RuntimeError, '^listing: '):
                    self.list_with(fake)
                self.assertEqual(fake.asked, [SHA] * self.ROUNDS)
                fake = Fake(commit=NEXT_ERRORS['503'], tag=error)
                with self.assertRaisesRegex(RuntimeError, '^listing: '):
                    self.list_with(fake)
                self.assertEqual(fake.asked, [SHA, TAG] * self.ROUNDS)


class AutodeployListing(Listing, unittest.TestCase):
    ROUNDS = 5

    @classmethod
    def setUpClass(cls):
        cls.mod = load_autodeploy()

    def list_with(self, fake, alt=TAG):
        with mock.patch.object(self.mod, 'fetch', fake), mock.patch.object(self.mod.time, 'sleep'):
            flat, way = self.mod.listing(SHA, alt)
        for k, v in flat.items():
            self.assertEqual(v['name'].lstrip('/'), k)
        return list(flat.values()), way

    def test_files_come_from_github_first_once_github_listed_them_and_are_checked_against_it(self):
        mod = self.mod
        with mock.patch.object(mod.time, 'sleep'):
            fake = Fake(commit=NEXT_ERRORS['503'], tag=NEXT_ERRORS['503'])
            with mock.patch.object(mod, 'fetch', fake):
                flat, way = mod.listing(SHA, TAG)
                self.assertEqual(mod.verified(SHA, 'flow/app.py', flat, None, way == mod.GITHUB), CONTENT['flow/app.py'])
            self.assertTrue(fake.files_asked[0].startswith('https://raw.githubusercontent.com/'), fake.files_asked)
            # GitHub's copy wrong, a mirror's right: the right bytes, from the mirror
            fake = Fake(raw={**CONTENT, 'flow/app.py': TAMPERED})
            with mock.patch.object(mod, 'fetch', fake):
                self.assertEqual(mod.verified(SHA, 'flow/app.py', flat, None, True), CONTENT['flow/app.py'])
            # wrong everywhere: refused, and that is the error reported
            fake = Fake(raw={**CONTENT, 'flow/app.py': TAMPERED}, cdn={**CONTENT, 'flow/app.py': TAMPERED})
            with mock.patch.object(mod, 'fetch', fake), self.assertRaisesRegex(RuntimeError, 'content does not match the listing'):
                mod.verified(SHA, 'flow/app.py', flat, None, True)
            # with signatures: the signed sha256 decides, whichever way the listing came
            fake = Fake(raw={**CONTENT, 'flow/app.py': TAMPERED}, cdn=None)
            with mock.patch.object(mod, 'fetch', fake), self.assertRaisesRegex(RuntimeError, 'content does not match TOOLS'):
                mod.verified(SHA, 'flow/app.py', flat, sha256_b64(CONTENT['flow/app.py']), True)

    def test_github_s_copy_is_the_last_mirror_while_jsdelivr_listed(self):
        mod = self.mod
        with mock.patch.object(mod.time, 'sleep'):
            fake = Fake(cdn=None)
            with mock.patch.object(mod, 'fetch', fake):
                flat, way = mod.listing(SHA, TAG)
                self.assertEqual(way, SHA)
                self.assertEqual(mod.verified(SHA, 'flow/app.py', flat), CONTENT['flow/app.py'])
            self.assertEqual([u.split('/')[2] for u in fake.files_asked], mod.HOSTS + ['raw.githubusercontent.com'])


class PullListing(Listing, unittest.TestCase):
    ROUNDS = 6
    ARGV = ['-', '/nonexistent', 'Jasame/Flow', SHA, 'f' * 64, '/nonexistent/flow', '/nonexistent/xmc']

    def list_with(self, fake, alt=TAG):
        return run_pull(fake, alt, self.ARGV, upto='files, listed_by = listing()', then=lambda ns: ns['listing']())['then']

    def test_a_tag_that_is_not_a_build_tag_is_ignored(self):
        ns = run_pull(Fake(), 'main', self.ARGV, upto='files, listed_by = listing()')
        self.assertEqual(ns['alt'], '')


class PullManifest(unittest.TestCase):
    """flow-pull.sh to the end of its Python part: the same manifest, so the same check, whichever way it listed."""

    def manifest(self):
        names = ['flow/app.py', 'flow/public/next.js', 'xmc-admin/index.html']
        text = ''.join(f'{sha256_b64(CONTENT[n])}  {n}\n' for n in names)
        return hashlib.sha256(text.encode()).hexdigest()

    def pull(self, fake, want=None):
        with tempfile.TemporaryDirectory() as tmp:
            argv = ['-', tmp, 'Jasame/Flow', SHA, want or self.manifest(), str(Path(tmp) / 'flow'), str(Path(tmp) / 'xmc')]
            out = io.StringIO()
            with mock.patch('sys.stdout', out):
                run_pull(fake, TAG, argv)
            staged = {str(p.relative_to(Path(tmp) / 'files')): p.read_bytes() for p in (Path(tmp) / 'files').rglob('*') if p.is_file()}
            return out.getvalue(), staged, (Path(tmp) / 'MANIFEST').read_text()

    def test_github_s_files_pass_the_same_manifest_check(self):
        for way, fake in (('jsdelivr', Fake()), ('github', Fake(commit=NEXT_ERRORS['503'], tag=NEXT_ERRORS['read timeout']))):
            with self.subTest(way):
                said, staged, manifest = self.pull(fake)
                self.assertIn('3 files verified (3 downloaded', said)
                self.assertEqual(staged, {n: CONTENT[n] for n in ('flow/app.py', 'flow/public/next.js', 'xmc-admin/index.html')})
                self.assertEqual(hashlib.sha256(manifest.encode()).hexdigest(), self.manifest())
                if way == 'github':
                    self.assertIn('listed by github', said)
                    self.assertTrue(all(u.startswith('https://raw.githubusercontent.com/') for u in fake.files_asked), fake.files_asked)

    def test_a_wrong_file_from_github_or_a_wrong_manifest_still_aborts(self):
        fake = Fake(commit=NEXT_ERRORS['503'], tag=NEXT_ERRORS['503'], raw={**CONTENT, 'flow/app.py': TAMPERED})
        with self.assertRaisesRegex(RuntimeError, 'flow/app.py: content does not match the listing'):
            self.pull(fake)
        # GitHub listing other bytes than the release (a wrong tree): every file matches its listing, the manifest does not
        other = {**CONTENT, 'flow/app.py': TAMPERED}
        fake = Fake(commit=NEXT_ERRORS['503'], tag=NEXT_ERRORS['503'], listed=other, raw=other)
        with self.assertRaisesRegex(SystemExit, 'manifest mismatch'):
            self.pull(fake)

    def test_an_installed_copy_counts_only_when_its_hash_matches_github_s_listing(self):
        github = dict(commit=NEXT_ERRORS['503'], tag=NEXT_ERRORS['503'])
        for installed, downloaded in ((CONTENT['flow/app.py'], 2), (TAMPERED, 3)):  # same size either way
            with self.subTest(installed=installed), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / 'flow').mkdir()
                (Path(tmp) / 'flow' / 'app.py').write_bytes(installed)
                argv = ['-', tmp, 'Jasame/Flow', SHA, self.manifest(), str(Path(tmp) / 'flow'), str(Path(tmp) / 'xmc')]
                out = io.StringIO()
                with mock.patch('sys.stdout', out):
                    run_pull(Fake(**github), TAG, argv)
                self.assertIn(f'3 files verified ({downloaded} downloaded', out.getvalue())
                self.assertEqual((Path(tmp) / 'files' / 'flow' / 'app.py').read_bytes(), CONTENT['flow/app.py'])

    def test_all_three_failing_aborts(self):
        e = NEXT_ERRORS['503']
        with self.assertRaisesRegex(RuntimeError, '^listing: '):
            self.pull(Fake(commit=e, tag=e, github=e))


class SameRule(unittest.TestCase):
    def test_both_scripts_ask_the_next_way_and_check_files_the_same(self):
        auto = load_autodeploy()
        pull = run_pull(Fake(), TAG, PullListing.ARGV, upto='files, listed_by = listing()')
        for name, error in {**NEXT_ERRORS, **OTHER_ERRORS}.items():
            with self.subTest(name):
                self.assertEqual(auto.try_next(error()), name in NEXT_ERRORS)
                self.assertEqual(pull['try_next'](error()), name in NEXT_ERRORS)
        data = CONTENT['flow/app.py']
        for f, ok in (({'size': len(data), 'hash': sha256_b64(data)}, True), ({'size': len(data), 'git': git_sha1(data)}, True),
                      ({'size': len(data), 'hash': sha256_b64(b'x')}, False), ({'size': len(data), 'git': git_sha1(b'x')}, False),
                      ({'size': len(data) + 1, 'git': git_sha1(data)}, False), ({'size': len(data) + 1, 'hash': sha256_b64(data)}, False)):
            self.assertEqual((auto.matches(f, data), pull['matches'](f, data)), (ok, ok), f)
        self.assertEqual(auto.file_urls(SHA, 'flow/a b.py', True)[0], f'https://raw.githubusercontent.com/Jasame/Flow/{SHA}/flow/a%20b.py')


if __name__ == '__main__':
    unittest.main()
