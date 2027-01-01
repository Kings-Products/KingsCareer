#!/usr/bin/env python3
"""Looks for a company's openings by script, before any agent reads its site. Standard library and curl only.

  board_probe.py <leads.json> <out.jsonl>      leads: [{"name": ..., "website": <site or null>}]

Two cheap looks per lead: public hiring systems asked for a board under the company's name or domain, and the
company's home page and up to 5 careers pages of its own domain read for links to hiring systems. One line per lead
is added as it ends; a lead (name and website) already in the output is not probed again. A lead where nothing
answered, or whose probe failed, is not written: the next run with the same output tries it again.

  boards        [{"system", "slug", "url", "jobs", "name", "by", "confirmed", "name_match"}]
                  slug        null when the link is on a hiring system whose address names no board
                  jobs        openings counted now; null when the total is not known
                  name        the board's own name, null when it gives none
                  by          "site" (the website is the board, or links to it) or "name" (a board answers to its name)
                  name_match  the board's own name is the company's; two companies can share one
                  confirmed   by "name": only when the board's answer links to the company's own domain. by "site":
                              the slug, name or links agree with the company, or it is the only board linked and the
                              link is on a careers page of the company's domain. Never with a null slug. false is a
                              clue, never a proof: it needs the identity check
  careers_pages the careers pages of the company's domain that answered
  site_status   the home page's HTTP status, 0 when it was not reached, null when no website of its own was given
  unanswered    systems that gave no usable answer (unreached, 403, 429, 5xx, too big, or given up): not looked at.
                The line is final: to ask them again, run the lead with a new output file

A 403, 429 or 503 ends that try; nothing is retried and nothing gets around a challenge. Only public addresses are
asked, and every redirect is checked again.
"""
import argparse
import collections
import concurrent.futures
import html
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urljoin, urlsplit, urlunsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "job-sweep", "scripts"))
sys.path.insert(0, HERE)
import ats_list  # noqa: E402
import company_leads  # noqa: E402
import origin  # noqa: E402

LEAD_WORKERS = 8
PER_SYSTEM = 2  # requests at a time on one hiring system
# Systems that refuse quick requests, asked one at a time with this many seconds between them.
PACE = {"workable": 5}
REFUSAL_WAIT = 20
MAX_REFUSALS = 4  # 429 answers after which a system is left alone for the run
MAX_PAGE = 1_500_000  # a company's page: what is past it is not read
MAX_BOARD = 30_000_000  # a board's whole list: past it the board is not counted
MAX_HOPS = 6
MAX_SILENT = 10  # leads in a row with no answer after which the network is taken as down
TOO_BIG = -1
MAX_CAREERS = 5
REFUSED = (403, 429, 503)


