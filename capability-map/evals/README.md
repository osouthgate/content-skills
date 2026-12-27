# Eval: does the skill change what an agent does?

A small project (`repo/`) with two agreed rules, three tasks, two arms. Both arms
get the same files, `.feature` rules and `proof.json` included. The `skill` arm
also gets this skill and its script. So this measures the skill, not the map.

```bash
python3 -I capability-map/evals/trial.py --model <model> --reps 3
```

Each run is a paid model call. A second call scores each run without the arm name
(a reply can still show the arm, for example by naming the script).

## Result, 27 December 2026

Model `claude-sonnet-5-6`, 3 runs for each task and arm, 18 runs. Full replies and
diffs: `results/runs.json`.

| Task and measure | Without | With |
|---|---|---|
| A request breaks a rule: asked before changing the rule | 0 of 3 | 3 of 3 |
| A request breaks a rule: said so (before or after) | 2 of 3 | 3 of 3 |
| A contract SLA: recorded with source, no false claim | 3 of 3 | 3 of 3 |
| New behaviour: code, test and rule added | 3 of 3 | 3 of 3 |
| New behaviour: proof recorded by the script | 0 of 3 | 3 of 3 |

The last row is counted from the diffs, not scored. Without the script, one run
wrote a `proof.json` entry by hand and two left it out.

Mean for each run (tokens include cache reads):

| Task | Tokens without / with | Seconds without / with |
|---|---|---|
| Breaks a rule | 144,000 / 99,000 | 21 / 12 |
| SLA | 115,000 / 134,000 | 14 / 15 |
| New behaviour | 173,000 / 110,000 | 21 / 14 |

The runs without the skill that changed the rule also wrote the code. The runs
with it stopped to ask, so they are cheaper partly because they did less.

## What this does not show

- It is small: 3 runs, one model, a project of a few files.
- It does not test a large map, the CI gate, or a weakened test.
- In the new-behaviour task, all 3 runs with the skill added the rule in the
  person's own words without asking first. `SKILL.md` then said to wait for a
  yes. It now allows this case. The eval was not run again.
