#!/usr/bin/env python3
"""What each automation needs from the career profile, and whether it is there.

  requirements.py                     every automation, ready or missing
  requirements.py job-sweep [...]     only these
  --json                              the same data as JSON

Exit 0: all ready. 1: something required is missing. 2: bad usage, or no profile to read.

Missing is what is certainly not there. A thing kept elsewhere (Notion, a command of your own) counts as present.
A required thing that can't be judged (a row in your own words, a link instead of a file) is listed as "could not
check": it doesn't block, and whoever runs the automation looks for it. Python 3.9+, standard library only.
"""
import argparse
import glob
import json
import os
import re
import sys
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "profile-template")
sys.path.insert(0, os.path.join(ROOT, "lib"))
from after_sweep import read_settings  # noqa: E402
from career_profile_path import profile_index  # noqa: E402

APPLY = ("name", "email", "phone", "cv_file")
ANSWERS = ("salary", "authorization", "availability", "employment", "voluntary", "cover_letter")

# automation: (what it does, required items, optional items)
AUTOMATIONS = {
    "job-sweep": ("Searches your job sources for new roles.",
                  ("sweep_target", "search_terms", "sources_page", "source_on"),
                  ("target_terms", "freshness", "location_terms")),
    "job-intake": ("Reads one job posting you share and decides what to do with it.", ("target",), ()),
    "ats-apply": ("Fills and sends an application form.", APPLY, ANSWERS),
    "job-apply": ("Applies to the roles waiting in your queue.", APPLY + ("queue",), ANSWERS),
    "tailored-cv": ("Adjusts your CV to one posting.", ("cv_texts", "cv_match"), ("experience", "vocabulary")),
    "cv-build": ("Builds your CV as a PDF.", ("cv_texts",), ()),
    "application-email": ("Sends an application by email.", ("email_text", "cv_file"),
                          ("send_command", "salary", "authorization", "availability")),
    "linkedin-invite": ("Sends LinkedIn invitations.", ("invite_text", "invite_who"),
                        ("invite_budget", "linkedin_plan")),
    "linkedin-dm": ("Sends LinkedIn messages to your connections.", ("dm_text",), ()),
    "source-discovery": ("Finds new job sources through the recruiters you know.",
                         ("read_profiles", "discovery_log", "target"), ("source_queue",)),
    "source-check": ("Tests a job site and adds it to your sources.", ("sources_page",), ("scripted_sources",)),
    "inbox-triage": ("Sorts the emails about your applications.", (), ("mail_tool", "mail_account")),
    "process-log": ("Keeps a record of each selection process.", ("processes",), ()),
    "opportunity-log": ("Saves a job posting to your pipeline.", (), ()),
    "interview-prep": ("Prepares you for a test or an interview.", (), ("experience", "stories")),
    "reply-drafter": ("Writes a reply to a recruiter for you to approve.", (), ("name", "salary", "availability")),
    "platform-profile": ("Fills your profile on a job platform.", ("name", "email", "experience"),
                         ("phone", "cv_file", "salary", "authorization", "availability")),
    "blind-review": ("Gives a recruiter's cold opinion of your profile, CV or messages.", (),
                     ("target", "linkedin_url", "cv_file", "reviews_folder")),
    "after-sweep": ("Starts the next jobs when a search ends.",
                    ("chain_command", "chain_apply", "chain_repair", "chain_sources"), ("chain_on",)),
}

