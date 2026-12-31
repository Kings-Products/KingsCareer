"""Finds what a source script holds itself and should take from the run: a search term, a category, a place.

`generic_problems` reads the script with `ast`, so comments, docstrings and headers never count, and it skips the
dict of a printed job. The words it knows are the run's own terms (ordinary programming words apart) plus a short
list of common job words, so a numeric category id or a word outside that list passes: it reads the text, it
proves nothing. Where it can't tell, it lets the script through.

Two comments silence it, each with its reason:
  # scope: country=IN, the site is the Indian entity's   a place that says what the board is (that key, any line;
                                                         one key per comment line)
  # generic-ok: the list holds every department          a false alarm: on the flagged line or the line above;
                                                         on the first line it also covers the source URL
"""
import ast
import json
import re
import warnings
from urllib.parse import unquote_plus, urlsplit

COMMON = ["developer", "engineer", "software", "engineering", "programming", "programacion", "tecnologia",
          "information technology", "senior", "junior", "nurse", "sales", "marketing", "designer", "teacher",
          "accountant"]
# Terms that are also what any script calls its keys, paths and patterns: only a request key tells them apart.
ORDINARY = {"api", "app", "cloud", "content", "data", "design", "go", "it", "job", "jobs", "lead", "manager",
            "platform", "product", "remote", "search", "staff", "support", "team", "web"}
# Keys that only ever carry what someone searches for: any word in them is a fixed term.
TERM_KEY = re.compile(r"q|keywords?|search_?(?:keywords?|words?|terms?)?|terms?|textsearch|jobtitle", re.I)
# Keys that also carry other things (`s`, `query`, `title`): only a known word in them is an alarm.
SEARCH_KEY = re.compile(r"s|query|title|base_query|jobtitlefilters|job_?titles?", re.I)
FACET_KEY = re.compile(r"categor|industr|occupation|function|department|discipline|skill|^tags?$|area", re.I)
PLACE_KEY = re.compile(r"country|countries|location|locations|region|jobcountry|pais|workplace|worktype|f_wt", re.I)
LOCALE_KEYS = {"lang", "ddokey"}  # beside them, a country is the site's own locale
NEUTRAL = re.compile(r"global|any|all.*|worldwide|true|false|none|null|\[\]|\{\}|\*|", re.I)
# What reads as a searched word (iOS, .NET, C++), and not as an identifier (`getAllJobs`, `site_2`).
WORD = re.compile(r"\.?[^\W\d_](?:[^\W_]|[ +.#-]){1,40}")
IDENTIFIER = re.compile(r"[a-z]+(?:[A-Z][a-z0-9]+)+")
# A field name or a selector ("location.name", "div#place") and a cloud region: not somewhere to work.
NOT_A_PLACE = re.compile(r"\S*[._\[\]#>/:]\S*|[a-z]{2}-[a-z]+-\d")
ENCODING = re.compile(r"utf-?(?:8|16)(?:-sig)?|latin-?1|ascii", re.I)
OUTPUT_NAMES = {"job", "j", "item", "row", "out", "result"}
FIELD_NAMES = {"address", "city", "name", "state"}  # what a response map points a place field at
TEMPLATE = re.compile(r"\{|%[sdr]")
QUERY = re.compile(r"(?:^|[?&])([\w.\[\]-]+)=([^&#]+)")
MARKUP_NAMES = {"html", "page", "body", "src", "markup"}
ALLOW = re.compile(r"#\s*generic-ok:\s*\S")
SCOPE = re.compile(r"^\s*#\s*scope:\s*([\w.-]+)=", re.M)


def norm(text):
    return re.sub(r"[-_+/.\s]+", " ", unquote_plus(text).lower())


def any_of(words):
    found = [re.escape(norm(w).strip()) for w in words if norm(w).strip()]
    return re.compile(r"(?<![^\W_])(?:%s)(?![^\W_])" % "|".join(found) if found else r"(?!)")


