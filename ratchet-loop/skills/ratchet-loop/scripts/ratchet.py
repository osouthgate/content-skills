#!/usr/bin/env python3
"""Git steps for ratchet-loop: keep or undo one commit in a worktree of its own.

It never runs `git clean` or `git reset --hard`. If it sees a change that the loop did not
make, it stops, changes nothing and prints the paths.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import subprocess
import sys
from pathlib import Path

# A git hook sets these. They would make git use another checkout.
GIT_LOCATION = {
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE",
}
KEPT = {"baseline", "keep", "keep-simpler"}


class Halt(Exception):
    pass


def git(folder: Path, *arguments: str) -> str:
    environment = {key: value for key, value in os.environ.items() if key not in GIT_LOCATION}
    result = subprocess.run(
        ["git", *arguments], cwd=folder, capture_output=True, text=True,
        env={**environment, "GIT_LITERAL_PATHSPECS": "1"},
    )
    if result.returncode:
        raise Halt(f"git {arguments[0]} failed: {result.stderr.strip()}")
    return result.stdout


class Run:
    """A run folder: `work` is the worktree. The settings and the log are next to it."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder.resolve()
        self.work = self.folder / "work"
        self.settings_path = self.folder / "settings.json"
        self.log_path = self.folder / "results.tsv"
        if not self.settings_path.is_file():
            raise Halt(f"{folder} is not a run folder")
        self.settings = json.loads(self.settings_path.read_text())
        branch = git(self.work, "rev-parse", "--abbrev-ref", "HEAD").strip()
        if branch != self.settings["branch"]:
            raise Halt(f"the worktree is on {branch}, not on {self.settings['branch']}")

    def rows(self) -> list[list[str]]:
        return [line.split("\t") for line in self.log_path.read_text().splitlines()[1:]]

    def best(self) -> str:
        kept = [row[0] for row in self.rows() if row[3] in KEPT]
        return kept[-1] if kept else self.settings["base"]

    def head(self) -> str:
        return git(self.work, "rev-parse", "HEAD").strip()

    def log(self, metric: str, seconds: str, status: str) -> None:
        subjects = git(self.work, "log", "--format=%s", f"{self.best()}..HEAD").splitlines()
        text = " / ".join(" ".join(subject.split()) for subject in subjects) or status
        with self.log_path.open("a") as log:
            log.write("\t".join([self.head(), metric, seconds, status, text]) + "\n")

    def changes(self) -> list[tuple[str, str]]:
        output = git(
            self.work, "status", "--porcelain=v1", "-z", "--no-renames",
            "--untracked-files=all", "--ignored=matching",
        )
        return [(entry[:2], entry[3:]) for entry in output.split("\0") if entry]

    def check(self, target_may_differ: bool = False) -> None:
        """Stop if the worktree holds a change that the loop did not make."""
        targets = self.settings["targets"]
        foreign = []
        for code, path in self.changes():
            if code in {"??", "!!"}:
                if not any(allows(rule, path) for rule in self.settings["allow"]):
                    foreign.append(path)
            elif path not in targets or not target_may_differ:
                foreign.append(path)
        try:
            git(self.work, "merge-base", "--is-ancestor", self.best(), "HEAD")
        except Halt:
            raise Halt("the best commit is no longer in the branch") from None
        committed = git(
            self.work, "diff", "--name-only", "--no-renames", "-z", self.best(), "HEAD"
        ).split("\0")
        foreign += [path for path in committed if path and path not in targets]
        if foreign:
            raise Halt(
                "these changes are not from the loop, and nothing was changed:\n  "
                + "\n  ".join(sorted(set(foreign)))
            )

    def undone(self) -> bool:
        return any(row[0] == self.head() and row[3] not in KEPT for row in self.rows())


def allows(rule: str, path: str) -> bool:
    return path == rule or path.startswith(rule.rstrip("/") + "/") or fnmatch.fnmatchcase(path, rule)


