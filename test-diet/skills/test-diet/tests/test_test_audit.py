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

HERE = Path(__file__).resolve().parents[1] / "scripts" / "test_audit.py"
spec = importlib.util.spec_from_file_location("test_audit", HERE)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def run(root, **kw):
    return audit.audit(root, [], kw.get("long_lines", 60), kw.get("min_shape_chars", 80), kw.get("extra"))


class TestAuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_counts_tests_and_ratio(self):
        write(self.root, "src/a.ts", "\n".join("const x%d = 1;" % i for i in range(100)))
        write(self.root, "src/a.test.ts", "test('one', () => {\n  assert.equal(1, 1);\n});\ntest('two', () => {\n  assert.equal(2, 2);\n});\n")
        res = run(self.root)
        self.assertEqual(res["totals"]["tests"], 2)
        self.assertEqual(res["totals"]["production_lines"], 100)

    def test_flags_a_test_with_no_assertion(self):
        write(self.root, "src/a.test.ts", "test('runs', () => {\n  doThing();\n});\ntest('checks', () => {\n  assert.ok(doThing());\n});\n")
        res = run(self.root)
        self.assertEqual([w["title"] for w in res["no_assertion"]], ["runs"])

    def test_extra_assertion_pattern_counts(self):
        write(self.root, "src/a.test.ts", "test('runs', () => {\n  mustHold(doThing());\n});\n")
        res = run(self.root, extra=r"\bmustHold\(")
        self.assertEqual(res["no_assertion"], [])

    def test_waitfor_counts_as_an_assertion(self):
        write(self.root, "test/a.e2e.ts", "test('page', async () => {\n  await page.locator('x').waitFor();\n});\n")
        res = run(self.root)
        self.assertEqual(res["no_assertion"], [])

    def test_skipped_test_is_listed_apart(self):
        write(self.root, "src/a.test.ts", "test('later', { skip: 'not built' }, () => {});\n")
        res = run(self.root)
        self.assertEqual(len(res["skipped"]), 1)
        self.assertEqual(res["no_assertion"], [])

    def test_flags_a_sleep(self):
        write(self.root, "src/a.test.ts", "test('waits', async () => {\n  await new Promise((r) => setTimeout(r, 500));\n  assert.ok(true);\n});\n")
        res = run(self.root)
        self.assertEqual(len(res["sleeps"]), 1)

    def test_flags_more_mocks_than_assertions(self):
        body = "test('mocky', () => {\n  const a = mock.fn();\n  const b = mock.fn();\n  const c = mock.fn();\n  assert.ok(a);\n});\n"
        write(self.root, "src/a.test.ts", body)
        res = run(self.root)
        self.assertEqual(len(res["mock_heavy"]), 1)

    def test_same_shape_tests_are_grouped(self):
        make = lambda name, a, b: (
            "test('%s', () => {\n  const result = convert(%s, 'unit-%s');\n  assert.equal(result.value, %s);\n  assert.equal(result.unit, 'unit-%s');\n});\n"
            % (name, a, "x", b, "x")
        )
        write(self.root, "src/a.test.ts", make("one", 1, 10) + make("two", 2, 20) + make("three", 3, 30))
        res = run(self.root)
        self.assertEqual(res["same_shape"][0]["count"], 3)

    def test_different_tests_are_not_grouped(self):
        write(
            self.root,
            "src/a.test.ts",
            "test('one', () => {\n  const result = convert(1);\n  assert.equal(result.value, 10);\n  assert.equal(result.unit, 'm');\n});\n"
            "test('two', () => {\n  const result = reject('bad input value');\n  assert.throws(() => result.run(), /bad/);\n  assert.equal(result.calls, 0);\n});\n",
        )
        res = run(self.root)
        self.assertEqual(res["same_shape"], [])

    def test_repeated_helper_names_in_support_files(self):
        write(self.root, "src/a/testkit.ts", "export function world() {\n  return {};\n}\n")
        write(self.root, "src/b/testkit.ts", "export function world() {\n  return { x: 1 };\n}\n")
        res = run(self.root)
        self.assertEqual(res["repeated_helpers"][0]["name"], "world")

    def test_oversized_pair(self):
        write(self.root, "src/a.ts", "const a = 1;\nconst b = 2;\n")
        write(self.root, "src/a.test.ts", "\n".join(["test('t', () => {", "  assert.ok(1);", "});"] * 5))
        res = run(self.root)
        self.assertEqual(res["oversized_pairs"][0]["source"], "src/a.ts")

    def test_python_tests_are_found(self):
        write(self.root, "tests/test_a.py", "def test_one():\n    assert 1 == 1\n\n\ndef test_two():\n    do_thing()\n")
        res = run(self.root)
        self.assertEqual(res["totals"]["tests"], 2)
        self.assertEqual([w["title"] for w in res["no_assertion"]], ["test_two"])

    def test_long_test_is_listed(self):
        body = "test('big', () => {\n" + "  step();\n" * 70 + "  assert.ok(1);\n});\n"
        write(self.root, "src/a.test.ts", body)
        res = run(self.root)
        self.assertEqual(res["long_tests"][0]["title"], "big")

    def test_markdown_report_names_the_sections(self):
        write(self.root, "src/a.test.ts", "test('t', () => {\n  assert.ok(1);\n});\n")
        text = audit.render(run(self.root), 10, 60)
        for heading in ("## Tests with no assertion", "## Skipped tests", "## Tests with the same shape", "## Helpers defined in several test-support files"):
            self.assertIn(heading, text)

    def test_code_after_the_last_test_is_not_part_of_it(self):
        text = (
            "test('one', () => {\n  assert.equal(1, 1);\n});\n"
            "async function later() {\n  await new Promise((r) => setTimeout(r, 5));\n}\n"
        )
        write(self.root, "src/a.test.ts", text)
        res = run(self.root)
        self.assertEqual(res["sleeps"], [])
        self.assertEqual(res["totals"]["tests"], 1)

    def test_test_length_stops_at_the_closing_line(self):
        text = "test('big', () => {\n" + "  step();\n" * 30 + "  assert.ok(1);\n});\n" + "// filler\n" * 80
        write(self.root, "src/a.test.ts", text)
        self.assertEqual(run(self.root, long_lines=60)["long_tests"], [])

    def test_python_decorator_skip_is_found(self):
        write(self.root, "tests/test_a.py", "import pytest\n\n\n@pytest.mark.skip(reason='later')\ndef test_one():\n    pass\n")
        res = run(self.root)
        self.assertEqual(len(res["skipped"]), 1)
        self.assertEqual(res["no_assertion"], [])

    def test_a_title_with_the_word_skip_is_not_skipped(self):
        write(self.root, "src/a.test.ts", "test('skip the queue', () => {\n  doThing();\n});\n")
        res = run(self.root)
        self.assertEqual(res["skipped"], [])
        self.assertEqual(len(res["no_assertion"]), 1)

    def test_todo_is_skipped_not_weak(self):
        write(self.root, "src/a.test.ts", "it.todo('later');\n")
        res = run(self.root)
        self.assertEqual(len(res["skipped"]), 1)
        self.assertEqual(res["no_assertion"], [])

    def test_more_assertion_styles_count(self):
        write(self.root, "tests/test_a.py", "def test_one():\n    with pytest.raises(ValueError):\n        go()\n")
        write(self.root, "src/a_test.go", "func TestOne(t *testing.T) {\n\trequire.Equal(t, 1, 1)\n}\n")
        self.assertEqual(run(self.root)["no_assertion"], [])

    def test_a_title_on_the_next_line_is_found(self):
        write(self.root, "src/a.test.ts", "test(\n  'wrapped title',\n  () => {\n    assert.ok(1);\n  },\n);\n")
        res = run(self.root)
        self.assertEqual(res["totals"]["tests"], 1)

    def test_production_helpers_file_is_not_test_support(self):
        write(self.root, "src/helpers.ts", "export function formatName() {\n  return 1;\n}\n")
        write(self.root, "src/other/helpers.ts", "export function formatName() {\n  return 2;\n}\n")
        self.assertEqual(run(self.root)["repeated_helpers"], [])

    def test_pairing_is_stable_and_uses_the_same_language(self):
        write(self.root, "src/foo.go", "package a\n")
        write(self.root, "src/foo.py", "x = 1\n")
        write(self.root, "src/foo.tsx", "export const a = 1;\n")
        write(self.root, "src/foo.test.ts", "\n".join(["test('t', () => {", "  assert.ok(1);", "});"] * 5))
        first = run(self.root)["oversized_pairs"]
        for _ in range(5):
            self.assertEqual(run(self.root)["oversized_pairs"], first)
        self.assertEqual(first[0]["source"], "src/foo.tsx")

    def test_pairing_crosses_folders_when_the_name_is_unique(self):
        write(self.root, "src/thing.py", "x = 1\n")
        write(self.root, "tests/test_thing.py", "def test_a():\n    assert 1\n\n\ndef test_b():\n    assert 2\n")
        self.assertEqual(run(self.root)["oversized_pairs"][0]["source"], "src/thing.py")

    def test_an_ambiguous_name_gives_no_pair(self):
        write(self.root, "a/thing.py", "x = 1\n")
        write(self.root, "b/thing.py", "x = 1\n")
        write(self.root, "tests/test_thing.py", "def test_a():\n    assert 1\n\n\ndef test_b():\n    assert 2\n")
        self.assertEqual(run(self.root)["oversized_pairs"], [])

    def test_cli_fails_on_a_missing_path_and_an_empty_scan(self):
        write(self.root, "src/a.test.ts", "test('t', () => {\n  assert.ok(1);\n});\n")
        self.assertEqual(audit.main(["--root", self.root, "nope"]), 2)
        os.makedirs(os.path.join(self.root, "empty"))
        self.assertEqual(audit.main(["--root", os.path.join(self.root, "empty")]), 2)

    def test_a_bad_assert_pattern_is_a_usage_error(self):
        write(self.root, "src/a.test.ts", "test('t', () => {\n  assert.ok(1);\n});\n")
        with self.assertRaises(SystemExit) as ctx:
            audit.main(["--root", self.root, "--assert-pattern", "("])
        self.assertEqual(ctx.exception.code, 2)

    def test_sections_show_their_totals(self):
        write(self.root, "src/a.test.ts", "test('runs', () => {\n  doThing();\n});\n")
        self.assertIn("Found: 1.", audit.render(run(self.root), 10, 60))

    def test_js_template_literal_at_column_zero_keeps_the_assertion(self):
        text = "test('sql', () => {\n  const q = `\nSELECT 1\n`;\n  expect(run(q)).toBe(1);\n});\n"
        write(self.root, "src/a.test.ts", text)
        self.assertEqual(run(self.root)["no_assertion"], [])

    def test_js_comment_at_column_zero_keeps_the_assertion(self):
        text = "test('c', () => {\n// a note at column zero\n  assert.ok(1);\n});\n"
        write(self.root, "src/a.test.ts", text)
        self.assertEqual(run(self.root)["no_assertion"], [])

    def test_braces_inside_strings_do_not_end_a_test(self):
        text = "test('s', () => {\n  const a = '}';\n  const b = \"})\";\n  assert.ok(a + b);\n});\n"
        write(self.root, "src/a.test.ts", text)
        self.assertEqual(run(self.root)["no_assertion"], [])

    def test_python_triple_quoted_string_at_column_zero_keeps_the_assertion(self):
        text = 'def test_doc():\n    text = """\nline at column zero\n"""\n    assert text\n'
        write(self.root, "tests/test_a.py", text)
        self.assertEqual(run(self.root)["no_assertion"], [])

    def test_python_comment_at_column_zero_keeps_the_assertion(self):
        write(self.root, "tests/test_a.py", "def test_c():\n# note\n    assert 1\n")
        self.assertEqual(run(self.root)["no_assertion"], [])

    def test_go_raw_string_and_label_keep_the_assertion(self):
        text = "func TestRaw(t *testing.T) {\n\tq := `\nSELECT 1\n`\nretry:\n\trequire.Equal(t, q, q)\n}\n"
        write(self.root, "src/a_test.go", text)
        res = run(self.root)
        self.assertEqual(res["no_assertion"], [])
        self.assertEqual(res["totals"]["tests"], 1)

    def test_two_tests_in_a_row_stay_apart(self):
        text = "test('a', () => {\n  assert.ok(1);\n});\ntest('b', () => {\n  doThing();\n});\n"
        write(self.root, "src/a.test.ts", text)
        res = run(self.root)
        self.assertEqual([w["title"] for w in res["no_assertion"]], ["b"])

    def test_exact_extension_wins_in_pairing(self):
        write(self.root, "src/foo.ts", "export const a = 1;\n")
        write(self.root, "src/foo.tsx", "export const b = 2;\n")
        write(self.root, "src/foo.spec.tsx", "\n".join(["test('t', () => {", "  assert.ok(1);", "});"] * 5))
        self.assertEqual(run(self.root)["oversized_pairs"][0]["source"], "src/foo.tsx")

    def test_regex_literal_with_quotes_does_not_swallow_the_next_test(self):
        text = (
            "test('a', () => {\n  for (const m of text.matchAll(/error: ['\"]([a-z]+)['\"]/g)) codes.add(m[1]);\n"
            "  assert.ok(codes);\n});\n"
            "test('b', () => {\n  assert.ok(2);\n});\n"
        )
        write(self.root, "src/a.test.ts", text)
        res = run(self.root)
        self.assertEqual(res["totals"]["tests"], 2)
        self.assertEqual(res["no_assertion"], [])

    def test_division_is_not_a_regex(self):
        text = "test('d', () => {\n  const half = total / 2; // it's fine\n  assert.equal(half, 1);\n});\ntest('e', () => {\n  assert.ok(1);\n});\n"
        write(self.root, "src/a.test.ts", text)
        self.assertEqual(run(self.root)["totals"]["tests"], 2)


    def test_regex_after_return_does_not_swallow_later_tests(self):
        text = (
            "test('a', () => {\n  const f = (s) => { return /[{(]/.test(s); };\n  assert.ok(f('x'));\n});\n"
            "test('b', () => {\n  assert.ok(2);\n});\n"
            "test('c', () => {\n  doThing();\n});\n"
        )
        write(self.root, "src/a.test.ts", text)
        res = run(self.root)
        self.assertEqual(res["totals"]["tests"], 3)
        self.assertEqual([r["title"] for r in res["no_assertion"]], ["c"])

    def test_runaway_body_stops_at_the_next_test(self):
        text = (
            "test('a', () => {\n  render(<p>Don't stop</p>);\n  assert.ok(1);\n});\n"
            "test('b', () => {\n  assert.ok(2);\n});\n"
            "test('c', () => {\n  assert.ok(3);\n});\n"
        )
        write(self.root, "src/a.test.tsx", text)
        self.assertEqual(run(self.root)["totals"]["tests"], 3)

    def test_nested_template_does_not_swallow_later_tests(self):
        text = (
            "test('a', () => {\n  const s = `a ${fn(`inner { (`)} b`;\n  assert.ok(s);\n});\n"
            "test('b', () => {\n  assert.ok(2);\n});\n"
        )
        write(self.root, "src/a.test.ts", text)
        self.assertEqual(run(self.root)["totals"]["tests"], 2)

    def test_nothing_is_read_through_a_symlink(self):
        repo, outside = Path(self.root) / "repo", Path(self.root) / "outside"
        write(repo, "src/one.test.ts", "test('fine', () => {\n  assert.equal(1, 1);\n});\n")
        write(repo, "kept/one.test.ts", "test('fine', () => {\n  assert.equal(1, 1);\n});\n")
        write(outside, "one.test.ts", "test('canary', () => {\n});\n")
        git = ["git", "-C", str(repo)]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        shutil.rmtree(repo / "src")
        (repo / "src").symlink_to(outside, target_is_directory=True)
        for with_git in (True, False):
            if not with_git:
                shutil.rmtree(repo / ".git")
            res = run(str(repo))
            self.assertNotIn("canary", json.dumps(res))
            self.assertEqual(res["files_scanned"], 1)
            self.assertTrue(res["not_scanned"][0].startswith("src"), res["not_scanned"])
            self.assertIn("Not scanned", audit.render(res, 10, 60))
        for path in ("src", "src/one.test.ts", str(outside), "../outside"):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(audit.main(["--root", str(repo), path]), 2, path)
            self.assertNotIn("canary", err.getvalue())

    def test_a_file_swapped_for_a_symlink_after_the_listing_is_not_read(self):
        write(self.root, "repo/one.test.ts", "test('fine', () => {\n  assert.equal(1, 1);\n});\n")
        write(self.root, "outside/one.test.ts", "test('canary', () => {\n});\n")
        repo = Path(self.root) / "repo"
        (repo / "one.test.ts").unlink()
        (repo / "one.test.ts").symlink_to(Path(self.root) / "outside/one.test.ts")
        with self.assertRaises(OSError):
            audit.read_inside(str(repo), "one.test.ts")
        with self.assertRaises(OSError):
            audit.read_inside(str(repo), "../outside/one.test.ts")

    def test_a_git_folder_in_the_environment_does_not_change_the_selection(self):
        repo, other = Path(self.root) / "repo", Path(self.root) / "other"
        for folder in (repo, other):
            write(folder, "a/one.test.ts", "test('fine', () => {\n  assert.equal(1, 1);\n});\n")
            subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
        write(repo, ".gitignore", "a/\n")
        write(repo, "one.test.ts", "test('fine', () => {\n  assert.equal(1, 1);\n});\n")
        subprocess.run(["git", "-C", str(other), "add", "-A"], check=True)
        with patch.dict(os.environ, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(repo)}):
            res = run(str(repo))
        self.assertEqual(res["files_scanned"], 1)


if __name__ == "__main__":
    unittest.main()
