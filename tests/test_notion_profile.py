import importlib
import os
import sys
import types
import unittest

from notion_support import OPP_ID, ProfileCase

import career_profile


class DataSourceIdTest(ProfileCase):
    def test_id_is_read(self):
        self.assertEqual(career_profile.data_source("opportunities"), OPP_ID)

    def test_placeholder_and_empty_ids_are_not_set(self):
        self.write_notion({"data_sources": {"opportunities": "<id of your Opportunities data source>", "sources": " "}})
        self.assertIsNone(career_profile.data_source_or_none("opportunities"))
        self.assertIsNone(career_profile.data_source_or_none("sources"))
        with self.assertRaises(SystemExit) as error:
            career_profile.data_source("opportunities")
        self.assertIn("notion.json", str(error.exception))

    def test_missing_file_is_not_set(self):
        os.remove(os.path.join(self.profile, "notion.json"))
        self.assertIsNone(career_profile.data_source_or_none("opportunities"))


class SharedResolverTest(ProfileCase):
    def test_profile_dir_comes_from_the_shared_module_when_it_exists(self):
        fake = types.ModuleType("career_profile_path")
        fake.profile_dir = lambda: "/shared/profile"
        sys.modules["career_profile_path"] = fake
        try:
            importlib.reload(career_profile)
            self.assertEqual(career_profile.profile_dir(), "/shared/profile")
        finally:
            del sys.modules["career_profile_path"]
            importlib.reload(career_profile)

    def test_profile_dir_follows_the_environment_variable(self):
        self.assertTrue(career_profile.profile_dir() == self.profile)


if __name__ == "__main__":
    unittest.main()
