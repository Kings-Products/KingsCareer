"""link_keys.py: a Gupy portal link and the company's own address are one posting."""
import base64
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "job-sweep", "scripts"))
from link_keys import link_key  # noqa: E402


def portal(data, padded=True):
    text = base64.urlsafe_b64encode(json.dumps(data).encode()).decode()
    return "https://acme.gupy.io/job/" + (text if padded else text.rstrip("="))


class GupyTest(unittest.TestCase):
    def test_the_portal_link_has_the_jobs_own_key(self):
        own = link_key("https://acme.gupy.io/jobs/12345")
        for source in ("gupy_portal", "x", "other"):
            for padded in (True, False):
                with self.subTest(source=source, padded=padded):
                    link = portal({"jobId": 12345, "source": source}, padded)
                    self.assertEqual(link_key(link + "?jobBoardSource=x"), own)
        self.assertEqual(link_key(portal({"jobId": 12345}).replace("=", "%3D")), own)

    def test_what_cannot_be_read_keeps_its_own_key(self):
        for link in (portal({"source": "x"}), "https://acme.gupy.io/job/not-base64"):
            with self.subTest(link):
                self.assertEqual(link_key(link), link.rsplit("/", 1)[1])


if __name__ == "__main__":
    unittest.main()
