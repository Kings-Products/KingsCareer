#!/usr/bin/env python3
"""Reads the work mode and the level a posting states, before any agent looks at it, so neither is left
"not stated" when the title, the location or the text says it.

  mode_level.py <script-results.json | cards dir> [--dry-run]

Input: the `script-results.json` that sources_run.py writes (every job of every source), or a folder of
card files (one JSON object per file, as a sweep that writes cards keeps them). Each job or card is read
through the fields `title`, `location`, `header` and `description` (any may be missing).

Mode — hybrid wording wins (hybrid / híbrido / "N days a week in the office"); on-site wording alone is
`on-site`, remote wording alone is `remote`. Both, or none → left empty, with the snippets in
`hint.mode` for the agent that reads the card.
Level — from the title first (a range that reaches senior, "mid/senior", counts as `senior`), then from
the years asked (5+ `senior`, 3–4 `mid`, up to 2 `junior`); "Engineer I / II / III", and a roman numeral closing
any title ("Nurse II"), → junior / mid / senior. "staff", "principal", "lead", "architect" and "regular" are a level only in a
developer ladder title ("Staff Engineer", "Software Architect"); elsewhere ("Staff Nurse", "Landscape Architect") the
level is left empty, with the snippet in `hint.level`.

A job that already has `mode` or `level` keeps it. Writes in place; --dry-run only prints the counts.
Python 3.9+, standard library only.

The same code serves the Notion pipeline's cards (notion/mode_level.py): there the fields and the words written
are the database's own (`Format`).
"""
import glob
import json
import os
import re
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from link_keys import DEVELOPER  # noqa: E402

HYBRID = re.compile(r"\bhybrid\b|h[íi]brid[oa]s?\b|\b(?:\d|two|three|four)\s*(?:days?|dias|días)\s*(?:a|per|por|each)?\s*"
                    r"(?:week|semana)\b[^.]{0,40}\b(?:office|onsite|on-site|escrit[óo]rio|oficina)", re.I)
ONSITE = re.compile(r"\bon[- ]?site\b|\bpresencial\b|\bin[- ]office\b|\bin[- ]person\b|\bsur site\b|"
                    r"\bvor ort\b|\bw biurze\b", re.I)
REMOTE = re.compile(r"\bremote\b|\bremot[oa]\b|\bwork from home\b|\bwfh\b|\bteletrabajo\b|\bt[ée]l[ée]travail\b|"
                    r"\bhome ?office\b|\bfully distributed\b", re.I)

SENIOR_RANGE = re.compile(r"\b(?:mid|pleno|semi[- ]?senior|regular)\s*[/&-]\s*(?:senior|s[êe]nior|sr)\b", re.I)
# Words that are a rung of a developer ladder and part of the job's name elsewhere.
AMBIGUOUS = re.compile(r"\b(?:staff|principal|lead|regular|architect|arquitet[oa])\b", re.I)
LADDER = [
    ("staff-lead", re.compile(r"\b(?:staff|principal|lead|architect|arquitet[oa])\b", re.I)),
    ("mid", re.compile(r"\bregular\b", re.I)),
]
# Upper case only, at the end of the title or of its first part. "Title I" or "Class II" name something else.
NUMERAL = re.compile(r"(?<!\w)(?<![Gg]rade )(?<![Cc]lass )(?<![Tt]itle )(?<![Tt]ype )(?<![Pp]art )(?<![Pp]hase )"
                     r"(III|II|I)(?=\s*(?:$|[(,|]|[-–—]\s))")