def start(args: argparse.Namespace) -> None:
    repo = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    for target in args.target:
        entry = git(repo, "ls-tree", "-z", "HEAD", "--", target).rstrip("\0")
        if not entry.startswith("100") or entry.split("\t", 1)[1] != target:
            raise Halt(f"{target} is not a committed file (give its path from {repo})")
        if git(repo, "status", "--porcelain", "--", target):
            raise Halt(f"{target} has changes that are not committed")
    folder = (args.run or repo.parent / f"{repo.name}-ratchet-{args.tag}").resolve()
    if folder == repo or repo in folder.parents:
        raise Halt("the run folder must be outside the repository")
    folder.mkdir(parents=True)
    branch = f"ratchet/{args.tag}"
    git(repo, "worktree", "add", "-b", branch, str(folder / "work"), "HEAD")
    base = git(repo, "rev-parse", branch).strip()
    (folder / "results.tsv").write_text("commit\tmetric\tseconds\tstatus\tdescription\n")
    settings = {"branch": branch, "base": base, "targets": args.target, "allow": []}
    (folder / "settings.json").write_text(json.dumps(settings, indent=2) + "\n")
    print(folder)


def baseline(run: Run, args: argparse.Namespace) -> None:
    if run.rows():
        raise Halt("the baseline is already in the log; the allowed paths cannot change now")
    run.settings["allow"] = args.allow
    run.check()
    if run.head() != run.settings["base"]:
        raise Halt("the target changed before the baseline")
    run.settings_path.write_text(json.dumps(run.settings, indent=2) + "\n")
    run.log(args.metric, args.seconds, "baseline")


def commit(run: Run, args: argparse.Namespace) -> None:
    if not run.rows():
        raise Halt("record the baseline first")
    if run.undone():
        raise Halt("the last discard did not finish; run discard again")
    run.check(target_may_differ=True)
    targets = run.settings["targets"]
    git(run.work, "commit", "-m", f"exp: {args.hypothesis}", "--", *targets)
    print(run.head())


def keep(run: Run, args: argparse.Namespace) -> None:
    run.check()
    if run.undone() or run.head() == run.best():
        raise Halt("there is no new commit to keep")
    run.log(args.metric, args.seconds, "keep-simpler" if args.simpler else "keep")


def discard(run: Run, args: argparse.Namespace) -> None:
    run.check()
    if run.head() == run.best():
        raise Halt("there is no new commit to discard")
    if not run.undone():
        run.log(args.metric, args.seconds, "crash" if args.crash else "discard")
    # --keep stops, and does not overwrite, if a file changed after the check.
    git(run.work, "reset", "--keep", run.best())


def check(run: Run, args: argparse.Namespace) -> None:
    run.check()
    if run.undone():
        print("a discard did not finish; run discard again")
    elif run.head() != run.best():
        print(f"commit {run.head()} has no result yet; run the eval, then keep or discard")
    else:
        print(f"clean at the best commit {run.best()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("start", help="make the run folder and its worktree")
    command.add_argument("tag")
    command.add_argument("--target", nargs="+", required=True)
    command.add_argument("--run", type=Path, help="run folder (default: next to the repository)")
    for name, action in (("baseline", baseline), ("commit", commit), ("keep", keep),
                         ("discard", discard), ("check", check)):
        command = commands.add_parser(name)
        command.add_argument("run", type=Path, help="the folder that start printed")
        command.set_defaults(action=action)
        if name == "commit":
            command.add_argument("hypothesis")
        elif name != "check":
            command.add_argument("metric")
            command.add_argument("seconds")
        if name == "baseline":
            command.add_argument("--allow", nargs="*", default=[],
                                 help="untracked paths or patterns that the eval writes")
        if name == "keep":
            command.add_argument("--simpler", action="store_true")
        if name == "discard":
            command.add_argument("--crash", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "start":
            start(args)
        else:
            args.action(Run(args.run), args)
    except (Halt, OSError) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
