#!/usr/bin/env python3
"""Creates the Oportunidades pages from verified sweep cards, through the Notion API (no AI, no MCP).

Usage: create_opportunities.py <run dir> [--dry-run]

For each card in <run dir>/cards/*.json (format: card-format.md):
  verdict "new"   → one page: properties, Overview, Obrigatório, Contato, "Descrição da vaga" (a synced
                    block with the literal text) and, when the card has copies, "Links por país".
  verdict "merge" → no page: its link and country become a row of the "Links por país" table of the page
                    in `merge_into`, and the country joins that page's País. Roles are grouped by day: only a
                    page created on the run's date takes a merge; a `merge_into` page from an earlier date
                    (a repost, a closed or expired page included) is never reopened, the card becomes a new
                    page instead, with that page as its `previous`.
  `previous`        (a page id, or a list) an earlier page of the same role: the new page's body opens with
                    "Republicação de: <mention of that page>".
Cards already carrying `created` are skipped, so a second run never duplicates. A "new" card is held
back, never created, when it has no company (`held: "no company"`: back to the verifier, which names it)
or when its link, which enrichment may have swapped for the employer's original, is already a page
(`held: "known link <page id>"`); both are printed as HOLD and listed in <run>/held.tsv. Requests go one at a time
with a pause and retries, inside Notion's limit of about 3 per second.
"""
import datetime, glob, json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vagas_index import index_items, link_key, local_date, run_date  # noqa: E402
import notion_blocks  # noqa: E402  (the shared Markdown to Notion converter)
from notion_blocks import bullet, paragraph, rich  # noqa: E402,F401  (other scripts import them from here)

from notion_api import api  # noqa: E402
from career_profile import data_source  # noqa: E402

DATA_SOURCE = data_source("opportunities")
DRY = "--dry-run" in sys.argv
# Synonyms an agent may write for a country that already has an option; the select would get a duplicate.
COUNTRY_ALIASES = {"Estados Unidos": "EUA", "United States": "EUA", "USA": "EUA", "US": "EUA"}


def countries_of(names):
    return list(dict.fromkeys(COUNTRY_ALIASES.get(n.strip(), n.strip()) for n in names if n and n.strip()))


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


def links_section(rows):
    table_rows = [{"type": "table_row", "table_row": {"cells": [cell("País / local"), cell("Link")]}}]
    table_rows += [{"type": "table_row", "table_row": {"cells": [cell(where), cell(link[-60:], link)]}}
                   for where, link in rows if link]
    return [heading("Links por país"),
            paragraph("Mesmo anúncio publicado uma vez por país ou cidade (texto idêntico). Uma página só; cada linha é o link daquele país."),
            {"type": "table", "table": {"table_width": 2, "has_column_header": True, "children": table_rows}}]


def properties(card):
    today = datetime.date.today().isoformat()
    # Every title is "Empresa → Vaga": the duplicate check keys the company on that prefix.
    title = card["title"] if "→" in card["title"] or not card.get("empresa") else f"{card['empresa']} → {card['title']}"
    props = {"Vaga": {"title": rich(title)}}

    def text_prop(name, value):
        if value:
            props[name] = {"rich_text": rich(value)}

    def select(name, value):
        if value:
            props[name] = {"select": {"name": value}}

    def multi(name, values):
        if values:
            props[name] = {"multi_select": [{"name": v} for v in values]}

    text_prop("Empresa", card.get("empresa"))
    text_prop("Local", card.get("local"))
    text_prop("Valor aprox.", card.get("valor"))
    for name, key in (("Link", "link"), ("Post", "post")):
        if card.get(key):
            props[name] = {"url": card[key]}
    if card.get("email"):
        props["E-mail"] = {"email": card["email"]}
    if card.get("criacao"):
        props["Criação da vaga"] = {"date": {"start": card["criacao"]}}
    countries = countries_of((card.get("pais") or []) + [c["pais"] for c in card.get("copies") or [] if c.get("pais")])
    multi("País", countries)
    multi("Contrato", [card["contrato"]] if isinstance(card.get("contrato"), str) else card.get("contrato"))
    select("Modelo", card.get("modelo"))
    select("Moeda", card.get("moeda"))
    select("Senioridade", card.get("senioridade"))
    multi("Tecnologias", card.get("tecnologias"))
    multi("Setor", [card["setor"]] if isinstance(card.get("setor"), str) else card.get("setor"))
    # A card holds the posting's text fetched in this run, so the posting answered open: Ative unless closed.
    props["Status"] = {"status": {"name": "Closed" if card.get("status") == "Closed" else "Ative"}}
    props["Verificada em"] = {"date": {"start": today}}
    return props


