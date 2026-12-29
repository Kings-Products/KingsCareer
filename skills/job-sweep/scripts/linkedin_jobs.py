#!/usr/bin/env python3
"""Reads LinkedIn Jobs through its public guest search, with no login and no model: the plugin's own reader for the
one source it ships.

  linkedin_jobs.py --terms "term one,term two" [--since YYYY-MM-DD] [--mode remote|hybrid|on-site|any]
                   [--location TEXT] [--pace SECONDS]

Prints one JSON object, as the sources runner's contract asks: {"total", "jobs": [{"title", "company", "link",
"location", "remote", "date", "term"}]}, plus "incomplete": "<why>" when the read stopped before the end.

- Window: `--since` (else KINGS_SINCE, else the last 24 hours) becomes the search's time filter.
- Work mode: `remote` (default), `hybrid`, `on-site` or `any`. Location: any text LinkedIn accepts (default
  `Worldwide`).
- 10 postings per page; the guest search stops answering past offset 990, so a term holds at most 100 pages. Results
  come by relevance: a term ends at the first empty page, or after two pages in a row with no title that holds a word
  of the terms (past that point the search only returns unrelated roles).
- Resume: KINGS_RESUME holds `{"<location>|<mode>|<term>": next offset or null}`; after every page the jobs and each
  term's next offset are appended to KINGS_PROGRESS, so a run cut short continues where it stopped. Two lines of
  one script (another location or mode) never share a resume point.
- Polite: one request at a time, `--pace` seconds apart (default 2). One 429 waits 30 seconds; a second 429, a
  login wall (`authwall`, 401, 403, 999) or a redirect to a login page **stops the read**: the LinkedIn pause file is
  written (lib/linkedin_pause.py), the jobs read so far are returned with "paused" (the reason) and "incomplete",
  and nothing retries around it. A connection failure or a 5xx that lasts after one retry also stops the read with
  "incomplete", but writes no pause: it says nothing about the account.
- It does not start at all while the pause file holds today's date ("paused" again).

Python 3.9+, standard library only (`curl` for the requests).
"""
import argparse
import datetime
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "lib"))
import linkedin_pause  # noqa: E402

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=%s&f_TPR=r%d%s&location=%s&start=%d"
MODES = {"remote": "&f_WT=2", "hybrid": "&f_WT=3", "on-site": "&f_WT=1", "any": ""}
MAX_START = 990
LEVEL_WORDS = {"senior", "junior", "sr", "jr", "lead", "staff", "principal", "mid", "pleno"}
# Level words that are also a job's name, when they end the term ("school principal").
ROLE_LEVEL_WORDS = {"lead", "staff", "principal"}
STOP_WORDS = {"the", "and", "for", "of"}
WALL = ("authwall", "uas/login", "checkpoint/challenge")


class Stop(Exception):
    """LinkedIn refused: the read ends here and the pause is written."""


class Failed(Exception):
    """LinkedIn could not be reached: the read ends here, and no pause is written."""


def fetch(url):
    """(HTTP status or 0, final URL, body)."""
    run = subprocess.run(["curl", "-sL", "--compressed", "-m", "25", "-A", UA, "-H", "Accept-Language: en",
                          "-w", "\n%{http_code} %{url_effective}", url], capture_output=True)
    body, _, tail = run.stdout.decode("utf-8", "replace").rpartition("\n")
    code, _, final = tail.partition(" ")
    return (int(code) if code.isdigit() else 0), final or url, body


def get(url, sleep=None):
    """The page's HTML, or "" past the last result. Raises Stop on a refusal, Failed when it can't be reached; waits
    once on a first 429."""
    sleep = sleep or time.sleep
    for attempt in range(2):
        status, final, body = fetch(url)
        if status == 429:
            if attempt == 0:
                sleep(30)
                continue
            raise Stop("HTTP 429 twice in a row from the LinkedIn guest search")
        if status in (401, 403, 999) or any(w in final for w in WALL) or any(w in body[:2000] for w in WALL):
            raise Stop("LinkedIn answered with a login wall (HTTP %s)" % status)
        if status == 400:
            return ""  # past the last result the guest API answers 400 instead of an empty page
        if status >= 500 or status == 0:
            if attempt == 0:
                sleep(5)
                continue
            raise Failed("LinkedIn kept failing (HTTP %s)" % status)
        return body
    return ""


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split()) or None


