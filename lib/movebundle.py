#!/usr/bin/env python3
"""lib/movebundle.py: the files a session takes to another machine (lib/move.sh, `salamander move`). Standard library only.

  pack --out F --name N --uuid U --cwd D --awake 0|1 --lane L --model M --effort E --xfer X --sessions F --projects D --chat D --uploads D
  verify --bundle F [--max-bytes N] [--name N --sessions F --map F --left A,B --projects D --chat D --uploads D]
                                     every member is the one its manifest names; with a receiver's folders, it writes nothing that is not this session's
  held --name N --sessions F --outbox D              how many messages the web outbox still holds for the session
  get --bundle F KEY                 one value of the bundle's meta
  row --bundle F --out F             the session's registry row, 1 when it has none
  install --bundle F --projects D --chat D --uploads D     write every file in place, each one atomically
  aside --bundle F --projects D --into D                   move the bundled transcripts out of --projects, so they cannot be resumed
  restore --from D --projects D                            move them back
  flush PATH…                                              make each path and its name survive a power loss

A file is named by its root (projects, chat, uploads) and a path under it, and each machine resolves the root from its own settings, so nothing in a bundle names
a place outside those three folders. aside and restore may be stopped half way and run again. What a command writes or moves is flushed before it returns."""
from __future__ import annotations

import argparse
import errno
import glob
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile

ROOTS = ("projects", "chat", "uploads")
PART = ".move."   # a file still being written; never read, carried or put back
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
RUNS = (".git", ".claude", ".mcp.json")   # git and claude run what these say; no path of a bundle has one, in any case


def files_under(root: str, path: str) -> list[str]:
    """The regular files at `path` (itself, or below it) as paths under `root`; links are not followed."""
    if os.path.isfile(path) and not os.path.islink(path):
        return [os.path.relpath(path, root)]
    out = []
    for folder, _, names in os.walk(path):
        out += [os.path.relpath(os.path.join(folder, n), root) for n in names if not n.startswith(PART) and not os.path.islink(os.path.join(folder, n))]
    return out


def flush(*paths: str) -> None:
    """fsync each path, and every directory above it on the same file system, so its contents and its name survive a power loss. A path that is gone has the
    directories above it flushed, so its removal survives too."""
    done: set[str] = set()
    for path in paths:
        p, device = os.path.realpath(path), None
        while p not in done:
            try:
                fd = os.open(p, os.O_RDONLY)
            except (FileNotFoundError, PermissionError):
                pass   # gone, or a directory above that is not ours to read
            else:
                try:
                    here = os.fstat(fd).st_dev
                    if device not in (None, here):
                        break
                    device = here
                    os.fsync(fd)
                finally:
                    os.close(fd)
            done.add(p)
            p = os.path.dirname(p)


def registry_row(path: str, name: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)["sessions"].values()
    except (OSError, ValueError, KeyError, AttributeError):
        return None
    live = sorted((r for r in rows if r.get("state") == "live" and r.get("name") == name), key=lambda r: r.get("created") or "")
    return live[-1] if live else None


def chat_name(stem: str) -> re.Pattern:
    return re.compile(re.escape(stem) + r"\.(jsonl|sends-only|sends-only\.shown|\d{4}-\d\d-\d\d\.\d+\.jsonl\.gz)")


def chat_files(chat: str, stems: list) -> list[str]:
    """The chat store's files of a session (chatstore.py: under its registry id, else its name), and no other session's whose name begins the same."""
    out = []
    for stem in filter(None, stems):
        own = chat_name(stem)
        store = os.path.join(chat, "store")
        out += [os.path.join("store", n) for n in (os.listdir(store) if os.path.isdir(store) else []) if own.fullmatch(n)]
    return out


def held(a) -> None:
    """Messages sala-web has not handed over (outbox.py: held, typing, failed), under the session's id or, before it had one, its name."""
    n = 0
    for key in filter(None, [(registry_row(a.sessions, a.name) or {}).get("id"), a.name]):
        try:
            with open(os.path.join(a.outbox, key + ".json"), encoding="utf-8") as f:
                n += sum(m.get("state") in ("held", "typing", "failed") for m in json.load(f)["messages"])
        except FileNotFoundError:
            pass
    print(n)


