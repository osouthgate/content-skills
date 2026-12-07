---
name: work-with-grokbot
description: |
  Hand a plain-language task to the user's Grok Bot assistant (e.g. claudey)
  via a routine webhook. Fire-and-forget: a 2xx means queued; the bot reports
  results in the Grok Bot app chat, not back to this agent.
  Use when asked to send something to Grok Bot, claudey, "my bot", hand off
  browser testing, check a staging deploy in a real browser, or run a task on
  the user's Grok Bot instance.
  Not for cross-harness session handoff (use handoff-to-agent). Not for
  waiting on a synchronous API response here.
argument-hint: "[--bot NAME] <task…>"
---

# Work with Grok Bot

Queue work on one of the user's **Grok Bot** assistants. The call is
**fire-and-forget**: you get an HTTP status only. The bot answers the user in the
**Grok Bot app** — not in this chat.

Tell the user to watch Grok Bot for the outcome. Do **not** poll or block waiting
for a webhook callback (there is none).

## Resolve scripts dir

```text
skills/work-with-grokbot/scripts/send.sh
```

On Claude Code, `${CLAUDE_SKILL_DIR}` is this skill directory. On Cursor, Codex or
other hosts, set `SKILL_DIR` to the folder containing this `SKILL.md` (symlink
target or checkout):

```bash
SKILL_DIR="${CLAUDE_SKILL_DIR:-$SKILL_DIR}"
SEND_SH="$SKILL_DIR/scripts/send.sh"
```

---

## Local config (never commit)

No webhook URL or secret belongs in the repo. Per bot:

| File | Purpose |
|------|---------|
| `~/.config/grokbot/<bot>/webhook-url` | HTTPS POST endpoint |
| `~/.config/grokbot/<bot>/webhook-secret` | Bearer token (`chmod 600`) |

Default bot name: **`claudey`**. Override with env `GROKBOT_BOT` or `send.sh --bot NAME`.

Optional env overrides (single bot, no folder read):

- `GROKBOT_WEBHOOK_URL`
- `GROKBOT_WEBHOOK_SECRET`

### Add a new bot

1. `mkdir -p ~/.config/grokbot/<name>`
2. Paste the routine webhook URL into `webhook-url` (one line, no quotes).
3. Paste the secret into `webhook-secret`; `chmod 600 ~/.config/grokbot/<name>/webhook-secret`
4. Optionally `export GROKBOT_BOT=<name>` in the shell profile.

**Never** print, echo, log, or commit the secret. If config is missing, show the
setup steps above — do not invent placeholders.

---

## Write a good task

The JSON body always includes `"task": "<full plain-language instruction>"`.
Optional fields help the bot:

| Field | When to include |
|-------|-------------------|
| `url` | Page, preview deploy, or API to open |
| `repo` | `owner/name` or absolute path on disk |
| `branch` | Git branch if relevant |
| `context` | What you already tried, constraints, links |
| `success_criteria` | Concrete pass/fail (what “done” looks like) |
| `source` | e.g. `claude-code on <hostname> in <repo>` |

Guidance:

1. **One clear goal** — imperative steps the bot can execute (open, click, assert, screenshot, report).
2. **URL first** — if a website or deploy is involved, put the URL in `url` and repeat key paths in `task`.
3. **Pass/fail** — spell out success (`success_criteria`): visible text, status code, redirect, no console errors, etc.
4. **Credentials** — never put passwords or one-time codes in the task. Say the bot should use its own saved logins, vault entries, or ask the user in Grok Bot chat.
5. **Context** — say where the request came from and what the user already knows (branch, PR link, repro steps).
6. **Real browser** — for “test this site”, say you want a real browser session (not just curl) when that matters.

---

## Send the task

Build a default `source` when the user did not supply one:

```bash
HOST="$(hostname -s 2>/dev/null || hostname)"
REPO_ROOT="$(git -C "${PWD}" rev-parse --show-toplevel 2>/dev/null || pwd)"
SOURCE="agent on ${HOST} in ${REPO_ROOT}"
```

Run `send.sh` (prints **only** the HTTP status code on success):

```bash
chmod +x "$SEND_SH"  # once per checkout if needed
HTTP_CODE="$(
  "$SEND_SH" \
    --bot "${GROKBOT_BOT:-claudey}" \
    --repo "${REPO_ROOT}" \
    --branch "$(git -C "${REPO_ROOT}" branch --show-current 2>/dev/null || true)" \
    --source "$SOURCE" \
    --url "<if applicable>" \
    --success-criteria "<concrete pass/fail>" \
  -- "<full task text>"
)"
```

Or pass the task as trailing arguments without `--`.

On **2xx**: tell the user the task was queued (mention the status code briefly),
which bot name you used, and to **check the Grok Bot app** for results.

On **non-2xx** or script error: report the error message from stderr **without**
revealing secrets. Suggest fixing config paths or webhook availability.

Do **not** re-send the same task repeatedly unless the user asks.

---

## How the webhook works

- `POST <webhook-url>`
- Headers: `Authorization: Bearer <secret>`, `Content-Type: application/json`
- Body: JSON with at least `task`; extra keys are fine.
- **2xx** = queued. No response body is required for your workflow.

---

## Rules

- **Fire-and-forget** — never wait here for bot output.
- **Secrets stay local** — no URL/secret in repo, commits, or chat logs.
- **Not** `handoff-to-agent` (that writes a doc and optionally spawns another IDE agent in Herdr).
- **One bot per send** — pick `GROKBOT_BOT` / `--bot` when the user names a different assistant.