def parse(page, term, remote):
    jobs = []
    for card in page.split("<li>")[1:]:
        m = re.search(r"urn:li:jobPosting:(\d+)", card)
        if not m:
            continue
        def pick(pattern):
            return clean((re.search(pattern, card, re.S) or [None, ""])[1])

        jobs.append({"title": pick(r'base-search-card__title">(.*?)</h3>'),
                     "company": pick(r'base-search-card__subtitle">(.*?)</h4>'),
                     "link": "https://www.linkedin.com/jobs/view/%s/" % m.group(1),
                     "location": pick(r'job-search-card__location">(.*?)</span>'),
                     "remote": True if remote else None,
                     "date": (re.search(r'<time[^>]*datetime="(\d{4}-\d\d-\d\d)"', card) or [None, None])[1], "term": term})
    return jobs


def relevance(terms):
    """A title check built from the terms themselves: any significant word of any term, whole word, any case.
    A level word counts only when its term has nothing else, or as the job's name at the end of the term."""
    words = set()
    for term in terms:
        found = [w for w in re.findall(r"\w+", term.lower()) if len(w) > 1 and w not in STOP_WORDS]
        core = {w for w in found if w not in LEVEL_WORDS}
        if core and found[-1] in ROLE_LEVEL_WORDS:
            core.add(found[-1])
        words.update(core or found)
    if not words:
        return lambda title: True
    rx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(words)) + r")(?!\w)", re.I)
    return lambda title: bool(rx.search(title or ""))


def window_seconds(since, today=None):
    today = today or datetime.date.today()
    try:
        days = (today - datetime.date.fromisoformat(since)).days + 1 if since else 1
    except ValueError:
        days = 1
    return max(1, min(days, 90)) * 86400


def resume_key(location, mode, term):
    return "%s|%s|%s" % (location, mode, term)


def read(terms, since, mode, location, pace, resume, progress, getter=get, sleep=None):
    """Reads every term. Returns (jobs by link, why it stopped or None, whether LinkedIn refused)."""
    sleep = sleep or time.sleep
    seconds, relevant = window_seconds(since), relevance(terms)
    # The other lines of the script keep their points in the same dict, so each line carries them forward.
    starts = dict(resume)
    for t in terms:
        starts.setdefault(resume_key(location, mode, t), 0)
    out, why, refused = {}, None, False
    for term in terms:
        key = resume_key(location, mode, term)
        start, misses = starts[key], 0
        while start is not None and start <= MAX_START:
            url = URL % (urllib.parse.quote(term), seconds, MODES[mode], urllib.parse.quote(location), start)
            try:
                jobs = parse(getter(url, sleep), term, mode == "remote")
            except (Stop, Failed) as stop:
                why, refused = str(stop), isinstance(stop, Stop)
                break
            misses = 0 if any(relevant(j["title"]) for j in jobs) else misses + 1
            start = None if not jobs or misses == 2 else start + 10
            starts[key] = start
            for j in jobs:
                if j["link"] in out:
                    if term not in out[j["link"]]["term"].split(", "):
                        out[j["link"]]["term"] += ", " + term
                else:
                    out[j["link"]] = j
            if progress:
                with open(progress, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"jobs": jobs, "resume": dict(starts)}) + "\n")
            if start is not None:
                sleep(pace)
        if why:
            break
    return out, why, refused


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--terms", required=True)
    p.add_argument("--since", default=os.environ.get("KINGS_SINCE") or "")
    p.add_argument("--mode", choices=sorted(MODES), default="remote")
    p.add_argument("--location", default="Worldwide")
    p.add_argument("--pace", type=float, default=2.0)
    args = p.parse_args(argv)
    terms = [t.strip() for t in args.terms.split(",") if t.strip()]
    if not terms:
        print(json.dumps({"error": "no search terms"}))
        return 1
    pause = linkedin_pause.read(linkedin_pause.pause_path())
    if pause:
        why = "LinkedIn is paused today: " + pause[1]
        print(json.dumps({"total": 0, "jobs": [], "incomplete": why, "paused": why}))
        return 0
    resume = json.loads(os.environ.get("KINGS_RESUME") or "null") or {}
    jobs, why, refused = read(terms, args.since, args.mode, args.location, args.pace, resume, os.environ.get("KINGS_PROGRESS"))
    result = {"total": len(jobs), "jobs": list(jobs.values())}
    if why and refused:
        note = ""
        try:
            linkedin_pause.write(linkedin_pause.pause_path(), why)
        except linkedin_pause.PauseFileError as e:
            note = "; the pause was NOT written: %s" % e
        result["paused"] = why
        result["incomplete"] = "LinkedIn refused, paused for today (%s); read %d postings%s" % (why, len(jobs), note)
    elif why:
        result["incomplete"] = "%s; read %d postings, no pause written" % (why, len(jobs))
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
