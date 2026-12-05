---
name: doc-diet
description: Walk a repo's docs one by one and make them smaller and clearer. Find weak, stale, overlapping and duplicated docs, give each fact one home, protect text that a person owns, and cut in small steps with before and after numbers. Use for "clean up the docs", "docs are a mess", "too many docs", "duplicate docs", "merge these docs", "which docs are stale", "doc audit", or "docs slop". Not for writing new docs. Not for code (use subtract). Not for tests (use test-diet). Not for the root cause of a fault (use 5-whys).
when_to_use: The user wants fewer, shorter, truer docs in a repo or a folder, with nothing important lost and a measured result. For one doc that reads badly, just edit it. For code, use subtract. For tests, use test-diet.
argument-hint: "[folder, file or branch]"
---

# Doc diet

One job: fewer, shorter, truer docs. A cut is good only if the next reader
finds the answer faster and nothing they need has gone. Fewer words alone is
not the goal.

Resolve the folder that holds this SKILL.md, following its install symlink. On
Claude Code it is `${CLAUDE_SKILL_DIR}`. On other hosts use the resolved skill
folder. Below, `SKILL` means that folder.

## Steps

1. **Set the scope and start clean.** Use the folder, file or branch the user
   names. With no name, use every Markdown doc in the repo. Run `git status`.
   If it shows uncommitted work, stop and ask the user to commit or set it
   aside. Work on a branch. Never cut on the default branch.
2. **Find the locks.** Read the repo's own rules (`AGENTS.md`, `CLAUDE.md`,
   `CONTRIBUTING.md`, the docs index) before you read any doc. Write down:
   - text that a person owns and an agent may not change (marked blocks,
     "agreed" or "signed off" sections, decision records);
   - docs that a tool reads (a map, a feature list, a schema, a generated
     file) and the check that keeps them in step;
   - the style rules (language, reading level, headings, front matter);
   - the checks that run on docs (link check, lint, a CI job), and the command
     for each;
   - what must stay out of the repo (private names, secrets, session links).
   If a rule is unclear, ask once. Do not guess about protected text.
3. **Measure first.** Run the scanner. Save the JSON as the baseline.

   ```bash
   python3 SKILL/scripts/doc_scan.py --root . [paths] --json > "$SCRATCH/doc-before.json"
   python3 SKILL/scripts/doc_scan.py --root . [paths]
   ```

   Keep `$SCRATCH` outside the repo. It reports size, repeated paragraphs,
   pairs of docs that share long runs of words, broken links, `paths` in
   backticks that do not exist, orphan docs, empty sections, to-do markers and
   very long paragraphs. It counts protected text but never offers it as a
   cut. Pass `--protect GLOB` for a whole protected doc, and `--skip-orphan
   GLOB` for docs that a tool loads by name. It needs Python 3.9 or later. It
   changes no file. Each row is a place to look, not a verdict.
4. **Make the doc map.** One row per doc: path, role, one-line purpose, owner
   or status, and the topics it is the home of. Roles are in
   [references/checklist.md](references/checklist.md). Two docs with the same
   one-line purpose are a merge candidate. A doc with no clear purpose is a
   cut candidate. Keep the map in `$SCRATCH`, not in the repo.
5. **Walk the docs, one by one.** Read each doc in full against the weakness
   list in the checklist. Record each finding as: doc and lines, weakness code,
   evidence (quote the lines), proposed action, risk, and whether the text is
   protected. A finding with no evidence is a guess. Mark it as one. Check a
   claim about code or about another doc against that code or that doc. For a
   large repo, give each reader a batch of docs (see
   [references/briefs.md](references/briefs.md)). Run readers in parallel.
6. **Settle the structure.** Group the findings by topic. For each fact that
   lives in more than one place, choose one home: the doc that its main reader
   opens first, or the doc that owns the decision. The other places link to it
   or lose the text. Decide per group: merge, cut and link, split, move, keep
   (with the reason: a different reader, or a protected copy). Check that the
   docs index lists what is left, and only that.
7. **Plan small PRs.** One PR, one kind of change, one reviewable diff.
   Order: safe first.
   1. Broken links, stale paths, to-do markers that are dead, empty sections.
   2. Repeated boilerplate: one copy stays, the rest link to it or go.
   3. Trims inside one doc: padding, history narrative, restated summaries.
   4. Merges and moves of whole docs, with every inbound link updated.
   5. Deletes of docs with no reader, after the history check.
   Say in each PR what it does not touch.
8. **Read the history before you delete.** For each doc or section you remove,
   run `git log --follow --oneline -- <file>` and read the pull request or
   commit that added it. Search the repo for its path, its title and its
   section numbers (`grep -rn`), in code, config, CI files, other docs and
   issue templates. Cite what the record says. Say what it does not answer.
   Never delete a doc that a tool loads. Never leave a stub that says "moved".
9. **Cut.** Work through the plan.
   - Keep every decision, the reason for it, every open question and every
     number that something else depends on. Move them, do not drop them.
   - Cut padding, restated summaries, history that no reader needs, and
     copies. Do not change the author's meaning or voice. Do not add new
     claims.
   - When a heading or file is renamed or removed, fix every inbound link and
     every section number that other docs cite, in the same change.
   - Never edit protected text. If a protected block is weak, wrong or
     repeated, leave it. Add the repo's own kind of note (an appended agent
     note, a comment, a question) and say so in the PR.
   - One cut, one check. After each cut, run the repo's doc checks and the
     scanner. If a check fails, fix the cut or revert it. Do not weaken a
     check.
10. **Keep a cut only if the reader is better off.** Ask three questions of
    each changed doc. Can a new reader find the answer in one place? Does
    anything now disagree with another doc? Did a fact, a decision or a reason
    go? If the answer to the third is yes, put it back. If the change did not
    help any reader, revert it.
11. **Measure again.** Run the scanner with `--compare "$SCRATCH/doc-before.json"`.
    Put the table in the PR. Report any measure that got worse, and why.

## Rules

- Change no meaning. A wrong fact you find goes in its own change, with its
  evidence. A fact that you cannot check is marked, not fixed.
- One fact, one home. A second copy is a link, not a paraphrase.
- A doc is deleted or kept. Do not leave a stub, a redirect note or a
  "deprecated" banner.
- Do not create a report doc in the repo. Findings, maps and baselines go in
  `$SCRATCH`, or in the PR text.
- Never put private names, secrets, session links or private-doc links in a
  commit or a PR. Follow the repo's own public-safety rules.
- Do not rewrite for style alone. Fix style only where the repo's style rules
  say so, and only in text that you already change.
- If a cut needs a decision that belongs to a person (which of two docs is
  right, whether a plan is dead), ask once with options, a recommendation and
  the reason. Carry on with the safe cuts while you wait.

## Report

- **Before and after:** the scanner's table.
- **Cuts:** one line per PR, with what it did and the words it removed.
- **Kept on purpose:** what the scanner or a reader flagged and you left, and
  why.
- **Protected, not touched:** blocks that look weak, and the note you added.
- **Needs a person:** each open decision, with options and a recommendation.
- **Proof:** the doc checks you ran and their result.
- **Not checked:** claims about code that you could not verify.

The weakness list, the doc roles and the cut order:
[references/checklist.md](references/checklist.md). Briefs for reader,
cutter and reviewer agents: [references/briefs.md](references/briefs.md).
