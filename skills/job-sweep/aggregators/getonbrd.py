# Get on Board (https://www.getonbrd.com), openings mostly in Latin America, many in tech, in Spanish and English, read
# through its public API: https://www.getonbrd.com/api-doc.html
# Terms (https://www.getonbrd.com/about/tos, 7.1 "Use of the public API"): no key or permission needed. Name Get on
# Board next to each job, link to its page there and apply there, show it unchanged, refresh within a day, and don't
# pass the jobs on as a data set.
# One search per term of KINGS_TERMS, newest first, back to KINGS_SINCE.
# timeout: 600
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://www.getonbrd.com/api/v0/search/jobs"
GAP = 2.0             # "limits apply", with no number
MAX_PAGES = 10        # 100 jobs a page
MAX_REQUESTS = 100


def build(term, page):
    return API + "?" + urllib.parse.urlencode(
        {"query": term, "per_page": 100, "page": page, "expand": '["company"]'})


def parse(answer, page):
    """(rows, whether another page may follow)."""
    return answer["data"], page < answer["meta"]["total_pages"]


def convert(row):
    job = row["attributes"]
    company = (job.get("company") or {}).get("data") or {}
    mode = job.get("remote_modality")
    return {"title": job["title"], "link": row["links"]["public_url"],
            "company": (company.get("attributes") or {}).get("name"),
            "location": common.join(job.get("countries")),
            "remote": mode in ("fully_remote", "remote_local") if mode else None,
            "date": common.day(job.get("published_at"))}


def page_of(term, page, deadline):
    return parse(common.fetch(build(term, page), deadline), page)


def main():
    return common.search("getonbrd", page_of, convert, gap=GAP, max_pages=MAX_PAGES, max_requests=MAX_REQUESTS)


if __name__ == "__main__":
    common.emit(main)
