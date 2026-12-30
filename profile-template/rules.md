# Rules

<!-- The plugin's skills read this page BEFORE any action. Keep it short and explicit. -->
<!-- One rule, one line, one place: a rule written twice diverges at the first change. -->

## Presentation

How any text about you is written (email, note, DM, form answer, cover letter):

- Tone:
- Never claim:
- Don't lead with:
- Name the current employer in outreach? e.g. `yes` / `no`
- Relocation: e.g. `never` / `conditional` (the exact sentence is the `relocation` text in `templates/`) / `open`
- When the posting language differs from the recruiter's, write in:

## Never say

Facts the outside must not see, phrased as rules the skills can check:

-

## Targeting

What a posting must be, or must not be, for the plugin to act on it:

| Criterion | Rule |
|---|---|
| Role focus | e.g. `backend engineering (Python, Go); roles where backend is the core`; or `intensive care nursing` — empty → `job-intake` and `job-sweep` ask you and write the answer here |
| Specialties to skip | e.g. `frontend-only roles`; or `pediatrics` |
| Industries to skip | |
| Work mode | e.g. `remote` / `hybrid in <city>` / `relocation ok` |
| Countries that require a local permit you don't have | e.g. `apply with "sponsorship: yes"` / `skip` |
| Seniority mismatch (posting asks for more years than you have) | e.g. `apply anyway` / `ask first` / `skip` |

Read by the Notion scripts (`skills/job-sweep/scripts/target_rule.py`) to filter cards with no model.
A row left empty, or starting with `e.g.`, is not set; with no `Target terms` no title is filtered.
Terms are comma-separated whole words, case-insensitive. They fit any profession: the examples show a software one and,
after it, another.
After a change of the terms, of Role focus, the specialties to skip, the industries to skip, the work mode, the
countries that require a permit or seniority above, of the Target rule, the search terms or the text of Search
(`sources.md`) or of the Target roles (the index), the next sweep looks back the Freshness window and
the postings dropped as `not-target` are judged again (not for the search terms alone); there is nothing to delete.
Except when you change it while updating the plugin, before the new version's first sweep: then delete the
`not-target` rows of `rejected.md` and ask for a sweep of the last 60 days (or your Freshness).

