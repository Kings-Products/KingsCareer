---
name: job-sweep
description: 'Sweeps the candidate''s job sources — aggregators, curated lists, talent platforms, company boards, ATS-domain searches — for open roles that match the profile, drops what is closed or already in the pipeline, and reports the new ones. Use when the user says "run the job search", "sweep the job sites", "any new roles this week", "faz a busca de vagas", or when the profile''s sweep frequency says a run is due. Never applies: the user picks and each pick goes to job-intake — or, when the profile keeps an Application queue, the roles that fit are queued for job-apply. Also resumes a scheduled sweep that stopped midway on the usage limit or credits: "resume the sweep", "continue the sweep", "the sweep stopped", "retoma a varredura", "continua a varredura de onde parou".'
---

# Job sweep

The **sources** and the **search terms** are the profile's; this skill holds the order and the
[catalog](sources-catalog.md): the LinkedIn source, which the plugin ships, and how to read a board by platform. Every other source is the user's own, some with a ready script in [aggregators/](aggregators/README.md). Nothing here is specific to a
profession: the terms come from the profile.

## 1. Load

**Requirements first:** `python3 -I <plugin>/lib/requirements.py job-sweep`. Exit 1 → with the user present, ask for what is
missing, write the answer where it says and go on; unattended → stop and put the list in the report. Never fill a
gap with a guess or a default. An item under "could not check" → look for it in the profile yourself; not there → it
is missing. The script cannot run (denied, no `python3`, an exit 2 other than a missing profile) → check the same
items by reading the profile, and go on.

From `CAREER_PROFILE` (the named path; unmapped → `~/.kings-ai/career/README.md` when it exists,
said in one line; else ask): the index (target roles, the pipeline format, **Scripted sources** and
**Known-link command** when set), `rules.md` (Targeting, Red flags, Outreach exclusions) and the
**sources page** the index names (`Sources`; usually `sources.md`). No sources page → offer to create
one (with the LinkedIn sources, or empty) and stop. A profile with a **Sources pull** refreshes the page before reading it
(unless this run already did): the mirror on disk may predate the last run.

From the sources page take:

- **Search terms** — the words a source's search URL is filled with (`{query}`), and the
  location terms (`{location}`). When `rules.md` has **Check-the-description terms**, those words are
  searched too, or their titles are never read: put them **after** the main terms, in the runner's `--terms` and in
  the sweepers' `TERMS`. A large board is searched by one term only (the first, or **Terms for large boards**), so
  there they are found only when named for it.
- **Target rule** — which titles count as the target role and which to drop even when they
  mention it: the sources page's target rule, the one `rules.md` → Targeting holds (a "what to
  record" or role-focus rule) or the index's target roles. When asking for it, ask also what to drop (another
  specialty, management…) and write the answer on the sources page. Never sweep with a rule of the plugin's own.
- **Frequency** and each source's **last run** — or an **activation** column (on / off per source):
  when the page has one, it replaces both (see step 2).
- A row that points to a **catalog method that no longer exists** (a profile made with 1.3.0 lists catalog sources,
  such as Himalayas, under "Catalog sources in use"; the catalog now holds only LinkedIn and how to read a board):
  it is neither swept by guess nor dropped. It goes to [`source-check`](../source-check/SKILL.md) to get a method of
  its own, as a row of the user's own sources, and the report says which rows were handed over.
- The sources **on**, the ones **off**, and the user's own (company boards, recruiters' lists, any site
  added with `source-check`).

## 1b. Open the report — before any reading

The user can follow a run from its first minute, through the plugin's run report
([`lib/report`](../../lib/report/README.md): the commands, and the profile that has a report command of its own):
`start job-sweep` when `KINGS_JOB_REF` is unset (keep the ref it prints), `stage <n>` as each phase starts,
`watch <run>` in the background once the run folder exists, and, only when this run did the `start`,
`finish job-sweep` at the end.

Phases: 1 index of the pipeline · 2 source sweep (§2b, §3) · 3 browser re-read · 4 duplicates · 5 verification ·
6 enrichment · 7 recording · 8 triage and report. Before `finish`, leave `<state>/<ref>.json` (`report.py file` prints the path) with `summary`, `file` (the sweep
report of §5) and `opportunities`. **The counts come from files, so write each the moment its item
ends:**

