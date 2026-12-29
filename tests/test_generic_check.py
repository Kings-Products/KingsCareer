"""Tests of the generic check of source scripts: what it flags, what it lets through, and the two comments that
silence it. Standard library only; no script is run."""
import importlib.util
import pathlib
import unittest
import warnings

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "skills" / "job-sweep" / "scripts"
spec = importlib.util.spec_from_file_location("generic_check", SCRIPTS / "generic_check.py")
gc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gc)


def kinds(code, terms="", url=""):
    return [what.split(":")[0] for _, what in gc.generic_problems(code, terms, url)]


class FlaggedTests(unittest.TestCase):
    def test_each_thing_a_script_should_take_from_the_run(self):
        for code, kind in (
                ('TERMS = ["welder", "nurse"]\n', "fixed terms"),
                ('for t in ("accountant", "teacher"):\n    pass\n', "fixed terms"),
                ('import os\nt = os.environ.get("KINGS_TERMS") or "welder"\n', "default terms"),
                ('import os\nraw = os.environ.get("KINGS_TERMS", "")\nt = raw.split() or ["welder"]\n', "default terms"),
                ('import os\nt = os.environ.get("KINGS_TERMS", "welder,chef")\n', "default terms"),
                ('u = "https://example.com/api?q=welder&page=1"\n', "fixed filter q"),
                ('body = {"keywords": "welder"}\n', "fixed filter keywords"),
                ('body = {"department": ["nursing", "sales"]}\n', "fixed filter department"),
                ('u = "https://example.com/api?category=marketing"\n', "fixed filter category"),
                ('keyword = "welder"\n', "fixed filter keyword"),
                ('body = {"country": "BR"}\n', "fixed place country"),
                ('params["q"] = "welder"\n', "fixed filter q"),
                ('p = dict(q="welder")\n', "fixed filter q"),
                ('r = fetch(url, location="Berlin")\n', "fixed place location"),
                ('u = urlencode([("q", "welder")])\n', "fixed filter q"),
                ('params.append(("keywords", "welder"))\n', "fixed filter keywords"),
                ('TERMS: list = ["welder", "nurse"]\n', "fixed terms"),
                ('import os\nt = os.getenv("KINGS_TERMS", default="welder")\n', "default terms"),
                ('import os\nraw = os.getenv("KINGS_TERMS")\nt = raw if raw else "welder,chef"\n', "default terms"),
                ('import os\nraw = os.getenv("KINGS_TERMS")\nif not raw:\n    raw = ["welder"]\n', "default terms"),
                ('body = \'{"filters": {"q": "welder"}}\'\n', "fixed filter q"),
                ('body = b\'{"q": "welder"}\'\n', "fixed filter q"),
                ('body = b"page=1&q=welder"\n', "fixed filter q"),
                ('hits = [j for j in jobs if "engineer" in j["title"].lower()]\n', "fixed title filter"),
                ('body = {"q": "iOS"}\n', "fixed filter q"),
                ('body = {"q": "JavaScript"}\n', "fixed filter q"),
                ('body = {"q": ".NET"}\n', "fixed filter q"),
                ('u = f"https://example.com/api?page={n}&location=Berlin"\n', "fixed place location")):
            with self.subTest(code=code):
                self.assertIn(kind, kinds(code))

    def test_the_runs_own_terms_count_in_a_path_and_a_title_regex(self):
        code = 'import re\nu = "https://example.com/jobs/welder"\nrx = re.compile(r"\\bwelder\\b")\n'
        self.assertEqual(kinds(code, "welder"), ["term in the path", "fixed title filter"])
        self.assertEqual(kinds(code), [])

    def test_the_source_url_must_be_the_unfiltered_listing(self):
        self.assertEqual(gc.report("x = 1\n", url="https://example.com/jobs?q=welder"),
                         ["NOT GENERIC source URL: fixed filter q: welder"])
        self.assertEqual(kinds("x = 1\n", url="https://example.com/jobs"), [])

    def test_the_line_is_reported(self):
        self.assertEqual(gc.report('import json\n\nQ = ["nurse"]\n'), ["NOT GENERIC line 3: fixed terms: nurse"])


