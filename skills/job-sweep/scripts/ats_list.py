#!/usr/bin/env python3
"""List the open jobs of one ATS board, normalized, so a sweeper reads every board the same way.

  ats_list.py <board URL or the source's method text> [--terms "ios,swift"] [--since YYYY-MM-DD]
              [--search "ios"]   what a Workday board is searched by (default: the main one of --terms)

The first argument is the source's URL (job-boards.greenhouse.io/<slug>, jobs.lever.co/<slug>,
<slug>.gupy.io, <tenant>.inhire.app…) or, when that is a company page, its method text ("Como
buscar"), where the API URL or the tenant header is written. Prints one JSON object:

  {"ats": "...", "board": "...", "total": <jobs on the board, or null when it was only searched (Workday)>,
   "jobs": [{"title", "link", "location", "remote", "date"}]}   # only the jobs whose title matches a term
   or {"error": "..."} — an unknown URL, or a board that didn't answer.

When the reader could not list the whole board (a page of a paged list failed, a Workday search hit its
1,000-job cap), the object also carries "incomplete": "<why>" so the caller never takes it for complete.

Platforms read: Greenhouse, Lever (EU too), Ashby, Workable, InHire, Gupy, SmartRecruiters, Recrutei, Solides, Quickin,
BambooHR, Rippling, Recruitee, Breezy, Teamtailor (JSON feed, else RSS), Workday, Eightfold, Traffit, Oracle Cloud (Candidate
Experience), Manatal and Gem. A Workday board is read serially, with a gap and long waits when the host refuses; a URL
of the form `https://<host>/wday/cxs/<tenant>/<site>/jobs` names a tenant that differs from the host's first label. The catalog (`sources-catalog.md`) says how to find a board's slug and what to watch for.

--terms matches whole words in the title as target_rule.py does ("ios" never matches "Bios", "nurse" finds
"Nurses"); without it every job is listed. --since drops jobs whose date is older; a job without a date is kept (Gupy and
InHire lists carry none: the posting's own page has it).
"""
import argparse
import concurrent.futures
import datetime
import email.utils
import html
import json
import os
import re
import subprocess
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from target_rule import any_term  # noqa: E402

# Why the list read so far is not the whole board; filled by the readers, printed by main().
INCOMPLETE = []

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"


def get(url, *extra):
    out = subprocess.run(["curl", "-s", "--compressed", "-m", "25", "-A", UA, *extra, url], capture_output=True, text=True).stdout
    return out


def gone(url):
    """Whether the board's own page answers 404: some APIs give an empty list for a board that no longer exists."""
    code = subprocess.run(["curl", "-s", "-L", "-o", os.devnull, "-w", "%{http_code}", "-m", "25", "-A", UA, url],
                          capture_output=True, text=True).stdout
    return code.strip() in ("404", "410")


def get_with_headers(url, *extra):
    """(response headers, body): for a list whose total is in a header."""
    out = subprocess.run(["curl", "-s", "-D", "-", "--compressed", "-m", "25", "-A", UA, *extra, url], capture_output=True)
    text = out.stdout.decode("utf-8", "replace")
    head, _, body = text.rpartition("\r\n\r\n")
    return head, body


def get_json(url, *extra, waits=(0, 2, 6)):
    # Boards rate-limit bursts (a sweep calls many of them in parallel) with an empty or HTML body,
    # so a board is only reported as not answering after two retries with growing waits.
    for wait in waits:
        time.sleep(wait)
        try:
            return json.loads(get(url, *extra))
        except json.JSONDecodeError:
            continue
    return None


