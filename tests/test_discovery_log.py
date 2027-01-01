"""discovery_log.py by its command line: the TSV log, the dedupe and the files handed to the next step."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "source-discovery" / "scripts" / "discovery_log.py"


class DiscoveryLog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.log = self.dir / "log"

    def cli(self, *args):
        result = subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def write(self, name, data):
        path = self.dir / name
        path.write_text(data if isinstance(data, str) else json.dumps(data))
        return path

    def rows(self, name):
        with (self.log / name).open(newline="") as f:
            return list(csv.DictReader(f, delimiter="\t"))

    def company(self, cid):
        return next(r for r in self.rows("companies.tsv") if r["company_id"] == cid)

    def out(self, name="out.json"):
        return json.loads((self.dir / name).read_text())

    # people -------------------------------------------------------------------------------------

    def test_people_records_new_recruiters_once_and_lists_the_unread(self):
        first = self.write("s1.json", {"people": [{"slug": "ana", "name": "Ana", "headline": "Tech Recruiter"},
                                                  {"slug": "bob", "name": "Bob", "headline": "Talent"},
                                                  {"slug": "ana", "name": "Ana again"}, {"name": "no slug"}]})
        said = self.cli("people", self.log, first, "--out", self.dir / "out.json").stdout
        self.assertIn("2 in the search, 2 new to the log, 2 not read yet", said)
        self.assertEqual([r["slug"] for r in self.rows("recruiters.tsv")], ["ana", "bob"])
        self.assertEqual(self.rows("recruiters.tsv")[0]["status"], "found")
        second = self.write("s2.json", {"people": [{"slug": "bob"}, {"slug": "cy", "name": "Cy"}]})
        said = self.cli("people", self.log, second, "--out", self.dir / "out2.json").stdout
        self.assertIn("2 in the search, 1 new to the log, 3 not read yet", said)
        self.assertEqual(len(self.rows("recruiters.tsv")), 3)

    def test_people_skips_an_unreadable_file_and_goes_on(self):
        good = self.write("good.json", {"people": [{"slug": "ana"}]})
        result = self.cli("people", self.log, self.dir / "missing.json", good, "--out", self.dir / "out.json")
        self.assertIn("skipped", result.stderr)
        self.assertEqual(len(self.rows("recruiters.tsv")), 1)

    # roles --------------------------------------------------------------------------------------

    def roles_file(self, *recruiters):
        return self.write("exp.json", {"recruiters": list(recruiters)})

    @staticmethod
    def role(company, cid, **extra):
        role = {"company": company, "linkedin": "https://www.linkedin.com/company/%s/" % cid, "recruiting": True}
        role.update(extra)
        return role

    def test_roles_dedupes_across_profiles_and_the_log_and_keeps_only_new_pages_to_read(self):
        sources = self.write("sources.md", "# Sources\n\n- Initech: https://initech.example.com/careers\n")
        exp = self.roles_file(
            {"slug": "ana", "name": "Ana", "roles": [
                self.role("Acme Inc.", "acme"), self.role("Initech Ltd", "initech"),
                self.role("Globex Corp", "globex"), self.role("Hooli", "hooli", recruiting=False),
                self.role("Umbrella", "umbrella", skip=True), {"company": "No Page Co", "recruiting": True}]},
            {"slug": "bob", "name": "Bob", "roles": [self.role("ACME", "acme")]})
        said = self.cli("roles", self.log, exp, "--sources", sources, "--exclude", "globex", "--out", self.dir / "out.json").stdout
        for part in ("roles 7", "kept 4", "other_field 1", "skipped 1", "no_page 1", "dup_profiles 1",
                     "excluded 1", "known 1", "new 2", "-> 2 pages to read"):
            self.assertIn(part, said)
        self.assertEqual(self.out(), [{"linkedin": "https://www.linkedin.com/company/acme/", "name": "Acme Inc."},
                                      {"linkedin": "https://www.linkedin.com/company/hooli/", "name": "Hooli"}])
        self.assertEqual(self.company("hooli")["from_recruiters"], "ana")
        self.assertEqual(self.company("acme")["from_recruiters"], "ana,bob")
        self.assertEqual(self.company("initech")["stage"], "known")
        self.assertEqual({r["slug"]: r["read_on"] != "" for r in self.rows("recruiters.tsv")}, {"ana": True, "bob": True})

        again = self.cli("roles", self.log, self.roles_file({"slug": "cy", "roles": [self.role("Acme", "acme")]}),
                         "--sources", sources, "--out", self.dir / "out2.json").stdout
        self.assertIn("dup_log 1", again)
        self.assertEqual(self.out("out2.json"), [])
        self.assertEqual(self.company("acme")["from_recruiters"], "ana,bob,cy")

    def test_roles_matches_a_company_on_the_sources_page_only_as_a_whole_word(self):
        sources = self.write("sources.md", "We watch Acmeville, SuperAcme and Initechnology.")
        exp = self.roles_file({"slug": "ana", "roles": [self.role("Acme", "acme"), self.role("Initech", "initech")]})
        self.cli("roles", self.log, exp, "--sources", sources, "--out", self.dir / "out.json")
        self.assertEqual(self.company("acme")["stage"], "new")
        self.assertEqual(self.company("initech")["stage"], "new")

    def test_roles_does_not_take_a_name_inside_another_companys_address_for_the_company(self):
        for text in ("| Other Name | https://www.acme.es/jobs |", "[Other Name](https://acme.es)", "Other Name: acme.es/jobs",
                     "| Other Name | https://boards.example.com/acme |", "Other Name: api.example.com:443/acme",
                     "Other Name: api.example.com?board=acme", "Other Name: POST `/wday/cxs/acme/careers/jobs`"):
            with self.subTest(text):
                sources = self.write("sources.md", text)
                log = self.dir / ("log-%d" % abs(hash(text)))
                exp = self.roles_file({"slug": "ana", "roles": [self.role("Acme", "acme-argentina")]})
                said = self.cli("roles", log, exp, "--sources", sources, "--out", self.dir / "out.json").stdout
                self.assertIn("known 0, excluded 0, new 1", said)

    def test_roles_still_knows_a_company_named_next_to_its_address_or_named_like_one(self):
        sources = self.write("sources.md", "| [Acme](https://jobs.example.com/1) | on |\n| Globex.com | on |\n")
        exp = self.roles_file({"slug": "ana", "roles": [self.role("Acme", "acme"), self.role("Globex.com", "globex")]})
        self.cli("roles", self.log, exp, "--sources", sources, "--out", self.dir / "out.json")
        self.assertEqual([self.company(c)["stage"] for c in ("acme", "globex")], ["known", "known"])

    def test_roles_knows_a_name_glued_to_an_address_and_one_with_dots(self):
        for text, name in (('{"url":"https://jobs.example.com/1","name":"Acme"}', "Acme"), ("https://jobs.example.com/1,Acme,on", "Acme"),
                           ("| Acme S.A. | https://acme.es |", "Acme"), ("| Acme | acme.es |", "Acme S.A."),
                           ("Globex/Acme/Hooli", "Acme")):
            with self.subTest(text):
                sources = self.write("sources.md", text)
                exp = self.roles_file({"slug": "ana", "roles": [self.role(name, "acme")]})
                said = self.cli("roles", self.dir / ("log-%d" % abs(hash(text))), exp, "--sources", sources,
                                "--out", self.dir / "out.json").stdout
                self.assertIn("known 1", said)

    def test_roles_leaves_a_source_titled_with_a_domain_to_the_domain_check(self):
        """"Globex" may or may not be the source "globex.com": its page is read, and `sites` compares the domains."""
        sources = self.write("sources.md", "| globex.com | https://www.globex.com/jobs |")
        self.cli("roles", self.log, self.roles_file({"slug": "ana", "roles": [self.role("Globex", "globex")]}),
                 "--sources", sources, "--out", self.dir / "out.json")
        self.assertEqual(self.company("globex")["stage"], "new")
        read = self.write("c.json", {"companies": [{"linkedin": "https://www.linkedin.com/company/globex/", "name": "Globex",
                                                    "website": "https://globex.com"}]})
        self.cli("sites", self.log, read, "--sources", sources, "--out", self.dir / "leads.json")
        self.assertEqual(self.company("globex")["stage"], "known")

    def test_roles_without_a_sources_page_treats_every_company_as_new(self):
        exp = self.roles_file({"slug": "ana", "roles": [self.role("Acme", "acme")]})
        self.cli("roles", self.log, exp, "--out", self.dir / "out.json")
        self.assertEqual(self.company("acme")["stage"], "new")

    # sites --------------------------------------------------------------------------------------

    def test_sites_sorts_companies_into_leads_known_by_domain_and_no_site(self):
        exp = self.roles_file({"slug": "ana", "roles": [self.role(n, c) for n, c in
                                                        (("Acme", "acme"), ("Initech", "initech"), ("Globex", "globex"))]})
        self.cli("roles", self.log, exp, "--out", self.dir / "todo.json")
        sources = self.write("sources.md", "Initech: https://careers.initech.example.com/jobs")
        companies = self.write("companies.json", {"companies": [
            {"linkedin": "https://www.linkedin.com/company/acme/", "name": "Acme", "website": "https://www.acme.example.com/",
             "industry": "Software", "size": "51-200"},
            {"linkedin": "https://www.linkedin.com/company/initech/", "name": "Initech", "website": "https://initech.example.com"},
            {"linkedin": "https://www.linkedin.com/company/globex/", "name": "Globex", "website": ""},
            {"name": "No link"}]})
        said = self.cli("sites", self.log, companies, "--sources", sources, "--out", self.dir / "leads.json").stdout
        self.assertIn("1 leads, 1 known by domain, 1 without a website", said)
        leads = self.out("leads.json")
        self.assertEqual([(lead["name"], lead["website"]) for lead in leads], [("Acme", "https://www.acme.example.com/")])
        self.assertEqual([self.company(c)["stage"] for c in ("acme", "initech", "globex")], ["site", "known", "no-site"])

    def test_sites_does_not_reopen_a_company_that_already_has_a_verdict(self):
        exp = self.roles_file({"slug": "ana", "roles": [self.role("Acme", "acme")]})
        self.cli("roles", self.log, exp, "--out", self.dir / "todo.json")
        companies = self.write("c.json", {"companies": [
            {"linkedin": "https://www.linkedin.com/company/acme/", "name": "Acme", "website": "https://acme.example.com"}]})
        self.cli("sites", self.log, companies, "--out", self.dir / "leads.json")
        verdict = self.write("v.json", [{"linkedin": "https://www.linkedin.com/company/acme/", "verdict": "dead"}])
        self.cli("verdicts", self.log, verdict)
        self.cli("sites", self.log, companies, "--out", self.dir / "leads2.json")
        self.assertEqual(self.out("leads2.json"), [])
        self.assertEqual(self.company("acme")["stage"], "dead")

    # verdicts and stats -------------------------------------------------------------------------

    def test_verdicts_map_readable_ones_to_source_and_keep_the_others(self):
        exp = self.roles_file({"slug": "ana", "roles": [self.role(n, c) for n, c in
                                                        (("Acme", "acme"), ("Initech", "initech"), ("Globex", "globex"))]})
        self.cli("roles", self.log, exp, "--out", self.dir / "todo.json")
        companies = self.write("c.json", {"companies": [
            {"linkedin": "https://www.linkedin.com/company/%s/" % c, "name": c, "website": "https://%s.example.com" % c}
            for c in ("acme", "initech", "globex")]})
        self.cli("sites", self.log, companies, "--out", self.dir / "leads.json")
        verdicts = self.write("v.json", {"sources": [
            {"linkedin": "https://www.linkedin.com/company/acme/", "verdict": "api", "careers_url": "https://acme.example.com/jobs"},
            {"website": "https://initech.example.com/careers", "verdict": "not-tech"},
            {"linkedin": "https://www.linkedin.com/company/unknown/", "verdict": "api"},
            {"linkedin": "https://www.linkedin.com/company/globex/", "verdict": "browser-only"}]})
        said = self.cli("verdicts", self.log, verdicts).stdout
        self.assertEqual(said.strip(), "verdicts: not-tech 1, source 2")
        self.assertEqual(self.company("acme")["stage"], "source")
        self.assertEqual(self.company("acme")["note"], "https://acme.example.com/jobs")
        self.assertEqual(self.company("initech")["stage"], "not-tech")
        self.assertEqual(self.company("globex")["stage"], "source")

    def test_stats_counts_read_and_waiting_recruiters_and_the_stages(self):
        exp = self.roles_file({"slug": "ana", "roles": [self.role("Acme", "acme"), self.role("Globex", "globex")]})
        self.cli("roles", self.log, exp, "--out", self.dir / "todo.json")
        people = self.write("p.json", {"people": [{"slug": "bob"}]})
        self.cli("people", self.log, people, "--out", self.dir / "pending.json")
        said = self.cli("stats", self.log).stdout.strip()
        self.assertEqual(said, "recruiters: 1 read, 1 waiting; companies: 2 — new 2; never checked: 2 (new 2)")

    def test_unchecked_lists_the_companies_without_a_verdict_oldest_first(self):
        self.log.mkdir()
        rows = [("acme", "Acme", "https://acme.example.com", "2026-03-02", "site"), ("globex", "Globex", "", "2026-01-05", "new"),
                ("initech", "Initech", "", "2026-02-01", "needs-browser"), ("hooli", "Hooli", "", "2026-01-01", "source"),
                ("umbrella", "Umbrella", "", "2026-01-01", "no-listing")]
        (self.log / "companies.tsv").write_text("company_id\tname\twebsite\tfirst_seen\tstage\n"
                                                + "".join("\t".join(r) + "\n" for r in rows))
        said = self.cli("unchecked", self.log).stdout.splitlines()
        self.assertEqual([line.split()[-1] for line in said[:-1]], ["Globex", "Initech", "Acme"])
        self.assertEqual(said[-1], "never checked: 3 (needs-browser 1, new 1, site 1)")
        self.cli("unchecked", self.log, "--out", self.dir / "leads.json")
        leads = self.out("leads.json")
        self.assertEqual([(lead["name"], lead["website"]) for lead in leads],
                         [("Globex", None), ("Initech", None), ("Acme", "https://acme.example.com")])
        self.assertEqual(leads[0]["linkedin"], "https://www.linkedin.com/company/globex/")
        self.assertIn("never checked: 3 (needs-browser 1, new 1, site 1)", self.cli("stats", self.log).stdout)

    def test_tabs_and_newlines_in_a_value_never_break_the_tsv(self):
        people = self.write("p.json", {"people": [{"slug": "ana", "name": "Ana\tR", "headline": "Line one\nline two"}]})
        self.cli("people", self.log, people, "--out", self.dir / "out.json")
        row = self.rows("recruiters.tsv")[0]
        self.assertEqual((row["name"], row["headline"]), ("Ana R", "Line one line two"))
        self.assertEqual(len(self.rows("recruiters.tsv")), 1)

    def test_a_command_is_required(self):
        result = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
