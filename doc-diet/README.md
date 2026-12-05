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
It reads the repo's own rules first to find that text.

## The scanner

```bash
python3 doc-diet/skills/doc-diet/scripts/doc_scan.py --root /path/to/repo [paths]
python3 doc-diet/skills/doc-diet/scripts/doc_scan.py --root . --json > before.json
python3 doc-diet/skills/doc-diet/scripts/doc_scan.py --root . --compare before.json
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
- before and after totals with `--compare`.

Text is protected when a section starts with an italic line such as
`*(human)*` or one that says `protected`. Pass `--protect GLOB` to protect
whole docs. The scanner counts protected text but never offers it as a cut.
Each row is a place to look. Read the doc before you cut.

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
