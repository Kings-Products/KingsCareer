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

A script that is only `ats_list <URL>` lines, only `linkedin_jobs [location=<text>] [mode=<remote|hybrid|on-site|any>]`
lines (the plugin's LinkedIn reader, linkedin_jobs.py) or only `aggregator <slug>` lines (a job site the plugin ships a
script for, ../aggregators/<slug>.py), runs the plugin's own code and needs no approval (`set`, `check`, `show` and
`approve` all use the same test, `own_reader`; `approve` never records such a script). Any other
script is code, and `run` executes it only when its exact content (SHA-256) was approved by the user:
approvals live in a file OUTSIDE the scripts folder (--approvals FILE, default script-approvals.json beside
the scripts folder), because a pull rewrites that folder. A new or changed script is reported as
"pending-approval" and read by an agent this run; it is not a failure. Approval protects against code nobody
looked at; it is not a sandbox: an approved script runs with your access.

Any store can fill this folder: `set` below writes it from the command line (a profile that keeps its
sources in a markdown page), and a profile that keeps its sources in a database mirrors them here with
its own pull command — same two kinds of file, so `run` reads both the same way.

  run    --scripts DIR --out DIR --terms "ios,swift" [--since YYYY-MM-DD] [--known FILE ...] [--workers N]
         [--health FILE --repair DIR] [--approvals FILE] [--no-playwright] [--only ID ...] [--detach]
         [--board-terms "ios"]
         Runs every active script in parallel and writes OUT/script-results.json, one entry per source:
         {"id", "name", "url", "type", "total", "jobs": [...], "known": <n>, "seconds"} or {..., "error"}.
         `total` is the board's whole count (absent when the board was searched and not counted); `jobs` only the ones whose title matches a term (whole words,
         any case) and whose date is on or after --since (a job without a date is kept). --known FILE: a
         text file whose links are already in the pipeline (the markdown pipeline page, for instance) —
         a job whose link is there is counted in "known" and left out of "jobs".
         Every entry without a plain result says why, and those sources go to an agent this run:
         "error" (failed twice: the failures run once more, few at a time, after the rest; with
         "not_tried": true, Workday was refusing everything and the board was not read), "suspect" (it
         answered, but far below its usual total), "skipped" (a Playwright script where Playwright is
         not installed or is turned off: expected, never an alert), "pending-approval" ("new" or "changed":
         the script was not run; no repair, no health change) or "incomplete" (it answered, but could not
         list the whole board, e.g. a very large Workday board: the jobs it did list are kept) or "paused"
         (the LinkedIn reader was refused, or the LinkedIn pause file holds today's date: the jobs it read
         are kept as cards, and the source is never read by an agent today; it is no failure, no repair
         entry, no health change, and not "suspect" with its total of 0).
         A shipped `aggregator` script that asks for it, stopped on its own requests or time, is run again from there
         (MORE_PASSES more at most, CONTINUED_TIMEOUT in all); an "incomplete" entry of one carries "resume"
         and "missing" (the terms not read to the end) for the agent that reads the rest.
         The search terms are passed to the `ats_list` reader, which searches a Workday board by the first one (or by --board-terms),
         and to every script in KINGS_TERMS (comma-separated, as in --terms).
         A script that fails partway hands over what it read: entries with "error" may carry
         "partial": {"read": [...jobs...], "resume": <the script's own resume point>}; their "jobs" are the
         read ones after the filters, so they become cards, and the second try resumes there (KINGS_RESUME)
         instead of reading the source again. Scripts get KINGS_PROGRESS (a file to append progress to) and
         KINGS_SINCE (the --since date) in the environment; see the contract.
         While it runs, OUT/run-progress.json says how far it is: {"read": <sources done>, "total": <sources to
         run>}, plus "retry": {"read", "total"} during the second try, so a report can show it live. "fronts" splits it
         into the groups read side by side: [{"name": "Workday wd5" | "Other sources", "read", "total", "failed",
         "minutes": <from the start to its last source>}]; it stays there when the run ends ("finished", "minutes").
         Each source is saved in OUT/finished.jsonl as soon as it is read. A run that was stopped leaves that file:
         the same command (same --since, terms and scripts) goes on from it and reads only what is missing. It is removed when
         script-results.json is written.
         --detach returns at once and leaves the run going on its own (log in OUT/run.log), so no limit of the
         caller's shell can stop it. Follow it with `wait`.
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
         An own script that lists no job while not saying the board is empty (total null or above 0) is only counted,
         once a day. On the BLANK_RUNS-th day in a row (or at once, when the source is in the repair queue) it runs once
         more with PROBE_TERMS plus the run's terms and a KINGS_SINCE of PROBE_DAYS, at most MAX_PROBES a run (queued repairs first, then
         the longest unprobed). Any job listed means it works
         (not probed again for PROBE_HOLD_DAYS); a probe that fails or times out says nothing; "suspect" only after
         empty probes on FAILED_PROBES days. The probe's jobs are never returned. --accept holds for PROOF_DAYS.
         `ats_list` and `linkedin_jobs` lines are never counted or probed.
  wait   --out DIR [--stalled MINUTES] [--at-most MINUTES]
         Waits for a detached run. Exit 0: finished (prints the end of its log). 3: it stopped before the end, or
         no source finished for --stalled minutes (default 15, or more when a source
         being read may take longer); prints what is being read, and the same `run`
         command goes on from there. 4: still working after --at-most minutes (default 50): call `wait` again.
  set    --scripts DIR <id> <file> [--name N] [--url U] [--type T] [--category C] [--off] [--terms "..."]
         Copies FILE to DIR/<id>.txt and adds or updates the index entry (active unless --off). It never
         approves: a script that is not only `ats_list` / `linkedin_jobs` lines waits for `approve`.
  check  <file> [--terms "ios,swift"] [--url U] [--since YYYY-MM-DD] [--type T]
         Runs one script file alone, as `run` would (terms included), and prints what the contract asks to compare:
         total, distinct links, jobs matching the terms, the first jobs — so a new script is checked
         against the page before it is stored. It RUNS the code once without approval (and says so).
         It counts the jobs that name their employer (`company`), and warns, as `run` does, when a source with
         many employers (type aggregator, list or platform; with no type, `aggregator` and `linkedin_jobs` lines)
         names none.
  lint   --scripts DIR [--terms "..."]
         Reads every script of the folder, with no network and without running any, and says what is not generic
         (generic_check.py). Exit 1 when it finds any. `check`, `set`, `approve` and `pending` print the same
         "NOT GENERIC line N: <what>" lines; today they only warn (REFUSE_NOT_GENERIC).
  pending  --scripts DIR [--approvals FILE] [--terms "..."]
         Lists the active scripts waiting for approval: id, name, "new" or "changed".
  show   --scripts DIR [--approvals FILE] <id>
         Prints the script, and a diff against the last approved content when it changed.
  approve --scripts DIR [--approvals FILE] <id> ... | --all [--terms "..."]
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
import threading
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import generic_check  # noqa: E402
from link_keys import is_tracking  # noqa: E402
from target_rule import any_term, day  # noqa: E402
ATS_LIST = os.path.join(HERE, "ats_list.py")
LINKEDIN_JOBS = os.path.join(HERE, "linkedin_jobs.py")
AGGREGATORS = os.path.join(os.path.dirname(HERE), "aggregators")
ISO_COUNTRIES = frozenset((
    "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ "
    "BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM "
    "DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS "
    "GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN "
    "KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ "
    "MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM "
    "PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV "
    "SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI "
    "VN VU WF WS YE YT ZA ZM ZW "
    ).split())   # ISO 3166-1 alpha-2
