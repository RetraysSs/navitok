# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [1.0.8] - 2026-12-24

Parallel sessions no longer distort calibration, confidence uses the relative error, and the output trimming hook is gone.

### Fixed

- **A parallel Claude Code session was counted as usage outside Claude Code.** The account % rises with every session on the machine, but navitok compared it with one session's tokens. It now counts the tokens of all local sessions in the same time span, so % per token is closer to the truth and external usage is only what no local session explains. The sums are read from the local transcripts at session start and kept in `.navitok/machine_tokens.json` (time spans and token sums only).
- **One long session could hold confidence at 0.** The error was measured in points, so a long session that was 19% off outweighed all others. Confidence and the stop threshold now use the relative error, and small sessions weigh less. On the measured project: confidence 29 instead of 0.

### Removed

- **The output trimming hook.** It trimmed every long Bash output, and in real use 85% of what it trimmed was output Claude had asked to read, so Claude read the missing lines again and nothing was saved. The `PostToolUse` hook and its ~20 ms per Bash call are gone. `/navitok:setup` no longer offers trimming.

### Changed

- `/navitok:status` shows the error spread as a share of the estimate, and lists other Claude Code sessions on this machine apart from external usage. The weekly reserve covers both.
- Records from before this version are counted again while their transcripts exist. Older ones keep counting with their own tokens and less weight, marked "no overlap data" in `/navitok:status`, so the update never sends you back to the cold start because transcripts are gone.
- **`scripts/run.py` is the only trimming path, for tests and builds.** It is off by default. `"run_wrapper": true` in `.navitok/config.json` tells Claude to use it, or an object with the limits (`max_lines`, `head`, `tail`, `context`, `keep_logs`).
- The old `trim_output` setting is ignored. If it was on, `/navitok:setup` says so in one line. To keep changed limits, move them to `run_wrapper`.

### Added

- README FAQ: why `/usage` can attribute most of your usage to navitok, with measured numbers.

### Tests

- `tests/test_overlap.py`: overlapping, partly overlapping and separate sessions, copied messages, subagents, a user whose old records all lack transcripts, the time budget, the new formulas, and the v1.0.6 dogfood record as a real overlap case.

## [1.0.7] - 2026-12-23

Hooks keep recording when a JSON file or payload is damaged, and an error line says where it came from.

### Fixed

- **A damaged session state file lost the whole session.** `SessionEnd` recorded nothing, and the next `SessionStart` deleted the file without a word. The session is now recorded from its transcript, with a note; its start % and finished tasks are unknown and stay empty. A damaged file of another session is renamed to `<id>.json.bad` instead of being deleted.
- **A hook payload with unescaped backslashes** (`"cwd":"C:\Users\..."`) stopped the hook. It is now logged and read with the backslashes taken literally. A payload that cannot be read at all falls back to the project folder, so the schedule and the handoff line still work.

### Changed

- Lines in `~/.navitok/errors.log` name the hook, the navitok version, the project folder and the file: `2026-12-23T10:20:28Z [stop] v1.0.7 C:/work/app (stdin): JSONDecodeError: ...`. Before, a payload error named none of them except the hook.
- Damaged files that navitok falls back from (session state, usage snapshot, schedule, calibration) are logged once instead of silently skipped.

### Notes

- The report behind this release was a false alarm: `Invalid \escape: line 1 column 28` came from a manual smoke test during the 1.0.6 work, which pasted a Windows path into hand-written JSON. No real `Stop` hook failed and no record was lost. navitok itself writes JSON only with `json.dump`.

### Tests

