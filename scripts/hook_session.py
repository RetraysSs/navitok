"""Session recorder hooks: SessionStart / Stop / SessionEnd.

Reads the hook JSON from stdin. It records only when the project already has
a `.navitok/` directory, so navitok never creates files in projects the user
has not set up. It is always silent: no stdout, exit 0, even on errors.
SessionStart stdout would be added to Claude's context, and Stop exit 2
would block Claude from stopping.

  start  save a start snapshot (account-wide % + local tokens so far)
  stop   refresh the "latest" snapshot (runs after every response)
  end    combine start + latest into one ledger record and append it.
         SessionEnd has a ~1.5 s budget, so the transcript is not re-read here.

On start, sessions left over without a SessionEnd (crash, kill, window
closed) are flushed as records with ended_cleanly=false.

1.0.3: SessionStart runs before the statusline has drawn, so its account
reading is usually the previous session's snapshot. A start reading from a
5-hour window that has already reset is dropped. Every Stop with a fresh
reading extends a "segment" (fresh reading + token totals at that moment);
the first one is the late baseline when the start reading is missing or from
another window, and a window reset mid-session opens a new segment. The
segments become the record's `parts`, so the session still yields a usage
pair for calibration. Records with no tokens and no tasks are not written.

1.0.5: when the window resets, the statusline keeps the old window's last
reading (usage_snapshot_prev.json, with the session's token count at that
moment). It closes the old window's segment, and it is the end value when
the end reading comes from a later window than the last segment.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import external  # noqa: E402
import ledger  # noqa: E402
import usage_read  # noqa: E402

STATE_DIR = "sessions"
SNAPSHOT_FILE = "usage_snapshot.json"  # written by the statusline (v0.8)


def _now():
    return datetime.now(timezone.utc)


def _navitok_dir(payload):
    cwd = payload.get("cwd") or os.getcwd()
    d = Path(cwd) / ".navitok"
    return d if d.is_dir() else None


def _state_path(nav, session_id):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session_id or "unknown")[:100]
    return nav / STATE_DIR / f"{safe}.json"


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def plan_tasks(nav):
    """{task id: compact task} from plan.json, or {} (no plan / unreadable)."""
    data = _read_json(nav / "plan.json")
    out = {}
    if not isinstance(data, dict):
        return out
    for rel in data.get("releases") or []:
        for t in (rel.get("tasks") or []) if isinstance(rel, dict) else []:
            if isinstance(t, dict) and t.get("id"):
                sc = t.get("scope") if isinstance(t.get("scope"), dict) else {}
                out[t["id"]] = {"release": rel.get("id"), "status": t.get("status", "todo"),
                                "type": t.get("type"), "size": t.get("size"), "files": t.get("files"),
                                "est_pct": t.get("est_pct"),
                                # Graphify's predicted scope, kept next to the actuals so
                                # calibration can learn a scope correction later (v0.12).
                                "files_predicted": sc.get("files"), "lines_predicted": sc.get("lines")}
    return out


def finished_tasks(before, after):
    """Ledger tasks for plan tasks that became done during the session (§10.5).
    Per-task actuals are unknown here: calibrate.py apportions the session."""
    out = []
    for tid, t in after.items():
        if t["status"] == "done" and (before.get(tid) or {}).get("status") != "done":
            est = t.get("est_pct")
            out.append({"id": tid, "release": t["release"], "type": t["type"], "size": t["size"],
                        "files": t["files"], "files_predicted": t.get("files_predicted"),
                        "lines_predicted": t.get("lines_predicted"), "est_pct": est if isinstance(est, list) and len(est) == 2 else None,
                        "actual_pct": None, "max_step_pct": None})
    return out


def snapshot(payload, nav, now=None, cache_path=None, read_tokens=True):
    now = now or _now()
    reading = usage_read.account_usage(nav / SNAPSHOT_FILE, cache_path, now=now)
    tokens = None
    if read_tokens and payload.get("transcript_path"):
        tokens = usage_read.transcript_tokens(payload["transcript_path"])
    effort = payload.get("effort")
    return {
        "ts": usage_read.iso(now),
        "account": reading,
        "tokens": tokens["tokens"] if tokens else None,
        "by_model": {m: sum(v.values()) for m, v in tokens["by_model"].items()} if tokens else None,
        "model": payload.get("model") if isinstance(payload.get("model"), str) else None,
        "effort": effort.get("level") if isinstance(effort, dict) else (effort if isinstance(effort, str) else None),
    }


def _diff_tokens(end, start):
    if end is None:
        return None
    start = start or {}
    return {k: max(0, (end.get(k) or 0) - (start.get(k) or 0)) for k in ledger.TOKEN_KEYS}


def _diff_models(end, start):
    if not end:
        return None
    start = start or {}
    out = {m: max(0, v - start.get(m, 0)) for m, v in end.items()}
    return {m: v for m, v in out.items() if v} or None


def _pct(reading, key):
    return reading.get(key) if reading else None


RESET_TOLERANCE_S = 300  # resets_at of one window may jitter by a few seconds
START_MAX_AGE_S = 900    # an older SessionStart reading is not a start value (1.0.3)


def _fresh(reading):
    return (bool(reading) and not reading.get("stale") and not reading.get("expired")
            and isinstance(reading.get("session_pct"), (int, float)))


def _same_window(a, b):
    """True when readings a (earlier) and b (later) are in one 5-hour window."""
    ra, rb = usage_read.parse_ts(a.get("session_resets_at")), usage_read.parse_ts(b.get("session_resets_at"))
    if ra and rb:
        return abs((ra - rb).total_seconds()) <= RESET_TOLERANCE_S
    pa, pb = a.get("session_pct"), b.get("session_pct")
    return isinstance(pa, (int, float)) and isinstance(pb, (int, float)) and pb >= pa


def _point(snap):
    return {"ts": snap.get("ts"), "account": snap.get("account"), "tokens": snap.get("tokens")}


def track_segments(state, snap):
    """Extend or open a measured segment with this Stop's snapshot."""
    acc = snap.get("account")
    if not _fresh(acc) or snap.get("tokens") is None:
        return
    segs = state.setdefault("segments", [])
    if segs and _same_window(segs[-1]["last"]["account"], acc):
        segs[-1]["last"] = _point(snap)
        return
    if not segs:
        start = state.get("start") or {}
        sa = start.get("account")
        if (sa and isinstance(sa.get("session_pct"), (int, float)) and start.get("tokens") is not None
                and _same_window(sa, acc)):
            segs.append({"start": _point(start), "last": _point(snap), "from_start": True})
            return
    segs.append({"start": _point(snap), "last": _point(snap)})


