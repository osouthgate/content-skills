# Judging a test

Source and licence: see `NOTICE.md` in the plugin folder.

A test is a claim about what a user of the code can see through its interface:
return values, errors, state they can read back, and effects on outside
systems. Private helpers, internal call order and intermediate data are
implementation.

## Edit 1: break the behaviour

Make a change in the production code, never in the test. Pick one that a user
would call a bug. Run it. A test you plan to delete needs a real run.

| Mutation | Example |
|---|---|
| Flip a condition | `>` becomes `>=`, `&&` becomes `||`, `if (x)` becomes `if (!x)` |
| Skip an effect | remove the write, the send, the log, the cache clear |
| Do it twice | call the effect two times |
| Wrong value | return a constant, drop a field, swap two arguments |
| Drop a guard | remove the permission check or the empty-input check |

How to run it safely:

1. Be on a clean branch (`git status` shows nothing to commit).
2. Make the mutation by hand.
3. Run only the test you are judging.
4. Revert exactly: `git checkout -- <file>`. Check `git status` is clean again.
5. Run the test again. It must pass.

Record the concrete case, mutation, assertion and observed failure. This is a
kill witness for that particular case, not all inputs to the function. A test
that survives your mutation may need a stronger assertion, or the mutation may
not reach its case. Investigate; deletion still needs the evidence below or
authorized retirement of the obligation.

Common reasons a test survives:

- The assertion is loose (`assert.ok(result)`, `toBeTruthy()`).
- The expected value comes from the code under test.
- The test asserts on data it built itself.
- Everything the code touches is mocked, so only the mock is tested.
- The test has no assertion.

## Edit 2: change the internals

Make a change that keeps every observable result: rename a private function,
split a function in two, reorder two internal steps, change a private data
shape. Run the test. If it fails, it is pinned to the implementation. Rewrite
it to assert what a user sees. Delete only under the evidence rule below.

## Does a caller's test already cover it?

A caller killing one mutation is not proof of equivalent protection. Map
each asserted case separately; `formatPrice` may be called by `renderInvoice`,
yet a positive-price invoice need not test how a refund is formatted.

1. List each obligation and the relevant input/state: ordinary and boundary
   rounding, error paths, signs, identity, ordering, durable effects, absence
   and any exhaustive or property-based cases. Record the expected observable
   result or invariant from the requirement, not the implementation.
2. Identify the proposed kept caller test. Check what its fixture actually
   passes to the real inner unit, what preconditions it reaches, and which
   observable result it asserts. Code coverage, shared source paths, and a
   generic nonzero exit are not equivalent assertions. A test with a different
   case is not a replacement merely because one mutation breaks them both.
3. Make a **discriminating** production mutation that breaks this specific case
   without breaking unrelated ones; run the original and proposed kept tests.
   For a missing guard, mutate that guard at the relevant input boundary.
   A mutation that makes all results wrong, crashes setup, or causes a timeout
   cannot demonstrate equivalence. Check the failure is the expected vs actual
   observation for this case, not just a similar-looking message.
4. Run each covering test alone twice with the case-specific mutation and twice
   without it; confirm the same failure and the unmutated pass. Revert exactly.
   Verify absence claims with a companion positive case. If the original test
   is vacuous, show the kept test asserts the intended obligation and kills its
   discriminating mutation anyway; do not infer protection from the vacuous
   test's green result.
5. Compare the gates: when does each test run, and does a failure stop the
   merge? Read the CI files and the required checks. A caller test that kills
   the mutation but runs only at night, or is skipped when a service is missing,
   lets the break reach the main branch. If you cannot find the gate, treat it
   as weaker.
6. Decide. When all obligations map to kept tests of equal protection in an
   equal or stronger gate, delete the inner test. Speed or easier debugging does not justify a second copy.
   When a case has no cover and a user can reach it with a normal input, add it
   to the caller test and prove it; until then keep the inner test. Keep the
   inner test for cases that are hard to reach through the caller: fault
   injection, a parser, a property test, or a table of so many inputs that the
   caller's tests would check fewer of them or cost much more. A caller test
   that fails at random is not cover. Public exports and dynamic callers count
   too; lack of a static caller is not by itself permission to delete.

### Example: one broad failure is a false match

A unit test checks that a fee is capped at 100 for an amount of 110. A caller
test checks that the receipt for an amount of 40 has a fee of 40. Returning
zero breaks both tests, but a mutation that removes only the cap breaks the
110 case while the caller's 40 case still passes. Keep the cap test. A caller
test asserting the receipt fee is exactly 100 for an amount of 110 does cover
that case if the cap-only mutation kills it and the clean run passes.

A cheap, runnable demonstration, with a transitive deletion and a weaker gate, is in
`test-diet/evals/redundancy/trial.py` from the repository root. It is a decision
fixture, not a mechanical proof that an agent followed these instructions.

### Record each cut and replay after the batch

| Removed test/case | Relevant input/state | Observable expected result | Discriminating mutation | Final kept test | Gate (removed / kept) | Mutated assertion (expected/actual) | Clean/reverted result |
|---|---|---|---|---|---|---|---|
| unit cap / above-limit | amount 110 | fee 100 | remove only cap | receipt cap | every pull request / every pull request | fee 100 / 110 | pass |

Name the actual test IDs, fixture and command; for multiple table rows or
invariants record each independent obligation. Keep the original test if
any record is incomplete. For a requirement no longer needed, record the
authorized requirement change instead; no proof should silently disappear.

Inner code can have several layers. If a middle layer's test covers an inner
test and you also delete the middle test, a previously green proof chain no
longer counts. Resolve each obligation to a final kept test, and **after all
cuts replay every recorded discriminating mutation against the final covering
test(s)**, checking its specific assertion and clean pass after revert. If
anything is missing or inconclusive, restore the relevant test or add equivalent
protection and replay. A deleted test cannot cover another deleted test.

## Absence tests

A test that says an item does not appear, or a message is not sent, needs a
companion case where it does. Without the companion, the test passes when the
feature is broken for another reason.

## Keep, rewrite or delete

| Edit 1 (breaks it) | Edit 2 (survives it) | Action |
|---|---|---|
| fails | passes | Keep, unless it tests inner code and the final kept set is proved to cover every case in an equal or stronger gate. Then delete it. |
| fails | fails | Investigate implementation coupling; prefer rewrite without losing the obligation. |
| passes | passes | Investigate whether the mutation reaches the case. Rewrite a weak assertion; delete only with equivalent proof or authorized retirement. |
| passes | fails | Investigate or rewrite. Failure on an internal refactor does not by itself prove the behaviour is dispensable. |

These decisions apply to skipped or apparently vacuous tests as well. If
required coverage is missing or uncertain, keep or repair the test rather
than cutting it.

## When to skip a new test

Prefer no new test over a bad one. A bad test mostly tests mocks, copies the
current implementation, depends on timing or global state, needs slow
infrastructure for a small fix, or would be deleted as soon as the fix is
proved. Use a closer check instead: a script, a manual reproduction, or a
focused integration check.
