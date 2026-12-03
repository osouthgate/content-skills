# flowcode

Run a task as a staged multi-agent workflow: look, build, review. A cheap model looks, a mid-tier model builds, and the strongest model reviews the real diff.

The skill is a thin router so it costs almost nothing on Claude Code and still works elsewhere.

| Host | What happens |
| --- | --- |
| Claude Code | `SKILL.md` is all it reads, and it is one short instruction: use a dynamic workflow (haiku to look, sonnet to build, opus as the reviewer) and keep the change lean. |
| Codex, Cursor, Antigravity, others | `SKILL.md` sends the agent to `references/portable.md` (full procedure) and `references/packets.md` (templates). |

## Install

Claude Code:

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install flowcode@content-skills
```

Codex, Cursor or any host that loads `SKILL.md` folders: from the root of the `content-skills` repo, symlink the skill folder by absolute path into the host's skills folder, for example:

```bash
ln -s "$(pwd)/flowcode/skills/flowcode" ~/.codex/skills/flowcode
```

Use `~/.cursor/skills/` or `~/.agents/skills/` in place of `~/.codex/skills/` for those hosts.

## Use

```text
/flowcode migrate the billing module to the new client and keep the tests green
```

## What the portable route adds for fan-out

When several agents run at once, the plan names the shape (slices or race). A race also names its selection rule (first pass, rank all or best-of). Every task ends in PASS, ISSUES or BLOCKED. A task with no proof, or no result, is a gap, and a gap is never a pass. These rules are adapted from pstack's `swarm` (MIT). See [NOTICE.md](NOTICE.md).

## Lean check

flowcode asks the agent to state the goal, the check and how it will see the check fail before it builds, and to put them in every brief. Each builder then checks its own work before it reports (`check-my-work`, if installed). flowcode also asks the agent to keep the change lean. It runs the read-only scanners of `subtract`, `test-diet` and `ci-optimiser` before and after the build, and reports both sets of numbers. If a skill is not installed, the agent says which one would help and does not install it. It deletes nothing, makes no branch and no commit unasked. On Claude Code the one added sentence says the same, and Claude's own rules do the rest. The portable route adds the table, the order (after the build, before the review) and the stop-and-ask rules in section 5a of `references/portable.md`. For a bug fix the portable route also suggests `5-whys`, and for a new capability `promise` (a separate plugin from `osouthgate/promise`).

## What the portable route will not do

- Commit, push, publish or deploy unless you ask.
- Delete, force push or touch production data or credentials without one clear question first.
- Run more than one fix round after review without asking.

On Claude Code these come from Claude's own rules, not from this skill.

## Notes

- The skill sets `disable-model-invocation: true` (and `allow_implicit_invocation: false` for Codex), so it only runs when you call it. The `Workflow` tool is used only because you did.
