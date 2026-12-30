"""Read only reachable Git objects from an already authorized folder."""

import base64
import subprocess

from .engine import MAX_BYTES, MAX_FILE_BYTES, MAX_FILES, filename
from .live import SKIP, git, linked, revision, supported


def timeline(root):
    head = revision(root)
    if not head or head == "unavailable":
        raise ValueError("Watch a Git repository root with a readable HEAD to browse history.")
    commits = []
    for line in git(
        root, "log", "-80", "--no-show-signature", "--format=%H%x09%cs%x09%s", "HEAD"
    ).splitlines():
        fields = line.decode("utf-8", "replace").split("\t", 2)
        if len(fields) == 3:
            oid, date, title = fields
            commits.append({"oid": oid, "title": title[:160], "date": date})
    branches = []
    for line in git(
        root,
        "for-each-ref",
        "--count=200",
        "--format=%(objectname)%09%(refname:short)",
        "refs/heads",
    ).splitlines():
        oid, name = line.decode("utf-8", "replace").split("\t", 1)
        branches.append({"oid": oid, "title": name})
    return {"commits": commits, "branches": branches}


def snapshot(root, oid):
    log = timeline(root)
    if oid not in {r["oid"] for r in log["commits"] + log["branches"]}:
        raise ValueError("Revision unavailable. Refresh history.")
    wanted = []
    size = 0
    omitted = 0
    for record in git(root, "ls-tree", "-rlz", oid).split(b"\0"):
        if not record:
            continue
        meta, name = record.split(b"\t", 1)
        mode, kind, blob, length = meta.split()
        if kind != b"blob" or not mode.startswith(b"100"):
            continue
        try:
            path = filename(name.decode())
        except ValueError:
            omitted += 1
            continue
        parts = path.split("/")
        if any(part.lower() in SKIP for part in parts[:-1]) or not supported(parts[-1]):
            continue
        if int(length) > MAX_FILE_BYTES:
            omitted += 1
            continue
        size += int(length)
        if len(wanted) >= MAX_FILES or size > MAX_BYTES:
            raise ValueError("Revision exceeds 1,000 files or 16 MiB of source.")
        wanted.append((path, blob, int(length)))
    files = []
    if wanted:
        data = git(
            root, "cat-file", "--batch", data=b"".join(blob + b"\n" for _, blob, _ in wanted)
        )
        pos = 0
        for path, blob, length in wanted:
            nl = data.index(b"\n", pos)
            if (
                data[pos:nl].split() != [blob, b"blob", str(length).encode()]
                or len(data) < nl + length + 2
            ):
                raise ValueError("A Git object was unavailable locally.")
            pos = nl + 1
            files.append(
                {"path": path, "bytes": base64.b64encode(data[pos : pos + length]).decode()}
            )
            pos += length + 1
    return {"files": files, "omitted": omitted}


def inspect_session(sessions, request):
    with sessions.lock:
        root = sessions.roots.get(request.get("token"))
    if not root or linked(root) or not root.is_dir():
        raise ValueError("Open a watched folder first.")
    if "editor" in request:
        path = root / filename(request["editor"])
        if (
            not path.is_file()
            or linked(path)
            or not path.resolve().is_relative_to(root)
            or not supported(path.name)
        ):
            raise ValueError("Select a supported file on disk.")
        return {"uri": path.resolve().as_uri().replace("file:///", "vscode://file/")}
    try:
        return snapshot(root, request["oid"]) if "oid" in request else timeline(root)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Git could not read this revision locally.") from exc
