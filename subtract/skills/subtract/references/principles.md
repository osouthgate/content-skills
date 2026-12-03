# Principles behind subtract

These rules come from one idea: code is a cost. Every line must earn its place.
Source and licence: see `NOTICE.md` in the plugin folder.

## Subtract before you add

Remove complexity first, then build. Cut before you polish. Design for the use
you can see, not for edge cases that you imagine. A reference that has nothing
new in it is deleted, not left as a stub.

## Reader load

Reader load is the work a person does to understand code. It has two parts.

- **Layers** between the question and the answer. A wrapper with one caller, an
  adapter with one implementation and a pass-through method are layers that
  carry nothing. Inline them.
- **Hidden or changing state.** Prefer these, in order: a returned value over a
  change in place, a local over a field, a field over module state, module
  state over a global. Derive a value instead of keeping a copy in step.

State an invariant once, at the boundary. Do not repeat it in every consumer.

## One source of truth

Do not make the same decision in several places. Put it behind one function or
one table and pass the result on as a plain value. The smallest change that
solves the problem wins over a tidy one that is bigger.

## Boundaries

Validate data where it enters: command-line arguments, files, network, other
systems. Turn raw data into your own types there. Inside, trust the types, and
do not check again. Keep business rules in plain functions with no framework in
them. Keep the code that calls them thin.

Two questions. Is this data crossing a boundary right now? If not, the check is
redundant. Can this be a plain function that the outer code calls? If yes,
extract it.

## Model the domain, but only when it deletes code

A state machine, a table or a union type can replace a chain of conditions.
Use one when it removes branches or makes an invalid state impossible. Keep
plain code when the shape is clear and small. Distrust an abstraction that adds
indirection and removes nothing. A sign that you missed a model: a feature that
adds one more branch to an if-chain, or a second flag that must stay in step
with the first.

## Migrate callers, then delete the old API

When nobody outside the repository depends on the old API, change every caller
and delete the old one in the same change. Update tests to the new contract.
A test that exists only to guard the deleted code goes with it. Hand any other
test that blocks the change to test-diet.

## Slop the scanner cannot see

Look for these by reading. Each is a candidate, not a verdict.

- A class or interface with one implementation and no second one planned.
- Options and settings that have one value in practice.
- A `try` block that swallows an error and carries on.
- A check for null or undefined on a value the type already guarantees.
- A comment that repeats the line below it.
- A helper that exists in three files with small differences.
- A file with a "utils" or "helpers" name that holds unrelated things.
- A fix added where the symptom shows, not where the fault starts. If you find
  one, name the fault. Use 5-whys to trace it. Do not hide it with a cut.

## Check the history, not your memory

Before you remove something odd, read why it was added. The commit and the
pull request text often name the reason. If the record gives no reason, say so
in the commit message, and keep the cut small and separate.
