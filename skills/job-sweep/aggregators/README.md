# Job sites that come ready

A job aggregator is a site that gathers openings from many employers. These ones offer a public way for a program to
read them, so the plugin ships a small script for each: your sweep reads it in seconds, with no AI model and no
browser. Nothing here runs on its own: a site is read only once you add it to your sources.

Each script runs on your computer, for your own job search. The sites set rules for that use (mostly: say where a job
came from, and don't republish their list), written under each one below.

| Source | Good for | Professions | Regions | Languages | Openings (2026-12-29) |
|---|---|---|---|---|---|
| [Himalayas](#himalayas) | Remote jobs, the largest list here | All: tech, health, finance, sales, education and more | Worldwide, remote only | Mostly English, others too | 123,201 |
| [4dayweek.io](#4dayweekio) | Employers with a shorter week or more time off | All, mostly office professions: engineering, marketing, sales, finance, operations; some public and health jobs | Mostly US, UK and Europe; office, hybrid and remote | English | 40,018 |
| [RemoteJobs.org](#remotejobsorg) | Remote jobs, including health and education | All: its categories include healthcare, dental, education, legal, accounting and tech | Worldwide, remote | Mostly English | 29,489 |
| [Remote First Jobs](#remote-first-jobs) | Remote jobs taken from companies' own career pages | Office professions: software, data, design, marketing, sales, support, finance, legal, HR, writing | Worldwide, remote | Mostly English | 24,409 |
| [Arbeitnow](#arbeitnow) | Jobs in Germany and nearby, office and remote | All, from tech and marketing to apprenticeships and customer service | Germany and Europe | German and English | 3,281 |

Your search terms matter: a sweep keeps the jobs whose **title** has one of them, as whole words.

Times below were measured on 2026-12-29 with three search terms (`recruiter`, `nurse`, `accountant`), for one day of
postings and for eight days.

## How to turn one on

Ask for it, in your own words: "add Himalayas to my sources". The next sweep reads it. Nothing has to be approved, and
when the plugin is updated the new version of the script is used by itself. To stop reading a site, turn its source off.

What happens behind that sentence: the source's script is one line, `aggregator <slug>`, stored with

```
sources_run.py set --scripts <folder> <slug> <file> --name "<source>" --url <url> --type aggregator --category API
```

and the source gets a row under "Your own sources" on your sources page:

```
| Source | URL | Type (board, aggregator, list, platform) | Access (API, page, browser, browser-login) | Category | How | Active | Off reason | Script | Frequency | Last run | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Himalayas | https://himalayas.app/jobs | aggregator | API | API | script `aggregator himalayas` | on | | himalayas | | | |
```

`How` is also what a sweep uses on a day the script fails: add the site's address from this table, so an AI agent can
read the site instead.

| Line of the script | Source URL | By hand, when the script fails |
|---|---|---|
| `aggregator himalayas` | https://himalayas.app/jobs | `https://himalayas.app/jobs/api/search?q={query}&sort=recent` |
| `aggregator 4dayweek` | https://4dayweek.io/jobs | `https://4dayweek.io/api/v2/jobs?q={query}&sort=date` |
| `aggregator remotejobs` | https://remotejobs.org | `https://remotejobs.org/api/v1/jobs?q={query}&sort=recent` |
| `aggregator remotefirstjobs` | https://remotefirstjobs.com | `https://remotefirstjobs.com/api/search-jobs?query={query}` |
| `aggregator arbeitnow` | https://www.arbeitnow.com | `https://www.arbeitnow.com/api/job-board-api` |

## Himalayas

- **What it is:** a remote job board with a company page behind most openings.
- **How it is read:** [`himalayas.py`](himalayas.py) asks the [public API](https://himalayas.app/api) once per term.
- **Terms and dates:** one search per term, recent postings first (the order is not strict), back to the date of your
  last sweep. Without terms it does not run: the board is too big to list. The date is when the posting was last
  updated.
- **Limits:** up to 400 recent jobs per term and 100 requests a run; past that the result is marked incomplete. The
  limit without an account is not published, so the script waits 3 seconds between requests. 22 s for one day, 47 s
  for eight.
- **Rules:** [API terms](https://himalayas.app/terms), clause 113. Name Himalayas and link to it, and use the apply
  link as it comes. **Its terms forbid passing the jobs on to other job boards or aggregators**: keep that in mind
  before you share a list or a page with these jobs in it.

## 4dayweek.io

- **What it is:** openings at employers with a four-day week, shorter hours, or generous time off. Many are large
  companies and many are not remote.
- **How it is read:** [`4dayweek.py`](4dayweek.py) asks the [public API](https://4dayweek.io/developers) once per term.
- **Terms and dates:** one search per term, newest first, back to the date of your last sweep. The site searches the
  whole posting, so most results do not have the term in the title and are dropped by the sweep. A new posting takes up
  to 48 hours to reach the API; one that only now shows up keeps the day it was posted.
- **Limits:** 60 requests a minute. Up to 3,000 recent jobs per term. 14 s for one day, 88 s for eight.
- **Rules:** [terms](https://4dayweek.io/terms), "API and MCP". Credit 4dayweek.io, link to the job page there, and
  don't build a competing job board with the results.

## RemoteJobs.org

- **What it is:** a remote job directory covering many professions.
- **How it is read:** [`remotejobs.py`](remotejobs.py) asks the [public API](https://remotejobs.org/developers/api)
  once per term.
- **Terms and dates:** one search per term, newest first, back to the date of your last sweep. Jobs reach the API 72
  hours or more after they appear on the site; one that only now shows up keeps the day it was posted.
- **Limits:** 200 requests an hour; a run reads 90 pages at most (a request that fails is tried again, which also counts)
  and up to 1,000 recent jobs per term. 27 s for one day, 56 s
  for eight.
- **Rules:** [terms](https://remotejobs.org/terms) and the API page's attribution. Show a visible link to
  RemoteJobs.org and keep the job's link as it comes.

## Remote First Jobs

- **What it is:** remote openings collected from company career pages.
- **How it is read:** [`remotefirstjobs.py`](remotefirstjobs.py) asks the free
  [public API](https://remotefirstjobs.com/jobs-api) once per term.
- **Terms and dates:** one search per term, newest first, back to the date of your last sweep. The free API gets jobs
  24 hours late; one that only now shows up keeps the day it was posted.
- **Limits:** **500 jobs per term**, a ceiling of the free API. The site searches the whole posting, so a common word
  (`accountant`, `recruiter`) reaches 500 within a day: the sweep says so in its report (`capped`), and some jobs with
  the term in the title can be missed. Terms with symbols come back loose: a search for `C++` also returns postings
  that never say `C++`. 28 s.
- **Rules:** [API rules](https://remotefirstjobs.com/jobs-api). Name Remote First Jobs as the source, link each job to
  its page there, and don't pass the jobs on as a feed or data set.

## Arbeitnow

- **What it is:** a job board centred on Germany, fed largely by employers' hiring systems.
- **How it is read:** [`arbeitnow.py`](arbeitnow.py) lists the [free API](https://www.arbeitnow.com/blog/job-board-api).
- **Terms and dates:** the API has no search, so the script lists every job back to the date of your last sweep, and
  the sweep picks the ones with your terms in the title.
- **Limits:** no published limit; the script waits 3 seconds between pages of 300. The site has a bot check that can
  refuse a run: nothing read means an error; refused partway, the sweep tries once more from that page, keeps what was
  read and says it is incomplete. 44 s for one day, 60 s for eight.
- **Rules:** [terms](https://www.arbeitnow.com/terms), "API". Link back to Arbeitnow.com. The site licenses its
  material for personal, non-commercial use: a job search of your own fits. A commercial use of the API needs their
  agreement, as its [API page](https://www.arbeitnow.com/blog/job-board-api) says.

## Adding a source

Put `<name>.py` here, written to the [script contract](../script-contract.md); `aggregator <name>` then runs it. What the
scripts share is in [`_common.py`](_common.py): a script gives it one page and one row. Add a row to each table and a
section with the same five points. `tests/test_aggregators.py` checks that every script has its section.
