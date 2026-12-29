# youtube-transcript

Extract YouTube transcripts and optionally summarize them.

This plugin keeps one canonical implementation:

```text
skills/youtube-transcript/scripts/yt_transcribe.py
```

For the command line, run that same script directly, so the plugin and CLI do not drift. Plugins hosted on claude.ai may not ship a top-level `bin/` folder.

## Claude Code install

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install youtube-transcript@content-skills
```

## Session-only development

```bash
claude --plugin-dir ./youtube-transcript
```

## Standalone CLI

Install dependencies:

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Paste your OpenAI key into `.env` if you want summaries or audio transcription fallback:

```text
OPENAI_API_KEY=sk-...
```

Run the CLI:

```powershell
python .\skills\youtube-transcript\scripts\yt_transcribe.py "https://www.youtube.com/watch?v=AgQ4cwL5eOM" --captions-only
python .\skills\youtube-transcript\scripts\yt_transcribe.py "C:\Users\me\Downloads\talk.mp4"
python .\skills\youtube-transcript\scripts\yt_transcribe.py "https://www.youtube.com/watch?v=AgQ4cwL5eOM" --summary
python .\skills\youtube-transcript\scripts\yt_transcribe.py --file "C:\Users\me\Documents\video.transcript.md" --summary
```

Outputs default to `~/Documents/YouTube Transcripts`, not the repo checkout. Override with:

```powershell
python .\skills\youtube-transcript\scripts\yt_transcribe.py "https://www.youtube.com/watch?v=VIDEO_ID" --output-dir "C:\Users\me\Documents\Transcripts"
```

To keep the summary on this machine, add `--summarizer ollama`. The script uses `--ollama-host`, or `OLLAMA_HOST` if you set it. If that is another machine, the script stops. It also refuses Ollama cloud models, which run at ollama.com. Add `--allow-remote-ollama` to permit both.

## Frame notes

`skills/youtube-transcript/scripts/video_frames.py` picks the frames of a video where the picture changes (slides, diagrams, code, demos). It merges repeats, and writes a notes file with each frame's time, image hash, a link to that moment, and the transcript lines said near it. The agent then reads each frame and fills in the readable text and what it shows. Each run writes a new folder, so notes that you checked stay as they are. See the skill's "Frame notes" section.

```bash
python skills/youtube-transcript/scripts/video_frames.py "https://www.youtube.com/watch?v=AgQ4cwL5eOM" --transcript "TITLE.transcript.md"
```

It needs ffmpeg (system, or the bundled `imageio-ffmpeg`) and `yt-dlp`. No API key is needed.

