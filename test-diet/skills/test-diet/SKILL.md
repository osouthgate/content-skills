---
name: test-diet
description: Trim a test suite so it stays small, honest and stable. Find tests that cannot fail, tests pinned to internals, tests of inner code that a caller's test already covers, copy-pasted tests, repeated set-up helpers and tests that sleep or never assert, then merge, rewrite or delete them. Use for "tests are bloated", "too many tests", "simplify the tests", "test slop", "flaky sleeps in tests", "the same thing is tested twice", or "duplicate test set-up". Not for a failing test (fix it, or use 5-whys for the root cause). Not for CI run time (use ci-optimiser). Not for cutting production code (use subtract).
when_to_use: The user wants fewer, better or steadier tests with the same protection. For a red test, fix the test or the code, or use 5-whys for the root cause. For CI run time, use ci-optimiser.
argument-hint: "[folder, file or test suite]"
---

# Test diet

One job: keep the protection and remove the extra weight. A useful test fails
when behaviour breaks and keeps passing when only the internals change.

Test the code that the user reaches. When a kept caller's test is proved to
cover every case of an inner test, delete the inner test: two tests of one case
are one too many. Keep an inner test for the cases that are hard to reach
through the caller. One shared failure is not proof (step 3).

The user is whoever calls from outside: a person at the screen, a command line,
an HTTP client, or a program that imports the library. An inner unit is not
necessarily redundant just because it has a production caller. Check public
exports, runtime registration and external consumers before classifying it as
private.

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
   audit rows and possible duplicate inner tests. Find the real callers.
   [references/judging.md](references/judging.md) gives the safe mutation steps.
   - **Break the behaviour.** Use a concrete input, precondition, expected result
     or invariant, and a mutation specific to that case. A surviving test is
     a signal to investigate the mutation or test, not proof of redundancy.
   - **Change only the internals.** Keep every observable result. If the test
     fails, investigate whether it is pinned to implementation.
   - **Does a kept caller test prove the same cases?** For each asserted case
     (including boundaries, errors, absence, order and side effects), show that
     the caller reaches the same relevant input/state, asserts an equivalent
     observable result and kills a discriminating production mutation for the
     same reason. Compare exact expected and actual values/effects; a broad
     mutation or similar failure message is insufficient. Repeat the kept test
     alone with and without each break. See the reference for the evidence
     record.

   Prefer keeping or rewriting a test when coverage is uncertain. Delete only
   when the evidence proves each obligation is covered by tests that survive
   the entire cut, or a requirement is demonstrably retired with authorization.
   Then decide for each inner test:
   - **Every case is covered, in the same gate:** delete it. "It is faster", "it
     is more precise" or "it is easier to debug" is not a reason to keep a second
     copy. A gate is the point where the test must pass, such as every pull
     request. Read the CI files and the required checks to find it.
   - **The caller's test runs in a weaker gate:** keep the inner test. A weaker
     gate runs less often, is optional, is skipped when a service is missing, or
     comes after the merge. To move the caller's test into the stronger gate is
     a change for the owner to approve. Delete only after that change is in
     place and you saw the test run there.
   - **A case is not covered, and a user can reach it with a normal input:** add
     it to a caller's test, prove it, then delete the inner test. Until that is
     done, keep the inner test.
   - **The cases are hard to reach through the caller:** keep the inner test and
     write down the cases. Examples are a write that fails half way, a parser,
     or a table of so many inputs that the caller's tests would check fewer of
     them or cost much more.

   No static caller found is not proof of dead code; check public use and runtime
   registration before proposing `subtract` separately.
4. **Merge copies.**
   - Tests with the same shape (the scanner groups them): turn them into one
     table-driven or parametrised test. Each row of the table keeps its own
     title.
   - A helper defined in several support files (`world`, `makeUser`,
     `newItem`): keep one copy in the lowest folder that all users share.
     Point every test at it and delete the others.
5. **Fix or remove weak tests.**
   - No assertion: add the assertion the title promises, or delete only under
     the same evidence rule as step 3.
   - Skipped for ever: investigate and fix; delete only with the same evidence
     or authorized retirement. Keep a skip only if it names a dated reason,
     such as an open card, or depends on a missing setting. Report it as unrun.
   - Sleeps: wait for a condition, or use a fake clock. A fixed sleep makes a
     test flaky. To show that something does not occur, wait for an event which
     proves that all work that could cause it has ended, or empty the queue with a
     fake clock. Then assert. An event that is only later is not enough: "ready" can
     show while a forbidden write still waits in the queue. To prove the test, add
     the forbidden action with a delay and see the test fail. If no event gives this
     proof, watch for a fixed time and say that the test proves only that time.
   - Over-mocked tests: use the real code with a fake at the outer edge
     (network, clock, disk). Assert what the outside system receives. A call to
     an internal helper is not behaviour.
   - Very long tests: split by behaviour, only when each part has its own
     reason to fail.
6. **Keep what protects a promise.** If a requirement, issue or capability row
   cites a test, do not delete that test unless another test takes over the
   citation in the same change. When the project uses Promise, a cited test
   that has a recorded kill witness already passed the first edit for that
   exact case/version. Reuse that evidence if still applicable; it never proves
   a different kept test covers the case.
7. **Account for every deletion.** For each deleted or merged test record the
   case-specific input/state, expected result or invariant, discriminating
   mutation, original and final kept test identities, the gate of each, isolated
   failure and clean pass evidence, or authorized retirement of that requirement. Include
   each row of a parameter table and transfer requirement citations. A deleted
   test cannot cover another deleted test: resolve all intermediate links to
   final kept tests and retain unresolved cases. See the reference for a worked
   example.
8. **Run the whole suite again.** Compare time, failures, executed tests and
   skips. Reconcile the baseline with every deletion, addition and rename in
   step 7; zero executed tests is a vacuous pass. After the entire cut, replay
   every recorded discriminating mutation against its final covering test(s).
   Each must fail for the intended result and pass after reverting. A chain
   of earlier witnesses is not enough; if a covering test was deleted or
   changed, reprove coverage against what remains or restore the candidate.
   Use the safe isolated steps in [references/judging.md](references/judging.md).
   Never leave the mutation in the work tree.

## Rules for the tests you keep

- Test through the interface the user reaches, with a concrete input. A test of
  inner code needs a case that is hard to reach through its caller.
- Take the expected value from the requirement. Never compute it with the code
  under test, and never assert on data the test built itself.
- Assert the error type that callers branch on, not its message.
- A test that says "this never happens" needs a case where it does happen.
- When a test asserts in a loop or on a filtered list, first assert that the
  list is not empty. An empty list gives a green test that checked nothing.
- Use no real network and no sleeps. A unit test that takes more than a second
  needs a written reason.
- A test of speed compares two times from the same run, such as two sizes of
  input, or one command and a similar one. If it needs a fixed limit, measure the
  correct code and the slow code, and put the limit well between them. Leave room
  for a slower computer. Then see it fail with the slow code. Give a test with
  much work its own time-out.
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
- **Kept on purpose:** why a flagged test remains. For a test of inner code, the
  cases that have no cover or are hard to reach through the caller.
- **Proof:** the post-cut mutation evidence for every covered deletion, including
  final kept test identities, case and assertion; record authorized retirement
  separately.
- **Not touched:** what you could not judge, and what you need to know.
