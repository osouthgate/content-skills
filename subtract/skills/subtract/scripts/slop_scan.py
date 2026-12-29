#!/usr/bin/env python3
"""Report where a code base carries slop. It reads files and changes nothing.

Four signals:
  1. duplicate windows: runs of lines that appear in more than one place;
  2. large files: production files over a line limit;
  3. repeated names: the same top-level function defined in several files;
  4. forwarding wrappers: functions whose only job is to call another function
     with the same arguments.

A signal is a place to look. It is not a verdict. Read the code before you cut.
Python 3.9 or later, standard library only.
"""
import argparse
import collections
import hashlib
import json
import os
import re
import subprocess
import sys

CODE_EXT = {
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".go", ".rs", ".java",
    ".kt", ".rb", ".swift", ".cs", ".php", ".c", ".cc", ".cpp", ".h", ".hpp",
}
SKIP_DIRS = {
    "node_modules", "vendor", "dist", "build", "out", "target", "__pycache__",
    ".git", "fixtures", "__snapshots__", ".next", "coverage", ".venv", "venv",
}
SKIP_SUFFIX = (".min.js", ".d.ts", ".lock", ".snap")
TEST_NAME = re.compile(r"(\.test\.|\.spec\.|(^|/)test_[^/]*$|_test\.[a-z]+$|(^|/)conftest\.py$)")
TEST_DIR = re.compile(r"(^|/)(tests?|__tests__|e2e|spec)/")
TEST_KIT = re.compile(r"(testkit|[-_]kit\.|conftest\.py$|\.fixtures?\.|\.fakes?\.|\.mocks?\.)")
TEST_SUPPORT_NAME = re.compile(r"(helpers?|fixtures?|factory|factories|fakes?|mocks?|support)\.")
# Lines that carry no meaning on their own, so they do not start or count in a window.
NOISE = re.compile(
    r"^[\s\)\]\}\;\,\{\(\[]*$"
    r"|^(//|#(?!include|define|if|ifdef|ifndef|endif|else|pragma|import)|/\*|\*\s|\*/|\*$)"
)
IGNORED_NAMES = {
    "main", "init", "setup", "teardown", "run", "test", "handler", "default", "render",
    "get", "set", "create", "index", "constructor", "new", "build", "start", "stop",
    "close", "open", "load", "save", "update", "delete", "list", "parse", "format",
}

FUNC_RES = {
    "js": [
        re.compile(r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)\s*[(<]"),
        re.compile(r"^(?:export\s+)?const\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>)"),
    ],
    "py": [re.compile(r"^(?:async\s+)?def\s+(\w+)\s*\(")],
    "go": [re.compile(r"^func\s+(\w+)\s*\(")],
    "rs": [re.compile(r"^(?:pub(?:\([a-z]+\))?\s+)?(?:async\s+)?fn\s+(\w+)\s*[(<]")],
}
JS_WRAPPER = re.compile(
    r"function\s+(\w+)\s*\(([^)]*)\)[^{;\n]*\{\s*return\s+(?:await\s+)?([\w.$]+)\(([^()]*)\)\s*;?\s*\}"
)
PY_WRAPPER = re.compile(
    r"^def\s+(\w+)\s*\(([^)]*)\)[^:\n]*:\s*\n\s+return\s+([\w.]+)\(([^()]*)\)\s*$", re.M
)


def lang_of(path):
    ext = os.path.splitext(path)[1]
    if ext in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}:
        return "js"
    return {".py": "py", ".go": "go", ".rs": "rs"}.get(ext)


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
    """Return (files, paths left out because a symlink leads there). Git keeps ignored files out."""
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
        if not linked_folder and (os.path.splitext(rel)[1] not in CODE_EXT or rel.endswith(SKIP_SUFFIX)):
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


def norm(line):
    return re.sub(r"\s+", " ", line.strip())


