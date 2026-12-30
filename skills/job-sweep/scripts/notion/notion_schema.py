#!/usr/bin/env python3
"""The Notion schema the scripts expect: the one place with property names, property types, option names and
the texts written into pages. The defaults are the names of the plugin's Notion template
(`profile-template/notion.md`). A profile whose databases differ lists only the differences in `notion.json`:

    "names": {
      "opportunities": {
        "properties": {"title": "Vaga", "status": {"name": "Status", "type": "status"}, "pay": null},
        "options":    {"status": {"active": "Ative"}},
        "texts":      {"description": "Descrição da vaga"}
      },
      "sources": {...}
    }

Everything is keyed by a canonical key: a property key (`title`, `link`, ...), an option group (the property
key it belongs to) with its canonical values (`active`, `closed`, ...) and a text key. A property is a name
(a string), a name with a type (`{"name": ..., "type": ...}`), or `null` when the database has no such column.
An option value that is not a canonical key goes through unchanged, so a card that already carries a
database's own option name keeps working.

  python3 notion_schema.py            prints every key with its default (what a names section can override)
"""
import sys

DBS = ("opportunities", "sources", "applications", "reports")
TYPES = ("title", "rich_text", "url", "email", "date", "select", "status", "multi_select", "checkbox", "relation", "number")

# key -> (default name, type)
PROPERTIES = {
    "opportunities": {
        "title": ("Title", "title"), "company": ("Company", "rich_text"), "link": ("Link", "url"),
        "post": ("Post", "url"), "email": ("E-mail", "email"), "posted_on": ("Posted on", "date"),
        "status": ("Status", "select"), "checked_on": ("Checked on", "date"), "contract": ("Contract", "select"),
        "model": ("Model", "select"), "location": ("Location", "rich_text"),
        "country": ("Country", "multi_select"), "currency": ("Currency", "select"), "pay": ("Pay", "rich_text"),
        "seniority": ("Seniority", "select"), "technologies": ("Technologies", "multi_select"),
        "sector": ("Sector", "select"), "application": ("Application", "relation"),
    },
    "sources": {
        "name": ("Source", "title"), "url": ("URL", "url"), "activation": ("Active", "select"),
        "status": ("Status", "select"), "type": ("Type", "select"), "access": ("Access", "select"),
        "category": ("Category", "select"), "region": ("Region", "multi_select"),
        "frequency": ("Frequency", "select"), "last_run": ("Last run", "date"), "how": ("How", "rich_text"),
        "notes": ("Notes", "rich_text"), "script": ("Script", "checkbox"),
        "reason": ("Off reason", "multi_select"),
    },
    # Only what the application queue (job-apply/scripts/apply_queue.py) reads and writes.
    "applications": {
        "title": ("Title", "title"), "status": ("Status", "select"), "channel": ("Channel", "select"),
        "opportunity": ("Opportunity", "relation"),
    },
    # A run's report (lib/report).
    "reports": {
        "title": ("Name", "title"), "job": ("Job", "select"), "status": ("Status", "status"),
        "started": ("Started", "date"), "ended": ("Ended", "date"), "minutes": ("Duration (min)", "number"),
        "phase": ("Current phase", "number"), "phases": ("Phases", "number"), "summary": ("Summary", "rich_text"),
        "tokens": ("Tokens", "number"), "cost": ("Cost (USD)", "number"),
        "opportunities": ("Opportunities", "relation"),
    },
}
# Properties a database may do without: a script only reads them. Checked when the profile names them.
OPTIONAL_PROPERTIES = {("opportunities", "application")}
# Properties a database cannot do without, besides its title.
REQUIRED = {"reports": ("job", "status", "started", "phase")}

