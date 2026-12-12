"""Run a sandboxed copy with synthetic files and no system service or network access."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'set_slots.sh'


class SlotRollbackTests(unittest.TestCase):
    def test_exit_restores_both_files_until_health_succeeds(self):
        for mode, restarts in [('write', 1), ('compile', 1), ('restart', 2), ('restore', 2), ('health', 2), ('ok', 1)]:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = SCRIPT.read_text().replace('/opt/flow-gateway/', './').replace('/etc/flow-gateway.env', './gateway.env')
                source = source.replace('/var/backups/', './')
                self.assertIn('G=./gateway.py; E=./gateway.env', source)
                self.assertIn('B=./flow-gateway-slots-', source)
                code = 'GATEWAY_SLOTS=2\n' if mode == 'restore' else 'SLOTS=threading.BoundedSemaphore(2)\n'
                config = 'OTHER=keep\nGATEWAY_SLOTS=2\n'
                (root / 'gateway.py').write_text(code)
                (root / 'gateway.env').write_text(config)
                # Simulate the Linux in-place edit on BSD too. The file must actually change before rollback.
                stubs = """
id() { echo 0; }
sed() { echo 'GATEWAY_SLOTS=6' > gateway.py; }
python3() {
  if [ "$1" = - ] && [ "$MODE" = write ]; then echo partial > gateway.env; return 1; fi
  if [ "$1" = -m ] && [ "$MODE" = compile ]; then return 1; fi
  command python3 "$@"
}
systemctl() {
  echo restart >> calls
  if [ "$MODE" = restore ]; then return 1; fi
  [ "$MODE" != restart ] || [ "$(wc -l < calls)" -gt 1 ]
}
curl() { [ "$MODE" != health ]; }
sleep() { :; }
journalctl() { :; }
"""
                result = subprocess.run(['bash', '-c', stubs + source], cwd=root, timeout=10,
                                        env={'PATH': os.environ['PATH'], 'MODE': mode}, capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, mode == 'ok', result.stderr)
                if mode == 'restore':
                    self.assertIn('自动恢复未完成', result.stderr)
                self.assertEqual(len((root / 'calls').read_text().splitlines()), restarts)
                self.assertEqual((root / 'gateway.py').read_text(), 'GATEWAY_SLOTS=6\n' if mode == 'ok' else code)
                self.assertEqual((root / 'gateway.env').read_text(), 'OTHER=keep\nGATEWAY_SLOTS=6\n' if mode == 'ok' else config)
