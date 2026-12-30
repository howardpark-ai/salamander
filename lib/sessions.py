#!/usr/bin/env python3
"""lib/sessions.py — the session registry's file operations (phases 1 to 3). Standard library only.

The registry is $SALA_STATE_DIR/sessions.json: one row per session, with an id of its own (uuid4) that outlives a rename
and a fresh conversation. Phases 1 and 2 only record it; phase 3 publishes it (export_doc, used by the heartbeat) and
resolves a reference to a row (resolve, `sessions resolve`), both read-only (docs/session-registry.md).

This file never takes a lock: lib/common.sh runs it under the pane map's lock (fd 6), the same one ledger_write holds, so
the two files are never written by two runs at once. It never raises into its caller's work either: a failure is one line
in sessions.log and exit 1, and the shell ignores it (the pane map is the authority until phase 4).

  sessions.py [--file F] [--log L] [--history H] [--keep DAYS] [--caller WHO] [--machine M] <command> [args]

  dual add|adopt SESSION UUID NAME CWD [--lane L] [--model M] [--effort E]   the pane map took an add/adopt
  dual rename OLD NEW UUID NAME CWD                                          … a rename (the id stays, the old name becomes an alias)
  dual retire SESSION [NAME]                                                 … a retire (state=retired; the row stays)
  set SESSION key=value… [--mint UUID,NAME,CWD,PANE]                         copy fields into the live row (lane, model, effort, project, role, surface, side*, spawned_by, throwaway, no_role);
                                                                             a project, role or side value clears the throwaway tag
  import FILE NAME UUID CWD [--left A,B]                                     move: the row another machine carried, under its own id (A,B: earlier names of it here)
  left NAME UUID TRANSFER                                                    move: the session went to another machine, so its rows here are its own when it comes back
  prepare NAME PANE CWD [--lane L] [--model M] [--effort E]                  spawn: the live row of NAME (made now, without a conversation, if
                                                                             there is none) → its id on stdout, exported to the new pane
  abandon ID                                                                 spawn failed: drop that row if it is live and never had a conversation
  record SESSION --transcript T --why clear|resume|start [--tmachine M]      append a conversation to the row (an id, a unique id prefix of 8+
                                                                             characters, or the live row's name); the same T twice is a no-op;
                                                                             an unknown SESSION is an error (exit 1, nothing written)
  tag SESSION [--project P] [--role front|back] [--surface slack|sala] [--project-key P] [--dry-run]
                                                                             fill project/role/surface of an existing live row (an id, a unique id prefix of
                                                                             8+ characters, or the live row's name); only the given fields change;
                                                                             a retired row, an unknown SESSION, a bad role or a bad surface is an error (exit 1,
                                                                             nothing written); a --role on a row with no project (none given, none on the row) is refused: give it a project first; a slack surface goes with the front role. The row has no separate project_key (the published
                                                                             file derives it from project), so --project-key P sets project
  tag --auto [SESSION] [--record F] [--record-max-age S] [--dry-run]
                                                                             give every live row with no role (or the one named) its project and role
                                                                             from stackshot's project record (the agents map: a top-level entry is front,
                                                                             one under background: is back); a role already on a row is never touched; a
                                                                             name the record does not list is left, with the reason. A row the record lists on
                                                                             one project also takes that agent's `surface` (slack only; a record entry
                                                                             without the field clears a stale slack; an empty one is refused), role or not. Exit 0 done, 3 the
                                                                             one named session is on no agents map, 4 the record cannot answer (missing,
                                                                             stale, unreadable: nothing written)
  back-names [--record F] [--record-max-age S] [--roles F] [--roles-max-age S]
                                                                             read-only: the live background agents' names, one per line (a row with
                                                                             no role counts by what the record says of it, else by the roles file:
                                                                             stackshot's roles.json, a front or back entry that is not retired
                                                                             and does not name another project than the row's
                                                                             (an entry or a row with no project is never refused); the project's
                                                                             keeper is a mark on one front or back agent ("keeper": true) and counts
                                                                             with that agent's role; an entry whose role is the old "keeper" is not counted)
  front-names [--record F] [--record-max-age S] [--roles F] [--roles-max-age S]
                                                                             read-only: the same for the live front agents
  project-sessions [--record F] [--record-max-age S] [--roles F] [--roles-max-age S]
                                                                             read-only: the live agents grouped by project, one line `<project key> TAB <name> TAB
                                                                             <front|back>` each (the key without its `projects/` prefix): a live row that is no side
                                                                             session, whose project is the row's own, else the one the record lists it on, else
                                                                             the roles file's, and whose role is found as back-names finds it. A row with no project
                                                                             or no role is left out. The idle sleep tick groups sessions by it
  slack-names                                                                read-only: the names of the live rows whose surface is slack, one per line
  record-surface NAME [--project P] [--record F] [--record-max-age S]
                                                                             read-only: the surface the project record gives the agent NAME (on P's map when
                                                                             --project is given, else on the one project that lists it): `slack` or `sala`
                                                                             on stdout, exit 0. Exit 3 the record does not place the name (on no map, or on
                                                                             several projects), 4 the record cannot answer, 5 it places it but the surface
                                                                             cannot be used (an empty or null surface, a value sala does not know, a back
                                                                             agent called slack); the reason on stderr. It reads only the project record
                                                                             (never the registry). `spawn` asks it before choosing the start directory
  list [--all] [--full] [--json]                                               the registry, read-only; rows with nothing but a name fold into one line unless --full (a slack row shows [slack] after its role; --json
                                                                             carries `surface` only on such a row)
  resolve REF [--live] [--json]                                              phase 3, read-only: REF is a session id (or a unique prefix of 8+
                                                                             characters), a transcript id, a name, an alias or role:<project>/<role>.
                                                                             Exit 0 found, 1 none (or the file unreadable), 2 ambiguous (the candidates
                                                                             listed); never picks among several
  transcript REF [--json]                                                    read-only: where the conversations of a session are on disk (needs
                                                                             --projects DIR, the CLI's projects directory): the current one first,
                                                                             then the earlier ones, with each file's path; the same exit codes as resolve
  relane [--dry-run]                                                         every row (live and retired) whose lane is a renamed lane's old name takes the
                                                                             current one (awsplatform -> aws-platform); prints how many; idempotent
  migrate --map F [--lanes F] [--models F] [--renames F] [--dry-run]         one row per pane-map row that has no live row
  check --map F [--lanes F] [--models F] [--dry-run]                         drift between the registry and the pane map: report, repair
  aliases [--older-than AGE] [--keep-alias NAME]… [--renames F] [--apply]    old-name aliases whose rename is older than AGE (default 3d; no known rename time counts as
                                                                             old): prints what it would drop and changes nothing; --apply copies the file to the history
                                                                             folder, writes it atomically, reads it back and prints the count. A dropped alias is
                                                                             recorded in the file's top-level `dropped_aliases` so `migrate` never fills it again
"""
import argparse, datetime, glob, json, os, re, shutil, sys, tempfile, uuid
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # the helpers run with -I -S: the script's folder is not on the path by itself
import lanewords   # the lane words (lib/lanewords.py): an old word is read as the lane's current code

# side, side_origin, side_item, side_at: a side session (spawn --side, docs/side-sessions.md) marks its row "1" with the agent it was
# forked from, the board item it is about and when it started; unpublished (EXPORT_KEYS leaves them out)
# spawned_by: the session that started a throwaway (no project, no role, not a side session), written by spawn; `sala op retire NAME
# --from CALLER` takes no --words only when this is CALLER (lib/op.sh); unpublished too
# throwaway: "1" on a row a bare `sala spawn` made (no project, no role, no side flag); `sala op retire NAME --from
# ANY` takes no --words for a row that carries it, whoever started it (lib/op.sh); unpublished too. Cleared by `set`/`tag` the moment the row gets a
# project, a role or a side mark, so a tag never outlives the row being a throwaway.
# no_role: "1" on a row `spawn --project K --role none` made, a session the owner works with that is on no project's agents map (no role, not listed, the
# gate and the unregistered-agent watch skip it); unpublished. Cleared the moment the row gets a role.
FIELDS = ("lane", "model", "effort", "project", "role", "side", "side_origin", "side_item", "side_at", "spawned_by", "throwaway", "no_role")
UNTAGGING = ("project", "role", "side")   # a non-empty value for one of these ends the row's life as a throwaway
# surface: where a front agent talks with the owner. Absent means `sala` (a pane the owner reads in sala); `slack` is an agent that answers
# his Slack app messages. A row stores the field only when it is slack (like stackshot's project record, `agents.<name>.surface`), so no
# existing row changes; any other value is refused wherever it is read or written (set, tag, a row's load, the published file).
SURFACES = ("sala", "slack")
DEFAULT_SURFACE = "sala"
SETTABLE = FIELDS + ("cwd", "pane", "surface")
MOVED_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")   # a registry or conversation id another machine sent (cmd_import)
# a lane that was renamed (Mon Oct 26th 2026: awsplatform -> aws-platform; Sun Nov 1st: max -> subscription-1, team -> subscription-2): a
# registry row written before still says the old word; it is read as the lane's current code on the way in (mint, set, check) and on the
# way out (the published file, the list), and written in the current code when a row is written. Only `relane` rewrites a stored row, and
# only for the lanes in MIGRATED (the awsplatform migration): max and team rows are never rewritten in place.
norm_lane = lanewords.norm_lane
MIGRATED = {"awsplatform": "aws-platform"}


def migrated_lane(v):
    return MIGRATED.get(v, v) if isinstance(v, str) else v


class RegistryError(Exception):
    pass


def check_surface(v, what):
    """The surface value `v` as a vocabulary word (None for no value), else a RegistryError naming `what` read or wrote it."""
    if v in (None, ""):
        return None
    if v not in SURFACES:
        raise RegistryError("%s: surface must be %s, not '%s'" % (what, " or ".join(SURFACES), v))
    return v


def row_surface(row):
    """slack for a row stored as a Slack agent, else None (sala: the field is absent). A hand-written `sala` or null reads as absent."""
    return "slack" if (row or {}).get("surface") == "slack" else None