OPTION_VARIABLES = ("KINGS_COUNTRY",)
SCRIPT_TIMEOUT = 180
LINKEDIN_TIMEOUT = 600  # a broad term can reach 100 pages (one every ~3 s), which is more than 180 s
MAX_SCRIPT_TIMEOUT = 600  # a script may ask for more time with a "# timeout: <seconds>" line, up to this
RETRY_PAUSE = 20
# A shipped script that asks to be gone on with ("more", "resume") is run again from where its own requests or time ran
# out.
MORE_PASSES = 3         # at most, after the first
CONTINUED_TIMEOUT = 1200  # all the passes of one line together
LEAST_PASS = 120        # seconds: less than this is not worth another pass
# The second try runs few requests per site at a time (most first failures are a site refusing the crowd),
# but many sites side by side.
RETRY_WORKERS = 8
WAIT_POLL = 15
MANY_EMPLOYERS = ("aggregator", "list", "platform")  # source types whose jobs each need their own `company`
OTHER_SOURCES = "Other sources"
# Workday refuses more than a few calls a minute. Measured on 132 boards: one reader got ~3 calls a minute through, one
# reader per cluster (wd1, wd5…) ~11 together, but a big cluster left alone at the end almost stopped. So a few readers
# share all the boards, in an order that spreads each cluster over the whole run. An Eightfold host counts its own calls.
WORKDAY = re.compile(r"\b(wd\d+)\.myworkday(?:jobs|site)\.com", re.I)
LANE = re.compile(r"%s|([\w-]+\.eightfold\.ai)" % WORKDAY.pattern, re.I)
WORKDAY_READERS = 4
REFUSED_IN_A_ROW = 8  # then the block is on this IP, and waiting minutes on each board left would take hours
OWN_FRONT = 10  # a cluster with this many boards is shown on its own in the progress
WORKDAY_TIMEOUT = 1200  # ats_list hands back what it read well before this; it only stops a reader that hangs
FINISHED_FOR = 24 * 3600  # a stopped run older than this is not gone on with: its boards have changed
# Each Playwright script opens a browser of its own.
PLAYWRIGHT_WORKERS = 3
USES_PLAYWRIGHT = re.compile(r"^\s*(?:from|import)\s+playwright\b", re.M)
# An empty board is normal for a small company; these say when fewer openings look like a changed page.
EMPTY_AFTER = 5
DROP_AFTER, DROP_TO = 20, 0.3
# True: `check` fails, `set` and `approve` refuse and `pending` leaves out a script that is not generic. False: they
# only warn, while the scripts users already have are being fixed.
REFUSE_NOT_GENERIC = False
# A board that never read an opening looks healthy forever: it is confirmed once by hand, a few per run.
EMPTY_DAYS, EMPTY_PER_RUN, PROOF_DAYS = 3, 5, 60
# A narrow search can find nothing for weeks, so an own script with no job this many days in a row is only probed: a
# search broad enough that a working script lists something. It is suspect after FAILED_PROBES days of empty probes.
BLANK_RUNS, FAILED_PROBES, MAX_PROBES, PROBE_HOLD_DAYS = 3, 2, 20, 7
# Broad words of many fields; the run's own terms are searched too.
PROBE_TERMS, PROBE_DAYS = "manager,assistant,engineer,analyst,sales,nurse,teacher,driver", 30
BLANK_KEYS = ("blank", "blank_on", "failed", "failed_on", "probed_on", "passed_on", "accepted_on")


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


def own_env():
    """This process's environment without KINGS_RESUME: a scheduler may use the same name for the whole run (`0` or
    `1`), and a script would take it for its own resume point."""
    return {k: v for k, v in os.environ.items() if k != "KINGS_RESUME"}


def script_env(scratch, since, resume):
    """What a script may read: where to save its progress, the date window and where an earlier try stopped."""
    env = dict(own_env(), KINGS_PROGRESS=os.path.join(scratch, "progress.jsonl"))
    if since:
        env["KINGS_SINCE"] = since
    if resume is not None:
        env["KINGS_RESUME"] = json.dumps(resume)
    return env


def read_progress(scratch, after=0):
    """The jobs a script saved before it failed, and the last point it said it could resume from; only what was saved
    past the byte `after`."""
    jobs, resume = {}, None
    path = os.path.join(scratch, "progress.jsonl")
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as f:
            f.seek(after)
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


class UnknownAggregator(ValueError):
    pass


def aggregator_lines(code):
    """What each line names in a script made only of `aggregator <slug>` lines; None when it is any other code."""
    lines = [line.strip() for line in code.splitlines() if line.strip() and not line.strip().startswith("#")]
    if not lines or not all(line.split(None, 1)[0] == "aggregator" for line in lines):
        return None
    return [line[len("aggregator"):].strip() for line in lines]


def aggregator_reads(code):
    """The (slug, settings) of each line of such a script; None when it is any other code. A slug is a script of the
    plugin's aggregators folder, and the settings are the options that script declares, as the environment variables it
    reads. Raises UnknownAggregator for anything else on a line, so only the plugin's own files are ever run."""
    lines = aggregator_lines(code)
    if lines is None:
        return None
    try:
        # A name starting with "_" is a helper of the scripts, not a source.
        shipped = sorted(n[:-3] for n in os.listdir(AGGREGATORS) if n.endswith(".py") and not n.startswith(("_", ".")))
    except OSError:
        raise UnknownAggregator("the plugin's aggregators folder is missing (%s): update or reinstall the plugin"
                                % AGGREGATORS)
    reads = []
    for line in lines:
        slug, *words = line.split() or [""]
        if slug not in shipped:
            raise UnknownAggregator("unknown aggregator '%s': this version of the plugin ships %s; update the plugin "
                                    "or fix the line" % (slug[:80], ", ".join(shipped)))
        reads.append((slug, aggregator_settings(slug, words)))
    return reads


def declared_options(slug):
    """{option: the values it accepts} from the script's "# option <name>: <values>" lines."""
    with open(aggregator_path(slug), encoding="utf-8") as f:
        found = re.findall(r"^# option ([a-z]+):(.+(?:\n#   .+)*)$", f.read(), re.M)
    return {name: set(values.replace("#", " ").split()) for name, values in found}


def aggregator_settings(slug, words):
    """{environment variable: value} of a line's `name=value,value` words, each checked against the script's."""
    settings = {}
    declared = declared_options(slug) if words else {}
    for word in words:
        name, _, value = word.partition("=")
        variable = "KINGS_" + name.upper()
        if name not in declared or variable in settings:
            raise UnknownAggregator("aggregator %s: %s '%s'; it takes %s" % (
                slug, "repeated option" if variable in settings else "unknown option", word[:60],
                " ".join("%s=" % n for n in sorted(declared)) or "no option"))
        allowed = ISO_COUNTRIES if "ISO" in declared[name] else declared[name]
        values = value.upper().split(",")
        wrong = [v for v in values if v not in allowed]
        if wrong:
            raise UnknownAggregator("aggregator %s: %s does not take '%s'%s" % (
                slug, name, wrong[0][:20], "; it takes %s" % ",".join(sorted(allowed)) if len(allowed) < 100
                else " (two-letter country codes, comma-separated)"))
        settings[variable] = ",".join(dict.fromkeys(values))
    return settings


