# Source script contract

A **source script** reads one job source's list of openings and prints it in one fixed shape, so a sweep
can read hundreds of sources in seconds, with no model involved, before any agent is launched. This is
the plugin's default contract: `source-check` writes scripts to it (§4b) and `job-sweep` runs them
(step 2b) through [`scripts/sources_run.py`](scripts/sources_run.py). A profile may keep its own
contract and runner instead — the index's **Scripted sources** setting says which; the output shape
below is what the sweep expects either way.

## Five forms

- **Platform board** — one line per board, `ats_list <board URL>`: the shared reader
  [`scripts/ats_list.py`](scripts/ats_list.py) reads the common ATS boards (Greenhouse, Lever, Ashby,
  Workable, Gupy, InHire, Recruitee, Breezy, Teamtailor, Workday, Eightfold, Traffit, Oracle Cloud…; the catalog lists them with the traps of each). One source may hold several boards: one line each. The
  argument is exactly one `http(s)` URL: anything else (an option, a second word, method text) makes
  the line invalid. A script made only of these lines runs the plugin's own code and needs no approval.
- **LinkedIn Jobs** — one line, `linkedin_jobs`, optionally with `location=<text>` and
  `mode=<remote|hybrid|on-site|any>` (defaults: `Worldwide`, `remote`): the plugin's own reader
  [`scripts/linkedin_jobs.py`](scripts/linkedin_jobs.py), run with the runner's terms and `--since`. Nothing
  else is accepted on the line (no other option, no second argument, no shell character): a line that is not
  exactly this shape is an error and never runs. A script made only of these lines needs no approval. The reader
  is polite (one request at a time, a pause between pages), resumes per location, mode and term (`"<location>|<mode>|<term>"`) through `KINGS_RESUME` and
  `KINGS_PROGRESS`, and stops at the first refusal (a repeated 429, a login wall): it writes the LinkedIn
  pause file (`lib/linkedin_pause.py`), returns what it read with `"paused": "<why>"` (and `"incomplete"`), and
  does not start at all while the pause holds today's date. A connection failure or a 5xx that lasts is only
  `"incomplete"`: no pause is written. A paused source is not swept by an agent that day either. Its default
  time limit is 600 s, not 180: a broad term can reach 100 pages.
- **Aggregator of the plugin** — one line, `aggregator <slug>`: a job site the plugin ships a script for
  ([`aggregators/`](aggregators/README.md), one `<slug>.py` each), run with the runner's terms, `KINGS_SINCE` and
  progress file, under that script's own time limit. Only a slug with a file in that folder is accepted, followed
  only by the options that script declares in its `# option <name>: <values>` lines (`aggregator eures country=DE,PT`;
  the script reads them from `KINGS_<NAME>`, set from the line alone); anything else on the line is an error and
  nothing runs. It is the plugin's code: no approval, and a plugin update reaches
  the source by itself. Its health is followed like an own script's (blank count and probe included), except that
  it **never enters the repair queue**: the user's repair can't rewrite a file of the plugin. A failed or suspect
  one is marked `plugin_script` in the results, is read by an agent that run, and needs a newer plugin when it
  goes on failing. Only these scripts may print `"capped": "<why>"`: the site's API gives no more than that (a
  ceiling such as 500 jobs a search), so an agent reading the same API would get nothing else. The jobs are kept and
  the report says it. A limit of the script's own (its requests, its time, its page count) is `"incomplete"`. What they share (retries, a deadline, progress and resume, the stop rule) is in
  [`aggregators/_common.py`](aggregators/_common.py): a name starting with `_` is never a source.
- **Own script** — a Python 3 program (3.9+), **standard library only** (`json`, `re`, `html`,
  `urllib`, `subprocess` for `curl` when a site needs the system trust store), run as
  `python3 -I script.py` with no arguments, in a scratch folder. It prints ONE JSON object to stdout:

