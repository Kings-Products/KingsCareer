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

`--ref` defaults to `KINGS_JOB_REF`. A report command that fails says why on stderr and exits 1: it never stops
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
 "waiting": [{"title": "<Company → Role>", "url": "...", "need": "<what the user has to do>", "details": "<markdown>"}]}
```

`markdown` takes titles, lists, pipe tables, bold and links. `file` is added under "Details", without what the
markdown above already says under the same title. `waiting` puts a checklist first and closes the report as
**needs you**; an invitation that waits for an ok also has `"step": "invite"`.

## Settings — `<profile>/reports.json`, optional

| Key | Default | What it is |
|---|---|---|
| `folder` | `reports` | Where the markdown reports go; relative paths are read from the profile folder |
| `state` | `<folder>/.state` | The run state and the report files |
| `texts` | English | Overrides of any visible string: the keys of `TEXTS` in [`config.py`](config.py), and a label, phase name, unit or front name by its English text |
| `flows` | none | Extra jobs, or a built-in job's label or phases: `{"<job>": {"label": "...", "phases": [{"name": "...", "done": "<counter>", "total": "<counter>", "unit": "..."}]}}` (counters: [`flows.py`](flows.py)) |

## Notion

Set `data_sources.reports` in `notion.json` and run `notion_check.py`. Property and status names are under
`names.reports` ([`profile-template/notion.md`](../../profile-template/notion.md)); the other texts are still
`reports.json` → `texts`. Metrics are written only to the number properties `names.reports.metrics` maps. The
status is written last, so an automation on it sees a complete page.

## Tokens

A scheduled job (`$KINGS_HOME/schedules/<job>.env` with `JOB_WORKDIR`) gets a "Tokens" section from the run's
Claude Code transcript. No transcript, no section.