def aggregators(code):
    """The slugs of an `aggregator` script's lines; None when it is any other code."""
    reads = aggregator_reads(code)
    return None if reads is None else [slug for slug, _ in reads]


def aggregator_path(slug):
    return os.path.join(AGGREGATORS, slug + ".py")


def goes_on(slug):
    """Whether the shipped script asks to be run again when its own limits cut it."""
    with open(aggregator_path(slug), encoding="utf-8") as f:
        return "goes_on=True" in f.read()


def most_time(code):
    """The seconds the whole script may take: the limit is per line."""
    try:
        limit = time_limit(code)
        if any(goes_on(slug) for slug in aggregators(code) or []):
            limit = max(limit, CONTINUED_TIMEOUT)
        return limit * len(ats_boards(code) or linkedin_reads(code) or aggregators(code) or [code])
    except ValueError:
        return SCRIPT_TIMEOUT  # a malformed line: run_one says what is wrong with it


def time_limit(code):
    """The script's own "# timeout: <seconds>" line, capped; otherwise the default (longer for linkedin_jobs lines)."""
    if WORKDAY.search(code) and ats_boards(code) is not None:
        return WORKDAY_TIMEOUT
    m = re.search(r"^#\s*timeout:\s*(\d+)\s*$", code, re.M)
    if m:
        return min(int(m.group(1)), MAX_SCRIPT_TIMEOUT)
    try:
        slugs = aggregators(code)
        if slugs:
            limits = []
            for slug in slugs:
                with open(aggregator_path(slug), encoding="utf-8") as f:
                    limits.append(time_limit(f.read()))
            return max(limits)
        return LINKEDIN_TIMEOUT if linkedin_reads(code) is not None else SCRIPT_TIMEOUT
    except ValueError:
        return SCRIPT_TIMEOUT


BOARD_URL = re.compile(r"https?://[^\s\x00-\x1f\x7f]+")


def ats_boards(code):
    """The board URLs of a script made only of `ats_list <URL>` lines; None when it is any other code.
    Raises ValueError for an `ats_list` line whose argument is not a single http(s) URL, so nothing that
    could become an option or a second argument ever reaches the reader."""
    lines = [line.strip() for line in code.splitlines() if line.strip() and not line.strip().startswith("#")]
    if not lines or not all(line.split(None, 1)[0] == "ats_list" for line in lines):
        return None
    boards = []
    for line in lines:
        arg = line[len("ats_list"):].strip()
        if not BOARD_URL.fullmatch(arg):
            raise ValueError("ats_list takes one http(s) URL, got: %s" % arg[:80])
        boards.append(arg)
    return boards


LINKEDIN_LINE = re.compile(r"linkedin_jobs(?:\s+location=(?P<location>\w[\w ,.'()-]{0,59}?))?(?:\s+mode=(?P<mode>remote|hybrid|on-site|any))?")


def linkedin_reads(code):
    """The (location, mode) of each line of a script made only of `linkedin_jobs` lines, which run the plugin's own
    LinkedIn reader; None when it is any other code. Raises ValueError for a line with anything else on it (another
    option, a second argument, a shell character), so nothing but a location text and a mode reaches the reader."""
    lines = [line.strip() for line in code.splitlines() if line.strip() and not line.strip().startswith("#")]
    if not lines or not all(line.split(None, 1)[0] == "linkedin_jobs" for line in lines):
        return None
    reads = []
    for line in lines:
        found = LINKEDIN_LINE.fullmatch(line)
        if not found:
            raise ValueError("linkedin_jobs takes only location=<text> and mode=<remote|hybrid|on-site|any>, got: %s" % line[:80])
        reads.append((found.group("location") or "Worldwide", found.group("mode") or "remote"))
    return reads


def own_reader(code):
    """True when the script is only `ats_list`, only `linkedin_jobs` or only `aggregator` lines (the plugin's own code,
    which needs no approval); False for any other code. Raises ValueError for an invalid line of any of them."""
    return ats_boards(code) is not None or linkedin_reads(code) is not None or aggregators(code) is not None


def not_generic(code, terms="", url=""):
    """The "NOT GENERIC" lines of an own script. None for the plugin's readers: their lines are settings."""
    try:
        if own_reader(code):
            return []
    except ValueError:
        return []
    return generic_check.report(code, terms, url)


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
                             "(removing it makes every script that is not only ats_list, linkedin_jobs or aggregator lines pending again)" % path)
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
    """'trusted' (the plugin's own code, or the approved content), 'new' (never approved) or 'changed'."""
    if aggregator_lines(code) is not None:
        return "trusted"  # an unknown slug too: run_code refuses it before anything runs
    try:
        if own_reader(code):
            return "trusted"
    except ValueError:
        pass  # run_code reports it as an error; it never executes
    if entry is None:
        return "new"
    return "trusted" if entry["sha256"] == digest(code) else "changed"


def run_shipped(slug, env, scratch, limit):
    """One `aggregator` line, gone on with while its script says it only ran out of its own requests or time. Returns
    one answer: every pass's jobs once, every "capped", and the rest as the last pass left it."""
    started = time.monotonic()

    def one(env, seconds):
        return json.loads(subprocess.run([sys.executable, "-I", aggregator_path(slug)], capture_output=True,
                                         text=True, cwd=scratch, timeout=seconds, env=env).stdout)

    def keyed(jobs):
        # The click's tracking differs from one request to the next.
        return {re.sub(r"[?&]utm_[^&]*", "", str(j.get("link"))): j for j in jobs}

    data = one(env, limit)
    for _ in range(MORE_PASSES):
        remaining = CONTINUED_TIMEOUT - (time.monotonic() - started)
        if "error" in data or not data.get("more") or remaining < LEAST_PASS:
            break
        again = dict(env, KINGS_RESUME=json.dumps(data["resume"]), KINGS_SECONDS=str(int(remaining - 60)))
        saved = env.get("KINGS_PROGRESS")
        mark = os.path.getsize(saved) if saved and os.path.exists(saved) else 0
        try:
            following = one(again, min(limit, remaining))
            if not isinstance(following, dict) or not isinstance(following.get("jobs"), list):
                why = "it printed no list" if "error" not in (following or {}) else str(following["error"])[:120]
            else:
                why = None
        except subprocess.TimeoutExpired:
            why = "it timed out"
        except ValueError:
            why = "its output could not be read"
        if why:
            # What was read stays, with what the pass saved before it failed and the last point it saved.
            read, resume = read_progress(scratch, mark) if saved else ([], None)
            data["jobs"] = list(keyed(list(data["jobs"]) + read).values())
            data["resume"] = resume or data["resume"]
            data["incomplete"] = "%s; a later pass failed: %s" % (data.get("incomplete"), why)
            break
        following["jobs"] = list(keyed(list(data["jobs"]) + list(following["jobs"])).values())
        capped = "; ".join(dict.fromkeys(filter(None, [data.get("capped"), following.get("capped")])))
        if capped:
            following["capped"] = capped
        data = dict(following, total=None)
    return data


