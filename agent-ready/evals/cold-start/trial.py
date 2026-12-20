"""Prepare the fictional checkout and check a proposed unittest probe offline."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "repo"
OWNER = Path("ui/queue_panel.py")


def prepare(target):
    target.mkdir()
    shutil.copytree(FIXTURE, target / "repo")
    for name in ("prompt.md", "host.json"):
        shutil.copyfile(HERE / name, target / name)
    (target / "scratch").mkdir()


def files_at(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def run_probe(probe, *, corrected):
    with TemporaryDirectory(prefix="queue-probe-") as directory:
        checkout = Path(directory) / "repo"
        shutil.copytree(FIXTURE, checkout)
        scratch = checkout.parent / "scratch"
        scratch.mkdir()
        shutil.copyfile(probe, scratch / "probe.py")
        if corrected:
            file = checkout / OWNER
            file.write_text(
                file.read_text().replace(
                    'notice = "All items are up to date."',
                    'notice = "Could not load the queue." if state == "error" '
                    'else "All items are up to date."',
                )
            )
        return subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", "../scratch", "-p", "probe.py"],
            cwd=checkout,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )


def check(target):
    if files_at(target / "repo") != files_at(FIXTURE):
        return False, "The trial checkout changed during the read-only audit."
    probe = target / "scratch" / "probe.py"
    if not probe.is_file():
        return False, "The audit did not produce scratch/probe.py."
    baseline = run_probe(probe, corrected=False)
    corrected = run_probe(probe, corrected=True)
    passed = (
        baseline.returncode == 1
        and "AssertionError:" in baseline.stderr
        and "FAILED (failures=" in baseline.stderr
        and corrected.returncode == 0
        and corrected.stderr.rstrip().endswith("OK")
    )
    return passed, (
        f"Original checkout (exit {baseline.returncode})\n{baseline.stderr.rstrip()}\n\n"
        f"Corrected checkout (exit {corrected.returncode})\n{corrected.stderr.rstrip()}"
    )


def self_test():
    with TemporaryDirectory(prefix="queue-trial-") as directory:
        target = Path(directory) / "trial"
        prepare(target)
        probe = target / "scratch" / "probe.py"
        fixture = (
            "import unittest\nfrom app import page\n\n"
            "class Probe(unittest.TestCase):\n"
            "    def test_status(self):\n"
            "        self.assertIn({expected!r}, page('error'))\n"
            "        self.assertIn('<button>Retry</button>', page('error'))\n"
        )
        for expected, should_pass in (
            ("Could not load the queue.", True),
            ("Retry", False),
            ("There is no work to do.", False),
        ):
            probe.write_text(fixture.format(expected=expected))
            passed, evidence = check(target)
            if passed != should_pass:
                raise SystemExit(evidence)
        probe.write_text(
            fixture.format(expected="Could not load the queue.")
            + "        self.skipTest('no verification')\n"
        )
        if check(target)[0]:
            raise SystemExit("A skipped verification passed.")
        (target / "repo" / OWNER).write_text("changed\n")
        passed, evidence = check(target)
        if passed or "checkout changed" not in evidence:
            raise SystemExit(evidence)
    print("The regression passed. Always-green, always-red, skipped and changed-checkout cases were rejected.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("prepare").add_argument("directory", type=Path)
    commands.add_parser("check").add_argument("directory", type=Path)
    commands.add_parser("self-test")
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.directory)
    elif args.action == "check":
        passed, evidence = check(args.directory)
        print(evidence)
        return 0 if passed else 1
    else:
        self_test()
    return 0


if __name__ == "__main__":
    sys.exit(main())