def collect(a) -> tuple[dict, list[tuple[str, str]]]:
    row = registry_row(a.sessions, a.name)
    ids = [a.uuid] + [t.get("id") for t in (row or {}).get("transcripts") or [] if t.get("id") and t.get("id") != a.uuid]
    found: list[tuple[str, str]] = []
    for i in ids:
        for path in glob.glob(os.path.join(glob.escape(a.projects), "*", glob.escape(i) + ".jsonl")) + glob.glob(os.path.join(glob.escape(a.projects), "*", glob.escape(i))):
            found += [("projects", r) for r in files_under(a.projects, path)]
    if not any(r.endswith(a.uuid + ".jsonl") for _, r in found):
        raise SystemExit(f"no transcript of conversation {a.uuid} under {a.projects}")
    found += [("chat", r) for r in chat_files(a.chat, [(row or {}).get("id"), a.name])]
    if os.path.isdir(a.uploads):
        roots = {"projects": a.projects, "chat": a.chat}
        texts = []
        for root, rel in found:
            with open(os.path.join(roots[root], rel), "rb") as f:
                texts.append(gzip.decompress(f.read()) if rel.endswith(".gz") else f.read())
        # an image is uploads/<name>, every other file uploads/<random folder>/<its name>
        for n in sorted(os.listdir(a.uploads)):
            if any(n.encode() in t for t in texts):
                found += [("uploads", r) for r in files_under(a.uploads, os.path.join(a.uploads, n))]
    meta = {"name": a.name, "uuid": a.uuid, "cwd": a.cwd, "awake": a.awake, "lane": a.lane, "model": a.model, "effort": a.effort, "xfer": a.xfer, "row": row}
    return meta, sorted(set(found))


def pack(a) -> None:
    meta, found = collect(a)
    manifest, blobs = [], []
    for root, rel in found:
        with open(os.path.join(getattr(a, root), rel), "rb") as f:
            data = f.read()
            mtime = os.fstat(f.fileno()).st_mtime_ns
        manifest.append({"root": root, "path": rel, "sha256": hashlib.sha256(data).hexdigest(), "mtime_ns": mtime})
        blobs.append(data)
    with open(a.out, "wb", opener=lambda p, flags: os.open(p, flags, 0o600)) as out, tarfile.open(fileobj=out, mode="w:gz") as t:
        def add(name: str, data: bytes) -> None:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
        add("meta.json", json.dumps(dict(meta, files=manifest)).encode())
        for n, data in enumerate(blobs):
            add(f"f/{n}", data)
    flush(a.out)   # a destination that lost its copy is sent this one again


def conversations(meta: dict) -> set:
    return {meta.get("uuid")} | {t.get("id") for t in (meta.get("row") or {}).get("transcripts") or []}


def safe(entry: dict, meta: dict) -> bool:
    """A transcript of one of the session's conversations, a chat file of its own, or an upload; no part of the path is `..`, empty or one of RUNS."""
    root, parts = entry.get("root"), str(entry.get("path", "")).split("/")
    if root not in ROOTS or any(p in ("", ".", "..") or p.lower() in RUNS for p in parts):
        return False
    if root == "projects":
        ids = {i for i in conversations(meta) if isinstance(i, str) and UUID.fullmatch(i)}
        return len(parts) > 1 and bool(re.fullmatch(r"[A-Za-z0-9-]+", parts[0])) and (parts[1] in ids if len(parts) > 2 else parts[1].removesuffix(".jsonl") in ids and parts[1].endswith(".jsonl"))
    if root == "chat":
        stems = filter(None, [(meta.get("row") or {}).get("id"), meta.get("name")])
        return len(parts) == 2 and parts[0] == "store" and any(chat_name(str(s)).fullmatch(parts[1]) for s in stems)
    return True


def load(path: str, limit: int = 0):
    """(meta, iterator of (entry, bytes)); every entry is checked against the manifest as it is read."""
    t = tarfile.open(path, "r:gz")
    if limit:
        total = 0
        for member in t:   # by the headers, before anything is read into memory or written
            total += member.size
            if total > limit:
                raise SystemExit(f"the bundle unpacks to more than {limit} bytes")
    meta = json.load(t.extractfile("meta.json"))

    def members():
        for n, entry in enumerate(meta["files"]):
            if not safe(entry, meta):
                raise SystemExit(f"the bundle names a file that a move does not write: {entry.get('root')}/{entry.get('path')}")
            data = t.extractfile(f"f/{n}").read()
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise SystemExit(f"checksum of {entry['path']} does not match")
            yield entry, data

    return meta, members()


def not_another(meta: dict, a) -> None:
    """Nothing the bundle names belongs to another session here. `--left` names the sessions that moved away and are not settled: their rows are stale."""
    mine = {a.name, *a.left.split(",")}
    row = meta.get("row")
    if row and (row.get("name") != a.name or not isinstance(row.get("id"), str)):
        raise SystemExit("the bundle's registry row is not this session's")
    ids, rid = conversations(meta), (row or {}).get("id")
    try:
        with open(a.map, encoding="utf-8") as f:
            panes = [line.rstrip("\n").split("\t") for line in f]
    except FileNotFoundError:
        panes = []
    theirs = [c[0] for c in panes if len(c) > 1 and c[1] in ids]
    try:
        with open(a.sessions, encoding="utf-8") as f:
            rows = json.load(f)["sessions"]
    except FileNotFoundError:
        rows = {}
    theirs += [r.get("name") for i, r in rows.items() if r.get("state") == "live" and (i == rid or ids & {t.get("id") for t in r.get("transcripts") or []})]
    for name in theirs:
        if name not in mine:
            raise SystemExit(f"the bundle names a conversation or a registry id of '{name}' here")


