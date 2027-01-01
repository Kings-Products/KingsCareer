# Sweep pipeline order

The order of a scripted sweep, in one place. [`SKILL.md`](SKILL.md) says what each step is for; this
page says what runs, in which order, what it leaves on disk, and how a stopped run resumes.

**Agents find and judge; scripts dedupe and write.** Every step runs on every run, with the agent it
names, however few cards there are: a step skipped because the run is small is a step nobody can improve.

## The run folder

`<sweep reports folder>/run-<YYYY-MM-DD>/` (the index's **Sweep reports folder**; none → a scratch
folder). A resumed run keeps its first day's name.

```
since.txt          the window (`target_rule.py since`), written right after the folder is created
search.json        the search the run started with (`target_rule.py since`)
scripts/           script-results.json from the runner (run-progress.json while it runs), no-text.tsv, no-text-done.tsv
groups/            one <group>.md per sweeper, its <group>.sources.json result and its <group>.done
cards/             one JSON per posting (format: scripts/notion/card-format.md)
rejected/          one <group>.tsv per sweeper: the postings it opened and dropped, with the reason
cards-rejected/    cards the verifier skipped, after they were filed in the profile's rejected.md
verify/            one list per verifier, with its .done
brief/             one list per briefer that works without a browser, with its .done
known-by-link.tsv  cards dropped because the link is already a page
held.tsv           cards the create script held back, with the reason
not-recorded.tsv   postings nobody can apply to, with the reason (for the report)
```

## The order

| # | Step | Who | Needs | Leaves |
|---|---|---|---|---|
| 0 | Open the report (SKILL §1b) and write `since.txt` | the session | | the run report; `since.txt`, `search.json` |
| 1 | Index of the pipeline | `scripts/notion/vagas_index.py` | `notion` pipeline | `vagas-index.tsv` in the profile folder |
| 2 | Scripted sources | `scripts/sources_run.py run` (a Notion sources database: `scripts/notion/sources.py run`), then `scripts/notion/script_cards.py <run>` | the index's **Scripted sources** | `scripts/script-results.json`, cards, `known-by-link.tsv`, `scripts/no-text.tsv` |
| 3 | Sweep | `source-sweeper` agents, in parallel (groups and waves: SKILL §3) | | cards; per group `.sources.json`, then `.done` |
| 4 | Held roles | `scripts/notion/carry_held.py <run>` | any pipeline | cards the previous run held, failed to record or stopped before reading, back in `cards/`; `carried.done` |
| 4a | Postings with no text | `scripts/notion/no_text.py <run> --paused <sites the profile paused>` (`--no-playwright` when **Playwright** is `off`) | `scripts/no-text.tsv`, or unread cards carried over | a card per link: read, or with an empty `description` and `unread: "<why>"` (none for a closed one); `scripts/no-text-done.tsv` |
| 4b | Re-route | one more browser sweeper | | cards for the sources a sweeper without the browser could not read, and the text of the cards still `unread` (`UNREAD`) |
| 4c | Origin | `scripts/origin.py run <run> --cache <profile>/origin-cache.json --paused <sites the profile paused>` | | each card's `origin`; `link` = the page where one applies, `via` = the aggregator's link |
| 4d | Read what the origin found | `scripts/notion/no_text.py <run>`, with step 4a's options | unread cards whose link 4c replaced | their text, or still `unread` |
| 5 | Candidates | `scripts/notion/sweep_candidates.py <run>` | `notion` pipeline | each card's `candidates`; same-link cards deleted and listed in `known-by-link.tsv`, or kept as `same-origin` when the page has something to learn from them |
| 6 | Mode and level | `scripts/notion/mode_level.py <run>` | | `modelo`, `senioridade` when the text states them; the rest in `hint` (a word such as `staff` or `lead` is a level in some fields and part of the job's name in others) |
| 7 | Fold and refine | `scripts/notion/fold_cards.py <run>`, then `refine_cards.py <run>` | cards with `"aggregator": true` | folded copies, `cards-known/`, `cards-not-target/`, `cards-suspect/` |
| 7b | Titles decided by their description, first pass | `scripts/target_rule.py check <run>`, in the background, then `scripts/notion/fold_cards.py <run> --after-check`; both ended before step 8 starts (only with **Check-the-description terms**) | cards still `check_description: true` | the certain ones resolved: kept, or `verdict: "skip"` (`not-target`), filed and moved to `cards-rejected/`; `scripts/check-dropped-titles.tsv` |
| 8 | Verify by text | [`sweep-verifier`](../../agents/sweep-verifier.md) | every card that has `candidates` and isn't `verdict: "skip"` (an unread card has none) | `verdict`, `merge_into`, `reason`, `previous`, the employer named; `verify/<list>.done` |
| 8a | Origin, second pass | `scripts/origin.py run <run> --retry`, with step 4c's `--cache` and `--paused` | cards left to the agent whose title names the employer only since step 8 | `origin`, `link`, `via` as in 4c. The new link is matched against the pipeline again at step 9 (the briefer's known-link command) and at step 10 (the create script, by link) |
| 8b | Join the open roles | `scripts/notion/create_opportunities.py <run> --join` | `notion` pipeline | the cards whose role has an open page are joined to it (`same-origin`, `created`): no briefing for them |
| 9 | Origin and briefing | [`posting-briefer`](../../agents/posting-briefer.md): first lists of about 14 cards without a browser (`CARDS`, up to 10 agents), then one card per call with the browser for `apply: "needs-browser"` (up to 4 at a time, each in its own tab) | **every** `new` card of the run, never a subset; unread cards are left out | `apply`; `link` and `via` when it found the origin; the "enriched" fields. `verdict` = `same-origin` when that origin is already recorded |
| 9b | Titles decided by their description, last pass | `scripts/target_rule.py check <run> --final`, then `scripts/notion/fold_cards.py <run> --after-check` (only with **Check-the-description terms**) | cards still `check_description: true` | the mark resolved: kept, `verdict: "skip"` (`not-target`) or `to_decide`; the count for the report |
| 10 | Create | `scripts/notion/create_opportunities.py <run>` | `notion` pipeline | pages; links and reopened status on the `same-origin` ones; roles with an open page joined to it; `applied` on roles with an application; `created` in each card; `held.tsv` (a card still `check_description: true`, unread or not briefed included), `not-recorded.tsv` |
| 10b | File the rejected | `scripts/rejected.py collect <run>` | any pipeline | rows in the profile's `rejected.md`; `cards-rejected/` |
| 11 | Report, record, hand off; `scripts/target_rule.py swept <run>` when every source due was read | the session | | SKILL §5 and §6; `search-state.json` in the profile folder |
| 12 | Source leads | `skills/source-check/scripts/company_leads.py <run>/cards` | a **Source queue** and **Check new sources after a sweep** `on` | a lead per new employer in the queue (SKILL §7) |

