"""Two aggregator cards fold into one only when both name the same company: a shared title proves nothing."""
import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

from notion_support import ProfileCase

import fold_cards


class FoldCards(ProfileCase):
    def fold(self, items=(), **cards):
        run = os.path.join(self.tmp, "run-2026-12-24")
        os.makedirs(os.path.join(run, "cards"))
        for name, value in cards.items():
            with open(os.path.join(run, "cards", name + ".json"), "w") as f:
                json.dump({"aggregator": True, "link": "https://x.test/" + name, "pais": ["Brazil"], **value}, f)
        with mock.patch.object(fold_cards, "index_items", lambda: list(items)), mock.patch.object(sys, "argv", ["f", run]), \
                contextlib.redirect_stdout(io.StringIO()):
            fold_cards.main()
        return sorted(os.listdir(os.path.join(run, "cards")))

    def test_cards_that_name_no_company_never_fold(self):
        self.assertEqual(self.fold(a={"title": "iOS Developer", "local": "Lisbon"}, b={"title": "iOS Developer", "local": "Jakarta"}),
                         ["a.json", "b.json"])

    def test_a_card_that_names_no_company_is_not_a_known_page(self):
        page = {"id": "p", "title": "iOS Developer", "ckey": "", "local": "", "country": "Brazil", "created": "2026-12-24"}
        self.assertEqual(self.fold([page], a={"title": "iOS Developer"}), ["a.json"])

    def test_the_company_field_counts_when_the_title_has_none(self):
        self.assertEqual(self.fold(a={"title": "iOS Developer", "empresa": "Acme", "local": "Lisbon"},
                                   b={"title": "iOS Developer", "empresa": "Beta", "local": "Porto"},
                                   c={"title": "iOS Developer", "empresa": "Acme", "local": "Porto"}), ["a.json", "b.json"])

    def test_copies_of_one_company_still_fold(self):
        self.assertEqual(self.fold(a={"title": "Acme → iOS Developer", "local": "Lisbon"},
                                   b={"title": "Acme → iOS Developer", "local": "Porto"}), ["a.json"])


if __name__ == "__main__":
    unittest.main()
