# Messages

Change the words to fit. Keep the parts.

## Brief for a new checker thread

```text
You are the checker for <repo>. Use the thread-boi skill (if you do not have
it, read https://github.com/osouthgate/content-skills/blob/main/thread-boi/skills/thread-boi/SKILL.md).
Builders: <threads or people>. Who merges: <who>.
Standing decisions: <for example, local tests are enough while CI is blocked>.
You do not edit, approve or merge. Start with PR <number>.
```

## Start message to a builder

```text
I check the pull requests for <repo>, at the request of <user>.
Before you merge, send me the PR number and the head commit, and wait for my
answer. My answer is only for that commit.
Put in the PR: the test counts, how you saw each new test fail, and one line
for each of doc-diet, test-diet and check-my-work that names what it looked at.
I do not edit your branch. If I am wrong, show me and I will change my answer.
```

## Answer

```text
PR <number> at <short commit>: yes | no | cannot check

Checks: doc-diet <shown|said|missing|not needed>, test-diet <...>, check-my-work <...>
        (my source: installed | pulled in | short check)
I ran: <command>: <counts>. The PR says <counts>.
I broke: <behaviour>: <test that failed, or "no test failed">.

Blocking:
1. <fault>. See it: <command or steps>. Expected <x>, got <y>.

Not blocking: <short list, or none>
Not checked: <what, and why>
```
