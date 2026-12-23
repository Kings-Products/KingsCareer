#!/usr/bin/env python3
"""Brings back the roles the previous run kept but could not record: held with no company, failed on the API,
never briefed, or whose origin is on a paused site. Their source may not list them again (the date window moved on), so without this they are lost.

Usage: carry_held.py <run dir>      (before origin.py)

Reads the run folder right before this one, from its cards/ and cards-held/: every `new` card with no page, except
one held because its link is already a page and one nobody can apply to (`rejected.py` files those). The verdict is cleared, so the card is deduped and verified again; what
the enrichment wrote stays. An origin that was not reached is looked for
again. A card is carried at most MAX_CARRIES runs (MAX_PAUSED when only a paused site stops it), then printed as
GIVEN UP for the report.
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from career_profile import profile_dir  # noqa: F401,E402  puts the folder of link_keys on the path
from link_keys import link_key  # noqa: E402
import rejected  # noqa: E402

MAX_CARRIES, MAX_PAUSED = 3, 10
STALE = ("verdict", "merge_into", "candidates", "held", "error", "notes", "apply")


def previous_run(run):
    """The newest run folder before this one, by name (`run-YYYY-MM-DD`, with or without a suffix)."""
    run = os.path.abspath(run)
    names = [n for n in os.listdir(os.path.dirname(run)) if re.match(r"run-\d{4}-\d{2}-\d{2}", n)]
    before = sorted(n for n in names if n < os.path.basename(run))
    return os.path.join(os.path.dirname(run), before[-1]) if before else None


def load(folder):
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        with open(path, encoding="utf-8") as f:
            yield os.path.basename(path), json.load(f)


def main():
    run = sys.argv[1]
    before = previous_run(run)
    cards = os.path.join(run, "cards")
    os.makedirs(cards, exist_ok=True)
    links = {link_key(c.get("link") or "") for _, c in load(cards)} | set(rejected.ledger(rejected.run_date(run)))
    carried = 0
    for folder in ("cards", "cards-held") if before else ():
        for name, card in load(os.path.join(before, folder)):
            key = link_key(card.get("link") or "")
            if card.get("verdict") != "new" or card.get("created") or key in links \
                    or str(card.get("held") or "").startswith("known link") \
                    or rejected.dead_end(card):
                continue
            origin = (card.get("origin") or {}).get("status")
            paused = "paused" in (origin, card.get("apply"))
            if card.get("carried", 0) >= (MAX_PAUSED if paused else MAX_CARRIES):
                why = card.get("held") or card.get("error") or ("its site is paused" if paused else "not recorded")
                print(f"  GIVEN UP after {card['carried']} runs: {card.get('title')} — {why} — {card.get('link')}")
                continue
            links.add(key)
            card = {k: v for k, v in card.items() if k not in STALE}
            if origin not in ("found", "direct"):
                card.pop("origin", None)
            card["carried"] = card.get("carried", 0) + 1
            with open(os.path.join(cards, name), "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)
            carried += 1
            print(f"  CARRIED: {card.get('title')}")
    print(f"{carried} roles carried over from {os.path.basename(before) if before else 'no earlier run'}")


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
