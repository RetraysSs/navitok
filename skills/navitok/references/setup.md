# navitok: setup, statusline and panel (read on `/navitok:setup` or when asked)

Run scripts from the project root with `python3`, or `python` where `python3` is missing or does not run. Keep the path in quotes.

## Setup

For `/navitok:setup`, or when the user asks what navitok can use:

1. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py" check` in the project root and show the table as is. It is read-only, except that it marks the hook errors it lists as seen (`~/.navitok/errors.seen`). If the **Recording health** row lists hook errors, show them and suggest opening an issue if they repeat.
2. If `.navitok/config.json` is missing, or the user wants to change it, ask the wizard questions in one go, and offer these choices:
   - **plan:** `pro`, `max5x`, `max20x` or `api`;
   - **mode:** `strict` (never start a release that does not fit) or `flex`;
   - **statusline:** wanted or not. It shows session left at zero tokens and gives the fit check its fresh usage reading. An existing statusline is wrapped, never replaced;
   - **output trimming:** on or off (off by default). Explain both paths: the hook trims long output of commands that **succeed**, with nothing to do; tests and builds must go through `scripts/run.py -- CMD ...`, because Claude Code does not run `PostToolUse` for commands that exit non-zero. The full output is kept in `.navitok/logs/`.
3. Run `doctor.py wizard --plan <plan> --mode <mode> --statusline on|off --trim on|off` with the answers, and show its output. It writes only `.navitok/config.json`.
4. **Never install or configure anything yourself.** The table and the wizard show commands: plugin installs, `uv tool install graphifyy`, `statusline.py setup --apply`. Run one only after the user explicitly approves that command, and show what it will change first (for the statusline, the `setup` output without `--apply`).
5. Run `doctor.py check` again at the end, and suggest `/navitok:plan` if there is no plan yet.

## Statusline

navitok can show one line in Claude Code's statusline at zero token cost, e.g. `v0.3 ▓▓▓░░ 62% · fits · week 31% (ext 8%) · conf 40`. It also gives navitok fresh account-wide usage: the statusline receives the live 5-hour and weekly %, and saves them to `.navitok/usage_snapshot.json` for the hooks.

Set it up **only when the user asks for it**, and change their settings **only after they approve the exact change**:

1. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/statusline.py" setup`. It writes nothing. It shows the current and the new `statusLine` value of `~/.claude/settings.json`. An existing statusline is wrapped (its output stays first), never replaced.
2. Show that to the user and ask whether to apply it.
3. Only on an explicit yes, run the same command with `--apply`. It keeps a backup (`settings.json.navitok-backup`).
4. To undo: `statusline.py remove` to show the change, then `remove --apply` after approval. This restores the user's own command.

Since 1.0.2 the command runs a small launcher, `~/.navitok/navitok-statusline.py`. `setup --apply` writes it, and the SessionStart hook keeps it pointed at the current plugin version, so plugin updates no longer break the statusline. If a SessionStart line says the setting still points at another navitok version, tell the user once and offer `/navitok:setup`: the same `setup` command shows the switch, and `--apply` runs only after approval. On Windows the statusline needs Git Bash, like the hooks.

## Terminal panel

For a live full-screen view in a second terminal (zero tokens, local files only), tell the user to run, from the project root:

`python3 "<plugin path>/scripts/watch.py"` (`python` on Windows), `q` to quit. `--interval S` sets the refresh (default 5 s), and `--once` prints a single frame.

Give them the real path: `${CLAUDE_PLUGIN_ROOT}` expanded. Suggest an alias such as `alias navitok-watch='python3 "<plugin path>/scripts/watch.py"'`. Do not run the live panel yourself: it is for the user's own terminal.
