# WhatJobs (https://www.whatjobs.com), openings of every profession in many countries, read through its public MCP
# server, made for programs and without a key: https://mcp.whatjobs.com/docs
# Terms (https://www.whatjobs.com/info/legal/general-terms/): nothing about automated reading. The job links carry
# WhatJobs' publisher id, so the site can count the visit: keep them as they come.
# Every search is inside one country, so the terms of KINGS_TERMS are searched in each country in turn, newest first,
# posted since KINGS_SINCE. An answer holds 10 jobs for one term, 20 at most for several, and has no pages.
# timeout: 600
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://mcp.whatjobs.com/mcp"
HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
GAP = 1.0
GROUP = 4             # terms in one call
CAP = 20              # jobs in one answer
DAYS = 30             # the window of a run without KINGS_SINCE
# The countries the server lists, larger job markets first so a run cut short still has them.
MARKETS = ("us uk de in br ca fr au es it nl mx pl za ae sg ch at be ie nz pt se dk no fi ar cl co pe sa qa my ph id "
           "pk ng ke eg tr ro cz hu gr lt lu hk jp kr cn vn th bd lk ru ua ma tn dz sn mg gh tz ug bh kw om cr do gt "
           "pa pr sv uy py bo ve").split()
cut = set()           # the searches whose answer was full


def days_of(since):
    return max(1, (datetime.date.today() - datetime.date.fromisoformat(since)).days + 1) if since else DAYS


def build(terms, market, since):
    """The call's body."""
    arguments = {"keyword": terms[0], "location": "", "market": market, "posted_within_days": days_of(since)}
    if len(terms) > 1:
        arguments["more_keywords"] = terms[1:]
    return json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "search_latest_jobs", "arguments": arguments}}).encode()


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
    return {"title": row["title"], "link": row["url"], "company": row.get("company") or None,
            "location": common.join([row.get("location"), row.get("market", "").upper()]), "remote": None,
            "date": date}


def page_of(query, page, deadline):
    """`query` is "<market>:<terms, comma-separated>"; one page each."""
    market, terms = query.split(":", 1)
    terms = terms.split(",")
    rows = parse(common.get(API, deadline, HEADERS, build(terms, market, common.since_of_run())))
    if len(rows) >= min(CAP, 10 * len(terms)):
        cut.add(query)
    return [dict(row, market=market) if isinstance(row, dict) else row for row in rows], False


def queries(terms):
    groups = [",".join(terms[i:i + GROUP]) for i in range(0, len(terms), GROUP)]
    return ["%s:%s" % (market, group) for group in groups for market in MARKETS]


def main():
    terms = list(dict.fromkeys(t.strip() for t in os.environ.get("KINGS_TERMS", "").split(",") if t.strip()))
    if not terms:
        raise ValueError("this board needs search terms")
    result = common.output(common.read("whatjobs", queries(terms), common.since_of_run(), page_of, convert,
                                       gap=GAP, max_pages=1))
    if cut:
        result["capped"] = "an answer holds few jobs and has no next page: %d searches filled theirs" % len(cut)
    return result


if __name__ == "__main__":
    common.emit(main)
