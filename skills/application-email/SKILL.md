---
name: application-email
description: Sends an application by email when a posting gives a recruiter address ("send your CV to …"). Use when job-intake routes to email, or when the user says "send an email to this recruiter", "apply by email", "mail my CV to". Builds the body from the profile's email template in the posting's language, attaches the CV through the profile's send command, and records the message id. Never sends through a connector that can't attach the CV.
---

# Application email

The text comes from the profile's templates; the sending goes through the profile's own command.
This skill is the **order** between the two.

## 1. Load

**Requirements first:** `python3 -I <plugin>/lib/requirements.py application-email`. Exit 1 → with the user present, ask for what is
missing, write the answer where it says and go on; unattended → stop and put the list in the report. Never fill a
gap with a guess or a default. An item under "could not check" → look for it in the profile yourself; not there → it
is missing. The script cannot run (denied, no `python3`, an exit 2 other than a missing profile) → check the same
items by reading the profile, and go on.

From `CAREER_PROFILE` (the named path; unmapped → `~/.kings-ai/career/README.md` when it exists,
said in one line; else ask): the index (send command, CV paths, languages), `rules.md`, `facts.md`
(only for the facts the template needs), and the `email` text from where `templates/README.md`
says it lives (a file, or another source read the way its row says). Unreadable → stop and say
so; never write the email from memory.

**Pre-setup.** When the profile keeps its texts and rules in Notion (`notion.json` → `pages`), the plugin's hook copies them to `<profile>/.cache/` (`texts.md`, `application-rules.md`) before any skill starts: read the copy (`grep` the question's title in it). No such pages → read the profile's own markdown files, as always. A page in `notion.json` but no copy → run `python3 -I <plugin>/hooks/pre_setup.py` once. 

**Language:** the posting's language; when the recruiter and the posting differ, the rule in
`rules.md` → Presentation decides. The CVs to attach in that case (both, or the posting's language
only) come from `rules.md` → Applications → "CVs to attach when the recruiter writes in a different
language from the posting"; empty → the posting's language only.

**Tailored CV:** when the profile's rules ask for a CV tailored to the posting, build it first the way
`ats-apply` → "2b. Tailored CV" says, and attach that PDF.

## 2. Red flags — before writing

`rules.md` → Red flags. A personal mailbox, no company, a mismatch between role and company →
**show the draft and wait**, even when the profile grants autonomy for applications.

Whenever the email is shown first (a red flag, or a profile whose autonomy asks for it): liking the
text is not a go — ask whether to send and wait for an explicit yes; after each change show the
**whole** email again, never only the edited part. An email the user hasn't seen in the chat is
also what an automated approval step is most likely to block as a real-world transaction.

## 3. Build the body

- Fill the placeholders: `{first_name}` (the recruiter's, capitalized; "Hi," with no name when
  the posting gives only an address), `{relocation}` (only when the posting is in another
  country and the rule is `conditional`; a `relocation` text still `<…>` is not written and never sent:
  with the person present, ask for it; unattended, drop the line and say so), `{role}` in the subject.
- **Mentioning the post** ("I saw your post…") follows `rules.md` → Outreach → "Mention the posting
  in the note or email?"; empty → no: the role goes in the subject and the body is the presentation.
- When the posting asks for specifics (location, visa status, rate, availability), add **one
  short block** with those answers, taken from `answers.md`. An answer `requirements.py` lists as
  `prefilled` is not the person's (`ats-apply` §3, *Voluntary and personal questions*): with the person present,
  confirm it once; unattended, don't send: the role is left `waiting`. A requirement the candidate lacks
  and the posting marks as mandatory: name it honestly in one sentence, or leave it out — never
  claim it.
- A line the template notes mark as **dynamic** (e.g. the skills line): keep its default and add
  the posting's required skills the candidate has according to `facts.md`, in the posting's own
  words. A skill the facts don't support never goes in — that's the honest-gap rule above.
- When the posting **dictates a subject line**, use it verbatim.
- A source in plain paragraphs becomes HTML: one `<p>` per paragraph, `<br>` for a line break
  inside one, links as `<a>`. Write the HTML to the scratchpad (never inside the profile or a
  repo).

## 4. Send

Run the send command from the profile index with the HTML and the CV attachment(s). The
command prints the message id; keep it.

**No send command in the index** (`none` or empty) → nothing is sent from here. Hand the user the
ready message: recipient, subject, the body (the HTML file's path and the text), and the path of
each attachment, to send from their own mail client. Record it as pending with the user
(`pending-user: send the e-mail`); once they say it went out, record it as sent. A transient error (HTTP 5xx) → retry once after a few
seconds; a second failure → report, don't fall back to another sender.

**Never** use an email connector's `send` / `create_draft` for this: it can't carry the PDF, and
a CV sent as a link is a different thing from what the profile promised.

## 5. Record

Profile pipeline in `notion` → `opportunity-log` with the posting and the email (recipient,
subject, attachments, message id). Markdown → `pipeline-keeper`, `EVENT: application`, channel
`email`, external id = the message id (and the posting's Opportunities row → `applied`, when there
is one). Then hand the author to `linkedin-outreach` if `job-intake` hasn't already.

## Output

One line: `Email sent to <addr> (<lang>, CV <langs>) — id <id>`, plus the honest-gap sentence if
one was written, so the user knows what was said.