def clean_row(row):
    """A copy of `row` for output: `surface` only when it is slack."""
    o = dict(row)
    if row_surface(row):
        o["surface"] = "slack"
    else:
        o.pop("surface", None)
    return o


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Registry:
    def __init__(self, a):
        self.path, self.log, self.history = a.file, a.log, a.history
        self.keep, self.caller, self.machine = a.keep, a.caller, a.machine
        self.data = None
        self.dirty = False
        self.lines = []

    # -- reading and writing the file ------------------------------------------------------------------------------
    def load(self):
        if not os.path.exists(self.path) or os.path.getsize(self.path) == 0:
            self.data = {"schema": 1, "sessions": {}}
            return self
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except Exception as e:  # a corrupt file is never overwritten: the caller gets the reason, the file stays as it is
            raise RegistryError("%s is not readable JSON (%s) - left as it is; restore a copy from %s or delete it" % (self.path, e, self.history)) from e
        if not isinstance(d, dict) or not isinstance(d.get("sessions"), dict):
            raise RegistryError("%s has no \"sessions\" object - left as it is" % self.path)
        for r in d["sessions"].values():   # a surface other than sala or slack is no row this version can read: say which, never guess
            if isinstance(r, dict) and r.get("surface") not in (None, "") + SURFACES:
                raise RegistryError("%s: the row of %s has surface '%s' - left as it is; a surface is %s (remove the field for a sala session)"
                                    % (self.path, r.get("name") or r.get("id"), r.get("surface"), " or ".join(SURFACES)))
        self.data = d
        return self

    def save(self):
        if not self.dirty:
            return
        d = os.path.dirname(self.path) or "."
        os.makedirs(d, exist_ok=True)
        rows = sorted(self.data["sessions"].values(), key=lambda r: (r.get("created") or "", r.get("name") or "", r["id"]))
        self.data["sessions"] = {r["id"]: r for r in rows}
        self.data["schema"] = 1
        self.data["written"] = now()
        fd, tmp = tempfile.mkstemp(prefix=os.path.basename(self.path) + ".", dir=d)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            self.history_copy()
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        self.dirty = False

    def history_copy(self):  # the file as it was, before it is replaced (like the pane map's map-history/); older than KEEP days pruned
        if not self.history or not os.path.exists(self.path) or os.path.getsize(self.path) == 0:
            return
        try:
            os.makedirs(self.history, exist_ok=True)
            ts = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
            dst = os.path.join(self.history, "sessions.%s.json" % ts)
            if os.path.exists(dst):
                dst = os.path.join(self.history, "sessions.%s.%d.json" % (ts, os.getpid()))
            shutil.copy2(self.path, dst)
            cutoff = datetime.datetime.now().timestamp() - self.keep * 86400
            for n in os.listdir(self.history):
                p = os.path.join(self.history, n)
                if n.startswith("sessions.") and n.endswith(".json") and os.path.getmtime(p) < cutoff:
                    os.unlink(p)
        except OSError:
            pass  # a history copy that cannot be made never stops the write

    def note(self, op, session, rid, detail):  # one line per change, buffered: written only once the file is
        self.lines.append("\t".join([datetime.datetime.now().astimezone().isoformat(timespec="seconds"), op, session or "-", rid or "-", detail, self.caller]))

    def flush_log(self):
        if not self.lines or not self.log:
            return
        try:
            os.makedirs(os.path.dirname(self.log) or ".", exist_ok=True)
            with open(self.log, "a", encoding="utf-8") as f:
                f.write("\n".join(self.lines) + "\n")
        except OSError:
            pass
        self.lines = []

    # -- rows ---------------------------------------------------------------------------------------------------------
    @property
    def rows(self):
        return self.data["sessions"]

    def live(self, name=None, pane=None):  # the live row for a name (first), else for a pane; the newest if more than one
        best = None
        for key, val in (("name", name), ("pane", pane)):
            if not val:
                continue
            c = [r for r in self.rows.values() if r.get("state") == "live" and r.get(key) == val]
            if c:
                c.sort(key=lambda r: r.get("created") or "")
                best = c[-1]
                break
        return best

    def mint(self, name, pane, uuid_, cwd, why, **fields):
        rid = str(uuid.uuid4())
        row = {"id": rid, "name": name, "project": None, "role": None, "lane": None, "model": None, "effort": None,
               "side": None, "side_origin": None, "side_item": None, "side_at": None, "spawned_by": None, "throwaway": None, "no_role": None, "pane": pane or name, "cwd": cwd or None, "machine": self.machine, "created": now(), "state": "live",
               "aliases": [], "transcripts": []}
        for k in FIELDS:
            if fields.get(k) not in (None, ""):
                row[k] = norm_lane(fields[k]) if k == "lane" else fields[k]
        if uuid_:
            row["transcripts"].append({"id": uuid_, "machine": self.machine, "at": row["created"], "why": why})
        self.rows[rid] = row
        self.dirty = True
        return row

    def renamed(self, row, new, *also):  # the row takes a new name; the names it had (and any in `also`) are kept as aliases
        for old in (row["name"],) + also:
            if old and old != new and old not in row["aliases"]:
                row["aliases"].append(old)
        if new in row["aliases"]:  # renamed back to an old name: it is the name now, not an alias
            row["aliases"].remove(new)
        row["name"] = new

    def retire_row(self, row, why):
        row["state"] = "retired"
        row["retired_at"] = now()
        self.dirty = True
        self.note("retire", row["name"], row["id"], why)


def nz(v):
    return None if v in (None, "", "-") else v


# -- the commands ---------------------------------------------------------------------------------------------------------
def cmd_dual(R, a):
    op = a.args[0]
    if op in ("add", "adopt"):
        sess, uuid_, name, cwd = (a.args[1:5] + ["", "", "", ""])[:4]
        name = name or sess
        row = R.live(name, sess)
        if row is None:
            row = R.mint(name, sess, uuid_, cwd, op, lane=a.lane, model=a.model, effort=a.effort)
            R.note(op, sess, row["id"], "minted %s (%s)" % (name, uuid_))
            return
        before = json.dumps(row, sort_keys=True)
        if row["name"] != name:
            R.renamed(row, name)
        row["pane"] = sess
        if cwd:
            row["cwd"] = cwd
        if uuid_ and uuid_ not in [t["id"] for t in row["transcripts"]]:
            row["transcripts"].append({"id": uuid_, "machine": R.machine, "at": now(), "why": op})
        if json.dumps(row, sort_keys=True) != before:
            R.dirty = True
            R.note(op, sess, row["id"], "reused %s (%s)" % (name, uuid_))
    elif op == "rename":
        old, new, uuid_, name, cwd = (a.args[1:6] + ["", "", "", "", ""])[:5]
        name = name or new
        row = R.live(old, old)
        for other in [r for r in R.rows.values() if r.get("state") == "live" and r is not row and r.get("name") == name]:
            R.retire_row(other, "superseded by the rename of %s to %s" % (old, name))  # one live row per name
        if row is None:
            row = R.mint(name, new, uuid_, cwd, "adopt", lane=a.lane, model=a.model, effort=a.effort)  # the registry had no row for it: made from the map's
            R.renamed(row, name, old)
            R.note("rename", old, row["id"], "%s -> %s (no row for it; minted)" % (old, name))
            return
        R.renamed(row, name, old)
        row["pane"] = new
        if cwd:
            row["cwd"] = cwd
        R.dirty = True
        R.note("rename", old, row["id"], "%s -> %s" % (old, name))
    elif op == "retire":
        sess, name = (a.args[1:3] + ["", ""])[:2]
        row = R.live(name or sess, sess) or R.live(sess, None)
        if row is None:
            return
        R.retire_row(row, "retired")
    else:
        raise RegistryError("unknown dual op '%s'" % op)


def cmd_set(R, a):
    sess, pairs = a.args[0], a.args[1:]
    row = R.live(sess, sess)
    if row is None:
        if not a.mint:
            R.note("set", sess, None, "no live row, nothing to set (%s)" % " ".join(pairs))
            return
        uuid_, name, cwd, pane = (a.mint.split(",") + ["", "", "", ""])[:4]
        row = R.mint(name or sess, pane or sess, uuid_, cwd, "adopt")
        R.note("mint", sess, row["id"], "minted by a %s write" % pairs[0].split("=")[0])
    ch = []
    for p in pairs:
        k, _, v = p.partition("=")
        if k not in SETTABLE:
            raise RegistryError("cannot set '%s'" % k)
        v = nz(v)
        if k == "lane":
            v = norm_lane(v)
        if k == "surface":   # stored only when slack: sala (or no value) takes the field off the row
            v = "slack" if check_surface(v, "set %s" % sess) == "slack" else None
            if "surface" in row and (row_surface(row) != v or v is None):
                ch.append("surface %s -> %s" % (row.get("surface"), v))
                row.pop("surface")
            if v and row_surface(row) != v:
                ch.append("surface None -> slack")
                row["surface"] = v
            continue
        if row.get(k) != v:
            ch.append("%s %s -> %s" % (k, row.get(k), v))
            row[k] = v
    if row_surface(row) and row.get("role") == "back":
        raise RegistryError("a slack agent is a front agent: %s has role back" % row.get("name"))
    if row.get("throwaway") and any(row.get(k) for k in UNTAGGING):   # the row is an agent or a side session now: no longer a throwaway
        ch.append("throwaway %s -> None" % row["throwaway"])
        row["throwaway"] = None
    if row.get("no_role") and row.get("role"):   # a role was given: the row is an agent now, no longer a session with none
        ch.append("no_role %s -> None" % row["no_role"])
        row["no_role"] = None
    if ch:
        R.dirty = True
        R.note("set", sess, row["id"], "; ".join(ch))


def cmd_relane(R, a):
    n = 0
    for r in R.rows.values():
        if isinstance(r.get("lane"), str) and migrated_lane(r["lane"]) != r["lane"]:
            n += 1
            if not a.dry_run:
                R.note("set", r.get("name") or "-", r.get("id"), "lane %s -> %s (the lane was renamed)" % (r["lane"], migrated_lane(r["lane"])))
                r["lane"] = migrated_lane(r["lane"])
                R.dirty = True
    print("%d row(s) %s" % (n, "would change" if a.dry_run else "changed"))


WHYS = ("clear", "resume", "start")   # `record`: what made the conversation (a /clear, a resume, a fresh start); add/adopt/import are the writers' own


def cmd_prepare(R, a):
    """spawn, before the session exists: its registry id, so the pane can be given it (SALA_SESSION_ID) and its own hooks can name the
    row. The live row of the name is reused (one live row per name); else a row without a conversation is made, and the conversation
    of the pane's first claude lands on it through ledger_write's add (which reuses a live row by name)."""
    name, pane, cwd = (a.args[:3] + ["", "", ""])[:3]
    if not name:
        raise RegistryError("prepare needs a NAME")
    row = R.live(name, pane or name)
    if row is None:
        row = R.mint(name, pane or name, "", cwd, "spawn", lane=a.lane, model=a.model, effort=a.effort)
        R.note("prepare", name, row["id"], "minted %s for a spawn" % name)
    print(row["id"])


def cmd_abandon(R, a):
    """spawn failed before its claude was up: drop the row `prepare` made. Only a live row that never had a conversation goes; a row
    that has one (a reused row, a spawn that got far enough to be mapped) is kept and `sessions --check` judges it."""
    rid = a.args[0] if a.args else ""
    row = R.rows.get(rid)
    if row is None or row.get("state") != "live" or row.get("transcripts"):
        return
    del R.rows[rid]
    R.dirty = True
    R.note("abandon", row["name"], rid, "dropped: the spawn did not come up")


