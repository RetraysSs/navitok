"""navitok calibration (ROADMAP v0.7, §10.1).

Learns from history.jsonl. Deterministic, stdlib only, never calls the model.

- Estimation error is computed on LOCAL usage only (external.py). Usage
  outside Claude Code never counts as error.
- Per-task actuals are rarely known (manual records and hooks see only the
  session). A session's local % is split across its tasks in proportion to
  their estimate midpoints, then normalised to a size-S, Pro, <=3-file task
  so it can be compared with the cold-start table.
- Outlier guard: sessions with missing data, debugging spirals or large
  unexplained external usage are flagged, down-weighted and not counted in n.
- Weights: recent sessions weigh more (half-life HALF_LIFE records); records
  whose model or plan differs from the latest one are down-weighted, and so
  are records without overlap data (external.no_overlap_data).
- sigma_rel is the weighted standard deviation of the relative error,
  (local actual - estimate midpoint) / estimate midpoint, per session. In
  points, one long session would outweigh all others. Small sessions weigh
  less: a reading is only good to +-1 point, which is a large share of them.
- Threshold (§10.1): 90 while n < 5, else 100 - max_step x (1.5 + 2 sigma_rel),
  clamped to [90, 98]. The session % is measured while you work, so only the
  step still running at the threshold can overrun, by its own error.
  Confidence: min(100, 5n) x (1 - min(1, sigma_rel)).

  calibrate.py update [--project-dir DIR]   write .navitok/calibration.json
  calibrate.py report --history PATH        print the calibration as JSON
  calibrate.py status [--project-dir DIR]   /navitok:status text
  calibrate.py hook                          SessionStart: update, silent
"""

from __future__ import annotations

import json
import math
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import estimate  # noqa: E402
import external  # noqa: E402
import hookio  # noqa: E402
import ledger  # noqa: E402
import overlap  # noqa: E402
import usage_read  # noqa: E402

SCHEMA = 1
CALIBRATION_FILE = "calibration.json"
MIN_N = 5               # §10.1
MIN_TYPE_SAMPLES = 3    # a type needs this many task samples to replace the cold start
HALF_LIFE = 10.0        # records
CHANGE_WEIGHT = 0.3     # model or plan differs from the latest record
OUTLIER_WEIGHT = 0.2
MAX_STEP_WINDOW = 10    # "last N sessions"
SPIRAL_FACTOR = 2.0     # local actual > 2x the summed upper estimates
SPIRAL_MIN_PCT = 3.0
EXTERNAL_OUTLIER_PCT = 5.0
THRESHOLD_MIN, THRESHOLD_MAX = 90.0, 98.0
SIZE_HALF_PCT = 4.0     # a session estimated at 4% weighs half as much as a long one
CLI_BUDGET_S = 60.0     # reading transcripts outside a hook (overlap.py)


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _r(x, nd=2):
    return None if x is None else round(float(x), nd)


def _wstats(pairs):
    """Weighted mean and standard deviation of [(value, weight)]."""
    pairs = [(v, w) for v, w in pairs if w > 0]
    tw = sum(w for _, w in pairs)
    if not pairs or tw <= 0:
        return None, None
    mean = sum(v * w for v, w in pairs) / tw
    var = sum(w * (v - mean) ** 2 for v, w in pairs) / tw
    return mean, math.sqrt(var)


def size_factor(task, plan):
    size = str(task.get("size") or "").upper()
    files = task.get("files", task.get("files_touched"))
    try:
        ff = estimate.files_factor(files)
    except estimate.EstimateError:
        ff = 1.0
    try:
        pm = estimate.PLANS[estimate.normalize_plan(plan)]
    except estimate.EstimateError:
        pm = 1.0
    return estimate.SIZE.get(size, estimate.SIZE[estimate.UNKNOWN_SIZE]) * ff * pm


def _priced_tasks(record):
    return [t for t in record.get("tasks") or []
            if isinstance(t.get("est_pct"), list) and len(t["est_pct"]) == 2
            and all(_num(x) for x in t["est_pct"])]


