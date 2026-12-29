#!/usr/bin/env python3
"""Walk every function in a code base and report which ones need a human look.

It reads files and changes nothing. For each production function it works out:
  1. uses: how many places call or name it (production code, tests, other files);
  2. whether it is exported but used only in its own file;
  3. whether another function has the same body (exact, same shape) or a
     near copy of it elsewhere.

A flag is a place to look. It is not a verdict. Read the code and the git
history before you cut. Languages: TypeScript and JavaScript (read by a small
masker, not a full parser) and Python (the standard `ast` module). Source
files in other languages are left out, and the run says how many. A function
the reader cannot close is also reported, not dropped silently. Python 3.9 or
later, standard library only.
"""
import argparse
import ast
import collections
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slop_scan as base  # noqa: E402  (the sibling scanner: same file rules)

JS_EXT = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
TEXT_EXT = JS_EXT | {".py", ".json", ".md", ".yml", ".yaml", ".html", ".css", ".sh", ".toml", ".txt", ".feature"}
SKIP_REF_SUFFIX = ("package-lock.json", ".lock", ".min.js", ".snap")
MAX_REF_BYTES = 2_000_000
CONTROL = {
    "if", "for", "while", "switch", "catch", "function", "return", "else", "do", "try",
    "with", "typeof", "new", "await", "yield", "delete", "void", "super", "import", "export",
}
KEYWORDS = CONTROL | {
    "const", "let", "var", "class", "extends", "async", "this", "null", "undefined", "true",
    "false", "in", "of", "instanceof", "throw", "break", "continue", "case", "default", "static",
    "get", "set", "from", "as", "type", "interface", "enum", "public", "private", "protected",
}
ENTRY_NAMES = {"main", "default", "handler", "render", "setup", "teardown", "constructor"}
REGEX_PREV = set("(,=:[!&|?{;+-*%~^")
TOKEN = re.compile(
    r"[A-Za-z_$][\w$]*|\d[\w.]*|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|=>|[=!]==?|&&|\|\||\?\?|\.\.\.|[^\s\w]"
)
IDENT = re.compile(r"[A-Za-z_$][\w$]*")
IMPORT_EXPORT_LINE = re.compile(r"^\s*(?:import\b(?!\s*\()|export\s*(?:\*|\{|type\s*\{)|\}\s*from\b)")
FROM_LINE = re.compile(r"\bfrom\s+['\"]")


def mask_js(src):
    """Return (code, plain). `code` has comments, strings, templates and regex
    literals blanked. `plain` has only comments blanked. Newlines stay, so line
    numbers match. Same length as `src`."""
    n = len(src)
    code = list(src)
    plain = list(src)

    def blank(arr, a, b):
        for k in range(a, b):
            if arr[k] != "\n":
                arr[k] = " "

    i = 0
    stack = []  # for template literals: brace depth inside a ${ } expression
    last = ""  # last significant character, for the regex heuristic
    last_word = ""
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            j = src.find("\n", i)
            j = n if j < 0 else j
            blank(code, i, j)
            blank(plain, i, j)
            i = j
            continue
        if c == "/" and nxt == "*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            blank(code, i, j)
            blank(plain, i, j)
            i = j
            continue
        if c in "'\"":
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            j = min(j + 1, n)
            blank(code, i + 1, max(i + 1, j - 1))
            last = c
            i = j
            continue
        if c == "`" or (c == "}" and stack and stack[-1] == 0):
            if c == "}":
                stack.pop()
                code[i] = " "
            j = i + 1
            start = i
            while j < n:
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == "`":
                    blank(code, start, j + 1)
                    j += 1
                    break
                if src[j] == "$" and j + 1 < n and src[j + 1] == "{":
                    blank(code, start, j + 2)
                    stack.append(0)
                    j += 2
                    break
                j += 1
            last = "`"
            i = j
            continue
        if c == "{" and stack:
            stack[-1] += 1
        elif c == "}" and stack:
            stack[-1] -= 1
        if c == "/" and (last == "" or last in REGEX_PREV or last_word in ("return", "typeof", "case")):
            j = i + 1
            in_class = False
            while j < n and src[j] != "\n":
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == "[":
                    in_class = True
                elif src[j] == "]":
                    in_class = False
                elif src[j] == "/" and not in_class:
                    break
                j += 1
            if j < n and src[j] == "/":
                j += 1
                while j < n and src[j].isalpha():
                    j += 1
                blank(code, i, j)
                last = "/"
                i = j
                continue
        if not c.isspace():
            last = c
            if c.isalnum() or c in "_$":
                m = IDENT.match(src, i)
                if m:
                    last_word = m.group(0)
                    last = "a"
                    i = m.end()
                    continue
            else:
                last_word = ""
        i += 1
    return "".join(code), "".join(plain)


