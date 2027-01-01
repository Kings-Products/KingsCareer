#!/usr/bin/env python3
"""Looks for a company's openings by script, before any agent reads its site. Standard library and curl only.

  board_probe.py <leads.json> <out.jsonl>      leads: [{"name": ..., "website": <site or null>}]

Two cheap looks per lead: public hiring systems asked for a board under the company's name or domain, and the
company's home page and up to 5 careers pages read for links to hiring systems. One line per lead is added as it
ends; a name already in the output is not probed again.

  boards        [{"system", "slug", "url", "jobs", "name", "by", "confirmed"}]
                  slug       null when the link is on a hiring system whose address names no board
                  jobs       openings counted now; null when the board was not counted
                  name       the board's own name, null when it gives none
                  by         "site" (the company's site links to it) or "name" (a board answers to its name)
                  confirmed  true: linked from the company's site, or the board's own name or website is the
                             company's. false: only the address matches, a clue and never a proof
  careers_pages the careers pages of the site that answered
  site_status   the home page's HTTP status, 0 when it was not reached, null when no website of its own was given
  not_tried     systems given up by the time the lead ended (they kept answering 429): maybe not asked for it

A 403, 429 or 503 ends that try; nothing is retried and nothing gets around a challenge.
"""
import argparse
import collections
import concurrent.futures
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "job-sweep", "scripts"))
sys.path.insert(0, HERE)
import ats_list  # noqa: E402
import company_leads  # noqa: E402
import origin  # noqa: E402

LEAD_WORKERS = 8
PER_SYSTEM = 2  # requests at a time on one hiring system
REFUSAL_WAIT = 20
MAX_REFUSALS = 4  # 429 answers after which a system is left alone for the run
MAX_PAGE = 1_500_000
MAX_CAREERS = 5
REFUSED = (403, 429, 503)


def get(url, headers=None):
    """(status, final url, body); status 0 when the site was not reached. curl verifies the certificate."""
    extra = [x for k, v in (headers or {}).items() for x in ("-H", "%s: %s" % (k, v))]
    out = subprocess.run(["curl", "-s", "-L", "--compressed", "-m", "20", "--max-redirs", "5", "-A", ats_list.UA,
                          "--proto", "=http,https", "-w", "\n%{http_code} %{url_effective}", *extra, "--url", url], capture_output=True)
    body, _, tail = out.stdout.decode("utf-8", "replace").rpartition("\n")
    status, _, final = tail.partition(" ")
    return (int(status) if out.returncode == 0 and status.isdigit() else 0), final or url, body[:MAX_PAGE]


# ---- hiring systems: where each one lists a board, and how its answer is counted -------------------------------

def listed(key=None, name=lambda d: None):
    """A reader of a JSON answer whose list is the body, or under `key`."""
    def read(text):
        d = json.loads(text)
        return len(d[key] if key else d), name(d)
    return read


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
    "inhire": ("https://api.inhire.app/job-posts/public/pages", "https://%s.inhire.app/vagas", listed("jobsPage")),
    "quickin": ("https://api.quickin.io/public/careersites/%s/jobs", "https://jobs.quickin.io/%s/jobs", listed("docs")),
    "solides": ("https://apigw.solides.com.br/jobs/v3/companies/%s/vacancies?take=25&page=1",
                "https://%s.vagas.solides.com.br", listed("data")),
    "manatal": ("https://www.careers-page.com/api/v1.0/c/%s/jobs/", "https://www.careers-page.com/%s",
                lambda t: (json.loads(t)["count"], None)),
    "pandape": ("https://%s.pandape.infojobs.com.br/", "https://%s.pandape.infojobs.com.br",
                marked(r"/[Dd]etail/(\d+)")),
    "factorial": ("https://%s.factorialhr.com/", "https://%s.factorialhr.com", marked(r"/job_posting/[\w-]+")),
    "getonbrd": ("https://www.getonbrd.com/api/v0/companies/%s/jobs", "https://www.getonbrd.com/companies/%s", listed("data")),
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
    (r"([\w-]+)\.factorialhr\.com", "factorial"),
    (r"getonbrd\.com/(?:companies|empresas)/([\w-]+)", "getonbrd"),
    (r"([\w-]+)\.zohorecruit\.com", "zoho"),
    (r"([\w-]+)\.zohorecruit\.eu", "zoho-eu"),
    (r"([\w-]+)\.zohorecruit\.in", "zoho-in"),
]
# Hiring hosts origin.HIRING does not name.
MORE_HIRING = re.compile(r"(^|\.)(pandape\.(infojobs\.)?com(\.br)?|factorialhr\.(com|es|fr|de|it|pt|com\.br)|getonbrd\.com|"
                         r"recrutei\.com\.br|traffit\.com|workable\.com|burh\.com\.br|erecruiter\.pl|abler\.com\.br)$")
