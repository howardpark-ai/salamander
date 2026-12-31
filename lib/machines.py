#!/usr/bin/env python3
"""machines.py: the fleet's machines as plain data (`sala machines`, `sala host`, the web Machines tab; docs/subcommands.md).

The machines are spread over a few files the owner keeps by hand, in one data folder (the one that holds the fleet names file, SALA_FLEET_NAMES):

  fleet-names.tsv                        <os hostname> TAB <fleet name> TAB <board letter> [TAB <status> [TAB <tags>]]; the letter is `-` (or empty) for a machine
                                         with no board letter, the status `active` (or absent) or `retired`, the tags a comma list (`-` for none; `no-figures`: the Machines tab shows no CPU or memory for it); further columns are ignored.
                                         A comment line `# <letter> = <fleet name>, retired ...` also marks a machine retired and reserves its letter
  claude/tailnet-route/candidates.conf   `host <hostname> <ipv4> <ipv6>` lines (the tailnet's hosts and their addresses)
  ssh/fleet.conf                         ssh `Host <alias>` blocks
  claude/host-move/machine-holds.toml    `[[hosts]]` records (role, host, name): which machine hosts sala (`sala-host`) and stackshot (`stackshot-host`)
  claude/machine-follow/machines.toml    `[machines.<hostname>]` tables (SALA_MACHINE_FOLLOW_MACHINES names it; it never moved)
  claude/host-move/machine_holds.py      the reader and writer of the host record (`host ROLE`, `set-host ROLE HOST`), run by `sala host`

`machine_list()` reads the first five, read-only, and returns one entry per machine, whichever of the files name it: a machine present in one file and
missing from another is listed with the missing parts empty, never an error; a file that is not there or cannot be read counts as empty. An entry:

  name       the fleet name (the file's second column), else the name the first file that lists the machine gives it
  hostname   the OS hostname: the names file's first column, else the candidates' (`hostname -s` there), else the holds' or the follow list's, else ""
  letter     the board letter, "" for a machine with none
  ssh        the ssh alias of its `Host` block, "" for none
  addresses  [ipv4, ipv6] from candidates.conf, [] for none
  roles      the host roles it holds, from `[[hosts]]`: "sala-host", "stackshot-host"
  retired    true where the names file says so (the status column, or its comment line for the machine's letter)
  sources    the files it came from, in the order above: fleet-names.tsv, candidates.conf, fleet.conf, machine-holds.toml, machines.toml
  tags       the names file's tags column as a list ([] for none; a `-` is none); `fleet-hosts` reads `sala-fleet-host`

A second, separate call adds readings to each entry (`read_with_readings`: what the heartbeat posts and `sala machines --json` prints; `machine_list()` itself runs no program, so the
web tab and `sala host` are untouched). Four keys, after the ones above, each optional for a reader (absent or null means unknown):

  online     true / false / null: the tailnet shows the machine connected at the reading (`tailscale status --json`, run on this box: no ssh, no network of its own); null = no reading
  last_seen  epoch seconds of the last moment the tailnet knew the machine online, or null (null while it is online, and when unknown)
  versions   {text: text}, at most 16 entries: what sala read on the machine itself, so only on the box making the reading ({"claude": ..., "sala": <short commit>}); {} = sala read nothing
  checked    epoch seconds the entry was read; an entry whose `checked` is older than the post that carries it is stale

The machines are in the names file's order (retired ones after the others), then those only the other files name, in the order the files are read. Names meet
without regard to case, and a hostname the names file lists (`HOST-OS10`) meets its fleet name.

A machine under two names (a rename, with some files still on the old one) is one entry only on evidence that both names reach it: the aliases of one ssh `Host`
block that names a HostName and that no other block tells apart, and, where the caller reads the tailnet (`status=`: the Machines tab, the health job,
`sala machines`), the names that reach one tailnet node (by address, or by a name no other node has). A board letter is no evidence, two rows of the names file
are two machines, and a retired one joins nothing. No list of former names is kept. Standard library only; nothing is ever written here.
The names file has this one parser (`_names_items`): `machine_list`, `names_rows(path)` (its rows alone, for the heartbeat) and `machines.py retired` / `fleet-hosts` / `self HOSTNAME`
(a box's own row as `<fleet name> TAB <letter>`) / `letter FLEETNAME` (what the shell side and the heartbeat ask) all read it, so no other code splits that file's lines.
`shared ...` (and `shared_lists`) read the session lists of the other machines one sala runs on (SALA_SHARED_MACHINES).
`python3 lib/machines.py list [--json]` and `host ...` are what the two CLI verbs run; the paths come from SALA_FLEET_NAMES and SALA_MACHINE_FOLLOW_MACHINES
in the environment (the shell side passes sala's settings), and MACHINE_HOLDS_TOML, MACHINE_HOLDS_CANDIDATES (else TNR_CONF) move the two files the holds script
itself lets the environment move, so the verbs and the script always read the same ones."""
from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import tomllib
from collections import Counter
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path

