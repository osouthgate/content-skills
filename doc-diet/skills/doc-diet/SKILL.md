---
name: doc-diet
description: Audit repository documentation for stale instructions, duplication and unclear ownership. Check prerequisites, limits and control names against the product. Trim docs in measured steps while protecting decisions. Use for documentation audits, accuracy checks and clean-ups. For a single copy edit, edit the text directly.
when_to_use: The user wants fewer, shorter, truer docs in a repo or a folder, with nothing important lost and a measured result. For one doc that reads badly, just edit it. For code, use subtract. For tests, use test-diet.
argument-hint: "[folder or file]"
---

# Doc diet

One job: fewer, shorter, truer docs. A cut is good only if the next reader
finds the answer faster and nothing they need has gone. Fewer words alone is
not the goal.

Resolve the folder that holds this SKILL.md, following its install symlink. On
Claude Code it is `${CLAUDE_SKILL_DIR}`. On other hosts use the resolved skill
folder. Below, `SKILL` means that folder.

## Steps

1. **Set the scope and start clean.** Use the folder or file the user names.
   With no name, use every Markdown doc in the repo. Run `git status`. If it
   shows uncommitted work, stop and ask the user to commit or set it aside.
   Work on a branch. Never cut on the default branch. Make a scratch folder
   outside the repo (`mktemp -d`). Below, `<scratch>` stands for its full path.
   Write the real path in every command.
   Shell variables do not last from one command to the next. Findings, maps
   and baselines go in the scratch folder, never in the repo.
2. **Find the text you must not change.** Read the repo's own rules
   (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, the docs index) before you
   read any doc. Write down:
   - text that a person owns and an agent may not change. Find the marker
     the repo uses (for example an italic line `*(human)*` under a heading).
     Pass its pattern with `--protect-marker`. Pass whole protected docs with
     `--protect GLOB`;
   - docs that a tool reads or makes (a map, a feature list, a schema, a
     generated file, a template) and the check that keeps them in step. Pass
     them with `--exclude GLOB`, or `--skip-orphan GLOB` if they only load by
     name;
   - the style rules (language, reading level, headings, front matter);
   - the checks that run on docs (link check, lint, a CI job), with the
     command for each;
   - the public-safety rules, and the exact command or pattern that checks
     them. They cover the diff, every commit message and every PR body. Some
     tools add a session link or a trailer to both by default;
   - who else cites these doc paths (other repos, issues, PRs, tickets).
   If a rule is unclear, ask once. Do not guess about protected text.
3. **Measure first.** Run the scanner with fixed flags. Use the same flags in
   every later run, or `--compare` refuses. Save the JSON as the baseline.

   ```bash
   python3 SKILL/scripts/doc_scan.py --root . [paths] [flags] --json > <scratch>/doc-before.json
   python3 SKILL/scripts/doc_scan.py --root . [paths] [flags]
   ```

   It reports size, repeated paragraphs, pairs of docs that share long runs
   of words, broken links, `paths` in backticks that do not exist, orphan
   docs, empty sections, to-do markers and very long blocks. It counts
   protected text but never offers it as a cut or a weak spot. Text that many
   docs share is listed as template text, not as a cut. It needs Python 3.9
   or later. It changes no file. A clean scan checks structure only.
4. **Make a draft doc map and the reader batches.** The JSON has each doc's
   title, outline and status. Write one row per doc: path, role, one-line
   purpose. Roles are in [references/checklist.md](references/checklist.md).
   Then run `--batches 15000`. It groups docs by about 15,000 words and 6 docs
   at most, keeps a doc over 20,000 words alone, and keeps overlapping pairs
   together. Save the batch list in the scratch folder.
