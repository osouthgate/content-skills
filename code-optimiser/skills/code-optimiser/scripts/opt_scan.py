#!/usr/bin/env python3
"""Find places where code is slow, badly cached or insecure. It reads files and changes nothing.

Three groups of signals:
  perf      database calls in loops, lookups in loops, sync I/O, unbounded queries
  cache     unbounded caches, caches whose key has no user or tenant part
  security  OWASP Top 10:2025 signals (injection, access control, crypto,
            misconfiguration, supply chain, integrity, logging, error handling)

Every row is a place to look. It is not a verdict. The scanner matches text
patterns. It does not run the code, it does not follow data flow, and it never
prints the text it matched (a hit may be a secret). Read the code before you act.
Python 3.9 or later, standard library only.
"""
import argparse
import collections
import json
import os
import re
import subprocess
import sys

CODE_EXT = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte", ".astro", ".py", ".go", ".rs", ".java", ".kt", ".rb", ".php", ".cs", ".sh", ".bash", ".sql"}
EXTRA_NAMES = {"package.json", "Dockerfile"}
SKIP_DIRS = {
    "node_modules", "vendor", "dist", "build", "out", "target", "__pycache__", ".git",
    "__snapshots__", ".next", "coverage", ".venv", "venv",
}
SKIP_SUFFIX = (".min.js", ".d.ts", ".lock", ".snap")
TEST_NAME = re.compile(r"(\.test\.|\.spec\.|(^|/)test_[^/]*$|_test\.[a-z]+$|(^|/)conftest\.py$)")
TEST_DIR = re.compile(r"(^|/)(tests?|__tests__|e2e|spec|fixtures?)/")
TOOL_DIR = re.compile(r"(^|/)(scripts?|bin|cli|migrations?|tools?|examples?|docs?|evals?|benchmarks?)/")
COMMENT = re.compile(r"^\s*(//|#|\*|/\*|--)")

SQL_WORD = re.compile(r"\b(SELECT\s.+\sFROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b")
SCOPE_WORDS = re.compile(r"user|tenant|org|account|owner|principal|scope|session|actor|member|workspace", re.I)
SCOPE_CONTEXT = re.compile(r"user_?id|tenant|account_?id|principal|req\.user|ctx\.user|org_?id|owner_?id|workspace", re.I)

CONF_RANK = {"high": 0, "medium": 1, "low": 2}

