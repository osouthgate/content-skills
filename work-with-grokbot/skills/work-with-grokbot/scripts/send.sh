#!/usr/bin/env bash
# send.sh — queue a task on Grok Bot via the routine webhook.
# Prints only the HTTP status code on success. Never prints the webhook secret.

set -euo pipefail

BOT="${GROKBOT_BOT:-claudey}"
WEBHOOK_URL="${GROKBOT_WEBHOOK_URL:-}"
WEBHOOK_SECRET="${GROKBOT_WEBHOOK_SECRET:-}"
EXTRA_URL=""
EXTRA_REPO=""
EXTRA_BRANCH=""
EXTRA_CONTEXT=""
EXTRA_SUCCESS=""
EXTRA_SOURCE=""

usage() {
  cat <<'EOF' >&2
Usage: send.sh [options] -- <task text>
       send.sh [options] <task text>

Options:
  --bot NAME            Bot folder under ~/.config/grokbot/ (default: claudey or GROKBOT_BOT)
  --url URL             Optional url field in the JSON body (page or deploy to check)
  --repo PATH           Optional repo field (path or owner/name)
  --branch NAME         Optional branch field
  --context TEXT        Optional free-form context for the bot
  --success-criteria TEXT
                        Optional pass/fail criteria
  --source TEXT         Optional source label (e.g. "claude-code on host in repo")
  -h, --help            Show this help

Config (never commit these):
  GROKBOT_WEBHOOK_URL / GROKBOT_WEBHOOK_SECRET override files under:
  ~/.config/grokbot/<bot>/webhook-url
  ~/.config/grokbot/<bot>/webhook-secret   (chmod 600 recommended)

A 2xx HTTP status means the task was queued. The bot replies in the Grok Bot app.
EOF
}

die() {
  echo "send.sh: $*" >&2
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "required command not found: $1"
}

read_config_file() {
  local path="$1"
  local label="$2"
  if [[ ! -f "$path" ]]; then
    die "missing ${label} (expected file: ${path}). See skill setup: create ~/.config/grokbot/${BOT}/ and add webhook-url and webhook-secret (secret chmod 600)."
  fi
  # Trim trailing newline/whitespace; do not log contents.
  tr -d '\r\n' <"$path" | sed -e 's/[[:space:]]*$//'
}

TASK_ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --bot)
      [[ $# -ge 2 ]] || die "--bot requires a value"
      BOT="$2"
      shift 2
      ;;
    --url)
      [[ $# -ge 2 ]] || die "--url requires a value"
      EXTRA_URL="$2"
      shift 2
      ;;
    --repo)
      [[ $# -ge 2 ]] || die "--repo requires a value"
      EXTRA_REPO="$2"
      shift 2
      ;;
    --branch)
      [[ $# -ge 2 ]] || die "--branch requires a value"
      EXTRA_BRANCH="$2"
      shift 2
      ;;
    --context)
      [[ $# -ge 2 ]] || die "--context requires a value"
      EXTRA_CONTEXT="$2"
      shift 2
      ;;
    --success-criteria)
      [[ $# -ge 2 ]] || die "--success-criteria requires a value"
      EXTRA_SUCCESS="$2"
      shift 2
      ;;
    --source)
      [[ $# -ge 2 ]] || die "--source requires a value"
      EXTRA_SOURCE="$2"
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    --)
      shift
      TASK_ARGS+=("$@")
      break
      ;;
    -*)
      die "unknown option: $1 (try --help)"
      ;;
    *)
      TASK_ARGS+=("$@")
      break
      ;;
  esac
done

if [[ ${#TASK_ARGS[@]} -eq 0 ]]; then
  usage
  die "task text is required"
fi

TASK="${TASK_ARGS[*]}"
[[ -n "${TASK//[[:space:]]/}" ]] || die "task text is required"

require_cmd curl
require_cmd jq

CONFIG_DIR="${HOME}/.config/grokbot/${BOT}"

if [[ -z "$WEBHOOK_URL" ]]; then
  WEBHOOK_URL="$(read_config_file "${CONFIG_DIR}/webhook-url" "webhook URL")"
fi
if [[ -z "$WEBHOOK_SECRET" ]]; then
  WEBHOOK_SECRET="$(read_config_file "${CONFIG_DIR}/webhook-secret" "webhook secret")"
fi

[[ -n "$WEBHOOK_URL" ]] || die "webhook URL is empty"
[[ -n "$WEBHOOK_SECRET" ]] || die "webhook secret is empty"

# Build JSON safely; optional fields only when non-empty.
# shellcheck disable=SC2016
BODY="$(
  jq -n \
    --arg task "$TASK" \
    --arg url "$EXTRA_URL" \
    --arg repo "$EXTRA_REPO" \
    --arg branch "$EXTRA_BRANCH" \
    --arg context "$EXTRA_CONTEXT" \
    --arg success_criteria "$EXTRA_SUCCESS" \
    --arg source "$EXTRA_SOURCE" \
    '{
      task: $task
    }
    + (if $url != "" then {url: $url} else {} end)
    + (if $repo != "" then {repo: $repo} else {} end)
    + (if $branch != "" then {branch: $branch} else {} end)
    + (if $context != "" then {context: $context} else {} end)
    + (if $success_criteria != "" then {success_criteria: $success_criteria} else {} end)
    + (if $source != "" then {source: $source} else {} end)'
)"

# Write body to a temp file so the secret never appears in argv or shell traces.
TMP_BODY="$(mktemp)"
trap 'rm -f "$TMP_BODY"' EXIT
printf '%s' "$BODY" >"$TMP_BODY"

HTTP_CODE="$(
  curl -sS -o /dev/null -w '%{http_code}' \
    -X POST "$WEBHOOK_URL" \
    -H "Authorization: Bearer ${WEBHOOK_SECRET}" \
    -H "Content-Type: application/json" \
    --data-binary @"$TMP_BODY"
)"

if [[ "$HTTP_CODE" =~ ^2 ]]; then
  printf '%s\n' "$HTTP_CODE"
  exit 0
fi

die "webhook returned HTTP ${HTTP_CODE} (expected 2xx). Task was not queued."