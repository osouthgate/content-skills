# podcast-transcript

Extract podcast transcripts from Spotify episode links, Apple Podcasts episode links, public RSS feeds, direct transcript/audio URLs, and local media.

This plugin keeps one canonical implementation:

```text
skills/podcast-transcript/scripts/podcast_transcribe.py
```

For the command line, run that same script directly, so the plugin and CLI do not drift. Plugins hosted on claude.ai may not ship a top-level `bin/` folder.

Spotify is used only as an episode identifier: the script reads Spotify metadata, matches the episode against Apple's public podcast catalog, and pulls audio/transcript from the publisher's public RSS feed. It never downloads or records Spotify's stream, and Spotify-exclusive episodes with no public source are unsupported.

A feed can name any URL, so the script opens only public HTTP and HTTPS addresses for feeds, transcripts and audio. It checks each redirect too. For a private feed, download the file and pass its local path. Behind a proxy, the script cannot check the address that the proxy opens. Set `PODCAST_TRUST_PROXY=1` only if your proxy blocks private addresses.

## Claude Code install

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install podcast-transcript@content-skills
```

## Session-only development

```bash
claude --plugin-dir ./podcast-transcript
```

## Standalone CLI

Install dependencies:

```bash
python3 -m pip install -r requirements.txt
cp .env.example .env
```

Paste your OpenAI key into `.env` if you want OpenAI-based audio transcription or summaries. Spotify credentials are optional and only improve episode matching:

```text
OPENAI_API_KEY=sk-...
SPOTIFY_ACCESS_TOKEN=
SPOTIFY_CLIENT_ID=
SPOTIFY_CLIENT_SECRET=
```

Run the CLI:

```bash
python3 skills/podcast-transcript/scripts/podcast_transcribe.py "https://open.spotify.com/episode/EPISODE_ID"
python3 skills/podcast-transcript/scripts/podcast_transcribe.py "https://podcasts.apple.com/gb/podcast/show/id123?i=456"
python3 skills/podcast-transcript/scripts/podcast_transcribe.py "https://example.com/feed.xml" --episode "Episode title"
python3 skills/podcast-transcript/scripts/podcast_transcribe.py "/path/to/episode.mp3" --summary
```

Outputs default to `~/Documents/Podcast Transcripts`, not the repo checkout. Override with:

```bash
python3 skills/podcast-transcript/scripts/podcast_transcribe.py "EPISODE_URL" --output-dir "/path/to/transcripts"
```

The default `auto` transcriber prefers a local Ollama speech model (`gabegoodhart/granite4.1-speech:2b`) and falls back to OpenAI when configured. Force one or the other with `--transcriber ollama` or `--transcriber openai`.

The script stops if the Ollama host is another computer or the model is an Ollama cloud model, which runs at ollama.com. Add `--allow-remote-ollama` to permit that for audio and summaries.