NAMES_FILE = "fleet-names.tsv"
CANDIDATES_FILE = "candidates.conf"
SSH_FILE = "fleet.conf"
HOLDS_FILE = "machine-holds.toml"
FOLLOW_FILE = "machines.toml"
SCRIPT_FILE = "machine_holds.py"
LAYOUT = {   # where each file is, relative to the data folder (the folder of the fleet names file)
    "candidates": "claude/tailnet-route/candidates.conf",
    "ssh": "ssh/fleet.conf",
    "holds": "claude/host-move/machine-holds.toml",
    "follow": "claude/machine-follow/machines.toml",
    "script": "claude/host-move/machine_holds.py",
}
ROLES = ("sala-host", "stackshot-host")
KEYS = ("name", "hostname", "letter", "ssh", "addresses", "roles", "retired", "sources", "tags")
READING_KEYS = ("online", "last_seen", "versions", "checked")   # what `read_with_readings` adds after KEYS on each entry, in this order
SCHEMA = 1
MAX_VERSIONS = 16               # a row's `versions` holds at most this many entries
TAILSCALE_TIMEOUT = 10          # seconds `tailscale status --json` may take
_RETIRED = re.compile(r"#\s*([A-Za-z0-9])\s*=\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*,\s*retired\b")


_LOGGED: set[str] = set()


def _log_once(msg: str) -> None:
    """One line on stderr per distinct message and process: a bad row of the names file is said, never repeated and never fatal."""
    if msg not in _LOGGED:
        _LOGGED.add(msg)
        print("machines: " + msg, file=sys.stderr)


def _path(v) -> Path | None:
    return Path(str(v)).expanduser() if v else None


def paths(fleet_names=None, follow=None) -> dict[str, Path | None]:
    """Where each file is: the names file as given, the others beside it (LAYOUT), the follow list as given when it is (SALA_MACHINE_FOLLOW_MACHINES),
    and the two files the holds script lets the environment move as the script reads them. A key is None when nothing names a place for it."""
    names = _path(fleet_names)
    base = names.parent if names else None
    out: dict[str, Path | None] = {"fleet_names": names}
    for k, rel in LAYOUT.items():
        out[k] = base / rel if base else None
    if follow:
        out["follow"] = _path(follow)
    holds_env = os.environ.get("MACHINE_HOLDS_TOML")
    cand_env = os.environ.get("MACHINE_HOLDS_CANDIDATES") or os.environ.get("TNR_CONF")
    if holds_env:
        out["holds"] = _path(holds_env)
    if cand_env:
        out["candidates"] = _path(cand_env)
    return out


def _lines(p: Path | None) -> list[str] | None:
    """The lines of a text file; None when there is no path, no file or it cannot be read."""
    if p is None:
        return None
    try:
        return p.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None


def _toml(p: Path | None) -> dict | None:
    if p is None:
        return None
    try:
        with open(p, "rb") as f:
            return tomllib.load(f)
    except (OSError, ValueError):
        return None


class _Book:
    """The machines found so far, met by lower-cased name; an alias (an OS hostname) leads to its fleet name's entry."""

    def __init__(self) -> None:
        self.by: dict[str, dict] = {}
        self.alias: dict[str, str] = {}
        self.missed: list[str] = []    # the files that were named and could not be
        self.also: dict[str, set[str]] = {}   # key -> every name the machine was met under, lower-cased
        self.targets: dict[str, set[str]] = {}   # ssh alias, lower-cased -> the HostName its block names

    def key(self, name: str) -> str:
        return self.alias.get(name.lower(), name.lower())

    def get(self, name: str, source: str) -> dict:
        key = self.key(name)
        e = self.by.get(key)
        if e is None:
            e = self.by[key] = {"name": name, "hostname": "", "letter": "", "ssh": "", "addresses": [], "roles": [], "retired": False, "sources": [], "tags": []}
        self.also.setdefault(key, set()).add(name.lower())
        if source not in e["sources"]:
            e["sources"].append(source)
        return e

    def names(self, key: str) -> set[str]:
        return self.also[key] | _row_names(self.by[key])

    def join(self, keep: str, other: str) -> None:
        """`other` is the machine `keep` under another name: one entry from the two, with `keep`'s values where it has them."""
        e, o = self.by[keep], self.by.pop(other)
        for k in ("hostname", "letter", "ssh", "addresses", "tags"):
            e[k] = e[k] or o[k]
        for k in ("roles", "sources"):
            e[k] += [v for v in o[k] if v not in e[k]]
        self.also[keep] |= self.also.pop(other) | _row_names(o)
        self.alias.update({a: keep for a, k in self.alias.items() if k == other})
        self.alias[other] = keep


def _names_items(lines: list[str]):
    """The one parser of the names file's lines, in file order. A `# <letter> = <name>, retired` comment gives ("comment", letter, name); a row gives
    ("row", hostname, name, letter, status, tags): cells trimmed, letter "" for `-`, status "active" or "retired" (an unknown one is active, said once), tags a list.
    A row with fewer than three columns or no fleet name is skipped and said once; any other comment or blank line gives nothing."""
    for ln in lines:
        if not ln.strip():
            continue
        if ln.startswith("#"):
            m = _RETIRED.match(ln)
            if m:
                yield "comment", m.group(1), m.group(2)
            continue
        c = [x.strip() for x in ln.split("\t")]   # tab-separated, as the shell side and the web tab read it
        if len(c) < 3 or not c[1]:
            _log_once("fleet names file: row skipped (needs hostname, fleet name and letter columns): %r" % ln[:60])
            continue
        status = c[3].lower() if len(c) > 3 else ""
        if status not in ("", "active", "retired"):
            _log_once("fleet names file: unknown status %r for %s, treated as active" % (c[3], c[1]))
        tags = [t for t in (x.strip() for x in c[4].split(",")) if t and t != "-"] if len(c) > 4 else []   # `-` is none, as in the letter column
        yield "row", c[0], c[1], "" if c[2] == "-" else c[2], "retired" if status == "retired" else "active", tags


