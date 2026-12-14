#!/usr/bin/env python3
"""Periodic status check of the open opportunities: is each posting still open? No model, no browser.

  status_check.py export [--pipeline notion|markdown] [--file pipeline.md] --out pages.json
  status_check.py check pages.json --out results.jsonl [--only TEXT] [--workers 4] [--expire-after 21]
                                                       [--phrases FILE]
  status_check.py apply results.jsonl [--pipeline notion|markdown] [--yes]
  status_check.py report results.jsonl

  export   The records to check. Notion: the Opportunities pages whose Status is Active or Not checked.
           Markdown: the rows of pipeline.md's Opportunities table whose Status is `open`. A closed or expired
           record is never exported, so it is never touched.
  check    One verdict per record, written as it is decided (a second run skips the records already in the file):
             open        the posting answers with its content, or the ATS's API lists it
             closed      positive evidence only: an HTTP 404/410 from the posting or its ATS API, a "no longer
                         accepting applications" phrase in its text, a redirect from a deep link to a list page
             expired     a record that is only a LinkedIn post (no posting link), 21+ days after it was posted
             unverified  anything else: a login wall, a challenge page, a 403/429, an empty shell. Never a
                         reason to close, and never worked around
  apply    Notion: writes Status and Checked on, and only when `--yes` is given (without it, it prints what it
           would write). It re-reads each page first and never touches a page that is Closed or Expired now: **a
           closed record is never reopened here**. Markdown: writes nothing (the pipeline's only writer is
           `pipeline-keeper`); it prints the `pipeline-keeper` calls (`EVENT: status`) to make.
  report   The markdown summary, its first line `Summary: <n> checked · <x> closed · <y> unconfirmed`.

Notion names (properties, options) come from `notion_schema.py`, so a profile with its own names works.
LinkedIn: with the pause file set for today (`lib/linkedin_pause.py`) its links are left unverified; after
three refusals in a row the script stops asking LinkedIn and writes the pause.
Python 3.9+, standard library only (`curl` for the requests, `ntn` for Notion).
"""
import argparse
import collections
import datetime
import itertools
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
for folder in (os.path.join(HERE, "..", "..", "job-sweep", "scripts", "notion"),
               os.path.join(HERE, "..", "..", "job-sweep", "scripts"), os.path.join(HERE, "..", "..", "..", "lib")):
    if folder not in sys.path:
        sys.path.append(folder)
import linkedin_pause  # noqa: E402
from career_profile_path import profile_dir  # noqa: E402

UA = "Mozilla/5.0 (compatible; kings-career-status-check)"
CLOSED_PHRASES = [
    "no longer accepting", "position has been filled", "job has expired", "this job has expired",
    "posting has expired", "listing has expired", "has expired", "no longer available", "no longer open",
    "this job is no longer", "job posting is no longer", "position is no longer", "role is no longer",
    "has been closed", "this job is closed", "job is closed", "applications closed", "applications are closed",
    "not accepting applications", "no longer active", "job not found", "position not found",
    "posting not found", "no longer hiring", "this position has been", "job listing is no longer",
    "job has been removed", "posting has been removed", "no longer posted", "page you are looking for"]
# Too general to close a record on their own (a cookie notice, a related job): they count only when the page no
# longer shows the role's title.
GENERIC_PHRASES = {"has expired", "no longer available", "no longer open", "no longer active", "page you are looking for"}
CHALLENGE = ["just a moment", "cf-chl", "attention required", "enable javascript and cookies", "captcha",
             "access denied", "verify you are human", "checking your browser"]
STOP_WORDS = set("the and for with senior sr jr lead staff principal engineer developer software mobile remote "
                 "full time of a an at in".split())
POST_ONLY = re.compile(r"linkedin\.com/(?:posts/|feed/update/|pulse/)", re.I)
THROTTLE = {"linkedin": 2.0}
_next, _lock = {}, threading.Lock()
linkedin_refusals = [0]


