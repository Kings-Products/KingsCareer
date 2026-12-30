---
name: job-apply
description: 'Applies, one after another, to the roles a job sweep left for application — checks each is still new and open, sends it through the right route (form, email, Easy Apply), leaves for the user only what the profile says needs them (a company they asked to approve, a new free-text answer, a login, a CAPTCHA), and reports what was sent, what waits for the user and what got stuck. Use when a sweep''s application queue has roles (the scheduled application job, started by the sweep), or when the user says "apply to the sweep''s roles", "run the applications", "candidata nas vagas da varredura", "aplica nas vagas que fazem sentido". Also goes on with the roles an earlier run left waiting or blocked, once the user released them: "I logged in, go on with that application", "you can send it", "continue the applications", "já fiz o login, continua a candidatura", "retoma as candidaturas".'
---

# Job apply

`job-sweep` finds and records; this skill applies. Each application goes through the same skills
a single posting would (`ats-apply`, `application-email`, `linkedin-outreach`, `opportunity-log`)
— this skill holds the batch: what enters, the order, what waits for the user, and the report.

## 1. Load

**Requirements first:** `python3 -I <plugin>/lib/requirements.py job-apply`. Exit 1 → with the user present, ask for what is
missing, write the answer where it says and go on; unattended → stop and put the list in the report. Never fill a
gap with a guess or a default. An item under "could not check" → look for it in the profile yourself; not there → it
is missing. The script cannot run (denied, no `python3`, an exit 2 other than a missing profile) → check the same
items by reading the profile, and go on.

From `CAREER_PROFILE` (the named path; unmapped → `~/.kings-ai/career/README.md` when it exists,
said in one line; else ask): the index (the **Application queue** command or folder, the pipeline
format, CV paths), `rules.md` (Targeting exclusions, Red flags, Applications, Outreach, Autonomy — and the
companies the user wants to **approve before applying**), `facts.md`, `answers.md`.

**Pre-setup.** When the profile keeps its texts and rules in Notion (`notion.json` → `pages`), the plugin's hook copies them to `<profile>/.cache/` (`texts.md`, `application-rules.md`) before any skill starts: read the copy (`grep` the question's title in it). No such pages → read the profile's own markdown files, as always. A page in `notion.json` but no copy → run `python3 -I <plugin>/hooks/pre_setup.py` once. The copy serves the whole batch.

## 2. Take the queue

The `applications` queue of [`lib/queues.md`](../../lib/queues.md). The run ends when the queue is empty, not when the
first list is done:

- `python3 -I <plugin>/lib/queues.py open applications` gives what waits (`new`): the records, or the files; a
  scheduled run adds `--scheduled`. Exit 3 → another run is applying: add the roles you were given to the queue
  (`job-sweep` §6), then ask `live applications`: `live` → say so and stop; `free` → `open` again.
- **After each role**, `python3 -I <plugin>/lib/queues.py more applications`: its `new` joins this run, as the role files below;
  its `pending` are roles you already have. A record that stays `Queued` after its turn: `queues.py tried applications <id>`.
- Before the report (§5), after the invitations and the e-mails, `python3 -I <plugin>/lib/queues.py close applications`:
  `"closed": false` → apply to what it gives and close again; `true` → the report.
- The run can't go on (no browser) → `python3 -I <plugin>/lib/queues.py stop applications`.
- A run that goes on with released roles (§2b) doesn't open the queue.

**With an Application queue command** (the plugin's reference implementation, for a Notion Applications
database: [`scripts/apply_queue.py`](scripts/apply_queue.py)), the roles are what its `list` gives (status `Queued`; `To decide`
and `Blocked` records are not taken). Each record has the role fields of `job-sweep` §6 plus its
`id`; there is nothing to claim — the status is the claim. Still one `RUN/roles/<slug>.json` per
role, carrying the `id`. The outcome of a role is reported on its record, as §4 says. **Without
it**, the folder flow below.

Every file in the queue has the shape `job-sweep` §6 defines (a `sweep` id and its `roles`, each
with its link and channel — and its opportunity page when the pipeline is `notion`). Write one
`RUN/roles/<slug>.json` per role, the same role in two files once. The file stays in the queue: a run that dies leaves
its roles there for the next one. **Take each role out of the file's `roles` as it ends**, and delete the file with its last one.

**A role leaves the queue right before it is sent** (the final click, or the send command), never after: write
`"result": "blocked"` with `"detail": "check whether it was sent"` in its role file, then take it out of every queue file that has it, or `set <id> Blocked` with the
command (its real outcome replaces both next, as §4 says). A run that dies at that moment then never sends it twice.

