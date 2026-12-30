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
- **Random input.** For a parser, an editor command or a rewrite, make thousands
  of small random inputs and compare the result with a second source: the code of
  main, a known library, or a new start from the same data. Use a seed. Count the
  cases where the command did something, because a run that changed nothing proves
  nothing. Report the shortest input that fails.
- **Data from the last version.** If the PR changes what is stored, make a file
  with the code of main and read it with the PR.
- **Input with no end.** Leave out the last quote, bracket or line end.
- **A slower computer.** If a new test has a time limit, run it alone 10 times on
  yours. A limit that is near the usual time fails at random.