def names_rows(fleet_names) -> list[dict]:
    """The names file's rows (no comment, no other file) as {hostname, name, letter, status, tags}, in file order; [] for no path or a file that cannot be read.
    What the shell side and the heartbeat read of the names file goes through here or through machine_list, never through a parser of their own."""
    return [dict(zip(("hostname", "name", "letter", "status", "tags"), f, strict=False)) for kind, *f in _names_items(_lines(_path(fleet_names)) or []) if kind == "row"]


def machine_list(fleet_names=None, follow=None, *, candidates=None, ssh=None, holds=None, status: dict | None = None,
                 also: dict | None = None) -> list[dict]:
    """Every machine the files name, as the entries described at the top of this file. `fleet_names` and `follow` are paths (or None); the other three
    default to the places beside the names file (paths()). `status` (`tailnet_status()`) also joins the names that reach one tailnet node; `also`, a dict
    when given, is filled with every name of each entry (its name, casefolded -> the set, lower-cased). Never raises for a missing or malformed file."""
    return read_list(fleet_names, follow, candidates=candidates, ssh=ssh, holds=holds, status=status, also=also)[0]


def read_list(fleet_names=None, follow=None, *, candidates=None, ssh=None, holds=None, status: dict | None = None,
              also: dict | None = None) -> tuple[list[dict], list[str]]:
    """`machine_list` and, with it, the files that were named and could not be read (the file names, as `sala machines` says them): what the heartbeat posts to stackshot
    (lib/machinespost.py) and `sala machines --json` carries as `not_read`. The one reader; nothing else builds the list."""
    p = paths(fleet_names, follow)
    for k, v in (("candidates", candidates), ("ssh", ssh), ("holds", holds)):
        if v is not None:
            p[k] = _path(v)
    return _list(p, status, also)


_ROUTE_KEYS = ("hostname", "port", "user", "proxyjump", "proxycommand", "remotecommand")   # the ssh settings that pick where a connection ends


def _ssh_blocks(lines: list[str]):
    """Each `Host` block of an ssh file as (its aliases without the patterns, whether they all reach one machine, the HostName it names, lower-cased). They do when the block names a HostName and
    every block that sets something applies to all of them or to none: another block can give one alias its own port, user or jump host, and one gateway then
    leads to two machines. So can `%n`, which differs by alias, in a setting that picks where the connection goes."""
    blocks: list[tuple[str, list[str], list[list[str]]]] = [("host", ["*"], [])]   # (host or match, the line's words, its settings); first, those above every line
    for ln in lines:
        w = ln.split("#", 1)[0].replace("=", " ").split()
        if not w:
            continue
        if w[0].lower() in ("host", "match"):
            blocks.append((w[0].lower(), w[1:] if w[0].lower() == "host" else [x for v in w[1:] for x in v.split(",")], []))
        else:
            blocks[-1][2].append([w[0].lower(), *w[1:]])

    def applies(patterns: list[str], alias: str) -> bool:
        return any(fnmatchcase(alias, p) for p in patterns) and not any(p[:1] == "!" and fnmatchcase(alias, p[1:]) for p in patterns)

    for kind, words, settings in blocks:
        names = [a for a in words if not any(ch in a for ch in "*?!")] if kind == "host" else []
        if not names:
            continue
        one = any(x[0] == "hostname" and len(x) > 1 and "%" not in x[1] for x in settings)
        for _, patterns, other in blocks:
            hit = {applies(patterns, a) for a in names}
            if other and (len(hit) > 1 or True in hit and any(x[0] in _ROUTE_KEYS and "%n" in v for x in other for v in x)):
                one = False
        yield names, one, {x[1].lower().rstrip(".") for x in settings if x[0] == "hostname" and len(x) > 1 and "%" not in x[1]}


def _addresses(values) -> set[str]:
    out = set()
    for v in values if isinstance(values, list) else []:
        try:
            out.add(str(ipaddress.ip_address(str(v).split("/")[0])))
        except ValueError:
            pass
    return out


def _node_targets(node: dict) -> set[str]:
    """what an ssh HostName can say to reach this node: its names, its full DNS name, its addresses"""
    return _node_names(node) | {str(node.get("DNSName") or "").rstrip(".").lower()} | _addresses(node.get("TailscaleIPs"))


