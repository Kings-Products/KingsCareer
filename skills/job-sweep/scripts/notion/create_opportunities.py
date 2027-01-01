#!/usr/bin/env python3
"""Creates the Opportunities pages from verified sweep cards, through the Notion API (no AI, no MCP).

Usage: create_opportunities.py <run dir> [--join] [--dry-run]

--join, run before the `posting-briefer`: only the cards that end by joining the open page of their role are
written, as below; every other card, held.tsv and not-recorded.tsv are left as they are.

For each card in <run dir>/cards/*.json (format: card-format.md):
  verdict "new"   → one page: properties, Overview, must-haves, Contact, the job description (a synced
                    block with the literal text) and, when the card has copies, the links-by-country table.
                    Property names, options and page texts are the template's, or `notion.json` → `names`.
  verdict "merge" → no page: its link and country become a row of the links-by-country table of the page
                    in `merge_into`, and the country joins that page's Country. A `merge_into` page from an
                    earlier date is taken as a `previous` of a "new" card.
  verdict "same-origin" → no page: the posting's origin already is a page (`merge_into`, or found by the link). The
                    aggregator links in `via` become rows of its links table, whatever the page's day, and a closed
                    page is set to active again, only when the posting itself answers open now.
  `via`             the aggregator links that led to the posting: rows of the new page's links table too, so the next
                    sweep recognizes them.
  `apply`           written by the `posting-briefer` agent. Anything but "ok", or an origin nobody confirmed, is never
                    a page: listed with the reason in <run>/not-recorded.tsv.
  `previous`        (a page id, or a list) earlier pages of the same role. The pages their own "Republished from"
                    lines lead to count too. The card joins the oldest one still open (its status, and its posting
                    by the status check's rules): no new page, its links and countries go to that page
                    (`created.same_role`), whose Link becomes the card's when only the card's answers open. A page
                    whose posting answers closed is set to closed. With none open the card is a new page whose body
                    opens with "Republished from: <mention of each>" (`created.reopened`).
  `applied`         (written here) the applications of the role's pages: such a role is never queued.
Cards already carrying `created` are skipped, so a second run never duplicates. A "new" card with no company is held
back (`held: "no company"`: back to the `sweep-verifier` agent, which names it), printed as HOLD and listed in
<run>/held.tsv; so is one still marked `check_description` (`held: "description not checked"`: `target_rule.py
check <run> --final` first). One whose link, which a later step may have swapped for the original posting, is already a page is
handled as "same-origin". A card nobody read (`unread` and no `description`, no_text.py) is held too
(`held: "not read: <why>"`), and so is a "new" one that joins no page and that no briefer handled (no `apply`:
`held: "not briefed"`) or that has no `description`. Requests go one at a time
with a pause and retries, inside Notion's limit of about 3 per second.
"""
import datetime
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "opportunity-log", "scripts"))
from vagas_index import company_key, index_items, link_key, local_date, role_key, run_date  # noqa: E402
from link_keys import same_job  # noqa: E402
import notion_blocks  # noqa: E402  (the shared Markdown to Notion converter)
from notion_blocks import bullet, paragraph, rich  # noqa: E402,F401  (other scripts import them from here)

from notion_api import api  # noqa: E402
from career_profile import data_source, schema  # noqa: E402
from notion_schema import SchemaError, normalize_card  # noqa: E402
from page_links import add_links, links_section, site, swap_link, table_links  # noqa: E402
import rejected  # noqa: E402
import status_check  # noqa: E402
import target_rule  # noqa: E402

DRY = False
LIVE = None   # the data source's properties, set by main: types of the select family are written as they are there


def names_of_opportunities():
    names = schema("opportunities")
    if LIVE:
        names.adapt(LIVE)
    return names


def countries_of(names):
    """Country names with the profile's aliases folded: a synonym an agent writes would get an option of its own."""
    target = target_rule.load()
    return list(dict.fromkeys(target.country(n) for n in names if n and n.strip()))


def heading(text):
    return notion_blocks.heading(text, color="blue_background")


def empty():
    return {"type": "paragraph", "paragraph": {"rich_text": []}}


def description_blocks(card):
    blocks = []
    if card.get("description_header"):
        blocks.append({"type": "heading_4", "heading_4": {"rich_text": rich(card["description_header"], bold=True)}})
    for line in (card.get("description") or "").splitlines():
        line = line.strip()
        if not line or re.fullmatch(r"(#\S+\s*)+", line):
            continue
        blocks.append(bullet(line[2:]) if line.startswith(("- ", "* ", "• ")) else paragraph(line))
    return blocks


