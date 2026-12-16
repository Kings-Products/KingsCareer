#!/usr/bin/env python3
"""Runs the per-source scripts of a job sweep — one script per source, written to ../script-contract.md —
with no model involved, and keeps the folder they live in.

The scripts live in one folder, the profile's **scripts folder** (the "Scripted sources" setting of the
profile index names it):

  <folder>/index.json   one entry per source that has a script:
                        [{"id": "<slug>", "name": "...", "url": "...", "type": "board | aggregator | list",
                          "category": "<ATS or feed, for grouping>", "active": true}]
  <folder>/<id>.txt     the script: lines `ats_list <board URL>` (the shared ATS reader, ats_list.py next to
                        this file), or a Python 3 program (standard library only, or Playwright when the
                        page has no call to replay)

A script that is only `ats_list <URL>` lines, or only `linkedin_jobs [location=<text>] [mode=<remote|hybrid|on-site|any>]`
lines (the plugin's LinkedIn reader, linkedin_jobs.py), runs the plugin's own reader and needs no approval (`set`,
`check`, `show` and `approve` all use the same test, `own_reader`; `approve` never records such a script). Any other
script is code, and `run` executes it only when its exact content (SHA-256) was approved by the user:
approvals live in a file OUTSIDE the scripts folder (--approvals FILE, default script-approvals.json beside
the scripts folder), because a pull rewrites that folder. A new or changed script is reported as
"pending-approval" and read by an agent this run; it is not a failure. Approval protects against code nobody
looked at; it is not a sandbox: an approved script runs with your access.

Any store can fill this folder: `set` below writes it from the command line (a profile that keeps its
sources in a markdown page), and a profile that keeps its sources in a database mirrors them here with
its own pull command — same two kinds of file, so `run` reads both the same way.

  run    --scripts DIR --out DIR --terms "ios,swift" [--since YYYY-MM-DD] [--known FILE ...] [--workers N]
         [--health FILE --repair DIR] [--approvals FILE] [--no-playwright] [--only ID ...]
         Runs every active script in parallel and writes OUT/script-results.json, one entry per source:
         {"id", "name", "url", "type", "total", "jobs": [...], "known": <n>, "seconds"} or {..., "error"}.
         `total` is the board's whole count; `jobs` only the ones whose title matches a term (whole words,
         any case) and whose date is on or after --since (a job without a date is kept). --known FILE: a
         text file whose links are already in the pipeline (the markdown pipeline page, for instance) —
         a job whose link is there is counted in "known" and left out of "jobs".
         Every entry without a plain result says why, and those sources go to an agent this run:
         "error" (failed twice: the failures run once more, few at a time, after the rest), "suspect" (it
         answered, but far below its usual total), "skipped" (a Playwright script where Playwright is
         not installed or is turned off: expected, never an alert), "pending-approval" ("new" or "changed":
         the script was not run; no repair, no health change) or "incomplete" (it answered, but could not
         list the whole board, e.g. a very large Workday board: the jobs it did list are kept) or "paused"
         (the LinkedIn reader was refused, or the LinkedIn pause file holds today's date: the jobs it read
         are kept as cards, and the source is never read by an agent today; it is no failure, no repair
         entry, no health change, and not "suspect" with its total of 0).
         The search terms are passed to the `ats_list` reader, which searches by term on boards too big to list,
         and to every script in KINGS_TERMS (comma-separated, as in --terms).
         A script that fails partway hands over what it read: entries with "error" may carry
         "partial": {"read": [...jobs...], "resume": <the script's own resume point>}; their "jobs" are the
         read ones after the filters, so they become cards, and the second try resumes there (KINGS_RESUME)
         instead of reading the source again. Scripts get KINGS_PROGRESS (a file to append progress to) and
         KINGS_SINCE (the --since date) in the environment; see the contract.
         --health FILE keeps each source's last good total between runs (what "suspect" compares with).
         --repair DIR gets one <id>.json per source with an "error" or a "suspect" — the queue of
         source-check's "Repair the scripts" — and loses it when the script reads well again.
         --no-playwright (or KINGS_PLAYWRIGHT=off) never uses Playwright, installed or not.
         --only runs just those sources, to confirm a repair; with --accept, what they answer is the new
         normal (the site really has fewer openings now), so it isn't a suspect again. An answer of 0 is accepted
         only with --proof "<what the site itself shows>" (and --only with that one source).
         A board that reads 0 openings with no such proof is "unconfirmed": after EMPTY_DAYS days it enters the
         repair queue (kind "empty", at most EMPTY_PER_RUN new ones per run) to be looked at once. Every such board
         is named in <out>/empty.tsv. A proof holds for PROOF_DAYS days, or until the board lists a job.
  set    --scripts DIR <id> <file> [--name N] [--url U] [--type T] [--category C] [--off]
         Copies FILE to DIR/<id>.txt and adds or updates the index entry (active unless --off). It never
         approves: a script that is not only `ats_list` / `linkedin_jobs` lines waits for `approve`.
  check  <file> [--terms "ios,swift"]
         Runs one script file alone, as `run` would (terms included), and prints what the contract asks to compare:
         total, distinct links, jobs matching the terms, the first jobs — so a new script is checked
         against the page before it is stored. It RUNS the code once without approval (and says so).
  pending  --scripts DIR [--approvals FILE]
         Lists the active scripts waiting for approval: id, name, "new" or "changed".
  show   --scripts DIR [--approvals FILE] <id>
         Prints the script, and a diff against the last approved content when it changed.
  approve --scripts DIR [--approvals FILE] <id> ... | --all
         Records the current content of those scripts as approved (--all: every active script, the baseline
         for scripts that existed before approvals; prints how many). Only the user decides this, after
         reading the code (`show`); an unattended run never does.
  list   --scripts DIR
         Prints the index, one line per source.

Python 3.9+, standard library only; Playwright is optional. The scripts are run with `python3 -I` in a scratch folder.
"""
import argparse
import concurrent.futures
import datetime
import difflib
import hashlib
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
sys.path.insert(0, HERE)
from link_keys import is_tracking  # noqa: E402
ATS_LIST = os.path.join(HERE, "ats_list.py")
LINKEDIN_JOBS = os.path.join(HERE, "linkedin_jobs.py")
SCRIPT_TIMEOUT = 180
LINKEDIN_TIMEOUT = 600  # a broad term can reach 100 pages (one every ~3 s), which is more than 180 s
MAX_SCRIPT_TIMEOUT = 600  # a script may ask for more time with a "# timeout: <seconds>" line, up to this
RETRY_PAUSE = 20
# The second try runs few requests per site at a time (most first failures are a site refusing the crowd),
# but many sites side by side.
RETRY_WORKERS = 8
# Workday and Eightfold drop parallel requests from one IP per cluster (wd1, wd5, one Eightfold host…):
# each cluster is read one board at a time, the clusters side by side.
LANE = re.compile(r"[\w-]+\.(wd\d+)\.myworkdayjobs\.com|([\w-]+\.eightfold\.ai)")
# Each Playwright script opens a browser of its own.
PLAYWRIGHT_WORKERS = 3
USES_PLAYWRIGHT = re.compile(r"^\s*(?:from|import)\s+playwright\b", re.M)
# An empty board is normal for a small company; these say when fewer openings look like a changed page.
EMPTY_AFTER = 5
DROP_AFTER, DROP_TO = 20, 0.3
# A board that never read an opening looks healthy forever: it is confirmed once by hand, a few per run.
EMPTY_DAYS, EMPTY_PER_RUN, PROOF_DAYS = 3, 5, 60


