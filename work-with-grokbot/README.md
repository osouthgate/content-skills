# work-with-grokbot

Hand a plain-language task to your **Grok Bot** assistant (default bot name:
`claudey`). Three routes:

1. **Routine webhook + local inbox (default).** Read the bot's Markdown report on
   **this machine** under `~/.claude/grokbot-inbox/<bot>/<id>.md`.
2. **Courier folder (opt-in).** A shared `agent-courier` folder in Dropbox (or Google
   Drive). One write-once file per ask and per result; claims by create-if-absent.
   Works from any machine or cloud session, and for Claude, Codex, ChatGPT and
   Grok Bot alike. Protocol:
   [references/courier.md](skills/work-with-grokbot/references/courier.md). Helper:
   `scripts/courier.py` (makes and checks the files).
3. **Pull request comment (cloud session).** Grok Bot comments on a private pull
   request and the comment wakes the session. No polling. Tested once with a short
   comment. Protocol:
   [references/pull-request.md](skills/work-with-grokbot/references/pull-request.md).

The user also gets the outcome in the Grok Bot app.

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

## Courier folder round trip

```bash
R=work-with-grokbot/skills/work-with-grokbot/scripts/courier.py
python3 "$R" new-ask --from claude --to grok --ask "Check the staging login page" --links "PR 12"
# JSON: id, path (inbox/<id>--to-grok.md), content. Create that file with your connector.
python3 "$R" mine --me grok < names.txt      # worker: keep the asks for me
python3 "$R" new-claim --id <id> --by grok   # worker: claims/<id>.md
python3 "$R" new-result --id <id> --from grok --status done --result "Pass"
python3 "$R" check results/<id>.md           # validate a file
```

## Webhook round trip

1. **`send.sh`** — queues the task; prints **request id** and **HTTP status** (two lines).
   Exit 0 is queued, 1 is not queued, 3 is unknown (timeout or server error): the bot may
   have the task, so look for the report before you send again. It stops after 30 seconds
   (`GROKBOT_TIMEOUT_SECS`).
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

# Private text: not in the command line
"$ROOT/send.sh" --task-file task.txt

# Try it with a server of your own on this machine; the real URL and secret are not read
"$ROOT/send.sh" --mock http://127.0.0.1:8080/ -- "test"

"$ROOT/inbox.sh" wait 20251207T120000-ab12
"$ROOT/inbox.sh" list --bot claudey
```

`shellcheck` clean. Tests: `python3 -m unittest tests.test_grokbot_inbox tests.test_grokbot_courier tests.test_grokbot_send`.

## License

MIT — see [LICENSE](../LICENSE).