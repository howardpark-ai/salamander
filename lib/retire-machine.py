#!/usr/bin/env python3
"""retire-machine.py: `sala retire-machine NAME [--also WORD]... [--dry-run]` (lib/retire-machine.sh; queued by `sala op retire-machine`).

A retired machine leaves no trace: every place its name lives on this box is listed in docs/machine-places.tsv (place-kind, path-or-glob, action).
The verb, in order:
  1. refuses a live machine: this box; one that holds a host role; one a machine file names while the names file does not know it (no row, no
     `# <letter> = <name>, retired` comment). A machine with a row in the names file is allowed: the step below flips that row to status `retired`
     (the row keeps its letter reserved; the machine leaves the fleet list, which is read from the file by tag). A name no file knows is a leftover to clear and is allowed.
  2. makes the plan: the names the machine goes by (NAME, its OS hostname and ssh alias from the machine files, every --also WORD), then each inventory row's hits.
  3. backs every hit up to ~/.local/state/salamander/retire-backup/<NAME>-<date>/ (the file's absolute path under it, and MANIFEST.tsv), then clears it.
  4. greps every inventory place for every name (case-insensitive, a whole name: not inside a longer one) and exits 1 while a hit remains.
--dry-run prints the plan and writes nothing. Exit 0 done (or planned) · 1 something remains, or the run stopped before finishing · 2 usage, or the fleet names file
cannot be read · 3 refused · 75 another retire-machine holds the lock. A name is at least 3 characters.
Environment: SALA_FLEET_NAMES, SALA_MACHINE_FOLLOW_MACHINES, SALA_HEARTBEAT_STATE_DIR, SALA_HEARTBEAT_LETTER, SALA_HEARTBEAT_NAME, SALA_LOG_DIR, SALA_CONFIG (the settings, passed
by the shell side), RETIRE_MACHINE_PLACES (the inventory file, for tests), RETIRE_MACHINE_SYSTEMCTL (the systemctl command, default systemctl), RETIRE_MACHINE_HOST (this box's
hostname, for tests). Standard library only."""
from __future__ import annotations

import argparse
import fcntl
import glob
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
ACTIONS = ("rm", "json-key", "words", "names-row", "host-line", "ssh-block", "toml-table")
LETTER_RE = re.compile(r"^[A-Za-z0-9]$")
MIN_NAME = 3


def valid_name(w: str) -> bool:
    return len(w) >= MIN_NAME and bool(NAME_RE.match(w))



def home() -> Path:
    return Path(os.environ.get("HOME") or "~").expanduser()


def xdg(var: str, rel: str) -> Path:
    return Path(os.environ.get(var) or home() / rel)


def machines_mod():
    sp = importlib.util.spec_from_file_location("sala_machines", HERE / "machines.py")
    mod = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(mod)
    return mod


MACHINES = machines_mod()
RETIRED_RE = MACHINES._RETIRED   # the reader's own pattern for the names file's `# <letter> = <name>, retired` line


def read_text(p) -> str | None:
    try:
        with open(p, encoding="utf-8", newline="") as f:   # newline="": a CRLF file is read as it is, so a rewrite keeps its line endings
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def atomic_write(p: Path, text: str) -> None:
    tmp = p.with_name(p.name + ".retire-tmp")
    tmp.write_text(text, encoding="utf-8")
    try:
        shutil.copymode(p, tmp)
    except OSError:
        pass
    os.replace(tmp, p)


def needle_re(needles: list[str]):
    alt = "|".join(re.escape(n) for n in sorted(needles, key=len, reverse=True))
    return re.compile(r"(?<![A-Za-z0-9_-])(?:" + alt + r")(?![A-Za-z0-9_-])", re.I)


def load_places(path: Path) -> list[tuple[str, str, str]]:
    rows = []
    for ln in (read_text(path) or "").splitlines():
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        c = ln.split("\t")
        if len(c) != 3:
            raise SystemExit(f"retire-machine: {path}: a row needs three tab-separated columns: {ln!r}")
        if c[0] == "place-kind":
            continue
        if c[2] not in ACTIONS:
            raise SystemExit(f"retire-machine: {path}: unknown action {c[2]!r} (one of {', '.join(ACTIONS)})")
        rows.append((c[0], c[1], c[2]))
    return rows


