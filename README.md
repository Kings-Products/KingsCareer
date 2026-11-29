# kings-career

Job search as an **operation**: a posting link comes in, a screened, applied and recorded
result comes out, with the human only where the human is needed.

Everything personal lives **outside** the plugin, in the candidate's profile, found through the
named path `CAREER_PROFILE` (default `~/.kings-ai/career/README.md`). The plugin holds the
procedures; the profile holds the facts, the rules, the texts and the pipeline.

Flow, autonomy, requirements and setup: [wiki](https://github.com/Kings-Platform/KingsAI/wiki/kings-career).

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
| [`job-sweep`](skills/job-sweep/SKILL.md) | Skill | Sweeps the profile's job sources (aggregators, lists, talent platforms, company boards, ATS-domain search), keeps what is open, new and fits; the public sources ship in a [catalog](skills/job-sweep/sources-catalog.md) |
| [`job-apply`](skills/job-apply/SKILL.md) | Skill | Applies to the roles a sweep queued, one at a time: checks each is still new and open, sends through the right route, leaves for you only what needs you, reports sent / waiting / blocked |
| [`source-check`](skills/source-check/SKILL.md) | Skill | Validates a job source before it enters the sweep (and re-validates the ones on the browser): API or feed first, plain HTML next, the browser last; records the source with the tested method |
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
| [`pipeline-keeper`](agents/pipeline-keeper.md) | Agent | The only writer of the markdown pipeline (outreach, queue; applications when not in Notion): one row per action |
| [`opportunity-analyst`](agents/opportunity-analyst.md) | Agent | Sonnet. Reads a posting and its application record, decides every Notion value and writes the opportunity page → a plan file |
| [`opportunity-writer`](agents/opportunity-writer.md) | Agent | Haiku. From the plan: the private application page, linked to the opportunity |
| [`process-analyst`](agents/process-analyst.md) | Agent | Sonnet. One process: reads application, transcript and mail; writes properties, overview, contacts → plan |
| [`history-keeper`](agents/history-keeper.md) | Agent | Haiku. Adds dated rows to a page's history table, newest first, no duplicates |

## The profile

The contract every skill depends on. The template ships here:
[`profile-template/`](profile-template/README.md) — copy it to where `CAREER_PROFILE` points
and fill it. Skills **read** the profile and **never** copy its content into themselves: a rule
lives in one place.

### Getting started

1. Copy [`profile-template/`](profile-template/) to where `CAREER_PROFILE` points (default
   `~/.kings-ai/career/`). It is private: keep it out of any public repo.
2. Fill `facts.md`, `answers.md` and the texts in `templates/` (the example files show the shape).
3. Fill the index's **Settings**, `rules.md` and the search part of `sources.md`. Anything left
   empty is asked the first time a skill needs it, and the answer is written back to the profile:
   - no **send command** → `application-email` hands you the ready message to send yourself;
   - no **sources command** → `source-check` edits `sources.md` by hand;
   - no **target rule** → `job-sweep` asks what roles count before the first sweep.
4. Pipeline: `markdown table` works out of the box (`pipeline.md`). For `notion`, create the
   databases, put their ids in `notion.md` and rename its **Names** table to your property and
   section names — the agents read every name from there.
