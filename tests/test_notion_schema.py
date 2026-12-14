import unittest

from notion_support import live, ms, rt, select, title, url

import notion_schema
from notion_schema import Db, SchemaError, normalize_card


class DefaultsTest(unittest.TestCase):
    def test_defaults_are_the_templates_english_names(self):
        db = Db("opportunities")
        self.assertEqual((db.name("title"), db.kind("title")), ("Title", "title"))
        self.assertEqual((db.name("status"), db.kind("status")), ("Status", "select"))
        self.assertEqual(db.option("status", "active"), "Active")
        self.assertEqual(db.text("description"), "Job description")
        self.assertEqual(Db("sources").option("access", "browser-login"), "Browser (login)")

    def test_unknown_option_passes_through(self):
        db = Db("sources")
        self.assertEqual(db.option("category", "Greenhouse"), "Greenhouse")
        self.assertEqual(db.option("access", "Navegador"), "Navegador")

    def test_input_aliases_reach_the_canonical_option(self):
        self.assertEqual(Db("sources").option("access", "logged-in browser"), "Browser (login)")
        self.assertEqual(Db("sources").option("type", "company board"), "Board")


class OverrideTest(unittest.TestCase):
    names = {"opportunities": {
        "properties": {"title": "Vaga", "status": {"name": "Situação", "type": "status"}, "pay": None},
        "options": {"status": {"active": "Ative"}},
        "texts": {"description": "Descrição"}}}

    def test_only_differences_change(self):
        db = Db("opportunities", self.names)
        self.assertEqual(db.name("title"), "Vaga")
        self.assertEqual(db.name("company"), "Company")
        self.assertEqual((db.name("status"), db.kind("status")), ("Situação", "status"))
        self.assertEqual(db.option("status", "active"), "Ative")
        self.assertEqual(db.option("status", "closed"), "Closed")
        self.assertEqual(db.text("description"), "Descrição")
        self.assertEqual(db.text("overview"), "Overview")

    def test_a_null_property_is_not_read_or_written(self):
        db = Db("opportunities", self.names)
        self.assertEqual(db.payload("pay", "R$ 10"), {})
        self.assertEqual(db.get({}, "pay"), "")
        self.assertNotIn("pay", db.enabled())

    def test_open_group_takes_any_canonical_value(self):
        db = Db("sources", {"sources": {"options": {"region": {"Brazil": "Brasil"}}}})
        self.assertEqual(db.option("region", "Brazil"), "Brasil")
        self.assertEqual(db.option("region", "Peru"), "Peru")


class SelectVersusStatusTest(unittest.TestCase):
    def test_select_is_written_and_read_as_select(self):
        db = Db("opportunities")
        self.assertEqual(db.payload("status", "Active"), {"Status": {"select": {"name": "Active"}}})
        self.assertEqual(db.get({"Status": select("Active")}, "status"), "Active")

    def test_status_is_written_and_read_as_status(self):
        db = Db("opportunities", {"opportunities": {"properties": {"status": {"name": "Status", "type": "status"}}}})
        self.assertEqual(db.payload("status", "Active"), {"Status": {"status": {"name": "Active"}}})
        self.assertEqual(db.get({"Status": select("Active", "status")}, "status"), "Active")

    def test_reading_the_other_type_names_the_fix(self):
        with self.assertRaises(SchemaError) as error:
            Db("opportunities").get({"Status": select("Active", "status")}, "status")
        message = str(error.exception)
        self.assertIn("opportunities", message)
        self.assertIn("'status'", message)
        self.assertIn("Status", message)

    def test_a_list_given_to_a_single_select_keeps_the_first(self):
        self.assertEqual(Db("opportunities").payload("sector", ["Fintech", "Bank"]), {"Sector": {"select": {"name": "Fintech"}}})

    def test_a_string_given_to_a_multi_select_becomes_a_list(self):
        db = Db("opportunities", {"opportunities": {"properties": {"sector": {"name": "Sector", "type": "multi_select"}}}})
        self.assertEqual(db.payload("sector", "Fintech"), {"Sector": {"multi_select": [{"name": "Fintech"}]}})


