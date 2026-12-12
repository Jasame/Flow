"""Daily E2E must report this invocation only. No site, account, or AI involved."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'tools/flow-autodeploy.py'


class DailyReport(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('daily_test', SCRIPT)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = work = Path(tmp.name)
        self.mod.OPS = self.mod.DAILY = work
        self.mod.DAILY_STATUS = work / 'daily.json'
        self.mod.DAILY_HOUR = self.mod.time.localtime().tm_hour
        self.mod.BETA = False
        self.mod.ENV = {'QA_LIGHT': '1'}
        self.script = work / 'qa_e2e.py'
        self.report = work / 'report.json'
        self.data = dict(checks=dict(total=175, failed=0), failed=[], seconds=1, ai_calls_used=0, server_errors=[])
        self.report.write_text(json.dumps(self.data))
        checks = [dict(who='a2', name=str(i), ok=True, skipped=False) for i in range(11)]
        checks.append(dict(who='cleanup', name='no row of the test accounts is left', ok=True, skipped=False))
        self.data.update(checks=dict(total=12, failed=0, skipped=0), all_checks=checks, light=False, crashes={})
        self.write_report = ("from pathlib import Path\nimport os\n"
                             "assert 'QA_LIGHT' not in os.environ\n"
                             "assert Path(os.environ['QA_AUDIO']).resolve() == Path.cwd() / 'qa-audio'\n"
                             f"Path(__file__).with_name('report.json').write_text({json.dumps(self.data)!r})\n")

    def daily(self, source):
        self.script.write_text(source)
        self.mod.daily()
        return json.loads(self.mod.DAILY_STATUS.read_text())

    def test_success_publishes_current_report(self):
        status = self.daily(self.write_report)
        self.assertEqual(status['checks'], 12)
        self.assertEqual(json.loads(self.report.read_text()), self.data)

    def test_missing_or_invalid_report(self):
        for source in ('pass', "from pathlib import Path; Path(__file__).with_name('report.json').write_text('null')"):
            with self.subTest(source=source):
                self.mod.DAILY_STATUS.unlink(missing_ok=True)
                result = self.daily(source)
                self.assertIn('error', result)
                self.assertNotIn('checks', result)

    def test_exit_failure_even_with_new_report(self):
        result = self.daily(self.write_report + 'raise SystemExit(7)')
        self.assertIn('exited 7', result['error'])
        self.assertNotIn('checks', result)

    def test_timeout(self):
        with patch.object(subprocess, 'run', side_effect=subprocess.TimeoutExpired('fixture', 1)):
            result = self.daily('pass')
        self.assertIn('timed out', result['error'])
        self.assertNotIn('checks', result)

    def test_reject_invalid_counts_and_missing_cleanup(self):
        for changes in (dict(checks=dict(total=0, failed=0, skipped=0), all_checks=[]),
                        dict(checks=dict(total=True, failed=0, skipped=0)),
                        dict(checks=dict(total=12, failed=1, skipped=0)),
                        dict(all_checks=self.data['all_checks'][:-1] + [self.data['all_checks'][0]]),
                        dict(all_checks=self.data['all_checks'][:-1] + [dict(self.data['all_checks'][-1], skipped=True)],
                             checks=dict(total=12, failed=0, skipped=1)),
                        dict(all_checks=None), dict(server_errors=None), dict(crashes={'a2': 'failed'})):
            with self.subTest(changes=changes):
                self.report.write_text(json.dumps(dict(self.data, **changes)))
                self.assertIn('error', self.mod.e2e_summary(self.work))

    def test_server_errors_and_cleanup_failure_are_visible(self):
        self.data['server_errors'] = [dict(method='GET', path='/fixture', status=503)]
        self.report.write_text(json.dumps(self.data))
        result = self.mod.e2e_summary(self.work)
        self.assertEqual(result['server_errors'], 1)
        self.assertTrue(result['cleanup_ok'])
        self.data['all_checks'][-1]['ok'] = False
        self.data['failed'] = self.data['all_checks'][-1:]
        self.data['checks']['failed'] = 1
        self.report.write_text(json.dumps(self.data))
        self.assertFalse(self.mod.e2e_summary(self.work)['cleanup_ok'])