A role file may also carry `ready`: what a session already prepared for that role, so nothing is built twice —
`cv` (the tailored CV's path), `text` (a free-text answer already written) and `state` (how far the
application went). Use it before building anything again; the user's `user_note` still wins over it.

Each role file gets its `result` **as soon as that role ends** — never at the end of the batch. A
run that stops halfway is resumed from the files: a role with a `result` is never applied again
(unless the user released it: §2b).

**Progress.** The [run report](../../lib/report/README.md) (a profile with a report command of its own uses that one instead): `start job-apply` when `KINGS_JOB_REF` is unset,
`stage <n>` as each phase starts (1 list and check · 2 applications · 3 LinkedIn invitations · 4 e-mail
confirmation · 5 report), `watch <RUN>` in the background, and `finish job-apply` when this run did the `start`,
after leaving `<state>/<ref>.json` (`report.py file` prints the path) with `summary`, `file` (`RUN/report.md`) and
the roles that wait for the user in `waiting`. It counts `roles/*.json` and, in
each, `result`, `invite` and `email_check`: write each the moment it is known.

## 2b. Go on with what the user released

A role that ended `waiting` or `blocked` isn't over: it needed one thing from the user. When they give
it (an ok, a login, an account, a value, a link), the role comes **back to this flow**, so the rest of
the application — record, recruiter, sources — happens as in any other. It is never finished by hand
outside the run.

A released role is a role file of an earlier `RUN` with **no `result`** and a `previous` field
(`{"result", "detail"}`: how it ended), plus `released` (when) and, optionally, `user_note` (what the
user answered). A report releases them with `continue` ([`lib/report`](../../lib/report/README.md): the user
ticks them in the report; give each waiting entry its `role` path, and an invitation its `step`, `person` and
`link`); the resumed run finds `RUN` in the report's `<state>/<ref>.waiting.json`. A
scheduled run checks that file first (`ref` = `KINGS_JOB_REF`): with `released` items there, it goes on with them
in that `RUN` instead of taking the queue. A released item whose role was already sent left its file alone: what
it asked for, and the `note`, are in the item. A profile with a report command of its own writes it its own way; asked in a
conversation, this skill writes it: find the role file, move `result` and `detail` to `previous`, add
`released` and the answer.

- `RUN` is that earlier folder, not a new one. Its roles **with** a `result` stay as they are; the ones
  without are the work.
- Run §3 again for each: days may have passed, the role may have closed, or the user may have sent it
  themselves.
- **The release covers what the report showed and nothing more**: the e-mail or the answer proposed
  there, the step named there. A text that has to change in substance is shown again (`waiting`).
- Reuse what is ready: the tailored CV, the letter, the answers in the role file. The form's tab may be
  gone or expired: open it again and fill it from those.
- Still behind the login, the CAPTCHA, the missing item → the same `blocked` / `waiting` again, saying
  so. Never try to get past it.
- **Only a step was waiting.** An application can be sent while its invitation waits for the user's ok (the
  only contact is a head of recruiting, say). That role keeps its `result`; the release is an entry of its
  `released_steps` (`{"step": "invite", "person", "link", "released"}`). Do that step alone, through
  `linkedin-outreach`, and write its `result` in the entry. The application is not touched.
- `user_note` is the user's own words: an answer for the form goes in as written; an instruction
  is followed. **A note that drops the role** ("pular", "skip this one", "não quero essa vaga") ends it as
  `skipped` with the detail `user opted out`, and the record says so: the application, when one
  exists, gets the profile's withdrawn/discarded status; otherwise the opportunity page records that the
  user chose not to apply. It never comes back in a later list.

**LinkedIn pause.** `python3 -I <plugin>/lib/linkedin_pause.py status` before the run's LinkedIn steps (rule:
`linkedin-outreach` §0). `paused` → no recruiter search and no invitation today: §4b and §4c are left pending, and
the report says so. A LinkedIn warning during the run writes the pause and stops those steps the same way.

## 3. Check — before any form

Per role, in this order; the first that fails ends the role with `result: skipped` and the reason:

1. **Already applied** — the pipeline has an application to this company for this role (same
   text, a repost, another title of it). Checked again here: the sweep's check is hours old, and
   the user may have applied by hand.
2. **Excluded** — a company or platform on the profile's never-apply lists.
3. **Closed** — the posting no longer opens or says it's closed.

## 4. Apply — one role at a time

