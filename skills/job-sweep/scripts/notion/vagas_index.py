#!/usr/bin/env python3
"""Index of the Notion Opportunities table, for the daily sweep's duplicate check.

  vagas_index.py            write ../vagas-index.tsv (title, company, link, post, country, local, link key, role key,
                            the link keys of the page's links-by-country table, open or closed)
  vagas_index.py --dupes    also print the likely duplicates already in the table (same link key, same role + country +
                            local, or same company + role)
  vagas_index.py --known <link> [<link> ...]
                            offline, link only: prints "KNOWN <link> <title>" for each link whose key is already the
                            Link or Post of a page, or that an earlier run read and rejected (rejected.py), "NEW <link>"
                            otherwise. A sweeper runs it before fetching a posting's text, so a posting already
                            handled costs nothing. The Link of a closed page answers NEW: the posting may have
                            opened again, and the create step reopens that page
  vagas_index.py --check <title> <link> [country] [local]
                            offline lookup in the written index: prints "DUPLICATE <title>" (exit 1) or "NEW" (exit 0)

A posting is the same when its link key matches (the job id inside the URL, tracking stripped) or when
company-less role + country + local match: aggregators (aggregators, reposts) publish the
same role under another company name, so the company alone never proves a posting is new.
"""
import collections
import datetime
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from career_profile import data_source, profile_dir, schema  # noqa: E402
from link_keys import company_key, link_key, role_key  # noqa: E402,F401  (other scripts import them from here)
from rejected import job_key, ledger  # noqa: E402


def out_path():
    return os.path.join(profile_dir(), "vagas-index.tsv")


def copies_path():
    """Links of the links-by-country table in each page body, cached by the page's last edit: only pages edited
    since the previous run are read again."""
    return os.path.join(profile_dir(), "vagas-copies.json")


