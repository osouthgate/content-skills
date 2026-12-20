# code-optimiser

Make a code area faster, correctly cached and harder to attack, with the same
behaviour. Prove each change with a number or a test.

The skill does six things. It takes a baseline. It runs a scanner. It checks
the OWASP Top 10:2025 list. It confirms each finding by reading the code. It
fixes one finding at a time, with a test or a before and after number. It
measures again.

```text
/code-optimiser src/server
/code-optimiser --only security
```

Three lenses, in this order: security, then the cost of work (algorithms,
queries, I/O, memory), then caching. A cache is the last step, not the first.

## Which skill do I use?

| You want to | Use |
|---|---|
| Faster, better cached or safer code | `code-optimiser` |
| Less code, same behaviour | `subtract` |
| Fewer or steadier tests | `test-diet` |
| Faster CI, CI caches, CI cost | `ci-optimiser` |
| The root cause of one fault | `5-whys` |
| A staged multi-agent run of the work | `flowcode` |
| Bugs or security in one diff | built-in `code-review` or `security-review` |
| Prompt caching for Claude API calls | `claude-api` |

## The scanner

```bash
python3 code-optimiser/skills/code-optimiser/scripts/opt_scan.py --root /path/to/repo [paths]
python3 code-optimiser/skills/code-optimiser/scripts/opt_scan.py --root . --only security --per-rule 50 --json
```

It needs Python 3.9 or later. It reads files and changes none. It prints
no matched text, so a hit on a secret does not leak it. It exits with 2 when
the root or a path does not exist, or when it finds no source files. Zero
signals is exit 0. Test files are
left out (`--include-tests` scans them). Scripts, tools and eval folders are
left out of the performance rules.

| Group | Signals |
|---|---|
| `perf` | database or network call in a loop (N+1, also ORM `objects.` calls), blocking call in `async def`, sync hash or compress, linear search in a loop, `reduce` that copies, `SELECT *`, query with no filter or limit, leading-wildcard `LIKE`, JSON deep copy, sync I/O, timer never cleared, regex built from input |
| `cache` | cache that only grows (also `@cache` and `maxsize=None`), cache key with no user or tenant part, `lru_cache` on a method, `public` or `s-maxage` cache header |
| `security` | OWASP Top 10:2025 ids A01 to A10: SSRF, path traversal, mass assignment, CORS, TLS off, cookie flags, supply chain (lock file, loose versions, install scripts, unpinned actions, `pull_request_target`, `curl \| sh`), weak hash and random, secrets, timing compares, token-shaped values, secret-like names in browser bundles, open redirect, zip slip, SQL, shell, `eval`, XSS, JWT, unsafe load, logged secrets, empty `catch`, fail-open `catch`, no timeout |

Each row is a place to look, not a verdict. The scanner matches text. It does
not follow data or run code. Read the code before you act.

Run the scanner tests and the offline page-read example with:

```sh
python3 -m unittest discover -s code-optimiser/skills/code-optimiser/tests
```

## Install

### Claude Code

```bash
claude plugin marketplace add osouthgate/content-skills
claude plugin install code-optimiser@content-skills
```

### Codex or Cursor

From the repository root, link the skill into the host’s skills folder.
For Cursor, replace `~/.codex` with `~/.cursor`.

```sh
mkdir -p ~/.codex/skills
ln -s "$PWD/code-optimiser/skills/code-optimiser" ~/.codex/skills/
```

Check that `code-optimiser` appears in a fresh session before relying on it.

## Licence

MIT. The first outline came from an example skill in a CC BY-SA 4.0
repository. No text was copied. See [NOTICE.md](NOTICE.md).