# Hosts of origin.HIRING that a site links to for any document.
NOT_HIRING = re.compile(r"(^|\.)(docs\.google\.com|forms\.gle)$")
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
               "portal", "page", "site", "opportunities", "oportunidades", "de", "da", "do"}


def site_url(website):
    """The company's own site as an address, None for none or for a page on a host many companies share."""
    text = company_leads.one_line(website, company_leads.MAX_URL)
    url = company_leads.http_url(text if "//" in text else "https://" + text) if text else None
    host = origin.host(url)
    if "." not in host or origin.BOARDS.search(host) or origin.SOCIAL.search(host) \
            or any(host == s or host.endswith("." + s) for s in company_leads.SHARED_HOSTS):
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
    patterns = [(p, ats.lower().replace("ó", "o").replace(" ", "-")) for p, ats, _ in ats_list.BOARDS
                if ats != "Eightfold"]
    for pattern, system in patterns + LINKS:
        m = re.search(pattern, url, re.I)
        if not m:
            continue
        slug = "/".join(g for g in m.groups() if g)
        if system == "teamtailor":
            slug = slug.split(".")[0]
        if system == "lever" and ".eu.lever.co" in url:
            system = "lever-eu"
        if slug.lower() in NOT_A_BOARD:
            return None
        page = SYSTEMS[system][1] % slug if system in SYSTEMS else "https://" + m.group(0).split("://")[-1]
        return system, slug, page
    # A hiring system whose address names no board this script knows: kept as the link itself.
    vendor = hiring.group(0).lstrip(".")
    if urlsplit(url).path in ("", "/") and (host == vendor or host.split(".")[0] in NOT_A_BOARD):
        return None  # the vendor's own home page, as in "powered by"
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