def normalize(link):
    """A link stripped of what differs between copies of the same posting: scheme, tracking, trailing slash.
    Query parameters stay unless they are known tracking: a posting id has no fixed name (`jobReferenceCode`)."""
    try:
        parts = urlsplit(link.strip())
    except ValueError:
        return link.strip().lower()
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not is_tracking(k)]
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


def script_env(scratch, since, resume):
    """What a script may read: where to save its progress, the date window and where an earlier try stopped."""
    env = dict(os.environ, KINGS_PROGRESS=os.path.join(scratch, "progress.jsonl"))
    if since:
        env["KINGS_SINCE"] = since
    if resume is not None:
        env["KINGS_RESUME"] = json.dumps(resume)
    return env


def read_progress(scratch):
    """The jobs a script saved before it failed, and the last point it said it could resume from."""
    jobs, resume = {}, None
    path = os.path.join(scratch, "progress.jsonl")
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    step = json.loads(line)
                except ValueError:
                    continue  # a line cut by the timeout
                for j in step.get("jobs") or []:
                    if j.get("link"):
                        jobs[j["link"]] = j
                if "resume" in step:
                    resume = step["resume"]
    return list(jobs.values()), resume


def time_limit(code):
    """The script's own "# timeout: <seconds>" line, capped; otherwise the default (longer for linkedin_jobs lines)."""
    m = re.search(r"^#\s*timeout:\s*(\d+)\s*$", code, re.M)
    if m:
        return min(int(m.group(1)), MAX_SCRIPT_TIMEOUT)
    try:
        return LINKEDIN_TIMEOUT if linkedin_reads(code) is not None else SCRIPT_TIMEOUT
    except ValueError:
        return SCRIPT_TIMEOUT


