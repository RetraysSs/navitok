# Handoff

## Start here: Sprint 4a (handoff per branch), after the maintainer's approval

- **Plan:** ROADMAP §8 "1.0.6–1.0.x — Field-report fixes": 4a, 4b, 5, in that order. 3a and 3b are done.
- **First:** 1.0.8 is pushed and tagged `v1.0.8` (approved by the maintainer). Check CI on all three systems.
- **Confirmed by the maintainer (2026-12-24):** `run_wrapper`, manual and off by default; the threshold formula with its 90–98% clamp; the weekly reserve covers other local sessions too. Changed on request: old records without transcripts keep counting (below).
- **Before any work:** ask for `/usage`, ask about claude.ai and other sessions, write the estimate per task.
- **For Sprint 5:** `.navitok/machine_tokens.json` has no split per model. A model-specific rate needs one, and old spans can only be summed again while their transcripts exist (30 days by default).
- **Run the tests in parallel:** one process per `tests/test_*.py`, 6 at a time, takes ~7 s instead of ~24 s. The files do not depend on each other.

## Previous sprint: Sprint 3 of the field-report fixes (3a and 3b, version 1.0.8), done; pushed and tagged `v1.0.8`

- **3a, trimming hook removed:** no `PostToolUse` hook, `run.sh` ignores unknown arguments (a session that was open during an update may still call `trim`), `trim_output.py` is only the trimmer for `run.py`. `run_wrapper` (`true` or an object with the limits) switches `run.py` on. It is set by hand; setup does not offer it. An old `trim_output` that was on gets one line in `/navitok:setup`.
- **3b, all local sessions:** `scripts/overlap.py` sums the tokens of every local session in each record's span (and in the gaps between records where the weekly % rose). `calibrate.update` attaches the sums to copies of the records; `history.jsonl` is not changed. `external.usage_pair` and `session_external` use them.
- **3b, old records:** without transcripts (or not read yet) a record keeps its own tokens, is marked "no overlap data" and weighs 0.3. It still counts toward the 5 sessions and is never an outlier for its unexplained rise.
- **3b, relative error:** `sigma_rel` replaces `sigma_err` in `calibration.json`. Formulas in ROADMAP §10.1.
- **Checked on real data (copies, read only):** measured project spread 25% → 18%, confidence 0 (1.0.7 code) → 29. On nine histories the number of learned sessions is the same as with 1.0.7. First start 1.5–2 s, then 4–8 ms. Numbers in `docs/data-sources.md`, "All local sessions in a time span".
- **Checked end to end:** `run.sh start` in an isolated home with a fake parallel session: silent, right rate, no names in the file.
- **Side effect here:** `calibrate.py update` ran once in this repository, so its own `.navitok/` (gitignored) already has `machine_tokens.json`. Harmless for the installed 1.0.7.
- **Known limit, unchanged:** two overlapping sessions of the same project both see the same external usage, so the weekly profile counts it twice.
- **Cost:** 35 → 45% session, 75 → 77% weekly (estimate 4–9%), an upper bound with parallel sessions; this session was about 45% of the weighted local tokens.
- **Seen, not fixed:** `usage_read.transcript_tokens` says it accepts datetimes for `since`/`until`, but `parse_ts` returns `None` for them, so the filter is silently off. The plugin only passes strings and numbers there.
- Tests: 403 run, 1 skipped (pty on Windows).

## Previous sprint: Sprint 2 of the field-report fixes (measure only), done

- **Tables:** `docs/data-sources.md`, "Field-report measurements (Sprint 2, 2026-12-23)". No code changed. Ledger records for 1.0.7 and Sprint 2 are written.
- **Also seen, not planned:** `handoff.py write` runs alone in its request (44 of 48), so it is now navitok's largest recurring cost. One session is in the histories of two worktrees of one project.

## Previous work: patch 1.0.7 (damaged JSON, error log), done; pushed and tagged `v1.0.7`

- **Commit:** `a6c892f fix: keep recording on damaged JSON, ... (v1.0.7)`. Tests: 379 run, 1 skipped (pty on Windows), 13 new. Version 1.0.7 in `plugin.json` and `marketplace.json`. Notes in `docs/releases/v1.0.7.md`.
- **Root cause of `[stop] Invalid \escape: line 1 column 28`:** Claude's own smoke test at the end of Sprint 1, `printf '{"session_id":"x","cwd":"%s",...}' "$TEMP" | sh hooks/run.sh stop`, without `NAVITOK_HOME`. Reproduced to the same column. No real `Stop` ran at 10:20:28Z on this machine (nearest: 10:18:55 in the parallel project, 10:20:57 here, both without errors), and Sprint 1's session is in `history.jsonl`. **No record was lost.** navitok has no hand-built JSON.
- **Real bug found on the way:** a damaged `.navitok/sessions/<id>.json` lost the session at `SessionEnd`, and the next `SessionStart` deleted it. Now rebuilt from the transcript (start % and finished tasks unknown); another session's damaged file becomes `<id>.json.bad`.
- **`scripts/hookio.py`** is the one place hooks read stdin and JSON files. It logs only inside a hook, so the statusline cannot flood the log.
- **Smoke tests by hand:** build the payload with `json.dumps` and set `NAVITOK_HOME`. `tests/test_hookio.py` already covers `run.sh` with a `StopFailure` payload.
- **The old warning is cleared** (`doctor.py check` marked it seen). The installed plugin stays on 1.0.6 until it is updated.
- **Test isolation, fixed before the tag:** `run.sh start` refreshes `~/.navitok/plugin_root` through `$HOME`, so three test modules (two of them since 1.0.2) repointed the statusline launcher to this repo until the next session start. `tests/_isolate.py` now moves the whole home. The maintainer's file was put back.

