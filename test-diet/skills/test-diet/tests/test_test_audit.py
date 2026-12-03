import importlib.util
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
