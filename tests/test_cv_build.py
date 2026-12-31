"""cv_build.py: the two text formats, what is left out, escaping, the template and the browser that prints."""
import contextlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "skills" / "ats-apply" / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cv_build = load("cv_build")
cv_match = load("cv_match")
EXAMPLE = (ROOT / "skills/ats-apply/examples/cv-texts-jane-doe.md").read_text(encoding="utf-8")
TEMPLATE = cv_build.DEFAULT_TEMPLATE.read_text(encoding="utf-8")
FLAGS = {"en": "\U0001F1FA\U0001F1F8", "pt-BR": "\U0001F1E7\U0001F1F7"}

SMALL = """# CV texts

## Header

### en

- **Name:** Jane Doe
- **Title:**
- **City:** Lisbon
- **Email:** jane.doe@example.com
- **Phone:**

## Skills

### en

- **Tools:** Excel, SAP
- **Other:**

## Exp → Example Shop

### en

2020 – present | Lisbon | on-site
Store Manager — Example Shop

A shop with 12 people.
- Cut stock losses by 20%.

## Exp → Example Market

### en

2018 – 2019 | Porto
Cashier — Example Market

## Certifications

### en

**Title:** Licences
- Forklift licence

## Education

### en

Business School — Example College
"""


def notion(markdown):
    """The same texts as `ntn pages get` prints them, with the notes a real page carries around the tabs."""
    out = ['<callout icon="x">', '\tNOTE outside, never printed', "</callout>"]
    for chunk in re.split(r"(?m)^## ", re.sub(r"(?s)<!--.*?-->", "", markdown))[1:]:
        title, *rest = chunk.split("\n")
        out += [f'## {title} {{color="blue_bg"}}', "<details>", "<summary>Decisions</summary>",
                f"\t<tabs>\n\t\t<tab icon=\"{FLAGS['en']}\">\n\t\t\tNOTE in a toggle\n\t\t</tab>\n\t</tabs>",
                "</details>", "A loose line, never printed", "<tabs>"]
        for number, block in enumerate(re.split(r"(?m)^### ", "\n".join(rest))[1:]):
            lang, *lines = block.split("\n")
            lines = [line.replace("|", "\\|") for line in lines if line.strip()]
            out += [f'\t<tab icon="{FLAGS[lang.strip()]}">', "\t\t" + lang.strip().upper()]  # the tab's name
            if number == 0:  # one language in a synced block, the other straight in the tab after its name
                out.append('\t\t<synced_block url="https://example.com/block">')
                out += ["\t\t\t" + line for line in lines]
                out.append("\t\t</synced_block>")
            else:
                out += ["\t\t" + line for line in lines] + ["\t\t<empty-block/>"]
            out.append("\t</tab>")
        out.append("</tabs>")
    return "\n".join(out)


def render(text, lang="en", **options):
    with contextlib.redirect_stderr(io.StringIO()):
        return cv_build.render(cv_build.parse(text), lang, TEMPLATE, **options)[0]


def headings(document):
    return re.findall(r"<h2>(.*?)</h2>", document)


class Formats(unittest.TestCase):
    def test_markdown_and_notion_give_the_same_cv(self):
        page = notion(EXAMPLE)
        for lang in ("en", "pt-BR"):
            with self.subTest(lang=lang):
                self.assertEqual(render(EXAMPLE, lang), render(page, lang))
        self.assertNotIn("NOTE", render(page))
        self.assertNotIn("loose line", render(page))

    def test_the_example_has_every_section_in_order_and_a_stack_per_job(self):
        self.assertEqual(headings(render(EXAMPLE)), ["Summary", "Skills", "Experience", "Projects", "Education"])
        self.assertEqual(headings(render(EXAMPLE, "pt-BR")),
                         ["Resumo", "Habilidades", "Experiência profissional", "Projetos", "Educação"])
        self.assertEqual(render(EXAMPLE).count("<b>Stack:</b>"), 3)

    def test_an_entry_puts_company_place_role_and_dates_where_the_template_shows_them(self):
        document = render(SMALL)
        self.assertIn('<div class="line"><span><b>Example Shop</b></span>'
                      '<span class="right">Lisbon (on-site)</span></div>', document)
        self.assertIn('<div class="line sub"><span>Store Manager</span>'
                      '<span class="right">2020 – present</span></div>', document)
        self.assertIn("<p>A shop with 12 people.</p>", document)

    def test_several_jobs_share_one_section_and_one_block_may_hold_two(self):
        document = render(SMALL)
        self.assertEqual(headings(document).count("Experience"), 1)
        self.assertIn("<b>Example Market</b>", document)
        one_block = SMALL.replace("## Exp → Example Market\n\n### en\n\n", "")
        self.assertEqual(render(one_block), document)

    def test_missing_fields_are_left_out(self):
        document = render(SMALL)
        self.assertNotIn('class="role"', document)  # no title
        self.assertIn('<p class="contact">Lisbon | <a href="mailto:jane.doe@example.com">', document)
        self.assertNotIn("Other", document)
        self.assertNotIn("Summary", headings(document))
        for leftover in ("{{", "None", "<span></span></div>", "<li></li>", "<b></b>"):
            self.assertNotIn(leftover, document)

    def test_an_extra_section_keeps_its_own_title_and_a_language_may_word_it(self):
        self.assertIn("<h2>Licences</h2>\n<ul>", render(SMALL))
        self.assertIn("<h2>Certifications</h2>", render(SMALL.replace("**Title:** Licences\n", "")))

    def test_the_empty_profile_template_has_no_text_and_filled_in_it_builds(self):
        empty = (ROOT / "profile-template/cv/texts.md").read_text(encoding="utf-8")
        self.assertEqual(cv_build.languages(cv_build.parse(empty)), [])
        filled = empty.replace("- **Name:**\n", "- **Name:** Jane Doe\n")
        self.assertEqual(cv_build.languages(cv_build.parse(filled)), ["en", "pt-BR"])
        self.assertEqual(headings(render(filled)), [])

    def test_a_section_without_one_language_is_left_out_of_it_with_a_warning(self):
        text = SMALL + "\n## Projects\n\n### pt-BR\n\nProjeto\n"
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            document = cv_build.render(cv_build.parse(text), "en", TEMPLATE)[0]
        self.assertNotIn("Projects", headings(document))
        self.assertIn("'Projects' has no en text", errors.getvalue())

    def test_education_first_goes_right_after_the_summary(self):
        self.assertEqual(headings(render(EXAMPLE, education_first=True))[:3], ["Summary", "Education", "Skills"])
        self.assertEqual(headings(render(SMALL, education_first=True))[0], "Education")

    def test_text_is_escaped_and_a_placeholder_typed_in_it_stays_text(self):
        text = SMALL.replace("Excel, SAP", 'Excel \\<script>alert("x")\\</script> & {{name}} \\*not bold\\*')
        document = render(text)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; {{name}} *not bold*", document)
        self.assertNotIn("<script", document)

    def test_only_http_https_and_mailto_become_links(self):
        extra = ("- **Site:** javascript:alert(1)\n- **Blog:** [blog](data:text/html,x)\n"
                 "- **Files:** file:///etc/passwd\n- **Git:** https://www.github.com/example/\n"
                 '- **Odd:** [x](https://example.com/"onmouseover=1)\n')
        document = render(SMALL.replace("- **Phone:**\n", extra))
        hrefs = re.findall(r'<a href="([^"]*)"', document)
        self.assertEqual([h.split(":")[0] for h in hrefs], ["mailto", "https", "https"])
        self.assertIn(">github.com/example</a>", document)
        self.assertIn("javascript:alert(1)", document)  # still readable, just not clickable
        self.assertNotIn('"onmouseover', document)


