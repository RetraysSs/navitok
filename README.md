# navitok

> Navigation for your tokens.

navitok is a Claude Code plugin that plans a project into session-sized releases. Each release is sized to fit your plan's 5-hour session and weekly usage limits. navitok keeps the schedule current as your real usage changes, including usage outside Claude Code, and it calibrates its estimates from your own history, so a prompt is never cut off halfway.

**Status: 1.0.1.** See [CHANGELOG.md](CHANGELOG.md) for what changed and [ROADMAP.md](ROADMAP.md) for what comes next.

> **Disclaimer.** Estimates rely on personal calibration and are not guarantees. Anthropic's limits may change. Usage from other devices is detected only through account-wide numbers.

## What it does

- **Plans in releases that fit.** `/navitok:plan` splits a project into releases of 3–5 tasks. A script prices every task as a range of session % with a confidence score, and no release is planned past the stop threshold (90% at the start, never above 98%).
- **Checks before every task.** Before each prompt, a hook checks the remaining session against the next task's upper estimate, at zero tokens. If it no longer fits, navitok says so in one line and offers a clean checkpoint and handoff instead of a half-finished prompt.
- **Follows your real usage.** It reads the account-wide session and weekly % (from the statusline, or a `/usage` reading you give it), so claude.ai and other machines are taken into account. That usage is shown separately and never counted as estimation error.
- **Learns from your history.** Every session is recorded locally. After a few sessions the ranges and the threshold calibrate to your own numbers.
- **Costs nothing to watch.** The statusline, the terminal panel and the hooks are plain Python scripts that read local files. They make no model calls and no network calls.

## Install

```text
/plugin marketplace add RetraysSs/navitok
/plugin install navitok@navitok
/navitok:setup
```

**After `/plugin install` (or an update), restart Claude Code or run `/reload-plugins`.** The hooks that record your sessions are loaded only then. Until then nothing is recorded and calibration stays at cold start.

To update, run these in a shell, then restart Claude Code or run `/reload-plugins`:

```text
claude plugin marketplace update navitok
claude plugin update navitok@navitok
```

Needs Python 3.10+ (standard library only). On Windows, `python` works where `python3` is the Microsoft Store alias.

**Windows: needs Git for Windows (Git Bash).** Claude Code runs plugin hooks and the statusline as shell commands: `sh` on macOS and Linux, Git Bash on Windows. Without Git Bash it falls back to PowerShell, where navitok's hooks and statusline fail. Install Git for Windows from https://git-scm.com/downloads/win (or `winget install --id Git.Git -e`) and restart Claude Code. If Git Bash is installed where Claude Code doesn't find it, set `CLAUDE_CODE_GIT_BASH_PATH` to its `bash.exe`. `/navitok:setup` checks for a working shell and shows these steps when it is missing.

Development version: `git clone https://github.com/RetraysSs/navitok`, then `claude --plugin-dir ./navitok`, and `/reload-plugins` after changes.

**Install tested for 1.0.0** (Claude Code 2.1.332, Windows 11):
- `/plugin marketplace add RetraysSs/navitok` and `/plugin install navitok@navitok` from GitHub, in an isolated Claude Code config folder. The plugin was installed and enabled with all four commands, and the installed copy's `doctor.py check` ran.
- `/navitok:plan` end to end from that GitHub-installed copy, in an empty folder.
- By the maintainer, with a real logged-in config: install from GitHub, then `/navitok:plan` in an empty folder. 3 releases were planned and the files written, and nothing was done without approval.

## Good to know

Read this before you rely on navitok.

