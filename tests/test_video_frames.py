"""video_frames.py on a made-up local video: changes found, repeats merged, notes written with nearby speech."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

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

    def test_changes_are_found_repeats_merged_and_notes_written(self):
        out = self.folder / "out"
        self.assertEqual(frames.main([str(self.video), "--transcript", str(self.transcript), "--output-dir", str(out)]), 0)
        folder = out / "talk.frames"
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
        data = json.loads((out / "talk.frames/frames.json").read_text())
        self.assertEqual(len(data["frames"]), 1)
        self.assertTrue(data["truncated"])
        self.assertIn("Stopped at 1 frames", (out / "talk.frames/talk.frame-notes.md").read_text())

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