def session_rows(records, ppt):
    """One row per record: local actual, estimate, error, outlier reasons."""
    rows = []
    for r in records:
        tasks = _priced_tasks(r)
        est_mid = sum((t["est_pct"][0] + t["est_pct"][1]) / 2 for t in tasks)
        est_hi = sum(t["est_pct"][1] for t in tasks)
        local = external.local_pct(r, ppt)
        ext, explained = external.session_external(r, ppt)
        reasons = []
        if r.get("outlier") is True:
            reasons.append("flagged")
        if local is None or not tasks:
            reasons.append("missing data")
        else:
            if local > SPIRAL_FACTOR * est_hi and local > SPIRAL_MIN_PCT:
                reasons.append("debugging spiral")
        blind = external.no_overlap_data(r)  # the rise may be a parallel session: no outlier
        if ext is not None and not explained and not blind and ext > max(EXTERNAL_OUTLIER_PCT, 2 * (local or 0)):
            reasons.append("large unexplained external usage")
        rows.append({"record": r, "tasks": tasks, "ts_end": r.get("ts_end"),
                     "model": r.get("model"), "plan": r.get("plan"),
                     "group": estimate.helper_group(r.get("helpers")),
                     "local_pct": local, "external_pct": ext, "est_mid": est_mid,
                     "error": None if local is None or not tasks else local - est_mid,
                     "outlier": reasons, "no_overlap": blind})
    return rows


def task_skip(row, ppt):
    """Why a session row does not count for task estimates, or None if it does."""
    r = row["record"]
    if row["error"] is not None:
        return ", ".join(row["outlier"]) or None
    if not r.get("tasks"):
        if r.get("uncredited_tasks"):
            return "finished tasks not credited (another session was open)"
        if r.get("ended_cleanly") is False:
            return "no finished task recorded (the session was closed without SessionEnd)"
        return "no finished task recorded"
    if not row["tasks"]:
        return "finished tasks have no estimate"
    if external.weighted_tokens(r) is None:
        return "no local tokens"
    return f"waiting for the usage model (needs {external.MIN_SESSIONS} usable sessions)"


def _overlap_label(row):
    if row["no_overlap"]:
        return "no overlap data"
    return "counted" if any("machine_tokens" in p for p in external.measured(row["record"])) else None


def _count(reasons):
    """{reason: how many}, most frequent first, without None."""
    return dict(Counter(x for x in reasons if x).most_common())


def _weights(rows):
    """Recency x model/plan change x outlier weight, newest record first."""
    ordered = sorted(rows, key=lambda x: x["ts_end"] or "", reverse=True)
    ref = next((x for x in ordered if x["error"] is not None), ordered[0] if ordered else None)
    for i, row in enumerate(ordered):
        w = 0.5 ** (i / HALF_LIFE)
        if ref is not None and ((row["model"] and ref["model"] and row["model"] != ref["model"])
                                or (row["plan"] and ref["plan"] and row["plan"] != ref["plan"])):
            w *= CHANGE_WEIGHT
        if row["outlier"]:
            w *= OUTLIER_WEIGHT
        if row["no_overlap"]:
            w *= external.NO_OVERLAP_WEIGHT
        row["weight"] = w
    return ordered


def _size_weight(est_mid):
    """Inverse variance of a relative error whose reading is off by about 1
    point: near 0 for a 1% session, near 1 from 15% on."""
    return est_mid ** 2 / (est_mid ** 2 + SIZE_HALF_PCT ** 2)


def threshold_from(n, max_step, sigma_rel):
    if n < MIN_N or max_step is None or sigma_rel is None:
        return THRESHOLD_MIN
    t = 100.0 - max_step * (1.5 + 2.0 * sigma_rel)
    return min(THRESHOLD_MAX, max(THRESHOLD_MIN, t))


def confidence_from(n, sigma_rel):
    if sigma_rel is None:
        return 0
    return round(min(100, n * 5) * (1 - min(1.0, sigma_rel)))