# Simple one-line rules: (id, kind, owasp, confidence, regex, note, options)
# options: skip_tests, skip_tools, only (file-name regex), unless (regex that cancels the hit)
RULES = [
    # ---- performance ----
    ("perf-select-star", "perf", None, "medium", r"\bSELECT\s+\*\s+FROM\b",
     "SELECT * reads every column. Name the columns that the caller uses.", {"skip_tests": True}),
    ("perf-unbounded-query", "perf", None, "low",
     r"\bSELECT\b[^;]*\bFROM\b\s+\w+\s*(['\"`;)]|$)",
     "A query with no WHERE and no LIMIT reads the whole table. Check the table can only stay small, or add LIMIT and paging.",
     {"skip_tests": True, "unless": r"\bLIMIT\b|\bWHERE\b|COUNT\(|\bJOIN\b|\bGROUP BY\b|\bORDER BY\b|sqlite_master|information_schema"}),
    ("perf-like-prefix", "perf", None, "medium", r"\bLIKE\s+(['\"]%|\?\s*\|\|\s*['\"]%)",
     "A LIKE with a leading wildcard cannot use an index. Use a full-text index, or search by a prefix and read the plan: SQLite needs COLLATE NOCASE or GLOB for a prefix search to use an index.", {"skip_tests": True}),
    ("perf-json-clone", "perf", None, "medium", r"JSON\.parse\(\s*JSON\.stringify\(",
     "A deep copy through JSON loses types (dates, undefined, Map). Do not copy, or copy only the part that changes. structuredClone keeps types but is not always faster: measure.", {"skip_tests": True}),
    ("perf-sync-io", "perf", None, "low",
     r"\b(readFileSync|writeFileSync|appendFileSync|readdirSync|statSync|execSync|spawnSync|existsSync)\(",
     "A sync call blocks the event loop. Fine at start-up. In a request or a job, use the async form.",
     {"skip_tests": True, "skip_tools": True, "only": r"\.(ts|tsx|js|jsx|mjs|cjs)$"}),
    ("perf-sync-crypto", "perf", None, "medium",
     r"\b(pbkdf2Sync|scryptSync|(bcrypt|argon2)\.(hash|compare|verify)Sync|gzipSync|gunzipSync|deflateSync|inflateSync|brotliCompressSync)\(",
     "A sync hash or compress call blocks the event loop for tens of milliseconds or more. Use the async form.",
     {"skip_tests": True, "skip_tools": True}),
    ("perf-regexp-from-input", "perf", "A05", "medium",
     r"new RegExp\(\s*(req\b|request\b|params|query|body|input|user\w*|args?\b|ctx\.)",
     "A pattern that a caller controls can run for ever (ReDoS). Escape it, or cap its length and use a safe matcher.", {"skip_tests": True}),
    # ---- caching ----
    ("cache-public-header", "cache", "A02", "medium", r"Cache-Control['\"]?\s*[:,)]\s*['\"][^'\"]*\b(public|s-maxage)\b",
     "A public or s-maxage cache header lets shared caches keep the response. Check the response holds no per-user data, and that the cache key includes Vary headers where needed.", {"skip_tests": True}),
    # ---- A01 broken access control (SSRF and path traversal rolled in) ----
    ("sec-ssrf", "security", "A01", "medium",
     r"\b(fetch|axios(\.\w+)?|got(\.\w+)?|request|requests\.\w+|urlopen|http\.get|https\.get)\(\s*(req\.|request\.|params|query|body|input|userUrl|url\b)",
     "A call to a URL that a caller supplies can reach internal hosts (SSRF). Allow-list hosts, block private ranges, and set a timeout.",
     {"skip_tests": True}),
    ("sec-path-traversal", "security", "A01", "medium",
     r"\b(readFile\w*|createReadStream|sendFile|path\.(join|resolve)|open|send_file)\(.*\b(req\.(params|query|body)|params\.|request\.(args|form|files)|userPath)",
     "A file path built from caller input can escape its folder with `..`. Resolve symlinks (realpath), then check the path equals the root or starts with the root plus a path separator.",
     {"skip_tests": True}),
    ("sec-mass-assign", "security", "A08", "medium",
     r"(Object\.assign\(\s*\w+\s*,\s*req\.body|\.\.\.\s*req\.body|\*\*request\.(json|form|data))",
     "Copying a whole request body into a record lets a caller set fields it must not (role, owner). Pick the fields by name.",
     {"skip_tests": True}),
    # ---- A02 security misconfiguration ----
    ("sec-cors-any", "security", "A02", "medium",
     r"(Access-Control-Allow-Origin['\"]?\s*[:,)]\s*['\"]\*|(?<![\w-])origin:\s*(['\"]\*['\"]|true)\b|\bcors\(\s*\))",
     "Any origin may call this API from a browser. Name the allowed origins.", {"skip_tests": True}),
    ("sec-tls-off", "security", "A02", "high",
     r"(rejectUnauthorized:\s*false|NODE_TLS_REJECT_UNAUTHORIZED['\"]?\s*[=:]\s*['\"]?0|verify\s*=\s*False|InsecureSkipVerify:\s*true)",
     "Certificate checks are off. A network attacker can read and change the traffic.", {"skip_tests": True}),
    ("sec-debug-on", "security", "A02", "medium", r"\b(DEBUG\s*=\s*True|debug:\s*true|app\.run\([^)]*debug\s*=\s*True)",
     "Debug mode can show stack traces and open consoles. Make sure production turns it off.", {"skip_tests": True}),
    ("sec-cookie-flags", "security", "A02", "medium", r"\b(httpOnly|secure)\s*:\s*false\b|sameSite\s*:\s*['\"]none['\"]",
     "A session cookie without HttpOnly, Secure or SameSite is easier to steal or forge.", {"skip_tests": True}),
    ("sec-bind-all", "security", "A02", "low", r"['\"]0\.0\.0\.0['\"]|\blisten\(\s*\d+\s*\)",
     "The server listens on every network interface. Bind to 127.0.0.1 unless a proxy or container needs the wider bind.",
     {"skip_tests": True}),
    # ---- A03 supply chain (workflow and package files) ----
    ("sec-pipe-to-shell", "security", "A03", "high", r"\b(curl|wget)\b[^|\n]*\|\s*(sudo\s+)?(ba|z)?sh\b",
     "A script that is piped into a shell runs unchecked code. Download, verify a checksum, then run.", {}),
    ("sec-action-branch-ref", "security", "A03", "medium", r"\buses:\s*[\w./-]+@(main|master|latest|develop|HEAD)\b",
     "A workflow step that follows a branch changes without review. Pin it to a full commit SHA.", {"only": r"\.github/workflows/.*\.ya?ml$"}),
    ("sec-pr-target", "security", "A03", "medium", r"\bpull_request_target\b",
     "This trigger runs with secrets on code from a pull request. Never check out and run the pull request head in it.",
     {"only": r"\.github/workflows/.*\.ya?ml$"}),
    ("sec-workflow-injection", "security", "A05", "high",
     r"\$\{\{\s*github\.(event\.(issue|pull_request|comment|review|head_commit|discussion)\.[\w.]*(title|body|name|message|ref|label)|head_ref)",
     "Text from an issue or pull request goes into a shell line. Pass it through an env variable instead.",
     {"only": r"\.github/workflows/.*\.ya?ml$", "unless": r"^\s*(?!run\b|-\s*run\b)[\w-]+:\s*['\"]?\$\{\{"}),
    ("sec-pkg-install-script", "security", "A03", "low", r"\"(preinstall|postinstall|install)\"\s*:",
     "An install script runs on every machine that installs this package. Check what it does.", {"only": r"(^|/)package\.json$"}),
    ("sec-pkg-loose-version", "security", "A03", "medium",
     r"\"[@\w./-]+\"\s*:\s*\"(\*|latest|git\+|https?:|github:)",
     "A dependency with no fixed version, or from a URL, can change without review. Pin a version and keep the lock file.",
     {"only": r"(^|/)package\.json$"}),
    # ---- A04 cryptographic failures ----
    ("sec-weak-hash", "security", "A04", "medium",
     r"(createHash\(\s*['\"](md5|sha1)['\"]|hashlib\.(md5|sha1)\(|\bMD5\.|\bSHA1\.|MessageDigest\.getInstance\(\s*\"(MD5|SHA-?1)\")",
     "MD5 and SHA-1 are broken for security use. Use SHA-256 or better. For passwords, use argon2id, scrypt or bcrypt.",
     {"skip_tests": True}),
    ("sec-weak-random", "security", "A04", "medium",
     r"(Math\.random\(\)|\brandom\.(random|randint|choice|randrange)\()",
     "This random source is not safe for tokens, keys, ids or nonces. Use crypto.randomUUID, crypto.randomBytes or secrets.",
     {"skip_tests": True, "need": r"token|secret|key|nonce|password|session|salt|otp|csrf|id\b|code|reset"}),
    ("sec-ecb-cipher", "security", "A04", "high", r"(createCipher\(|aes-\d+-ecb|AES\.MODE_ECB|\"AES/ECB)",
     "This cipher mode or call is unsafe. Use an authenticated mode such as AES-GCM.", {"skip_tests": True}),
    ("sec-plain-http", "security", "A04", "low",
     r"['\"]http://(?!localhost|127\.|0\.0\.0\.0|\[::1\]|example\.|[\w.-]*\.(test|invalid|local)\b|\$\{|schemas\.|www\.w3\.org)[\w.-]+",
     "A plain http URL sends data without encryption. Use https.", {"skip_tests": True, "skip_tools": True}),
    ("sec-timing-compare", "security", "A07", "medium",
     r"(?i)(\b\w*(token|secret|signature|hmac|apikey|api_key)\w*\s*[!=]==?\s*[\w.\[\]()]+|[\w.\[\]()]+\s*[!=]==?\s*\w*(token|secret|signature|hmac|apikey|api_key)\w*)",
     "A normal string compare leaks timing. Compare secrets with crypto.timingSafeEqual or hmac.compare_digest.",
     {"skip_tests": True, "unless": r"(?i)(type|count|length|kind|size|expires?|name|status)\w*\s*[!=]==?|[!=]==?\s*(undefined|null|['\"`]|\d|true|false)|typeof|\.length"}),
    ("sec-hardcoded-secret", "security", "A07", "high",
     r"(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?key|private[_-]?key|auth[_-]?token)\w*\s*[:=]\s*['\"][^'\"\s]{12,}['\"]",
     "A value that looks like a secret sits in source. Move it to the environment and rotate it. The scanner does not print it.",
     {"skip_tests": True, "unless": r"(?i)process\.env|os\.environ|getenv|\bexample\b|placeholder|changeme|your[_-]|<[A-Za-z_]|\bx{3,}\b|\bdummy\b|\bfake\b|\btest\b"}),
    ("sec-secret-token-shape", "security", "A07", "high",
     r"(ghp_[A-Za-z0-9]{20,}|github_pat_\w{20,}|\bAKIA[0-9A-Z]{16}\b|\bsk-[A-Za-z0-9_-]{20,}|xox[bpas]-[\w-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)",
     "A value with the shape of a real token or key sits in source. Rotate it. The scanner does not print it.",
     {"skip_tests": True, "unless": r"(?i)\bexample\b|placeholder|<[A-Za-z_]|\bx{4,}\b"}),
    ("sec-client-secret-env", "security", "A02", "medium",
     r"\b(NEXT_PUBLIC|VITE|REACT_APP|PUBLIC|EXPO_PUBLIC|NUXT_PUBLIC)_\w*(SECRET|PRIVATE|PASSWORD|TOKEN|API_?KEY)\w*",
     "A variable that the build ships to the browser has a secret-like name. Anything in the browser bundle is public. Keep real secrets on the server.",
     {"skip_tests": True}),
    # ---- A05 injection ----
    ("sec-shell-exec", "security", "A05", "high",
     r"((?<![.\w])(exec|execSync)\(\s*(`[^`]*\$\{|[^'\"`\s)]|['\"][^'\"]*['\"]\s*\+)|\b(child_process|childProcess|cp)\.(exec|execSync)\(\s*(`[^`]*\$\{|[^'\"`\s)]|['\"][^'\"]*['\"]\s*\+)|\bshell\s*:\s*true|\bos\.system\(|subprocess\.[\w]+\([^)]*shell\s*=\s*True|\bpopen\()",
     "A shell line built from variables can run caller commands. Use execFile or spawn with an argument array and no shell.",
     {"skip_tests": True}),
    ("sec-eval", "security", "A05", "high", r"((?<![.$\w])eval\(|new Function\(|\bvm\.(runIn\w*|Script)\(|\bexec\(\s*(code|src|source|user))",
     "Code that is built at run time can run caller input. Remove it, or parse a fixed data format instead.", {"skip_tests": True}),
    ("sec-xss-sink", "security", "A05", "high",
     r"(\.innerHTML\s*=|\.outerHTML\s*=|dangerouslySetInnerHTML|document\.write\(|insertAdjacentHTML\(|\bv-html\b|\|\s*safe\b|Markup\()",
     "Raw HTML from data can run script in the page (XSS). Use textContent, or sanitise with a vetted library.", {"skip_tests": True, "skip_tools": True}),
    # ---- A07 authentication failures ----
    ("sec-jwt-decode", "security", "A07", "medium", r"\bjwt\.decode\(|alg['\"]?\s*:\s*['\"]none['\"]|algorithms\s*=\s*\[\s*['\"]none",
     "A token that is only decoded is not verified. Verify the signature and fix the allowed algorithm.",
     {"skip_tests": True, "only": r"\.(ts|tsx|js|jsx|mjs|cjs)$"}),
    ("sec-jwt-unverified", "security", "A07", "high", r"verify_signature['\"]?\s*[:=]\s*(False|false)|\bverify\s*=\s*False.*jwt|jwt.*\bverify\s*=\s*False|algorithms\s*=\s*\[\s*['\"]none",
     "Token signature checks are off. Turn them on and fix the allowed algorithm.", {"skip_tests": True, "only": r"\.py$"}),
    ("sec-jwt-no-alg", "security", "A07", "low", r"\bjwt\.verify\(",
     "Check that `algorithms` is set, and that audience, issuer and expiry are checked.", {"skip_tests": True, "unless": r"algorithms"}),
    # ---- more A01 and A08 signals ----
    ("sec-open-redirect", "security", "A01", "medium",
     r"\b(res\.redirect|redirect|HttpResponseRedirect|window\.location(\.href)?\s*=|location\.href\s*=)\(?\s*(req\.(query|params|body)|request\.(args|GET|POST|form)|params\.|query\.|returnTo|next\b|redirectTo)",
     "A redirect to a caller-supplied address helps phishing. Allow only relative paths, or a list of hosts.", {"skip_tests": True}),
    ("sec-archive-extract", "security", "A01", "medium", r"\.extractall\(|tarfile\.open\(.*\)\.extract\(|\bunzip\b.*\$|extract-zip|tar\.x\(",
     "Unpacking an archive can write outside the target folder (zip slip). Check each member path, or use a library that does.", {"skip_tests": True}),
    # ---- A08 software or data integrity failures ----
    ("sec-unsafe-deserialise", "security", "A08", "high",
     r"(pickle\.loads?\(|marshal\.loads?\(|yaml\.load\((?![^)]*Safe)|node-serialize|\bunserialize\(|ObjectInputStream)",
     "Loading data in a code-carrying format can run code. Use JSON, or a safe loader.", {"skip_tests": True}),
    ("sec-script-no-sri", "security", "A08", "low", r"<script[^>]+src=['\"]https?://",
     "A script from another host needs an integrity attribute, or should be served from this origin.",
     {"skip_tests": True, "only": r"\.(html?|tsx|jsx)$", "unless": r"integrity="}),
    # ---- A09 logging and alerting failures ----
    ("sec-log-secret", "security", "A09", "medium",
     r"(?i)(console\.(log|info|debug|warn)|logger?\.\w+|logging\.\w+|print)\(.*\b(password|passwd|secret|token|authorization|cookie|api[_-]?key|req\.headers|req\.body)\b",
     "This log line may write a secret or a whole request. Log ids and outcomes, not credentials or bodies.", {"skip_tests": True}),
    # ---- A10 mishandling of exceptional conditions ----
    ("sec-empty-catch", "security", "A10", "medium",
     r"(catch\s*(\([^)]*\))?\s*\{\s*\}|\.catch\(\s*\(\s*\w*\s*\)\s*=>\s*(\{\s*\}|null|undefined)\s*\)|except\s*(\w+(\s+as\s+\w+)?)?\s*:\s*pass\b)",
     "An error is thrown away. Handle it, log it, or say why it is safe to ignore.", {"skip_tests": True}),
    ("sec-fail-open", "security", "A10", "high",
     r"(catch\s*(\([^)]*\))?\s*\{\s*return\s+(true|next\(\))|except[^:\n]*:\s*return\s+True\b)",
     "A check that returns allow on error fails open. Deny when the check cannot finish.", {"skip_tests": True}),
]

