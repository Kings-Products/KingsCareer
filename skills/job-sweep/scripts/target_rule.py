"""What a posting must be for the Notion scripts to keep it, read from the profile's `rules.md` → Targeting
table, one row per setting (a row whose value is empty or starts with "e.g." is not set):

| Target terms        | `ios`, `swift`, `swiftui`   words that make a title the target; empty → no stack filter |
| Other-stack terms   | `android`, `kotlin`         words of other stacks: a title with one and no target term is dropped |
| Excluded terms      | `flutter`, `react native`   a title with one of these is dropped even with a target term |
| Check-the-description terms | `mobile`             optional: a title with one and no target, other-stack or excluded term is
|                     |                             marked `check_description`, and the description decides |
| Ambiguous terms     | `SWIFT: ios, mobile, app`   an upper-case term that only counts with one of these words |
| Development roles only | `yes` / `no`              `yes` applies the built-in role-word checks (default with target terms), `no` skips them |
| Summary language    | `English`                   language of the cards' overview and restriction lines |
| Freshness           | `60 days`                   oldest posting worth recording (also read from `sources.md`; 60 when unset) |
| Country aliases     | `USA, US -> United States; UK -> United Kingdom`   spellings folded into one Country option |

A term matches as a whole word, case-insensitive; a space or hyphen inside it matches either.

Without Notion, the same rows filter a sweep's script results:

  target_rule.py filter <script-results.json> [--dry-run]

drops every job whose title is not the target (`is_target_role`) and lists the dropped titles under the source's
`not_target`; a job kept only to have its description checked gets `check_description: true`.

  target_rule.py check <card.json | run dir> [--final]

resolves the marked cards (a run dir: every `cards/*.json`), reading the posting with fetch_posting.py when the
card has no text. A target term in the description: the mark turns `false`. None: `verdict: "skip"`, `reason:
"not-target"`, which `rejected.py collect` files. A target and an excluded term, or no text: the card stays
marked for an agent to judge; with `--final` (before the card is recorded) it gets `to_decide`, the doubt in one
line, for the user. Python 3.9+, standard library only.
"""
import datetime
import glob
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "notion"))
from career_profile import profile_dir  # noqa: E402

FETCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "opportunity-log", "scripts",
                     "fetch_posting.py")
DOUBTS = {"both": "the description names a target term and an excluded one",
          "unreadable": "the description could not be read"}

# Words that a development title usually carries, and titles that merely sit around development.
DEV = re.compile(r"develop|engineer|engenheir|desenvolv|programm|programador|architect|arquitet|\blead\b|"
                 r"\bdev\b|\bsde\b|\bswe\b|software|tech lead|consultant|specialist|especialista|analista|expert|"
                 r"mobile|d[ée]velopp|desarroll|sviluppat|entwickl|ontwikkel|utveckl|programist|proqram|"
                 r"desenvolvimento|프로그래머|개발|開発|エンジニア|程序|工程师|technical staff|intern|est[áa]gi|"
                 r"\bstage\b|trainee|apprenti", re.I)
NOT_DEV = re.compile(r"\bqa\b|\btest|\bsdet\b|quality|support|technician|t[ée]cnico|help ?desk|service desk|"
                     r"administrator|\badmin\b|\bmdm\b|intune|jamf|endpoint|desktop|sales|vendas|recruit|"
                     r"manager|director|head of|gerente|marketing|designer|product owner|scrum", re.I)
DEFAULT_ALIASES = {"USA": "United States", "US": "United States", "U.S.": "United States",
                   "United States of America": "United States", "UK": "United Kingdom",
                   "Great Britain": "United Kingdom"}
LABELS = {"target terms": "include", "other-stack terms": "other", "excluded terms": "exclude",
          "ambiguous terms": "ambiguous", "development roles only": "dev_only", "summary language": "language",
          "country aliases": "aliases", "freshness": "freshness", "check-the-description terms": "check"}


def term_rx(term, flags=re.I):
    body = "[- ]?".join(re.escape(p) for p in re.split(r"[ -]", term.strip()))
    return re.compile(rf"(?<!\w){body}(?!\w)", flags)