def find_session(R, ref):  # a registry id, else the live row's name, else a unique id prefix of 8+ characters (`sala sessions` lists 8)
    if ref in R.rows:
        return R.rows[ref]
    named = R.live(ref, None)
    if named is not None:
        return named
    if len(ref) >= 8 and all(c in "0123456789abcdef-" for c in ref):
        c = [r for i, r in R.rows.items() if i.startswith(ref)]
        if len(c) == 1:
            return c[0]
        if len(c) > 1:
            raise RegistryError("'%s' matches %d sessions (%s): give more of the id" % (ref, len(c), ", ".join(x["id"][:13] for x in c)))
    raise RegistryError("no session '%s' (not an id, not the name of a live session): nothing recorded" % ref)


# -- a setting that names a session -------------------------------------------------------------------------------------------
# A config value that names a session holds its registry id (the whole id, or a unique prefix of 8+ characters) or its name. An id follows the session
# through a rename, a relaunch and a new conversation; a name is matched as written, so it means whoever holds it now. An alias matches nothing.
def setting_row(rows, entry):
    """The live row `entry` addresses BY ID; None for a name (a live row holding the name wins over an id prefix) and for anything else."""
    if not _hex_prefix(entry or ""):
        return None
    live = [r for r in rows.values() if r.get("state") == "live"]
    if any(r.get("name") == entry for r in live):
        return None
    found = [r for r in live if (r.get("id") or "").startswith(entry)]
    return found[0] if len(found) == 1 else None


def cmd_setting(R, a):
    """For each entry of a setting, the word(s) to compare a session with: an id's session by the name it has now (and its tmux session, when that
    differs), any other entry as it is."""
    for entry in a.args:
        row = setting_row(R.rows, entry)
        for word in dict.fromkeys([row.get("name"), row.get("pane")] if row else [entry]):
            if word:
                print(word)


def cmd_live_id(R, a):
    """The id of the live row named (first name that has one); nothing when none has."""
    for name in a.args:
        row = R.live(name, None)
        if row is not None:
            print(row["id"])
            return


def cmd_pane_id(R, a):
    """The id of the live row of one session as sala calls it: by its name, else by its tmux session (an adopted one's differ)."""
    row = R.live(a.args[0], a.args[0]) if a.args else None
    if row is not None:
        print(row["id"])


def cmd_record(R, a):
    """An explicit fresh start (the SessionStart hook's clear, resume, start; unpark's resume): the conversation joins the row's grow-only
    list. Idempotent: a conversation the row already lists (any `why`) changes nothing."""
    if not a.args:
        raise RegistryError("record needs a session id or name")
    if not a.transcript:
        raise RegistryError("record needs --transcript <claude session id>")
    if a.why not in WHYS:
        raise RegistryError("record needs --why %s, not '%s'" % ("|".join(WHYS), a.why or ""))
    row = find_session(R, a.args[0])
    if a.transcript in [t.get("id") for t in row.get("transcripts", [])]:
        return
    row.setdefault("transcripts", []).append({"id": a.transcript, "machine": a.tmachine or R.machine, "at": now(), "why": a.why})
    R.dirty = True
    R.note("record", row["name"], row["id"], "%s (%s)" % (a.transcript, a.why))


ROLES = ("front", "back")   # `tag`: the role vocabulary of stackshot-contracts.md interface 19 (spawn --role takes the same two)


def seats(reader):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import roster
    return roster.Seats(reader)


def board_front(project):
    """The front agent the roster gives PROJECT's board, "" when it cannot say (lib/roster.py, common.sh one_front_refuse)."""
    return seats("one_front").board_front(project)


def cmd_tag(R, a):
    """Fill `project`, `role` and/or `surface` of an existing live row (a row made without `spawn --project --role`, an adopted one). Only the given
    fields are written. `project_key` is not a stored field: export_doc derives it from `project`, so --project-key is the same field
    under the published name (both given and different is an error). `--surface slack` marks a front agent that answers the owner's Slack app
    messages; `--surface sala` (the default, stored as no field) takes the mark off."""
    if len(a.args) != 1:
        raise RegistryError("tag needs exactly one session id or name")
    proj, pkey, role, surface = a.project, a.project_key, a.role, a.surface
    if proj is not None and pkey is not None and proj != pkey:
        raise RegistryError("--project '%s' and --project-key '%s' differ: the row has one value (project_key is derived from project)" % (proj, pkey))
    if proj is None:
        proj = pkey
    if proj is None and role is None and surface is None:
        raise RegistryError("tag needs --project, --role, --surface or --project-key")
    if proj is not None and (not proj.strip() or any(c.isspace() or ord(c) < 32 for c in proj)):
        raise RegistryError("--project needs a gbrain page key without spaces (for example projects/salamander), not '%s'" % proj)
    if role is not None and role not in ROLES:
        raise RegistryError("--role must be %s, not '%s'" % (" or ".join(ROLES), role))
    if surface is not None:
        if surface not in SURFACES:
            raise RegistryError("--surface must be %s, not '%s'" % (" or ".join(SURFACES), surface))
    row = find_session(R, a.args[0])
    if row.get("state") != "live":
        raise RegistryError("session '%s' (%s) is retired: a retired row is not tagged" % (row.get("name"), row["id"]))
    if surface == "slack" and (role or row.get("role")) != "front":
        raise RegistryError("a slack agent is a front agent: give --surface slack with --role front (the row's role is %s)" % (role or row.get("role") or "not set"))
    if role == "back" and surface != "sala" and row_surface(row):
        raise RegistryError("%s is a slack agent, and a slack agent is a front agent: --role back needs --surface sala too" % row.get("name"))
    chat = os.environ.get("SALA_CHAT_SESSION", "")
    loose = None   # the roster's entry for an agent of no project: the only agent, with the chat session, that takes a role without one
    if role is not None and not (proj or row.get("project")) and not (role == "front" and row.get("name") == chat):
        loose = seats("tag").loose(row.get("name"))
        if loose is None or bool(loose.get("front")) != (role == "front"):
            raise RegistryError("refused: %s has no project, so --role %s is not set: give the row a project first (--project <page key>, in the same command or before); "
                                "without one only the chat session (front) or an agent its board's roster lists on no project takes its role" % (row.get("name"), role))
    if role == "front" and chat and loose is None and row.get("name") != chat and row.get("name") != board_front(proj or row.get("project") or ""):
        raise RegistryError("refused: SALA_CHAT_SESSION=%s is set, so only %s or the board's front agent may take --role front; a project's lead is --role back" % (chat, chat))
    ch = apply_tag(R, row, proj, role, a.dry_run, surface)
    if not ch:
        print("sessions tag: %s (%s) already has that: nothing changed" % (row["name"], row["id"][:8]))
        return
    print("sessions tag: %s %s (%s): %s" % ("would tag" if a.dry_run else "tagged", row["name"], row["id"][:8], "; ".join(ch)))
    p2, r2 = proj or row.get("project"), role or row.get("role")
    if p2 and r2:
        same = [x["name"] for x in R.rows.values() if x is not row and x.get("state") == "live" and x.get("project") == p2 and x.get("role") == r2]
        if same:
            print("note: %s also fills role:%s/%s, so resolving it is ambiguous until one of them is retagged" % (", ".join(same), p2, r2))


def apply_tag(R, row, proj, role, dry_run, surface=None):
    """Write project, role and/or surface into a live row (never called for a field that is None); a tagged row is no throwaway any more. `surface`
    is sala or slack (None: not given): the row stores it only when slack, so sala takes the field off. Returns the list of changes made (or, in a
    dry run, that would be made); a dry run changes nothing, not even the log buffer."""
    ch = []
    for k, v in (("project", proj), ("role", role)):
        if v is not None and row.get(k) != v:
            ch.append("%s %s -> %s" % (k, row.get(k), v))
            if not dry_run:
                row[k] = v
    if surface is not None:
        want = "slack" if check_surface(surface, "tag %s" % row.get("name")) == "slack" else None
        if row_surface(row) != want or ("surface" in row and want is None):
            ch.append("surface %s -> %s" % (row_surface(row), want))
            if not dry_run:
                if want:
                    row["surface"] = want
                else:
                    row.pop("surface", None)
    if row.get("throwaway") and ch:
        ch.append("throwaway %s -> None" % row["throwaway"])
        if not dry_run:
            row["throwaway"] = None
    if row.get("no_role") and row.get("role") and ch:
        ch.append("no_role %s -> None" % row["no_role"])
        if not dry_run:
            row["no_role"] = None
    if ch and not dry_run:
        R.dirty = True
        R.note("tag", row["name"], row["id"], "; ".join(ch))
    return ch


# -- the role of a row nobody tagged: derived from stackshot's project record (docs/stackshot-contracts.md, interface 20) ---------------
# A row that `spawn --project --role` did not make (the one-time import of the pane map, an adopted pane, a bare spawn of a name a project
# lists) has no role. Which role a session fills is not sala's to decide: the project's agents map says it, and stackshot publishes the
# map in projects.json (a top-level entry is a front agent, one under `background:` a back agent). `tag --auto` and `back-names` read
# it with the reading rule of interface 20: schema 1, written at most RECORD_MAX_AGE seconds ago; else they answer nothing.
RECORD_MAX_AGE = 600


class RecordUnavailable(Exception):
    pass


def _record_surface(ag):
    """The `surface` of a record entry, keeping an ABSENT field (None: the contract defaults it to sala) apart from a PRESENT one that holds no
    value (an empty string or a JSON null, both returned as ""): the second is refused, never read as sala (it could clear a Slack tag)."""
    if "surface" not in ag:
        return None
    v = ag["surface"]
    return "" if v is None else v


def load_record(path, max_age, keys_out=None):
    """name -> [(project page key, front, surface)] for every agent of every live project in the project record (surface: the entry's `surface` as
    written; None when the entry has NO such field, which is a sala session; "" when the field is there and empty or null, which is no value and
    is never read as sala, see _surface_unusable); RecordUnavailable with the reason."""
    if not path:
        raise RecordUnavailable("no project record is configured")
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict) or d.get("schema") != 1:
            raise RecordUnavailable("the project record %s is not schema 1" % path)
        gen = datetime.datetime.fromisoformat(str(d["generated"]).replace("Z", "+00:00")).timestamp()
        age = datetime.datetime.now(datetime.timezone.utc).timestamp() - gen
        if age > max_age or age < -60:
            raise RecordUnavailable("the project record %s is stale (written %d s ago)" % (path, age))
        projects = d["projects"]
        if not isinstance(projects, dict):
            raise RecordUnavailable("the project record %s has no projects" % path)
    except RecordUnavailable:
        raise
    except OSError as e:
        raise RecordUnavailable("no project record at %s (%s)" % (path, e.strerror or e)) from e
    except Exception as e:
        raise RecordUnavailable("the project record %s is unreadable (%s)" % (path, e)) from e
    out = {}
    for p in projects.values():
        if not isinstance(p, dict) or p.get("retired") is True or not isinstance(p.get("key"), str) or not isinstance(p.get("agents"), dict):
            continue
        if keys_out is not None:
            keys_out.add(p["key"])
        for name, ag in p["agents"].items():
            if isinstance(ag, dict) and isinstance(ag.get("front"), bool):
                out.setdefault(name, []).append((p["key"], ag["front"], _record_surface(ag)))
    return out