def _join_nodes(b: _Book, status: dict) -> None:
    """Join the entries that reach one tailnet node: by its addresses (which a rename keeps), else by a name no other node answers to (its HostName and DNS
    label can be the old and the new one; two machines can share an OS HostName). An entry that reaches two nodes joins nothing, two rows of the names file
    stay two machines, and a retired one joins nothing. A name alone does not take a machine outside the names file whose ssh HostName leads somewhere else."""
    peers = status.get("Peer")
    nodes = [n for n in [status.get("Self"), *(peers.values() if isinstance(peers, dict) else [])] if isinstance(n, dict)]
    count = Counter(name for n in nodes for name in _node_names(n))
    live = [k for k, e in b.by.items() if not e["retired"]]
    hits = {}
    for k in live:
        mine = _addresses(b.by[k]["addresses"])
        found = [i for i, n in enumerate(nodes) if mine & _addresses(n.get("TailscaleIPs"))]
        if not found:
            named = [i for i, n in enumerate(nodes) if any(count[x] == 1 for x in b.names(k) & _node_names(n))]
            targets = set().union(*(b.targets.get(x, set()) for x in b.also[k]))
            if targets and NAMES_FILE not in b.by[k]["sources"]:   # off the tailnet under a name one of its nodes has
                named = [i for i in named if targets & _node_targets(nodes[i])]
            found = named
        hits[k] = found[0] if len(found) == 1 else None
    for i, node in enumerate(nodes):
        members = [k for k in live if k in b.by and hits[k] == i]
        if len(members) < 2:
            continue
        listed = [k for k in members if NAMES_FILE in b.by[k]["sources"]]
        label = str(node.get("DNSName") or "").split(".")[0].lower()
        named = [k for k in listed or members if label in b.names(k)]
        if len(listed) > 1 and len(named) != 1:   # which row the other names belong to is a guess
            continue
        keep = listed[0] if len(listed) == 1 else (named or members)[0]
        for k in members:
            if k != keep and k not in listed:
                b.join(keep, k)


def _list(p: dict, status: dict | None = None, also: dict | None = None) -> tuple[list[dict], list[str]]:
    b = _Book()

    def seen(label: str, ok: bool, path) -> None:
        if not ok and path is not None:
            b.missed.append(label)

    # fleet-names.tsv: <os hostname> <fleet name> <letter>; the retired comment reserves a letter
    lines = _lines(p.get("fleet_names"))
    seen(NAMES_FILE, lines is not None, p.get("fleet_names"))
    for kind, *f in _names_items(lines or []):
        if kind == "comment":
            letter, name = f
            e = b.get(name, NAMES_FILE)
            e["letter"], e["retired"] = e["letter"] or letter, True
            continue
        host, name, letter, state, tags = f
        e = b.get(name, NAMES_FILE)
        e["hostname"], e["letter"] = e["hostname"] or host, e["letter"] or letter
        e["retired"] = e["retired"] or state == "retired"
        if tags and not e["tags"]:
            e["tags"] = tags
        if host:
            b.alias.setdefault(host.lower(), b.key(name))
            b.also[b.key(name)].add(host.lower())
    # a retired machine goes after the others: the order of the names file's rows, then the reserved letters
    order = [k for k, e in b.by.items() if not e["retired"]] + [k for k, e in b.by.items() if e["retired"]]
    b.by = {k: b.by[k] for k in order}

    # candidates.conf: `host <hostname> <ipv4> <ipv6>`
    lines = _lines(p.get("candidates"))
    seen(CANDIDATES_FILE, lines is not None, p.get("candidates"))
    for ln in lines or []:
        w = ln.split("#", 1)[0].split()
        if len(w) == 4 and w[0] == "host":
            e = b.get(w[1], CANDIDATES_FILE)
            e["hostname"] = e["hostname"] or w[1]
            e["addresses"] = [w[2], w[3]]

    # ssh/fleet.conf: `Host <alias> ...` (a pattern is no machine)
    lines = _lines(p.get("ssh"))
    seen(SSH_FILE, lines is not None, p.get("ssh"))
    for names, one, targets in _ssh_blocks(lines or []):
        for a in names:
            b.targets.setdefault(a.lower(), set()).update(targets)
        # the other names of this Host block are the machine its first known one names; a retired name is no evidence for another
        if one and not any(b.by.get(b.key(a), {}).get("retired") for a in names):
            known = [b.key(a) for a in names if b.key(a) in b.by]
            main = next((k for k in known if NAMES_FILE in b.by[k]["sources"]), known[0] if known else b.key(names[0]))
            for a in names:
                k = b.key(a)
                if k == main:
                    continue
                if k not in b.by:
                    b.alias[a.lower()] = main
                elif main in b.by and NAMES_FILE not in b.by[k]["sources"]:
                    b.join(main, k)
        for a in names:
            e = b.get(a, SSH_FILE)
            e["ssh"] = a if a.lower() == e["name"].lower() else e["ssh"] or a

    # machine-holds.toml: the [[hosts]] records
    doc = _toml(p.get("holds"))
    seen(HOLDS_FILE, doc is not None, p.get("holds"))
    for h in (doc or {}).get("hosts", []) if isinstance((doc or {}).get("hosts", []), list) else []:
        if isinstance(h, dict) and isinstance(h.get("host"), str) and h["host"]:
            e = b.get(h["host"], HOLDS_FILE)
            e["hostname"] = e["hostname"] or h["host"]
            if h.get("role") in ROLES and h["role"] not in e["roles"]:
                e["roles"].append(h["role"])

    # machine-follow's machines.toml: [machines.<hostname>]
    doc = _toml(p.get("follow"))
    seen(FOLLOW_FILE, doc is not None, p.get("follow"))
    ms = (doc or {}).get("machines")
    for name in ms if isinstance(ms, dict) else []:
        e = b.get(str(name), FOLLOW_FILE)
        e["hostname"] = e["hostname"] or str(name)

    if isinstance(status, dict):
        _join_nodes(b, status)

    order = {n: i for i, n in enumerate((NAMES_FILE, CANDIDATES_FILE, SSH_FILE, HOLDS_FILE, FOLLOW_FILE))}
    out = []
    for key, e in b.by.items():
        e["sources"].sort(key=order.__getitem__)
        if also is not None:
            also[e["name"].casefold()] = b.names(key)
        out.append({k: e[k] for k in KEYS})
    return out, b.missed


