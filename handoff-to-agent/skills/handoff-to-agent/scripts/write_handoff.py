#!/usr/bin/env python3
"""Write a cross-harness handoff document, or print a git snapshot.

Stdlib only. Prints HANDOFF_FILE=<path> and HANDOFF_SHA256=<hash> on success when writing.
Handoffs are private (folders 0700, files 0600), and each run writes a new file.
Nothing is written if another user could change a parent folder, or if ~/.local or ~/.local/share is a symlink.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, NamedTuple

try:
    import grp
    import pwd
except ImportError:  # Windows
    grp = pwd = None

TARGETS = {
    "cursor": "agent",
    "claude": "claude",
    "codex": "codex",
    "agy": "agy",
    "google": "agy",
}

# Largest payload file and handoff. A handoff is text for one agent to read, so a larger file is a mistake or not ours.
MAX_BYTES = 10 * 1024 * 1024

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


def check_owner(path: Path, info: os.stat_result, *trusted: int) -> None:
    if info.st_uid not in trusted:
        raise SystemExit(f"{path} belongs to another user. Nothing was written.")


def check_parent(path: Path, info: os.stat_result) -> None:
    """Stop if another user can replace what is in this folder. Never change its mode: it can be shared."""
    if info.st_mode & 0o022 or info.st_uid != hidden_root():
        check_owner(path, info, 0, os.geteuid())
    if info.st_mode & stat.S_ISVTX:
        return  # as in /tmp: other users can add names, but cannot replace ours
    if info.st_mode & stat.S_IWOTH or (info.st_mode & stat.S_IWGRP and not own_group(path, info)):
        raise SystemExit(
            f"Other users could write to {path}, so handoffs there are not private. Nothing was written. "
            "If only you use this folder, run chmod go-w on it, then try again."
        )


def hidden_root() -> int | None:
    """The uid that folders of root show in a sandbox that does not map root, or None if root is mapped.
    Other users that are not mapped show the same uid, so the caller must also check the mode."""
    try:
        if any(line.split()[0] == "0" for line in Path("/proc/self/uid_map").read_text().splitlines()):
            return None
        return int(Path("/proc/sys/kernel/overflowuid").read_text())
    except OSError:  # not Linux
        return None


def own_group(path: Path, info: os.stat_result) -> bool:
    """Many Linux systems give each user a group of the same name, and make folders that it can write.
    Return True only if the checks find no other user who can write through the group bits."""
    try:
        os.getxattr(path, "system.posix_acl_access")
        return False  # with an ACL, the group bits also stand for other users
    except AttributeError:  # not Linux
        return False
    except OSError as error:
        if error.errno != errno.ENODATA:  # ENODATA: there is no ACL
            return False
    try:
        user, group = pwd.getpwuid(info.st_uid).pw_name, grp.getgrgid(info.st_gid)
    except KeyError:
        return False
    members = {*group.gr_mem, *(entry.pw_name for entry in pwd.getpwall() if entry.pw_gid == info.st_gid)}
    return group.gr_name == user and members <= {user}


def trusted_home() -> Path:
    """Return the home folder with no symlinks in its path. Check each folder from the top, so that
    a folder is safe from other users before the names in it are used."""
    home = Path.home().absolute()
    if pwd is None:
        return home.resolve()
    here = Path("/")
    check_parent(here, here.lstat())
    names, links = list(home.parts[1:]), 0
    while names:
        name = names.pop(0)
        if name == "..":
            here = here.parent
            continue
        path = here / name
        try:
            info = path.lstat()
        except OSError as error:
            raise SystemExit(f"The home folder cannot be used: {error}")
        if stat.S_ISLNK(info.st_mode):
            # A link above the home folder is normal, for example /var on macOS. Its owner chooses the target.
            check_owner(path, info, 0, os.geteuid())
            links += 1
            if links > 40:
                raise SystemExit(f"The home folder has too many symlinks in its path: {home}")
            target = Path(os.readlink(path))
            here = Path("/") if target.is_absolute() else here
            names = [part for part in target.parts if part != "/"] + names
            continue
        check_parent(path, info)
        here = path
    return here


def name_in(folder: int | None, path: Path) -> Path | str:
    """The name to use with dir_fd=folder. Windows has no folder descriptors, so there it is the full path."""
    return path if folder is None else path.name


def open_folder(parent: int | None, path: Path, private: bool) -> int | None:
    """Make a folder, or use the one that exists, and hold it open. Never follow a symlink.
    A private folder is closed to other users. Another folder is only checked."""
    name = name_in(parent, path)
    try:
        os.mkdir(name, 0o700, dir_fd=parent)
    except FileExistsError:
        pass
    if stat.S_ISLNK(os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode):
        raise SystemExit(f"{path} is a symlink. Handoffs are private, so it is not followed. Move it away, then try again.")
    if pwd is None:
        return None
    folder = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    info = os.fstat(folder)
    if not private:
        check_parent(path, info)
        return folder
    check_owner(path, info, os.geteuid())
    if info.st_mode & 0o077:
        os.fchmod(folder, 0o700)
    return folder


def handoffs_folder(*names: str) -> tuple[Path, int | None]:
    """Return ~/.local/share/handoffs, or a folder in it, and its descriptor. Make files through the
    descriptor: it stays on the checked folder if a name in the path changes. It is open until the program ends."""
    path = trusted_home()
    folder = None if pwd is None else os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    for name in (".local", "share", "handoffs", *names):
        path = path / name
        folder = open_folder(folder, path, private=name not in (".local", "share"))
    return path, folder


def handoff_dir(cwd: Path, slug: str) -> tuple[Path, int | None]:
    # Two repositories can have the same folder name, so the name also has a hash of the full path.
    identity = hashlib.sha256(str(git_root(cwd) or cwd).encode()).hexdigest()[:8]
    return handoffs_folder(f"{slug}-{identity}")


def open_regular(path: Path) -> BinaryIO:
    """Open a file by name, but never wait for a pipe or follow a link: the name can be another thing by now."""
    flags = os.O_RDONLY | sum(getattr(os, flag, 0) for flag in ("O_NONBLOCK", "O_NOFOLLOW", "O_BINARY"))
    file = os.fdopen(os.open(path, flags), "rb")
    if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
        file.close()
        raise OSError(f"{path} is not a normal file")
    return file


def read_regular(path: Path) -> tuple[bytes, os.stat_result]:
    """Read a whole file with a limit, because a very large one could use all the memory. Return its data and its state.
    A file that changes during the read is refused: the data could be old, or a mix of two versions."""
    with open_regular(path) as file:
        before = os.fstat(file.fileno())
        # The size stops a very large file before it is read. The limit on the read stops a file that grows.
        data = b"" if before.st_size > MAX_BYTES else file.read(MAX_BYTES + 1)
        info = os.fstat(file.fileno())
    if max(info.st_size, len(data)) > MAX_BYTES:
        raise OSError(f"{path} is larger than {MAX_BYTES} bytes")
    if any(getattr(before, name) != getattr(info, name) for name in ("st_size", "st_mtime_ns", "st_ctime_ns")):
        raise OSError(f"{path} changed during the read. Try again")
    return data, info


def check_published(path: Path, made: os.stat_result, data: bytes) -> None:
    """Stop unless the path that we are about to print is the file that we made, with the same text.
    The file goes through a folder descriptor, so it is somewhere else if the folder was moved."""
    try:
        with open_regular(path) as file:
            same = os.path.samestat(os.fstat(file.fileno()), made) and file.read(len(data) + 1) == data
    except OSError:
        same = False
    if not same or os.path.realpath(path) != str(path):
        raise SystemExit(f"{path} is not the file that was written. It or its folder was moved or changed during the run.")


def where_is(folder: int | None, path: Path) -> Path:
    """The path of a file in the open folder now. Only Linux can say this after the folder was moved."""
    try:
        return Path(os.readlink(f"/proc/self/fd/{folder}")) / path.name
    except OSError:
        return path


def write_new(path: Path, folder: int | None, body: str = "") -> str:
    """Write a new file in the open folder, readable by this user only. Return its SHA-256.
    After a failure the file stays: no check can prove that another program did not change it."""
    data = body.encode("utf-8")
    if len(data) > MAX_BYTES:
        raise SystemExit(f"The handoff is larger than {MAX_BYTES} bytes, so it was not written. Make the payload shorter.")
    fd = os.open(name_in(folder, path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=folder)
    made = os.fstat(fd)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())  # the draft is removed after this, so the file must be on the disk
        check_published(path, made, data)
    except BaseException:
        print(
            f"Do not use {where_is(folder, path)}: it can be incomplete or changed. It was not deleted, "
            "because another program could have written to it. Look at it, then delete it if you do not need it.",
            file=sys.stderr,
        )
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


def new_payload() -> Path:
    parent, folder = handoffs_folder(".payloads")
    path = parent / f"{secrets.token_hex(8)}.json"
    write_new(path, folder)
    return path


class Draft(NamedTuple):
    """A payload file from --new-payload, as it was read."""

    path: Path
    info: os.stat_result
    data: bytes


def load_payload(source: str | None) -> tuple[dict, Draft | None]:
    """Return the payload, and the draft to remove later (None if --new-payload did not make it)."""
    if not source:
        raise SystemExit("Provide --payload PATH (get a private file with --new-payload), or --payload - for stdin")
    draft = None
    if source == "-":
        data = sys.stdin.buffer.read()
    else:
        path = Path(source).expanduser()
        try:
            data, info = read_regular(path)
        except OSError as error:
            raise SystemExit(f"The payload cannot be read: {error}")
        if path.parent.resolve() == handoffs_folder()[0] / ".payloads":
            draft = Draft(path, info, data)
    try:
        payload = json.loads(data.decode("utf-8"))
    except ValueError as error:  # not UTF-8, or not JSON
        raise SystemExit(f"The payload is not correct JSON: {error}")
    if not isinstance(payload, dict):
        raise SystemExit("The payload must be a JSON object")
    return payload, draft


def is_draft(path: Path, draft: Draft) -> bool:
    """The text too: a file can change and still have the same size and time."""
    try:
        data, info = read_regular(path)
    except OSError:
        return False
    return os.path.samestat(info, draft.info) and data == draft.data


def remove_draft(read: Draft) -> None:
    """Remove the draft that was read. A file that changed or took its place since then stays."""
    draft = read.path
    # Move it to a name that no other program knows before the check, so that the file that we check is the
    # file that we delete.
    taken = draft.with_name(f".{draft.stem}-{secrets.token_hex(8)}.old")
    try:
        draft.rename(taken)
    except OSError as error:
        print(f"The payload draft {draft} was not removed: {error}.", file=sys.stderr)
        return
    try:
        if not is_draft(taken, read):
            os.link(taken, draft, follow_symlinks=False)  # put it back, but never over a newer file
            print(f"The payload draft {draft} was not removed: it changed after it was read.", file=sys.stderr)
        taken.unlink()
    except (OSError, NotImplementedError) as error:  # NotImplementedError: no such link on this system
        print(f"A payload draft was not removed. It is in {taken}: {error}.", file=sys.stderr)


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
    parent, folder = handoff_dir(cwd, snap["repo"])
    out_path = parent / f"{stamp}-{canonical}-{secrets.token_hex(4)}.md"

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
    return out_path, write_new(out_path, folder, body), paste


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
        help="Make an empty private file for the JSON payload and print its path; it is removed when the handoff is saved",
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
        print(f"PAYLOAD_FILE={new_payload()}")
        return 0

    if not args.target:
        raise SystemExit("--target is required unless --git-snapshot / --new-payload")

    try:
        payload, draft = load_payload(args.payload)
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
    except BaseException:
        if args.payload and args.payload != "-":
            if Path(args.payload).expanduser().is_file():
                print(f"No handoff was saved. Your payload is still in {args.payload}. Fix the problem and run this again.", file=sys.stderr)
            else:
                print(f"No handoff was saved, and there is no payload file at {args.payload}. This script did not remove it.", file=sys.stderr)
        raise
    if draft:
        remove_draft(draft)
    print(f"HANDOFF_FILE={path}")
    print(f"HANDOFF_SHA256={digest}")
    print("PASTE_PROMPT_BEGIN")
    print(paste)
    print("PASTE_PROMPT_END")
    return 0


if __name__ == "__main__":
    sys.exit(main())
