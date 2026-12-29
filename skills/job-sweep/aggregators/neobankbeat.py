# neobankbeat (https://www.neobankbeat.com/jobs/), openings at digital banks and other fintech companies, taken from
# the companies' own hiring systems, read from the one file the site publishes: /jobs/data.json
# Terms (https://www.neobankbeat.com/llms.txt and robots.txt): an open, MIT-licensed data set made to be read by
# programs; credit neobankbeat.
# The whole board is one file, refreshed about once a week; the jobs since KINGS_SINCE are kept, and a file generated
# before it gives none. Some rows have no date: those are always kept.
# timeout: 600
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://www.neobankbeat.com/jobs/data.json"
DELAY_DAYS = 7        # days a posting can wait for the weekly refresh


def build():
    return API


def parse(answer, since):
    """The rows; none when the file is older than `since`, as everything in it was there to be read before."""
    if not answer["jobs"]:
        raise ValueError("the file has no jobs")
    generated = common.day(answer.get("generated"))
    return [] if since and generated and generated < since else answer["jobs"]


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