# The roles file: stackshot keeps $HOME/.local/state/stackshot/roles.json ({"generated": "<ISO Z>", "ids": {...}, "sessions": {name: {"role":
# "front"|"back", "project": key, "live": bool[, "keeper": true][, "retired": true][, "page_owed": true]}}}), rewritten every few minutes: the one answer
# sala's Overview Role column shows. The back agents' lane rule reads it (back-names, front-names) for a row that has no role and that the project
# record does not place either (a project's own session, with no role on its row and on no agents map). It is read with the same rule as the
# record (written at most ROLES_MAX_AGE seconds ago, else it answers nothing). It matches a row by name, and gives a row its role only when the row
# does not contradict it: a row whose `project` differs from the entry's project gets nothing from the file (a name reassigned to another project
# must not inherit its former project's role from a snapshot that is still fresh).
ROLES_MAX_AGE = 1800


def load_roles(path, max_age):
    """name -> (role, project) for every entry of the roles file with a "front" or "back" role that is not retired (any other role is not counted;
    project is the entry's project key, None when it has none); RecordUnavailable with the reason (not configured, missing, unreadable, no "sessions" object, stale).
    The project's keeper is a mark on one front or back agent (`"keeper": true` on its entry), never a role of its own: a marked entry counts with its
    own role (a marked builder as back, a marked -main agent or other non-builder as front), is dropped when retired like any other, and the flag changes
    nothing for an entry without it. An entry whose role is the old "keeper" is not counted,
    flagged or not."""
    if not path:
        raise RecordUnavailable("no roles file is configured")
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise RecordUnavailable("the roles file %s is not an object" % path)
        gen = datetime.datetime.fromisoformat(str(d["generated"]).replace("Z", "+00:00")).timestamp()
        age = datetime.datetime.now(datetime.timezone.utc).timestamp() - gen
        if age > max_age or age < -60:
            raise RecordUnavailable("the roles file %s is stale (written %d s ago)" % (path, age))
        sessions = d["sessions"]
        if not isinstance(sessions, dict):
            raise RecordUnavailable("the roles file %s has no sessions" % path)
    except RecordUnavailable:
        raise
    except OSError as e:
        raise RecordUnavailable("no roles file at %s (%s)" % (path, e.strerror or e)) from e
    except Exception as e:
        raise RecordUnavailable("the roles file %s is unreadable (%s)" % (path, e)) from e
    out = {}
    for name, e in sessions.items():
        if isinstance(e, dict) and e.get("role") in ("front", "back") and e.get("retired") is not True:
            out[name] = (e["role"], e["project"] if isinstance(e.get("project"), str) and e["project"].strip() else None)
    return out


def _project_id(p):
    """A project key compared by what it names: a registry row's `project` is a page key (projects/<slug>), the roles file may give the bare <slug>."""
    p = p.strip()
    return p[len("projects/"):] if p.startswith("projects/") else p


def roles_role(row, roles):
    """The role the roles file gives a live row, else None: the entry of the row's name, unless the row has a project and the entry names a
    different one (a row with no project, an entry with none, or the same project agree)."""
    ent = roles.get(row["name"])
    if ent is None:
        return None
    role, proj = ent
    if proj and isinstance(row.get("project"), str) and row["project"].strip() and _project_id(row["project"]) != _project_id(proj):
        return None
    return role


def derive_role(row, rec):
    """(project, role, None) for a live row with no role that the record lists on exactly one project, else (None, None, why it is left)."""
    if row.get("side"):
        return None, None, "a side session is on no agents map"
    hits = rec.get(row.get("name"))
    if not hits:
        return None, None, "on no project's agents map"
    if len(hits) > 1:
        return None, None, "on the agents maps of several projects (%s)" % ", ".join(sorted(h[0] for h in hits))
    key, front, _surface = hits[0]
    if row.get("project") and row["project"] != key:
        return None, None, "its row says project %s, the record lists it on %s" % (row["project"], key)
    return key, "front" if front else "back", None


def _surface_hit(row, rec):
    """((project key, front, surface), None) for a live row the record lists on exactly one project, else (None, why it is not placed)."""
    if row.get("side"):
        return None, "a side session is on no agents map"
    hits = rec.get(row.get("name"))
    if not hits:
        return None, "on no project's agents map"
    if len(hits) > 1:
        return None, "on the agents maps of several projects (%s)" % ", ".join(sorted(h[0] for h in hits))
    key = hits[0][0]
    if row.get("project") and row["project"] != key:
        return None, "its row says project %s, the record lists it on %s" % (row["project"], key)
    return hits[0], None


def _surface_unusable(front, surface):
    """Why a surface the record gives cannot be used (an empty value, a value sala does not know, a back agent called slack), else None. None is an
    entry with no `surface` field: sala, as the contract says. An empty string or a JSON null is a field that is there with no value: unusable."""
    if surface is None:
        return None
    if surface == "":
        return "the record gives it an empty surface: a surface is %s (leave the field out for a sala session)" % " or ".join(SURFACES)
    if surface not in SURFACES:
        return "the record gives it surface '%s': a surface is %s" % (surface, " or ".join(SURFACES))
    if surface == "slack" and not front:
        return "the record lists it as a slack agent under background: (a slack agent is a front agent)"
    return None


def derive_surface(row, rec):
    """(surface, None) for a live row the record lists on exactly one project (the same match as derive_role): `slack` when that agent's entry says so,
    `sala` when the entry has no `surface` field (so a stale slack on the row is cleared); (None, why it is left) for a row the record does not
    place, a side session, an entry whose `surface` is empty (or null) or a surface sala does not know, or a back agent that the record calls slack
    (a slack agent is a front agent)."""
    hit, why = _surface_hit(row, rec)
    if hit is None:
        return None, why
    why = _surface_unusable(hit[1], hit[2])
    if why:
        return None, why
    return (hit[2] if hit[2] is not None else DEFAULT_SURFACE), None


def surface_refusal(row, rec):
    """The reason when the record places the row on one project and gives it a surface that cannot be used, else None (a row the record does not
    place is no refusal: that is the usual case of a row with a role)."""
    hit, _why = _surface_hit(row, rec)
    return None if hit is None else _surface_unusable(hit[1], hit[2])


def _auto_surface_of_roled_row(R, row, rec, dry_run):
    """`tag --auto` for a live row that has a role: only its surface follows the record. The changes made (or, in a dry run, that would be made);
    [] for nothing to change (a row the record does not place included); None when a reason was printed and the row is left as it is (a surface the record gives that cannot be used, a back row called slack). A row whose role is back
    is never made a slack row (a slack agent is a front agent, and `tag` refuses the same pair): the record calling it front and slack does not
    change the row's role here, so the surface stays off and the reason is said."""
    sf, _why = derive_surface(row, rec)
    if not sf:
        why = surface_refusal(row, rec)
        if why:   # the record places the row but its surface cannot be used: the row stays as it is and the reason is said
            print("sessions tag --auto: left %s (%s): %s" % (row["name"], row["id"][:8], why))
            return None
        return []
    if sf == "slack" and row.get("role") == "back":
        print("sessions tag --auto: left %s (%s): the record lists it as a slack agent but its row has role back (a slack agent is a front agent): the row is not changed; tag it --role front --surface slack by hand if the record is right"
              % (row["name"], row["id"][:8]))
        return None
    return apply_tag(R, row, None, None, dry_run, sf)


def cmd_tag_auto(R, a):
    """`tag --auto [SESSION]`: give every live row that has no role (or the one named) its project and role from the project record. A role
    already on a row is never touched; a row the record does not list (a throwaway, a scratch session, a side session) is left, with the
    reason; except the board's own front or back agent on no project (roster.Seats.own_side), which takes its role from the roster and no project. A row the record lists on one project (with a role or without) also takes that agent's `surface` from it: `slack` when the entry
    says so, and a stale `slack` on the row is cleared when the entry says nothing; a row the record does not place keeps its surface. A row
    the record places with a surface that cannot be used (a value sala does not know, a back agent called slack) is left exactly as it is, with
    the reason; a back row is never made slack. Idempotent. Exit 0 done (or nothing to do), 1 an error, 3 the one named session is on no agents map, 4 the record cannot answer
    (missing, stale, unreadable: nothing is written)."""
    if a.project is not None or a.role is not None or a.project_key is not None or a.surface is not None:
        raise RegistryError("tag --auto takes no --project, --role, --surface or --project-key: the project record gives them")
    if len(a.args) > 1:
        raise RegistryError("tag --auto takes at most one session id or name")
    try:
        rec = load_record(a.record, a.record_max_age)
    except RecordUnavailable as e:
        print("sessions tag --auto: %s: nothing written" % e, file=sys.stderr)
        return 4
    if a.args:
        row = find_session(R, a.args[0])
        if row.get("state") != "live":
            raise RegistryError("session '%s' (%s) is retired: a retired row is not tagged" % (row.get("name"), row["id"]))
        if row.get("role"):
            ch = _auto_surface_of_roled_row(R, row, rec, a.dry_run)
            if ch is None:
                pass
            elif ch:
                print("sessions tag --auto: %s %s (%s): %s" % ("would tag" if a.dry_run else "tagged", row["name"], row["id"][:8], "; ".join(ch)))
            else:
                print("sessions tag --auto: %s (%s) already has role %s: nothing changed" % (row["name"], row["id"][:8], row["role"]))
            return 0
        rows = [row]
    else:
        rows = sorted((r for r in R.rows.values() if r.get("state") == "live" and not r.get("role")), key=lambda r: r.get("name") or "")
    done = left = refused = 0
    board = None   # the roster, read once and only for a row the record lists nowhere
    for row in rows:
        proj, role, why = derive_role(row, rec)
        if role is None and not row.get("side") and not rec.get(row.get("name")):   # the board's own front or back agent is on no project: its role alone, from the roster
            board = board or seats("tag")
            side = board.own_side(row.get("name"))[0]
            if side:
                changed = apply_tag(R, row, None, side, a.dry_run)
                if changed:
                    done += 1
                    print("sessions tag --auto: %s %s (%s): %s" % ("would tag" if a.dry_run else "tagged", row["name"], row["id"][:8], "; ".join(changed)))
                continue
        if role is None:
            left += 1
            print("sessions tag --auto: left %s (%s): %s" % (row["name"], row["id"][:8], why))
            continue
        sf, why = derive_surface(row, rec)
        if sf is None:   # the record places the row but its surface cannot be used: the whole row stays as it is (no project, no role), and the reason is said
            left += 1
            refused += 1
            print("sessions tag --auto: left %s (%s): %s" % (row["name"], row["id"][:8], why))
            continue
        ch = apply_tag(R, row, proj, role, a.dry_run, sf)
        done += 1
        print("sessions tag --auto: %s %s (%s): %s" % ("would tag" if a.dry_run else "tagged", row["name"], row["id"][:8], "; ".join(ch)))
    if a.args:
        return 0 if (done or refused) else 3   # a name the record places is no exit 3, even when its surface keeps the row as it is (spawn marks exit 3 a throwaway)
    for row in sorted((r for r in R.rows.values() if r.get("state") == "live" and r.get("role") and r.get("name")), key=lambda r: r["name"]):   # a row with a role: only its surface follows the record
        ch = _auto_surface_of_roled_row(R, row, rec, a.dry_run)
        if ch:
            print("sessions tag --auto: %s %s (%s): %s" % ("would tag" if a.dry_run else "tagged", row["name"], row["id"][:8], "; ".join(ch)))
    print("sessions tag --auto: %d live row(s) without a role: %d %s, %d left" % (len(rows), done, "would be tagged" if a.dry_run else "tagged", left))
    return 0


