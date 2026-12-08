"""The server lists a release's files by the build's tag when jsDelivr fails on the commit (2026-12-08).

Both listings (tools/flow-autodeploy.py's, which takes the tools, and tools/flow-pull.sh's, which takes the release
files) ask data.jsdelivr.com for the commit's files. After a 404 (b34, 2026-11-25), a 5xx or a timeout (b231: 503
"first byte timeout", b232: read timeout, 2026-12-08) they ask for the same tree by its tag, build-<sha12>; when the
tag fails too they give up as before (ABORT_FETCH). Any other error is asked again for the commit after a pause.
"""
import importlib.util, io, json, os, re, sys, types, unittest, urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SHA = '0123456789abcdef0123456789abcdef01234567'
TAG = 'build-0123456789ab'
FILES = [{'name': '/flow/app.py', 'hash': 'x'}]


def http(code):
    return urllib.error.HTTPError('https://data.jsdelivr.com/x', code, 'err', {}, io.BytesIO(b''))


# what jsDelivr does to the commit's listing -> whether the tag is asked next
TAG_ERRORS = {
    'read timeout': lambda: TimeoutError('The read operation timed out'),
    'connect timeout': lambda: urllib.error.URLError(TimeoutError('timed out')),
    '503': lambda: http(503),
    '500': lambda: http(500),
    '504': lambda: http(504),
    '404': lambda: http(404),
}
OTHER_ERRORS = {
    '403': lambda: http(403),
    '429': lambda: http(429),
    'connection reset': lambda: ConnectionResetError(104, 'reset'),
    'dns': lambda: urllib.error.URLError(OSError(-2, 'Name or service not known')),
    'bad json': lambda: ValueError('Expecting value'),
}


class Fake:
    """data.jsdelivr.com: `commit` and `tag` say what each ref's listing does (an error factory, or None for the list)."""

    def __init__(self, commit, tag=None):
        self.answers = {SHA: commit, TAG: tag}
        self.asked = []

    def __call__(self, url, *a, **k):
        ref = re.search(r'@([^/]+)/flat$', url).group(1)
        self.asked.append(ref)
        answer = self.answers[ref]
        if answer is None:
            return json.dumps({'files': FILES}).encode()
        raise answer()


def load_autodeploy():
    spec = importlib.util.spec_from_file_location('flow_autodeploy', ROOT / 'tools' / 'flow-autodeploy.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_pull(tree_ref):
    """flow-pull.sh's Python, from its start up to the listing's first use, with FLOW_TREE_REF as given."""
    text = (ROOT / 'tools' / 'flow-pull.sh').read_text()
    body = re.search(r"<<'PYEOF' \|\| \{ echo ABORT_FETCH; exit 1; \}\n(.*?)^PYEOF$", text, re.S | re.M)
    assert body, 'flow-pull.sh: the Python part (<<PYEOF, ABORT_FETCH when it fails) moved'
    head, sep, _ = body.group(1).partition("flat = {f['name'].lstrip('/'): f for f in listing()}")
    assert sep, "flow-pull.sh: the listing's first use moved"
    ns = {'__name__': 'flow_pull'}
    env = {k: v for k, v in os.environ.items() if k != 'FLOW_TREE_REF'}
    if tree_ref:
        env['FLOW_TREE_REF'] = tree_ref
    with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sys, 'argv', ['-', '/nonexistent', 'Jasame/Flow', SHA, 'f' * 64, '/x', '/y']):
        exec(compile(head, 'flow-pull.sh', 'exec'), ns)
    return ns


class Listing:
    """The same cases for both listings; a subclass says how to run one and how many rounds it makes."""
    ROUNDS = None

    def list_with(self, fake, alt=TAG):
        raise NotImplementedError

    def test_a_timeout_a_5xx_or_a_404_for_the_commit_lists_by_the_tag(self):
        for name, error in TAG_ERRORS.items():
            with self.subTest(name):
                fake = Fake(commit=error, tag=None)
                files, ref = self.list_with(fake)
                self.assertEqual(files, FILES)
                self.assertEqual(ref, TAG)
                self.assertEqual(fake.asked, [SHA, TAG])

    def test_when_the_tag_fails_too_it_gives_up_after_every_round(self):
        for name, error in TAG_ERRORS.items():
            with self.subTest(name):
                fake = Fake(commit=error, tag=error)
                with self.assertRaisesRegex(RuntimeError, '^listing: '):
                    self.list_with(fake)
                self.assertEqual(fake.asked, [SHA, TAG] * self.ROUNDS)

    def test_other_errors_ask_the_commit_again_not_the_tag(self):
        for name, error in OTHER_ERRORS.items():
            with self.subTest(name):
                fake = Fake(commit=error, tag=None)
                with self.assertRaisesRegex(RuntimeError, '^listing: '):
                    self.list_with(fake)
                self.assertEqual(fake.asked, [SHA] * self.ROUNDS)

    def test_without_a_tag_only_the_commit_is_asked(self):
        fake = Fake(commit=TAG_ERRORS['read timeout'])
        with self.assertRaisesRegex(RuntimeError, '^listing: '):
            self.list_with(fake, alt=None)
        self.assertEqual(fake.asked, [SHA] * self.ROUNDS)

    def test_the_commit_listed_first_time_asks_nothing_else(self):
        fake = Fake(commit=None, tag=TAG_ERRORS['503'])
        files, ref = self.list_with(fake)
        self.assertEqual((files, ref, fake.asked), (FILES, SHA, [SHA]))


class AutodeployListing(Listing, unittest.TestCase):
    ROUNDS = 5

    @classmethod
    def setUpClass(cls):
        cls.mod = load_autodeploy()

    def list_with(self, fake, alt=TAG):
        with mock.patch.object(self.mod, 'fetch', fake), mock.patch.object(self.mod.time, 'sleep'):
            flat, ref = self.mod.listing(SHA, alt)
        return [{'name': '/' + k, **{x: y for x, y in v.items() if x != 'name'}} for k, v in flat.items()], ref


class PullListing(Listing, unittest.TestCase):
    ROUNDS = 6

    def list_with(self, fake, alt=TAG):
        ns = load_pull(alt)
        asked_before = len(fake.asked)
        ns['fetch'] = fake
        ns['time'] = types.SimpleNamespace(sleep=lambda s: None)
        files = ns['listing']()
        # flow-pull.sh does not say which ref answered: the last one asked did
        return files, fake.asked[-1] if len(fake.asked) > asked_before else None

    def test_a_tag_that_is_not_a_build_tag_is_ignored(self):
        ns = load_pull('main')
        self.assertEqual(ns['alt'], '')


class SameRule(unittest.TestCase):
    def test_both_listings_ask_by_the_tag_for_the_same_errors(self):
        auto, pull = load_autodeploy().by_tag, load_pull(TAG)['by_tag']
        for name, error in {**TAG_ERRORS, **OTHER_ERRORS}.items():
            with self.subTest(name):
                self.assertEqual(auto(error()), name in TAG_ERRORS)
                self.assertEqual(pull(error()), name in TAG_ERRORS)


if __name__ == '__main__':
    unittest.main()
