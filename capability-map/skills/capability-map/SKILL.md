---
name: capability-map
description: |
  Keep a very light map of what a product promises: .feature files with one Rule per
  capability, proof for each rule, SLAs included. Use for "capability map", "feature
  tree", "what does this product do", "add or change a rule", "record an SLA",
  "is it proven", "what is stale". Says what must be true, not how to build it.
---

# Capability map

The map says what must be true. Your other skills and habits say how to build it.
Write no other documents: no spec, plan or outcome doc.

## Layout

`features/<area>/<name>.feature`, and `features/proof.json` (the script writes it).

```gherkin
Feature: Search

  @id:search.find
  Rule: A member finds a page by a word in its title

  @id:search.speed @sla @source:RFP-5.2 @max-age:30
  Rule: Search answers in under 2 seconds for 95% of requests at 100 users
```

One rule is one line, in the person's words. The test holds the detail. Add an
`Example:` below a rule only when the person wants those words agreed too.
`@draft` = not agreed yet, so no proof is needed. `@planned` = agreed, but not built
yet: the words are protected, and no proof is needed until you build it.

Do not write code paths in a rule: they become wrong when code moves. The guide of
the repo (`AGENTS.md`) says where code is. Start the name of each test with the rule
id, so that a search for the id finds the test.

## Which rules to write

Rules are optional. Write one only if the person would be upset when it broke
without a warning, or a client, an SLA, money or security depends on it. All other
work has only tests. Never delete a rule because its test passes: delete it when
the feature goes, in the same change, with the person's yes. Do not make an archive.

## Work

The script is `scripts/capmap.py`, beside this file.

1. **Find** the rule for the change: `capmap.py list <word>` (part of a file path,
   id or title). It prints 10 rules and a count of the rest. Try a second word before you say that there is no rule. Do not read all the `.feature` files. A change with no visible behaviour
   (wording, refactor) needs no rule.
2. **New or changed words:** if the person's request already says a new rule, write
   it in their words and tell them. Otherwise show the exact words and wait for a
   yes. Never change, remove or weaken an agreed rule without one. A protected
   subject (money, data deletion, security, legal text) needs that yes even when
   the request states the rule.
3. **Build** with your usual skills.
4. **Prove:** `capmap.py prove <id> -- <test command>`. It records only a pass.
   First see the test fail without the behaviour.
   Make the command run that one test. The script refuses output such as "0 tests",
   but not all test tools say it: check that at least one ran.
   For a `@planned` rule, then remove `@planned`. That needs no new yes.
   Proof that CI cannot run (load test, monitoring): `capmap.py prove <id> --file
   <report>`, with the measured number in the report. An edit to the report makes
   the proof stale.
5. **Check:** `capmap.py check`. It runs each proof command again. Report each line
   it prints, as it is. `--cached` skips the commands, so say that you used it.
   `--base <ref>` also fails on each new, changed or removed agreed rule, and on a
   proof that was replaced. It prints an approval for that exact change, and runs no
   proof command until the person approved each one. Never pass `--approve` or `--approved`, add a
   label or remove `@draft` without the person's yes.

## SLAs

An SLA is a rule tagged `@sla`, not a document. It needs a number and condition in
its words, `@source:<line in the contract or RFP>`, and proof. Proof older than
`@max-age` days (default 30) is stale.
An SLA with no measurement keeps the check red: tell the person that.

## New project

Ask the person for three to ten things that must not break. Write only those, as
`@draft` until they agree. Do not invent rules from the code and call them agreed.

To add the check to CI, read `assets/ci.yml`.
