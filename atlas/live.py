"""Read-only folder sessions. A native picker grants a random, local session key.
HTTP clients cannot supply paths for the server to open.
"""

import base64
import difflib
import hashlib
import multiprocessing as mp
import os
import secrets
import subprocess
import threading
from pathlib import Path

from .catalog import language_for
from .engine import MAX_BYTES, MAX_FILE_BYTES, MAX_FILES, PythonAdapter

SKIP = {
    ".git",
    ".svn",
    ".hg",
    ".venv",
    "venv",
    ".tox",
    "__pycache__",
    ".cache",
    "node_modules",
    "vendor",
    "target",
    "dist",
    "build",
    "coverage",
    ".next",
    ".nuxt",
    ".gradle",
    ".idea",
    "obj",
    ".mypy_cache",
    ".pytest_cache",
    "site-packages",
    ".ruff_cache",
}


def supported(name):
    if name.lower() in (
        "package-lock.json",
        "npm-shrinkwrap.json",
        "pnpm-lock.yaml",
    ) or name.lower().endswith((".min.js", ".min.css")):
        return False
    try:
        language_for(name)
        return True
    except ValueError:
        return False


def linked(p):
    return p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction())


def _scan_error(exc):
    # A partial tree would incorrectly report inaccessible files as deleted.
    raise exc


def scan(root):
    if not root.is_dir() or linked(root):
        raise ValueError("The watched folder is unavailable.")
    paths = {}
    total = 0
    for parent, dirs, names in os.walk(root, followlinks=False, onerror=_scan_error):
        path = Path(parent)
        dirs[:] = [d for d in dirs if d.lower() not in SKIP and not linked(path / d)]
        for name in names:
            f = path / name
            if not supported(name) or linked(f) or not f.is_file():
                continue
            info = f.stat()
            rel = f.relative_to(root).as_posix()
            paths[rel] = (info.st_mtime_ns, info.st_size, info.st_ino, info.st_ctime_ns)
            total += info.st_size
            if len(paths) > MAX_FILES or total > MAX_BYTES:
                raise ValueError(
                    "Watch a smaller folder with at most 1,000 files and 16 MiB of source."
                )
    return paths


def _git_binary():
    # Never search the selected project or a relative PATH component for Git.
    name = "git.exe" if os.name == "nt" else "git"
    for folder in os.get_exec_path():
        candidate = Path(folder) / name
        if candidate.is_absolute() and candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    raise OSError("Git not found on PATH")