# group (a property key) -> {canonical value: default option name}
OPTIONS = {
    "opportunities": {
        "status": {"active": "Active", "closed": "Closed", "expired": "Expired", "not-checked": "Not checked"},
        "model": {"remote": "Remote", "hybrid": "Hybrid", "on-site": "On-site"},
        "seniority": {"junior": "Junior", "mid": "Mid", "senior": "Senior", "staff-lead": "Staff"},
    },
    "sources": {
        "activation": {"on": "On", "off": "Off"},
        "status": {"active": "Active", "needs login": "Needs login", "down": "Down",
                   "record only": "Record only", "off": "Off"},
        "type": {"board": "Board", "aggregator": "Aggregator", "list": "List", "platform": "Platform"},
        "access": {"api": "Public API", "page": "Page", "browser": "Browser", "browser-login": "Browser (login)"},
        "frequency": {"daily": "Daily", "weekly": "Weekly", "biweekly": "Every two weeks"},
        "reason": {"other-field": "Other field", "not-tech": "Not tech", "browser-only": "Browser only", "captcha": "CAPTCHA", "login": "Login",
                   "robots": "Robots forbid", "down": "Down", "no-listing": "No listing", "split": "Split",
                   "duplicate": "Duplicate", "paid": "Paid", "not-jobs": "Not jobs",
                   "to-investigate": "To investigate"},
        # Open groups: the database holds more options than these (ATS names, countries); any value passes through.
        "category": {"own API": "Own API", "browser": "Browser", "script": "Script"},
        "region": {},
    },
    "applications": {
        "status": {"queued": "Queued", "to-decide": "To decide", "blocked": "Blocked", "applied": "Applied",
                   "confirmed": "Confirmed", "closed": "Closed"},
        "channel": {"ats": "ATS", "easy-apply": "Easy Apply", "email": "E-mail", "dm": "DM", "site": "Site"},
    },
    "reports": {
        "status": {"in-progress": "In progress", "done": "Done", "failed": "Failed", "paused": "Paused",
                   "needs-you": "Needs you", "continue": "Continue"},
    },
}
OPEN_GROUPS = {("sources", "category"), ("sources", "region")}
# Options a database may do without: a person writes them, or a script only for a title that says so (staff, lead).
OPTIONAL_OPTIONS = {("opportunities", "seniority", "staff-lead"), ("opportunities", "status", "expired"),
                    ("opportunities", "status", "not-checked"),
                    # A database made before "Other field" has only "Not tech", and a new one the other way round.
                    ("sources", "reason", "other-field"), ("sources", "reason", "not-tech"),
                    # Only for going on with a run from its report (lib/report `continue`, which says when it is missing).
                    ("reports", "status", "continue")}
# These three types hold one option name or several, so a property of any of them is read, and written, as it is
# in Notion unless the profile sets a type for it explicitly.
FLEX = ("select", "status", "multi_select")

# Other spellings the source skills send for a canonical value.
INPUT_ALIASES = {
    ("sources", "access"): {"public API / feed": "api", "plain page": "page", "logged-in browser": "browser-login"},
    ("sources", "type"): {"company board": "board"},
}

# Text templates: `{name}` placeholders are filled by the script that writes the text.
TEXTS = {
    "opportunities": {
        "overview": "Overview", "restriction": "Restriction", "must_haves": "Must-haves", "contact": "Contact",
        "contact_role": "contact", "description": "Job description", "links": "Links by country",
        "links_note": "The same posting published once per country or city (identical text). One page; "
                      "each row is that country's link.",
        "links_place": "Country / place", "links_link": "Link", "republished": "Republished from: ",
        "not_recorded": "not recorded",
    },
    "sources": {
        "title": "Job sources", "search": "Search", "details": "Details per source", "no_status": "No status",
        "script": "Script", "script_yes": "yes", "ats_search_prefix": "ATS search",
        "mirror_note": "**Generated from Notion by `sources.py pull` on {date}. Do not edit here:** edit the "
                       "sources database (one page per source) and pull again. Only sources with {activation} = "
                       "{on} are swept, every run ({frequency} does not gate them). After a sweep, "
                       "`sources.py push <file>` writes {last_run} / {status} / {notes} back.",
    },
    "applications": {"link_prefix": "Link: "},
    "reports": {},  # every text of a report is reports.json's
}