class ReadWriteTest(unittest.TestCase):
    def test_values_by_type(self):
        db = Db("opportunities")
        page = {"Title": title("Acme → Dev"), "Company": rt("Acme"), "Link": url("https://x.io/1"), "Country": ms(["A", "B"])}
        self.assertEqual(db.get(page, "title"), "Acme → Dev")
        self.assertEqual(db.get(page, "country"), ["A", "B"])
        self.assertEqual(db.get(page, "post", required=False), "")

    def test_empty_values_write_nothing(self):
        db = Db("opportunities")
        self.assertEqual(db.payload("link", None), {})
        self.assertEqual(db.payload("country", []), {})

    def test_checkbox_and_plain_text_for_sources(self):
        db = Db("sources")
        self.assertEqual(db.payload("script", False), {"Script": {"checkbox": False}})
        self.assertEqual(db.payload("notes", "x" * 3000)["Notes"]["rich_text"][0]["text"]["content"], "x" * 2000)
        self.assertEqual(db.payload("notes", "", clear=True), {"Notes": {"rich_text": [{"text": {"content": ""}}]}})


class ClearErrorsTest(unittest.TestCase):
    def fails(self, names, *words):
        with self.assertRaises(SchemaError) as error:
            Db("opportunities", names)
        for word in words:
            self.assertIn(word, str(error.exception))

    def test_unknown_property_key(self):
        self.fails({"opportunities": {"properties": {"titel": "x"}}}, "names.opportunities.properties", "titel")

    def test_unknown_option_value(self):
        self.fails({"opportunities": {"options": {"status": {"activ": "x"}}}}, "activ", "status")

    def test_unknown_text_key_and_section_and_database(self):
        self.fails({"opportunities": {"texts": {"nope": "x"}}}, "texts", "nope")
        self.fails({"opportunities": {"nope": {}}}, "unknown section 'nope'")
        self.fails({"jobs": {}}, "unknown database")

    def test_bad_type_and_null_title(self):
        self.fails({"opportunities": {"properties": {"status": {"name": "S", "type": "dropdown"}}}}, "dropdown")
        self.fails({"opportunities": {"properties": {"title": None}}}, "title")

    def test_missing_property_names_database_key_and_expected_name(self):
        with self.assertRaises(SchemaError) as error:
            Db("sources").get({"Other": title("x")}, "name")
        message = str(error.exception)
        for word in ("sources", "'name'", "'Source'"):
            self.assertIn(word, message)

    def test_schema_error_is_a_clean_exit_not_a_keyerror(self):
        self.assertTrue(issubclass(SchemaError, SystemExit))


class CardAliasTest(unittest.TestCase):
    def test_english_keys_become_the_keys_on_disk(self):
        card = normalize_card({"company": "Acme", "country": ["Brazil"], "model": "remote",
                               "contact": {"name": "Ana", "role": "recruiter"}, "copies": [{"country": "Peru", "link": "l"}]})
        self.assertEqual(card["empresa"], "Acme")
        self.assertEqual(card["pais"], ["Brazil"])
        self.assertEqual(card["modelo"], "remote")
        self.assertEqual(card["contato"], {"nome": "Ana", "papel": "recruiter"})
        self.assertEqual(card["copies"][0]["pais"], "Peru")
        self.assertNotIn("company", card)

    def test_a_key_already_on_disk_wins(self):
        self.assertEqual(normalize_card({"empresa": "Acme", "company": "Other"})["empresa"], "Acme")


class DescribeTest(unittest.TestCase):
    def test_lists_every_database_key(self):
        text = notion_schema.describe()
        for word in ("properties.title: Title", "options.status: active = Active", "texts.links: Links by country"):
            self.assertIn(word, text)


if __name__ == "__main__":
    unittest.main()
