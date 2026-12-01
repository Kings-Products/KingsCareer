# Career profile

<!-- Copy this folder to the path CAREER_PROFILE resolves to (default: ~/.kings-ai/career/). -->
<!-- Private: it holds your personal data. Never commit it to a public repo. -->

This is the **index** of your career profile. The `kings-career` plugin reads it first, then the
page it needs for the task. Every skill and agent of the plugin takes its facts, rules and texts
**from here, never from its own memory** — so when something changes, change it here, once.

## Pages

| Page | What it holds | Read by |
|---|---|---|
| [facts.md](facts.md) | Who you are **as the outside should see it**: experiences, education, links, application contacts, CV paths | Everything that writes about you |
| [rules.md](rules.md) | How to present you, what never to say, who not to contact, red flags, and where you override the plugin's default autonomy | Everything, before acting |
| [answers.md](answers.md) | Your answer bank for application forms: salary, work authorization, relocation, start date, degree… | `ats-apply`, `form-filler` |
| [templates/](templates/) | Your approved texts — invitation note, DM, application email, cover letter, relocation sentence — in each language; its README says where each one lives (a file here, or another source) | `linkedin-outreach`, `application-email` |
| [pipeline.md](pipeline.md) | Outreach and queue, one row each — and the applications too, unless the pipeline format is `notion` | `job-intake`, `pipeline-keeper`, `linkedin-outreach` |
| [sources.md](sources.md) | The job sources you sweep: search terms, frequency, the catalog sources you use, your own sources (company boards, people's lists) and companies to watch | `job-sweep` |
| [notion.md](notion.md) | Only with `Pipeline format: notion`: the two databases (ids), property and mapping rules, page model, status updates, the options in use, the plan-file shape | `opportunity-log`, `opportunity-analyst`, `opportunity-writer`, `inbox-triage`, `reply-drafter` |

## Settings

Fill the right column. A skill that finds a setting empty **asks you** — it never guesses.

| Setting | Value |
|---|---|
| Languages you apply in, in order of preference | `en, pt` |
| Default language when the posting doesn't say | `en` |
| Target roles (what a posting must be about to be worth screening) | `iOS / mobile engineer` |
| Where you live, as written in forms | `City, Country` |
| Time zone | `UTC-3` |
| Email account used for applications | `you@example.com` |
| How to send an application email with an attachment (a command that sends with the PDF attached; `none` → `application-email` hands you the ready message to send yourself) | `none` (e.g. `~/path/to/send-email --to <addr> --subject <s> --body <html> --attach <pdf>`) |
| Email reading tool (connector or client), read-only | `Gmail connector` |
| CV files, one per language | `en: ~/Documents/CV/CV-en.pdf` · `pt: ~/Documents/CV/CV-pt.pdf` |
| LinkedIn profile URL (public link, for the blind review) | `https://www.linkedin.com/in/<slug>/` |
| Blind reviews folder (where blind-review saves its reports) | `~/Documents/career/reviews/` |
| Blind review target (the job the reviewer hires for, when the user names none) | `Senior iOS engineer, remote` |
| CV match command (keyword report of a CV against a posting; used for tailored CVs) | `none` (e.g. `python3 cv/match.py --posting <posting> --cv <cv> --master <master>`) |
| Tailored CV build (master CV source and the command that prints a PDF from a copy of it) | `none` (e.g. `source: cv/master.md` · `build: python3 cv/build.py --from <md> --out <out>`) |
| Cover letter files, one per language | `en: ~/Documents/CV/CoverLetter-en.pdf` |
| Public link to the CV (for messages that can't attach) | `https://…/CV-en.pdf` |
| Pipeline format | `markdown table` (or `csv`, `notion`) |
| Applications table | `pipeline.md` (or a pre-existing log; the keeper appends in its columns) — with `notion`: the Notion page below |
| Notion page (with `Pipeline format: notion`) | `notion.md` |
| Outreach table (the weekly budget is counted here) | `pipeline.md` — or a pipeline command that keeps it in a database (`add`, `status`, `list`: see the `pipeline-keeper` agent) |
| Queue table | `pipeline.md` — or the same pipeline command |
| LinkedIn weekly invitation budget you want to respect | `80` |
| Sources page (job sources to sweep and how often) | `sources.md` |
| Sources command (creates and updates sources, used by `source-check`; `none` → the skill edits the sources page by hand) | `none` (e.g. a script that takes a JSON list with `access`, `how`, `notes`, `create`) |
| Sources pull (refreshes a local mirror of the sources, when they live in a database) | `none` |
| Source access names (how your sources page writes each access) | `API · Page · Browser · Browser (login)` |
| Discovery log (folder where `source-discovery` keeps the recruiters read and the companies seen, between rounds) | `discovery/` |
| Site notes (selectors, traps and quirks of specific job sites and company careers pages) | `sites.md` (or any notes file) |
| Application queue (folder where `job-sweep` leaves the roles that fit and `job-apply` takes them; `none` → the sweep only reports) | `none` (e.g. `queue/`) |
| Source queue (folder where `source-check` leaves the company leads that still need the browser; a scheduled `source-check` run in queue mode validates them; `none` → validated in the same run) | `none` (e.g. `sources/queue/`) |
| Sweep resume command (continues a scheduled sweep the usage limit paused, from where it stopped; `none` → a stopped sweep can only run again) | `none` (e.g. `kings schedule resume job-sweep`) |

## How the plugin uses this profile

```
posting link ─► job-screener ─► job-intake ─┬─► ats-apply (form-filler)
                                              ├─► application-email
                                              ├─► linkedin-outreach
                                              └─► discard, with the reason
                                                        │
                                   ┌────────────────────┴────────────────────┐
                                   │ markdown                                │ notion
                        pipeline-keeper ─► one row in pipeline.md    opportunity-log ─► opportunity page
                                                                                     + application page
```

Each skill reads **rules.md first**, then only the page it needs. Nothing is sent that the
rules forbid, and nothing in the "always you" column of the autonomy table is done for you.
