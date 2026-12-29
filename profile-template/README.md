# Career profile

<!-- Copy this folder to the path CAREER_PROFILE resolves to (default: ~/.kings-ai/career/). -->
<!-- Private: it holds your personal data. Never commit it to a public repo. -->
<!-- Values written as "e.g. …" are examples of the shape, not your values: replace them. -->

This is the **index** of your career profile. The `kings-career` plugin reads it first, then the
page it needs for the task. Every skill and agent of the plugin takes its facts, rules and texts
**from here, never from its own memory** — so when something changes, change it here, once.

The plugin finds this file through the named path `CAREER_PROFILE`: a line in the project's
`CLAUDE.md` or `AGENTS.md`, or in your own `~/.claude/CLAUDE.md`, maps the name to this index; when
nothing maps it, the skills use the default `~/.kings-ai/career/README.md` if it exists, and ask
otherwise.

## Pages

| Page | What it holds | Read by |
|---|---|---|
| [facts.md](facts.md) | Who you are **as the outside should see it**: experiences, education, links, application contacts, CV paths | Everything that writes about you |
| [rules.md](rules.md) | How to present you, what never to say, who not to contact, red flags, and where you override the plugin's default autonomy | Everything, before acting |
| [answers.md](answers.md) | Your answer bank for application forms: salary, work authorization, relocation, start date, degree… | `ats-apply`, `form-filler`, `platform-profile` |
| [templates/](templates/) | Your approved texts — invitation note, DM, application email, cover letter, relocation sentence — in each language; its README says where each one lives (a file here, or another source) | `linkedin-outreach`, `application-email`, `ats-apply` (cover letter) |
| [pipeline.md](pipeline.md) | Opportunities (roles found and kept as a record), outreach and queue, one row each — and the applications too, unless the pipeline format is `notion` | `job-intake`, `job-sweep`, `job-apply`, `ats-apply`, `application-email`, `inbox-triage`, `linkedin-outreach`, `pipeline-keeper` |
| [sources.md](sources.md) | The job sources you sweep: search terms, frequency, the LinkedIn sources, your own sources (company boards, people's lists) with their tested access, and companies to watch | `job-sweep`, `source-check`, `source-discovery` |
| `rejected.md` (written by the first sweep) | The postings the sweeps read and dropped, with the reason, so they are not read again; delete a row to have its posting judged again. `not-target` rows count only for the targeting that dropped them (`search-state.json`, written by the sweep, keeps what was searched) | `job-sweep` |
| [cv/texts.md](cv/texts.md) | Your approved CV texts, one block per section and language; every CV is built from them (a Notion page works too, see *Your CV*) | `ats-apply` (tailored CV), `cv-tailor` |
| [cv-vocabulary.json](cv-vocabulary.json) | The terms of your field and their aliases, for the keyword match of a tailored CV | `ats-apply` (CV match command), `cv-tailor`, `cv-match-reviewer` |
| [sites.md](sites.md) | Site notes: selectors, traps and quirks of specific job sites, careers pages and talent platforms, learned form by form | `ats-apply`, `platform-profile` |
| [processes.md](processes.md) | Only with a markdown pipeline: how each selection process is kept as a file in the Processes folder (status, phase, offer, history, pending items, contacts) | `process-log`, `process-analyst`, `history-keeper`, `inbox-triage` |
| `reports/` (written by the runs), `reports.json` (optional) | One report per run of a flow, and its settings: folder, texts, extra flows, the resume command, what to prune, e.g. `{"resume": ["<scheduler>", "resume", "{job}", "{ref}"], "prune": {"job-sweep": ["sweeps/*.md"]}}` (the plugin's `lib/report/README.md`) | `job-sweep`, `source-check`, `job-apply` |
| [notion.md](notion.md) | Only with `Pipeline format: notion`: the databases (ids, a creation checklist), property and mapping rules, page model, status updates, the options in use, the plan-file shape | `opportunity-log`, `opportunity-analyst`, `opportunity-writer`, `process-log`, `inbox-triage`, `reply-drafter` |

## Settings

Fill the right column. A skill that finds a setting empty **asks you** — it never guesses. `none`
means "I don't have this", and the skill takes the path the row describes for it.

| Setting | Value |
|---|---|
| Languages you apply in, in order of preference | e.g. `en, de` |
| Default language when the posting doesn't say | e.g. `en` |
| Target roles (what a posting must be about to be worth screening) | e.g. `backend engineer (Python, Go), senior` — empty → `job-intake` and `job-sweep` ask you first |
| Where you live, as written in forms | `City, Country` |
| Time zone | e.g. `UTC+1` |
| Email account used for applications | `you@example.com` |
| How to send an application email with an attachment (a command that sends with the PDF attached; `none` → `application-email` hands you the ready message to send yourself) | `none` (e.g. `~/path/to/send-email --to <addr> --subject <s> --body <html> --attach <pdf>`) |
| Email reading tool (connector or client), read-only | e.g. `Gmail connector` (another provider → paste the email into the chat) |
| CV files, one per language | e.g. `en: ~/Documents/CV/CV-en.pdf` · `de: ~/Documents/CV/CV-de.pdf` |
| LinkedIn profile URL (public link, for the blind review) | `https://www.linkedin.com/in/<slug>/` |
| Blind reviews folder (where blind-review saves its reports) | e.g. `~/Documents/career/reviews/` |
| Blind review target (the job the reviewer hires for, when the user names none) | e.g. `Senior backend engineer, remote` |
| CV match command (keyword report of a CV against a posting; used for tailored CVs; the report's sections are the plugin's `ats-apply/match-report.md`) | `none` (e.g. `python3 -I <plugin>/skills/ats-apply/scripts/cv_match.py --posting <posting> --cv <cv> --master <master> --vocabulary <profile>/cv-vocabulary.json`) |
| CV vocabulary (your terms and aliases for the match command; template: [cv-vocabulary.json](cv-vocabulary.json)) | `cv-vocabulary.json` |
| CV texts (the one place your CV is written; see *Your CV*) | `none` (e.g. `cv/texts.md`, or `notion: <page id>`) |
| CV build options (the plugin's builder only) | `none` (e.g. `--education-first --template cv/template.html`) |
| Tailored CV build (only with a builder of your own: its master CV source and the command that prints a PDF from a copy of it; `none` → the plugin builds from the CV texts) | `none` (e.g. `source: cv/master.md` · `build: python3 cv/build.py --from <md> --out <out>`) |
| Cover letter files, one per language | e.g. `en: ~/Documents/CV/CoverLetter-en.pdf` |
| Public link to the CV (for messages that can't attach) | `https://…/CV-en.pdf` |
| Pipeline format | `markdown table` (or `csv`, `notion`) |
| Opportunities table (roles found and kept as a record; the sweep dedupes against it) | `pipeline.md` — with `notion`: the Opportunities database in `notion.md` |
| Applications table | `pipeline.md` (or a pre-existing log; the keeper appends in its columns) — with `notion`: the Notion page below |
| Notion page (with `Pipeline format: notion`) | `notion.md` |
| Outreach table (the weekly budget is counted here) | `pipeline.md` — or a pipeline command that keeps it in a database (`add`, `status`, `list`: see the `pipeline-keeper` agent) |
| Queue table | `pipeline.md` — or the same pipeline command |
| LinkedIn weekly invitation budget you want to respect | e.g. `80` |
| Sources page (job sources to sweep and how often) | `sources.md` — the default: a markdown page in this folder. Notion is optional and independent of the pipeline format: sources in markdown with applications in Notion is fine, and the other way round |
| Sources command (creates and updates sources where you keep them; its JSON input is the plugin's `source-check/sources-command.md`; `none` → the skills edit the sources page by hand) | `none` (e.g. `python3 sources/sources_cmd.py <file>`) |
| Sources pull (refreshes a local mirror of the sources, when they live in a database) | `none` |
| Source access names (how your sources page writes each access) | e.g. `API · Page · Browser · Browser (login)` |
| Scripted sources (per-source scripts the sweep runs with no model: the runner, the scripts folder and the contract; `none` → every source is read by an agent) | `none` (e.g. `runner: <plugin>/skills/job-sweep/scripts/sources_run.py · scripts: sources/scripts/ · contract: the plugin's job-sweep/script-contract.md`) |
| Playwright (optional third-party tool: reads, with no model, the sources that need a rendered page; `auto` uses it when it is installed, `off` never; without it those sources are read by the browser agent) | `auto` |
| Reverse API engineering (optional third-party tool [`reverse-api-engineer`](https://github.com/kalil0321/reverse-api-engineer): finds the hidden API of a source nothing else could read, before it is left to the browser agent. Each use is a model session with its own cost. `auto` uses it when it is installed and has its sandbox, `off` never) | `auto` |
| Reverse API cost limit (the most one source may cost, in USD; `none` or empty → no limit) | `none` (e.g. `0.75`) |
| Script health (file where the runner keeps each source's last good total, to notice a script that reads less than usual) | `none` (e.g. `sources/script-health.json`) |
| Repair queue (folder where the runner leaves the scripts that stopped reading, for `source-check` → Repair the scripts) | `none` (e.g. `sources/repair/`) |
| Known-link command (answers `KNOWN` / `NEW` per posting link against your pipeline; `none` → the sweep dedupes from the Opportunities table) | `none`; for a markdown pipeline use `python3 <plugin>/skills/job-sweep/scripts/known_links.py` (reads `pipeline.md`; `--file` adds a log you already had), with a Notion one `python3 <plugin>/skills/job-sweep/scripts/notion/vagas_index.py --known` |
| Processes folder (markdown pipeline: one file per selection process, see `processes.md`; `none` → processes are only a status in `pipeline.md`; with `notion` they live in the Notion database) | `processes/` |
| LinkedIn pause file (written with the date at the first LinkedIn warning; every later read or send on LinkedIn that day checks it first) | `linkedin-paused.txt` (the default, in this folder; e.g. any path) |
| Extra links file (links you leave for the next sweep, one per line; `none` → no such file) | `none` (e.g. `sweeps/extra-links.txt`) |
| Discovery log (folder where `source-discovery` keeps the recruiters read and the companies seen, between rounds) | e.g. `discovery/` |
| Site notes (selectors, traps and quirks of specific job sites and company careers pages) | `sites.md` (or any notes file) |
| Application queue (folder where `job-sweep` leaves the roles that fit and `job-apply` takes them; `none` → the sweep only reports) | `none` (e.g. `queue/`) |
| Application queue command (instead of the folder: a command with `add`, `list`, `count`, `set`; each role is a record with a status — `Queued`, `To decide`, `Applied`, `Confirmed`, `Blocked`, `trash` (closed or no longer fitting); takes precedence over the folder; `none` → the folder. The folder already serves a markdown pipeline: use the command only with a Notion Applications database, where the plugin ships `job-apply/scripts/apply_queue.py`) | `none` (e.g. `python3 -I <plugin>/skills/job-apply/scripts/apply_queue.py`, with `data_sources.applications` in `notion.json`) |
| Source queue (folder where `source-check` leaves the company leads that still need the browser; a scheduled `source-check` run in queue mode validates them; `none` → validated in the same run) | `none` (e.g. `sources/queue/`) |
| Sweep reports folder (where a scheduled `job-sweep` writes its report; `none` → the report is only printed) | `none` (e.g. `sweeps/`) |
| Notion text pages (only when your texts and rules live in Notion: their ids in `notion.json` → `pages` → `texts`, `rules`; the plugin's hook copies them to `.cache/` before each flow; without them the flows read this folder's markdown files) | `none` |
| Sweep resume command (continues a scheduled sweep the usage limit paused, from where it stopped; `none` → a stopped sweep can only run again) | `none` (e.g. `kings schedule resume job-sweep`) |

## What each automation needs

An automation with something missing doesn't start: it says what and where to write it. Check all of them with
`python3 -I <plugin>/lib/requirements.py`, or some with their names after it (`--json` for the same data).

| Automation | Needs |
|---|---|
| `job-sweep` | roles you look for, search terms, a source turned on |
| `job-intake` | roles you look for |
| `ats-apply` | name, email, phone, a CV file |
| `job-apply` | what `ats-apply` needs, and an application queue |
| `cv-build` | CV texts |
| `tailored-cv` | CV texts, work experience |
| `application-email` | the email text, a CV file |
| `linkedin-outreach` | invitation and message texts, who gets an invitation |
| `source-discovery` | permission to read profiles, a discovery log folder, roles you look for |
| `source-check` | a sources page |
| `process-log` | a processes folder (markdown pipeline) |
| `platform-profile` | name, email, work experience |
| `after-sweep` | only for the next steps you turned on: the job start command and the queue of each one |
| The others | nothing |

## Your CV

Write your texts once, in [cv/texts.md](cv/texts.md) (the file explains its own format), and name it in **CV
texts** above. Then ask Claude "build my CV": the plugin builds it from the texts, one PDF per language. By hand:

```
python3 -I <plugin>/skills/ats-apply/scripts/cv_build.py --from cv/texts.md --out cv/out
```

Point **CV files** at the PDFs it writes. It prints them with Chrome, Edge, Chromium, Brave, Vivaldi or Opera,
whichever it finds and can print with (`--browser <path>` picks one); on Windows, Edge is already there. Without
any (Firefox and Safari can't print from a command), it writes the HTML for you to save as PDF from the browser.
`--lang <code>` builds one language, `--education-first` moves education right after the summary (for someone
starting out), `--compact` uses smaller type and spacing for a dense CV (the build suggests it past two pages and
never shrinks on its own), and `--name <name>` names the files. A tailored CV is built from an edited copy of the texts: this
file is never changed by it.

- **A Notion page instead of the file:** set CV texts to `notion: <page id>` and build with `--page <page id>`
  (needs the Notion CLI, `ntn`). Each section is a heading 2; under it, a tab per language with the flag as
  its icon or the language as its name, and in the tab the same lines as in the file (a synced block is fine).
  Callouts and toggles are your notes and are ignored; any other text outside the tabs is reported.
- **Another template:** copy `<plugin>/skills/ats-apply/templates/cv.html` into this folder, change it, and pass it
  with `--template` (in **CV build options**, so tailored CVs use it too). Files it names are looked for next to it.
  Keep its `{{headline}}` and `{{contact}}`: without them the title and the contacts are lost and the build exits 5.
  A template is a web page the browser runs, scripts included: **use only one you trust**. The plugin folder is
  replaced on every update: never edit the template there.
- **Your own builder:** name it in **Tailored CV build**; the plugin then uses your command and nothing above.
- **Profile made from an older template, with a CV in Portuguese:** remove `headings` from your
  `cv-vocabulary.json`. While it is there, the parser check asks every CV for exactly those section titles.

## What runs after a sweep

Each part is `off` until you turn it `on`. Your scheduler runs
the plugin's `lib/after_sweep.py` when a job ends, and it starts the next ones: the setup is in the
plugin's `schedules/README.md` → *The chain after a sweep*.

| Setting | Value |
|---|---|
| Repair the source scripts after a sweep (`source-check`, when the Repair queue has files) | `off` |
| Apply to the roles that fit after a sweep (`job-apply`, when the Application queue has roles) | `off` |
| Check new sources after a sweep (the employers of the postings found go to the Source queue as leads, and `source-check` validates them after the last sweep; needs a Source queue) | `off` |
| Job start command (starts a scheduled job by name, `{job}` replaced, run without a shell; `none` → the chain only says what would start) | `none` (e.g. `kings schedule trigger {job}`) |
| Last sweep of the day (the job after which new sources are checked; `none` → every sweep) | `none` (e.g. `job-sweep-linkedin`) |
| Repair scripts after these sweeps (job names, comma separated; `none` → every sweep) | `none` (e.g. `job-sweep`) |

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
                        (opportunity + application)                                   + application page
```

Each skill reads **rules.md first**, then only the page it needs. Nothing is sent that the
rules forbid, and nothing in the "always you" column of the autonomy table is done for you.

Scheduled runs (a daily sweep, the applications after it, the source queue, a morning brief) are
prompts you give a scheduler; generic versions ship in the plugin's `schedules/` folder.
