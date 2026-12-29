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

HERE = Path(__file__).resolve().parents[1] / "scripts" / "slop_scan.py"
spec = importlib.util.spec_from_file_location("slop_scan", HERE)
slop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(slop)

BLOCK = "\n".join("  const value%d = compute(input, %d);" % (i, i) for i in range(10))


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class SlopScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_finds_a_copied_block_in_two_files(self):
        write(self.root, "src/a.ts", "export function a() {\n%s\n}\n" % BLOCK)
        write(self.root, "src/b.ts", "export function b() {\n%s\n}\n" % BLOCK)
        res = slop.scan(self.root, [], 8, 600)
        self.assertGreater(res["duplicates"]["duplicated_lines"], 8)
        pair = res["duplicates"]["top_pairs"][0]
        self.assertEqual({pair["a"], pair["b"]}, {"src/a.ts", "src/b.ts"})

    def test_finds_a_copied_block_in_one_file(self):
        write(self.root, "src/a.ts", "function a() {\n%s\n}\nfunction b() {\n%s\n}\n" % (BLOCK, BLOCK))
        res = slop.scan(self.root, [], 8, 600)
        pair = res["duplicates"]["top_pairs"][0]
        self.assertEqual(pair["a"], pair["b"])

    def test_distinct_code_is_not_flagged(self):
        write(self.root, "src/a.ts", "\n".join("const a%d = f(%d);" % (i, i) for i in range(20)))
        write(self.root, "src/b.ts", "\n".join("const b%d = g(%d, 'x');" % (i, i) for i in range(20)))
        res = slop.scan(self.root, [], 8, 600)
        self.assertEqual(res["duplicates"]["duplicated_lines"], 0)

    def test_closing_braces_alone_are_not_a_copy(self):
        text = "\n".join(["}", "});", ")", "];"] * 10)
        write(self.root, "src/a.ts", text)
        write(self.root, "src/b.ts", text)
        res = slop.scan(self.root, [], 8, 600)
        self.assertEqual(res["duplicates"]["duplicated_lines"], 0)

    def test_large_file_is_listed_but_a_test_file_is_not(self):
        big = "\n".join("const x%d = %d;" % (i, i) for i in range(700))
        write(self.root, "src/big.ts", big)
        write(self.root, "src/big.test.ts", big)
        res = slop.scan(self.root, [], 8, 600)
        self.assertEqual([r["file"] for r in res["large_files"]], ["src/big.ts"])

    def test_same_function_name_in_two_files(self):
        write(self.root, "src/a.ts", "export function normaliseName(x: string) {\n  return x.trim();\n}\n")
        write(self.root, "src/b.ts", "function normaliseName(x: string) {\n  return x.trim().toLowerCase();\n}\n")
        res = slop.scan(self.root, [], 8, 600)
        self.assertEqual(res["repeated_names"][0]["name"], "normaliseName")
        self.assertEqual(len(res["repeated_names"][0]["files"]), 2)

    def test_common_names_are_ignored(self):
        write(self.root, "src/a.ts", "export function main() {}\n")
        write(self.root, "src/b.ts", "export function main() {}\n")
        res = slop.scan(self.root, [], 8, 600)
        self.assertEqual(res["repeated_names"], [])

    def test_forwarding_wrapper_in_typescript(self):
        write(self.root, "src/a.ts", "export function renderText(value: string, opts?: Opts) {\n  return text(value, opts);\n}\n")
        res = slop.scan(self.root, [], 8, 600)
        self.assertEqual(res["forwarding_wrappers"][0]["name"], "renderText")
        self.assertEqual(res["forwarding_wrappers"][0]["forwards_to"], "text")

    def test_wrapper_that_changes_arguments_is_not_flagged(self):
        write(self.root, "src/a.ts", "export function renderText(value: string) {\n  return text(value.trim());\n}\n")
        res = slop.scan(self.root, [], 8, 600)
        self.assertEqual(res["forwarding_wrappers"], [])

    def test_forwarding_wrapper_in_python(self):
        write(self.root, "pkg/a.py", "def load_user(uid, db):\n    return fetch_user(uid, db)\n")
        res = slop.scan(self.root, [], 8, 600)
        self.assertEqual(res["forwarding_wrappers"][0]["name"], "load_user")

    def test_skipped_folders_are_not_scanned(self):
        write(self.root, "node_modules/x/a.ts", "export function leaked() {}\n")
        res = slop.scan(self.root, [], 8, 600)
        self.assertEqual(res["files_scanned"], 0)

    def test_paths_limit_the_scan(self):
        write(self.root, "src/a.ts", "const a = 1;\n")
        write(self.root, "lib/b.ts", "const b = 1;\n")
        res = slop.scan(self.root, ["src"], 8, 600)
        self.assertEqual(res["files_scanned"], 1)

    def test_markdown_report_names_the_sections(self):
        write(self.root, "src/a.ts", "const a = 1;\n")
        text = slop.render(slop.scan(self.root, [], 8, 600), 10, 600)
        for heading in ("## Duplicate windows", "## Large files", "## Same name in several files", "## Forwarding wrappers"):
            self.assertIn(heading, text)

    def test_scan_changes_no_file(self):
        write(self.root, "src/a.ts", "const a = 1;\n")
        before = {p: p.stat().st_mtime_ns for p in Path(self.root).rglob("*") if p.is_file()}
        slop.scan(self.root, [], 8, 600)
        after = {p: p.stat().st_mtime_ns for p in Path(self.root).rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_example_belongs_to_the_pair(self):
        write(self.root, "bin.py", "x = 1\n" + BLOCK + "\n")
        write(self.root, "one.py", "y = 2\n" + BLOCK + "\n")
        write(self.root, "two.py", "z = 3\n" + BLOCK + "\n")
        res = slop.scan(self.root, [], 8, 600)
        for pair in res["duplicates"]["top_pairs"]:
            files = [e[0] for e in pair["example"]]
            self.assertEqual(sorted(files), sorted([pair["a"], pair["b"]]))

    def test_same_file_example_shows_two_ranges(self):
        write(self.root, "src/a.ts", "function a() {\n%s\n}\nfunction b() {\n%s\n}\n" % (BLOCK, BLOCK))
        res = slop.scan(self.root, [], 8, 600)
        ex = res["duplicates"]["top_pairs"][0]["example"]
        self.assertEqual(len(ex), 2)
        self.assertNotEqual(ex[0][1], ex[1][1])

    def test_test_files_are_left_out_of_duplicates_by_default(self):
        write(self.root, "src/a.test.ts", "test('a', () => {\n%s\n});\n" % BLOCK)
        write(self.root, "src/b.test.ts", "test('b', () => {\n%s\n});\n" % BLOCK)
        self.assertEqual(slop.scan(self.root, [], 8, 600)["duplicates"]["duplicated_lines"], 0)
        self.assertGreater(slop.scan(self.root, [], 8, 600, include_tests=True)["duplicates"]["duplicated_lines"], 0)

    def test_production_file_named_helpers_is_scanned(self):
        big = "\n".join("const x%d = %d;" % (i, i) for i in range(700))
        write(self.root, "src/helpers.ts", big)
        res = slop.scan(self.root, [], 8, 600)
        self.assertEqual([r["file"] for r in res["large_files"]], ["src/helpers.ts"])

    def test_wrapper_with_a_default_or_a_decorator_is_not_flagged(self):
        write(self.root, "pkg/a.py", "def load(uid, db=None):\n    return fetch(uid, db)\n")
        write(self.root, "pkg/b.py", "@cached\ndef load_two(uid, db):\n    return fetch(uid, db)\n")
        self.assertEqual(slop.scan(self.root, [], 8, 600)["forwarding_wrappers"], [])

    def test_declaration_lines_do_not_make_the_regex_crawl(self):
        import time
        write(self.root, "types/a.ts", "declare function f(a: string): void\n" * 6000)
        start = time.monotonic()
        slop.scan(self.root, [], 8, 600)
        self.assertLess(time.monotonic() - start, 5)

    def test_symlinked_file_is_not_a_copy(self):
        write(self.root, "src/a.ts", "export function a() {\n%s\n}\n" % BLOCK)
        os.symlink(os.path.join(self.root, "src/a.ts"), os.path.join(self.root, "src/b.ts"))
        self.assertEqual(slop.scan(self.root, [], 8, 600)["duplicates"]["duplicated_lines"], 0)

    def test_paths_are_cleaned_against_the_root(self):
        write(self.root, "src/a.ts", "const a = 1;\n")
        for p in (".", "./src", "src/a.ts", os.path.join(self.root, "src")):
            self.assertEqual(slop.scan(self.root, [p], 8, 600)["files_scanned"], 1, p)

    def test_cli_fails_on_a_missing_path_and_a_missing_root(self):
        write(self.root, "src/a.ts", "const a = 1;\n")
        self.assertEqual(slop.main(["--root", self.root, "nope"]), 2)
        self.assertEqual(slop.main(["--root", os.path.join(self.root, "none")]), 2)

    def test_cli_fails_when_nothing_matches(self):
        os.makedirs(os.path.join(self.root, "empty"))
        self.assertEqual(slop.main(["--root", os.path.join(self.root, "empty")]), 2)

    def test_include_lines_and_pragma_are_not_noise(self):
        self.assertIsNone(slop.NOISE.match("#include <stdio.h>"))
        self.assertIsNone(slop.NOISE.match("*args,"))
        self.assertIsNotNone(slop.NOISE.match("# a comment"))

    def test_nothing_is_read_through_a_symlink(self):
        repo, outside = Path(self.root) / "repo", Path(self.root) / "outside"
        write(repo, "src/one.ts", "export function fine() { return 1; }\n")
        write(repo, "kept/one.ts", "export function fine() { return 1; }\n")
        write(outside, "one.ts", "export function canary() { return other(); }\n" * 700)
        git = ["git", "-C", str(repo)]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        shutil.rmtree(repo / "src")
        (repo / "src").symlink_to(outside, target_is_directory=True)
        for with_git in (True, False):
            if not with_git:
                shutil.rmtree(repo / ".git")
            res = slop.scan(str(repo), [], 8, 600)
            self.assertNotIn("canary", json.dumps(res))
            self.assertEqual(res["files_scanned"], 1)
            self.assertTrue(res["not_scanned"][0].startswith("src"), res["not_scanned"])
            self.assertIn("Not scanned", slop.render(res, 10, 600))
        for path in ("src", "src/one.ts", str(outside), "../outside"):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(slop.main(["--root", str(repo), path]), 2, path)
            self.assertNotIn("canary", err.getvalue())

    def test_a_file_swapped_for_a_symlink_after_the_listing_is_not_read(self):
        write(self.root, "repo/one.ts", "export function fine() { return 1; }\n")
        write(self.root, "outside/one.ts", "export function canary() { return other(); }\n" * 700)
        repo = Path(self.root) / "repo"
        (repo / "one.ts").unlink()
        (repo / "one.ts").symlink_to(Path(self.root) / "outside/one.ts")
        with self.assertRaises(OSError):
            slop.read_inside(str(repo), "one.ts")
        with self.assertRaises(OSError):
            slop.read_inside(str(repo), "../outside/one.ts")

    def test_a_git_folder_in_the_environment_does_not_change_the_selection(self):
        repo, other = Path(self.root) / "repo", Path(self.root) / "other"
        for folder in (repo, other):
            write(folder, "a/one.ts", "export function fine() { return 1; }\n")
            subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
        write(repo, ".gitignore", "a/\n")
        write(repo, "one.ts", "export function fine() { return 1; }\n")
        subprocess.run(["git", "-C", str(other), "add", "-A"], check=True)
        with patch.dict(os.environ, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(repo)}):
            res = slop.scan(str(repo), [], 8, 600)
        self.assertEqual(res["files_scanned"], 1)


if __name__ == "__main__":
    unittest.main()
