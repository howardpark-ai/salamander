"""The Overview's Machines tab (GET /api/machines): every machine with the versions it runs and how it stays current, read from
files other programs write. Nothing is asked of GitHub, ssh or a machine, and nothing is written: the tab shows the last reading,
with its age.

Sources (all read-only; a missing or unreadable one makes the tab say "no reading yet", never an error):

  site/versions.json              <stackshot state>/site/versions.json: the packages (name, installed, latest, state, machines,
                                  machine_state). The card rows come from it.
  clients/fleet/<letter>/machine.json   <stackshot state>/clients/fleet/<letter>/machine.json: the fleet machine's name, its last setup
                                  run (setup), update attempts (updates) and the commit its stackshot checkout is at (stackshot). A
                                  failed one is a line inside its card.
  clients/advertised-commit       <stackshot state>/clients/advertised-commit: the commit stackshot's server tells every box to follow
                                  (40 hex characters). Absent or unreadable: the server's commit is unknown.
  fleet-names.tsv                 stackshot.toml [paths] fleet_names: os hostname, fleet name, board letter, tab-separated. Read through
                                  lib/machines.py `machine_list()` (below), which also reads the other machine files.
  stackshot.toml                  [fleet] publisher_letter (the machine that runs stackshot), [paths] state / fleet_names; the Settings fields name where each file is (config.py).
  machine-follow/machines.toml    the machines that follow the coordinator (run_on; one [machines.<host>] table each).
  machine-follow/<host>.json      when each one last followed (at_epoch), written by machine-follow.
  machine-health/<name>.json      each machine's CPU and memory readings (lib/machinehealth.py, docs/machine-health.md).
  machine-readings.json           SALA_WEB_MACHINE_READINGS, when set: what a collector asked each machine.

The list is compared with this box's tailnet reading: a device no machine file names is listed as new (`new`, phones and tablets included; a
retired machine never), and a machine or new device offline for FOLD_DAYS carries `unseen`, which the page folds away.

WHICH machines there are, with their names and letters, comes from sala's own list of the fleet, `machine_list()` in lib/machines.py (the fleet names
file, and beside it the candidates, ssh and host-record files, with the follow list: the machines registry the CLI's `sala machines` prints). A
retired machine (its letter reserved in the names file) is no card and is not counted (lib/machines.py `shown`); a machine the list knows by name alone, with
no letter, is a card. The cards follow the list's own order (the order `sala machines` prints and the heartbeat posts); a letter only stackshot's fleet state names comes after the list's live machines. No `ssh_hosts` word is read, from the settings file or
from versions.json: the list alone names the machines. Two more things come from the list, as the heartbeat writes it
(`<live store>/<letter>/machines.json`, `SALA_HEARTBEAT_STATE_DIR`): a machine's `online` and `versions`. Each is read only while the list's `checked` is no
older than LIST_FRESH_S; an older list counts as unknown, never as online. The failures and the follow line still come from the files above.

The merge is stackshot's own, written again from its code so that the two pages agree and no machine is named here:

  order    the list's order, retired machines left out (see above); then the fleet-state letters the list does not know.
  online   the puller's check-in first: a package's `machine_state` of the machine in versions.json, else `online` and `checked` of its
           clients/fleet/<letter>/machine.json, fresh within stackshot.toml [client] online_minutes (default 10). Only a machine with no
           puller, or one that stopped (below), takes sala's own readings: a health reading no older than two sampling periods is online,
           else the list's `online` (resolve_online).
  one card names whose health readings carry one install id are one machine (one_per_install). A letter's fleet state under a name of
           another install than the names file's machine is left over from a reuse of the letter and is not read.
  order    the owner's (api/prefs machineOrder, in_saved_order), a card it does not hold after the others.
  versions the puller's rows as below; the list's `versions` fill only a machine that has no version from a puller.
  rows     a package row per package, in the order versions.json lists them. A fleet machine takes its row from versions.json's
           per-machine versions (stackshot render.py fleet_card). A package with no per-machine versions shows under the
           publisher only.
  alerts   a failed setup run, and every package whose latest update attempt failed, become a line in the card and mark it
           (stackshot render.py machine_alerts). The failed attempt to update a box's own stackshot checkout ("stackshot checkout") is
           judged by where the box is, not by that attempt alone: while the commit the box reports equals the server's commit the
           attempt is dropped, so the card is red only while the box is elsewhere and clears itself when the two match. The exception
           is a "reload failed" attempt whose target is the commit the box runs now (the new code did not load): that stays red. With
           either commit unknown the last attempt decides, as for every other package.
  follow   the card's last line, from data: the coordinator (publisher), a machine listed in machines.toml (follows <run_on>, with its
           record's at_epoch), any other (self).

A puller that stopped does not decide: where it reads offline and its machine.json is past online_minutes and older
than sala's current reading of the machine (health or list), the card is shown by that reading (puller_outdated).

A readings entry matches a card by any of its names. While it is fresh (the file and the entry's read_at no older than
READINGS_FRESH_S) its online or offline beats every other source; an older one claims neither. Its versions replace
the row of the same name (an older entry only fills a row that is missing or has no version), and its points join the
graph, never one_per_install.

A card's `why` says why it has no `claude` or `sala` version or no `figures` (the entry's own word, else `no_reading`),
and `readAt` when its versions are from an old entry.
A machine the names file tags `no-figures` has `figures` false and no health: its card has no CPU or memory part.

The answer carries facts, not sentences: the page words them in its own language (static/machines.js). It holds no token, key or file
path, and a failure reason has a NAME=value secret starred (schedules.redact).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import stat
import sys
import tomllib
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import schedules as SCH
from . import tz as TZ
from . import config as C
from .config import Settings

MAX_BYTES = 4 * 1024 * 1024        # a state file bigger than this is not read (the snapshot is a few KB)
ROW_STATES = ("latest", "update", "offline", "unknown")
NAME_MAX = 80
TEXT_MAX = 300
CHECKOUT_WHAT = "stackshot checkout"   # the `what` of a box's attempt to update its own stackshot checkout (stackshot's puller)
ADVERTISED_COMMIT = ("clients", "advertised-commit")
_SHA = re.compile(r"[0-9a-f]{40}")
_NUMBERS = re.compile(r"\d+(\.\d+)*")


# ---- reading ---------------------------------------------------------------------------------------------------------

def _json(path: Path | None) -> Any:
    """A JSON file's content; None when the path is none, the file is missing, too big or not JSON."""
    if path is None:
        return None
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _toml(path: Path | None) -> dict | None:
    if path is None:
        return None
    try:
        with open(path, "rb") as f:
            d = tomllib.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _text(v: Any, limit: int = NAME_MAX) -> str:
    """A value as one short line of text (whitespace folded, cut at `limit`); "" for none or anything that is no scalar."""
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        return ""
    return " ".join(str(v).split())[:limit]


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf") else None


