# Processes (markdown)

<!-- Only when the index says "Pipeline format: markdown table" (or csv) and you want selection processes tracked. -->
<!-- With `Pipeline format: notion` the processes live in the Notion database instead (notion.md). -->

A selection process is an application that moved past the first screen: a person talked to you, or a test
was set. Each one has **one file** in the folder named by the index's **Processes folder** (the template's value is `processes/`), called `<company-slug>.md` (`<agency>-<client>.md` through an agency). The file must always
tell the truth: what phase, what was said about money and contract, what you still owe, what happened when.

Read by `process-log` and its agents (`process-analyst` decides and writes the file, `history-keeper` writes the
history rows), by `inbox-triage` and by the morning brief. The Applications row stays in `pipeline.md`; its
`Next step` cell says `see processes/<company-slug>.md` once the file exists.

**Rule:** as soon as an interview with a person is scheduled (any phase, a first recruiter call included), the
file exists. An automated screening (an AI audio or chat, a recorded self-intro, a test platform) does not count.

## File pattern

Sections in this order; the agents keep any section you add by hand and never delete a file.

```
# <Company>

| Field | Value |
|---|---|
| Status | in progress |
| Current phase | 2 |
| Total phases | 4 |
| Progress | 2 / 4 |
| Expectation or offer | expectation: R$ 00,000 gross (you said) · offer: none yet |
| Gross · currency · period | 00,000 · BRL · month |
| Contract | e.g. employee / contractor |
| First contact | 2026-10-15 |
| Application | <Company> → <Role> (pipeline.md) |
| Posting | https://… |

## History

| Date | Description |
|---|---|
| 2026-10-20 | **Technical interview, 14:00, video.** Outcome: next phase.<br />  • asked about X<br />  • next: Y |
| 2026-10-15 | Recruiter call scheduled. |

## Overview

- Company, where the role came from, model and place, the main gap.
- Phases: 1. Recruiter call ✔ · 2. Technical interview ✔ · 3. Take-home · 4. Final.

## Pending (yours)

- Send references by 2026-10-25.

## Contacts

| Name | Role | E-mail | LinkedIn |
|---|---|---|---|
| Ana | recruiter | ana@example.com | https://www.linkedin.com/in/… |
```

- **Status:** `in progress`, `offer`, `rejected`, `no return`, `closed`, `done` (the Applications status stays in
  `pipeline.md`).
- **History:** newest first; a single fact is plain text, two or more become `  • …` lines joined with
  `<br />`; interview rows start with a bold title (phase, who, time, channel, outcome). Written only by
  `history-keeper`, which skips rows already there.
- **Overview and Pending:** rewritten whole after every event by `process-analyst`; no timeline in them.
- **Money:** a number you said is an expectation, one the company said is an offer; a figure the company sent in
  writing beats a hedged remark in a transcript. Nothing is written that no source states.
- **Meeting notes:** the analyst reads the files you list (a transcript, notes you saved) and the mail threads; with
  no notes folder, it works from mail and from what you tell it.
- **Contacts:** a name, a role, an e-mail from the mail headers or signature, a LinkedIn link only when a source
  gives it. Never invented.
