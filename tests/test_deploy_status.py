"""Only the wait loop runs, with a simulated clock and scripted status responses."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPT = (Path(__file__).resolve().parents[1] / 'tools/deploy.sh').read_text()
WAIT = SCRIPT[SCRIPT.index('# Wait for the server'):]
BUILD = 'a' * 40


class DeployStatus(unittest.TestCase):
    def poll(self, mode=' e2e', late=False, **changes):
        status = dict(tag='b2', commit=BUILD, state='done', result='DEPLOYED', e2e_requested=True,
                      e2e=dict(failed=0, light=False, cleanup_ok=True))
        status.update(changes)
        clock = """
set -euo pipefail
P=b; N=2; STATUS_URL=fixture; now=0
date() { echo "$now"; }
sleep() { now=2401; }
curl() { printf '%s' "$DATA"; }
python3() { "$PYTHON" "$@"; }
"""
        if late:
            # The response is complete, but the final deadline check sees a late clock.
            clock += "last_clock() { now=2401; }\n"
            body = WAIT.replace('complete=1;', 'complete=1; last_clock;')
        else:
            body = WAIT
        return subprocess.run(['bash', '-c', clock + body], capture_output=True, text=True, timeout=8,
                              env=dict(DATA=json.dumps(status), PYTHON=sys.executable, E2E=mode,
                                       BUILD=BUILD, PATH='/usr/bin:/bin'))

    def test_timeout_never_accepts_previous_success_or_incomplete_status(self):
        for changes in (dict(tag='b1'), dict(state='testing'), dict(state='running'), dict(late=True)):
            with self.subTest(changes=changes):
                result = self.poll(**changes)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('timed out waiting for b2', result.stderr)

    def test_reject_mismatched_build_result_or_mode(self):
        for changes in (dict(commit='b' * 40), dict(result='ROLLBACK_FAILED'), dict(e2e_requested=False),
                        dict(e2e_light=True), dict(e2e=None), dict(e2e=dict(failed=1, cleanup_ok=True, light=False)),
                        dict(e2e=dict(failed=0, cleanup_ok=False, light=False)),
                        dict(e2e=dict(failed=0, cleanup_ok=True, light=True)),
                        dict(e2e=dict(failed=0, cleanup_ok=True, light=False, error='timeout'))):
            with self.subTest(changes=changes):
                result = self.poll(**changes)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('does not confirm', result.stderr)

    def test_matching_modes(self):
        for changes in ({}, dict(result='NOTHING_TO_DO'), dict(mode='', e2e_requested=False, e2e=None),
                        dict(mode=' e2e light', e2e_light=True, e2e=dict(failed=0, light=True, cleanup_ok=True))):
            with self.subTest(changes=changes):
                result = self.poll(**changes)
                self.assertEqual(result.returncode, 0, result.stderr)
