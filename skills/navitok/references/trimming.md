# navitok: trimmed test and build output (read when `run_wrapper` is on)

If `.navitok/config.json` has `"run_wrapper": true` (or an object with overrides, e.g. `{"max_lines": 120, "head": 10, "tail": 40, "context": 3, "keep_logs": 20}`), run **tests and builds** through the wrapper:

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/run.py" -- python -m unittest discover -s tests
```

(`python3` where that is the working interpreter.) Several arguments after `--` run without a shell; a single quoted argument runs in the shell (pipes, `&&`).

Output longer than `max_lines` comes back trimmed: the first lines, every error-looking line with context, whole tracebacks and the last lines, with repeats collapsed. The first line names the full log in `.navitok/logs/`. When the trimmed output is not enough, read the part you need from that log instead of running the command again. The exit code is the command's own, so read success or failure from it as usual.

Do not use the wrapper for commands you run to read something (`cat`, `sed -n`, `grep`, `git diff`): trimming those saves nothing, because the missing lines are read again. Do not use it for interactive or long-running commands either: it shows nothing until the command ends.

Never turn `run_wrapper` on without the user's approval. The old `trim_output` setting does nothing.
