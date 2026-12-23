"""Overlapping Claude Code sessions (field-report Sprint 3b): tokens of all local
sessions in a time span, what they do to % per token and external usage, and
the relative error behind confidence and threshold. Synthetic transcripts, plus
the real overlap records of the dogfood ledger."""

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import _isolate  # noqa: E402,F401  (NAVITOK_HOME in a temp folder)
import calibrate  # noqa: E402
import external  # noqa: E402
import ledger  # noqa: E402
import overlap  # noqa: E402

T0 = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)  # a Monday
PPT = 1e-5  # true % per weighted token
LEDGER = ROOT / "docs" / "dogfood" / "ledger.jsonl"


def at(minutes):
    return T0 + timedelta(minutes=minutes)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def message(minute, output, mid):
    """One API response, written as two records like Claude Code does."""
    rec = {"type": "assistant", "timestamp": iso(at(minute)), "message": {
        "id": mid, "model": "m", "content": [{"type": "text", "text": "x"}],
        "usage": {"input_tokens": 0, "output_tokens": output, "cache_read_input_tokens": 0,
                  "cache_creation_input_tokens": 0}}}
    return [rec, rec]


class World(unittest.TestCase):
    """A fake ~/.claude/projects and one navitok project."""

    def setUp(self):
        _isolate.reset()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "projects"
        self.nav = Path(self._tmp.name) / "Proje Ü" / ".navitok"
        self.nav.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def transcript(self, name, messages):
        """messages: [(minute, output tokens[, id])]. Returns the path."""
        path = self.root / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [{"type": "user", "timestamp": iso(at(messages[0][0])), "message": {"content": "hi"}}]
        for k, m in enumerate(messages):
            lines += message(m[0], m[1], m[2] if len(m) > 2 else f"{name}-{k}")
        path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
        ts = at(messages[-1][0]).timestamp()
        os.utime(path, (ts, ts))
        return path

    def record(self, start, end, output, rise, **kw):
        fields = dict(ts_start=iso(at(start)), ts_end=iso(at(end)), source="manual", model="m", plan="pro",
                      account_session_pct_start=10, account_session_pct_end=10 + rise,
                      local_tokens={"input": 0, "output": output, "cache_read": 0, "cache_write": 0})
        return ledger.new_record(**{**fields, **kw})

    def out(self, start, end):
        return overlap.span_tokens(self.root, at(start), at(end))["output"]


class SpanTokens(World):
    def test_separate_sessions_do_not_mix(self):
        self.transcript("a/one", [(0, 100), (10, 100)])
        self.transcript("b/two", [(60, 7), (70, 7)])
        self.assertEqual((self.out(0, 30), self.out(55, 80)), (200, 14))

    def test_overlapping_session_of_another_project_counts(self):
        self.transcript("a/one", [(0, 100), (10, 100)])
        self.transcript("b/two", [(1, 7), (9, 7)])
        self.assertEqual(self.out(0, 30), 214)

    def test_partly_overlapping_session_counts_only_inside_the_span(self):
        self.transcript("a/one", [(0, 100), (10, 100)])
        self.transcript("b/two", [(-20, 1), (5, 10), (40, 1000)])
        self.assertEqual(self.out(0, 30), 210)

    def test_copied_messages_count_once(self):
        self.transcript("a/one", [(0, 100, "x"), (10, 100, "y")])
        self.transcript("a/fork", [(0, 100, "x"), (10, 100, "y"), (20, 5, "z")])
        self.assertEqual(self.out(0, 30), 205)

    def test_subagents_count(self):
        self.transcript("a/one", [(0, 100)])
        self.transcript("a/one/subagents/agent-1", [(2, 30)])
        self.assertEqual(self.out(0, 30), 130)

    def test_long_transcript_is_searched_not_read(self):
        path = self.transcript("a/one", [(k, 1) for k in range(3000)])
        self.assertEqual(self.out(2900, 2909.5), 10)
        with open(path, "rb") as f:
            start = overlap.seek_time(f, path.stat().st_size, at(2900))
        self.assertGreater(start, path.stat().st_size * 0.9)

    def test_damaged_lines_are_skipped(self):
        path = self.transcript("a/one", [(0, 100), (10, 100)])
        stamp = path.stat().st_mtime
        path.write_bytes(b'{"usage" broken\n\xff\xfe\n' + path.read_bytes() + b'{"type":"assistant","usa')
        os.utime(path, (stamp, stamp))
        self.assertEqual(self.out(0, 30), 200)


