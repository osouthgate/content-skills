"""send.sh --reply-to (courier doorbell), with a fake curl that records the payload."""
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEND = ROOT / "work-with-grokbot" / "skills" / "work-with-grokbot" / "scripts" / "send.sh"

FAKE_CURL = """#!/usr/bin/env bash
# Copy the --data-binary @file payload to $FAKE_CURL_OUT and answer 202.
for a in "$@"; do
  case "$a" in @*) cp "${a#@}" "$FAKE_CURL_OUT" ;; esac
done
printf 202
"""


class SendReplyToTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        bin_dir = Path(self.tmp.name) / "bin"
        bin_dir.mkdir()
        curl = bin_dir / "curl"
        curl.write_text(FAKE_CURL)
        curl.chmod(curl.stat().st_mode | stat.S_IXUSR)
        self.out = Path(self.tmp.name) / "payload.json"
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "FAKE_CURL_OUT": str(self.out),
            "HOME": self.tmp.name,
            "GROKBOT_BOT": "claudey",
            "GROKBOT_WEBHOOK_URL": "https://example.invalid/hook",
            "GROKBOT_WEBHOOK_SECRET": "not-a-real-secret",
        }

    def send(self, *args):
        return subprocess.run([str(SEND), *args], env=self.env, text=True, capture_output=True, check=False)

    def payload(self):
        return json.loads(self.out.read_text())

    def test_default_reply_to_is_the_local_inbox(self):
        r = self.send("--", "do a thing")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.payload()["reply_to"], "~/.claude/grokbot-inbox/claudey/")

    def test_reply_to_gets_the_generated_id(self):
        r = self.send("--reply-to", "dropbox:/agent-courier/results/<id>.md", "--", "do a thing")
        self.assertEqual(r.returncode, 0, r.stderr)
        rid = r.stdout.split()[0]
        self.assertEqual(self.payload()["reply_to"], f"dropbox:/agent-courier/results/{rid}.md")
        self.assertEqual(self.payload()["id"], rid)

    def test_reply_to_gets_a_given_id(self):
        r = self.send("--id", "20261207T170300-ab12", "--reply-to", "dropbox:/agent-courier/results/<id>.md", "--", "x")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.payload()["reply_to"], "dropbox:/agent-courier/results/20261207T170300-ab12.md")

    def test_reply_to_without_id_is_refused_and_nothing_is_sent(self):
        r = self.send("--reply-to", "dropbox:/agent-courier/results/fixed.md", "--", "x")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("<id>", r.stderr)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