def cmd_record_surface(a):
    """Read-only: `record-surface NAME [--project P]`, the surface the project record gives the agent NAME, the same reading `tag --auto` uses
    (derive_surface): `slack` or `sala` on stdout. It reads the project record and nothing else (it takes no registry). Exit 3 the record does not place the name (on no map, not on P's map, or on several projects),
    4 the record cannot answer, 5 it places the name with a surface that cannot be used (the reason on stderr)."""
    if len(a.args) != 1:
        raise RegistryError("record-surface needs exactly one agent name")
    name = a.args[0]
    try:
        rec = load_record(a.record, a.record_max_age)
    except RecordUnavailable as e:
        print("sessions record-surface: %s" % e, file=sys.stderr)
        return 4
    hits = rec.get(name) or []
    if a.project:
        hits = [h for h in hits if h[0] == a.project]
    if len(hits) != 1:
        print("sessions record-surface: '%s' is %s" % (name, "on no project's agents map" if not hits else "on the agents maps of several projects"), file=sys.stderr)
        return 3
    sf, why = derive_surface({"name": name}, {name: hits})
    if sf is None:
        print("sessions record-surface: %s" % why, file=sys.stderr)
        return 5
    print(sf)
    return 0


def _role_names(R, a, want):
    """Read-only: the names of the live agents of one role, one per line: a live row that is no side session and whose role is `want`, the role
    of a row with none read from the project record (what `tag --auto` would write), so a row not yet tagged still counts; when the record
    places it nowhere, the roles file (load_roles: stackshot's roles.json, the Overview's Role column) gives a front or back role, unless the row's project
    differs from the entry's (roles_role). A stored role is never changed and the record comes first. A record or roles file that cannot answer leaves
    the rows with what the other gives, at worst their stored roles only. Nothing is written (`tag --auto` never reads the roles file)."""
    try:
        rec = load_record(a.record, a.record_max_age)
    except RecordUnavailable:
        rec = {}
    try:
        roles = load_roles(a.roles, a.roles_max_age)
    except RecordUnavailable:
        roles = {}
    for r in sorted(R.rows.values(), key=lambda r: r.get("name") or ""):
        if r.get("state") != "live" or r.get("side") or not r.get("name"):
            continue
        role = r.get("role") or derive_role(r, rec)[1] or roles_role(r, roles)
        if role == want:
            print(r["name"])
    return 0


def cmd_project_sessions(R, a):
    """Read-only: `<project key> TAB <name> TAB <front|back>` for every live agent that has a project and a role, sorted by project then name. The role is
    found as _role_names finds it; the project is the row's own, else the one the project record lists the name on (derive_role), else the roles file's.
    The key is the project page key without its `projects/` prefix (_project_id). A side session, a retired row and a row with no project or no role are left out."""
    try:
        rec = load_record(a.record, a.record_max_age)
    except RecordUnavailable:
        rec = {}
    try:
        roles = load_roles(a.roles, a.roles_max_age)
    except RecordUnavailable:
        roles = {}
    out = []
    for r in R.rows.values():
        if r.get("state") != "live" or r.get("side") or not r.get("name"):
            continue
        key, rrole, _why = derive_role(r, rec)
        ent = roles.get(r["name"])
        proj = r.get("project") if isinstance(r.get("project"), str) and r["project"].strip() else (key or (ent[1] if ent else None))
        role = r.get("role") or rrole or roles_role(r, roles)
        if proj and role in ("front", "back"):
            out.append((_project_id(proj), r["name"], role))
    for proj, name, role in sorted(out):
        print("%s\t%s\t%s" % (proj, name, role))
    return 0


def cmd_slack_names(R, a):
    """Read-only: the names of the live rows whose surface is slack, one per line (`spawn --list` marks them)."""
    for r in sorted(R.rows.values(), key=lambda r: r.get("name") or ""):
        if r.get("state") == "live" and r.get("name") and row_surface(r):
            print(r["name"])
    return 0


def cmd_back_names(R, a):
    """Read-only: the names of the live background agents, one per line (see _role_names)."""
    return _role_names(R, a, "back")


def cmd_front_names(R, a):
    """Read-only: the names of the live front agents, one per line (see _role_names): the front step of the back agents' lane rule reads it."""
    return _role_names(R, a, "front")


def cmd_back_agent(R, a):
    """Read-only: exit 0 when the one live row named <name> is a background agent by its own row (role back, of a project or of none, no side
    session), else 1. A relaunch asks it which folder to start in (lib/common.sh back_cwd_r), so nothing is read from the project record."""
    if len(a.args) != 1:
        raise RegistryError("back-agent needs exactly one session name")
    rows = [r for r in R.rows.values() if r.get("state") == "live" and r.get("name") == a.args[0]]
    if len(rows) != 1 or rows[0].get("side") or rows[0].get("role") != "back":
        return 1
    return 0


# -- phase 3: the published file and the resolver (both read-only) ------------------------------------------------------
EXPORT_KEYS = ("id", "name", "aliases", "project", "project_key", "role", "lane", "model", "effort", "pane", "cwd",
               "state", "created", "retired_at", "transcripts")


def export_doc(path, machine, written, sleeping_dir=""):
    """The document the heartbeat publishes as <fleet store>/<letter>/session-registry.json (docs/session-registry.md, phase 3).
    Reads `path` and raises RegistryError when it is missing or not a registry: the caller then keeps the last good file.
    project is the row's project value (the page key until stackshot has ids), project_key the same value. `sleeping_dir` is sala's markers' directory:
    a row whose session is asleep carries `sleeping` (the marker's time)."""
    if not os.path.exists(path):
        raise RegistryError("%s does not exist" % path)
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except Exception as e:
        raise RegistryError("%s is not readable JSON (%s)" % (path, e)) from e
    if not isinstance(d, dict) or not isinstance(d.get("sessions"), dict):
        raise RegistryError("%s has no \"sessions\" object" % path)
    rows = []
    for r in d["sessions"].values():
        if not isinstance(r, dict) or not r.get("id"):
            continue
        o = dict(r)
        o["lane"] = norm_lane(r.get("lane"))   # the published file carries the lane's current name, whatever the row still says
        o["project_key"] = r.get("project")
        o["aliases"] = list(r.get("aliases") or [])
        o["transcripts"] = [{"id": t.get("id"), "machine": t.get("machine"), "at": t.get("at"), "why": t.get("why")}
                            for t in (r.get("transcripts") or []) if isinstance(t, dict)]
        if o.get("surface") not in (None, "") + SURFACES:
            raise RegistryError("%s: the row of %s has surface '%s' (a surface is %s)" % (path, r.get("name") or r["id"], o["surface"], " or ".join(SURFACES)))
        pub = {k: o.get(k) for k in EXPORT_KEYS}
        if row_surface(o):   # additive: only a slack row carries the key, so every other row's published shape is as it was
            pub["surface"] = "slack"
        since = row_sleeping_since(o, sleeping_dir)
        if since is not None:   # additive too: only a sleeping session's row carries `sleeping` (its marker's ISO-Z time); `state` stays `live`
            pub["sleeping"] = since
        rows.append(pub)
    rows.sort(key=lambda r: (r.get("created") or "", r.get("name") or "", r["id"]))
    return {"schema": 1, "machine": machine, "written": written, "sessions": {r["id"]: r for r in rows}}


class Unresolved(RegistryError):
    """`kind` is "none" (nothing matches) or "ambiguous" (several rows match: `candidates` lists them; nothing is ever picked)."""
    def __init__(self, kind, msg, candidates=()):
        RegistryError.__init__(self, msg)
        self.kind, self.candidates = kind, list(candidates)


def _hex_prefix(ref):
    return len(ref) >= 8 and all(c in "0123456789abcdef-" for c in ref)


def resolve(rows, ref, live_only=False):
    """The one row `ref` names, or Unresolved. `rows`: the registry's id -> row dict. The kinds are tried in order, and the first that
    matches anything decides: an exact session id; a transcript id (any row listing it); a unique id prefix of 8+ characters; a name
    or an alias (together, so a retired row's old name that a live row now carries is two matches); `role:<project>/<role>` (live rows).
    More than one match is `ambiguous`, never a pick; `live_only` drops retired rows first, which is the only thing that narrows a
    name that a retired and a live row share. Read-only."""
    ref = (ref or "").strip()
    if not ref:
        raise Unresolved("none", "no reference given")
    pool = [r for r in rows.values() if not live_only or r.get("state") == "live"]

    def one(found, what):
        if len(found) == 1:
            return found[0]
        found = sorted(found, key=lambda r: (r.get("created") or "", r["id"]))
        raise Unresolved("ambiguous", "ambiguous: %s '%s' matches %d sessions (%s)%s" % (
            what, ref, len(found), ", ".join(r["id"] for r in found),
            "" if live_only else "; --live keeps only the live ones"), found)

    if ref.startswith("role:"):
        proj, sep, role = ref[5:].rpartition("/")
        if not sep or not proj or not role:
            raise Unresolved("none", "'%s' is not role:<project>/<role> (for example role:projects/salamander/back)" % ref)
        found = [r for r in rows.values() if r.get("state") == "live" and r.get("project") == proj and r.get("role") == role]
        if not found:
            raise Unresolved("none", "no live session fills %s as %s" % (proj, role))
        return one(found, "role")
    found = [r for r in pool if r.get("id") == ref]
    if found:
        return found[0]
    found = [r for r in pool if ref in [t.get("id") for t in (r.get("transcripts") or [])]]
    if found:
        return one(found, "transcript")
    if _hex_prefix(ref):
        found = [r for r in pool if (r.get("id") or "").startswith(ref)]
        if found:
            return one(found, "id prefix")
    found = [r for r in pool if r.get("name") == ref or ref in (r.get("aliases") or [])]
    if found:
        return one(found, "name")
    raise Unresolved("none", "no %ssession '%s' (not an id, a transcript id, a name, an alias or role:<project>/<role>)" % ("live " if live_only else "", ref))