class Ctx:
    def __init__(self, name: str, also: list[str]):
        e = os.environ
        self.mod = MACHINES
        names = e.get("SALA_FLEET_NAMES") or ""
        follow = e.get("SALA_MACHINE_FOLLOW_MACHINES") or None
        self.paths = self.mod.paths(names or None, follow)
        known: dict = {}
        self.machines = self.mod.machine_list(names or None, follow, also=known) if names else []
        self.name = name
        self.also = also
        self.known = known
        key = {name.lower(), *[a.lower() for a in also]}
        self.entry = next((m for m in self.machines if key & known[m["name"].casefold()]), None)
        self.skipped: list[str] = []
        self.needles: list[str] = []
        for n in [name, *( [self.entry["hostname"], self.entry["ssh"], *sorted(known[self.entry["name"].casefold()])] if self.entry else [] ), *also]:
            if n and not valid_name(n):
                self.skipped.append(f"ignored the name {n!r} the machine files give: it is not a name of {MIN_NAME} or more letters, digits, . _ -")
            elif n and n.lower() not in [x.lower() for x in self.needles]:
                self.needles.append(n)
        self.letter = (self.entry or {}).get("letter", "") or ""
        if self.letter and not LETTER_RE.match(self.letter):
            self.skipped.append(f"ignored the board letter {self.letter!r} the machine files give: it is not one letter or digit")
            self.letter = ""
        self.bases = {
            "heartbeat_state": e.get("SALA_HEARTBEAT_STATE_DIR") or str(home() / ".local/state/salamander/fleet"),
            "log_dir": e.get("SALA_LOG_DIR") or str(home() / ".claude"),
            "follow_state": e.get("MACHINE_FOLLOW_STATE") or str(xdg("XDG_STATE_HOME", ".local/state") / "machine-follow"),
            "systemd_user": str(xdg("XDG_CONFIG_HOME", ".config") / "systemd/user"),
            "config": e.get("SALA_CONFIG") or str(home() / ".config/salamander/config"),
        }
        for k in ("fleet_names", "candidates", "ssh", "holds", "follow"):
            p = self.paths.get(k)
            self.bases[k] = str(p) if p else ""

    def this_box(self) -> set[str]:
        out = {socket.gethostname().lower(), socket.gethostname().split(".")[0].lower()}
        if os.environ.get("RETIRE_MACHINE_HOST"):
            out.add(os.environ["RETIRE_MACHINE_HOST"].lower())
        if os.environ.get("SALA_HEARTBEAT_NAME"):
            out.add(os.environ["SALA_HEARTBEAT_NAME"].lower())
        # the names file's row for this box's hostname gives its fleet name
        for r in self.name_rows():
            if r["hostname"].lower() in out:
                out.add(r["name"].lower())
        return out

    def name_rows(self) -> list[dict]:
        """the live rows of the names file as the shared reader (lib/machines.py) reads them: letterless rows and the status column included"""
        return [m for m in self.machines if "fleet-names.tsv" in m["sources"] and not m["retired"] and m["hostname"]]

    def retired_names(self) -> set[str]:
        return {m["name"].lower() for m in self.machines if m["retired"]}

    def names_problem(self) -> str:
        """why the fleet names file cannot be trusted to tell a live machine from a retired one, or ''"""
        if not os.environ.get("SALA_FLEET_NAMES"):
            return "SALA_FLEET_NAMES is not set, so there is no way to tell a live machine from a retired one; set it in the sala config"
        p = self.bases["fleet_names"]
        txt = read_text(p) if p else None
        if txt is None:
            return f"the fleet names file {p} cannot be read, so there is no way to tell a live machine from a retired one"
        if not txt.strip():
            return f"the fleet names file {p} is empty, so there is no way to tell a live machine from a retired one"
        return ""

    def refusal(self) -> str:
        low = [n.lower() for n in self.needles]
        if set(low) & self.this_box():
            return "that is this box"
        words = {self.name.lower(), *[a.lower() for a in self.also]}
        rows = self.mod.names_rows(self.bases["fleet_names"])
        for m in self.machines:
            if m["retired"] or "fleet-names.tsv" not in m["sources"]:
                continue
            own = {v.lower() for r in rows if r["name"].casefold() == m["name"].casefold() for v in (r["name"], r["hostname"])}
            known = self.known[m["name"].casefold()]
            if self.name.lower() in known - own or (words & known and not words & own):
                return f"the machine files join it to the live machine {m['name']} only as another of its names; name that machine to retire it"
        for m in self.machines:
            if m["roles"] and {m["name"].lower(), m["hostname"].lower(), m["ssh"].lower()} & set(low):
                return f"it holds the host role {', '.join(m['roles'])} in the host record"
        if self.name.lower() not in self.retired_names() and any("fleet-names.tsv" not in m["sources"] and {m["name"].lower(), m["hostname"].lower(), m["ssh"].lower()} & set(low) for m in self.machines):
            return "the machine files name it and the fleet names file does not know it (a row with status retired, or `# <letter> = <name>, retired`)"
        return ""

    def live_letters(self) -> set[str]:
        low = {n.lower() for n in self.needles}   # the machine being retired holds its own letter no longer: its row is flipped in this run
        return ({r["letter"].lower() for r in self.name_rows() if r["name"].lower() not in low and r["hostname"].lower() not in low} | {os.environ.get("SALA_HEARTBEAT_LETTER", "").lower()}) - {""}

    def expand(self, tmpl: str, is_glob: bool = False) -> tuple[list[str], str]:
        """the paths a template stands for, and the reason it stands for none; is_glob escapes each substituted part"""
        esc = glob.escape if is_glob else (lambda s: s)
        t = tmpl
        for k, v in self.bases.items():
            if "{" + k + "}" in t:
                if not v:
                    return [], f"{k} is not set"
                t = t.replace("{" + k + "}", esc(v))
        if "{letter}" in t:
            if not self.letter:
                return [], "no board letter is known for it"
            if self.letter.lower() in self.live_letters():
                return [], f"letter {self.letter} is held by a live machine or this box"
            t = t.replace("{letter}", esc(self.letter))
        outs = [t.replace("{needle}", esc(n)) for n in self.needles] if "{needle}" in t else [t]
        return list(dict.fromkeys(outs)), ""

    def rm_roots(self, rows) -> list[Path]:
        """the folders the inventory's rm rows live under: the base each rm template starts with"""
        roots = []
        for _, tmpl, action in rows:
            m = re.match(r"^\{(\w+)\}", tmpl)
            if action == "rm" and m and self.bases.get(m.group(1)):
                roots.append(Path(os.path.abspath(self.bases[m.group(1)])))
        return roots


