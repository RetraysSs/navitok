"""Curses smoke test for scripts/watch.py (1.0.2 CI).

Starts the live panel in a pseudo-terminal, waits for the first frame, sends
`q` and checks that the panel quit cleanly in curses mode. `pty` and `curses`
exist on Linux and macOS only, so the test is skipped on Windows.
"""

import os
import select
import sys
import tempfile
import time
import unittest
from pathlib import Path

import _isolate  # noqa: E402,F401  (NAVITOK_HOME in a temp folder)

ROOT = Path(__file__).resolve().parent.parent
WATCH = ROOT / "scripts" / "watch.py"

try:
    import curses  # noqa: F401
    import pty
except ImportError:  # Windows
    pty = None


@unittest.skipIf(pty is None or os.name == "nt", "needs pty and curses (Linux, macOS)")
class CursesSmoke(unittest.TestCase):
    def test_panel_starts_in_a_pty_and_quits_on_q(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "watch.log"
            env = dict(os.environ, TERM="xterm-256color", LINES="24", COLUMNS="80")
            pid, fd = pty.fork()
            if pid == 0:  # child: become the panel
                try:
                    os.execve(sys.executable, [sys.executable, str(WATCH), "--project-dir", tmp,
                                               "--interval", "1", "--log", str(log)], env)
                finally:
                    os._exit(127)
            out = b""
            sent_q = False
            deadline = time.monotonic() + 20
            status = None
            try:
                while time.monotonic() < deadline:
                    ready, _, _ = select.select([fd], [], [], 0.2)
                    if ready:
                        try:
                            chunk = os.read(fd, 4096)
                        except OSError:  # EIO: the child closed the terminal
                            chunk = b""
                        out += chunk
                    if not sent_q and b"navitok" in out:
                        os.write(fd, b"q")
                        sent_q = True
                    done, status = os.waitpid(pid, os.WNOHANG)
                    if done:
                        break
                else:
                    os.kill(pid, 9)
                    os.waitpid(pid, 0)
                    self.fail(f"panel did not quit; output so far: {out[-500:]!r}")
            finally:
                os.close(fd)
            self.assertTrue(sent_q, f"no frame seen: {out[-500:]!r}")
            self.assertTrue(os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0, status)
            self.assertIn("mode=curses", log.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
