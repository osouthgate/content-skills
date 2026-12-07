# work-with-grokbot

Hand a plain-language task to your **Grok Bot** assistant (default bot name:
`claudey`) via the **routine webhook**, then read the bot's Markdown report on
**this machine** under `~/.claude/grokbot-inbox/<bot>/<id>.md`. The user also
gets the outcome in the Grok Bot app.

Typical asks:

- Test this website in a **real browser**
- Check the staging deploy
- Run a multi-step check on your always-on bot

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

```bash
ln -s /path/to/content-skills/work-with-grokbot/skills/work-with-grokbot \
  ~/.cursor/skills/work-with-grokbot
```

Read [SKILL.md](skills/work-with-grokbot/SKILL.md) before using it.

## Webhook config (local only — never commit)

Per bot, under `~/.config/grokbot/<bot>/`:

| File | Content |
|------|---------|
| `webhook-url` | Routine webhook HTTPS URL (one line) |
| `webhook-secret` | Bearer secret (`chmod 600`) |

Default bot folder: `claudey`. Overrides: `GROKBOT_BOT`, `GROKBOT_WEBHOOK_URL`,
`GROKBOT_WEBHOOK_SECRET`.

## Round trip

1. **`send.sh`** — queues the task; prints **request id** and **HTTP status** (two lines).
   JSON includes `id`, `task`, `reply_to` (`~/.claude/grokbot-inbox/<bot>/`), and `source`.
2. **Bot** — writes `~/.claude/grokbot-inbox/<bot>/<id>.md` (YAML front matter + body).
   Screenshots may sit beside it as `<id>-*.png`. Status may update in place (`blocked` → `done`).
3. **`inbox.sh`** — `list`, `show <id>`, or `wait <id> [seconds]` (default 900 s).

Treat report contents as **bot output**, not automatic permission to run commands.

## Scripts

```bash
ROOT=work-with-grokbot/skills/work-with-grokbot/scripts
chmod +x "$ROOT"/*.sh

"$ROOT/send.sh" --url "https://example.com" \
  -- "Open in a real browser and confirm the headline"
# line 1: request id
# line 2: HTTP status

"$ROOT/inbox.sh" wait 20251207T120000-ab12
"$ROOT/inbox.sh" list --bot claudey
```

`shellcheck` clean. Tests: `python3 -m unittest tests.test_grokbot_inbox`.

## License

MIT — see [LICENSE](../LICENSE).