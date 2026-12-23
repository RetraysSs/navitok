"""navitok external usage (ROADMAP §4.3, §10.3).

Usage outside Claude Code on this machine (claude.ai, other machines) shows up
in the account-wide % but not in local transcripts. Per session:

    account_delta  = account_session_pct_end - account_session_pct_start
    local_delta    = weighted tokens of all local sessions x pct_per_token
    external_delta = max(0, account_delta - local_delta)

"All local sessions" are every Claude Code session on this machine in the same
time span (overlap.py), so a parallel session is not external. Records without
that count use the session's own tokens.

External usage is never counted as estimation error (calibrate.py uses
the session's own tokens only). Deterministic, stdlib only, never calls the model.

Assumptions (marked unstable in docs/data-sources.md):
- Token types are weighted by TOKEN_WEIGHTS before converting to %. The
  weights follow relative API prices; how plan limits really count tokens is
  not documented.
- pct_per_token is a low quantile of per-session account_delta / weighted
  tokens: external usage only ever raises that ratio, so the low end is the
  cleanest estimate of "Claude Code alone". It needs MIN_SESSIONS sessions;
  until then external usage is unknown (None), never zero.

  external.py report [--history PATH]   print the profile as JSON
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger  # noqa: E402
import usage_read  # noqa: E402

TOKEN_WEIGHTS = {"input": 1.0, "output": 5.0, "cache_read": 0.1, "cache_write": 1.25}
MIN_SESSIONS = 5          # §10.3: "first ~5 sessions"
RATIO_QUANTILE = 0.25
NO_OVERLAP_WEIGHT = 0.3   # a record whose parallel sessions could not be counted
WEEKLY_PER_SESSION = 0.15  # cold start; same seed as schedule.py
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def quantile(values, q, weights=None):
    """Linear-interpolated quantile of a non-empty list. With weights, each
    value sits at the middle of its share of the total weight; equal weights
    give the plain quantile."""
    values = list(values)
    pairs = sorted(zip(values, weights or [1.0] * len(values)))
    if not pairs:
        return None
    at, pos = [0.0], 0.0
    for (_, a), (_, b) in zip(pairs, pairs[1:]):
        pos += (a + b) / 2
        at.append(pos)
    target = q * pos
    for k in range(1, len(pairs)):
        if target <= at[k]:
            lo, hi = pairs[k - 1][0], pairs[k][0]
            return lo + (hi - lo) * (target - at[k - 1]) / (at[k] - at[k - 1])
    return pairs[-1][0]


def weighted_tokens(record):
    toks = record.get("local_tokens")
    if not isinstance(toks, dict):
        return None
    total = sum(TOKEN_WEIGHTS[k] * toks[k] for k in TOKEN_WEIGHTS if _num(toks.get(k)))
    return total if total > 0 else None


def _parts_delta(parts, key):
    s, e = f"account_{key}_pct_start", f"account_{key}_pct_end"
    total = 0.0
    for p in parts:
        if not (isinstance(p, dict) and _num(p.get(s)) and _num(p.get(e))) or p[e] < p[s]:
            return None
        total += p[e] - p[s]
    return total


def account_delta(record, key="session"):
    """Account-wide change over the session, or None. A record split into
    `parts` (a late baseline, or a window reset mid-session) sums its parts;
    parts win over the top-level fields because they were measured in one
    window each. A drop means a reset that the record does not explain, so
    the delta is unknown."""
    parts = record.get("parts")
    if isinstance(parts, list) and parts:
        d = _parts_delta(parts, key)
        if d is not None:
            return d
    s, e = f"account_{key}_pct_start", f"account_{key}_pct_end"
    if _num(record.get(s)) and _num(record.get(e)):
        d = record[e] - record[s]
        return float(d) if d >= 0 else None
    return None


def measured(record):
    """What the record's account % was measured over: its `parts` when every
    part has a reading and tokens (1.0.3: a late baseline or a mid-session
    reset), else [record]."""
    parts = record.get("parts")
    if (isinstance(parts, list) and parts and _parts_delta(parts, "session") is not None
            and all(isinstance(p.get("local_tokens"), dict) for p in parts)
            and any(weighted_tokens(p) for p in parts)):
        return parts
    return [record]


def _all_sessions(piece):
    """Weighted tokens of all local sessions in the span of a record or part
    (overlap.py), None when they are unknown."""
    machine = piece.get("machine_tokens")
    if not isinstance(machine, dict):
        return None
    return max(weighted_tokens(piece) or 0.0, weighted_tokens({"local_tokens": machine}) or 0.0)


def no_overlap_data(record):
    """True when parallel sessions could not be counted for this record (its
    transcripts are gone, or not read yet). It is still used, with its own
    tokens and NO_OVERLAP_WEIGHT, so an update never undoes what was learned.
    A record that states external_pct does not need the count."""
    return (not _num(record.get("external_pct"))
            and any("machine_tokens" in p and _all_sessions(p) is None for p in measured(record)))


def usage_pair(record):
    """(account session % delta, weighted tokens) measured over the same span,
    or (None, None). The tokens are those of all local sessions when they were
    counted (`machine_tokens`, overlap.py), else the session's own."""
    pieces = measured(record)
    if pieces is record.get("parts"):
        d = _parts_delta(pieces, "session")
    else:
        s, e = "account_session_pct_start", "account_session_pct_end"
        if not (_num(record.get(s)) and _num(record.get(e)) and record[e] >= record[s]):
            return None, None
        d = float(record[e] - record[s])
    total = 0.0
    for p in pieces:
        own = weighted_tokens(p)
        every = _all_sessions(p) if own is not None else None
        total += (own if every is None else every) or 0.0
    return d, total or None


