# Arbeitnow (https://www.arbeitnow.com), jobs mostly in Germany and Europe, read through its free public job board API:
# https://www.arbeitnow.com/blog/job-board-api
# Terms (https://www.arbeitnow.com/terms, "API"): link back to Arbeitnow.com; the site's use licence is personal and
# non-commercial, and a commercial use of the API is agreed with them first.
# The API has no search: the whole board is listed, newest first, back to KINGS_SINCE, and the runner filters it.
# timeout: 600
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://www.arbeitnow.com/api/job-board-api?page=%d"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept": "application/json"}
GAP = 3.0             # no published limit, and the site has a bot check
MAX_PAGES = 40        # 300 jobs a page
SECONDS = 480         # stop by itself before the runner's time limit, keeping what was read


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
    created = row.get("created_at")
    return {"title": row.get("title") or "", "link": row.get("url") or "", "company": row.get("company_name"),
            "location": row.get("location") or None, "remote": row.get("remote"),
            "date": datetime.datetime.fromtimestamp(created, datetime.timezone.utc).date().isoformat()
            if created else None}


def read(since, fetch=fetch, gap=GAP):
    """-> (jobs, why cut, the board's count: only known when the board was read to its end)."""
    jobs, started = {}, time.monotonic()
    for page in range(1, MAX_PAGES + 1):
        if page > 1:
            if time.monotonic() - started > SECONDS:
                return list(jobs.values()), "time limit at page %d" % page, None
            time.sleep(gap)
        answer = fetch(API % page)
        found = [convert(row) for row in answer["data"]]
        for job in found:
            if job["link"] and not (since and job["date"] and job["date"] < since):
                jobs[job["link"]] = job
        if not found or not answer["links"].get("next"):
            return list(jobs.values()), None, None if since else len(jobs)
        # A whole page older than the window: one old posting alone doesn't end the read.
        if since and all(job["date"] and job["date"] < since for job in found):
            return list(jobs.values()), None, None
    return list(jobs.values()), "more than %d pages" % MAX_PAGES, None


def main():
    jobs, why, total = read((os.environ.get("KINGS_SINCE") or "").strip()[:10])
    result = {"total": total, "jobs": jobs}
    if why:
        result["incomplete"] = why
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(json.dumps({"error": "%s: %s" % (type(e).__name__, e)}))
        sys.exit(1)