- **Superpowers and Graphify are not installed with navitok.** navitok works with them only if you install them yourself. `/navitok:setup` shows which ones are missing and the command for each.
- **Install once, plan once per project.** The plugin is installed once. Then run `/navitok:plan` once in each project: it creates the project's `.navitok/` folder. The hooks do nothing in a project without a `.navitok/` folder. `/navitok:setup` is optional and mainly useful on the first run.
- **Statusline: set up once.** `/navitok:setup` shows the statusline change first and applies it only if you approve. Since 1.0.2 the setting runs a small launcher, `~/.navitok/navitok-statusline.py`, which follows plugin updates by itself. If you set it up with 1.0.0 or 1.0.1, the setting still points at that version's folder, which Claude Code deletes 14 days after an update. navitok says so once at session start; run the statusline step of `/navitok:setup` again to switch.
- **Learning is per project.** Each new project starts from the built-in seed. The seed comes from the maintainer's data: one person, the Pro plan, one project. Learning across projects is planned for v1.1.
- **Max 5x and Max 20x are not measured yet.** Their multipliers are nominal (a fifth and a twentieth of Pro), so estimates on those plans are rougher until your own history calibrates them.
- **Windows needs Git for Windows (Git Bash)** for the hooks and the statusline (see Install).
- **Your data stays on your machine.** Everything is in `.navitok/` in your project and in your Claude Code settings. Nothing is uploaded.
- **Uninstall:**
  1. Remove the statusline: `python3 <plugin>/scripts/statusline.py remove` shows the change, and the same command with `--apply` writes it. If navitok wrapped your own statusline, your command is restored. A backup of the settings file is kept next to it as `settings.json.navitok-backup`.
  2. Uninstall the plugin: `claude plugin uninstall navitok@navitok` in your shell, or `/plugin uninstall` in a session, which opens the plugin panel. `claude plugin marketplace remove navitok` also removes the marketplace.
  3. Delete the `.navitok/` folder in each project.

## 60-second example

```text
/navitok:setup
```

A table of what navitok can use, with ✅ / ❌ and the command for each gap. Then a short wizard asks for your plan, mode and statusline preference.

```text
/navitok:plan a small command-line todo app with due dates and tag filters
```

Claude breaks the project into tasks and groups them into releases. `plan.py` prices them and renders `.navitok/ROADMAP.md`:

```text
v0.1           2.3–8.0%  conf  30  Skeleton and storage
v0.2          3.8–12.0%  conf  30  Core commands
v0.3          4.5–14.0%  conf  30  Due dates and filters
v0.4           2.1–7.5%  conf  30  Release
All releases together: 12.7–41.5% (a sum across sessions, not one session's usage)
All releases fit under 90%.
```

Then work through the releases. The statusline shows where you are (see below). `/navitok:status` shows the same with more detail. `/navitok:checkpoint` commits at a clean point and writes a handoff that the next session picks up.

Full sample roadmaps for Pro (strict) and Max 5x (flex) are in [`examples/`](examples/).

## Commands

| Command | What it does |
|---|---|
| `/navitok:setup` | Doctor table (Python, POSIX shell / Git Bash, project state, usage source, statusline, Superpowers, Graphify) and first-run wizard. Installs and changes nothing without your approval. |
| `/navitok:plan [description]` | Plans the project into releases that each fit one session. |
| `/navitok:status` | Session left, threshold, confidence, external usage this week, next release. |
| `/navitok:checkpoint [note]` | Stops at a clean point, commits and writes a handoff. |

## First run: `/navitok:setup`

`/navitok:setup` shows one table of what navitok can use: Python, the project's `.navitok/` state, which account-usage source is active, the statusline, and whether Superpowers and Graphify are there. Each gap comes with why it helps and the command that would fix it. A short wizard then asks for your plan, mode and statusline preference and writes `.navitok/config.json`. Nothing is installed or changed without your approval. The statusline change is shown first and applied only if you say yes. The same table: `python scripts/doctor.py check`.

## Statusline

Real output for a freshly planned sample project, with 38% of the session and 31% of the week used:

![navitok statusline segment](docs/images/statusline.svg)

The image is a render of the real text output below, not a screen capture.