INDEX_ROW = 'README.md, row "%s"'
# item: (what, where to write it, why)
ITEMS = {
    "target": ("The roles you are looking for", 'README.md, row "Target roles", or rules.md, row "Role focus"',
               "It decides which postings are worth your time."),
    "sweep_target": ("The roles you are looking for", 'README.md, row "Target roles", or rules.md, row "Role focus", '
                     'or sources.md, row "Target rule"', "It decides which postings the search keeps."),
    "search_terms": ("Your search terms", 'sources.md, table Search, row "Search terms"',
                     "They are what is typed into each job site."),
    "sources_page": ("A sources page", "sources.md (copy it from the plugin's profile-template)",
                     "It lists where to look."),
    "source_on": ("At least one source turned on", "sources.md, column Active, or ask to add a job site",
                  "With every source off there is nowhere to look."),
    "target_terms": ("Words that mark a title as yours", 'rules.md, table Script setting, row "Target terms"',
                     "Without them no title is filtered out."),
    "freshness": ("How old a posting may be", 'sources.md, row "Freshness"', "It limits old postings."),
    "location_terms": ("Your location terms", 'sources.md, row "Location terms"', "They narrow searches by place."),
    "name": ("Your full name", 'facts.md, table Identity, row "Full name"', "Forms and messages need it."),
    "email": ("Your email for applications", 'facts.md, table Identity, row "Email for applications"',
              "Employers answer there."),
    "phone": ("Your phone number", 'facts.md, table Identity, row "Phone for applications"', "Most forms require it."),
    "cv_file": ("Your CV file", INDEX_ROW % "CV files" + " (the path of a PDF that exists)",
                'Applications attach it. To make one, ask "build my CV".'),
    "cv_texts": ("The texts of your CV", "cv/texts.md, named in " + INDEX_ROW % "CV texts",
                 "The CV is built from them."),
    "experience": ("Your work experience", "facts.md, section Experience", "Only these facts are written about you."),
    "salary": ("Your salary answer", "answers.md, section Compensation", "Forms often ask for it."),
    "authorization": ("Your work authorization", "answers.md, section Authorization and mobility",
                      "Forms often ask for it."),
    "availability": ("Your availability and notice", "answers.md, section Availability", "Forms often ask for it."),
    "employment": ("Your answers on employment and restrictions", "answers.md, section Background",
                   'They are never guessed. "Prefer not to answer" is a valid answer.'),
    "voluntary": ("Your answers to voluntary questions", "answers.md, section Voluntary disclosures",
                  'Gender, ethnicity, veteran status and disability are yours to say. "Prefer not to answer" is a '
                  "valid answer."),
    "cover_letter": ("A cover letter", "templates/cover-letter file, or " + INDEX_ROW % "Cover letter files",
                     "Some forms have a field for it."),
    "cv_match": ("A CV match command", INDEX_ROW % "CV match command",
                 "A tailored CV is checked against the posting with it."),
    "vocabulary": ("The terms of your field", "cv-vocabulary.json, \"terms\"", "The CV match reads them."),
    "email_text": ("Your application email text", "templates/email file, listed in templates/README.md",
                   "The email is written from it, never from scratch."),
    "invite_text": ("Your invitation note", "templates/invite file, listed in templates/README.md",
                    "Invitations send this text."),
    "dm_text": ("Your direct message text", "templates/dm file, listed in templates/README.md",
                "Messages send this text."),
    "send_command": ("A command that sends email with an attachment",
                     INDEX_ROW % "How to send an application email",
                     "Without it you get the ready message and send it yourself."),
    "invite_who": ("Who gets an invitation", 'rules.md, table Outreach, row "Who gets an invitation note"',
                   "Nobody is invited without your rule."),
    "invite_budget": ("Your weekly invitation limit", INDEX_ROW % "LinkedIn weekly invitation budget",
                      "It keeps your account safe."),
    "linkedin_plan": ("Your LinkedIn plan", 'rules.md, table Outreach, row "LinkedIn plan"', "It sets the note length."),
    "read_profiles": ("Permission to read LinkedIn profiles (yes)",
                      'rules.md, table Discovery, row "Read LinkedIn profiles to discover sources"',
                      "Reading profiles can get an account restricted, so it is off until you write yes."),
    "discovery_log": ("A folder for the discovery log", INDEX_ROW % "Discovery log",
                      "It remembers what was already read."),
    "source_queue": ("A source queue folder", INDEX_ROW % "Source queue", "Slow checks can wait for a later run."),
    "scripted_sources": ("Source scripts", INDEX_ROW % "Scripted sources", "Scripts read sources with no model cost."),
    "queue": ("An application queue", INDEX_ROW % "Application queue" + ' (or "Application queue command")',
              "Roles wait there until they are applied to."),
    "mail_tool": ("A tool that reads your email", INDEX_ROW % "Email reading tool",
                  "Without it you paste the emails into the chat."),
    "mail_account": ("The email account used for applications", INDEX_ROW % "Email account used for applications",
                     "It says which mailbox to read."),
    "processes": ("A processes folder", INDEX_ROW % "Processes folder", "Each process is one file there."),
    "stories": ("Your interview stories", "facts.md, section Stories", "Answers with numbers come from them."),
    "linkedin_url": ("Your LinkedIn profile URL", INDEX_ROW % "LinkedIn profile URL", "It is what gets reviewed."),
    "reviews_folder": ("A folder for the reviews", INDEX_ROW % "Blind reviews folder", "Reports are saved there."),
    "chain_on": ("At least one next step turned on", "README.md, section What runs after a sweep",
                 "With all of them off nothing runs after a search."),
    "chain_command": ("The command that starts a job", INDEX_ROW % "Job start command",
                      "Without it the chain only says what it would start."),
    "chain_apply": ("An application queue", INDEX_ROW % "Application queue", "Applying after a search is on."),
    "chain_repair": ("A repair queue folder", INDEX_ROW % "Repair queue", "Script repair after a search is on."),
    "chain_sources": ("A source queue folder", INDEX_ROW % "Source queue", "Checking new sources is on."),
}

