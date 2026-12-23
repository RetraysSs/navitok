"""Tests for scripts/hook_session.py (synthetic transcripts and caches only)."""

import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _isolate  # noqa: E402,F401  (NAVITOK_HOME in a temp folder)
import hook_session as hs  # noqa: E402
import external  # noqa: E402
import ledger  # noqa: E402

T0 = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)


def msg(i, out, model="model-x"):
    return json.dumps({"type": "assistant", "timestamp": f"2026-01-01T10:{i:02d}:00Z",
                       "message": {"id": f"m{i}", "model": model,
                                   "usage": {"input_tokens": 1, "output_tokens": out,
                                             "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}})


class HookSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.nav = self.root / ".navitok"
        self.nav.mkdir()
        self.transcript = self.root / "t.jsonl"
        self.transcript.write_text(msg(0, 10) + "\n", encoding="utf-8")
        self.cache = self.root / "claude.json"
        self.payload = {"session_id": "s1", "cwd": str(self.root), "transcript_path": str(self.transcript),
                        "effort": {"level": "high"}}

    def tearDown(self):
        self.tmp.cleanup()

    def set_cache(self, five, week, at, resets=None):
        five_hour = {"utilization": five}
        if resets is not None:
            five_hour["resets_at"] = resets.isoformat()
        self.cache.write_text(json.dumps({"cachedUsageUtilization": {
            "fetchedAtMs": int(at.timestamp() * 1000),
            "utilization": {"five_hour": five_hour, "seven_day": {"utilization": week}}}}),
            encoding="utf-8")

    def history(self):
        return ledger.read_all(self.nav / "history.jsonl")

    def work(self, i, out, at, payload=None, cache_path=None):
        """One response: a transcript message, then the Stop hook."""
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(msg(i, out) + "\n")
        hs.on_stop(payload or self.payload, self.nav, now=at, cache_path=cache_path or self.cache)

    def test_full_session_records_deltas(self):
        self.set_cache(20, 40, T0)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(msg(1, 100) + "\n" + msg(2, 50, model="model-y") + "\n")
        self.set_cache(26, 41, T0 + timedelta(minutes=30))
        hs.on_stop(self.payload, self.nav, now=T0 + timedelta(minutes=30), cache_path=self.cache)
        hs.on_end(dict(self.payload, reason="prompt_input_exit"), self.nav,
                  now=T0 + timedelta(minutes=31), cache_path=self.cache)
        [r] = self.history()
        self.assertEqual(ledger.validate(r), [])
        self.assertEqual((r["account_session_pct_start"], r["account_session_pct_end"]), (20, 26))
        self.assertEqual((r["account_weekly_pct_start"], r["account_weekly_pct_end"]), (40, 41))
        self.assertEqual(r["local_tokens"]["output"], 150)  # the message before start is excluded
        self.assertEqual(r["local_tokens_by_model"], {"model-x": 101, "model-y": 51})
        self.assertEqual(r["effort"], "high")
        self.assertEqual(r["source"], "cache")
        self.assertTrue(r["ended_cleanly"])
        self.assertIn("prompt_input_exit", r["notes"])
        self.assertFalse(any((self.nav / "sessions").glob("*.json")))

    def test_navitok_created_mid_session_counts_from_first_message(self):
        # 1.0.2: no SessionStart snapshot (.navitok/ did not exist yet). The first
        # Stop must not become the start, or the session records 0 local tokens.
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(msg(1, 100) + "\n")
        self.set_cache(30, 50, T0 + timedelta(minutes=5))
        hs.on_stop(self.payload, self.nav, now=T0 + timedelta(minutes=5), cache_path=self.cache)
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(msg(2, 50) + "\n")
        hs.on_stop(self.payload, self.nav, now=T0 + timedelta(minutes=6), cache_path=self.cache)
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=7), cache_path=self.cache)
        [r] = self.history()
        self.assertEqual(ledger.validate(r), [])
        self.assertEqual(r["local_tokens"]["output"], 160)  # all three messages
        self.assertEqual(r["ts_start"], "2026-01-01T10:00:00Z")  # the transcript's first message
        self.assertIsNone(r["account_session_pct_start"])  # unknown, not faked
        self.assertEqual(r["account_session_pct_end"], 30)
        self.assertIn("start: no account reading", r["notes"])

    def test_resume_keeps_original_start(self):
        self.set_cache(10, 10, T0)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.work(1, 5, T0 + timedelta(minutes=1))
        self.set_cache(50, 50, T0 + timedelta(hours=1))
        hs.on_start(self.payload, self.nav, now=T0 + timedelta(hours=1), cache_path=self.cache)
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(hours=1), cache_path=self.cache)
        [r] = self.history()
        self.assertEqual(r["account_session_pct_start"], 10)

    def test_orphaned_session_is_flushed_unclean(self):
        self.set_cache(10, 10, T0)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.work(1, 5, T0 + timedelta(minutes=1))
        hs.on_start(dict(self.payload, session_id="s2"), self.nav, now=T0, cache_path=self.cache)
        [r] = self.history()
        self.assertEqual(r["session_id"], "s1")
        self.assertFalse(r["ended_cleanly"])
        self.assertTrue((self.nav / "sessions" / "s2.json").exists())

    def test_stale_and_missing_readings_are_noted(self):
        self.set_cache(10, 10, T0 - timedelta(hours=2))
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.work(1, 5, T0, cache_path=self.root / "missing.json")
        hs.on_end(self.payload, self.nav, now=T0, cache_path=self.root / "missing.json")
        [r] = self.history()
        self.assertIn("start: account reading from cache older than 15 min (age 7200s)", r["notes"])
        self.assertIsNone(r["account_session_pct_start"])  # 1.0.3: not a start value
        self.assertIn("end: no account reading", r["notes"])
        self.assertIsNone(r["account_session_pct_end"])  # not faked from the start reading
        self.assertEqual(r["ts_end"], "2026-01-01T10:00:00Z")

    # ---- 1.0.3: late baseline, window resets, empty records ----

    def test_expired_start_reading_is_dropped_and_late_baseline_measures(self):
        # SessionStart sees the previous session's snapshot: 56%, from a window
        # that reset hours ago. It must not become the start value.
        self.set_cache(56, 21, T0 - timedelta(hours=14), resets=T0 - timedelta(hours=10))
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        win = T0 + timedelta(hours=5)
        self.set_cache(3, 24, T0 + timedelta(minutes=5), resets=win)
        self.work(1, 100, T0 + timedelta(minutes=5))       # first fresh reading: the baseline
        self.set_cache(10, 25, T0 + timedelta(minutes=60), resets=win)
        self.work(2, 40, T0 + timedelta(minutes=60))
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=61), cache_path=self.cache)
        [r] = self.history()
        self.assertEqual(ledger.validate(r), [])
        self.assertIsNone(r["account_session_pct_start"])
        self.assertIn("start: account reading from an expired window", r["notes"])
        self.assertIn("late baseline", r["notes"])
        [p] = r["parts"]
        self.assertEqual((p["account_session_pct_start"], p["account_session_pct_end"]), (3, 10))
        self.assertEqual(p["local_tokens"]["output"], 40)   # tokens after the baseline only
        self.assertEqual(r["local_tokens"]["output"], 140)  # the whole session is still recorded
        d, w = external.usage_pair(r)
        self.assertEqual(d, 7)
        self.assertAlmostEqual(w, external.weighted_tokens({"local_tokens": p["local_tokens"]}))

    def test_mid_session_reset_is_measured_as_parts(self):
        # Like 56 -> 3 in one session: the 5-hour window resets in the middle.
        win1, win2 = T0 + timedelta(hours=1), T0 + timedelta(hours=6)
        self.set_cache(56, 21, T0, resets=win1)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.set_cache(60, 22, T0 + timedelta(minutes=10), resets=win1)
        self.work(1, 100, T0 + timedelta(minutes=10))
        self.set_cache(70, 23, T0 + timedelta(minutes=50), resets=win1)
        self.work(2, 200, T0 + timedelta(minutes=50))
        self.set_cache(2, 23, T0 + timedelta(minutes=70), resets=win2)
        self.work(3, 50, T0 + timedelta(minutes=70))        # first reading after the reset
        self.set_cache(8, 24, T0 + timedelta(minutes=90), resets=win2)
        self.work(4, 60, T0 + timedelta(minutes=90))
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=91), cache_path=self.cache)
        [r] = self.history()
        self.assertEqual(ledger.validate(r), [])
        self.assertIn("window reset: 2 parts", r["notes"])
        a, b = r["parts"]
        self.assertEqual((a["account_session_pct_start"], a["account_session_pct_end"]), (56, 70))
        self.assertEqual((b["account_session_pct_start"], b["account_session_pct_end"]), (2, 8))
        self.assertEqual(a["local_tokens"]["output"], 300)
        self.assertEqual(b["local_tokens"]["output"], 60)
        self.assertEqual(external.account_delta(r), 20)     # not discarded as 56 -> 8
        self.assertEqual(external.account_delta(r, "weekly"), 3)
        self.assertEqual(external.usage_pair(r)[0], 20)

    # ---- 1.0.5: the previous window's last reading ----

    def write_prev(self, pct, at, resets, output, sid="s1"):
        (self.nav / "usage_snapshot_prev.json").write_text(json.dumps({
            "schema": 1, "captured_at": int(at.timestamp()), "session_id": sid,
            "rate_limits": {"five_hour": {"used_percentage": pct, "resets_at": int(resets.timestamp())},
                            "seven_day": {"used_percentage": 41}},
            "tokens": {"input": 4, "output": output, "cache_read": 0, "cache_write": 0},
            "by_model": {"model-x": output + 4}}), encoding="utf-8")

    def test_reset_after_the_last_stop_uses_the_previous_window_reading(self):
        # v1.0.4: work ends at 36 -> 45, the window resets, the end is read after it.
        win1, win2 = T0 + timedelta(minutes=50), T0 + timedelta(hours=6)
        self.set_cache(36, 40, T0, resets=win1)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.set_cache(40, 40, T0 + timedelta(minutes=10), resets=win1)
        self.work(1, 100, T0 + timedelta(minutes=10))
        self.set_cache(45, 41, T0 + timedelta(minutes=20), resets=win1)
        self.work(2, 200, T0 + timedelta(minutes=20))
        self.write_prev(47, T0 + timedelta(minutes=25), win1, 330)   # statusline's last old-window value
        self.set_cache(2, 41, T0 + timedelta(minutes=70), resets=win2)
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=70), cache_path=self.cache)
        [r] = self.history()
        self.assertEqual(ledger.validate(r), [])
        self.assertEqual(r["account_session_pct_end"], 47)
        self.assertEqual(external.account_delta(r), 11)
        self.assertIn("last reading before the window reset", r["notes"])
        self.assertNotIn("stale", r["notes"])

    def test_reset_mid_session_closes_the_old_segment_at_the_previous_reading(self):
        win1, win2 = T0 + timedelta(minutes=50), T0 + timedelta(hours=6)
        self.set_cache(36, 40, T0, resets=win1)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.set_cache(45, 41, T0 + timedelta(minutes=20), resets=win1)
        self.work(1, 300, T0 + timedelta(minutes=20))
        self.write_prev(47, T0 + timedelta(minutes=25), win1, 330)
        self.set_cache(2, 41, T0 + timedelta(minutes=55), resets=win2)
        self.work(2, 50, T0 + timedelta(minutes=55))
        self.set_cache(6, 42, T0 + timedelta(minutes=58), resets=win2)
        self.work(3, 60, T0 + timedelta(minutes=58))
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=59), cache_path=self.cache)
        [r] = self.history()
        a, b = r["parts"]
        self.assertEqual((a["account_session_pct_start"], a["account_session_pct_end"]), (36, 47))
        self.assertEqual(a["local_tokens"]["output"], 320)   # 330 at the reading minus 10 at the start
        self.assertEqual((b["account_session_pct_start"], b["account_session_pct_end"]), (2, 6))
        self.assertEqual(external.account_delta(r), 15)

    def test_previous_reading_of_another_session_is_ignored(self):
        win1, win2 = T0 + timedelta(minutes=50), T0 + timedelta(hours=6)
        self.set_cache(36, 40, T0, resets=win1)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.set_cache(45, 41, T0 + timedelta(minutes=20), resets=win1)
        self.work(1, 300, T0 + timedelta(minutes=20))
        self.write_prev(60, T0 + timedelta(minutes=25), win1, 9999, sid="other")
        self.set_cache(2, 41, T0 + timedelta(minutes=70), resets=win2)
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=70), cache_path=self.cache)
        [r] = self.history()
        self.assertEqual(r["account_session_pct_end"], 45)   # the last Stop's reading, not 60
        self.assertEqual(external.account_delta(r), 9)

    def test_same_window_start_needs_no_parts(self):
        win = T0 + timedelta(hours=3)
        self.set_cache(20, 40, T0, resets=win)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.set_cache(26, 41, T0 + timedelta(minutes=30), resets=win)
        self.work(1, 100, T0 + timedelta(minutes=30))
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=31), cache_path=self.cache)
        [r] = self.history()
        self.assertNotIn("parts", r)
        self.assertEqual(external.usage_pair(r)[0], 6)

    def test_start_reading_older_than_15_min_waits_for_a_fresh_one(self):
        # Decision 1: same window, but 20 min old (claude.ai may have run since).
        win = T0 + timedelta(hours=3)
        self.set_cache(20, 40, T0 - timedelta(minutes=20), resets=win)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.set_cache(24, 40, T0 + timedelta(minutes=5), resets=win)
        self.work(1, 100, T0 + timedelta(minutes=5))
        self.set_cache(27, 41, T0 + timedelta(minutes=30), resets=win)
        self.work(2, 50, T0 + timedelta(minutes=30))
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=31), cache_path=self.cache)
        [r] = self.history()
        self.assertIsNone(r["account_session_pct_start"])
        self.assertIn("older than 15 min", r["notes"])
        self.assertEqual(external.usage_pair(r)[0], 3)     # 24 -> 27, not 20 -> 27

    def test_start_reading_within_15_min_is_the_baseline(self):
        win = T0 + timedelta(hours=3)
        self.set_cache(20, 40, T0 - timedelta(minutes=14), resets=win)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.set_cache(27, 41, T0 + timedelta(minutes=30), resets=win)
        self.work(1, 100, T0 + timedelta(minutes=30))
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=31), cache_path=self.cache)
        [r] = self.history()
        self.assertEqual(r["account_session_pct_start"], 20)
        self.assertNotIn("parts", r)
        self.assertEqual(external.usage_pair(r)[0], 7)

    def test_empty_session_with_account_rise_is_an_external_observation(self):
        # Decision 2: a resume with no local work while the account % rose.
        win = T0 + timedelta(hours=3)
        self.set_cache(10, 30, T0, resets=win)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.set_cache(14, 31, T0 + timedelta(minutes=9), resets=win)
        hs.on_stop(self.payload, self.nav, now=T0 + timedelta(minutes=9), cache_path=self.cache)  # no new message
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=10), cache_path=self.cache)
        [r] = self.history()
        self.assertEqual(ledger.validate(r), [])
        self.assertEqual(r["kind"], "external")
        self.assertEqual(r["external_pct"], 4)
        self.assertIn("external-usage observation", r["notes"])
        self.assertEqual(external.usage_pair(r), (4, None))    # never a token-rate sample
        self.assertEqual(external.session_external(r, 0.001), (4, True))

    def test_resume_without_work_writes_no_duplicate(self):
        self.set_cache(10, 10, T0)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.work(1, 5, T0 + timedelta(minutes=1))
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=2), cache_path=self.cache)
        # `claude --resume` of the same session, closed straight away
        hs.on_start(self.payload, self.nav, now=T0 + timedelta(hours=2), cache_path=self.cache)
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(hours=2), cache_path=self.cache)
        # ... and once more, but this time left without a SessionEnd and flushed
        hs.on_start(self.payload, self.nav, now=T0 + timedelta(hours=3), cache_path=self.cache)
        hs.on_start(dict(self.payload, session_id="s2"), self.nav, now=T0 + timedelta(hours=4),
                    cache_path=self.cache)
        self.assertEqual(len(self.history()), 1)

    def test_resume_with_work_counts_only_the_new_work(self):
        self.set_cache(10, 10, T0)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.work(1, 5, T0 + timedelta(minutes=1))
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=2), cache_path=self.cache)
        hs.on_start(self.payload, self.nav, now=T0 + timedelta(hours=2), cache_path=self.cache)
        self.work(2, 70, T0 + timedelta(hours=2, minutes=1))
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(hours=2, minutes=2), cache_path=self.cache)
        first, second = self.history()
        self.assertEqual(second["local_tokens"]["output"], 70)

    def test_replan_keeps_history_and_counts_tasks_done_after_it(self):
        def write_plan(tasks):
            (self.nav / "plan.json").write_text(json.dumps({"releases": [
                {"id": "R1", "tasks": [dict(t, est_pct=[1, 2]) for t in tasks]}]}), encoding="utf-8")
        write_plan([{"id": "a", "status": "todo"}])
        self.set_cache(10, 10, T0)
        hs.on_start(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.work(1, 5, T0 + timedelta(minutes=1))
        hs.on_end(self.payload, self.nav, now=T0 + timedelta(minutes=2), cache_path=self.cache)
        before = (self.nav / "history.jsonl").read_bytes()
        # /navitok:plan re-price mid-session 2: plan.json rewritten with a new task
        hs.on_start(dict(self.payload, session_id="s2"), self.nav, now=T0 + timedelta(hours=1),
                    cache_path=self.cache)
        write_plan([{"id": "a", "status": "done"}, {"id": "b", "status": "done"}])
        self.work(2, 5, T0 + timedelta(hours=1, minutes=1), payload=dict(self.payload, session_id="s2"))
        hs.on_end(dict(self.payload, session_id="s2"), self.nav, now=T0 + timedelta(hours=1, minutes=2),
                  cache_path=self.cache)
        self.assertTrue((self.nav / "history.jsonl").read_bytes().startswith(before))
        first, second = self.history()
        self.assertEqual(sorted(t["id"] for t in second["tasks"]), ["a", "b"])

    def test_end_without_start_does_nothing(self):
        hs.on_end(self.payload, self.nav, now=T0, cache_path=self.cache)
        self.assertEqual(self.history(), [])

    def test_main_is_silent_and_skips_projects_without_navitok(self):
        other = self.root / "other"
        other.mkdir()
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(dict(self.payload, cwd=str(other))))), \
                mock.patch("sys.stdout", out):
            self.assertEqual(hs.main(["start"]), 0)
        self.assertEqual(out.getvalue(), "")
        self.assertFalse((other / ".navitok").exists())

    def test_main_never_raises(self):
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("{not json")), mock.patch("sys.stdout", out):
            self.assertEqual(hs.main(["start"]), 0)
        with mock.patch("sys.stdin", io.StringIO("{}")), mock.patch("sys.stdout", out):
            self.assertEqual(hs.main(["bogus"]), 0)
        self.assertEqual(out.getvalue(), "")

    def test_main_decodes_utf8_stdin_with_non_ascii_path(self):
        # Regression: on Windows sys.stdin uses the ANSI code page (e.g. cp1254),
        # which garbled a "C:\Users\ÜNSAL\..." cwd so .navitok/ was never found.
        project = self.root / "ÜNSAL-şçğ"
        (project / ".navitok").mkdir(parents=True)
        raw = json.dumps({"session_id": "u1", "cwd": str(project)}, ensure_ascii=False).encode("utf-8")
        fake_stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="cp1254")
        with mock.patch("sys.stdin", fake_stdin), mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(hs.main(["start"]), 0)
        self.assertTrue((project / ".navitok" / "sessions" / "u1.json").exists())

    def test_hooks_json_wiring(self):
        path = Path(hs.__file__).resolve().parent.parent / "hooks" / "hooks.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for event, arg in (("SessionStart", "start"), ("Stop", "stop"), ("StopFailure", "stop"),
                           ("SessionEnd", "end")):
            cmd = data["hooks"][event][0]["hooks"][0]["command"]
            self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/run.sh", cmd)
            self.assertTrue(cmd.endswith(" " + arg))


if __name__ == "__main__":
    unittest.main()
