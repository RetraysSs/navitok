"""navitok output trimming: the trimmer behind `scripts/run.py`.

For output longer than `max_lines`, `trim_text` keeps:

  - the first `head` lines (the command's own header),
  - every error-looking line, with `context` lines after it, and whole
    Python tracebacks,
  - the last `tail` lines (summaries such as "Ran 244 tests ... FAILED"),
  - repeated lines collapsed to one plus a count.

`save_log` writes the full output to `.navitok/logs/`, and `marked` adds the
line that names it.

Until 1.0.7 a PostToolUse hook also trimmed every long Bash output. Measured on
real use, 85% of what it trimmed were deliberate reads (`cat`, `git diff`),
where it saved nothing (docs/data-sources.md), so 1.0.8 removed it.

Stdlib only, local files only.

  trim_output.py file PATH [--max-lines N]   trim a text file to stdout (manual check)
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULTS = {"max_lines": 120, "head": 10, "tail": 40, "context": 3, "keep_logs": 20}
LOG_DIR = "logs"
ERROR = re.compile(
    r"(error|exception|traceback|fail(ed|ure)?|fatal|panic|assert|denied|not found|"
    r"cannot|could not|unable to|segmentation fault|exit code [1-9]|\bE\s{2,}|^E\s)",
    re.I)
_NUM = re.compile(r"\d+")


# --- trimming (pure) ------------------------------------------------------------

def _collapse(lines):
    """Collapse runs of lines that are equal after masking numbers (progress bars,
    '.....' rows, repeated warnings). Keeps the first and last of a run."""
    out, i = [], 0
    while i < len(lines):
        j = i
        key = _NUM.sub("#", lines[i]).strip()
        while j + 1 < len(lines) and _NUM.sub("#", lines[j + 1]).strip() == key:
            j += 1
        run = j - i + 1
        if run >= 3:
            out += [lines[i], f"  [... {run - 2} similar lines ...]", lines[j]]
        else:
            out += lines[i:j + 1]
        i = j + 1
    return out


def _keep_mask(lines, opt):
    n = len(lines)
    keep = [False] * n
    for k in range(min(opt["head"], n)):
        keep[k] = True
    for k in range(max(0, n - opt["tail"]), n):
        keep[k] = True
    in_tb = False
    for k, line in enumerate(lines):
        if line.startswith("Traceback (most recent call last)"):
            in_tb = True
        if in_tb:
            keep[k] = True
            # A traceback ends at its first unindented line after the header.
            if not line.startswith((" ", "\t", "Traceback")) and line.strip():
                in_tb = False
            continue
        if ERROR.search(line):
            for c in range(max(0, k - 1), min(n, k + 1 + opt["context"])):
                keep[c] = True
    return keep


def trim_text(text, opt):
    """Return (trimmed text, original line count, kept line count), or None when
    the text is short enough to leave alone."""
    lines = (text or "").splitlines()
    if len(lines) <= opt["max_lines"]:
        return None
    lines = _collapse(lines)
    keep = _keep_mask(lines, opt)
    out, gap = [], 0
    for line, k in zip(lines, keep):
        if k:
            if gap:
                out.append(f"  [... {gap} lines omitted ...]")
                gap = 0
            out.append(line)
        else:
            gap += 1
    if gap:
        out.append(f"  [... {gap} lines omitted ...]")
    return "\n".join(out), len((text or "").splitlines()), len(out)


# --- full log and marker ------------------------------------------------------------

def save_log(project_dir, cmd, stdout, stderr, opt, tag="bash", now=None):
    """Write the full output to .navitok/logs/ and rotate old logs. Returns the path."""
    now = now or datetime.now(timezone.utc)
    logs = Path(project_dir) / ".navitok" / LOG_DIR
    logs.mkdir(parents=True, exist_ok=True)
    tid = re.sub(r"[^A-Za-z0-9_-]", "_", str(tag or "bash"))[:40]
    path = logs / f"{now.strftime('%Y%m%dT%H%M%SZ')}-{tid}.log"
    body = [f"$ {cmd}", "", "--- stdout ---", stdout or "", "--- stderr ---", stderr or ""]
    path.write_text("\n".join(body), encoding="utf-8")
    old = sorted(logs.glob("*.log"))
    for p in old[:max(0, len(old) - opt["keep_logs"])]:
        p.unlink(missing_ok=True)
    return path


def shown_path(log, project_dir):
    """The log path as shown in the marker: relative to the project when possible."""
    try:
        return log.resolve().relative_to(Path(project_dir).resolve()).as_posix()
    except ValueError:
        return str(log)


def marked(key, res, opt, shown):
    """One trimmed stream with its marker line on top."""
    text, before, after = res
    return (f"[navitok: {key} trimmed {before} -> {after} lines; errors and the last "
            f"{opt['tail']} lines kept; full output: {shown}]\n{text}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["file"] and len(argv) >= 2:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        opt = dict(DEFAULTS)
        if "--max-lines" in argv:
            opt["max_lines"] = int(argv[argv.index("--max-lines") + 1])
        res = trim_text(Path(argv[1]).read_text(encoding="utf-8", errors="replace"), opt)
        print(res[0] if res else Path(argv[1]).read_text(encoding="utf-8", errors="replace"))
        return 0
    print(__doc__.strip().splitlines()[-1].strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
