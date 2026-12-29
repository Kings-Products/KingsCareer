"""cv_build.py: the two text formats, what is left out, escaping, the template and the browser that prints."""
import contextlib
import importlib.util
import io
import os
import re
import shutil
import sys
import tempfile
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
        text = SMALL.replace("Excel, SAP", 'Excel <script>alert("x")</script> & {{name}} \\*not bold\\*')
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
    def test_every_browser_failing_exits_4_and_drops_a_stale_pdf(self):
        (self.tmp / "out").mkdir()
        (self.tmp / "out" / "Jane_Doe_CV-en.pdf").write_bytes(b"old %%EOF")
        code, output = self.run_build("--lang", "en", browser=self.fake_browser("broken", "sys.exit(1)\n"))
        self.assertEqual(code, cv_build.PRINT_FAILED)
        self.assertEqual(self.written(), ["Jane_Doe_CV-en.html"])
        self.assertIn("Save as PDF", output)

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
                report = cv_match.ats(pdf, cv_match.read_text(pdf), cv_match.HEADINGS, 1)
                self.assertEqual(report["problems"], [], (lang, options))


class ParserCheckHeadings(unittest.TestCase):
    CONTACT = "Jane Doe\njane.doe@example.com (11) 90000-0000 linkedin.com/in/example\n"

    def problems(self, body, headings=None):
        with mock.patch.object(cv_match, "pages", return_value=1):
            return cv_match.ats("x.pdf", self.CONTACT + body, headings or cv_match.HEADINGS, 2)["problems"]

    def test_printed_capitals_portuguese_titles_no_summary_and_early_education_pass(self):
        self.assertEqual(self.problems("HABILIDADES\nEXPERIÊNCIA PROFISSIONAL\nEDUCAÇÃO\n"), [])
        self.assertEqual(self.problems("SUMMARY\nEDUCATION\nSKILLS\nEXPERIENCE\n"), [])

    def test_a_jumbled_or_missing_heading_is_still_reported(self):
        self.assertIn("headings come out of order", self.problems("Experience\nSkills\nEducation\n"))
        self.assertIn("Education", self.problems("Skills\nExperience\n")[0])
        self.assertIn("Summary", self.problems("Skills\n", headings=["Summary", "Skills"])[0])


if __name__ == "__main__":
    unittest.main()
