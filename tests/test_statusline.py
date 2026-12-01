"""Tests for scripts/statusline.py (synthetic statusline JSON and settings only)."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "statusline.py"
sys.path.insert(0, str(ROOT / "scripts"))
import _isolate  # noqa: E402,F401  (NAVITOK_HOME in a temp folder)
import statusline as sl  # noqa: E402
import usage_read  # noqa: E402

NOW = 1_800_000_000  # epoch seconds


def payload(root, s=62.4, w=31.0, rl=True):
    p = {"cwd": str(root), "workspace": {"current_dir": str(root), "project_dir": str(root)},
         "session_id": "s-1", "model": {"id": "m"}}
    if rl:
        p["rate_limits"] = {"five_hour": {"used_percentage": s, "resets_at": NOW + 3600},
                            "seven_day": {"used_percentage": w, "resets_at": NOW + 86400}}
    return p


def raw(p):
    return json.dumps(p, ensure_ascii=False).encode("utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        _isolate.reset()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "Proje ÜNSAL"
        self.nav = self.root / ".navitok"
        self.nav.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name, data):
        (self.nav / name).write_text(json.dumps(data), encoding="utf-8")

    def schedule(self, rel="v0.3", remaining=(5, 20), threshold=90, plan="pro", stale=False, used=50):
        self.write("schedule.json", {"plan": plan, "threshold": threshold, "current_release": rel,
                                     "current_remaining_pct": list(remaining), "usage_stale": stale,
                                     "session": {"used_pct": used}, "week": {"used_pct": 30}})


class Segment(Base):
    def test_full_line(self):
        self.schedule()
        self.write("calibration.json", {"confidence": 40, "learned": True, "external": {"known": True, "weekly": {"this_week": 8.2}}})
        line = sl.render(raw(payload(self.root)), now=NOW)
        self.assertEqual(line, "v0.3 ▓▓▓░░ 62% · fits · week 31% (ext 8%) · conf 40")

    def test_no_fit_and_threshold_boundary(self):
        self.schedule(remaining=(5, 28))
        self.assertIn("· fits ·", sl.render(raw(payload(self.root, s=62)), now=NOW))       # 62 + 28 = 90
        self.assertIn("no fit: checkpoint", sl.render(raw(payload(self.root, s=62.5)), now=NOW))

    def test_live_reading_beats_schedule(self):
        self.schedule(used=10)
        self.assertIn("v0.3 ▓▓▓▓▓ 97%", sl.render(raw(payload(self.root, s=97)), now=NOW))

    def test_falls_back_to_schedule_and_marks_stale(self):
        self.schedule(used=44, stale=True)
        line = sl.render(raw(payload(self.root, rl=False)), now=NOW)
        self.assertTrue(line.startswith("v0.3 ▓▓░░░ ~44%"))
        self.assertIn("cold start", line)

    def test_degrades(self):
        self.assertEqual(sl.render(raw(payload(self.root, rl=False)), now=NOW), "navitok: no schedule yet")
        self.assertIn("session 62%", sl.render(raw(payload(self.root)), now=NOW))
        self.schedule(rel=None)
        self.assertTrue(sl.render(raw(payload(self.root)), now=NOW).startswith("done "))
        self.schedule(plan="api")
        self.assertNotIn("fit", sl.render(raw(payload(self.root)), now=NOW))
        (self.nav / "schedule.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(sl.render(raw(payload(self.root, rl=False)), now=NOW), "navitok: no schedule yet")

    def test_outside_navitok_projects_prints_nothing(self):
        other = Path(self._tmp.name) / "other"
        other.mkdir()
        self.assertEqual(sl.render(raw(payload(other)), now=NOW), "")
        self.assertFalse((other / ".navitok").exists())
        self.assertEqual(sl.render(b"\xff not json", now=NOW), "")

    def ctx(self, tokens=None, usage=None):
        p = payload(self.root)
        cw = {"context_window_size": 200000, "used_percentage": None}
        if tokens is not None:
            cw["total_input_tokens"] = tokens
        if usage is not None:
            cw["current_usage"] = usage
        p["context_window"] = cw
        return sl.render(raw(p), now=NOW)

    def test_context_hint_above_threshold_only(self):
        self.schedule()
        base = "v0.3 ▓▓▓░░ 62% · fits · week 31% · cold start"
        self.assertEqual(self.ctx(149_999), base)
        self.assertEqual(self.ctx(150_000), base + " · ctx 150k · checkpoint + new session")
        self.assertEqual(self.ctx(160_400), base + " · ctx 160k · checkpoint + new session")
        self.assertNotIn("/clear", self.ctx(500_000))

    def test_context_hint_missing_fields_stay_silent(self):
        self.schedule()
        self.assertNotIn("ctx", sl.render(raw(payload(self.root)), now=NOW))   # no context_window
        self.assertNotIn("ctx", self.ctx())                                     # no token field
        self.assertNotIn("ctx", self.ctx(usage=None))
        p = payload(self.root)
        p["context_window"] = "broken"
        self.assertNotIn("ctx", sl.render(raw(p), now=NOW))

    def test_context_hint_falls_back_to_current_usage(self):
        self.schedule()
        line = self.ctx(usage={"input_tokens": 10, "output_tokens": 999_999,
                               "cache_creation_input_tokens": 1_000, "cache_read_input_tokens": 170_000})
        self.assertTrue(line.endswith(" · ctx 171k · checkpoint + new session"))

    def test_context_hint_threshold_from_config(self):
        self.schedule()
        self.write("config.json", {"plan": "pro", "context_hint_tokens": 50_000})
        self.assertIn("ctx 60k", self.ctx(60_000))
        for off in (0, False):
            self.write("config.json", {"context_hint_tokens": off})
            self.assertNotIn("ctx", self.ctx(900_000))
        self.write("config.json", {"context_hint_tokens": "lots"})   # invalid: default
        self.assertNotIn("ctx", self.ctx(149_000))
        self.assertIn("ctx 151k", self.ctx(151_000))

    def test_context_hint_without_schedule(self):
        self.assertEqual(self.ctx(200_000),
                         "navitok: no schedule yet · session 62% · ctx 200k · checkpoint + new session")

    def test_bar(self):
        self.assertEqual(sl.bar(0), "░░░░░")
        self.assertEqual(sl.bar(100), "▓▓▓▓▓")
        self.assertEqual(sl.bar(150), "▓▓▓▓▓")
        self.assertEqual(sl.bar(None), "░░░░░")


class Snapshot(Base):
    def test_snapshot_is_read_by_hooks(self):
        sl.render(raw(payload(self.root, s=23.5, w=41.2)), now=NOW)
        snap = json.loads((self.nav / "usage_snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(snap["captured_at"], NOW)
        reading = usage_read.read_statusline_snapshot(self.nav / "usage_snapshot.json",
                                                      now=datetime.fromtimestamp(NOW + 5, timezone.utc))
        self.assertEqual((reading["source"], reading["session_pct"], reading["weekly_pct"]), ("statusline", 23.5, 41.2))
        self.assertFalse(reading["stale"])
        self.assertEqual(reading["precision"], "decimal")

    def test_snapshot_written_only_on_change_or_age(self):
        p = payload(self.root)
        self.assertTrue(sl.save_snapshot(self.nav, p, NOW))
        self.assertFalse(sl.save_snapshot(self.nav, p, NOW + 30))
        self.assertTrue(sl.save_snapshot(self.nav, p, NOW + 61))
        self.assertTrue(sl.save_snapshot(self.nav, payload(self.root, s=70), NOW + 62))

    def test_no_rate_limits_no_snapshot(self):
        sl.render(raw(payload(self.root, rl=False)), now=NOW)
        self.assertFalse((self.nav / "usage_snapshot.json").exists())


def tmsg(i, at, out):
    return json.dumps({"type": "assistant", "timestamp": usage_read.iso(datetime.fromtimestamp(at, timezone.utc)),
                       "message": {"id": f"m{i}", "model": "model-x",
                                   "usage": {"input_tokens": 1, "output_tokens": out,
                                             "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}})


class PreviousWindow(Base):
    """1.0.5: a window reset keeps the old window's last reading."""

    def setUp(self):
        super().setUp()
        self.transcript = self.root / "t.jsonl"
        self.transcript.write_text(tmsg(1, NOW - 60, 100) + "\n" + tmsg(2, NOW, 20) + "\n"
                                   + tmsg(3, NOW + 100, 7) + "\n", encoding="utf-8")

    def p(self, s, resets, sid="s-1"):
        p = payload(self.root, s=s)
        p["rate_limits"]["five_hour"]["resets_at"] = resets
        p["session_id"], p["transcript_path"] = sid, str(self.transcript)
        return p

    def prev(self):
        path = self.nav / sl.PREV_FILE
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def test_reset_keeps_last_reading_with_tokens_at_that_moment(self):
        sl.save_snapshot(self.nav, self.p(47, NOW + 60), NOW)
        sl.save_snapshot(self.nav, self.p(2, NOW + 600 + 5 * 3600), NOW + 120)
        prev = self.prev()
        self.assertEqual(prev["rate_limits"]["five_hour"]["used_percentage"], 47)
        self.assertEqual(prev["captured_at"], NOW)
        self.assertEqual(prev["session_id"], "s-1")
        self.assertEqual(prev["tokens"]["output"], 120)   # messages up to the reading, not the later one
        self.assertEqual(prev["by_model"], {"model-x": 122})
        self.assertNotIn("transcript_path", prev)
        snap = json.loads((self.nav / "usage_snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(snap["rate_limits"]["five_hour"]["used_percentage"], 2)
        got = usage_read.read_previous(self.nav / sl.PREV_FILE)
        self.assertEqual((got["reading"]["session_pct"], got["session_id"]), (47, "s-1"))
        self.assertEqual(got["tokens"]["output"], 120)

    def test_same_window_does_not_touch_previous(self):
        sl.save_snapshot(self.nav, self.p(47, NOW + 600), NOW)
        sl.save_snapshot(self.nav, self.p(49, NOW + 640), NOW + 120)   # jitter within tolerance
        self.assertIsNone(self.prev())

    def test_previous_is_replaced_only_at_the_next_reset(self):
        sl.save_snapshot(self.nav, self.p(47, NOW + 60), NOW)
        sl.save_snapshot(self.nav, self.p(2, NOW + 600 + 5 * 3600), NOW + 120)
        sl.save_snapshot(self.nav, self.p(9, NOW + 600 + 5 * 3600), NOW + 300)
        self.assertEqual(self.prev()["rate_limits"]["five_hour"]["used_percentage"], 47)

    def test_window_changed_without_resets_at(self):
        old = {"five_hour": {"used_percentage": 40}}
        self.assertTrue(sl.window_changed(old, {"five_hour": {"used_percentage": 3}}, NOW))
        self.assertFalse(sl.window_changed(old, {"five_hour": {"used_percentage": 41}}, NOW))
        passed = {"five_hour": {"used_percentage": 40, "resets_at": NOW - 10}}
        self.assertTrue(sl.window_changed(passed, {"seven_day": {"used_percentage": 30}}, NOW))
        self.assertFalse(sl.window_changed({}, {"five_hour": {"used_percentage": 3}}, NOW))

    def test_no_reset_before_the_old_reset_time(self):
        # 1.0.5b: a second session's payload (no resets_at, or a different one,
        # or a 1-point lower %) must not count as a reset while the old window
        # has not reached its reset time.
        old = {"five_hour": {"used_percentage": 24, "resets_at": NOW + 3600}}
        self.assertFalse(sl.window_changed(old, {"five_hour": {"used_percentage": 23}}, NOW))
        self.assertFalse(sl.window_changed(old, {"five_hour": {"used_percentage": 23,
                                                               "resets_at": NOW + 3600 + 900}}, NOW))
        self.assertFalse(sl.window_changed(old, {"five_hour": {"used_percentage": 23,
                                                               "resets_at": NOW - 7200}}, NOW))
        # once the reset time has passed, a later window counts
        self.assertTrue(sl.window_changed(old, {"five_hour": {"used_percentage": 1,
                                                              "resets_at": NOW + 3600 + 5 * 3600}},
                                          NOW + 3601))
        # an older window's payload never counts
        self.assertFalse(sl.window_changed(old, {"five_hour": {"used_percentage": 1,
                                                               "resets_at": NOW - 7200}}, NOW + 3601))

    def test_second_session_same_window_does_not_write_previous(self):
        sl.save_snapshot(self.nav, self.p(24, NOW + 3600, sid="a"), NOW)
        p = self.p(23, NOW + 3600, sid="b")
        del p["rate_limits"]["five_hour"]["resets_at"]
        sl.save_snapshot(self.nav, p, NOW + 200)
        self.assertIsNone(self.prev())

    def test_unknown_transcript_keeps_reading_without_tokens(self):
        p = self.p(47, NOW + 60)
        del p["transcript_path"]
        sl.save_snapshot(self.nav, p, NOW)
        sl.save_snapshot(self.nav, self.p(2, NOW + 600 + 5 * 3600), NOW + 120)
        self.assertIsNone(self.prev()["tokens"])

    def test_previous_cli(self):
        sl.save_snapshot(self.nav, self.p(47, NOW + 60), NOW)
        sl.save_snapshot(self.nav, self.p(2, NOW + 600 + 5 * 3600), NOW + 120)
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "usage_read.py"), "previous",
                              "--snapshot", str(self.nav / "usage_snapshot.json")],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["reading"]["session_pct"], 47)
        (self.nav / sl.PREV_FILE).unlink()
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "usage_read.py"), "previous",
                              "--snapshot", str(self.nav / "usage_snapshot.json")],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 1)


