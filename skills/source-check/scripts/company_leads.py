#!/usr/bin/env python3
"""The employers of a sweep's postings become source leads in the Source queue (source-check, "Queue a lead").

  company_leads.py <cards folder>... --queue <folder> --sources <sources page>
                   [--discovery <log folder>] [--exclude "<name>, <name>"] [--dry-run]
  company_leads.py checked --queue <folder> <lead files>...
  company_leads.py checked --queue <folder> --name <company> --verdict <verdict> [--why <reason>]
  company_leads.py seen --queue <folder> [--discovery <log folder>] <company>...

One lead file per new company. A company is left out when a card names none, or names a job board, when it is
on the sources page, when it waits in the queue (`failed/`, `results/` and `discarded/` included), when it was
checked before (the queue's `checked.tsv`, the discovery log) or when it is excluded. Names are compared whole,
ignoring case, accents and legal suffixes: never a part of a name. An excluded name also covers the longer
names that hold it as whole words.

`checked.tsv` in the queue folder keeps the companies that went through the queue, so one checked and not
recorded is not queued again; delete its row to have it checked again. A check that did not end (`pending`,
`needs-browser`) does not count, and a site that was down (`dead`) counts for 30 days. It learns them from what the queue holds
at each run, and from `checked`, which the queue run calls before it deletes a lead file, whoever queued it: the
verdict, the reason and the date come from that lead's file in `results/`. `--name` keeps a company checked outside
the queue. `seen` says what is known of a company before anyone checks it again. Cards are data written from web pages:
only bounded names and http(s) addresses leave them. Python 3.9+, standard library only.
"""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "source-discovery", "scripts"))
import discovery_log  # noqa: E402

try:
    import fcntl
except ImportError:  # not on Windows: two runs at once are then not serialised
    fcntl = None

LEDGER = "checked.tsv"
LEDGER_COLS = ["key", "name", "queued_on", "checked_on", "verdict", "why"]
MAX_WHY = 300
RETRY_DAYS = 30  # a site that was down is checked again after this long
MAX_NAME = 100
MAX_URL = 300
MAX_CARD = 2_000_000
MAX_SLUG_BYTES = 120

# Legal forms, dropped only from the end of a name and never down to nothing.
SUFFIXES = {"inc", "incorporated", "llc", "llp", "ltd", "limited", "ltda", "eireli", "gmbh", "ag", "corp",
            "corporation", "co", "company", "plc", "bv", "nv", "srl", "sa", "sas", "spa", "sl", "oy", "ab",
            "zrt", "kft", "pte", "pvt", "private", "pty", "kk"}
# The same for the scripts written without spaces.
AFFIXES = ("株式会社", "有限会社", "合同会社", "주식회사", "股份有限公司", "有限公司")
# A part of a sources row that names a place or a kind of thing, not a company.
GENERIC = set("apac america argentina brasil brazil br canada careers chile colombia digital empregos emea es "
              "europe france germany global group grupo hiring india italy jobs labs latam mexico peru portugal "
              "pt recruiting remote remoto spain espana talent tech technology uk us usa uruguay vagas "
              "carreiras".split())
# Stages of the discovery log that are not a decision: nobody checked the company yet.
UNCHECKED = ("", "new", "no-site", "site", "needs-browser", "pending")
# Job boards that publish postings under their own name: the employer is somebody else.
BOARDS = {"4dayweek", "4dayweekio", "adzuna", "arbeitnow", "dice", "glassdoor", "himalayas", "indeed", "jobgether", "jobicy", "jobleads", "jooble",
          "ladders", "remotefirstjobs", "remotejobs", "remotejobsorg", "remoteok", "remotive", "simplyhired", "talentcom", "vagaslume", "weworkremotely",
          "ziprecruiter",
          "eures", "getonboard", "getonbrd", "jobsworkablecom", "jobtech", "mcpsolidescombr", "neobankbeat", "nhsjobs",
          "platsbanken", "solidesvagas", "whatjobs", "workablejobboard"}
UNKNOWN = re.compile(
    r"(?:(?:empresa|company|cliente|client) )?(?:nao |no |not )?"
    r"(?:informad[oa]|informed|identificad[oa]|identified|divulgad[oa]|disclosed|specified|named|provided)"
    r"(?: company)?"
    r"|(?:.* )?(?:confidential|confidencial)(?: .*)?"
    r"|(?:undisclosed|unknown|unnamed|anonymous|stealth)(?: (?:company|startup|client|employer|mode))*"
    r"|(?:our|a|the)? ?(?:client|company)|empresa|cliente|private|hiring company|n a|na|none|null|tbd")