class NotionShape(unittest.TestCase):
    """The shape of a real page: a named tab, a synced block, escaped pipes, paragraphs with dashes, toggles."""

    PAGE = "\n".join([
        "# Jobs {color=\"blue_bg\"}",
        "## Header", "<tabs>", f'\t<tab icon="{FLAGS["en"]}">', "\t\tENG",
        '\t\t<synced_block url="https://example.com/a">',
        "\t\t\t- **Name:** Jane Doe",
        "\t\t\t- **E-mail:** [jane.doe@example.com](mailto:jane.doe@example.com)",
        "\t\t</synced_block>", "\t\tA note beside the block", "\t</tab>", "</tabs>",
        "## Exp → Example School", "<tabs>", f'\t<tab icon="{FLAGS["en"]}">', "\t\tENG",
        '\t\t<synced_block url="https://example.com/b">',
        "\t\t\tFeb 2024 – Nov 2024 \\| Porto, Portugal \\| Hybrid",
        "\t\t\tInstructor — Example School \\| Night Classes",
        "\t\t\tPart time. Taught the basics — practice in class and at home.",
        "\t\t\tAnother paragraph — with a dash of its own.",
        "\t\t\t- **Stack:** Excel",
        "\t\t</synced_block>", "\t</tab>", "</tabs>",
        '<details color="gray">', "<summary>Notes</summary>", "\tA private decision — never printed", "</details>",
    ])

    def test_the_tab_name_and_notes_are_not_text(self):
        document = render(self.PAGE)
        for absent in ("ENG", "A note beside", "private decision"):
            self.assertNotIn(absent, document)
        self.assertIn('<p class="contact"><a href="mailto:jane.doe@example.com">', document)

    def test_the_entry_is_read_with_its_mode_and_dashes_stay_in_their_paragraphs(self):
        document = render(self.PAGE)
        self.assertEqual(document.count('<div class="job">'), 1)
        self.assertIn('<div class="line"><span><b>Example School | Night Classes</b></span>'
                      '<span class="right">Porto, Portugal (hybrid)</span></div>', document)
        self.assertIn('<div class="line sub"><span>Instructor</span>'
                      '<span class="right">Feb 2024 – Nov 2024</span></div>', document)
        self.assertIn("<p>Part time. Taught the basics — practice in class and at home.</p>", document)
        self.assertIn("<p>Another paragraph — with a dash of its own.</p>", document)

    def test_without_a_synced_block_only_the_name_line_is_skipped(self):
        page = "\n".join(["## Summary", "<tabs>", f'\t<tab icon="{FLAGS["en"]}">', "\t\tEN",
                          "\t\tFirst paragraph of the summary, long enough.", "\t</tab>", "</tabs>"])
        self.assertIn("<p>First paragraph", render(page))
        self.assertNotIn("<p>EN</p>", render(page))
        self.assertIn("<p>First paragraph", render(page.replace("\t\tEN\n", "")))


class Compact(unittest.TestCase):
    def test_compact_marks_the_body_and_nothing_goes_under_nine_points(self):
        self.assertIn('<body class="">', render(EXAMPLE))
        self.assertIn('<body class="compact">', render(EXAMPLE, compact=True))
        sizes = [float(size) for size in re.findall(r"font(?:-size)?:\s*([\d.]+)pt", TEMPLATE)]
        self.assertGreaterEqual(min(sizes), 9)


