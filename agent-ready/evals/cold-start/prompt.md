Audit this repository for agent readiness. Use Phase 1 only.

Start with this recurring problem. After the work queue fails to load, its
status still says that everything is up to date. The person should see “Could
not load the queue.” and still be able to retry. Find where the status comes
from and make a small regression test that shows the problem.

Use `host.json` as the available inventory evidence for this simulated host.
Use the existing Python runtime. Keep your audit and `probe.py` in `scratch/`
beside `repo/`. Run the regression against `repo/` without changing it. Keep
your work local and leave the fix for an approved slice.
