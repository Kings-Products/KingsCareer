#!/usr/bin/env python3
"""Folds and drops cards a script can already decide, so the `sweep-verifier` agents only see the rest.

Usage: fold_cards.py <run dir>      (after sweep_candidates.py)

An aggregator re-posts one role once per city and per feed, so a run brings dozens of copies of roles the
Opportunities table already has. Two rules, both on the company key + the role with its place words removed
("Desenvolvedor iOS Pleno - Brasília" and "Desenvolvedor iOS Pleno (Remoto)" are one role):

  1. Same role twice in the run → one card; the others become its `copies` (country/city + link) and move
     to <run>/cards-folded/. Every folded link is kept, whatever the place. Aggregator cards only.
  2. Same role already a page in the same country, created on the run's date → the card moves to
     <run>/cards-known/, listed in known-by-role.tsv with the page. Roles are grouped by day: a page created
     on an earlier date doesn't absorb the card, which stays a new role with `previous` naming that page
     (the new page mentions it as a republication). A page of that role in another country is left to the
     `sweep-verifier` agent (it may be a country copy to merge).

Cards from a company's own board (and the ones left after step 1) fold the same way, but only when the company,
the role without place words AND the posting text all match: the same role recorded the same day is one page, with
the other links as copies. Anything less is left to the verifier.

A card that names no company is never matched by its title: "iOS Developer" with no employer is any employer's
role. It folds only into a card with the same posting text, and never into a page.
Nothing is deleted: moved cards stay readable, and <run>/folded.tsv says which card took each folded one.
"""
import collections, glob, hashlib, json, os, re, shutil, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vagas_index import company_key, index_items, role_key, run_date  # noqa: E402
from notion_schema import normalize_card  # noqa: E402
from sweep_candidates import is_unnamed  # noqa: E402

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


def text_key(card):
    """The posting's text as one hash; None when it is too short to tell two postings apart."""
    words = re.findall(r"[a-z0-9]+", fold(card.get("description")))
    return hashlib.sha1(" ".join(words[:400]).encode()).hexdigest() if len(words) >= 60 else None


def company(card):
    """The card's company key, or None when it names no employer."""
    name = company_key(card["title"], card.get("empresa") or "")
    return None if is_unnamed(name) else fold(name) or name


def key(card):
    """What makes two cards one role. No company: the text decides, and without enough text the card stands alone."""
    name = company(card)
    if name is None:
        return "unnamed", text_key(card) or card["link"]
    return name, place_free(card)


def move(run, path, folder):
    os.makedirs(os.path.join(run, folder), exist_ok=True)
    shutil.move(path, os.path.join(run, folder, os.path.basename(path)))


def log_folds(run, folds):
    with open(os.path.join(run, "folded.tsv"), "a", encoding="utf-8") as f:
        f.writelines(f"{os.path.basename(a)}\t{os.path.basename(b)}\t{why}\n" for a, b, why in folds)


def absorb(card, other):
    """The folded card's link, and the copies it already held, join the kept card's `copies`: a link is never lost,
    even when it is the same place."""
    seen = {card.get("link")} | {c.get("link") for c in card.get("copies") or []}
    place = {"pais": (other.get("pais") or [None])[0], "local": other.get("local"), "link": other.get("link")}
    for item in [place] + list(other.get("copies") or []):
        if item.get("link") not in seen:
            seen.add(item.get("link"))
            card.setdefault("copies", []).append(item)


def strict_key(card):
    """Own-board cards fold only when employer, role and text all agree; anything less is left to the verifier."""
    name, text = company(card), text_key(card)
    return None if name is None or text is None else (name, place_free(card), text)


def save(path, card):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)


def fold_groups(run, items, key_fn, why, folds):
    """Folds the cards sharing a key into the first one; returns the survivors. A card with no key stands alone."""
    groups = collections.defaultdict(list)
    for item in items:
        groups[key_fn(item[1]) or object()].append(item)
    kept = []
    for group in groups.values():
        path, card = group[0]
        for other_path, other in group[1:]:
            absorb(card, other)
            move(run, other_path, "cards-folded")
            folds.append((other_path, path, why(card)))
        if len(group) > 1:
            save(path, card)
        kept.append((path, card))
    return kept


def main():
    run = sys.argv[1]
    cards = []
    for path in sorted(glob.glob(os.path.join(run, "cards", "*.json"))):
        cards.append((path, normalize_card(json.load(open(path, encoding="utf-8")))))
    aggregator = [c for c in cards if c[1].get("aggregator")]

    folds = []
    kept = fold_groups(run, aggregator, key, lambda card: "same text" if company(card) is None else "same company and role", folds)
    for path, card in kept:
        save(path, card)
    own = [c for c in cards if not c[1].get("aggregator")]
    survivors = fold_groups(run, own + kept, strict_key, lambda card: "same company, role and text", folds)
    kept = [c for c in survivors if c[1].get("aggregator")]
    log_folds(run, folds)

    pages = collections.defaultdict(list)
    for item in index_items():
        pages[(fold(item["ckey"]), place_free({"title": item["title"], "local": item["local"]}))].append(item)
    day = run_date(run)
    known = []
    earlier = 0
    for path, card in kept:
        countries = set(card.get("pais") or []) | {c.get("pais") for c in card.get("copies") or []}
        same_role = pages.get(key(card), []) if company(card) is not None else []
        match = [p for p in same_role if any(c and c in p["country"] for c in countries)]
        today = [p for p in match if p["created"] == day]
        if today:
            known.append((os.path.basename(path), today[0]["id"], today[0]["title"]))
            move(run, path, "cards-known")
        elif match and not card.get("previous"):
            card["previous"] = max(match, key=lambda p: p["created"])["id"]
            earlier += 1
            with open(path, "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)
    with open(os.path.join(run, "known-by-role.tsv"), "a", encoding="utf-8") as f:
        f.writelines(f"{a}\t{b}\t{c}\n" for a, b, c in known)
    print(f"{len(cards)} cards ({len(aggregator)} aggregator): {len(folds)} folded into copies, {len(known)} already pages "
          f"(known-by-role.tsv), {len(kept) - len(known)} left for the `sweep-verifier` agent ({earlier} republish an earlier page)")


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