```text
v0.1 ▓▓░░░ 38% · fits · week 31% · cold start
```

Once navitok knows how much of the week came from outside Claude Code, the segment shows it (`week 31% (ext 8%)`). Once calibration has a confidence score, `conf 40` replaces `cold start`. If the next task would no longer fit, `fits` becomes `no fit: checkpoint`.

When the session's context reaches 150k tokens, the segment adds `ctx 160k · checkpoint + new session`. Every message re-reads the whole context, so a long session gets expensive. `/navitok:checkpoint` writes the handoff, and a fresh session continues from it. Set `"context_hint_tokens"` in `.navitok/config.json` to change the threshold (`0` turns it off).


The statusline segment shows the current release, session used, whether the next task fits, weekly use with the external share, and confidence. It also saves the fresh account-wide reading that the fit check prefers. If you already have a statusline, navitok wraps it, so your line stays first, and it never replaces it. `/navitok:setup` shows the exact settings change before anything is written.

## Terminal panel

A live view of your releases, session and weekly usage, external usage and calibration, for a second terminal. It costs zero tokens and reads local files only. One real frame (`watch.py --once`) for the same sample project, with the clock and reset-time lines left out:

![navitok terminal panel, one frame](docs/images/panel.svg)

The image is rendered from the same real frame (text below). `python docs/images/generate.py` regenerates both images and the plugin icon.

```text
navitok · cli-todo
Session ▓▓▓▓▓▓▓▓░░░░░░░░░|░░ 38.0% used · stop at 90.0% · 52.0% left
Week    ▓▓▓▓▓▓░░░░░░░░░░░░░░ 31.0% used · external unknown
Confidence 0/100 · cold start (tasks: waiting for usage 0/5) · usage: statusline (live)

Current v0.1: 5.8–18.1% left · fits this session
Releases
  v0.1   Core todo CLI: add, list todo   0/4  5.8–18.1%    week 1 current
  v0.2   Due dates: set, show, so todo   0/4  6.5–19.5%    week 1 current
  v0.3   Tags: tag todos and filt todo   0/4  6.5–19.5%    week 1 next
  v0.4   Polish: errors, docs and todo   0/4  2.5–10.0%    week 1 next
```

```bash
python3 <plugin>/scripts/watch.py            # live, q to quit (python on Windows)
python3 <plugin>/scripts/watch.py --once     # one plain frame
alias navitok-watch='python3 <plugin>/scripts/watch.py'
```

It uses `curses` where available. Otherwise, on Windows for example, it redraws with ANSI escape codes, also in the legacy console.

## Works with Superpowers and Graphify

Both are optional third-party tools that belong to their owners. navitok works with them by detecting them and reading their output files. It never copies their code, never changes their files and never installs them. These are not official integrations, and everything works without them.