def day(value):
    """ISO date from an ISO string or an epoch in milliseconds."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return datetime.datetime.fromtimestamp(value / 1000, datetime.timezone.utc).date().isoformat()
    return str(value)[:10]


def job(title, link, location=None, remote=None, date=None):
    return {"title": (title or "").strip(), "link": link, "location": location, "remote": remote, "date": day(date)}


def greenhouse(slug):
    d = get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    if not d or "jobs" not in d:
        return None
    # first_published is the posting's age; updated_at moves with every edit of an old posting.
    return [job(j["title"], j["absolute_url"], (j.get("location") or {}).get("name"), None,
                j.get("first_published") or j.get("updated_at")) for j in d["jobs"]]


def lever(slug, api="api.lever.co"):
    # A big board is several MB in one answer and can outlast the request's time limit: read it in pages.
    out, skip = [], 0
    while True:
        d = get_json(f"https://{api}/v0/postings/{slug}?mode=json&limit=100&skip={skip}")
        if not isinstance(d, list):
            if out:
                INCOMPLETE.append("a page of the list failed after %d jobs" % len(out))
            return out or None
        out += [job(j["text"], j["hostedUrl"], (j.get("categories") or {}).get("location"),
                    j.get("workplaceType") == "remote", j.get("createdAt")) for j in d]
        if not out and gone("https://%s/%s" % (api.replace("api.", "jobs.", 1), slug)):
            return None
        if len(d) < 100:
            return out
        skip += 100


def lever_eu(slug):
    return lever(slug, "api.eu.lever.co")


ASHBY_QUERY = ("query ApiJobBoardWithTeams($organizationHostedJobsPageName: String!) { jobBoard: jobBoardWithTeams("
               "organizationHostedJobsPageName: $organizationHostedJobsPageName) { jobPostings { id title locationName "
               "workplaceType } } }")


def ashby(slug):
    d = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    if not d or "jobs" not in d:
        # A board whose public posting API answers nothing still lists its jobs through the page's own query (no dates).
        body = json.dumps({"operationName": "ApiJobBoardWithTeams", "query": ASHBY_QUERY,
                           "variables": {"organizationHostedJobsPageName": slug}})
        g = get_json("https://jobs.ashbyhq.com/api/non-user-graphql?op=ApiJobBoardWithTeams", "-X", "POST",
                     "-H", "Content-Type: application/json", "-d", body)
        board = ((g or {}).get("data") or {}).get("jobBoard") if isinstance(g, dict) else None
        if not board:
            return None
        return [job(j["title"], f"https://jobs.ashbyhq.com/{slug}/{j['id']}", j.get("locationName"),
                    j.get("workplaceType") == "Remote") for j in board.get("jobPostings") or []]
    return [job(j["title"], j["jobUrl"], j.get("location"), j.get("isRemote"), j.get("publishedAt")) for j in d["jobs"]]


def workable(slug):
    d = get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=false")
    if not d or "jobs" not in d:
        return None
    return [job(j["title"], j["url"], ", ".join(x for x in (j.get("city"), j.get("country")) if x),
                j.get("telecommuting"), j.get("published_on") or j.get("created_at")) for j in d["jobs"]]


def title_slug(title):
    plain = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-") or "job"


def inhire(tenant):
    d = get_json("https://api.inhire.app/job-posts/public/pages", "-H", f"X-Tenant: {tenant}")
    if not d or "jobsPage" not in d:
        return None
    # Without a last segment after the id the page answers "the link isn't valid"; any text there opens the job.
    board = f"https://{tenant}.inhire.app/vagas"
    return [job(j["displayName"], f"{board}/{j['jobId']}/{title_slug(j['displayName'])}", j.get("location"),
                j.get("workplaceType") == "Remote") for j in d["jobsPage"]]


def gupy(slug):
    m = re.search(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', get(f"https://{slug}.gupy.io/"), re.S)
    if not m:
        return None
    jobs = json.loads(m.group(1))["props"]["pageProps"].get("jobs")
    if jobs is None:
        return None   # the "not found" page of a board that is gone carries no list, an empty board an empty one
    out = []
    for j in jobs:
        w = j.get("workplace") or {}
        a = w.get("address") or {}
        out.append(job(j["title"], f"https://{slug}.gupy.io/jobs/{j['id']}",
                       ", ".join(x for x in (a.get("city"), a.get("state"), a.get("country")) if x) or None,
                       w.get("workplaceType") == "remote"))
    return out


def smartrecruiters(slug):
    out, offset = [], 0
    while True:
        d = get_json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset={offset}")
        if not d or "content" not in d:
            if out:
                INCOMPLETE.append("a page of the list failed after %d jobs" % len(out))
            return out or None
        for j in d["content"]:
            loc = j.get("location") or {}
            out.append(job(j["name"], f"https://jobs.smartrecruiters.com/{slug}/{j['id']}",
                           ", ".join(x for x in (loc.get("city"), loc.get("country")) if x), loc.get("remote"), j.get("releasedDate")))
        offset += 100
        if offset >= d.get("totalFound", 0):
            return out


def recrutei(label):
    d = get_json(f"https://api.recrutei.com.br/api/v2/vacancies/per-departments/{label}",
                 "-X", "POST", "-H", "Content-Type: application/json", "-d", "{}")
    if not d or "data" not in d:
        return None
    return [job(i["title"], i.get("public_link"), i.get("location"), bool(i.get("remote")))
            for v in d["data"].get("vacancies", []) for i in v.get("items", [])]


def solides(slug):
    out, page = [], 1
    while True:
        d = get_json(f"https://apigw.solides.com.br/jobs/v3/companies/{slug}/vacancies?take=25&page={page}")
        if not d or "data" not in d:
            if out:
                INCOMPLETE.append("a page of the list failed after %d jobs" % len(out))
            return out or None
        for j in d["data"]:
            place = ", ".join(x for x in ((j.get("city") or {}).get("name"), (j.get("state") or {}).get("code")) if x)
            out.append(job(j.get("title"), f"https://{slug}.vagas.solides.com.br/vaga/{j['id']}", place or None,
                           j.get("homeOffice"), j.get("publishedAt") or j.get("createdAt")))
        if page >= (d.get("totalPages") or 1):
            return out
        page += 1


def quickin(slug):
    out, page = [], 1
    while True:
        d = get_json(f"https://api.quickin.io/public/careersites/{slug}/jobs?page={page}")
        if not d or "docs" not in d:
            if out:
                INCOMPLETE.append("a page of the list failed after %d jobs" % len(out))
            return out or None
        out += [job(j["title"], j.get("career_url") or f"https://jobs.quickin.io/{slug}/jobs/{j['_id']}", j.get("city"),
                    j.get("workplace_type") == "remote", j.get("createdAt")) for j in d["docs"]]
        if page >= (d.get("pages") or d.get("totalPages") or 1):
            return out
        page += 1


def bamboohr(slug):
    d = get_json(f"https://{slug}.bamboohr.com/careers/list", "-H", "Accept: application/json")
    if not d or "result" not in d:
        return None
    return [job(j["jobOpeningName"], f"https://{slug}.bamboohr.com/careers/{j['id']}",
                ", ".join(x for x in ((j.get("location") or {}).get("city"), (j.get("location") or {}).get("state")) if x),
                bool(j.get("isRemote"))) for j in d["result"]]


def rippling(slug):
    d = get_json(f"https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs")
    if not isinstance(d, list):
        return None
    return [job(j["name"], j.get("url"), (j.get("workLocation") or {}).get("label")) for j in d]


def recruitee(slug):
    d = get_json(f"https://{slug}.recruitee.com/api/offers/")
    if not d or "offers" not in d:
        return None
    return [job(j["title"], j.get("careers_url"), j.get("location"), j.get("remote"), j.get("published_at")) for j in d["offers"]]


def breezy(slug):
    d = get_json(f"https://{slug}.breezy.hr/json")
    if not isinstance(d, list):
        return None
    out = []
    for j in d:
        loc = j.get("location") or {}
        out.append(job(j.get("name"), j.get("url"), loc.get("name"), loc.get("is_remote") or None, j.get("published_date")))
    return out


def teamtailor(host):
    d = get_json(f"https://{host}/jobs.json")  # a JSON Feed
    listed = None
    if isinstance(d, dict) and "items" in d:
        listed = [job(j.get("title"), j.get("url"), None, None, j.get("date_published")) for j in d["items"]]
        if len(listed) < 100:
            return listed
    # The JSON feed holds at most 100 jobs: a full one may be cut, so the paged RSS feed reads the board.
    feed = teamtailor_rss(host)
    if feed is None and listed:
        INCOMPLETE.append("the JSON feed holds at most 100 jobs and the RSS feed did not answer")
    return feed or listed


def xml_text(tag, block):
    m = re.search(r"<%s>(.*?)</%s>" % (tag, tag), block, re.S)
    return html.unescape(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", m.group(1), flags=re.S)).strip() if m else None


def teamtailor_rss(host):
    """Boards without the JSON feed publish an RSS feed, paged by offset until a page comes back short."""
    out, offset = [], 0
    while True:
        feed = get(f"https://{host}/jobs.rss?offset={offset}&per_page=100")
        if "<rss" not in feed:
            if out:
                INCOMPLETE.append("a page of the feed failed after %d jobs" % len(out))
            return out or None
        items = re.findall(r"<item>(.*?)</item>", feed, re.S)
        for item in items:
            places = [", ".join(x for x in (xml_text("tt:city", b), xml_text("tt:country", b)) if x)
                      for b in re.findall(r"<tt:location>(.*?)</tt:location>", item, re.S)]
            when = xml_text("pubDate", item)
            try:
                when = email.utils.parsedate_to_datetime(when).date().isoformat() if when else None
            except (TypeError, ValueError):
                when = None
            out.append(job(xml_text("title", item), xml_text("link", item), "; ".join(p for p in places if p) or None,
                           xml_text("remoteStatus", item) == "fully" or None, when))
        if len(items) < 100:
            return out
        offset += 100


def eightfold(board):
    host, domain = board.split("/", 1)
    base = f"https://{host}/api/pcsx/search?domain={domain}&query=&location=&start="

    def page(start):
        d = get_json(base + str(start))
        return (d or {}).get("data") if isinstance(d, dict) else None

    first = page(0)
    if not first or "positions" not in first:
        return None
    total, rows = int(first.get("count") or 0), list(first["positions"])
    starts = list(range(10, min(total, 4000), 10))
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for start, data in zip(starts, pool.map(page, starts)):
            if not data:
                INCOMPLETE.append("the page at offset %d failed" % start)
                continue
            rows += data["positions"]
    if total > 4000:
        INCOMPLETE.append("%d jobs on the board, only the first 4000 are listed" % total)
    out = {}
    for p in rows:
        link = f"https://{host}{p['positionUrl']}"
        posted = p.get("postedTs")
        out[link] = job(p.get("name"), link, "; ".join(p.get("locations") or []) or None,
                        (p.get("workLocationOption") or "").lower() == "remote" or None,
                        datetime.datetime.fromtimestamp(posted, datetime.timezone.utc).date().isoformat() if posted else None)
    return list(out.values()), total


def traffit(host):
    out, page, total = [], 1, None
    while page <= 50:
        head, body = get_with_headers(f"https://{host}/public/job_posts/published",
                                      "-H", f"X-Request-Current-Page: {page}", "-H", "X-Request-Page-Size: 100")
        try:
            items = json.loads(body)
        except json.JSONDecodeError:
            items = None
        if not isinstance(items, list):
            if out:
                INCOMPLETE.append("a page of the list failed after %d jobs" % len(out))
            return out or None
        if total is None:
            m = re.search(r"x-result-total-count:\s*(\d+)", head, re.I)
            total = int(m.group(1)) if m else None
        for j in items:
            a = j.get("advert") or {}
            where = "; ".join(", ".join(x for x in (loc.get("locality"), loc.get("country")) if x) for loc in a.get("locations") or [])
            out.append(job(a.get("name"), j["url"], where or None, (j.get("options") or {}).get("remote") in ("1", 1, True),
                           j.get("valid_start")))
        if not items or (total is not None and len(out) >= total):
            break
        page += 1
    return (out, total) if total is not None else out


def oracle(board):
    host, site = board.split("/", 1)
    api = (f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList"
           f"&finder=findReqs;siteNumber={site},limit=200,sortBy=POSTING_DATES_DESC,offset=")

    def page(offset):
        d = get_json(api + str(offset))
        return d["items"][0] if isinstance(d, dict) and d.get("items") else None

    first = page(0)
    if not first or "requisitionList" not in first:
        return None
    total = int(first.get("TotalJobsCount") or 0)
    rows = list(first["requisitionList"])
    for offset in range(200, min(total, 20000), 200):
        data = page(offset)
        if not data:
            INCOMPLETE.append("the page at offset %d failed" % offset)
            continue
        rows += data["requisitionList"]
    if total > 20000:
        INCOMPLETE.append("%d jobs on the board, only the first 20000 are listed" % total)
    return [job(r["Title"], f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{r['Id']}", r.get("PrimaryLocation"),
                r.get("WorkplaceType") == "Remote" or None, r.get("PostedDate")) for r in rows], total


def manatal(slug):
    out, page = [], 1
    while page <= 100:
        d = get_json(f"https://www.careers-page.com/api/v1.0/c/{slug}/jobs/?page_size=50&page={page}")
        if not isinstance(d, dict) or "results" not in d:
            if out:
                INCOMPLETE.append("a page of the list failed after %d jobs" % len(out))
            return out or None
        for j in d["results"]:
            where = ", ".join(str(j[k]) for k in ("city", "state", "country") if j.get(k))
            out.append(job(j.get("position_name"), f"https://www.careers-page.com/{slug}/job/{j['hash']}", where or None,
                           j.get("is_remote") or None))
        if not d.get("next"):
            return out, d.get("count", len(out))
        page += 1
    INCOMPLETE.append("more than 100 pages")
    return out


def gem(slug):
    d = get_json(f"https://api.gem.com/job_board/v0/{slug}/job_posts/")
    if not isinstance(d, list):
        return None
    return [job(j["title"], j["absolute_url"], (j.get("location") or {}).get("name"), j.get("location_type") == "remote" or None,
                j.get("first_published_at")) for j in d]


# Workday filters on the server: the board can hold thousands of jobs, so it is searched by the main term
# (paged by 20) instead of listing everything, and its size is not asked: each call spared counts.
SEARCH = []
# Tenant named by the URL (`/wday/cxs/<tenant>/<site>`); it can differ from the host's first label.
TENANT = []
# Workday hosts answer 429 (often a Cloudflare page, not JSON) once a rate of calls per IP is passed, however the
# calls are spread. A refused call costs 30 s or more, so few calls with a long gap read a board sooner than many.
WORKDAY_GAP = 15
WORKDAY_WAITS = (0, 30, 60, 120)
WORKDAY_LIMIT = 800  # seconds for one board; past it, what was read is handed back as an incomplete list


def workday_posted(text):
    """ISO date from Workday's relative "Posted 3 Days Ago" / "Posted Today"; None for "30+ Days"."""
    text = (text or "").lower()
    today = datetime.date.today()
    if "today" in text:
        return today.isoformat()
    if "yesterday" in text:
        return (today - datetime.timedelta(days=1)).isoformat()
    m = re.search(r"(\d+)\s*days?", text)
    if m and "+" not in text:
        return (today - datetime.timedelta(days=int(m.group(1)))).isoformat()
    return None