def properties(card):
    names = names_of_opportunities()
    today = datetime.date.today().isoformat()
    # Every title is "Company → Role": the duplicate check keys the company on that prefix.
    title = card["title"] if "→" in card["title"] or not card.get("empresa") else f"{card['empresa']} → {card['title']}"
    props = {}

    def put(key, value, group=None):
        if group and isinstance(value, str):
            value = names.option(group, value)
        elif group and isinstance(value, list):
            value = [names.option(group, v) for v in value]
        props.update(names.payload(key, value))

    put("title", title)
    put("company", card.get("empresa"))
    put("location", card.get("local"))
    put("pay", card.get("valor"))
    put("link", card.get("link"))
    put("post", card.get("post"))
    put("email", card.get("email"))
    put("posted_on", card.get("criacao"))
    put("country", card_countries(card))
    put("contract", card.get("contrato"))
    put("model", card.get("modelo"), "model")
    put("currency", card.get("moeda"))
    put("seniority", card.get("senioridade"), "seniority")
    put("technologies", card.get("tecnologias"))
    put("sector", card.get("setor"))
    # A card holds the posting's text fetched in this run, so the posting answered open: Active unless closed.
    closed = names.option("status", "closed")
    put("status", closed if str(card.get("status")).lower() in ("closed", closed.lower()) else names.option("status", "active"))
    put("checked_on", today)
    return props


def live_properties():
    return api(f"/v1/data_sources/{data_source('opportunities')}")


def previous_ids(card):
    ids = card.get("previous") or []
    return [ids] if isinstance(ids, str) else ids


def previous_line(card, texts):
    """"Republished from: <page>, <page>" for the earlier pages of the same role, or None."""
    ids = previous_ids(card)
    if not ids:
        return None
    text = [{"type": "text", "text": {"content": texts.text("republished")}, "annotations": {"bold": True}}]
    for i, page_id in enumerate(ids):
        if i:
            text.append({"type": "text", "text": {"content": ", "}})
        text.append({"type": "mention", "mention": {"type": "page", "page": {"id": page_id}}})
    return {"type": "paragraph", "paragraph": {"rich_text": text}}


def create(card):
    texts = names_of_opportunities()
    children = [heading(texts.text("overview")), paragraph(card.get("overview") or "")]
    if previous_line(card, texts):
        children.insert(0, previous_line(card, texts))
    if card.get("restricao") and card["restricao"] != "-":
        children.append(paragraph(f"**{texts.text('restriction')}:** {card['restricao']}"))
    if card.get("obrigatorio"):
        children.append(paragraph(texts.text("must_haves"), bold=True))
        children += [bullet(item) for item in card["obrigatorio"]]
    children.append(empty())
    contact = card.get("contato")
    if contact and contact.get("nome"):
        line = f"{contact['nome']} — {contact.get('papel') or texts.text('contact_role')}"
        if contact.get("linkedin"):
            line += f" — [LinkedIn]({contact['linkedin']})"
        if contact.get("email"):
            line += f" · {contact['email']}"
        children += [heading(texts.text("contact")), bullet(line), empty()]
    description = description_blocks(card)
    children.append(heading(texts.text("description")))
    children.append({"type": "synced_block", "synced_block": {"synced_from": None, "children": description[:90]}})
    if card.get("copies") or card.get("via"):
        rows = [((", ".join(card.get("pais") or []) or card.get("local") or "-"), card.get("link"))]
        rows += [(c.get("local") or c.get("pais") or "-", c.get("link")) for c in card.get("copies") or []]
        rows += [(site(url), url) for url in card.get("via") or []]
        children += links_section(rows, texts)
    if DRY:
        return {"id": "dry-run", "url": "", "blocks": len(children) + len(description)}
    page = api("/v1/pages", "POST", {"parent": {"type": "data_source_id", "data_source_id": data_source("opportunities")},
                                     "properties": properties(card), "children": children})
    rest = description[90:]
    if rest:
        synced = next(b for b in api(f"/v1/blocks/{page['id']}/children?page_size=100")["results"] if b["type"] == "synced_block")
        for i in range(0, len(rest), 100):
            api(f"/v1/blocks/{synced['id']}/children", "PATCH", {"children": rest[i:i + 100]})
    return {"id": page["id"], "url": page["url"]}


