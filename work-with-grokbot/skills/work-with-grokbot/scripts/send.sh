#!/usr/bin/env bash
# send.sh — queue a task on Grok Bot via the routine webhook.
# On success prints the request id and HTTP status (two lines). Never prints the secret.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=_lib.sh
source "${SCRIPT_DIR}/_lib.sh"

BOT="$(grokbot_default_bot)"
WEBHOOK_URL="${GROKBOT_WEBHOOK_URL:-}"
WEBHOOK_SECRET="${GROKBOT_WEBHOOK_SECRET:-}"
REQUEST_ID=""
EXTRA_URL=""
EXTRA_REPO=""
EXTRA_BRANCH=""
EXTRA_CONTEXT=""
EXTRA_SUCCESS=""
EXTRA_SOURCE=""
EXTRA_REPLY_TO=""

usage() {
  cat <<'EOF' >&2
Usage: send.sh [options] -- <task text>
       send.sh [options] <task text>

Options:
  --bot NAME            Bot folder under ~/.config/grokbot/ (default: claudey or GROKBOT_BOT)
  --id ID               Request id (default: generated UTC timestamp + random hex)
  --url URL             Optional url field in the JSON body (page or deploy to check)
  --repo PATH           Optional repo field (path or owner/name)
  --branch NAME         Optional branch field
  --context TEXT        Optional free-form context for the bot
  --success-criteria TEXT
                        Optional pass/fail criteria
  --source TEXT         Optional source label (default: "<hostname> <cwd>")
  --reply-to TEXT       Where the bot writes the result (default: the local inbox path).
                        For the courier route use: dropbox:/agent-courier/results/<id>.md
  -h, --help            Show this help

Config (never commit these):
  GROKBOT_WEBHOOK_URL / GROKBOT_WEBHOOK_SECRET override files under:
  ~/.config/grokbot/<bot>/webhook-url
  ~/.config/grokbot/<bot>/webhook-secret   (chmod 600 recommended)

Payload always includes id, reply_to, and source. reply_to is the local inbox
(~/.claude/grokbot-inbox/<bot>/) unless --reply-to is given. With --reply-to the
bot is told to write the result there instead, and the literal <id> in the value
is replaced by the request id (a value without <id> is refused).
On success prints two lines: request id, then HTTP status code.
A 2xx means queued; the bot writes the report to the reply_to place.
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
    --id)
      [[ $# -ge 2 ]] || die "--id requires a value"
      REQUEST_ID="$2"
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
    --reply-to)
      [[ $# -ge 2 ]] || die "--reply-to requires a value"
      EXTRA_REPLY_TO="$2"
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

if [[ -z "$REQUEST_ID" ]]; then
  REQUEST_ID="$(grokbot_generate_id)"
fi
grokbot_validate_id "$REQUEST_ID" || die "invalid --id (use filename-safe characters): ${REQUEST_ID}"

if [[ -z "$EXTRA_SOURCE" ]]; then
  EXTRA_SOURCE="$(grokbot_default_source)"
fi

if [[ -n "$EXTRA_REPLY_TO" ]]; then
  case "$EXTRA_REPLY_TO" in
    *'<id>'*) REPLY_TO="${EXTRA_REPLY_TO//<id>/$REQUEST_ID}" ;;
    *) die "--reply-to must contain <id> (it is replaced by the request id): ${EXTRA_REPLY_TO}" ;;
  esac
else
  REPLY_TO="$(grokbot_reply_to "$BOT")"
fi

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

# shellcheck disable=SC2016
BODY="$(
  jq -n \
    --arg id "$REQUEST_ID" \
    --arg task "$TASK" \
    --arg reply_to "$REPLY_TO" \
    --arg source "$EXTRA_SOURCE" \
    --arg url "$EXTRA_URL" \
    --arg repo "$EXTRA_REPO" \
    --arg branch "$EXTRA_BRANCH" \
    --arg context "$EXTRA_CONTEXT" \
    --arg success_criteria "$EXTRA_SUCCESS" \
    '{
      id: $id,
      task: $task,
      reply_to: $reply_to,
      source: $source
    }
    + (if $url != "" then {url: $url} else {} end)
    + (if $repo != "" then {repo: $repo} else {} end)
    + (if $branch != "" then {branch: $branch} else {} end)
    + (if $context != "" then {context: $context} else {} end)
    + (if $success_criteria != "" then {success_criteria: $success_criteria} else {} end)'
)"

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
  printf '%s\n' "$REQUEST_ID"
  printf '%s\n' "$HTTP_CODE"
  exit 0
fi

die "webhook returned HTTP ${HTTP_CODE} (expected 2xx). Task was not queued."