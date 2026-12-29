# Remote First Jobs (https://remotefirstjobs.com), remote jobs from company career pages, read through its free public
# API: https://remotefirstjobs.com/jobs-api
# API rules (same page): name "Remote First Jobs" as the source, link each job to its page there, don't pass the jobs
# on as a feed or dataset.
# One search per term of KINGS_TERMS, newest first, back to KINGS_SINCE. The free API stops at 500 jobs a search: reported as `capped`.
# timeout: 600
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://remotefirstjobs.com/api/search-jobs"
GAP = 2.0             # no hard limit: the data refreshes every 10 minutes
MAX_PAGES = 5         # pages 0 to 4, 100 jobs each: the free API has no more
MAX_REQUESTS = 100
DELAY_DAYS = 1        # the free API gets a job 24 hours after it goes live


def convert(row):
    return {"title": row.get("title") or "", "link": row.get("url") or "", "company": row.get("company_name"),
            "location": common.join(row.get("locations")), "remote": True,
            "date": common.day(row.get("published_at"))}


def page_of(term, page, deadline):
    """(rows, whether another page may follow)."""
    answer = common.fetch(API + "?" + urllib.parse.urlencode({"query": term, "page": page - 1}), deadline)
    return answer["jobs"], len(answer["jobs"]) == 100


def main():
    return common.search("remotefirstjobs", page_of, convert, gap=GAP, max_pages=MAX_PAGES, max_requests=MAX_REQUESTS,
                         delay_days=DELAY_DAYS, ceiling=True)


if __name__ == "__main__":
    common.emit(main)
