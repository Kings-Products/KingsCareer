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
the years asked (5+ `senior`, 3–4 `mid`, up to 2 `junior`); "Engineer I / II / III" → junior / mid / senior.

A job that already has `mode` or `level` keeps it. Writes in place; --dry-run only prints the counts.
Python 3.9+, standard library only.
"""
import glob
import json
import os
import re
import sys

HYBRID = re.compile(r"\bhybrid\b|h[íi]brid[oa]s?\b|\b(?:\d|two|three|four)\s*(?:days?|dias|días)\s*(?:a|per|por|each)?\s*"
                    r"(?:week|semana)\b[^.]{0,40}\b(?:office|onsite|on-site|escrit[óo]rio|oficina)", re.I)
ONSITE = re.compile(r"\bon[- ]?site\b|\bpresencial\b|\bin[- ]office\b|\bin[- ]person\b|\bsur site\b|"
                    r"\bvor ort\b|\bw biurze\b", re.I)
REMOTE = re.compile(r"\bremote\b|\bremot[oa]\b|\bwork from home\b|\bwfh\b|\bteletrabajo\b|\bt[ée]l[ée]travail\b|"
                    r"\bhome ?office\b|\bfully distributed\b", re.I)

SENIOR_RANGE = re.compile(r"\b(?:mid|pleno|semi[- ]?senior|regular)\s*[/&-]\s*(?:senior|s[êe]nior|sr)\b", re.I)
LEVELS = [
    ("staff-lead", re.compile(r"\b(?:staff|principal|lead|l[íi]der|architect|arquitet[oa])\b", re.I)),
    ("senior", re.compile(r"\b(?:senior|s[êe]nior|sr\.?|(?:engineer|developer|sde)\s*(?:iii|3))\b", re.I)),
    ("mid", re.compile(r"\b(?:mid(?:[- ]level)?|pleno|semi[- ]?senior|ssr|regular|intermediate|"
                       r"(?:engineer|developer|sde)\s*(?:ii|2))\b", re.I)),
    ("junior", re.compile(r"\b(?:junior|j[úu]nior|jr\.?|intern|internship|est[áa]gi[oa]|trainee|entry[- ]level|"
                          r"(?:engineer|developer|sde)\s*(?:i|1))\b", re.I)),
]
YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years?|yrs|anos|años|ans|jahre)", re.I)


def snippets(rx, text, limit=3):
    return [text[max(0, m.start() - 40):m.end() + 40].replace("\n", " ") for m in list(rx.finditer(text))[:limit]]


def mode(job):
    head = " ".join(str(job.get(k) or "") for k in ("title", "header", "location"))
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


def level(job):
    title = str(job.get("title") or "")
    if SENIOR_RANGE.search(title):
        return "senior"
    for name, rx in LEVELS:
        if rx.search(title):
            return name
    years = [int(y) for y in YEARS.findall(str(job.get("description") or "")) if int(y) <= 20]
    if years:
        top = max(years)
        return "senior" if top >= 5 else "mid" if top >= 3 else "junior"
    return None


def enrich(job, counts):
    """Fills mode and level on one job in place; returns whether anything changed."""
    changed = False
    if job.get("remote") is True and not job.get("mode") and not job.get("description"):
        # A board's own remote flag, with no text to contradict it, is the stated mode.
        job["mode"], changed = "remote", True
        counts["mode"] += 1
    if not job.get("mode"):
        found, hint = mode(job)
        if found:
            job["mode"], changed = found, True
            counts["mode"] += 1
        elif hint:
            job.setdefault("hint", {})["mode"] = hint
            changed = True
            counts["hint"] += 1
    if not job.get("level"):
        found = level(job)
        if found:
            job["level"], changed = found, True
            counts["level"] += 1
    return changed


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    target, dry = sys.argv[1], "--dry-run" in sys.argv
    counts = {"jobs": 0, "mode": 0, "level": 0, "hint": 0}
    if os.path.isdir(target):
        for path in sorted(glob.glob(os.path.join(target, "*.json"))):
            with open(path, encoding="utf-8") as f:
                card = json.load(f)
            counts["jobs"] += 1
            if enrich(card, counts) and not dry:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(card, f, ensure_ascii=False, indent=1)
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
          "agent" % counts + (" (dry run)" if dry else ""))


if __name__ == "__main__":
    main()