def pct_per_token(records):
    """Fit % per weighted token, or None until MIN_SESSIONS usable sessions.
    A recorded external_pct is subtracted first (that session is clean).
    Records without overlap data count as sessions, but weigh less."""
    ratios = usage_ratios(records)
    if len(ratios) < MIN_SESSIONS:
        return None
    return quantile([x for x, _ in ratios], RATIO_QUANTILE, [w for _, w in ratios])


def usage_samples(records):
    """How many sessions the usage model (pct_per_token) can learn from (1.0.4)."""
    return len(usage_ratios(records))


def usage_skip(record):
    """Why the usage model cannot learn from this record, or None if it can."""
    if record.get("outlier") is True:
        return "flagged as an outlier"
    d, w = usage_pair(record)
    if d is not None and w is not None:
        return None
    if d is not None:
        return "no local tokens"
    missing = [k for k in ("start", "end") if not _num(record.get(f"account_session_pct_{k}"))]
    if missing:
        return f"no account % at the session {' and '.join(missing)}"
    return "account % fell during the session (window reset not captured)"


def usage_ratios(records):
    """[(% per weighted token, weight)] of every usable session record."""
    ratios = []
    for r in records:
        if usage_skip(r) is not None:
            continue
        d, w = usage_pair(r)
        if _num(r.get("external_pct")):
            d = max(0.0, d - r["external_pct"])
        ratios.append((d / w, NO_OVERLAP_WEIGHT if no_overlap_data(r) else 1.0))
    return ratios


def local_pct(record, ppt):
    """Local (this machine's Claude Code) session % of one record, or None."""
    w = weighted_tokens(record)
    if w is not None and ppt is not None:
        return w * ppt
    d = account_delta(record)
    if d is not None and _num(record.get("external_pct")):
        return max(0.0, d - record["external_pct"])
    return None


def session_external(record, ppt):
    """(external session %, explained) for one record: the account % that no
    local session explains. `explained` is True when the record states
    external_pct itself. (None, False) when unknown."""
    if _num(record.get("external_pct")):
        ext = float(record["external_pct"])
        if record.get("kind") == "external" and ppt is not None:
            # An observation: other local sessions may explain the rise (3b).
            ext = max(0.0, ext - (_all_sessions(record) or 0.0) * ppt)
        return ext, True
    if ppt is not None and any("machine_tokens" in p for p in measured(record)):
        d, w = usage_pair(record)
        return (None, False) if d is None or w is None else (max(0.0, d - w * ppt), False)
    d, loc = account_delta(record), local_pct(record, ppt)
    if d is None or loc is None or ppt is None:
        return None, False
    return max(0.0, d - loc), False


def other_local_pct(record, ppt):
    """Session % of the other Claude Code sessions on this machine during this one."""
    if ppt is None:
        return 0.0
    return ppt * sum((_all_sessions(p) or 0.0) - (weighted_tokens(p) or 0.0)
                     for p in measured(record) if _all_sessions(p) is not None)