def run_code(code, scratch, env=None, terms=""):
    """Runs one script's code (ats_list, linkedin_jobs or aggregator lines, or a Python program); returns (total, jobs,
    notes) or raises. The caller has already checked that the code may run. The notes, each only when it applies, say
    why the list is not the whole board: "incomplete" (the rest can still be read), "capped" (an aggregator script's
    API has no more: nobody can read the rest) or "paused" (LinkedIn refused or is paused today: nothing else of the
    source is read)."""
    limit = time_limit(code)
    env = dict(env or own_env())
    if terms:
        env["KINGS_TERMS"] = terms
    else:
        env.setdefault("KINGS_TERMS", terms)
    boards, reads, shipped = ats_boards(code), linkedin_reads(code), aggregator_reads(code)
    incomplete, paused, capped, resumes, missing = [], [], [], [], []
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
    elif shipped is not None:
        # A setting comes from the line only: one left in the runner's own environment is dropped.
        plain = {k: v for k, v in env.items() if k not in OPTION_VARIABLES + ("KINGS_SECONDS",)}
        outputs = [json.dumps(run_shipped(slug, dict(plain, **settings), scratch, limit))
                   for slug, settings in shipped]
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
        # Null: the board was searched, not counted.
        total = None if total is None or data["total"] is None else total + int(data["total"])
        jobs += list(data["jobs"])
        if data.get("paused"):
            paused.append(str(data["paused"]))
        elif data.get("incomplete"):
            incomplete.append(str(data["incomplete"]))
            if shipped is not None and data.get("resume"):
                resumes.append(data["resume"])
                missing += data.get("missing") or []
        if shipped is not None and data.get("capped"):
            capped.append(str(data["capped"]))
    # Fewer jobs than the total is not enough to call an own script's list incomplete: an aggregator may
    # count the whole site and list only what it searched. `check` warns about it; here the script says it.
    notes = {"incomplete": "; ".join(incomplete), "paused": "; ".join(dict.fromkeys(paused)),
             "capped": "; ".join(dict.fromkeys(capped))}
    # Where the unread part of a shipped script starts, for the agent that reads it: only when every incomplete line
    # says so, or the agent would skip what another one never read.
    if resumes and len(resumes) == len(incomplete):
        notes.update(resume=resumes[0] if len(resumes) == 1 else resumes, missing=list(dict.fromkeys(missing)))
    return total, jobs, {key: why for key, why in notes.items() if why}


def canonical_type(value):
    """A source's type as the plugin writes it: a Notion database may rename the options, and the index holds its
    names. Only an unknown name reads the profile."""
    kind = str(value or "").strip()
    if kind.lower() in ("", "board", *MANY_EMPLOYERS):
        return kind.lower()
    try:
        from target_rule import schema
        return schema("sources").option_key("type", kind).lower()
    except (Exception, SystemExit):  # a broken `names` section: a count never stops a run
        return kind.lower()


def many_employers(source_type, code):
    """Whether the source's jobs each need their own `company`: by its type, and with none by the reader's lines."""
    kind = canonical_type(source_type)
    if kind:
        return kind in MANY_EMPLOYERS
    try:
        return aggregators(code) is not None or linkedin_reads(code) is not None
    except ValueError:
        return False


def employers(jobs):
    """How many jobs name their employer."""
    return sum(isinstance(j.get("company"), str) and bool(j["company"].strip()) for j in jobs)


def term_filter(terms):
    terms = [t.strip() for t in terms.split(",") if t.strip()] if terms else []
    return lambda title: not terms or any_term(terms, title or "")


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
            total, jobs, notes = run_code(
                code, scratch, script_env(scratch, since, (earlier or {}).get("resume")), terms)
            result.update(notes)
        except subprocess.TimeoutExpired:
            result["error"] = "timed out after %ss" % time_limit(code)
        except UnknownAggregator as e:
            result["error"] = str(e)[:300]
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
            result["raw"] = len(jobs)  # before any filter: what tells a quiet search from a broken one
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


class Progress:
    """How many sources are done, in a small file rewritten after each one. It only informs: a write that
    fails never stops the run."""

    def __init__(self, path, total, read=0, fronts=None, done=None):
        """`fronts` says which front each source id belongs to: the groups of sources read side by side. `done` is
        what a stopped run left read: {source id: minutes from its start}; the clock goes on from there."""
        done = done or {}
        self.limits = {}
        self.path, self.lock, self.of = path, threading.Lock(), fronts or {}
        self.state = {"read": read, "total": total, "pid": os.getpid(), "reading": [], "fronts": []}
        self.fronts = {}
        for source_id, name in self.of.items():
            front = self.fronts.setdefault(name, {"name": name, "read": 0, "total": 0, "failed": 0})
            front["total"] += 1
            if source_id in done:
                front["read"] += 1
                front["minutes"] = max(front.get("minutes", 0), done[source_id])
        self.state["fronts"] = sorted(self.fronts.values(), key=lambda f: (f["name"] == OTHER_SOURCES, f["name"]))
        self.state["moved"] = time.time()
        self.started = time.time() - 60 * max(done.values(), default=0)
        self.save()

    def save(self):
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.state, f)
            os.replace(self.path + ".tmp", self.path)
        except OSError:
            pass

    def finish(self):
        with self.lock:
            self.state["finished"] = True
            self.state["minutes"] = self.minutes()
            self.save()

    def minutes(self):
        return round((time.time() - self.started) / 60, 1)

    def retry(self, total):
        with self.lock:
            self.state["retry"] = {"read": 0, "total": total}
            self.state["moved"] = time.time()
            self.save()

    def probed(self, name):
        """A second look at a source already counted as read."""
        with self.lock:
            self.state["reading"].remove(name)
            self.state["moved"] = time.time()
            self.save()

    def start(self, name, limit=0):
        """`limit` is how many seconds the source may take: `wait` is patient for that long."""
        with self.lock:
            self.state["reading"].append(name)
            self.limits[name] = limit
            self.state["patience"] = max(self.limits[n] for n in self.state["reading"])
            self.save()

    def done(self, name, source_id=None, failed=False):
        with self.lock:
            self.state["reading"].remove(name)
            self.state["moved"] = time.time()
            self.state.get("retry", self.state)["read"] += 1
            front = self.fronts.get(self.of.get(source_id))
            if front:
                if "retry" not in self.state:
                    front["read"] += 1
                    front["failed"] += failed
                elif not failed:
                    front["failed"] -= 1
                front["minutes"] = self.minutes()
            self.save()


class Finished:
    """The results of a run in progress, one line per source, so a stopped run loses only what it was reading."""

    def __init__(self, path, codes, opts):
        self.path, self.lock, self.codes = path, threading.Lock(), codes
        self.settings = [opts.terms, opts.since] + ([opts.board_terms] if opts.board_terms else [])
        self.results, self.minutes, self.only = {}, {}, bool(opts.only)
        # A run of some sources beside a stopped one neither uses nor loses what that one read.
        if self.only:
            return
        try:
            if time.time() - os.path.getmtime(path) > FINISHED_FOR:
                os.remove(path)
            # A write cut inside a character must not make the whole file unreadable.
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().split("\n")
        except OSError:
            return
        for line in lines:
            try:
                key, result, minutes = json.loads(line)
            except ValueError:
                continue  # the line being written when the run was stopped
            if result["id"] in codes and key == self.key(result["id"]):
                self.results[result["id"]] = result
                self.minutes[result["id"]] = minutes

    def key(self, source_id):
        return [*self.settings, digest(self.codes[source_id])]

    def add(self, result, minutes):
        # A failure is read again by the run that goes on, and so is LinkedIn: the pause may be over by then.
        if self.only or "error" in result or "paused" in result:
            return
        with self.lock, open(self.path, "a", encoding="utf-8") as f:
            f.write("\n" + json.dumps([self.key(result["id"]), result, minutes], ensure_ascii=False))

    def remove(self):
        if not self.only and os.path.exists(self.path):
            os.remove(self.path)


