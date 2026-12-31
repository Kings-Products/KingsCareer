---
name: ats-apply
description: Applies to a role through its application form (Greenhouse, Lever, Ashby, Workday, Workable, SmartRecruiters, InHire, Gupy, Zoho Recruit, SuccessFactors, Oracle Cloud, or a company's own form). Use when job-intake routes to a form, or when the user says "apply to this one", "fill the form", "submit my application". Also builds the CV from the profile's texts, with no application ("build my CV", "monta meu currículo"). Resolves every answer from the profile first, hands the form to the form-filler agent with the platform playbook, and records the result. Stops for what only the user can do — account, login, CAPTCHA, document numbers, unanswered questions.
---

# ATS apply

The form is filled by the `form-filler` agent, from a **playbook per platform** and the
profile's **answer bank**. This skill resolves everything the agent will need, so the agent
never has to decide.

## Build the CV — asked on its own

"Build my CV", "monta meu currículo", "update my CV": no posting, no form and no tailoring, so skip the rest of this skill except where a step
here names it.

1. Read the profile index (`CAREER_PROFILE`, as in §2) and run `python3 -I <plugin>/lib/requirements.py cv-build`
   (exit 1 → step 2; "could not check" or a script that cannot run → as in §2). A **Tailored CV build** command of its own → that builder.
2. **No CV texts** → say what is needed: name, contacts,
   each job with its dates, place, role, company and what was done, education, skills, and the languages wanted. The
   texts go in `cv/texts.md` (copy the plugin's `profile-template/cv/texts.md`, which explains the format; set CV
   texts in the index). Offer to fill it from a CV or LinkedIn text they give you, with only what it says, and show
   it for approval.
3. **Texts present** → `python3 -I <plugin>/skills/ats-apply/scripts/cv_build.py --from <texts> --out <profile>/cv/out`
   (`--page <id>` for Notion), plus the index's **CV build options**. Show the PDFs' paths, their page counts and every
   warning the build printed; exit codes are in §2b.

## 1. Identify the platform

From the application URL:

| URL contains | Playbook |
|---|---|
| `greenhouse.io` (board or `/embed/job_app`) | [greenhouse](playbooks/greenhouse.md) |
| `lever.co` | [lever](playbooks/lever.md) |
| `ashbyhq.com` | [ashby](playbooks/ashby.md) |
| `myworkdayjobs.com` | [workday](playbooks/workday.md) |
| `workable.com` | [workable](playbooks/workable.md) |
| `smartrecruiters.com` | [smartrecruiters](playbooks/smartrecruiters.md) |
| `inhire.app` | [inhire](playbooks/inhire.md) |
| `gupy.io` | [gupy](playbooks/gupy.md) |
| `zohorecruit.com` | [zoho-recruit](playbooks/zoho-recruit.md) |
| `tracker-rms.com` | [tracker-rms](playbooks/tracker-rms.md) |
| `successfactors` | [successfactors](playbooks/successfactors.md) |
| `oraclecloud.com` | [oracle-cloud](playbooks/oracle-cloud.md) |
| `keka.com/careers` | [keka](playbooks/keka.md) |
| `csod.com` (Cornerstone) | [cornerstone](playbooks/cornerstone.md) |
| `comeet.com/jobs` / `comeet.co` | [comeet](playbooks/comeet.md) |
| `jobs.personio.com` / `jobs.personio.de` | [personio](playbooks/personio.md) |
| `jobs.quickin.io` | [quickin](playbooks/quickin.md) |
| `/apply?jobSeqNo=` on a careers site (Phenom) | [phenom](playbooks/phenom.md) |
| `icims.com` | [icims](playbooks/icims.md) |
| `/careers/apply?pid=` on `explore.jobs.*` / `careers.*` (Eightfold) | [eightfold](playbooks/eightfold.md) |
| `*.homerun.co` | [homerun](playbooks/homerun.md) |
| `wellfound.com/jobs` | [wellfound](playbooks/wellfound.md) |
| `people-ksa.com` | [people-ksa](playbooks/people-ksa.md) |
| `docs.google.com/forms` / `forms.gle` | [google-forms](playbooks/google-forms.md) |
| `linkedin.com/jobs/view` with Easy Apply (only when the profile's rules allow it) | [linkedin-easy-apply](playbooks/linkedin-easy-apply.md) |
| anything else | the profile's **site notes** (`Site notes` in the index) for that site, if any, plus [generic](playbooks/generic.md) |

A company careers page often **embeds** one of these; the playbook says how to reach the real
form. Pass the agent both sources when they exist: the plugin playbook for the platform and the
profile's site notes for that specific site.

## 2. Resolve the answers — before the agent opens anything

**Requirements first:** `python3 -I <plugin>/lib/requirements.py ats-apply`. Exit 1 → with the user present, ask for what is
missing, write the answer where it says and go on; unattended → stop and put the list in the report. Never fill a
gap with a guess or a default. An item under "could not check" → look for it in the profile yourself; not there → it
is missing. The script cannot run (denied, no `python3`, an exit 2 other than a missing profile) → check the same
items by reading the profile, and go on.

Optional items about personal questions (employment and restrictions, voluntary) → with the person present, ask them
once; unattended → list them in the report and go on. Old pre-filled answers: *Voluntary and personal questions*, §3.

1. `CAREER_PROFILE` (the named path; unmapped → `~/.kings-ai/career/README.md` when it exists, said
   in one line; else ask) → index (CV and cover-letter paths per language), `facts.md`, `answers.md`,
   `rules.md`.
   **Pre-setup.** When the profile keeps its texts and rules in Notion (`notion.json` → `pages`), the plugin's hook copies them to `<profile>/.cache/` (`texts.md`, `application-rules.md`) before any skill starts: read the copy (`grep` the question's title in it). No such pages → read the profile's own markdown files, as always. A page in `notion.json` but no copy → run `python3 -I <plugin>/hooks/pre_setup.py` once. 
2. **The form's questions** come from the agent, never from reading the page here. The usual run
   needs no separate map: the `SUBMIT: no` call in §3 fills what the profile covers and returns the
   unmatched questions. `SUBMIT: map` (lists every field, types nothing) is optional — for a form
   worth seeing whole before anything is typed (a long Workday flow, a first form on a new site).
   Either way the answers are resolved **here**, never improvised there.
3. For each question, the first row that fits:

   | The question | Answer | Shown to the user first? |
   |---|---|---|
   | In the answer bank, or the same question in other words ("most complex project", "hardest thing you built"), and the approved answer fits as it is | The approved answer | No |
   | Presentation field: "Tell us about yourself", "Cover letter", "Why you" | The `cover-letter` text (from where `templates/README.md` says it lives), tailored to the posting: its skills and the must-haves the facts support, never a skill they don't. Follows the cover-letter rule below | No |
   | About this company or this role ("why do you want to work here?") | `answer-writer` | **Yes, always**: also when an approved answer to another company is close |
   | New: a technical question, a specific project, an opinion | `answer-writer` | **Yes** |
   | Similar to an approved one, but it asks for something else, or you are not sure it is the same | `answer-writer`, with the approved answer it resembles | **Yes**, saying which one it resembles |
   | No basis in the profile (a personal taste, an experience it doesn't have) | None | It stays pending for the user |

   Only a line of `rules.md` about open answers changes this table. "Submit without per-item approval" covers
   the final click, not a text the user hasn't read; neither does "no need to show me anything" said before the
   text exists. The form is filled, the answer is shown, and the submit waits for the ok on it.
   **`answer-writer` (Opus) writes every new text**, never this session: one call per form with all its open
   questions together, with `QUESTIONS`, `POSTING`, `FACTS`, `APPROVED` (the answer bank), `RULES` (the profile's
   tone and never-say lines, verbatim) and `LANG`. Check its `BASED ON` against the facts, then show the
   question and the whole answer. An answer the user approves goes to the answer bank, so the next
   form with that question doesn't stop.
4. Cover letter, by `rules.md` → Applications → cover letter (`always when the field exists` /
   `only when required` / `never`; empty → ask the user and write the answer there): the profile's
   PDF for a file field, the `cover-letter` text (from where `templates/README.md` says it lives)
   for a text field.
5. Autofill platforms (Workday, SuccessFactors, Lever): tell the agent which experiences and
   dates are correct, so it can fix what the parser breaks.

## 2b. Tailored CV — when the profile asks for one

Only when `rules.md` → Applications says an application sends a CV tailored to the posting, and its index
names the **CV match command** and either the **tailored CV build** or the **CV texts**
(`python3 -I <plugin>/lib/requirements.py tailored-cv` says what is missing). Save the posting's text to a
file first (`OUT/posting.txt`).

**Which builder.** A build command named in the index is used as it is, with its own source. No command but **CV
texts** → the plugin's [`scripts/cv_build.py`](scripts/cv_build.py):

- `BUILD` = `python3 -I <plugin>/skills/ats-apply/scripts/cv_build.py --from <md> --lang en --out <out>`, plus
  the index's **CV build options** (a relative path in them is read from the profile folder: pass it absolute). Put
  the posting's language in place of `en`; `<md>` and `<out>` are the two placeholders `cv-tailor` fills.
- The master CV source is the texts file. Texts in Notion (`notion: <page id>`): build the base CV with
  `--page <page id> --out OUT/base` in place of `--from`; it saves the page as `OUT/base/cv-page.md`, the source.
- The base CV is the one built from the unedited texts into `OUT/base` with the same options, so the two reports
  compare the same template.
- **Read what the builder prints.** A `warning:` about a line left out, an entry or a title is a problem in the
  texts: tell the user. Exit code 1 → the texts cannot be used, say why. 5 → a line is missing from the CV: don't
  send it. 3 or 4 → no PDF, only the HTML: the user saves it as PDF and gives you the file; skip the match on the
  PDF, and attach nothing else in its place.

**Copy before editing:** `cp` the source (the texts file, or `OUT/base/cv-page.md`) to `OUT/texts.md`, and give
that copy as `MASTER`. Only the copy is ever edited; the texts themselves never change.

1. **Base report.** Run the match command on the base CV in the posting's language →
   `OUT/match-base.md`. This is the guide, not a verdict.
2. **Tailor.** `cv-tailor` (Sonnet) with `POSTING`, `MASTER` (a fresh copy of the master CV source
   or CV texts in `OUT`, never the source itself), `FACTS`, `RULES` (the profile's tailored-CV rule, verbatim), `REPORT`, `BUILD`,
   `MATCH`, `OUT`, `LANG`. It builds the PDF and runs the match again.
3. **Review.** `cv-match-reviewer` (Haiku) with `POSTING`, `FACTS`, `CV` (the edited copy),
   `BEFORE`, `AFTER`, `OUT/review.json`. Verdict `another-round` → `cv-tailor` once more with
   `FEEDBACK` = its `add` items, then the match again; never a third round.
4. The reviewer's `gap` terms go to the application's gaps (honest-gap sentence, the record's
   gaps field) — never into the CV.
5. **Parser check.** A CV the plugin built is also matched with `--ats` on its PDF; a problem listed under
   `## ATS` is shown to the user with the report (a Summary "not found" is expected when the texts have none).

Build the tailored PDF inside a folder shared with the session (see the generic playbook, "Files"): the
browser's `file_upload` refuses any other path.

Show the user the CV's changes, the coverage before → after and the reviewer's table **with the
form draft**, before the final click. The PDF that goes into `FILES` is the tailored one.

## 3. Hand off

**Platforms whose playbook says "account required"** (Workday, Gupy, SuccessFactors, Oracle
Cloud…): an existing account → ask the user to log in and tell you when the form is open. No
account yet → open the sign-up and **pre-fill the non-secret fields** (name, surname, the application
email, country, phone) unless `rules.md` → Autonomy says to ask first; the password, the terms and
privacy checkboxes, the create-account click and the e-mail confirmation stay with the user — tell
them exactly those steps. The agent never logs in; called too early it only returns `pending: login`.

Call `form-filler` with `URL`, `PLAYBOOK`, `FACTS`, `ANSWERS` (path, the `prefilled` list, whether the person is present, and the resolved answers for
this form), `FILES`, and `SUBMIT: no`: the agent fills and verifies everything and stops with the
submit button visible. **The final click is made here, in the main session**, after reading the
agent's report — so the user's approval (the profile's autonomy, or a per-click permission
prompt) applies to that one action. An agent relayed a "submit" by the caller may refuse it, and
it should. `SUBMIT: yes` stays available for runs the user explicitly delegates end to end.

- **Never message a running agent to "click submit now".** Under Claude Code's auto mode, a bare
  submit relayed to a subagent is the action most likely to be classified as a real-world
  transaction and blocked; and once an agent is blocked, the main session must not redo the same
  action for it — it goes back to the user. Make the click here, naming the role and the user's
  request for it.
- **Unmatched questions don't need a separate map run.** With `SUBMIT: no` the agent fills
  everything the profile covers and lists the unmatched questions. Take those through §2, step 3, show only
  the ones its table says to show, type the answers here in the same tab, then submit.
- **Voluntary and personal questions** (gender, ethnicity, veteran status, disability; work authorization,
  sponsorship, non-compete, conflict of interest): an answer in the bank is used. An empty voluntary field → the
  form's "prefer not to answer" choice; with no such choice, pending. Empty work authorization, sponsorship,
  non-compete or conflict of interest → never guessed: pending for the person. A diversity rule of the profile wins
  over this for the voluntary ones. `requirements.py` lists as `prefilled` the questions still holding an answer an
  older template shipped, which the person never gave (the caller hands that list over with `ANSWERS`): with the
  person present, confirm them once and write the confirmed answer with the date (`no (confirmed 2026-01-10)`);
  unattended, authorization, sponsorship, non-compete and conflict of interest stay pending, the voluntary ones get
  "prefer not to answer" and any other counts as empty. A cell with a date or any other wording is the person's own.
- **When the profile wants the form shown first**, a comment on the draft ("looks good") approves the
  text, not the submit: ask whether to send and wait for an explicit yes; after any change, show the
  whole form draft again, never only the changed answer.

Blocked platform (the browser tool reports "permission denied" on the domain, or a CAPTCHA, or
a login): the agent returns `PENDING`. A "permission denied … on this domain" comes from Claude
Code's own per-domain list, not from the site: the user allows the domain (a
`ClaudeInChromeDomain(<host>)` rule in the settings' `permissions.allow`) — or, when `rules.md` →
Autonomy lets the AI add it, the session adds that rule itself and runs the form again. Don't retry
around a CAPTCHA or a login; tell the user what to unblock and hand over the tab with the form
filled as far as it went.

## 4. Record and learn

Where the application goes depends on the profile's pipeline format:

- `notion` → `opportunity-log` with the posting, the card and this run's answers. Something left
  for the user (`pending-user: <what>`) → a `pipeline-keeper` call with `EVENT: queue`
- markdown → `pipeline-keeper`, `EVENT: application`, channel `<platform>`, status `sent` or
  `pending-user: <what>`, external id = the confirmation or requisition id; the posting's
  Opportunities row (when `job-intake` or `job-sweep` wrote one) gets status `applied`
  (`EVENT: status`, `TABLE: opportunities`)

The agent's `notes` are kept so the next application is cheaper. They always go to the profile's
**site notes**, because the plugin folder is replaced on every update and a note written there is lost.

- **Anything specific to one site or tenant** (a company's own careers page, a job board, a
  question only that employer asks) → the site notes, under that site.
- **A reusable mechanic of an ATS family** (Greenhouse, Lever, Keka, Easy Apply…: a selector, a
  widget, a trap every tenant shares) → the site notes too, under the platform's heading, and then
  offer the user ready text for an issue or a pull request to the plugin's repository
  (`Kings-Products/KingsCareer`) so every user gets the fix: a title, the platform, what the form
  did, and the lines to add to `skills/ats-apply/playbooks/<platform>.md`. Offer it; never open it
  without the user's yes.

## Output

One line: `<Company> — <role>: sent via <platform> (<confirmation>)` or
`pending with you: <what> (tab open)`. Then the free-text answers that were written for this
form, so the user knows what was said in their name.
