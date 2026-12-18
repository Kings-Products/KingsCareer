import contextlib, io, json, os, sys
from unittest import mock

from notion_support import ProfileCase

import fold_cards
import refine_cards
import sweep_candidates

LONG = " ".join(f"word{i}" for i in range(80))
OTHER = " ".join(f"term{i}" for i in range(80))


class FoldCase(ProfileCase):
    def setUp(self):
        super().setUp()
        self.run_dir = os.path.join(self.tmp, "run-2026-12-16")
        os.makedirs(os.path.join(self.run_dir, "cards"))

    def card(self, name, title="iOS Developer", empresa=None, text=LONG, local=None, pais=None, aggregator=True):
        with open(os.path.join(self.run_dir, "cards", name + ".json"), "w") as f:
            json.dump({"title": title, "empresa": empresa, "link": f"https://x.io/{name}", "description": text,
                       "local": local, "pais": pais, "aggregator": aggregator}, f)

    def read(self, name, folder="cards"):
        with open(os.path.join(self.run_dir, folder, name + ".json")) as f:
            return json.load(f)

    def left(self, folder="cards"):
        path = os.path.join(self.run_dir, folder)
        return sorted(os.listdir(path)) if os.path.isdir(path) else []

    def fold(self, pages=()):
        with mock.patch.object(sys, "argv", ["fold_cards.py", self.run_dir]), \
                mock.patch.object(fold_cards, "index_items", return_value=list(pages)), \
                contextlib.redirect_stdout(io.StringIO()):
            fold_cards.main()

    def refine(self):
        target = mock.Mock()
        target.is_target_role.return_value = True
        with mock.patch.object(sys, "argv", ["refine_cards.py", self.run_dir]), \
                mock.patch.object(refine_cards.target_rule, "load", return_value=target), \
                contextlib.redirect_stdout(io.StringIO()):
            refine_cards.main()


class FoldCardsTest(FoldCase):
    def test_cards_without_company_and_one_title_are_not_one_role(self):
        self.card("a", text=LONG)
        self.card("b", text=OTHER)
        self.card("c", text="too short to compare")
        self.card("d", text="too short to compare")
        self.fold()
        self.refine()
        self.assertEqual(self.left(), ["a.json", "b.json", "c.json", "d.json"])

    def test_the_placeholder_company_counts_as_none(self):
        name = "Empresa não informada"
        self.card("a", f"{name} → iOS Developer", name, LONG)
        self.card("b", f"{name} → iOS Developer", name, OTHER)
        with mock.patch.object(sweep_candidates, "UNNAMED", {"nao informada", ""}):
            self.fold()
            self.refine()
        self.assertEqual(self.left(), ["a.json", "b.json"])

    def test_cards_without_company_and_the_same_text_fold_and_are_logged(self):
        self.card("a", local="Berlin")
        self.card("b", local="Munich")
        self.fold()
        self.assertEqual(self.left(), ["a.json"])
        self.assertEqual(self.left("cards-folded"), ["b.json"])
        with open(os.path.join(self.run_dir, "folded.tsv")) as f:
            self.assertEqual(f.read(), "b.json\ta.json\tsame text\n")

    def test_one_company_and_role_in_two_cities_still_folds(self):
        self.card("a", "Acme → iOS Developer", "Acme", LONG, "Berlin")
        self.card("b", "Acme → iOS Developer", "Acme", OTHER, "Munich")
        self.fold()
        self.assertEqual(self.left(), ["a.json"])

    def test_the_company_field_alone_tells_employers_apart(self):
        self.card("a", empresa="Acme")
        self.card("b", empresa="Beta", text=OTHER)
        self.fold()
        self.assertEqual(self.left(), ["a.json", "b.json"])

    def test_a_card_without_company_is_never_taken_as_a_known_page(self):
        page = {"id": "p1", "title": "iOS Developer", "ckey": "", "local": "", "country": "Spain", "created": "2026-12-16"}
        self.card("a", pais=["Spain"])
        self.fold([page])
        self.assertEqual(self.left(), ["a.json"])


