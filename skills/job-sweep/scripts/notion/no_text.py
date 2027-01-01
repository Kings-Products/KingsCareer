#!/usr/bin/env python3
"""Tries once more, by cheap ways, every posting the scripts got no text for, and cards all of them: none is only a
line of a file.

Usage: no_text.py <run dir> [--paused HOST ...] [--no-playwright]     (after script_cards.py, before the re-route)

Reads <run>/scripts/no-text.tsv and the cards an earlier run left unread (carry_held.py). A title target_rule.py
drops, a link already in Notion, one rejected on an earlier run and a posting older than the Freshness get no card.
Each one left is read, in this order: by fetch_posting.py; on the employer's own public board, by its exact title,
when the employer is known; in a headless page, only when Playwright is installed and not turned off
(--no-playwright, KINGS_PLAYWRIGHT=off). One request at a time per site (its subdomains included) with a pause
between them, and no more to a site that answered 401, 403, 429, 503, 999 or a challenge twice; LinkedIn once, by any
step of the run. The address asked first, and every address the headless page asks for, must be public;
fetch_posting.py follows redirects on http(s) without that check. Nothing logs in or gets around a check.

  read     a card like script_cards.py writes
  closed   no card: the page says it takes no more applications and the employer's board doesn't list it
  unread   a card with an empty `description` and `unread: "<why>"`: the re-route's browser sweeper reads it, and
           one nobody reads is held by create_opportunities.py, never a page. A paused site goes straight here.

Each job's outcome is added to <run>/scripts/no-text-done.tsv as it ends, so a run that stopped goes on from
there. Run again after origin.py: an unread card whose link became the original posting is read there. Prints the counts: read by script, by the employer's board, headless, unread.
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
import carry_held  # noqa: E402
import fetch_posting  # noqa: E402
import known_links  # noqa: E402
import origin  # noqa: E402
import rejected  # noqa: E402
import sources_run  # noqa: E402
import target_rule  # noqa: E402
import vagas_index  # noqa: E402
from career_profile import data_source_or_none  # noqa: E402
from public_address import public, resolves  # noqa: E402

PAUSE = 1.0
STOP_AFTER = 2
STATUSES = (401, 403, 429, 503, 999)  # 999 is how LinkedIn refuses
REFUSED = re.compile(r"returned error: (%s)\b" % "|".join(map(str, STATUSES)))
CHALLENGE = re.compile(r"just a moment|attention required|access denied|verify (that )?you|are you a (human|robot)|captcha", re.I)
# The element of a rendered page that holds the posting alone: never the whole page, with its menus and other jobs.
BLOCK = ", ".join('[%s*="%s" i]' % (a, v) for a in ("class", "id", "data-testid", "data-automation-id")
                  for v in ("job-description", "jobdescription", "job_description"))
PAGE = os.path.join(HERE, "headless_page.py")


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
        out = subprocess.run([sys.executable, "-I", PAGE, link, BLOCK, *blocked], capture_output=True, text=True,
                             timeout=90)
        return json.loads(out.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def within(link, hosts):
    """Whether the link is on one of these sites; lnkd.in is LinkedIn's own shortener."""
    site = origin.host(link)
    site = "linkedin.com" if site == "lnkd.in" else site
    return any(site == h or site.endswith("." + h) for h in hosts)


def domain(link):
    """The registrable domain, near enough: a site's limits cover its subdomains."""
    labels = origin.host(link).split(".")
    # Tenants of a shared hiring system count as one site on purpose: they share its limits.
    keep = 3 if len(labels) > 2 and len(labels[-1]) == 2 and len(labels[-2]) <= 3 else 2
    return ".".join(labels[-keep:])


class Sites:
    """The manners towards each site, shared by the three ways of reading: one request at a time, none after it
    refused twice (once for LinkedIn, by any step of the run)."""

    def __init__(self, run):
        self.run = run
        self.refusals = collections.Counter()
        self.codes, self.pages, self.locks = {}, {}, {}
        self.lock = threading.Lock()

    def stopped(self, link):
        if within(link, ["linkedin.com"]):
            return rejected.linkedin_refused(self.run)
        return self.refusals[domain(link)] >= STOP_AFTER

    def refuse(self, link, code):
        self.refusals[domain(link)] += 1
        self.codes[domain(link)] = code
        if within(link, ["linkedin.com"]):
            rejected.note_linkedin_refusal(self.run)

    def code(self, link):
        """The status this link's site refused with, or None."""
        if within(link, ["linkedin.com"]) and rejected.linkedin_refused(self.run):
            return self.codes.get(domain(link), 999)
        return self.codes.get(domain(link))

    def ask(self, link, call, refusal):
        """`call(link)` in the site's turn, with a pause after it; None for a site that was stopped. `refusal` reads
        the status of a refusal from the answer: counted before the turn ends, so the next one already knows."""
        with self.lock:
            turn = self.locks.setdefault(domain(link), threading.Lock())
        with turn:
            if self.stopped(link):
                return None
            answer = call(link)
            code = refusal(answer)
            if code:
                self.refuse(link, code)
            time.sleep(PAUSE)
            return answer

    def text(self, link):
        """(posting or None, why not)."""
        def refusal(answer):
            found = None if answer[0] else REFUSED.search(answer[1])
            return int(found.group(1)) if found else None
        answer = self.ask(link, read, refusal)
        if answer is None:
            return None, "the site refused before"
        posting, code = answer[0], refusal(answer)
        return posting, "the site refused (HTTP %d)" % code if code else ""

    def get(self, url):
        """origin.fetch for the employers' boards: one request per address, and the same manners."""
        if url not in self.pages:
            answer = self.ask(url, origin.fetch, lambda got: got[0] if got[0] in STATUSES else None)
            if answer is None:
                return 429, url, ""
            self.pages[url] = answer
        return self.pages[url]


