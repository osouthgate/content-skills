import importlib.util
import io
import contextlib
import json
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "scripts" / "doc_scan.py"
spec = importlib.util.spec_from_file_location("doc_scan", HERE)
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)

PARA = " ".join("word%d" % i for i in range(40))


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class DocScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def scan(self, **kw):
        return ds.scan(self.root, kw.pop("paths", []), **kw)

    def test_a_paragraph_in_two_docs_is_a_repeat(self):
        write(self.root, "a.md", "# A\n\n%s\n" % PARA)
        write(self.root, "b.md", "# B\n\n%s\n" % PARA)
        res = self.scan()
        self.assertEqual(res["totals"]["repeated_paragraph_groups"], 1)
        self.assertEqual(res["totals"]["repeated_paragraph_words"], 40)

    def test_different_paragraphs_are_not_a_repeat(self):
        write(self.root, "a.md", "# A\n\n%s\n" % PARA)
        write(self.root, "b.md", "# B\n\n%s\n" % PARA.replace("word", "other"))
        self.assertEqual(self.scan()["totals"]["repeated_paragraph_groups"], 0)

    def test_short_paragraphs_are_not_a_repeat(self):
        write(self.root, "a.md", "# A\n\nsame short line\n")
        write(self.root, "b.md", "# B\n\nsame short line\n")
        self.assertEqual(self.scan()["totals"]["repeated_paragraph_groups"], 0)

    def test_protected_copy_is_never_offered_as_a_cut(self):
        write(self.root, "a.md", "# A\n\n## Zero\n*(author: Sam, protected: do not rewrite — human)*\n\n%s\n" % PARA)
        write(self.root, "b.md", "# B\n\n%s\n" % PARA)
        res = self.scan()
        row = res["repeated_paragraphs"][0]
        self.assertEqual(row["protected_copies"], 1)
        self.assertEqual(row["cuttable_words"], 40)  # only the unprotected copy can go
        self.assertGreater(res["totals"]["protected_words"], 0)

    def test_two_protected_copies_offer_no_cut(self):
        mark = "# A\n\n## Z\n*(human)*\n\n%s\n"
        write(self.root, "a.md", mark % PARA)
        write(self.root, "b.md", mark % PARA)
        self.assertEqual(self.scan()["totals"]["repeated_paragraph_words"], 0)

    def test_whole_doc_protect_glob(self):
        write(self.root, "a.md", "# A\n\n%s\n" % PARA)
        write(self.root, "b.md", "# B\n\n%s\n" % PARA)
        res = self.scan(protect=["a.md"])
        self.assertEqual(res["repeated_paragraphs"][0]["protected_copies"], 1)

    def test_protection_ends_at_next_heading(self):
        write(self.root, "a.md", "# A\n\n## Z\n*(human)*\n\nkept text here\n\n## Y\n\n%s\n" % PARA)
        write(self.root, "b.md", "# B\n\n%s\n" % PARA)
        self.assertEqual(self.scan()["repeated_paragraphs"][0]["protected_copies"], 0)

    def test_fenced_code_is_not_prose(self):
        write(self.root, "a.md", "# A\n\n```\n%s\n```\n" % PARA)
        write(self.root, "b.md", "# B\n\n```\n%s\n```\n" % PARA)
        self.assertEqual(self.scan()["totals"]["repeated_paragraph_groups"], 0)

    def test_broken_file_link_and_heading_link(self):
        write(self.root, "a.md", "# A\n\nSee [b](b.md) and [c](b.md#nope) and [d](gone.md).\n")
        write(self.root, "b.md", "# B\n\n## Real heading\n\nText.\n")
        res = self.scan()
        why = sorted(r["why"] for r in res["broken_links"])
        self.assertEqual(why, ["file not found", "heading not found"])

    def test_good_heading_link_and_external_link_pass(self):
        write(self.root, "a.md", "# A\n\n[x](b.md#real-heading) [y](https://example.com/x) [z](#a)\n")
        write(self.root, "b.md", "# B\n\n## Real heading\n\nText.\n")
        self.assertEqual(self.scan()["totals"]["broken_links"], 0)

    def test_missing_backtick_path_but_not_a_cut_short_path(self):
        write(self.root, "a.md", "# A\n\nSee `docs/gone.md` and `wire/host.ts`.\n")
        write(self.root, "src/server/wire/host.ts", "export {}\n")
        res = self.scan()
        self.assertEqual([r["path"] for r in res["missing_paths"]], ["docs/gone.md"])

    def test_orphan_is_a_doc_that_nothing_names(self):
        write(self.root, "a.md", "# A\n\nSee [b](b.md).\n")
        write(self.root, "b.md", "# B\n\ntext\n")
        write(self.root, "c.md", "# C\n\ntext\n")
        self.assertEqual(self.scan()["orphans"], ["a.md", "c.md"])

    def test_a_path_in_code_or_config_saves_a_doc_from_orphan(self):
        write(self.root, "docs/c.md", "# C\n\ntext\n")
        write(self.root, "tool.json", '{"doc": "docs/c.md"}')
        self.assertEqual(self.scan(skip_orphan=["x.md"])["orphans"], [])

    def test_skip_orphan_glob(self):
        write(self.root, "catalogue/x.connect.md", "# X\n\ntext\n")
        self.assertEqual(self.scan(skip_orphan=["*.connect.md"])["orphans"], [])

    def test_overlap_finds_two_docs_that_share_a_long_text(self):
        write(self.root, "a.md", "# A\n\n%s\n" % PARA)
        write(self.root, "b.md", "# B\n\nIntro words here.\n\n%s tail\n" % PARA)
        res = self.scan(min_shared=10)
        self.assertEqual({res["overlaps"][0]["a"], res["overlaps"][0]["b"]}, {"a.md", "b.md"})

    def test_weak_spots(self):
        write(self.root, "a.md", "## Empty\n\n## Next\n\nTODO write this\n")
        res = self.scan()
        self.assertEqual(res["weak"]["no_title"], ["a.md"])
        self.assertEqual(len(res["weak"]["empty_sections"]), 1)
        self.assertEqual(res["weak"]["markers"][0]["marker"], "TODO")

    def test_a_parent_heading_with_only_children_is_not_empty(self):
        write(self.root, "a.md", "# A\n\n## Parent\n\n### Child\n\ntext\n")
        self.assertEqual(self.scan()["weak"]["empty_sections"], [])

    def test_scope_limits_the_scan(self):
        write(self.root, "docs/a.md", "# A\n\ntext\n")
        write(self.root, "other/b.md", "# B\n\ntext\n")
        self.assertEqual(self.scan(paths=["docs"])["totals"]["docs"], 1)

    def test_compare_prints_a_delta_table(self):
        write(self.root, "a.md", "# A\n\n%s\n" % PARA)
        write(self.root, "b.md", "# B\n\n%s\n" % PARA)
        before = self.scan()
        (Path(self.root) / "b.md").write_text("# B\n\nshort\n")
        out = ds.compare(before, self.scan())
        self.assertIn("| repeated-paragraph words | 40 | 0 | -40 |", out)

    def test_main_exit_codes(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(ds.main(["--root", self.root + "/nope"]), 2)
            self.assertEqual(ds.main(["--root", self.root]), 2)  # no docs
            write(self.root, "a.md", "# A\n\ntext\n")
            self.assertEqual(ds.main(["--root", self.root, "missing.md"]), 2)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ds.main(["--root", self.root, "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())["totals"]["docs"], 1)


if __name__ == "__main__":
    unittest.main()