def hits_rm(pattern: str) -> list[str]:
    return sorted(p for p in glob.glob(pattern) if os.path.lexists(p))


def row_status(ln: str) -> str | None:
    """the status ("active" or "retired") of a names-file row, read by the shared parser in lib/machines.py; None for a comment, a blank or a row it skips"""
    for kind, *f in MACHINES._names_items([ln.rstrip("\n")]):
        if kind == "row":
            return f[3]
    return None


def grep_lines(path: str, rx, skip_retired_comment: bool = False) -> list[str]:
    txt = read_text(path)
    if txt is None:
        return []
    out = []
    for ln in txt.splitlines():
        if skip_retired_comment and (RETIRED_RE.match(ln) or row_status(ln) == "retired"):
            continue
        if rx.search(ln):
            out.append(ln)
    return out


# ---- the clearers: each takes the text and returns the new text -------------------------------------------------

def clear_words(txt: str, needles: list[str]) -> str:
    low = {n.lower() for n in needles}
    out = []
    for ln in txt.splitlines(keepends=True):
        m = re.match(r"^(\s*(?:export\s+)?SALA_FLEET_HOSTS=[\"']?)([^\"'#\n]*)(.*)$", ln, re.S)
        if m:
            kept = [w for w in m.group(2).split() if w.lower() not in low]
            ln = m.group(1) + " ".join(kept) + m.group(3)
        out.append(ln)
    return "".join(out)


def clear_names_rows(txt: str, needles: list[str]) -> str:
    """flip the status column of each live row whose OS hostname or fleet name is a needle to `retired`; the row stays (it reserves its letter)"""
    low = {n.lower() for n in needles}
    out = []
    for ln in txt.splitlines(keepends=True):
        if row_status(ln) == "active":
            body = ln.rstrip("\r\n")
            nl = ln[len(body):]   # the line ending as found (LF, CRLF or none)
            c = body.split("\t")
            if c[0].strip().lower() in low or c[1].strip().lower() in low:
                c = (c + [""] * 4)[:max(len(c), 4)]
                c[3] = "retired"
                ln = "\t".join(c) + nl
        out.append(ln)
    return "".join(out)


def clear_host_lines(txt: str, needles: list[str]) -> str:
    low = {n.lower() for n in needles}
    out = []
    for ln in txt.splitlines(keepends=True):
        w = ln.split("#", 1)[0].split()
        if len(w) >= 2 and w[0] == "host" and w[1].lower() in low:
            continue
        out.append(ln)
    return "".join(out)


