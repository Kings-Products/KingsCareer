"""Tests of the rejected-postings table and of the held roles that come back on the next run."""
import contextlib
import datetime
import io
import json
import os
import unittest
from unittest import mock

from notion_support import ProfileCase, SRC_ID  # noqa: F401  puts the scripts on the path

import carry_held
import known_links
import rejected
import script_cards
import target_rule
import vagas_index


class RunCase(ProfileCase):
    def setUp(self):
        super().setUp()
        self.run_dir = self.folder("run-2026-12-16")

    def folder(self, name):
        path = os.path.join(self.tmp, "sweeps", name)
        os.makedirs(os.path.join(path, "cards"))
        return path

    def card(self, slug, run=None, folder="cards", **fields):
        card = {"title": f"Acme → {slug}", "link": f"https://acme.example/jobs/{slug}", "source": "Acme", **fields}
        path = os.path.join(run or self.run_dir, folder)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, slug + ".json"), "w") as f:
            json.dump(card, f)

    def cards(self, folder="cards"):
        path = os.path.join(self.run_dir, folder)
        return sorted(os.listdir(path)) if os.path.isdir(path) else []

    def tsv(self, text):
        os.makedirs(os.path.join(self.run_dir, "rejected"), exist_ok=True)
        with open(os.path.join(self.run_dir, "rejected", "g1.tsv"), "w") as f:
            f.write(text)

    def call(self, fn, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = fn(*args)
        return code, out.getvalue()


class Collect(RunCase):
    def test_skipped_cards_and_sweeper_lines_are_filed_once(self):
        self.card("old-one", verdict="skip", reason="old")
        self.card("kept", verdict="new")
        self.card("qa", folder="cards-not-target")
        self.tsv("closed\thttps://b.example/jobs/7?utm_source=x\tBeta | iOS\tBoard\n")
        code, out = self.call(rejected.collect, self.run_dir)
        self.assertEqual(code, 0)
        self.assertIn("3 postings filed", out)
        self.assertEqual(self.cards(), ["kept.json"])
        self.assertEqual(self.cards("cards-rejected"), ["old-one.json"])
        self.call(rejected.collect, self.run_dir)
        self.assertEqual(len(rejected.rows()), 3)
        self.assertEqual(rejected.ledger("2026-12-17")["https://b.example/jobs/7"], ("2026-12-16", "closed"))

    def test_a_card_without_a_valid_reason_stays_and_is_reported(self):
        self.card("odd", verdict="skip", reason="meh")
        code, out = self.call(rejected.collect, self.run_dir)
        self.assertEqual(code, 1)
        self.assertIn("NOT FILED", out)
        self.assertEqual(self.cards(), ["odd.json"])
        self.assertEqual(rejected.rows(), [])

    def test_a_link_with_a_pipe_survives_the_table(self):
        link = "https://b.example/jobs?id=a|b"
        rejected.record([("old", link, "t", "s")], "2026-12-16")
        self.assertIn(rejected.link_key(link), rejected.ledger())

    def test_a_refused_posting_comes_back_until_the_last_try(self):
        entry = [("blocked", "https://b.example/jobs/9", "Beta", "Board")]
        for day in range(1, rejected.MAX_TRIES):
            rejected.record(entry, f"2026-12-0{day}")
            rejected.record(entry, f"2026-12-0{day}")   # a resumed run counts once
        self.assertEqual(rejected.ledger(), {})
        _, given_up = rejected.record(entry, "2026-12-09")
        self.assertEqual(len(given_up), 1)
        self.assertIn("blocked", rejected.ledger()["https://b.example/jobs/9"][1])

    def test_a_closed_posting_is_read_again_after_a_while(self):
        entry = [("closed", "https://b.example/jobs/9", "Beta", "Board")]
        rejected.record(entry, "2026-12-01")
        self.assertEqual(len(rejected.ledger("2026-12-30")), 1)
        self.assertEqual(rejected.ledger("2026-12-31"), {})
        rejected.record(entry, "2026-12-31")
        self.assertEqual(rejected.ledger("2027-01-05")["https://b.example/jobs/9"][0], "2026-12-31")

    def test_a_careers_page_shared_by_every_job_is_never_filed(self):
        added, _ = rejected.record([("closed", link, "t", "s") for link in
                                    ("https://b.example/careers", "https://b.example/careers#ios", "https://b.example/en/open-roles?lang=en",
                                     "https://boards.greenhouse.io/acme", "https://jobs.lever.co/acme/")], "2026-12-16")
        self.assertEqual(added, [])
        self.assertTrue(rejected.job_key("https://b.example/careers/ios-engineer"))

    def test_a_shared_page_written_by_hand_silences_nothing(self):
        with open(rejected.path(), "w") as f:
            f.write("| 2026-12-16 | not-target | t | s | <https://b.example/careers> |\n")
        self.assertEqual(rejected.ledger("2026-12-17"), {})

    def test_a_workday_number_only_counts_with_its_tenant(self):
        link = "https://%s.wd1.myworkdayjobs.com/en/site/job/x/iOS_R12345"
        rejected.record([("closed", link % "acme", "t", "s")], "2026-12-16")
        found = rejected.ledger("2026-12-17")
        self.assertIn(rejected.job_key(link % "acme"), found)
        self.assertNotIn(rejected.job_key(link % "beta"), found)

    def test_a_posting_nobody_can_apply_to_is_filed_with_its_links_and_stays(self):
        self.card("gone", verdict="new", apply="gone", via=["https://board.example/offers/1"])
        self.card("wall", verdict="new", apply="no way to apply")
        self.card("paused", verdict="new", apply="paused")
        self.card("made", verdict="new", apply="ok", created={"id": "1"})
        code, _ = self.call(rejected.collect, self.run_dir)
        self.assertEqual(code, 0)
        self.assertEqual(sorted((r[1], r[4]) for r in rejected.rows()), [
            ("blocked", "https://acme.example/jobs/wall"), ("closed", "https://acme.example/jobs/gone"),
            ("closed", "https://board.example/offers/1")])
        self.assertEqual(len(self.cards()), 4)


class Readers(RunCase):
    def setUp(self):
        super().setUp()
        rejected.record([("old", "https://b.example/jobs/7", "Beta", "Board")], "2026-12-15")

    def test_both_known_link_commands_answer_known(self):
        with open(vagas_index.out_path(), "w"):
            pass
        links = ["https://b.example/jobs/7", "https://b.example/jobs/8"]
        for command in (vagas_index.known, known_links.main):
            _, out = self.call(command, links)
            self.assertIn("KNOWN https://b.example/jobs/7 (rejected on 2026-12-15: old)", out)
            self.assertIn("NEW https://b.example/jobs/8", out)

    def test_script_cards_reads_no_text_of_rejected_or_old_postings(self):
        jobs = [{"title": "iOS A", "link": "https://b.example/jobs/7"},
                {"title": "iOS B", "link": "https://b.example/jobs/10", "date": "2026-05-01"},
                {"title": "iOS C", "link": "https://b.example/jobs/11"},
                {"title": "iOS D", "link": "https://b.example/jobs/12", "date": "2026-12-15"}]
        os.makedirs(os.path.join(self.run_dir, "scripts"))
        with open(os.path.join(self.run_dir, "scripts", "script-results.json"), "w") as f:
            json.dump([{"name": "Board", "type": "", "jobs": jobs}], f)
        fetched = []

        def texts(links):
            fetched.extend(links)
            return {link: {"text": "Build", "posted_at": "2026-01-02" if link.endswith("11") else None} for link in links}
        with mock.patch.object(script_cards, "known", return_value=set()), \
                mock.patch.object(script_cards, "fetch_all", texts), \
                mock.patch("sys.argv", ["script_cards.py", self.run_dir]):
            _, out = self.call(script_cards.main)
        self.assertEqual([link[-2:] for link in fetched], ["11", "12"])
        self.assertEqual(len(self.cards()), 1)
        self.assertIn("1 rejected on an earlier run, 2 too old", out)
        self.assertEqual(len(rejected.ledger()), 3)


    def test_an_aggregators_card_takes_the_employer_of_the_job_or_else_of_the_page(self):
        jobs = [{"title": "iOS A", "link": "https://b.example/jobs/30", "company": "Acme"},
                {"title": "iOS B", "link": "https://b.example/jobs/31"},
                {"title": "iOS C", "link": "https://b.example/jobs/32"},
                {"title": "iOS D", "link": "https://b.example/jobs/33", "company": {"name": "Gamma"}},
                {"title": "iOS E", "link": "https://b.example/jobs/34", "company": "  "}]
        os.makedirs(os.path.join(self.run_dir, "scripts"))
        with open(os.path.join(self.run_dir, "scripts", "script-results.json"), "w") as f:
            json.dump([{"name": "Board", "type": "", "jobs": jobs}], f)
        pages = {"30": "Other", "31": "Beta", "32": None, "33": "Gamma", "34": "Delta"}
        with mock.patch.object(script_cards, "known", return_value=set()), \
                mock.patch.object(script_cards, "fetch_all",
                                  lambda links: {u: {"text": "x", "company": pages[u[-2:]]} for u in links}), \
                mock.patch("sys.argv", ["script_cards.py", self.run_dir]):
            self.call(script_cards.main)
        named = {}
        for name in os.listdir(os.path.join(self.run_dir, "cards")):
            with open(os.path.join(self.run_dir, "cards", name)) as f:
                card = json.load(f)
            named[card["link"][-2:]] = (card["empresa"], card["title"])
        self.assertEqual(named, {"30": ("Acme", "Acme → iOS A"), "31": ("Beta", "Beta → iOS B"), "32": (None, "iOS C"),
                                 "33": ("Gamma", "Gamma → iOS D"), "34": ("Delta", "Delta → iOS E")})

    def test_linkedin_is_asked_once_and_not_at_all_after_it_refuses(self):
        script_cards._linkedin_refused.clear()
        self.addCleanup(script_cards._linkedin_refused.clear)
        links = ["https://www.linkedin.com/jobs/view/%d" % n for n in range(1, 7)] + ["https://b.example/jobs/1"]
        asked = []

        def fetched(argv, **kw):
            asked.append(argv[-1])
            error = "refused" if "linkedin" in argv[-1] else "unsupported source"
            return mock.Mock(stdout=json.dumps({"error": error}))
        with mock.patch.object(script_cards.subprocess, "run", fetched), \
                mock.patch.object(script_cards, "WORKERS", 1), mock.patch.object(script_cards, "RETRY_PAUSE", 0):
            texts = script_cards.fetch_all(links)
            script_cards.fetch_all(["https://www.linkedin.com/jobs/view/9"])
        self.assertEqual(texts, dict.fromkeys(links))
        self.assertEqual(asked, [links[0], links[-1], links[-1]])

    def test_a_posting_on_a_closed_page_is_never_too_old(self):
        link = "https://b.example/jobs/20"
        with open(vagas_index.out_path(), "w") as f:
            f.write("\t".join(["Beta → iOS", "Beta", link, "", "", "", vagas_index.link_key(link), "ios", "", "closed"]) + "\n")
        os.makedirs(os.path.join(self.run_dir, "scripts"))
        with open(os.path.join(self.run_dir, "scripts", "script-results.json"), "w") as f:
            json.dump([{"name": "Board", "type": "", "jobs": [{"title": "iOS", "link": link, "date": "2026-05-01"}]}], f)
        with mock.patch.object(script_cards, "known", return_value=set()), \
                mock.patch.object(script_cards, "fetch_all", lambda links: {u: {"text": "x", "posted_at": "2026-05-01"} for u in links}), \
                mock.patch("sys.argv", ["script_cards.py", self.run_dir]):
            self.call(script_cards.main)
        self.assertEqual(len(self.cards()), 1)
        self.assertNotIn(link, rejected.ledger())


class Freshness(RunCase):
    def test_units(self):
        for text, days in (("60 days", 60), ("2 months", 60), ("3 weeks", 21), ("1 year", 365), ("45", 45), ("", 60), ("2-month", 60),
                           ("**2** months", 60), ("`30 days` (oldest)", 30)):
            self.assertEqual(target_rule.days(text), days, text)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            for text in ("2 meses", "1.5 months", "2-3 months"):
                self.assertEqual(target_rule.days(text), 60, text)
        self.assertIn("not in days", err.getvalue())

    def test_the_window_is_read_from_the_profile(self):
        self.assertEqual(target_rule.load().max_age, 60)
        self.write("sources.md", "| Freshness (oldest posting worth recording) | 2 months |\n")
        self.assertEqual(target_rule.load().max_age, 60)
        self.write("rules.md", "| Freshness | 30 days |\n")
        target = target_rule.load()
        self.assertTrue(target.too_old("2026-11-10", "2026-12-16"))
        for date in ("2026-12-01", None, "", "3 Jan", "01/02/2026"):
            self.assertFalse(target.too_old(date, "2026-12-16"), date)


NURSE = """| Target terms | `nurse`, `icu` |
| Excluded terms | `travel nurse` |
| Ambiguous terms | `ICU: hospital, care` |
"""
RECRUITER = "| Target terms | `recruiter`, `talent acquisition` |\n"


class SearchChange(RunCase):
    rules = NURSE
    link = "https://b.example/jobs/7"

    def dropped(self):
        rejected.record([("not-target", self.link, "Talent Partner", "Board")], "2026-12-15")

    def old_table(self):
        self.write("rejected.md", rejected.HEADER +
                   "".join(f"| 2026-12-10 | {reason} | t | Board | <https://b.example/jobs/{n}> |\n"
                           for n, reason in enumerate(("not-target", "old", "evergreen"))))

    def window(self, *args, run=None):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(target_rule.main(["since", run or self.run_dir, *args]), 0)
        return out.getvalue().strip(), err.getvalue()

    def back(self, days=60):
        return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()

    def finish(self, *args, run=None):
        self.assertEqual(target_rule.main(["swept", run or self.run_dir, *args]), 0)

    def test_a_not_target_row_counts_only_for_the_search_that_dropped_it(self):
        self.dropped()
        self.assertIn(self.link, rejected.ledger())
        self.write("rules.md", RECRUITER)
        self.assertEqual(rejected.ledger(), {})
        self.write("rules.md", NURSE)
        self.assertIn(self.link, rejected.ledger())

    def test_a_posting_dropped_again_is_filed_for_the_new_search(self):
        self.dropped()
        self.write("rules.md", RECRUITER)
        self.dropped()
        self.assertIn(self.link, rejected.ledger())
        self.assertEqual([r[3] for r in rejected.rows()], ["Board", "Board"])
        self.write("rules.md", NURSE)
        self.assertIn(self.link, rejected.ledger())

    def test_the_table_keeps_five_columns(self):
        self.dropped()
        line = open(rejected.path(), encoding="utf-8").read().splitlines()[-1]
        self.assertEqual(len(line.strip("|").split("|")), 5)
        self.assertRegex(line, r"\| Board <!-- search [0-9a-f]{8} --> \|")

    def test_an_old_table_holds_until_the_search_changes(self):
        self.old_table()
        self.assertEqual(len(rejected.ledger()), 3)
        self.write("rules.md", RECRUITER)
        self.assertEqual(sorted(reason for _, reason in rejected.ledger().values()), ["evergreen", "old"])
        self.write("rules.md", NURSE)
        self.assertEqual(len(rejected.ledger()), 3)

    def test_order_case_backticks_and_spacing_are_not_a_change(self):
        first = target_rule.fingerprint()
        self.write("rules.md", "| Ambiguous terms | icu:  Care,hospital |\n| Excluded terms | Travel   Nurse |\n"
                               "| Target terms | ICU ,  `Nurse` |\n| Summary language | `French` |\n")
        self.assertEqual(target_rule.fingerprint(), first)

    def test_each_row_that_decides_the_target_is_a_change(self):
        seen = {target_rule.fingerprint()}
        for row in ("Other-stack terms", "Excluded title words", "Check-the-description terms"):
            self.write("rules.md", NURSE + f"| {row} | `ward` |\n")
            seen.add(target_rule.fingerprint())
        self.assertEqual(len(seen), 4)

    def test_the_first_run_only_records(self):
        self.assertEqual(self.window("2026-12-28"), ("2026-12-28", ""))

    def test_a_new_search_looks_back_until_a_run_finishes(self):
        self.window("2026-12-28")
        self.finish()
        self.write("rules.md", RECRUITER)
        start, why = self.window("2026-12-29")
        self.assertEqual(start, self.back())
        self.assertEqual(why.count("\n"), 1)
        # Stopped halfway: nothing said it finished.
        self.assertEqual(self.window("2026-12-29")[0], self.back())
        self.finish()
        self.assertEqual(self.window("2026-12-29"), ("2026-12-29", ""))

    def test_a_search_changed_in_the_middle_of_a_run_still_looks_back(self):
        self.window("2026-12-28")
        self.write("rules.md", RECRUITER)
        # Another run of the same sweep starts before the first one ends.
        other = self.folder("run-2026-12-17")
        self.window("2026-12-28", run=other)
        self.finish()
        self.assertEqual(self.window("2026-12-29", run=other)[0], self.back())

    def test_a_run_edited_while_going_files_no_not_target(self):
        self.window("2026-12-28")
        self.write("rules.md", RECRUITER)
        # A resumed run asks again and keeps its own.
        self.window("2026-12-28")
        self.tsv(f"not-target\t{self.link}\tTalent Partner\tBoard\nold\thttps://b.example/jobs/8\tt\tBoard\n")
        out = self.call(rejected.collect, self.run_dir)[1]
        self.assertEqual([r[1] for r in rejected.rows()], ["old"])
        self.assertEqual(out.count("the search changed during this run"), 1)
        # The edit is undone: the run is on its own search again, and what it drops counts.
        self.write("rules.md", NURSE)
        self.call(rejected.collect, self.run_dir)
        self.assertIn(self.link, rejected.ledger())

    def test_the_description_check_files_nothing_after_an_edit_during_the_run(self):
        self.window("2026-12-28")
        self.write("rules.md", RECRUITER + "| Check-the-description terms | `partner` |\n")
        self.card("p", check_description=True, description="Nothing about the job you want. " * 20, apply="ok")
        with contextlib.redirect_stderr(io.StringIO()):
            self.call(target_rule.check, self.run_dir, target_rule.load(), False)
        self.assertEqual(self.cards("cards-rejected"), ["p.json"])
        self.assertEqual(rejected.rows(), [])

    def test_a_new_run_in_a_finished_folder_takes_the_search_of_now(self):
        self.window("2026-12-28")
        self.finish()
        self.write("rules.md", RECRUITER)
        self.window("2026-12-29")
        self.finish()
        self.assertEqual(self.window("2026-12-29"), ("2026-12-29", ""))

    def test_going_back_before_a_new_search_finished_looks_back(self):
        self.window("2026-12-28")
        self.finish()
        self.write("rules.md", RECRUITER)
        self.window("2026-12-29")
        self.write("rules.md", NURSE)
        self.assertEqual(self.window("2026-12-29", run=self.folder("run-2026-12-30"))[0], self.back())

    def test_the_prose_the_agents_reject_by_is_part_of_the_search(self):
        def profile(focus="ios", skip="Stacks to skip", level="ask first", rule="keep apps", roles="iOS developer"):
            self.write("rules.md", f"| Role focus | {focus} |\n| {skip} | games |\n"
                                   f"| Seniority mismatch (more years) | {level} |\n")
            self.write("sources.md", f"| Target rule (which titles count) | {rule} |\n")
            self.write("README.md", f"| Target roles (worth screening) | {roles} |\n")
            return target_rule.fingerprint()

        first = profile()
        self.assertEqual(profile(focus=" `iOS` ", skip="Specialties to skip", rule="Keep   apps"), first)
        for change in ({"focus": "nursing"}, {"level": "skip"}, {"rule": "keep wards"}, {"roles": "nurse"}):
            self.assertNotEqual(profile(**change), first, change)
        for key in ("focus", "level", "rule", "roles"):
            self.assertEqual(profile(**{key: "e.g. `x`"}), profile(**{key: "—"}), key)
        profile()
        self.write("rules.md", "| Specialties to skip | wards |\n")
        self.assertNotEqual(target_rule.fingerprint(), first)

    def test_a_new_role_focus_forgets_what_the_old_one_dropped(self):
        self.write("rules.md", "| Role focus | ios |\n")
        self.dropped()
        self.window("2026-12-28")
        self.finish()
        self.write("rules.md", "| Role focus | nursing |\n")
        self.assertEqual(rejected.ledger(), {})
        self.assertEqual(self.window("2026-12-29")[0], self.back())

    def test_the_search_section_of_a_notion_mirror_is_part_of_the_search(self):
        def mirror(intro, date="2026-12-28", heading="Search"):
            self.write("sources.md", f"# Job sources\n\nGenerated on {date}.\n\n## {heading}\n\n{intro}\n\n"
                                     f"## Active\n\n| name | last run |\n|---|---|\n| Board | {date} |\n")
            return target_rule.fingerprint(), target_rule.window_fingerprint()

        first = mirror("Search terms: nurse. Target rule: keep nurse.")
        self.assertEqual(mirror("search terms:  Nurse.\nTarget rule: keep nurse.", date="2026-12-29"), first)
        for one, other in zip(mirror("Search terms: icu. Target rule: keep nurse."), first):
            self.assertNotEqual(one, other)
        self.write_notion({"names": {"sources": {"texts": {"search": "Busca"}}}})
        self.assertNotEqual(mirror("nurse", heading="Busca"), mirror("icu", heading="Busca"))

    def test_the_eligibility_rows_are_part_of_the_search(self):
        seen = {target_rule.fingerprint()}
        for row in ("Work mode", "Industries to skip", "Countries that require a local permit you don't have"):
            self.write("rules.md", NURSE + f"| {row} | remote |\n")
            seen.add(target_rule.fingerprint())
        self.assertEqual(len(seen), 4)

    def test_since_refuses_a_date_that_is_not_one(self):
        for args in (["2026-12-28", "linkedin"], [self.run_dir, "linkedin"], ["2026-12-28"], [self.run_dir, "2026-13-45"]):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(target_rule.main(["since", *args]), 2, args)
            self.assertIn("since <run dir>", out.getvalue())
        self.assertEqual(os.listdir(self.cwd), [])
        self.assertFalse(os.path.exists(os.path.join(self.profile, "search-state.json")))

    def test_the_window_is_a_day_even_when_the_previous_run_has_a_time(self):
        self.window("2026-12-28")
        self.finish()
        self.assertEqual(self.window("2026-12-30 01:21")[0], "2026-12-30")

    def test_new_terms_for_large_boards_look_back(self):
        self.write("sources.md", "| Terms for large boards (Workday) | `nurse` |\n")
        self.window("2026-12-28")
        self.finish()
        self.write("sources.md", "| Terms for large boards (Workday) | `midwife` |\n")
        self.assertEqual(self.window("2026-12-29")[0], self.back())

    def test_each_sweep_looks_back_once(self):
        self.window("2026-12-28")
        self.finish()
        self.write("rules.md", RECRUITER + "| Freshness | 30 days |\n")
        self.assertEqual(self.window("2026-12-29")[0], self.back(30))
        self.finish()
        evening = self.folder("run-2026-12-29-evening")
        self.assertEqual(self.window("2026-12-29 21:00", "linkedin", run=evening)[0], self.back(30))
        self.finish("linkedin", run=evening)
        self.assertEqual(self.window("2026-12-29", "linkedin", run=evening)[0], "2026-12-29")

    def test_new_search_terms_look_back_and_keep_the_rejections(self):
        self.write("sources.md", "| Search terms (`{query}`) | `nurse` |\n")
        self.dropped()
        self.window("2026-12-28")
        self.finish()
        self.write("sources.md", "| Search terms (`{query}`) | `Nurse`, `midwife` |\n")
        self.assertEqual(self.window("2026-12-29")[0], self.back())
        self.assertIn(self.link, rejected.ledger())

    def test_an_older_last_run_is_not_shortened(self):
        self.window("2025-01-01")
        self.write("rules.md", RECRUITER)
        self.assertEqual(self.window("2025-01-01")[0], "2025-01-01")

    def test_an_unusable_state_file_looks_back_and_drops_unmarked_rows(self):
        for text in ("{", "[]", "null", '{"rows": null, "window": "a", "swept": {}}',
                     '{"rows": "a", "window": "b", "started": null, "swept": null}'):
            self.old_table()
            self.write("search-state.json", text)
            start, why = self.window("2026-12-28", run=self.folder(f"run-{len(text)}-{text[0]}"))
            self.assertEqual(start, self.back(), text)
            self.assertIn("unusable", why, text)
            self.assertEqual(sorted(r for _, r in rejected.ledger().values()), ["evergreen", "old"], text)

    def test_a_profile_that_cannot_be_written_still_reads(self):
        self.old_table()
        with mock.patch.object(target_rule.os, "replace", side_effect=PermissionError("read-only")), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(len(rejected.ledger()), 3)
        self.assertIn("could not write", err.getvalue())


class CarryHeld(RunCase):
    def carry(self):
        with mock.patch("sys.argv", ["carry_held.py", self.run_dir]):
            return self.call(carry_held.main)[1]

    def test_only_unrecorded_new_roles_come_back(self):
        before = self.folder("run-2026-12-15-noite")
        older = self.folder("run-2026-12-14")
        self.card("older", older, verdict="new", held="no company")
        self.card("unnamed", before, verdict="new", held="no company", overview="text", candidates=[1])
        self.card("denied", before, folder="cards-held", verdict="new")
        self.card("page", before, verdict="new", created={"id": "1"})
        self.card("dup", before, verdict="new", held="known link 1")
        self.card("skipped", before, verdict="skip", reason="old")
        self.carry()
        self.assertEqual(self.cards(), ["denied.json", "unnamed.json"])
        with open(os.path.join(self.run_dir, "cards", "unnamed.json")) as f:
            card = json.load(f)
        self.assertEqual((card["carried"], card["overview"]), (1, "text"))
        for key in ("verdict", "held", "candidates"):
            self.assertNotIn(key, card)

    def test_a_role_found_again_or_rejected_is_not_carried_and_tries_end(self):
        before = self.folder("run-2026-12-15")
        self.card("again", before, verdict="new")
        self.card("again", found="today")
        self.card("gone", before, verdict="new")
        self.card("tired", before, verdict="new", held="no company", carried=carry_held.MAX_CARRIES)
        rejected.record([("closed", "https://acme.example/jobs/gone", "t", "s")], "2026-12-16")
        out = self.carry()
        self.assertEqual(self.cards(), ["again.json"])
        self.assertIn("GIVEN UP", out)

    def test_a_paused_origin_is_looked_for_again_and_a_dead_end_is_not_carried(self):
        before = self.folder("run-2026-12-15")
        self.card("paused", before, verdict="new", apply="paused", origin={"status": "paused"}, carried=carry_held.MAX_CARRIES)
        self.card("unnamed", before, verdict="new", held="no company", origin={"status": "found"})
        self.card("gone", before, verdict="new", apply="gone", origin={"status": "agent"})
        self.card("dead", before, verdict="new", origin={"status": "gone"})
        self.card("wall", before, verdict="new", apply="blocked: captcha")
        self.carry()
        self.assertEqual(self.cards(), ["paused.json", "unnamed.json"])
        cards = [json.load(open(os.path.join(self.run_dir, "cards", name))) for name in self.cards()]
        self.assertEqual([c.get("origin") for c in cards], [None, {"status": "found"}])
        self.assertNotIn("apply", cards[0])

    def test_a_resumed_run_does_not_carry_twice(self):
        before = self.folder("run-2026-12-15")
        self.card("a", before, verdict="new", held="no company")
        self.card("b", before, verdict="new", held="no company")
        self.carry()
        self.card("a", verdict="new", created={"id": "1"}, link="https://origin.example/jobs/1")
        os.remove(os.path.join(self.run_dir, "cards", "b.json"))
        self.assertIn("already carried", self.carry())
        self.assertEqual(self.cards(), ["a.json"])

    def test_runs_that_stopped_before_carrying_do_not_break_the_chain(self):
        carried, stopped = self.folder("run-2026-12-13"), self.folder("run-2026-12-14")
        self.folder("run-2026-12-15")
        self.card("too-old", self.folder("run-2026-12-12"), verdict="new", held="no company")
        with open(os.path.join(carried, carry_held.DONE), "w"):
            pass
        self.card("held", carried, verdict="new", held="no company")
        self.card("decided", carried, verdict="new", held="no company")
        self.card("decided", stopped, verdict="skip", reason="old")
        self.card("failed", stopped, verdict="same-origin", error="502")
        self.card("unjudged", stopped)
        self.carry()
        self.assertEqual(self.cards(), ["failed.json", "held.json", "unjudged.json"])

    def test_another_job_with_the_same_file_name_is_kept(self):
        before = self.folder("run-2026-12-15")
        self.card("x", before, verdict="new", held="no company", link="https://acme.example/jobs/1")
        self.card("x", link="https://acme.example/jobs/2")
        self.carry()
        self.assertEqual(self.cards(), ["x-2.json", "x.json"])

    def test_the_first_run_has_nothing_to_carry(self):
        self.assertIn("0 roles", self.carry())


if __name__ == "__main__":
    unittest.main()