def calibrate(records, now=None, unreadable=0):
    """Pure. Return the calibration dict (§10.1, §10.3). `unreadable` is the
    number of history lines that could not be read, kept for the status text."""
    now = now or datetime.now(timezone.utc)
    records = [r for r in records if r.get("ts_end")]
    # kind "external" records (1.0.3) are observations of usage elsewhere, not
    # sessions: they feed the weekly ratio and the external profile only.
    sessions = [r for r in records if r.get("kind") != "external"]
    ppt = external.pct_per_token(sessions)
    ratio, ratio_learned = external.weekly_ratio(records)
    rows = _weights(session_rows(sessions, ppt))
    data = [x for x in rows if x["error"] is not None]
    clean = [x for x in data if not x["outlier"]]
    n = len(clean)
    _, sigma = _wstats([(x["error"] / x["est_mid"], x["weight"] * _size_weight(x["est_mid"]))
                        for x in data if x["est_mid"] > 0])

    # max_step: a recorded per-task max step if any, else the largest
    # apportioned task actual (a task is an upper bound on one step).
    steps = []
    by_type = {}
    for x in sorted(clean, key=lambda x: x["ts_end"] or "", reverse=True)[:MAX_STEP_WINDOW]:
        recorded = [t["max_step_pct"] for t in x["tasks"] if _num(t.get("max_step_pct"))]
        steps.extend(recorded)
        if not recorded and x["est_mid"] > 0:
            steps.extend(x["local_pct"] * ((t["est_pct"][0] + t["est_pct"][1]) / 2) / x["est_mid"]
                         for t in x["tasks"])
    for x in data:
        if x["est_mid"] <= 0:
            continue
        group = by_type.setdefault(x["group"], {})
        for t in x["tasks"]:
            actual = t.get("actual_pct")
            if not _num(actual):
                actual = x["local_pct"] * ((t["est_pct"][0] + t["est_pct"][1]) / 2) / x["est_mid"]
            ttype = str(t.get("type") or "").lower() or "unknown"
            base = actual / size_factor(t, x["plan"])
            group.setdefault(ttype, []).append((base, x["weight"]))
    max_step = max(steps) if steps else None
    threshold = threshold_from(n, max_step, sigma)
    conf = confidence_from(n, sigma) if n else 0

    # Per-type ranges are learned per helper group (v0.11): sessions helped by
    # Graphify never price unhelped tasks, and vice versa. Each group needs
    # MIN_N clean sessions of its own.
    groups = {}
    for g in sorted(set(by_type) | {x["group"] for x in clean} | {estimate.PLAIN_GROUP}):
        n_g = sum(1 for x in clean if x["group"] == g)
        types_g = {}
        for ttype, pairs in sorted(by_type.get(g, {}).items()):
            mean, std = _wstats(pairs)
            entry = {"n": len(pairs), "mean": _r(mean), "std": _r(std), "est_pct": None}
            if n_g >= MIN_N and len(pairs) >= MIN_TYPE_SAMPLES and mean is not None:
                lo = max(0.05, min(mean - std, 0.7 * mean))
                hi = max(mean + 1.5 * std, 1.3 * mean, lo + 0.1)
                entry["est_pct"] = [_r(lo), _r(hi)]
            types_g[ttype] = entry
        groups[g] = {"n": n_g, "learned": n_g >= MIN_N, "types": types_g}
    types = groups[estimate.PLAIN_GROUP]["types"]

    prof = external.profile(records, now=now, ratio=ratio)
    return {
        "schema": SCHEMA,
        "computed_at": usage_read.iso(now),
        "n": n,
        "n_records": len(sessions),
        "n_external": len(records) - len(sessions),
        "n_usage": external.usage_samples(sessions),
        "n_no_overlap": sum(1 for x in rows if x["no_overlap"]),
        "skipped": {"usage": _count(external.usage_skip(r) for r in sessions),
                    "tasks": _count(task_skip(x, ppt) for x in rows),
                    "unreadable": unreadable},
        "learned": n >= MIN_N,
        "pct_per_token": ppt,
        "token_weights": external.TOKEN_WEIGHTS,
        "weekly_per_session": _r(ratio, 4),
        "weekly_per_session_learned": ratio_learned,
        "sigma_rel": _r(sigma, 3),
        "max_step": _r(max_step),
        "threshold": _r(threshold),
        "confidence": conf,
        "types": types,
        "helper_groups": groups,
        "external": prof,
        "sessions": [{"ts_end": x["ts_end"], "release": x["record"].get("release"),
                      "local_pct": _r(x["local_pct"]), "external_pct": _r(x["external_pct"]),
                      "est_mid": _r(x["est_mid"]), "error": _r(x["error"]), "group": x["group"],
                      "weight": _r(x["weight"], 3), "outlier": x["outlier"],
                      "overlap": _overlap_label(x)}
                     for x in sorted(rows, key=lambda x: x["ts_end"] or "")],
    }


