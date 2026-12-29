# ratchet-loop

Improve one target against one number, with no person in the loop. Each
round tries one idea. The change stays only if the number gets strictly
better. If not, git undoes it. The score can only go one way.

```text
/ratchet-loop TARGET=src/rank.py GOAL="better ranking" EVAL="python eval.py" DIRECTION=higher CAP=40
```

## What it does

1. Makes a safe place: a git worktree of its own next to the repo, on a new
   `ratchet/<tag>` branch, a locked grader (a SHA-256 hash), and held-out cases
   outside the repo. Your checkout does not change.
2. Runs the grader once for a baseline, and checks that a bad edit is undone.
3. Each round: one hypothesis, one commit, one timed eval, then keep or undo.
   [`ratchet.py`](skills/ratchet-loop/scripts/ratchet.py) does the git steps.
   It undoes only the target files. If another file changes, it stops, deletes
   nothing and shows you the file.
4. Logs every round to `results.tsv` (keep, discard or crash).
5. Stops at the round cap, after 8 discards in a row, on a hash mismatch, on a
   change that is not from the loop or on a user interrupt.
6. Runs the winner on the held-out cases and reports overfitting plainly.

## Which skill do I use?

| You want to | Use |
|---|---|
| Climb one metric that you already have, unattended | `ratchet-loop` |
| Find what to change in slow or unsafe code, by hand | `code-optimiser` |
| Make CI faster | `ci-optimiser` |
| Turn a vague goal into a check | `exact-term`, then `can-it-fail` |
| Less code | `subtract` |
| The root cause of one fault | `5-whys` |

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install ratchet-loop@content-skills
```

### Cursor / Codex / other hosts

```bash
ln -s /path/to/content-skills/ratchet-loop/skills/ratchet-loop \
  ~/.cursor/skills/ratchet-loop
```

## Licence

MIT. The idea comes from
[karpathy/autoresearch](https://github.com/karpathy/autoresearch) (MIT). No
text was copied. See [`NOTICE.md`](NOTICE.md).
