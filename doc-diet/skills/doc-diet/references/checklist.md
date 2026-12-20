# Checklist

## Doc roles

Give each doc one role. A doc with two roles is a split candidate.

| Role | Reader's question | Keep it | Typical weakness |
|---|---|---|---|
| Reference | "How is it?" | Current, exact, short | Stale, or mixed with plans |
| How-to | "How do I do X?" | Steps that work today | Steps that skip a step, or old paths |
| Plan or spec | "What are we going to build, and why?" | Until it is built, then trim to the decisions | Lives on after it ships, then lies |
| Research or note | "What did we learn?" | Dated, with its sources | Reads like a current fact |
| Decision record | "Why did we choose this?" | Never rewrite the reason | Copied into three other docs |
| Status or log | "Where are we?" | Only while the work runs | Never updated, so wrong |
| Index | "Where is it?" | Lists what exists, and only that | Lists docs that are gone |
| Template or generated | "Fill this in" or "Do not edit" | Leave alone | Counted as a real doc by mistake |

## Weaknesses

Use the code in the finding, so the PR can say which kind it fixed.

W1, W2, W5, W10 and W12 need a rewrite or a decision from a person. Report
them. Do not fix them unasked.

| Code | Weakness | What to look for |
|---|---|---|
| W1 | No clear purpose | You cannot say in one line who reads it and why |
| W2 | Mixed roles | A plan, a how-to and a log in one doc |
| W3 | Stale or wrong | A wrong limit, missing prerequisite, obsolete control, or instruction that fails on the stated route. |
| W4 | Contradicts another doc | Two docs give different answers. Say which is right, with evidence, or ask. |
| W5 | Vague or unverifiable | "Fast", "robust", "soon", "should work". No number, no check. |
| W6 | History in the body | "In v1 we...", "this used to...", a changelog told as prose. The record is in git. |
| W7 | Padding | Preamble, restated summaries, the same point three times, filler between steps |
| W8 | Too big | A doc over 6,000 words or a block over 220 words (the scanner's limits). A section that belongs in its own doc, or nowhere. |
| W9 | Dead pointer | A link, path, section number or command that does not resolve |
| W10 | No owner or status | You cannot tell if it is current, a draft or dead |
| W11 | Planned and built mixed | The doc says a thing exists, when it is only planned (or the reverse) |
| W12 | Hard to scan | A wall of text, headings that do not say what is under them, a table that should be a list |
| W13 | Copy | The same paragraph, table or list as another doc |
| W14 | Overlap | The same topic told twice in different words |
| W15 | Orphan | Nothing points at it, and no tool loads it |

W13 and W14 are the structure findings. For these, the question is where the
fact should live, not which copy to delete.

## Check that the instructions work

Follow each in-scope guide from its stated starting conditions to its expected
result. Check the steps, prerequisites, limits and control names that determine
whether the reader can succeed. Check other factual claims against their sources.
Use the current command entry point, the setting or validation it uses, or the
actual control in the relevant screen and state. A matching heading, link or
second guide cannot establish what the product does.

Use code or a rendered control when it settles the claim. If execution is
needed, inspect the command first and run it only if authorised, in an isolated
workspace with fictional data. Never run a live write, spend money or use real
credentials to check a guide.

Record the doc lines, expected result, and one of these outcomes for each check:

- **Verified:** cite the code and configuration that enforce it, or the run and
  its observed result. Record any conditions the evidence depends on.
- **Contradicted:** cite the actual behaviour and name what the guide gets wrong.
- **Unverified:** record what evidence is missing or why the check could not run.
  Keep this visible in the final report. Leave the claim unchanged.

Report wrong protected text with its evidence. Keep the text as it is.

## Choosing the one home

For each fact that lives in more than one place, pick the home in this order:

1. The decision record or the owner's doc, if one exists.
2. The doc that the main reader of that fact opens first.
3. The doc that is shortest and most current.

The other places keep a link and, if the reader needs it, one sentence of
context. They do not keep a paraphrase of the whole thing.

A copy stays only when its readers differ and cannot follow a link (a README
that must work alone, a template). Say why in the report.

## Cut order

Do the classes in order. Each PR uses one class. Stop when the plan's goal is met.

1. Dead pointers and dead markers (W9, finished to-dos). An empty section is
   dead only if it holds no code, no table and no template slot.
2. Copies (W13): keep one, link the rest. Leave text that a template, a lint or
   a tool needs. The scanner lists it as template text.
3. Padding and history (W6, W7) inside one doc.
4. Stale text (W3, W11). Fix a fact only with evidence from the code or from
   the owner's doc, in its own PR. If you cannot check it, mark it. Do not fix
   it.
5. Overlap (W14): merge into the home doc, or trim each doc to its own job.
   This needs the owner's yes.
6. Whole docs: merge, move, split or delete (W15). This needs the owner's yes,
   the history check, and every inbound link updated. A split moves text. It
   adds no new claims.

## What must survive a cut

- Every decision and the reason for it.
- Every open question, with its owner if the doc names one.
- Every number, name or identifier that code, tests or another doc cites.
- Every warning and every "do not".
- Anchors and section numbers that other docs cite. If you must change one,
  change every citation in the same PR.

## Checks before a PR

- The scanner's compare table shows no measure got worse without a reason.
- The repo's own doc checks pass (link check, lint, any CI job that reads docs).
- `grep -rn` for each removed path, title and section number finds nothing
  that still points at it.
- Every protected block has the same bytes as before. The scanner's `--compare`
  exits with 3 if one changed or went.
- No private name, secret or session link in the diff, in any commit message or
  in the PR body. Run the repo's own check for this.