def still_open(card):
    """The posting itself answers open now, by the status check's own rules (its ATS's API, or its page). A link that
    may still be an aggregator's proves nothing: those keep showing closed postings."""
    if card.get("apply") != "ok" and (card.get("origin") or {}).get("status") not in ("found", "direct"):
        return False
    return status_check.safe_verdict({"title": card["title"], "link": card["link"]})[0] == "open"


def card_links(card):
    """(place, link) of every link the card holds: its own, its copies' and the ones that led to it."""
    rows = [(card.get("local") or ", ".join(card.get("pais") or []) or "-", card.get("link"))]
    rows += [(c.get("local") or c.get("pais") or "-", c.get("link")) for c in card.get("copies") or []]
    return rows + [(site(u), u) for u in card.get("via") or []]


def card_countries(card):
    return countries_of((card.get("pais") or []) + [c["pais"] for c in card.get("copies") or [] if c.get("pais")])


def set_status(item, key, names):
    item["status"] = names.option("status", key)
    props = names.payload("status", item["status"])
    props.update(names.payload("checked_on", datetime.date.today().isoformat()))
    api(f"/v1/pages/{item['id']}", "PATCH", {"properties": props})


def shut(names):
    return {names.option("status", key) for key in ("closed", "expired")}


def same_origin(card, item, joined=False, state=None):
    """The posting, or with `joined` its role, is already a page: remember the links that led to it. The same posting
    reopens a closed page when it is open again, and a joined page gains the card's countries. The card's link, when
    it answers open, becomes the Link of a reopened page, and of a joined one whose own could not be confirmed."""
    names = names_of_opportunities()
    known = {item["lkey"], link_key(item["post"]), *item["copies"].split()}
    rows = {link_key(u): (where, u) for where, u in card_links(card) if link_key(u or "") and link_key(u) not in known}
    done = {"id": item["id"], "url": item.get("url") or "", "same_origin": True}
    if joined:
        done["same_role"] = True
    if DRY:
        return {**done, "links_added": len(rows)}
    reopen = not joined and item["status"] in shut(names) and still_open(card)
    swap = reopen or (joined and state in ("unverified", "closed") and still_open(card))
    props, kept = {}, 0
    if swap and link_key(card["link"]) != item["lkey"]:
        rows.pop(link_key(card["link"]), None)
        if item["link"] and item["lkey"] not in item["copies"].split():
            # Before the Link is overwritten: a run stopped here would otherwise lose the old one.
            add_links(item["id"], [(site(item["link"]), item["link"])], names, api)
            item["copies"] = " ".join([item["copies"], item["lkey"]]).strip()
            kept = 1
        props.update(names.payload("link", card["link"]))
        item["link"], item["lkey"] = card["link"], link_key(card["link"])
    if joined:
        countries = [c for c in item["country"].split(",") if c]
        new = [c for c in card_countries(card) if c not in countries]
        props.update(names.payload("checked_on", datetime.date.today().isoformat()))
        if new:
            props.update(names.payload("country", countries + new))
            item["country"] = ",".join(countries + new)
    # The properties go first: a run stopped between the two writes finds the rows still to add.
    if props:
        api(f"/v1/pages/{item['id']}", "PATCH", {"properties": props})
    if reopen:
        set_status(item, "active", names)
        done["reopened"] = True
    done["links_added"] = kept + len(rows)
    if rows:
        add_links(item["id"], list(rows.values()), names, api)
        item["copies"] = " ".join([item["copies"], *rows]).strip()
    return done


def republished_from(page_id, names):
    """The pages the page's "Republished from" line mentions."""
    label = names.text("republished").strip()
    for block in api(f"/v1/blocks/{page_id}/children?page_size=100")["results"]:
        line = (block.get("paragraph") or {}).get("rich_text") or []
        if line and line[0].get("plain_text", "").startswith(label):
            return [t["mention"]["page"]["id"] for t in line if t.get("type") == "mention" and "page" in t["mention"]]
    return []