def cmd_resolve(R, a):
    if len(a.args) != 1:
        raise RegistryError("resolve needs exactly one reference")
    try:
        row = resolve(R.rows, a.args[0], a.live)
    except Unresolved as u:
        if a.json:
            print(json.dumps({"error": u.kind, "ref": a.args[0], "candidates": [r["id"] for r in u.candidates]}, ensure_ascii=False))
        print("sessions resolve: %s" % u, file=sys.stderr)
        for r in u.candidates:
            print("  %s  %s  %s  %s  %s" % (r["id"], r.get("name") or "-", r.get("state") or "-", r.get("project") or "-", r.get("role") or "-"), file=sys.stderr)
        return 2 if u.kind == "ambiguous" else 1
    if a.json:
        print(json.dumps(clean_row(row), indent=2, ensure_ascii=False))
        return 0
    print("id:      %s" % row["id"])
    print("name:    %s" % (row.get("name") or "-"))
    print("state:   %s%s" % (row.get("state") or "-", " (retired %s)" % row["retired_at"] if row.get("state") == "retired" and row.get("retired_at") else ""))
    print("project: %s" % (row.get("project") or "-"))
    print("role:    %s%s" % (row.get("role") or "-", " [slack]" if row_surface(row) else ""))
    print("pane:    %s" % (row.get("pane") or "-"))
    return 0


def transcript_file(projects, tid):
    """The file of one claude session id under the CLI's projects directory (the newest when two projects hold it, as transcript_for_uuid
    does), or None: not on this box, or never written."""
    hits = sorted(glob.glob(os.path.join(projects, "*", tid + ".jsonl")), key=os.path.getmtime, reverse=True) if projects and tid else []
    return hits[0] if hits else None


def cmd_transcript(R, a):
    """`sessions transcript <ref> [--json]`, read-only like resolve: where the conversations of a session are on disk, the current one
    (the row's last) first, then the earlier ones, each with the file's path ("-" / null when the file is not on this box). A live row
    wins over a retired one of the same name; several live rows are ambiguous (exit 2), nothing none (exit 1)."""
    if len(a.args) != 1:
        raise RegistryError("transcript needs exactly one reference")
    ref = a.args[0]
    try:
        try:
            row = resolve(R.rows, ref, True)
        except Unresolved as u:
            if u.kind != "none":
                raise
            row = resolve(R.rows, ref)
    except Unresolved as u:
        if a.json:
            print(json.dumps({"error": u.kind, "ref": ref, "candidates": [r["id"] for r in u.candidates]}, ensure_ascii=False))
        print("sessions transcript: %s" % u, file=sys.stderr)
        for r in u.candidates:
            print("  %s  %s  %s" % (r["id"], r.get("name") or "-", r.get("state") or "-"), file=sys.stderr)
        return 2 if u.kind == "ambiguous" else 1
    ts = list(row.get("transcripts") or [])
    out = []
    for i, t in enumerate(reversed(ts)):
        out.append({"id": t.get("id"), "path": transcript_file(a.projects, t.get("id")), "current": i == 0,
                    "machine": t.get("machine"), "at": t.get("at"), "why": t.get("why")})
    if a.json:
        print(json.dumps({"id": row["id"], "name": row.get("name"), "state": row.get("state"), "transcripts": out}, indent=2, ensure_ascii=False))
        return 0
    print("%s (%s, %s): %d conversation%s" % (row.get("name") or "-", row["id"][:8], row.get("state") or "-", len(out), "" if len(out) == 1 else "s"))
    for t in out:
        print("%s  %s  %s  %s" % ("current" if t["current"] else "earlier", t["path"] or "(not on this box)", t["at"] or "-", t["why"] or "-"))
    return 0


def table(rows, cols):
    w = [max(len(str(c)), *(len(str(r[i])) for r in rows)) if rows else len(str(c)) for i, c in enumerate(cols)]
    out = ["  ".join(str(c).ljust(w[i]) for i, c in enumerate(cols)).rstrip()]
    for r in rows:
        out.append("  ".join(str(x).ljust(w[i]) for i, x in enumerate(r)).rstrip())
    return "\n".join(out)


def row_sleeping_since(r, sleeping_dir):
    """The time a live row's session went to sleep (the marker's first word, `<ISO-Z>`; the file's own time when the line has none), or None when it is not
    asleep: its current conversation (the last of its transcripts) has a marker file in the sleeping directory (sala's common.sh, THE SLEEPING SESSIONS)."""
    ts = r.get("transcripts") or []
    cur = ts[-1].get("id") if ts and isinstance(ts[-1], dict) else None
    if r.get("state") != "live" or not sleeping_dir or not isinstance(cur, str) or not cur or "/" in cur or cur.startswith("."):
        return None
    path = os.path.join(sleeping_dir, cur)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            words = f.readline().split()
        if words:
            return words[0]
        return datetime.datetime.fromtimestamp(os.stat(path).st_mtime, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except OSError:
        return ""


def row_state_shown(r, sleeping_dir):
    """The STATE column of the text listing: `sleeping` for a live row whose session is asleep (row_sleeping_since). The row and the registry file keep `live`;
    the JSON listing and the heartbeat's files say it in their own `sleeping` key."""
    return "sleeping" if row_sleeping_since(r, sleeping_dir) is not None else (r.get("state") or "-")


def _local_text(iso):
    """`Sat Nov 21st 15:10 KST` for an ISO-Z time, in SALA_TZ (this machine's own zone when unset), as sala's local_human writes it; the word itself when it is no time."""
    try:
        t = datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return iso or "an unknown time"
    z = os.environ.get("SALA_TZ")
    try:
        d = t.astimezone(ZoneInfo(z)) if z else t.astimezone()
    except Exception:
        d = t.astimezone()
    n = d.day
    suf = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return "%s %s %d%s %s %s" % (d.strftime("%a"), d.strftime("%b"), n, suf, d.strftime("%H:%M"), d.strftime("%Z"))


def is_plain_row(r, sleeping_dir):
    """A live row that has only its name: no lane, model, effort, project, role, side or slack mark, no alias, at most one conversation, not asleep.
    The text listing folds such rows into one line (--full keeps one line each)."""
    return (r.get("state") == "live" and row_sleeping_since(r, sleeping_dir) is None and not norm_lane(r.get("lane")) and not r.get("model") and not r.get("effort")
            and not r.get("project") and not r.get("role") and not r.get("side") and not row_surface(r) and not r.get("aliases") and len(r.get("transcripts") or []) <= 1)


def shown_project(r, keys, rec):
    """The PROJECT column of the text listing: the row's own project, unless the project record no longer has that key (a page moved, a project archived)
    and lists the session on exactly one live project: then that key. A row whose key is live, a session the record places nowhere or on several, and a
    listing with no record keep the row's value."""
    proj = r.get("project")
    if not isinstance(proj, str) or not proj.strip() or not keys or proj in keys:
        return proj
    hits = rec.get(r.get("name")) or []
    return hits[0][0] if len(hits) == 1 else proj


RUN_TAIL = 524288   # bytes read from the end of a transcript to find the newest assistant turn (a transcript can reach tens of MB)


def running_model(projects, row):
    """The model a live session answers on: `message.model` of the newest real assistant turn in the tail of its current conversation's transcript
    (the CLI writes it per turn; the registry row of a pid has no model field). None when it cannot be read (no projects folder, no transcript, no turn yet).
    A "<synthetic>" notice, an API error and a skill's own pinned turn are not the session's model."""
    ts = [t.get("id") for t in (row.get("transcripts") or []) if isinstance(t, dict) and t.get("id")]
    if not projects or not ts or "/" in ts[-1] or ts[-1].startswith("."):
        return None
    best = None
    for f in glob.glob(os.path.join(glob.escape(projects), "*", ts[-1] + ".jsonl")):
        try:
            if best is None or os.path.getmtime(f) > os.path.getmtime(best):
                best = f
        except OSError:
            pass
    if best is None:
        return None
    try:
        with open(best, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - RUN_TAIL))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    for line in reversed(tail.splitlines()):
        if '"assistant"' not in line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("type") != "assistant" or r.get("isApiErrorMessage") or r.get("attributionSkill"):
            continue
        m = (r.get("message") or {}).get("model")
        if isinstance(m, str) and m and m != "<synthetic>":
            return m
    return None


def same_model(recorded, running):
    """A recorded family word (opus) agrees with a running full id (claude-opus-…); a recorded full id must be the running one."""
    rec = (recorded or "").split("[")[0].strip()
    return rec == running or running.startswith("claude-%s-" % rec) or running.startswith(rec + "-")


def shown_model(r, projects):
    """The MODEL cell's model: what the session runs, read from its transcript, with the recorded one beside it when they differ
    (`model-a (recorded model-b)`); the recorded one marked `(recorded, running unknown)` when the running one cannot be read."""
    rec = r.get("model")
    run = running_model(projects, r) if r.get("state") == "live" else None
    if run is None:
        return "%s (recorded, running unknown)" % rec if rec else "-"
    if not rec or same_model(rec, run):
        return run
    return "%s (recorded %s)" % (run, rec)


def shared_machines(own):
    """(this machine's name, the other machines' lists) when one sala runs on several (SALA_SHARED_MACHINES), else ("", [])."""
    if not os.environ.get("SALA_SHARED_MACHINES", "").strip():
        return "", []
    import importlib.util
    sp = importlib.util.spec_from_file_location("sala_machines", os.path.join(os.path.dirname(os.path.abspath(__file__)), "machines.py"))
    mod = importlib.util.module_from_spec(sp); sys.dont_write_bytecode = True; sp.loader.exec_module(mod)
    others = mod.shared_lists(own)
    return (mod.label(own), others) if others else ("", [])


