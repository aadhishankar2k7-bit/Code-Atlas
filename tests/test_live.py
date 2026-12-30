"""Exercise the actual read-only watcher, including a disposable Git worktree."""

import base64
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from atlas import live
from atlas.history import inspect_session


class WatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        self.root.mkdir()
        self.live = live.Sessions()
        self.session = self.live.register(self.root)

    def write(self, path, data):
        f = self.root / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data if isinstance(data, bytes) else data.encode())
        return f

    def poll(self, **kwargs):
        return self.live.read({**self.session, **kwargs})

    def test_native_picker_handles_missing_tk(self):
        for exc in (ImportError("Tk missing"), OSError("Tk library unavailable")):
            with self.subTest(error=exc):
                connection = Mock()
                with patch("builtins.__import__", side_effect=exc):
                    live.pick_folder(connection)
                connection.send.assert_called_once_with(None)
                connection.close.assert_called_once_with()

    def test_poll_unchanged_and_changes_only(self):
        original = self.write("source/a.py", "raise RuntimeError('do not execute')\n")
        for excluded in (
            ".git/ignored.ts",
            "venv/cache.rb",
            "site-packages/x.py",
            "node_modules/example/index.js",
            "public/site.min.js",
            "package-lock.json",
            ".env",
            "temporary.unknown",
        ):
            self.write(excluded, "ignored")
        self.write("nested/b.ts", "const n=42;")
        first = self.poll()
        self.assertEqual(first["git"]["head"], "")
        self.assertEqual([f["path"] for f in first["files"]], ["nested/b.ts", "source/a.py"])
        self.assertEqual(base64.b64decode(first["files"][-1]["bytes"]), original.read_bytes())
        self.write("node_modules/x/index.ts", "another skipped file")
        self.assertEqual(self.poll(stamp=first["stamp"]), {"unchanged": True})
        self.write("source/a.py", "x=3")
        second = self.poll(stamp=first["stamp"])
        self.assertNotEqual(first["stamp"], second["stamp"])
        self.assertEqual(base64.b64decode(second["files"][-1]["bytes"]), b"x=3")
        original.unlink()
        third = self.poll(stamp=second["stamp"])
        self.assertEqual([f["path"] for f in third["files"]], ["nested/b.ts"])
        self.write("added.rs", "fn main(){}")
        self.assertEqual(self.poll(stamp=third["stamp"])["files"][0]["path"], "added.rs")

    def test_only_selected_directory_and_token(self):
        self.write("visible.py", "x=1")
        self.write("../outside.py", "secret=42")
        response = self.poll(path="../outside.py", root=str(self.root.parent))
        self.assertEqual([f["path"] for f in response["files"]], ["visible.py"])
        key = self.session["token"]
        with self.assertRaises(ValueError):
            self.live.read({"token": key + "x"})
        second = self.live.register(self.root)
        self.assertNotEqual(key, second["token"])
        self.assertEqual(self.poll(close=True), {})
        with self.assertRaises(ValueError):
            self.poll()
        self.assertEqual(self.live.read(second)["name"], self.root.name)

    def test_editor_paths_are_local_and_encoded(self):
        self.write("has # sign.py", "pass")

        def uri(path):
            return inspect_session(self.live, {**self.session, "editor": path})["uri"]

        self.assertTrue(uri("has # sign.py").endswith("has%20%23%20sign.py"))
        for path in ("../outside.py", "unknown.py", "/tmp/code.py"):
            with self.assertRaises(ValueError):
                uri(path)

    def test_skips_links_outside_the_project(self):
        self.write("ok.py", "x=1")
        hidden = self.write("../private/hidden.py", "sensitive=1")
        try:
            (self.root / "file.py").symlink_to(hidden)
            (self.root / "external").symlink_to(hidden.parent, target_is_directory=True)
        except OSError:
            # Windows without the symlink privilege still runs coverage of
            # the link exclusion branch for both files and directories.
            self.write("file.py", "ignored")
            self.write("external/ignore.py", "ignored")
            with patch.object(
                live, "linked", side_effect=lambda p: p.name in ("external", "file.py")
            ):
                self.assertEqual(list(live.scan(self.root)), ["ok.py"])
        else:
            self.assertEqual(list(live.scan(self.root)), ["ok.py"])

    def test_size_and_count_limits_before_open(self):
        self.write("a.py", "012345")
        self.write("b.py", "012345")
        for key, limit in (("MAX_BYTES", 11), ("MAX_FILES", 1)):
            with (
                self.subTest(key=key),
                patch.object(live, key, limit),
                patch.object(Path, "open", side_effect=AssertionError),
                self.assertRaisesRegex(ValueError, "smaller folder"),
            ):
                self.poll()

    def test_missing_folder_returns_error_not_deletion(self):
        self.root.rmdir()
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.poll()

    def test_no_git_fallback_does_not_run_repo_programs(self):
        self.write("a.py", "x=1")
        self.write(".git/HEAD", "ref: refs/heads/main")
        self.write("git.exe", "cannot run")
        with (
            patch.object(os, "get_exec_path", return_value=[".", ""]),
            patch.object(subprocess, "run", side_effect=AssertionError),
        ):
            response = self.poll()
        self.assertEqual(response["git"], {"head": "unavailable", "changes": {}})
        self.assertEqual(len(response["files"]), 1)