class LetThroughTests(unittest.TestCase):
    def test_what_only_looks_like_a_filter(self):
        for code in (
                '"""Searches nothing: ?q=welder is only an example."""\n# ?q=nurse\n',
                'import os\nt = os.environ.get("KINGS_TERMS") or ""\n',
                'import os\nt = os.environ.get("KINGS_TERMS", "")\nwhere = data.get("location") or "Remote"\n',
                'u = "https://engineer.example.com/api?page=1"\n',
                'UA = ["Mozilla/5.0 (iPhone) Mobile Safari"]\n',
                'body = {"country": "us", "lang": "en"}\n',
                'body = {"location": "any", "query": "query Jobs { jobs { title } }"}\n',
                'body = {"location": {"type": "address"}, "search": "getAllJobs"}\n',
                'job = {"title": "Nurse", "link": x, "location": "Lisbon", "department": "sales"}\n',
                'remote = "remote" in text.lower()\n',
                'import re\nre.findall(r"<h2>welder</h2>", page)\n',
                'FIELDS = {"location": "location.name", "country": "countryName", "region": "div.location"}\n',
                'FIELDS = {"location": "location", "country": "city"}\n',
                'client = make(region="us-east-1")\n',
                'j = {"title": "Nurse", "url": x, "location": "Lisbon", "department": "sales"}\n',
                'j = dict(title="Nurse", link=x, location="Lisbon")\n',
                'job["location"] = "Lisbon"\n',
                'name = d.get("employer") or "Marketing Co"\nother = row["team"] or "Engineering"\n',
                'term = "utf-8"\n',
                'body = {"aggs": {"terms": {"field": "department"}}}\n',
                'if "engineer" in description:\n    pass\n',
                'u = f"https://example.com/api?q={quote(term)}&location=%s"\n'):
            with self.subTest(code=code):
                self.assertEqual(kinds(code, "welder"), [])

    def test_a_script_that_does_not_parse_has_nothing_to_say(self):
        self.assertEqual(kinds("linkedin_jobs location=Spain\n"), [])


class OrdinaryTermTests(unittest.TestCase):
    TERMS = "data,it,go,product"

    def test_an_ordinary_word_as_a_term_does_not_flag_keys_paths_or_patterns(self):
        code = ('import re\nfor k in ("data", "product"):\n    pass\nu = "https://example.com/api/data/go/product"\n'
                'rx = re.compile(r"data|it")\nAREAS = ["it", "go"]\n')
        self.assertEqual(kinds(code, self.TERMS), [])

    def test_it_is_still_a_term_in_a_search_parameter(self):
        self.assertEqual(kinds('u = "?q=data"\n', self.TERMS), ["fixed filter q"])


class UnparsedTests(unittest.TestCase):
    def test_the_source_url_is_read_even_when_the_script_does_not_parse(self):
        self.assertEqual(kinds("def (:\n", url="https://example.com/jobs?q=welder"), ["fixed filter q"])

    def test_an_invalid_escape_warns_nobody(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            gc.generic_problems('x = "\\d"\n')
        self.assertEqual(caught, [])


class CommentTests(unittest.TestCase):
    def test_scope_covers_only_the_key_it_names(self):
        code = '# scope: country=IN, the site is the Indian entity\'s\nbody = {"country": "IN", "region": "APAC"}\n'
        self.assertEqual(kinds(code), ["fixed place region"])

    def test_scope_does_not_cover_a_search_term(self):
        self.assertEqual(kinds('# scope: q=welder, no\nu = "?q=welder"\n'), ["fixed filter q"])

    def test_generic_ok_on_the_line_or_above_needs_a_reason(self):
        line = 'AREAS = ["sales", "nursing"]'
        self.assertEqual(kinds(line + "  # generic-ok: every department the board has\n"), [])
        self.assertEqual(kinds("# generic-ok: every department the board has\n" + line + "\n"), [])
        self.assertEqual(kinds(line + "  # generic-ok:\n"), ["fixed terms"])
        self.assertEqual(kinds("# generic-ok: too far\nx = 1\n" + line + "\n"), ["fixed terms"])

    def test_generic_ok_on_the_first_line_covers_the_source_url(self):
        url = "https://example.com/jobs?search=Sales-Co"
        self.assertEqual(kinds("# generic-ok: the company's name\nx = 1\n", url=url), [])


class TemplateTests(unittest.TestCase):
    def test_the_plugins_templates_are_generic(self):
        for path in sorted(SCRIPTS.parent.glob("script-templates/*.py")):
            with self.subTest(path=path.name):
                self.assertEqual(gc.report(path.read_text()), [])


if __name__ == "__main__":
    unittest.main()
