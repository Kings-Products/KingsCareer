"""The employers of a sweep's cards as source leads: what is left out, the lead file's shape and the ledger."""
import contextlib
import datetime
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("company_leads",
                                              ROOT / "skills" / "source-check" / "scripts" / "company_leads.py")
company_leads = importlib.util.module_from_spec(spec)
spec.loader.exec_module(company_leads)

PAGE = """# Job sources

| Source | URL | How |
|---|---|---|
| [Quorvexaline](https://quorvexaline.example.com/jobs) | | |
| Acme (Greenhouse) | https://job-boards.greenhouse.io/acme | |
| Mirrowfen / Tazzlewick | https://mirrowfen.example.com/careers | |
| Plovergate Sistemas S.A. | https://jobs.lever.co/brindlecask | |
"""


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cards, self.queue = self.root / "cards", self.root / "queue"
        self.cards.mkdir()
        self.sources = self.root / "sources.md"
        self.sources.write_text(PAGE, encoding="utf-8")
        self.n = 0

    def card(self, company=None, **fields):
        self.n += 1
        if company is not None:
            fields["empresa"] = company
        fields.setdefault("source", "Example Jobs")
        (self.cards / f"{self.n:03}.json").write_text(json.dumps(fields, ensure_ascii=False), encoding="utf-8")

    def run_leads(self, **options):
        with contextlib.redirect_stderr(io.StringIO()):
            leads, counts = company_leads.run([self.cards], self.queue, self.sources, **options)
        return [lead["name"] for lead in leads], {k: v for k, v in counts.items() if v}

    def files(self):
        return sorted(p.name for p in self.queue.glob("*.json"))


