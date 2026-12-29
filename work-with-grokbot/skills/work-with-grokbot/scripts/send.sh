#!/usr/bin/env bash
# send.sh — queue a task on Grok Bot via the routine webhook.
# On success prints the request id and HTTP status (two lines). Never prints the secret.
# Exit codes: 0 queued, 1 not queued, 3 unknown (the bot may have the task).

{ set +x; } 2>/dev/null # a shell trace would print the secret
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
TASK_FILE=""
MOCK_URL=""

usage() {
  cat <<'EOF' >&2
Usage: send.sh [options] -- <task text>
       send.sh [options] <task text>
       send.sh [options] --task-file FILE

Options:
  --task-file FILE      Read the task from a file (- for stdin). Other users of this machine
                        can see a command's arguments, so use this for private text.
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
  --mock URL            Test only: send to http://127.0.0.1:PORT with a made-up secret.
                        The configured URL and secret are not read.
  -h, --help            Show this help

Config (never commit these):
  GROKBOT_WEBHOOK_URL / GROKBOT_WEBHOOK_SECRET override files under:
  ~/.config/grokbot/<bot>/webhook-url
  ~/.config/grokbot/<bot>/webhook-secret   (chmod 600 recommended)

Payload always includes id, reply_to, and source. reply_to is the local inbox
(~/.claude/grokbot-inbox/<bot>/) unless --reply-to is given. With --reply-to the
bot is told to write the result there instead, and the literal <id> in the value
is replaced by the request id (a value without <id> is refused).
The webhook URL must be HTTPS. A redirect is not followed. The request stops after
GROKBOT_TIMEOUT_SECS seconds (default 30, 1 to 300).

Exit 0: queued (2xx). Prints two lines: request id, then HTTP status code. The bot
        writes the report to the reply_to place.
Exit 1: not queued. Nothing was sent, or the webhook refused it (3xx or 4xx).
Exit 3: unknown (timeout, lost connection, 408 or 5xx). Prints two lines: request id,
        then "unknown". The bot may have the task. Look for its report first. If you
        send again, use --id with the same id.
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
    --task-file)
      [[ $# -ge 2 ]] || die "--task-file requires a value"
      TASK_FILE="$2"
      shift 2
      ;;
    --mock)
      [[ $# -ge 2 ]] || die "--mock requires a value"
      MOCK_URL="$2"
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

if [[ -n "$TASK_FILE" ]]; then
  [[ ${#TASK_ARGS[@]} -eq 0 ]] || die "give the task text or --task-file, not both"
  if [[ "$TASK_FILE" == "-" ]]; then
    TASK="$(cat)"
  else
    [[ -r "$TASK_FILE" && ! -d "$TASK_FILE" ]] || die "cannot read the task file: ${TASK_FILE}"
    TASK="$(cat -- "$TASK_FILE")"
  fi
elif [[ ${#TASK_ARGS[@]} -eq 0 ]]; then
  usage
  die "task text is required"
else
  TASK="${TASK_ARGS[*]}"
fi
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

TIMEOUT_SECS="${GROKBOT_TIMEOUT_SECS:-30}"
if [[ ! "$TIMEOUT_SECS" =~ ^[1-9][0-9]{0,2}$ ]] || ((TIMEOUT_SECS > 300)); then
  die "GROKBOT_TIMEOUT_SECS must be a whole number from 1 to 300"
fi

require_cmd curl
require_cmd jq

CONFIG_DIR="${HOME}/.config/grokbot/${BOT}"

if [[ -n "$MOCK_URL" ]]; then
  [[ "$MOCK_URL" =~ ^http://127\.0\.0\.1:[0-9]+(/[^[:space:][:cntrl:]]*)?$ ]] ||
    die "--mock takes http://127.0.0.1:PORT only"
  WEBHOOK_URL="$MOCK_URL"
  WEBHOOK_SECRET="mock-secret"
fi

if [[ -z "$WEBHOOK_URL" ]]; then
  WEBHOOK_URL="$(read_config_file "${CONFIG_DIR}/webhook-url" "webhook URL")"
fi
if [[ -z "$WEBHOOK_SECRET" ]]; then
  WEBHOOK_SECRET="$(read_config_file "${CONFIG_DIR}/webhook-secret" "webhook secret")"
fi

[[ -n "$WEBHOOK_URL" ]] || die "webhook URL is empty"
[[ -n "$WEBHOOK_SECRET" ]] || die "webhook secret is empty"

if [[ -n "$MOCK_URL" ]]; then
  # A proxy setting must not carry the mock request to another machine.
  TRANSPORT=(--proto '=http' --noproxy '*')
else
  # No user name in the URL: it can hide the real host.
  [[ "$WEBHOOK_URL" =~ ^[Hh][Tt][Tt][Pp][Ss]://[^/?#@[:space:][:cntrl:]]+([/?#][^[:space:][:cntrl:]]*)?$ ]] ||
    die "the webhook URL must be one https:// URL with no user name or spaces. Nothing was sent."
  TRANSPORT=(--proto '=https')
fi
[[ ! "$WEBHOOK_SECRET" =~ [[:cntrl:]] ]] || die "the webhook secret has a line break or control character. Nothing was sent."

# Other users can see a program's arguments. So the text goes to jq, and the URL and the secret go to curl, on stdin.
json_field() {
  [[ -n "$2" ]] || return 0
  printf ',"%s":' "$1"
  printf '%s' "$2" | jq -Rs .
}

curl_quoted() {
  local value="${1//\\/\\\\}"
  printf '%s = "%s"\n' "$2" "${value//\"/\\\"}"
}

curl_config() {
  curl_quoted "$WEBHOOK_URL" url
  curl_quoted "Authorization: Bearer ${WEBHOOK_SECRET}" header
}

TMP_BODY="$(mktemp)"
trap 'rm -f "$TMP_BODY"' EXIT
{
  printf '{"id":"%s"' "$REQUEST_ID"
  json_field task "$TASK"
  json_field reply_to "$REPLY_TO"
  json_field source "$EXTRA_SOURCE"
  json_field url "$EXTRA_URL"
  json_field repo "$EXTRA_REPO"
  json_field branch "$EXTRA_BRANCH"
  json_field context "$EXTRA_CONTEXT"
  json_field success_criteria "$EXTRA_SUCCESS"
  printf '}'
} >"$TMP_BODY"

echo "send.sh: sending request ${REQUEST_ID}" >&2

# -q (it must be first) ignores the user's curl settings. No -L: a redirect is an answer, not a new address.
CURL_EXIT=0
HTTP_CODE="$(
  curl -q --config - --silent --globoff "${TRANSPORT[@]}" \
    --connect-timeout 10 --max-time "$TIMEOUT_SECS" \
    -o /dev/null -w '%{http_code}' \
    -H "Content-Type: application/json" \
    --data-binary @"$TMP_BODY" < <(curl_config)
)" || CURL_EXIT=$?

case "$HTTP_CODE" in
  2??)
    printf '%s\n' "$REQUEST_ID" "$HTTP_CODE"
    exit 0
    ;;
  408) ;;
  3?? | 4??)
    die "webhook returned HTTP ${HTTP_CODE} (expected 2xx). Request ${REQUEST_ID} was not queued."
    ;;
  5??) ;;
  *)
    case "$CURL_EXIT" in
      # curl stopped before it could send: bad option or URL, name lookup, connection, TLS.
      1 | 2 | 3 | 4 | 5 | 6 | 7 | 35 | 60 | 77)
        die "no connection to the webhook (curl exit ${CURL_EXIT}). Nothing was sent, so request ${REQUEST_ID} was not queued."
        ;;
    esac
    ;;
esac

printf '%s\n' "$REQUEST_ID" unknown
echo "send.sh: the result of request ${REQUEST_ID} is unknown (HTTP ${HTTP_CODE:-000}, curl exit ${CURL_EXIT}). The bot may have the task. Look for its report before you send again, and then use --id ${REQUEST_ID}." >&2
exit 3
