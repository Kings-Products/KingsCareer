---
name: source-discovery
description: Discovers new job sources through the recruiters in the user's LinkedIn network — reads every company each recruiter has worked at, saves all those companies, removes the ones already seen or already sources, reads each new company's website, then hands them to source-check, which finds the careers listing and records the cheapest way to read it (public API first). Use when the user says "find new sources", "discover new companies", "look at the companies my recruiters worked at", "descobrir novas fontes", "pega mais recrutadores", "next batch of recruiters". ALWAYS use it to continue, retry or resume a batch of recruiters, also when a reader stopped at a LinkedIn warning ("keep going with the other recruiters", "retry the batch").
---

# Source discovery

A recruiter's experience list is a map of companies that hire people like the user. This skill turns the
user's recruiter connections into **new sources**, in stages that each finish before the next
starts, so nothing is opened twice:

```
recruiters (connections) ─► every employer ─► dedupe (profiles, log, sources page)
                         ─► website of each new company ─► source-check (listing → API first)
```

| Stage | Who | Cost |
|---|---|---|
| Find recruiters, read their experience, read company pages | `linkedin-reader` (Sonnet, read-only browser, own tab) | One page load per recruiter or company |
| Dedupe and keep the log | `scripts/discovery_log.py` — never by hand | None |
| Careers listing and access method | `source-check` → `source-validator` in batches | `curl` only |

Reading profiles is how LinkedIn counts a visit, and automated reading can get the account
restricted, so this skill reads them only when the profile's rules say so: `rules.md` → Discovery →
*Read LinkedIn profiles to discover sources* must be `yes`. `no` → stop and say it is off. Empty or
missing → ask the user once, say the risk in one sentence, and write the answer there; never start a
batch before it is `yes`.

## 0. LinkedIn pause

`python3 -I <plugin>/lib/linkedin_pause.py status` first (rule: `linkedin-outreach` §0). `paused` → stop and
say so; a reader that reports a LinkedIn warning later in the run → this skill writes the pause.

## 1. Load

**Requirements first:** `python3 -I <plugin>/lib/requirements.py source-discovery`. Exit 1 → with the user present, ask for what is
missing, write the answer where it says and go on; unattended → stop and put the list in the report. Never fill a
gap with a guess or a default. A `no` on reading profiles is an answer, not a gap: say it is off and stop. An item under "could not check" → look for it in the profile yourself; not there → it
is missing. The script cannot run (denied, no `python3`, an exit 2 other than a missing profile) → check the same
items by reading the profile, and go on.

From `CAREER_PROFILE` (the named path; unmapped → `~/.kings-ai/career/README.md` when it exists,
said in one line; else ask): the index (Sources page, Sources command when there is one, **Discovery
log**), `rules.md` (the exclusion list: companies whose people the user never contacts and that are
never recorded). This skill needs `python3` (3.9+) for its log script; without it, stop and say so — the
dedupe is never done by hand.

`PACE` = the seconds between pages of `rules.md` → Discovery → *Pace of LinkedIn reading* (empty → 45): every
`linkedin-reader` call gets it, in the three modes, and only one reader runs at a time.

`LOG` = the Discovery log folder; `run stats` shows what earlier rounds left:

```bash
python3 -I scripts/discovery_log.py stats "$LOG"
```

`never checked` counts the companies saved in the log that got no verdict yet (a stopped run, a website never read,
a browser pass never done). `discovery_log.py unchecked "$LOG" [--out leads.json]` lists them, oldest first, with the
count per stage; hand those leads to `source-check` (§6) when the user asks, or say the number in the report.

## 2. Recruiters

**Default: the user's own connections.** One `linkedin-reader` call, `MODE: search`, with people
searches filtered to first-degree connections:

```
https://www.linkedin.com/search/results/people/?keywords=<terms>&network=%5B%22F%22%5D&origin=FACETED_SEARCH&page=<n>
```

Terms: `recruiter`, `talent acquisition`, `sourcer` and the interface language's word for recruiter, then
`<field> recruiter` for the field of the index's `Target roles` (`tech recruiter`, `healthcare recruiter`,
`finance recruiter`…) and, for a field that hires through HR or its own coordinators (schools, clinics), those
titles. Add the profile's location terms. Never assume a field. Up to ~10 pages per term while results keep coming.
A list the user already keeps (names or slugs of recruiter connections) can seed or replace the
search — ask for it when the profile points to one.

```bash
python3 -I scripts/discovery_log.py people "$LOG" search-*.json --out pending.json
```

`pending.json` holds everyone not read yet. A batch is **20 recruiters** (`rules.md` → Discovery →
*Recruiters per discovery batch* when it sets another number) unless the user says otherwise; prefer headlines about recruiting in the user's field and target regions, and vary the
employers (five people from the same company read the same companies).

