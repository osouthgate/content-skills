"""handoff-to-agent: handoff files are private and unique, and the launch names the file that was written."""
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "handoff-to-agent" / "skills" / "handoff-to-agent" / "scripts"
# Runs write_handoff.py with umask 022 and a clock that stands still, so every run is in the same second.
FROZEN = """
import datetime, os, runpy, sys
os.umask(0o022)
class Fixed(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 2, 3, 4, 5, tzinfo=tz)
datetime.datetime = Fixed
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""

# Runs write_handoff.py as user "me" with a group "me", which each test then changes.
OWN_GROUP = """
import errno, grp, os, pwd, runpy, sys
uid, gid, members = os.geteuid(), os.getegid(), []
users = [pwd.struct_passwd(("me", "x", uid, gid, "", "/", "sh"))]
other = pwd.struct_passwd(("other", "x", uid + 1, gid, "", "/", "sh"))
pwd.getpwuid, pwd.getpwall = lambda _: users[0], lambda: users
grp.getgrgid = lambda _: grp.struct_group(("me", "x", gid, members))
def broken(*_, **__):
    raise OSError(errno.EIO, "broken")
{change}
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
# Runs a command as a user that is not root, where root is not mapped and /mnt belongs to that user.
SANDBOX = ["unshare", "-Urm", "sh", "-c", 'mount -t tmpfs -o mode=755 tmpfs /mnt && exec unshare -U --map-user=12345 "$@"', "-"]


