"""Tests for scripts/trim_output.py, the trimmer behind scripts/run.py.

The PostToolUse trimming hook was removed in 1.0.8; the last class checks that
nothing of it is left. The long test run is real: a generated unittest module
with many verbose tests and one failure is run in a temp directory.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import _isolate  # noqa: E402,F401  (NAVITOK_HOME in a temp folder)
import trim_output as tr  # noqa: E402

ERROR_MSG = "AssertionError: 41 != 42 : invoice total off by one (Ünïcode)"

GEN = '''import unittest

class Many(unittest.TestCase):
{tests}
    def test_zz_invoice(self):
        self.assertEqual(41, 42, "invoice total off by one (Ünïcode)")

if __name__ == "__main__":
    unittest.main(verbosity=2)
'''


class Trim(unittest.TestCase):
    opt = dict(tr.DEFAULTS, max_lines=20, head=2, tail=3, context=1)

    def test_short_untouched(self):
        self.assertIsNone(tr.trim_text("a\nb\n", self.opt))

    def test_collapse_and_keep_errors(self):
        lines = ["start", "header"] + [f"noise {chr(97 + i % 26)}{i * 7 % 13}" for i in range(60)] + \
                ["ERROR: disk full", "detail"] + [f"more {chr(97 + i % 26)}x" for i in range(40)] + \
                [f"Downloading {i}/500" for i in range(500)] + ["done"]
        text, before, after = tr.trim_text("\n".join(lines), self.opt)
        self.assertEqual(before, len(lines))
        self.assertLess(after, 40)
        self.assertIn("similar lines", text)
        self.assertIn("ERROR: disk full", text)
        self.assertIn("detail", text)                 # context after an error line
        self.assertTrue(text.rstrip().endswith("done"))
        self.assertIn("lines omitted", text)

    def test_traceback_kept_whole(self):
        tb = ["Traceback (most recent call last):", '  File "a.py", line 3, in <module>',
              "    f()", '  File "a.py", line 2, in f', "    1/0", "ZeroDivisionError: division by zero"]
        lines = [f"line {chr(97 + i % 26)}" for i in range(100)] + tb + [f"tail {chr(97 + i % 26)}" for i in range(50)]
        text, _, _ = tr.trim_text("\n".join(lines), self.opt)
        self.assertIn("\n".join(tb), text)

    def test_long_failing_test_run_keeps_the_error(self):
        with tempfile.TemporaryDirectory() as t:
            src = GEN.format(tests="\n".join(f"    def test_{i:04d}(self):\n        pass" for i in range(400)))
            (Path(t) / "test_gen.py").write_text(src, encoding="utf-8")
            err = subprocess.run([sys.executable, "test_gen.py"], cwd=t, capture_output=True, text=True,
                                 encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8")).stderr
        text, before, after = tr.trim_text(err, tr.DEFAULTS)
        self.assertGreater(before, tr.DEFAULTS["max_lines"])
        self.assertLess(after, 80)
        for part in (ERROR_MSG, "FAIL: test_zz_invoice", "FAILED (failures=1)"):
            self.assertIn(part, text)


class Logs(unittest.TestCase):
    def test_rotation_keeps_the_newest(self):
        t0 = datetime(2026, 11, 26, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as t:
            for i in range(5):
                tr.save_log(t, "cmd", f"out {i}", "", dict(tr.DEFAULTS, keep_logs=3), "run", t0 + timedelta(seconds=i))
            logs = sorted((Path(t) / ".navitok" / "logs").glob("*.log"))
            self.assertEqual(len(logs), 3)
            self.assertIn("out 2", logs[0].read_text(encoding="utf-8"))


class NoHook(unittest.TestCase):
    def test_no_post_tool_use_hook(self):
        data = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        self.assertNotIn("PostToolUse", data["hooks"])

    def test_run_sh_ignores_the_old_trim_call(self):
        # A session that was open during the change may still call it.
        _isolate.reset()
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / ".navitok").mkdir()
            (Path(t) / ".navitok" / "config.json").write_text('{"trim_output": true}', encoding="utf-8")
            payload = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "cwd": t, "session_id": "s",
                       "tool_response": {"stdout": "x\n" * 1000, "stderr": ""}}
            r = subprocess.run(["sh", str(ROOT / "hooks" / "run.sh"), "trim"], capture_output=True,
                               input=json.dumps(payload).encode("utf-8"),
                               env=dict(os.environ, CLAUDE_PROJECT_DIR=t))
        self.assertEqual((r.returncode, r.stdout), (0, b""))
        import errlog
        self.assertEqual(errlog.entries(), [])


if __name__ == "__main__":
    unittest.main()
