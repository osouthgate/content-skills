# can-it-fail

Before you report a pass, show that the check looked at something and that it
can fail.

A check that passes because it tested nothing is a *vacuous pass*. In logic, a
claim "every x in S is true" is vacuously true when S is empty. "Every test
passed" is vacuously true when zero tests ran. It is the most dangerous kind of
green.

```text
/can-it-fail pnpm test src/billing
```

## What it does

1. Counts what the check looked at, and reports the count.
2. Looks for an empty input: a glob, filter, query or loop that matched nothing.
3. Sees the check fail once, before the change or with a deliberate break.
4. Does not count a skip, a retry, an ignored exit code or a timeout as a pass.

## Which skill do I use?

| You want to | Use |
|---|---|
| Be sure a pass is real, before you report it | `can-it-fail` |
| Trim weak or bloated tests | `test-diet` |
| Find why something broke | `5-whys` |

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install can-it-fail@content-skills
```

### Cursor / Codex / other hosts

```bash
ln -s /path/to/content-skills/can-it-fail/skills/can-it-fail \
  ~/.cursor/skills/can-it-fail
```