def alive(pid):
    """Whether that process is a run: after a restart the number may belong to another program."""
    found = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout
    return os.path.basename(__file__) in found


def running(out):
    """The pid of another run writing to the same folder, or None."""
    state = load_json(os.path.join(out, "run-progress.json"), {})
    pid = state.get("pid")
    return pid if pid and pid != os.getpid() and not state.get("finished") and alive(pid) else None


def detach(opts):
    """Starts the same command on its own, out of reach of the time limit of the shell that called it."""
    os.makedirs(opts.out, exist_ok=True)
    if running(opts.out):
        print("already running (pid %d): follow it with `wait --out %s`" % (running(opts.out), opts.out))
        return
    path = os.path.join(opts.out, "run-progress.json")
    if os.path.exists(path):
        os.remove(path)
    with open(os.path.join(opts.out, "run.log"), "w", encoding="utf-8") as log:
        child = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__),
                                  *[a for a in sys.argv[1:] if a != "--detach"]],
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                                 env=dict(os.environ, KINGS_DETACHED="1"))
    # `wait` may be called before the run writes its own first state.
    if not os.path.exists(path):
        save_json(path, {"read": 0, "total": 0, "pid": child.pid, "reading": []})
    print("running on its own (pid %d), log in %s: follow it with `wait --out %s`"
          % (child.pid, os.path.join(opts.out, "run.log"), opts.out))


def wait(opts):
    path, log = os.path.join(opts.out, "run-progress.json"), os.path.join(opts.out, "run.log")
    started = time.time()
    while True:
        state = load_json(path, {})
        count = "%s of %s sources" % (state.get("read"), state.get("total"))
        if state.get("finished"):
            if os.path.exists(log):
                with open(log, encoding="utf-8") as f:
                    print(f.read())
            return
        if not state.get("pid") or not alive(state["pid"]):
            if load_json(path, {}) != state:
                continue  # it was being written, or the run ended, between the two looks
            if os.path.exists(log):
                with open(log, encoding="utf-8") as f:
                    print("".join(f.readlines()[-10:]))
            if not state.get("total"):
                print("NOT STARTED: the run ended before reading any source; what it said is above (log: %s)" % log)
                sys.exit(2)
            print("STOPPED before the end, at %s: run the same command again, it goes on from there (log: %s)" % (count, log))
            sys.exit(3)
        moved = state.get("moved", started)
        if time.time() - moved > max(opts.stalled * 60, state.get("patience", 0) * 1.1):
            print("STALLED at %s: nothing finished for %d min; reading: %s. Stop it with its scripts, "
                  "`kill -- -%d`, then run the same command again"
                  % (count, (time.time() - moved) / 60, ", ".join(state.get("reading", [])) or "nothing", state["pid"]))
            sys.exit(3)
        if time.time() - started > opts.at_most * 60:
            print("STILL WORKING: %s; call wait again" % count)
            sys.exit(4)
        time.sleep(WAIT_POLL)


def by_site(sources, key, workers, one):
    """Runs the sources of one site one after another and the sites side by side."""
    groups = {}
    for s in sources:
        groups.setdefault(key(s), []).append(s)
    with concurrent.futures.ThreadPoolExecutor(max(1, min(workers, len(groups)))) as pool:
        return [r for done in pool.map(lambda group: [one(s) for s in group], groups.values()) for r in done]


def spread(sources, key):
    """The sources in an order where each group is spread evenly from the first to the last."""
    groups = {}
    for s in sources:
        groups.setdefault(key(s), []).append(s)
    placed = [((i + 0.5) / len(g), n, s) for n, g in enumerate(groups.values()) for i, s in enumerate(g)]
    return [s for _, _, s in sorted(placed, key=lambda x: x[:2])]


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
    except (OSError, ValueError):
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


def own_script(code):
    """True for a script that lists every job it gets: code of its own, or an aggregator's. The plugin's readers filter
    the titles themselves and report their own errors, so an empty list of theirs says nothing."""
    try:
        return ats_boards(code) is None and linkedin_reads(code) is None
    except ValueError:
        return False


def blank(result):
    """An own script that listed no job without saying the board is empty: a quiet search, or a broken script."""
    return "error" not in result and result.get("raw") == 0 and result.get("total") != 0


def blank_count(last, today):
    """The days in a row with no job, today's included."""
    return last.get("blank", 0) + (last.get("blank_on") != today)


def held(last, key, days):
    return bool(last.get(key)) and days_since(last[key]) < days


def queued_files(repair, source_id):
    """Where the repair queue holds a source: waiting, or given up on."""
    return [os.path.join(repair, source_id + ".json"), os.path.join(repair, "failed", source_id + ".json")]


def queued(repair, source_id):
    return bool(repair) and any(map(os.path.exists, queued_files(repair, source_id)))


