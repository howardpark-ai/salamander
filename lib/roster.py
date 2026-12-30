#!/usr/bin/env python3
"""lib/roster.py - who is a project's front, lead and contact (docs/stackshot-contracts.md, interface 20).

stackshot publishes one roster per board (`client.py get roster [--board B]`: {schema, generated, board, agents: {name: {board, kind, front,
projects: [{project, id, front, roles}]}}, projects: {page key: {board, id}}}). Every sala lookup of a front, a lead or a contact asks it
here, and follows stackshot's own rules, so the two never name different agents:

    front        the agents the roster lists as front members of the project, a Slack ("surface") agent never; a name ending -main first
    board front  the front agent of the project's OWN board (the board the roster places it on, whose roster is then the one asked); where the board
                 lists several, the one SALA_CHAT_SESSION names, else none
    lead         the project's keeper, else its stored lead, else its stored builder; one that is front anywhere, a Slack agent or retired is passed over
    contact      front, else board front, else lead
    namer        the agent whose name names the project (prefixes, role words): its -main front, else its lead; never the board front, who is not the project's
    stem         the name the project's agents start with: the record's own `agent_prefix` when it has one, so a rename of an agent changes nothing; else the
                 namer's name without its -main or -engineer ending (stem_of), as before

The project record is the fallback, and every use of its agents is a line `roster fallback: <reader> <project key>[: why]` in
$SALA_LOG_DIR/salamander-record.log (at most one an hour for each such line):
    the roster cannot be read, is stale or is not understood   the record alone answers, with no board front
    hub                                                       a sub-page or a `hub:` page keeps the record's front and lead (the roster records a page's own members only)
    front, lead                                               the roster names none and the record does
    no-board-front                                            asked who may be front, and the board's roster names nobody
A roster that cannot be read therefore never refuses what the record allows. The one name it can stop is one the last roster kept on this machine
gives as the board's own front or back agent (own_side): such a name is on no project, and is not listed on one while the roster cannot confirm it.

Command line: `python3 -I roster.py board-front [PAGE KEY]` prints the board front's name, or nothing; `board-of SESSION` prints the board that
session is on when it is not the default one, or nothing. Standard library only."""
import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stackshot_record as SR  # noqa: E402

LOG_GAP = 3600
BOARD_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
ENDINGS = ("-main", "-engineer")


def stem_of(name):
    """The project's name inside an agent's name: the name without its -main or -engineer ending, "" for any other name."""
    return next((name[:-len(s)] for s in ENDINGS if name.endswith(s)), "")


def prefix_of(p):
    """The name the project's agents start with, as the project record says it (`agent_prefix`); "" when it has none or holds something that is no name."""
    got = p.get("agent_prefix") if isinstance(p, dict) else None
    return got if isinstance(got, str) and got and got == got.strip() and not any(c.isspace() for c in got) else ""


def _agents(p):
    got = p.get("agents") if isinstance(p, dict) else None
    return {n: a for n, a in got.items() if isinstance(a, dict)} if isinstance(got, dict) else {}


def _record_lead(p):
    """The record's own lead: the one entry of the agents map that is not marked front, when it says so (front false)."""
    all_ = p.get("agents") if isinstance(p, dict) and isinstance(p.get("agents"), dict) else {}
    rest = [n for n, a in all_.items() if isinstance(a, dict) and a.get("front") is not True]
    return rest[0] if len(rest) == 1 and all_[rest[0]].get("front") is False else ""


def _ordered(names):
    return sorted(set(names), key=lambda n: (not n.endswith("-main"), n))


class Seat:
    """One project's answer. `mains`: its fronts whose name ends in -main. `prefix`: the record's `agent_prefix`, "" when it has none."""

    def __init__(self, front="", mains=(), board_front="", lead="", prefix=""):
        self.front, self.mains, self.board_front, self.lead, self.prefix = front, list(mains), board_front, lead, prefix

    def contact(self):
        """-> (the contact, "front" | "board" | "lead"), ("", "") when there is none."""
        for name, kind in ((self.front, "front"), (self.board_front, "board"), (self.lead, "lead")):
            if name:
                return name, kind
        return "", ""

    def namer(self):
        return self.mains[0] if self.mains else self.lead

    def stems(self):
        """The names the project goes by: the record's `agent_prefix` alone when it has one, else its -main fronts' stems, else its lead's."""
        if self.prefix:
            return [self.prefix]
        return [s for s in (stem_of(n) for n in (self.mains or [self.lead])) if s]

    def stem(self):
        """The one name the project's agents start with, "" for none: the record's `agent_prefix`, else the namer's name without its ending."""
        return self.prefix or stem_of(self.namer())


