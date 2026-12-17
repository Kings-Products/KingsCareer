"""Counts the active sources a sweep read, from the sources page (a markdown table).

usage: sources_read.py <YYYY-MM-DD> <sources.md> [--active-col Active] [--last-run-col "Last run"]
prints: {"read": n, "active": n, "total": n}

A source is active when its activation cell is on (on, yes, true, ativado), and read when its last
run starts with the given date. Run it after the sweep updated the last runs (and after the pull,
when the page is a mirror of a database). A page without an activation column counts every row.
"""
import argparse
import json
import re

ESCAPED_PIPE = re.compile(r"\\\|")
ON = {"on", "yes", "true", "ativado", "ativo", "sim"}


def cells(line):
    return [c.strip() for c in ESCAPED_PIPE.sub("", line).strip().strip("|").split("|")]


def count(path, date, active_col, last_run_col):
    total = active = read = 0
    header = None
    for line in open(path, encoding="utf-8"):
        if not line.lstrip().startswith("|"):
            header = None
            continue
        row = cells(line)
        if header is None:
            names = [c.lower() for c in row]
            header = (names.index(active_col.lower()) if active_col.lower() in names else None,
                      names.index(last_run_col.lower())) if last_run_col.lower() in names else False
            continue
        if not header or set("".join(row)) <= set("-: "):
            continue
        a, r = header
        if len(row) <= r or not any(row):
            continue
        total += 1
        if a is None or row[a].lower() in ON:
            active += 1
            read += row[r].startswith(date)
    return {"read": read, "active": active, "total": total}


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("date")
    p.add_argument("page")
    p.add_argument("--active-col", default="Active")
    p.add_argument("--last-run-col", default="Last run")
    a = p.parse_args()
    print(json.dumps(count(a.page, a.date, a.active_col, a.last_run_col)))


if __name__ == "__main__":
    main()