def role_pages(page_ids, by_id, lines):
    """The role's pages, oldest first: the given ones, every page their "Republished from" lines lead to, and the
    later ones of the same company and role whose own line names one of them (a title alone proves nothing). A page
    the index lacks is left out. `lines` keeps what each page's line said, so a page is read once per run."""
    found = {}

    def line(page_id):
        if DRY:
            return []
        if page_id not in lines:
            lines[page_id] = republished_from(page_id, names_of_opportunities())
        return lines[page_id]

    queue = list(page_ids)
    while queue:
        while queue:
            page_id = queue.pop(0)
            if page_id not in found and page_id in by_id:
                found[page_id] = by_id[page_id]
                queue += line(page_id)
        roles = {(page["ckey"], page["rkey"]) for page in found.values() if page.get("ckey")}
        queue = [i for i, page in by_id.items() if not DRY and i not in found
                 and (page.get("ckey"), page.get("rkey")) in roles and set(line(i)) & set(found)]
    return sorted(found.values(), key=lambda page: page["created"])


def set_link(item, url, names):
    """Another link of the page, confirmed open, takes the place of its closed Link."""
    swap_link(item["id"], item["link"], url, names, api)
    item["copies"] = " ".join([item["copies"], item["lkey"]]).strip()
    item["link"], item["lkey"] = url, link_key(url)


def open_page(pages):
    """(the oldest page still open, its posting's verdict), or (None, None). A page open only on paper, none of its
    links answering open, is closed on the way, unless its status is one of the user's own. A dry run takes the
    status as it is."""
    names = names_of_opportunities()
    ours = {"", *(names.option("status", key) for key in ("active", "not-checked"))}
    for page in pages:
        if page["status"] in shut(names):
            continue
        if DRY:
            return page, None
        record = {"title": page["title"], "link": page["link"], "post": page["post"]}
        state, _, url, _ = status_check.page_verdict(record, lambda: table_links(page["id"], api))
        if url:
            set_link(page, url, names)
        if state != "closed" or page["status"] not in ours:
            return page, state
        set_status(page, "closed", names)
    return None, None


def sent(application_id, cache):
    """Whether an application record means the role was applied to: one still waiting to be sent doesn't. One that
    can't be read counts."""
    if DRY:
        return True
    if application_id not in cache:
        try:
            names = schema("applications")
            status = names.get(api(f"/v1/pages/{application_id}")["properties"], "status", required=False)
            cache[application_id] = names.option_key("status", status) not in ("queued", "to-decide", "blocked")
        except (Exception, SchemaError):
            cache[application_id] = True
    return cache[application_id]


def merge(card):
    names = names_of_opportunities()
    target = card["merge_into"]
    where = card.get("local") or ", ".join(card.get("pais") or []) or "-"
    if DRY:
        return {"id": target, "url": "", "merged": True}
    add_links(target, [(where, card["link"])] + [(site(u), u) for u in card.get("via") or []], names, api)
    page = api(f"/v1/pages/{target}")
    countries = names.get(page["properties"], "country")
    new = [c for c in countries_of(card.get("pais") or []) if c not in countries]
    props = names.payload("checked_on", datetime.date.today().isoformat())
    if new:
        props.update(names.payload("country", countries + new))
    if props:
        api(f"/v1/pages/{target}", "PATCH", {"properties": props})
    return {"id": target, "url": page["url"], "merged": True}


def merge_target_date(page_id, created_on):
    """The local creation date of a merge target: from the index, or from Notion for a page the index lacks."""
    if page_id in created_on or DRY:
        return created_on.get(page_id)
    return local_date(api(f"/v1/pages/{page_id}")["created_time"])


def page_of(card, page_by_link):
    """The page this card's posting already is, by its link or its post, or None."""
    keys = (link_key(card.get("link") or ""), link_key(card.get("post") or ""))
    pages = [page for k in keys if k for page in page_by_link.get(k, [])]
    return next((p for p in pages if same_job(card.get("link"), card["title"], p["title"])), None)


def no_way_to_apply(card):
    """Why nobody could apply through this card's link, or None. A card swept without the origin step has neither field."""
    if card.get("apply"):
        return None if card["apply"] == "ok" else card["apply"]
    if (card.get("origin") or {}).get("status") in ("agent", "gone", "paused"):
        return "origin not confirmed: " + card["origin"].get("why", "")
    return None


def may_join(card):
    """Whether the join pass may take the card, briefed or not. One the full run would hold or refuse waits for it;
    an origin the script left to the agent is no reason to wait."""
    status = (card.get("origin") or {}).get("status")
    return bool((card.get("empresa") or "").strip()) and card.get("check_description") is not True \
        and card.get("apply") in (None, "", "ok") and status not in ("gone", "paused")


