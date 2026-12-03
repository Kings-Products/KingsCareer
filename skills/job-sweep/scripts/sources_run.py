#!/usr/bin/env python3
"""Runs the per-source scripts of a job sweep — one script per source, written to ../script-contract.md —
with no model involved, and keeps the folder they live in.

The scripts live in one folder, the profile's **scripts folder** (the "Scripted sources" setting of the
profile index names it):

  <folder>/index.json   one entry per source that has a script:
                        [{"id": "<slug>", "name": "...", "url": "...", "type": "board | aggregator | list",
                          "category": "<ATS or feed, for grouping>", "active": true}]
  <folder>/<id>.txt     the script: lines `ats_list <board URL or method text>` (the shared ATS reader,
                        ats_list.py next to this file), or a Python 3 program (standard library only, or
                        Playwright when the page has no call to replay)

Any store can fill this folder: `set` below writes it from the command line (a profile that keeps its
sources in a markdown page), and a profile that keeps its sources in a database mirrors them here with
its own pull command — same two kinds of file, so `run` reads both the same way.

  run    --scripts DIR --out DIR --terms "ios,swift" [--since YYYY-MM-DD] [--known FILE ...] [--workers N]
         [--health FILE --repair DIR] [--no-playwright] [--only ID ...]
         Runs every active script in parallel and writes OUT/script-results.json, one entry per source:
         {"id", "name", "url", "type", "total", "jobs": [...], "known": <n>, "seconds"} or {..., "error"}.
         `total` is the board's whole count; `jobs` only the ones whose title matches a term (whole words,
         any case) and whose date is on or after --since (a job without a date is kept). --known FILE: a
         text file whose links are already in the pipeline (the markdown pipeline page, for instance) —
         a job whose link is there is counted in "known" and left out of "jobs".
         Every entry without a plain result says why, and those sources go to an agent this run:
         "error" (failed twice: the failures run once more, few at a time, after the rest), "suspect" (it
         answered, but far below its usual total) or "skipped" (a Playwright script where Playwright is
         not installed or is turned off: expected, never an alert).
         --health FILE keeps each source's last good total between runs (what "suspect" compares with).
         --repair DIR gets one <id>.json per source with an "error" or a "suspect" — the queue of
         source-check's "Repair the scripts" — and loses it when the script reads well again.
         --no-playwright (or KINGS_PLAYWRIGHT=off) never uses Playwright, installed or not.
         --only runs just those sources, to confirm a repair; with --accept, what they answer is the new
         normal (the site really has fewer openings now), so it isn't a suspect again.
  set    --scripts DIR <id> <file> [--name N] [--url U] [--type T] [--category C] [--off]
         Copies FILE to DIR/<id>.txt and adds or updates the index entry (active unless --off).
  check  <file> [--terms "ios,swift"]
         Runs one script file alone, as `run` would, and prints what the contract asks to compare:
         total, distinct links, jobs matching the terms, the first jobs — so a new script is checked
         against the page before it is stored.
  list   --scripts DIR
         Prints the index, one line per source.

Python 3.9+, standard library only; Playwright is optional. The scripts are run with `python3 -I` in a scratch folder.
"""
import argparse
import concurrent.futures
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

HERE = os.path.dirname(os.path.abspath(__file__))
ATS_LIST = os.path.join(HERE, "ats_list.py")
SCRIPT_TIMEOUT = 180
RETRY_PAUSE = 20
RETRY_WORKERS = 2
# Each Playwright script opens a browser of its own.
PLAYWRIGHT_WORKERS = 3
USES_PLAYWRIGHT = re.compile(r"^\s*(?:from|import)\s+playwright\b", re.M)
# An empty board is normal for a small company; these say when fewer openings look like a changed page.
EMPTY_AFTER = 5
DROP_AFTER, DROP_TO = 20, 0.3
# Query parameters that identify the posting itself; everything else (tracking, source tags) is dropped
# when two links are compared.
ID_PARAMS = {"gh_jid", "jobid", "job_id", "id", "job", "currentjobid", "jobreqid", "req", "p", "pid", "jobseqno"}


