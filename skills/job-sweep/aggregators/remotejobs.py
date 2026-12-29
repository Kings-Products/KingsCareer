# RemoteJobs.org (https://remotejobs.org), remote jobs, read through its public API v1:
# https://remotejobs.org/developers/api
# Terms (https://remotejobs.org/terms): follow the documented limits (200 requests an hour) and attribution (a visible
# link back to RemoteJobs.org, the job's link kept as given).
# One search per term of KINGS_TERMS, newest first, back to KINGS_SINCE.
# timeout: 600
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://remotejobs.org/api/v1/jobs"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept": "application/json"}
GAP = 2.0
MAX_PAGES = 20        # 50 jobs a page
MAX_REQUESTS = 90     # 200 an hour, and a failed run is tried again
SECONDS = 480         # stop by itself before the runner's time limit, keeping what was read
DELAY_DAYS = 3        # a job reaches the API 72 hours after it goes live on the site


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
    mode = (row.get("location_normalization") or {}).get("work_arrangement")
    return {"title": row.get("title") or "", "link": row.get("url") or "",
            "company": (row.get("company") or {}).get("name"), "location": row.get("location"),
            "remote": mode == "remote" if mode in ("remote", "hybrid", "onsite") else None,
            "date": (row.get("posted_at") or "")[:10] or None}


def page_of(term, page):
    """(rows, whether another page may follow)."""
    query = {"q": term, "sort": "recent", "limit": 50, "offset": 50 * (page - 1)}
    answer = fetch(API + "?" + urllib.parse.urlencode(query))
    return answer["data"], bool(answer["pagination"].get("has_more"))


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
                if not job["link"] or (cutoff and job["date"] and job["date"] < cutoff):
                    continue
                if since and job["date"] and job["date"] < since:
                    # Only now visible through the API: the runner would drop it by its date and never show it.
                    job = dict(job, date=None)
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
