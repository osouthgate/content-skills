# Break it, and get past it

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
