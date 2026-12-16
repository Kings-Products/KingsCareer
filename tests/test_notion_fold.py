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

    def card(self, name, title="iOS Developer", empresa=None, text=LONG, local=None, pais=None):
        with open(os.path.join(self.run_dir, "cards", name + ".json"), "w") as f:
            json.dump({"title": title, "empresa": empresa, "link": f"https://x.io/{name}", "description": text,
                       "local": local, "pais": pais, "aggregator": True}, f)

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
