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
human present needs the permissions below settled first, or it stops at the first prompt.

**[KingsScript](https://github.com/Kings-Platform/KingsScript)'s `kings schedule`.** A scheduler built
for these runs: `kings schedule add <name> --at 09:00 --ai @<file> --claude-args "--chrome"` for a timed job,
`--on-demand --no-retry` for the application job the sweep starts when it ends (`kings schedule
trigger job-apply` from the sweep's `--on-finish` hook), `kings schedule resume <job>` for a run the
usage limit paused (the index's **Sweep resume command**), `kings schedule list` / `logs` for status.
Its README has the details; `kings schedule check` is a real run, not a status check.

**Claude Code's `/schedule`** (cloud routines): a cron-scheduled run in a cloud session. It fits the
browser-free runs (an API-only sweep, the brief from the pipeline); the ones that need your logged-in
Chrome run on your machine.

## Permissions

A scheduled run can't answer a permission prompt. Before the first unattended run, allow in the Claude
Code settings (`permissions.allow` of `~/.claude/settings.json`, or the project's `.claude/settings.json`)
what the runs do:

```json
{
  "permissions": {
    "allow": [
      "Agent(source-sweeper)", "Agent(source-validator)", "Agent(job-screener)", "Agent(form-filler)",
      "Agent(pipeline-keeper)", "Agent(opportunity-analyst)", "Agent(opportunity-writer)",
      "Agent(cv-tailor)", "Agent(cv-match-reviewer)", "Agent(linkedin-reader)",
      "Bash(python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py run *)",
      "Bash(python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py set *)",
      "Bash(python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py pending *)",
      "Bash(python3 -I <plugin>/skills/job-sweep/scripts/ats_list.py *)",
      "Bash(python3 -I <plugin>/skills/opportunity-log/scripts/status_check.py export *)",
      "Bash(python3 -I <plugin>/skills/opportunity-log/scripts/status_check.py check *)",
      "Bash(python3 -I <plugin>/skills/opportunity-log/scripts/status_check.py report *)",
      "Bash(python3 -I <plugin>/lib/linkedin_pause.py status)",
      "Bash(python3 -I <plugin>/lib/linkedin_pause.py write *)",
      "ClaudeInChromeDomain(www.linkedin.com)", "ClaudeInChromeDomain(boards.greenhouse.io)",
      "ClaudeInChromeDomain(jobs.lever.co)", "ClaudeInChromeDomain(jobs.ashbyhq.com)"
    ]
  }
}
```

- **Agents.** The documented rule is `Agent(<agent name>)`; a plugin agent's name is also written
  `kings-career:<name>` in a session, and whether that scoped form is needed in a rule is not
  documented — add the rule, then check `/permissions` (and `claude doctor`, which flags a rule that
  matches no tool) in a session before relying on it in an unattended run.
- **Scripts.** `<plugin>` is the plugin's folder (`claude plugin list` shows where it is installed; a
  plugin update changes the folder, so update the rules with it). Each rule allows one script and, for
  `sources_run.py`, one subcommand: the runs need `run` (the sweep and the repair confirmation), `set`
  (the repair run stores a script) and `pending`. Nothing else is allowed on purpose:
  - **`approve` and `show` are not in the list.** A scheduled run never approves a script. A new or
    changed script waits for you: `python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py pending
    --scripts <folder>`, then `show` and `approve` in your own terminal or session. Until then an agent
    reads that source.
  - **`linkedin_pause.py` has two rules, `status` and `write *`**, and nothing wider: the file it writes is the
    index's **LinkedIn pause file** (read from the profile, never passed on the command line), and `write`
    refuses to replace a file that does not start with a date. A rule with `*` after the script would also
    allow `--file <any path> write <text>`.
  - With script approval on `automatic` (`rules.md` → Discovery), add the `check` and `approve` rules too.
    `automatic` approves **every** script in the scripts folder, including the ones a pull brings from a Notion
    database someone else can edit: use it only when you are the only one who edits that database.
  - **`check` is not in the list**, because it runs a script nobody approved. A scheduled run stores a
    script untested and leaves it pending.
  - **`python3 -I *` and `curl *` are not in the list.** They mean "any code, any destination" in a session
    that reads untrusted web pages and may hold your logged-in Chrome. The plugin's scripts call `curl`
    themselves, which no rule limits. A sweeper or validator that would run `curl` by hand is asked for
    permission, is denied in an unattended run and falls back to `WebFetch` or reports the source; sweeps
    that rely on it read fewer sources. If you accept the risk anyway, `"Bash(curl -s -m 25 *)"` narrows the
    form only: it still reaches any host.
  - **`status_check.py apply` is not in the list**: it is the one subcommand that writes (the status of records).
    The weekly status run asks for it; allow `Bash(python3 -I <plugin>/skills/opportunity-log/scripts/status_check.py apply *)`
    only if you accept an unattended run closing records on the evidence the check printed. It never reopens a closed record.
  - **`apply_queue.py`** (the Notion application queue) reads and writes your Applications database: allow its
    `add`, `list`, `count` and `set` subcommands the same way, one rule each, if the sweep and the application run use it.
  - With a Notion pipeline, the same form for `<plugin>/skills/job-sweep/scripts/notion/sources.py` with
    its `pull`, `run` and `push` subcommands (not `script-set` unless a run stores scripts), and for any
    other script a run calls (`fetch_posting.py`, `discovery_log.py`). Your profile's own commands (a
    send-email script, a sources command) get their own rules.
  - Approval is not a sandbox: a script you approved runs with your access, whatever the rules say.
- **Browser domains.** Claude in Chrome asks per site; Claude Code writes the approval as a
  `ClaudeInChromeDomain(<exact host>)` rule — one per host, as the approval dialog records it
  (wildcards are not documented). "Permission denied … on this domain" during a run comes from this
  list, not from the site. Add the hosts of the job sites you use; `rules.md` → Autonomy decides
  whether the AI may add a missing host itself during a run or must stop and ask.
- **Headless runs** (`claude -p`) deny any action that would need an approval nobody is there to
  give; `--settings <file>` passes a settings file for that run, `--allowedTools` a list of rules.
- **What stays with you** is not a permission to grant: a password, an account, a CAPTCHA, a document
  number, a test — the runs stop and report those.

An automated approval step may still block an action it classifies as a real-world transaction (an
email whose text nobody saw in the chat, a submit relayed to a subagent): the skills are written to
make those clicks in the main session, with the profile's rule as the standing instruction.

## What a prompt should carry

Everything a skill would otherwise ask: the window (`SINCE`), which sources, the run folder, where the
report goes, and the standing instruction to submit (or not) that the profile's autonomy rules give.
A prompt never carries a fact or a rule the profile holds — it points at the profile.
