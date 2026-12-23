"""Tests for scripts/hookio.py (1.0.7): hooks keep working on damaged JSON, and
each error log line names the hook, plugin version, project and file.

The paths contain backslashes and non-ASCII letters on every OS: on Windows
they are folders, elsewhere one folder whose name has backslashes in it."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import _isolate  # noqa: E402,F401  (NAVITOK_HOME in a temp folder)
import errlog  # noqa: E402
import hook_session as hs  # noqa: E402
import hookio  # noqa: E402
import ledger  # noqa: E402
import posix_shell  # noqa: E402

VERSION = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
WIN = "C:\\Users\\ÜNSAL\\Desktop\\navitok\\temp"  # \U, \D invalid; \n, \t valid escapes


def by_hand(**fields):
    """JSON the wrong way: values pasted in unescaped, as in the report."""
    return ("{" + ",".join(f'"{k}":"{v}"' for k, v in fields.items()) + "}").encode("utf-8")


def msg(i, out):
    return json.dumps({"type": "assistant", "timestamp": f"2026-01-01T10:{i:02d}:00Z",
                       "message": {"id": f"m{i}", "model": "model-x",
                                   "usage": {"input_tokens": 1, "output_tokens": out,
                                             "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}}) + "\n"


def stdin(raw):
    return io.TextIOWrapper(io.BytesIO(raw), encoding="cp1254")


class Payload(unittest.TestCase):
    def setUp(self):
        _isolate.reset()

    def test_valid_windows_path_is_not_touched_or_logged(self):
        for ascii_only in (True, False):
            raw = json.dumps({"session_id": "x", "cwd": WIN, "note": 'a\n"b"'},
                             ensure_ascii=ascii_only).encode("utf-8")
            self.assertEqual(hookio.read_payload("stop", stdin(raw)),
                             {"session_id": "x", "cwd": WIN, "note": 'a\n"b"'})
        self.assertEqual(errlog.entries(), [])

    def test_unescaped_windows_path_is_recovered_and_logged(self):
        raw = by_hand(session_id="x", cwd=WIN)
        with self.assertRaisesRegex(ValueError, r"line 1 column 28 \(char 27\)"):  # the reported error
            json.loads(raw)
        self.assertEqual(hookio.read_payload("stop", stdin(raw)), {"session_id": "x", "cwd": WIN})
        [line] = errlog.entries()
        self.assertIn(f" [stop] v{VERSION} C:/Users/ÜNSAL/Desktop/navitok/temp (stdin): JSONDecodeError: ", line)
        self.assertTrue(line.endswith("(recovered)"), line)

    def test_unreadable_payload_falls_back_to_the_project_dir(self):
        for raw in (b"{not json", b"[1]", b"\xff\xfe"):
            _isolate.reset()
            with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": WIN}):
                self.assertEqual(hookio.read_payload("prompt", stdin(raw)), {"cwd": WIN})
            [line] = errlog.entries()
            self.assertIn(f"[prompt] v{VERSION} C:/Users/ÜNSAL/Desktop/navitok/temp (stdin): ", line)

    def test_empty_stdin_is_not_an_error(self):
        self.assertEqual(hookio.read_payload("stop", stdin(b"")), {})
        self.assertEqual(errlog.entries(), [])


class Recorder(unittest.TestCase):
    """The recorder in a project below `...\\Users\\ÜNSAL\\navitok`."""

    def setUp(self):
        _isolate.reset()
        self._tmp = tempfile.TemporaryDirectory()
        self.cwd = self._tmp.name + "\\Users\\ÜNSAL\\navitok"
        self.nav = Path(self.cwd) / ".navitok"
        self.nav.mkdir(parents=True)
        self.transcript = self._tmp.name + "\\Users\\ÜNSAL\\navitok\\s1.jsonl"
        Path(self.transcript).write_text(msg(0, 10), encoding="utf-8")
        self.payload = {"session_id": "s1", "cwd": self.cwd, "transcript_path": self.transcript}
        self.state = self.nav / "sessions" / "s1.json"

    def tearDown(self):
        self._tmp.cleanup()

    def hook(self, name, raw=None, **extra):
        raw = json.dumps(dict(self.payload, **extra), ensure_ascii=False).encode("utf-8") if raw is None else raw
        with mock.patch("sys.stdin", stdin(raw)), \
                mock.patch.object(hs.usage_read, "read_usage_cache", return_value=None):
            self.assertEqual(hs.main([name]), 0)

    def work(self, i, out):
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(msg(i, out))

    def test_stop_with_unescaped_paths_still_records(self):
        self.hook("start")
        self.work(1, 100)
        self.hook("stop", by_hand(**self.payload))
        self.hook("end")
        [rec] = ledger.read_all(self.nav / "history.jsonl")
        self.assertEqual(rec["local_tokens"]["output"], 100)
        self.assertEqual(len(errlog.entries()), 1)

    def test_payload_without_session_id_writes_no_state(self):
        self.hook("stop", b"{not json")
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.cwd}):
            self.hook("stop", b"{not json")
        self.assertFalse((self.nav / "sessions").exists())
        self.assertEqual(len(errlog.entries()), 2)

    def test_damaged_state_at_end_keeps_the_record(self):
        self.hook("start")
        self.work(1, 100)
        self.hook("stop")
        self.state.write_bytes(by_hand(session_id="s1", transcript_path=self.transcript))
        self.hook("end")
        [rec] = ledger.read_all(self.nav / "history.jsonl")
        self.assertEqual(ledger.validate(rec), [])
        self.assertEqual((rec["session_id"], rec["local_tokens"]["output"]), ("s1", 110))
        self.assertIsNone(rec["account_session_pct_start"])  # unknown, not faked
        self.assertIn("state file was damaged", rec["notes"])
        [line] = errlog.entries()
        self.assertIn(f"[end] v{VERSION} {self.cwd.replace(chr(92), '/')} (.navitok/sessions/s1.json): ", line)

    def test_damaged_state_of_another_session_is_set_aside(self):
        self.hook("start")
        self.state.write_text('{"cwd":"C:\\Users"}', encoding="utf-8")
        for _ in range(2):  # logged once, not at every start
            self.hook("start", session_id="s2")
        self.assertFalse(self.state.exists())
        self.assertTrue(self.state.with_name("s1.json.bad").exists())
        self.assertEqual(len(errlog.entries()), 1)
        self.assertIn("(.navitok/sessions/s1.json): ", errlog.entries()[0])

    def test_damaged_state_of_a_resumed_session_keeps_its_earlier_work(self):
        self.hook("start")
        self.work(1, 100)
        self.state.write_text("{", encoding="utf-8")
        self.hook("start", source="resume")
        self.work(2, 50)
        self.hook("stop")
        self.hook("end")
        [rec] = ledger.read_all(self.nav / "history.jsonl")
        self.assertEqual(rec["local_tokens"]["output"], 160)

    def test_damaged_snapshot_is_logged_once_and_the_stop_recorded(self):
        (self.nav / "usage_snapshot.json").write_text('{"transcript_path":"C:\\Users"}', encoding="utf-8")
        self.hook("start")
        self.work(1, 100)
        self.hook("stop")
        self.hook("stop")
        self.assertIsNone(json.loads(self.state.read_text(encoding="utf-8"))["last"]["account"])
        lines = errlog.entries()
        self.assertEqual([ln.split()[1] for ln in lines], ["[start]", "[stop]"])
        self.assertIn("(.navitok/usage_snapshot.json): JSONDecodeError", lines[-1])

    def test_files_read_outside_a_hook_are_not_logged(self):
        bad = self.nav / "calibration.json"
        bad.write_text("{", encoding="utf-8")
        with mock.patch.object(hookio, "_context", None):
            self.assertIsNone(hookio.load_json(bad))
        self.assertEqual(errlog.entries(), [])

    @unittest.skipUnless(posix_shell.find_shell(), "needs sh")
    def test_run_sh_end_to_end(self):
        def run(arg, raw):
            r = subprocess.run([posix_shell.find_shell(), str(ROOT / "hooks" / "run.sh"), arg], input=raw,
                               capture_output=True, timeout=60)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
        good = json.dumps(self.payload, ensure_ascii=False).encode("utf-8")
        run("start", good)
        self.work(1, 100)
        run("stop", json.dumps(dict(self.payload, hook_event_name="StopFailure", error="rate_limit")).encode("utf-8"))
        self.assertEqual(errlog.entries(), [])
        self.work(2, 50)
        run("stop", by_hand(**self.payload))
        run("end", good)
        [rec] = ledger.read_all(self.nav / "history.jsonl")
        self.assertEqual(rec["local_tokens"]["output"], 150)
        [line] = errlog.entries()
        self.assertIn(f"[stop] v{VERSION} {self.cwd.replace(chr(92), '/')} (stdin): ", line)


class NoHandBuiltJson(unittest.TestCase):
    def test_run_sh_only_forwards_the_payload(self):
        text = (ROOT / "hooks" / "run.sh").read_text(encoding="utf-8")
        self.assertNotIn('{"', text)
        self.assertNotIn('{\\"', text)
        for line in text.splitlines():
            if "printf" in line and not line.lstrip().startswith("#"):
                self.assertIn("printf '%s' \"$payload\" |", line)


if __name__ == "__main__":
    unittest.main()
