# Himalayas (https://himalayas.app), remote jobs, read through its public JSON API: https://himalayas.app/api
# API terms (https://himalayas.app/terms, clause 113): keep `applicationLink` unchanged, name Himalayas as the source
# and don't pass the jobs on to other job boards or aggregators.
# One search per term of KINGS_TERMS, recent ones first (the order is not strict), back to KINGS_SINCE. The board is too big to list whole.
# timeout: 600
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://himalayas.app/jobs/api/search"
GAP = 3.0             # the limit without a key is lower than 60 a minute and not published
MAX_PAGES = 20        # 20 jobs a page
MAX_REQUESTS = 100
DELAY_DAYS = 0        # days a posting waits before the API shows it


def convert(row):
    return {"title": row.get("title") or "", "link": row.get("applicationLink") or "",
            "company": row.get("companyName"),
            "location": common.join(row.get("locationRestrictions")) or "Worldwide", "remote": True,
            "date": common.day(row.get("pubDate"))}


def page_of(term, page, deadline):
    """(rows, whether another page may follow)."""
    query = urllib.parse.urlencode({"q": term, "sort": "recent", "page": page})
    answer = common.fetch(API + "?" + query, deadline)
    # A page can be short before the end: only an empty one ends the search.
    return answer["jobs"], bool(answer["jobs"])


def main():
    return common.search("himalayas", page_of, convert, gap=GAP, max_pages=MAX_PAGES, max_requests=MAX_REQUESTS,
                         delay_days=DELAY_DAYS)


if __name__ == "__main__":
    common.emit(main)