def schema_types():
    """The data source's property types, so a select/multi_select mismatch is fixed before writing."""
    data = api(f"/v1/data_sources/{DATA_SOURCE}")
    return {name: prop["type"] for name, prop in data["properties"].items()}


def fit_types(props, types):
    for name in list(props):
        kind = types.get(name)
        if kind is None:
            props.pop(name)
        elif kind == "select" and "multi_select" in props[name]:
            values = props[name]["multi_select"]
            props[name] = {"select": values[0]} if values else props.pop(name)
        elif kind == "multi_select" and "select" in props[name]:
            props[name] = {"multi_select": [props[name]["select"]]}
    return props


def previous_line(card):
    """"Republicação de: <page>, <page>" for the earlier pages of the same role, or None."""
    ids = card.get("previous") or []
    ids = [ids] if isinstance(ids, str) else ids
    if not ids:
        return None
    text = [{"type": "text", "text": {"content": "Republicação de: "}, "annotations": {"bold": True}}]
    for i, page_id in enumerate(ids):
        if i:
            text.append({"type": "text", "text": {"content": ", "}})
        text.append({"type": "mention", "mention": {"type": "page", "page": {"id": page_id}}})
    return {"type": "paragraph", "paragraph": {"rich_text": text}}


def create(card, types):
    children = [heading("Overview"), paragraph(card.get("overview") or "")]
    if previous_line(card):
        children.insert(0, previous_line(card))
    if card.get("restricao") and card["restricao"] != "-":
        children.append(paragraph(f"**Restrição:** {card['restricao']}"))
    if card.get("obrigatorio"):
        children.append(paragraph("Obrigatório", bold=True))
        children += [bullet(item) for item in card["obrigatorio"]]
    children.append(empty())
    contact = card.get("contato")
    if contact and contact.get("nome"):
        line = f"{contact['nome']} — {contact.get('papel') or 'contato'}"
        if contact.get("linkedin"):
            line += f" — [LinkedIn]({contact['linkedin']})"
        if contact.get("email"):
            line += f" · {contact['email']}"
        children += [heading("Contato"), bullet(line), empty()]
    description = description_blocks(card)
    children.append(heading("Descrição da vaga"))
    children.append({"type": "synced_block", "synced_block": {"synced_from": None, "children": description[:90]}})
    if card.get("copies"):
        rows = [((", ".join(card.get("pais") or []) or card.get("local") or "-"), card.get("link"))]
        rows += [(c.get("local") or c.get("pais") or "-", c.get("link")) for c in card["copies"]]
        children += links_section(rows)
    if DRY:
        return {"id": "dry-run", "url": "", "blocks": len(children) + len(description)}
    page = api("/v1/pages", "POST", {"parent": {"type": "data_source_id", "data_source_id": DATA_SOURCE},
                                     "properties": fit_types(properties(card), types), "children": children})
    rest = description[90:]
    if rest:
        synced = next(b for b in api(f"/v1/blocks/{page['id']}/children?page_size=100")["results"] if b["type"] == "synced_block")
        for i in range(0, len(rest), 100):
            api(f"/v1/blocks/{synced['id']}/children", "PATCH", {"children": rest[i:i + 100]})
    return {"id": page["id"], "url": page["url"]}


def merge(card):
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
        api(f"/v1/blocks/{target}/children", "PATCH", {"children": links_section([(where, card["link"])])})
    page = api(f"/v1/pages/{target}")
    countries = [o["name"] for o in page["properties"]["País"]["multi_select"]]
    new = [c for c in countries_of(card.get("pais") or []) if c not in countries]
    props = {"Verificada em": {"date": {"start": datetime.date.today().isoformat()}}}
    if new:
        props["País"] = {"multi_select": [{"name": c} for c in countries + new]}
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
    run = sys.argv[1]
    types = schema_types() if not DRY else {}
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
        card = json.load(open(path, encoding="utf-8"))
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
                card["created"] = merge(card) if card["verdict"] == "merge" else create(card, types)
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