# ---------------------------------------------------------------- network

def throttle(host):
    gap = THROTTLE.get("linkedin" if "linkedin" in host else host, 1.0)
    with _lock:
        at = max(time.time(), _next.get(host, 0))
        _next[host] = at + gap
    if at > time.time():
        time.sleep(at - time.time())


def fetch(url, host=None, tries=2, headers=()):
    """(HTTP status or 0, final URL, body text) through curl, the system trust store; a refusal is a status."""
    host = host or urllib.parse.urlparse(url).netloc
    for attempt in range(tries):
        throttle(host)
        extra = [arg for h in headers for arg in ("-H", h)]
        run = subprocess.run(["curl", "-sL", "--max-time", "20", "-A", UA, "-H", "Accept-Language: en-US,en;q=0.9", *extra,
                              "-w", "\n%{http_code} %{url_effective}", url], capture_output=True)
        body, _, tail = run.stdout.decode("utf-8", "replace").rpartition("\n")
        code, _, final = tail.partition(" ")
        status = int(code) if code.isdigit() else 0
        if (status in (0, 429) or status >= 500) and attempt == 0:
            time.sleep(5)
            continue
        return status, final or url, body[:2_500_000]
    return 0, url, ""


def text_of(html_text):
    html_text = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", "", html_text)
    html_text = re.sub(r"(?s)<[^>]+>", " ", html_text)
    import html as html_lib
    return re.sub(r"\s+", " ", html_lib.unescape(html_text)).lower()


# ---------------------------------------------------------------- one verdict per record

def role_of(title):
    return title.split("→", 1)[1].strip() if "→" in title else title


def title_in(title, text):
    role = role_of(title).lower()
    if role in text:
        return True
    words = [w for w in re.findall(r"[a-z0-9+#.]{3,}", role) if w not in STOP_WORDS] or re.findall(r"[a-z0-9]{3,}", role)
    return bool(words) and sum(w in text for w in words) / len(words) >= 0.7


def api_verdict(status, name):
    if status == 200:
        return "open", f"{name} API 200"
    if status in (404, 410):
        return "closed", f"{name} API {status}"
    return "unverified", f"{name} API HTTP {status}"


