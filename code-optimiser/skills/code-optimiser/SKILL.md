---
name: code-optimiser
description: Find and fix slow, badly cached and insecure code, by measurement. A scanner finds database calls in loops, unbounded caches, caches with no user in the key, and OWASP Top 10:2025 signals. The skill then ranks each finding, proves it with a test or a number, fixes one at a time, and measures again. Use for "optimise this code", "why is this code slow", "add caching to this code", "N+1", "OWASP check of this folder", "harden this app". Not for CI run time or CI caches (use ci-optimiser). Not for a slow test suite (test-diet trims tests; ci-optimiser times CI). Not for removing code (use subtract). Not for the root cause of one fault (use 5-whys). Not for a review of one diff (use security-review or code-review).
when_to_use: The user wants a code area faster, cheaper to run, cached correctly or checked against the OWASP Top 10, with the same behaviour. For a review of one diff for bugs, use the built-in code-review or security-review skill. For slow CI, use ci-optimiser. For less code, use subtract. For fewer tests, use test-diet. For LLM prompt caching, use the claude-api skill.
argument-hint: "[folder, file or branch] [--only perf|cache|security]"
---

# Code optimiser

One job: make a code area faster, correctly cached and harder to attack, with
the same behaviour, and prove each change with a number or a test.

Three lenses, always in this order:

1. **Security.** A fix here can change the design, so it comes first.
2. **Cost of work.** Algorithms, queries, indexes, I/O and memory.
3. **Caching.** Last. A cache adds a freshness rule and a leak risk. Use one
   only when the cheaper fix is not enough.

Security is never traded for speed. If a speed change weakens a security
check, drop the speed change.

Resolve the folder that holds this SKILL.md, following its install symlink. On
Claude Code it is `${CLAUDE_SKILL_DIR}`. On other hosts use the resolved skill
folder. Below, `SKILL` means that folder.

## Which skill do I use?

| You want to | Use |
|---|---|
| Faster, better cached or safer code | `code-optimiser` (this skill) |
| Less code, less duplication, same behaviour | `subtract` |
| Fewer or steadier tests | `test-diet` |
| Faster CI, CI caches, CI cost | `ci-optimiser` |
| The root cause of one fault or incident | `5-whys` |
| A run of the work as staged agents (look, build, review) | `flowcode` |
| Bugs or security in one diff | built-in `code-review` or `security-review` |
| Prompt caching for Claude API calls | `claude-api` |

Where another skill owns a topic, link to it. Do not repeat its method here.
Workflow files: this skill checks their *security* (pinned actions, script
injection, `pull_request_target`). `ci-optimiser` owns their *speed*.

## Steps

1. **Set the scope and start clean.** Use the folder or file the user names.
   With no name, use the whole repository, or ask which part matters most. If
   the user names a branch or a diff, they want a review of that diff: stop
   and use the built-in `security-review` or `code-review` skill. (To scan
   only the files of a branch, pass them as paths:
   `git diff --name-only $(git merge-base origin/HEAD HEAD)..HEAD`.) Run
   `git status`. If it shows uncommitted work, stop and ask the user to commit
   or set it aside. Before the first commit, make two branches from the
   default branch: one for security fixes and one for speed and caching
   changes (step 9). Never change the default branch. Read the project's own rules and targets first (for example
   `AGENTS.md`, `docs/`, any speed or security policy). A written target
   beats a guess.
2. **Take a baseline.** (With `--only security`, skip the timing baseline and
   keep the scanner counts. The lens order still holds.) A claim of "faster" needs a number from before. Pick
   the cheapest measure that fits the area, and record it:
   - request or job time (p50 and p95), from a timing script or the test suite;
   - **query count** per operation (wrap the database handle with a counter);
   - `EXPLAIN` or `EXPLAIN QUERY PLAN` for each query you may change;
   - memory after a run of the work (heap size, resident size);
   - bundle size, for front-end code.

   If you cannot measure the area, say "unmeasured" in the report. Rank by
   reasoning and mark each finding as low confidence. How to measure per
   stack: [references/performance.md](references/performance.md).
3. **Scan.** Run the scanner. Keep its counts.

   ```bash
   python3 SKILL/scripts/opt_scan.py --root . [paths]
   python3 SKILL/scripts/opt_scan.py --root . --only security --per-rule 50
   ```

   It reports signals in three groups (`perf`, `cache`, `security`). Each
   security signal carries its OWASP Top 10:2025 id. It needs Python 3.9 or
   later. It reads files, runs nothing and prints no matched text, so a hit
   on a secret does not leak it. It leaves test files out (pass
   `--include-tests` to scan them). `--only` filters before it counts, so the
   counts match the rows. It exits with 2 when the root or a path does not
   exist, or when it finds no source files. Zero signals is exit 0. **A signal is a place to look,
   not a verdict.** The scanner matches text. It does not follow data.
