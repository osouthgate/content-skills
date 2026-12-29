# flowcode: portable route

For any host that is not Claude Code with the `Workflow` or `Agent` tool: Codex, Cursor, Antigravity, a plain chat model. Your host's own rules and tools take priority over this file. This is a procedure, not a program. There is nothing to run, and you must not make up a launcher for it.

The method is the same as on Claude Code: **look, build, review**. Each stage uses the cheapest model that can do it, and a separate reviewer checks the result at the end.

Throughout, `<run>` means `.workflow/flowcode/<slug>/`, the scratch folder for this task.

## 1. Size the task

Note one line for each:

- **kind**: research, bug fix, feature, refactor, migration, audit, docs
- **risk**: low, medium, high
- **reach**: one file, one module, whole repo, something outside the repo
- **proof**: which command, test, build or manual check will show it works
- **lean**: does the task add or change production code, tests or CI? If yes, plan the lean check (section 5a). If it is a bug fix, `5-whys` finds the root cause before you build. If it adds a capability, `promise` writes the outcome doc and the failing test first. Both are separate skills: use them if installed, and if not, say which would help. Do not write their files yourself.

Before you build, write the goal in one sentence, the check that proves it, and how you will see that check fail (run it on the state before the change, or break the behaviour on purpose). Put all three in every brief. For a small task, one line is enough. If the request uses a vague word such as "snappy" or "safe to retry", `exact-term` turns it into a check (use it if installed).

Then choose a mode.

| Mode | Choose it when | What you do |
| --- | --- | --- |
| Solo | The task is small and clear | Just do it. No files. Run the smallest check that proves it. |
| Sequential | The task has phases or real unknowns, or your host cannot spawn agents | Write a plan, then work through the tasks yourself, one pass each (section 5). |
| Parallel | Several tasks are independent and your host can spawn agents | Spawn agents using the host's own feature (section 4). |

If you are unsure whether your host can spawn agents, assume it cannot, use Sequential, and say so in one line.

## 2. Pick a model per stage

| Stage | Work | Tier |
| --- | --- | --- |
| Look | search, list files, trace code, read tests, run the suite | smallest and fastest |
| Build | write the change and its tests inside files you own | middle |
| Review | check the change against the task | strongest you have |

Tiers are not model ids. Use only names or ids your host actually lists. If your host accepts a fixed list of ids, pick from that list. If you cannot tell which entry is the right tier, do not guess: use the host's default model for that stage and tell the user which stages ran on it. Running every stage on one model is acceptable. Making the review independent is not optional (section 6).

## 3. Write the plan

Before any edits, record a baseline: the output of `git status --porcelain`, and the id that this prints:

```bash
base=$(git stash create) && echo "${base:-$(git rev-parse HEAD)}"
```

The id holds every tracked file as it is now, with the edits that are already there. The command changes no file and adds nothing to the stash list. Below, `<baseline>` is that id. If it prints nothing (for example in the middle of a merge), stop and ask the user before you edit a file that is already dirty.

Edits that are already there belong to the user. Keep them, and do not count them as this task's work. If the task must edit a file that is dirty, edit around them. If it must edit an untracked file that is already there, copy that file to `<run>/baseline/` first. Never copy a secret: ask instead.

If the task has a lean check, run its read-only scanners on the whole repo now and keep the numbers (section 5a).

For Sequential and Parallel modes, write a short plan to `<run>/plan.md`. If the workspace does not allow new files, keep the plan in your reply and use that copy wherever these instructions say "the plan". `<run>` is scratch: suggest to the user that they ignore `.workflow/`, but do not edit `.gitignore` or any other tracked file for it. Cover:

- the goal and what "done" looks like, as a check you can run or a fact you can read
- the shape: **slices** (each task owns different files) or a **race** (several agents attempt the same task, section 4a). Say which. For a race, also name the selection rule now: first pass, rank all, or best-of
- limits, and any action from section 8 that applies
- the tasks: for each, a number, its scope, whether it is read-only or edits files, which files it owns, and its stage (look, build or review)
- how you will check the result

Templates are in [packets.md](packets.md).

