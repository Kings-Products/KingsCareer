# Scheduled runs

The plugin is a routine, not a command: a sweep in the morning, the applications right after it, the
source queue when the browser is free, a brief of what needs you. Each run is a **prompt** that a
scheduler gives to Claude Code with no human present; the prompts here are generic versions that work
with the profile template — copy them to your profile, adjust the settings at the top (paths, times,
what the report should look like) and point your scheduler at them. Nothing in the plugin runs on its
own: these files are read by nothing until you schedule them.

| Prompt | Runs | Needs | Typical time |
|---|---|---|---|
| [`job-sweep.md`](job-sweep.md) | `job-sweep` over every active source, then hands the roles that fit to the application queue | The sources page; Chrome for browser sources | Daily, morning |
| [`job-sweep-linkedin.md`](job-sweep-linkedin.md) | The same sweep over the LinkedIn sources only (guest API, logged-in search, feed) | Chrome logged in to LinkedIn | Daily, evening |
| [`job-apply.md`](job-apply.md) | `job-apply` over the application queue | An Application queue (folder or command) in the index; Chrome (the active tab is the form-filler's) | Right after the sweep — never beside another browser job |
| [`source-repair.md`](source-repair.md) | `source-check` over the scripts that stopped reading | Scripted sources, Script health and Repair queue in the index | After the sweep |
| [`source-queue.md`](source-queue.md) | `source-check` in queue mode over the leads waiting for the browser | A Source queue in the index; Chrome | Daily, when no other job uses Chrome |
| [`opportunity-status.md`](opportunity-status.md) | `status_check.py` over the open opportunities: closes what is closed, with evidence | Opportunities in Notion (or `pipeline.md`); no browser needed for the script, optional for the pass over what it could not settle | Weekly, on a day with no sweep |
| [`morning-brief.md`](morning-brief.md) | `inbox-triage`, then a short brief: today's events, emails that need an answer, processes, follow-ups, the latest sweep | A read-only mail tool (or nothing: the brief is built from the pipeline alone) | Daily, early; optionally again mid-afternoon |

The sweep and the application are separate runs on purpose: each has its own report, a sweep that found
nothing to apply to ends there, and the application run is **never retried automatically** — a retry
could send twice.

## Ways to run them

**By hand.** Paste the prompt into a Claude Code session (or say "run the job search": the skill is
the same; the prompt only fixes the settings a scheduled run can't ask about).

**`claude -p` + cron or launchd.** Claude Code runs a prompt non-interactively with `claude -p`;
the prompt file is read from the shell:

```bash
# A daily sweep at 09:00, from the profile folder, with the Chrome extension attached.
# CAREER_PROFILE tells the hook and the scripts where the profile is, whatever folder the job starts in.
0 9 * * * cd ~/.kings-ai/career && CAREER_PROFILE="$HOME/.kings-ai/career" claude -p "$(cat schedules/job-sweep.md)" --chrome >> sweeps/cron.log 2>&1
```

On macOS, `launchd` (a `.plist` in `~/Library/LaunchAgents` with `StartCalendarInterval`) runs the same
command and, unlike cron, runs it when the machine was asleep at the scheduled time. A run with no
human present needs the [permissions](../docs/permissions.md) settled first, or it stops at the first prompt.

**[KingsScript](https://github.com/Kings-Platform/KingsScript)'s `kings schedule`.** A scheduler built
for these runs: `kings schedule add <name> --at 09:00 --ai @<file> --claude-args "--chrome"` for a timed job,
`--on-demand --no-retry` for the application job the sweep starts when it ends (`kings schedule
trigger job-apply` from the sweep's `--on-finish` hook), `kings schedule resume <job>` for a run the
usage limit paused (the index's **Sweep resume command**), `kings schedule list` / `logs` for status.
[Its page](https://github.com/Kings-Platform/KingsScript/tree/main/Scripts/Kings/Schedule) has the details; `kings schedule check` is a real run, not a status check.

A run report that waits for you goes on with `lib/report`'s `continue`: with Notion reports, schedule
`report.py continue` every few minutes and set `resume` in `reports.json` to your scheduler's resume command
([how](../lib/report/README.md#going-on-with-a-run)).

**Claude Code's `/schedule`** (cloud routines): a cron-scheduled run in a cloud session. It fits the
browser-free runs (an API-only sweep, the brief from the pipeline); the ones that need your logged-in
Chrome run on your machine.

## Permissions

A scheduled run can't answer a permission prompt, so what it needs is allowed before the first run, in
the profile's `.claude/settings.json`. The rules, the settings file to copy (including the `check` rules
for the source flows), how a refused action shows up and what is never allowed are all in
[`docs/permissions.md`](../docs/permissions.md).

## What a prompt should carry

Everything a skill would otherwise ask: the window (`SINCE`), which sources, the run folder, where the
report goes, and the standing instruction to submit (or not) that the profile's autonomy rules give.
A prompt never carries a fact or a rule the profile holds — it points at the profile.
