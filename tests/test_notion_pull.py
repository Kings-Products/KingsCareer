import json
import os
import shutil
import unittest
from datetime import datetime, timezone
from unittest import mock

from notion_support import OPP_ID, SRC_ID, ProfileCase, ms, rt, select, title, url

import mode_level as notion_mode_level
import sources
import vagas_index


def source_page(id, name, activation="On", status="Active", script=False):
    return {"id": id, "last_edited_time": "2026-12-01T00:00:00.000Z", "properties": {
        "Source": title(name), "URL": url("https://" + name.lower() + ".io"), "Active": select(activation),
        "Status": select(status), "Type": select("Board"), "Access": select("Public API"), "Category": select("Greenhouse"),
        "Region": ms(["Brazil", "Peru"]), "Frequency": select("Daily"), "Last run": {"type": "date", "date": {"start": "2026-12-01"}},
        "How": rt("GET x | y"), "Notes": rt("ok"), "Script": {"type": "checkbox", "checkbox": script}}}


class SourcesPullTest(ProfileCase):
    def pull(self):
        pages = [source_page("s1", "Alpha", script=True), source_page("s2", "Bravo", "Off", "Off"),
                 source_page("s3", "Charlie", status="Needs login")]
        bodies = {"s1": "intro\n## Script\n\n```shell\nats_list https://boards.greenhouse.io/alpha\n```\n\n## How\nread it",
                  "s2": "off page", "s3": "login page"}

        def fake_api(path, method="GET", body=None):
            if path.endswith("/query"):
                return {"results": pages, "has_more": False}
            if path.startswith("v1/databases"):
                return {"description": [{"plain_text": "Where to look.\n## Rule\n"}, {"plain_text": "Only intensive care."}]}
            return {"parent": {"database_id": "db"}}

        out = os.path.join(self.tmp, "sources.md")
        with mock.patch.object(sources, "api", fake_api), \
                mock.patch.object(sources, "ntn", lambda args, body=None: "---\nx: y\n---\n" + bodies[args[-1]]):
            with mock.patch("sys.stdout"):
                sources.pull(out)
        with open(out, encoding="utf-8") as f:
            return f.read()

    def test_the_mirror_is_markdown_with_the_templates_names(self):
        text = self.pull()
        self.assertTrue(text.startswith("# Job sources\n"))
        self.assertIn("Only sources with Active = On are swept", text)
        self.assertIn("| Source | Active | Type | Access | Category | Region | Frequency | Last run | How | Notes | Script | id |", text)
        self.assertIn("| [Alpha](https://alpha.io) | On | Board | Public API | Greenhouse | Brazil, Peru | Daily | 2026-12-01 | GET x \\| y | ok | yes | s1 |", text)
        self.assertLess(text.index("## Active"), text.index("## Needs login"))
        self.assertLess(text.index("## Needs login"), text.index("## Off"))
        self.assertIn("### Alpha\n\nintro\n#### How\nread it", text)
        self.assertNotIn("### Bravo", text)

    def test_a_title_in_the_description_does_not_end_the_search_section(self):
        search = self.pull().split("\n## ")[1]
        self.assertIn("#### Rule", search)
        self.assertIn("Only intensive care.", search)

    def test_the_script_is_saved_for_the_runner(self):
        self.pull()
        folder = os.path.join(self.profile, "sources", "scripts")
        with open(os.path.join(folder, "s1.txt")) as f:
            self.assertEqual(f.read().strip(), "ats_list https://boards.greenhouse.io/alpha")
        with open(os.path.join(folder, "index.json")) as f:
            index = json.load(f)
        self.assertEqual([i["id"] for i in index], ["s1"])
        self.assertEqual(index[0]["type"], "Board")

    def script_in_the_mirror_after(self, change):
        """What the next read returns when the script changes in the minute of the cached read (same edited time)."""
        page = {"id": "11111111-2222-3333-4444-555555555555", "last_edited_time": "2026-12-01T00:00:00.000Z"}
        body = ["old"]

        def fake_api(path, method="GET", payload=None):
            if method != "GET":
                body[0] = "new"
            return {"results": []}

        with mock.patch.object(sources, "api", fake_api), mock.patch("sys.stdout"), \
                mock.patch.object(sources, "ntn", lambda args, payload=None: body[0]):
            self.assertEqual(sources.body_of(page), "old")
            change(page["id"])
            return sources.body_of(page)

    def test_a_script_changed_in_the_same_minute_is_read_again(self):
        file = os.path.join(self.tmp, "script.txt")
        with open(file, "w") as f:
            f.write("ats_list https://boards.greenhouse.io/alpha\n")
        self.assertEqual(self.script_in_the_mirror_after(lambda id: sources.script_set(id, file)), "new")
        shutil.rmtree(os.path.join(self.profile, "sources", ".cache"))
        self.assertEqual(self.script_in_the_mirror_after(lambda id: sources.script_set(id.replace("-", ""), file)), "new")
        shutil.rmtree(os.path.join(self.profile, "sources", ".cache"))
        self.assertEqual(self.script_in_the_mirror_after(sources.script_clear), "new")

    def test_a_failed_change_still_drops_the_cached_body(self):
        def refused(id):
            with mock.patch.object(sources, "drop_script", side_effect=RuntimeError("no")):
                with self.assertRaises(RuntimeError):
                    sources.script_clear(id)
            self.assertEqual(os.listdir(os.path.join(self.profile, "sources", ".cache")), [])
        self.script_in_the_mirror_after(refused)

    def test_a_body_read_in_the_minute_of_its_edit_is_not_cached(self):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:00.000Z")
        with mock.patch.object(sources, "ntn", side_effect=["old", "new"]):
            read = [sources.body_of({"id": "s1", "last_edited_time": now}) for _ in range(2)]
        self.assertEqual(read, ["old", "new"])

    def push_into_an_empty_database(self, answer):
        calls = []

        def fake_api(path, method="GET", body=None):
            calls.append((path, method, body))
            if path.endswith("/query"):
                return {"results": [], "has_more": False}
            if path == f"v1/data_sources/{SRC_ID}":
                return {"properties": {"Status": {"type": "status"}, "Active": {"type": "select"}}}
            return answer

        updates = os.path.join(self.tmp, "updates.json")
        with open(updates, "w", encoding="utf-8") as f:
            json.dump([{"name": "Delta", "create": True, "access": "browser", "url": "https://delta.example.com"}], f)
        with mock.patch.object(sources, "api", fake_api), mock.patch("sys.stdout"):
            sources.push(updates)
        return next(body for path, method, body in calls if path == "v1/pages")["properties"]

    def test_an_empty_database_gives_its_column_types_too(self):
        props = self.push_into_an_empty_database({"id": "new"})
        self.assertEqual(props["Status"], {"status": {"name": "Active"}})
        self.assertEqual(props["Active"], {"select": {"name": "On"}})

    def test_a_source_notion_did_not_create_is_an_error(self):
        with self.assertRaises(SystemExit) as error:
            self.push_into_an_empty_database({"object": "error", "message": "Status is expected to be status"})
        self.assertIn("did not create Delta", str(error.exception))

    def push_and_look(self, entries, refuse=(), dry=False, before=None, clock=None, script_set=None, cli=False):
        """Pushes the entries over one existing row and returns the --progress states; `before` sees every write to Notion."""
        row = {"id": "s1", "last_edited_time": "t", "properties": {
            "Source": title("Acme"), "Active": select("On"), "Status": select("Active"), "Access": select("Browser"),
            "Notes": rt("old")}}
        progress, states = os.path.join(self.tmp, "progress.json"), []
        save = sources.write_json

        def seen(path, value):
            save(path, value)
            if path == progress:
                states.append((value["done"], value["total"]))

        def fake_api(path, method="GET", body=None):
            if path.endswith("/query"):
                return {"results": [row], "has_more": False}
            if before and method in ("POST", "PATCH"):
                before(path, body)
            if method == "PATCH" and any(path.endswith(r) for r in refuse):
                raise ValueError("refused")
            return {"id": "new", "last_edited_time": "t2"}

        updates = os.path.join(self.tmp, "updates.json")
        with open(updates, "w", encoding="utf-8") as f:
            json.dump(entries, f)
        with mock.patch.object(sources, "api", fake_api), mock.patch.object(sources, "write_json", seen), \
                mock.patch.object(sources, "script_set", script_set or mock.Mock()), \
                mock.patch.object(sources, "keep_cached_body"), mock.patch.object(sources.time, "sleep"), \
                mock.patch.object(sources.time, "monotonic", clock or (lambda: 0)), \
                mock.patch("sys.stdout"), mock.patch("sys.stderr"), \
                mock.patch("sys.argv", ["sources.py", "push", updates, "--progress", progress]):
            try:
                sources.main() if cli else sources.push(updates, dry, progress)
            except SystemExit:
                pass
        return states

    def lead(self, name):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"name": "Olá", "wants_script": True}, f)
        return path

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def test_each_lead_is_marked_when_its_row_is_written(self):
        created, updated, browser = self.lead("a.json"), self.lead("b.json"), self.lead("c.json")
        states = self.push_and_look([
            {"name": "Delta", "create": True, "access": "api", "script": "x.txt", "result": created},
            {"id": "s1", "notes": "new", "result": updated},
            {"name": "Echo", "create": True, "access": "browser", "result": browser},
        ])
        self.assertEqual(self.read(created), {"name": "Olá", "wants_script": True, "recorded": True, "script": True})
        self.assertTrue(self.read(updated)["recorded"])
        self.assertNotIn("script", self.read(browser))
        self.assertEqual((states[0], states[-1]), ((0, 3), (3, 3)))

    def test_a_lead_is_marked_before_the_next_source_is_created(self):
        first, second = self.lead("a.json"), self.lead("b.json")
        seen = []
        self.push_and_look([{"name": "Delta", "create": True, "access": "browser", "result": first},
                            {"name": "Echo", "create": True, "access": "browser", "result": second}],
                           before=lambda path, body: seen.append((self.read(first).get("recorded"),
                                                                  self.read(second).get("recorded"))))
        self.assertEqual(seen, [(None, None), (True, None)])
        self.assertTrue(self.read(second)["recorded"])

    def test_a_skipped_entry_is_counted_and_not_marked(self):
        for entry in ({"name": "Delta", "create": True, "access": "api"}, {"id": "s1", "activation": "off"},
                      {"name": "Nobody", "notes": "new"}):
            lead = self.lead("a.json")
            self.assertEqual(self.push_and_look([{**entry, "result": lead}])[-1], (1, 1))
            self.assertNotIn("recorded", self.read(lead))

    def test_the_progress_moves_during_the_push(self):
        ticks = iter(range(0, 1000, 2))
        entries = [{"name": name, "create": True, "access": "browser"} for name in ("Delta", "Echo", "Fox")]
        self.assertEqual(self.push_and_look(entries, clock=lambda: next(ticks)), [(0, 3), (1, 3), (2, 3), (3, 3)])

    def test_the_command_line_takes_the_progress_file(self):
        self.assertEqual(self.push_and_look([{"id": "s1", "notes": "new"}], cli=True), [(0, 1), (1, 1)])

    def test_a_source_whose_script_was_not_stored_is_not_marked(self):
        for entry in ({"name": "Delta", "create": True, "access": "api"}, {"id": "s1", "notes": "new"}):
            lead = self.lead("a.json")
            self.push_and_look([{**entry, "script": "x.txt", "result": lead}], script_set=mock.Mock(side_effect=SystemExit("no")))
            self.assertNotIn("recorded", self.read(lead))

    def test_an_update_with_a_script_and_an_unchanged_row_are_marked(self):
        scripted, same = self.lead("a.json"), self.lead("b.json")
        self.push_and_look([{"id": "s1", "notes": "new", "script": "x.txt", "result": scripted},
                            {"id": "s1", "notes": "old", "result": same}])
        self.assertTrue(self.read(scripted)["script"])
        self.assertTrue(self.read(same)["recorded"])

    def test_a_lead_with_two_rows_waits_for_both(self):
        lead = self.lead("a.json")
        entries = [{"name": "Delta", "create": True, "access": "browser", "result": lead},
                   {"id": "s1", "notes": "new", "result": lead}]
        self.push_and_look(entries, refuse=["s1"])
        self.assertNotIn("recorded", self.read(lead))
        self.push_and_look(entries)
        self.assertTrue(self.read(lead)["recorded"])

    def test_a_progress_file_that_cannot_be_written_does_not_stop_the_push(self):
        lead = self.lead("a.json")
        updates = os.path.join(self.tmp, "updates.json")
        with open(updates, "w", encoding="utf-8") as f:
            json.dump([{"name": "Delta", "create": True, "access": "browser", "result": lead}], f)
        with mock.patch.object(sources, "api", lambda path, *a: {"id": "new", "results": [], "has_more": False, "properties": {}}), \
                mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            sources.push(updates, progress=os.path.join(self.tmp, "missing", "progress.json"))
        self.assertTrue(self.read(lead)["recorded"])

    def test_a_row_notion_refuses_is_counted_and_not_marked(self):
        refused = self.lead("a.json")
        states = self.push_and_look([{"id": "s1", "notes": "new", "result": refused}], refuse=["s1"])
        self.assertNotIn("recorded", self.read(refused))
        self.assertEqual(states[-1], (1, 1))

    def test_a_missing_lead_file_does_not_stop_the_push(self):
        gone = os.path.join(self.tmp, "gone.json")
        states = self.push_and_look([{"id": "s1", "notes": "new", "result": gone}])
        self.assertEqual(states[-1], (1, 1))
        self.assertFalse(os.path.exists(gone))

    def test_a_dry_run_marks_nothing(self):
        lead = self.lead("a.json")
        self.assertEqual(self.push_and_look([{"id": "s1", "notes": "old", "result": lead}], dry=True), [])
        self.assertNotIn("recorded", self.read(lead))

    def test_neutral_values_become_the_databases_options(self):
        self.assertEqual(sources.localize({"activation": "on", "access": "plain page", "type": "company board",
                                           "status": "needs login", "reason": ["captcha"]}),
                         {"activation": "On", "access": "Page", "type": "Board", "status": "Needs login", "reason": ["CAPTCHA"]})

    def test_push_properties_follow_the_configured_types(self):
        props = sources.fields({"url": "https://x.io", "type": "Board", "access": "Page", "notes": "", "region": "Peru"})
        self.assertEqual(props["Type"], {"select": {"name": "Board"}})
        self.assertEqual(props["Region"], {"multi_select": [{"name": "Peru"}]})
        self.assertEqual(props["Notes"], {"rich_text": [{"text": {"content": ""}}]})


