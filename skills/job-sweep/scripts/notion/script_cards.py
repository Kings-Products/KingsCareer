#!/usr/bin/env python3
"""Turns the scripted sources' results into sweep cards, so they join the agents' cards for dedupe.

Usage: script_cards.py <run dir>      (reads <run>/scripts/script-results.json from `sources.py run`)

For every matching job: a link already in Notion (vagas_index.py --known) is only counted in
<run>/known-by-link.tsv; any other gets a card in <run>/cards/ with the "found" fields and the
posting's literal text from fetch_posting.py. A company board names the company; any other source
(an aggregator, a job board) takes it from the job's "company" field when the script gives one, or else
leaves it to the `sweep-verifier` agent, and marks the card "aggregator",
as the agents' cards from such sources are. A posting whose text can't be fetched gets no card and
is listed in <run>/scripts/no-text.tsv. A title of another stack only (the profile's "Other-stack terms" with none of its "Target terms", see
target_rule.py) is dropped here, as a sweeper would. A title with one of the "Check-the-description terms" and no
target term is decided by the text. No target term in the full text of the employer's own page (a company board or a
hiring system) → filed as `not-target`, with no card; a target term → a normal card; anything less certain keeps the
mark `check_description` for the later steps. No text → <run>/scripts/no-text.tsv, like any posting. These are read
after the target titles, in batches, at most "Check-the-description limit" of them when the profile sets it: what is
not read yet waits in <run>/scripts/check-left.json for the next run. A link an earlier run rejected (rejected.py) is only counted,
and a posting older than the profile's Freshness is filed there as `old`, with no card.
Prints the counts.
"""
import concurrent.futures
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
import vagas_index  # noqa: E402
FETCH = os.path.join(HERE, "..", "..", "..", "opportunity-log", "scripts", "fetch_posting.py")


def slug(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:90]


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


def site_slot(link):
    host = urlsplit(link).netloc.lower().removeprefix("www.")
    with _sites_lock:
        return _sites.setdefault(host, threading.Semaphore(PER_SITE))


def fetch_politely(link):
    with site_slot(link):
        return fetch(link)


def fetch_all(links):
    """Texts by link; what fails the first time is tried once more, one request per site, after a pause."""
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        texts = dict(zip(links, pool.map(fetch_politely, links)))
    missing = [link for link in links if not texts[link]]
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
        return data if data.get("text") else None
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        return None


def left_path(run):
    return os.path.join(run, "scripts", "check-left.json")


def left_over(run):
    """The marked postings the newest earlier run did not get to."""
    parent, name = os.path.split(os.path.abspath(run))
    for earlier in sorted((n for n in os.listdir(parent) if n.startswith("run-") and n < name), reverse=True):
        if os.path.exists(left_path(os.path.join(parent, earlier))):
            with open(left_path(os.path.join(parent, earlier)), encoding="utf-8") as f:
                return json.load(f)
    return []


def save_left(run, pairs):
    with open(left_path(run), "w", encoding="utf-8") as f:
        json.dump([{"source": {k: s.get(k) for k in ("name", "type")}, "job": j} for s, j in pairs], f, ensure_ascii=False)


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
    run = sys.argv[1]
    names = schema("sources")
    results = json.load(open(os.path.join(run, "scripts", "script-results.json")))
    jobs = [(r, j) for r in results for j in r.get("jobs", [])]
    target = target_rule.load()
    if target.check:
        listed = {j["link"] for _, j in jobs}
        jobs = [(e["source"], e["job"]) for e in left_over(run) if e["job"]["link"] not in listed] + jobs
    other = [(r, j) for r, j in jobs if target.other_stack_only(j["title"])]
    jobs = [(r, j) for r, j in jobs if (r, j) not in other]
    # A check word earns a reading only on a title the role checks keep: a search for the word brings every kind.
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
    later = []
    if target.check:
        by_title = [(j["link"], s["name"], j["title"], "excluded term" if target_rule.any_term(target.exclude, j["title"])
                     else "not a development role") for s, j in weak]
        target_rule.log_dropped(run, by_title)
        done = carded_links(run)
        marked = [(s, j) for s, j in marked if j["link"] not in done]
        if target.check_limit is not None:
            marked, later = marked[:target.check_limit], marked[target.check_limit:]
        save_left(run, marked + later)
    # The target titles first, then the marked ones: a run cut short keeps every batch it finished.
    batches = [todo] + [marked[i:i + BATCH] for i in range(0, len(marked), BATCH)]
    with open(os.path.join(run, "scripts", "no-text.tsv"), "w") as no_text:
        for number, batch in enumerate(batches):
            texts = fetch_all(list(dict.fromkeys(j["link"] for _, j in batch)))
            dropped_now = []
            for source, job in batch:
                posting = texts[job["link"]]
                if not posting:
                    no_text.write(f"{job['link']}\t{source['name']}\t{job['title']}\n")
                    counts["no_text"] += 1
                    continue
                if too_old(job, posting.get("posted_at")):
                    old.append(("old", job["link"], job["title"], source["name"]))
                    continue
                board = source.get("type") == names.option("type", "board")
                found = None
                if target.check_title(job["title"]):
                    found = target.judge(posting["text"], board or target_rule.is_hiring_system(job["link"]))
                if found == "drop":
                    off_target.append(("not-target", job["link"], job["title"], source["name"]))
                    dropped_now.append((job["link"], source["name"], job["title"], "no target term"))
                    continue
                # A job board that lists many employers names each one in the job's own "company" field.
                company = source["name"] if board else (job.get("company") or "").strip() or None
                card = {"slug": slug(f"{company or source['name']} {job['title']} {job['link'][-12:]}"),
                        "source": source["name"],
                        "title": f"{company} → {job['title']}" if company else job["title"],
                        "empresa": company, "link": job["link"], "post": None, "email": None,
                        "pais": None, "local": job.get("location") or posting.get("location"),
                        "criacao": job.get("date") or job.get("posted") or posting.get("posted_at"),
                        "description_header": " — ".join(p for p in (posting.get("title"), posting.get("location")) if p),
                        "description": posting["text"], "found_by": "script"}
                if found:
                    card["check_description"] = found != "keep"
                if not board:
                    card["aggregator"] = True
                json.dump(card, open(os.path.join(run, "cards", card["slug"] + ".json"), "w"), ensure_ascii=False, indent=1)
                counts["cards"] += 1
            no_text.flush()
            rejected.record(old + off_target, day)
            target_rule.log_dropped(run, dropped_now)
            if target.check:
                save_left(run, marked[number * BATCH:] + later)
    counts["old"] = len(old)
    print(f"{counts['matching']} matching jobs from scripts: {counts['other_stack']} another stack only, "
          f"{counts['known']} already in Notion, {counts['rejected']} rejected on an earlier run, {counts['old']} too old, "
          f"{counts['cards']} cards written, {counts['no_text']} without text (scripts/no-text.tsv)")
    if target.check:
        print(f"check-the-description titles: {len(off_target)} dropped by their description (no target term), "
              f"{len(weak)} dropped by their title (scripts/check-dropped-titles.tsv), "
              f"{len(later)} over the limit, left for the next run")


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