def without_itself(card):
    """`via` holds only other addresses: the posting's own link among them would list the page twice."""
    own = link_key(card.get("link") or "")
    card["via"] = list(dict.fromkeys(u for u in card.get("via") or [] if u and link_key(u) != own))


def unfinished(card):
    """Why a card can't be a new page yet, or None: no briefer said its posting can be applied to, or it has no text."""
    if not card.get("apply"):
        return "not briefed"
    return None if str(card.get("description") or "").strip() else "no description"


def save(card, path):
    if not DRY:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, indent=1)


def hold(card, path, reason, log):
    """No page in this run: marked on the card and listed, for carry_held.py to bring to the next one."""
    card["held"] = reason
    print(f"HOLD  {card['title']}: {reason}")
    log.write(f"{os.path.basename(path)}\t{card['title']}\t{card.get('link') or ''}\t{reason}\n")
    save(card, path)


def as_lists(card):
    """Fields the page builder reads as lists may come as one string from an agent: split them instead of failing."""
    for key in ("pais", "obrigatorio", "tecnologias"):
        value = card.get(key)
        if isinstance(value, str):
            parts = [p.strip(" -•*") for p in re.split(r"\n|; " if key == "obrigatorio" else r"\n|[;,]", value)]
            card[key] = [p for p in parts if p]


