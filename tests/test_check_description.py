"""Titles kept only to have their description checked: the mark, how the text resolves it, and each route's script."""
import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

from notion_support import ProfileCase

import refine_cards
import rejected
import script_cards
import target_rule
import vagas_index

RULES = """| Target terms | `icu`, `intensive care` |
| Other-stack terms | `pediatric` |
| Excluded terms | `agency` |
| Ambiguous terms | ICU: intensive, care, unit |
| Development roles only | `no` |
| Check-the-description terms (optional) | `nurse` |
"""
WITHOUT_ROW = RULES.replace("| Check-the-description terms (optional) | `nurse` |\n", "")


def quiet(fn, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        fn(*args)
    return out.getvalue()


class Base(ProfileCase):
    rules = RULES

    def setUp(self):
        super().setUp()
        self.run_dir = os.path.join(self.tmp, "run-2026-12-16")
        os.makedirs(os.path.join(self.run_dir, "cards"))
        os.makedirs(os.path.join(self.run_dir, "scripts"))

    def card(self, slug, **fields):
        card = {"title": f"Acme → {slug}", "link": f"https://example.com/jobs/{slug}", "source": "Acme",
                "check_description": True, **fields}
        with open(os.path.join(self.run_dir, "cards", slug + ".json"), "w") as f:
            json.dump(card, f)

    def read(self, slug, folder="cards"):
        with open(os.path.join(self.run_dir, folder, slug + ".json")) as f:
            return json.load(f)


class Titles(Base):
    def test_only_a_clean_title_with_the_word_is_marked(self):
        target = target_rule.load()
        self.assertTrue(target.check_title("Registered Nurse"))
        for title in ("Intensive Care Nurse", "Pediatric Nurse", "Agency Nurse", "Pharmacist"):
            self.assertFalse(target.check_title(title), title)

    def test_a_marked_title_passes_the_role_word_checks(self):
        target = target_rule.Target({"include": "ios", "check": "mobile"})
        self.assertTrue(target.check_title("Senior Mobile Engineer"))
        self.assertFalse(target.check_title("Mobile QA Engineer"))
        self.assertFalse(target.check_title("Mobile Sales Manager"))

    def test_the_row_needs_target_terms(self):
        self.assertFalse(target_rule.Target({"check": "nurse"}).check_title("Registered Nurse"))

    def test_an_empty_or_example_row_marks_nothing(self):
        for value in ("", "e.g. `nurse`"):
            self.write("rules.md", WITHOUT_ROW + f"| Check-the-description terms | {value} |\n")
            self.assertFalse(target_rule.load().check_title("Registered Nurse"), value)


class Descriptions(Base):
    def test_judge(self):
        target = target_rule.load()
        for text, found in (("Two years in intensive care required", "keep"),
                            ("General ward, night shifts", "drop"),
                            ("Intensive care, hired through an agency", "both"),
                            ("", "unreadable"), (None, "unreadable"),
                            # The ambiguous-terms rule, line by line.
                            ("Sponsored by ICU\nThe care of our staff matters", "drop"),
                            ("ICU unit, level 2", "keep")):
            self.assertEqual(target.judge(text), found, text)

    def test_check_resolves_each_card_and_the_rejected_table_remembers_the_drop(self):
        self.card("yes", description="Intensive care experience")
        self.card("no", description="General ward")
        self.card("mixed", description="Intensive care, agency contract")
        self.card("blank", description="", link=None)
        out = quiet(target_rule.main, ["check", self.run_dir])
        self.assertIn("1 kept, 1 dropped (no target term), 1 with target and excluded terms, 1 unreadable", out)
        self.assertIs(self.read("yes")["check_description"], False)
        self.assertEqual((self.read("no")["verdict"], self.read("no")["reason"]), ("skip", "not-target"))
        for slug in ("mixed", "blank"):
            self.assertIs(self.read(slug)["check_description"], True, slug)
        quiet(target_rule.main, ["check", self.run_dir, "--final"])
        self.assertEqual(self.read("mixed")["to_decide"], target_rule.DOUBTS["both"])
        self.assertEqual(self.read("blank")["to_decide"], target_rule.DOUBTS["unreadable"])
        self.assertNotIn("verdict", self.read("mixed"))
        quiet(rejected.collect, self.run_dir)
        self.assertIn("https://example.com/jobs/no", rejected.ledger("2026-12-17"))
        self.assertEqual(self.read("no", "cards-rejected")["reason"], "not-target")

    def test_check_reads_the_text_of_a_card_that_has_none(self):
        self.card("bare")
        with mock.patch.object(target_rule, "fetch_text", return_value="Intensive care") as fetch:
            quiet(target_rule.main, ["check", os.path.join(self.run_dir, "cards", "bare.json")])
        fetch.assert_called_once_with("https://example.com/jobs/bare")
        self.assertIs(self.read("bare")["check_description"], False)

    def test_recorded_and_unappliable_cards_are_left_alone(self):
        for slug, fields in (("made", {"created": {"id": "1"}}), ("same", {"verdict": "same-origin"}),
                             ("gone", {"apply": "gone"})):
            self.card(slug, description="General ward", **fields)
        quiet(target_rule.main, ["check", self.run_dir, "--final"])
        for slug in ("made", "same", "gone"):
            self.assertIs(self.read(slug)["check_description"], True, slug)


class MarkdownFilter(Base):
    TITLES = ["Intensive Care Nurse", "Registered Nurse", "Pediatric Nurse", "Pharmacist"]

    def filtered(self):
        path = os.path.join(self.run_dir, "scripts", "script-results.json")
        with open(path, "w") as f:
            json.dump([{"name": "A", "jobs": [{"title": t, "link": t} for t in self.TITLES]},
                       {"name": "B", "jobs": [{"title": "Staff Nurse", "link": "s"}]},
                       {"name": "C", "error": "timed out"}], f)
        quiet(target_rule.main, ["filter", path])
        with open(path) as f:
            return json.load(f)

    def test_the_marked_job_is_kept_with_the_mark(self):
        first, only_marked, failed = self.filtered()
        self.assertEqual([(j["title"], j.get("check_description")) for j in first["jobs"]],
                         [("Intensive Care Nurse", None), ("Registered Nurse", True)])
        self.assertEqual(first["not_target"], ["Pediatric Nurse", "Pharmacist"])
        self.assertIs(only_marked["jobs"][0]["check_description"], True)
        self.assertNotIn("jobs", failed)

    def test_without_the_row_the_result_is_todays(self):
        self.write("rules.md", WITHOUT_ROW)
        first, second, _ = self.filtered()
        self.assertEqual(first["jobs"], [{"title": "Intensive Care Nurse", "link": "Intensive Care Nurse"}])
        self.assertEqual(first["not_target"], ["Registered Nurse", "Pediatric Nurse", "Pharmacist"])
        self.assertEqual(second["jobs"], [])


class ScriptCards(Base):
    JOBS = {"yes": ("Registered Nurse", "Intensive care unit"), "no": ("Staff Nurse", "General ward"),
            "mixed": ("Charge Nurse", "Intensive care, agency contract"), "blank": ("Night Nurse", None),
            "plain": ("Intensive Care Nurse", "General ward"), "weak": ("Head Nurse", "Intensive care")}

    def run_script(self, known=()):
        jobs = [{"title": t, "link": f"https://example.com/jobs/{k}"} for k, (t, _) in self.JOBS.items()]
        with open(os.path.join(self.run_dir, "scripts", "script-results.json"), "w") as f:
            json.dump([{"name": "Board", "type": "", "jobs": jobs}], f)
        self.fetched = []

        def texts(links):
            self.fetched += [link.rsplit("/", 1)[1] for link in links]
            found = {link: self.JOBS[link.rsplit("/", 1)[1]][1] for link in links}
            return {link: {"text": text} if text else None for link, text in found.items()}
        with mock.patch.object(script_cards, "known", return_value=set(known)), \
                mock.patch.object(script_cards, "fetch_all", texts), \
                mock.patch.object(vagas_index, "closed_pages", return_value=set()), \
                mock.patch.object(sys, "argv", ["script_cards.py", self.run_dir]):
            out = quiet(script_cards.main)
        cards = {}
        for name in os.listdir(os.path.join(self.run_dir, "cards")):
            card = self.read(name[:-5])
            cards[card["link"].rsplit("/", 1)[1]] = card.get("check_description", "-")
        return out, cards

    def test_the_text_resolves_the_mark_before_any_agent(self):
        # "Head Nurse" passes here only because this profile skips the role-word checks.
        out, cards = self.run_script()
        self.assertEqual(cards, {"yes": False, "mixed": True, "blank": True, "plain": "-", "weak": False})
        self.assertIn("1 dropped by their description", out)
        self.assertEqual(list(rejected.ledger()), ["https://example.com/jobs/no"])

    def test_known_and_rejected_links_are_never_read(self):
        rejected.record([("not-target", "https://example.com/jobs/no", "Staff Nurse", "Board")], "2026-12-15")
        self.run_script(known={"https://example.com/jobs/yes"})
        self.assertNotIn("yes", self.fetched)
        self.assertNotIn("no", self.fetched)

    def test_a_marked_title_that_is_not_a_development_role_gets_no_card(self):
        self.write("rules.md", RULES.replace("`no`", "`yes`").replace("`nurse`", "`mobile`")
                   .replace("`icu`, `intensive care`", "`ios`"))
        self.JOBS = {"qa": ("Mobile QA Engineer", "iOS"), "dev": ("Mobile Engineer", "iOS and Swift")}
        out, cards = self.run_script()
        self.assertEqual((cards, self.fetched), ({"dev": False}, ["dev"]))
        self.assertIn("1 dropped by their title", out)

    def test_without_the_row_cards_are_todays(self):
        self.write("rules.md", WITHOUT_ROW)
        out, cards = self.run_script()
        self.assertEqual(cards, {key: "-" for key in ("yes", "no", "mixed", "plain", "weak")})
        self.assertNotIn("check-the-description", out)
        self.assertEqual(rejected.ledger(), {})


class Refine(Base):
    def test_the_second_pass_keeps_marked_and_decided_cards(self):
        for slug, title, extra in (("fresh", "Registered Nurse", {}), ("judged", "Staff Nurse", {"check_description": False}),
                                   ("other", "Pharmacist", {})):
            card = {"title": f"{slug.title()} → {title}", "link": slug, "aggregator": True, **extra}
            with open(os.path.join(self.run_dir, "cards", slug + ".json"), "w") as f:
                json.dump(card, f)
        with mock.patch.object(sys, "argv", ["refine_cards.py", self.run_dir]):
            quiet(refine_cards.main)
        self.assertEqual(sorted(os.listdir(os.path.join(self.run_dir, "cards"))), ["fresh.json", "judged.json"])
        self.assertIs(self.read("fresh")["check_description"], True)
        self.assertIs(self.read("judged")["check_description"], False)


if __name__ == "__main__":
    unittest.main()
