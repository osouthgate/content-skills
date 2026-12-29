---
name: test-diet
description: Trim a test suite so it stays small, honest and stable. Find tests that cannot fail, tests pinned to internals, tests of inner code that a caller's test already covers, copy-pasted tests, repeated set-up helpers and tests that sleep or never assert, then merge, rewrite or delete them. Use for "tests are bloated", "too many tests", "simplify the tests", "test slop", "flaky sleeps in tests", "the same thing is tested twice", or "duplicate test set-up". Not for a failing test (fix it, or use 5-whys for the root cause). Not for CI run time (use ci-optimiser). Not for cutting production code (use subtract).
when_to_use: The user wants fewer, better or steadier tests with the same protection. For a red test, fix the test or the code, or use 5-whys for the root cause. For CI run time, use ci-optimiser.
argument-hint: "[folder, file or test suite]"
---

# Test diet

One job: keep the protection and remove the extra weight. A test earns its place if it
fails when behaviour breaks, keeps passing when only the internals change, and
catches a break that no other kept test catches.

Test the code that the user reaches. The user is whoever calls from outside: a
person at the screen, a command line, an HTTP client, or a program that imports
the library. Code that only other code calls is protected through its caller.

Resolve the folder that holds this SKILL.md, following its install symlink. On
Claude Code it is `${CLAUDE_SKILL_DIR}`. On other hosts use the resolved skill
folder. Below, `SKILL` means that folder.

## Steps

1. **Set the scope and start clean.** Use the folder, file or suite the user
   names. Run `git status`. If it shows uncommitted work, stop and ask the user
   to commit or set it aside. Work on a branch. Change tests in their own
   commits. Never mix a test cut with a change to production code.
2. **Measure first.** Run the whole suite once. Note the time and the number of
   tests that ran. Then run the audit and keep its numbers as the baseline.

   ```bash
   python3 SKILL/scripts/test_audit.py --root . [paths]
   ```

   It needs Python 3.9 or later and nothing else. It changes no file. It
   reports test size against source size, tests with no assertion, skipped
   tests, tests that sleep, tests with more mock set-up than assertions,
   tests with the same shape, helpers defined in several test-support files,
   and long tests. Each row is a place to look, not a verdict. If the project
   asserts through its own helper, pass it with `--assert-pattern`.
3. **Judge each candidate with two edits and one question.** The candidates are
   the audit rows and every test of inner code. The audit cannot find the second
   kind: for each unit that a test calls directly, search for its callers in the
   production code. Run edit 1 for every test you plan to delete. Reasoning
   about it is not enough. Edit 2 can be reasoned when the answer is clear.
   - **Break the behaviour.** Flip a condition, skip an effect, do it twice,
     return a wrong value. If the test still passes, it proves nothing.
   - **Change the internals and keep every observable result.** Rename a
     private helper, reorder internal calls, change intermediate data. If the
     test fails, it is pinned to the implementation.

   A test that fails on the first edit and survives the second is a good test.
   It can still be a second copy. If it tests inner code, ask: **does a caller's
   test fail for the same break?** Break the inner code once for each behaviour
   that the inner test asserts, and run the callers' tests each time.
   - **A caller's test fails for every break:** delete the inner test.
   - **No caller's test fails for some breaks:** if a user can reach those cases
     with a normal input, add them to a caller's test, see it fail for the
     break, and then delete the inner test.
   - **The inner code has many cases that are hard to reach through the
     caller,** such as a parser or a write that fails half way: keep the inner
     test. Write down the cases. "It is faster" or "it is easier to debug" is
     not enough.
   - **No production code calls it:** the user cannot reach it. It is a
     candidate for `subtract`, not for a test.

   Prefer to rewrite a weak test. Delete it only when the run shows it cannot
   fail and step 7 shows that another test covers the behaviour. How to run the
   first edit safely, and how to revert it: see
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
   - Sleeps: wait for a condition, or use a fake clock. A fixed sleep makes a
     test flaky.
   - Over-mocked tests: use the real code with a fake at the outer edge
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
   not need a test. The covering test must be one that you keep. For a test of
   inner code, name the break and the caller's test that failed for it. The
   number of tests may fall. The set of protected behaviours must not.
8. **Run the whole suite again.** Compare the time, the failures and the number
   of tests that ran. The number must equal the baseline, minus the tests in your
   step 7 account, plus the tests that you added. If zero tests ran, the green is
   a vacuous pass: it checked nothing. Then break one real behaviour that a
   deleted test used to guard, and check that a kept test fails. Make and revert
   that break with the safe steps in
   [references/judging.md](references/judging.md), and start from a clean tree.

## Rules for the tests you keep

- Test through the interface that the user reaches, with a concrete input. A new
  test of inner code needs a case that is hard to reach through its caller.
- Take the expected value from the requirement. Never compute it with the code
  under test, and never assert on data the test built itself.
- Assert the error type that callers branch on, not its message.
- A test that says "this never happens" needs a case where it does happen.
- When a test asserts in a loop or on a filtered list, first assert that the
  list is not empty. An empty list gives a green test that checked nothing.
- Use no real network and no sleeps. A unit test that takes more than a second
  needs a written reason.
- Do not weaken an assertion to make a test pass. Change it only when the
  expected behaviour changed, and say why.

## CI guard

`ci-optimiser` has a script, `diff-guard.ts tests`, that compares two JUnit
reports by test name. It exits with code 4 when a test disappears. It is a
script that an agent runs, not a standing check in CI. When you remove or merge
tests, it will flag them. A merge into a table renames tests, so it flags those
too. Do not hide that. In the pull request, list the removed and renamed tests
from your step 7 account, and say that the removals are deliberate. If the
project runs the guard in CI, keep it on.

## Report

- **Before and after:** tests, test lines, test-to-source ratio, suite time.
- **Deleted or merged:** one line each, with the test that still covers it.
- **Rewritten:** tests that were pinned to internals or had weak assertions.
- **Kept on purpose:** what the audit flagged and you left, and why. For a test
  of inner code, the cases that are hard to reach through the caller.
- **Proof:** the real behaviour you broke after the cut, and the kept test that
  failed.
- **Not touched:** what you could not judge, and what you need to know.