- 13 new tests in `tests/test_hookio.py`, with Windows paths that contain backslashes and `Ü`, including one through the real `hooks/run.sh`.
- The whole suite runs in a temporary home folder. Before, three test modules could repoint `~/.navitok/plugin_root` (the statusline launcher's target) to the repository until the next session start.

## [1.0.6] - 2026-12-23

Finished tasks are no longer lost, and the counters say what they wait for.

### Fixed

- **Tasks of a response cut off by an API error were lost.** Claude Code runs `StopFailure` instead of `Stop` when an API error, such as a rate limit, ends a response. navitok now records the session on `StopFailure` too, so a task finished just before the cut-off is kept even if the window is then closed.

- **Tasks finished in a session without a `SessionEnd` were lost.** When the next session started, the leftover session was recorded without its tasks, so it never counted for task estimates. Every `Stop` now keeps the tasks the session has finished so far, and the late record uses that list. Changes to `plan.json` after the session's last response are never credited to it. Records written before this fix are not changed.
- **A session still open in another window was counted twice.** Any new session flushes the others. The open one's next response then started again from zero: its whole transcript was counted a second time, and it got every finished task in the plan. It now continues from the flushed point.
- **Parallel sessions both got the same finished task.** A task another session already has is skipped. While another session is active, the tool calls in the local transcripts that touch `plan.json` decide who finished the task. If that is not clear, nobody gets it and its id is kept in the record's new optional field `uncredited_tasks`.

### Added

- The task counter says what it waits for. Tasks cannot count before the usage model has its 5 sessions, so `usage 3/5 · tasks 0/5` now reads `tasks: waiting for usage 3/5` in the statusline and the panel, and `task estimates: waiting for the usage model 3/5` in `/navitok:status`. From 5/5 on both counters are shown as before.
- `/navitok:status` says why session records are not used, for the usage model and for task estimates, with a count per reason (e.g. `4× no account % at the session start`). It also reports unreadable lines in `history.jsonl`. Nothing is shown when every record is used. The counts are in `calibration.json` under `skipped`.

### Tests

- 21 new tests in `tests/test_task_credit.py`: flushed, resumed, reopened and parallel sessions, the last response before the 5-hour window closes (`Stop` and `StopFailure`), and the skip reasons.

### Docs

- README: how to update. The commands run in a shell (`claude plugin update navitok@navitok`). The current docs do not list an in-session `/plugin update`, which the 1.0.5 release notes used.

## [1.0.5] - 2026-12-01

Overhead feedback: navitok's own cost per working session goes down. 1.0.5a measured it; 1.0.5b acts on the measurements.

### Changed (1.0.5b)

- **The fit check runs in the hook, not in the model.** The `UserPromptSubmit` hook, which already recomputes the schedule at zero tokens, now also checks the plan's next `todo` task (`remaining ≥ task upper estimate + buffer`, §10.2). It adds one line, `navitok: next task <id> does not fit: …`, only when that task turns to not fitting, and never repeats it while unchanged (`fit_key` in `schedule.json`). The skill no longer runs `handoff.py fit` before each task. That command stays for manual use. In 1.0.5a's measurements this check cost 1.7–7.1% of a session's own tokens, and all 33 checks returned `FITS`.
- **`SKILL.md` is cut from 16.7 KB to 5.0 KB.** It now holds the working-session core: statuses, notices, checkpoint, resuming and status. The plan flow, Superpowers, Graphify, trimming, setup, the statusline and the panel moved to `references/planning.md`, `trimming.md` and `setup.md`, which are read on demand. `/navitok:plan` and `/navitok:setup` point at them.
- The model only updates task statuses in `plan.json`. The next prompt's hook re-renders `.navitok/ROADMAP.md`, as it already did on every recompute. The skill no longer asks for `render` during work.
- The SessionStart handoff line reminds sessions that never load the skill to keep task statuses current. It no longer says "Run handoff.py fit". The reminder survives the 600-character cap.
- The fit line's "over 10 min old" comes from `usage_read.MAX_AGE_S`, like the panel and the ROADMAP line.

### Fixed (1.0.5b)

- `usage_snapshot_prev.json` was written inside the current window: a second session's statusline payload with a 1-point lower % and no `resets_at` (or a different `resets_at`) counted as a window reset. A window cannot reset before its own reset time, so a reset now needs the old `resets_at` to have passed (300 s tolerance) and a later or missing new `resets_at`. A % drop counts only when the old reset time is unknown.

### Added (1.0.5a)

- **The previous window's last reading is kept.** When the 5-hour window resets, the statusline moves the old window's last reading to `.navitok/usage_snapshot_prev.json` instead of overwriting it, with its time and the session's token count at that moment. Session records use it to close the old window's part, and as the end value when the end reading comes from a later window (note `end: last reading before the window reset`). `usage_read.py previous` prints it for manual readings.
- `scripts/dev/measure_overhead.py`: measures navitok's own token overhead from transcripts (numbers only). Results in `docs/data-sources.md` ("navitok's own overhead").

### Changed (1.0.5a)

- The last three "stale" texts use the 1.0.4 wording: the panel shows `(over 10 min old)`, the ROADMAP schedule line and `handoff.py fit` say "Last usage reading is over 10 min old". The `SKILL.md` rule that matches on the fit line is updated with it.

### Tests

- 1.0.5b: 7 new tests: no reset before the old reset time (two), the next task's fit line (once, silent when unknown, skips the `doing` task), a status edit re-renders `ROADMAP.md`, the SessionStart reminder, and the slim `SKILL.md` with its references.
- 1.0.5a: 12 new tests: the statusline's window change, the previous reading and its CLI, session records across a reset (end after the reset, a reset mid-session, another session's reading ignored), and the measurement script.

## [1.0.4] - 2026-12-01

Visibility: you can now see whether navitok is recording, what calibration still needs, and when a hook failed.

### Added

- **One hook error log.** Hooks still never block a session, but a failure now goes to `~/.navitok/errors.log` (one log for all projects, with the project path) instead of each project's `.navitok/hook-errors.log`, where nobody saw it. All five hook entry points log to it, including the calibration refresh, the handoff summary and output trimming, which used to swallow errors silently. `/navitok:status` and the statusline show `⚠ N hook errors: /navitok:setup check` while there are unseen entries.
- **Recording health in `/navitok:setup`.** A new doctor row: when the last session was recorded, sessions with and without token data, the statusline snapshot's age, new hook errors (the newest three, then marked seen), and a note when the home path has non-ASCII characters.
- **Two calibration counters.** The cold-start label shows what is still missing: `usage model 2/5 · task estimates 0/5` in `/navitok:status` (the statusline and panel use the short `usage 2/5 · tasks 0/5`). `calibration.json` gains `n_usage` and `n_external`.
- README: restart Claude Code (or `/reload-plugins`) after installing, and a Troubleshooting section ("always cold start", hook error warning, old reading).

### Changed

- "Reading stale" is reworded: `last reading is over 10 min old: it refreshes while the statusline runs, or give a /usage reading`. It is normal at session start.
- `kind: "external"` observations (1.0.3) are no longer counted as sessions: `n_records` excludes them and they no longer appear in `calibration.json`'s `sessions`. They still feed the weekly ratio and the external-usage profile.
- The statusline shows `conf N` only once calibration has learned; before that it shows the counters (it showed `conf 0` as soon as `calibration.json` existed).
- `doctor.py check` writes one file, `~/.navitok/errors.seen`, and only when the error log has lines.

### Tests

- The suite runs with `NAVITOK_HOME` in a temporary folder (`tests/_isolate.py`), so it never reads or writes the real `~/.navitok/errors.log`.
- The dogfood-ledger test checks the median external share per session instead of the maximum: the v1.0.3 record has a real ~14% external share. That test was already failing on 1.0.3's last commit.
- `tests/test_isolation.py` fails if a test module does not import `_isolate`. CI runs the same suite and then checks that the runner's real `~/.navitok` has no `errors.*` file.

13 new tests.

## [1.0.3] - 2026-12-01

