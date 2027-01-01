#!/usr/bin/env python3
"""Turns the scripted sources' results into sweep cards, so they join the agents' cards for dedupe.

Usage: script_cards.py <run dir>      (reads <run>/scripts/script-results.json from `sources.py run`)

For every matching job: a link already in Notion (vagas_index.py --known) is only counted in
<run>/known-by-link.tsv; any other gets a card in <run>/cards/ with the "found" fields and the
posting's literal text from fetch_posting.py. A company board names the company; any other source
(an aggregator, a job board) takes it from the job's "company" field when the script gives one, or else
from the posting's page when fetch_posting.py reads it there, or else
leaves it to the `sweep-verifier` agent, and marks the card "aggregator",
as the agents' cards from such sources are. A posting whose text can't be fetched, or whose page says it is closed, gets no card and
is listed in <run>/scripts/no-text.tsv, for no_text.py. A title of another stack only (the profile's "Other-stack terms" with none of its "Target terms", see
target_rule.py) is dropped here, as a sweeper would. A title with one of the "Check-the-description terms" and no
target term is decided by the text. No target term in the full text of the employer's own page (a company board or a
hiring system) → filed as `not-target`, with no card; a target term → a normal card; anything less certain keeps the
mark `check_description` for the later steps. No text → <run>/scripts/no-text.tsv, like any posting. These are read
after the target titles, in batches, each one saved as it is read; with that row, the last column of no-text.tsv says
`check_description` for such a title. A link an earlier run rejected (rejected.py) is only counted,
and a posting older than the profile's Freshness is filed there as `old`, with no card.
Prints the counts.
"""
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from career_profile import schema  # noqa: E402  first: it puts the folder of target_rule on the path
import rejected  # noqa: E402
import target_rule  # noqa: E402
from link_keys import link_key, role_key  # noqa: E402
import vagas_index  # noqa: E402
FETCH = os.path.join(HERE, "..", "..", "..", "opportunity-log", "scripts", "fetch_posting.py")


def slug(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:80]


def file_name(name, link):
    """The card's file, one per job: the links of a site may all end alike (`?utm_source=api`), several jobs may share
    a careers page, and `slug` cuts a long title and drops other alphabets. So the code covers the whole of both."""
    return f"{slug(name)}-{hashlib.sha256(f'{link} {name}'.encode()).hexdigest()[:10]}"


def job_id(link, title):
    """What tells one job from another: its link, and on a page several jobs share the role too."""
    return rejected.job_key(link) or link_key(link) + "|" + role_key(title or "")


def dropped_by_title(target, board, title):
    """What this script drops, and for a job site what refine_cards.py would: no text is needed for that."""
    if target.other_stack_only(title) or target.has_check_word(title) and not target.check_title(title):
        return True
    return not board and not target.check_title(title) and not target.is_target_role(title)


