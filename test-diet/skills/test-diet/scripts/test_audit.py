#!/usr/bin/env python3
"""Report where a test suite carries weight it does not need. It changes nothing.

Signals:
  1. size: test lines against production lines, in total and per file pair;
  2. weak tests: no assertion, skipped, sleeps, or more mock set-up than assertions;
  3. same-shape tests: tests whose body is identical once the literals are removed
     (a table or a parametrised test would say the same in less space);
  4. repeated helpers: one helper name defined in several test-support files;
  5. long tests.

A signal is a place to look. Prove a test is weak with the two-edit check in
SKILL.md before you delete it. Python 3.9 or later, standard library only.
"""
import argparse
import collections
import hashlib
import json
import os
import re
import subprocess
import sys

CODE_EXT = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".go", ".rs", ".java", ".kt", ".rb", ".cs", ".php"}
FAMILY = {
    ".ts": "js", ".tsx": "js", ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js",
    ".py": "py", ".go": "go", ".rs": "rs", ".java": "java", ".kt": "kt", ".rb": "rb", ".cs": "cs", ".php": "php",
}
SKIP_DIRS = {
    "node_modules", "vendor", "dist", "build", "out", "target", "__pycache__", ".git",
    "fixtures", "__snapshots__", ".next", "coverage", ".venv", "venv",
}
TEST_NAME = re.compile(r"(\.test\.|\.spec\.|(^|/)test_[^/]*$|_test\.[a-z]+$)")
TEST_DIR = re.compile(r"(^|/)(tests?|__tests__|e2e|spec)/")
TEST_KIT = re.compile(r"(testkit|[-_]kit\.|conftest\.py$|\.fixtures?\.|\.fakes?\.|\.mocks?\.)")
TEST_SUPPORT_NAME = re.compile(r"(helpers?|fixtures?|factory|factories|fakes?|mocks?|support)\.")

TEST_START = [
    re.compile(r"^\s*(?:test|it)(?:\.\w+)*\s*\(\s*(['\"`])(.+?)\1"),
    re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)\s*\(()"),
    re.compile(r"^func\s+(Test\w+)\s*\(()"),
]
TEST_OPEN_ONLY = re.compile(r"^\s*(?:test|it)(?:\.\w+)*\s*\(\s*$")
TITLE_LINE = re.compile(r"^\s*(['\"`])(.+?)\1")
ASSERT = re.compile(
    r"\bassert\w*\b|\bexpect\b|\.should\b|\bt\.(?:is|equal|deepEqual|true|false|throws|Fail|Run)\w*|"
    r"\bt\.(?:Error|Fatal)\w*\(|\.\s*to(?:Be|Equal|Have|Match|Throw|Contain)\w*\(|\.waitFor\s*\(|"
    r"\bpytest\.raises\b|\brequire\.\w+|\.rejects\b|\.resolves\b|\bself\.fail\w*\("
)
SLEEP = re.compile(r"\bsetTimeout\s*\(|\bsleep\s*\(|time\.sleep|\bawait\s+delay\(|Thread\.sleep")
MOCK = re.compile(r"\bmock\.(?:fn|method|module)|\bjest\.(?:fn|mock|spyOn)|\bvi\.(?:fn|mock|spyOn)|\bMagicMock\b|\bpatch\s*\(|\bsinon\.(?:stub|spy)")
SKIPPED = re.compile(
    r"\bskip\s*:|\.skip\s*\(|\bxit\s*\(|\bxtest\s*\(|\.todo\s*\(|@(?:pytest\.mark\.)?skip|unittest\.skip|\bt\.Skip\w*\("
)
FUNC_DEF = [
    re.compile(r"^(?:export\s+)?(?:async\s+)?function\s*\*?\s*(\w+)\s*[(<]"),
    re.compile(r"^(?:export\s+)?const\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>)"),
    re.compile(r"^(?:async\s+)?def\s+(\w+)\s*\("),
    re.compile(r"^func\s+(\w+)\s*\("),
]
STRING = re.compile(r"(['\"`])(?:\\.|(?!\1).)*\1")
NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")


def is_test(path):
    return bool(TEST_NAME.search(path) or TEST_DIR.search(path))


def is_support(path):
    """A test kit by name anywhere, or a helper-like name inside a test folder.
    A production file that is named helpers.ts is not test support."""
    base = os.path.basename(path)
    return bool(TEST_KIT.search(base) or (TEST_DIR.search(path) and TEST_SUPPORT_NAME.search(base)))