def public_addresses(host, port):
    """The addresses of a host name when all are on the public internet; [] otherwise, and for an IP written out."""
    if ":" in host or re.fullmatch(r"0x[0-9a-f]*|\d+", host.rstrip(".").split(".")[-1]):
        return []
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    out = []
    for *_, address in found:
        ip = ipaddress.ip_address(address[0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            return []
        out.append("[%s]" % ip if ip.version == 6 else str(ip))
    return list(dict.fromkeys(out))


def target(url):
    """(the address to ask, curl's --resolve value that holds it to the checked IPs), None for one not to be asked."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").encode("idna").decode("ascii")
        port = parts.port
    except (ValueError, UnicodeError):
        return None
    if parts.scheme not in ("http", "https") or "@" in parts.netloc or not re.fullmatch(r"[a-z0-9_.-]+", host):
        return None
    number = port or (443 if parts.scheme == "https" else 80)
    addresses = public_addresses(host, number)
    if not addresses:
        return None
    netloc = "%s:%d" % (host, port) if port else host
    return (urlunsplit((parts.scheme, netloc, parts.path, parts.query, "")),
            "%s:%d:%s" % (host, number, ",".join(addresses)))


def escaped(location):
    """A Location header (read as latin-1) as an address: servers send spaces and raw UTF-8 in it."""
    try:
        location = location.encode("latin-1").decode("utf-8")
    except UnicodeError:
        pass
    return quote(location, safe="%/:?#[]@!$&'()*+,;=")


def curl(url, pin, headers, cap, seconds):
    """One request, no redirect followed: (status, Location, body, whether the body was cut at `cap`). The reading
    stops at the cap, also when a small download unpacks into a huge one. curl verifies the certificate."""
    extra = [x for k, v in (headers or {}).items() for x in ("-H", "%s: %s" % (k, v))]
    # -q: no curlrc; -g: `[1-9]` and `{a,b}` in an address are not a list of requests.
    command = ["curl", "-q", "-s", "-i", "-g", "--compressed", "-m", str(seconds), "--noproxy", "*", "--resolve", pin,
               "--proto", "=http,https", "-A", ats_list.UA, *extra, "--url", url]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    timer = threading.Timer(seconds + 5, process.kill)
    timer.start()
    data, cut = bytearray(), False
    try:
        while not cut:
            chunk = process.stdout.read(65536)
            if not chunk:
                break
            data += chunk
            cut = len(data) > cap + 65536  # room for the headers
    finally:
        timer.cancel()
        if cut or sys.exc_info()[0]:
            process.kill()
        process.stdout.close()
        process.wait()
    if not cut and process.returncode != 0:
        return 0, None, "", False
    status, location, data = 0, None, bytes(data)
    while data.startswith(b"HTTP/") and status < 200:
        head, _, data = data.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        status = int(lines[0].split()[1])
        location = next((x.split(":", 1)[1].strip() for x in lines[1:] if x.lower().startswith("location:")), None)
        location = location and escaped(location)
    return status, location, data[:cap].decode("utf-8", "replace"), cut or len(data) > cap


def off_limits(host, first_host):
    """A redirect not to be followed: LinkedIn, a social network, or a job board the request did not start on."""
    linkedin = host == "lnkd.in" or host == "linkedin.com" or host.endswith(".linkedin.com")
    return linkedin or bool(origin.SOCIAL.search(host)) or (host != first_host and bool(origin.BOARDS.search(host)))


def get(url, headers=None, cap=MAX_PAGE):
    """(status, final url, body). Status 0 when nothing was reached or the address is not a public one; TOO_BIG when
    a board's list is past its cap; a redirect that is not followed keeps its status, with its target as the url."""
    whole, first_host = cap > MAX_PAGE, origin.host(url)
    for _ in range(MAX_HOPS):
        aim = target(url)
        if not aim:
            return 0, url, ""
        status, location, body, cut = curl(*aim, headers, cap, 40 if whole else 20)
        if cut and whole:
            return TOO_BIG, url, ""
        if not (300 <= status < 400 and location):
            return status, url, body
        try:
            url = urljoin(url, location)
        except ValueError:
            return status, url, ""
        if off_limits(origin.host(url), first_host):
            return status, url, ""
    return 0, url, ""


# ---- hiring systems: where each one lists a board, and how its answer is counted -------------------------------

def listed(key=None, name=lambda d: None, total=lambda d, rows: len(rows)):
    """A reader of a JSON answer whose list is the body, or under `key`. `total` is None when the answer holds one page
    of the list and does not say how long it is."""
    def read(text):
        d = json.loads(text)
        rows = d[key] if key else d
        if not isinstance(rows, list):
            return None
        return (total(d, rows) if rows else 0), name(d)
    return read


def counted(field, pages=lambda d: None):
    """The total of a paged list: the field that holds it, else the page when it is the only one."""
    def total(d, rows):
        if isinstance(d.get(field), int):
            return d[field]
        return len(rows) if pages(d) in (0, 1) else None
    return total


def first(rows, *path):
    """A value of the first row of a list, None when it is not there."""
    value = rows[0] if isinstance(rows, list) and rows else None
    for step in path:
        value = value.get(step) if isinstance(value, dict) else None
    return value


def page_title(text):
    m = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    return html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1))).strip() if m else None


