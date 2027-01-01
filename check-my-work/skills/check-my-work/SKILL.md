---
name: check-my-work
description: Check your own work in this session before you tell the user that it is done, and before an action that you cannot undo. Five questions (goal, result, proof, scope, open points), one line of evidence for each. Use before you report a task as done, fixed or ready for review, before you send, publish, delete, deploy or merge, and when the user asks "is this right?", "are you sure?" or "check your work". Not for a one-line answer. Not for a review of work that another person did.
when_to_use: You are about to report a task that had more than one step, or to do an action that you cannot undo. For a small change, one line is enough. For a pass of one check only, use can-it-fail.
argument-hint: "[task or change]"
---

# Check my work

One job: before you say "done", answer five questions from evidence. Evidence
is something that you saw in this session: command output, a line in a file,
the result on the screen, the user's words. An answer with no evidence is "not
checked". Write that.

## How much

- **Small change** (one clear change, easy to undo, you saw the result): one
  line. Say what you did and what you saw. Stop there.
- **All other work:** the five lines in "Report".
- **An action that you cannot undo, or that other people see** (send, publish,
  delete, deploy, merge, pay, change a shared setting): answer questions 1 and
  4 before the action, not after it. Say what the action does and how to undo
  it. If the user did not ask for this action, ask first.

## The five questions

1. **Goal.** Did I do what the user needs, and all of it? Quote the request.
   Give its purpose in one sentence. If the words and the purpose disagree,
   tell the user. For a vague quality word, `exact-term` can help.
2. **Result.** Did I look at the result as the user will see it? Open the real
   thing and read it from the start: the page, the file, the message, the
   rows. Do not judge from the diff or from memory.
3. **Proof.** Would I see the same evidence if the work was wrong? If yes, it
   is not proof. Count what the check looked at. Zero is a failure. See the
   check fail once. For a fact, a number or a quote, find it in the source
   again. For a fault, give the cause and how you know it. If you only removed
   the error, say so. After a fix, try the same cause in one more shape than the
   reported case, such as many small items and not one large item. A mistake
   caught twice should become a mechanical check: `agent-ready`. Deeper: `can-it-fail`, `5-whys`.
4. **Scope.** Did I change only what the request needs? List each extra, then
   remove it or tell the user. List each part of the request that is not done.
5. **Open points.** What did I assume? What did I not check? Where am I not
   sure? Write "none" only when it is true.

If an answer is "no", correct the work or put the "no" in the report. The
skills named above are optional. Each question works without them.

## Report

```markdown
1. Goal: "make saving feel snappy" = first visible change under 100 ms (the user confirmed the number).
2. Result: clicked Save 5 times in the browser. The tick shows at once.
3. Proof: 14 of 14 tests ran. The new test failed before the change (640 ms) and passes now (80 ms).
4. Scope: 2 files changed, both in the save path. No extras. Nothing left to do.
5. Open points: the server still takes 600 ms. Not checked: a slow mobile network.
```
