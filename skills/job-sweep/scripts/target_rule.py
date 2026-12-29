"""What a posting must be for the Notion scripts to keep it, read from the profile's `rules.md` → Targeting
table, one row per setting (a row whose value is empty or starts with "e.g." is not set):

| Target terms        | `ios`, `swift`, `swiftui`   words that make a title the target; empty → no stack filter |
| Other-stack terms   | `android`, `kotlin`         words of other stacks: a title with one and no target term is dropped |
| Excluded terms      | `flutter`, `react native`   a title with one of these is dropped even with a target term |
| Check-the-description terms | `mobile`     optional: a title with one and no target, other-stack or excluded term is
|                     |                             marked `check_description`, and the description decides. With
|                     |                             development roles only, the title needs a development word (`mobile`
|                     |                             alone is not one) or nothing beyond level, mode, place and area |
| Ambiguous terms     | `SWIFT: ios, mobile, app`   an upper-case term that only counts with one of these words |
| Development roles only | `yes` / `no`              `yes` applies the built-in role-word checks, for software development searches; `no` (default) skips them |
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
card has no text, or only the text of the link it had before its origin was found. A target term: the mark turns
`false`. None, in a long enough text of the page where one applies (or of a LinkedIn job page): `verdict: "skip"`,
`reason: "not-target"`, filed in `rejected.md` with the card moved to `<run>/cards-rejected/`. Otherwise the card stays marked for an agent to judge: a target term beside an
excluded or other-stack one, an ambiguous term without its companion, a snippet, a text that may not be the
origin's, no text. With `--final` (before the card is recorded) such a card gets `to_decide`, the doubt in one
line, for the user. What it drops is listed in `<run>/scripts/check-dropped-titles.tsv`. Python 3.9+, standard
library only.
"""
import concurrent.futures
import datetime
import glob
import json
import os
import re
import subprocess
import sys
from urllib.parse import urlsplit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "notion"))
from career_profile import profile_dir  # noqa: E402
from origin import HIRING  # noqa: E402
import rejected  # noqa: E402

FETCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "opportunity-log", "scripts",
                     "fetch_posting.py")
DOUBTS = {"both": "the description names a target term beside an excluded or other-stack one",
          "unsure": "the description is too thin or unclear to rule the target out",
          "unreadable": "the description could not be read"}
# Shorter than this is a teaser: not naming the target in it proves nothing.
SNIPPET = 400
FETCH_WORKERS = 4

# Words that a development title usually carries, and titles that merely sit around development.
DEV = re.compile(r"develop|engineer|engenheir|desenvolv|programm|programador|architect|arquitet|\blead\b|"
                 r"\bdev\b|\bsde\b|\bswe\b|software|tech lead|consultant|specialist|especialista|analista|expert|"
                 r"mobile|d[ée]velopp|desarroll|sviluppat|entwickl|ontwikkel|utveckl|programist|proqram|"
                 r"desenvolvimento|프로그래머|개발|開発|エンジニア|程序|工程师|technical staff|intern|est[áa]gi|"
                 r"\bstage\b|trainee|apprenti", re.I)
