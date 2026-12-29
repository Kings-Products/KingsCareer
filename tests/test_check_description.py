"""Titles kept only to have their description checked: the mark, how the text resolves it, and each route's script."""
import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

from notion_support import ProfileCase
from career_profile import schema

import create_opportunities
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


def long(text):
    """A full description: longer than a snippet."""
    return text + "\n" + "Shifts, benefits and how the team works.\n" * 12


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
                            ("Sponsored by ICU\nThe care of our staff matters", "unsure"),
                            ("ICU unit, level 2", "keep"),
                            ("Intensive care and pediatric wards", "both"),
                            # An ambiguous term on a line of its own proves nothing either way.
                            ("Requirements\n- ICU\n- Night shifts in our care unit", "unsure")):
            self.assertEqual(target.judge(long(text) if text else text), found, text)

    def test_check_resolves_each_card_and_the_rejected_table_remembers_the_drop(self):
        self.card("yes", description="Intensive care experience")
        self.card("no", description=long("General ward"), copies=[{"link": "https://example.com/jobs/no-copy"}])
        self.card("mixed", description="Intensive care, agency contract")
        self.card("blank", description="", link=None)
        out = quiet(target_rule.main, ["check", self.run_dir])
        self.assertIn("1 kept, 1 dropped (no target term), 1 with another term too, 0 unsure, 1 unreadable", out)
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
        self.assertIn("https://example.com/jobs/no-copy", rejected.ledger("2026-12-17"))
        self.assertEqual(self.read("no", "cards-rejected")["reason"], "not-target")

    def test_check_reads_the_text_of_a_card_that_has_none(self):
        self.card("bare")
        with mock.patch.object(target_rule, "fetch_text", return_value="Intensive care") as fetch:
            quiet(target_rule.main, ["check", os.path.join(self.run_dir, "cards", "bare.json")])
        fetch.assert_called_once_with("https://example.com/jobs/bare")
        self.assertIs(self.read("bare")["check_description"], False)

    def test_recorded_and_unappliable_cards_are_left_alone(self):
        for slug, fields in (("made", {"created": {"id": "1"}}), ("same", {"verdict": "same-origin"}),
                             ("gone", {"apply": "gone"}), ("paused", {"origin": {"status": "paused"}}),
                             ("lost", {"origin": {"status": "gone"}})):
            self.card(slug, description="", **fields)
        with mock.patch.object(target_rule, "fetch_text") as fetch:
            quiet(target_rule.main, ["check", self.run_dir, "--final"])
        fetch.assert_not_called()
        for slug in ("made", "same", "gone", "paused", "lost"):
            self.assertIs(self.read(slug)["check_description"], True, slug)


