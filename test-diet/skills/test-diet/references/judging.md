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

Write down the mutation and the failure message. That record is a kill
witness. A test that survives every mutation you ran is a candidate for rewrite or
deletion. A surviving test can also mean that the behaviour has no protection
at all. Before you delete, check that another test covers it.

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
it to assert what a user sees, or delete it.

## Absence tests

A test that says an item does not appear, or a message is not sent, needs a
companion case where it does. Without the companion, the test passes when the
feature is broken for another reason.

## Keep, rewrite or delete

| Edit 1 (breaks it) | Edit 2 (survives it) | Action |
|---|---|---|
| fails | passes | Keep. |
| fails | fails | Rewrite to the public interface. |
| passes | passes | Rewrite it. Delete it only if another test covers the behaviour (SKILL.md, step 7). |
| passes | fails | Rewrite it, or delete it on the same condition. It proves nothing and it costs upkeep. |

## When to skip a new test

Prefer no new test over a bad one. A bad test mostly tests mocks, copies the
current implementation, depends on timing or global state, needs slow
infrastructure for a small fix, or would be deleted as soon as the fix is
proved. Use a closer check instead: a script, a manual reproduction, or a
focused integration check.
