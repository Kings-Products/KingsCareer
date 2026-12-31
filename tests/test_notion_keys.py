import contextlib
import io
import unittest

from notion_support import ProfileCase

import sweep_candidates
import vagas_index
from vagas_index import company_key, link_key, role_key


class LinkKeyTest(unittest.TestCase):
    def test_job_id_inside_the_url(self):
        self.assertEqual(link_key("https://www.linkedin.com/jobs/view/senior-dev-4481234567/?trk=x"), "4481234567")
        self.assertEqual(link_key("https://boards.greenhouse.io/acme/jobs/5512?gh_src=y"), "5512")
        self.assertEqual(link_key("https://jobs.lever.co/acme/0f0f0f0f-0f0f-0f0f-0f0f-0f0f0f0f0f0f"),
                         "0f0f0f0f-0f0f-0f0f-0f0f-0f0f0f0f0f0f")
        self.assertEqual(link_key("https://acme.com/careers?gh_jid=778"), "778")

    def test_unknown_site_keeps_the_url_without_tracking(self):
        self.assertEqual(link_key("https://Acme.com/Jobs/1/?utm=a#top"), "https://acme.com/jobs/1")
        self.assertEqual(link_key(None), "")

    def test_link_key_is_the_job_code_on_any_site(self):
        code = "1a2b3c4d-1111-4222-8333-444455556666"
        board = link_key(f"https://jobs.ashbyhq.com/Acme/{code}")
        self.assertEqual(board, code)
        for link in (f"https://www.acme.com/careers/opportunities/{code}", f"https://acme.inhire.app/vagas/{code}/dev-ios",
                     f"https://acme.com/jobs/{code.upper()}/?utm_source=x", f"https://acme.com/jobs/{code}/apply",
                     f"https://jobs.ashbyhq.com/Acme/{code}/application", f"https://acme.com/jobs/{code}#apply",
                     f"https://acme.com/jobs/{code}?utm_source=x#:~:text=iOS"):
            self.assertEqual(link_key(link), board, link)

    def test_link_key_does_not_take_the_company_code_for_the_job(self):
        company = "https://jobs.example.com/1a2b3c4d-1111-4222-8333-444455556666"
        self.assertNotEqual(link_key(company + "/jobs/101"), link_key(company + "/jobs/102"))
        self.assertNotEqual(link_key(company + "/101-ios-engineer"), link_key(company + "/102-ios-engineer"))
        self.assertNotEqual(link_key(company + "/jobs/ios-engineer"), link_key(company + "/jobs/web-engineer"))
        self.assertNotEqual(link_key(company + "/ios-engineer"), link_key(company + "/web-engineer"))
        self.assertNotEqual(link_key(company + "/OpportunityDetail?opportunityId=1"),
                            link_key(company + "/OpportunityDetail?opportunityId=2"))
        self.assertNotEqual(link_key(company + "?jobId=1"), link_key(company + "?jobId=2"))
        self.assertNotEqual(link_key(company + "#/jobs/1234"), link_key(company + "#/jobs/5678"))

    def test_link_key_keeps_the_job_after_the_hash(self):
        portal = "https://www1.jobdiva.com/portal/?a=x1&compid=-1#/jobs/"
        self.assertNotEqual(link_key(portal + "33200189"), link_key(portal + "33624317"))
        self.assertEqual(link_key(portal + "33200189?jobtitle=iOS"), link_key(portal + "33200189"))
        self.assertEqual(link_key("https://acme.com/jobs/ios#:~:text=role%2012345"), "https://acme.com/jobs/ios")
        self.assertEqual(link_key("https://acme.com/jobs/ios?token=a#detail"), "https://acme.com/jobs/ios?token=a")

    def test_a_workday_job_has_one_key_in_every_language_and_site(self):
        for one, other in (("https://wd1.myworkdaysite.com/recruiting/acme/ext/job/Lisbon/Nurse_R0047792-1",
                            "https://wd1.myworkdaysite.com/en-US/recruiting/acme/ext/job/Lisbon/Nurse_R0047792-1"),
                           ("https://acme.wd1.myworkdayjobs.com/en-US/Ext/job/Tokyo/Nurse_1036584-1",
                            "https://acme.wd1.myworkdayjobs.com/Ext/job/Osaka/Nurse_1036584-1/apply?source=x"),
                           ("https://acme.wd1.myworkdayjobs.com/Ext/job/Tokyo/Nurse---ICU_JR-10203",
                            "https://acme.wd1.myworkdayjobs.com/pt-BR/Ext/details/Nurse---ICU_JR-10203/")):
            self.assertEqual(link_key(one), link_key(other))
        self.assertEqual(link_key("https://acme.wd1.myworkdayjobs.com/Ext/job/x/Nurse_R0047792-1"),
                         link_key("https://wd1.myworkdaysite.com/recruiting/acme/ext/job/x/Nurse_R0047792-1"))

    def test_the_same_workday_number_in_two_employers_is_two_jobs(self):
        link = "https://%s.wd1.myworkdayjobs.com/Ext/job/Lisbon/Nurse_R12345"
        self.assertNotEqual(link_key(link % "acme"), link_key(link % "beta"))
        site = "https://wd1.myworkdaysite.com/recruiting/%s/ext/job/Lisbon/Nurse_R12345"
        self.assertNotEqual(link_key(site % "acme"), link_key(site % "beta"))

    def test_a_workday_address_without_a_job_number_keeps_the_whole_address(self):
        base = "https://acme.wd1.myworkdayjobs.com/Ext/job/"
        self.assertNotEqual(link_key(base + "Lisbon/Nurse_2"), link_key(base + "Lisbon/Cook_2"))
        self.assertNotEqual(link_key(base + "Lisbon/Nurse"), link_key(base + "Lisbon/Cook"))
        self.assertNotEqual(link_key(base + "Lisbon/Nurse_2026"), link_key(base + "Lisbon/Cook_2026"))
        board = "https://acme.wd1.myworkdayjobs.com/Careers_20267?q="
        self.assertNotEqual(link_key(board + "nurse&id=1"), link_key(board + "nurse&id=2"))

    def test_a_workday_number_with_underscores_is_kept_whole(self):
        base = "https://acme.wd1.myworkdayjobs.com/Ext/job/Lisbon_North/"
        for one, other in (("Nurse_R_2025_001", "Cook_R_2026_001"), ("Nurse_US_10001", "Cook_IN_10001"),
                           ("Nurse_REQ-100_EXT001", "Cook_REQ-200_EXT001")):
            self.assertNotEqual(link_key(base + one), link_key(base + other))
        self.assertEqual(link_key(base + "Nurse_R_2025_001/apply/autofillWithResume?source=x"), "acme/r_2025_001")

    def test_the_shared_workday_host_is_not_an_employer(self):
        link = "https://wd5.myworkdayjobs.com/recruiting/%s/ext/job/Lisbon/Nurse_R12345"
        self.assertNotEqual(link_key(link % "acme"), link_key(link % "beta"))


