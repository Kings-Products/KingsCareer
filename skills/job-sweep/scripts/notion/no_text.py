#!/usr/bin/env python3
"""Tries once more, by cheap ways, every posting the scripts got no text for, and cards all of them: none is only a
line of a file.

Usage: no_text.py <run dir> [--paused HOST ...] [--no-playwright]     (after script_cards.py, before the re-route)

Reads <run>/scripts/no-text.tsv and the cards an earlier run left unread (carry_held.py). A title target_rule.py
drops, a link already in Notion, one rejected on an earlier run and a posting older than the Freshness get no card.
Each one left is read, in this order: by fetch_posting.py; on the employer's own public board, by its exact title,
when the employer is known; in a headless page, only when Playwright is installed and not turned off
(--no-playwright, KINGS_PLAYWRIGHT=off). At most two requests per site at a time with a pause between them, and no
more to a site that answered 403, 429 or a challenge twice. Nothing logs in or gets around a check.

  read     a card like script_cards.py writes
  unread   a card with an empty `description` and `unread: "<why>"`: the re-route's browser sweeper reads it, and
           one nobody reads is held by create_opportunities.py, never a page. A paused site goes straight here.

Each link's outcome is added to <run>/scripts/no-text-done.tsv as it ends, so a run that stopped goes on from
there. Prints the counts: read by script, by the employer's board, headless, unread.
"""
import argparse
import collections
import concurrent.futures
import glob
import json
import os
import re
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.append(os.path.join(HERE, "..", "..", "..", "opportunity-log", "scripts"))
import script_cards  # noqa: E402  first: it puts the folders of the scripts below on the path
import fetch_posting  # noqa: E402
import origin  # noqa: E402
import rejected  # noqa: E402
import sources_run  # noqa: E402
import target_rule  # noqa: E402
import vagas_index  # noqa: E402

PAUSE = 1.0
STOP_AFTER = 2
REFUSED = re.compile(r"returned error: (403|429)")
CHALLENGE = re.compile(r"just a moment|attention required|access denied|verify (that )?you|are you a (human|robot)|captcha", re.I)
# The element of a rendered page that holds the posting alone: never the whole page, with its menus and other jobs.
BLOCK = ", ".join('[%s*="%s" i]' % (a, v) for a in ("class", "id", "data-testid", "data-automation-id")
                  for v in ("job-description", "jobdescription", "job_description"))
# Runs in its own process. Arguments: url, the element's selector, then the sites no request may reach.
RENDER = """
import json, sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
url, selector, blocked = sys.argv[1], sys.argv[2], sys.argv[3:]
def gate(route):
    host = urlsplit(route.request.url).netloc.lower()
    if any(host == b or host.endswith("." + b) for b in blocked):
        route.abort()
    else:
        route.continue_()
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.route("**/*", gate)
    response = page.goto(url, wait_until="domcontentloaded", timeout=30000)
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass
    element = page.query_selector(selector)
    print(json.dumps({"status": response.status if response else 0, "url": page.url, "title": page.title(),
                      "html": page.content(), "block": element.inner_html() if element else "",
                      "password": bool(page.query_selector("input[type=password]"))}))
    browser.close()
"""