def normalize(link):
    """A link stripped of what differs between copies of the same posting: scheme, tracking, trailing slash."""
    try:
        parts = urlsplit(link.strip())
    except ValueError:
        return link.strip().lower()
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() in ID_PARAMS]
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/")
    return urlunsplit(("", host, path, urlencode(sorted(query)), "")).lstrip("/").lower()


def known_links(files):
    links = set()
    for path in files:
        with open(path, encoding="utf-8", errors="replace") as f:
            for found in re.findall(r"https?://[^\s<>\")\]|]+", f.read()):
                links.add(normalize(found))
    return links


def index_path(scripts):
    return os.path.join(scripts, "index.json")


def load_index(scripts):
    path = index_path(scripts)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_index(scripts, index):
    os.makedirs(scripts, exist_ok=True)
    with open(index_path(scripts), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
        f.write("\n")


def run_code(code, scratch):
    """Runs one script's code (ats_list lines or a Python program); returns (total, jobs) or raises."""
    lines = [l.strip() for l in code.splitlines() if l.strip() and not l.strip().startswith("#")]
    if lines and all(l.startswith("ats_list ") for l in lines):
        outputs = [subprocess.run([sys.executable, "-I", ATS_LIST, l[len("ats_list "):].strip()],
                                  capture_output=True, text=True, cwd=scratch, timeout=SCRIPT_TIMEOUT).stdout
                   for l in lines]
    else:
        path = os.path.join(scratch, "script.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        outputs = [subprocess.run([sys.executable, "-I", path], capture_output=True, text=True,
                                  cwd=scratch, timeout=SCRIPT_TIMEOUT).stdout]
    total, jobs = 0, []
    for out in outputs:
        data = json.loads(out)
        if "error" in data:
            raise ValueError(data["error"])
        total += int(data["total"])
        jobs += list(data["jobs"])
    return total, jobs


def term_filter(terms):
    terms = [t.strip() for t in terms.split(",") if t.strip()] if terms else []
    if not terms:
        return lambda title: True
    rx = re.compile(r"(?<![\w])(" + "|".join(re.escape(t) for t in terms) + r")(?![\w])", re.I)
    return lambda title: bool(rx.search(title or ""))


def run_one(source, code, terms, since, known):
    started = time.time()
    result = {"id": source["id"], "name": source.get("name", source["id"]), "url": source.get("url", ""),
              "type": source.get("type", "")}
    matches = term_filter(terms)
    try:
        with tempfile.TemporaryDirectory() as scratch:
            total, jobs = run_code(code, scratch)
    except subprocess.TimeoutExpired:
        result["error"] = "timed out after %ss" % SCRIPT_TIMEOUT
    except (ValueError, KeyError, TypeError) as e:
        result["error"] = ("bad output: %s" % e)[:300]
    else:
        jobs = [j for j in jobs if matches(j.get("title"))]
        if since:
            jobs = [j for j in jobs if not j.get("date") or j["date"] >= since]
        seen = [j for j in jobs if normalize(j.get("link") or "") in known]
        jobs = [j for j in jobs if normalize(j.get("link") or "") not in known]
        result.update(total=total, jobs=jobs, known=len(seen))
    result["seconds"] = round(time.time() - started, 1)
    return result


def playwright_ready(allowed):
    """Whether Playwright scripts can run here: allowed, installed, and with a browser that opens."""
    if not allowed or os.environ.get("KINGS_PLAYWRIGHT", "").strip().lower() in ("off", "0", "no", "none"):
        return False
    probe = ("from playwright.sync_api import sync_playwright\n"
             "with sync_playwright() as p: p.chromium.launch().close()")
    try:
        return subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def load_json(path, default):
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except ValueError:
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")


def suspicion(total, last):
    """Why a total looks like a changed page rather than fewer openings; None when it doesn't."""
    if not total and last >= EMPTY_AFTER:
        return "0 openings, %d in the last good run" % last
    if last >= DROP_AFTER and total < last * DROP_TO:
        return "%d openings, %d in the last good run" % (total, last)
    return None


