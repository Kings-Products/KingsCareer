#!/usr/bin/env python3
"""The postings a sweep read and dropped, kept so no later run reads and judges them again.

They live in one markdown table, `rejected.md` in the profile folder, whatever the pipeline format is:

  | Date | Reason | Posting | Source | Link |

  rejected.py collect <run>            file what the run dropped: every `<run>/rejected/*.tsv` line
                                       (reason, link, title, source; tab-separated) and every card with
                                       `verdict: "skip"` (moved to <run>/cards-rejected/) or in <run>/cards-not-target/
  rejected.py check <link> [<link> …]  prints "REJECTED <link> <reason> on <date>" or "NEW <link>"

Reasons. Final ones are never read again: `old`, `closed`, `not-target`, `evergreen`. The others say the posting
could not be read (`blocked`, `login`, `unreadable`): it comes back on the next run, and only after failing on
MAX_TRIES different days is it given up, which `collect` prints so the report can tell the user. To have a posting
judged again, delete its row. Python 3.9+, standard library only.
"""
import datetime, glob, json, os, re, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "notion"))
from career_profile import profile_dir  # noqa: E402
from link_keys import link_key  # noqa: E402

FINAL = ("old", "closed", "not-target", "evergreen")
RETRY = ("blocked", "login", "unreadable")
MAX_TRIES = 5
HEADER = ("# Rejected postings\n\nPostings the sweeps read and dropped, so they are not read again. Written by the "
          "plugin's `rejected.py`;\ndelete a row to have its posting judged again.\n\n"
          "| Date | Reason | Posting | Source | Link |\n|---|---|---|---|---|\n")


def path():
    return os.path.join(profile_dir(), "rejected.md")


def run_date(run):
    m = re.search(r"run-(\d{4}-\d{2}-\d{2})", os.path.basename(os.path.normpath(run)))
    return m.group(1) if m else datetime.date.today().isoformat()


def rows():
    """(date, reason, title, source, link) of each row of the table; [] when there is no file."""
    try:
        with open(path(), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if len(cells) == 5 and cells[1] in FINAL + RETRY:
            out.append((cells[0], cells[1], cells[2], cells[3], cells[4].strip("<>").replace("%7C", "|")))
    return out


def ledger():
    """Link key -> (date, reason) of the postings not to read again."""
    out, tries = {}, {}
    for date, reason, _, _, link in rows():
        key = link_key(link)
        if reason in FINAL:
            out[key] = (date, reason)
        else:
            tries.setdefault(key, set()).add(date)
            if len(tries[key]) >= MAX_TRIES:
                out.setdefault(key, (date, f"{reason}, {MAX_TRIES} tries"))
    return out


def text_cell(value):
    return re.sub(r"\s+", " ", str(value or "").replace("|", "/")).strip()


def record(entries, date):
    """Adds (reason, link, title, source) entries to the table; returns (added, given up). A posting already
    decided is left alone, and one that could not be read counts once per day."""
    done, seen = ledger(), {(d, link_key(link)) for d, _, _, _, link in rows()}
    added = []
    for reason, link, title, source in entries:
        key = link_key(link)
        if reason not in FINAL + RETRY:
            raise ValueError(f"unknown reason {reason!r} for {link} (use {', '.join(FINAL + RETRY)})")
        if not key or key in done or (reason in RETRY and (date, key) in seen):
            continue
        seen.add((date, key))
        if reason in FINAL:
            done[key] = (date, reason)
        added.append((date, reason, text_cell(title), text_cell(source), f"<{link.strip().replace('|', '%7C')}>"))
    if added:
        new = not os.path.exists(path())
        with open(path(), "a", encoding="utf-8") as f:
            f.write((HEADER if new else "") + "".join("| " + " | ".join(row) + " |\n" for row in added))
    after = ledger()
    given_up = [a for a in added if a[1] in RETRY and link_key(a[4].strip("<>")) in after]
    return added, given_up


def skipped_cards(run):
    """(path, entry) of the cards the run dropped."""
    for file in sorted(glob.glob(os.path.join(run, "cards", "*.json")) + glob.glob(os.path.join(run, "cards-not-target", "*.json"))):
        with open(file, encoding="utf-8") as f:
            card = json.load(f)
        by_rule = os.path.basename(os.path.dirname(file)) == "cards-not-target"
        if by_rule or card.get("verdict") == "skip":
            reason = "not-target" if by_rule else card.get("reason") or ""
            yield file, (reason, card.get("link") or "", card.get("title"), card.get("source"))


def collect(run):
    entries, bad = [], []
    for file in sorted(glob.glob(os.path.join(run, "rejected", "*.tsv"))):
        with open(file, encoding="utf-8") as f:
            for line in f:
                cells = (line.rstrip("\n").split("\t") + ["", "", ""])[:4]
                if line.strip():
                    (entries if cells[0] in FINAL + RETRY and cells[1] else bad).append(tuple(cells))
    for file, entry in skipped_cards(run):
        if entry[0] not in FINAL + RETRY:
            bad.append(entry)   # left in cards/: a reason nobody can read later is not a decision
            continue
        entries.append(entry)
        if os.path.basename(os.path.dirname(file)) == "cards":
            os.makedirs(os.path.join(run, "cards-rejected"), exist_ok=True)
            shutil.move(file, os.path.join(run, "cards-rejected", os.path.basename(file)))
    added, given_up = record(entries, run_date(run))
    final = sum(1 for a in added if a[1] in FINAL)
    print(f"{len(added)} postings filed in {path()}: {final} not to be read again, {len(added) - final} to retry")
    for a in given_up:
        print(f"  GIVEN UP after {MAX_TRIES} days: {a[2]} — {a[1]} — {a[4]}")
    for b in bad:
        print(f"  NOT FILED, no valid reason: {b[2] or b[1]} ({b[0] or 'empty'}); use {', '.join(FINAL + RETRY)}")
    return 1 if bad else 0


def main(argv):
    if len(argv) == 2 and argv[0] == "collect":
        return collect(argv[1])
    if len(argv) >= 2 and argv[0] == "check":
        found = ledger()
        for link in argv[1:]:
            hit = found.get(link_key(link))
            print(f"REJECTED {link} {hit[1]} on {hit[0]}" if hit else f"NEW {link}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
