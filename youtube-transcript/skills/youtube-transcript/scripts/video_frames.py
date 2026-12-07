#!/usr/bin/env python3
"""
Pick the frames of a video where the picture changes (slides, diagrams, demos) and write a frame-notes file to fill in.

The script does the deterministic part only:
- downloads a YouTube video with yt-dlp, or reads a local video file;
- samples the video twice a second as 32x18 grey cells, and takes a frame when some cells change and then hold still
  (a new slide or a slide build), plus one frame at least every --max-gap seconds;
- removes repeats by comparing those cells, and keeps each repeat's times;
- writes frames/frame-NN.png, frames.json and <name>.frame-notes.md, with the transcript lines said near each frame.

It does not read the frames. The agent reads each image and fills in "Readable text and figures" and "What it shows".
With --describe ollama, a local vision model writes a first draft into each frame, marked as unchecked.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from yt_transcribe import (  # noqa: E402
    MEDIA_SUFFIXES,
    default_output_dir,
    ensure_module,
    ffmpeg_executable,
    resolve_output_dir,
    sanitize_filename,
    video_id_from,
)

TIME = re.compile(r"^\s*\[(?:(\d+):)?(\d{1,2}):(\d{2})(?:\.\d+)?\]\s*(.*)$")
DRAFT_PROMPT = (
    "This is one frame from a talk or video. First copy every word and number you can read, exactly, as a list. "
    "Write [unreadable] for text you cannot read; never guess. Then, in two or three sentences, say what the frame shows "
    "(for example a diagram's boxes and arrows, or a chart's axes and values). If it shows only a speaker, say so."
)


def clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 3600:02d}:{whole % 3600 // 60:02d}:{whole % 60:02d}.{int((seconds - whole) * 10)}"


def run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, check=True, capture_output=True)


def fetch_video(source: str, work: Path) -> tuple[Path, str, str]:
    """Return (video file, title, link for timestamps). A local file has no link."""
    path = Path(source).expanduser()
    if path.exists():
        if path.suffix.lower() not in MEDIA_SUFFIXES:
            raise ValueError(f"{path} is not a video file")
        return path.resolve(), path.stem, ""
    video_id = video_id_from(source)
    yt_dlp = ensure_module("yt_dlp")
    options = {"noprogress": True, "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]/b", "merge_output_format": "mp4",
               "outtmpl": str(work / "%(id)s.%(ext)s"), "noplaylist": True, "quiet": True, "no_warnings": True}
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=True)
    found = sorted(work.glob(f"{info['id']}.*"))
    if not found:
        raise RuntimeError("yt-dlp did not write a video file")
    return found[0], info.get("title") or video_id, f"https://www.youtube.com/watch?v={video_id}"


def duration(video: Path) -> float:
    result = subprocess.run([ffmpeg_executable(), "-hide_banner", "-i", str(video)], capture_output=True, text=True)
    match = re.search(r"Duration: (\d+):(\d{2}):(\d{2}\.\d+)", result.stderr)
    if not match:
        raise RuntimeError("ffmpeg could not read the video's length")
    return int(match[1]) * 3600 + int(match[2]) * 60 + float(match[3])


GRID = (32, 18)  # each sample is shrunk to 32x18 grey cells, so one cell is about 60x60 pixels of a 1080p frame
CELL_CHANGE = 5  # a cell whose brightness moves this much has changed


def samples(video: Path, fps: float, crop: str) -> list[tuple[float, bytes]]:
    """(time, 576 grey cells) for each sample. ffmpeg does the averaging, so this stays fast without numpy."""
    filters = (f"crop={crop}," if crop else "") + f"fps={fps},scale={GRID[0]}:{GRID[1]}:flags=area,format=gray"
    raw = run([ffmpeg_executable(), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(video), "-an",
               "-vf", filters, "-f", "rawvideo", "-"]).stdout
    size = GRID[0] * GRID[1]
    return [(index / fps, raw[at:at + size]) for index, at in enumerate(range(0, len(raw) - size + 1, size))]


def changed(a: bytes, b: bytes) -> set[int]:
    return {i for i, (x, y) in enumerate(zip(a, b)) if abs(x - y) > CELL_CHANGE}


def same_picture(a: bytes, b: bytes, tolerance: float) -> bool:
    return len(changed(a, b)) <= max(2, int(tolerance * len(a)))


def candidate_times(found: list[tuple[float, bytes]], length: float, settle: float, min_gap: float, max_gap: float) -> list[float]:
    """A new state starts when some cells change from the last state and then hold still for `settle` seconds.
    A speaker moving never holds still, so they rarely make a frame; a slide build does. Plus one frame per max_gap."""
    if not found:
        return []
    step = found[1][0] - found[0][0] if len(found) > 1 else 1.0
    ahead = max(1, round(settle / step))
    # The state is kept cell by cell, and only cells that held still are updated. So a speaker passing over the slide
    # changes nothing, and the cells they leave behind count once at most.
    state, times = bytearray(found[0][1]), [found[0][0] + min(settle, length / 2)]
    for index in range(1, len(found) - ahead):
        cells = found[index][1]
        moved = changed(state, cells)
        if not moved:
            continue
        held = moved - set().union(*(changed(cells, found[index + k][1]) for k in range(1, ahead + 1)))
        if len(held) >= 2:
            for cell in held:
                state[cell] = cells[cell]
            times.append(found[index + ahead][0])
    kept: list[float] = []
    for t in sorted(times):
        while kept and t - kept[-1] > max_gap:
            kept.append(kept[-1] + max_gap)
        if not kept or t - kept[-1] >= min_gap:
            kept.append(t)
    while kept and length - kept[-1] > max_gap:
        kept.append(kept[-1] + max_gap)
    return [t for t in kept if t < length]


def grab(video: Path, at: float, output: Path, crop: str) -> None:
    filters = ["-vf", f"crop={crop}"] if crop else []
    run([ffmpeg_executable(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", f"{at:.3f}", "-i", str(video),
         *filters, "-frames:v", "1", str(output)])


def cells_of(image: Path) -> bytes:
    return run([ffmpeg_executable(), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(image),
                "-vf", f"scale={GRID[0]}:{GRID[1]}:flags=area,format=gray", "-f", "rawvideo", "-"]).stdout


def pick_frames(video: Path, folder: Path, times: list[float], tolerance: float, crop: str, limit: int) -> tuple[list[dict], bool]:
    """Keep one image per distinct picture. A picture shown again gets another time, not another frame."""
    folder.mkdir(parents=True, exist_ok=True)
    frames: list[dict] = []
    truncated = False
    for at in times:
        image = folder / "candidate.png"
        grab(video, at, image, crop)
        cells = cells_of(image)
        same = next((f for f in frames if same_picture(f["cells"], cells, tolerance)), None)
        if same:
            if at - same["times"][-1] > 1:
                same["times"].append(at)
            continue
        if len(frames) >= limit:
            truncated = True
            continue
        name = f"frame-{len(frames) + 1:02d}.png"
        image.replace(folder / name)
        frames.append({"file": name, "time": at, "times": [at], "cells": cells,
                       "sha256": hashlib.sha256((folder / name).read_bytes()).hexdigest()})
    (folder / "candidate.png").unlink(missing_ok=True)
    return frames, truncated


def transcript_lines(path: Path | None) -> list[tuple[float, str]]:
    """Lines that start with a time such as [0:01:05] or [00:01:05.2]. Other lines are skipped."""
    if not path:
        return []
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = TIME.match(line)
        if match and match[4].strip():
            lines.append((int(match[1] or 0) * 3600 + int(match[2]) * 60 + int(match[3]), match[4].strip()))
    return lines


def said_near(lines: list[tuple[float, str]], start: float, end: float) -> list[str]:
    """What was said from just before the frame appears until the next frame."""
    return [f"[{clock(t)[:8]}] {text}" for t, text in lines if start - 10 <= t < end]


def draft(image: Path, model: str, host: str) -> str:
    requests = ensure_module("requests")
    response = requests.post(f"{host.rstrip('/')}/api/generate", timeout=600, json={
        "model": model, "prompt": DRAFT_PROMPT, "stream": False,
        "images": [base64.b64encode(image.read_bytes()).decode()]})
    response.raise_for_status()
    return response.json().get("response", "").strip()


def notes(title: str, link: str, frames: list[dict], lines, length: float, settings: dict, drafts: dict[str, str]) -> str:
    out = ["---", f"title: {json.dumps(title + ' — frame notes', ensure_ascii=False)}"]
    if link:
        out.append(f"source_url: {json.dumps(link)}")
    out += [f"frames: {len(frames)}", "coverage_complete: false", "checked: false", "---", "",
            f"# {title} — frame notes", "", "## About these notes", "",
            f"{len(frames)} frames picked where part of the picture changed and then held still for {settings['settle']:g} seconds (at least one frame "
            f"every {settings['max_gap']:.0f} seconds, repeats merged). This is not a complete slide deck: short builds, small changes "
            "and fast demos can be missed. Readable text is copied from the image. \"What it shows\" is an explanation, not the "
            "speaker's words.", ""]
    if settings["truncated"]:
        out += [f"Stopped at {len(frames)} frames (--max-frames). Later pictures are not here.", ""]
    for index, frame in enumerate(frames):
        end = frames[index + 1]["time"] if index + 1 < len(frames) else length
        out += [f"## Frame {index + 1:02d} — {clock(frame['time'])}", ""]
        if link:
            out.append(f"Watch: {link}&t={int(frame['time'])}s")
        out += [f"Image: frames/{frame['file']}", f"Image SHA-256: {frame['sha256']}"]
        if len(frame["times"]) > 1:
            out.append("Also shown at: " + ", ".join(clock(t) for t in frame["times"][1:]))
        out += ["", "**Readable text and figures**", ""]
        if frame["file"] in drafts:
            out += [f"<!-- Draft from {settings['model']}. Check every word against the image, then remove this line. -->",
                    drafts[frame["file"]], ""]
        else:
            out += ["<!-- Copy every readable word and number exactly. Write [unreadable] instead of guessing. -->", ""]
        out += ["**What it shows**", "", "<!-- What the picture shows: boxes and arrows, chart axes and values, code, or \"speaker only\". -->", ""]
        said = said_near(lines, frame["time"], end)
        if said:
            out += ["**Said around this point**", "", *[f"> {line}" for line in said], ""]
    return "\n".join(out) + "\n"


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Pick changing frames from a video and write a frame-notes file to fill in.")
    parser.add_argument("source", help="YouTube URL or ID, or a local video file.")
    parser.add_argument("--transcript", help="A transcript with [h:mm:ss] times, such as this skill's .transcript.md.")
    parser.add_argument("--output-dir", default=str(default_output_dir()), help="Default: ~/Documents/YouTube Transcripts.")
    parser.add_argument("--fps", type=float, default=2.0, help="Samples per second to look for changes. Default 2.")
    parser.add_argument("--settle", type=float, default=1.0, help="Seconds a change must hold still to count. Default 1.")
    parser.add_argument("--min-gap", type=float, default=2.0, help="Seconds between frames, at least. Default 2.")
    parser.add_argument("--max-gap", type=float, default=60.0, help="Seconds between frames, at most. Default 60.")
    parser.add_argument("--tolerance", type=float, default=0.01, help="Share of cells that may differ for a repeat. Default 0.01.")
    parser.add_argument("--max-frames", type=int, default=150, help="Stop after this many distinct frames. Default 150.")
    parser.add_argument("--crop", default="", help="ffmpeg crop w:h:x:y for the slide area, to ignore a speaker or webcam.")
    parser.add_argument("--describe", choices=["none", "ollama"], default="none", help="ollama: a local vision model drafts each frame.")
    parser.add_argument("--ollama-model", default="gemma4", help="Local vision model for --describe ollama. Default gemma4.")
    parser.add_argument("--ollama-host", default="http://127.0.0.1:11434")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    output_dir = resolve_output_dir(args.output_dir)
    work = output_dir / ".video-frames-work"
    work.mkdir(parents=True, exist_ok=True)
    video, title, link = fetch_video(args.source, work)
    name = sanitize_filename(title, fallback="video")
    folder = output_dir / f"{name}.frames"
    length = duration(video)
    times = candidate_times(samples(video, args.fps, args.crop), length, args.settle, args.min_gap, args.max_gap)
    frames, truncated = pick_frames(video, folder / "frames", times, args.tolerance, args.crop, args.max_frames)
    drafts = {}
    if args.describe == "ollama":
        for frame in frames:
            drafts[frame["file"]] = draft(folder / "frames" / frame["file"], args.ollama_model, args.ollama_host)
    settings = {"settle": args.settle, "max_gap": args.max_gap, "truncated": truncated, "model": args.ollama_model}
    lines = transcript_lines(Path(args.transcript).expanduser() if args.transcript else None)
    notes_path = folder / f"{name}.frame-notes.md"
    notes_path.write_text(notes(title, link, frames, lines, length, settings, drafts), encoding="utf-8")
    (folder / "frames.json").write_text(json.dumps({"source": link or str(video), "title": title, "duration": length,
        "candidates": len(times), "truncated": truncated, "settings": vars(args),
        "frames": [{k: v for k, v in f.items() if k != "cells"} for f in frames]}, indent=2), encoding="utf-8")
    if link:
        video.unlink(missing_ok=True)
    print(f"{len(frames)} frames from {len(times)} candidates. Notes: {notes_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
