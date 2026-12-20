# Briefs for agents

Use these when you split the work. On Claude Code, `flowcode` gives the
shape: a mid model reads, a mid model cuts, a strong model reviews. A reader
must judge what is protected and check claims against code, so a cheap model
is too weak. Give each agent only what it needs. Never hand a reviewer the
builder's summary. Run at most a few agents at a time.

Put the text that must not change (step 2 of the skill) and the style rules in every brief.

## Reader (one batch of docs, read only)

> Read these docs in full: <list of paths from one batch>. They are in <repo
> path>. You change no file. Write your findings to <scratch folder>/findings-<batch
> number>.json. Give one entry for every doc in the list, even if you found
> nothing.
>
> Must not change: <protected text rules, files that tools read, style rules>.
>
> For each doc, write one entry:
> - `path`, `role`, one-line purpose, owner or status if stated;
> - `topics`: the facts and decisions it is the home of;
> - `checks`: evidence and outcomes from the
>   [instruction check](checklist.md#check-that-the-instructions-work), or why
>   no checks apply;
> - `findings`: each with weakness code (W1 to W15 from references/checklist.md),
>   the line numbers, a quote of the evidence, the proposed action, the risk
>   (low, medium, high) and whether the lines are protected;
> - `keep`: what in this doc must survive any cut (decisions, reasons, open
>   questions, cited numbers).
>
> Keep unverified claims visible even when there are no findings. Do not fix
> anything. Return JSON, one object per doc.

## Cutter (one PR)

> Make this one change in <repo path>, on branch <branch>: <one kind of change,
> with the list of docs and the findings it fixes>.
>
> Must not change: <as above>. Do not edit protected text. Do not change meaning.
>
> Before you cut, read the history of each file you remove or trim, and search
> the repo for its path, title and section numbers. After you cut, fix every
> inbound link and citation, run <doc checks> and the scanner, and compare with
> <baseline json>. Return the diff summary, the compare table, the history you
> read, and anything you left alone and why.

## Reviewer (one PR, strong model, no builder summary)

> You have the diff of this change and the repo. You do not have the builder's
> notes. Judge the diff only.
>
> For each removed or changed passage, answer:
> 1. Did a decision, a reason, an open question, a number or a warning go? Where
>    does it live now?
> 2. Does any link, path, anchor or section number in the repo still point at
>    removed text? Search for it.
> 3. Did the change touch protected text? Compare the bytes.
> 4. Do two docs now disagree?
> 5. Is the reader better off? Say for whom.
> 6. Can the reader still follow an affected procedure from its prerequisites
>    through to the stated result? Check against the current behaviour.
>
> Return a list of problems, each with the file, the lines and the evidence.
> List unverified claims separately.
> Say "none found" only after you have searched for each item above.