def by_api(host, segs, query, get):
    """The ATS's public API answer for a deep link, or None when the host has no such API here."""
    if host.endswith("greenhouse.io") and not host.startswith("boards-api") and len(segs) >= 3 and segs[1] == "jobs":
        return api_verdict(get(f"https://boards-api.greenhouse.io/v1/boards/{segs[0]}/jobs/{segs[2]}")[0], "Greenhouse")
    if host.endswith("lever.co") and len(segs) >= 2:
        # The EU region has its own API host: asking the standard one about an EU posting answers 404 for a live job.
        api = "api.eu.lever.co" if host.endswith(".eu.lever.co") else "api.lever.co"
        return api_verdict(get(f"https://{api}/v0/postings/{segs[0]}/{segs[1]}")[0], "Lever")
    if host == "apply.workable.com" and len(segs) >= 3 and segs[1] == "j":
        return api_verdict(get(f"https://apply.workable.com/api/v2/accounts/{segs[0]}/jobs/{segs[2]}")[0], "Workable")
    if host == "jobs.smartrecruiters.com" and len(segs) >= 2 and re.match(r"\d+", segs[1]):
        posting_id = re.match(r"\d+", segs[1]).group(0)
        status, _, body = get(f"https://api.smartrecruiters.com/v1/companies/{segs[0]}/postings/{posting_id}")
        if status == 200:
            try:
                data = json.loads(body)
                if data.get("active") is False or str(data.get("status", "")).upper() in ("CLOSED", "INTERNAL"):
                    return "closed", f"SmartRecruiters API: active={data.get('active')} status={data.get('status')}"
            except ValueError:
                pass
        return api_verdict(status, "SmartRecruiters")
    if host == "jobs.ashbyhq.com" and len(segs) >= 2:
        status, _, body = get("https://api.ashbyhq.com/posting-api/job-board/" + urllib.parse.quote(segs[0]))
        try:
            jobs = json.loads(body).get("jobs", []) if status == 200 else None
        except ValueError:
            jobs = None
        if jobs is None:
            return "unverified", f"Ashby board API HTTP {status}"
        wanted = segs[1].lower()
        for job in jobs:
            if str(job.get("id", "")).lower() == wanted or wanted in str(job.get("jobUrl", "")).lower():
                return ("open", "Ashby board lists it") if job.get("isListed", True) else ("closed", "Ashby: isListed false")
        return "closed", f"Ashby board has {len(jobs)} postings, this one is absent"
    if host.endswith("myworkdaysite.com") and "recruiting" in segs and "job" in segs:
        i = segs.index("recruiting")
        if len(segs) > i + 3:
            rest = "/".join(segs[segs.index("job"):])
            status, _, body = get(f"https://{host}/wday/cxs/{segs[i + 1]}/{segs[i + 2]}/{rest}")
            if status == 404:
                return "closed", "Workday API 404"
            if status == 200 and '"jobPostingInfo"' in body:
                return "open", "Workday API 200"
    if host.endswith(".gupy.io") and len(segs) >= 2 and segs[0] == "jobs" and segs[1].isdigit():
        # A Gupy job page that no longer exists redirects to the candidate sign-in: no evidence either way. The
        # board's own list can only confirm a job is still published.
        _, _, page = get(f"https://{host}/")
        found = re.search(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
        try:
            ids = {str(j.get("id")) for j in json.loads(found.group(1))["props"]["pageProps"].get("jobs") or []} if found else None
        except (ValueError, KeyError, AttributeError):
            ids = None
        if ids and segs[1] in ids:
            return "open", "Gupy board lists it"
        return "unverified", "not on the Gupy board's list (its job page redirects to sign-in, which proves nothing)"
    if host.endswith(".inhire.app") and len(segs) >= 2 and segs[0] == "vagas":
        _, _, body = get("https://api.inhire.app/job-posts/public/pages", headers=["X-Tenant: " + host.split(".")[0]])
        try:
            ids = {j.get("jobId") for j in json.loads(body).get("jobsPage") or []}
        except (ValueError, AttributeError):
            ids = None
        if ids and segs[1] in ids:
            return "open", "InHire board lists it"
        return "unverified", "not on the InHire board's list"
    if host.endswith("myworkdayjobs.com"):
        parts = [s for s in segs if not re.fullmatch(r"[a-z]{2}-[A-Z]{2}", s)]
        if "job" in parts and parts[0] != "job":
            rest = "/".join(parts[parts.index("job"):])
            status, _, body = get(f"https://{host}/wday/cxs/{host.split('.')[0]}/{parts[0]}/{rest}")
            if status == 404:
                return "closed", "Workday API 404"
            if status == 200 and '"jobPostingInfo"' in body:
                return "open", "Workday API 200"
    if host.endswith("oraclecloud.com"):
        path = "/" + "/".join(segs)
        job, site = re.search(r"/job/(\d+)", path), re.search(r"/sites/([^/]+)", path)
        if job and site:
            url = (f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all"
                   f"&finder=ById;Id=\"{job.group(1)}\",siteNumber={site.group(1)}")
            status, _, body = get(url)
            try:
                items = json.loads(body).get("items") if status == 200 else None
            except ValueError:
                items = None
            if items is not None:
                return ("open", "Oracle requisition API returns it") if items else ("closed", "Oracle requisition API: no such requisition")
    return None


def by_page(record, url, get, phrases):
    status, final, body = get(url)
    if status == 0:
        return "unverified", "request failed"
    if status in (404, 410):
        return "closed", f"HTTP {status}"
    if status in (401, 403, 429, 999) or status >= 500:
        return "unverified", f"HTTP {status} (refused or unavailable)"
    text = text_of(body)
    if any(c in text[:3000] for c in CHALLENGE) and len(text) < 4000:
        return "unverified", "challenge page"
    title_there = title_in(record["title"], text)
    for phrase in phrases:
        at = text.find(phrase)
        if at >= 0 and not (phrase in GENERIC_PHRASES and title_there):
            return "closed", f"closed phrase '{phrase}': ...{text[max(0, at - 60):at + 80]}..."
    old, new = urllib.parse.urlparse(url), urllib.parse.urlparse(final)
    if any(w in new.path.lower() for w in ("login", "signin", "authwall")):
        return "unverified", "login wall"
    old_parts, new_parts = [p for p in old.path.split("/") if p], [p for p in new.path.split("/") if p]
    ids = re.findall(r"[0-9a-f]{8}-[0-9a-f-]{27}|\d{5,}|[A-Za-z0-9]{8,}", old.path)
    if (final.rstrip("/") != url.rstrip("/") and len(old_parts) >= 2 and len(new_parts) <= 1
            and not any(i in final for i in ids[-1:]) and "linkedin" not in new.netloc):
        return "closed", f"redirected to a list page: {final}"
    if "linkedin.com" in new.netloc and re.search(r"/(?:posts|feed|in)/", final):
        return "unverified", "redirects to a LinkedIn post or profile"
    if title_there:
        return "open", f"HTTP {status}, title found in the page"
    return "unverified", f"HTTP {status}, title not in the page text (a script-rendered page, or other content)"


def linkedin_verdict(link):
    found = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)", urllib.parse.urlparse(link).path)
    if not found:
        return "unverified", "a LinkedIn link that is not a job view"
    if linkedin_pause.read(linkedin_pause.pause_path()):
        return "unverified", "LinkedIn is paused today (pause file)"
    if linkedin_refusals[0] >= 3:
        return "unverified", "LinkedIn refused three times: stopped asking"
    status, _, body = fetch("https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/" + found.group(1), host="linkedin", tries=1)
    if status in (401, 403, 429, 999):
        linkedin_refusals[0] += 1
        if linkedin_refusals[0] >= 3:
            linkedin_pause.write(linkedin_pause.pause_path(), f"The guest job API refused three times (HTTP {status}) during a status check")
        return "unverified", f"LinkedIn HTTP {status}"
    linkedin_refusals[0] = 0
    if status in (404, 410):
        return "closed", f"LinkedIn guest API HTTP {status}"
    if status != 200:
        return "unverified", f"LinkedIn HTTP {status}"
    low = body.lower()
    for marker in ("no longer accepting applications", "closed-job"):
        if marker in low:
            return "closed", f"LinkedIn page marker '{marker}'"
    has_title = "top-card-layout__title" in low or "topcard__title" in low
    if has_title and "apply-button" in low:
        return "open", "LinkedIn page with title and Apply button, no closed marker"
    return ("closed", "LinkedIn page with a title but no Apply button") if has_title else ("unverified", "LinkedIn page without title markers")


