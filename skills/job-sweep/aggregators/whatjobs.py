# WhatJobs (https://www.whatjobs.com), openings of every profession in many countries, read through its public MCP
# server, made for programs and without a key: https://mcp.whatjobs.com/docs
# Terms (https://www.whatjobs.com/info/legal/general-terms/): nothing about automated reading. The job links carry
# WhatJobs' publisher id, so the site can count the visit: keep them as they come.
# Every search is inside one country, so the terms of KINGS_TERMS are searched in each country in turn, newest first,
# posted since KINGS_SINCE. An answer holds 10 jobs for one term, 20 at most for several.
# With `country=` on the line only those countries are read, each term on its own and deeper: its newest jobs, then
# pages of the site's ranked search, which are in no date order. A full answer of newest jobs is reported as
# `capped`: the site has no next page of them.
# option country: US UK GB DE IN BR CA FR AU ES IT NL MX PL ZA AE SG CH AT BE IE NZ PT SE DK NO FI AR CL CO PE SA QA
#   MY PH ID PK NG EG TR GR LT LU HK TH RU MA DZ TZ UG BH KW OM CR DO GT PA PR VE
# timeout: 600
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://mcp.whatjobs.com/mcp"
HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
GAP = 1.0
GROUP = 4             # terms in one call
CAP = 20              # jobs in one answer
DAYS = 30             # the window of a run without KINGS_SINCE
DEPTH = 7             # pages of the ranked search for one term in a chosen country: extra, past the newest
MAX_REQUESTS = 200
# The countries the server lists, larger job markets first so a run cut short still has them.
MARKETS = ("us uk de in br ca fr au es it nl mx pl za ae sg ch at be ie nz pt se dk no fi ar cl co pe sa qa my "
           "ph id pk ng eg tr gr lt lu hk th ru ma dz tz ug bh kw om cr do gt pa pr ve").split()
memo = {}             # saved with the resume point: the searches whose answer was full


def days_of(since):
    return max(1, (datetime.date.today() - datetime.date.fromisoformat(since)).days + 1) if since else DAYS


def build(terms, market, since, chunk=None):
    """The call's body: the newest jobs, or with `chunk` one page of the ranked search, which takes no date."""
    arguments = {"keyword": terms[0], "location": "", "market": market}
    if chunk:
        arguments["chunk_number"] = chunk
    else:
        arguments["posted_within_days"] = days_of(since)
    if len(terms) > 1:
        arguments["more_keywords"] = terms[1:]
    return json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "search_jobs" if chunk else "search_latest_jobs", "arguments": arguments}}).encode()


def parse(body):
    """The jobs of the answer, which comes as server-sent events or as plain JSON."""
    text = body.decode("utf-8", "replace")
    events = [line[5:] for line in text.splitlines() if line.startswith("data:")]
    result = json.loads(events[-1] if events else text)["result"]
    if result.get("isError"):
        raise ValueError(str(result.get("content"))[:120])
    # A country whose listings can't be shown answers with a text and a link, and no jobs.
    return (result.get("structuredContent") or {}).get("jobs") or []


def convert(row):
    posted = str(row.get("posted") or "")
    try:
        number = posted.replace("st,", ",").replace("nd,", ",").replace("rd,", ",").replace("th,", ",")
        date = datetime.datetime.strptime(number, "%B %d, %Y").date().isoformat()
    except ValueError:
        date = None
    place = row.get("location") if row.get("location") not in ("—", "-") else None
    return {"title": row["title"], "link": row["url"], "company": row.get("company") or None,
            "location": common.join([place, row.get("market", "").upper()]), "remote": None,
            "date": date}


def in_window(row):
    since = common.since_of_run()
    try:
        date = convert(dict(row, market=""))["date"]
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    return not since or not date or date >= since


def page_of(query, page, deadline):
    """`query` is "<market>:<terms, comma-separated>" for the newest jobs, one page, or with a leading "ranked:" for
    the ranked search, page by page."""
    ranked = query.startswith("ranked:")
    market, terms = (query[len("ranked:"):] if ranked else query).split(":", 1)
    terms = terms.split(",")
    rows = parse(common.get(API, deadline, HEADERS,
                            build(terms, market, common.since_of_run(), page if ranked else None)))
    # With nothing recent the site answers older jobs: those don't say that newer ones were left out.
    if not ranked and sum(in_window(row) for row in rows) >= min(CAP, 10 * len(terms)):
        memo.setdefault("cut", []).append(query)
    more = ranked and len(rows) >= 10 and page < DEPTH
    return [dict(row, market=market) if isinstance(row, dict) else row for row in rows], more


def same_job(job):
    """The link without the click's tracking, which differs from one search to the next."""
    return re.sub(r"[?&]utm_[^&]*", "", job["link"])


def queries(terms, chosen):
    if chosen:
        markets = dict.fromkeys("uk" if code == "GB" else code.lower() for code in chosen)
        newest = ["%s:%s" % (market, term) for term in terms for market in markets]
        return newest + ["ranked:" + query for query in newest]
    groups = [",".join(terms[i:i + GROUP]) for i in range(0, len(terms), GROUP)]
    # Market by market, so a run cut short has searched every term in the larger ones.
    return ["%s:%s" % (market, group) for market in MARKETS for group in groups]


def main():
    terms, chosen = common.terms_of_run(), common.countries()
    name = "whatjobs:%s" % ",".join(chosen)
    found = common.read(name, queries(terms, chosen), common.since_of_run(), page_of, convert, gap=GAP,
                        max_pages=DEPTH if chosen else 1, max_requests=MAX_REQUESTS, newest_first=False, memo=memo,
                        key=same_job)
    result = common.output(found)
    if memo.get("cut"):
        common.capped(result, "an answer holds few jobs and has no next page: %d searches filled theirs"
                      % len(set(memo["cut"])))
    return result


if __name__ == "__main__":
    common.emit(main)