def board_posting(sites, title, place, paused):
    """(URL, listed) for this exact title on the employer's own board. Several copies are told apart by the place
    only: with no single one to point at, or one on a paused site, the URL is None and `listed` still says the title is there."""
    same = origin.on_company_board(title, sites.get)
    listed = bool(same)
    place = (place or "").casefold()

    def there(copy):
        other = (copy["location"] or "").casefold()
        return bool(place and other) and (other in place or place in other)
    if len(same) > 1:
        same = [c for c in same if there(c)]
    elif same and place and same[0]["location"] and not there(same[0]):
        same = []   # the only one is somewhere else: another opening
    url = same[0]["url"] if len(same) == 1 and not within(same[0]["url"], paused) else None
    return url, listed


def headless(sites, link, title, paused):
    """(posting or None, why not) from a rendered page."""
    blocked = [*paused, "linkedin.com", "lnkd.in"]

    def refusal(page):
        status = page.get("status") or 0
        return status or 403 if status in STATUSES or CHALLENGE.search(page.get("title") or "") else None
    page = sites.ask(link, lambda url: render(url, blocked) or {}, refusal)
    if not page:
        return None, "the headless page did not load"
    status, landed = page.get("status") or 0, page.get("url") or link
    if refusal(page):
        return None, "the site refused the headless page (HTTP %s)" % status
    if within(landed, blocked) or not public(landed):
        return None, "leads to a site this step does not open"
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
    """(how, posting, url, why): how is "script", "board", "headless", "closed" or "unread"; url is where the text was."""
    link = job["link"]
    if within(link, paused):
        return "unread", None, link, "%s is paused" % origin.host(link)
    if not public(link):
        return "unread", None, link, "not a public web address" if resolves(link) else "could not resolve"
    posting, why = sites.text(link)
    closed = bool(posting and posting.get("closed"))
    if posting and not closed:
        return "script", posting, link, ""
    place = job.get("location")
    if closed:   # its page still says whose it is and where
        company, place = company or posting.get("company"), place or posting.get("location")
    title = f"{company} → {job['title']}" if company else job["title"]
    url, listed = None, False
    if company:
        url, listed = board_posting(sites, title, place, paused)
        if url and public(url):
            posting, said = sites.text(url)
            if posting:
                return "board", {**posting, "company": posting.get("company") or company}, url, ""
            why = why or said
    if closed and listed:
        return "unread", {"company": company}, url or link, "closed on LinkedIn, but the employer's board still lists it"
    if closed:
        return "closed", None, link, ""
    # A site that refused gets no second kind of request; LinkedIn shows a browser with no session a sign-in wall.
    if browser and not why and not within(link, ["linkedin.com"]):
        with browser:
            posting, why = headless(sites, link, title, paused)
        if posting:
            return "headless", posting, link, ""
    return "unread", None, link, why or "no script reads it"