def verdict(record, phrases=CLOSED_PHRASES, get=None, today=None, expire_after=21):
    """(verdict, evidence) of one record: {"title", "link", "post", "created"}."""
    get = get or fetch
    today = today or datetime.date.today()
    link, post = record.get("link") or "", record.get("post") or ""
    if not link or POST_ONLY.search(link):
        posted = record.get("created") or ""
        if (post or link) and posted:
            days = (today - datetime.date.fromisoformat(posted[:10])).days
            if days >= expire_after:
                return "expired", f"only a LinkedIn post, posted {days} days ago"
        return "unverified", "only a LinkedIn post" if (post or link) else "no link and no post"
    parsed = urllib.parse.urlparse(link)
    host, segs = parsed.netloc.lower(), [s for s in urllib.parse.unquote(parsed.path).split("/") if s]
    if "linkedin.com" in host:
        return linkedin_verdict(link)
    api = by_api(host, segs, parsed.query, get)
    if api and api[0] != "unverified":
        return api
    return by_page(record, link, get, phrases)


# ---------------------------------------------------------------- records: Notion and markdown

def notion_db():
    import career_profile
    return career_profile.schema("opportunities"), career_profile


def export_notion():
    from notion_api import api
    db, profile = notion_db()
    status_key = "status"
    name, kind = db.name(status_key), db.kind(status_key)
    wanted = [db.option(status_key, "active"), db.option(status_key, "not-checked")]
    flt = {"or": [{"property": name, kind: {"equals": option}} for option in wanted]}
    rows, cursor = [], None
    while True:
        data = api(f"/v1/data_sources/{profile.data_source('opportunities')}/query", "POST",
                   {"page_size": 100, "filter": flt, **({"start_cursor": cursor} if cursor else {})})
        for page in data["results"]:
            props = page["properties"]
            rows.append({"id": page["id"], "title": db.get(props, "title"), "link": db.get(props, "link"),
                         "post": db.get(props, "post", required=False), "created": db.get(props, "posted_on", required=False),
                         "status": db.option_key(status_key, db.get(props, status_key))})
        if not data.get("has_more"):
            return rows
        cursor = data["next_cursor"]


