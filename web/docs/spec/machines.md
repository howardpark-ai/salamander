## Machines

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_machines.py`, `test_machines_registry.py`, `test_machines_ui.py`

The second Overview tab (`/machines`, next to Agents) shows which version of each tool every machine runs: **Machines**, one card per machine, with a
footer that says how old the reading is ("updated 4 min ago", the age of `site/versions.json`). sala reads no runner file. It is a view: no button or field in it, apart from the tab bar's Reload. It **reads when the tab opens and when
Reload is pressed, and at no other time**; a local timer re-words only the footer's age. On a phone the cards stack to one column and the page never scrolls sideways at 390 px (the tab bar's Reload is its icon alone there, so the four tabs fit).
Code: `machines.py`, `GET /api/machines`, `static/machines.js`, `static/machines.css`, the tab and panel in `static/index.html`, the tab routing in `static/app.js`.

- **Cards** come from stackshot's `site/versions.json` and `clients/fleet/<letter>/machine.json`: a row per package (version, then `latest ✓`, `→ <newer>` or
  `offline`); a machine read over ssh as well as reported by its own client shows the ssh row while the host answers and the client's row when it does not. A failed
  setup run, or a package whose latest update attempt failed, is a red line in the card and marks the card. The one exception is a box's own stackshot checkout: it is judged by
  where the box is, not by its last attempt. While the commit the box reports (`stackshot` in its `machine.json`) equals the commit the server tells the boxes to follow
  (`clients/advertised-commit` in stackshot's state folder), the failed checkout attempt is not shown, so the card is red only while the box is elsewhere and clears itself when the two
  match, with no new attempt and no hand step. A failed `reload failed` attempt whose target is the commit the box runs now stays red (the box is at the commit and the new code did not load). With either
  commit unknown (no `advertised-commit` file, no reported commit) the last attempt decides, as it does for every other package.
- **Words are the page's** (`i18n-en.js`, `i18n-ko.js`): the answer carries facts (a state, a follow kind, a failed step and its time), never a sentence of sala's own; a failed step's reason is the machine's own text.
- **A card's last line** says how the machine stays current, from the follow list (`run_on`, `[machines.<host>]` in a `machines.toml`) and its record
  (`<host>.json`, `at_epoch`): the publisher, or the `run_on` machine, reads "the machine the others follow"; a listed machine reads "follows <run_on> · last HH:MM"
  (the time in the page's zone; no time when there is no record); any other machine reads "updates itself" when stackshot's files hold a reading of its own (a puller check-in, its `machine.json` or a version row) and "update method not reported" when they hold none. A card with no version row says "versions not reported". An unreadable list says "update source not read".
- **Names and order** come from sala's machine list (`machine_list()` in `lib/machines.py`, the same list `sala machines` prints: the fleet names file and, beside it, the tailnet candidates, the ssh fleet config, the host record and the follow list) and `[fleet] publisher_letter` in `stackshot.toml`. The cards follow the list's order, and a machine the list knows by name alone is a card. **A retired machine is no card** and is counted nowhere (not in the tab's number, not in the menu badge), whatever the fleet state still holds under its letter; the letter stays reserved in the names file. After those comes a letter only the fleet state names. No `ssh_hosts` word is read, from `stackshot.toml` or `versions.json`; a stale one is ignored. No machine is named in sala's code.
- **Online** is the puller's check-in first: a package's `machine_state` for the machine in `versions.json`, else `online` and `checked` of its `machine.json`, fresh within `[client] online_minutes` in `stackshot.toml` (default 10). A machine with no puller takes the list's `online` instead, from the heartbeat's `<live store>/<letter>/machines.json` (`SALA_HEARTBEAT_STATE_DIR`, sala's setting; the newest reading of each machine over every letter's file), and only while that reading's `checked` is no older than 900 s: an older list is unknown, never online. A card shows a dot (green online, grey offline) or the word "unknown" with no reading. One typed reading per machine (`Signals`: the puller, the list and its age) is resolved by `resolve_online`.
- **Versions** are the puller's rows as before. The list's `versions` (what the heartbeat read on its own box) fill a machine that has no version from a puller, as rows with "latest unknown", and never replace or blank a row. A list older than 900 s adds none.
- **A missing reading** is a line in the tab ("No reading yet. stackshot has not written the machines' versions yet."), never an error page, and the footer is blank.
  The files are read with a size cap, nothing in the answer is a token or a session name, and the names from the files are set as text, never as markup.

- **The last 24 hours** of CPU and memory close each card: a graph each of use and of the time work waited, the overloaded readings shaded, the peaks with their
  times, "WSL side" where the figures are WSL's, and the explanation behind a (?) pressed. A gap in the readings is a gap in the line; a machine with none says so.
  The collector, the file and the overload rule are `../../../docs/machine-health.md`. Tests: `tests/test_machines_health.py`, `tests/test_machines_health_ui.py`.

Tests: `tests/test_machines.py` (the core over a made-up fleet in a temporary folder), `tests/test_machines_registry.py` (the tab's machines against the machine list), `tests/test_machines_ui.py` (headless Chromium at 1280 px and 390 px); the first and last build
their fleet with `tests/machines_world.py`.

In the cards "latest ✓" is green (`--state-active`) and a pending update is `--call`'s orange.