def shown(entries: list[dict], fleet_names) -> list[dict]:
    """The entries a person is shown: retired machines left out (their letters stay reserved in the names file). A row that does not say retired outweighs a
    retired comment for the same name (the heartbeat's rule: the row's letter is live)."""
    live = {r["name"].lower() for r in names_rows(fleet_names) if r["status"] != "retired"}
    return [m for m in entries if not m["retired"] or m["name"].lower() in live]


# ---- the readings: the tailnet's view of each machine, and the versions this box can read of itself ----------------------
def _run(cmd: list[str], timeout: float, env: dict | None = None) -> str | None:
    """A command's standard output when it exits 0 inside `timeout` seconds, else None. It runs in its own process group, which a timeout stops as a whole (by group id, never by name);
    a command that is not there, cannot be run or prints nothing gives None too. Standard input is closed and standard error dropped."""
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, start_new_session=True, text=True, errors="replace")
    except (OSError, ValueError):
        return None
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            proc.communicate(timeout=5)
        except Exception:      # noqa: BLE001  — the group is gone; nothing more to wait for
            pass
        return None
    except Exception:          # noqa: BLE001
        return None
    return out if proc.returncode == 0 and out and out.strip() else None


def tailnet_status(timeout: float = TAILSCALE_TIMEOUT, binary: str = "tailscale") -> dict | None:
    """`tailscale status --json` as a dict; None when tailscale is not on the PATH, fails, takes longer than `timeout` or prints no JSON object."""
    path = shutil.which(binary)
    if not path:
        return None
    out = _run([path, "status", "--json"], timeout)
    if out is None:
        return None
    try:
        d = json.loads(out)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _epoch(v) -> int | None:
    """Epoch seconds of an RFC 3339 time (tailscale's LastSeen); None for anything else, and for the year-1 zero time tailscale writes for never."""
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        dt = datetime.fromisoformat(v.strip())
        if dt.year < 1971 or dt.tzinfo is None:
            return None
        return int(dt.timestamp())
    except (ValueError, OverflowError, OSError):
        return None


def _node_names(node: dict) -> set[str]:
    """The names a tailnet node answers to, lower-cased: its HostName and the first label of its DNSName."""
    out = set()
    h = node.get("HostName")
    if isinstance(h, str) and h:
        out.add(h.lower())
    d = node.get("DNSName")
    if isinstance(d, str) and d.strip("."):
        out.add(d.strip(".").split(".")[0].lower())
    return out


def _row_names(m: dict) -> set[str]:
    """The names a machine entry answers to, lower-cased: its fleet name, OS hostname and ssh alias (never an address: some entries have none in the tailnet file)."""
    return {str(m.get(k)).lower() for k in ("name", "hostname", "ssh") if m.get(k)}


def unlisted_nodes(status: dict | None, machines: list[dict], also: dict | None = None) -> list[dict]:
    """The tailnet's devices that no entry is (retired ones included, so a retired machine never comes back as new), phones and tablets among them, by name:
    {name, os, tags, shared, online, last_seen}. An entry claims a node by address or DNS label, and by OS hostname when the node is offline (an old
    registration) or no other node has reached the entry (a second machine that is online under the same hostname is one of its own). `shared` is a node of
    another tailnet or user. `machines` and `also` are `machine_list`'s, `status` `tailnet_status()`; [] with no reading."""
    if not isinstance(status, dict):
        return []
    peers = status.get("Peer")
    nodes = [n for n in [status.get("Self"), *(peers.values() if isinstance(peers, dict) else [])] if isinstance(n, dict)]
    entries = [(m["retired"], _row_names(m) | (also or {}).get(m["name"].casefold(), set()), _addresses(m["addresses"])) for m in machines]
    addresses = set().union(*(a for _, _, a in entries))

    def label(node: dict) -> str:
        return str(node.get("DNSName") or "").split(".")[0].lower()

    def direct(node: dict, names: set[str], theirs: set[str]) -> bool:
        return bool(theirs & _addresses(node.get("TailscaleIPs"))) or label(node) in names

    reached = [any(direct(n, names, theirs) for n in nodes) for _, names, theirs in entries]
    suffix = str(status.get("MagicDNSSuffix") or "").strip(".").lower()
    out = []
    for n in nodes:
        if addresses & _addresses(n.get("TailscaleIPs")):
            continue
        host = str(n.get("HostName") or "").lower()
        online = n.get("Online") is True or n is status.get("Self")
        if any(label(n) in names or host in names and (retired or not online or not hit) for (retired, names, _), hit in zip(entries, reached, strict=True)):
            continue
        name = label(n) or host
        if not name:
            continue
        _, _, domain = str(n.get("DNSName") or "").strip(".").lower().partition(".")
        tags = n.get("Tags")
        out.append({"name": name, "os": str(n.get("OS") or ""), "tags": [str(t) for t in tags] if isinstance(tags, list) else [],
                    "shared": n.get("ShareeNode") is True or bool(suffix and domain and domain != suffix),
                    "online": online, "last_seen": None if online else _epoch(n.get("LastSeen"))})
    return sorted(out, key=lambda d: d["name"])


