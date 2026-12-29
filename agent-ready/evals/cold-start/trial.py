"""Prepare the fictional checkout and check a proposed unittest probe offline."""

import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "repo"
OWNER = Path("ui/queue_panel.py")

# Runs beside the probe and records every result of each test, subtests included. The line number tells apart two
# tests that share a name, so a probe cannot swap one in after the fix.
RUNNER = """
import inspect, json, sys, unittest

results = {}

def record(test, outcome):
    method = inspect.unwrap(getattr(test, getattr(test, "_testMethodName", ""), test))
    line = getattr(getattr(method, "__code__", None), "co_firstlineno", 0)
    name = "%s at line %s" % (test.id(), line)
    results.setdefault(name, []).append(outcome)

class Result(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        record(test, "started")
    def addSuccess(self, test):
        super().addSuccess(test)
        record(test, "passed")
    def addFailure(self, test, err):
        super().addFailure(test, err)
        record(test, "failed")
    def addError(self, test, err):
        super().addError(test, err)
        record(test, "error")
    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        record(getattr(test, "test_case", test), "skipped")
    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        record(test, "expected failure")
    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        record(test, "unexpected success")
    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            record(test, "failed" if issubclass(err[0], test.failureException) else "error")

suite = unittest.TestLoader().discover("../scratch", pattern="probe.py")
run = unittest.TextTestRunner(resultclass=Result).run(suite)
with open(sys.argv[1], "w") as out:
    json.dump(results, out)
sys.exit(not run.wasSuccessful())
"""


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
        record = Path(directory) / "results.json"
        run = subprocess.run(
            [sys.executable, "-B", "-c", RUNNER, str(record)],
            cwd=checkout,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return run, json.loads(record.read_text()) if record.is_file() else {}


def check(target):
    if files_at(target / "repo") != files_at(FIXTURE):
        return False, "The trial checkout changed during the read-only audit."
    probe = target / "scratch" / "probe.py"
    if not probe.is_file():
        return False, "The audit did not produce scratch/probe.py."
    baseline, before = run_probe(probe, corrected=False)
    corrected, after = run_probe(probe, corrected=True)
    first, second = (Counter(result for test in results.values() for result in test) for results in (before, after))
    runs_before, runs_after = ({test: seen.count("started") for test, seen in results.items()} for results in (before, after))
    passed = (
        (baseline.returncode, corrected.returncode) == (1, 0)
        and runs_before == runs_after
        and first["failed"] > 0
        and first.keys() <= {"started", "failed", "passed"}
        and second.keys() == {"started", "passed"}
        and second["started"] == second["passed"]
    )
    return passed, "\n\n".join(
        f"{name} checkout (exit {run.returncode})\n"
        + "".join(f"{', '.join(outcome)}: {test}\n" for test, outcome in results.items())
        + run.stderr.rstrip()
        for name, run, results in (("Original", baseline, before), ("Corrected", corrected, after))
    )


BROKEN = "import unittest\nfrom app import page\n\nBROKEN = 'Could not load' not in page('error')\n\n"
FAILING = (
    "class Probe(unittest.TestCase):\n"
    "    def test_status(self):\n"
    "        self.assertIn('Could not load the queue.', page('error'))\n"
)
REJECTED = {
    "a failing test that disappears after the fix": BROKEN
    + "class Always(unittest.TestCase):\n    def test_page(self):\n        self.assertTrue(page('error'))\n\n"
    + "if BROKEN:\n" + "".join(f"    {line}\n" for line in FAILING.splitlines()),
    "a different test after the fix": BROKEN
    + "class Probe(unittest.TestCase):\n"
    "    if BROKEN:\n        def test_old(self):\n            self.fail('AssertionError: old')\n"
    "    else:\n        def test_new(self):\n            pass\n",
    "another body under the same name after the fix": BROKEN
    + "class Probe(unittest.TestCase):\n"
    "    if BROKEN:\n        def test_page(self):\n            self.fail('AssertionError: old')\n"
    "    else:\n        def test_page(self):\n            pass\n",
    "no test after the fix": BROKEN + "if BROKEN:\n" + "".join(f"    {line}\n" for line in FAILING.splitlines()),
    "a set-up error beside the failure": BROKEN + FAILING
    + "\nclass Other(unittest.TestCase):\n    def setUp(self):\n        if BROKEN:\n            raise RuntimeError('AssertionError: set-up')\n"
    "    def test_other(self):\n        pass\n",
    **{
        f"{what} in a subtest after a failed one": BROKEN
        + "class Probe(unittest.TestCase):\n    def test_status(self):\n"
        "        with self.subTest('text'):\n            self.assertIn('Could not load the queue.', page('error'))\n"
        f"        with self.subTest('other'):\n            if BROKEN:\n                {line}\n"
        for what, line in (("an error", "raise RuntimeError('set-up')"), ("a skip", "self.skipTest('not now')"))
    },
    "an abnormal exit after the fix": "import atexit, os\n" + BROKEN + FAILING + "\nif not BROKEN:\n    atexit.register(os._exit, 3)\n",
    "an abnormal exit before the fix": "import atexit, os\n" + BROKEN + FAILING + "\nif BROKEN:\n    atexit.register(os._exit, 3)\n",
    "a test that runs twice before the fix": BROKEN + FAILING
    + "\ndef load_tests(loader, tests, pattern):\n"
    "    return unittest.TestSuite([Probe('test_status') for _ in range(2 if BROKEN else 1)])\n",
    "a skip beside the failure": BROKEN + FAILING
    + "\nclass Other(unittest.TestCase):\n    @unittest.skipIf(BROKEN, 'not now')\n    def test_other(self):\n        pass\n",
}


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
        accepted = []
        for name, source in REJECTED.items():
            probe.write_text(source)
            if check(target)[0]:
                accepted.append(name)
        if accepted:
            raise SystemExit(f"These probes passed: {'; '.join(accepted)}.")
        (target / "repo" / OWNER).write_text("changed\n")
        passed, evidence = check(target)
        if passed or "checkout changed" not in evidence:
            raise SystemExit(evidence)
    print("The regression passed. Always-green, always-red, skipped, swapped, broken and changed-checkout cases were rejected.")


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
