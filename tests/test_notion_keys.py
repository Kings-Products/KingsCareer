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


class RoleAndCompanyKeyTest(unittest.TestCase):
    def test_role_key_drops_company_and_requisition_codes(self):
        self.assertEqual(role_key("Acme → Dev iOS (Remote) | REF#304707"), "dev ios remote")
        self.assertEqual(role_key("Acme → Dev iOS [Job-32308]"), role_key("Beta → Dev iOS"))

    def test_company_key_drops_suffixes(self):
        self.assertEqual(company_key("Grupo Acme → Dev"), "acme")
        self.assertEqual(company_key("Beta Security Ltda → Dev"), "beta")
        self.assertEqual(company_key("Acme (staffing) → Dev"), "acme")

    def test_a_company_named_only_with_suffixes_keeps_its_name(self):
        self.assertEqual(company_key("Digital Security Group → Analyst"), "digital security group")
        self.assertEqual(company_key("Accountant", "Tech-Connect"), "tech connect")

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
