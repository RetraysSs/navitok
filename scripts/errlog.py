"""navitok hook error log (1.0.4). One file for every project.

Hooks never block a session, so a failure used to be written to the project's
.navitok/hook-errors.log, where nobody looked. Now every hook writes one line
to ~/.navitok/errors.log:

    2026-12-01T10:00:00Z [prompt] v1.0.7 C:/work/app (.navitok/plan.json): PlanError: ...

that is: the hook, the version of the navitok that ran (two can be installed at
once), the project folder and, when one is at fault, the file ("stdin" is the
hook's payload).

`/navitok:status` and the statusline show a one-line warning while the log has
entries newer than the last `/navitok:setup check`, which lists them and marks
them seen (~/.navitok/errors.seen holds the newest seen timestamp).

The file is kept small: past MAX_BYTES it is cut to the newest KEEP_LINES.
Every function here swallows its own errors: logging must never break a hook,
and reading must never blank the statusline. Stdlib only, local files only.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

LOG_NAME = "errors.log"
SEEN_NAME = "errors.seen"
MAX_BYTES = 256 * 1024
KEEP_LINES = 200
MAX_MSG = 500


def home_dir():
    """~/.navitok, or $NAVITOK_HOME (used by the tests, so they never touch the real home)."""
    env = os.environ.get("NAVITOK_HOME")
    return Path(env) if env else Path(os.path.expanduser("~")) / ".navitok"


def log_path(home=None):
    return Path(home or home_dir()) / LOG_NAME


def _iso(now=None):
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def version():
    """The running navitok's version from its own plugin.json, or "?"."""
    try:
        manifest = Path(__file__).resolve().parent.parent / ".claude-plugin" / "plugin.json"
        return str(json.loads(manifest.read_text(encoding="utf-8"))["version"])
    except Exception:
        return "?"


def _slashes(path):
    return str(path).replace("\\", "/")


def record(source, exc, project=None, home=None, now=None, file=None, note="", once=False):
    """Append one line for a hook failure. Never raises. Without `project` the
    session's project folder is named; `file` defaults to the exception's own
    `filename`. `once`: skip it while the same line is already unseen."""
    try:
        path = log_path(home)
        path.parent.mkdir(parents=True, exist_ok=True)
        where = _slashes(project or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
        file = _slashes(file or getattr(exc, "filename", None) or "")
        if file.startswith(where.rstrip("/") + "/"):
            file = file[len(where.rstrip("/")) + 1:]
        msg = " ".join(str(exc).split())[:MAX_MSG] + (f" {note}" if note else "")
        text = f"[{source}] v{version()} {where}{f' ({file})' if file else ''}: {type(exc).__name__}: {msg}"
        if once and any(ln[21:] == text for ln in unseen(home)):
            return
        line = f"{_iso(now)} {text}\n"
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(line)
        if path.stat().st_size > MAX_BYTES:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            tmp = path.with_name(LOG_NAME + ".tmp")
            tmp.write_text("".join(lines[-KEEP_LINES:]), encoding="utf-8", newline="\n")
            os.replace(tmp, path)
    except Exception:
        pass


def entries(home=None):
    """All log lines, oldest first ([] when there is no log)."""
    try:
        return log_path(home).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def _seen(home):
    try:
        return (Path(home or home_dir()) / SEEN_NAME).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def unseen(home=None):
    """Log lines newer than the last mark_seen(), oldest first. Cheap when
    nothing changed: the log is read only if it is newer than the marker."""
    try:
        base = Path(home or home_dir())
        log = base / LOG_NAME
        if not log.is_file():
            return []
        marker = base / SEEN_NAME
        if marker.is_file() and log.stat().st_mtime <= marker.stat().st_mtime:
            return []
        seen = _seen(base)
        return [ln for ln in entries(base) if ln[:20] > seen]
    except Exception:
        return []


def mark_seen(home=None):
    """Record the newest log timestamp as seen. Writes only when the log has lines."""
    try:
        lines = entries(home)
        if not lines:
            return
        path = Path(home or home_dir()) / SEEN_NAME
        path.write_text(lines[-1][:20] + "\n", encoding="utf-8", newline="\n")
    except Exception:
        pass


def warning(home=None):
    """'⚠ 2 hook errors: /navitok:setup check' while unseen errors exist, else ''."""
    n = len(unseen(home))
    if not n:
        return ""
    return f"⚠ {n} hook error{'s' if n != 1 else ''}: /navitok:setup check"
