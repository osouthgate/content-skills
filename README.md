# Content Skills

Reusable content workflow plugins for Claude Code and Codex.

## Marketplace

This repo exposes a Claude-compatible marketplace at:

```text
.claude-plugin/marketplace.json
```

Install from Claude Code:

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install youtube-transcript@content-skills
claude plugin install podcast-transcript@content-skills
claude plugin install supergoal@content-skills
claude plugin install autonomous-run@content-skills
claude plugin install handoff-to-agent@content-skills
claude plugin install work-with-grokbot@content-skills
claude plugin install worktree-cleanup@content-skills
claude plugin install disk-cleanup@content-skills
claude plugin install ci-optimiser@content-skills
claude plugin install 5-whys@content-skills
claude plugin install flowcode@content-skills
claude plugin install subtract@content-skills
claude plugin install test-diet@content-skills
claude plugin install doc-diet@content-skills
claude plugin install can-it-fail@content-skills
claude plugin install exact-term@content-skills
claude plugin install check-my-work@content-skills
claude plugin install agent-ready@content-skills
claude plugin install code-optimiser@content-skills
claude plugin install ratchet-loop@content-skills
claude plugin install fishing@content-skills
```

**Promise** has moved to its own repository, [osouthgate/promise](https://github.com/osouthgate/promise). It is no longer in this marketplace. Install it from there:

```bash
claude plugin marketplace add osouthgate/promise
claude plugin install promise@promise
```

Codex and Cursor: see [its README](https://github.com/osouthgate/promise#codex-cursor-and-other-agents).

`handoff-to-agent` and `work-with-grokbot` work on Claude, Cursor, and Codex — install via the marketplace on Claude, or symlink each plugin's `skills/<name>` folder into `~/.cursor/skills/`, `~/.codex/skills/`, or `~/.agents/skills/` (see [handoff-to-agent README](handoff-to-agent/README.md) and [work-with-grokbot README](work-with-grokbot/README.md)). The other plugins are written primarily for Claude Code.

## Plugins

- `youtube-transcript` - Extract YouTube captions/transcripts, summarize transcript files, make frame notes for slides, diagrams and demos, and fall back to OpenAI audio transcription when captions are unavailable.
- `podcast-transcript` - Extract podcast transcripts from Spotify episode links, Apple Podcasts episode links, public RSS feeds, direct transcript/audio URLs, and local media; save clean Markdown and metadata, with optional summaries. Spotify is used only as an episode identifier — audio always comes from the publisher's public RSS feed, never Spotify's stream.
- `supergoal` - Plan and autonomously build a software task end-to-end under a single `/goal`, with retry, fix-spec recovery, per-phase memory writeback, and a final audit. Capability-aware: on Claude Code it fans independent phases out to parallel subagents and self-verifies end-to-end against any web/mobile/service surface; on Codex it runs the same plan sequentially. Cross-platform (PowerShell + POSIX helpers). Adapted for Windows from [supergoal](https://github.com/robzilla1738/supergoal) by Robert Courson (MIT; see `supergoal/NOTICE.md`).
- `autonomous-run` - Set the operating posture for a long unattended run on Claude Code: auto permissions, dynamic-workflow subagent fan-out, `/goal` or `/loop` persistence, cloud execution, and end-to-end self-verification. Detects which levers are available and hands off cleanly. Pairs with `supergoal` (which owns planning + phase execution); `autonomous-run` owns whether the session can run for hours without a human.
- `handoff-to-agent` - Hand a session to another agent harness (`cursor`/`agent`, `claude`, `codex`, `agy`). Writes a self-contained handoff doc, prints a paste-ready first-move prompt, then asks before spawning the target in Herdr. See [`handoff-to-agent/README.md`](handoff-to-agent/README.md).
- `work-with-grokbot` - Hand a task to your Grok Bot assistant (default `claudey`) via a routine webhook; the bot writes a Markdown report to `~/.claude/grokbot-inbox/<bot>/<id>.md` on this machine (plus Grok Bot app chat). Includes `send.sh` and `inbox.sh`. Webhook URL and secret live under `~/.config/grokbot/`. See [`work-with-grokbot/README.md`](work-with-grokbot/README.md).
- `worktree-cleanup` - Review Git worktree sizes and integration evidence, then remove a reviewed selection. Also carries lifecycle prevention (one parent for new checkouts, end-of-task teardown, weekly report cadence). Keeps branches, unfinished work, protected ignored files and locked checkouts. Script and skill work on Claude, Codex and Cursor. See [`worktree-cleanup/README.md`](worktree-cleanup/README.md).
- `disk-cleanup` - Review disk and Docker usage; prepare approved clean-up plans for build cache, individual stopped containers/unused images and download caches. Docker volumes and saved application data remain protected. Script and skill work on Claude, Codex and Cursor. See [`disk-cleanup/README.md`](disk-cleanup/README.md).
- `ci-optimiser` - Measure GitHub Actions time with a run ledger (commit, PR, wall, queue, job and step times), find the biggest cost and the commit where a job changed speed, scan workflows for slow patterns, and make CI faster one measured change at a time. Never drops required checks, tests or security scans. Node 22.18+, no packages. See [`ci-optimiser/README.md`](ci-optimiser/README.md).
- `5-whys` - Trace a problem to a root cause with Five Whys: an evidenced cause chain, a removal test that separates a root cause from a contributing factor, and countermeasures aimed at recurrence. English only. A short technique, not a full safety investigation. Adapted from [awesome-skills/5-whys-skill](https://github.com/awesome-skills/5-whys-skill). See [`5-whys/README.md`](5-whys/README.md).
- `flowcode` - Run a task as a staged multi-agent workflow: look, build, review. A thin router: on Claude Code it is one instruction (a dynamic workflow, haiku to look, sonnet to build, opus as the reviewer); on Codex, Cursor and other hosts it reads fuller step-by-step instructions. See [`flowcode/README.md`](flowcode/README.md).
- `subtract` - Make a code base smaller and simpler with the same behaviour. A scanner finds duplicate windows, large files, repeated names and forwarding wrappers, and a function walk lists every function with its uses and its copies. The skill reads the git history before each deletion, pins behaviour, cuts in a set order, and keeps a cut only if reading gets easier. Not a root-cause skill: for a fault, use `5-whys`. Ideas adapted from [pstack](https://github.com/cursor/plugins/tree/main/pstack) by Lauren Tan (MIT; see `subtract/NOTICE.md`). See [`subtract/README.md`](subtract/README.md).
- `test-diet` - Trim a test suite without losing protection. An audit finds tests with no assertion, skipped tests, sleeps, mock-heavy tests, same-shape tests and repeated helpers. The skill judges each weak test with two edits (break the behaviour, change the internals) and asks for an account of every deletion. For CI time, use `ci-optimiser`. Adapted from [pstack](https://github.com/cursor/plugins/tree/main/pstack) by Lauren Tan (MIT; see `test-diet/NOTICE.md`). See [`test-diet/README.md`](test-diet/README.md).
- `doc-diet` - Walk a repo's docs one by one and make them smaller and clearer. A scanner finds repeated paragraphs, docs that share long runs of text, broken links and missing paths, orphan docs, empty sections and to-do markers, and counts protected text without offering it as a cut. The skill reads the repo's rules first, maps what each doc is for, reviews every doc against a weakness list, gives each fact one home, and cuts in small PRs with before and after numbers. Not for code (use `subtract`) or tests (use `test-diet`). Original skill (see [`doc-diet/README.md`](doc-diet/README.md)).
- `can-it-fail` - Before you report a pass, show that the check looked at something and that it can fail. Counts what ran, looks for empty inputs (zero tests, empty glob, empty loop), and sees the check fail once. Catches the vacuous pass: a green that tested nothing. See [`can-it-fail/README.md`](can-it-fail/README.md).
- `exact-term` - Turn a vague quality word ("snappy", "safe to retry", "never hangs") into one exact, named term and a check that can fail. A short table of seven terms with exact meanings, from idempotent and liveness to linearizability and perceived latency. See [`exact-term/README.md`](exact-term/README.md).
- `check-my-work` - Check your own work before you say done. Five questions, one line of evidence each: goal, real result, proof that can fail, scope and open points. Works for code, writing, research and operations. Points to `exact-term`, `can-it-fail` and `5-whys` when an answer is no. Includes a line for your global agent instructions. See [`check-my-work/README.md`](check-my-work/README.md).
- `agent-ready` - Make a repository agent-ready: a grounded Phase 1 audit (memory, hands-and-eyes, safe parallelism, the rulebook, one feedback loop) fed by recent agent mistakes, then Phase 2 slices that push guidance up the pyramid into architecture, lints and CI before prose. Rule: a mistake caught twice becomes a check. Adapted from a prompt shared by Eric Zakariasson. See [`agent-ready/README.md`](agent-ready/README.md).
- `code-optimiser` - Make code faster, correctly cached and safer, by measurement. A scanner finds database calls in loops, unbounded caches, caches with no user in the key, and OWASP Top 10:2025 signals. The skill takes a baseline, confirms each finding by reading the code, fixes one at a time with a test or a number, and measures again. For CI time use `ci-optimiser`; for less code use `subtract`; for tests use `test-diet`. Original skill, first outline credited to [claude-code-ultimate-guide](https://github.com/FlorianBruniaux/claude-code-ultimate-guide) (CC BY-SA 4.0, nothing copied; see `code-optimiser/NOTICE.md`). See [`code-optimiser/README.md`](code-optimiser/README.md).
- `ratchet-loop` - Improve one target against one number, with no person in the loop. Each round makes one hypothesis and one commit, runs a fixed eval, and keeps the commit only if the metric gets strictly better; if not, git resets it. A locked grader (SHA-256 hash), held-out cases, a tab-separated results log and stop rules (round cap, 8 discards in a row, hash mismatch). Reports overfitting plainly. With no metric yet, use `exact-term` and `can-it-fail` first; for finding what to change by hand, use `code-optimiser`. Idea from [karpathy/autoresearch](https://github.com/karpathy/autoresearch) (MIT; see `ratchet-loop/NOTICE.md`). See [`ratchet-loop/README.md`](ratchet-loop/README.md).
- `fishing` - Plan and write outreach as fishing: pick the water (who and the real trigger), bait the hook (a short, true, relevant opener), set the hook (discovery questions), reel in (fit and objections) and land the catch (a clear ask, follow-ups, a polite close). For sales, cold email, LinkedIn openers and recruiter outreach. See [`fishing/README.md`](fishing/README.md).

For why the same disk growth returns, start at [`STORAGE_OPTIMIZATION.md`](STORAGE_OPTIMIZATION.md). Each installed skill carries its own prevention note.

Each plugin owns one canonical skill folder under `skills/<skill-name>/`. Standalone CLI launchers should call into that skill resource folder rather than copy the implementation.

## License

MIT — see [LICENSE](./LICENSE). `supergoal` carries an additional notice in `supergoal/NOTICE.md`. `flowcode`, `subtract`, `test-diet` and `5-whys` carry notices for the MIT work they adapt. `code-optimiser` carries a notice for the CC BY-SA 4.0 work that inspired it (nothing copied). `ratchet-loop` carries a notice for the MIT idea it builds on (nothing copied).