def previous_point(nav, session_id, now=None):
    """The previous 5-hour window's last statusline reading (1.0.5) as a
    segment point, when this session saw it and its token count is known."""
    prev = usage_read.read_previous(nav / usage_read.PREV_FILE, now)
    if (not prev or prev["session_id"] != session_id or prev["tokens"] is None
            or not isinstance(prev["reading"].get("session_pct"), (int, float))):
        return None
    return {"ts": prev["ts"], "account": prev["reading"], "tokens": prev["tokens"]}


def _later(a, b):
    ta, tb = usage_read.parse_ts(a.get("ts")), usage_read.parse_ts(b.get("ts"))
    return bool(ta and tb and ta > tb)


def close_previous_window(state, point):
    """Extend the old window's segment up to its last reading, which the
    statusline kept when the window reset. Without it the segment ends at the
    last Stop before the reset, and a session that ended before the reset and
    was read after it had no end value at all (v1.0.4). True if it changed."""
    if point is None:
        return False
    segs = state.get("segments") or []
    if segs:
        last = segs[-1]["last"]
        if _same_window(last["account"], point["account"]) and _later(point, last):
            segs[-1]["last"] = point
            return True
        return False
    start = state.get("start") or {}
    sa = start.get("account")
    if (sa and isinstance(sa.get("session_pct"), (int, float)) and start.get("tokens") is not None
            and _same_window(sa, point["account"]) and _later(point, start)):
        state["segments"] = [{"start": _point(start), "last": point, "from_start": True}]
        return True
    return False


def end_for_window(state, end_reading):
    """(end reading, note). When the end reading is from a later window than the
    last measured segment, that segment's last reading is the end value."""
    segs = state.get("segments") or []
    if not segs or not end_reading:
        return end_reading, None
    last = segs[-1]["last"]
    if _same_window(last["account"], end_reading):
        return end_reading, None
    return last["account"], f"end: last reading before the window reset ({last.get('ts')})"