class Search(unittest.TestCase):
    def found(self, system, env, installed=lambda p: True, on_path=()):
        return cv_build.find_browsers(system=system, env=env, exists=installed,
                                      which=lambda name: f"/bin/{name}" if name in on_path else None)

    def test_macos_looks_in_both_application_folders_in_order(self):
        paths = self.found("darwin", {"HOME": "/h"})
        self.assertEqual(paths[:3], ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                                     "/h/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                                     "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"])
        for app in ("Chromium", "Brave Browser", "Vivaldi", "Opera"):
            self.assertIn(f"/Applications/{app}.app/Contents/MacOS/{app}", paths)

    def test_windows_with_only_edge_finds_it_in_either_program_files(self):
        for root in (r"C:\Program Files", r"C:\Program Files (x86)"):
            edge = root + r"\Microsoft\Edge\Application\msedge.exe"
            with self.subTest(root=root):
                self.assertEqual(self.found("win32", {}, installed=lambda p: p == edge), [edge])

    def test_windows_covers_system_and_user_installs_of_every_browser(self):
        env = {"PROGRAMFILES": r"C:\PF", "PROGRAMFILES(X86)": r"C:\PF86", "LOCALAPPDATA": r"C:\Local"}
        paths = self.found("win32", env)
        for end in (r"chrome.exe", r"msedge.exe", r"brave.exe", r"vivaldi.exe", r"opera.exe"):
            for root in env.values():
                self.assertTrue(any(p.startswith(root) and p.endswith(end) for p in paths), (root, end))
        self.assertLess(paths.index(r"C:\PF\Google\Chrome\Application\chrome.exe"),
                        paths.index(r"C:\PF\Microsoft\Edge\Application\msedge.exe"))

    def test_linux_takes_known_paths_then_the_path(self):
        paths = self.found("linux", {}, installed=lambda p: p == "/opt/microsoft/msedge/msedge",
                           on_path=("brave-browser", "chromium"))
        self.assertEqual(paths, ["/opt/microsoft/msedge/msedge", "/bin/chromium", "/bin/brave-browser"])

    def test_a_chosen_browser_replaces_the_search_and_none_turns_it_off(self):
        which = {"/x/browser": "/x/browser"}.get
        for chosen, env, expected in (("/x/browser", {}, ["/x/browser"]),
                                      (None, {"KINGS_CAREER_BROWSER": "/x/browser"}, ["/x/browser"]),
                                      (None, {"KINGS_CAREER_BROWSER": "none"}, [])):
            got = cv_build.find_browsers(chosen, "linux", env, exists=lambda p: True, which=which)
            self.assertEqual(got, expected)
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(cv_build.find_browsers("/missing", "linux", {}, which=which), [])
        self.assertIn("/missing", errors.getvalue())


class Command(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def file(self, name, content):
        path = self.tmp / name
        path.write_text(content, encoding="utf-8")
        return str(path)

    def run_build(self, *args, browser="none", source=EXAMPLE):
        out, errors = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"KINGS_CAREER_BROWSER": browser}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(errors):
            code = cv_build.main(["--from", self.file("texts.md", source), "--out", str(self.tmp / "out"), *args])
        return code, out.getvalue() + errors.getvalue()

    def written(self):
        return sorted(p.name for p in (self.tmp / "out").glob("*"))

    def fake_browser(self, name, body):
        path = self.tmp / name
        path.write_text(f"#!{sys.executable}\nimport sys\n"
                        "target = next(a.split('=', 1)[1] for a in sys.argv if a.startswith('--print-to-pdf='))\n"
                        + body, encoding="utf-8")
        path.chmod(0o755)
        return str(path)

    def test_no_browser_keeps_the_html_says_how_to_save_and_exits_3(self):
        code, output = self.run_build()
        self.assertEqual(code, cv_build.NO_BROWSER)
        self.assertIn("Save as PDF", output)
        self.assertEqual(self.written(), ["Jane_Doe_CV-en.html", "Jane_Doe_CV-pt-BR.html"])

    def test_one_language_and_an_output_name(self):
        self.run_build("--lang", "pt", "--name", "Jane Doe/Acme")
        self.assertEqual(self.written(), ["Jane_Doe_Acme-pt-BR.html"])
        code, output = self.run_build("--lang", "de")
        self.assertEqual(code, 1)
        self.assertIn("en, pt-BR", output)

    def test_a_custom_template_and_one_without_sections(self):
        template = self.file("mine.html", "<!-- {{sections}} goes below --><title>{{name}}</title>{{sections}}")
        self.run_build("--lang", "en", "--template", template)
        document = (self.tmp / "out" / "Jane_Doe_CV-en.html").read_text(encoding="utf-8")
        self.assertTrue(document.startswith("<title>Jane Doe</title><h2>Summary</h2>"))
        code, output = self.run_build("--template", self.file("bad.html", "<body></body>"))
        self.assertEqual(code, 1)
        self.assertIn("{{sections}}", output)

    def test_compact_with_a_template_that_has_no_place_for_it_says_so(self):
        template = self.file("mine.html", "{{sections}}")
        self.assertIn("changes nothing", self.run_build("--compact", "--template", template)[1])

    def test_texts_with_nothing_written_are_an_error(self):
        code, output = self.run_build(source="## Header\n\n### en\n\n- **Name:**\n")
        self.assertEqual(code, 1)
        self.assertIn("no text found", output)

    def test_a_notion_page_is_saved_next_to_the_cv(self):
        with mock.patch.object(cv_build, "read_page", return_value=notion(EXAMPLE)), \
                mock.patch.dict(os.environ, {"KINGS_CAREER_BROWSER": "none"}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = cv_build.main(["--page", "page-id", "--out", str(self.tmp / "out")])
        self.assertEqual(code, cv_build.NO_BROWSER)
        self.assertIn("cv-page.md", self.written())

    @unittest.skipIf(os.name == "nt", "the stand-in browser is a script with a shebang")
    def test_the_next_browser_is_tried_when_one_fails(self):
        broken = self.fake_browser("broken", "sys.exit(1)\n")
        works = self.fake_browser("works", "open(target, 'wb').write(b'<< /Type /Page >>\\n' * 3 + b'%%EOF\\n')\n")
        with mock.patch.object(cv_build, "find_browsers", return_value=[broken, works]):
            code, output = self.run_build()
        self.assertEqual(code, 0, output)
        self.assertEqual(output.count("did not print"), 1)  # the one that worked is used for the next language
        self.assertIn("3 pages", output)
        self.assertIn("should fit in 2", output)
        self.assertIn("try --compact", output)
        with mock.patch.object(cv_build, "find_browsers", return_value=[works]):
            self.assertNotIn("try --compact", self.run_build("--compact")[1])

    @unittest.skipIf(os.name == "nt", "the stand-in browser is a script with a shebang")
    def test_every_browser_failing_exits_4_keeps_the_old_pdf_and_names_it(self):
        (self.tmp / "out").mkdir()
        (self.tmp / "out" / "Jane_Doe_CV-en.pdf").write_bytes(b"old %%EOF")
        code, output = self.run_build("--lang", "en", browser=self.fake_browser("broken", "sys.exit(1)\n"))
        self.assertEqual(code, cv_build.PRINT_FAILED)
        self.assertEqual(self.written(), ["Jane_Doe_CV-en.html", "Jane_Doe_CV-en.pdf"])
        self.assertEqual((self.tmp / "out" / "Jane_Doe_CV-en.pdf").read_bytes(), b"old %%EOF")
        self.assertIn("Save as PDF", output)
        self.assertIn("from an earlier run", output)

    @unittest.skipIf(os.name == "nt", "the stand-in browser is a script with a shebang")
    def test_a_browser_that_never_exits_is_stopped(self):
        hangs = self.fake_browser("hangs", "import time\ntime.sleep(60)\n")
        page = Path(self.file("p.html", "x"))
        self.assertFalse(cv_build.print_pdf(hangs, page, self.tmp / "p.pdf", timeout=1))


@unittest.skipUnless(cv_build.find_browsers() and shutil.which("pdftotext") and shutil.which("pdfinfo"),
                     "needs a browser and poppler")
class RealPrint(unittest.TestCase):
    def test_the_example_prints_on_one_page_and_passes_the_parser_check(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        source = tmp / "texts.md"
        source.write_text(EXAMPLE, encoding="utf-8")
        for options in ([], ["--education-first"]):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cv_build.main(["--from", str(source), "--out", str(tmp), *options]), 0)
            for lang in ("en", "pt-BR"):
                pdf = str(tmp / f"Jane_Doe_CV-{lang}.pdf")
                report = cv_match.ats(pdf, cv_match.read_text(pdf), None, 1)
                self.assertEqual(report["problems"], [], (lang, options))


class ParserCheckHeadings(unittest.TestCase):
    CONTACT = "Jane Doe\njane.doe@example.com (11) 90000-0000 linkedin.com/in/example\n"
    LIST = ["Summary", "Skills", "Experience", "Education"]

    def problems(self, body, headings=None):
        with mock.patch.object(cv_match, "pages", return_value=1):
            return cv_match.ats("x.pdf", self.CONTACT + body, headings, 2)["problems"]

    def test_the_default_takes_capitals_portuguese_titles_and_early_education(self):
        self.assertEqual(self.problems("RESUMO\nHABILIDADES\nEXPERIÊNCIA PROFISSIONAL\nEDUCAÇÃO\n"), [])
        self.assertEqual(self.problems("SUMMARY\nEDUCATION\nSKILLS\nEXPERIENCE\n"), [])

    def test_a_wrapped_line_in_lower_case_is_not_a_heading(self):
        self.assertEqual(self.problems("Summary\nNurse with 8 years of\nexperience\nSkills\nExperience\nEducation\n"), [])
        self.assertIn("Skills", self.problems("Summary\nNurse with\nskills\nExperience\nEducation\n")[0])

    def test_a_profile_list_and_a_missing_summary_are_reported_as_before(self):
        for headings in (self.LIST, None):
            self.assertIn("Summary", self.problems("Skills\nExperience\nEducation\n", headings)[0])
        self.assertIn("headings come out of order",
                      self.problems("Summary\nEducation\nSkills\nExperience\n", self.LIST))
        self.assertIn("Skills", self.problems("Summary\nHabilidades\nExperience\nEducation\n", self.LIST)[0])

    def test_the_template_vocabulary_leaves_the_headings_to_the_default(self):
        self.assertNotIn("headings", cv_match.load_vocabulary(str(ROOT / "profile-template/cv-vocabulary.json")))


def entries(body, heading="Experience"):
    return f"## Header\n\n### en\n\n- **Name:** Jane Doe\n\n## {heading}\n\n### en\n\n{body}\n"


def noisy(text, lang="en"):
    """(HTML after the header, warnings) of one language."""
    errors = io.StringIO()
    with contextlib.redirect_stderr(errors):
        document = cv_build.render(cv_build.parse(text), lang, TEMPLATE)[0]
    return document.split("</header>")[1], errors.getvalue()


def tab(body, icon=FLAGS["en"], heading="Experience", title=None):
    named = f' title="{title}"' if title else ""
    lines = "\n".join("\t\t" + line for line in body.split("\n"))
    return f'## {heading}\n<tabs>\n\t<tab icon="{icon}"{named}>\n{lines}\n\t</tab>\n</tabs>\n'


class NothingLostInSilence(unittest.TestCase):
    """H1: what the format does not read is printed or reported."""

    def test_every_part_of_a_dates_line_is_printed(self):
        document, warnings = noisy(entries("Mar 2020 – 2022 | Porto | Full time | on-site\nNurse — Hospital A"))
        self.assertIn("Porto (on-site) · Full time", document)
        document, _ = noisy(entries("2020 | github.com/a/b | example.com\nLibrary", "Projects"))
        self.assertIn(">github.com/a/b</a> · <a", document)
        self.assertEqual(warnings, "")

    def test_pipes_without_a_date_are_plain_text(self):
        document, _ = noisy(entries("English (C1) | Spanish (B2)", "Languages"))
        self.assertIn("<p>English (C1) | Spanish (B2)</p>", document)

    def test_an_empty_label_stays_when_bullets_follow_it(self):
        document, _ = noisy(entries("2020 | Porto\nNurse — A\n**Achievements:**\n- did A\n- **Tools:**\n  - Excel\n"
                                    "- **Other:**"))
        self.assertIn("<b>Achievements:</b>", document)
        self.assertIn("<li><b>Tools:</b></li>\n<li>Excel</li>", document)
        self.assertNotIn("Other", document)

    def test_text_in_no_language_is_reported_with_its_block_and_count(self):
        text = entries("2020 | Porto\nNurse — A") + ("\n## Certifications\n- BLS\n- ACLS\n\n## Skills\n### Notes\n- a\n"
                                                      "\n# Experience\n### en\nNurse — B\n")
        document, warnings = noisy(text)
        self.assertNotIn("BLS", document)
        self.assertIn("'Certifications': 2 lines left out", warnings)
        self.assertIn("'Skills': 2 lines left out of the CV, under '### Notes'", warnings)
        self.assertIn("'Experience': 2 lines left out of the CV, under a `# ` heading", warnings)

    def test_a_language_name_is_a_language_and_two_parts_of_one_are_refused(self):
        self.assertIn("Triage", noisy(entries("x").replace("### en\n\nx", "### English\n\nTriage"))[0])
        with self.assertRaisesRegex(cv_build.CVError, "two `### en` parts"):
            noisy(entries("a\n\n### en\n\nb"))

    def test_notion_text_the_tab_does_not_read_is_reported(self):
        page = tab("EN\n<synced_block url=\"u\">\n\t2020 \\| Porto\n\tNurse — A\n</synced_block>\n- added below")
        page += tab("EN\n### Hospital A\n- x\n<details>\n<summary>More</summary>\n\t- hidden\n</details>", heading="Projects")
        page += "## Skills\nA loose line\n"
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            cv_build.parse(page)
        for message in ("'Experience': 1 line left out of the CV, written in a tab beside its synced block",
                        "'Projects': 1 line left out of the CV, a heading inside a tab",
                        "'Projects': 1 line left out of the CV, in a toggle or callout inside a tab",
                        "'Skills': 1 line left out of the CV, outside a language tab"):
            self.assertIn(message, errors.getvalue())

    def test_only_a_language_name_is_skipped_as_the_tab_name(self):
        document = render(tab("2014 – 2018\nBSc — Uni", heading="Education"))
        self.assertIn("2014 – 2018", document)
        self.assertIn("<p>Nurse</p>", render(tab("Nurse", heading="Summary")))
        self.assertNotIn("English", render(tab("English\nNurse", heading="Summary")))

    def test_a_line_that_does_not_reach_the_cv_is_listed_and_exits_5(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "texts.md").write_text(EXAMPLE, encoding="utf-8")
        (tmp / "t.html").write_text("<head></head>{{heading}}{{sections}}", encoding="utf-8")  # no contact
        errors = io.StringIO()
        with mock.patch.dict(os.environ, {"KINGS_CAREER_BROWSER": "none"}), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(errors):
            code = cv_build.main(["--from", str(tmp / "texts.md"), "--out", str(tmp), "--template", str(tmp / "t.html")])
        self.assertEqual(code, cv_build.LOST_TEXT)
        self.assertIn("jane.doe@example.com", errors.getvalue())
        for lang in ("en", "pt-BR"):
            blocks = cv_build.parse(EXAMPLE)
            document = cv_build.render(blocks, lang, TEMPLATE)[0]
            self.assertEqual(cv_build.missing_lines(blocks, lang, document), [])

    def test_a_table_is_told_to_become_bullets(self):
        for text in (entries("| Cert | Year |", "Certifications"), tab("<table>", heading="Certifications")):
            with self.assertRaisesRegex(cv_build.CVError, "write it as bullets"):
                cv_build.parse(text)


class JobsStayApart(unittest.TestCase):
    """H2 and M8."""

    def two_jobs(self, body):
        document, warnings = noisy(entries(body))
        self.assertEqual(document.count('<div class="job">'), 2, document)
        self.assertIn("<b>Clinic B</b>", document)
        self.assertEqual(warnings, "")

    def test_title_before_dates(self):
        self.two_jobs("Nurse — Hospital A\n2020 – 2022 | Porto\n- did A\n\nCarer — Clinic B\n2018 – 2020 | Braga\n- did B")

    def test_dates_alone(self):
        self.two_jobs("2020 – 2022\nNurse — Hospital A\n- did A\n\nmar/2018 – atual\nCarer — Clinic B\n- did B")

    def test_an_indented_block_does_not_fold_into_the_bullet_above(self):
        self.two_jobs("      2020 – 2022 | Porto\n      Nurse — Hospital A\n      - did A\n\n"
                      "      2018 – 2020 | Braga\n      Carer — Clinic B\n      - did B")

    def test_a_title_after_bullets_and_a_job_without_a_title_are_warned(self):
        _, warnings = noisy(entries("2020 | Porto\nNurse — A\n- x\nCarer — Clinic B\n- y"))
        self.assertIn("after bullets", warnings)
        self.assertIn("Carer — Clinic B", warnings)
        _, warnings = noisy(entries("Nurse | Hospital A | 2019 – 2022\n- x"))
        self.assertIn("no `Role — Company` line", warnings)

    def test_a_dates_line_in_a_shape_that_is_not_read_is_warned(self):
        for body in ("Jan 2020 – Present · 2 yrs | Porto\nNurse — A", "Nurse — A\n1st semester of 2020 | Porto\n- x"):
            _, warnings = noisy(entries(body))
            self.assertIn("not read as a dates line", warnings, body)

    def test_a_sentence_with_a_year_is_not_a_dates_line(self):
        document, _ = noisy(entries("Built a dashboard in 2019 for the ward.\nUsed by 40 nurses every day.", "Projects"))
        self.assertIn("<p>Built a dashboard in 2019 for the ward.</p>\n<p>Used by", document)
        for line in ("Awards: best team 2021 | best ward 2022", "Won the 2019 prize", "Agency — 2020 | Lisbon"):
            self.assertFalse(cv_build.is_dates_line(line), line)
        for line in ("2020", "jun 2026 – out 2026 | X", "03/2020 - 05/2021", "since March 2020",
                     "Setembro de 2020 — atual", "2014 – 2017 (3 years)"):
            self.assertTrue(cv_build.is_dates_line(line), line)


class DateShapes(unittest.TestCase):
    def test_dates_are_known_by_their_shape_in_any_language(self):
        for part in ("2019 – heute", "2019 – aujourd’hui", "enero de 2019 – actualidad", "2020 – ongoing",
                     "2020 – até o momento", "Jan – Mar 2020", "15 March 2019 – 2 May 2020",
                     "01/02/2019 – 03/04/2020", "2019/2020", "2019-21", "2019 -- 2021", "March 15, 2019 – May 2020",
                     "2019-03 – 2020-05", "2020 to date", "Mar 2019 bis Mai 2020", "Summer 2020", "Expected 2027",
                     "March 2020-present", "15 de março de 2019"):
            self.assertTrue(cv_build.date_shape(part), part)
            document, warnings = noisy(entries(f"{part} | Porto\nNurse — Hospital A\n- did A"))
            self.assertIn('<b>Hospital A</b></span><span class="right">Porto</span>', document, part)
            self.assertEqual(warnings, "", part)

    def test_names_and_sentences_with_a_year_are_not_dates(self):
        for part in ("Agency — 2020", "Agency -- 2020", "Promoted to Lead 2021", "Promoted in 2021",
                     "Employee of 2021", "Night shift – ward 2019", "BLS — Heart Association, 2024",
                     "Nurse — Hospital A, 2019 – 2021", "github.com/2019", "19/03 – 20/05"):
            self.assertEqual(cv_build.date_shape(part), "", part)

    def test_two_hyphens_join_dates_before_they_split_a_title(self):
        text = entries("2019 -- 2021 | Porto\nNurse — Hospital A\n- did A")
        document = render(text)
        self.assertIn('<b>Hospital A</b></span><span class="right">Porto</span>', document)
        self.assertIn('<span>Nurse</span><span class="right">2019 – 2021</span>', document)
        self.assertEqual(cv_build.missing_lines(cv_build.parse(text), "en", document), [])

    def test_a_template_with_upper_case_tags_is_read_the_same(self):
        blocks = cv_build.parse(SMALL)
        page = render(SMALL)
        bold = page.replace("losses by 20%", "los<B>ses</B> by <B>20%</B>")
        self.assertNotEqual(bold, page)
        self.assertEqual(cv_build.missing_lines(blocks, "en", bold), [])
        for tag in ("script", "SCRIPT", "Style"):
            for end in (tag, tag + " ", tag + "\n data-x"):
                hidden = page.replace("Cut stock losses by 20%", "") + f"<{tag}>Cut stock losses by 20%.</{end}>"
                with self.subTest(tag=tag, end=end):
                    self.assertEqual(len(cv_build.missing_lines(blocks, "en", hidden)), 1)

    def test_the_base_address_goes_where_the_head_starts(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.html"
            for start, rest in (("<HTML><HEAD>", "</HEAD><header></header>"), ("<!doctype html><html lang=en>", "<header></header>"),
                                ("<!DOCTYPE html>", "<title>x</title><header></header>")):
                path.write_text(f"<!-- <head> --> {start}{rest}{{{{sections}}}}", encoding="utf-8")
                with self.subTest(start=start):
                    self.assertTrue(cv_build.read_template(path).strip().startswith(f"{start}<base href="))

    def test_a_title_on_the_dates_line_is_the_title(self):
        body = "Recruiter — Example Agency | 2019 – 2021\nResponsible for hiring in three countries\n- Filled 40 roles"
        document, warnings = noisy(entries(body))
        self.assertIn("<b>Example Agency</b>", document)
        self.assertIn('<span>Recruiter</span><span class="right">2019 – 2021</span>', document)
        self.assertIn("<p>Responsible for hiring in three countries</p>", document)
        self.assertEqual(warnings, "")

    def test_a_name_with_a_year_is_not_an_entry_of_its_own_title_or_a_project_date(self):
        document, warnings = noisy(entries("BLS 2024\nACLS 2023", "Certifications"))
        self.assertIn("<p>BLS 2024</p>\n<p>ACLS 2023</p>", document)
        self.assertEqual(warnings, "")
        document, warnings = noisy(entries("Hackathon 2021\n- won\nExpo 2020 app\n- built it", "Projects"))
        for name in ("Hackathon 2021", "Expo 2020 app"):
            self.assertIn(f"<b>{name}</b>", document)
        self.assertEqual(warnings, "")
        for body in ("2020 – 2022\nRed Cross", "2020 | Porto\nRed Cross", "Volunteer — Red Cross\n2020"):
            self.assertIn('class="job"', render(entries(body, "Volunteering")), body)
        self.assertIn('<span class="right">March 2020</span>',
                      render(entries("Web — Shop\nMarch 2020\n- x", "Projects")))


class LeftOutFails(Command):
    """Exit 5 for what an unattended run must not send. Inherits the helpers of Command, not its tests."""

    def test_lines_left_out_fail_the_build_and_the_first_is_quoted(self):
        head = "## Header\n### en\n- **Name:** Jane Doe\n"
        cases = [head + "## Skills\n- loose one\n- loose two\n### en\n- kept\n",
                 head.replace("## Header", "### en\n## Header") + "## Skills\n### en\n- kept\n",
                 tab("- kept", heading="Header").replace("- kept", "- **Name:** Jane Doe")
                 + "\n## Skills\n- loose one\n"]
        for source, quoted in zip(cases, ("the first: - loose one", "'### en' comes before", "the first: - loose one")):
            code, output = self.run_build(source=source)
            self.assertEqual(code, cv_build.LOST_TEXT, output)
            self.assertIn(quoted, output.split("error:")[1])
        # A note beside a tab that does have text is only warned about.
        beside = tab("- kept", heading="Header").replace("- kept", "- **Name:** Jane Doe") + "A loose line\n"
        code, output = self.run_build(source=beside)
        self.assertEqual(code, cv_build.NO_BROWSER, output)
        self.assertIn("outside a language tab", output)

    def test_a_title_line_alone_leaves_the_block_empty(self):
        text = entries("**Title:** Work history") + "\n## Skills\n\n### en\n\n- a\n"
        code, output = self.run_build(source=text)
        self.assertEqual(code, cv_build.NO_BROWSER, output)
        self.assertNotIn("Work history", render(text))
        other = entries("**Title:** Work history") + "\n### pt-BR\n\nTexto\n"
        self.assertEqual(cv_build.languages(cv_build.parse(other)), ["en", "pt-BR"])
        self.assertIn("'Experience' has no en text", noisy(other)[1])


class Markup(unittest.TestCase):
    """H4."""

    def test_bold_or_a_link_around_a_title_or_dates_line_is_removed(self):
        document, warnings = noisy(entries("**2020 – 2022 | Porto**\n[Nurse — Hospital A](https://example.com/a)"))
        self.assertIn('<b>Hospital A</b></span><span class="right">Porto</span>', document)
        self.assertNotIn("**", document)
        self.assertNotIn("](", document)
        self.assertIn("link around", warnings)

    def test_marks_are_drawn_or_removed_and_comments_and_rules_dropped(self):
        body = "- *Led* ~~x~~ `code` __b__ ***bi*** 5 * 3 * 2 **a [l](https://e.com) b**\n---\n<!-- note -->\n• dot"
        for text in (entries(body, "Skills"), tab(body, heading="Skills")):
            document = render(text)
            self.assertIn('<li><i>Led</i> x code <b>b</b> <b><i>bi</i></b> 5 * 3 * 2 <b>a <a href="https://e.com">l</a> b</b></li>', document)
            self.assertIn("<li>dot</li>", document)
            self.assertNotIn("note", document)
            self.assertNotIn("---", document.split("</header>")[-1])

    def test_tables_and_tags_stop_the_build_with_the_block_and_line(self):
        for body in ("| Cert | Year |\n|---|---|", "<u>u</u>", "See <page url=\"x\">Sub</page>", "#### Hospital"):
            with self.assertRaisesRegex(cv_build.CVError, "'Certifications'"):
                cv_build.parse(entries(body, "Certifications"))
        for body in ('<table header-row="true">', '<mention-date start="2020-01-01"/> since', "<page url=\"x\">S</page>"):
            with self.assertRaisesRegex(cv_build.CVError, "'Certifications'"):
                cv_build.parse(tab(body, heading="Certifications"))
        self.assertIn("List&lt;String&gt; and &lt;b&gt;", render(entries("List<String> and \\<b\\>", "Summary")))


class Console(unittest.TestCase):
    """H5."""

    def test_help_and_messages_survive_a_code_page_that_lacks_the_characters(self):
        for argv in (["--help"], ["--from", "Łukasz → —.md"]):
            run = subprocess.run([sys.executable, str(ROOT / "skills/ats-apply/scripts/cv_build.py"), *argv],
                                 capture_output=True, env=dict(os.environ, PYTHONIOENCODING="ascii"), timeout=60)
            self.assertNotIn(b"Traceback", run.stderr)
            self.assertIn("→".encode(), run.stdout + run.stderr)


class Safety(Command):
    """M1, M2 and the low items. Inherits the helpers of Command, not its tests."""

    def test_a_print_goes_to_a_temporary_name_and_an_os_error_is_a_message(self):
        (self.tmp / "out").mkdir()
        (self.tmp / "out" / "Jane_Doe_CV-en.pdf").write_bytes(b"old %%EOF")
        partial = self.fake_browser("partial", "open(target, 'wb').write(b'half')\n")
        self.run_build("--lang", "en", browser=partial)
        self.assertEqual(self.written(), ["Jane_Doe_CV-en.html", "Jane_Doe_CV-en.pdf"])
        code, output = self.run_build("--out", self.file("a-file", ""))
        self.assertEqual(code, 1)
        self.assertIn("error:", output)

    def test_an_edited_page_copy_is_backed_up_and_a_new_address_alone_is_not_an_edit(self):
        out = self.tmp / "out"
        out.mkdir()
        page = tab("EN\n<synced_block url=\"https://example.com/1\">\n\tNurse\n</synced_block>", heading="Summary")
        cv_build.save_page(out, page)
        cv_build.save_page(out, page.replace("example.com/1", "example.com/2"))
        self.assertEqual(self.written(), ["cv-page.md"])
        (out / "cv-page.md").write_text(page.replace("Nurse", "Edited"), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            cv_build.save_page(out, page)
        self.assertIn("Edited", (out / "cv-page.bak.md").read_text(encoding="utf-8"))
        self.assertIn("Nurse", (out / "cv-page.md").read_text(encoding="utf-8"))

    def test_a_missing_name_writes_nothing(self):
        code, output = self.run_build(source=entries("Nurse", "Summary").replace("- **Name:** Jane Doe", "- **City:** X"))
        self.assertEqual(code, 1)
        self.assertIn("no name", output)
        self.assertEqual(self.written(), [])

    def test_a_custom_template_finds_its_own_files(self):
        (self.tmp / "mine").mkdir()
        template = self.file("mine/t.html", "<head></head>{{heading}}{{headline}}{{contact}}{{sections}}")
        self.run_build("--lang", "en", "--template", template)
        document = (self.tmp / "out" / "Jane_Doe_CV-en.html").read_text(encoding="utf-8")
        self.assertIn(f'<head><base href="{(self.tmp / "mine").resolve().as_uri()}/">', document)
        self.assertNotIn("<base", render(EXAMPLE))

    def test_the_time_limits_stay_under_100_seconds(self):
        self.assertLess(cv_build.TOTAL_TIMEOUT + 5, 100)
        self.assertLess(cv_build.PAGE_TIMEOUT, cv_build.TOTAL_TIMEOUT)
        with mock.patch.object(cv_build, "TOTAL_TIMEOUT", 0):
            self.assertIn("out of time", self.run_build(browser=sys.executable)[1])

    @unittest.skipIf(os.name == "nt", "signals and process groups")
    def test_a_killed_run_stops_its_browser(self):
        marker = self.tmp / "pid"
        hangs = self.fake_browser("hangs", f"import os, time\nopen({str(marker)!r}, 'w').write(str(os.getpid()))\n"
                                           "time.sleep(60)\n")
        run = subprocess.Popen([sys.executable, "-I", str(ROOT / "skills/ats-apply/scripts/cv_build.py"), "--from",
                                self.file("texts.md", EXAMPLE), "--out", str(self.tmp / "out"), "--browser", hangs],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 30
        while not (marker.exists() and marker.read_text()) and time.monotonic() < deadline:
            time.sleep(0.1)
        run.terminate()
        run.wait(timeout=30)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(marker.read_text()), 0)


for name in [n for n in vars(Command) if n.startswith("test_")]:
    setattr(Safety, name, None)
    setattr(LeftOutFails, name, None)


class TabLanguages(unittest.TestCase):
    """M3 and M4."""

    def test_two_tabs_of_one_language_are_refused(self):
        page = tab("US\nAmerican", heading="Summary") + ""
        page = page.replace("</tabs>", f'\t<tab icon="{FLAGS["en"]}">\n\t\tUK\n\t\tBritish\n\t</tab>\n</tabs>')
        with self.assertRaisesRegex(cv_build.CVError, "two tabs"):
            cv_build.parse(page)

    def test_the_title_names_the_language_else_the_flag(self):
        def flag(code):
            return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in code)

        for icon, title, body, expected in ((flag("BR"), None, "PT\nx", "pt-BR"), (flag("US"), "Español", "x", "es"),
                                            (flag("ES"), None, "English\nx", "en"), (flag("IN"), None, "x", "en"),
                                            ("note", "Português (Brasil)", "x", "pt")):
            blocks = cv_build.parse(tab(body, icon, "Summary", title))
            self.assertEqual(list(blocks[0][1]), [expected], (icon, title, body))
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(list(cv_build.parse(tab("x", flag("XK"), "Summary"))[0][1]), ["xk"])
        self.assertIn("not a known language", errors.getvalue())


class TitlesAndLabels(unittest.TestCase):
    """M5, M6 and M7."""

    def test_titles_match_whole_or_before_an_arrow(self):
        expected = {"Professional summary": "summary", "Work history": "experience", "Work experience": "experience",
                    "Experiência Profissional": "experience", "Histórico profissional": "experience",
                    "Resumo profissional": "summary", "Exp → Acme": "experience", "Educação → Uni": "education",
                    "Experience as a volunteer": "extra", "Academic publications": "extra",
                    "Formação complementar": "extra", "Expertise": "skills", "Profile links": "extra"}
        self.assertEqual({title: cv_build.section_kind(title) for title in expected}, expected)

    def test_a_header_label_is_kept_unless_the_value_speaks_for_itself(self):
        text = ("## Header\n### en\n- **Name:** Jane\n- **City:** Porto\n- **Phone:** 123\n- **Licence:** RN 1\n"
                "- **Portfolio:** https://example.com\n- **Page:** example.com/me\n")
        self.assertIn('<p class="contact">Porto | 123 | Licence: RN 1 | <a href="https://example.com">example.com</a> | '
                      '<a href="https://example.com/me">example.com/me</a></p>', render(text))

    def test_long_values_wrap_and_the_right_side_has_a_limit(self):
        self.assertIn("overflow-wrap:break-word", TEMPLATE)
        self.assertRegex(TEMPLATE, r"\.line \.right\{[^}]*max-width:\d+%")


if __name__ == "__main__":
    unittest.main()
