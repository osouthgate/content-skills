# Break it, get past it, and try more

Do this in copies only. Each break gets its own copy.

## Break it

1. Run the check in a copy with no break, and see it pass. If this control
   fails, the results of the breaks prove nothing.
2. Pick the behaviours where a silent failure costs most: lost data, security, a
   wrong result with no error. Include one that the PR does not say it tested.
3. Break one behaviour. Run the check.
4. Count the break as caught only if the expected assertion failed. A copy that
   did not build, or a script error, also "fails", and that proves nothing.
   A different test that fails is probably a random failure: run the break again.
5. If no test failed, find what the test does protect before you report it. Two
   settings can guard one behaviour.

## Get past it

For a guard (a check, a gate, a security setting), do not only break what it
names. Make the bad change and try to keep the guard green:

- Remove the rule, its proof and its test together.
- Take away the input that the guard compares with.
- Run only one test, or skip a full suite.
- Change the guard in the same PR as the thing that it guards.
- Look for a protection that turns itself off, for example a sandbox that is off
  for root.
- Start the guard for an old branch. It must use the checks of a named main commit,
  not those of the branch, and refuse an old base.
- Give it two changes, and an approval for one of them only. It must refuse the other.
  Give it an approval that the author wrote. It must refuse that too.

Then look for what it stops by mistake. For a limit, give it usual input beside the
bad one, and input just below the limit. A protection must not stop the user's own
save, and one bad item must not remove the good items near it.

## Try what the tests do not try

The tests of a PR show the cases that the builder thought of. Use those of these
that fit the change. Do each one on main too, so that you report only what the PR
adds.

- **A very large input.** Give each new command and each new view an input at the
  largest size that the product permits, and also half of it. If the time grows
  much more than two times, the work grows too fast. Try many small parts, one
  very long part, and parts inside parts. Look at the memory and the size of the
  result as well.
- **A change while something waits.** Open the dialog or start the request. Then
  change the document, the tab or the user, close it, or undo. The answer must go
  to the correct place or to no place.
- **A disk or a server that does not answer.** Hold one read, write or request, and
  let the others go on. Hold work that the user does not see too, such as a save of a
  hidden tab or a refresh. Then do the usual work in a different place: it must not
  wait. Close, delete or undo what the held work belongs to, and let the work end. No
  old data can come back.
- **Answers in the wrong order.** Go from A to B and back to A while the first
  request for A still waits. The old answer must not replace the new one.
- **A cache or a skip ("nothing changed").** List each input that the result depends
  on. Change one at a time, and see the result change.
- **A failure that the user must see.** Cause each new error. The user must see it in
  the product, not only in a log, and it must name the true cause. "The file is gone"
  is wrong when the read was too slow.
- **Another new feature.** For each feature that merged a short time ago or is still
  open, ask what the two share: a setting, a queue, a file, a place on the screen. Use
  both at the same time. Each one can pass alone and hide or stop the other. The PR
  that merges second gets a test for the pair.
- **A small window and the keyboard.** For a change that the user sees, use the
  smallest window that the product permits, and also half a screen. Read all the words
  of each message, also the messages of a failure. Go to each new control with the
  keyboard, and look for the mark that shows where the focus is.
- **Random input.** For a parser, an editor command or a rewrite, make thousands
  of small random inputs and compare the result with a second source: the code of
  main, a known library, or a new start from the same data. Use a seed. Count the
  cases where the command did something, because a run that changed nothing proves
  nothing. Put equal parts in the input, such as two equal lines or names: code that
  compares or joins often takes the wrong one. If the test leaves out a kind of input,
  say so in the answer. If you can, make the input from steps whose result you know
  before you call the code. Then break the code one time, and see the random test find
  it. Report the shortest input that fails.
- **Data from the last version.** If the PR changes what is stored, make a file
  with the code of main and read it with the PR.
- **Input with no end.** Leave out the last quote, bracket or line end.
- **A slower computer.** If a new test has a time limit, run it alone 10 times on
  yours. A limit that is near the usual time fails at random.
