#!/usr/bin/env python3
"""Finds where a posting is really applied to: from an aggregator's page, follows its apply link to the employer's
own posting. No model, standard library only.

Usage: origin.py run <run dir> [--workers N]     every card of <run>/cards; writes `origin` (and `link`, `via`)
       origin.py run <run dir> --retry           again, only the cards left to the agent whose title now names the
                                                 employer ("Company → Role"), which the company's own board needs
       origin.py find <url> [--title "Company → Role"] [--aggregator]     one link, prints the result as JSON

A card gets `origin`: {"status", "url", "hops": [...], "why"}:

  found     the apply link led to the posting. `link` becomes that posting, and the links that led to it go to `via`
  direct    the card's own link already is the employer's posting (its hiring system or its own site)
  agent     a script can't tell (no apply link in the HTML, a refused request, a page that names another role):
            the `posting-briefer` agent opens it
  gone      the page answered 404 or 410
  paused    the link is on a site the profile paused (--paused HOST ...); nothing was requested

LinkedIn is asked no more once it refused any step of the run (scripts/linkedin-refused): its links are left to the
agent with no request.

`origin.named` says the title already named the employer when the card was looked at: `--retry` leaves it alone, and
never asks again for a page that refused the request (401, 403, 429, 503, 999).

A link already followed is not requested again: --cache FILE keeps link → origin between runs.
"""
import argparse
import concurrent.futures
import glob
import html
import http.client
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rejected  # noqa: E402
from link_keys import DEVELOPER, RUNGS, is_list, is_tracking, link_key, role_key  # noqa: E402

MAX_HOPS = 6
REFUSED = re.compile(r"HTTP (401|403|429|503|999) ")  # 999 is how LinkedIn refuses
WALL = ("authwall", "uas/login", "checkpoint/challenge")  # where LinkedIn sends a reader with no session
# What in the path of a hiring system's address names one posting: a number, a uuid or the platform's short code.
POSTING = re.compile(r"\d{4,}|[0-9a-f]{8}-[0-9a-f]{4}|/j/\w{8,}|/o/[\w-]+|/p/(?=[\w-]*\d)[\w-]{6,}|"
                     r"/apply/(?=[A-Za-z]*\d)[A-Za-z0-9]{6,}")
# JazzHR's code may have no digit: then its capitals are scattered, which a word such as "Categories" never has.
JAZZHR = re.compile(r"^/apply/(?=.[A-Za-z]*[A-Z])(?=[A-Z]*[a-z])[A-Za-z]{10}(?![^/])")
AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36"
# Hiring systems: a posting there is where the application happens.
HIRING = re.compile(
    r"(^|\.)(greenhouse\.io|lever\.co|ashbyhq\.com|smartrecruiters\.com|myworkdayjobs\.com|myworkdaysite\.com|(?<!^jobs\.)workable\.com|"
    r"bamboohr\.com|jobs\.nhs\.uk|vagas\.solides\.com\.br|breezy\.hr|icims\.com|gupy\.io|teamtailor\.com|recruitee\.com|personio\.(com|de)|jobvite\.com|"
    r"applytojob\.com|rippling\.com|kula\.ai|inhire\.app|oraclecloud\.com|successfactors\.(com|eu)|taleo\.net|"
    r"workforcenow\.adp\.com|careers-page\.com|zohorecruit\.(com|eu|in)|comeet\.com|homerun\.co|hibob\.com|keka\.com|"
    r"careerplug\.com|pinpointhq\.com|dover\.com|gem\.com|polymer\.co|freshteam\.com|csod\.com|eightfold\.ai|quickin\.io|"
    r"jobdiva\.com|njoyn\.com|avature\.net|paylocity\.com|trakstar\.com|catsone\.com|peopleforce\.io|clearcompany\.com|"
    r"recruitify\.ai|forms\.gle|docs\.google\.com|herp\.careers|portaldetalentos\.senior\.com\.br|simplify\.hr)$")
