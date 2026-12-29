---
name: youtube-transcript
description: Extract transcripts from YouTube videos, local audio/video files, and summarize transcript files. Also make frame notes for a talk or demo: pick the frames where slides, diagrams or code change, and write down what each one says and shows, next to what was said. Use when the user asks to download, fetch, extract, transcribe, caption, summarize, or make frame or slide notes for a YouTube video, a YouTube URL, a video ID, a local media file such as .mp4/.mov/.mp3/.m4a/.wav, or an existing transcript/text file. Supports captions-only, chunked local media transcription through OpenAI, YouTube audio fallback through OpenAI, and summaries through OpenAI or opt-in Ollama.
---

# YouTube Transcript

Use the bundled script for deterministic transcript work instead of recreating the workflow.

## Quick Start

Run from the skill directory or call the script by absolute path:

```powershell
python scripts\yt_transcribe.py "https://www.youtube.com/watch?v=VIDEO_ID"
```

Default behavior for YouTube input:

- Try YouTube captions first with `youtube-transcript-api`.
- If captions fail, download audio with `yt-dlp` and transcribe with OpenAI.
- Write `.transcript.md` and `.metadata.json` into `~/Documents/YouTube Transcripts`.
- Do not summarize unless `--summary` is supplied.
- Use `--output-dir "path\to\folder"` when the user asks for a specific output folder. Prefer a user data folder, not a git repo checkout.

For local audio/video files, pass the file path directly. The script extracts audio with ffmpeg, using bundled `imageio-ffmpeg` if no system ffmpeg is installed, chunks it, and transcribes each chunk with OpenAI.

## Common Tasks

Captions only, no audio fallback:

```powershell
python scripts\yt_transcribe.py "https://www.youtube.com/watch?v=VIDEO_ID" --captions-only
```

Custom output folder:

```powershell
python scripts\yt_transcribe.py "https://www.youtube.com/watch?v=VIDEO_ID" --output-dir "C:\Users\me\Documents\Transcripts"
```

Transcript plus OpenAI summary:

```powershell
python scripts\yt_transcribe.py "https://www.youtube.com/watch?v=VIDEO_ID" --summary
```

Summarize an existing transcript/text file:

```powershell
python scripts\yt_transcribe.py --file "path\to\transcript.md" --summary
```

Force audio transcription:

```powershell
python scripts\yt_transcribe.py "https://www.youtube.com/watch?v=VIDEO_ID" --audio-only
```

Transcribe a local video or audio file:

```powershell
python scripts\yt_transcribe.py "C:\Users\me\Downloads\talk.mp4"
```

## API Keys

Prefer a `.env` file in the current working directory:

```text
OPENAI_API_KEY=sk-...
```

The script also accepts `OPENAI_API_KEY`, `OPENAI_KEY`, `OPENAI_API_TOKEN`, or `--openai-api-key`. Avoid putting keys in shell history unless the user explicitly chooses that.

## Notes

- Use `--captions-only` for long videos when the user wants the fast/simple path.
- OpenAI is the default summarizer. Use `--summarizer ollama` only when the user explicitly wants local Ollama.
- With `--summarizer ollama`, the transcript goes to a model on this machine only. If `--ollama-host` or `OLLAMA_HOST` is another machine, the script stops before any work. An Ollama cloud model runs at ollama.com, also when Ollama is on this machine: `auto` skips these models, and the script makes no summary with one that you name. `--allow-remote-ollama` permits another machine and cloud models, and the script prints where the transcript goes: use it only when the user asks for that. Redirects are never followed.
- The script self-installs missing Python packages with `pip install --upgrade`: `youtube-transcript-api`, `yt-dlp`, `openai`, `requests`, and `imageio-ffmpeg`.
- For large transcripts, OpenAI summaries are chunked automatically.

## Frame notes (slides, diagrams, code, demos)

Use this when a transcript is not enough because the video shows things that nobody says aloud, such as slides, diagrams, charts, code or a demo. The result is one Markdown file with a section for each frame. Each section has the time, a link that opens the video at that time, the text you can read, what the frame shows, and what was said near it.

1. Make the transcript first, so that each frame gets the speech said near it:

   ```bash
   python scripts/yt_transcribe.py "https://www.youtube.com/watch?v=VIDEO_ID" --captions-only --output-dir "OUT"
   ```

2. Pick the frames:

   ```bash
   python scripts/video_frames.py "https://www.youtube.com/watch?v=VIDEO_ID" --transcript "OUT/TITLE.transcript.md" --output-dir "OUT"
   ```

   This writes `OUT/TITLE.SOURCE.r1.frames/` with `frames/frame-NN.png`, `frames.json` and `TITLE.frame-notes.md`, and prints the path of the notes. `SOURCE` is the YouTube ID, or a hash of a local file. Each run makes a new folder (`r2`, `r3`) and never changes an older one, so checked notes stay as they are. Use the folder of the last run that you want, and tell the user which one it is. A local `.mp4` path works too. The script looks at the video twice a second. It takes a frame when part of the picture changes and then holds still for a second, so it catches new slides and slide builds. It also takes at least one frame each minute. It merges a slide that is shown again, and keeps every time it was shown. The downloaded video is deleted afterwards. A local file is never deleted.

   **Set a crop for a talk with a speaker on screen.** Without one, the speaker's movement makes hundreds of frames. Run once with `--max-frames 5`, open one frame that shows a slide, and give the slide area as `--crop W:H:X:Y` (width, height, left, top, in the video's pixels). Then run again with the crop. On a 17-minute talk, the crop took the result from 150 noisy frames (the limit) to 83 useful ones.

3. Fill in the notes. Open each `frames/frame-NN.png` with the Read tool, and under its heading write:
   - **Readable text and figures:** copy every word and number exactly, in a list, or in a code block for code or a terminal. Write `[unreadable]` instead of guessing. Leave out tiny background labels.
   - **What it shows:** two or three sentences about what the picture means, for example the boxes and arrows of a diagram, or the axes and values of a chart. For a speaker with no slide, write "Speaker only".
   Keep the two parts separate: the text is copied, and the explanation is yours. Never write the explanation as if the speaker said it.

4. Check the notes against the images again before you hand them over. Read each image a second time and fix any wrong word, month or number. Then change `checked: false` to `checked: true`. Model notes that nobody checked had omissions and misread dates.

5. Tell the user how many frames there are, and that the notes are not a complete slide deck. Very short builds, small changes and fast demos can be missed. Set `coverage_complete: true` only after a person has looked through the whole video.

Options:

- `--crop W:H:X:Y` reads only the slide area (see step 2).
- `--settle 2` needs a change to hold still for 2 seconds, which gives fewer frames from animation. The default is 1.
- `--tolerance 0.02` merges more near-repeats, such as fade frames. The default is 0.01 (1% of the picture).
- `--max-gap 30` takes a frame at least every 30 seconds, for demos that change slowly.
- `--describe ollama --ollama-model gemma4` has a local vision model write a first draft into each frame, for a user who wants nothing sent to a cloud model. Treat the draft as unchecked: do steps 3 and 4 on it all the same. The frames go to a model on this machine only. `--allow-remote-ollama` permits another machine in `--ollama-host`: use it only when the user asks for that. Ollama cloud models are always refused.
- Do not use OCR (for example Tesseract) as the notes. Raw OCR of real slides has been found unusable.

