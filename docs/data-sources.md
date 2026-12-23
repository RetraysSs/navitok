# Data sources and verified Claude Code facts

Every Claude Code field navitok relies on is recorded here with its source and the date it was checked.
Undocumented sources are marked **unstable** and may only be used behind an adapter with a fallback.

The usage-source evaluation is done in sprint v0.1.

## Plugin manifest (checked 2026-11-24)

Source: https://code.claude.com/docs/en/plugins-reference, https://code.claude.com/docs/en/plugin-marketplaces. Status: **documented**.

- `.claude-plugin/plugin.json` is optional. Only `name` is required: kebab-case, and must not start with `claude-` or `anthropic-`.
- Optional fields used: `version`, `description`, `author` (`{name, email?, url?}`), `license` (SPDX), `keywords`. Unknown top-level keys are stripped and trigger a validator warning.
- These are discovered automatically at the plugin root: `skills/<name>/SKILL.md`, `commands/*.md`, `agents/*.md`, `hooks/hooks.json` (top-level `"hooks"` key).
- Skills are namespaced as `/<plugin>:<skill-dir>`, so `skills/navitok/` becomes `/navitok:navitok`.
- `.claude-plugin/marketplace.json` requires `name`, `owner` (`{name}`) and `plugins[]`. Each plugin entry requires `name` and `source`. `"source": "./"` points to the repo root.
- Validation: `claude plugin validate <path>` (add `--strict` to turn warnings into failures).

### Commands and skill content (checked 2026-11-24, for v0.4)

Source: https://code.claude.com/docs/en/plugins-reference and https://code.claude.com/docs/en/slash-commands, partly verbatim.

- `commands/` (flat Markdown command files) is still supported. Verbatim: "Prefer `skills/` for new plugins." Custom commands "have been merged into skills", and existing command files keep working.
- `${CLAUDE_PLUGIN_ROOT}` is substituted "Anywhere in the Markdown body" of skill, command and agent content (verbatim). These variables are **not** in the environment of Bash tool commands, so the body must spell the path out.
- `$ARGUMENTS` holds the command arguments *(from a summary, confirmed live)*. Frontmatter `description` and `argument-hint` are supported *(summary)*.
- **Observed live (v0.4 acceptance, Claude Code 2.1.331):** `commands/plan.md` in plugin `navitok` runs as `/navitok:plan`, both with `-p` and interactively. The `${CLAUDE_PLUGIN_ROOT}` path was substituted, and the agent ran `plan.py` through it.

## Hooks (checked 2026-11-24, Claude Code 2.1.331)

Source: https://code.claude.com/docs/en/hooks. Status: **documented**. The page is ~290k characters and only partly read verbatim. Items marked *(unverified)* came from a summary and **must be re-checked against the page before they are used** (v0.2, v0.5, v0.12).

