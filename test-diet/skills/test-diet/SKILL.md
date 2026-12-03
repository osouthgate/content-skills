---
name: test-diet
description: Trim a test suite so it stays small, fast and honest. Find tests that cannot fail, tests pinned to internals, copy-pasted tests, repeated set-up helpers and tests that sleep or never assert, then delete, merge or rewrite them. Use for "tests are bloated", "too many tests", "simplify the tests", "slow tests", "test slop", or "duplicate test set-up". Not for the cause of a failing test (use 5-whys). Not for CI run time (use ci-optimiser). Not for cutting production code (use subtract).
when_to_use: The user wants fewer, better or faster tests with the same protection. For a red test, fix the test or the code. For CI timing, use ci-optimiser.
argument-hint: "[folder, file or test suite]"
---

# Test diet

One job: keep the protection, lose the weight. A test earns its place if it
fails when behaviour breaks and keeps passing when only the internals change.

Resolve the folder that holds this SKILL.md, following its install symlink. On
Claude Code it is `${CLAUDE_SKILL_DIR}`. On other hosts use the resolved skill
folder. Below, `SKILL` means that folder.

## Steps

1. **Set the scope.** Use the folder, file or suite the user names. Work on a
   branch. Change tests in their own commits. Never mix a test cut with a
   change to production code.
2. **Measure first.** Run the whole suite once and note the time. Then run the
   audit and keep its numbers as the baseline.

   ```bash
   python3 SKILL/scripts/test_audit.py --root . [paths]
   ```

   It needs Python 3.9 or later and nothing else. It changes no file. It
   reports test size against source size, tests with no assertion, skipped
   tests, tests that sleep, tests with more mock set-up than assertions,
   tests with the same shape, helpers defined in several test-support files,
   and long tests. Each row is a place to look, not a verdict. If the project
   asserts through its own helper, pass it with `--assert-pattern`.
3. **Judge each candidate with two edits.** Imagine each edit, or run it.
   - **Break the behaviour.** Flip a condition, skip an effect, do it twice,
     return a wrong value. If the test still passes, it proves nothing.
   - **Change the internals and keep every observable result.** Rename a
     private helper, reorder internal calls, change intermediate data. If the
     test fails, it is pinned to the implementation.

   Keep a test that fails on the first edit and survives the second. Rewrite
   or delete the others. How to run the first edit safely: see
   [references/judging.md](references/judging.md).
4. **Merge copies.**
   - Tests with the same shape (the scanner groups them): turn them into one
     table-driven or parametrised test. Each row of the table keeps its own
     title.
   - A helper defined in several support files (`world`, `makeUser`,
     `newItem`): keep one copy in the lowest folder that all users share.
     Point every test at it and delete the others.
5. **Fix or remove weak tests.**
   - No assertion: add the assertion the title promises, or delete the test.
   - Skipped for ever: fix it or delete it. Keep a skip only if it names a
     dated reason, such as an open card, or if it depends on a missing setting.
   - Sleeps: wait for a condition, or use a fake clock. A sleep is a flaky test
     that has not failed yet.
   - Mocks all the way down: use the real code with a fake at the outer edge
     (network, clock, disk). Assert what the outside system receives. A call to
     an internal helper is not behaviour.
   - Very long tests: split by behaviour, only when each part has its own
     reason to fail.
6. **Keep what protects a promise.** If a requirement, issue or capability row
   cites a test, do not delete that test unless another test takes over the
   citation in the same change. When the project uses Promise, a cited test
   that has a recorded kill witness already passed the first edit. Do not
   repeat it.
7. **Account for every deletion.** For each deleted or merged test, write one
   line: which kept test covers the same behaviour, or why the behaviour does
   not need a test. The number of tests may fall. The set of protected
   behaviours must not.
8. **Run the whole suite again.** Compare the time. Compare the failures. Then
   break one real behaviour that a deleted test used to guard, and check that a
   kept test fails.

## Rules for the tests you keep

- Test through the public interface, with a concrete input.
- Take the expected value from the requirement. Never compute it with the code
  under test, and never assert on data the test built itself.
- Assert the error type that callers branch on, not its message.
- A test that says "this never happens" needs a case where it does happen.
- Use no real network and no sleeps. A unit test that takes more than a second
  needs a written reason.
- Do not weaken an assertion to make a test pass. Change it only when the
  expected behaviour changed, and say why.

## CI guards

`ci-optimiser` has a guard that fails when a test stops running. That guard
will flag your deletions. This is expected. Say in the pull request that the
removals are deliberate, and attach your accounting from step 7. Do not turn the
guard off.

## Report

- **Before and after:** tests, test lines, test-to-source ratio, suite time.
- **Deleted or merged:** one line each, with the test that still covers it.
- **Rewritten:** tests that were pinned to internals or had weak assertions.
- **Kept on purpose:** what the audit flagged and you left, and why.
- **Proof:** the real behaviour you broke after the cut, and the kept test that
  failed.
- **Not touched:** what you could not judge, and what you need to know.