def clear_ssh_blocks(txt: str, needles: list[str]) -> str:
    low = {n.lower() for n in needles}
    lines = txt.splitlines(keepends=True)
    heads = [i for i, ln in enumerate(lines) if re.match(r"^\s*(host|match)\s", ln, re.I)]
    drop: set[int] = set()
    for k, i in enumerate(heads):
        end = heads[k + 1] if k + 1 < len(heads) else len(lines)
        w = lines[i].split("#", 1)[0].split()
        if w[0].lower() != "host":
            continue
        aliases = w[1:]
        # only the Host alias decides: a block whose HostName alone matches stays, and the check reports its line as a hit left
        rest = [a for a in aliases if a.lower() not in low]
        matched = len(rest) != len(aliases)
        if matched and not rest:
            drop.update(range(i, end))
        elif matched:
            nl = "\n" if lines[i].endswith("\n") else ""
            lines[i] = re.match(r"^\s*", lines[i]).group(0) + w[0] + " " + " ".join(rest) + nl
    return "".join(ln for i, ln in enumerate(lines) if i not in drop)


def clear_toml_tables(txt: str, needles: list[str]) -> str:
    low = {n.lower() for n in needles}
    lines = txt.splitlines(keepends=True)
    heads = [i for i, ln in enumerate(lines) if re.match(r"^\s*\[", ln)]
    drop: set[int] = set()
    for k, i in enumerate(heads):
        end = heads[k + 1] if k + 1 < len(heads) else len(lines)
        h = lines[i].split("#", 1)[0].strip()
        m = re.match(r"^\[machines\.(?:\"([^\"]+)\"|([^\].\s]+))(?:\..*)?\]$", h)
        hit = bool(m and (m.group(1) or m.group(2)).lower() in low)
        if h == "[[hosts]]":
            for ln in lines[i + 1:end]:
                mm = re.match(r"^\s*(host|name)\s*=\s*[\"']([^\"']+)[\"']", ln)
                if mm and mm.group(2).lower() in low:
                    hit = True
        if hit:
            drop.update(range(i, end))
    return "".join(ln for i, ln in enumerate(lines) if i not in drop)


def clear_json_key(txt: str, needles: list[str]) -> str:
    low = {n.lower() for n in needles}
    try:
        d = json.loads(txt)
    except ValueError:
        return txt
    if not isinstance(d, dict):
        return txt
    d = {k: v for k, v in d.items() if str(k).lower() not in low}
    return json.dumps(d, indent=1, sort_keys=True) + "\n"


CLEARERS = {"words": clear_words, "names-row": clear_names_rows, "host-line": clear_host_lines, "ssh-block": clear_ssh_blocks,
            "toml-table": clear_toml_tables, "json-key": clear_json_key}


# ---- the plan ------------------------------------------------------------------------------------------------------

def plan(ctx: Ctx, rows, rx):
    """[(kind, action, path, hits)] and the notes of skipped rows. hits: for rm the paths that exist, else the matching lines."""
    items, notes = [], list(ctx.skipped)
    for kind, tmpl, action in rows:
        paths, why = ctx.expand(tmpl, is_glob=(action == "rm"))
        if why:
            notes.append(f"skipped {kind} ({tmpl}): {why}")
            continue
        for p in paths:
            if action == "rm":
                if re.search(r"\{|\}", p):
                    continue
                for h in hits_rm(p):
                    items.append((kind, action, h, [h]))
            else:
                hs = grep_lines(p, rx, skip_retired_comment=(action == "names-row"))
                if hs:
                    items.append((kind, action, p, hs))
    return items, notes


def safe_rm_target(p: str, roots: list[Path]) -> bool:
    rp = Path(os.path.abspath(p))
    return len(rp.parts) >= 4 and rp != home() and any(r != rp and r in rp.parents for r in roots)


def backup_dir(name: str) -> Path:
    root = home() / ".local/state/salamander/retire-backup"
    d = root / f"{name}-{datetime.now().strftime('%Y-%m-%d')}"
    if d.exists():
        d = root / f"{name}-{datetime.now().strftime('%Y-%m-%d-%H%M%S')}"
    return d


def backup(src: str, dest_root: Path) -> None:
    dst = dest_root / os.path.abspath(src).lstrip("/")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if os.path.islink(src):
        os.symlink(os.readlink(src), dst)
    elif os.path.isdir(src):
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst)


