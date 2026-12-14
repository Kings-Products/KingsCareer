import importlib, os, sys, types, unittest

from notion_support import OPP_ID, ProfileCase

import career_profile


def resolve():
    """The resolver this module carries itself; once the plugin's shared resolver replaces it, these
    tests go with it."""
    return career_profile._profile_dir_fallback()


@unittest.skipUnless(hasattr(career_profile, "_profile_dir_fallback"), "the shared resolver is used")
class ProfileLocationTest(ProfileCase):
    def test_env_folder(self):
        self.assertEqual(resolve(), self.profile)

    def test_env_index_file_means_its_folder(self):
        os.environ["CAREER_PROFILE"] = os.path.join(self.profile, "README.md")
        self.assertEqual(resolve(), self.profile)

    def test_line_in_user_claude_md(self):
        del os.environ["CAREER_PROFILE"]
        os.makedirs(os.path.join(self.home, ".claude"))
        with open(os.path.join(self.home, ".claude", "CLAUDE.md"), "w") as f:
            f.write("# Notes\n- CAREER_PROFILE: `~/jobs/README.md` (private)\n")
        self.assertEqual(resolve(), os.path.join(self.home, "jobs"))

    def test_line_in_project_claude_md_wins_over_user_one(self):
        del os.environ["CAREER_PROFILE"]
        os.makedirs(os.path.join(self.home, ".claude"))
        with open(os.path.join(self.home, ".claude", "CLAUDE.md"), "w") as f:
            f.write("CAREER_PROFILE: /user/profile\n")
        with open(os.path.join(self.cwd, "CLAUDE.md"), "w") as f:
            f.write("CAREER_PROFILE: /project/profile\n")
        self.assertEqual(resolve(), "/project/profile")

    def test_default_folder(self):
        del os.environ["CAREER_PROFILE"]
        self.assertEqual(resolve(), os.path.join(self.home, ".kings-ai", "career"))

    def test_placeholder_is_ignored(self):
        os.environ["CAREER_PROFILE"] = "<path to your profile>"
        self.assertEqual(resolve(), os.path.join(self.home, ".kings-ai", "career"))

    def test_env_wins_over_claude_md(self):
        with open(os.path.join(self.cwd, "CLAUDE.md"), "w") as f:
            f.write("CAREER_PROFILE: /project/profile\n")
        self.assertEqual(resolve(), self.profile)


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

    def test_without_it_the_own_resolver_is_used(self):
        self.assertTrue(career_profile.profile_dir() == self.profile)


if __name__ == "__main__":
    unittest.main()
