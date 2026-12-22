import json
import os
import unittest
from unittest import mock

from notion_support import OPP_ID, ProfileCase

import create_opportunities as create

NAMES = {"opportunities": {
    "properties": {"title": "Vaga", "company": "Empresa", "status": {"name": "Status", "type": "status"},
                   "contract": {"name": "Contrato", "type": "multi_select"}},
    "options": {"status": {"active": "Ative"}, "model": {"remote": "Remoto"}},
    "texts": {"description": "Descrição da vaga", "must_haves": "Obrigatório"}}}

CARD = {"title": "Omega → Senior iOS Engineer", "empresa": "Omega", "link": "https://omega.io/1", "pais": ["Brazil", "USA"],
        "local": "Rio", "criacao": "2026-12-10", "modelo": "remote", "senioridade": "senior", "contrato": "CLT",
        "tecnologias": ["Swift"], "setor": "Fintech", "overview": "Short.", "obrigatorio": ["Swift"],
        "description_header": "Senior iOS Engineer", "description": "**About**\n- Build\nPlain\n#tag",
        "copies": [{"pais": "Canada", "local": "Toronto", "link": "https://omega.io/2"}], "previous": ["p1"]}


class DefaultPayloadTest(ProfileCase):
    def test_properties_use_the_templates_names_and_types(self):
        props = create.properties(CARD)
        self.assertEqual(props["Title"]["title"][0]["text"]["content"], "Omega → Senior iOS Engineer")
        self.assertEqual(props["Company"]["rich_text"][0]["text"]["content"], "Omega")
        self.assertEqual(props["Link"], {"url": "https://omega.io/1"})
        self.assertEqual(props["Posted on"], {"date": {"start": "2026-12-10"}})
        self.assertEqual(props["Status"], {"select": {"name": "Active"}})
        self.assertEqual(props["Model"], {"select": {"name": "Remote"}})
        self.assertEqual(props["Seniority"], {"select": {"name": "Senior"}})
        self.assertEqual(props["Contract"], {"select": {"name": "CLT"}})
        self.assertEqual(props["Sector"], {"select": {"name": "Fintech"}})
        self.assertEqual(props["Technologies"], {"multi_select": [{"name": "Swift"}]})
        self.assertEqual(props["Country"], {"multi_select": [{"name": "Brazil"}, {"name": "United States"}, {"name": "Canada"}]})
        self.assertIn("Checked on", props)
        self.assertNotIn("Pay", props)

    def test_title_gets_the_company_when_the_card_has_only_the_role(self):
        props = create.properties({"title": "iOS Dev", "empresa": "Acme"})
        self.assertEqual(props["Title"]["title"][0]["text"]["content"], "Acme → iOS Dev")

    def test_closed_card_and_the_databases_own_option_name(self):
        self.assertEqual(create.properties({"title": "A → B", "status": "closed"})["Status"], {"select": {"name": "Closed"}})
        self.assertEqual(create.properties({"title": "A → B", "status": "Closed"})["Status"], {"select": {"name": "Closed"}})

    def test_an_option_in_another_case_is_the_same_option(self):
        self.assertEqual(create.properties({"title": "A → B", "modelo": "HYBRID"})["Model"], {"select": {"name": "Hybrid"}})

    def test_page_body_uses_the_default_texts(self):
        calls = []

        def fake(path, method="GET", body=None):
            calls.append((method, path, body))
            return {"id": "new1", "url": "https://n/new1", "results": []}

        with mock.patch.object(create, "api", fake):
            create.create(CARD)
        body = calls[0][2]
        text = json.dumps(body["children"], ensure_ascii=False)
        for word in ("Overview", "Must-haves", "Job description", "Links by country", "Republished from: ", "Country / place"):
            self.assertIn(word, text)
        self.assertEqual(body["parent"]["data_source_id"], OPP_ID)


class ConfiguredPayloadTest(ProfileCase):
    notion = {"data_sources": {"opportunities": OPP_ID}, "names": NAMES}

    def test_renamed_and_retyped_properties(self):
        props = create.properties(CARD)
        self.assertEqual(props["Vaga"]["title"][0]["text"]["content"], "Omega → Senior iOS Engineer")
        self.assertEqual(props["Empresa"]["rich_text"][0]["text"]["content"], "Omega")
        self.assertEqual(props["Status"], {"status": {"name": "Ative"}})
        self.assertEqual(props["Contrato"], {"multi_select": [{"name": "CLT"}]})
        self.assertEqual(props["Model"], {"select": {"name": "Remoto"}})
        self.assertNotIn("Title", props)

    def test_card_with_the_databases_own_option_name_passes_through(self):
        self.assertEqual(create.properties({"title": "A → B", "modelo": "Híbrido"})["Model"], {"select": {"name": "Híbrido"}})

    def test_page_body_uses_the_configured_texts(self):
        calls = []
        with mock.patch.object(create, "api", lambda path, method="GET", body=None: calls.append(body) or {"id": "n", "url": "u", "results": []}):
            create.create(CARD)
        text = json.dumps(calls[0]["children"], ensure_ascii=False)
        self.assertIn("Descrição da vaga", text)
        self.assertIn("Obrigatório", text)

    def test_english_card_keys_are_accepted(self):
        from notion_schema import normalize_card
        props = create.properties(normalize_card({"title": "A → B", "company": "A", "country": ["Brazil"], "model": "remote"}))
        self.assertEqual(props["Empresa"]["rich_text"][0]["text"]["content"], "A")
        self.assertEqual(props["Model"], {"select": {"name": "Remoto"}})


class CountryAliasTest(ProfileCase):
    rules = "| Country aliases | `Estados Unidos, USA -> EUA` |\n"

    def test_aliases_come_from_the_profile(self):
        self.assertEqual(create.countries_of(["Estados Unidos", "USA", " Brasil ", ""]), ["EUA", "Brasil"])


class MissingPropertyTest(ProfileCase):
    def test_create_stops_before_writing_when_the_database_differs(self):
        live = {"properties": {"Name": {"type": "title"}}}
        os.makedirs(os.path.join(self.tmp, "run", "cards"))
        with mock.patch.object(create, "api", lambda *a, **k: live), \
                mock.patch.object(create, "index_items", lambda: []), \
                mock.patch("sys.argv", ["create_opportunities.py", os.path.join(self.tmp, "run")]):
            with self.assertRaises(SystemExit) as error:
                create.main()
        self.assertIn("key 'title': no property named 'Title'", str(error.exception))


if __name__ == "__main__":
    unittest.main()