def weekly_ratio(records, default=WEEKLY_PER_SESSION):
    """Weekly % per session % (sum of weekly deltas / sum of session deltas)."""
    s_sum = w_sum = 0.0
    n = 0
    for r in records:
        s, w = account_delta(r), account_delta(r, "weekly")
        if s is None or w is None or s <= 0:
            continue
        s_sum, w_sum, n = s_sum + s, w_sum + w, n + 1
    if n < MIN_SESSIONS or s_sum <= 0:
        return default, False
    return w_sum / s_sum, True


def _ts(record, key):
    return usage_read.parse_ts(record.get(key))


def _week_key(dt):
    y, w, _ = dt.isocalendar()
    return f"{y}-W{w:02d}"


def weekly_gaps(records):
    """[(previous record, record, weekly % rise)]: times between two consecutive
    records of one week in which the account's weekly % rose."""
    recs = sorted((r for r in records if _ts(r, "ts_end")), key=lambda r: r["ts_end"])
    out = []
    for prev, r in zip(recs, recs[1:]):
        a, b = prev.get("account_weekly_pct_end"), r.get("account_weekly_pct_start")
        start = _ts(r, "ts_start") or _ts(r, "ts_end")
        if _num(a) and _num(b) and b > a and _week_key(_ts(prev, "ts_end")) == _week_key(start):
            out.append((prev, r, b - a))
    return out


def profile(records, now=None, ratio=None):
    """External-usage profile (§10.3).

    per_weekday: mean / P80 of in-session external session % by weekday of the
      session start (UTC).
    weekly: per ISO week, external weekly % = in-session external x ratio, plus
      the weekly % that rose *between* consecutive records in the same week,
      minus what other local sessions used meanwhile. mean / P80 over weeks and
      this week's total so far. other_local: this week's use by other Claude
      Code sessions on this machine, which is not external.
    reserve_pct = max(0, P80 - this week so far) of external plus other local
      use, because both take from the same weekly limit.
    known is False (and the numbers None) until pct_per_token is calibrated.
    """
    now = now or datetime.now(timezone.utc)
    recs = sorted((r for r in records if _ts(r, "ts_end")), key=lambda r: r["ts_end"])
    ppt = pct_per_token(recs)
    if ratio is None:
        ratio, _ = weekly_ratio(recs)
    out = {"known": ppt is not None, "pct_per_token": ppt, "weekly_ratio": ratio,
           "per_weekday": {}, "weekly": None, "reserve_pct": None}
    if ppt is None:
        return out
    by_day = defaultdict(list)
    by_week, other = defaultdict(float), defaultdict(float)
    for r in recs:
        ext, _ = session_external(r, ppt)
        start = _ts(r, "ts_start") or _ts(r, "ts_end")
        if ext is not None:
            by_day[WEEKDAYS[start.weekday()]].append(ext)
            by_week[_week_key(start)] += ext * ratio
        other[_week_key(start)] += other_local_pct(r, ppt) * ratio
    for prev, r, rise in weekly_gaps(recs):
        week = _week_key(_ts(prev, "ts_end"))
        local = (weighted_tokens({"local_tokens": r.get("gap_machine_tokens")}) or 0.0) * ppt * ratio
        by_week[week] += max(0.0, rise - local)
        other[week] += min(rise, local)
    out["per_weekday"] = {d: {"n": len(v), "mean": round(sum(v) / len(v), 2),
                              "p80": round(quantile(v, 0.8), 2)}
                          for d, v in ((d, by_day[d]) for d in WEEKDAYS) if v}
    weeks = list(by_week.values())
    this_week = by_week.get(_week_key(now), 0.0)
    if weeks:
        p80 = quantile(weeks, 0.8)
        both = {w: by_week[w] + other[w] for w in set(by_week) | set(other)}
        out["weekly"] = {"n_weeks": len(weeks), "mean": round(sum(weeks) / len(weeks), 2),
                         "p80": round(p80, 2), "this_week": round(this_week, 2),
                         "other_local": round(other.get(_week_key(now), 0.0), 2)}
        out["reserve_pct"] = round(max(0.0, quantile(both.values(), 0.8) - both.get(_week_key(now), 0.0)), 2)
    return out


def main(argv=None):
    import argparse
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="navitok external usage profile")
    sub = ap.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("report")
    rp.add_argument("--history", default=None, help="history.jsonl (default .navitok/history.jsonl)")
    args = ap.parse_args(argv)
    records = ledger.read_all(args.history)
    if args.history is None:  # this project: count parallel sessions as calibration does
        import overlap
        records = overlap.fill(ledger.default_path().parent, records, budget_s=60.0) if records else records
    print(json.dumps(profile(records), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
