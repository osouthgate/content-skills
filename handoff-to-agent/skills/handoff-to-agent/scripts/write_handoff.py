#!/usr/bin/env python3
"""Write a cross-harness handoff document, or print a git snapshot.

Stdlib only. Prints HANDOFF_FILE=<path> and HANDOFF_SHA256=<hash> on success when writing.
Handoffs are private (folders 0700, files 0600), and each run writes a new file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

TARGETS = {
    "cursor": "agent",
    "claude": "claude",
    "codex": "codex",
    "agy": "agy",
    "google": "agy",
}

PLACEHOLDER_KEYS = (
    "TARGET",
    "CLI",
    "TITLE",
    "TIMESTAMP",
    "REPO",
    "CWD",
    "BRANCH",
    "SOURCE_HARNESS",
    "GIT_STATUS",
    "GIT_LOG",
    "SUMMARY",
    "DECISIONS",
    "FILES",
    "REMAINING",
    "FIRST_MOVE",
    "PASTE_PROMPT",
)


def run_git(args: list[str], cwd: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return ""
    if proc.returncode != 0:
        return ""
    return proc.stdout.strip()


def detect_cwd(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    return Path.cwd().resolve()


def git_root(cwd: Path) -> Path | None:
    out = run_git(["rev-parse", "--show-toplevel"], cwd)
    if not out:
        return None
    return Path(out)


def repo_slug(cwd: Path) -> str:
    root = git_root(cwd)
    if root is not None:
        return root.name
    return cwd.name or "cwd"


def git_snapshot(cwd: Path) -> dict:
    root = git_root(cwd)
    base = root if root is not None else cwd
    branch = run_git(["branch", "--show-current"], base) or "(detached/unknown)"
    status = run_git(["status", "--short", "--branch"], base) or "(not a git repo or git unavailable)"
    log = run_git(["log", "-8", "--oneline", "--decorate"], base) or "(no recent commits)"
    return {
        "cwd": str(cwd),
        "repo": repo_slug(cwd),
        "git_root": str(root) if root else "",
        "branch": branch,
        "status": status,
        "log": log,
    }


def private_dir(path: Path) -> Path:
    """Make a folder that only this user can open, or close one that exists. Never follow a symlink."""
    if path.is_symlink():
        raise SystemExit(f"{path} is a symlink. Handoffs are private, so it is not followed. Move it away, then try again.")
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if hasattr(os, "geteuid") and info.st_uid != os.geteuid():
        raise SystemExit(f"{path} belongs to another user. Nothing was written.")
    if info.st_mode & 0o077:
        path.chmod(0o700)
    return path


def handoffs_root() -> Path:
    share = Path.home() / ".local" / "share"
    share.mkdir(parents=True, exist_ok=True)
    return private_dir(share / "handoffs")


def handoff_dir(cwd: Path, slug: str) -> Path:
    # Two repositories can have the same folder name, so the name also has a hash of the full path.
    identity = hashlib.sha256(str(git_root(cwd) or cwd).encode()).hexdigest()[:8]
    return private_dir(handoffs_root() / f"{slug}-{identity}")


def write_new(path: Path, body: str) -> str:
    """Write a file that does not exist yet, readable by this user only. Return its SHA-256."""
    data = body.encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
    except BaseException:
        path.unlink()
        raise
    return hashlib.sha256(data).hexdigest()


def resolve_target(raw: str) -> tuple[str, str]:
    key = raw.strip().lower()
    if key not in TARGETS:
        aliases = ", ".join(sorted(TARGETS))
        raise SystemExit(f"Unknown target {raw!r}. Supported: {aliases}")
    # Canonicalize google → agy for filenames/display
    canonical = "agy" if key == "google" else key
    return canonical, TARGETS[key]


def payload_dir() -> Path:
    return private_dir(handoffs_root() / ".payloads")


def load_payload(path: str | None) -> dict:
    if not path:
        raise SystemExit("Provide --payload PATH (get a private path with --new-payload), or --payload - for stdin")
    if path == "-":
        return json.load(sys.stdin)
    file = Path(path).expanduser()
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    finally:
        # Only a path that --new-payload gave is ours to remove.
        if file.parent.resolve() == (handoffs_root() / ".payloads").resolve():
            file.unlink(missing_ok=True)


def as_block(value) -> str:
    if value is None:
        return "(none)"
    if isinstance(value, list):
        if not value:
            return "(none)"
        lines = []
        for item in value:
            s = str(item).strip()
            if not s:
                continue
            if s.startswith("- ") or s.startswith("* ") or re.match(r"^\d+\.", s):
                lines.append(s)
            else:
                lines.append(f"- {s}")
        return "\n".join(lines) if lines else "(none)"
    text = str(value).strip()
    return text if text else "(none)"


def build_paste_prompt(
    handoff_file: Path,
    cwd: Path,
    first_move: str,
) -> str:
    move = first_move.strip() or "Continue from Remaining work in the handoff file."
    return (
        f"Read first: {handoff_file}\n"
        f"Then: {move}\n"
        f"Continue the work in {cwd}. Do not re-litigate decisions already listed."
    )


def fill_template(template: str, values: dict[str, str]) -> str:
    # One pass, so that a placeholder inside the payload stays as text.
    keys = "|".join(PLACEHOLDER_KEYS)
    return re.sub(r"\{\{(" + keys + r")\}\}", lambda m: values.get(m[1], ""), template)


def write_handoff(
    *,
    target: str,
    payload: dict,
    cwd: Path,
    title: str | None,
    source_harness: str,
    template_path: Path,
) -> tuple[Path, str, str]:
    """Return the file, its SHA-256 and the paste-ready prompt."""
    canonical, cli = resolve_target(target)
    snap = git_snapshot(cwd)
    now = datetime.now(timezone.utc).astimezone()
    stamp = now.strftime("%Y%m%d-%H%M%S")
    out_path = handoff_dir(cwd, snap["repo"]) / f"{stamp}-{canonical}-{secrets.token_hex(4)}.md"

    summary = as_block(payload.get("summary"))
    decisions = as_block(payload.get("decisions"))
    files = as_block(payload.get("files"))
    remaining = as_block(payload.get("remaining"))
    first_move = as_block(payload.get("first_move"))
    if first_move == "(none)":
        first_move = "Continue from Remaining work in the handoff file."

    doc_title = (title or payload.get("title") or f"Handoff to {canonical}").strip()
    paste = build_paste_prompt(out_path, cwd, first_move)

    values = {
        "TARGET": canonical,
        "CLI": cli,
        "TITLE": doc_title,
        "TIMESTAMP": now.isoformat(timespec="seconds"),
        "REPO": snap["repo"],
        "CWD": str(cwd),
        "BRANCH": snap["branch"],
        "SOURCE_HARNESS": source_harness or payload.get("source_harness") or "unknown",
        "GIT_STATUS": snap["status"],
        "GIT_LOG": snap["log"],
        "SUMMARY": summary,
        "DECISIONS": decisions,
        "FILES": files,
        "REMAINING": remaining,
        "FIRST_MOVE": first_move,
        "PASTE_PROMPT": paste,
    }

    template = template_path.read_text(encoding="utf-8")
    body = fill_template(template, values)
    return out_path, write_new(out_path, body), paste


def default_template() -> Path:
    return Path(__file__).resolve().parent.parent / "templates" / "handoff.md"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--git-snapshot",
        action="store_true",
        help="Print git snapshot JSON for the agent; do not write a file",
    )
    parser.add_argument("--cwd", default=None, help="Working directory (default: pwd)")
    parser.add_argument("--target", default=None, help="cursor|claude|codex|agy|google")
    parser.add_argument("--title", default=None, help="Optional handoff title")
    parser.add_argument(
        "--source-harness",
        default=os.environ.get("HANDOFF_SOURCE_HARNESS", "unknown"),
        help="Name of the sending harness (cursor/claude/codex/agy)",
    )
    parser.add_argument(
        "--new-payload",
        action="store_true",
        help="Print a new private path for the JSON payload; --payload removes the file after it reads it",
    )
    parser.add_argument("--payload", default=None, help="Path to JSON payload, or - for stdin")
    parser.add_argument(
        "--template",
        default=None,
        help="Template path (default: ../templates/handoff.md)",
    )
    args = parser.parse_args(argv)

    cwd = detect_cwd(args.cwd)

    if args.git_snapshot:
        print(json.dumps(git_snapshot(cwd), indent=2))
        return 0

    if args.new_payload:
        print(f"PAYLOAD_FILE={payload_dir() / (secrets.token_hex(8) + '.json')}")
        return 0

    if not args.target:
        raise SystemExit("--target is required unless --git-snapshot / --new-payload")

    payload = load_payload(args.payload)
    template_path = Path(args.template).expanduser() if args.template else default_template()
    if not template_path.is_file():
        raise SystemExit(f"Template not found: {template_path}")

    path, digest, paste = write_handoff(
        target=args.target,
        payload=payload,
        cwd=cwd,
        title=args.title,
        source_harness=args.source_harness,
        template_path=template_path,
    )
    print(f"HANDOFF_FILE={path}")
    print(f"HANDOFF_SHA256={digest}")
    print("PASTE_PROMPT_BEGIN")
    print(paste)
    print("PASTE_PROMPT_END")
    return 0


if __name__ == "__main__":
    sys.exit(main())