def markdown_rows(text):
    """(row index, {column: cell}) of the Opportunities table rows whose Status is `open`, with the file's lines."""
    from known_links import cells
    lines, header, in_table, out = text.split("\n"), None, False, []
    for i, line in enumerate(lines):
        if line.startswith("#"):
            in_table = line.lstrip("#").strip().lower().startswith("opportunities")
            header = None
        elif in_table and line.lstrip().startswith("|"):
            row = cells(line)
            if header is None:
                header = [c.lower() for c in row]
            elif not all(re.fullmatch(r":?-+:?", c) for c in row if c):
                named = dict(zip(header, row))
                if named.get("status", "").strip().lower() == "open":
                    out.append((i, named))
    return out


def export_markdown(path):
    with open(path, encoding="utf-8") as f:
        rows = markdown_rows(f.read())
    records = []
    for _, named in rows:
        link = (re.search(r"https?://[^\s|)>\]]+", named.get("link", "")) or [""])[0]
        company, role = named.get("company", ""), named.get("role", "")
        records.append({"id": link or f"{company} | {role}", "title": f"{company} → {role}" if company else role,
                        "link": link, "post": "", "created": _iso(named.get("found", "")), "status": "active"})
    return records


def _iso(text):
    found = re.search(r"\d{4}-\d{2}-\d{2}", text or "")
    return found.group(0) if found else ""


# ---------------------------------------------------------------- commands

def cmd_export(args):
    rows = export_markdown(args.file or os.path.join(profile_dir(), "pipeline.md")) \
        if args.pipeline == "markdown" else export_notion()
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print(f"{len(rows)} records to check -> {args.out}")


def cmd_check(args):
    with open(args.pages, encoding="utf-8") as f:
        rows = json.load(f)
    done = set()
    if os.path.exists(args.out):
        with open(args.out, encoding="utf-8") as f:
            for line in f:
                try:
                    done.add(json.loads(line)["id"])
                except (ValueError, KeyError):
                    pass
    phrases = list(CLOSED_PHRASES)
    if args.phrases:
        with open(args.phrases, encoding="utf-8") as f:
            phrases += [p.strip().lower() for p in f if p.strip()]
    todo = [r for r in rows if r["id"] not in done and (not args.only or args.only in (r.get("link") or ""))]
    by_host = collections.defaultdict(list)
    for r in todo:  # interleave hosts so the per-host pause does not serialise the workers
        by_host[urllib.parse.urlparse(r.get("link") or "").netloc].append(r)
    order = [r for r in itertools.chain.from_iterable(itertools.zip_longest(*by_host.values())) if r]
    write = threading.Lock()

    def work(record):
        try:
            found, evidence = verdict(record, phrases, expire_after=args.expire_after)
        except Exception as error:  # one broken record never stops the run
            found, evidence = "unverified", "script error " + repr(error)[:150]
        line = json.dumps({**record, "verdict": found, "evidence": evidence}, ensure_ascii=False)
        with write, open(args.out, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(work, order))
    print(f"{len(order)} checked -> {args.out}")