def cmd_list(R, a):
    rows = [r for r in R.rows.values() if a.all or r.get("state") == "live"]
    here, others = shared_machines(R.machine)
    there = [(m, r) for m in others for r in (m["rows"] or []) if a.all or r.get("state") == "live"]
    keys, rec = set(), {}
    if a.record and not a.json:
        try:
            rec = load_record(a.record, a.record_max_age, keys)
        except RecordUnavailable:
            keys, rec = set(), {}   # no record to ask (stale, missing): the column shows the registry's own value
    rows.sort(key=lambda r: (r.get("name") or "", r.get("created") or ""))
    if a.json:
        out = []
        for r in rows:
            o = clean_row(r)
            since = row_sleeping_since(r, a.sleeping)
            if since is not None:
                o["sleeping"] = since   # only a sleeper carries the key (its marker's time, ISO-Z); `state` stays `live`, so every other row's shape is as it was
            if others:
                o["machine"] = R.machine
            out.append(o)
        out += [r for _, r in there]
        own = {"machine": R.machine} if others else {}   # which rows are this box's, for a reader that may only act on those
        print(json.dumps({"schema": 1, **own, "sessions": out}, indent=2, ensure_ascii=False))   # `surface` only on a slack row
        return
    if not rows and not others:
        print("the session registry is empty (%s)" % R.path)
        return
    out = []; plain = []
    mc = (here,) if others else ()   # the MACHINE cell: only where one sala runs on several
    for r in rows:
        if not a.full and is_plain_row(r, a.sleeping):   # a live row with nothing recorded but its name: one line below, not a line of dashes
            plain.append(r.get("name") or "-"); continue
        me = "%s%s" % (shown_model(r, a.projects), "/" + r["effort"] if r.get("effort") else "")
        out.append((r["id"][:8], r.get("name") or "-", *mc, row_state_shown(r, a.sleeping), norm_lane(r.get("lane")) or "-", me, shown_project(r, keys, rec) or "-",
                    (r.get("role") or ("side" if r.get("side") else "-")) + (" [slack]" if row_surface(r) else ""),   # a side session (spawn --side) has no role: its column says so; a slack agent's mark follows it
                    len(r.get("transcripts") or []), ",".join(r.get("aliases") or []) or "-"))
    there_plain = {}
    for m, r in there:   # another machine's row: the recorded model only (its transcripts are not on this box)
        if not a.full and is_plain_row(r, "") and not r.get("sleeping"):
            there_plain.setdefault(m["name"], []).append(r["name"]); continue
        out.append((r["id"][:8], r["name"], m["name"], "sleeping" if r.get("sleeping") else (r.get("state") or "-"), norm_lane(r.get("lane")) or "-",
                    "%s%s" % (r.get("model") or "-", "/" + r["effort"] if r.get("effort") else ""), r.get("project") or "-",
                    (r.get("role") or "-") + (" [slack]" if row_surface(r) else ""), len(r.get("transcripts") or []), ",".join(r.get("aliases") or []) or "-"))
    if out or not (plain or there_plain):
        cols = ("ID", "NAME") + (("MACHINE",) if others else ()) + ("STATE", "LANE", "MODEL", "PROJECT", "ROLE", "TRANSCRIPTS", "ALIASES")
        print(table(out, cols))
    for where, names in ([(here, plain)] if plain else []) + list(there_plain.items()):
        print("plain%s (live, no lane, model, project, role or alias; --full lists every row with its id): %s" % (" on " + where if where else "", ", ".join(names)))
    for r in rows:   # a sleeper's STATE says `sleeping`; its time is one line each under the table
        since = row_sleeping_since(r, a.sleeping)
        if since is not None:
            print("sleeping: %s since %s (its claude ended on purpose, its pane stays; sala wake %s resumes it)" % (r.get("name") or "-", _local_text(since), r.get("name") or "-"))
    for m, r in there:
        if r.get("sleeping"):
            print("sleeping: %s on %s since %s (its claude ended on purpose, its pane stays)" % (r["name"], m["name"], _local_text(r["sleeping"])))
    n = sum(1 for r in R.rows.values() if r.get("state") == "live")
    print("%d live, %d retired (%s)" % (n, len(R.rows) - n, R.path))
    for m in others:
        if m["rows"] is None:
            print("%s: no session list here (%s): its sessions are not shown" % (m["name"], m["path"]))
        else:
            print("%s: %d live, list written %s" % (m["name"], sum(1 for r in m["rows"] if r.get("state") == "live"), _local_text(m["written"])))


def read_map(path):  # the pane map: tmux_session \t uuid \t name \t cwd
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if p and p[0]:
                    rows.append((p + ["", "", "", ""])[:4])
    except OSError:
        pass
    return rows


def read_tsv(path):
    d = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if len(p) >= 2 and p[0]:
                    d[p[0]] = p[1:]
    except OSError:
        pass
    return d


def renames_aliases(path, name, uuid_):  # every earlier name of a conversation, from salamander-renames.jsonl ({uuid, from, to})
    recs = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    if isinstance(r, dict) and r.get("from") and r.get("to"):
                        recs.append(r)
                except ValueError:
                    pass
    except OSError:
        return []
    names, out = {name}, []
    changed = True
    while changed:
        changed = False
        for r in recs:
            if (r["to"] in names or (uuid_ and r.get("uuid") == uuid_)) and r["from"] not in names:
                names.add(r["from"])
                out.append(r["from"])
                changed = True
    return out


def table_fields(lanes, models, name):
    lane = norm_lane(nz((lanes.get(name) or [""])[0]))
    m = models.get(name) or ["", ""]
    return {"lane": lane, "model": nz(m[0]), "effort": nz(m[1] if len(m) > 1 else "")}


def cmd_migrate(R, a):
    lanes, models = read_tsv(a.lanes), read_tsv(a.models)
    n = made = have = 0
    for sess, uuid_, name, cwd in read_map(a.map):
        n += 1
        name = name or sess
        if R.live(name, sess):
            have += 1
            continue
        f = table_fields(lanes, models, name)
        al = renames_aliases(a.renames, name, uuid_) if a.renames else []
        al = [x for x in al if x not in (R.data.get("dropped_aliases") or {})]   # an alias `sessions aliases --apply` dropped stays dropped
        if a.dry_run:
            print("would mint\t%s\tpane=%s\tuuid=%s\tcwd=%s\tlane=%s\tmodel=%s\teffort=%s\taliases=%s" % (
                name, sess, uuid_, cwd or "-", f["lane"] or "-", f["model"] or "-", f["effort"] or "-", ",".join(al) or "-"))
        else:
            row = R.mint(name, sess, uuid_, cwd, "import", **f)
            row["aliases"] = [x for x in al if x != name]
            R.note("migrate", sess, row["id"], "imported %s (%s)" % (name, uuid_))
        made += 1
    print("sessions migrate%s: %d pane-map rows, %d %s, %d already have a live registry row" % (
        " --dry-run" if a.dry_run else "", n, made, "to mint" if a.dry_run else "minted", have))


AGE_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_age(text):
    m = re.fullmatch(r"(\d+)([smhdw])", text or "")
    if not m:
        raise RegistryError("--older-than takes a number and one of s, m, h, d, w (3d, 12h), not '%s'" % text)
    return int(m.group(1)) * AGE_UNITS[m.group(2)]


def read_renames(path):  # [(from, to, uuid, ISO-Z time or None)] from salamander-renames.jsonl; a missing file or a bad line is skipped
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("from") and r.get("to"):
                    out.append((r["from"], r["to"], r.get("uuid"), r.get("at")))
    except OSError:
        pass
    return out


def iso_secs(iso):
    try:
        return datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp()
    except (ValueError, TypeError):
        return None


def alias_rename_at(row, alias, recs):  # the time of the (latest) rename of this row away from `alias`, else None
    ids = {t.get("id") for t in row.get("transcripts") or []}
    names = {row.get("name")} | set(row.get("aliases") or [])
    best = None
    for frm, to, uuid_, at in recs:
        if frm == alias and (uuid_ in ids or to in names) and iso_secs(at) is not None and (best is None or iso_secs(at) > iso_secs(best)):
            best = at
    return best


def cmd_aliases(R, a):
    """Which aliases are old enough to go. Read-only unless --apply (then: backup copy, atomic write, read back)."""
    age = parse_age(a.older_than)
    keep = set(a.keep_alias or [])
    recs = read_renames(a.renames) if a.renames else []
    t_now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    drops, kept, young = [], 0, 0
    for r in sorted(R.rows.values(), key=lambda r: (r.get("name") or "", r.get("id") or "")):
        for al in r.get("aliases") or []:
            at = alias_rename_at(r, al, recs)
            secs = iso_secs(at) if at else None
            if al in keep:
                kept += 1
            elif secs is not None and t_now - secs < age:
                young += 1
            else:
                drops.append((r, al, at))
    for r, al, at in drops:
        print("%s\t%s\t%s\t%s" % ("dropped" if a.apply else "would drop", r.get("name") or "-", al, _local_text(at) if at else "no rename time"))
    summary = "%d to drop, %d kept by --keep, %d younger than %s" % (len(drops), kept, young, a.older_than)
    if not a.apply:
        print("sessions aliases: %s (a dry run: nothing changed; --apply writes)" % summary)
        return 0
    if not drops:
        print("sessions aliases: nothing to drop (%s)" % summary)
        return 0
    stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
    bdir = R.history or os.path.dirname(R.path) or "."
    os.makedirs(bdir, exist_ok=True)
    backup = os.path.join(bdir, "sessions.%s.%d.aliases.json" % (stamp, os.getpid()))
    shutil.copy2(R.path, backup)   # a copy that cannot be made stops the run before anything is written
    dropped = R.data.setdefault("dropped_aliases", {})
    for r, al, _ in drops:
        r["aliases"].remove(al)
        dropped[al] = now()
        R.note("aliases", r.get("name"), r.get("id"), "dropped alias %s" % al)
    R.dirty = True
    R.save()
    back = Registry(a).load()   # read back what is on disk
    left = {(r["id"], al) for r in back.rows.values() for al in r.get("aliases") or []}
    if any((r["id"], al) in left for r, al, _ in drops):
        raise RegistryError("read-back: a dropped alias is still in %s (backup: %s)" % (R.path, backup))
    R.flush_log()
    print("sessions aliases: dropped %d (%s); read back ok; backup %s" % (len(drops), summary, backup))
    return 0


