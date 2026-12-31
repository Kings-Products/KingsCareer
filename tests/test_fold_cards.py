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
import page_links
import refine_cards
import sweep_candidates
from career_profile import schema


class FoldCards(ProfileCase):
    def fold(self, items=(), args=(), **cards):
        run = os.path.join(self.tmp, "run-2026-12-24")
        os.makedirs(os.path.join(run, "cards"))
        for name, value in cards.items():
            with open(os.path.join(run, "cards", name + ".json"), "w") as f:
                json.dump({"aggregator": True, "link": "https://x.test/" + name, "pais": ["Brazil"], **value}, f)
        with mock.patch.object(fold_cards, "index_items", lambda: list(items)), mock.patch.object(sys, "argv", ["f", run, *args]), \
                contextlib.redirect_stdout(io.StringIO()):
            fold_cards.main()
        return sorted(os.listdir(os.path.join(run, "cards")))

    def test_cards_that_name_no_company_never_fold(self):
        self.assertEqual(self.fold(a={"title": "iOS Developer", "local": "Lisbon"}, b={"title": "iOS Developer", "local": "Jakarta"}),
                         ["a.json", "b.json"])

    def test_a_marked_card_folded_with_a_decided_one_is_on_target(self):
        self.fold(a={"title": "Acme → Registered Nurse", "local": "Leeds", "check_description": True, "description": "General ward"},
                  b={"title": "Acme → Registered Nurse", "local": "York", "check_description": False, "description": "Intensive care"})
        with open(os.path.join(self.tmp, "run-2026-12-24", "cards", "a.json")) as f:
            self.assertIs(json.load(f)["check_description"], False)

    def test_a_card_nobody_judged_settles_nothing(self):
        self.fold(a={"title": "Acme → Registered Nurse", "local": "Leeds", "check_description": True, "description": "General ward"},
                  b={"title": "Acme → Registered Nurse", "local": "York", "description": "Children's ward"})
        self.assertIs(self.card("a")["check_description"], True)

    def card(self, name):
        with open(os.path.join(self.tmp, "run-2026-12-24", "cards", name + ".json")) as f:
            return json.load(f)

    def test_after_the_check_the_copies_of_each_city_fold(self):
        card = {"title": "Acme → Registered Nurse", "check_description": False, "verdict": "new"}
        self.assertEqual(self.fold(args=["--after-check"],
                                   a={**card, "local": "Leeds", "description": "Intensive care in Leeds"},
                                   b={**card, "local": "York", "description": "Intensive care in York",
                                      "copies": [{"pais": "Brazil", "local": "Bath", "link": "https://x.test/bath"}]}), ["a.json"])
        self.assertEqual([c["local"] for c in self.card("a")["copies"]], ["York", "Bath"])

    def test_after_the_check_only_cards_with_the_same_outcome_fold(self):
        card = {"title": "Acme → Registered Nurse", "check_description": False}
        others = {"b": {"verdict": "skip"}, "c": {"candidates": [{"id": "p1"}]}, "d": {"apply": "closed"}, "e": {"previous": "p1"},
                  "f": {"check_description": True}, "g": {"created": "page"}, "h": {"check_description": None}}
        self.assertEqual(self.fold(args=["--after-check"], a={**card, "local": "Leeds"},
                                   **{n: {**card, "local": f"City {n}", **o} for n, o in others.items()}),
                         [n + ".json" for n in "abcdefgh"])

    def test_after_the_check_what_the_user_decides_stays_apart(self):
        self.assertEqual(self.fold(args=["--after-check"], a={**self.KEPT, "local": "Leeds", "to_decide": "unsure"},
                                   b={**self.KEPT, "local": "York", "to_decide": "unsure"}), ["a.json", "b.json"])

    KEPT = {"title": "Acme → Registered Nurse", "check_description": False}

    def test_a_marked_card_and_one_nobody_judged_stay_apart_when_their_texts_differ(self):
        card = {"title": "Acme → Registered Nurse"}
        self.assertEqual(self.fold(a={**card, "local": "Leeds", "check_description": True, "description": "General ward"},
                                   b={**card, "local": "York", "description": "Intensive care"}), ["a.json", "b.json"])

    def test_the_card_with_a_confirmed_link_is_the_one_that_stays(self):
        self.assertEqual(self.fold(args=["--after-check"], a={**self.KEPT, "local": "Leeds", "origin": {"status": "agent"}},
                                   b={**self.KEPT, "local": "York", "origin": {"status": "found"}}), ["b.json"])
        self.assertEqual([c["link"] for c in self.card("b")["copies"]], ["https://x.test/a"])

    def test_after_the_check_two_jobs_of_one_place_stay_two(self):
        job = {**self.KEPT, "local": "Leeds", "verdict": "new", "apply": "ok", "origin": {"status": "agent"}}
        self.assertEqual(self.fold(args=["--after-check"], a=job, b=job), ["a.json", "b.json"])

    def test_after_the_check_a_job_of_a_place_already_in_the_copies_stays(self):
        york = {"pais": "Brazil", "local": "York", "link": "https://x.test/york"}
        job = {**self.KEPT, "origin": {"status": "direct"}}
        self.assertEqual(self.fold(args=["--after-check"], a={**job, "local": "Leeds", "copies": [york]}, b={**job, "local": "York"}),
                         ["a.json", "b.json"])

    def test_after_the_check_every_link_and_country_stays(self):
        self.assertEqual(self.fold(args=["--after-check"], a={**self.KEPT, "local": "Leeds"}, b={**self.KEPT, "local": "Leeds"},
                                   c={**self.KEPT, "local": "", "pais": ["France", "Spain"]}), ["a.json"])
        self.assertEqual([(c["pais"], c["link"]) for c in self.card("a")["copies"]],
                         [("Brazil", "https://x.test/b"), ("France", "https://x.test/c"), ("Spain", "https://x.test/c")])

    def test_the_city_copies_fold_after_the_candidates_step_listed_them_to_each_other(self):
        self.fold(**{n: {**self.KEPT, "check_description": True, "local": city, "description": f"Intensive care in {city}"}
                     for n, city in (("a", "Leeds"), ("b", "York"), ("c", "Bath"))})
        run = os.path.join(self.tmp, "run-2026-12-24")
        with mock.patch.object(sweep_candidates, "index_items", lambda: []), mock.patch.object(sys, "argv", ["s", run]), \
                contextlib.redirect_stdout(io.StringIO()):
            sweep_candidates.main()
        for name in "abc":
            card = self.card(name)
            self.assertEqual(len(card["candidates"]), 2)
            with open(os.path.join(run, "cards", name + ".json"), "w") as f:
                json.dump({**card, "check_description": False}, f)
        with mock.patch.object(sys, "argv", ["f", run, "--after-check"]), contextlib.redirect_stdout(io.StringIO()):
            fold_cards.main()
        self.assertEqual(os.listdir(os.path.join(run, "cards")), ["a.json"])

    def test_a_link_repeated_for_one_place_is_one_row(self):
        table = page_links.links_section([("EU", "https://x.test/a"), ("EU", "https://x.test/a")], schema("opportunities"))[-1]
        self.assertEqual(len(table["table"]["children"]), 2)

    def test_after_the_check_a_second_run_changes_nothing(self):
        self.fold(args=["--after-check"], a={**self.KEPT, "local": "Leeds"}, b={**self.KEPT, "local": "York"})
        before, run = self.card("a"), os.path.join(self.tmp, "run-2026-12-24")
        with mock.patch.object(sys, "argv", ["f", run, "--after-check"]), contextlib.redirect_stdout(io.StringIO()):
            fold_cards.main()
        self.assertEqual(self.card("a"), before)

    def test_after_the_check_no_page_takes_a_card(self):
        page = {"id": "p", "title": "Acme → Registered Nurse", "ckey": "acme", "local": "", "country": "Brazil",
                "created": "2026-12-24"}
        self.assertEqual(self.fold([page], ["--after-check"], a={"title": "Acme → Registered Nurse", "check_description": False}),
                         ["a.json"])

    def test_marked_cards_with_different_texts_do_not_fold(self):
        card = {"title": "Acme → Registered Nurse", "check_description": True}
        self.assertEqual(self.fold(a={**card, "local": "Leeds", "description": "General ward"},
                                   b={**card, "local": "York", "description": "Intensive care"},
                                   c={**card, "local": "Bath", "description": "General  ward"}), ["a.json", "b.json"])

    def test_a_card_that_names_no_company_is_not_a_known_page(self):
        page = {"id": "p", "title": "iOS Developer", "ckey": "", "local": "", "country": "Brazil", "created": "2026-12-24"}
        self.assertEqual(self.fold([page], a={"title": "iOS Developer"}), ["a.json"])

    def test_the_company_field_counts_when_the_title_has_none(self):
        self.assertEqual(self.fold(a={"title": "iOS Developer", "empresa": "Acme", "local": "Lisbon"},
                                   b={"title": "iOS Developer", "empresa": "Beta", "local": "Porto"},
                                   c={"title": "iOS Developer", "empresa": "Acme", "local": "Porto"}), ["a.json", "b.json"])

    def test_the_company_field_is_cleaned_like_the_page_and_a_known_page_takes_the_card(self):
        page = {"id": "p", "title": "Acme → iOS Developer", "ckey": "acme", "local": "", "country": "Brazil",
                "created": "2026-12-24"}
        self.assertEqual(self.fold([page], a={"title": "iOS Developer", "empresa": "Acme, Inc."}), [])

    def test_the_text_for_no_company_is_not_a_company(self):
        nobody = max(fold_cards.UNNAMED) + " → iOS Developer"
        self.assertEqual(self.fold(a={"title": nobody, "local": "Lisbon"}, b={"title": nobody, "local": "Porto"}),
                         ["a.json", "b.json"])

    def refine(self):
        run = os.path.join(self.tmp, "run-2026-12-24")
        target = mock.Mock(is_target_role=lambda role: True)
        with mock.patch.object(refine_cards.target_rule, "load", lambda: target), \
                mock.patch.object(sys, "argv", ["r", run]), contextlib.redirect_stdout(io.StringIO()):
            refine_cards.main()
        return sorted(os.listdir(os.path.join(run, "cards")))

    def test_the_second_pass_keeps_unnamed_cards_apart_too(self):
        self.fold(a={"title": "iOS Developer", "local": "Lisbon"}, b={"title": "iOS Developer", "local": "Jakarta"},
                  c={"title": "Acme → iOS Developer"}, d={"title": "Beta → iOS Developer"},
                  e={"title": "iOS Engineer $90,000 a year"}, f={"title": "iOS Lead $95,000 a year"})
        self.assertEqual(self.refine(), ["a.json", "b.json", "c.json", "d.json", "e.json", "f.json"])

    def test_the_second_pass_keeps_two_confirmed_jobs_of_one_place_and_the_confirmed_card(self):
        found = {"origin": {"status": "found"}, "local": "Leeds"}
        self.fold(a={"title": "Acme → Registered Nurse", **found}, b={"title": "Acme → Registered Nurse", **found})
        self.assertEqual(self.refine(), ["a.json", "b.json"])

    def test_the_second_pass_leaves_the_confirmed_card(self):
        text = "ward " * 60
        self.fold(a={"title": "Acme → Registered Nurse", "description": text, "local": "York"},
                  b={"title": "Beta → Staff Nurse", "description": text, "local": "Leeds", "origin": {"status": "found"}})
        self.assertEqual(self.refine(), ["b.json"])

    def test_the_second_pass_reads_the_company_of_the_title_first(self):
        nobody = max(fold_cards.UNNAMED)
        self.fold(a={"title": "Acme → iOS Developer", "empresa": nobody}, b={"title": "Beta → iOS Developer", "empresa": nobody})
        self.assertEqual(self.refine(), ["a.json", "b.json"])

    def test_the_second_pass_still_folds_and_flags_a_named_employer(self):
        self.fold(a={"title": "Acme → iOS Developer", "local": "Lisbon"},
                  b={"title": "iOS Developer", "empresa": "The Acme Group", "local": "Porto"},
                  c={"title": "Farm → iOS Engineer $900 a month"}, d={"title": "Farm → iOS Lead $950 a month"})
        self.assertEqual(self.refine(), ["a.json"])

    def test_copies_of_one_company_still_fold(self):
        self.assertEqual(self.fold(a={"title": "Acme → iOS Developer", "local": "Lisbon"},
                                   b={"title": "Acme → iOS Developer", "local": "Porto"}), ["a.json"])


if __name__ == "__main__":
    unittest.main()