# ---- times -----------------------------------------------------------------------------------------------------------

def _fact_epoch(v: Any) -> float | None:
    """A reported time (an ISO string, Z or offset, or an epoch) as an epoch; None when unreadable."""
    n = _num(v)
    if n is not None:
        return n
    try:
        t = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return None


# ---- which machines, in which order (stackshot fleet.py) -------------------------------------------------------------

def _sala_lib(file: str, name: str):
    """A module of lib/ in the sala checkout this app runs from, loaded once
    (as formpass.py finds lib/stackshot_key.py); None when it is not there."""
    mod = sys.modules.get(name)
    if mod is not None:
        return mod
    for p in (Path(__file__).resolve().parents[3] / "lib" / file, Path.home() / "salamander" / "lib" / file):
        if not p.is_file():
            continue
        try:
            spec = importlib.util.spec_from_file_location(name, p)
            if spec is None or spec.loader is None:
                continue
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod
            spec.loader.exec_module(mod)
            return mod
        except Exception:
            sys.modules.pop(name, None)
    return None


def _machines_lib():
    return _sala_lib("machines.py", "sala_lib_machines")


def _health_lib():
    return _sala_lib("machinehealth.py", "sala_lib_machinehealth")


def _health_docs(s: Settings, names: list[str]) -> list[dict]:
    """The health file of each name that has one, in the names' order."""
    lib = _health_lib()
    if lib is None:
        return []
    paths = [lib.doc_path(s.machine_health_dir, n) for n in dict.fromkeys(n.lower() for n in names)]
    return [d for d in (lib.read_doc(p) for p in paths if p) if d]


def last_reading(s: Settings, names: list[str]) -> dict | None:
    """The newest raw reading under any of the names: `t`, `boot` and, where the machine gave one, `mid` (the digest
    of its install's own id)."""
    return max((d["last"] for d in _health_docs(s, names) if "last" in d), key=lambda r: r["t"], default=None)


def health(s: Settings, names: list[str], now: float, extra: list | None = None) -> dict | None:
    """One machine's last 24 hours of CPU and memory (lib/machinehealth.py `view`); None with no reading. `names` are its
    names. The file read last is the base (a rename leaves the card under either name); the others add what is older
    than its points, unless they are of another install. `extra` are the readings file's points: of the two series the
    one with the newer point is kept whole and the other adds what is older."""
    docs = sorted((d for d in _health_docs(s, names) if d.get("points")),
                  key=lambda d: d.get("last", {}).get("t", 0), reverse=True)
    lib = _health_lib()
    if lib is None or not (docs or extra):
        return None
    base = docs[0] if docs else {}
    mid = base.get("last", {}).get("mid")
    points = list(base.get("points", []))
    for d in docs[1:]:
        if d.get("last", {}).get("mid") in (mid, None):
            first = min(p[0] for p in points)
            points += [p for p in d["points"] if p[0] < first]
    if extra:
        older, newer = sorted((points, extra), key=lambda ps: max((p[0] for p in ps), default=0))
        first = min(p[0] for p in newer)
        points = newer + [p for p in older if p[0] < first]
    return lib.view(dict(base, points=sorted(points, key=lambda p: p[0])), now)


def tailnet() -> dict | None:
    """This box's tailnet reading (lib/machines.py `tailnet_status`); None when there is none."""
    lib = _machines_lib()
    return lib.tailnet_status(TAILNET_TIMEOUT_S) if lib else None


def machine_list(s: Settings, also: dict | None = None, status: Any = ...) -> list[dict]:
    """The fleet's machines as sala's registry reads them (lib/machines.py `machine_list`) from the files this
    app is set to read, with this box's tailnet reading (`status`, None for none; read here when not given) so one machine
    under two names is one entry (`also` is filled with each one's names); [] when the module is missing."""
    lib = _machines_lib()
    if lib is None:
        return []
    try:
        status = tailnet() if status is ... else status
        return lib.machine_list(s.fleet_names_file, s.follow_machines_file, status=status, also=also)
    except Exception:
        return []


NAMES_FILE_SOURCE = "fleet-names.tsv"   # the `sources` word of an entry the names file has (lib/machines.py)


