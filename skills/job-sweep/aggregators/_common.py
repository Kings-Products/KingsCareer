"""What the aggregator scripts share: polite requests with retries and a deadline, the paged read with progress and
resume, and the printed result (../script-contract.md). A script adds its address, one page, one row and its limits.

It is not a source. A script imports it with the two lines below, because `python3 -I` leaves the script's own folder
off the import path:

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _common as common
"""
import datetime
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request

SECONDS = 540         # the whole run of a script; the runner stops it at 600
TIMEOUT = 25          # one request
ATTEMPTS = 3
LONGEST_WAIT = 120    # a site that asks for more than this is left alone for the day
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept": "application/json"}


class OutOfTime(Exception):
    pass


def deadline_in(seconds=SECONDS):
    return time.monotonic() + seconds


def left(deadline):
    return deadline - time.monotonic()


def get(url, deadline, headers=None, data=None):
    """The answer's bytes. Retries a lost or cut connection, a 429 and a 5xx, and never goes past `deadline`."""
    for attempt in range(ATTEMPTS):
        if left(deadline) <= 0:
            raise OutOfTime("out of time")
        request = urllib.request.Request(url, data=data, headers=dict(UA, **(headers or {})))
        wait = 5 * (attempt + 1)
        try:
            with urllib.request.urlopen(request, timeout=min(TIMEOUT, max(left(deadline), 1))) as answer:
                parts = []
                while True:
                    # read1 hands over what arrived, so a trickling answer can't hold the script past its time.
                    part = answer.read1(65536)
                    if not part:
                        return b"".join(parts)
                    parts.append(part)
                    if left(deadline) <= 0:
                        raise OutOfTime("out of time")
        except urllib.error.HTTPError as error:  # an OSError too, so it comes first
            if error.code != 429 and error.code < 500:
                raise
            asked = (error.headers.get("Retry-After") or "") if error.headers else ""
            wait = int(asked) if asked.isdigit() else 15 * (attempt + 1)
            failure = error
        except (OSError, http.client.HTTPException) as error:  # socket.timeout and a reset connection are OSError
            failure = error
        if attempt == ATTEMPTS - 1 or wait > min(LONGEST_WAIT, left(deadline)):
            raise failure
        time.sleep(wait)


def fetch(url, deadline, headers=None, data=None):
    """`get`, read as JSON."""
    body = get(url, deadline, headers, data)
    try:
        return json.loads(body)
    except ValueError:
        raise ValueError("the answer is not JSON (a web page or a bot check?): %r" % body[:80])


def day(value):
    """YYYY-MM-DD from unix seconds or from an ISO date or time; None when there is none."""
    if isinstance(value, (int, float)) and value:
        return datetime.datetime.fromtimestamp(value, datetime.timezone.utc).date().isoformat()
    return value[:10] if isinstance(value, str) and value else None


def join(values, separator=", "):
    """The texts of a list as one, each once; nulls and other values are left out. None when nothing is left."""
    return separator.join(dict.fromkeys(v for v in values or [] if isinstance(v, str) and v)) or None


def converted(rows, convert):
    """The jobs of a page. A row that can't be read is left out; a page where none can is a changed answer."""
    jobs = []
    for row in rows:
        try:
            job = convert(row)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
        if job.get("link") and isinstance(job["link"], str):
            jobs.append(job)
    if rows and not jobs:
        raise ValueError("no row of the page could be read")
    return jobs


def progress(jobs, resume):
    path = os.environ.get("KINGS_PROGRESS")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"jobs": jobs, "resume": resume}, ensure_ascii=False) + "\n")


def resumed(script):
    """Where an earlier try of this script stopped, from KINGS_RESUME; None on a first try."""
    try:
        state = json.loads(os.environ.get("KINGS_RESUME") or "null")
    except ValueError:
        return None
    return state if isinstance(state, dict) and state.get("script") == script else None