def build_parts(state):
    """The segments as ledger `parts`, or None when they add nothing (one
    segment that starts at the session start)."""
    segs = state.get("segments") or []
    if not segs or (len(segs) == 1 and segs[0].get("from_start")):
        return None
    parts = []
    for seg in segs:
        a, b = seg["start"], seg["last"]
        parts.append({"ts_start": a.get("ts"), "ts_end": b.get("ts"),
                      "account_session_pct_start": _pct(a.get("account"), "session_pct"),
                      "account_session_pct_end": _pct(b.get("account"), "session_pct"),
                      "account_weekly_pct_start": _pct(a.get("account"), "weekly_pct"),
                      "account_weekly_pct_end": _pct(b.get("account"), "weekly_pct"),
                      "local_tokens": _diff_tokens(b.get("tokens"), a.get("tokens"))})
    return parts


def is_empty(record):
    """No tokens and no finished tasks: nothing to learn (e.g. a resume that
    was closed straight away)."""
    toks = record.get("local_tokens")
    no_tokens = not isinstance(toks, dict) or not any(toks.get(k) for k in ledger.TOKEN_KEYS)
    return no_tokens and not record.get("tasks")


def _append(record, nav):
    """Append a session record. An empty one is dropped, unless the account %
    rose meanwhile: with no local tokens that rise is external usage, so it is
    kept as an observation (kind "external", external_pct = the rise). It has
    no tokens and no tasks, so it never counts as a learned session."""
    if is_empty(record):
        rise = external.account_delta(record)
        if not rise:
            return
        record["kind"] = "external"
        record["external_pct"] = rise
        record["notes"] = "; ".join(x for x in ("external-usage observation: no local tokens",
                                                record.get("notes")) if x)
    ledger.append(record, nav / "history.jsonl")


def build_record(state, end_reading=None, ended_cleanly=True, reason=None, ts_end=None, tasks=None,
                 end_note=None):
    start = state.get("start") or {}
    last = state.get("last") or start
    # Never reuse the start reading as the end reading: that would fake a 0 delta.
    end_account = end_reading or (state["last"].get("account") if state.get("last") else None)
    start_account = start.get("account")
    models = _diff_models(last.get("by_model"), start.get("by_model"))
    model = start.get("model") or (max(models, key=models.get) if models else None)
    notes = []
    for label, r in (("start", start_account), ("end", end_account)):
        if label == "start" and start.get("dropped"):
            notes.append(f"start: {start['dropped']}")
        elif label == "end" and end_note:
            notes.append(end_note)
        elif r is None:
            notes.append(f"{label}: no account reading")
        elif r.get("stale"):
            notes.append(f"{label}: account reading from {r['source']} is stale (age {r['age_s']}s)")
    parts = build_parts(state)
    if parts:
        notes.append("late baseline" if len(parts) == 1 else f"window reset: {len(parts)} parts")
    if reason:
        notes.append(f"end reason: {reason}")
    sources = {r["source"] for r in (start_account, end_account) if r}
    return ledger.new_record(
        ts_start=start.get("ts") or last.get("ts"),
        ts_end=ts_end or last.get("ts"),
        session_id=state.get("session_id"),
        model=model,
        effort=last.get("effort") or start.get("effort"),
        source=sources.pop() if len(sources) == 1 else "transcript",
        account_session_pct_start=_pct(start_account, "session_pct"),
        account_session_pct_end=_pct(end_account, "session_pct"),
        account_weekly_pct_start=_pct(start_account, "weekly_pct"),
        account_weekly_pct_end=_pct(end_account, "weekly_pct"),
        local_tokens=_diff_tokens(last.get("tokens"), start.get("tokens")),
        local_tokens_by_model=models,
        ended_cleanly=ended_cleanly,
        release=(tasks or [{}])[0].get("release"),
        tasks=[{k: v for k, v in t.items() if k != "release"} for t in tasks or []],
        helpers=state.get("helpers") or [],
        notes="; ".join(notes),
        **({"parts": parts} if parts else {}),
    )


def helpers_for(project_dir):
    """Helpers a session ran with, for calibration groups (v0.11). Local stat only;
    a failure never breaks the hook, it just records no helper."""
    try:
        from integrations import graphify
        return [graphify.HELPER] if graphify.present(project_dir) else []
    except Exception:
        return []


