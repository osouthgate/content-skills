# thread-boi

A separate thread that checks the work of your other threads.

When one agent builds and also checks its own work, nobody knows if the checks
ran. thread-boi is a second pair of eyes. For each pull request it confirms that
the quality skills ran, tests their claims in its own copy, sends faults to the
builder and answers yes or no. It never edits the code.

```text
/thread-boi start
/thread-boi 42
```

## What runs when

| When | Skills |
|---|---|
| Each pull request | `check-my-work`, `can-it-fail`, and short checks from `doc-diet` and `test-diet` |
| A rule or promise with a vague word | `exact-term` |
| A fault that comes back | `5-whys` |
| After 4 or 5 merges, report only | `agent-ready`, and the scans of `doc-diet`, `test-diet`, `subtract` and `code-optimiser` |
| When CI runs and is slow, or a PR changes it | `ci-optimiser` |

## If a skill is not installed

1. It offers to install the missing skills, and installs only after you say yes.
2. If you say no, it reads the skill from this repository and follows it.
3. With no network, it uses a short built-in version and says so.

## What it runs

It runs code only from builders that you name, in a container or a cloud session
that it can throw away. It only reads all other pull requests. It has no lock on
the merge: builders wait for its answer only if you agree to that.

## When it stops

Before the first check it asks you for a stop line: a list of exact faults that do
not block a merge. After 3 rounds with a blocking fault on one pull request, it stops
and asks you.

## Cost

Each merge waits for an independent test run, so merges are slower. Use it when
an agent merges its own work. For one small change, `check-my-work` is enough.

## Install

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install thread-boi@content-skills
```

Cursor, Codex and other hosts:

```bash
ln -s /path/to/content-skills/thread-boi/skills/thread-boi ~/.cursor/skills/thread-boi
```