def update_health(results, opts):
    """Marks the suspects, keeps each source's last good total, and fills the repair queue."""
    today = datetime.date.today().isoformat()
    health = load_json(opts.health, {})
    for r in results:
        if "skipped" in r:
            continue
        last = health.get(r["id"], {})
        if "error" not in r:
            why = None if opts.accept else suspicion(r["total"], last.get("total", 0))
            if why:
                r["suspect"] = why
        problem = r.get("error") or r.get("suspect")
        if not problem:
            health[r["id"]] = {"name": r["name"], "total": r["total"], "ok": today}
        if not opts.repair:
            continue
        path = os.path.join(opts.repair, r["id"] + ".json")
        if problem:
            entry = load_json(path, {"since": today, "attempts": 0})
            entry.update(id=r["id"], name=r["name"], url=r["url"], problem=problem,
                         kind="error" if "error" in r else "suspect",
                         last_total=last.get("total"), last_ok=last.get("ok"), seen=today)
            # A source given up on waits in failed/ for the user, not in the queue again.
            if not os.path.exists(os.path.join(opts.repair, "failed", r["id"] + ".json")):
                save_json(path, entry)
        else:
            for done in (path, os.path.join(opts.repair, "failed", r["id"] + ".json")):
                if os.path.exists(done):
                    os.remove(done)
    if opts.health:
        save_json(opts.health, health)


def run(opts):
    index = [s for s in load_index(opts.scripts) if s.get("active", True)]
    if opts.only:
        index = [s for s in index if s["id"] in opts.only]
    if not index:
        print("no active script in %s" % opts.scripts, file=sys.stderr)
        sys.exit(2)
    known = known_links(opts.known or [])
    os.makedirs(opts.out, exist_ok=True)
    codes = {}
    for source in index:
        with open(os.path.join(opts.scripts, source["id"] + ".txt"), encoding="utf-8") as f:
            codes[source["id"]] = f.read()

    def one(source):
        return run_one(source, codes[source["id"]], opts.terms, opts.since, known)

    browser = [s for s in index if USES_PLAYWRIGHT.search(codes[s["id"]])]
    skipped = []
    if browser and not playwright_ready(not opts.no_playwright):
        skipped = [{"id": s["id"], "name": s.get("name", s["id"]), "url": s.get("url", ""),
                    "type": s.get("type", ""), "skipped": "Playwright not available"} for s in browser]
        browser = []
    plain = [s for s in index if not USES_PLAYWRIGHT.search(codes[s["id"]])]
    # Workday and Eightfold tenants share one infrastructure each that drops parallel requests from one
    # IP, so they run in a sequential lane of their own.
    lane = [s for s in plain if re.search(r"myworkdayjobs\.com|eightfold\.ai", codes[s["id"]])]
    others = [s for s in plain if s not in lane]
    with concurrent.futures.ThreadPoolExecutor(opts.workers) as pool, \
            concurrent.futures.ThreadPoolExecutor(PLAYWRIGHT_WORKERS) as browsers:
        serial = pool.submit(lambda: [one(s) for s in lane])
        rendered = [browsers.submit(one, s) for s in browser]
        results = list(pool.map(one, others)) + serial.result() + [r.result() for r in rendered]

    # Most failures of a big run are a board refusing the crowd: once more, quietly, before calling it broken.
    again = [s for s in index if s["id"] in {r["id"] for r in results if "error" in r}]
    if again:
        time.sleep(RETRY_PAUSE)
        with concurrent.futures.ThreadPoolExecutor(RETRY_WORKERS) as pool:
            retried = {r["id"]: r for r in pool.map(one, again)}
        results = [dict(retried[r["id"]], retried=True) if r["id"] in retried else r for r in results]
    results += skipped
    update_health(results, opts)
    save_json(os.path.join(opts.out, "script-results.json"), results)

    failed = [r for r in results if "error" in r]
    suspect = [r for r in results if "suspect" in r]
    recovered = [r for r in results if r.get("retried") and "error" not in r]
    empty = [r for r in results if "total" in r and not r["total"] and "suspect" not in r]
    print("%d sources by script: %d ok (%d on the second try), %d failed, %d suspect, %d skipped (no Playwright), "
          "%d with an empty board; %d matching jobs (%d more already in the pipeline) -> %s"
          % (len(results), len(results) - len(failed) - len(suspect) - len(skipped), len(recovered), len(failed),
             len(suspect), len(skipped), len(empty), sum(len(r.get("jobs", [])) for r in results),
             sum(r.get("known", 0) for r in results), os.path.join(opts.out, "script-results.json")))
    for r in failed + suspect:
        print("  %s: %s — %s" % ("FAILED" if "error" in r else "SUSPECT", r["name"], r.get("error") or r["suspect"]))


