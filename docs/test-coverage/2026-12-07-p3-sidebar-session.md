### The sidebar, unread and session list tests run on the default page (P3, Mon Dec 7th 2026)

The default page `/` is now the v3 page, and the old page (`/old`) is being removed. Every test in this group that ran on the old page was
decided one by one: kept, ported to `/`, or deleted. A test is deleted when it checks something only the old page has, or when a v3 test
already holds the same claim (the twin is named). Where v3 lacks the feature, the omission is written here and nothing was added to v3.
All paths are under `web/tests/`. The test files named "twin" are already in the tree.

How the ports run: the new-session and quick-session forms are opened at `#new` and `#side` with the Advanced switch saved on (the
`advanced` fixture); the read-mark tests open the default page with a stub of the session list; the Unread only box is read in the Session
list (`/list`).

#### test_sidebar_count_right.py (1 test): file deleted

- the count stays at the far right and the more button appears left of it on hover: deleted, old only. The test measures the old list's rows
  (`#session-list`, the row's more button and count chip). The v3 rail draws no hover button and no per-row count chip except the front
  agent's (test_v3_rail.py checks the rail script has no hover, focus, drag or fork code; test_v3_rail_ui.py holds the front agent's count).

#### test_sidebar_no_twitch.py (2 tests): file deleted

- no row or header changes height or moves when the pointer or focus arrives: deleted, old only (project headers and the hover-only more
  button of the old list). The v3 rail has no hover-only part to grow a row; its rows are a fixed 44 px (test_v3_rail_ui.py, the 44 px
  row check).
- the open session's row is as tall as the others and hover moves nothing: deleted, same reason.

#### test_unread_count.py

Kept (no browser): the reply reader, the counters, the read marker store, the server tests for the count and `POST /api/read`,
and the README text check.

Browser tests that ran on the old page (13):

- the count is on a front row only, at its far right, reads 9+: deleted. Old list layout. Twins: test_v3_rail_ui.py (the front agent's row
  shows the count; 9+ above nine with the real number in the label).
- the count is filled in both themes: deleted. Twin: test_v3_rail_ui.py (text and count at 4.5 to 1 in both schemes, palettes differ).
- the count holds contrast in both themes: deleted. Same twin.
- opening the row clears the count and tells the server: deleted. The click on an old list row has no v3 counterpart for non-front
  sessions; the claim that opening a session tells the server is held by the ported "opening a session reads what landed" below.
- a reply that lands in the open session never marks it: ported. Now opens `/s/<name>` on the default page and reads the count the page
  holds (`state.byName`) instead of the old row chip, because v3 draws a chip for the front agent only. The server call (`api/read`) is
  asserted exactly as before. The part of the claim that the chip is not drawn is left to test_v3_rail_ui.py (no count while the front
  agent is open).
- leaving a session reads what landed since the last poll: ported, same change.
- opening a session reads what landed since the last poll: ported, same change.
- a hidden page marks nothing: ported, same change.
- a folded project and its scope show the total of the sessions inside: deleted, old only (project and scope folds and headers).
- a header total reads 9+ above 9: deleted, old only (project header).
- a header with nothing unread has no count: deleted, old only.
- the folded header of the open session has no count for it: deleted, old only.
- a count changes no row or header height: deleted, old only (old list rows and headers). The v3 row is a fixed 44 px
  (test_v3_rail_ui.py) and its count stays whole inside it (the long front agent name test).

#### test_unread_filter.py

Kept: the filter rules in node, and the role-less project count rule in node.

Browser tests that ran on the old page (6):

- the Unread entry sits under Overview with the total, and a tap filters the list: deleted, old only (the old Unread entry, its total chip,
  project folds, `#session-list`). v3 has a plain Unread only box in the Session list, covered by test_v3_new_session_list.py (the toggles
  test: the box shortens the list and sets the `unreadOnly` pref).
- the choice is kept by the server and survives a reload: ported to the Session list. It taps the Unread only box, waits for the server to
  hold `unreadOnly`, reloads and sees the filtered list and the checked box, then sets the pref off from "another device" and sees the full
  list and the unchecked box. No assertion was dropped.