def known(links):
    """Those already recorded: pages of a Notion pipeline, else rows of the markdown one."""
    if data_source_or_none("opportunities"):
        return script_cards.known(links)
    rows = known_links.index([known_links.default_file()])
    return {link for link in links if vagas_index.link_key(link) in rows}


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
    done = script_cards.done_ids(run)
    board_type = script_cards.schema("sources").option("type", "board")

    carded, work = set(), {}
    for path in sorted(glob.glob(os.path.join(cards_dir, "*.json"))):
        card = target_rule.load_card(path)
        if card is None:
            continue
        link, title = card.get("link") or "", card.get("title") or ""
        carded |= {script_cards.job_id(u, title) for u in [link, *(card.get("via") or [])] if u}
        key = script_cards.job_id(link, title)
        if link and key not in done and rejected.unread(card):
            job = {"link": link, "title": title.split("→", 1)[-1].strip(), "location": card.get("local")}
            work[key] = (path, card, {"name": card.get("source")}, job)

    outcomes, dropped, old = [], [], []
    new = {}
    for source, job in script_cards.no_text_jobs(run):
        key = script_cards.job_id(job["link"], job["title"])
        if key not in done and key not in carded:
            new.setdefault(key, (source, job))
    seen = known([job["link"] for _, job in new.values()]) if new else set()
    for key, (source, job) in new.items():
        link = job["link"]
        if script_cards.dropped_by_title(target, source.get("type") == board_type, job["title"]):
            outcomes.append((key, "title"))
            dropped.append((link, source["name"], job["title"], "not the target title"))
        elif rejected.job_key(link) in ledger:
            outcomes.append((key, "rejected"))
        elif link in seen:
            outcomes.append((key, "known"))
            with open(os.path.join(run, "known-by-link.tsv"), "a", encoding="utf-8") as f:
                f.write(f"{link}\t{source['name']}\t{job['title']}\n")
        elif target.too_old(job.get("date"), day) and vagas_index.link_key(link) not in closed:
            outcomes.append((key, "old"))
            old.append(("old", link, job["title"], source["name"]))
        else:
            work[key] = (None, None, source, job)
    target_rule.log_dropped(run, dropped)

    sites = Sites(run)
    browser = threading.Semaphore(sources_run.PLAYWRIGHT_WORKERS) \
        if work and sources_run.playwright_ready(not opts.no_playwright) else None
    lock = threading.Lock()

    def finish(log, key, how):
        log.write(f"{key}\t{how}\n")
        log.flush()
        done[key] = how

    def one(key):
        path, card, source, job = work[key]
        link = job["link"]
        company = card.get("empresa") if card else script_cards.card_of(source, job, {})["empresa"]
        try:
            how, posting, url, why = attempt(sites, source, job, company, opts.paused, browser)
        except Exception as error:  # one odd posting never stops the others
            how, posting, url, why = "unread", None, link, "failed: %s" % str(error)[:200]
        posting = posting or {}
        with lock:
            if how != "unread" and url != link and rejected.job_key(url) in ledger:
                how = "rejected"
                if card:
                    os.makedirs(os.path.join(run, "cards-rejected"), exist_ok=True)
                    os.replace(path, os.path.join(run, "cards-rejected", os.path.basename(path)))
            elif how == "closed":
                rejected.record([("closed", link, job["title"], source["name"])], day)
                if card:
                    os.makedirs(os.path.join(run, "cards-rejected"), exist_ok=True)
                    os.replace(path, os.path.join(run, "cards-rejected", os.path.basename(path)))
            elif how != "unread" and not card and target.too_old(posting.get("posted_at"), day) \
                    and vagas_index.link_key(link) not in closed:
                how = "old"
                rejected.record([("old", link, job["title"], source["name"])], day)
            else:
                if card is None:
                    card = script_cards.card_of(source, job, posting)
                    path = os.path.join(cards_dir, carry_held.free_name(cards_dir, card["slug"] + ".json"))
                    # The title alone doesn't decide it: `target_rule.py check` reads the text and does.
                    if target.check_title(job["title"]):
                        card["check_description"] = True
                elif posting:
                    fresh = script_cards.card_of(source, job, posting)
                    card.update(description=fresh["description"], description_header=fresh["description_header"],
                                local=card.get("local") or fresh["local"], criacao=card.get("criacao") or fresh["criacao"])
                    if fresh["empresa"] and not card.get("empresa"):
                        card.update(empresa=fresh["empresa"], title=f"{fresh['empresa']} → {job['title']}")
                if how == "unread":
                    card["unread"] = why
                    if within(link, opts.paused):
                        card["origin"] = {"status": "paused", "url": None, "hops": [], "why": why}
                    elif sites.code(link):
                        # origin.py leaves a card that has an origin alone, and reads the status from `why`.
                        card["origin"] = {"status": "agent", "url": None, "hops": [],
                                          "why": "HTTP %d at %s" % (sites.code(link), link)}
                else:
                    card.pop("unread", None)
                    if (card.get("origin") or {}).get("status") == "agent":
                        card.pop("origin")
                    # The text is this link's: target_rule.py does not download it again.
                    card["origin_read"] = url
                if url != link:
                    card.update(link=url, via=list(dict.fromkeys([*(card.get("via") or []), link])),
                                origin={"status": "found", "url": url, "hops": [link],
                                        "why": "same title on the company's own board"})
                write(path, card)
            finish(log, key, how)

    with open(done_path, "a", encoding="utf-8") as log:
        for key, how in outcomes:
            finish(log, key, how)
        rejected.record(old, day)
        with concurrent.futures.ThreadPoolExecutor(script_cards.WORKERS) as pool:
            list(pool.map(one, work))
    n = collections.Counter(done.values())
    print(f"no-text postings: {n['script']} read by script, {n['board']} by the employer's board, {n['headless']} "
          f"headless, {n['unread']} unread ({n['title']} dropped by their title, {n['known']} already in Notion, "
          f"{n['rejected']} rejected on an earlier run, {n['old']} too old, {n['closed']} closed)")


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(HERE, "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