def match_close(code, i, open_c, close_c):
    """Index of the bracket that closes the one at code[i], or -1."""
    depth = 0
    n = len(code)
    while i < n:
        ch = code[i]
        if ch == open_c:
            depth += 1
        elif ch == close_c:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


FUNC_DECL = re.compile(
    r"(?:^|(?<=[\s;}]))(export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)"
)
VAR_FN = re.compile(
    r"(?:^|(?<=[\s;}]))(export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=;(]*?)?=\s*"
    r"(?:async\s+)?(?:function\b[^(]*(?=\()|(?=<|\()|([A-Za-z_$][\w$]*)\s*=>)"
)
METHOD = re.compile(
    r"^([ \t]*)((?:(?:public|private|protected|static|readonly|override|async|get|set)\s+)*)"
    r"([A-Za-z_$][\w$]*)\s*(?=[<(])",
    re.M,
)
FIELD_FN = re.compile(
    r"^([ \t]*)((?:(?:public|private|protected|static|readonly)\s+)*)"
    r"([A-Za-z_$][\w$]*)\s*([:=])\s*(?:async\s+)?(?:function\b[^(]*)?(?=[<(])",
    re.M,
)


def skip_ws(code, i):
    while i < len(code) and code[i] in " \t\r\n":
        i += 1
    return i


def angle_close(code, i):
    """code[i] is `<`. Return the index after its matching `>`, or -1. A `=>`
    inside the type does not close it."""
    depth = 0
    n = len(code)
    while i < n:
        ch = code[i]
        if ch == "<":
            depth += 1
        elif ch == ">" and code[i - 1] != "=":
            depth -= 1
            if depth == 0:
                return i + 1
        elif ch in ";" or (ch == "{" and depth == 0):
            return -1
        i += 1
    return -1


def open_paren(code, i):
    """From i, skip a generic list, then return the index of `(`, or -1."""
    i = skip_ws(code, i)
    if i < len(code) and code[i] == "<":
        i = angle_close(code, i)
        if i < 0:
            return -1
        i = skip_ws(code, i)
    return i if i < len(code) and code[i] == "(" else -1


def body_brace(code, pc):
    """After the `)` at pc, skip a return type, even one that holds an object
    type, and return the index of the body `{`, or -1 on `;` or a type only."""
    i = skip_ws(code, pc + 1)
    if i < len(code) and code[i] == ":":
        i += 1
        depth = 0
        prev = ":"
        while i < len(code):
            ch = code[i]
            if ch == ";" and depth == 0:
                return -1
            if ch in "([<":
                depth += 1
            elif ch in ")]" or (ch == ">" and code[i - 1] != "="):
                depth -= 1
            elif ch == "{":
                if prev in ":|&<,(" or depth > 0:
                    close = match_close(code, i, "{", "}")
                    if close < 0:
                        return -1
                    i = close
                else:
                    return i
            if not ch.isspace():
                prev = ch
            i += 1
        return -1
    return i if i < len(code) and code[i] == "{" else -1