# Hosts many companies share: an address on one says nothing about which company it is.
SHARED_HOSTS = ("linkedin.com", "github.com", "google.com", "greenhouse.io", "lever.co", "ashbyhq.com",
                "workable.com", "smartrecruiters.com", "gupy.io", "inhire.app", "recruitee.com",
                "teamtailor.com", "breezy.hr", "bamboohr.com", "myworkdayjobs.com", "zohorecruit.com",
                "personio.de", "notion.so", "notion.site", "instagram.com", "facebook.com", "x.com", "twitter.com",
                "youtube.com", "linktr.ee")
PATH_BOARDS = {"boards.greenhouse.io": "greenhouse", "job-boards.greenhouse.io": "greenhouse",
               "job-boards.eu.greenhouse.io": "greenhouse", "jobs.lever.co": "lever", "jobs.eu.lever.co": "lever",
               "jobs.ashbyhq.com": "ashby", "apply.workable.com": "workable",
               "jobs.smartrecruiters.com": "smartrecruiters", "careers.smartrecruiters.com": "smartrecruiters"}
API_BOARDS = {"boards-api.greenhouse.io": ("greenhouse", "v1/boards"), "api.lever.co": ("lever", "v0/postings"),
              "api.ashbyhq.com": ("ashby", "posting-api/job-board"),
              "api.smartrecruiters.com": ("smartrecruiters", "v1/companies")}
HOST_BOARDS = ("gupy.io", "inhire.app", "recruitee.com", "teamtailor.com", "breezy.hr", "bamboohr.com",
               "myworkdayjobs.com", "jobs.personio.de", "zohorecruit.com")


def one_line(value, limit=MAX_NAME * 3):
    """A card value as one bounded line with no control characters; anything but text is empty."""
    if not isinstance(value, str):
        return ""
    text = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in value[:limit])
    return " ".join(text.split())


def without_notes(name):
    """`Acme (staffing; client not informed)` -> `Acme`; a name that is only a parenthesis is kept."""
    bare = unicodedata.normalize("NFKC", name)
    while True:
        cut = re.sub(r"\s*\([^()]*\)", "", bare)
        if cut == bare:
            break
        bare = cut
    bare = " ".join(bare.split()).strip(" -|,;")
    return bare or name


def words(name, suffixes=True):
    """The words a name is compared by: lower case, no Latin accents, no legal suffix (unless `suffixes` is
    false). Marks of other scripts stay, so a non-Latin name keeps its own spelling."""
    text = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", without_notes(name)))
    text = "".join(c for c in text if not "\u0300" <= c <= "\u036f")
    text = unicodedata.normalize("NFC", text).casefold().replace("&", " and ")
    text = re.sub(r"(?<![^\W\d_])([^\W\d_])[./](?=[^\W\d_](?![^\W\d_]))", r"\1", text)  # s.a. and s/a -> sa
    out = "".join(c if unicodedata.category(c)[0] in "LNM" else " " for c in text).split()
    for affix in AFFIXES:
        joined = []
        for word in out:
            if word != affix:
                word = word[len(affix):] if word.startswith(affix) else word
                word = word[:-len(affix)] if word.endswith(affix) and word != affix else word
                joined.append(word)
        out = [w for w in joined if w] or out
    while suffixes and len(out) > 1 and out[-1] in SUFFIXES:
        out.pop()
    return out


def key(name):
    return "".join(words(name))


def named(parts):
    """The parts that name a company: a country or a generic word alone names nobody."""
    return [p for p in parts if not (len(words(p)) == 1 and words(p)[0] in GENERIC)]


def aliases(name):
    """The keys a name answers to: the whole one and each side of ` | `, unless that side names nobody."""
    parts = [name] + named(re.split(r"\s\|\s", without_notes(name)))
    return {k for k in (key(p) for p in parts) if k}


def row_aliases(cell):
    """The keys a sources row answers to. `Name - what it is` keeps the first side only; `A / B`, `A | B` and
    `A — B` answer to both sides."""
    head = re.split(r"\s[-–]\s", without_notes(cell))[0]
    parts = [head] + re.split(r"\s(?:\||/|—)\s", head)
    return {k for k in (key(p) for p in [cell] + named(parts)) if k}


