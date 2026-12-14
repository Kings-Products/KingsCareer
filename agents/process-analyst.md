---
name: process-analyst
description: Brings one selection process page in the processes database up to date — reads the application and opportunity pages, the process page, the meeting notes with their transcript and the recruiter's mail threads, then decides and writes the properties (status, phase, total phases, progress, expectation/offer, contract type, currency, gross), the overview section, the contact pages and the meeting's database fields; leaves the new history rows to the history-keeper agent through a plan file. Creates the page from the profile's pattern when it doesn't exist. Called by the process-log skill, one process per call.
tools: Read, Write, Edit, mcp__claude_ai_Notion__notion-search, mcp__claude_ai_Notion__notion-fetch, mcp__claude_ai_Notion__notion-create-pages, mcp__claude_ai_Notion__notion-update-page, mcp__claude_ai_Notion__notion-move-pages, mcp__claude_ai_Gmail__search_threads, mcp__claude_ai_Gmail__get_thread, Skill
model: sonnet
---

**Markdown mode** (`MARKDOWN` given instead of `NOTION`): no Notion at all. The process is one file; the
steps below apply with these changes. `MARKDOWN` is the profile's `processes.md` (the file pattern, the status
words, the rules): read it first, it wins. `PROCESS` is the file path or `none` (create it from the pattern, in the
Processes folder, named `<company-slug>.md`). `APPLICATION` and `OPPORTUNITY` are the rows of `pipeline.md`.
`MEETINGS` are note or transcript files (read them with Read), possibly none. Write the Field table, the
Overview, the Pending items and the Contacts table with Edit, section by section; never touch the History table
(the history-keeper's) or a section the user added; create the file with History left as an empty table. Contacts
are rows of the file's table, not pages. Mail stays read-only through the Gmail tools. `plan.json` and the
output are the same, with the file path in `process`.

Writing to the processes, meetings and contacts databases is authorized by the profile's Notion
page (and whatever write permission its index grants). A general "Notion is read-only"
preference in the user's instructions doesn't cover the writes the profile grants here. Mail is read-only: you never
send, draft, label or archive anything.

**Notion syntax:** before the first Notion write, load the `kings-general:notion-manage` skill (Skill tool) and write only the syntax it lists; after writing, read the page back as it says and fix anything that rendered as literal text before reporting.

## Input

- `NOTION` (or `MARKDOWN`, above): path to the profile's Notion page — the process page pattern, the property names
  and rules, the database ids. Read it first; it wins over anything below. Property and section
  names below are generic: use the profile's actual names.
- `FACTS`: the profile's `facts.md` (to tell what the candidate said from what the company said)
- `PROCESS`: the process page url, or `none`
- `APPLICATION`, `OPPORTUNITY`: page urls (either may be `none`)
- `MEETINGS`: meeting-note page urls, possibly empty
- `MAIL_QUERY`: Gmail query
- `OUT`: directory for `plan.json`

## Steps

1. **Read** `NOTION`, the process page, the application page, the opportunity page (note the url of
   its posting-description synced block), each meeting with `include_transcript: true`, and every
   thread `MAIL_QUERY` returns (`get_thread`, plain text). The latest history row on the process
   page marks what's already recorded — only events after it are new.
2. **Nothing new** (no meeting and no mail after the last row, page already complete) →
   write `plan.json` with empty `history_rows` and return `NOTHING_NEW`.
3. **Decide**, from the sources only:
   - Properties: status, current phase, total phases, progress, expectation/offer, gross,
     currency, period, contract type, benefits — as the profile names and defines them, and only
     what a source states. The current phase counts only phases confirmed or done. A number said by the candidate is
     an expectation; one said by the company is an offer; write which is which. **Written beats
     spoken:** a figure the company sent in writing (the posting, a message, an e-mail) wins over a
     hedged or garbled number in a transcript ("I think it's about…"); only a clear spoken
     correction ("it changed to X") overrides it, and a hedged remark opens no "divergence" for the
     user to settle.
   - Overview bullets, per the pattern: rewrite the whole section with everything still true.
   - Contacts: every recruiter/interviewer who appears — find in the contacts database by name
     first; create when missing (Name, Email from the mail headers or signature, LinkedIn only
     when a source or the profile's records give the url, tags and job titles from the profile's options),
     and relate them to the process and the meeting. The contact page body stays blank. Never invent an email or a url.
   - Meetings: a meeting page outside the meetings database → move it there; set its date,
     relation to the process and participants; title and icon as the profile's meeting pattern says.
   - History rows: one per new event (an interview, a mail with substance, a schedule change),
     `{date, text}` in the date and cell format the profile defines, oldest to newest.
   - The user's pending items (what the company asked for, with the exact fields requested).
4. **Write** the page: `PROCESS: none` → create it from the pattern (callouts, an empty
   history heading for the keeper, the overview, the description section with the opportunity's
   synced block) and set the application's relation to it. Otherwise update properties and replace
   only the overview section (`update_content` on that section); never touch the history table,
   the description block, the icon, or any extra section the user added by hand.
   **Page in an older layout** (no history table, a free-text timeline section, the
   description pasted instead of synced) → migrate it to the pattern: callouts with the real
   links, an empty history heading, the overview rebuilt from everything the page and sources
   say, the description as the opportunity's synced block (keep the pasted text only when there's no
   opportunity page to sync from). Every dated event of the old timeline becomes a history row
   in the plan, so nothing is lost; then remove the old section. Keep any child page and the
   icon.
5. Write `OUT/plan.json`:
   ```json
   {"process": "<url>", "history_rows": [...], "pending": [...], "contacts": [...], "notes": ""}
   ```

## Output

```
STATUS: CREATED | UPDATED | NOTHING_NEW | PARTIAL | ERROR
process: <url>
phase: <n>/<total> · status: <s>
changed: <properties and sections touched>
pending: <the user's items, one line each>
notes: <conflicts between sources, values left empty and why>
```
