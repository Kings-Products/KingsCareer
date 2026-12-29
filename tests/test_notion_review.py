"""Regression tests for the review of the Notion scripts: keys, target defaults, null columns, compatible types."""
import contextlib
import io
import json
import os
import unittest
from unittest import mock

from notion_support import OPP_ID, SRC_ID, ProfileCase, live, ms, rt, select, title, url

import create_opportunities as create
import notion_schema
import sources
import sweep_candidates
import target_rule
import vagas_index
from link_keys import link_key
from notion_schema import Db


class QueryStringKeyTest(unittest.TestCase):
    def test_an_id_parameter_tells_postings_apart(self):
        self.assertNotEqual(link_key("https://acme.io/job?id=1"), link_key("https://acme.io/job?id=2"))
        self.assertNotEqual(link_key("https://www.indeed.com/viewjob?jk=aaa"), link_key("https://www.indeed.com/viewjob?jk=bbb"))
        self.assertNotEqual(link_key("https://www.linkedin.com/jobs/collections/recommended/?currentJobId=3111111111"),
                            link_key("https://www.linkedin.com/jobs/collections/recommended/?currentJobId=3222222222"))

    def test_an_unknown_parameter_is_kept_rather_than_risking_a_lost_role(self):
        self.assertNotEqual(link_key("https://acme.io/job?x=1"), link_key("https://acme.io/job?x=2"))

    def test_tracking_parameters_and_order_do_not_matter(self):
        base = link_key("https://acme.io/job?id=1")
        for extra in ("locale=en_US", "jsessionid=A", "sessionid=1", "page=2", "sort=new", "q=ios", "query=ios",
                      "keyword=ios", "keywords=ios", "location=BR", "_s.crb=x%3D"):
            self.assertEqual(link_key("https://acme.io/job?id=1&" + extra), base, extra)
        self.assertEqual(link_key("https://acme.io/job?utm_source=a&id=1&utm_medium=b"), base)
        self.assertEqual(link_key("https://acme.io/job/?id=1&gh_src=z#apply"), base)
        self.assertEqual(link_key("https://acme.io/job?utm_source=a"), link_key("https://acme.io/job"))
        self.assertEqual(link_key("https://acme.io/job?b=2&a=1"), link_key("https://acme.io/job?a=1&b=2"))

    def test_links_without_a_query_keep_their_old_key(self):
        self.assertEqual(link_key("https://Acme.com/Jobs/1/?utm=a#top"), "https://acme.com/jobs/1")


class TargetDefaultsTest(ProfileCase):
    def test_nothing_configured_drops_nothing(self):
        target = target_rule.Target()
        self.assertTrue(target.is_target_role("Chief Wizard of the Northern Plains"))
        self.assertTrue(target.is_target_role("Head of Sales"))
        self.assertTrue(target.is_target_role("QA Engineer"))

    def test_role_words_apply_only_with_an_explicit_yes(self):
        self.assertFalse(target_rule.Target({"include": "ios", "dev_only": "yes"}).is_target_role("iOS QA Engineer"))
        self.assertFalse(target_rule.Target({"dev_only": "yes"}).is_target_role("Head of Sales"))
        self.assertTrue(target_rule.Target({"include": "ios", "dev_only": "no"}).is_target_role("iOS QA Engineer"))

    def test_target_terms_alone_serve_any_profession(self):
        for include, title in (("recruiter, talent acquisition", "Senior Recruiter"), ("recruiter", "Recruiter - Sales Hiring"),
                               ("nurse", "Registered Nurse - Emergency Department"), ("teacher", "High School Biology Teacher"),
                               ("accountant", "Accountant for a Manufacturing Company"), ("sales", "Head of Sales"),
                               ("qa", "QA Tester")):
            self.assertTrue(target_rule.Target({"include": include}).is_target_role(title), title)
            self.assertFalse(target_rule.Target({"include": include}).is_target_role("Pastry Chef"), title)

    def test_missing_rows_warn_once_and_do_not_stop(self):
        target_rule.WARNED.clear()
        with contextlib.redirect_stderr(io.StringIO()) as err:
            target_rule.load()
            target_rule.load()
        text = err.getvalue()
        self.assertEqual(text.count("warning"), 1)
        self.assertIn("rules.md", text)
        self.assertIn("Target terms", text)

    def test_no_warning_when_the_rows_are_set(self):
        self.write("rules.md", "| Target terms | `ios` |\n| Other-stack terms | `android` |\n| Excluded terms | `flutter` |\n")
        target_rule.WARNED.clear()
        with contextlib.redirect_stderr(io.StringIO()) as err:
            target_rule.load()
        self.assertEqual(err.getvalue(), "")


