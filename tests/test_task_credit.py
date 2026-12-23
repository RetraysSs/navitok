"""Which session a finished plan task is credited to (hook_session.py), and why
a record is not used (calibrate.py). Synthetic data only."""

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _isolate  # noqa: E402,F401  (NAVITOK_HOME in a temp folder)
import calibrate  # noqa: E402
import external  # noqa: E402
import hook_session as hs  # noqa: E402
import ledger  # noqa: E402

HOOKS = json.loads((Path(hs.__file__).resolve().parent.parent / "hooks" / "hooks.json")
                   .read_text(encoding="utf-8"))["hooks"]
T0 = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)


def at(minutes):
    return T0 + timedelta(minutes=minutes)


class TaskCreditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.nav = self.root / ".navitok"
        self.nav.mkdir()
        self.no_cache = self.root / "missing.json"
        self.status = {"a": "todo", "b": "todo", "c": "todo"}
        self.count = 0
        self.save_plan()

    # ---- a small simulation: sessions, responses, plan edits ----

    def save_plan(self, **status):
        self.status.update(status)
        (self.nav / "plan.json").write_text(json.dumps({"releases": [{"id": "R1", "tasks": [
            {"id": i, "type": "feature", "size": "S", "status": s, "est_pct": [1, 3]}
            for i, s in self.status.items()]}]}), encoding="utf-8")

    def transcript(self, sid):
        return self.root / f"{sid}.jsonl"

    def payload(self, sid, **extra):
        return dict({"session_id": sid, "cwd": str(self.root),
                     "transcript_path": str(self.transcript(sid))}, **extra)

    def say(self, sid, minute, command=None):
        """One response of 100 output tokens, optionally with a Bash call."""
        self.count += 1
        content = [{"type": "tool_use", "name": "Bash", "input": {"command": command}}] if command else []
        with open(self.transcript(sid), "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "assistant", "timestamp": at(minute).isoformat(), "message": {
                "id": f"m{self.count}", "model": "model-x", "content": content,
                "usage": {"input_tokens": 0, "output_tokens": 100}}}) + "\n")
        os.utime(self.transcript(sid), (at(minute).timestamp(),) * 2)

    def start(self, sid, minute, **extra):
        hs.on_start(self.payload(sid, **extra), self.nav, now=at(minute), cache_path=self.no_cache)

    def stop(self, sid, minute):
        hs.on_stop(self.payload(sid), self.nav, now=at(minute), cache_path=self.no_cache)

    def end(self, sid, minute):
        hs.on_end(self.payload(sid), self.nav, now=at(minute), cache_path=self.no_cache)

    def finish(self, sid, minute, task, named=True):
        self.say(sid, minute, f"python - .navitok/plan.json {task if named else 'loop'} done")
        self.save_plan(**{task: "done"})

    def history(self):
        records = ledger.read_all(self.nav / "history.jsonl")
        for r in records:
            self.assertEqual(ledger.validate(r), [])
        return records

    def credits(self):
        return [(r["session_id"], [t["id"] for t in r["tasks"]]) for r in self.history()]

    # ---- sessions without a SessionEnd ----

    def test_flushed_session_keeps_the_tasks_it_finished(self):
        self.start("s1", 0)
        self.finish("s1", 1, "a")
        self.stop("s1", 2)
        self.start("s2", 60)
        self.assertEqual(self.credits(), [("s1", ["a"])])
        [r] = self.history()
        self.assertFalse(r["ended_cleanly"])
        self.assertEqual((r["release"], r["tasks"][0]["est_pct"]), ("R1", [1, 3]))

    def test_task_finished_after_the_last_stop_is_not_the_flushed_sessions(self):
        self.start("s1", 0)
        self.finish("s1", 1, "a")
        self.stop("s1", 2)
        self.save_plan(b="done")          # someone else, after s1's last response
        self.start("s2", 60)
        self.assertEqual(self.credits(), [("s1", ["a"])])

    def test_reopened_task_is_not_credited(self):
        self.start("s1", 0)
        self.finish("s1", 1, "a")
        self.stop("s1", 2)
        self.save_plan(a="todo")
        self.say("s1", 3)
        self.stop("s1", 3)
        self.start("s2", 60)
        self.assertEqual(self.credits(), [("s1", [])])

    def test_unreadable_plan_at_a_stop_loses_nothing(self):
        self.start("s1", 0)
        self.finish("s1", 1, "a")
        self.stop("s1", 2)
        (self.nav / "plan.json").write_text("{half", encoding="utf-8")
        self.say("s1", 3)
        self.stop("s1", 3)
        self.start("s2", 60)
        self.assertEqual(self.credits(), [("s1", ["a"])])

    # ---- the last response before the 5-hour window closes ----

    def fire(self, event, sid, minute, **extra):
        """Run the handler hooks.json wires to this event; none wired, none run."""
        for group in HOOKS.get(event, []):
            for hook in group["hooks"]:
                handler = hs.HANDLERS[hook["command"].split()[-1]]
                handler(self.payload(sid, hook_event_name=event, **extra), self.nav,
                        now=at(minute), cache_path=self.no_cache)

    def reading(self, minute, session, weekly, resets):
        (self.nav / hs.SNAPSHOT_FILE).write_text(json.dumps({
            "schema": 1, "captured_at": at(minute).timestamp(), "rate_limits": {
                "five_hour": {"used_percentage": session, "resets_at": at(resets).timestamp()},
                "seven_day": {"used_percentage": weekly, "resets_at": at(5000).timestamp()}}}),
            encoding="utf-8")

    def cut_off(self, sid, minute):
        """The API error line Claude Code writes when a limit ends the response."""
        self.count += 1
        with open(self.transcript(sid), "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "assistant", "timestamp": at(minute).isoformat(),
                                "isApiErrorMessage": True, "error": "rate_limit", "message": {
                                    "id": f"m{self.count}", "model": "<synthetic>",
                                    "content": [{"type": "text", "text": "API Error: Rate limit reached"}],
                                    "usage": {"input_tokens": 0, "output_tokens": 0}}}) + "\n")

    def last_response_before_the_reset(self, event, **extra):
        self.reading(200, 80, 40, resets=240)
        self.start("s1", 200)
        self.finish("s1", 210, "a")
        self.reading(215, 85, 41, resets=240)
        self.fire("Stop", "s1", 215)
        self.finish("s1", 230, "b")
        self.reading(235, 99, 43, resets=240)
        if event == "StopFailure":
            self.cut_off("s1", 235)
        self.fire(event, "s1", 235, **extra)
        # The window closes, the terminal is killed (no SessionEnd). Next window:
        self.reading(299, 1, 43, resets=540)
        self.start("s2", 300)
        self.assertEqual(self.credits(), [("s1", ["a", "b"])])
        [r] = self.history()
        self.assertEqual((r["account_session_pct_start"], r["account_session_pct_end"]), (80, 99))
        self.assertEqual(r["local_tokens"]["output"], 200)
        self.assertEqual(r["local_tokens_by_model"], {"model-x": 200})

    def test_task_of_the_last_response_before_the_window_closes(self):
        self.last_response_before_the_reset("Stop")

    def test_task_of_a_response_cut_off_by_a_limit(self):
        self.last_response_before_the_reset("StopFailure", error="rate_limit",
                                            last_assistant_message="API Error: Rate limit reached")

    def test_cut_off_response_continued_after_the_reset_is_recorded_once(self):
        self.reading(200, 80, 40, resets=240)
        self.start("s1", 200)
        self.finish("s1", 230, "a")
        self.reading(235, 99, 43, resets=240)
        self.cut_off("s1", 235)
        self.fire("StopFailure", "s1", 235, error="rate_limit")
        self.reading(245, 1, 43, resets=540)
        self.finish("s1", 250, "b")
        self.reading(251, 4, 44, resets=540)
        self.fire("Stop", "s1", 251)
        self.fire("SessionEnd", "s1", 252)
        self.assertEqual(self.credits(), [("s1", ["a", "b"])])
        self.assertEqual(self.history()[0]["local_tokens"]["output"], 200)

    # ---- a live session flushed by another session's start ----

    def test_live_session_continues_after_a_flush(self):
        self.save_plan(c="done")          # finished before both sessions
        self.start("s1", 0)
        self.finish("s1", 1, "a")
        self.stop("s1", 2)
        self.start("s2", 3)               # flushes s1, which is still open
        self.finish("s1", 4, "b")
        self.stop("s1", 5)
        self.end("s1", 6)
        self.assertEqual(self.credits(), [("s1", ["a"]), ("s1", ["b"])])
        self.assertEqual([r["local_tokens"]["output"] for r in self.history()], [100, 100])

    def test_flushed_dead_session_is_not_written_twice_and_is_cleaned_up(self):
        self.start("s1", 0)
        self.finish("s1", 1, "a")
        self.stop("s1", 2)
        self.start("s2", 60)
        self.end("s2", 61)
        self.start("s3", 120)
        self.assertEqual(self.credits(), [("s1", ["a"])])
        self.start("s4", 60 * 24 * 8)
        self.assertFalse((self.nav / "sessions" / "s1.json").exists())

    def test_resume_of_a_flushed_session_starts_fresh(self):
        self.start("s1", 0)
        self.finish("s1", 1, "a")
        self.stop("s1", 2)
        self.start("s2", 60)
        self.finish("s2", 61, "b")
        self.stop("s2", 62)
        self.end("s2", 63)
        self.start("s1", 120, source="resume")
        self.finish("s1", 121, "c")
        self.stop("s1", 122)
        self.end("s1", 123)
        self.assertEqual(self.credits(), [("s1", ["a"]), ("s2", ["b"]), ("s1", ["c"])])

    # ---- parallel sessions ----

    def two_live(self):
        self.start("s1", 0)
        self.start("s2", 1)
        self.say("s1", 2)
        self.stop("s1", 2)

    def test_task_claimed_by_another_live_session(self):
        self.two_live()
        self.finish("s2", 3, "a")
        self.stop("s2", 4)
        self.say("s1", 5)
        self.stop("s1", 5)
        self.end("s1", 6)
        self.end("s2", 7)
        self.assertEqual(self.credits(), [("s1", []), ("s2", ["a"])])

    def test_task_recorded_by_a_session_that_already_ended(self):
        self.two_live()
        self.finish("s2", 3, "a")
        self.stop("s2", 4)
        self.end("s2", 4)
        self.say("s1", 5)
        self.stop("s1", 5)
        self.end("s1", 6)
        self.assertEqual(self.credits(), [("s2", ["a"]), ("s1", [])])

    def test_task_of_a_session_still_in_the_middle_of_its_turn(self):
        self.two_live()
        self.finish("s2", 3, "a", named=False)   # s2 has not stopped yet
        self.say("s1", 4)
        self.stop("s1", 4)
        self.stop("s2", 5)
        self.end("s1", 6)
        self.end("s2", 7)
        self.assertEqual(self.credits(), [("s1", []), ("s2", ["a"])])

    def test_both_edit_the_plan_the_named_task_decides(self):
        self.two_live()
        self.finish("s2", 3, "a")
        self.finish("s1", 3, "b")
        self.stop("s1", 4)
        self.stop("s2", 5)
        self.end("s1", 6)
        self.end("s2", 7)
        self.assertEqual(self.credits(), [("s1", ["b"]), ("s2", ["a"])])

    def test_unclear_task_is_credited_to_nobody_and_noted(self):
        self.two_live()
        self.finish("s2", 3, "a", named=False)
        self.say("s1", 3, "python - .navitok/plan.json loop")
        self.stop("s1", 4)
        self.stop("s2", 5)
        self.end("s1", 6)
        self.end("s2", 7)
        self.assertEqual(self.credits(), [("s1", []), ("s2", [])])
        self.assertEqual([r["uncredited_tasks"] for r in self.history()], [["a"], ["a"]])

    def test_idle_other_session_does_not_block_credit(self):
        self.two_live()                   # s1 stays open but idle
        self.finish("s2", 30, "a", named=False)
        self.stop("s2", 31)
        self.save_plan(b="done")          # no trace in any transcript
        self.say("s2", 40)
        self.stop("s2", 41)
        self.end("s2", 42)
        self.assertEqual(self.credits(), [("s2", ["a", "b"])])