def arrow_at(code, pc):
    """After the `)` at pc, return the index just after `=>`, allowing a return
    type between them, or -1."""
    window = code[pc + 1 : pc + 600]
    m = re.match(r"\s*(?::[^;=]*?)?=>", window)
    return pc + 1 + m.end() if m else -1


def arrow_end(code, j):
    j = skip_ws(code, j)
    if j < len(code) and code[j] == "{":
        return match_close(code, j, "{", "}")
    return expression_end(code, j) - 1


def find_js_functions(code, plain):
    """Return (functions, unread). Each function is a dict with character
    offsets. `unread` lists the names whose end could not be found."""
    found = []
    unread = []
    seen = set()

    def add(name, kind, exported, start, end):
        key = (name, start)
        if key in seen:
            return
        seen.add(key)
        if end < 0:
            unread.append((name, start))
            return
        found.append({"name": name, "kind": kind, "exported": exported, "start": start, "end": end})

    for m in FUNC_DECL.finditer(code):
        po = open_paren(code, m.end())
        if po < 0:
            continue
        pc = match_close(code, po, "(", ")")
        if pc < 0:
            continue
        b = body_brace(code, pc)
        if b < 0:
            continue  # an overload or a type only
        add(m.group(2), "function", bool(m.group(1)), m.start(), match_close(code, b, "{", "}"))
    for m in VAR_FN.finditer(code):
        name = m.group(2)
        if m.group(3):  # name = x => ...
            arrow = code.find("=>", m.end())
            add(name, "arrow", bool(m.group(1)), m.start(), arrow_end(code, arrow + 2))
            continue
        po = open_paren(code, m.end())
        if po < 0:
            continue
        pc = match_close(code, po, "(", ")")
        if pc < 0:
            continue
        if "function" in m.group(0):
            b = body_brace(code, pc)
            if b >= 0:
                add(name, "function", bool(m.group(1)), m.start(), match_close(code, b, "{", "}"))
            continue
        a = arrow_at(code, pc)
        if a >= 0:
            add(name, "arrow", bool(m.group(1)), m.start(), arrow_end(code, a))
    for m in FIELD_FN.finditer(code):
        name = m.group(3)
        if name in CONTROL or name in {"case", "default"}:
            continue
        po = open_paren(code, m.end())
        if po < 0:
            continue
        pc = match_close(code, po, "(", ")")
        if pc < 0:
            continue
        a = arrow_at(code, pc)
        if a < 0:
            continue
        # `name: (a) => x` can be a type in an interface: keep it only with a block body
        if m.group(4) == ":" and code[skip_ws(code, a) : skip_ws(code, a) + 1] != "{":
            continue
        add(name, "arrow", False, m.start(3), arrow_end(code, a))
    for m in METHOD.finditer(code):
        name = m.group(3)
        if name in CONTROL:
            continue
        k = m.start() - 1
        while k >= 0 and code[k] in " \t\r\n":
            k -= 1
        if k >= 0 and code[k] not in "{};,)]":
            continue  # a call that continues the line above, not a method
        po = open_paren(code, m.end())
        if po < 0:
            continue
        pc = match_close(code, po, "(", ")")
        if pc < 0:
            continue
        b = body_brace(code, pc)
        if b < 0 or code[skip_ws(code, pc + 1) : skip_ws(code, pc + 1) + 2] == "=>":
            continue
        add(name, "method", False, m.start(3), match_close(code, b, "{", "}"))
    listed = set()
    for chunk in re.findall(r"export\s*\{([^}]*)\}", code):
        for part in chunk.split(","):
            w = part.strip().split(" as ")[0].strip()
            if w:
                listed.add(w)
    for d in re.findall(r"export\s+default\s+([A-Za-z_$][\w$]*)\s*;", code):
        listed.add(d)
    for f in found:
        if f["name"] in listed:
            f["exported"] = True
    return found, unread