class Leads(Case):
    def test_a_new_company_becomes_a_lead_in_the_queue_format(self):
        self.card("Zorvanta Ltd", link="https://jobs.ashbyhq.com/zorvanta/123", website="https://zorvanta.example.com")
        self.assertEqual(self.run_leads(), (["Zorvanta Ltd"], {}))
        lead = json.loads((self.queue / "zorvanta-ltd.json").read_text())
        self.assertEqual(sorted(lead), sorted(["name", "website", "careers_url", "linkedin", "tried", "queued",
                                               "attempts"]))
        self.assertEqual(lead["careers_url"], "https://jobs.ashbyhq.com/zorvanta")
        self.assertEqual(lead["website"], "https://zorvanta.example.com")
        self.assertEqual(lead["attempts"], 0)
        self.assertRegex(lead["queued"], r"^\d{4}-\d{2}-\d{2} by job-sweep$")

    def test_the_company_comes_from_either_key_or_the_title(self):
        self.card(company="Zorvanta")
        self.card(company_placeholder=1, title="Quillomar → iOS Developer")
        (self.cards / "en.json").write_text(json.dumps({"company": "Fennivar"}))
        self.assertEqual(self.run_leads()[0], ["Zorvanta", "Quillomar", "Fennivar"])

    def test_no_company_or_an_unknown_one_is_skipped(self):
        for name in ("", "Empresa não informada", "Company not disclosed", "Confidential", "Confidencial - SP",
                     "Stealth Startup", "Unknown", "N/A", "-", "http://example.com"):
            self.card(name)
        self.card(title="iOS Developer")
        self.assertEqual(self.run_leads(), ([], {"without a company": 11}))

    def test_the_sources_page_is_matched_by_the_whole_name(self):
        for name in ("Quorvexaline", "ACME Inc.", "Tazzlewick LLC", "plovergate sistemas"):
            self.card(name)
        for name in ("Quorvexa", "Acme Labs", "Aline"):
            self.card(name)
        names, counts = self.run_leads()
        self.assertEqual(names, ["Quorvexa", "Acme Labs", "Aline"])
        self.assertEqual(counts, {"on the sources page": 4})

    def test_a_board_or_site_already_on_the_page_is_skipped(self):
        self.card("Brindlecask", link="https://jobs.lever.co/brindlecask/abc")
        self.card("Mirrowfen Norte", website="https://mirrowfen.example.com")
        self.card("Wobblestern", link="https://jobs.lever.co/brindlecask/def")  # someone else's posting on that board
        self.assertEqual(self.run_leads()[0], ["Wobblestern"])

    def test_a_row_answers_to_names_not_to_places_or_generic_words(self):
        self.sources.write_text("| Source |\n|---|\n| Zorvanta - Field Marketing |\n| Quillomar / Brasil |\n"
                                "| Fennivar — Careers |\n| Drobbet - Norte Azul |\n", encoding="utf-8")
        for name in ("Zorvanta", "Quillomar", "Fennivar", "Drobbet", "Field Marketing", "Brasil", "Careers",
                     "Norte Azul"):
            self.card(name)
        self.assertEqual(self.run_leads(),
                         (["Field Marketing", "Brasil", "Careers", "Norte Azul"], {"on the sources page": 4}))

    def test_a_board_tenant_may_keep_the_legal_suffix(self):
        self.sources.write_text("| Source | URL |\n|---|---|\n| Zed Hiring | "
                                "https://jobs.smartrecruiters.com/ZQCompany |\n", encoding="utf-8")
        self.card("ZQ Company", link="https://jobs.smartrecruiters.com/ZQCompany/1")
        self.assertEqual(self.run_leads(), ([], {"on the sources page": 1}))

    def test_an_excluded_entry_that_is_only_a_legal_suffix_is_dropped(self):
        self.card("Zorvanta Ltd Norte")
        self.card("Quillomar")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            company_leads.main([str(self.cards), "--queue", str(self.queue), "--sources", str(self.sources),
                                "--exclude", "Quillomar, Ltd., S.A."])
        self.assertIn("1 excluded): Zorvanta Ltd Norte", out.getvalue())

    def test_job_boards_are_never_the_employer(self):
        for name in sorted(company_leads.BOARDS)[:2]:
            self.card(name)
        self.card("Example Jobs", aggregator=True)
        self.card("Listingnook", aggregator=True, via=["https://listingnook.example.com/1"])
        self.card("Quillomar", source="Quillomar")  # a company's own board
        self.assertEqual(self.run_leads(), (["Quillomar"], {"job boards": 4}))

    def test_duplicates_in_the_run_ignore_case_accents_and_legal_suffixes(self):
        self.card("Café Zorvanta Ltda")
        self.card("CAFE ZORVANTA", website="https://zorvanta.example.com")
        self.card("Cafe Zorvanta (staffing; client not informed)")
        self.card("Quillomar S/A | Quillomar Digital")
        self.card("Quillomar Digital")
        names, counts = self.run_leads()
        self.assertEqual(names, ["Café Zorvanta Ltda", "Quillomar S/A"])
        self.assertEqual(counts, {"duplicates": 3})
        self.assertEqual(json.loads((self.queue / "café-zorvanta-ltda.json").read_text())["website"],
                         "https://zorvanta.example.com")

    def test_a_shared_country_or_social_page_does_not_make_two_companies_one(self):
        self.card("Zorvanta | Brasil", website="https://instagram.com/zorvanta")
        self.card("Quillomar | Brasil", website="https://instagram.com/quillomar")
        self.assertEqual(self.run_leads()[0], ["Zorvanta", "Quillomar"])

    def test_non_latin_names_keep_their_own_key(self):
        names = ["株式会社ゾルバンタ", "ゾルバンダ", "Квиломар", "뭉게별랩", "زورفانتاستيشن"]
        for name in names:
            self.card(name)
        self.card("株式会社ゾルバンタ（ZORVANTA）")
        self.assertEqual(self.run_leads(), (names, {"duplicates": 1}))
        self.assertEqual(len(set(self.files())), 5)
        self.assertTrue(all(company_leads.key(n) for n in names))
        self.assertEqual(company_leads.key("株式会社"), "株式会社")
        self.assertEqual(company_leads.key("Co"), "co")

    def test_the_exclusion_list_covers_longer_names_by_whole_words(self):
        for name in ("Quillomar", "Quillomar Tecnologia", "Quillomarville"):
            self.card(name)
        self.assertEqual(self.run_leads(exclude=["quillomar"]), (["Quillomarville"], {"excluded": 2}))


