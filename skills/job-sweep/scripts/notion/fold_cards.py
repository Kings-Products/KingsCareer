#!/usr/bin/env python3
"""Folds and drops aggregator cards a script can already decide, so the `sweep-verifier` agents only see the rest.

Usage: fold_cards.py <run dir>                   (after sweep_candidates.py; only cards with "aggregator": true)
       fold_cards.py <run dir> --after-check     (after each `target_rule.py check`)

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
A card nobody read (`unread`, no_text.py) is left alone.
A card whose origin is confirmed (`origin.py`) is its own job: another card or page in the same place doesn't absorb it,
only the copies for other places fold. `same-origin` cards already have their page and are left alone.
Copies whose description still had to be judged stay apart when their texts differ. `--after-check` folds them once the
description of each one kept it, when the later steps say the same of both and neither is left to the user; every link
stays in `copies`. It looks at no other card and at no page.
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
import rejected  # noqa: E402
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
    return card.get("apply") == "ok" or (card.get("origin") or {}).get("status") in ("found", "direct")


def own_places(card):
    return {(c, card.get("local")) for c in card.get("pais") or [None]}


def places(card):
    """Every (country, city) the card stands for, its copies' included."""
    return own_places(card) | {(c.get("pais"), c.get("local")) for c in card.get("copies") or []}


def two_jobs(card, other):
    """Two confirmed links for one place are two jobs, whatever their title and text say."""
    return confirmed(card) and confirmed(other) and bool(places(card) & own_places(other))


def confirmed_first(items):
    """The card whose link is where one applies is the one that stays: the others may turn out to lead nowhere."""
    return sorted(items, key=lambda item: not confirmed(item[1]))


def one_posting(card, other):
    """Whether two cards of one role may fold while a description still decides (`check_description`): with different
    texts, what drops a marked card says nothing of one that is marked too or that nobody judged."""
    marks = [c.get("check_description") for c in (card, other)]
    return True not in marks or False in marks \
        or (card.get("description") or "").split() == (other.get("description") or "").split()


def settle(card, other):
    """A card folded with one whose description was judged and kept is on target too. One without the mark was never judged."""
    if card.get("check_description") and other.get("check_description") is False:
        card["check_description"] = False


def judged(card):
    """A card its description kept, still to be recorded and with nothing left for the user to decide."""
    return card.get("check_description") is False and card.get("verdict") in (None, "", "new") \
        and not card.get("created") and not card.get("to_decide")


def outcome(card):
    """What the later steps say of a card: copies that differ in it are not told by one card. The pages to
    compare it with count until the verifier decided on them; the other cards of the run are its copies themselves."""
    decided = card.get("verdict")
    pages = sorted(c["id"] for c in card.get("candidates") or [] if c.get("id"))
    return json.dumps([decided or None, card.get("apply") or None, card.get("merge_into") or None,
                       card.get("previous") or None, None if decided else pages])


def move(run, path, folder):
    os.makedirs(os.path.join(run, folder), exist_ok=True)
    shutil.move(path, os.path.join(run, folder, os.path.basename(path)))


def main():
    if {"-h", "--help"} & set(sys.argv[1:]):   # never taken for a run folder
        print(__doc__)
        return
    run, after_check = sys.argv[1], "--after-check" in sys.argv[2:]
    cards = []
    for path in sorted(glob.glob(os.path.join(run, "cards", "*.json"))):
        card = normalize_card(json.load(open(path, encoding="utf-8")))
        if card.get("aggregator") and card.get("verdict") != "same-origin" and not rejected.unread(card) \
                and (judged(card) or not after_check):
            cards.append((path, card))

    groups = collections.defaultdict(list)
    for path, card in cards:
        same = key(card) or path
        groups[(same, outcome(card)) if after_check else same].append((path, card))
    folded = 0
    kept = []
    for items in groups.values():
        (path, card), *rest = confirmed_first(items)
        for other_path, other in rest:
            if two_jobs(card, other) or not one_posting(card, other):
                kept.append((other_path, other))
                continue
            settle(card, other)
            card["via"] = list(dict.fromkeys((card.get("via") or []) + (other.get("via") or [])))
            rows = [{"pais": c, "local": other.get("local"), "link": other["link"]} for c in other.get("pais") or [None]]
            new = [row for row in rows if (row["pais"], row["local"]) not in places(card)] or (rows[:1] if after_check else [])
            if new or other.get("copies"):
                card["copies"] = (card.get("copies") or []) + new + (other.get("copies") or [])
            move(run, other_path, "cards-folded")
            folded += 1
        with open(path, "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, indent=1)
        kept.append((path, card))
    if after_check:
        print(f"{len(cards)} aggregator cards kept by their description: {folded} folded into copies")
        return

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
