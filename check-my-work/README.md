# check-my-work

Check your own work before you say "done". Five questions, one line of evidence
for each. It works for code, writing, research, data, config and operations.

```text
/check-my-work the save button change
```

## The questions

| Question | Deeper help |
|---|---|
| Goal: did I do what the user needs, and all of it? | `exact-term` |
| Result: did I look at it as the user will see it? | none |
| Proof: would I see the same evidence if the work was wrong? | `can-it-fail`, `5-whys` |
| Scope: did I change only what the request needs? | none |
| Open points: what did I assume or not check? | none |

Size rule: a small change needs one line. An action that cannot be undone
(send, publish, delete, deploy, merge) needs questions 1 and 4 before the
action. The skills named above are optional.

## Use it everywhere

A skill loads when a request matches it. No request arrives at the moment before
"done". Add this line to your global agent instructions (`CLAUDE.md`,
`AGENTS.md`):

> Before you report a task as done, check your work: the user's goal is met, you looked at the real result, your proof could have failed, and you changed only what was asked. Say what you assumed and did not check. Before an action that you cannot undo, stop and confirm. For a small change, one line is enough.

## With flowcode

Each builder runs the check as its last step, before it returns PASS. The
answers go in the task note. They do not go to the reviewer, who must judge
without the builders' own summary.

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
