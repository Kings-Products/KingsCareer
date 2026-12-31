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
| [`job-apply.md`](job-apply.md) | `job-apply` over the application queue | An Application queue (folder or command) in the index; Chrome (the active tab is the form-filler's) | After a sweep that left roles (the chain below) — never beside another browser job |
| [`source-repair.md`](source-repair.md) | `source-check` over the scripts that stopped reading | Scripted sources, Script health and Repair queue in the index | After a sweep that left broken scripts (the chain below) |
| [`source-queue.md`](source-queue.md) | `source-check` in queue mode over the leads waiting for the browser | A Source queue in the index; Chrome | After the day's last sweep and its applications (the chain below), or daily when no other job uses Chrome |
| [`opportunity-status.md`](opportunity-status.md) | `status_check.py` over the open opportunities: closes what is closed, with evidence | Opportunities in Notion (or `pipeline.md`); no browser needed for the script, optional for the pass over what it could not settle | Weekly, on a day with no sweep |
| [`morning-brief.md`](morning-brief.md) | `inbox-triage`, then a short brief: today's events, emails that need an answer, processes, follow-ups, the latest sweep | A read-only mail tool (or nothing: the brief is built from the pipeline alone) | Daily, early; optionally again mid-afternoon |

The sweep and the application are separate runs on purpose: each has its own report, a sweep that found
nothing to apply to ends there, and the application run is **never retried automatically** (it starts again only for roles that arrived while it ran) — a retry
could send twice.

## The chain after a sweep

Three things may follow a sweep: the repair of broken source scripts, the applications and the check of new
sources. Each has a setting in the profile's index (*What runs after a sweep* in the template), `off` until you
turn it on; a profile made before these rows has all three off.

| Setting | Starts | When |
|---|---|---|
| Repair the source scripts after a sweep | `source-repair` | The Repair queue has files; beside the others, it never uses your browser |
| Apply to the roles that fit after a sweep | `job-apply` | The Application queue (command or folder) has roles |
| Check new sources after a sweep | `source-check` | The Source queue has leads, after the last sweep; never beside the applications. It also has the sweep queue its employers (`job-sweep` §7) |
| Job start command | | How a job is started, e.g. `kings schedule trigger {job}`; `none` → the chain only says what would start |
| Last sweep of the day | | Job names; `none` → every sweep |
| Repair scripts after these sweeps | | Job names; `none` → every sweep |

[`lib/after_sweep.py`](../lib/after_sweep.py) decides and starts; no model is involved. Call it when a job ends,
from your scheduler's finish hook.

**The browser slot.** `job-apply` and `source-check` both work in your browser, so only one of them runs at a
time. While one does, the chain starts neither: what a sweep asks for waits, and when the running job ends the
chain starts what waits, applications first. Each of the three jobs reports its end with a finish hook. With
`kings schedule`:

```bash
CHAIN='CAREER_PROFILE="$HOME/.kings-ai/career" python3 -I <plugin>/lib/after_sweep.py'
kings schedule add job-sweep --at 09:00 --ai @<prompts>/job-sweep.md --claude-args "--chrome" \
  --on-finish "$CHAIN"' sweep --job "$KINGS_JOB_NAME" --status "$KINGS_JOB_STATUS"'
kings schedule add job-apply --on-demand --no-retry --ai @<prompts>/job-apply.md --claude-args "--chrome" \
  --on-finish "$CHAIN"' apply --status "$KINGS_JOB_STATUS"'
kings schedule add source-check --on-demand --ai @<prompts>/source-queue.md --claude-args "--chrome" \
  --on-finish "$CHAIN"' sources --status "$KINGS_JOB_STATUS"'
kings schedule add source-repair --on-demand --ai @<prompts>/source-repair.md
```

- `<plugin>` is the plugin's folder, which changes with each update: point at it through a path you keep current.
- A paused sweep (`--status paused`) starts nothing; the resumed run's end does.
- **The `apply` and `sources` hooks are needed**, not only the sweep's. A job that reports no end holds the
  slot for 12 hours; after that the next event frees it, says that the job never reported, starts what waited
  (a source check that waited that long goes before new applications).
- A paused application run or source check keeps the slot until its resumed run ends.
- **A list that grows while its job runs** is taken by that same run ([`lib/queues.md`](../lib/queues.md)). A scheduler that
  keeps the request made meanwhile, as `kings schedule trigger` does, would then run the job once more for nothing:
  name in the index's **Job caught-up command** what drops that request, e.g. `kings schedule caught-up {job}`.
- The start command must return once the job is started. An answer that says `disabled` or `not started` counts
  as a failure, even with exit code 0.
- Don't also schedule `job-apply` or `source-check` by the clock: a run the chain didn't start is not in the slot.
- Other job names: `--apply-job`, `--repair-job`, `--sources-job`.
- `--dry-run` says what would start. The exit code is 1 when a job could not be started; the others still are.
- A source queue you already schedule by the clock needs no chain: leave the setting `off`, unless you also want
  the sweep's employers as leads.

Before you schedule a job, run `python3 -I <plugin>/lib/requirements.py <automation>`: a run with no one present stops at
what is missing.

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
`--on-demand --no-retry` for the application job [the chain](#the-chain-after-a-sweep) starts when a sweep ends,
`kings schedule resume <job>` for a run the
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
