---
name: exact-term
description: Turn a vague quality word into one exact, named term and a check that can fail. Use when a request says "make it feel snappy", "it must never hang", "safe to retry", "keep it consistent" or "degrade gracefully", and the word could mean several different things. Not for naming variables, files or products. Not for checks that pass on nothing (use can-it-fail). Not for trimming tests (use test-diet).
when_to_use: A request names a feeling or a vague quality, not a result that you can check, and the table below has a term for it. If no term fits, do not force one.
argument-hint: "[request or quality]"
---

# Exact term

One job: replace a vague word with one exact term and a check that can fail.

One exact term replaces a full sentence of request. "Snappy" can mean five
things. "Idempotent" means one thing, and a test can check it.

## Steps

1. **Quote the vague word** in the user's own words.
2. **Find one term** in the table. If two terms fit and lead to different work,
   ask one question that names both. If no term fits, say so and stop.
3. **Give the exact meaning** in one sentence, and say what the term does not
   mean.
4. **Write a check that can fail.** Use the check in the table, or your own.
   A number that you choose is a proposal. Confirm it with the user.
5. **Run the check before the change** and see it fail. Then use the term in
   the plan, the test name and the report. See `can-it-fail`.

## Terms

| Asked as | Term | Exact meaning | Check that can fail |
|---|---|---|---|
| "snappy", "feels slow" | Perceived latency | How slow it feels, which can differ from how slow it is. Rules of thumb: about 0.1 s feels instant, about 1 s keeps the user's flow, about 10 s is the limit of their attention. | Time from input to the first visible change. Measure the real time too. A spinner can pass this check and still feel slow. |
| "safe to retry", "run it twice", "exactly once" | Idempotent | Doing it twice has the same effect as doing it once. It does not mean "no side effect" or "same output". "Exactly once" usually means at-least-once delivery plus an idempotent handler. | Run it twice. Compare the state after each run. |
| "never hangs", "always finishes" | Deadlock freedom and liveness | Deadlock freedom: no set of processes can wait on each other for ever, so no stuck state is reachable. Liveness: something good happens eventually. No finite prefix of a run proves a liveness breach, so a test needs a bound. | Run under a timeout that you state. A timeout shows "no progress inside the bound". A thread dump or lock graph names the cycle. |
| "never shows a bad state", "answers within 2 s" | Safety | Nothing bad ever happens. A bad state that appears in a finite run is a breach. "Within 2 s" is safety, not liveness. | Assert that the bad state does not appear in every run that you make. |
| "keep it consistent", "no stale reads" | Linearizability | Each operation on one object seems to take effect at one instant between its call and its return, in an order that agrees with real time. A read that starts after a write returns sees that write or a later one. It is not serializability (transactions) and not eventual consistency. | Run a linearizability checker on a concurrent history. A necessary check only: after a write returns, a read from another client sees it. |
| "feels instant", "update at once" | Optimistic UI | Show the action as done at once. If the server refuses, roll back and tell the user. A silent rollback makes the user stop trusting the screen. Use it when success is likely and the action can be undone. | Force a server refusal. Check the rollback and the message. |
| "degrade gracefully", "still works when X is down" | Graceful degradation | When a part fails, the rest works at a lower level. Fault tolerance keeps full function. Graceful degradation keeps some. | Turn off the dependency. List what still works and what the user sees. |

Other fields have their own terms. Use the terms of the project's field.

## Rules

- One term for each quality. Do not add a second term for the same quality.
- If the user uses a term loosely, ask which meaning they want. "Consistent"
  alone does not mean linearizable.
- A term does not replace the check. The check is the proof.

## Output

```markdown
Asked: "make the save button feel snappy"
Term: perceived latency
Means: how slow the save feels, which can differ from how slow it is.
Check (proposal, please confirm): first visible change under 100 ms after the click.
Can fail: yes. Before the change it took 640 ms.
```