def any_term(terms, text, flags=re.I):
    return any(term_rx(t, flags).search(text) for t in terms)


def _terms(value):
    return [t.strip().strip("`") for t in re.split(r"[,;·]", value or "") if t.strip().strip("`")]


def read_rows(path):
    rows = {}
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return rows
    for line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.lstrip().startswith("|") else []
        label = re.split(r"\s*\(", cells[0])[0].lower() if cells else ""
        if len(cells) >= 2 and label in LABELS:
            value = cells[1].replace("`", "").strip() if LABELS[label] in ("language", "dev_only") else cells[1]
            if value and not value.lower().startswith("e.g."):
                rows[LABELS[label]] = value
    return rows


def days(text, default=60):
    """The Freshness value in days ("60 days", "2 months", a bare number). Another unit is not guessed: the default."""
    text = re.sub(r"[*`]", "", text or "").strip()
    if not re.search(r"\d", text):
        return default
    age = re.match(r"(\d+)(?:[\s-]*([^\W\d_]+)\b.*)?$", text)
    unit = age and {"": 1, "day": 1, "week": 7, "month": 30, "year": 365}.get((age.group(2) or "").lower().rstrip("s"))
    if unit is None:
        print(f"warning: Freshness {text!r} is not in days, weeks, months or years; using {default} days", file=sys.stderr)
        return default
    return int(age.group(1)) * unit


class Target:
    def __init__(self, rows=None):
        rows = rows or {}
        self.include = _terms(rows.get("include"))
        self.other = _terms(rows.get("other"))
        self.exclude = _terms(rows.get("exclude"))
        self.check = _terms(rows.get("check"))
        # The role-word checks are for a stack target: with nothing configured nothing is dropped.
        self.dev_only = rows["dev_only"].lower() == "yes" if "dev_only" in rows else bool(self.include)
        self.language = rows.get("language", "English")
        self.max_age = days(rows.get("freshness", ""))
        self.ambiguous = {}
        for part in re.split(r";", rows.get("ambiguous", "").replace("`", "")):
            term, _, words = part.partition(":")
            if term.strip():
                self.ambiguous[term.strip()] = _terms(words)
        self.aliases = dict(DEFAULT_ALIASES)
        if "aliases" in rows:
            self.aliases = {}
            for group in rows["aliases"].replace("`", "").split(";"):
                names, _, to = group.partition("->")
                for alias in _terms(names):
                    if to.strip():
                        self.aliases[alias] = to.strip()

    def too_old(self, date, today):
        """A posting published more than `max_age` days before `today` (ISO dates); one with no date is not."""
        return bool(re.match(r"\d{4}-\d{2}-\d{2}", str(date or ""))) and str(date)[:10] < (datetime.date.fromisoformat(today)
                                               - datetime.timedelta(days=self.max_age)).isoformat()

    def has_target_term(self, text):
        return any_term(self.include, text)

    def other_stack_only(self, title):
        """A title of another stack with none of the target terms (only when target terms are set)."""
        return bool(self.include) and any_term(self.other, title) and not self.has_target_term(title)

    def is_target_role(self, role):
        """A development title of the target stack, as an aggregator card's role."""
        if self.include and not self.has_target_term(role):
            return False
        return self._role_words(role)

    def has_check_word(self, title):
        """A title whose description would have to name the target (only when target terms are set)."""
        return bool(self.include) and any_term(self.check, title) and not self.has_target_term(title)

    def check_title(self, title):
        """Kept, to be decided by its description."""
        return self.has_check_word(title) and not any_term(self.other, title) and self._role_words(title)

    def judge(self, description):
        """What a marked card's description says: "keep", "drop", "both" (target and excluded) or "unreadable"."""
        if not (description or "").strip():
            return "unreadable"
        # Line by line: across a whole description a companion of an ambiguous term is almost always somewhere.
        if not any(self._names_target(line) for line in description.splitlines()):
            return "drop"
        return "both" if any_term(self.exclude, description) else "keep"

    def _names_target(self, text):
        for term, companions in self.ambiguous.items():
            if not any_term(companions, text):
                text = term_rx(term, 0).sub(" ", text)
        return self.has_target_term(text)

    def _role_words(self, role):
        if self.dev_only and NOT_DEV.search(role):
            return False
        for term, companions in self.ambiguous.items():
            if term_rx(term, 0).search(role) and not any_term(companions, role):
                return False
        if self.dev_only:
            # A bare title ("Senior iOS", "iOS (Remote)") is a development role on a job board.
            bare = len(re.findall(r"\w+", re.sub(r"\(.*?\)", "", role))) <= 3
            if not DEV.search(role) and not bare:
                return False
        return not any_term(self.exclude, role)

    def country(self, name):
        return self.aliases.get(name.strip(), name.strip())


