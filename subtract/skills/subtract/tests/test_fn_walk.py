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

HERE = Path(__file__).resolve().parents[1] / "scripts" / "fn_walk.py"
spec = importlib.util.spec_from_file_location("fn_walk", HERE)
fw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fw)


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


BODY = """  const out: string[] = [];
  for (const item of items) {
    if (item.length > limit) continue;
    out.push(item.trim().%s());
    if (out.length >= 10) break;
  }
  console.log("%s");
  return out.sort();
"""


class FnWalkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        subprocess.run(["git", "init", "-q", self.root], check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def walk(self, **kw):
        subprocess.run(["git", "-C", self.root, "add", "-A"], check=True)
        return fw.walk(self.root, [], min_tokens=20, min_near_tokens=20, **kw)

    def row(self, rows, name):
        return next(r for r in rows if r["name"] == name)

    def test_finds_functions_of_every_common_shape(self):
        write(self.root, "src/a.ts", (
            "export function one(a: number) { return a; }\n"
            "export const two = (a: number): number => a + 1;\n"
            "export const three = async (a: number) => {\n  return a;\n};\n"
            "const four = x => x * 2;\n"
            "class K {\n  five(a: number) {\n    return a;\n  }\n}\n"
        ))
        rows, _, _ = self.walk()
        self.assertEqual({r["name"] for r in rows}, {"one", "two", "three", "four", "five"})
        self.assertEqual(self.row(rows, "three")["lines"], 3)

    def test_strings_comments_and_templates_do_not_break_brace_matching(self):
        write(self.root, "src/a.ts", (
            'export function tricky() {\n  const s = "}{";\n  // }\n  const t = `${"}"}}`;\n'
            "  const r = /[}]/;\n  return s + t + r;\n}\n"
            "export function after() { return 1; }\n"
        ))
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "tricky")["lines"], 7)
        self.assertEqual({r["name"] for r in rows}, {"tricky", "after"})

    def test_flags_unreferenced_and_test_only(self):
        write(self.root, "src/a.ts", "export function dead() { return 1; }\nexport function testOnly() { return 2; }\nexport function used() { return 3; }\n")
        write(self.root, "src/b.ts", 'import { used } from "./a.ts";\nexport const go = () => used();\n')
        write(self.root, "src/main.ts", 'import { go } from "./b.ts";\ngo();\n')
        write(self.root, "src/a.test.ts", 'import { testOnly } from "./a.ts";\ntestOnly();\n')
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "dead")["flags"], ["unreferenced"])
        self.assertEqual(self.row(rows, "testOnly")["flags"], ["test-only"])
        self.assertEqual(self.row(rows, "used")["flags"], [])

    def test_a_name_in_a_string_counts_as_a_use(self):
        write(self.root, "src/a.ts", "export function viaString() { return 1; }\n")
        write(self.root, "package.json", '{"bin": "viaString"}\n')
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "viaString")["flags"], [])

    def test_export_used_only_in_its_own_file(self):
        write(self.root, "src/a.ts", "export function helper() { return 1; }\nexport function top() { return helper(); }\n")
        write(self.root, "src/b.ts", 'import { top } from "./a.ts";\ntop();\n')
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "helper")["flags"], ["export-unused-outside"])

    def test_same_body_under_another_name_and_same_shape(self):
        write(self.root, "src/a.ts", "export function alpha(items: string[], limit: number) {\n%s}\n" % (BODY % ("toLowerCase", "done")))
        write(self.root, "src/b.ts", "export function beta(items: string[], limit: number) {\n%s}\n" % (BODY % ("toLowerCase", "done")))
        write(self.root, "src/c.ts", "export function gamma(rows: string[], cap: number) {\n%s}\n" % (BODY % ("toUpperCase", "finished")))
        _, groups, _ = self.walk()
        same_body = [g for g in groups if g["kind"] == "same body"]
        self.assertEqual({m[2] for m in same_body[0]["members"]}, {"alpha", "beta"})
        shape = [g for g in groups if g["kind"] == "same shape"]
        self.assertEqual({m[2] for m in shape[0]["members"]}, {"alpha", "beta", "gamma"})

    def test_jsx_closing_tags_do_not_hide_a_function(self):
        write(self.root, "src/Page.jsx", (
            "export function Page() {\n  return <Menu render={<Button variant=\"x\">Snooze</Button>} />;\n}\n"
            "export function Other() {\n  return <ul>Don't {[1].map((i) => { return <i>{i}</i>; })}</ul>;\n}\n"
        ))
        rows, _, _ = self.walk()
        self.assertEqual({r["name"] for r in rows} >= {"Page", "Other"}, True)
        self.assertEqual(self.row(rows, "Page")["lines"], 3)

    def test_object_return_type_and_nested_generics(self):
        write(self.root, "src/a.ts", (
            "export function pair(a: number): { x: number; y: string } {\n  return { x: a, y: 'a' };\n}\n"
            "export function gen<T extends Record<string, unknown>>(a: T): T {\n  return a;\n}\n"
            "export const wrap = async <T,>(a: T): Promise<{ v: T }> => {\n  return { v: a };\n};\n"
        ))
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "pair")["lines"], 3)
        self.assertEqual(self.row(rows, "gen")["lines"], 3)
        self.assertEqual(self.row(rows, "wrap")["lines"], 3)

    def test_object_property_arrows_and_class_field_arrows(self):
        write(self.root, "src/a.ts", (
            "export const table = {\n  run: (s: string) => {\n    return s;\n  },\n};\n"
            "export class K {\n  go = (s: string) => {\n    return s;\n  };\n}\n"
            "export interface T {\n  cb: (s: string) => void;\n}\n"
        ))
        rows, _, _ = self.walk()
        names = {r["name"] for r in rows}
        self.assertTrue({"run", "go"} <= names)
        self.assertNotIn("cb", names)

    def test_code_without_semicolons_makes_no_false_function(self):
        write(self.root, "src/a.ts", "export const total = (1 + 2) * 2\nexport const real = () => 1\n")
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "real")["lines"], 1)
        self.assertNotIn("total", {r["name"] for r in rows})

    def test_a_call_that_continues_a_line_is_not_a_method(self):
        write(self.root, "src/a.ts", (
            "function check(a: string, b: string) {\n  return a === b;\n}\n"
            "export function go(a: string, b: string) {\n  const same = (a\n    ? b !== '' &&\n      check(a, b)\n    : b === '');\n  if (!same) {\n    return 1;\n  }\n  return 0;\n}\n"
        ))
        write(self.root, "src/main.ts", 'import { go } from "./a.ts";\ngo("a", "b");\n')
        rows, _, _ = self.walk()
        self.assertEqual([r["name"] for r in rows if r["name"] == "check"], ["check"])
        self.assertEqual(self.row(rows, "check")["flags"], [])

    def test_dynamic_import_line_is_not_an_import_block(self):
        write(self.root, "src/a.ts", "export function onlyHere() { return 1; }\n")
        write(self.root, "src/b.ts", 'import("./x").then((m) => {\n  onlyHere();\n});\n')
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "onlyHere")["flags"], [])

    def test_overload_signatures_are_not_uses(self):
        write(self.root, "src/a.ts", (
            "export function f(a: string): string;\nexport function f(a: number): number;\n"
            "export function f(a: any) {\n  return a;\n}\n"
        ))
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "f")["flags"], ["unreferenced"])

    def test_a_name_used_only_in_docs_is_flagged_docs_only(self):
        write(self.root, "src/a.ts", "export function legacy() { return 1; }\n")
        write(self.root, "docs/notes.md", "We still talk about legacy here.\n")
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "legacy")["flags"], ["docs-only"])

    def test_export_list_and_default_export_count_as_exported(self):
        write(self.root, "src/a.ts", "function listed() { return 1; }\nfunction local() { return listed(); }\nexport { listed };\nexport default local;\n")
        rows, _, _ = self.walk()
        self.assertTrue(self.row(rows, "listed")["exported"])
        self.assertTrue(self.row(rows, "local")["exported"])

    def test_names_used_from_other_file_types_count(self):
        write(self.root, "src/a.ts", "export function fromVue() { return 1; }\n")
        write(self.root, "src/Page.vue", "<script>\nfromVue();\n</script>\n")
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "fromVue")["flags"], [])

    def test_near_copy_with_extra_lines(self):
        a = "export function one(items: string[], limit: number) {\n%s  return out;\n}\n" % (BODY % ("toLowerCase", "done"))
        b = "export function two(items: string[], limit: number) {\n%s  log(out);\n  return out;\n}\n" % (BODY % ("toLowerCase", "done"))
        write(self.root, "src/a.ts", a)
        write(self.root, "src/b.ts", b)
        _, groups, near = self.walk()
        self.assertTrue(near or groups)

    def test_python_functions_are_found(self):
        write(self.root, "tool/a.py", "def used():\n    return 1\n\n\ndef lonely():\n    return 2\n")
        write(self.root, "tool/b.py", "from a import used\nused()\n")
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "lonely")["flags"], ["unreferenced"])
        self.assertEqual(self.row(rows, "used")["flags"], [])

    def test_python_methods_dunders_and_decorated_are_not_flagged(self):
        write(self.root, "tool/a.py", (
            "class K:\n    def __init__(self):\n        pass\n\n    def idle(self):\n        return 1\n\n"
            "@app.route('/x')\ndef handler_x():\n    return 2\n"
        ))
        rows, _, _ = self.walk()
        self.assertEqual(self.row(rows, "__init__")["flags"], [])
        self.assertEqual(self.row(rows, "handler_x")["flags"], [])
        self.assertEqual(self.row(rows, "idle")["flags"], ["method-unreferenced"])

    def test_json_rows_and_batch_content(self):
        write(self.root, "src/a.ts", "export function one() { return 1; }\n")
        subprocess.run(["git", "-C", self.root, "add", "-A"], check=True)
        out = Path(self.root) / "batches"
        fw.main(["--root", self.root, "--batches", str(out)])
        text = next(out.glob("*.md")).read_text()
        self.assertIn("`one`", text)
        self.assertIn("unreferenced", text)
        # a second run into the same folder is refused, so old files cannot mix in
        self.assertEqual(fw.main(["--root", self.root, "--batches", str(out)]), 2)

    def test_other_languages_are_reported_not_hidden(self):
        write(self.root, "src/a.ts", "export function one() { return 1; }\n")
        write(self.root, "cmd/main.go", "package main\nfunc main() {}\n")
        subprocess.run(["git", "-C", self.root, "add", "-A"], check=True)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            fw.main(["--root", self.root])
        self.assertIn(".go 1", err.getvalue())

    def test_cli_exit_codes_and_batches(self):
        write(self.root, "src/a.ts", "export function one() { return 1; }\n")
        subprocess.run(["git", "-C", self.root, "add", "-A"], check=True)
        out = Path(self.root) / "batches"
        self.assertEqual(fw.main(["--root", self.root, "--batches", str(out)]), 0)
        self.assertTrue(any(out.iterdir()))
        self.assertEqual(fw.main(["--root", self.root, "nope"]), 2)
        empty = tempfile.mkdtemp()
        self.addCleanup(lambda: os.rmdir(empty))
        self.assertEqual(fw.main(["--root", empty]), 2)

    def test_areas_with_like_names_each_keep_their_own_batch(self):
        sources = ["a/b/one.ts", "a__b/two.ts", "a b/three.ts", "A/b/four.ts", "top.ts", "root/five.ts"]
        for number, rel in enumerate(sources):
            write(self.root, rel, "export function fn%d() { return %d; }\n" % (number, number))
        subprocess.run(["git", "-C", self.root, "add", "-A"], check=True)
        out = Path(self.root) / "batches"
        self.assertEqual(fw.main(["--root", self.root, "--batches", str(out)]), 0)
        reports = {p.name: p.read_text() for p in out.glob("*.md")}
        self.assertEqual(len({name.lower() for name in reports}), len(sources))
        for number in range(len(sources)):
            self.assertEqual(sum(text.count("`fn%d`" % number) for text in reports.values()), 1)
        manifest = json.loads((out / "manifest.json").read_text())
        self.assertEqual(manifest["functions"], len(sources))
        self.assertEqual({b["file"] for b in manifest["batches"]}, set(reports))
        self.assertEqual({b["area"] for b in manifest["batches"]}, {"a/b", "a__b", "a b", "A/b", ".", "root"})
        listed = [f for b in manifest["batches"] for f in b["functions"]]
        self.assertEqual(sorted(listed), sorted("%s:1:fn%d" % (rel, i) for i, rel in enumerate(sources)))

    def test_a_batch_never_overwrites_a_file(self):
        rows = [{"file": "a/x.ts", "line": 1, "name": "one", "lines": 1, "uses_prod": 0, "uses_test": 0, "uses_other": 0, "flags": []}]
        out = Path(self.root) / "batches"
        first, = [p for p in fw.write_batches(str(out), rows, [], [], 3) if p.endswith(".md")]
        Path(first).write_text("my notes")
        with self.assertRaises(FileExistsError):
            fw.write_batches(str(out), rows, [], [], 3)
        self.assertEqual(Path(first).read_text(), "my notes")

    def test_a_folder_behind_a_symlink_is_reported_and_not_read(self):
        write(self.root, "repo/src/a.ts", "export function one() { return 1; }\n")
        write(self.root, "repo/kept/b.ts", "export function two() { return 1; }\n")
        write(self.root, "outside/a.ts", "export function canary() { return two(); }\n")
        repo = Path(self.root) / "repo"
        shutil.rmtree(repo / "src")
        (repo / "src").symlink_to(Path(self.root) / "outside", target_is_directory=True)
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(fw.main(["--root", str(repo), "--json"]), 0)
        rows = json.loads(out.getvalue())["functions"]
        self.assertEqual([(r["name"], r["uses_prod"]) for r in rows], [("two", 0)])
        self.assertIn("not scanned", err.getvalue())
        self.assertIn("src", err.getvalue())


if __name__ == "__main__":
    unittest.main()