def rec(day, start=10, end=20, tokens=1000, tasks=1, **extra):
    toks = {"input": tokens, "output": 0, "cache_read": 0, "cache_write": 0}
    return ledger.new_record(**dict(dict(
        ts_start=f"2026-01-{day:02d}T10:00:00Z", ts_end=f"2026-01-{day:02d}T11:00:00Z",
        account_session_pct_start=start, account_session_pct_end=end, local_tokens=toks,
        tasks=[{"id": f"t{i}", "type": "feature", "size": "S", "est_pct": [8, 12]} for i in range(tasks)]), **extra))


class SkippedReasonTest(unittest.TestCase):
    def test_usage_reasons(self):
        for want, r in ((None, rec(1)),
                        ("no account % at the session start", rec(1, start=None)),
                        ("no account % at the session end", rec(1, end=None)),
                        ("no account % at the session start and end", rec(1, start=None, end=None)),
                        ("account % fell during the session (window reset not captured)", rec(1, start=50, end=3)),
                        ("no local tokens", rec(1, tokens=0)),
                        ("flagged as an outlier", rec(1, outlier=True))):
            self.assertEqual(external.usage_skip(r), want)
            self.assertEqual(want is None, external.usage_samples([r]) == 1)

    def test_task_reasons_match_the_counter(self):
        records = [rec(d) for d in range(1, 6)] + [
            rec(6, tasks=0), rec(7, tasks=0, ended_cleanly=False), rec(8, tasks=0, uncredited_tasks=["x"]),
            rec(9, tasks=1, end=None, tokens=0), rec(10, outlier=True)]
        cal = calibrate.calibrate(records)
        self.assertEqual(sum(cal["skipped"]["tasks"].values()), cal["n_records"] - cal["n"])
        self.assertEqual(sum(cal["skipped"]["usage"].values()), cal["n_records"] - cal["n_usage"])
        self.assertEqual(cal["skipped"]["tasks"], {
            "no finished task recorded": 1,
            "no finished task recorded (the session was closed without SessionEnd)": 1,
            "finished tasks not credited (another session was open)": 1,
            "no local tokens": 1, "flagged": 1})

    def test_tasks_wait_for_the_usage_model(self):
        cal = calibrate.calibrate([rec(d) for d in range(1, 5)])
        self.assertEqual((cal["n_usage"], cal["n"]), (4, 0))
        self.assertEqual(cal["skipped"]["tasks"], {"waiting for the usage model (needs 5 usable sessions)": 4})

    def test_status_says_why(self):
        with tempfile.TemporaryDirectory() as tmp:
            nav = Path(tmp) / ".navitok"
            nav.mkdir()
            for r in [rec(d) for d in range(1, 5)] + [rec(5, start=None, tasks=0)]:
                ledger.append(r, nav / "history.jsonl")
            with open(nav / "history.jsonl", "a", encoding="utf-8") as f:
                f.write("{broken\n")
            calibrate.update(tmp)
            text = calibrate.status_text(tmp)
            self.assertIn("task estimates: waiting for the usage model 4/5", text)
            self.assertIn("- Not used for the usage model: 1 of 5 sessions "
                          "(1× no account % at the session start)", text)
            self.assertIn("- Not used for task estimates: 5 of 5 sessions (4× waiting for the usage model "
                          "(needs 5 usable sessions), 1× no finished task recorded)", text)
            self.assertIn("1 unreadable line in history.jsonl skipped", text)

    def test_status_is_silent_when_every_record_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            nav = Path(tmp) / ".navitok"
            nav.mkdir()
            for d in range(1, 7):
                ledger.append(rec(d), nav / "history.jsonl")
            calibrate.update(tmp)
            text = calibrate.status_text(tmp)
            self.assertNotIn("Not used", text)
            self.assertNotIn("unreadable", text)


if __name__ == "__main__":
    unittest.main()
