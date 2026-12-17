"""sources_read.py by its command line: a sources page in, the counts out."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "job-sweep" / "scripts" / "sources_read.py"

PAGE = """# Sources

| Source | Frequency | Last run | Notes |
|---|---|---|---|
| LinkedIn | daily | 2026-12-16 | |

| Source | Active | Last run | Notes |
|---|---|---|---|
| Acme | on | 2026-12-17 | a \\| b |
| Beta | on | 2026-12-16 | |
| Gamma | off | 2026-12-17 | |
| Delta | Ativado | 2026-12-17T07:00 | |
| | | | |

| Company | Board | Why |
|---|---|---|
| Zed | x | y |
"""


def cli(*args):
    out = subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args], capture_output=True, text=True)
    return json.loads(out.stdout)


class SourcesRead(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.page = Path(tmp.name) / "sources.md"
        self.page.write_text(PAGE, encoding="utf-8")

    def test_counts_active_sources_read_on_the_date(self):
        # The first table has no activation column, so its row counts as active.
        self.assertEqual(cli("2026-12-17", self.page), {"read": 2, "active": 4, "total": 5})

    def test_custom_column_names(self):
        page = Path(self.page.parent) / "fontes.md"
        page.write_text("| Fonte | Ativação | Última execução |\n|---|---|---|\n| A | Ativado | 2026-12-17 |\n"
                        "| B | Desativado | 2026-12-17 |\n", encoding="utf-8")
        got = cli("2026-12-17", page, "--active-col", "Ativação", "--last-run-col", "Última execução")
        self.assertEqual(got, {"read": 1, "active": 1, "total": 2})


if __name__ == "__main__":
    unittest.main()
