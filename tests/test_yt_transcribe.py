"""yt_transcribe.py --summarizer ollama: the transcript stays on this machine unless the user permits another one."""
import http.server
import json
import os
from pathlib import Path
import shutil
import site
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "youtube-transcript/skills/youtube-transcript/scripts/yt_transcribe.py"
REMOTE = "http://models.example:11434"  # never contacted: the tests set a proxy on loopback that answers for it
CHAT = [("GET", "/api/tags"), ("POST", "/api/chat")]


class FakeOllama(http.server.ThreadingHTTPServer):
    """Answers as Ollama does, on loopback. It can also stand in for a proxy, which gets the full URL as the path."""

    def __init__(self, redirects=None, models=None):
        self.requests, self.bodies, self.redirects = [], [], redirects or {}
        self.models = models or [{"name": "fake-model"}]
        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server_port}"


class Handler(http.server.BaseHTTPRequestHandler):
    def answer(self):
        self.server.bodies.append(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
        self.server.requests.append((self.command, self.path))
        target = next((to for end, to in self.server.redirects.items() if self.path.endswith(end)), None)
        body = {"models": self.server.models} if self.command == "GET" else {"message": {"content": "A fake summary."}}
        self.send_response(307 if target else 200)
        if target:
            self.send_header("Location", target)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    do_GET = do_POST = answer

    def log_message(self, *args):
        pass


class OllamaSummaryTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        (self.folder / "talk.txt").write_text("FAKE TRANSCRIPT", encoding="utf-8")

    def fake(self, redirects=None, models=None):
        server = FakeOllama(redirects, models)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def summarize(self, *more, proxy=None, **env):
        """Run the script alone. Every test that names another machine sets a proxy on loopback, so no request can leave this one."""
        clean = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy") and k != "OLLAMA_HOST"}
        clean.update(HOME=str(self.folder), PYTHONUSERBASE=site.getuserbase(), **env)
        if proxy:
            clean.update(http_proxy=proxy.url, https_proxy=proxy.url)
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--file", "talk.txt", "--output-dir", "out", "--summary", "--summarizer", "ollama", *more],
            cwd=self.folder, env=clean, capture_output=True, text=True, timeout=60)

    def summary(self):
        path = self.folder / "out/talk.summary.md"
        return path.read_text().strip() if path.exists() else None

    def test_a_local_host_gets_the_transcript_and_a_proxy_setting_does_not_carry_it_away(self):
        for source in ("option", "environment"):
            with self.subTest(source=source):
                shutil.rmtree(self.folder / "out", ignore_errors=True)
                local, proxy = self.fake(), self.fake()
                run = (self.summarize("--ollama-host", local.url, proxy=proxy) if source == "option"
                       else self.summarize(proxy=proxy, OLLAMA_HOST=local.url))
                self.assertEqual(proxy.requests, [])
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(local.requests, CHAT)
                self.assertIn("FAKE TRANSCRIPT", local.bodies[1])
                self.assertEqual(self.summary(), "A fake summary.")

    def test_another_machine_gets_no_request_without_permission(self):
        def dotenv(proxy):
            (self.folder / ".env").write_text(f"OLLAMA_HOST={REMOTE}\n")
            self.addCleanup((self.folder / ".env").unlink)
            return self.summarize(proxy=proxy)

        for source, start in {"environment": lambda proxy: self.summarize(proxy=proxy, OLLAMA_HOST=REMOTE),
                              "option": lambda proxy: self.summarize("--ollama-host", REMOTE, proxy=proxy),
                              ".env": dotenv}.items():
            with self.subTest(source=source):
                proxy = self.fake()
                run = start(proxy)
                self.assertEqual(proxy.requests, [])
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn("models.example", run.stderr)
                self.assertIn("--allow-remote-ollama", run.stderr)
                self.assertFalse((self.folder / "out").exists(), "it stops before any work")

    def test_a_host_that_only_looks_local_is_refused(self):
        for host in ("http://127.0.0.1@models.example", "http://models.example\\@127.0.0.1", "http://127.0.0.1.models.example"):
            with self.subTest(host=host):
                proxy = self.fake()
                run = self.summarize("--ollama-host", host, proxy=proxy)
                self.assertEqual(proxy.requests, [])
                self.assertEqual(run.returncode, 2, run.stderr)

    def test_a_redirect_is_not_followed(self):
        for path in ("/api/tags", "/api/chat"):
            with self.subTest(path=path):
                other = self.fake()
                local = self.fake({path: other.url + path})
                run = self.summarize("--ollama-host", local.url)
                self.assertEqual(other.requests, [])
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertIn("redirect", run.stderr)
                self.assertIsNone(self.summary())

    def test_another_machine_is_used_and_named_when_the_user_permits_it(self):
        proxy = self.fake()
        run = self.summarize("--ollama-host", REMOTE, "--allow-remote-ollama", proxy=proxy)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(proxy.requests, [(method, REMOTE + path) for method, path in CHAT])
        self.assertIn("FAKE TRANSCRIPT", proxy.bodies[1])
        self.assertIn("models.example:11434", run.stderr)
        self.assertEqual(self.summary(), "A fake summary.")

    def test_a_cloud_model_gets_the_transcript_only_with_permission(self):
        cloud = [{"name": "tiny:cloud", "size": 1}, {"name": "tiny:20b-cloud", "size": 2},
                 {"name": "alias:latest", "size": 3, "remote_host": "https://ollama.com:443"}]
        models = [*cloud, {"name": "local:latest", "size": 9}]

        for name, used in (("auto", "local:latest"), ("local", "local")):
            with self.subTest(name=name):
                local = self.fake(models=models)
                run = self.summarize("--ollama-host", local.url, "--ollama-model", name)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(json.loads(local.bodies[1])["model"], used)
                self.assertNotIn("ollama.com", run.stderr)
        # "library/alias" is another way to write "alias". The list does not show it, so the script cannot know where it runs.
        for name, listed, words in (("auto", cloud, "no local models"), ("alias", models, "ollama.com"), ("tiny:cloud", models, "ollama.com"),
                                    ("Unlisted:20B-Cloud", models, "ollama.com"), ("library/alias", models, "ollama list")):
            with self.subTest(refused=name):
                local = self.fake(models=listed)
                run = self.summarize("--ollama-host", local.url, "--ollama-model", name)
                self.assertEqual(local.requests, CHAT[:1])
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertIn(words, run.stderr)
        for name in ("auto", "alias", "unlisted:20b-cloud"):
            with self.subTest(permitted=name):
                local = self.fake(models=models)
                run = self.summarize("--ollama-host", local.url, "--ollama-model", name, "--allow-remote-ollama")
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(local.requests, CHAT)
                self.assertIn("runs at ollama.com", run.stderr)

    def test_other_ways_to_write_this_machine_are_accepted(self):
        local, proxy = self.fake(), self.fake()
        for host in ("http://0.0.0.0", "HTTP://127.0.0.1", "http://LOCALHOST"):
            with self.subTest(host=host):
                local.requests.clear()
                run = self.summarize("--ollama-host", f"{host}:{local.server_port}", proxy=proxy)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(local.requests, CHAT)
        run = self.summarize("--ollama-host", "http://[::]:1", proxy=proxy)  # nothing listens there
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("'::1'", run.stderr)
        self.assertEqual(proxy.requests, [])

    def test_a_malformed_host_is_a_usage_error(self):
        for host in ("http://[evil", "http://localhost:port", "http://", "localhost:11434"):
            with self.subTest(host=host):
                run = self.summarize("--ollama-host", host)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn("must be an http:// or https:// URL", run.stderr)
                self.assertNotIn("Traceback", run.stderr)

    def test_a_remote_host_setting_does_not_stop_a_run_that_makes_no_ollama_summary(self):
        proxy = self.fake()
        run = self.summarize("--transcribe-only", proxy=proxy, OLLAMA_HOST=REMOTE)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(proxy.requests, [])


if __name__ == "__main__":
    unittest.main()