# --- files ----------------------------------------------------------------------

def _nav(project_dir):
    return Path(project_dir) / ".navitok"


def load(project_dir="."):
    data = hookio.load_json(_nav(project_dir) / CALIBRATION_FILE)
    return data if isinstance(data, dict) else None


def update(project_dir=".", now=None, transcripts=None, budget_s=overlap.HOOK_BUDGET_S):
    nav = _nav(project_dir)
    records, problems = ledger.read_all(nav / "history.jsonl", with_errors=True)
    counted = overlap.fill(nav, records, root=transcripts, budget_s=budget_s) if records else records
    cal = calibrate(counted, now, unreadable=len(problems))
    cal["spans_pending"] = overlap.pending(nav, records, root=transcripts)
    tmp = nav / (CALIBRATION_FILE + ".tmp")
    tmp.write_text(json.dumps(cal, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, nav / CALIBRATION_FILE)
    return cal


# --- /navitok:status --------------------------------------------------------------

def _f(x, unit="%"):
    return "unknown" if x is None else f"{float(x):.1f}".rstrip("0").rstrip(".") + unit


def counters(cal):
    """'usage model 2/5 · task estimates 0/5' (1.0.4): the two things calibration
    learns, each needing its own sessions. The usage model (% per token) needs
    sessions with token data and an account reading at both ends; task
    estimates also need finished, estimated tasks and the usage model, so until
    it has its sessions there is only one number to show (1.0.6)."""
    u = min(int(cal.get("n_usage") or 0), external.MIN_SESSIONS)
    if u < external.MIN_SESSIONS:
        return f"task estimates: waiting for the usage model {u}/{external.MIN_SESSIONS}"
    t = min(int(cal.get("n") or 0), MIN_N)
    return f"usage model {u}/{external.MIN_SESSIONS} · task estimates {t}/{MIN_N}"


def skipped_lines(cal):
    """Status lines that say why session records are not used, or []."""
    skipped = cal.get("skipped") if isinstance(cal.get("skipped"), dict) else {}
    lines = []
    for key, label in (("usage", "the usage model"), ("tasks", "task estimates")):
        reasons = skipped.get(key) or {}
        if reasons:
            why = ", ".join(f"{n}× {reason}" for reason, n in reasons.items())
            lines.append(f"- Not used for {label}: {sum(reasons.values())} of "
                         f"{cal.get('n_records', 0)} sessions ({why})")
    blind = cal.get("n_no_overlap")
    if blind:
        lines.append(f"- {blind} of {cal.get('n_records', 0)} sessions have no overlap data (their transcripts are "
                     "gone or not read yet): used with their own tokens and less weight")
    bad = skipped.get("unreadable")
    if bad:
        lines.append(f"- {bad} unreadable line{'' if bad == 1 else 's'} in history.jsonl skipped")
    return lines


def reading_note(sched):
    """Why the session % may be old, worded for the user (1.0.4), or ''.
    "Stale" only means older than usage_read.MAX_AGE_S: normal at session start
    and whenever the statusline has not rendered for a while."""
    if not sched.get("usage_stale"):
        return ""
    return (f" (last reading is over {usage_read.MAX_AGE_S // 60} min old: it refreshes "
            "while the statusline runs, or give a /usage reading)")


def status_text(project_dir="."):
    import plan as planmod
    import handoff
    nav = _nav(project_dir)
    cal = load(project_dir) or {}
    try:
        sched = json.loads((nav / "schedule.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sched = {}
    cfg = planmod.load_config(project_dir)
    threshold = sched.get("threshold") if _num(sched.get("threshold")) else planmod.threshold_for(cfg)
    used = (sched.get("session") or {}).get("used_pct")
    stale = reading_note(sched)
    left = None if used is None else max(0.0, threshold - used)
    lines = ["navitok status",
             f"- Session: {_f(used)} used, {_f(left)} left before the {_f(threshold)} threshold{stale}"]
    n = cal.get("n", 0)
    if cal.get("learned"):
        rel = cal.get("sigma_rel")
        spread = f"±{rel * 100:.0f}% of the estimate" if _num(rel) else "unknown"
        lines.append(f"- Calibration: {n} learned sessions, confidence {cal.get('confidence')}/100, "
                     f"error spread {spread}, largest step {_f(cal.get('max_step'))}")
    else:
        lines.append(f"- Calibration: cold start ({counters(cal)}), "
                     f"threshold fixed at 90%, confidence {cal.get('confidence', 0)}/100")
    lines.extend(skipped_lines(cal))
    week = sched.get("week") or {}
    ext = cal.get("external") or {}
    if ext.get("known") and ext.get("weekly"):
        wk = ext["weekly"]
        lines.append(f"- Week: {_f(week.get('used_pct'))} used; external usage this week "
                     f"{_f(wk['this_week'])} (typical week P80 {_f(wk['p80'])}), "
                     f"other Claude Code sessions here {_f(wk.get('other_local'))}, "
                     f"{_f(ext.get('reserve_pct'))} reserved for both")
    else:
        lines.append(f"- Week: {_f(week.get('used_pct'))} used; external usage unknown "
                     f"(needs {external.MIN_SESSIONS} sessions with token data)")
    try:
        _, plan = planmod._load_plan(project_dir)
        rel, task, idx = handoff.next_task(plan)
    except (OSError, ValueError, planmod.PlanError):
        rel = task = None
    if rel is None:
        lines.append("- Next: no plan, or every release is done")
    else:
        fits = sched.get("fits_today")
        verdict = {True: "fits this session", False: "does not fit this session",
                   None: "fit unknown"}[fits if fits in (True, False) else None]
        rng = sched.get("current_remaining_pct") or rel.get("est_pct") or [0, 0]
        nxt = f", next task {task['id']} {task.get('title', '')}" if task else ""
        lines.append(f"- Next release: {rel['id']} {rel.get('title', '')}, "
                     f"{_f(rng[0], '')}–{_f(rng[1])} left, {verdict}{nxt}")
    import errlog
    warn = errlog.warning()
    if warn:
        lines.append(f"- {warn} (hooks never block; the log is ~/.navitok/{errlog.LOG_NAME})")
    return "\n".join(lines)


# --- CLI ----------------------------------------------------------------------------

def hook_main(stdin=None):
    """SessionStart: refresh calibration.json. Silent, never fails."""
    try:
        payload = hookio.read_payload("calibrate", stdin)
        project = payload.get("cwd") or os.getcwd()
        if (_nav(project) / "history.jsonl").is_file():
            update(project)
    except Exception as exc:  # never block the session; log it for /navitok:setup (1.0.4)
        import errlog
        errlog.record("calibrate", exc, locals().get("project"))
    return 0


def main(argv=None):
    import argparse
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="navitok calibration")
    sub = ap.add_subparsers(dest="cmd", required=True)
    up = sub.add_parser("update")
    st = sub.add_parser("status")
    for p in (up, st):
        p.add_argument("--project-dir", default=".")
    rp = sub.add_parser("report")
    rp.add_argument("--history", required=True)
    rp.add_argument("--summary", action="store_true", help="omit the per-session rows")
    sub.add_parser("hook")
    args = ap.parse_args(argv)
    if args.cmd == "hook":
        return hook_main()
    try:
        if args.cmd == "update":
            cal = update(args.project_dir, budget_s=CLI_BUDGET_S)
            print(f"Calibrated from {cal['n_records']} records: n={cal['n']}, "
                  f"threshold {cal['threshold']}%, confidence {cal['confidence']}")
        elif args.cmd == "report":
            cal = calibrate(ledger.read_all(args.history))
            if args.summary:
                cal.pop("sessions")
            print(json.dumps(cal, indent=2, ensure_ascii=False))
        else:
            if (load(args.project_dir) or {}).get("spans_pending"):
                update(args.project_dir, budget_s=CLI_BUDGET_S)
            print(status_text(args.project_dir))
        return 0
    except OSError as exc:
        print(f"calibrate: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
