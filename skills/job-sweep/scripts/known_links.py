#!/usr/bin/env python3
"""The known-link command for a markdown pipeline: says which posting links are already in the profile's tables.

  known_links.py <link> [<link> ...] [--file PATH ...]

Prints `KNOWN <link> <Company → Role>` for each link whose key (the job id inside the URL, tracking stripped) is
in a row of the Opportunities or Applications table, and `NEW <link>` otherwise: the same answers as
`notion/vagas_index.py --known`, which a sweep runs before it fetches a posting's text. Without `--file` it reads
`pipeline.md` in the profile folder; a `--file` is read whole (a log that existed before the plugin). Every URL
in a row counts: the Link column, a note, an external id cell. A link an earlier run read and rejected
(rejected.py) is `KNOWN` too, with the reason.

Python 3.9+, standard library only.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "notion"))
from career_profile import profile_dir  # noqa: E402
from link_keys import link_key  # noqa: E402
from rejected import job_key, ledger  # noqa: E402

URL = re.compile(r"https?://[^\s|)>\]]+")
TABLES = ("opportunities", "applications")


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def rows_of(text, every_table=False):
    """(header, cells) of each table row; tables under another heading (Outreach, Queue) are skipped unless
    `every_table` or the file has no heading before the table."""
    heading, header, wanted, out = None, None, True, []
    for line in text.splitlines():
        if line.startswith("#"):
            heading, header = line.lstrip("#").strip().lower(), None
            wanted = every_table or heading.split(" ")[0] in TABLES
        elif line.lstrip().startswith("|"):
            row = cells(line)
            if header is None:
                header = [c.lower() for c in row]
            elif not all(re.fullmatch(r":?-+:?", c) for c in row if c):
                if wanted or heading is None:
                    out.append((header, row))
        else:
            header = None if not line.strip() else header
    return out


def title_of(header, row):
    named = dict(zip(header, row))
    company, role = named.get("company", ""), named.get("role", "")
    return f"{company} → {role}" if company and role else next((c for c in row if c), "")


def index(paths):
    known = {}
    for path in paths:
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        for header, row in rows_of(text, every_table=path != default_file()):
            for url in URL.findall(" ".join(row)):
                key = link_key(url)
                if key:
                    known.setdefault(key, title_of(header, row))
    return known


def default_file():
    return os.path.join(profile_dir(), "pipeline.md")


def main(argv):
    files = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "--file"]
    links = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or argv[i - 1] != "--file")]
    if not links:
        print(__doc__)
        return 2
    known, rejected = index(files or [default_file()]), ledger()
    for link in links:
        key = link_key(link)
        dropped = rejected.get(job_key(link))
        title = known.get(key) or ("(rejected on %s: %s)" % dropped if dropped else None)
        print(f"KNOWN {link} {title}" if title else f"NEW {link}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