Steps 5 to 10 are the **Notion** path: the scripts need the `notion` pipeline. With a **markdown**
pipeline the same order holds with what the format has:

| Step | Markdown pipeline |
|---|---|
| 1 | None: `pipeline.md` is read directly |
| 2 | The runner's `--known <pipeline file>` leaves out links already in the pipeline; `scripts/mode_level.py` and `scripts/target_rule.py filter` run on `script-results.json` (SKILL §2b). The session writes the matches as cards in the same shape, `check_description` included |
| 4, 4a, 4d | The same `carry_held.py` and `no_text.py` (it asks the pipeline file what is already recorded) |
| 5 | `scripts/known_links.py` per link; the session looks up each remaining card's company and role in the Opportunities and Applications tables and writes the matches in `candidates` |
| 6, 7 | `mode_level.py` and `fold_cards.py` are Notion scripts: the verifier and the analyst fill the mode and level, and merge copies |
| 7b | The same `target_rule.py check <run>`, ended before step 8 |
| 8 | Same agent, same rules, compared with the pipeline's rows |
| 8a | The same `origin.py run <run> --retry` |
| 8b | None: a role with an open row is handled at step 10 |
| 9 | Same agent, with `scripts/known_links.py` as its `KNOWN`; there is no page to write. A `same-origin` card updates its row's status when the job had closed |
| 9b | The same `target_rule.py check <run> --final` |
| 10 | `pipeline-keeper`, `EVENT: opportunity`, one row per card (SKILL §5), never for a card still `check_description: true`, unread or not briefed (the report counts those as left for the next run); a role with an open row gets the link in that row's Note instead (SKILL §4); the session then sets `created` on the card |
| 10b | The same `rejected.py collect <run>` |