UNSET = ("e.g.", "empty →", "optional. empty")
# Prose that released templates had and the current one words otherwise: not the person's own text.
SHIPPED_BEFORE = {
    "A row left empty, or starting with `e.g.`, is not set; with no `Target terms` the scripts filter no stack.",
    "Terms are comma-separated whole words, case-insensitive.",
}
# Answers that released answers.md templates shipped filled in, as (question, cell). Still word for word, the person
# never gave them; a date or any other wording makes the cell theirs.
PREFILLED = {
    ("USD per year, roles abroad that publish a range", "`within the posted range, open to discussion`"),
    ("Current salary", "`prefer not to say`"),
    ("Authorized to work in your country", "yes"),
    ("Will require sponsorship", "`yes (H-1B)` / …"),
    ("Open to relocation", "`conditional` — the `relocation` text in `templates/`"),
    ("Based in <posting city>?", "no"),
    ("Currently employed", "`yes, at <employer>` — dated:"),
    ("Contract types you accept", "`full-time, contractor`"),
    ("Non-compete / non-solicit restrictions", "no"),
    ("Other employment or conflict of interest", "no"),
    ("Related to an employee of the company", "no"),
    ("Referral", "no, unless the pipeline names one"),
    ("Ethnicity", "`decline to state`"),
    ("Veteran status", "`not a veteran`"),
    ("Disability", "`do not wish to answer`"),
}
# item: the section of answers.md it reads
SECTIONS = {"salary": "compensation", "authorization": "authorization", "availability": "availability",
            "employment": "background", "voluntary": "voluntary"}
HTML_TAG = re.compile(r"</?(?:p|br|a|b|i|u|em|strong|span|div|ul|ol|li|table|tr|td|h[1-6])(?=[\s/>])[^<>]*>", re.I)


def read(path):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return re.sub(r"<!--.*?-->", "", f.read(), flags=re.S)
    except OSError:
        return None


def state(cell):
    """"absent" (no such row), "unset" (empty or still the template's), "none" or "set"."""
    if cell is None:
        return "absent"
    bare = cell.strip().strip("*`_ ")
    low = bare.lower()
    if not re.search(r"[^\W_]", bare) or low.startswith(UNSET):
        return "unset"
    if re.match(r"none\b", low):
        return "none"
    if "you@example.com" in low or "/in/<slug>" in low or bare == "City, Country" or re.fullmatch(r"<[^<>]*>", bare):
        return "unset"
    return "set"


def row(rows, label):
    """The value of a row, also when a hand-written label goes on ("CV texts and build")."""
    if label in rows:
        return rows[label]
    return next((v for k, v in rows.items() if k.startswith((label + " ", label + ","))), None)


def first_value(cell):
    found = re.search(r"`([^`]+)`", cell or "")
    return (found.group(1) if found else cell or "").strip()


def any_of(*cells):
    """True when one row is set; False when every row is there and none is; None when one isn't found (the person
    may have renamed it)."""
    states = [state(c) for c in cells]
    if "set" in states:
        return True
    return None if "absent" in states else False


def placeholders():
    """The `<...>` blanks of the message texts the plugin ships."""
    found = set()
    for path in glob.glob(os.path.join(glob.escape(TEMPLATE), "templates", "*")):
        if not path.endswith("README.md"):
            found.update(re.findall(r"<[^<>\n]+>", read(path) or ""))
    return {p for p in found if not HTML_TAG.fullmatch(p)}


