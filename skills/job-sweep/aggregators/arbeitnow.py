# Arbeitnow (https://www.arbeitnow.com), jobs mostly in Germany and Europe, read through its free public job board API:
# https://www.arbeitnow.com/blog/job-board-api
# Terms (https://www.arbeitnow.com/terms, "API"): link back to Arbeitnow.com; the site's use licence is personal and
# non-commercial. A commercial use of the API is agreed with them first (the API page above).
# The API has no search: the whole board is listed, newest first, back to KINGS_SINCE, and the runner filters it.
# timeout: 600
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://www.arbeitnow.com/api/job-board-api?page=%d"
GAP = 3.0             # no published limit, and the site has a bot check
MAX_PAGES = 40        # 300 jobs a page


def convert(row):
    return {"title": row.get("title") or "", "link": row.get("url") or "", "company": row.get("company_name"),
            "location": row.get("location") or None, "remote": row.get("remote"),
            "date": common.day(row.get("created_at"))}


def page_of(query, page, deadline):
    """(rows, whether another page may follow). There is no search: `query` is not used."""
    answer = common.fetch(API % page, deadline)
    return answer["data"], bool(answer["links"].get("next"))


def main():
    return common.whole("arbeitnow", page_of, convert, gap=GAP, max_pages=MAX_PAGES)


if __name__ == "__main__":
    common.emit(main)