def main_term(terms):
    """The one term a Workday board is searched by: the first of the list, or the shorter one that covers it ("iOS" for
    "Senior iOS"; the earliest of the list when several do). The search is fuzzy and reads the posting's text, so the main
    term already finds the role's other titles, while a second one mostly brings noise ("swift" also answers with every
    "shift"). A second one that earns its calls is asked for with --search."""
    return [t for t in fewest(terms) if re.search(r"(?<!\w)%s(?!\w)" % re.escape(t), terms[0].lower())][:1]


def fewest(terms):
    """The terms without the ones another term already covers: the titles "Senior iOS" would keep are among those of
    "iOS", and a search of two words answers with every job that has either, page after page."""
    low = list(dict.fromkeys(t.lower() for t in terms))
    return [t for t in low if not any(o != t and re.search(r"(?<!\w)%s(?!\w)" % re.escape(o), t) for o in low)]


def workday(board):
    host, site = board.split("/", 1)
    api = f"https://{host}/wday/cxs/{(TENANT or [host.split('.')[0]])[0]}/{site}/jobs"

    def page(text, offset, limit=20):
        body = json.dumps({"appliedFacets": {}, "limit": limit, "offset": offset, "searchText": text})
        time.sleep(WORKDAY_GAP)
        return get_json(api, "-X", "POST", "-H", "Content-Type: application/json", "-d", body, waits=WORKDAY_WAITS)

    jobs, seen, answered, board_total = [], set(), False, None
    started, cut = time.monotonic(), False
    for text in SEARCH or [""]:
        offset, total = 0, None
        while not cut and (total is None or offset < min(total, 1000)):
            if time.monotonic() - started > WORKDAY_LIMIT:
                INCOMPLETE.append("out of time in the search %r, after %d jobs" % (text, len(jobs)))
                cut = True
                break
            d = page(text, offset)
            if not isinstance(d, dict):
                # Refused after every wait: another search would wait as long for the same answer.
                INCOMPLETE.append("a page of the search %r failed" % text)
                cut = True
                break
            if total is None:
                if "total" not in d:
                    INCOMPLETE.append("the search %r gave no list" % text)
                    break
                total, answered = d["total"], True
                board_total = None if SEARCH else total
            if total > 1000 and offset == 0:
                INCOMPLETE.append("%d matches for %r, only the first 1000 are listed" % (total, text))
            for j in d.get("jobPostings", []):
                link = f"https://{host}/{site}{j.get('externalPath', '')}"
                if link not in seen:
                    seen.add(link)
                    jobs.append(job(j.get("title"), link, j.get("locationsText"),
                                    (j.get("remoteType") or "").lower().startswith("remote") or None,
                                    workday_posted(j.get("postedOn"))))
            if not d.get("jobPostings"):
                break
            offset += 20
    # The search is fuzzy, so the caller still filters the titles
    return (jobs, board_total) if answered else None


