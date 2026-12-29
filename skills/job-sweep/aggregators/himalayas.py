# Himalayas (https://himalayas.app), remote jobs, read through its public JSON API: https://himalayas.app/api
# API terms (https://himalayas.app/terms, clause 113): keep `applicationLink` unchanged, name Himalayas as the source
# and don't pass the jobs on to other job boards or aggregators.
# One search per term of KINGS_TERMS, newest first, back to KINGS_SINCE. The board is too big to list whole.
# timeout: 600
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://himalayas.app/jobs/api/search"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept": "application/json"}
GAP = 3.0             # the limit without a key is lower than 60 a minute and not published
MAX_PAGES = 20        # 20 jobs a page
MAX_REQUESTS = 100
SECONDS = 480         # stop by itself before the runner's time limit, keeping what was read
DELAY_DAYS = 0        # days a posting waits before the API shows it


def fetch(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            wait = e.headers.get("Retry-After") or ""
            time.sleep(min(int(wait), 60) if wait.isdigit() else 15 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(5)


def convert(row):
    published = row.get("pubDate")
    return {"title": row.get("title") or "", "link": row.get("applicationLink") or "",
            "company": row.get("companyName"),
            "location": ", ".join(row.get("locationRestrictions") or []) or "Worldwide", "remote": True,
            "date": datetime.datetime.fromtimestamp(published, datetime.timezone.utc).date().isoformat()
            if published else None}


def page_of(term, page):
    """(rows, whether another page may follow)."""
    answer = fetch(API + "?" + urllib.parse.urlencode({"q": term, "sort": "recent", "page": page}))
    # A page can be short before the end: only an empty one ends the search.
    return answer["jobs"], bool(answer["jobs"])


def read(terms, since, page_of=page_of, gap=GAP):
    """Page 1 of every term, then page 2...: a run cut short still has the newest of each. -> (jobs, why cut)."""
    cutoff = since and (datetime.date.fromisoformat(since) - datetime.timedelta(DELAY_DAYS)).isoformat()
    jobs, active, calls, started = {}, list(terms), 0, time.monotonic()
    for page in range(1, MAX_PAGES + 1):
        for term in list(active):
            if calls >= MAX_REQUESTS or time.monotonic() - started > SECONDS:
                return list(jobs.values()), "request limit: %d of %d searches not read to the end" % (
                    len(active), len(terms))
            if calls:
                time.sleep(gap)
            calls += 1
            rows, more = page_of(term, page)
            found = [convert(row) for row in rows]
            for job in found:
                if job["link"] and not (cutoff and job["date"] and job["date"] < cutoff):
                    jobs[job["link"]] = job
            if not more or (cutoff and found and all(j["date"] and j["date"] < cutoff for j in found)):
                active.remove(term)
        if not active:
            return list(jobs.values()), None
    return list(jobs.values()), "%d of %d searches have more than %d pages" % (len(active), len(terms), MAX_PAGES)


def main():
    terms = list(dict.fromkeys(t.strip() for t in os.environ.get("KINGS_TERMS", "").split(",") if t.strip()))
    if not terms:
        raise ValueError("this board needs search terms")
    jobs, why = read(terms, (os.environ.get("KINGS_SINCE") or "").strip()[:10])
    result = {"total": None, "jobs": jobs}
    if why:
        result["incomplete"] = why
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(json.dumps({"error": "%s: %s" % (type(e).__name__, e)}))
        sys.exit(1)
