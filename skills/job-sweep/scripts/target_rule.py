"""What a posting must be for the Notion scripts to keep it, read from the profile's `rules.md` → Targeting
table, one row per setting (a row whose value is empty or starts with "e.g." is not set):

| Target terms        | `ios`, `swift`, `swiftui`   words that make a title the target; empty → no stack filter |
| Other-stack terms   | `android`, `kotlin`         words of other stacks: a title with one and no target term is dropped |
| Excluded terms      | `flutter`, `react native`   a title with one of these is dropped even with a target term |
| Excluded title words | `manager`, `sales`         the same, for words that say nothing in a description: only the title is read |
| Check-the-description terms | `mobile`     optional: a title with one and no target, other-stack or excluded term is
|                     |                             marked `check_description`, and the description decides |
| Ambiguous terms     | `SWIFT: ios, mobile, app`   an upper-case term that only counts with one of these words |
| Summary language    | `English`                   language of the cards' overview and restriction lines |
| Freshness           | `60 days`                   oldest posting worth recording (also read from `sources.md`; 60 when unset) |
| Country aliases     | `USA, US -> United States; UK -> United Kingdom`   spellings folded into one Country option |

Every word is the profile's own: nothing here knows a profession. A term matches as a whole word, case-insensitive; a space or hyphen inside it matches either.
A term of 4 or more letters that ends in one also matches its plural with "s" (`nurse` finds "Nurses").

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

A new search has to look back, and forget what the old one dropped:

  target_rule.py since <run dir> <date of the last run> [linkedin]   the window of a run that starts now
  target_rule.py swept <run dir> [linkedin]                          that run read every source due

The search is the targeting: the rows above, `rules.md` → Role focus, Specialties (or Stacks) to skip and Seniority
mismatch, the Target rule of `sources.md` and the Target roles of the index; for the window, the search terms
(`sources.md`) too. Work mode, Industries to skip, the countries that require a permit and the prose of `sources.md`
→ Search count as targeting. `since` saves it in `<run dir>/search.json`: a run finishes for that search, and files
no `not-target` posting once the targeting was edited meanwhile. `since` prints the date it got; after a change of the search, and until `swept`
is told a run finished with it, today minus the Freshness (one line on stderr says so). The evening LinkedIn sweep
passes `linkedin`: each sweep looks back once. The state is `search-state.json` in the profile folder;
`rejected.py` reads it too.
"""
import argparse
import concurrent.futures
import contextlib
import datetime
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
from urllib.parse import urlsplit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "notion"))
from career_profile import profile_dir, schema  # noqa: E402
from career_profile_path import profile_index  # noqa: E402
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

DEFAULT_ALIASES = {"USA": "United States", "US": "United States", "U.S.": "United States",
                   "United States of America": "United States", "UK": "United Kingdom",
                   "Great Britain": "United Kingdom"}
LABELS = {"target terms": "include", "other-stack terms": "other", "excluded terms": "exclude",
          "ambiguous terms": "ambiguous", "excluded title words": "exclude_title", "summary language": "language",
          "country aliases": "aliases", "freshness": "freshness", "check-the-description terms": "check",
          "search terms": "search", "terms for large boards": "board_terms",
          # Prose an agent judges by: no script filters with it, but a change of it is a new search.
          "role focus": "focus", "stacks to skip": "skip", "specialties to skip": "skip",
          "seniority mismatch": "seniority", "target rule": "rule", "target roles": "roles",
          "work mode": "mode", "industries to skip": "industries",
          "countries that require a local permit you don't have": "permit"}


def term_rx(term, flags=re.I):
    body = "[- ]?".join(re.escape(p) for p in re.split(r"[ -]", term.strip()))
    # Not under 4 letters: an "s" turns a short term into another word.
    plural = "s?" if term.strip()[-1:].isalpha() and sum(c.isalpha() for c in term) >= 4 else ""
    return re.compile(rf"(?<!\w){body}{plural}(?!\w)", flags)


def any_term(terms, text, flags=re.I):
    return any(term_rx(t, flags).search(text) for t in terms)


