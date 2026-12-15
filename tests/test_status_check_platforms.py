"""Per-posting checks of status_check.py for the platforms of the catalog: regional hosts and boards that only list."""
import json
import unittest

from test_status_check import REC, TODAY, answers, status_check, verdict


def board(ids):
    return '<script id="__NEXT_DATA__" type="application/json">%s</script>' % json.dumps(
        {"props": {"pageProps": {"jobs": [{"id": i} for i in ids]}}})


class Lever(unittest.TestCase):
    def test_an_eu_posting_is_asked_of_the_eu_api(self):
        link = {**REC, "link": "https://jobs.eu.lever.co/acme/0b1c2d3e-0000-0000-0000-000000000001"}
        self.assertEqual(verdict(link, {"https://api.eu.lever.co/v0/postings/acme/": (200, "{}")})[0], "open")
        # the standard host answers 404 for an EU posting: it must not be the one asked
        self.assertNotEqual(verdict(link, {"https://api.lever.co/": (404, "")})[0], "closed")

    def test_a_standard_posting_still_uses_the_standard_api(self):
        link = {**REC, "link": "https://jobs.lever.co/acme/0b1c2d3e-0000-0000-0000-000000000001"}
        self.assertEqual(verdict(link, {"https://api.lever.co/v0/postings/acme/": (404, "")})[0], "closed")


class Workday(unittest.TestCase):
    LINK = {**REC, "link": "https://wd1.myworkdaysite.com/recruiting/acme/Careers/job/Paris/Backend-Engineer_R-100"}

    def test_a_myworkdaysite_posting_uses_the_tenant_and_site_of_its_path(self):
        table = {"https://wd1.myworkdaysite.com/wday/cxs/acme/Careers/job/Paris/Backend-Engineer_R-100": (200, '{"jobPostingInfo": {}}')}
        self.assertEqual(verdict(self.LINK, table)[0], "open")
        self.assertEqual(verdict(self.LINK, {"https://wd1.myworkdaysite.com/wday/cxs/acme/Careers/": (404, "")})[0], "closed")


class BoardsThatOnlyList(unittest.TestCase):
    GUPY = {**REC, "link": "https://acme.gupy.io/jobs/123456"}
    INHIRE = {**REC, "link": "https://acme.inhire.app/vagas/0b1c2d3e-0000-0000-0000-000000000001"}

    def test_a_gupy_job_on_the_board_is_open(self):
        self.assertEqual(verdict(self.GUPY, {"https://acme.gupy.io/": (200, board(["123456", "9"]))})[0], "open")

    def test_a_gupy_job_off_the_board_is_not_closed_on_that_alone(self):
        table = {"https://acme.gupy.io/jobs/123456": (200, "<p>Sign in</p>", "https://acme.gupy.io/candidates/signin"),
                 "https://acme.gupy.io/": (200, board(["9"]))}
        self.assertEqual(verdict(self.GUPY, table)[0], "unverified")

    def test_a_gupy_page_without_the_list_stays_unverified(self):
        self.assertEqual(verdict(self.GUPY, {"https://acme.gupy.io/": (200, "<html>no data</html>")})[0], "unverified")

    def test_an_inhire_job_on_the_board_is_open_and_the_tenant_goes_in_the_header(self):
        sent = []

        def get(url, host=None, tries=2, headers=()):
            sent.append(list(headers))
            return 200, url, json.dumps({"jobsPage": [{"jobId": "0b1c2d3e-0000-0000-0000-000000000001"}]})
        self.assertEqual(status_check.verdict(self.INHIRE, get=get, today=TODAY)[0], "open")
        self.assertEqual(sent, [["X-Tenant: acme"]])

    def test_an_inhire_job_off_the_list_stays_unverified(self):
        table = {"https://api.inhire.app/": (200, json.dumps({"jobsPage": []}))}
        self.assertEqual(verdict(self.INHIRE, table)[0], "unverified")


if __name__ == "__main__":
    unittest.main()