# URL pattern → (ATS, reader). The group is the slug, tenant or host.
BOARDS = [
    # The public API URLs, as a source's method text writes them
    (r"boards-api\.greenhouse\.io/v1/boards/([\w-]+)", "Greenhouse", greenhouse),
    (r"api\.lever\.co/v0/postings/([\w.-]+)", "Lever", lever),
    (r"api\.ashbyhq\.com/posting-api/job-board/([\w.%-]+)", "Ashby", ashby),
    (r"apply\.workable\.com/api/v\d/(?:widget/)?accounts/([\w-]+)", "Workable", workable),
    (r"X-Tenant:\s*([\w-]+)", "InHire", inhire),
    (r"api\.smartrecruiters\.com/v1/companies/([\w-]+)", "SmartRecruiters", smartrecruiters),
    (r"per-departments/([\w-]+)", "Recrutei", recrutei),
    (r"apigw\.solides\.com\.br/jobs/v3/companies/([\w-]+)", "Sólides", solides),
    (r"api\.quickin\.io/public/careersites/([\w-]+)", "Quickin", quickin),
    (r"api\.rippling\.com/platform/api/ats/v1/board/([\w-]+)", "Rippling", rippling),
    (r"api\.eu\.lever\.co/v0/postings/([\w.-]+)", "Lever", lever_eu),
    (r"api\.gem\.com/job_board/v0/([\w-]+)", "Gem", gem),
    (r"careers-page\.com/api/v\d(?:\.\d)?/c/([\w-]+)", "Manatal", manatal),
    # The board URLs
    (r"jobs\.eu\.lever\.co/([\w.-]+)", "Lever", lever_eu),
    (r"jobs\.gem\.com/([\w-]+)", "Gem", gem),
    (r"(?<![\w.-])(?!www\.)([\w-]+)\.careers-page\.com", "Manatal", manatal),
    (r"careers-page\.com/([\w-]+)", "Manatal", manatal),
    (r"([\w.-]+\.traffit\.com)", "Traffit", traffit),
    (r"([\w.-]+\.oraclecloud\.com)/hcmUI/CandidateExperience/(?:[\w-]+/)?sites/([\w-]+)", "Oracle Cloud", oracle),
    (r"([\w.-]+)/(?:careers|api/pcsx/search)[^\s\"']*?[?&]domain=([\w.-]+)", "Eightfold", eightfold),
    (r"(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)", "Greenhouse", greenhouse),
    (r"jobs\.lever\.co/([\w.-]+)", "Lever", lever),
    (r"jobs\.ashbyhq\.com/([\w.%-]+)", "Ashby", ashby),
    (r"apply\.workable\.com/([\w-]+)", "Workable", workable),
    (r"([\w-]+)\.workable\.com", "Workable", workable),
    (r"([\w-]+)\.inhire\.app", "InHire", inhire),
    (r"([\w-]+)\.gupy\.io", "Gupy", gupy),
    (r"(?:jobs|careers)\.smartrecruiters\.com/([\w-]+)", "SmartRecruiters", smartrecruiters),
    (r"jobs\.recrutei\.com\.br/([\w-]+)", "Recrutei", recrutei),
    (r"([\w-]+)\.vagas\.solides\.com\.br", "Sólides", solides),
    (r"jobs\.quickin\.io/([\w-]+)", "Quickin", quickin),
    (r"([\w-]+)\.bamboohr\.com", "BambooHR", bamboohr),
    (r"ats\.rippling\.com/([\w-]+)", "Rippling", rippling),
    (r"([\w-]+)\.recruitee\.com", "Recruitee", recruitee),
    (r"([\w-]+)\.breezy\.hr", "Breezy", breezy),
    (r"([\w.-]+\.teamtailor\.com)", "Teamtailor", teamtailor),
    (r"([\w-]+\.wd\d+\.myworkdayjobs\.com/(?:wday/cxs/[\w-]+/|[a-z]{2}(?:-[A-Z]{2})?/)?[\w-]+)", "Workday", workday),
]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url", help="board URL or method text")
    ap.add_argument("--terms", default="")
    ap.add_argument("--since", type=lambda text: text[:10])  # a time of day would drop that whole day
    ap.add_argument("--search", default=os.environ.get("KINGS_BOARD_TERMS", ""),
                    help="what a Workday board is searched by, comma-separated (default: the main one of --terms); "
                         "the titles are still filtered by --terms")
    a = ap.parse_args()
    for pattern, ats, reader in BOARDS:
        m = re.search(pattern, a.url, re.I)
        if m and m.group(1).lower() not in ("www", "jobs", "careers", "apply"):
            board = "/".join(g for g in m.groups() if g)
            break
    else:
        print(json.dumps({"error": "no reader for this source: follow its own method"}))
        return 2
    terms = [t.strip() for t in a.terms.split(",") if t.strip()]
    if ats == "Workday":
        # The board is "host/site": drop the API prefix or a locale segment the URL carried (a site after the API prefix
        # may have two letters itself)
        host, rest = board.split("/", 1)
        board = host + "/" + re.sub(r"^(?:wday/cxs/[\w-]+/|[a-z]{2}(?:-[A-Z]{2})?/(?=.))", "", rest)
        SEARCH[:] = fewest([t.strip() for t in a.search.split(",") if t.strip()]) or main_term(terms)
        TENANT[:] = re.findall(r"wday/cxs/([\w-]+)/", a.url)[:1]
    del INCOMPLETE[:]
    jobs = reader(board)
    searched = False
    if isinstance(jobs, tuple):
        jobs, board_total = jobs
        searched = board_total is None
    else:
        board_total = len(jobs) if jobs is not None else None
    if jobs is None:
        print(json.dumps({"ats": ats, "board": board, "error": "the board didn't answer (wrong slug, board gone or blocked)"}))
        return 1
    # Null when the board was only searched: nobody asked how many jobs it has.
    total = None if searched else board_total
    # Without terms the list should hold the whole board.
    if not terms and len(jobs) < total and not INCOMPLETE:
        INCOMPLETE.append("%d of %d jobs listed" % (len(jobs), total))
    if terms:
        jobs = [j for j in jobs if any_term(terms, j["title"])]
    if a.since:
        jobs = [j for j in jobs if not j["date"] or j["date"] >= a.since]
    out = {"ats": ats, "board": board, "total": total, "jobs": jobs}
    if INCOMPLETE:
        out["incomplete"] = "; ".join(dict.fromkeys(INCOMPLETE))
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