COMPILED = []
for rid, kind, owasp, conf, rx, note, opts in RULES:
    COMPILED.append({
        "id": rid, "kind": kind, "owasp": owasp, "confidence": conf, "note": note,
        "rx": re.compile(rx), "opts": opts,
        "unless": re.compile(opts["unless"]) if "unless" in opts else None,
        "only": re.compile(opts["only"]) if "only" in opts else None,
        "need": re.compile(opts["need"], re.I) if "need" in opts else None,
    })

LOOP_JS = re.compile(
    r"\b(for|while)\s*(await\s*)?\(|\.(forEach|map|flatMap|filter|reduce|some|every)\(\s*(async\s*)?(\([^)]*\)|\w+)?\s*=>|\.(forEach|map|flatMap)\(\s*(async\s*)?function"
)
LOOP_PY = re.compile(r"^(\s*)(async\s+)?(for\s.+|while\s.+):\s*(#.*)?$")
COMPREHENSION = re.compile(r"\bfor\b.+\bin\b")
DB_CALL = re.compile(
    r"(\.(prepare|query|queryRow|execute|executemany|findOne|findMany|findFirst|findUnique|findAll)\(|\bobjects\.\w+\(|"
    r"\b(db|database|conn|connection|client|pool|prisma|knex|sql|store|repo|stmt|statement|session|tx|cursor|axios|http|https|requests)\b[\w.]*\.(get|all|run|one|many|first|find|select|insert|update|delete|post|put|fetch|send|query)\w*\(|"
    r"(?<![\w.])fetch\()"
)
LOOKUP_CALL = re.compile(r"\.(find|findIndex|includes|indexOf|filter|some)\(")
CACHE_DECL = re.compile(r"^\s*(?:export\s+)?(?P<member>(?:(?:private|protected|public|readonly|static)\s+)+|this\.)?(?:(?:const|let|var)\s+)?(?P<name>\w*(?:[cC]ache|[mM]emo|[lL]ookup|[sS]een)\w*)\s*(?::[^=]+)?=\s*(?:new\s+(?:Map|Set|WeakMap)\b|\{\s*\}|\[\s*\])")
PY_CACHE_DECL = re.compile(r"^\s*(?:self\.)?(\w*(?:cache|memo|lookup|seen)\w*)\s*(?::[^=]+)?=\s*(?:\{\s*\}|dict\(\)|set\(\)|\[\s*\])", re.I)
CACHE_USE = re.compile(r"\b(\w*[cC]ache\w*|\w*memo\w*)\.(get|set|has)\(\s*([^,)]+)")
FETCH_LINE = re.compile(r"(?<![\w.])fetch\(|\baxios(\.\w+)?\(|\bgot(\.\w+)?\(|\brequests\.(get|post|put|delete|request)\(|\burlopen\(")
TIMEOUT_WORD = re.compile(r"signal|timeout|AbortSignal|abort", re.I)
FETCH_DEF = re.compile(r"^\s*(export\s+)?(async\s+)?(function\s+)?(fetch|get|post|request)\s*\([^)]*\)\s*(:[^{=]+)?\{")
REDUCE_SPREAD = re.compile(r"\.\.\.\s*(acc|accumulator|memo|result|prev|all|out|list|arr)\b")


