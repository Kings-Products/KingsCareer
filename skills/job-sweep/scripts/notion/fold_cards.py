#!/usr/bin/env python3
"""Folds and drops aggregator cards a script can already decide, so the `sweep-verifier` agents only see the rest.

Usage: fold_cards.py <run dir>      (after sweep_candidates.py; only cards with "aggregator": true)

An aggregator re-posts one role once per city and per feed, so a run brings dozens of copies of roles the
Opportunities table already has. Two rules, both on the company key + the role with its place words removed
("Desenvolvedor iOS Pleno - Brasília" and "Desenvolvedor iOS Pleno (Remoto)" are one role):

  1. Same role twice in the run → one card; the others become its `copies` (country/city + link) and move
     to <run>/cards-folded/.
  2. Same role already a page in the same country, created on the run's date → the card moves to
     <run>/cards-known/, listed in known-by-role.tsv with the page. Pages of earlier dates don't absorb it
     here: the card stays, with `previous` naming every one of them, and the create script decides between
     joining the open one and recording it again. A page of that role in another country is left to the
     `sweep-verifier` agent (it may be a country copy to merge).
A card that names no company yet is never folded nor matched to a page here: the `sweep-verifier` agent names it and decides.
A card whose origin is confirmed (`origin.py`) is its own job: another card or page in the same place doesn't absorb it,
only the copies for other places fold. `same-origin` cards already have their page and are left alone.
Nothing is deleted: moved cards stay readable.
"""
import collections
import glob
import json
import os
import re
import shutil
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vagas_index import company_key, index_items, role_key, run_date  # noqa: E402
from notion_schema import normalize_card  # noqa: E402
from sweep_candidates import UNNAMED  # noqa: E402

PLACE = re.compile(r"\b(?:remot[eo]|remote work|trabalho remoto|home office|h[ií]brido|hybrid|presencial|on site|onsite|"
                   r"brasil|brazil|latam|worldwide|anywhere)\b")


def fold(text):
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()


def place_free(card):
    """The role key without place words, the card's own city and country included."""
    role = fold(role_key(card["title"]))
    for word in re.split(r"[^a-z0-9]+", fold(card.get("local") or "")):
        if len(word) > 2:
            role = re.sub(rf"\b{re.escape(word)}\b", " ", role)
    role = PLACE.sub(" ", role)
    return re.sub(r"\s+", " ", role).strip()


def employer(card):
    """The company key of the title, else of the company field; "" when neither names an employer."""
    name = company_key(card["title"], card.get("empresa") or "")
    return "" if name in UNNAMED or fold(name).strip() in UNNAMED else fold(name)


def key(card):
    """(company, role) of the card, or None when it names no company: a title alone never proves two cards are one role."""
    return (employer(card), place_free(card)) if employer(card) else None


def confirmed(card):
    """The card's link is the page where one applies, so its id tells this job from any other."""
    return (card.get("origin") or {}).get("status") in ("found", "direct")


def one_posting(card, other):
    """Whether two cards of one role may fold while their description still decides (`check_description`): two marked
    cards with different texts may not, since what drops one says nothing of the other."""
    return not (card.get("check_description") and other.get("check_description")
                and (card.get("description") or "").split() != (other.get("description") or "").split())


def settle(card, other):
    """A card folded with one already on target is on target too."""
    if card.get("check_description") and not other.get("check_description"):
        card["check_description"] = False


def move(run, path, folder):
    os.makedirs(os.path.join(run, folder), exist_ok=True)
    shutil.move(path, os.path.join(run, folder, os.path.basename(path)))


def main():
    run = sys.argv[1]
    cards = []
    for path in sorted(glob.glob(os.path.join(run, "cards", "*.json"))):
        card = normalize_card(json.load(open(path, encoding="utf-8")))
        if card.get("aggregator") and card.get("verdict") != "same-origin":
            cards.append((path, card))

    groups = collections.defaultdict(list)
    for path, card in cards:
        groups[key(card) or path].append((path, card))
    folded = 0
    kept = []
    for items in groups.values():
        path, card = items[0]
        seen = {(tuple(card.get("pais") or []), card.get("local"))}
        for other_path, other in items[1:]:
            place = (tuple(other.get("pais") or []), other.get("local"))
            if place in seen and confirmed(card) and confirmed(other) or not one_posting(card, other):
                kept.append((other_path, other))
                continue
            settle(card, other)
            card["via"] = list(dict.fromkeys((card.get("via") or []) + (other.get("via") or [])))
            if place not in seen:
                seen.add(place)
                card.setdefault("copies", []).append({"pais": (other.get("pais") or [None])[0],
                                                      "local": other.get("local"), "link": other["link"]})
            move(run, other_path, "cards-folded")
            folded += 1
        with open(path, "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, indent=1)
        kept.append((path, card))

    pages = collections.defaultdict(list)
    for item in index_items():
        pages[(fold(item["ckey"]), place_free({"title": item["title"], "local": item["local"]}))].append(item)
    day = run_date(run)
    known = []
    earlier = 0
    for path, card in kept:
        countries = set(card.get("pais") or []) | {c.get("pais") for c in card.get("copies") or []}
        match = [p for p in pages.get(key(card), []) if any(c and c in p["country"] for c in countries)]
        today = [p for p in match if p["created"] == day]
        before = sorted((p for p in match if p["created"] < day), key=lambda p: p["created"])
        if today and not confirmed(card):
            known.append((os.path.basename(path), today[0]["id"], today[0]["title"]))
            move(run, path, "cards-known")
        elif before and not card.get("previous"):
            card["previous"] = [p["id"] for p in before]
            earlier += 1
            with open(path, "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)
    with open(os.path.join(run, "known-by-role.tsv"), "a", encoding="utf-8") as f:
        f.writelines(f"{a}\t{b}\t{c}\n" for a, b, c in known)
    print(f"{len(cards)} aggregator cards: {folded} folded into copies, {len(known)} already pages "
          f"(known-by-role.tsv), {len(kept) - len(known)} left for the `sweep-verifier` agent ({earlier} with earlier pages)")


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
