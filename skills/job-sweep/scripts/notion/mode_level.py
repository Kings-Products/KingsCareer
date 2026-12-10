#!/usr/bin/env python3
"""Reads the work mode and the level a posting states, before the enrichment agents, so neither is left
"not stated" when the title, the header or the text says it.

Usage: mode_level.py <run dir> [--dry-run]     (every card in <run>/cards/)

Mode, from the title, the header, `local`, `modelo_fonte` (the badge the source page shows) and the text:
hybrid wording wins (hybrid / híbrido / "N days in the office"); otherwise on-site wording alone means
Presencial and remote wording alone means Remoto. Both on-site and remote wording, or none, is left to
the agent, with the snippets.
Level, from the title first (a range that reaches Senior, "Mid/Senior", counts as Senior), then from the
years asked (5+ Senior, 3–4 Pleno, up to 2 Junior). Numbered levels: "Engineer I" Junior, "II" Pleno, "III" Senior.

A card that already has `modelo` or `senioridade` keeps it. What this script decides goes into the
card; what it can't decide goes into `hint` with the snippets it saw, for the agent to read.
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
    ("Staff/Lead", re.compile(r"\b(?:staff|principal|lead|l[íi]der|architect|arquitet[oa])\b", re.I)),
    ("Senior", re.compile(r"\b(?:senior|s[êe]nior|sr\.?|(?:engineer|developer|sde)\s*(?:iii|3))\b", re.I)),
    ("Pleno", re.compile(r"\b(?:mid(?:[- ]level)?|pleno|semi[- ]?senior|ssr|regular|intermediate|"
                         r"(?:engineer|developer|sde)\s*(?:ii|2))\b", re.I)),
    ("Junior", re.compile(r"\b(?:junior|j[úu]nior|jr\.?|intern|internship|est[áa]gi[oa]|trainee|entry[- ]level|"
                          r"(?:engineer|developer|sde)\s*(?:i|1))\b", re.I)),
]
YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years?|yrs|anos|años|ans|jahre)", re.I)


def snippets(rx, text, limit=3):
    return [text[max(0, m.start() - 40):m.end() + 40].replace("\n", " ") for m in list(rx.finditer(text))[:limit]]


def mode(card):
    head = " ".join(str(card.get(k) or "") for k in ("title", "description_header", "local", "modelo_fonte"))
    text = head + "\n" + (card.get("description") or "")
    if HYBRID.search(text):
        return "Híbrido", None
    onsite, remote = ONSITE.search(text), REMOTE.search(text)
    if onsite and not remote:
        return "Presencial", None
    if remote and not onsite:
        return "Remoto", None
    if onsite and remote:
        return None, {"on-site": snippets(ONSITE, text), "remote": snippets(REMOTE, text)}
    return None, None


def level(card):
    title = card.get("title") or ""
    if SENIOR_RANGE.search(title):
        return "Senior"
    for name, rx in LEVELS:
        if rx.search(title):
            return name
    years = [int(y) for y in YEARS.findall(card.get("description") or "") if int(y) <= 20]
    if years:
        top = max(years)
        return "Senior" if top >= 5 else "Pleno" if top >= 3 else "Junior"
    return None


def main():
    run, dry = sys.argv[1], "--dry-run" in sys.argv
    counts = {"modelo": 0, "senioridade": 0, "hint": 0, "cards": 0}
    for path in sorted(glob.glob(os.path.join(run, "cards", "*.json"))):
        card = json.load(open(path))
        counts["cards"] += 1
        changed = False
        if not card.get("modelo"):
            found, hint = mode(card)
            if found:
                card["modelo"], changed = found, True
                counts["modelo"] += 1
            elif hint:
                card.setdefault("hint", {})["modelo"] = hint
                changed = True
                counts["hint"] += 1
        if not card.get("senioridade"):
            found = level(card)
            if found:
                card["senioridade"], changed = found, True
                counts["senioridade"] += 1
        if changed and not dry:
            json.dump(card, open(path, "w"), ensure_ascii=False, indent=1)
    print(f"{counts['cards']} cards: modelo set on {counts['modelo']}, senioridade on {counts['senioridade']}, "
          f"{counts['hint']} with mixed mode wording left to the agent" + (" (dry run)" if dry else ""))


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
