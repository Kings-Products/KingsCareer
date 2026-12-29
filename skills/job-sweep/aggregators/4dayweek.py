# 4dayweek.io (https://4dayweek.io), jobs at employers with a shorter week or more time off, any work mode, read
# through its public API: https://4dayweek.io/developers
# Terms (https://4dayweek.io/terms): the documented API may be used within 60 requests a minute, crediting 4dayweek.io
# with a link to the job page, and not to build a competing job board.
# One search per term of KINGS_TERMS, newest first, back to KINGS_SINCE.
# timeout: 600
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://4dayweek.io/api/v2/jobs"
GAP = 1.5             # the limit is 60 requests a minute
MAX_PAGES = 30        # 100 jobs a page
MAX_REQUESTS = 150
DELAY_DAYS = 2        # a new listing can take 48 hours to appear in the API


def convert(row):
    places = [common.join((p.get("city"), p.get("country"))) for p in row.get("locations") or [] if p]
    mode = row.get("work_arrangement")
    # A few postings come with no company: the address still names it (".../<title>-at-<company>-<id>").
    named = re.search(r"-at-([a-z0-9-]+)-[0-9a-f]{8}$", row.get("url") or "")
    company = (row.get("company") or {}).get("name") or (named and named.group(1).replace("-", " ").title())
    return {"title": row.get("title") or "", "link": row.get("url") or "", "company": company,
            "location": common.join(places, "; "), "remote": mode == "remote" if mode else None,
            "date": common.day(row.get("posted_at"))}


def page_of(term, page, deadline):
    """(rows, whether another page may follow)."""
    query = urllib.parse.urlencode({"q": term, "sort": "date", "limit": 100, "page": page})
    answer = common.fetch(API + "?" + query, deadline)
    return answer["data"], bool(answer.get("has_more"))


def main():
    return common.search("4dayweek", page_of, convert, gap=GAP, max_pages=MAX_PAGES, max_requests=MAX_REQUESTS,
                         delay_days=DELAY_DAYS)


if __name__ == "__main__":
    common.emit(main)