def read_results(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def transition(record):
    """The status a verdict calls for, or None. Only records that were Active or Not checked move; a closed or
    expired one never does, and no verdict ever writes `active` over it."""
    before = record.get("status")
    if before not in ("active", "not-checked"):
        return None
    return {"closed": "closed", "expired": "expired", "open": "active"}.get(record["verdict"])


def cmd_apply(args):
    records = read_results(args.results)
    today = datetime.date.today().isoformat()
    if args.pipeline == "markdown":
        calls = [{"EVENT": "status", "TABLE": "opportunities", "KEY": r["link"] or r["id"], "STATUS": "closed",
                  "NOTE": f"{r['verdict']} {today}: {r['evidence']}"[:200]}
                 for r in records if transition(r) in ("closed", "expired")]
        print(json.dumps(calls, ensure_ascii=False, indent=1))
        print(f"{len(calls)} `pipeline-keeper` calls to make; nothing was written", file=sys.stderr)
        return
    from notion_api import api
    db, _ = notion_db()
    wrote = 0
    for r in records:
        target = transition(r)
        if not target:
            continue
        if not args.yes:
            print(f"would set {r['id']} {r['status']} -> {target}: {r['title']}")
            continue
        page = api(f"/v1/pages/{r['id']}")
        now = db.option_key("status", db.get(page["properties"], "status"))
        if now in ("closed", "expired"):
            print(f"skipped {r['id']}: it is {now} now, never reopened")
            continue
        props = {**db.payload("status", db.option("status", target)), **db.payload("checked_on", today)}
        api(f"/v1/pages/{r['id']}", "PATCH", {"properties": props})
        wrote += 1
    print(f"{wrote} pages updated" if args.yes else "dry run: add --yes to write")


def cmd_report(args):
    records = read_results(args.results)
    count = collections.Counter(r["verdict"] for r in records)
    closed = [r for r in records if r["verdict"] in ("closed", "expired")]
    print(f"Summary: {len(records)} checked · {len(closed)} closed · {count['unverified']} unconfirmed")
    print("\n## Closed")
    for r in closed:
        print(f"- {r['title']} - {r['link'] or 'post only'} - {r['evidence']}")
    print("\n## Unconfirmed, by host")
    hosts = collections.Counter(urllib.parse.urlparse(r.get("link") or "").netloc or "no link"
                                for r in records if r["verdict"] == "unverified")
    for host, n in hosts.most_common():
        why = collections.Counter(r["evidence"].split(":")[0][:40] for r in records
                                  if r["verdict"] == "unverified" and (urllib.parse.urlparse(r.get("link") or "").netloc or "no link") == host)
        print(f"- {host}: {n} ({why.most_common(1)[0][0]})")
    print(f"\n## Count\n| Item | Quantity |\n|---|---|\n| Checked | {len(records)} |\n| Open | {count['open']} |\n"
          f"| Closed | {len(closed)} |\n| Unconfirmed | {count['unverified']} |")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    e = sub.add_parser("export")
    e.add_argument("--pipeline", choices=("notion", "markdown"), default="notion")
    e.add_argument("--file")
    e.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("pages")
    c.add_argument("--out", required=True)
    c.add_argument("--only")
    c.add_argument("--workers", type=int, default=4)
    c.add_argument("--expire-after", type=int, default=21)
    c.add_argument("--phrases")
    a = sub.add_parser("apply")
    a.add_argument("results")
    a.add_argument("--pipeline", choices=("notion", "markdown"), default="notion")
    a.add_argument("--yes", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("results")
    args = parser.parse_args(argv)
    {"export": cmd_export, "check": cmd_check, "apply": cmd_apply, "report": cmd_report}[args.command](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
