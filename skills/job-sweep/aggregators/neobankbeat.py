# neobankbeat (https://www.neobankbeat.com/jobs/), openings at digital banks and other fintech companies, taken from
# the companies' own hiring systems, read from the one file the site publishes: /jobs/data.json
# Terms (https://www.neobankbeat.com/llms.txt and robots.txt): an open, MIT-licensed data set made to be read by
# programs; credit neobankbeat.
# The whole board is one file, refreshed often; the jobs since KINGS_SINCE are kept, and a file generated more than two
# days before it gives none. Some rows have no date: those are always kept.
# timeout: 600
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://www.neobankbeat.com/jobs/data.json"
DELAY_DAYS = 7        # days a posting can wait for a refresh, when one is a week apart
STALE_DAYS = 2        # how far before the window the file may be dated and still be read


def build():
    return API


def parse(answer, since):
    """The rows; none when the file is older than `since`, as everything in it was there to be read before."""
    if not answer["jobs"]:
        raise ValueError("the file has no jobs")
    generated = common.day(answer.get("generated"))
    if since and generated:
        oldest = datetime.date.fromisoformat(since) - datetime.timedelta(STALE_DAYS)
        if generated < oldest.isoformat():
            return []
    return answer["jobs"]


def convert(row):
    mode = row.get("wp")
    return {"title": row.get("title") or "", "link": row.get("url") or "", "company": row.get("company"),
            "location": row.get("location") or None, "remote": mode == "remote" if mode else None,
            "date": common.day(row.get("posted"))}


def page_of(query, page, deadline):
    """(rows, whether another page may follow). One file: neither argument is used."""
    return parse(common.fetch(build(), deadline), common.since_of_run()), False


def main():
    since = common.since_of_run()
    # A query that is not None: no rows is a normal answer here.
    found = common.read("neobankbeat", [""], since, page_of, convert, max_pages=1, delay_days=DELAY_DAYS)
    return common.output(found, len(found["jobs"]) if found["whole"] and not since else None)


if __name__ == "__main__":
    common.emit(main)