def expression_end(code, j):
    depth = 0
    n = len(code)
    while j < n:
        ch = code[j]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth < 0:
                return j
        elif ch == ";" and depth == 0:
            return j
        elif ch == "," and depth == 0:
            return j
        j += 1
    return n


def find_py_functions(src):
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return [], []
    offs = [0]
    for ln in src.splitlines(keepends=True):
        offs.append(offs[-1] + len(ln))
    out = []

    def visit(node, in_class):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                first = min([child.lineno] + [d.lineno for d in child.decorator_list])
                special = bool(child.decorator_list) or (child.name.startswith("__") and child.name.endswith("__"))
                out.append(
                    {"name": child.name, "kind": "method" if (in_class or special) else "function",
                     "exported": False, "start": offs[first - 1], "end": offs[child.end_lineno] - 1,
                     "special": special}
                )
            visit(child, isinstance(child, ast.ClassDef))

    visit(tree, False)
    return out, []


def tokens_of(text, lang):
    return TOKEN.findall(text)


def shape_of(tokens):
    out = []
    for t in tokens:
        if t[0].isalpha() or t[0] in "_$":
            out.append(t if t in KEYWORDS else "I")
        elif t[0].isdigit() or t[0] in "\"'`":
            out.append("L")
        else:
            out.append(t)
    return out


def list_all_files(root):
    """Return ({path: text}, paths left out because a symlink leads there or they cannot be read)."""
    import subprocess

    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, check=True, env=base.git_env(),
        ).stdout.decode("utf-8", "replace")
        found = [p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        found = []
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in {".git", "node_modules"}]
            found += [os.path.relpath(os.path.join(dp, f), root) for f in fn + [d for d in dn if os.path.islink(os.path.join(dp, d))]]
    texts, not_scanned = {}, []
    for rel in sorted(set(found)):
        full = os.path.join(root, rel)
        if rel.endswith(SKIP_REF_SUFFIX):
            continue
        if base.through_symlink(root, rel):
            if rel.split("/")[-1] not in base.SKIP_DIRS:
                not_scanned.append(rel)
            continue
        if not os.path.isfile(full) or os.path.getsize(full) > MAX_REF_BYTES:
            continue
        try:
            text = base.read_inside(root, rel)
        except OSError:
            not_scanned.append(rel)
            continue
        if "\0" not in text[:2000]:
            texts[rel] = text
    return texts, not_scanned


def classify_file(rel):
    if base.is_test(rel) or base.is_support(rel):
        return "test"
    if os.path.splitext(rel)[1] in base.CODE_EXT:
        return "prod"
    return "other"


def build(root, scope):
    texts, not_scanned = list_all_files(root)
    # identifier index: name -> kind -> file -> count, with import lines kept apart
    uses = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    imports = collections.defaultdict(set)
    for rel, text in texts.items():
        kind = classify_file(rel)
        in_import = False
        for line in text.split("\n"):
            s = line.strip()
            skip = False
            if in_import:
                skip = True
                if FROM_LINE.search(s) or s.startswith("}") and "from" in s:
                    in_import = False
                if s.endswith(";") or "from" in s:
                    in_import = False
            elif IMPORT_EXPORT_LINE.match(line) and not s.startswith("export const") and not s.startswith("export function"):
                skip = True
                if (s.startswith("import") or s.startswith("export")) and "{" in s and "}" not in s:
                    in_import = True
            if skip:
                for w in IDENT.findall(line):
                    imports[w].add(rel)
                continue
            for w in IDENT.findall(line):
                uses[w][kind][rel] += 1
    fns = []
    unread = []
    skipped = collections.Counter()
    walked_files = 0
    for rel in sorted(texts):
        ext = os.path.splitext(rel)[1]
        if classify_file(rel) == "prod" and ext not in JS_EXT | {".py"}:
            if not (scope and not any(rel == p or rel.startswith(p.rstrip("/") + "/") for p in scope)):
                skipped[ext] += 1
        if classify_file(rel) != "prod" or ext not in JS_EXT | {".py"}:
            continue
        if scope and not any(rel == p or rel.startswith(p.rstrip("/") + "/") for p in scope):
            continue
        if any(part in base.SKIP_DIRS for part in rel.split("/")[:-1]):
            continue
        src = texts[rel]
        walked_files += 1
        if ext == ".py":
            raw, bad = find_py_functions(src)
            code = plain = src
        else:
            code, plain = mask_js(src)
            raw, bad = find_js_functions(code, plain)
        nl = [0]
        for m in re.finditer("\n", src):
            nl.append(m.end())
        import bisect

        for name, at in bad:
            unread.append((rel, bisect.bisect_right(nl, at), name))
        for f in raw:
            body = plain[f["start"] : f["end"] + 1]
            toks = tokens_of(body, ext)
            if f["name"] in toks:
                toks.remove(f["name"])  # a copy under another name is still the same body
            f_line = bisect.bisect_right(nl, f["start"])
            e_line = bisect.bisect_right(nl, max(f["start"], f["end"]))
            fns.append(
                {
                    "file": rel, "name": f["name"], "kind": f["kind"], "exported": f["exported"],
                    "line": f_line, "end_line": e_line, "lines": e_line - f_line + 1,
                    "tokens": toks, "special": f.get("special", False),
                }
            )
    return fns, uses, imports, texts, unread, skipped, walked_files, not_scanned


