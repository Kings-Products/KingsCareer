"""The keys that tell two postings apart, shared by the Notion scripts and the markdown known-link command:
the job id inside a link, the company without suffixes, the role without the company.
Standard library only."""
import base64
import json
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit


# Query parameters that only say where a click came from, the session, or how a list was shown (language, page,
# sort, search words): none of them picks the posting. Any other parameter may be what identifies the
# posting (`?id=`, `?jk=`, `?currentJobId=`), so it stays in the key: a duplicate page costs less than a lost role.
TRACKING = {"trk", "trkemail", "trackingid", "tracking", "gh_src", "src", "source", "ref", "referrer", "refid", "fbclid",
            "gclid", "msclkid", "lipi", "midtoken", "midsig", "mcid", "campaign", "medium", "eid", "ebp", "ebd",
            "origin", "sid", "from", "lang", "tk", "vjs", "xkcb", "locale", "jsessionid", "sessionid", "page", "sort",
            "q", "query", "keyword", "keywords", "location"}
# Words before "architect" (or after "arquiteto de") that make it software, not buildings.
_SOFTWARE = (r"(?:software|solutions?|systems?|enterprise|cloud|data|application|security|platform|infrastructure|"
             r"network|devops|technical|it|web|java|ios|android|mobile|back[- ]?end|front[- ]?end|full[- ]?stack)")
_SOFTWARE_PT = r"(?:software|solu[çc][õo]es|sistemas|dados|cloud|nuvem|ti|ios|android|mobile)"
# A title of the developer ladder, where "staff", "principal", "lead" or "architect" is a level and not the job.
DEVELOPER = re.compile(
    r"\b(?:engineer|developer|programmer|sde|sre|devops|dev|engenheir[oa]|desenvolvedora?|desarrolladora?|ingenier[oa]|"
    r"d[ée]veloppeu(?:r|se)|software|ios|android|technical staff)\b|"
    r"\b(?:tech|technical|team|squad|chapter|engineering|mobile|back[- ]?end|"
    r"front[- ]?end|full[- ]?stack)\s+lead\b|"
    rf"\b{_SOFTWARE}\s+(?:architect|arquitet[oa])\b|\barquitet[oa]\s+(?:de\s+)?{_SOFTWARE_PT}\b", re.I)
RUNGS = {"lead", "staff", "principal"}
WORKDAY = re.compile(r"\b(?:(?!wd\d+\.)([\w-]+)(?:\.wd\d+)?\.myworkdayjobs\.com|myworkdaysite\.com/(?:[\w-]{2,7}/)?recruiting/([\w-]+))/", re.I)
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


def is_tracking(name):
    name = name.lower()
    return name in TRACKING or name.startswith(("utm", "mc_", "trk", "_"))


def workday_key(url):
    """`employer/number` of a Workday job, "" when the address has no number. The site's name, the city and a language
    (`/en-US/`) change between two links of one job, and two employers may use the same number. The number is all
    that follows the first underscore after the title: it may have underscores itself (`R_2026_001`)."""
    host = WORKDAY.search(url)
    if not host:
        return ""
    parts = re.split(r"[?#]", url[host.end():])[0].lower().split("/")
    start = next((n for n, part in enumerate(parts) if part in ("job", "details")), None)
    if start is None:
        return ""
    parts = [part for part in parts[start + 1:] if part]
    if "apply" in parts:
        parts = parts[:parts.index("apply")]
    number = parts[-1].partition("_")[2] if parts else ""
    if not re.search(r"\d{3}", number) or re.fullmatch(r"(?:19|20)\d\d", number):
        return ""
    return f"{(host.group(1) or host.group(2)).lower()}/{number}"


def gupy_portal_key(url):
    """The job id of a Gupy portal link (`/job/<base64 of {"jobId": …, "source": …}>`), "" when it has none: the text
    changes with the source, and the company's own address is `/jobs/<id>`."""
    found = re.search(r"gupy\.io/job/([A-Za-z0-9+/=_%-]+)", url)
    if not found:
        return ""
    raw = unquote(found.group(1)).rstrip("/=").replace("-", "+").replace("_", "/")
    try:
        job = str(json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)))["jobId"])
    except (ValueError, KeyError, TypeError):
        return ""
    return job if job.isdigit() else ""