Agents that click or type share the browser: **one role at a time**, never in parallel. Open an
anchor tab before the first (`tabs_context_mcp` with `createIfEmpty`) and keep it. Route by the
role's channel, as `job-intake` §5 does: a form or Easy Apply → `ats-apply`; a published email →
`application-email`; a post whose author asks for a DM → `linkedin-outreach` (the application
waits for the connection: `waiting`).

`ats-apply` fills with `SUBMIT: no`, and **this session makes the final click** once the report
shows nothing left — the instruction to submit is the profile's autonomy rule, read here, never a
message relayed to the agent. The role is left **filled, unsubmitted, with its tab open** —
`result: waiting`, with what is missing — when:

- the company is on the user's approve-first list. Only a clear ok that names that company, or a release of
  its role (§2b), approves it: "send them all", "don't ask me" or "I think I already said ok" does not. The other
  roles go on, and the report asks for the ok;
- a free-text answer has to be shown first (`ats-apply` §2, step 3: a new question, one about the company, or one
  that only resembles an approved answer) — the answer `answer-writer` proposed goes in the report. A question
  the bank already answers, in other words or not, doesn't stop the role;
- an optional item the profile wants done needs the user (a video, an audio);
- a salary question has no answer in the profile;
- a work authorization, sponsorship, non-compete or conflict of interest question has no answer the person gave
  (`ats-apply` §3, *Voluntary and personal questions*);
- a red flag from `rules.md`.

Something only the user can unblock — a login, an account to create, a CAPTCHA, a document
number, a site the browser extension isn't allowed on — ends the role with `result: blocked`,
what is needed and the tab left open as far as it went. Never work around it; go on with the next
role.

