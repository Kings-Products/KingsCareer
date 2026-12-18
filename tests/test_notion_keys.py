import contextlib, io, unittest
from unittest import mock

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

    def test_link_key_keeps_the_job_after_the_hash(self):
        portal = "https://www1.jobdiva.com/portal/?a=x1&compid=-1#/jobs/"
        self.assertNotEqual(link_key(portal + "33200189"), link_key(portal + "33624317"))
        self.assertEqual(link_key(portal + "33200189?jobtitle=iOS"), link_key(portal + "33200189"))
        self.assertEqual(link_key("https://acme.com/jobs/ios#:~:text=role%2012345"), "https://acme.com/jobs/ios")
        self.assertEqual(link_key("https://acme.com/jobs/ios?token=a#detail"), "https://acme.com/jobs/ios?token=a")


class PostingIdTest(unittest.TestCase):
    def test_the_same_id_on_an_embedded_board_and_on_greenhouse_is_one_key(self):
        key = link_key("https://boards.greenhouse.io/block/jobs/5498131008")
        self.assertEqual(link_key("https://block.xyz/careers/jobs/5498131008"), key)
        self.assertEqual(link_key("https://stripe.com/careers/listing/ios-engineer-identity/8311082"),
                         link_key("https://stripe.com/jobs/search?gh_jid=8311082"))
        self.assertEqual(link_key("https://co.mindbodyonline.com/careers/opportunities/4727966006"), "4727966006")

    def test_a_uuid_after_a_careers_path_is_the_key(self):
        uuid = "815547bf-0ade-482d-84b0-4163ab1161e5"
        key = link_key("https://jobs.ashbyhq.com/elevenlabs/" + uuid)
        self.assertEqual(link_key(f"https://elevenlabs.io/careers/{uuid}/ios-engineer"), key)
        self.assertEqual(link_key(f"https://jobs.a16z.com/jobs/sentilink/{uuid}--founding"), key)

    def test_a_short_number_or_a_slug_with_digits_is_not_an_id(self):
        self.assertEqual(link_key("https://acme.com/careers/jobs/1234"), "https://acme.com/careers/jobs/1234")
        self.assertNotEqual(link_key("https://acme.com/careers/jobs/12345"), link_key("https://beta.com/careers/jobs/12345"))
        self.assertEqual(link_key("https://wellfound.com/jobs/4779420-founding-mobile-developer"),
                         "https://wellfound.com/jobs/4779420-founding-mobile-developer")
        self.assertEqual(link_key("https://acme.com/blog/12345678"), "https://acme.com/blog/12345678")

    def test_workday_requisition_with_an_underscore_after_the_r(self):
        a = "https://td.wd3.myworkdayjobs.com/en-US/TD_Bank_Careers/job/Toronto/Mobile-Engineer-I_R_1520654-1"
        b = "https://td.wd3.myworkdayjobs.com/TD_Bank_Careers/job/Toronto/Mobile-Engineer-I_R_1520654-1"
        self.assertEqual(link_key(a), link_key(b))
        self.assertEqual(link_key("https://a.myworkdayjobs.com/x/job/y_R170605"), "R170605")

    def test_a_word_anchor_that_names_the_role_keeps_its_own_key(self):
        board = "https://mobatia.com/careers/"
        self.assertNotEqual(link_key(board + "#ios-developer"), link_key(board + "#android-developer"))
        self.assertNotEqual(link_key(board + "#ios-developer"), link_key(board))

    def test_an_anchor_that_points_to_a_place_in_the_page_is_dropped(self):
        board = "https://mobatia.com/careers/"
        for anchor in ("#apply", "#top", "#detail", "#job-description", "#apply-now", "#2", "#", "#:~:text=ios"):
            self.assertEqual(link_key(board + anchor), link_key(board), anchor)


class RoleAndCompanyKeyTest(unittest.TestCase):
    def test_role_key_drops_company_and_requisition_codes(self):
        self.assertEqual(role_key("Acme → Dev iOS (Remote) | REF#304707"), "dev ios remote")
        self.assertEqual(role_key("Acme → Dev iOS [Job-32308]"), role_key("Beta → Dev iOS"))

    def test_company_key_drops_suffixes(self):
        self.assertEqual(company_key("Grupo Acme → Dev"), "acme")
        self.assertEqual(company_key("Beta Security Ltda → Dev"), "beta")
        self.assertEqual(company_key("Acme (staffing) → Dev"), "acme")

    def test_company_key_drops_legal_forms_only_at_the_end(self):
        self.assertEqual(company_key("Parsons Corporation → Dev"), company_key("Parsons → Dev"))
        self.assertEqual(company_key("Deloitte LLP → Dev"), "deloitte")
        self.assertEqual(company_key("Solera Holdings, LLC. → Dev"), "solera")
        self.assertEqual(company_key("Acme Pte. Ltd. → Dev"), "acme")
        self.assertEqual(company_key("Company Cars → Dev"), "company cars")
        self.assertEqual(company_key("Holdings → Dev"), "holdings")
        self.assertNotEqual(company_key("Slack → Dev"), company_key("Salesforce → Dev"))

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

    def test_a_generic_word_before_the_placeholder_still_names_no_company(self):
        with mock.patch.object(sweep_candidates, "UNNAMED", {"nao informada", "n o informada", ""}):
            for name in ("", "Não informada", "Empresa não informada", "Cliente não informado (via Ana)", "Confidencial"):
                self.assertTrue(sweep_candidates.is_unnamed(company_key(f"{name} → iOS Developer")), name)
            for name in ("Acme", "Acme (staffing; cliente não informado)", "Cliente Feliz", "日本の会社"):
                self.assertFalse(sweep_candidates.is_unnamed(company_key(f"{name} → iOS Developer")), name)


if __name__ == "__main__":
    unittest.main()
