# check-my-work

Ask "am I doing this right?" before you report done. Five short questions,
each answered from evidence.

The idea behind it: an exact term and a check that can fail beat a vague word
and a green you did not look at. This skill is the short front door. It points
to a deeper skill when a question fails.

```text
/check-my-work the save button change
```

## The questions

| Question | Deeper skill |
|---|---|
| Did I understand the ask? | `exact-term` |
| Did my check run, and can it fail? | `can-it-fail` |
| Did I fix the cause, or only the symptom? | `5-whys` |
| Did I add only what is needed? | `subtract`, `test-diet` |
| Did I stay in scope? | none: list extras and what you did not check |

The skills it names are optional. If one is missing, the agent does the
question by hand and says which skill would help.

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install check-my-work@content-skills
```

### Cursor / Codex / other hosts

```bash
ln -s /path/to/content-skills/check-my-work/skills/check-my-work \
  ~/.cursor/skills/check-my-work
```