def api(path, body):
    out = subprocess.run(["perl", "-e", "alarm 120; exec @ARGV", "ntn", "api", path, "-X", "POST"],
                         input=json.dumps(body), capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def local_date(iso):
    """A Notion timestamp (UTC) as the machine's local date: a page created late in the evening belongs to that day."""
    return datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone().date().isoformat()


def run_date(run):
    """The date of a run folder named run-YYYY-MM-DD (a resumed run keeps its first day); today otherwise."""
    m = re.search(r"run-(\d{4}-\d{2}-\d{2})", os.path.basename(os.path.normpath(run)))
    return m.group(1) if m else datetime.date.today().isoformat()


def rows():
    out, cursor = [], None
    while True:
        body = {"page_size": 100, **({"start_cursor": cursor} if cursor else {})}
        page = api(f"v1/data_sources/{data_source('opportunities')}/query", body)
        out += page["results"]
        if not page.get("has_more"):
            return out
        cursor = page["next_cursor"]


def check(title, link, country="", local=""):
    """Looks the posting up in the index file: same link key, or same role + country + local."""
    lkey, rkey, ckey = link_key(link), role_key(title), company_key(title)
    with open(out_path(), encoding="utf-8") as index:
        lines = index.readlines()
    for line in lines:
        f = line.rstrip("\n").split("\t")
        known_title, known_country, known_local, known_lkey, known_rkey = f[0], f[4], f[5], f[6], f[7]
        same_link = lkey and lkey == known_lkey
        same_role = rkey == known_rkey and country and country == known_country and local == known_local
        # The same posting reached through another source (aggregator link vs. the ATS, LinkedIn repost):
        # company + role match is enough, whatever the country or local says (seven companies
        # were all created twice that way in one week).
        same_posting = rkey and rkey == known_rkey and ckey and ckey == company_key(known_title)
        if same_link or same_role or same_posting:
            print(f"DUPLICATE {known_title}")
            sys.exit(1)
    print("NEW")


def get(path):
    out = subprocess.run(["perl", "-e", "alarm 60; exec @ARGV", "ntn", "api", path], stdin=subprocess.DEVNULL,
                         capture_output=True, text=True).stdout
    return json.loads(out) if out.strip().startswith("{") else {}


def table_links(page_id):
    """URLs in the links-by-country table of a page (its heading starts like the configured one); [] when none."""
    stem = " ".join(schema("opportunities").text("links").lower().split()[:2])
    blocks = get(f"v1/blocks/{page_id}/children?page_size=100").get("results", [])
    after_heading = False
    for b in blocks:
        rich = b.get(b["type"], {}).get("rich_text", [])
        if b["type"].startswith("heading_"):
            after_heading = stem in "".join(r.get("plain_text", "") for r in rich).lower()
        elif after_heading and b["type"] == "table":
            rows = get(f"v1/blocks/{b['id']}/children?page_size=100").get("results", [])
            links = []
            for row in rows:
                for cell in row.get("table_row", {}).get("cells", []):
                    for r in cell:
                        url = (r.get("href") or "") or (re.search(r"https?://\S+", r.get("plain_text", "")) or [""])[0]
                        if url:
                            links.append(url)
            return links
    return []


def copy_links(pages):
    """page id -> table links, reading only pages edited since the cache was written."""
    cache = json.load(open(copies_path())) if os.path.exists(copies_path()) else {}
    stale = [p for p in pages if cache.get(p["id"], {}).get("edited") != p["last_edited_time"]]
    with ThreadPoolExecutor(3) as pool:
        for p, links in zip(stale, pool.map(lambda p: table_links(p["id"]), stale)):
            cache[p["id"]] = {"edited": p["last_edited_time"], "links": links}
    live = {p["id"] for p in pages}
    cache = {k: v for k, v in cache.items() if k in live}
    json.dump(cache, open(copies_path(), "w"), ensure_ascii=False)
    return {k: v["links"] for k, v in cache.items()}


def known_links():
    """Link key -> page title, from the Link, the Post and the copies table of every page in the index file."""
    known = {}
    with open(out_path(), encoding="utf-8") as index:
        lines = index.readlines()
    for line in lines:
        f = line.rstrip("\n").split("\t")
        # An aggregator's link of a closed page stays known: aggregators keep showing closed postings.
        reopened = len(f) > 9 and f[9] == "closed"
        for key in ("" if reopened else f[6], link_key(f[3]), *(f[8].split() if len(f) > 8 else [])):
            if key:
                known.setdefault(key, f[0])
    return known


def closed_pages():
    """Link keys of the closed pages in the index file: a posting listed again there may have opened again."""
    try:
        with open(out_path(), encoding="utf-8") as index:
            rows = [line.rstrip("\n").split("\t") for line in index]
    except OSError:
        return set()
    return {f[6] for f in rows if len(f) > 9 and f[9] == "closed" and f[6]}


def known(links):
    pages, rejected = known_links(), ledger()
    for link in links:
        key = link_key(link)
        dropped = rejected.get(job_key(link))
        title = pages.get(key) or ("(rejected on %s: %s)" % dropped if dropped else None)
        print(f"KNOWN {link} {title}" if title else f"NEW {link}")


def index_items():
    """Every Opportunities page (trashed ones excluded) with the keys the duplicate checks use."""
    names = schema("opportunities")
    items = []
    pages = [p for p in rows() if not (p.get("in_trash") or p.get("archived"))]
    copies = copy_links(pages)
    for page in pages:
        p = page["properties"]
        title, company, link = names.get(p, "title"), names.get(p, "company"), names.get(p, "link")
        application = (p.get(names.name("application")) or {}).get("relation") or []
        items.append({"id": page["id"], "url": page.get("url") or "", "title": title, "company": company,
                      "application": [r["id"] for r in application],
                      "link": link, "post": names.get(p, "post"), "country": ",".join(names.get(p, "country")),
                      "local": names.get(p, "location"), "status": names.get(p, "status", required=False),
                      "created": local_date(page["created_time"]),
                      "lkey": link_key(link), "rkey": role_key(title), "ckey": company_key(title, company),
                      "copies": " ".join(k for k in (link_key(u) for u in copies.get(page["id"], [])) if k)})
    return items


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--known":
        known(sys.argv[2:])
        return
    if len(sys.argv) >= 4 and sys.argv[1] == "--check":
        check(*sys.argv[2:6])
        return
    items = index_items()
    names = schema("opportunities")
    closed = {names.option("status", key) for key in ("closed", "expired")}
    for item in items:
        item["open"] = "closed" if item["status"] in closed else "open"
    with open(out_path(), "w", encoding="utf-8") as f:
        for i in items:
            f.write("\t".join(i[k].replace("\t", " ") for k in
                              ("title", "company", "link", "post", "country", "local", "lkey", "rkey", "copies", "open")) + "\n")
    print(f"{out_path()}: {len(items)} postings")
    if "--dupes" not in sys.argv:
        return
    groups = collections.defaultdict(list)
    for i in items:
        if i["lkey"]:
            groups[("link", i["lkey"])].append(i)
        groups[("role", i["rkey"], i["country"], i["local"])].append(i)
        if i["ckey"]:
            groups[("company+role", i["ckey"] + " | " + i["rkey"])].append(i)
    seen = set()
    for key, g in groups.items():
        ids = tuple(sorted(x["id"] for x in g))
        if len(g) > 1 and ids not in seen:
            seen.add(ids)
            print(f"\n[{key[0]}] {key[1][:60]}")
            for x in g:
                print(f"  - {x['title']} | {x['country'] or '-'} | {x['local'] or '-'} | {x['status']} | {x['created']} | {x['id']} | {x['link'][:70]}")


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
