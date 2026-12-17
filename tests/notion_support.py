"""Shared fixtures for the Notion script tests: a temporary profile and page builders. No network, no real profile."""
import json
import os
import shutil
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "job-sweep", "scripts")
NOTION = os.path.join(SCRIPTS, "notion")
for path in (NOTION, SCRIPTS):
    if path not in sys.path:
        sys.path.insert(0, path)

OPP_ID = "11111111-1111-1111-1111-111111111111"
SRC_ID = "22222222-2222-2222-2222-222222222222"


class ProfileCase(unittest.TestCase):
    """Runs every test with CAREER_PROFILE, HOME and the working folder pointing at empty temporary folders."""

    notion = {"data_sources": {"opportunities": OPP_ID, "sources": SRC_ID}}
    rules = ""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.profile = os.path.join(self.tmp, "profile")
        self.home = os.path.join(self.tmp, "home")
        self.cwd = os.path.join(self.tmp, "cwd")
        for folder in (self.profile, self.home, self.cwd):
            os.makedirs(folder)
        self.write_notion(self.notion)
        if self.rules:
            self.write("rules.md", self.rules)
        self.saved = (dict(os.environ), os.getcwd())
        os.environ["CAREER_PROFILE"] = self.profile
        os.environ["HOME"] = self.home
        os.chdir(self.cwd)

    def tearDown(self):
        os.chdir(self.saved[1])
        os.environ.clear()
        os.environ.update(self.saved[0])
        shutil.rmtree(self.tmp)

    def write(self, name, text):
        with open(os.path.join(self.profile, name), "w", encoding="utf-8") as f:
            f.write(text)

    def write_notion(self, config):
        self.write("notion.json", json.dumps(config))


def rt(s):
    return {"type": "rich_text", "rich_text": [{"plain_text": s}] if s else []}


def title(s):
    return {"type": "title", "title": [{"plain_text": s}]}


def url(s):
    return {"type": "url", "url": s or None}


def ms(names):
    return {"type": "multi_select", "multi_select": [{"name": n} for n in names]}


def select(name, kind="select"):
    return {"type": kind, kind: {"name": name} if name else None}


def live(properties):
    """A data source as Notion returns it: `properties` maps a name to (type, option names)."""
    out = {}
    for name, (kind, options) in properties.items():
        out[name] = {"type": kind}
        if kind in ("select", "status", "multi_select"):
            out[name][kind] = {"options": [{"name": o} for o in options]}
    return {"properties": out}