WARNED = set()


def load():
    path = os.path.join(profile_dir(), "rules.md")
    rows = read_rows(path)
    if "freshness" not in rows:
        rows.update({k: v for k, v in read_rows(os.path.join(profile_dir(), "sources.md")).items() if k == "freshness"})
    missing = [label.title() for label, key in (("target terms", "include"), ("other-stack terms", "other"),
                                                  ("excluded terms", "exclude")) if key not in rows]
    if "include" not in rows and path not in WARNED:
        WARNED.add(path)
        print(f"warning: {path} has no value for: {', '.join(missing)} (Targeting table). The scripts filter no "
              "stack until Target terms is set; nothing else is stopped.", file=sys.stderr)
    return Target(rows)


def filter_results(results, target):
    """Removes the jobs of a sources_run.py results list whose title is not the target; returns the count."""
    dropped = 0
    for source in results:
        jobs = source.get("jobs") or []
        keep, off = [], []
        for job in jobs:
            title = job.get("title") or ""
            if target.check_title(title):
                keep.append({**job, "check_description": True})
            elif target.is_target_role(title):
                keep.append(job)
            else:
                off.append(job.get("title"))
        if keep != jobs:
            source["jobs"] = keep
        if off:
            source["not_target"] = off
            dropped += len(off)
    return dropped


def fetch_text(link):
    try:
        out = subprocess.run([sys.executable, "-I", FETCH, link], capture_output=True, text=True, timeout=120).stdout
        return json.loads(out).get("text") or ""
    except (subprocess.TimeoutExpired, ValueError):
        return ""


def check_card(card, target, final):
    """Resolves a marked card in place and returns the judgement; None when there is nothing to resolve. A card
    already recorded, or that nobody can apply to, is left as it is."""
    if card.get("check_description") is not True or card.get("created") or card.get("verdict") not in (None, "", "new") \
            or card.get("apply") not in (None, "", "ok"):
        return None
    if not (card.get("description") or "").strip() and card.get("link"):
        card["description"] = fetch_text(card["link"])
    found = target.judge(card.get("description"))
    if found == "drop":
        card.update(check_description=False, verdict="skip", reason="not-target")
    elif found == "keep":
        card["check_description"] = False
    elif final:
        card.update(check_description=False, to_decide=DOUBTS[found])
    return found


def check(path, target, final):
    paths = sorted(glob.glob(os.path.join(path, "cards", "*.json"))) if os.path.isdir(path) else [path]
    counts = dict.fromkeys(("keep", "drop", "both", "unreadable"), 0)
    for file in paths:
        with open(file, encoding="utf-8") as f:
            card = json.load(f)
        found = check_card(card, target, final)
        if found:
            counts[found] += 1
            with open(file, "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)
            print(f"{found}: {card.get('title')}")
    print(f"checked by description: {counts['keep']} kept, {counts['drop']} dropped (no target term), "
          f"{counts['both']} with target and excluded terms, {counts['unreadable']} unreadable")


def main(argv):
    if len(argv) < 2 or argv[0] not in ("filter", "check"):
        print(__doc__)
        return 2
    if argv[0] == "check":
        check(argv[1], load(), "--final" in argv)
        return 0
    with open(argv[1], encoding="utf-8") as f:
        results = json.load(f)
    dropped = filter_results(results, load())
    marked = any(j.get("check_description") for source in results for j in source.get("jobs") or [])
    if (dropped or marked) and "--dry-run" not in argv:
        with open(argv[1], "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"{dropped} jobs dropped as not the target" + (" (dry run)" if "--dry-run" in argv else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