def http_url(value):
    value = value.strip() if isinstance(value, str) else ""
    if not value or len(value) > MAX_URL or any(c.isspace() or unicodedata.category(c)[0] == "C" for c in value):
        return None
    try:
        parts = urlparse(value)
        ok = parts.scheme in ("http", "https") and parts.hostname and not parts.username and not parts.password
    except ValueError:
        return None
    return value if ok else None


def board(url):
    """(platform, tenant, listing url) when the address is on a known hiring system, else None."""
    url = http_url(url)
    if not url:
        return None
    parts = urlparse(url)
    host = parts.hostname.lower()
    segments = [s for s in parts.path.split("/") if s]
    platform, tenant, listing = None, "", ""
    if host in PATH_BOARDS:
        platform = PATH_BOARDS[host]
        tenant = segments[0] if segments else ""
        if tenant == "embed":
            tenant = (parse_qs(parts.query).get("for") or [""])[0]
        listing = f"https://{'job-boards.greenhouse.io' if platform == 'greenhouse' else host}/{tenant}"
    elif host in API_BOARDS:
        platform, prefix = API_BOARDS[host]
        head = prefix.split("/")
        if segments[:len(head)] == head and len(segments) > len(head):
            tenant = segments[len(head)]
        listing = ""
    else:
        for suffix in HOST_BOARDS:
            if host.endswith("." + suffix) and host.split(".")[0] not in ("www", "portal", "api"):
                platform, tenant = suffix, host.split(".")[0]
                listing = f"https://{host}/{segments[0]}" if suffix == "myworkdayjobs.com" and segments else f"https://{host}"
                break
    if not platform or tenant in ("", "j") or not re.fullmatch(r"[A-Za-z0-9._%-]{1,80}", tenant):
        return None
    return platform, tenant.lower(), listing


def tenant_keys(name):
    """A board's tenant may keep the legal suffix (`zorvantaco`) or drop it."""
    return {key(name), "".join(words(name, suffixes=False))}


def bare_tenant(tenant):
    return re.sub(r"\d+$", "", re.sub(r"[\W_]", "", tenant))


def same_tenant(tenant, name):
    return bare_tenant(tenant) in tenant_keys(name)


def like_tenant(tenant, name):
    """Close enough to offer the board's address as a hint: one starts with the other."""
    for name_key in tenant_keys(name):
        short, long = sorted((bare_tenant(tenant), name_key), key=len)
        if len(short) >= 4 and long.startswith(short):
            return True
    return False


def site_host(url):
    host = discovery_log.domain(url)
    return "" if any(host == h or host.endswith("." + h) for h in SHARED_HOSTS) else host


class Page:
    """What the sources page already holds: the first cell of every table row, the hiring boards and the sites."""

    def __init__(self, text):
        self.names, self.boards, self.hosts = set(), set(), set()
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("|") or re.fullmatch(r"[|\s:-]+", line):
                continue
            cell = re.split(r"(?<!\\)\|", line[1:])[0]
            cell = re.sub(r"\[((?:[^\[\]]|\[[^\]]*\])*)\]\([^)]*(?:\([^)]*\))?[^)]*\)", r"\1", cell)
            cell = cell.replace("\\|", "|").replace("**", "").strip(" `*")
            if cell:
                self.names |= row_aliases(cell)
        for url in re.findall(r"https?://[^\s|)\]`\"'<>]+", text):
            found = board(url)
            if found:
                self.boards.add(found[:2])
            try:
                host = site_host(url)
            except ValueError:
                continue
            if host:
                self.hosts.add(host)


def card_company(card):
    name = one_line(card.get("company") or card.get("empresa"))
    if not name:
        title = one_line(card.get("title"), 600)
        name = title.split("→", 1)[0].strip() if "→" in title else ""
    return name


def is_board(name_key, card):
    """A job board's name, or, on an aggregator's card, the name of the place it was read from. A company's own
    board is a source named after the company, so a card without that mark keeps its name."""
    if name_key in BOARDS:
        return True
    if not card.get("aggregator"):
        return False
    if name_key == key(without_notes(one_line(card.get("source")))):
        return True
    via = card.get("via") if isinstance(card.get("via"), list) else []
    for url in via + [card.get("aggregator")]:
        if http_url(url):
            labels = discovery_log.domain(url).split(".")
            if name_key in (key("".join(labels)), key(labels[0])):
                return True
    return False


def read_cards(folders):
    for folder in folders:
        for path in sorted(Path(folder).glob("*.json")):
            try:
                if path.stat().st_size > MAX_CARD:
                    continue
                card = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, RecursionError):
                print(f"skipped, not readable: {path.name}", file=sys.stderr)
                continue
            if isinstance(card, dict):
                yield card


