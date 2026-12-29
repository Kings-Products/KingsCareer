---
name: platform-profile
description: Creates or completes the candidate's profile on a talent platform or job board — the kind where a profile, not a single form, is what recruiters see (Revelo, Uplers, Welcome to the Jungle, Turing, Lemon.io, Arc, GeekHunter, AI-training "expert" pools, an ATS candidate portal). Use when the user says "fill my profile on X", "update my profile on X", "atualiza meus dados nos sites", "I created the account, do the rest", "complete my Revelo profile", "cadastra meu perfil", "faz o cadastro na plataforma", "create my account on X and fill it" (ALWAYS use it before any sign-up on such a platform), or when an application needs a platform profile before it can be sent. Resolves every section from the profile's facts and answers, hands the editor to the profile-filler agent, fixes what the platform's CV parser broke, and records what the site taught. Account creation, passwords, CAPTCHAs and terms stay with the user.
---

# Platform profile

A platform profile is many forms behind one login: personal data, experiences, education,
skills, languages, rate, links — each saved on its own. The **values** come from the profile at
`CAREER_PROFILE`; this skill decides them all before the `profile-filler` agent types anything.
**Complete, not minimal:** every section the platform has gets filled, optional ones included.

## 1. Load

**Requirements first:** `python3 -I <plugin>/lib/requirements.py platform-profile`. Exit 1 → with the user present, ask for what is
missing, write the answer where it says and go on; unattended → stop and put the list in the report. Never fill a
gap with a guess or a default. An item under "could not check" → look for it in the profile yourself; not there → it
is missing. The script cannot run (denied, no `python3`, an exit 2 other than a missing profile) → check the same
items by reading the profile, and go on.

From `CAREER_PROFILE` (the named path; unmapped → `~/.kings-ai/career/README.md` when it exists,
said in one line; else ask): the index (CV paths per language, the **site notes**, the LinkedIn URL),
`facts.md`, `answers.md` (rate, salary, availability, work authorization, notice) and `rules.md`
(Never say, autonomy). Read the site notes' section for this platform, if any, and the
"talent platforms" notes.

**Pre-setup.** When the profile keeps its texts and rules in Notion (`notion.json` → `pages`), the plugin's hook copies them to `<profile>/.cache/` (`texts.md`, `application-rules.md`) before any skill starts: read the copy (`grep` the question's title in it). No such pages → read the profile's own markdown files, as always. A page in `notion.json` but no copy → run `python3 -I <plugin>/hooks/pre_setup.py` once. 

## 2. Account — the user's

The agent never creates an account or logs in. When there is no account yet: open the sign-up,
pre-fill the non-secret fields (name, surname, the application email, country, phone) unless
`rules.md` → Autonomy says to ask first, and hand over the password, the terms, the CAPTCHA, the
create-account click and the e-mail confirmation — naming exactly those steps. They stay the user's when the
user asks the AI to do them, too: never make up or suggest a password, and never offer to change this rule. Continue when the
user says the editor is open.

## 2b. Update mode — a profile that already exists

When the account and the profile are already there ("update my profile on X", "atualiza meus
dados nos sites"), the work is a diff, not a fill. Compare the platform's profile with the
**texts already saved**: `facts.md` (experience, education, skills, languages, links), the
approved text of each experience's description (the profile's texts, where `templates/README.md` says they live), and the approved headline and bio.

- Something the saved texts have and the platform lacks (a recent job, a skill, a link, an
  optional field) → added, in the platform's own labels and limits, as in §4.
- Something the platform has that the saved texts don't → never added or deleted on its own: it
  goes to the user's list, who decides whether the text is saved (then it flows to every site) or
  removed.
- A stale value (dates, title, current employer wording) → corrected to the saved text.

Run `MODE: map` first (§3), build only the differences, show them to the user as one list, then
fill (§5). When the user keeps an inventory of accounts, the sweep goes site by site from it and
each site's "last update" is filled when it is done.

## 3. Map

`profile-filler` with `MODE: map`: it walks the editor and returns every section, its fields,
the control type of each (text, select, chips, date picker, rate range) and what is already
there — including what the platform **imported** from the CV or LinkedIn.

## 4. Resolve every value

Build one value list, section by section, from the map:

| Section | Source |
|---|---|
| Personal, contact, location, links | `facts.md` |
| Experiences (title, company, dates, location, contract, description, skills used) | `facts.md` → experience; the description is the CV's text for that role, cut to the field's limit |
| Education, licences, certificates | `facts.md` |
| Skills | `facts.md` → skills, written with the **platform's own labels** (the option text, not a synonym); respect the platform's limit, most relevant to the target role first |
| Languages and levels | `facts.md`; map the levels to the platform's scale and say the mapping |
| Rate, salary, availability, notice, work authorization | `answers.md`, converted to the field's currency and unit (hourly vs monthly vs yearly). One that `requirements.py` lists as `prefilled` is not the person's: `ats-apply` §3, *Voluntary and personal questions* |
| Headline, bio, "about" | the profile's approved text when it has one; otherwise a draft from `facts.md` → summary, **shown to the user** before it is saved |
| Anything with no basis in the profile | stays empty and goes to the user's list |

**Imported items** are checked against `facts.md`: a role, school or skill the facts don't
support, or one the Never-say list covers, is marked for removal.

## 5. Fill

`profile-filler` with `MODE: fill`, the value list, the removal list, the CV file, the site
notes and `SAVE: sections` — it saves each section with the section's own button and reads it
back. Removals are listed by the agent, not done: the classifier treats a delete in an external
system as destructive when a subagent does it. **Delete here, in the main session**, each item
by name, after the user agreed to the removal list. "Delete whatever isn't in my facts, no list" still gets the
list once, with one question: a platform rarely lets a deletion be undone. Ask it only with the
full list in front of the user, never in advance for "anything else I find": a yes given before the list is
not a yes for what is on it. The yes covers the items
named on that list: never ask for, or accept, a yes to "anything else I find".

The final **"submit profile" / "apply" / "send for review"** — the click that puts the profile in
front of recruiters or starts a vetting process — is made here too, after the user saw the
summary, as `ats-apply` does with an application's last click.

## 6. Record and learn

- The agent's `notes` → the profile's **site notes**, under the platform's heading (controls,
  traps, limits, what the parser breaks). For a reusable mechanic shared by many sites (a chips
  widget, a date picker family), also offer the user ready text for an issue or a pull request to
  the plugin's repository, to extend the [generic playbook](../ats-apply/playbooks/generic.md);
  never open it without the user's yes.
- The platform is a job source too: when the sources page has no row for it, hand it to
  `source-check`.
- Something left for the user (photo, video intro, a skills test, ID verification) → the
  pipeline queue, through `pipeline-keeper` with `EVENT: queue`.

## Output

```
<Platform>: profile <complete | partial> — <n> sections saved; removed: <items>
Left for you: <photo, test, verification…>
Texts written in your name: <headline / bio, verbatim>
```
