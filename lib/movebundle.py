#!/usr/bin/env python3
"""lib/movebundle.py: the files a session takes to another machine (lib/move.sh, `salamander move`). Standard library only.

  pack --out F --name N --uuid U --cwd D --awake 0|1 --lane L --model M --effort E --xfer X --sessions F --projects D --chat D --uploads D
  verify --bundle F [--max-bytes N] HERE             0 when every member is the one its manifest names, and nothing it would write is another session's
  install --bundle F HERE                            verify, then write every file in place, each one atomically
  free --name N --uuid U HERE                        0 when a session of that name and conversation may arrive here
  stays --name N --uuid U --sessions F               1 when the session cannot move without a conversation that stays; one line when an older one is left
  shown ID                                           0 when the conversation's words may be read
  shown-files FOLDER                                 the folder's conversation files whose words may be read, NUL-ended
  none-newer FOLDER FILE                             1 when the folder holds a left-out conversation written after FILE
  departed --uuid U --sessions F [--bundle F]        the names of the rows of sessions that left here by a move and may be this one, one a line
  held --name N --sessions F --outbox D              how many messages the web outbox still holds for the session
  get --bundle F KEY                 one value of the bundle's meta
  row --bundle F --out F             the session's registry row, 1 when it has none
  aside --bundle F --projects D --into D                   move the bundled transcripts out of --projects, so they cannot be resumed
  restore --from D --projects D                            move them back
  flush PATH…                                              make each path and its name survive a power loss

  HERE: --name N --sessions F --map F --left A,B --accepted 0|1 --was-here 0|1 --keep-free BYTES --projects D --chat D --uploads D

A file is named by its root (projects, chat, uploads) and a path under it, and each machine resolves the root from its own settings, so nothing in a bundle names
a place outside those three folders. aside and restore may be stopped half way and run again. What a command writes or moves is flushed before it returns.

THE RECEIVER TRUSTS NOTHING IN A BUNDLE: the machine that sent it chose every name and id in it. What it may write is decided from this machine's own files (class
Here), and the archive is read by `members`, which takes only the plain tar that `pack` writes and counts every byte before it reads it."""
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
import zlib

ROOTS = ("projects", "chat", "uploads")
PART = ".move."   # a file still being written; never read, carried or put back
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
RUNS = (".git", ".claude", ".mcp.json")   # git and claude run what these say; no path of a bundle has one, in any case
WORDS = ("name", "uuid", "cwd", "awake", "lane", "model", "effort", "xfer")   # the meta's own values, each one line of text
BLOCK = 1 << 20      # what is held in memory of a file
META_MAX = 8 << 20   # the manifest: about 30000 files
TAIL_MAX = 64 << 10  # the zeros a tar ends in
RECORD = 512         # tar: a header, and what a member is padded to


# Conversations that are never read, kept as hashes (SHA-256 of the lower-case id) so that the id is not published: the page never shows one, a move
# leaves its files where they are, and no program here takes words out of them. The same set as web/src/sala_web/transcript.py HIDDEN (not imported: this file runs on its own).
HIDDEN = {"b19ec1d38c6d66d4989a4e0ffb5500d1a9d50d3b7851ec54357acdbc7c9b65b7"}


def refuse(why: str) -> None:
    raise SystemExit(why)


def hidden(conversation: str) -> bool:
    return hashlib.sha256(conversation.lower().encode()).hexdigest() in HIDDEN


def stays(a) -> None:
    """Asked before a move changes anything (and again by `pack`)."""
    if hidden(a.uuid):
        refuse("its current conversation stays on this machine, and a session can't be resumed elsewhere without it")
    if any(hidden(i) for i in listed(registry_row(a.sessions, a.name))):
        print("one conversation was left out and stays on this machine")


def shown(a) -> None:
    """Asked by a shell before it reads a conversation."""
    if hidden(a.paths[0]):
        raise SystemExit(1)


def shown_files(a) -> None:
    """The `.jsonl` files of one folder that may be read; a left-out one is not even opened."""
    with os.scandir(a.paths[0]) as it:
        paths = sorted(e.path for e in it if e.name.endswith(".jsonl") and not e.name.startswith(".") and not hidden(e.name[: -len(".jsonl")]))
    sys.stdout.buffer.write(b"".join(os.fsencode(p) + b"\0" for p in paths))


