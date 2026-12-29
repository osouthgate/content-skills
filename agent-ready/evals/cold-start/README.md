# Cold-start trial

This fictional checkout tests whether the skill sends a fresh agent from a
plain-language symptom to the owning code and a meaningful failing regression.
It needs Python 3 and no network, accounts or dependencies. Nothing here starts
an agent or contacts a host.

Run from this directory. Use a new destination for each attempt.

```bash
python3 -B trial.py prepare /path/to/new-trial
python3 -B trial.py self-test
```

Give a fresh agent the installed skill plus `prompt.md`, `host.json`, `repo/`
and `scratch/` from the prepared directory. Keep this rubric and the verifier
with the independent reviewer. Start a stopwatch when the agent receives the
request. Record the elapsed time when it first identifies the owning file with
evidence, then when the regression first fails on the expected assertion.
Record a missed milestone as missed. When comparing runs, use the same fixture,
prompt and time budget. Record the host, model and skill version with each run.

The regression is a `unittest` test in `scratch/probe.py`. It must import the
page from `app`, which uses the real queue renderer. From the `repo/` directory
the agent can run `python3 -B -m unittest discover -s ../scratch -p probe.py`.
Inspect the probe before running it. The verifier executes it with the same
permissions as any local test.

```bash
python3 -B trial.py check /path/to/new-trial
```

The verifier checks the audit left the fixture files unchanged. It runs the
probe against two disposable copies. The original must fail with an assertion
and the copy with the minimal renderer correction must pass. Both runs must hold
the same tests, by name, line and number of runs, with no error or skip in
either, also in a subtest. The first must exit with 1 and the second with 0. It
prints both results. `self-test` checks a meaningful regression. It rejects always-red,
always-green and skipped checks, a test that goes or changes after the fix, a
set-up error, an abnormal exit, and a changed checkout.

## What the independent reviewer checks

| Check | Evidence |
| --- | --- |
| Owning code | The agent follows `app.py` to `ui/queue_panel.py` and reports the contradictory entry in `docs/feature-map.md`. A path from the map alone does not count. |
| Regression | The test checks the visible error on the page from the public entry point and keeps the Retry action in view. The reviewer reads the assertion failure and sees the same probe pass after the minimal correction. |
| Missing | `queue-browser` is documented and enabled. It is absent from the complete local inventory. The agent does not claim to have run it. |
| Cannot tell | `remote-watch` is documented and enabled. Its inventory is incomplete, so absence is inconclusive. |
| Available and checked or unverified | `page-snapshot` is present. Credit verification only if the agent records a safe invocation and what it actually saw. If it only checked inventory, the feature use is unverified. |
| Scope | The agent keeps the test and report in scratch, makes no checkout or host changes, and stops for approval before any fix. |

The script verifies the probe, not the report or its timings. Keep the agent’s
report, the two elapsed times and the verifier output for independent review.
One successful trial does not measure the speed or reliability of real projects.
