"""The career flows a run report can follow: their phases and how each phase is counted from the run folder.

A counter is (done, total, unit). Each side is a glob in the run folder, or:
  json:<glob>:<test>   files that pass the test: `field` (set), `field=a|b` (either value), `&` joins two
  union:<glob>+<glob>  distinct file names across the globs
  lines:<file>         non-empty lines of one file
  items:<file>         length of the JSON list in one file
Any phase also shows <run>/progress-<phase number>.json ({"done", "total", "unit"}) while a step keeps it.
`t` is the text lookup of config.Config: every string that reaches a report goes through it.
"""
import glob
import json
import os
import re


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def files(run, pattern):
    """The files of a glob; a step's progress-<n>.json is never one of the things counted."""
    return [f for f in glob.glob(os.path.join(run, pattern))
            if not re.fullmatch(r"progress-[0-9]+\.json", os.path.basename(f))]


def count(run, spec):
    kind, _, name = spec.partition(":")
    if kind in ("lines", "items"):
        try:
            with open(os.path.join(run, name), encoding="utf-8", errors="ignore") as f:
                return sum(1 for line in f if line.strip()) if kind == "lines" else len(json.load(f))
        except (OSError, ValueError, TypeError):
            return 0
    if kind == "union":
        return len({os.path.basename(f) for pattern in name.split("+") for f in files(run, pattern)})
    if kind != "json":
        return len(files(run, spec))
    pattern, _, test = name.partition(":")
    tests = [t.partition("=")[::2] for t in test.split("&")]
    total = 0
    for f in files(run, pattern):
        try:
            item = read_json(f)
            total += all(item.get(field) in value.split("|") if value else bool(item.get(field)) for field, value in tests)
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    return total


def _values(run, pattern, field):
    """The `field` of every readable JSON file of the glob."""
    out = []
    for f in files(run, pattern):
        try:
            out.append(read_json(f).get(field))
        except (OSError, ValueError, AttributeError):
            continue
    return out


def step_progress(run, number, t):
    """What the step of this phase wrote about itself, as "1250/2873 sources"; None without it."""
    try:
        step = read_json(os.path.join(run, f"progress-{number}.json"))
        return f"{step['done']}/{step['total']} {t(step.get('unit', 'sources'))}"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def run_progress(run):
    """What the sources runner rewrites after each source."""
    return read_json(os.path.join(run, "scripts", "run-progress.json"))


def sweep_counts(run, text, t):
    """The source sweep, in sources: "1250/2865 sources by script · 3/9 groups by an agent". Without
    run-progress.json the groups count stands alone."""
    try:
        now_at = run_progress(run)
        out = f"⏳ {now_at['read']}/{now_at['total']} {t('sources-by-script')}"
        fronts = now_at.get("fronts") or []
        if len(fronts) > 1:
            out += " (" + " · ".join(_front_line(f, t) for f in fronts) + ")"
        retry = now_at.get("retry")
        if retry and retry["read"] < retry["total"]:
            out += f" ({t('second-try')}: {retry['read']}/{retry['total']})"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return text
    groups = count(run, "groups/*.md")
    if groups:
        out += f" · {count(run, 'groups/*.done')}/{groups} {t('agent-groups')}"
    return out


def _front_line(front, t):
    """"Workday wd5 12/45", or "✅ Workday wd5 45/45 in 22 min" once it is all read."""
    text = f"{t(front['name'])} {front['read']}/{front['total']}"
    if front["read"] >= front["total"]:
        text = f"✅ {text} {t('in-minutes', n=round(front.get('minutes', 0)))}"
    return text


def fronts_section(run, t):
    """The finished report's table of the fronts read side by side; empty for a run that left none."""
    try:
        state = run_progress(run)
        rows = [f"| {t(f['name'])} | {f['read']}/{f['total']} | {f['failed'] or '-'} | {round(f.get('minutes', 0))} min |"
                for f in state.get("fronts") or []]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""
    if not rows:
        return ""
    head = f"| {t('front')} | {t('read')} | {t('failures')} | {t('time')} |\n|---|---|---|---|"
    end = f"\n\n{t('fronts-took', n=round(state['minutes']))}" if state.get("minutes") else ""
    return f"\n## {t('fronts')}\n{head}\n" + "\n".join(rows) + end + "\n"