BOARD_URL = re.compile(r"https?://[^\s\x00-\x1f\x7f]+")


def ats_boards(code):
    """The board URLs of a script made only of `ats_list <URL>` lines; None when it is any other code.
    Raises ValueError for an `ats_list` line whose argument is not a single http(s) URL, so nothing that
    could become an option or a second argument ever reaches the reader."""
    lines = [l.strip() for l in code.splitlines() if l.strip() and not l.strip().startswith("#")]
    if not lines or not all(l.split(None, 1)[0] == "ats_list" for l in lines):
        return None
    boards = []
    for l in lines:
        arg = l[len("ats_list"):].strip()
        if not BOARD_URL.fullmatch(arg):
            raise ValueError("ats_list takes one http(s) URL, got: %s" % arg[:80])
        boards.append(arg)
    return boards


LINKEDIN_LINE = re.compile(r"linkedin_jobs(?:\s+location=(?P<location>\w[\w ,.'()-]{0,59}?))?(?:\s+mode=(?P<mode>remote|hybrid|on-site|any))?")


def linkedin_reads(code):
    """The (location, mode) of each line of a script made only of `linkedin_jobs` lines, which run the plugin's own
    LinkedIn reader; None when it is any other code. Raises ValueError for a line with anything else on it (another
    option, a second argument, a shell character), so nothing but a location text and a mode reaches the reader."""
    lines = [l.strip() for l in code.splitlines() if l.strip() and not l.strip().startswith("#")]
    if not lines or not all(l.split(None, 1)[0] == "linkedin_jobs" for l in lines):
        return None
    reads = []
    for l in lines:
        found = LINKEDIN_LINE.fullmatch(l)
        if not found:
            raise ValueError("linkedin_jobs takes only location=<text> and mode=<remote|hybrid|on-site|any>, got: %s" % l[:80])
        reads.append((found.group("location") or "Worldwide", found.group("mode") or "remote"))
    return reads


def own_reader(code):
    """True when the script is only `ats_list` lines or only `linkedin_jobs` lines (the plugin's own readers, which
    need no approval); False for any other code. Raises ValueError for an invalid line of either form."""
    return ats_boards(code) is not None or linkedin_reads(code) is not None


def digest(code):
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


class ApprovalsError(Exception):
    pass


def approvals_path(opts):
    return opts.approvals or os.path.join(os.path.dirname(os.path.abspath(opts.scripts)), "script-approvals.json")