A good task is narrow and ends in something checkable: "trace how a request reaches the database", "add input validation in these three files", "write tests for the parser". A poor task is open-ended: "sort out the module", "make it work", "change whatever is needed". Two edit tasks must never own the same file.

### 3a. Results and pins

Every task, whether you or an agent does it, ends in one result. A parallel agent returns the same result in its reply.

- **PASS**: the task is done and its check passed.
- **ISSUES**: the task found defects. List every defect you can prove, not only the first, each with its proof.
- **BLOCKED**: the task could not finish. Say what it needs.

A task that measures a commit or a build names the exact commit and the method in its brief: the number of samples, what one sample is, and the order. The note records both.

Before a build task returns PASS, the builder checks its own work: the goal, the real result, a proof that can fail, the scope and the open points (`check-my-work`, if installed; one line for a small task). The answers go in the note. Do not give them to the reviewer.

## 4. Parallel mode

Only when the host gives you a way to start agents (Codex `spawn_agent`, Cursor `Task` sub-agents, Antigravity agents, or similar). Use that feature. Do not start agents through shell scripts or subprocesses you invent.

- Do the step you are blocked on yourself. Hand out only side work that can proceed at the same time.
- Two or three agents is usually enough. Ask the user before running more than six at once.
- One build round and one review round, plus the single fix round and its re-check from section 6. Anything beyond that needs the user's approval.
- Agents that only read can run freely. Agents that edit need file ownership that does not overlap.
- Keep every edit in the main checkout, except in a race (section 4a). Do not use agent types that work in their own worktree or branch (for example Cursor's `best-of-n-runner`), unless you merge their result back before the review. Otherwise the review sees an empty change.
- Tell every editing agent that other agents are changing the repo at the same time, and that it must leave changes it did not make alone and work around them. If it needs a file it does not own, it stops and reports the dependency. It does not edit that file.
- When the agents finish, run the lean check (section 5a) before the review. A fix it causes goes to the agent that owns the file, or you make it yourself once the agents have stopped.
- After starting agents, carry on with your own work. Wait only when you cannot continue without a result.
- If the host forbids spawning agents without a particular phrase, or blocks it, switch to Sequential and say so in one line.

### 4a. Race (only when the user asks for several attempts at one task)

A race cannot use file ownership, because every arm edits the same files. Give each arm its own worktree (made from `<baseline>`, so it has the user's edits) or its own output folder, the same brief, and a model named up front. Do not merge anything yet.

- Apply the selection rule from the plan. **First pass**: take the first arm whose check passes. **Rank all**: score every arm on the same check and take the best. **Best-of**: let a reviewer pick, using the real diffs.
- Apply only the winning diff against `<baseline>` to the main checkout. Do not copy whole files over the user's edits. Then review it as in section 6. Losing arms are discarded, not merged.
- If an arm drops out, carry on with the others and name the gap in the report.

## 5. Sequential mode

Work through the tasks in order: every look task, then every build task, then the review. After each task, write down what you found with proof (file paths, line numbers, command output) in `<run>/notes/<number>-<slug>.md`, or a paragraph in your reply if you cannot write files. Do not rely on a conclusion that has no proof attached.

Write each note with one of the results in section 3a. A measuring task also follows the pin rule there.

## 5a. Lean check (all modes: after the build, before the review)

Slop builds up fastest when agents write the code. When the task adds or changes code, tests or CI, run the matching read-only scanner at the baseline (section 3) and again after the build. Compare the two sets of numbers and put both in the report. A scanner given only the changed paths cannot see a copy of code that sits elsewhere, so run it on the whole repo. Do the lean check before the review, so the reviewer sees any fix it causes.

Use only skills your host lists. If one is not installed, do not install it. Say which one would help. Claude Code: `claude plugin marketplace add osouthgate/content-skills`, then `claude plugin install <name>@content-skills`. Other hosts: symlink the skill folder as the flowcode README shows.

| The change touches | Skill | Run, read-only |
| --- | --- | --- |
| production code | `subtract` | `scripts/slop_scan.py` (Python 3.9 or later) |
| tests | `test-diet` | `scripts/test_audit.py` (Python 3.9 or later) |
| workflows or CI time | `ci-optimiser` | `scripts/diff-guard.ts diff` (Node 22.18 or later). It reads the branch diff against the default branch, plus uncommitted and untracked files, and gives findings, not counts. Do not run `optimise.ts`: it writes report files into the repo. |

Run only the scanner scripts. Do not follow the skills' own steps: they make a branch, commit and delete code, and each of those is a section 8 stop-and-ask item unless the user asked for the clean-up. For `ci-optimiser`, keep only the findings that are new since the baseline run. A finding that was already there is not this task's, so note it and do not count it. Exit 4 means a finding. Exit 1 (a git error) means **not run**. For the Python scanners, exit 2 (a missing path, or no source file matched) also means **not run**, not failed. A scanner row is a place to look, not a verdict. If a row shows slop that this task added, make a small fix, then let the review read it. This fix does not use the fix round in section 6. Record the lean check like any other check: `passed`, `failed` or `not run` with the reason.

## 6. Review

Always review in Sequential and Parallel modes. This is the step that earns the whole approach.

**Make it independent.**
- With agents available, spawn a new agent for the review and start it with **no inherited conversation history**. Many hosts copy the parent's history by default (Codex `spawn_agent` does, unless you set `fork_turns` to `"none"`). Turn that off, or the reviewer will see the builders' reasoning and tend to agree with it.
- With no agents (Sequential mode), you cannot drop your own context. Reread the plan, then reread every changed file from disk as if you had not written it, and judge only what is there. For a risky change, tell the user to open a fresh session and paste the reviewer brief from [packets.md](packets.md).

**Give it the real change, and only this task's change.**
- Work out the list of files this task changed or created. For tracked files it is `git diff --name-only <baseline>`. Add the untracked files that are new since the baseline status, and any that you copied to `<run>/baseline/` and changed. A file that was dirty before the task is on the list only if the task changed it too. Do not include scratch files under `<run>`.
- Give the reviewer the original task, that file list, the baseline id and status, and the content of the change: `git diff <baseline> -- <files>` (this covers staged and unstaged edits, and leaves out what was there before), plus the full text of any new file on the list. For a file with a copy, give the diff between the copy and the file.
- If a file on the list has no diff to show, or a file that was dirty has no baseline, the review is BLOCKED, not PASS.
- Also tell the reviewer to run `git status --porcelain` and flag any file that is not on the list and not in the baseline status. It must not open secrets such as `.env` files, keys or credentials, even if they appear as untracked.
- Do not give it the builders' own summaries.

**What to ask for.** Problems ranked by severity, each with a file and line and a case where it breaks. Ask it to check for wrong behaviour, requirements that were missed, missing tests and unsafe operations. If it finds nothing, it should say so and list what it checked.

**One fix round.** In Parallel mode, pass real problems back to the builders. In Sequential mode, fix them yourself. Then have the reviewer look only at what changed. Ask the user before doing more.

## 7. Take it home

You, not the agents, are responsible for the result.

- Read every note. Compare the files agents say they changed with the actual diff.
- When agents disagree, decide from the code, the tests or the docs, not from whoever sounds more certain.
- Discard claims that come without proof. If a note lacks the commit, the method or the proof that its task named, ask for it once. After a second miss, record a **gap**. A gap is never a pass.
- Every task in the plan needs a result. A task with no result, because the agent dropped out or ran out of time, is a gap in the report. Do not fill the gap with a guess.
- Choose checks by risk. Low: read the diff and run one targeted test. Medium: targeted tests plus typecheck or lint. High: the full test suite, a build, a smoke run and the independent review.
- Record each check as `passed`, `failed`, or `not run` with the reason.

## 8. Stop and ask first

Before any of these, ask the user one clear question, and until they answer do only read-only work or local drafts:

- deleting, overwriting, renaming in bulk, or force pushing
- publishing, deploying, sending email or posting anywhere
- touching production data, credentials, secrets, billing or accounts
- repo-wide rewrites
- editing files that are not part of the task, such as `.gitignore`
- starting an unusually large or long-running set of agents

Do not create a branch, commit, push, publish or deploy unless the user asked for it.

## 9. Report

Keep it short: what was achieved, which files changed, which checks ran and their result (the lean check with its before and after numbers), which checks were not run and why, and what risk remains. Do not paste agent logs.
