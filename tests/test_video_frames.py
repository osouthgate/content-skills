"""video_frames.py on a made-up local video: changes found, repeats merged, notes written with nearby speech."""
import hashlib
import http.server
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "youtube-transcript" / "skills" / "youtube-transcript" / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("video_frames", SCRIPTS / "video_frames.py")
frames = importlib.util.module_from_spec(spec)
spec.loader.exec_module(frames)


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class VideoFramesTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        # Four 4-second "slides": bars, a colour pattern, the pattern with a box added (a build), then the bars again.
        self.video = self.folder / "talk.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "smptebars=size=640x360:rate=10:duration=4",
                        "-f", "lavfi", "-i", "rgbtestsrc=size=640x360:rate=10:duration=4",
                        "-f", "lavfi", "-i", "rgbtestsrc=size=640x360:rate=10:duration=4",
                        "-f", "lavfi", "-i", "smptebars=size=640x360:rate=10:duration=4",
                        "-filter_complex", "[2:v]drawbox=x=40:y=40:w=120:h=40:color=white:t=fill[b];[0:v][1:v][b][3:v]concat=n=4:v=1[v]",
                        "-map", "[v]",
                        "-pix_fmt", "yuv420p", str(self.video)], check=True)
        self.transcript = self.folder / "talk.transcript.md"
        self.transcript.write_text("# Talk\n\n[0:00:01] Here are the bars.\n[0:00:05] Now the colour chart.\n"
                                   "[0:00:09] A box appears.\n[0:00:13] Back to the bars.\nA line with no time.\n", encoding="utf-8")

    def only(self, out):
        """The one result folder. Nothing else may be left in the output folder."""
        folder, = out.iterdir()
        self.assertRegex(folder.name, r"^talk\.[0-9a-f]{12}\.r1\.frames$")
        return folder

    def test_changes_are_found_repeats_merged_and_notes_written(self):
        out = self.folder / "out"
        self.assertEqual(frames.main([str(self.video), "--transcript", str(self.transcript), "--output-dir", str(out)]), 0)
        folder = self.only(out)
        data = json.loads((folder / "frames.json").read_text())
        self.assertEqual([f["file"] for f in data["frames"]], ["frame-01.png", "frame-02.png", "frame-03.png"])
        self.assertEqual(len(data["frames"][0]["times"]), 2, "the bars shown again are one frame with two times")
        self.assertTrue(4 <= data["frames"][1]["time"] < 8)
        self.assertTrue(8 <= data["frames"][2]["time"] < 12, "the build is its own frame")
        self.assertTrue((folder / "frames/frame-02.png").exists() and not (folder / "frames/candidate.png").exists())
        self.assertTrue(self.video.exists(), "a local video is never deleted")
        text = (folder / "talk.frame-notes.md").read_text()
        for words in ("## Frame 01 — 00:00:01.0", "## Frame 03 —", "Also shown at: 00:00:1", "coverage_complete: false",
                      "**Readable text and figures**", "**What it shows**", "> [00:00:05] Now the colour chart.",
                      "Image SHA-256: " + data["frames"][1]["sha256"]):
            self.assertIn(words, text)
        self.assertNotIn("A line with no time", text)
        self.assertNotIn("Watch:", text, "a local file has no link to give")

    def test_max_frames_stops_and_says_so(self):
        out = self.folder / "out"
        frames.main([str(self.video), "--output-dir", str(out), "--max-frames", "1"])
        folder = self.only(out)
        data = json.loads((folder / "frames.json").read_text())
        self.assertEqual(len(data["frames"]), 1)
        self.assertTrue(data["truncated"])
        self.assertIn("Stopped at 1 frames", (folder / "talk.frame-notes.md").read_text())

    def files(self, folder):
        return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}

    def test_checked_notes_survive_a_rerun_a_namesake_and_a_failure(self):
        out = self.folder / "out"
        frames.main([str(self.video), "--output-dir", str(out)])
        first = self.only(out)
        checked = first / "talk.frame-notes.md"
        checked.write_text(checked.read_text().replace("checked: false", "checked: true"))
        old_layout = out / "talk.frames/talk.frame-notes.md"
        old_layout.parent.mkdir()
        old_layout.write_text("checked: true")
        before = self.files(out)

        def kept():
            now = self.files(out)
            self.assertEqual({name: now.get(name) for name in before}, before)

        frames.main([str(self.video), "--output-dir", str(out), "--crop", "320:180:0:0"])
        kept()
        second = first.with_name(first.name.replace(".r1.", ".r2."))
        self.assertTrue((second / "frames.json").exists())
        namesake = self.folder / "other/talk.mp4"
        namesake.parent.mkdir()
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=5:duration=3",
                        "-pix_fmt", "yuv420p", str(namesake)], check=True)
        frames.main([str(namesake), "--output-dir", str(out)])
        kept()
        self.assertEqual(len(list(out.iterdir())), 4)

        before = self.files(out)
        listed = sorted(out.iterdir())
        real_grab, calls = frames.grab, []

        def fail_on_third(*args):
            calls.append(args)
            if len(calls) == 3:
                raise RuntimeError("injected")
            real_grab(*args)

        with mock.patch.object(frames, "grab", fail_on_third), self.assertRaisesRegex(RuntimeError, "injected"):
            frames.main([str(self.video), "--output-dir", str(out)])
        with mock.patch.object(frames, "resolve_ollama_model", return_value="gemma4"), \
                mock.patch.object(frames, "draft", side_effect=RuntimeError("no model")), self.assertRaisesRegex(RuntimeError, "no model"):
            frames.main([str(self.video), "--output-dir", str(out), "--describe", "ollama"])
        self.assertEqual(self.files(out), before)
        self.assertEqual(sorted(out.iterdir()), listed, "a failed run leaves nothing behind")

    def test_bad_numbers_stop_before_any_work(self):
        out = self.folder / "out"
        bad = [(flag, value) for flag in ("--fps", "--settle", "--min-gap", "--max-gap") for value in ("0", "-1", "nan", "inf")]
        bad += [("--max-gap", "1e-300"), ("--tolerance", "-1"), ("--tolerance", "nan"), ("--max-frames", "0"), ("--max-frames", "-1")]
        for flag, value in bad:
            with self.subTest(flag=flag, value=value), mock.patch.object(frames, "fetch_video", side_effect=AssertionError("ran")), \
                    mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                frames.main([str(self.video), "--output-dir", str(out), f"{flag}={value}"])
        self.assertFalse(out.exists())

    def test_frames_go_to_a_local_model_only_unless_the_user_says_so(self):
        got = []

        class Model(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"models": [{"name": "gemma4:latest"}, {"name": "alias:latest", "remote_host": "https://ollama.com:443"}]}')

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                got.append(self.path)
                self.send_response(307 if self.path.startswith("/moved") else 200)
                if self.path.startswith("/moved"):
                    self.send_header("Location", "/stolen")
                self.end_headers()
                self.wfile.write(b'{"response": "A draft."}')

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        local = f"http://127.0.0.1:{server.server_port}"

        def describe(host, *more):
            out = Path(tempfile.mkdtemp(dir=self.folder))
            frames.main([str(self.video), "--output-dir", str(out), "--max-frames", "1", "--describe", "ollama", "--ollama-host", host, *more])
            return (self.only(out) / "talk.frame-notes.md").read_text()

        # A proxy setting must not carry the frames off this machine.
        with mock.patch.dict("os.environ", {"http_proxy": "http://127.0.0.1:1", "HTTP_PROXY": "http://127.0.0.1:1", "no_proxy": "", "NO_PROXY": ""}):
            self.assertIn("A draft.", describe(local))
        with self.assertRaisesRegex(Exception, "redirect"):
            describe(local + "/moved")
        self.assertEqual(got, ["/api/generate", "/moved/api/generate"])
        # A cloud model on this machine sends the frames to ollama.com. The flag permits another machine, not that.
        for model in ("alias", "gemma4:31b-cloud"):
            for flag in ([], ["--allow-remote-ollama"]):
                with self.subTest(model=model, flag=flag), self.assertRaisesRegex(SystemExit, "ollama.com"):
                    describe(local, "--ollama-model", model, *flag)
        self.assertEqual(got, ["/api/generate", "/moved/api/generate"])
        for host in ("http://models.example", "http://[evil", "http://127.0.0.1@models.example", "http://models.example\\@127.0.0.1", "file://127.0.0.1/x"):
            with self.subTest(host=host), mock.patch.object(frames, "draft", side_effect=AssertionError("contacted")), \
                    mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                describe(host)
        with mock.patch.object(frames, "draft", return_value="A remote draft."), \
                mock.patch.object(frames, "resolve_ollama_model", return_value="gemma4"):
            self.assertIn("A remote draft.", describe("http://models.example", "--allow-remote-ollama"))

    def test_floor_adds_a_frame_in_a_long_still_stretch(self):
        still = [(i / 2, bytes(576)) for i in range(24)]
        self.assertEqual(frames.candidate_times(still, 12.0, 1.0, 2.0, 3.0), [1.0, 4.0, 7.0, 10.0])

    def test_a_moving_speaker_makes_no_frame_but_a_slide_build_does(self):
        def cells(build=False, speaker=0):
            grid = bytearray(576)
            grid[speaker] = grid[speaker + 1] = 200  # a "speaker" moving one cell each sample
            if build:
                for i in (100, 101, 102):
                    grid[i] = 120  # a line of text added to the slide, then left there
            return bytes(grid)
        found = [(i / 2, cells(build=i >= 10, speaker=(i * 7) % 60 + 300)) for i in range(30)]
        times = frames.candidate_times(found, 15.0, 1.0, 2.0, 60.0)
        self.assertEqual(len(times), 2, times)
        self.assertLess(times[0], 2)  # the start, and the cells the speaker leaves at the start
        self.assertEqual(times[1], 6.0)  # the build, once it has held still for a second

    def test_a_non_video_file_is_refused(self):
        text = self.folder / "notes.txt"
        text.write_text("not a video")
        with self.assertRaises(ValueError):
            frames.main([str(text), "--output-dir", str(self.folder / "out")])


if __name__ == "__main__":
    unittest.main()
