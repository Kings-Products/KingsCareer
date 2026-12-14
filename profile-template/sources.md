# Job sources

Read by the `job-sweep` skill. It says **what to search for**, **where**, and **how often**. The
mechanics and the public sources live in the plugin's
sources catalog (`kings-career` → `skills/job-sweep/sources-catalog.md`) — list here only what you use and what
the catalog can't hold. `source-check` writes the rows of your own sources (no sources command needed
for a markdown page); `job-sweep` writes `Last run`.

## Search

| Setting | Value |
|---|---|
| Search terms (`{query}`) | e.g. `backend`, `Python`, `Senior backend` — yours |
| Target rule (which titles count, which to drop even when they mention a term) | Empty → `job-sweep` asks you. e.g. `keep backend engineering (Python, Go, APIs, services) · drop a different specialty (frontend-only, data-only) and QA, support, sales, design or management titles that merely mention a term` |
| Freshness (oldest posting worth recording) | e.g. `60 days` |
| Location terms (`{location}`) | e.g. `remote`, `EMEA`, `Germany` |
| Frequency (default for every source) | e.g. `weekly` (or `daily 09:00`, `every 2 days`) |

## Catalog sources in use

One row per catalog source you sweep. `Frequency` empty = the default above. The three LinkedIn sources
come ready (methods in the catalog's "LinkedIn — two separate sources"); they can also run on their own
in the evening, with the [`job-sweep-linkedin`](../schedules/job-sweep-linkedin.md) schedule.

| Source | Frequency | Last run | Notes |
|---|---|---|---|
| LinkedIn Jobs — remote, worldwide | | | Guest API, no browser and no login: the catalog's method |
| LinkedIn Jobs — one country, any mode | | | Your logged-in browser, its own sweeper and tab |
| LinkedIn — feed and posts | | | Your logged-in browser, its own sweeper and tab: recruiters post roles that never reach LinkedIn Jobs |
| Himalayas | | | |

Regional boards are not enabled by default: add the ones for your country or language from the catalog
as rows of this table.

## Catalog sources turned off

| Source | Why |
|---|---|
| | |

## Your own sources

Company boards, recruiters' lists, communities — anything the catalog doesn't name. `Access` and
`How` are what `source-check` tested (the method verbatim, with its pagination sentence); `Category`
is the ATS or feed the sweep batches by (`HTML` for a plain page, `browser` for browser access).
`Active` is `on` / `off`; an `off` row always says why in `Off reason` (`not-tech`, `browser-only`,
`captcha`, `login`, `robots`, `down`, `no-listing`, `split`, `duplicate`, `paid`, `not-jobs`,
`to-investigate` — the list in the plugin's `source-check/sources-command.md`). `Script` is the id of
the source's script in the scripts folder, when the index names **Scripted sources** (the contract in
the plugin's `job-sweep/script-contract.md`).

| Source | URL | Type (board, aggregator, list, platform) | Access (API, page, browser, browser-login) | Category | How | Active | Off reason | Script | Frequency | Last run | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | | | |

## Companies to watch

Companies that hire your target remotely, even with nothing open today. The sweep reads their
board in full each run.

| Company | Board (ATS + id) | Why |
|---|---|---|
| | | |