# Set by git hooks and some tools. They would point `git ls-files` at another repository.
GIT_PLACE = {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
             "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX"}


def git_env():
    return {k: v for k, v in os.environ.items() if k not in GIT_PLACE}


def through_symlink(root, rel):
    """True when rel, or a folder above it, is a symlink. Git can still list files behind one."""
    parts = rel.split("/")
    return any(os.path.islink(os.path.join(root, *parts[:i + 1])) for i in range(len(parts)))


def read_inside(root, rel):
    """Read a file under root as text. Each folder is opened without following a symlink, so one
    that is swapped in after the listing is refused too."""
    parts = rel.replace(os.sep, "/").split("/")
    if ".." in parts or os.path.isabs(rel):
        raise OSError("not a path under the root: %s" % rel)
    if os.open not in os.supports_dir_fd:  # Windows
        if through_symlink(root, "/".join(parts)):
            raise OSError("a symlink leads to %s" % rel)
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for i, part in enumerate(parts):
            kind = os.O_DIRECTORY if i < len(parts) - 1 else os.O_NONBLOCK
            below = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | kind, dir_fd=fd)
            os.close(fd)
            fd = below
        with os.fdopen(fd, encoding="utf-8", errors="replace", closefd=False) as fh:
            return fh.read()
    finally:
        os.close(fd)


def clean_paths(root, paths):
    """Turn each path into a path relative to the root. Return (paths, missing)."""
    out, missing = [], []
    base = os.path.abspath(root)
    for p in paths:
        cands = [p] if os.path.isabs(p) else [os.path.join(base, p), os.path.abspath(p)]
        hit = next((c for c in cands if os.path.exists(c)), None)
        if hit is None:
            missing.append(p)
            continue
        rel = os.path.relpath(os.path.abspath(hit), base)
        if rel.startswith("..") or through_symlink(base, rel.replace(os.sep, "/")):
            missing.append(p)
        else:
            out.append("" if rel == "." else rel.replace(os.sep, "/"))
    return out, missing


def list_files(root, paths):
    """Return (files, paths left out because a symlink leads there)."""
    paths, _ = clean_paths(root, paths)
    found = []
    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, check=True, env=git_env(),
        ).stdout.decode("utf-8", "replace")
        found = [p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in SKIP_DIRS]
            for f in fn + [d for d in dn if os.path.islink(os.path.join(dp, d))]:
                found.append(os.path.relpath(os.path.join(dp, f), root))
    keep, not_scanned = [], []
    for rel in sorted(set(found)):
        full = os.path.join(root, rel)
        linked_folder = os.path.islink(full) and os.path.isdir(full)
        parts = rel.split("/")
        if not linked_folder and (os.path.splitext(rel)[1] not in CODE_EXT or rel.endswith((".min.js", ".d.ts"))):
            continue
        if any(p in SKIP_DIRS for p in (parts if linked_folder else parts[:-1])):
            continue
        if paths and not any(p == "" or rel == p or rel.startswith(p.rstrip("/") + "/") for p in paths):
            continue
        if through_symlink(root, rel):
            not_scanned.append(rel)
        elif os.path.isfile(full):
            keep.append(rel)
    return keep, not_scanned


def read_lines(root, rel):
    return read_inside(root, rel).splitlines()


def indent_of(line):
    return len(line) - len(line.lstrip())


def paren_depth(line):
    return line.count("(") - line.count(")")


def find_end(lines, i):
    """Return the index of the last line of the test that starts at line i.

    A Python test ends where the indent falls back, after the header. Triple-quoted
    strings and comment lines do not count. Any other language ends at the bracket
    that closes the test call or function, found by counting brackets while it
    skips strings, template literals and comments. Code after that line is not part
    of the test."""
    if lines[i].lstrip().startswith(("def ", "async def ")):
        return find_end_indent(lines, i)
    return find_end_brackets(lines, i)


def find_end_indent(lines, i):
    n = indent_of(lines[i])
    j = i
    depth = paren_depth(lines[i])
    while depth > 0 and j + 1 < len(lines):
        j += 1
        depth += paren_depth(lines[j])
    triple = None
    for k in range(j + 1, len(lines)):
        line = lines[k]
        if triple:
            if line.count(triple) % 2 == 1:
                triple = None
            continue
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if indent_of(line) <= n:
            return k - 1
        for q in ('"""', "'''"):
            if line.count(q) % 2 == 1:
                triple = q
    return len(lines) - 1