# Property keys of a card file on disk (written by the sweep prompts) and the English aliases accepted for them.
CARD_ALIASES = {
    "empresa": "company", "local": "location", "valor": "pay", "criacao": "posted_on", "pais": "country",
    "contrato": "contract", "modelo": "model", "moeda": "currency", "senioridade": "seniority",
    "tecnologias": "technologies", "setor": "sector", "restricao": "restriction", "obrigatorio": "must_haves",
    "contato": "contact", "modelo_fonte": "model_source",
}
CONTACT_ALIASES = {"nome": "name", "papel": "role"}


class SchemaError(SystemExit):
    """A configuration or schema problem, worded for the person who has to fix it; ends a command with this message."""


def normalize_card(card):
    """Renames the English aliases of a card's keys to the keys the scripts use; a key already there wins."""
    for key, alias in CARD_ALIASES.items():
        if alias in card:
            value = card.pop(alias)
            card.setdefault(key, value)
    if isinstance(card.get("contato"), dict):
        for key, alias in CONTACT_ALIASES.items():
            if alias in card["contato"]:
                card["contato"].setdefault(key, card["contato"].pop(alias))
    for copy in card.get("copies") or []:
        if "country" in copy:
            copy.setdefault("pais", copy.pop("country"))
    return card


def _section(db, config, section, known):
    value = config.get(section) or {}
    if not isinstance(value, dict):
        raise SchemaError(f"names.{db}.{section} in notion.json must be an object")
    unknown = [k for k in value if k not in known]
    if unknown:
        raise SchemaError(f"names.{db}.{section} in notion.json: unknown key '{unknown[0]}' "
                          f"(known: {', '.join(known)})")
    return value


