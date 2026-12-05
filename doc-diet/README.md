# doc-diet

Walk a repo's docs one by one and make them smaller and clearer.

The skill does six things. It measures docs with a scanner. It maps what each
doc is for. It reads every doc against a list of weaknesses. It gives each fact
one home. It cuts in small steps, with the history read first. It keeps a cut
only if the next reader is better off.

```text
/doc-diet docs
```

## Which skill do I use?

| You want to | Use |
|---|---|
| Clean up docs: weak, stale, repeated, overlapping | `doc-diet` |
| Remove code slop, with the same behaviour | `subtract` |
| Trim bloated or weak tests | `test-diet` |
| Find the root cause of a fault | `5-whys` |
| Run a big clean-up as a staged multi-agent job | `flowcode`, with `doc-diet` in the brief |

`doc-diet` never writes new docs. It also never edits text that a person owns.
It reads the repo's own rules first to find that text, and the scanner hashes
each protected block so a change is caught.

## The scanner

```bash
python3 doc-diet/skills/doc-diet/scripts/doc_scan.py --root /path/to/repo [paths]
python3 doc-diet/skills/doc-diet/scripts/doc_scan.py --root . --json > before.json
python3 doc-diet/skills/doc-diet/scripts/doc_scan.py --root . --compare before.json --fail-on-worse
python3 doc-diet/skills/doc-diet/scripts/doc_scan.py --root . --batches 15000
```

It needs Python 3.9 or later. It reads files and changes none. It exits with 2
when the root or a path does not exist, or when no doc matches. It reports:

- size of each doc, and how much of it is protected;
- repeated paragraphs (`--min-words` sets the shortest);
- pairs of docs that share long runs of the same words;
- broken links, including headings that do not exist, and `paths` in
  backticks that point at missing files;
- orphan docs (`--skip-orphan GLOB` for docs that a tool loads by name);
- empty sections, to-do markers, very long paragraphs and docs with no title;
- before and after totals with `--compare`. It exits with 3 when a protected
  block changed or went, with 4 under `--fail-on-worse` when links, paths,
  orphans, empty sections or titles got worse, and with 2 when the two runs
  used different flags;
- reader batches with `--batches WORDS`.

Text is protected when the italic line in brackets under a heading starts
with `human` or `author:`, or says `protected`. The section ends at the next
heading of the same or a higher level. Pass `--protect-marker REGEX` for the
repo's own marker, and `--agent-notes REGEX` for the line that starts the
agent's own notes inside a protected section (not hashed, so an agent may add
one), and `--protect GLOB` to protect whole docs. Pass
`--exclude GLOB` for generated, vendored or tool-read docs. Text that appears
in more than 8 docs (`--template-docs`) is listed as template text, not as a
cut. The scanner counts protected text but never offers it as a cut.
Each row is a place to look. Read the doc before you cut. Known limits:
Setext headings (`===` underlines) are not read, and a link inside raw HTML is
not checked.

Tests for the scanner: `python3 -m unittest discover -s doc-diet/skills/doc-diet/tests`.

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install doc-diet@content-skills
```

### Cursor / Codex / other hosts

```bash
ln -s /path/to/content-skills/doc-diet/skills/doc-diet \
  ~/.cursor/skills/doc-diet
```

## Licence

MIT. An original skill. Its sorting of docs by the reader's question is a
common idea in documentation practice (for example the Diataxis framework).
Nothing is copied.