def _terms(value):
    # A dash alone ("-", "—") is an empty cell, not a term.
    return [t.strip().strip("`") for t in re.split(r"[,;·]", value or "") if re.search(r"\w", t)]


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
            value = cells[1].replace("`", "").strip() if LABELS[label] == "language" else cells[1]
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
        self.exclude_title = _terms(rows.get("exclude_title"))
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
        return not self._contradicts(role)

    def excluded(self, title):
        return any_term(self.exclude + self.exclude_title, title)

    def has_check_word(self, title):
        """A title whose description would have to name the target (only when target terms are set)."""
        return bool(self.include) and any_term(self.check, title) and not self.has_target_term(title)

    def check_title(self, title):
        """Kept, to be decided by its description."""
        return self.has_check_word(title) and not any_term(self.other, title) and not self._contradicts(title)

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
        """An ambiguous term without its companion, or an excluded term or title word."""
        if any(term_rx(term, 0).search(role) and not any_term(companions, role)
               for term, companions in self.ambiguous.items()):
            return True
        return self.excluded(role)

    def country(self, name):
        return self.aliases.get(name.strip(), name.strip())


WARNED, REMOVED = set(), set()


def load():
    path = os.path.join(profile_dir(), "rules.md")
    rows = read_rows(path)
    if "freshness" not in rows:
        rows.update({k: v for k, v in read_rows(os.path.join(profile_dir(), "sources.md")).items() if k == "freshness"})
    missing = [label.capitalize() for label, key in (("target terms", "include"), ("other-stack terms", "other"),
                                                  ("excluded terms", "exclude")) if key not in rows]
    if "include" not in rows and path not in WARNED:
        WARNED.add(path)
        print(f"warning: {path} has no value for: {', '.join(missing)} (Targeting table). No title "
              "has to match the job you want until Target terms says its words.", file=sys.stderr)
    if path not in REMOVED and has_removed_row(path):
        REMOVED.add(path)
        print(f"warning: {path} has the row Development roles only, which is no longer read. Write the titles you "
              "don't want in Excluded title words.", file=sys.stderr)
    return Target(rows)


def _digest(*groups):
    """The same for any order, case, backticks or spacing of the terms."""
    def clean(term):
        return " ".join(re.split(r"[\s-]+", term.replace("`", "").lower())).strip()
    text = json.dumps([sorted({clean(t) for t in group}) for group in groups])
    return hashlib.sha1(text.encode()).hexdigest()[:8]


