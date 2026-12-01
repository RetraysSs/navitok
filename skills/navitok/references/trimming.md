# navitok: output trimming (read when `trim_output` is on)

If `.navitok/config.json` has `"trim_output": true` (or `{"enabled": true, "max_lines": 120, "head": 10, "tail": 40, "context": 3, "keep_logs": 20}`), long Bash output reaches you trimmed: the first lines, every error-looking line with context, whole tracebacks and the last lines, with repeats collapsed. The first line names the full log in `.navitok/logs/`. When a trimmed result is not enough, read that log (ideally only the part you need) instead of re-running the command. Never turn trimming on without the user's approval (`/navitok:setup` offers it).

The hook only trims commands that **succeed**: a command that exits non-zero reaches you untrimmed, because Claude Code fires `PostToolUseFailure` for it and that event cannot replace output. So **when `trim_output` is on, run tests and builds through the wrapper**:

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/run.py" -- python -m unittest discover -s tests
```

(`python3` where that is the working interpreter.) Several arguments after `--` run without a shell; a single quoted argument runs in the shell (pipes, `&&`). The wrapper prints the same trimmed output with the same marker line, saves the full output to `.navitok/logs/`, and exits with the command's real exit code, so read success or failure from the exit code as usual. Use it only for commands whose output you read when they finish, not for interactive or long-running ones (it shows nothing until the command ends).