@dataclass(frozen=True)
class Entry:
    """One card's identity: its name, its fleet letter ("" for none), the other names it answers to (case folded), and
    whether the letter's fleet state is left over from a machine that had the letter before."""
    name: str
    letter: str
    others: frozenset[str] = frozenset()
    stale_state: bool = False


def _fleet_state_names(s: Settings) -> dict[str, str]:
    """letter -> the `fleet` name the fleet state (clients/fleet/<letter>/machine.json) gives it; a letter with none is left out."""
    out: dict[str, str] = {}
    fleet_dir = s.stackshot_state / "clients" / "fleet"
    try:
        letters = sorted(p.name for p in fleet_dir.iterdir() if p.is_dir() and len(p.name) == 1)
    except OSError:
        letters = []
    for letter in letters:
        d = _json(fleet_dir / letter / "machine.json")
        n = _text(d.get("fleet")) if isinstance(d, dict) else ""
        if n:
            out[letter] = n
    return out


def card_order(s: Settings, listed: list[dict] | None = None, also: dict | None = None) -> list[Entry]:
    """The cards in the list's order, retired machines left out. The fleet state's own `fleet` name of a letter beats the list's. After the list's machines
    come the fleet-state letters the list does not know."""
    state = _fleet_state_names(s)
    if listed is None:
        also = {}
        listed = machine_list(s, also)
    also = also or {}
    shown = [m["name"] for m in _machines_lib().shown(listed, s.fleet_names_file)] if listed else []
    live: list[Entry] = []
    seen: set[str] = set()
    letters: set[str] = set()
    gone: set[str] = set()   # retired machines' names in the list
    for m in listed:
        letter = m.get("letter") or ""
        names = {m["name"].casefold()} | also.get(m["name"].casefold(), set())
        if m["name"] not in shown:   # a retired machine's letter is taken, so its old fleet state makes no card and names no other machine
            gone |= names
            if letter:
                letters.add(letter)
            continue
        name, stale = state.get(letter) or m["name"], False
        if name.casefold() not in names and _other_install(s, name, [m["name"], *names]):
            name, stale = m["name"], True   # the letter is another machine's now: the old name leaves, its files stay
        if name.casefold() in seen:
            continue
        seen |= names | {name.casefold()}
        if letter:
            letters.add(letter)
        live.append(Entry(name, letter, frozenset(names - {name.casefold()}), stale))
    for letter, name in state.items():
        if letter in letters:
            continue
        if name.casefold() not in seen:
            if name.casefold() in gone:
                continue
            seen.add(name.casefold())
            live.append(Entry(name, letter))
            continue
        for i, e in enumerate(live):   # the list names this machine with no letter: it keeps its place and takes the letter the fleet state gives it
            if e.letter == "" and name.casefold() in {e.name.casefold()} | also.get(e.name.casefold(), set()):
                live[i] = Entry(name, letter, e.others | {e.name.casefold()} - {name.casefold()})
                letters.add(letter)
                break
    return live


def _other_install(s: Settings, old: str, current: list[str]) -> bool:
    """True when both `old` and the machine of `current` have a reading with an install id and the two differ."""
    a, b = last_reading(s, [old]), last_reading(s, current)
    return bool(a and b and a.get("mid") and b.get("mid") and a["mid"] != b["mid"])


def _sampled(reading: dict | None, now: float) -> bool:
    """True while the machine's own health reading is no older than two sampling periods."""
    lib = _health_lib()
    return bool(reading and lib and 0 <= now - reading["t"] <= 2 * lib.PERIOD_S)


def one_per_install(s: Settings, entries: list[Entry], listed: list[dict], now: float) -> list[Entry]:
    """The entries with those of one OS install (the same install id in their health readings) made one card. It goes by
    the name the fleet state reports, else the names file's, else the one read last, and stands where that entry
    stood. Two that answer now with different boot ids are two machines (a copied install). The other names' files are
    kept and only feed the card."""
    state = {n.casefold() for n in _fleet_state_names(s).values()}
    named = {m["name"].casefold() for m in listed if NAMES_FILE_SOURCE in m.get("sources", ())}
    readings = {e: last_reading(s, [e.name, *sorted(e.others)]) or {} for e in entries}

    def preference(e: Entry) -> tuple:
        key = e.name.casefold()
        return key in state, key in named, bool(e.letter), readings[e].get("t", 0)

    groups: dict[str, list[list[Entry]]] = {}
    for e in sorted(entries, key=preference, reverse=True):
        r = readings[e]
        if not r.get("mid"):
            continue
        machines = groups.setdefault(r["mid"], [])
        for group in machines:
            now_elsewhere = (_sampled(readings[o], now) and readings[o]["boot"] != r["boot"] for o in group)
            if not (_sampled(r, now) and any(now_elsewhere)):
                group.append(e)
                break
        else:
            machines.append([e])
    merged: dict[Entry, Entry | None] = {}
    for first, *rest in (g for gs in groups.values() for g in gs):
        if not rest:
            continue
        others = first.others.union(*(o.others | {o.name.casefold()} for o in rest)) - {first.name.casefold()}
        letter = first.letter or next((o.letter for o in rest if o.letter), "")
        merged[first] = replace(first, others=others, letter=letter)
        merged.update(dict.fromkeys(rest))
    return [x for e in entries if (x := merged.get(e, e)) is not None]