**From an application.** `job-apply` §4c leaves the slugs of the recruiters of the batch's companies (found with
`linkedin-outreach/scripts/find-recruiters.md`) in the `recruiters` queue ([`lib/queues.md`](../../lib/queues.md)): files of
`<LOG>/handed/`. **Every run starts with** `python3 -I <plugin>/lib/queues.py open recruiters` (`--scheduled` inside a scheduled
run; exit 3 → another run is reading: stop). When it gives files, their people replace the search above and the batch size,
and the run starts at §3. After §4, delete the files whose people were read; `python3 -I <plugin>/lib/queues.py more recruiters` gives
the ones that arrived, read in this same run. Before the report, `python3 -I <plugin>/lib/queues.py close recruiters`:
`"closed": false` → read what it gives too. A LinkedIn warning leaves the files where they are: `stop recruiters`, and
the next run takes them. The same rule applies: `rules.md` → Discovery must be `yes`.

## 3. Experience — every employer

Groups of up to ~13 slugs, one `linkedin-reader` per group, `MODE: experience`, **one reader at a time**, with
`PACE`. Each reader
records **every** employer of the recruiter (not only the current one), with role, dates and
whether the role was recruiting. Opens nothing but the experience pages.

Before the batch, open an **anchor tab** (`tabs_context_mcp` with `createIfEmpty`) and keep it until
the last reader returns: Chrome removes an empty tab group, and with it the readers' tabs. Follow the
readers by their completion notices; when one stays silent for long, check on it rather than wait. A reader that reports a
LinkedIn warning → stop every reader and open no LinkedIn page again that day (the web route in §5
still runs).

## 4. Dedupe

```bash
python3 -I scripts/discovery_log.py roles "$LOG" exp-*.json --sources <sources page> \
  --exclude "<excluded companies, comma-separated>" --out companies-new.json
```

It keeps **every** employer, also the ones where the person worked in another field, drops schools,
freelance and the person's own business, merges the same company found through several profiles, drops what the log
already has and what the sources page names, and saves **every** company link in the log. An employer
with no LinkedIn page has no link to save: it is only counted (`no_page`). Report the counts it prints.

## 5. Websites

Groups of ~25 links from `companies-new.json`, one `linkedin-reader` per group, `MODE: company`,
**one reader at a time**, with the same `PACE` and the same anchor-tab rule: nine company readers in
parallel got HTTP 429 from LinkedIn after two pages each (13/11/2026). Then:

```bash
python3 -I scripts/discovery_log.py sites "$LOG" comp-*.json --sources <sources page> --out leads.json
```

**When LinkedIn stops the stage** (a 429 or any warning): don't read company pages again that day.
The companies left can still go on without LinkedIn — hand them to `source-check` as leads with only
the name and the company link (`website: null`): the validator finds the official site on the web,
confirming the homepage names the company, and goes on from rung 0. Search engines also throttle
bursts, so expect `no-site` for small companies whose domain can't be guessed.

A company whose domain is already on the sources page becomes `known`. `leads.json` is the list of
new companies with their website.

## 6. Careers and access → source-check

**Handed over by a scheduled run** (`job-apply` §4c), with a **Source queue** in the index and **Check new
sources after a sweep** `on`: don't validate here. Write one queue file per company of `leads.json`
(`source-check` §3b, `"queued": "<YYYY-MM-DD> by source-discovery"`, with its website and company link), say how
many went to the queue and finish. The queue run validates and records them with the sweep's employers, and
runs `discovery_log.py verdicts` for them when the index names a **Discovery log** (`source-check` §3c); until
then the log keeps them at `site`, which counts as not checked.

Otherwise:

Hand `leads.json` to `source-check` as company leads (batches of ~20 per validator, `curl` only).
It finds each company's listing, climbs the access ladder — **the public API first**, then a feed
or embedded data, plain HTML, the browser last — and records the new sources the way the profile
records them (its sources command, or the sources page by hand). Then:

```bash
python3 -I scripts/discovery_log.py verdicts "$LOG" <validator output files>
```

Any company with a readable listing is worth a source, even with no opening for the user's target today: people
change what they look for. `source-check` decides which ones start on.

## Output

```
Recruiters read: <n> (<n> waiting for the next batch)
Companies: <n> links saved · <n> duplicates across profiles · <n> already in the log · <n> already sources · <n> new
Websites: <n> read · <n> without a website
Sources: <n> created (<n> API · <n> page · <n> browser) · <n> no listing · <n> of another field · <n> down
Never checked: <n> companies of the log (<n> per stage)
```

Then the openings matching the profile's target that the validators saw (not recorded — that's
`job-sweep` and `opportunity-log`), the leads that need a browser, and one status table: done,
waiting for the user, not started.

## What this skill never does

- Click Connect, Follow or Message, send an invitation, type on LinkedIn — reading only
- Retry around a LinkedIn warning, a login wall, a CAPTCHA or a paywall — after a warning LinkedIn is closed
  until the next day: no smaller batch, slower pace or pause of a few hours, not even when the user needs the batch today
- Open a company page the log or the sources page already covers
- Record a role, or a source whose method nobody ran