def looks_like_secret(line):
    """Skip names and ids. A secret value mixes letters, digits and symbols, or is long and mixed case."""
    m = re.search(r"[:=]\s*['\"]([^'\"\s]{12,})['\"]", line)
    if not m:
        return False
    v = m.group(1)
    if re.fullmatch(r"[A-Z][A-Z0-9_]+", v) or re.fullmatch(r"[a-z][a-z_]*(\.[a-z_]+)+", v) or re.fullmatch(r"[a-z]+(-[a-z]+)+", v):
        return False
    if re.match(r"(https?://|/|\./|\.\./)", v):
        return False
    classes = (bool(re.search(r"[a-z]", v)), bool(re.search(r"[A-Z]", v)), bool(re.search(r"\d", v)), bool(re.search(r"[^A-Za-z0-9]", v)))
    return sum(classes) >= 2


def is_test(path):
    return bool(TEST_NAME.search(path) or TEST_DIR.search(path))


def is_tool(path):
    return bool(TOOL_DIR.search(path))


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


def wanted(rel):
    ext = os.path.splitext(rel)[1]
    base = os.path.basename(rel)
    if rel.endswith(SKIP_SUFFIX):
        return False
    if ext in CODE_EXT or base in EXTRA_NAMES or base.endswith(".Dockerfile") or ext in {".html", ".htm"}:
        return True
    return bool(re.search(r"(^|/)\.github/workflows/[^/]+\.ya?ml$", rel))