class RoleAndCompanyKeyTest(unittest.TestCase):
    def test_role_key_drops_company_and_requisition_codes(self):
        self.assertEqual(role_key("Acme → Dev iOS (Remote) | REF#304707"), "dev ios remote")
        self.assertEqual(role_key("Acme → Dev iOS [Job-32308]"), role_key("Beta → Dev iOS"))

    def test_company_key_drops_suffixes(self):
        self.assertEqual(company_key("Grupo Acme → Dev"), "acme")
        self.assertEqual(company_key("Beta Security Ltda → Dev"), "beta")
        self.assertEqual(company_key("Acme (staffing) → Dev"), "acme")

    def test_company_key_is_the_same_with_or_without_the_legal_form(self):
        for name in ("Acme Depot Pvt. Ltd.", "Acme Depot Pvt Ltd", "Acme Depot Private Limited", "Acme Depot Corp."):
            self.assertEqual(company_key(name + " → Dev"), company_key("Acme Depot → Dev"), name)
        self.assertEqual(sweep_candidates.same_company("The Acme Depot → Dev"), company_key("Acme Depot → Dev"))
        # Two employers may differ only in this, and folding joins cards with no agent.
        self.assertNotEqual(company_key("The Acme → Dev"), company_key("Acme → Dev"))
        self.assertNotEqual(company_key("Private Bank → Dev"), company_key("Bank → Dev"))

    def test_a_company_named_only_with_suffixes_keeps_its_name(self):
        self.assertEqual(company_key("Digital Security Group → Analyst"), "digital security group")
        self.assertEqual(company_key("Accountant", "Tech-Connect"), "tech connect")
        names = ("The Limited", "The Group", "The Digital Group")
        self.assertEqual([company_key(name + " → Nurse") for name in names], [name.lower() for name in names])

    def test_company_key_falls_back_to_the_card_company(self):
        self.assertEqual(company_key("Senior Dev", "Acme Inc"), "acme")
        self.assertEqual(company_key("Senior Dev"), "")

    def test_non_latin_names_keep_their_letters(self):
        self.assertNotEqual(company_key("日本の会社 → Dev"), company_key("別の会社 → Dev"))


class DedupeTest(ProfileCase):
    def test_check_finds_same_link_same_role_place_or_same_company_role(self):
        self.write("vagas-index.tsv", "\t".join(["Acme → Senior iOS Engineer", "Acme", "https://x.io/jobs/view/4481234567/", "",
                                                   "Brazil", "Recife", link_key("https://www.linkedin.com/jobs/view/4481234567/"),
                                                   role_key("Acme → Senior iOS Engineer"), ""]) + "\n")

        def result(*args):
            with self.assertRaises(SystemExit) as caught, contextlib.redirect_stdout(io.StringIO()):
                vagas_index.check(*args)
            return caught.exception.code

        self.assertEqual(result("Other → Dev", "https://www.linkedin.com/jobs/view/4481234567/"), 1)
        self.assertEqual(result("Beta → Senior iOS Engineer", "https://b.io/1", "Brazil", "Recife"), 1)
        self.assertEqual(result("Acme → Senior iOS Engineer", "https://other.io/9"), 1)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            vagas_index.check("Beta → Senior iOS Engineer", "https://b.io/1", "Peru", "Lima")
        self.assertEqual(out.getvalue().strip(), "NEW")

    def test_unnamed_company_keys_follow_the_not_recorded_text(self):
        self.assertEqual(sweep_candidates.unnamed_keys(), {"not recorded", ""})


if __name__ == "__main__":
    unittest.main()
