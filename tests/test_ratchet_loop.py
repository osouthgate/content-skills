"""ratchet-loop must undo its own commit only. Each test runs the real script on a scratch repository."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "ratchet-loop/skills/ratchet-loop/scripts/ratchet.py"
CANARY = "bytes that are not from the loop\n"


class RatchetTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve() / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.test")
        self.git("config", "user.name", "Test")
        (self.repo / "target.txt").write_text("1\n")
        (self.repo / "notes.txt").write_text("notes\n")
        (self.repo / ".gitignore").write_text("*.ignored\ncache/\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.run_folder = Path(self.ratchet("start", "t", "--target", "target.txt"))
        self.work = self.run_folder / "work"
        self.target = self.work / "target.txt"

    def git(self, *arguments, folder=None):
        return subprocess.run(["git", *arguments], cwd=folder or self.repo, check=True,
                              capture_output=True, text=True).stdout.strip()

    def ratchet(self, *arguments, stops=False):
        result = subprocess.run([sys.executable, str(SCRIPT), *map(str, arguments)],
                                cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2 if stops else 0, result.stdout + result.stderr)
        return result.stderr if stops else result.stdout.strip()

    def baseline(self, *allow):
        self.ratchet("baseline", self.run_folder, "1", "1", "--allow", *allow)

    def commit(self, text):
        self.target.write_text(text)
        self.ratchet("commit", self.run_folder, f"try {text.strip()}")

    def statuses(self):
        lines = (self.run_folder / "results.tsv").read_text().splitlines()[1:]
        return [line.split("\t")[3] for line in lines]

    def test_keep_stays_and_discard_goes_back_to_the_best(self):
        self.baseline()
        self.commit("2\n")
        self.ratchet("keep", self.run_folder, "2", "1")
        self.commit("3\n")
        self.commit("4\n")
        self.ratchet("discard", self.run_folder, "0", "1")
        self.assertEqual(self.target.read_text(), "2\n")
        self.assertEqual(self.statuses(), ["baseline", "keep", "discard"])
        self.assertIn("clean", self.ratchet("check", self.run_folder))
        self.assertEqual((self.repo / "target.txt").read_text(), "1\n")
        self.assertEqual(self.git("branch", "--show-current"), "main")

    def test_other_changes_in_the_worktree_stop_the_loop_and_survive(self):
        self.baseline()
        for name in ("notes.txt", "new.txt", "secret.ignored", "target.txt"):
            for step in ("keep", "discard"):
                with self.subTest(name=name, step=step):
                    self.commit("2\n")
                    path = self.work / name
                    before = path.read_text() if path.exists() else None
                    path.write_text(CANARY)  # arrives during the eval
                    self.assertIn(name, self.ratchet(step, self.run_folder, "0", "1", stops=True))
                    self.assertEqual(path.read_text(), CANARY)
                    path.unlink() if before is None else path.write_text(before)
                    self.ratchet("discard", self.run_folder, "0", "1")
                    self.assertEqual(self.target.read_text(), "1\n")

    def test_other_changes_are_not_committed(self):
        self.baseline()
        self.target.write_text("2\n")
        (self.work / "new.txt").write_text(CANARY)
        self.git("add", "new.txt", folder=self.work)
        self.assertIn("new.txt", self.ratchet("commit", self.run_folder, "x", stops=True))
        self.assertEqual(self.git("log", "--format=%s", folder=self.work), "base")
        self.assertEqual((self.work / "new.txt").read_text(), CANARY)

    def test_a_commit_of_another_file_stops_the_loop(self):
        self.baseline()
        self.commit("2\n")
        (self.work / "notes.txt").write_text(CANARY)
        self.git("commit", "-qam", "not from the loop", folder=self.work)
        self.ratchet("discard", self.run_folder, "0", "1", stops=True)
        self.assertEqual((self.work / "notes.txt").read_text(), CANARY)

    def test_changes_in_the_first_checkout_survive(self):
        self.baseline()
        self.commit("2\n")
        names = ("notes.txt", "new.txt", "secret.ignored", "target.txt")
        for name in names:
            (self.repo / name).write_text(CANARY)
        self.ratchet("discard", self.run_folder, "0", "1")
        self.assertEqual([(self.repo / name).read_text() for name in names], [CANARY] * 4)

    def test_files_that_the_eval_writes_are_allowed_and_not_deleted(self):
        (self.work / "cache").mkdir()
        (self.work / "cache/a").write_text("a")
        (self.work / "report.txt").write_text("a")
        self.ratchet("baseline", self.run_folder, "1", "1", stops=True)
        self.baseline("cache", "report.txt")
        self.commit("2\n")
        self.ratchet("discard", self.run_folder, "0", "1")
        self.assertTrue((self.work / "cache/a").exists())
        self.assertTrue((self.work / "report.txt").exists())
        self.ratchet("baseline", self.run_folder, "1", "1", "--allow", "*", stops=True)

    def test_git_settings_of_the_caller_do_not_redirect_the_loop(self):
        self.baseline()
        self.target.write_text("2\n")
        first = {"GIT_DIR": str(self.repo / ".git"), "GIT_WORK_TREE": str(self.repo),
                 "GIT_INDEX_FILE": str(self.repo / ".git/index")}
        index = (self.repo / ".git/index").read_bytes()
        with mock.patch.dict(os.environ, first):
            self.ratchet("commit", self.run_folder, "x")
            self.ratchet("discard", self.run_folder, "0", "1")
        self.assertEqual(self.target.read_text(), "1\n")
        self.assertEqual((self.repo / ".git/index").read_bytes(), index)

    def test_a_run_can_continue_after_a_crash(self):
        self.baseline()
        self.target.write_text("2\n")  # stopped before the commit
        self.assertIn("target.txt", self.ratchet("check", self.run_folder, stops=True))
        self.ratchet("commit", self.run_folder, "x")  # stopped before the result
        self.assertIn("no result yet", self.ratchet("check", self.run_folder))
        candidate = self.git("rev-parse", "HEAD", folder=self.work)
        self.ratchet("discard", self.run_folder, "NA", "1", "--crash")
        self.git("reset", "-q", "--keep", candidate, folder=self.work)  # stopped before the undo
        self.assertIn("did not finish", self.ratchet("check", self.run_folder))
        self.ratchet("keep", self.run_folder, "9", "1", stops=True)
        self.ratchet("discard", self.run_folder, "NA", "1")
        self.assertEqual(self.target.read_text(), "1\n")
        self.assertEqual(self.statuses(), ["baseline", "crash"])

    def test_start_refuses_a_target_that_it_cannot_own(self):
        (self.repo / "link").symlink_to("notes.txt")
        self.git("add", "link")
        self.git("commit", "-qm", "link")
        (self.repo / "notes.txt").write_text("not committed\n")
        for target in ("link", "missing.txt", "notes.txt", "../repo/target.txt", "."):
            with self.subTest(target=target):
                self.ratchet("start", "u", "--target", target, stops=True)
        self.ratchet("start", "u", "--target", "target.txt", "--run", self.repo / "in", stops=True)


if __name__ == "__main__":
    unittest.main()