class NullableColumnTest(ProfileCase):
    def names(self, db, key):
        return {db: {"properties": {key: None}}}

    def opp_page(self, drop):
        props = {"Title": title("Acme → Dev"), "Company": rt("Acme"), "Link": url("https://a.io/1"), "Post": url(""),
                 "Country": ms(["Peru"]), "Location": rt("Lima"), "Status": select("Active")}
        props.pop(drop, None)
        return {"id": "p1", "created_time": "2026-12-14T12:00:00.000Z", "last_edited_time": "t", "properties": props}

    def test_every_nullable_opportunity_key_works_in_index_candidates_and_create(self):
        for key in Db("opportunities").enabled():
            if key == "title":
                continue
            with self.subTest(key=key):
                names = self.names("opportunities", key)
                self.write_notion({"data_sources": {"opportunities": OPP_ID}, "names": names})
                drop = Db("opportunities").name(key)
                with mock.patch.object(vagas_index, "rows", lambda: [self.opp_page(drop)]), \
                        mock.patch.object(vagas_index, "copy_links", lambda p: {}):
                    items = vagas_index.index_items()
                self.assertEqual(items[0]["title"], "Acme → Dev")
                self.assertTrue(sweep_candidates.keys(items[0]["title"], items[0]["link"], [], items[0]["company"]) is not None)
                props = create.properties({"title": "A → B", "empresa": "A", "link": "https://x.io/1", "pais": ["Peru"],
                                           "local": "L", "criacao": "2026-01-01", "modelo": "remote", "senioridade": "senior",
                                           "contrato": "CLT", "moeda": "BRL", "valor": "1", "tecnologias": ["Swift"],
                                           "setor": "Fintech", "post": "https://p.io/1", "email": "a@b.io"})
                self.assertNotIn(Db("opportunities").name(key) or "", props)
                calls = []
                with mock.patch.object(create, "api", lambda path, method="GET", body=None: calls.append((method, path, body)) or
                                       {"id": "n", "url": "u", "results": [], "properties": {"Country": ms([])}}):
                    create.create({"title": "A → B", "empresa": "A", "overview": "o", "copies": [{"pais": "Peru", "link": "l"}]})
                    create.merge({"merge_into": "p9", "link": "https://x.io/2", "pais": ["Peru"]})
                self.assertTrue(calls)

    def source_page(self, drop):
        props = {"Source": title("Alpha"), "URL": url("https://a.io"), "Active": select("On"), "Status": select("Active"),
                 "Type": select("Board"), "Access": select("Public API"), "Category": select("HTML"), "Region": ms(["Peru"]),
                 "Frequency": select("Daily"), "Last run": {"type": "date", "date": {"start": "2026-01-01"}},
                 "How": rt("x"), "Notes": rt("n"), "Script": {"type": "checkbox", "checkbox": False}}
        props.pop(drop, None)
        return {"id": "s1", "last_edited_time": "t", "properties": props}

    def test_every_nullable_source_key_works_in_pull_and_push(self):
        for key in Db("sources").enabled():
            if key == "name":
                continue
            with self.subTest(key=key):
                self.write_notion({"data_sources": {"sources": SRC_ID}, "names": self.names("sources", key)})
                drop = Db("sources").name(key)
                page = self.source_page(drop)

                def fake_api(path, method="GET", body=None):
                    if path.endswith("/query"):
                        return {"results": [page], "has_more": False}
                    if path.startswith("v1/databases"):
                        return {"description": []}
                    return {"parent": {"database_id": "d"}, "last_edited_time": "t2"}

                out = os.path.join(self.tmp, "sources.md")
                with mock.patch.object(sources, "api", fake_api), mock.patch.object(sources, "ntn", lambda a, b=None: "body"), \
                        contextlib.redirect_stdout(io.StringIO()):
                    sources.pull(out)
                    update = os.path.join(self.tmp, "u.json")
                    with open(update, "w") as f:
                        json.dump([{"id": "s1", "last_run": "2026-02-02", "status": "active", "notes": "z", "access": "api",
                                    "activation": "on", "category": "HTML", "region": ["Peru"], "type": "board", "reason": "login",
                                    "url": "https://b.io", "how": "h", "script": None},
                                   {"name": "New", "create": True, "access": "browser", "activation": "off", "reason": "login"}], f)
                    with mock.patch.object(sources, "needs_script", lambda *a: False):
                        sources.push(update, dry=True)
                with open(out, encoding="utf-8") as f:
                    text = f.read()
                self.assertNotIn("None", text)
                self.assertIn("Alpha", text)


class SharedUnnamedTextTest(ProfileCase):
    def test_the_template_and_the_script_use_the_same_text(self):
        template = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "profile-template", "notion.md"),
                        encoding="utf-8").read()
        self.assertNotIn("Not named", template)
        self.assertIn("`not recorded`", template)
        self.assertIn("not recorded", sweep_candidates.unnamed_keys())


