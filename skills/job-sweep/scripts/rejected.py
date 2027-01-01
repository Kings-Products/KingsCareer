#!/usr/bin/env python3
"""The postings a sweep read and dropped, kept so no later run reads and judges them again.

They live in one markdown table, `rejected.md` in the profile folder, whatever the pipeline format is:

  | Date | Reason | Posting | Source | Link |

  rejected.py collect <run>            file what the run dropped: every `<run>/rejected/*.tsv` line
                                       (reason, link, title, source; tab-separated) and every card with
                                       `verdict: "skip"` (moved to <run>/cards-rejected/) or in <run>/cards-not-target/,
                                       and every new card nobody can apply to (`apply`: gone, blocked). Run it after
                                       the pages are created
  rejected.py check <link> [<link> …]  prints "REJECTED <link> <reason> on <date>" or "NEW <link>"

Reasons. Final ones are not read again: `old`, `not-target`, `evergreen`, and `closed` for CLOSED_DAYS days, since a
posting may open again. The others say the posting
could not be read (`blocked`, `login`, `unreadable`): it is read again when its source lists it again, and only after
failing on MAX_TRIES different days is it given up, which `collect` prints so the report can tell the user. To have a posting
judged again, delete its row. A `not-target` row is final only for the search that dropped it: its Source cell
carries the targeting's fingerprint in a comment (target_rule.py), and a row with none belongs to the search in force
when this was first read. A run whose targeting was edited after it started files no `not-target` posting. The aggregator links that led to a posting (`via`) are filed with it.
A page shared by several jobs (a careers page, a board's list) is never filed. Python 3.9+, standard library only.
"""
import datetime
import glob
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "notion"))
from career_profile import profile_dir  # noqa: E402
from link_keys import link_key  # noqa: E402

FINAL = ("old", "closed", "not-target", "evergreen")
RETRY = ("blocked", "login", "unreadable")
MAX_TRIES = 5
CLOSED_DAYS = 30
# Addresses that name no job: a careers page or a board's own list, whatever comes before it.
LISTS = re.compile(r"(^|/)(careers?|jobs?|vagas|carreiras?|vacancies|join-us|openings?|positions?|(open|current)-(roles?|positions?|jobs?)|"
                   r"job-openings|work-with-us|trabalhe-conosco)$")
BOARD_ROOT = re.compile(r"(greenhouse\.io|lever\.co|ashbyhq\.com|smartrecruiters\.com|workable\.com)(/[^/]+)?$")
SEARCH = re.compile(r"\s*<!-- search ([0-9a-f]+) -->")
HEADER = ("# Rejected postings\n\nPostings the sweeps read and dropped, so they are not read again. Written by the "
          "plugin's `rejected.py`;\ndelete a row to have its posting judged again. A `not-target` row\n"
          "counts only while the targeting that dropped it is still yours.\n\n"
          "| Date | Reason | Posting | Source | Link |\n|---|---|---|---|---|\n")


def path():
    return os.path.join(profile_dir(), "rejected.md")


def run_date(run):
    m = re.search(r"run-(\d{4}-\d{2}-\d{2})", os.path.basename(os.path.normpath(run)))
    return m.group(1) if m else datetime.date.today().isoformat()


