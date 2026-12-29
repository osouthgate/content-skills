# handoff-to-agent

Cross-harness session handoff for Claude Code, Cursor, Codex, and AGY.

Writes a handoff document (goal, decisions, remaining work, first move), prints a
paste-ready first-move prompt, then **asks before** spawning the target agent in
Herdr when available.

```text
/handoff-to-agent cursor
/handoff-to-agent claude "finish auth middleware"
/handoff-to-agent agy
/handoff-to-agent google   # alias for agy
/handoff-to-agent codex
```

Not the same as gstack `/handoff` (same-person next-session wrap) or
`/context-save` / `/context-restore`. This skill transfers work **to another
agent harness**.

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install handoff-to-agent@content-skills
```

Session-only from a checkout:

```bash
claude --plugin-dir /path/to/content-skills/handoff-to-agent
```

### Cursor / Codex / other hosts

Symlink the skill folder (one source of truth):

```bash
ln -s /path/to/content-skills/handoff-to-agent/skills/handoff-to-agent \
  ~/.cursor/skills/handoff-to-agent

# optional also:
ln -s /path/to/content-skills/handoff-to-agent/skills/handoff-to-agent \
  ~/.agents/skills/handoff-to-agent
```

## Targets

| Arg | CLI launched |
|---|---|
| `cursor` | `agent` |
| `claude` | `claude` |
| `codex` | `codex` |
| `agy` / `google` | `agy` |

## What it writes

```text
~/.local/share/handoffs/<repo-name>-<path-hash>/YYYYMMDD-HHMMSS-<target>-<random>.md
```

Only you can open these files (folders `0700`, files `0600`). Each handoff is a new
file. Handoffs from version 0.1 stay in `<repo-name>/`.

The script writes nothing if `~/.local` or `~/.local/share` is a symlink, or if another user
owns or could write to a folder above the handoffs. It does not change the mode of those
folders. A sticky folder such as `/tmp` is accepted, if root or you own it. A link in the
path to your home folder is also accepted, if root or you own it. Your home folder must exist.

A folder that its group can write to is accepted only on Linux, and only if it has no ACL
and the group is your own, with no other user in it. In a sandbox that hides root, the
script cannot see which hidden user owns a folder. It accepts such a folder only if group
and others cannot write to it. It refuses a link of a hidden user in the path to
your home folder. If root owns that link, set `HOME` to the real path.

## Herdr spawn (after you confirm)

1. Prefer `herdr-app do tab.new … --task "…"` when the window is available.
2. Else `hc run --bg --outlive-parent … <cli> "…"`.
3. Else fail soft: keep the paste-ready prompt for manual paste.

Interactive only — never headless `-p` / `exec` modes.

## Scripts

```bash
# Git snapshot only (JSON on stdout)
python3 skills/handoff-to-agent/scripts/write_handoff.py --git-snapshot

# Write a handoff file from a JSON payload (or --payload - for stdin)
python3 skills/handoff-to-agent/scripts/write_handoff.py --new-payload   # makes a private file for it
python3 skills/handoff-to-agent/scripts/write_handoff.py \
  --target cursor --payload "$PAYLOAD_FILE"

# Detect Herdr / resolve target (no launch)
python3 skills/handoff-to-agent/scripts/spawn_target.py --detect
python3 skills/handoff-to-agent/scripts/spawn_target.py --resolve cursor

# Launch (skill asks the human first)
python3 skills/handoff-to-agent/scripts/spawn_target.py \
  --launch --target cursor --cwd /path/to/repo \
  --handoff-file "$HANDOFF_FILE" --sha256 "$HANDOFF_SHA256"
```