class OpportunityIndexTest(ProfileCase):
    def test_index_items_read_the_templates_properties(self):
        page = {"id": "p1", "created_time": "2026-12-14T12:00:00.000Z", "last_edited_time": "t", "properties": {
            "Title": title("Acme → Senior iOS Engineer"), "Company": rt("Acme"), "Link": url("https://www.linkedin.com/jobs/view/4481234567/"),
            "Post": url(""), "Country": ms(["Brazil"]), "Location": rt("Recife"), "Status": select("Active")}}
        with mock.patch.object(vagas_index, "rows", lambda: [page]), \
                mock.patch.object(vagas_index, "copy_links", lambda pages: {}):
            items = vagas_index.index_items()
        self.assertEqual(items[0]["lkey"], "4481234567")
        self.assertEqual((items[0]["country"], items[0]["local"], items[0]["status"]), ("Brazil", "Recife", "Active"))
        self.assertEqual(items[0]["ckey"], "acme")

    def test_a_database_with_other_names_fails_with_the_key_and_name(self):
        page = {"id": "p1", "created_time": "2026-12-14T12:00:00.000Z", "last_edited_time": "t", "properties": {"Vaga": title("x")}}
        with mock.patch.object(vagas_index, "rows", lambda: [page]), mock.patch.object(vagas_index, "copy_links", lambda p: {}):
            with self.assertRaises(SystemExit) as error:
                vagas_index.index_items()
        self.assertIn("'title'", str(error.exception))
        self.assertIn("'Title'", str(error.exception))

    def test_links_table_heading_follows_the_configured_text(self):
        blocks = {"results": [{"id": "h", "type": "heading_2", "heading_2": {"rich_text": [{"plain_text": "Links by country"}]}},
                              {"id": "t", "type": "table"}]}
        rows = {"results": [{"table_row": {"cells": [[{"plain_text": "BR"}], [{"plain_text": "x", "href": "https://a.io/1"}]]}}]}
        with mock.patch.object(vagas_index, "get", lambda path: blocks if "/p1/" in path else rows):
            self.assertEqual(vagas_index.table_links("p1"), ["https://a.io/1"])