def systemctl(*args: str) -> None:
    cmd = os.environ.get("RETIRE_MACHINE_SYSTEMCTL") or "systemctl"
    try:
        subprocess.run([cmd, "--user", *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        print(f"retire-machine: warning: `{cmd} --user {' '.join(args)}` did not run", file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sala retire-machine", add_help=False)
    ap.add_argument("name", nargs="?")
    ap.add_argument("--also", action="append", default=[])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        print("usage: sala retire-machine NAME [--also WORD]... [--dry-run]", file=sys.stderr)
        return 2
    if a.help or not a.name:
        print("usage: sala retire-machine NAME [--also WORD]... [--dry-run]", file=sys.stderr)
        return 2
    for w in [a.name, *a.also]:
        if not valid_name(w):
            print(f"retire-machine: '{w}' is not a machine name (at least {MIN_NAME} characters: letters, digits, . _ -)", file=sys.stderr)
            return 2
    places = Path(os.environ.get("RETIRE_MACHINE_PLACES") or HERE.parent / "docs/machine-places.tsv")
    if not places.is_file():
        print(f"retire-machine: the inventory {places} is not there", file=sys.stderr)
        return 2
    rows = load_places(places)
    ctx = Ctx(a.name, a.also)
    why = ctx.names_problem()
    if why:
        print(f"retire-machine: {why}; nothing was changed", file=sys.stderr)
        return 2
    why = ctx.refusal()
    if why:
        print(f"retire-machine: refused: {a.name}: {why}", file=sys.stderr)
        return 3
    rx = needle_re(ctx.needles)
    items, notes = plan(ctx, rows, rx)
    print(f"retire-machine {a.name}: goes by {', '.join(ctx.needles)}" + (f"; board letter {ctx.letter}" if ctx.letter else "; no board letter known"))
    for kind, action, p, hs in items:
        print(f"  {kind}: {p} ({action}: {len(hs)} hit{'s' if len(hs) != 1 else ''})")
    for n in notes:
        print(f"  {n}")
    if not items:
        print("  nothing to clear")
    if a.dry_run:
        print(f"retire-machine: dry run, nothing written; a run would back the hits up to {backup_dir(a.name)}")
        return 0

    lockdir = home() / ".local/state/salamander/retire-backup"
    lockdir.mkdir(parents=True, exist_ok=True)
    lock = open(lockdir / ".lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("retire-machine: another retire-machine is running", file=sys.stderr)
        return 75
    dest = backup_dir(a.name)
    roots = ctx.rm_roots(rows)
    units_touched = False
    mf = None
    cur = None
    try:
        for kind, action, p, hs in items:
            cur = p
            if action == "rm" and not safe_rm_target(p, roots):
                print(f"retire-machine: refusing to remove {p} (not under a folder the inventory names)", file=sys.stderr)
                continue
            backup(p, dest)
            if mf is None:
                mf = open(dest / "MANIFEST.tsv", "w", encoding="utf-8")
                mf.write("place-kind\tpath\taction\thits\n")
            mf.write(f"{kind}\t{p}\t{action}\t{len(hs)}\n")
            mf.flush()
            if action == "rm":
                if kind.startswith("systemd") and p.endswith(".service"):
                    systemctl("stop", os.path.basename(p))
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    try:
                        os.unlink(p)
                    except OSError:
                        pass
                units_touched = units_touched or kind.startswith("systemd")
            else:
                txt = read_text(p)
                new = CLEARERS[action](txt, ctx.needles) if txt is not None else None
                if new is not None and new != txt:
                    atomic_write(Path(p), new)
    except Exception as e:
        print(f"retire-machine: stopped at {cur}: {e}; the run did not finish, so places after it were not cleared (backups so far are in {dest}); run it again", file=sys.stderr)
        if mf:
            mf.close()
        if units_touched:
            systemctl("daemon-reload")
        return 1
    if mf:
        mf.close()
        print(f"retire-machine: backed up to {dest}")
    if units_touched:
        systemctl("daemon-reload")

    # the check: a grep-count of every name over every inventory place, as the clearing left it
    left, _ = plan(ctx, rows, rx)
    for kind, _action, p, hs in left:
        print(f"  remains: {kind}: {p} ({len(hs)} hit{'s' if len(hs) != 1 else ''})", file=sys.stderr)
    total = sum(len(h) for _, _, _, h in left)
    print(f"retire-machine: {total} hit{'s' if total != 1 else ''} remain over {len(rows)} inventory rows")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