def in_saved_order(order: list[Entry], saved: list[str]) -> list[Entry]:
    """The cards in the owner's order (api/prefs machineOrder, card names): a card is found by its present name, else by
    another of its names, so a rename keeps its place. A card the order does not hold follows the held ones in the
    list's order."""
    place = {n.casefold(): i for i, n in enumerate(saved)}

    def rank(e: Entry) -> int:
        if e.name.casefold() in place:
            return place[e.name.casefold()]
        return min((place[n] for n in e.others if n in place), default=len(place))

    return sorted(order, key=rank)


# ---- online: the puller's check-in, else what sala read itself -------------------------------------------------------

TAILNET_TIMEOUT_S = 3.0            # `tailscale status` for one request
LIST_FRESH_S = 900.0               # the list's reading counts while its `checked` is no older than this (the heartbeat posts every 10 minutes)
ONLINE_MINUTES = 10                # stackshot.toml [client] online_minutes, its default


def _fresh(age: float) -> bool:
    return abs(age) <= LIST_FRESH_S


@dataclass(frozen=True)
class ListReading:
    """What sala's list says of one machine (the heartbeat's machines.json): online (None = no reading), versions, and the age in seconds of its `checked`."""
    online: bool | None
    versions: dict[str, str]
    age: float | None

    @property
    def fresh(self) -> bool:
        return self.age is not None and _fresh(self.age)


@dataclass(frozen=True)
class Signals:
    """The readings of one machine's presence: the puller's check-in (True online, False offline, None = this machine has
    no puller), the list's reading with its age, and whether its health was read just now."""
    puller: bool | None
    listed: ListReading | None = None
    sampled: bool = False


def resolve_online(sig: Signals) -> bool | None:
    """True online, False offline, None unknown. The puller's answer wins whenever the machine has a puller. Without one,
    a health reading just taken is online, else the list's reading counts while it is fresh."""
    if sig.puller is not None:
        return sig.puller
    if sig.sampled:
        return True
    if sig.listed is not None and sig.listed.fresh:
        return sig.listed.online
    return None


def online_minutes(toml: dict) -> float:
    n = _num((toml.get("client") or {}).get("online_minutes")) if isinstance(toml.get("client"), dict) else None
    return n if n is not None and n > 0 else float(ONLINE_MINUTES)


def puller_online(letter: str, packages: list[dict], m: Any, now: float, minutes: float) -> bool | None:
    """The puller's check-in of fleet machine `letter`: its `machine_state` in versions.json (offline when every package says so, else online), else its
    machine.json's `online` and `checked` while `checked` is within `minutes`; None when it has neither (no puller)."""
    if not letter:
        return None
    states = [_text(p["machine_state"].get(letter)) for p in packages if isinstance(p.get("machine_state"), dict)]
    states = [x for x in states if x]
    if states:
        return any(not x.startswith("offline") for x in states)
    if not isinstance(m, dict):
        return None
    at = _fact_epoch(m.get("checked")) if m.get("checked") is not None else None
    if at is None:
        return None
    if not 0 <= now - at <= minutes * 60:
        return False
    on = m.get("online")
    on = on.get("ok") if isinstance(on, dict) else on
    return on if isinstance(on, bool) else True


def puller_says_offline(letter: str, packages: list[dict], m: dict) -> bool:
    """True when what the puller last wrote is offline: every `machine_state` of the machine in versions.json, else its
    machine.json's `online`."""
    states = [_text(p["machine_state"].get(letter)) for p in packages if isinstance(p.get("machine_state"), dict)]
    states = [x for x in states if x]
    if states:
        return all(x.startswith("offline") for x in states)
    on = m.get("online")
    return (on.get("ok") if isinstance(on, dict) else on) is False


def puller_outdated(letter: str, packages: list[dict], m: Any, age: float | None, now: float, minutes: float) -> bool:
    """True when the puller of a machine has stopped and sala's current reading of the machine, `age` seconds old, is
    newer than its record. Stopped: the puller reads offline and its machine.json's `checked` is past `minutes`. An old
    `checked` alone says nothing, since stackshot leaves the file as it is on a check-in that changes only the time. No
    reading, or a record with no time, replaces nothing."""
    if age is None or not isinstance(m, dict) or not puller_says_offline(letter, packages, m):
        return False
    at = _fact_epoch(m.get("checked"))
    return at is not None and now - at > max(minutes * 60, age)


def list_readings(s: Settings, now: float) -> dict[str, ListReading]:
    """name (case folded) -> sala's reading of it, from every `<live store>/<letter>/machines.json` the heartbeats wrote: per machine the newest `checked`, and
    versions from the newest entry that has any. A missing store or file reads as no reading."""
    out: dict[str, ListReading] = {}
    if s.heartbeat_state_dir is None:
        return out
    try:
        files = sorted(p / "machines.json" for p in s.heartbeat_state_dir.iterdir() if p.is_dir() and len(p.name) == 1)
    except OSError:
        return out
    best: dict[str, tuple[float, bool | None]] = {}
    vers: dict[str, tuple[float, dict[str, str]]] = {}
    for f in files:
        doc = _json(f)
        for e in doc.get("machines") if isinstance(doc, dict) and isinstance(doc.get("machines"), list) else []:
            if not isinstance(e, dict) or not _text(e.get("name")):
                continue
            key, at = _text(e["name"]).casefold(), _num(e.get("checked"))
            if at is None:
                continue
            if key not in best or at > best[key][0]:
                best[key] = (at, e["online"] if isinstance(e.get("online"), bool) else None)
            v = {_text(k): _text(x) for k, x in (e.get("versions") if isinstance(e.get("versions"), dict) else {}).items()}
            v = {k: x for k, x in list(v.items())[:16] if k and x}
            if v and (key not in vers or at > vers[key][0]):
                vers[key] = (at, v)
    for key, (at, on) in best.items():
        v = vers[key][1] if key in vers and _fresh(now - vers[key][0]) else {}   # a list too old to say online says no versions either
        out[key] = ListReading(on, v, now - at)
    return out