def rows():
    """(date, reason, title, source, link, search) of each row of the table; [] when there is no file. `search`
    is the targeting fingerprint of the row, None when it has none."""
    try:
        with open(path(), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if len(cells) == 5 and cells[1] in FINAL + RETRY:
            search = SEARCH.search(cells[3])
            out.append((cells[0], cells[1], cells[2], SEARCH.sub("", cells[3]), cells[4].strip("<>").replace("%7C", "|"),
                        search.group(1) if search else None))
    return out


def job_key(link):
    """The posting's key in the table, "" for a page several jobs share."""
    key = link_key(link)
    if "://" in key and "?" not in key and "#" not in key:
        path = key.split("://", 1)[1].partition("/")[2]
        if not path or LISTS.search(path) or BOARD_ROOT.search(key):
            return ""
    return key


def ledger(today=None):
    """Link key -> (date, reason) of the postings not to read again on that day (ISO date; the current one by default)."""
    today = datetime.date.fromisoformat(today) if today else datetime.date.today()
    reopen = (today - datetime.timedelta(days=CLOSED_DAYS)).isoformat()
    out, tries = {}, {}
    table = rows()
    if any(row[1] == "not-target" for row in table):
        import target_rule  # here: it imports this module
        current, unmarked = target_rule.fingerprint(), target_rule.search_state()["rows"]
    for date, reason, _, _, link, search in table:
        key = job_key(link)
        if not key or reason == "closed" and date <= reopen or reason == "not-target" and (search or unmarked) != current:
            continue
        if reason in FINAL:
            out[key] = (date, reason)
        else:
            tries.setdefault(key, set()).add(date)
            if len(tries[key]) >= MAX_TRIES:
                out.setdefault(key, (date, f"{reason}, {MAX_TRIES} tries"))
    return out


def text_cell(value):
    return re.sub(r"\s+", " ", str(value or "").replace("|", "/")).strip()


def record(entries, date, run=None):
    """Adds (reason, link, title, source) entries to the table; returns (added, given up). A posting already
    decided is left alone, and one that could not be read counts once per day. `run`: the run folder; no
    `not-target` entry is filed when the targeting is no longer the one it started with."""
    import target_rule  # here: it imports this module
    search = run and target_rule.run_search(run)
    if search and search["rows"] != target_rule.fingerprint():
        # Neither search is sure to be the one that dropped it (the edit may be undone): read it again.
        kept = [entry for entry in entries if entry[0] != "not-target"]
        if len(kept) < len(entries):
            print(f"{len(entries) - len(kept)} not-target links not filed: the search changed during this run")
        entries = kept
    done, seen = ledger(date), {(d, job_key(link)) for d, _, _, _, link, _ in rows()}
    added = []
    for reason, link, title, source in entries:
        key = job_key(link)
        if reason not in FINAL + RETRY:
            raise ValueError(f"unknown reason {reason!r} for {link} (use {', '.join(FINAL + RETRY)})")
        if not key or key in done or (reason in RETRY and (date, key) in seen):
            continue
        seen.add((date, key))
        if reason in FINAL:
            done[key] = (date, reason)
        source = text_cell(source)
        if reason == "not-target":
            source += f" <!-- search {target_rule.fingerprint()} -->"
        added.append((date, reason, text_cell(title), source, f"<{link.strip().replace('|', '%7C')}>"))
    if added:
        new = not os.path.exists(path())
        with open(path(), "a", encoding="utf-8") as f:
            f.write((HEADER if new else "") + "".join("| " + " | ".join(row) + " |\n" for row in added))
    after = ledger(date)
    given_up = [a for a in added if a[1] in RETRY and job_key(a[4].strip("<>")) in after]
    return added, given_up


def dead_end(card):
    """The reason of a card nobody can apply to; None for one that can be tried again (paused, not opened yet)."""
    apply = str(card.get("apply") or (card.get("origin") or {}).get("status") or "")
    return "closed" if apply.startswith("gone") else "blocked" if apply.startswith(("blocked", "no way")) else None


def unread(card):
    """A card no script could read and nobody filled since (no_text.py): held, never a page, judged or filed."""
    return bool(card.get("unread")) and not str(card.get("description") or "").strip()


def linkedin_refused(run):
    """Whether a step of this run was already refused by LinkedIn: no later one asks it again."""
    return os.path.exists(os.path.join(run, "scripts", "linkedin-refused"))


def note_linkedin_refusal(run):
    os.makedirs(os.path.join(run, "scripts"), exist_ok=True)
    with open(os.path.join(run, "scripts", "linkedin-refused"), "w", encoding="utf-8") as f:
        f.write("LinkedIn refused a request in this run\n")


def card_entries(card, reason):
    """One entry per link that leads to the posting. The copies for other places share its text, so what the text
    ruled out rules them out too; what was closed or old about one link says nothing about theirs."""
    links = [card.get("link") or "", *(card.get("via") or [])]
    if reason == "not-target" and "check_description" in card:
        links += [copy.get("link") for copy in card.get("copies") or []]
    return [(reason, link, card.get("title"), card.get("source")) for link in [u for u in links if u] or [""]]


def skipped_cards(run):
    """(path, entries) of the cards the run dropped, one entry per link that leads to the posting."""
    for file in sorted(glob.glob(os.path.join(run, "cards", "*.json")) + glob.glob(os.path.join(run, "cards-not-target", "*.json"))):
        with open(file, encoding="utf-8") as f:
            card = json.load(f)
        by_rule = os.path.basename(os.path.dirname(file)) == "cards-not-target"
        if by_rule or card.get("verdict") == "skip":
            reason = "not-target" if by_rule else card.get("reason") or ""
        elif unread(card) and not card.get("created") and str(card.get("apply") or "").startswith("gone"):
            reason = "closed"   # a browser read that it is closed
        elif card.get("verdict") == "new" and not unread(card) and not card.get("created") and dead_end(card):
            reason = dead_end(card)
        else:
            continue
        yield file, card_entries(card, reason)


def collect(run):
    entries, bad = [], []
    for file in sorted(glob.glob(os.path.join(run, "rejected", "*.tsv"))):
        with open(file, encoding="utf-8") as f:
            for line in f:
                cells = (line.rstrip("\n").split("\t") + ["", "", ""])[:4]
                if line.strip():
                    (entries if cells[0] in FINAL + RETRY and cells[1] else bad).append(tuple(cells))
    for file, found in skipped_cards(run):
        if found[0][0] not in FINAL + RETRY:
            bad.append(found[0])   # left in cards/: a reason nobody can read later is not a decision
            continue
        entries += found
        with open(file, encoding="utf-8") as f:
            skipped = json.load(f).get("verdict") == "skip"
        # A card nobody can apply to stays: the create script lists it in not-recorded.tsv, on a resumed run too.
        if skipped and os.path.basename(os.path.dirname(file)) == "cards":
            os.makedirs(os.path.join(run, "cards-rejected"), exist_ok=True)
            shutil.move(file, os.path.join(run, "cards-rejected", os.path.basename(file)))
    added, given_up = record(entries, run_date(run), run)
    final = sum(1 for a in added if a[1] in FINAL)
    print(f"{len(added)} postings filed in {path()}: {final} not to be read again, {len(added) - final} to retry")
    for a in {a[2]: a for a in given_up}.values():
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
            hit = found.get(job_key(link))
            print(f"REJECTED {link} {hit[1]} on {hit[0]}" if hit else f"NEW {link}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
