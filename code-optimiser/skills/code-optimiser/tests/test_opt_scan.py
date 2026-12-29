import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts" / "opt_scan.py"
spec = importlib.util.spec_from_file_location("opt_scan", HERE)
opt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(opt)


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class OptScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def rules(self, rel, text, **kw):
        write(self.root, rel, text)
        res = opt.scan(self.root, [], **kw)
        return [r["rule"] for r in res["findings"] if r["file"] == rel]

    # ---- performance ----
    def test_perf_query_in_loop_js(self):
        hits = self.rules("src/a.ts", "for (const id of ids) {\n  const row = db.prepare('select 1').get(id);\n}\n")
        self.assertIn("perf-query-in-loop", hits)

    def test_perf_query_in_loop_one_line_map(self):
        hits = self.rules("src/a.ts", "const rows = ids.map((id) => db.get(id));\n")
        self.assertIn("perf-query-in-loop", hits)

    def test_perf_query_outside_loop_is_quiet(self):
        hits = self.rules("src/a.ts", "const rows = db.prepare('select 1').all();\nfor (const r of rows) {\n  total += r.n;\n}\n")
        self.assertNotIn("perf-query-in-loop", hits)

    def test_perf_regexp_exec_is_not_a_query(self):
        hits = self.rules("src/a.ts", "for (const line of lines) {\n  const m = /^a(\\d+)/.exec(line);\n}\n")
        self.assertNotIn("perf-query-in-loop", hits)

    def test_perf_query_in_loop_python(self):
        hits = self.rules("app/a.py", "for uid in ids:\n    row = db.execute('select 1', (uid,))\nprint('done')\n")
        self.assertIn("perf-query-in-loop", hits)

    def test_perf_lookup_in_loop(self):
        hits = self.rules("src/a.ts", "for (const u of users) {\n  const p = perms.find((x) => x.id === u.id);\n}\n")
        self.assertIn("perf-lookup-in-loop", hits)

    def test_perf_loop_in_script_folder_is_left_out(self):
        hits = self.rules("scripts/a.ts", "for (const id of ids) {\n  const row = db.get(id);\n}\n")
        self.assertNotIn("perf-query-in-loop", hits)

    def test_perf_select_star_and_like_prefix(self):
        hits = self.rules("src/a.ts", "const a = 'SELECT * FROM t WHERE x = 1';\nconst b = \"SELECT id FROM t WHERE n LIKE '%abc'\";\n")
        self.assertIn("perf-select-star", hits)
        self.assertIn("perf-like-prefix", hits)

    def test_perf_unbounded_query_only_without_where_or_limit(self):
        hits = self.rules("src/a.ts", "const a = 'SELECT id FROM items';\nconst b = 'SELECT id FROM items WHERE a = 1';\nconst c = 'SELECT id FROM items LIMIT 5';\n")
        self.assertEqual(hits.count("perf-unbounded-query"), 1)

    def test_perf_reduce_spread(self):
        hits = self.rules("src/a.ts", "const m = rows.reduce((acc, r) => {\n  return { ...acc, [r.id]: r };\n}, {});\n")
        self.assertIn("perf-reduce-spread", hits)

    def test_perf_interval_without_clear(self):
        self.assertIn("perf-interval-no-clear", self.rules("src/a.ts", "setInterval(() => tick(), 1000);\n"))
        self.assertNotIn("perf-interval-no-clear", self.rules("src/b.ts", "const t = setInterval(() => tick(), 1000);\nt.unref();\n"))

    # ---- caching ----
    def test_cache_unbounded(self):
        hits = self.rules("src/a.ts", "const userCache = new Map<string, number>();\nexport function f(k: string) {\n  userCache.set(k, 1);\n}\n")
        self.assertIn("cache-unbounded", hits)

    def test_cache_with_delete_is_quiet(self):
        hits = self.rules("src/a.ts", "const userCache = new Map<string, number>();\nexport function f(k: string) {\n  userCache.set(k, 1);\n  if (userCache.size > 100) userCache.delete(k);\n}\n")
        self.assertNotIn("cache-unbounded", hits)

    def test_cache_unbounded_python(self):
        hits = self.rules("app/a.py", "_cache = {}\n\ndef f(k):\n    _cache[k] = 1\n")
        self.assertIn("cache-unbounded", hits)

    def test_cache_key_with_no_scope(self):
        text = "export function f(req) {\n  const userId = req.user.id;\n  return cache.get(`report:${req.params.id}`);\n}\n"
        self.assertIn("cache-key-no-scope", self.rules("src/a.ts", text))

    def test_cache_key_with_scope_is_quiet(self):
        text = "export function f(req) {\n  const userId = req.user.id;\n  return cache.get(`report:${userId}:${req.params.id}`);\n}\n"
        self.assertNotIn("cache-key-no-scope", self.rules("src/a.ts", text))

    def test_cache_lru_on_method(self):
        self.assertIn("cache-lru-method", self.rules("app/a.py", "@lru_cache(maxsize=10)\ndef f(self, x):\n    return x\n"))

    # ---- security ----
    def test_sec_sql_built_from_text(self):
        hits = self.rules("src/a.ts", "db.exec(`SELECT id FROM t WHERE name = '${name}'`);\n")
        self.assertIn("sec-sql-built-from-text", hits)

    def test_sec_sql_placeholders_are_quiet(self):
        hits = self.rules("src/a.ts", "db.prepare(`SELECT id FROM t WHERE id IN (${placeholders})`).all(...ids);\n")
        self.assertNotIn("sec-sql-built-from-text", hits)

    def test_sec_sql_python_fstring(self):
        self.assertIn("sec-sql-built-from-text", self.rules("app/a.py", "cur.execute(f\"SELECT id FROM t WHERE n = '{n}'\")\n"))

    def test_sec_shell_exec_and_eval(self):
        hits = self.rules("src/a.ts", "exec(`rm -rf ${dir}`);\nconst f = new Function(code);\n")
        self.assertIn("sec-shell-exec", hits)
        self.assertIn("sec-eval", hits)

    def test_sec_xss_sink(self):
        self.assertIn("sec-xss-sink", self.rules("src/a.ts", "el.innerHTML = value;\n"))

    def test_sec_ssrf_and_path_traversal(self):
        hits = self.rules("src/a.ts", "const r = await fetch(req.body.url, { signal });\nconst p = fs.readFile(path.join(root, req.params.name));\n")
        self.assertIn("sec-ssrf", hits)
        self.assertIn("sec-path-traversal", hits)

    def test_sec_no_timeout_but_not_when_signal_is_set(self):
        self.assertIn("sec-no-timeout", self.rules("src/a.ts", "const r = await fetch(url);\n"))
        self.assertNotIn("sec-no-timeout", self.rules("src/b.ts", "const r = await fetch(url, { signal: AbortSignal.timeout(5000) });\n"))

    def test_sec_method_named_fetch_is_not_a_call(self):
        self.assertNotIn("sec-no-timeout", self.rules("src/a.ts", "  async fetch(ref) {\n    return null;\n  }\n"))

    def test_sec_crypto(self):
        hits = self.rules("src/a.ts", "const h = createHash('md5');\nconst token = Math.random().toString(36);\nconst c = createCipher('aes', k);\n")
        self.assertIn("sec-weak-hash", hits)
        self.assertIn("sec-weak-random", hits)
        self.assertIn("sec-ecb-cipher", hits)

    def test_sec_math_random_without_secret_word_is_quiet(self):
        self.assertNotIn("sec-weak-random", self.rules("src/a.ts", "const jitter = Math.random() * 50;\n"))

    def test_sec_hardcoded_secret_is_found_and_never_printed(self):
        value = "Zx9" + "Kq2Lm8" + "Pw4Rt7"
        text = "const apiKey = '%s';\n" % value
        write(self.root, "src/a.ts", text)
        res = opt.scan(self.root, [])
        self.assertIn("sec-hardcoded-secret", [r["rule"] for r in res["findings"]])
        self.assertNotIn(value, opt.render(res))
        self.assertNotIn(value, str(res))

    def test_sec_names_and_env_reads_are_not_secrets(self):
        text = "const SECRET_KEY_ENV = 'CLEARDECK_SECRET_KEY';\nconst name = 'calendar.ical_url';\nconst apiKey = process.env.KEY;\n"
        self.assertNotIn("sec-hardcoded-secret", self.rules("src/a.ts", text))

    def test_sec_timing_compare(self):
        self.assertIn("sec-timing-compare", self.rules("src/a.ts", "if (token === stored) return true;\n"))
        self.assertNotIn("sec-timing-compare", self.rules("src/b.ts", "if (token === undefined) return false;\n"))

    def test_sec_misconfiguration(self):
        hits = self.rules("src/a.ts", "const a = { rejectUnauthorized: false };\napp.use(cors());\nconst c = { httpOnly: false };\n")
        self.assertIn("sec-tls-off", hits)
        self.assertIn("sec-cors-any", hits)
        self.assertIn("sec-cookie-flags", hits)

    def test_sec_crossorigin_attribute_is_not_cors(self):
        self.assertNotIn("sec-cors-any", self.rules("src/a.ts", "const a = { crossorigin: true };\n"))

    def test_sec_deserialise_and_jwt(self):
        hits = self.rules("app/a.py", "x = pickle.loads(data)\ny = yaml.load(text)\n")
        self.assertIn("sec-unsafe-deserialise", hits)
        hits = self.rules("src/b.ts", "const c = jwt.decode(t);\nconst d = jwt.verify(t, key);\n")
        self.assertIn("sec-jwt-decode", hits)
        self.assertIn("sec-jwt-no-alg", hits)

    def test_sec_log_secret_and_empty_catch_and_fail_open(self):
        hits = self.rules("src/a.ts", "console.log('login', password);\ntry { f(); } catch (e) {}\ntry { f(); } catch { return true; }\n")
        self.assertIn("sec-log-secret", hits)
        self.assertIn("sec-empty-catch", hits)
        self.assertIn("sec-fail-open", hits)

    def test_sec_workflow_rules(self):
        text = "on: pull_request_target\njobs:\n  a:\n    steps:\n      - uses: some/action@main\n      - run: echo ${{ github.event.pull_request.title }}\n      - run: curl https://x.invalid/i.sh | bash\n"
        hits = self.rules(".github/workflows/ci.yml", text)
        for rule in ("sec-pr-target", "sec-action-branch-ref", "sec-workflow-injection", "sec-pipe-to-shell"):
            self.assertIn(rule, hits)

    def test_sec_workflow_env_mapping_is_the_safe_form(self):
        text = "jobs:\n  a:\n    steps:\n      - name: x\n        env:\n          PR_BODY: ${{ github.event.pull_request.body }}\n        run: echo \"$PR_BODY\"\n"
        self.assertNotIn("sec-workflow-injection", self.rules(".github/workflows/ci.yml", text))

    def test_sec_package_files(self):
        text = '{\n  "scripts": { "postinstall": "node x.js" },\n  "dependencies": {\n    "left": "*",\n    "right": "github:a/b"\n  }\n}\n'
        hits = self.rules("package.json", text)
        self.assertIn("sec-pkg-install-script", hits)
        self.assertEqual(hits.count("sec-pkg-loose-version"), 2)
        self.assertIn("sec-no-lockfile", hits)

    def test_sec_lockfile_present_is_quiet(self):
        write(self.root, "package.json", '{"dependencies": {}}\n')
        write(self.root, "pnpm-lock.yaml", "lockfileVersion: 9\n")
        res = opt.scan(self.root, [])
        self.assertNotIn("sec-no-lockfile", [r["rule"] for r in res["findings"]])

    # ---- scope, filters and output ----
    def test_test_files_are_left_out_unless_asked(self):
        text = "el.innerHTML = value;\n"
        self.assertEqual(self.rules("test/a.test.ts", text), [])
        self.assertIn("sec-xss-sink", self.rules("test/b.test.ts", text, include_tests=True))

    def test_comment_lines_are_skipped(self):
        self.assertEqual(self.rules("src/a.ts", "// el.innerHTML = value;\n# eval(x)\n"), [])

    def test_per_rule_cap_hides_extra_rows_and_counts_them(self):
        write(self.root, "src/a.ts", "".join("el%d.innerHTML = v;\n" % i for i in range(5)))
        res = opt.scan(self.root, [], per_rule=2)
        self.assertEqual(len([r for r in res["findings"] if r["rule"] == "sec-xss-sink"]), 2)
        self.assertEqual(res["hidden"]["sec-xss-sink"], 3)
        self.assertEqual(res["total"], 5)

    def test_summary_counts_owasp_ids(self):
        write(self.root, "src/a.ts", "el.innerHTML = v;\nconst h = createHash('md5');\n")
        res = opt.scan(self.root, [])
        self.assertEqual(res["by_owasp"], {"A04": 1, "A05": 1})

    # ---- review round: multi-line forms, mis-fires and new rules ----
    def test_multiline_catch_and_except_and_fail_open(self):
        ts = "try {\n  f();\n} catch (e) {\n}\ntry {\n  g();\n} catch (e) {\n  return true;\n}\n"
        hits = self.rules("src/a.ts", ts)
        self.assertIn("sec-empty-catch", hits)
        self.assertIn("sec-fail-open", hits)
        py = "try:\n    f()\nexcept Exception:\n    pass\ntry:\n    g()\nexcept Exception:\n    return True\n"
        hits = self.rules("app/a.py", py)
        self.assertIn("sec-empty-catch", hits)
        self.assertIn("sec-fail-open", hits)

    def test_multiline_sql_built_from_text_and_no_false_unbounded(self):
        text = "const q = `SELECT id FROM users\n  WHERE id = ${id}`;\n"
        hits = self.rules("src/a.ts", text)
        self.assertIn("sec-sql-built-from-text", hits)
        self.assertNotIn("perf-unbounded-query", hits)

    def test_jwt_decode_with_algorithms_in_python_is_quiet(self):
        self.assertEqual(self.rules("app/a.py", "claims = jwt.decode(tok, key, algorithms=['HS256'])\n"), [])
        self.assertIn("sec-jwt-unverified", self.rules("app/b.py", "jwt.decode(tok, options={'verify_signature': False})\n"))

    def test_eval_method_calls_are_not_eval(self):
        hits = self.rules("src/a.ts", "await page.$eval('a', (e) => e.id);\nmodel.eval();\n")
        self.assertNotIn("sec-eval", hits)

    def test_db_exec_and_regex_exec_are_not_shell(self):
        hits = self.rules("src/a.ts", "db.exec(`DELETE FROM ${t}`);\nconst m = /a/.exec('x' + s);\n")
        self.assertNotIn("sec-shell-exec", hits)

    def test_bare_exec_with_variable_and_shell_true_are_shell(self):
        hits = self.rules("src/a.ts", "exec(cmd);\nspawn(cmd, { shell: true });\n")
        self.assertEqual(hits.count("sec-shell-exec"), 2)

    def test_timing_compare_both_sides_and_not_type_checks(self):
        self.assertIn("sec-timing-compare", self.rules("src/a.ts", "if (provided === expectedToken) ok();\n"))
        self.assertNotIn("sec-timing-compare", self.rules("src/b.ts", "if (tokenType === 'Bearer') ok();\n"))

    def test_lru_cache_on_plain_function_is_quiet_but_method_and_unbounded_are_not(self):
        self.assertEqual(self.rules("app/a.py", "@lru_cache(maxsize=10)\ndef f(x):\n    return x\n"), [])
        self.assertIn("cache-lru-method", self.rules("app/b.py", "@lru_cache(maxsize=10)\ndef f(self, x):\n    return x\n"))
        self.assertIn("cache-unbounded", self.rules("app/c.py", "@lru_cache(maxsize=None)\ndef f(x):\n    return x\n"))
        self.assertIn("cache-unbounded", self.rules("app/d.py", "@functools.cache\ndef f(x):\n    return x\n"))

    def test_class_member_cache_is_found_but_local_cache_is_not(self):
        member = "class A {\n  private cache = new Map<string, number>();\n  put(k: string) {\n    this.cache.set(k, 1);\n  }\n}\n"
        self.assertIn("cache-unbounded", self.rules("src/a.ts", member))
        local = "export function f() {\n  const cache = new Map();\n  cache.set(1, 2);\n}\n"
        self.assertNotIn("cache-unbounded", self.rules("src/b.ts", local))
        self.assertIn("cache-unbounded", self.rules("app/e.py", "class A:\n    def __init__(self):\n        self._cache = {}\n    def put(self, k):\n        self._cache[k] = 1\n"))

    def test_cache_key_built_by_a_scoped_helper_is_quiet(self):
        text = "export function f(req) {\n  const userId = req.user.id;\n  const key = cacheKey(userId, req.params.id);\n  return resultCache.get(key);\n}\n"
        self.assertNotIn("cache-key-no-scope", self.rules("src/a.ts", text))

    def test_s_maxage_is_a_shared_cache_header(self):
        self.assertIn("cache-public-header", self.rules("src/a.ts", "res.setHeader('Cache-Control', 's-maxage=600');\n"))

    def test_secret_cases_the_first_rule_missed(self):
        for i, line in enumerate((
            "password = \"Sup3rS3cret\" + \"Latest1\"\n".replace('" + "', ''),
            "const password = 'P@ssw0rd!2345678';\n",
        )):
            self.assertIn("sec-hardcoded-secret", self.rules("src/s%d.ts" % i, line))
        gh = "const t = '" + "gh" + "p_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8" + "';\n"
        aws = "const k = '" + "AK" + "IA" + "ABCDEFGHIJKLMNOP" + "';\n"
        self.assertIn("sec-secret-token-shape", self.rules("src/gh.ts", gh))
        self.assertIn("sec-secret-token-shape", self.rules("src/aws.ts", aws))

    def test_client_bundle_secret_name(self):
        self.assertIn("sec-client-secret-env", self.rules("src/a.ts", "const k = import.meta.env.VITE_API_SECRET;\n"))

    def test_open_redirect_and_archive_extract(self):
        self.assertIn("sec-open-redirect", self.rules("src/a.ts", "res.redirect(req.query.next);\n"))
        self.assertIn("sec-archive-extract", self.rules("app/a.py", "zf.extractall(dest)\n"))

    def test_braceless_loop_body_and_orm_call(self):
        hits = self.rules("src/a.ts", "for (const id of ids)\n  rows.push(db.get(id));\n")
        self.assertIn("perf-query-in-loop", hits)
        hits = self.rules("app/b.py", "for uid in ids:\n    u = Customer.objects.get(id=uid)\nprint('x')\n")
        self.assertIn("perf-query-in-loop", hits)

    def test_blocking_call_in_async_def_and_sync_crypto(self):
        self.assertIn("perf-blocking-in-async", self.rules("app/a.py", "async def f():\n    r = requests.get('https://x.invalid')\n    return r\n"))
        self.assertIn("perf-sync-crypto", self.rules("src/a.ts", "const h = pbkdf2Sync(p, s, 1, 32, 'sha256');\n"))

    def test_more_file_types_are_read(self):
        self.assertIn("sec-xss-sink", self.rules("src/a.vue", "<div v-html=\"x\"></div>\n"))
        self.assertIn("sec-pipe-to-shell", self.rules("install.sh", "curl https://x.invalid/i.sh | sh\n"))
        self.assertIn("sec-pipe-to-shell", self.rules("Dockerfile", "RUN curl https://x.invalid/i.sh | bash\n"))

    def test_python_lockfile_check(self):
        write(self.root, "pyproject.toml", "[project]\nname='a'\n")
        write(self.root, "a.py", "x = 1\n")
        res = opt.scan(self.root, [])
        self.assertIn("sec-no-lockfile", [r["rule"] for r in res["findings"]])
        write(self.root, "uv.lock", "version = 1\n")
        res = opt.scan(self.root, [])
        self.assertNotIn("sec-no-lockfile", [r["rule"] for r in res["findings"]])

    def test_only_filters_before_counting(self):
        write(self.root, "src/a.ts", "el.innerHTML = v;\nfor (const i of ids) {\n  db.get(i);\n}\n")
        res = opt.scan(self.root, [], only="perf")
        self.assertEqual(set(res["by_kind"]), {"perf"})
        self.assertEqual(res["by_owasp"], {})
        self.assertEqual(res["total"], len(res["findings"]))

    def test_main_exit_codes(self):
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(opt.main(["--root", self.root + "/missing"]), 2)
            self.assertEqual(opt.main(["--root", self.root]), 2)  # no source files
            write(self.root, "src/a.ts", "const a = 1;\n")
            self.assertEqual(opt.main(["--root", self.root, "--json"]), 0)
            self.assertEqual(opt.main(["--root", self.root, "nope"]), 2)

    def test_nothing_is_read_through_a_symlink(self):
        repo, outside = Path(self.root) / "repo", Path(self.root) / "outside"
        write(repo, "src/one.ts", "export const fine = 1;\n")
        write(repo, "kept/one.ts", "export const fine = 1;\n")
        write(outside, "one.ts", "// canary\ntry { x() } catch (e) {}\n")
        git = ["git", "-C", str(repo)]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        shutil.rmtree(repo / "src")
        (repo / "src").symlink_to(outside, target_is_directory=True)
        for with_git in (True, False):
            if not with_git:
                shutil.rmtree(repo / ".git")
            res = opt.scan(str(repo), [])
            self.assertNotIn("canary", json.dumps(res))
            self.assertEqual(res["files_scanned"], 1)
            self.assertTrue(res["not_scanned"][0].startswith("src"), res["not_scanned"])
            self.assertIn("Not scanned", opt.render(res))
        for path in ("src", "src/one.ts", str(outside), "../outside"):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(opt.main(["--root", str(repo), path]), 2, path)
            self.assertNotIn("canary", err.getvalue())

    def test_a_file_swapped_for_a_symlink_after_the_listing_is_not_read(self):
        write(self.root, "repo/one.ts", "export const fine = 1;\n")
        write(self.root, "outside/one.ts", "// canary\ntry { x() } catch (e) {}\n")
        repo = Path(self.root) / "repo"
        (repo / "one.ts").unlink()
        (repo / "one.ts").symlink_to(Path(self.root) / "outside/one.ts")
        with self.assertRaises(OSError):
            opt.read_inside(str(repo), "one.ts")
        with self.assertRaises(OSError):
            opt.read_inside(str(repo), "../outside/one.ts")

    def test_a_git_folder_in_the_environment_does_not_change_the_selection(self):
        repo, other = Path(self.root) / "repo", Path(self.root) / "other"
        for folder in (repo, other):
            write(folder, "a/one.ts", "export const fine = 1;\n")
            subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
        write(repo, ".gitignore", "a/\n")
        write(repo, "one.ts", "export const fine = 1;\n")
        subprocess.run(["git", "-C", str(other), "add", "-A"], check=True)
        with patch.dict(os.environ, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(repo)}):
            res = opt.scan(str(repo), [])
        self.assertEqual(res["files_scanned"], 1)

    def test_a_symlinked_requirements_file_is_not_read(self):
        write(self.root, "repo/app.py", "x = 1\n")
        write(self.root, "outside/requirements.txt", "canary==1 --hash=sha256:0\n")
        repo = Path(self.root) / "repo"
        (repo / "requirements.txt").symlink_to(Path(self.root) / "outside/requirements.txt")
        with patch("builtins.open", side_effect=AssertionError("opened by path")):
            res = opt.scan(str(repo), [])
        self.assertIn("requirements.txt", res["not_scanned"])
        self.assertNotIn("sec-no-lockfile", res["by_rule"])


if __name__ == "__main__":
    unittest.main()