class ModeLevelTest(ProfileCase):
    names = {"opportunities": {"options": {"model": {"remote": "Remoto", "hybrid": "Híbrido", "on-site": "Presencial"},
                                           "seniority": {"mid": "Pleno"}}}}
    notion = {"data_sources": {"opportunities": OPP_ID}, "names": names}

    def cards(self, *cards):
        folder = os.path.join(self.tmp, "run", "cards")
        os.makedirs(folder)
        for i, card in enumerate(cards):
            with open(os.path.join(folder, f"{i}.json"), "w") as f:
                json.dump(card, f)
        return os.path.join(self.tmp, "run"), folder

    def test_cards_get_the_configured_words_and_keep_what_they_have(self):
        run, folder = self.cards({"title": "Mid iOS Developer", "description": "3 days a week in the office"},
                                 {"title": "Dev", "description": "fully remote", "modelo": "Híbrido"},
                                 {"title": "Dev", "description": "on-site or remote"})
        with mock.patch("sys.argv", ["mode_level.py", run]), mock.patch("sys.stdout"):
            notion_mode_level.main()
        def read(n):
            return json.load(open(os.path.join(folder, f"{n}.json")))

        self.assertEqual((read(0)["modelo"], read(0)["senioridade"]), ("Híbrido", "Pleno"))
        self.assertEqual(read(1)["modelo"], "Híbrido")
        self.assertNotIn("modelo", read(2))
        self.assertEqual(set(read(2)["hint"]["modelo"]), {"on-site", "remote"})

    def test_generic_entry_point_writes_canonical_words(self):
        job = {"title": "Senior Engineer", "description": "remote position"}
        counts = {"jobs": 0, "mode": 0, "level": 0, "hint": 0}
        notion_mode_level.core.enrich(job, counts)
        self.assertEqual((job["mode"], job["level"]), ("remote", "senior"))
        self.assertEqual(counts["mode"], 1)

    def test_board_remote_flag_counts_in_the_generic_format_only(self):
        counts = {"jobs": 0, "mode": 0, "level": 0, "hint": 0}
        job = {"title": "x", "remote": True}
        notion_mode_level.core.enrich(job, counts)
        self.assertEqual(job["mode"], "remote")


if __name__ == "__main__":
    unittest.main()
