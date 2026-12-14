"""The keys that tell two postings apart, shared by the Notion scripts and the markdown known-link command:
the job id inside a link, the company without suffixes, the role without the company.
Standard library only."""
import re


def link_key(url):
    """The part of a URL that identifies the posting."""
    if not url:
        return ""
    for pattern in (r"linkedin\.com/jobs/view/(?:[^/?#]*-)?(\d{6,})", r"lever\.co/[^/]+/([0-9a-f-]{36})",
                    r"greenhouse\.io/[^/]+/jobs/(\d+)", r"[?&]gh_jid=(\d+)", r"ashbyhq\.com/[^/]+/([0-9a-f-]{36})",
                    r"himalayas\.app/companies/([^/]+/jobs/[^/?#]+)", r"jobgether\.com/offer/([0-9a-f]+)",
                    r"smartrecruiters\.com/[^/]+/(\d+)", r"gupy\.io/(?:jobs|job)/([^/?#]+)",
                    r"myworkdayjobs\.com/.*?_(R-?\d+(?:-\d+)?)(?:[/?#]|$)", r"teamtailor\.com/jobs/(\d+)",
                    r"workable\.com/(?:[^/]+/)?j/([0-9A-Fa-f]{10})"):
        m = re.search(pattern, url)
        if m:
            return m.group(1)
    return re.sub(r"[?#].*$", "", url).rstrip("/").lower()


def company_key(title, empresa=""):
    """The company without suffixes: 'Grupo Acme → …' -> 'acme', 'Beta Security → …' -> 'beta'.
    A title with no '→' (script cards) falls back to the card's own company name; no name at all gives ''."""
    company = title.split("→", 1)[0] if "→" in title else empresa
    company = re.sub(r"\(.*?\)", "", company.lower())
    for noise in ("grupo", "group", "inc", "ltda", "llc", "ltd", "com", "security", "tecnologia", "tech", "connect", "digital"):
        company = re.sub(rf"\b{noise}\b", "", company)
    # \w keeps non-latin letters: stripping them would turn every such name into the same empty key.
    return re.sub(r"[\W_]+", " ", company).strip()


def role_key(title):
    """The role without the company: 'Acme → Dev iOS (Remote)' -> 'dev ios remote'. Requisition codes
    ('| REF#304707', '[Job-32308]', 'Req 1234') are dropped: a repost often adds or changes only that."""
    role = title.split("→", 1)[-1].lower()
    role = re.sub(r"\b(?:ref|req|job|id)\s*[#:-]?\s*\d+|\b\d{4,}\b", " ", role)
    return re.sub(r"[^a-z0-9]+", " ", role).strip()