# Job boards that republish other people's postings: never the end of the way.
BOARDS = re.compile(
    r"(^|\.)(himalayas\.app|mobile\.career|rysein\.com|remoteyeah\.com|remotefirstjobs\.com|remoteok\.(com|io)|jobicy\.com|"
    r"weworkremotely\.com|builtin\.com|mytechjobs\.com\.br|torre\.ai|jobgether\.com|working-?nomads\.com|remotive\.com|"
    r"arbeitnow\.[a-z.]+|4dayweek\.io|adzuna\.[a-z.]+|jooble\.org|glassdoor\.[a-z.]+|indeed\.com|linkedin\.com|bebee\.com|talent\.com|"
    r"ziprecruiter\.com|dice\.com|simplyhired\.com|whatjobs\.com|jobleads\.com|echojobs\.io|dailyremote\.com|"
    r"welcometothejungle\.com|wellfound\.com|cord\.com|getonbrd\.com|justjoin\.it|jobsrmine\.com|quickhire\.me|"
    r"joinhandshake\.com|internships\.com|remotejobs\.org|flexa\.careers|employmenthero\.com|jobs\.workable\.com|"
    r"mcp\.solides\.com\.br|jobtechdev\.se|arbetsformedlingen\.se|neobankbeat\.com|lnkd\.in)$|^europa\.eu$")
APPLY = re.compile(r"\bappl(y|ication)\b|candidat|inscrev|quero me|bewerb|postul|solicit|aplicar|sollicit|company site|employer site", re.I)
NOT_APPLY = re.compile(r"auto-?apply|how to apply|sign ?in|log ?in|entrar|terms|privacy|save|share|alert", re.I)
FORM = re.compile(r"jobapply|JobApplication", re.I)
EMBED = re.compile(r"[?&](gh_jid|ashby_jid)=")  # a hiring system embedded in the employer's own page
NO_JOB = re.compile(r"^(:~:|app(ly|lication)|content|main|top|form|utm_|/?$)", re.I)
SOCIAL = re.compile(r"(^|\.)(facebook|twitter|x|instagram|youtube|tiktok|t|wa|whatsapp|pinterest|reddit|telegram)\.(com|me|co)$")
NOISE = {"senior", "sr", "junior", "jr", "mid", "engineer", "developer", "software", "remote", "the",
         "and", "for", "de", "ii", "iii"}


def host(url):
    try:
        return urlsplit(url or "").netloc.lower().split(":")[0].removeprefix("www.")
    except ValueError:  # a malformed address in a page
        return ""


def posting_url(url):
    """The posting itself: without the click's tracking and without the form's own step at the end."""
    parts = urlsplit(html.unescape(url))
    if parts.path == "/embed/job_app" and re.search(r"(^|\.)greenhouse\.io$", host(html.unescape(url))):
        q = dict(parse_qsl(parts.query))
        if q.get("for") and q.get("token"):
            region = ".eu" if host(html.unescape(url)).endswith(".eu.greenhouse.io") else ""
            return "https://job-boards%s.greenhouse.io/%s/jobs/%s" % (region, q["for"], q["token"])
    path = re.sub(r"/(application|apply|login|c/new|apply/email|apply/form)/?$", "", parts.path)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not is_tracking(k)])
    # One posting, two names of the same site: it must not be recorded twice.
    netloc = "www.jobs.nhs.uk" if parts.netloc.lower() == "beta.jobs.nhs.uk" else parts.netloc
    return urlunsplit((parts.scheme, netloc, path or "/", query, "" if NO_JOB.search(parts.fragment) else parts.fragment))


class Elsewhere(Exception):
    """A redirect to another site, not followed yet: the caller first checks whether that site may be opened."""


