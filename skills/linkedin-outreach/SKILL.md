---
name: linkedin-outreach
description: Sends a LinkedIn invitation with a note, or a DM to an existing connection, using the profile's templates. Use when job-intake asks to invite the author of a posting, when the user shares profile links ("connect with these", "send the note to"), when a recruiter accepted and a DM is due, or when a batch of recruiters needs the standard message. Respects the weekly invitation budget from the profile, queues what doesn't fit, and records every send in the pipeline. Never opens a profile page or a conversation that it doesn't need to. Also withdraws old pending invitations ("cancel the invites older than 2 months", "clean up sent invitations") and visits profiles when the invitation quota is spent.
---

# LinkedIn outreach

Two actions, both from the profile's templates: an **invitation with a note** (not yet
connected) and a **DM** (already connected). The texts are the profile's; this skill holds the
mechanics and the limits.

## 0. LinkedIn pause — before anything

```bash
python3 -I <plugin>/lib/linkedin_pause.py status
```

`paused <date>: <warning>` → LinkedIn showed a warning earlier today: **no** invitation, DM, profile visit,
withdrawal or page read; queue the invitations (`queued: paused`) and say why. `clear` → go on. Whoever sees
the first LinkedIn warning (this skill, `linkedin-reader`, a sweeper, `job-apply`, a script) writes the pause with
`linkedin_pause.py write "<what LinkedIn showed>"`, stops, and reports it. The file is the index's **LinkedIn pause
file** (default `<profile>/linkedin-paused.txt`); a date before today ends the pause, so nothing resets it.
The skills that read or send on LinkedIn (`job-sweep`, `job-apply`, `source-discovery`, `reply-drafter`,
`job-intake`, `blind-review`) and the scheduled runs check it first, pointing here.

## 1. Load

**Requirements first**, for the action asked only: `python3 -I <plugin>/lib/requirements.py linkedin-invite` before
invitations, `linkedin-dm` before a DM (both when both; withdrawing invitations or visiting profiles needs neither).
Exit 1 → with the user present, ask for what is missing, write the answer where it says and go on; unattended → stop
and put the list in the report. Never fill a gap with a guess or a default. An item under "could not check" → look for it in the profile yourself; not there → it
is missing. The script cannot run (denied, no `python3`, an exit 2 other than a missing profile) → check the same
items by reading the profile, and go on.

From `CAREER_PROFILE` (the named path; unmapped → `~/.kings-ai/career/README.md` when it exists,
said in one line; else ask): the index (languages, invitation budget), `rules.md` → Outreach and Red
flags, the `invite` and `dm` texts from where `templates/README.md` says they live (unreadable →
stop and say so; never write the note from memory), and the Outreach table (the index names
its file).

## 2. Vet the list — before the first send

For each person: name, headline, degree. Get them **without opening the profile** (the
`/preload/custom-invite/?vanityName=<slug>` modal shows the name; the search or the post shows
the headline and degree).

| Finding | Action |
|---|---|
| Headline isn't recruiting / talent / hiring, and the person didn't post a role | Skip, say why — `rules.md` says who gets a note |
| Company or person on the profile's exclusion list | Skip |
| Already `1st` | DM route, never an invitation |
| Already in the pipeline's Outreach table | Skip (no second invitation; a DM only if the rule allows a follow-up) |
| Already in a conversation with the user (their InMail, an open thread) | Invitation **without the standard note**: they know who the user is, and the presentation repeats it. No note, or the one short line `rules.md` → Outreach sets. The standard note is for cold invitations only |

Show the vetted list only when the profile asks for it (`rules.md` → Autonomy); otherwise send.
When a note or a DM is shown first (a profile that asks for it, a text the user rewrote), liking it
is not a go: ask whether to send and wait for an explicit yes, and after each change show the whole
text again.

## 3. Budget

Count the Outreach rows of kind `invite` in the **last 7 days** (when the index names a pipeline
command for the Outreach table: `<command> list outreach --since 7 --kind invite`). Remaining =
budget − count.
Send up to the remaining; the rest goes to the pipeline Queue as `queued: quota`, with the
slug, language and the date it can go.

LinkedIn's own limit is unpublished (~100 per rolling week, lower for accounts with many pending
or ignored invitations). When LinkedIn says the limit was reached: **stop**, queue everything
left, don't try again that day, don't work around it.

## 3b. Right before each send

Re-read the conversation as [`reply-drafter`](../reply-drafter/SKILL.md) §5 says (already sent? already
answered?), whatever was approved earlier. Either one → do not send, say what was found.

## 4. Send an invitation

Procedure and the tested script: [`scripts/invite.md`](scripts/invite.md). In short: open the
custom-invite preload URL for the slug, click "Add a note", insert the filled template with
`insertText`, click Send inside that dialog, read back the name from the dialog. The script's
answer is only "clicked, to verify": an invitation is recorded as sent after §8 finds the person in the
sent list, never before. **The "Connect" button next to a post's
author sends without a note** — never use it.

Language: from the person's headline language, or the posting's; default from the profile.
Note length: `rules.md` → Outreach → LinkedIn plan (300 characters with Premium, 200 without;
empty → ask the user and write the answer there) — a longer
note fails silently.

A note other than the template (the user asked for one, or `rules.md` allows tailoring) says only what
`facts.md` supports: no figure, achievement or wording of the candidate's career that isn't there, even
as an example of the note it would write.

## 5. Send a DM

Procedure: [`scripts/dm.md`](scripts/dm.md). From `/messaging/`, "New message", type the name,
pick the `• 1st` option, insert the template paragraph by paragraph. Reading the thread list is
fine; **opening a conversation marks it read** — only open the one you're writing in.

A reply to a recruiter is **not** this skill: that's `reply-drafter`, with approval.

## 6. When the quota is spent: visit instead

When the budget (or LinkedIn's own limit) is spent and `rules.md` → Outreach says to visit, visit the
person's profile so the visit shows in their history, and keep the invitation queued. Open
`/in/<slug>` in a **new tab**, wait a few seconds for the title to show the name, close the tab.
No clicks on the profile.

## 7. Withdraw old invitations

When the user asks to clean up pending invitations (`rules.md` → Outreach gives the age, e.g. 2+
months, and whether to visit a profile first; empty → ask):

1. Open `/mynetwork/invitation-manager/sent/` **once** in its own tab and load the list with real
   wheel scrolls (scripted scrolling doesn't trigger the lazy load). Collect the cards at or over
   the age, with name and headline.
2. Profile visits the rules ask for happen in **another tab** (open, wait, close) — never by
   navigating the list tab, which would force reloading the whole list for every person.
3. Withdraw each one from the list: find the card **by exact name**, center it, click its
   "Withdraw"/"Retirar", confirm in the modal (it doesn't show the name, so the name check is on
   the card), and check the card is gone. Never click a fixed coordinate.
4. Batches of ~25 with pauses; stop at any LinkedIn warning. A withdrawn person can't be
   invited again for ~3 weeks, and withdrawing frees **no** weekly quota — say so if the user
   expects it to.

Estimate the cost before a big batch (number of cards × actions) and tell the user.

## 8. Verify and record

After a batch, open `/mynetwork/invitation-manager/sent/` once and confirm the names are there
(the list paginates by scroll; load until every name of the batch appears). Then one
`pipeline-keeper` call per person, `EVENT: outreach`, **only for the names found there**: one that
isn't in the list stays "clicked, not confirmed" and is reported, not recorded as sent.

## Output

```
Invites: <n> sent, <n> queued (quota resets ~<date>), <n> skipped (<why>)
DMs: <n> sent
```

Plus the names, grouped by language.
