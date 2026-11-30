### `web/tests/test_machines.py` (new, 34; 22 since Sat Nov 7th 2026; 27 since the checkout rule below) and `web/tests/test_machines_ui.py` (new, 11; 10 since Sat Nov 7th 2026): the Overview's Machines tab (Wed Nov 4th 2026)

What it is: the third Overview tab shows the version each machine runs (`web/README.md`, *Machines*; `machines.py`, `GET /api/machines`,
`static/machines.js`, `static/machines.css`). It reads stackshot's state files, the fleet names file and machine-follow's list and records, read-only, when the tab opens and
on Reload. Kept because the tab shows the owner which machine is behind, so a wrong answer costs a card that says "latest" for a stale machine, a failed
update that does not show, a machine that "follows" something it does not, or a tab that turns into an error page where a file is missing; and, on a phone, a page that scrolls sideways or a Reload that covers the last tab. `conftest.py` gets an autouse fixture that points the four new settings
at places that do not exist, so no test reads this machine's real state. `tests/machines_world.py` builds the made-up fleet (a few machines with made-up names) in
a temporary folder that is locked (flock) while the test runs and removed in `finally`.

`test_machines.py` (no browser): the order (the list's, no name twice, a name only in one list still shown, the fleet's own name
beating the names file); the rows (latest, update, offline and unknown by the numbers and the puller's state; a machine with no letter shows no row); the alerts (a failed setup, the latest attempt of each package
only, a secret-looking `NAME=value` in a reason starred, a malformed machine view with none); a box's own `stackshot checkout` judged by where it is (five tests added, Sat Nov 7th 2026: the failed attempt red while the box's
commit differs from the server's and gone when they match, upper case and a malformed or absent box commit, the server moving on turning it red again, the server's commit unknown so the last attempt decides, another package's failed attempt and the setup run
unchanged, a `reload failed` attempt of the commit the box runs now staying red while one of an older commit clears, the server's commit read from `clients/advertised-commit` and every other content of that file, an oversized one and a missing one meaning unknown, and the whole card
going red and clear by itself over made-up files in the locked temporary fleet, the tab writing nothing). Kept because a card that stays red after the box has caught up costs the owner a hand fix that is not needed, and one that goes green while the new code does not load hides a broken box; the last line (every kind, an unreadable list, `run_on`, a name that could
escape the state folder not read); degrading (a missing versions file, nothing configured, a file over the size cap, each making the tab "no reading", the footer
blank); the answer holding no token, session id or path and no `runners` key; the footer's age, the versions file's own time; the route (200 and `no-store` even with nothing to read, GET only, nothing written); the settings' derivation from `stackshot.toml`
and the environment; and the page wiring (the tab, the panel, both files with the cache-busting version, the hash in `app.js`) with every `machines.css` rule scoped to the panel.

`test_machines_ui.py` (headless Chromium, else skipped), at 1280 px and 390 px against the made-up fleet through the real app: the cards, their rows, the failure lines and the
marked card; the footer; no button, field or form in
the panel and no runner section; three columns of cards on a desktop and one on a phone; no sideways scroll at 390 px and nothing wider than the screen; the three tabs and the icon-only Reload in one bar, each tab 44 px tall, the Reload beside the last
tab and not over it; no read of `api/machines` until the tab opens, one on open, one on Reload, one on every later open, and none by itself; the arrow keys cycling the three tabs and Back
returning to the Machines tab; a missing versions file, a "No reading yet" line and a blank footer; a failed read keeping the last answer
with a note; a machine name that carries `<img onerror>` staying text; the age words (run in node). `test_schedules.py` follows: its
tab-list assertion expected a tab that no longer exists and now expects the Machines tab. `test_search_ui.py` follows too (the Overview has three tabs: the markup, the links and
panels, and the arrow keys walking Agents, Schedules, Machines and wrapping).

Not checked: the real stackshot files on a production box, a real phone (the width is
emulated), the page behind the login proxy, and another machine kind's update logic (out of scope here).