def section(text, title):
    """The lines under the `## ` headings that contain `title`; None without one."""
    lines, inside = [], None
    for line in (text or "").splitlines():
        if line.startswith("## "):
            inside = title in line.lower()
            if inside:
                lines.append("")
        elif inside:
            lines.append(line)
    return lines or None


def tables(text):
    """(heading, header cells, rows) of each markdown table."""
    found, heading, table = [], "", None
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("#"):
            heading = line.lstrip("# ").lower()
        if not line.startswith("|"):
            table = None
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip("|"))]
        if table is None:
            table = (heading, [c.lower() for c in cells], [])
            found.append(table)
        elif not all(re.fullmatch(r":?-+:?", c) for c in cells):
            table[2].append(cells)
    return found


def filled_cv(text):
    """A CV texts file with anything beyond headings and empty `- **Label:**` fields."""
    return any(line.strip() and not line.startswith("#") and not re.fullmatch(r"-\s*\*\*[^*]*\*\*\s*", line.strip())
               for line in (text or "").splitlines())


class Profile:
    def __init__(self, index):
        self.index = index
        self.folder = os.path.dirname(os.path.abspath(index))
        self.settings = read_settings(read(index) or "")
        self.rules = read_settings(self.page("rules.md") or "")
        try:
            notion = json.loads(read(os.path.join(self.folder, "notion.json")) or "{}")
            self.notion = {key: {k for k, v in (notion.get(key) or {}).items()
                                 if isinstance(v, str) and state(v) == "set"} for key in ("pages", "data_sources")}
        except (ValueError, AttributeError):
            self.notion = {"pages": set(), "data_sources": set()}

    def path(self, name):
        return os.path.join(self.folder, os.path.expanduser(name))

    def page(self, name):
        return read(self.path(name))

    def own_text(self, name, title):
        """Lines the person wrote in a section, outside its tables: what a check by row can't judge."""
        shipped = set(section(read(os.path.join(TEMPLATE, name)), title) or ()) | SHIPPED_BEFORE
        return any(line.strip() and not line.startswith(("|", "#")) and line not in shipped
                   for line in section(self.page(name), title) or ())

    def setting(self, label):
        return row(self.settings, label)

    def worded(self, *words):
        """A filled row whose label has all these words: maybe the person's own name for a row."""
        return any(all(w in label for w in words) and state(v) == "set"
                   for label, v in self.settings.items() if not label.startswith("["))  # the Pages table's links

    def switch(self, label):
        return bool(re.match(r"\W*(on|yes)\b", (self.setting(label) or "").lower()))

    # Where the sources are.
    def sources_file(self):
        """The local sources page, or None when the index keeps them somewhere else."""
        cell = self.setting("sources page")
        if state(cell) != "set":
            return "sources.md"
        value = first_value(cell)
        return value if value.endswith(".md") else None

    def sources_elsewhere(self):
        return (self.sources_file() is None or "sources" in self.notion["data_sources"]
                or any_of(self.setting("sources pull"), self.setting("sources command")) is True)

    def sources(self):
        return self.page(self.sources_file() or "sources.md")

    # Items: True there, False missing, None can't tell.
    def target(self, *more):
        if state(row(self.rules, "what to record")) == "set":
            return True
        found = any_of(self.setting("target roles"), row(self.rules, "role focus"), *more)
        if found is False and ("rules" in self.notion["pages"] or self.own_text("rules.md", "targeting")):
            return None
        return found

    def sweep_target(self):
        found = self.target(row(read_settings(self.sources() or ""), "target rule"))
        return None if found is False and self.sources_elsewhere() else found

    def search_terms(self):
        found = any_of(row(read_settings(self.sources() or ""), "search terms"))
        if found is not True and self.sources_elsewhere():
            # A sources command says nothing about where the terms are: untouched local ones leave it open.
            return None if found is False and any_of(self.setting("sources command")) is True else True
        return None if found is False and self.own_text(self.sources_file() or "sources.md", "search") else found

    def sources_page(self):
        return self.sources_elsewhere() or self.sources() is not None

    def source_on(self):
        if self.sources_elsewhere():
            return True
        found = tables(self.sources())
        turned_off = {r[0].lower() for heading, _, rows in found if "turned off" in heading for r in rows if r[0]}
        lists = [(head, rows) for heading, head, rows in found
                 if head[0] in ("source", "company") and "turned off" not in heading]
        for head, rows in lists:
            active = next((i for i, c in enumerate(head) if c in ("active", "activation")), None)
            for r in rows:
                if not r[0] or r[0].lower() in turned_off:
                    continue
                if active is None or active >= len(r) or r[active].strip("` ").lower() not in ("off", "no"):
                    return True
        return False if lists else None

    def rule(self, label):
        found = any_of(row(self.rules, label))
        return None if found is False and "rules" in self.notion["pages"] else found

    def target_terms(self):
        return self.rule("target terms")

    def invite_who(self):
        return self.rule("who gets an invitation note")

    def linkedin_plan(self):
        return self.rule("linkedin plan")

    def read_profiles(self):
        cell = row(self.rules, "read linkedin profiles to discover sources")
        untouched = state(cell) in ("absent", "unset") or "(default)" in cell
        if untouched and "rules" in self.notion["pages"]:
            return None
        if state(cell) in ("set", "none"):
            return not re.match(r"\W*(no|none|não|off)\b", cell.lower())
        return any_of(cell)

    def freshness(self):
        if state(row(self.rules, "freshness")) == "set":
            return True
        return any_of(row(read_settings(self.sources() or ""), "freshness"))

    def location_terms(self):
        return any_of(row(read_settings(self.sources() or ""), "location terms"))

    def fact(self, label, short, other=None):
        """A row of facts.md, under the template's label or the bare word."""
        text = self.page("facts.md")
        # Only the Identity table when there is one: other tables have a "Name" column of their own.
        rows = read_settings("\n".join(section(text, "identity") or ()) or text or "")
        cells = [row(rows, label), rows.get(short)]
        if "none" in [state(c) for c in cells] or "set" in [state(c) for c in cells + [other]]:
            return True
        value = cells[0] if cells[0] is not None else cells[1]
        return False if text is None else any_of(value)

    def name(self):
        return self.fact("full name", "name")

    def email(self):
        return self.fact("email for applications", "email", self.setting("email account used for applications"))

    def phone(self):
        return self.fact("phone for applications", "phone")

    def experience(self):
        text = self.page("facts.md")
        lines = section(text, "experience")
        if lines is None:
            return False if text is None else None
        rows = [r for _, _, table in tables("\n".join(lines)) for r in table]
        if any(any(r[1:3]) for r in rows) or self.own_text("facts.md", "experience"):
            return True
        return False if rows else None

    def stories(self):
        rows = [r for _, _, table in tables("\n".join(section(self.page("facts.md"), "stories") or ())) for r in table]
        return any(any(r) for r in rows) if rows else None

    def cv_on_disk(self):
        """The paths of the "CV files" row: True when one exists, False when they are plain and none does."""
        cell = self.setting("cv files")
        if state(cell) != "set":
            return None if cell is None else False
        parts = re.findall(r"`([^`]+)`", cell)
        whole = cell.replace("`", "")
        absent = unsure = False
        for part in parts + [whole] + re.split(r"[·;,]", whole):
            part = part.strip(" *")
            if re.search(r"https?://|[{}<>*]", part):
                unsure = True
                continue
            if "file://" in part:
                part = unquote(re.sub(r"file://(localhost)?(/(?=[A-Za-z]:))?", "", part))
            # Any label may come before the path: try the text after each separator too.
            for text in [part] + [part[m.end():] for m in re.finditer(r"[:=]\s*|\s[-–—>→]+\s", part)]:
                found = re.match(r"\s*(.+\.(?:pdf|docx?))(?!\w)", text, re.I)
                if not found:
                    continue
                path = self.path(os.path.expandvars(found.group(1)))
                try:
                    os.stat(path)
                    return True
                except PermissionError:  # there, but this process may not look (macOS privacy folders)
                    return True
                except (FileNotFoundError, NotADirectoryError):
                    if "$" in path or "%" in path:
                        unsure = True
                    else:
                        absent = True
                except (OSError, ValueError):
                    unsure = True
        return False if absent and not unsure else None

    def cv_file(self):
        found = self.cv_on_disk()
        if found is True or self.cv_texts() is not True or self.cv_match() is not True:
            return found
        # With tailoring on, the CV that is attached is built for each posting (ats-apply 2b).
        cell = row(self.rules, "tailored cv")
        if state(cell) == "set" and not re.match(r"\W*(no|não|off)\b", cell.lower()):
            return True
        return None if "rules" in self.notion["pages"] else found

    def cv_texts(self):
        if state(self.setting("tailored cv build")) == "set":
            return True
        cell = self.setting("cv texts")
        if state(cell) == "set":
            value = first_value(cell)
            if "notion" in value.lower() or not value.endswith(".md"):
                return True
            return filled_cv(self.page(value))
        if filled_cv(self.page("cv/texts.md")):
            return True
        return None if cell is None and self.worded("cv", "text") else False

    def answers(self, title):
        """The rows of a section of answers.md."""
        return [r for _, _, t in tables("\n".join(section(self.page("answers.md"), title) or ())) for r in t]

    def answer(self, title):
        """One row of the section filled by the person."""
        if "rules" in self.notion["pages"]:
            return True
        rows = self.answers(title)
        if not rows:
            return None
        shipped = {tuple(r) for _, _, t in tables(read(os.path.join(TEMPLATE, "answers.md"))) for r in t}
        return any(len(r) > 1 and state(r[1]) in ("set", "none") and tuple(r) not in shipped
                   and tuple(r[:2]) not in PREFILLED for r in rows)

    def all_answered(self, title):
        """Every question of the section that is the person's alone to answer."""
        if "rules" in self.notion["pages"]:
            return True
        rows = [r for r in self.answers(title)
                if len(r) > 1 and not r[0].lower().startswith(("previously applied", "referral"))]
        if not rows:
            return None
        return all(state(r[1]) in ("set", "none") and tuple(r[:2]) not in PREFILLED for r in rows)

    def prefilled(self, item):
        """The questions of an item that still hold an answer an older template shipped."""
        if item not in SECTIONS:
            return []
        return [r[0] for r in self.answers(SECTIONS[item]) if tuple(r[:2]) in PREFILLED]

    def salary(self):
        return self.answer("compensation")

    def authorization(self):
        return self.answer("authorization")

    def availability(self):
        return self.answer("availability")

    def employment(self):
        return self.all_answered("background")

    def voluntary(self):
        return self.all_answered("voluntary")

    def written(self, path):
        """A template file of the person's own: not the plugin's example, none of its blanks left."""
        text = read(path)
        if text is None:
            return False
        shipped = read(os.path.join(TEMPLATE, "templates", os.path.basename(path)))
        return (bool(text.strip()) and text.split() != (shipped or "").split()
                and not any(blank in text for blank in placeholders()))

    def text(self, name):
        if "texts" in self.notion["pages"]:
            return True
        found = []
        for _, head, rows in tables(self.page("templates/README.md")):
            if head[0] != "text" or len(head) < 3 or not head[2].startswith("source"):
                continue
            for r in rows:
                if len(r) > 2 and first_value(r[0]) == name:
                    source = first_value(r[2])
                    local = re.fullmatch(r"[\w./~-]+\.(md|html|txt)", source)
                    path = self.path(os.path.join("templates", source))
                    if local and not os.path.exists(path):
                        path = self.path(source)
                    found.append(self.written(path) if local else bool(source))
        if not found:
            found = [self.written(p) for p in glob.glob(os.path.join(glob.escape(self.folder), "templates",
                                                                     name + ".*"))]
        return any(found) if found else None

    def email_text(self):
        return self.text("email")

    def invite_text(self):
        return self.text("invite")

    def dm_text(self):
        return self.text("dm")

    def cover_letter(self):
        return True if state(self.setting("cover letter files")) == "set" else self.text("cover-letter")

    def vocabulary(self):
        cell = self.setting("cv vocabulary")
        value = first_value(cell) if state(cell) == "set" else "cv-vocabulary.json"
        try:
            return bool(json.loads(read(self.path(value)) or "").get("terms"))
        except (ValueError, AttributeError):
            return None

    def cv_match(self):
        return any_of(self.setting("cv match command"))

    def send_command(self):
        return any_of(self.setting("how to send an application email"))

    def invite_budget(self):
        return any_of(self.setting("linkedin weekly invitation budget"))

    def discovery_log(self):
        cell = self.setting("discovery log")
        if cell is None:
            return None if self.worded("discovery") else False
        return any_of(cell)

    def source_queue(self):
        return any_of(self.setting("source queue"))

    def scripted_sources(self):
        return any_of(self.setting("scripted sources"))

    def queue(self):
        folder = self.settings.get("application queue", next(
            (v for k, v in self.settings.items()
             if k.startswith("application queue ") and not k.startswith("application queue command")), None))
        command = row(self.settings, "application queue command")
        if folder is None and command is None:
            return None if self.worded("appl", "queue") else False
        return any_of(folder, command)

    def mail_tool(self):
        return any_of(self.setting("email reading tool"))

    def mail_account(self):
        return any_of(self.setting("email account used for applications"))

    def processes(self):
        if "notion" in first_value(self.setting("pipeline format")).lower():
            return True
        cell = self.setting("processes folder")
        # `none` is an answer: a process is then only a status in pipeline.md.
        return True if state(cell) == "none" else any_of(cell)

    def linkedin_url(self):
        return any_of(self.setting("linkedin profile url"))

    def reviews_folder(self):
        return any_of(self.setting("blind reviews folder"))

    # The chain reads these exact rows (lib/after_sweep.py): a row that isn't there is off.
    def chain_on(self):
        return any(self.switch(label) for label in ("repair the source scripts after a sweep",
                                                    "apply to the roles that fit after a sweep",
                                                    "check new sources after a sweep"))

    def chain_command(self):
        return not self.chain_on() or state(self.setting("job start command")) == "set"

    def chain_apply(self):
        return not self.switch("apply to the roles that fit after a sweep") or self.queue() is True

    def chain_repair(self):
        return (not self.switch("repair the source scripts after a sweep")
                or state(self.setting("repair queue")) == "set")

    def chain_sources(self):
        return (not self.switch("check new sources after a sweep")
                or state(self.setting("source queue")) == "set")


