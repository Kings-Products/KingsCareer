# Run reports

One report per run of a flow, opened when it starts, updated while it goes and closed at the end. It is a
markdown file in the profile, or a page of a Notion database when the profile sets `data_sources.reports` in
`notion.json` — never both.

## Commands

A profile that opens its reports with a command of its own uses that one, and none of what follows.

`python3 -I <plugin>/lib/report/report.py`, then:

| Command | When |
|---|---|
| `start <job>` | Before any work. Prints the run's **ref** and nothing else |
| `stage <n> --ref <ref>` | As phase `n` starts |
| `watch <run folder> --ref <ref>` | Once, **in the background**, as soon as the run folder exists. Every minute it counts the running phase's files, until the report leaves "in progress": done, failed, needs you or paused, so start it again after a resume. After 6 hours with nothing written in the run folder it closes the report as failed; a later `finish` or resume still works. A `finish` that did not get through is run again by it |
| `file --ref <ref>` | Prints the path of the report file (below), to write before `finish` |
| `finish <job> --ref <ref> [--status ok\|failed\|paused]` | At the end; `ok` by default. Prints the report's path or page |
| `continue [--ref <ref>]` | When the user released what a report listed as waiting ([below](#going-on-with-a-run)) |
| `prune [--dry-run]` | Deletes local files whose run already has a done Notion page ([below](#prune)) |

`--ref` defaults to `KINGS_JOB_REF`, except in `continue`. A report command that fails says why on stderr and exits 1: it never stops
the run's own work.

**With a scheduler** (`KINGS_JOB_REF` is set), the scheduler runs `start` and `finish` as its start and finish
hooks; the flow runs only `stage` and `watch`, without `--ref`. It passes `KINGS_JOB_STATUS` (`ok`, `failed`,
`paused`, `resuming`), `KINGS_JOB_EXIT`, `KINGS_JOB_LOG` and `KINGS_JOB_RESUME_AT`; `start` with `resuming`
takes the same report back. **Without one**, the flow runs all four.

## Jobs and phases

| Job | Phases | Run folder |
|---|---|---|
| `job-sweep` | 1 Index · 2 Source sweep · 3 Browser re-read · 4 Duplicates · 5 Verification · 6 Enrichment · 7 Recording · 8 Triage and report | the sweep's run folder |
| `source-check` (queue run) | 1 Queue · 2 Validation · 3 Recording · 4 Scripts · 5 Report | the source queue |
| `source-repair` | 1 Read again · 2 Diagnosis and repair · 3 Confirmation · 4 Report | the repair run folder |
| `job-apply` | 1 List and check · 2 Applications · 3 LinkedIn invitations · 4 E-mail confirmation · 5 Report | `RUN` |
| `opportunity-status` | none: records checked out of records to check | its `RUN` |

What each phase counts is in [`flows.py`](flows.py); the skill of each flow names the files to write. A step
that keeps `<run folder>/progress-<phase number>.json` (`{"done", "total", "unit"}`) is shown on that phase too.

## The report file

A run leaves `<state>/<ref>.json` before `finish`, at the path `file` prints. Every key is optional, and one of
the wrong type is left out:

```json
{"summary": "one line", "markdown": "## ...", "file": "<path of the run's full report>",
 "opportunities": ["<opportunity page id>"], "metrics": {"<name>": 12},
 "waiting": [{"title": "<Company → Role>", "url": "...", "need": "<what the user has to do>", "details": "<markdown>",
              "kind": "login", "role": "<absolute path of the role file>"}]}
```

`markdown` takes titles, lists, pipe tables, bold and links. `file` is added under "Details", without what the
markdown above already says under the same title. `waiting` puts a checklist first and closes the report as
**needs you**. `kind` (`login`, `captcha`, `review`, `invite`) names it in the summary; without it, the words of
`need` do. An invitation that waits for an ok also has `"step": "invite"`, `person` and `link`.

## Going on with a run

The user ticks what they released, may write an answer inside an item, and asks to go on. Only ticked items go
on; with none ticked the report closes as done. With markdown reports they edit the file and ask in a
conversation (`continue --ref <ref>`; the HTML comments in that section are its marks). With Notion they set
the page's status to **Continue** and `continue`, run every few minutes, takes each such page, oldest first.

A released item's role file is changed as `job-apply` §2b says (one that is not `waiting` or `blocked`, a sent
one say, is left alone), and `<state>/<ref>.waiting.json` keeps
`{"run", "items"}` (`released`, `checked`, `note`) for the resumed job. The job is then resumed by the `resume`
command of `reports.json`, e.g. `["<scheduler>", "resume", "{job}", "{ref}"]`, run without a shell. It must return as soon
as the job has started. Exit `0` resumed; `75` busy, nothing changed, tried again at the next call; anything
else, role files restored (unless written since) and the reason printed. The same release never runs twice.
In a markdown report, an item left without its first line makes the one above hold two answer lines: nothing is
released until the leftover lines are removed. Without `resume`, `continue` puts the report back in progress and prints the run folder and the
ref, and the session goes on itself.

**Choices.** In a flow with `"continues": "choice"` each waiting item is an option
(`{"value", "title", "checked"}`) and the report file's `waiting_note` replaces the section's instructions.
`continue` writes `<state>/<ref>.choice.json` (`{"values": [...], "at"}`) and resumes, with none ticked too.
`job-apply` has `"continues": "roles"`; a flow without `continues` closes as done.

## Prune

Only with Notion reports. `"prune": {"<job>": ["sweeps/*.md"]}` are globs inside the profile folder, the day
being the first `YYYY-MM-DD` of the file name. Today and yesterday are kept, and so is a day with more files of
a glob than done pages of the job, or with any page of the job not done.

## Settings — `<profile>/reports.json`, optional

| Key | Default | What it is |
|---|---|---|
| `folder` | `reports` | Where the markdown reports go; relative paths are read from the profile folder |
| `state` | `<folder>/.state` | The run state and the report files |
| `texts` | English | Overrides of any visible string: the keys of `TEXTS` in [`config.py`](config.py), and a label, phase name, unit or front name by its English text |
| `flows` | none | Extra jobs, or a built-in job's label or phases: `{"<job>": {"label": "...", "phases": [{"name": "...", "done": "<counter>", "total": "<counter>", "unit": "..."}]}}` (counters: [`flows.py`](flows.py)). `"as": "<built-in job>"` gives another name that job's phases, bar, live summary and `continues`; `"continues"`: `roles` or `choice` |
| `resume` | none | The command that resumes a job, as a list with `{job}` and `{ref}` |
| `prune` | none | What `prune` may delete |

## Notion

Set `data_sources.reports` in `notion.json` and run `notion_check.py`. Property and status names are under
`names.reports` ([`profile-template/notion.md`](../../profile-template/notion.md)); the other texts are still
`reports.json` → `texts`. Metrics are written only to the number properties `names.reports.metrics` maps. The
status is written last, so an automation on it sees a complete page.

## Tokens

A scheduled job (`$KINGS_HOME/schedules/<job>.env` with `JOB_WORKDIR`) gets a "Tokens" section from the run's
Claude Code transcript. No transcript, no section.
