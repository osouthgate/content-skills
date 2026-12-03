# exact-term

Turn a vague quality word into one exact, named term and a check that can fail.

One exact term replaces a full sentence of request. "Make it feel snappy"
becomes "perceived latency: first visible change under 100 ms". "Safe to retry"
becomes "idempotent: run it twice, the state is the same".

```text
/exact-term make the save button feel snappy
```

## What it does

1. Quotes the vague word.
2. Finds one term in a short table, or asks when two terms fit.
3. Gives the exact meaning, and the near term it is not.
4. Writes a check that can fail. A number that the agent picks is a proposal.
5. Runs the check before the change and sees it fail.

The table has seven rows. Each row starts from the word a user types
("snappy", "safe to retry", "never hangs") and ends at a check. Add a row only
when a real request used the vague word and the term changed the work.

## Which skill do I use?

| You want to | Use |
|---|---|
| Turn "snappy" or "safe to retry" into a check | `exact-term` |
| Be sure a pass is real | `can-it-fail` |
| Trim weak or bloated tests | `test-diet` |
| Find why something broke | `5-whys` |

## Sources

Alpern and Schneider (safety and liveness); Herlihy and Wing
(linearizability); Miller, Card and Nielsen (response-time limits). The limits
are rules of thumb, not standards.

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install exact-term@content-skills
```

### Cursor / Codex / other hosts

```bash
ln -s /path/to/content-skills/exact-term/skills/exact-term \
  ~/.cursor/skills/exact-term
```