def on_start(payload, nav, now=None, cache_path=None):
    session_id = payload.get("session_id")
    # Flush sessions that never got a SessionEnd.
    for stale in sorted((nav / STATE_DIR).glob("*.json")) if (nav / STATE_DIR).is_dir() else []:
        state = _read_json(stale)
        if state and state.get("session_id") != session_id and state.get("start"):
            close_previous_window(state, previous_point(nav, state.get("session_id"), now))
            end, note = end_for_window(state, (state.get("last") or {}).get("account"))
            _append(build_record(state, end, ended_cleanly=False, reason="no SessionEnd", end_note=note), nav)
        if not state or state.get("session_id") != session_id:
            stale.unlink(missing_ok=True)
    path = _state_path(nav, session_id)
    if _read_json(path):  # resume/compact of a live session: keep the original start
        return
    start = snapshot(payload, nav, now, cache_path)
    acc = start["account"]
    if acc and acc.get("expired"):
        # From a 5-hour window that has reset since: not a start value.
        start["account"] = None
        start["dropped"] = "account reading from an expired window"
    elif acc and (acc.get("age_s") is None or acc["age_s"] > START_MAX_AGE_S):
        # Older than 15 min: usage between it and now (e.g. claude.ai) would be
        # charged to this session. The first fresh reading becomes the baseline.
        start["account"] = None
        start["dropped"] = f"account reading from {acc['source']} older than 15 min (age {acc.get('age_s')}s)"
    _write_json(path, {"session_id": session_id,
                       "start": start,
                       "helpers": helpers_for(nav.parent),
                       "plan_tasks": plan_tasks(nav)})


def start_from_transcript(payload, snap):
    """Start snapshot for a session whose SessionStart was skipped because
    `.navitok/` did not exist yet (e.g. `/navitok:plan` created it mid-session).
    The transcript holds the whole session, so the start is its first message
    with zero tokens, not this Stop's totals (which would record 0 tokens).
    The account reading at that time is unknown, so it is left out."""
    tokens = usage_read.transcript_tokens(payload["transcript_path"]) if payload.get("transcript_path") else None
    if not tokens:
        return snap
    return {"ts": tokens.get("first_ts") or snap["ts"], "account": None,
            "tokens": {k: 0 for k in ledger.TOKEN_KEYS}, "by_model": {},
            "model": snap.get("model"), "effort": snap.get("effort"), "from_transcript": True}


def on_stop(payload, nav, now=None, cache_path=None):
    path = _state_path(nav, payload.get("session_id"))
    state = _read_json(path) or {"session_id": payload.get("session_id")}
    snap = snapshot(payload, nav, now, cache_path)
    if "start" not in state:
        state["start"] = start_from_transcript(payload, snap)
    state.setdefault("helpers", helpers_for(nav.parent))
    state["last"] = snap
    close_previous_window(state, previous_point(nav, state["session_id"], now))
    track_segments(state, snap)
    _write_json(path, state)


def on_end(payload, nav, now=None, cache_path=None):
    path = _state_path(nav, payload.get("session_id"))
    state = _read_json(path)
    if not state or not state.get("start"):
        return
    now = now or _now()
    end_reading = usage_read.account_usage(nav / SNAPSHOT_FILE, cache_path, now=now)
    close_previous_window(state, previous_point(nav, state.get("session_id"), now))
    end_reading, note = end_for_window(state, end_reading)
    tasks = finished_tasks(state.get("plan_tasks") or {}, plan_tasks(nav))
    _append(build_record(state, end_reading, reason=payload.get("reason"), ts_end=usage_read.iso(now),
                         tasks=tasks, end_note=note), nav)
    path.unlink(missing_ok=True)


HANDLERS = {"start": on_start, "stop": on_stop, "end": on_end}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        handler = HANDLERS[argv[0]]
        # Claude Code sends UTF-8. Do not rely on sys.stdin's encoding: on Windows it
        # is the ANSI code page (e.g. cp1254), which garbles non-ASCII paths.
        raw = sys.stdin.buffer.read() if hasattr(sys.stdin, "buffer") else sys.stdin.read().encode("utf-8")
        payload = json.loads(raw.decode("utf-8-sig", errors="replace") or "{}")
        nav = _navitok_dir(payload)
        if nav:
            handler(payload, nav)
    except Exception as exc:  # never block the session; log it for /navitok:setup (1.0.4)
        import errlog
        nav = locals().get("nav")
        errlog.record((argv or ["?"])[0], exc, nav.parent if nav else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