def find_duplicates(root, files, window, include_tests=False):
    """Hash each run of `window` meaningful lines. A hash seen twice marks a copy."""
    seen = collections.defaultdict(list)
    sig_count = {}
    for rel in files:
        if not include_tests and (is_test(rel) or is_support(rel)):
            continue
        sig = [(i + 1, norm(l)) for i, l in enumerate(read_lines(root, rel)) if not NOISE.match(l.strip())]
        sig_count[rel] = len(sig)
        for k in range(len(sig) - window + 1):
            text = "\n".join(s[1] for s in sig[k:k + window])
            key = hashlib.sha1(text.encode()).hexdigest()
            seen[key].append((rel, [s[0] for s in sig[k:k + window]]))
    covered = set()
    pairs = collections.defaultdict(lambda: {"windows": 0, "example": None})
    for locs in seen.values():
        if len(locs) < 2:
            continue
        for rel, nums in locs:
            covered.update((rel, n) for n in nums)
        names = sorted({rel for rel, _ in locs})
        for a in range(len(names)):
            for b in range(a, len(names)):
                if a == b and len({(r, n[0]) for r, n in locs if r == names[a]}) < 2:
                    continue
                entry = pairs[(names[a], names[b])]
                entry["windows"] += 1
                if entry["example"] is None:
                    mine = [(r, n) for r, n in locs if r == names[a]]
                    theirs = [(r, n) for r, n in locs if r == names[b]]
                    pick = [mine[0], theirs[1] if a == b else theirs[0]]
                    entry["example"] = [[r, n[0], n[-1]] for r, n in pick]
    per_file = collections.Counter(rel for rel, _ in covered)
    total = sum(sig_count.values())
    return {
        "tests_included": include_tests,
        "window": window,
        "meaningful_lines": total,
        "duplicated_lines": len(covered),
        "duplicated_percent": round(100 * len(covered) / total, 1) if total else 0.0,
        "top_files": [{"file": f, "duplicated_lines": c} for f, c in per_file.most_common()],
        "top_pairs": [
            {"a": a, "b": b, "windows": v["windows"], "example": v["example"]}
            for (a, b), v in sorted(pairs.items(), key=lambda kv: -kv[1]["windows"])
        ],
    }


def find_large(root, files, max_lines):
    rows = []
    for rel in files:
        if is_test(rel) or is_support(rel):
            continue
        n = len(read_lines(root, rel))
        if n > max_lines:
            rows.append({"file": rel, "lines": n})
    return sorted(rows, key=lambda r: -r["lines"])


def find_repeated_names(root, files):
    names = collections.defaultdict(set)
    for rel in files:
        if is_test(rel) or is_support(rel):
            continue
        lang = lang_of(rel)
        if lang not in FUNC_RES:
            continue
        for line in read_lines(root, rel):
            for rx in FUNC_RES[lang]:
                m = rx.match(line)
                if m and len(m.group(1)) >= 4 and m.group(1).lower() not in IGNORED_NAMES:
                    names[m.group(1)].add(rel)
    rows = [{"name": n, "files": sorted(f)} for n, f in names.items() if len(f) > 1]
    return sorted(rows, key=lambda r: (-len(r["files"]), r["name"]))


def param_names(text):
    out = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        part = part.lstrip("*.")
        part = re.split(r"[:?=\s]", part, maxsplit=1)[0]
        out.append(part)
    return out


def find_wrappers(root, files):
    rows = []
    for rel in files:
        if is_test(rel) or is_support(rel):
            continue
        lang = lang_of(rel)
        rx = JS_WRAPPER if lang == "js" else PY_WRAPPER if lang == "py" else None
        if rx is None:
            continue
        text = "\n".join(read_lines(root, rel))
        for m in rx.finditer(text):
            name, params, target, args = m.groups()
            if "=" in params:
                continue  # a default value adds behaviour
            line = text.count("\n", 0, m.start()) + 1
            if lang == "py" and line > 1 and text.split("\n")[line - 2].lstrip().startswith("@"):
                continue  # a decorator adds behaviour
            if param_names(params) == param_names(args) and name != target.split(".")[-1]:
                rows.append({"file": rel, "line": line, "name": name, "forwards_to": target})
    return rows


def scan(root, paths, window, max_lines, include_tests=False):
    files, not_scanned = list_files(root, paths)
    return {
        "root": os.path.abspath(root),
        "files_scanned": len(files),
        "not_scanned": not_scanned,
        "duplicates": find_duplicates(root, files, window, include_tests),
        "large_files": find_large(root, files, max_lines),
        "repeated_names": find_repeated_names(root, files),
        "forwarding_wrappers": find_wrappers(root, files),
    }


