"""Exercise the post-fetch shell and rollback against temporary files and fake services."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / 'tools'


class PullFailures(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        self.live = root / 'site/app.py'
        self.live.parent.mkdir()
        self.live.write_text('old')
        self.db = root / 'site/data/flow.sqlite3'
        self.db.parent.mkdir()
        with sqlite3.connect(self.db) as conn:
            conn.execute('CREATE TABLE example (id integer)')
        conn.close()
        self.stage = root / 'stage/files/flow'
        self.stage.mkdir(parents=True)
        (self.stage / 'app.py').write_text('new')
        self.marker = root / 'fixture-deployed-commit'
        self.marker.write_text('old')
        (root / 'etc').mkdir()
        (root / 'etc/fixture.env').write_text(f'FLOW_AUDIO_DIR={root}/audio\n')
        for name, body in {
            'journalctl': ':', 'sleep': ':',
            'systemctl': """
                if [ "$1" = restart ]; then
                  echo restart >> "$OPS/restarts"
                  [ "$FAULT" != restart ] || [ "$(wc -l < "$OPS/restarts")" -gt 1 ]
                elif [ "$1" = daemon-reload ]; then
                  echo reload >> "$OPS/reloads"
                  [ "$FAULT" != reload ]
                elif [ "$1" = is-active ]; then
                  [ "$FAULT" != inactive ] || exit 3
                  echo active
                fi""",
            'curl': """
                case "$*" in
                  *featured*) echo '{"total":1,"items":[{"id":"x"}]}'
                    if [ "$FAULT" = library_timeout ]; then exit 28; fi ;;
                  *api/next/home*) echo 200
                    if [ "$FAULT" = timeout ]; then exit 28; fi ;;
                  *) if [ "$FAULT" = health ]; then echo 503; else echo 200; fi ;;
                esac""",
            'install': """
                if [ "$1" = -d ]; then exit 0; fi
                src=${@: -2:1}; dest=${@: -1}
                if [[ $dest == */app.py && $FAULT == install ]]; then exit 1; fi
                cp "$src" "$dest"
                if [[ $dest == */app.py && $FAULT == corrupt ]]; then echo broken > "$dest"; fi""",
            'cp': """
                if [[ $FAULT == backup && $* == *backup/files* ]]; then exit 1; fi
                if [[ $FAULT == restore && $2 == *backup/files* ]]; then exit 1; fi
                if [[ $FAULT == partial && $2 == *backup/files*/app.py ]]; then exit 1; fi
                exec /bin/cp "$@" """,
        }.items():
            script = root / name
            script.write_text('#!/bin/bash\n' + body + '\n')
            script.chmod(0o755)

    def environment(self, fault):
        return dict(PATH=f'{self.root}:/usr/bin:/bin', OPS=str(self.root), PY=sys.executable,
                    HERE=str(TOOLS), FAULT=fault, FLOW_SERVICE='fixture', FLOW_URL='mock')

    def rollback(self, fault=''):
        return subprocess.run(['bash', str(TOOLS / 'flow-pull-rollback.sh'), str(self.root / 'backup')],
                              env=self.environment(fault), cwd=self.root, capture_output=True, text=True, timeout=30)

    def pull(self, fault, expected):
        script = (TOOLS / 'flow-pull.sh').read_text()
        # No network, real system paths, signing, or privileged setup.
        body = script[script.index('# What would change'):].replace('/etc/', '$OPS/etc/')
        env = self.environment(fault)
        setup = """
