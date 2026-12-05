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

| Code | Weakness | What to look for |
|---|---|---|
| W1 | No clear purpose | You cannot say in one line who reads it and why |
| W2 | Mixed roles | A plan, a how-to and a log in one doc |
| W3 | Stale | Names a file, flag, command, number or behaviour that no longer exists. Check it against the code. |
| W4 | Contradicts another doc | Two docs give different answers. Say which is right, with evidence, or ask. |
| W5 | Vague or unverifiable | "Fast", "robust", "soon", "should work". No number, no check. |
| W6 | History in the body | "In v1 we...", "this used to...", a changelog told as prose. The record is in git. |
| W7 | Padding | Preamble, restated summaries, the same point three times, filler between steps |
| W8 | Too big | One doc or paragraph that no one reads to the end. A section that belongs in its own doc, or nowhere. |
| W9 | Dead pointer | A link, path, section number or command that does not resolve |
| W10 | No owner or status | You cannot tell if it is current, a draft or dead |
| W11 | Planned and built mixed | The doc says a thing exists, when it is only planned (or the reverse) |
| W12 | Hard to scan | A wall of text, headings that do not say what is under them, a table that should be a list |
| W13 | Copy | The same paragraph, table or list as another doc |
| W14 | Overlap | The same topic told twice in different words |
| W15 | Orphan | Nothing points at it, and no tool loads it |

W13 and W14 are the structure findings. For these, the question is where the
fact should live, not which copy to delete.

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

Stop at the first step that gives enough.

1. Dead pointers and dead markers (W9, empty sections, finished to-dos).
2. Copies (W13): keep one, link the rest.
3. Padding and history (W6, W7) inside one doc.
4. Stale text (W3, W11): fix with evidence, or cut if no one needs it.
5. Overlap (W14): merge into the home doc, or trim each to its own job.
6. Whole docs: merge, move, split or delete. This is the last step. It needs
   the history check and every inbound link updated.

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
- A protected block has the same bytes as before: `git diff` shows no change
  inside it.
- No private name, secret or session link in the diff.
