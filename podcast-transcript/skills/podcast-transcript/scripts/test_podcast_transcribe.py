#!/usr/bin/env python3

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).with_name("podcast_transcribe.py")
SPEC = importlib.util.spec_from_file_location("podcast_transcribe", SCRIPT)
assert SPEC and SPEC.loader
podcast = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(podcast)


RSS_FIXTURE = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:podcast="https://podcastindex.org/namespace/1.0">
  <channel>
    <title>Example Show</title>
    <item>
      <title>A Different Episode</title>
      <guid>older-guid</guid>
      <enclosure url="https://media.example/older.mp3" type="audio/mpeg" />
    </item>
    <item>
      <title>Why APIs Matter</title>
      <guid>target-guid</guid>
      <pubDate>Sun, 07 Sep 2026 08:00:00 GMT</pubDate>
      <podcast:transcript url="transcripts/apis.vtt" type="text/vtt" language="en" />
      <enclosure url="audio/apis.mp3" type="audio/mpeg" />
    </item>
  </channel>
</rss>
"""


class IdentifierTests(unittest.TestCase):
    def test_spotify_url_and_uri(self) -> None:
        expected = "7makk4oTQel546B0PZlDM5"
        self.assertEqual(podcast.spotify_episode_id(f"spotify:episode:{expected}"), expected)
        self.assertEqual(
            podcast.spotify_episode_id(
                f"https://open.spotify.com/intl-gb/episode/{expected}?si=abc"
            ),
            expected,
        )

    def test_apple_episode_id(self) -> None:
        self.assertEqual(
            podcast.apple_episode_id(
                "https://podcasts.apple.com/gb/podcast/example/id12345?i=67890"
            ),
            "67890",
        )

    def test_title_normalization(self) -> None:
        self.assertEqual(
            podcast.normalized_title("Episode #12 — Why APIs Matter!"),
            podcast.normalized_title("Ep 12: Why APIs Matter"),
        )
        self.assertEqual(
            podcast.normalized_title("100: NSO"),
            podcast.normalized_title("NSO"),
        )


class ResolverTests(unittest.TestCase):
    def test_parse_feed_finds_public_sources(self) -> None:
        show, episodes = podcast.parse_feed(RSS_FIXTURE, "https://feed.example/rss.xml")
        self.assertEqual(show, "Example Show")
        self.assertEqual(len(episodes), 2)
        target = episodes[1]
        self.assertEqual(target["audio_url"], "https://feed.example/audio/apis.mp3")
        self.assertEqual(
            target["transcripts"][0]["url"],
            "https://feed.example/transcripts/apis.vtt",
        )

    def test_choose_feed_episode_uses_title(self) -> None:
        _, episodes = podcast.parse_feed(RSS_FIXTURE, "https://feed.example/rss.xml")
        episode, score = podcast.choose_feed_episode(
            episodes, {"title": "Why APIs Matter"}, None
        )
        self.assertEqual(episode["guid"], "target-guid")
        self.assertEqual(score, 1.0)

    def test_choose_apple_candidate_requires_confidence(self) -> None:
        good = {
            "trackName": "Why APIs Matter",
            "collectionName": "Example Show",
            "episodeUrl": "https://media.example/apis.mp3",
            "trackTimeMillis": 3_600_000,
            "releaseDate": "2026-09-07T08:00:00Z",
        }
        bad = {
            "trackName": "A Totally Different Subject",
            "collectionName": "Other Show",
            "episodeUrl": "https://media.example/other.mp3",
        }
        expected = {
            "title": "Why APIs Matter",
            "podcast": "Example Show",
            "duration_ms": 3_600_000,
            "release_date": "2026-09-07",
        }
        with mock.patch.object(podcast, "apple_search_candidates", return_value=[bad, good]):
            selected, score = podcast.choose_apple_candidate(expected, "US", 0.86)
        self.assertEqual(selected, good)
        self.assertGreater(score, 0.99)

    def test_choose_apple_candidate_rejects_weak_match(self) -> None:
        candidate = {
            "trackName": "A Totally Different Subject",
            "collectionName": "Other Show",
            "episodeUrl": "https://media.example/other.mp3",
        }
        with mock.patch.object(
            podcast, "apple_search_candidates", return_value=[candidate]
        ):
            with self.assertRaises(podcast.ResolutionError):
                podcast.choose_apple_candidate(
                    {"title": "Why APIs Matter", "podcast": "Example Show"},
                    "US",
                    0.86,
                )

    def test_missing_openai_key_fails_before_audio_download(self) -> None:
        resolution = {
            "title": "Audio-only episode",
            "audio_url": "https://media.example/episode.mp3",
            "transcripts": [],
        }
        with tempfile.TemporaryDirectory() as temp_dir, mock.patch.object(
            podcast, "resolve_episode", return_value=resolution
        ), mock.patch.object(
            podcast, "ollama_model_installed", return_value=False
        ), mock.patch.object(
            podcast, "resolve_openai_api_key", return_value=None
        ), mock.patch.object(
            podcast, "download_file"
        ) as download:
            with self.assertRaisesRegex(RuntimeError, "No audio was downloaded"):
                podcast.main(
                    [
                        "https://open.spotify.com/episode/1vbROFe80yIFRPLTI2Krg4",
                        "--output-dir",
                        temp_dir,
                    ]
                )
        download.assert_not_called()


CANARY = "CANARY-private-bytes"
PUBLIC_IP = "93.184.216.34"


class FakeInternet:
    """One loopback server that stands in for public hosts, plus a private canary server.

    Names in `dns` resolve without a network. A connection to PUBLIC_IP goes to the
    stand-in server. Every other connection is real, so an unsafe fetch reaches the canary.
    """

    def __init__(self, test: unittest.TestCase) -> None:
        self.pages: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.dns = {"feed.example": [PUBLIC_IP], "cdn.example": [PUBLIC_IP]}
        self.requests: list[tuple[str, str, dict[str, str]]] = []
        self.public_port = self._serve(test, self._public_page)
        self.canary_hits: list[str] = []
        self.canary_port = self._serve(test, self._canary_page)
        self.real_connect = socket.create_connection
        self.real_lookup = socket.getaddrinfo
        for name, fake in (
            ("create_connection", self._connect), ("getaddrinfo", self._lookup)
        ):
            patcher = mock.patch.object(socket, name, fake)
            patcher.start()
            test.addCleanup(patcher.stop)

    def _serve(self, test: unittest.TestCase, page) -> int:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                status, headers, body = page(self)
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: object) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        test.addCleanup(server.server_close)
        test.addCleanup(server.shutdown)
        return server.server_port

    def _public_page(self, handler: BaseHTTPRequestHandler):
        host = handler.headers["Host"]
        self.requests.append((host, handler.path, dict(handler.headers)))
        path = handler.path.removeprefix(f"http://{host}")
        return self.pages.get(host + path, (404, {}, b""))

    def _canary_page(self, handler: BaseHTTPRequestHandler):
        self.canary_hits.append(handler.path)
        return 200, {"Content-Type": "text/plain"}, CANARY.encode()

    def _lookup(self, host, port, *args, **kwargs):
        if host in self.dns:
            answers = []
            for ip in self.dns[host]:
                answers += self.real_lookup(ip, port, *args, **kwargs)
            return answers
        if str(host).endswith(".example"):
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        return self.real_lookup(host, port, *args, **kwargs)

    def _connect(self, address, *args, **kwargs):
        host, port = address[:2]
        host = self.dns.get(host, [host])[0]
        if host == PUBLIC_IP:
            host, port = "127.0.0.1", self.public_port
        return self.real_connect((host, port), *args, **kwargs)


class UntrustedUrlTests(unittest.TestCase):
    def setUp(self) -> None:
        self.net = FakeInternet(self)
        self.canary_url = f"http://127.0.0.1:{self.net.canary_port}/secret.txt"
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        clean = {
            key: value for key, value in os.environ.items()
            if not key.lower().endswith("_proxy")
        }
        patcher = mock.patch.dict(os.environ, clean, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def publish(self, transcript: str = "", audio: str = "") -> None:
        tags = f'<podcast:transcript url="{transcript}" type="text/plain" />' if transcript else ""
        tags += f'<enclosure url="{audio}" type="audio/mpeg" />' if audio else ""
        self.net.pages["feed.example/rss.xml"] = (200, {"Content-Type": "text/xml"}, (
            '<rss xmlns:podcast="https://podcastindex.org/namespace/1.0"><channel>'
            f"<title>Show</title><item><title>One</title>{tags}</item></channel></rss>"
        ).encode())

    def run_cli(self, *arguments: str) -> str:
        """Run the command and return all that it printed and saved."""
        printed = io.StringIO()
        output = self.root / "out"
        shutil.rmtree(output, ignore_errors=True)
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            try:
                podcast.main([*arguments, "--output-dir", str(output)])
            except (RuntimeError, ValueError, OSError) as exc:
                print(f"Error: {exc}")
        saved = [path.read_text() for path in output.glob("*")] if output.exists() else []
        return "\n".join([printed.getvalue(), *saved])

    def assert_refused(self, result: str) -> None:
        self.assertNotIn(CANARY, result)
        self.assertEqual(self.net.canary_hits, [])
        self.assertIn("Error:", result)

    def test_feed_cannot_name_a_local_file(self) -> None:
        secret = self.root / "secret.txt"
        secret.write_text(CANARY)
        self.publish(transcript=secret.as_uri())
        self.assert_refused(self.run_cli("http://feed.example/rss.xml", "--published-only"))

    def test_feed_cannot_name_a_private_address(self) -> None:
        port = self.net.canary_port
        self.net.dns["inside.example"] = ["127.0.0.1"]
        self.net.dns["mixed.example"] = [PUBLIC_IP, "127.0.0.1"]
        for host in ("127.0.0.1", "127.1", "2130706433", "0.0.0.0", "localhost",
                     "[::ffff:127.0.0.1]", "inside.example", "mixed.example"):
            with self.subTest(host=host):
                self.publish(transcript=f"http://{host}:{port}/secret.txt")
                result = self.run_cli("http://feed.example/rss.xml", "--published-only")
                self.assert_refused(result)
                self.assertIn("not public", result)

    def test_redirect_cannot_reach_a_private_address(self) -> None:
        self.publish(transcript="moved.txt")
        self.net.pages["feed.example/moved.txt"] = (302, {"Location": self.canary_url}, b"")
        self.assert_refused(self.run_cli("http://feed.example/rss.xml", "--published-only"))

    def test_feed_url_cannot_redirect_to_a_private_address(self) -> None:
        self.net.pages["feed.example/rss.xml"] = (302, {"Location": self.canary_url}, b"")
        self.assert_refused(self.run_cli("http://feed.example/rss.xml"))

    def test_audio_cannot_reach_a_file_or_a_private_address(self) -> None:
        secret = self.root / "secret.mp3"
        secret.write_text(CANARY)
        for url in (secret.as_uri(), self.canary_url):
            with self.subTest(url=url), mock.patch.object(
                podcast, "resolve_transcriber", return_value="openai"
            ), mock.patch.object(
                podcast, "transcribe_media", side_effect=lambda path, *_: path.read_text()
            ) as provider:
                self.publish(audio=url)
                self.assert_refused(self.run_cli("http://feed.example/rss.xml"))
                provider.assert_not_called()

    def test_name_that_changes_its_address_is_looked_up_once(self) -> None:
        self.publish(transcript=f"http://rebind.example:{self.net.canary_port}/t.txt")
        self.net.pages[f"rebind.example:{self.net.canary_port}/t.txt"] = (200, {}, b"Hello")
        lookups = []
        lookup = socket.getaddrinfo

        def rebind(host, port, *args, **kwargs):
            if host == "rebind.example":
                lookups.append(host)
                host = PUBLIC_IP if len(lookups) == 1 else "127.0.0.1"
            return lookup(host, port, *args, **kwargs)

        with mock.patch.object(socket, "getaddrinfo", rebind):
            result = self.run_cli("http://feed.example/rss.xml", "--published-only")
        self.assertIn("Hello", result)
        self.assertEqual(self.net.canary_hits, [])

    def test_user_name_in_a_url_is_refused(self) -> None:
        self.publish(transcript="http://user:pass@cdn.example/t.txt")
        result = self.run_cli("http://feed.example/rss.xml", "--published-only")
        self.assertIn("user name", result)

    def test_public_transcript_and_audio_still_work(self) -> None:
        self.publish(transcript="t/one.txt")
        self.net.pages["feed.example/t/one.txt"] = (
            302, {"Location": "http://cdn.example/one.txt"}, b"")
        self.net.pages["cdn.example/one.txt"] = (200, {"Content-Type": "text/plain"}, b"Hello")
        self.assertIn("Hello", self.run_cli("http://feed.example/rss.xml"))

        self.publish(audio="a/one.mp3")
        self.net.pages["feed.example/a/one.mp3"] = (200, {"Content-Type": "audio/mpeg"}, b"sound")
        with mock.patch.object(
            podcast, "resolve_transcriber", return_value="openai"
        ), mock.patch.object(
            podcast, "transcribe_media", side_effect=lambda path, *_: "heard " + path.read_text()
        ):
            self.assertIn("heard sound", self.run_cli("http://feed.example/rss.xml"))

    def test_proxy_needs_consent_and_still_refuses_private_addresses(self) -> None:
        self.publish(transcript="t.txt")
        self.net.pages["feed.example/t.txt"] = (200, {}, b"Hello")
        proxy = {"http_proxy": f"http://127.0.0.1:{self.net.public_port}"}
        with mock.patch.dict(os.environ, proxy):
            result = self.run_cli("http://feed.example/rss.xml", "--published-only")
            self.assertIn("PODCAST_TRUST_PROXY", result)
            self.assertEqual(self.net.requests, [])
        with mock.patch.dict(os.environ, {**proxy, "PODCAST_TRUST_PROXY": "1"}):
            self.assertIn(
                "Hello", self.run_cli("http://feed.example/rss.xml", "--published-only")
            )
            self.publish(transcript=self.canary_url)
            self.assert_refused(
                self.run_cli("http://feed.example/rss.xml", "--published-only")
            )

    def test_redirect_to_another_origin_drops_the_authorization_header(self) -> None:
        self.net.pages["feed.example/api"] = (302, {"Location": "http://cdn.example/api"}, b"")
        self.net.pages["cdn.example/api"] = (200, {}, b"{}")
        podcast.http_json("http://feed.example/api", headers={"Authorization": "Bearer secret"})
        sent = {host: headers.get("Authorization") for host, _, headers in self.net.requests}
        self.assertEqual(sent, {"feed.example": "Bearer secret", "cdn.example": None})

    def test_proxy_password_goes_to_the_proxy_only(self) -> None:
        self.net.dns["proxy.example"] = [PUBLIC_IP]
        self.net.pages["feed.example/t"] = (302, {"Location": "/again"}, b"")
        self.net.pages["feed.example/again"] = (302, {"Location": "http://cdn.example/t"}, b"")
        self.net.pages["cdn.example/t"] = (200, {}, b"{}")
        environment = {
            "http_proxy": "http://made-up:password@proxy.example",
            "no_proxy": "cdn.example", "PODCAST_TRUST_PROXY": "1",
        }
        for trusted in (False, True):
            with self.subTest(trusted=trusted), mock.patch.dict(os.environ, environment):
                self.net.requests.clear()
                podcast.http_bytes("http://feed.example/t", trusted=trusted)
                sent = [
                    (path, "Proxy-Authorization" in {key.title() for key in headers})
                    for _, path, headers in self.net.requests
                ]
                self.assertEqual(sent, [
                    ("http://feed.example/t", True), ("http://feed.example/again", True),
                    ("/t", False),
                ])

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_downloaded_playlist_cannot_open_another_file(self) -> None:
        sound = self.root / "sound.wav"
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=1", str(sound)],
            check=True,
        )
        work = self.root / "work"
        work.mkdir()
        self.assertTrue(podcast.split_media_to_audio_chunks(sound, work, 30))
        playlist = self.root / "episode.audio"
        playlist.write_text("ffconcat version 1.0\nfile sound.wav\n")
        with self.assertRaises(subprocess.CalledProcessError):
            podcast.split_media_to_audio_chunks(playlist, work, 30)


class TranscriberTests(unittest.TestCase):
    def test_auto_prefers_installed_ollama_model(self) -> None:
        args = podcast.parse_args(["episode.mp3"])
        with mock.patch.object(
            podcast, "ollama_model_installed", return_value=True
        ), mock.patch.object(podcast, "resolve_openai_api_key") as openai_key:
            self.assertEqual(podcast.resolve_transcriber(args), "ollama")
        openai_key.assert_not_called()

    def test_auto_falls_back_to_openai(self) -> None:
        args = podcast.parse_args(["episode.mp3"])
        with mock.patch.object(
            podcast, "ollama_model_installed", return_value=False
        ), mock.patch.object(
            podcast, "resolve_openai_api_key", return_value="secret"
        ):
            self.assertEqual(podcast.resolve_transcriber(args), "openai")

    def test_explicit_missing_ollama_model_is_actionable(self) -> None:
        args = podcast.parse_args(["episode.mp3", "--transcriber", "ollama"])
        with mock.patch.object(
            podcast, "ollama_model_installed", return_value=False
        ):
            with self.assertRaisesRegex(RuntimeError, "ollama pull"):
                podcast.resolve_transcriber(args)

    def test_ollama_chunk_uses_audio_file_and_cleans_terminal_codes(self) -> None:
        completed = mock.Mock(
            stdout="\x1b[?25l|user|> Hello\nworld. <|super|>\x1b[?25h\n"
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            audio = Path(temp_dir) / "sample.wav"
            audio.touch()
            with mock.patch.object(
                podcast, "ollama_executable", return_value="/usr/bin/ollama"
            ), mock.patch.object(
                podcast.subprocess, "run", return_value=completed
            ) as run:
                result = podcast.transcribe_chunk_ollama(
                    audio, "speech-model:2b", "http://localhost:11434"
                )
        self.assertEqual(result, "Hello world.")
        command = run.call_args.args[0]
        self.assertEqual(command[:3], ["/usr/bin/ollama", "run", "speech-model:2b"])
        self.assertIn("--nowordwrap", command)
        self.assertIn(str(audio), command)

    def test_provider_specific_default_chunk_sizes(self) -> None:
        self.assertEqual(podcast.transcription_chunk_seconds("ollama", None), 30)
        self.assertEqual(podcast.transcription_chunk_seconds("openai", None), 600)
        self.assertEqual(podcast.transcription_chunk_seconds("ollama", 45), 45)


SPEECH = "gabegoodhart/granite4.1-speech:2b"
REMOTE = "http://models.example:11434"  # never contacted: a stand-in proxy on loopback answers for it


class FakeOllama(ThreadingHTTPServer):
    """Answers as Ollama does. It can also stand in for a proxy, which gets the full URL as the path."""

    def __init__(self, models: list[dict], redirects: dict[str, str]) -> None:
        self.models, self.redirects, self.requests, self.bodies = models, redirects, [], []
        super().__init__(("127.0.0.1", 0), FakeOllamaHandler)
        self.url = f"http://127.0.0.1:{self.server_port}"


class FakeOllamaHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.server.bodies.append(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
        self.server.requests.append(self.path)
        target = next((to for end, to in self.server.redirects.items() if self.path.endswith(end)), None)
        tags = self.path.endswith("/api/tags")
        body = {"models": self.server.models} if tags else {"message": {"content": "A fake summary."}}
        self.send_response(307 if target else 200)
        if target:
            self.send_header("Location", target)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    do_POST = do_GET

    def log_message(self, *args: object) -> None:
        pass


class OllamaStaysLocalTests(unittest.TestCase):
    """main() with a private recording, a stand-in `ollama` command, and an OpenAI key that must not be used."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.audio = self.root / "private.mp3"
        self.audio.write_bytes(b"FAKE AUDIO")
        command = self.root / "ollama"
        command.write_text(f"#!/bin/sh\nenv > '{self.root}/cli.env'\necho FAKE WORDS\n")
        command.chmod(0o755)

    def fake(self, *models: dict, redirects: dict[str, str] | None = None) -> FakeOllama:
        server = FakeOllama(list(models), redirects or {})
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def run_main(self, *args: str, host: str | None = None, proxy: FakeOllama | None = None, source: Path | None = None):
        """Return (error, stderr, times that OpenAI got audio)."""
        clean = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy") and k != "OLLAMA_HOST"}
        clean["PATH"] = f"{self.root}{os.pathsep}{clean['PATH']}"
        clean["OPENAI_API_KEY"] = "made-up"
        if host:
            clean["OLLAMA_HOST"] = host
        if proxy:
            clean.update(http_proxy=proxy.url, https_proxy=proxy.url)
        chunk = self.root / "chunk.wav"
        chunk.touch()
        error, stderr = None, io.StringIO()
        with mock.patch.dict(os.environ, clean, clear=True), mock.patch.object(
            podcast, "split_media_to_audio_chunks", return_value=[chunk]
        ), mock.patch.object(
            podcast, "transcribe_chunk_openai", return_value="hosted words"
        ) as hosted, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
            try:
                podcast.main([str(source or self.audio), "--output-dir", str(self.root / "out"), *args])
            except (RuntimeError, ValueError) as exc:
                error = str(exc)
        return error, stderr.getvalue(), hosted.call_count

    def cli_env(self) -> dict[str, str] | None:
        path = self.root / "cli.env"
        return dict(line.split("=", 1) for line in path.read_text().splitlines() if "=" in line) if path.exists() else None

    def test_auto_uses_the_local_model_and_no_proxy(self) -> None:
        local, proxy = self.fake({"name": SPEECH}), self.fake()
        bare = local.url.removeprefix("http://")
        for host in (local.url, bare, bare + "/", bare.removeprefix("127.0.0.1"), local.url.replace("127.0.0.1", "0.0.0.0")):
            with self.subTest(host=host):
                error, _, hosted = self.run_main(host=host, proxy=proxy)
                self.assertEqual((error, hosted, proxy.requests), (None, 0, []))
                env = self.cli_env()
                self.assertEqual(env["OLLAMA_HOST"].rstrip("/"), local.url)
                self.assertFalse([name for name in env if name.lower().endswith("_proxy")])

    def test_the_forms_of_a_local_host(self) -> None:
        for given, used in {
            "0.0.0.0": "http://127.0.0.1:11434", "::1": "http://[::1]:11434", "[::]:5": "http://[::1]:5",
            "localhost": "http://localhost:11434", "HTTP://127.0.0.1": "HTTP://127.0.0.1",
        }.items():
            with self.subTest(given=given):
                args = podcast.parse_args(["x.mp3", "--ollama-host", given])
                podcast.check_ollama_host(args, "audio")
                self.assertEqual(args.ollama_host, used)
        for given in ("http://a@127.0.0.1", "http://127.0.0.1:x", "file:///x", "http://[bad"):
            with self.subTest(refused=given), self.assertRaisesRegex(ValueError, "no user name"):
                podcast.check_ollama_host(podcast.parse_args(["x.mp3", "--ollama-host", given]), "audio")

    def test_another_machine_gets_nothing_and_openai_does_not_replace_it(self) -> None:
        words = self.root / "words.txt"
        words.write_text("PRIVATE WORDS")
        summary = ["--summary", "--summarizer", "ollama"]
        for host in (REMOTE, "models.example", "http://127.0.0.1@models.example", "http://127.0.0.1.models.example"):
            for source, args in ((None, []), (None, ["--transcriber", "ollama"]), (words, summary)):
                with self.subTest(host=host, args=args):
                    proxy = self.fake({"name": SPEECH})
                    error, _, hosted = self.run_main(*args, host=host, proxy=proxy, source=source)
                    self.assertIn("Ollama host", error or "")
                    self.assertEqual((proxy.requests, hosted, self.cli_env()), ([], 0, None))

    def test_a_cloud_model_gets_nothing_and_openai_does_not_replace_it(self) -> None:
        local = self.fake({"name": SPEECH, "remote_host": "https://ollama.com:443"})
        summary = ["--summary", "--summarizer", "ollama", "--ollama-model", "x:cloud"]
        for args in ([], ["--ollama-transcribe-model", "speech:cloud"], ["--ollama-transcribe-model", "s:2b-cloud"], summary):
            with self.subTest(args=args):
                error, _, hosted = self.run_main(*args, host=local.url)
                self.assertIn("ollama.com", error or "")
                self.assertEqual((hosted, self.cli_env()), (0, None))

    def test_a_redirect_is_not_followed(self) -> None:
        other = self.fake({"name": SPEECH})
        local = self.fake(redirects={"/api/tags": other.url + "/api/tags"})
        error, _, hosted = self.run_main(host=local.url)
        self.assertIn("redirect", error or "")
        self.assertEqual((other.requests, hosted), ([], 0))
        words = self.root / "words.txt"
        words.write_text("PRIVATE WORDS")
        local = self.fake({"name": "small"}, redirects={"/api/chat": other.url + "/api/chat"})
        error, _, _ = self.run_main("--summary", "--summarizer", "ollama", host=local.url, source=words)
        self.assertIn("redirect", error or "")
        self.assertEqual(other.requests, [])

    def test_permission_sends_to_the_named_machine(self) -> None:
        proxy = self.fake({"name": SPEECH})
        error, stderr, hosted = self.run_main("--allow-remote-ollama", host=REMOTE, proxy=proxy)
        self.assertEqual((error, hosted, proxy.requests), (None, 0, [REMOTE + "/api/tags"]))
        self.assertEqual(self.cli_env()["OLLAMA_HOST"], REMOTE)
        self.assertIn("models.example:11434", stderr)

    def test_a_summary_uses_a_local_model(self) -> None:
        words = self.root / "words.txt"
        words.write_text("PRIVATE WORDS")
        summary = ["--summary", "--summarizer", "ollama"]
        models = [{"name": "big:cloud"}, {"name": "alias", "remote_host": "https://ollama.com"}, {"name": "small"}]
        local, proxy = self.fake(*models), self.fake()
        error, _, _ = self.run_main(*summary, host=local.url, proxy=proxy, source=words)
        self.assertEqual((error, proxy.requests), (None, []))
        sent = json.loads(local.bodies[-1])
        self.assertEqual(sent["model"], "small")
        self.assertIn("PRIVATE WORDS", sent["messages"][0]["content"])
        for name, reason in (("big:cloud", "ollama.com"), ("alias", "ollama.com"), ("library/alias", "ollama list")):
            with self.subTest(refused=name):
                local = self.fake(*models)
                error, _, _ = self.run_main(*summary, "--ollama-model", name, host=local.url, source=words)
                self.assertIn(reason, error or "")
                self.assertEqual(local.requests, ["/api/tags"])
        error, stderr, _ = self.run_main(
            *summary, "--ollama-model", "alias", "--allow-remote-ollama", host=local.url, source=words
        )
        self.assertIsNone(error)
        self.assertIn("ollama.com", stderr)

    def test_auto_says_that_the_audio_goes_to_openai(self) -> None:
        error, stderr, hosted = self.run_main(host=self.fake({"name": "other"}).url)
        self.assertEqual((error, hosted), (None, 1))
        self.assertIn("the audio goes to OpenAI", stderr)


