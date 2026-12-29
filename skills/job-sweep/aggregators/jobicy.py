# Jobicy (https://jobicy.com), remote jobs, read through its public API: https://jobicy.com/jobs-rss-feed
# Terms (https://jobicy.com/terms-and-conditions, 4.7, and the API page's fair use): the listings may be used in your
# own product; credit Jobicy, keep the job's link, and start a new pass no more than once an hour.
# The API lists the last 7 days only: all of them are read, newest first, back to KINGS_SINCE.
# timeout: 600
import datetime
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://jobicy.com/api/jobs"
GAP = 2.0
MAX_PAGES = 60        # 100 jobs a page
WINDOW = 7            # days the API keeps
memo = {}             # saved with the resume point: the cursor of the next page


def build(cursor):
    query = {"count": 100}
    if cursor:
        query["cursor"] = cursor
    return API + "?" + urllib.parse.urlencode(query)


def parse(answer):
    """(rows, the cursor of the next page)."""
    return answer["jobs"], answer.get("nextCursor")


def convert(row):
    return {"title": row.get("jobTitle") or "", "link": row.get("url") or "", "company": row.get("companyName"),
            "location": row.get("jobGeo") or None, "remote": True, "date": common.day(row.get("pubDate"))}


def page_of(query, page, deadline):
    """(rows, whether another page may follow). There is no search: `query` is not used."""
    cursor = memo.get("cursor") if page > 1 else None
    if page > 1 and not cursor:
        raise ValueError("the resume point has no cursor")
    rows, memo["cursor"] = parse(common.fetch(build(cursor), deadline))
    return rows, bool(memo["cursor"])


def main():
    since = common.since_of_run()
    result = common.output(common.read("jobicy", [None], since, page_of, convert, max_pages=MAX_PAGES, gap=GAP,
                                       memo=memo))
    if not since or (datetime.date.today() - datetime.date.fromisoformat(since)).days > WINDOW:
        common.capped(result, "the API lists the last %d days only" % WINDOW)
    return result


if __name__ == "__main__":
    common.emit(main)