def cap_versions(d) -> dict:
    """`versions` as the contract has it: text to text, empty values dropped, at most MAX_VERSIONS entries (the first ones)."""
    out: dict[str, str] = {}
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(k, str) and isinstance(v, str) and k and v and len(out) < MAX_VERSIONS:
                out[k] = v
    return out


def add_readings(machines: list[dict], status: dict | None, now: float, self_names=(), versions: dict | None = None, also: dict | None = None) -> list[dict]:
    """The entries, each with the four reading keys (READING_KEYS) after its own. `status` is `tailscale status --json` as a dict (None = no reading: every online and last_seen null);
    `self_names` are the names this box goes by (a row that answers to one of them, or to the tailnet's own Self node, is this box); `versions` is what this box read about itself, given to
    that row only (every other row gets {}). A row no tailnet node answers to has online and last_seen null: nothing is guessed. The entries given are not changed."""
    me = {n.lower() for n in self_names if isinstance(n, str) and n}
    peers: list[tuple[set[str], dict]] = []
    self_node = None
    if isinstance(status, dict):
        s = status.get("Self")
        if isinstance(s, dict):
            self_node = s
            me |= _node_names(s)
        pr = status.get("Peer")
        if isinstance(pr, dict):
            peers = [(_node_names(n), n) for n in pr.values() if isinstance(n, dict)]
    mine = cap_versions(versions)
    checked = int(now)
    out = []
    for m in machines:
        names = _row_names(m) | (also or {}).get(m["name"].casefold(), set())
        online = last_seen = None
        vers: dict = {}
        if names & me:
            vers = dict(mine)
            if self_node is not None:      # the tailnet answered, and this box is the one asking
                o = self_node.get("Online")
                online = o if isinstance(o, bool) else True
        else:
            hits = [n for ns, n in peers if ns & names]
            if hits:
                # a machine registered twice (a stale node): an online one wins, else the one seen last
                hits.sort(key=lambda n: (n.get("Online") is True, _epoch(n.get("LastSeen")) or 0), reverse=True)
                n = hits[0]
                if isinstance(n.get("Online"), bool):
                    online = n["Online"]
                    last_seen = None if online else _epoch(n.get("LastSeen"))
        out.append(dict(m, online=online, last_seen=last_seen, versions=vers, checked=checked))
    return out


def claude_version(binary: str | None = None, timeout: float = 10) -> str:
    """The first word of `claude --version` ("" when it cannot be run): this box's CLI version."""
    out = _run([shutil.which(binary or "claude") or (binary or "claude"), "--version"], timeout)
    return out.split()[0] if out and out.split() else ""


def sala_commit(root: str | Path | None = None) -> str:
    """The short commit of the sala checkout `lib/` lives in ("" when it is not a git checkout or git cannot be run)."""
    root = Path(root) if root else Path(__file__).resolve().parent.parent
    out = _run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], 5, dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    return out.split()[0] if out and out.split() else ""


def self_names(name: str | None = None) -> list[str]:
    """The names this box goes by: the caller's own (the heartbeat's fleet name), the OS hostname and its first label."""
    out = [name] if name else []
    try:
        h = socket.gethostname()
    except OSError:
        h = ""
    if h:
        out += [h, h.split(".")[0]]
    return out


def read_with_readings(fleet_names=None, follow=None, *, candidates=None, ssh=None, holds=None, now: float | None = None, claude: str | None = None,
                       name: str | None = None, root=None, tailscale_timeout: float = TAILSCALE_TIMEOUT) -> tuple[list[dict], list[str]]:
    """`read_list` with the four reading keys on each entry (add_readings): the tailnet's status read once, and this box's own versions on the row that is this box (`claude` is its CLI version,
    empty or None leaves that key out; `sala` is the short commit of the checkout `root`, default the one this file is in). `name` is the fleet name this box goes by, when the caller knows it
    (the heartbeat does). Never raises for a missing tool or file. This is the list the heartbeat posts and `sala machines --json` prints."""
    status, also = tailnet_status(tailscale_timeout), {}
    machines, missed = read_list(fleet_names, follow, candidates=candidates, ssh=ssh, holds=holds, status=status, also=also)
    if not machines:
        return machines, missed
    versions = {}
    if claude:
        versions["claude"] = claude
    commit = sala_commit(root)
    if commit:
        versions["sala"] = commit
    now = time.time() if now is None else now
    return add_readings(machines, status, now, self_names(name), versions, also), missed


