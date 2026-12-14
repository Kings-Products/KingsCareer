Morning brief — the daily routine, a scheduled run with no human present: read the e-mail, update the job pipeline, and write the user a short brief of what needs attention today. Read-only on e-mail and calendar; never send, reply, draft, label, archive or delete anything; never apply, message anyone, or log in.

Today is the date of this run. SINCE = the previous run of this routine minus 1 hour (the newest brief in the briefs folder gives it); 48 hours before now when there is none. PROFILE = the career profile at `CAREER_PROFILE` (default `~/.kings-ai/career/`); BRIEFS = `<profile>/briefings/` (create it).

## 1. E-mail → pipeline

Invoke the `kings-career:inbox-triage` skill for the application mailbox (account and reading tool in the profile index), window SINCE → now. No mail tool in the profile → skip this step and say so in the brief. Update the pipeline statuses it calls for: rejections, confirmations, processes that moved, invitations and tests with deadlines. Before listing an action from an e-mail (a form, a test, a reply), read that application's record: when it already shows the action as done, it is not listed again. A recruiter message that needs an answer is NOT answered: list it with who, what they asked, and the thread's date.

## 2. Gather what is in play

- **Calendar** (when a read-only calendar tool is available): today's events and the next 3 days; mark the job-process ones (interviews, screenings, tests).
- **Processes:** every application whose status is `in-process` (the Applications table, the processes database with a Notion pipeline, or the Processes folder files in a markdown one): the next step and any deadline recorded. A record in `rejected`, `closed` or `discarded` is not open, whatever an earlier brief said — query on every run, never carry a process over.
- **Follow-ups:** applications `sent` or `confirmed` for 7+ days with no news; a follow-up the record already shows in the last 3 days means "waiting for their reply", never something for the user to do again.
- **Outreach queue:** the Queue table's open rows (invitations waiting for the user's go, accounts to create, tests to take).
- **Latest sweep:** the newest report in the sweep reports folder, when the index names one: how many new roles, and anything left for the user's decision.

## 3. Write the brief

Write it in the user's language (the profile's default), short and scannable, to `BRIEFS/<YYYY-MM-DD>.md` (a second run the same day → `<YYYY-MM-DD>-2.md`, saying only what is new since the first and whatever is still open according to this run's reading). Sections, in this order, omitting an empty one:

1. **Today** — events and deadlines of the day, with time; the single most important thing first.
2. **E-mails that need an action** — one line each: who, what, since when.
3. **Changed in the pipeline** — the status updates made from the e-mail (company → new status).
4. **In progress** — the open processes, one line each with the next step.
5. **Waiting for a reply** — 7+ days with no news; suggest a follow-up only when it makes sense.
6. **Queue** — what waits for the user's go.
7. **Sweep** — one line about the latest sweep.

At the top, one bold line, the **headline**, exactly `**<n> items need you**` (`1 item needs you`; none → `**Nothing needs you today**`), where n counts the items that need the user today. Before counting an item, check what can be checked (the thread, the record): only what truly needs the user's hand or decision counts. No long paragraphs, no recap of things already done.

## 4. Finish

Print the headline and the path of the brief; a scheduler that notifies the user reads the headline line. Finish inside the turn.