def read(script, queries, since, page_of, convert, max_pages, max_requests=None, gap=2.0, delay_days=0,
         ceiling=False, deadline=None):
    """Reads page 1 of every query, then page 2...: a run cut short still has the newest of each.

    `queries` are the search terms, or [None] for a board that is listed whole. `page_of(query, page, deadline)` gives
    (rows, whether another page may follow). A query ends at its last page, or after two pages in a row entirely older
    than `since`. A job the API shows `delay_days` late keeps its real day in `posted`, with no `date`, so the runner
    doesn't drop it for being older than the last sweep. `ceiling` says `max_pages` is all the API gives, not a choice.

    Returns {"jobs", "whole": every page was read on this try} and, when something was left, "incomplete" (the script
    stopped: someone should read the rest) or "capped" (the API's ceiling: nobody can). The first request of a run
    failing raises; a later one keeps what was read."""
    deadline = deadline or deadline_in()
    cutoff = since and (datetime.date.fromisoformat(since) - datetime.timedelta(delay_days)).isoformat()
    state = resumed(script)
    fresh = state is None
    state = state or {"script": script, "page": 1, "queue": list(queries), "later": [], "old": {}}
    jobs, calls, why, old_end = {}, 0, None, False
    while state["queue"] or state["later"]:
        if not state["queue"]:
            state.update(page=state["page"] + 1, queue=state["later"], later=[])
        page, query = state["page"], state["queue"][0]
        if page > max_pages:
            break
        if (max_requests and calls >= max_requests) or left(deadline) <= 0:
            why = "request limit" if left(deadline) > 0 else "time limit"
            break
        if calls:
            time.sleep(gap)
        calls += 1
        try:
            rows, more = page_of(query, page, deadline)
            found = converted(rows, convert)
            if fresh and calls == 1 and query is None and not rows:
                raise ValueError("the first page is empty")
        except Exception as error:  # whatever it is, the pages already read are worth keeping
            if fresh and calls == 1:
                raise
            why = "page %d failed (%s: %s)" % (page, type(error).__name__, str(error)[:120])
            break
        state["queue"].pop(0)
        kept = []
        for job in found:
            if cutoff and job["date"] and job["date"] < cutoff:
                continue
            if since and job["date"] and job["date"] < since:
                job = dict(job, posted=job["date"], date=None)
            if job["link"] not in jobs:
                jobs[job["link"]] = job
                kept.append(job)
        all_old = bool(cutoff and found) and all(j["date"] and j["date"] < cutoff for j in found)
        streak = state["old"].get(str(query), 0) + 1 if all_old else 0
        state["old"][str(query)] = streak
        # One page of old postings can be an unsorted answer: two in a row end the query.
        if streak >= 2:
            old_end = True
        elif more and rows:
            state["later"].append(query)
        progress(kept, state)
    result = {"jobs": list(jobs.values()), "whole": False}
    unread = len(state["queue"]) + len(state["later"])
    if not unread:
        result["whole"] = fresh and not old_end
        return result
    what = "the board not read to the end" if list(queries) == [None] else \
        "%d of %d searches not read to the end" % (unread, len(queries))
    if why:
        result["incomplete"] = "%s: %s" % (why, what)
    else:
        result["capped" if ceiling else "incomplete"] = "more than %d pages: %s" % (max_pages, what)
    return result


def since_of_run():
    return (os.environ.get("KINGS_SINCE") or "").strip()[:10]


def output(found, total=None):
    """What a script prints: the contract's keys of a `read`."""
    result = {"total": total, "jobs": found["jobs"]}
    result.update({key: found[key] for key in ("incomplete", "capped") if key in found})
    return result


def search(script, page_of, convert, **settings):
    """A board that only answers a search: one per term of KINGS_TERMS, `total` unknown."""
    terms = list(dict.fromkeys(t.strip() for t in os.environ.get("KINGS_TERMS", "").split(",") if t.strip()))
    if not terms:
        raise ValueError("this board needs search terms")
    return output(read(script, terms, since_of_run(), page_of, convert, **settings))


def whole(script, page_of, convert, **settings):
    """A board listed whole, newest first: `total` is its count only when every page of it was read."""
    since = since_of_run()
    found = read(script, [None], since, page_of, convert, **settings)
    return output(found, len(found["jobs"]) if found["whole"] and not since else None)


def emit(main):
    """Prints what `main` returns, or the contract's error."""
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except Exception as error:
        print(json.dumps({"error": "%s: %s" % (type(error).__name__, str(error)[:200])}))
        sys.exit(1)