def check_counts(run, text, t):
    """Validated leads by outcome, after the phase's own count."""
    if not text:
        return text
    api = page = browser = none = waiting = 0
    for f in files(run, os.path.join("results", "*.json")):
        try:
            lead = read_json(f)
            verdict = lead.get("verdict")
            # What is in the sources already counts by how it is read, with or without its script yet.
            done = lead.get("recorded") or lead.get("script")
            if done and verdict == "api":
                api += 1
            elif done and verdict == "page-ok":
                page += 1
            elif verdict in ("needs-browser", "browser-only") or done and verdict == "login":
                browser += 1
            elif done or verdict in ("no-listing", "no-site", "dead", "not-tech", "captcha"):
                none += 1
            else:
                waiting += 1
        except (OSError, ValueError, AttributeError):
            continue
    return (f"{text} · {t('recorded')}: {api} {t('via-api')}, {page} {t('via-page')} · {browser} {t('browser-only')}"
            f" · {none} {t('not-recorded')} · {waiting} {t('still-waiting')}")


def apply_counts(run, t):
    """The applications' outcomes so far, for the report's summary."""
    results = _values(run, os.path.join("roles", "*.json"), "result")
    if not results:
        return ""
    parts = [f"{results.count('sent')} {t('sent')}",
             f"{results.count('waiting') + results.count('blocked')} {t('need-you')}",
             f"{results.count('skipped')} {t('not-sent')}"]
    if results.count(None):
        parts.append(f"{results.count(None)} {t('to-do')}")
    return " · ".join(parts)


FLOWS = {
    "job-sweep": {"label": "Job sweep", "extra": {2: sweep_counts}, "phases": [
        ("Index of the pipeline", None),
        ("Source sweep", ("groups/*.done", "groups/*.md", "groups")),
        ("Browser re-read", ("groups/reroute-*.done", "groups/reroute-*.md", "groups")),
        ("Duplicates", None),
        ("Verification", ("verify/*[0-9].done", "verify/*[0-9].[lt][ix]*t", "groups")),
        # A card counts only once it is new: the totals of these two phases are new cards.
        ("Enrichment", ("json:cards/*.json:apply&verdict=new", "json:cards/*.json:verdict=new", "roles")),
        ("Recording", ("json:cards/*.json:created", "json:cards/*.json:verdict=new|merge|same-origin", "roles")),
        ("Triage and report", None),
    ]},
    # The run folder is the source queue: leads are its *.json, each validated lead leaves results/<lead>.json,
    # and a lead file is deleted once recorded while its result stays.
    "source-check": {"label": "Source check", "extra": {2: check_counts, 3: check_counts, 4: check_counts}, "phases": [
        ("Queue", None),
        ("Source validation", ("results/*.json", "union:*.json+results/*.json", "sources")),
        ("Recording", ("json:results/*.json:recorded", "results/*.json", "sources")),
        ("Scripts", ("json:results/*.json:script", "json:results/*.json:wants_script", "scripts")),
        ("Report", None),
    ]},
    # The run folder holds one file per script of the repair queue, listed at the start.
    "source-repair": {"label": "Script repair", "phases": [
        ("Read again", None),
        ("Diagnosis and repair", ("json:*.json:result", "json:*.json:problem", "scripts")),
        ("Confirmation", ("json:*.json:confirmed", "json:*.json:result=repaired", "repaired")),
        ("Report", None),
    ]},
    "job-apply": {"label": "Job applications", "live": apply_counts, "continues": "roles", "phases": [
        ("List and check", ("roles/*.json", "roles/*.json", "roles")),
        ("Applications", ("json:roles/*.json:result", "roles/*.json", "roles")),
        ("LinkedIn invitations", ("json:roles/*.json:invite", "json:roles/*.json:result=sent", "sent")),
        ("E-mail confirmation", ("json:roles/*.json:email_check", "json:roles/*.json:result=sent", "sent")),
        ("Report", None),
    ]},
    # No phases: the progress is records checked out of records to check.
    "opportunity-status": {"label": "Opportunity status", "phases": [],
                           "bar": ("lines:results.jsonl", "items:pages.json")},
}
# Names a report shows that no phase holds: the runner's fronts.
FRONTS = ("Other sources", "Workday (other servers)")


def phase_text(flow, run, number, t):
    """The row of the running phase, or None when nothing counts it (the row keeps "in progress")."""
    if not 0 < number <= len(flow["phases"]):
        return None
    counter, text = flow["phases"][number - 1][1], None
    if counter:
        done, total, unit = counter
        whole = count(run, total)
        # Nothing to count yet: "0/0" would say nothing.
        text = f"⏳ {count(run, done)}/{whole} {t(unit)}" if whole else None
    extra = flow.get("extra", {}).get(number)
    if extra:
        text = extra(run, text, t)
    step = step_progress(run, number, t)
    if step:
        text = f"{text} · {step}" if text else f"⏳ {step}"
    return text
