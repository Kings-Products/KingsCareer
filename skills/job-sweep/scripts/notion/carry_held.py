#!/usr/bin/env python3
"""Brings back the roles an earlier run kept but could not record: held with no company, failed on the API, never
judged or briefed, or whose origin is on a paused site. Their source may not list them again (the date window moved
on), so without this they are lost.

Usage: carry_held.py <run dir>      (before no_text.py and origin.py)

Reads the run folders before this one, newest first, back to the last one that carried (its `carried.done` says the
roles before it were already brought in); with no such mark, only the one right before. From their cards/ and
cards-held/ it takes every card with no page that was not dropped, except one held because its link is already a page
and one nobody can apply to (`rejected.py` files those). The verdict is cleared, so the card is deduped and verified
again; what the enrichment wrote stays, and an origin that was not reached is looked for again. A card is carried at
most MAX_CARRIES runs (MAX_PAUSED when only a paused site stops it), then printed as GIVEN UP for the report.

It also cards, unread, what such a run listed in scripts/no-text.tsv and stopped before reading. Any pipeline.

Runs once per run folder: `carried.done` is written at the end, and a resumed run that finds it does nothing, since
the cards may already have changed or left cards/.
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from career_profile import profile_dir  # noqa: F401,E402  puts the folder of link_keys on the path
import rejected  # noqa: E402
import script_cards  # noqa: E402
import target_rule  # noqa: E402

MAX_CARRIES, MAX_PAUSED = 3, 10
STALE = ("verdict", "merge_into", "candidates", "held", "error", "notes", "apply")
DONE = "carried.done"


def earlier_runs(run):
    """The run folders to read, newest first, by name (`run-YYYY-MM-DD`, with or without a suffix)."""
    run = os.path.abspath(run)
    parent = os.path.dirname(run)
    names = sorted((n for n in os.listdir(parent) if re.match(r"run-\d{4}-\d{2}-\d{2}", n) and n < os.path.basename(run)),
                   reverse=True)
    marked = next((i for i, n in enumerate(names) if os.path.exists(os.path.join(parent, n, DONE))), 0)
    return [os.path.join(parent, n) for n in names[:marked + 1]]


def load(folder):
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        with open(path, encoding="utf-8") as f:
            yield os.path.basename(path), json.load(f)


def keys(card):
    """One key per link; on a page several jobs share, the role is part of it."""
    links = [u for u in [card.get("link"), *(card.get("via") or [])] if u]
    return {script_cards.job_id(u, card.get("title")) for u in links}


def unrecorded(card):
    # A 404 to a program does not prove an unread posting closed: only a browser's "gone" does.
    gone = rejected.dead_end(card) and not (rejected.unread(card) and not card.get("apply"))
    return card.get("verdict") in (None, "", "new", "merge", "same-origin") and not card.get("created") \
        and not str(card.get("held") or "").startswith("known link") and not gone


def free_name(folder, name):
    """The card's file name, numbered when another job already has it."""
    stem, n = name[:-len(".json")], 2
    while os.path.exists(os.path.join(folder, name)):
        name, n = f"{stem}-{n}.json", n + 1
    return name


def never_read(before, board_type):
    """Cards for the postings a run listed in no-text.tsv and stopped before reading (no_text.py)."""
    done, target = script_cards.done_ids(before), target_rule.load()
    for source, job in script_cards.no_text_jobs(before):
        if script_cards.job_id(job["link"], job["title"]) in done \
                or script_cards.dropped_by_title(target, source.get("type") == board_type, job["title"]):
            continue
        card = script_cards.card_of(source, job, {})
        card["unread"] = "the run stopped before it was read"
        if target.check_title(job["title"]):
            card["check_description"] = True
        yield card


def give_up(run, card):
    """The same run never cards it again from its source's list; one nobody could read is also filed, so that
    after rejected.MAX_TRIES of these it is not read any more."""
    os.makedirs(os.path.join(run, "scripts"), exist_ok=True)
    with open(os.path.join(run, "scripts", "no-text-done.tsv"), "a", encoding="utf-8") as f:
        f.writelines(f"{key}\tgiven-up\n" for key in keys(card))
    if rejected.unread(card):
        rejected.record([("unreadable", card.get("link") or "", card.get("title"), card.get("source"))],
                        rejected.run_date(run))


def main():
    if {"-h", "--help"} & set(sys.argv[1:]):   # never taken for a run folder
        print(__doc__)
        return
    run = sys.argv[1]
    done, cards = os.path.join(run, DONE), os.path.join(run, "cards")
    if os.path.exists(done):
        print("already carried in this run")
        return
    os.makedirs(cards, exist_ok=True)
    seen = set().union(*(keys(card) for _, card in load(cards)))
    ledger = rejected.ledger(rejected.run_date(run))
    runs, carried = earlier_runs(run), 0
    board_type = script_cards.schema("sources").option("type", "board")
    for before in runs:
        found = [entry for folder in ("cards", "cards-held", "cards-rejected") for entry in load(os.path.join(before, folder))]
        for name, card in found:
            if not unrecorded(card) or keys(card) & seen or rejected.job_key(card.get("link")) in ledger:
                continue
            origin = (card.get("origin") or {}).get("status")
            paused = "paused" in (origin, card.get("apply"))
            if card.get("carried", 0) >= (MAX_PAUSED if paused else MAX_CARRIES):
                why = card.get("held") or card.get("error") or ("its site is paused" if paused else "not recorded")
                print(f"  GIVEN UP after {card['carried']} runs: {card.get('title')} — {why} — {card.get('link')}")
                give_up(run, card)
                seen |= keys(card)
                continue
            card = {k: v for k, v in card.items() if k not in STALE}
            if origin not in ("found", "direct"):
                card.pop("origin", None)
            card["carried"] = card.get("carried", 0) + 1
            with open(os.path.join(cards, free_name(cards, name)), "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)
            seen |= keys(card)
            carried += 1
            print(f"  CARRIED: {card.get('title')}")
        # What a newer run decided about a posting (a page, a drop) stands over an older run's copy of it.
        seen |= set().union(*(keys(card) for _, card in found))
        for card in never_read(before, board_type):
            if keys(card) & seen or rejected.job_key(card["link"]) in ledger:
                continue
            card["carried"] = 1
            with open(os.path.join(cards, free_name(cards, card["slug"] + ".json")), "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)
            seen |= keys(card)
            carried += 1
            print(f"  CARRIED, never read: {card.get('title')}")
    with open(done, "w", encoding="utf-8") as f:
        f.write(f"{carried}\n")
    print(f"{carried} roles carried over from {', '.join(map(os.path.basename, runs)) or 'no earlier run'}")


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
