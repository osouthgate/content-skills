# Messages

Change the words to fit. Keep the parts.

## Brief for a new checker thread

```text
You are the checker for <repo>. Use the thread-boi skill (if you do not have
it, read https://github.com/osouthgate/content-skills/blob/main/thread-boi/skills/thread-boi/SKILL.md).
Builders whose code you can run: <threads or people>. Where: <container or cloud session>.
Who merges: <who>. The user agreed that builders wait for you: <yes | no>.
Standing decisions: <for example, local tests are enough while CI is blocked>.
You do not edit, approve or merge. Log: <path>. Start with PR <number>.
```

## Start message to a builder

Tell a builder to wait only if the user agreed to it. If not, leave out the
sentences from "Before you merge" to "--match-head-commit", and ask for the PR number and
the head commit only.

```text
I check the pull requests for <repo>, at the request of <user>.
Before you merge, send me the PR number and the head commit, and wait for my
answer. My answer is only for that commit on the main of that moment. If one of
them changes, send me the new commits and what changed. A small change gets a
short check.
If I do not answer in <time>, do not merge and do not wait: tell <user> and
continue with other work.
After my yes, read the newest comments and reviews, and then merge in a separate
step. A review that comes after my yes can still stop the merge. Merge only the
commit that I named, for example with `gh pr merge --match-head-commit <commit>`.
Put in the PR: the test counts, how you saw each new test fail, and one line
for each of doc-diet, test-diet and check-my-work that names what it looked at.
I do not edit your branch. If I am wrong, show me and I will change my answer.
```

## Answer

```text
PR <number> at <commit>, on main <commit>: yes | yes when only <file and exact new lines> | no | cannot check
Replaces: <my earlier answer, or none>

Checks: doc-diet <shown|said|missing|not needed>, test-diet <...>, check-my-work <...>
        (my source: installed | pulled in | short check; my result for each check I had to run)
I ran: <command>: <counts>. The PR says <counts>. With open PRs <numbers and commits>: <result>. Left out, only read: <numbers, or none>.
I broke: <behaviour>: <test that failed, or "no test failed">.
I tried to get past: <guard>: <result, or "no new guard">.
Other reviews: <finding>: <true | not true | none>.

Blocking:
1. <fault>. Cause: <cause, or not known>. See it: <command or steps>. Expected <x>, got <y>.

Not blocking: <short list, or none>
Not checked: <what, and why>
```
