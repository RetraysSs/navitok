"""navitok: tokens of all Claude Code sessions on this machine (field-report Sprint 3b).

The account % rises with every session that runs at the same time, in any
project. A record's own tokens explain only their part of the rise, so
`pct_per_token` and external usage need the tokens of all local sessions in the
same time span.

They are summed from Claude Code's transcripts at the next SessionStart (and by
`calibrate.py update`), never in Stop or SessionEnd:

- Only files changed since the span began are opened. Transcripts are appended
  in time order, so the start of the span is found by binary search and older
  messages are not read.
- A message copied into another transcript (resume, fork) counts once.
- Work stops after `budget_s` (a span being read gets as long again). Newest
  spans come first; the rest waits for the next start or `/navitok:status`.
- `.navitok/machine_tokens.json` keeps the sums, because Claude Code deletes old
  transcripts. It holds time spans and token sums only, never the names of other
  projects or sessions. history.jsonl is not changed.
- A span whose own session is missing from the transcripts is stored as null.
  That record has no overlap data: it is still used, with its own tokens and
  less weight (external.no_overlap_data).

  overlap.py span START END      print the sums for one span (ISO-8601 times)

The transcript format is internal to Claude Code (unstable, docs/data-sources.md).
Without a transcript folder, records are used with their own tokens only.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import external  # noqa: E402
import hookio  # noqa: E402
import ledger  # noqa: E402
import usage_read  # noqa: E402

SUMS_FILE = "machine_tokens.json"
SCHEMA = 1
HOOK_BUDGET_S = 2.0
MARGIN = timedelta(minutes=10)  # transcripts are only roughly in time order
BLOCK = 1 << 16                 # stop the binary search below this many bytes
OWN_MIN = 0.9                   # less than this share of the own tokens found: transcripts are gone


def projects_dir():
    """Where Claude Code keeps transcripts: $CLAUDE_CONFIG_DIR/projects, else ~/.claude/projects."""
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path(os.path.expanduser("~")) / ".claude") / "projects"


# --- one span -----------------------------------------------------------------------

def _response(line):
    """(time, message id, usage) of an API response line, or None."""
    if b'"usage"' not in line:
        return None
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    msg = rec.get("message") if isinstance(rec, dict) and rec.get("type") == "assistant" else None
    if not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
        return None
    ts = usage_read.parse_ts(rec.get("timestamp"))
    return (ts, msg.get("id") or rec.get("uuid"), msg["usage"]) if ts else None


def seek_time(f, size, when):
    """Offset of a line at or before the first response after `when` - MARGIN."""
    when -= MARGIN
    lo, hi = 0, size
    while hi - lo > BLOCK:
        mid = (lo + hi) // 2
        f.seek(mid)
        f.readline()  # the rest of a line
        found = None
        while found is None and f.tell() < hi:
            pos = f.tell()
            found = _response(f.readline())
        if found is not None and found[0] < when:
            lo = pos
        else:
            hi = mid
    return lo


def _files(root):
    """[(path, mtime, size)] of every transcript, subagents included."""
    out = []
    for path in Path(root).rglob("*.jsonl"):
        try:
            st = path.stat()
        except OSError:
            continue
        out.append((path, st.st_mtime, st.st_size))
    return out


def span_tokens(root, start, end, files=None, deadline=None):
    """Token sums of all sessions with start <= response time <= end, or None
    when `deadline` (time.monotonic) passed first."""
    totals = {name: 0 for name, _ in usage_read.TOKEN_FIELDS}
    seen = set()
    for path, mtime, size in _files(root) if files is None else files:
        if mtime < start.timestamp() - 1:
            continue
        if deadline is not None and time.monotonic() >= deadline:
            return None
        try:
            with open(path, "rb") as f:
                f.seek(seek_time(f, size, start))
                for line in f:
                    r = _response(line)
                    if r is None:
                        continue
                    ts, mid, usage = r
                    if ts > end + MARGIN:
                        break
                    if not start <= ts <= end or mid in seen:
                        continue
                    seen.add(mid)
                    for name, field in usage_read.TOKEN_FIELDS:
                        v = usage.get(field)
                        if isinstance(v, int) and not isinstance(v, bool):
                            totals[name] += v
        except OSError:
            continue
    return totals


# --- all records of a project -----------------------------------------------------------

def _key(start, end):
    return f"{start}|{end}"


def _wanted(records):
    """{span key: (start, end, own weighted tokens)}: what each record measured,
    and the gaps between records in which the weekly % rose."""
    out = {}

    def add(start, end, own):
        a, b = usage_read.parse_ts(start), usage_read.parse_ts(end)
        if a and b and a <= b:
            out[_key(start, end)] = (a, b, own)

    for r in records:
        for piece in external.measured(r):
            if "machine_tokens" not in piece:
                add(piece.get("ts_start"), piece.get("ts_end"), external.weighted_tokens(piece) or 0.0)
    for prev, r, _ in external.weekly_gaps(records):
        add(prev["ts_end"], r["ts_start"], 0.0)
    return out


def _load(nav):
    data = hookio.load_json(Path(nav) / SUMS_FILE)
    spans = data.get("spans") if isinstance(data, dict) else None
    return dict(spans) if isinstance(spans, dict) else {}


def _save(nav, spans):
    path = Path(nav) / SUMS_FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"schema": SCHEMA, "spans": spans}, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _attach(records, sums):
    """Copies of the records with `machine_tokens` on what they measured (None:
    no overlap data) and `gap_machine_tokens` where a gap before them was summed."""
    def with_sum(piece):
        if "machine_tokens" in piece:
            return piece
        return dict(piece, machine_tokens=sums.get(_key(piece.get("ts_start"), piece.get("ts_end"))))

    gaps = {id(r): sums.get(_key(prev["ts_end"], r["ts_start"])) for prev, r, _ in external.weekly_gaps(records)}
    out = []
    for r in records:
        pieces = external.measured(r)
        new = dict(r, parts=[with_sum(p) for p in pieces]) if pieces is r.get("parts") else with_sum(r)
        if gaps.get(id(r)):
            new = dict(new, gap_machine_tokens=gaps[id(r)])
        out.append(new)
    return out


def fill(nav, records, root=None, budget_s=HOOK_BUDGET_S):
    """The records with the tokens of all local sessions attached. Sums that
    are missing are read from the transcripts, newest span first."""
    root = Path(root) if root else projects_dir()
    wanted, known = _wanted(records), _load(nav)
    sums = {k: known[k] for k in wanted if k in known}
    if root.is_dir():
        begun = time.monotonic()
        deadline, hard = begun + budget_s, begun + 2 * budget_s  # no new span; stop inside one
        todo = sorted((k for k in wanted if k not in sums), key=lambda k: wanted[k][1], reverse=True)
        files = _files(root) if todo and budget_s > 0 else []
        for key in todo:
            if time.monotonic() >= deadline:
                break
            start, end, own = wanted[key]
            found = span_tokens(root, start, end, files, hard)
            if found is None:
                break
            complete = (external.weighted_tokens({"local_tokens": found}) or 0.0) >= OWN_MIN * own
            sums[key] = found if complete else None
    if sums != known:
        _save(nav, sums)
    return _attach(records, sums) if sums or root.is_dir() else records


def pending(nav, records, root=None):
    """How many spans still wait for their sums (no time left, see fill)."""
    if not (Path(root) if root else projects_dir()).is_dir():
        return 0
    known = _load(nav)
    return sum(1 for k in _wanted(records) if k not in known)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="tokens of all local Claude Code sessions in a time span")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("span")
    sp.add_argument("start")
    sp.add_argument("end")
    sp.add_argument("--projects-dir", default=None)
    args = ap.parse_args(argv)
    start, end = usage_read.parse_ts(args.start), usage_read.parse_ts(args.end)
    if not start or not end:
        print("overlap: START and END must be ISO-8601 times", file=sys.stderr)
        return 2
    print(json.dumps(span_tokens(args.projects_dir or projects_dir(), start, end)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