def probe(code, terms=""):
    """"listed", "none" (it ran well and listed nothing) or "unknown" (it failed, timed out or was cut short)."""
    since = (datetime.date.today() - datetime.timedelta(days=PROBE_DAYS)).isoformat()
    words = dict.fromkeys(t.strip() for t in (PROBE_TERMS + "," + terms).split(",") if t.strip())
    with tempfile.TemporaryDirectory() as scratch:
        env = script_env(scratch, since, None)
        env.pop("KINGS_BOARD_TERMS", None)  # the run's own narrow choice
        try:
            _, jobs, notes = run_code(code, scratch, env, ",".join(words))
            outcome = "unknown" if "incomplete" in notes else "none"
        except (subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            jobs, outcome = [], "unknown"
        return "listed" if jobs or read_progress(scratch)[0] else outcome


def blank_entry(result, last, opts, today):
    """For an own script that listed no job: (what the health file keeps, whether the source is cleared)."""
    entry = dict(last, name=result["name"])
    # The count is what the next run compares with; a drop already flagged keeps the old one.
    if result.get("total") is not None and (opts.accept or "suspect" not in result):
        entry["total"] = result["total"]
    outcome = result.get("probe")
    if opts.accept or outcome == "listed":
        for key in BLANK_KEYS:
            entry.pop(key, None)
        if opts.accept:
            entry["accepted_on"] = today
        else:
            entry.update(passed_on=today, ok=today)
        return entry, True
    if held(last, "accepted_on", PROOF_DAYS):
        return entry, True
    # A queued repair is decided by a probe, never by an earlier pass.
    if outcome is None and held(last, "passed_on", PROBE_HOLD_DAYS) and not queued(opts.repair, result["id"]):
        return entry, True
    entry.update(blank=blank_count(last, today), blank_on=today)
    if outcome:
        entry["probed_on"] = today
    if outcome == "none":
        entry.pop("passed_on", None)
        if last.get("failed_on") != today:
            entry.update(failed=last.get("failed", 0) + 1, failed_on=today)
    result["blank_runs"] = entry["blank"]
    if entry.get("failed", 0) >= FAILED_PROBES:
        result.setdefault("suspect", "no job listed, and probes on %d days (%s and the run's terms, %d days back) listed none either"
                          % (entry["failed"], PROBE_TERMS, PROBE_DAYS))
    return entry, False


def update_health(results, opts, own=(), shipped=()):
    """Marks the suspects, keeps each source's last good total, and fills the repair queue. `shipped` are the sources
    read by the plugin's aggregator scripts: the user's repair can't rewrite those, so they are never queued."""
    today = datetime.date.today().isoformat()
    health = load_json(opts.health, {})
    queued = 0
    for r in results:
        if "skipped" in r or "pending-approval" in r or "paused" in r or "not_tried" in r:
            continue
        last = health.get(r["id"], {})
        if "error" not in r and r.get("total") is not None:
            accepted = opts.accept and (r["total"] or opts.proof)
            why = None if accepted else suspicion(r["total"], last.get("total", 0))
            if why:
                r["suspect"] = why
        empty_read, cleared = r["id"] in own and blank(r), True
        if empty_read:
            health[r["id"]], cleared = blank_entry(r, last, opts, today)
        problem = r.get("error") or r.get("suspect")
        if not problem and not empty_read and r.get("total") is None and r["id"] in own:
            health[r["id"]] = dict({k: v for k, v in last.items() if k in ("total", "ok")}, name=r["name"], ok=today)
        elif not problem and not empty_read and r.get("total") is not None:
            entry = {"name": r["name"], "total": r["total"], "ok": today}
            if not r["total"]:
                entry.update(zero_entry(last, opts.proof, today))
                r["zero_since"] = entry["zero_since"]
                if "proof" not in entry and "incomplete" not in r:
                    r["unconfirmed"] = True
            health[r["id"]] = entry
        if r["id"] in shipped:
            if problem:
                r["plugin_script"] = True
            for done in queued_files(opts.repair, r["id"]) if opts.repair else []:
                if os.path.exists(done):
                    os.remove(done)  # left by a script of the user's own that this source had before
            continue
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
        elif not cleared:
            pass  # listing nothing repairs nothing: what is queued stays
        elif r.get("unconfirmed"):
            # Stays queued until someone looks at the site: reading 0 again proves nothing.
            waiting = os.path.exists(path) or os.path.exists(os.path.join(opts.repair, "failed", r["id"] + ".json"))
            if not waiting and queued < EMPTY_PER_RUN and days_since(r["zero_since"]) >= EMPTY_DAYS:
                queued += 1
                save_json(path, {"since": today, "attempts": 0, "id": r["id"], "name": r["name"], "url": r["url"],
                                 "problem": "0 openings since %s, never confirmed on the site" % r["zero_since"],
                                 "kind": "empty", "seen": today})
        else:
            for done in queued_files(opts.repair, r["id"]):
                if os.path.exists(done):
                    os.remove(done)
    if opts.health:
        save_json(opts.health, health)


def run(opts):
    if opts.proof and not (opts.accept and opts.only and len(opts.only) == 1):
        print("--proof goes with --accept and --only <one source>", file=sys.stderr)
        sys.exit(2)
    if opts.detach:
        detach(opts)
        return
    if opts.board_terms:
        os.environ["KINGS_BOARD_TERMS"] = opts.board_terms  # read by ats_list
    if running(opts.out):
        print("ERROR: another run (pid %d) is writing to %s" % (running(opts.out), opts.out), file=sys.stderr)
        sys.exit(2)
    if not os.environ.get("KINGS_DETACHED") and os.path.exists(os.path.join(opts.out, "run.log")):
        os.remove(os.path.join(opts.out, "run.log"))  # an earlier run's: `wait` would print it as this one's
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
    if REFUSE_NOT_GENERIC:
        for w in waiting:
            problems = not_generic(codes[w["id"]], opts.terms, w["url"])
            if problems:
                w["not-generic"] = problems
    finished = Finished(os.path.join(opts.out, "finished.jsonl"), {s["id"]: codes[s["id"]] for s in index}, opts)
    everyone, index = index, [s for s in index if s["id"] not in finished.results]
    if finished.results:
        print("going on from a stopped run: %d sources already read" % len(finished.results))
        for r in finished.results.values():
            fresh = [j for j in r["jobs"] if normalize(j.get("link") or "") not in known]
            r.update(jobs=fresh, known=r["known"] + len(r["jobs"]) - len(fresh))

    refused, retrying = [0], []

    def blocked():
        return refused[0] >= REFUSED_IN_A_ROW

    def one(source, earlier=None):
        name = source.get("name", source["id"])
        code = codes[source["id"]]
        progress.start(name, most_time(code))
        result, is_workday = {"error": "stopped"}, WORKDAY.search(code)
        try:
            if is_workday and blocked():
                result = {"id": source["id"], "name": name, "url": source.get("url", ""), "type": source.get("type", ""),
                          "jobs": [], "known": 0, "not_tried": True,
                          "error": "not tried: Workday answered none of the last %d boards" % REFUSED_IN_A_ROW}
            else:
                result = run_one(source, code, opts.terms, opts.since, known, earlier)
                if is_workday and not retrying:
                    refused[0] = refused[0] + 1 if "error" in result else 0
        finally:
            progress.done(name, source["id"], "error" in result)
        finished.add(result, progress.minutes())
        return result

    clusters_of = {}
    for source_id, code in codes.items():
        found = WORKDAY.search(code)
        if found:
            clusters_of.setdefault(found.group(1).lower(), []).append(source_id)

    def cluster(source):
        found = LANE.search(codes[source["id"]])
        if found.group(2):
            return found.group(2).lower()
        name = found.group(1).lower()
        return "Workday " + (name if len(clusters_of[name]) >= OWN_FRONT else "(other servers)")

    def front(source):
        return cluster(source) if WORKDAY.search(codes[source["id"]]) else OTHER_SOURCES

    def host(source):
        # Workday tenants have a host each and share the limit.
        if LANE.search(codes[source["id"]]):
            return cluster(source)
        return urlsplit(source.get("url") or "").netloc.lower().removeprefix("www.") or source["id"]

    browser = [s for s in index if USES_PLAYWRIGHT.search(codes[s["id"]])]
    skipped = []
    if browser and not playwright_ready(not opts.no_playwright):
        skipped = [{"id": s["id"], "name": s.get("name", s["id"]), "url": s.get("url", ""),
                    "type": s.get("type", ""), "skipped": "Playwright not available"} for s in browser]
        browser = []
    plain = [s for s in index if not USES_PLAYWRIGHT.search(codes[s["id"]])]
    # Workday and Eightfold refuse a crowd from one IP, so they are read apart from the other sources.
    workday = spread([s for s in plain if WORKDAY.search(codes[s["id"]])],
                     lambda s: WORKDAY.search(codes[s["id"]]).group(1).lower())
    lane = [s for s in plain if LANE.search(codes[s["id"]]) and not WORKDAY.search(codes[s["id"]])]
    apart = {s["id"] for s in workday + lane}
    others = [s for s in plain if s["id"] not in apart]
    progress = Progress(os.path.join(opts.out, "run-progress.json"),
                        len(plain) + len(browser) + len(finished.results), len(finished.results),
                        {s["id"]: front(s) for s in everyone if s["id"] not in {x["id"] for x in skipped}},
                        finished.minutes)
    with concurrent.futures.ThreadPoolExecutor(opts.workers) as pool, \
            concurrent.futures.ThreadPoolExecutor(1) as side, \
            concurrent.futures.ThreadPoolExecutor(WORKDAY_READERS) as readers, \
            concurrent.futures.ThreadPoolExecutor(PLAYWRIGHT_WORKERS) as browsers:
        clusters = side.submit(by_site, lane, cluster, max(1, len(lane)), one)
        boards = [readers.submit(one, s) for s in workday]
        rendered = [browsers.submit(one, s) for s in browser]
        results = list(pool.map(one, others)) + clusters.result() + [r.result() for r in boards + rendered]

    # Most failures of a big run are a board refusing the crowd: once more, quietly, before calling it broken.
    # A script that saved its progress resumes where it stopped instead of reading the source again.
    failed = {r["id"]: r.get("partial") for r in results if "error" in r}
    # The first error is kept even when the retry works, so the report can say what went wrong.
    first_error = {r["id"]: r["error"] for r in results if "error" in r}
    # The second try holds only failures, so a row of them says nothing there: Workday is read again only when the
    # first pass did not end with it blocked.
    again = [s for s in index if s["id"] in failed and not (blocked() and WORKDAY.search(codes[s["id"]]))]
    if again:
        progress.retry(len(again))
        retrying.append(True)
        refused[0] = 0
        time.sleep(RETRY_PAUSE)
        retried = {r["id"]: r for r in by_site(again, host, RETRY_WORKERS, lambda s: one(s, failed[s["id"]]))}
        results = [dict(retried[r["id"]], retried=True, first_error=first_error[r["id"]]) if r["id"] in retried
                   else r for r in results]
    results += list(finished.results.values()) + skipped + waiting

    def look_again(source):
        name, code = source.get("name", source["id"]), codes[source["id"]]
        progress.start(name, most_time(code))
        try:
            by_id[source["id"]]["probe"] = probe(code, opts.terms)
        finally:
            progress.probed(name)

    before, by_id = load_json(opts.health, {}), {r["id"]: r for r in results}
    own = {s["id"] for s in everyone if s["id"] in by_id and own_script(codes[s["id"]])}
    today, due = datetime.date.today().isoformat(), []
    for s in everyone:
        if s["id"] not in own or opts.accept or not blank(by_id[s["id"]]):
            continue
        last = before.get(s["id"], {})
        runs = blank_count(last, today)
        repairing = queued(opts.repair, s["id"])
        if repairing or (runs >= BLANK_RUNS and not held(last, "accepted_on", PROOF_DAYS)
                         and not held(last, "passed_on", PROBE_HOLD_DAYS)):
            # The longest unprobed goes first, so probes that conclude nothing never keep the others from a turn.
            due.append(((not repairing, last.get("probed_on", ""), -runs), s))
    due = [s for _, s in sorted(due, key=lambda d: d[0])[:MAX_PROBES]]
    for rendering, workers in ((False, RETRY_WORKERS), (True, PLAYWRIGHT_WORKERS)):
        group = [s for s in due if bool(USES_PLAYWRIGHT.search(codes[s["id"]])) == rendering]
        if group:
            by_site(group, host, workers, look_again)
    update_health(results, opts, own, {s["id"] for s in everyone if aggregator_lines(codes[s["id"]]) is not None})
    save_json(os.path.join(opts.out, "script-results.json"), results)
    finished.remove()

    failed = [r for r in results if "error" in r]
    partial = [r for r in failed if r.get("partial")]
    suspect = [r for r in results if "suspect" in r]
    pending = [r for r in results if "pending-approval" in r]
    incomplete = [r for r in results if "incomplete" in r]
    paused = [r for r in results if "paused" in r]
    capped = [r for r in results if "capped" in r]
    recovered = [r for r in results if r.get("retried") and "error" not in r]
    empty = [r for r in results if r.get("total") == 0 and "suspect" not in r and "paused" not in r]
    quiet = [r for r in results if "blank_runs" in r and "suspect" not in r]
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
    if quiet:
        print("%d scripts listed no job (checked with broad terms after %d days in a row)" % (len(quiet), BLANK_RUNS))
    for f in progress.state["fronts"]:
        print("  FRONT: %s — %d of %d sources in %s min, %d failed"
              % (f["name"], f["read"], f["total"], f.get("minutes", 0), f["failed"]))
    if partial:
        print("%d failed sources read partway: their jobs so far are kept, an agent continues from where each stopped"
              % len(partial))
    for r in recovered:
        print("  RECOVERED: %s — first try failed: %s" % (r["name"], r["first_error"]))
    for r in pending:
        why = "; it can't be approved until fixed, %s" % r["not-generic"][0] if "not-generic" in r else ""
        print("  PENDING APPROVAL: %s — script %s, not run (an agent reads the source)%s"
              % (r["name"], r["pending-approval"], why))
    for r in incomplete:
        print("  INCOMPLETE: %s — %s (the jobs listed are kept, an agent reads the rest)%s"
              % (r["name"], r["incomplete"], "; missing: %s; resume at %s" % (", ".join(r.get("missing", [])) or
                 "the rest of the list", json.dumps(r["resume"])) if "resume" in r else ""))
    for r in capped:
        print("  CAPPED: %s — %s (the API gives no more: the jobs listed are kept, no agent reads it for this)"
              % (r["name"], r["capped"]))
    for r in paused:
        print("  PAUSED: %s — %s (the %d jobs read are kept; no agent reads this source today)"
              % (r["name"], r["paused"], len(r.get("jobs", []))))
    for r in failed + suspect:
        part = r.get("partial")
        print("  %s: %s — %s%s" % ("FAILED" if "error" in r else "SUSPECT", r["name"], r.get("error") or r["suspect"],
                                   " (%d jobs read, resume at %s)" % (len(part["read"]), json.dumps(part["resume"]))
                                   if part else ""))
        if r.get("plugin_script"):
            print("    a script of the plugin, not queued for repair: if it goes on failing, update the plugin")
    many = [r for r in results if r.get("jobs") and many_employers(r.get("type"), codes.get(r["id"], ""))]
    if many:
        print("company: %d of %d jobs from sources with many employers name one"
              % (sum(employers(r["jobs"]) for r in many), sum(len(r["jobs"]) for r in many)))
    unnamed = [r["name"] for r in many if not employers(r["jobs"])]
    if unnamed:
        print("WARNING: no job names its employer, return `company` if the answer has it: %s%s"
              % (", ".join(unnamed[:15]), "…" if len(unnamed) > 15 else ""))
    sys.stdout.flush()  # `wait` prints the log as soon as the run says it finished
    progress.finish()


def set_script(opts):
    index = load_index(opts.scripts)
    entry = next((s for s in index if s["id"] == opts.id), None)
    with open(opts.file, "rb") as f:
        code = f.read().decode("utf-8", "replace")
    url = opts.url if opts.url is not None else (entry or {}).get("url", "")
    problems = not_generic(code, opts.terms, url)
    for line in problems:
        print("%s: %s" % (opts.id, line))
    if problems and REFUSE_NOT_GENERIC:
        print("%s: not stored, the script is not generic" % opts.id, file=sys.stderr)
        sys.exit(1)
    os.makedirs(opts.scripts, exist_ok=True)
    shutil.copyfile(opts.file, os.path.join(opts.scripts, opts.id + ".txt"))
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
    problems = not_generic(code, opts.terms, opts.url)
    for line in problems:
        print(line)
    sys.stdout.flush()
    matches = term_filter(opts.terms)
    started = time.time()
    try:
        with tempfile.TemporaryDirectory() as scratch:
            env = dict(own_env(), KINGS_TERMS=opts.terms)
            if opts.since:
                env["KINGS_SINCE"] = opts.since
            total, jobs, notes = run_code(
                code, scratch, env,
                opts.terms if linkedin_reads(code) is not None or
                (ats_boards(code) is not None and WORKDAY.search(code)) else "")
    except subprocess.TimeoutExpired:
        print("FAIL: timed out after %ss" % time_limit(code))
        sys.exit(1)
    except (ValueError, KeyError, TypeError) as e:
        print("FAIL: bad output: %s" % e)
        sys.exit(1)
    links = {j.get("link") for j in jobs}
    matched = [j for j in jobs if matches(j.get("title"))]
    missing = [k for k in ("title", "link") if any(not j.get(k) for j in jobs)]
    print("total: %s · jobs listed: %d · distinct links: %d · matching the terms: %d · %.1fs"
          % ("not counted" if total is None else total, len(jobs), len(links), len(matched), time.time() - started))
    if missing:
        print("WARNING: some jobs lack %s" % ", ".join(missing))
    if total and len(jobs) < total:
        print("WARNING: %d jobs listed for a total of %d — did the script reach the last page?" % (len(jobs), total))
    if "incomplete" in notes:
        print("WARNING: incomplete list — %s" % notes["incomplete"])
    if "capped" in notes:
        print("NOTE: the API gives no more — %s" % notes["capped"])
    if "paused" in notes:
        print("WARNING: LinkedIn paused — %s" % notes["paused"])
    elif own_script(code) and not jobs and total != 0:
        print("WARNING: no job listed, and the board is not said to be empty: a broken script looks like this; "
              "try terms that have openings")
    print("company: %d of %d jobs name one" % (employers(jobs), len(jobs)))
    if many_employers(opts.type, code) and jobs and not employers(jobs):
        print("WARNING: no job names its employer; return `company` if the answer has it")
    for j in (matched or jobs)[:5]:
        print("  - %s | %s | %s | %s" % (j.get("title"), j.get("location"), j.get("date"), j.get("link")))
    if problems and REFUSE_NOT_GENERIC:
        sys.exit(1)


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
        code = read_script(opts.scripts, s["id"])
        state = approval_state(code, approved.get(s["id"]))
        if state != "trusted":
            problems = not_generic(code, opts.terms, s.get("url", ""))
            found += 1
            print("%s\t%s\t%s" % (s["id"], s.get("name", ""),
                                  "not generic" if problems and REFUSE_NOT_GENERIC else state))
            sys.stdout.flush()
            for line in problems:
                print("%s: %s" % (s["id"], line), file=sys.stderr)
    if not found:
        print("no script waiting for approval")


def show(opts):
    approved = load_or_exit(opts)
    code = read_script(opts.scripts, opts.id)
    entry = approved.get(opts.id)
    state = approval_state(code, entry)
    if state == "trusted":
        state = "approved on %s" % entry["date"] if entry and entry["sha256"] == digest(code) \
            else "only ats_list, linkedin_jobs or aggregator lines, needs no approval"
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
    count = refused = 0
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
        problems = not_generic(code, opts.terms, index[source_id].get("url", ""))
        for line in problems:
            print("%s: %s" % (source_id, line))
        if problems and REFUSE_NOT_GENERIC:
            print("%s: not approved, the script is not generic" % source_id, file=sys.stderr)
            refused += 1
            continue
        approved[source_id] = {"sha256": digest(code), "date": today, "code": code}
        count += 1
    save_approvals(approvals_path(opts), approved)
    print("approved %d script%s" % (count, "" if count == 1 else "s"))
    if refused:
        sys.exit(1)


def lint(opts):
    if not os.path.isdir(opts.scripts):
        print("ERROR: no scripts folder at %s" % opts.scripts, file=sys.stderr)
        sys.exit(2)
    if not opts.terms:
        print("NOTE: no --terms given, so only common job words are known: pass the profile's search terms")
    index = {s["id"]: s for s in load_index(opts.scripts)}
    ids = sorted(f[:-4] for f in os.listdir(opts.scripts) if f.endswith(".txt"))
    bad = unread = 0
    for source_id in ids:
        entry = index.get(source_id, {})
        try:
            code = read_script(opts.scripts, source_id)
        except (OSError, UnicodeDecodeError) as e:
            print("%s (%s): not read, %s" % (source_id, entry.get("name", source_id), e))
            unread += 1
            continue
        problems = not_generic(code, opts.terms, entry.get("url", ""))
        bad += bool(problems)
        for line in problems:
            print("%s (%s): %s" % (source_id, entry.get("name", source_id), line))
    print("%d scripts read, %d not generic%s" % (len(ids) - unread, bad, ", %d not read" % unread if unread else ""))
    if bad or unread:
        sys.exit(1)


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
    r.add_argument("--board-terms", default="", help="what a Workday board is searched by (default: the first of --terms)")
    r.add_argument("--since", type=day)
    r.add_argument("--known", nargs="*")
    r.add_argument("--workers", type=int, default=16)
    r.add_argument("--approvals")
    r.add_argument("--health")
    r.add_argument("--repair")
    r.add_argument("--no-playwright", action="store_true")
    r.add_argument("--only", nargs="*")
    r.add_argument("--accept", action="store_true")
    r.add_argument("--proof", default="")
    r.add_argument("--detach", action="store_true")
    r.set_defaults(go=run)
    w = sub.add_parser("wait")
    w.add_argument("--out", required=True)
    w.add_argument("--stalled", type=float, default=15)
    w.add_argument("--at-most", type=float, default=50)
    w.set_defaults(go=wait)
    s = sub.add_parser("set")
    s.add_argument("--scripts", required=True)
    s.add_argument("id")
    s.add_argument("file")
    for key in ("name", "url", "type", "category"):
        s.add_argument("--" + key)
    s.add_argument("--off", action="store_true")
    s.add_argument("--terms", default="")
    s.set_defaults(go=set_script)
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--terms", default="")
    c.add_argument("--url", default="")
    c.add_argument("--since", type=day)
    c.add_argument("--type", default="")
    c.set_defaults(go=check)
    for name, go in (("pending", pending), ("show", show), ("approve", approve)):
        a = sub.add_parser(name)
        a.add_argument("--scripts", required=True)
        a.add_argument("--approvals")
        if name != "show":
            a.add_argument("--terms", default="")
        if name == "show":
            a.add_argument("id")
        if name == "approve":
            a.add_argument("ids", nargs="*")
            a.add_argument("--all", action="store_true")
        a.set_defaults(go=go)
    check_all = sub.add_parser("lint")
    check_all.add_argument("--scripts", required=True)
    check_all.add_argument("--terms", default="")
    check_all.set_defaults(go=lint)
    parser = sub.add_parser("list")
    parser.add_argument("--scripts", required=True)
    parser.set_defaults(go=list_scripts)
    opts = args.parse_args()
    opts.go(opts)


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