def search_text():
    """The prose of `sources.md` → Search: a Notion database's description, mirrored there, says the terms and the
    target rule in sentences. Table rows are read by their labels."""
    try:
        with open(os.path.join(profile_dir(), "sources.md"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return ""
    heading = re.escape(schema("sources").text("search"))
    found = re.search(rf"^## +{heading} *$(.*?)(?=^## |\Z)", text, re.I | re.M | re.S)
    return " ".join(line for line in found.group(1).splitlines() if not line.lstrip().startswith("|")) if found else ""


def fingerprint():
    """Everything that decides what is on target: the scripts' rows and the prose the agents reject by."""
    rows = read_rows(os.path.join(profile_dir(), "rules.md"))
    target = Target(rows)
    prose = [*(rows.get(key) for key in ("focus", "skip", "seniority", "mode", "industries", "permit")), search_text(),
             read_rows(os.path.join(profile_dir(), "sources.md")).get("rule"), read_rows(profile_index()).get("roles")]
    return _digest(target.include, target.other, target.exclude, target.exclude_title, target.check,
                   [f"{term}: {word}" for term, words in target.ambiguous.items() for word in words or [""]],
                   # A dash alone is an empty cell here too.
                   *([text if text and re.search(r"\w", text) else ""] for text in prose))


def window_fingerprint():
    """The targeting and the words the sources are searched with."""
    rows = read_rows(os.path.join(profile_dir(), "sources.md"))
    return _digest([fingerprint()], _terms(rows.get("search")), _terms(rows.get("board_terms")))


def save_json(path, data):
    try:
        with open(f"{path}.{os.getpid()}.tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(f.name, path)
    except OSError as error:
        print(f"warning: could not write {path} ({error})", file=sys.stderr)


def state_path():
    return os.path.join(profile_dir(), "search-state.json")


def search_state():
    """`rows` and `window`: the fingerprints found the first time, so that an upgrade by itself changes nothing.
    `swept`: the window fingerprint of each sweep's latest finished run."""
    path = state_path()
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
        if isinstance(state["rows"], str) and isinstance(state["window"], str) and isinstance(state["swept"], dict):
            return state
        problem = "a value of the wrong type"
    except FileNotFoundError:
        state = {"rows": fingerprint(), "window": window_fingerprint(), "swept": {}}
        save_json(path, state)
        return state
    except (OSError, ValueError, TypeError, KeyError) as error:
        problem = repr(error)
    print(f"warning: {path} is unusable ({problem}); the search counts as changed", file=sys.stderr)
    # Empty matches no search: the next run looks back, and rows with no mark stop counting.
    state = {"rows": "", "window": "", "swept": {}}
    save_json(path, state)
    return state


def run_search(run):
    """The search `since` saved in the run folder; None without one."""
    try:
        with open(os.path.join(run, "search.json"), encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved["rows"], str) and isinstance(saved["window"], str):
            return saved
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def day(text):
    """The day of a date or timestamp: postings carry a day only, so a time in the window would drop its whole first day."""
    try:
        if text and not re.match(r"\d{4}-\d{2}-\d{2}(?!\d)", text):
            raise ValueError
        return datetime.date.fromisoformat(text[:10]).isoformat() if text else ""
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date (YYYY-MM-DD)") from None


def since(run, last_run, sweep="daily"):
    last_run = day(last_run)
    state = search_state()
    search = run_search(run)
    # A resumed run keeps the search it started with. A finished one in the same folder is over: this is another.
    if not search or search.get("finished"):
        search = {"rows": fingerprint(), "window": window_fingerprint()}
        os.makedirs(run, exist_ok=True)
        save_json(os.path.join(run, "search.json"), search)
    if state["swept"].get(sweep, state["window"]) == search["window"]:
        return last_run
    # Forget the finished search: going back to it before this one finishes has to look back too.
    state["swept"][sweep] = ""
    save_json(state_path(), state)
    days_back = load().max_age
    back = (datetime.date.today() - datetime.timedelta(days=days_back)).isoformat()
    start = last_run if last_run < back else back
    print(f"the search changed since the last finished sweep: every source is due, read since {start} "
          f"(Freshness: {days_back} days)", file=sys.stderr)
    return start


def swept(run, sweep="daily"):
    search = run_search(run)
    if not search:
        print(f"warning: no search.json in {run}; the sweep is not marked as finished", file=sys.stderr)
        return
    state = search_state()
    state["swept"][sweep] = search["window"]
    save_json(state_path(), state)
    save_json(os.path.join(run, "search.json"), {**search, "finished": True})


def has_removed_row(path):
    """The row that turned on a built-in list of titles, in a profile written for an earlier version."""
    try:
        with open(path, encoding="utf-8") as f:
            return bool(re.search(r"^\|\s*Development roles only[^|]*\|[\s`]*yes\b", f.read(), re.I | re.M))
    except OSError:
        return False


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
    """The posting's text, "" when there is none, None when the site refused."""
    try:
        out = subprocess.run([sys.executable, "-I", FETCH, link], capture_output=True, text=True, timeout=120).stdout
        data = json.loads(out)
        return None if data.get("error") == "refused" else data.get("text") or ""
    except (subprocess.TimeoutExpired, ValueError):
        return ""


def is_linkedin(link):
    host = urlsplit(link or "").netloc.lower()
    return host == "lnkd.in" or host == "linkedin.com" or host.endswith(".linkedin.com")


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
    return card.get("check_description") is True and not card.get("created") and not rejected.unread(card) \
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
            rejected.record(rejected.card_entries(card, "not-target"), rejected.run_date(run), run)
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
    # LinkedIn one at a time, and not at all once it refused a step of this run.
    for link in [link for link in unfetched if is_linkedin(link)]:
        files, text = unfetched.pop(link), ""
        if not rejected.linkedin_refused(run):
            text = fetch_text(link)
            if text is None:
                rejected.note_linkedin_refusal(run)
        for file in files:
            count(settle(run, file, target, final, link, text or ""))
    with concurrent.futures.ThreadPoolExecutor(FETCH_WORKERS) as pool:
        fetches = {pool.submit(fetch_text, link): link for link in unfetched}
        # Each card is written as its text arrives: a run cut short keeps what was read.
        for fetch in concurrent.futures.as_completed(fetches):
            link, text = fetches[fetch], fetch.result() or ""
            for file in unfetched[link]:
                count(settle(run, file, target, final, link, text))
    print(f"checked by description: {counts['keep']} kept, {counts['drop']} dropped (no target term), "
          f"{counts['both']} with another term too, {counts['unsure']} unsure, {counts['unreadable']} unreadable")


def main(argv):
    if argv[:1] == ["since"] and len(argv) in (3, 4) and argv[2]:
        with contextlib.suppress(argparse.ArgumentTypeError):
            print(since(*argv[1:]))
            return 0
    if argv[:1] == ["swept"] and len(argv) in (2, 3):
        swept(*argv[1:])
        return 0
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
