#!/usr/bin/env bash
# shellcheck shell=bash
# _lib.sh — shared helpers for work-with-grokbot scripts (source, do not execute).

_grokbot_lib_loaded() { :; }

grokbot_default_bot() {
  printf '%s' "${GROKBOT_BOT:-claudey}"
}

grokbot_inbox_dir() {
  local bot="${1:-$(grokbot_default_bot)}"
  printf '%s' "${HOME}/.claude/grokbot-inbox/${bot}"
}

grokbot_reply_to() {
  local bot="${1:-$(grokbot_default_bot)}"
  # Literal tilde path for the bot to resolve on the user's machine.
  # shellcheck disable=SC2088
  printf '~/.claude/grokbot-inbox/%s/' "$bot"
}

grokbot_default_source() {
  local host
  host="$(hostname -s 2>/dev/null || hostname)"
  printf '%s %s' "$host" "$(pwd)"
}

grokbot_generate_id() {
  local stamp rand
  stamp="$(date -u +%Y%m%dT%H%M%S)"
  if command -v od >/dev/null 2>&1 && [[ -r /dev/urandom ]]; then
    rand="$(od -An -N2 -tx1 /dev/urandom | tr -d ' \n')"
  else
    rand="$(printf '%04x' $((RANDOM % 65536)))"
  fi
  # Keep first 4 hex chars for filename safety and brevity.
  rand="${rand:0:4}"
  printf '%s-%s' "$stamp" "$rand"
}

grokbot_validate_id() {
  local id="$1"
  if [[ ! "$id" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
    return 1
  fi
  case "$id" in
    *..* | */* | *\\*) return 1 ;;
  esac
}

# Read one YAML front-matter key from a Grok Bot inbox report (.md).
grokbot_frontmatter_get() {
  local file="$1" key="$2"
  awk -v want="$key" '
    /^---[[:space:]]*$/ {
      if (open == 0) {
        open = 1
        in_fm = 1
        next
      }
      if (in_fm == 1) {
        exit 0
      }
    }
    in_fm == 1 && $0 ~ /^[A-Za-z0-9_.-]+:/ {
      line_key = $0
      sub(/:.*/, "", line_key)
      if (line_key == want) {
        val = $0
        sub(/^[^:]*:[[:space:]]*/, "", val)
        gsub(/^["'\'']|["'\'']$/, "", val)
        print val
        exit 0
      }
    }
  ' "$file"
}

grokbot_report_status() {
  local file="$1"
  grokbot_frontmatter_get "$file" "status"
}

grokbot_waitable_status() {
  local status="$1"
  case "$status" in
    done | failed | blocked | needs_user) return 0 ;;
    *) return 1 ;;
  esac
}