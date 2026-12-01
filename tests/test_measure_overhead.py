"""Tests for scripts/dev/measure_overhead.py (synthetic transcripts only)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
import _isolate  # noqa: E402,F401  (NAVITOK_HOME in a temp folder)
import measure_overhead as mo  # noqa: E402


def call(mid, ctx, out, tools=()):
    content = [{"type": "tool_use", "id": f"{mid}-{n}", "name": name, "input": inp}
               for n, (name, inp) in enumerate(tools)]
    return {"type": "assistant", "message": {"id": mid, "content": content, "usage": {
        "input_tokens": 0, "cache_read_input_tokens": ctx, "cache_creation_input_tokens": 0,
        "output_tokens": out}}}


def result(tid, text):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}}


FIT = ("Bash", {"command": 'python "/p/scripts/handoff.py" fit'})


class MeasureOverheadTest(unittest.TestCase):
    def rows(self):
        return [
            {"type": "user", "message": {"content": "do the task"}},
            call("a", 1000, 10, [FIT]),
            result("a-0", "FITS: fine."),
            call("b", 1100, 20, [("Bash", {"command": "ls"}), ("Read", {"file_path": "x.py"})]),
            {"type": "user", "message": {"content": "<command-name>/navitok:status</command-name>"}},
            call("c", 1300, 5, [("Bash", {"command": 'python "/p/scripts/calibrate.py" status'})]),
            result("c-0", "status text"),
            call("d", 1400, 30),
            {"type": "user", "message": {"content": "next"}},
            call("e", 1500, 1),
        ]

    def test_fit_check_is_an_extra_round_trip(self):
        events, session = mo.analyse(self.rows())
        fit = [e for e in events if e["kind"] == "fit check"]
        self.assertEqual(len(fit), 1)
        self.assertTrue(fit[0]["alone"])
        self.assertEqual((fit[0]["ctx_added"], fit[0]["reread"], fit[0]["result_chars"]), (100, 1100, 11))
        self.assertEqual(session["fit_checks"], 1)
        self.assertEqual(session["extra_tokens"], 1100 + 10)
        total = sum(c + o for c, o in ((1000, 10), (1100, 20), (1300, 5), (1400, 30), (1500, 1)))
        self.assertEqual(session["session_tokens"], total)

    def test_command_turn_ends_at_the_next_prompt(self):
        events, _ = mo.analyse(self.rows())
        [status] = [e for e in events if e["kind"] == "/navitok:status"]
        self.assertEqual(status["calls"], 2)
        self.assertEqual(status["processed"], 1300 + 1400)
        self.assertEqual(status["ctx_added"], 1400 + 30 - 1300)

    def test_report_has_no_paths_or_text(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "secret-project" / "s.jsonl"
            p.parent.mkdir()
            p.write_text("\n".join(json.dumps(r) for r in self.rows()) + "\n", encoding="utf-8")
            text = mo.report([str(p)])
        self.assertIn("| fit check | 1 |", text)
        for leak in ("secret-project", "do the task", "FITS: fine", "status text"):
            self.assertNotIn(leak, text)


if __name__ == "__main__":
    unittest.main()
