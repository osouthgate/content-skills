# capability-map

A very light map of what your product promises.

- The map is your `.feature` files. One `Rule` line is one capability. Examples are optional.
- Write rules only for what matters. All other work has only tests.
- Each agreed rule has proof: a test command that passed, or a dated report.
- An SLA is a rule with a number, a source line and a proof date.
- One check fails on missing proof, stale proof, replaced proof, and new, changed or removed rules.
- `@draft` marks a rule that is not agreed. `@planned` marks one that is agreed but not built.

There are no other documents. It says what must be true. It does not say how to
design or build, so use it next to whatever skills you use for that.

```text
/capability-map add a rule: search answers in under 2 seconds (RFP 5.2)
```

```bash
python3 scripts/capmap.py list search
python3 scripts/capmap.py prove search.find -- pytest tests/test_search.py::test_find
python3 scripts/capmap.py prove search.speed --file reports/load-test.md
python3 scripts/capmap.py check --base origin/main
```

`check` runs each proof command again. `list` prints 10 rules and a count of the rest
(`--all` prints each one). `list` and `check` take `--json`.

Python 3.9 or newer. No packages.

## Limits

- The check guards the words of a rule and its proof command or report. It does not
  guard the test code. A weaker test still passes. Read test changes in review.
- A passing command proves only what the test checks. `prove` and `check` refuse `true`,
  `echo` and `-c pass`, and output that says that no test ran. A stored proof must
  contain exactly one of a command or a report, even with `check --cached`.
  A test tool that is silent about it still passes. See the test fail first.
- If your agents use your own GitHub login, you cannot approve your own pull
  request. `assets/ci.yml` shows labels instead. A label is for one exact change, but
  an agent with that login can add it too. So it is a record, not a lock.
- A `--file` report is checked for presence, age and edits. An `@sla` report
  must hold a digit, but nothing judges the value.
- `--approved` and `--approve` are ordinary flags. The lock is in CI: a review by the owner,
  from an account that agents do not use. See `skills/capability-map/assets/ci.yml`.
  A pull request can edit the workflow, so keep the workflow under owner review.
- `check --cached` skips the commands, so a code change does not fail it.
- `check` runs the commands in `proof.json`. Treat it like running the tests
  of that branch. With `--base`, no command runs while a change still needs the owner.
  An approval says that the change is wanted. It does not make the code of that branch safe to run.

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install capability-map@content-skills
```

### Cursor / Codex / other hosts

```bash
ln -s /path/to/content-skills/capability-map/skills/capability-map \
  ~/.cursor/skills/capability-map
```