# ---- the collector's readings file -----------------------------------------------------------------------------------

READINGS_FRESH_S = 600     # the file and an entry's read_at this old at most: its online or offline counts
READINGS_POINTS = 2000     # points of one machine that are read (24 h of 5-minute samples is 288)
MAX_STAMP = 1e11           # an epoch past this is no time
WHY_FIELDS = ("online", "versions", "claude", "sala", "cpu", "mem")
WHY_CODES = ("unreachable", "no_login", "none_here", "error")   # why the collector left a field empty


@dataclass(frozen=True)
class Reading:
    read_at: float
    last_seen: float | None
    online: bool | None
    versions: dict[str, str]
    points: list
    fresh: bool
    why: dict[str, str]   # field -> a WHY_CODES word


@dataclass(frozen=True)
class Readings:
    written: float
    fresh: bool
    by_name: dict[str, Reading]   # name (case folded) -> its entry

    def of(self, names: set[str]) -> Reading | None:
        """The entry read last under any of a card's names."""
        return max((self.by_name[n] for n in names if n in self.by_name), key=lambda r: r.read_at, default=None)


def _within(v: Any, top: float) -> float | None:
    """`v` when it is a number from 0 to `top`; None for anything else (NaN, infinity, a number too big to be one)."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= top else None


def _point(p: Any) -> list | None:
    """[t, cpu, cpu_wait, mem, mem_wait, seconds] checked; None when it is not one."""
    if not isinstance(p, list) or len(p) != 6:
        return None
    out = [_within(v, MAX_STAMP if i in (0, 5) else 100) for i, v in enumerate(p)]
    ok = all(out[i] is not None for i in (0, 1, 3, 5)) and all(p[i] is None or out[i] is not None for i in (2, 4))
    return out if ok else None


def read_readings(path: Path, now: float) -> Readings | None:
    """The readings file; None when it is no regular file, too big or not one of schema 1. What is malformed inside it
    is left out."""
    try:
        # O_NONBLOCK: a pipe under this name must not hang the read
        with open(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return None
            raw = f.read(MAX_BYTES + 1)
        doc = json.loads(raw) if len(raw) <= MAX_BYTES else None
    except (OSError, ValueError, RecursionError):
        return None
    return parse_readings(doc, now)


def parse_readings(doc: Any, now: float) -> Readings | None:
    """read_readings for a document already read: a file's, or a peer's answer (machinepeers.py)."""
    if not isinstance(doc, dict) or doc.get("schema") != 1 or not isinstance(doc.get("machines"), dict):
        return None
    written = _within(doc.get("written"), MAX_STAMP)
    if written is None:
        return None
    file_fresh = abs(now - written) <= READINGS_FRESH_S
    by_name: dict[str, Reading] = {}
    for name, e in doc["machines"].items():
        read_at = _within(e.get("read_at"), MAX_STAMP) if isinstance(e, dict) else None
        if read_at is None:
            continue
        v = e.get("versions") if isinstance(e.get("versions"), dict) else {}
        points = e.get("points") if isinstance(e.get("points"), list) else []
        why = e.get("why") if isinstance(e.get("why"), dict) else {}
        by_name[name.casefold()] = Reading(
            read_at, _within(e.get("last_seen"), MAX_STAMP),
            e["online"] if isinstance(e.get("online"), bool) else None,
            # a lone surrogate cannot be encoded into the answer: that version is dropped
            {k: t for k in ("claude", "sala")
             if isinstance(v.get(k), str) and (t := _text(v[k])) and t.encode("utf-8", "ignore").decode() == t},
            sorted((q for q in map(_point, points[-READINGS_POINTS:]) if q), key=lambda q: q[0]),
            file_fresh and abs(now - read_at) <= READINGS_FRESH_S,
            {k: why[k] for k in WHY_FIELDS if why.get(k) in WHY_CODES})
    return Readings(written, file_fresh, by_name)


# ---- the list against the tailnet --------------------------------------------------------------------------------------

FOLD_DAYS = 30   # a machine or device offline this long goes under the page's folded line


def _unseen(online: bool | None, last_seen: float | None, now: float) -> float | None:
    """When it was last seen, for one long enough offline to be folded away; None for any other."""
    return last_seen if online is not True and last_seen and now - last_seen >= FOLD_DAYS * 86400 else None


Seen = dict[str, tuple[bool | None, float | None]]   # name (case folded) -> (online, last seen)


def tailnet_seen(status: dict | None, listed: list[dict], also: dict, now: float) -> Seen:
    """name (case folded) -> (online, last seen) as the tailnet knows each listed machine."""
    lib = _machines_lib()
    if lib is None or status is None:
        return {}
    read = lib.add_readings(listed, status, now, lib.self_names(), also=also)
    return {m["name"].casefold(): (m["online"], m["last_seen"]) for m in read}


def card_unseen(names: set[str], online: bool | None, seen: Seen, now: float) -> float | None:
    got = [seen[n] for n in names if n in seen]
    if any(on for on, _ in got):
        return None
    return _unseen(online, max((at for _, at in got if at), default=None), now)


def reading_unseen(names: set[str], entry: Reading, seen: Seen, now: float) -> float | None:
    """card_unseen for a machine a fresh reading says is offline: the later of the file's and tailnet's last_seen."""
    at = [entry.last_seen, *(seen[n][1] for n in names if n in seen)]
    return _unseen(False, max((t for t in at if t), default=None), now)


def list_unread(s: Settings) -> bool:
    """True when the names file gives no row (not named, missing, unreadable, empty), so the cards may miss machines."""
    lib = _machines_lib()
    return lib is None or not lib.names_rows(s.fleet_names_file)


def new_devices(s: Settings, status: dict | None, listed: list[dict], also: dict, known: set[str],
                now: float) -> list[dict]:
    """The tailnet's devices that are no listed machine and go by none of the `known` names. None while the names file
    cannot be read: it is the record of the retired machines, which would otherwise come back as new."""
    lib = _machines_lib()
    if lib is None or not lib.names_rows(s.fleet_names_file):
        return []
    return [{**{k: d[k] for k in ("os", "tags", "shared", "online")}, "name": _text(d["name"]),
             "unseen": _unseen(d["online"], d["last_seen"], now)}
            for d in lib.unlisted_nodes(status, listed, also) if d["name"].casefold() not in known]


# ---- the machine cards (stackshot render.py fleet_card, machine_alerts) ----------------------------------------------

def _behind(installed: str, latest: Any) -> bool:
    """True when the installed version is older than the latest (numeric compare; anything unreadable is False)."""
    try:
        return bool(latest) and tuple(int(x) for x in installed.split(".")) < tuple(int(x) for x in str(latest).split("."))
    except ValueError:
        return False


def _row(package: str, version: str, state: str, latest: Any) -> dict:
    lat = _text(latest)
    return {"package": package, "version": version, "state": state if state in ROW_STATES else "unknown", "latest": "" if lat == "?" else lat}


def _packages(doc: dict) -> list[dict]:
    return [p for p in (doc.get("packages") if isinstance(doc.get("packages"), list) else []) if isinstance(p, dict) and _text(p.get("name"))]


def fleet_rows(letter: str, publisher: str, packages: list[dict], online: bool | None = None) -> dict[str, dict]:
    """The package rows of fleet machine `letter`, keyed by package: only the packages that run there."""
    out: dict[str, dict] = {}
    for p in packages:
        name = _text(p["name"])
        if isinstance(p.get("machines"), dict):
            inst = _text((p["machines"]).get(letter))
            if not inst:
                continue
            ms = p.get("machine_state") if isinstance(p.get("machine_state"), dict) else {}
            gone = online is not True and _text(ms.get(letter)).startswith("offline")
            state = "offline" if gone else ("update" if _behind(inst, p.get("latest")) else "latest")
        else:
            if letter != publisher:
                continue                                 # a package of the publisher alone
            inst, state = _text(p.get("installed")), _text(p.get("state"))
        out[name] = _row(name, inst, state, p.get("latest"))
    return out


# a readings version -> the package versions.json names it, where the two differ
VERSION_PACKAGES = {"claude": "claude code"}


def _state(version: str, latest: str) -> str:
    """A version against the latest: update when older, latest when it is that one, unknown if they do not compare."""
    if not latest or not version:
        return "unknown"
    if _behind(version, latest):
        return "update"
    numbers = all(_NUMBERS.fullmatch(v) for v in (version, latest))
    return "latest" if numbers or version == latest else "unknown"


def reading_rows(rows: list[dict], versions: dict[str, str], packages: list[dict], replace_all: bool) -> list[dict]:
    """The rows with a reading's versions in them: the row of the same name takes the version (a row that has one only
    when `replace_all`), and a version with no row is added."""
    out = list(rows)
    for key, version in versions.items():
        names = {key, VERSION_PACKAGES.get(key, key)}
        package = next((p for p in packages if _text(p["name"]).casefold() in names), {})
        i = next((i for i, r in enumerate(out) if r["package"].casefold() in names), None)
        if i is not None and out[i]["version"] and not replace_all:
            continue
        latest = _row("", "", "", package.get("latest"))["latest"]
        name = out[i]["package"] if i is not None else _text(package.get("name")) or key
        row = _row(name, version, _state(version, latest), latest)
        if i is None:
            out.append(row)
        else:
            out[i] = row
    return out


def missing_why(rows: list[dict], figures: bool, entry: Reading | None) -> dict[str, str]:
    """What a card cannot show -> why, from the readings entry: `claude` and `sala` with no version, `figures` with no
    CPU or memory reading. `no_reading` where the entry says nothing or there is none."""
    why = entry.why if entry else {}
    has = {r["package"].casefold() for r in rows if r["version"]}
    out = {key: why.get(key) or why.get("versions") or "no_reading"
           for key in ("claude", "sala") if not has & {key, VERSION_PACKAGES.get(key, key)}}
    if not figures:
        out["figures"] = why.get("cpu") or why.get("mem") or "no_reading"
    return out


def merged_readings(local: Readings | None, peers: list[dict], now: float) -> Readings | None:
    """This host's file and the peers' answers as one: the newer `read_at` of each machine wins. A peer's entry read
    later than now (by more than the fresh window) is not believed: it would win for good."""
    all_ = [local] if local else []
    for doc in peers:
        got = parse_readings(doc, now)
        if got:
            believed = {n: r for n, r in got.by_name.items() if r.read_at <= now + READINGS_FRESH_S}
            all_.append(replace(got, by_name=believed))
    if not all_:
        return None
    by_name: dict[str, Reading] = {}
    for one in all_:
        for name, r in one.by_name.items():
            if name not in by_name or r.read_at > by_name[name].read_at:
                by_name[name] = r
    return Readings(max(r.written for r in all_), any(r.fresh for r in all_), by_name)


def server_commit(state: Path | None) -> str:
    """The commit stackshot's server tells the boxes to follow, from `clients/advertised-commit` in its state folder; "" when the file is
    missing, unreadable or does not hold one commit (then a card's checkout is judged by its last attempt alone, as before)."""
    if state is None:
        return ""
    try:
        if state.joinpath(*ADVERTISED_COMMIT).stat().st_size > 1024:
            return ""
        v = state.joinpath(*ADVERTISED_COMMIT).read_text(encoding="utf-8").strip().lower()
    except (OSError, ValueError):
        return ""
    return v if _SHA.fullmatch(v) else ""


def machine_alerts(m: dict, server: str = "") -> tuple[dict | None, list[dict]]:
    """A machine view's last setup run when it failed, and each package's latest update attempt when it failed (the last one listed
    for a package wins; an absent or malformed list is none). The box's own stackshot checkout is judged by where it is: when the view
    holds the box's checkout commit (`stackshot`) and the server's commit `server` is known, the failed attempt shows only while the two
    differ, and it is dropped the moment they match, except a failed reload of that very commit (reason "reload failed...", `to` the
    first 12 characters of the box's commit: the code there does not load). With either unknown the last attempt decides."""
    s = m.get("setup") if isinstance(m.get("setup"), dict) else None
    latest: dict[str, dict] = {}
    for u in m.get("updates") if isinstance(m.get("updates"), list) else []:
        if isinstance(u, dict) and _text(u.get("what")):
            latest[_text(u["what"])] = u
    here, want = _text(m.get("stackshot")).lower(), _text(server).lower()
    ck = latest.get(CHECKOUT_WHAT)
    if here and want and here == want and ck is not None:
        reload_of_here = _text(ck.get("reason"), TEXT_MAX).startswith("reload failed") and _text(ck.get("to")) == here[:12]
        if not reload_of_here:
            latest.pop(CHECKOUT_WHAT)
    return (s if s and s.get("ok") is False else None), [u for u in latest.values() if u.get("ok") is False]


def _reason(v: Any) -> str:
    return SCH.redact(_text(v, TEXT_MAX))


def card_alerts(m: dict, server: str = "") -> list[dict]:
    """The failure lines of a card: {kind: setup | update, at, reason} with a setup's `step`, an update's `what`, `from` and `to`."""
    setup, updates = machine_alerts(m, server)
    out: list[dict] = []
    if setup:
        out.append({"kind": "setup", "step": _text(setup.get("step")) or "?", "at": _fact_epoch(setup.get("at")), "reason": _reason(setup.get("reason"))})
    for u in updates:
        out.append({"kind": "update", "what": _text(u.get("what")), "from": _text(u.get("from")), "to": _text(u.get("to")),
                    "at": _fact_epoch(u.get("at")), "reason": _reason(u.get("reason"))})
    return out


def follow_line(name: str, publisher_name: str, follow: dict | None, state_dir: Path, heard: bool = True,
                also: set[str] | None = None) -> dict:
    """How the machine stays current: {kind: publisher | follows | self | unreported | unknown, source, at}; `source` ("" when unnamed) and `at`
    (epoch or None) speak for `follows`. `follow` is machines.toml as read (None: not readable). `heard`: stackshot's files hold a reading of the
    machine's own (a puller check-in, its machine.json or a version row); a machine outside the follow list with none is `unreported`, not `self`.
    `also` are the machine's other names (lower case): the list and the records may still be under one."""
    run_on = _text(follow.get("run_on")) if follow else ""
    table = follow.get("machines") if follow else None
    machines = table if isinstance(table, dict) else {}
    names = {name.casefold()} | (also or set())
    key = name if name in machines else next((k for k in machines if k.casefold() in names), name)
    entry = machines.get(key) if isinstance(machines.get(key), dict) else None
    line = {"kind": "self", "source": "", "at": None}
    runs_it = run_on and run_on.casefold() in names
    if name == publisher_name or runs_it or (entry and _text(entry.get("run_on")).casefold() in names):
        return {**line, "kind": "publisher"}
    if follow is None:
        return {**line, "kind": "unknown"}
    if entry is None:
        return line if heard else {**line, "kind": "unreported"}
    recs = [_json(state_dir / f"{n}.json") for n in dict.fromkeys((name, key))
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", n)]
    at = max((_num(r.get("at_epoch")) or 0 for r in recs if isinstance(r, dict)), default=0)
    return {"kind": "follows", "source": run_on or publisher_name, "at": at or None}


def _list_rows(rows: list[dict], listed: ListReading | None) -> list[dict]:
    """The rows of a machine with the list's versions added when no row has a version: a puller's reading is never replaced or blanked."""
    if listed is None or not listed.fresh or not listed.versions or any(r["version"] for r in rows):
        return rows
    return rows + [_row(k, v, "unknown", "") for k, v in listed.versions.items()]


def machines_section(s: Settings, toml: dict, now: float, order: list[Entry], publisher: str, publisher_name: str,
                     listed_machines: list[dict], also: dict, status: dict | None = None,
                     peers: list[dict] | None = None) -> dict:
    """`peers`: the answers held from the peers set in SALA_MACHINE_READINGS_PEERS; None with none set."""
    doc = _json(s.stackshot_state / "site" / "versions.json")
    readings, said = None, {}
    if s.machine_readings_file is not None or peers is not None:
        readings = read_readings(s.machine_readings_file, now) if s.machine_readings_file is not None else None
        if peers is not None:
            readings = merged_readings(readings, peers, now)
        state = "broken" if readings is None else "ok" if readings.fresh else "stale"
        said = {"readings": {"state": state, "at": readings.written if readings else None}}
    if not isinstance(doc, dict):
        if not (readings and readings.by_name):
            return {"ok": False, "ts": None, "cards": [], **said}   # stackshot has not written the machines' versions
        doc = {}   # the readings fill the cards without it
    packages = _packages(doc)
    follow = _toml(s.follow_machines_file)
    server = server_commit(s.stackshot_state)
    listed = list_readings(s, now)
    seen = tailnet_seen(status, listed_machines, also, now)
    minutes = online_minutes(toml)
    lib = _machines_lib()
    shown = lib.shown(listed_machines, s.fleet_names_file) if lib else []
    unmeasured = {n for x in listed_machines if lib and lib.NO_FIGURES_TAG in x["tags"]
                  for n in also.get(x["name"].casefold(), set()) | {x["name"].casefold()}}
    listed_names = {x["letter"]: x["name"] for x in shown if x.get("letter")}
    retired = {x.get("letter") for x in listed_machines if x.get("retired")} - set(listed_names)
    # the names no new device may go by: what a retired letter's fleet state still says, and below every card's own
    known = {n.casefold() for letter, n in _fleet_state_names(s).items() if letter in retired}
    cards = []
    for e in order:
        own_state = e.letter and not e.stale_state
        m = _json(s.stackshot_state / "clients" / "fleet" / e.letter / "machine.json") if own_state else None
        alerts = card_alerts(m, server) if isinstance(m, dict) else []
        filed = listed_names.get(e.letter, e.name)   # the collector files under the list's name
        names = also.get(filed.casefold(), set()) | {filed.casefold(), e.name.casefold()} | e.others
        ordered = list(dict.fromkeys((e.name.casefold(), filed.casefold(), *sorted(names))))
        # the newest reading under any of its names
        lr = min((listed[n] for n in names if n in listed), key=lambda r: r.age or 0.0, default=None)
        puller = puller_online(e.letter, packages, m, now, minutes)
        reading = last_reading(s, ordered)
        sampled = _sampled(reading, now)
        age = now - reading["t"] if sampled and reading else lr.age if lr and lr.fresh and lr.online is not None else None
        outdated = puller_outdated(e.letter, packages, m, age, now, minutes)
        if outdated:   # the puller stopped: sala's newer reading decides
            puller = None
        online = resolve_online(Signals(puller, lr, sampled))
        entry = readings.of(names) if readings else None
        claim = entry.online if entry and entry.fresh else None
        if claim is not None:
            online = claim
        own = list(fleet_rows(e.letter, publisher, packages, online if outdated else None).values()) if e.letter else []
        heard = puller is not None or isinstance(m, dict) or bool(own)
        line = follow_line(e.name, publisher_name, follow, s.follow_state_dir, heard, names)
        known |= names
        rows = _list_rows(own, lr)
        if entry:
            rows = reading_rows(rows, entry.versions, packages, entry.fresh)
        if claim is True:   # a stopped puller's "offline" does not stay on a row of a machine that answers
            rows = [{**r, "state": _state(r["version"], r["latest"])} if r["state"] == "offline" else r for r in rows]
        unseen = card_unseen(names, online, seen, now)
        if entry and claim is not None:
            unseen = None if claim else reading_unseen(names, entry, seen, now)
        seen_health = health(s, ordered, now, entry.points if entry else None)
        why = missing_why(rows, seen_health is not None, entry)
        card = {"name": e.name, "online": online, "alert": bool(alerts),
                      "unseen": unseen,
                      "rows": rows, "alerts": alerts, "follow": line,
                      "health": seen_health, "why": why}
        if entry and entry.versions and not entry.fresh:
            card["readAt"] = entry.read_at   # an old reading's versions are shown with their time
        if names & unmeasured:   # the list's tag: the card has no CPU or memory part at all
            card.update(health=None, figures=False)
            why.pop("figures", None)
        cards.append(card)
    return {"ok": True, "ts": _mtime(s.stackshot_state / "site" / "versions.json"), "cards": cards,
            "foldDays": FOLD_DAYS, "new": new_devices(s, status, listed_machines, also, known, now), **said}


# ---- the answer ------------------------------------------------------------------------------------------------------

def collect(s: Settings, toml: dict | None = None, now: float | None = None,
            saved_order: list[str] | None = None, peers: list[dict] | None = None) -> dict:
    """The whole answer. `toml` is stackshot's settings file as a dict (read now when not given); `now` the moment it is
    for; `saved_order` the owner's order of the cards (card names)."""
    if toml is None:
        toml = C._stackshot_toml()
    now = datetime.now(timezone.utc).timestamp() if now is None else now
    publisher = _text((toml.get("fleet") or {}).get("publisher_letter")) or "a"
    also: dict = {}
    status = tailnet()
    listed = machine_list(s, also, status)
    order = in_saved_order(one_per_install(s, card_order(s, listed, also), listed, now), saved_order or [])
    publisher_name = next((e.name for e in order if e.letter == publisher), "")
    machines = machines_section(s, toml, now, order, publisher, publisher_name, listed, also, status, peers)
    machines["listUnread"] = list_unread(s)
    return {"generated": now, "tzLabel": TZ.label(), "updated": machines.get("ts"), "machines": machines}   # the footer's reading: the versions file's time