def in_place(entry: dict, data: bytes, a) -> None:
    """Nothing is written through a link under a root, and a transcript or an upload that is there is only ever added to."""
    path = getattr(a, entry["root"])
    for part in entry["path"].split("/"):
        path = os.path.join(path, part)
        if os.path.islink(path):
            raise SystemExit(f"{path} is a link here: a move does not write through it")
    if entry["root"] == "chat" or not os.path.exists(path):
        return
    with open(path, "rb") as f:
        there = f.read(len(data))
    if not data.startswith(there):
        raise SystemExit(f"{path} is here with other content")


def verify(a) -> None:
    meta, members = load(a.bundle, a.max_bytes)
    if a.projects:
        not_another(meta, a)
    for entry, data in members:
        if a.projects:
            in_place(entry, data, a)


def get(a) -> None:
    v = load(a.bundle)[0].get(a.paths[0])
    print("" if v is None else v)


def row(a) -> None:
    r = load(a.bundle)[0].get("row")
    if not r:
        raise SystemExit(1)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(r, f)


def grown(path: str, data: bytes) -> bool:
    """The file there holds all of `data` and more: it was written to since, and is left."""
    try:
        with open(path, "rb") as f:
            return f.read(len(data)) == data and bool(f.read(1))
    except FileNotFoundError:
        return False


def install(a) -> None:
    verify(a)   # nothing is written from a bundle with one bad member, or one that would write what is not this session's
    written = []
    for entry, data in load(a.bundle)[1]:
        dest = os.path.join(getattr(a, entry["root"]), entry["path"])
        written.append(dest)
        if grown(dest, data):
            continue
        os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=PART, dir=os.path.dirname(dest))
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.utime(tmp, ns=(entry["mtime_ns"], entry["mtime_ns"]))   # the file's own time: a fresh one reads as a subagent still writing, and the session could not move on
        os.replace(tmp, dest)
    flush(*written)


def shift(src: str, dst: str) -> None:
    """Move one file; `dst` is never a partial one, across file systems too."""
    if not os.path.exists(src):
        return
    os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
    try:
        os.replace(src, dst)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        fd, tmp = tempfile.mkstemp(prefix=PART, dir=os.path.dirname(dst))
        os.close(fd)
        shutil.copy2(src, tmp)
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())
        os.replace(tmp, dst)
        flush(dst)   # before the only other copy goes
        os.remove(src)


def aside(a) -> None:
    moved = []
    meta = load(a.bundle)[0]
    for entry in meta["files"]:
        if entry["root"] == "projects" and safe(entry, meta):
            src, dst = os.path.join(a.projects, entry["path"]), os.path.join(a.into, entry["path"])
            shift(src, dst)
            moved += [dst, src]
    flush(*moved)


def restore(a) -> None:
    for rel in files_under(a.from_, a.from_) if os.path.isdir(a.from_) else []:
        src, dst = os.path.join(a.from_, rel), os.path.join(a.projects, rel)
        with open(src, "rb") as f:
            if grown(dst, f.read()):
                continue   # written to since it was set aside
        shift(src, dst)
    # every folder, not only what moved now: a run stopped before this line left renames that are not flushed yet
    flush(*(os.path.join(a.projects, os.path.relpath(folder, a.from_)) for folder, _, _ in os.walk(a.from_)))


def main() -> None:
    p = argparse.ArgumentParser(prog="movebundle.py")
    p.add_argument("cmd", choices=["pack", "verify", "get", "row", "install", "aside", "restore", "held", "flush"])
    p.add_argument("paths", nargs="*")   # get: the key; flush: the paths
    for opt in ("out", "bundle", "name", "uuid", "cwd", "awake", "lane", "model", "effort", "xfer", "sessions", "projects", "chat", "uploads", "into", "outbox", "map", "left"):
        p.add_argument("--" + opt, default="")
    p.add_argument("--from", dest="from_", default="")
    p.add_argument("--max-bytes", type=int, default=0)
    a = p.parse_args()
    {"pack": pack, "verify": verify, "get": get, "row": row, "install": install, "aside": aside, "restore": restore, "held": held, "flush": lambda a: flush(*a.paths)}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
