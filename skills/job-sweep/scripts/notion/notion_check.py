#!/usr/bin/env python3
"""Checks the link between the profile and its Notion databases, read-only: for each database whose id is in
`notion.json`, compares the configured property names, types and option names with the live data source and
prints what is missing.

Usage: notion_check.py [opportunities|sources|applications|reports ...]     (default: every database that has an id)
       notion_check.py --schema                        every canonical key with its default name

Exit 0 when everything configured matches, 1 otherwise. Optional databases without an id are skipped.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import career_profile  # noqa: E402
from notion_schema import DBS, Db, SchemaError, describe  # noqa: E402


def check(fetch, ids, names=None, only=None):
    """(lines, ok): `fetch(data source id)` returns the data source; `ids` maps database -> id or None."""
    lines, ok, checked = [], True, 0
    for db in only or DBS:
        source = ids.get(db)
        if not source:
            if db == "reports" and not only:
                continue  # without an id the reports are markdown files: nothing to say
            lines.append(f"{db}: no id in notion.json -> data_sources.{db} (skipped)")
            continue
        checked += 1
        note = None
        try:
            live = fetch(source)
            problems = Db(db, names).problems(live)
            if db == "opportunities":
                note = Db(db, names).applied_off(live)
        except SchemaError as error:
            problems = [str(error)]
        except RuntimeError as error:
            problems = [f"cannot read the data source {source}: {error}"]
        if problems:
            ok = False
            lines.append(f"{db} ({source}): {len(problems)} problem(s)")
            lines += [f"  - {p}" for p in problems]
        else:
            lines.append(f"{db} ({source}): ok")
        if note:
            lines.append(f"  - {note}")
    if not checked:
        ok = False
        lines.append(f"no database id set: fill data_sources in {os.path.join(career_profile.profile_dir(), 'notion.json')}")
    return lines, ok


def main(argv):
    if "--schema" in argv:
        print(describe())
        return 0
    from notion_api import api
    ids = {db: career_profile.data_source_or_none(db) for db in DBS}
    lines, ok = check(lambda source: api(f"/v1/data_sources/{source}"), ids, career_profile.notion_config().get("names"),
                      [a for a in argv if a in DBS] or None)
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
