"""Tests for scripts/errlog.py and its callers (1.0.4: one hook error log, a
warning in status and the statusline, recording health in the doctor)."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import _isolate  # noqa: E402,F401  (NAVITOK_HOME in a temp folder)
import calibrate  # noqa: E402
import doctor  # noqa: E402
import errlog  # noqa: E402
import ledger  # noqa: E402
import statusline as sl  # noqa: E402

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


class Log(unittest.TestCase):
    def setUp(self):
        _isolate.reset()
        self.home = Path(os.environ["NAVITOK_HOME"])

    def test_record_one_line_with_project(self):
        project = "C:\\work\\prój Ü"
        errlog.record("prompt", ValueError("bad\nplan  file"), project, now=NOW)
        errlog.record("stop", ValueError("x"), project, now=NOW, file=project + "\\.navitok\\plan.json")
        errlog.record("stop", OSError(13, "denied", "D:\\other\\Ü.json"), project, now=NOW)
        with unittest.mock.patch.object(errlog, "__file__", str(self.home / "scripts" / "errlog.py")):
            errlog.record("end", ValueError("y"), project, now=NOW)  # no plugin.json there
        head = f"v{errlog.version()} C:/work/prój Ü"
        self.assertEqual([ln[21:] for ln in errlog.entries()], [
            f"[prompt] {head}: ValueError: bad plan file",
            f"[stop] {head} (.navitok/plan.json): ValueError: x",
            f"[stop] {head} (D:/other/Ü.json): PermissionError: [Errno 13] denied: 'D:\\\\other\\\\Ü.json'",
            "[end] v? C:/work/prój Ü: ValueError: y"])
        self.assertEqual(errlog.entries()[0][:21], "2026-12-01T12:00:00Z ")

    def test_never_raises(self):
        blocker = self.home / "file"
        blocker.write_text("x", encoding="utf-8")
        errlog.record("x", RuntimeError("y"), home=blocker / "sub")  # parent is a file
        self.assertEqual(errlog.unseen(home=blocker / "sub"), [])
        errlog.mark_seen(home=blocker / "sub")

    def test_unseen_until_marked(self):
        self.assertEqual(errlog.warning(), "")
        errlog.record("start", KeyError("a"), now=NOW)
        errlog.record("stop", KeyError("b"), now=NOW + timedelta(seconds=5))
        self.assertEqual(errlog.warning(), "⚠ 2 hook errors: /navitok:setup check")
        errlog.mark_seen()
        self.assertEqual(errlog.unseen(), [])
        later = datetime.now(timezone.utc) + timedelta(minutes=1)
        errlog.record("end", KeyError("c"), now=later)
        os.utime(errlog.log_path(), None)
        marker = self.home / errlog.SEEN_NAME
        st = marker.stat()
        os.utime(marker, (st.st_atime - 60, st.st_mtime - 60))  # the log is newer
        self.assertEqual(len(errlog.unseen()), 1)
        self.assertEqual(errlog.warning(), "⚠ 1 hook error: /navitok:setup check")

    def test_trimmed_when_large(self):
        big = "x" * 2000
        for i in range(200):
            errlog.record("trim", RuntimeError(big), now=NOW + timedelta(seconds=i))
        self.assertLessEqual(len(errlog.entries()), errlog.KEEP_LINES)
        self.assertLess(errlog.log_path().stat().st_size, errlog.MAX_BYTES + 4096)


class Hooks(unittest.TestCase):
    """Every hook entry point logs to ~/.navitok/errors.log and still exits 0."""

    def setUp(self):
        _isolate.reset()

    def run_hook(self, script, *args, stdin=b"{not json"):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / script), *args],
                           input=stdin, capture_output=True, timeout=30, cwd=os.environ["NAVITOK_HOME"])
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_each_hook_logs(self):
        self.run_hook("hook_session.py", "start")
        self.run_hook("schedule.py", "hook")
        self.run_hook("calibrate.py", "hook")
        self.run_hook("handoff.py", "hook")
        sources = {ln.split()[1] for ln in errlog.entries()}
        self.assertEqual(sources, {"[start]", "[prompt]", "[calibrate]", "[handoff]"})

    def test_trim_logs(self):
        import trim_output
        with unittest.mock.patch.object(trim_output, "handle", side_effect=RuntimeError("boom")):
            self.assertEqual(trim_output.hook_main(stdin=json.dumps({"cwd": "C:\\Ü"}).encode("utf-8")), 0)
        self.assertIn(f"[trim] v{errlog.version()} C:/Ü: RuntimeError: boom", errlog.entries()[-1])


class Visible(unittest.TestCase):
    def setUp(self):
        _isolate.reset()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "Proje Ü"
        self.nav = self.root / ".navitok"
        self.nav.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_statusline_and_status_warn_then_clear(self):
        errlog.record("prompt", ValueError("x"))
        line = sl.render(json.dumps({"cwd": str(self.root)}).encode("utf-8"), now=NOW)
        self.assertTrue(line.endswith(" · ⚠ 1 hook error: /navitok:setup check"), line)
        self.assertIn("⚠ 1 hook error", calibrate.status_text(self.root))
        with unittest.mock.patch("sys.stdout", io.StringIO()):
            doctor.main(["check", "--project-dir", str(self.root)])
        self.assertEqual(sl.render(json.dumps({"cwd": str(self.root)}).encode("utf-8"), now=NOW),
                         "navitok: no schedule yet")
        self.assertNotIn("hook error", calibrate.status_text(self.root))

    def test_recording_health(self):
        home = Path(self._tmp.name) / "home Ü"
        row = doctor.check_recording(self.root, home, now=NOW)
        self.assertFalse(row["ok"])
        self.assertIn("no session recorded yet", row["detail"])
        self.assertIn("non-ASCII", row["detail"])
        base = dict(ts_start="2026-12-01T09:00:00Z", source="manual", model="m", plan="pro")
        recs = [ledger.new_record(ts_end="2026-12-01T10:00:00Z", **base,
                                  local_tokens={"input": 1, "output": 2, "cache_read": 0, "cache_write": 0}),
                ledger.new_record(ts_end="2026-12-01T11:30:00Z", **base)]
        ext = ledger.new_record(ts_end="2026-12-01T11:50:00Z", **base)
        ext["kind"] = "external"
        with open(self.nav / "history.jsonl", "w", encoding="utf-8") as f:
            for r in recs + [ext]:
                f.write(json.dumps(r) + "\n")
        row = doctor.check_recording(self.root, Path(self._tmp.name), now=NOW)
        self.assertTrue(row["ok"], row)
        self.assertIn("last session recorded 30 min ago; 2 sessions, 1 with token data, 1 without",
                      row["detail"])
        self.assertIn("no statusline snapshot", row["detail"])
        self.assertNotIn("non-ASCII", row["detail"])
        errlog.record("stop", OSError("disk"))
        row = doctor.check_recording(self.root, Path(self._tmp.name), now=NOW)
        self.assertFalse(row["ok"])
        self.assertIn("1 new hook error, newest:", row["detail"])
        self.assertIn("[stop]", row["detail"])


class Counters(unittest.TestCase):
    def test_external_records_are_not_sessions(self):
        base = dict(ts_start="2026-12-01T09:00:00Z", source="manual", model="m", plan="pro")
        recs = []
        for i in range(3):
            r = ledger.new_record(ts_end=f"2026-12-01T1{i}:00:00Z", **base,
                                  account_session_pct_start=10, account_session_pct_end=12,
                                  local_tokens={"input": 0, "output": 1000, "cache_read": 0, "cache_write": 0})
            recs.append(r)
        ext = ledger.new_record(ts_end="2026-12-01T13:00:00Z", **base,
                                account_session_pct_start=12, account_session_pct_end=15)
        ext["kind"], ext["external_pct"] = "external", 3
        cal = calibrate.calibrate(recs + [ext], NOW)
        self.assertEqual((cal["n_records"], cal["n_external"], cal["n_usage"], cal["n"]), (3, 1, 3, 0))
        self.assertEqual(calibrate.counters(cal), "task estimates: waiting for the usage model 3/5")
        self.assertEqual([s["ts_end"] for s in cal["sessions"]], [r["ts_end"] for r in recs])

    def test_statusline_counters_until_learned(self):
        with tempfile.TemporaryDirectory() as tmp:
            nav = Path(tmp) / ".navitok"
            nav.mkdir()
            (nav / "schedule.json").write_text(json.dumps({"current_release": None}), encoding="utf-8")
            for n_usage, n, shown in ((0, 0, "cold start · tasks: waiting for usage 0/5"),
                                      (3, 0, "cold start · tasks: waiting for usage 3/5"),
                                      (5, 0, "cold start: usage 5/5 · tasks 0/5"),
                                      (7, 1, "cold start: usage 5/5 · tasks 1/5")):
                (nav / "calibration.json").write_text(
                    json.dumps({"confidence": 0, "n": n, "n_usage": n_usage}), encoding="utf-8")
                self.assertTrue(sl._segment(nav, {}).endswith(shown), (shown, sl._segment(nav, {})))

    def test_stale_reading_wording(self):
        self.assertEqual(calibrate.reading_note({"usage_stale": False}), "")
        note = calibrate.reading_note({"usage_stale": True})
        self.assertIn("over 10 min old", note)
        self.assertNotIn("stale", note)


if __name__ == "__main__":
    unittest.main()