NUMERALS = {"I": "junior", "II": "mid", "III": "senior"}
LEVELS = [
    ("staff-lead", re.compile(r"\bl[íi]der\b", re.I)),
    ("senior", re.compile(r"\b(?:(?:senior|s[êe]nior|sr\.?)(?![- ]+(?:high school|care|living)\b)|"
                          r"(?:engineer|developer|sde)\s*(?:iii|3))\b", re.I)),
    ("mid", re.compile(r"\b(?:mid(?![- ]*(?:shift|market|wife)\b)(?:[- ]level)?|pleno|semi[- ]?senior|ssr|intermediate|"
                       r"(?:engineer|developer|sde)\s*(?:ii|2))\b", re.I)),
    ("junior", re.compile(r"\b(?:(?:junior|j[úu]nior|jr\.?)(?![-. ]+high\b)|intern|internship|est[áa]gi[oa]|trainee|entry[- ]level|"
                          r"(?:engineer|developer|sde)\s*(?:i|1))\b", re.I)),
]
YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years?|yrs|anos|años|ans|jahre)", re.I)
EXPERIENCE = re.compile(r"experi[eê]n|expérien|erfahrung|esperienz|doświadcz|ervaring|\bexp\b", re.I)
# What marks a number of years as a requirement when the sentence doesn't say "experience".
REQUIRED_BEFORE = re.compile(r"(?:\bat least|\bminimum(?: of)?|\bm[íi]nimo(?: de)?|\brequires?)\W*$", re.I)
REQUIRED_NUMBER = re.compile(r"\+|\d\s*[-–]\s*\d")
AGE_BEFORE = re.compile(r"\b(?:age[ds]?(?!\s+care)|idade|edad)\b.{0,15}$", re.I)
AGE_AFTER = re.compile(r"^\W*(?:of age|old\b|de idade|de edad|alt\b)", re.I)
# "of history teaching" stays a requirement: the phrase has to end there or go on about the company.
HISTORY_AFTER = re.compile(r"^\W*(?:(?:of (?:(?:rich|proud|successful|company) )?(?:history|tradition|heritage|excellence)|"
                           r"de (?:hist[óo]ria|historia|tradi[çc][ãa]o|trayectoria))(?=\s*(?:$|[,:)(]|(?:and|in the|of|behind|e|y)\b))|"
                           r"in (?:business|operation)(?=\s*(?:$|[.,:;)(]|and\b))|ago\b)", re.I)


def snippets(rx, text, limit=3):
    return [text[max(0, m.start() - 40):m.end() + 40].replace("\n", " ") for m in list(rx.finditer(text))[:limit]]


# Canonical vocabulary of the results; a caller that writes a database's own option names passes a map.
MODES = {"hybrid": "hybrid", "on-site": "on-site", "remote": "remote"}
LEVEL_NAMES = {"staff-lead": "staff-lead", "senior": "senior", "mid": "mid", "junior": "junior"}


class Format:
    """Which fields of a job or card are read and written, and the words written.
    `head` fields and `description` are read; `mode`/`level` are the keys written, with the words from `modes`
    and `levels` (canonical value -> written value); `remote_flag` trusts a board's own remote boolean."""

    def __init__(self, head=("title", "header", "location"), mode="mode", level="level", hint=None,
                 modes=None, levels=None, remote_flag=True):
        self.head, self.mode_key, self.level_key = head, mode, level
        self.hint_key = hint or mode
        self.modes = {**MODES, **(modes or {})}
        self.levels = {**LEVEL_NAMES, **(levels or {})}
        self.remote_flag = remote_flag


def mode(job, fmt=None):
    """Canonical mode and the snippets when the wording is mixed: (value | None, hint | None)."""
    fmt = fmt or Format()
    head = " ".join(str(job.get(k) or "") for k in fmt.head)
    text = head + "\n" + str(job.get("description") or "")
    if HYBRID.search(text):
        return "hybrid", None
    onsite, remote = ONSITE.search(text), REMOTE.search(text)
    if onsite and not remote:
        return "on-site", None
    if remote and not onsite:
        return "remote", None
    if onsite and remote:
        return None, {"on-site": snippets(ONSITE, text), "remote": snippets(REMOTE, text)}
    return None, None