class Fill(World):
    def fill(self, records, **kw):
        return overlap.fill(self.nav, records, root=self.root, **kw)

    def test_sums_are_kept_after_the_transcripts_are_gone(self):
        path = self.transcript("a/one", [(0, 100)])
        r = self.record(0, 30, 100, 1)
        first = self.fill([r])[0]["machine_tokens"]["output"]
        path.unlink()
        self.assertEqual((first, self.fill([r])[0]["machine_tokens"]["output"]), (100, 100))
        self.assertNotIn("machine_tokens", r)  # the history itself is never changed

    def test_file_holds_sums_only(self):
        self.transcript("C--Users-me-secret-project/one", [(0, 100)])
        self.fill([self.record(0, 30, 100, 1, session_id="sess-1", release="v9")])
        text = (self.nav / overlap.SUMS_FILE).read_text(encoding="utf-8")
        for word in ("secret", "sess-1", "one", "v9"):
            self.assertNotIn(word, text)

    def test_record_without_its_transcript_keeps_its_own_tokens(self):
        self.transcript("b/two", [(1, 7)])
        r = self.fill([self.record(0, 30, 100, 1)])[0]
        self.assertIsNone(r["machine_tokens"])
        self.assertTrue(external.no_overlap_data(r))
        self.assertIsNone(external.usage_skip(r))
        self.assertEqual(external.usage_pair(r), (1, 500))

    def test_stated_external_usage_needs_no_overlap_data(self):
        self.transcript("b/two", [(1, 7)])
        self.assertFalse(external.no_overlap_data(self.fill([self.record(0, 30, 100, 1, external_pct=0)])[0]))

    def test_parts_are_counted_one_by_one(self):
        self.transcript("a/one", [(0, 100), (40, 50)])
        self.transcript("b/two", [(20, 1000), (41, 5)])  # the first is between the parts
        part = {"account_session_pct_start": 1, "account_session_pct_end": 3}
        r = self.record(0, 60, 150, 4, parts=[
            dict(part, ts_start=iso(at(0)), ts_end=iso(at(10)), local_tokens={"output": 100}),
            dict(part, ts_start=iso(at(30)), ts_end=iso(at(60)), local_tokens={"output": 50})])
        self.assertEqual(external.usage_pair(self.fill([r])[0]), (4, 5 * 155))

    def test_no_time_left_leaves_spans_for_the_next_start(self):
        self.transcript("a/one", [(0, 100)])
        r = self.record(0, 30, 100, 1)
        late = self.fill([r], budget_s=0)[0]
        self.assertIsNone(late["machine_tokens"])
        self.assertEqual(self.fill([r])[0]["machine_tokens"]["output"], 100)

    def test_one_long_span_cannot_hold_up_a_session_start(self):
        self.transcript("a/one", [(0, 100)])
        self.assertIsNone(overlap.span_tokens(self.root, at(0), at(30), deadline=0))
        with mock.patch.object(overlap, "span_tokens", return_value=None):  # cut off mid-span
            r = self.record(0, 30, 100, 1)
            self.assertIsNone(self.fill([r])[0]["machine_tokens"])
            self.assertEqual(overlap.pending(self.nav, [r], root=self.root), 1)  # not stored as unknown

    def test_no_transcript_folder_keeps_the_old_behaviour(self):
        r = self.record(0, 30, 100, 1)
        self.assertEqual(overlap.fill(self.nav, [r], root=self.root / "none"), [r])