class WeakEvidence(Base):
    def test_only_a_full_text_of_the_origin_drops(self):
        ward = long("General ward")
        self.card("snippet", description="We are hiring a nurse to join ...")
        self.card("hidden", description=ward, origin={"status": "agent"})
        self.card("feed", description=ward, aggregator=True)
        self.card("summary", description=ward, apply="ok", notes="text from the aggregator")
        self.card("briefed", description=ward, apply="ok", origin={"status": "agent"}, aggregator=True)
        self.card("direct", description=ward, origin={"status": "direct"}, aggregator=True)
        quiet(target_rule.main, ["check", self.run_dir])
        for slug in ("snippet", "hidden", "feed", "summary"):
            self.assertIs(self.read(slug)["check_description"], True, slug)
        for slug in ("briefed", "direct"):
            self.assertEqual(self.read(slug)["verdict"], "skip", slug)
        quiet(target_rule.main, ["check", self.run_dir, "--final"])
        self.assertEqual(self.read("snippet")["to_decide"], target_rule.DOUBTS["unsure"])

    def test_a_found_origin_is_read_again_before_it_counts(self):
        self.card("found", description="Intensive care, says the job board", origin={"status": "found"})
        self.card("moved", description=long("General ward"), origin={"status": "found"})
        with mock.patch.object(target_rule, "fetch_text", side_effect=lambda link: long("General ward")):
            quiet(target_rule.main, ["check", self.run_dir])
        self.assertEqual(self.read("moved")["verdict"], "skip")
        self.assertEqual(self.read("found")["verdict"], "skip")

    def test_an_unreadable_link_is_fetched_once(self):
        self.card("blank")
        with mock.patch.object(target_rule, "fetch_text", return_value="") as fetch:
            quiet(target_rule.main, ["check", self.run_dir])
            quiet(target_rule.main, ["check", self.run_dir, "--final"])
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(self.read("blank")["to_decide"], target_rule.DOUBTS["unreadable"])

    def test_a_marked_merge_card_is_judged(self):
        self.card("copy", verdict="merge", merge_into="p", description=long("General ward"))
        quiet(target_rule.main, ["check", self.run_dir, "--final"])
        self.assertEqual(self.read("copy")["verdict"], "skip")

    def test_a_drop_on_a_shared_page_leaves_a_trace_and_a_broken_file_stops_nothing(self):
        with open(os.path.join(self.run_dir, "cards", "aaa.json"), "w") as f:
            f.write("{not json")
        self.card("shared", description=long("General ward"), link="https://example.com/careers")
        out = quiet(target_rule.main, ["check", self.run_dir])
        self.assertIn("NOT CHECKED, not a card: aaa.json", out)
        with open(os.path.join(self.run_dir, "scripts", "check-dropped-titles.tsv")) as f:
            self.assertIn("https://example.com/careers\tAcme\tAcme → shared\tno target term", f.read())


class Create(Base):
    def test_a_marked_card_is_held(self):
        for slug, verdict in (("new", "new"), ("copy", "merge")):
            self.card(slug, verdict=verdict, apply="ok", empresa="Acme", **({"merge_into": "p"} if verdict == "merge" else {}))
        page = {"id": "p", "title": "Acme → x", "company": "Acme", "link": "", "post": "", "country": "", "local": "",
                "status": "", "created": "2026-12-16", "lkey": "", "rkey": "", "ckey": "", "copies": ""}
        with mock.patch.object(create_opportunities, "index_items", return_value=[page]), \
                mock.patch.object(sys, "argv", ["create", self.run_dir, "--dry-run"]), \
                mock.patch.object(create_opportunities, "DRY", False):
            out = quiet(self.main)
        self.assertIn("0 written, 2 held", out)
        with open(os.path.join(self.run_dir, "held.tsv")) as f:
            self.assertEqual(f.read().count("description not checked"), 2)

    def main(self):
        with self.assertRaises(SystemExit):
            create_opportunities.main()


