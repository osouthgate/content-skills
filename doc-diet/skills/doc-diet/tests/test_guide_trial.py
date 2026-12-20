import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path


HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "shelf"
SCAN = HERE.parent / "scripts" / "doc_scan.py"


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.buttons = []
        self.label = None

    def handle_starttag(self, tag, attrs):
        if tag == "button":
            self.label = []

    def handle_data(self, data):
        if self.label is not None:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "button" and self.label is not None:
            self.buttons.append("".join(self.label).strip())
            self.label = None


class GuideTrial(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "shelf"
        shutil.copytree(FIXTURE, self.root)

    def run_fixture(self, script, *args):
        return subprocess.run(
            [sys.executable, "-I", str(script), *args],
            cwd=self.root,
            env={"PATH": ""},
            capture_output=True,
            text=True,
            timeout=5,
        )

    def test_structure_is_clean_but_the_documented_setup_fails(self):
        scan = self.run_fixture(SCAN, "--root", str(self.root), "--json")
        self.assertEqual(scan.returncode, 0, scan.stderr)
        report = json.loads(scan.stdout)
        for key in ("broken_links", "missing_paths", "empty_sections", "orphans", "markers"):
            self.assertEqual(report["totals"][key], 0, key)
        self.assertEqual(len(report["protected_blocks"]), 1)

        setup = self.run_fixture(self.root / "shelf.py", "setup", "--phrase", "riverbed")
        self.assertEqual(setup.returncode, 2)
        self.assertEqual(json.loads(setup.stdout), {"missing": "--profile"})
        self.assertEqual(
            (self.root / "README.md").read_bytes(), (FIXTURE / "README.md").read_bytes()
        )

    def test_the_enforced_phrase_limit_after_supplying_the_profile(self):
        flags = ("setup", "--profile", "workbench", "--phrase")
        short = self.run_fixture(self.root / "shelf.py", *flags, "riverbed123")
        boundary = self.run_fixture(self.root / "shelf.py", *flags, "riverbed1234")
        self.assertEqual(short.returncode, 2)
        self.assertEqual(json.loads(short.stdout), {"minimum_phrase_length": 12})
        self.assertEqual(boundary.returncode, 0)
        self.assertEqual(json.loads(boundary.stdout), {"ready": True})

    def test_the_home_screen_renders_the_current_control(self):
        screen = self.run_fixture(self.root / "shelf.py", "home")
        self.assertEqual(screen.returncode, 0)
        controls = Controls()
        controls.feed(screen.stdout)
        self.assertEqual(controls.buttons, ["Open shelf"])
