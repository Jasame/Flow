"""Test timer decisions with a local substitute for the pull script and no network."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / 'tools/flow-autodeploy.py'


class PullStatus(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('pull_status', SCRIPT)
        mod = self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        mod.AD = root / 'ad'
        mod.STATUS = root / 'status.json'
        mod.SITE = dict(prefix='b', signer='fixture', home=root / 'home')
        mod.BETA = True
        mod.ENV = {'PATH': '/usr/bin:/bin'}
        mod.journal = Mock()
        mod.signing_on = Mock(return_value=False)
        mod.request_for = Mock(return_value='a' * 40 + ' ' + 'b' * 64 + ' e2e')
        mod.listing = Mock(return_value=(dict.fromkeys(mod.TOOLS), 'a' * 40))
        mod.run_e2e = Mock(return_value={})

    def pull(self, marker, code, expected, timeout=False):
        mod = self.mod
        script = f'# F=${{FLOW_DIR:-fixture}}\necho RESULT={marker}\nexit {code}\n'
        mod.verified = lambda *args: script.encode()
        real_run = subprocess.run

        def run(cmd, **kwargs):
            if timeout:
                kwargs['stdout'].write(f'RESULT={marker}\n')
                raise subprocess.TimeoutExpired(cmd, kwargs['timeout'])
            return real_run(cmd, **kwargs)

        with patch.object(subprocess, 'run', run):
            mod.main()
        status = json.loads(mod.STATUS.read_text())
        self.assertEqual((status['state'], status['result']), ('done', expected))
        if expected in ('DEPLOYED', 'NOTHING_TO_DO'):
            self.assertEqual((mod.AD / 'installed').read_text(), '1')
            self.assertTrue((mod.SITE['home'] / 'flow-pull.sh').exists())
            mod.run_e2e.assert_called_once()
        else:
            self.assertFalse((mod.AD / 'installed').exists())
            self.assertFalse(mod.SITE['home'].exists())
            mod.run_e2e.assert_not_called()

    def test_failed_after_deployed(self):
        self.pull('DEPLOYED', 7, 'PULL_FAILED')

    def test_failed_after_no_change(self):
        self.pull('NOTHING_TO_DO', 9, 'PULL_FAILED')

    def test_timeout_after_deployed(self):
        self.pull('DEPLOYED', 0, 'PULL_TIMEOUT', timeout=True)

    def test_timeout_after_no_change(self):
        self.pull('NOTHING_TO_DO', 0, 'PULL_TIMEOUT', timeout=True)

    def test_preserve_rollback_failure(self):
        self.pull('ROLLBACK_FAILED', 1, 'ROLLBACK_FAILED')

    def test_success(self):
        self.pull('DEPLOYED', 0, 'DEPLOYED')

    def test_no_change(self):
        self.pull('NOTHING_TO_DO', 0, 'NOTHING_TO_DO')

    def test_lock_closed_on_contention_and_early_return(self):
        mod = self.mod
        mod.AD.mkdir()
        handles = []
        real_open = Path.open

        def capture(*args, **kwargs):
            handles.append(real_open(*args, **kwargs))
            return handles[-1]
        mod.request_for.side_effect = OSError('fixture')
        with patch.object(Path, 'open', capture):
            with patch.object(mod.fcntl, 'flock', side_effect=BlockingIOError):
                mod.main()
            self.assertTrue(handles[0].closed)
            mod.main()
            self.assertTrue(handles[1].closed)