def set_script(opts):
    index = load_index(opts.scripts)
    os.makedirs(opts.scripts, exist_ok=True)
    shutil.copyfile(opts.file, os.path.join(opts.scripts, opts.id + ".txt"))
    entry = next((s for s in index if s["id"] == opts.id), None)
    if entry is None:
        entry = {"id": opts.id, "name": opts.id, "url": "", "type": "", "category": "", "active": True}
        index.append(entry)
    for key in ("name", "url", "type", "category"):
        value = getattr(opts, key)
        if value is not None:
            entry[key] = value
    entry["active"] = not opts.off
    save_index(opts.scripts, index)
    print("%s: script set (%s)" % (opts.id, "off" if opts.off else "active"))


def check(opts):
    with open(opts.file, encoding="utf-8") as f:
        code = f.read()
    matches = term_filter(opts.terms)
    started = time.time()
    try:
        with tempfile.TemporaryDirectory() as scratch:
            total, jobs = run_code(code, scratch)
    except subprocess.TimeoutExpired:
        print("FAIL: timed out after %ss" % SCRIPT_TIMEOUT)
        sys.exit(1)
    except (ValueError, KeyError, TypeError) as e:
        print("FAIL: bad output: %s" % e)
        sys.exit(1)
    links = {j.get("link") for j in jobs}
    matched = [j for j in jobs if matches(j.get("title"))]
    missing = [k for k in ("title", "link") if any(not j.get(k) for j in jobs)]
    print("total: %d · jobs listed: %d · distinct links: %d · matching the terms: %d · %.1fs"
          % (total, len(jobs), len(links), len(matched), time.time() - started))
    if missing:
        print("WARNING: some jobs lack %s" % ", ".join(missing))
    if total and len(jobs) < total:
        print("WARNING: %d jobs listed for a total of %d — did the script reach the last page?" % (len(jobs), total))
    for j in (matched or jobs)[:5]:
        print("  - %s | %s | %s | %s" % (j.get("title"), j.get("location"), j.get("date"), j.get("link")))


def list_scripts(opts):
    for s in load_index(opts.scripts):
        print("%s\t%s\t%s\t%s\t%s" % ("on" if s.get("active", True) else "off", s["id"], s.get("category", ""),
                                      s.get("name", ""), s.get("url", "")))


def main():
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = args.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--scripts", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--terms", required=True)
    r.add_argument("--since")
    r.add_argument("--known", nargs="*")
    r.add_argument("--workers", type=int, default=16)
    r.add_argument("--health")
    r.add_argument("--repair")
    r.add_argument("--no-playwright", action="store_true")
    r.add_argument("--only", nargs="*")
    r.add_argument("--accept", action="store_true")
    r.set_defaults(go=run)
    s = sub.add_parser("set")
    s.add_argument("--scripts", required=True)
    s.add_argument("id")
    s.add_argument("file")
    for key in ("name", "url", "type", "category"):
        s.add_argument("--" + key)
    s.add_argument("--off", action="store_true")
    s.set_defaults(go=set_script)
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--terms", default="")
    c.set_defaults(go=check)
    l = sub.add_parser("list")
    l.add_argument("--scripts", required=True)
    l.set_defaults(go=list_scripts)
    opts = args.parse_args()
    opts.go(opts)


if __name__ == "__main__":
    main()