class Probe:
    """One run: the requests, and the systems that refused too often."""

    def __init__(self, get=get):
        self.get = get
        self.limits = {s: threading.Semaphore(PER_SYSTEM) for s in SYSTEMS}
        self.refusals = collections.Counter()
        self.lock = threading.Lock()

    def given_up(self):
        return sorted(s for s, n in self.refusals.items() if n >= MAX_REFUSALS)

    def ask(self, system, address, headers=None):
        """The body of a 200 answer, else None. A 429 waits, holding the system's turn."""
        with self.limits[system]:
            if self.refusals[system] >= MAX_REFUSALS:
                return None
            status, _, text = self.get(address, headers)
            if status == 429:
                with self.lock:
                    self.refusals[system] += 1
                time.sleep(REFUSAL_WAIT)
        return text if status == 200 else None

    def board(self, system, slug):
        """(openings, board's own name, answer) of one board, None when it is not there."""
        address, _, read = SYSTEMS[system]
        text = self.ask(system, address % slug if "%s" in address else address,
                        {"X-Tenant": slug} if system == "inhire" else None)
        if text is None:
            return None
        try:
            found = read(text)
            count = None if found is None else int(found[0])
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        return None if count is None else (count, found[1] if isinstance(found[1], str) else None, text)

    def entry(self, lead, system, slug, url, by, found):
        count, name, text = found or (None, None, "")
        if count and name is None and system in NAMES:
            answer = self.ask(system, NAMES[system] % slug)
            try:
                name = json.loads(answer or "{}").get("name")
            except (ValueError, AttributeError):
                name = None
        confirmed = by == "site" or same_name(lead["name"], name) or names_domain(own_domain(lead.get("website")), text)
        return {"system": system, "slug": slug, "url": url, "jobs": count,
                "name": company_leads.one_line(name) or None, "by": by, "confirmed": confirmed}

    def by_name(self, lead):
        """Boards with openings under the company's name or domain."""
        def one(pair):
            system, slug = pair
            found = self.board(system, slug)
            if not found or not found[0]:  # some systems answer an empty list for any name
                return None
            return self.entry(lead, system, slug, SYSTEMS[system][1] % slug, "name", found)

        pairs = [(system, slug) for system in SYSTEMS for slug in slugs(lead["name"], lead.get("website"))]
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            return [b for b in pool.map(one, pairs) if b]

    def read_site(self, website):
        """(status of the home page, careers pages that answered, boards linked) of the company's own site."""
        url = site_url(website)
        if not url:
            return None, [], []
        status, landed, markup = self.get(url, None)
        if status in (0, 404) and not urlsplit(url).netloc.startswith("www."):
            again = self.get(url.replace("//", "//www.", 1), None)
            if again[0] == 200:
                status, landed, markup = again
        if status != 200:
            return status, [], []
        links = page_links(landed, markup)
        found = hiring_links(markup)
        wanted = [u for u, text in links if CAREERS.search(urlsplit(u).path) or CAREERS.search(text)]
        wanted = [u for u in dict.fromkeys(wanted) if site_url(u) and not board_of(u) and u != landed]
        wanted = wanted or [urljoin(landed, "/" + path) for path in GUESSES]
        pages = []
        for page in wanted[:MAX_CAREERS]:
            code, final, body = self.get(page, None)
            if code in REFUSED:
                break
            if code != 200:
                continue
            if board_of(final):  # the careers address forwards to the board
                found.append(board_of(final))
            elif final.rstrip("/") != landed.rstrip("/"):
                pages.append(final)
                found += hiring_links(body)
        return status, list(dict.fromkeys(pages)), found

    def lead(self, lead):
        """The output line of one lead."""
        status, pages, linked = self.read_site(lead.get("website"))
        boards = {}
        for system, slug, url in linked:
            key = (system, (slug or url).lower())
            if key not in boards:
                found = self.board(system, slug) if slug and system in SYSTEMS else None
                boards[key] = self.entry(lead, system, slug, url, "site", found)
        for b in self.by_name(lead):
            boards.setdefault((b["system"], b["slug"].lower()), b)
        return {"name": lead["name"], "website": lead.get("website"),
                "boards": sorted(boards.values(), key=lambda b: (not b["confirmed"], b["system"], b["slug"] or "")),
                "careers_pages": pages, "site_status": status, "not_tried": self.given_up()}


def read_leads(path):
    leads = {}
    for lead in json.loads(Path(path).read_text(encoding="utf-8")):
        name = company_leads.one_line(lead.get("name"), company_leads.MAX_NAME) if isinstance(lead, dict) else ""
        if name:
            leads.setdefault(name, {"name": name, "website": lead.get("website")})
    return leads


def done_names(path):
    names = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                names.add(json.loads(line)["name"])
            except (ValueError, KeyError, TypeError):  # a line cut by a stop: that lead is probed again
                continue
    return names


def run(leads_path, out_path, get=get):
    """Probes the leads not in the output yet and returns the summary line."""
    out = Path(out_path)
    leads, done = read_leads(leads_path), done_names(out)
    todo = [lead for name, lead in leads.items() if name not in done]
    probe, found, confirmed = Probe(get), 0, 0
    cut = out.exists() and out.stat().st_size and not out.read_bytes().endswith(b"\n")
    with out.open("a", encoding="utf-8") as f, concurrent.futures.ThreadPoolExecutor(LEAD_WORKERS) as pool:
        if cut:
            f.write("\n")
        for job in concurrent.futures.as_completed([pool.submit(probe.lead, lead) for lead in todo]):
            line = job.result()
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
            f.flush()
            found += bool(line["boards"])
            confirmed += any(b["confirmed"] for b in line["boards"])
    summary = "%d leads probed (%d already done): %d with a board, %d of them confirmed" % (
        len(todo), len(leads) - len(todo), found, confirmed)
    if probe.given_up():
        summary += ". Given up after repeated 429, not asked for every lead: %s" % ", ".join(probe.given_up())
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("leads")
    ap.add_argument("out")
    a = ap.parse_args(argv)
    print(run(a.leads, a.out))


if __name__ == "__main__":
    main()
