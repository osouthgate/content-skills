#!/usr/bin/env python3
"""Report where a test suite carries weight it does not need. It changes nothing.

Signals:
  1. size: test lines against production lines, in total and per file pair;
  2. weak tests: no assertion, sleeps, or more mock set-up than assertions;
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
SKIP_DIRS = {
    "node_modules", "vendor", "dist", "build", "out", "target", "__pycache__", ".git",
    "fixtures", "__snapshots__", ".next", "coverage", ".venv", "venv",
}
TEST_NAME = re.compile(r"(\.test\.|\.spec\.|(^|/)test_[^/]*$|_test\.[a-z]+$)")
TEST_DIR = re.compile(r"(^|/)(tests?|__tests__|e2e|spec)/")
SUPPORT_NAME = re.compile(r"(testkit|-kit\.|helpers?\.|fixtures?\.|factory|fakes?\.|mocks?\.|support|conftest\.py)")

TEST_START = [
    re.compile(r"^\s*(?:test|it)(?:\.\w+)*\s*\(\s*(['\"`])(.+?)\1"),
    re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)\s*\(()"),
    re.compile(r"^func\s+(Test\w+)\s*\(()"),
]
ASSERT = re.compile(r"\bassert\w*\b|\bexpect\s*\(|\.should\b|\bt\.(?:is|equal|deepEqual|true|false|throws)\w*\(|\bt\.(?:Error|Fatal)\w*\(|\.\s*to(?:Be|Equal|Have|Match|Throw|Contain)\w*\(|\.waitFor\s*\(")
SLEEP = re.compile(r"\bsetTimeout\s*\(|\bsleep\s*\(|time\.sleep|\bawait\s+delay\(|Thread\.sleep")
MOCK = re.compile(r"\bmock\.(?:fn|method|module)|\bjest\.(?:fn|mock|spyOn)|\bvi\.(?:fn|mock|spyOn)|\bMagicMock\b|\bpatch\s*\(|\bsinon\.(?:stub|spy)")
FUNC_DEF = [
    re.compile(r"^(?:export\s+)?(?:async\s+)?function\s*\*?\s*(\w+)\s*[(<]"),
    re.compile(r"^(?:export\s+)?const\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>)"),
    re.compile(r"^(?:async\s+)?def\s+(\w+)\s*\("),
    re.compile(r"^func\s+(\w+)\s*\("),
]
SKIPPED = re.compile(r"\bskip\b|\.skip\(|\bxit\b|\bxtest\b|@(?:pytest\.mark\.)?skip|\bt\.Skip")
STRING = re.compile(r"(['\"`])(?:\\.|(?!\1).)*\1")
NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")


def is_test(path):
    return bool(TEST_NAME.search(path) or TEST_DIR.search(path))


def is_support(path):
    return bool(SUPPORT_NAME.search(os.path.basename(path)))


def list_files(root, paths):
    found = []
    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, check=True,
        ).stdout.decode("utf-8", "replace")
        found = [p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in SKIP_DIRS]
            for f in fn:
                found.append(os.path.relpath(os.path.join(dp, f), root))
    keep = []
    for rel in sorted(set(found)):
        parts = rel.split("/")
        if os.path.splitext(rel)[1] not in CODE_EXT or rel.endswith((".min.js", ".d.ts")):
            continue
        if any(p in SKIP_DIRS for p in parts[:-1]):
            continue
        if paths and not any(rel == p or rel.startswith(p.rstrip("/") + "/") for p in paths):
            continue
        if os.path.isfile(os.path.join(root, rel)):
            keep.append(rel)
    return keep


def read_lines(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as fh:
        return fh.read().splitlines()


def split_tests(lines):
    """Cut a file into tests. A test runs from its start line to the next test start."""
    starts = []
    for i, line in enumerate(lines):
        for rx in TEST_START:
            m = rx.match(line)
            if m:
                title = m.group(2) or m.group(1)
                starts.append((i, title))
                break
    tests = []
    for k, (i, title) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        tests.append({"title": title, "start": i + 1, "body": lines[i:end]})
    return tests


def shape_hash(body):
    """Hash a test body with titles, strings and numbers removed."""
    text = "\n".join(body[1:])
    text = STRING.sub("S", text)
    text = NUMBER.sub("N", text)
    text = re.sub(r"\s+", " ", text).strip()
    return hashlib.sha1(text.encode()).hexdigest(), len(text)


def source_for(test_rel, prod_files):
    """Find the production file that a test file covers, by name."""
    d, base = os.path.split(test_rel)
    stem = re.sub(r"(\.test|\.spec|_test)(?=\.[a-z]+$)", "", base)
    stem = re.sub(r"^test_", "", stem)
    for cand in (os.path.join(d, stem),):
        if cand in prod_files:
            return cand
    root_stem = os.path.splitext(stem)[0]
    for p in prod_files:
        if os.path.dirname(p) == d and os.path.splitext(os.path.basename(p))[0] == root_stem:
            return p
    return None


def audit(root, paths, long_lines, min_shape_chars, extra_assert=None):
    assert_rx = re.compile(ASSERT.pattern + "|" + extra_assert) if extra_assert else ASSERT
    files = list_files(root, paths)
    test_files = [f for f in files if is_test(f) and not is_support(f)]
    support_files = [f for f in files if is_support(f)]
    prod_files = {f for f in files if not is_test(f) and not is_support(f)}

    prod_lines = sum(len(read_lines(root, f)) for f in prod_files)
    test_lines = sum(len(read_lines(root, f)) for f in test_files)
    support_lines = sum(len(read_lines(root, f)) for f in support_files)

    no_assert, skipped, sleeps, mock_heavy, long_tests = [], [], [], [], []
    shapes = collections.defaultdict(list)
    count = 0
    pairs = []
    for rel in test_files:
        lines = read_lines(root, rel)
        src = source_for(rel, prod_files)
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
            if SKIPPED.search("\n".join(t["body"][:3])):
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

    same_shape = [
        {"count": len(v), "tests": v}
        for v in shapes.values() if len(v) > 1
    ]
    same_shape.sort(key=lambda r: -r["count"])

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


def render(res, top, long_lines):
    t = res["totals"]
    out = ["# Test audit", ""]
    out.append(
        "%d tests in %d files. Test lines: %d. Test-support lines: %d. Production lines: %d. Ratio: %s."
        % (t["tests"], t["test_files"], t["test_lines"], t["support_lines"], t["production_lines"], t["test_to_production"])
    )
    out += ["", "## Test files over twice the size of their source", ""]
    out += [
        "- `%s`: %d lines for %d lines in `%s` (%sx)"
        % (p["test"], p["test_lines"], p["source_lines"], p["source"], p["ratio"]) for p in res["oversized_pairs"][:top]
    ] or ["- none"]
    out += ["", "## Tests with no assertion", "", "The test may assert through a helper. Pass `--assert-pattern` with the helper name, or read the test.", ""]
    out += ["- `%s:%d` %s" % (w["file"], w["line"], w["title"]) for w in res["no_assertion"][:top]] or ["- none"]
    out += ["", "## Skipped tests", "", "A test that is always skipped proves nothing: fix it or delete it. A test skipped only when a setting is missing can stay.", ""]
    out += ["- `%s:%d` %s" % (w["file"], w["line"], w["title"]) for w in res["skipped"][:top]] or ["- none"]
    out += ["", "## Tests that sleep", ""]
    out += ["- `%s:%d` %s" % (w["file"], w["line"], w["title"]) for w in res["sleeps"][:top]] or ["- none"]
    out += ["", "## Tests with more mock set-up than assertions", ""]
    out += [
        "- `%s:%d` %s (%d mocks, %d assertions)" % (w["file"], w["line"], w["title"], w["mocks"], w["assertions"])
        for w in res["mock_heavy"][:top]
    ] or ["- none"]
    out += ["", "## Tests with the same shape", "", "Each group has the same body once strings and numbers are removed. Try a table.", ""]
    for g in res["same_shape"][:top]:
        out.append("- %d tests: %s" % (g["count"], ", ".join("`%s:%d`" % (w["file"], w["line"]) for w in g["tests"][:4])))
    if not res["same_shape"]:
        out.append("- none")
    out += ["", "## Helpers defined in several test-support files", ""]
    out += [
        "- `%s` in %s" % (r["name"], ", ".join("`%s`" % f for f in r["files"][:4])) for r in res["repeated_helpers"][:top]
    ] or ["- none"]
    out += ["", "## Tests over %d lines" % long_lines, ""]
    out += ["- `%s:%d` %s (%d lines)" % (w["file"], w["line"], w["title"], w["lines"]) for w in res["long_tests"][:top]] or ["- none"]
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
    res = audit(args.root, args.paths, args.long_lines, args.min_shape_chars, args.assert_pattern)
    if args.json:
        json.dump(res, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render(res, args.top, args.long_lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
