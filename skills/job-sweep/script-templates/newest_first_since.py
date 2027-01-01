# Template: a huge paged board that lists NEWEST FIRST. Copy it, fill the CONFIG block, check it against the page.
#
# A board with thousands of openings (a hiring marketplace, an aggregator) is never read to the end: hosts answer 429 after
# a long run of consecutive pages, and the runner only needs the recent postings. The script reads from page 1 and stops at
# the first posting older than KINGS_SINCE (the sweep's date window; 14 days back when the runner sets none), so a daily
# run costs a few pages. Prove the order before relying on it: the date of the first posting of pages 1, 2, 3 and a late
# one must go down (a `sort` parameter, when the site has one, goes in API). A list not sorted by date cannot use this.
# DEFAULT_DAYS only covers a run with no date window; terms and places never get a default. `total` is the board's
# own whole count when the answer has one (TOTAL), else null: never the number read.
# One request at a time, a gap between pages, long waits on 429/5xx; it never tries to pass a challenge.
# timeout: 300
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

# --- CONFIG -------------------------------------------------------------------------------------------------------
API = "https://jobs.example.com/api/jobs/search?page=%d"   # page numbers start at 1
ROWS = "jobs"            # key of the list of postings in a page
TOTAL_PAGES = "totalPages"  # key of the page count, or None when the answer has none (stop on an empty page)
TOTAL = None             # key of the board's own job count, or None when the answer has none
DEFAULT_DAYS = 14
MAX_PAGES = 100          # a safety cap; say in this comment why the board needs more, when it does
GAP = 1.5                # seconds between pages


def convert(row):
    """One posting of the answer -> the contract's job. `date` is ISO (YYYY-MM-DD) and drives the stop."""
    return {"title": row.get("title") or "", "link": row.get("applyUrl") or "", "location": row.get("location"),
            "company": row.get("company"),  # the employer's own name; drop the key on one company's board
            "remote": None, "date": (row.get("createdAt") or "")[:10] or None}
# ------------------------------------------------------------------------------------------------------------------

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept": "application/json"}


def fetch(url):
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 4:
                raise
            time.sleep(15 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError):
            if attempt == 4:
                raise
            time.sleep(5)


def read(since, fetch=fetch, gap=GAP):
    """Postings from the newest back to `since`; the first older one ends the read."""
    jobs, seen, page, total = [], set(), 1, None
    while page <= MAX_PAGES:
        d = fetch(API % page)
        rows = d.get(ROWS) or []
        if TOTAL:
            total = d.get(TOTAL)
        if not rows:
            break
        for row in rows:
            job = convert(row)
            if job["date"] and job["date"] < since:
                return jobs, total
            if job["link"] and job["link"] not in seen:
                seen.add(job["link"])
                jobs.append(job)
        if TOTAL_PAGES and page >= (d.get(TOTAL_PAGES) or page):
            break
        page += 1
        time.sleep(gap)
    return jobs, total


def main():
    since = (os.environ.get("KINGS_SINCE") or "").strip() or \
        (datetime.date.today() - datetime.timedelta(days=DEFAULT_DAYS)).isoformat()
    jobs, total = read(since)
    print(json.dumps({"total": total, "jobs": jobs}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(json.dumps({"error": "%s: %s" % (type(e).__name__, e)}))
        sys.exit(1)
