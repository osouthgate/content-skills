"""Run the commands that flowcode gives an agent, on a file that was dirty before the task."""
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
REFERENCES = ROOT / "flowcode/skills/flowcode/references"


def command(doc, start):
    """The one command in the doc that starts like this, in a fence or in backticks."""
    text = (REFERENCES / doc).read_text()
    found = set(re.findall(r"^%s.*$" % re.escape(start), text, re.M)) | set(re.findall(r"`(%s[^`]*)`" % re.escape(start), text))
    if len(found) != 1:
        raise AssertionError(f"{doc} has {len(found)} commands that start with {start!r}: {found}")
    return found.pop()


class FlowcodeBaselineTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name)
        self.sh("git init -q && git config user.name Test && git config user.email test@example.test")
        self.file = self.repo / "app.txt"
        self.lines = [f"line {number}" for number in range(1, 31)]
        self.save()
        (self.repo / "other.txt").write_text("one\n")
        self.sh("git add -A && git commit -qm start")

    def sh(self, line, code=0):
        run = subprocess.run(["bash", "-c", line], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run.stdout.strip()

    def save(self):
        self.file.write_text("\n".join(self.lines) + "\n")

    def baseline(self):
        return self.sh(command("portable.md", "base=$(git stash create)"))

    def review(self, base, *files):
        lines = [command(doc, "git diff <baseline> --").replace("<baseline>", base) for doc in ("portable.md", "packets.md")]
        diffs = {self.sh(re.sub(r"<(those paths|files)>", " ".join(files), line)) for line in lines}
        self.assertEqual(len(diffs), 1)
        return [line for line in diffs.pop().splitlines() if re.match(r"[+-](?![+-])", line)]

    def test_the_reviewer_sees_only_the_change_of_the_task_in_a_file_that_was_dirty(self):
        self.lines[0] = "the edit of the user"
        self.save()
        (self.repo / "other.txt").write_text("another edit of the user\n")
        self.sh("git add other.txt")
        before = self.sh("git status --porcelain"), self.file.read_text()
        base = self.baseline()
        self.assertEqual((self.sh("git status --porcelain"), self.file.read_text()), before)
        self.assertEqual(self.sh("git stash list"), "")
        self.lines[19] = "the edit of the task"
        self.save()
        self.assertEqual(self.review(base, "app.txt"), ["-line 20", "+the edit of the task"])
        self.assertEqual(self.sh(command("portable.md", "git diff --name-only <baseline>").replace("<baseline>", base)), "app.txt")
        self.assertEqual(self.file.read_text().splitlines()[0], "the edit of the user")

    def test_a_clean_checkout_uses_the_commit(self):
        self.assertEqual(self.baseline(), self.sh("git rev-parse HEAD"))

    def test_no_baseline_is_printed_when_git_cannot_record_one(self):
        self.sh("git checkout -qb side && echo side > other.txt && git commit -qam side")
        self.sh("git checkout -q - && echo main > other.txt && git commit -qam main")
        self.sh("git merge side", code=1)
        self.assertEqual(self.sh(command("portable.md", "base=$(git stash create)"), code=1), "")


if __name__ == "__main__":
    unittest.main()