def years_asked(text):
    """The numbers of years a text asks as experience; an age or a company's history is not one."""
    found = []
    for sentence in re.split(r"[.!?;•]\s|\n", text):
        for m in YEARS.finditer(sentence):
            before, after = sentence[:m.start()], sentence[m.end():]
            if int(m.group(1)) > 20 or AGE_BEFORE.search(before) or AGE_AFTER.search(after) \
                    or HISTORY_AFTER.search(after):
                continue
            if REQUIRED_NUMBER.search(m.group(0)) or REQUIRED_BEFORE.search(before) \
                    or EXPERIENCE.search(before[-60:] + " " + after[:60]):
                found.append(int(m.group(1)))
    return found


def level(job):
    """Canonical level: from the title, else from the years asked. None when the title's level word is ambiguous."""
    title = str(job.get("title") or "")
    if SENIOR_RANGE.search(title):
        return "senior"
    developer = DEVELOPER.search(title)
    for name, rx in (LADDER[:1] if developer else []) + LEVELS + (LADDER[1:] if developer else []):
        if rx.search(title):
            return name
    numeral = NUMERAL.search(title)
    if numeral:
        return NUMERALS[numeral.group(1)]
    if AMBIGUOUS.search(title):
        return None
    years = years_asked(str(job.get("description") or ""))
    if years:
        top = max(years)
        return "senior" if top >= 5 else "mid" if top >= 3 else "junior"
    return None


def enrich(job, counts, fmt=None):
    """Fills mode and level on one job in place; returns whether anything changed."""
    fmt = fmt or Format()
    changed = False
    if fmt.remote_flag and job.get("remote") is True and not job.get(fmt.mode_key) and not job.get("description"):
        # A board's own remote flag, with no text to contradict it, is the stated mode.
        job[fmt.mode_key], changed = fmt.modes["remote"], True
        counts[fmt.mode_key] += 1
    if not job.get(fmt.mode_key):
        found, hint = mode(job, fmt)
        if found:
            job[fmt.mode_key], changed = fmt.modes[found], True
            counts[fmt.mode_key] += 1
        elif hint:
            job.setdefault("hint", {})[fmt.hint_key] = hint
            changed = True
            counts["hint"] += 1
    if not job.get(fmt.level_key):
        found = level(job)
        if found:
            job[fmt.level_key], changed = fmt.levels[found], True
            counts[fmt.level_key] += 1
        else:
            # Only an ambiguous word leaves a title that has one without a level.
            hint = snippets(AMBIGUOUS, str(job.get("title") or ""))
            if hint:
                job.setdefault("hint", {})[fmt.level_key] = hint
                changed = True
                counts["level_hint"] = counts.get("level_hint", 0) + 1
    return changed


def enrich_folder(folder, dry, fmt, counts, prepare=None):
    """Every card file (`*.json`, one object each) of a folder."""
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        with open(path, encoding="utf-8") as f:
            card = json.load(f)
        card = prepare(card) if prepare else card
        counts["jobs"] += 1
        if enrich(card, counts, fmt) and not dry:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)


def level_hints(counts):
    found = counts.get("level_hint")
    return ", %d with an ambiguous level word" % found if found else ""


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    target, dry = sys.argv[1], "--dry-run" in sys.argv
    counts = {"jobs": 0, "mode": 0, "level": 0, "hint": 0}
    if os.path.isdir(target):
        enrich_folder(target, dry, Format(), counts)
    else:
        with open(target, encoding="utf-8") as f:
            results = json.load(f)
        changed = False
        for source in results:
            for job in source.get("jobs", []):
                counts["jobs"] += 1
                changed = enrich(job, counts) or changed
        if changed and not dry:
            with open(target, "w", encoding="utf-8") as f:
                json.dump(results, f, ensure_ascii=False, indent=1)
    print("%(jobs)d jobs: mode set on %(mode)d, level on %(level)d, %(hint)d with mixed mode wording left to the "
          "agent" % counts + level_hints(counts) + (" (dry run)" if dry else ""))


if __name__ == "__main__":
    main()