class Db:
    """One database's names, types, options and texts: the defaults plus the profile's overrides."""

    def __init__(self, db, names=None):
        if db not in DBS:
            raise SchemaError(f"unknown database '{db}' (known: {', '.join(DBS)})")
        names = names or {}
        if not isinstance(names, dict):
            raise SchemaError("`names` in notion.json must be an object")
        for other in names:
            if other not in DBS:
                raise SchemaError(f"names.{other} in notion.json: unknown database (known: {', '.join(DBS)})")
        config = names.get(db) or {}
        sections = ("properties", "options", "texts") + (("metrics",) if db == "reports" else ())
        for section in config:
            if section not in sections:
                raise SchemaError(f"names.{db} in notion.json: unknown section '{section}' "
                                  f"(known: {', '.join(sections)})")
        # A report's metric name -> the number property it goes to.
        self.metrics = config.get("metrics") or {}
        if not isinstance(self.metrics, dict) or not all(isinstance(v, str) for v in self.metrics.values()):
            raise SchemaError(f"names.{db}.metrics must map metric names to property names")
        self.db = db
        self.plain_text = db == "sources"
        self.props = dict(PROPERTIES[db])
        self.explicit = set()
        self.mapped = set()
        for key, value in _section(db, config, "properties", PROPERTIES[db]).items():
            name, kind = PROPERTIES[db][key]
            self.mapped.add(key)
            if value is None:
                if key in ("title", "name"):
                    raise SchemaError(f"names.{db}.properties.{key}: the title property cannot be null")
                if key in REQUIRED.get(db, ()):
                    raise SchemaError(f"names.{db}.properties.{key}: a report cannot do without it")
                self.props[key] = (None, kind)
            elif isinstance(value, str):
                self.props[key] = (value, kind)
            elif isinstance(value, dict) and set(value) <= {"name", "type"}:
                if "type" in value:
                    self.explicit.add(key)
                kind = value.get("type", kind)
                if kind not in TYPES:
                    raise SchemaError(f"names.{db}.properties.{key}: unknown type '{kind}' (known: {', '.join(TYPES)})")
                self.props[key] = (value.get("name", name), kind)
            else:
                raise SchemaError(f"names.{db}.properties.{key} must be a name, null or {{\"name\", \"type\"}}")
        self.groups = {g: dict(v) for g, v in OPTIONS[db].items()}
        for group, values in _section(db, config, "options", OPTIONS[db]).items():
            if not isinstance(values, dict):
                raise SchemaError(f"names.{db}.options.{group} must map canonical values to option names")
            for canonical, name in values.items():
                if (db, group) not in OPEN_GROUPS and canonical not in OPTIONS[db][group]:
                    raise SchemaError(f"names.{db}.options.{group}: unknown value '{canonical}' "
                                      f"(known: {', '.join(OPTIONS[db][group])})")
                if not isinstance(name, str) or not name:
                    raise SchemaError(f"names.{db}.options.{group}.{canonical} must be a non-empty option name")
                self.groups[group][canonical] = name
        self.texts = dict(TEXTS[db])
        for key, value in _section(db, config, "texts", TEXTS[db]).items():
            if not isinstance(value, str):
                raise SchemaError(f"names.{db}.texts.{key} must be a string")
            self.texts[key] = value

    # names and types

    def name(self, key):
        return self.props[key][0]

    def kind(self, key):
        return self.props[key][1]

    def label(self, key):
        """The property's name for a message: the configured one, or the template's when it is switched off."""
        return self.props[key][0] or PROPERTIES[self.db][key][0]

    def flexible(self, key):
        return key not in self.explicit and PROPERTIES[self.db][key][1] in FLEX

    def adapt(self, live_properties):
        """Takes the types of the select family from the database itself (a data source's `properties`, or the
        `properties` of one of its pages): a Status that is a `status` there is written as one."""
        for key, (name, kind) in list(self.props.items()):
            found = (live_properties or {}).get(name) if name else None
            if found and self.flexible(key) and found.get("type") in FLEX:
                self.props[key] = (name, found["type"])

    def applied_off(self, live):
        """The line to print when a data source has no relation the already-applied check can read, else None."""
        name, kind = self.props["application"]
        if name is None or ((live.get("properties") or {}).get(name) or {}).get("type") == kind:
            return None
        return ("already-applied check off: set names.opportunities.properties.application in notion.json to the "
                "relation from Opportunities to Applications")

    def enabled(self):
        return [k for k, (name, _) in self.props.items() if name is not None]

    def text(self, key):
        return self.texts[key]

    def option(self, group, value):
        """The database's option name for a canonical value, or for its own name in another case ('híbrido' would become
        a second option); anything else passes through."""
        if isinstance(value, str):
            value = INPUT_ALIASES.get((self.db, group), {}).get(value, value)
            if value in self.groups[group]:
                return self.groups[group][value]
            return next((name for name in self.groups[group].values() if name and name.lower() == value.lower()), value)
        return value

    def option_key(self, group, name):
        """The canonical value of an option name, or the name itself."""
        for canonical, option in self.groups[group].items():
            if option == name:
                return canonical
        return name

    # reading a page

    def _where(self, key):
        return f"database '{self.db}', key '{key}' (names.{self.db}.properties.{key})"

    def get(self, props, key, required=True):
        """The value of one property of a page, read by its configured type: a string, a list of strings
        (multi_select) or a bool (checkbox). A missing or retyped property is an error that says what to change."""
        name, kind = self.props[key]
        if name is None:
            return self._empty(kind)
        prop = props.get(name)
        if prop is None:
            if not required:
                return self._empty(kind)
            raise SchemaError(f"{self._where(key)} expects a property named '{name}': not in the page's "
                              f"properties ({', '.join(sorted(props))}). Rename it in `names` or run notion_check.py")
        if self.flexible(key) and prop.get("type") in FLEX:
            return self._family(key, prop)
        if prop.get("type") != kind:
            raise SchemaError(f"{self._where(key)}: '{name}' is {prop.get('type')} in Notion but configured as "
                              f"{kind}. Set its type in `names` or run notion_check.py")
        value = prop[kind]
        if kind in ("title", "rich_text"):
            return "".join(t["plain_text"] for t in value)
        if kind in ("select", "status"):
            return (value or {}).get("name", "")
        if kind == "multi_select":
            return [o["name"] for o in value]
        if kind == "date":
            return (value or {}).get("start", "")
        if kind == "checkbox":
            return bool(value)
        if kind == "relation":
            return [r["id"] for r in value]
        if kind == "number":
            return value
        return value or ""

    def _family(self, key, prop):
        """A select, status or multi_select value, in the shape the key's default type has."""
        value = prop[prop["type"]]
        names = [o["name"] for o in value] if prop["type"] == "multi_select" else [(value or {}).get("name", "")]
        names = [n for n in names if n]
        return names if PROPERTIES[self.db][key][1] == "multi_select" else ", ".join(names)

    @staticmethod
    def _empty(kind):
        return [] if kind in ("multi_select", "relation") else False if kind == "checkbox" else ""

    # writing a page

    def payload(self, key, value, clear=False):
        """`{property name: value in the Notion API's shape}` for a configured property, by its type; {} when the
        value is empty or the property is not in this database. A list given to a single select keeps its first."""
        name, kind = self.props[key]
        if name is None:
            return {}
        if kind == "checkbox":
            return {name: {"checkbox": bool(value)}}
        if value in (None, "", []) and not (clear and kind == "rich_text"):
            return {}
        if kind in ("title", "rich_text"):
            if self.plain_text:
                return {name: {kind: [{"text": {"content": value[:2000]}}]}}
            from notion_blocks import rich
            return {name: {kind: rich(value)}}
        if kind in ("url", "email", "number"):
            return {name: {kind: value}}
        if kind == "date":
            return {name: {"date": {"start": value}}}
        values = [value] if isinstance(value, str) else list(value)
        if kind == "relation":
            return {name: {"relation": [{"id": v} for v in values]}}
        if kind in ("select", "status"):
            return {name: {kind: {"name": values[0]}}}
        return {name: {"multi_select": [{"name": v} for v in values]}}

    # checking the link with the live database

    def problems(self, live, options=True):
        """What differs between this configuration and a data source's properties (`GET /v1/data_sources/<id>`)."""
        found, missing = [], False
        have = live.get("properties", {})
        for key in self.enabled():
            name, kind = self.props[key]
            prop = have.get(name)
            if (self.db, key) in OPTIONAL_PROPERTIES and key not in self.mapped and (prop or {}).get("type") != kind:
                continue
            if prop is None:
                found.append(f"key '{key}': no property named '{name}' (set names.{self.db}.properties.{key})")
                missing = True
                continue
            if self.flexible(key) and prop["type"] in FLEX:
                kind = prop["type"]
            if prop["type"] != kind:
                found.append(f"key '{key}': '{name}' is {prop['type']} in Notion, configured as {kind} "
                             f"(set names.{self.db}.properties.{key}.type)")
                continue
            if options and kind in ("select", "status", "multi_select") and (self.db, key) not in OPEN_GROUPS:
                have_options = {o["name"] for o in prop[kind]["options"]}
                for canonical, option in self.groups.get(key, {}).items():
                    if option not in have_options and (self.db, key, canonical) not in OPTIONAL_OPTIONS:
                        found.append(f"key '{key}': option '{option}' (for '{canonical}') is not among '{name}' "
                                     f"options ({', '.join(sorted(have_options))}); set names.{self.db}.options.{key}.{canonical}")
        if missing:
            found.append(f"the properties in Notion are: {', '.join(sorted(have))}")
        return found


def describe():
    lines = []
    for db in DBS:
        lines.append(f"{db}:")
        for key, (name, kind) in PROPERTIES[db].items():
            lines.append(f"  properties.{key}: {name} ({kind})")
        for group, values in OPTIONS[db].items():
            if values:
                lines.append(f"  options.{group}: " + ", ".join(f"{c} = {n}" for c, n in values.items()))
            else:
                lines.append(f"  options.{group}: any value (open)")
        for key, value in TEXTS[db].items():
            lines.append(f"  texts.{key}: {value}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(describe())
    sys.exit(0)
