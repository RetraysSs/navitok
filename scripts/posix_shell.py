"""Find the POSIX shell Claude Code runs hook and statusline commands in.

Shared by `doctor.py` (the `shell` check) and `statusline.py` (running a wrapped
statusline command). Stdlib only, no subprocess: a lookup, not a probe.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def find_shell(which=shutil.which, env=None, nt=None):
    """Path of the POSIX shell Claude Code would run hook and statusline commands
    in, or None. On Windows that is Git Bash (hooks docs): CLAUDE_CODE_GIT_BASH_PATH,
    then sh/bash on PATH (never System32's bash.exe, which is WSL), then the
    bash.exe next to git.exe."""
    env = os.environ if env is None else env
    nt = (os.name == "nt") if nt is None else nt
    if not nt:
        return which("sh")
    cand = [env.get("CLAUDE_CODE_GIT_BASH_PATH"), which("sh"), which("bash")]
    git = which("git")
    if git:  # ...\Git\cmd\git.exe or ...\Git\mingw64\bin\git.exe
        for up in Path(git).parents:
            if up.name.lower() == "git":
                cand.append(str(up / "bin" / "bash.exe"))
                break
    for c in cand:
        if c and "system32" not in c.lower() and Path(c).is_file():
            return c
    return None
