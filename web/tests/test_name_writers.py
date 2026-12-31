"""A sweep over the code that writes a session's page address: nothing writes /s/<name> on its own (routes_pages.py, notify.py, app.py, static/*.js).

Outside Advanced a session's name is never an address (test_name_address.py holds the redirect and the hook). A writer of `s/<something>` is
allowed only where the something is a permanent id, or where the line hands the name to `viewHref` (static/shared.js), which asks the page's hook first
and writes the name only in Advanced. A new writer that builds `s/` + a name by hand fails here, and its author reads this note.
"""

from __future__ import annotations

import re

from sala_web import app as A

PKG = A.STATIC.parent
WRITER = re.compile(r"""["'`]s/["'`$]|["'`]s/["'`]\s*\+|\bf["']s/\{""")
# per file, the substrings a line may hold: what makes the writer an id (or the hook's own answer), never a bare name
ALLOWED = {
    "routes_pages.py": ['"s/" + quote(row["id"]'],
    "notify.py": ['"s/" + quote(s.agent_id',
                  'url = "s/" + quote(f"{e[\'name\']}@{machine}"'],   # another machine's: its ids resolve nowhere here
    "static/address.js": ['"s/" + encodeURIComponent(ref)'],   # the fallback of `path`, which the hook above it answers first outside Advanced
    "static/app.js": ['"s/" + encodeURIComponent(s.agentId)', 'test(name)) return "s/" + name', "viewHref("],
    "static/sessions.js": ["viewHref("],
    "static/search.js": ["viewHref("],
}


def writers() -> list[tuple[str, int, str]]:
    found = []
    for path in [*PKG.glob("*.py"), *A.STATIC.glob("*.js")]:
        rel = path.relative_to(PKG).as_posix()
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("//")[0] if path.suffix == ".js" and "://" not in line else line
            if WRITER.search(code) and "api/s/" not in code:
                found.append((rel, no, line.strip()))
    return found


def test_every_writer_of_a_session_address_names_an_id_or_goes_through_the_hook():
    stray = [f"{rel}:{no}: {text[:160]}" for rel, no, text in writers() if not any(ok in text for ok in ALLOWED.get(rel, []))]
    assert stray == [], "a page writer builds /s/<name> by hand; use the id, or viewHref(view, plain):\n" + "\n".join(stray)


def test_the_sweep_finds_the_writers_it_allows():
    """A sweep that matches nothing proves nothing: the known writers are all seen, and the files holding them are the ones listed."""
    seen = {rel for rel, _, _ in writers()}
    assert seen == set(ALLOWED)