def none_newer(a) -> None:
    """Asked before a shell takes FILE for the newest conversation of FOLDER: one that is left out is compared by its time, never opened."""
    folder, taken = a.paths
    since = os.stat(taken).st_mtime_ns
    with os.scandir(folder) as it:
        if any(e.name.endswith(".jsonl") and hidden(e.name[: -len(".jsonl")]) and e.stat().st_mtime_ns > since for e in it):
            raise SystemExit(1)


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


def blocks_of(f):
    while data := f.read(BLOCK):
        yield data


def registry(path: str) -> dict:
    """Every row of the session registry, by id; none when there is no such file. One that cannot be read is an error: it would hide whose a thing is."""
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return {i: r for i, r in json.load(f)["sessions"].items() if isinstance(r, dict)}
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, AttributeError, TypeError):
        refuse(f"the session registry {path} cannot be read")


def registry_row(path: str, name: str) -> dict | None:
    live = sorted((r for r in registry(path).values() if r.get("state") == "live" and r.get("name") == name), key=lambda r: r.get("created") or "")
    return live[-1] if live else None


def listed(row: dict | None) -> list[str]:
    """The conversations a registry row lists."""
    ids = (row or {}).get("transcripts")
    return [t["id"] for t in (ids if isinstance(ids, list) else []) if isinstance(t, dict) and isinstance(t.get("id"), str)]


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


# ── the bundle ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def collect(a) -> tuple[dict, list[tuple[str, str]]]:
    if hidden(a.uuid):
        stays(a)
    row = registry_row(a.sessions, a.name)
    ids = [a.uuid] + [i for i in listed(row) if i != a.uuid and not hidden(i)]
    found: list[tuple[str, str]] = []
    for i in ids:
        for path in glob.glob(os.path.join(glob.escape(a.projects), "*", glob.escape(i) + ".jsonl")) + glob.glob(os.path.join(glob.escape(a.projects), "*", glob.escape(i))):
            found += [("projects", r) for r in files_under(a.projects, path)]
    if not any(r.endswith(a.uuid + ".jsonl") for _, r in found):
        refuse(f"no transcript of conversation {a.uuid} under {a.projects}")
    found += [("chat", r) for r in chat_files(a.chat, [(row or {}).get("id"), a.name])]
    if os.path.isdir(a.uploads):
        # an image is uploads/<name>, every other file uploads/<random folder>/<its name>
        roots, unseen = {"projects": a.projects, "chat": a.chat}, [n for n in sorted(os.listdir(a.uploads)) if not n.startswith(".")]
        for root, rel in list(found):
            with open(os.path.join(roots[root], rel), "rb") as f:
                text = gzip.decompress(f.read()) if rel.endswith(".gz") else f.read()
            seen = [n for n in unseen if n.encode() in text]
            unseen = [n for n in unseen if n not in seen]
            for n in seen:
                found += [("uploads", r) for r in files_under(a.uploads, os.path.join(a.uploads, n))]
    meta = {k: getattr(a, k) for k in WORDS}
    return dict(meta, row=row), sorted(set(found))


def pack(a) -> None:
    meta, found = collect(a)
    manifest = []
    for root, rel in found:
        with open(os.path.join(getattr(a, root), rel), "rb") as f:
            sha = hashlib.sha256()
            for data in blocks_of(f):
                sha.update(data)
            manifest.append({"root": root, "path": rel, "sha256": sha.hexdigest(), "mtime_ns": os.fstat(f.fileno()).st_mtime_ns})
    meta["files"] = manifest
    checked(meta)
    head = json.dumps(meta).encode()
    if len(head) > META_MAX:
        refuse(f"it has {len(manifest)} files, more than a move can list")
    with open(a.out, "wb", opener=lambda p, flags: os.open(p, flags, 0o600)) as out, tarfile.open(fileobj=out, mode="w:gz", format=tarfile.GNU_FORMAT) as t:
        def add(name: str, size: int, f) -> None:
            info = tarfile.TarInfo(name)
            info.size = size
            t.addfile(info, f)
        add("meta.json", len(head), io.BytesIO(head))
        for n, (root, rel) in enumerate(found):
            with open(os.path.join(getattr(a, root), rel), "rb") as f:
                add(f"f/{n}", os.fstat(f.fileno()).st_size, f)
    flush(a.out)   # a destination that lost its copy is sent this one again