def own_uses(fn, texts):
    """Occurrences of the function's name inside its own span (recursion and the
    definition itself)."""
    lines = texts[fn["file"]].split("\n")[fn["line"] - 1 : fn["end_line"]]
    return sum(len(re.findall(r"(?<![\w$])%s(?![\w$])" % re.escape(fn["name"]), l)) for l in lines)


def analyse(fns, uses, imports, texts, min_tokens, near, min_near_tokens):
    defs = collections.Counter((f["name"],) for f in fns)
    by_name_file = collections.Counter((f["name"], f["file"]) for f in fns)
    rows = []
    for f in fns:
        u = uses.get(f["name"], {})
        total = {k: sum(v.values()) for k, v in u.items()}
        # take away the definition's own span, and other definitions of the same name
        own = own_uses(f, texts)
        prod = total.get("prod", 0)
        in_own_file = u.get("prod", collections.Counter()).get(f["file"], 0)
        other_defs = defs[(f["name"],)] - 1
        overloads = 0
        if os.path.splitext(f["file"])[1] != ".py":
            decl = len(re.findall(r"\bfunction\s*\*?\s*%s\b" % re.escape(f["name"]), texts[f["file"]]))
            overloads = max(0, decl - 1) if f["kind"] == "function" else 0
        prod_ex = max(0, prod - own - other_defs - overloads)
        in_own_ex = max(0, in_own_file - own - (by_name_file[(f["name"], f["file"])] - 1))
        prod_elsewhere = prod_ex - in_own_ex
        flags = []
        n_test = total.get("test", 0)
        n_other = total.get("other", 0)
        importers = [x for x in imports.get(f["name"], ()) if x != f["file"]]
        imported = len([x for x in importers if classify_file(x) != "test"])
        n_test += len([x for x in importers if classify_file(x) == "test"])
        only_docs = n_other > 0 and all(x.endswith(".md") for x in u.get("other", {}))
        if f.get("special"):
            pass  # a decorator or a dunder name: something else calls it
        elif f["kind"] != "method" and f["name"] not in ENTRY_NAMES:
            if prod_ex == 0 and n_test == 0 and n_other == 0 and imported == 0:
                flags.append("unreferenced")
            elif prod_ex == 0 and n_test == 0 and imported == 0 and only_docs:
                flags.append("docs-only")
            elif prod_ex == 0 and imported == 0 and n_other == 0 and n_test > 0:
                flags.append("test-only")
            elif f["exported"] and imported == 0 and n_test == 0 and prod_elsewhere <= 0 and prod_ex > 0:
                flags.append("export-unused-outside")
        elif f["kind"] == "method" and prod_ex == 0 and n_test == 0 and n_other == 0 and f["name"] not in ENTRY_NAMES:
            flags.append("method-unreferenced")
        rows.append(
            {
                "file": f["file"], "line": f["line"], "name": f["name"], "kind": f["kind"],
                "exported": f["exported"], "lines": f["lines"], "tokens": len(f["tokens"]),
                "uses_prod": prod_ex, "uses_test": n_test, "uses_other": n_other, "imported_by": imported,
                "flags": flags,
            }
        )
    # same-body and near-copy groups
    exact = collections.defaultdict(list)
    shape = collections.defaultdict(list)
    shingles = []
    for idx, f in enumerate(fns):
        toks = f["tokens"]
        if len(toks) < min_tokens:
            shingles.append(None)
            continue
        h = hashlib.sha1(" ".join(toks).encode()).hexdigest()
        exact[h].append(idx)
        sh = shape_of(toks)
        shape[hashlib.sha1(" ".join(sh).encode()).hexdigest()].append(idx)
        shingles.append({hash(tuple(sh[k : k + 5])) for k in range(max(1, len(sh) - 4))} if len(sh) >= min_near_tokens else None)
    groups = []
    used = set()
    exact_sets = set()
    for kind, table in (("same body", exact), ("same shape", shape)):
        for idxs in table.values():
            if len(idxs) < 2:
                continue
            if kind == "same body":
                exact_sets.add(frozenset(idxs))
            elif frozenset(idxs) in exact_sets:
                continue  # the same functions are already listed as the same body
            used.update(idxs)
            groups.append({"kind": kind, "members": [(fns[i]["file"], fns[i]["line"], fns[i]["name"], fns[i]["lines"]) for i in idxs]})
    # near copies: inverted index on shingles that few functions share
    index = collections.defaultdict(list)
    for i, s in enumerate(shingles):
        if s:
            for h in s:
                index[h].append(i)
    pair_hits = collections.Counter()
    for h, idxs in index.items():
        if 2 <= len(idxs) <= 12:
            for a in range(len(idxs)):
                for b in range(a + 1, len(idxs)):
                    pair_hits[(idxs[a], idxs[b])] += 1
    near_pairs = []
    for (a, b), hit in pair_hits.items():
        if a in used and b in used:
            continue
        sa, sb = shingles[a], shingles[b]
        if hit < 0.5 * min(len(sa), len(sb)):
            continue
        j = len(sa & sb) / len(sa | sb)
        if j >= near and (fns[a]["file"], fns[a]["line"]) != (fns[b]["file"], fns[b]["line"]):
            near_pairs.append((j, a, b))
    near_pairs.sort(reverse=True)
    near_groups = [
        {
            "kind": "near copy (%d%%)" % round(100 * j),
            "members": [(fns[i]["file"], fns[i]["line"], fns[i]["name"], fns[i]["lines"]) for i in (a, b)],
        }
        for j, a, b in near_pairs
    ]
    return rows, groups, near_groups