class SameSite(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if host(newurl) != host(req.full_url):
            raise Elsewhere(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    """(status, final url, html). A site that can't be reached gives status 0."""
    opener = urllib.request.build_opener(SameSite, urllib.request.HTTPCookieProcessor())
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html,*/*", "Accept-Language": "en,pt;q=0.8"})
    try:
        with opener.open(request, timeout=25) as r:
            return r.status, r.geturl(), r.read(20_000_000).decode("utf-8", "ignore")
    except Elsewhere as e:
        return 200, str(e), ""
    except urllib.error.HTTPError as e:
        return e.code, e.geturl() or url, ""
    except (OSError, ValueError, http.client.HTTPException):
        return 0, url, ""


def apply_links(page_url, markup):
    """The links a person would click to apply, best first: to a hiring system, then to another site, then an internal
    redirect (/go/…). Only links whose text or class says "apply", or that lead to a posting on a hiring system."""
    found, own = [], host(page_url)
    for attributes, inside in re.findall(r"<a\b([^>]*)>(.*?)</a>", markup, re.S | re.I):
        m = re.search(r"href\s*=\s*[\"']([^\"']+)", attributes)
        if not m or m.group(1).startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        try:
            url = urljoin(page_url, html.unescape(m.group(1)).strip())
        except ValueError:  # a malformed address in the page
            continue
        if not url.startswith("http") or SOCIAL.search(host(url)):
            continue
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", inside))).strip()
        label = re.search(r"aria-label\s*=\s*[\"']([^\"']+)", attributes)
        says = text + " " + (label.group(1) if label else "")
        if not APPLY.search(says) or NOT_APPLY.search(says):
            continue
        if HIRING.search(host(url)):
            rank = 0
        elif host(url) != own:
            rank = 1
        elif re.search(r"/(go|out|redirect|r|apply)/", urlsplit(url).path + "/"):
            rank = 2
        else:
            continue
        found.append((rank, len(found), url))
    return [url for _, _, url in sorted(found)]


def posting_key(url):
    """`link_key`, and one key for the ways one page's code writes one posting: Greenhouse's embedded form carries the
    job's number as `token`, and iCIMS adds parameters and a slug around it."""
    site, parts = host(url), urlsplit(url)
    if site.endswith("greenhouse.io") and parts.path == "/embed/job_app":
        return dict(parse_qsl(parts.query)).get("token") or link_key(url)
    number = re.match(r"/jobs/(\d+)/", parts.path) if site.endswith("icims.com") else None
    return "%s/%s" % (site, number.group(1)) if number else link_key(url)


def hidden_posting(markup):
    """A hiring-system posting named anywhere in the page's code (a data block, a script), when there is only one:
    boards that hide the link behind a sign-up often still carry it. Two or more → no way to tell which."""
    text = html.unescape(markup)
    for written, meant in (("\\/", "/"), ("\\u002F", "/"), ("\\u0026", "&"), ("%3A", ":"), ("%2F", "/")):
        text = text.replace(written, meant)
    found = {}
    # "&" goes on only between a query's parameters: anywhere else it ends the address. So does another address: the
    # posting is often a parameter of a board's own link (`/out?id=1&url=https://…`).
    step = r"(?:(?!https?://)[^\s\"'<>\\)&,%s])"
    address = r"https?://%s+(?:\?%s*(?:&[\w.-]+=%s*)*)?" % (step % "?", step % "", step % "")
    for url in re.findall(address, text):
        site = host(url)
        if not HIRING.search(site) or re.search(r"(^|[.-])(api|cdn)\.", site):
            continue
        parts = urlsplit(url)
        # Greenhouse's embedded form names the posting only in its query.
        embedded = site.endswith("greenhouse.io") and parts.path == "/embed/job_app" \
            and re.search(r"(^|&)token=\d+", parts.query)
        code = site.endswith("applytojob.com") and JAZZHR.search(parts.path)
        if (embedded or code or POSTING.search(parts.path)) \
                and not re.search(r"\.(png|jpe?g|svg|gif|webp|css|js|ico|pdf)$|/(api|wday/cxs|images?|assets?|static|media)/",
                                  parts.path, re.I):
            url = posting_url(url)
            key = posting_key(url)
            # Of two ways to write it, the one with no query is the posting's own page.
            if key not in found or "?" in found[key] and "?" not in url:
                found[key] = url
    return next(iter(found.values())) if len(found) == 1 else None


def apply_mail(markup):
    """The address of an "Apply" link that opens an e-mail: the application is that e-mail."""
    for attributes, inside in re.findall(r"<a\b([^>]*)>(.*?)</a>", markup, re.S | re.I):
        m = re.search(r"href\s*=\s*[\"']mailto:([^\"'?]+@[^\"'?]+)", attributes)
        says = html.unescape(re.sub(r"<[^>]+>", " ", inside))
        if m and APPLY.search(says) and not NOT_APPLY.search(says):
            return html.unescape(m.group(1)).strip()
    return None


def owns(title, site):
    """The site carries the company's own name: `<Company> → <role>` on careers.<company>.com."""
    company, arrow, _ = title.partition("\u2192")
    words = [w for w in re.findall(r"[a-z0-9]+", company.lower()) if len(w) > 2]
    return bool(arrow and words) and words[0] in re.split(r"[^a-z0-9]+", site)


def applies_there(url, title):
    """Whether this address answering open proves the role is open: a hiring system, a LinkedIn job or the employer's
    own site. Anything else may be a board's copy, which outlives the posting."""
    site = host(url)
    if site == "linkedin.com" or site.endswith(".linkedin.com"):
        return "/jobs/" in url
    return not BOARDS.search(site) and (bool(HIRING.search(site)) or owns(title, site))


def names_role(title, url, markup):
    """Whether the page is about this role and not a list or a home page: most of the role's own words are there."""
    role = role_key(title)
    words = set(role.split()) - NOISE - (RUNGS if DEVELOPER.search(role) else set())
    if not words:
        return True
    text = " ".join([urlsplit(url).path, " ".join(re.findall(r"<(?:title|h1|h2)[^>]*>(.*?)</(?:title|h1|h2)>", markup, re.S | re.I)),
                     " ".join(re.findall(r"<meta[^>]+content=\"([^\"]*)\"", markup)[:12])]).lower()
    return sum(w in text for w in words) * 2 >= len(words)


LINKEDIN_TURN = threading.Lock()


def ask(url, owner, get, run):
    """get(url), None for a LinkedIn address once it refused any step of the run: asked one at a time, so that the
    workers of this run stop at its first refusal too."""
    if not (run and (owner == "linkedin.com" or owner.endswith(".linkedin.com"))):
        return get(url)
    with LINKEDIN_TURN:
        if rejected.linkedin_refused(run):
            return None
        status, landed, markup = get(url)
        if status in (401, 403, 429, 999) or any(wall in landed for wall in WALL):
            rejected.note_linkedin_refusal(run)
        return status, landed, markup


def find(url, title="", aggregator=False, paused=(), get=None, run=None):
    get = get or fetch
    hops, current = [], url
    result = lambda status, why, at=None: {"status": status, "url": at, "hops": hops, "why": why}  # noqa: E731
    for step in range(MAX_HOPS + 1):
        site = host(current)
        # lnkd.in is LinkedIn's own shortener: opening it is a request to LinkedIn.
        owner = "linkedin.com" if site == "lnkd.in" else site
        if any(owner == p or owner.endswith("." + p) for p in paused):
            return result("paused", "%s is paused" % site)
        if HIRING.search(site) and not is_list(current):
            return result("found" if hops else "direct", "posting on a hiring system", posting_url(current))
        if step == MAX_HOPS:
            break
        # WhatJobs' robots.txt disallows /pub_api*, where its job links live.
        if (site == "whatjobs.com" or site.endswith(".whatjobs.com")) and urlsplit(current).path.startswith("/pub_api"):
            return result("agent", "%s asks programs not to open this link" % site)
        answer = ask(current, owner, get, run)
        if answer is None:
            return result("agent", "HTTP 999 at %s" % current)
        status, landed, markup = answer
        if status in (404, 410):
            return result("gone", "HTTP %d at %s" % (status, current))
        if host(landed) != site:
            hops.append(current)
            current = landed
            continue
        if status != 200:
            return result("agent", "HTTP %d at %s" % (status, current))
        # The employer's own site is the end; a board (known, or the source this card came from) never is.
        if not BOARDS.search(site) and (hops or not aggregator or owns(title, site) or EMBED.search(landed)):
            # The card's own link was found on that site: only a page reached by a jump, or sent elsewhere, is doubted.
            stayed = not hops and urlsplit(landed).path.rstrip("/") == urlsplit(url).path.rstrip("/")
            if is_list(landed):
                return result("agent", "a home page or a list, not a posting: %s" % landed)
            if stayed or names_role(title, landed, markup):
                # Its Apply button leads to one posting of a hiring system: that one is the origin, whichever page led here.
                system = {posting_url(u) for u in apply_links(landed, markup) 
                          if HIRING.search(host(u)) and not is_list(u) and not FORM.search(u)}
                system = system or {u for u in [hidden_posting(markup)] if u}
                if len(system) == 1 and current not in hops:
                    hops.append(current)
                    current = system.pop()
                    continue
                return result("found" if hops else "direct", "posting on the employer's site", posting_url(landed))
            return result("agent", "the page does not name the role: %s" % landed)
        links = [u for u in apply_links(landed, markup) if u not in hops and u != current]
        if hidden_posting(markup) and not (links and HIRING.search(host(links[0]))):
            links = [hidden_posting(markup)]
        if not links and apply_mail(markup):
            return dict(result("found" if hops else "direct", "the application is an e-mail", posting_url(landed)),
                        email=apply_mail(markup))
        if not links:
            return result("agent", "no apply link in the HTML of %s" % site)
        hops.append(current)
        current = links[0]
    return result("agent", "more than %d hops" % MAX_HOPS)


GENERIC = {"inc", "llc", "ltd", "ltda", "sa", "corp", "co", "gmbh", "bv", "plc", "bank", "group", "systems", "technologies", "technology",
           "labs", "company", "corporation", "limited"}
SYSTEMS = (
    ("https://boards-api.greenhouse.io/v1/boards/%s/jobs", lambda d: [
        (j["title"], j["absolute_url"], (j.get("location") or {}).get("name"),
         "https://job-boards.greenhouse.io/%%s/jobs/%s" % j["id"]) for j in d["jobs"]]),
    ("https://api.ashbyhq.com/posting-api/job-board/%s", lambda d: [
        (j["title"], j["jobUrl"], j.get("location"), None) for j in d["jobs"]]),
    ("https://api.lever.co/v0/postings/%s?mode=json", lambda d: [
        (j["text"], j["hostedUrl"], (j.get("categories") or {}).get("location"), None) for j in d]),
    ("https://apply.workable.com/api/v1/widget/accounts/%s?details=false", lambda d: [
        (j["title"], j["url"], ", ".join(x for x in (j.get("city"), j.get("country")) if x), None) for j in d["jobs"]]),
)


def slugs(company):
    """The names a company's board usually has: 'Zopa Bank' -> zopabank, zopa-bank, zopa."""
    words = re.findall(r"[a-z0-9]+", re.sub(r"\(.*?\)", " ", company.lower()))
    out = ["".join(words), "-".join(words)]
    core = [w for w in words if w not in GENERIC]
    if core and core != words:
        out += ["".join(core), "-".join(core)]
    return [x for x in dict.fromkeys(out) if len(x) > 2]


def on_company_board(title, get=fetch):
    """The same role, by its exact title, on the company's own public board: [{title, location, url}]. A board hides
    the link behind a login or a CAPTCHA, but the employer publishes the posting openly."""
    company, arrow, _ = title.partition("\u2192")
    want = sorted(role_key(title).split())
    if not arrow or not want:
        return []
    for slug in slugs(company):
        for address, read in SYSTEMS:
            status, _, text = get(address % slug)
            try:
                jobs = read(json.loads(text)) if status == 200 else []
            except (ValueError, KeyError, TypeError):
                continue
            same = [{"title": t, "location": place, "url": posting_url(canonical % slug if canonical else url)}
                    for t, url, place, canonical in jobs if sorted(role_key(t).split()) == want]
            if same:
                return same
    return []


def resolve(url, title="", aggregator=False, paused=(), found=None, run=None):
    """`find`, and when the board hides the link, the company's own board. Several copies (one per country) are left
    in `candidates` for the agent, which knows the card's place. `found`: an earlier result of `find`, used instead of
    requesting the page again."""
    origin = found or find(url, title, aggregator, paused, run=run)
    if origin["status"] != "agent":
        return origin
    same = on_company_board(title)
    if len(same) == 1:
        return dict(origin, status="found", url=same[0]["url"], hops=origin["hops"] or [url],
                    why="same title on the company's own board (%s)" % origin["why"])
    return dict(origin, candidates=same[:40]) if same else origin


def look_again(card):
    """Whether `--retry` takes the card: left to the agent, not settled or briefed since, and its title names the
    employer for the first time."""
    origin = card.get("origin") or {}
    return origin.get("status") == "agent" and not origin.get("named") and card.get("verdict") in (None, "", "new") \
        and not (card.get("created") or card.get("apply") or rejected.unread(card)) and "\u2192" in (card.get("title") or "")


def run(opts):
    paths = sorted(glob.glob(os.path.join(opts.run, "cards", "*.json")))
    cache = {}
    if opts.cache and os.path.exists(opts.cache):
        with open(opts.cache, encoding="utf-8") as f:
            cache = json.load(f)

    def one(path):
        with open(path, encoding="utf-8") as f:
            card = json.load(f)
        link, title = card.get("link") or "", card.get("title") or ""
        if opts.retry:
            if not link or not look_again(card):
                return None
        elif card.get("origin") or not link:
            return card.get("origin")
        first = card.get("origin") or {}
        refused = first if REFUSED.match(first.get("why", "")) else None
        try:
            origin = cache.get(link_key(link)) or resolve(link, title, bool(card.get("aggregator")), opts.paused, refused, opts.run)
        except ValueError as e:  # a page with a malformed address never stops the other cards
            origin = {"status": "agent", "url": None, "hops": [], "why": "unreadable address: %s" % e}
        card["origin"] = dict(origin, named=True) if origin["status"] == "agent" and "\u2192" in title else origin
        if origin["status"] == "found":
            card["via"] = list(dict.fromkeys([link, *(card.get("via") or [])]))
            card["link"] = origin["url"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, indent=1)
        if origin["status"] == "found":
            cache[link_key(link)] = origin
        return origin

    with concurrent.futures.ThreadPoolExecutor(opts.workers) as pool:
        origins = [o for o in pool.map(one, paths) if o]
    if opts.cache:
        with open(opts.cache + ".tmp", "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=0)
        os.replace(opts.cache + ".tmp", opts.cache)
    counts = {}
    for o in origins:
        counts[o["status"]] = counts.get(o["status"], 0) + 1
    total = "%d of %d cards looked at again" % (len(origins), len(paths)) if opts.retry else "%d cards" % len(paths)
    print("%s: %s" % (total, ", ".join("%d %s" % (n, s) for s, n in sorted(counts.items()))))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("run")
    r.add_argument("--workers", type=int, default=6)
    r.add_argument("--cache")
    r.add_argument("--retry", action="store_true")
    f = sub.add_parser("find")
    f.add_argument("url")
    f.add_argument("--title", default="")
    f.add_argument("--aggregator", action="store_true")
    for c in (r, f):
        c.add_argument("--paused", nargs="*", default=[])
    opts = p.parse_args()
    if opts.command == "run":
        run(opts)
    else:
        print(json.dumps(resolve(opts.url, opts.title, opts.aggregator, opts.paused), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