```json
{"total": 42, "jobs": [{"title": "...", "link": "https://...", "company": "Example Ltd", "location": "...", "remote": true, "date": "2026-12-01"}]}
```

  `company` is optional: the employer's own name. A source that lists many employers returns it whenever its answer
  has it (without it the card has no employer until the posting is read). Never the source's own name, and
  left out when the site hides the employer. A single company's board needs none.

- **Playwright script** — the same program, importing `playwright.sync_api` and driving its own
  headless Chromium. **Only when no call of the page replays** outside a browser: a plain script is
  faster and breaks less. Never the user's own browser, never logged in, images and fonts blocked.
  Read the list the way the page does: load the page once, then `fetch` its list call from inside it
  (`page.evaluate`) or take the response the page itself received, rather than parsing cards; when the
  list is cards, paginate by URL and stop on a page with no new link. A grid that stops short of the
  total (a PeopleSoft grid holds 50 rows) is returned with `"incomplete"`, not as the whole board.

## Templates for two shapes `ats_list` cannot read

An own script runs as `python3 -I`, so it cannot import a helper: these are **templates to copy** and fill
(a `CONFIG` block and one `convert` function), then `check` like any own script.

| Shape | Template |
|---|---|
| A board of thousands, newest first, that rate-limits a long run of pages: read back to `KINGS_SINCE` | [`script-templates/newest_first_since.py`](script-templates/newest_first_since.py) |
| One account of a recruiting platform that posts for many client employers: the whole board with each employer read from the description, or only one client's postings | [`script-templates/shared_board_by_client.py`](script-templates/shared_board_by_client.py) |

**A Workday board never gets an own script** when `ats_list` reads it: an own one that lists the whole board, or
waits several seconds a page, holds up every other Workday board. It needs no template: `ats_list <board URL>`
searches it by **one word, the first of the run's terms** (`--board-terms` names others, when a second one is worth
its calls), one call a page every 15 s, and prints `total: null` (nobody counted the board). The
runner has a few readers for all the Workday boards, spreading each cluster (wd1, wd5…) over the whole run. A
`/wday/cxs/<tenant>/<site>/jobs` URL names a tenant that differs from the host's.

## Approval — own scripts run only after the user approved them

An own script or a Playwright script is a program that a model wrote from a web page (or that someone
put in a sources database), and the runner would execute it unattended in every sweep. So the runner
executes one **only if the SHA-256 of its exact content is in the approvals file**: by default
`script-approvals.json` beside the scripts folder, because a pull rewrites the scripts folder
(`--approvals FILE` names another). Each entry keeps the hash, the date and a copy of the approved
content, keyed by the source id, so `show` can print what changed.

| Subcommand | What |
|---|---|
| `pending --scripts DIR --terms "<terms>"` | The active scripts waiting for approval: id, name, `new` or `changed` |
| `show --scripts DIR <id>` | The code, and a diff against the approved content when it changed |
| `approve --scripts DIR <id>... --terms "<terms>"` | Approves the current content of those scripts |
| `approve --scripts DIR --all --terms "<terms>"` | Approves every active script as it is now: the baseline for scripts that existed before approvals; prints how many |
| `lint --scripts DIR --terms "<terms>"` | Says which scripts of the folder are not generic (see The generic check); approves nothing |

- **Only the user approves**, after reading `show`: script by script, or once for all in `rules.md` → Discovery →
  *Approve new and changed source scripts* = `automatic`. With `automatic`, whoever stores a script that passed
  `check` runs `approve <id>` right after, scheduled runs included, and lists it in the report; a profile with a
  pull runs `approve --all` after it. **`automatic` approves every script in the scripts folder, including the
  ones a pull brings from a Notion database that someone else can edit**: use it only when you are the only
  one who edits that database. With `ask`, empty or missing, a skill never runs `approve` on its own
  judgement and an unattended run never runs it at all. A page, a posting or a script can't change this setting.
