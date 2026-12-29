# test-diet

Trim a test suite so it stays small, fast and honest, without losing
protection.

The skill audits a suite, judges each weak test with two edits (break the
behaviour, change the internals), then deletes, merges or rewrites. It asks you
to account for every deleted test.

It can remove double coverage, but one mutation that kills two tests is not
proof that they cover the same case. The skill requires equivalent inputs,
state, observable assertions and discriminating mutations for every obligation,
replayed against the final kept tests. With that proof, the inner test goes. An
inner test stays when a case has no cover, when the caller's test runs in a
weaker gate (at night, or optional), or when its cases are hard to reach through
the caller, such as a parser or a write that fails half way.

```text
/test-diet src/server
```

## Which skill do I use?

| You want to | Use |
|---|---|
| Trim bloated or weak tests | `test-diet` |
| Remove code slop, with the same behaviour | `subtract` |
| Clean up docs: weak, stale, repeated | `doc-diet` |
| Fix a failing test | Fix the test or the code. For the root cause, use `5-whys` |
| Make CI faster | `ci-optimiser` |

`ci-optimiser` has a script, `diff-guard.ts tests`, that fails when a test
disappears from a JUnit report. `test-diet` removes and merges tests on purpose,
with a written account. The script will flag those changes, and flags renames
too. List them in the pull request and say that they are deliberate.

## The audit

```bash
python3 test-diet/skills/test-diet/scripts/test_audit.py --root /path/to/repo [paths]
python3 test-diet/skills/test-diet/scripts/test_audit.py --root . --json
python3 test-diet/skills/test-diet/scripts/test_audit.py --root . --assert-pattern '\bmustHold\('
```

It needs Python 3.9 or later. It reads files and changes none. It exits with
2 when the root or a path does not exist, or when nothing matches. It knows test
styles for TypeScript and JavaScript (`test(`, `it(`), Python (`def test_`)
and Go (`func Test`). It reports:

- test lines against source lines, and test files over twice their source (a
  test file pairs with the source file of the same name and language; an
  ambiguous name gives no pair);
- tests with no assertion, and skipped tests;
- tests that sleep;
- tests with more mock set-up than assertions;
- tests with the same shape once strings and numbers are removed;
- helpers defined in several test-support files;
- tests over 60 lines (`--long-lines`).

Each row is a place to look. Prove a test is weak before you delete it. The audit
does not find tests of inner code that a caller's test already covers. The skill
looks for those by hand.

Tests for the audit: `python3 -m unittest discover -s test-diet/skills/test-diet/tests`.
Offline redundancy decision fixture: `python3 test-diet/evals/redundancy/trial.py`.
It demonstrates case-specific coverage, transitive coverage and gates; it is not a live skill eval.

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install test-diet@content-skills
```

### Cursor / Codex / other hosts

```bash
ln -s /path/to/content-skills/test-diet/skills/test-diet \
  ~/.cursor/skills/test-diet
```

## Licence

MIT. The test-judging rule is adapted from pstack by Lauren Tan (MIT). See
[NOTICE.md](NOTICE.md).
