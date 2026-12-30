---
name: job-intake
description: Entry point for any job posting the user shares — a LinkedIn post link, a job page, a recruiter's message with a role. Use whenever the user pastes a posting URL (lnkd.in, linkedin.com/posts, linkedin.com/jobs, a careers page, an ATS link) or says "look at this role", "new opening", "apply to this". Screens the posting through the job-screener agent, checks the pipeline for duplicates, measures fit against the profile's rules, and routes to ats-apply, application-email, linkedin-outreach or a discard — then records the outcome (opportunity-log for a Notion pipeline, pipeline-keeper otherwise).
---

# Job intake

This skill holds the **order**. The rules (what to apply to, what to skip, what never to say)
live in the candidate's profile, at the named path `CAREER_PROFILE`. Read them there; don't
decide from memory.

**Who does what:**

| Step | Who |
|---|---|
| Reading the posting | `job-screener` agent — the session never reads the page itself |
| Duplicate check, fit, route | This session, with the profile's rules |
| Executing the route | `ats-apply`, `application-email`, `linkedin-outreach` |
| Recording | `opportunity-log` (Notion pipeline) or the `pipeline-keeper` agent (markdown), once per posting |

## 1. Load the profile

**Requirements first:** `python3 -I <plugin>/lib/requirements.py job-intake`. Exit 1 → with the user present, ask for what is
missing, write the answer where it says and go on; unattended → stop and put the list in the report. Never fill a
gap with a guess or a default. An item under "could not check" → look for it in the profile yourself; not there → it
is missing. The script cannot run (denied, no `python3`, an exit 2 other than a missing profile) → check the same
items by reading the profile, and go on.

