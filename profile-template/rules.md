# Rules

<!-- The plugin's skills read this page BEFORE any action. Keep it short and explicit. -->
<!-- One rule, one line, one place: a rule written twice diverges at the first change. -->

## Presentation

How any text about you is written (email, note, DM, form answer, cover letter):

- Tone:
- Never claim:
- Don't lead with:
- Name the current employer in outreach? `yes / no`
- Relocation: `never` / `conditional` (the exact sentence is the `relocation` text in `templates/`) / `open`
- When the posting language differs from the recruiter's, write in:

## Never say

Facts the outside must not see, phrased as rules the skills can check:

-

## Targeting

What a posting must be, or must not be, for the plugin to act on it:

| Criterion | Rule |
|---|---|
| Role focus | |
| Stacks to skip | |
| Industries to skip | |
| Work mode | `remote` / `hybrid in <city>` / `relocation ok` |
| Countries that require a local permit you don't have | `apply with "sponsorship: yes"` / `skip` |
| Seniority mismatch (posting asks for more years than you have) | `apply anyway` / `ask first` / `skip` |

## Outreach

| Rule | Value |
|---|---|
| Who gets an invitation note | `tech recruiters and the person who posted a role` |
| Who never gets a message | companies or people to exclude |
| Already connected | `DM, never a second invitation` |
| A posting link always means | `apply + invite the author (nothing if already connected)` |
| Mention the posting in the note or email? | `no — the note only presents you; the role goes in the email subject` |
| Follow-up on an unanswered message | `no` / `after N days` |
| LinkedIn plan (sets the note length) | `Premium (300 characters)` / `free (200 characters)` |
| Invitation quota spent | `visit the person's profile and queue the invitation` / `just queue it` |
| Withdraw pending invitations older than | `2 months` · visit the profile first: `yes` / `no` |

## Applications

| Rule | Value |
|---|---|
| Easy Apply submitted by the AI | `yes` / `no — the user clicks` |
| Tailored CV (a copy of the master CV adjusted to each posting) | `no` / `yes: <what may change — summary, bullet order and wording, one skills line; only facts already in the CV or facts.md; the master is never changed; N pages max>` |
| Cover letter | `always when the field exists` / `only when required` / `never` |
| Companies to approve before applying (filled, left unsubmitted for you) | `none` / company names |
| New free-text answers (no answer in the bank) | `show first` / `send` |
| Optional items (video, audio) | `skip` / `leave for me` |

## Red flags — stop and show the user before sending

- Recruiter writes from a personal mailbox (Gmail, Hotmail…) for a company role
- The posting names no company, or the "disclaimer" says it represents none
- The role and the company don't match
- "Comment your email" / "DM me your resume" posts with dozens of replies
- A platform you decided not to use:

## Autonomy overrides

The plugin's defaults are in the wiki's kings-career page, "AI autonomy". Override here only what differs for you.

| Action | Your setting |
|---|---|
| Submit applications (forms and emails) without per-item approval | `yes` / `no` |
| Send invitation notes with the standard text | `yes` / `no` |
| Reply to a recruiter | `always show first` |
| Salary outside the bank in `answers.md` | `ask` |
