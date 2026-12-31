# Short checks

They are the core of each skill, without its scripts. Use `doc-diet` and `test-diet`
from here on each PR. Use the others only when a skill is not installed and you cannot
pull it in. Say `short check` in the answer, because they find less.

**doc-diet**
- For each changed or affected doc: is each command, path, name and number true
  at this commit? Exercise only authorized commands in the disposable copy;
  inspect or simulate the rest and report what is unverified.
- Did this PR change something that another, unchanged doc still describes?
  Search for old names, paths, commands and promises. Check the affected docs
  even on a code-only PR.
- Does a new paragraph repeat one that exists? One fact has one home.

**test-diet**
- For each new, changed or affected test: does it have an assertion, on a list
  or count that is not empty? Does it sleep, or is it skipped?
- For each changed promise find the test that covers it, even if unchanged.
  Break the behaviour in a copy: look for the expected failing assertion,
  not a build error or unrelated failure. If it passes, find what it protects
  before reporting the gap.
- Change an internal detail without changing behaviour or breaking the build;
  failure may show the test is coupled to internals.
- For each deleted test: which kept test proves the same particular behaviour?
  Repeat the break with the final kept suite.

**check-my-work** (the builder answers these; you check the evidence)
- Goal: does the PR do all of the request, in the user's words?
- Result: did the builder look at the real result, not only at the tests?
- Proof: how many tests ran, and was each new one seen to fail?
- Scope: is each extra listed?
- Open points: does the PR say what was not checked?

**can-it-fail**
- Count what ran. Zero is a failure.
- See the check fail once. A skip or a retry until green is not a pass.
- Take away the input that it compares with. It must fail, not only warn.

**exact-term**
- Quote the vague word. Say what it can mean here.
- Give one meaning, and a check with a number or a state that can fail.

**5-whys**
- Say what was seen, when and where. Ask why, and cite evidence for each answer.
- Stop at a cause whose removal prevents the fault. "A person made a mistake" is
  not a cause: ask which check was missing.

**agent-ready**
- In a fresh clone, follow the guide: install, start, test. Note what fails.
- Which rules exist only as text? Which of them can become a check?

**subtract** (report only)
- Which functions have no caller? Search for each name also as text, in config
  and in scripts.
- Which block of code exists two times? Which function only calls another one?

**code-optimiser** (report only)
- Which input from outside reaches a file, a command, a query or a page with no
  check? Which error is thrown away?
- Which work grows with the size of the input inside a loop?

**ci-optimiser**
- Take times from real runs. With no runs, there is nothing to measure.
- Did a change make CI faster by a skip, a retry or a removed test? That is a
  fault.