4. **Check what the scanner cannot see.** Work through the OWASP checklist in
   [references/owasp.md](references/owasp.md). Some of it needs the real
   system and the network: run the dependency audit (`npm audit`,
   `pnpm audit`, `pip-audit`, `osv-scanner`) and a secret scan (`gitleaks detect --redact --no-banner`:
   the `--redact` flag keeps the secret out of the output) when they are
   installed and the network is allowed. Never run `audit fix`. Upgrade one
   package per commit, and run the checks after each. Say which tools you
   could not run.
5. **Confirm each finding by reading the code.** For each signal, open the
   file. Answer three questions:
   - Is it real? (A match in a comment, a test helper or a one-off script is
     not.)
   - Who can reach it? (Anyone on the internet, a signed-in user, only the
     owner, only a developer.)
   - What does it cost or risk? (Time, memory, data exposed, damage done.)

   Drop the false positives. Keep a short list of what you dropped and why.
6. **Rank.** Security first, ranked by reach and damage. Then performance,
   ranked by *how often the code runs times how much it costs*. Hot paths
   only. A slow function that runs once a day is not a finding.
7. **Stop here if the user asked only for a check.** A request for a "review",
   an "OWASP check" or a "report" ends with the report. Fix only after the
   user says yes. In a public repository, a failing test or a pull request
   that shows an unpatched hole tells attackers where it is: tell the owner
   in private first (a security advisory), and open the pull request only
   when they agree.
8. **Prove, then fix, one finding at a time.**
   - Security: write a test that sends the bad input and fails today. Use a
     temporary folder and a throwaway database. For SSRF, point at a local fake
     server, never at a real internal or cloud metadata address. Fix the code.
     The test passes. Keep the test.
   - Performance: show the number before (time, query count, plan). Fix the
     code. Show the number after. A change that does not move the number is
     reverted.
   - Caching: follow the rules in
     [references/caching.md](references/caching.md). Every new cache ships
     with a stale-read test and a cross-user test.
   - One finding, one commit. Run the project's own checks after each one.
     Never mix a refactor into a fix. For code that is only slop, use
     `subtract`.
9. **Split the pull requests.** Security fixes go in their own pull request,
   apart from speed changes, so a reviewer can read them with the right
   mind-set. Keep each pull request small. If another thread works in the
   same repository, fetch and rebase before each push.
10. **Measure again and report.** Run the baseline measures again. Run the
   scanner again and compare the counts.

## Rules

- Change no behaviour, except to close a hole or fix a measured fault. A bug
  that you find while optimising goes in its own change.
- Measure before and after. No number, no claim.
- Do not optimise code that is not hot. Clear and slow beats fast and
  unreadable, until a number says otherwise.
- Do not add a cache to hide a missing index or an N+1. Fix the query first.
- A cache key holds every input that changes the answer: the caller, the
  tenant, the permissions, the locale, the version of the source data. A key
  with no caller part is a data leak waiting to happen (OWASP A01).
- Never print, log or commit a secret that you find. Name the file and line,
  say it must be rotated, and stop there. In a repository that may become
  public, rewriting history is the owner's decision.
- Never weaken or delete a test to make a change pass.
- Validate input where it enters the system. Do not scatter checks inside.
- Do not turn a security check off, or widen it, to gain speed.
- Do not run a load test, a scan or a probe against a system you do not own.
  Test a local copy or a staging copy.
- Do not call a paid or external service from a test. Use a fake.

## Report

Write the report in short sentences. Use these headings.

- **Baseline and result:** the measures from step 2, before and after. Scanner
  counts before and after.
- **Security findings:** one row each. Columns: id, OWASP id, place, who can
  reach it, evidence (test, read, scanner only), fix, status.
- **Performance findings:** one row each. Columns: place, how often it runs,
  before, after, fix, status.
- **Caching:** each cache added or changed. Its key, its bound, its freshness
  rule, its tests.
- **Dropped:** signals you checked and dropped, with the reason.
- **Not checked:** what you could not see (design, live data, the network,
  tools you did not have). Do not leave this out.
- **Follow-ups:** work for other skills (for example, slop for `subtract`,
  CI time for `ci-optimiser`).

References:
[performance](references/performance.md),
[caching](references/caching.md),
[OWASP Top 10:2025](references/owasp.md).
