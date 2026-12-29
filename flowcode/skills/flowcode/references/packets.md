# flowcode: templates

Open this from [portable.md](portable.md) when you write the plan or brief an agent. Keep every file short and drop any field that has nothing to say.

## Folder layout

Use `.workflow/flowcode/` unless the project's own instructions name a different scratch folder.

```text
.workflow/flowcode/<slug>/
  plan.md
  tasks/01-<slug>.md
  notes/01-<slug>.md
  review.md
  report.md
```

`<slug>` is lowercase with hyphens, under 64 characters. Task and note files start with a two-digit number in the order they run.

## plan.md

```text
Goal:
Done when:
Baseline: <id, and the files that were already dirty>
Mode: solo | sequential | parallel   (if not parallel, say why)
Shape: slices | race   (for a race, rule: first pass | rank all | best-of)
Risk: low | medium | high
Limits and stop-and-ask items:
Tasks:
- 01 <name>   stage: look | build | review   read-only | edits   owns: <files>
How we will check:   (add the lean check from portable.md 5a when code, tests or CI change)
```

## Task

```text
Task 01: <name>
Stage: look | build | review
Access: read-only | edits
Owns: <files or module; "none" if read-only>
Do: <one specific objective>
Start from: <paths, earlier notes>
Return: <what the answer must contain>
Pin: <exact commit and method, for a task that measures or verifies; "none" otherwise>
```

## Note

```text
Task 01 note
Result: PASS | ISSUES | BLOCKED
What was found or done (for ISSUES, every defect you can prove, not only the first):
Proof: <file:line, command output>
Files changed: <list, or none>
Commit and method used: <when the task named them>
Open risks or blockers:
```

## Brief for an agent that only reads

```text
You are working in the repo at <absolute path>. Other agents may be working in it too.

Your job:
<one specific read-only objective>

How:
- read the sources listed here, plus one nearby hop if needed
- cite file paths and line numbers
- keep findings short and back each with proof

Off limits:
- changing any file
- destructive commands
- redoing another task's work

Return: PASS, ISSUES or BLOCKED, then what you found, the proof, any risks, and what to do next. For ISSUES, list every defect you can prove, not only the first.
```

## Brief for an agent that edits

```text
Other agents are changing this repo at the same time as you. Leave changes you did not make alone, and work around them.

Repo: <absolute path>
Files you own: <files or module>

Your job:
<one specific implementation objective>

How:
- change only the files you own
- if you need a change in a file you do not own, stop and report what you need and why; do not edit it
- search for existing code before you add new code, and add no copy of it
- add or update focused tests when the area has them; a test must be able to fail, so no test without an assertion and no sleeps
- finish by listing every file you touched

Off limits:
- altering behaviour outside this task
- reformatting files you do not own
- commit, push, publish or deploy

Return: PASS, ISSUES or BLOCKED, then files changed, what you did, the checks you ran, and any risks or blockers.
```

## Brief for the reviewer

```text
You are reviewing a change you did not write.

The original request:
<paste the user's request>

Files this task changed or created: <list of paths>
Baseline: <id from portable.md section 3>
Already changed before the task: <the baseline `git status --porcelain`, or none>

Read the real changes in <absolute path>, not anyone's description of them. Run `git diff <baseline> -- <those paths>` (staged and unstaged edits since the task began) and read the full text of any new file on the list, because new files do not show in a diff. Also run `git status --porcelain` and flag any changed file that is on neither list. If a file on the list shows no change, or you cannot see its change, answer BLOCKED. Never open `.env` files, keys or credentials.

List problems from most to least serious. For each give the file and line, what is wrong, and a concrete case where it breaks. Check for wrong behaviour, missed requirements, missing tests and unsafe operations. Also check for slop the change adds: copied code, a wrapper that only forwards, a test that cannot fail or sleeps, a CI change that drops proof. Leave out other style opinions.

If you find nothing, say "no problems found" and list what you checked.
Do not change any file.
```

## report.md

```text
Achieved:
Files changed or created:
Checks: <each one: passed | failed | not run (reason)>
Lean: <subtract, test-diet, ci-optimiser: numbers before and after, or not installed and which would help>
Gaps: <tasks with no result or no proof; a gap is not a pass>
Review: <problems found, what was fixed, what was left and why>
Risk remaining:
```