## Previous sprint: Sprint 1 of the field-report fixes (release 1.0.6), done; pushed and tagged `v1.0.6`

- **Commit:** `8bac95e feat: record finished tasks when an API error cuts off a response, clearer task counter (v1.0.6)`, on top of `0a7c23f` (task credit fix). Tests: 366 run, 1 skipped (pty on Windows), 3 new. Version 1.0.6 in `plugin.json` and `marketplace.json`. Notes in `docs/releases/v1.0.6.md`.
- **Task completion at `Stop`** was already in `0a7c23f`. New here: a test for the last response before the 5-hour window closes (it fails on 1.0.5's recorder), and `StopFailure` wired to the same recorder.
- **Not confirmed:** the docs say `StopFailure` runs instead of `Stop` on an API error and list `rate_limit`, but do not say that a used-up 5-hour or weekly limit arrives that way. No limit cut-off was found in the local transcripts. Not tried live. Details in `docs/data-sources.md`.
- **Counter wording:** `tasks: waiting for usage 3/5` (statusline, panel), `task estimates: waiting for the usage model 3/5` (status). From 5/5 on, both counters as before.
- **Update commands:** run in a shell (`claude plugin update navitok@navitok`). `docs/releases/v1.0.5.md` still shows `/plugin update`, which the current reference does not list.
- **Old records 1, 9 and 11** of the real project are left as they are (maintainer's decision).
- **Plan:** ROADMAP §8 "1.0.6–1.0.x — Field-report fixes" has Sprints 1, 2, 3a, 3b, 4a, 4b and 5, and v1.3.1 has the effort/model multipliers.
- **Dogfood:** a parallel Claude Code session ran in another project during this sprint. The ledger record (`release` "v1.0.6") is a test case for the overlap detection in Sprint 3b.

## Next

1. The maintainer publishes the GitHub release for 1.0.7 (`docs/releases/v1.0.7.md`; also 1.0.6 if still open) and updates the installed plugin.
2. Sprint 3a, in a fresh session (see the top of this file).

## Open: does a used-up limit fire `StopFailure`?

The docs only mention `rate_limit`, not the 5-hour or weekly limit. Check it live the next time a limit is hit, before the session goes on or is closed:

- The records and `~/.navitok/errors.log` do not name the hook event: `StopFailure` runs the same recorder as `Stop`, and the error log only gets navitok's own hook failures. So compare times: `last.ts` in `.navitok/sessions/<session id>.json` against the limit error line in the transcript. `last.ts` at or just after the error line means `StopFailure` ran; an older one means it did not.
- Note the error line's `error` value (expected `rate_limit`) and put the answer in `docs/data-sources.md`.

## Previous work: task credit fix (field report), done; released with 1.0.6

- **Report:** the statusline showed `usage 4/5 · tasks 0/5` in a real project "after 11 records". That reading was right for 8 records. With 11 the counters are 7 and 5, so calibration is learned and the statusline shows `conf 0` instead (error spread 12.4 is above 10). `tasks` stays 0 until the usage model has 5 sessions, because task actuals need `pct_per_token`.
- **Fix (`hook_session.py`):** `observe_tasks` runs at every `Stop` and at `SessionEnd` and keeps `tasks_done`, `plan_seen` and `seen_ts` in the session state. The orphan flush records `tasks_done`. `attribute_tasks` handles parallel sessions. `continued_state` keeps a flushed session's state for 7 days, because `SessionStart` cannot tell a dead session from an open one.
- **Status:** `calibrate.skipped_lines`, from `external.usage_skip` and `calibrate.task_skip`.
- **Limits:** tasks finished after the last `Stop` of a killed session are still not recorded (their tokens are not either, so the record stays consistent). Old records are not repaired. State files written by 1.0.5 have no task list, so a session that is open during the update and flushed before its next `Stop` still loses its tasks.

## Previous sprint: 1.0.5b (act on the measurements), done; version 1.0.5 (a + b)

- **Commits:** `396ffdf fix(statusline): a window reset needs the old reset time to have passed`, `b18b6f9 feat: fit check in the prompt hook, slim SKILL.md, status reminder (v1.0.5)`. Tests 345 pass, 1 skipped (pty on Windows); 7 new. Version 1.0.5 in `plugin.json` and `marketplace.json`. CHANGELOG `[1.0.5]` covers a + b. Release notes in `docs/releases/v1.0.5.md`. **Not pushed, not tagged** (needs approval).
- **Prev-window fix (t0):** by design the file is written only by `statusline.save_snapshot`, when `window_changed` is true, never on a session change. The maintainer's file (captured 21:16:51 UTC in the current window, 1.0.5a session id) was a false positive. The likely path: a second session's payload with a 1-point lower % (24 → 23) and no `resets_at`; a `resets_at` differing by more than 300 s would also trigger it. **The file itself was gone when I looked** (nothing in the code deletes it, and no copy exists under the home folder), so the exact payload is not confirmed. The rule now: with a known old `resets_at`, a change needs `now ≥ old reset − 300 s` and a new `resets_at` that is later (> +300 s) or missing; a % drop counts only without an old reset time. Four 1.0.5a tests had modelled an impossible "reset" 2 min into a window with 10 min left; their old reset time moved to `NOW + 60`. Not changed: `hook_session._same_window` (segment splitting) still compares `resets_at` with `abs()`. A stale payload from an older window could split a segment; not seen yet.
- **Fit check in the hook (t1):** `schedule.task_fit_notice` runs `handoff.fit_check` (lazy import) on the first `todo` task in plan order (a `doing` task is skipped: it has already started). `fit_key` `<task>:fits|no-fit` in `schedule.json`. Only a change to no-fit prints `navitok: next task <id> does not fit: it needs up to …`. It is left out when the release-level "no longer fits" notice fires in the same prompt. UNKNOWN keeps the old key and is silent. Hook time median 91 → 96 ms.
- **ROADMAP render (t2):** already happened on every recompute (written only when the text changed). New test: a status edit shows up at the next prompt. The only change is that the skill no longer asks for `render` during work. The checkpoint flow still runs `render`.
- **SKILL.md (t3):** 5.0 KB (target 6–7 KB). **Deviation to review:** the plan flow also moved, to `references/planning.md` (with Superpowers and Graphify), because the working-session core does not need it and keeping it would have left ~9 KB. `commands/plan.md` and `commands/setup.md` point to the references. A test caps SKILL.md at 7 KB.
- **Wording (t4):** already aligned in 1.0.5a; `handoff.py` now uses `usage_read.MAX_AGE_S`. The skill matches "over 10 min old".
- **SessionStart reminder (t5):** `handoff.REMINDER` replaces "Run handoff.py fit before the next task". The 600-character cap now trims the resume text, not the reminder.
- **Split:** lite mode and the break-even note are in ROADMAP §8 as **1.0.5c (proposed)**. Lite mode needs a definition from the maintainer. The before/after overhead numbers need new sessions on 1.0.5 (rerun `measure_overhead.py`, then README).
- **Hook docs:** no new hook event or output field. The prompt hook still prints plain stdout on exit 0 (already recorded in `docs/data-sources.md`).

## Next

Approval for push + tag `v1.0.5` (1.0.2–1.0.5 tags: only v1.0.4 is pushed). Then 1.0.5c once defined, or v1.1.0.

## Previous sprint: 1.0.5a (measure, previous window reading, wording), done

- **Commit:** `50dbbb9 feat: keep the previous window's last reading, overhead measurement, stale wording (1.0.5a)`. Tests 338 pass, 1 skipped (pty on Windows); 12 new. **No version bump:** CHANGELOG has `[Unreleased] - 1.0.5a`; the version moves to 1.0.5 with 1.0.5b. Not pushed, not tagged.
- **Overhead table** in `docs/data-sources.md` ("navitok's own overhead"), anonymised as the maintainer asked ("a real user project", no paths, project or task names). `scripts/dev/measure_overhead.py` reruns it (numbers only; `--exclude Desktop-navitok` to skip this repo's own sessions, which only mention the scripts). Main findings: the fit check costs 1.7–7.1% of a session's own tokens (an extra round trip that re-reads the whole context), and all 33 checks returned `FITS`. `SKILL.md` (16.7 KB, loaded whole) comes second. **Correction to the table shown in chat:** for commands run as a session's first message, "context added" now counts growth within the turn (plan 5–13k, setup 9–16k, status ~0.7k, checkpoint ~2.2k), not the system prompt.
- **Previous window reading:** `statusline.save_snapshot` stores `session_id` and `transcript_path` in every snapshot. On a window change (`window_changed`: `resets_at` moved > 300 s; without it, the old reset time has passed or the % dropped) it writes the old snapshot to `.navitok/usage_snapshot_prev.json` with `tokens`/`by_model` summed from its transcript up to `captured_at` (once per window; lazy `usage_read` import). The transcript path is not copied into the prev file. `hook_session`: `previous_point` (same session only, tokens known), `close_previous_window` (extends the old segment, or creates the from-start segment) in `on_stop`, `on_end` and the orphan flush; `end_for_window` swaps an end reading from a later window for the last segment's reading and notes `end: last reading before the window reset (<ts>)`. CLI: `python scripts/usage_read.py previous [--snapshot ...]`. ROADMAP §6.1 tells manual sprints to use it.
- **Not verified live:** no real window reset happened during the sprint. The first real reset in this repo (the statusline points at `scripts/statusline.py` here) should leave `.navitok/usage_snapshot_prev.json`; worth a look next session.
- **Wording:** panel `(over 10 min old)`, ROADMAP line "(Last usage reading is over 10 min old: it refreshes while the statusline runs, or give a /usage reading.)", fit line "Last usage reading is over 10 min old: ask for /usage if unsure." `SKILL.md` matches on "over 10 min old". `handoff.py` hardcodes "10 min" (it does not import `usage_read`).
- **Decision to review:** no version bump for an "a" sprint (see above).

## Planned then: 1.0.5b (act on the measurements)

ROADMAP §8 "1.0.5b", direction from the maintainer: fit check moves into the `UserPromptSubmit` hook (one line only when the next open task does not fit; `handoff.py fit` stays for manual use, the skill stops running it), the hook re-renders `ROADMAP.md` when `plan.json` changed, `SKILL.md` slimmed to ~6–7 KB (Superpowers, Graphify, trimming, statusline, panel, setup into references), SessionStart reminder. Checkpoint and setup unchanged. Afterwards rerun the script on new sessions and put before/after numbers in the README. Check the hook rules in CLAUDE.md (silent unless changed, never writes `plan.json`) and the hooks docs before coding.

## Previous sprint: 1.0.4 = Sprint B (visibility and docs), done

- **Commit:** `09206ff feat: hook error log, recording health, calibration counters (v1.0.4)`. Tests 324 pass, 1 skipped (pty on Windows); 11 new in `tests/test_errlog.py`. Version 1.0.4 in `plugin.json` and `marketplace.json`. Release notes in `docs/releases/v1.0.4.md`. **Not pushed, not tagged** (needs approval; 1.0.2 and 1.0.3 are not pushed either).
- **Error log:** new `scripts/errlog.py`. All five hook entry points (`hook_session`, `schedule` hook, `calibrate` hook, `handoff` hook, `trim_output` hook) call `errlog.record` and still exit 0. The import is lazy, inside `except`, so the fast paths are unchanged. "Unseen" = lines newer than the timestamp in `~/.navitok/errors.seen`. Only `doctor.py check` (the CLI) writes that file, after printing. The statusline stats the two files and reads the log only when it is newer than the marker.
- **Recording health:** `doctor.check_recording`, the 5th row (gap count on a clean machine is now 8). It excludes `kind: "external"` records.
- **Counters:** `calibration.json` gains `n_usage` (`external.usage_samples`, i.e. the `pct_per_token` inputs) and `n_external`. `n_records` and `sessions` exclude external observations; `weekly_ratio` and `external.profile` still see them. `/navitok:status` shows `usage model u/5 · task estimates t/5`. **Deviation to review:** the statusline and the watch panel use the short `usage u/5 · tasks t/5`, because the long label truncated the panel line. The statusline shows `conf N` only when `learned` (before, `conf 0` appeared once `calibration.json` existed). An old `calibration.json` without `n_usage` shows 0 until the next SessionStart refresh.
- **Stale wording:** `calibrate.reading_note`: "last reading is over 10 min old: it refreshes while the statusline runs, or give a /usage reading". `commands/status.md` follows it. **Not reworded:** `schedule.py`'s ROADMAP line "(Usage reading is stale.)", `handoff.py fit`'s line (the SKILL rule matches on it), and the panel's "(stale)".
- **Tests isolation (new rule):** every test module imports `tests/_isolate.py`, which sets `NAVITOK_HOME` to a temp folder. The first run without it wrote `errors.log`/`errors.seen` into the real `~/.navitok/`; I deleted those two files (they did not exist before). New test modules must import `_isolate` too.
- **Pre-existing failure fixed:** `test_dogfood_ledger_calibrates` failed on the committed 1.0.3 HEAD (v1.0.3's dogfood record computes ~14% external). It now checks the median, not the max. Please confirm that's acceptable.
- **Lesson again:** a Python heredoc edit failed to match; the Edit tool worked. sed was fine for single-line test changes.

- **Review (answered by the maintainer):** (1) short labels accepted; (2) median test accepted, the 5% assumption was wrong, not the code; (3) isolation: `tests/test_isolation.py` fails if a test module does not import `_isolate`, and CI checks afterwards that the runner's real `~/.navitok` has no `errors.*`; (4) "stale" stays where the skill matches on it for now. The wording is aligned in 1.0.5 (ROADMAP §8 item), with the `SKILL.md` match changed in the same commit.
- **Dogfood:** record written, but the session % is unknown. The 5-hour window reset at 19:50, after the sprint ended (19:37) and before the end reading, so `account_session_pct_end` is null. Weekly 40→41.
- **Released:** `main` pushed, tag `v1.0.4`. The CI result is in the maintainer's chat.

## Previous sprint: 1.0.3 = Sprint A (recording and calibration fixes), done

- **Commit:** `8c2f130 fix: late baseline and window-reset parts so calibration can start (v1.0.3)`. Tests 313 pass, 1 skipped (pty on Windows); 13 new. Version 1.0.3 in `plugin.json` and `marketplace.json`. Release notes in `docs/releases/v1.0.3.md`. **Not pushed, not tagged** (needs approval). `origin/main` already has 1.0.2, but there is no `v1.0.2` tag.
- **Evidence (real Windows project, read only, nothing copied):** 5 records, 4 with tokens, but only 2 had a usable account delta. Causes: (1) the start reading was missing (`.navitok/` was created mid-session); (2) a start reading 14 h old from a window that had already reset (56 → 3, discarded); (3) an empty record from a resume. `pct_per_token` needs 5 usable sessions, so calibration stayed at "0 of 5".
- **Disproved with evidence:** the Ü path (transcripts found, snapshot written, real `statusLine` command runs under `sh`); shell/quoting; missing `SessionEnd` (already recovered); re-plan orphaning history (`plan.py` never touches it). Details in `docs/data-sources.md` "Session readings and windows".
- **Check B (second gate, the maintainer's suspicion "skill not loaded in plain sessions"):** not confirmed in this project. Every session invoked `/navitok:*` commands, 32 tasks are `done` in `plan.json`, and the records hold 24/2/3/0 finished, estimated tasks. Once `pct_per_token` exists, 3 old records count. The risk remains for users who never run a navitok command; see 1.0.5.
- **Design:** `state["segments"]` in the session state file; `parts` in the record only when they add something (a late baseline, or more than 1 segment). `external.usage_pair` is used by `pct_per_token`; `account_delta` prefers parts. Window = `session_resets_at` ± 300 s, else "% did not drop".
- **Decisions (answered by the maintainer, done in 1.0.3):** (1) A start reading is used only if it is at most 15 min old (`START_MAX_AGE_S`), otherwise the first fresh reading is the baseline. (2) Empty records (no tokens, no finished tasks) are not session records; if the account % rose, they are written as `kind: "external"` observations with `external_pct` = the rise. (3) Tokens between the last reading before a reset and the first after it stay out of the parts.
- **For Sprint B:** `calibrate.py` `n_records` still counts `kind: "external"` records; the two counters should exclude them.
- **Dogfood:** the end reading (32/40) was taken before decisions 1 and 2 were coded, so their cost is not in the record (noted there).
- **Not changed:** the "reading stale" message. Readings are stale after 10 min without a statusline render, and the SessionStart reading is always old. Recording no longer depends on it, but how status words it belongs to Sprint B.
- **Lesson again:** quoted heredocs with Python `'''...'''` turned `\\` + newline and `"\\n"` into real characters, twice. Use the Write/Edit tools for Python source.

## After B: 1.0.5 (overhead feedback), not planned yet

plan/status/checkpoint and the per-task fit check cost tokens, which can exceed the savings on small jobs. **Measure first**, then slim `SKILL.md`, skip the fit check when far from the limit, and add a break-even note. Candidate in the same item: the SessionStart handoff line carries a short reminder (statuses, fit check), for sessions where the navitok skill is never loaded (check B did not confirm this in practice, but nothing guards it).

## Previous sprint: 1.0.2 (patch for current users), done

- **Commit:** `ee2f15d feat: stable statusline launcher, manual reading kept, CI (v1.0.2)`. Tests 302 pass, 1 skipped (the pty test on Windows); 12 new. Version 1.0.2 in `plugin.json` and `marketplace.json`. Release notes in `docs/releases/v1.0.2.md`. **Not pushed, not tagged:** push and tag need the maintainer's approval.
- **Statusline survives updates (t1):** stable launcher, the maintainer did not pick between the two options, so I went with my recommendation. Docs (recorded in `docs/data-sources.md`): `CLAUDE_PLUGIN_ROOT` is the versioned `cache/<mkt>/<plugin>/<version>/`, which is removed 14 days after an update; `CLAUDE_PLUGIN_DATA` survives updates but is not available to Bash tool commands; `statusLine.command` gets no `${...}` expansion. Result: `setup --apply` writes `~/.navitok/navitok-statusline.py` (a copy of `scripts/statusline_launcher.py`) plus `~/.navitok/plugin_root`. The launcher runs that root, or else the newest non-`.orphaned_at` navitok in the plugin cache, or else prints nothing. `run.sh start` runs `statusline.py refresh` when the launcher exists or `CLAUDE_PLUGIN_DATA` is set. It updates `plugin_root`, and it prints one line (once per setting and root; marker in `${CLAUDE_PLUGIN_DATA}/statusline-notice.json`) when the setting points at another version's `scripts/statusline.py`. The doctor shows that case as the gap `navitok-old`. Live: `run.sh start` with a temp HOME and an old 1.0.1 setting printed the line once, then stayed silent.
- **Decisions to review:** (1) A `--plugin-dir` session repoints `plugin_root` to the dev folder until the next normal session. (2) The notice goes to Claude's context, like the handoff line, with "tell the user once". (3) The maintainer's own `statusLine` points at this repo's `scripts/statusline.py`, so no notice fires in dev sessions. It was **not** changed: switching it to the launcher needs approval (`python scripts/statusline.py setup` shows the change).
- **t2:** `find_shell` moved to `scripts/posix_shell.py`, because `doctor` imports `statusline` and importing back would be circular. `doctor.find_shell` is still re-exported. `run_wrapped` uses it on Windows.
- **t3a:** `.navitok/usage_manual.json` is written by `schedule.py recompute --session-pct/--weekly-pct`. `account_usage` picks it up automatically next to the snapshot path, so every caller (hooks, schedule, doctor) gets it. It wins whenever it is fresher than the normal choice.
- **t3b:** in `on_stop` with no state, the start is the transcript's first message with zero tokens. The start account reading is `None` (the record notes "start: no account reading").
- **t4 CI:** `.github/workflows/tests.yml` (checkout@v5, setup-python@v6; action versions not checked against their repos). Matrix: 3 OS × {3.10, 3.x}. `tests/test_watch_pty.py` is skipped on Windows. **Not run yet:** the first push will show whether Linux and macOS pass, since the suite has only ever run on Windows. There is no WSL here.
- **t5:** `assets/icon.png` (512 px gauge, drawn by `docs/images/generate.py` with the stdlib), `"icon"` in `plugin.json`, and `claude plugin validate .` passes (only the local `CLAUDE.md` warning). The README images are SVG renders of the existing real text output, labelled as renders. A real screen capture or GIF is still open if wanted.
- **Also:** two literal backspace characters (`System32\bash.exe`) in `CHANGELOG.md` and `docs/data-sources.md` were fixed. Lesson again: a quoted heredoc with a Python `'''...'''` string turns `\n` and `\b` into real characters. Write such scripts with the Write tool and use `chr()`.
- ROADMAP 1.0.2 boxes left unticked, as before.

## Next (not planned yet, needs approval)

Push `main` and tag `v1.0.2`, then watch the first CI run and fix any Linux/macOS failures (could be 1.0.3). Then v1.1.0 (seed from all dogfood records). Still open: a live curses run (now covered by CI once it is green), and the decision on Graphify's local `CLAUDE.md` section and `.claude/settings.json`.

## Previous sprint: 1.0.1 (Git Bash check, context hint, cleanup), done

- **Commit:** `6ad2f30 feat: Git Bash check, context-size hint, LF JSON (v1.0.1)`. Tests 290/290 (12 new: 6 shell in `tests/test_doctor.py`, 5 context hint in `tests/test_statusline.py`, 1 LF in `tests/test_plan.py`). Version 1.0.1 in `plugin.json` and `marketplace.json`. Release notes in `docs/releases/v1.0.1.md`; the maintainer publishes the GitHub release. Push of `main` and tag `v1.0.1` (on `6ad2f30`) were approved, and they run after the dogfood record commit.
- **Git Bash (t1):** `doctor.py check` has a new **required** `shell` row, second after Python. On Windows it checks `CLAUDE_CODE_GIT_BASH_PATH`, then `sh`/`bash` on `PATH` (it skips anything under System32, which is WSL), then `<Git>\bin\bash.exe` found from `git.exe`'s parents, and runs `sh -c 'echo ok'`. That probe is the only command the doctor runs, and the docstring says so. When it is missing, the fix links Git for Windows and shows `winget install --id Git.Git -e`. The README Install section has a Windows paragraph. Hooks docs verified: shell form runs in `sh -c`, or in Git Bash on Windows, with PowerShell as the fallback (recorded in `docs/data-sources.md`). Live: ✅ on this machine (Git's `usr\bin\sh.EXE`).
- **Context hint (t5):** `ctx 160k · checkpoint + new session` is appended to the segment once `context_window.total_input_tokens` (documented; the `current_usage` input sum is the fallback) reaches `context_hint_tokens`. The default is 150000, and `0`/`false` turns it off. **Deviation to review:** the key is top-level `context_hint_tokens`, not `statusline.context_hint_tokens` as I proposed, because `config.json`'s `statusline` key is already a boolean (set by the wizard). It also shows on the "no schedule yet" line. The statusline now reads up to four small files (`config.json` added). Live: a temp project with 163,200 tokens showed `navitok: no schedule yet · ctx 163k · checkpoint + new session`; with 3,200 tokens there was no hint.
- **Cleanup:** `ledger.jsonl.lock` untracked, `*.lock` gitignored. The personal path was replaced in the CHANGELOG and this file (current files only, no history rewrite, as decided). `plan.py` `_write_json` uses `newline="\n"`.
- **Not done:** `statusline.py run_wrapped` still finds the shell with `which("sh") or which("bash")` and does not use the doctor's Git-location fallback. Images, the icon and ROADMAP checkboxes are also not done.

## Previous sprint: v1.0b (release 1.0.0), done

- **Commits:** `c76adaa docs: Built with navitok table covers all 16 measured sprints`, `1dd0477 release: v1.0.0`. Tag **`v1.0.0`** pushed (annotated). `main` is pushed to `origin` (public repo, as the maintainer confirmed). Tests 278/278.
- **README "Built with navitok":** all 16 measured sprints. v0.0–v0.8: 2 of 9 inside the range, mean absolute error 6.1. v0.9–v1.0a: 7 of 7 inside, 2.1. The column header was corrected: these are absolute errors, not signed ones.
- **Install test:** `claude plugin validate .` passes, with two warnings: `CLAUDE.md` in the local working tree only, not in the GitHub copy; and no icon, skipped by the maintainer's decision. `claude plugin marketplace add RetraysSs/navitok` and `install navitok@navitok` ran with `CLAUDE_CONFIG_DIR` pointed at a scratch folder: installed and enabled 0.13.0, all four commands present, the installed `doctor.py check` ran, and the hash of the real plugin registry was unchanged. That isolated config is not logged in, so `/navitok:plan` was run from the GitHub-installed copy through `--plugin-dir` in an empty folder: 4 releases, all fit. The maintainer then installed from GitHub with their real config and ran `/navitok:plan` in an empty folder: 3 releases, files written, nothing done without approval. All three are listed in the README.
- **Screenshots:** decision (b). The README has real text output (statusline segment, one `watch.py --once` frame) for the sample project. The panel's clock and reset lines are left out, because they show the machine's time-zone name. Images are planned for 1.0.1.
- **Release notes:** `docs/releases/v1.0.0.md` (committed). The maintainer pastes them on GitHub; `gh` is not installed.
- **Not done:** the ROADMAP v1.0 checkboxes are left unticked, as for every sprint.

## Previous sprint: v1.0a (fast trim off path, README, examples), done

- **Split:** v1.0 is `M` and partly outward-facing, so it was split into v1.0a (this) and v1.0b (release steps). Noted in ROADMAP v1.0.
- **Commits:** `70be5b9 perf(hooks): fast off path for the trim hook`, `0256052 docs: v1.0 README, examples and ROADMAP without CLAUDE.md`. Tests 278/278 (3 new in `tests/test_run_sh_fast.py`).
- **Trim hook (the maintainer's first task):** kept registered. `run.sh trim` decides "off" with shell builtins only (no fork, no Python). Every other config layout falls through to Python, which checks the config before its heavier imports. Measured: **231 ms → 19 ms** per Bash call with trimming off (Claude Code's own timing: 60 ms). On: ~236 ms, unchanged. Table and method in `docs/data-sources.md`.
- **Behaviour change to review:** the shell fast path reads `$CLAUDE_PROJECT_DIR/.navitok/config.json` and `./.navitok/config.json`, not the payload `cwd`. Verified live that `CLAUDE_PROJECT_DIR` is set for plugin hooks. A `.navitok/` that exists only in the session's current folder is no longer seen; trimming was only meant for the project root anyway. The hook tests now set `CLAUDE_PROJECT_DIR`, as Claude Code does.
- **ROADMAP §2.2/§9:** no longer tell anyone to read `CLAUDE.md`; they point to §5, §6.1 and the README. The contributor rules from `CLAUDE.md` are in README "Contributing". The local `CLAUDE.md` is unchanged.
- **README:** rewritten for 1.0. "Built with navitok" uses the real REPORT.md numbers: 15 sprints; 2 of 9 inside the range for v0.0–v0.8, 6 of 6 for v0.9–v0.13; mean error 6.1 then 2.5 points. The install commands are not tested yet (v1.0b). There are no screenshots yet; the statusline example is a text line.
- **examples/:** `pro-strict/` and `max5x-flex/` (same todo-cli project) were generated with `plan.py config` + `price`. Their estimates are real script output.
- **Small finding:** `plan.py`'s `_write_json` (and the doctor wizard through it) writes CRLF on Windows (`write_text` without `newline`). `.gitattributes` normalises it in the repo. It's harmless for JSON, but could be fixed with `newline="\n"`.
- **Local cleanup:** the headless check session was removed from `.navitok/history.jsonl`, and its `config.json`, `logs/` and `calibration.json` were deleted.

## Previous sprint: v0.13 (`/navitok:setup`, doctor, wizard), done

- **Commit:** `8769bd5 feat(setup): doctor and first-run wizard (v0.13.0)`. Tests 275/275 (9 new in `tests/test_doctor.py`).
- **What it does:** `doctor.py check` is a read-only ✅/❌ table covering Python (the only required item), `.navitok/` state, usage source and freshness, statusline (navitok, custom-not-wrapped or none; project-local > project > user), trimming, Superpowers, and Graphify (CLI + graph). Each gap has why it helps and the command to fix it. `doctor.py wizard` writes plan, mode, statusline and trimming to `config.json` only and explains both trimming paths. The statusline change is only proposed, via `statusline.py setup` without `--apply`. `commands/setup.md` points to the new **Setup** section in `SKILL.md`, which says to run nothing without explicit approval of that command.
- **Acceptance:** a clean machine is simulated in tests (empty home and project, no CLI): all 6 gaps reported, both folders untouched. A CLI run with an empty `HOME`/`USERPROFILE` and a minimal `PATH` exits 0. Live: `/navitok:setup` in `claude -p --plugin-dir` in an empty folder ran the doctor, reported the gaps correctly, asked the wizard questions with both trimming paths, installed nothing and created nothing.
- **Verified, in `docs/data-sources.md`:** settings precedence from the docs. Install commands from each tool's own README (Superpowers 7.0.2, graphifyy 0.9.120), not from memory.
- **Decisions to review:** a fix command is marked `$ ` in the JSON (notes are not). Trimming off and missing optional tools show as ❌ "not set up", while only Python counts as required. The trim hook is still always registered (it probes Python on every Bash call); registering it only when enabled was not done (not in the sprint's checklist). ROADMAP v0.13 boxes left unticked, as before.

## Previous sprint: v0.12.1 (trim wrapper for failing commands), done

- **Commit:** `d8fb877 fix(trim): run.py wrapper for failing commands (v0.12.1)`. Tests 266/266 (9 new in `tests/test_run.py`).
- **Live check of v0.12 (before the patch):** `claude -p --plugin-dir .` with `trim_output` on, debug log read. Exit 0, 303 lines: `PostToolUse:Bash ... replaced tool output`, so Claude got the marker plus 6 lines (`updatedToolOutput` for Bash is **verified**). Exit 1, same output: `outcome=error`, no `PostToolUse` at all, so Claude got all 303 lines. The hooks docs confirm `PostToolUse` is success-only, and `PostToolUseFailure` can only add `additionalContext`.
- **Fix, as the maintainer specified:** `scripts/run.py -- CMD ...` (no hook) runs the command, trims with the same trimmer, saves the full log and exits with the real code. The `SKILL.md` rule says to run tests and builds through it when `trim_output` is on. The hook is kept for long successful output. Both paths are documented in the CHANGELOG, `docs/data-sources.md`, ROADMAP v0.12, `SKILL.md` and the README.
- **Live acceptance:** the failing 303-line command through `run.py` in `claude -p --plugin-dir .` gave Claude exit code 1 and 7 lines, with the assertion and `FAILED (failures=1)` kept and the 308-line log saved.
- **Local cleanup:** the 5 headless test sessions were removed from `.navitok/history.jsonl` (only `a1f8d2b7` is left). The `calibration.json`, `logs/` and `config.json` they created were deleted.
- **Lesson:** `Path.write_text` on Windows writes CRLF. `.gitattributes` normalises on commit, but the working copy was restored with `git checkout`. Use the Edit tool, or `newline="\n"`.
- **Decisions to review:** `run.py` trims whenever it is called, even when `trim_output` is off, because calling it is an explicit choice; it still uses the config overrides. It shows nothing until the command ends. A single argument runs in the platform shell (cmd.exe on Windows when called from Python).

## Previous sprint: v0.12 (Output trimming hook), done

- **Commits:** `d10c4f4 feat(ledger): record predicted scope next to actuals; plan.json write rule` (the maintainer's v0.11 review items 2 and 3, as asked), then `5fa88b1 feat(hooks): optional output trimming (v0.12.0)`.
- **Tests:** 257/257 pass (13 new in `tests/test_trim_output.py`, 2 in `tests/test_graphify.py`). Every commit ran only after the test command's own exit code was 0, and after `git diff --cached` showed no `CLAUDE.md`, `.claude/` or `graphify-out/`.
- **Acceptance:** a real generated 400-test unittest run with one failure (~410 stderr lines) is trimmed to under 80 lines. The assertion message, the failing test's name and the `FAILED (failures=1)` summary are kept, and the full output is in `.navitok/logs/`. Graphify's real `PreToolUse` hook (`graphify hook-guard search`) and navitok's `PostToolUse` hook ran concurrently on one Bash call: both exit 0, Graphify still returns its `additionalContext`, and our output is trimmed.
- **Graphify in use this session:** `graphify-out/` is gitignored, and the graph of this repo was built with `graphify update .` (910 nodes, 1867 edges, no LLM). `graphify claude install` was run with the maintainer's approval. Its `PreToolUse` hook was live during the sprint and added a nudge to every Bash call. I did not run `graphify query`/`apply` for this sprint's tasks; the graph was used for the hook test.

### Local changes from Graphify's install (not committed, need the maintainer's decision)

- `CLAUDE.md` (gitignored): an 11-line `## graphify` section was appended. The pre-install copy is in this session's scratchpad (`.../scratchpad/backup/CLAUDE.md`). Remove it with `graphify claude uninstall`, or keep it.
- `.claude/settings.json` (new, untracked): Graphify's `PreToolUse` (`Bash|Grep`, `Read|Glob`) and `SessionStart` (`compact`) hooks. Listed in `.git/info/exclude` (local only) so it cannot be staged by accident.
- Also in the local `CLAUDE.md`: the maintainer's new rule that scripts change `plan.json` only through user-run apply/ingest commands, never from hooks (also in ROADMAP §4.1, committed).

### Decisions to review

- **Mechanism: `PostToolUse` + `updatedToolOutput`**, not `PreToolUse` + `updatedInput`. Checked against the hooks docs: `updatedInput` replaces the whole input, matching hooks run in parallel with no documented winner, and auto mode can deny a changed call. `PostToolUse` never changes the command, so it cannot race Graphify's hook. The trade-off: the command's full output is still produced (the saving is in context, not in run time).
- ~~Not verified live yet~~: verified in v0.12.1 for exit 0. A failing command never reaches the hook (see v0.12.1).
- Defaults: `max_lines` 120, `head` 10, `tail` 40, `context` 3, `keep_logs` 20. The error regex is broad (it matches `error`, `fail`, `assert`, `cannot`, ...), which errs toward keeping lines.
- `run.sh trim` probes Python on every Bash call even when trimming is off (two short Python starts). Acceptable for now; `/navitok:setup` (v0.13) could register the hook only when it is enabled.
- `files_predicted` / `lines_predicted` are recorded by the session hook from `task.scope`. Calibration does not learn from them yet (as agreed).
- ROADMAP v0.12 checkboxes were left unticked, as before.

### Still open from v0.11

- Lines are recorded, not priced (agreed). Broad scope (agreed for now). The map release sizes are low-confidence guesses (agreed).

### Earlier decisions still open (v0.10)

- ×1.5 for subagent-driven is a guess; `--execution auto` assumes subagents; the script writes the `plan.json` draft; type and size are inferred from keywords and step counts.

### Known issue (v0.5 schedule, found in v0.6) — fixed in 1.0.2

- **A manual `/usage` reading does not survive the next prompt.** `schedule.py recompute --session-pct N` writes it to `schedule.json`, but the `UserPromptSubmit` hook then recomputes from the (stale) usage cache and overwrites it. The fit check then reads the stale number again. Fix in v0.7 or v0.8: persist the manual reading (e.g. a `manual` snapshot in `.navitok/` with a timestamp) and let `account_usage` prefer it while it is fresher than the cache.

### Known issue (v0.2 recorder, not fixed: out of scope)

- **Fixed in 1.0.2.** When `/navitok:plan` creates `.navitok/` partway through a session, `SessionStart` was skipped (no folder yet), so the first snapshot comes from `Stop`, after the work. The record then shows **0 local tokens**. Seen in the sample project's `history.jsonl`. A fix fits v0.5 or v0.6: take the start snapshot from the transcript's first message instead.

### Lessons (v0.2–v0.5) (keep in mind)

- **Hook stdin is UTF-8.** Python on Windows decodes stdin with the ANSI code page (cp1254 here), so always read `sys.stdin.buffer`. Test with non-ASCII paths: the maintainer's home folder has a non-ASCII name (e.g. `C:\Users\ÜSER`).
- To check whether a hook ran, look at the `system` / `stop_hook_summary` record in the transcript. Silent successful hooks leave no other trace.
- **The usage cache (`~/.claude.json`) is effectively frozen.** Neither `/usage` nor a new session refreshed it. The account-wide % in automatic records is unreliable until the statusline snapshot exists (v0.8). Manual `/usage` stays ground truth for the dogfood ledger.
- CLI output must be UTF-8 (`sys.stdout.reconfigure`), or the Bash tool and tests get garbled text on Windows (v0.4).
- Because the usage cache is frozen, the `UserPromptSubmit` hook in a real session will usually see a **stale** reading (`usage_stale: true`) until v0.8's statusline snapshot exists. `schedule.py recompute --session-pct N --weekly-pct N` feeds a manual `/usage` reading (v0.5).

## Notes

- Use `python`, not `python3`, on this machine. The code must stay 3.10-compatible.
- `.navitok/` in this repo is local and gitignored. The hooks record our own dogfood sessions there when Claude Code runs with `--plugin-dir .`.
- Token windows: `python scripts/usage_read.py tokens <transcript> --since <ISO> --until <ISO>`.

## Repository history note

- On 2026-11-24 all local commits after the initial commit were rewritten to remove AI co-author trailers, at the maintainer's request. Content is unchanged, but the hashes changed.
- The pre-rewrite commits are on the local branch `backup/before-trailer-removal`. The maintainer may delete it.
- **Commit rule:** never add `Co-Authored-By` or any other AI attribution line.
- `CLAUDE.md` was then removed from the whole history, at the maintainer's request. It is **local-only** now: gitignored, kept on the maintainer's machine, and still read by Claude Code from the working tree. The pre-removal history is on the local branch `backup/before-claude-md-removal`.