class ParallelSessions(World):
    """Six sessions of this project; another project's session runs next to every second one."""

    def history(self):
        recs = []
        for i in range(6):
            t, other = i * 400, 800_000 if i % 2 else 0  # 4% own, 40% other
            self.transcript(f"a/s{i}", [(t, 40_000), (t + 20, 40_000)])
            if other:
                self.transcript(f"b/s{i}", [(t + 5, other)])
            recs.append(self.record(t, t + 30, 80_000, 5 * (80_000 + other) * PPT, tasks=[
                {"id": f"t{i}", "type": "feature", "size": "S", "est_pct": [3, 5]}]))
        return recs

    def test_parallel_session_is_not_external(self):
        recs = self.history()
        before = calibrate.calibrate(recs, at(3000))
        after = calibrate.calibrate(overlap.fill(self.nav, recs, root=self.root), at(3000))
        self.assertAlmostEqual(max(s["external_pct"] for s in before["sessions"]), 40)
        self.assertAlmostEqual(max(s["external_pct"] for s in after["sessions"]), 0)
        self.assertAlmostEqual(after["pct_per_token"], PPT)
        self.assertEqual((before["n"], after["n"]), (3, 6))  # no longer "unexplained external usage"

    def test_usage_outside_claude_code_is_still_external(self):
        recs = self.history()
        recs[1]["account_session_pct_end"] += 12
        rows = calibrate.calibrate(overlap.fill(self.nav, recs, root=self.root), at(3000))["sessions"]
        self.assertAlmostEqual(rows[1]["external_pct"], 12)

    def test_other_local_sessions_are_reserved_but_not_external(self):
        recs = self.history()
        for i, r in enumerate(recs):  # between #2 and #3 only another project worked
            base = i + (4 if i >= 3 else 0)
            r["account_weekly_pct_start"], r["account_weekly_pct_end"] = base, base + 1
        self.transcript("b/gap", [(1000, 800_000)])  # 40% of a session
        prof = external.profile(overlap.fill(self.nav, recs, root=self.root), now=at(2100), ratio=0.1)
        self.assertAlmostEqual(prof["weekly"]["this_week"], 0)
        # 3 sessions x 40% next to ours + 40% between them, x 0.1
        self.assertAlmostEqual(prof["weekly"]["other_local"], 16)

    def test_external_observation_explained_by_another_session(self):
        recs = self.history()
        self.transcript("b/idle", [(2500, 100_000)])  # 5%
        idle = self.record(2490, 2510, 0, 6, kind="external", external_pct=6, local_tokens=None)
        filled = overlap.fill(self.nav, recs + [idle], root=self.root)
        self.assertAlmostEqual(external.session_external(filled[-1], PPT)[0], 1)

    def test_update_counts_them_and_the_hook_stays_silent(self):
        for r in self.history():
            ledger.append(r, self.nav / "history.jsonl")
        cal = calibrate.update(self.nav.parent, at(3000), transcripts=self.root)
        self.assertAlmostEqual(cal["pct_per_token"], PPT)
        self.assertEqual(cal["spans_pending"], 0)


class OldRecords(World):
    """An update never throws a user back to the cold start: records whose
    transcripts are gone still count, with less weight."""

    def old(self, n, rate=PPT, first=0):
        return [self.record(i * 400, i * 400 + 30, 80_000, 400_000 * rate, tasks=[
            {"id": f"t{i}", "type": "feature", "size": "S", "est_pct": [3, 5]}]) for i in range(first, first + n)]

    def update(self, recs, **kw):
        for r in recs:
            ledger.append(r, self.nav / "history.jsonl")
        return calibrate.update(self.nav.parent, at(9000), transcripts=self.root, **kw)

    def test_user_whose_old_records_all_lack_transcripts_stays_learned(self):
        self.transcript("b/new", [(8000, 5)])  # the folder exists, the old sessions are gone
        recs = self.old(12)
        before, after = calibrate.calibrate(recs, at(9000)), self.update(recs)
        self.assertTrue(before["learned"])
        for key in ("learned", "n", "n_usage", "threshold", "confidence", "types", "max_step", "external"):
            self.assertEqual(after[key], before[key], key)
        self.assertAlmostEqual(after["pct_per_token"], PPT)
        self.assertEqual(after["n_no_overlap"], 12)
        self.assertEqual({s["overlap"] for s in after["sessions"]}, {"no overlap data"})
        self.assertIn("12 of 12 sessions have no overlap data", calibrate.status_text(self.nav.parent))

    def test_unread_transcripts_do_not_cause_a_cold_start(self):
        for i in range(6):
            self.transcript(f"a/s{i}", [(i * 400 + 5, 80_000)])
        cal = self.update(self.old(6), budget_s=0)
        self.assertEqual((cal["learned"], cal["spans_pending"]), (True, 6))

    def test_large_rise_without_overlap_data_is_not_an_outlier(self):
        # It may be a parallel session: nobody can tell any more, so it still counts.
        self.transcript("b/new", [(8000, 5)])
        cal = self.update(self.old(4) + self.old(2, rate=10 * PPT, first=4))
        self.assertEqual((cal["n"], cal["learned"]), (6, True))

    def test_lower_weight_than_records_with_overlap_sums(self):
        for i in range(3, 6):
            self.transcript(f"a/s{i}", [(i * 400 + 5, 80_000)])
        cal = self.update(self.old(3, rate=PPT / 2) + self.old(3, first=3))
        self.assertGreater(cal["pct_per_token"], PPT * 0.6)  # equal weights: 0.5
        old, new = cal["sessions"][2], cal["sessions"][3]
        self.assertAlmostEqual(old["weight"] / new["weight"], external.NO_OVERLAP_WEIGHT * 0.5 ** 0.1, places=2)
        self.assertEqual((old["overlap"], new["overlap"]), ("no overlap data", "counted"))

    def test_equal_weights_give_the_plain_quantile(self):
        xs = [5, 1, 4, 2, 8, 9]
        for q in (0, 0.25, 0.8, 1):
            self.assertAlmostEqual(external.quantile(xs, q, [0.3] * 6), external.quantile(xs, q))
        self.assertEqual(external.quantile([7], 0.25, [0.3]), 7)