def load_approvals(path):
    """{id: {"sha256", "date", "code"}}; empty when the file doesn't exist, ApprovalsError when it can't be trusted."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        entries = data["approved"]
        ok = isinstance(entries, dict) and all(
            isinstance(e, dict) and isinstance(e.get("sha256"), str) and isinstance(e.get("code"), str)
            and digest(e["code"]) == e["sha256"] for e in entries.values())
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise ApprovalsError("%s is corrupt: no script will run until it is fixed or removed "
                             "(removing it makes every script that is not only ats_list or linkedin_jobs lines pending again)" % path)
    return entries


def save_approvals(path, entries):
    """Atomic: a stopped write never leaves a half-written file that would fail closed."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".approvals-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"approved": entries}, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def read_script(scripts, source_id):
    with open(os.path.join(scripts, source_id + ".txt"), "rb") as f:
        return f.read().decode("utf-8")


def approval_state(code, entry):
    """'trusted' (the plugin's reader, or the approved content), 'new' (never approved) or 'changed'."""
    try:
        if own_reader(code):
            return "trusted"
    except ValueError:
        pass  # run_code reports it as an error; it never executes
    if entry is None:
        return "new"
    return "trusted" if entry["sha256"] == digest(code) else "changed"


def run_code(code, scratch, env=None, terms=""):
    """Runs one script's code (ats_list or linkedin_jobs lines, or a Python program); returns (total, jobs, incomplete,
    paused) or raises. The caller has already checked that the code may run. `incomplete` says why the list is not
    the whole board; `paused` says that LinkedIn refused or is paused today: nothing else of the source is read."""
    limit = time_limit(code)
    env = dict(env or os.environ)
    if terms:
        env["KINGS_TERMS"] = terms
    else:
        env.setdefault("KINGS_TERMS", terms)
    boards, reads = ats_boards(code), linkedin_reads(code)
    incomplete, paused = [], []
    if reads is not None:
        outputs = []
        for place, mode in reads:
            outputs.append(subprocess.run([sys.executable, "-I", LINKEDIN_JOBS, "--terms", terms, "--location=" + place,
                                           "--mode", mode], capture_output=True, text=True, cwd=scratch, timeout=limit,
                                          env=env).stdout)
            # The next line carries on from the points this one saved, so none starts again from its old ones.
            saved = read_progress(scratch)[1] if env and env.get("KINGS_PROGRESS") else None
            if saved is not None:
                env = dict(env, KINGS_RESUME=json.dumps(saved))
    elif boards is not None:
        extra = ["--terms", terms] if terms else []
        outputs = [subprocess.run([sys.executable, "-I", ATS_LIST, url, *extra],
                                  capture_output=True, text=True, cwd=scratch, timeout=limit, env=env).stdout
                   for url in boards]
    else:
        path = os.path.join(scratch, "script.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        outputs = [subprocess.run([sys.executable, "-I", path], capture_output=True, text=True,
                                  cwd=scratch, timeout=limit, env=env).stdout]
    total, jobs = 0, []
    for out in outputs:
        data = json.loads(out)
        if "error" in data:
            raise ValueError(data["error"])
        total += int(data["total"])
        jobs += list(data["jobs"])
        if data.get("paused"):
            paused.append(str(data["paused"]))
        elif data.get("incomplete"):
            incomplete.append(str(data["incomplete"]))
    # Fewer jobs than the total is not enough to call an own script's list incomplete: an aggregator may
    # count the whole site and list only what it searched. `check` warns about it; here the script says it.
    return total, jobs, "; ".join(incomplete) or None, "; ".join(dict.fromkeys(paused)) or None


def term_filter(terms):
    terms = [t.strip() for t in terms.split(",") if t.strip()] if terms else []
    if not terms:
        return lambda title: True
    rx = re.compile(r"(?<![\w])(" + "|".join(re.escape(t) for t in terms) + r")(?![\w])", re.I)
    return lambda title: bool(rx.search(title or ""))


