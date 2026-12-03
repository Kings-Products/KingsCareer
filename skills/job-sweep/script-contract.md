# Source script contract

A **source script** reads one job source's list of openings and prints it in one fixed shape, so a sweep
can read hundreds of sources in seconds, with no model involved, before any agent is launched. This is
the plugin's default contract: `source-check` writes scripts to it (§4b) and `job-sweep` runs them
(step 0) through [`scripts/sources_run.py`](scripts/sources_run.py). A profile may keep its own
contract and runner instead — the index's **Scripted sources** setting says which; the output shape
below is what the sweep expects either way.

## Two forms

- **Platform board** — one line per board, `ats_list <board URL or method text>`: the shared reader
  [`scripts/ats_list.py`](scripts/ats_list.py) reads the common ATS boards (Greenhouse, Lever, Ashby,
  Workable, Gupy, InHire, Recruitee, Workday…). One source may hold several boards: one line each.
- **Own script** — a Python 3 program (3.9+), **standard library only** (`json`, `re`, `html`,
  `urllib`, `subprocess` for `curl` when a site needs the system trust store), run as
  `python3 -I script.py` with no arguments, in a scratch folder. It prints ONE JSON object to stdout:

```json
{"total": 42, "jobs": [{"title": "...", "link": "https://...", "location": "...", "remote": true, "date": "2026-12-01"}]}
```

## Rules

- `total` is every open job on the board; `jobs` lists **every** open job — the runner filters the
  search terms and the date itself, the same way for every source. `location`, `remote` and `date`
  may be `null`; `date` is ISO (`YYYY-MM-DD`). `link` is the posting's own page (the ATS link when the
  source is an aggregator and the data carries it).
- **Paginate to the end** — a page parameter, an offset, a "load more" endpoint, a sitemap; stop when
  a page comes back empty or the total is reached; cap at 100 pages (a board that needs more says so
  in the script's top comment). The first page alone is not a list.
- Send a browser User-Agent; time out each request at 25 s; retry a 429 or a 5xx twice with a short
  wait.
- On failure print `{"error": "<why>"}` and exit 1 — never a partial list presented as complete.
- **Anonymous tokens are fine; the user's login is not written anywhere.** An anonymous session
  cookie, a CSRF token or a public key the site's own page hands every visitor (an anon/publishable
  key, a guest token, a public `X-Api-Key` in its JS bundle) is fetched fresh **on every run** — read
  from the page or the bundle and sent, never hardcoded, so a rotated key keeps working. When a list
  only opens logged in, the script may reuse the user's own session cookie **read at run time from
  the OS keychain** (through a command the profile names), never written in the script or the sources
  store: a script is shared text, and a cookie in it is a working login for anyone who reads it. Such a
  cookie expires: print `{"error": "session expired"}` when the site answers with its login page.
  Never type a password, never solve a CAPTCHA or a "verify you are human" challenge — a source behind
  one is recorded **off** with that reason, and its tab is left open for the user.
- No writes outside the scratch folder; no state between runs.

## Checking and storing a script

Before a script is stored, run it and compare with the page:

```bash
python3 -I <plugin>/skills/job-sweep/scripts/sources_run.py check <script file> --terms "<the profile's terms>"
```

Valid JSON, a total within a few of what the page shows, one distinct link per posting, the last page
reached. Then store it where the profile keeps scripts:

- **The plugin's store** (a scripts folder in the profile — the default for a markdown sources page):
  `sources_run.py set --scripts <folder> <source id> <file> --name "<source>" --url <url> --type board|aggregator|list --category <ATS or feed>`.
  The source's row on the sources page gets the id in its `Script` column.
- **The profile's own store** (a database, a page per source): the command the profile's **Sources
  command** or **Scripted sources** setting names; its pull writes the same folder shape
  (`index.json` + `<id>.txt`), which is all the runner reads.

A source that truly needs the browser or a login has no script and is recorded accordingly.
