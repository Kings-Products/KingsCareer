# EURES (https://europa.eu/eures), the European job mobility portal: openings of every profession sent by the public
# employment services of the EU, EEA and Switzerland, each in its own language, read through the search the portal's
# own page calls. That search is not a documented API: it can change without notice.
# Terms (https://eures.europa.eu/eures-legal-notice_en): re-use is authorised, naming the European Labour Authority
# (ELA) as the source. https://europa.eu/robots.txt asks 10 seconds between requests.
# One search per term of KINGS_TERMS in the job titles, newest first, back to KINGS_SINCE. With `country=` on the line,
# only openings in those countries.
# option country: AT BE BG HR CY CZ DK EE FI FR DE GR HU IS IE IT LV LI LT LU MT NL NO PL PT RO SK SI ES SE CH
# timeout: 600
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://europa.eu/eures/api/jv-searchengine/public/jv-search/search"
LINK = "https://europa.eu/eures/portal/jv-se/jv-details/%s?lang=en"
HEADERS = {"Content-Type": "application/json"}
GAP = 10.0            # the crawl-delay of europa.eu
MAX_PAGES = 10        # 50 jobs a page
MAX_REQUESTS = 45     # what fits in the time limit at that pace
SORT = "MOST_RECENT"
PERIODS = ((1, "LAST_DAY"), (3, "LAST_THREE_DAYS"), (7, "LAST_WEEK"), (30, "LAST_MONTH"))


def build(term, page, since, chosen=()):
    """The search's body."""
    body = {"resultsPerPage": 50, "page": page, "sortSearch": SORT, "sessionId": "job-search",
            # generic-ok: the run's own term, looked for in the title as the sweep will
            "keywords": [{"keyword": term, "specificSearchCode": "TITLE"}]}
    if chosen:
        # generic-ok: the countries of the source's line; Greece is "el" in the portal
        body["locationCodes"] = ["el" if code == "GR" else code.lower() for code in chosen]
    if since:
        days = (datetime.date.today() - datetime.date.fromisoformat(since)).days
        period = next((name for limit, name in PERIODS if days <= limit), None)
        if period:
            body["publicationPeriod"] = period
    return json.dumps(body).encode()


def parse(answer, page):
    """(rows, whether another page may follow)."""
    return answer["jvs"], 50 * page < answer["numberRecords"]


def convert(row):
    # The newest-first order follows the last change, so that is the date.
    changed = row.get("lastModificationDate") or row.get("creationDate")
    return {"title": row.get("title") or "", "link": LINK % row["id"],
            "company": (row.get("employer") or {}).get("name"),
            "location": common.join(list(row.get("locationMap") or {})), "remote": None,
            "date": common.day(int(changed) / 1000) if changed else None}


def page_of(term, page, deadline):
    body = build(term, page, common.since_of_run(), common.countries())
    return parse(common.fetch(API, deadline, HEADERS, body), page)


def main():
    return common.search("eures:%s" % ",".join(common.countries()), page_of, convert, gap=GAP, max_pages=MAX_PAGES,
                         max_requests=MAX_REQUESTS, ceiling=True, newest_first=SORT == "MOST_RECENT")


if __name__ == "__main__":
    common.emit(main)