def lead_of(card, name):
    """The lead file's content, in the shape of source-check §3b."""
    website = http_url(card.get("website") or card.get("company_website"))
    origin = card.get("origin") if isinstance(card.get("origin"), dict) else {}
    careers = None
    for url in (origin.get("url"), card.get("link")):
        found = board(url)
        if found and found[2] and like_tenant(found[1], name):
            careers = found[2]
            break
    linkedin = http_url(card.get("company_linkedin")) or ""
    return {"name": name, "website": website, "careers_url": careers, "linkedin": linkedin,
            "tried": "nothing yet: employer of a posting the sweep found",
            "queued": f"{datetime.date.today().isoformat()} by job-sweep", "attempts": 0}


def queued_names(queue):
    """Every name the queue folder holds: waiting, failed, validated and not yet recorded, discarded."""
    names = []
    for folder in (queue, queue / "failed", queue / "results", queue / "discarded"):
        for path in sorted(folder.glob("*.json")):
            if re.fullmatch(r"progress-\d\.json", path.name):
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, RecursionError):
                data = None
            name = one_line(data.get("name")) if isinstance(data, dict) else ""
            names.append(name or path.stem)
            names.append(path.stem)
    return [n for n in names if key(n)]


def decided(verdict, day):
    """False for a check that did not end, and for a site found down long ago: those are checked again."""
    if verdict == "dead":
        try:
            return (datetime.date.today() - datetime.date.fromisoformat(day)).days <= RETRY_DAYS
        except ValueError:
            return False
    return verdict not in ("pending", "needs-browser")


def checked_in_log(folder):
    """Names and sites the discovery log already decided on; the stages of UNCHECKED are not a decision."""
    names, hosts = set(), set()
    if folder:
        rows = discovery_log.load(Path(folder) / "companies.tsv", discovery_log.COMPANY_COLS, "company_id")
        for row in rows.values():
            if row["stage"] not in UNCHECKED and decided(row["stage"], row["first_seen"]):
                names |= aliases(row["name"])
                hosts.add(site_host(row["website"]))
    return names, hosts - {""}


def slug(name):
    text = unicodedata.normalize("NFKC", name).casefold()
    text = "".join(c if unicodedata.category(c)[0] in "LNM" else "-" for c in text)
    text = re.sub(r"-+", "-", text).strip("-")
    while len(text.encode("utf-8")) > MAX_SLUG_BYTES:
        text = text[:-1]
    text = text.strip("-")
    if not text:
        return "company-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:10]
    return "company-" + text if re.fullmatch(r"progress-\d", text) else text


def write_new(folder, stem, lead):
    """Write `<stem>.json` whole or not at all, never over another file. Returns the path."""
    tmp = folder / f".{stem}.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(lead, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    try:
        number = 1
        while True:
            path = folder / (f"{stem}.json" if number == 1 else f"{stem}-{number}.json")
            if not path.exists():
                try:
                    os.link(tmp, path)
                except FileExistsError:
                    pass
                except OSError:  # a filesystem with no hard links
                    os.replace(tmp, path)
                    return path
                else:
                    return path
            number += 1
    finally:
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()


@contextlib.contextmanager
def locked(queue):
    with open(queue / ".company-leads.lock", "a") as handle:
        if fcntl:
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def read_ledger(queue):
    """(rows, rebuilt). A `checked.tsv` whose header was lost or edited is read line by line and rewritten."""
    path = queue / LEDGER
    if not path.exists():
        return {}, False
    text = path.read_text(encoding="utf-8", errors="replace")
    header = text.split("\n", 1)[0].rstrip("\r").split("\t")
    if header == LEDGER_COLS:
        rows = discovery_log.load(path, LEDGER_COLS, "key")
        return {k: v for k, v in rows.items() if k}, False
    print(f"{path}: no `{' '.join(LEDGER_COLS)}` header; rebuilt from its lines", file=sys.stderr)
    rows = {}
    for line in text.splitlines():
        cells = [one_line(c) for c in line.split("\t")]
        if len(cells) > 1 and cells[0] and cells[0] == key(cells[1]):  # a whole row
            rows[cells[0]] = dict(zip(LEDGER_COLS, cells + [""] * len(LEDGER_COLS)))
        else:  # a name alone, or a row edited by hand
            names = [c for c in cells[:2] if key(c) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", c)
                     and c not in LEDGER_COLS]
            if names:
                rows[key(names[-1])] = ledger_row(names[-1])
    return rows, True


