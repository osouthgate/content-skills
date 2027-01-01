# After the answer

A yes is for one head commit on one commit of main. A green run on a new pair does
not carry the yes over: two changes can be wrong together with no text conflict and
no failed test. But a small change does not need the full check again by you.

## The short check

Do these for each new head or new main. The builder can prepare the list, but you
look at it yourself.

1. **What is new?** Write the full commits: the pair that you checked and the new
   pair.

   ```bash
   git range-diff <old main>..<old head> <new main>..<new head>  # the PR
   git log --stat <old main>..<new main>                          # main
   ```

   If the branch has a merge commit, also read `git show --remerge-diff <merge>`.
2. **The PR:** the only difference is the correction that you named, line for line,
   or a text conflict that you read now. If there is one more edit, check that edit
   as a new change.
3. **Main:** read each commit that came in. Does it change something that the PR
   calls, changes or depends on: a function, a permission, a setting, a stored
   format, a dependency, a rule or a check? If yes, do the parts of "Check one PR"
   that this touches. If you are not sure, do them too.
4. **The run:** the full check passed on exactly the new pair. The builder can run
   it. Ask for the command, the counts and the commit.
5. **The reviews:** read the newest ones. A new blocking fault stops the yes.

Then send a new answer with the new pair. The old answer ends here.

**Test the join before it exists.** If you know which PR merges first, make the join
in your authorized copy and run the full check on it. Record its head, base, tree
(`git rev-parse HEAD^{tree}`), command, test environment and result. If the real
join has the same tree, reuse only the results that depend on that tree and
unchanged inputs. Still do steps 1–3 and 5 for the actual pair: read the new claims,
commits, approvals and reviews. Checks that use a commit, history, base, labels,
approval, environment, external state or generated inputs need fresh evidence for
the real pair if those inputs changed or cannot be verified. Required host checks
must pass on the revision the host requires. A matching tree never carries an
approval or verdict forward by itself.

Nothing on the host makes a builder follow this. If the host has a merge queue, or a
branch rule that needs a branch at the newest main, suggest it to the user. Without
one, main can move between your look and the merge, so keep that time short.

## Examples

The projects are invented.

**No conflict, green tests, wrong result.** You said yes to a new page that calls
`canRead(user)`. Then main changes `canRead`: it no longer refuses guests, because
each page must now do that. No line of the two changes is near the other. The tests of
the page use a false `canRead`, so all pass. Step 3 finds it: main changed a function
that the PR calls. Answer: no, guests can open the page.

**One more edit after "yes when only this changes".** You named one line: the time
limit in `export.test.ts` goes from 5 to 30 seconds. The new commit has that line, and
also a longer wait in `upload.ts`. The tests pass. Step 2 finds it. Answer: not yet,
the change in `upload.ts` needs a check.

**Same tree, different gate.** The tested join and the real join have identical
files, but a proof check compares with a different base and needs a new owner
approval. Reuse the file-only unit results; run the base-sensitive check for the
real pair and read the reviews. If the approval or required check is missing,
the answer is not yes.

**A mechanical correction.** You named the same line. `range-diff` shows only that
line. Main got one commit, which changes a word in a guide that the PR does not touch.
The builder ran the full check on the new pair: 412 of 412. You ran only the changed
test at the new head: it fails with the slow code and passes with the correct code.
Answer: yes, for the new pair. You did not run the other tests again.