- Events include `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `Stop`, `SubagentStop`, `PreCompact`, `PostCompact`, `PreModelSwitch`, `PostModelSwitch` and `SessionEnd`, among others.
- Plugin hooks live in `hooks/hooks.json`. `${CLAUDE_PLUGIN_ROOT}` is substituted in `command`/`args` and exported as an environment variable. `${CLAUDE_PLUGIN_DATA}` is a persistent data directory *(unverified)*.
- `timeout` is in seconds. The default for `command` hooks is 600, lowered to **30 for command hooks on `UserPromptSubmit`**. navitok's Tier-0 hook must finish well under that.
- Common input fields: `session_id`, `transcript_path`, `cwd`, `hook_event_name`, `permission_mode`, `effort` *(unverified)*. Hooks can therefore find the transcript, and `effort` can fill the ledger field.
- `SessionStart` / `UserPromptSubmit` stdout, or `hookSpecificOutput.additionalContext`, is added to Claude's context *(unverified)*. This is the Tier-1 notice channel.
- `Stop` input has `last_assistant_message`, because `transcript_path` may lag behind *(unverified)*.
- `PreToolUse` can rewrite tool arguments via `hookSpecificOutput.updatedInput`. `PostToolUse` may replace output via `updatedToolOutput`. Verified on 2026-11-26, see "Output trimming" below.
- **No hook input carries rate-limit / usage %.** `SessionStart` on resume reportedly carries `context_tokens` *(unverified)*.

### Hooks re-verification for v0.2 (checked 2026-11-24, verbatim sections)

Source: https://code.claude.com/docs/en/hooks, the SessionStart, Stop, SessionEnd, exit-code and plugin sections, read verbatim. This supersedes the *(unverified)* marks above for these items.

- **Common input:** `session_id`, `prompt_id`, `transcript_path`, `cwd`, `scratchpad_dir`, `permission_mode`, `effort` (an object with `level`), `hook_event_name`. There is no `model` in the common fields.
- **`SessionStart`:**
  - Matchers / `source` values: `startup`, `resume`, `clear`, `compact`, `fork`. Input may include `model`, and on resume/fork also `context_tokens`.
  - Plain stdout **is added to Claude's context**. So navitok's SessionStart recorder must print nothing.
- **`Stop`:** "Runs when the main Claude Code agent has finished responding." It runs **after every response**, not once per session. It does not run on user interrupt (API errors fire `StopFailure`). Omitting `decision` lets Claude stop normally.
- **`StopFailure`** (checked 2026-12-23, Claude Code 2.1.357; used since 1.0.6): "Runs instead of Stop when the turn ends due to an API error." Common input plus `error` (`rate_limit`, `server_error`, `invalid_request`, …), optional `error_details` and `last_assistant_message` (the error text). Output and exit code are ignored, except `terminalSequence`. navitok runs the same recorder as for `Stop`, with no matcher.
  - **Not stated in the docs:** that a used-up 5-hour or weekly limit arrives as `rate_limit`. The docs' example is "API Error: Rate limit reached", and no limit cut-off was found in the local transcripts to check it. Since 2.1.234 an interactive session can also wait for the reset and continue by itself, and a wrap-up allowance can let Claude finish normally (then `Stop` runs). A session that is closed normally while waiting is covered by `SessionEnd`.
- **`Interrupt`** (Claude Code 2.1.335+, checked 2026-12-23): runs when the user or the system interrupts a turn. Not used: the next `Stop` or `SessionEnd` records the same data.
- **`SessionEnd`:**
  - Runs when the session ends. `reason` is one of `clear`, `resume`, `logout`, `prompt_input_exit`, `other`.
  - It has no decision control, and its output is discarded.
  - **The default budget is 1.5 s, and plugin-provided `timeout`s do not raise it** (user env `CLAUDE_CODE_SESSIONEND_HOOKS_TIMEOUT_MS` can). The work done here must therefore be tiny.
- **Exit codes:**
  - 0: success.
  - 2: blocking. For Stop it continues the conversation, so navitok must never return 2 from Stop.
  - Anything else: non-blocking error with a visible notice.
  - Claude never sees stderr from a hook that exits 0.
- **Plugin `hooks/hooks.json` shape:** `{"description": ..., "hooks": {"<Event>": [{"matcher": ..., "hooks": [{"type": "command", "command": "${CLAUDE_PLUGIN_ROOT}/...", "timeout": N}]}]}}`.
  - `${CLAUDE_PLUGIN_ROOT}` is the plugin's install directory.
  - `${CLAUDE_PLUGIN_DATA}` is "the plugin's persistent data directory". Its on-disk location is not verified.
- **Windows:** shell-form commands run in **Git Bash**, or in PowerShell if Git Bash is missing. Exec form (`command` + `args`) skips the shell and needs a real `.exe`. navitok uses a POSIX `hooks/run.sh` wrapper that picks a working `python3`/`python`.
- **No hook input carries rate-limit / usage %** (confirmed).
- **Observed live (v0.2 acceptance run, Windows, Claude Code 2.1.331):**
  - Hook stdin is **UTF-8**. Python on Windows decodes `sys.stdin` with the ANSI code page (cp1254 on the dev machine), which garbled the non-ASCII `cwd`, so the hook silently found no `.navitok/`. **Hooks must read `sys.stdin.buffer` and decode it as UTF-8.**
  - Successful silent hooks leave no `attachment` in the transcript. Stop hooks do appear in a `system` / `stop_hook_summary` record (`hookInfos[].command`, `durationMs`, `hookErrors`), which is useful for checking that a hook ran.

### Hooks re-verification for v0.5: `UserPromptSubmit` (checked 2026-11-24)

Source: https://code.claude.com/docs/en/hooks. The page is too long for one fetch. Items marked *verbatim* were quoted from raw page text; the rest came from a model summary of the UserPromptSubmit section and are marked *(summary)*.

- *Verbatim:* "**`UserPromptSubmit`, `UserPromptExpansion`, `SessionStart`, and `PostModelSwitch`**: Claude Code adds plain-text stdout as context that Claude can see and act on. It doesn't add stdout it failed to parse." **This is navitok's Tier-1 channel: one plain line on exit 0.**
- *Verbatim:* "Claude never sees stderr from a hook that exits 0." Exit 2 on `UserPromptSubmit` rejects the prompt, so navitok never exits 2 there.
- *Verbatim:* `UserPromptSubmit` has "no matcher support" and "always fires on every occurrence".
- *Verbatim:* the default `command` timeout is lowered to 30 s on `UserPromptSubmit`. navitok sets 10 s.
- *(summary)* Input: the common fields plus `prompt` (and `session_title` when set). navitok reads only `cwd`.
- *(summary)* Neither plain stdout nor `additionalContext` makes a visible transcript entry; each is injected as a system reminder that starts with the hook's name.
- *(summary)* JSON alternative: `{"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "..."}}`. `decision: "block"` rejects the prompt. Not used.
- *(summary)* Hook strings and plain stdout are capped at 10,000 characters; longer output is moved to a file with a 2,000-character preview. navitok's line is far below that.
- *(summary)* A `UserPromptSubmit` hook that times out is cancelled and its output discarded; the prompt still goes through.
- **Observed locally (v0.5 acceptance, Git Bash, Windows):** `sh hooks/run.sh prompt` with UTF-8 stdin and a non-ASCII `cwd` printed nothing for unchanged usage and exactly one line when the fit status flipped. A live in-session check that the line reaches Claude's context is still pending (needs `/reload-plugins` in a project with `.navitok/plan.json`).

### Hooks re-verification for v0.6: `SessionStart` context output (checked 2026-11-25)

Source: https://code.claude.com/docs/en/hooks, SessionStart section. Read through a page summary, not verbatim; it agrees with the verbatim v0.5 quote above ("`SessionStart` ... adds plain-text stdout as context").

- *(summary)* "A hook that only adds context can print it without building JSON, because Claude Code adds a SessionStart hook's plain-text stdout to Claude's context." The JSON alternative is `{"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "...", "sessionTitle": "..."}}`; `additionalContext` is added "at the start of the conversation, before the first prompt". navitok uses plain stdout.
- *(summary)* Sources: `startup`, `resume` (`--resume`, `--continue`, `/resume`), `clear` (`/clear`), `compact` (auto or manual), `fork`. Hooks run again on resume "so they can refresh their context". The page does not say whether context is injected after `compact`. navitok prints the summary for every source except `resume`, where the conversation is intact.
- *(summary)* Plain stdout and `additionalContext` are capped at 10,000 characters (longer text goes to a file with a 2,000-character preview). navitok's summary is capped at 600.
- **Observed locally (v0.6 acceptance, Git Bash, Windows):** in a synthetic project with a non-ASCII path, `claude -p --plugin-dir .` with all file tools disabled answered "v0.1 (Core), task 3 of 4, Storage to JSON, in progress, `storage.py` uncommitted" from the injected line alone. This also confirms that plain SessionStart stdout reaches context in `-p` mode. The recorder in the same hook still wrote its record.

## Local usage % from tokens (v0.7, 2026-11-25) — **UNSTABLE, navitok's own assumption**

External usage (§10.3) needs the local share of the account-wide %. No documented source converts tokens to plan-limit %. `scripts/external.py` therefore:

- **Weights token types** before converting: input 1, output 5, cache read 0.1, cache write 1.25. These follow relative API prices. How plan limits really count tokens is **not documented**, so the weights are an assumption. Change them only in `external.TOKEN_WEIGHTS`.
- **Fits % per weighted token** as the 25th percentile of `account_delta / weighted_tokens` over at least 5 sessions. External usage only raises that ratio, so the low end is the cleanest estimate of Claude Code alone. A recorded `external_pct` is subtracted first.
- **On the dogfood ledger** (7 records, 6 usable) it fits ≈8.0e-6 % per weighted token. Local % then explains the account delta of every sprint to within about 1.4%, which is within `/usage`'s ±1 resolution.
- **Weekly profile:** uses ISO weeks (UTC), not the account's own weekly window. The weekly % rise *between* consecutive records in the same week counts as external. In the dogfood ledger that gap also holds unrecorded local chores, so the profile overstates external usage there.
- **Until 5 sessions** have token data, external usage is `unknown` (null) and nothing is reserved.

### All local sessions in a time span (1.0.8, `scripts/overlap.py`)

A parallel session in any project raises the account % too, so since 1.0.8 the tokens above are those of **all** Claude Code sessions on this machine in the record's time span.

- **Documented:** transcripts live under `~/.claude/projects/` (hooks page, `transcript_path`), or `$CLAUDE_CONFIG_DIR/projects/` (env-vars page). `cleanupPeriodDays` sets how long Claude Code keeps them (settings reference).
- **Unstable:** the transcript format (`type`, `timestamp`, `message.id`, `message.usage`). It is internal to Claude Code. Without a transcript folder, navitok falls back to the session's own tokens.
- **Counted once:** a message copied into another transcript keeps its `message.id`.
- **Stored:** `.navitok/machine_tokens.json`, `{"<start>|<end>": {token sums}}`, or `null` when the record's own session is no longer in the transcripts. Such a record has no overlap data: it still counts, with its own tokens, at 0.3 of the weight (`external.NO_OVERLAP_WEIGHT`, an assumption), and its unexplained rise does not make it an outlier. No project names, session ids or text.
- **When:** in the `SessionStart` calibration, at most 2 s before the last span is started and 4 s in total. The rest waits for the next start or `/navitok:status`. `Stop` and `SessionEnd` are unchanged.
- **Cost (Windows 11, Python 3.14, 93 transcripts, 353 MB):** reading all files whole takes 2.4 s. With the binary search one 7-minute span takes 0.19 s including Python's start. First start after the update, 10–15 records: 1.5–2 s, once. Later starts without new records: 4–8 ms.

Before and after on the measured project (15 records, 7 with tasks) and another one on the same machine (10 records):

| | Own tokens only | All local sessions |
|---|---|---|
| % per million weighted tokens, measured project | 9.2 | 6.6 |
| Relative error spread, measured project | 25% | 18% |
| Confidence, measured project | 26 (0 with the 1.0.7 formula) | 29 |
| % per million weighted tokens, other project | 8.7 | 4.2 |

- With 7 learned sessions, confidence cannot exceed 35.
- The dogfood record v1.0.6 is a real overlap case: the parallel session made up about 39% of the weighted tokens in its span.
- **Known limit:** two overlapping sessions of the *same* project each see the same external usage, so the weekly profile counts it twice, as before.

## Statusline (checked 2026-11-24)

Source: https://code.claude.com/docs/en/statusline. Status: **documented**.

- Configured by the `statusLine` settings key: `{"type": "command", "command": "...", "padding": 2}`, optional `refreshInterval` (seconds, min 1). It runs locally and costs no API tokens.
- It refreshes after each assistant message, at session start/resume, after `/compact`, on `refreshInterval`, when a rate-limit window reaches `resets_at`, and on a few other triggers. Debounced at 300 ms.
- **stdin JSON includes `rate_limits`:**
  - `rate_limits.five_hour.used_percentage` and `.resets_at` (Unix epoch seconds)
  - `rate_limits.seven_day.used_percentage` and `.resets_at`
  - `rate_limits.spend_limit.{used_percentage, resets_at, used_usd, limit_usd, period}`
  - The percentages are decimals (the example shows `23.5`), so they are **finer than `/usage`'s whole percents**.
  - It appears only for claude.ai Pro/Max/Ultra subscribers (or behind a gateway with a spend limit) and only after the first API response in a session. Each window may be absent.
- Other fields: `session_id`, `transcript_path`, `model.id`, `effort.level`, `cost.total_cost_usd` (client-side estimate at list price), and `context_window.{total_input_tokens, total_output_tokens, current_usage.{input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens}}`.
- The docs do not say whether a plugin can provide a statusline itself. Configuring one means editing the user's settings, which requires **explicit approval**.

### Statusline re-verification for v0.8 (checked 2026-11-25)

Sources: https://code.claude.com/docs/en/statusline and https://code.claude.com/docs/en/plugins-reference, read through a fetch subagent. Items marked *(summary)* were not verbatim.

- Stdin has `cwd`, `workspace.current_dir` and `workspace.project_dir`. *Verbatim:* `cwd` and `workspace.current_dir` "contain the same value; `workspace.current_dir` is preferred". `project_dir` "may differ from `cwd` if the working directory changes during a session". navitok looks for `.navitok/` in `project_dir`, then `current_dir`, then `cwd`.
- `rate_limits.five_hour` / `.seven_day` = `{"used_percentage": 23.5, "resets_at": 1738425600}`. *Verbatim:* `resets_at` is "Unix epoch seconds".
- Settings: `{"type": "command", "command": ..., "padding": N}`, plus `refreshInterval` (min 1) and `hideVimModeIndicator`. Multi-line output and ANSI colours are supported.
- *(summary)* Output shows "only after the script exits with code 0". A non-zero exit or no output blanks the line, and a slow script blocks updates. No timeout value is given. navitok always exits 0 and runs a wrapped command with a 3 s timeout.
- **A plugin cannot provide a statusline itself:** plugins-reference never mentions `statusLine`. Setup therefore edits the user's `~/.claude/settings.json`, only with explicit approval (`statusline.py setup` is a dry run; `--apply` writes and keeps a backup).
- **Observed live (2026-11-25, Pro, Windows, after the maintainer approved `setup --apply`):** within seconds the statusline wrote `.navitok/usage_snapshot.json` with `five_hour.used_percentage: 20`, `seven_day.used_percentage: 19` and epoch `resets_at`. That matches `/usage` (20% / 19%) exactly. **The live values were whole numbers**, not decimals like the docs example (`23.5`). So decimal precision is not guaranteed, and `usage_read` labels the precision `decimal` only nominally.
- **Observed locally (v0.8 acceptance, Git Bash, Windows, synthetic stdin):** the generated command ran through `sh -c` in 123–148 ms with a non-ASCII path. The snapshot it wrote was picked up by the `UserPromptSubmit` hook as `source: statusline`, `stale: false`. Live observation: see the point above.

### Statusline `context_window` for the 1.0.1 context hint (checked 2026-11-26)

Read through a web-fetch subagent from https://code.claude.com/docs/en/statusline.
- `context_window.total_input_tokens`: tokens in the context from the most recent response, the sum of `input_tokens`, `cache_creation_input_tokens` and `cache_read_input_tokens`. `0` before the first response. navitok uses it as "tokens every next message re-reads".
- `context_window.current_usage` (object or `null`): per-category counts from the last call. `null` before the first response, and `null` or zeros after `/compact`. navitok sums its three input fields only when `total_input_tokens` is missing.
- Also present, not used: `total_output_tokens`, `context_window_size`, `used_percentage` / `remaining_percentage` (may be `null` early), top-level `exceeds_200k_tokens` (fixed 200k threshold).
- navitok's threshold is its own setting: `context_hint_tokens` in `.navitok/config.json` (default 150000; `0` or `false` turns the hint off). It is a token count, not a share of the window, because the cost comes from tokens re-read per message. A missing or malformed field shows no hint.

## Costs / `/usage` (checked 2026-11-24)

Source: https://code.claude.com/docs/en/costs. Status: **documented**.

- `/usage` shows the session cost, durations and usage by model, plus plan usage bars on subscription plans.
- The plan breakdown is "computed from local session history on this machine".
- No programmatic way to read the usage % is documented besides the statusline `rate_limits`.
- Local transcripts are cleaned up after `cleanupPeriodDays` (default 30). The history window is therefore limited, so navitok must keep its own ledger.

## Account-wide usage % sources (evaluated 2026-11-24)

### (A) Statusline stdin `rate_limits`

- **Reliability:** high. Documented, and the numbers come straight from Claude Code.
- **Freshness:** high. The statusline refreshes after every assistant message and on `refreshInterval`.
- **Precision:** decimal.
- **Stability:** documented, so stable.
- **Caveats:**
  - It only reaches a script that the user has configured as `statusLine`, which needs approval. No statusline was configured on the dev machine.
  - It is absent before the first API response and on API-key plans.
  - Hooks cannot read it directly. The statusline script must persist a snapshot to a local file (e.g. `.navitok/usage_snapshot.json`) for hooks and scripts to read. This is planned for v0.8; v0.1 implements the reader side.
- **Not yet observed live:** the field shape is taken from the docs only.

### (B) `~/.claude.json` → `cachedUsageUtilization` — **UNSTABLE, undocumented**

- **Observed shape:** `{fetchedAtMs, accountUuid, utilization: {five_hour: {utilization, resets_at, ...}, seven_day: {utilization, resets_at, ...}, ...}}`.
  - `utilization` is an **integer percent**.
  - `resets_at` is an ISO-8601 string with an offset. This differs from the statusline, which uses epoch seconds.
  - There are many other keys with codenames. Ignore them.
- **Reliability:** medium. The values matched the maintainer's `/usage` reading at the time of the fetch.
- **Freshness:** low.
  - When inspected, the cache was **18 minutes old** and showed 27% while `/usage` showed 30%. Claude Code did not refresh it during normal work in this session.
  - **`/usage` does not refresh it.** The maintainer ran `/usage` at ~17:41, ~17:45 and ~17:50 UTC, and `fetchedAtMs` stayed at 17:25 UTC. Over that time the cache drifted to 26 minutes old and 4% behind.
  - **Starting a new Claude Code session does not refresh it either.** In the v0.2 acceptance run, a fresh `claude --plugin-dir .` session at 18:21 UTC still read `fetchedAtMs` = 17:25 UTC (56 minutes old).
  - The refresh trigger is unknown. Treat the cache as **unreliable for deltas**. Until the statusline snapshot (A) exists (v0.8), the account-wide % in automatic records is usually stale. Records flag this in `notes`, and manual `/usage` stays ground truth.
- **Stability:** low. The key is undocumented and can change or disappear in any release.
- **Rules:**
  - Read it only through the adapter, and always report `fetchedAtMs` as the reading's age.
  - Never print or store `accountUuid` or the rest of the file. It holds personal account data.

### (C) Manual `/usage`

- **Reliability:** high. It is ground truth.
- **Freshness:** whenever the user runs it.
- **Precision:** whole percents (±1).
- **Stability:** stable. Needs a human in the loop.

### Decision (v0.1)

Primary + fallback order for the account-wide %:

1. **(A) statusline snapshot**, if one exists and is younger than 10 minutes.
2. **(B) usage cache**, only if `fetchedAtMs` is younger than 10 minutes.
3. **(A) or (B), older than that:** returned flagged `stale`, together with the reading's age.
4. **(C) manual**, which remains ground truth for the dogfood ledger until (A) has been observed live (v0.8).

Every reading carries `source`, `age_s` and `precision` (`decimal` or `integer`), so the ledger can tell how much to trust it.

## Local transcripts (inspected 2026-11-24, Claude Code 2.1.331) — **UNSTABLE, undocumented format**

Source: `~/.claude/projects/<project-slug>/<session_id>.jsonl`. Hooks and the statusline receive the path as `transcript_path`.

Only field names and token counts were inspected. Transcripts hold prompt text, code and account IDs. **Never commit them, and never copy them into fixtures.**

- **Format:** one JSON object per line, with many record types (`user`, `assistant`, `system`, `attachment`, `api-request`, ...). Only `type == "assistant"` records carry usage.
- **Fields on an assistant record:**
  - `timestamp`, `sessionId`, `isSidechain`, `effort`, `requestId`
  - `message.id` and `message.model`
  - `message.usage`: `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, plus a nested `cache_creation`, `server_tool_use`, `service_tier`, ...
- **Duplicates:** one API response is written as **several assistant records** (one per content block) that share `message.id` and carry **identical** `usage`. In this session, 71 records held 37 unique ids. **Totals must deduplicate by `message.id`**, or they are inflated ~2×.
- **Subagents:** subagent transcripts live in `<session_id>/subagents/agent-<id>.jsonl` (with a `.meta.json`), not in the main file. A session total must include them.
  - They can run a **different model**. In this session the web-fetch subagents ran on a lighter model than the main session.
  - Per-model totals are therefore needed (v1.3).
- **Finer-grained cost:** every assistant record has a `timestamp`, so tokens can be summed for any time window, e.g. between two `/usage` readings or per task. This is the finer-grained local signal for the dogfood ledger.
  - It is **local only**, so it excludes claude.ai and other machines.
  - Converting tokens to session % needs calibration (ROADMAP §10.3).
- Old transcripts are deleted after `cleanupPeriodDays` (default 30).
- **Tool calls:** `message.content[]` items with `type: "tool_use"` have `name` and `input`. `hook_session.plan_calls` reads the inputs that mention `plan.json`, only to tell which of two parallel sessions finished a task. Nothing from them is stored. In a real project most status changes were Bash scripts, and several did not contain the task id (built in a loop), so "touched `plan.json`" is checked before the id. Fallback when the format changes: the task goes to nobody (`uncredited_tasks`). The file's modification time shows whether a session was active.

## Superpowers (checked 2026-11-26, Superpowers 7.0.2) — works with, read-only

Superpowers is a third-party plugin (obra/superpowers, MIT). navitok only detects it and reads its plan files. It never copies its code and never writes its files.

- **Plan files (documented by Superpowers):** the `writing-plans` skill (read from the installed 7.0.2 copy) saves plans to `docs/superpowers/plans/YYYY-MM-DD-<feature-name>.md`. A user preference can override that location: use `--plan-file` then.
  - **Header:** `# <Feature> Implementation Plan`, a `**Goal:**` line, and a blockquote that names `superpowers:subagent-driven-development (recommended) or superpowers:executing-plans`.
  - **Tasks:** `### Task N: <name>`. Each has an optional `**Files:**` list (`- Create:`, `- Modify:` with an optional `:start-end` line suffix, `- Test:`, each path in backticks), an `**Interfaces:**` block, and steps as `- [ ] **Step N: ...**` checkboxes. A checked box marks a done step. Fenced code blocks inside steps can contain anything, including checkbox-like lines, so the parser skips fenced blocks.
  - **Execution choice:** at handoff the user picks *Subagent-driven* (a fresh implementer and a fresh reviewer per task, plus a whole-branch review) or *Native/inline* (`executing-plans`). The choice is not written to the plan file, so navitok's `--execution auto` assumes the plan's recommendation (subagent-driven).
- **Detection — UNSTABLE, undocumented:** `~/.claude/plugins/installed_plugins.json`, `{"version": 2, "plugins": {"superpowers@<marketplace>": [{"scope", "installPath", "version", ...}]}}`. Behind `detect()` in `scripts/integrations/superpowers.py`. Fallback: a missing or unreadable registry means "not installed". Ingestion only needs the plan files, so it works either way.
- **Cost multiplier:** subagent-driven execution is priced ×1.5. That number is an **unmeasured assumption**, not data (see `heuristics.md`).

## Graphify (checked 2026-11-26, graphifyy 0.9.120) — works with, read-only

Graphify is a third-party tool (Graphify-Labs/graphify, Apache-2.0; PyPI package `graphifyy`). navitok only detects its output and reads it. It never copies its code, never writes its files and never runs it.

- **Output (checked against a graph built locally with `graphify update`, AST only, no LLM):** `graphify-out/` holds `graph.json`, `GRAPH_REPORT.md`, `graph.html`, `manifest.json` and `cache/`.
  - `graph.json` is NetworkX node-link JSON: `{"directed", "multigraph", "graph": {"schema_version": 1, "graphify_version"}, "nodes": [...], "links": [...], "hyperedges": [...]}`.
  - A node has `id`, `label`, `norm_label`, `source_file` (repo-relative, `/`), `source_location` (`"L34"`), `file_type`, `community`, `community_name`, `_origin`. A link has `source`, `target`, `relation` (e.g. `calls`), `confidence`, `source_file`, `source_location`, `weight`.
  - navitok reads only `nodes[].id/label/norm_label/source_file/source_location` and `links[].source/target`. It also accepts `edges` in place of `links` (the NetworkX alternative key). An unreadable or unknown file is treated as "no graph".
- **Detection:** `graphify-out/graph.json` exists in the project root. The hooks do one stat and record `helpers: ["graphify"]` on the session.
- **Cost of building the map:** code goes through tree-sitter and costs no tokens (`graphify update .`). Other files (docs, PDFs, images, media) go through LLM extraction in the session (`/graphify .`). navitok prices that by the number of non-code files. The size bands (≤20 S, ≤100 M, else L) and the subagent multiplier are **unmeasured assumptions**.
- **Scope heuristic (navitok's own):** title words (4+ letters, minus stop words) are matched against node labels and file names. Files = the matched nodes' files plus their direct neighbours'. Lines = the matched nodes' spans (to the next node in the same file, 20 for the last one, capped at 200). The line count is recorded for calibration only; the file count feeds `estimate.py`'s files factor.

## Trim hook overhead per Bash call (measured 2026-11-26, Windows 11, Git Bash `sh`, Python 3.14)

> **Historical.** The hook was removed in 1.0.8 (see "Field-report measurements", part a), so this cost is gone, including the ~20 ms per Bash call while trimming was off.

The hook stays registered for every Bash call, because editing `hooks.json` per user would break on plugin updates. So the off path has to be cheap.

| Case | Before (v0.13) | After (v1.0) |
|---|---|---|
| no `config.json` | 231 ms | **19 ms** |
| `config.json` with `"trim_output": false` (wizard layout) | ~230 ms | **20 ms** |
| `trim_output` as an object with `enabled: false` (falls through to Python) | ~230 ms | 223 ms |
| trimming on, short output | ~236 ms | 236 ms |
| trimming on, 303-line output, trimmed | ~238 ms | 238 ms |

Mean of 20 runs of `sh hooks/run.sh trim < payload` (10 for the last row), timed with `date +%s%N`. For comparison: a bare `sh -c true` takes 22 ms and `python -c pass` 36 ms on this machine. Live check in `claude -p --plugin-dir .` (debug log): `PostToolUse:Bash ... finished with status 0 (60ms)` with trimming off, including Claude Code's own spawn cost, and 287–297 ms with it on.

- **Where the old cost came from:** `run.sh` probed `python3`, which here is the Microsoft Store alias that fails, then `python`, then started `trim_output.py` and its imports. That was three process starts plus a `dirname` fork before anything was decided.
- **Fast path:** `run.sh trim` first reads `$CLAUDE_PROJECT_DIR/.navitok/config.json` and `./.navitok/config.json` with shell builtins only (no fork). It exits when every `trim_output` line reads `"trim_output":false` once blanks are removed, or when there is no such line or no file. Any other layout falls through to Python, which decides exactly, so a layout the shell cannot read is never wrongly off. In Python, `trim_output.py hook` reads stdin and the config with `json`/`os` only, before `re`, `datetime` and `pathlib` are imported.
- **`CLAUDE_PROJECT_DIR` is set for plugin hooks:** verified live (trimming worked with the fast path in place). Limit: a `.navitok/` that exists only in the session's current folder, and not in the project dir or the hook's cwd, is not seen by the fast path. Trimming was only meant for the project root anyway, because the Python check reads `<payload cwd>/.navitok/config.json`.

## Setup doctor (checked 2026-11-26) — `scripts/doctor.py`

- **Statusline scope:** the statusline docs name user (`~/.claude/settings.json`) and project settings for `statusLine`. The settings docs give the precedence "managed settings, command line, project local, shared project, user" (highest first) and do not say whether `.claude/settings.local.json` may hold `statusLine`. The doctor reads, in that order, `.claude/settings.local.json`, `.claude/settings.json` and `~/.claude/settings.json`, and reports the first `statusLine.command` it finds. It ignores managed settings and the command line, and it never writes. Neither page says whether a plugin can ship a statusline, so navitok still proposes the `statusline.py setup` change to the user's settings.
- **Install commands shown (never run by navitok):** Superpowers, from its README (7.0.2): `/plugin install superpowers@claude-plugins-official`, or `/plugin marketplace add obra/superpowers-marketplace` then `/plugin install superpowers@superpowers-marketplace`. Graphify, from the graphifyy 0.9.120 package README: `uv tool install graphifyy` (or `pipx install graphifyy`); the graph is then built with `graphify update .` (AST only, as used in v0.11).
- **Detection used:** Superpowers through `superpowers.detect()` (undocumented plugin registry, UNSTABLE, see above), Graphify through `graphify-out/graph.json` plus `graphify` on `PATH`, usage through `usage_read.account_usage()` (statusline snapshot first, then the UNSTABLE usage cache).

### Windows shell for hooks and the statusline (checked 2026-11-26, for 1.0.1)

- Hooks docs, verbatim: "**Shell form** runs when `args` is absent. The `command` string is passed to a shell: `sh -c` on macOS and Linux, Git Bash on Windows, or PowerShell when Git Bash isn't installed. Set the `shell` field to choose explicitly." The `shell` field accepts `"bash"` or `"powershell"`.
- Hooks docs (from the subagent's summary of a part it did not read verbatim): `CLAUDE_CODE_GIT_BASH_PATH` sets the Git Bash location when Claude Code doesn't find it.
- Statusline docs (summary, not verbatim): status line commands run through Git Bash when it is installed, otherwise PowerShell.
- navitok's `run.sh` hooks and statusline command are POSIX shell, so `doctor.py check` has a required `shell` row. On Windows it looks at `CLAUDE_CODE_GIT_BASH_PATH`, then `sh`/`bash` on `PATH` (never `System32\bash.exe`, which is WSL), then `<Git>\bin\bash.exe` next to `git.exe`, and runs `sh -c 'echo ok'`. This is the only command the doctor runs. Missing: it links Git for Windows (https://git-scm.com/downloads/win, `winget install --id Git.Git -e`). Since 1.0.2 the lookup is `scripts/posix_shell.py`, and `statusline.py run_wrapped` uses it too.

### Plugin paths and the stable statusline launcher (checked 2026-11-28, for 1.0.2)

Plugins reference and plugin loading docs, via a web-fetch subagent (quotes as it reported them):

- "`${CLAUDE_PLUGIN_ROOT}` | Absolute path of the plugin's installed version". Installed versions live in `cache/<marketplace>/<plugin>/<version>/` under the plugins root (`~/.claude/plugins`). On update, Claude Code "writes an `.orphaned_at` marker into the previous version directory" and removes it "in a background cleanup 14 days later". So a `statusLine` command that points into a version folder breaks within 14 days of an update.
- "`${CLAUDE_PLUGIN_DATA}` | `~/.claude/plugins/data/<id>/`, created on first reference and kept across plugin updates." It is deleted on uninstall. Hook processes get it, but Bash tool commands do not, so `statusline.py setup` (run through Bash) cannot rely on it.
- `statusLine.command` is not listed among the fields where `${...}` is expanded, and the docs say nothing about plugins shipping a statusline. Unverified either way, so navitok does not rely on either.
- **Decision:** the statusline command runs `~/.navitok/navitok-statusline.py`, which navitok writes only when the user approves `setup --apply`. It runs the plugin root saved in `~/.navitok/plugin_root` (updated by `SessionStart` when the launcher exists). Its fallback, the newest non-orphaned `cache/*/navitok/*/`, relies on the **documented** cache layout and the `.orphaned_at` marker. A `--plugin-dir` session also repoints `plugin_root` to that folder until the next normal session.
- The once-only "old setup" notice keeps its marker in `${CLAUDE_PLUGIN_DATA}/statusline-notice.json`. Without `CLAUDE_PLUGIN_DATA` there is no notice, so it can never repeat.
- `icon` in `plugin.json`: "Icon for the plugin's listing in Anthropic's directory. Claude Code doesn't read it." It is a `./` path inside the plugin, set only in `plugin.json` (the validator reports it as unknown in a marketplace entry). The docs give no size or format limit. `claude plugin validate .` passes with it (1.0.2).

### Manual `/usage` reading (1.0.2)

`schedule.py recompute --session-pct/--weekly-pct` saves the reading in `.navitok/usage_manual.json` (`captured_at` epoch seconds, integer precision). `account_usage` returns it whenever it is fresher than its usual choice (fresh snapshot > fresh cache > freshest stale reading). After 10 minutes it is flagged stale like any other reading, but it still wins over an older one.

### Session readings and windows (observed 2026-12-01, for 1.0.3)

- At `SessionStart` the statusline has not drawn yet in the new session, so `usage_snapshot.json` is the previous session's last reading. In the real project examined, one start reading was 14 hours old and from a window that had reset since. Each reading now carries `expired` (`session_resets_at` ≤ now); expired readings are never a start value.
- A window is identified by `session_resets_at`, with 300 s tolerance. When it is unknown (the unstable usage cache may omit it), a lower % than the previous reading counts as a reset.
- Claude Code names a project's transcript folder by replacing every non-alphanumeric character of the path, including non-ASCII letters, with `-` (`C:\Users\ÜNSAL\Desktop\x` → `C--Users--NSAL-Desktop-x`). navitok does not rebuild that name: hooks receive `transcript_path` in their JSON, so this is not a source of errors. Observed on disk, not documented.
- With `powershell -Command "... | sh run.sh"`, Windows PowerShell 5.1 re-encodes piped text with `$OutputEncoding` (ASCII), which turns `Ü` into `?`. Claude Code hands stdin straight to the command (no PowerShell pipeline), which was verified to record correctly; the case only matters for hand-written wrappers.

### Previous window's last reading (1.0.5)

- navitok's own file, not a Claude Code source: `.navitok/usage_snapshot_prev.json`. When the statusline sees a new 5-hour window (`five_hour.resets_at` moved by more than 300 s; without it, the old reset time has passed or the % dropped), it moves the old snapshot there instead of losing it. The file is replaced only at the next reset.
- It keeps the reading, its time (`captured_at`), the `session_id` that saw it, and that session's token totals up to that time (`tokens`, `by_model`). The totals are summed from the session's transcript once, at the reset, so the statusline does not read transcripts on normal renders. The transcript path is stored in `usage_snapshot.json` for that purpose, and it is not copied into the previous file.
- Hooks use it to end the old window's segment at its true last value. When a session's end reading comes from a later window than its last segment, that segment's last reading is the end value (record note: `end: last reading before the window reset`). Readings from other sessions are ignored, because their token counts belong to another transcript.
- For manual sprint records: `python scripts/usage_read.py previous` prints it (session %, weekly %, time, tokens). v1.0.4 could not be measured because the window reset 13 minutes after the sprint and before the end reading.

### Hook error log (1.0.4)

- navitok's own file, not a Claude Code source: `~/.navitok/errors.log`, one line per hook failure (`<UTC ISO> [<hook>] v<version> <project> (<file>): <Type>: <message>`, since 1.0.7; `(stdin)` is the hook's payload, and the file is left out when none is at fault), for every project. It replaces the per-project `.navitok/hook-errors.log` (old files are left in place, not read). Past 256 KB it is cut to the newest 200 lines.
- `~/.navitok/errors.seen` holds the newest timestamp `doctor.py check` has listed. The statusline and `calibrate.py status` warn while newer lines exist. The statusline only stats both files and reads the log only when it is newer than the marker.
- Damaged JSON (1.0.7, `scripts/hookio.py`): a payload is recovered when unescaped backslashes are the only fault, else replaced by the project folder (`CLAUDE_PROJECT_DIR`). A damaged file under `.navitok/` is logged once while unseen, and only by hooks. `~/.claude.json` is Claude Code's file and is never reported.
- `NAVITOK_HOME` overrides `~/.navitok` for this log. Set it, and build the payload with `json.dumps`, when running a hook by hand: a smoke test without either wrote the false `Invalid \escape` entry of 2026-12-23 into the real log. The test suite sets it to a temporary folder (`tests/_isolate.py`), so tests never touch the user's real log.

## navitok's own overhead (measured 2026-12-01, for 1.0.5)

What navitok's commands, scripts and hooks cost in tokens, measured from real transcripts with `scripts/dev/measure_overhead.py` (read only; it prints numbers, no text, paths or project names). Data: one real user project plus a few throwaway sample projects, all one user. Sessions of this repository are excluded, because they only mention the scripts. Totals: 33 fit checks in 4 sessions, 5 plans, 3 status runs, 2 checkpoints, 3 setups. Rerun it after 1.0.5b for the before/after comparison.

How to read it: almost every token is a cache read of the existing context. An extra API round trip therefore costs about the whole current context again, and anything added to the context is re-read on every later call. The "≈ % of a 5-h session" column converts tokens with this project's own dogfood ledger (v1.0.1–v1.0.3: 0.30–0.77M local tokens per 1% of a session). It is a rough conversion, not a reading, and it leans high, because those sprints include some claude.ai use.

| Item | How often | Extra API calls | Context added (stays) | Tokens per use (median, range) | ≈ % of a 5-h session |
|---|---|---|---|---|---|
| **Fit check** (`handoff.py fit`) | before every task: 2, 4, 4 and 23 per session | 1 per check (27 of 33 alone in their call) | ~1.1k | 133k re-read (51k–394k) | 0.17–0.44 per check. **Measured per session: 1.7%, 5.5%, 6.4% and 7.1% of the session's own tokens** |
| `SKILL.md` load (Read or Skill tool) | once per session that uses navitok | 1 | up to ~6.7k (16.7 KB, the whole file) | ~6k × every later call, ~360k at 60 calls (estimated from size, not summed) | ~0.5–1.2 per session (estimated) |
| `/navitok:status` | when asked | 2 | ~0.7k | 94k processed in a fresh session (94k–149k) | 0.12–0.31 |
| `/navitok:plan` | once per project, plus replans | 4–7 | 5–13k | 259k processed (201k–299k) | 0.3–0.9 |
| `/navitok:checkpoint` | end of a session | 4–5 | ~2.2k | 1.09M processed (0.68–1.51M), driven by late, long contexts | 1.4–3.6, mostly the commit and handoff a user would do anyway |
| `/navitok:setup` | once | 6–12 | 9–16k | 489k processed (205k–665k) | 0.6–1.6, one time |
| `plan.py render` / `handoff.py write` | per task / per checkpoint | 1 each | ~1k | 158k / 170k re-read | ~0.2–0.5 each |
| Skill and command descriptions (system prompt) | every call | 0 | ~0.5k (estimated from 2.2 KB) | re-read only | < 0.1 |
| SessionStart handoff line | once | 0 | ~150 (559 chars) | re-read only | ~0 |
| UserPromptSubmit notice | only on change | 0 | ~30 (122 chars) | — | ~0 |
| Statusline, panel, Stop/SessionEnd hooks | always | 0 | 0 | 0 | 0 |

Findings:

1. The fit check is the largest recurring cost, and it never changed a decision: all 33 checks returned `FITS`. Each check is its own round trip, so it re-reads the whole context.
2. `SKILL.md` comes next: 16.7 KB, loaded whole. A working session needs only the fit, status and notice rules. Superpowers, Graphify, trimming, the statusline, the panel and setup (~8 KB) matter only while planning or setting up.
3. Hooks, the statusline and the panel cost no tokens, as designed.
4. A checkpoint's cost depends on how late in a long context it runs. Most of it is the commit and handoff the user would do anyway.

1.0.5b acts on findings 1 and 2: the fit check moves into the `UserPromptSubmit` hook, the hook re-renders `ROADMAP.md`, and `SKILL.md` is cut to the working-session core.

**Done in 1.0.5b:** `SKILL.md` 16.7 KB → 5.0 KB (references: `planning.md`, `trimming.md`, `setup.md`). The skill no longer runs a fit check. The prompt hook does it and costs ~5 ms more per prompt (median 91 → 96 ms on Windows, synthetic 3-release plan). The before/after token numbers need new sessions: rerun `measure_overhead.py` once a few sessions have run on 1.0.5.

## Field-report measurements (Sprint 2, 2026-12-23)

Read only, from one real user project (two git worktrees, often open at the same time) and the local transcripts of one user, Nov 24 to Dec 23. "Weighted tokens" use navitok's calibration weights (input 1, output 5, cache read 0.1, cache write 1.25). The analysis scripts were throwaway and are not in the repository.

### a. Output trimming: what was trimmed, and was it read again?

"Read again": within the next 6 requests Claude opened the full log or read the same file again. Control: untrimmed Bash outputs of 60–120 lines of the same kind. Net: tokens saved (kept out of every later request) minus the cost of the repeat reads; "excess only" charges just the part above the control group's average.

| Kind of command | Trimmed | Lines (median) | Read again | Control | Net, all repeats | Net, excess only |
|---|---|---|---|---|---|---|
| File view (`cat`, `sed -n`, `head`) | 131 | 189 → 51 | 80% | 49% (n=140) | −3.16M | −0.05M |
| Read plus another command | 19 | 150 → 51 | 79% | 32% (n=65) | −0.43M | −0.12M |
| Search (`grep`, `ls`, `find`) | 7 | 165 → 51 | 86% | 72% (n=32) | −0.11M | +0.10M |
| `git diff/show/log` | 1 | 154 → 51 | 1 of 1 | 2 of 6 | −0.05M | −0.02M |
| Test or build plus a read | 3 | 132 → 53 | 3 of 3 | 14% (n=21) | −0.05M | −0.03M |
| Test or build only | 2 | 193 → 88 | 0 of 2 | 0 of 2 | +0.01M | +0.01M |
| **All** | **163** | 170 → 51 | **80%** | 43% (n=270) | **−3.79M** | **about −0.1M** |

1. 139 of 163 trimmed outputs (85%) were deliberate reads. Two were plain test or build runs.
2. Trimming reads saved nothing: break-even at best, a loss at worst. Claude rarely opened the log (6%); it read the same file again in smaller slices.
3. Whether trimming test and build output pays off is not measured (n=2). `scripts/run.py`, the path for failing tests, was never called in this project.
4. **Decision (1.0.8):** the hook is removed. `run.py` stays, opt-in, for tests and builds only.
5. Limits: trimmed outputs are longer than the control's, so some extra re-reading is normal. Removed size is estimated from line counts (3% off against 40 kept logs), at 3.5 characters per token.

### b. Why `/usage` can attribute most usage to navitok

Documented (https://code.claude.com/docs/en/costs, "Plan usage breakdown"): the breakdown shows "recent usage attributed to skills, subagents, plugins, and individual MCP servers", for the last 24 hours or 7 days, "approximate and computed from local session history on this machine". For telemetry the docs define `skill.name` as "Skill active for the request" (monitoring-usage). Undocumented: transcript entries carry `attributionPlugin` and `attributionSkill` per request; the transcript format is internal to Claude Code.

| | Share of weighted tokens |
|---|---|
| Highest 24-hour share attributed to navitok (2026-12-19, small day: 2.4M) | 98% |
| Same, last 24 hours on 2026-12-23 | 3% |
| Real project, all days: attributed to navitok | 8.7% |
| Real project, all days: requests that only touch navitok's scripts or `.navitok/` | 9.6% |

1. The attribution marks everything Claude does while a skill is active, usually until the end of that turn; 4 of 20 checkpoints that Claude started itself stayed active over later prompts. On 2026-12-19 one plan run of 49 requests and one checkpoint run of 57 made up almost the whole window. Only 12% of the plan run's tokens were in requests that touch navitok's own scripts or files.
2. Own overhead since 1.0.5b (`measure_overhead.py`): fit checks fell from 1.7–7.1% of a session's tokens to 0.3% (2 checks in one session). The largest recurring item is now `handoff.py write`: 48 runs, 44 alone in their request, median 212k tokens re-read each.

### c. Confidence 0 and overlapping sessions

Account % per million weighted tokens, for the 11 records with a rise of 5 points or more:

| Tokens counted | Median | Spread (CV) | Range |
|---|---|---|---|
| This session only (today) | 15.1 | 121% | 8.8–128 |
| All sessions on this machine in the same time span | 8.4 | 40% | 5.8–19 |

9 of the 11 overlapped other sessions by 32–92% of the tokens. Confidence with the same 7 task sessions:

| Usage model | Error spread | Confidence |
|---|---|---|
| Today | 11.0 points | 0 |
| All sessions counted | 7.2 points | 10 |

1. Overlap is real and large, and counting all local sessions removes most of the noise in `pct_per_token`.
2. It is not the main reason for confidence 0. Four of the seven task sessions had no overlap and were still off by −46% to +13%.
3. The formula uses the error in points, so long sessions dominate: one session over three windows (estimate 93, actual 111) is only 19% off but counts as 17 points. The two newest sessions hold 70% of the weight. The relative error spread is 25%.
4. One session is in the history of both worktrees. `.navitok/` is tracked in git there, which may be how it got copied (not checked further).

### d. Model and effort

| Source | Model | Effort | Status |
|---|---|---|---|
| Hook input (`Stop`, `PostToolUse`, ...) | `model`, since Claude Code 2.1.345 | `effort.level`, the level in use, including a skill's | documented |
| Statusline JSON | `model.id` | `effort.level`, the session's setting | documented |
| `PostModelSwitch` hook | `from_model`, `to_model` | — | documented |
| Transcript, per request | `message.model` | `effort`, `perTurnEffort` | works today, internal format |

1. Changes within a session are rare: 1 of 55 sessions (4,123 requests), and none in the real project. So deviation with and without a change cannot be compared.
2. Changes between sessions matter more. Counting all sessions, Opus 5.5 used 9.3% per million weighted tokens (n=8) and Opus 5.6 6.1% (n=5). Small samples, and the effort changed at the same time (high → xhigh). `pct_per_token` mixes both models today.

## Output trimming hook (checked 2026-11-26, https://code.claude.com/docs/en/hooks)

> **Historical.** navitok has had no `PostToolUse` hook since 1.0.8. `scripts/run.py` is the only trimming path. It is switched on by `run_wrapper` in `.navitok/config.json`, and the old `trim_output` setting is ignored. The findings below still hold for Claude Code.

- **`PostToolUse` → `hookSpecificOutput.updatedToolOutput`:** "Replaces the tool's output with the provided value before it is sent to Claude." It works for built-in tools; `updatedMCPToolOutput` is for MCP tools only. It "only changes what Claude sees": the command has already run.
- **Bash `tool_response`:** "an object with `stdout`, `stderr`, `interrupted`, and `isImage` fields". navitok returns the same object with only `stdout`/`stderr` trimmed. **Verified live on 2026-11-26** (Claude Code 2.1.332, `claude -p --plugin-dir .`, debug log: `PostToolUse:Bash ... replaced tool output`): Claude received the marker line and the trimmed copy of a 303-line exit-0 command.
- **Limit, verified live on 2026-11-26: `PostToolUse` does not fire for a failing Bash command.** A command that exits non-zero ends as a tool error (debug log: `tool_dispatch_end tool=Bash ... outcome=error`), which fires `PostToolUseFailure` instead. Its input has `error` (a string, first line `Exit code N`) and no `tool_response`, and its only output field is `additionalContext`. It cannot replace or shorten what Claude sees. The same 303-line command with exit 1 reached Claude untrimmed. The docs say `PostToolUse` "runs immediately after a tool completes successfully" (managed-settings hooks also run after some failures; plugin hooks are not managed).
- **Second path: `scripts/run.py` (v0.12.1).** A wrapper Claude calls explicitly (`python scripts/run.py -- CMD ...`) for tests and builds when `trim_output` is on (rule in `skills/navitok/SKILL.md`). It runs the command, trims stdout/stderr with the same trimmer, saves the full output to `.navitok/logs/` and exits with the command's real exit code. No hook is involved, so it cannot race other `PreToolUse` hooks and auto mode sees the command as written. Verified live on 2026-11-26: a failing 303-line command through `run.py` in `claude -p --plugin-dir .` gave Claude exit code 1 and 7 lines (marker + 6), with the assertion and summary lines kept and the full output in the log.
- **So there are two paths:** the hook trims long output of commands that succeed, with nothing for Claude to do; `run.py` trims commands that may fail (tests, builds), when Claude uses it.
- **Why not `PreToolUse` + `updatedInput`** (piping the command through a trimmer): `updatedInput` "Replaces the entire input object", "matching hooks run in parallel", and the docs give no rule for which of several `updatedInput`s wins. "With no `permissionDecision`, auto mode can deny the changed call." Rewriting the command would compete with other `PreToolUse` hooks and change what the user approved.
- **Multiple sources:** "When a plugin is enabled, its hooks merge with your user and project hooks." Exit 0 with JSON applies the fields; exit 2 blocks. navitok's hook always exits 0, and any error leaves the output untouched.
- **Graphify's hook (graphifyy 0.9.120, `graphify claude install`):** writes a section into `CLAUDE.md` and `.claude/settings.json` hooks: `PreToolUse` `Bash|Grep` → `graphify hook-guard search`, `Read|Glob` → `graphify hook-guard read`, and `SessionStart` `compact` → `hook-guard compact`. Observed output: `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "graphify: ..."}}` only, with no `updatedInput` and no permission decision. Different event and field from navitok's trimmer, so there is no conflict. Tested in `tests/test_trim_output.py` (both hooks on one Bash call, concurrently).

## Updating the installed plugin (checked 2026-12-23, Claude Code 2.1.357)

Sources: https://code.claude.com/docs/en/plugins/cli-reference and https://code.claude.com/docs/en/discover-plugins. Status: **documented**.

- Shell: `claude plugin marketplace update <name>` refreshes the listing and leaves installed plugins at their version. `claude plugin update <plugin>@<marketplace>` updates the plugin. The new version loads in the next session, or after `/reload-plugins`.
- In a session: `/plugin` → **Installed** → the plugin → **Update now**. The reference does not list `/plugin update`: "For other subcommands, such as `update`, run `claude plugin` in your shell."