5. **Walk the docs, one by one.** Give each batch to one reader (see
   [references/briefs.md](references/briefs.md)). Run readers in parallel. A
   reader reads every doc in its batch in full against the weakness list. It
   writes one findings file per batch in the scratch folder: one entry per doc
   and, for each finding, the doc and lines, the weakness code, a quote as
   evidence, the proposed action, the risk, and whether the lines are
   protected. Use the [instruction check](references/checklist.md#check-that-the-instructions-work)
   even when the scanner found nothing. Before you go on, match the entries to
   the scanner's doc paths and check that each has an instruction check or a
   reason it needs none. Return incomplete entries to their reader. Use a
   mid-size model or better for readers.
6. **Settle the structure.** Collate the topic lines from all batches. One
   reader cannot see a topic that two batches both cover. Group the findings
   by topic. For each fact that lives in more than one place, choose one home:
   the doc that its main reader opens first, or the doc that owns the
   decision. For each group, decide one of these:
   - merge the docs into the home doc;
   - cut the copies and link to the home;
   - split the doc, by moving text out, without new claims;
   - move the doc;
   - keep it, and write down why (a different reader, or a protected copy).
   Check that the docs index lists what is left, and only that.
7. **Write the plan and get a yes for the risky parts.** One PR, one kind of
   change. Use the order in the checklist. Put at most 10 docs or 400 changed
   lines in one PR. Show the plan to the owner. The plan lists each PR, its
   words saved, its risk, and which classes it uses. These need the owner's
   yes before you start them: merging, moving, splitting or deleting a whole
   doc, and any change inside a protected block. Edits to the open text of a
   doc that also holds a protected block do not need a yes: the hash check
   guards the block. Ask once, with
   options, a score out of 10 for each, a recommendation and the reason. Do the
   safe classes (dead pointers, copies, padding) while you wait.
8. **Read the history before you delete.** For each doc or section you
   remove, run `git log --follow --oneline -- <file>` and read the pull
   request or commit that added it. Search the repo for its path, its title
   and its section numbers (`grep -rn`), in code, config, CI files, other docs
   and issue templates. Check the list of outside citations from step 2. If
   an outside page may cite the path, say so in the PR as a risk, and ask
   before you delete or rename it. Cite what the record says. Say what it does
   not answer. Never delete a doc that a tool loads.
9. **Cut.** Work through the plan.
   - Keep every decision, the reason for it, every open question and every
     number that something else depends on. Move them, do not drop them.
   - Cut padding, restated summaries, history that no reader needs, and
     copies. Do not change the author's meaning or voice. Do not add new
     claims. Do not leave a stub, a redirect note or a "deprecated" banner.
   - When a heading or file is renamed or removed, fix every inbound link and
     every section number that other docs cite, in the same change.
   - Never edit protected text. If a protected block is weak, wrong or
     repeated, leave it. Use the repo's own way to add a note and say so in the
     PR. A note under a line that matches the scanner's `--agent-notes` pattern
     (by default `Agent notes`) is not hashed, so it does not trip the check. A
     note in any other place inside a protected block needs the owner's yes.
   - Make the smallest edit that applies a finding. Do not add rows, blocks or
     claims. A clean-up PR should not raise the word count, unless a wrong fact
     needs a longer true statement. Say why in the PR.
   - Weaknesses W1, W2, W5, W10 and W12 need a rewrite or a decision. Report
     them. Do not fix them unasked.
   - One cut, one check. After each cut, run the repo's doc checks. If a check
     fails, fix the cut or revert it. Do not weaken a check.
10. **Keep a cut only if the reader is better off.** Ask three questions of
    each changed doc. Can a new reader find the answer in one place? Does
    anything now disagree with another doc? Did a fact, a decision or a reason
    go? If the answer to the third is yes, put it back. If the change did not
    help any reader, revert it. Recheck any instruction the cut changes and
    confirm its prerequisites and expected result still hold.
11. **Measure again.** Before each PR, run the scanner with the same flags:

    ```bash
    python3 SKILL/scripts/doc_scan.py --root . [paths] [flags] --compare <scratch>/doc-before.json --fail-on-worse
    ```

    Exit code 3 means a protected block changed, went or moved to another doc:
    stop and put it back. If the owner said yes to that exact change, pass the
    key the scan prints with `--approve`, and name the approval in the PR. A
    key stops working when the text changes again. The scan does not see a
    block that moves inside its own doc: check that in the diff.
    Exit code 4 means a measure got worse: fix it or explain it in the PR.
    Exit code 2 means the settings differ from the baseline, or the scan could
    not run. Put the table in
    the PR. Run the repo's own doc checks and the public-safety check on the
    diff, the commit message and the PR body.

## Rules

- Change no meaning. A wrong fact you find goes in its own change, with its
  evidence. A fact that you cannot check is marked, not fixed.
- One fact, one home. A second copy is a link, not a paraphrase.
- A doc is deleted or kept. A doc with a protected block is never deleted,
  merged, moved or split without the owner's yes.
- Do not write a new doc. A split or merge moves existing text. Findings and
  maps go in the scratch folder or in the PR text.
- Never put private names, secrets, session links or links to private docs in
  a commit or a PR. Follow the repo's own public-safety rules.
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
- **Reported, not fixed:** W1, W2, W5, W10 and W12 findings.
- **Proof:** factual evidence and doc check results.
- **Unverified claims:** each location, what you could not establish, and why,
  even when the scanner and doc checks pass.

The weakness list, the doc roles and the cut order:
[references/checklist.md](references/checklist.md). Briefs for reader,
cutter and reviewer agents: [references/briefs.md](references/briefs.md).
