"""The keys that tell two postings apart, shared by the Notion scripts and the markdown known-link command:
the job id inside a link, the company without suffixes, the role without the company.
Standard library only."""
import re
from urllib.parse import parse_qsl, urlencode


# Query parameters that only say where a click came from, the session, or how a list was shown (language, page,
# sort, search words): none of them picks the posting. Any other parameter may be what identifies the
# posting (`?id=`, `?jk=`, `?currentJobId=`), so it stays in the key: a duplicate page costs less than a lost role.
TRACKING = {"trk", "trkemail", "trackingid", "tracking", "gh_src", "src", "source", "ref", "referrer", "refid", "fbclid",
            "gclid", "msclkid", "lipi", "midtoken", "midsig", "mcid", "campaign", "medium", "eid", "ebp", "ebd",
            "origin", "sid", "from", "lang", "tk", "vjs", "xkcb", "locale", "jsessionid", "sessionid", "page", "sort",
            "q", "query", "keyword", "keywords", "location"}


def is_tracking(name):
    name = name.lower()
    return name in TRACKING or name.startswith(("utm", "mc_", "trk", "_"))


# Words a fragment uses to point at a place in the page; a fragment made only of these (and short numbers) names no
# posting. Any other word may be the posting's own name (`#ios-developer`), and keeping it costs a duplicate page
# at worst, while dropping it merges every role of a one-page board into one.
SECTION_WORDS = {"apply", "now", "top", "content", "main", "detail", "details", "description", "job", "overview",
                 "section", "tab", "tabs", "skip", "to", "page", "form", "application", "requirements",
                 "responsibilities", "qualifications", "benefits", "about", "info", "summary", "share", "back",
                 "header", "footer", "menu", "nav", "navigation", "search", "results", "jobs", "careers", "openings",
                 "positions", "vacancies", "panel", "modal"}

# A job id after a jobs/careers path, on any site: a uuid (one optional segment may sit between, as in
# `jobs/<company>/<uuid>`) or a number of 7+ digits as a whole path segment. Shorter numbers are site-local counters
# that other sites reuse for other roles.
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
JOBS_PATH = r"/(?:jobs?|careers?|opportunities|positions?|openings?|postings?|vacancies|listing)/"


def posting_id(url):
    m = re.search(JOBS_PATH + r"(?:[^/?#]+/)?(" + UUID + ")", url, re.I) \
        or re.search(JOBS_PATH + r"(?:[^/?#]+/)*(\d{7,})(?:[/?#]|$)", url, re.I)
    return m.group(1).lower() if m else ""


def names_the_posting(route):
    """Whether a fragment (hash route, query cut) names the posting rather than pointing to a place in the page."""
    if not route or route.startswith(":~:"):
        return False
    tokens = [t for t in re.split(r"[^\w]+", route) if t]
    return any(t not in SECTION_WORDS and not (t.isdigit() and len(t) < 4) for t in tokens)


def link_key(url):
    """The part of a URL that identifies the posting."""
    if not url:
        return ""
    for pattern in (r"linkedin\.com/jobs/view/(?:[^/?#]*-)?(\d{6,})", r"lever\.co/[^/]+/([0-9a-f-]{36})",
                    r"greenhouse\.io/[^/]+/jobs/(\d+)", r"[?&]gh_jid=(\d+)", r"ashbyhq\.com/[^/]+/([0-9a-f-]{36})",
                    r"himalayas\.app/companies/([^/]+/jobs/[^/?#]+)", r"jobgether\.com/offer/([0-9a-f]+)",
                    r"smartrecruiters\.com/[^/]+/(\d+)", r"gupy\.io/(?:jobs|job)/([^/?#]+)",
                    r"myworkdayjobs\.com/.*?_(R)_?(-?\d+(?:-\d+)?)(?:[/?#]|$)", r"teamtailor\.com/jobs/(\d+)",
                    r"workable\.com/(?:[^/]+/)?j/([0-9A-Fa-f]{10})"):
        m = re.search(pattern, url)
        if m:
            return "".join(m.groups())
    url, _, fragment = url.partition("#")
    if posting_id(url):
        return posting_id(url)
    base, _, rest = url.partition("?")
    base = base.rstrip("/").lower()
    query = sorted((k.lower(), v.lower()) for k, v in parse_qsl(rest, keep_blank_values=True) if not is_tracking(k))
    # A single-page portal keeps the job after the hash (`#/jobs/33712895?jobtitle=…`): that part names the posting.
    # A word naming the role keeps its own key (`#ios-developer`); `#apply`, `#top`, `#:~:text=…` only point to a place.
    route = fragment.partition("?")[0].rstrip("/").lower()
    job = "#" + route if names_the_posting(route) else ""
    return base + ("?" + urlencode(query) if query else "") + job


LEGAL_SUFFIXES = {"corporation", "corp", "company", "co", "limited", "plc", "gmbh", "ag", "sa", "sas", "bv", "nv", "pte",
                  "pvt", "private", "llp", "lp", "incorporated", "holding", "holdings"}


def company_key(title, empresa=""):
    """The company without suffixes: 'Grupo Acme → …' -> 'acme', 'Beta Security → …' -> 'beta'.
    A title with no '→' (script cards) falls back to the card's own company name; no name at all gives ''."""
    company = title.split("→", 1)[0] if "→" in title else empresa
    company = re.sub(r"\(.*?\)", "", company.lower())
    for noise in ("grupo", "group", "inc", "ltda", "llc", "ltd", "com", "security", "tecnologia", "tech", "connect", "digital"):
        company = re.sub(rf"\b{noise}\b", "", company)
    # \w keeps non-latin letters: stripping them would turn every such name into the same empty key.
    words = re.sub(r"[\W_]+", " ", company).split()
    # Legal forms count only as the last words ("Parsons Corporation", "Solera Holdings, LLC"): inside a name they
    # may be part of it. A name made only of such words keeps them.
    while len(words) > 1 and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def role_key(title):
    """The role without the company: 'Acme → Dev iOS (Remote)' -> 'dev ios remote'. Requisition codes
    ('| REF#304707', '[Job-32308]', 'Req 1234') are dropped: a repost often adds or changes only that."""
    role = title.split("→", 1)[-1].lower()
    role = re.sub(r"\b(?:ref|req|job|id)\s*[#:-]?\s*\d+|\b\d{4,}\b", " ", role)
    return re.sub(r"[^a-z0-9]+", " ", role).strip()
