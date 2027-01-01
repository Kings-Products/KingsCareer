#!/usr/bin/env python3
"""Points every sweep card at the pages and cards it may duplicate, without deciding anything.

Usage: sweep_candidates.py <run dir>      (the folder holding cards/*.json; see card-format.md)

Reads every card and the whole Opportunities table once. A card whose link (or post) is already the Link or
Post of a page is the same posting for sure: its file is deleted here and listed in <run>/known-by-link.tsv,
with no agent involved; so is a second card with the same link inside the run (the first one stays). The link is
the posting's origin once `origin.py` ran, so an aggregator's copy is caught here too: when the page doesn't know the
aggregator's link yet, or is closed while the posting showed up again, the card stays with `verdict: "same-origin"`
and the create script updates that page. Every
other card gets a `candidates` list:
an existing page or another card of the same run with the same link key, the same company + role, the
same role in the same country, or the same company with a similar role (titles that differ only by a tag,
a level word or a place: "[Platform] Senior iOS Engineer" / "iOS Engineer (KMP)" / "Desenvolvedor iOS - SP"),
or any other page of the same named company. A card nobody read (no_text.py) gets an empty list and is in no other card's.
A card with an empty list is new for sure; the `sweep-verifier` agent only compares
the cards that have candidates. Each page candidate carries its `created` date: a page created on the run's date can
absorb the card (a country copy to merge), and an earlier one goes to the card's `previous`, for the create script
to join or record again. Prints a summary: how many cards, how many with candidates.

The posting texts of existing pages are fetched once, in parallel, before the comparison (a first pass only
collects which pages it will need), and cached in <run>/bodies/.
"""
import collections
import glob
import json
import os
import re
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vagas_index import index_items, link_key, role_key  # noqa: E402
from link_keys import company_key, same_job  # noqa: E402
from career_profile import schema  # noqa: E402
from notion_schema import normalize_card  # noqa: E402
import rejected  # noqa: E402


def same_company(title, empresa=""):
    """The company without its article: "The Acme Depot" is worth comparing with "Acme Depot". Only here, where the
    `sweep-verifier` agent decides: two employers may differ in nothing else."""
    key = company_key(title, empresa)
    return re.sub(r"^the (?=.)", "", key)


def unnamed_keys():
    """What same_company gives for a staffing post that names no client: the template's "value not in the record"
    text, folded to ASCII or with each other character turned into a space, as the sources spell it."""
    text = schema("opportunities").text("not_recorded").lower()
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return {re.sub(r"[\W_]+", " ", folded).strip(), re.sub(r"[^a-z0-9]+", " ", text).strip(), ""}


UNNAMED = unnamed_keys()
# A role + country key with at most this many matches is specific enough to need no text check.
RARE_MATCHES = 3


def keys(title, link, countries, empresa=""):
    rkey, ckey = role_key(title), same_company(title, empresa)
    out = []
    if link_key(link):
        out.append(("link", link_key(link)))
    if rkey and ckey:
        out.append(("company+role", ckey + "|" + rkey))
    for country in countries:
        if rkey and country:
            out.append(("role+country", rkey + "|" + country))
    return out


# Words that don't tell two roles apart: level, mode, place and filler.
NOISE = set("""senior sr sênior s nior pleno mid junior jr remote remoto remota hybrid híbrido presencial onsite
full time fulltime contract contractor pj clt b2b the a an of de da do e and to for with com em para work
trabalho latam apac emea brazil brasil brazilian sp rj são paulo global worldwide anywhere""".split())


def role_words(title):
    role = re.sub(r"\[[^\]]*\]", " ", title.split("→", 1)[-1].lower())
    return {w for w in re.findall(r"[a-z0-9áéíóúâêôãõç]+", role) if w not in NOISE and not w.isdigit()}


def similar(a, b):
    """At least 2/3 of the shorter title's meaningful words appear in the other one."""
    wa, wb = role_words(a), role_words(b)
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 2 / 3


def lines(text):
    """The posting's own sentences, normalized, without the short ones that every posting shares."""
    return {re.sub(r"[^a-z0-9áéíóúâêôãõç]+", " ", line.lower()).strip() for line in (text or "").splitlines() if len(line.strip()) > 40}