def run_one(source, code, terms, since, known, earlier=None):
    """One source. `earlier` is a first try that failed partway: the script resumes where it stopped and
    the jobs it had already read are kept, so nothing is read twice."""
    started = time.time()
    result = {"id": source["id"], "name": source.get("name", source["id"]), "url": source.get("url", ""),
              "type": source.get("type", "")}
    matches = term_filter(terms)
    before = (earlier or {}).get("read", [])
    with tempfile.TemporaryDirectory() as scratch:
        try:
            total, jobs, incomplete, paused = run_code(
                code, scratch, script_env(scratch, since, (earlier or {}).get("resume")), terms)
            if incomplete:
                result["incomplete"] = incomplete
            if paused:
                result["paused"] = paused
        except subprocess.TimeoutExpired:
            result["error"] = "timed out after %ss" % time_limit(code)
        except (ValueError, KeyError, TypeError) as e:
            result["error"] = ("bad output: %s" % e)[:300]
        if "error" in result:
            read, resume = read_progress(scratch)
            read = list({j["link"]: j for j in before + read}.values())
            if read or resume is not None:
                result["partial"] = {"read": read, "resume": resume}
            total, jobs = None, read
        else:
            jobs = list({j.get("link"): j for j in before + jobs}.values())
    jobs = [j for j in jobs if matches(j.get("title"))]
    if since:
        jobs = [j for j in jobs if not j.get("date") or j["date"] >= since]
    seen = [j for j in jobs if normalize(j.get("link") or "") in known]
    jobs = [j for j in jobs if normalize(j.get("link") or "") not in known]
    result.update(jobs=jobs, known=len(seen))
    if total is not None:
        result["total"] = total
    result["seconds"] = round(time.time() - started, 1)
    return result


def by_site(sources, key, workers, one):
    """Runs the sources of one site one after another and the sites side by side."""
    groups = {}
    for s in sources:
        groups.setdefault(key(s), []).append(s)
    with concurrent.futures.ThreadPoolExecutor(max(1, min(workers, len(groups)))) as pool:
        return [r for done in pool.map(lambda group: [one(s) for s in group], groups.values()) for r in done]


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


def days_since(date):
    return (datetime.date.today() - datetime.date.fromisoformat(date)).days


def zero_entry(last, proof, today):
    """What the health file keeps of a board that read 0 openings: since when, and the proof that it is true."""
    if proof:
        return {"zero_since": last.get("zero_since", today), "proof": proof, "proof_on": today}
    kept = {"zero_since": last.get("zero_since", today)}
    if last.get("proof_on") and days_since(last["proof_on"]) < PROOF_DAYS:
        kept.update(proof=last["proof"], proof_on=last["proof_on"])
    return kept


def update_health(results, opts):
    """Marks the suspects, keeps each source's last good total, and fills the repair queue."""
    today = datetime.date.today().isoformat()
    health = load_json(opts.health, {})
    queued = 0
    for r in results:
        if "skipped" in r or "pending-approval" in r or "paused" in r:
            continue
        last = health.get(r["id"], {})
        if "error" not in r:
            accepted = opts.accept and (r["total"] or opts.proof)
            why = None if accepted else suspicion(r["total"], last.get("total", 0))
            if why:
                r["suspect"] = why
        problem = r.get("error") or r.get("suspect")
        if not problem:
            entry = {"name": r["name"], "total": r["total"], "ok": today}
            if not r["total"]:
                entry.update(zero_entry(last, opts.proof, today))
                r["zero_since"] = entry["zero_since"]
                if "proof" not in entry:
                    r["unconfirmed"] = True
            health[r["id"]] = entry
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
        elif r.get("unconfirmed"):
            # Stays queued until someone looks at the site: reading 0 again proves nothing.
            waiting = os.path.exists(path) or os.path.exists(os.path.join(opts.repair, "failed", r["id"] + ".json"))
            if not waiting and queued < EMPTY_PER_RUN and days_since(r["zero_since"]) >= EMPTY_DAYS:
                queued += 1
                save_json(path, {"since": today, "attempts": 0, "id": r["id"], "name": r["name"], "url": r["url"],
                                 "problem": "0 openings since %s, never confirmed on the site" % r["zero_since"],
                                 "kind": "empty", "seen": today})
        else:
            for done in (path, os.path.join(opts.repair, "failed", r["id"] + ".json")):
                if os.path.exists(done):
                    os.remove(done)
    if opts.health:
        save_json(opts.health, health)


