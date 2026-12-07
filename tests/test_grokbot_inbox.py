"""Grok Bot inbox reader and report fixtures."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = ROOT / "work-with-grokbot" / "skills" / "work-with-grokbot"
SCRIPTS = SKILL_ROOT / "scripts"
FIXTURES = SKILL_ROOT / "tests" / "fixtures"


def run_inbox(*args, env=None, home=None):
    full_env = {**os.environ, "GROKBOT_BOT": "claudey", **(env or {})}
    if home is not None:
        full_env["HOME"] = str(home)
    return subprocess.run(
        [str(SCRIPTS / "inbox.sh"), *args],
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


class GrokbotInboxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.inbox = self.home / ".claude" / "grokbot-inbox" / "claudey"
        self.inbox.mkdir(parents=True)

    def seed(self, name: str, fixture: str) -> Path:
        dest = self.inbox / name
        shutil.copy(FIXTURES / fixture, dest)
        return dest

    def test_list_parses_id_status_task(self):
        self.seed("20251207T120000-ab12.md", "sample-done.md")
        proc = run_inbox("list", home=self.home)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1)
        rid, status, task = lines[0].split("\t", 2)
        self.assertEqual(rid, "20251207T120000-ab12")
        self.assertEqual(status, "done")
        self.assertIn("staging login", task)

    def test_show_prints_full_report(self):
        self.seed("20251207T120000-ab12.md", "sample-done.md")
        proc = run_inbox("show", "20251207T120000-ab12", home=self.home)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("status: done", proc.stdout)
        self.assertIn("**Pass.**", proc.stdout)

    def test_wait_returns_when_terminal_status(self):
        report = self.inbox / "20251207T120000-ab12.md"
        shutil.copy(FIXTURES / "sample-accepted.md", report)
        proc = subprocess.Popen(
            [str(SCRIPTS / "inbox.sh"), "wait", "20251207T120000-ab12", "30"],
            env={**os.environ, "HOME": str(self.home), "GROKBOT_INBOX_POLL_SECS": "1"},
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            shutil.copy(FIXTURES / "sample-done.md", report)
            out, err = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            self.fail("wait did not complete")
        self.assertEqual(proc.returncode, 0, err)
        self.assertIn("status: done", out)

    def test_send_missing_config_errors(self):
        proc = subprocess.run(
            [str(SCRIPTS / "send.sh"), "dry run"],
            env={**os.environ, "HOME": str(self.home)},
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("webhook-url", proc.stderr)


if __name__ == "__main__":
    unittest.main()