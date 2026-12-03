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
TEST_SUPPORT = re.compile(r"(testkit|-kit\.|helpers?\.|fixtures?\.|factory|fakes?\.|mocks?\.)")
# Lines that carry no meaning on their own, so they do not start or count in a window.
NOISE = re.compile(r"^[\s\)\]\}\;\,\{\(\[]*$|^(//|#|/\*|\*|\*/)")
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
    r"function\s+(\w+)\s*\(([^)]*)\)[^{;]*\{\s*return\s+(?:await\s+)?([\w.$]+)\(([^()]*)\)\s*;?\s*\}"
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
    return bool(TEST_SUPPORT.search(os.path.basename(path)))


def list_files(root, paths):
    """Use git when it is available, so ignored files stay out."""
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
        if os.path.splitext(rel)[1] not in CODE_EXT or rel.endswith(SKIP_SUFFIX):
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


def norm(line):
    return re.sub(r"\s+", " ", line.strip())


def find_duplicates(root, files, window):
    """Hash each run of `window` meaningful lines. A hash seen twice marks a copy."""
    seen = collections.defaultdict(list)
    sig_count = {}
    for rel in files:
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
                    entry["example"] = {r: [n[0], n[-1]] for r, n in locs[:2]}
    per_file = collections.Counter(rel for rel, _ in covered)
    total = sum(sig_count.values())
    return {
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
            if param_names(params) == param_names(args) and name != target.split(".")[-1]:
                line = text.count("\n", 0, m.start()) + 1
                rows.append({"file": rel, "line": line, "name": name, "forwards_to": target})
    return rows


def scan(root, paths, window, max_lines):
    files = list_files(root, paths)
    return {
        "root": os.path.abspath(root),
        "files_scanned": len(files),
        "duplicates": find_duplicates(root, files, window),
        "large_files": find_large(root, files, max_lines),
        "repeated_names": find_repeated_names(root, files),
        "forwarding_wrappers": find_wrappers(root, files),
    }


def render(res, top, max_lines):
    d = res["duplicates"]
    out = ["# Slop scan", "", "Files scanned: %d" % res["files_scanned"], ""]
    out += [
        "## Duplicate windows",
        "",
        "%d of %d meaningful lines (%s%%) sit in a run of %d lines that appears more than once."
        % (d["duplicated_lines"], d["meaningful_lines"], d["duplicated_percent"], d["window"]),
        "",
    ]
    if d["top_pairs"]:
        out.append("Pairs with the most shared windows:")
        out.append("")
        for p in d["top_pairs"][:top]:
            ex = "; ".join("%s:%d-%d" % (f, a, b) for f, (a, b) in (p["example"] or {}).items())
            same = " (same file)" if p["a"] == p["b"] else ""
            out.append("- %d windows: `%s` and `%s`%s. Example: %s" % (p["windows"], p["a"], p["b"], same, ex))
        out.append("")
    out += ["## Large files", "", "Production files over %d lines:" % max_lines, ""]
    out += ["- %d lines: `%s`" % (r["lines"], r["file"]) for r in res["large_files"][:top]] or ["- none"]
    out += ["", "## Same name in several files", ""]
    out += [
        "- `%s` in %s" % (r["name"], ", ".join("`%s`" % f for f in r["files"][:4]))
        for r in res["repeated_names"][:top]
    ] or ["- none"]
    out += ["", "## Forwarding wrappers", "", "Each function below only calls another function with its own arguments. Check its callers, then inline it.", ""]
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
    ap.add_argument("--json", action="store_true", help="print JSON, not Markdown")
    args = ap.parse_args(argv)
    res = scan(args.root, args.paths, args.window, args.max_lines)
    if args.json:
        json.dump(res, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render(res, args.top, args.max_lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
