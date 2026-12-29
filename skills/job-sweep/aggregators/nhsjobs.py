# NHS Jobs (https://www.jobs.nhs.uk), openings in the health service of England and Wales, of every profession, read
# through its search XML, which NHSBSA documents for developers ("NHS Jobs Self-Serve Job Adverts API").
# Terms (https://www.jobs.nhs.uk/candidate/acceptable-use): extracts for personal non-commercial use; a commercial use
# needs a written agreement.
# One search per term of KINGS_TERMS, newest first, back to KINGS_SINCE. The search matches any word of a term, so a common one runs to many pages.
# timeout: 600
import os
import sys
import urllib.parse
import xml.etree.ElementTree as ElementTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://www.jobs.nhs.uk/api/v1/search_xml"
HEADERS = {"Accept": "application/xml"}
GAP = 2.0
MAX_PAGES = 40        # 100 jobs a page; a week of "nurse" took 22 on 2026-12-29
MAX_REQUESTS = 80     # under 4 minutes at this pace


def build(term, page):
    return API + "?" + urllib.parse.urlencode(
        {"keyword": term, "page": page, "limit": 100, "sort": "publicationDateDesc"})


def parse(body, page):
    """(rows, whether another page may follow)."""
    root = ElementTree.fromstring(body)
    if root.tag != "nhsJobs":
        raise ValueError("not the search's XML: %s" % root.tag)
    rows = []
    for ad in root.findall("vacancyDetails"):
        row = {child.tag: (child.text or "").strip() for child in ad}
        row["locations"] = [place.text for place in ad.findall("locations/location")]
        rows.append(row)
    return rows, page < int(root.findtext("totalPages") or 0)


def convert(row):
    link = row["url"].replace("//beta.jobs.nhs.uk/", "//www.jobs.nhs.uk/", 1)
    return {"title": row["title"], "link": link, "company": row.get("employer") or None,
            "location": common.join(row.get("locations"), "; "), "remote": None,
            "date": common.day(row.get("postDate"))}


def page_of(term, page, deadline):
    return parse(common.get(build(term, page), deadline, HEADERS), page)


def main():
    return common.search("nhsjobs", page_of, convert, gap=GAP, max_pages=MAX_PAGES, max_requests=MAX_REQUESTS)


if __name__ == "__main__":
    common.emit(main)
