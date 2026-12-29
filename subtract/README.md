# subtract

Make a code base smaller and simpler without changing what it does.

The skill does five things. It measures slop with a scanner. It reads the git
history before each deletion. It pins current behaviour. It cuts dead,
duplicated and forwarding code. It keeps a cut only if the code is easier to
read afterwards.

```text
/subtract src/server
```

For an explicit repository-wide pass, run `/subtract --whole-repo` from
within the target repository. It maps the behaviour the project must keep,
then looks for whole subsystems that can be removed or reduced. Larger
refactors can optionally compare how two fresh agents make the same change
on the before and after versions. See the [whole-repo guide](skills/subtract/references/whole-repo.md).

## Which skill do I use?

| You want to | Use |
|---|---|
| Remove code slop, with the same behaviour | `subtract` |
| Trim bloated or weak tests | `test-diet` |
| Find the root cause of a fault | `5-whys` |
| Clean up docs: weak, stale, repeated | `doc-diet` |
| A quick tidy of the diff you just wrote | The built-in `simplify` skill |
| Make CI faster | `ci-optimiser` |

`subtract` asks why a design is the way it is, by reading history. It does not
trace the cause of a failure. For that, use `5-whys`.

## The scanner

```bash
python3 subtract/skills/subtract/scripts/slop_scan.py --root /path/to/repo [paths]
python3 subtract/skills/subtract/scripts/slop_scan.py --root . --json
```

It needs Python 3.9 or later. It reads files and changes none. It exits with
2 when the root or a path does not exist, or when nothing matches. It reports:

- duplicate windows: runs of 8 meaningful lines that appear more than once
  (`--window` changes the length). Test files are left out. Pass
  `--include-tests` to count them;
- production files over 600 lines (`--max-lines`);
- one function name defined in several files;
- functions that only forward to another function with the same arguments.

Each row is a place to look. Read the code before you cut.

## The function walk

```bash
python3 subtract/skills/subtract/scripts/fn_walk.py --root /path/to/repo [paths] --batches /tmp/walk
```

It lists every function in TypeScript, JavaScript and Python production files
and counts who uses each one. It flags functions that nothing uses, functions
that only tests use, exports that are used only in their own file, and
functions with the same body, the same shape or a near copy elsewhere.
`--batches DIR` writes one table per folder for a reviewer to walk, and a
`manifest.json` of what each table holds. It changes no source file. `--json` gives the rows to a script.

Tests for both scanners: `python3 -m unittest discover -s subtract/skills/subtract/tests`.

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install subtract@content-skills
```

### Cursor / Codex / other hosts

```bash
ln -s /path/to/content-skills/subtract/skills/subtract \
  ~/.cursor/skills/subtract
```

## Licence

MIT. The principles are adapted from pstack by Lauren Tan (MIT). See
[NOTICE.md](NOTICE.md).
