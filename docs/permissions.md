# Permissions

Everything the plugin needs to be allowed to do, in one place. In a session Claude Code asks and you
answer; a scheduled run has nobody to answer, so what it needs must be allowed **before** the first run.

#### Index

- [What each capability needs](#what-each-capability-needs)
- [Scheduled runs](#scheduled-runs)
- [The profile's settings file](#the-profiles-settings-file)
- [Rules, one by one](#rules-one-by-one)
- [When an action is refused](#when-an-action-is-refused)
- [What is never allowed](#what-is-never-allowed)

## What each capability needs

| Capability | Needed by | How to allow it |
|---|---|---|
| Browser: Claude in Chrome extension, signed in to the sites you use | Every skill that opens a page: `job-sweep`, `source-check`, `job-apply`, `ats-apply`, `linkedin-outreach`, `job-intake`, `platform-profile`, `blind-review` | Install the extension and connect it. The first visit to a site asks for permission; the approval is saved as `ClaudeInChromeDomain(<exact host>)`, one rule per host. A scheduled run starts with `claude --chrome` and denies any host that has no rule. "Permission denied ... on this domain" comes from this list, not from the site |
| Notion connector | `opportunity-log`, `process-log`, the Notion pipeline of a sweep | Connect Notion in claude.ai. Allow the tools the agents list: `notion-search`, `notion-fetch`, `notion-create-pages`, `notion-update-page`, `notion-move-pages` (as `mcp__claude_ai_Notion__<tool>`) |
| Notion CLI (`ntn`), logged in | The Notion scripts of a sweep (`sources.py`, `apply_queue.py`, `status_check.py` on Notion) and the pre-setup hook. A markdown profile never calls it | Install and log in once in a terminal. The scripts run it themselves, so they need the script rules below, not a rule for `ntn` |
| Mail, read: Gmail connector | `inbox-triage`, `process-log`, `opportunity-log`, `morning-brief` | Allow only the read tools: `mcp__claude_ai_Gmail__search_threads`, `mcp__claude_ai_Gmail__get_thread`, `mcp__claude_ai_Gmail__get_message`. Do not allow `send_message`, `create_draft`, `reply` or `forward`: sending goes through the profile's own send command, which attaches the CV |
| Bash and `python3` 3.9+ | The plugin's scripts: `requirements.py`, `queues.py`, `sources_run.py`, `ats_list.py`, `status_check.py`, `fetch_posting.py`, `linkedin_pause.py`, `apply_queue.py`, `cv_build.py`, the Notion scripts, and the profile's own commands (send, CV match, sources) | One `Bash(...)` rule per script and subcommand, see [Rules, one by one](#rules-one-by-one). Never `Bash(python3 -I *)` or `Bash(curl *)`: they allow any code and any destination |
| Playwright (optional) | Source scripts that need a rendered page | Install it for the same `python3` the runner uses: the runner runs scripts with `python3 -I`, so a Playwright installed for another interpreter is not found and the source falls back to a browser agent. Install with that interpreter (`python3 -m pip install playwright`, then `python3 -m playwright install chromium`) |
| `reverse-api-engineer` (optional) | `source-check`: the last try to find a source's API before it is left to the browser | Install it yourself (`uv tool install reverse-api-engineer`, a release after 0.19.0, with Node.js 20.19+, Google Chrome and a signed-in Claude Code or an API key); no skill installs or updates it. For unattended runs add `Bash(python3 -I <plugin>/skills/source-check/scripts/reverse_api.py *)`: that script always holds the tool in its sandbox, so never allow `reverse-api-engineer` itself. Each run is a model session with its cost. The call it finds is tested with `curl`, so a run that denies `curl` skips this step. The captured traffic is deleted; the tool's own history and the session transcript (`~/.reverse-api`, `~/.claude/projects`) stay on your machine |
| Subagents (Agent tool) | Every skill that hands work to an agent | `Agent(<agent name>)` per agent, e.g. `Agent(source-sweeper)`. Check `/permissions` and `claude doctor` before relying on the form `kings-career:<name>` |
| Web fetch and search | `source-sweeper`, `source-validator`, `job-screener` | Allow `WebFetch` and `WebSearch`. Without them a sweeper that would fetch a page asks, is denied in a scheduled run and reports the source as unread |

The source-validator's headless probe runs `python3` too. A scheduled run allows no general `python3` rule (see below), so the probe may be refused there; the validator then leaves the source pending with that reason in `tried`, and never records it browser-only on `curl` alone. Run the queue in a session that can approve it, or allow that probe yourself.

## Scheduled runs

A headless run (`claude -p`) denies any action that would need an approval nobody is there to give.
Two pieces settle that:

| Piece | What it does |
|---|---|
| `--allowedTools` or a settings file (`--settings <file>`) | The rules above, so the run never reaches a prompt |
| `--permission-mode auto` | An automatic classifier judges each action that no rule covers, and may refuse some. It refused running `sources_run.py check` on a script another agent wrote, as "undermining oversight". A rule that names the command removes the doubt for that command; it does not remove the refusal of an action you did not cover |

```bash
cd <profile folder> && claude -p "$(cat schedules/job-sweep.md)" --chrome --permission-mode auto
```

The working directory of a scheduled run is the profile folder, so its `.claude/settings.json` applies
to every run without a flag.

## The profile's settings file

`<profile folder>/.claude/settings.json`, for the source flows (sweep, source queue, source repair).
`<plugin>` is the plugin's folder (`claude plugin list` shows where it is installed; a plugin update
changes the folder, so update the rules with it). `<python3>` is the absolute path of the interpreter the
runner uses (`command -v python3`); write both forms, because a run may call either.

```json
{
  "permissions": {
    "allow": [
      "Agent(source-sweeper)", "Agent(source-validator)", "Agent(job-screener)", "Agent(form-filler)",
      "Agent(pipeline-keeper)", "Agent(opportunity-analyst)", "Agent(opportunity-writer)",
      "Agent(cv-tailor)", "Agent(cv-match-reviewer)", "Agent(linkedin-reader)",
      "WebFetch", "WebSearch",
      "mcp__claude_ai_Gmail__search_threads", "mcp__claude_ai_Gmail__get_thread", "mcp__claude_ai_Gmail__get_message",
      "Bash(python3 -I *sources_run.py check *)",
      "Bash(<python3> -I *sources_run.py check *)",
      "Bash(python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py run *)",
      "Bash(python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py wait *)",
      "Bash(python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py set *)",
      "Bash(python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py pending *)",
      "Bash(python3 -I <plugin>/skills/job-sweep/scripts/ats_list.py *)",
      "Bash(python3 -I <plugin>/skills/source-check/scripts/company_leads.py *)",
      "Bash(python3 -I <plugin>/skills/source-check/scripts/board_probe.py *)",
      "Bash(python3 -I <plugin>/skills/ats-apply/scripts/cv_build.py *)",
      "Bash(python3 -I <plugin>/skills/opportunity-log/scripts/status_check.py export *)",
      "Bash(python3 -I <plugin>/skills/opportunity-log/scripts/status_check.py check *)",
      "Bash(python3 -I <plugin>/skills/opportunity-log/scripts/status_check.py report *)",
      "Bash(python3 -I <plugin>/lib/report/report.py *)",
      "Bash(python3 -I <plugin>/lib/requirements.py *)",
      "Bash(python3 -I <plugin>/lib/queues.py *)",
      "Bash(python3 -I <plugin>/lib/linkedin_pause.py status)",
      "Bash(python3 -I <plugin>/lib/linkedin_pause.py write *)",
      "ClaudeInChromeDomain(www.linkedin.com)", "ClaudeInChromeDomain(boards.greenhouse.io)",
      "ClaudeInChromeDomain(jobs.lever.co)", "ClaudeInChromeDomain(jobs.ashbyhq.com)"
    ]
  }
}
```

The two `sources_run.py check` rules are for the runs that test a script before it is approved
(`source-check` and the source queue). They are the only rules here that run code nobody approved yet:
leave them out when your scheduled runs should only store a script and leave it pending.

## Rules, one by one

- **Scripts.** Each rule allows one script and, for `sources_run.py`, one subcommand: the runs need
  `run` (the sweep and the repair confirmation), `set` (the repair run stores a script) and `pending`.
  Nothing else is allowed on purpose:
  - **`approve` and `show` are not in the list.** A scheduled run never approves a script. A new or
    changed script waits for you: `python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py pending
    --scripts <folder>`, then `show` and `approve` in your own terminal or session. Until then an agent
    reads that source.
  - **`linkedin_pause.py` has two rules, `status` and `write *`**, and nothing wider: the file it writes is
    the index's **LinkedIn pause file** (read from the profile, never passed on the command line), and
    `write` refuses to replace a file that does not start with a date. A rule with `*` after the script
    would also allow `--file <any path> write <text>`.
  - **`check`** runs a script before you approved it. With script approval on `ask` (the default), allow it
    only if you accept that; without the rule a scheduled run stores the script untested and leaves it
    pending. With approval on `automatic` (`rules.md` -> Discovery), add the `approve` rule too.
    `automatic` approves **every** script in the scripts folder, including the ones a pull brings from a
    Notion database someone else can edit: use it only when you are the only one who edits that database.
  - **`requirements.py`** (the first step of most skills) only reads the profile and prints what is missing.
  - **`queues.py`** (the start, each batch and the end of a run that works through a queue) reads the queue and writes
    only its state and the chain's in the profile's `.cache/`. It also runs two commands your index names: the Application queue
    command (`list`) and the Job caught-up command. When a conversation leaves a queue, it also starts the job a sweep
    asked for meanwhile, with your Job start command. `after_sweep.py ask` runs only in conversations: it needs no rule.
  - **`company_leads.py`** (the last step of a sweep, when the profile checks new sources, and `checked` in a
    queue run) only writes lead files and `checked.tsv` in the Source queue folder. The rule has a `*`, so it also allows another `--queue`.
  - **`board_probe.py`** (`source-check` on company leads) sends read requests to public hiring systems and to the
    websites of the leads, and appends to the output file it is given. The rule has a `*`, so it also allows other files.
  - **`python3 -I *` and `curl *` are not in the list.** They mean "any code, any destination" in a session
    that reads untrusted web pages and may hold your logged-in Chrome. The plugin's scripts call `curl`
    themselves, which no rule limits. A sweeper or validator that would run `curl` by hand is asked for
    permission, is denied in an unattended run and falls back to `WebFetch` or reports the source; sweeps
    that rely on it read fewer sources. If you accept the risk anyway, `"Bash(curl -s -m 25 *)"` narrows
    the form only: it still reaches any host.
  - **`status_check.py apply` is not in the list**: it is the one subcommand that writes (the status of
    records). The weekly status run asks for it; allow
    `Bash(python3 -I <plugin>/skills/opportunity-log/scripts/status_check.py apply *)` only if you accept an
    unattended run closing records on the evidence the check printed. It never reopens a closed record.
  - **`apply_queue.py`** (the Notion application queue) reads and writes your Applications database: allow
    its `add`, `list`, `count` and `set` subcommands the same way, one rule each, if the sweep and the
    application run use it.
  - With a Notion pipeline, the same form for `<plugin>/skills/job-sweep/scripts/notion/sources.py` with its
    `pull`, `run` and `push` subcommands (not `script-set` unless a run stores scripts), and for any other
    script a run calls (`fetch_posting.py`, `discovery_log.py`). Your profile's own commands (a send-email
    script, a sources command) get their own rules.
  - Approval is not a sandbox: a script you approved runs with your access, whatever the rules say.
- **Agents.** The documented rule is `Agent(<agent name>)`; a plugin agent's name is also written
  `kings-career:<name>` in a session, and whether that scoped form is needed in a rule is not documented:
  add the rule, then check `/permissions` (and `claude doctor`, which flags a rule that matches no tool)
  before relying on it in an unattended run.
- **Browser domains.** One `ClaudeInChromeDomain(<exact host>)` per host, as the approval dialog records it
  (wildcards are not documented). Add the hosts of the job sites you use; `rules.md` -> Autonomy decides
  whether the AI may add a missing host itself during a run or must stop and ask.

## When an action is refused

A refusal (no rule, or the classifier under `--permission-mode auto`) does not fail the run: the run ends
"ok" and the action is simply not done, for example a script left unchecked or a source read by an agent
instead. Look in the run's log (the scheduler's log for that job; with `kings schedule`, `kings schedule
logs <job>`) for the denied tool call, then add the matching rule to the profile's settings file. A
classifier refusal of an action you do want is fixed the same way: a rule that names the command.

An automated approval step may also block an action it classifies as a real-world transaction (an email
whose text nobody saw in the chat, a submit relayed to a subagent): the skills make those clicks in the
main session, with the profile's rule as the standing instruction.

## What is never allowed

No permission unlocks these; the runs stop and report them. The full list is on the site:
[What it never does](https://kings-products.github.io/KingsCareer/guides/Autonomy.html#text-what-it-never-does).

| Never | What happens instead |
|---|---|
| Logging in or creating an account | Pre-fills what it can; you finish |
| Solving a CAPTCHA or getting around a bot check, a paywall or a login wall | The run stops and reports the page |
| Sending a message, reply or application without your ok (or the delegation in `rules.md`) | The text is shown, or queued, and waits for you |
| Approving a source script in a scheduled run (unless `rules.md` sets `automatic`) | The script is stored and left pending |