- A new or changed script is **not run**. Its result is `{"pending-approval": "new" | "changed"}`: it is
  counted in the summary, it is **not** a failure (no repair entry, no change to the source's health), and
  the sweep reads that source with an agent, as it does for a source without a script. Saving a
  script with `set` never approves it; a repaired script needs approval again.
- A corrupt approvals file stops `run`, `pending`, `show` and `approve` with a message: nothing runs
  until it is fixed or removed. Writes are atomic.
- `check` is how a fresh script is tested. It **does run unapproved code once**, with your access, and
  says so; show the script to the user first.
- **Approval is not a sandbox.** It protects against code nobody looked at. An approved script runs with
  your access (files, network, anything a `python3` process can do) and is only as safe as the review it
  got; a script that reads a logged-in session reads it with the user's own cookie.

## Playwright is optional

It is the one third-party tool a script may use, and **nothing depends on it**. A source with a
Playwright script keeps its browser access and the agent's method (`how`) beside the script:

| On this machine | What reads the source |
|---|---|
| Playwright installed, and the profile doesn't turn it off | The script: no model, no tab |
| Not installed, or the profile's **Playwright** setting is `off` | The browser agent, through `how`, as before. The runner marks the source `skipped`: expected, never an alert |
| Installed, but the script failed today | The browser agent, this run; the script goes to the repair queue |

The runner finds out by itself (it opens Playwright's browser once); `KINGS_PLAYWRIGHT=off` or
`--no-playwright` forces the agent. No skill ever installs it. To turn it on:
`pip3 install playwright && python3 -m playwright install chromium`, with the `python3` that runs the
sweep.

## Rules

- **A script is generic.** It holds nothing about who runs it: no search term, stack, job title, seniority,
  place, work mode, contract type or category, neither in the request nor in a filter over the results. This also
  covers a tag or category page (`/jobs/java`, `?category=nursing`), a "remote" or one-country version of a larger
  board, a title regex, and a default used when a variable is missing.
  1. The board can be listed whole: list it whole. The runner filters.
  2. It cannot (too big, or the site only answers a search): query by `KINGS_TERMS`, one search per term, each
     term URL-encoded, and print `"total": null`.
  3. `KINGS_TERMS` is empty: list the whole board, or print `{"error": "this board needs search terms"}`. Never
     fall back to a list of your own.
  4. The date window comes from `KINGS_SINCE`, never a fixed number of days. The one exception is a newest-first
     script (below), which may keep a default window for a run that sets none.
  5. A detail page opened only for some jobs is chosen by `KINGS_TERMS`, and `jobs` still has every job.
  6. Too big to read whole but listed newest first: read back to `KINGS_SINCE` and stop at the first older
     posting ([`script-templates/newest_first_since.py`](script-templates/newest_first_since.py)). No terms are
     needed, `jobs` has everything since that date, and `total` is the board's own count or `null`, as below.
- **A fixed filter is allowed only when it says what the board is**, not what someone wants: the company or brand
  inside a shared portal, the country of a national site, the site's own locale. Declare a place in a comment at
  the top, naming its key: `# scope: country=IN, the site is the Indian entity's` (one key per comment line). Any
  other such filter the check flags takes `# generic-ok: <why>` (see The generic check).
- **The source URL is the unfiltered listing.** No `?q=`, no category, no location.
- `total` is every open job on the board. A script that searched prints the board's own whole count when the site
  shows it, else `null` (a `null` is never compared with an earlier count). Never the number of results found. `jobs` lists **every** open job (a searched board: every job its searches returned; newest first: every job since `KINGS_SINCE`) — the runner filters the
  search terms and the date itself, the same way for every source. (The runner hands the terms to the
  `ats_list` reader too, so a board too big to list, like a large Workday tenant, is searched by the first term;
  its own filter afterwards is unchanged.) A script that knows it did not reach the whole
  list may add `"incomplete": "<why>"` to its JSON; the plugin's LinkedIn reader adds `"paused": "<why>"` when LinkedIn refused it. `location`, `remote` and `date`
  may be `null`; a job the source shows only days after it was posted, older than `KINGS_SINCE` by that delay alone,
  goes with `date` `null` and its real day in `posted`, so the window keeps it and the card still has the day; `date` is ISO (`YYYY-MM-DD`). `link` is the posting's own page (the ATS link when the
  source is an aggregator and the data carries it).
- **Paginate to the end** (a newest-first script: to `KINGS_SINCE`) — a page parameter, an offset, a "load more" endpoint, a sitemap; stop when
  a page comes back empty or the total is reached; cap at 100 pages (a board that needs more says so
  in the script's top comment). The first page alone is not a list.
- Send a browser User-Agent; time out each request at 25 s; retry a 429 or a 5xx twice with a short
  wait.
- **A board that is gone is not an empty board**: a 404, a "not found" page or an answer without the list is an
  error (`{"error": "404"}`), never `"total": 0`. Zero is only for a page that shows it has no openings.
- On failure print `{"error": "<why>"}` and exit 1 — never a partial list presented as complete.
- **A script that reads many pages saves its progress**, so a failure loses nothing. The runner sets
  these environment variables:

  | Variable | What |
  |---|---|
  | `KINGS_PROGRESS` | A file to append one JSON line to after each unit of work (a page, a search term): `{"jobs": [<the jobs of that unit>], "resume": <where to go on from: any JSON, e.g. {"term": "Swift", "page": 4}>}` |
  | `KINGS_RESUME` | Set on the second try of a script that failed partway: the last `resume` it saved. Start there; the runner already holds the jobs read before |
  | `KINGS_TERMS` | The search terms of the run, comma-separated (the same value as `--terms`). The **only** place a script takes terms from. A board that can't be listed whole **must** be searched by them; any other script ignores them. May be empty. The script prints every job it read, and the runner still filters by the terms. A script that lists the whole board uses them only to choose which detail pages to open (rule 5) |
  | `KINGS_BOARD_TERMS` | Only with `--board-terms`: what `ats_list` searches a Workday board by, instead of the first term |
  | `KINGS_SINCE` | The sweep's date window (`YYYY-MM-DD`), when it has one. A source that can sort by date stops at the first older posting; one that can't still reads everything (the runner filters the dates). A board of thousands that lists newest first is read this way, never to the end (rule 6): [`script-templates/newest_first_since.py`](script-templates/newest_first_since.py) |

  A script of the plugin that leaves searches unread also prints `"resume"` (where they stopped), `"missing"` (their
  terms, refused ones included). A script whose site allows several passes in a row (EURES) also prints `"more": true`
  when only its own requests or time ran out and the site refused nothing: the runner runs it again from `resume`, at
  most 3 more times and 1,200 s in all, keeping every job once and every `capped`. No other script, and no own script,
  is run again for this. `resume` reaches the sweeper only when every incomplete line of the source has one.

  When the second try fails too, the result keeps `partial` (`read` jobs and `resume`): the read jobs
  become cards, and the agent that sweeps the source this run is told to **continue from `resume`**,
  never to read it again from the start. A script without progress fails as a whole, as before.
- Pages of one search are fetched **side by side** (4–6 requests) when the total is known from the
  first page and the host does not limit per IP; one site at a time per script. Workday, Workable and
  most firewalled hosts count calls per IP, so parallel calls only reach the 429 sooner: those are read
  **serially, with a gap between calls and long waits (30–90 s) on a 429 or a non-JSON answer**, and
  the script fails (never a partial list as complete) when the waits run out. `ats_list` does this for
  Workday.
- **Anonymous tokens are fine; the user's login is not written anywhere.** An anonymous session
  cookie, a CSRF token or a public key the site's own page hands every visitor (an anon/publishable
  key, a guest token, a public `X-Api-Key` in its JS bundle) is fetched fresh **on every run** — read
  from the page or the bundle and sent, never hardcoded, so a rotated key keeps working. When a list
  only opens logged in, the script may reuse the user's own session cookie **read at run time from
  the OS keychain** (through a command the profile names), never written in the script or the sources
  store: a script is shared text, and a cookie in it is a working login for anyone who reads it. Such a
  cookie expires: print `{"error": "session expired"}` when the site answers with its login page.
  Never type a password. What counts as a real barrier (a CAPTCHA, a login, a refusal of automation, a
  paywall) and what does not (`robots.txt` alone, a check the page passes by itself) is the access policy in
  the `source-validator` agent; a source behind a real one is recorded **off** and has no script.
- **`robots.txt`** follows the profile's "Respect robots.txt" rule (access policy). Whatever it says, a script
  stays as light as the agent's read would be: few parallel requests, a pause on HTTP 429.
- **Time limit**: the run as a whole has none. One source that hangs must not hold it, so the runner stops a script after 180 s (600 s for `linkedin_jobs` lines; the shipped script's own limit for `aggregator` lines, and 1,200 s for all the passes of one that is gone on with; 1,200 s for a Workday `ats_list`, which hands back what it read as `incomplete` after 800 s). A source that needs
  longer (many terms, a slow API) says so in a `# timeout: <seconds>` line (at most 600, and it wins over the
  default) and saves its progress, so a cut run resumes where it stopped.
- No writes outside the scratch folder; no state between runs.

## The generic check

`check`, `set`, `approve` (`--all` too) and `pending` read the text of an own script
([`scripts/generic_check.py`](scripts/generic_check.py)) and print one line per finding:
`NOT GENERIC line N: <what>` (`NOT GENERIC source URL: <what>` for a filtered URL; `check` reads the URL given
with `--url`). Pass the profile's terms with `--terms` to each of them. **Today it only warns**: nothing is
refused and no exit code changes. **Later it will refuse**: `check` and `approve` will fail, `set` will not store
the script, `pending` will list it as `not generic` and `run` will say why it is still waiting (a script already
approved keeps running). `lint --scripts DIR --terms "<terms>"` reads the whole folder, with no network and
without running anything, and exits 1 when it finds any: fix your scripts with it before then. The readers'
lines (`ats_list`, `linkedin_jobs`, `aggregator`) are settings and are not checked.

It knows the terms given with `--terms` (not ordinary words such as `data` or `product`, outside a request key)
and a few common job words, so a pass is no proof: a numeric category id or a word outside them goes through. For a false alarm, say why in a comment on the flagged line or the line
above: `# generic-ok: the list holds every department` (on the script's first line it also covers the source URL).

## Checking and storing a script

Before a script is stored, run it and compare with the page:

```bash
python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py check <script file> --terms "<the profile's terms>" --url <source url> --type <board|aggregator|list|platform>
```

Valid JSON, a total within a few of what the page shows, one distinct link per posting, the last page
reached. `check` runs the script's code (see Approval above). It warns *did the script reach the last page?*
when fewer jobs are listed than `total`, which is expected of a searched or newest-first script that prints the
board's count. It also counts the jobs with a `company` and warns when a source with many employers (`--type`)
names none; `run` does the same in its summary. Then store it where the profile keeps scripts:

- **The plugin's store** (a scripts folder in the profile — the default for a markdown sources page):
  `sources_run.py set --scripts <folder> <source id> <file> --terms "<terms>" --name "<source>" --url <url> --type board|aggregator|list|platform --category <ATS or feed>`.
  The source's row on the sources page gets the id in its `Script` column.
- **The profile's own store** (a database, a page per source): the command the profile's **Sources
  command** or **Scripted sources** setting names; its pull writes the same folder shape
  (`index.json` + `<id>.txt`), which is all the runner reads.

A stored script is pending until the user approves it (`show`, then `approve <id> --terms "<terms>"`).

A source behind a real barrier has no script and is recorded accordingly.

## When a script stops reading

Sites change. The runner notices by itself and says so in `script-results.json`:

| Mark | Meaning | This run | Next |
|---|---|---|---|
| `error` | Failed twice: every failure runs once more after the rest, one source per site at a time (most are a board refusing the crowd), resuming where it stopped | An agent reads the source — from `partial.resume` when there is one, keeping the jobs already read | Repair queue |
| `error` with `not_tried` | Workday answered none of 8 boards in a row, so the rest were not read, and its failures were not tried again | The last agent group of the sweep, one board at a time: the block is on this IP. Still refused → the report names it as not read today | None: nobody saw the script fail |
| `suspect` | It answered, but with 0 openings or under 30% of its last good total (`--health` keeps it), or an own script listed no job without saying the board is empty and its probes (below) found none either: a changed answer looks exactly like an empty board | An agent reads the source | Repair queue |
| `skipped` | Playwright script, no Playwright here | The browser agent reads the source | Nothing to repair |
| `pending-approval` | The script is new or changed and the user has not approved it: it was **not run** | An agent reads the source, as with no script | Nothing to repair: the user reviews it (`pending`, `show`, `approve`) |
| `paused` | The LinkedIn reader was refused, or the LinkedIn pause file holds today's date. Never `suspect`, even with a total of 0 | Its jobs read before the refusal are kept as cards; **no agent reads the source today**, the report lists it as *LinkedIn paused* | Nothing: no repair entry, and the health total is not touched |
| `unconfirmed` | It answered 0 openings and nobody has checked that on the site yet; named in `empty.tsv` | Nothing: the board counts as read | After 3 days, the repair queue (kind `empty`, 5 new ones per run), to be confirmed once; the proof holds for 60 days |
| `incomplete` | It answered, but could not list the whole board (a Workday search past its 1,000-job cap, a page of a paged list that failed, or the script said so) | Its jobs are kept as cards; an agent reads the source too, to cover the rest. With `resume` (a script of the plugin), only the `missing` part, from there on, never from page 1 | Nothing to repair unless it keeps happening |
| `capped` | An `aggregator` script reached the ceiling of the site's API | Its jobs are kept as cards; **no agent reads it for this**, the report names it | Nothing to repair |

An `aggregator` line is the exception to the **Repair queue** in this table: its `error` or `suspect` is marked
`plugin_script` and never queued, and a plugin update is what fixes it.

**An own script that lists no job** while `total` is `null` or above 0 may be broken, or the search may match
nothing there for weeks. The runner counts it, once a day, and names the number in the summary. On the 3rd day in a
row (at once when the source is in the repair queue) it runs the script once more with broad terms
(`manager`, `nurse`, `sales`… and the run's own) and a `KINGS_SINCE` 30 days back, at most 20 such probes a run: queued repairs
first, then the longest unprobed, then the longest empty. The probe's jobs are never cards.

| Probe | Then |
|---|---|
| Listed a job (printed, or saved in `KINGS_PROGRESS`) | It works: the count starts again, a queued repair leaves, no new probe for 7 days |
| Failed, timed out, was refused or said `incomplete` | Nothing is concluded: the next run tries again |
| Ran well and listed none | A second one on another day makes it `suspect`; a queued repair stays |

`--accept` on such a source holds for 60 days. The plugin's readers (`ats_list`, `linkedin_jobs`) filter titles
themselves and report their own errors: they are never counted or probed.

With `--repair <folder>`, each `error`, `suspect` and due `unconfirmed` leaves `<folder>/<id>.json` (the problem, since
when, the last good total, the attempts). `source-check` → **Repair the scripts** works through that
folder after the sweep, and the file goes away as soon as the script reads well again — repaired or
because the site came back.
