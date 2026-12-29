# Workable Job Board (https://jobs.workable.com), openings of employers that hire through Workable, read through the
# markdown search the site publishes for programs: https://jobs.workable.com/llms.txt and /jobs.md
# Terms (https://jobs.workable.com/terms, "Prohibitions on use"): nothing about automated reading.
# One search per term of KINGS_TERMS, posted since KINGS_SINCE. A search returns 30 jobs at most and has no pages, so a
# fuller one is split by work arrangement, and a still fuller arrangement by employment type. With `country=` on the
# line, the same in each of those countries.
# option country: ISO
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
TYPES = ("Full-time", "Part-time", "Contract", "Temporary")
MAX_SEARCHES = 120    # requests of a run
cut = set()           # the searches that still had more than an answer holds
sent = []             # one entry per request


def days_of(since):
    """The site's `day_range`: whole days back to `since`."""
    return max(1, (datetime.date.today() - datetime.date.fromisoformat(since)).days + 1) if since else None


def build(term, since, narrow):
    query = dict({"query": term}, **narrow)
    if since:
        query["day_range"] = days_of(since)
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


def ask(term, deadline, narrow):
    if len(sent) >= MAX_SEARCHES:
        raise common.OutOfTime("request limit")
    if sent:
        time.sleep(GAP)
    sent.append(narrow)
    return parse(common.get(build(term, common.since_of_run(), narrow), deadline).decode("utf-8", "replace"))


def split(term, deadline, narrow, rows):
    """Adds to `rows` what the search narrowed by `narrow` gives, narrowing it further while it holds too many."""
    count, found = ask(term, deadline, narrow)
    rows += found
    if count <= CAP:
        return
    if "workplace" not in narrow:
        for workplace in WORKPLACES:
            split(term, deadline, dict(narrow, workplace=workplace), rows)
    elif "employment_type" not in narrow:
        for kind in TYPES:
            split(term, deadline, dict(narrow, employment_type=kind), rows)
    else:
        cut.add("/".join([term] + list(narrow.values())))


def page_of(query, page, deadline):
    """(rows, whether another page may follow): all the site gives for one term, so never another. `query` is
    "<country code or nothing>:<term>"."""
    country, term = query.split(":", 1)
    rows = []
    try:
        split(term, deadline, {"location": country} if country else {}, rows)
    except common.OutOfTime:
        if not rows:
            raise
        cut.add(query)
    return rows, False


def main():
    terms, chosen = common.terms_of_run(), common.countries()
    queries = ["%s:%s" % (country, term) for term in terms for country in chosen or [""]]
    found = common.read("workable:%s" % ",".join(chosen), queries, common.since_of_run(), page_of, convert, gap=GAP,
                        max_pages=1, ceiling=True)
    result = common.output(found)
    if cut:
        result["capped"] = "a search shows %d jobs at most: %d searches had more" % (CAP, len(cut))
    return result


if __name__ == "__main__":
    common.emit(main)
