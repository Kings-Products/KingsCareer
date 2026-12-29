# Job sites that come ready

A job aggregator is a site that gathers openings from many employers. These ones offer a public way for a program to
read them, so the plugin ships a small script for each: your sweep reads it in seconds, with no AI model and no
browser. Nothing here runs on its own: a site is read only once you add it to your sources.

Each script runs on your computer, for your own job search. The sites set rules for that use (mostly: say where a job
came from, and don't republish their list), written under each one below.

## Which ones to turn on

Pick by where you want to work, then add one for your area if there is one. A few are enough: more sources mean a
slower sweep and more repeated jobs.

| Where you want to work | Turn on |
|---|---|
| Brazil | Sólides, WhatJobs |
| Latin America | WhatJobs |
| United States, Canada | Workable, WhatJobs |
| United Kingdom | WhatJobs, Workable; NHS Jobs for health |
| Germany | Arbeitnow, WhatJobs, EURES |
| Sweden | Platsbanken, EURES |
| Elsewhere in Europe | EURES, WhatJobs, Workable |
| Remote, from anywhere | Himalayas, Jobicy, RemoteJobs.org, Remote First Jobs |

| What you do | Also turn on |
|---|---|
| Health and care | NHS Jobs (England and Wales), Platsbanken (Sweden) |
| Tech | 4dayweek.io |
| Banks and fintech | neobankbeat |

A site in another language needs the term in that language: `enfermeiro` on Sólides, `sjuksköterska` on Platsbanken.
You can keep both in your search terms.

## Choosing countries

Three sources can be told where you want to work. Ask for it in your words ("add WhatJobs for Brazil and Portugal"),
or write it on the source's line, with two-letter country codes:

| Line of the script | What it changes | Countries it takes |
|---|---|---|
| `aggregator whatjobs country=BR,PT` | Only those countries, and many more jobs from each | The ones WhatJobs has a site for |
| `aggregator eures country=DE,PT` | Only openings in those countries | EU, EEA and Switzerland |
| `aggregator workable country=DE` | Only openings in those countries | Any |

A wrong code or an option the source doesn't have is an error in the sweep's report, and nothing is read until the line
is fixed. Without `country=` the source reads as described in its section. Choose countries whenever you can: the sweep
gets more of the jobs that are within your reach, and on WhatJobs and Workable in less time.

## All of them

| Source | Good for | Professions | Regions | Languages | Openings (2026-12-29) |
|---|---|---|---|---|---|
| [Himalayas](#himalayas) | Remote jobs, a large list | All: tech, health, finance, sales, education and more | Worldwide, remote only | Mostly English, others too | 123,201 |
| [4dayweek.io](#4dayweekio) | Employers with a shorter week or more time off | All, mostly office professions: engineering, marketing, sales, finance, operations; some public and health jobs | Mostly US, UK and Europe; office, hybrid and remote | English | 40,018 |
| [RemoteJobs.org](#remotejobsorg) | Remote jobs, including health and education | All: its categories include healthcare, dental, education, legal, accounting and tech | Worldwide, remote | Mostly English | 29,489 |
| [Remote First Jobs](#remote-first-jobs) | Remote jobs taken from companies' own career pages | Office professions: software, data, design, marketing, sales, support, finance, legal, HR, writing | Worldwide, remote | Mostly English | 24,409 |
| [Arbeitnow](#arbeitnow) | Jobs in Germany and nearby, office and remote | All, from tech and marketing to apprenticeships and customer service | Germany and Europe | German and English | 3,281 |
| [Workable](#workable) | Openings of companies that hire with Workable, office and remote | All | Worldwide, most in the US | Mostly English | 173,242 |
| [WhatJobs](#whatjobs) | A country's newest openings | All | Many countries, one search in each | The country's own | not published |
| [Sólides](#sólides) | Jobs in Brazil | All, much of it health, sales, admin and operations | Brazil | Portuguese | 69,681 |
| [Platsbanken](#platsbanken) | Jobs in Sweden, from the public employment service | All | Sweden | Swedish, some English | 45,631 |
| [EURES](#eures) | Jobs from the public employment services of Europe | All | EU, EEA and Switzerland | Each country's own | 1,839,092 |
| [NHS Jobs](#nhs-jobs) | The health service | Health and care, and the office jobs around them | England and Wales | English | 12,145 |
| [Jobicy](#jobicy) | Remote jobs of the last week | All | Worldwide, remote only | English | 1,668 in 7 days |
| [neobankbeat](#neobankbeat) | Digital banks and fintech companies | All, at these companies | Worldwide | Mostly English | 3,485 |
| [Remote OK](#remote-ok) | The newest remote jobs, a small list | Mostly tech | Worldwide, remote only | English | 100 newest |

Your search terms matter: a sweep keeps the jobs whose **title** has one of them, as whole words.

Times below were measured on 2026-12-29 with three search terms (`recruiter`, `nurse`, `accountant`), for one day of
postings and, on the first five, for eight days.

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
| `aggregator workable` | https://jobs.workable.com | `https://jobs.workable.com/jobs.md?query={query}` |
| `aggregator whatjobs` | https://www.whatjobs.com | `https://www.whatjobs.com` |
| `aggregator solides` | https://vagas.solides.com.br | `https://vagas.solides.com.br` |
| `aggregator jobtech` | https://arbetsformedlingen.se/platsbanken | `https://jobsearch.api.jobtechdev.se/search?q={query}&sort=pubdate-desc` |
| `aggregator eures` | https://europa.eu/eures/portal/jv-se/home | `https://europa.eu/eures/portal/jv-se/home` |
| `aggregator nhsjobs` | https://www.jobs.nhs.uk/candidate/search/results | `https://www.jobs.nhs.uk/api/v1/search_xml?keyword={query}&sort=publicationDateDesc` |
| `aggregator jobicy` | https://jobicy.com/jobs | `https://jobicy.com/api/jobs?tag={query}` |
| `aggregator neobankbeat` | https://www.neobankbeat.com/jobs/ | `https://www.neobankbeat.com/jobs/data.json` |
| `aggregator remoteok` | https://remoteok.com | `https://remoteok.com/api` |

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
- **Limits:** 60 requests a minute. Up to 3,000 recent jobs per term and 150 requests a run. 14 s for one day, 88 s for eight.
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
- **Limits:** **500 jobs per term**, a ceiling of the free API, and 100 requests a run. The site searches the whole posting, so a common word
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
- **Limits:** no published limit; the script waits 3 seconds between pages of 300, 40 pages at most. The site has a bot check that can
  refuse a run: nothing read means an error; refused partway, the sweep tries once more from that page, keeps what was
  read and says it is incomplete. 44 s for one day, 60 s for eight.
- **Rules:** [terms](https://www.arbeitnow.com/terms), "API". Link back to Arbeitnow.com. The site licenses its
  material for personal, non-commercial use: a job search of your own fits. A commercial use of the API needs their
  agreement, as its [API page](https://www.arbeitnow.com/blog/job-board-api) says.

## Workable

- **What it is:** the public job board of a hiring system many companies use.
- **How it is read:** [`workable.py`](workable.py) asks the [search the site publishes for
  programs](https://jobs.workable.com/llms.txt) once per term.
- **Terms and dates:** one search per term, only postings since your last sweep, in every country or in the ones on
  the line. The answer prints no date, so these jobs come without one. The search matches the whole posting.
- **Limits:** **30 jobs a search** and no next page. A fuller search is split by work arrangement (on-site, hybrid,
  remote) and then by contract type. Many jobs have no contract type and fall out of that last split, so when the parts
  add up to less than the whole, or a part is still full, the report says `capped`. Every term is searched before any is
  split. The script waits 4 seconds between requests (the site refused about 25 quick ones) and makes 120 at most; past
  that the report says `incomplete` and names the terms never searched. For eight days: 424 jobs in 190 s with no country, 281 in 122 s
  with `country=US`, 49 in 30 s with `country=GB`; a country where few employers use Workable brings a handful.
- **Rules:** [terms](https://jobs.workable.com/terms), 4.1, forbid to "implement any form of software or scripts onto
  the Website"; nothing about reading it, and the search used here is published by the site for programs.

## WhatJobs

- **What it is:** a job search engine with a national site in many countries.
- **How it is read:** [`whatjobs.py`](whatjobs.py) asks its [public MCP server](https://mcp.whatjobs.com/docs) for the
  newest jobs in each country, one country after another.
- **Terms and dates:** every search is inside one country. **With `country=`**, each term is searched on its own in
  each chosen country: the newest jobs, then 7 pages of the site's ranked search. Without it, the script goes through
  every country, up to four terms at a time, and the sweep drops what is out of your reach.
- **Limits:** without `country=`, **10 jobs per term and country, 20 at most for several terms**: a sample of each
  country's newest. With it, up to 80 per term and country. A full answer of newest jobs is `capped`; searches left by
  the script's 200 requests are `incomplete`. A job returned twice is kept once. For eight days: 131 jobs in 43 s with `country=US`.
- **Rules:** [general terms](https://www.whatjobs.com/info/legal/general-terms/): nothing about automated reading, but
  "Reproduction is prohibited other than in accordance with the copyright notice": don't republish the list. The links
  carry WhatJobs' publisher id, which counts your visit for them. The site's robots.txt disallows the addresses of those
  links (`/pub_api*`), so the plugin never opens one by itself to find the employer's page.

## Sólides

- **What it is:** the job portal of a Brazilian hiring system.
- **How it is read:** [`solides.py`](solides.py) asks its [public MCP
  server](https://solides.com.br/lp/mcp-solides-vagas/) once per term.
- **Terms and dates:** one search per term, newest first, back to the date of your last sweep. The search is loose,
  and titles are in Portuguese.
- **Limits:** no published limit; 1.5 seconds between pages of 50, up to 1,000 recent jobs per term and 120 requests a run. 14 s for one
  day.
- **Rules:** made by the site for AI assistants, with no login. No terms of use for the job portal were found beyond
  the company's own for its products, which say nothing about automated reading. Keep each link as it comes. Links with
  letters in the address often answer 404.

## Platsbanken

- **What it is:** the job ads of the Swedish Public Employment Service.
- **How it is read:** [`jobtech.py`](jobtech.py) asks its open [JobSearch API](https://jobsearch.api.jobtechdev.se)
  once per term.
- **Terms and dates:** one search per term, newest first, published since your last sweep. Use Swedish terms.
- **Limits:** no published limit; up to 2,000 jobs per term, the site's limit (`capped`); 120 requests a run (`incomplete`). 5 s for one day.
- **Rules:** the ads are CC0, and the Service's [open
  APIs](https://arbetsformedlingen.se/other-languages/english-engelska/about-the-website/apis-and-open-data) are free
  for anyone to use.

## EURES

- **What it is:** the European job mobility portal, which gathers the public employment services' openings.
- **How it is read:** [`eures.py`](eures.py) asks the search the portal's own page calls. **The site does not document
  this access**, so it may stop working without notice.
- **Terms and dates:** one search per term **in job titles**, newest change first, back to the date of your last
  sweep (one day earlier too, as its dates are UTC), in every country or in the ones on the line. Each country is
  searched on its own while the 45 requests reach every term; past that, one search covers them all. Titles are in
  each country's language: use it for the countries you choose.
- **Limits:** 10 seconds between requests, as europa.eu's robots.txt asks, so it is the slowest one: up to 4,500 jobs
  per term. A pass makes 45 requests at most (180 in all); cut by that or by its time, it is gone on with, up to 3 more times and 20
  minutes in all. What is left after that is `incomplete`: an agent reads it, from where the script stopped. One day of
  `Krankenpfleger` with `country=DE`, about 2,370 jobs, takes two passes and 11 to 12 minutes.
- **Rules:** [legal notice](https://eures.europa.eu/eures-legal-notice_en): re-use is authorised, naming the European
  Labour Authority.

## NHS Jobs

- **What it is:** the job site of the health service in England and Wales. You apply there.
- **How it is read:** [`nhsjobs.py`](nhsjobs.py) asks its search XML, which [NHSBSA documents for
  developers](https://www.nhsbsa.nhs.uk/sites/default/files/2026-05/NHS%20Jobs%20Self-Serve%20Job%20Adverts%20API%20V1.07_0.docx),
  once per term.
- **Terms and dates:** one search per term, newest first, back to the date of your last sweep. It matches any word of
  a term, so `java developer` brings every developer.
- **Limits:** no published limit; 2 seconds between pages of 100, up to 4,000 recent jobs per term and 80 requests a
  run; past that the report says `incomplete`. 29 s for one day; for eight days, 2,911 jobs in 139 s.
- **Rules:** [acceptable use](https://www.jobs.nhs.uk/candidate/acceptable-use): extracts for personal, non-commercial
  use only. A commercial use needs a written agreement.

## Jobicy

- **What it is:** a remote job board.
- **How it is read:** [`jobicy.py`](jobicy.py) lists the [public API](https://jobicy.com/jobs-rss-feed) whole.
- **Terms and dates:** no search: every job back to the date of your last sweep, and the sweep picks your terms. **The
  API keeps 7 days only**: sweep at least weekly.
- **Limits:** 30 requests a second, and no more than one pass an hour; 2 seconds between pages of 100, 60 pages at most. 13 s for
  one day.
- **Rules:** [terms](https://jobicy.com/terms-and-conditions), 4.7: the listings may be used in your own product.
  Credit Jobicy and keep its link.

## neobankbeat

- **What it is:** a directory of digital banks, with the openings taken from their hiring systems. The links go to the
  company's own posting.
- **How it is read:** [`neobankbeat.py`](neobankbeat.py) downloads the one [data
  file](https://www.neobankbeat.com/jobs/data.json) the site publishes (about 20 MB).
- **Terms and dates:** no search: the sweep picks your terms. The file is refreshed often (it can be a day or a week), so
  jobs up to 7 days older than your window are kept too, with no date. A file generated more than two days before your last
  sweep gives nothing. About
  one row in five has no date in the file and is kept on every run that reads it, so on a short window about half of
  what comes back is undated.
- **Limits:** one download a run, 1 s.
- **Rules:** [the site's note for programs](https://www.neobankbeat.com/llms.txt): an open, MIT-licensed data set.
  Credit neobankbeat.

## Remote OK

- **What it is:** a remote job board.
- **How it is read:** [`remoteok.py`](remoteok.py) reads the [public feed](https://remoteok.com/api).
- **Terms and dates:** no search: the sweep picks your terms. **It adds almost nothing**: the feed holds the 100
  newest jobs only, mostly tech, and a day often has a handful. The report says `capped` when your window is older
  than the feed.
- **Limits:** one request a run, 1 s.
- **Rules:** [terms](https://remoteok.com/legal): link back to the job's page with a followed link, name Remote OK,
  and don't use its logo.

## Adding a source

Put `<name>.py` here, written to the [script contract](../script-contract.md); `aggregator <name>` then runs it. What the
scripts share is in [`_common.py`](_common.py): a script gives it one page and one row. Add a row to each table and a
section with the same five points. `tests/test_aggregators.py` checks that every script has its section.