class NotDevelopment(Base):
    rules = RULES.replace("`no`", "`yes`")

    def test_development_roles_only_needs_another_development_word(self):
        self.assertFalse(target_rule.load().check_title("Registered Nurse"))
        target = target_rule.Target({"include": "ios", "check": "mobile"})
        self.assertFalse(target.check_title("Mobile Crane Operator"))
        self.assertTrue(target.check_title("Mobile Developer"))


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
    KIND = "board"

    def run_script(self, known=()):
        self.KIND = schema("sources").option("type", "board") if self.KIND == "board" else self.KIND
        jobs = [{"title": t, "link": f"https://example.com/jobs/{k}"} for k, (t, _) in self.JOBS.items()]
        with open(os.path.join(self.run_dir, "scripts", "script-results.json"), "w") as f:
            json.dump([{"name": "Board", "type": self.KIND, "jobs": jobs}], f)
        self.fetched = []

        def texts(links):
            self.fetched += [link.rsplit("/", 1)[1] for link in links]
            found = {link: self.JOBS[link.rsplit("/", 1)[1]][1] for link in links}
            found = {link: long(text) if text else text for link, text in found.items()}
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
        self.assertEqual(cards, {"yes": False, "mixed": True, "plain": "-", "weak": False})
        with open(os.path.join(self.run_dir, "scripts", "no-text.tsv")) as f:
            self.assertIn("jobs/blank", f.read())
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
        with open(os.path.join(self.run_dir, "scripts", "check-dropped-titles.tsv")) as f:
            self.assertIn("Mobile QA Engineer\tnot a development role", f.read())

    def test_an_aggregators_text_never_drops(self):
        self.KIND = ""
        _, cards = self.run_script()
        self.assertIs(cards["no"], True)
        self.assertEqual(rejected.ledger(), {})

    def test_target_titles_are_read_first_and_a_cut_run_keeps_them(self):
        def cut(links):
            if any(link.endswith("/yes") for link in links):
                raise KeyboardInterrupt
            return {link: {"text": "Build"} for link in links}
        jobs = [{"title": t, "link": f"https://example.com/jobs/{k}"} for k, (t, _) in self.JOBS.items()]
        with open(os.path.join(self.run_dir, "scripts", "script-results.json"), "w") as f:
            json.dump([{"name": "Board", "type": "", "jobs": jobs}], f)
        with mock.patch.object(script_cards, "known", return_value=set()), \
                mock.patch.object(script_cards, "fetch_all", cut), \
                mock.patch.object(vagas_index, "closed_pages", return_value=set()), \
                mock.patch.object(sys, "argv", ["script_cards.py", self.run_dir]), \
                self.assertRaises(KeyboardInterrupt):
            quiet(script_cards.main)
        self.assertEqual(len(os.listdir(os.path.join(self.run_dir, "cards"))), 1)
        self.assertEqual(len(script_cards.left_over(os.path.join(self.tmp, "run-2026-12-17"))), 5)

    def test_over_the_limit_waits_for_the_next_run(self):
        self.write("rules.md", RULES + "| Check-the-description limit | `1` |\n")
        out, cards = self.run_script()
        self.assertEqual(cards, {"yes": False, "plain": "-"})
        self.assertIn("4 over the limit", out)
        self.assertEqual(rejected.ledger(), {})
        self.run_dir = os.path.join(self.tmp, "run-2026-12-17")
        os.makedirs(os.path.join(self.run_dir, "cards"))
        os.makedirs(os.path.join(self.run_dir, "scripts"))
        later, self.JOBS = self.JOBS, {}
        with mock.patch.dict(self.JOBS, clear=True):
            path = os.path.join(self.run_dir, "scripts", "script-results.json")
            with open(path, "w") as f:
                json.dump([], f)
            with mock.patch.object(script_cards, "known", return_value=set()), \
                    mock.patch.object(script_cards, "fetch_all",
                                      lambda links: {u: {"text": long(later[u.rsplit("/", 1)[1]][1])} for u in links}), \
                    mock.patch.object(vagas_index, "closed_pages", return_value=set()), \
                    mock.patch.object(sys, "argv", ["script_cards.py", self.run_dir]):
                out = quiet(script_cards.main)
        self.assertIn("1 dropped by their description", out)
        self.assertIn("3 over the limit", out)

    def test_without_the_row_cards_are_todays(self):
        self.write("rules.md", WITHOUT_ROW)
        out, cards = self.run_script()
        self.assertEqual(cards, {key: "-" for key in ("yes", "no", "mixed", "plain", "weak")})
        self.assertEqual(sorted(os.listdir(os.path.join(self.run_dir, "scripts"))), ["no-text.tsv", "script-results.json"])
        self.assertNotIn("check-the-description", out)
        self.assertEqual(rejected.ledger(), {})


class Absorb(unittest.TestCase):
    def test_an_unmarked_copy_settles_the_mark(self):
        card = {"check_description": True}
        refine_cards.absorb(card, {"link": "a"})
        self.assertIs(card["check_description"], False)

    def test_a_marked_copy_leaves_it(self):
        card = {"check_description": True}
        refine_cards.absorb(card, {"link": "a", "check_description": True})
        self.assertIs(card["check_description"], True)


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
