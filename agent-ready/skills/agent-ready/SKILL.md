---
name: agent-ready
description: Audit whether coding agents can find, run and verify a change from plain words. Check tool availability, agent instructions, code boundaries, safe parallel work and CI feedback. Use for repository readiness, agent visibility or recurring agent mistakes. Start read-only and implement only approved changes.
when_to_use: The user wants the whole repository easier for agents to work in, with checks pushed up the pyramid before prose. Default to Phase 1 only; run Phase 2 only after the user names approved slices.
argument-hint: "[repo path; optional: recent mistake summary]"
---

# Agent ready

One job: make a repository a place where coding agents can reliably ship
high-quality work without a human babysitting every attempt. Push recurring
guidance up the **inverted pyramid of constraints** (strong at the base, weak at
the top):

1. **Architecture and APIs** — boundaries, public surfaces, invariants agents
   must not break.
2. **Types, lints and CI gates** — mechanical checks that fail before merge.
3. **Agent rules and skills** — prose only for judgment the checks cannot hold.
4. **Review comments** — the thinnest layer; patterns here should move down over
   time.

**Rule:** a mistake caught twice becomes a check. Promote it to level 2 (or 1 if
it is structural), then shrink the prose that repeated it to a pointer.

## Modes

- **Phase 1 (default):** read-only audit. Cite real paths, counts and examples.
  End with a short prioritized task list. Recommend one slice. **Stop** and wait
  for the user to pick slices. Do not change the repo.
- **Phase 2:** execute only the slices the user approved. One small PR per slice.

Before Phase 1, gather **recent agent mistakes** from the last 1–2 weeks:
reverts, fixup commits, review must-fix themes and recurring CI failure classes.
The user may paste a summary; otherwise search git history, merged PRs and
CI logs. This is the highest-signal input. Feed it into every section below.
When a source is inaccessible, say so and continue with the examples you have.

**Repeat audit:** read the last report first. Compare its measures with the new ones,
such as the size of the largest file. A finding that was open in the last report needs a
decision now: propose a tracked issue with an owner (reuse an existing one), or
recommend closing it with evidence. Record any decision still needed; do not
close or create issues in this read-only phase. Repeat the cold-start timing on
the first audit, if the last one was blocked/unverified, if the map, layout,
install or start commands, dependencies, tooling or environment changed, or at
each fourth audit (record the index in the report). Otherwise cite the last
verified result, date and revision
as historical, not a current timed run. Still check current tool availability
and recent mistakes each time. If the prior report or audit count is unavailable,
do a fresh cold start.

## Phase 1 — Grounded audit

Work on a clean view of the repo (`git status` clean, or note what is dirty).
Write findings in `<scratch>` outside the repo if you need working notes. Never
put private agent session links, secrets, hostnames or personal data in reports,
PRs or commits. Strip platform auto-added PR footers from anything you publish.

### 1. Codebase as memory

- Count suppressions and escape hatches: `eslint-disable`, `typecheck-ignore`,
  `@ts-expect-error` with no ticket, `pragma`, broad `except`, `TODO(agent)`.
- Name **viral anti-patterns**: one bad example copied in many files; cite the
  earliest file in `git log` if you can.
- Trace **recent mistakes** (from the 1–2 week feed) to a root example in the
  tree: file, line, and why the next agent will repeat it.
- List **foundational cleanups** that shrink what an agent must remember (one
  module boundary, one public API, one config source of truth).

### 2. Hands and eyes

- Where can an agent **not** run the software or **not** see the result (missing
  scripts, no dev server, no fixture, heavy manual steps, UI with no driver)?
- When a fresh cold-start timing is due (see Repeat audit), pick a recurring
  fault or a frequently changed feature. In a fresh session or
  on first navigation, start from plain words without file or test names.
  Time two milestones from that point. Find the owning file by following the
  entry point, then exercise the behaviour. Cite any misleading map entry, also
  two entries for one file, and a comment that calls the fault intended: the next
  agent believes it and stops.
  Use an existing check or an authorised scratch test outside the checkout.
  Record the command, both times and the observed result, or what blocked each.
  For a fault, count only a failure at the expected assertion as a reproduction.
  If it already works, say so. Never change the checkout to force a failure.