## Duplicates

The script **points**, the verifier **decides**: the script's candidates are posting-id and
company+role matches; the verifier reads the texts. The rules (a posting's own id, never the company
name alone; same origin, same job; a role with an open record is not new; copies per country are one role) are SKILL §4 and the verifier's
agent file, once each.

## Rejected postings

A source lists the same old posting every day. What a run reads and drops goes to one markdown table,
`rejected.md` in the profile folder, with the reason ([`rejected.py`](scripts/rejected.py)):

| Reason | Next runs |
|---|---|
| `old`, `not-target`, `evergreen`, and `closed` for 30 days (it may open again) | Not read again: `script_cards.py` leaves it out and the known-link command answers `KNOWN … (rejected on …)` |
| `blocked`, `login`, `unreadable` | Read again when the source lists it again; given up after failing on 5 different days, and `collect` prints it for the report |

It runs after the pages are created, so a posting nobody can apply to is filed too (`gone` as `closed`, a blocked one
as `blocked`), with the aggregator links that led to it. One whose site is paused comes back with step 4.
`old` is older than the profile's Freshness, never older than the run's window. A page several jobs share (a careers
page, a board's list) is never filed.

It is markdown with every pipeline format, Notion included: it is the sweep's memory, not a list anyone works
through. Who wants it in a database copies it there; the scripts read the file. Deleting a row has its posting
judged again. A `not-target` row counts only for the targeting that dropped it (target, other-stack, excluded,
excluded title words, check-the-description and ambiguous terms; Role focus, specialties or stacks to skip,
industries to skip, work mode, countries that require a permit and seniority; the Target rule, the text of the
sources page's Search section and the Target roles): after a change its posting is read again, and going
back makes the row count again. The next run of each sweep also looks back the profile's Freshness (SKILL §2,
"The window"). A run whose targeting was edited after it started (`search.json`) files no `not-target` posting:
those are read again.

The first sweep after an update has nothing to compare with: the search it finds is taken as the one of the old
rows. Changed the search while updating? Delete the `not-target` rows of `rejected.md` and ask for a sweep of the
last days you want back (the Freshness, say).

## Checkpoints and resume

Each step writes its mark before the next starts, so a run that stops (the plan's usage limit, a closed
session) goes on from the files and never starts over:

| Mark | Means |
|---|---|
| `since.txt` | The window; a resumed run reads it instead of computing a new one |
| `groups/<group>.done` | That sweeper's cards and `.sources.json` are complete: never read that group again |
| `scripts/script-results.json` | The scripted sources ran: run a source again only when its log shows it did not finish |
| `verify/<list>.done` | That verifier finished: run only the lists without it |
| `carried.done` | The held roles of the earlier runs are in: `carry_held.py` does nothing more in this run |
| `scripts/no-text-done.tsv` | One line per job and link `no_text.py` ended, or `carry_held.py` gave up: never read again in this run |
| `scripts/linkedin-refused` | LinkedIn refused a step of this run: no script asks it again |
| `brief/<list>.done` | That briefer finished its list: run only the lists without it |
| `origin` in a card | The script settled it, or left it to the agent (`status: "agent"`) |
| `apply` in a card | The briefer finished that card |
| `created` in a card | The page exists: the create script skips it, so a second run never duplicates |

A resumed run:

0. Starts `watch` again (it ended when the run was paused).
1. Reads `since.txt` (and leaves `search.json` as it is); every date it writes (report, triage, last run) is the **run's** date, not today's.
2. Finds the earliest step whose marks are missing and goes on from there, keeping what is on disk:
   steps 0 to 2, 4, 4a, 4c, 4d and 5 to 7 are cheap and safe to run again; 3 launches sweepers only for groups with no
   `.done`; 7b runs again; 8 verifiers only for lists with no `.done`; 9 briefers only for `new` cards without
   `apply` or left at `needs-browser`; 8a, 8b, 9b, 10 and 10b run again.
3. Builds the sources' last-run update from **every** `groups/*.sources.json` of both parts: a source
   whose group left no such file was not read and gets no date.

The profile's **Sweep resume command** does this for a scheduled run (SKILL, "Resume a stopped sweep").
A sweeper that must wait for background work waits on a file that work writes when it ends, never on a
process name (SKILL §3).