@unittest.skipIf(os.name == "nt", "POSIX file modes")
class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o022))  # each test sets the folder modes that it needs
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.root = self.home / ".local/share/handoffs"
        self.env = {**os.environ, "HOME": str(self.home)}

    def repo(self, parent):
        folder = self.tmp / parent / "app"
        folder.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(folder)], check=True)
        return folder

    def start(self, repo, marker, **more):
        payload = self.tmp / f"{marker}.json"
        payload.write_text(json.dumps({"summary": marker, "first_move": f"Start {marker}.", **more}))
        return subprocess.Popen(
            [sys.executable, "-c", FROZEN, str(SCRIPTS / "write_handoff.py"), "--target", "codex",
             "--cwd", str(repo), "--payload", str(payload)],
            env=self.env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def finish(self, process):
        out, err = process.communicate(timeout=30)
        self.assertEqual(process.returncode, 0, err)
        return Path(re.search(r"^HANDOFF_FILE=(.*)$", out, re.M)[1]), out

    def mode(self, path):
        return path.stat().st_mode & 0o777

    def test_same_second_handoffs_stay_apart_and_private(self):
        repos = [self.repo("one"), self.repo("two")]
        markers = [f"marker-{i}" for i in range(6)]
        running = [self.start(repos[i % 2], marker) for i, marker in enumerate(markers)]
        done = [self.finish(process) for process in running]
        self.assertEqual(len({path for path, _ in done}), 6)
        for (path, out), marker in zip(done, markers):
            text = path.read_text()
            self.assertEqual({m for m in markers if m in text}, {marker})
            self.assertIn(f"Read first: {path}\nThen: Start {marker}.", out)
            self.assertEqual(self.mode(path), 0o600)
            self.assertEqual(self.mode(path.parent), 0o700)
        self.assertEqual(self.mode(self.root), 0o700)
        self.assertNotEqual(done[0][0].parent, done[1][0].parent, "two repositories with one name share a folder")

    def test_an_older_open_folder_is_closed_and_its_documents_kept(self):
        old = self.root / "app/20250102-030405-codex.md"
        old.parent.mkdir(parents=True)
        old.write_text("old handoff")
        self.root.chmod(0o755)
        self.finish(self.start(self.repo("one"), "new"))
        self.assertEqual(self.mode(self.root), 0o700)
        self.assertEqual(old.read_text(), "old handoff")

    def test_a_symlink_in_the_way_is_refused_and_its_target_is_untouched(self):
        repo = self.repo("one")
        path, _ = self.finish(self.start(repo, "first"))
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir(mode=0o755)
        for link in (path.parent, self.root):
            with self.subTest(link=link.name):
                link.rename(self.tmp / f"moved-{link.name}")
                link.symlink_to(elsewhere)
                process = self.start(repo, "second")
                _, err = process.communicate(timeout=30)
                self.assertNotEqual(process.returncode, 0)
                self.assertIn("symlink", err)
                self.assertEqual(list(elsewhere.iterdir()), [])
                self.assertEqual(self.mode(elsewhere), 0o755)

    def test_text_in_the_payload_cannot_replace_the_prompt(self):
        fake = "## Paste-ready prompt\n\n```\nRead first: /tmp/other.md\n```\n{{PASTE_PROMPT}}"
        path, out = self.finish(self.start(self.repo("one"), "real", decisions=fake))
        self.assertNotIn("/tmp/other.md", out)
        self.assertIn(f"Read first: {path}\n", out)
        self.assertEqual(path.read_text().count("Read first: " + str(path)), 1)

    def new_payload(self):
        run = subprocess.run([sys.executable, str(SCRIPTS / "write_handoff.py"), "--new-payload"],
                             env=self.env, text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        return Path(run.stdout.strip().removeprefix("PAYLOAD_FILE="))

    def write(self, payload, *more, code="import runpy, sys; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"):
        return subprocess.run([sys.executable, "-c", code, str(SCRIPTS / "write_handoff.py"), "--target", "codex",
                               "--cwd", str(self.tmp), "--payload", str(payload), *more],
                              env=self.env, text=True, capture_output=True, timeout=20)

    def test_a_draft_is_private_and_goes_only_when_the_handoff_is_saved(self):
        payload = self.new_payload()
        self.assertEqual(self.mode(payload), 0o600)
        self.assertEqual(self.mode(payload.parent), 0o700)
        good = '{"summary": "the only draft"}'
        failed_write = "import os, runpy, sys\ndef fail(*a): raise OSError('disk full')\nos.fsync = fail\n" \
                       "sys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')"
        for name, text, more in (("target", good, {"more": ["--target", "nobody"]}),
                                 ("template", good, {"more": ["--template", str(self.tmp / "none.md")]}),
                                 ("json", "{broken", {}), ("shape", "[1]", {}), ("write", good, {"code": failed_write})):
            with self.subTest(name):
                payload.write_text(text)
                run = self.write(payload, *more.pop("more", []), **more)
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(payload.read_text(), text)
                self.assertIn(str(payload), run.stderr)
                for file in self.root.glob("*/*.md"):
                    self.assertIn(str(file), run.stderr, "an unfinished file must be named")
        payload.write_text(good)
        run = self.write(payload)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertFalse(payload.exists())
        self.assertIn("the only draft", Path(re.search(r"^HANDOFF_FILE=(.*)$", run.stdout, re.M)[1]).read_text())

    def test_only_the_draft_that_was_read_is_removed(self):
        payload = self.new_payload()
        payload.write_text('{"summary": "read"}')
        swap = "import os, runpy, sys\nreal = os.fsync\ndef swap(fd):\n    real(fd)\n    p = sys.argv[sys.argv.index('--payload') + 1]\n" \
               "    open(p + '.new', 'w').write('newer draft'); os.replace(p + '.new', p)\nos.fsync = swap\n" \
               "sys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')"
        self.assertEqual(self.write(payload, code=swap).returncode, 0)
        self.assertEqual(payload.read_text(), "newer draft")
        # A new draft that is saved at the very moment of the removal.
        payload.write_text('{"summary": "read"}')
        late = "import os, pathlib, runpy, sys\nreal = pathlib.Path.unlink\ndef swap(self, *a, **k):\n    p = sys.argv[sys.argv.index('--payload') + 1]\n" \
               "    open(p + '.new', 'w').write('later draft'); os.replace(p + '.new', p)\n    real(self, *a, **k)\npathlib.Path.unlink = swap\n" \
               "sys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')"
        self.assertEqual(self.write(payload, code=late).returncode, 0)
        self.assertEqual(payload.read_text(), "later draft")
        self.assertEqual(list(payload.parent.iterdir()), [payload])
        mine = self.tmp / "mine.json"
        mine.write_text('{"summary": "ok"}')
        self.assertEqual(self.write(mine).returncode, 0)
        self.assertTrue(mine.exists(), "a payload file that the script did not make is not its to delete")

    def test_a_draft_that_changes_in_place_is_never_lost(self):
        # Another program writes into the same file, with the same size and time: during the read, or after it.
        change = "import io, os, runpy, sys\np = sys.argv[sys.argv.index('--payload') + 1]\ndef change():\n    old = os.stat(p)\n" \
                 "    open(p, 'w').write('{\"summary\": \"new!\"}')\n    os.utime(p, ns=(old.st_atime_ns, old.st_mtime_ns))\n"
        during = "class Changed(io.BufferedReader):\n    def read(self, *a):\n        data = super().read(*a)\n        change()\n        return data\n" \
                 "real = os.fdopen\nos.fdopen = lambda fd, mode: Changed(io.FileIO(fd)) if mode == 'rb' else real(fd, mode)\n"
        after = "real = os.fsync\ndef sync(fd):\n    real(fd)\n    change()\nos.fsync = sync\n"
        run_it = "sys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')"
        for moment, hook, saved in (("during the read", during, False), ("after the read", after, True)):
            with self.subTest(moment):
                payload = self.new_payload()
                payload.write_text('{"summary": "old!"}')
                run = self.write(payload, code=change + hook + run_it)
                self.assertEqual(run.returncode == 0, saved, run.stderr)
                self.assertEqual("HANDOFF_FILE=" in run.stdout, saved)
                self.assertNotIn("Traceback", run.stderr)
                self.assertIn("changed", run.stderr)
                self.assertEqual(payload.read_text(), '{"summary": "new!"}')

    def snapshot(self, *folders):
        """Every path in these folders, with its mode, owner and group."""
        return {path: (info.st_mode, info.st_uid, info.st_gid)
                for folder in folders for path in (folder, *folder.rglob("*")) for info in [path.lstat()]}

    def assert_refused(self, *watched, says, code=None):
        """Neither command writes or changes anything in these folders, and both name the cause."""
        payload = self.tmp / "refused.json"
        payload.write_text('{"summary": "private text"}')
        before = self.snapshot(*watched)
        for command in (["--new-payload"], ["--target", "codex", "--cwd", str(self.tmp), "--payload", str(payload)]):
            run = subprocess.run([sys.executable, *(["-c", code] if code else []), str(SCRIPTS / "write_handoff.py"), *command],
                                 env=self.env, text=True, capture_output=True)
            self.assertNotEqual(run.returncode, 0, f"{command[0]} was not refused")
            self.assertIn(says, run.stderr)
            self.assertNotIn("Traceback", run.stderr)
            self.assertEqual(self.snapshot(*watched), before)

    def test_a_link_in_a_parent_folder_is_refused_and_nothing_is_made_outside(self):
        outside = self.tmp / "outside"
        outside.mkdir(mode=0o755)
        for name in (".local/share", ".local"):
            with self.subTest(name):
                home = self.tmp / f"home-{Path(name).name}"
                link = home / name
                link.parent.mkdir(parents=True)
                link.symlink_to(outside)
                self.env["HOME"] = str(home)
                self.assert_refused(home, outside, says=f"{link} is a symlink")

    def test_a_parent_that_others_can_write_is_refused_and_keeps_its_mode(self):
        self.root.parent.mkdir(parents=True)
        for folder in (self.root.parent, self.home / ".local", self.home, self.tmp):
            with self.subTest(folder=folder.name):
                old = self.mode(folder)
                folder.chmod(0o777)
                self.assert_refused(self.home, says=f"Other users could write to {folder}")
                self.assertEqual(self.mode(folder), 0o777)
                folder.chmod(old)

    @unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() == 0, "only root can give a file to another user")
    def test_a_parent_or_a_home_link_of_another_user_is_refused(self):
        share = self.root.parent
        share.mkdir(parents=True)
        with self.subTest("owner"):
            for uid in (12345, 65534):  # 65534 is the overflow uid, which is not trusted where root is mapped
                os.chown(share, uid, -1)
                self.assert_refused(self.home, says=f"{share} belongs to another user")
            os.chown(share, 0, -1)
        with self.subTest("group"):
            os.chown(share, -1, 12345)
            share.chmod(0o775)
            self.assert_refused(self.home, says=f"Other users could write to {share}")
            share.chmod(0o755)
        with self.subTest("link"):
            link = self.tmp / "link"
            link.symlink_to(self.home)
            os.chown(link, 12345, -1, follow_symlinks=False)
            self.env["HOME"] = str(link)
            self.assert_refused(self.home, says=f"{link} belongs to another user")

    def test_a_trusted_home_still_works(self):
        """A linked home (macOS has /var -> private/var), and a sticky shared parent."""
        shared = self.tmp / "shared"
        shared.mkdir()
        shared.chmod(0o1777)
        self.home = self.home.rename(shared / "home")
        (self.tmp / "var").symlink_to("shared/../shared")
        self.env["HOME"] = str(self.tmp / "var/home")
        self.root = self.home / ".local/share/handoffs"
        self.root.parent.mkdir(parents=True)
        before = self.mode(self.root.parent)
        payload = self.new_payload()
        payload.write_text('{"summary": "trusted"}')
        run = self.write(payload)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertFalse(payload.exists())
        self.assertIn("trusted", next(self.root.glob("*/*.md")).read_text())
        self.assertEqual(self.mode(self.root), 0o700)
        self.assertEqual(self.mode(self.root.parent), before)

    def group_writable_share(self):
        share = self.root.parent
        share.mkdir(parents=True)
        os.chown(share, -1, os.getegid())
        share.chmod(0o775)  # the usual mode when the umask is 002
        return share

    def test_a_group_that_can_write_must_have_no_other_user(self):
        share = self.group_writable_share()
        for change in ("members.append('other')", "users.append(other)", "del os.getxattr", "os.getxattr = broken"):
            with self.subTest(change):
                if change == "del os.getxattr" and not hasattr(os, "getxattr"):
                    change = ""  # macOS is already such a system
                self.assert_refused(self.home, says=f"Other users could write to {share}", code=OWN_GROUP.format(change=change))
        if hasattr(os, "getxattr"):
            run = subprocess.run([sys.executable, "-c", OWN_GROUP.format(change="members.append('me')"),
                                  str(SCRIPTS / "write_handoff.py"), "--new-payload"], env=self.env, text=True, capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(self.mode(share), 0o775)

    @unittest.skipUnless(hasattr(os, "setxattr"), "needs POSIX ACLs")
    def test_an_acl_that_lets_another_user_write_is_refused(self):
        share = self.group_writable_share()
        # Tag, permissions and id: owner rwx, user 12345 rwx, group r-x, mask rwx, others r-x.
        entries = ((1, 7, -1), (2, 7, 12345), (4, 5, -1), (16, 7, -1), (32, 5, -1))
        acl = struct.pack("<I", 2) + b"".join(struct.pack("<HHi", *entry) for entry in entries)
        try:
            os.setxattr(share, "system.posix_acl_access", acl)
        except OSError as error:
            self.skipTest(f"no POSIX ACLs here: {error}")
        self.assertEqual(self.mode(share), 0o775)
        self.assert_refused(self.home, says=f"Other users could write to {share}", code=OWN_GROUP.format(change=""))

    def test_a_sandbox_that_does_not_map_root(self):
        """There, the folders of root show the overflow uid. /tmp does too, but all users can write to it."""
        user = {"user": 12345, "group": 12345, "extra_groups": []} if os.geteuid() == 0 else {}

        def run(*command, home="/"):
            return subprocess.run(command, cwd="/", env={**self.env, "HOME": home}, text=True, capture_output=True, **user)

        script = [sys.executable, "-c", (SCRIPTS / "write_handoff.py").read_text(), "--new-payload"]
        plain = ["unshare", "-U", "--map-current-user"]
        try:
            works = all(run(*prefix, sys.executable, "-c", "").returncode == 0 for prefix in (plain, SANDBOX))
        except FileNotFoundError:
            works = False
        if not works or Path("/tmp").stat().st_uid != 0:
            self.skipTest("no user namespaces here")
        good = run(*SANDBOX, *script, home="/mnt")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertIn("PAYLOAD_FILE=/mnt/.local/share/handoffs/", good.stdout)
        bad = run(*plain, *script, home="/tmp/none")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("/tmp belongs to another user", bad.stderr)

    def test_a_folder_swapped_after_the_check_gets_no_file(self):
        mine = self.tmp / "mine.json"
        mine.write_text('{"summary": "private text"}')
        path, _ = self.finish(self.start(self.tmp, "first"))
        self.new_payload()
        share, moved, outside = self.root.parent, self.home / "moved", self.tmp / "outside"
        for name in (path.parent.name, ".payloads"):
            (outside / "handoffs" / name).mkdir(parents=True)
        # The random name is made after the folder is checked and before the file is made.
        swap = f"import os, runpy, secrets, sys\nreal = secrets.token_hex\ndef swap(n):\n" \
               f"    if not os.path.exists({str(moved)!r}):\n" \
               f"        os.rename({str(share)!r}, {str(moved)!r}); os.symlink({str(outside)!r}, {str(share)!r})\n" \
               f"    return real(n)\nsecrets.token_hex = swap\n" \
               f"sys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')"
        for more in ([], ["--new-payload"]):
            with self.subTest(more):
                run = self.write(mine, *more, code=swap)
                self.assertTrue(share.is_symlink(), "the swap did not run")
                self.assertNotEqual(run.returncode, 0)
                self.assertNotIn("_FILE=", run.stdout, "a path that is not the file was printed")
                self.assertEqual([p for p in outside.rglob("*") if p.is_file()], [])
                share.unlink()
                moved.rename(share)

    def test_a_handoff_that_is_not_at_its_path_keeps_the_draft(self):
        path, _ = self.finish(self.start(self.tmp, "first"))
        folder, moved, text = path.parent, self.root / "moved", '{"summary": "the only draft"}'
        hook = "import os, runpy, secrets, sys\nreal = {name}\ndef change(arg):\n    result = real(arg)\n    {change}\n    return result\n" \
               "{name} = change\nsys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')"
        move = f"os.rename({str(folder)!r}, {str(moved)!r})"
        other = f"f = max(os.scandir({str(folder)!r}), key=lambda e: e.stat().st_mtime_ns).path; "
        for case, name, change in (
                ("moved", "secrets.token_hex", move),
                ("new folder", "secrets.token_hex", f"{move}; os.mkdir({str(folder)!r})"),
                ("link", "secrets.token_hex", f"{move}; os.symlink({str(moved)!r}, {str(folder)!r})"),
                ("replaced", "os.fsync", f"{other}open(f + '.new', 'w').write('not ours'); os.replace(f + '.new', f)"),
                ("copied", "os.fsync", f"{other}open(f + '.new', 'w').write(open(f).read()); os.replace(f + '.new', f)"),
                ("pipe", "os.fsync", f"{other}os.unlink(f); os.mkfifo(f)"),
                ("edited", "os.fsync", f"{other}open(f, 'a').write('canary')"),
                # Too large to read into memory, and it uses no disk space.
                ("edited, very large", "os.fsync", f"{other}open(f, 'a').write('canary'); os.truncate(f, 1 << 40)")):
            with self.subTest(case):
                payload = self.new_payload()
                payload.write_text(text)
                run = self.write(payload, code=hook.format(name=name, change=change))
                self.assertNotEqual(run.returncode, 0)
                self.assertNotIn("Traceback", run.stderr)
                self.assertNotIn("HANDOFF_FILE", run.stdout)
                self.assertEqual(payload.read_text(), text)
                self.assertIn(f"still in {payload}", run.stderr)
                if moved.exists():
                    folder.unlink() if folder.is_symlink() else folder.rmdir() if folder.exists() else None
                    moved.rename(folder)
                left = [file for file in folder.iterdir() if file != path]
                self.assertEqual(len(left), 1, "a file that changed or moved can be the work of another program, so it stays")
                self.assertIn(left[0].name, run.stderr)
                if case == "pipe":
                    self.assertTrue(left[0].is_fifo())
                else:
                    with left[0].open() as file:
                        start = file.read(5000)
                    self.assertIn({"replaced": "not ours", "edited": "canary", "edited, very large": "canary"}.get(case, "the only draft"), start)
                self.assertTrue(path.exists())
                self.assertEqual(self.write(payload).returncode, 0, "the same draft works when the folder is back")
                self.assertFalse(payload.exists())
                for file in folder.iterdir():
                    file.unlink() if file != path else None

    def test_a_pipe_or_a_very_large_payload_is_refused_and_stays(self):
        limit = 10 * 1024 * 1024
        for case, fill, reason in (("pipe", lambda f: (f.unlink(), os.mkfifo(f)), "not a normal file"),
                                   # Too large to read into memory, and it uses no disk space.
                                   ("sparse", lambda f: os.truncate(f, 1 << 40), "larger than"),
                                   ("one byte too large", lambda f: f.write_text(json.dumps({"x": "a" * (limit - 8)})), "larger than")):
            with self.subTest(case):
                payload = self.new_payload()
                fill(payload)
                before = payload.lstat()
                run = self.write(payload)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn(reason, run.stderr)
                self.assertNotIn("Traceback", run.stderr)
                self.assertNotIn("HANDOFF_FILE", run.stdout)
                self.assertEqual((payload.lstat().st_ino, payload.lstat().st_size), (before.st_ino, before.st_size))
        payload = self.new_payload()
        payload.write_text(json.dumps({"x": "a" * (limit - 9)}))
        self.assertEqual(payload.stat().st_size, limit)
        self.assertEqual(self.write(payload).returncode, 0, "a payload of exactly the limit works")

    def test_a_handoff_that_the_launch_would_refuse_is_not_written(self):
        payload = self.new_payload()
        # The payload is below the limit. The handoff has the template too, so it is above it.
        payload.write_text(json.dumps({"summary": "a" * (10 * 1024 * 1024 - 100)}))
        run = self.write(payload)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("The handoff is larger than", run.stderr)
        self.assertNotIn("Do not use", run.stderr)
        self.assertEqual(list(self.root.rglob("*.md")), [])
        self.assertTrue(payload.exists())

    def test_launch_sends_the_path_only_and_refuses_a_changed_file(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        log = self.tmp / "argv"
        for name in ("codex", "herdr-app"):
            tool = bin_dir / name
            tool.write_text(f'#!/bin/sh\n[ "$1" = do ] && printf "%s\\n" "$@" > "{log}"\necho "{{}}"\n')
            tool.chmod(0o755)
        path, out = self.finish(self.start(self.repo("one"), "secret-step"))
        digest = re.search(r"^HANDOFF_SHA256=(.*)$", out, re.M)[1]
        self.assertEqual(digest, hashlib.sha256(path.read_bytes()).hexdigest())
        env = {**self.env, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
        launch = [sys.executable, str(SCRIPTS / "spawn_target.py"), "--launch", "--target", "codex",
                  "--cwd", str(self.tmp), "--handoff-file", str(path), "--sha256", digest]
        run = subprocess.run(launch, env=env, text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        sent = log.read_text()
        self.assertIn(str(path), sent)
        self.assertNotIn("secret-step", sent)
        # The new agent reads the handoff with the command in its prompt, which can be much later than the launch.
        read = re.search(r"^python3 .*$", sent, re.M)[0]
        self.assertEqual(subprocess.run(read, shell=True, env=env, text=True, capture_output=True).stdout, path.read_text())
        path.write_text("changed after the launch")
        late = subprocess.run(read, shell=True, env=env, text=True, capture_output=True)
        self.assertNotEqual(late.returncode, 0)
        self.assertNotIn("changed after the launch", late.stdout + late.stderr)
        log.unlink()
        # The large file does not fit in memory, and it uses no disk space.
        for case, change, reason in (("very large", lambda: os.truncate(path, 1 << 40), "larger than"),
                                     ("pipe", lambda: (path.unlink(), os.mkfifo(path)), "not a normal file")):
            change()
            for command in (read, launch):
                with self.subTest(case, command=command):
                    run = subprocess.run(command, shell=command is read, env=env, text=True, capture_output=True, timeout=20)
                    self.assertNotEqual(run.returncode, 0)
                    self.assertIn(reason, run.stderr)
                    self.assertNotIn("Traceback", run.stderr)
        self.assertFalse(log.exists(), "nothing is launched for a file that changed")


if __name__ == "__main__":
    unittest.main()