def rows(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [line.rstrip("\n").split("\t") for line in f if line.strip()]


def no_text_jobs(run):
    """(source, job) of each line of the run's no-text.tsv, with what the scripts' results say of it."""
    try:
        with open(os.path.join(run, "scripts", "script-results.json"), encoding="utf-8") as f:
            listed = {(j["link"], j.get("title")): (r, j) for r in json.load(f) for j in r.get("jobs", [])}
    except (OSError, ValueError):
        listed = {}
    return [listed.get((row[0], row[2])) or ({"name": row[1]}, {"link": row[0], "title": row[2]})
            for row in rows(os.path.join(run, "scripts", "no-text.tsv")) if len(row) > 2]


def done_ids(run):
    """Job id -> outcome of what no_text.py has ended in this run."""
    return {row[0]: row[1] for row in rows(os.path.join(run, "scripts", "no-text-done.tsv")) if len(row) > 1}


def known(links):
    out = subprocess.run(["python3", "-I", os.path.join(HERE, "vagas_index.py"), "--known", *links],
                         capture_output=True, text=True).stdout
    return {line.split()[1] for line in out.splitlines() if line.startswith("KNOWN ")}


# Many sites side by side, but only a couple of requests per site at a time: a site hit by eight at once
# (big job sites) refuses most of them and they ended up read in the browser.
WORKERS = 16
PER_SITE = 2
RETRY_PAUSE = 15
BATCH = 50
_sites = {}
_sites_lock = threading.Lock()
_linkedin_refused = threading.Event()  # set by the first refusal: the rest of the run leaves LinkedIn alone


RUN = None  # the run folder, once main knows it


def linkedin(link):
    return "linkedin.com/" in link


def site_slot(link):
    host = urlsplit(link).netloc.lower().removeprefix("www.")
    with _sites_lock:
        return _sites.setdefault(host, threading.Semaphore(PER_SITE))


def fetch_politely(link):
    with site_slot(link):
        if linkedin(link) and _linkedin_refused.is_set():
            return None
        return fetch(link)


def fetch_all(links):
    """Texts by link; what fails the first time is tried once more, one request per site, after a pause. Never
    LinkedIn, asked once: after it refuses, its links come back with no text."""
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        texts = dict(zip(links, pool.map(fetch_politely, links)))
    missing = [link for link in links if not texts[link] and not linkedin(link)]
    if missing:
        time.sleep(RETRY_PAUSE)
        global PER_SITE
        usual, PER_SITE = PER_SITE, 1
        _sites.clear()
        with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
            texts.update(zip(missing, pool.map(fetch_politely, missing)))
        PER_SITE = usual
        _sites.clear()
    return texts


def fetch(link):
    try:
        out = subprocess.run(["python3", "-I", FETCH, link], capture_output=True, text=True, timeout=120).stdout
        data = json.loads(out)
        if data.get("error") == "refused":
            _linkedin_refused.set()
            if RUN:
                rejected.note_linkedin_refusal(RUN)
        return data if data.get("text") else None
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        return None


def text_of(value):
    return value.strip() if isinstance(value, str) else ""


def card_of(source, job, posting):
    """The card of one job of a source, from the posting's text (empty when nobody read it; see no_text.py)."""
    board = source.get("type") == schema("sources").option("type", "board")
    # A source that lists many employers names each one in the job's own "company" field, or else the posting's
    # page does.
    company = source["name"] if board else text_of(job.get("company")) or text_of(posting.get("company")) or None
    card = {"slug": file_name(f"{company or source['name']} {job['title']}", job["link"]),
            "source": source["name"],
            "title": f"{company} → {job['title']}" if company else job["title"],
            "empresa": company, "link": job["link"], "post": None, "email": None,
            "pais": None, "local": job.get("location") or posting.get("location"),
            "criacao": job.get("date") or job.get("posted") or posting.get("posted_at"),
            "description_header": " — ".join(p for p in (posting.get("title"), posting.get("location")) if p),
            "description": posting.get("text") or "", "found_by": "script"}
    if not board:
        card["aggregator"] = True
    return card


def carded_links(run):
    links = set()
    for name in os.listdir(os.path.join(run, "cards")):
        try:
            with open(os.path.join(run, "cards", name), encoding="utf-8") as f:
                links.add(json.load(f).get("link"))
        except (OSError, ValueError, AttributeError):
            continue
    return links


def main():
    if {"-h", "--help"} & set(sys.argv[1:]):   # never taken for a run folder
        print(__doc__)
        return
    global RUN
    run = RUN = sys.argv[1]
    if rejected.linkedin_refused(run):
        _linkedin_refused.set()
    names = schema("sources")
    results = json.load(open(os.path.join(run, "scripts", "script-results.json")))
    jobs = [(r, j) for r in results for j in r.get("jobs", [])]
    target = target_rule.load()
    other = [(r, j) for r, j in jobs if target.other_stack_only(j["title"])]
    jobs = [(r, j) for r, j in jobs if (r, j) not in other]
    # A check word earns a reading only on a title that nothing in the profile excludes. A target title of a company
    # board is read even with an excluded word ("iOS Engineer, Marketing Team"): whoever reads the posting decides.
    weak = [(r, j) for r, j in jobs if target.has_check_word(j["title"]) and not target.check_title(j["title"])]
    jobs = [(r, j) for r, j in jobs if (r, j) not in weak]
    seen = known([j["link"] for _, j in jobs]) if jobs else set()

    def too_old(job, date):
        """A posting whose page is closed is let through whatever its date: listed again, it may have opened again."""
        return target.too_old(date, day) and vagas_index.link_key(job["link"]) not in closed

    def drop(source, job):
        """Whether the job needs no reading: rejected on an earlier run, or too old by the list's own date."""
        if rejected.job_key(job["link"]) in ledger:
            counts["rejected"] += 1
            return True
        if too_old(job, job.get("date")):
            old.append(("old", job["link"], job["title"], source["name"]))
            return True
        return False

    os.makedirs(os.path.join(run, "cards"), exist_ok=True)
    counts = {"matching": len(jobs) + len(other) + len(weak), "other_stack": len(other), "known": 0, "rejected": 0, "old": 0, "cards": 0, "no_text": 0}
    off_target = []
    day, old = rejected.run_date(run), []
    ledger, closed = rejected.ledger(day), vagas_index.closed_pages()
    with open(os.path.join(run, "known-by-link.tsv"), "a") as known_log:
        for source, job in jobs:
            if job["link"] in seen and rejected.job_key(job["link"]) not in ledger:
                known_log.write(f"{job['link']}\t{source['name']}\t{job['title']}\n")
                counts["known"] += 1
    todo = [(s, j) for s, j in jobs if not drop(s, j) and j["link"] not in seen]
    marked = [(s, j) for s, j in todo if target.check_title(j["title"])]
    todo = [pair for pair in todo if pair not in marked]
    target_rule.log_dropped(run, [(j["link"], s["name"], j["title"], "excluded term" if target.excluded(j["title"])
                                   else "ambiguous term") for s, j in weak])
    if target.check:
        done = carded_links(run)
        marked = [(s, j) for s, j in marked if j["link"] not in done]
    # The target titles first, then the marked ones: a run cut short keeps every batch it finished.
    batches = [todo] + [marked[i:i + BATCH] for i in range(0, len(marked), BATCH)]
    with open(os.path.join(run, "scripts", "no-text.tsv"), "w") as no_text:
        for batch in batches:
            texts = fetch_all(list(dict.fromkeys(j["link"] for _, j in batch)))
            dropped_now = []
            for source, job in batch:
                posting = texts[job["link"]]
                # Closed on the page that was read: no_text.py looks for it on the employer's own board.
                if not posting or posting.get("closed"):
                    column = ("\tcheck_description" if target.check_title(job["title"]) else "\t") if target.check else ""
                    no_text.write(f"{job['link']}\t{source['name']}\t{job['title']}{column}\n")
                    counts["no_text"] += 1
                    continue
                if too_old(job, posting.get("posted_at")):
                    old.append(("old", job["link"], job["title"], source["name"]))
                    continue
                board = source.get("type") == names.option("type", "board")
                found = None
                if target.check_title(job["title"]):
                    found = target.judge(posting["text"], board or target_rule.is_full_text(job["link"]))
                if found == "drop":
                    off_target.append(("not-target", job["link"], job["title"], source["name"]))
                    dropped_now.append((job["link"], source["name"], job["title"], "no target term"))
                    continue
                card = card_of(source, job, posting)
                if found:
                    card["check_description"] = found != "keep"
                json.dump(card, open(os.path.join(run, "cards", card["slug"] + ".json"), "w"), ensure_ascii=False, indent=1)
                counts["cards"] += 1
            no_text.flush()
            rejected.record(old + off_target, day)
            target_rule.log_dropped(run, dropped_now)
    counts["old"] = len(old)
    print(f"{counts['matching']} matching jobs from scripts: {counts['other_stack']} another stack only, "
          f"{counts['known']} already in Notion, {counts['rejected']} rejected on an earlier run, {counts['old']} too old, "
          f"{counts['cards']} cards written, {counts['no_text']} without text (scripts/no-text.tsv)")
    if target.check:
        print(f"check-the-description titles: {len(off_target)} dropped by their description (no target term), "
              f"{len(weak)} dropped by their title (scripts/check-dropped-titles.tsv)")


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