# ---- the CLI verbs -----------------------------------------------------------------------------------------------------
def _env_paths() -> dict[str, Path | None]:
    return paths(os.environ.get("SALA_FLEET_NAMES"), os.environ.get("SALA_MACHINE_FOLLOW_MACHINES"))


def _cell(v) -> str:
    return v if v else "-"


def cmd_list(argv: list[str]) -> int:
    as_json = False
    for a in argv:
        if a == "--json":
            as_json = True
        else:
            print("sala machines: unknown argument '%s' (see sala machines --help)" % a, file=sys.stderr)
            return 2
    p = _env_paths()
    if not any(p.get(k) for k in ("fleet_names", "follow")):
        print("sala machines: no machine files are named: set SALA_FLEET_NAMES (the fleet names file; the other files are looked for beside it) in sala's config", file=sys.stderr)
        return 2
    if as_json:   # the list the heartbeat posts: the entries and, on each, the tailnet's reading and this box's versions
        machines, missed = read_with_readings(p.get("fleet_names"), p.get("follow"), candidates=p.get("candidates"), ssh=p.get("ssh"), holds=p.get("holds"),
                                              claude=claude_version(os.environ.get("SALA_CLAUDE") or None))
        print(json.dumps({"schema": SCHEMA, "machines": machines, "not_read": missed}, indent=2))
        return 0
    machines, missed = _list(p, tailnet_status())
    rows = [("NAME", "LETTER", "HOSTNAME", "SSH", "ROLES", "FROM")]
    for m in shown(machines, p.get("fleet_names")):
        rows.append((m["name"], _cell(m["letter"]), _cell(m["hostname"]), _cell(m["ssh"]), _cell(",".join(m["roles"])), ",".join(m["sources"])))
    w = [max(len(r[i]) for r in rows) for i in range(len(rows[0]) - 1)]
    for r in rows:
        print("  ".join(r[i].ljust(w[i]) for i in range(len(w))) + "  " + r[-1])
    if missed:
        print("not read: " + ", ".join(missed))
    return 0


def cmd_retired(argv: list[str]) -> int:
    """The names (fleet name, OS hostname, ssh alias; lower case, one a line) of the retired machines: what the shell side drops from the hosts it would reach."""
    if argv:
        print("usage: machines.py retired", file=sys.stderr)
        return 2
    p = _env_paths()
    also: dict = {}
    machines = _list(p, also=also)[0]
    kept = shown(machines, p.get("fleet_names"))
    for m in machines:
        if m not in kept:
            for n in sorted(_row_names(m) | also[m["name"].casefold()]):
                print(n)
    return 0


NO_FIGURES_TAG = "no-figures"   # the names file's tag for a machine whose Machines card has no CPU or memory part
FLEET_HOST_TAG = "sala-fleet-host"   # the names file's tag for a machine `update --fleet`, the heartbeat sweep and `sala op` reach over ssh


def cmd_fleet_hosts(argv: list[str]) -> int:
    """`fleet-hosts`: the ssh names (the ssh alias, else the fleet name; one a line, file order) of the machines the names file tags `sala-fleet-host` and does not mark retired:
    what the word `@fleet-names` in SALA_FLEET_HOSTS stands for. Nothing for no file or no tagged row."""
    if argv:
        print("usage: machines.py fleet-hosts", file=sys.stderr)
        return 2
    for m in _list(_env_paths())[0]:
        if FLEET_HOST_TAG in m["tags"] and not m["retired"]:
            print(m["ssh"] or m["name"])
    return 0


def cmd_self(argv: list[str]) -> int:
    """`self HOST`: the names file's row for this OS hostname (case-insensitive), as `<fleet name> TAB <letter>` (the letter empty for none); exit 1 and nothing for no row."""
    if len(argv) != 1:
        print("usage: machines.py self HOSTNAME", file=sys.stderr)
        return 2
    for r in names_rows(_env_paths().get("fleet_names")):
        if r["hostname"].lower() == argv[0].lower():
            print("%s\t%s" % (r["name"], r["letter"]))
            return 0
    return 1


def cmd_letter(argv: list[str]) -> int:
    """`letter NAME`: the board letter of the names file's row with this fleet name (exact match; empty for a letterless row); exit 1 and nothing for no row."""
    if len(argv) != 1:
        print("usage: machines.py letter FLEETNAME", file=sys.stderr)
        return 2
    for r in names_rows(_env_paths().get("fleet_names")):
        if r["name"] == argv[0]:
            print(r["letter"])
            return 0
    return 1


