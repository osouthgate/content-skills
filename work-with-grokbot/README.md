# work-with-grokbot

Hand a plain-language task to your **Grok Bot** assistant (default bot name:
`claudey`). The skill POSTs to Grok Bot's **routine webhook** and returns only
the HTTP status. The bot works in the Grok Bot app and reports there — not back
to the agent that sent the task.

Typical asks:

- Test this website in a **real browser**
- Check the staging deploy
- Run a multi-step check you want on your always-on bot

```text
"Send this to claudey: open https://staging.example.com and confirm login works"
"Hand off browser testing for the preview URL to Grok Bot"
```

Not the same as [`handoff-to-agent`](../handoff-to-agent/README.md) (cross-harness
session doc + optional Herdr spawn).

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install work-with-grokbot@content-skills
```

Session-only from a checkout:

```bash
claude --plugin-dir /path/to/content-skills/work-with-grokbot
```

### Cursor / Codex / other hosts

Symlink the canonical skill folder:

```bash
ln -s /path/to/content-skills/work-with-grokbot/skills/work-with-grokbot \
  ~/.cursor/skills/work-with-grokbot

# optional also:
ln -s /path/to/content-skills/work-with-grokbot/skills/work-with-grokbot \
  ~/.codex/skills/work-with-grokbot
```

Read [SKILL.md](skills/work-with-grokbot/SKILL.md) before using it.

## Webhook config (local only — never commit)

Per bot, under `~/.config/grokbot/<bot>/`:

| File | Content |
|------|---------|
| `webhook-url` | Routine webhook HTTPS URL (one line) |
| `webhook-secret` | Bearer secret (`chmod 600`) |

Default bot folder: `claudey`. Another bot: `export GROKBOT_BOT=mybot` or
`send.sh --bot mybot`.

Optional overrides: `GROKBOT_WEBHOOK_URL`, `GROKBOT_WEBHOOK_SECRET`.

### New bot checklist

```bash
BOT=claudey   # or your bot id
mkdir -p ~/.config/grokbot/"$BOT"
# paste URL and secret into the two files (editor — do not commit)
chmod 600 ~/.config/grokbot/"$BOT"/webhook-secret
```

Agents using the skill must **never** print or log the secret.

## Script

```bash
SEND=work-with-grokbot/skills/work-with-grokbot/scripts/send.sh
chmod +x "$SEND"

"$SEND" --url "https://example.com" --success-criteria "Home shows Welcome" \
  -- "Open the URL in a real browser and confirm the headline"
# prints e.g. 200
```

`shellcheck` clean when available. Missing config exits non-zero with a setup hint.

## License

MIT — see [LICENSE](../LICENSE).