def run(opts):
    if opts.proof and not (opts.accept and opts.only and len(opts.only) == 1):
        print("--proof goes with --accept and --only <one source>", file=sys.stderr)
        sys.exit(2)
    index = [s for s in load_index(opts.scripts) if s.get("active", True)]
    if opts.only:
        index = [s for s in index if s["id"] in opts.only]
    if not index:
        print("no active script in %s" % opts.scripts, file=sys.stderr)
        sys.exit(2)
    try:
        approved = load_approvals(approvals_path(opts))
    except ApprovalsError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        sys.exit(2)
    known = known_links(opts.known or [])
    os.makedirs(opts.out, exist_ok=True)
    # Each script is read once: the content that is checked is the content that runs.
    codes = {s["id"]: read_script(opts.scripts, s["id"]) for s in index}
    states = {s["id"]: approval_state(codes[s["id"]], approved.get(s["id"])) for s in index}
    waiting = [{"id": s["id"], "name": s.get("name", s["id"]), "url": s.get("url", ""), "type": s.get("type", ""),
                "pending-approval": states[s["id"]]} for s in index if states[s["id"]] != "trusted"]
    index = [s for s in index if states[s["id"]] == "trusted"]

    def one(source, earlier=None):
        return run_one(source, codes[source["id"]], opts.terms, opts.since, known, earlier)

    def cluster(source):
        found = LANE.search(codes[source["id"]])
        return (found.group(1) or found.group(2)).lower()

    def host(source):
        return urlsplit(source.get("url") or "").netloc.lower().removeprefix("www.") or source["id"]

    browser = [s for s in index if USES_PLAYWRIGHT.search(codes[s["id"]])]
    skipped = []
    if browser and not playwright_ready(not opts.no_playwright):
        skipped = [{"id": s["id"], "name": s.get("name", s["id"]), "url": s.get("url", ""),
                    "type": s.get("type", ""), "skipped": "Playwright not available"} for s in browser]
        browser = []
    plain = [s for s in index if not USES_PLAYWRIGHT.search(codes[s["id"]])]
    # Workday and Eightfold tenants share one infrastructure each that drops parallel requests from one
    # IP, so they run in a sequential lane of their own.
    lane = [s for s in plain if LANE.search(codes[s["id"]])]
    others = [s for s in plain if s not in lane]
    with concurrent.futures.ThreadPoolExecutor(opts.workers) as pool, \
            concurrent.futures.ThreadPoolExecutor(2) as side, \
            concurrent.futures.ThreadPoolExecutor(PLAYWRIGHT_WORKERS) as browsers:
        clusters = side.submit(by_site, lane, cluster, 8, one)
        rendered = [browsers.submit(one, s) for s in browser]
        results = list(pool.map(one, others)) + clusters.result() + [r.result() for r in rendered]

    # Most failures of a big run are a board refusing the crowd: once more, quietly, before calling it broken.
    # A script that saved its progress resumes where it stopped instead of reading the source again.
    failed = {r["id"]: r.get("partial") for r in results if "error" in r}
    # The first error is kept even when the retry works, so the report can say what went wrong.
    first_error = {r["id"]: r["error"] for r in results if "error" in r}
    again = [s for s in index if s["id"] in failed]
    if again:
        time.sleep(RETRY_PAUSE)
        # A lane keeps its one-at-a-time rule here too: its tenants have a host each but share one infrastructure.
        retried = {r["id"]: r for r in by_site(again, lambda s: cluster(s) if s in lane else host(s), RETRY_WORKERS,
                                               lambda s: one(s, failed[s["id"]]))}
        results = [dict(retried[r["id"]], retried=True, first_error=first_error[r["id"]]) if r["id"] in retried
                   else r for r in results]
    results += skipped + waiting
    update_health(results, opts)
    save_json(os.path.join(opts.out, "script-results.json"), results)

    failed = [r for r in results if "error" in r]
    partial = [r for r in failed if r.get("partial")]
    suspect = [r for r in results if "suspect" in r]
    pending = [r for r in results if "pending-approval" in r]
    incomplete = [r for r in results if "incomplete" in r]
    paused = [r for r in results if "paused" in r]
    recovered = [r for r in results if r.get("retried") and "error" not in r]
    empty = [r for r in results if "total" in r and not r["total"] and "suspect" not in r and "paused" not in r]
    unconfirmed = [r for r in empty if r.get("unconfirmed")]
    with open(os.path.join(opts.out, "empty.tsv"), "w", encoding="utf-8") as f:
        f.writelines("%s\t%s\t%s\t%s\n" % (r["name"], r["url"], r.get("zero_since", ""),
                                           "unconfirmed" if r.get("unconfirmed") else "confirmed") for r in empty)
    not_ok = {r["id"] for r in failed + suspect + skipped + pending + incomplete + paused}
    print("%d sources by script: %d ok (%d on the second try), %d failed, %d suspect, %d skipped (no Playwright), "
          "%d pending approval, %d incomplete, %d paused (LinkedIn), %d with an empty board; %d matching jobs (%d more already in the "
          "pipeline) -> %s"
          % (len(results), len(results) - len(not_ok), len(recovered), len(failed), len(suspect), len(skipped),
             len(pending), len(incomplete), len(paused), len(empty), sum(len(r.get("jobs", [])) for r in results),
             sum(r.get("known", 0) for r in results), os.path.join(opts.out, "script-results.json")))
    if unconfirmed:
        print("%d empty boards nobody confirmed on the site yet, named in empty.tsv: %s%s"
              % (len(unconfirmed), ", ".join(r["name"] for r in unconfirmed[:15]), "…" if len(unconfirmed) > 15 else ""))
    if partial:
        print("%d failed sources read partway: their jobs so far are kept, an agent continues from where each stopped"
              % len(partial))
    for r in recovered:
        print("  RECOVERED: %s — first try failed: %s" % (r["name"], r["first_error"]))
    for r in pending:
        print("  PENDING APPROVAL: %s — script %s, not run (an agent reads the source)" % (r["name"], r["pending-approval"]))
    for r in incomplete:
        print("  INCOMPLETE: %s — %s (the jobs listed are kept, an agent reads the rest)" % (r["name"], r["incomplete"]))
    for r in paused:
        print("  PAUSED: %s — %s (the %d jobs read are kept; no agent reads this source today)"
              % (r["name"], r["paused"], len(r.get("jobs", []))))
    for r in failed + suspect:
        part = r.get("partial")
        print("  %s: %s — %s%s" % ("FAILED" if "error" in r else "SUSPECT", r["name"], r.get("error") or r["suspect"],
                                   " (%d jobs read, resume at %s)" % (len(part["read"]), json.dumps(part["resume"]))
                                   if part else ""))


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
    try:
        needs_approval = not own_reader(read_script(opts.scripts, opts.id))
    except ValueError as e:
        print("WARNING: %s" % e)
        return
    if needs_approval:
        print("%s: waits for the user's approval before `run` executes it (show, then approve)" % opts.id)


