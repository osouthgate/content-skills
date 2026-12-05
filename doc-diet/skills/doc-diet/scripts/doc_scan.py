#!/usr/bin/env python3
"""Report where a set of Markdown docs carries weakness. It reads files and changes nothing.

Signals:
  1. inventory: size of each doc, and how much of it is protected (a human owns it);
  2. repeated paragraphs: the same paragraph in more than one place;
  3. overlapping docs: pairs of docs that share long runs of the same words;
  4. broken links: a link to a file or heading that does not exist, and a
     `path/in/backticks` that points at a missing file;
  5. orphans: docs that nothing else points at;
  6. weak spots: empty sections, "to do" markers, very long docs and paragraphs,
     a missing title.

A signal is a place to look. It is not a verdict. Read the doc before you cut.
Text inside a protected block is counted but never offered as a cut. Python 3.9
or later, standard library only.
"""
import argparse
import collections
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys

DOC_EXT = {".md", ".markdown"}
SKIP_DIRS = {
    "node_modules", "vendor", "dist", "build", "out", "target", "__pycache__",
    ".git", ".next", "coverage", ".venv", "venv",
}
TEXT_EXT = {
    ".md", ".markdown", ".txt", ".json", ".yml", ".yaml", ".toml", ".py", ".sh",
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".html", ".css", ".feature", ".sql",
}
PATH_EXT = r"(?:md|markdown|ts|tsx|js|jsx|mjs|cjs|json|py|sh|yml|yaml|toml|feature|sql|css|html|txt)"
BACKTICK_PATH = re.compile(r"`((?:\.{1,2}/)?(?:[\w.@-]+/)+[\w.@-]+\.%s)(?::\d+(?:-\d+)?)?`" % PATH_EXT)
LINK = re.compile(r"(?<!\!)\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
PROTECT_MARK = re.compile(r"^\s*[*_]*\(([^)]*)\)[*_]*\s*$")
MARKERS = re.compile(r"\b(TODO|TBD|FIXME|XXX|to be written|not written yet|coming soon|placeholder)\b", re.I)
SHINGLE = 8
COMMON_DOCS = 8  # a shingle found in more docs than this is boilerplate, not a pair signal


def is_protect_line(text):
    """A section marker such as `*(human)*` or one that says `protected`."""
    m = PROTECT_MARK.match(text)
    if not m:
        return False
    inner = m.group(1).strip().lower()
    return inner == "human" or "protected" in inner


def slug(title):
    """GitHub-style heading anchor."""
    t = re.sub(r"[`*]", "", title)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = t.strip().lower()
    t = re.sub(r"[^\w\- ]", "", t, flags=re.U)
    return t.replace(" ", "-")


def words_of(text):
    return len(re.findall(r"\S+", text))


def norm_text(text):
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[`*_>|#\-\[\]()]", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def match_any(rel, globs):
    return any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(os.path.basename(rel), g) for g in globs)


def clean_paths(root, paths):
    out, missing = [], []
    base = os.path.abspath(root)
    for p in paths:
        cands = [p] if os.path.isabs(p) else [os.path.join(base, p), os.path.abspath(p)]
        hit = next((c for c in cands if os.path.exists(c)), None)
        if hit is None:
            missing.append(p)
            continue
        rel = os.path.relpath(os.path.abspath(hit), base)
        if rel.startswith(".."):
            missing.append(p)
        else:
            out.append("" if rel == "." else rel.replace(os.sep, "/"))
    return out, missing


def all_files(root):
    """Every file git knows about (tracked or not ignored), else a plain walk."""
    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, check=True,
        ).stdout.decode("utf-8", "replace")
        found = [p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        found = []
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in SKIP_DIRS]
            found += [os.path.relpath(os.path.join(dp, f), root) for f in fn]
    keep = []
    for rel in sorted(set(found)):
        if any(p in SKIP_DIRS for p in rel.split("/")[:-1]):
            continue
        full = os.path.join(root, rel)
        if os.path.isfile(full) and not os.path.islink(full):
            keep.append(rel)
    return keep


def read(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as fh:
        return fh.read()


def parse_doc(rel, text, protect_files):
    """Split a doc into headings, paragraphs and links. Mark protected lines."""
    lines = text.splitlines()
    whole_protected = match_any(rel, protect_files)
    in_fence = False
    protected = False
    expect_marker = False
    headings, paragraphs, links, paths, markers, empties = [], [], [], [], [], []
    para, para_start, para_prot = [], 0, False
    prot_words = 0
    h1 = 0
    last_heading = None  # (level, title, line, content_lines_after)

    def flush(end):
        nonlocal para, para_prot
        if para:
            body = "\n".join(para)
            paragraphs.append({
                "line": para_start, "end": end, "text": body,
                "words": words_of(body), "protected": para_prot or whole_protected,
            })
        para, para_prot = [], False

    for i, raw in enumerate(lines, 1):
        if FENCE.match(raw):
            if not in_fence:
                flush(i - 1)
            in_fence = not in_fence
            if protected or whole_protected:
                prot_words += words_of(raw)
            continue
        if in_fence:
            if protected or whole_protected:
                prot_words += words_of(raw)
            continue
        m = HEADING.match(raw)
        if m:
            flush(i - 1)
            level, title = len(m.group(1)), m.group(2)
            if last_heading and last_heading["body"] == 0 and level <= last_heading["level"]:
                empties.append({"line": last_heading["line"], "title": last_heading["title"], "level": last_heading["level"]})
            if level == 1:
                h1 += 1
            headings.append({"level": level, "title": title, "line": i, "slug": slug(title)})
            last_heading = {"level": level, "title": title, "line": i, "body": 0}
            protected = False
            expect_marker = True
            continue
        if not raw.strip():
            flush(i - 1)
            continue
        if expect_marker:
            expect_marker = False
            if is_protect_line(raw):
                protected = True
        if last_heading is not None and not re.match(r"^\s*<!--.*-->\s*$", raw) and not re.match(r"^\s*(\*|_)?\(.*\)(\*|_)?\s*$", raw):
            last_heading["body"] += 1
        if not para:
            para_start, para_prot = i, protected
        para.append(raw)
        if protected or whole_protected:
            prot_words += words_of(raw)
        for lm in LINK.finditer(raw):
            links.append({"line": i, "target": lm.group(1)})
        for pm in BACKTICK_PATH.finditer(raw):
            paths.append({"line": i, "path": pm.group(1)})
        for mm in MARKERS.finditer(raw):
            markers.append({"line": i, "marker": mm.group(1)})
    flush(len(lines))
    if last_heading and last_heading["body"] == 0:
        empties.append({"line": last_heading["line"], "title": last_heading["title"], "level": last_heading["level"]})
    status = None
    for raw in lines[:15]:
        sm = re.match(r"^\s*(?:status|Status)\s*:\s*(.+?)\s*$", raw)
        if sm:
            status = sm.group(1)[:40]
            break
    return {
        "path": rel, "text": text, "lines": len(lines), "words": words_of(text),
        "protected_words": prot_words if not whole_protected else words_of(text),
        "headings": headings, "paragraphs": paragraphs, "links": links, "paths": paths,
        "markers": markers, "empty_sections": empties, "h1": h1, "status": status,
        "whole_protected": whole_protected,
    }


def find_repeated_paragraphs(docs, min_words):
    groups = collections.defaultdict(list)
    for d in docs:
        for p in d["paragraphs"]:
            if p["words"] < min_words or re.match(r"^\s*\|", p["text"]) and p["text"].count("|") < 4:
                continue
            key = hashlib.sha1(norm_text(p["text"]).encode()).hexdigest()
            groups[key].append((d["path"], p))
    rows, wasted_total = [], 0
    for locs in groups.values():
        if len(locs) < 2:
            continue
        free = [x for x in locs if not x[1]["protected"]]
        keep_one = len(free) == len(locs)  # nobody is protected: one copy must stay
        cuttable = len(free) - 1 if keep_one else len(free)
        wasted = cuttable * locs[0][1]["words"]
        wasted_total += wasted
        rows.append({
            "words": locs[0][1]["words"], "copies": len(locs), "protected_copies": len(locs) - len(free),
            "cuttable_words": wasted,
            "preview": re.sub(r"\s+", " ", locs[0][1]["text"]).strip()[:110],
            "where": [{"file": f, "line": p["line"], "protected": p["protected"]} for f, p in locs],
        })
    rows.sort(key=lambda r: -r["cuttable_words"])
    return {"groups": len(rows), "cuttable_words": wasted_total, "rows": rows}


def shingles_of(doc):
    out = set()
    for p in doc["paragraphs"]:
        if p["protected"] or p["words"] < 12:
            continue
        toks = norm_text(p["text"]).split()
        for k in range(len(toks) - SHINGLE + 1):
            out.add(hash(" ".join(toks[k:k + SHINGLE])))
    return out


def find_overlaps(docs, min_shared, min_share):
    sets = {d["path"]: shingles_of(d) for d in docs}
    index = collections.defaultdict(list)
    for path, s in sets.items():
        for h in s:
            index[h].append(path)
    pair = collections.Counter()
    for owners in index.values():
        if 2 <= len(owners) <= COMMON_DOCS:
            for a in range(len(owners)):
                for b in range(a + 1, len(owners)):
                    pair[(owners[a], owners[b])] += 1
    rows = []
    for (a, b), shared in pair.items():
        small = min(len(sets[a]), len(sets[b]))
        share = shared / small if small else 0
        if shared >= min_shared and share >= min_share:
            rows.append({"a": a, "b": b, "shared_runs": shared, "share_of_smaller": round(100 * share)})
    rows.sort(key=lambda r: -r["shared_runs"])
    return rows


def resolve(doc_path, target):
    """Split a link into (file path relative to root or None, anchor)."""
    if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("//"):
        return None, None
    file_part, _, anchor = target.partition("#")
    file_part = file_part.split("?")[0]
    if not file_part:
        return doc_path, anchor
    base = file_part.lstrip("/") if file_part.startswith("/") else os.path.normpath(os.path.join(os.path.dirname(doc_path), file_part))
    return base.replace(os.sep, "/"), anchor


def find_links(docs, existing):
    by_path = {d["path"]: d for d in docs}
    tails = set()
    for e in existing:
        parts = e.split("/")
        tails.update("/".join(parts[i:]) for i in range(1, len(parts)))
    broken_links, missing_paths, inbound = [], [], collections.defaultdict(set)
    for d in docs:
        for lk in d["links"]:
            tgt, anchor = resolve(d["path"], lk["target"])
            if tgt is None:
                continue
            tgt_clean = tgt.rstrip("/")
            if tgt_clean in existing or os.path.join(tgt_clean, "README.md") in existing:
                if tgt_clean != d["path"]:
                    inbound[tgt_clean].add(d["path"])
                if anchor and tgt_clean in by_path:
                    slugs = {h["slug"] for h in by_path[tgt_clean]["headings"]}
                    if anchor.lower() not in slugs and not re.match(r"^L\d+", anchor):
                        broken_links.append({"file": d["path"], "line": lk["line"], "target": lk["target"], "why": "heading not found"})
            elif not any(e.startswith(tgt_clean + "/") for e in existing):
                broken_links.append({"file": d["path"], "line": lk["line"], "target": lk["target"], "why": "file not found"})
        for pm in d["paths"]:
            p = pm["path"]
            cands = {p.lstrip("./") if not p.startswith("..") else p, os.path.normpath(os.path.join(os.path.dirname(d["path"]), p)).replace(os.sep, "/")}
            hit = next((c for c in cands if c in existing), None)
            if hit:
                if hit != d["path"]:
                    inbound[hit].add(d["path"])
            elif p.lstrip("./") not in tails:  # a path cut short, such as wire/host.ts, is not missing
                missing_paths.append({"file": d["path"], "line": pm["line"], "path": p})
    return broken_links, missing_paths, inbound


def find_orphans(root, docs, inbound, existing, skip_orphan):
    """A doc is an orphan when no link, backtick path or full path string elsewhere names it."""
    texts = []
    for rel in sorted(existing):
        if os.path.splitext(rel)[1] in TEXT_EXT:
            try:
                if os.path.getsize(os.path.join(root, rel)) <= 2_000_000:
                    texts.append((rel, read(root, rel)))
            except OSError:
                pass
    orphans = []
    for d in docs:
        p = d["path"]
        if p in inbound and inbound[p]:
            continue
        base = os.path.basename(p)
        if base.lower() in ("readme.md", "agents.md", "claude.md", "skill.md", "license.md", "notice.md") or match_any(p, skip_orphan):
            continue
        if any(rel != p and p in text for rel, text in texts):
            continue
        orphans.append(p)
    return orphans


def scan(root, paths, min_words=20, max_words=6000, max_para=220, min_shared=30, min_share=0.15,
         protect=(), skip_orphan=(), exclude=()):
    files = all_files(root)
    existing = set(files)
    scope, _ = clean_paths(root, paths)
    doc_paths = []
    for rel in files:
        if os.path.splitext(rel)[1].lower() not in DOC_EXT or match_any(rel, exclude):
            continue
        if scope and not any(s == "" or rel == s or rel.startswith(s.rstrip("/") + "/") for s in scope):
            continue
        doc_paths.append(rel)
    docs = [parse_doc(rel, read(root, rel), protect) for rel in doc_paths]
    rep = find_repeated_paragraphs(docs, min_words)
    overlaps = find_overlaps(docs, min_shared, min_share)
    broken, missing, inbound = find_links(docs, existing)
    orphans = find_orphans(root, docs, inbound, existing, skip_orphan)
    total_words = sum(d["words"] for d in docs)
    prot_words = sum(min(d["protected_words"], d["words"]) for d in docs)
    long_paras = [
        {"file": d["path"], "line": p["line"], "words": p["words"]}
        for d in docs for p in d["paragraphs"] if p["words"] > max_para and not p["text"].lstrip().startswith("|")
    ]
    weak = {
        "no_title": [d["path"] for d in docs if d["h1"] == 0],
        "several_titles": [d["path"] for d in docs if d["h1"] > 1],
        "empty_sections": [{"file": d["path"], **e} for d in docs for e in d["empty_sections"]],
        "markers": [{"file": d["path"], **m} for d in docs for m in d["markers"]],
        "long_paragraphs": sorted(long_paras, key=lambda r: -r["words"]),
    }
    return {
        "root": os.path.abspath(root),
        "totals": {
            "docs": len(docs), "words": total_words, "protected_words": prot_words,
            "cuttable_words": total_words - prot_words,
            "repeated_paragraph_groups": rep["groups"], "repeated_paragraph_words": rep["cuttable_words"],
            "overlapping_pairs": len(overlaps), "broken_links": len(broken),
            "missing_paths": len(missing), "orphans": len(orphans),
            "large_docs": sum(1 for d in docs if d["words"] > max_words),
            "empty_sections": len(weak["empty_sections"]), "markers": len(weak["markers"]),
            "docs_without_title": len(weak["no_title"]),
        },
        "limits": {"max_words": max_words, "min_paragraph_words": min_words},
        "docs": sorted(
            [{"path": d["path"], "words": d["words"], "lines": d["lines"], "protected_words": min(d["protected_words"], d["words"]),
              "status": d["status"], "headings": len(d["headings"]),
              "title": next((h["title"] for h in d["headings"] if h["level"] == 1), None),
              "outline": [h["title"] for h in d["headings"] if h["level"] == 2]} for d in docs],
            key=lambda r: -r["words"]),
        "repeated_paragraphs": rep["rows"],
        "overlaps": overlaps,
        "broken_links": broken,
        "missing_paths": missing,
        "orphans": orphans,
        "weak": weak,
    }


def render(res, top, max_words):
    t = res["totals"]
    out = ["# Doc scan", "", "## Totals", "",
           "- Docs: %d, words: %d (protected: %d, open to edit: %d)" % (t["docs"], t["words"], t["protected_words"], t["cuttable_words"]),
           "- Repeated paragraphs: %d groups, %d words that a cut could remove" % (t["repeated_paragraph_groups"], t["repeated_paragraph_words"]),
           "- Overlapping doc pairs: %d" % t["overlapping_pairs"],
           "- Broken links: %d. Missing `paths`: %d. Orphan docs: %d" % (t["broken_links"], t["missing_paths"], t["orphans"]),
           "- Docs over %d words: %d. Empty sections: %d. To-do markers: %d. Docs with no title: %d"
           % (max_words, t["large_docs"], t["empty_sections"], t["markers"], t["docs_without_title"]), ""]
    out += ["## Biggest docs", ""]
    for r in res["docs"][:top]:
        extra = " (status: %s)" % r["status"] if r["status"] else ""
        prot = ", %d protected" % r["protected_words"] if r["protected_words"] else ""
        out.append("- %d words%s: `%s`%s" % (r["words"], prot, r["path"], extra))
    out += ["", "## Repeated paragraphs", ""]
    rows = res["repeated_paragraphs"][:top]
    for r in rows:
        where = ", ".join("`%s:%d`%s" % (w["file"], w["line"], " (protected)" if w["protected"] else "") for w in r["where"][:4])
        more = " and %d more" % (len(r["where"]) - 4) if len(r["where"]) > 4 else ""
        out.append("- %d copies of %d words (%d cuttable): %s%s. \"%s...\"" % (r["copies"], r["words"], r["cuttable_words"], where, more, r["preview"]))
    out += ["- none"] if not rows else []
    out += ["", "## Overlapping docs", "", "Pairs that share runs of %d or more words (boilerplate found in many docs is left out):" % SHINGLE, ""]
    for r in res["overlaps"][:top]:
        out.append("- %d shared runs (%d%% of the smaller doc): `%s` and `%s`" % (r["shared_runs"], r["share_of_smaller"], r["a"], r["b"]))
    out += ["- none"] if not res["overlaps"] else []
    out += ["", "## Broken links", ""]
    for r in res["broken_links"][:top * 3]:
        out.append("- `%s:%d` -> `%s` (%s)" % (r["file"], r["line"], r["target"], r["why"]))
    out += ["- none"] if not res["broken_links"] else []
    out += ["", "## Paths in backticks that do not exist", "", "Some name files that are planned, not built. Check each.", ""]
    for r in res["missing_paths"][:top * 3]:
        out.append("- `%s:%d` mentions `%s`" % (r["file"], r["line"], r["path"]))
    out += ["- none"] if not res["missing_paths"] else []
    out += ["", "## Orphan docs", "", "Nothing links to these or names their path:", ""]
    out += ["- `%s`" % p for p in res["orphans"][:top * 3]] or ["- none"]
    w = res["weak"]
    out += ["", "## Weak spots", ""]
    out.append("- Empty sections: " + (", ".join("`%s:%d`" % (e["file"], e["line"]) for e in w["empty_sections"][:top]) or "none"))
    out.append("- To-do markers: " + (", ".join("`%s:%d`" % (e["file"], e["line"]) for e in w["markers"][:top]) or "none"))
    out.append("- Paragraphs over the length limit: " + (", ".join("`%s:%d` (%d words)" % (e["file"], e["line"], e["words"]) for e in w["long_paragraphs"][:top]) or "none"))
    out.append("- No title: " + (", ".join("`%s`" % p for p in w["no_title"][:top]) or "none"))
    out += ["", "These are places to look. They are not verdicts. Protected text is counted but never offered as a cut."]
    return "\n".join(out) + "\n"


COMPARE_KEYS = [
    ("docs", "docs"), ("words", "words"), ("protected_words", "protected words"),
    ("repeated_paragraph_words", "repeated-paragraph words"), ("overlapping_pairs", "overlapping pairs"),
    ("broken_links", "broken links"), ("missing_paths", "missing paths"), ("orphans", "orphan docs"),
    ("large_docs", "docs over the word limit"), ("empty_sections", "empty sections"),
    ("markers", "to-do markers"), ("docs_without_title", "docs with no title"),
]


def compare(before, after):
    out = ["# Doc scan: before and after", "", "| Measure | Before | After | Change |", "|---|---:|---:|---:|"]
    for key, label in COMPARE_KEYS:
        b, a = before["totals"].get(key), after["totals"].get(key)
        if b is None or a is None:
            continue
        out.append("| %s | %d | %d | %+d |" % (label, b, a, a - b))
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="*", help="limit the scan to these folders or files")
    ap.add_argument("--root", default=".", help="repository root (default: current folder)")
    ap.add_argument("--protect", action="append", default=[], metavar="GLOB", help="treat whole docs that match as protected (repeatable)")
    ap.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="leave docs that match out of the scan (repeatable)")
    ap.add_argument("--skip-orphan", action="append", default=[], metavar="GLOB", help="never report matching docs as orphans (repeatable)")
    ap.add_argument("--min-words", type=int, default=20, help="shortest paragraph that counts as a repeat (default 20)")
    ap.add_argument("--max-words", type=int, default=6000, help="large-doc limit (default 6000)")
    ap.add_argument("--max-paragraph", type=int, default=220, help="long-paragraph limit (default 220)")
    ap.add_argument("--min-shared", type=int, default=30, help="shared %d-word runs before a pair is listed (default 30)" % SHINGLE)
    ap.add_argument("--top", type=int, default=10, help="rows per section (default 10)")
    ap.add_argument("--json", action="store_true", help="print JSON, not Markdown")
    ap.add_argument("--compare", metavar="BEFORE.json", help="print a before and after table against an earlier --json run")
    args = ap.parse_args(argv)
    if not os.path.isdir(args.root):
        sys.stderr.write("doc_scan: root is not a folder: %s\n" % args.root)
        return 2
    _, missing = clean_paths(args.root, args.paths)
    if missing:
        sys.stderr.write("doc_scan: path not found under the root: %s\n" % ", ".join(missing))
        return 2
    res = scan(args.root, args.paths, args.min_words, args.max_words, args.max_paragraph, args.min_shared, 0.15,
               args.protect, args.skip_orphan, args.exclude)
    if res["totals"]["docs"] == 0:
        sys.stderr.write("doc_scan: no Markdown docs matched. Check --root and the paths.\n")
        return 2
    if args.compare:
        try:
            with open(args.compare, encoding="utf-8") as fh:
                before = json.load(fh)
        except (OSError, ValueError) as err:
            sys.stderr.write("doc_scan: cannot read %s: %s\n" % (args.compare, err))
            return 2
        if "totals" not in before:
            sys.stderr.write("doc_scan: %s is not a doc_scan --json file\n" % args.compare)
            return 2
        sys.stdout.write(compare(before, res))
    elif args.json:
        json.dump(res, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render(res, args.top, args.max_words))
    return 0


if __name__ == "__main__":
    sys.exit(main())