class CompatibleTypesTest(ProfileCase):
    def test_reading_accepts_the_select_family(self):
        db = Db("opportunities")
        self.assertEqual(db.get({"Status": select("Active", "status")}, "status"), "Active")
        self.assertEqual(db.get({"Contract": ms(["CLT", "PJ"])}, "contract"), "CLT, PJ")
        self.assertEqual(db.get({"Country": select("Peru")}, "country"), ["Peru"])

    def test_a_retyped_non_select_property_still_fails(self):
        with self.assertRaises(notion_schema.SchemaError):
            Db("opportunities").get({"Link": rt("x")}, "link")

    def test_writing_follows_the_live_schema_unless_the_type_is_explicit(self):
        db = Db("opportunities")
        db.adapt(live({"Status": ("status", []), "Sector": ("multi_select", []), "Contract": ("select", [])})["properties"])
        self.assertEqual(db.payload("status", "Active"), {"Status": {"status": {"name": "Active"}}})
        self.assertEqual(db.payload("sector", "Fintech"), {"Sector": {"multi_select": [{"name": "Fintech"}]}})
        explicit = Db("opportunities", {"opportunities": {"properties": {"status": {"name": "Status", "type": "select"}}}})
        explicit.adapt(live({"Status": ("status", [])})["properties"])
        self.assertEqual(explicit.payload("status", "Active"), {"Status": {"select": {"name": "Active"}}})

    def test_check_reports_a_compatible_type_as_ok_and_an_explicit_one_as_a_problem(self):
        data = live({"Status": ("status", ["Active", "Closed", "Expired", "Not checked"]), "Sector": ("multi_select", [])})
        problems = Db("opportunities").problems(data)
        self.assertFalse([p for p in problems if "'status'" in p or "'sector'" in p and "configured as" in p])
        strict = Db("opportunities", {"opportunities": {"properties": {"status": {"name": "Status", "type": "select"}}}})
        self.assertTrue([p for p in strict.problems(data) if "configured as select" in p])

    def test_create_writes_the_live_type(self):
        self.write_notion({"data_sources": {"opportunities": OPP_ID}})
        data = live({"Title": ("title", []), "Status": ("status", ["Active"]), "Contract": ("multi_select", [])})
        create.LIVE = data["properties"]
        try:
            props = create.properties({"title": "A → B", "contrato": "CLT"})
        finally:
            create.LIVE = None
        self.assertEqual(props["Status"], {"status": {"name": "Active"}})
        self.assertEqual(props["Contract"], {"multi_select": [{"name": "CLT"}]})


class OptionalOptionsTest(unittest.TestCase):
    def test_staff_and_the_unused_statuses_are_optional(self):
        data = live({"Seniority": ("select", ["Junior", "Mid", "Senior"]), "Status": ("select", ["Active", "Closed"])})
        text = " ".join(Db("opportunities").problems(data))
        self.assertNotIn("Staff", text)
        self.assertNotIn("Expired", text)
        self.assertNotIn("Not checked", text)

    def test_a_missing_required_option_is_still_reported(self):
        data = live({"Model": ("select", ["Remote"])})
        self.assertIn("Hybrid", " ".join(Db("opportunities").problems(data)))


class SourcesStatusPlainTest(unittest.TestCase):
    def test_an_unchanged_status_property_is_not_sent_again(self):
        page = {"properties": {"Status": {"type": "status", "status": {"name": "Ative"}}}}
        self.assertEqual(sources.changed({"Status": {"status": {"name": "Ative"}}}, page), {})
        self.assertEqual(sources.changed({"Status": {"status": {"name": "Other"}}}, page), {"Status": {"status": {"name": "Other"}}})


class TemplateTextsTest(unittest.TestCase):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def read(self, *p):
        with open(os.path.join(self.root, *p), encoding="utf-8") as f:
            return f.read()

    def test_rules_point_at_the_real_script_path(self):
        text = self.read("profile-template", "rules.md")
        self.assertNotIn("scripts/notion/target_rule.py", text)
        self.assertTrue(os.path.exists(os.path.join(self.root, "skills", "job-sweep", "scripts", "target_rule.py")))

    def test_processes_folder_default_is_one(self):
        self.assertIn("`processes/`", self.read("profile-template", "README.md").split("Processes folder")[-1].split("\n")[0])
        self.assertIn("`processes/`", self.read("profile-template", "processes.md"))

    def test_the_databases_that_are_checked_are_explained(self):
        text = self.read("profile-template", "notion.md")
        self.assertIn("checks the databases that have an id in `notion.json`", text)


if __name__ == "__main__":
    unittest.main()
