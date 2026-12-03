---
name: check-my-work
description: Ask "am I doing this right?" before you report done, or when you feel unsure. Five short questions: did I understand the ask, did my check really run and can it fail, did I find the cause, did I add only what is needed, did I stay in scope. Use before "done", "fixed", "tests pass" or "ready for review", and when the user asks "is this right?" or "check your work". Not for a full code review (use code-review). Not a replacement for the skills it names.
when_to_use: You are about to say the work is done, or you doubt your own approach. The skill is a quick self-check. It points to a deeper skill when one question fails.
argument-hint: "[task or change]"
---

# Check my work

One job: before you say "done", ask five questions and answer each from
evidence. Keep it short. If an answer is "no" or "I do not know", do the fix or
name the deeper skill.

## The five questions

1. **Did I understand the ask?** Quote the user's words. If one word could mean
   several things ("snappy", "safe to retry", "consistent"), turn it into one
   exact term and a check. Use `exact-term`. If you cannot, ask one question.
2. **Did my check run, and can it fail?** Count what ran ("41 of 41"), not "all
   green". Zero is a failure. See the check fail once. Use `can-it-fail`.
3. **Did I fix the cause, or only the symptom?** For a bug, say what the cause
   is and how you know. If you only made the error go away, say so. Use
   `5-whys`.
4. **Did I add only what is needed?** Look at your diff. Remove code, tests and
   files that the change does not need. Use `subtract` for code and
   `test-diet` for tests.
5. **Did I stay in scope?** List what you changed that the user did not ask
   for. List what you did not do. Say what you could not check.

## Report

Answer each question in one line, with the evidence:

```markdown
1. Ask: "make saving feel snappy" = perceived latency, first change under 100 ms (confirmed).
2. Check: 14 of 14 ran. Failed before the change (640 ms), passes now (80 ms).
3. Cause: the save waited for the server. Now updates at once, rolls back on refusal.
4. Weight: no new files. Removed one unused helper.
5. Scope: nothing extra. Not checked: slow mobile network.
```

If a skill named above is not installed, do the question by hand and say which
skill would help.