class TranscriptConversionTests(unittest.TestCase):
    def test_vtt_to_timestamped_markdown(self) -> None:
        raw = b"""WEBVTT

00:00:01.000 --> 00:00:03.000
<v Alice>Hello &amp; welcome.</v>

00:01:02.500 --> 00:01:04.000
Second line.
"""
        converted = podcast.convert_published_transcript(
            raw, "text/vtt", "https://example/transcript.vtt", True
        )
        self.assertEqual(
            converted,
            "[0:00:01] Alice: Hello & welcome.\n[0:01:02] Second line.",
        )

    def test_json_segments_to_markdown(self) -> None:
        raw = json.dumps(
            {"segments": [{"start": 5, "speaker": "Sam", "text": "Hello"}]}
        ).encode()
        converted = podcast.convert_published_transcript(
            raw, "application/json", "https://example/transcript.json", True
        )
        self.assertEqual(converted, "[0:00:05] Sam: Hello")

    def test_local_vtt_writes_matching_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "episode.vtt"
            output = root / "out"
            source.write_text(
                "WEBVTT\n\n00:00:02.000 --> 00:00:04.000\nHello\n",
                encoding="utf-8",
            )
            result = podcast.main([str(source), "--output-dir", str(output)])
            self.assertEqual(result, 0)
            transcripts = list(output.glob("*.transcript.md"))
            metadata = list(output.glob("*.metadata.json"))
            self.assertEqual(len(transcripts), 1)
            self.assertEqual(len(metadata), 1)
            self.assertIn("[0:00:02] Hello", transcripts[0].read_text())


if __name__ == "__main__":
    unittest.main()