def check(opts):
    with open(opts.file, "rb") as f:
        code = f.read().decode("utf-8")
    try:
        own_code = not own_reader(code)
    except ValueError as e:
        print("FAIL: %s" % e)
        sys.exit(1)
    if own_code:
        print("NOTE: this runs the script's code now, with your access, and nobody approved it yet. "
              "Run it only after the user has seen it; `run` will not execute it until `approve`.", file=sys.stderr)
    matches = term_filter(opts.terms)
    started = time.time()
    try:
        with tempfile.TemporaryDirectory() as scratch:
            total, jobs, incomplete, paused = run_code(
                code, scratch, dict(os.environ, KINGS_TERMS=opts.terms),
                opts.terms if linkedin_reads(code) is not None else "")
    except subprocess.TimeoutExpired:
        print("FAIL: timed out after %ss" % time_limit(code))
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
    if incomplete:
        print("WARNING: incomplete list — %s" % incomplete)
    if paused:
        print("WARNING: LinkedIn paused — %s" % paused)
    for j in (matched or jobs)[:5]:
        print("  - %s | %s | %s | %s" % (j.get("title"), j.get("location"), j.get("date"), j.get("link")))


def active_sources(opts):
    return [s for s in load_index(opts.scripts) if s.get("active", True)]


def load_or_exit(opts):
    try:
        return load_approvals(approvals_path(opts))
    except ApprovalsError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        sys.exit(2)


