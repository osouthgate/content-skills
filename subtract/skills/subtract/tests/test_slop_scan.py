import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
