"""The links table of an opportunity page: the other addresses of its posting, under the links heading. `read` and
`api` are the caller's Notion calls. Standard library only."""
import re
from urllib.parse import urlsplit

from career_profile import schema
from link_keys import link_key
from notion_blocks import heading, paragraph


def site(url):
    return urlsplit(url).netloc.removeprefix("www.")


def cell(text, url=None):
    return [{"type": "text", "text": {"content": text[:1900], "link": {"url": url} if url else None}}]


def table_row(where, url):
    return {"type": "table_row", "table_row": {"cells": [cell(where), cell(url[-60:], url)]}}


def links_section(rows, texts):
    head = {"type": "table_row", "table_row": {"cells": [cell(texts.text("links_place")), cell(texts.text("links_link"))]}}
    table_rows = [head] + [table_row(where, link) for where, link in dict.fromkeys(tuple(row) for row in rows) if link]
    return [heading(texts.text("links"), color="blue_background"),
            paragraph(texts.text("links_note")),
            {"type": "table", "table": {"table_width": 2, "has_column_header": True, "children": table_rows}}]


def links_table(page_id, read):
    """The page's table under the links heading (one that starts like the configured one), or None."""
    stem = " ".join(schema("opportunities").text("links").lower().split()[:2])
    after_heading = False
    for block in read(f"/v1/blocks/{page_id}/children?page_size=100").get("results", []):
        if block["type"].startswith("heading_"):
            text = block.get(block["type"], {}).get("rich_text", [])
            after_heading = stem in "".join(t.get("plain_text", "") for t in text).lower()
        elif after_heading and block["type"] == "table":
            return block
    return None


def table_links(page_id, read):
    """URLs in the links table of a page; [] when it has none."""
    table = links_table(page_id, read)
    if not table:
        return []
    links = []
    for row in read(f"/v1/blocks/{table['id']}/children?page_size=100").get("results", []):
        for cells in row.get("table_row", {}).get("cells", []):
            for part in cells:
                url = (part.get("href") or "") or (re.search(r"https?://\S+", part.get("plain_text", "")) or [""])[0]
                if url:
                    links.append(url)
    return links


def add_links(page_id, rows, names, api):
    """Rows added to the page's links table; the section is made when the page has none."""
    table = links_table(page_id, api)
    if table:
        api(f"/v1/blocks/{table['id']}/children", "PATCH", {"children": [table_row(*row) for row in rows]})
    else:
        api(f"/v1/blocks/{page_id}/children", "PATCH", {"children": links_section(rows, names)})


def swap_link(page_id, old, new, names, api):
    """`new` becomes the page's Link; `old` goes to the links table unless it is there."""
    if old and link_key(old) not in {link_key(u) for u in table_links(page_id, api)}:
        add_links(page_id, [(site(old), old)], names, api)
    api(f"/v1/pages/{page_id}", "PATCH", {"properties": names.payload("link", new)})
