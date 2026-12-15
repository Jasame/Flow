"""Archive policy checks; bootability is checked against the extracted ZIP by release.py."""
import hashlib
import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('release', ROOT / 'tools/release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
spec = importlib.util.spec_from_file_location('build_release', ROOT / 'tools/build_release.py')
build_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_release)


class ReleaseTests(unittest.TestCase):
    def test_private_and_unsafe_paths_are_rejected(self):
        for path in ['../secret', '/etc/flow.env', 'flow/data/user.json', 'flow/backups/save.tar',
                     'flow/recordings/a.ogg', 'flow/uploads/a', 'flow/flow.env', 'flow/.env',
                     'flow/user.sqlite3', 'flow/user.db-wal', 'flow/adc.json',
                     'flow/service-account.json', 'flow/private.key', 'flow/a\\b']:
            with self.subTest(path=path), self.assertRaises(ValueError):
                release.safe_name(path)
        release.safe_name('flow/flow.env.example')

    def test_missing_upgrade_operand_is_rejected(self):
        files = release.source_files(ROOT)
        for path in ['flow/corpus_data/yl-reference.json', 'flow/flow-daily.timer',
                     'flow/public/next.js', 'flow-gateway/nginx_update.py']:
            with self.subTest(path=path), self.assertRaises(ValueError):
                release.check_requirements({n: b for n, b in files.items() if n != path})

    def test_unlisted_files_do_not_change_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, data in release.source_files(ROOT).items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            (root / 'flow/personal-learning-records.json').write_text('private')
            (root / 'flow/flow.env').write_text('SECRET=private')
            self.assertEqual(release.source_files(ROOT), release.source_files(root))

    def test_corrupted_or_extra_archive_data_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'package.zip'
            path.write_bytes(release.archive_bytes(ROOT) + b'unexpected private data')
            with self.assertRaises(ValueError):
                release.validate(path, ROOT)



class InstalledImportsTests(unittest.TestCase):
    """A flow/ module another module imports must be installed by upgrade.sh (#899: an upgraded server would not start)."""

    def test_every_import_form_is_read(self):
        source = ("import a\nimport b.c as bc\nfrom d import e\nfrom . import f\nimport importlib\n"
                  "def later():\n    import g\n    return __import__('h'), importlib.import_module('i.j')\n")
        self.assertEqual(release.imported_modules(source), {'a', 'b', 'd', 'g', 'h', 'i', 'importlib'})

    def test_a_module_imported_but_not_installed_fails(self):
        for how in ('import b\n', 'from b import x\n', "y = __import__('b').x\n"):
            files = {'flow/a.py': how.encode(), 'flow/b.py': b'x = 1\n', 'flow/tests/test_c.py': b'import c\n'}
            with self.subTest(how=how):
                with self.assertRaisesRegex(ValueError, r'flow/b\.py \(imported by flow/a\.py\)'):
                    release.check_installed_imports(files, {'a.py'})
                release.check_installed_imports(files, {'a.py', 'b.py'})
        # outside modules (the standard library, packages) and tests are not this list's business
        release.check_installed_imports({'flow/a.py': b'import json, sqlite3\n', 'flow/tests/t.py': b'import c\n'}, {'a.py'})

    def test_the_upgrade_list_installs_every_imported_module(self):
        script = (ROOT / 'flow/upgrade.sh').read_text()
        installed = set(re.findall(r'^FLOW_FILES=\(\n(.*?)^\)', script, re.S | re.M)[0].split())
        files = {n: (ROOT / n).read_bytes() for n in (ROOT / 'tools/release-files.txt').read_text().split()
                 if re.fullmatch(r'flow/\w+\.py', n)}
        self.assertIn('flow/next_service.py', files)
        release.check_installed_imports(files, installed)
        for module in ('evidence_rules.py', 'history_service.py'):
            with self.subTest(module=module), self.assertRaises(ValueError):
                release.check_installed_imports(files, installed - {module})

# Tracked under flow/ or flow-gateway/ but never installed, and why. Anything else there must be in
# tools/release-files.txt: the server installs only listed files, so an unlisted page, picture or module works on a
# laptop and is missing in production (r19: the guide's login.jpg nearly shipped without being listed).
NOT_SHIPPED = {
    'flow/corpus_data/candidates/': 'material candidates still under review',
    'flow/corpus_data/meaning-fixes-notes.md': "the editors' record of the reviewed senses and transcriptions (tools/audit_meanings.py, tools/audit_phonetics.py)",
    'flow/corpus_data/pilot/make_audio.py': 'makes the pilot audio on a desktop',
    'flow/corpus_data/v5/EXAMPLE.science.B2.json': 'an example for material authors',
    'flow/corpus_data/v5/PRODUCTION.md': "the editors' weekly production steps for new materials",
    'flow/public/src/': 'the source parts of next.js and next.css (tools/build_front.py joins them)',
}
CONSOLE = ('index.html', 'admin.js', 'admin.css')  # tools/flow-pull.sh installs these from xmc-admin/ by name


