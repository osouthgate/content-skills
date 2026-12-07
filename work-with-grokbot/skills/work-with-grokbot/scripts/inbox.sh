#!/usr/bin/env bash
# inbox.sh — list, show, or wait for Grok Bot inbox report files on this machine.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=_lib.sh
source "${SCRIPT_DIR}/_lib.sh"

BOT="$(grokbot_default_bot)"
WAIT_INTERVAL="${GROKBOT_INBOX_POLL_SECS:-5}"
DEFAULT_WAIT_SECS=900

usage() {
  cat <<'EOF' >&2
Usage:
  inbox.sh list [--bot NAME]
  inbox.sh show <id> [--bot NAME]
  inbox.sh wait <id> [timeout_seconds] [--bot NAME]

Reports live under ~/.claude/grokbot-inbox/<bot>/<id>.md (YAML front matter + body).
List is newest first (by file mtime). wait exits when status is done, failed,
blocked, or needs_user (not while status is accepted or missing).
Default wait timeout: 900 seconds (15 minutes). Poll interval: GROKBOT_INBOX_POLL_SECS (default 5).
EOF
}

die() {
  echo "inbox.sh: $*" >&2
  exit 1
}

consume_bot_flag() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --bot)
        [[ $# -ge 2 ]] || die "--bot requires a value"
        BOT="$2"
        shift 2
        ;;
      *)
        break
        ;;
    esac
  done
  # Return remaining args via global REMAINING_ARGS array.
  REMAINING_ARGS=("$@")
}

cmd_list() {
  local dir
  dir="$(grokbot_inbox_dir "$BOT")"
  if [[ ! -d "$dir" ]]; then
    echo "inbox.sh: no inbox directory for bot '${BOT}' (${dir})" >&2
    exit 0
  fi
  local -a files=()
  local f
  while IFS= read -r f; do
    [[ -n "$f" ]] && files+=("$f")
  done < <(find "$dir" -maxdepth 1 -type f -name '*.md' -printf '%T@ %p\n' 2>/dev/null | sort -rn | cut -d' ' -f2-)
  if [[ ${#files[@]} -eq 0 ]]; then
    exit 0
  fi
  for f in "${files[@]}"; do
    local base id status task
    base="$(basename "$f")"
    id="${base%.md}"
    status="$(grokbot_report_status "$f")"
    task="$(grokbot_frontmatter_get "$f" "task")"
    printf '%s\t%s\t%s\n' "$id" "${status:-?}" "${task:-}"
  done
}

cmd_show() {
  local id="$1"
  grokbot_validate_id "$id" || die "invalid id: ${id}"
  local path
  path="$(grokbot_inbox_dir "$BOT")/${id}.md"
  [[ -f "$path" ]] || die "report not found: ${path}"
  cat "$path"
}

cmd_wait() {
  local id="$1"
  local timeout="${2:-$DEFAULT_WAIT_SECS}"
  grokbot_validate_id "$id" || die "invalid id: ${id}"
  [[ "$timeout" =~ ^[0-9]+$ ]] || die "timeout must be a positive integer (seconds)"
  local path dir status deadline
  dir="$(grokbot_inbox_dir "$BOT")"
  path="${dir}/${id}.md"
  deadline=$((SECONDS + timeout))
  while true; do
    if [[ -f "$path" ]]; then
      status="$(grokbot_report_status "$path")"
      if grokbot_waitable_status "$status"; then
        cat "$path"
        exit 0
      fi
    fi
    if ((SECONDS >= deadline)); then
      die "timed out after ${timeout}s waiting for ${path} (terminal status: done|failed|blocked|needs_user)"
    fi
    sleep "$WAIT_INTERVAL"
  done
}

main() {
  [[ $# -ge 1 ]] || {
    usage
    exit 1
  }
  local cmd="$1"
  shift
  case "$cmd" in
    list)
      consume_bot_flag "$@"
      [[ ${#REMAINING_ARGS[@]} -eq 0 ]] || die "unexpected arguments: ${REMAINING_ARGS[*]}"
      cmd_list
      ;;
    show)
      [[ $# -ge 1 ]] || die "show requires <id>"
      local id="$1"
      shift
      consume_bot_flag "$@"
      [[ ${#REMAINING_ARGS[@]} -eq 0 ]] || die "unexpected arguments: ${REMAINING_ARGS[*]}"
      cmd_show "$id"
      ;;
    wait)
      [[ $# -ge 1 ]] || die "wait requires <id>"
      local id="$1"
      shift
      local timeout="$DEFAULT_WAIT_SECS"
      if [[ $# -ge 1 && "$1" =~ ^[0-9]+$ ]]; then
        timeout="$1"
        shift
      fi
      consume_bot_flag "$@"
      [[ ${#REMAINING_ARGS[@]} -eq 0 ]] || die "unexpected arguments: ${REMAINING_ARGS[*]}"
      cmd_wait "$id" "$timeout"
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      die "unknown command: ${cmd} (try --help)"
      ;;
  esac
}

main "$@"