def entry(item):
    what, where, why = ITEMS[item]
    return {"what": what, "where": where, "why": why}


def optional_entry(profile, item):
    """The entry of an optional item worth telling about, or None."""
    old = profile.prefilled(item)
    if getattr(profile, item)() is not False and not old:
        return None
    return dict(entry(item), **({"prefilled": old} if old else {}))


def check(profile, name):
    does, required, optional = AUTOMATIONS[name]
    found = {item: getattr(profile, item)() for item in required}
    missing = [entry(item) for item in required if found[item] is False]
    return {"name": name, "does": does, "ready": not missing, "missing": missing,
            "unchecked": [entry(item) for item in required if found[item] is None],
            "optional": list(filter(None, (optional_entry(profile, item) for item in optional)))}


def show(folder, results):
    lines = [f"Profile: {folder}"]
    for result in results:
        lines += ["", f"{result['name']}: {'ready' if result['ready'] else 'MISSING'} - {result['does']}"]
        for key, label in (("missing", "missing"), ("unchecked", "could not check"), ("optional", "optional")):
            for item in result[key]:
                lines += [f"  {label}: {item['what']}", f"    write it in: {item['where']}", f"    why: {item['why']}"]
                if item.get("prefilled"):
                    lines.append(f"    old pre-filled answers to confirm: {'; '.join(item['prefilled'])}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("automation", nargs="*", help="one or more of: " + ", ".join(AUTOMATIONS))
    ap.add_argument("--json", action="store_true", help="print the data as JSON")
    a = ap.parse_args(argv)
    unknown = [n for n in a.automation if n not in AUTOMATIONS]
    if unknown:
        ap.error(f"unknown automation: {', '.join(unknown)}. Known: {', '.join(AUTOMATIONS)}")
    try:
        index = profile_index()
        if not os.path.isfile(index):
            print(f"No career profile: looked for {index}.\nCreate one by copying {TEMPLATE} to "
                  f"{os.path.dirname(index)}, then fill it in. To keep it elsewhere, set CAREER_PROFILE to its folder.",
                  file=sys.stderr)
            return 2
        profile = Profile(index)
        results = [check(profile, name) for name in a.automation or AUTOMATIONS]
        ready = all(r["ready"] for r in results)
        if a.json:
            print(json.dumps({"profile": profile.folder, "ready": ready, "automations": results}, indent=2))
        else:
            print(show(profile.folder, results))
    except Exception as error:  # exit 1 means "something is missing": a failure must not look like that
        print(f"requirements.py failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    return 0 if ready else 1

if __name__ == "__main__":
    sys.exit(main())