def strings(node):
    return [x.value for x in ast.walk(node) if isinstance(x, ast.Constant) and isinstance(x.value, str)]


def literal(node):
    """The non-empty strings of a value written in the script: "a", ["a", "b"], "a,b".split(",")."""
    if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "split":
        node = node.func.value
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return [s for e in node.elts for s in literal(e)]
    value = getattr(node, "value", None) if isinstance(node, ast.Constant) else None
    return [value] if isinstance(value, str) and not NEUTRAL.fullmatch(value.strip()) else []


def is_output(node):
    """The dict of a printed job: what the site said, not what is asked of it."""
    if isinstance(node, ast.Dict):
        keys = {getattr(k, "value", None) for k in node.keys if k}
    elif isinstance(node, ast.Call):
        keys = {k.arg for k in node.keywords}
    else:
        return False
    return "title" in keys and bool(keys & {"link", "url"})


def names(node):
    return {x.id for x in ast.walk(node) if isinstance(x, ast.Name)}


def reads_data(node):
    """Whether a value comes out of a row or an answer: `d["x"]`, `d.get("x")`."""
    return any(isinstance(x, ast.Subscript) or (isinstance(x, ast.Call) and getattr(x.func, "attr", "") == "get")
               for x in ast.walk(node))


def assignment(node):
    """(targets, value) of `a = v` and `a: T = v`; None for anything else."""
    if isinstance(node, ast.Assign):
        return node.targets, node.value
    if isinstance(node, ast.AnnAssign) and node.value is not None:
        return [node.target], node.value
    return None