class OwnBoardFoldTest(FoldCase):
    def own(self, name, title="Acme → iOS Developer", empresa="Acme", text=LONG, local=None):
        self.card(name, title, empresa, text, local, aggregator=False)

    def test_same_company_role_and_text_fold_and_keep_every_link(self):
        self.own("a", local="Berlin")
        self.own("b", local="Berlin")
        self.own("c", title="Acme → iOS Developer (Remote)")
        self.fold()
        self.assertEqual(self.left(), ["a.json"])
        self.assertEqual([c["link"] for c in self.read("a")["copies"]], ["https://x.io/b", "https://x.io/c"])
        with open(os.path.join(self.run_dir, "folded.tsv")) as f:
            self.assertIn("b.json\ta.json\tsame company, role and text", f.read())

    def test_a_folded_card_brings_the_copies_it_already_held(self):
        self.own("a")
        self.own("b")
        path = os.path.join(self.run_dir, "cards", "b.json")
        card = self.read("b")
        card["copies"] = [{"pais": "Peru", "local": None, "link": "https://x.io/b2"}]
        json.dump(card, open(path, "w"))
        self.fold()
        self.assertEqual([c["link"] for c in self.read("a")["copies"]], ["https://x.io/b", "https://x.io/b2"])

    def test_less_than_company_role_and_text_is_left_for_the_verifier(self):
        self.own("a")
        self.own("b", text=OTHER)
        self.own("c", title="Acme → Android Developer")
        self.own("d", title="Beta → iOS Developer", empresa="Beta")
        self.own("e", text="too short to compare")
        self.own("f", text="too short to compare")
        self.own("g", title="iOS Developer", empresa=None)
        self.own("h", title="iOS Developer", empresa=None)
        self.fold()
        self.assertEqual(self.left(), [f"{n}.json" for n in "abcdefgh"])

    def test_company_name_variants_fold_for_own_board_cards(self):
        self.own("a", "Parsons → iOS Developer", "Parsons")
        self.own("b", "Parsons Corporation → iOS Developer", "Parsons Corporation")
        self.fold()
        self.assertEqual(self.left(), ["a.json"])

    def test_an_aggregator_fold_in_the_same_place_keeps_the_link(self):
        self.card("a", "Acme → iOS Developer", "Acme", LONG, "Berlin")
        self.card("b", "Acme → iOS Developer", "Acme", OTHER, "Berlin")
        self.fold()
        self.assertEqual([c["link"] for c in self.read("a")["copies"]], ["https://x.io/b"])

    def test_refine_folds_company_name_variants_and_keeps_the_link(self):
        self.card("a", "Deloitte → iOS Developer", "Deloitte")
        self.card("b", "Deloitte LLP → iOS Developer", "Deloitte LLP", OTHER)
        self.refine()
        self.assertEqual(self.left(), ["a.json"])
        self.assertEqual([c["link"] for c in self.read("a")["copies"]], ["https://x.io/b"])


POSTING = "\n".join(f"The duties of this role number {i} include building and shipping iOS features" for i in range(8))


class SameTextCandidateTest(FoldCase):
    def candidates(self, pages=(), cached=()):
        os.makedirs(os.path.join(self.run_dir, "bodies"))
        for page_id in cached:
            with open(os.path.join(self.run_dir, "bodies", page_id + ".md"), "w") as f:
                f.write(POSTING)
        with mock.patch.object(sys, "argv", ["sweep_candidates.py", self.run_dir]), \
                mock.patch.object(sweep_candidates, "index_items", return_value=list(pages)), \
                mock.patch.object(sweep_candidates, "page_text", side_effect=AssertionError("no fetch for same text")), \
                contextlib.redirect_stdout(io.StringIO()):
            sweep_candidates.main()

    def page(self, page_id, title="Other → iOS Engineer"):
        return {"id": page_id, "title": title, "company": "Other", "link": "https://o.io/" + page_id, "post": "",
                "country": "", "local": "", "status": "Ative", "created": "2026-12-01", "lkey": "k" + page_id,
                "rkey": "", "ckey": "other", "copies": ""}

    def reasons(self, name):
        return [(c.get("id") or c.get("file"), c["reason"]) for c in self.read(name)["candidates"]]

    def test_the_same_text_under_another_company_or_none_points_to_the_other_card(self):
        self.card("a", "Acme → iOS Developer", "Acme", POSTING)
        self.card("b", "Beta → Mobile Engineer", "Beta", POSTING)
        self.card("c", "Mobile Engineer", None, POSTING)
        self.card("d", "Delta → Backend Engineer", "Delta", OTHER)
        self.candidates()
        self.assertIn(("b.json", "same text"), self.reasons("a"))
        self.assertIn(("a.json", "same text"), self.reasons("c"))
        self.assertEqual(self.reasons("d"), [])

    def test_a_cached_page_text_points_to_its_page_and_an_uncached_one_is_not_fetched(self):
        self.card("a", "Acme → iOS Developer", "Acme", POSTING)
        self.candidates([self.page("p1"), self.page("p2")], cached=["p1"])
        self.assertEqual(self.reasons("a"), [("p1", "same text")])

    def test_a_short_text_is_not_a_pointer(self):
        self.card("a", "Acme → iOS Developer", "Acme", "one line that is long enough to count as a line of text")
        self.card("b", "Beta → iOS Developer", "Beta", "one line that is long enough to count as a line of text")
        self.candidates()
        self.assertEqual(self.reasons("a"), [])