| Phase | Files in `<run>` |
|---|---|
| 2 | `groups/<name>.md` as a sweeper starts and `groups/<name>.done` as it is in; the runner's `scripts/run-progress.json` |
| 3 | `groups/reroute-<n>.md` and `groups/reroute-<n>.done` |
| 5 | `verify/list<n>.txt` per verifier and its `verify/list<n>.done` |
| 6, 7 | each card in `cards/*.json`: `verdict`, `apply` (the briefer), `created` (the create script; with a markdown pipeline, the session, once the card's row is written or, for a `same-origin` card, the existing row updated) |

## 2. Pick what is due

**With an activation column** (a source is on or off): every source that is **on** runs, on every
run; frequency and last run gate nothing, and an off source is skipped without a mention. This is
what a scheduled run wants: the page decides what is swept, and a daily run that finds nothing
"due" because a person already swept by hand is not a sweep.

**Without one**, a source is due when `today − last run ≥ its frequency` (the source's own, else
the page's).

Either way the user can override: "all sources", "only the aggregators", "only <name>". Say in one
line what will run and what is skipped.

**LinkedIn pause.** Before the LinkedIn sources, run `python3 -I <plugin>/lib/linkedin_pause.py status`
(rule: [`linkedin-outreach`](../linkedin-outreach/SKILL.md) §0). `paused` → no LinkedIn source runs today, by
script or agent; list them in the report as *LinkedIn paused* and sweep the rest. A sweeper that reports a LinkedIn
warning stops its LinkedIn sources, and this skill writes the pause.

**The window (SINCE).** A new run asks for it, with the date of the previous run (8 days ago when there is
none, unless the run's own instructions say otherwise). Make the run folder first (§5; a scratch folder when the
profile has no reports folder): `python3 -I scripts/target_rule.py since <run> <date>`, with
`linkedin` after it in a LinkedIn-only scheduled sweep. What it prints is SINCE for every step. It is the date
given, except after a change of the targeting or of the search terms: then it goes back the profile's Freshness, so
open roles of the new search are found, and **every source is due** in this run. The sources read with the user's
LinkedIn login keep the date given even then: a wide window there is hundreds of pages opened with their account. A resumed run keeps its
`since.txt` and doesn't ask again.

## 2a. Links the user left

When the index names an **Extra links file**, read it before the sweep: every line above a `# done` line is a
posting the user wants in this run. Screen each with a `job-screener` (it follows a LinkedIn post to the real
posting) and write its card (a file name no card in `cards/` has) with `"source": "user"`, so dedupe, verification, enrichment and recording treat
it like any other card; a link already in the pipeline is a duplicate. Afterwards move the line under `# done`
with the run's date and the record it became (the page or the row). No such file, or nothing above `# done` → skip.

## 2b. Scripted sources first — no agent

**Only when the index has a Scripted sources setting** (the runner, the scripts folder and the
contract — the plugin's [`scripts/sources_run.py`](scripts/sources_run.py) and
[`script-contract.md`](script-contract.md), or the profile's own with the same output). Without it,
or when the run's own instructions already ran the scripts, skip this step: every due source goes to
the sweepers in step 3.

Before any agent, run every due source that has a script, in one command and in parallel:

```bash
python3 -I <runner> run --scripts <scripts folder> --out <run>/scripts --terms "<search terms>" \
  --since <SINCE> --known <the markdown pipeline file, when the pipeline is markdown> \
  --health <script health file> --repair <repair queue folder>
```

`--health` and `--repair` when the index names them (**Script health**, **Repair queue**);
`--no-playwright` when its **Playwright** setting is `off`; `--board-terms "<terms>"` when the sources page fills
**Terms for large boards**. The runner executes an own script only when
the user approved its exact content (the contract's Approval section); the approvals file is
`script-approvals.json` beside the scripts folder unless the index names another (`--approvals`).

No model, but a big list takes minutes. **Add `--detach`**: the run goes on by itself, so no time limit of the
shell can cut it, and the other steps go on meanwhile. Follow it with `python3 -I
scripts/sources_run.py wait --out <run>/scripts`, in the background:

| `wait` exits | Meaning | Do |
|---|---|---|
| 0 | Finished | Go on with the results |
| 4 | Still working | Call `wait` again; there is no limit on how many times |
| 3 | Stopped before the end, or no source finished for 15 min or for the longest time one being read may take (it names them) | `STOPPED`: the same `run` command goes on from the sources already read. `STALLED`: stop it with the `kill` it prints, then the same command |
| 2 | It ended before reading anything (no active script, an unreadable approvals file) | Read what it printed and fix that; running it again gives the same answer |

While it runs, `run-progress.json` beside the results holds the sources read so far and the total (`{"read", "total"}`), for a report that shows it live, and `fronts` splits them into the groups the report names (each
big Workday cluster, the small ones, the other sources) with the minutes each took. Name them in the report: the
slowest front is the time of the whole step. Its `script-results.json` holds, per source, the board's
total and the jobs that match the terms and the window — links already in the pipeline file are
counted as known and left out. Optionally `python3 -I scripts/mode_level.py <run>/scripts/script-results.json`
fills the mode and the level each title or location states, and `python3 -I scripts/target_rule.py filter
<run>/scripts/script-results.json` drops the titles that are not the profile's target (`rules.md` → Targeting →
script settings; with none set it drops nothing). Run that filter whenever **Check-the-description terms** is set:
it marks those jobs `check_description: true`, and their cards keep the mark and get `"aggregator": true` when the
source isn't a company board (§4, step 7). With a markdown pipeline the profile's **Known-link command** is
`scripts/known_links.py`, which answers `KNOWN` / `NEW` per link from `pipeline.md`. Then:

- Those jobs are **cards** for step 4 (company = the source's name for a company board, the posting's
  own company for an aggregator; title, link, location, date, mode and level when set). The sources
  that ran by script are **not** given to a sweeper.
- A source marked `not_tried` (Workday was refusing everything) goes to the last agent group, one board at a time;
  still refused, the report names it as not read today.
- A source marked `error` (its script failed twice) or `suspect` (far fewer openings than usual) is
  swept this run by an agent through its method, like any other source, so nothing is missed. An `error`
  with `partial` already read part of the source: its read jobs are cards like any other, and the agent
  gets `RESUME: <partial.resume>` — it continues from there and never reads the earlier part again. **Scripts
  are never written or changed during a sweep**: the runner already left it in the repair queue.
- A failed or `suspect` source marked `plugin_script` reads through a script the plugin ships: it is swept by an
  agent like the others, is not in the repair queue, and the report says that the plugin needs an update if it
  goes on failing.
- A source marked `capped` reached the ceiling of the site's own API (a script of the plugin says so): its jobs are
  cards, **no agent reads it for that**, and the report names it. A job with no `date` and a `posted` day is dated by
  `posted`.
- A source marked `pending-approval` has a new or changed script the user has not approved: the runner did
  **not** run it. It is not broken, so nothing goes to the repair queue; it goes to a sweeper this run, exactly
  like a source without a script, and the report lists it under *Scripts awaiting approval*. Never approve
  one here: only the user does, after `show`.
- A source marked `incomplete` answered but could not list the whole board (a very large Workday tenant,
  a failed page): its listed jobs are cards, and the source also goes to a sweeper, which searches it by
  the terms (a Workday board only by the first one, or by **Terms for large boards**). One that carries `resume`
  (a script of the plugin) was read up to there: the sweeper gets its `incomplete` text, `RESUME: <resume>` and
  `MISSING: <missing>`, and reads **only the missing part, from there on, never from page 1** (a missing term the resume point no longer
  holds is read whole).
- A source marked `paused` is the exception to all of the above: the LinkedIn reader was refused (or the pause
  file holds today's date). It is not broken and not `suspect` (its total of 0 means nothing), so it goes to no
  repair queue and no health file, **and no agent reads it today**, not even for the rest of a run cut short:
  the jobs it read before the refusal are cards, and the report lists the source as *LinkedIn paused*.
- A source marked `unconfirmed` read 0 openings and nobody has checked that on the site: the runner names them
  (`scripts/empty.tsv`) and queues a few per run for `source-check`. No agent reads them in the sweep.
- A source marked `skipped` has a Playwright script and this machine has no Playwright: it goes to the
  browser sweepers, as a source without a script. It is not a problem and isn't reported as one.

## 3. Sweep — in parallel

Group the due sources (minus the ones step 2b read) and call `source-sweeper` once per group, **in
parallel**:

| Access | Group by | Group size | Model |
|---|---|---|---|
| Public API or feed | The source's **category** (its ATS or feed: every board of one ATS differs only in its slug) — a big category split into chunks, small ones packed together | up to ~30 | `haiku` (the Agent tool's model override): fetch, filter the title, check the date, write the card |
| Page | Similar pages together | 4–6 | the agent's own |
| Browser | — | 4–6 | the agent's own |

API groups also get `ATS_LIST` (this skill's `scripts/ats_list.py`), which reads the common ATS
boards the same way and returns their jobs normalized; the sweeper follows its "API sources"
procedure. One source per company keeps the sources page flexible (other terms, other people); the category,
not the row, does the batching — so more sources don't mean more agents. **Browser agents that only read run in parallel**, each in its own tab (tested 25/10/2026). Before the batch, open an anchor tab (`tabs_context_mcp` with `createIfEmpty`) and keep it open until the last agent returns: the tab group belongs to the session and Chrome removes it as soon as it is empty, so without the anchor the first agent to close its tab dissolves the group under the others. Agents that click or type (`form-filler`, Easy Apply) work on the window's active tab and run one at a time. Then call each with:

```
SOURCES:   <the rows of this group, with URL templates already filled>
TERMS:     <search terms>
BOARD_TERMS: <the sources page's "Terms for large boards", when filled>
TARGET:    <target roles + the sources page's target rule + Targeting rules summarized: seniority, specialties to skip, eligibility, Freshness in days; the Target and Check-the-description terms when the latter are set>
KNOWN:     <the index's Known-link command (answers KNOWN/NEW per link), when the profile has one>
SINCE:     <the window of step 2>
REJECTED:  <run>/rejected/<group>.tsv
```

Sources that need the user's logged-in browser (talent platforms, paid lists) go in a group of
their own, so a login problem doesn't stall the rest.

**A logged-in source whose notes say it runs alone** (a long scrolled feed, a big logged-in search)
gets **its own group and its own agent**, in parallel with the other browser agents, each in its own
tab — two such sources of one site (a job search and a feed) are two agents, never one, running **at the same time**
in the same logged-in profile. They don't depend on the scripts: start them while the runner (step 2b) is still
reading, so a site's script and its browser agents read side by side. Before the
browser batch, the anchor tab goes in **the browser profile logged in to the site**:
`list_connected_browsers`, `select_browser` on the one where the site's signed-in page opens signed in
(the source's notes may name it), and only then `tabs_context_mcp`. Pass no assumption about the login
to the agents ("it was logged out earlier"): each checks for itself, and a login page on one browser
is a reason to try the next, not to fall back silently.

**A sweeper is in when its cards are.** A sweeper that returns while its work is still running ("the
crawl is still going, I'll continue when it ends") has not handed anything back: send it a message
to wait for its command and finish, and wait for that second hand-back. Never end the turn waiting on
a sweeper that already returned — in a scheduled run nothing wakes the session again, and the run
ends with its cards unread.

**Waiting on background work — write it into every sweeper prompt.** An agent that starts work in the
background (a script over many links, a crawl) waits on **a file that work writes when it ends** — a
`.done` it touches last, or the final line of its log — checking every 60–90 seconds, with a timeout sized
to the work (a few minutes past what it should take), never one fixed long sleep. Never wait by process name
(`pgrep -f <script>`, `ps | grep`): the waiting loop's own command line holds the script's name, so it
matches itself and waits until its timeout, long after the work ended.

**A blocked action never stops the sweep.** When a tool call is refused, or the permission check can't be
done (an unattended run has no one to approve it), the sweeper and the session don't retry it in a loop, ask
or stop: the source or step is reported as `blocked` with the tool and how many calls were refused, and the run
goes on with what can still be read. Report, triage and queue are written with whatever was read.

**No posting the scripts listed is only a line in a file.** When every sweeper is in, and after
`scripts/notion/carry_held.py <run>` (any pipeline), run [`scripts/notion/no_text.py`](scripts/notion/no_text.py) `<run>` (`--paused <sites the profile
paused>`, and `--no-playwright` when the **Playwright** setting is `off`) for the links of `scripts/no-text.tsv` (the
postings the scripts got no text for) and for the unread cards carried over: it cards the ones it can read by cheap
ways, files as `closed` those whose page takes no more applications and the employer no longer lists, and cards the rest
with an empty `description` and `unread: "<why>"`. Run it again after `origin.py`
(`pipeline-order.md`, step 4d): an unread card whose original posting was found is read there.

Then the sources a sweeper **without** the browser couldn't read (a JS-only page, empty HTML, a 403 or a check), and
every card with `unread` whose `origin` is not `paused` (`UNREAD`, their files), go to one more browser sweeper **in the
same run**, so today's roles aren't lost; `source-check` then finds a cheaper access for the next run. A card still
unread after it goes to no verifier or briefer: it is **held**, never recorded, and `carry_held.py` brings it to the
next run.

## 4. Merge and dedupe

1. Merge the cards; the same role reached through two sources is one role (keep both sources).
   Copies of one role per country or city (same text, each with its own job id) are also one
   role, with every country and link kept.
   **A role with an open record is not new.** The same role as a record of an earlier day:
   - one of its records is open, and not every one of that record's links answers closed → the card joins the oldest
     such record, which gains its links and countries. No new record, never queued;
   - every record is closed or expired, or open only on paper (none of its links is open: it is set to closed)
     → a new record naming all of them, reported as **reopened**;
   - any of its records, open or closed, has an application that was sent (not one queued, to decide or
     blocked) → **already applied**, never queued.

   The create script applies it to a Notion pipeline. In a markdown one: an open row → the new link goes into
   that row's Note, no new row; only closed rows → a new row whose Note says `reopened` and names them; an
   Applications row of the role → already applied.
   **Same origin, same job.** The origin is the page where a person really applies: the employer's hiring system or
   its own site, never the aggregator that pointed there. A card is compared by its origin, so a job seen through
   three aggregators is one record. An origin already recorded is never recorded twice: the record gains the new
   link and, when it was closed and the posting answers open again, it is reopened. Two origins with their own ids
   on one day are two jobs, even with the same text (copies per country still share one record), unless the role
   has an earlier record: then the second joins the record the first one made.
   **No way to apply, no record.** A posting whose origin nobody could reach (a CAPTCHA, a dead Apply button, a paid
   plan) is listed in the report with the reason. A free account or a login at the origin is not a block: the job is
   recorded as any other, and the user signs in when applying.
2. Check every card against the pipeline — Notion opportunities when the pipeline format is
   `notion`; the markdown **Opportunities** and Applications tables otherwise — and against the
   Outreach table. Match by the
   **posting's own id** (the job id inside the link, tracking stripped) or by role + country + city,
   **never by the company name alone**: aggregators and recruiters republish the same role under
   another company name. Prefer a script over a search for this, one lookup per card. Already there →
   "already in the pipeline", not new.
   **Check again whenever a card's link changes**: when a later step swaps an aggregator's link for the
   employer's own posting (or any other link), the new link is matched again before the card is recorded —
   the original posting is often the one already in the pipeline.
3. **A card is recorded only when it is complete**: a company (an aggregator's card takes the posting's own
   company, never the aggregator's or a blank) and a title in the pipeline's form (`<Company> → <Role>`, the
   role as the posting writes it — never a URL slug). Whoever reads the posting (the `sweep-verifier` agent, an enrichment
   agent) fills them; a card still without a company is held back with the reason in the run's log, never
   recorded.
4. Apply `rules.md` once more: a card the sweeper marked "for the user" stays that way; anything
   on the exclusion list goes.
5. **A card that may duplicate a role is decided by its text.** The candidates a script points at (never a card already `verdict: "skip"`) go to
   the [`sweep-verifier`](../../agents/sweep-verifier.md) agent, which reads the texts (never only the
   titles) and returns `duplicate`, `merge` or `new`, and names the employer on each card it keeps. With a
   Notion pipeline, `create_opportunities.py <run> --join` then joins the roles with an open record, so they get no
   briefing.

6. **The origin first by script, then by agent.** [`scripts/origin.py`](scripts/origin.py) follows each card's link to
   the end and, when a board hides it, looks for the same title on the company's own public board; `--paused` names the
   sites it must not open. After the verifiers name the employers, `origin.py run <run> --retry` looks once more at the
   cards it left open; a link it swaps is matched again (point 2) by the briefer's known-link command and, in a
   Notion pipeline, by the create script. What it still could not settle, and the briefing of every new card, goes to the
   [`posting-briefer`](../../agents/posting-briefer.md) agent, which reads the posting at its origin
   (`CHECK` = `scripts/target_rule.py` for a card with `check_description`).

   **Every card with `verdict: "new"` is briefed in the run that verified it**, whatever its level, country or however
   many there are: the session never picks a subset. In two passes:
   - **lists without a browser**: one file per list, `<run>/brief/list<n>.txt`, about 14 card paths, one per line;
     one agent per list (`CARDS`, `DONE` = `<run>/brief/list<n>.done`, `BROWSER: no`), up to 10 at once;
   - **then one card per call** with the browser (`CARD_FILE`, `BROWSER: yes`) only for the cards left with
     `apply: "needs-browser"`.

   When something stops the run (the usage limit, a refusal), what was not briefed stays as a **held** card (the create
   script holds a new card with no `apply` or no `description`; `carry_held.py` brings it back) for the next run, and the report says how many and why (§5).

7. **A title that only the description can decide.** With **Check-the-description terms** in `rules.md` (`mobile`,
   say, or `nurse`), a title with one of them, no target, other-stack or excluded term and no
   excluded title word, is not dropped: its card gets `check_description: true`. The text settles it before the card is recorded,
   after the dedupe and the rejected check:
   - a target term that is a real requirement → a normal card;
   - no target term, in a full text read where one applies (or on the LinkedIn job page) → `verdict: "skip"`,
     `not-target`, filed and moved to `cards-rejected/`;
   - a target term beside an excluded or other-stack one, an ambiguous term without its companion, a snippet, or a
     text that may not be the origin's → whoever reads the posting decides; a script alone leaves it to the user;
   - no text, the browser included → to the user.

   [`scripts/target_rule.py`](scripts/target_rule.py) does it: `script_cards.py` on what it reads,
   `check <run>` after `pipeline-order.md` step 7 (it reads postings: run it in the background and wait for it to
   end before the verifiers start), the `posting-briefer` agent on its
   card, and `check <run> --final` for every card still marked, before recording. After each `check`, in a
   Notion pipeline, `scripts/notion/fold_cards.py <run> --after-check` joins the copies one role has per city. **A card still marked is never
   recorded.** A card with `to_decide` is reported under *For you to decide* with that doubt, and queued `To decide`.
   A title with a check word that `script_cards.py` could not read is in `scripts/no-text.tsv`, marked in its last
   column: `no_text.py` marks its card, and one nobody reads stays unread and held, not judged. A card
   with `verdict: "skip"` never goes to a verifier.

**The order of a scripted sweep** — which script or agent runs when, what each leaves on disk, and how a
stopped run resumes — is in [`pipeline-order.md`](pipeline-order.md), for a Notion pipeline and for a
markdown one.

**Notion pipeline scripts.** With a `notion` pipeline, the index, the dedupe and the page creation can run
with no model: [`scripts/notion/`](scripts/notion/card-format.md) holds them (the card format, `vagas_index.py`,
`sweep_candidates.py`, `carry_held.py`, `fold_cards.py`, `refine_cards.py`, `script_cards.py`, `no_text.py`, `mode_level.py`,
`create_opportunities.py`) and the Notion client they share, plus `sources.py` for sources kept in a Notion
database (pull to the markdown page, push, run the scripts). Three ways to use them:

- **The plugin's Notion template:** put the databases' ids in the profile's `notion.json` and run
  `scripts/notion/notion_check.py` (read-only; it lists what does not match). Nothing else to configure.
- **Your own Notion:** the same, plus `notion.json` → `names` with the names of your properties and options
  (only the differences; `notion_schema.py` prints the keys). `profile-template/notion.md` explains both.
- **No Notion:** the markdown pipeline covers the sweep (`pipeline.md`, `sources.md`); skip these scripts, except
  `carry_held.py` and `no_text.py`, which every pipeline runs.

What titles count (target terms, other specialties, country aliases) is read from the profile's `rules.md` →
Targeting. Each part is optional on its own: sources in markdown with opportunities in Notion works, and the
other way round.

## 5. Report

```
Sources read: <read>/<active>   (active sources whose last run is this run's date)
New and relevant: <n>
  <company> — <role> | <location / eligibility> | <pay> | <posted> | <source> | <link>
For you to decide: <n>      (one line each, with the doubt: mixed specialties, eligibility, seniority)
Reopened: <n>               (same line as a new one; its records had closed)
Already in the pipeline: <n> (names only; the cards joined to an open record too)
Already applied: <n>        (company — role | the application's date and status)
Discarded: <n> by reason   (US-only, other country, junior, specialty, closed)
Dropped by their description: <n> (no target term; the sum of script_cards.py, every `check` and the briefers' `not-target`; only with Check-the-description terms)
Not read back: <name> — say "sweep only <name> since <SINCE>" (only when the search changed)
Given up: <company> — <role> — <why> | <link>   (what `rejected.py collect` and `carry_held.py` printed as GIVEN UP)
Left for the next run: <n> (<why>)   (cards held unread, and new cards not briefed: `held.tsv`, `not-recorded.tsv`; markdown: cards with no row)
Sources: <name> — ok | nothing new | down (<why>) | needs login | blocked (<tool>, <n> calls)
Scripts to repair: <name> — <error or suspect, with the numbers> (read by an agent today)
Scripts awaiting approval: <name> — new | changed (read by an agent today; the user reviews it with `pending` / `show` / `approve`)
Empty boards not confirmed: <n> — <the names the runner printed>
Recovered on the second try: <name> — <the first try's error> (the runner prints it as RECOVERED; a source that recovers often is worth a look)
Companies worth watching: <name> — <why> (hire the target remotely, no open role today)
```

Then update each swept source's **last run** on the sources page (through the sources command when
the profile has one; that write takes minutes with thousands of sources, and the plugin's
`sources.py push <file> --progress <file>` keeps `{"done", "total"}` there: run it in the background and
take the count to the report from that file, unless the report reads it by itself; wait for it to end before closing
the report: exit 1 lists the rows that failed, and the same file run again sends only those), and note sources whose access changed (a URL that moved, an API that started
failing) right there — the next run depends on it. A source a sweeper couldn't read (empty without
a browser, blocked, moved) goes to `source-check`, which finds the cheapest way to read it and
records it before the next run. A script to repair goes to `source-check` → **Repair the scripts**
(§4c): after the sweep when the profile's **Repair the source scripts after a sweep** is `on` or it is scheduled
otherwise, else offer it in the report. The report's first line comes from the page once the last runs are written (after the pull, when the
profile has one): `python3 -I scripts/sources_read.py <run date> <sources page>`, with `--active-col` and
`--last-run-col` when the page names those columns in another language. A profile with a **Sweep reports folder** gets the report written
there too, `<folder>/<date>.md`; the run folder (`<folder>/run-<date>/`, cards and script results)
is the unit a stopped run resumes from.

**Remember what was rejected.** `python3 -I scripts/rejected.py collect <run>`, once the pages are created, files
every posting the run read and dropped in the profile's `rejected.md`, with the reason, so no later run reads it
again ([`pipeline-order.md`](pipeline-order.md), "Rejected postings"). Never in Notion, whatever the pipeline.

**Remember what was found.** In a markdown pipeline, every card reported as new or for the user is
recorded in the **Opportunities** table (never a card still `check_description: true`, unread or not briefed) (`pipeline-keeper`, `EVENT: opportunity`, status `open`,
`skipped: <why>` for the discarded ones worth remembering) before the hand-off — that is the sweep's
memory, and the next run's dedupe. In a `notion` pipeline the record is the opportunity page
(`opportunity-log`, opportunity-only), as the profile's rules say what to record.

**A look-back that missed a source.** When SINCE went back because the search changed and a source was not read
(down, blocked, needs login), the report says so: `Not read back: <name> — say "sweep only <name> since <SINCE>"`.
The run still counts as swept, so no later run goes back that far by itself; that request reads it with the wide
window.

**Close the window.** After the report, `python3 -I scripts/target_rule.py swept <run>` (`swept <run> linkedin` in a
LinkedIn-only scheduled sweep), only at the end of a run that went through every source due (one that failed or was
blocked counts): not after a partial run ("only <name>"), one the user stopped, or one where a LinkedIn pause kept
sources out. Without it the next run looks back again.

## 6. Hand off

A role with an application (a card with `applied`, or a markdown Applications row) is never queued: open
that application only to say its date and status. In doubt whether an application is of the same role → *For you
to decide* with the reason, never `Queued` nor a run file.

The user picks. Each pick goes to `job-intake` (or straight to `ats-apply` /
`application-email` when the card already has the channel). Roles to keep only as a record go to
`opportunity-log` as opportunity-only (`notion`) or stay as their Opportunities row (markdown).

When the profile keeps an **Application queue**, the roles that fit go there instead, and
`job-apply` takes them in a run of its own — the sweep never applies, and it starts no other job: what runs
after it is the scheduler's, by the profile's **What runs after a sweep** settings
([`schedules/README.md`](../../schedules/README.md)). The index names the queue as
one of two kinds:

| The index names | The sweep |
|---|---|
| An **Application queue command** (`add`, `list`, `count`, `set`; for Notion, [`job-apply/scripts/apply_queue.py`](../job-apply/scripts/apply_queue.py)) | `<command> add '<json>'` per role: status `Queued` for a role that fits, `To decide` for one the user has to decide. The JSON has the role fields below plus `status` |
| An **Application queue** folder | Writes one file per run, `<queue>/<run>.json`, with the roles that fit |

With a command, the roles are not batched into a run file; each is its own record. In a `notion`
pipeline that record is a queued application record, linked to its opportunity (`page`, `url`),
created ahead of sending. The role fields — in the file, each entry of `roles`; with the command,
the JSON of one `add`:

```json
{"sweep": "<run id>", "roles": [
  {"title": "<Company → Role>", "link": "<posting / ATS link>", "channel": "form | email | easy-apply | dm",
   "page": "<opportunity page id>", "url": "<opportunity page URL>"}
]}
```

With the command, one role per call, plus its status:

```json
{"title": "<Company → Role>", "link": "<posting / ATS link>", "channel": "form | email | easy-apply | dm",
 "page": "<opportunity page id>", "url": "<opportunity page URL>", "status": "Queued | To decide"}
```

`channel` is the route `job-intake` §5 would take. `page` and `url` point to the role's opportunity
page, recorded before the role is queued — **only with a `notion` pipeline**; in a markdown one they
are left out and the role's record is its Opportunities row, found by `link`.

## 7. Employers become source leads

The last step, after the report and the hand-off, and only when the profile's index has a **Source
queue** and **Check new sources after a sweep** is `on`:

```bash
python3 -I <plugin>/skills/source-check/scripts/company_leads.py <run>/cards \
  --queue <Source queue> --sources <sources page> \
  --discovery <Discovery log> --exclude "<excluded companies, comma-separated>"
```

`--discovery` when the index names a **Discovery log**; `--exclude` with the companies `rules.md` keeps out of
everything (the ones never recorded). Each employer of the run's cards that is new gets one lead file in the
queue ([`source-check`](../source-check/SKILL.md) §3b); the script decides which, never by hand. Add the line it
prints to the report. It validates nothing: the queue run does, later. A failure is said in the report and
never fails the sweep.

## Resume a stopped sweep

A scheduled sweep that hit the plan's usage limit is **paused**, not lost: its run folder and its
report stay as they were. When the user asks to resume it, don't sweep in this session and don't
start a new run — that would read every source again and open a second report. Run the profile's
**Sweep resume command** (in the index): it continues the same run in the background, from the
phase it stopped in. Say what it printed, and that the report updates as it goes. No such command
in the profile → say so; resuming needs a scheduler that keeps the run.

## What this skill never does

- Apply, message, create an account or log in
- Report a role without checking it is still open
- Count a role as new without the pipeline check
- Start a new sweep to make up for a paused one
- Keep a source's quirks in its own memory — they go to the sources page
