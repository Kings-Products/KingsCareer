---
name: process-log
description: Keeps each selection process in the candidate's pipeline true and complete — a page in the Notion processes database, or a file in the profile's processes folder when the pipeline is markdown — creates the page when an interview gets scheduled, and after each interview or recruiter email reads the meeting transcript and the mail thread to update properties (offer, expectation, contract, phases, progress, status), the overview, the contacts and the history table. Works without Notion. Use when the user says "an interview was scheduled", "the interview is over, read the transcript", "update my processes", "check if anyone replied", or after inbox-triage finds a process email. Hands each process to the process-analyst agent (decides and writes the page) and then the history-keeper agent (writes the history rows).
---

# Process log

A selection process has one page in the processes database, and it must always tell the truth:
what phase, what was said about money and contract, what the user still owes, what happened when.

| Step | Agent | Model | Does |
|---|---|---|---|
| Decide + page | `process-analyst` | Sonnet | Reads every source for one process (application page, process page, meeting notes with transcript, mail threads), decides properties, overview, contacts and the new history rows; writes the page, the contacts and the meeting's database fields → `plan.json` |
| History | `history-keeper` | Haiku | Adds the plan's rows to the page's history table (creates the table when missing), newest first, no duplicates |

The page model, the database ids and the fill rules live in the profile's Notion page
(`CAREER_PROFILE` → index → Notion), in its processes section. Read it; don't
decide the layout from memory.

**Markdown pipeline:** the same flow with one file per process instead of a page. The model is the profile's
`processes.md`, the files are in the index's **Processes folder**, and the agents run in their markdown mode
(`MARKDOWN` instead of `NOTION`). `pipeline-keeper` is not the writer here: it records one table row per event and
decides nothing, while a process file is several sections rewritten from mail and notes, which is the
analyst's job; `pipeline-keeper` still records the application's status change.

## 1. Load

**Requirements first:** `python3 -I <plugin>/lib/requirements.py process-log`. Exit 1 → with the user present, ask for what is
missing, write the answer where it says and go on; unattended → stop and put the list in the report. Never fill a
gap with a guess or a default. An item under "could not check" → look for it in the profile yourself; not there → it
is missing. The script cannot run (denied, no `python3`, an exit 2 other than a missing profile) → check the same
items by reading the profile, and go on.

`CAREER_PROFILE` (the named path; unmapped → `~/.kings-ai/career/README.md` when it exists, said in
one line; else ask) → index. Pipeline format `notion` → the Notion page: the processes, applications,
opportunities, meetings and contacts data source ids, the page pattern, the rule "interview scheduled →
process page". Otherwise → `processes.md` and the **Processes folder**; folder `none` → ask the user to name one
(`processes/` is the template's), and say that without it a process is only a status in `pipeline.md`
(`pipeline-keeper`, `EVENT: status`).

## 2. Pick the processes

| Request | Processes |
|---|---|
| "Interview scheduled with X" | X — create the page if it doesn't exist (the rule is absolute: a scheduled interview always has its page) |
| "The interview is over" / "read the transcript" | The process of that interview |
| "Update my processes" / "check for replies" | Every page whose status is in the profile's in-progress or to-do groups |

For each, resolve what the analyst needs:
- `PROCESS`: the process page url, or in markdown the file path (`none` → create `<folder>/<company-slug>.md`).
- `APPLICATION` / `OPPORTUNITY`: the application and opportunity pages (the application's
  relation to the process, or search by company); in markdown, their rows in `pipeline.md`
  (company + role).
- `MEETINGS`: meeting-note pages about this process since the last history row — the meetings
  database and, since the recorder can drop notes at workspace level, a search by company name
  limited to recent days. In markdown: the note or transcript files the user points at, possibly none.
- `MAIL_QUERY`: a Gmail query for the process (recruiter's address or domain, company name),
  `newer_than` the last history date minus one day.

## 3. Hand off

Per process, a scratch directory `OUT` of its own.

1. **Analysts in parallel** (batches of up to 5): `process-analyst` with `NOTION` (the profile's
   Notion page path; in markdown `MARKDOWN`, the path of `processes.md`), `FACTS`, the ids above, `PROCESS`, `APPLICATION`, `OPPORTUNITY`, `MEETINGS`,
   `MAIL_QUERY`, `OUT`.
2. **History keepers in parallel**: `history-keeper` with `PAGE` (the process url from the
   analyst's output; in markdown the file path), `FORMAT` (the profile's Notion page; `processes.md`) and `ROWS` (`OUT/plan.json` → `history_rows`). A plan with no new rows needs
   no keeper.
3. Markdown only: a created file or a changed status → `pipeline-keeper`, `EVENT: status` on the application
   (`in-process`, `Next step` = the next step with its deadline, or `see <folder>/<company-slug>.md`).
4. Once the last report is in, finish in the same turn.

`NOTHING_NEW` from an analyst → the process had no event since its last history row; report it
in one line, no keeper.

## Output

One line per process: `<Company>: <created | updated | nothing new> — phase <n>/<total>, status
<s>; <what changed>` and its url (or file path). Then, separately, the **user's pending items** collected from
all plans (references to send, forms, tests with deadlines) — those are the user's to do.

## What this skill never does

- Reply to a recruiter or send anything (that's `reply-drafter`, with approval)
- Delete a page, a contact or a meeting
- Invent a number: an offer, a range or a phase count goes in only when a source says it
