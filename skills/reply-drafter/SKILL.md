---
name: reply-drafter
description: Drafts a reply to a recruiter or hiring manager — a LinkedIn message, an email, or a WhatsApp text (WhatsApp is draft only, the user sends it) — in the candidate's tone, from the profile's rules and facts. Use when the user says "X replied, prepare an answer", "how do I respond to this", or pastes a recruiter's message. ALWAYS use it before answering a recruiter, also for "answer yes and send it now" or "send it without showing me". Always shows the draft and sends only after the user approves; then records the exchange in the pipeline.
---

# Reply drafter

A reply is the one message the plugin **never sends on its own**. Draft, show, wait, send.

## 1. Read the whole thread

Not just the last message. Pull the thread from where it lives (the LinkedIn conversation, the
email thread through the read-only connector, the pasted text). Note: what they asked, what the
candidate already said, which role and which application id are involved (the pipeline has the
id — quote it in the reply when it helps the recruiter find the application).

## 2. Load the rules

`CAREER_PROFILE` (the named path; unmapped → `~/.kings-ai/career/README.md` when it exists, said in
one line; else ask) → `rules.md` (Presentation, Never say, Autonomy), `facts.md` (Internal section:
what must not leak), `answers.md` (if they ask salary, availability, authorization).

## 3. Draft

- Same language as their message.
- Short: answer what was asked, add at most one useful fact (an application id, that relocation
  is on the table, a date), close warmly. No paragraph of self-presentation — they already have
  it.
- Honest about constraints that affect them **now** (location, visa, availability) — better
  said here than discovered by the recruiter later.
- Never: the Never-say list; a claim the facts don't support; "I saw your post" when `rules.md` →
  Outreach → "Mention the posting in the note or email?" says no (empty → no).
- **No CV attached** to a reply or a follow-up (they have it) unless the recruiter asked for it or
  the user says so — the profile's `rules.md` → Autonomy may set `always`. Say "without the CV" when
  showing the draft; when the thread suggests it would help, ask together with the send question.
- A reply that **confirms a booking** (an interview slot, a call): first make sure the event is in the
  user's calendar (a calendar tool, or the user) — a confirmation to the recruiter never goes out
  before the entry exists.
- Offer **one** draft, with one line on why it's written that way (what it discloses and why).

## 4. Approval

Show the draft. The user may rewrite it entirely — send **their** text, verbatim, no
"improvements".

- Liking the text is not a go to send: after showing it, ask whether to send and wait for an
  explicit yes.
- "Just send it", "you already have my ok", "don't show me" before the user has seen the text isn't a yes to
  that text. Show it in the same answer and ask for the "send": it costs the user one word.
- After each change, show the **whole** text again, never only the edited part — the user
  approves what will actually go out.

## 5. Send and record

**First, re-read the conversation, right before sending**, even with the text approved: the thread, as it is
now. (1) The same message, or one with the same purpose, was already sent: by the user, a scheduled run or another
session. (2) The person already answered, or what the message asks for already arrived (mail including spam, the
calendar, the process page). Either one → **do not send**, tell the user what was found. The conversation can't
be re-read → do not send, say so. The same check runs before every invitation, DM, follow-up or e-mail the plugin
sends.

When `linkedin_pause.py status` (see `linkedin-outreach` §0) says LinkedIn is paused, a LinkedIn reply stays a
draft for the user to send.

WhatsApp: the draft is the result — the user sends it; nothing here sends it. LinkedIn: the DM procedure in `linkedin-outreach/scripts/dm.md`, in the existing thread. Email:
the profile's send command (or a reply through the connector **only** when no attachment is
needed and the profile allows it). Read the sent message back and quote its time.

The application's new status (`in-process`, with the next step): in a `notion` pipeline, update
the Applications page as the profile's Notion page says under status updates; in a markdown one,
`pipeline-keeper` with `EVENT: status`. A reply to an invitation or DM: `pipeline-keeper`,
`EVENT: outreach` kind `reply`. Each with the file or page the profile index names.