class RelativeError(unittest.TestCase):
    def rows(self, sessions):
        """sessions: [(estimate midpoint, actual)], oldest first; own usage only."""
        recs = []
        for i, (est, actual) in enumerate(sessions):
            recs.append(ledger.new_record(
                ts_start=iso(at(i * 400)), ts_end=iso(at(i * 400 + 60)), source="manual", model="m", plan="pro",
                account_session_pct_start=0, account_session_pct_end=min(100, actual), external_pct=0,
                local_tokens={"input": 0, "output": round(actual / (5 * PPT)), "cache_read": 0, "cache_write": 0},
                tasks=[{"id": f"t{i}", "type": "feature", "size": "S", "est_pct": [est * .8, est * 1.2]}]))
        return calibrate.calibrate(recs, at(9000))

    def test_one_long_session_no_longer_dominates(self):
        cal = self.rows([(10, 10.5), (10, 9.5)] * 4 + [(80, 95)])  # 19% off, but 15 points
        self.assertLess(cal["sigma_rel"], 0.15)
        self.assertGreater(cal["confidence"], 35)  # n = 9 caps it at 45

    def test_small_sessions_weigh_less(self):
        small = self.rows([(20, 20)] * 7 + [(1, 1.9)])["sigma_rel"]
        large = self.rows([(20, 20)] * 7 + [(20, 38)])["sigma_rel"]  # the same 90% off
        self.assertLess(small, large / 3)

    def test_threshold_and_confidence_formulas(self):
        self.assertEqual(calibrate.threshold_from(4, 2, 0.1), 90)
        self.assertAlmostEqual(calibrate.threshold_from(10, 2, 0.25), 96)   # 100 - 2 x (1.5 + 0.5)
        for n, step, spread in ((10, 8, 0.25), (50, 60, 3.0), (50, 0.1, 0.0), (50, 0, 0)):
            self.assertTrue(90 <= calibrate.threshold_from(n, step, spread) <= 98)  # the clamp
        self.assertEqual(calibrate.threshold_from(10, 8, 0.25), 90)
        self.assertEqual(calibrate.threshold_from(50, 0.1, 0.0), 98)
        self.assertEqual(calibrate.confidence_from(10, 0.25), 38)           # 50 x 0.75
        self.assertEqual(calibrate.confidence_from(20, 1.4), 0)


class DogfoodOverlap(unittest.TestCase):
    """Real sprints with parallel sessions in other projects. `machine_tokens` is
    the sum of all local sessions in the sprint's span, measured from transcripts."""

    def test_parallel_sessions_lower_the_rate(self):
        recs = [r for r in ledger.read_all(LEDGER) if r.get("machine_tokens")]
        self.assertIn("v1.0.6", [r["release"] for r in recs])
        for r in recs:
            own = external.weighted_tokens(r)
            delta, everything = external.usage_pair(r)
            self.assertGreater(everything, own, r["release"])
            self.assertLess(delta / everything, delta / own, r["release"])


if __name__ == "__main__":
    unittest.main()
