"""Tolerant JSON readers for the hooks (1.0.7).

A hook reads JSON from stdin (its payload) and from files under .navitok/.
Damaged JSON must not cost a session record, and must not go unnoticed:

  read_payload(source)  the hook's payload. Damaged JSON is logged, then
                        recovered when the only fault is unescaped backslashes
                        (a Windows path pasted into hand-built JSON), else
                        replaced by {"cwd": <project>}. Never raises.
  load_json(path)       a JSON file, or None when it is missing or damaged. A
                        damaged file is logged, but only inside a hook: the
                        statusline and the CLI read the same files, and a log
                        line per refresh would bury the first one.

read_payload() remembers the hook and its project, so later log lines can name
them (see errlog.py for the format). JSON is only ever written with json.dump.
Stdlib only, local files only.
"""

from __future__ import annotations

import json
import os
import re
import sys

_context = None  # (hook, project dir) once read_payload ran
_LONE = re.compile(r'\\(["\\])|\\')


def _object(text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"expected a JSON object, got {type(data).__name__}")
    return data


def _recover(text):
    """The payload read with every lone backslash taken literally, or None.
    Only for text that is not valid JSON, so real escapes are never changed."""
    try:
        return _object(_LONE.sub(lambda m: m.group(0) if m.group(1) else "\\\\", text))
    except ValueError:
        return None


def default_project():
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def read_payload(source, stdin=None):
    global _context
    stdin = stdin or sys.stdin
    # Claude Code sends UTF-8. Do not rely on sys.stdin's encoding: on Windows it
    # is the ANSI code page (e.g. cp1254), which garbles non-ASCII paths.
    raw = stdin.buffer.read() if hasattr(stdin, "buffer") else stdin.read().encode("utf-8")
    text = raw.decode("utf-8-sig", errors="replace") or "{}"
    error, note = None, ""
    try:
        payload = _object(text)
    except ValueError as exc:
        error, payload = exc, _recover(text)
        if payload is not None:
            note = "(recovered)"
        else:
            payload = {"cwd": default_project()}
    _context = (source, payload.get("cwd") or default_project())
    if error is not None:
        import errlog
        errlog.record(source, error, _context[1], file="stdin", note=note)
    return payload


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return None
    except ValueError as exc:
        if _context:
            import errlog
            errlog.record(_context[0], exc, _context[1], file=path, once=True)
        return None
