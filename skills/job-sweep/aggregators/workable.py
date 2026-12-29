# Workable Job Board (https://jobs.workable.com), openings of employers that hire through Workable, read through the
# markdown search the site publishes for programs: https://jobs.workable.com/llms.txt and /jobs.md
# Terms (https://jobs.workable.com/terms, "Prohibitions on use"): nothing about automated reading.
# One search per term of KINGS_TERMS, posted since KINGS_SINCE. A search returns 30 jobs at most and has no pages, so a
# fuller one is split by work arrangement, and a still fuller arrangement by employment type. Jobs with a blank type are
# lost by that split, so a split that adds up to less than the whole is reported as `capped`. With `country=` on the
# line, the same in each of those countries.
# option country: ISO
# timeout: 600
import datetime
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://jobs.workable.com/jobs.md"
GAP = 4.0             # about 25 quick requests were answered with a 429
CAP = 30              # jobs in one answer
WORKPLACES = ("on_site", "hybrid", "remote")
TYPES = ("Full-time", "Part-time", "Contract", "Temporary")
MAX_SEARCHES = 120    # requests of a run
MAX_PARTS = 1 + len(WORKPLACES) * (1 + len(TYPES))   # one search and every part of it
memo = {}             # saved with the resume point: the parts still to ask, the open splits, the searches cut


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


def split(query, narrow, group, count):
    """Takes in the count of one search: queues its parts when it holds too many, and marks a split whose parts add up
    to less than it did."""
    name = "/".join([query] + list(narrow.values()))
    if count > CAP:
        field, values = (("workplace", WORKPLACES) if "workplace" not in narrow else
                         ("employment_type", TYPES) if "employment_type" not in narrow else (None, ()))
        if field:
            memo["open"][name] = [count, len(values)]
            memo["todo"][query] += [[dict(narrow, **{field: value}), name] for value in values]
        else:
            memo["cut"].append(name)
    if group:
        missing, unread = memo["open"][group]
        memo["open"][group] = [missing - count, unread - 1]
        if unread == 1 and missing > count:
            memo["cut"].append(group)


def page_of(query, page, deadline):
    """(rows, whether another page may follow). `query` is "<country code or nothing>:<term>"; page 1 is its search,
    each later one a part of it, so every term is searched before any is split."""
    country, term = query.split(":", 1)
    for key, empty in (("todo", {}), ("open", {}), ("cut", [])):
        memo.setdefault(key, empty)
    parts = memo["todo"].setdefault(query, [])
    narrow, group = parts[0] if page > 1 else ({}, None)
    place = {"location": country} if country else {}
    count, rows = parse(common.get(build(term, common.since_of_run(), dict(place, **narrow)), deadline)
                        .decode("utf-8", "replace"))
    if page > 1:
        parts.pop(0)
    split(query, narrow, group, count)
    return rows, bool(parts)


def main():
    terms, chosen = common.terms_of_run(), common.countries()
    queries = ["%s:%s" % (country, term) for term in terms for country in chosen or [""]]
    found = common.read("workable:%s" % ",".join(chosen), queries, common.since_of_run(), page_of, convert, gap=GAP,
                        max_pages=MAX_PARTS, max_requests=MAX_SEARCHES, newest_first=False, memo=memo, sparse=True)
    result = common.output(found)
    if memo.get("cut"):
        common.capped(result, "a search shows %d jobs at most: %d searches had more than could be read"
                      % (CAP, len(set(memo["cut"]))))
    return result


if __name__ == "__main__":
    common.emit(main)