def not_scanned_line(paths):
    more = " and %d more" % (len(paths) - 10) if len(paths) > 10 else ""
    return "Not scanned (a symlink leads there, or it could not be read): %s%s." % (", ".join("`%s`" % p for p in paths[:10]), more)


def render(res, top, max_lines):
    d = res["duplicates"]
    out = ["# Slop scan", "", "Files scanned: %d" % res["files_scanned"], ""]
    if res["not_scanned"]:
        out += [not_scanned_line(res["not_scanned"]), ""]
    out += [
        "## Duplicate windows",
        "",
        "%d of %d meaningful lines (%s%%) sit in a run of %d lines that appears more than once."
        % (d["duplicated_lines"], d["meaningful_lines"], d["duplicated_percent"], d["window"]),
        "Pairs found: %d." % len(d["top_pairs"]),
        "Test files are %s." % ("included" if d["tests_included"] else "left out (use test-diet for tests, or pass --include-tests)"),
        "",
    ]
    if d["top_pairs"]:
        out.append("Pairs with the most shared windows:")
        out.append("")
        for p in d["top_pairs"][:top]:
            ex = "; ".join("%s:%d-%d" % tuple(e) for e in (p["example"] or []))
            same = " (same file)" if p["a"] == p["b"] else ""
            out.append("- %d windows: `%s` and `%s`%s. Example: %s" % (p["windows"], p["a"], p["b"], same, ex))
        out.append("")
    out += ["## Large files", "", "Production files over %d lines: %d." % (max_lines, len(res["large_files"])), ""]
    out += ["- %d lines: `%s`" % (r["lines"], r["file"]) for r in res["large_files"][:top]] or ["- none"]
    out += ["", "## Same name in several files", "", "Names found: %d." % len(res["repeated_names"]), ""]
    out += [
        "- `%s` in %s" % (r["name"], ", ".join("`%s`" % f for f in r["files"][:4]))
        for r in res["repeated_names"][:top]
    ] or ["- none"]
    out += ["", "## Forwarding wrappers", "", "Wrappers found: %d." % len(res["forwarding_wrappers"]), "", "Each function below only calls another function with its own arguments. Check its callers, then inline it.", ""]
    out += [
        "- `%s:%d` `%s` forwards to `%s`" % (r["file"], r["line"], r["name"], r["forwards_to"])
        for r in res["forwarding_wrappers"][:top]
    ] or ["- none"]
    out += ["", "These are places to look. They are not verdicts."]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="*", help="limit the scan to these folders or files")
    ap.add_argument("--root", default=".", help="repository root (default: current folder)")
    ap.add_argument("--window", type=int, default=8, help="meaningful lines per duplicate window (default 8)")
    ap.add_argument("--max-lines", type=int, default=600, help="large-file limit (default 600)")
    ap.add_argument("--top", type=int, default=10, help="rows per section (default 10)")
    ap.add_argument("--include-tests", action="store_true", help="count test files in the duplicate section (default: leave them out)")
    ap.add_argument("--json", action="store_true", help="print JSON, not Markdown")
    args = ap.parse_args(argv)
    if args.window < 2:
        ap.error("--window must be 2 or more")
    if not os.path.isdir(args.root):
        sys.stderr.write("slop_scan: root is not a folder: %s\n" % args.root)
        return 2
    _, missing = clean_paths(args.root, args.paths)
    if missing:
        sys.stderr.write("slop_scan: path not found under the root, or behind a symlink: %s\n" % ", ".join(missing))
        return 2
    try:
        res = scan(args.root, args.paths, args.window, args.max_lines, args.include_tests)
    except OSError as err:  # a file went, or became a symlink, during the scan
        sys.stderr.write("slop_scan: could not read a file: %s\n" % err)
        return 2
    if res["files_scanned"] == 0:
        sys.stderr.write("slop_scan: no source files matched. Check --root and the paths.\n")
        return 2
    if args.json:
        json.dump(res, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render(res, args.top, args.max_lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