def pending(opts):
    approved = load_or_exit(opts)
    found = 0
    for s in active_sources(opts):
        state = approval_state(read_script(opts.scripts, s["id"]), approved.get(s["id"]))
        if state != "trusted":
            found += 1
            print("%s\t%s\t%s" % (s["id"], s.get("name", ""), state))
    if not found:
        print("no script waiting for approval")


def show(opts):
    approved = load_or_exit(opts)
    code = read_script(opts.scripts, opts.id)
    entry = approved.get(opts.id)
    state = approval_state(code, entry)
    if state == "trusted":
        state = "approved on %s" % entry["date"] if entry and entry["sha256"] == digest(code) \
            else "only ats_list or linkedin_jobs lines, needs no approval"
    print("# %s: %s, sha256 %s" % (opts.id, state, digest(code)))
    if state == "changed":
        print("# changed since it was approved on %s; diff against that content:" % entry["date"])
        sys.stdout.writelines(difflib.unified_diff(entry["code"].splitlines(True), code.splitlines(True),
                                                   "approved", "current"))
        print("# the current content, in full:")
    print(code, end="" if code.endswith("\n") else "\n")


def approve(opts):
    approved = load_or_exit(opts)
    if bool(opts.ids) == bool(opts.all):
        print("give the ids to approve, or --all", file=sys.stderr)
        sys.exit(2)
    index = {s["id"]: s for s in load_index(opts.scripts)}
    wanted = [s["id"] for s in active_sources(opts)] if opts.all else opts.ids
    unknown = [i for i in wanted if i not in index]
    if unknown:
        print("not in the index: %s" % ", ".join(unknown), file=sys.stderr)
        sys.exit(1)
    today = datetime.date.today().isoformat()
    count = 0
    for source_id in wanted:
        code = read_script(opts.scripts, source_id)
        try:
            if own_reader(code):
                continue  # the plugin's own reader: nothing to approve
        except ValueError as e:
            print("%s: not approved, %s" % (source_id, e), file=sys.stderr)
            continue
        if source_id in approved and approved[source_id]["sha256"] == digest(code):
            continue
        approved[source_id] = {"sha256": digest(code), "date": today, "code": code}
        count += 1
    save_approvals(approvals_path(opts), approved)
    print("approved %d script%s" % (count, "" if count == 1 else "s"))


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
    r.add_argument("--approvals")
    r.add_argument("--health")
    r.add_argument("--repair")
    r.add_argument("--no-playwright", action="store_true")
    r.add_argument("--only", nargs="*")
    r.add_argument("--accept", action="store_true")
    r.add_argument("--proof", default="")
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
    for name, go in (("pending", pending), ("show", show), ("approve", approve)):
        a = sub.add_parser(name)
        a.add_argument("--scripts", required=True)
        a.add_argument("--approvals")
        if name == "show":
            a.add_argument("id")
        if name == "approve":
            a.add_argument("ids", nargs="*")
            a.add_argument("--all", action="store_true")
        a.set_defaults(go=go)
    l = sub.add_parser("list")
    l.add_argument("--scripts", required=True)
    l.set_defaults(go=list_scripts)
    opts = args.parse_args()
    opts.go(opts)


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
