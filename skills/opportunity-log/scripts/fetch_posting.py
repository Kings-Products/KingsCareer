#!/usr/bin/env python3
"""Fetch a job posting's original text from public endpoints, without a browser.

Usage:
  fetch_posting.py <posting-url> [--body-out FILE]
  fetch_posting.py --supports <posting-url>       (exit 0 = served without a browser, 2 = needs one)
  fetch_posting.py --post-date <linkedin-post-url> (the post's exact creation date, from its id)
  fetch_posting.py --wrap TEXT_FILE --title "<header>" --body-out FILE
  fetch_posting.py --unavailable [--unavailable-text "<callout text>"] --body-out FILE

Prints JSON: {source, title, location, posted_at, poster, emails, text}, and `company` (the employer, null when the
page shows none) and `closed` (no more applications taken) from the LinkedIn job page. `text` is the posting
body as Notion-flavored markdown (bold section titles, "- " bullets). Exit code 2 when the URL
belongs to no supported source: the caller falls back to reading the page in a browser.

When LinkedIn turns the request away (403, 429, 999) the JSON is {"url", "error": "refused"} (exit 2): ask it nothing
more.

--body-out writes the Notion job-description content, ready to paste: the text escaped, one
block per line, inside a synced block (Notion connector syntax: kings-general's notion-manage skill). --wrap does the same for text read elsewhere (a browser, a post);
--unavailable writes the "posting taken down" callout in its place, in the profile's wording when
--unavailable-text gives it.

Supported: Greenhouse (boards, and company pages that carry the job id as ?gh_jid= or at the end of the path), Lever, Ashby,
Gupy (job pages and the portal's /job/<base64> links), InHire, WordPress careers sites with the /wp-json/llm/v1/jobs/<slug> route, Phenom job pages, GitHub issues, Hacker News comments,
Comeet, Personio,
SmartRecruiters, Recruitee, Workday, Oracle Cloud HCM, Eightfold, JazzHR (applytojob.com), Himalayas, amazon.jobs, LinkedIn job pages (the logged-out jobs-guest endpoint) and
any page that embeds the posting as schema.org JSON-LD (Teamtailor and many careers sites). LinkedIn posts need a session and are
not supported.
"""

import base64
import datetime
import html
import json
import re
import subprocess
import sys

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


# LinkedIn sends a reader with no session to its login wall, which answers 200.
WALL = ("authwall", "uas/login", "checkpoint/challenge")
_refused = {}  # address -> the refusal it answered: several readers try one posting, and the site is asked once


def get(url, *headers):
    # curl uses the system trust store; python.org builds of Python often ship without one.
    extra = [arg for header in headers for arg in ("-H", header)]
    if url in _refused:
        raise _refused[url]
    try:
        result = subprocess.run(
            ["curl", "-sSfL", "--proto", "=http,https", "--proto-redir", "=http,https", "--max-time", "20",
             "-A", USER_AGENT, "-w", "%{stderr}%{url_effective}", *extra, url],
            capture_output=True,
            check=True,
        )
        landed = (getattr(result, "stderr", None) or b"").decode(errors="replace")
        if "linkedin.com/" in url and any(wall in landed for wall in WALL):
            raise subprocess.CalledProcessError(22, "curl", stderr=b"returned error: 999 (login wall)")
    except subprocess.CalledProcessError as error:
        if refusal(error):
            _refused[url] = error
        raise
    return result.stdout.decode("utf-8", errors="replace")


def bold(match):
    # Whitespace inside <b>…</b> moves outside the markers: Notion doesn't render "**A: **B".
    inner = re.sub(r"<[^>]+>", "", match.group(2))
    if not any(char.isalnum() for char in inner):
        return inner
    lead = " " if inner[0].isspace() else ""
    tail = " " if inner[-1].isspace() else ""
    return f"{lead}**{inner.strip()}**{tail}"


