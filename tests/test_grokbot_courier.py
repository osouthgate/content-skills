"""Agent courier file maker and checker (work-with-grokbot/scripts/courier.py)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COURIER = ROOT / "work-with-grokbot" / "skills" / "work-with-grokbot" / "scripts" / "courier.py"


def run(*args, stdin=None):
    return subprocess.run(
        [sys.executable, str(COURIER), *args],
        input=stdin, text=True, capture_output=True, check=False,
    )


class CourierTest(unittest.TestCase):
    def make(self, *args):
        out = run(*args)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def check(self, made):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / Path(made["path"]).name
            f.write_text(made["content"], encoding="utf-8")
            return run("check", str(f))

    def test_ask_round_trip_and_name(self):
        made = self.make("new-ask", "--from", "claude", "--to", "grok", "--ask", "Check staging", "--links", "PR 12")
        self.assertRegex(made["path"], r"^inbox/\d{8}T\d{6}-[0-9a-f]{4}--to-grok\.md$")
        self.assertIn("to: grok", made["content"])
        self.assertEqual(self.check(made).returncode, 0)

    def test_claim_and_result_check(self):
        ask = self.make("new-ask", "--from", "claude", "--to", "any", "--ask", "x")
        claim = self.make("new-claim", "--id", ask["id"], "--by", "codex")
        self.assertEqual(claim["path"], f"claims/{ask['id']}.md")
        self.assertEqual(self.check(claim).returncode, 0)
        res = self.make("new-result", "--id", ask["id"], "--from", "codex", "--status", "needs_user", "--result", "Need a login")
        self.assertEqual(res["path"], f"results/{ask['id']}.md")
        self.assertEqual(self.check(res).returncode, 0)

    def test_bad_status_is_refused(self):
        out = run("new-result", "--id", "20261207T170300-ab12", "--from", "grok", "--status", "ok", "--result", "x")
        self.assertNotEqual(out.returncode, 0)

    def test_secret_and_email_are_refused(self):
        token = "ghp_" + "a" * 30
        out = run("new-ask", "--from", "claude", "--to", "grok", "--ask", f"use {token}")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("secret", out.stderr)
        out = run("new-ask", "--from", "claude", "--to", "grok", "--ask", "mail jo@example.org")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("email", out.stderr)

    def test_check_fails_when_name_and_id_differ(self):
        made = self.make("new-ask", "--from", "claude", "--to", "grok", "--ask", "x")
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "20260101T000000-0000--to-grok.md"
            f.write_text(made["content"], encoding="utf-8")
            self.assertNotEqual(run("check", str(f)).returncode, 0)

    def test_default_expiry_and_flag_validation(self):
        made = self.make("new-ask", "--from", "claude", "--to", "grok", "--ask", "x")
        self.assertIn("expires: ", made["content"])
        bad = run("new-ask", "--from", "claude", "--to", "grok", "--ask", "x", "--expires", "tomorrow\nto: evil")
        self.assertNotEqual(bad.returncode, 0)
        bad = run("new-ask", "--from", "claude", "--to", "grok", "--ask", "x", "--retry-of", "abc\nto: evil")
        self.assertNotEqual(bad.returncode, 0)

    def test_check_fails_when_to_and_name_differ(self):
        made = self.make("new-ask", "--from", "claude", "--to", "grok", "--ask", "x")
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / f"{made['id']}--to-codex.md"
            f.write_text(made["content"], encoding="utf-8")
            self.assertNotEqual(run("check", str(f)).returncode, 0)

    def test_mine_keeps_only_my_asks_and_any(self):
        names = "\n".join([
            "20261207T170300-aaaa--to-grok.md",
            "20261207T170301-bbbb--to-codex.md",
            "20261207T170302-cccc--to-any.md",
            "notes.md",
        ])
        out = run("mine", "--me", "grok", stdin=names)
        self.assertEqual(out.stdout.split(), ["20261207T170300-aaaa--to-grok.md", "20261207T170302-cccc--to-any.md"])


if __name__ == "__main__":
    unittest.main()
