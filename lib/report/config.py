"""The optional `<profile>/reports.json`: where markdown reports and run state live, the visible strings and
extra flows.

    {"folder": "reports",                    # relative to the profile folder
     "state": "reports/.state",              # default: <folder>/.state
     "texts": {"done": "finished", "Source sweep": "Sweeping"},
     "flows": {"<job>": {"label": "...", "phases": [{"name": "...", "done": "<spec>", "total": "<spec>", "unit": "..."}]}}}
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.dirname(HERE)
NOTION = os.path.join(os.path.dirname(LIB), "skills", "job-sweep", "scripts", "notion")
for _path in (HERE, LIB, NOTION):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from career_profile_path import profile_dir  # noqa: E402
from flows import FLOWS, FRONTS  # noqa: E402

# Every visible string that is not a flow's label, phase name or unit (those are overridden by their English text).
TEXTS = {
    "in-progress": "in progress", "done": "done", "failed": "failed", "paused": "paused", "needs-you": "needs you",
    "status": "Status", "started": "Started", "ended": "Ended", "duration": "Duration", "summary": "Summary",
    "progress": "Progress", "opportunities": "Opportunities", "metrics": "Metrics", "tokens": "Tokens",
    "cost": "Cost", "phases": "Status", "phase": "Phase", "situation": "Situation",
    "row-done": "done", "row-running": "in progress", "row-resumed": "in progress (resumed)",
    "row-paused": "paused here", "row-failed": "failed here",
    "resumes": "resumes at {time}", "paused-summary": "Paused at the usage limit", "failed-summary": "Failed",
    "stalled": "Stopped: nothing written in the run folder for {n} h",
    "no-report": "No report file from the run (incomplete?): see the end of the log in the body",
    "log-end": "End of the log", "failure": "Failure", "details": "Details", "details-suffix": "details",
    "waiting": "Waiting for you", "waiting-one": "{n} waits for you: {kinds}",
    "waiting-many": "{n} wait for you: {kinds}", "login": "login", "captcha": "captcha", "review": "review",
    "invite": "invitation", "and": "and",
    "continue": "continue", "answer": "Your answer:",
    "how-roles": "Tick what you released. Unticked items stay as they are. A ticked item's text is approved as "
                 "shown. An answer goes inside its item, after \"Your answer:\".",
    "how-choice": "Tick your choice.",
    "ask-markdown": "Then ask to continue this run.", "ask-notion": "Then set this page's status to {status}.",
    "sources-by-script": "sources by script", "second-try": "second try", "agent-groups": "groups by an agent",
    "in-minutes": "in {n} min", "fronts": "Sources read", "front": "Front", "read": "Read", "failures": "Failures",
    "time": "Time", "fronts-took": "Read side by side: the step took {n} min",
    "recorded": "recorded", "via-api": "through an API", "via-page": "through a page", "browser-only": "browser only",
    "not-recorded": "not recorded", "still-waiting": "waiting",
    "sent": "sent", "need-you": "need you", "not-sent": "not sent", "to-do": "to do",
    "tokens-total": "Total", "tokens-by-model": "By model", "part": "Part", "parts-total": "Total of {n} parts",
    "agent": "Agent", "model": "Model", "input": "Input", "cache-write": "Cache write", "cache-read": "Cache read",
    "output": "Output", "main-session": "Main session",
}


class ConfigError(Exception):
    """reports.json cannot be used; the message says what to change."""


def _known(keys, allowed, where):
    if not isinstance(keys, dict):
        raise ConfigError(f"{where} must be an object")
    for key in keys:
        if key not in allowed:
            raise ConfigError(f"{where}: unknown key '{key}' (known: {', '.join(allowed)})")


def _texts(value):
    return isinstance(value, list) and all(isinstance(entry, str) for entry in value)


def _spec(value, where):
    if not isinstance(value, str) or (value.startswith("json:") and value.count(":") < 2):
        raise ConfigError(f"{where} must be a counter: a glob, json:<glob>:<test>, union:, lines: or items:")
    return value


def _flow(job, entry):
    where = f"flows.{job} in reports.json"
    _known(entry, ("label", "phases", "as", "continues"), where)
    if "as" in entry and entry["as"] not in FLOWS:
        raise ConfigError(f"{where}: as must be a built-in job ({', '.join(FLOWS)})")
    flow = dict(FLOWS.get(entry.get("as", job), {"label": job, "phases": []}))
    if "continues" in entry:
        if entry["continues"] not in ("roles", "choice"):
            raise ConfigError(f"{where}: continues is \"roles\" or \"choice\"")
        flow["continues"] = entry["continues"]
    if "label" in entry:
        flow["label"] = str(entry["label"])
    if "phases" in entry:
        if not isinstance(entry["phases"], list):
            raise ConfigError(f"{where}: phases must be a list")
        phases = []
        for phase in entry["phases"]:
            _known(phase, ("name", "done", "total", "unit"), f"{where}, a phase")
            if "name" not in phase or ("done" in phase) != ("total" in phase):
                raise ConfigError(f"{where}: a phase has a name, and done with total or neither")
            counter = (_spec(phase["done"], where), _spec(phase["total"], where),
                       str(phase.get("unit", ""))) if "done" in phase else None
            phases.append((str(phase["name"]), counter))
        flow.update(phases=phases, extra={})
    return flow


class Config:
    def __init__(self, data=None, profile=None):
        data = {} if data is None else data
        _known(data, ("folder", "state", "texts", "flows", "resume", "prune"), "reports.json")
        profile = profile or profile_dir()
        self.profile = profile
        self.resume = data.get("resume")
        if self.resume is not None and not (_texts(self.resume) and self.resume):
            raise ConfigError("resume in reports.json must be a command as a list of strings")
        self.prune = data.get("prune", {})
        if not isinstance(self.prune, dict) or not all(_texts(globs) for globs in self.prune.values()):
            raise ConfigError('prune in reports.json must be {"<job>": ["<glob>", ...]}')
        for key in ("folder", "state"):
            if key in data and not (isinstance(data[key], str) and data[key]):
                raise ConfigError(f"{key} in reports.json must be a path")
        self.folder = os.path.join(profile, os.path.expanduser(data.get("folder", "reports")))
        self.state = os.path.join(profile, os.path.expanduser(data["state"])) if "state" in data \
            else os.path.join(self.folder, ".state")
        flows = data.get("flows", {})
        if not isinstance(flows, dict):
            raise ConfigError("flows in reports.json must be an object")
        self.flows = dict(FLOWS, **{job: _flow(job, entry) for job, entry in flows.items()})
        names = list(FRONTS)
        for flow in self.flows.values():
            names.append(flow["label"])
            for name, counter in flow["phases"]:
                names += [name] + ([counter[2]] if counter else [])
        self.texts = data.get("texts", {})
        _known(self.texts, list(TEXTS) + sorted(set(names) - set(TEXTS)), "texts in reports.json")
        if not all(isinstance(value, str) for value in self.texts.values()):
            raise ConfigError("texts in reports.json must be strings")

    def flow(self, job):
        return self.flows.get(job, {"label": job, "phases": []})

    def t(self, key, **values):
        text = self.texts.get(key, TEXTS.get(key, key))
        for name, value in values.items():
            text = text.replace("{%s}" % name, str(value))
        return text


def load():
    profile = profile_dir()
    path = os.path.join(profile, "reports.json")
    if not os.path.exists(path):
        return Config(profile=profile)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as error:
        raise ConfigError(f"cannot read {path}: {error}")
    return Config(data, profile)
