# Job sites that come ready

A job aggregator is a site that gathers openings from many employers. These ones offer a public way for a program to
read them, so the plugin ships a small script for each: your sweep reads it in seconds, with no AI model and no
browser. Nothing here runs on its own: a site is read only once you add it to your sources.

Each script runs on your computer, for your own job search. The sites set rules for that use (mostly: say where a job
came from, and don't republish their list), written under each one below.

| Source | Good for | Regions | Languages | Openings (2026-12-29) | Share in tech (2026-12-29) |
|---|---|---|---|---|---|
| [Himalayas](#himalayas) | Remote jobs of any profession, the largest list here | Worldwide, remote only | Mostly English, others too | 123,201 | 42% |
| [4dayweek.io](#4dayweekio) | Employers with a shorter week or more time off | Mostly US, UK and Europe; office, hybrid and remote | English | 40,018 | at least 28% |
| [RemoteJobs.org](#remotejobsorg) | Remote jobs of any profession, including health and education | Worldwide, remote | Mostly English | 29,489 | 32% |
| [Remote First Jobs](#remote-first-jobs) | Remote jobs taken from companies' own career pages | Worldwide, remote | Mostly English | 24,409 | 45% |
| [Arbeitnow](#arbeitnow) | Jobs in Germany and nearby, office and remote | Germany and Europe | German and English | 3,281 | 45% |

The share in tech is an estimate from a sample of job titles.

Your search terms matter: a sweep keeps the jobs whose **title** has one of them, as whole words.

Times below were measured on 2026-12-29 with three search terms (`recruiter`, `nurse`, `accountant`), for one day of
postings and for eight days.

## How to turn one on

Ask: "add Himalayas to my sources". The steps behind it:

1. The source's script is one line, `aggregator <slug>`, stored with
   `sources_run.py set --scripts <folder> <slug> <file> --name "<source>" --url <url> --type aggregator --category API`.
   It is the plugin's code, so there is nothing to approve, and a plugin update reaches you by itself.
2. It gets a row under "Your own sources" on your sources page, like this:

```
| Source | URL | Type (board, aggregator, list, platform) | Access (API, page, browser, browser-login) | Category | How | Active | Off reason | Script | Frequency | Last run | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Himalayas | https://himalayas.app/jobs | aggregator | API | API | script `aggregator himalayas` | on | | himalayas | | | |
```

`How` is also what a sweep uses on a day the script fails: add the site's address from the table below, so an AI agent
can read the site instead.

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
- **Terms and dates:** one search per term, newest first, back to the date of your last sweep. Without terms it does
  not run: the board is too big to list. The date is when the posting was last updated.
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
  to 48 hours to reach the API; one older than your window only because of that delay comes with no date.
- **Limits:** 60 requests a minute. Up to 3,000 recent jobs per term. 8 s for one day, 82 s for eight (2,873 postings
  read).
- **Rules:** [terms](https://4dayweek.io/terms), "API and MCP". Credit 4dayweek.io, link to the job page there, and
  don't build a competing job board with the results.

## RemoteJobs.org

- **What it is:** a remote job directory covering many professions.
- **How it is read:** [`remotejobs.py`](remotejobs.py) asks the [public API](https://remotejobs.org/developers/api)
  once per term.
- **Terms and dates:** one search per term, newest first, back to the date of your last sweep. Jobs reach the API 72
  hours after they appear on the site, so in a daily sweep most come with no date: the date would hide them.
- **Limits:** 200 requests an hour; a run uses 90 at most, and up to 1,000 recent jobs per term. 15 s for one day, 41 s
  for eight.
- **Rules:** [terms](https://remotejobs.org/terms) and the API page's attribution. Show a visible link to
  RemoteJobs.org and keep the job's link as it comes.

## Remote First Jobs

- **What it is:** remote openings collected from company career pages.
- **How it is read:** [`remotefirstjobs.py`](remotefirstjobs.py) asks the free
  [public API](https://remotefirstjobs.com/jobs-api) once per term.
- **Terms and dates:** one search per term, newest first, back to the date of your last sweep. The free API gets jobs
  24 hours late; one older than your window only because of that delay comes with no date.
- **Limits:** **500 jobs per term**, a ceiling of the free API. The site searches the whole posting, so a common word
  (`accountant`, `recruiter`) reaches 500 within a day: the result is then marked incomplete, and some jobs with the
  term in the title can be missed. 23 s.
- **Rules:** [API rules](https://remotefirstjobs.com/jobs-api). Name Remote First Jobs as the source, link each job to
  its page there, and don't pass the jobs on as a feed or data set.

## Arbeitnow

- **What it is:** a job board centred on Germany, fed largely by employers' hiring systems.
- **How it is read:** [`arbeitnow.py`](arbeitnow.py) lists the [free API](https://www.arbeitnow.com/blog/job-board-api).
- **Terms and dates:** the API has no search, so the script lists every job back to the date of your last sweep, and
  the sweep picks the ones with your terms in the title.
- **Limits:** no published limit; the script waits 3 seconds between pages of 300. The site has a bot check that can
  refuse a run; the script then stops with an error. 10 s for one day, 61 s for eight.
- **Rules:** [terms](https://www.arbeitnow.com/terms), "API". Link back to Arbeitnow.com. The site licenses its
  material for personal, non-commercial use: a job search of your own fits, a commercial use needs their agreement.

## Adding a source

Put `<name>.py` here, written to the [script contract](../script-contract.md); `aggregator <name>` then runs it. Add a
row to each table and a section with the same five points. `tests/test_aggregators.py` checks that every script has its section.
