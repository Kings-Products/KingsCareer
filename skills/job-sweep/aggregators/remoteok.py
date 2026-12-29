# Remote OK (https://remoteok.com), remote jobs, read through its public feed: https://remoteok.com/api
# Terms (the feed's first entry and https://remoteok.com/legal): link back to the job's page on Remote OK with a
# followed link, name Remote OK as the source, and don't use its logo.
# The feed is the 100 newest jobs, with no search and no pages: they are all read.
# timeout: 600
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://remoteok.com/api"


def build():
    return API


oldest = []               # the day of the feed's oldest job


def parse(answer):
    """The feed's jobs: its first entry is the terms, not a job."""
    return [row for row in answer if not (isinstance(row, dict) and "legal" in row)]


def convert(row):
    return {"title": row.get("position") or "", "link": row.get("url") or "", "company": row.get("company"),
            "location": row.get("location") or None, "remote": True, "date": common.day(row.get("date"))}


def page_of(query, page, deadline):
    """(rows, whether another page may follow). One feed: neither argument is used."""
    rows = parse(common.fetch(build(), deadline))
    oldest[:] = sorted(str(row["date"])[:10] for row in rows if isinstance(row, dict) and row.get("date"))[:1]
    return rows, False


def main():
    since = common.since_of_run()
    found = common.read("remoteok", [None], since, page_of, convert, max_pages=1)
    result = common.output(found)
    # The window reaches further back than the feed does.
    if not since or (oldest and oldest[0] >= since):
        common.capped(result, "the feed holds the 100 newest jobs only")
    return result


if __name__ == "__main__":
    common.emit(main)