Each role file ends with: `result` (`sent` | `waiting` | `blocked` | `skipped`), `detail` (one
line: the confirmation, or what's missing), `url` of the form tab, the free-text answers sent or
proposed, and `recorded: true` once the pipeline has it: a `sent` role through `opportunity-log`
(`notion`) or `pipeline-keeper` with `EVENT: application` plus `EVENT: status` on its Opportunities
row → `applied` (markdown); a `waiting` or `blocked` role through the pipeline's queue
(`pipeline-keeper`, `EVENT: queue`).

**With the queue command**, each outcome is also set on the role's record, as soon as the role ends:

| Outcome | Record |
|---|---|
| `sent` | `<command> set <id> Applied` (or `Confirmed` when the platform confirmed) |
| `waiting`, `blocked` | `<command> set <id> Blocked`, the reason (login, CAPTCHA, text to approve) in the report. A `Blocked` record is skipped by later runs until the user sets it back to `Queued` |
| `skipped` — closed or no longer fitting | `<command> set <id> trash`, the reason in the report |

In a `notion` pipeline the record **is** the application page, so the record step of a `sent` role
(`opportunity-log`, and its `opportunity-writer`) updates it — the record's id goes in as
`APPLICATION`, the plan's `application.page_id` — and never creates a second application page.

## 4b. After each application sent — outreach

The same step `job-intake` §5 runs for a single posting, with the rule from `rules.md` → Outreach
("a posting link always means…"): when the rule asks for it, the role's recruiter or the posting's
author gets the invitation through `linkedin-outreach` (within the weekly budget; `queued: quota`
past it; nothing when already connected or when the rule names no one). Someone the rule leaves for the
user's ok is not invited: the report asks for it, with who the person is and the note, and it is released
like a waiting role (§2b). **Finding only such a person (a founder, a head of recruiting) is that case, never
"no recruiter found"**: it becomes the report's waiting entry for the invitation, so the user decides. An empty
rule → ask once, write the answer there. Never for a role that ended `waiting`, `blocked` or `skipped`.

The role file keeps the step's outcome in `invite`: `{"sent": [<names>]}`, `{"waiting": "<person>"}`,
`{"queued": "quota"}` or `{"none": "<who was searched and why no one fits>"}`, so a missing invitation
always says why.

## 4c. After each application sent — recruiters' employers (optional)

Only when `rules.md` → Discovery has **both** *Read LinkedIn profiles to discover sources* and *After each
application, find the company's recruiters…* set to `yes` (the second is `no` by default), the LinkedIn pause
file is clear, and the role ended `sent`. Otherwise skip it without a mention.

1. Find who recruits at the role's company: [`find-recruiters.md`](../linkedin-outreach/scripts/find-recruiters.md)
   (the People tab; no profile is opened).
2. Keep their slugs, and **after the last role of the batch** write all of them to one file of the `recruiters` queue
   ([`lib/queues.md`](../../lib/queues.md)), `<Discovery log>/handed/<run>.json` (`{"slugs": [...], "from": "<run>"}`).
   Then `python3 -I <plugin>/lib/queues.py live recruiters`: `free` → start one `source-discovery` run **from its
   experience stage** (a background subagent); `live` → the one that is running takes them. No **Discovery log** in the index →
   give the slugs to the run directly. No other LinkedIn page is opened until it ends.
   It reads their employers, dedupes against the log and the sources page, and hands the new companies to
   `source-check`. The run never invites, follows or messages anyone. In a scheduled run, with a
   **Source queue** in the index and **Check new sources after a sweep** `on`, tell it to queue them instead of
   validating them (`source-discovery` §6): one queue run at the end covers the sweep's employers and these.
3. Companies on the profile's exclusion list are skipped without a mention. A LinkedIn warning stops the step and
   writes the pause file.

The role file keeps the outcome in `discovery`: `{"recruiters": [<slugs>], "handed": <n>}`, or `{"skipped": "<why>"}`.
The slugs are written as soon as they are found, so a batch that stops halfway hands them over when it goes on.
This step never changes the invitation of §4b: who is invited is `rules.md` → Outreach.

## 4d. After the applications — the confirmation e-mails

Some sites only finish an application by e-mail: a link to verify the address, an account to activate, a
follow-up form or a test. Nobody reads that mail during the run, so the application stays half done. Once every
role of the run has ended (after §4b and §4c), and only when the profile's index names an **e-mail reading tool**
(none → skip it, saying so in one line of the report):

1. Wait about a minute after the last application was sent: confirmations take a few seconds to arrive.
2. With that tool, **read only**, search the mail received since the run started for each `sent` role — the
   company, the platform's sender (`greenhouse`, `lever`, `ashby`, `breezy`, `teamtailor`…) or the role's title.
   Subject and snippet are usually enough; open the message only when it may ask for something.
3. Classify each one, with the classes of [`inbox-triage`](../inbox-triage/SKILL.md) §3:

| Found | `email_check.status` | What happens |
|---|---|---|
| "Application received", "thank you for applying" | `confirmed` | Nothing more |
| Verify the e-mail, activate the account, a follow-up form, a test | `action` | The role becomes a **Waiting for you** entry of the report: what to do and the link. The role's `result` stays `sent` |
| A rejection already | `rejected` | The pipeline records it, as `inbox-triage` §3 says |
| A person writing (a recruiter's question) | `action` | Waiting for you, and the message goes to `reply-drafter`; never answered here |
| Nothing yet | `none` | Said in the report; not a problem |

Each role file keeps it in `email_check`: `{"status", "thread": "<id>", "detail": "<one line>"}`.

**Never click a link of these e-mails** (verification, activation, form, unsubscribe) and never reply: they
belong to the user. A run with a single application, made on request in a conversation, does this step too and
says the result in the chat.

## 5. Report

With the queue command the counts and the report are the same — the records already carry each
outcome.

`RUN/summary.json` with the counts (`sent`, `waiting`, `blocked`, `skipped`), then the report the
profile asks for — grouped, one line per role, each linked to its opportunity page (or to the
posting). Before a role is listed under "Waiting for you", check its live state — the tab, the
pipeline row — so an item the user already handled meanwhile is not listed again:

```
Sent: <n>         <Company → Role> — <platform>, <confirmation>; free-text answers sent
Waiting for you: <n>   <Company → Role> — <what's missing>; tab open; proposed answer, in full
Blocked: <n>      <Company → Role> — <login | account | CAPTCHA | …>; tab open
Not applied: <n>  <Company → Role> — <already applied | excluded | closed>
E-mail: <n>       <Company → Role> — <confirmed | action: what to do | rejected | nothing yet>
```

A sent role whose e-mail asks for something (§4d) is listed under "Waiting for you" too, with the link.

Every waiting or blocked role says, in a few words, **the one thing the user has to do** ("log in to
X", "approve the e-mail", "record the video and send the link"), and how to release it (§2b). A run that
went on reports the whole `RUN` again, not only the roles it touched.

Finish inside the turn: the report is the hand-back, and a scheduled run that ends waiting on an
agent ends with nothing reported.

## What this skill never does

- Apply twice: a role with a `result` is done, whatever the reason the run stopped, until the user releases it
- Submit for a company on the approve-first list, or a red-flag posting
- Log in, create an account, accept terms, or get around a CAPTCHA
- Close a tab left for the user
- Apply to a role that didn't come through the queue — new roles come from `job-sweep`