class Wrap(Base):
    def py(self, code):
        return f"{shlex.quote(sys.executable.replace(chr(92), '/'))} -c {shlex.quote(code)}"

    def test_appends_to_users_line(self):
        self.schedule()
        cmd = self.py("import sys,json; d=json.load(sys.stdin); print('mine:' + d['session_id'])")
        line = sl.render(raw(payload(self.root)), wrap=cmd, now=NOW)
        self.assertTrue(line.startswith("mine:s-1 │ v0.3 "), line)

    def test_users_line_kept_outside_navitok_and_on_failure(self):
        other = Path(self._tmp.name) / "other"
        other.mkdir()
        self.assertEqual(sl.render(raw(payload(other)), wrap=self.py("print('mine')"), now=NOW), "mine")
        self.schedule()
        line = sl.render(raw(payload(self.root)), wrap=self.py("import sys; sys.exit(3)"), now=NOW)
        self.assertTrue(line.startswith("v0.3 "))

    def test_windows_uses_the_doctor_shell_lookup(self):
        # 1.0.2: Git Bash found by find_shell (e.g. only via git.exe), not only on PATH.
        from unittest import mock
        import posix_shell
        seen = {}

        def fake_run(args, **kw):
            seen["args"] = args
            return subprocess.CompletedProcess(args, 0, stdout=b"mine\n")
        with mock.patch.object(sl.os, "name", "nt"), \
                mock.patch.object(posix_shell, "find_shell", return_value="C:/Git/bin/bash.exe"), \
                mock.patch.object(sl.subprocess, "run", fake_run):
            self.assertEqual(sl.run_wrapped("my-line", b"{}"), "mine")
        self.assertEqual(seen["args"], ["C:/Git/bin/bash.exe", "-c", "my-line"])

    def test_multiline_user_output(self):
        self.schedule()
        line = sl.render(raw(payload(self.root)), wrap=self.py("print('a'); print('b')"), now=NOW)
        self.assertEqual(line.splitlines()[0], "a")
        self.assertTrue(line.splitlines()[1].startswith("b │ v0.3"))