def list_files(root, paths):
    """Return (files, paths left out because a symlink leads there). Git keeps ignored files out."""
    paths, _ = clean_paths(root, paths)
    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, check=True, env=git_env(),
        ).stdout.decode("utf-8", "replace")
        found = [p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        found = []
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in SKIP_DIRS or d == ".github"]
            for f in fn + [d for d in dn if os.path.islink(os.path.join(dp, d))]:
                found.append(os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/"))
    keep, not_scanned = [], []
    for rel in sorted(set(found)):
        full = os.path.join(root, rel)
        linked_folder = os.path.islink(full) and os.path.isdir(full)
        parts = rel.split("/")
        if not (linked_folder or wanted(rel)) or any(p in SKIP_DIRS for p in (parts if linked_folder else parts[:-1])):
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


def lang_of(rel):
    ext = os.path.splitext(rel)[1]
    if ext in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte", ".astro"}:
        return "js"
    return "py" if ext == ".py" else None


def loop_lines_js(lines):
    """Return {line number: column} for lines that sit inside a loop body.
    A line that holds its own loop opener gets the column where the opener ends."""
    result = {}
    depth = 0
    stack = []  # brace depth before each open loop body
    braceless = False
    for no, line in enumerate(lines, 1):
        if COMMENT.match(line):
            continue
        if braceless and line.strip():
            result[no] = 0  # the one-line body of `for (...)` with no braces
            braceless = False
        m = LOOP_JS.search(line)
        if stack:
            result[no] = 0
        elif m and no not in result:
            result[no] = m.end()
        if m and re.match(r"\s*(for|while)\b", line) and line.rstrip().endswith(")") and "{" not in line:
            braceless = True
        before = depth
        depth += line.count("{") - line.count("}")
        if m and (depth > before or line.rstrip().endswith(("(", ",", "=>"))):
            stack.append(before)
        while stack and depth <= stack[-1]:
            stack.pop()
    return result


def loop_lines_py(lines):
    result = {}
    stack = []
    for no, line in enumerate(lines, 1):
        if not line.strip() or COMMENT.match(line):
            continue
        indent = len(line) - len(line.lstrip())
        while stack and indent <= stack[-1]:
            stack.pop()
        if stack:
            result[no] = 0
        m = LOOP_PY.match(line)
        if m:
            stack.append(len(m.group(1)))
        elif "[" in line or "(" in line:
            cm = COMPREHENSION.search(line)
            if cm and cm.start() > 0:
                result.setdefault(no, 0)
                result[no] = max(result[no], 0)
    return result


def add(rows, rel, no, rule_id, kind, owasp, conf, note):
    rows.append({"file": rel, "line": no, "rule": rule_id, "kind": kind, "owasp": owasp, "confidence": conf, "note": note})


def stmt_window(lines, no, limit=4):
    """The text of a statement that starts on line `no`: it stops after a `;` or a closing back-tick."""
    out = []
    for k in range(no - 1, min(len(lines), no - 1 + limit)):
        out.append(lines[k])
        if k > no - 1 and ("`" in lines[k] or lines[k].rstrip().endswith(";")):
            break
        if k == no - 1 and lines[k].rstrip().endswith(";"):
            break
    return " ".join(out)


MULTILINE = [
    ("sec-empty-catch", "A10", "medium",
     r"catch\s*(\([^)]*\))?\s*\{\s*\}|except[^:\n]*:[ \t]*\n[ \t]+pass\b",
     "An error is thrown away. Handle it, log it, or say why it is safe to ignore."),
    ("sec-fail-open", "A10", "high",
     r"catch\s*(\([^)]*\))?\s*\{\s*return\s+(true|next\(\))|except[^:\n]*:[ \t]*\n[ \t]+return\s+True\b",
     "A check that returns allow on error fails open. Deny when the check cannot finish."),
]


def py_async_blocking(lines):
    """Lines inside an `async def` that call a blocking function."""
    hits = []
    stack = []
    for no, line in enumerate(lines, 1):
        if not line.strip() or COMMENT.match(line):
            continue
        indent = len(line) - len(line.lstrip())
        while stack and indent <= stack[-1]:
            stack.pop()
        if re.match(r"\s*async\s+def\b", line):
            stack.append(indent)
        elif stack and re.search(r"\brequests\.(get|post|put|delete|request|head)\(|\btime\.sleep\(|\burllib\.request\.urlopen\(|\bsubprocess\.(run|call|check_output)\(", line):
            hits.append(no)
    return hits


def scan_file(root, rel, include_tests):
    lines = read_lines(root, rel)
    text = "\n".join(lines)
    rows = []
    test = is_test(rel)
    tool = is_tool(rel)
    if test and not include_tests:
        return rows
    test = False  # tests were asked for: apply every rule to them
    lang = lang_of(rel)
    for no, line in enumerate(lines, 1):
        if not line.strip() or COMMENT.match(line) or len(line) > 600:
            continue
        window = None
        for r in COMPILED:
            o = r["opts"]
            if (o.get("skip_tests") and test) or (o.get("skip_tools") and tool):
                continue
            if r["only"] and not r["only"].search(rel):
                continue
            if r["id"] == "perf-unbounded-query":
                if not SQL_WORD.search(line):
                    continue
                window = window or stmt_window(lines, no)
                if r["unless"].search(window):
                    continue
                if not r["rx"].search(line):
                    continue
                add(rows, rel, no, r["id"], r["kind"], r["owasp"], r["confidence"], r["note"])
                continue
            if not r["rx"].search(line):
                continue
            if r["unless"] and r["unless"].search(line):
                continue
            if r["need"] and not r["need"].search(line):
                continue
            if r["id"] == "sec-hardcoded-secret" and not looks_like_secret(line):
                continue
            add(rows, rel, no, r["id"], r["kind"], r["owasp"], r["confidence"], r["note"])
        # SQL built from text. The statement can span lines.
        if SQL_WORD.search(line) and not test:
            window = window or stmt_window(lines, no)
            built = (
                re.search(r"`[^`]*\$\{", window)
                or re.search(r"[\"']\s*\+\s*[\w(]|[\w)]\s*\+\s*[\"']", window)
                or re.search(r"\bf\"[^\"]*\{|\bf'[^']*\{", window)
                or re.search(r"\.format\(|[\"']\s*%\s*[\w(]", window)
            )
            if built and not re.search(r"\$\{\s*(placeholders?|marks|qs|questionMarks|\w*Placeholders?)\b|\$\{\s*\w+\.map\(\s*\(\)\s*=>\s*['\"]\?", window):
                add(rows, rel, no, "sec-sql-built-from-text", "security", "A05", "high",
                    "SQL is built from text. Use bound parameters. Never join a caller value into a query. Check any table or column name against an allow-list.")
    if not test:
        for rid, owasp, conf, rx, note in MULTILINE:
            for m in re.finditer(rx, text):
                add(rows, rel, text.count("\n", 0, m.start()) + 1, rid, "security", owasp, conf, note)
    if lang:
        loops = loop_lines_js(lines) if lang == "js" else loop_lines_py(lines)
        for no, col in loops.items():
            line = lines[no - 1]
            if COMMENT.match(line) or tool:
                continue
            tail = line[col:] if col else line
            if DB_CALL.search(tail) and not test:
                add(rows, rel, no, "perf-query-in-loop", "perf", None, "medium",
                    "A database or network call runs once per loop turn (N+1). Batch it: one query with IN, a join, or one transaction. For an ORM, load the relation up front (select_related, prefetch_related, include).")
            elif LOOKUP_CALL.search(tail) and not test:
                add(rows, rel, no, "perf-lookup-in-loop", "perf", None, "low",
                    "A linear search inside a loop is O(n x m). Build a Map or Set once, outside the loop.")
        for no, line in enumerate(lines, 1):
            if COMMENT.match(line):
                continue
            if REDUCE_SPREAD.search(line) and any("reduce(" in lines[k] for k in range(max(0, no - 4), no)):
                add(rows, rel, no, "perf-reduce-spread", "perf", None, "medium",
                    "Copying the accumulator on each turn makes reduce O(n squared). Push to one array, or mutate the accumulator.")
            if FETCH_LINE.search(line) and not test and not tool and not FETCH_DEF.match(line):
                win = " ".join(lines[no - 1:min(len(lines), no + 6)])
                if not TIMEOUT_WORD.search(win):
                    add(rows, rel, no, "sec-no-timeout", "security", "A10", "medium",
                        "A network call with no timeout can hang a request or a job for ever. Pass a signal or a timeout.")
    if lang == "py" and not tool and not test:
        for no in py_async_blocking(lines):
            add(rows, rel, no, "perf-blocking-in-async", "perf", None, "medium",
                "A blocking call inside `async def` stops the whole event loop. Use an async client, or run it in a thread (asyncio.to_thread).")
    if lang == "js" and not test:
        if re.search(r"\bsetInterval\(", text) and not re.search(r"clearInterval|\.unref\(\)", text):
            no = next(i for i, ln in enumerate(lines, 1) if "setInterval(" in ln)
            add(rows, rel, no, "perf-interval-no-clear", "perf", None, "low",
                "A timer that is never cleared keeps the process and its memory alive. Keep the handle, clear it on shutdown, or call unref().")
        for no, line in enumerate(lines, 1):
            m = CACHE_DECL.match(line)
            if not m or (line[:1].isspace() and not m.group("member")):
                continue  # a local variable in a function is not a long-lived cache
            name = re.escape(m.group("name"))
            rest = "\n".join(lines[no:])
            removes = re.search(r"\b%s\.(delete|clear)\(|delete\s+%s\b|\b%s\.size\b" % (name, name, name), rest)
            grows = re.search(r"\b%s\.set\(|\b%s\[[^\]]+\]\s*=|\b%s\.add\(" % (name, name, name), text)
            if grows and not removes:
                add(rows, rel, no, "cache-unbounded", "cache", None, "high",
                    "This cache grows and nothing removes entries. Add a size limit (LRU) and an expiry time.")
    if lang == "py" and not test:
        for no, line in enumerate(lines, 1):
            m = PY_CACHE_DECL.match(line)
            if m:
                name = re.escape(m.group(1))
                if re.search(r"\b%s\[[^\]]+\]\s*=|\b%s\.(setdefault|update|add)\(" % (name, name), text) \
                        and not re.search(r"\b%s\.(pop|clear|popitem)\(|\bdel\s+%s\b" % (name, name), text):
                    add(rows, rel, no, "cache-unbounded", "cache", None, "high",
                        "This cache grows and nothing removes entries. Add a size limit and an expiry time.")
            dm = re.match(r"\s*@(?:functools\.)?(lru_cache|cache)\b(\(([^)]*)\))?", line)
            if dm:
                args = dm.group(3) or ""
                nxt = next((ln for ln in lines[no:no + 4] if ln.strip().startswith(("def ", "async def "))), "")
                if re.search(r"\(\s*(self|cls)\b", nxt):
                    add(rows, rel, no, "cache-lru-method", "cache", None, "medium",
                        "A cache on a method keeps `self` alive. Cache a plain function, or use a per-instance cache.")
                if dm.group(1) == "cache" and not dm.group(2) or "maxsize=None" in args.replace(" ", "") or args.strip() == "None":
                    add(rows, rel, no, "cache-unbounded", "cache", None, "high",
                        "This cache has no size limit. Set maxsize, and add an expiry time if the data changes.")
    if lang and not test and SCOPE_CONTEXT.search(text):
        for no, line in enumerate(lines, 1):
            if COMMENT.match(line):
                continue
            m = CACHE_USE.search(line)
            if not m or re.search(r"\b(this|self)\.\w*cache\.get\(\s*['\"]config", line):
                continue
            key = m.group(3).strip()
            if SCOPE_WORDS.search(key):
                continue
            if re.fullmatch(r"\w+", key):  # a variable: look at what builds it
                built = re.findall(r"\b%s\s*=\s*([^\n;]+)" % re.escape(key), text)
                if any(SCOPE_WORDS.search(b) for b in built):
                    continue
            add(rows, rel, no, "cache-key-no-scope", "cache", "A01", "medium",
                "This file handles users or tenants, and the cache key has no user, tenant or permission part. A reader may get another user's data.")
    return rows


def repo_checks(root, not_scanned):
    """Checks that need the whole folder, not one line."""
    rows = []
    has = lambda *names: any(os.path.isfile(os.path.join(root, f)) for f in names)
    if has("package.json") and not has("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock", "npm-shrinkwrap.json"):
        add(rows, "package.json", 1, "sec-no-lockfile", "security", "A03", "medium",
            "There is no lock file. Installs can pick up a new, unreviewed dependency version.")
    if has("pyproject.toml", "requirements.txt") and not has("uv.lock", "poetry.lock", "Pipfile.lock", "pdm.lock"):
        hashed = False
        if has("requirements.txt"):
            try:
                hashed = "--hash=" in read_inside(root, "requirements.txt")
            except OSError:
                not_scanned.append("requirements.txt")
                hashed = True  # not known, so make no claim
        if not hashed:
            add(rows, "pyproject.toml" if has("pyproject.toml") else "requirements.txt", 1, "sec-no-lockfile", "security", "A03", "low",
                "There is no lock file or hashed requirements. Installs can pick up a new, unreviewed dependency version.")
    return rows


def scan(root, paths, include_tests=False, per_rule=20, only=None):
    files, not_scanned = list_files(root, paths)
    rows = []
    for rel in files:
        try:
            rows.extend(scan_file(root, rel, include_tests))
        except OSError:
            not_scanned.append(rel)
    if not paths:
        rows.extend(repo_checks(root, not_scanned))
    if only:
        rows = [r for r in rows if r["kind"] == only]
    seen = set()
    unique = []
    for r in rows:
        key = (r["file"], r["line"], r["rule"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
    unique.sort(key=lambda r: (CONF_RANK[r["confidence"]], r["rule"], r["file"], r["line"]))
    per = collections.Counter()
    shown, hidden = [], collections.Counter()
    for r in unique:
        per[r["rule"]] += 1
        if per[r["rule"]] <= per_rule:
            shown.append(r)
        else:
            hidden[r["rule"]] += 1
    by_kind = collections.Counter(r["kind"] for r in unique)
    by_owasp = collections.Counter(r["owasp"] for r in unique if r["owasp"])
    by_rule = collections.Counter(r["rule"] for r in unique)
    return {
        "files_scanned": len(files),
        "not_scanned": not_scanned,
        "total": len(unique),
        "by_kind": dict(by_kind),
        "by_owasp": dict(sorted(by_owasp.items())),
        "by_rule": dict(by_rule.most_common()),
        "findings": shown,
        "hidden": dict(hidden),
    }


def not_scanned_line(paths):
    more = " and %d more" % (len(paths) - 10) if len(paths) > 10 else ""
    return "Not scanned (a symlink leads there, or it could not be read): %s%s." % (", ".join("`%s`" % p for p in paths[:10]), more)


def render(res):
    out = ["# Optimiser scan", "", "Files scanned: %d. Signals: %d." % (res["files_scanned"], res["total"]), ""]
    if res["not_scanned"]:
        out += [not_scanned_line(res["not_scanned"]), ""]
    out.append("By group: " + (", ".join("%s %d" % (k, v) for k, v in sorted(res["by_kind"].items())) or "none") + ".")
    out.append("By OWASP Top 10:2025 id: " + (", ".join("%s %d" % (k, v) for k, v in res["by_owasp"].items()) or "none") + ".")
    out.append("")
    for kind, title in (("security", "Security"), ("perf", "Performance"), ("cache", "Caching")):
        rows = [r for r in res["findings"] if r["kind"] == kind]
        out += ["## %s" % title, ""]
        if not rows:
            out += ["- none", ""]
            continue
        current = None
        for r in rows:
            if r["rule"] != current:
                current = r["rule"]
                tag = " (%s)" % r["owasp"] if r["owasp"] else ""
                out += ["", "### `%s`%s, %s confidence" % (r["rule"], tag, r["confidence"]), "", r["note"], ""]
            out.append("- `%s:%d`" % (r["file"], r["line"]))
        out.append("")
    if res["hidden"]:
        out.append("Not shown (raise --per-rule to see them): " + ", ".join("%s +%d" % kv for kv in sorted(res["hidden"].items())) + ".")
        out.append("")
    out.append("These are places to look. They are not verdicts. The scanner matches text. It does not run the code or follow data. Read each place, then measure or write a test before you change it.")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="*", help="limit the scan to these folders or files")
    ap.add_argument("--root", default=".", help="repository root (default: current folder)")
    ap.add_argument("--only", choices=["perf", "cache", "security"], help="show one group only")
    ap.add_argument("--per-rule", type=int, default=20, help="rows shown for each rule (default 20)")
    ap.add_argument("--include-tests", action="store_true", help="scan test files too (default: leave them out)")
    ap.add_argument("--json", action="store_true", help="print JSON, not Markdown")
    args = ap.parse_args(argv)
    if not os.path.isdir(args.root):
        sys.stderr.write("opt_scan: root is not a folder: %s\n" % args.root)
        return 2
    _, missing = clean_paths(args.root, args.paths)
    if missing:
        sys.stderr.write("opt_scan: path not found under the root, or behind a symlink: %s\n" % ", ".join(missing))
        return 2
    res = scan(args.root, args.paths, args.include_tests, args.per_rule, args.only)
    if res["files_scanned"] == 0:
        sys.stderr.write("opt_scan: no source files matched. Check --root and the paths.\n")
        return 2
    if args.json:
        json.dump(res, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