def area_of(rel, depth):
    parts = rel.split("/")
    return "/".join(parts[: min(depth, len(parts) - 1)]) or "."


def render(rows, groups, near_groups, top, scope_files, depth, meta=None):
    flagged = [r for r in rows if r["flags"]]
    cnt = collections.Counter(fl for r in flagged for fl in r["flags"])
    out = ["# Function walk", ""]
    meta = meta or {}
    out.append("Files walked: %d. Functions found: %d." % (scope_files, len(rows)))
    if meta.get("unread"):
        out.append("Could not read %d function(s): see the notice on stderr." % len(meta["unread"]))
    if meta.get("not_scanned"):
        out.append(base.not_scanned_line(meta["not_scanned"]))
    if meta.get("skipped"):
        out.append("Left out (other languages): %s." % ", ".join("%s %d" % (k, v) for k, v in sorted(meta["skipped"].items())))
    out.append(
        "Flags: %s. Copy groups: %d same body or shape, %d near copies."
        % (", ".join("%s %d" % (k, v) for k, v in sorted(cnt.items())) or "none", len(groups), len(near_groups))
    )
    out.append("")
    out.append("## Areas")
    out.append("")
    out.append("| Area | Functions | Lines in functions | Flagged |")
    out.append("|---|---:|---:|---:|")
    by = collections.defaultdict(lambda: [0, 0, 0])
    for r in rows:
        a = by[area_of(r["file"], depth)]
        a[0] += 1
        a[1] += r["lines"]
        a[2] += 1 if r["flags"] else 0
    for k, v in sorted(by.items(), key=lambda kv: -kv[1][1]):
        out.append("| `%s` | %d | %d | %d |" % (k, v[0], v[1], v[2]))
    out.append("")
    out.append("## Flagged functions")
    out.append("")
    if not flagged:
        out.append("- none")
    for fl in ("unreferenced", "method-unreferenced", "docs-only", "test-only", "export-unused-outside"):
        sel = [r for r in flagged if fl in r["flags"]]
        if not sel:
            continue
        out.append("### %s (%d)" % (fl, len(sel)))
        out.append("")
        for r in sorted(sel, key=lambda r: -r["lines"])[:top]:
            out.append(
                "- `%s:%d` `%s` (%d lines; prod %d, tests %d, other %d, imported by %d)"
                % (r["file"], r["line"], r["name"], r["lines"], r["uses_prod"], r["uses_test"], r["uses_other"], r["imported_by"])
            )
        out.append("")
    out.append("## Copy groups")
    out.append("")
    allg = groups + near_groups
    if not allg:
        out.append("- none")
    for g in sorted(allg, key=lambda g: -sum(m[3] for m in g["members"]))[:top]:
        out.append("- %s: %s" % (g["kind"], "; ".join("`%s:%d` `%s` (%d)" % m for m in g["members"][:6])))
    out += ["", "These are places to look. They are not verdicts."]
    return "\n".join(out) + "\n"