| Script setting | Value |
|---|---|
| Target terms (words that make a title your target) | e.g. `ios`, `swift`, `swiftui`; or `intensive care`, `icu` |
| Other-stack terms (a title with one and no target term is dropped) | e.g. `android`, `kotlin`, `flutter`; or `pediatrics`, `oncology` |
| Excluded terms (a title with one is dropped even with a target term) | e.g. `flutter`, `react native`; or `travel nurse` |
| Excluded title words (optional: the same, read in the title only; for common words that a good description may also carry) | e.g. `manager`, `sales`, `support`; or `assistant`, `supervisor` |
| Check-the-description terms (optional: a title with one and no target, other-stack or excluded term is kept only if its description names a target term; needs Target terms) | e.g. `mobile`; or `nurse` |
| Ambiguous terms (an upper-case term that counts only with one of these words) | e.g. `SWIFT: ios, iphone, mobile, app` |
| Summary language (the cards' overview and restriction lines) | e.g. `English` |
| Country aliases (spellings folded into one Country option) | e.g. `USA, US -> United States; UK -> United Kingdom` |

In a Notion pipeline, a target title found on a company's own site is read even with an excluded word ("ICU Nurse,
Management Team"): whoever reads the posting decides. Job boards bring far more titles, so there the word alone drops it.

With **Check-the-description terms**:

- It costs: each marked posting is read, and one the script can't settle takes one briefer. There is no cap.
- A word used in other jobs too (`mobile`: "Mobile Crane Operator") brings them in to be read. Put what tells them
  apart in **Excluded title words** (`crane`, `mechanic`); the run keeps a list of what that drops.
- The sweep searches those words after your main terms. A large board is searched by one term only.

## Outreach

| Rule | Value |
|---|---|
| Who gets an invitation note | e.g. `recruiters and the person who posted a role` |
| Who never gets a message | companies or people to exclude |
| Already connected | e.g. `DM, never a second invitation` |
| Invitation to someone already talking to you (their message, an open thread) | `no note` (default) / a short line of your own, e.g. `Hi <name>, sending an invite to keep in touch` — the standard note is for cold invitations only |
| A posting link always means | e.g. `apply + invite the author (nothing if already connected)` — `job-intake` and `job-apply` run this step after every application |
| Mention the posting in the note or email? | e.g. `no — the note only presents you; the role goes in the email subject` — empty → `no` |
| Follow-up on an unanswered message | e.g. `no` / `after N days` |
| LinkedIn plan (sets the note length) | e.g. `Premium (300 characters)` / `free (200 characters)` |
| Invitation quota spent | e.g. `visit the person's profile and queue the invitation` / `just queue it` |
| Withdraw pending invitations older than | e.g. `2 months` · visit the profile first: `yes` / `no` |

## Discovery

| Rule | Value |
|---|---|
| Read LinkedIn profiles to discover sources (`source-discovery`) | `no` (default) / `yes` — each profile read counts as a visit and automated reading can restrict the account; empty → the skill asks once and writes the answer here |
| Approve new and changed source scripts | `ask` (default: each one waits for your yes, scheduled runs leave it pending) / `automatic` — scripts an agent writes are tested, approved and run without asking, scheduled runs included. It means code written from web pages runs with your access, with nobody reading it first. It also means that after every pull **every** script in the scripts folder is approved, including the ones pulled from a Notion database someone else can edit: use it only when you are the only one who edits that database |
| Respect robots.txt (`source-check`, scripts) | `no` (default) / `yes` — `no` or empty: robots.txt is advisory, never a reason to skip a source; `yes`: a path it disallows for `*` is not read and the source is recorded off as `robots` |
| Recruiters per discovery batch | `20` (default; the skill reads at most this many when the rule above is `yes`) |
| Pace of LinkedIn reading | `45 seconds between pages, 4 minutes between companies` (default) — for reading recruiters and company pages, one page at a time; the second number is the wait between two companies whose recruiters are searched. A sweep's job search has its own pace. Faster can make LinkedIn sign you out or restrict the account |
| After each application, find the company's recruiters and hand their employers to `source-discovery` (`job-apply` §4c) | `no` (default) / `yes` — only works when the first rule above is `yes`; empty → `no` |

## Applications

| Rule | Value |
|---|---|
| Easy Apply submitted by the AI | e.g. `yes` / `no — the user clicks` |
| Tailored CV (a copy of your CV texts, or of your own builder's master CV, adjusted to each posting) | e.g. `no` / `yes: <what may change — summary, bullet order and wording, one skills line; only facts already in the CV or facts.md; the master is never changed; N pages max>` |
| Cover letter | e.g. `always when the field exists` / `only when required` / `never` |
| Companies to approve before applying (filled, left unsubmitted for you) | e.g. `none` / company names |
| New free-text answers (no answer in the bank) | e.g. `show first` / `send` — a "tell us about yourself" / cover-letter field is not a new answer: it takes your `cover-letter` text tailored to the posting |
| Optional items (video, audio) | e.g. `skip` / `leave for me` |
| CVs to attach when the recruiter writes in a different language from the posting | e.g. `both` / `the posting's language only` — empty → the posting's language only |

## Red flags — stop and show the user before sending

- Recruiter writes from a personal mailbox (Gmail, Hotmail…) for a company role
- The posting names no company, or the "disclaimer" says it represents none
- The role and the company don't match
- "Comment your email" / "DM me your resume" posts with dozens of replies
- A platform you decided not to use:

## Autonomy overrides

The plugin's defaults are in the guide [What stays with you](https://github.com/Kings-Products/KingsCareer/wiki/Autonomy). Override
here only what differs for you.

| Action | Your setting |
|---|---|
| Submit applications (forms and emails) without per-item approval | e.g. `yes` / `no` |
| Send invitation notes with the standard text | e.g. `yes` / `no` |
| Reply to a recruiter | `always show first` (fixed) — and sent only after you say "send": liking the text is not a go |
| Attach the CV to a reply or follow-up | e.g. `only when asked` (default) / `always` |
| Pre-fill a sign-up form (name, email, country, phone — never the password, the terms or the create click) | e.g. `yes` (default) / `no — ask first` |
| Allow a browser domain the extension refuses (`ClaudeInChromeDomain(<host>)` in the Claude Code settings) | e.g. `ask me` (default) / `add it and go on` |
| Salary outside the bank in `answers.md` | `ask` |
