import unittest
from unittest import mock

from notion_support import OPP_ID, SRC_ID, ProfileCase, live

import notion_check
from notion_schema import Db


def matching(db, names=None):
    """A live data source that matches the configuration of one database."""
    schema = Db(db, names)
    props = {}
    for key in schema.enabled():
        options = list(schema.groups.get(key, {}).values()) if schema.kind(key) in ("select", "status", "multi_select") else []
        props[schema.name(key)] = (schema.kind(key), options)
    return live(props)


class CheckTest(unittest.TestCase):
    def test_matching_databases_are_ok(self):
        app_id = "33333333-3333-3333-3333-333333333333"
        data = {OPP_ID: matching("opportunities"), SRC_ID: matching("sources"), app_id: matching("applications")}
        lines, ok = notion_check.check(data.get, {"opportunities": OPP_ID, "sources": SRC_ID, "applications": app_id})
        self.assertTrue(ok)
        self.assertEqual([line.split(": ")[-1] for line in lines], ["ok", "ok", "ok"])

    def test_a_sources_database_of_either_age_is_ok(self):
        for missing in ("Other field", "Not tech"):
            source = matching("sources")
            select = source["properties"]["Off reason"]["multi_select"]
            select["options"] = [o for o in select["options"] if o["name"] != missing]
            lines, ok = notion_check.check({SRC_ID: source}.get, {"sources": SRC_ID}, only=["sources"])
            self.assertTrue(ok, lines)

    def test_the_applications_database_is_optional(self):
        data = {OPP_ID: matching("opportunities"), SRC_ID: matching("sources")}
        lines, ok = notion_check.check(data.get, {"opportunities": OPP_ID, "sources": SRC_ID})
        self.assertTrue(ok)
        self.assertIn("applications: no id in notion.json -> data_sources.applications (skipped)", lines)

    def test_missing_wrong_type_and_missing_option_are_listed(self):
        source = matching("opportunities")
        del source["properties"]["Company"]
        source["properties"]["Link"] = {"type": "rich_text", "rich_text": {}}
        source["properties"]["Model"]["select"]["options"] = [{"name": "Remote"}]
        lines, ok = notion_check.check({OPP_ID: source}.get, {"opportunities": OPP_ID}, only=["opportunities"])
        text = "\n".join(lines)
        self.assertFalse(ok)
        self.assertIn("key 'company': no property named 'Company'", text)
        self.assertIn("key 'link': 'Link' is rich_text in Notion, configured as url", text)
        self.assertIn("option 'Hybrid' (for 'hybrid')", text)
        self.assertIn("the properties in Notion are:", text)

    def test_names_make_it_match(self):
        names = {"opportunities": {"properties": {"company": "Empresa", "status": {"name": "Status", "type": "status"}}}}
        source = matching("opportunities", names)
        lines, ok = notion_check.check({OPP_ID: source}.get, {"opportunities": OPP_ID}, names, ["opportunities"])
        self.assertTrue(ok, lines)

    def test_a_database_without_an_id_is_skipped_and_none_set_fails(self):
        lines, ok = notion_check.check({OPP_ID: matching("opportunities")}.get, {"opportunities": OPP_ID, "sources": None})
        self.assertTrue(ok)
        self.assertIn("sources: no id in notion.json", lines[1])
        lines, ok = notion_check.check({}.get, {})
        self.assertFalse(ok)

    def test_a_bad_names_section_is_reported_not_raised(self):
        lines, ok = notion_check.check({OPP_ID: {}}.get, {"opportunities": OPP_ID},
                                       {"opportunities": {"properties": {"nope": "x"}}}, ["opportunities"])
        self.assertFalse(ok)
        self.assertIn("nope", "\n".join(lines))

    def test_an_api_error_is_reported(self):
        def fetch(source):
            raise RuntimeError("not found")
        lines, ok = notion_check.check(fetch, {"opportunities": OPP_ID}, only=["opportunities"])
        self.assertFalse(ok)
        self.assertIn("cannot read the data source", lines[1])


class CheckCommandTest(ProfileCase):
    def test_main_reads_ids_and_names_from_the_profile(self):
        self.write_notion({"data_sources": {"opportunities": OPP_ID, "sources": "<id>"}})
        with mock.patch("notion_api.api", lambda path: matching("opportunities")), \
                mock.patch("sys.stdout") as out:
            code = notion_check.main([])
        self.assertEqual(code, 0)
        self.assertIn("ok", "".join(c.args[0] for c in out.write.call_args_list))

    def test_schema_flag_prints_the_keys(self):
        with mock.patch("sys.stdout") as out:
            self.assertEqual(notion_check.main(["--schema"]), 0)
        self.assertIn("properties.title: Title", "".join(c.args[0] for c in out.write.call_args_list))


if __name__ == "__main__":
    unittest.main()
