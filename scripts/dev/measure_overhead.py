"""Measure navitok's own token overhead from Claude Code transcripts (1.0.5).

A developer tool, not part of the plugin's runtime. Read only: it prints
numbers and counts, never prompt text, code, file paths or project names, so
its output can go into public docs.

  python scripts/dev/measure_overhead.py [TRANSCRIPT.jsonl ...]
      [--projects-dir ~/.claude/projects] [--exclude SUBSTRING ...]

With no transcripts given, it reads every `*.jsonl` directly under each
folder of --projects-dir. --exclude skips paths containing a substring (e.g.
the navitok repository's own folder, whose sessions only mention the scripts).

Per item it reports how often it ran, the context it added (tokens that every
later call re-reads), and the re-read of the next API call. Almost every token
is a cache read of the existing context, so an extra round trip costs about
the whole current context. For the fit check it also sums, per session, the
extra round trips (fit checks alone in their API call) as a share of all the
session's tokens.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
from pathlib import Path

SCRIPTS = [
    ("fit check", re.compile(r"handoff\.py\"?\s+fit")),
    ("calibrate status", re.compile(r"calibrate\.py\"?\s+status")),
    ("schedule recompute", re.compile(r"schedule\.py\"?\s+recompute")),
    ("schedule show", re.compile(r"schedule\.py\"?\s+show")),
    ("handoff write", re.compile(r"handoff\.py\"?\s+write")),
    ("plan price", re.compile(r"plan\.py\"?\s+price")),
    ("plan render", re.compile(r"plan\.py\"?\s+render")),
    ("plan config", re.compile(r"plan\.py\"?\s+config")),
    ("doctor check", re.compile(r"doctor\.py\"?\s+check")),
]
COMMAND = re.compile(r"<command-name>/?navitok:(\w+)</command-name>")
SKILL_FILE = re.compile(r"skills[\\/]navitok[\\/]SKILL\.md$")


def total_in(u):
    return (u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
            + u.get("cache_creation_input_tokens", 0))


def load(path):
    rows = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _text(content):
    if isinstance(content, str):
        return content
    return " ".join(c.get("text", "") for c in content or [] if isinstance(c, dict) and c.get("type") == "text")


def _result_len(content):
    if isinstance(content, list):
        content = " ".join(x.get("text", "") for x in content if isinstance(x, dict))
    return len(content or "")


def _is_prompt(row):
    msg = row.get("message") or {}
    if row.get("type") != "user" or row.get("isMeta"):
        return False
    content = msg.get("content")
    if isinstance(content, list) and not any(isinstance(c, dict) and c.get("type") == "text" for c in content):
        return False
    return "<command-" not in _text(content)[:400]


def analyse(rows):
    """Events and per-session fit-check totals for one transcript."""
    calls, index = [], {}          # [row_idx, usage, n_tool_uses, has_fit]
    events = []                    # (row_idx, kind, tool_use_id)
    results = {}
    for i, row in enumerate(rows):
        msg = row.get("message") or {}
        if row.get("type") == "assistant" and isinstance(msg.get("usage"), dict):
            mid = msg.get("id")
            if mid not in index:
                index[mid] = len(calls)
                calls.append([i, msg["usage"], 0, False])
            call = calls[index[mid]]
            call[1] = msg["usage"]
            for c in msg.get("content") or []:
                if not isinstance(c, dict) or c.get("type") != "tool_use":
                    continue
                call[2] += 1
                inp = c.get("input") or {}
                name = c.get("name")
                if name in ("Bash", "PowerShell"):
                    cmd = inp.get("command", "")
                    for kind, pat in SCRIPTS:
                        if pat.search(cmd):
                            events.append((i, kind, c.get("id")))
                            call[3] = call[3] or kind == "fit check"
                            break
                elif name == "Read" and SKILL_FILE.search(inp.get("file_path", "")):
                    events.append((i, "SKILL.md load", c.get("id")))
                elif name == "Skill" and "navitok" in json.dumps(inp):
                    events.append((i, "SKILL.md load", c.get("id")))
        elif row.get("type") == "user":
            content = msg.get("content")
            m = COMMAND.search(_text(content))
            if m:
                events.append((i, "/navitok:" + m.group(1), None))
            if isinstance(content, list):
                for c in content:
                    if isinstance(c, dict) and c.get("type") == "tool_result":
                        results[c.get("tool_use_id")] = _result_len(c.get("content"))

    out = []
    rows_of = [c[0] for c in calls]
    for i, kind, tid in events:
        before = [k for k, r in enumerate(rows_of) if r <= i]
        after = [k for k, r in enumerate(rows_of) if r > i]
        if not after:
            continue
        if kind.startswith("/navitok:"):
            end = next((j for j in range(i + 1, len(rows)) if _is_prompt(rows[j])), len(rows))
            turn = [calls[k][1] for k in after if rows_of[k] < end]
            if not turn:
                continue
            first_in = total_in(turn[0])
            out.append({"kind": kind, "calls": len(turn),
                        "output": sum(u.get("output_tokens", 0) for u in turn),
                        "processed": sum(total_in(u) for u in turn),
                        # growth within the turn: a first message would otherwise count the system prompt
                        "ctx_added": total_in(turn[-1]) + turn[-1].get("output_tokens", 0) - first_in})
        else:
            k0, k1 = (before[-1] if before else after[0]), after[0]
            if k0 == k1:
                continue
            u0, u1 = calls[k0][1], calls[k1][1]
            out.append({"kind": kind, "result_chars": results.get(tid),
                        "ctx_added": total_in(u1) - total_in(u0), "reread": total_in(u1),
                        "alone": calls[k0][2] == 1})

    fit_calls = [k for k, c in enumerate(calls) if c[3]]
    session = None
    if fit_calls:
        extra = sum(total_in(calls[k + 1][1]) + calls[k][1].get("output_tokens", 0)
                    for k in fit_calls if k + 1 < len(calls) and calls[k][2] == 1)
        everything = sum(total_in(c[1]) + c[1].get("output_tokens", 0) for c in calls)
        session = {"fit_checks": len(fit_calls), "extra_tokens": extra,
                   "session_tokens": everything, "share": extra / everything if everything else 0.0}
    return out, session


def _spread(values):
    values = [v for v in values if v is not None]
    if not values:
        return "-"
    return f"{int(statistics.median(values)):,} ({min(values):,}-{max(values):,})"


def report(paths):
    events, sessions = [], []
    for p in paths:
        evs, sess = analyse(load(p))
        events += evs
        if sess:
            sessions.append(sess)
    lines = [f"Transcripts: {len(paths)}", "",
             "| Item | Uses | Extra API calls | Context added (tokens) | Next call re-reads / turn processes |",
             "|---|---|---|---|---|"]
    for kind in sorted({e["kind"] for e in events}):
        evs = [e for e in events if e["kind"] == kind]
        if kind.startswith("/navitok:"):
            lines.append(f"| `{kind}` | {len(evs)} | {_spread([e['calls'] for e in evs])} | "
                         f"{_spread([e['ctx_added'] for e in evs])} | {_spread([e['processed'] for e in evs])} |")
        else:
            alone = sum(1 for e in evs if e["alone"])
            lines.append(f"| {kind} | {len(evs)} | 1 ({alone} of {len(evs)} alone in their call) | "
                         f"{_spread([e['ctx_added'] for e in evs])} | {_spread([e['reread'] for e in evs])} |")
    if sessions:
        lines += ["", "Fit checks per session (extra round trips as a share of the session's tokens):"]
        for s in sorted(sessions, key=lambda s: s["fit_checks"]):
            lines.append(f"- {s['fit_checks']} checks: {s['extra_tokens']:,} of {s['session_tokens']:,} "
                         f"tokens = {s['share']:.1%}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("transcripts", nargs="*")
    ap.add_argument("--projects-dir", default=os.path.join(os.path.expanduser("~"), ".claude", "projects"))
    ap.add_argument("--exclude", action="append", default=[])
    args = ap.parse_args(argv)
    paths = args.transcripts or sorted(str(p) for p in Path(args.projects_dir).glob("*/*.jsonl"))
    paths = [p for p in paths if not any(x in p for x in args.exclude)]
    print(report(paths))
    return 0


if __name__ == "__main__":
    sys.exit(main())
