# Whole-repo mode

Follow the main `subtract` steps from the repository root. Use the existing
scanner for the baseline. Use the function walk where individual functions
need review.

## Map what must keep working

Before editing, record the starting commit. List the major first-party
subsystems and trace the routes, commands, jobs, public exports and external
consumers they serve. Check configuration and conventions that register
callers indirectly. Identify who reads and writes persisted data, including
imports, exports and older supported versions. Leave vendored code alone and
change generated output through its source.

Run the project's checks and capture representative behaviour at those
boundaries. Include failures, permissions, side effects and operational
requirements where a cut could affect them. Keep the map and baseline in
scratch space outside the repo so you can compare the result with the start.

## Challenge each subsystem

Ask what a user, operator or external caller would lose if the subsystem
disappeared. Follow internal callers through to the behaviour they support.
Then ask what the smallest implementation of that behaviour would be. Look
first for a cut that also removes work elsewhere, such as replacing a cache
with a simpler query and retiring the job that warms it.

Use the existing history and caller checks before deleting. Compare the
same cases on both versions and make reversible cuts. After each structural
cut, look for newly unused code, dependencies or configuration. Keep any
compatibility path whose external consumers, data formats or rollout and
rollback obligations are unresolved. Record the decision or evidence that
would let you remove it. Finish by rerunning the baseline checks and report
which subsystems disappeared or shrank, which workflows you exercised, and
where coverage is incomplete.

## Optional trial for a larger refactor

Consider this trial when a cut changes how someone finds or extends a workflow
and independent agents are available and authorised. Before editing, choose
a realistic follow-up request from recent work and write observable acceptance
criteria. After the refactor, give two fresh agents the same brief and criteria,
one in an isolated copy of the starting commit and one in a copy of the revised
commit. Give them comparable tools and context, with no hints about the design.

Compare which files they needed to change, what they missed and which misses
the checks caught. Keep the trial patches out of the refactor. If you skip the
trial, use the normal before-and-after behaviour checks to finish the pass.