def to_markdown(markup):
    # Greenhouse double-encodes its content: one unescape yields tags, a second yields the text.
    text = html.unescape(html.unescape(markup)).replace("\xa0", " ")
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"<(h[1-6])[^>]*>(.*?)</\1>", lambda m: "\n" + bold(m) + "\n", text, flags=re.S)
    text = re.sub(r"<(strong|b)\b[^>]*>(.*?)</\1>", bold, text, flags=re.S)
    text = re.sub(r"<li[^>]*>", "- ", text)
    text = re.sub(r"</(p|li|h\d|div|ul|ol)>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in text.splitlines()]
    merged = []
    for line in (line for line in lines if line and line != "**"):
        # A <li> that wraps its text in another block leaves a bare "-": join it with the next line.
        if merged and merged[-1] == "-":
            merged[-1] = f"- {line}"
        else:
            merged.append(line)
    return "\n".join(merged)


def iso_from_ms(value):
    if not value:
        return None
    return datetime.datetime.fromtimestamp(value / 1000, datetime.timezone.utc).date().isoformat()


def greenhouse_boards(url):
    """Board names to try for a company page that carries a Greenhouse job id."""
    boards = []
    try:
        # The page embeds its board ("job_app?for=<board>", "boards.greenhouse.io/<board>"): the
        # board name often differs from the domain (navan.com -> tripactions).
        page = html.unescape(get(url))
        boards += re.findall(r"greenhouse\.io/embed/job_(?:app|board)[^\"']*?[?&]for=([\w-]+)", page)
        boards += re.findall(r"(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/(?!embed)([\w-]+)", page)
    except Exception:
        pass
    # The company is the label before the TLD: careers.example.com and www.example.com both work.
    host = re.search(r"https?://(?:[a-z0-9-]+\.)*?([a-z0-9-]+)\.[a-z]{2,}(?:\.[a-z]{2})?(?:/|$)", url)
    if host:
        boards.append(host.group(1))
    return list(dict.fromkeys(boards))


def greenhouse(url):
    match = re.search(r"greenhouse\.io/([^/]+)/jobs/(\d+)", url)
    if match:
        boards, job_id = [match.group(1)], match.group(2)
    else:
        # Company careers pages carry the Greenhouse job id as ?gh_jid=<id> or at the end of the path.
        tail = re.search(r"[?&]gh_jid=(\d+)", url) or re.search(r"/(\d{7,})/?(?:[?#]|$)", url)
        if not tail:
            return None
        job_id = tail.group(1)
        boards = greenhouse_boards(url)
    data = None
    for board in boards:
        try:
            data = json.loads(get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}"))
            break
        except Exception:
            continue
    if not data:
        return None
    text = to_markdown(data["content"])
    return {
        "source": "greenhouse",
        "title": data["title"],
        "location": data.get("location", {}).get("name"),
        "posted_at": (data.get("first_published") or "")[:10] or None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def lever(url):
    match = re.search(r"jobs\.(eu\.)?lever\.co/([^/]+)/([0-9a-f-]{36})", url)
    if not match:
        return None
    api = "api.eu.lever.co" if match.group(1) else "api.lever.co"
    data = json.loads(get(f"https://{api}/v0/postings/{match.group(2)}/{match.group(3)}"))
    parts = [to_markdown(data.get("description", ""))]
    parts += [f"**{item['text']}**\n{to_markdown(item['content'])}" for item in data.get("lists", [])]
    parts.append(to_markdown(data.get("additional", "")))
    text = "\n".join(part for part in parts if part)
    return {
        "source": "lever",
        "title": data["text"],
        "location": data.get("categories", {}).get("location"),
        "posted_at": iso_from_ms(data.get("createdAt")),
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def ashby(url):
    match = re.search(r"jobs\.ashbyhq\.com/([^/]+)/([0-9a-f-]{36})", url)
    if not match:
        return None
    board, job_id = match.groups()
    jobs = json.loads(get(f"https://api.ashbyhq.com/posting-api/job-board/{board}"))["jobs"]
    job = next((item for item in jobs if job_id in (item.get("id", "") + item.get("jobUrl", ""))), None)
    if not job:
        return None
    text = to_markdown(job.get("descriptionHtml", ""))
    return {
        "source": "ashby",
        "title": job["title"],
        "location": job.get("location"),
        "posted_at": (job.get("publishedAt") or "")[:10] or None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def linkedin_id(url):
    # The slug stops at "?": the tracking after it has hyphens and digits of its own.
    return re.search(r"linkedin\.com/jobs/view/(?:[^/?#]*-)?(\d+)", url) or re.search(r"currentJobId=(\d+)", url)


def linkedin_job(url):
    match = linkedin_id(url)
    if not match:
        return None
    page = get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{match.group(1)}")
    body = re.search(r"show-more-less-html__markup[^>]*>(.*?)</div>", page, re.S)
    if not body:
        return None
    title = re.search(r"top-card-layout__title[^>]*>(.*?)</h2>", page, re.S)
    location = re.search(r"topcard__flavor--bullet[^>]*>(.*?)</span>", page, re.S)
    # The employer links to its page; one without a page is a plain span.
    company = re.search(r"topcard__org-name-link[^>]*>(.*?)</a>", page, re.S) \
        or re.search(r'<span class="topcard__flavor\s*">(.*?)</span>', page, re.S)
    ago = re.search(r"posted-time-ago__text[^>]*>\s*(.*?)\s*<", page, re.S)
    poster = re.search(r"Direct message the job poster.*?href=\"(https://[a-z.]*linkedin\.com/in/[^\"?]+)", page, re.S)
    text = to_markdown(body.group(1))
    return {
        "source": "linkedin",
        "title": html.unescape(title.group(1)).strip() if title else None,
        "company": html.unescape(re.sub(r"<[^>]+>", "", company.group(1))).strip() or None if company else None,
        "location": html.unescape(location.group(1)).strip() if location else None,
        "posted_at": approximate_date(ago.group(1)) if ago else None,
        "poster": re.sub(r"https://[a-z]+\.linkedin", "https://www.linkedin", poster.group(1)) if poster else None,
        "emails": sorted(set(EMAIL.findall(text))),
        # LinkedIn keeps the page of a closed posting, text included, with this mark above the description.
        "closed": "closed-job" in page[:body.start()],
        "text": text,
    }


def gupy(url):
    # Links from the Gupy portal read /job/<base64 of {"jobId": …}>: turn them into /jobs/<id>.
    encoded = re.search(r"https://([\w-]+)\.gupy\.io/job/([A-Za-z0-9+/=_-]+)", url)
    if encoded:
        try:
            raw = encoded.group(2).replace("-", "+").replace("_", "/")
            job_id = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)))["jobId"]
            url = f"https://{encoded.group(1)}.gupy.io/jobs/{job_id}"
        except Exception:
            return None
    if not re.search(r"\.gupy\.io/jobs/\d+", url):
        return None
    page = get(url)
    data = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not data:
        return None
    job = json.loads(data.group(1))["props"]["pageProps"]["job"]
    sections = [
        ("", job.get("description")),
        ("Responsabilidades e atribuições", job.get("responsibilities")),
        ("Requisitos e qualificações", job.get("prerequisites")),
        ("Informações adicionais", job.get("relevantExperiences")),
    ]
    text = "\n".join(
        (f"**{title}**\n" if title else "") + to_markdown(body) for title, body in sections if body
    )
    place = ", ".join(part for part in (job.get("addressCity"), job.get("addressStateShortName")) if part)
    return {
        "source": "gupy",
        "title": job.get("name"),
        "location": place or job.get("workplaceType"),
        "posted_at": (job.get("publishedAt") or "")[:10] or None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def smartrecruiters(url):
    match = re.search(r"jobs\.smartrecruiters\.com/([^/]+)/(\d+)", url)
    if not match:
        return None
    company, job_id = match.groups()
    data = json.loads(get(f"https://api.smartrecruiters.com/v1/companies/{company}/postings/{job_id}"))
    sections = (data.get("jobAd") or {}).get("sections", {})
    parts = [
        (f"**{section['title']}**\n" if section.get("title") else "") + to_markdown(section.get("text", ""))
        for section in sections.values()
        if section.get("text")
    ]
    text = "\n".join(parts)
    location = data.get("location") or {}
    return {
        "source": "smartrecruiters",
        "title": data.get("name"),
        "location": ", ".join(part for part in (location.get("city"), location.get("country")) if part and part != "xx"),
        "posted_at": (data.get("releasedDate") or "")[:10] or None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def recruitee(url):
    match = re.search(r"https?://([^.]+)\.recruitee\.com/o/([^/?#]+)", url)
    if not match:
        return None
    company, slug = match.groups()
    offer = json.loads(get(f"https://{company}.recruitee.com/api/offers/{slug}"))["offer"]
    text = "\n".join(
        part
        for part in (to_markdown(offer.get("description", "")), to_markdown(offer.get("requirements", "")))
        if part
    )
    return {
        "source": "recruitee",
        "title": offer.get("title"),
        "location": offer.get("location"),
        "posted_at": (offer.get("published_at") or "")[:10] or None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def workday(url):
    match = re.search(r"https://([^./]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)/(?:job|details)/(.+?)/?$", url)
    if not match:
        return None
    tenant, pod, site, path = match.groups()
    data = json.loads(get(f"https://{tenant}.{pod}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/job/{path}"))
    job = data["jobPostingInfo"]
    text = to_markdown(job.get("jobDescription", ""))
    return {
        "source": "workday",
        "title": job.get("title"),
        "location": job.get("location"),
        "posted_at": job.get("startDate"),
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def oracle_hcm(url):
    match = re.search(r"https://([^/]+\.oraclecloud\.com)/hcmUI/CandidateExperience/[a-z-]+/sites/([^/]+)/job/(\d+)", url)
    if not match:
        return None
    host, site, job_id = match.groups()
    endpoint = (
        f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
        f'?expand=all&onlyData=true&finder=ById;Id="{job_id}",siteNumber={site}'
    )
    items = json.loads(get(endpoint)).get("items") or []
    if not items:
        return None  # an empty answer is not proof the posting is gone: the caller checks the page
    job = items[0]
    sections = [
        ("", job.get("ExternalDescriptionStr")),
        ("Responsibilities", job.get("ExternalResponsibilitiesStr")),
        ("Qualifications", job.get("ExternalQualificationsStr")),
    ]
    text = "\n".join((f"**{title}**\n" if title else "") + to_markdown(body) for title, body in sections if body)
    return {
        "source": "oracle-hcm",
        "title": job.get("Title"),
        "location": job.get("PrimaryLocation"),
        "posted_at": (job.get("ExternalPostedStartDate") or "")[:10] or None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def amazon_jobs(url):
    match = re.search(r"amazon\.jobs/[a-z-]+/jobs/(\d+)", url)
    if not match:
        return None
    jobs = json.loads(get(f"https://www.amazon.jobs/en/search.json?base_query={match.group(1)}")).get("jobs", [])
    job = next((item for item in jobs if item.get("id_icims") == match.group(1)), None)
    if not job:
        return None
    sections = [
        ("", job.get("description")),
        ("Basic qualifications", job.get("basic_qualifications")),
        ("Preferred qualifications", job.get("preferred_qualifications")),
    ]
    text = "\n".join((f"**{title}**\n" if title else "") + to_markdown(body) for title, body in sections if body)
    posted = None
    if job.get("posted_date"):
        posted = datetime.datetime.strptime(job["posted_date"], "%B %d, %Y").date().isoformat()
    return {
        "source": "amazon-jobs",
        "title": job.get("title"),
        "location": job.get("normalized_location") or job.get("location"),
        "posted_at": posted,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def comeet(url):
    if "comeet.com/jobs/" not in url:
        return None
    page = get(url)
    data = re.search(r"POSITION_DATA\s*=\s*(\{.*?\});\s*\n", page, re.S)
    if not data:
        return None
    job = json.loads(data.group(1))
    details = (job.get("custom_fields") or {}).get("details") or []
    text = "\n".join(
        (f"**{item['name']}**\n" if item.get("name") else "") + to_markdown(item.get("value") or "")
        for item in details
        if item.get("value")
    )
    place = job.get("location") or {}
    return {
        "source": "comeet",
        "title": job.get("name"),
        "location": ", ".join(part for part in (place.get("city"), place.get("country")) if part) or None,
        "posted_at": None,  # only the last update time is published
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def personio(url):
    match = re.search(r"https://([^./]+)\.jobs\.personio\.(?:com|de)/job/(\d+)", url)
    if not match:
        return None
    page = get(f"https://{match.group(1)}.jobs.personio.com/job/{match.group(2)}?language=en")
    # The page is server-rendered; each section is a jb-description-item with a title and rich text.
    items = re.findall(
        r'jb-description-item">\s*(?:<h2[^>]*>(.*?)</h2>)?\s*<div[^>]*rich-text-content[^>]*>(.*?)</div></div>',
        page,
        re.S,
    )
    if not items:
        return None
    text = "\n".join((f"**{html.unescape(title).strip()}**\n" if title else "") + to_markdown(body) for title, body in items)
    title = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    return {
        "source": "personio",
        "title": html.unescape(re.sub(r"<[^>]+>", "", title.group(1))).strip() if title else None,
        "location": None,
        "posted_at": None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def eightfold(url):
    match = re.search(r"https?://((?:[a-z0-9-]+\.)+[a-z]{2,})/careers/job/(\d+)", url)
    if not match:
        return None
    host, job_id = match.groups()
    # The tenant domain is the host without its subdomain: apply.starbucks.com -> starbucks.com
    domain = ".".join(host.split(".")[-2:])
    data = json.loads(get(f"https://{host}/api/apply/v2/jobs/{job_id}?domain={domain}"))
    text = to_markdown(data.get("job_description", ""))
    created = data.get("t_create")
    return {
        "source": "eightfold",
        "title": data.get("name"),
        "location": data.get("location"),
        "posted_at": datetime.datetime.fromtimestamp(created, datetime.timezone.utc).date().isoformat() if created else None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def jazzhr(url):
    if ".applytojob.com/apply/" not in url:
        return None
    page = get(url)
    body = re.search(r'id="job-description"[^>]*>(.*?)</div>', page, re.S)
    if not body:
        return None
    # The page title reads "<job> - <company> - Career Page".
    title = re.search(r'<meta property="og:title" content="([^"]*)"', page)
    name = re.sub(r"\s+-\s+[^-]+\s+-\s+Career Page$", "", html.unescape(title.group(1))).strip() if title else None
    text = to_markdown(body.group(1))
    return {
        "source": "jazzhr",
        "title": name,
        "location": None,
        "posted_at": None,  # the page does not publish a date
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def himalayas(url):
    match = re.search(r"himalayas\.app/companies/([^/]+)/jobs/([^/?#]+)", url)
    if not match:
        return None
    company, slug = match.groups()
    # The job pages sit behind a bot wall; the public search API returns the same posting with its text.
    words = re.sub(r"-?\d{6,}$", "", slug).replace("-", "+")
    for page in range(1, 6):
        data = json.loads(get(f"https://himalayas.app/jobs/api/search?q={words}&company={company}&page={page}"))
        job = next((item for item in data.get("jobs", []) if f"/jobs/{slug}" in item.get("applicationLink", "")), None)
        if job:
            text = to_markdown(job.get("description", ""))
            return {
                "source": "himalayas",
                "title": job.get("title"),
                "location": ", ".join(job.get("locationRestrictions") or []) or None,
                "posted_at": datetime.datetime.fromtimestamp(job["pubDate"], datetime.timezone.utc).date().isoformat() if job.get("pubDate") else None,
                "poster": None,
                "emails": sorted(set(EMAIL.findall(text))),
                "text": text,
            }
        if len(data.get("jobs", [])) < 20:
            break
    return None


def inhire(url):
    match = re.search(r"https://([\w-]+)\.inhire\.app/vagas/([0-9a-f-]{36})", url)
    if not match:
        return None
    tenant, job_id = match.groups()
    data = json.loads(get(f"https://api.inhire.app/job-posts/public/pages/{job_id}", f"X-Tenant: {tenant}"))
    text = to_markdown(data.get("description", ""))
    if not text:
        return None
    return {
        "source": "inhire",
        "title": (data.get("displayName") or "").strip() or None,
        "location": ", ".join(part for part in (data.get("workplaceType"), data.get("location")) if part) or None,
        "posted_at": (data.get("publishedAt") or "")[:10] or None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def wordpress_jobs(url):
    # WordPress careers sites that expose each posting at /wp-json/llm/v1/jobs/<slug>; a site
    # without that route answers 404 or HTML, which raises and lets the next reader try.
    match = re.search(r"^(https?://[^/]+)/(?:[a-z-]+/)?jobs/([^/?#]+)", url)
    if not match:
        return None
    data = json.loads(get(f"{match.group(1)}/wp-json/llm/v1/jobs/{match.group(2)}"))
    sections = data.get("sections") or []
    text = "\n".join(
        (f"**{part['heading']}**\n" if part.get("heading") else "") + (part.get("content") or "") for part in sections
    ).strip() or data.get("content") or ""
    if not text:
        return None
    return {
        "source": "wordpress-jobs",
        "title": data.get("title"),
        "location": data.get("location"),
        "posted_at": (data.get("date_published") or data.get("last_updated") or "")[:10] or None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def github_issue(url):
    # Community job boards kept as GitHub issues (one posting per issue).
    match = re.search(r"github\.com/([^/]+)/([^/]+)/issues/(\d+)", url)
    if not match:
        return None
    data = json.loads(get(f"https://api.github.com/repos/{match.group(1)}/{match.group(2)}/issues/{match.group(3)}"))
    text = (data.get("body") or "").strip()
    if not text or data.get("state") != "open":
        return None
    return {
        "source": "github-issue",
        "title": data.get("title"),
        "location": None,
        "posted_at": (data.get("created_at") or "")[:10] or None,
        "poster": (data.get("user") or {}).get("login"),
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def hacker_news(url):
    # A comment of the "Who is hiring" thread is the posting.
    match = re.search(r"news\.ycombinator\.com/item\?id=(\d+)", url)
    if not match:
        return None
    data = json.loads(get(f"https://hacker-news.firebaseio.com/v0/item/{match.group(1)}.json"))
    text = to_markdown((data or {}).get("text", ""))
    if not text or data.get("deleted") or data.get("dead"):
        return None
    first = text.splitlines()[0]
    return {
        "source": "hacker-news",
        "title": first[:120],
        "location": None,
        "posted_at": datetime.datetime.fromtimestamp(data["time"], datetime.timezone.utc).date().isoformat(),
        "poster": data.get("by"),
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def phenom(url):
    # Phenom careers sites embed the posting in the page as phApp.ddo (jobDetail.data.job): the job
    # page answers without a browser even when the apply link goes to a JS-only portal.
    if "/job/" not in url:
        return None
    page = get(url)
    match = re.search(r"phApp\.ddo\s*=\s*(\{.*?\});\s*phApp\.", page, re.S)
    if not match:
        return None
    job = ((json.loads(match.group(1)).get("jobDetail") or {}).get("data") or {}).get("job") or {}
    text = to_markdown(job.get("description") or "")
    if not text:
        return None
    return {
        "source": "phenom",
        "title": job.get("title"),
        "location": job.get("cityStateCountry") or job.get("location"),
        "posted_at": (job.get("postedDate") or "")[:10] or None,
        "poster": None,
        "emails": sorted(set(EMAIL.findall(text))),
        "text": text,
    }


def remotefirstjobs(url):
    if "remotefirstjobs.com/companies/" not in url:
        return None
    page = get(url)
    og = re.search(r'property="og:title" content="([^"]+)"', page)
    body = re.search(r'<article[^>]*class="[^"]*prose[^"]*"[^>]*>(.*?)</article>', page, re.S)
    if not og or not body:
        return None
    head = html.unescape(og.group(1))
    title, _, rest = head.rpartition(" at ")
    location = rest.split(" - ", 1)[1] if " - " in rest else None
    text = to_markdown(re.sub(r"<h2[^>]*>\s*Job Description\s*</h2>", "", body.group(1), count=1))
    return {"source": "remotefirstjobs", "title": title or head, "location": location, "posted_at": None,
            "poster": None, "emails": sorted(set(EMAIL.findall(text))), "text": text}


def hcltech(url):
    # SuccessFactors career site: the job link redirects to /job/<slug>/<id>-en_US/, rendered on the server.
    if "careers.hcltech.com/job/" not in url:
        return None
    page = get(url)
    title = re.search(r'itemprop="title"[^>]*>(.*?)<', page, re.S)
    body = re.search(r'itemprop="description"[^>]*>(.*?)</span>\s*</div>', page, re.S)
    if not title or not body:
        return None
    text = to_markdown(body.group(1))
    return {"source": "hcltech", "title": html.unescape(title.group(1)).strip(), "location": None,
            "posted_at": None, "poster": None, "emails": sorted(set(EMAIL.findall(text))), "text": text}


def linkedin_post_date(url):
    """A LinkedIn post or activity id carries its creation time in its top 41 bits (ms since epoch)."""
    match = re.search(r"(?:activity[:-]|share-|ugcPost-)(\d{18,20})", url)
    if not match:
        return None
    millis = int(match.group(1)) >> 22
    return datetime.datetime.fromtimestamp(millis / 1000, datetime.timezone.utc).date().isoformat()


def json_ld(url):
    # Many careers pages (Teamtailor and others) embed the posting as schema.org JSON-LD.
    return posting_data(get(url))


def posting_data(page):
    """The posting a page embeds as schema.org JSON-LD, or None."""
    for block in re.findall(r"<script[^>]*application/ld(?:\+|&#x2B;|&#43;)json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        posting = next((item for item in items if isinstance(item, dict) and item.get("@type") == "JobPosting"), None)
        if not posting or not posting.get("description"):
            continue
        text = to_markdown(posting["description"])
        places = posting.get("jobLocation") or []
        place = (places[0] if isinstance(places, list) and places else places or {}).get("address", {})
        location = ", ".join(
            part for part in (place.get("addressLocality"), place.get("addressCountry")) if isinstance(part, str)
        )
        return {
            "source": "json-ld",
            "title": html.unescape(posting.get("title", "")).strip() or None,
            "location": location or None,
            "posted_at": (posting.get("datePosted") or "")[:10] or None,
            "poster": None,
            "emails": sorted(set(EMAIL.findall(text))),
            "text": text,
        }
    return None


def approximate_date(relative):
    """Turns LinkedIn's '3 days ago' into a date; the result is approximate by nature."""
    match = re.match(r"(\d+)\s+(minute|hour|day|week|month)", relative)
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2)
    days = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30}[unit] * amount
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


NOTION_RESERVED = re.compile(r"([\\$\[\]<>{}|^~`])")
UNAVAILABLE_TEXT = "Posting closed — the original text is no longer available."


def notion_line(line):
    # Bold markers and "- " bullets are kept; every other reserved character is escaped.
    return NOTION_RESERVED.sub(r"\\\1", line)


def synced_block(title, text):
    lines = [f"#### **{notion_line(title)}**"] if title else []
    lines += [notion_line(line) for line in text.splitlines() if line.strip()]
    return synced(lines)


def synced(lines):
    # Blank lines keep each line its own block; without them the connector merges lines into one paragraph.
    return "<synced-block>\n" + "\n\n".join(lines) + "\n</synced-block>\n"


def fetchers(url):
    # A LinkedIn job has one anonymous page: when it refuses, no other reader asks LinkedIn again.
    return (linkedin_job,) if "linkedin.com/" in url and linkedin_id(url) else FETCHERS


def refusal(error):
    """Whether curl's failure is the site turning the request away."""
    said = getattr(error, "stderr", None) or b""
    return bool(re.search(rb"returned error: (401|403|429|999)\b", said))


def option(flag):
    if flag not in sys.argv:
        return None
    index = sys.argv.index(flag)
    return sys.argv[index + 1] if index + 1 < len(sys.argv) else None


def write_body(content):
    path = option("--body-out")
    if path:
        with open(path, "w") as body:
            body.write(content)


def main():
    _refused.clear()
    if "--post-date" in sys.argv:
        date = linkedin_post_date(option("--post-date") or "")
        print(date or "")
        sys.exit(0 if date else 2)
    if "--supports" in sys.argv:
        # Preflight for the caller, no tokens spent: exit 0 when some source serves this URL's text.
        target = option("--supports") or ""
        if "linkedin.com/posts/" in target or "linkedin.com/feed/" in target:
            sys.exit(2)
        for fetcher in fetchers(target):
            try:
                if fetcher(target):
                    sys.exit(0)
            except Exception:
                continue
        sys.exit(2)
    if "--unavailable" in sys.argv:
        text = option("--unavailable-text") or UNAVAILABLE_TEXT
        write_body(synced([f'<callout icon="🚫" color="gray_bg">\n{notion_line(text)}\n</callout>']))
        return
    if "--wrap" in sys.argv:
        with open(option("--wrap")) as source:
            write_body(synced_block(option("--title"), source.read()))
        return
    if len(sys.argv) < 2 or sys.argv[1].startswith("--"):
        sys.exit("usage: fetch_posting.py <posting-url> [--body-out FILE]")
    url = sys.argv[1]
    for fetcher in fetchers(url):
        try:
            result = fetcher(url)
        except Exception as error:  # a dead posting or a changed endpoint: try the next source
            detail = (getattr(error, "stderr", None) or b"").decode(errors="replace").strip()  # curl says the HTTP status
            print(f"{fetcher.__name__}: {error} {detail}".rstrip(), file=sys.stderr)
            if fetcher is linkedin_job and refusal(error):
                print(json.dumps({"url": url, "error": "refused"}))
                sys.exit(2)
            continue
        if result:
            result["url"] = url
            header = " — ".join(part.strip() for part in (result["title"], result["location"]) if part)
            write_body(synced_block(header, result["text"]))
            print(json.dumps(result, ensure_ascii=False, indent=1))
            return
    print(json.dumps({"url": url, "error": "unsupported source"}))
    sys.exit(2)


FETCHERS = (lever, ashby, linkedin_job, gupy, inhire, wordpress_jobs, github_issue, hacker_news, comeet, personio, smartrecruiters,
            recruitee, workday, oracle_hcm, amazon_jobs, himalayas, jazzhr, eightfold, greenhouse, phenom, remotefirstjobs, hcltech, json_ld)


if __name__ == "__main__":
    main()