A patch for current users: calibration could stay at "cold start (0 of 5)" forever, because most sessions never produced a usable usage measurement. Diagnosed on a real Windows project (records read only, nothing copied).

### Fixed

- **Late baseline.** `SessionStart` runs before the statusline has drawn, so its account reading is usually the previous session's snapshot, often hours old. The recorder now tracks "segments": each starts at the first `Stop` with a fresh reading and the token totals at that moment, and grows with later fresh readings. When the start reading is missing (for example, `/navitok:plan` created `.navitok/` mid-session) or from another window, the first segment is the baseline. Segments are stored as the record's `parts` (already in ledger schema 2), each with its own `local_tokens`. The whole-session `local_tokens` is still recorded for the task estimates.
- **Mid-session 5-hour reset.** A session whose window reset in the middle (e.g. 56% → 3%) was discarded as "unexplained reset". A fresh reading with a different `resets_at` (or a lower % when `resets_at` is unknown) now closes the segment and opens a new one, and the session is measured as the sum of its parts.
- **Reset-aware readings.** Readings now carry `expired` (their 5-hour window has already reset). An expired reading is never used as a session's start value; the record notes "start: account reading from an expired window".
- **Start readings older than 15 minutes are not used either**, even from the same window: usage between them and the session start (e.g. claude.ai) would be charged to the session. The first fresh reading becomes the baseline instead.
- **Calibration uses measured pairs.** `external.usage_pair` returns the account delta and the weighted tokens of the same span: from `parts` when every part has tokens, else the top-level fields. `pct_per_token` uses it, and `account_delta` prefers parts over the top-level fields.
- **No empty session records.** A record with no tokens and no finished tasks (e.g. `claude --resume` closed straight away, or the leftover state of such a resume flushed at the next start) is no longer written as a session. If the account % rose meanwhile, that rise is external usage, so it is kept as an observation: `kind: "external"` with `external_pct` set to the rise (new optional ledger field). It never counts as a learned session. A resume with real work is still recorded, counting only the new work.
- **`PYTHONUTF8=1` in `hooks/run.sh`** for every Python it starts. A backstop: the entry points already read stdin as UTF-8 bytes, reconfigure stdout, and open every text file with `encoding="utf-8"`.

### Checked, not a bug

- **Non-ASCII user folder** (`C:\Users\ÜNSAL`): hooks, the statusline, the launcher command in `settings.json` and transcript lookup all work, under `sh` and with PowerShell starting `sh`. A new end-to-end test runs the real `run.sh` and `statusline.py` with project, home and transcript paths named with Ü, ş and ı and no UTF-8 environment overrides.
- **Re-planning** (`/navitok:plan` re-price) never touches `history.jsonl`; tasks finished after a re-plan are still counted. Regression test added.
- **Missing `SessionEnd`** (window closed): already recovered at the next `SessionStart`.

Old records are left as they are: their missing or stale start readings cannot be repaired. 13 new tests.

## [1.0.2] - 2026-11-28

A patch for current users: the statusline survives plugin updates, two 1.0.0 limitations are fixed, and CI runs on Windows, Linux and macOS.

### Added

- **Stable statusline launcher.** `statusline.py setup --apply` now writes `~/.navitok/navitok-statusline.py` (a copy of `scripts/statusline_launcher.py`) and `~/.navitok/plugin_root`, and points `statusLine` at the launcher. The plugin's own folder changes with every version: Claude Code keeps one cache folder per version and removes the old one 14 days after an update, so a statusline that pointed into it stopped working. The launcher runs the plugin root saved next to it. If that folder is gone, it runs the newest navitok in `~/.claude/plugins/cache` that is not marked `.orphaned_at`. If it finds neither, it prints nothing. The `SessionStart` hook keeps `plugin_root` current, but only when the launcher exists. Setup switches an older navitok command to the launcher and keeps the user's wrapped command. `remove` deletes both files. 4 new tests, including runs in `sh` and from a fake plugin cache.
- **One-line notice for old setups.** When the `statusLine` setting still points at another version's `scripts/statusline.py`, `SessionStart` adds one line to Claude's context, suggesting `/navitok:setup` (shown first, applied only on approval). It is shown once for each setting and plugin root, which is remembered in `${CLAUDE_PLUGIN_DATA}`. Without that folder nothing is shown. `/navitok:setup` reports such a setting as a gap ("at a plugin version folder"). 1 new test.
- **CI.** `.github/workflows/tests.yml` runs the test suite on Windows, Linux and macOS with Python 3.10 and the latest 3.x, on every push and pull request. Nothing is installed.
- **Curses smoke test** (`tests/test_watch_pty.py`). On Linux and macOS it starts `watch.py` in a pseudo-terminal, waits for the first frame, sends `q` and checks a clean exit in curses mode. It is skipped on Windows.
- **Plugin icon** (`assets/icon.png`, 512×512, `icon` in `plugin.json`). **README images** of the statusline and the panel (`docs/images/*.svg`). They are rendered from the same real script output as the README text, not screen captures. `python docs/images/generate.py` regenerates all three, using the standard library only.

### Fixed

- **A manual `/usage` reading survives the next prompt.** Without a statusline, `schedule.py recompute --session-pct N` was overwritten at the next prompt by the stale usage cache. The reading is now saved with its time in `.navitok/usage_manual.json`. `usage_read.account_usage` prefers it while it is fresher than the reading it would otherwise choose. 4 new tests.
- **The first session no longer records 0 tokens** when `/navitok:plan` creates `.navitok/` partway through it. Without a `SessionStart` snapshot, the first `Stop` now starts the session at the transcript's first message with zero tokens. The start account % is left unknown rather than faked. 1 new test.
- **The wrapped statusline uses the Git Bash lookup.** `statusline.py run_wrapped` on Windows now finds the shell the same way as `/navitok:setup`: `CLAUDE_CODE_GIT_BASH_PATH`, then `sh`/`bash` on `PATH` but not WSL, then Git's own `bin/bash.exe`. `find_shell` moved to `scripts/posix_shell.py`, and `doctor.find_shell` still works. 1 new test.
- CHANGELOG 1.0.1: a lost backslash in `System32\bash.exe`.