def read(link):
    """(posting or None, what fetch_posting.py said on stderr)."""
    try:
        out = subprocess.run([sys.executable, "-I", script_cards.FETCH, link], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None, ""
    try:
        data = json.loads(out.stdout)
    except ValueError:
        return None, out.stderr or ""
    return (data if data.get("text") else None), out.stderr or ""


def render(link, blocked):
    """The rendered page as {status, url, title, html, block, password}, or None."""
    try:
        out = subprocess.run([sys.executable, "-I", "-c", RENDER, link, BLOCK, *blocked], capture_output=True,
                             text=True, timeout=90)
        return json.loads(out.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def within(link, hosts):
    """Whether the link is on one of these sites; lnkd.in is LinkedIn's own shortener."""
    site = origin.host(link)
    site = "linkedin.com" if site == "lnkd.in" else site
    return any(site == h or site.endswith("." + h) for h in hosts)


class Sites:
    """The manners towards each site, shared by the three ways of reading."""

    def __init__(self):
        self.refusals = collections.Counter()
        self.pages = {}

    def stopped(self, link):
        return self.refusals[origin.host(link)] >= STOP_AFTER

    def refuse(self, link):
        self.refusals[origin.host(link)] += 1

    def ask(self, link, call):
        """`call(link)` in the site's turn, with a pause after it; None for a site that was stopped."""
        with script_cards.site_slot(link):
            if self.stopped(link):
                return None
            answer = call(link)
            time.sleep(PAUSE)
            return answer

    def text(self, link):
        """(posting or None, why not)."""
        answer = self.ask(link, read)
        if answer is None:
            return None, "the site refused twice before"
        posting, error = answer
        refused = None if posting else REFUSED.search(error)
        if refused:
            self.refuse(link)
            return None, "the site refused (HTTP %s)" % refused.group(1)
        return posting, ""

    def get(self, url):
        """origin.fetch for the employers' boards: one request per address, and the same manners."""
        if url not in self.pages:
            answer = self.ask(url, origin.fetch)
            if answer is None:
                return 429, url, ""
            if answer[0] in (403, 429):
                self.refuse(url)
            self.pages[url] = answer
        return self.pages[url]


def board_posting(sites, title, place, paused):
    """The URL of the one posting with this exact title on the employer's own board, or None. Several copies are
    told apart by the place only."""
    same = origin.on_company_board(title, sites.get)
    if len(same) > 1:
        place = (place or "").casefold()
        here = [c for c in same if place and c["location"]
                and (c["location"].casefold() in place or place in c["location"].casefold())]
        same = here if len(here) == 1 else []
    return same[0]["url"] if same and not within(same[0]["url"], paused) else None


def headless(sites, link, title, paused):
    """(posting or None, why not) from a rendered page."""
    page = sites.ask(link, lambda url: render(url, [*paused, "linkedin.com"]) or {})
    if not page:
        return None, "the headless page did not load"
    status, landed = page.get("status") or 0, page.get("url") or link
    if status in (403, 429) or CHALLENGE.search(page.get("title") or ""):
        sites.refuse(link)
        return None, "the site refused the headless page (HTTP %s)" % status
    if status == 401:
        return None, "asks for a login"
    if status >= 400:
        return None, "HTTP %d" % status
    markup = page.get("html") or ""
    if not origin.is_list(landed) and origin.names_role(title, landed, markup):
        posting = fetch_posting.posting_data(markup)
        if not posting:
            text = fetch_posting.to_markdown(page.get("block") or "")
            posting = {"text": text} if len(text) >= target_rule.SNIPPET else None
        if posting and posting.get("text"):
            return posting, ""
    return None, "asks for a login" if page.get("password") else "no posting text on the page"


def attempt(sites, source, job, company, paused, browser):
    """(how, posting, url, why): how is "script", "board", "headless" or "unread"; url is where the text was."""
    link = job["link"]
    if within(link, paused):
        return "unread", None, link, "%s is paused" % origin.host(link)
    posting, why = sites.text(link)
    if posting:
        return "script", posting, link, ""
    title = f"{company} → {job['title']}" if company else job["title"]
    if company:
        url = board_posting(sites, title, job.get("location"), paused)
        if url:
            posting, said = sites.text(url)
            if posting:
                return "board", posting, url, ""
            why = why or said
    # A site that refused gets no second kind of request; LinkedIn shows a browser with no session a sign-in wall.
    if browser and not why and not within(link, ["linkedin.com"]) and link.startswith(("http://", "https://")):
        with browser:
            posting, why = headless(sites, link, title, paused)
        if posting:
            return "headless", posting, link, ""
    return "unread", None, link, why or "no script reads it"


def dropped_by_title(target, board, title):
    """What script_cards.py drops, and for a job site what refine_cards.py would: no text is needed for that."""
    if target.other_stack_only(title) or target.has_check_word(title) and not target.check_title(title):
        return True
    return not board and not target.check_title(title) and not target.is_target_role(title)


def lines(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [line.rstrip("\n").split("\t") for line in f if line.strip()]


def write(path, card):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run")
    parser.add_argument("--paused", nargs="*", default=[])
    parser.add_argument("--no-playwright", action="store_true")
    opts = parser.parse_args(argv)
    run = opts.run
    cards_dir, done_path = os.path.join(run, "cards"), os.path.join(run, "scripts", "no-text-done.tsv")
    os.makedirs(cards_dir, exist_ok=True)
    os.makedirs(os.path.join(run, "scripts"), exist_ok=True)
    target, day = target_rule.load(), rejected.run_date(run)
    ledger, closed = rejected.ledger(day), vagas_index.closed_pages()
    done = {row[0]: row[1] for row in lines(done_path) if len(row) > 1}
    board_type = script_cards.schema("sources").option("type", "board")

    try:
        with open(os.path.join(run, "scripts", "script-results.json"), encoding="utf-8") as f:
            listed = {j["link"]: (r, j) for r in json.load(f) for j in r.get("jobs", [])}
    except (OSError, ValueError):
        listed = {}
    carded, work = set(), {}
    for path in sorted(glob.glob(os.path.join(cards_dir, "*.json"))):
        card = target_rule.load_card(path)
        if card is None:
            continue
        link = card.get("link")
        carded.add(link)
        if link and link not in done and rejected.unread(card):
            job = {"link": link, "title": card.get("title", "").split("→", 1)[-1].strip(), "location": card.get("local")}
            work[link] = (path, card, {"name": card.get("source")}, job)

    outcomes, dropped, old = [], [], []
    new = []
    for row in lines(os.path.join(run, "scripts", "no-text.tsv")):
        link = row[0]
        if link in done or link in carded or any(link == other for other, _ in new):
            continue
        source, job = listed.get(link) or ({"name": row[1]}, {"link": link, "title": row[2]})
        new.append((link, (source, job)))
    seen = script_cards.known([link for link, _ in new]) if new else set()
    for link, (source, job) in new:
        if dropped_by_title(target, source.get("type") == board_type, job["title"]):
            outcomes.append((link, "title"))
            dropped.append((link, source["name"], job["title"], "not the target title"))
        elif rejected.job_key(link) in ledger:
            outcomes.append((link, "rejected"))
        elif link in seen:
            outcomes.append((link, "known"))
            with open(os.path.join(run, "known-by-link.tsv"), "a", encoding="utf-8") as f:
                f.write(f"{link}\t{source['name']}\t{job['title']}\n")
        elif target.too_old(job.get("date"), day) and vagas_index.link_key(link) not in closed:
            outcomes.append((link, "old"))
            old.append(("old", link, job["title"], source["name"]))
        else:
            work[link] = (None, None, source, job)
    target_rule.log_dropped(run, dropped)

    sites = Sites()
    browser = threading.Semaphore(sources_run.PLAYWRIGHT_WORKERS) \
        if work and sources_run.playwright_ready(not opts.no_playwright) else None
    lock = threading.Lock()

    def finish(log, link, how):
        log.write(f"{link}\t{how}\n")
        log.flush()
        done[link] = how

    def one(link):
        path, card, source, job = work[link]
        company = card.get("empresa") if card else script_cards.card_of(source, job, {})["empresa"]
        try:
            how, posting, url, why = attempt(sites, source, job, company, opts.paused, browser)
        except Exception as error:  # one odd posting never stops the others
            how, posting, url, why = "unread", None, link, "failed: %s" % str(error)[:200]
        posting = posting or {}
        with lock:
            if how != "unread" and url != link and rejected.job_key(url) in ledger:
                how = "rejected"
            elif how != "unread" and not card and target.too_old(posting.get("posted_at"), day) \
                    and vagas_index.link_key(link) not in closed:
                how = "old"
                rejected.record([("old", link, job["title"], source["name"])], day)
            else:
                if card is None:
                    card = script_cards.card_of(source, job, posting)
                    path = os.path.join(cards_dir, card["slug"] + ".json")
                    # The title alone doesn't decide it: `target_rule.py check` reads the text and does.
                    if target.check_title(job["title"]):
                        card["check_description"] = True
                elif posting:
                    fresh = script_cards.card_of(source, job, posting)
                    card.update(description=fresh["description"], description_header=fresh["description_header"],
                                local=card.get("local") or fresh["local"], criacao=card.get("criacao") or fresh["criacao"])
                if how == "unread":
                    card["unread"] = why
                    if within(link, opts.paused):
                        card["origin"] = {"status": "paused", "url": None, "hops": [], "why": why}
                else:
                    card.pop("unread", None)
                if url != link:
                    card.update(link=url, via=list(dict.fromkeys([*(card.get("via") or []), link])),
                                origin={"status": "found", "url": url, "hops": [link],
                                        "why": "same title on the company's own board"})
                write(path, card)
            finish(log, link, how)

    with open(done_path, "a", encoding="utf-8") as log:
        for link, how in outcomes:
            finish(log, link, how)
        rejected.record(old, day)
        with concurrent.futures.ThreadPoolExecutor(script_cards.WORKERS) as pool:
            list(pool.map(one, work))
    n = collections.Counter(done.values())
    print(f"no-text postings: {n['script']} read by script, {n['board']} by the employer's board, {n['headless']} "
          f"headless, {n['unread']} unread ({n['title']} dropped by their title, {n['known']} already in Notion, "
          f"{n['rejected']} rejected on an earlier run, {n['old']} too old)")


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(HERE, "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