set -u
F=$OPS/site; STAGE=$OPS/stage; BK=$OPS/backup; SVC=$FLOW_SERVICE
U=$FLOW_URL; AU=; XMC=; DRY=; SHA=new
"""
        result = subprocess.run(['bash', '-c', setup + body], env=env, cwd=self.root,
                                text=True, capture_output=True, timeout=40)
        log = result.stdout + result.stderr
        self.assertEqual([s for s in log.splitlines() if s.startswith('RESULT=')], ['RESULT=' + expected], log)
        self.assertEqual(result.returncode == 0, expected == 'DEPLOYED', log)
        self.assertEqual(self.marker.read_text().strip(), 'new' if expected == 'DEPLOYED' else 'old')
        if expected == 'ABORT_BACKUP':
            self.assertFalse((self.root / 'restarts').exists())
        if expected in ('ROLLED_BACK', 'ABORT_BACKUP'):
            self.assertEqual(self.live.read_text(), 'old')

    def test_success(self):
        self.pull('', 'DEPLOYED')
        self.assertEqual(self.live.read_text(), 'new')

    def test_copy_error(self):
        self.pull('backup', 'ABORT_BACKUP')

    def test_missing_database_is_not_created(self):
        self.db.unlink()
        self.pull('', 'ABORT_BACKUP')
        self.assertFalse(self.db.exists())

    def test_failed_install(self):
        self.pull('install', 'ROLLED_BACK')

    def test_corrupt_install(self):
        self.pull('corrupt', 'ROLLED_BACK')

    def test_restart_failure_then_recovery(self):
        self.pull('restart', 'ROLLED_BACK')

    def test_new_files_only(self):
        self.live.write_text('old')
        (self.stage / 'app.py').unlink()
        (self.stage / 'new.py').write_text('addition')
        self.pull('restart', 'ROLLED_BACK')
        self.assertFalse((self.live.parent / 'new.py').exists())

    def test_restore_old_override_and_remove_new_one(self):
        overrides = self.root / 'etc/systemd/system/fixture.service.d'
        overrides.mkdir(parents=True)
        old = overrides / '60-flow-malloc.conf'
        old.write_text('old override')
        self.pull('restart', 'ROLLED_BACK')
        self.assertEqual(old.read_text(), 'old override')
        self.assertFalse((overrides / '61-flow-tts.conf').exists())
        self.assertEqual((self.root / 'reloads').read_text().splitlines(), ['reload', 'reload'])

    def test_reload_failure_during_rollback(self):
        self.pull('reload', 'ROLLBACK_FAILED')

    def test_unhealthy_after_rollback(self):
        self.pull('health', 'ROLLBACK_FAILED')

    def test_inactive_after_rollback(self):
        self.pull('inactive', 'ROLLBACK_FAILED')

    def test_restore_copy_error(self):
        # Trigger rollback through an install error and fail the restore too.
        script = self.root / 'install'
        script.write_text(script.read_text().replace('FAULT == install', 'FAULT == restore'))
        self.pull('restore', 'ROLLBACK_FAILED')

    def test_zero_byte_database_is_not_a_backup(self):
        self.db.write_bytes(b'')
        self.pull('', 'ABORT_BACKUP')
        self.assertEqual(self.db.stat().st_size, 0)

    def test_schema_less_sqlite_is_not_a_backup(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute('DROP TABLE example')
        conn.close()
        self.assertGreater(self.db.stat().st_size, 0)
        self.pull('', 'ABORT_BACKUP')

    def test_http_200_with_failed_transfer_rolls_back(self):
        self.pull('timeout', 'ROLLED_BACK')

    def test_valid_library_json_with_failed_transfer_rolls_back(self):
        self.pull('library_timeout', 'ROLLED_BACK')

    def test_manual_rollback_restores_previous_marker_after_health_passes(self):
        self.pull('', 'DEPLOYED')
        failed = self.rollback('health')
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(self.marker.read_text().strip(), 'new')
        restored = self.rollback()
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertEqual(self.marker.read_text(), 'old')
        self.assertEqual(self.live.read_text(), 'old')

    def test_first_install_rollback_removes_new_marker(self):
        self.marker.unlink()
        self.pull('', 'DEPLOYED')
        restored = self.rollback()
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertFalse(self.marker.exists())

    def test_failed_restore_still_repairs_other_files_and_removes_additions(self):
        other = self.live.parent / 'other.py'
        other.write_text('old other')
        (self.stage / 'other.py').write_text('new other')
        (self.stage / 'new.py').write_text('addition')
        self.pull('', 'DEPLOYED')
        failed = self.rollback('partial')
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn('rollback restore failed:', failed.stderr)
        self.assertIn('rollback incomplete:', failed.stderr)
        self.assertNotIn('rolled back:', failed.stdout)
        self.assertEqual(self.live.read_text(), 'new')
        self.assertEqual(other.read_text(), 'old other')
        self.assertFalse((self.live.parent / 'new.py').exists())
        self.assertEqual((self.root / 'restarts').read_text().splitlines(), ['restart'])
        self.assertEqual(self.marker.read_text().strip(), 'new')