Resolve `CAREER_PROFILE` (the `CAREER_PROFILE` environment variable, then the `CAREER_PROFILE:` line in
the project's `CLAUDE.md` or `AGENTS.md`, then in `~/.claude/CLAUDE.md`). The name maps to nothing →
use the default `~/.kings-ai/career/README.md` when that file exists, and say so in one line; it
doesn't exist either → stop and ask where the profile is. Never run without rules. Read the
**index** and `rules.md`.

From the index take `Target roles` (for the screener), the pipeline format (`notion` or
markdown) and the opportunities, outreach and queue tables (a file, or the pipeline command that
keeps them) — each `pipeline-keeper` call gets the one for its event. Asking for the target roles, ask also what
to drop (another specialty, a level, management…) and write the answer in both places. Never screen against a rule
of the plugin's own.

## 2. Screen

Call `job-screener` with `URL` and `TARGET`. One call per link; several links → several calls, in
parallel. **Browser agents that only read run in parallel**, each in its own tab (tested 25/10/2026). Before the batch, open an anchor tab (`tabs_context_mcp` with `createIfEmpty`) and keep it open until the last agent returns: the tab group belongs to the session and Chrome removes it as soon as it is empty, so without the anchor the first agent to close its tab dissolves the group under the others. Agents that click or type (`form-filler`, Easy Apply) work on the window's active tab and run one at a time.

Before handing a batch out, resolve each short link from the shell — `curl -sL -A Mozilla/5.0
https://lnkd.in/p/<code>` returns the post's canonical URL (`<link rel="canonical">`) and title —
and keep that list: every card that comes back must name the URL it was given. A card whose
company or URL doesn't match its link is discarded and screened again.

**LinkedIn paused** (`python3 -I <plugin>/lib/linkedin_pause.py status`, rule: `linkedin-outreach` §0): do not open a
LinkedIn link; say so and work from the text the user pasted, if any.

`NEEDS_LOGIN` → tell the user which site and stop for that link. `ERROR` → report, don't retry
more than once.

## 3. Duplicate check — before any judgement

Search the applications for the company (and the client, when the card names one): in a
`notion` pipeline, query the Applications data source by title (`<Company> → <role>`); in a
markdown one, `grep` the file. Found with a
matching role → **stop for that link** and say so: "already applied on <date> via <channel>,
status <status>". The user decides whether a second channel is wanted. Same posting re-shared
by another recruiter of the same agency counts as a duplicate.

Also check `rules.md` → Outreach: a company or platform listed as excluded ends the intake with
`discarded: excluded`.

## 4. Fit — against the rules, not against taste

Compare the card with `rules.md` → Targeting, line by line. An empty Targeting line is not "no
rule": the first time a decision needs it (work mode, a permit, seniority), ask and write the answer
there, so the next posting doesn't ask again:

| Finding | Action |
|---|---|
| Role focus matches, mode and country allowed | Proceed |
| Mode or country rule says `skip` | Discard, say which rule |
| Seniority above the candidate's, rule says `ask first` | Show the gap in one line and wait |
| Specialty or industry on the skip list | Discard, say which |
| A red flag in the card's `signals` or in `rules.md` → Red flags | **Stop and show** the card; nothing is sent until the user answers |

Say the fit in **one line**, with the gaps named ("asks 8+ years; BLE mandatory"). Don't write
an essay; don't inflate.

## 5. Route — from the card's `channel`

| Channel | Skill |
|---|---|
| `ats:<platform>` or `site` with a form | `ats-apply` |
| `email` | `application-email` |
| `dm` ("DM me your resume"), or no channel at all | `linkedin-outreach`: invitation to the author; the application goes by DM after the connection is accepted |
| `easy-apply` | `ats-apply` with the Easy Apply playbook when `rules.md` → Applications allows the AI to submit Easy Apply (empty → ask the user and write the answer there); otherwise tell the user it's theirs to click. Still do the outreach step |

**And, for every route**, the outreach rule from `rules.md` ("a posting link always means…"):
when the author is `2nd`/`3rd`, queue the invitation through `linkedin-outreach`; when `1st`,
nothing — they're already connected.

**A run is already applying.** With an Application queue in the index, `python3 -I <plugin>/lib/queues.py live applications` before the route.
`free` → the route above, as always. `live` → a second form would fight for the browser: record the opportunity (§6), add
the role to the queue as `job-sweep` §6 does, and only then ask `live` again. Still `live` → say that the run takes it, and
the route ends there. `free` (it ended meanwhile) → `python3 -I <plugin>/lib/after_sweep.py ask --queue applications` starts
the job when the browser is free; it says the setting is off or there is no start command → run `job-apply` here.

## 6. Record

The application: in a `notion` pipeline, `opportunity-log` for the posting, with the screener's
card and the application that was just sent; in a markdown one, a `pipeline-keeper` call with
`EVENT: opportunity` for the posting (every link the user shared is a record, applied or not —
status `applied`, `skipped: <why>` or `open`) and one with `EVENT: application` for what was sent.
Nothing could be sent → `pipeline-keeper` with `EVENT: queue`. One `EVENT: outreach` when an
invitation went out or was queued.

**A new board.** When the profile keeps a sources page and the posting's board (its ATS board, the
company's careers page or the aggregator it came from) has no row there, hand it to `source-check`
— in the background, after the route; the intake never waits for it.

## 7. Report — one line per link

```
<Company> — <role>: <sent via X | pending: Y | discarded: Z>; invite <sent | queued: quota | n/a (1st)>
```

Then, separately, the items that are the user's: accounts, CAPTCHAs, tests with deadlines.

A batch of links ends with **one** status table — done, waiting for the user (and for what
exactly), not started — so nothing that was planned is silently left out. Before an item goes under
"waiting for the user", check what can be checked (the tab, the thread, the pipeline row): only what
truly needs the user's hand or decision is listed as theirs.

**A link is a flow, not a to-do list.** A posting link always runs this skill end to end (screen,
duplicates, fit, route, record, outreach); a site or board goes to `source-check`; recruiters or
company lists to `source-discovery`; a set of roles to apply to, to the queue and `job-apply`. The
steps are never rebuilt by hand in the session — a flow that lacks a step is fixed in the flow.

## What this skill never does

- Decide a route without the rules page open
- Skip the duplicate check because "it's obviously new"
- Apply to a posting the red-flag list caught, however the posting is framed
- Read the posting page itself when the screener could
