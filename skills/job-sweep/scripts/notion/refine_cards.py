#!/usr/bin/env python3
"""Second script pass on aggregator cards, after fold_cards.py: what a script can still decide before agents.

Usage: refine_cards.py <run dir> [--dry-run]      (only cards with "aggregator": true)

  1. Role: the title must be the profile's target (rules.md → Targeting, read by target_rule.py): a target
     term and none of the excluded terms or title words. The others move to <run>/cards-not-target/. A title to be decided by its description (`check_description`, target_rule.py) stays.
  2. Company names: "Acme", "Acme Inc." and "Acme, Inc." are one employer; cards are folded again by the
     cleaned company + the role without place words (as fold_cards.py does). A card that names no employer is left alone.
  3. Same text: one description re-posted under other titles or company names (staffing reposts) is one
     posting; the copies join the first card's `copies`.
  4. Job farms: an employer with many cards whose titles carry a salary ("$1,600 a month") or that posts the
     same template everywhere moves to <run>/cards-suspect/, listed in suspect.tsv for the user to look at.
Moved cards are never deleted. Prints the count of each step.
"""
import collections
import glob
import hashlib
import json
import os
import re
import shutil
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from career_profile import profile_dir  # noqa: F401,E402
from notion_schema import normalize_card  # noqa: E402
from fold_cards import confirmed_first, employer, one_posting, place_free, two_jobs  # noqa: E402
import rejected  # noqa: E402
import target_rule  # noqa: E402

SALARY = re.compile(r"[$€£][\d.,]+\s*(?:k\s*)?(?:a|per|/)\s*(?:month|year|hour|mês|ano)", re.I)
SUFFIX = re.compile(r"\b(?:inc|llc|ltd|limited|corp|corporation|co|gmbh|ag|sa|s a|plc|bv|pvt|private|"
                    r"group|grupo|holdings?|the)\b")


def fold(text):
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()


def company(card):
    """The cleaned employer name; "" when the card names none, and then nothing here treats it as an employer."""
    if not employer(card):
        return ""
    named = card["title"].split("→", 1)[0] if "→" in card["title"] else card.get("empresa")
    name = re.sub(r"[^a-z0-9 ]+", " ", fold(named))
    return re.sub(r"\s+", " ", SUFFIX.sub(" ", name)).strip()


def role(card):
    return card["title"].split("→", 1)[-1]


def text_key(card):
    words = re.findall(r"[a-z0-9]+", fold(card.get("description")))
    return hashlib.sha1(" ".join(words[:400]).encode()).hexdigest() if len(words) >= 60 else None


def move(run, path, folder, dry):
    if not dry:
        os.makedirs(os.path.join(run, folder), exist_ok=True)
        shutil.move(path, os.path.join(run, folder, os.path.basename(path)))


def absorb(card, other):
    # Every mark was set just before: a copy without one is on target by its title.
    if card.get("check_description") and not other.get("check_description"):
        card["check_description"] = False
    places = {((c.get("pais") or None), c.get("local")) for c in card.get("copies") or []}
    for item in [{"pais": (other.get("pais") or [None])[0], "local": other.get("local"), "link": other["link"]}] + \
            list(other.get("copies") or []):
        if (item.get("pais"), item.get("local")) not in places:
            card.setdefault("copies", []).append(item)
            places.add((item.get("pais"), item.get("local")))


def main():
    if {"-h", "--help"} & set(sys.argv[1:]):   # never taken for a run folder
        print(__doc__)
        return
    run, dry = sys.argv[1], "--dry-run" in sys.argv
    cards = [(p, json.load(open(p, encoding="utf-8"))) for p in sorted(glob.glob(os.path.join(run, "cards", "*.json")))]
    # A card nobody read is left alone: folded with a readable one, it could be the copy that stays.
    cards = [(p, normalize_card(c)) for p, c in cards if c.get("aggregator") and not rejected.unread(c)]
    target = target_rule.load()
    counts = collections.Counter(cards=len(cards))

    kept = []
    for path, card in cards:
        if "check_description" not in card and target.check_title(role(card)):
            card["check_description"] = True
        # Marked or already decided by its description: the title has no say any more.
        if "check_description" in card or target.is_target_role(role(card)):
            kept.append((path, card))
        else:
            counts["not-target"] += 1
            move(run, path, "cards-not-target", dry)

    for name, key in (("same-company", lambda c: (company(c), fold(place_free(c))) if company(c) else None), ("same-text", text_key)):
        groups, order = collections.defaultdict(list), []
        for item in kept:
            k = key(item[1])
            if k is None:
                order.append([item])
                continue
            if k not in groups:
                order.append(groups[k])
            groups[k].append(item)
        kept = []
        for group in order:
            (path, card), *rest = confirmed_first(group)
            for other_path, other in rest:
                if two_jobs(card, other) or not one_posting(card, other):
                    kept.append((other_path, other))
                    continue
                absorb(card, other)
                counts[name] += 1
                move(run, other_path, "cards-folded", dry)
            kept.append((path, card))

    by_company = collections.defaultdict(list)
    for item in kept:
        if company(item[1]):
            by_company[company(item[1])].append(item)
    suspect = []
    for name, items in by_company.items():
        salary = sum(bool(SALARY.search(role(c))) for _, c in items)
        if salary and (salary >= 2 or len(items) >= 5):
            suspect.append((name, len(items), salary))
            for path, _ in items:
                counts["suspect"] += 1
                move(run, path, "cards-suspect", dry)
    kept = [(p, c) for p, c in kept if company(c) not in {s[0] for s in suspect}]

    if not dry:
        for path, card in kept:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)
        with open(os.path.join(run, "suspect.tsv"), "w", encoding="utf-8") as f:
            f.writelines(f"{n}\t{k} cards\t{s} with a salary in the title\n" for n, k, s in sorted(suspect, key=lambda s: -s[1]))
    counts["left"] = len(kept)
    print(json.dumps(counts))


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
