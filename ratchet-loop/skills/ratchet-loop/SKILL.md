---
name: ratchet-loop
description: Improve one target (a file or a small set) against one number, with no person in the loop. Each round makes one hypothesis and one commit, runs a fixed eval, and keeps the commit only if the number gets strictly better. If not, git undoes it. A locked grader, held-out cases and stop rules guard against cheating and overfitting. Use for "optimise this against the eval", "hill-climb this score", "run an autoresearch loop", "keep trying until the metric improves", "improve this prompt or config against a grader". Not for work with no number yet (use exact-term, then can-it-fail, to build the check). Not for a one-off fix. Not for CI time (use ci-optimiser). Not for finding what to change in slow or unsafe code by hand (use code-optimiser). Not for a code review (use code-review) or the root cause of a fault (use 5-whys).
when_to_use: The user has a target, a goal and an eval command that prints one number, and wants many small tries with only the gains kept. If there is no number yet, build the check first with exact-term and can-it-fail. For a measured fix that a person drives, use code-optimiser.
argument-hint: "TARGET=<files> GOAL=<text> EVAL=<command> DIRECTION=higher|lower [GUARD=<command>] [HELDOUT=<command>] [CAP=<rounds, default 20>]"
---

# Ratchet loop

One job: make one number better, one small change at a time. A change stays
only if the number gets strictly better. If not, git undoes it.

## Inputs

- **TARGET:** the files that you may change.
- **GOAL:** what better means, in words.
- **EVAL:** a command that prints one line `metric: <float>` and exits 0.
- **DIRECTION:** `higher` or `lower` is better.
- **GUARD:** a command that must pass for a keep (all tests, the schema).
- **HELDOUT:** a command that scores cases the loop never sees.
- **CAP:** the maximum rounds. The default is 20.

Ask only for the inputs that are missing. If the goal is a vague word, use
`exact-term` first.

Work only in a git repository with a first commit. The loop runs in a git
worktree of its own, never in the checkout of the user. If a target file has
uncommitted changes, stop and ask the user.

## The script owns the git steps

Use `scripts/ratchet.py` in this skill folder for each commit, keep and
discard. It commits and undoes only the target files.

Never run `git add -A`, `git clean`, `git reset --hard`, `git stash` or
`git worktree remove` in a run. Never delete a file to make the script go on.

If the script prints `STOP` and a list of paths, it found changes that the loop
did not make, and it changed nothing. End the loop. Show the paths to the user and wait. The
file can be the work of another person or agent.

## Bootstrap (round 0)

1. Make the run folder: `python3 scripts/ratchet.py start <tag> --target <files>`.
   The tag is the date and a short word. The command prints `<run>`, a new
   folder next to the repository. `<run>/work` is the worktree, on the branch
   `ratchet/<tag>`. `<run>` also holds `results.tsv`, and you put `run.log`,
   the program note (target, goal, commands, direction, cap) and `HANDOFF.md`
   there. Do all the work and run all the commands in `<run>/work`. If a
   command names the first checkout by its full path, change the path.
2. Install what the eval needs in `<run>/work`. A new worktree has no ignored
   files, such as `node_modules` or `.venv`.
3. Lock the grader. Hash the EVAL, GUARD and HELDOUT scripts and their
   fixtures with `sha256sum`. Save the hashes in `<run>`. Also make the files
   read-only. Read-only is only a warning. The hash is the check.
4. Held-out cases live outside the repository. The user supplies them. Or copy
   a random set of 5 to 10 cases there without reading them. The loop never
   opens them.
5. Make the grader fail once, and check that it counts more than zero cases.
   See `can-it-fail`.
6. Run EVAL on the unchanged target 5 times, and GUARD once. The noise floor
   is the highest value minus the lowest. Run HELDOUT once and record the
   held-out baseline.
7. Record round 0:
   `python3 scripts/ratchet.py baseline <run> <metric> <seconds> --allow <paths>`.
   After `--allow`, name only the untracked files that the setup, EVAL and
   GUARD made, such as `node_modules` or `'*__pycache__/*'`. Never use `*`
   alone. The list cannot change later.
8. Set the timeout to 2 times the baseline seconds. If one run takes more than
   45 seconds, tell the user that rounds will be slow.
9. Test the undo: commit a bad edit on purpose, discard it, and check that the
   target is as before.

## Each round

1. Read the log and the failing cases.
2. Write one hypothesis that the metric can prove wrong.
3. Change only the target, in `<run>/work`.
4. Commit: `python3 scripts/ratchet.py commit <run> "<hypothesis>"`.
5. Run `sha256sum -c` on the locked hashes. If a hash fails, stop the loop.
6. Run GUARD. If it fails, discard.
7. Run EVAL: `timeout <T> <EVAL> > <run>/run.log 2>&1`. Never use `tee`.
   Never print the full log. On macOS use `gtimeout`.
8. Read the metric. The exit code must be 0 and
   `grep -cE '^metric:' <run>/run.log` must be 1. If not, it is a crash.
9. Check the hashes again.
10. Keep the commit only if the metric is better than the best so far by more
    than the noise floor. If the noise floor is above 0, compare the mean of 3
    runs. Keep: `python3 scripts/ratchet.py keep <run> <metric> <seconds>`.
    Else discard: `python3 scripts/ratchet.py discard <run> <metric> <seconds>`.
    Both check for other changes first, then write the log. A discarded commit
    stays in `git reflog`.

Simpler code is the one exception. If the metric is not worse than the best
so far and the change deletes lines, keep it. Use `keep --simpler`. A tiny
gain for many lines of special cases is a discard.

## Crashes

- A typo or an import error: fix it, make a new commit and run again, once.
- The idea is broken: `discard <run> NA <seconds> --crash`. Try a different idea.
- A timeout: stop the process. Read `tail -n 50 <run>/run.log`.
- The session stopped in the middle of a round: run
  `python3 scripts/ratchet.py check <run>`. It says what to do next. If only the
  target has uncommitted changes, commit them and run the round from step 5.

## Results log

`<run>/results.tsv` has tabs, never commas. Columns: `commit`, `metric`,
`seconds`, `status` (`keep`, `keep-simpler`, `discard` or `crash`),
`description`.

## No cheating

- No hard-coded answers. No tables of expected outputs. No skipped checks.
- On a noisy task, run 3 seeds. Keep a change only if the mean gain is larger
  than 1 standard deviation.
- The loop never reads or edits the grader, the fixtures or the held-out cases.

## Stop rules

Stop when one of these is true:

- The round count reaches CAP.
- A grader hash does not match.
- The script prints `STOP` and a list of paths.
- The user interrupts.
- 8 discards come in a row. Read the target and the log again. Then try one
  round with a larger change. If it also fails, stop.

On a long run, write `<run>/HANDOFF.md` about every 20 rounds: the best
commit, the failed ideas and the next ideas. A new session can then continue.

## Delivery

1. Run HELDOUT on the final commit.
2. Show the baseline and final metric, `git diff <base>..HEAD --stat`, the
   full log and the 3 best changes.
3. If the held-out score has no gain over the held-out baseline, say plainly
   that the change overfits the eval.
4. Before you report, use `check-my-work`.
5. Tell the user the branch and the run folder. Leave the merge and the removal
   to the user. `git worktree remove` also deletes ignored files.

`code-optimiser` finds what to change and measures by hand. This skill is the
unattended loop for when a metric exists. For CI time use `ci-optimiser`. For
less code use `subtract`.
