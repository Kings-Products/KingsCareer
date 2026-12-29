# RemoteJobs.org (https://remotejobs.org), remote jobs, read through its public API v1:
# https://remotejobs.org/developers/api
# Terms (https://remotejobs.org/terms): follow the documented limits (200 requests an hour) and attribution (a visible
# link back to RemoteJobs.org, the job's link kept as given).
# One search per term of KINGS_TERMS, newest first, back to KINGS_SINCE.
# timeout: 600
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://remotejobs.org/api/v1/jobs"
GAP = 2.0
MAX_PAGES = 20        # 50 jobs a page
MAX_REQUESTS = 90     # pages; the limit is 200 requests an hour, and retries come on top
DELAY_DAYS = 4        # a job reaches the API at least 72 hours after it goes live on the site


def convert(row):
    mode = (row.get("location_normalization") or {}).get("work_arrangement")
    return {"title": row.get("title") or "", "link": row.get("url") or "",
            "company": (row.get("company") or {}).get("name"), "location": row.get("location"),
            "remote": mode == "remote" if mode in ("remote", "hybrid", "onsite") else None,
            "date": common.day(row.get("posted_at"))}


def page_of(term, page, deadline):
    """(rows, whether another page may follow)."""
    query = urllib.parse.urlencode({"q": term, "sort": "recent", "limit": 50, "offset": 50 * (page - 1)})
    answer = common.fetch(API + "?" + query, deadline)
    return answer["data"], bool(answer["pagination"].get("has_more"))


def main():
    return common.search("remotejobs", page_of, convert, gap=GAP, max_pages=MAX_PAGES, max_requests=MAX_REQUESTS,
                         delay_days=DELAY_DAYS)


if __name__ == "__main__":
    common.emit(main)