class Queue(Case):
    def lead_file(self, folder, stem, name):
        (self.queue / folder).mkdir(parents=True, exist_ok=True)
        (self.queue / folder / f"{stem}.json").write_text(json.dumps({"name": name}))

    def test_waiting_failed_recorded_and_discarded_leads_are_not_queued_again(self):
        for folder, name in (("", "Zorvanta"), ("failed", "Quillomar"), ("results", "Fennivar"), ("discarded", "Drobbet")):
            self.lead_file(folder, name.lower(), name)
            self.card(name)
        self.assertEqual(self.run_leads(), ([], {"already queued": 4}))

    def test_a_company_checked_and_not_recorded_is_not_queued_again(self):
        self.card("Zorvanta")
        self.lead_file("", "by-hand", "Quillomar")
        self.card("Quillomar")
        self.assertEqual(self.run_leads()[0], ["Zorvanta"])
        for name in self.files():  # the queue run checked both and recorded neither
            (self.queue / name).unlink()
        self.assertEqual(self.run_leads(), ([], {"checked before": 2}))
        self.assertTrue((self.queue / "checked.tsv").is_file())
        self.assertNotIn("checked.tsv", self.files())

    def test_the_discovery_log_counts_as_checked_only_where_it_decided(self):
        log = self.root / "discovery"
        log.mkdir()
        rows = [("Zorvanta", "no-listing"), ("Quillomar", "new"), ("Fennivar", "site"), ("Drobbet", "needs-browser"),
                ("Mirrowfen Norte", "not-tech")]
        (log / "companies.tsv").write_text("company_id\tname\tstage\n" + "".join(
            f"{n.lower()}\t{n}\t{s}\n" for n, s in rows))
        for name, _ in rows:
            self.card(name)
        self.assertEqual(self.run_leads(discovery=log),
                         (["Quillomar", "Fennivar", "Drobbet"], {"checked before": 2}))

    def test_a_lead_another_caller_queued_is_remembered_once_the_queue_run_says_so(self):
        self.lead_file("", "by-hand", "Quillomar")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = company_leads.main(["checked", "--queue", str(self.queue), str(self.queue / "by-hand.json")])
        self.assertEqual((code, out.getvalue().strip()),
                         (0, "company leads: 1 added to checked.tsv, 1 lead file(s) read"))
        (self.queue / "by-hand.json").unlink()
        self.card("Quillomar")
        self.assertEqual(self.run_leads(), ([], {"checked before": 1}))

    def test_the_ledger_keeps_what_the_check_found_and_says_it_before_a_new_one(self):
        self.lead_file("", "zorvanta", "Zorvanta Ltd")
        (self.queue / "results").mkdir()
        (self.queue / "results" / "zorvanta.json").write_text(json.dumps(
            {"name": "Zorvanta", "verdict": "no-listing", "notes": "no careers page,\n\tno board"}))
        company_leads.checked(self.queue, [self.queue / "zorvanta.json"])
        company_leads.checked(self.queue, name="Quillomar", verdict="captcha", why="asks on every visit")
        company_leads.checked(self.queue, [self.queue / "zorvanta.json", self.queue / "gone.json"])
        today = datetime.date.today().isoformat()
        self.assertEqual(company_leads.seen(self.queue, ["ZORVANTA", "Quillomar Inc", "Fennivar"]), [
            f"ZORVANTA: {today} no-listing: no careers page, no board",
            f"Quillomar Inc: {today} captcha: asks on every visit", "Fennivar: not checked yet"])
        (self.queue / "results" / "zorvanta.json").unlink()
        company_leads.checked(self.queue, [self.queue / "zorvanta.json"])  # no finding never erases one
        self.assertIn("no-listing", company_leads.seen(self.queue, ["Zorvanta"])[0])

    def test_a_check_that_did_not_end_or_a_site_down_long_ago_is_tried_again(self):
        self.queue.mkdir()
        today = datetime.date.today().isoformat()
        rows = [("Zorvanta", "2020-01-01", "dead"), ("Quillomar", today, "dead"), ("Fennivar", today, "pending"),
                ("Drobbet", "2020-01-01", "no-listing"), ("Mirrowfen Norte", today, "needs-browser")]
        (self.queue / "checked.tsv").write_text("\t".join(company_leads.LEDGER_COLS) + "\n" + "".join(
            f"{company_leads.key(n)}\t{n}\t\t{day}\t{v}\t\n" for n, day, v in rows))
        for name, _, _ in rows:
            self.card(name)
        self.assertEqual(self.run_leads(), (["Zorvanta", "Fennivar", "Mirrowfen Norte"], {"checked before": 2}))

    def test_seen_prefers_the_company_itself_and_a_verdict_over_none(self):
        self.queue.mkdir()
        log = self.root / "discovery"
        log.mkdir()
        (log / "companies.tsv").write_text("company_id\tname\tstage\tnote\nf\tFennivar\tno-listing\tnothing\n")
        company_leads.checked(self.queue, name="Quillomar", verdict="login")
        company_leads.checked(self.queue, name="Zorvanta | Quillomar", verdict="dead")
        self.lead_file("", "fennivar", "Fennivar")
        company_leads.checked(self.queue, [self.queue / "fennivar.json"])
        said = company_leads.seen(self.queue, ["Quillomar", "Fennivar"], log)
        self.assertIn("login", said[0])
        self.assertIn("no-listing (discovery log): nothing", said[1])

    def test_rows_edited_by_hand_survive_a_lost_header(self):
        self.queue.mkdir()
        (self.queue / "checked.tsv").write_text("Zorvanta\t2026-01-01\nQuillomar\tQuillomar\t\t2026-01-01\tno-listing\tno page\n")
        company_leads.checked(self.queue, name="Fennivar", verdict="login")
        self.card("Zorvanta")
        self.card("Quillomar")
        self.assertEqual(self.run_leads(), ([], {"checked before": 2}))

    def test_a_rebuilt_ledger_keeps_what_was_found(self):
        self.queue.mkdir()
        (self.queue / "checked.tsv").write_text("zorvanta\tZorvanta\t2026-01-01\t2026-01-02\tno-site\tnothing found\n")
        self.assertEqual(company_leads.seen(self.queue, ["Zorvanta"]), ["Zorvanta: 2026-01-02 no-site: nothing found"])

    def test_a_ledger_without_its_header_is_rebuilt(self):
        self.queue.mkdir()
        (self.queue / "checked.tsv").write_text("zorvanta\tZorvanta\t2026-01-01\nQuillomar\n\n")
        self.card("Zorvanta")
        self.card("Quillomar")
        self.card("Fennivar")
        self.assertEqual(self.run_leads(), (["Fennivar"], {"checked before": 2}))
        self.assertTrue((self.queue / "checked.tsv").read_text().startswith("key\tname\tqueued_on\tchecked_on\tverdict\twhy\n"))
        self.assertEqual(self.run_leads(), ([], {"already queued": 1, "checked before": 2}))

    def test_unsafe_names_stay_inside_the_queue(self):
        for name in ("../../etc/passwd", "/abs/olute", "..\\..\\x", "progress-1", ".hidden", "x" * 400, "a\x00b\nc"):
            self.card(name, website="javascript:alert(1)", link="file:///etc/passwd")
        names, counts = self.run_leads()
        self.assertEqual(counts, {"without a company": 1})  # the 400 characters
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["cards", "queue", "sources.md"])
        files = self.files()
        self.assertEqual(len(files), len(names))
        for path in self.queue.glob("*.json"):
            self.assertNotRegex(path.name, r"[/\\]|^\.|^progress-\d\.json$")
            lead = json.loads(path.read_text())
            self.assertIsNone(lead["website"])
            self.assertIsNone(lead["careers_url"])
            self.assertNotRegex(lead["name"], r"[\x00-\x1f]")
        self.assertLess(len(company_leads.slug("é" * 300).encode()), 130)

    def test_a_file_of_another_lead_is_never_overwritten(self):
        self.lead_file("", "drobbet-co", "Other Company")
        self.card("Drobbet & Co")  # another key, the same file name
        self.run_leads()
        self.assertEqual(json.loads((self.queue / "drobbet-co.json").read_text()), {"name": "Other Company"})
        self.assertEqual(self.files(), ["drobbet-co-2.json", "drobbet-co.json"])

    def test_a_broken_card_does_not_stop_the_run(self):
        (self.cards / "bad.json").write_text("{")
        (self.cards / "list.json").write_text("[1]")
        self.card("Zorvanta", origin="?", via="?", link=7)
        self.assertEqual(self.run_leads()[0], ["Zorvanta"])


class Command(Case):
    def main(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = company_leads.main([str(self.cards), "--queue", str(self.queue), "--sources",
                                       str(self.sources), *extra])
        return code, out.getvalue().strip()

    def test_it_prints_one_line_and_a_dry_run_writes_nothing(self):
        self.card("Zorvanta")
        self.card("Quillomar")
        self.card("Quorvexaline")
        code, out = self.main("--dry-run", "--exclude", "Quillomar, Fennivar")
        self.assertEqual(code, 0)
        self.assertEqual(out, "company leads: 1 to queue (dry run) (skipped: 1 on the sources page, 1 excluded): "
                              "Zorvanta")
        self.assertFalse(self.queue.exists())
        self.assertIn("company leads: 2 queued", self.main()[1])

    def test_no_queue_or_no_sources_page_is_an_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                company_leads.main([str(self.cards), "--queue", "none", "--sources", str(self.sources)])
            with self.assertRaises(SystemExit):
                company_leads.main([str(self.cards), "--queue", str(self.queue), "--sources", "/nope.md"])


if __name__ == "__main__":
    unittest.main()