def link_key(url):
    """The part of a URL that identifies the posting."""
    if not url:
        return ""
    own = workday_key(url) or gupy_portal_key(url)
    if own:
        return own
    for pattern in (r"linkedin\.com/jobs/view/(?:[^/?#]*-)?(\d{6,})", r"lever\.co/[^/]+/([0-9a-f-]{36})",
                    r"greenhouse\.io/[^/]+/jobs/(\d+)", r"[?&]gh_jid=(\d+)", r"ashbyhq\.com/[^/]+/([0-9a-f-]{36})",
                    r"himalayas\.app/companies/([^/]+/jobs/[^/?#]+)", r"jobgether\.com/offer/([0-9a-f]+)",
                    r"smartrecruiters\.com/[^/]+/(\d+)", r"gupy\.io/(?:jobs|job)/([^/?#]+)",
                    r"teamtailor\.com/jobs/(\d+)",
                    r"workable\.com/(?:[^/]+/)?j/([0-9A-Fa-f]{10})", rf"inhire\.app/vagas/({UUID})"):
        m = re.search(pattern, url)
        if m:
            return m.group(1)
    url, _, fragment = url.partition("#")
    base, _, rest = url.partition("?")
    base = base.rstrip("/").lower()
    query = sorted((k.lower(), v.lower()) for k, v in parse_qsl(rest, keep_blank_values=True) if not is_tracking(k))
    # A single-page portal keeps the job after the hash (`#/jobs/33712895?jobtitle=…`): that part names the posting.
    # Any other fragment (`#apply`, `#:~:text=…`) only points to a place in the page.
    route = fragment.partition("?")[0].rstrip("/").lower()
    job = "#" + route if re.search(r"\d{4,}", route) and not route.startswith(":~:") else ""
    # The employer's own site often keeps the job's code from its hiring system: acme.com/careers/<uuid> is
    # jobs.ashbyhq.com/Acme/<uuid>. Only a code that ends the address, with nothing else picking the job: before a
    # title, a number or a parameter it may be the company's or the board's code, shared by every job there.
    code = re.search(rf"/({UUID})(?:/(?:apply|application))?$", base)
    if code and not query and not job:
        return code.group(1)
    return base + ("?" + urlencode(query) if query else "") + job


def company_key(title, empresa=""):
    """The company without suffixes: 'Grupo Acme → …' -> 'acme', 'Beta Security Pvt Ltd → …' -> 'beta'.
    A title with no '→' (script cards) falls back to the card's own company name; no name at all gives ''.
    A name made only of suffixes ('Digital Security Group') is kept whole."""
    company = title.split("→", 1)[0] if "→" in title else empresa
    company = name = re.sub(r"\(.*?\)", "", company.lower())
    company = re.sub(r"\b(?:private|pvt)\b\.?(?=\s+(?:limited|ltd)\b)", "", company)
    for noise in ("grupo", "group", "inc", "ltda", "llc", "ltd", "limited", "pvt", "corp", "corporation", "com", "security", "tecnologia", "tech", "connect", "digital"):
        company = re.sub(rf"\b{noise}\b", "", company)
    # \w keeps non-latin letters: stripping them would turn every such name into the same empty key.
    company, name = (re.sub(r"[\W_]+", " ", text).strip() for text in (company, name))
    return name if company in ("", "the") else company


LIST = re.compile(r"^(/[a-z]{2}(-[a-z]{2})?)?(/(careers?|jobs?|vagas|carreiras?|vacancies|join-us|open-positions))*/?$", re.I)


def is_list(url):
    """A home page or a whole careers list: nothing in the address says which job."""
    parts = urlsplit(url)
    return not parts.query and not parts.fragment and bool(LIST.search(parts.path))


def role_key(title):
    """The role without the company: 'Acme → Dev iOS (Remote)' -> 'dev ios remote'. Requisition codes
    ('| REF#304707', '[Job-32308]', 'Req 1234') are dropped: a repost often adds or changes only that."""
    role = title.split("→", 1)[-1].lower()
    role = re.sub(r"\b(?:ref|req|job|id)\s*[#:-]?\s*\d+|\b\d{4,}\b", " ", role)
    return re.sub(r"[^a-z0-9]+", " ", role).strip()


def same_job(link, title, other_title):
    """Whether two records with this one link are one job. An address that is a whole careers page (or a spot in it,
    `/careers#ios`) is shared by every job of the company, so there the role has to be the same too."""
    page = (link or "").split("#")[0]
    return not is_list(page) or role_key(title) == role_key(other_title)