# "mobile" says where, not what: beside a check word the title still has to name a development role.
DEV_BESIDE_CHECK = re.compile(DEV.pattern.replace("mobile|", ""), re.I)
# What a title may carry beside its check word and still say nothing against it: level, mode, place, area, filler.
SAYS_NOTHING = set("""senior sr sênior junior jr júnior pleno mid entry level lead principal staff associate trainee
i ii iii iv remote remoto remota hybrid híbrido hibrido onsite on site presencial home office full part time contract
pj clt latam apac emea europe global worldwide anywhere brazil brasil engineering engenharia development desenvolvimento
team squad area área de da do e and of the in em""".split())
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
        # The role-word checks know software development titles only, so a search asks for them; any other profession
        # would lose its own titles ("Senior Recruiter") to them.
        self.dev_only = rows.get("dev_only", "").lower() == "yes"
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
        """A title of the target, as an aggregator card's role."""
        if self.include and not self.has_target_term(role):
            return False
        return self._role_words(role)

    def has_check_word(self, title):
        """A title whose description would have to name the target (only when target terms are set)."""
        return bool(self.include) and any_term(self.check, title) and not self.has_target_term(title)

    def check_title(self, title):
        """Kept, to be decided by its description."""
        if not self.has_check_word(title) or any_term(self.other, title) or self._contradicts(title):
            return False
        return not self.dev_only or bool(DEV_BESIDE_CHECK.search(title)) or self._only_check_word(title)

    def _only_check_word(self, title):
        """The short title of the check titles: nothing in it names another job, so the description can say."""
        rest = re.sub(r"\(.*?\)|\[.*?\]", " ", title)
        for term in self.check:
            rest = term_rx(term).sub(" ", rest)
        places = " ".join([*self.aliases, *self.aliases.values()]).lower().split()
        return all(word in SAYS_NOTHING or word in places for word in re.findall(r"[^\W\d_]+", rest.lower()))

    def judge(self, description, at_origin=True):
        """What a marked card's description says: "keep", "drop", "both", "unsure" or "unreadable"."""
        text = (description or "").strip()
        if not text:
            return "unreadable"
        # Line by line: across a whole description a companion of an ambiguous term is almost always somewhere.
        if any(self._names_target(line) for line in text.splitlines()):
            return "both" if any_term(self.exclude, text) or any_term(self.other, text) else "keep"
        alone = any(term_rx(term, 0).search(text) for term in self.ambiguous)
        return "unsure" if alone or len(text) < SNIPPET or not at_origin else "drop"

    def _names_target(self, text):
        for term, companions in self.ambiguous.items():
            if not any_term(companions, text):
                text = term_rx(term, 0).sub(" ", text)
        return self.has_target_term(text)

    def _contradicts(self, role):
        """A non-development word, an ambiguous term without its companion, or an excluded term."""
        if self.dev_only and NOT_DEV.search(role):
            return True
        if any(term_rx(term, 0).search(role) and not any_term(companions, role)
               for term, companions in self.ambiguous.items()):
            return True
        return any_term(self.exclude, role)

    def _role_words(self, role):
        if self._contradicts(role):
            return False
        if self.dev_only:
            # A bare title ("Senior iOS", "iOS (Remote)") is a development role on a job board.
            bare = len(re.findall(r"\w+", re.sub(r"\(.*?\)", "", role))) <= 3
            if not DEV.search(role) and not bare:
                return False
        return True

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


def is_full_text(link):
    """A link whose text is the posting itself, wherever one applies: a hiring system, or a LinkedIn job page."""
    parts = urlsplit(link or "")
    host = parts.netloc.lower()
    linkedin = (host == "linkedin.com" or host.endswith(".linkedin.com")) and parts.path.startswith("/jobs/view/")
    return linkedin or bool(HIRING.search(host))


def fetch_text(link):
    try:
        out = subprocess.run([sys.executable, "-I", FETCH, link], capture_output=True, text=True, timeout=120).stdout
        return json.loads(out).get("text") or ""
    except (subprocess.TimeoutExpired, ValueError):
        return ""


def origin_of(card):
    return (card.get("origin") or {}).get("status")


def at_origin(card):
    """Whether the card's text is the posting's own: only such a text may drop it."""
    link = card.get("link")
    # Reading it from LinkedIn settles the posting without opening it in the user's browser.
    if "linkedin.com/jobs/view/" in str(link) and is_full_text(link):
        return True
    if card.get("apply") == "ok":
        return "text from the aggregator" not in str(card.get("notes") or "")
    if origin_of(card) == "found":
        return card.get("origin_read") == card.get("link")
    if origin_of(card):
        return origin_of(card) == "direct"
    return not card.get("aggregator") or is_full_text(link)


def unresolved(card):
    """A mark still to be settled; a card recorded, or that nobody can apply to for now, keeps it."""
    return card.get("check_description") is True and not card.get("created") \
        and card.get("verdict") in (None, "", "new", "merge") and card.get("apply") in (None, "", "ok") \
        and origin_of(card) not in ("paused", "gone")