def main():
    if {"-h", "--help"} & set(sys.argv[1:]):   # never taken for a run folder
        print(__doc__)
        return
    global DRY
    DRY = "--dry-run" in sys.argv
    join_only = "--join" in sys.argv
    run = sys.argv[1]
    if not DRY:
        live = live_properties()
        global LIVE
        LIVE = live["properties"]
        problems = names_of_opportunities().problems(live, options=False)
        if problems:
            raise SystemExit("opportunities database does not match the configured names (run notion_check.py):\n  "
                             + "\n  ".join(problems))
        off = names_of_opportunities().applied_off(live)
        if off:
            print(off)
    page_by_link = {}
    items = index_items()
    for item in items:
        for key in (item["lkey"], link_key(item["post"]), *item["copies"].split()):
            if key:
                page_by_link.setdefault(key, []).append(item)
    day = run_date(run)
    created_on = {item["id"]: item["created"] for item in items}
    by_id = {item["id"]: item for item in items}
    lines, applications = {}, {}
    applications_exist = any(item.get("application") for item in items)
    done = failed = held = refused = 0
    dropped = rejected.ledger(day)
    held_log = open(os.devnull if join_only else os.path.join(run, "held.tsv"), "a", encoding="utf-8")
    refused_log = open(os.devnull if join_only else os.path.join(run, "not-recorded.tsv"), "w", encoding="utf-8")
    for path in sorted(glob.glob(os.path.join(run, "cards", "*.json"))):
        card = normalize_card(json.load(open(path, encoding="utf-8")))
        as_lists(card)
        without_itself(card)
        if rejected.unread(card) and not card.get("created") and card.get("verdict") not in ("same-origin", "skip"):
            if join_only:
                continue
            if str(card.get("apply") or "").startswith("gone"):
                refused += 1
                why = card["apply"]
                print(f"NO    {card['title']}: {why}")
                refused_log.write(f"{os.path.basename(path)}\t{card['title']}\t{card.get('link') or ''}\t{why}\n")
            else:
                held += 1
                hold(card, path, f"not read: {card['unread']}", held_log)
            continue
        if card.get("created") or card.get("verdict") not in ("new", "merge", "same-origin"):
            continue
        if card["verdict"] == "merge" and merge_target_date(card["merge_into"], created_on) != day:
            card["previous"] = list(dict.fromkeys(previous_ids(card) + [card.pop("merge_into")]))
            card["verdict"] = "new"
            if join_only and not DRY:
                # The briefer takes a "new" card: the join pass saves the change even when the card doesn't join.
                with open(path, encoding="utf-8") as f:
                    raw = json.load(f)
                raw.pop("merge_into", None)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({**raw, "verdict": "new", "previous": card["previous"]}, f, ensure_ascii=False, indent=1)
        item = claimed = None
        if card["verdict"] != "merge":
            item = by_id.get(card.get("merge_into")) or page_of(card, page_by_link)
            claimed, card["verdict"] = card["verdict"], "same-origin" if item else "new"
        if join_only and not (claimed == "new" and not item and previous_ids(card) and may_join(card)):
            continue
        why = None if item or join_only else no_way_to_apply(card)
        if why and not card.get("apply") and (card.get("origin") or {}).get("status") == "agent" \
                and card["verdict"] == "new" and claimed != "same-origin":
            why = None  # no briefer handled it: held below, unless its role has an open page to join
        if not item and not why and card["verdict"] == "new" and claimed == "same-origin":
            # The known-link command answers KNOWN for a rejected posting too: that is no page to join, nor a new role.
            why = "rejected on %s: %s" % dropped[rejected.job_key(card.get("link"))] \
                if rejected.job_key(card.get("link")) in dropped else None
        if why:
            refused += 1
            print(f"NO    {card['title']}: {why}")
            refused_log.write(f"{os.path.basename(path)}\t{card['title']}\t{card.get('link') or ''}\t{why}\n")
            continue
        reason = "no company" if card["verdict"] == "new" and not (card.get("empresa") or "").strip() else None
        if not item and card.get("check_description") is True:
            reason = "description not checked"
        if reason:
            held += 1
            hold(card, path, reason, held_log)
            continue
        else:
            card.pop("held", None)
            try:
                joined, state = False, None
                if item or card["verdict"] == "merge":
                    named = [item["id"] if item else card["merge_into"], *previous_ids(card)]
                    closed_match = bool(item) and item["status"] in shut(names_of_opportunities())
                    # Otherwise only the applications are wanted: with none in the pipeline, no page is read.
                    pages = role_pages(named, by_id, lines) if applications_exist or closed_match else []
                    if closed_match:
                        other, state = open_page(pages)
                        item, joined = other or item, bool(other)
                else:
                    pages = role_pages(previous_ids(card), by_id, lines)
                    item, state = open_page(pages)
                    joined = bool(item)
                    # A page that can't be confirmed and a card that can't either wait for the briefer.
                    if join_only and (not joined or state in ("unverified", "closed") and not still_open(card)):
                        continue
                    if previous_ids(card):
                        card["previous"] = [p["id"] for p in pages]
                applied = list(dict.fromkeys(a for p in pages for a in p.get("application") or []
                                             if sent(a, applications)))
                card.pop("applied", None)
                if applied:
                    card["applied"] = applied
                if not item and card["verdict"] == "new" and unfinished(card):
                    held += 1
                    hold(card, path, unfinished(card), held_log)
                    continue
                if item:
                    card["created"] = same_origin(card, item, joined, state)
                    card["verdict"] = "same-origin"
                    label = "JOIN" if joined else card["verdict"]
                elif card["verdict"] == "merge":
                    card["created"] = merge(card)
                    label = card["verdict"]
                else:
                    card["created"] = create(card)
                    label = card["verdict"]
                    if pages:
                        card["created"]["reopened"] = True
                        label = "REOPENED"
                key = link_key(card.get("link") or "")
                if card["verdict"] == "new" and key:
                    # Another card of this run may lead to the same posting: it joins this page.
                    page = {"id": card["created"]["id"], "title": card["title"], "url": card["created"]["url"],
                            "lkey": key, "post": card.get("post") or "", "status": "", "created": day,
                            "link": card.get("link") or "", "country": ",".join(card_countries(card)),
                            "ckey": company_key(card["title"], card.get("empresa") or ""), "rkey": role_key(card["title"]),
                            "copies": " ".join(link_key(u) for u in card.get("via") or [])}
                    page_by_link.setdefault(key, []).append(page)
                    by_id[page["id"]] = page
                    lines[page["id"]] = previous_ids(card)
                elif joined:
                    for url in (u for _, u in card_links(card) if link_key(u or "")):
                        page_by_link.setdefault(link_key(url), []).append(item)
                done += 1
                print(f"{label:5} {card['title']} → {card['created'].get('url') or card['created']}"
                      + (" (posting not checked)" if DRY and joined else "")
                      + (" (already applied)" if applied else ""))
            except Exception as error:
                failed += 1
                card["error"] = str(error)[:300]
                print(f"FAIL  {card['title']}: {error}", file=sys.stderr)
        save(card, path)
    held_log.close()
    refused_log.close()
    if join_only:
        print(f"{done} joined to the open page of their role, {failed} failed{' (dry run)' if DRY else ''}")
        sys.exit(1 if failed else 0)
    print(f"{done} written, {held} held (held.tsv), {refused} with no way to apply (not-recorded.tsv), {failed} failed{' (dry run)' if DRY else ''}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
