---
name: can-it-fail
description: Before you report that a check passed, show that it looked at something and that it can fail. Use when you are about to say "tests pass", "all green", "verified", "no errors found", "lint is clean" or "CI is green", and for a check that passes with zero tests, an empty glob, an empty filter or an empty loop. Not for trimming a test suite (use test-diet). Not for the cause of a failure (use 5-whys).
when_to_use: You are about to report a pass. Or a check passed and you did not see it fail. For weak or bloated tests, use test-diet. For a red check, fix it or use 5-whys.
argument-hint: "[check or command]"
---

# Can it fail?

One job: before you report a pass, show that the check looked at something and
that it can fail.

A check that passes because it checked nothing is a vacuous pass. "Every test
passed" is vacuously true when zero tests ran. It is the most dangerous kind of
green, because nobody looks at it again.

## Steps

1. **Count what ran.** Find the number of tests, files, rules or rows that the
   check looked at. Report it: "41 of 41 tests ran and passed". Do not report
   "all green". If the count is zero, the result is a failure.
2. **Look for an empty input.** A glob, filter, tag selector, query, fixture
   list or loop that matched nothing gives a vacuous pass. So does an
   assertion behind an `if` that is never true, a runner flag that allows
   "no tests", and a skipped test that the report counts as passed. Make the
   check fail on an empty input. For random input, name the kinds of input that
   it never makes, such as two equal lines. Count cases where the behaviour
   actually ran, not just trials; add a fixed example for an omitted kind that
   matters to the promised behaviour, or report it as unverified.
3. **See it fail once.** Run the check before the change and see it fail. If
   the state before the change is not broken, break the behaviour on purpose
   (flip a condition, return a wrong value, skip the effect), see the check
   fail, then undo the break. If you cannot do this, say why.
   Do this again when you change a limit, a wait or an expected value in a check:
   with the new value, the broken code must still fail and the correct code must
   pass, at the final commit.
4. **Use rules that the change cannot edit.** If a check reads its rules, its list
   or its approvals from the change that it checks, the change can approve itself.
   - **Rules and the checker:** run them from one full commit of the main branch,
     and write it down. New tests can come from the change. They add to the rules
     of main and do not replace them.
   - **Approvals:** read them from a record that only the owner can write. An
     approval is for one exact change, head and base. A label or a file that the
     author can write is not an approval, and one approval does not cover a total
     of many changes. If main moved, check again.
5. **Do not count these as a pass.** A skip. A retry until green. An ignored
   exit code. A timeout that ended the run.
6. **Report the proof.** One line: the count, and how you saw the check fail.

## Example

```markdown
Check: `pnpm test src/billing`
Ran: 0 tests. The path filter matched no file. This is a vacuous pass.
Fix: correct the path. Now 14 of 14 ran and passed.
Seen to fail: yes. With the rounding line removed, 2 tests failed.
```
