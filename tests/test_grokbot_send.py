"""send.sh with a fake curl that records the call, and with the real curl against a server on this machine."""
import http.server
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import time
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

    def test_a_url_that_is_not_https_is_refused_before_curl_runs(self):
        for url in ("http://example.invalid/hook-token", "ftp://example.invalid/hook-token",
                    "example.invalid/hook-token", "https://user@example.invalid/hook-token",
                    'https://example.invalid/hook-token\nurl = "http://example.invalid/"'):
            with self.subTest(url=url):
                self.env["GROKBOT_WEBHOOK_URL"] = url
                r = self.send("--", "x")
                self.assertEqual(r.returncode, 1)
                self.assertIn("https", r.stderr)
                self.assertNotIn("hook-token", r.stdout + r.stderr)
                self.assertFalse(self.out.exists())

    def test_the_secret_and_the_text_are_in_no_command_line_or_log(self):
        # Every program that send.sh can start is replaced by one that logs its arguments and then runs the real one.
        log = Path(self.tmp.name) / "argv.log"
        for name in ("curl", "jq", "sed", "tr", "cat", "mktemp", "rm", "hostname", "date", "od"):
            real = Path(self.tmp.name) / "bin/curl" if name == "curl" else shutil.which(name)
            if name == "curl":
                real = real.rename(Path(self.tmp.name) / "real-curl")
            elif not real:
                continue
            tool = Path(self.tmp.name) / "bin" / name
            tool.write_text(f'#!/bin/bash\nprintf "%s\\n" "{name}" "$@" >> "{log}"\nexec "{real}" "$@"\n')
            tool.chmod(0o755)
        task = Path(self.tmp.name) / "task.txt"
        task.write_text('PRIVATE-TASK "quoted"\nsecond line\n')
        self.env["SHELLOPTS"] = "xtrace"
        r = self.send("--context", "PRIVATE-CONTEXT", "--task-file", str(task))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.payload()["task"], 'PRIVATE-TASK "quoted"\nsecond line')
        self.assertEqual(self.payload()["context"], "PRIVATE-CONTEXT")
        seen = log.read_text()
        self.assertIn("curl\n", seen)
        self.assertIn("jq\n", seen)
        for private in ("PRIVATE-TASK", "not-a-real-secret", "example.invalid"):
            self.assertNotIn(private, seen + r.stdout + r.stderr)
        self.assertNotIn("PRIVATE-CONTEXT", seen)


class Hook(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.requests.append((self.path, self.headers["Authorization"], json.loads(body)))
        self.server.user_file = self.headers["X-From-User-File"]
        if self.server.answer is None:
            self.server.release.wait(20)
            return
        self.send_response(self.server.answer)
        if self.server.answer == 302:
            self.send_header("Location", "/elsewhere")
        self.end_headers()

    def log_message(self, *args):
        pass


class SendOutcomeTest(unittest.TestCase):
    """The real curl, with --mock: a server on 127.0.0.1 and a made-up secret."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hook)
        self.server.requests, self.server.answer, self.server.release = [], 202, threading.Event()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.release.set)
        self.url = f"http://127.0.0.1:{self.server.server_port}/hook"
        # A curl user file that would send the request to another place, and a proxy that does not exist.
        (Path(tmp.name) / ".curlrc").write_text('header = "X-From-User-File: 1"\nproxy = "http://127.0.0.1:1"\n')
        self.env = {**os.environ, "HOME": tmp.name, "GROKBOT_TIMEOUT_SECS": "1", "http_proxy": "http://127.0.0.1:1", "no_proxy": "", "NO_PROXY": "",
                    "GROKBOT_WEBHOOK_SECRET": "configured-secret", "GROKBOT_WEBHOOK_URL": "https://example.invalid/hook"}

    def send(self, url=None):
        return subprocess.run([str(SEND), "--mock", url or self.url, "--id", "test-1", "--", "x"],
                              env=self.env, text=True, capture_output=True, timeout=15)

    def test_a_2xx_is_queued(self):
        r = self.send()
        self.assertEqual((r.returncode, r.stdout), (0, "test-1\n202\n"), r.stderr)
        (path, secret, body), = self.server.requests
        self.assertEqual((path, body["id"], body["task"]), ("/hook", "test-1", "x"))
        self.assertTrue(secret.startswith("Bearer "))
        self.assertIsNone(self.server.user_file, "the user's curl settings must not change the request")
        self.assertNotIn("configured-secret", secret, "a mock never gets the real secret")

    def test_a_refusal_is_not_queued_and_a_redirect_is_not_followed(self):
        for status in (302, 401, 404, 422):
            with self.subTest(status=status):
                self.server.answer = status
                r = self.send()
                self.assertEqual((r.returncode, r.stdout), (1, ""))
                self.assertIn(f"HTTP {status}", r.stderr)
                self.assertIn("not queued", r.stderr)
        self.assertEqual({path for path, _, _ in self.server.requests}, {"/hook"})

    def test_a_timeout_or_server_error_is_unknown_with_the_same_id(self):
        for status in (None, 500, 504):
            with self.subTest(status=status):
                self.server.answer = status
                start = time.monotonic()
                r = self.send()
                self.assertLess(time.monotonic() - start, 10)
                self.assertEqual((r.returncode, r.stdout), (3, "test-1\nunknown\n"))
                self.assertNotIn("not queued", r.stderr)
                self.assertEqual(self.server.requests[-1][2]["id"], "test-1")

    def test_a_server_that_is_not_there_got_nothing(self):
        self.server.shutdown()
        self.server.server_close()
        r = self.send()
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("not queued", r.stderr)

    def test_mock_takes_this_machine_only(self):
        for url in ("http://example.invalid/", "http://127.0.0.1:80@example.invalid/", "http://127.0.0.1.example.invalid:80/"):
            with self.subTest(url=url):
                r = self.send(url)
                self.assertEqual(r.returncode, 1)
                self.assertIn("127.0.0.1", r.stderr)


if __name__ == "__main__":
    unittest.main()
