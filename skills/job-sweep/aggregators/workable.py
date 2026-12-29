# Workable Job Board (https://jobs.workable.com), openings of employers that hire through Workable, read through the
# markdown search the site publishes for programs: https://jobs.workable.com/llms.txt and /jobs.md
# Terms (https://jobs.workable.com/terms, "Prohibitions on use"): nothing about automated reading.
# One search per term of KINGS_TERMS, posted since KINGS_SINCE. A search returns 30 jobs at most and has no pages, so a
# fuller one is asked again once per work arrangement.
# timeout: 600
import datetime
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://jobs.workable.com/jobs.md"
GAP = 4.0             # about 25 quick requests were answered with a 429
CAP = 30              # jobs in one answer
WORKPLACES = ("on_site", "hybrid", "remote")
MAX_TERMS = 30        # up to 4 requests each
cut = set()           # the searches that still had more than an answer holds


def days_of(since):
    """The site's `day_range`: whole days back to `since`."""
    return max(1, (datetime.date.today() - datetime.date.fromisoformat(since)).days + 1) if since else None


def build(term, since, workplace=None):
    query = {"query": term}
    if since:
        query["day_range"] = days_of(since)
    if workplace:
        query["workplace"] = workplace
    return API + "?" + urllib.parse.urlencode(query)


def parse(text):
    """(the search's count, its rows as cells)."""
    found = re.search(r"Found \*\*([\d,]+)\*\* matching", text)
    if not found:
        raise ValueError("the answer has no result count: %r" % text[:80])
    rows = []
    for line in text.splitlines():
        if line.startswith("|") and "[View](" in line:
            rows.append([c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))])
    return int(found.group(1).replace(",", "")), rows


def convert(row):
    # Read from the right: a title with a bare "|" splits into more cells.
    link = re.search(r"\]\((https://jobs\.workable\.com)/jobs/([\w-]+)\.md\)", row[-1])
    place, mode = row[-4], row[-3]
    return {"title": "|".join(row[:-5]), "link": "%s/view/%s" % link.groups(), "company": row[-5],
            "location": place if place not in ("", "-") else None,
            "remote": mode == "remote" if mode in ("remote", "hybrid", "on site") else None,
            "date": None}     # the search filters by date and does not print it


def ask(term, since, deadline, workplace=None):
    return parse(common.get(build(term, since, workplace), deadline).decode("utf-8", "replace"))


def page_of(term, page, deadline):
    """(rows, whether another page may follow): the whole of what the site gives for one term, so never another."""
    since = common.since_of_run()
    count, rows = ask(term, since, deadline)
    if count > CAP:
        for workplace in WORKPLACES:
            time.sleep(GAP)
            found, more_rows = ask(term, since, deadline, workplace)
            rows += more_rows
            if found > CAP:
                cut.add("%s/%s" % (term, workplace))
    return rows, False


def main():
    result = common.search("workable", page_of, convert, gap=GAP, max_pages=1, max_requests=MAX_TERMS)
    if cut:
        result["capped"] = "a search shows %d jobs at most: %d searches had more" % (CAP, len(cut))
    return result


if __name__ == "__main__":
    common.emit(main)
