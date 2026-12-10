#!/usr/bin/env python3
"""Markdown → Notion API blocks: one converter for every script that writes a page through the API.

It knows nothing of any database or workflow. A script imports it and sends the blocks its own way; from the
shell it prints them, or appends them to a page through the `ntn` CLI.

  notion_blocks.py <file.md | -> [--heading-color COLOR]           prints the JSON list of blocks
  notion_blocks.py <file.md | -> [--heading-color COLOR] --append PAGE_ID     appends them to the page

What it renders:
  # / ## / ### titles · pipe tables (split at Notion's 100 rows, header repeated) · "- " and "1. " lists, with one
  level inside · consecutive "> " lines as one quote · **bold**, with links inside · [label](url) · `code`
What it cleans: HTML left by a model. A <br>, </p> or <li> becomes a line, any other tag goes, entities are decoded.

As a module: blocks(markdown), and rich / paragraph / bullet / heading / table for pages built in code.
Python 3.9+, standard library only.
"""
import argparse
import html
import json
import re
import subprocess
import sys

TEXT_LIMIT = 1900      # Notion takes 2000 characters per rich-text object
CHILDREN_LIMIT = 100   # and 100 blocks (or table rows) per request
INLINE = re.compile(r"\*\*(?P<bold>.+?)\*\*|\[(?P<label>(?:[^\[\]]|\[[^\[\]]*\])+)\]\((?P<url>https?://[^)\s]+)\)"
                    r"|`(?P<code>[^`]+)`")
TAGS = re.compile(r"</?(?:p|div|span|ul|ol|li|strong|b|em|i|u|a|h\d|blockquote|details|summary)(?:\s[^>]*)?>", re.I)


def rich(text, bold=False, code=False):
    """**bold** (links inside included) and [label](url) into rich-text objects. Backticks stay as written unless
    `code`: text copied literally from somewhere else may hold them for its own reasons."""
    out, pos = [], 0

    def push(chunk, url=None, mono=False):
        for i in range(0, len(chunk), TEXT_LIMIT):
            out.append({"type": "text",
                        "text": {"content": chunk[i:i + TEXT_LIMIT], "link": {"url": url} if url else None},
                        "annotations": {"bold": bold, "code": mono}})

    for match in INLINE.finditer(text):
        if match["code"] is not None and not code:
            continue
        push(text[pos:match.start()])
        if match["bold"] is not None:
            out += rich(match["bold"], bold=True, code=code)
        elif match["code"] is not None:
            push(match["code"], mono=True)
        else:
            push(match["label"], url=match["url"])
        pos = match.end()
    push(text[pos:])
    return out or [{"type": "text", "text": {"content": ""}}]


def block(kind, text, bold=False, code=False):
    return {"type": kind, kind: {"rich_text": rich(text, bold, code)}}


def paragraph(text, bold=False, code=False):
    return block("paragraph", text, bold, code)


def bullet(text, code=False):
    return block("bulleted_list_item", text, code=code)


def heading(text, level=2, color=None):
    made = block("heading_%d" % level, text)
    if color:
        made["heading_%d" % level]["color"] = color
    return made


def table(rows, code=False):
    """Table blocks, the first row as header; a long one is split and the header repeated."""
    width = max(len(r) for r in rows)
    header, body = rows[0], rows[1:]
    step = CHILDREN_LIMIT - 1

    def row(cells):
        return {"type": "table_row",
                "table_row": {"cells": [rich(c, code=code) for c in cells + [""] * (width - len(cells))]}}
    return [{"type": "table", "table": {"table_width": width, "has_column_header": True,
                                        "children": [row(r) for r in [header] + body[i:i + step]]}}
            for i in range(0, max(len(body), 1), step)]


def without_html(markdown):
    """Drops HTML, line by line, so that a quote stays a quote and a table row stays one row."""
    def clean(line):
        prefix = re.match(r"\s*(?:>\s?)?", line).group(0)
        if line.lstrip().startswith("|"):
            line = re.sub(r"<br\s*/?>", " ", line, flags=re.I)
        line = re.sub(r"\s*<br\s*/?>\s*|</(?:p|div|h\d)>\s*(?=\S)", lambda _: "\n" + prefix, line, flags=re.I)
        line = re.sub(r"<li[^>]*>", "\n- ", line, flags=re.I)
        return html.unescape(TAGS.sub("", line))
    return "\n".join(clean(line) for line in markdown.splitlines())


def blocks(markdown, nest=True, heading_color=None):
    """The whole document. An indented list item, quote or paragraph goes inside the list item above it;
    nest=False keeps one level, for a body that is itself going inside another block."""
    out, rows, quote = [], [], []
    parent = None  # the last top-level list item, which an indented line belongs to

    def put(item, indented):
        if indented and nest and parent:
            parent[parent["type"]].setdefault("children", []).append(item)
        else:
            out.append(item)

    def flush():
        if rows:
            out.extend(table(rows, code=True))
        if quote:
            text = "\n".join(line for line, _ in quote).strip()
            if text:
                put(block("quote", text, code=True), quote[0][1])
        rows.clear()
        quote.clear()

    for raw in without_html(markdown).splitlines() + [""]:
        line, indented = raw.strip(), raw.startswith((" ", "\t"))
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                rows.append(cells)
            continue
        if line.startswith(">"):
            quote.append((re.sub(r"^>\s?", "", line), indented))
            continue
        flush()
        if not line or re.fullmatch(r"-{3,}", line):
            continue
        item = re.match(r"[-*] (.*)|\d+\. (.*)", line)
        title = re.match(r"(#{1,3}) (.*)", line)
        if item:
            made = block("bulleted_list_item" if item[1] is not None else "numbered_list_item",
                         item[1] if item[1] is not None else item[2], code=True)
            put(made, indented)
            if not (indented and parent):
                parent = made
        elif title:
            level = 3 if len(title[1]) == 3 else 2
            out.append(heading(title[2], level, heading_color if level == 2 else None))
            parent = None
        else:
            put(paragraph(line, code=True), indented)
            if not indented:
                parent = None
    flush()
    return out


def append(page_id, children):
    for i in range(0, len(children), CHILDREN_LIMIT):
        run = subprocess.run(["ntn", "api", "/v1/blocks/%s/children" % page_id, "-X", "PATCH", "-d", "@-"],
                             input=json.dumps({"children": children[i:i + CHILDREN_LIMIT]}),
                             capture_output=True, text=True)
        try:
            answer = json.loads(run.stdout or "{}")
        except ValueError:
            answer = {}
        if not answer.get("results"):
            sys.exit("not appended from block %d on: %s" % (i, answer.get("message") or (run.stdout + run.stderr)[:300]))


def main():
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("file", help="a markdown file, or - for stdin")
    args.add_argument("--heading-color", help="color of the ## titles, as the API names it (blue_background)")
    args.add_argument("--append", metavar="PAGE_ID")
    opts = args.parse_args()
    if opts.file == "-":
        text = sys.stdin.read()
    else:
        with open(opts.file, encoding="utf-8") as f:
            text = f.read()
    made = blocks(text, heading_color=opts.heading_color)
    if opts.append:
        append(opts.append, made)
        print("%d blocks appended" % len(made))
    else:
        print(json.dumps(made, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
