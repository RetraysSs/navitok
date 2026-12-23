---
name: navitok
description: Plans a project into releases that each fit one 5-hour Claude session under the user's usage limits, priced as ranges of session %. Use when the user asks to plan or break down a project around their Claude usage limits, or runs /navitok:setup, /navitok:plan, /navitok:checkpoint or /navitok:status. Keeps a live schedule, warns when the next task no longer fits, writes handoffs, and reacts to one-line navitok notices about fit and replans.
---

# navitok: work in session-sized releases

Scripts do all the numbers; you do the judgement. **Never write, guess or adjust a cost estimate or a fit yourself.** Run scripts from the project root with `python3`, or `python` if `python3` is missing or does not run (common on Windows). Keep the path in quotes, e.g. `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/schedule.py" show`.

Read a reference only when you need it (paths under `${CLAUDE_PLUGIN_ROOT}/skills/navitok/references/`):

- `planning.md`: `/navitok:plan`, changing or replanning `plan.json`, Superpowers plans, Graphify graphs.
- `trimming.md`: before running tests or builds, once per session, if `.navitok/config.json` has `run_wrapper` on.
- `setup.md`: `/navitok:setup`, the statusline, the terminal panel.

## While you work

Hooks keep `.navitok/schedule.json` and `.navitok/ROADMAP.md` current before every prompt, at zero tokens (both are script-owned: never edit them). They also check whether the next open task fits. Your part:

- **Keep task statuses current in `plan.json`:** set `"status": "doing"` when you start a task and `"done"` when it is finished and tested. Change nothing else in it during work. The next prompt re-renders `ROADMAP.md`; you do not need to run `render`.
- **Do not run a fit check before each task.** The hook does it. `handoff.py fit [--task <id>]` stays for when the user asks.
- **If the user gives you a `/usage` reading**, run `schedule.py recompute --session-pct <session> --weekly-pct <weekly>` so the schedule uses it.
- To answer "where are we?", run `schedule.py show`. Do not compute fits yourself.

## Notices

A line starting with `navitok:` is added to your context only when something changed. Mention each one once; do not repeat it.

- **`next task … does not fit`**: do not start that task. Finish the one you are on, tell the user in one sentence and propose `/navitok:checkpoint`.
- **A release `no longer fits`**: finish the task you are on, then stop at a clean point and offer a checkpoint. Do not start the next task.
- **`fits this session again`**: continue with the plan.
- **`replan suggested`**: do not replan mid-task. When the current task is done, tell the user the reason in one sentence and ask whether to replan. Only if they agree, follow `planning.md` (edit `plan.json`, run `plan.py price`). If they decline, continue.
- If a line says the last usage reading is **over 10 min old**, ask the user once per session for `/usage` if the decision matters, and feed it with `schedule.py recompute`.

## Checkpoint flow

On `/navitok:checkpoint`, or when the user agrees to one:

1. **Stop at a clean point.** Do not start new work. If a task is half done, either finish its current small step or leave it as `doing`.
2. **Update `plan.json`:** mark finished tasks `done`. Run `plan.py render`.
3. **Commit** the work (`git status`, then one commit with a Conventional Commits message). Do not add `.navitok/` unless the user already tracks it. If nothing changed, skip the commit. If the project is not a git repository, skip this step and say so.
4. **Write the handoff:** run `handoff.py write`, with one `--note "<text>"` per thing the next session must know and cannot see in the files: a decision, a dead end, a half-finished idea, the user's note. One line each. It writes `.navitok/HANDOFF.md` with what is done, the next task, any uncommitted files and the last commit.
5. **Report** in two lines: the commit (or "nothing to commit") and the `Resume:` line the script printed.

## Resuming

When a session starts and `.navitok/HANDOFF.md` exists, a `navitok handoff` line is added to your context. Use it to say where work stands, for example "continuing v0.2, task 3", and continue from the next task. Read `.navitok/HANDOFF.md` only if you need the notes or the file list. Do not re-explore the repository to rediscover the state.

## Learning and status

navitok calibrates itself from `.navitok/history.jsonl` (written by the session hooks) into `.navitok/calibration.json` (script-owned: never edit it). After 5 learned sessions the price ranges, the stop threshold (90% up to 98%) and the fit buffer come from the user's own history, and usage outside Claude Code is measured and reserved, never counted as estimation error. Before that, everything stays at the cold start and external usage is reported as unknown, not zero.

On `/navitok:status`, or when the user asks how much is left, run `calibrate.py status` and show its output as is.

Do not invent usage numbers.
