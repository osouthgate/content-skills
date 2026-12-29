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
        out, lost, worse = ds.compare(before, self.scan())
        self.assertIn("| repeated-paragraph words | 40 | 0 | -40 |", out)
        self.assertEqual((lost, worse), ([], []))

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

    # --- review fixes -------------------------------------------------------

    def test_marker_variants_all_protect(self):
        for marker in ("*(human — drafted by the agent; approved by Sam)*", "*(author: Sam, 2026-12-01)*", "*(Human)*"):
            write(self.root, "a.md", "# A\n\n## Z\n%s\n\nowner text here\n" % marker)
            self.assertEqual(self.scan()["totals"]["protected_blocks"], 1, marker)

    def test_agent_marker_does_not_protect(self):
        write(self.root, "a.md", "# A\n\n## Z\n*(agent derives, human confirms)*\n\ntext\n")
        self.assertEqual(self.scan()["totals"]["protected_blocks"], 0)

    def test_custom_protect_marker(self):
        write(self.root, "a.md", "# A\n\n## Z\n*(locked)*\n\ntext\n")
        self.assertEqual(self.scan(protect_marker=r"^locked$")["totals"]["protected_blocks"], 1)

    def test_a_sub_heading_stays_protected(self):
        write(self.root, "a.md", "# A\n\n## Zero\n*(human)*\n\nowner words\n\n### Detail\n\nmore owner words\n\n## Next\n\nopen words\n")
        res = self.scan()
        self.assertEqual(res["totals"]["protected_words"], 6)  # marker 1, owner words 2, more owner words 3; "open words" is outside
        self.assertEqual(res["totals"]["protected_blocks"], 1)

    def test_protection_ends_at_a_heading_of_the_same_level(self):
        write(self.root, "a.md", "# A\n\n## Zero\n*(human)*\n\nowner\n\n## Next\n\n%s\n" % PARA)
        write(self.root, "b.md", "# B\n\n%s\n" % PARA)
        self.assertEqual(self.scan()["repeated_paragraphs"][0]["protected_copies"], 0)

    def test_compare_fails_when_protected_text_changes_or_goes(self):
        write(self.root, "a.md", "# A\n\n## Z\n*(human)*\n\nowner words\n")
        before = self.scan()
        (Path(self.root) / "a.md").write_text("# A\n\n## Z\n*(human)*\n\nowner words changed\n")
        _, lost, _ = ds.compare(before, self.scan())
        self.assertEqual(len(lost), 1)
        (Path(self.root) / "a.md").unlink()
        write(self.root, "b.md", "# B\n\ntext\n")
        _, lost, _ = ds.compare(before, self.scan())
        self.assertEqual(len(lost), 1)

    def test_compare_passes_when_protected_text_is_unchanged(self):
        write(self.root, "a.md", "# A\n\n## Z\n*(human)*\n\nowner words\n\n## Y\n\n%s\n" % PARA)
        before = self.scan()
        (Path(self.root) / "a.md").write_text("# A\n\n## Z\n*(human)*\n\nowner words\n\n## Y\n\nshort\n")
        _, lost, _ = ds.compare(before, self.scan())
        self.assertEqual(lost, [])

    def test_compare_refuses_different_settings(self):
        write(self.root, "docs/a.md", "# A\n\ntext\n")
        write(self.root, "other/b.md", "# B\n\ntext\n")
        with self.assertRaises(ValueError):
            ds.compare(self.scan(), self.scan(paths=["docs"]))

    def test_compare_reports_a_measure_that_got_worse(self):
        write(self.root, "a.md", "# A\n\ntext\n")
        before = self.scan()
        write(self.root, "a.md", "# A\n\nSee [x](gone.md).\n")
        _, _, worse = ds.compare(before, self.scan())
        self.assertEqual(worse, ["broken links"])

    def test_main_compare_exit_codes(self):
        write(self.root, "a.md", "# A\n\n## Z\n*(human)*\n\nowner words\n")
        base = Path(self.root).parent / ("base-%d.json" % id(self))
        self.addCleanup(lambda: base.exists() and base.unlink())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ds.main(["--root", self.root, "--json"]), 0)
        base.write_text(out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ds.main(["--root", self.root, "--compare", str(base)]), 0)
            (Path(self.root) / "a.md").write_text("# A\n\n## Z\n*(human)*\n\nchanged\n")
            self.assertEqual(ds.main(["--root", self.root, "--compare", str(base)]), 3)
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ds.main(["--root", self.root, "--compare", str(base), "--exclude", "x.md"]), 2)

    def test_main_fail_on_worse_exit_code(self):
        write(self.root, "a.md", "# A\n\ntext\n")
        base = Path(self.root).parent / ("base2-%d.json" % id(self))
        self.addCleanup(lambda: base.exists() and base.unlink())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ds.main(["--root", self.root, "--json"])
        base.write_text(out.getvalue())
        write(self.root, "a.md", "# A\n\nSee [x](gone.md).\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ds.main(["--root", self.root, "--compare", str(base)]), 0)
            self.assertEqual(ds.main(["--root", self.root, "--compare", str(base), "--fail-on-worse"]), 4)

    def test_a_section_with_only_a_code_block_is_not_empty(self):
        write(self.root, "a.md", "# A\n\n## Run it\n\n```sh\nnpm install\n```\n\n## Next\n\ntext\n")
        self.assertEqual(self.scan()["weak"]["empty_sections"], [])

    def test_templates_and_comment_only_sections_are_not_empty(self):
        write(self.root, ".github/pull_request_template.md", "## Summary\n\n<!-- fill in -->\n\n## Tests\n")
        self.assertEqual(self.scan()["weak"]["empty_sections"], [])

    def test_protected_text_is_left_out_of_weak_spots(self):
        long_list = "\n".join("- item %s" % PARA for _ in range(8))
        write(self.root, "a.md", "# A\n\n## Z\n*(human)*\n\nTODO decide this\n\n%s\n" % long_list)
        res = self.scan(max_paragraph=100)
        self.assertEqual(res["weak"]["markers"], [])
        self.assertEqual(res["weak"]["long_blocks"], [])

    def test_a_long_list_is_marked_as_a_list(self):
        write(self.root, "a.md", "# A\n\n%s\n" % "\n".join("- item %s" % PARA for _ in range(8)))
        self.assertTrue(self.scan(max_paragraph=100)["weak"]["long_blocks"][0]["list"])

    def test_marker_words_need_the_right_case_and_not_code(self):
        write(self.root, "a.md", "# A\n\nThe status is todo here and `TODO` in code.\n\nTODO real one\n")
        self.assertEqual([m["line"] for m in self.scan()["weak"]["markers"]], [5])

    def test_dot_folder_paths_are_found(self):
        write(self.root, ".claude/cfg.json", "{}")
        write(self.root, "a.md", "# A\n\nSee `.claude/cfg.json`.\n")
        self.assertEqual(self.scan()["missing_paths"], [])

    def test_a_scoped_scan_counts_links_from_docs_outside_the_scope(self):
        write(self.root, "docs/a.md", "# A\n\ntext\n")
        write(self.root, "index.md", "# I\n\n[a](docs/a.md)\n")
        self.assertEqual(self.scan(paths=["docs"])["orphans"], [])

    def test_a_scoped_scan_does_not_report_broken_links_outside_the_scope(self):
        write(self.root, "docs/a.md", "# A\n\ntext\n")
        write(self.root, "other/b.md", "# B\n\n[x](gone.md)\n")
        self.assertEqual(self.scan(paths=["docs"])["broken_links"], [])

    def test_links_in_code_are_not_checked(self):
        write(self.root, "a.md", "# A\n\nInline `[x](gone.md)` here.\n\n    [y](gone2.md)\n\n```\n[z](gone3.md)\n```\n")
        self.assertEqual(self.scan()["totals"]["broken_links"], 0)

    def test_a_long_fence_holding_a_short_fence(self):
        write(self.root, "a.md", "# A\n\n````\n```\ninner\n```\n[z](gone.md)\n````\n\n[w](gone2.md)\n")
        res = self.scan()
        self.assertEqual([r["target"] for r in res["broken_links"]], ["gone2.md"])

    def test_link_forms(self):
        write(self.root, "my doc.md", "# D\n\ntext\n")
        write(self.root, "pic.png", "x")
        write(self.root, "a.md", "# A\n\n[a](my%20doc.md) [b](<my doc.md>) [c](pic.png) ![i](pic.png) [![badge](pic.png)](my%20doc.md)\n")
        self.assertEqual(self.scan()["totals"]["broken_links"], 0)

    def test_broken_image_and_linked_badge_target_are_reported(self):
        write(self.root, "a.md", "# A\n\n![i](gone.png) [![badge](gone2.png)](gone3.md)\n")
        self.assertEqual(sorted(r["target"] for r in self.scan()["broken_links"]), ["gone.png", "gone2.png", "gone3.md"])

    def test_reference_links_are_checked_and_count_as_inbound(self):
        write(self.root, "a.md", "# A\n\nSee [b][ref] and [c][ref2].\n\n[ref]: b.md\n[ref2]: gone.md\n")
        write(self.root, "b.md", "# B\n\ntext\n")
        res = self.scan()
        self.assertEqual([r["target"] for r in res["broken_links"]], ["gone.md"])
        self.assertNotIn("b.md", res["orphans"])

    def test_target_with_brackets_and_parentheses(self):
        write(self.root, "a (1).md", "# A\n\ntext\n")
        write(self.root, "b.md", "# B\n\n[x](a (1).md)\n[y](a%20(1).md)\n")
        self.assertEqual(self.scan()["totals"]["broken_links"], 0)

    def test_repeated_heading_and_html_anchor(self):
        write(self.root, "b.md", "# B\n\n## Notes\n\n## Notes\n\n<a id=\"here\"></a>\n")
        write(self.root, "a.md", "# A\n\n[1](b.md#notes) [2](b.md#notes-1) [3](b.md#here) [4](b.md#notes-2)\n")
        self.assertEqual([r["target"] for r in self.scan()["broken_links"]], ["b.md#notes-2"])

    def test_front_matter_is_not_markdown(self):
        write(self.root, "a.md", "---\n# a comment\nstatus: agreed\n---\n\n# Title\n\ntext\n")
        res = self.scan()
        self.assertEqual(res["weak"]["several_titles"], [])
        self.assertEqual(res["docs"][0]["status"], "agreed")
        self.assertEqual(res["docs"][0]["title"], "Title")

    def test_exclude_glob(self):
        write(self.root, "a.md", "# A\n\ntext\n")
        write(self.root, "gen/b.md", "# B\n\ntext\n")
        self.assertEqual(self.scan(exclude=["gen/*"])["totals"]["docs"], 1)

    def test_text_in_many_docs_is_template_text_not_a_cut(self):
        for n in range(4):
            write(self.root, "d%d.md" % n, "# D%d\n\n%s\n" % (n, PARA))
        res = self.scan(template_docs=3)
        self.assertEqual(res["totals"]["template_paragraph_groups"], 1)
        self.assertEqual(res["totals"]["repeated_paragraph_words"], 0)
        self.assertTrue(res["repeated_paragraphs"][0]["template"])

    def test_batches_keep_a_big_doc_alone_and_an_overlap_pair_together(self):
        write(self.root, "big.md", "# Big\n\n%s\n" % " ".join(["w"] * 300))
        write(self.root, "a.md", "# A\n\n%s\n" % PARA)
        write(self.root, "b.md", "# B\n\nIntro words here.\n\n%s tail\n" % PARA)
        write(self.root, "c.md", "# C\n\nshort\n")
        res = self.scan(min_shared=10)
        batches = ds.make_batches(res["docs"], 150, solo=200, overlaps=res["overlaps"])
        flat = [b["docs"] for b in batches]
        self.assertIn(["big.md"], flat)
        self.assertTrue(any({"a.md", "b.md"} <= set(d) for d in flat))
        self.assertEqual(sorted(p for d in flat for p in d), ["a.md", "b.md", "big.md", "c.md"])

    def test_render_and_batches_run_from_the_command_line(self):
        write(self.root, "a.md", "# A\n\ntext [x](gone.md)\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ds.main(["--root", self.root]), 0)
            self.assertEqual(ds.main(["--root", self.root, "--batches", "1000"]), 0)
        self.assertIn("Broken links", out.getvalue())
        self.assertIn("`a.md:3` -> `gone.md` (file not found)", out.getvalue())
        self.assertIn("Batch 1 (", out.getvalue())

    def test_bad_protect_marker_is_refused(self):
        write(self.root, "a.md", "# A\n\ntext\n")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ds.main(["--root", self.root, "--protect-marker", "("]), 2)


    # --- second review ------------------------------------------------------

    def test_whole_protected_doc_has_a_hash_so_edit_and_delete_are_seen(self):
        write(self.root, "w.md", "# W\n\nowner text\n")
        before = self.scan(protect=["w.md"])
        self.assertEqual(before["totals"]["protected_blocks"], 1)
        (Path(self.root) / "w.md").write_text("# W\n\nowner text edited\n")
        self.assertEqual(len(ds.compare(before, self.scan(protect=["w.md"]))[1]), 1)
        (Path(self.root) / "w.md").unlink()
        write(self.root, "x.md", "# X\n\ntext\n")
        self.assertEqual(len(ds.compare(before, self.scan(protect=["w.md"]))[1]), 1)

    def test_deleting_one_of_two_identical_protected_blocks_is_seen(self):
        for name in ("a.md", "b.md"):
            write(self.root, name, "# T\n\n## Z\n*(human)*\n\nsame owner words\n")
        before = self.scan()
        (Path(self.root) / "b.md").unlink()
        self.assertEqual(len(ds.compare(before, self.scan())[1]), 1)

    def test_a_marker_inside_a_protected_section_does_not_drop_the_outer_block(self):
        write(self.root, "a.md", "# A\n\n## Z\n*(human)*\n\nouter words\n\n### Sub\n*(human)*\n\ninner words\n\n### Sub2\n\nmore inner\n")
        before = self.scan()
        self.assertEqual(before["totals"]["protected_blocks"], 1)
        (Path(self.root) / "a.md").write_text((Path(self.root) / "a.md").read_text().replace("more inner", "edited"))
        self.assertEqual(len(ds.compare(before, self.scan())[1]), 1)

    def test_an_appended_agent_note_does_not_change_the_hash(self):
        base = "# A\n\n## Z\n*(human)*\n\nowner words\n\nAgent notes (appended, numbered):\n1. first note\n"
        write(self.root, "a.md", base)
        before = self.scan()
        write(self.root, "a.md", base + "2. second note\n")
        after = self.scan()
        self.assertEqual(ds.compare(before, after)[1], [])
        write(self.root, "a.md", base.replace("owner words", "owner words changed"))
        self.assertEqual(len(ds.compare(before, self.scan())[1]), 1)

    def test_agent_notes_can_be_switched_off(self):
        write(self.root, "a.md", "# A\n\n## Z\n*(human)*\n\nowner words\n\nAgent notes:\n1. note\n")
        before = self.scan(agent_notes="")
        write(self.root, "a.md", "# A\n\n## Z\n*(human)*\n\nowner words\n\nAgent notes:\n1. note\n2. more\n")
        self.assertEqual(len(ds.compare(before, self.scan(agent_notes=""))[1]), 1)

    def lost(self, before, **kw):
        return [(b["change"], b["file"]) for b in ds.compare(before, self.scan(), **kw)[1]]

    def test_a_protected_heading_and_a_hard_line_break_are_part_of_the_text(self):
        base = "# A\n\n## Mandatory\n*(human)*\n\nfirst line  \nsecond line\n\n## Open\n\nopen text\n"
        write(self.root, "a.md", base)
        before = self.scan()
        for old, new in (("Mandatory", "Optional"), ("## Mandatory", "### Mandatory"), ("line  \n", "line\n")):
            write(self.root, "a.md", base.replace(old, new))
            self.assertEqual(self.lost(before), [("changed", "a.md")], old)
        write(self.root, "a.md", base.replace("open text", "new open text").replace("# A", "# B", 1))
        self.assertEqual(self.lost(before), [])

    def test_a_protected_section_that_moves_to_another_doc_is_reported_as_moved(self):
        block = "## Z\n*(human)*\n\nowner words\n"
        write(self.root, "a.md", "# A\n\n%s" % block)
        write(self.root, "b.md", "# B\n\ntext\n")
        before = self.scan()
        write(self.root, "a.md", "# A\n\ntext\n")
        write(self.root, "b.md", "# B\n\n%s" % block)
        text, lost, _ = ds.compare(before, self.scan())
        self.assertEqual([(b["change"], b["file"], b["to"]) for b in lost], [("moved", "a.md", "b.md")])
        self.assertIn("`a.md:3` moved to `b.md:3`", text)

    def test_an_identical_block_that_was_already_elsewhere_is_not_a_move(self):
        block = "## Z\n*(human)*\n\nowner words\n"
        write(self.root, "a.md", "# A\n\n%s" % block)
        write(self.root, "b.md", "# B\n\n%s" % block)
        before = self.scan()
        write(self.root, "a.md", "# A\n\ntext\n")
        self.assertEqual(self.lost(before), [("changed", "a.md")])

    def test_an_approval_covers_one_exact_change(self):
        base = "# A\n\n## Z\n*(human)*\n\nowner words\n"
        write(self.root, "a.md", base)
        before = self.scan()
        write(self.root, "a.md", base.replace("owner words", "agreed words"))
        key = ds.compare(before, self.scan())[1][0]["key"]
        self.assertEqual(self.lost(before, approved=[key]), [])
        write(self.root, "a.md", base.replace("owner words", "agreed words and more"))
        with self.assertRaisesRegex(ValueError, "matches no change"):
            ds.compare(before, self.scan(), approved=[key])

    def test_an_approved_move_passes_from_the_command_line_and_another_target_does_not(self):
        block = "## Z\n*(human)*\n\nowner words\n"
        write(self.root, "a.md", "# A\n\n%s" % block)
        base = Path(self.root) / "base.json"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ds.main(["--root", self.root, "--json"])
        base.write_text(out.getvalue())

        def run(*extra):
            with contextlib.redirect_stdout(io.StringIO()) as text, contextlib.redirect_stderr(io.StringIO()):
                return ds.main(["--root", self.root, "--compare", str(base), *extra]), text.getvalue()

        write(self.root, "a.md", "# A\n\ntext\n")
        write(self.root, "b.md", "# B\n\n%s" % block)
        code, text = run()
        self.assertEqual(code, 3)
        key = text.split("--approve ")[1].split("`")[0]
        self.assertEqual(run("--approve", key)[0], 0)
        (Path(self.root) / "b.md").rename(Path(self.root) / "c.md")
        self.assertEqual(run("--approve", key)[0], 2)
        self.assertEqual(run()[0], 3)

    def test_a_baseline_from_an_older_scanner_is_refused(self):
        write(self.root, "a.md", "# A\n\n## Z\n*(human)*\n\nowner words\n")
        before = self.scan()
        del before["settings"]["protected_hash"]
        with self.assertRaisesRegex(ValueError, "protected_hash"):
            ds.compare(before, self.scan())

    def test_footnotes_and_links_in_html_comments_are_not_links(self):
        write(self.root, "a.md", "# A\n\nText[^1] and <!-- [x](gone.md) --> more.\n\n<!--\n[y](gone2.md)\n-->\n\n[^1]: footnote text\n")
        self.assertEqual(self.scan()["totals"]["broken_links"], 0)

    def test_compare_still_runs_when_every_doc_is_gone(self):
        write(self.root, "a.md", "# A\n\n## Z\n*(human)*\n\nowner words\n")
        base = Path(self.root).parent / ("base3-%d.json" % id(self))
        self.addCleanup(lambda: base.exists() and base.unlink())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ds.main(["--root", self.root, "--json"])
        base.write_text(out.getvalue())
        (Path(self.root) / "a.md").unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ds.main(["--root", self.root, "--compare", str(base)]), 3)

    def test_nothing_is_read_through_a_symlink(self):
        repo, outside = Path(self.root) / "repo", Path(self.root) / "outside"
        write(repo, "src/one.md", "# Fine\n\ntext\n")
        write(repo, "kept/one.md", "# Fine\n\ntext\n")
        write(outside, "one.md", "# canary\n\ntext\n")
        git = ["git", "-C", str(repo)]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        shutil.rmtree(repo / "src")
        (repo / "src").symlink_to(outside, target_is_directory=True)
        for with_git in (True, False):
            if not with_git:
                shutil.rmtree(repo / ".git")
            res = ds.scan(str(repo), [])
            self.assertNotIn("canary", json.dumps(res))
            self.assertEqual(res["totals"]["docs"], 1)
            self.assertTrue(res["not_scanned"][0].startswith("src"), res["not_scanned"])
            self.assertIn("Not scanned", ds.render(res, 10, 6000))
        for path in ("src", "src/one.md", str(outside), "../outside"):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(ds.main(["--root", str(repo), path]), 2, path)
            self.assertNotIn("canary", err.getvalue())

    def test_a_file_swapped_for_a_symlink_after_the_listing_is_not_read(self):
        write(self.root, "repo/one.md", "# Fine\n\ntext\n")
        write(self.root, "outside/one.md", "# canary\n\ntext\n")
        repo = Path(self.root) / "repo"
        (repo / "one.md").unlink()
        (repo / "one.md").symlink_to(Path(self.root) / "outside/one.md")
        with self.assertRaises(OSError):
            ds.read_inside(str(repo), "one.md")
        with self.assertRaises(OSError):
            ds.read_inside(str(repo), "../outside/one.md")

    def test_a_git_folder_in_the_environment_does_not_change_the_selection(self):
        repo, other = Path(self.root) / "repo", Path(self.root) / "other"
        for folder in (repo, other):
            write(folder, "a/one.md", "# Fine\n\ntext\n")
            subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
        write(repo, ".gitignore", "a/\n")
        write(repo, "one.md", "# Fine\n\ntext\n")
        subprocess.run(["git", "-C", str(other), "add", "-A"], check=True)
        with patch.dict(os.environ, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(repo)}):
            res = ds.scan(str(repo), [])
        self.assertEqual(res["totals"]["docs"], 1)


if __name__ == "__main__":
    unittest.main()