def cmd_check(R, a):
    """Drift between the registry and the pane map, the kind a kill between ledger_write's two writes leaves.
    Repairs only the registry (the pane map is the authority until phase 4); a transcript the map has that the row lacks
    is only reported (phase 2: an explicit signal, `record`, appends one; check never guesses)."""
    lanes, models = read_tsv(a.lanes), read_tsv(a.models)
    mp = read_map(a.map)
    by_name = {}
    for sess, uuid_, name, cwd in mp:
        by_name[name or sess] = (sess, uuid_, cwd)
    problems, fixed = [], []

    def act(msg, fn):
        if a.dry_run:
            problems.append(msg)
            return
        fn()
        fixed.append(msg)

    lives = [r for r in R.rows.values() if r.get("state") == "live"]
    seen = {}
    for r in lives:  # two live rows for one name: report, never guess which one
        seen.setdefault(r["name"], []).append(r)
    for name, rs in seen.items():
        if len(rs) > 1:
            problems.append("%s has %d live rows (%s): left for a person" % (name, len(rs), ", ".join(x["id"][:8] for x in rs)))
    orphans = [r for r in lives if r["name"] not in by_name and len(seen[r["name"]]) == 1]
    unmatched = {n for n in by_name if not R.live(n, by_name[n][0])}
    for r in list(orphans):  # a row whose conversation sits in a map row of an unregistered name: a rename the registry missed
        ids = {t["id"] for t in r.get("transcripts", [])}
        for n in sorted(unmatched):
            sess, uuid_, cwd = by_name[n]
            if uuid_ and uuid_ in ids:
                def f(r=r, n=n, sess=sess, cwd=cwd):
                    was = r["name"]
                    R.renamed(r, n)
                    r["pane"] = sess
                    if cwd:
                        r["cwd"] = cwd
                    R.dirty = True
                    R.note("check", n, r["id"], "repaired: renamed from %s" % was)
                act("%s: the registry row %s still has the name before the rename (now %s)" % (n, r["id"][:8], n), f)
                unmatched.discard(n)
                orphans.remove(r)
                break
    for r in orphans:  # a retire the registry missed
        act("%s: live in the registry, no pane-map row (retire not recorded)" % r["name"], lambda r=r: R.retire_row(r, "repaired: no pane-map row"))
    for n in sorted(unmatched):  # an add the registry missed
        sess, uuid_, cwd = by_name[n]
        def f(n=n, sess=sess, uuid_=uuid_, cwd=cwd):
            row = R.mint(n, sess, uuid_, cwd, "import", **table_fields(lanes, models, n))
            R.note("check", n, row["id"], "repaired: minted from the pane-map row")
        act("%s: in the pane map, no live registry row" % n, f)
    for r in [x for x in R.rows.values() if x.get("state") == "live"]:  # the tables' fields against the row's
        if r["name"] not in by_name:
            continue
        want = table_fields(lanes, models, r["name"])
        diff = {k: v for k, v in want.items() if r.get(k) != v}
        if diff:
            def f(r=r, diff=diff):
                r.update(diff)
                R.dirty = True
                R.note("check", r["name"], r["id"], "repaired: " + ", ".join("%s=%s" % kv for kv in diff.items()))
            act("%s: %s differ from lanes.tsv/models.tsv" % (r["name"], ", ".join(sorted(diff))), f)
        sess, uuid_, cwd = by_name[r["name"]]
        if uuid_ and uuid_ not in [t["id"] for t in r["transcripts"]]:
            print("note: %s: the pane map's conversation %s is not in the row's transcripts (only reported)" % (r["name"], uuid_))
    for m in fixed:
        print("repaired: " + m)
    for m in problems:
        print(("would repair: " if a.dry_run else "UNRESOLVED: ") + m)
    live_n = sum(1 for r in R.rows.values() if r.get("state") == "live")
    if not fixed and not problems:
        print("sessions --check: consistent (%d pane-map rows, %d live registry rows)" % (len(mp), live_n))
        return 0
    print("sessions --check: %s" % ("%d repaired" % len(fixed) if fixed and not problems else "%d to repair" % len(problems) if a.dry_run else "%d repaired, %d left" % (len(fixed), len(problems))))
    return 1 if problems else 0


def convs(row):  # the conversations a row lists
    return {t.get("id") for t in (row or {}).get("transcripts") or []}


def cmd_import(R, a):
    """`import FILE NAME UUID CWD [--left A,B]`: the row a move carried (lib/move.sh), under its own id, in place of the row the pane map's add just made for NAME.
    The machine that sent it chose every value, so the row is built again from the fields a row has, and it takes nothing from another row here: not its id (a row
    of that id must be this session's own: it left by a move, or this import wrote it), not a name, not a conversation."""
    path, name, uuid_, cwd = a.args[:4]
    with open(path, encoding="utf-8") as f:
        row = json.load(f)
    rid = row.get("id") if isinstance(row, dict) else None
    if not isinstance(rid, str) or not MOVED_ID.fullmatch(rid) or row.get("name") != name:
        raise RegistryError("%s is not the row of %s" % (path, name))
    mine, was = {name} | set((a.left or "").split(",")), R.rows.get(rid)
    if was is not None and not (was.get("name") in mine and (was.get("state") == "live" or was.get("left"))):
        raise RegistryError("%s is the id of another session here (%s)" % (rid, was.get("name")))
    for i, r in list(R.rows.items()):
        if i != rid and r.get("state") == "live" and r.get("name") == name:
            if convs(r) - {uuid_}:
                raise RegistryError("another session here is named %s (%s)" % (name, i))
            del R.rows[i]
    others = [r for i, r in R.rows.items() if i != rid]
    taken = {name} | {x for r in others for x in [r["id"], r.get("name")] + list(r.get("aliases") or [])}
    theirs = {i for r in others for i in convs(r)} - convs(was) - {uuid_}

    def word(v):
        return v if isinstance(v, str) and 0 < len(v) <= 500 and v.isprintable() else None

    new = R.mint(name, name, "", cwd, "import", **{k: word(row.get(k)) for k in FIELDS})
    del R.rows[new["id"]]
    new.update(id=rid, created=word(row.get("created")) or new["created"])
    if row.get("surface") == "slack" and new["role"] != "back":
        new["surface"] = "slack"
    for x in row.get("aliases") if isinstance(row.get("aliases"), list) else []:
        if word(x) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", x) and x not in taken and x not in new["aliases"]:
            new["aliases"].append(x)
    for t in row.get("transcripts") if isinstance(row.get("transcripts"), list) else []:
        t = {k: word(t.get(k)) for k in ("id", "machine", "at", "why")} if isinstance(t, dict) else {}
        if t.get("id") and MOVED_ID.fullmatch(t["id"]) and t["id"] not in theirs:
            new["transcripts"].append(t)
    if uuid_ not in convs(new):
        new["transcripts"].append({"id": uuid_, "machine": R.machine, "at": now(), "why": "import"})
    R.rows[rid] = new
    R.dirty = True
    R.note("import", name, rid, "carried from another machine")


def cmd_left(R, a):
    """`left NAME UUID TRANSFER`: a move took the session to another machine. The mark is what lets it come back under its own id (cmd_import): a row without one is
    another session's to whatever arrives."""
    name, uuid_, xfer = a.args[:3]
    for r in R.rows.values():
        if r.get("name") == name and uuid_ in convs(r) and r.get("left") != xfer:
            r["left"] = xfer
            R.dirty = True
            R.note("left", name, r["id"], "moved to another machine (%s)" % xfer)


def main():
    p = argparse.ArgumentParser(prog="sessions.py")
    p.add_argument("--file", required=True)
    p.add_argument("--log", default="")
    p.add_argument("--history", default="")
    p.add_argument("--keep", type=int, default=30)
    p.add_argument("--caller", default="")
    p.add_argument("--machine", default="")
    p.add_argument("cmd", choices=["import", "left", "dual", "set", "prepare", "abandon", "record", "tag", "list", "resolve", "setting", "live-id", "pane-id", "transcript", "back-names", "front-names", "back-agent", "project-sessions", "slack-names", "record-surface", "migrate", "check", "relane", "aliases"])
    p.add_argument("args", nargs="*")
    p.add_argument("--lane"); p.add_argument("--model"); p.add_argument("--effort")
    p.add_argument("--transcript"); p.add_argument("--why"); p.add_argument("--tmachine", default="")
    p.add_argument("--mint"); p.add_argument("--all", action="store_true"); p.add_argument("--json", action="store_true"); p.add_argument("--full", action="store_true")
    p.add_argument("--live", action="store_true"); p.add_argument("--projects", default=""); p.add_argument("--sleeping", default="")
    p.add_argument("--project"); p.add_argument("--role"); p.add_argument("--surface"); p.add_argument("--project-key", dest="project_key")
    p.add_argument("--dry-run", action="store_true", dest="dry_run")
    p.add_argument("--auto", action="store_true"); p.add_argument("--record", default=""); p.add_argument("--record-max-age", type=int, default=RECORD_MAX_AGE, dest="record_max_age")
    p.add_argument("--roles", default=""); p.add_argument("--roles-max-age", type=int, default=ROLES_MAX_AGE, dest="roles_max_age")
    p.add_argument("--older-than", default="3d", dest="older_than"); p.add_argument("--keep-alias", action="append", dest="keep_alias"); p.add_argument("--apply", action="store_true")
    p.add_argument("--left", default="")
    p.add_argument("--map"); p.add_argument("--lanes", default=""); p.add_argument("--models", default=""); p.add_argument("--renames", default="")
    a = p.parse_args()
    R = Registry(a)
    rc = 0
    if a.cmd == "aliases":   # a dry run is read-only to the letter (no error line in sessions.log); --apply writes under the shell's lock
        try:
            return cmd_aliases(R.load(), a)
        except Exception as e:
            print("sessions aliases: %s" % e, file=sys.stderr)
            return 1
    if a.cmd in ("resolve", "setting", "live-id", "pane-id", "transcript", "back-names", "front-names", "back-agent", "project-sessions", "slack-names", "record-surface"):  # read-only to the letter: not even an error line in sessions.log
        try:
            if a.cmd == "record-surface":   # answers from the project record alone: the registry is never opened, so one that is missing, corrupt or unreadable cannot change the answer (spawn's start directory follows it)
                return cmd_record_surface(a)
            return {"resolve": cmd_resolve, "setting": cmd_setting, "live-id": cmd_live_id, "pane-id": cmd_pane_id, "transcript": cmd_transcript, "back-names": cmd_back_names, "front-names": cmd_front_names, "back-agent": cmd_back_agent, "project-sessions": cmd_project_sessions, "slack-names": cmd_slack_names}[a.cmd](R.load(), a)
        except Exception as e:
            print("sessions %s: %s" % (a.cmd, e), file=sys.stderr)
            return 1
    try:
        R.load()
        if a.cmd == "import":
            cmd_import(R, a)
        elif a.cmd == "left":
            cmd_left(R, a)
        elif a.cmd == "dual":
            cmd_dual(R, a)
        elif a.cmd == "set":
            cmd_set(R, a)
        elif a.cmd == "prepare":
            cmd_prepare(R, a)
        elif a.cmd == "abandon":
            cmd_abandon(R, a)
        elif a.cmd == "record":
            cmd_record(R, a)
        elif a.cmd == "tag":
            if a.auto:
                rc = cmd_tag_auto(R, a)
            else:
                cmd_tag(R, a)
        elif a.cmd == "list":
            cmd_list(R, a)
        elif a.cmd == "migrate":
            cmd_migrate(R, a)
        elif a.cmd == "relane":
            cmd_relane(R, a)
        elif a.cmd == "check":
            rc = cmd_check(R, a)
        if a.cmd in ("import", "left", "dual", "set", "prepare", "abandon", "record", "tag", "migrate", "check", "relane") and not getattr(a, "dry_run", False):
            R.save()
            R.flush_log()
    except Exception as e:
        R.lines = []
        R.note("error", a.args[1] if a.cmd == "dual" and len(a.args) > 1 else (a.args[0] if a.args else "-"), None, "%s %s failed: %s" % (a.cmd, " ".join(a.args[:2]), e))
        R.flush_log()
        print("sessions registry: %s" % e, file=sys.stderr)
        return 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