def members(path: str, limit: int = 0):
    """(name, size, blocks) of each member, front to back; no more than one block is held, and `blocks` is read to its end before the next member. It takes only the
    tar `pack` writes: a 512-byte header and plain data. Any other kind of member (a link takes another's data, a PAX or long-name header is data of its own) is
    refused, so every byte that is unpacked is one of those counted here, against `limit`, before it is read."""
    used = 0
    with gzip.open(path, "rb") as t:
        def take(size: int, padded: int):
            nonlocal used
            used += padded
            if limit and used > limit:
                refuse(f"the bundle unpacks to more than {limit} bytes")
            while padded:
                data = t.read(min(padded, BLOCK))
                if not data:
                    refuse("the bundle is cut short")
                padded -= len(data)
                if size > 0:
                    yield data[:size]
                size -= len(data)

        while (head := b"".join(take(RECORD, RECORD))) != bytes(RECORD):
            info = tarfile.TarInfo.frombuf(head, "utf-8", "strict")
            if info.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or info.linkname or info.size < 0:
                refuse("the bundle holds something other than plain files")
            blocks = take(info.size, -(-info.size // RECORD) * RECORD)
            yield info.name, info.size, blocks
            if next(blocks, None) is not None:
                refuse(f"{info.name} was not read to its end")   # a reader's fault, never a bundle's
        end = t.read(TAIL_MAX + 1)
        if len(end) > TAIL_MAX or end.strip(b"\0"):
            refuse("the bundle holds more after its last file")


def text(v) -> bool:
    return isinstance(v, str) and len(v.encode()) <= 4096 and not re.search(r"[\x00-\x1f\x7f]", v)


def checked(meta) -> dict:
    """The meta as `pack` writes it, or a refusal: every value has its type, and every path is one a move writes, once."""
    if not isinstance(meta, dict) or not isinstance(meta.get("files"), list) or not isinstance(meta.setdefault("row", None), (dict, type(None))):
        refuse("the bundle has no manifest")
    for k in WORDS:
        if not text(meta.setdefault(k, "")):
            refuse(f"the bundle's {k} is not one line of text")
    ids, seen = conversations(meta), set()
    stems = [chat_name(s) for s in ((meta["row"] or {}).get("id"), meta["name"]) if s and isinstance(s, str)]
    for e in meta["files"]:
        if not isinstance(e, dict) or not (text(e.get("root")) and text(e.get("path")) and text(e.get("sha256"))) or type(e.get("mtime_ns")) is not int or not 0 <= e["mtime_ns"] < 1 << 63:
            refuse("the bundle's manifest names a file badly")
        if not safe(e, ids, stems):
            refuse(f"the bundle names a file that a move does not write: {e['root']}/{e['path']}")
        seen.add((e["root"], *e["path"].split("/")))
    if len(seen) != len(meta["files"]) or any(p[:n] in seen for p in seen for n in range(2, len(p))):
        refuse("the bundle names a file twice")
    return meta


def conversations(meta: dict) -> set[str]:
    return {i for i in (meta.get("uuid"), *listed(meta.get("row"))) if isinstance(i, str) and UUID.fullmatch(i)}


def conversation_of(entry: dict) -> str:
    """The conversation a file under projects belongs to: <folder>/<id>.jsonl, or <folder>/<id>/…"""
    return entry["path"].split("/")[1].removesuffix(".jsonl")


def safe(entry: dict, ids: set[str], stems: list[re.Pattern]) -> bool:
    """A transcript of one of the session's conversations, a chat file of its own, or an upload; no part of the path is `..`, empty or one of RUNS."""
    root, parts = entry["root"], entry["path"].split("/")
    if root not in ROOTS or any(p in ("", ".", "..") or p.lower() in RUNS or p.startswith(PART) or len(p.encode()) > 255 for p in parts):
        return False
    if root == "projects":
        return len(parts) > 1 and bool(re.fullmatch(r"[A-Za-z0-9-]+", parts[0])) and conversation_of(entry) in ids and (len(parts) > 2 or parts[1].endswith(".jsonl"))
    if root == "chat":
        return len(parts) == 2 and parts[0] == "store" and any(s.fullmatch(parts[1]) for s in stems)
    return not parts[0].startswith(".")


def load(path: str, limit: int = 0):
    """(meta, iterator of (entry, size, blocks)); reading a file to its end fails unless its checksum is the manifest's."""
    tar = members(path, limit)
    name, size, blocks = next(tar, ("", 0, None))
    if name != "meta.json" or size > META_MAX:
        refuse("the bundle does not begin with its manifest")
    meta = checked(json.loads(b"".join(blocks)))

    def summed(entry: dict, blocks):
        sha = hashlib.sha256()
        for data in blocks:
            sha.update(data)
            yield data
        if sha.hexdigest() != entry["sha256"]:
            refuse(f"checksum of {entry['path']} does not match")

    def files():
        for n, entry in enumerate(meta["files"]):
            name, size, blocks = next(tar, ("", 0, None))
            if name != f"f/{n}":
                refuse("the bundle does not hold the files its manifest names")
            yield entry, size, summed(entry, blocks)
        if next(tar, None) is not None:
            refuse("the bundle holds more files than its manifest names")

    return meta, files()


def compare(path: str, blocks) -> str:
    """What is at `path` against the bundle's file, which is read to its end: `none` there, the `same`, the bundle's and `more`, only its beginning (`less`), or `other`."""
    try:
        there = open(path, "rb")
    except FileNotFoundError:
        for _ in blocks:
            pass
        return "none"
    with there:
        short = other = False
        for data in blocks:
            if not (short or other):
                old = there.read(len(data))
                other, short = not data.startswith(old), len(old) < len(data)
        return "other" if other else "less" if short else "more" if there.read(1) else "same"


# ── what this machine lets a bundle write ────────────────────────────────────────────────────────────────────────────────
class Here:
    """What this machine's own records say of the session that arrives as `name`, and of every other one. A registry row here is that session's own earlier row only when
    the session left here by a move (its `left` mark, sessions.py; `--left` names what lib/move.sh asked the owner record about), or, once this transfer changed
    owner (`--accepted`), when this transfer wrote it. Every other row, live or retired, is another session's, and so is everything filed under its id, its name or
    its conversations."""

    def __init__(self, a, uuid: str, row: dict | None = None, carried: set[str] = frozenset()) -> None:
        self.a, self.name = a, a.name
        self.left = {a.name, *filter(None, a.left.split(","))}
        self.accepted = a.accepted == "1"
        rows = registry(a.sessions)
        self.rid = (row or {}).get("id")
        was = rows.pop(self.rid, None) if isinstance(self.rid, str) else None
        coming = {uuid, *listed(row)}
        if row is not None:
            if row.get("name") != a.name or not isinstance(self.rid, str) or not UUID.fullmatch(self.rid):
                refuse("the bundle's registry row is not this session's")
            if row.get("surface") not in (None, "", "sala", "slack"):
                refuse("the bundle's registry row has a surface that is not one")
        if was and not (self.placed(was) or self.departed(was) and (not listed(was) or coming & set(listed(was)))):
            refuse(f"the bundle names a conversation or a registry id of '{was.get('name')}' here")
        nameless = not a.sessions and a.was_here == "1"   # this machine keeps no registry: a session here is only its name
        self.own = was is not None or nameless
        self.kept = coming if nameless else set(listed(was))   # the conversations it left here with, whoever else lists them
        others = [r for r in rows.values() if not self.departed(r) and not (self.placed(r) and set(listed(r)) <= {uuid})]
        self.named = [r for r in others if a.name in (r.get("name"), *names(r))]
        for r in self.named:
            if r.get("state") == "live":
                refuse(f"'{a.name}' is a name of another session here ('{r.get('name')}')")
        ids = {uuid} | carried
        theirs = [c[0] for c in panes(a.map) if len(c) > 1 and c[1] in ids and not (c[0] in self.left and (c[0] != a.name or self.accepted))]
        for whose in theirs + [r.get("name") for r in others if ids & (set(listed(r)) - self.kept)]:
            refuse(f"the bundle names a conversation or a registry id of '{whose}' here")
        front = (row or {}).get("role") == "front" and row.get("project")
        for r in others:
            if front and r.get("state") == "live" and (r.get("role"), r.get("project")) == ("front", front):
                refuse(f"'{r.get('name')}' is the front session of {front} here")

    def departed(self, r: dict) -> bool:
        """The row of a session that left: retired with its mark, or not settled yet (the move's journal is here, and its row still stands under its old name)."""
        return r.get("name") in self.left and (bool(r.get("left")) if r.get("state") != "live" else r["name"] != self.name)

    def placed(self, r: dict) -> bool:
        return self.accepted and r.get("state") == "live" and r.get("name") == self.name

    def writes(self, entry: dict, blocks) -> bool:
        """Whether the file is to be written; a refusal when what is there is not this session's to change. Nothing is written through a link under a root."""
        root = getattr(self.a, entry["root"])
        path, parts = root, entry["path"].split("/")
        for n, part in enumerate(parts):
            path = os.path.join(path, part)
            if os.path.islink(path):
                refuse(f"{path} is a link here: a move does not write through it")
            if os.path.lexists(path) and not (os.path.isdir(path) if n < len(parts) - 1 else os.path.isfile(path)):
                refuse(f"{path} is not a {'folder' if n < len(parts) - 1 else 'file'} here")
        there = compare(path, blocks)
        if there == "none":
            if entry["root"] == "uploads" and len(parts) > 1 and os.path.exists(os.path.join(root, parts[0])):
                refuse(f"{os.path.join(root, parts[0])} is an upload folder of another session here")   # one is written whole or not at all
            return True
        if there == "same" or (there == "more" and entry["root"] != "uploads"):
            return False   # written to since, and left
        if entry["root"] == "projects":
            mine = there == "less" and conversation_of(entry) in self.kept
        else:   # a chat file under the name may be another session's that had the name
            mine = entry["root"] == "chat" and self.own and (parts[1].startswith(f"{self.rid}.") or not self.named)
        if not mine:
            refuse(f"{path} is here with other content")
        return True


def names(row: dict) -> list:
    return row["aliases"] if isinstance(row.get("aliases"), list) else []


def panes(path: str) -> list[list[str]]:
    try:
        with open(path, encoding="utf-8") as f:
            return [line.rstrip("\n").split("\t") for line in f]
    except FileNotFoundError:
        return []


def room(path: str) -> tuple[int, int]:
    """(the file system `path` is or will be on, the bytes free there)."""
    while not os.path.isdir(path):
        path = os.path.dirname(path)
    v = os.statvfs(path)
    return os.stat(path).st_dev, v.f_bavail * v.f_frsize


def fits(a, sizes: dict[str, int]) -> None:
    """Each folder can take its bytes, and `--keep-free` stays free on its disk."""
    need: dict[int, int] = {}
    for path, size in sizes.items():
        disk, free = room(path)
        need[disk] = need.get(disk, 0) + size
        if need[disk] > free - a.keep_free:
            refuse(f"not enough free disk under {path}: it needs {need[disk]} bytes, and {a.keep_free} must stay free")


def verify(a) -> list[bool]:
    """Which of the bundle's files are to be written here, once every one matched its manifest."""
    meta, files = load(a.bundle, a.max_bytes)
    if meta["name"] != a.name:
        refuse("the bundle is another session's")
    for k, what in (("uuid", "conversation"), ("xfer", "transfer")):
        if not UUID.fullmatch(meta[k]):
            refuse(f"the bundle does not name a {what} id")
    here = Here(a, meta["uuid"], meta["row"], {conversation_of(e) for e in meta["files"] if e["root"] == "projects"})
    out, sizes = [], dict.fromkeys(ROOTS, 0)
    for entry, size, blocks in files:
        out.append(here.writes(entry, blocks))
        sizes[entry["root"]] += size + 4096 if out[-1] else 0
    need = {getattr(a, r): n for r, n in sizes.items() if n}
    if a.copied:   # finish installs from a copy of the bundle, made beside it
        need[os.path.dirname(a.bundle)] = os.path.getsize(a.bundle) + 4096
    fits(a, need)
    return out


def free(a) -> None:
    Here(a, a.uuid)


def departed(a) -> None:
    rid = ((load(a.bundle)[0]["row"] if a.bundle else None) or {}).get("id")
    for i, r in registry(a.sessions).items():
        if r.get("state") != "live" and r.get("left") and (i == rid or a.uuid in listed(r)) and text(r.get("name")):
            print(r["name"])


def get(a) -> None:
    v = load(a.bundle)[0].get(a.paths[0])
    print("" if v is None else v)


def row(a) -> None:
    r = load(a.bundle)[0]["row"]
    if not r:
        raise SystemExit(1)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(r, f)


def install(a) -> None:
    """Nothing is written from a bundle with one bad member, or one that would write what is not this session's. A run that was stopped is run again: the files being
    written have the transfer's name, and a folder of uploads is put in place whole."""
    writes = verify(a)
    meta, files = load(a.bundle)
    part = PART + meta["xfer"]
    whole = os.path.join(a.uploads, part)
    if os.path.lexists(whole):
        shutil.rmtree(whole)
    written, folders = [], {}
    for n, (entry, size, blocks) in enumerate(files):
        dest = os.path.join(getattr(a, entry["root"]), entry["path"])
        written.append(dest)
        if not writes[n]:
            for _ in blocks:
                pass
            continue
        fits(a, {os.path.dirname(dest): size})
        top, _, below = entry["path"].partition("/")
        if entry["root"] == "uploads" and below:
            folders[os.path.join(whole, top)] = os.path.join(a.uploads, top)
            dest = os.path.join(whole, entry["path"])
        os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
        tmp = os.path.join(os.path.dirname(dest), f"{part}.{n}")
        if os.path.lexists(tmp):
            os.unlink(tmp)
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as f:
            for data in blocks:
                f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.utime(tmp, ns=(entry["mtime_ns"], entry["mtime_ns"]))   # the file's own time: a fresh one reads as a subagent still writing, and the session could not move on
        os.replace(tmp, dest)
    for src, dst in folders.items():
        flush(*(os.path.join(src, r) for r in files_under(src, src)))
        os.rename(src, dst)   # fails on a folder that is not empty
    if folders:
        os.rmdir(whole)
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
    for entry in load(a.bundle)[0]["files"]:
        if entry["root"] == "projects" and not hidden(conversation_of(entry)):
            src, dst = os.path.join(a.projects, entry["path"]), os.path.join(a.into, entry["path"])
            shift(src, dst)
            moved += [dst, src]
    flush(*moved)


def restore(a) -> None:
    for rel in files_under(a.from_, a.from_) if os.path.isdir(a.from_) else []:
        src, dst = os.path.join(a.from_, rel), os.path.join(a.projects, rel)
        with open(src, "rb") as f:
            if compare(dst, blocks_of(f)) == "more":
                continue   # written to since it was set aside
        shift(src, dst)
    # every folder, not only what moved now: a run stopped before this line left renames that are not flushed yet
    flush(*(os.path.join(a.projects, os.path.relpath(folder, a.from_)) for folder, _, _ in os.walk(a.from_)))


def main() -> None:
    p = argparse.ArgumentParser(prog="movebundle.py")
    verbs = {"pack": pack, "verify": verify, "free": free, "stays": stays, "departed": departed, "get": get, "row": row, "install": install, "aside": aside, "restore": restore, "held": held,
             "flush": lambda a: flush(*a.paths), "shown": shown, "shown-files": shown_files, "none-newer": none_newer}
    p.add_argument("cmd", choices=verbs)
    p.add_argument("paths", nargs="*")   # get: the key; flush: the paths; shown: the id; shown-files: the folder; none-newer: folder, file
    for opt in (*WORDS, "out", "bundle", "sessions", "projects", "chat", "uploads", "into", "outbox", "map", "left", "accepted", "was-here"):
        p.add_argument("--" + opt, default="")
    p.add_argument("--from", dest="from_", default="")
    p.add_argument("--max-bytes", type=int, default=0)
    p.add_argument("--keep-free", type=int, default=0)
    p.add_argument("--copied", action="store_true")
    a = p.parse_args()
    try:
        verbs[a.cmd](a)
    except (ValueError, EOFError, OSError, zlib.error, tarfile.TarError, RecursionError, MemoryError) as e:
        refuse(f"{a.cmd}: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