def tracked():
    import shutil, subprocess
    if not shutil.which('git') or not (ROOT / '.git').exists():
        return None
    out = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [n for n in out.splitlines() if n]


class ReleaseListTests(unittest.TestCase):
    def setUp(self):
        self.files = tracked()
        if self.files is None:
            self.skipTest('not a git checkout (the release ZIP has no history)')
        self.listed = [n for n in (ROOT / 'tools/release-files.txt').read_text().splitlines() if n]

    def test_every_shipped_area_file_is_listed_or_explained(self):
        listed = set(self.listed)
        missing = [n for n in self.files if n.startswith(('flow/', 'flow-gateway/')) and n not in listed
                   and not any(n == k or (k.endswith('/') and n.startswith(k)) for k in NOT_SHIPPED)]
        if missing:
            python = any(n.startswith('flow/') and n.endswith('.py') and not n.startswith('flow/tests/') for n in missing)
            self.fail('not in the release list. Add to tools/release-files.txt (sorted), one line each:\n'
                      + '\n'.join(missing)
                      + ('\nA new flow/ module also needs its name in FLOW_FILES in flow/upgrade.sh.' if python else '')
                      + '\nIf a file must not reach the server, list it in NOT_SHIPPED (tests/test_release.py) with the reason.')

    def test_every_listed_file_is_in_git_except_the_ones_a_release_builds(self):
        # next.js, next.css and the guide PDF are built when a commit is released (tools/build_release.py), so git has
        # every other listed file, and none of these
        self.assertEqual(sorted(set(self.listed) - set(self.files)), sorted(build_release.GENERATED))
        self.assertFalse(any(n.startswith(k) for n in self.listed for k in NOT_SHIPPED if k.endswith('/')))

    def test_the_files_a_release_builds_are_never_committed(self):
        import subprocess
        self.assertEqual([n for n in build_release.GENERATED if n in self.files], [])
        ignored = subprocess.run(['git', 'check-ignore', '--no-index', *build_release.GENERATED], cwd=ROOT, capture_output=True, text=True).stdout.split()
        self.assertEqual(sorted(ignored), sorted(build_release.GENERATED), 'list them in .gitignore')

    def test_the_release_list_is_sorted_one_file_per_line(self):
        # two pull requests that each add a file then touch different lines, and git merges them on its own
        self.assertEqual(self.listed, sorted(set(self.listed)), 'keep tools/release-files.txt sorted, one path per line')

    def test_the_console_files_are_the_ones_the_deploy_installs(self):
        pull = (ROOT / 'tools/flow-pull.sh').read_text()
        self.assertIn('for n in ' + repr(CONSOLE), pull)
        page_parts = sorted(n.split('/')[1] for n in self.files if n.startswith('xmc-admin/') and n.endswith(('.html', '.js', '.css')))
        self.assertEqual(page_parts, sorted(CONSOLE), 'a new console file must be added to tools/flow-pull.sh (names += ...)')

    def test_the_console_page_asks_for_its_files_by_their_content(self):
        """xmc.hk keeps admin.js and admin.css in the browser for 12 hours, so the page asks for each as ?v=<the first 10 of
        its sha256>: a changed file is a new address and is fetched at once (r29: the 老师注册链接 card stayed hidden behind
        a cached admin.js that still had the old ?v=2.2.3)."""
        page = (ROOT / 'xmc-admin/index.html').read_text(encoding='utf-8')
        for name in CONSOLE[1:]:
            want = hashlib.sha256((ROOT / 'xmc-admin' / name).read_bytes()).hexdigest()[:10]
            # by a relative address: the same page serves 语流's console (/flow/) and the 内测版's (/flow-beta/)
            got = re.findall(r'(?:src|href)="' + re.escape(name) + r'\?v=([^"\']+)', page)
            self.assertEqual(got, [want], f'xmc-admin/index.html: ask for {name}?v={want} (its content changed)')

    def test_nothing_of_the_classic_site_ships(self):
        """r20: the classic site is archived in archive/classic/ and is neither listed nor served."""
        self.assertFalse([n for n in self.listed if n.startswith('archive/')])
        public = {n.split('/')[-1] for n in self.listed if n.startswith('flow/public/') and n.count('/') == 2}
        self.assertEqual(public, {'next.html', 'next.js', 'next.css', 'sw.js', 'manifest.webmanifest', 'icon-192.png', 'icon-512.png',
                                  'apple-touch-icon.png', 'survey.html', 'survey.js', 'survey.css', 'literata.woff2',
                                  'about.html', 'about.js', 'about.css',
                                  'icon-192-beta.png', 'icon-512-beta.png', 'apple-touch-icon-beta.png'})  # the 内测版's (app.py beta_icons)


if __name__ == '__main__':
    unittest.main()