# ---- one sala on several machines (SALA_SHARED_MACHINES) ----------------------------------------------------------------
def _shared_letters() -> list[str]:
    return [w for w in os.environ.get("SALA_SHARED_MACHINES", "").replace(",", " ").split() if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", w)]


def label(letter: str) -> str:
    """The fleet name of the names file's row with this board letter; the letter itself when there is none."""
    return next((r["name"] for r in names_rows(os.environ.get("SALA_FLEET_NAMES")) if r["letter"] == letter), letter)


def shared_lists(own: str) -> list[dict]:
    """The session lists of the OTHER machines one sala runs on (SALA_SHARED_MACHINES, their letters; `own` is skipped), one entry each:
    {letter, name, path, written, rows}. The list is <SALA_HEARTBEAT_STATE_DIR>/<letter>/session-registry.json, the document each machine's heartbeat
    writes for itself (sessions.py export_doc); sala only reads it here, whatever put it there. rows is None when it cannot be read: unknown, never empty."""
    store = os.environ.get("SALA_HEARTBEAT_STATE_DIR", "")
    out = []
    for letter in dict.fromkeys(_shared_letters()):
        if letter == own:
            continue
        p = Path(store).expanduser() / letter / "session-registry.json" if store else None
        written, rows = "", None
        try:
            d = json.loads(p.read_text(encoding="utf-8")) if p else None
            if isinstance(d, dict) and isinstance(d.get("sessions"), dict):
                written = str(d.get("written") or "")
                rows = [dict(r, machine=letter) for r in d["sessions"].values() if isinstance(r, dict) and isinstance(r.get("name"), str) and isinstance(r.get("id"), str)]
        except (OSError, ValueError):
            pass
        out.append({"letter": letter, "name": label(letter), "path": str(p or "(SALA_HEARTBEAT_STATE_DIR is not set)"), "written": written, "rows": rows})
    return out


def cmd_shared(argv: list[str]) -> int:
    """`shared label OWN` this machine's name; `shared rows OWN` one line per live session of the other machines, `<name> TAB <machine> TAB <written, epoch seconds>`;
    `shared holder OWN NAME` the machine on which a live session holds NAME (exit 1 for none; an unreadable list is said on stderr)."""
    if len(argv) < 2:
        print("usage: machines.py shared label OWN | rows OWN | holder OWN NAME", file=sys.stderr)
        return 2
    verb, own = argv[0], argv[1]
    if verb == "label":
        print(label(own))
        return 0
    lists = shared_lists(own)
    if verb == "rows":
        for m in lists:
            for r in sorted(m["rows"] or [], key=lambda r: r["name"]):
                if r.get("state") == "live":
                    print("%s\t%s\t%s" % (r["name"], m["name"], _epoch(m["written"]) or ""))
        return 0
    for m in lists:
        if m["rows"] is None:
            print("sala: no readable session list of %s (%s): names on %s are not checked" % (m["name"], m["path"], m["name"]), file=sys.stderr)
        elif any(r.get("state") == "live" and r["name"] == argv[2] for r in m["rows"]):
            print(m["name"])
            return 0
    return 1


def script_path() -> Path | None:
    return paths(os.environ.get("SALA_FLEET_NAMES"), os.environ.get("SALA_MACHINE_FOLLOW_MACHINES")).get("script")


def cmd_host(argv: list[str]) -> int:
    """`host ROLE [--field F]` and `host ROLE --set HOST`: the holds script's `host` and `set-host`, run as they are. Its output goes straight to ours and its exit
    code is ours, so a refusal reads and exits exactly as the script's own; nothing here locks or writes."""
    role = field = new = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--field", "--set"):
            if i + 1 >= len(argv):
                print("sala host: %s needs a value (see sala host --help)" % a, file=sys.stderr)
                return 2
            if a == "--field":
                field = argv[i + 1]
            else:
                new = argv[i + 1]
            i += 2
        elif a.startswith("-") or role is not None:
            print("sala host: unexpected argument '%s' (see sala host --help)" % a, file=sys.stderr)
            return 2
        else:
            role = a
            i += 1
    if role is None or (field is not None and new is not None):
        print("usage: sala host ROLE [--field FIELD | --set HOST]  (see sala host --help)", file=sys.stderr)
        return 2
    script = script_path()
    if script is None or not script.is_file():
        print("sala host: the holds script is not there%s: it is looked for under the folder of SALA_FLEET_NAMES (%s)" % (" (SALA_FLEET_NAMES is not set)" if script is None else "", LAYOUT["script"]), file=sys.stderr)
        return 2
    args = ["set-host", role, new] if new is not None else ["host", role] + (["--field", field] if field is not None else [])
    env = dict(os.environ)
    q = _env_paths()   # the two files the script lets the environment move are the ones `sala machines` reads: the same, always
    for var, key in (("MACHINE_HOLDS_TOML", "holds"), ("MACHINE_HOLDS_CANDIDATES", "candidates")):
        if q.get(key):
            env[var] = str(q[key])
    sys.stdout.flush()
    try:
        return subprocess.run([sys.executable, str(script)] + args, env=env, check=False).returncode
    except OSError as e:
        print("sala host: cannot run the holds script: %s" % e, file=sys.stderr)
        return 2


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    verb = argv.pop(0) if argv else ""
    if verb == "list":
        return cmd_list(argv)
    if verb == "host":
        return cmd_host(argv)
    if verb == "retired":
        return cmd_retired(argv)
    if verb == "fleet-hosts":
        return cmd_fleet_hosts(argv)
    if verb == "self":
        return cmd_self(argv)
    if verb == "letter":
        return cmd_letter(argv)
    if verb == "shared":
        return cmd_shared(argv)
    print("usage: machines.py list [--json] | host ROLE [--field F | --set HOST] | retired | fleet-hosts | self HOSTNAME | letter FLEETNAME | shared ...", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