def git(root, *args, data=b""):
    # Never ask Git to stage, check out or apply worktree filters. Read raw
    # tree and blob objects only. Disable remote fetches and repository hooks.
    binary = _git_binary()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_ALLOW_PROTOCOL="",
        GIT_TERMINAL_PROMPT="0",
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_OPTIONAL_LOCKS="0",
    )
    return subprocess.run(
        [
            binary,
            "--no-pager",
            "--git-dir=.git",
            "--work-tree=.",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=" + os.devnull,
            *args,
        ],
        input=data,
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        timeout=6,
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout


def revision(root):
    folder = root / ".git"
    if linked(folder) or not folder.is_dir() or not (folder / "HEAD").is_file():
        return ""
    try:
        return git(root, "rev-parse", "--verify", "HEAD").decode().strip()
    except (OSError, subprocess.SubprocessError):
        return "unavailable"


def matches(raw, oid):
    def digest(content):
        blob = b"blob " + str(len(content)).encode() + b"\0" + content
        return (hashlib.sha1 if len(oid) == 40 else hashlib.sha256)(blob).hexdigest()

    return digest(raw) == oid or (b"\r\n" in raw and digest(raw.replace(b"\r\n", b"\n")) == oid)


def _source(path, data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    elif language_for(path) == "python":
        try:
            text = PythonAdapter.decode(data)
        except (SyntaxError, LookupError, UnicodeError):
            text = data.decode("utf8", errors="replace")
    else:
        text = data.decode("utf-8-sig", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def compare(root, head, current):
    info = {"head": head, "changes": {}}
    if not head or head == "unavailable":
        return info
    changes = info["changes"]
    prior = {}
    for row in git(root, "ls-tree", "-rlz", head).split(b"\0"):
        if not row:
            continue
        meta, path = row.split(b"\t", 1)
        mode, kind, oid, size = meta.split()
        if kind != b"blob" or not mode.startswith(b"100"):
            continue
        try:
            path = path.decode("utf8")
        except UnicodeError:
            continue
        parts = path.split("/")
        if any(p.lower() in SKIP for p in parts[:-1]) or not supported(parts[-1]):
            continue
        prior[path] = (oid.decode(), int(size))
    new = set(current) - set(prior)
    if new:
        try:
            ignored = git(
                root, "check-ignore", "-z", "--stdin", data=("\0".join(new) + "\0").encode()
            )
            new.difference_update(ignored.decode("utf8", "replace").split("\0"))
        except subprocess.CalledProcessError as exc:
            if exc.returncode != 1:
                raise
    for name in sorted(new):
        changes[name] = {"kind": "added"}
    budget = 4 * 1024 * 1024
    wanted = {}
    for path, (oid, size) in prior.items():
        if path in current and matches(current[path], oid):
            continue
        if len(changes) >= 2000:
            info["limited"] = True
            break
        changes[path] = {"kind": "deleted" if path not in current else "modified"}
        if size <= min(budget, MAX_FILE_BYTES):
            wanted[path] = oid
            budget -= size
    if wanted:
        response = git(
            root, "cat-file", "--batch", data=("\n".join(wanted.values()) + "\n").encode()
        )
        pos = 0
        for path, oid in wanted.items():
            header = response.index(b"\n", pos)
            meta = response[pos:header].split()
            pos = header + 1
            if len(meta) != 3 or meta[1] != b"blob" or meta[0].decode() != oid:
                continue
            end = pos + int(meta[-1])
            blob = response[pos:end]
            pos = end + 1
            before = _source(path, blob)
            if "\0" in before:
                continue
            change = changes[path]
            change["before"] = before
            if path not in current:
                continue
            after = _source(path, current[path])
            if "\0" in after:
                continue
            if max(len(before), len(after)) > 180000:
                continue
            a, b = before.split("\n"), after.split("\n")
            if len(a) * len(b) > 9_000_000:
                continue
            matcher = difflib.SequenceMatcher(None, a, b)
            change["ranges"] = [
                [j + 1, max(j + 1, k)] for op, _, _, j, k in matcher.get_opcodes() if op != "equal"
            ]
            change["diff"] = "\n".join(
                difflib.unified_diff(a, b, "HEAD", "Working tree", lineterm="")
            )[:120000]
    return info


def pick_folder(conn):
    try:
        from tkinter import TclError, Tk, filedialog
    except (ImportError, OSError):
        conn.send(None)
        conn.close()
        return
    try:
        tk = Tk()
        tk.withdraw()
        tk.attributes("-topmost", True)
        value = filedialog.askdirectory(
            parent=tk, title="Watch a project folder in Code Atlas", mustexist=True
        )
        tk.destroy()
        conn.send(value)
    except (TclError, OSError, RuntimeError):
        conn.send(None)
    finally:
        conn.close()


class Sessions:
    def __init__(self):
        self.roots = {}
        self.lock = threading.Lock()
        self.picking = threading.Lock()

    def choose(self):
        if not self.picking.acquire(False):
            raise ValueError("A folder picker is already open.")
        try:
            context = mp.get_context("spawn")
            parent, child = context.Pipe(False)
            process = context.Process(target=pick_folder, args=(child,), daemon=True)
            process.start()
            child.close()
            try:
                folder = parent.recv()
            finally:
                parent.close()
                process.join(1)
            if folder is None:
                raise ValueError(
                    "Native folder selection needs Tk. Try --watch PATH or Import → Open folder."
                )
            return self.register(Path(folder)) if folder else {}
        finally:
            self.picking.release()

    def register(self, path):
        root = path.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Choose a project directory.")
        key = secrets.token_urlsafe(24)
        with self.lock:
            self.roots[key] = root
        return {"token": key, "name": root.name}

    def read(self, request):
        key = request.get("token")
        with self.lock:
            if key not in self.roots:
                raise ValueError("This folder session has expired. Open the folder again.")
            if request.get("close"):
                del self.roots[key]
                return {}
            root = self.roots[key]
        try:
            paths = scan(root)
            head = revision(root)
            stamp = hashlib.sha256(repr((sorted(paths.items()), head)).encode()).hexdigest()
            if stamp == request.get("stamp"):
                return {"unchanged": True}
            raw = {}
            total = 0
            for name in sorted(paths):
                source = root / name
                if linked(source) or not source.resolve(strict=True).is_relative_to(root):
                    raise ValueError("The folder changed while reading. Refresh it again.")
                with source.open("rb") as f:
                    raw[name] = f.read(min(MAX_BYTES - total, paths[name][1]) + 1)
                total += len(raw[name])
                if len(raw[name]) != paths[name][1]:
                    raise ValueError("File changed during sync. Refresh the folder.")
            try:
                repo = compare(root, head, raw)
            except (OSError, subprocess.SubprocessError, ValueError):
                repo = {"head": "unavailable", "changes": {}}
            return {
                "stamp": stamp,
                "name": root.name,
                "git": repo,
                "files": [
                    {"path": path, "bytes": base64.b64encode(data).decode()}
                    for path, data in raw.items()
                ],
            }
        except OSError as exc:
            raise ValueError(
                "Could not read this folder. Check that it is still accessible."
            ) from exc