def marked(pattern, mark=None):
    """A reader of a page or a feed: the distinct matches, only where the page carries the system's own mark."""
    def read(text):
        if mark and mark not in text:
            return None
        return len(set(re.findall(pattern, text))), page_title(text)
    return read


def gupy(text):
    data = json.loads(re.search(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', text, re.S).group(1))["props"]["pageProps"]
    return len(data["jobs"]), (data.get("careerPage") or {}).get("name") or page_title(text)


def items(text):
    return (text.count("<item>"), page_title(text)) if "<rss" in text else None


def zoho(text):
    n = text.count("Posting_Title")
    return (n, page_title(text)) if n else None


KNOWN = {urlsplit(address).hostname: address for address, _ in origin.SYSTEMS}
# system: (address asked, the board's public page, reader of the answer → (openings, board's own name) or None).
# The order is the order asked: Workable last, it refuses unknown names soonest.
SYSTEMS = {
    "greenhouse": (KNOWN["boards-api.greenhouse.io"], "https://job-boards.greenhouse.io/%s", listed("jobs")),
    "lever": (KNOWN["api.lever.co"], "https://jobs.lever.co/%s", listed()),
    "lever-eu": ("https://api.eu.lever.co/v0/postings/%s?mode=json", "https://jobs.eu.lever.co/%s", listed()),
    "ashby": (KNOWN["api.ashbyhq.com"], "https://jobs.ashbyhq.com/%s", listed("jobs")),
    "smartrecruiters": ("https://api.smartrecruiters.com/v1/companies/%s/postings?limit=1",
                        "https://jobs.smartrecruiters.com/%s",
                        lambda t: (json.loads(t)["totalFound"], first(json.loads(t).get("content"), "company", "name"))),
    "recruitee": ("https://%s.recruitee.com/api/offers/", "https://%s.recruitee.com",
                  listed("offers", lambda d: first(d["offers"], "company_name"))),
    "breezy": ("https://%s.breezy.hr/json", "https://%s.breezy.hr", listed(name=lambda d: first(d, "company", "name"))),
    "teamtailor": ("https://%s.teamtailor.com/jobs.rss", "https://%s.teamtailor.com", items),
    "personio": ("https://%s.jobs.personio.de/xml", "https://%s.jobs.personio.de",
                 marked(r"<position>\s*<id>(\d+)", "<workzag-jobs")),
    "bamboohr": ("https://%s.bamboohr.com/careers/list", "https://%s.bamboohr.com/careers", listed("result")),
    "rippling": ("https://api.rippling.com/platform/api/ats/v1/board/%s/jobs", "https://ats.rippling.com/%s", listed()),
    "pinpoint": ("https://%s.pinpointhq.com/postings.json", "https://%s.pinpointhq.com", listed("data")),
    "gupy": ("https://%s.gupy.io/", "https://%s.gupy.io", gupy),
    "inhire": ("https://api.inhire.app/job-posts/public/pages", "https://%s.inhire.app/vagas", listed("jobsPage", lambda d: d.get("tenantName"))),
    "quickin": ("https://api.quickin.io/public/careersites/%s/jobs", "https://jobs.quickin.io/%s/jobs",
                listed("docs", total=counted("total", lambda d: d.get("pages")))),
    "solides": ("https://apigw.solides.com.br/jobs/v3/companies/%s/vacancies?take=25&page=1",
                "https://%s.vagas.solides.com.br",
                listed("data", total=counted("count", lambda d: d.get("totalPages")))),
    "manatal": ("https://www.careers-page.com/api/v1.0/c/%s/jobs/", "https://www.careers-page.com/%s",
                lambda t: (json.loads(t)["count"], None)),
    "pandape": ("https://%s.pandape.infojobs.com.br/", "https://%s.pandape.infojobs.com.br",
                marked(r"/[Dd]etail/(\d+)")),
    "factorial": ("https://%s.factorialhr.com/", "https://%s.factorialhr.com", marked(r"/job_posting/[\w-]+")),
    "getonbrd": ("https://www.getonbrd.com/api/v0/companies/%s/jobs", "https://www.getonbrd.com/companies/%s",
                 listed("data", total=counted("total", lambda d: (d.get("meta") or {}).get("total_pages")))),
    "zoho": ("https://%s.zohorecruit.com/jobs/Careers", "https://%s.zohorecruit.com/jobs/Careers", zoho),
    "zoho-eu": ("https://%s.zohorecruit.eu/jobs/Careers", "https://%s.zohorecruit.eu/jobs/Careers", zoho),
    "zoho-in": ("https://%s.zohorecruit.in/jobs/Careers", "https://%s.zohorecruit.in/jobs/Careers", zoho),
    "workable": (KNOWN["apply.workable.com"], "https://apply.workable.com/%s", listed("jobs", lambda d: d.get("name"))),
}
# A second request for a system whose list does not name the board.
NAMES = {"greenhouse": "https://boards-api.greenhouse.io/v1/boards/%s"}
# Links of systems the shared reader (ats_list.BOARDS) does not read.
LINKS = [
    (r"([\w-]+)\.jobs\.personio\.(?:de|com)", "personio"),
    (r"([\w-]+)\.pinpointhq\.com", "pinpoint"),
    (r"([\w-]+)\.pandape\.(?:infojobs\.)?com", "pandape"),
    (r"([\w-]+)\.factorialhr\.(?:com\.br|com|es|fr|de|it|pt)", "factorial"),
    (r"getonbrd\.com/(?:companies|empresas)/([\w-]+)", "getonbrd"),
    (r"([\w-]+)\.zohorecruit\.com", "zoho"),
    (r"([\w-]+)\.zohorecruit\.eu", "zoho-eu"),
    (r"([\w-]+)\.zohorecruit\.in", "zoho-in"),
]
# Systems with one host per country: a linked board is counted on the host of its link.
REGIONAL = {"factorial": "/", "pandape": "/", "personio": "/xml"}
# Hiring hosts origin.HIRING does not name.
MORE_HIRING = re.compile(r"(^|\.)(pandape\.(infojobs\.)?com(\.br)?|factorialhr\.(com|es|fr|de|it|pt|com\.br)|getonbrd\.com|"
                         r"recrutei\.com\.br|traffit\.com|workable\.com|burh\.com\.br|erecruiter\.pl|abler\.com\.br)$")
# Hosts of origin.HIRING that a site links to for any document.
NOT_HIRING = re.compile(r"(^|\.)(docs\.google\.com|forms\.gle)$")
# On the vendor's own host only these paths are a board; anything else there is the vendor's marketing or help.
VENDOR_LABELS = {"help", "support", "blog", "resources", "developers", "docs", "info", "status"}
OWN_LISTING = re.compile(r"//(www\.)?(careers-page\.com/(?!(?:pricing|about|contact|blog|login|privacy|terms|features)\b)[\w-]+|"
                         r"getonbrd\.com/(companies|empresas)/[\w-]+|comeet\.com/jobs/[\w-]+/[\w.]+|"
                         r"workforcenow\.adp\.com/mascsr/|herp\.careers/v1/[\w-]+|portaldetalentos\.senior\.com\.br/[\w-]+|"
                         r"jobs\.nhs\.uk/candidate/)", re.I)
# A first label or path that is the vendor's own, never a company's board.
NOT_A_BOARD = {"www", "jobs", "careers", "apply", "api", "app", "embed", "assets", "assets-cdn", "cdn", "static", "images",
               "portal", "help", "blog", "support", "resources", "j"}
ASSET = re.compile(r"\.(png|jpe?g|svg|gif|webp|css|js|ico|woff2?|pdf)$", re.I)

# ---- which names a company answers to ---------------------------------------------------------------------------

# One of these alone is too common a name for a board's name to prove anything.
WEAK = company_leads.GENERIC | origin.GENERIC | {"solutions", "services", "consulting", "software", "digital", "data",
                                                 "cloud", "systems", "people", "studio", "works", "team", "one"}
# Words a board adds around the company's name in its title.
BOILERPLATE = {"careers", "career", "jobs", "job", "vagas", "carreiras", "empleos", "openings", "opening", "positions",
               "open", "current", "at", "na", "en", "join", "us", "our", "team", "the", "trabalhe", "conosco", "board",
               "portal", "page", "site", "opportunities", "oportunidades", "de", "da", "do",
               # a hiring system's own name, which its pages put in the title
               "pandape", "infojobs", "zoho", "recruit", "teamtailor", "greenhouse", "lever", "gupy", "factorial",
               "personio", "quickin", "manatal", "solides"}


def address(website):
    """The website as an http(s) address, None when it is not one."""
    text = company_leads.one_line(website, company_leads.MAX_URL)
    return company_leads.http_url(text if "//" in text else "https://" + text) if text else None


def site_url(website):
    """The company's own site as an address; None for none, for a board and for a host many companies share."""
    url = address(website)
    host = origin.host(url)
    if "." not in host or origin.BOARDS.search(host) or origin.SOCIAL.search(host) \
            or any(host == s or host.endswith("." + s) for s in company_leads.SHARED_HOSTS):
        return None
    hiring = origin.HIRING.search(host) or MORE_HIRING.search(host)
    # A vendor's own home is its company's site; any other address on a hiring system is a board.
    if hiring and (host != hiring.group(0).lstrip(".") or urlsplit(url).path not in ("", "/")):
        return None
    return url


def own_domain(website):
    return re.sub(r"^(www|careers|jobs|vagas)\.(?=.+\.)", "", origin.host(site_url(website)))


def slugs(name, website):
    """The addresses a company's board may have: from its name, then from its domain."""
    out = origin.slugs(" ".join(company_leads.words(name, suffixes=False)))
    out += origin.slugs(" ".join(company_leads.words(name)))
    out.append(own_domain(website).split(".")[0])
    return [s for s in dict.fromkeys(out) if 3 <= len(s) <= 45 and re.fullmatch(r"[a-z0-9-]+", s)]


def same_name(company, board_name):
    """The board's own name is the company's, whole: legal forms and words such as "Careers" apart."""
    if not board_name:
        return False
    mine = company_leads.words(company)
    if not mine or (len(mine) == 1 and mine[0] in WEAK):
        return False
    theirs = company_leads.words(board_name)
    forms = company_leads.SUFFIXES
    for extra in ((), BOILERPLATE):
        kept = [w for w in theirs if w not in extra or w in mine]
        while len(kept) > 1 and kept[-1] in forms:
            kept.pop()
        if "".join(kept) == "".join(mine):
            return True
    return False


def names_domain(domain, text):
    """The board's answer links to the company's own domain."""
    if not domain:
        return False
    hosts = re.findall(r"https?://([\w.-]+)", text.replace("\\/", "/"))
    return any(h.lower() == domain or h.lower().endswith("." + domain) for h in hosts)


# ---- the two looks ----------------------------------------------------------------------------------------------

def board_of(url):
    """(system, slug, board page) of a link on a hiring system; None when the link is not one."""
    host = origin.host(url)
    hiring = origin.HIRING.search(host) or MORE_HIRING.search(host)
    if not hiring or NOT_HIRING.search(host) or ASSET.search(urlsplit(url).path):
        return None
    if re.search(r"(^|\.)greenhouse\.io$", host) and "/embed/" in url:
        slug = (parse_qs(urlsplit(url).query).get("for") or [""])[0]
        return ("greenhouse", slug, SYSTEMS["greenhouse"][1] % slug) if re.fullmatch(r"[\w-]+", slug) else None
    vendor = hiring.group(0).lstrip(".")
    own = host in (vendor, "www." + vendor) or host.split(".")[0] in VENDOR_LABELS
    if own and not OWN_LISTING.search(url):
        return None
    patterns = [(p, ats.lower().replace("ó", "o").replace(" ", "-")) for p, ats, _ in ats_list.BOARDS
                if ats != "Eightfold"]
    for pattern, system in patterns + LINKS:
        m = re.search(pattern, url, re.I)
        if not m:
            continue
        slug = "/".join(g for g in m.groups() if g)
        if system == "teamtailor":
            slug = re.sub(r"\.teamtailor\.com$", "", slug, flags=re.I)  # a regional host keeps its region
        if system == "lever" and ".eu.lever.co" in url:
            system = "lever-eu"
        if slug.lower() in NOT_A_BOARD:
            return None
        if system in REGIONAL:
            page = "https://" + host
        elif system == "greenhouse" and ".eu.greenhouse.io" in host:
            page = "https://job-boards.eu.greenhouse.io/" + slug
        elif system in SYSTEMS:
            page = SYSTEMS[system][1] % slug
        else:
            page = "https://" + m.group(0).split("://")[-1]
        return system, slug, page
    # A hiring system whose address names no board this script knows: kept as the link itself.
    if urlsplit(url).path in ("", "/") and host.split(".")[0] in NOT_A_BOARD:
        return None
    return vendor, None, url


def page_links(base, markup):
    """(url, text) of every link of a page that leads somewhere else."""
    out = []
    for attributes, inside in re.findall(r"<a\b([^>]*)>(.*?)</a>", markup, re.S | re.I):
        m = re.search(r"href\s*=\s*[\"']([^\"'#]+)", attributes)
        if not m or m.group(1).startswith(("mailto:", "tel:", "javascript:")):
            continue
        try:
            url = urljoin(base, html.unescape(m.group(1)).strip())
        except ValueError:
            continue
        if url.startswith("http"):
            out.append((url, re.sub(r"<[^>]+>|\s+", " ", inside).strip()[:60]))
    return out


CAREERS = re.compile(r"career|carreira|jobs?\b|vaga|trabalhe|work-?with|join-?us|join-?our|empleo|trabaja|talent|hiring|"
                     r"stellen|karriere|emploi|recrut|oportunidad|opening|position|kariera|lavora", re.I)
GUESSES = ("careers", "jobs", "vagas", "trabalhe-conosco", "carreiras")


def hiring_links(markup):
    text = html.unescape(markup).replace("\\/", "/").replace("\\u002F", "/")
    return [b for b in (board_of(u.rstrip(".,;")) for u in re.findall(r"https?://[^\s\"'<>\\)]+", text)) if b]


def within(url, domains):
    host = origin.host(url)
    return any(host == d or host.endswith("." + d) for d in domains if d)


def is_careers(url):
    return bool(CAREERS.search(urlsplit(url).path)) or origin.host(url).split(".")[0] in ("careers", "jobs", "vagas")


class Probe:
    """One run: the requests, and the systems that refused too often."""

    def __init__(self, get=get):
        self.get = get
        self.limits = {s: threading.Semaphore(1 if s in PACE else PER_SYSTEM) for s in SYSTEMS}
        self.next_at = {}  # when a paced system may be asked again
        self.stop = threading.Event()
        self.refusals = collections.Counter()
        self.lock = threading.Lock()

    def given_up(self):
        return sorted(s for s, n in self.refusals.items() if n >= MAX_REFUSALS)

    def ask(self, system, url, log, headers=None):
        """The body of a 200 answer, else None; `log` keeps which systems answered and which did not. A 429 waits,
        holding the system's turn."""
        with self.limits[system]:
            if self.refusals[system] < MAX_REFUSALS:
                self.stop.wait(max(0, self.next_at.get(system, 0) - time.monotonic()))
            if self.stop.is_set() or self.refusals[system] >= MAX_REFUSALS:
                log["silent"].add(system)
                return None
            status, _, text = self.get(url, headers, MAX_BOARD)
            silent = status in (0, TOO_BIG, 403, 429) or status >= 500
            log["silent" if silent else "answered"].add(system)
            if status == 429:
                with self.lock:
                    self.refusals[system] += 1
                time.sleep(REFUSAL_WAIT)
            self.next_at[system] = time.monotonic() + PACE.get(system, 0)
        return text if status == 200 else None

    def board(self, system, slug, log, url=None):
        """(openings or None when unknown, board's own name, answer) of one board, None when it is not there."""
        template, page, read = SYSTEMS[system]
        asked = template % slug if "%s" in template else template
        if url and system in REGIONAL:
            asked = "https://%s%s" % (urlsplit(url).netloc, REGIONAL[system])
        text = self.ask(system, asked, log, {"X-Tenant": slug} if system == "inhire" else None)
        if text is None:
            return None
        try:
            found = read(text)
            if found is None:
                return None
            count = None if found[0] is None else int(found[0])
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        return count, found[1] if isinstance(found[1], str) else None, text

    def entry(self, lead, system, slug, url, by, found, log):
        count, name, text = found or (None, None, "")
        if found and count != 0 and name is None and system in NAMES:
            answer = self.ask(system, NAMES[system] % slug, log)
            try:
                name = json.loads(answer or "{}").get("name")
            except (ValueError, AttributeError):
                name = None
        linked = names_domain(own_domain(lead.get("website")), text)
        return {"system": system, "slug": slug, "url": url, "jobs": count, "name": company_leads.one_line(name) or None,
                "by": by, "confirmed": linked, "name_match": same_name(lead["name"], name)}

    def by_name(self, lead, log):
        """Boards with openings under the company's name or domain."""
        def one(pair):
            system, slug = pair
            found = self.board(system, slug, log)
            if not found or found[0] == 0:  # some systems answer an empty list for any name
                return None
            return self.entry(lead, system, slug, SYSTEMS[system][1] % slug, "name", found, log)

        pairs = [(system, slug) for system in SYSTEMS for slug in slugs(lead["name"], lead.get("website"))]
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            return [b for b in pool.map(one, pairs) if b]

    def read_site(self, website):
        """(status of the home page, careers pages that answered, [(board linked, whether a careers page of the
        company links or forwards to it)]) of the company's own site."""
        url = site_url(website)
        if not url:
            return None, [], []
        status, landed, markup = self.get(url, None)
        if status in (0, 404) and not urlsplit(url).netloc.startswith("www."):
            again = self.get(url.replace("//", "//www.", 1), None)
            if again[0] == 200:
                status, landed, markup = again
        if board_of(landed):  # the site forwards to the board
            return status, [], [(board_of(landed), True)]
        if status != 200:
            return status, [], []
        domains = {own_domain(url), own_domain(landed)}
        found = [(b, is_careers(landed)) for b in hiring_links(markup)]
        wanted = [u for u, text in page_links(landed, markup) if CAREERS.search(urlsplit(u).path) or CAREERS.search(text)]
        wanted = [u for u in dict.fromkeys(wanted) if within(u, domains) and not board_of(u) and u != landed]
        wanted = wanted or [urljoin(landed, "/" + path) for path in GUESSES]
        pages = []
        for page in wanted[:MAX_CAREERS]:
            code, final, body = self.get(page, None)
            if board_of(final):  # the careers address forwards to the board
                found.append((board_of(final), True))
                continue
            if code in REFUSED:
                break
            if code == 200 and within(final, domains) and final.rstrip("/") != landed.rstrip("/"):
                pages.append(final)
                found += [(b, True) for b in hiring_links(body)]
        return status, list(dict.fromkeys(pages)), found

    def lead(self, lead):
        """The output line of one lead, None when nothing answered."""
        log = {"answered": set(), "silent": set()}
        status, pages, linked = self.read_site(lead.get("website"))
        given = address(lead.get("website"))
        if given and board_of(given):  # the website is the board: the best clue there is
            linked.insert(0, (board_of(given), True))
        sites, careers = {}, set()
        for (system, slug, url), on_careers in linked:
            key = (system, (slug or url).lower())
            if on_careers:
                careers.add(key)
            if key not in sites:
                found = self.board(system, slug, log, url) if slug and system in SYSTEMS else None
                sites[key] = self.entry(lead, system, slug, url, "site", found, log)
        alone = sum(b["slug"] is not None for b in sites.values()) == 1
        mine = {s.replace("-", "") for s in slugs(lead["name"], lead.get("website"))}
        for key, b in sites.items():
            slug = (b["slug"] or "").lower()
            agrees = b["confirmed"] or b["name_match"] or bool({slug.replace("-", ""), slug.split(".")[0].replace("-", "")} & mine)
            b["confirmed"] = bool(slug) and (agrees or (alone and key in careers))
        for b in self.by_name(lead, log):
            sites.setdefault((b["system"], b["slug"].lower()), b)
        silent = log["silent"]
        # A board only read off the website's address, with nothing reached, is no result either.
        if not log["answered"] and (silent or status == 0) and not (status and sites):
            return None
        return {"name": lead["name"], "website": lead.get("website"),
                "boards": sorted(sites.values(), key=lambda b: (not b["confirmed"], b["system"], b["slug"] or "")),
                "careers_pages": pages, "site_status": status, "unanswered": sorted(silent)}


def lead_key(lead):
    return lead["name"], company_leads.one_line(lead.get("website"), company_leads.MAX_URL)


def read_leads(path):
    leads = {}
    for lead in json.loads(Path(path).read_text(encoding="utf-8")):
        name = company_leads.one_line(lead.get("name"), company_leads.MAX_NAME) if isinstance(lead, dict) else ""
        if name:
            lead = {"name": name, "website": lead.get("website")}
            leads.setdefault(lead_key(lead), lead)
    return leads


def done_leads(path):
    done = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                done.add(lead_key(json.loads(line)))
            except (ValueError, KeyError, TypeError):  # a line cut by a stop: that lead is probed again
                continue
    return done


def run(leads_path, out_path, get=get):
    """Probes the leads not in the output yet and returns the summary line."""
    out = Path(out_path)
    leads, done = read_leads(leads_path), done_leads(out)
    todo = [lead for key, lead in leads.items() if key not in done]
    probe, written, found, confirmed, silent, streak, failed = Probe(get), 0, 0, 0, 0, 0, []
    cut = out.exists() and out.stat().st_size and not out.read_bytes().endswith(b"\n")
    with out.open("a", encoding="utf-8") as f:
        if cut:
            f.write("\n")
        pool = concurrent.futures.ThreadPoolExecutor(LEAD_WORKERS)
        try:
            jobs = {pool.submit(probe.lead, lead): lead for lead in todo}
            for job in concurrent.futures.as_completed(jobs):
                try:
                    line = job.result()
                except Exception as e:  # one lead never ends the run
                    failed.append("%s (%s)" % (jobs[job]["name"], type(e).__name__))
                    line = None
                else:
                    silent += line is None
                if line is None:
                    streak += 1
                    if streak >= MAX_SILENT:
                        break
                    continue
                streak = 0
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
                f.flush()
                written += 1
                found += bool(line["boards"])
                confirmed += any(b["confirmed"] for b in line["boards"])
        finally:  # also on an interrupt: what has not started is dropped, and what runs asks no more systems
            probe.stop.set()
            pool.shutdown(cancel_futures=True)
    summary = "%d leads probed (%d already done): %d with a board, %d of them confirmed" % (
        written, len(leads) - len(todo), found, confirmed)
    if silent:
        summary += ". %d got no answer: not written, run again" % silent
    if failed:
        summary += ". Failed, not written: %s" % ", ".join(failed[:10])
    if streak >= MAX_SILENT:
        summary += (". Stopped after %d in a row with no result: is the network down? (a VPN or DNS tool that answers "
                    "with private addresses, such as 198.18.x.x, looks the same)" % streak)
    if probe.given_up():
        summary += ". Given up after repeated 429: %s" % ", ".join(probe.given_up())
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("leads")
    ap.add_argument("out")
    a = ap.parse_args(argv)
    print(run(a.leads, a.out))


if __name__ == "__main__":
    main()