class Reader:
    def __init__(self, terms, scoped):
        run = [t for t in terms.split(",") if t.strip() and t.strip().lower() not in ORDINARY]
        self.run, self.known = any_of(run), any_of(run + COMMON)
        self.scoped, self.found = scoped, []

    def add(self, line, what, values):
        self.found.append((line, "%s: %s" % (what, ", ".join(values)[:80])))

    def pair(self, line, key, values, locale, plain=True, place=True):
        """One `key=value` of a request: a dict entry, a query parameter, a keyword or a constant named like one.
        `plain` is False for a dict value, which describes a field (an address, an aggregation) instead."""
        values = [v for v in values if not TEMPLATE.search(v) and not NEUTRAL.fullmatch(v.strip())
                  and not ENCODING.fullmatch(v.strip())]
        if plain and TERM_KEY.fullmatch(key):
            bad = [v for v in values if self.known.search(norm(v)) or
                   (WORD.fullmatch(unquote_plus(v)) and not IDENTIFIER.fullmatch(v) and not TERM_KEY.fullmatch(v))]
        elif TERM_KEY.fullmatch(key) or SEARCH_KEY.fullmatch(key) or FACET_KEY.search(key):
            bad = [v for v in values if self.known.search(norm(v)) and not NOT_A_PLACE.fullmatch(v)]
        else:
            bad = []
        if bad:
            self.add(line, "fixed filter " + key, bad)
        elif plain and place and PLACE_KEY.fullmatch(key) and not locale and key.lower() not in self.scoped:
            values = [v for v in values if not (NOT_A_PLACE.fullmatch(v) or IDENTIFIER.fullmatch(v)
                                                or PLACE_KEY.fullmatch(v) or v.lower() in FIELD_NAMES)]
            if values:
                self.add(line, "fixed place " + key, values)

    def mapping(self, line, node):
        """The entries of a dict written in the script."""
        locale = bool(LOCALE_KEYS & {str(getattr(k, "value", "")).lower() for k in node.keys if k})
        for key, value in zip(node.keys, node.values):
            name = getattr(key, "value", None)
            if isinstance(name, str) and isinstance(value, (ast.Constant, ast.Dict, ast.List, ast.Tuple, ast.Set)):
                self.pair(line or value.lineno, name, [s for s in strings(value) if s.strip()], locale,
                          not isinstance(value, ast.Dict))

    def body(self, line, text):
        """A request body written as a JSON string."""
        if not text.lstrip().startswith(("{", "[")):
            return
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            return
        todo = [data]
        while todo:
            node = todo.pop()
            if isinstance(node, dict):
                locale = bool(LOCALE_KEYS & {k.lower() for k in node})
                for key, value in node.items():
                    values = value if isinstance(value, list) else [value]
                    self.pair(line, key, [v for v in values if isinstance(v, str) and v.strip()], locale)
                todo += node.values()
            elif isinstance(node, list):
                todo += node

    def url(self, line, text):
        """The path and the query of a URL, a path or a query string. The host may name the company."""
        if re.match(r"https?://|[/?&]", text) and not re.search(r"[][\s]", text):
            try:
                path = urlsplit(text).path
            except ValueError:
                path = ""
            if path.startswith("/") and self.run.search(norm(path)):
                self.add(line, "term in the path", [text])
        if "=" in text and not re.search(r"[<>\s\\]", text):
            pairs = QUERY.findall(text)
            locale = bool(LOCALE_KEYS & {k.lower() for k, _ in pairs})
            for key, value in pairs:
                self.pair(line, key, [value], locale)

    def script(self, tree):
        skip = set()
        for node in ast.walk(tree):
            if is_output(node):
                skip |= {id(x) for x in ast.walk(node)}
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                skip.add(id(node.value))
        nodes = [n for n in ast.walk(tree) if id(n) not in skip]
        # The names that hold the run's terms, so that `terms or "..."` is read as a default.
        held = set()
        for node in sorted((n for n in nodes if assignment(n)), key=lambda n: n.lineno):
            targets, value = assignment(node)
            if "KINGS_TERMS" in strings(value) or names(value) & held:
                held |= {t.id for t in targets if isinstance(t, ast.Name)}
        for node in nodes:
            self.node(node, held)

    def node(self, node, held):
        def terms(value):
            return "KINGS_TERMS" in strings(value) or bool(names(value) & held)

        lists = (ast.List, ast.Tuple, ast.Set)
        if isinstance(node, (ast.For, ast.comprehension)) and isinstance(node.iter, lists):
            self.words(node.iter.lineno, strings(node.iter))
        elif assignment(node):
            self.assign(node.lineno, *assignment(node))
        elif isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            values, earlier = literal(node.values[-1]), node.values[:-1]
            known = any(self.known.search(norm(v)) for v in values) and not any(map(reads_data, earlier))
            if values and (known or any(map(terms, earlier))):
                self.add(node.lineno, "default terms", values)
        elif isinstance(node, ast.IfExp):
            for kept, other in ((node.body, node.orelse), (node.orelse, node.body)):
                if terms(node.test) and terms(kept) and literal(other):
                    self.add(node.lineno, "default terms", literal(other))
        elif isinstance(node, ast.If) and isinstance(node.test, ast.UnaryOp) and isinstance(node.test.op, ast.Not):
            if terms(node.test):
                for targets, value in filter(None, map(assignment, node.body)):
                    if literal(value) and any(getattr(t, "id", None) in held for t in targets):
                        self.add(value.lineno, "default terms", literal(value))
        elif isinstance(node, ast.Compare) and isinstance(node.ops[0], (ast.In, ast.NotIn)):
            word, where = node.left, node.comparators[0]
            of_title = "title" in strings(where) or any("title" in n.lower() for n in names(where))
            if of_title and isinstance(getattr(word, "value", None), str) and self.known.search(norm(word.value)):
                self.add(node.lineno, "fixed title filter", [word.value])
        elif isinstance(node, ast.Call):
            self.call(node)
        elif isinstance(node, ast.Dict):
            self.mapping(None, node)
        elif isinstance(node, lists):
            for item in node.elts:
                self.couple(item)
        elif isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
            value = node.value
            value = value.decode("utf-8", "replace") if isinstance(value, bytes) else value
            self.url(node.lineno, value)
            self.body(node.lineno, value)

    def words(self, line, values):
        found = [v for v in values if not v.startswith("Mozilla/") and self.known.search(norm(v))]
        if found:
            self.add(line, "fixed terms", found)

    def couple(self, node):
        """A `("q", "welder")` pair of a parameter list."""
        if isinstance(node, ast.Tuple) and len(node.elts) == 2:
            key, value = (getattr(e, "value", None) for e in node.elts)
            if isinstance(key, str) and isinstance(value, str) and value.strip():
                self.pair(node.lineno, key, [value], False)

    def assign(self, line, targets, value):
        if isinstance(value, (ast.List, ast.Tuple, ast.Set)) and all(isinstance(e, ast.Constant) for e in value.elts):
            self.words(line, strings(value))
        constant = getattr(value, "value", None) if isinstance(value, ast.Constant) else None
        if isinstance(constant, str) and "," in constant and len(constant) < 200 and "://" not in constant \
                and self.run.search(norm(constant)):
            self.add(line, "default terms", [constant])
        for target in targets:
            if isinstance(target, ast.Name) and isinstance(constant, str) and TERM_KEY.fullmatch(target.id):
                self.pair(line, target.id, [constant], False)
            # params["q"] = ...; a write into the job being printed is what the site said.
            elif isinstance(target, ast.Subscript) and getattr(target.value, "id", "") not in OUTPUT_NAMES:
                key = getattr(target.slice, "value", None)
                if isinstance(key, str) and isinstance(value, (ast.Constant, ast.List, ast.Tuple)):
                    self.pair(line, key, [s for s in strings(value) if s.strip()], False)

    def call(self, node):
        for keyword in node.keywords:
            value = getattr(keyword.value, "value", None)
            if keyword.arg and isinstance(value, str) and value.strip():
                self.pair(keyword.value.lineno, keyword.arg, [value], False)
        attr = getattr(node.func, "attr", "")
        if attr == "append" and len(node.args) == 1:
            self.couple(node.args[0])
        args = node.args
        first = getattr(args[0], "value", None) if args and isinstance(args[0], ast.Constant) else None
        if not isinstance(first, str):
            return
        if first == "KINGS_TERMS":
            for default in args[1:2] + [k.value for k in node.keywords if k.arg == "default"]:
                if literal(default):
                    self.add(node.lineno, "default terms", literal(default))
        elif attr in ("compile", "search", "match", "findall", "finditer", "split"):
            markup = "<" in first or "://" in first or (len(args) > 1 and getattr(args[1], "id", "") in MARKUP_NAMES)
            if not markup and self.run.search(norm(re.sub(r"\\b|[|()?:^$\\]", " ", first))):
                self.add(node.lineno, "fixed title filter", [first])


def generic_problems(code, terms="", url=""):
    """[(line, what)] of what makes a Python source script not generic; line None is the source URL. The code of
    a script that doesn't parse has none (running it says what is wrong), its source URL is still read."""
    lines = code.split("\n")
    reader = Reader(terms, {key.lower() for key in SCOPE.findall(code)})
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            warnings.simplefilter("ignore", DeprecationWarning)  # what an invalid escape is before Python 3.12
            tree = ast.parse(code)
    except (SyntaxError, ValueError):
        pass
    else:
        reader.script(tree)
    found = [(line, what) for line, what in sorted(set(reader.found))
             if not any(ALLOW.search(text) for text in lines[max(line - 2, 0):line])]
    if url and not ALLOW.search(lines[0]):
        source = Reader(terms, reader.scoped)
        source.url(None, url)
        found += [(None, what) for _, what in source.found]
    return found


def report(code, terms="", url=""):
    return ["NOT GENERIC %s: %s" % ("source URL" if line is None else "line %d" % line, what)
            for line, what in generic_problems(code, terms, url)]
