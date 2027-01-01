#!/usr/bin/env python3
"""Reads the work mode and the level a posting states, before the enrichment agents, so neither is left
"not stated" when the title, the header or the text says it.

Usage: mode_level.py <run dir> [--dry-run]     (every card in <run>/cards/)

The rules are those of ../mode_level.py (hybrid wording wins; on-site or remote wording alone decides; both or
none is left to the agent with the snippets; the level comes from the title, then the years asked; an ambiguous
level word goes to `hint.senioridade`). Here the
fields are the card's: the mode is read from the title, `description_header`, `local`, `modelo_fonte` (the badge
the source page shows) and the text, and written to `modelo`; the level goes to `senioridade`. The words
written are the database's option names (`notion.json` → `names` → `options` → `model`, `seniority`).

A card that already has `modelo` or `senioridade` keeps it. What this script decides goes into the
card; what it can't decide goes into `hint` with the snippets it saw, for the agent to read.
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from career_profile import schema  # noqa: E402
from notion_schema import normalize_card  # noqa: E402

spec = importlib.util.spec_from_file_location("job_mode_level", os.path.join(HERE, "..", "mode_level.py"))
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)


def card_format():
    names = schema("opportunities")
    return core.Format(head=("title", "description_header", "local", "modelo_fonte"), mode="modelo",
                       level="senioridade", modes={k: names.option("model", k) for k in core.MODES},
                       levels={k: names.option("seniority", k) for k in core.LEVEL_NAMES}, remote_flag=False)


def main():
    if {"-h", "--help"} & set(sys.argv[1:]):   # never taken for a run folder
        print(__doc__)
        return
    run, dry = sys.argv[1], "--dry-run" in sys.argv
    counts = {"jobs": 0, "modelo": 0, "senioridade": 0, "hint": 0}
    core.enrich_folder(os.path.join(run, "cards"), dry, card_format(), counts, normalize_card)
    print(f"{counts['jobs']} cards: modelo set on {counts['modelo']}, senioridade on {counts['senioridade']}, "
          f"{counts['hint']} with mixed mode wording left to the agent" + core.level_hints(counts)
          + (" (dry run)" if dry else ""))


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(HERE, "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