@unittest.skipUnless(shutil.which("git"), "Git is optional for live source imports")
class GitWatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        self.live = live.Sessions()
        self.session = self.live.register(self.root)

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CEILING_DIRECTORIES=str(self.root.parent),
        )
        return subprocess.run(
            [
                live._git_binary(),
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "core.autocrlf=false",
                "-c",
                "core.hooksPath=" + os.devnull,
                *args,
            ],
            cwd=self.root,
            env=env,
            check=True,
            capture_output=True,
            timeout=12,
        ).stdout

    def commit(self, files):
        for path, content in files.items():
            source = self.root / path
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(content)
        self.git("add", "--all")
        self.git("commit", "-qm", "Local test baseline")

    def test_real_git_changes_and_refresh_against_head(self):
        self.commit(
            {
                "a file.py": b"x=1\ny=2\n",
                "folder/old.js": b"const x=1;\n",
                "unchanged.py": b"pass\n",
                ".gitignore": b"ignored.py\n",
            }
        )
        before = self.live.read(self.session)
        self.assertEqual(before["git"]["changes"], {})
        self.assertEqual(before["git"]["head"], self.git("rev-parse", "HEAD").decode().strip())
        (self.root / "a file.py").write_bytes(b"x=1\ny=3\n")
        (self.root / "unchanged.py").write_bytes(b"pass\r\n")
        (self.root / "folder/old.js").unlink()
        (self.root / "added.ts").write_bytes(b"export const a = 1;\n")
        (self.root / "ignored.py").write_bytes(b"x=1\n")
        self.git("add", "--", "added.ts")
        index = (self.root / ".git" / "index").read_bytes()
        poll = self.live.read({**self.session, "stamp": before["stamp"]})
        changes = poll["git"]["changes"]
        self.assertEqual(
            {key: c["kind"] for key, c in changes.items()},
            {"a file.py": "modified", "folder/old.js": "deleted", "added.ts": "added"},
        )
        self.assertEqual(changes["folder/old.js"]["before"], "const x=1;\n")
        changed = changes["a file.py"]
        self.assertIn("-y=2\n+y=3", changed["diff"])
        self.assertEqual(changed["ranges"], [[2, 2]])
        self.assertEqual((self.root / ".git" / "index").read_bytes(), index)
        self.assertEqual((self.root / "a file.py").read_bytes(), b"x=1\ny=3\n")
        self.git("commit", "-qm", "Record new file")
        # A commit alone changes the stamp, even if source bytes are identical.
        latest = self.live.read({**self.session, "stamp": poll["stamp"]})
        self.assertNotIn("added.ts", latest["git"]["changes"])

    def test_timeline_snapshots_preserve_worktree(self):
        self.commit({"a.py": b"x=1", "b.js": b"const value=42;"})
        self.git("branch", "snapshot")
        self.commit({"a.py": b"x=2"})
        (self.root / "a.py").write_bytes(b"x=3")
        index = (self.root / ".git" / "index").read_bytes()
        log = inspect_session(self.live, self.session)
        self.assertEqual(len(log["commits"]), 2)
        item = next(b for b in log["branches"] if b["title"] == "snapshot")
        self.assertEqual(item["oid"], log["commits"][1]["oid"])
        snap = inspect_session(self.live, {**self.session, "oid": item["oid"]})
        self.assertEqual(base64.b64decode(snap["files"][0]["bytes"]), b"x=1")
        self.assertEqual((self.root / "a.py").read_bytes(), b"x=3")
        self.assertEqual((self.root / ".git" / "index").read_bytes(), index)
        for oid in ["HEAD", "--help", "9" * 40]:
            with self.assertRaises(ValueError):
                inspect_session(self.live, {**self.session, "oid": oid})

    def test_scriptless_diff_tracks_end_of_file_and_encodings(self):
        self.commit({"a.py": b"x=1\n", "b.ts": "let \u03b1=1;".encode("utf16")})
        (self.root / "a.py").write_bytes(b"x=1")
        (self.root / "b.ts").write_bytes("let \u03b1=2;".encode("utf16"))
        changes = self.live.read(self.session)["git"]["changes"]
        self.assertTrue(changes["a.py"]["diff"])
        self.assertTrue(changes["a.py"]["ranges"])
        self.assertIn("+let \u03b1=2;", changes["b.ts"]["diff"])

    def test_stays_in_selected_repo_and_never_runs_filters(self):
        self.commit({"a.py": b"pass\n", "nested/task.py": b"pass\n"})
        self.git("config", "filter.demo.clean", "echo called > unwanted.txt")
        (self.root / ".gitattributes").write_bytes(b"*.py filter=demo\n")
        (self.root / "a.py").write_bytes(b"return\n")
        self.assertEqual(self.live.read(self.session)["git"]["changes"]["a.py"]["kind"], "modified")
        self.assertFalse((self.root / "unwanted.txt").exists())
        nested = self.live.register(self.root / "nested")
        self.assertFalse(self.live.read(nested)["git"]["head"])
        (self.root / "nested" / ".git").mkdir()
        # An empty .git directory without HEAD is not a repository. It must
        # never cause lookup to fall back to the parent repository.
        self.assertEqual(self.live.read(nested)["git"], {"head": "", "changes": {}})