def wants_text(card):
    link = card.get("link")
    if not link or card.get("unread_link") == link:
        return False
    # An origin found by script leaves the card with the text of the link it came from.
    stale = origin_of(card) == "found" and card.get("apply") != "ok" and card.get("origin_read") != link
    return stale or not (card.get("description") or "").strip()


def log_dropped(run, rows):
    """A trace of each title dropped, (link, source, title, why): a shared careers page is in no other list."""
    if not rows:
        return
    os.makedirs(os.path.join(run, "scripts"), exist_ok=True)
    with open(os.path.join(run, "scripts", "check-dropped-titles.tsv"), "a", encoding="utf-8") as f:
        f.writelines("\t".join(re.sub(r"\s+", " ", str(v or "")) for v in row) + "\n" for row in rows)


def load_card(file):
    """The card on disk now; None when it is gone or isn't one."""
    try:
        with open(file, encoding="utf-8") as f:
            card = json.load(f)
        card.get("link")
        return card
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError) as error:
        print(f"NOT CHECKED, not a card: {os.path.basename(file)} ({error})")
        return None


def settle(run, file, target, final, link=None, text=""):
    """Judges one card with the text just fetched from `link`. The file is read again first: fetching takes
    minutes, and only the check's own fields may change. Returns the judgement, or None when there is none."""
    card = load_card(file)
    if card is None or not unresolved(card):
        return None
    if wants_text(card):
        if card["link"] != link:
            return None
        if text:
            card["description"] = text
            if origin_of(card) == "found":
                card["origin_read"] = link
        else:
            card["unread_link"] = link
    found = target.judge(card.get("description"), at_origin(card))
    if found == "drop":
        card.update(check_description=False, verdict="skip", reason="not-target")
    elif found == "keep":
        card["check_description"] = False
    elif final:
        card.update(check_description=False, to_decide=DOUBTS[found])
    with open(file + ".tmp", "w", encoding="utf-8") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)
    os.replace(file + ".tmp", file)
    print(f"{found}: {card.get('title')}")
    if found == "drop":
        log_dropped(run, [(card.get("link"), card.get("source"), card.get("title"), "no target term")])
        # Out of cards/ at once, so no later step can give it another verdict.
        if os.path.basename(os.path.dirname(os.path.abspath(file))) == "cards":
            rejected.record(rejected.card_entries(card, "not-target"), rejected.run_date(run))
            os.makedirs(os.path.join(run, "cards-rejected"), exist_ok=True)
            os.replace(file, os.path.join(run, "cards-rejected", os.path.basename(file)))
    return found


def check(path, target, final):
    is_run = os.path.isdir(path)
    run = path if is_run else os.path.dirname(os.path.dirname(os.path.abspath(path)))
    ready, unfetched = [], {}
    for file in sorted(glob.glob(os.path.join(path, "cards", "*.json"))) if is_run else [path]:
        card = load_card(file)
        if card is not None and unresolved(card):
            if wants_text(card):
                unfetched.setdefault(card["link"], []).append(file)
            else:
                ready.append(file)
    counts = dict.fromkeys(("keep", "drop", "both", "unsure", "unreadable"), 0)

    def count(found):
        if found:
            counts[found] += 1

    for file in ready:
        count(settle(run, file, target, final))
    with concurrent.futures.ThreadPoolExecutor(FETCH_WORKERS) as pool:
        fetches = {pool.submit(fetch_text, link): link for link in unfetched}
        # Each card is written as its text arrives: a run cut short keeps what was read.
        for fetch in concurrent.futures.as_completed(fetches):
            link, text = fetches[fetch], fetch.result()
            for file in unfetched[link]:
                count(settle(run, file, target, final, link, text))
    print(f"checked by description: {counts['keep']} kept, {counts['drop']} dropped (no target term), "
          f"{counts['both']} with another term too, {counts['unsure']} unsure, {counts['unreadable']} unreadable")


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