class Seats:
    """The lookups of one command: each board's roster is read once. READER names the caller in the fallback's log line."""

    def __init__(self, reader, chat=None):
        self.reader = reader
        self.chat = os.environ.get("SALA_CHAT_SESSION", "") if chat is None else chat
        self._boards = {}
        self._roles = None

    # ---- reading ----
    def _read(self, board):
        """-> (the roster, "") or (None, why). BOARD "" is the board stackshot's client serves by default."""
        if board not in self._boards:
            try:
                r = SR.resolve("roster", board=board)
                with open(r["path"], encoding="utf-8") as f:
                    d = json.load(f)
                age = datetime.now().timestamp() - datetime.fromisoformat(str(d["generated"]).replace("Z", "+00:00")).timestamp()
                if d.get("schema") != 1 or not isinstance(d.get("agents"), dict) or not isinstance(d.get("projects"), dict) or not d.get("board"):
                    got = (None, "unreadable")
                elif age > SR._num("SALA_ROSTER_MAX_AGE", SR.KINDS["roster"]["age"]) or age < -60:
                    got = (None, "stale")
                elif board and d["board"] != board:
                    got = (None, "other-board")
                else:
                    got = (d, "")
            except Exception as e:  # noqa: BLE001 - any fault of the roster means it did not answer
                got = (None, "unreadable" if isinstance(e, (OSError, ValueError)) else type(e).__name__)
            self._boards[board] = got
        return self._boards[board]

    def _roster_for(self, key):
        """The roster of KEY's own board."""
        d, why = self._read("")
        if d is None:
            return d, why
        own = (d["projects"].get(key) or {}).get("board")
        return self._read(own) if own and own != d["board"] else (d, why)

    def _session(self, name):
        """The roles list's entry for NAME ({} when the list cannot say): it is where a retired session is marked."""
        if self._roles is None:
            try:
                with open(SR.resolve("roles")["path"], encoding="utf-8") as f:
                    self._roles = dict(json.load(f)["sessions"])
            except Exception:  # noqa: BLE001
                self._roles = {}
        got = self._roles.get(name)
        return got if isinstance(got, dict) else {}

    def fell_back(self, key, why):
        SR.log_line("roster fallback: %s %s%s" % (self.reader, key or "-", ": " + why if why else ""), LOG_GAP)

    # ---- the answers ----
    def board_of(self, name):
        """The board session NAME is on when that is not the default board, else "" (also when the roster cannot be read or does not list it)."""
        d, why = self._read("")
        if d is None:
            self.fell_back(name, why)
            return ""
        board = (d["agents"].get(name) or {}).get("board")
        ok = isinstance(board, str) and BOARD_NAME.fullmatch(board) and board != d["board"]
        return board if ok else ""

    def loose(self, name):
        """NAME's entry when its board's roster lists it as an agent on no project, else None. The default board's roster answers first,
        then each other board's of boards.toml; a roster that cannot be read lists nobody."""
        import stackshot_key
        for board in [""] + [b.name for b in stackshot_key.other_boards()]:
            d, _why = self._read(board)
            e = d["agents"].get(name) if d is not None else None
            if isinstance(e, dict):
                return None if e.get("projects") else e
        return None

    def _board_fronts(self, d):
        return _ordered(n for n, e in d["agents"].items()
                        if e.get("board") == d["board"] and e.get("front") and e.get("kind") != "surface" and not self._session(n).get("retired"))

    def _board_front(self, d):
        """The board's one front agent. A board listing several is answered by the one SALA_CHAT_SESSION names, else by none: picking one by its name would file items under an agent nobody chose."""
        names = self._board_fronts(d)
        if self.chat in names:
            return self.chat
        return names[0] if len(names) == 1 else ""

    def board_front(self, key=""):
        """The front agent of KEY's board (no key: of the default board), "" when its roster names none, names several and none is chosen, or cannot be read."""
        try:
            d, why = self._roster_for(key)
            got = self._board_front(d) if d is not None else ""
        except Exception as e:  # noqa: BLE001
            got, why = "", type(e).__name__
        if not got:
            self.fell_back(key, why or "no-board-front")
        return got

    def stand_in(self, name):
        """The back session that stands in for NAME (`fields.back` of its board's roster) when NAME is that board's
        front agent (`fields.front`, else its board front), else ""."""
        try:
            d, _why = self._read("")
            own = d["agents"].get(name, {}).get("board") if d is not None else None
            if own and own != d["board"]:
                d, _why = self._read(own)
            fields = d.get("fields") if d is not None else None
            back = fields.get("back") if isinstance(fields, dict) else None
            if not isinstance(back, str) or not back or back == name or self._session(back).get("retired"):
                return ""
            return back if (fields.get("front") or self._board_front(d)) == name else ""
        except Exception:  # noqa: BLE001 - a roster that cannot say names nobody
            return ""

    def agent_board(self, name):
        """The board the roster places agent NAME on -> (board, "") or ("", why): the default board's roster lists every agent with its board."""
        try:
            d, why = self._read("")
            if d is None:
                return "", why
            b = (d["agents"].get(name) or {}).get("board")
            return (b, "") if isinstance(b, str) and b else ("", "not-in-roster")
        except Exception as e:  # noqa: BLE001
            return "", type(e).__name__

    def board_side(self, name):
        """-> ("front" | "back", "") when the default board's record names NAME as its own front or back agent, ("", "") when it does not, ("", why) when the roster cannot be read."""
        d, why = self._read("")
        if d is None:
            return "", why
        fields = d.get("fields")
        return next((side for side in ("front", "back") if isinstance(fields, dict) and fields.get(side) == name), ""), ""

    def kept_side(self, name):
        """The side the last roster kept on this machine gives NAME, whatever its age: stackshot's last live answer or the file copy, the newer one. "" when it names others, or none is kept."""
        paths = [p for p in (os.path.join(SR.default_state_dir(), "record-live", "roster.json"), SR.default_fallback("roster")) if os.access(p, os.R_OK)]
        for path in sorted(paths, key=lambda p: SR.file_age(p) or 0):
            try:
                with open(path, encoding="utf-8") as f:
                    fields = json.load(f)["fields"]
                return next((side for side in ("front", "back") if fields.get(side) == name), "")
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
        return ""

    def own_side(self, name):
        """board_side, for the board's own agent only while it is on no project: its entry on the default board's roster lists none. An agent on a project is answered by the project record.
        A roster that cannot be read is a WHY only for a name the last kept one gives (kept_side): any other name is not one of the two as far as this machine can tell."""
        side, why = self.board_side(name)
        if why and not self.kept_side(name):
            return "", ""
        if side:
            e = self._read("")[0]["agents"].get(name)
            if not isinstance(e, dict) or e.get("projects"):
                return "", ""
        return side, why

    def of(self, key, p):
        """The Seat of the project with page key KEY; P is its entry in the project record, the fallback."""
        # the record's own reading: a -main agent (SALA_CHAT_SESSION set: any but that front session; unset: one listed front), and its one background agent
        mains = sorted(n for n, a in _agents(p).items() if n.endswith("-main") and (n != self.chat if self.chat else a.get("front") is True))
        record = Seat(mains[0] if mains else "", mains, "", _record_lead(p), prefix_of(p))
        try:
            d, why = self._roster_for(key)
            if d is not None:
                return self._from_roster(d, key, p, record)
        except Exception as e:  # noqa: BLE001
            why = type(e).__name__
        self._record_used(key, p, why)
        return record

    def _record_used(self, key, p, why):
        """Log that the record's agents answered. A page the record lists nobody on (most pages are such) gives no answer to log."""
        if _agents(p):
            self.fell_back(key, why)

    def _from_roster(self, d, key, p, record):
        board_front = self._board_front(d)
        if p.get("hub") or p.get("sub_page"):
            self._record_used(key, p, "hub")
            return Seat(record.front, record.mains, board_front, record.lead, record.prefix)
        pid = (d["projects"].get(key) or {}).get("id")
        members = [(n, e, m) for n, e in d["agents"].items() if e.get("board") == d["board"]
                   for m in e.get("projects") or [] if m.get("project") == key or (pid and m.get("id") == pid)]
        retired = lambda n: bool(self._session(n).get("retired"))

        fronts = _ordered(n for n, e, m in members if m.get("front") and e.get("kind") != "surface" and not retired(n))
        if not fronts:
            fronts = _ordered(n for n, a in _agents(p).items() if a.get("front") is True and not a.get("surface") and not retired(n))
            if fronts:
                self.fell_back(key, "front")

        def usable(n):
            e = d["agents"].get(n) or {}
            return e.get("kind") != "surface" and not e.get("front") and self._session(n).get("role") != "front" and not retired(n)
        lead = next((n for role in ("keeper", "lead", "builder")
                     for n in sorted(n for n, _e, m in members if role in (m.get("roles") or [])) if usable(n)), "")
        if not lead and record.lead and usable(record.lead):
            lead = record.lead
            self.fell_back(key, "lead")
        return Seat(fronts[0] if fronts else "", [n for n in fronts if n.endswith("-main")], board_front, lead, record.prefix)


def _main(argv):
    if len(argv) == 2 and argv[0] == "board-of":
        print(Seats("board_of").board_of(argv[1]))
        return 0
    if len(argv) == 2 and argv[0] in ("board-side", "board-own"):   # 0 the side on stdout, 3 not named, 1 cannot answer (why)
        seats = Seats("board_side")
        side, why = (seats.own_side if argv[0] == "board-own" else seats.board_side)(argv[1])
        print(side or why)
        return 0 if side else 1 if why else 3
    if not argv or argv[0] != "board-front" or len(argv) > 2:
        print("usage: roster.py board-front [PAGE KEY] | board-of SESSION | board-side SESSION | board-own SESSION", file=sys.stderr)
        return 2
    print(Seats("one_front").board_front(argv[1] if len(argv) > 1 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
