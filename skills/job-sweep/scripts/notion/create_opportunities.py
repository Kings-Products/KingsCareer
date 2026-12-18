#!/usr/bin/env python3
"""Creates the Opportunities pages from verified sweep cards, through the Notion API (no AI, no MCP).

Usage: create_opportunities.py <run dir> [--dry-run]

For each card in <run dir>/cards/*.json (format: card-format.md):
  verdict "new"   → one page: properties, Overview, must-haves, Contact, the job description (a synced
                    block with the literal text) and, when the card has copies, the links-by-country table.
                    Property names, options and page texts are the template's, or `notion.json` → `names`.
  verdict "merge" → no page: its link and country become a row of the links-by-country table of the page
                    in `merge_into`, and the country joins that page's Country. Roles are grouped by day: only a
                    page created on the run's date takes a merge; a `merge_into` page from an earlier date
                    (a repost, a closed or expired page included) is never reopened, the card becomes a new
                    page instead, with that page as its `previous`.
  `previous`        (a page id, or a list) an earlier page of the same role: the new page's body opens with
                    "Republished from: <mention of that page>".
Cards already carrying `created` are skipped, so a second run never duplicates. A "new" card is held
back, never created, when it has no company (`held: "no company"`: back to the `sweep-verifier` agent, which names it)
or when its link, which enrichment may have swapped for the employer's original, is already a page
(`held: "known link <page id>"`); both are printed as HOLD and listed in <run>/held.tsv. Requests go one at a time
with a pause and retries, inside Notion's limit of about 3 per second.
"""
import datetime
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vagas_index import index_items, link_key, local_date, run_date  # noqa: E402
import notion_blocks  # noqa: E402  (the shared Markdown to Notion converter)
from notion_blocks import bullet, paragraph, rich  # noqa: E402,F401  (other scripts import them from here)

from notion_api import api  # noqa: E402
from career_profile import data_source, schema  # noqa: E402
from notion_schema import normalize_card  # noqa: E402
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


def cell(text, url=None):
    return [{"type": "text", "text": {"content": text[:1900], "link": {"url": url} if url else None}}]


def links_section(rows, texts):
    table_rows = [{"type": "table_row", "table_row": {"cells": [cell(texts.text("links_place")), cell(texts.text("links_link"))]}}]
    table_rows += [{"type": "table_row", "table_row": {"cells": [cell(where), cell(link[-60:], link)]}}
                   for where, link in rows if link]
    return [heading(texts.text("links")),
            paragraph(texts.text("links_note")),
            {"type": "table", "table": {"table_width": 2, "has_column_header": True, "children": table_rows}}]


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
    countries = countries_of((card.get("pais") or []) + [c["pais"] for c in card.get("copies") or [] if c.get("pais")])
    put("country", countries)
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


def previous_line(card, texts):
    """"Republished from: <page>, <page>" for the earlier pages of the same role, or None."""
    ids = card.get("previous") or []
    ids = [ids] if isinstance(ids, str) else ids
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
    if card.get("copies"):
        rows = [((", ".join(card.get("pais") or []) or card.get("local") or "-"), card.get("link"))]
        rows += [(c.get("local") or c.get("pais") or "-", c.get("link")) for c in card["copies"]]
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


def merge(card):
    names = names_of_opportunities()
    target = card["merge_into"]
    where = card.get("local") or ", ".join(card.get("pais") or []) or "-"
    if DRY:
        return {"id": target, "url": "", "merged": True}
    blocks = api(f"/v1/blocks/{target}/children?page_size=100")["results"]
    table = next((b for b in blocks if b["type"] == "table"), None)
    if table:
        api(f"/v1/blocks/{table['id']}/children", "PATCH",
            {"children": [{"type": "table_row", "table_row": {"cells": [cell(where), cell(card['link'][-60:], card['link'])]}}]})
    else:
        api(f"/v1/blocks/{target}/children", "PATCH", {"children": links_section([(where, card["link"])], names)})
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


def held_reason(card, page_by_link):
    """Why a "new" card must not become a page, or None."""
    if not (card.get("empresa") or "").strip():
        return "no company"
    for url in (card.get("link"), card.get("post")):
        page = page_by_link.get(link_key(url or ""))
        if page:
            return "known link " + page
    return None


def as_lists(card):
    """Fields the page builder reads as lists may come as one string from an agent: split them instead of failing."""
    for key in ("pais", "obrigatorio", "tecnologias"):
        value = card.get(key)
        if isinstance(value, str):
            parts = [p.strip(" -•*") for p in re.split(r"\n|; " if key == "obrigatorio" else r"\n|[;,]", value)]
            card[key] = [p for p in parts if p]


def main():
    global DRY
    DRY = "--dry-run" in sys.argv
    run = sys.argv[1]
    if not DRY:
        live = live_properties()
        global LIVE
        LIVE = live["properties"]
        problems = names_of_opportunities().problems(live, options=False)
        if problems:
            raise SystemExit("opportunities database does not match the configured names (run notion_check.py):\n  "
                             + "\n  ".join(problems))
    page_by_link = {}
    items = index_items()
    for item in items:
        for key in (item["lkey"], link_key(item["post"]), *item["copies"].split()):
            if key:
                page_by_link.setdefault(key, item["id"])
    day = run_date(run)
    created_on = {item["id"]: item["created"] for item in items}
    done = failed = held = 0
    held_log = open(os.path.join(run, "held.tsv"), "a", encoding="utf-8")
    for path in sorted(glob.glob(os.path.join(run, "cards", "*.json"))):
        card = normalize_card(json.load(open(path, encoding="utf-8")))
        as_lists(card)
        if card.get("created") or card.get("verdict") not in ("new", "merge"):
            continue
        if card["verdict"] == "merge" and merge_target_date(card["merge_into"], created_on) != day:
            # Grouped by day: an earlier page of the role is mentioned, never merged into or reopened.
            previous = card.get("previous") or []
            previous = [previous] if isinstance(previous, str) else previous
            card["previous"] = list(dict.fromkeys(previous + [card.pop("merge_into")]))
            card["verdict"] = "new"
            print(f"NEW   {card['title']}: merge target is from an earlier day, created as a republication")
        reason = held_reason(card, page_by_link) if card["verdict"] == "new" else None
        if reason:
            held += 1
            card["held"] = reason
            print(f"HOLD  {card['title']}: {reason}")
            held_log.write(f"{os.path.basename(path)}\t{card['title']}\t{card.get('link') or ''}\t{reason}\n")
        else:
            card.pop("held", None)
            try:
                card["created"] = merge(card) if card["verdict"] == "merge" else create(card)
                done += 1
                print(f"{card['verdict']:5} {card['title']} → {card['created'].get('url') or card['created']}")
            except Exception as error:
                failed += 1
                card["error"] = str(error)[:300]
                print(f"FAIL  {card['title']}: {error}", file=sys.stderr)
        if not DRY:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)
    held_log.close()
    print(f"{done} written, {held} held (held.tsv), {failed} failed{' (dry run)' if DRY else ''}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