class Setup(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "Ü" / "settings.json"
        self.home = Path(self._tmp.name) / "hömé" / ".navitok"
        patcher = mock.patch.object(sl, "navitok_home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def settings(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_dry_run_writes_nothing(self):
        rc, text = sl.setup(self.path)
        self.assertEqual(rc, 0)
        self.assertIn("Nothing written", text)
        self.assertFalse(self.path.exists())

    def test_add_then_idempotent_then_remove(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"theme": "dark"}), encoding="utf-8")
        sl.setup(self.path, apply=True)
        s = self.settings()
        self.assertEqual(s["theme"], "dark")
        self.assertTrue(sl.is_navitok(s["statusLine"]["command"]))
        self.assertTrue(self.path.with_name("settings.json.navitok-backup").exists())
        self.assertIn("already configured", sl.setup(self.path, apply=True)[1])
        sl.setup(self.path, apply=True, action="remove")
        self.assertNotIn("statusLine", self.settings())
        self.assertEqual(self.settings()["theme"], "dark")

    def test_existing_statusline_is_wrapped_and_restored(self):
        self.path.parent.mkdir(parents=True)
        orig = {"type": "command", "command": "~/bin/my line.sh --x 'y'", "padding": 2, "refreshInterval": 5}
        self.path.write_text(json.dumps({"statusLine": orig}), encoding="utf-8")
        _, text = sl.setup(self.path)
        self.assertIn("Wrap your existing statusline", text)
        self.assertEqual(self.settings()["statusLine"], orig)  # dry run
        sl.setup(self.path, apply=True)
        new = self.settings()["statusLine"]
        self.assertEqual((new["padding"], new["refreshInterval"]), (2, 5))
        self.assertEqual(sl.unwrap(new["command"]), orig["command"])
        sl.setup(self.path, apply=True, action="remove")
        self.assertEqual(self.settings()["statusLine"], orig)

    def test_setup_writes_the_stable_launcher(self):
        sl.setup(self.path, apply=True)
        cmd = self.settings()["statusLine"]["command"]
        self.assertTrue(sl.is_launcher(cmd))
        self.assertIn(str(self.home / sl.LAUNCHER_NAME).replace(chr(92), "/"), cmd)
        self.assertEqual((self.home / sl.ROOT_FILE).read_text(encoding="utf-8").strip(), str(sl.plugin_root()))
        self.assertEqual((self.home / sl.LAUNCHER_NAME).read_bytes(),
                         (ROOT / "scripts" / "statusline_launcher.py").read_bytes())
        sl.setup(self.path, apply=True, action="remove")
        self.assertFalse((self.home / sl.LAUNCHER_NAME).exists())

    def test_old_versioned_command_is_switched_and_keeps_wrap(self):
        self.path.parent.mkdir(parents=True)
        old = ("/usr/bin/python3 /h/.claude/plugins/cache/navitok/navitok/1.0.1/scripts/statusline.py"
               " --wrap 'my-line --x'")
        self.path.write_text(json.dumps({"statusLine": {"type": "command", "command": old}}), encoding="utf-8")
        _, text = sl.setup(self.path)
        self.assertIn("stable launcher", text)
        sl.setup(self.path, apply=True)
        new = self.settings()["statusLine"]["command"]
        self.assertTrue(sl.is_launcher(new))
        self.assertEqual(sl.unwrap(new), "my-line --x")

    def test_launcher_runs_in_sh_and_falls_back_to_the_cache(self):
        import shutil
        if not shutil.which("sh"):
            self.skipTest("sh not available")
        sl.install_launcher(self.home)
        cmd = sl.navitok_command(wrap="echo mine", home=self.home)
        r = subprocess.run(["sh", "-c", cmd], input=b"{}", capture_output=True, timeout=30)
        self.assertEqual(r.stdout.decode("utf-8").strip(), "mine", r.stderr)
        # A stale plugin_root (old version folder deleted): nothing found -> silent, exit 0.
        (self.home / sl.ROOT_FILE).write_text(str(Path(self._tmp.name) / "gone"), encoding="utf-8")
        r = subprocess.run([sys.executable, str(self.home / sl.LAUNCHER_NAME)], input=b"{}",
                           capture_output=True, timeout=30, env=dict(os.environ, HOME=self._tmp.name,
                                                                     USERPROFILE=self._tmp.name))
        self.assertEqual((r.returncode, r.stdout), (0, b""))
        # ...but a navitok version in Claude Code's plugin cache is found.
        ver = Path(self._tmp.name) / ".claude" / "plugins" / "cache" / "navitok" / "navitok" / "9.9.9"
        shutil.copytree(ROOT / "scripts", ver / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        r = subprocess.run([sys.executable, str(self.home / sl.LAUNCHER_NAME), "--wrap", "echo cached"],
                           input=b"{}", capture_output=True, timeout=30,
                           env=dict(os.environ, HOME=self._tmp.name, USERPROFILE=self._tmp.name))
        self.assertEqual(r.stdout.decode("utf-8").strip(), "cached", r.stderr)

    def test_refresh_updates_root_and_notices_old_setups_once(self):
        data = Path(self._tmp.name) / "data"
        old_root = Path(self._tmp.name) / "cache" / "navitok" / "navitok" / "1.0.1"
        sl.install_launcher(self.home)
        (self.home / sl.ROOT_FILE).write_text(str(old_root) + "\n", encoding="utf-8")
        self.assertIsNone(sl.refresh(settings_path=self.path, data_dir=data))  # no settings: silent
        self.assertEqual((self.home / sl.ROOT_FILE).read_text(encoding="utf-8").strip(), str(sl.plugin_root()))
        self.path.parent.mkdir(parents=True)
        cmd = f"python {(old_root / 'scripts' / 'statusline.py').as_posix()}"
        self.path.write_text(json.dumps({"statusLine": {"command": cmd}}), encoding="utf-8")
        line = sl.refresh(settings_path=self.path, data_dir=data)
        self.assertIn("1.0.1", line)
        self.assertIn("/navitok:setup", line)
        self.assertIsNone(sl.refresh(settings_path=self.path, data_dir=data))  # once per state
        self.assertIsNone(sl.refresh(settings_path=self.path, data_dir=None))  # no data dir: silent
        here = f"python {(sl.plugin_root() / 'scripts' / 'statusline.py').as_posix()}"
        self.path.write_text(json.dumps({"statusLine": {"command": here}}), encoding="utf-8")
        self.assertIsNone(sl.refresh(settings_path=self.path, data_dir=Path(self._tmp.name) / "d2"))

    def test_invalid_settings_untouched(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("[1, 2]", encoding="utf-8")
        rc, _ = sl.setup(self.path, apply=True)
        self.assertEqual(rc, 2)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "[1, 2]")


class Cli(Base):
    def test_cli_is_fast_and_utf8(self):
        self.schedule()
        start = time.perf_counter()
        r = subprocess.run([sys.executable, str(SCRIPT)], input=raw(payload(self.root)),
                           capture_output=True, timeout=30)
        elapsed = time.perf_counter() - start
        self.assertEqual(r.returncode, 0)
        self.assertTrue(r.stdout.decode("utf-8").startswith("v0.3 ▓▓▓░░ 62%"))
        self.assertLess(elapsed, 2.0)  # generous for CI; typical is well under 0.2 s

    def test_cli_never_fails(self):
        r = subprocess.run([sys.executable, str(SCRIPT)], input=b"\xff", capture_output=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout), (0, b""))

    def test_generated_command_runs_in_sh(self):
        import shutil
        if not shutil.which("sh"):
            self.skipTest("sh not available")
        self.schedule()
        home = Path(self._tmp.name) / "launcher-home"
        sl.install_launcher(home)
        r = subprocess.run(["sh", "-c", sl.navitok_command(home=home)], input=raw(payload(self.root)),
                           capture_output=True, timeout=30)
        self.assertTrue(r.stdout.decode("utf-8").startswith("v0.3 "), r.stderr)


if __name__ == "__main__":
    unittest.main()
