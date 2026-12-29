# Platsbanken (https://arbetsformedlingen.se/platsbanken), the Swedish Public Employment Service's job ads, read
# through its open JobSearch API: https://jobsearch.api.jobtechdev.se
# Terms: the ads are CC0 (stated in the API's description), and the Service's open APIs are "free for anyone to use".
# Most ads are in Swedish: a term in Swedish finds far more of them.
# One search per term of KINGS_TERMS, newest first, published since KINGS_SINCE.
# timeout: 600
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://jobsearch.api.jobtechdev.se/search"
GAP = 1.0
SIZE = 100
MAX_PAGES = 20        # the API stops at an offset of 2,000
MAX_REQUESTS = 120


def build(term, page, since):
    query = {"q": term, "limit": SIZE, "offset": SIZE * (page - 1), "sort": "pubdate-desc"}
    if since:
        query["published-after"] = since + "T00:00:00"
    return API + "?" + urllib.parse.urlencode(query)


def parse(answer, page):
    """(rows, whether another page may follow)."""
    return answer["hits"], SIZE * page < answer["total"]["value"]


def convert(row):
    place = row.get("workplace_address") or {}
    return {"title": row.get("headline") or "", "link": row.get("webpage_url") or "",
            "company": (row.get("employer") or {}).get("name"),
            "location": common.join([place.get("municipality"), place.get("region"), place.get("country")]),
            "remote": None, "date": common.day(row.get("publication_date"))}


def page_of(term, page, deadline):
    return parse(common.fetch(build(term, page, common.since_of_run()), deadline), page)


def main():
    return common.search("jobtech", page_of, convert, gap=GAP, max_pages=MAX_PAGES, max_requests=MAX_REQUESTS,
                         ceiling=True)


if __name__ == "__main__":
    common.emit(main)