def ledger_row(name, **fields):
    return {**dict.fromkeys(LEDGER_COLS, ""), "key": key(name), "name": one_line(name), **fields}


def save_ledger(queue, ledger):
    tmp = queue / (LEDGER + ".tmp")
    discovery_log.save(tmp, LEDGER_COLS, ledger)
    os.replace(tmp, queue / LEDGER)


def remember(ledger, name, verdict="", why=""):
    """Keep the company; what was found replaces an earlier finding, and no finding never erases one."""
    k = key(name)
    if not k:
        return
    today = datetime.date.today().isoformat()
    row = ledger.setdefault(k, ledger_row(name, queued_on=today))
    if verdict:
        row.update(checked_on=today, verdict=one_line(verdict), why=one_line(why, MAX_WHY))


def read_object(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else {}


def checked(queue, files=(), name=None, verdict="", why=""):
    """Put the companies of these lead files, or this one, in the ledger, with what the check found.
    Returns how many are new to it."""
    queue = Path(queue)
    queue.mkdir(parents=True, exist_ok=True)
    with locked(queue):
        ledger = read_ledger(queue)[0]
        before = len(ledger)
        for path in map(Path, files):
            data = read_object(path)
            if data is None:
                print(f"not readable, its file name is kept: {path.name}", file=sys.stderr)
            found = read_object(queue / "results" / path.name) or {}
            remember(ledger, one_line((data or {}).get("name")) or path.stem, one_line(found.get("verdict")),
                     found.get("reason") or found.get("notes"))
        if name:
            remember(ledger, name, verdict, why)
        save_ledger(queue, ledger)
    return len(ledger) - before


def seen(queue, names, discovery=None):
    """One line per name: what an earlier check found, or that nobody checked it."""
    exact, also = {}, {}  # by the whole name, and by each side of ` | `

    def know(name, found):
        exact[key(name)] = found
        for k in aliases(name):
            also[k] = found

    if discovery:
        rows = discovery_log.load(Path(discovery) / "companies.tsv", discovery_log.COMPANY_COLS, "company_id")
        for row in rows.values():
            if row["stage"] not in UNCHECKED:
                know(row["name"], f"{row['stage']} (discovery log)" + (f": {row['note']}" if row["note"] else ""))
    for row in read_ledger(Path(queue))[0].values():
        if row["verdict"]:
            know(row["name"], f"{row['checked_on']} {row['verdict']}".strip() + (f": {row['why']}" if row["why"] else ""))
        elif key(row["name"]) not in exact:
            know(row["name"], f"queued {row['queued_on']}, no verdict kept".replace(" ,", ","))
    out = []
    for name in names:
        found = exact.get(key(name)) or next((also[k] for k in sorted(aliases(name)) if k in also), None)
        out.append(f"{one_line(name)}: {one_line(found, MAX_WHY * 2) if found else 'not checked yet'}")
    return out


def run(cards, queue, sources, discovery=None, exclude=(), dry_run=False):
    queue = Path(queue)
    page = Page(Path(sources).read_text(encoding="utf-8"))
    excluded = [w for w in (words(x) for x in exclude) if w]
    log_names, log_hosts = checked_in_log(discovery)
    if not dry_run:
        queue.mkdir(parents=True, exist_ok=True)
    with contextlib.nullcontext() if dry_run else locked(queue):
        ledger, rebuilt = read_ledger(queue)
        waiting = set()
        remembered = len(ledger)
        for name in queued_names(queue):
            waiting |= aliases(name)
            # What is in the queue now is remembered, whoever put it there: it leaves the folder once checked.
            remember(ledger, name)
        done = {k for k, row in ledger.items() if decided(row["verdict"], row["checked_on"])} | log_names
        counts = dict.fromkeys(("on the sources page", "already queued", "checked before", "excluded",
                                "without a company", "job boards", "duplicates"), 0)
        leads, seen = [], {}
        for card in read_cards(cards):
            raw = card_company(card)
            name = without_notes(raw).split(" | ")[0].strip()
            keys = aliases(raw)
            label = " ".join(words(name))
            if (not keys or not key(name) or len(name) > MAX_NAME or UNKNOWN.fullmatch(label)
                    or re.search(r"https?://|www\.", name, re.I)):
                counts["without a company"] += 1
                continue
            found = [b for b in (board(card.get("link")),
                                 board((card.get("origin") or {}).get("url")
                                       if isinstance(card.get("origin"), dict) else None)) if b]
            website = http_url(card.get("website") or card.get("company_website"))
            host = site_host(website) if website else ""
            if any(x == w[i:i + len(x)] for x in excluded for w in (words(raw), words(name))
                     for i in range(len(w))):
                reason = "excluded"
            elif keys & seen.keys():
                reason = "duplicates"
                first = seen[next(iter(keys & seen.keys()))]
                if first is not None:  # a later card of the same company may carry what the first lacked
                    more = lead_of(card, first["name"])
                    first.update({f: more[f] for f in ("website", "careers_url", "linkedin")
                                  if more[f] and not first[f]})
            elif keys & page.names or host in page.hosts or any(
                    b[:2] in page.boards and same_tenant(b[1], name) for b in found):
                reason = "on the sources page"
            elif is_board(key(name), card):
                reason = "job boards"
            elif keys & waiting:
                reason = "already queued"
            elif keys & done or host in log_hosts:
                reason = "checked before"
            else:
                reason = None
            lead = None
            if reason:
                counts[reason] += 1
            else:
                lead = lead_of(card, name)
                leads.append(lead)
            for k in keys:
                seen.setdefault(k, lead)
        if not dry_run:
            for lead in leads:
                write_new(queue, slug(lead["name"]), lead)
                remember(ledger, lead["name"])
            if len(ledger) != remembered or rebuilt:
                save_ledger(queue, ledger)
    return leads, counts


def summary(leads, counts, dry_run=False):
    skipped = ", ".join(f"{n} {what}" for what, n in counts.items() if n)
    line = f"company leads: {len(leads)} {'to queue (dry run)' if dry_run else 'queued'}"
    if skipped:
        line += f" (skipped: {skipped})"
    if leads:
        line += ": " + "; ".join(lead["name"] for lead in leads)
    return line


def main_checked(argv):
    ap = argparse.ArgumentParser(prog="company_leads.py checked")
    ap.add_argument("files", nargs="*", help="lead files of the queue")
    ap.add_argument("--queue", required=True, help="the profile's Source queue folder")
    ap.add_argument("--name", help="a company checked outside the queue")
    ap.add_argument("--verdict", default="", help="what the check found (with --name)")
    ap.add_argument("--why", default="", help="the reason, in one line (with --name)")
    a = ap.parse_args(argv)
    if a.queue.strip().lower() in ("", "none"):
        ap.error("--queue: the profile has no Source queue")
    if bool(a.name) != bool(a.verdict) or not (a.files or a.name):
        ap.error("give lead files, or --name with --verdict")
    added = checked(a.queue, a.files, a.name, a.verdict, a.why)
    print(f"company leads: {added} added to {LEDGER}, {len(a.files)} lead file(s) read")
    return 0


def main_seen(argv):
    ap = argparse.ArgumentParser(prog="company_leads.py seen")
    ap.add_argument("names", nargs="+", help="company names")
    ap.add_argument("--queue", required=True, help="the profile's Source queue folder")
    ap.add_argument("--discovery", help="the Discovery log folder")
    a = ap.parse_args(argv)
    if a.queue.strip().lower() in ("", "none"):
        ap.error("--queue: the profile has no Source queue")
    print("\n".join(seen(a.queue, a.names, a.discovery)))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["checked"]:
        return main_checked(argv[1:])
    if argv[:1] == ["seen"]:
        return main_seen(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cards", nargs="+", help="a run's cards folder")
    ap.add_argument("--queue", required=True, help="the profile's Source queue folder")
    ap.add_argument("--sources", required=True, help="the sources page")
    ap.add_argument("--discovery", help="the Discovery log folder")
    ap.add_argument("--exclude", action="append", default=[], help="excluded companies, comma separated")
    ap.add_argument("--dry-run", action="store_true", help="write nothing, say what would be queued")
    a = ap.parse_args(argv)
    if a.queue.strip().lower() in ("", "none"):
        ap.error("--queue: the profile has no Source queue")
    for folder in a.cards:
        if not os.path.isdir(folder):
            ap.error(f"no cards folder: {folder}")
    if not os.path.isfile(a.sources):
        ap.error(f"no sources page: {a.sources}")
    exclude = [x for value in a.exclude for x in value.split(",")
               if set(words(x)) - SUFFIXES]  # `Zorvanta, Inc.` splits: a legal suffix alone excludes nobody
    leads, counts = run(a.cards, a.queue, a.sources, a.discovery, exclude, a.dry_run)
    print(summary(leads, counts, a.dry_run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
