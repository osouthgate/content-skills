"""Agent courier file maker and checker (work-with-grokbot/scripts/courier.py)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COURIER = ROOT / "work-with-grokbot" / "skills" / "work-with-grokbot" / "scripts" / "courier.py"


def run(*args, stdin=None):
    return subprocess.run(
        [sys.executable, str(COURIER), *args],
        input=stdin, text=True, capture_output=True, check=False,
    )


class CourierTest(unittest.TestCase):
    def make(self, *args):
        out = run(*args)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def check(self, made):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / Path(made["path"]).parent.name
            folder.mkdir()
            f = folder / Path(made["path"]).name
            f.write_text(made["content"], encoding="utf-8")
            return run("check", str(f))

    def put(self, tmp, folder, name, content):
        d = Path(tmp) / folder
        d.mkdir(exist_ok=True)
        f = d / name
        f.write_text(content, encoding="utf-8")
        return f

    def test_ask_round_trip_and_name(self):
        made = self.make("new-ask", "--from", "claude", "--to", "grok", "--ask", "Check staging", "--links", "PR 12")
        self.assertRegex(made["path"], r"^inbox/\d{8}T\d{6}-[0-9a-f]{4}--to-grok\.md$")
        self.assertIn("to: grok", made["content"])
        self.assertEqual(self.check(made).returncode, 0)

    def test_claim_and_result_check(self):
        ask = self.make("new-ask", "--from", "claude", "--to", "any", "--ask", "x")
        claim = self.make("new-claim", "--id", ask["id"], "--by", "codex")
        self.assertEqual(claim["path"], f"claims/{ask['id']}.md")
        self.assertEqual(self.check(claim).returncode, 0)
        res = self.make("new-result", "--id", ask["id"], "--from", "codex", "--status", "needs_user", "--result", "Need a login")
        self.assertEqual(res["path"], f"results/{ask['id']}.md")
        self.assertEqual(self.check(res).returncode, 0)

    def test_bad_status_is_refused(self):
        out = run("new-result", "--id", "20261207T170300-ab12", "--from", "grok", "--status", "ok", "--result", "x")
        self.assertNotEqual(out.returncode, 0)

    def test_secret_and_email_are_refused(self):
        token = "ghp_" + "a" * 30
        out = run("new-ask", "--from", "claude", "--to", "grok", "--ask", f"use {token}")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("secret", out.stderr)
        out = run("new-ask", "--from", "claude", "--to", "grok", "--ask", "mail jo@example.org")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("email", out.stderr)

    def test_check_fails_when_name_and_id_differ(self):
        made = self.make("new-ask", "--from", "claude", "--to", "grok", "--ask", "x")
        with tempfile.TemporaryDirectory() as tmp:
            f = self.put(tmp, "inbox", "20260101T000000-0000--to-grok.md", made["content"])
            self.assertNotEqual(run("check", str(f)).returncode, 0)

    def test_default_expiry_and_flag_validation(self):
        made = self.make("new-ask", "--from", "claude", "--to", "grok", "--ask", "x")
        self.assertIn("expires: ", made["content"])
        bad = run("new-ask", "--from", "claude", "--to", "grok", "--ask", "x", "--expires", "tomorrow\nto: evil")
        self.assertNotEqual(bad.returncode, 0)
        bad = run("new-ask", "--from", "claude", "--to", "grok", "--ask", "x", "--retry-of", "abc\nto: evil")
        self.assertNotEqual(bad.returncode, 0)

    def test_check_fails_when_to_and_name_differ(self):
        made = self.make("new-ask", "--from", "claude", "--to", "grok", "--ask", "x")
        with tempfile.TemporaryDirectory() as tmp:
            f = self.put(tmp, "inbox", f"{made['id']}--to-codex.md", made["content"])
            self.assertNotEqual(run("check", str(f)).returncode, 0)

    def test_area_suffix_matches_the_bare_agent(self):
        made = self.make("new-ask", "--from", "grok", "--to", "claude", "--ask", "x")
        self.assertIn("to: claude\n", made["content"])
        self.assertTrue(made["path"].endswith("--to-claude.md"))
        with tempfile.TemporaryDirectory() as tmp:
            ok = self.put(tmp, "inbox", f"{made['id']}--to-claude-cleardeck.md", made["content"])
            checked = run("check", str(ok))
            self.assertEqual(checked.returncode, 0, checked.stderr)
            hyphens = self.put(tmp, "inbox", f"{made['id']}--to-claude-my-app.md", made["content"])
            checked = run("check", str(hyphens))
            self.assertEqual(checked.returncode, 0, checked.stderr)
            other = self.put(tmp, "inbox", f"{made['id']}--to-codex-cleardeck.md", made["content"])
            self.assertNotEqual(run("check", str(other)).returncode, 0)
            broken = self.put(tmp, "inbox", f"{made['id']}--to-claude-.md", made["content"])
            self.assertNotEqual(run("check", str(broken)).returncode, 0)

    def test_git_scp_remote_is_not_an_email_but_real_addresses_are(self):
        ok = run("new-ask", "--from", "claude", "--to", "grok", "--ask", "x",
                 "--links", "git@github.com:osouthgate/content-skills.git")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        for text in ("mail jo@example.org", "mail git@example.org now", "git@example.org: hello"):
            bad = run("new-ask", "--from", "claude", "--to", "grok", "--ask", text)
            self.assertNotEqual(bad.returncode, 0, text)
            self.assertIn("email", bad.stderr)

    def test_claudey_is_an_alias_for_grok_and_unknown_agents_are_refused(self):
        made = self.make("new-ask", "--from", "claude", "--to", "claudey", "--ask", "x")
        self.assertTrue(made["path"].endswith("--to-grok.md"))
        self.assertIn("to: grok", made["content"])
        bad = run("new-ask", "--from", "claude", "--to", "mystery", "--ask", "x")
        self.assertNotEqual(bad.returncode, 0)
        out = run("mine", "--me", "claudey", stdin="20261207T170300-aaaa--to-grok.md")
        self.assertEqual(out.stdout.split(), ["20261207T170300-aaaa--to-grok.md"])

    def test_claudey_alias_also_covers_by_and_from_with_a_suffix(self):
        ask = self.make("new-ask", "--from", "claudey", "--to", "any", "--ask", "x")
        self.assertIn("from: grok\n", ask["content"])
        claim = self.make("new-claim", "--id", ask["id"], "--by", "claudey-a1b2")
        self.assertIn("by: grok-a1b2\n", claim["content"])
        res = self.make("new-result", "--id", ask["id"], "--from", "claudey-a1b2", "--status", "done", "--result", "ok")
        self.assertIn("from: grok-a1b2\n", res["content"])
        with tempfile.TemporaryDirectory() as tmp:
            c = self.put(tmp, "claims", Path(claim["path"]).name, claim["content"])
            r = self.put(tmp, "results", Path(res["path"]).name, res["content"])
            self.assertEqual(run("accept", "--claim", str(c), "--result", str(r)).returncode, 0)

    def test_urls_with_a_user_part_are_not_emails(self):
        for link in ("ssh://git@github.com/osouthgate/content-skills.git",
                     "ssh://git@github.com:22/osouthgate/content-skills.git",
                     "https://user@example.org/path"):
            ok = run("new-ask", "--from", "claude", "--to", "grok", "--ask", "x", "--links", link)
            self.assertEqual(ok.returncode, 0, f"{link}: {ok.stderr}")
        bad = run("new-ask", "--from", "claude", "--to", "grok", "--ask", "mail ssh://x and jo@example.org")
        self.assertNotEqual(bad.returncode, 0)

    def test_naive_expiry_is_refused_and_offset_is_kept(self):
        bad = run("new-ask", "--from", "claude", "--to", "grok", "--ask", "x", "--expires", "2026-12-08T17:00:00")
        self.assertNotEqual(bad.returncode, 0)
        ok = self.make("new-ask", "--from", "claude", "--to", "grok", "--ask", "x", "--expires", "2026-12-08T17:00:00+00:00")
        self.assertIn("expires: 2026-12-08T17:00:00+00:00", ok["content"])

    def test_check_rejects_weak_hand_written_asks(self):
        base = ("---\nid: 20261207T170300-ab12\nfrom: {frm}\nto: grok\ncreated: 2026-12-07T17:03:00+00:00\n{exp}---\n"
                "\n## Ask\n\nx\n\n## Links\n\nNone\n")
        name = "20261207T170300-ab12--to-grok.md"
        cases = {
            "no expires": base.format(frm="claude", exp=""),
            "expires soon": base.format(frm="claude", exp="expires: soon\n"),
            "naive expires": base.format(frm="claude", exp="expires: 2026-12-08T17:00:00\n"),
            "from Claude": base.format(frm="Claude", exp="expires: 2026-12-08T17:00:00+00:00\n"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for label, text in cases.items():
                f = self.put(tmp, "inbox", name, text)
                self.assertNotEqual(run("check", str(f)).returncode, 0, label)
            good = self.put(tmp, "inbox", name, base.format(frm="claude", exp="expires: 2026-12-08T17:00:00+00:00\n"))
            self.assertEqual(run("check", str(good)).returncode, 0)

    def test_kind_comes_from_the_folder_not_from_the_fields(self):
        res = ("---\nid: 20261207T170300-ab12\nfrom: grok\nstatus: done\nto: claude\nfinished_at: 2026-12-07T17:05:00+00:00\n---\n"
               "\n## Result\n\nok\n\n## Links\n\nNone\n")
        with tempfile.TemporaryDirectory() as tmp:
            f = self.put(tmp, "results", "20261207T170300-ab12.md", res)
            self.assertEqual(run("check", str(f)).returncode, 0)  # read as a result, not an ask
            loose = Path(tmp) / "20261207T170300-ab12.md"
            loose.write_text(res, encoding="utf-8")
            self.assertNotEqual(run("check", str(loose)).returncode, 0)  # unknown kind

    def test_accept_needs_result_from_equal_to_claim_by_with_suffix(self):
        ask = self.make("new-ask", "--from", "claude", "--to", "any", "--ask", "x")
        for by, frm, want_ok in (("grok-a1b2", "grok-a1b2", True), ("grok-a1b2", "grok", False), ("grok", "grok", True)):
            claim = self.make("new-claim", "--id", ask["id"], "--by", by)
            res = self.make("new-result", "--id", ask["id"], "--from", frm, "--status", "done", "--result", "ok")
            with tempfile.TemporaryDirectory() as tmp:
                c = self.put(tmp, "claims", Path(claim["path"]).name, claim["content"])
                r = self.put(tmp, "results", Path(res["path"]).name, res["content"])
                got = run("accept", "--claim", str(c), "--result", str(r))
                self.assertEqual(got.returncode == 0, want_ok, f"{by} / {frm}: {got.stderr}")

    def test_mine_keeps_only_my_asks_and_any(self):
        names = "\n".join([
            "20261207T170300-aaaa--to-grok.md",
            "20261207T170301-bbbb--to-codex.md",
            "20261207T170302-cccc--to-any.md",
            "notes.md",
        ])
        out = run("mine", "--me", "grok", stdin=names)
        self.assertEqual(out.stdout.split(), ["20261207T170300-aaaa--to-grok.md", "20261207T170302-cccc--to-any.md"])


if __name__ == "__main__":
    unittest.main()
