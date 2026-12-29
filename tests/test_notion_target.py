import unittest

from notion_support import ProfileCase

import target_rule
from target_rule import Target, read_rows

ANDROID_RULES = """# Rules

## Targeting

| Criterion | Rule |
|---|---|
| Role focus | native Android |

| Script setting | Value |
|---|---|
| Target terms (words that make a title your target) | `android`, `kotlin`, jetpack compose |
| Other-stack terms (a title with one and no target term is dropped) | `swift`, `ios`, `flutter` |
| Excluded terms (dropped even with a target term) | `unity` |
| Ambiguous terms | KOTLIN: android, mobile |
| Excluded title words | e.g. `qa` |
| Summary language | `Portuguese` |
| Country aliases | `USA, US -> United States; Brasil -> Brazil` |
"""


class TargetFromProfileTest(ProfileCase):
    rules = ANDROID_RULES

    def test_rows_are_read_by_label_and_examples_are_ignored(self):
        rows = read_rows(self.profile + "/rules.md")
        self.assertEqual(rows["include"], "`android`, `kotlin`, jetpack compose")
        self.assertEqual(rows["language"], "Portuguese")
        self.assertNotIn("exclude_title", rows)

    def test_a_non_ios_target(self):
        target = target_rule.load()
        self.assertEqual(target.include, ["android", "kotlin", "jetpack compose"])
        self.assertTrue(target.is_target_role("Senior Android Engineer"))
        self.assertTrue(target.is_target_role("Kotlin Developer (Remote)"))
        self.assertTrue(target.is_target_role("Android & iOS Developer"))
        self.assertFalse(target.is_target_role("iOS Developer"))
        self.assertFalse(target.is_target_role("Android Unity Developer"))
        self.assertTrue(target.is_target_role("Android QA Engineer"))  # the row still holds the template's example

    def test_excluded_title_words_drop_the_other_roles_of_the_target(self):
        with open(self.profile + "/rules.md", "w", encoding="utf-8") as f:
            f.write(self.rules.replace("e.g. `qa`", "`qa`, `sales`"))
        target = target_rule.load()
        self.assertTrue(target.is_target_role("Senior Android Engineer"))
        self.assertFalse(target.is_target_role("Android QA Engineer"))
        self.assertFalse(target.is_target_role("Android Sales Manager"))

    def test_another_profession_needs_only_another_profile(self):
        with open(self.profile + "/rules.md", "w", encoding="utf-8") as f:
            f.write("| Target terms | `recruiter`, `talent acquisition` |\n| Excluded title words | `intern` |\n")
        target = target_rule.load()
        for title in ("Senior Recruiter", "Talent Acquisition Manager", "Recruiter - Sales Hiring"):
            self.assertTrue(target.is_target_role(title), title)
        for title in ("Senior Android Engineer", "Recruiter Intern"):
            self.assertFalse(target.is_target_role(title), title)

    def test_other_stack_only_drops_a_title_with_no_target_term(self):
        target = target_rule.load()
        self.assertTrue(target.other_stack_only("Senior iOS Engineer"))
        self.assertTrue(target.other_stack_only("Flutter Developer"))
        self.assertFalse(target.other_stack_only("iOS and Android Developer"))
        self.assertFalse(target.other_stack_only("Backend Engineer"))

    def test_ambiguous_term_needs_a_companion_word(self):
        target = target_rule.load()
        self.assertFalse(target.is_target_role("KOTLIN Payments Engineer") and not target.include)
        self.assertTrue(target.is_target_role("Kotlin Developer"))
        self.assertTrue(target.is_target_role("KOTLIN Mobile Developer"))
        self.assertFalse(target.is_target_role("KOTLIN Engineer"))

    def test_language_and_country_aliases_replace_the_defaults(self):
        target = target_rule.load()
        self.assertEqual(target.language, "Portuguese")
        self.assertEqual(target.country("Brasil"), "Brazil")
        self.assertEqual(target.country("US"), "United States")
        self.assertEqual(target.country("UK"), "UK")


class DefaultsTest(ProfileCase):
    def test_no_rules_means_no_stack_filter(self):
        target = target_rule.load()
        self.assertTrue(target.is_target_role("Senior Rust Engineer"))
        self.assertFalse(target.other_stack_only("Android Developer"))
        self.assertEqual(target.language, "English")

    def test_default_aliases(self):
        self.assertEqual(target_rule.load().country("USA"), "United States")

    def test_a_term_of_four_letters_or_more_also_matches_its_plural(self):
        target = Target({"include": "nurse, recruiter", "exclude_title": "intern, home health aide"})
        for title in ("Nurses - Night Shift", "Technical Recruiters", "Registered Nurse"):
            self.assertTrue(target.is_target_role(title), title)
        for title in ("Nurse Interns", "Nurses and Home Health Aides", "Nursery Assistant"):
            self.assertFalse(target.is_target_role(title), title)

    def test_short_terms_and_terms_ending_in_a_symbol_have_no_plural(self):
        self.assertFalse(target_rule.any_term(["ios", "app", "c++"], "IOSS apps C++s"))

    def test_an_ambiguous_term_in_the_plural_still_needs_its_companion(self):
        target = Target({"include": "swift", "ambiguous": "SWIFT: ios"})
        self.assertFalse(target.is_target_role("Analyst, SWIFTs and payments"))
        self.assertTrue(target.is_target_role("Swifts wanted"))

    def test_terms_match_whole_words_with_flexible_separators(self):
        target = Target({"include": "objective-c, .net maui, ios"})
        self.assertTrue(target.has_target_term("Objective C developer"))
        self.assertTrue(target.has_target_term("Senior .NET MAUI Engineer"))
        self.assertTrue(target.has_target_term("iOS"))
        self.assertFalse(target.has_target_term("Biosphere engineer"))


if __name__ == "__main__":
    unittest.main()