REGEX_AFTER = "(,=:[!&|?{};+-*%<>~^"
REGEX_WORD = re.compile(r"\b(return|typeof|case|void|delete|throw|yield|await|in|of)\s*$")


def regex_end(line, c):
    """If a regular expression literal starts at line[c], return the index after it."""
    j = c + 1
    in_class = False
    while j < len(line):
        ch = line[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        elif ch == "/" and not in_class:
            return j + 1
        j += 1
    return None


def find_end_brackets(lines, i):
    depth = 0
    started = False
    state = None  # None, a quote character, or "/*"
    prev = ""  # the last meaningful character outside strings and comments
    for k in range(i, len(lines)):
        line = lines[k]
        c = 0
        while c < len(line):
            ch = line[c]
            two = line[c:c + 2]
            if state is None:
                if two == "//":
                    break
                if two == "/*":
                    state = "/*"
                    c += 2
                    continue
                if ch == "/" and (prev == "" or prev in REGEX_AFTER or REGEX_WORD.search(line[:c])):
                    end = regex_end(line, c)
                    if end:
                        prev = "/"
                        c = end
                        continue
                if ch in "'\"`":
                    state = ch
                elif ch in "({[":
                    depth += 1
                    started = True
                elif ch in ")}]":
                    depth -= 1
            elif state == "/*":
                if two == "*/":
                    state = None
                    c += 2
                    continue
            else:
                if ch == "\\":
                    c += 2
                    continue
                if ch == state:
                    state = None
            if state is None and not ch.isspace():
                prev = ch
            c += 1
        if state in ("'", '"'):
            state = None  # a plain string cannot run past the end of its line
        if started and depth <= 0 and state is None:
            return k
    return len(lines) - 1


def starts_test(line):
    return any(rx.match(line) for rx in TEST_START)


def cap_at_next_test(lines, i, end):
    """Safety net. When bracket counting goes wrong, a test can run to the end of the
    file and hide every later test. A test never runs past the next test start that has
    the same indent or less."""
    n = indent_of(lines[i])
    for k in range(i + 1, end + 1):
        if starts_test(lines[k]) and indent_of(lines[k]) <= n:
            return k - 1
    return end


def split_tests(lines):
    """Cut a file into tests. Each test keeps only its own lines."""
    tests = []
    i = 0
    while i < len(lines):
        line = lines[i]
        title = None
        for rx in TEST_START:
            m = rx.match(line)
            if m:
                title = m.group(2) or m.group(1)
                break
        if title is None and TEST_OPEN_ONLY.match(line):
            for j in range(i + 1, min(i + 4, len(lines))):
                t = TITLE_LINE.match(lines[j])
                if t:
                    title = t.group(2)
                    break
        if title is None:
            i += 1
            continue
        end = cap_at_next_test(lines, i, find_end(lines, i))
        head = []
        k = i - 1
        while k >= 0 and lines[k].lstrip().startswith("@"):
            head.append(lines[k])
            k -= 1
        tests.append({"title": title, "start": i + 1, "body": lines[i:end + 1], "decorators": head})
        i = end + 1
    return tests


def is_skipped(t):
    """Look at the decorators and the first lines of the test, with strings removed
    so that a title such as 'skip the queue' does not count."""
    text = STRING.sub("S", "\n".join(t["decorators"] + t["body"][:3]))
    return bool(SKIPPED.search(text))


def shape_hash(body):
    """Hash a test body with titles, strings and numbers removed."""
    text = "\n".join(body[1:])
    text = STRING.sub("S", text)
    text = NUMBER.sub("N", text)
    text = re.sub(r"\s+", " ", text).strip()
    return hashlib.sha1(text.encode()).hexdigest(), len(text)


def stem_of(path):
    base = os.path.splitext(os.path.basename(path))[0]
    base = re.sub(r"(\.test|\.spec|_test)$", "", base)
    return re.sub(r"^test_", "", base)


def common_prefix(a, b):
    n = 0
    for x, y in zip(a.split("/"), b.split("/")):
        if x != y:
            break
        n += 1
    return n


def source_for(test_rel, by_stem):
    """Find the production file that a test file covers: the same name and language.
    One candidate wins. With several, the same folder wins, then the closest path.
    A tie gives no pair."""
    fam = FAMILY.get(os.path.splitext(test_rel)[1])
    cands = sorted(p for p in by_stem.get(stem_of(test_rel), []) if FAMILY.get(os.path.splitext(p)[1]) == fam)
    if not cands:
        return None
    exact = [p for p in cands if os.path.splitext(p)[1] == os.path.splitext(test_rel)[1]]
    cands = exact or cands
    if len(cands) == 1:
        return cands[0]
    tdir = os.path.dirname(test_rel)
    same = [p for p in cands if os.path.dirname(p) == tdir]
    if same:
        return same[0]
    scored = sorted(((common_prefix(tdir, os.path.dirname(p)), p) for p in cands), reverse=True)
    return scored[0][1] if scored[0][0] > scored[1][0] else None


def audit(root, paths, long_lines, min_shape_chars, extra_assert=None):
    assert_rx = re.compile(ASSERT.pattern + "|" + extra_assert) if extra_assert else ASSERT
    files, not_scanned = list_files(root, paths)
    test_files = [f for f in files if is_test(f) and not is_support(f)]
    support_files = [f for f in files if is_support(f)]
    prod_files = [f for f in files if not is_test(f) and not is_support(f)]
    by_stem = collections.defaultdict(list)
    for p in prod_files:
        by_stem[stem_of(p)].append(p)

    prod_lines = sum(len(read_lines(root, f)) for f in prod_files)
    test_lines = sum(len(read_lines(root, f)) for f in test_files)
    support_lines = sum(len(read_lines(root, f)) for f in support_files)

    no_assert, skipped, sleeps, mock_heavy, long_tests = [], [], [], [], []
    shapes = collections.defaultdict(list)
    count = 0
    pairs = []
    for rel in test_files:
        lines = read_lines(root, rel)
        src = source_for(rel, by_stem)
        if src:
            pairs.append({
                "test": rel, "source": src, "test_lines": len(lines),
                "source_lines": len(read_lines(root, src)),
            })
        for t in split_tests(lines):
            count += 1
            body = "\n".join(t["body"])
            asserts = len(assert_rx.findall(body))
            mocks = len(MOCK.findall(body))
            where = {"file": rel, "line": t["start"], "title": t["title"]}
            if is_skipped(t):
                skipped.append(where)
            elif asserts == 0:
                no_assert.append(where)
            if SLEEP.search(body):
                sleeps.append(where)
            if mocks >= 3 and mocks > asserts:
                mock_heavy.append(dict(where, mocks=mocks, assertions=asserts))
            if len(t["body"]) > long_lines:
                long_tests.append(dict(where, lines=len(t["body"])))
            h, size = shape_hash(t["body"])
            if size >= min_shape_chars:
                shapes[h].append(where)

    same_shape = sorted(({"count": len(v), "tests": v} for v in shapes.values() if len(v) > 1), key=lambda r: -r["count"])

    helpers = collections.defaultdict(set)
    for rel in support_files:
        for line in read_lines(root, rel):
            for rx in FUNC_DEF:
                m = rx.match(line)
                if m and len(m.group(1)) >= 3:
                    helpers[m.group(1)].add(rel)
    repeated = sorted(
        ({"name": n, "files": sorted(f)} for n, f in helpers.items() if len(f) > 1),
        key=lambda r: (-len(r["files"]), r["name"]),
    )
    over = sorted(
        (dict(p, ratio=round(p["test_lines"] / p["source_lines"], 1))
         for p in pairs if p["source_lines"] and p["test_lines"] > 2 * p["source_lines"]),
        key=lambda p: -p["test_lines"],
    )
    return {
        "root": os.path.abspath(root),
        "files_scanned": len(files),
        "not_scanned": not_scanned,
        "totals": {
            "tests": count,
            "test_files": len(test_files),
            "test_lines": test_lines,
            "support_lines": support_lines,
            "production_lines": prod_lines,
            "test_to_production": round((test_lines + support_lines) / prod_lines, 2) if prod_lines else None,
        },
        "oversized_pairs": over,
        "no_assertion": no_assert,
        "skipped": skipped,
        "sleeps": sleeps,
        "mock_heavy": mock_heavy,
        "same_shape": same_shape,
        "repeated_helpers": repeated,
        "long_tests": sorted(long_tests, key=lambda r: -r["lines"]),
    }


def section(out, title, rows, fmt, top, note=None):
    out += ["", "## %s" % title, "", "Found: %d." % len(rows), ""]
    if note:
        out += [note, ""]
    out += [fmt(r) for r in rows[:top]] or ["- none"]


def not_scanned_line(paths):
    more = " and %d more" % (len(paths) - 10) if len(paths) > 10 else ""
    return "Not scanned (a symlink leads there, or it could not be read): %s%s." % (", ".join("`%s`" % p for p in paths[:10]), more)


def render(res, top, long_lines):
    t = res["totals"]
    out = ["# Test audit", ""]
    out.append(
        "%d tests in %d files. Test lines: %d. Test-support lines: %d. Production lines: %d. Ratio: %s."
        % (t["tests"], t["test_files"], t["test_lines"], t["support_lines"], t["production_lines"], t["test_to_production"])
    )
    if res["not_scanned"]:
        out += ["", not_scanned_line(res["not_scanned"])]
    where = lambda w: "- `%s:%d` %s" % (w["file"], w["line"], w["title"])
    section(out, "Test files over twice the size of their source", res["oversized_pairs"],
            lambda p: "- `%s`: %d lines for %d lines in `%s` (%sx)" % (p["test"], p["test_lines"], p["source_lines"], p["source"], p["ratio"]), top,
            "A test file is paired with the source file of the same name and language.")
    section(out, "Tests with no assertion", res["no_assertion"], where, top,
            "The test may assert through a helper. Pass `--assert-pattern` with the helper name, or read the test.")
    section(out, "Skipped tests", res["skipped"], where, top,
            "A test that is always skipped proves nothing: fix it or delete it. A test skipped only when a setting is missing can stay.")
    section(out, "Tests that sleep", res["sleeps"], where, top)
    section(out, "Tests with more mock set-up than assertions", res["mock_heavy"],
            lambda w: "- `%s:%d` %s (%d mocks, %d assertions)" % (w["file"], w["line"], w["title"], w["mocks"], w["assertions"]), top)
    section(out, "Tests with the same shape", res["same_shape"],
            lambda g: "- %d tests: %s" % (g["count"], ", ".join("`%s:%d`" % (w["file"], w["line"]) for w in g["tests"][:4])), top,
            "Each group has the same body once strings and numbers are removed. Try a table.")
    section(out, "Helpers defined in several test-support files", res["repeated_helpers"],
            lambda r: "- `%s` in %s" % (r["name"], ", ".join("`%s`" % f for f in r["files"][:4])), top)
    section(out, "Tests over %d lines" % long_lines, res["long_tests"],
            lambda w: "- `%s:%d` %s (%d lines)" % (w["file"], w["line"], w["title"], w["lines"]), top)
    out += ["", "These are places to look. Prove a test is weak before you delete it."]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="*", help="limit the audit to these folders or files")
    ap.add_argument("--root", default=".", help="repository root (default: current folder)")
    ap.add_argument("--long-lines", type=int, default=60, help="a test longer than this is listed (default 60)")
    ap.add_argument("--min-shape-chars", type=int, default=80, help="shortest body that counts for same-shape groups (default 80)")
    ap.add_argument("--assert-pattern", default=None, help="extra regex that counts as an assertion, for example a project helper")
    ap.add_argument("--top", type=int, default=10, help="rows per section (default 10)")
    ap.add_argument("--json", action="store_true", help="print JSON, not Markdown")
    args = ap.parse_args(argv)
    if args.assert_pattern:
        try:
            re.compile(args.assert_pattern)
        except re.error as err:
            ap.error("--assert-pattern is not a valid regex: %s" % err)
    if not os.path.isdir(args.root):
        sys.stderr.write("test_audit: root is not a folder: %s\n" % args.root)
        return 2
    _, missing = clean_paths(args.root, args.paths)
    if missing:
        sys.stderr.write("test_audit: path not found under the root, or behind a symlink: %s\n" % ", ".join(missing))
        return 2
    try:
        res = audit(args.root, args.paths, args.long_lines, args.min_shape_chars, args.assert_pattern)
    except OSError as err:  # a file went, or became a symlink, during the scan
        sys.stderr.write("test_audit: could not read a file: %s\n" % err)
        return 2
    if res["files_scanned"] == 0:
        sys.stderr.write("test_audit: no source files matched. Check --root and the paths.\n")
        return 2
    if args.json:
        json.dump(res, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render(res, args.top, args.long_lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
