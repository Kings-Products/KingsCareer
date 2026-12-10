# kings-career

Job search as an **operation**: a posting link comes in, a screened, applied and recorded
result comes out, with the human only where the human is needed.

Everything personal lives **outside** the plugin, in the candidate's profile, found through the
named path `CAREER_PROFILE` (default `~/.kings-ai/career/README.md`). The plugin holds the
procedures; the profile holds the facts, the rules, the texts and the pipeline.

Flow, autonomy, requirements and setup: [wiki](https://github.com/Kings-Products/KingsCareer/wiki).

## Install

```bash
claude plugin marketplace add Kings-Products/KingsCareer
claude plugin install kings-career@kings-career
```

Nothing else is required. Notion, an e-mail send command and the `kings` CLI are optional: without them the
pipeline is a markdown file in your profile, e-mails are handed to you ready to send, and the pre-setup hook does
nothing. The Notion pipeline also uses the `notion-manage` skill of the `kings-general` plugin
([KingsAI](https://github.com/Kings-Platform/KingsAI)); install it only if you choose Notion.

## Components

| Component | Type | What it does |
|---|---|---|
| [`job-intake`](skills/job-intake/SKILL.md) | Skill | Entry point for a posting link: screens, checks the pipeline for duplicates, measures fit against the rules, picks the route |
| [`ats-apply`](skills/ats-apply/SKILL.md) | Skill | Applies through an ATS form with a [playbook per platform](skills/ats-apply/playbooks/) and the profile's answer bank |
| [`platform-profile`](skills/platform-profile/SKILL.md) | Skill | Creates or completes a profile on a talent platform (Revelo, Uplers, Welcome to the Jungle, AI-training pools…): every section resolved from the profile, imported junk removed, the final publish click left to the session |
| [`application-email`](skills/application-email/SKILL.md) | Skill | Applies by email: template, CV attached, sent through the profile's send command (or handed to you to send, without one) |
| [`linkedin-outreach`](skills/linkedin-outreach/SKILL.md) | Skill | Invitation with note or DM, from the templates, within the weekly budget |
| [`reply-drafter`](skills/reply-drafter/SKILL.md) | Skill | Drafts a reply to a recruiter in the profile's tone — sent only after approval |
| [`inbox-triage`](skills/inbox-triage/SKILL.md) | Skill | Reads recent email, classifies it, updates the pipeline |
| [`job-sweep`](skills/job-sweep/SKILL.md) | Skill | Sweeps the profile's job sources (aggregators, lists, talent platforms, company boards, ATS-domain search), keeps what is open, new and fits; the public sources ship in a [catalog](skills/job-sweep/sources-catalog.md). Sources with a script (the [contract](skills/job-sweep/script-contract.md), run by [`sources_run.py`](skills/job-sweep/scripts/sources_run.py)) are read first, with no model, when the profile keeps scripts |
| [`job-apply`](skills/job-apply/SKILL.md) | Skill | Applies to the roles a sweep queued, one at a time: checks each is still new and open, sends through the right route, leaves for you only what needs you, reports sent / waiting / blocked |
| [`source-check`](skills/source-check/SKILL.md) | Skill | Validates a job source before it enters the sweep (and re-validates the ones on the browser): API or feed first, plain HTML next, the browser last; records the source with the tested method — through the profile's [sources command](skills/source-check/sources-command.md) or on the sources page — and, when the profile keeps scripts, writes the source's script. Also repairs the scripts that stopped reading after a site changed |
| [`source-discovery`](skills/source-discovery/SKILL.md) | Skill | Finds new sources through the recruiters in the user's network: every company they worked at, deduped against a log and the sources page, website read, then handed to `source-check` |
| [`interview-prep`](skills/interview-prep/SKILL.md) | Skill | Topics, STAR stories, audio scripts — prepares, never impersonates |
| [`blind-review`](skills/blind-review/SKILL.md) | Skill | A recruiter's cold read of the LinkedIn profile, the CV and the outreach messages (templates included): score or would-reply verdict, red flags, questionable claims, fixes by impact; then an improvement plan for the profile and CV — score now → after and ready-to-paste rewrites, backed by the facts, never applied alone. Also runs without a profile: target role, LinkedIn URL and CV given in the chat ([guide](https://github.com/Kings-Platform/KingsAI/wiki/blind-review)) |
| [`opportunity-log`](skills/opportunity-log/SKILL.md) | Skill | Saves postings and applications to the profile's Notion pipeline; fetches the posting's literal text with [`fetch_posting.py`](skills/opportunity-log/scripts/fetch_posting.py) |
| [`process-log`](skills/process-log/SKILL.md) | Skill | Keeps each selection process page true: creates it when an interview is scheduled, then reads transcripts and recruiter mail to update phase, money, contract, overview, contacts and history |
| [`job-screener`](agents/job-screener.md) | Agent | Reads a posting and returns a structured card — read-only browser |
| [`blind-reviewer`](agents/blind-reviewer.md) | Agent | Opus. Reviews one profile, CV or message as a stranger recruiter would — knows only what is in front of it; read-only browser |
| [`profile-coach`](agents/profile-coach.md) | Agent | Opus. After the blind reviews, knowing the candidate: checks each finding against the facts, scores 0–10 now and after, and writes the fixes with the current text and a rewrite; never invents a claim |
| [`source-sweeper`](agents/source-sweeper.md) | Agent | Sonnet. Reads a group of sources, confirms each role is open through the ATS API, applies the targeting, returns cards |
| [`source-validator`](agents/source-validator.md) | Agent | Sonnet. One source: climbs the ladder ATS API → feed / embedded data → HTML → the page's own calls, tests the method with curl and counts it against the page |
| [`linkedin-reader`](agents/linkedin-reader.md) | Agent | Sonnet. Read-only LinkedIn pages for `source-discovery`: recruiter connections, every employer of a recruiter, a company's website |
| [`form-filler`](agents/form-filler.md) | Agent | Fills one ATS form from a playbook and resolved answers, stopping before the submit — the final click is `ats-apply`'s |
| [`profile-filler`](agents/profile-filler.md) | Agent | Sonnet. Maps or fills one platform's profile editor section by section, saves and reads back; never deletes or publishes |
| [`cv-tailor`](agents/cv-tailor.md) | Agent | Sonnet. Tailors the CV to one posting from the base CV's keyword report — only facts already in the master CV or the facts file; builds and re-checks the PDF |
| [`cv-match-reviewer`](agents/cv-match-reviewer.md) | Agent | Haiku. Final check of a tailored CV: each missing or near term → add (where, which fact), ignore (context only) or honest gap |
| [`pipeline-keeper`](agents/pipeline-keeper.md) | Agent | The only writer of the markdown pipeline (outreach, queue; opportunities and applications when not in Notion): one row per action |
| [`opportunity-analyst`](agents/opportunity-analyst.md) | Agent | Sonnet. Reads a posting and its application record, decides every Notion value and writes the opportunity page → a plan file |
| [`opportunity-writer`](agents/opportunity-writer.md) | Agent | Haiku. From the plan: the private application page, linked to the opportunity |
| [`process-analyst`](agents/process-analyst.md) | Agent | Sonnet. One process: reads application, transcript and mail; writes properties, overview, contacts → plan |
| [`history-keeper`](agents/history-keeper.md) | Agent | Haiku. Adds dated rows to a page's history table, newest first, no duplicates |

## Which skill answers what

A request is a flow, never a list of steps to rebuild by hand in the session — a flow that lacks a
step is fixed in the flow:

| You have | Say | Runs |
|---|---|---|
| A posting link, a recruiter's message with a role | "look at this role" | `job-intake` (screen → duplicates → fit → route → record → outreach) |
| Roles you decided to apply to | "apply to these" / the sweep's queue | `job-intake` per link, or `job-apply` over the queue |
| A job site, a company's careers page | "add this source" | `source-check` |
| Recruiters, a list of companies | "find new sources" | `source-discovery` → `source-check` |
| Nothing — it's morning | "run the job search" | `job-sweep` (scripted sources first, then the agents) |
| A recruiter wrote | "X replied, prepare an answer" | `reply-drafter` |
| Email piled up | "check my email" | `inbox-triage` |

## The profile

The contract every skill depends on. The template ships here:
[`profile-template/`](profile-template/README.md) — copy it to where `CAREER_PROFILE` points
and fill it. Skills **read** the profile and **never** copy its content into themselves: a rule
lives in one place.

**Resolving `CAREER_PROFILE`.** Map the name with one line in your own `CLAUDE.md`
(for example `CAREER_PROFILE: ~/career/README.md`). When nothing maps the name, they use the default
`~/.kings-ai/career/README.md` if that file exists — and say so in one line; when it doesn't exist
either, they stop and ask. No skill ever guesses another location.

### Pre-setup

A `PreToolUse` hook on the `Skill` tool (`hooks/hooks.json`) runs `kings pre-setup --hook` before any skill of this plugin starts. The command is the profile's own: it runs the registered setup steps (today, copying the texts, answers and rules to a local folder so a flow reads one file instead of looking each item up) and refreshes them when they are older than a TTL. A new preparation is a new step in that command, not a new line in a skill. Without `kings` installed the hook does nothing and the flows read each source directly.

### Getting started

1. Copy [`profile-template/`](profile-template/) to where `CAREER_PROFILE` points (default
   `~/.kings-ai/career/`). It is private: keep it out of any public repo. The template is also in the
   installed plugin's cache (`~/.claude/plugins/cache/<marketplace>/kings-career/<version>/profile-template/`), so no clone is needed.
2. Fill `facts.md`, `answers.md` and the texts in `templates/` (the example files show the shape;
   every value written as `e.g. …` is an example to replace).
3. Fill the index's **Settings**, `rules.md` and the search part of `sources.md`. Anything left
   empty is asked the first time a skill needs it, and the answer is written back to the profile:
   - no **send command** → `application-email` hands you the ready message to send yourself;
   - no **sources command** → `source-check` edits `sources.md` by hand;
   - no **target rule** → `job-intake` and `job-sweep` ask what roles count before the first run;
   - no **Scripted sources** → every source is read by an agent (set it to the plugin's runner and a
     scripts folder to read scripted sources with no model — [contract](skills/job-sweep/script-contract.md));
   - no **Playwright** installed → nothing changes: the sources that need a rendered page are read by
     the browser agent. It is [optional](skills/job-sweep/script-contract.md#playwright-is-optional),
     and no skill installs it.
4. Pipeline: `markdown table` works out of the box (`pipeline.md`: opportunities, applications,
   outreach, queue). For `notion`, create the databases with the checklist in `notion.md`, put their
   ids there and rename its **Names** table to your property and section names — the agents read
   every name from there.
5. Routine: the [`schedules/`](schedules/README.md) folder has generic prompts for the daily sweep,
   the applications after it, the source queue and a morning brief, with the ways to schedule them
   and the permissions an unattended run needs.

### Defaults the profile can override

Behaviour every skill applies unless `rules.md` → Autonomy says otherwise (the two ethical lines —
replies always shown first, tests never taken by the AI — can't be overridden):

- A text shown for review is **approved, not sent**: the skill asks "send?" and waits for an explicit
  yes; after any change the whole text is shown again, never only the edited part.
- A reply or follow-up to a recruiter goes **without the CV** unless they asked or the user says so.
- A "tell us about yourself" / cover-letter field takes the **cover letter tailored to the posting**,
  not a new free-text question; only what the letter and the answer bank don't cover is new.
- A sign-up form is **pre-filled** (name, email, country, phone); the password, the terms, the
  create-account click and the e-mail confirmation stay with the user.
- Written figures from the company (a posting, a message, an e-mail) beat hedged spoken ones.
- Before an item is listed as "waiting for you", its live state is checked (the tab, the thread,
  the record); a sweep's source state is read from the live store, not a stale mirror.
- A source switched off always says why; a CAPTCHA leaves the tab for the user and records the source
  off with that reason — it is never solved.
- A browser domain the extension refuses is the user's to allow (`ClaudeInChromeDomain(<host>)`),
  unless the rules let the AI add it and go on.
- Scripts may use the anonymous tokens a site hands every visitor, read fresh on each run; a login
  cookie only from the OS keychain, never written in a script.

## Python

The scripts (`fetch_posting.py`, `ats_list.py`, `sources_run.py`, `mode_level.py`,
`discovery_log.py`) are **standard library only**, run with `python3 -I` and fetch through `curl`,
so there is nothing to install beyond `python3` **3.9 or newer** — the version the macOS Command
Line Tools ship (`xcode-select --install`) is enough. Without Python the agents do the same work
through the browser at a higher cost, except `source-discovery`, which needs its log script. The
per-feature table is in the wiki's getting-started page.
