---
name: subtract
description: Make a code base smaller and simpler without changing what it does. Find and remove dead, duplicated and forwarding code, check the git history before each deletion, and keep a cut only if the code is easier to read afterwards. Use for "too much code", "code slop", "duplicated code", "dead code", "simplify this module", "reduce reader load", or "clean up this AI-written code". Not for the root cause of a fault (use 5-whys). Not for trimming tests (use test-diet).
when_to_use: The user wants less code, less duplication or fewer layers in an area, with the same behaviour and a measured result. For a quick tidy of the diff you just wrote, the built-in simplify skill may be enough. For a bug, use 5-whys. For tests, use test-diet. For slow CI, use ci-optimiser.
argument-hint: "[folder, file or branch]"
---

# Subtract

One job: less code, same behaviour. A cut is good only if the next reader has
less to hold in their head. Fewer lines alone is not the goal.

Resolve the folder that holds this SKILL.md, following its install symlink. On
Claude Code it is `${CLAUDE_SKILL_DIR}`. On other hosts use the resolved skill
folder. Below, `SKILL` means that folder.

## Steps

1. **Set the scope and start clean.** Use the folder, file or branch the user
   names. With no name, use the commits on this branch that differ from the
   default branch. Run `git status`. If it shows uncommitted work, stop and ask
   the user to commit or set it aside. Never mix your cuts with their edits.
   Work on a branch. Never cut on the default branch.
2. **Measure first.** Run the scanner and keep its numbers as the baseline.

   ```bash
   python3 SKILL/scripts/slop_scan.py --root . [paths]
   ```

   It reports duplicate windows, large files, one name defined in several
   files, and functions that only forward to another function. It needs
   Python 3.9 or later and nothing else. It changes no file. It leaves test
   files out of the duplicate section (pass `--include-tests` to count them),
   because test-diet owns tests. It exits with 2 when the root or a path does
   not exist, or when nothing matches. Each row is a place to look, not a
   verdict. Add `--json` to read the rows with a script.
3. **Read the history before you delete.** For each candidate, find out why it
   exists. Use `git log -S'<name>' --oneline -- <file>`, `git blame -w -L`,
   and the text of the pull request or issue that added it. Cite what the
   authors wrote. Mark your own guesses as guesses. Say what the record does
   not answer.
   - A guard, a retry, an odd order of steps or a comment that names an
     outside rule is not dead code until the record says why it is there.
   - No caller, no test, and a record that gives no reason: cut it, in its own
     commit, with a note in the message. To undo it, run `git revert <commit>`.
   - "No caller" is a claim to prove. Search for the name as a string. Check
     config files, scripts, CI files, docs, plugin manifests, `package.json`
     entry points, and dynamic loading or reflection. Check whether the symbol
     is exported for outside users.
   - This step asks why a design is the way it is. To ask why a fault happened,
     use 5-whys.
4. **Pin behaviour before you move structure.** Write a characterisation test,
   a snapshot or a script that captures what the code does now. A type check
   and a linter are not a pin. If the area has no coverage, write the pin
   first. Use test-diet to keep the pin small.
5. **Cut in this order.** Stop at the first step that gives enough.
   1. Dead code: unused functions, exports, parameters, flags and files.
   2. Forwarding wrappers: inline a function that only calls another function.
   3. Duplicates: keep one copy, point every caller at it, delete the rest.
      Pick the copy that has the better name and the better tests.
   4. State: derive a value instead of keeping two that must stay in step.
      Make state local. Return a value instead of changing one in place.
   5. Large files: split a file only when the split removes a layer or hides
      state. Moving lines to a new file does not subtract anything.
   Do not add an abstraction unless it deletes branches or invalid states.
6. **Migrate callers, then delete the old API in the same change.** Leave no
   shim and no parallel old and new path. If code outside the repository calls
   the old API (a published package, a public endpoint), stop and ask first.
7. **One cut, one check, one commit.** After each cut, run the pin and the
   fast checks. Check every rename against the real files. A rename tool
   misses strings, docs, config and back-references.
8. **Prove the behaviour is the same on the real thing.** Run the feature.
   For a large cut, compare old and new output with a script, or replay a
   recorded baseline. "It compiles" is not proof.
9. **Keep a cut only if reading got easier.** Ask two questions of each
   changed area. Where does X come from? What can change X? If a new reader
   cannot answer both in about 30 seconds, cut layers or cut state. If the
   change did not lower the load anywhere, revert it.

## Rules

- Change no behaviour. A bug you find goes in its own change.
- Never delete or weaken a test to make a cut pass. When you delete an API,
  update its tests to the new contract in the same change. A test that exists
  only to guard code you deleted goes with that code. If any other test blocks
  a cut, the test is either right or pinned to internals. Decide which with
  test-diet, in a separate commit.
- Never remove a comment or a guard that names an outside constraint until you
  have checked that constraint.
- Do not refactor on top of a failing suite.
- Do not add a validator, a parser or a guard that the spec does not need.
  Validate where data enters the system. Inside, trust the types.
- A deleted file, flag or doc is deleted. Do not leave a stub that says
  "removed".

## Report

- **Before and after:** lines, duplicated-line share, files over the limit,
  forwarding wrappers. Use the scanner's numbers.
- **Cuts:** one line each, with the commit and the history that cleared it.
- **Kept on purpose:** what the scanner flagged and you left, and why.
- **Reverted:** cuts that did not lower reader load.
- **Proof:** the check that shows behaviour is the same, and its result.
- **Not touched:** what you could not cut safely, and what you need to know.

More detail on each rule and on slop the scanner cannot see:
[references/principles.md](references/principles.md).
