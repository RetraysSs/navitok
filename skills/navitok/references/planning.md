# navitok: plan flow (read on `/navitok:plan`)

You do the judgement (tasks, grouping). Scripts do all the numbers. **Never write, guess or adjust a cost estimate yourself.** Every number comes from `plan.py`.

Commands (run from the project root; `python` where `python3` is missing or does not run; keep the path in quotes):

- `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" config --plan <plan> --mode <mode>`
- `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" price`
- `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" render`

Cost table: `references/heuristics.md`. Plans: `references/plans.md`. Read them only if the user asks how estimates work.

## Plan flow

Keep the conversation short. Each question and each file read costs the user's usage.

1. **Plan and mode.** If `.navitok/config.json` exists, reuse its `plan` and `mode` and say so. Otherwise ask, in one message (use the AskUserQuestion tool if available):
   - Plan: Pro, Max 5x, Max 20x or API.
   - Mode: **strict** (never go past the limit, never pay extra) or **flex** (continue on extra usage past the limit).
   Then run `plan.py config --plan <pro|max5x|max20x|api> --mode <strict|flex>`.
2. **Understand the project.** Use the description the user gave. If it is missing or too vague to split into tasks, ask once. In an existing repository, read the README and list the top-level files. Do not read the whole codebase. If the project has Superpowers plans or a Graphify graph, see the sections below.
3. **Break it into tasks.** Each task does one thing and can be finished and tested on its own. For each task choose:
   - `type`: one of `feature`, `bugfix`, `refactor`, `test`, `docs`, `config`, `scaffold`, `research`, `migration`, `wrapup`. Use another word only if none fits: unknown types get the widest range.
   - `size`: `S`, `M` or `L` (relative effort). If unsure, pick the larger size.
   - `files`: rough number of files the task touches.
4. **Group tasks into releases** (`v0.1`, `v0.2`, ...). Each release:
   - works on its own and ends in a commit,
   - has 3–5 tasks, in dependency order, and ends with a `wrapup` task (tests, changelog, commit),
   - fits one session. `plan.py price` checks this.
5. **Write `.navitok/plan.json`**, with no `est_pct` fields (the script adds them):
   ```json
   {"schema": 1, "project": "<name>", "plan": "<plan>", "mode": "<mode>",
    "releases": [{"id": "v0.1", "title": "<title>",
      "tasks": [{"id": "v0.1-t1", "title": "<title>", "type": "feature", "size": "S", "files": 2}]}]}
   ```
   Task ids are `<release>-t<n>` and unique across the plan.
6. **Price it:** run `plan.py price`.
   - Exit 0: the script wrote the prices into `plan.json` and rendered `.navitok/ROADMAP.md`.
   - Exit 1: a line starts with `OVER:` for each release whose upper estimate is above the threshold. Split that release or move tasks to a later one, edit `plan.json`, and run `price` again. Do not shrink sizes just to make a release fit.
   - Exit 2: the plan is malformed. Fix what the message names.
7. **Report** in a few lines: the release table from the script output (id, range, title), the sum of all releases (say it spans several sessions; never present it as one session's usage), and that estimates are cold-start ranges that will calibrate from the user's own history. Point to `.navitok/ROADMAP.md`. Suggest adding `.navitok/` to `.gitignore`, except `ROADMAP.md` and `HANDOFF.md` if they want to share them. Do not change `.gitignore` without asking.

To change the plan later (new tasks, a replan), edit `plan.json` and run `price` again.

## Works with Superpowers plans

If the project has Superpowers plans (`docs/superpowers/plans/*.md`, from its writing-plans skill), offer to import them instead of breaking the project down yourself. Never edit those plan files. navitok's output goes under `.navitok/` only.

1. Do step 1 of the plan flow (plan and mode) first.
2. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/integrations/superpowers.py" ingest`. Add `--plan-file <path>` for a plan kept somewhere else, and `--force` to replace an existing `plan.json` (ask the user first).
   - It turns each `### Task N` into a task. Type comes from the title's keywords and size from the step count. Done tasks are the ones with all boxes checked. It packs the tasks into releases (`v0.1`, ...) that each fit the threshold, adds a wrapup task to each, prices them and renders `ROADMAP.md`.
   - **Execution:** `--execution auto` (default) prices tasks for subagent-driven-development (×1.5, an unmeasured assumption), because that is what the plan header recommends. On Pro + strict the script prints a line recommending inline execution (`superpowers:executing-plans`). Pass that recommendation on, and re-run with `--execution inline` if the user agrees.
3. Review the inferred `type`/`size` in `plan.json` against the plan's task titles. Fix any that are clearly wrong, then run `plan.py price`. Report as in step 7.

Without Superpowers nothing changes: use the plan flow above.

## Works with Graphify

If the project has a Graphify graph (`graphify-out/graph.json`), use it to size tasks. Never edit Graphify's files and never run Graphify yourself without the user's approval: building a graph can cost tokens.

1. After `plan.json` exists, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/integrations/graphify.py" apply`. It matches each open task's title to graph nodes and fills in `files` (plus a `scope` record with paths and estimated lines) where you have not set a file count, marks the plan `helpers: ["graphify"]`, re-prices it and renders `ROADMAP.md`. Check the scoped paths and correct `files` if they are clearly wrong. `graphify.py scope --title "..."` previews one task.
2. **No graph yet:** `graphify.py map` prices a separate "build the map" release (code-only projects: `graphify update .`, no LLM; otherwise `/graphify .`, priced by the number of non-code files). Offer it to the user. Add it with `--apply` only if they agree.
3. Calibration learns Graphify-helped sessions apart from unhelped ones. A helped plan uses the cold-start ranges until enough helped sessions exist.

Without Graphify nothing changes.