## [1.0.1] - 2026-11-26

Windows setup, a context-size hint, and repository cleanup. Images and the icon come later.

### Added

- **Statusline context hint.** When the session's context reaches 150k tokens, the segment adds `ctx 160k · checkpoint + new session`. Every message re-reads the whole context. In the v1.0a and v1.0b dogfood sprints, one long session cost 6–8M cache-read tokens per sprint. `/navitok:checkpoint` writes the handoff, and a fresh session continues from it. The source is the documented `context_window.total_input_tokens`, with `current_usage` as a fallback. A missing field shows nothing. The threshold is `context_hint_tokens` in `.navitok/config.json` (`0` or `false` turns it off). 5 new tests.
- **`/navitok:setup` checks for a working POSIX shell** (new required row `shell` in `doctor.py check`). Claude Code runs hooks and the statusline through `sh` on macOS and Linux, and through Git Bash on Windows, with PowerShell as the fallback, where they fail. On Windows it checks `CLAUDE_CODE_GIT_BASH_PATH`, then `sh`/`bash` on `PATH` (not WSL's `System32\bash.exe`), then the `bash.exe` next to `git.exe`, and runs `sh -c 'echo ok'`. When it is missing, it links Git for Windows and shows `winget install --id Git.Git -e`. 6 new tests.
- README Install: Windows needs Git for Windows (Git Bash).

### Fixed

- `plan.py` writes JSON with LF line endings on Windows too. The doctor wizard writes through the same function. 1 new test.

### Changed

- `docs/dogfood/ledger.jsonl.lock` is no longer tracked; `*.lock` is gitignored.
- A personal home path in `CHANGELOG.md` and `docs/HANDOFF.md` is replaced by a generic example. The non-ASCII test fixtures are unchanged.

## [1.0.0] - 2026-11-26

First release: ready to share. Install with `/plugin marketplace add RetraysSs/navitok` and `/plugin install navitok@navitok`, then run `/navitok:setup`.

### Added

- README: real text output of the statusline segment and of one terminal-panel frame (`watch.py --once`) for a sample project. Images follow in 1.0.1.
- README "Install tested for 1.0.0": marketplace add and install from GitHub in an isolated config, `/navitok:plan` end to end from the GitHub-installed copy, and the maintainer's own run with a real logged-in config (install, then `/navitok:plan` in an empty folder).
- `docs/releases/v1.0.0.md`: the GitHub release notes.
- README for v1.0: what navitok does, install (marketplace commands from ROADMAP §2.6), a 60-second example with real `plan.py price` output, a commands table, statusline, how estimates work, FAQ, the disclaimer, a "Works with Superpowers and Graphify" section (third-party tools belong to their owners), and **Built with navitok** with the real numbers from `docs/dogfood/REPORT.md`: 16 measured sprints; inside the range 2 of 9 for v0.0–v0.8 and 7 of 7 for v0.9–v1.0a; mean absolute error 6.1 then 2.1 points.
- README "Contributing": the contributor rules users need (stdlib only, tests, local plugin testing, fast and silent hooks, verify docs, no real transcripts, third-party rules, Conventional Commits).
- `examples/pro-strict/` and `examples/max5x-flex/`: the same sample project planned for Pro (strict, 4 releases) and Max 5x (flex, 2 releases). The `plan.json` and the rendered `ROADMAP.md` come from `plan.py price`. `examples/README.md` shows how to regenerate them.

### Changed

- **Trim hook off path: 231 ms → 19 ms per Bash call** (Windows, measured). `hooks/run.sh trim` decides "off" with shell builtins before any Python starts: no config, no `trim_output` line, or only `"trim_output":false`. Every other layout still goes to Python. `trim_output.py hook` checks the config before its heavier imports. The hook stays registered (editing `hooks.json` per user would break on plugin updates). Measurements are in `docs/data-sources.md`.
- ROADMAP §2.2 and §9 no longer tell anyone to read `CLAUDE.md`. That file is the maintainer's local, gitignored instructions; the sprint rules are in ROADMAP §5 and §6.1, and contributor rules in the README.
- Hook tests set `CLAUDE_PROJECT_DIR`, as Claude Code does. 3 new tests in `tests/test_run_sh_fast.py` (off layouts silent, on layouts still trimmed, hook cwd also checked).

## [0.13.0] - 2026-11-26

### Added

- `/navitok:setup` (ROADMAP v0.13): `commands/setup.md` and a **Setup** section in `SKILL.md`.
- `scripts/doctor.py check [--json]`: one read-only table (✅ / ❌, why it helps, the command that would fix it) for Python 3.10+ (required), the `.navitok/` state (config, plan, schedule), the active account-usage source and its freshness, the statusline (navitok's, the user's own one not yet wrapped, or none; project-local > project > user scope), output trimming, Superpowers and Graphify (CLI on `PATH`, graph present). It runs, installs and changes nothing; commands are only shown.
- `scripts/doctor.py wizard [--plan] [--mode] [--statusline on|off] [--trim on|off]`: writes the answers to `.navitok/config.json`, keeping other keys and trimming overrides. It never edits Claude Code's settings. For the statusline it prints the change `statusline.py setup` would make, to be applied only after approval. When trimming is on, it explains both paths: the hook for commands that succeed, `run.py` for tests and builds.
- `docs/data-sources.md`: statusline scope and precedence from the settings/statusline docs; the install commands, taken from each tool's own README.
- 9 tests in `tests/test_doctor.py`: a clean machine (empty home and project, no CLI) reports all 6 gaps with fixes and leaves both folders untouched, old Python is a required gap, JSON output, a set-up project with every source detected, a custom statusline wrapped rather than replaced, scope precedence, and the wizard (answers written, other keys kept, statusline only proposed, a bad plan rejected).

## [0.12.1] - 2026-11-26

### Fixed

- **Output trimming missed failing commands.** Verified live: Claude Code fires `PostToolUse` only for calls that succeed. A Bash command that exits non-zero fires `PostToolUseFailure`, which cannot replace output, so the v0.12 hook never trimmed a failing test run (the case it was built for). The v0.12 acceptance had tested the script directly, not a live failing call.

### Added

- `scripts/run.py`: a command wrapper. `python scripts/run.py [--max-lines N] -- CMD [ARG ...]` runs the command (a single argument runs in the shell), trims stdout and stderr with the same trimmer as the hook, saves the full output to `.navitok/logs/`, and exits with the command's real exit code (127 if it cannot start). It trims whenever it is called and uses the `config.json` overrides when present. No hook is involved, so it cannot race Graphify's `PreToolUse` hook and there is no rewritten call for auto mode to deny.
- `SKILL.md` rule: when `trim_output` is on, run tests and builds through `run.py`.
- 9 tests in `tests/test_run.py`: a failing 300-line command trimmed with its exit code kept, exit codes 0/3 passed through, short output untouched with no log, shell form, a missing command (127), usage errors, `--max-lines` and config overrides, a non-ASCII project path.

### Changed

- The `PostToolUse` hook is kept for long output of commands that succeed. `updatedToolOutput` for Bash is now **verified live** (it was not in 0.12.0).
- `trim_output.py`: log writing and the marker line are shared helpers (`save_log`, `shown_path`, `marked`), used by both paths. Output is unchanged.
- Docs: both paths and the hook's limit in `docs/data-sources.md`, ROADMAP v0.12 and `SKILL.md`.

## [0.12.0] - 2026-11-26

### Added

- `scripts/trim_output.py` (ROADMAP v0.12): optional output trimming, a `PostToolUse` hook on Bash that returns `updatedToolOutput`.
  - Long output (more than `max_lines`, 120 by default) is cut down to: the first lines, error-looking lines with context, whole Python tracebacks and the last 40 lines. Runs of similar lines (equal after masking numbers) are collapsed. A marker line names the full log.
  - The full output is saved to `.navitok/logs/` (the last 20 logs are kept).
  - **Off by default** (`trim_output` in `config.json`: `true` or an object with `enabled` and overrides). Silent unless it trimmed something. It never changes the command and never blocks; on any error the output stays as it was.
  - Registered in `hooks/hooks.json` (`PostToolUse`, matcher `Bash`) through `run.sh trim`.
- Ledger task fields `files_predicted` and `lines_predicted`: Graphify's predicted scope, recorded by the session hook next to `files_touched` / `lines_changed`, so calibration can learn a scope correction later. `ledger.py` validates all four counts.
- Architecture rule (ROADMAP §4.1): scripts change `plan.json` only through explicit commands the user runs (`ingest`, `apply`, `map --apply`); hooks never write it.
- `.gitignore`: `graphify-out/`.
- `docs/data-sources.md`: hook output fields verified against the hooks docs; why `PostToolUse` and not `PreToolUse` `updatedInput`; Graphify's hook as observed.
- 13 tests: off by default, settings, collapse, error context, tracebacks, a real 400-test run with one failure trimmed to under 80 lines with the assertion message, the failing test name and the summary kept, `run.sh` end to end (non-ASCII path, silent on short output), other events and tools ignored, log rotation, and **coexistence with Graphify's real `PreToolUse` hook** (run concurrently on one Bash call; skipped when `graphify` is not installed). 2 tests for the predicted-scope fields.

## [0.11.0] - 2026-11-26

### Added

- `scripts/integrations/graphify.py` (ROADMAP v0.11): navitok **works with** Graphify graphs. It reads `graphify-out/graph.json` only, and copies or runs none of Graphify's code.
  - `detect`: graph present (nodes, edges, Graphify version, report) or, if missing, a corpus count (code vs non-code files).
  - `scope` / `apply`: match a task's title to graph nodes and estimate the files and lines it touches. `apply` fills `files` and a `scope` record on open tasks without a hand-set file count, marks the plan `helpers: ["graphify"]`, re-prices and renders `ROADMAP.md`.
  - `map [--apply]`: no graph yet → a separately priced "build the map" release (code only: `config` S inline; otherwise `research` S/M/L by non-code file count, subagent).
- Helper groups in calibration: `estimate.helper_group()`. `calibrate.py` learns per-type ranges per group (`helper_groups`), each group needing its own 5 clean sessions. `types` stays the unhelped group. Only Graphify splits history; Superpowers does not.
- `plan.learned_types(cfg, helpers)`: a Graphify-helped plan is priced only from helped history, and from the cold start until that group has learned. `plan.py price`, `schedule.py` and `handoff.py` pass the plan's `helpers`.
- `hook_session.py`: session records carry `helpers: ["graphify"]` when the project has a graph (one local stat, failure-safe).
- `SKILL.md` "Works with Graphify", README section, `docs/data-sources.md` entry (format checked against graphifyy 0.9.120).
- 18 tests: detection (present, absent, unreadable, `edges` key), spans, title → nodes → neighbour files, hand-set counts kept, more files raise the estimate, corpus count, map pricing, helped vs unhelped history kept apart, estimates from the right group, cold-start fallback, the hook helper, and the CLI end to end (non-ASCII path, graph bytes and mtime unchanged).

## [0.10.0] - 2026-11-26

### Added

- `scripts/integrations/superpowers.py` (ROADMAP v0.10): navitok **works with** Superpowers plans. It reads them only and copies none of Superpowers' code.
  - `detect`: finds Superpowers in Claude Code's plugin registry (undocumented, marked unstable in `docs/data-sources.md`; missing means "not installed") and lists `docs/superpowers/plans/*.md`.
  - `ingest`: parses `### Task N:` sections (the `**Files:**` list, checkbox steps, fenced code skipped) into a draft `.navitok/plan.json`.
    - Type comes from title keywords, size from the step count, and done tasks from checked boxes.
    - Tasks are packed greedily into `v0.N` releases under the threshold, each with a wrapup task. Each task keeps a `source` pointer to its plan file and task number.
    - It then prices the draft and renders `ROADMAP.md`.
    - It refuses to overwrite an existing `plan.json` without `--force`, and it never opens a plan file for writing.
  - `--execution auto|subagent|inline`. On Pro + strict with subagents it prints a recommendation to run inline instead, with both upper estimates.
- `estimate.py`: optional task field `execution` (`inline` ×1.0, `subagent` ×1.5). `plan.py` validates it. The ×1.5 is an unmeasured assumption, documented in `heuristics.md` and kept in sync by a test.
- `SKILL.md` "Works with Superpowers plans" flow, README section, `docs/data-sources.md` entry for the plan format (checked against Superpowers 7.0.2).
- 22 tests: detection (registry present, missing or broken), parsing (header, files with line suffixes, code-fence checkboxes, done status, inferred type/size), release packing under the threshold, a task too big on its own, the multiplier and the recommendation, the CLI (overwrite guard, no plans), a byte-and-mtime check that the plan file is untouched, end-to-end plan → ROADMAP → schedule, and the v0.4 flow without Superpowers.

## [0.9.0] - 2026-11-25

### Added

- `scripts/watch.py`, the terminal panel (ROADMAP v0.9). Zero tokens, standard library only, local files only.
  - **Shows:** releases with status, done/total and placement; session and weekly bars (threshold marked); next reset times; external usage and reserve; calibration confidence; the last sessions' estimate vs. local actual; replan suggestions.
  - **Data:** a fresh statusline snapshot (≤ 10 min) wins over `schedule.json`.
  - **Format:** the session line reads `45.0% used · stop at 96.5% · 51.5% left`, and every percentage and range uses one decimal.
  - **Times** are shown in the machine's local zone with the zone name the OS provides: an abbreviation on POSIX (`CET`, `BST`); the long name on Windows (`GMT Standard Time`), because the stdlib has no tz database there; else `UTC±HH:MM`.
  - **Recent sessions** without a release id are labelled by local date and time, so several sessions on one day stay distinguishable.
  - **Display**, in order of preference:
    1. `curses` where Python ships it.
    2. An **ANSI full-screen redraw** elsewhere. Windows' Python has no `_curses`, and `windows-curses` is third-party, so it is not used. On Windows, virtual-terminal processing is enabled through `ctypes`, so it works in the legacy console too. `q` is read with `msvcrt` (Windows) or `termios`/`select`. `--plain` forces this mode.
    3. `--once`: one plain frame without escape codes.
  - **Sizing:** fits 80×24, truncates cleanly in smaller terminals, follows resizes.
  - **Resilience:** data errors are shown on the panel and appended to `--log`, never fatal. `--duration S` stops after S seconds (soak tests), and `--interval S` sets the refresh (min 1, default 5).
- `SKILL.md`, `README.md`: entry point and alias suggestion.
- Tests for the 80×24 frame, truncation, tiny terminals, live vs. old snapshots, missing and broken data, the threshold bar, the ANSI loop (escapes, cursor restore, plain mode without VT, `q`, duration), error logging, zone names and local time, number format, session labels, the CLI (`--once` UTF-8, live mode with log), and a **regression test for non-ASCII and 8.3 short paths** (e.g. `C:\Users\ÜSER` vs `C:\Users\SER~1`) across the panel, statusline and hooks.

### Changed

- ROADMAP v0.9: the bullets describe the curses + ANSI fallback design.

## [0.8.0] - 2026-11-25

### Added

- `scripts/statusline.py`, the statusline segment (ROADMAP v0.8). Zero tokens, standard library only, local files only.
  - Prints one line from `schedule.json`, `calibration.json` and the live `rate_limits`, e.g. `v0.3 ▓▓▓░░ 62% · fits · week 31% (ext 8%) · conf 40`. The fit uses the live session % with the current release's remaining upper estimate.
  - **Degrades gracefully:** a stale schedule reading is marked `~`. Before a schedule exists it shows "no schedule yet", and before calibration "cold start". Outside navitok projects it prints nothing. Broken input prints nothing. It always exits 0.
  - **Fresh account-wide usage:** saves stdin's `rate_limits` to `.navitok/usage_snapshot.json`, only on a change or once a minute. Hooks and `schedule.py` already prefer this over the stale usage cache. With the statusline configured, the schedule and the fit check use live decimal percentages.
  - **Compose, don't replace:** `--wrap CMD` runs the user's existing statusline with the same stdin, through `sh -c` (Git Bash on Windows), and appends navitok's segment to its last line after ` │ `. The user's line is kept if navitok has nothing to add or fails.
  - `setup` / `remove`: a dry run that shows the exact `statusLine` change to `~/.claude/settings.json`. An existing statusline is wrapped, and `padding` / `refreshInterval` are kept. `--apply` writes the change only after the user approves, keeping `settings.json.navitok-backup`. `remove` restores the user's own command.
- `SKILL.md`: statusline setup flow (show the change, ask, apply only on an explicit yes).
- Tests for the segment, fit boundary, live vs. schedule readings, degradation, the snapshot round trip through `usage_read`, write throttling, wrapping (multi-line, failing command, outside projects), setup (dry run, add, idempotent, wrap and restore, invalid settings untouched), CLI speed and UTF-8, and the generated command under `sh`.

## [0.7.0] - 2026-11-25

### Added

- `scripts/calibrate.py`: learning from `.navitok/history.jsonl` (ROADMAP §10.1). Deterministic, stdlib only.
  - **Error on local usage only.** A session's local % is split across its tasks by estimate midpoint, then normalised to size S, Pro, ≤3 files. This gives a weighted mean and standard deviation per task type. A type with at least 3 samples (after 5 learned sessions) replaces its cold-start range.
  - **Outlier guard:** missing data, debugging spirals (local actual more than 2× the summed upper estimates) and large unexplained external usage are flagged. They get weight ×0.2 and are not counted in `n`.
  - **Weights:** recency (half-life of 10 records). Records with a different model or plan get ×0.3.
  - **Adaptive threshold** `100 − 1.5·max_step − 2·sigma_err`, clamped to 90–98, with 90 while `n < 5`. Confidence `min(100, 5n)·(1 − min(1, sigma_err/10))`. `max_step` is the largest recorded step, else the largest apportioned task actual.
  - Also learns the weekly-%-per-session-% ratio after 5 sessions.
  - `update` writes `.navitok/calibration.json` (script-owned). `report --history PATH` prints the calibration as JSON. `status` is the `/navitok:status` text. `hook` runs at `SessionStart` and is silent.
- `scripts/external.py`: external usage (§10.3), meaning account delta − local delta. Local delta is weighted tokens × a fitted %-per-token rate. Also a per-weekday mean/P80, and a per-week mean/P80 with this week's total and the reserve still to hold. It is "unknown" for the first 5 sessions. The token weights are an assumption, marked unstable in `docs/data-sources.md`.
- `/navitok:status` (`commands/status.md`): session used and left, threshold, calibration and confidence, external usage this week, and the next release.
- The session recorder attaches the plan tasks finished during a session (status diff of `plan.json` between `SessionStart` and `SessionEnd`) to each history record, so calibration has estimate/actual pairs.

### Changed

- `plan.py`:
  - `load_config` attaches `calibration.json` and `write_config` never writes it back.
  - `threshold_for` uses the learned threshold. An override can still only lower it.
  - `price` uses the learned per-type ranges (task note "learned from history").
- `schedule.py`:
  - Weekly packing reserves the learned external usage (`week.external_reserved_pct`; null while unknown).
  - It uses the learned weekly ratio unless `config.json` sets one.
  - The Schedule section says how much is reserved.
- `handoff.py fit`: the buffer uses the learned `max_step`. `config.max_step_pct` still wins.
- `hooks/run.sh start`: recorder, then calibration refresh (silent), then the handoff summary.
- `SKILL.md`: a "Learning and status" section.

## [0.6.0] - 2026-11-25

### Added

- `scripts/handoff.py`, handoff and safe stopping (ROADMAP v0.6). Deterministic, stdlib only, never calls the model.
  - `fit`: the per-task fit check of §10.2, `remaining ≥ task upper estimate + buffer` with `buffer = max(2, max_step)`, read from `schedule.json`. It picks the plan's next task (first `doing`, else first `todo`) or `--task <id>`. Exit 0 `FITS`, 1 `NO-FIT` (propose a checkpoint), 3 `UNKNOWN` (no usage reading). A stale reading is checked but flagged. `max_step_pct` in `config.json` raises the buffer; until v0.7 it is 2%.
  - `write`: renders `.navitok/HANDOFF.md` from `plan.json` and git. It holds a one-line `Resume:` summary, what is done in the current release, the next task (with its position, e.g. "task 3 of 5"), half-edited (uncommitted) files outside `.navitok/`, the last commit, and Claude's `--note` lines. It works outside git repositories too. Template: `skills/navitok/references/handoff-template.md`.
  - `summary` / `hook`: a summary of at most 600 characters for `SessionStart`. It notes when `plan.json` has moved on since the handoff was written, and accepts hand-written handoffs.
- `SessionStart` (`hooks/run.sh start`): after the silent recorder, prints the handoff summary to Claude's context when `.navitok/HANDOFF.md` exists. Silent on `resume`, without a handoff, and on errors. Always exits 0. The hook JSON is read once and passed to both scripts.
- `/navitok:checkpoint` (`commands/checkpoint.md`): stop at a clean point, update task statuses, commit, write the handoff, report the resume line.
- `SKILL.md`: run `handoff.py fit` before every task and act on `FITS` / `NO-FIT` / `UNKNOWN`. Keep task statuses (`doing`, `done`) current. Checkpoint and resume flows.
- Tests for the fit boundary, buffer, unknown and stale readings, task selection, handoff rendering (git, no git, clean tree, non-ASCII paths), summary freshness and cap, hook sources, and `run.sh start` (recorder plus summary).

## [0.5.0] - 2026-11-24

### Added

- `scripts/schedule.py`, the schedule engine (ROADMAP §4.1–4.2). Deterministic, stdlib only, never calls the model.
  - **Tier 0:** `recompute` turns `plan.json`, `config.json` and the best account reading (statusline snapshot, then usage cache) into `.navitok/schedule.json` (§10.7). It covers the current release, fits this session or not, and placement of every pending release into sessions and weeks. A window whose reset time has passed counts as fresh.
  - **Weekly packing:** strict mode moves a release that would overflow the week into the next week. Flex mode keeps it and marks it as extra usage. Weekly cost is 0.15× the session cost at cold start (from the dogfood ledger), overridable with `weekly_per_session` in `config.json`.
  - **Tier 1:** one line for Claude, only when the fit status changes: "no longer fits", or "fits again" after a no-fit. Unchanged or unknown usage prints nothing.
  - **Tier 2:** detects the §10.4 replan triggers. They are a release larger than one session, the last two tasks over their upper estimates by more than 30%, the final release slipping more than a week from its baseline, and `config.json` plan or mode differing from `plan.json`. These are only offered at the next task boundary; the script never edits `plan.json`.
  - `--session-pct` / `--weekly-pct` feed a manual `/usage` reading or simulate usage jumps. `show` prints the schedule.
- `UserPromptSubmit` hook (`hooks/run.sh prompt`): recomputes before every prompt in projects with `.navitok/plan.json`. Plain stdout is the Tier-1 channel (verified against the hooks docs, see `docs/data-sources.md`). Always exits 0.
- `.navitok/ROADMAP.md` gets a Schedule section, re-rendered after every recompute and written only when its text changes. `plan.py render` and `price` keep the last schedule section.
- `SKILL.md`: how to react to Tier-1 and Tier-2 lines (finish the task, then checkpoint; offer replans only at task boundaries), and how to feed a `/usage` reading.
- Tests for packing, the threshold boundary, strict and flex weeks, every replan trigger, notice de-duplication, the hook (UTF-8 stdin, non-ASCII paths, never failing) and the plugin files.

## [0.4.0] - 2026-11-24

### Added

- `/navitok:plan` (`commands/plan.md`) and the skill's plan flow (`skills/navitok/SKILL.md`): ask for plan and mode, break the project into typed and sized tasks, group them into releases that each end in a commit, and let the script price them. Claude never writes cost numbers.
- `scripts/plan.py`:
  - `config` writes `.navitok/config.json` (§10.8 defaults).
  - `price` validates `.navitok/plan.json` (§10.6), fills `est_pct` on every task and release with `estimate.py`, and renders `.navitok/ROADMAP.md`. It exits 1 with an `OVER:` line for each release whose upper estimate is above the threshold, and renders nothing then.
  - `render` re-renders the roadmap only.
  - `threshold_override` can only lower the 90% cold-start threshold.
- `skills/navitok/references/roadmap-template.md` (stdlib `string.Template`).
- Tests for validation, pricing, the threshold boundary, rendering, the CLI and the plugin files.

### Fixed

- `estimate.py` and `plan.py` write UTF-8 to stdout and stderr. On Windows the ANSI code page garbled non-ASCII paths and the en dash.

## [0.3.0] - 2026-11-24

### Added

- `scripts/estimate.py`, the cold-start estimator:
  - Input: a task list (type, size, file count), bare or as `{plan, tasks}`.
  - Output: a range per task, a total range, a 0-100 confidence, and a fit check against the fixed 90% threshold. Readable table by default, `--json` on request, `--plan` to override the file.
  - Unknown type gets the widest range (confidence 10). Unknown size is priced as L. The API plan gets Pro-equivalent units and no fit check.
- `skills/navitok/references/heuristics.md`: type x size cost table seeded from the dogfood ledger (v0.0-v0.2), labelled as one maintainer's data.
- `skills/navitok/references/plans.md`: Pro / Max 5x / Max 20x / API profiles, percentages only, no token claims.
- `examples/tasks.json` and tests for boundaries, unknown types and sizes, plans, the CLI, and doc/script sync.

## [0.2.0] - 2026-11-24

### Added

- `scripts/ledger.py`: `.navitok/history.jsonl` with schema 2 (§10.5 plus `session_id`, `local_tokens_by_model`, `parts`).
  - `append` validates the record and is safe across processes (lock file via `msvcrt`/`fcntl`; it repairs half-written lines).
  - `read_all` skips corrupt or invalid lines. `last_session` returns the latest record.
  - CLI: `validate`, `last`.
- Session recorder hooks (`hooks/hooks.json`, `hooks/run.sh`, `scripts/hook_session.py`):
  - `SessionStart` saves a start snapshot. `Stop` refreshes the latest snapshot. `SessionEnd` appends one record with the account-wide % and the local token delta.
  - Silent, always exit 0, and active only in projects that have a `.navitok/` folder.
  - Sessions without a `SessionEnd` are flushed with `ended_cleanly: false`.
- Tests for the ledger (corrupt lines, 4 concurrent writers) and the hooks (deltas, resume, orphans, stale readings, silence, non-ASCII paths).

### Changed

- `docs/dogfood/ledger.jsonl` migrated to schema 2.
- `docs/data-sources.md`: verbatim hook facts (Stop runs per response, SessionEnd has a 1.5 s budget, Windows uses Git Bash). Hook stdin is UTF-8. The usage cache is not refreshed by `/usage` or by session start.

### Fixed

- Hooks decode stdin as UTF-8. On Windows, Python's default code page garbled non-ASCII project paths, so nothing was recorded.

## [0.1.0] - 2026-11-24

### Added

- `scripts/usage_read.py`, the usage source adapters:
  - `tokens`: sums local token usage from a session transcript, deduplicated by `message.id`, including subagent transcripts, split by model and filterable by time window.
  - `account`: account-wide 5-hour and 7-day %, using the fallback chain statusline snapshot → `~/.claude.json` usage cache (unstable) → stale reading. Every reading carries source, age and precision.
- `docs/data-sources.md`: verified findings on hooks, statusline (`rate_limits`), costs/`/usage`, the usage cache and the transcript format, plus the source decision.
- Tests for the adapters, using synthetic fixtures only.

### Changed

- Dogfood protocol: the final `/usage` is taken after the last commit, and small deltas are recorded as ±1%.
- Docs say "python3 (python on Windows)". `.gitattributes` enforces LF line endings.

## [0.0.1] - 2026-11-24

### Added

- Plugin manifest (`.claude-plugin/plugin.json`) and a single-plugin marketplace (`.claude-plugin/marketplace.json`).
- `navitok` skill stub (`skills/navitok/SKILL.md`), marked as work in progress.
- `docs/data-sources.md` with verified plugin-manifest facts.
- Dogfood ledger (`docs/dogfood/ledger.jsonl`) and report (`docs/dogfood/REPORT.md`), with the first record (v0.0).
- Smoke test for the manifests, skill frontmatter and dogfood ledger format.
- MIT license, stub README, `.gitignore`.