def same_text(a, b):
    """At least 60% of the shorter posting's lines appear in the other one."""
    la, lb = lines(a), lines(b)
    return bool(la and lb) and len(la & lb) / min(len(la), len(lb)) >= 0.6


# Page bodies fetched side by side; Notion allows about 3 requests per second.
FETCH_WORKERS = 3
# Set by the collecting pass: page_text records the id and answers "" instead of fetching.
WANTED = None


def page_text(run, page_id):
    """The job-description section of an existing page, read once per run and cached next to the cards."""
    cache = os.path.join(run, "bodies", page_id + ".md")
    if WANTED is not None:
        if not os.path.exists(cache):
            WANTED.add(page_id)
        return ""
    if not os.path.exists(cache):
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        out = subprocess.run(["perl", "-e", "alarm 60; exec @ARGV", "ntn", "pages", "get", page_id],
                             stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout
        with open(cache, "w", encoding="utf-8") as f:
            heading = schema("opportunities").text("description")
            f.write(out[out.find(heading):] if heading in out else "")
    return open(cache, encoding="utf-8").read()


def main():
    if {"-h", "--help"} & set(sys.argv[1:]):   # never taken for a run folder
        print(__doc__)
        return
    run = sys.argv[1]
    paths = sorted(glob.glob(os.path.join(run, "cards", "*.json")))
    cards = {p: normalize_card(json.load(open(p, encoding="utf-8"))) for p in paths}

    known = collections.defaultdict(list)
    by_company = collections.defaultdict(list)
    items = index_items()

    # Same link = same posting: decided here, without the `sweep-verifier` agent. A repeated title with another link is
    # not dropped (two openings can share a title), it goes on to the candidate checks below.
    closed = {schema("opportunities").option("status", key) for key in ("closed", "expired")}
    page_by_link, page_links = {}, collections.defaultdict(set)
    for item in items:
        for key in (item["lkey"], link_key(item["post"]), *item["copies"].split()):
            if key:
                page_by_link.setdefault(key, item)
                page_links[item["id"]].add(key)
    first_in_run, dropped, same_origin = {}, [], 0
    # A card nobody read comes last: of two with one link, the one with the text stays.
    for path, card in sorted(cards.items(), key=lambda item: (rejected.unread(item[1]), item[0])):
        name = os.path.basename(path)
        card_keys = {link_key(card.get("link") or ""), link_key(card.get("post") or "")} - {""}
        match = next((k for k in card_keys if k in page_by_link or k in first_in_run), None)
        if match and not same_job(card.get("link"), card["title"],
                                  page_by_link[match]["title"] if match in page_by_link else first_in_run[match][1]):
            match = None
        if match is None:
            for key in card_keys:
                first_in_run[key] = (name, card["title"])
            continue
        page = page_by_link.get(match)
        extra = [u for u in card.get("via") or [] if link_key(u)]
        if page and (page["status"] in closed or any(link_key(u) not in page_links[page["id"]] for u in extra)):
            card.update(verdict="same-origin", merge_into=page["id"], candidates=[])
            with open(path, "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)
            same_origin += 1
            del cards[path]
            continue
        if not page and extra:
            # The first card of the run keeps the links of its copies: the next sweep then knows them all.
            first_path = os.path.join(run, "cards", first_in_run[match][0])
            first = cards[first_path]
            first["via"] = list(dict.fromkeys((first.get("via") or []) + extra))
        same = (page["id"], page["title"]) if page else ("card:" + first_in_run[match][0], first_in_run[match][1])
        dropped.append((name, card["title"], *same))
        os.remove(path)
        del cards[path]
    with open(os.path.join(run, "known-by-link.tsv"), "a", encoding="utf-8") as f:
        for row in dropped:
            f.write("\t".join(row) + "\n")
    ckey_of = {}
    for item in items:
        ckey_of[item["id"]] = same_company(item["title"], item["company"])
        by_company[ckey_of[item["id"]]].append(item)
    for item in items:
        countries = [c for c in item["country"].split(",") if c]
        for k in keys(item["title"], item["link"], countries, item["company"]):
            known[k].append({"kind": "notion", "id": item["id"], "title": item["title"], "link": item["link"],
                             "pais": item["country"], "local": item["local"], "status": item["status"],
                             "created": item["created"]})
    in_run = collections.defaultdict(list)
    # A card nobody read is compared with nothing: a verifier could not judge it, or drop a readable copy for it.
    readable = {path: card for path, card in cards.items() if not rejected.unread(card)}
    for path, card in readable.items():
        for k in keys(card["title"], card.get("link") or "", card.get("pais") or [], card.get("empresa") or ""):
            in_run[k].append(os.path.basename(path))

    def candidates(path, card):
        found, seen = [], set()
        company = same_company(card["title"], card.get("empresa") or "")
        # A staffing post with no client named shares its placeholder company with hundreds of unrelated pages.
        unnamed = company in UNNAMED
        for kind, value in keys(card["title"], card.get("link") or "", card.get("pais") or [], card.get("empresa") or ""):
            # A generic title in a country matches dozens of unrelated pages, so the posting text has to agree;
            # a rare one (few matches) is still pointed at as it is, and so is a side that names no company.
            rare = len(known[(kind, value)]) + len(in_run[(kind, value)]) <= RARE_MATCHES
            for page in known[(kind, value)]:
                if kind == "role+country" and not rare and not unnamed and ckey_of[page["id"]] not in UNNAMED \
                        and not same_text(card.get("description"), page_text(run, page["id"])):
                    continue
                if page["id"] not in seen:
                    seen.add(page["id"])
                    found.append({**page, "reason": kind})
            for other in in_run[(kind, value)]:
                if other != os.path.basename(path) and other not in seen:
                    other_card = cards[os.path.join(run, "cards", other)]
                    if kind == "role+country" and not rare and not unnamed \
                            and same_company(other_card["title"], other_card.get("empresa") or "") not in UNNAMED \
                            and not same_text(card.get("description"), other_card.get("description")):
                        continue
                    seen.add(other)
                    found.append({"kind": "card", "file": other, "title": other_card["title"], "reason": kind})
        # The parent named in the card's company ("Cash App (Block)") is the same employer.
        parents = ({company} | {same_company(p + " →") for p in re.findall(r"\(([^)]+)\)", card.get("empresa") or "")}) - {""}
        for item in (i for c in parents for i in by_company.get(c, [])):
            if item["id"] in seen:
                continue
            if similar(card["title"], item["title"]):
                reason = "company+similar role"
            elif same_text(card.get("description"), page_text(run, item["id"])):
                # Titles in another language or with another wording ("Engenheiro de Software iOS" /
                # "iOS Developer") share no words; the posting's own lines still give the repost away.
                reason = "company+same text"
            elif not unnamed:
                # Same employer, titles with no words in common ("Senior Mobile Developer (Kotlin/Swift)" /
                # "Senior Mobile Developer (USD-based pay)" once the noise words are gone): only the verifier can
                # tell a repost from another role, so it gets the page to compare.
                reason = "same company"
            else:
                continue
            seen.add(item["id"])
            found.append({"kind": "notion", "id": item["id"], "title": item["title"], "link": item["link"],
                          "pais": item["country"], "local": item["local"], "status": item["status"],
                          "created": item["created"], "reason": reason})
        # Cards of the same run are compared too: a posting reached twice in one sweep has no page yet.
        for other, other_card in readable.items():
            name = os.path.basename(other)
            if other == path or name in seen or same_company(other_card["title"], other_card.get("empresa") or "") not in parents:
                continue
            if similar(card["title"], other_card["title"]) or same_text(card.get("description"), other_card.get("description")):
                seen.add(name)
                found.append({"kind": "card", "file": name, "title": other_card["title"], "reason": "company+similar role"})
        return found

    # First pass: which page texts the comparison will read; fetch them all at once, then compare for real.
    global WANTED
    WANTED = set()
    for path, card in readable.items():
        candidates(path, card)
    wanted, WANTED = sorted(WANTED), None
    with ThreadPoolExecutor(FETCH_WORKERS) as pool:
        list(pool.map(lambda page_id: page_text(run, page_id), wanted))
    print(f"{len(wanted)} page texts fetched")

    with_candidates = 0
    for path, card in cards.items():
        found = candidates(path, card) if path in readable else []
        card["candidates"] = found
        with_candidates += bool(found)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, indent=1)
    print(f"{len(dropped)} cards dropped as already known by link (known-by-link.tsv), {same_origin} to add to their page "
          f"(same-origin), {len(cards)} left: "
          f"{with_candidates} with duplicate candidates, {len(cards) - with_candidates} clearly new")


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