**[Superpowers](https://github.com/obra/superpowers).** If you plan with Superpowers (brainstorming → writing-plans), navitok can import the plan file and turn it into versioned releases that each fit one session, with a schedule. The plan file is only read.

```bash
python3 <plugin>/scripts/integrations/superpowers.py detect
python3 <plugin>/scripts/integrations/superpowers.py ingest [--execution inline|subagent]
```

**[Graphify](https://github.com/Graphify-Labs/graphify).** If the project has a Graphify knowledge graph (`graphify-out/graph.json`), navitok reads it to estimate which files and how many lines each task touches, and prices tasks from that. Without a graph it can add a separately priced "build the map" release. Sessions with and without a graph are calibrated separately.

```bash
python3 <plugin>/scripts/integrations/graphify.py detect
python3 <plugin>/scripts/integrations/graphify.py apply        # scope plan.json tasks
python3 <plugin>/scripts/integrations/graphify.py map [--apply]
```

## Output trimming for tests and builds (optional)

Long test and build output can fill the context quickly. `python scripts/run.py -- CMD ...` runs a command and prints a trimmed copy of its output: errors, tracebacks and the last lines are kept, repeats are collapsed. The full output is saved to `.navitok/logs/`, and the exit code is the command's own.

It is off by default. To have Claude run tests and builds through it, add this to `.navitok/config.json`:

```json
"run_wrapper": true
```

Use an object instead of `true` to change the limits: `{"max_lines": 120, "head": 10, "tail": 40, "context": 3, "keep_logs": 20}`.

Until 1.0.7 a hook trimmed the output of every Bash command. In real use, 85% of what it trimmed was output Claude had asked to read, such as `cat` or `git diff`, and Claude then read the missing lines again. That saved nothing, so 1.0.8 removed the hook. The old `trim_output` setting is ignored, and `/navitok:setup` says so if you had it on. Whether trimming test and build output pays off is not measured yet.

## How estimates work

- **Ranges with a confidence score, never single numbers.** Cold-start ranges come from a heuristics table by task type and size. They narrow as your own history calibrates them.
- **Learning is per project today.** Each new project starts from the built-in seed (one maintainer, Pro plan, one project); learning across projects is planned for v1.1.
- **Percentages, not tokens.** Plan limits are modelled as % of a session and a week. navitok makes no claims about absolute token limits.
- **Never being cut off matters more than using the whole limit.** The stop threshold starts at 90% and can rise from your history, but never above 98%. In **strict** mode a release that does not fit is not started. **Flex** mode continues on extra usage past the limit.
- **Scripts compute, the model decides.** Claude splits the work into tasks. Every number comes from deterministic scripts, and replanning happens only between tasks, never mid-task.

## FAQ

**Does navitok send my data anywhere?** No. Its scripts work on local files only and make no network calls. They write to `.navitok/` in your project and `~/.navitok/`. They also read token counts from Claude Code's local transcripts, including those of your other projects, because parallel sessions use the same limit. Only time spans and token sums are kept, never names or text. The hooks and the statusline cost zero tokens.

**Does it see what I do on claude.ai or another machine?** Only through the account-wide session and weekly % that Claude Code reports (the statusline) or that you read from `/usage`. That usage shows up as external and is never treated as an estimation error. Other Claude Code sessions on this machine are not external: navitok counts their tokens from the local transcripts.

**Why does `/usage` attribute so much to navitok?** Claude Code counts everything Claude does while a skill is active, including the work itself. `/navitok:plan` keeps the navitok skill active while Claude plans your project, so that whole run is listed under navitok. We measured this in one real project:

- **The peak was 98% of 24 hours**, on a small day that was almost only one plan run and one checkpoint run. Only 12% of that plan run's tokens were in requests that touched navitok's own scripts or files.
- **Over all days, 8.7% was attributed to navitok**, and 9.6% was in requests that only touch navitok. So its own cost is real, but usually far below a single day's peak.

The hooks and the statusline add no model calls. Details are in [`docs/data-sources.md`](docs/data-sources.md) (Sprint 2, part b).

**Do I need Superpowers or Graphify?** No. navitok works without both. They add plan import and file-level scoping.

**Will it change my Claude Code settings?** Only the statusline, and only after you approve the exact change it shows. An existing statusline is wrapped, not replaced, and a backup is kept. It installs nothing.

**Why are the first estimates so wide?** They are cold-start ranges with low confidence. In navitok's own build the early ranges overestimated by 2–10×. After a few recorded sessions they calibrate to your usage (see below).

**Does it work on Windows?** Yes. navitok was built on Windows 11, and the tests run there. Use `python` where `python3` is the Store alias.

### Troubleshooting

**It always says "cold start".** navitok learns two things, in order. `/navitok:status` first shows `task estimates: waiting for the usage model 2/5`, then both counters, e.g. `usage model 5/5 · task estimates 1/5`. The **usage model** (how much of your limit a token costs) needs 5 sessions with token data and an account reading at both ends. **Task estimates** also need finished tasks with estimates, from `/navitok:plan`. If the count never moves:

1. Restart Claude Code (or `/reload-plugins`) after installing or updating, so the hooks load.
2. Run `/navitok:setup` and look at the **Recording health** row: when the last session was recorded, how many sessions have token data, the statusline snapshot's age, and any hook errors.
3. Set up the statusline. It is the fresh source of the account reading; without it most sessions have no reading at their start or end.
4. Start Claude Code in the folder that holds `.navitok/`. Sessions started in another folder are not recorded.

**"⚠ N hook errors" in the statusline or status.** navitok's hooks never block a session, so a failure is written to `~/.navitok/errors.log` instead (one log for all projects). Each line names the hook, the navitok version, the project and the file. `/navitok:setup` lists the newest errors and marks them as seen, which clears the warning. Please open an issue with the lines if they keep coming back.

**"Last reading is over 10 min old".** Normal at session start and when the statusline has not drawn for a while. It refreshes on its own while the statusline runs, or give a `/usage` reading.

## Built with navitok

navitok was built in 16 measured sprints before the 1.0 release (v0.0–v0.13, the v0.12.1 patch and v1.0a), each planned and measured with navitok's own approach. At the start of each sprint, Claude wrote per-task estimates as ranges, before any work. After the last commit, the maintainer read the real cost from `/usage`. All 16 sprints used 79% of a 5-hour session in total, 4.9% on average.

| Sprints | Actual inside the estimated range | Mean absolute error (vs. midpoint) | Mean actual | Mean estimate midpoint |
|---|---|---|---|---|
| v0.0–v0.8 (9) | 2 of 9 | 6.1 points | 4.4% | 10.6% |
| v0.9–v1.0a (7) | **7 of 7** | 2.1 points | 5.6% | 7.2% |

The estimates started out 2–10× too high and have stayed inside their range since v0.9. They still lean high, which is the intended direction: being cut off is worse than finishing early. `/usage` reports whole percents, so every number is ±1. One maintainer, one plan (Pro), one project: this improves the cold start, but it does not replace your own calibration. The sprint-by-sprint records are in [`docs/dogfood/REPORT.md`](docs/dogfood/REPORT.md) and [`docs/dogfood/ledger.jsonl`](docs/dogfood/ledger.jsonl).

## Contributing

- Scripts use the **Python 3.10+ standard library only** (including `curses` for the panel). Do not add dependencies.
- Tests: `python3 -m unittest discover -s tests -v` (`python` on Windows). CI runs them on Windows, Linux and macOS with Python 3.10 and the latest 3.x (`.github/workflows/tests.yml`).
- Local plugin testing: `claude --plugin-dir .`, then `/reload-plugins` after changes.
- **Manual smoke tests use an isolated home, like the test suite.** Point `HOME`, `USERPROFILE` and `NAVITOK_HOME` at a temporary folder before running a hook or script by hand, so it never writes to your real `~/.navitok/`. Build hook payloads with `json.dumps`, never by pasting values into JSON.
- Hooks and the statusline must be fast. They read local files only, make no network calls, and stay silent unless something changed.
- Claude Code's hook events, statusline fields and plugin manifest fields change over time. Check the official docs before using one, and record what you find in [`docs/data-sources.md`](docs/data-sources.md). Undocumented sources are allowed only behind an adapter with a fallback, marked unstable there.
- Never commit real user transcripts as fixtures. Use synthetic or anonymised data. The dogfood ledger is public and holds only percentages, token counts, task metadata and short notes.
- Third-party tools (Superpowers, Graphify): detect them and read their output files only. Never copy their code, never write into their files, and say "works with", never "official".
- Commits follow Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`).
- The build plan, sprint rules (§5) and measurement protocol (§6.1) are in [ROADMAP.md](ROADMAP.md).

## License

MIT. See [LICENSE](LICENSE).
