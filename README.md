# KingsCareer

![Claude Code](https://img.shields.io/badge/Claude_Code-D97757?logo=claude&logoColor=white)
![Language](https://img.shields.io/badge/language-Python-blue?logo=python)
[![License](https://img.shields.io/badge/license-GPL--3.0-brightgreen)](./LICENSE)

</br>

A Claude Code plugin that runs a job search as an operation: a posting comes in; a screened,
applied and recorded result comes out, with you only where you are needed.

Everything personal lives **outside** the plugin, in your profile folder (`CAREER_PROFILE`). The
plugin holds the procedures; the profile holds your facts, rules, texts and pipeline.

#### Index

- [The big picture](#the-big-picture)
- [What it can do](#what-it-can-do)
  - [Find jobs](#find-jobs)
  - [Apply](#apply)
  - [Review your CV and LinkedIn](#review-your-cv-and-linkedin)
  - [CV and profiles](#cv-and-profiles)
  - [LinkedIn](#linkedin)
  - [Email and replies](#email-and-replies)
  - [Interviews and processes](#interviews-and-processes)
  - [Keep a record](#keep-a-record)
- [What it needs](#what-it-needs)
- [Install](#install)
- [Permissions](#permissions)
- [How it works](#how-it-works)
- [Agents](#agents)
- [What it never does](#what-it-never-does)
- [CI and releases](#ci-and-releases)

## The big picture

The sweep feeds the applications; source discovery adds new sources for the next sweep, and, when your rules
turn it on, the recruiters found after each application feed it too:

```mermaid
flowchart TB
    subgraph SWEEP["1 · Job sweep — job-sweep"]
        direction LR
        A["Scripted sources<br/>sources_run.py, no model"] --> C["Cards"]
        B["Other sources<br/>source-sweeper agents"] --> C
        C --> O["Origin of each posting<br/>origin.py, no model"]
        O --> D["Duplicates<br/>pipeline check by origin and text"]
        D --> E["Read at the origin and record<br/>posting-briefer · pipeline"]
        E --> F{"Fits the rules?"}
        F -- "yes" --> Q["Application queue"]
        F -- "for you to decide" --> U(["You"])
        U -- "apply" --> Q
    end

    subgraph APPLY["2 · Applications — job-apply"]
        direction LR
        G["Still open and not applied?"] --> R{"Route"}
        R -- "form / Easy Apply" --> H["Tailored CV<br/>cv-tailor · cv-match-reviewer"]
        H --> I["Fill the form<br/>form-filler · ats-apply"]
        R -- "email" --> J["application-email"]
        I --> K["Record the application"]
        J --> K
        K --> L["Invite the role's recruiter<br/>linkedin-outreach"]
    end

    subgraph SOURCES["3 · New sources — source-discovery · source-check"]
        direction LR
        M["Recruiters' employers<br/>linkedin-reader"] --> N["Find each company's job board"]
        N --> O["Cheapest way to read it<br/>source-validator: API, page, browser"]
        O --> P["Record the source and its script"]
        S["Repair the scripts<br/>that stopped reading"] --> P
        P --> T(["Read by the next sweep"])
    end

    SWEEP -- "queued roles" --> APPLY
    L -. "optional: the company's recruiters" .-> M
```

## What it can do

Each row is a flow: say it the way you would, and the skill runs every step of it.

### Find jobs

| You can | Ask like | Skill |
|---|---|---|
| Screen a posting you found (LinkedIn post, careers page, ATS link): duplicates, fit against your rules, route | paste the link | [`job-intake`](skills/job-intake/SKILL.md) |
| Sweep every job source for new roles since the last run, with a report from the first minute | "run the job search" | [`job-sweep`](skills/job-sweep/SKILL.md) |
| Add a site as a source: the cheapest way to read it (public API, then page, then browser), with a script | "add this source" | [`source-check`](skills/source-check/SKILL.md) |
| Re-check the sources and repair the scripts that stopped reading | "repair the scripts" | [`source-check`](skills/source-check/SKILL.md) |
| Discover new sources through the companies your LinkedIn recruiters worked at | "find new sources" | [`source-discovery`](skills/source-discovery/SKILL.md) |

### Apply

| You can | Ask like | Skill |
|---|---|---|
| Fill a form on 25+ ATS platforms (Greenhouse, Lever, Ashby, Workday, Gupy…) or a company's own form; you click submit, or it does when you delegate it | "apply to this one" | [`ats-apply`](skills/ats-apply/SKILL.md) |
| Apply by email with your CV attached | "apply by email" | [`application-email`](skills/application-email/SKILL.md) |
| Apply to the roles a sweep queued (queue folder or command), one after another | "apply to the sweep's roles" | [`job-apply`](skills/job-apply/SKILL.md) |
| Easy Apply on LinkedIn, when your rules allow it | routed by `job-intake` | [`ats-apply`](skills/ats-apply/SKILL.md) |

The form mechanics per platform live in the [playbooks](skills/ats-apply/playbooks/).

### Review your CV and LinkedIn

| You can | Ask like | Skill |
|---|---|---|
| Get a cold recruiter's read of your LinkedIn, CV or message templates: score, red flags, claims that would be questioned | "review my LinkedIn", "would a recruiter answer this?" | [`blind-review`](skills/blind-review/SKILL.md) |
| Turn that read into a plan: score now and after, fixes by impact with ready-to-paste text, backed by your facts | part of the review | [`blind-review`](skills/blind-review/SKILL.md) |

It runs **without a profile**: give the target role, the LinkedIn URL and the CV in the chat.
It suggests changes; it never edits your LinkedIn or CV.
[Guide](https://github.com/Kings-Products/KingsCareer/wiki/Blind-review).

### CV and profiles

| You can | Ask like | Skill |
|---|---|---|
| Get a CV tailored to each posting (only facts you have), with keyword coverage before and after | part of applying, when your profile asks for it | [`ats-apply`](skills/ats-apply/SKILL.md) |
| Fill or update your profile on talent platforms (Revelo, Turing, Arc, Welcome to the Jungle…) | "fill my profile on X" | [`platform-profile`](skills/platform-profile/SKILL.md) |

### LinkedIn

| You can | Ask like | Skill |
|---|---|---|
| Send invitations with a note within a weekly budget, and queue the rest | "connect with these" | [`linkedin-outreach`](skills/linkedin-outreach/SKILL.md) |
| Send a DM to a connection | "send the DM to" | [`linkedin-outreach`](skills/linkedin-outreach/SKILL.md) |
| Withdraw old pending invitations | "clean up sent invitations" | [`linkedin-outreach`](skills/linkedin-outreach/SKILL.md) |
| Read LinkedIn job searches and the feed for roles | sources of the sweep | [`job-sweep`](skills/job-sweep/SKILL.md) |

### Email and replies

| You can | Ask like | Skill |
|---|---|---|
| Sort the inbox: rejections, confirmations, interview and test invitations with deadlines | "check my email" | [`inbox-triage`](skills/inbox-triage/SKILL.md) |
| Draft a reply to a recruiter (LinkedIn, email, WhatsApp); sent only after your yes | "X replied, prepare an answer" | [`reply-drafter`](skills/reply-drafter/SKILL.md) |

### Interviews and processes

| You can | Ask like | Skill |
|---|---|---|
| Prepare for a test, AI screening, recorded answer or interview: topics, STAR stories, scripts | "prepare me for" | [`interview-prep`](skills/interview-prep/SKILL.md) |
| Keep each selection process page current from the transcript and the mail thread | "the interview is over" | [`process-log`](skills/process-log/SKILL.md) |

### Keep a record

| You can | Ask like | Skill |
|---|---|---|
| Save postings and applications to Notion (shareable opportunity page, private application page) | "save this job to Notion" | [`opportunity-log`](skills/opportunity-log/SKILL.md) |
| Keep the whole pipeline in markdown files instead | your profile's choice | [`pipeline-keeper`](agents/pipeline-keeper.md) |
| Check that the roles you recorded as open still are, closing only with evidence | a weekly schedule | [`opportunity-log`](skills/opportunity-log/SKILL.md) · [`schedules/opportunity-status.md`](schedules/opportunity-status.md) |
| Run any of the above on a schedule (daily sweep, applications, inbox, status check) | — | [`schedules/`](schedules/README.md) |

## What it needs

The core is the plugin, a browser and a folder of markdown files. Everything else is optional —
skip it and the plugin keeps working; only that part changes.

| Piece | Status | Turns on | Without it |
|---|---|---|---|
| Claude Code + this plugin | **Core** | Everything | — |
| Chrome + the Claude in Chrome extension | **Core** | Forms, LinkedIn, browser-only sources, platform profiles | Only what scripts and email can do |
| Your profile folder (`CAREER_PROFILE`) | **Core** | Your facts, rules, texts, sources and pipeline | Only `blind-review` runs, with everything given in the chat |
| `python3` 3.9+ and `curl` | Optional | Postings and sources read by script — fast, no model | The browser reads instead; sweeps cost more |
| Notion connector + `kings-general` ([`KingsAI`](https://github.com/Kings-Platform/KingsAI)) | Optional | The Notion pipeline and run reports | Markdown pipeline and a markdown report |
| Notion CLI (`ntn`), logged in | Optional | The Notion scripts of a sweep, and the hook's copy of texts and rules kept in Notion | Only the Notion pipeline with scripts; markdown profiles never call it |
| Gmail connector (read) | Optional | Inbox triage, recruiter threads | You tell Claude what arrived |
| A send command that attaches a file (e.g. `kings mail send`) | Optional | Email applications sent with the CV | The message is handed to you, ready to send |
| The `kings` CLI ([`KingsScript`](https://github.com/Kings-Platform/KingsScript)) | Optional | Scheduled runs; a line per skill and script run in its daily log | Nothing changes: no log is written |
| Playwright | Optional | Sources only a rendered page shows, read by script | A browser agent reads them |

The scripts are standard library only and run with `python3 -I`. The one exception is the optional Notion scripts, which call `ntn`.

## Install

```bash
# Add the marketplace and install the plugin
claude plugin marketplace add Kings-Products/KingsCareer
claude plugin install kings-career@kings-career

# Copy the profile template to the default location, then fill it
mkdir -p ~/.kings-ai
cp -r "$(ls -d ~/.claude/plugins/cache/*/kings-career/*/profile-template | sort -V | tail -1)" ~/.kings-ai/career
```

The `*` after `cache/` is the marketplace name, so the command works whichever marketplace the plugin came from.

### Upgrading from 1.3.0

The catalog no longer names job sites besides LinkedIn. A profile made with 1.3.0 may still list catalog
sources (Himalayas, regional boards…) under "Catalog sources in use": the next sweep hands each of those rows to
`source-check`, which finds a method of its own for it, and the report lists them. Nothing is dropped silently.

### Where the profile is

The plugin looks for the profile folder in this order, and the first match wins:

1. The `CAREER_PROFILE` environment variable. Export it for anything that runs outside a session, such as a cron job.
2. A line `CAREER_PROFILE: <path>` in the project's `CLAUDE.md` or `AGENTS.md`, then in `~/.claude/CLAUDE.md`.
3. The default, `~/.kings-ai/career`.

The value is the profile folder or its index, `<path>/README.md`; both mean the same folder. A skill
that finds an empty setting asks once and writes the answer back. The full path, with a
typical day, scheduling and permissions: [Getting started](https://github.com/Kings-Products/KingsCareer/wiki/Getting-started).

## Permissions

What to allow so nothing is blocked mid-run (browser, Notion, mail, scripts, scheduled runs, and what no
permission unlocks): [`docs/permissions.md`](docs/permissions.md).

## How it works

| Piece | What it does |
|---|---|
| [`profile-template/`](profile-template/README.md) | The contract every skill reads: settings, rules, facts, answers, texts, sources, pipeline |
| Pre-setup ([`hooks/pre_setup.py`](hooks/pre_setup.py)) | Before any skill starts: with texts and rules in Notion (needs `ntn`), copies them to `<profile>/.cache/` so a flow reads one file; without them, nothing — the flows read the profile's markdown. A failed copy is not retried for a few minutes |
| Reports | A sweep opens its report before reading anything and updates it after each step — in the profile's tool (a Notion page) or in markdown, never both |
| Scripted sources ([contract](skills/job-sweep/script-contract.md)) | Sources with a script are read first by [`sources_run.py`](skills/job-sweep/scripts/sources_run.py), with no model; a script that only works on the second try is reported with its first error |
| [Sources catalog](skills/job-sweep/sources-catalog.md) | The LinkedIn source (instructions and script) and how to read a job board by hiring platform; every other source is your own |
| [Sweep pipeline order](skills/job-sweep/pipeline-order.md) | The steps of a scripted sweep, what each leaves on disk, how a stopped run resumes |
| [CV match](skills/ats-apply/match-report.md) | A keyword match of a CV against a posting with no model, using the vocabulary in your profile; its report is what the CV agents read |
| [LinkedIn pause](lib/linkedin_pause.py) | A file with the date, written at the first LinkedIn warning: every skill that reads or sends on LinkedIn checks it first, so the rest of the day leaves LinkedIn alone |

## Agents

The skills hand the heavy work to agents with narrow tools:

| Agent | Model | What it does |
|---|---|---|
| [`job-screener`](agents/job-screener.md) | Sonnet | Reads a posting and returns a structured card; read-only browser |
| [`source-sweeper`](agents/source-sweeper.md) | Sonnet | Reads a group of sources, confirms each role is open, returns cards |
| [`sweep-verifier`](agents/sweep-verifier.md) | Sonnet | Decides from the posting's text whether a sweep card is a role the pipeline already has; names the employer |
| [`posting-briefer`](agents/posting-briefer.md) | Haiku | Follows a new sweep card to the page where one really applies, checks that origin against the pipeline and writes the card's briefing from it |
| [`source-validator`](agents/source-validator.md) | Sonnet | Finds and tests the cheapest way to read one source |
| [`linkedin-reader`](agents/linkedin-reader.md) | Sonnet | Reads LinkedIn pages for `source-discovery`, read-only |
| [`form-filler`](agents/form-filler.md) | Session | Fills one ATS form and stops before submit |
| [`profile-filler`](agents/profile-filler.md) | Sonnet | Fills one platform's profile editor, saves and reads back |
| [`answer-writer`](agents/answer-writer.md) | Opus | Writes a form's new open answers in your voice, only with facts you have |
| [`cv-tailor`](agents/cv-tailor.md) | Sonnet | Tailors the CV to one posting, only with facts you have |
| [`cv-match-reviewer`](agents/cv-match-reviewer.md) | Haiku | Final keyword check of a tailored CV |
| [`blind-reviewer`](agents/blind-reviewer.md) | Opus | Reviews a profile, CV or message as a stranger recruiter |
| [`profile-coach`](agents/profile-coach.md) | Opus | Turns the reviews into fixes backed by your facts |
| [`opportunity-analyst`](agents/opportunity-analyst.md) | Sonnet | Decides a posting's values and writes its opportunity page |
| [`opportunity-writer`](agents/opportunity-writer.md) | Haiku | Writes the private application page |
| [`process-analyst`](agents/process-analyst.md) | Sonnet | Updates one selection process from transcript and mail |
| [`history-keeper`](agents/history-keeper.md) | Haiku | Adds dated rows to a page's history table |
| [`pipeline-keeper`](agents/pipeline-keeper.md) | Haiku | The only writer of the markdown pipeline |

## What it never does

- Log in, type a password, create an account or solve a CAPTCHA — it pre-fills sign-ups and hands
  you the rest
- Send a message, reply or application you didn't approve (or delegate in your profile's rules)
- Claim a skill or fact that isn't in your profile
- Take a test or an interview in your place
- Get around a site's login, paywall or bot challenge

## Risks

The plugin works through your logged-in browser and runs code on your machine. Know what that means:

- **LinkedIn can restrict your account.** Automating invitations, messages or page reads goes against
  LinkedIn's terms of use; it limits or restricts accounts that do it, and this plugin uses the web app
  and an internal API with your session. Weekly caps and the pause file (the first LinkedIn warning stops every LinkedIn step for the day) reduce the chance, they don't remove it.
- **Reading a profile counts as a visit.** The person sees it. `linkedin-outreach` avoids opening profiles;
  `source-discovery` reads recruiters' profiles in batches, so it is off until your rules turn it on.
- **Other sites have terms of use too.** Scraping, auto-filling forms or creating sign-ups can break
  them. A site may block your IP or your account; you answer for what runs in your name.
- **Source scripts run with your access.** A script written from a web page is code. The runner executes
  it only after you approved its exact content (`sources_run.py pending`, `show`, `approve`), and a
  changed script waits for you again. That protects against code nobody read; it is not a sandbox: an
  approved script can read your files and use your network and your sessions. With a Notion sources
  database, anyone who can edit it can write a script, so approve only what you read. Scheduled runs
  never approve, unless your rules set it to `automatic`, which approves every script in the scripts folder,
  including the ones pulled from a Notion database someone else can edit: use it only when you are the only one
  who edits it. The permission rules of scheduled runs are in [`docs/permissions.md`](docs/permissions.md).
- **Pre-filled forms and sent messages are real.** Read the rules that make the plugin ask first, and
  keep them.

## CI and releases

- One workflow, `pr.yml`, runs on a pull request: `Verify` (title check, `claude plugin validate --strict`, lint, unit tests, workflow audit), then `Eval`, then `Result`, the only required check. After it, `Self-update` merges a PR of the Kings Agent that only touches `.github/` and asks for no release. A draft PR runs nothing; marking it ready for review starts the run. The PR title carries the release type (`[MINOR] Title`, `MAJOR|MINOR|PATCH|NONE`, or the `no-version` label).
- On merge to `main`, the plugin gets a release, tagged `x.y.z-<suffix>` (e.g. `1.0.1-career`); one bot commit writes the `plugin.json` versions and `RELEASES.md`.
- The plugin eval runs inside `pr.yml` when the PR changes the plugin's files (skills, agents, hooks, lib, the profile template, schedules, evals, the manifest). It spends Claude subscription quota. `eval.yml` runs it by hand, on its own.
- Wiki changes ship with the PR: commit them to the wiki branch `pr-<PR number>` (`KingsCareer.wiki.git`), never straight to `master`; `wiki-sync` merges it into the wiki and deletes it when the PR merges.
