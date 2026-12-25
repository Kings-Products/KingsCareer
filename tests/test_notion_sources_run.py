"""The Notion wrapper hands the run's options over to the plugin's runner."""
import sys
import unittest
from unittest import mock

from notion_support import ProfileCase

import sources


class SourcesRunOptions(ProfileCase):
    def args(self, *extra):
        with mock.patch.object(sys, "argv", ["sources.py", "run", "--out", "x", "--terms", "a,b", *extra]), \
                mock.patch.object(sources, "path_of", lambda name: name), \
                mock.patch.object(sources.subprocess, "run", return_value=mock.Mock(returncode=0)) as ran:
            with self.assertRaises(SystemExit):
                sources.main()
        return ran.call_args[0][0]

    def test_the_terms_for_large_boards_reach_the_runner_only_when_given(self):
        self.assertNotIn("--board-terms", self.args())
        given = self.args("--board-terms", "a")
        self.assertEqual(given[given.index("--board-terms") + 1], "a")


if __name__ == "__main__":
    unittest.main()
