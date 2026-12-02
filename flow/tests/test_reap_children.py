"""Background jobs the site starts (例句预生成, 单词搭配 at night, the quick marking check) are collected when they end:
no zombie (Z) is left until the next restart (A1, 香港 2026-12-02). console_ops.spawn starts them; nothing else may
call subprocess.Popen for a job that outlives the request."""
import os, re, subprocess, sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import console_ops  # noqa: E402

HERE = Path(__file__).resolve().parents[1]


class ReapTests(unittest.TestCase):
    def test_a_finished_job_is_collected(self):
        proc = console_ops.spawn([sys.executable, '-c', 'pass'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        for _ in range(100):
            if proc.returncode is not None:
                break
            time.sleep(0.05)
        self.assertEqual(proc.returncode, 0)
        with self.assertRaises(ChildProcessError):  # already waited for: no zombie left behind
            os.waitpid(proc.pid, os.WNOHANG)

    def test_background_jobs_start_through_spawn(self):
        for name in ('ai_routes.py', 'word_extras.py', 'console_ops.py'):
            src = (HERE / name).read_text(encoding='utf-8')
            calls = [m.start() for m in re.finditer(r'subprocess\.Popen\(', src)]
            allowed = src.count('proc = subprocess.Popen(cmd, **kw)') if name == 'console_ops.py' else 0
            self.assertEqual(len(calls), allowed, name)


if __name__ == '__main__':
    unittest.main()