- For the tools and skills on that path, compare what the repo **documents**,
  what config **enables**, what this session **exposes** and what a safe probe
  **proved**. Use **missing** when a check establishes absence, **cannot tell**
  when the evidence or inventory is inaccessible, and **available, unverified**
  when the capability is present but unexercised. Cite the source for each.
  Report gaps before proposing an install, config change or substitute.

### 3. Safe parallelism

- Isolated environments: worktrees, containers, env files, conflicting ports or
  shared databases.
- Dependency setup and boot time from a fresh checkout when a cold start is due.
  Record these separately from the time to find and test the behaviour; otherwise
  cite the last verified timings and their revision.
- **Flaky tests** and race-prone checks; tie them to CI job names when known.

### 4. Prune the rulebook

- Map each agent-instruction file (`AGENTS.md`, `CLAUDE.md`, `.cursor/rules`,
  `skills/`, `CONTRIBUTING.md` agent sections, etc.): path, size, what it tries
  to enforce.
- For each **mechanical** rule (format, import order, forbidden API, required
  test command), say whether a lint or CI job already enforces it. If not,
  propose promoting it to level 2.
- Keep prose for **judgment only** (trade-offs, product taste, when to ask).
- Propose **1–3 ablation tests**: remove or violate one rule and show the check
  fails. Route proof that a check can fail to `can-it-fail`.

### 5. One small high-trust feedback loop

- Name one loop that is already short: edit → local check → CI → merge.
- Say what breaks it (slow CI, missing required check, review without CI at
  head). If the **CI provider cannot run** (budget, quota, disabled workflow),
  report that as a **blocker**. Local runs are evidence for review, not a
  substitute for the merge gate.

## Phase 1 — Report template

```markdown
## Recent mistakes (1–2 weeks)
- [theme]: [evidence: revert/PR/CI class], traced to [path:line]

## 1. Codebase as memory
- Suppressions: [counts by kind, top paths]
- Viral pattern: [name] — root [path], [N] copies
- Foundational cleanup: …

## 2. Hands and eyes
- Cold-start request: [plain words]
- Owning file: [path and entry point, elapsed time or blocker]
- Regression: [command, expected failure, observed assertion, elapsed time or blocker]
- Tool or skill: [documented | enabled | available | verified, with evidence]

## 3. Safe parallelism
- …

## 4. Prune the rulebook
| File | Lines | Mechanical → lint/CI? | Judgment only |
| …

## 5. Feedback loop
- …
- CI blocker (if any): …

## Prioritized slices (top 3–5)
| # | Task | Pyramid level | Evidence when done | Size | Leverage /10 |
| 1 | … | 2 | e.g. lint job X fails on violation Y | M | 8 |
…

**Recommended:** #N because …

**Stopped for your pick.** Name the slice numbers for Phase 2.
```

## Phase 2 — Execute approved slices only

Run only what the user approved. For each slice:

1. **State the evidence artifact** before the fix (command output, count, link to
   failing job class — no private URLs).
2. **Prefer mechanical checks over prose.** When you add a lint or CI gate, fix
   every existing violation and enforce it in CI with **no suppression dodges**.
   Shrink replaced prose to a one-line pointer to the check.
3. **Cold-start test** any new tooling from a fresh checkout (or document why that
   is impossible here).
4. **One small PR per slice.** Title and body: no session links, secrets or
   auto-added agent footers.
5. **Review by an independent reviewer**, not the author, before merge.
6. **Merge only when CI is green at the exact reviewed head.** If CI cannot run,
   stop and report the blocker; do not merge on local-only evidence.

Before you report Phase 2 done for a slice, run `check-my-work`. When you add
or tighten a check, run `can-it-fail` on it.

## Route to siblings

| You want to | Use |
|---|---|
| Prove a new check can fail | `can-it-fail` |
| Cut weak or bloated tests | `test-diet` |
| Prune agent-facing docs | `doc-diet` |
| Delete code with same behaviour | `subtract` |
| Faster CI | `ci-optimiser` |
| Root cause of one fault | `5-whys` |
| Self-check before you say done | `check-my-work` |
