#!/usr/bin/env python3
"""promise_lead.py <session> — who hears that a session's promised answer never showed (lib/promise-alert.sh), one name a line, in the order to try: its
project's lead (the background agent, lib/roster.py), its project's front or board front, the session that spawned it.
For a board's front agent the board's back session stands in (roster `fields.back`): it takes the front's place in that
list, and comes first when the late session is the front itself. The session's registry row is read from stdin
(`sessions resolve NAME --json`).
Never the session itself; no name is no line."""

from __future__ import annotations

import json
import sys

import jobalert
import roster


def page_of(key: str, session: str, record) -> tuple[str, dict]:
    """(page key, its entry in the project record): the session row's page, else the first page that lists the session as an agent (a row can name a page that has
    since moved); ("", {}) when neither does."""
    by_key, projects = (record[0] or {}), (record[1] or {})
    entry = projects.get(by_key.get(key, ""))
    if isinstance(entry, dict):
        return key, entry
    for k in sorted(by_key):
        e = projects.get(by_key[k])
        if isinstance(e, dict) and session in (e.get("agents") or {}):
            return k, e
    return "", {}


def candidates(session: str, row: dict, record, seats) -> list[str]:
    names: list[str] = []
    key, entry = page_of(str(row.get("project") or ""), session, record)
    if entry:
        seat = seats.of(key, entry)
        names = [seat.lead, seat.contact()[0]]
    names.append(str(row.get("spawned_by") or ""))
    names.insert(0, seats.stand_in(session))

    def receiver(n: str) -> str:
        back = seats.stand_in(n) if n else ""
        return back if back and back != session else n

    out: list[str] = []
    for n in map(receiver, names):
        if n and n != session and n != row.get("name") and n not in out:
            out.append(n)
    return out


def main(argv: list[str]) -> int:
    try:
        row = json.load(sys.stdin)
    except ValueError:
        row = {}      # no registry row: the project record may still list the session
    row = row.get("session", row) if isinstance(row, dict) else {}
    for name in candidates(argv[0], row, jobalert.read_record(), roster.Seats("promise-alert")):
        print(name)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
