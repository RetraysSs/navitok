"""End to end with non-ASCII paths (1.0.3): the real hooks/run.sh and
statusline.py run as subprocesses, the way Claude Code runs them, with the
project, home and transcript under folders named with Ü, ş and ı. UTF-8
overrides are removed from the environment so the platform default encoding
(the ANSI code page on Windows, e.g. cp1254) is in effect. Synthetic data only.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_SH = ROOT / "hooks" / "run.sh"
STATUSLINE = ROOT / "scripts" / "statusline.py"
sys.path.insert(0, str(ROOT / "scripts"))
import _isolate  # noqa: E402,F401  (NAVITOK_HOME in a temp folder)
import posix_shell  # noqa: E402

SH = posix_shell.find_shell() if os.name == "nt" else shutil.which("sh")


def msg(i, out):
    return json.dumps({"type": "assistant", "timestamp": f"2026-01-01T10:{i:02d}:00Z",
                       "message": {"id": f"m{i}", "model": "model-x",
                                   "usage": {"input_tokens": 1, "output_tokens": out,
                                             "cache_read_input_tokens": 0,
                                             "cache_creation_input_tokens": 0}}}) + "\n"


@unittest.skipUnless(SH, "no POSIX shell")
class NonAsciiEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name) / "ÜNSAL şık"
        self.home = base / "home ı"
        self.proj = base / "Proje ÜşıAI"
        (self.proj / ".navitok").mkdir(parents=True)
        tdir = self.home / ".claude" / "projects" / "C--Users--NSAL-Proje"
        tdir.mkdir(parents=True)
        self.transcript = tdir / "sess-ü.jsonl"
        self.transcript.write_text(msg(0, 10), encoding="utf-8")
        self.env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.proj), CLAUDE_PLUGIN_ROOT=str(ROOT),
                        HOME=str(self.home), USERPROFILE=str(self.home))
        for k in ("PYTHONUTF8", "PYTHONIOENCODING", "CLAUDE_PLUGIN_DATA"):
            self.env.pop(k, None)
        self.payload = {"session_id": "sess-ü", "cwd": str(self.proj),
                        "transcript_path": str(self.transcript), "model": "model-x"}

    def tearDown(self):
        self.tmp.cleanup()

    def run_bytes(self, args, data):
        r = subprocess.run(args, input=json.dumps(data, ensure_ascii=False).encode("utf-8"),
                           capture_output=True, env=self.env, cwd=str(self.proj), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def hook(self, event, data):
        return self.run_bytes([SH, str(RUN_SH), event], data)

    def statusline(self, pct):
        now = int(time.time())
        return self.run_bytes([sys.executable, str(STATUSLINE)], {
            "session_id": "sess-ü", "cwd": str(self.proj), "transcript_path": str(self.transcript),
            "workspace": {"current_dir": str(self.proj), "project_dir": str(self.proj)},
            "rate_limits": {"five_hour": {"used_percentage": pct, "resets_at": now + 3 * 3600},
                            "seven_day": {"used_percentage": 40, "resets_at": now + 4 * 86400}}})

    def test_session_is_recorded_with_a_usage_pair(self):
        nav = self.proj / ".navitok"
        self.assertEqual(self.hook("start", dict(self.payload, source="startup")).stdout, b"")
        out = self.statusline(12).stdout
        self.assertIn("navitok".encode("utf-8"), out)
        out.decode("utf-8")  # strict: the statusline line must be valid UTF-8
        snap = json.loads((nav / "usage_snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(snap["rate_limits"]["five_hour"]["used_percentage"], 12)

        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(msg(1, 100))
        self.hook("stop", self.payload)              # late baseline: 12%
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(msg(2, 300))
        self.statusline(15)
        self.hook("stop", self.payload)              # 15%
        self.hook("prompt", dict(self.payload, prompt="devam et, şimdi"))
        self.assertEqual(self.hook("end", dict(self.payload, reason="other")).stdout, b"")

        lines = (nav / "history.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        r = json.loads(lines[0])
        self.assertEqual(r["session_id"], "sess-ü")
        self.assertEqual(r["local_tokens"]["output"], 400)
        [p] = r["parts"]
        self.assertEqual((p["account_session_pct_start"], p["account_session_pct_end"]), (12, 15))
        self.assertEqual(p["local_tokens"]["output"], 300)
        self.assertFalse((nav / "hook-errors.log").exists())


if __name__ == "__main__":
    unittest.main()