- the open agent stays until the owner leaves it and is not counted: deleted. The Session list is a view of its own with no open agent
  inside it, and the total chip is old only. The rule itself is held in node by the kept rules test (the `keptOpen` cases).
- nothing unread says so and a background agent never shows: deleted. The "Nothing unread" line belongs to the old list. Omission: v3's
  Session list has no such line. The rule that background agents never count is held in node by the kept rules test.
- the total follows the rows and reads 9+ above nine: deleted, old only (the Unread entry's total chip). The 9+ rule for the front
  agent's chip is test_v3_rail_ui.py.
- a Slack agent is hidden like a background agent and has no count: deleted. The old list's `#show-back` box and total chip are gone; the
  no-count rule for a Slack agent is held in node by the kept rules test (the `own-slack` case) and server side by test_unread_count.py
  (a Slack agent has no count and no marker row).

#### test_session_label_ui.py

- the chat session's header and tab title say what the sidebar entry says: deleted. Omission: the default page draws no `#side-chat`
  entry and its header keeps the raw name; the label is drawn on the rail's front agent row only (test_v3_rail_ui.py, first test).
- a renamed label is drawn again in the entry, the header and the tab: deleted, same omission. v3 has nothing to redraw in the header.
- with no label the header and the tab say the name and have no tooltip: kept (it already ran on the default page; two sizes).
- another session keeps its name in the header, the tab and the Overview: deleted. The old Overview link form and `#side-chat` entry
  are gone; the header keeps the raw name for every session on v3 (test_v3_rail_ui.py, another session named in the bar, and the kept
  test above).
- a long label never scrolls the page sideways: deleted. The label is not in the header on v3. Twin: test_v3_rail_ui.py (a long front
  agent name is cut by the ellipsis and the count stays whole inside the row, at 390 and 1280).

#### test_session_order.py (14 tests): file deleted

All of them check drag-reorder of the old list inside a project and the `sessionOrder` pref it saves: a drag reorders and is kept, a drag
does not open the session, saved order first and unknown names ignored, a long list of gone names, no drop into another project, a
recycle keeps the order, a rename keeps the place, a session with no registry row keeps its place by name, an order saved by names before
ids is read as ids, defaults-only prefs save only what moved, prefs that failed to load are not saved over, unreadable stored prefs save
nothing, and the header is not touched. Deleted, old only: v3's rail has no drag and no project grouping. Omission: v3 has no
user-ordered sessions; its rail puts the front agent first and keeps the list's own order for the rest (test_v3_rail.py, the front agent
is first and the others keep the list's order).

#### test_session_start_progress.py (6 tests, each with the New session and Quick session form: 12 runs)

All six ported, none dropped, no assertion changed except the link:

- start works until the session is ready or has failed
- the line of steps follows the queue and the sessions list
- the seconds so far count up with what a start usually takes
- the operation id is small text after the message, not the headline
- a failure says what failed and what to try in plain words
- at Ready, Open is the primary button with the focus (the Open link is now `s/<name>`, no longer `old/s/<name>`)

The New session form is opened at `#new` on the default page with Advanced on (the old test pressed the old sidebar's New session entry).

#### test_sleeping_sessions.py

Kept: all the non-browser tests (marker, listing, wake route, wake argv, zone of the sleep time) and the browser tests for the Session list
row (v3), the Overview row, the sleeper's band, and the wake button.

- the sidebar says "sleeping" and since when on a sleeper row (old page): deleted. Omission: the default page's rows carry no "sleeping"
  word and no "asleep since" tip; the time is in the sleeper's own band. Twins: the Session list test in the same file (a sleeper's row has
  the hollow dot and its muted class) and the zone test (the sleep time is written in the page's zone, never UTC).

#### What was run

Ported and kept browser files were run against a headless Chromium on the test machine: test_session_start_progress.py (12 passed),
test_unread_count.py browser tests (4 passed), test_unread_filter.py (3 passed). GitHub CI is the authoritative browser run.
`tests/suitemap.sh --check` passes (the three deleted files are removed from their suite lines in `tests/suites.map`). Two helper modules,
`helpers_fork_menu.py` and `helpers_sidebar_no_twitch.py`, have no test left that imports them.