def write_batches(path, rows, groups, near_groups, depth):
    """One Markdown file per area: every function, so a reviewer can walk it.

    The file name ends in a hash of the area, because two areas can read the same once the
    slashes go (`a/b` and `a__b`). `manifest.json` lists the functions each file holds. No
    file is ever overwritten."""
    os.makedirs(path, exist_ok=True)
    areas = collections.defaultdict(list)
    for r in rows:
        areas[area_of(r["file"], depth)].append(r)
    glist = groups + near_groups
    written, batches = [], []
    for area, rs in sorted(areas.items()):
        slug = re.sub(r"[^\w.-]+", "__", area).strip("._") or "root"
        name = "%s-%s.md" % (slug, hashlib.sha256(area.encode("utf-8", "surrogateescape")).hexdigest()[:10])
        lines = ["# Walk batch: %s" % area, "", "%d functions. Copy-group members are marked `copy`." % len(rs), ""]
        member = {(m[0], m[1]) for g in glist for m in g["members"]}
        lines.append("| Where | Name | Lines | Uses prod/test/other | Flags |")
        lines.append("|---|---|---:|---|---|")
        for r in sorted(rs, key=lambda r: (r["file"], r["line"])):
            fl = list(r["flags"]) + (["copy"] if (r["file"], r["line"]) in member else [])
            lines.append(
                "| `%s:%d` | `%s` | %d | %d/%d/%d | %s |"
                % (r["file"], r["line"], r["name"], r["lines"], r["uses_prod"], r["uses_test"], r["uses_other"], ", ".join(fl))
            )
        mine = [g for g in glist if any(area_of(m[0], depth) == area for m in g["members"])]
        if mine:
            lines += ["", "## Copy groups that touch this area", ""]
            for g in mine:
                lines.append("- %s: %s" % (g["kind"], "; ".join("`%s:%d` `%s` (%d)" % m for m in g["members"][:6])))
        fp = os.path.join(path, name)
        with open(fp, "x", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        written.append(fp)
        batches.append({"area": area, "file": name, "functions": ["%s:%d:%s" % (r["file"], r["line"], r["name"]) for r in rs]})
    fp = os.path.join(path, "manifest.json")
    with open(fp, "x", encoding="utf-8") as fh:
        json.dump({"functions": sum(len(b["functions"]) for b in batches), "batches": batches}, fh, indent=1)
        fh.write("\n")
    return written + [fp]


def walk(root, scope, min_tokens=40, near=0.7, min_near_tokens=50):
    fns, uses, imports, texts, unread, skipped, walked, not_scanned = build(root, scope)
    rows, groups, near_groups = analyse(fns, uses, imports, texts, min_tokens, near, min_near_tokens)
    walk.meta = {"unread": unread, "skipped": dict(skipped), "files": walked, "not_scanned": not_scanned}
    return rows, groups, near_groups


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="*", help="limit the walk to these folders or files")
    ap.add_argument("--root", default=".", help="repository root (default: current folder)")
    ap.add_argument("--top", type=int, default=25, help="rows per section in the report (default 25; use --batches or --json for all)")
    ap.add_argument("--min-tokens", type=int, default=40, help="smallest function that counts as a copy (default 40 tokens)")
    ap.add_argument("--near", type=float, default=0.7, help="near-copy similarity from 0 to 1 (default 0.7)")
    ap.add_argument("--min-near-tokens", type=int, default=50, help="smallest function checked for near copies (default 50 tokens)")
    ap.add_argument("--depth", type=int, default=3, help="folder depth that names an area (default 3)")
    ap.add_argument("--batches", metavar="DIR", help="write one Markdown file per area with every function")
    ap.add_argument("--json", action="store_true", help="print JSON, not Markdown")
    args = ap.parse_args(argv)
    if not os.path.isdir(args.root):
        sys.stderr.write("fn_walk: root is not a folder: %s\n" % args.root)
        return 2
    _, missing = base.clean_paths(args.root, args.paths)
    if missing:
        sys.stderr.write("fn_walk: path not found under the root, or behind a symlink: %s\n" % ", ".join(missing))
        return 2
    scope, _ = base.clean_paths(args.root, args.paths)
    rows, groups, near_groups = walk(args.root, scope, args.min_tokens, args.near, args.min_near_tokens)
    if not rows:
        sys.stderr.write("fn_walk: no functions found. Check --root and the paths. TypeScript, JavaScript and Python only.\n")
        return 2
    meta = getattr(walk, "meta", {})
    if meta.get("not_scanned"):
        sys.stderr.write("fn_walk: not scanned, behind a symlink or unreadable: %s\n" % ", ".join(meta["not_scanned"]))
    if meta.get("skipped"):
        sys.stderr.write(
            "fn_walk: left out source files in other languages: %s\n"
            % ", ".join("%s %d" % (k, v) for k, v in sorted(meta["skipped"].items()))
        )
    if meta.get("unread"):
        sys.stderr.write(
            "fn_walk: could not find the end of %d function(s); read them by hand: %s\n"
            % (len(meta["unread"]), "; ".join("%s:%d %s" % u for u in meta["unread"][:12]))
        )
    if args.batches:
        if os.path.isdir(args.batches) and os.listdir(args.batches):
            sys.stderr.write("fn_walk: --batches folder is not empty: %s\n" % args.batches)
            return 2
        for fp in write_batches(args.batches, rows, groups, near_groups, args.depth):
            sys.stderr.write("wrote %s\n" % fp)
    if args.json:
        json.dump({"functions": rows, "copy_groups": groups, "near_copies": near_groups}, sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render(rows, groups, near_groups, args.top, meta.get("files", 0), args.depth, meta))
    return 0


if __name__ == "__main__":
    sys.exit(main())
