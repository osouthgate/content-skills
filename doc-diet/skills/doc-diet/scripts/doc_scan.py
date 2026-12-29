#!/usr/bin/env python3
"""Report where a set of Markdown docs carries weakness. It reads files and changes nothing.

Signals:
  1. inventory: size of each doc, and how much of it is protected (a person owns it);
  2. repeated paragraphs: the same paragraph in more than one place (text that
     many docs share is marked as template text, not as a cut);
  3. overlapping docs: pairs of docs that share long runs of the same words;
  4. broken links: a link to a file or heading that does not exist, and a
     `path/in/backticks` that points at a missing file;
  5. orphans: docs that nothing else points at;
  6. weak spots: empty sections, to-do markers, very long blocks, a missing title.

A signal is a place to look. It is not a verdict. Read the doc before you cut.
Protected text is counted but never offered as a cut, and never listed as a
weak spot. Each protected block gets a hash of its exact lines, heading
included, so `--compare` can tell you when one changed, went or moved to another
doc. Python 3.9 or later, standard library only.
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
from urllib.parse import unquote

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
# `](target)` catches a link, an image, and both parts of a linked badge.
LINK = re.compile(r"\]\(\s*(<[^>]+>|(?:[^()\s]|\([^()\s]*\))+)(?:\s+\"[^\"]*\")?\s*\)")
REF_DEF = re.compile(r"^ {0,3}\[(?!\^)[^\]]+\]:\s*<?([^\s>]+)>?(?:\s+.*)?$")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
CODE_SPAN = re.compile(r"`+[^`\n]*`+")
HTML_ANCHOR = re.compile(r"""<a\s[^>]*(?:name|id)=["']([^"']+)["']|\sid=["']([^"']+)["']""")
MARKER_CASE = re.compile(r"\b(TODO|TBD|FIXME|XXX)\b")
MARKER_ANY = re.compile(r"\b(to be written|not written yet|coming soon|placeholder)\b", re.I)
PAREN_LINE = re.compile(r"^\s*[*_]*\(([^)]*)\)[*_]*\s*$")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
DEFAULT_PROTECT_MARKER = r"^(human\b|author:|.*\bprotected\b)"
DEFAULT_AGENT_NOTES = r"^\s*agent notes?\b"
HTML_COMMENT = re.compile(r"<!--.*?-->")
SHINGLE = 8
COMMON_DOCS = 8  # a shingle found in more docs than this is boilerplate, not a pair signal


def slug(title):
    """GitHub-style heading anchor."""
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title)
    t = re.sub(r"[`*]", "", t).strip().lower()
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


def all_files(root):
    """Return (files, docs left out because a symlink leads there): what git knows, else a plain walk."""
    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, check=True, env=git_env(),
        ).stdout.decode("utf-8", "replace")
        found = [p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        found = []
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in SKIP_DIRS]
            found += [os.path.relpath(os.path.join(dp, f), root) for f in fn + [d for d in dn if os.path.islink(os.path.join(dp, d))]]
    keep, not_scanned = [], []
    for rel in sorted(set(found)):
        full = os.path.join(root, rel)
        linked_folder = os.path.islink(full) and os.path.isdir(full)
        parts = rel.split("/")
        if any(p in SKIP_DIRS for p in (parts if linked_folder else parts[:-1])):
            continue
        if through_symlink(root, rel):
            if linked_folder or os.path.splitext(rel)[1].lower() in DOC_EXT:
                not_scanned.append(rel)
        elif os.path.isfile(full):
            keep.append(rel)
    return keep, not_scanned


def read(root, rel):
    return read_inside(root, rel)


def front_matter_end(lines):
    """Index of the first line after a leading YAML front matter block, or 0."""
    if lines and lines[0].strip() == "---":
        for i in range(1, min(len(lines), 80)):
            if lines[i].strip() in ("---", "..."):
                return i + 1
    return 0


def parse_doc(rel, text, protect_files, marker_rx, notes_rx=None):
    """Split a doc into headings, paragraphs and links. Mark protected lines."""
    lines = text.splitlines()
    start = front_matter_end(lines)
    whole = match_any(rel, protect_files)
    is_template = ".github/" in rel or "template" in os.path.basename(rel).lower()
    in_fence, fence_char, fence_len = False, "", 0
    prot_level = None          # level of the heading whose section is protected
    block = None               # the protected block being collected
    blocks = []
    expect_marker = False
    headings, paragraphs, links, paths, markers, empties = [], [], [], [], [], []
    anchors, seen_slugs = set(), collections.Counter()
    para, para_start, para_prot, para_list = [], 0, False, True
    prot_words = 0
    last_heading = None
    prev_blank, in_list, in_icode, in_comment = True, False, False, False
    h1 = 0

    def is_prot():
        return whole or prot_level is not None

    def flush(end):
        nonlocal para, para_prot, para_list
        if para:
            body = "\n".join(para)
            paragraphs.append({"line": para_start, "end": end, "text": body, "words": words_of(body),
                               "protected": para_prot, "list": para_list})
        para, para_prot, para_list = [], False, True

    def close_block():
        nonlocal block
        if block is not None:
            body = "\n".join(block["lines"]).rstrip()  # exact: two spaces at a line end are a line break
            blocks.append({"line": block["line"], "words": words_of(body),
                           "hash": hashlib.sha1(body.encode("utf-8")).hexdigest()})
            block = None

    def close_heading(level):
        if (last_heading and last_heading["body"] == 0 and not last_heading["prot"] and not is_template
                and (level is None or level <= last_heading["level"])):
            empties.append({"line": last_heading["line"], "title": last_heading["title"], "level": last_heading["level"]})

    def keep_line(raw):
        nonlocal prot_words
        if is_prot():
            prot_words += words_of(raw)
            if block is not None and block["open"]:
                block["lines"].append(raw)

    for n in range(start, len(lines)):
        i, raw = n + 1, lines[n]
        fm = FENCE.match(raw)
        if in_fence:
            if fm and fm.group(1)[0] == fence_char and len(fm.group(1)) >= fence_len and not fm.group(2).strip():
                in_fence = False
            if raw.strip() and last_heading is not None:
                last_heading["body"] += 1
            keep_line(raw)
            continue
        if fm:
            flush(i - 1)
            in_fence, fence_char, fence_len = True, fm.group(1)[0], len(fm.group(1))
            if last_heading is not None:
                last_heading["body"] += 1
            keep_line(raw)
            prev_blank = False
            continue
        hm = HEADING.match(raw)
        if hm:
            flush(i - 1)
            level, title = len(hm.group(1)), hm.group(2)
            close_heading(level)
            if prot_level is not None and level <= prot_level:
                close_block()
                prot_level = None
            if level == 1:
                h1 += 1
            base = slug(title)
            count = seen_slugs[base]
            seen_slugs[base] += 1
            anchors.add(base if count == 0 else "%s-%d" % (base, count))
            headings.append({"level": level, "title": title, "line": i, "slug": base})
            last_heading = {"level": level, "title": title, "line": i, "body": 0, "prot": is_prot()}
            expect_marker = True
            if block is not None and block["open"]:
                block["lines"].append(raw)
            prev_blank, in_list, in_icode = False, False, False
            continue
        if not raw.strip():
            flush(i - 1)
            if block is not None and block["open"]:
                block["lines"].append(raw)
            prev_blank = True
            continue
        indented = bool(re.match(r"^(?: {4}|\t)", raw))
        if indented and (prev_blank or in_icode) and not in_list and not para:
            in_icode = True  # an indented code block: not prose, not a link
            if last_heading is not None:
                last_heading["body"] += 1
            keep_line(raw)
            prev_blank = False
            continue
        in_icode = False
        if expect_marker:
            expect_marker = False
            pm = PAREN_LINE.match(raw)
            if pm and marker_rx.search(pm.group(1).strip()) and prot_level is None:
                prot_level = last_heading["level"]
                block = {"line": last_heading["line"], "lines": lines[last_heading["line"] - 1:n], "open": True}
        if not indented:
            in_list = bool(LIST_ITEM.match(raw))
        if block is not None and block["open"] and notes_rx is not None and notes_rx.search(raw):
            block["open"] = False  # agent notes sit inside the section but are not the owner's text
        if is_prot() and block is not None and block["open"]:
            block["lines"].append(raw)
        if last_heading is not None and not re.match(r"^\s*<!--.*-->\s*$", raw) and not PAREN_LINE.match(raw):
            last_heading["body"] += 1
        if not para:
            para_start, para_prot = i, is_prot()
        para.append(raw)
        if not LIST_ITEM.match(raw) and not indented:
            para_list = False
        if is_prot():
            prot_words += words_of(raw)
        plain = HTML_COMMENT.sub("", CODE_SPAN.sub("", raw))
        if in_comment:
            if "-->" in plain:
                plain = plain.split("-->", 1)[1]
                in_comment = False
            else:
                plain = ""
        if "<!--" in plain:
            plain = plain.split("<!--", 1)[0]
            in_comment = True
        for lm in LINK.finditer(plain):
            links.append({"line": i, "target": lm.group(1)})
        rd = REF_DEF.match(raw)
        if rd:
            links.append({"line": i, "target": rd.group(1)})
        for pm2 in BACKTICK_PATH.finditer(raw):
            paths.append({"line": i, "path": pm2.group(1)})
        for am in HTML_ANCHOR.finditer(raw):
            anchors.add(am.group(1) or am.group(2))
        if not is_prot():
            for mm in list(MARKER_CASE.finditer(plain)) + list(MARKER_ANY.finditer(plain)):
                markers.append({"line": i, "marker": mm.group(1)})
        prev_blank = False
    flush(len(lines))
    close_heading(None)
    close_block()
    if whole:  # one block for a whole protected doc, so a change or a delete is seen
        blocks = [{"line": 1, "words": words_of(text), "hash": hashlib.sha1(text.rstrip().encode("utf-8")).hexdigest()}]
    status = None
    for raw in lines[:start] + lines[start:start + 15]:
        sm = re.match(r"^\s*status\s*:\s*(.+?)\s*$", raw, re.I)
        if sm:
            status = sm.group(1).strip("\"'")[:40]
            break
    return {
        "path": rel, "lines": len(lines), "words": words_of(text),
        "protected_words": words_of(text) if whole else prot_words,
        "headings": headings, "paragraphs": paragraphs, "links": links, "paths": paths,
        "markers": markers, "empty_sections": empties, "h1": h1, "status": status,
        "anchors": anchors, "protected_blocks": blocks,
    }


def find_repeated_paragraphs(docs, min_words, template_docs):
    groups = collections.defaultdict(list)
    for d in docs:
        for p in d["paragraphs"]:
            if p["words"] < min_words or (re.match(r"^\s*\|", p["text"]) and p["text"].count("|") < 4):
                continue
            key = hashlib.sha1(norm_text(p["text"]).encode()).hexdigest()
            groups[key].append((d["path"], p))
    rows, wasted_total, templates = [], 0, 0
    for locs in groups.values():
        if len(locs) < 2:
            continue
        free = [x for x in locs if not x[1]["protected"]]
        is_template = len({f for f, _ in locs}) > template_docs
        if is_template:
            cuttable = 0
            templates += 1
        else:
            cuttable = len(free) - 1 if len(free) == len(locs) else len(free)
        wasted = cuttable * locs[0][1]["words"]
        wasted_total += wasted
        rows.append({
            "words": locs[0][1]["words"], "copies": len(locs), "protected_copies": len(locs) - len(free),
            "cuttable_words": wasted, "template": is_template,
            "preview": re.sub(r"\s+", " ", locs[0][1]["text"]).strip()[:110],
            "where": [{"file": f, "line": p["line"], "protected": p["protected"]} for f, p in locs],
        })
    rows.sort(key=lambda r: (-r["cuttable_words"], -r["copies"]))
    return {"groups": len(rows) - templates, "templates": templates, "cuttable_words": wasted_total, "rows": rows}


def shingles_of(doc):
    out = set()
    for p in doc["paragraphs"]:
        if p["protected"] or p["words"] < 12:
            continue
        toks = norm_text(p["text"]).split()
        for k in range(len(toks) - SHINGLE + 1):
            out.add(hashlib.md5(" ".join(toks[k:k + SHINGLE]).encode()).hexdigest()[:12])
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
    target = target.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1]
    if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("//"):
        return None, None
    file_part, _, anchor = target.partition("#")
    file_part = unquote(file_part.split("?")[0])
    anchor = unquote(anchor)
    if not file_part:
        return doc_path, anchor
    base = file_part.lstrip("/") if file_part.startswith("/") else os.path.normpath(os.path.join(os.path.dirname(doc_path), file_part))
    return base.replace(os.sep, "/"), anchor


def strip_dot_slash(p):
    return p[2:] if p.startswith("./") else p


def find_links(all_docs, existing, report_paths):
    """Check links in the reported docs. Count inbound links from every doc."""
    by_path = {d["path"]: d for d in all_docs}
    tails = set()
    for e in existing:
        parts = e.split("/")
        tails.update("/".join(parts[i:]) for i in range(1, len(parts)))
    broken_links, missing_paths, inbound = [], [], collections.defaultdict(set)
    for d in all_docs:
        report = d["path"] in report_paths
        for lk in d["links"]:
            tgt, anchor = resolve(d["path"], lk["target"])
            if tgt is None:
                continue
            tgt_clean = tgt.rstrip("/")
            if tgt_clean in existing or os.path.join(tgt_clean, "README.md") in existing:
                if tgt_clean != d["path"]:
                    inbound[tgt_clean].add(d["path"])
                if report and anchor and tgt_clean in by_path:
                    if anchor.lower() not in {a.lower() for a in by_path[tgt_clean]["anchors"]} and not re.match(r"^L\d+", anchor):
                        broken_links.append({"file": d["path"], "line": lk["line"], "target": lk["target"], "why": "heading not found"})
            elif report and not any(e.startswith(tgt_clean + "/") for e in existing):
                broken_links.append({"file": d["path"], "line": lk["line"], "target": lk["target"], "why": "file not found"})
        for pm in d["paths"]:
            p = pm["path"]
            cands = {strip_dot_slash(p), os.path.normpath(os.path.join(os.path.dirname(d["path"]), p)).replace(os.sep, "/")}
            hit = next((c for c in cands if c in existing), None)
            if hit:
                if hit != d["path"]:
                    inbound[hit].add(d["path"])
            elif report and strip_dot_slash(p) not in tails:  # a path cut short, such as wire/host.ts, is not missing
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
        if inbound.get(p):
            continue
        base = os.path.basename(p)
        if base.lower() in ("readme.md", "agents.md", "claude.md", "skill.md", "license.md", "notice.md") or match_any(p, skip_orphan):
            continue
        if any(rel != p and p in text for rel, text in texts):
            continue
        orphans.append(p)
    return orphans


def make_batches(docs, limit, max_docs=6, solo=20000, overlaps=()):
    """Group docs for readers. Overlapping pairs go together when they fit. A big doc goes alone."""
    words = {d["path"]: d["words"] for d in docs}
    parent = {p: p for p in words}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    size = dict(words)
    for o in overlaps:
        a, b = find(o["a"]), find(o["b"])
        if a != b and size[a] + size[b] <= limit:
            parent[b] = a
            size[a] += size[b]
    groups = collections.defaultdict(list)
    for p in sorted(words):
        groups[find(p)].append(p)
    ordered = sorted(groups.values(), key=lambda g: g[0])
    batches, cur, cur_w = [], [], 0
    for g in ordered:
        w = sum(words[p] for p in g)
        if w >= solo or w > limit:
            if cur:
                batches.append(cur)
                cur, cur_w = [], 0
            batches.append(g)
            continue
        if cur and (cur_w + w > limit or len(cur) + len(g) > max_docs):
            batches.append(cur)
            cur, cur_w = [], 0
        cur += g
        cur_w += w
    if cur:
        batches.append(cur)
    return [{"batch": i + 1, "words": sum(words[p] for p in b), "docs": b} for i, b in enumerate(batches)]


PROTECTED_HASH = 2  # raise it when the hashed text changes, so an old baseline is refused
SETTINGS_KEYS = ("protected_hash", "paths", "protect", "exclude", "skip_orphan", "protect_marker", "min_words", "max_words",
                 "max_paragraph", "min_shared", "template_docs", "agent_notes")


def scan(root, paths, min_words=20, max_words=6000, max_paragraph=220, min_shared=30, min_share=0.15,
         protect=(), skip_orphan=(), exclude=(), protect_marker=DEFAULT_PROTECT_MARKER, template_docs=8, agent_notes=DEFAULT_AGENT_NOTES):
    marker_rx = re.compile(protect_marker, re.I)
    notes_rx = re.compile(agent_notes, re.I) if agent_notes else None
    files, not_scanned = all_files(root)
    existing = set(files)
    scope, _ = clean_paths(root, paths)
    all_paths, in_scope = [], set()
    for rel in files:
        if os.path.splitext(rel)[1].lower() not in DOC_EXT or match_any(rel, exclude):
            continue
        all_paths.append(rel)
        if not scope or any(s == "" or rel == s or rel.startswith(s.rstrip("/") + "/") for s in scope):
            in_scope.add(rel)
    all_docs = [parse_doc(rel, read(root, rel), protect, marker_rx, notes_rx) for rel in all_paths]
    docs = [d for d in all_docs if d["path"] in in_scope]
    rep = find_repeated_paragraphs(docs, min_words, template_docs)
    overlaps = find_overlaps(docs, min_shared, min_share)
    broken, missing, inbound = find_links(all_docs, existing, in_scope)
    orphans = find_orphans(root, docs, inbound, existing, skip_orphan)
    total_words = sum(d["words"] for d in docs)
    prot_words = sum(min(d["protected_words"], d["words"]) for d in docs)
    long_blocks = [
        {"file": d["path"], "line": p["line"], "words": p["words"], "list": p["list"]}
        for d in docs for p in d["paragraphs"]
        if p["words"] > max_paragraph and not p["protected"] and not p["text"].lstrip().startswith("|")
    ]
    weak = {
        "no_title": [d["path"] for d in docs if d["h1"] == 0],
        "several_titles": [d["path"] for d in docs if d["h1"] > 1],
        "empty_sections": [{"file": d["path"], **e} for d in docs for e in d["empty_sections"]],
        "markers": [{"file": d["path"], **m} for d in docs for m in d["markers"]],
        "long_blocks": sorted(long_blocks, key=lambda r: -r["words"]),
    }
    blocks = [{"file": d["path"], **b} for d in docs for b in d["protected_blocks"]]
    settings = {"paths": sorted(scope), "protect": sorted(protect), "exclude": sorted(exclude), "skip_orphan": sorted(skip_orphan),
                "protect_marker": protect_marker, "min_words": min_words, "max_words": max_words,
                "max_paragraph": max_paragraph, "min_shared": min_shared, "template_docs": template_docs,
                "agent_notes": agent_notes, "protected_hash": PROTECTED_HASH}
    return {
        "root": os.path.abspath(root),
        "settings": settings,
        "not_scanned": not_scanned,
        "totals": {
            "docs": len(docs), "words": total_words, "protected_words": prot_words,
            "cuttable_words": total_words - prot_words, "protected_blocks": len(blocks),
            "repeated_paragraph_groups": rep["groups"], "repeated_paragraph_words": rep["cuttable_words"],
            "template_paragraph_groups": rep["templates"],
            "overlapping_pairs": len(overlaps), "broken_links": len(broken),
            "missing_paths": len(missing), "orphans": len(orphans),
            "large_docs": sum(1 for d in docs if d["words"] > max_words),
            "empty_sections": len(weak["empty_sections"]), "markers": len(weak["markers"]),
            "docs_without_title": len(weak["no_title"]),
        },
        "docs": sorted(
            [{"path": d["path"], "words": d["words"], "lines": d["lines"], "protected_words": min(d["protected_words"], d["words"]),
              "status": d["status"], "headings": len(d["headings"]),
              "title": next((h["title"] for h in d["headings"] if h["level"] == 1), None),
              "outline": [h["title"] for h in d["headings"] if h["level"] == 2]} for d in docs],
            key=lambda r: -r["words"]),
        "protected_blocks": blocks,
        "repeated_paragraphs": rep["rows"],
        "overlaps": overlaps,
        "broken_links": [r for r in broken if r["file"] in in_scope],
        "missing_paths": [r for r in missing if r["file"] in in_scope],
        "orphans": orphans,
        "weak": weak,
    }


def not_scanned_line(paths):
    more = " and %d more" % (len(paths) - 10) if len(paths) > 10 else ""
    return "Not scanned (a symlink leads there, or it could not be read): %s%s." % (", ".join("`%s`" % p for p in paths[:10]), more)


def render(res, top, max_words):
    t, s = res["totals"], res["settings"]
    out = ["# Doc scan", "", "## Totals", "",
           "- Docs: %d, words: %d (protected: %d in %d blocks, open to edit: %d)" % (t["docs"], t["words"], t["protected_words"], t["protected_blocks"], t["cuttable_words"]),
           "- Repeated paragraphs: %d groups, %d words that a cut could remove. Template text (found in many docs, left alone): %d groups"
           % (t["repeated_paragraph_groups"], t["repeated_paragraph_words"], t["template_paragraph_groups"]),
           "- Overlapping doc pairs: %d" % t["overlapping_pairs"],
           "- Broken links: %d. Missing `paths`: %d. Orphan docs: %d" % (t["broken_links"], t["missing_paths"], t["orphans"]),
           "- Docs over %d words: %d. Empty sections: %d. To-do markers: %d. Docs with no title: %d"
           % (max_words, t["large_docs"], t["empty_sections"], t["markers"], t["docs_without_title"]), ""]
    if res["not_scanned"]:
        out += [not_scanned_line(res["not_scanned"]), ""]
    out += ["## Biggest docs", ""]
    for r in res["docs"][:top]:
        extra = " (status: %s)" % r["status"] if r["status"] else ""
        prot = ", %d protected" % r["protected_words"] if r["protected_words"] else ""
        out.append("- %d words%s: `%s`%s" % (r["words"], prot, r["path"], extra))
    out += ["", "## Repeated paragraphs", ""]
    rows = [r for r in res["repeated_paragraphs"] if not r["template"]][:top]
    for r in rows:
        where = ", ".join("`%s:%d`%s" % (w["file"], w["line"], " (protected)" if w["protected"] else "") for w in r["where"][:4])
        more = " and %d more" % (len(r["where"]) - 4) if len(r["where"]) > 4 else ""
        out.append("- %d copies of %d words (%d cuttable): %s%s. \"%s...\"" % (r["copies"], r["words"], r["cuttable_words"], where, more, r["preview"]))
    out += ["- none"] if not rows else []
    tmpl = [r for r in res["repeated_paragraphs"] if r["template"]][:top]
    if tmpl:
        out += ["", "Template text (the same paragraph in more than %d docs; a template or a lint may need it):" % s["template_docs"], ""]
        out += ["- %d copies of %d words: \"%s...\"" % (r["copies"], r["words"], r["preview"][:70]) for r in tmpl]
    out += ["", "## Overlapping docs", "", "Pairs that share runs of %d or more words (text found in many docs is left out):" % SHINGLE, ""]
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
    out += ["", "## Weak spots (outside protected text)", ""]
    out.append("- Empty sections: " + (", ".join("`%s:%d`" % (e["file"], e["line"]) for e in w["empty_sections"][:top]) or "none"))
    out.append("- To-do markers: " + (", ".join("`%s:%d`" % (e["file"], e["line"]) for e in w["markers"][:top]) or "none"))
    out.append("- Blocks over the length limit: " + (", ".join("`%s:%d` (%d words%s)" % (e["file"], e["line"], e["words"], ", a list" if e["list"] else "") for e in w["long_blocks"][:top]) or "none"))
    out.append("- No title: " + (", ".join("`%s`" % p for p in w["no_title"][:top]) or "none"))
    out += ["", "These are places to look. They are not verdicts. Protected text is counted but never offered as a cut."]
    return "\n".join(out) + "\n"


COMPARE_KEYS = [
    ("docs", "docs"), ("words", "words"), ("protected_words", "protected words"), ("protected_blocks", "protected blocks"),
    ("repeated_paragraph_words", "repeated-paragraph words"), ("overlapping_pairs", "overlapping pairs"),
    ("broken_links", "broken links"), ("missing_paths", "missing paths"), ("orphans", "orphan docs"),
    ("large_docs", "docs over the word limit"), ("empty_sections", "empty sections"),
    ("markers", "to-do markers"), ("docs_without_title", "docs with no title"),
]
WORSE_KEYS = ("broken_links", "missing_paths", "orphans", "empty_sections", "docs_without_title")


def protected_changes(before, after):
    """Match each protected block to the same text in the same doc. Report every block with no match.

    Each change gets a key made from the old block and from what stands there now. The key stops
    working when either one changes, so an approval covers one exact change."""
    left = list(after)

    def take(want):
        hit = next((b for b in left if want(b)), None)
        if hit:
            left.remove(hit)
        return hit
    lost = [b for b in before if not take(lambda a: (a["file"], a["hash"]) == (b["file"], b["hash"]))]
    moves = [take(lambda a: a["hash"] == b["hash"]) for b in lost]
    out, seen = [], collections.Counter()
    for b, move in zip(lost, moves):
        now = [move["file"]] if move else sorted(a["hash"] for a in left if a["file"] == b["file"])
        change = ["moved" if move else "changed", b["file"], b["hash"], now]
        seen[str(change)] += 1  # two equal blocks that went are two changes
        key = hashlib.sha1(json.dumps(change + [seen[str(change)]]).encode()).hexdigest()[:12]
        out.append({**b, "change": change[0], "to": move["file"] if move else None, "to_line": move["line"] if move else None, "key": key})
    return out


def compare(before, after, approved=()):
    """Return (text, changed_blocks, worse) without the approved changes. Raise ValueError when the
    two runs used different settings, or when an approval matches no change."""
    if before.get("settings") != after.get("settings"):
        keys = [k for k in SETTINGS_KEYS if before.get("settings", {}).get(k) != after["settings"].get(k)]
        raise ValueError("the baseline used different settings (%s). Run both with the same flags." % ", ".join(keys or ["unknown"]))
    out = ["# Doc scan: before and after", "", "| Measure | Before | After | Change |", "|---|---:|---:|---:|"]
    worse = []
    for key, label in COMPARE_KEYS:
        b, a = before["totals"].get(key), after["totals"].get(key)
        if b is None or a is None:
            continue
        out.append("| %s | %d | %d | %+d |" % (label, b, a, a - b))
        if key in WORSE_KEYS and a > b:
            worse.append(label)
    changes = protected_changes(before["protected_blocks"], after["protected_blocks"])
    stale = set(approved) - {b["key"] for b in changes}
    if stale:
        raise ValueError("--approve %s matches no change. The text is not what the owner approved: show them the change again." % ", ".join(sorted(stale)))
    lost = [b for b in changes if b["key"] not in approved]

    def line(b):
        where = "`%s:%d`" % (b["file"], b["line"])
        what = "%s moved to `%s:%d`" % (where, b["to"], b["to_line"]) if b["to"] else "%s changed or gone" % where
        return "- %s (%d words). After the owner's yes: `--approve %s`" % (what, b["words"], b["key"])
    if lost:
        out += ["", "PROTECTED TEXT CHANGED, GONE OR MOVED. Put it back, or get the owner's yes:", ""] + [line(b) for b in lost]
    if approved:
        out += ["", "Protected changes the owner approved: %d." % (len(changes) - len(lost))]
    if worse:
        out += ["", "Got worse: %s." % ", ".join(worse)]
    return "\n".join(out) + "\n", lost, worse


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="*", help="limit the scan to these folders or files")
    ap.add_argument("--root", default=".", help="repository root (default: current folder)")
    ap.add_argument("--protect", action="append", default=[], metavar="GLOB", help="treat whole docs that match as protected (repeatable)")
    ap.add_argument("--protect-marker", default=DEFAULT_PROTECT_MARKER, metavar="REGEX",
                    help="a section is protected when the italic line in brackets under its heading matches this (default: starts with human or author:, or says protected)")
    ap.add_argument("--agent-notes", default=DEFAULT_AGENT_NOTES, metavar="REGEX",
                    help="inside a protected section, a line that matches this starts the agent's own notes. They are not hashed, so an agent may add one (default: a line that starts with 'Agent notes'; give an empty value to turn it off)")
    ap.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="leave docs that match out of the scan (repeatable). Use it for docs that a tool reads, generated docs and vendored docs")
    ap.add_argument("--skip-orphan", action="append", default=[], metavar="GLOB", help="never report matching docs as orphans (repeatable)")
    ap.add_argument("--min-words", type=int, default=20, help="shortest paragraph that counts as a repeat (default 20)")
    ap.add_argument("--max-words", type=int, default=6000, help="large-doc limit (default 6000)")
    ap.add_argument("--max-paragraph", type=int, default=220, help="long-block limit (default 220)")
    ap.add_argument("--min-shared", type=int, default=30, help="shared %d-word runs before a pair is listed (default 30)" % SHINGLE)
    ap.add_argument("--template-docs", type=int, default=8, help="a paragraph in more docs than this is template text (default 8)")
    ap.add_argument("--top", type=int, default=10, help="rows per section (default 10)")
    ap.add_argument("--json", action="store_true", help="print JSON, not Markdown")
    ap.add_argument("--batches", type=int, metavar="WORDS", help="print reader batches of about this many words (6 docs at most; a doc over 20000 words goes alone)")
    ap.add_argument("--compare", metavar="BEFORE.json", help="print a before and after table against an earlier --json run made with the same flags. Exit 3 when protected text changed, went or moved to another doc")
    ap.add_argument("--approve", action="append", default=[], metavar="KEY",
                    help="with --compare: the key of one protected change that the owner said yes to (repeatable). It stops working when the text changes again")
    ap.add_argument("--fail-on-worse", action="store_true", help="with --compare: exit 4 when broken links, missing paths, orphans, empty sections or untitled docs went up")
    args = ap.parse_args(argv)
    if not os.path.isdir(args.root):
        sys.stderr.write("doc_scan: root is not a folder: %s\n" % args.root)
        return 2
    for flag, pattern in (("--protect-marker", args.protect_marker), ("--agent-notes", args.agent_notes)):
        try:
            re.compile(pattern)
        except re.error as err:
            sys.stderr.write("doc_scan: %s is not a valid pattern: %s\n" % (flag, err))
            return 2
    _, missing = clean_paths(args.root, args.paths)
    if missing:
        sys.stderr.write("doc_scan: path not found under the root, or behind a symlink: %s\n" % ", ".join(missing))
        return 2
    try:
        res = scan(args.root, args.paths, args.min_words, args.max_words, args.max_paragraph, args.min_shared, 0.15,
               args.protect, args.skip_orphan, args.exclude, args.protect_marker, args.template_docs, args.agent_notes)
    except OSError as err:  # a file went, or became a symlink, during the scan
        sys.stderr.write("doc_scan: could not read a file: %s\n" % err)
        return 2
    if res["totals"]["docs"] == 0 and not args.compare:
        sys.stderr.write("doc_scan: no Markdown docs matched. Check --root and the paths.\n")
        return 2
    if args.compare:
        try:
            with open(args.compare, encoding="utf-8") as fh:
                before = json.load(fh)
            if "totals" not in before or "settings" not in before:
                raise ValueError("it is not a doc_scan --json file")
            text, lost, worse = compare(before, res, args.approve)
        except (OSError, ValueError) as err:
            sys.stderr.write("doc_scan: cannot compare with %s: %s\n" % (args.compare, err))
            return 2
        sys.stdout.write(text)
        if lost:
            return 3
        return 4 if (worse and args.fail_on_worse) else 0
    if args.batches:
        batches = make_batches(res["docs"], args.batches, overlaps=res["overlaps"])
        if args.json:
            json.dump(batches, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            for b in batches:
                sys.stdout.write("Batch %d (%d words, %d docs): %s\n" % (b["batch"], b["words"], len(b["docs"]), ", ".join(b["docs"])))
        return 0
    if args.json:
        json.dump(res, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render(res, args.top, args.max_words))
    return 0


if __name__ == "__main__":
    sys.exit(main())
