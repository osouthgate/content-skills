import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "capability-map/skills/capability-map/scripts/capmap.py"
OK = [sys.executable, "-c", "print()"]
FIND = "Feature: Search\n\n  @id:find\n  Rule: A member finds a page by its title\n"


class CapabilityMapTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        (self.dir / "features").mkdir()
        self.write(FIND)

    def write(self, text, name="search.feature"):
        (self.dir / "features" / name).write_text(text, encoding="utf-8")

    def run_map(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.dir, capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def git(self, *args):
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=self.dir, env=env, check=True, capture_output=True)

    def test_proof_is_needed_and_changed_words_make_it_stale(self):
        self.assertIn("find: no proof", self.run_map("check")[1])
        self.assertEqual(self.run_map("prove", "find", "--", *OK)[0], 0)
        self.assertEqual(self.run_map("check")[0], 0)
        self.write(FIND.replace("its title", "any word"))
        code, out = self.run_map("check")
        self.assertEqual(code, 1)
        self.assertIn("stale: the words changed", out)

    def test_a_failed_command_records_nothing(self):
        self.assertEqual(self.run_map("prove", "find", "--", sys.executable, "-c", "raise SystemExit(1)")[0], 1)
        self.assertFalse((self.dir / "features/proof.json").exists())

    def test_check_runs_the_proof_again_unless_cached(self):
        flag = self.dir / "flag"
        flag.touch()
        self.run_map("prove", "find", "--", sys.executable, "-c", "import os,sys; sys.exit(not os.path.exists('flag'))")
        flag.unlink()
        self.assertEqual(self.run_map("check", "--cached")[0], 0)
        self.assertEqual(self.run_map("check")[0], 1)

    def test_sla_needs_source_number_and_fresh_proof(self):
        self.write("Feature: S\n  @id:speed @sla\n  Rule: Search is fast\n")
        (self.dir / "load.md").write_text("p95 1.2 s")
        self.run_map("prove", "speed", "--file", "load.md", "--date", "2020-01-01")
        out = self.run_map("check")[1]
        for expected in ("no @source", "no number", "days old, limit 30"):
            self.assertIn(expected, out)

    def test_changed_or_removed_agreed_rule_needs_the_owner(self):
        self.run_map("prove", "find", "--", *OK)
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.assertEqual(self.run_map("check", "--base", "HEAD")[0], 0)
        self.write(FIND.replace("its title", "any word"))
        self.run_map("prove", "find", "--", *OK)
        code, out = self.run_map("check", "--base", "HEAD")
        self.assertEqual(code, 1)
        self.assertIn("agreed rule changed", out)
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approved")[0], 0)
        self.write(FIND.replace("@id:find", "@id:other"))
        self.assertIn("find: agreed rule removed", self.run_map("check", "--base", "HEAD")[1])

    def test_scenarios_and_their_tags_are_part_of_the_words(self):
        self.write(FIND + "    Example: one\n      Then it is first\n")
        self.run_map("prove", "find", "--", *OK)
        self.write(FIND + "    @wip\n    Example: one\n      Then it is first\n")
        self.assertIn("words changed", self.run_map("check")[1])

    def test_drafts_need_no_proof_but_an_empty_map_does_not_pass(self):
        self.write(FIND.replace("@id:find", "@id:find @draft"))
        code, out = self.run_map("check")
        self.assertEqual(code, 1)
        self.assertIn("0 agreed, 0 problems", out)

    def test_list_gives_only_the_rules_asked_for(self):
        self.write("Feature: T\n  @id:assign\n  Rule: Only a member gets a task\n", "tasks.feature")
        for word in ("tasks", "assign"):
            out = self.run_map("list", word)[1]
            self.assertIn("assign", out)
            self.assertNotIn("find", out)
        self.assertIn("find", self.run_map("list")[1])

    def test_an_edited_report_makes_the_proof_stale(self):
        report = self.dir / "load.md"
        report.write_bytes(b"p95 1.2 s\n")
        self.run_map("prove", "find", "--file", "load.md")
        report.write_bytes(b"p95 1.2 s\r\n")
        self.assertEqual(self.run_map("check")[0], 0)
        report.write_bytes(b"FAILED\n")
        self.assertIn("proof file changed", self.run_map("check")[1])

    def test_json_keeps_command_output_out_of_stdout(self):
        self.run_map("prove", "find", "--", sys.executable, "-c", "print('noise')")
        done = subprocess.run([sys.executable, str(SCRIPT), "check", "--json"], cwd=self.dir, capture_output=True, text=True)
        self.assertEqual(json.loads(done.stdout), {"rules": 1, "agreed": 1, "problems": [], "notes": []})
        self.assertIn("noise", done.stderr)
        self.assertEqual(json.loads(self.run_map("list", "--json")[1])["rules"][0]["state"], "proven")

    def test_prove_drops_the_proof_of_a_removed_rule(self):
        self.run_map("prove", "find", "--", *OK)
        self.write(FIND.replace("@id:find", "@id:other"))
        self.run_map("prove", "other", "--", *OK)
        self.assertEqual(list(json.loads((self.dir / "features/proof.json").read_text())), ["other"])

    def test_bad_input_gives_one_line_not_a_traceback(self):
        self.run_map("prove", "find", "--", *OK)
        self.write(FIND.replace("@id:find", "@id:find @max-age:abc"))
        out = self.run_map("check")[1]
        self.assertIn("is not a number of days", out)
        self.assertNotIn("Traceback", out)
        for bad in ("{", "[]", '{"find": {}}', '{"find": {"date": "x", "words": "y", "run": []}}'):
            (self.dir / "features/proof.json").write_text(bad)
            out = self.run_map("check")[1]
            self.assertIn("is not valid", out)
            self.assertNotIn("Traceback", out)

    def test_bad_limits_future_dates_and_orphans_are_reported(self):
        (self.dir / "r.md").write_text("ok")
        self.run_map("prove", "find", "--file", "r.md", "--date", "2999-01-01")
        self.assertIn("dated in the future", self.run_map("check")[1])
        self.write(FIND.replace("@id:find", "@id:find @max-age:\u00b2"))
        out = self.run_map("check")[1]
        self.assertIn("is not a number of days", out)
        self.assertNotIn("Traceback", out)
        self.write(FIND.replace("@id:find", "@id:other"))
        self.assertIn("find: proof for a rule that is gone", self.run_map("check")[1])

    def test_the_same_report_keeps_its_date(self):
        (self.dir / "r.md").write_text("p95 1 s")
        self.run_map("prove", "find", "--file", "r.md", "--date", "2020-01-01")
        self.run_map("prove", "find", "--file", "r.md")
        self.assertEqual(json.loads((self.dir / "features/proof.json").read_text())["find"]["date"], "2020-01-01")

    def test_an_sla_report_needs_a_number(self):
        self.write("Feature: S\n  @id:speed @sla @source:x\n  Rule: Search takes under 2 s\n")
        (self.dir / "r.md").write_text("the load test failed badly")
        code, out = self.run_map("prove", "speed", "--file", "r.md")
        self.assertEqual(code, 1)
        self.assertIn("has no number", out)

    def test_other_gherkin_files_feature_tags_and_a_byte_order_mark(self):
        self.write("Feature: Old\n  Scenario: x\n    Then y\n", "old.feature")
        self.run_map("prove", "find", "--", *OK)
        self.assertEqual(self.run_map("check")[0], 0)
        self.write("\ufeff@draft\nFeature: D\n  @id:later\n  Rule: Later\n", "later.feature")
        self.assertIn("later\tdraft", self.run_map("list")[1])

    def test_a_replaced_proof_needs_the_owner(self):
        self.run_map("prove", "find", "--", *OK)
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.assertEqual(self.run_map("check", "--base", "HEAD")[0], 0)
        self.run_map("prove", "find", "--", sys.executable, "-c", "print('1 passed')")
        code, out = self.run_map("check", "--base", "HEAD")
        self.assertEqual(code, 1)
        self.assertIn("find: the proof was replaced", out)
        approval = re.search(r"proof:\S+@[0-9a-f]{10}", out).group()
        self.assertLessEqual(len(approval), 50)
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approved")[0], 0)
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approve", approval)[0], 0)
        # The approval is for that command only.
        self.run_map("prove", "find", "--", sys.executable, "-c", "print('2 passed')")
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approve", approval)[0], 1)

    def test_no_proof_command_runs_until_the_owner_approved(self):
        def writes(name):
            return [sys.executable, "-c", f"open({name!r}, 'a').write('x'); print('1 passed')"]
        self.write(FIND + "\n  @id:later @draft\n  Rule: Later\n")
        self.run_map("prove", "find", "--", *writes("old"))
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        store = self.dir / "features/proof.json"
        proofs = json.loads(store.read_text(encoding="utf-8"))
        # Written by hand, because `prove` runs the command. The draft shares it, and needs no approval of its own.
        proofs["find"]["run"] = writes("new")
        proofs["later"] = {**proofs["find"]}
        store.write_text(json.dumps(proofs), encoding="utf-8")
        ran = lambda: [name for name in ("old", "new", "other") if (self.dir / name).exists()]
        (self.dir / "old").unlink()
        code, out = self.run_map("check", "--base", "HEAD")
        self.assertEqual((code, ran()), (1, []))
        self.assertIn("no proof command ran", out)
        approval = re.search(r"proof:\S+@[0-9a-f]{10}", out).group()
        self.assertEqual(json.loads(self.run_map("check", "--base", "HEAD", "--json")[1])["problems"],
                         [line for line in out.splitlines() if line.startswith("find: the proof was replaced")])
        self.assertEqual(ran(), [])
        self.run_map("check", "--base", "HEAD", "--approve", approval)
        self.assertEqual(ran(), ["new"])
        # An old approval is not for another command.
        proofs["find"]["run"] = writes("other")
        store.write_text(json.dumps(proofs), encoding="utf-8")
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approve", approval)[0], 1)
        self.assertEqual(ran(), ["new"])

    def test_the_same_proof_run_again_needs_no_owner(self):
        self.run_map("prove", "find", "--", *OK)
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.run_map("prove", "find", "--", *OK)
        self.assertEqual(self.run_map("check", "--base", "HEAD")[0], 0)

    def test_echo_is_not_a_test(self):
        code, out = self.run_map("prove", "find", "--", "echo", "1 passed")
        self.assertNotEqual(code, 0)
        self.assertIn("tests nothing", out)
        self.assertFalse((self.dir / "features/proof.json").exists())

    def test_list_prints_ten_rules_and_counts_the_rest(self):
        self.write("Feature: Big\n" + "".join(f"  @id:big.{n}\n  Rule: Thing {n} works\n" for n in range(25)), "big.feature")
        out = self.run_map("list", "thing")[1]
        self.assertEqual(sum(line.startswith("big.") for line in out.splitlines()), 10)
        self.assertIn("15 more", out)
        found = json.loads(self.run_map("list", "thing", "--json")[1])
        self.assertEqual((len(found["rules"]), found["total"]), (10, 25))
        self.assertEqual(sum(line.startswith("big.") for line in self.run_map("list", "thing", "--all")[1].splitlines()), 25)
        self.assertNotIn("more", self.run_map("list", "thing 7")[1])

    def test_a_missing_program_records_nothing(self):
        code, out = self.run_map("prove", "find", "--", "no-such-program")
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", out)
        self.assertFalse((self.dir / "features/proof.json").exists())

    def test_a_command_that_tests_nothing_is_refused(self):
        for command in (["true"], [sys.executable, "-c", "pass"]):
            code, out = self.run_map("prove", "find", "--", *command)
            self.assertEqual(code, 1)
            self.assertIn("tests nothing", out)
        self.assertFalse((self.dir / "features/proof.json").exists())

    def test_check_refuses_a_recorded_command_that_tests_nothing(self):
        self.run_map("prove", "find", "--", *OK)
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        store = self.dir / "features/proof.json"
        good = json.loads(store.read_text())
        for command in (["true"], ["/bin/true"], ["sh", "-c", "true"], ["bash", "-c", ":"], ["bash", "-c", "exit 0"], [""]):
            store.write_text(json.dumps({"find": {**good["find"], "run": command}}))
            for extra in ([], ["--cached"], ["--base", "HEAD"]):
                code, out = self.run_map("check", *extra)
                self.assertEqual(code, 1, (command, extra))
                self.assertIn("find: the proof command tests nothing", out)
                self.assertNotIn("$ ", out, "Invalid proof must not execute")
        store.write_text(json.dumps({"find": {**good["find"], "run": []}}))
        self.assertEqual(self.run_map("check")[0], 1)
        store.write_text(json.dumps(good))
        self.assertEqual(self.run_map("check", "--base", "HEAD")[0], 0)

    def test_a_proof_cannot_mix_a_report_with_a_run(self):
        (self.dir / "report.txt").write_text("measured")
        self.assertEqual(self.run_map("prove", "find", "--file", "report.txt")[0], 0)
        path = self.dir / "features/proof.json"
        proofs = json.loads(path.read_text())
        # The report is genuine, but a second field must not execute a command.
        proofs["find"]["run"] = [sys.executable, "-c", "open('ran-command', 'w').close()"]
        path.write_text(json.dumps(proofs))
        for flags in ((), ("--cached",)):
            code, out = self.run_map("check", *flags)
            self.assertEqual(code, 1, out)
            self.assertIn("exactly one of run or file", out)
        self.assertFalse((self.dir / "ran-command").exists())

    def base(self, *rules):
        self.write("Feature: S\n" + "".join(rules))
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "base")

    def approvals(self, out):
        return re.findall(r"rule:\S+@[0-9a-f]{10}", out)

    def test_list_finds_a_word_of_the_rule_itself(self):
        self.write("Feature: T\n  @id:live.tasks\n  Rule: A click on a task checkbox changes the file\n", "writing.feature")
        out = self.run_map("list", "CHECKBOX")[1]
        self.assertIn("live.tasks", out)
        self.assertNotIn("find", out)

    def test_a_planned_rule_needs_no_proof_until_it_is_built(self):
        self.write(FIND.replace("@id:find", "@id:find @planned"))
        code, out = self.run_map("check")
        self.assertEqual(code, 0)
        self.assertIn("1 planned rule has no proof yet", out)
        self.assertIn("find\tplanned", self.run_map("list")[1])
        self.assertIn("remove @planned", self.run_map("prove", "find", "--", *OK)[1])
        code, out = self.run_map("check")
        self.assertEqual(code, 1)
        self.assertIn("find: has proof, so remove @planned", out)
        self.write(FIND)
        self.assertEqual(self.run_map("check")[0], 0)

    def test_a_built_planned_rule_needs_no_second_approval_but_the_way_back_does(self):
        self.base("  @id:find @planned\n  Rule: one\n")
        self.write("Feature: S\n  @id:find\n  Rule: one\n")
        self.run_map("prove", "find", "--", *OK)
        self.assertEqual(self.run_map("check", "--base", "HEAD")[0], 0)
        self.git("commit", "-qam", "built")
        self.git("add", ".")
        self.git("commit", "-qm", "proof")
        (self.dir / "features/proof.json").unlink()
        self.write("Feature: S\n  @id:find @planned\n  Rule: one\n")
        code, out = self.run_map("check", "--base", "HEAD")
        self.assertEqual(code, 1)
        self.assertIn("find: agreed rule marked @planned again", out)

    def test_a_planned_rule_keeps_its_words(self):
        self.base("  @id:find @planned\n  Rule: one\n")
        self.write("Feature: S\n  @id:find @planned\n  Rule: two\n")
        self.assertIn("find: agreed rule changed", self.run_map("check", "--base", "HEAD")[1])

    def test_a_new_rule_or_a_draft_becomes_agreed_only_with_the_owner(self):
        self.base("  @id:a @planned\n  Rule: one\n", "  @id:b @draft\n  Rule: two\n")
        self.write("Feature: S\n  @id:a @planned\n  Rule: one\n  @id:b @planned\n  Rule: two\n  @id:c @planned\n  Rule: three\n")
        code, out = self.run_map("check", "--base", "HEAD")
        self.assertEqual(code, 1)
        for key in "bc":
            self.assertIn(f"{key}: new agreed rule", out)
        self.assertNotIn("a: ", out)
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approved")[0], 0)

    def test_an_approval_is_for_one_exact_change(self):
        self.base("  @id:a @planned\n  Rule: one\n  @id:b @planned\n  Rule: two\n")
        change = "Feature: S\n  @id:a @planned\n  Rule: ONE\n  @id:b @planned\n  Rule: TWO\n"
        self.write(change)
        first, second = self.approvals(self.run_map("check", "--base", "HEAD")[1])
        code, out = self.run_map("check", "--base", "HEAD", "--approve", first)
        self.assertEqual(code, 1)
        self.assertEqual(self.approvals(out.split("a: agreed rule changed (approved")[1]), [second])
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approve", first, "--approve", second)[0], 0)
        self.write(change.replace("ONE", "ONCE"))
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approve", first, "--approve", second)[0], 1)

    def test_the_approval_of_a_long_id_fits_in_a_github_label(self):
        long = "search." + "x" * 60
        self.base("  @id:a @planned\n  Rule: one\n")
        both = "".join(f"  @id:{long}{end} @planned\n  Rule: two\n" for end in "12")
        self.write("Feature: S\n  @id:a @planned\n  Rule: one\n" + both)
        out = self.run_map("check", "--base", "HEAD")[1]
        self.assertIn(f"{long}1: new agreed rule", out)
        first, second = self.approvals(out)
        self.assertNotEqual(first, second)
        self.assertLessEqual(max(len(first), len(second)), 50)
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approve", first)[0], 1)
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approve", first, "--approve", second)[0], 0)
        self.write("Feature: S\n  @id:a @planned\n  Rule: one\n" + both.replace("two", "three"))
        self.assertEqual(self.run_map("check", "--base", "HEAD", "--approve", first, "--approve", second)[0], 1)

    def test_a_command_that_ran_no_tests_is_not_proof(self):
        for words in ("Ran 0 tests in 0.0s", "collected 0 items", "no tests ran", "No tests found", "# tests 0", "0 passed; 7 filtered out",
                      "\x1b[33mno test files found\x1b[0m", "ok pkg 0.1s [no tests to run]"):
            code, out = self.run_map("prove", "find", "--", sys.executable, "-c", f"print({words!r})")
            self.assertEqual(code, 1, words)
            self.assertIn("ran no tests", out)
        for words in ("Ran 10 tests in 0.0s", "running 0 tests\nrunning 2 tests", "3 passed, 0 failed", "# tests 1", "1 test, 0 tests failed"):
            self.assertEqual(self.run_map("prove", "find", "--", sys.executable, "-c", f"print({words!r})")[0], 0, words)

    def test_check_fails_when_a_proof_command_now_runs_no_tests(self):
        (self.dir / "count").write_text("3")
        self.run_map("prove", "find", "--", sys.executable, "-c", "print('Ran', open('count').read(), 'tests')")
        self.assertEqual(self.run_map("check")[0], 0)
        (self.dir / "count").write_text("0")
        code, out = self.run_map("check")
        self.assertEqual(code, 1)
        self.assertIn("proof command ran no tests", out)

    def test_a_scenario_before_the_first_rule_is_refused(self):
        self.write("Feature: S\n  Scenario: loose\n    Then x\n  @id:find\n  Rule: one\n")
        self.assertIn("before the first Rule", self.run_map("check")[1])

    def test_duplicate_or_missing_ids_are_refused(self):
        self.write(FIND, "copy.feature")
        self.assertIn("used twice", self.run_map("check")[1])
        self.write("Feature: S\n  Rule: no id\n", "copy.feature")
        self.assertIn("needs one unique @id", self.run_map("check")[1])


if __name__ == "__main__":
    unittest.main()
