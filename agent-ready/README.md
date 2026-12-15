# agent-ready

Make a repository **agent-ready**: a place where coding agents can reliably
ship high-quality work without a human on every attempt.

Phase 1 is a read-only audit (memory, hands-and-eyes, safe parallelism, the
rulebook, one feedback loop) fed by the last 1–2 weeks of concrete agent mistakes.
Phase 2 executes only the slices you approve, one PR each, with checks pushed up
the pyramid before prose.

```text
/agent-ready this repo
```

**Rule:** a mistake caught twice becomes a check.

Adapted from a prompt shared by [Eric Zakariasson](https://x.com/ericzakariasson/status/2132605256504955043).

## Which skill do I use?

| You want to | Use |
|---|---|
| Harden the whole repo for agents | `agent-ready` |
| Trim tests | `test-diet` |
| Prune docs | `doc-diet` |
| Less code, same behaviour | `subtract` |
| Faster CI | `ci-optimiser` |
| Check your work before "done" | `check-my-work` |
| Prove a check is real | `can-it-fail` |

## The pyramid

1. Architecture and APIs  
2. Types, lints and CI gates  
3. Agent rules and skills (judgment only)  
4. Review comments  

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install agent-ready@content-skills
```

### Cursor / Codex / other hosts

```bash
ln -s /path/to/content-skills/agent-ready/skills/agent-ready \
  ~/.cursor/skills/agent-ready
```