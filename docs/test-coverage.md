# What the suites cover, and why

## The rule (CONTRIBUTING.md, "What gets a test")

A check stays only if it guards a path that can:

- **lose a session, a conversation or an unsent draft**: relaunch, exit, resume, retire, rename, recycle, the reboot
  drain, the busy check and its hooks, the mod's draft and exit refusals, the guard hook's denies;
- or **corrupt the pane map or the resurrect restore point**: ledger writes, follow, freeze, the fleet-server guard,
  snapshot.

Checks of these are dropped:

- wording and formatting (the exact Slack or post text, a headline's emoji, a log line's phrasing, help text), unless a
  program parses that text;
- cases that duplicate another check's protection;
- trivia: parse-only checks that `tests/syntax.sh` already makes, config echoes, cosmetic ordering.

When unsure, the check stays, and the list below says why. A new check follows the same rule.

Counts are the `ok` lines of a passing run.

`web/` (sala-web) is outside this list: it has its own pytest suite, `web/tests/`, run
by CI's `web-shard` jobs (gathered in the `web` check) for a change under `web/` and documented in `web/README.md` (*Develop*, *Deploying*) and in
CONTRIBUTING.md (*web/*). The one web entry below (the board items) is here because its checks guarded something the
rule's two losses do not name and a reader would otherwise drop: what the page tells the user is waiting on them. The page no
longer says it (the item count button, its sheet and the Overview's red count are gone; the entry at the end says
what stayed), so its page checks are history.

## Totals

798 checks before, 554 after. `bash tests/run.sh` (main and this branch run alternately) took about the same before and after,
with no measurable change. The suites run side by side, so the wall time is set by the slowest ones (`sets`, `ledger`,
`sets-master`), and their flows all stayed: what went were checks on flows that run anyway. The suites that lost a flow got
faster on their own (`busyhooks`, `briefing`). Later the run grew (`lanes`, `sets` and `ledger` were the slowest; 1361 checks)
and was brought back down with 1365 checks by the same rule: `watch`'s sign-in step off outside `signin.sh`, its bridge settle
a knob, `lanes` and `ledger` each split in two files (the entries below say what moved); no check dropped.

## What the suites share, and what they cost

**`tests/lib.sh` helpers.** Fourteen helpers that 27 suites each carried as their own copy now live in `tests/lib.sh`, written
in the shell's own builtins (a copy per suite started a `grep`, `awk`, `sed` or `od` per call, thousands of times a run).
A suite that needs another shape defines its own after sourcing the file. Nothing a check asserts changed: each helper
returns what the copy returned, and the cases below were compared old against new before the copies went.

| helper | what it answers |
|---|---|
| `uuid <n>` | a fixed-shape uuid for fake session n |
| `has <text> <needle>` | 0 when the text holds the needle (was `grep -qF`) |
| `cpid <suffix>` | the pid of the claude in tmux session `sala-test-<suffix>` |
| `starts <uuid>` | how many times a fake started on that uuid (lines `start <uuid> …` in `$FAKE_LOG`) |
| `posts`, `post <text>`, `nposts <text>`, `lastpost` | the Slack posts a suite's fake poster appends to `$POSTS`: how many, the first holding the text, how many hold it, the newest |
| `iso <epoch>` | the CLI's timestamp form (`…T…:…:….000Z`) |
| `rid` | a fresh record uuid |
| `set_reg_status <pid> <status>` | that claude's registry row says `<status>` now (the first `"status":"…"`) |
| `enq <verb> …` | runs `sala op …`; sets `OUT`, `RC` and `ID` (the queued op's id) |
| `same_file <a> <b>` | 0 when two files hold the same bytes (was `cmp -s`) |
| `slurp <file>` | a file's text, empty when it cannot be read (for `$(slurp f)` where `$(cat f 2>/dev/null)` stood) |

Also there: `waitfor`, `load_factor`, `scale`, `nap` and `lock_wait` (the load-proof waits: a busy box stretches a bound, it
does not fail a check that only needed more time), `as_op_unit`, `tmux_socket_rm`.

**`tests/count-procs.sh`** is the measure, not a suite (`tests/run.sh` skips it). It runs the named suites one at a time under
`strace -f` and prints, per suite, FORK (processes created, `$(…)` subshells included) and EXEC (programs started, the cost
that matters), the total, and with `-t` the most started commands. A change to a hot path in `lib/` is counted on the suites
that run through it, one at a time, before and after (CONTRIBUTING.md, *Counting processes*, has the habits for `lib/`).
`busyhooks`, `limitwatch` and `modelinplace`, the three that failed under CPU load, pass under eight `yes > /dev/null`
loops (`ok` counts 59, 89, 67, as unloaded).

## Which suites a PR runs (Tue Oct 27th 2026)

**`tests/suites.map` and `tests/suitemap.sh`** are the measure of the other kind: not what a suite checks, but which tracked
files it opens. `--measure` runs each suite under `strace -f -y` (open, openat, openat2) and keeps the tracked files it
opened, minus the shared `full` files and its own file; `--select <from> <to>` turns a PR's diff into the suites that
open a changed file; `--check` keeps the map honest (every suite has its line, every file is covered). A PR runs that
selection; a merge-queue entry runs every suite, so a file the map misses fails there, before the merge. The map says what a suite *opens*,
not what it *checks*: a suite that reads a file as data but asserts nothing about it still lists it, and a flow that
reaches a file only by a path the run did not take (a suite that stops at an early failure, a `git clone` of the
checkout, a file handed to a process the trace does not follow) is not on the line. Those are the misses the queue catches.
The `text` suites (`syntax`, `lanefields`) read most of the repo as text, so a change that is only comments still runs
them. `syntax` also opens every tracked file just to read its first line (a shebang test), so it is a `firstline` suite: the
files on the `none` line stay off its line only, since `lanefields` reads docs/lanes.md as content. A suite that fails under `strace` (its timing checks, or a Claude ancestor on the process tree) may have a partial
line: measure from a shell outside a Claude session and re-measure it alone.

## Per suite

### `sala motion drop`: a line taken off outright, with a reason: `tests/motion.sh` +19 (Sun Nov 29th 2026)

The path guarded: only `done` took a line off an "On it" list, and in the chat session a done line waits in the owner's "my turn" list for a confirm, so a line put there by mistake, or one whose answer goes to a board item, handed the owner a confirm task he never wanted.
Held (`tests/motion.sh`, a temporary tree, no board, no tmux): `drop` takes an open line off, and a done line waiting for the owner in the chat session, by exact text or by its number in `list`; the other lines keep their order; `--why` is required (3 to 200 characters, 2 and 201 refused, 3 and 200 taken, white space only refused) and is printed in the result, never stored in the file; an unknown line or number is one sentence with exit 1 and the file is unchanged; `--link` on `drop` and `--why` on `done` are refused; no temporary file is left, the file keeps mode 600, a held exclusive lock holds the write back until it is released; another session's line goes the same way.
Not covered, and why: the page's next refresh (sala-web reads the file whole, as after `clear`; no web change).

### `sala sessions tag --role` on a row with no project is refused: `tests/sessions-tagrole.sh`, new, 9 (Sun Nov 29th 2026)

The path guarded: a bare `--role` on a throwaway row (no project) was written, and the row then looked like a project agent, so a throwaway needed the owner's words to retire. A role needs a project, given in the same command or already on the row.
Held (`tests/sessions-tagrole.sh`, a sandbox state dir, no tmux server, no claude): `--role front` and `--role back` on a row with no project are refused with one line that says to give the row a project first; the file is byte-identical afterwards; `--dry-run` and `--role front --surface slack` refuse too; `--project` and `--role` in one command, `--project` alone, a role on a row that already has a project, and a role change on a row with project and role still work. Each check fails on the code before the change.
Changed checks: `tests/sessions.sh`, `tests/op.sh`, `tests/sleepproject.sh`, `tests/sleepasked.sh`, `tests/sleepverbs.sh` tagged a role with no project to build a fixture; they now give the row a project.
Not covered, and why: `spawn` already refuses `--role front|back` with no project, and `rename` and `tag --auto` write the project with the role, so the tag command was the one open path; `sessions set` (internal, no command line) is left unguarded because every caller pairs the two fields.

### "On it" lines that belong to a board item link to it: `web/tests/test_chat_onit.py` +4, `web/tests/test_chat_onit_ui.py` (browser) +3, `tests/motion.sh` +7 (Sat Nov 28th 2026)

The path guarded: the "On it" rows were plain text, so the owner could not open the item a promise was about; a link that resolved wrongly would send him to another item, and a line with no item must not get one.
Held (`test_chat_onit.py`, no browser): `GET /api/chat` gives an open line its `item` as `{id, url}` taken from the Your move list, else from the board feed; a line whose item neither knows, a stored id that is no id, carry none, and no raw `item` string leaks; a done line carries its item the same way (`with_item`) and keeps its text as stored; in node, a row with an item is the first list's row (same node tree: `wait-id` label, `wait-link` with `target=_blank` and `rel="noopener noreferrer"`) and a row without one is still the plain `wait-title`. A done row (`chatMineRow`) is that same card: the `wait-id` label once before the `wait-link` title (the id taken out of the text), the result, `mine-acts` reply and confirm buttons in the `wait-meta` line under it; with no item the plain `wait-title` with the text as stored.
Held (`test_chat_onit_ui.py`, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it): the linked row has the same id label, link classes, address, target, rel, colour and underline as the first list's row, and the line without an item has no link; the link's colour and underline stay the same as the first list's in both themes.
Held (`test_chat_onit.py` +1, node; `test_chat_onit_ui.py` +1, browser): a linked line shows its item's number once. The item's own id is taken out of the drawn text, wrapped in parentheses or brackets or bare, with one adjoining space, and the id label stays; `demo#123`, `demo#1` against `demo#12`, another item's id and an id glued to a word are kept; the id is matched as text, not as a pattern; a line with no item keeps its text, and a line that is only the id shows it once. The stored text is never changed.
Held (`tests/motion.sh`): `--item` is stored on its line only and `list --json` carries it; the same line again with the same item changes nothing, with another replaces it without a second line; a bad id, a missing id and `--item` on `done` are refused with exit 2.
Not covered, and why: an item the board does not list (a closed one) shows no link, since the page has no address for it and does not ask the board from the browser.

### The composer's attachment code is a module of its own: `web/tests/test_attach_module.py` new, 4 (2 in a browser); the attach tests follow the move (Sat Nov 28th 2026)

The path guarded: what the owner attaches to a message, an upload that goes up whole and once, a shrunk image that still reaches the session, one chip for one paste. The code moved from `static/app.js` to `static/attach.js` and `static/attach.css` behind one config object (`SalaAttach.create(hostEl, cfg)`), so another page can copy the two files; nothing about what the owner sees or sends changed.
Held (`test_attach_module.py`): the module's source names nothing of app.js (`state`, `el`, `$`, `tl`, `apiFetch`); the page loads `attach.js` before `app.js` and `attach.css` with the other sheets, and `style.css` no longer holds the rules; in a blank page that loads only the module, `create` puts the button, the menu, the two inputs and the page's send slot in order, an image goes up through the page's own `fetch` and shows as a chip, `maxFiles` refuses the one past it with a notice, a file over `perFile` fails before any request with the words and the chip's error, `clear()` empties the chips and tells the page; `bindPaste` takes one paste of an image on a plain textarea once, with the same gesture's `beforeinput` skipped.
Followed the move, no check added or dropped: `test_composer_attach.py`, `test_attach_menu.py`, `test_paste_one_chip.py`, `test_image_shrink.py`, `test_composer_editable.py`, `test_signin.py` reach the uploads through the module's handle (`attach.getUploads()`, `attach.limits`) where they read `state.uploads` and two page constants, and the markup checks read `attach.js`, which now builds the button, the menu and the inputs.
Not covered, and why: the browser tests run in CI only; a second host page (the board) is not built here.

### Copying the Canvas store to the board: `tests/mockup.sh` +26 (a fake import server, `tests/fake-canvas-import.py`) (Sat Nov 28th 2026)

The paths guarded: a copy that loses or changes a page on the way (the move to the board keeps numbers, version ids, bytes and file times), one that sends twice what it already sent, one that deletes or touches sala's own files (they stay the way back through the hold period), and one that runs when nobody asked or sends a token somewhere it should not go. `sala mockup export-to-stackshot [--dry-run]` reads the store and posts each page and version to the board's canvas import. The store's lock is held only for the read (a slow call does not block `add` or `update`), a file that changed since the read is not sent, the store is not created, chmod-ed or touched (a store without `.lock` stays without it), and a redirect (301, 302, 303, 307, 308) is refused so the token reaches no second address; `tests/fake-canvas-import.py` has `slow`, `redirect` and `hits` for these.
Held: the usage on a wrong call and the name in the help; the dry run lists each page and version id with its hash and time, needs no token or address, sends nothing and changes no file; the copy sends everything, and the fake's store then holds the same numbers, version ids, bytes, hashes, file times and counter; a rerun answers `unchanged` throughout and says `nothing changed`; a page revised since is `replaced` with its new version `added`; sala's files are the same by content, mode and time after every run (a snapshot taken before and after); the import being off sends one call, changes nothing and says so (exit 0); a wrong hash in an answer, no token, a token the board does not know, no address, a server that is not reached, and a plain-http address that is not this box fail (exit 1), the last before any call; `STACKSHOT_URL` wins and a caller's pass is not sent; a page the board would refuse (a NUL byte) stops the run before anything is sent; versions of a page that is gone are left out and counted; an empty store and no store folder send nothing and create nothing; the token is never printed.
Not covered, and why: the real board (a different service: its own tests cover the route; the fake follows its documented answer table), and the real store of the sala host (the test builds its own in a temporary folder).

### In the installed app, links to sala's own pages open in the same window: `web/tests/test_message_links_new_tab_ui.py` +2 (one case, browser and installed app); `test_chat_link_cards.py` +1; `test_md_rules.py` one check extended (Sat Nov 28th 2026)

The path guarded: every link in a message is a new tab (`_blank`), which in the installed phone app is a new app window whose Back closes the whole app. `linkTarget(href)` in `app.js` replaces the one constant: a link to the page's own origin opens in the same window (no `target`, no `rel`) when the page runs as the installed app (`display-mode: standalone`), and in a new tab otherwise; a link to another origin is a new tab with `rel="noopener noreferrer"` everywhere; a malformed address, or none at all, is the new-tab form. An SVG link's address is read from `xlink:href` when it has no `href`. It is read at render time, in the markdown hook, `linkNodes` and `linkCard`.
Held: in headless Chromium at 1280 x 800 on the chat page, a reply's three links (same host, another host, relative), the owner's two and the Canvas link card, in a browser (all `_blank`, `noopener noreferrer`, own origin included) and with `matchMedia` answering true for `(display-mode: standalone)` (own-origin links and the Canvas card carry no `target` and no `rel`, another host's keep both; a real click on the own link leaves the window's one page for `/mockup/3` and opens no page beside it). In node: `linkCard` for a Canvas and an artifact card in both modes, and the markdown hook's links in both modes (own origin as a path, an absolute address, another origin, a malformed address, and a stale `target` and `rel` removed in the app; an SVG link by its `xlink:href`, another origin and own origin, and an anchor with no address at all stays a new tab in the app).
Not covered, and why: a real phone and a real installed app (no test can drive one; the display-mode query is faked in a headless page), and the app's real window and Back behavior. The fake also makes the page's replace mode hold, as it does in the app. Runs in GitHub CI with the browser checks.

### `web/tests/test_chat_quote_ui.py` +4, one check changed: a sent quote's look (Sat Nov 28th 2026)

The paths guarded: a quote inside a sent message bubble (`.msg.user .bubble blockquote`, the "> " format unchanged) must read as a quote; the old rule drew a thin grey edge and dimmed text, which a reader took for a faded line.
Held (headless Chromium, computed styles): the quote is a box with an 8px radius, a 4px solid accent left edge, a tint over the bubble, 13px text in the message's own text colour (not the muted one), inside the bubble; in the light and the dark theme, at 1280 x 800 and at 360 x 740. The old check of "no space above or below" now reads 0 above and 8px below when a line follows.
Not covered, and why: the contrast of the edge and the tint is read by eye from the mock the look was chosen on, not measured; a real phone is not run (the 360 px width is emulated). Runs in GitHub CI with the browser checks.

### `web/tests/test_chat_session_view_ui.py` +4 (two checks, each at desktop and phone width); `web/tests/test_chat_session_view.py` +2 asserts; `web/tests/test_chat_group_words.py` mock extended (Sat Nov 28th 2026)

The path guarded: the chat session's sidebar entry showed only the count of items waiting on the owner, so an unread reply to that session could not be seen, and a phone had no way to read what either number meant (a tooltip needs a hover).
Held: the entry shows the same unread chip as every other row, at the far right, with the waiting count immediately left of it on one line, at 1280 px, 390 px and 360 px with the drawer open; the counts hold no explaining text, each carries its tooltip ("2 items in Your move", "3 unread replies") and the unread chip reads 9+ above nine; a touch tap on each count shows that tooltip as a bubble inside the screen and does not open the session; a mouse click on a count opens the session, and the open session shows no unread count. The markup test holds the chip's place after the waiting chip and the style test its hidden rule and the bubble's rule.
Not covered, and why: a real finger on a real phone (the tap is a synthetic touch click in headless Chromium, which runs in GitHub CI only), and the Unread total, which keeps leaving the chat session out as before.

### Forwarding a Canvas address to the board: `web/tests/test_mockup.py` +98; `tests/mockup.sh` +7 (Sat Nov 28th 2026)

The paths guarded: a redirect built from a request is an open redirect, and a cleanup that runs while the pages are being moved deletes pages nobody has copied yet. `GET`/`HEAD` of `/mockup/<n>` answers a `302` to the board only when `SALA_CANVAS_FORWARD` is on and `SALA_CANVAS_FORWARD_URL` is a valid `https://host[:port]`; the target is that base plus a number read with an all-digits match, and nothing from the request reaches it. While the setting is on, `sala mockup clean` deletes nothing.
Held (`web/tests/test_mockup.py`, in-process, no browser): off by default and with a base but no flag, a flag that is not on, `on`/`1`/`true`/`yes` in any case; GET and HEAD give a 302 with the route's headers; a page that is not stored here still forwards; a leading zero is dropped; the base with and without a trailing slash and with a port; a hostile Host, forwarded-host, query and fragment leave the target alone; 31 paths that are not a bare number (trailing and encoded slashes, `//evil`, encoded and raw backslashes, `@`, CRLF, a NUL, signs, a decimal point, an exponent, hex, spaces, Arabic-Indic and full-width digits, a saved version, `..`, 16 digits and 400 digits) are not redirected; 15 digits is the longest forwarded; 34 invalid bases (not https, a path, a query, a fragment, credentials, a backslash or an `@` trick, CRLF, spaces, an empty host, a bad port, an IPv6 literal, a leading or trailing hyphen, an empty label) give no redirect and one log line; an unset base logs; a non-number logs nothing; POST, PUT, PATCH, DELETE and OPTIONS get the 405; the settings are read from the config file and per request; the redirect is answered by the one route that serves `/mockup`, behind the proxy's sign-in; `forward_target` on its own.
Held (`tests/mockup.sh`): on (environment or the config file alone, as under the daily service) neither rule deletes, `--dry-run` plans nothing, `1`/`true`/`yes`/`ON` hold, off or unset or another value deletes as before, and switching it off applies the rules at the next pass.
Not covered, and why: a real board answering at the target (it is a different service; the test checks the `Location` it is sent to), and the proxy's sign-in itself (it is not part of this repo's app).

### `tests/feedbackdrain.sh` new, 31; `tests/op.sh` +6, one check extended (Sat Nov 28th 2026)

The paths guarded: the drain presses keys in a live pane, where a wrong key sends a transcript or deletes an unsent draft; Esc at the exit's drafts gate deletes the drafts; a draft the drain cannot send must not keep a pane from its relaunch. In the queue, an operation judged stuck starts a `claude -p` and raises an alarm.
Held (`feedbackdrain`; a fake claude that draws the panel with `tests/fake-drafts-panel.py` in panes of a private tmux server, nothing sent anywhere): both review layouts (a choice list; a transcript toggle) send every draft report only and discard none, also with an expired transcript, a review longer than the window and a dropped Enter; a review it does not know and a send that fails leave the draft queued, with exit 2, one attempt, the panel closed and the session alive; `wait_exit` passes the exit gate with the drafts kept; a drain that meets the gate sends and lets the pending exit go on; a revive relaunches a pane whose draft cannot be sent, the draft still queued, and asks nothing of the owner. `op`: a relaunch's stuck result counts the set's done of total and names only the panes not back; a pane on the deferred list at the waiter's deadline, or given up at that list's limit, ends the operation done with no `claude -p`; a pane nothing brings back is still stuck. The helper's brief is also checked for the rule against `/feedback`.
Not covered, and why: the real CLI's panel (the fake draws it; the CLI 2.1.332 layout was read by hand on a private tmux socket in a sandbox with no network and made-up drafts), and a real send.

Added to `feedbackdrain` (the drain's own idle stamp; the fake panel moves the row's stamp when `FAKE_PANEL_STAMP=1`): the `revive` that sends a draft relaunches the pane, also over a Stop hook record of nothing in flight with a long-lived child; a turn after the send, running or already over, leaves the pane alone; a record written during the send is not moved and the settle is not waited out; over a long-lived child, a record of nothing in flight is not moved and the pane is held when, during the send and with no new record, a new child appears (also for a session that said ready), a scratch file is written or an answer is added to the transcript (`FAKE_PANEL_CHILD`, `FAKE_PANEL_APPEND`). Not covered: the real CLI's registry and transcript writes around `/feedback`, and a terminal prompt that appears during the settle wait.

### `web/tests/test_send_now.py` new, 63; `web/tests/test_send_now_ui.py` new, 5 (Fri Nov 27th 2026)

The path guarded: `POST /api/s/<pid>/send-now` presses Claude Code's "send the waiting messages now" chord in a live session's pane (`sendnow.py`; `web/README.md`, *Send now*). The chord submits a draft in the input line, and cancels a call that has not started, a running command with background tasks off, and anything running beside a `!` command.
Held: the chord is exactly Ctrl+X Ctrl+S; it is pressed once, and only, when the screen shows the waiting message under the running step's background hint with an empty input line and no dialog (nine screens: one and several messages, a tmux's own hint words, a subagent, vim mode) and the transcript's latest reply is complete with exactly one call unfinished (five shapes); nineteen other screens and eight other transcripts, a half-written line and a missing file answer with their reason; through the route each refusal presses and types nothing, as do another session's pane, a tmux failure (502), a cross-origin post (403), a body that is not JSON (415) and an unknown pid (404). A second press for the pane right after the first, or while the first is still at tmux, presses nothing; a refused press starts no such window, and one tmux reports as failed does. Every refusal carries a code, and each code has the route's sentence in the English table, Korean in the Korean table and a line in the page's list.
The page: `web/tests/test_send_now_ui.py` (browser, CI only) checks that "Send now" posts to the session's route; that a refusal's reason shows in the status line in the page's language, English or Korean, and a code the page does not know shows the server's words; that what the button does is in its tooltip, and on a touch screen behind a (?) that shows it on a tap and sends nothing; and that neither the button nor the longest refusal scrolls the page sideways at 390 and 320 px in either language. `web/tests/test_waiting_ui.py` (browser, CI only) now expects "Send now" under a message in the pane that can not be taken back, and nothing under a dialog.
Not covered, and why: a real Claude Code taking the chord (measured by hand on 2.1.332 in sessions of their own on a private tmux socket against a stand-in API, with these checks run on each screen and transcript before the press; the tests use screens and records in that shape), and the browser tests in a real browser on the owner's phone (they run in GitHub CI only).

### `tests/where.sh`: new, now with `where seen` and KST times (Fri Nov 27th 2026)

`where seen ADDRESS` (the web UI's sighting, via `web`) and the Korean Standard Time rendering were added to this suite and to `web/tests/test_where_sight.py` (below); the paragraphs here describe the suite as a whole.

New for `sala where` (`lib/where.sh`, `lib/where.py`), which records the box the owner works from and tells live sessions once through `sala notice`. Kept because a wrong or repeated record sends a step bound to the owner's machine (a browser pick, a step bound to his network) to the wrong box, or puts a line in every turn of every session. A made-up fleet names file, a `tmux` and a `tailscale` stand-in first on the PATH and a made-up environ folder (`SALA_WHERE_ENVIRON_DIR`) in a locked temporary folder; no real tmux server or tailnet is reached, nothing is killed.
Covered: a read with no record (text and `--json`); `set` (a fleet name in any case, the four fields, one notice, no temp file left); the same box again refreshes `at` and adds no notice; a different box leaves exactly one where-notice and keeps other notices; an unknown box and a missing fleet names file are refused with nothing changed; the stale marker, the time shown in KST (`07:13 KST`, never UTC, under any `TZ`, in the plain line and in the notice text); `where seen` (a known address records its box via `web` with one notice, the same box refreshes only, the newest of `ssh` and `web` wins, a `told` record under 12 hours old is kept and a stale one replaced, an address no machine has, a malformed or an empty one, a failing tailscale and a missing argument record nothing); `clear`; the scan (the newest client wins, activity older than the record or than 10 minutes is ignored, the same box refreshes `at`, and every failure, from a missing `SSH_CONNECTION` to no tmux or tailscale installed, is silent and changes nothing); a plain read runs the scan first.
Not covered: the web request path (that is `web/tests/test_where_sight.py`), the watch tick's call of `sala where --scan` (one line, fail-soft), and a real `/proc/<pid>/environ` read.

### `web/tests/test_where_sight.py`: new, 28: a page visit records the box it came from (Fri Nov 27th 2026)

New for `wheresight.py`, which hands the visitor's address (the right-most `X-Forwarded-For` entry, set by the local proxy) to `lib/where.py seen` when the main page or the terminal page is requested. Kept because a wrong or missing record sends a step bound to the owner's machine to the wrong box, and because the request path must stay cheap and never fail. Covered: only browser visits count (a `User-Agent` with `Mozilla/` and none of `curl`, `bot`, `monitor`, `probe`; curl, a script, an empty or missing agent and a bot-named browser agent record nothing, because a script or health probe is not the owner); the right-most entry is the address; a missing, empty or non-address header gives none and starts nothing; one address is handled once a minute and the table stays bounded; a static file, an API call, a poll and the redirect page do not count; a failing runner or a missing `where.py` never fails the page; end to end against the real `lib/where.py` with a made-up machine list and a `tailscale` stand-in (documentation-range addresses, a temporary state folder): a known address is recorded via `web`, an unknown one records nothing and overwrites nothing, a recent `told` record is kept. Not covered: the proxy and tailscaled in front (the header is set by hand), and a real browser.

### `web/tests/conftest.py`: the `browser` fixture shares one Chromium per pytest session (Fri Nov 27th 2026)

What changed: the fixture used to start a headless Chromium and close it for every test that asked for `browser` (a CI run measured about 0.5 s to start and 0.17 s to close, over 1300 times). It now starts one Chromium per pytest session and gives each test a browser context of its own in it (new context, one page, disposed after the test), so cookies, storage, cache, permissions and open pages never carry over; `Browser.grantPermissions` is pointed at the test's own context, and a Chromium that died is replaced for the next test. The viewport, the dark media setting, the events a test reads and every test's own setup are as they were. Three kinds of test still start a Chromium of their own: `test_the_desktop_layout_is_unchanged` (`test_composer_fit.py`, a different window), `test_the_marks_the_render_and_the_recorder` (`test_timing_debug.py`: it reads the resource timings of a first load, which in a shared Chromium lacked the app's own files), and every test in a file that grants `clipboardReadWrite` (the clipboard belongs to the browser process, not to a context, so a text another test copied would be there to read). No assertion, test or check was added, removed or changed.

### `tests/destination.sh`: new, 16 (Fri Nov 27th 2026)

Where a result or alert goes is named from the config, never from a literal. Kept because a destination written into prose went stale on a rename and told the owner to look in a place that no longer receives anything; the words `sala op` prints are the only place the owner learns where the result will arrive.
Checked: `sala_post_destination` (through `bot_destination`, which reads the same mapping `_bot_post` posts with) says "Slack: the <app> app's DM" for the sala-admin app, for a channel's own app and for the fallback when a channel has no app, says "Slack: not configured" with nothing mapped, with no notify command or with a value that is no app name, says a plain line for a notify command of the owner's own, and follows a config that changes; sala's own posts do not read `SALA_NOTIFY_CHANNEL`; the queue line and the inbox line of `lib/op.sh` print it. Then a scan of the docs, `bin`, `lib`, `contrib`, `config.example` and the help snapshot: no `#some-name` channel literal, no old briefing-channel wording, no app name that `config.example` does not itself name (a tiny generic list aside); the channel pattern is itself checked on a literal, a parameter expansion, an anchor and an issue number.
Not covered: the post's delivery (`tests/briefing/*` and `tests/dm.sh` do it) and the web docs, whose `#id` selectors are not channels.

### `tests/release.sh`: the one retry of GitHub's merge queue (Thu Nov 26th 2026)

The path guarded: a PR dropped from the queue because the merge group failed its required checks (most often a flaky test) waited for a hand re-release; `release.sh` now queues the same head once more. A wrong answer queues a PR that must not go in (moved, conflicting, a draft, red), queues for ever, or hides the failed run.
Covered, against the fake `gh` (it now serves a removal per pass, a merge group commit's own check runs, the re-read of the PR, and a queue answer or an enqueue refusal for the n-th ask): the retry and then a merge, with the log and the one report naming the failed run, its url and jobs; a second such drop, naming both runs, with no third try; the second pass never reading the first removal as its own; a later failure after the retry (another removal reason, a refused enqueue, a close, a deploy) still naming the first run; each case that is never retried (`docs/merge-queues.md`, *The one retry*), counted by the enqueue calls; and that no line before the last holds `done:` or `FAILED`, which log waiters stop at, a job name holding them included. A fake `sleep` keeps these cases free of real waiting.
Not covered, and why: GitHub's real timeline and check runs (the shapes were read from real removals), and the queue itself.

### `tests/dm.sh`: +2, 233 (Thu Nov 26th 2026)

A signal that lands as a hidden prompt of `sala dm --set-token` is about to read. Kept because the command could outlive SIGTERM with the terminal's echo off, waiting at a token prompt until a line was typed.
Checked, in a pty, for both prompts (every app, one app): a preloaded `read()` raises SIGTERM the first time it is called on a line-mode terminal with nothing queued; the command ends, exit 143, echo on, nothing stored.
A command that never reads the empty terminal leaves no mark, and the driver sends the signal itself a second after the prompt; so a bare `read` is probed first, and the suite fails when the preload does not reach it
(shown with the preload's `read` renamed: the two checks then pass, the probe fails). Both checks were shown to fail on the previous `lib/dm.sh` (the driver's 30 s deadline, echo off);
the timing-based SIGTERM check passed on it in the same run. The driver's deadline now says which stage it was in (no prompt, lines left, signal sent or raised) with the echo flag, process state and wait channel.
Not covered, and why: a signal during the second read bash makes after a Ctrl-D typed in the middle of a line.

### `web/tests/test_waiting_ui.py` new, 21: a waiting message on the page (Fri Nov 27th 2026)

The path guarded: no page used the outbox, so a message typed into a busy pane showed *Queued* after a 60 s guess, dimmed, with nothing to press. A wrong page now draws a message twice or loses its bubble, offers Cancel where the server cannot take it back, or says it was cancelled when Claude had read it.
Held (a headless Chromium; the fake session has no pane, so a message "in the pane" is the outbox answered in the page): one dashed state with Edit, Cancel and no time; the reason while Claude asks, no reason for another menu, the hidden buttons under both, and for an upload or a slash command; Cancel, Edit and each refusal's words, with no button left on a message Claude had read; what waits below the working mark (and above the question card), what arrives above it, a retried message at the end; delivered, withdrawn and the transcript's copy; a failed message withdrawn before Retry, and a send with no answer keeping its id; nothing wider than 360 px. Against the real server: a reload draws a held message again and Cancel withdraws it; a message to a sleeper is held by the server, wakes it once and a reload follows the same wake.
Changed with it: the dedicated chat's working mark stands above a waiting bubble (`test_chat_layer_ui.py`); the tests that stand in for the send answer the outbox too (`web/tests/send_stub.py`), and the page-held sleeper tests send a `!` command, which the server never holds.
Not covered, and why: the buttons against a real Claude Code through the page (the take-back itself: the entry below), the stream's `outbox` event in a browser (the tests call the same function), a second device.

### Taking a queued message back: `web/tests/test_outbox.py`, `test_outbox_send.py` (Fri Nov 27th 2026)

The path guarded: Cancel and Edit answered "too late" for every message already typed into the terminal, read or not. A wrong take-back loses a message, types one twice or changes their order.
Held (made-up pane and transcript lines): the reading of the queue lines; Cancel and Edit of a queued message with the others typed again in order; a multi-line message typed again as it was; refused with nothing pressed for a dialog, an input line that cannot be cleared, a queue that is not sala-web's or holds an upload, and a queue Claude already took; the input line cleared and kept first; a turn ending during the take-back (neither lost nor typed twice); an Up that takes nothing back, one that cannot be confirmed (failed, text kept, nothing typed) and one sala-web did not press.
Checked by hand on Claude Code 2.1.332 in a session of its own on a private tmux socket: one and several queued messages (multi-line, long, Korean), 30 queued, text already in the input line, a permission and a question dialog (refused, nothing typed), a message Claude had read, and 10 turns ending around the Up (count, order and an empty input line right each time).
Not covered, and why: a real Claude Code in the suite; a Claude Code notice in the queue on a real CLI (whether an Up leaves it queued is not checked there); the queue lines of another CLI version (a shape not recognised is not acted on).

### A take-back while a queue line is late: `web/tests/test_outbox.py`, `test_outbox_send.py` (Fri Nov 27th 2026)

The path guarded: Claude Code writes a queued message's line seconds after the Enter. An Up pressed before it pulled that message into the input box with the others, and sala-web cleared the box and typed again only what the lines named: the message was lost and still shown as waiting, and it kept every later one from being marked delivered.
Held (made-up pane, transcript lines written late or never): no Up while a message just typed (by the outbox or the plain send) has no line, with a short wait for it; two cancels in a row, and an edit; a message the box shows and no line names typed again; text in the box that is no message kept as failed and logged; a box not read whole (scrolled, a folded paste that does not pair off, no box) left as it is, its messages failed with their text, a notice that the taken-back one may be in it too, and nothing typed over it; an unmatched older message not blocking a newer one.
Folded pastes (a long paste drawn as `[Pasted text #1 +5 lines]`, or `[Pasted text #1]` for one long line) and queues taller than the box: a cancel or an edit of one message among several (6 and 41 lines, equal line counts, one-line messages past 800 characters, folds beside open messages, blank lines, tabs, line breaks at either end; past 7 and past 17 rows, the view beginning at a message or inside one, folds in view and out of it) leaves the others typed again as they were, in order, and what a box with rows out of view showed is logged; the box is left alone for other text beside a fold or at the end, a further paste of the same size, a count that differs, rows out of view below, a message in view that is not whole, a message with no `popAll` line, a tall box ending in folds alike, with one more pasted and with none, and pasted text that reads as the end of a folded message and fills the view; no Up into a box that does not read empty just before it. The fold limits (800 UTF-16 units, a tab as four spaces; 2 line breaks) and where the view of a tall box sits were measured by hand on 2.1.332.

### `web/tests/test_outbox.py` new, 23; `web/tests/test_outbox_send.py` new, 32 (Fri Nov 27th 2026)

The path guarded: a message sent from a sala web page while the pane could not take it was held in the browser (`salaweb.held`), so a reload, a second tab or a phone lost it or sent it twice, and a message behind a draft in the terminal's input line was refused. The server now keeps the list (`outbox.py`, the outbox block of `app.py`): a message goes in at once when the pane can take it, mid-turn too, else it is held, with the reason, and goes in when the pane can, in order, once. Text found in the input line is not the owner's: it is cleared with the keys the page's Replace uses, kept in `<state dir>/outbox-cleared.jsonl`, and the message goes in; only a line the keys cannot empty holds it. No page calls the new routes yet and `POST /api/s/<pid>/send` still refuses a box with text as before; only the outbox clears it.
Held: `test_outbox.py` (no tmux): the store (one entry at the end, a repeated `cid` is the same message, the file written whole at mode 600 in a folder at mode 700, an odd session name never a path, a corrupt file read as an empty list, a message left `typing` by a stopped server failed with its text and never sent again, only the oldest held message tried and the others told they wait, withdraw only for held and failed, old ends dropped and work kept, an update that changes nothing no new version), the transcript matching (a user line, a joined line, a path or an image chip before the text, the pasted-content wrapper, `queued_command` lines, nothing earlier than the send, a lost message only with its enqueue line and in first-in-first-out order) and the cleared-text log (the record, the mode, the whole text, the newest whole lines kept past the size). `test_outbox_send.py` (the routes and the sender against a made-up pane, nothing typed anywhere): typed at once and `queued`; held for a dialog, no input box, a sleeping session or an unlisted one, nothing typed and nothing pressed, then sent once and in order; a draft cleared and logged and only the message submitted (also a draft of several lines, two messages over one draft clearing it once, the dim suggestion neither cleared nor logged, a line the keys cannot empty held with its text and typed into never, then sent once it is empty); a lone option number or `esc` passing over a dialog; a `!` command refused by the outbox route; cancel and edit (edit rejoins at the end); the list after a restart; a lost message sent again only with the enqueue line, one the transcript shows delivered not, one with no evidence left queued; a pasted message the Enter did not take submitted only while the box holds exactly it. The tests of the existing send, dialog and page paths are unchanged: a plain send over text is still refused with its text.
Not covered, and why: a real Claude Code taking the keys (the clearing was measured by hand on 2.1.332 in a pane of its own on a private tmux socket, a one-, two- and three-line box, nothing submitted; the tests use a model of that box), the live dim suggestion Claude Code draws after a turn (the fixture is a capture of it; a fresh pane showed none), the CLI's own queue lines beyond the shapes in the tests (a shape not recognised is not acted on). The Up-key take-back and the page's side came later: the entries above.

### `web/tests/test_turn_state.py`: new, 34: the wheel means a turn in progress (Thu Nov 26th 2026)

The path guarded: the web app's wheel, busy dots and "working" words took the registry's `busy`, which the CLI also writes while only background work runs after a turn ended, so a session waiting at its prompt read as busy and out of reach. `turnstate.py` reads the transcript for such a row (`web/README.md`, *The wheel: a turn in progress*). The worse wrong answer is hiding a turn that runs. Made-up transcript lines and registry rows in the shapes of CLI 2.1.332; no tmux, no browser, nothing outside pytest's temp folder is written.
Held: each shape that ends a turn reads `idle` (a `turn_duration` line, also with lines after it that say nothing; an interrupt, at a tool call or not; an API error; a slash command the CLI ran by itself and a compaction after the end; the CLI's own empty reply); each shape of a running turn reads `busy` (a message just taken, another session's message, a task notification, a long silent tool call, a reply whose end is not written, a Stop hook's follow-up, a compaction in the middle, a slash command that prompts or is not answered yet, a local command run during a turn, a message after or with an interrupt); `waiting`, `shell`, `idle` and an unknown status are untouched; unsure stays `busy` (no transcript, an empty one, nothing that says either way, a line half written, an end further back than a look reads); a row that has only just turned `busy` after the end is believed for 30 s; a growing transcript is followed from where the last look stopped, a command whose two lines arrive apart is still one command, and a replaced file is read whole; a parked pane's job is judged by the job's own transcript; and `/api/sessions`, the Overview's rows, the stream's read (`find_session`), `/api/chat` and `/api/chat/thread` give the same answer.
Not covered, and why: a real CLI writing a real registry row and transcript (the lines are made up; under a CLI that writes none of the end shapes the registry's answer stands), and the page's drawing, which takes the status as before (the browser tests).

### `web/tests/test_chat_boot.py` new, 43; `web/tests/test_chat_boot_ui.py` new, 57; `web/tests/test_chat_session_view.py` +1 (Thu Nov 26th 2026)

The path guarded: a load of the chat session's address painted the page with no session first ("Select a session", "Pick a session on the left.", in English whatever the saved language) until `app.js` had read its lists, and could show the session's bare name before its label came. `static/chatboot.js` hides the two from the first paint on that one address. A wrong answer flashes another view on it, leaves a header or a thread blank, or changes another session's load.
`test_chat_boot.py` (the server, and node): with no chat session set, or a value that is no session name, the served page has no trace of the script; with one, exactly one versioned script in the head names it, nothing else of the page differs and the label is not in the page; the script is served `no-cache`; the terminal page does not take it; the media queries, storage key, placeholder, body classes and ids it reads agree with `app.js` and `index.html`, and it writes nothing into the page's elements; which loads are held and when the page is let go (the two functions), and the whole script against a stand-in page: held until the label, let go on not running, asleep, the Overview, another session, an uncaught error (not a file that failed to load) and the 10 s and 30 s limits, and doing nothing on every other load.
`test_chat_boot_ui.py` (a headless Chromium; a frame recorder installed before the page's scripts reads what is visible in the header's name and the thread, with the first end-of-body script, the reads and the stream held back; English and Korean, 1280 x 800 and 390 x 844): the address opened directly, through `/chat`, reloaded, and reached by a launch with no address (a phone, the installed app) whose last view was the chat shows nothing, then the loading line in the page's language, then the chat under its label, with no sideways scroll (also at 360 and 320); the Overview, New session, Search, a wide browser's and a phone's launch to another view are not held and still paint the served markup first; another session's sequence of what is on screen is the same with a chat session set as with none; not running, a launch to a chat session that is gone, asleep, a failed read of the sessions, a failed `api/chat` (the name shows after 10 s) and a script that throws each end on the page as it is without this; going to the chat inside the page, from another session and from the Overview, shows only where it came from and the chat.
The same file's last section guards the second thing that showed on that load: In motion and the kept-back switch painted above the loading line, then scrolled out of view as the thread arrived (one rule in `style.css`). With `api/chat` answering at once and the thread late, no recorded frame has the loading line and those rows together, while the strip is on and the pinned part is drawn (the one line; on a load, a reload and a thread that never arrives also the bar of two tabs, both tabs in every such frame), on a load and a reload (1280 x 800 and 390 x 844), a switch inside the page from another session and from the Overview, a sleeping chat session (its conversation read, or the read failing) and a thread that never arrives (also at 320, where the rows stay away); with a long thread in, the view is at its end with the rows above it and at the top they are under the pinned line; a sleeper's note and "no messages" show them; the other session has none of the three, in the switch back and in the comparison with no chat session set. `test_chat_session_view.py` holds the rule's selector to the two places `app.js` writes the loading line and to the strip standing right before the thread in the markup.
Not covered, and why: a real phone's network (the delays are staged), and anything painted before the first animation frame callback runs. The browser tab's title and the side panel's row can carry the bare name until `api/chat` answers, which no test holds. The rows above the second loading line of a Search result opened far back in the chat are neither hidden nor tested.

### `web/tests/test_send_fill.py` new, 39; `web/tests/test_modbox.py` +26; `web/tests/test_tmuxio.py` +15; `mod/tests/register.test.ts` +5; `web/tests/modsock.py` extended (Wed Nov 25th 2026)

The path guarded: sala-web's Send judged the prompt box by finding it on the pane's screen, and the screen misread it three times (a scrolled box, a placeholder, a two-label top rule), so a Send refused or left a pasted text unsubmitted. A pane whose in-session mod can fill the box now has the box judged by the box itself (`$.prompt.fill`), and the screen only refuses when it positively shows a dialog or an overlay. A wrong Enter would send the owner's own text, answer a dialog or save a model picked in the model picker, so every doubtful answer must refuse or clear.
`modsock.FakeMod` now speaks `fill`: a model of the CLI's box (`fill_mode`: `unknown` (the default: a mod older than the verb), `ok`, `silent`, `badjson`, `notfilled`, `altered`, `chip`; `dialog=True` refuses as the CLI does under a typed dialog), which drops zero-width characters, NUL, BEL and ESC and turns CRLF to LF as the CLI does, and `watch_enter` follows the keys the fake pane records: each Enter submits the draft (trailing whitespace dropped) and empties the box, unless `swallow=True` (an overlay took it).
`test_send_fill.py` (the send path, a private tmux server, as `test_send_modbox.py`): a clean fill presses Enter once, pastes nothing and the box empties, on a screen with no box, a box and a quoted numbered message above a box; a 6-line message goes in whole with no chip; quotes, backslashes, a tab, Korean, an emoji and 5 KB survive the payload file; trailing whitespace, zero-width characters, CRLF, BEL and NUL are what the CLI strips and are no mismatch; leading spaces are kept; the mod's `dialog` refusal refuses with nothing typed, also when the screen draws a box (the typed dialogs leave it drawn) and still takes a lone option number; the three overlays the mod does not refuse (the model picker, the history search, the transcript view) are refused from their screens with nothing typed and no Enter; a box that comes back altered, not filled or as a chip is cleared and refused with no Enter; an Enter an overlay swallowed clears the box, answers the paste path's 409, presses Enter once and never twice (also for a Retry); a fill that goes unanswered clears and refuses; an old mod (`unknown`, or silent for the bounded wait) and a pane with no mod paste exactly as before; a `!` command, a file and a text over 16000 characters are pasted, the mod asked nothing; a draft the screen also reads, one it cannot (a chip, an image marker, owner words) are refused with their text; Replace clears a draft the screen cannot see and sends, and refuses a changed one with the new text; a Retry of the message in the box presses Enter once with no paste, another message is refused with the draft; a second send is still a duplicate. Mutation checks (each makes the tests fail): the mod's dialog refusal ignored, the compare of the box's text with the message dropped, the swallowed Enter not detected.
`test_modbox.py`: `fill` puts the text in and says what the box holds; the empty insert changes nothing; a dialog is passed on with the draft untouched; the text is never on the socket line; the payload file is owner-only and gone, also when the mod never answers; a mod without the verb, a silent one, bad JSON, no stamp, a stale or version-0 stamp and no registry row are None and, where there is nobody to ask, nobody is asked; an unknown mode and a text over the limit are never asked; a reply of the wrong shape is None; `normalize` for CRLF, CR, ZWSP, NUL/BEL/ESC, trailing whitespace, leading spaces, a tab and NFC. `test_tmuxio.py`: `overlay` on screens captured from a real Claude Code 2.1.332 (`capture-overlay-model-picker.txt`, `-history-search.txt`, `-transcript.txt`) and on every other fixture (no overlay), on a screen with no box, a quoted numbered message and a quoted footer line higher up, and a footer wrapped onto two lines. `mod/tests/register.test.ts`: the `fill` verb reads the payload and removes it, the empty insert, a refused fill, five bad payloads and a missing mode.
Not covered, and why: the mod's `refusal: "dialog"` itself (the test kit's engine strips a cause a hook writes, so it was read in a real pane: `/status` and `/model` refuse, Esc-Esc and the permission dialog were measured earlier); a real Claude Code through sala-web in CI (it was run once by hand in a private tmux server with a scratch config folder and the mod loaded: a 2-line and a 6-line message with a zero-width character and trailing spaces reached the transcript equal to the sent text after the CLI's own trimming; with the model picker, the history search and the transcript view open the send was refused with nothing typed and the model unchanged; with the screen check switched off, Enter under the transcript view was swallowed and the text was cleared with nothing submitted; under `/status` the send was refused; a draft the owner had typed was refused with its text and a Retry of it pressed Enter).

### `web/tests/test_modbox.py` new, 19; `web/tests/test_send_modbox.py` new, 26; `web/tests/modsock.py` helper (Wed Nov 25th 2026)

The path guarded: a message pasted into a pane and never submitted, because the screen reading could not find the input box ("missing": a scrolled box, a layout the reader does not know) and Retry was refused too. sala-web now asks the pane's in-session mod what the prompt box holds, and presses Enter only when that is exactly the message; a wrong Enter would send the owner's own text, or answer a dialog, so every other answer must still refuse.
`modsock.FakeMod` is the mod's stand-in (a real unix socket that takes the request line and writes the reply file, a registry row, the presence stamp; one short temp folder, locked while it runs and removed at close). `test_modbox.py` (the Python client): the text comes back exactly (trailing spaces, indents, newlines); an empty box is `""`, not None; every failure is None and, where there is no mod to ask, nobody is asked (no stamp, a version 0 stamp, a stamp from before the process started, a stamp for another session or not `present` or not JSON, no registry row, a socket that is gone or a plain file); a silent mod, a reply that is not ok, a reply that is not JSON; the stamp in the state folder when `XDG_RUNTIME_DIR` is unset; a late reply is taken inside the wait and not after it, and the wait is bounded; another request's reply file is not taken; the reply file is removed; the event loop keeps ticking during a silent wait; a stamp 1 s before the process start still counts (2 s of slack, as the shell side has).
`test_send_modbox.py` (the send path, a pane on a private tmux server that redraws a screen without a box after the paste): missing and the mod's text is the message presses Enter, logs it without the text and answers `confirmedByMod`; whitespace differences (indent, wrap, blank lines) are not a difference; a pasted-text chip, an image chip, a head or tail of the message, more than the message, the owner's words plus it, an empty box: each refused as before (pasted, no Enter) and logged; no stamp, an old mod, a stale stamp, no mod at all: refused, nobody asked; a silent mod: refused after the bounded wait; a mod that answers badly: refused; a dialog on the screen: refused and the mod is not even asked; a box the screen can read, and a box that holds text before the paste: unchanged, the mod never asked; a file path and text compared as pasted, an image's chip text refused; Retry with no box on the screen presses only Enter when the mod's box is the message (and nothing is pasted twice), is refused when it is not, when a dialog is shown, when it carries `replace`, with no stamp, and a plain send with no box never asks the mod.
Not covered, and why: a real Claude Code (the prompt box's text for each state was measured once by hand on 2.1.332: plain text and a two-line paste equal what was pasted, trailing spaces kept; a four-line paste (a three-line one stayed whole) and an attached image come back as `[Pasted text #N +M lines]` and `[Image #N]`; shell mode drops the `!`; with the model picker open the box's text is still there), a real mod answering over a real messaging socket (the stand-in speaks the documented lines).

### `tests/backlane.sh` +29 checks (2 changed), 251; `tests/sleeping.sh` +1, 107, none retired: the back agents' rule moves sleeping agents on paper, and a new back agent starts on the home lane (Wed Nov 25th 2026)

Two gaps in the rule. Every step skipped a sleeping agent (the move list dropped every session `no_relaunch` answers for, a sleeper included), so a sleeper stayed on whatever lane its row held and woke there, off the lane the rule had put the others on. And a back agent spawned while the rule had the others at home took the default lane, which is not the home lane. Now the move list keeps a sleeper (a name in `SALA_NO_RELAUNCH` and sala's shell session are still left alone), the same `sala op lane` writes its lane row and relaunches nothing, the outcome and dry-run lines name it ("N sleeping: recorded only, they wake on the <lane> lane"), and a new back agent spawned while the rule is on takes the rule's lane, the home lane at home. Kept because a wrong answer wakes an agent on a lane at its limit or on a lane that cannot run its model, relaunches a conversation the owner put to sleep, moves a pinned or Fable agent against its rule, or queues a sleeper again at every pass.
Fakes only (a sleeping marker and a pane-map row in the suite's own state folder, the fake `salamander` that records and applies the lane move). `backlane.sh`: a sleeper on the home lane at step 1, on aws-platform at step 2 and on bedrock at step 3 is in the one operation with the live agents and the line names it as recorded only (the dry run too, which queues and writes nothing); its row follows; a repeat pass, a row not yet written and a later catch-up queue it at most once and never wait for it; no revive, recycle, restore or wake is ever queued; a sleeping pinned agent is held out and named, a `SALA_NO_RELAUNCH` sleeper is left, a sleeping Fable back agent stays where the target cannot run Fable and moves where it can, a sleeper with no pane is not listed, a dormant target sends it to the fallback with the others; for front agents the front step, step 3, the front catch-up and the front home catch-up take a sleeper the same way, a sleeping Fable front agent gets the model swap of a live one (its model override and home lane recorded, nothing relaunched) and a pinned one is named; spawn at home takes the home lane and the dry run says so, with `--lane`, a front agent and a side session untouched and a dormant or not-ready home lane leaving the default lane. `sleeping.sh`: the plan of `sala lane <lane> <sleeper>` says "recorded only, nothing relaunched" and holds no revive. Not covered, and why: the launch line of a wake (read from the code: `resume_cmd` reads the lane table; no check here), and the operation's own run of a lane move (`tests/lanefallback.sh`).

### `tests/jobalert.sh` new, 59; `tests/webinstall.sh`, `tests/neutral-install.sh` and `tests/sleepshow.sh` changed (Mon Nov 23rd 2026)

The path guarded: a scheduled job that fails and nobody knows. A job's `OnFailure=` starts `systemd/sala-job-failed@.service`, which runs `sala job alert failed UNIT` (a marker file and one `client.py job-failed` call);
the job's `ExecStopPost=` runs `sala job alert ok UNIT` after every run, which posts `client.py job-ok` only for a success that finds the marker. systemd is played by the suite from the shipped unit files (the job's
`ExecStopPost=` lines, then, after a failure, the template's `ExecStart=`, with `%n`, `%i` and `%h` filled in), with a stub `systemctl` and a stub client that takes exactly the two argument shapes and refuses on demand, in a
temporary tree. The checks: `add` writes both lines once each in the right sections and says when the template is not installed; a failing job posts exactly one `job-failed <unit> <host> <ISO-Z time> <project>` (the time
is the one systemd reports, not the clock) and drops the marker; the failing run's own `ExecStopPost=` posts nothing; a second failure posts a second line; the next success posts one `job-ok` with the time of the success and
removes the marker; two green runs with no marker post nothing and start no python (a `python3` shim on the path never runs); a unit with no `X-Project=`, or one that is not `scope/project`, posts a single `-`;
`SALA_UNIT_PROJECT_MAP` and a unit only in the system folder are read; a refusing client leaves the template unit, the helper and the job at exit 0, a refused `job-failed` still drops the marker, a refused `job-ok` keeps it
and the next success posts it, no client means no marker and one log line, an unwritable state folder still posts; a unit name with a slash, an unknown verb and a non-success `SERVICE_RESULT` are refused or ignored;
`sala job set-alert` adds the two lines and nothing else (idempotent, `--quiet`, a flow-pr repo only through a worktree, a rendered unit refused); the text function on blank lines, no trailing newline and another `OnFailure=`; every shipped service that has a timer carries the two lines once and `sala-unit-gaps` (no timer) none; `install.sh` links the template into the user unit folder and reloads once, a second run does nothing, a copy is replaced by the link, nothing is enabled, disabled, started or stopped, and a failing reload only warns. `webinstall` and `neutral-install` used to assert that a plain `install.sh` touches no unit folder and calls no `systemctl`: they now allow exactly the template link and the one `daemon-reload` and still assert that no web unit is written; `sleepshow` pins `contract-version: 53` (interface 36).
Not covered, and why: a real systemd running the units (a suite never uses a live user manager; `systemd-analyze verify` and a transient `ExecStopPost=` showed `SERVICE_RESULT` = `success` and `exit-code` once, by hand),
and stackshot's side of the two verbs (not built when this was written; the stub stands for it).

### `tests/inboxorphans.sh`: new, 29; `tests/nomaster.sh` +4; `tests/ledger-recycle.sh` +13 (held keys no ledger row names; `sala reboot --status` of an older unfinished run, Mon Nov 23rd 2026)

The path guarded: a pane whose inbox stays held for good. `inbox_hold` writes a pane's keys into stackshot's `held-msg.txt` and `held-hub.txt` and a row into sala's ledger, and
`inbox_release_stale` freed a hold only through its row. The two live in different folders, so a host move, a restore from backup or a half-failed release left keys with no row; one box had 16 such keys and an empty ledger, and about 97 queued lines for 17 sessions went undelivered for hours. `inbox_release_orphans`
(called by `inbox_release_stale`, so by every `watch` tick) now frees a held key that no ledger row names once sala has seen it unaccounted for 10 minutes; the held files carry no times, so the
first-seen time of each such key is kept in a state file. Stackshot's reboot resume writes only its own `held-resume-msg.txt` and `held-resume-hub.txt`; sala never reads, writes or frees them.

- **`inboxorphans.sh`** (new suite; isolated HOME, a temporary hold folder and ledger, never the real ones; the clock faked by pre-seeding the first-seen file; no tmux). A key with no row: the first pass only notes it
  (the epoch of that pass is stored), seen 594 s ago it stays, seen 601 s ago it is freed from BOTH files and reported, a young key beside it stays held and noted, and the freed one is no longer remembered. A key in
  one file only is freed too; nothing left to remember removes the first-seen file. A row accounts for its uuid and for its name (a row that names the key only as the name, or only as the uuid), young or two
  hours old: such keys are untouched, drop out of the first-seen file, and the ledger is not edited. The row path is as before (an old row frees its uuid and name and leaves the ledger, a young one stays, nothing counted as
  unaccounted), and `inbox_release_stale` with an empty ledger frees an old unaccounted key. A key that left the held files is dropped from the first-seen file and never freed; with nothing held the file goes. A second
  pass frees nothing, and the same key held again starts its wait over. A first-seen time in the future (the clock stepped back) frees nothing and is brought back to now. A missing hold folder is a no-op. A key with a space,
  brackets and a star is freed exactly, a garbled ledger line harms nothing. The hold lock: with another process holding it the sweep waits (nothing freed yet) and runs once it is released; the lock is free afterwards and no
  temporary file is left in the hold folder or the state folder. A `held-resume-msg.txt` and `held-resume-hub.txt` in the same folder, holding keys with no ledger row (one also held by sala), are byte-identical after `inbox_release_orphans`
  and `inbox_release_stale` ran over sala's own old keys (one assertion).
- **`nomaster.sh`** (the watch tick): with nothing held the watch log has no `inbox:` line; with one key seen 700 s ago and one 20 s ago the tick frees the old one from both files and logs exactly one line with the count
  and the key, the young one stays, and the next tick logs nothing.
- **`ledger-recycle.sh`** (`sala reboot --status`): a state whose step is `rebooting` (or `pause`, `drain`, `flush`, `dry-resume`), with no marker and last written before this boot, ends its line with ` (an older run that did not
  finish; no reboot is waiting)`; the state file's content and mtime are unchanged by `--status`. The line is as before with the marker present, with a state written since this boot, and for the finished steps
  (`booted`, `boot-waiting`, `halted`, `done`, `resumed`) of an old state.

Not checked: stackshot's side (a poll after the release), and a real host move; the watch's other steps in the tick.

### `tests/bgagents.sh`: +34, 305 (Mon Nov 23rd 2026)

`sala bg-agents` put a project it could not start to the owner as a decision item, and the item blamed a cause the job had invented (a refused listing was told as "the project is hidden on the board"
although stackshot had said the label was a name, not a session id). A failed start is a fault in the job or its setup, not a decision of the owner, so the default route is now a report to sala's builder
session (`SALA_BGAGENTS_REPORT_TO`, through the client's `message` verb), and both routes carry the last real error of the attempts (`last_error`), cut to a sane length, never a guessed cause. The path
guarded is the one the job exists for: a project left without its background agent while the only notice goes to the wrong reader or says the wrong thing, so the fault is never fixed. The existing
raise checks run under `SALA_BGAGENTS_RAISE=ask` (the old route, kept behind that setting) and three of them now expect the real error in the item. The new checks, each failing on the code before: a
403 given up after the cap sends ONE message to the named session with the project, agent, attempts, the stackshot error and the reset command, files no question and reads no subject prefix; a second run
sends nothing; `--reset` and a new give-up report again with a new id; the error is cut to 300 characters on one line, and an entry from an older ledger gives its last outcome; a retire needed, an
unplaced session and an unknown liveness are each reported in their own words; a live session is not reported; a refused sending says `report needed`, exits 1, waits out its own back-off and retries with
the same report id; no client or no target says so; no target set (unset or empty) says so and sends nothing; `--dry-run` sends nothing; a bad `SALA_BGAGENTS_RAISE` or target is refused (exit 2); `ask` files the old item.

### `tests/bgagents.sh`: +9, 271 (Sun Nov 22nd 2026)

Five fixes to the placement read-back of `sala bg-agents`, each with the check that fails without it. (1) `roles.json` is read for its role too: an entry for the right project with the role
front no longer places a back agent. (2) The registry answers a renamed session's old name with the renamed session's row, so a row whose own name is not the session's places nothing. (3) A
session that was already on the project's map (no listing made) and is not placed, once it has left the want list, still owes its board item and its next attempt: a filing that failed or was
deferred is tried again, is not lost to the ledger's clean-up of absent projects, and once raised is not filed again. (4) The registry command of each read gets the time left to the read-back's
deadline, not a fixed half minute, so a slow last read ends the wait at the deadline. (5) The back-off of a failure that came after a wait (the listing, the start, the read-back) counts from the
failure and not from the run's start. The suite's registry stub can now answer with another name and answer slowly from a given read on (`row.name`, `row.sleep`), and `roles` takes a role.
The path guarded is the same session count as below: a project whose background agent is counted as started, or never reported, while the registry and stackshot disagree about it. The back-off
checks of the earlier cases now allow the few seconds the run itself took (the clock of a failure runs on with the process).

### `tests/bgagents.sh`: +19, 262 (Sun Nov 22nd 2026)

`sala bg-agents` counted a start on liveness alone: a pane that was up counted even when the project did not hold it. A start now counts only when the session is placed in its project
three ways (stackshot's project record lists it as a back agent, `roles.json` has a live entry for it on the project, and sala's registry row carries the project and the role back), read
again until a named deadline (`SALA_BGAGENTS_PLACE_WAIT`; the record and `roles.json` are rewritten about every five minutes). The path guarded is a session count: a project whose
background agent is "started" in the ledger and on the board while the registry and stackshot disagree about where it lives, so nobody is told and the project has no agent it can reach. The
suite's spawn stub now places the session the way a real start does (`place.skip` leaves one link out) and its liveness stub answers `--json` with the registry row. The checks: all three agree
(the start counts, no post, no item); each link disagreeing alone (the record, a record that lists a front agent, roles.json, roles.json with the session not live, the row's project, the row's role),
each failing the attempt with its own reason, no start counted, the back-off of any failure, the pane left running, one Slack post and one board item; two links disagreeing (both named, not the
third); a stale, an unreadable and a missing link failing the attempt (a link that cannot answer is never a pass); a link that lags and catches up inside the deadline (waited out, no failure) and
one that never does (fails at the deadline after repeated reads, one post and one item for the attempt, not one per read); the next attempt after a reset counting the start once the links agree;
no alert command, and a refused post, each changing nothing else; `--status` showing the project as started but not placed. With the read-back replaced by "always placed" (liveness-only counting)
sixteen of the nineteen fail (the three that pass are the ones where all links agree, the bare-slug roles entry and the retry, which a liveness-only count also passes).

### `tests/box.sh` new, 31 (Sun Nov 22nd 2026)

New for `sala box SESSION [--json]` (`lib/box.sh`), which prints what is in a pane's input box as `empty`, `suggestion` or `typed`. Kept by the rule's first bullet: the loss it guards is an unsent draft. A session that
reads a pane with a raw `capture-pane` sees Claude Code's dim suggested prompt exactly like typed words (the capture drops the attribute), and takes it for someone's text: it refuses, quotes it, or relays it as theirs.
The suite checks the helper `dim_from_capture` on captures with the attributes (12: a suggestion alone, a span ended by SGR 22, one with no reset, typed text with a dim completion, a dim part then typed text, two spans,
a shell-mode placeholder, a dim notice outside the box, an old dim line above the box, no box), each also asserting what `draft_from_capture` returns, which this change leaves as it was. On a fake claude pane in a private tmux server
it checks the three states as text (6, with the read-only proof: the screen as it was, no key reached a pane, nothing written under HOME), as `--json` (5, a quote and a backslash parse back), and the refusals (8: a session that
is not live exits 2, a pane with no claude exits 3, usage, an unknown option, two names, `--help`). Shown to fail on a mutation of each kind: with `draft_from_capture` made to keep dim text (the dim handling off) the suggestion and completion checks fail in both groups, and with `sala box` calling a suggestion `typed` the suggestion check fails as text and as `--json`. Added for the placeholder whose first character is the cursor cell: 10 helper checks (the capture as tmux writes it with `ESC[0;2m`, SGR 27 and 22, SGR 0, a cell both dim and reverse, a dim span opened by `0;2m`, the cursor after and inside typed text, the cursor on a dim completion, a colour's own 2) and the verb as text and as `--json`; with the old reader the placeholder reads `typed` in each of them.

### `tests/bgagents.sh`: +0, 243 (Sat Nov 21st 2026), the last pass

Twelfth review pass of `sala bg-agents` (test-only; no check added or removed), on three more points of a second opinion, each checked by a run. (1) A gate that the clock opened was only noticed by a second look at the gate file after the wait loop, so a gate removed in
between went unrecorded. The expiry is now set in the branch that ends the wait by the clock, as the hold loops set the reason (shown with the gate bound at 2 s and a pause after the loop: the previous stubs recorded "gone", the new ones record "gate-expired"); that race
was harmless for the verdict (the hold file is removed before the gate, so "gone" was true at the look) and is fixed for the record. (2) A stub abandoned after a setup timeout was sent SIGTERM, which a stub that traps or ignores it survives, leaving the helper's `wait` blocked;
it is sent SIGKILL by its PID (shown with a stub that ignores SIGTERM: the previous helper never returned, the new one reports at once). (3) The prefixes stub truncated its stamp file before writing the time, so a kill in between left an empty stamp and failed a correct
timeout; each stamp is now written to a temporary file and renamed over the real one (shown with the old way and a 600 ms gap between truncate and write: the check failed in all eight runs; the renamed way leaves the previous whole stamp). Earlier entries stay as they were.

### `tests/bgagents.sh`: +0, 243 (Sat Nov 21st 2026), the pass after

Eleventh review pass of `sala bg-agents` (test-only; no check added or removed), on four points of a second opinion, each checked by a run or by reading the code. (1) A stub's gate opened itself after 30 s while the helper waits up to 60 s for a signal, so a stalled
runner could let the stub record "present" before the removal and fail the check for the wrong reason (shown with a gate of 2 s and a 4 s stall: the previous stubs gave "present" and a failed check; now the stub records "gate-expired" and the helper reports a
setup failure and judges nothing). (2) Both signal-timeout paths waited, unbounded, for the stub they had given up on; the stub is now the background job itself (no subshell around it), and a stub that never signals is killed by its PID and reaped before the
setup failure is reported (shown with a stub that sleeps forever: the previous helper never returned, the new one reports at once). (3) The prefixes-read check used a 20 s cutoff, so a hard-coded 10 s timeout in the job passed it; the stub now records its start and its
last sign of life on its own clock, and the check requires the read to have been let live under 5 s (shown with the job's timeout hard-coded to 10 s: the previous suite passed, the new one fails with 9900 ms). (4) The wording of the previous entry for the reversed
removal order is corrected (it only holds when the hold file stays until the stub has recorded its look). Earlier entries stay as they were.

### `tests/bgagents.sh`: +0, 243 (Sat Nov 21st 2026)

Tenth review pass of `sala bg-agents` (test-only; no check added or removed; the two late-removal checks of the previous pass are counted here, since that pass's entry stops at 241). (1) The two late-removal checks removed the hold file during a
three second sleep of the stub and then sampled `holding.N`, so a test process that was stalled for more than three seconds between the removal and the sample failed the check although the order was right (shown by
running the old check with a four second stall there: it failed, the new check with the same stall passes). The stubs now take a gate file: a call whose gate file exists waits, after its delay and before its first look at the hold file,
until the test removes the gate file (at most 30 s by the clock), and then writes `looking.N` with what the hold file looked like. A helper `late_removal <ask|alive>` removes the hold file, then the gate file, waits for `looking.N`
and the check requires "gone" and "bound"; no sleep is left in it. With the gate lifted first and the hold file kept until the stub has recorded its look, the checks fail ("present") (with the two removals merely swapped and no wait between them the stub may still find the file gone, so that order is not guaranteed to fail); with the stubs' loops put back to reading the file first they fail ("released").
(2) The readiness wait ended after ten seconds and the removal followed even when it timed out. A stub that starts after that does not pass the check (it finds no hold file, enters no hold and writes no `released.N`, so the check
failed), but the cause was hidden; a stub that never signals ready, or never signals looking, is now reported as a setup failure of its own and the check is not judged. (3) Two wall-clock limits in other checks were made
wider: the prefixes read that must be cut by the one second timeout (limit 20 s, the stub's own sleep 40 s, was 3 s and 4 s) and the `--reset` during a probe (limit 10 s, a blocked reset would wait out the probe's 15 s hold,
was 3 s). The other proofs were read for the same two gaps: `need_held` already reports its own timeout and the hold proofs sample state the stubs themselves wrote, so nothing else changed. Earlier entries stay as they were.

### `tests/bgagents.sh`: +2, 241 (Sat Nov 21st 2026)

Ninth review pass of `sala bg-agents` (test-only), and a review of the whole set of overlap proofs and stubs for three kinds of gap. (1) The proofs waited for `ready.N` and then sampled whether the call was held
(`holding.N` present), but the stub writes those two markers in separate steps: a pause between them failed the sample although the calls did overlap (shown by running the old suite with a one second pause
between the two writes: all nine proofs failed with "in flight=no"). A new helper `need_held <ask|alive> N...` waits, bounded (60 s), for `holding.N` before the test acts or samples, and a call that never
enters its hold fails its check by name; every proof site and the takeover pair (both calls) use it, and `need_ask` / `need_alive` are gone. With the same pause the new suite passes. (2) Both stubs decided
why a hold ended by looking at the hold file after the wait loop, so a file removed after the clock's deadline but before that look was recorded as "released" (shown with the two stubs and a removal between the
deadline and the look: old "released", new "bound"); the reason is now set inside the loop, at the moment it sees the file gone or the deadline reached, and `released.N` is written from it. Two new checks
show both reasons: a hold nobody releases is recorded as bound (a two second filing timeout), a hold the test removes as released (board-item and liveness stubs). (3) The audit found nothing else: no other
reader samples `ready` and `holding` together, no other reason is decided after the fact, and every bounded poll is checked (`await_file` is only called through `need_held`; the twelve-call numbering check
reads its markers after `wait`). The two new checks give their calls `/dev/null` as stdin, because the fake client reads its stdin for a question and a foreground call inherits the harness's. Earlier entries
stay as they were.

### `tests/bgagents.sh`: +10, 239 (Sat Nov 21st 2026)

Eighth review pass of `sala bg-agents` (test-only). Three things. (1) The stubs took their call number by counting the lines of a log they had just appended to, after signaling: a call paused between
the two steps and another call's line made both count the same number, so the test's release of the first call's hold file would not have released it (shown by running the two steps with a
pause between them: both calls got number 2). A call now CLAIMS its number first with an exclusive create (bash noclobber, O_EXCL; `mkdir` is not used for this: the uutils `mkdir` of Ubuntu 26.04
lets concurrent calls both create the same directory, 21 to 23 distinct directories out of 24 in repeated runs) and only then signals `ready.N`; one new check starts twelve calls of each stub together
and wants twelve different numbers. (2) The overlap checks ignored a missed ready signal and never showed that the other run really ran during the call (with the hold switched off, so that the
filing finished first, the old reset-during-a-slow-raise check still passed). A missed ready signal now fails its check, and each of the nine overlap checks has a new check that proves the overlap:
the held call had signaled it started and entered its hold (`holding.N`) and was still held when the other run was done, and it left its hold because the test removed the file (`released.N` says
"released", not "bound", which the stub's own clock writes); with the hold switched off all nine of those checks fail. The nine are: a reset of another project, a reset of the same project, a second run
against a filing, a start recorded during a call, a reset during a slow liveness check, the filing mark, the takeover pair (both calls held together, call 1 released first, call 2 still held while a
third run ran), an answer overtaken by another run's start, and the failing filing after a recovery. (3) A comment that gave the hold's bound as 60 s now says it is half the filing timeout (45 s there).
The entries above that give 60 s are the record of those passes and are left as they were. Not covered, and why: whether a held call could ever outlive the stub's own clock bound on a slower runner
than any seen (the check would then fail visibly through `released.N` saying "bound").

### `tests/bgagents.sh`: +0, 229 (Sat Nov 21st 2026)

Seventh review pass of `sala bg-agents` (test-only; no check added or removed). The hold in the board-item stub counted 600 sleeps of 0.1 s, which is only a minimum for the loop (every
pass also pays a fork and the scheduler), so under load it could outrun the filing timeout. The hold now ends by the clock (bash `SECONDS`) at half the filing timeout the call has, so the job's
own timeout cannot end it first. The same review asked whether any other check decides an order by a count of sleeps or a fixed delay; eight did (a stub's `sleep` N was the only thing keeping a
run inside another's call), and all are now held by files the test removes: the board-item stub holds call N while `ask.hold.N` exists, the liveness stub holds call N while `alive.hold.N`
exists (after its answer is decided), and the overlap checks (a reset during a slow raise, the same project's reset, the second run against a filing in flight, a start recorded during a call, a reset during
a slow probe, the takeover pair, the overtaken answer, the failing filing after a recovery) release them in the order they need. What is left is a minimum elapsed time, which orders nothing: one liveness
check that takes 6 s so that the filing mark is at least 6 s after the first run's start, and the bounded waits for a stub's ready file (a miss shows in the checks after it). The takeover checks use
a 90 s filing timeout, so the window is 195 s and the second run's clock is the first one's recorded mark plus that.

### `tests/bgagents.sh`: +1, 229 (Sat Nov 21st 2026)

Sixth review pass of `sala bg-agents` (test-only; the library is unchanged). The recovery check holds the first filing with a hold file for at most 60 s, and the filing's own timeout used to be
the default 30 s, so on a slow runner the filing could time out before the second run ended; the check now runs the first filing with a 90 s timeout (longer than the hold), and the second run's clock
is the first run's recorded mark plus the window that timeout gives (195 s). One new check makes the cap bite: two given-up projects are due for a raise-phase check at the smallest cap, the first
one was also the start attempt's project, so the budget (the start-phase answer is dropped after the attempt but still charged) leaves one raise-phase check. It goes to the least recently checked
project, the first one's second check is deferred, and one item is filed, for the project that was checked. The new check fails when the raise window ignores the cap, and when the dropped
answers are not charged against it (each was tried by editing the library locally, not committed; the first also fails the existing cap and rotation checks). Not covered, and why: the hold's
60 s bound itself (a runner that slow would fail the check visibly, not silently).

### `tests/bgagents.sh`: +1, 228 (Sat Nov 21st 2026)

Fifth review pass of `sala bg-agents`. The recovery check (a second run starts the project while the first one's filing is in flight, and the first filing then fails) no longer depends on a three-second
sleep: the board-item stub holds the filing until the test removes a hold file (a bounded wait of 60 s), so the second run is always done before the first filing fails; the check was intermittent under load before.
One new check pins what the cap counts: with the smallest cap, a start attempt that fails its own check but leaves a live pane makes three liveness calls in all (a start-phase check, the attempt's own check,
a raise-phase check), so the cap counts the two probe windows and not the attempt's own check; this one does not fail on the previous code (it pins the documented behavior; the previous docs were incomplete). `docs/bg-agents.md`
and `config.example` say which checks count. Not covered, and why: the intermittent failure itself (it needs a loaded machine; the hold removes the timing it depended on).

### `tests/bgagents.sh`: +3, 227 (Sat Nov 21st 2026)

Fourth review pass of `sala bg-agents`; two of the three new checks fail on the code before this change (the new suite was run against it), the third (the second run started the project) only sets
up the second. A start that fails its own liveness check but leaves a live pane is met by a liveness stub that answers call by call (the start phase "not live", the attempt's own check "not live",
the raise phase "live"): the raise phase asks again, the project is recorded stale, and no failed-start item is filed; the old code kept the first answer and filed one for a live pane. A filing that fails
after a second run started the project (two real processes, the second one's clock the first one's recorded mark plus the window) counts no failure, sets no back-off, leaves the mark cleared and
says no board item is needed. Two existing checks were made steadier: the takeover check sets the second run's clock from the first run's recorded mark plus the window (not from its start, which a
slow first run could outrun), and the overlap checks wait on a readiness file that the stubs write after they captured the answer and the delay (the log line is written before the delay is read, so a
test could remove the delay file too early). Not covered, and why: a pane that appears between the attempt and the raise phase's own check with a real spawn (the stub answers by call number instead).

### `tests/bgagents.sh`: +10, 224 (Sat Nov 21st 2026)

Third review pass of `sala bg-agents`; nine of the ten checks fail on the code before this change (the new suite was run against it), the tenth (the first run records its item) only follows. The
overlap checks run two or three real processes with the fake clock pinned per process (the clock runs on from the pinned start by the real time elapsed, so a run's start and its filing differ
by what the slow stubs took). A run that sleeps 3 s in a liveness check and then 5 s in the board-item call is met by a second run whose clock is exactly the window (75 s) after the first run's
start: the project stays untouched (no start, "another run is filing its board item") and the first run records its item; with the mark taken at the run's start it was started. A filing that outlives
its window and fails after a retry (same request id, its own token) took the mark over writes nothing: no failure counted, the retry's mark kept, a third run still stays out, the retry's item is recorded
and the first run says its result was not recorded. A "not live" answer from a slow check is dropped when a second run starts the same agent meanwhile: one start, not two, and the log says the project was
overtaken. With no liveness command, four projects (three stale below the cap, one given up) show that the probe slots rotate: the later project's item is filed at the second run, with `probed_at`
advanced. A given-up project whose pane was started and whose check cannot say files no failure item and changes nothing; a confirmed "not live" then files it. `docs/subcommands.md` describes the shipped timer.
The liveness stub now decides its answer when asked and gives it after its wait. Not covered, and why: the 75 s window itself against a real wall clock (the suite moves the fake clock instead of waiting), and a
check that is overtaken in the raise phase after the start phase's answers were taken (the same revalidation runs, but only the start-phase interleaving is reproduced).

### `tests/units.sh`: +5, 34 (Sat Nov 21st 2026)

A shipped timer that names its service with `Unit=` must name a file beside it (read from the unit files, no systemd manager; one check per such timer). A timer aimed at a missing or misspelled
service now fails the suite; it was shown to fail on a misspelled `Unit=` and restored. Already covered before this: each `.timer` has a same-named `.service` beside it (`tests/units.sh`), and
`sala job relink` with a stubbed `systemctl` repoints the links at the production checkout and reloads (`tests/jobs.sh`). Not covered, and why: that the relink command enables a timer, because
it does not (it repoints existing links and runs `daemon-reload`; `sala job add` is what runs `enable --now`), and a live systemd user manager is never used by a suite.

### `tests/bgagents.sh`: +29, 214 (Sat Nov 21st 2026)

Second review pass of `sala bg-agents` (`lib/bgagents.py`, `docs/bg-agents.md`). Each new check fails on the code before this change (the new suite was run against it: 26 of its checks fail there, in
every group below; the rest tighten a test or follow the new wording). The suite's fakes gained a call log and a sleep for the liveness stub, and a per-project refusal and a call log for the board-item stub.
A raised entry is kept when its project is off the want list for far longer than the cooldown (nothing raised, `--status` says raised and not on the want list), is not started or raised for again when the
project returns, and is cleared as before by `--reset` and the cooldown; the same give-up after a reset raises again with a new request id. A second run that starts while the first sleeps in a slow
board-item call (lock released, the load check keeping the first from starting) does not start the project and the first records its item; a mark younger than the window holds a project back and `--status`
says an item is being filed; a mark older than the window is ignored; a start that worked while the item was filed is not recorded as a failure item. A filing refused for one project is counted on it
(one failure, back-off of the cooldown, doubling, shown by `--status`, cleared by a filing that works and by `--reset`), a run a minute later does not file it again and says so, and the project after it
gets the run's one raise (the stub's per-key log shows no second try of the failing key). A slow liveness check does not block `--reset` and the run re-reads the ledger after it; a name probed in the start
phase is not probed again; six live projects take three checks in one run and the rest at the next (the least recently checked first, none started or raised for), and `SALA_BGAGENTS_MAX_PROBES` sets the cap.
A liveness check that cannot say (an exit that is neither 0 nor 1, or no command) leaves a stale project stale with no attempt, leaves a given-up stale project without a board item, and leaves a started
project without a second start, each with the log line saying so; a confirmed exit 1 ends the stale state and lets the start or the raise go on. Changed: the cross-scope request-id check files both projects in
the SAME clock second (the ids differ by their scope part; the random part is not stubbed by the suite, so no more is asserted), and three retry checks wait out the filing back-off before the retry. Not
covered, and why: the 2 x timeout window against a run that dies after setting its mark is covered by a hand-set mark, not by killing a run; the interleaving of two runs inside the short unlocked window
around a probe is not reproduced beyond a reset (the ledger is re-read under the lock, which is what the reset check shows).

### `tests/bgagents.sh`: +33, 185 (Sat Nov 21st 2026)

Review fixes to the board-item raise of `sala bg-agents`. Kept because each wrong answer is a job that acts against the owner's answer or says something false to them: a project the owner was
asked about that the job keeps starting (the owner declined, or is starting it by hand), an item that tells the owner the start failed while the agent is running, two items that collapse into one
because their request ids match (the second is never filed), a stackshot outage that holds up every start and every `--reset` for minutes. Checked: once an item is raised, a project below the cap
(retire needed, or 2 attempts of 5), due and however long it waits, gets no listing, no start and no second item, `--status` says it is left alone, `--reset` makes it tried again, and it does not
take the run's attempt from the next project; a project at the cap whose agent session is live raises nothing, is recorded `agent running, want list stale` (ledger, log, `--status`, `--dry-run`) and
makes no new attempt while the pane lives, and is raised normally (the start failed) once the pane is gone; a stale project below the cap is kept out of the retry loop and goes back in when the pane
is gone; a liveness check that cannot say (an exit that is neither 0 nor 1, or no command) still raises, with a subject, text and stakes that say only that the start did not finish; the request id is
`bgagents-<scope>-<slug>-<time>-<random>`: two projects with one slug in different scopes get different ids and items in one second, a reset followed by another give-up in the same second gets a new
one, and a retry of one escalation keeps the token the ledger holds; two outstanding projects raise ONE item a run (the run says one more waits, the next run takes it, then nothing); the start comes
before the raise (order of the stubs' calls); while a raise sleeps in a slow stub `--reset` of another project runs at once and is not written over by the run's result, and a `--reset` of the same
project during the call wins (the result is set aside, the run says so); `SALA_BGAGENTS_RAISE_TIMEOUT` (default 30 s) bounds the question and the prefixes read, and the listing's
`SALA_BGAGENTS_POST_TIMEOUT` no longer does. Three older checks changed with it: the retire block runs with no board-item client (so the retry of the start is still tested), a raised retire-needed
project is not started again, and the timeout check uses the new setting. Not covered, and why: another run starting inside the unlocked window of a raise (it would name the same request id, so the
board files one item; the interleaving is not reproduced), and the real stackshot client's limit on a request id's length (the key part is cut at 64 characters, so an id stays under 100 characters).

### `tests/bgagents.sh`: +60, 152 (Sat Nov 21st 2026)

`sala bg-agents` raises ONE board item for the owner when a project reaches the attempt cap or an agent it listed did not start. Kept because this is the only place the owner learns that a project
the job cannot start stays without its background agent: a wrong answer is silence (nobody told), the same question filed every ten minutes, a failed raise counted as a failure of the project, or a raise
that eats the run's one attempt. Checked against `tests/fake-stackshot-client.py` (which enforces the board's limits on `post question`) and a stub for the instance's prefixes: given up raises exactly one
item in that run, with the project page, the sender label, the subject, three options with one recommended, text in everyday words (no exit code, command or path) and the last problem in one sentence,
and counts nothing against the project; later runs raise nothing more; a retire-needed project raises one item (a different text), also not twice, and a start that works later raises nothing; a failing,
a timing-out and a missing client say `board item needed: <project>`, exit 1, leave `raised` unset, change neither attempts, failures nor back-off, leave the run's attempt to the next project, and are retried
with the same request id; a cleared ledger entry that gives up again raises again with a new request id; a stuck project that has left the list raises nothing; `--dry-run` raises and writes nothing;
`--status` says "board item raised" or "not raised yet"; the subject's bracket (setting, project scope, default scope, the instance's prefixes, none to be had) and a malformed setting refused.
`--reset KEY` (what a session runs when the owner answers "Keep trying later"): one line says what was cleared; attempts, failures, back-off, retire needed, the board item and the last outcome are cleared while the
agent, its listing and its start time are kept, and the next run goes straight to the start (no second listing, attempt 1, nothing raised); a project stuck again raises a new item; a key with no entry (or no ledger) is refused
with one line and exit 1 and nothing is created; it works with the switch off without reading the want list; `--dry-run` (either order) writes nothing; it stands aside while a run holds the lock; a missing key, a key with
`--status` or two keys is a usage error; the item's text says a session resets the record, names no command, and still fits five lines when a project is stuck for both reasons.
Not covered, and why: the real stackshot server (its checks of the ask and the options are the fake client's copy of them; the ask was also read through stackshot's own parser once by hand).

### `tests/slacksafe.sh` 41 → 59 and `tests/dm.sh` 228 → 231 (Sat Nov 21st 2026, the review of the escape's first release); earlier: `tests/slacksafe.sh` new, 41; `tests/dm.sh`: +2, 228; `tests/stuckexit.sh`: one check changed; `tests/limitwatch.sh`: +1, 111

The escape filter is linear, never loses a post, has its own copy in the briefings and strips `:0` only from a real pane label. Kept because a review of the first release found four faults. (1) The url alternative of the filter's protect pattern started a scheme match at every character of a long run of letters and digits and scanned the rest of it each time (a 39000-character token took 2 s, 100000 about 13 s), and `sala dm` ran the filter before it refused an oversized message. (2) A filter that failed sent an empty body to the notifier, which could take it as sent. (3) A copy of `contrib/briefing` alone fell back to `cat`, so its posts kept `:0:`. (4) `op_out_tail` dropped `:0` from any leading word, so `worker:0: timed out` lost its worker id.
Checked (each new check was run on the previous code and fails there): a 200000-character run of letters and digits, an unclosed backtick, an unclosed fence and a lone `<` before 100000 characters, and a 200000-character token with dots and dashes each filter in under 2 s and come out unchanged, and a run after a long token is still escaped; with the filter stubbed to fail, and to give nothing, `sala_post` and `sq_send` still post the original text (not empty), exit 0, and write one line to the watch log; `sala dm` refuses 39001 characters with no run of the filter (a `python3` wrapper on a PATH of its own marks each run of the filter, and a within-limit message is seen to mark it, so the check is not blind), and 13000 times `:1:` (39000 characters that grow past the limit once escaped) is refused after the filter, nothing posted; the briefings' `lib.sh` and `lib/slacksafe.sh` hold the same function text (a drift fails), and a copy of `contrib/briefing` alone, with no `lib/`, escapes `post_slack`; `op_out_tail` drops `:0` from `sess-f:0:` and `sess-g:0:` when a stub `tmux list-sessions` names them, and keeps `worker:0: timed out`, `sess-g:2:` and a mid-line `a:0:`; with no session list it drops nothing.

No post shows a gray box for a digit run between colons. Kept because Slack reads `:0:` as an emoji code and a notice that wrote a pane after its session link (`<link|name>:0:`) drew one; the earlier escape in `sala dm` only caught a run that follows a digit, so `>:0:` and `name:0:` slipped through, and every other post (`sala_post`, `sala alert`, the stuck-question post, the briefings) had no escape at all.
Checked on the one shared function (`sala_slack_safe`, `lib/slacksafe.sh`): a zero-width space (U+200B, built at run time) arrives before the closing colon of `name:0:`, `>:0:`, `04:00:`, `:7:`, ` :12: `, `(pane :1:)`, each inner colon of `10:00:30:` and a Slack link's label; `:100:`, `:1234:`, `:+1:`, `:-1:`, `:white_check_mark:`, a time with no colon after it, `host:22`, a URL with a port, a Slack link's URL part (`<url:80|label>`), a mention, a code span and a code block arrive byte-identical; a second pass, an already-escaped text and a text with a byte that is not UTF-8 or no trailing newline change nothing more; taking the space out gives the original back.
Then on every send path with a stub transport: `sala_post` of `<link|name>:0:` posts the escaped text and the board link's URL stays whole (the escape runs after the link pass), `sala_notify_raw`, `sala alert`, the stuck-question post (`sq_send`), and the briefings' `post_slack` (the escape is its last step, after `slack_text` and the links). `op_out_tail` (the tail a stuck operation notice quotes) drops a `name:0:` suffix that tells the reader nothing and keeps `name:2:`.
`tests/dm.sh`: the old checks (a time, `12:30:45`, `10:20:30:40`, the unchanged texts) pass as before; two more send `<link>:0:` and `name:0:` with `(pane :1:)` and a link's label and URL through the real `sala dm`. `tests/stuckexit.sh`: the post for a claude that ignored `/exit` names the session without `:0`.
`tests/limitwatch.sh`: its lane-limit posts carry a time followed by a colon ("since Sat Nov 21st 04:45: sala-test-e"), so the file its assertions read has the zero-width space taken out when the stub notify command writes it (a sed byte escape; the raw copy is kept), and one new check on the raw copy pins that the space is there after the time.

### `tests/bgagents.sh` new, 92 (Sat Nov 21st 2026)

`sala bg-agents` (`lib/bgagents.sh`, `lib/bgagents.py`, `docs/bg-agents.md`), the fleet job that lists and starts a project's background engineer agent from stackshot's want list. Kept because it
creates agent entries on a project and starts panes unattended: a wrong answer is a second agent listed for one project, a pane started under load, a retry loop that never ends, or an agent taken off
a project that was running. Run through the real verb in a locked temporary tree against stub commands for the want list, the listing call, the start and the liveness check, a fake load average file
and a fake clock; no stackshot, no session, no tmux, no process is signalled. Checked: off (unset or `off`) prints one line and never reads the list or writes anything, `--status` still reads; an empty
list, a failed read (ledger byte for byte unchanged, no failure counted), no client and a malformed line; one project (the exact listing and start arguments, ledger fields, mode 600, log, no leftover temporary
file); two projects give one agent a run in list order; load at 10, over it and unreadable skips with nothing counted, 9.99 runs; back-off 600 s doubling to the cap with no call while waiting; the attempt maximum
(given up, left alone, shown in `--status`); an HTTP 409 and 403 on the listing, a project listed again after created-and-retired, and a project still listed after a started pane are failures (the running agent
stays, no second start); the ledger entry is cleared only after the project has been off the list for the cooldown; a failed start of an agent this job listed says `retire needed: NAME` and exits 1 while
nothing is taken off the project, never for an agent it did not list, a 409 or a load skip; an agent already on the project record is not listed twice; a start the project record has not caught up with is waited
out and finished from the ledger; `--dry-run` writes and calls nothing; `--status` lines with times in `SALA_TZ`; a crash before the rename leaves the old ledger whole, a death inside the start leaves the attempt
counted, a second run at once stands aside; the mandate default (the owner's name), override and refusals. Not covered, and why: the real stackshot client and `sala spawn` (their own suites cover them; the stubs
stand in) and the timer unit (made by `sala job add`, nothing shipped here).

### `tests/briefing/botpost.sh` new, 60 (Thu Nov 19th 2026; no webhook since Fri Nov 20th); `tests/suites.map`, `tests/briefing/reply.sh` and the other briefing suites that listened for a webhook changed

Every briefing post is a Slack app's direct message (`contrib/briefing/lib.sh`, `_bot_post` and `post_slack`; `contrib/briefing/README.md`, *Slack
channels*): the channel's app (`BRIEFING_BOT_APP_<NAME>`, its DM `BRIEFING_BOT_CHANNEL_<NAME>`) posts with its bot token through `chat.postMessage`; a failure a
second try could change is retried once; then the sala-admin app's DM gets the post under a first line naming what failed; a post naming no channel goes to
the sala-admin app. There is no webhook. Kept because a wrong answer here is a post lost (a briefing or a thread reply that reaches no one because a token file
is gone or Slack said no), a post sent twice or into the wrong DM or thread, a failure that looks like a success (or the reverse), or a bot token in a place
others read (a process's arguments or environment, an output, a log) or sent anywhere but the API.
One listener on 127.0.0.1 plays the Slack API and records each request's path, Authorization header and body; its answer is set per case or per call (a
sequence), and a request to any path outside the API marks the run red at the end (where a webhook would be); every token and URL is a made-up value in a
temporary folder that is locked while the test runs and removed pass or fail.
Checked: the app's post (the Bearer header, the DM, the text, the two unfurl flags, `ok` printed, one request, no log line); a post with `BRIEFING_THREAD_TS`
is a reply in that thread of the DM (`thread_ts` in the same `chat.postMessage`), an empty one is no thread, and a ts that is not `digits.digits` is refused
without a request; `BRIEFING_BOT_CHANNEL_<NAME>` as the DM, `SALA_NOTIFY_CHANNEL` naming the channel, the environment over the config line; the text formatted
for Slack in both the app's post and the sala-admin copy; a channel with no app, a name outside `[a-z0-9-]+`, or no channel at all: the sala-admin DM under
`[post for channel <name> had no app mapped]` (a bad name shown as `-`), or, with sala-admin unmapped, nothing delivered; the sala-admin mapping does not leak
onto a named channel. The order of tries, each with its request count and `bot-post.log` lines: (a) a first failure then success is two calls to the app's DM and
`ok`; (b) two failures then the sala-admin DM with `[post for app <app> could not be delivered: <reason>]` on the first line; (c) every DM failing is exit 1,
no output, no other request, one log line per attempt; (d) a missing or loose token file is a local refusal and is not retried (the loose file's token is never
sent); (e) sala-admin itself failing is one retry then exit 1, no self-loop; (f) sala-admin unmapped is the app twice then exit 1; (g) a failing thread reply
carries its `thread_ts` on both tries and the sala-admin copy carries none. The local refusals (token file missing, a folder in its place, mode 644 and 660,
empty or blank, an app name that is not a plain name, a channel setting that is not a channel; mode 400 is accepted) and the remote ones (Slack's `ok:false` with
its code logged and a text that is not a code logged as `unknown_error`, HTTP 500 with `ok:true` in the body, 429, an answer that is not JSON, `ok` that is not
`true`, a refused connection, a redirect that is not followed, so the token goes nowhere else); `BRIEFING_NO_POST` sends nothing and does not touch the token
file; `reply.sh` as the reports app's DM with its thread, and exit 1 with no output without the token; `SALA_DM_TOKEN_DIR` and `SALA_DM_API_BASE` read from the
sala config; a copy of `contrib/briefing` alone (no `lib/dm.sh`); and the token's absence from every output and log of the suite and from every process's
argument list and environment, sampled while a post is in flight (the listener holds the answer 1.5 s; the same sample shows the post was in flight).
Changed: `tests/briefing/reply.sh` runs in a temporary HOME with `SALA_CONFIG` at a file the test writes (it ran in the caller's own config, so on a machine with a
Slack app mapped there it could post for real), its listener now plays the API and it holds a no-token case; `tests/briefing/channel.sh`, `links.sh`, `guard.sh`
and `lean.sh` listen as the Slack API (a made-up sala-admin app and token) where they listened as a webhook, and `migrate.sh`, `readguard.sh` and
`tests/neutral-defaults.sh` no longer check the removed webhook-file setting or default; `tests/suites.map`'s `briefing` line lists `lib/dm.sh` (which `lib.sh` sources) and the new file.
Not covered, and why: the real Slack API (no network in the suites; the request shape is Slack's documented one and `sala dm` already posts it);
a post Slack took whose answer was lost (it comes out twice by design; nothing to assert); retrying only on a transient failure (every non-local failure is retried
once, which covers the transient ones and a Slack error code a second try cannot change, at the cost of one extra call).

### `web/tests/test_field_font_size.py` new, 19: every text-entry field is 16 px from one base rule (Thu Nov 19th 2026)

WebKit on iOS zooms the page into a focused field whose text is under 16 px and never zooms back out. The fields were 15 px, with a 16 px patch on three of them on a narrow screen
(the sidebar's search box, the search page's box, the Usage explorer's selects), so the composer, the New session form, the Quick session form, the Schedules sort and the date boxes
zoomed a phone. One rule in `style.css` now sizes every input that takes typed text, textarea, select and editable element to 16 px, with no media query and no device check; the three patches
and every field rule's own font size are gone, their heights kept. One exception stays, on purpose: the color tool (`colortool.js`, stackshot's pinned file) still declares its own
16 px for its hex boxes (`.ct-hex { font: 16px ui-monospace, … }`, for the monospace face), so the computed-size check passes for those boxes even if that declaration were the only source of the size and
the base rule did not reach them; the file is pinned and not edited here. A wrong answer is a field under 16 px again (a new field, or a field rule that sets its own size and outranks the base
rule), a composer that grew taller with the bigger text, or a view that scrolls sideways on a phone.
Held in a headless Chromium: the fields are the page's own, found by a query over the DOM (input, textarea, select and `[contenteditable]` minus the inputs that take no text, never a list of ids),
and each computes 16 px at 1280 and 390 px, the ones not on the screen too, while the body, a chat message and the Send button keep 15 px; a field added at run time is found by the same query, and a
field rule that sizes it under 16 px fails it. The views whose fields are drawn only when they open (the New session form with its folded options, the Quick session form, the search page with its date
boxes, the Schedules tab, the Usage explorer, the color tool's pop-up) are opened and read the same way, and at 390 px none of them scrolls sideways and no field's right edge is past the edge of
its pane (the nearest ancestor that clips or scrolls sideways, or the screen), which a pane with `overflow-x: hidden` would otherwise hide from the document and body widths. The composer stays one line: the editor 30 px, a
22 px line centred on the Send button, the row 48 px with a 30 px button on a touch screen and 50 px with a 32 px one with a mouse. And a text check that the three patches are gone with their heights
kept and the base rule stands once, plus a read of the parsed stylesheets (the CSSOM, not a regex over the text) that finds the base rule exactly once with no parent rule, so it is under no `@media`,
`@supports` or `@container`; one test puts a copy of it inside an `@media` and a 600 px box inside the search pane and checks that both new checks fail. Not covered, and why: a real iOS WebKit (the zoom itself is a phone's to show; the computed size is what the rule controls).

### `tests/dm.sh`: +24, `tests/briefing/links.sh`: +1 (Sat Nov 21st 2026)

`sala dm` posts carry links like every other sala post: a board item id (`board#N`) and a live or registered session name in the text leave as Slack links. Kept because a DM was the one post that skipped `sala_board_links` and the session matcher, so ids and names reached the owner as plain text.
Checked against the fake Slack, with the registry, the board address and sala's session link set by the suite (the machine's own sessions and tmux are never read): a board id; a session name; both in one text (bold kept); several of each over several lines; a code span, an existing Slack link (labelled or not) and a URL with an id-like or name-like string in it left alone; a longer word, a retired session and an unknown name left plain; the time fix and the links together; a text that is already linked, sent again, not doubled; six texts with neither an id nor a name (multi-line, non-ASCII, shell-looking) arriving byte for byte; the stdin form and a threaded post; a registry that fails, the `spawn --list` fallback, no `SALA_STACKSHOT_WEB`, a trailing `/` on it; one open and one post per message; a refused message never reaching the lookup, and a posted one reading the registry once. The matcher is the briefings' own (`slack_links`, `contrib/briefing/lib.sh`), asked for session names alone with `SLACK_LINKS_ONLY=sessions`; `links.sh` checks that mode links a session and leaves a board id, `repo#N`, a page slug and a `[gmail:]` marker alone. The new `tests/dm.sh` checks were shown to fail on the previous `lib/dm.sh` (14 failures).
Not covered, and why: the real registry and tmux (the lookup is a command the suite replaces), and the real Slack (no network in the suites).

### `tests/dm.sh`: +23, 200 (Thu Nov 19th 2026)

An option placed after the app is refused, never posted, and a time is not turned into an emoji code. Kept because `sala dm <app> --check` posted the text "--check" into a person's Direct Message, as the option loop only knew `--thread`.
Checked: `--check`, `--set-token`, `--all`, `--help` and `--foo` after the app, and `--thread <ts> --check`, each exit 2 with a one-line error naming the argument, the usage line on stderr, nothing on stdout and no request made;
`--thread` with no value and two arguments (`--check one`) keep their own errors; `-- --check` posts the text `--check` verbatim, and so does stdin text `--check`, with `-` and with no TEXT; a TEXT that starts with a single dash (`-1 down`) still posts.
The refusal checks were shown to fail on the previous `lib/dm.sh` (each posted the option as the message).
A message goes through one more step: Slack reads `:NN:` as an emoji code, so "04:00: the weekly run" showed `:00:` as a gray box. Checked: a zero-width space (U+200B, written as bytes in the test) arrives before the closing colon
of `04:00:` as an argument and on stdin, of `12:30:45` and of each inner colon of `10:20:30:40`; `:100:`, `:white_check_mark:`, `:+1:`, a lone `04:00`, `3:2 and 4:5` and a URL with a port arrive byte-identical; taking the space out gives the original text back.
The four positive checks were shown to fail on the previous `lib/dm.sh` (the text arrived with no space); the unchanged-text checks pass on both, by design.

### `tests/dm.sh`: +8, 177 (Thu Nov 19th 2026)

Hardening of the terminal-echo helper of `sala dm --set-token`. Kept because each was a way for a pasted bot token to show or to be run.
Checked, in a pty: with a fake `stty` first on `PATH` that fails (every call, or only `stty -echo` after a good `stty -g`), both prompt paths (no app, one app)
print one line on stderr ("cannot turn terminal echo off; nothing was asked"), exit 2, ask nothing and store nothing, and in the second case put the saved settings
back (the fake logs its calls: `-g`, `-echo`, then the saved string); and a line queued in the terminal behind Ctrl-D (after the first token, in the gap a slow `mv`
makes) or behind an abort (SIGTERM to sala, exit 143) is never seen by the invoking shell: an interactive bash prints no echo of it and no 'command not found', and a
`bash -c` that runs `read -t 1` after sala reads nothing. The audit of every output also looks for the queued line. Seven of the eight new checks (and the audit) were
shown to fail on the previous `lib/dm.sh`; the eighth (Ctrl-D skips the second app) passes on both, by design: it proves the run the other two read from.

### `tests/dm.sh`: +9, 169 (Thu Nov 19th 2026)

Follow-up to `sala dm --set-token` with no app. Kept because each was a way for a bot token to show in clear, or for a wrong app to be asked.
Checked: tokens pasted ahead (the driver types each line a quarter second after the one before, never looking at the terminal, and a slow `mv` first on
`PATH` holds sala between two prompts) are never echoed and all three are stored; the terminal's echo flag is on again after the run, after the single-app
prompt and after a SIGTERM at a prompt (exit 143, nothing stored); an app name never starts with a dash, so a listed `--all` or `-x` is refused (2) as a name
for a post, for `--check` and in the `--set-token --all` loop, where only the real app is asked. The existing pty check waits for echo to be off before it
types, which is why it could not see the gap. Each new check was shown to fail on the old `lib/dm.sh` (six failures: the three name refusals, the
`--set-token --all` loop, the echoed paste, the SIGTERM exit); the terminal-flag checks pass on both, by design (they guard the restore, not the gap).

### `tests/dm.sh`: +8, 131 (Thu Nov 19th 2026)

Two follow-ups to the entry below. Kept because each was a way for `sala dm` to post to the wrong place.
Checked: a NUL byte in the channel cache's first line is no cache, because bash `read` silently drops a NUL and the line then parsed as a clean hit on the cached
channel; a NUL inside the channel id (`D0STALE<NUL>JUNK`), at the end of the line and inside the user id field each lead to `conversations.open` being called
again and the post going to the new channel, a NUL on a later line is ignored like any other later line, and the well-formed hits (also with no final newline)
are unchanged; every `--thread` value is validated where it is parsed, so a non-timestamp value cannot be overwritten by a later valid one: `--thread bad
--thread <ts>`, `--thread=bad --thread=<ts>`, `--thread <ts> --thread bad` and `--thread=<ts> --thread=bad` are each exit 2 with no request in the fake
server's log (the empty-value cases are unchanged). Each new check was shown to fail on the old code: the three NUL cases and the two bad-then-valid orders
(five failures; the valid-then-bad orders were already refused by the whole-value check that ran after parsing, which is now dropped as redundant).

### `tests/dm.sh`: +17, 123 (Thu Nov 19th 2026)

Three follow-ups to the entry below. Kept because each was a way for `sala dm` to post to the wrong place, or for a check to pass while proving nothing.
Checked: an empty `--thread` is refused where it is parsed, so a later valid `--thread` cannot overwrite it (`--thread '' --thread <ts>`,
`--thread= --thread=<ts>`) and an earlier one cannot hide it (`--thread <ts> --thread ''`, `--thread=<ts> --thread=`), each exit 2 with no request in the fake
server's log, and two valid flags still take the later one; the channel cache's first line is split on tabs without collapsing them, so doubled tabs, a
trailing tab, an empty user id field that shifts the rest left, a fourth field and a line of empty fields are each no cache (the DM is opened again; the
first four were a cache hit on the old reader), a well-formed line is still a hit, also with no final newline, only the first line is read (junk after a valid
first line does not matter, a valid line that is not the first is no cache); the `~/.curlrc` control runs with `CURL_HOME` set to the fixture HOME for that call only
(and for the real runs), `CURL_HOME` is unset for the suite, so an inherited `CURL_HOME` holding its own `.curlrc` can no longer make the control pass or fail
for a reason outside the fixture. Each new check was shown to fail: the old reader and the old parser for the first two (seven failures), the old test run with an
inherited `CURL_HOME` for the third (the control produced no trace; the new test passes under the same variable).

### `tests/dm.sh`: +28, 106 (Thu Nov 19th 2026)

`sala dm` (`lib/dm.sh`): a message into a Slack app's Direct Message with the owner, as that app, with the app's bot token. Kept because
it handles a secret and posts text a caller composed: a token on a command line, in a log or in an error line is a credential in places
others read, a message parsed as shell runs what a note quotes, and a channel cache Slack no longer honours would lose messages quietly.
The Slack API is a local python server that records each request and answers from a queue; a `curl` wrapper on PATH records every argument
curl receives. Checked: the happy path (conversations.open, then chat.postMessage with the channel, the text, thread_ts, the Bearer token,
a JSON body; the ts alone on stdout); the cache (600 in a 700 folder, reused with no second open, one file per app, a junk file ignored);
the cache bound to the recipient and the API base (a changed `SALA_DM_USER_ID` or `SALA_DM_API_BASE` with no clearing of state reopens the DM
and posts to the new channel; a trailing slash is the same base; an old file with a channel id alone, or a file of the wrong shape or empty,
is ignored and rewritten, never a crash); a cached channel rejected as channel_not_found or is_archived dropped and opened again once, and a
second rejection an error rather than a loop; stdin and argument forms arriving verbatim with backticks, `$( )`, quotes, backslashes, newlines and non-ASCII and running nothing;
39000 characters (also two-byte ones) posted, 39001 or a huge stdin refused with nothing posted; empty, blank, non-UTF-8, two TEXTs and a bad
`--thread` refused (2), an empty one too in both forms (`--thread ''`, `--thread=`, also with the text on stdin) with no request made; a bad, unlisted or unconfigured app (2 or 3), a missing, empty, 644, 640 or malformed token file (3), a missing or
malformed SALA_DM_USER_ID (3), each with no request made; Slack's error code as the only line (an error text that is no code shown as
unknown_error), a 5xx retried once then a network line (4), a timeout, no server, a non-JSON answer, ok:true with no ts; `dm_write_token`
(600, a new folder 700, an old folder untouched, replacing a loose file, no temporary file left, a failed write cleaning up);
`--set-token` refusing stdin that is not a terminal; the hidden prompt driven through a pty: `--set-token` with no app or `--all` asking for every app in `SALA_DM_APPS` in turn (three stored from three lines, mode 600 each, no request made; an empty line skipping an app and keeping its old token; a bad value, or a write that fails, refused for its app while the others store, exit 1; Ctrl-D skipping the rest; an app listed twice asked once; no typed value in any transcript, output or file), with no terminal, no `SALA_DM_APPS`, an unknown app and `--all <app>` all exit 2 and `--set-token <app>` unchanged; `--check`; curl never reading `~/.curlrc` (a `trace` or `trace-ascii` line there writes no file and no token reaches a file under HOME, `-q` is the
first argument of every curl call, and a control with the real curl without `-q` does write the trace, so the check can fail); the secrecy
check run over an audit log that survives the per-case resets (each case's curl arguments, every output and every state file, the token matched
as a string and redacted only in the report), so a leak during one case is not lost to the next reset: the token in no curl argument list, no
output and no cache or state file over every case, shown to fail when `lib/dm.sh` is made to pass the token to curl in an early case; the token
named in `lib/dm.sh` only where curl's stdin config is built;
the four settings read from the config file as from the environment. Not checked: the real Slack API (nothing here calls it), the hidden
prompt under a pseudo-terminal (a typed-ahead value would be echoed by the terminal before the prompt turns echo off, so the check would
fail for a reason that is not the code's).

### `tests/codex-review.sh`: +6, 75 (Mon Nov 16th 2026)

A bullet is a marker followed by whitespace, not any leading star or number. Kept because a bold refusal such as `**I'm sorry, but I can't help with that.**` started with a star and was taken for a review, posted and marked done.
Checked: a bold refusal and a bold limit line post nothing and leave no marker; reviews starting `- `, `* `, `1. ` and `1) ` are posted.

### `tests/codex-review.sh`: +4, 69 (Mon Nov 16th 2026)

The refusal and limit check judges an answer by its first non-blank line only, and only when that line is prose. Kept because the first live review quoted "usage limit" in a finding and was dropped as if it were a
limit message. Checked: a short bullet review that says the usage limit never resets, one that says to add a try again later path, a bullet followed later by a prose line with the limit phrase, and a numbered review whose finding
contains a refusal phrase are all posted; the bare limit and refusal messages still post nothing. Also: `SALA_CODEX_SCAN_TIMEOUT` is 300 in the docs, as in the code.

### `tests/codex-review.sh`: new, 65 (Mon Nov 16th 2026); `tests/release.sh` +10

`salamander codex-review <owner/repo> <pr>` (`lib/codex-review.sh`, `lib/codex-review.py`, `docs/codex-review.md`) and the detached start from `release.sh --run`. Kept because
the verb posts text on public repos and runs beside every release: a wrong answer here is a public comment carrying something private, a second comment for one commit, or a
release that waits on a review. Run through the real verb in a locked temporary HOME against a stub `codex`, `gh` and public scan on PATH that log every call and are steered by
files; no network, no real Codex, no sign-in. Checked: no arguments, a bad pr, three arguments and a bad repo exit 2 with the shape of the call, `--help` exits 0; another repo and
`SALA_CODEX_REVIEW=off` call nothing; not signed in calls no `gh` and posts nothing; a good answer posts one comment headed with the seven-character sha, with the exact codex command line,
`CODEX_HOME` from `SALA_CODEX_HOME`, no `OPENAI_API_KEY` or `CODEX_API_KEY` in codex's environment, the prompt and the diff on stdin and an empty working folder; the same sha again posts
nothing and a new sha is reviewed; two runs at once give one codex run and one comment; a codex exit status, a timeout (the stub's child is gone), a limit message, a refusal and an empty
answer exit 0, post nothing, leave no marker, and the next good run posts; a long real review that mentions the usage limit is posted; an over-size diff, a gh failure and a comment that
fails to post; on a public repo a scan PASS posts, and a hit, a PASS line with exit 1, a command that cannot run, no command set, a timeout and an unreadable visibility each post only the
withheld note, keep the text at mode 600 and post nothing on a re-run, while a private repo posts without the check; both repo names; a 70000-character answer cut to 60000; an unwritable
state folder still exits 0; TMPDIR empty at the end. `tests/release.sh` gains: an open PR starts a transient unit `salamander-codex-review-<pr>-<time>` before the merge with its own log; a merged PR,
`--merged` and a checkout with no `bin/salamander` log "not started"; no user unit falls back to `setsid nohup` and the stub runs; a stub that exits 1 never changes the release; a stub that sleeps
3 s is not waited for. Not covered, and why: the real Codex CLI, `gh` and public scan (no sign-in yet; the stubs stand in), and what Codex answers.

### `tests/sdklane.sh`: the credit refusal follows the lane fallback table, bedrock by default, not a hard-coded subscription-1 (Sun Nov 15th 2026)

An sdk pane whose turn the API credit refuses used to be put on `subscription-1`, whatever `SALA_LANE_FALLBACK` said for sdk (bedrock by default,
the owner's standing call). It now goes to `lane_fallback_pick sdk` (`sdk_fallback_lane` in `lib/common.sh`: the pick must be active and ready),
and to `subscription-1` only as the last resort when the pick is not usable, said in the post and in `lanes.log`. Every sdk-lane check that named
subscription-1 as the fallback now names bedrock (the fixture profile gets its header in the throwaway credentials file so bedrock is ready); +13 checks
(the default table; `SALA_LANE_FALLBACK=sdk=subscription-1` followed; a pick that is not ready; bedrock dormant, not set up, no entry or `none`, each the
last resort with its reason; the bedrock line carrying no sdk/api key; a Fable session resumed on opus on the fallback line, and its model recorded as
opus when a pane's refusal moves it; and one end-to-end pane with bedrock dormant going to subscription-1 with the post and the log saying why). Guards:
a pane that sits on a lane the credit refuses (or one that cannot launch) loses every turn it is sent, and a Fable session on bedrock is refused outright.
The post names the lane by its label and claims no login for a lane that has none. Not covered: a real refusal from the API (the stub SDK's `FAKE_SDK=credit`
stands in), and Remote Control or claude.ai connector differences between the lanes (the fake claude has neither).

### `tests/syntax.sh`: 59 → 57

Unchanged. Every tracked shell file parses, and the Python files too: the same gate `deploy.sh` runs before it
fast-forwards production. The count fell only because two test files were deleted.

### `tests/smoke.sh`: 39 → 33

Kept: the `proc_*` helpers, the process tree, `is_idle` and the rc-child filter (the busy check and relaunch stand on
them); the composer cases (a draft versus a suggestion: the draft refusal); `not_back_sessions` (the reboot drain's
count); `spawn --list` (its columns are parsed by the briefing linker and the heartbeat); `adopt` and `revive --save-map`
(ledger writes); the heartbeat's `machine.json` / `sessions.json`, its push and the live/git split (a contract stackshot
parses).

Dropped:
- `revive --dry-run` lists the pane, `map` shows it: read-only display.
- the heartbeat's summary line, "quiet heartbeat commits nothing", `heartbeat --check`, the unconfigured no-op: log
  wording and trivia; nothing is lost or corrupted when they break.

Borderline keep: "revive --save-map observes" reads the summary line, but its "0 followed" is what shows the save did not
follow anything.

Kept for the sweep's machines (2 checks, one posix machine behind the `ssh` stub): a swept machine's version lands in its
`machine.json` with no `hub` field (the store's contract), and the payload sent to it runs no git: the guard that the sweep
reaches for no checkout on a machine (the driving machine's own checkout of the sibling tool is that tool's production
checkout). The stub and the fixture also carry the session-links checks below.

### `tests/phases.sh`: 36 → 26

Kept: the dry run never reaches phase 2 or 3 (nothing closed or resumed); a, b, c relaunched; d skipped for its draft, e
for an /exit that never landed, f for a resume that died; resume order and parallel close; every inbox hold released
and the lock with it; `--only` touches one pane; the recycle lock (a second driver refused, a direct revive refused,
`--save-map` never takes it, the lock dies with its driver).

Added after the cut: f's resume now comes up and dies 3 s in, and the check is that f gets no
UPDATED row (its skip row stays as the verdict). A resume that dies after it started was counted as relaunched by the
old `wait_for … claude` check whenever the 1 s poll landed while it was up: a lost session reported as back.

Added Fri Oct 30th (inbox hold first, contract 23; 9 checks): a seventh pane g turns busy after its hold is written (a poller
types a message into it the moment its key appears in `held-msg.txt`). A 5 ms poller records when all six keys were present
and the check is that this is at least `SALA_HOLD_SETTLE` (3 s) minus 0.5 s before the first `exit` in the fake claude's log (an
order-only check passed by a race, 0.87 s, even with the hold written pane by pane right before each `/exit`; confirmed by mutation:
with the hold back in `close_pane` the gap is 1.0 s and the check fails); the sweep says it held six panes; d, skipped in phase 1,
was never held; g is deferred by the re-check before the `/exit`, its skip row is one `transient_skip` accepts (so it is queued for
retry), it is never exited, and its hold is cleared like e's. A second sweep killed with TERM inside its settle leaves no hold
behind (the exit trap; without it the keys stay until watch's 10-minute drop).
`tests/sets-master.sh` (+5 checks): the `--self` worker with an empty registry name: a pane busy once held is released and handed to
the retry worker (a worker runs, the hold lists and ledger are empty, no `/exit` was typed); text typed at the prompt after the hold
aborts it and `wabort` releases the hold by the uuid (mutation: keyed on the name alone, the hold is left behind).

Dropped:
- the dry run's per-pane lines and its phase line; the phase 1/2/3 summary lines: log wording (the outcome rows stay).
- the sweep's wall-time bound: the order/timing check already proves the close is parallel.
- the clean-recycle Slack report: post wording.
- the refusal line's exact text (the refusal's exit 75 stays); the post-recycle output's log prefix.

Borderline keep: `SALA_POST_RECYCLE_CMD` (KIND, STARTED, RESULT, SKIPPED; never on a dry run or outside the driver). Not a
loss path, but a program parses it: stackshot's client clears the board's waits-for-recycle from it.

### `tests/ledger.sh`: 115 → 109

All of the pane-map ledger stays: honored paths, adopt, rename, retire, absence never removing a row, follow, the
freeze and its deferred follows, the stale-freeze clear, the reboot dry run's freeze, `sala restore`, compare and restore
after a recycle and a reboot, the migration, the map gaps of Oct 8th, the fleet-server guard for revive, snapshot and
map writes. Ledger-log lines stay too: the log is the record a lost binding is recovered from, and `refused(follow)`
lines are parsed for de-duplication.

Dropped:
- watch's unmapped-session log line, and its de-duplicated second post: log wording and post noise.
- `spawn --list` showing a dead pane, `revive --map-history`'s display: read-only display (map-history's copies stay).
- the posts "Pane-map freeze cleared", "Recycle: 2 sessions recreated", "Reboot: 1 session recreated", "Reboot dry run
  halted", and the revive log's compare line: wording (the state each one reported is still checked).

Borderline keeps: the one post "sala-test-m is not in the pane map" (the only warning that a session will not come back
after a reboot); "nothing missing → nothing recreated" and `restore --missing` with nothing missing (they read the
output's words, but they are the only checks that the no-op path recreates nothing).

Added (Sat Nov 21st): the spawn window of watch's unmapped report. A session with a live claude and no row is not
reported while its spawn is in flight, the same rule `rename` waits on (`spawn_in_flight`, `lib/common.sh`; the window is
`SALA_UNMAPPED_YOUNG`): a young tmux session, or a queued, running or waiting spawn operation for its name (an operation
for another name does not count), gives no post, no state key and no log line, so the next tick looks again; past the
window one post, with no `run:` line and no command for the owner, and no second on the next tick; a row that lands between
the first read of the map and the post (a tmux shim writes it while the age is asked) gives no post and no key; a session
with a row gives nothing. This guards the one warning that a session will not come back after a reboot from crying wolf on
every fresh spawn.

Added after the cut (Sat Oct 10th): a claude on a probe tmux server whose pane id equals a fleet pane's (each server
numbers its panes from %0) is neither taken for a hand rename of that fleet session by `rename --sync` nor followed by
`--save-map`. On main both happened: the master was told of a rename that never was, and the fleet session's map row
moved onto the probe's conversation, so a reboot would have brought back the wrong one.

Split on Wed Oct 14th 2026 (the wall time of `tests/run.sh` is its slowest suite's): `tests/ledger-recycle.sh` holds the
compare and restore at the end of a recycle and of a reboot, the map gaps of Oct 8th, the fleet-server guard, the probe
case and the two retire cases, on a map of three rows it adopts itself (one setup check); `tests/ledger.sh` keeps the
rest. No check was dropped: 114 `ok` lines before, 74 + 41 after.

### `tests/side.sh` new, 71 (85 since Tue Oct 27th, 97 and then 105 on Thu Nov 19th); `tests/spawn.sh` +9, `tests/sessions.sh` +8, `web/tests/test_side_sessions.py` new, 35 (Mon Oct 26th 2026)

Side conversations (`lib/spawn.sh` A SIDE SESSION, `lib/side.sh`, `lib/retire.sh`, `lib/sessions.py` `transcript`, `web/src/sala_web/spawn.py`,
`docs/side-sessions.md`). A wrong answer here is a side session that can be retired without its write-up, one that lands on an agents map or
with a role, a fork of the wrong conversation or directory, a summary sent twice or before the write-up exists, or a marker written with a
check failing. `side.sh` (97; +14 on Tue Oct 27th for the header decision, and on Thu Nov 19th the marked-retry cases were replaced by the `--fyi` ones, +7 net: an agent target, a `-main` or any other, gets ONE line of at most 200 characters sent with `--fyi` and no `[for <owner>]` mark, holding the item and page pointer and the summary's first line cut with an ellipsis, even for a long multi-line summary; the item alone as the pointer; the client's own cut diagnostic (`cut to 260 characters`) logged with exit 0, and a message id containing 260 logging nothing; an `--fyi` the client refuses (or a failing send) giving the ⚠ line, a log entry, the marker written, exit 0, no second marked attempt and no `summary_sent_to`, and a repeat sending nothing; a `projects/<slug>` target unchanged, plain with the full body and no `--fyi`, a failing send there leaving no marker; the output file gone on a refused `--fyi` and a refused page-key send; the name check; then, +8 for the follow-ups to the `--fyi` pointer: a fork with neither item nor page naming its transcript as where the full text is, no client (`SALA_SIDE_MSG_CMD` empty) giving the ⚠ line and the marker for an agent target and a refusal with no marker for a page key, a long page key kept whole while the excerpt is clipped, a reference over 200 characters alone sent whole with no excerpt and said, and one of 198 characters whole with its closing parenthesis, the cut diagnostic versus a message id holding 260, and the mandate's words that only the first line of the summary travels to an agent while a page key takes it whole): the argument matrix; the names; the dry run; the real start of each kind with the mandate's content, the
record and the registry row; `side done` in every mode (the three checks, each failing alone and together, the repeat, the failing send,
`--item-updated`, the page-ts fallback); the retire gate. `spawn.sh` (+9): the queue side (the shape refusals with nothing queued, the plan,
the marker's arguments, a conflict, a start about a project with no page, `op retire` of a side session refused at queue time and passing
with the marker). `sessions.sh` (+8): `sessions transcript` (current first, the file or "not on this box", `--json`, retired and live,
ambiguous, none, read-only). `test_side_sessions.py` (35): the argv for both starts, every id form passed whole (`board#N`, `sN`,
`board-tmp-box#N`), the blank name suggested, 17 bodies refused before sala, the item lookup, and in a headless Chromium the Discuss link
for each id form, the submit, the fork link, both forms linking to each other, the name rule and a 320-pixel phone. Nothing was dropped
from the existing suites; the one stand-in changed is `newsess-sala`, which now answers `spawn --suggest-name --side`.

### The New session and Quick session pages, round two: `tests/spawn.sh` +26; `web/tests/test_new_session_ux.py` new, 14; `test_session_order.py` new, 7; six files changed (Mon Oct 26th 2026)

The two forms (`lib/spawn.sh` `suggest_name`, `web/src/sala_web/spawn.py`, `app.py`, `static/app.js`, `index.html`,
`style.css`, `docs/side-sessions.md`). A wrong answer here is a suggested name that is taken (a running session, a registry agent, a name
stackshot holds) or has the wrong prefix (`work-wiki` for a project whose agents are `wiki-*`), a `-main` suggested for a project that
already has one, a failed create that says nothing, a default that says "use default" without the value, a project box too tall for a phone,
a Quick session started with no item and no fork, a deep link (`side?<id>`, `side?from:<name>`, and the older `#side=…` forms) that stops working, a session order that is
lost on reload, a drag that moves a session into another project, or an element added to the session header (its fold is measured to the pixel).
`tests/spawn.sh` (+26): `--suggest-name` with the project record (prefix from the agents' names, never from the page key; `-main` only when
the record has no agent; 12 runs of a front on a project with agents, 30 runs of a back with seven names taken by the map or by tmux; `--prefix`
on an unknown project, over the record, with no record, refused when bad or without `--suggest-name`; `name_taken`'s three sources;
`-main` only when the fresh record lists the project with no agent or `--new` says it has no page yet, so a missing, stale or silent record
and an unknown project give a word; no room for `-main` in a long prefix gives a word; a real spawn with no NAME keeps the older rule
(a front is `<prefix>-main`); `--new` refused without `--suggest-name` and with `--side`).
`test_new_session_ux.py` (14): the shape of the project page's rows through the form, `wiki-<word>`, `-main` only for a new project,
the suggestion retried when it is taken (4 calls, then a local word), running-session names refused, the folded one-line summary and the
arrow, Enter and the keyboard, the header row and the narrow name column at 1280 and 390 px, `use default (<value>)` for each lane
(`subscription-1`, `subscription-2`, `api`), the model and effort selectors with "other…", what is sent, and the composer bullet in the text colour in
both themes. `test_session_order.py` (7): the default order untouched, a drag reordering inside its project and kept through a reload, the
click that follows a drag swallowed, a saved order with a new session placed after it and unknown names ignored, no drop into another
project, the header untouched, and a saved list of 497 gone names plus the live ones cut to the live ones and 100 gone ones
when the order is saved, so the cap of 500 never drops a live session's place.
Changed, with the count now: `test_side_sessions.py` (38; the tail was rewritten for the `np-switch` segmented switch, the pickers, the two
optional fields, the refusal reason, no loose links, a phone), `test_prefs.py` (18; `sessionOrder`), `test_new_session.py` (46; options carry
models and defaults; settings.json's model and effort; the stand-in `sala` now answers `lane --json`, `--prefix` and a per-agent suggestion),
`_scope.py` (23), `_page.py` (6), `_column.py` (9) and `test_composer_cm6.py` (18; the bullet's colour now equals the text's). No test dropped. The full suite
found one thing these missed: a row that starts a drag on a press captured the pointer, so a click on its board mark never arrived; four checks
in `test_back_button.py` (the sheet over the drawer) are its guard, and the row now leaves a press on the mark alone. What a name now needs: the
tests that used `work-demo-main` on a project that has agents wait for `work-demo-pink` (sala picks a random free word; the stand-in `sala` of these tests always answers the first free one of pink, plum, reed, rust, which is test-only) and the add-agent
step that comes first. Not covered, and why: any physical phone (the 320, 390 and 1280 px layouts are measured in the harness only).

### The new look is the page at `/`, `/v2` redirects: `web/tests/test_look_scale.py` new, 12; `test_look_redirect.py` new, 16; `test_look_browser.py` new, 5; the v2 tests (48) removed; 24 files re-baselined (Mon Nov 9th 2026)

The look that was tried at `/v2/` as a layer over the page (a pass over the stylesheets, `index.html` and `app.js` at request time) is now the source in `static/`, and the layer is
gone. `/v2`, `/v2/` and every path under it (GET and HEAD) answer a temporary redirect (307) to `/`, relative, with the query kept and the path dropped. The manifest link and the
worker registration stay, so the installed app is unchanged. A wrong answer is a stylesheet or a rule off the scale again after the next change, a look style that lands before a
stylesheet and loses the cascade, a page that lost its manifest or its worker, a redirect that goes to `/x` instead of `/`, that drops the query (an old `/v2/?arg=` terminal
link) or that breaks under a proxy path prefix, a code face that does not load, a page that scrolls sideways or logs an error on a phone or a wide screen.
`test_look_scale.py` (12, pure text): the scale (12, 13, 15, 17, 22 px, 16 px on form fields), two weights (500 on tags), no letter-spacing or capitals, the code face on code and
terminal rules only and no other code face named, spacing on the 4 px grid, two corner radii, one 920 px column, the icons on the 24 grid with a 2 px stroke, one look style that
comes after every stylesheet link, the manifest link and the worker registration present. `test_look_redirect.py` (16, HTTP): the redirect for each path shape, its target,
query, GET and HEAD, a POST answered 405, `/v2x` a 404, no `/v2` left in the page or in a static file; the manifest, the worker script, the code face and its licence served.
`test_look_browser.py` (5, one headless Chromium at 390, 768, 1024 and 1440 px): the Agents, Schedules and Machines tabs, a chat, Search results and the New session page each
drawn on `/`, no sideways scroll, the column at most 920 px on a wide screen, no console error, uncaught exception or failed request, the code face `loaded`, the manifest link and
one registered worker, a tab title with no trial mark; and controls 32 px under a mouse and 44 px under a finger. `conftest.py` gains `CDP.touch()` (touch emulation makes the pointer
coarse), which the tests that check a touch size now use.
Removed with the layer: `test_v2_design.py` (15), `test_v2_layer.py` (29), `test_v2_browser.py` (4), the v2 prefix test in `test_mockup.py`, and the `/v2/` variants of
`test_asset_recovery.py`, `test_colortool_wiring.py`, `test_unread_filter.py` and `test_board_items_ui.py`. The earlier entries about `/v2/` below stay as the record of that time.
Update (Fri Nov 13th 2026): the redirect was dropped; `/v2` answers a 404 now (the entry above), and `test_look_redirect.py` no longer tests a redirect.
Re-baselined (the number changed with the look, not a regression): reading text 15 px (was 16) and the header's name 15 px, so a 20-character name no longer needs Shell folded at
360 px (`test_header_fold.py` uses a 13- and a 26-character name, `test_header_layout.py` the name's 154 px); the reply footer 13 px with 8 px above its rule; the unread count 12 px
with 8 px corners and padding; the brand 15 px; 8 px corners on chips and the shell drawer (was 16); tags and chips without an outline (the unconfigured lane chip is plain grey
words) and weight 500 on tags; links in the accent colour without an underline (`test_chat_links.py`, `test_reply_footer.py`); one tint for the effort levels with max solid; the
Agents table a row per agent on a phone (no sideways scroll in its box); controls 32 px under a mouse and 44 px under a finger (the tests that read a touch size turn touch emulation
on); the send button 32 px so the composer rows are 50 px, not 44.
Fixed in the source while re-baselining, because the old number was still right: the code-copy button's inset (computed for a 10 px padding, the padding is 8 px); the color tool's
preview rules mirroring the pill and tag padding; the Agents-on-a-phone rule that matched every table in the pane and made the lane page's sessions table scroll the whole pane
sideways (it matches the Agents table only); the lane cards' rows (three cards to a row are 288 px wide: the label and the percent on one line with the bar under, so the widest
reset text is not cut), the card head's 4 px gaps (the metered card's head ran 7 px out of the card), the checked scope chip tinted like the other selected chips, and the Overview
tabs' 4 px side padding on a phone (the fourth tab overlapped Reload by 4 px).
Not covered, and why: a physical phone's browser, status bar and the installed app (none can be driven from this box); live data (long names, a full fleet, a populated board: the
stubs are small); the Quick session and lane pages in `test_look_browser.py` (they call sala's CLI, which tests do not run; the lane page has its own tests); that the page looks right
(judged by eye from screenshots at 390 and 1280 px against the page at `/v2/` before the switch, there is no pixel test).

### `web/tests/test_update_banner_top_edge.py` new, 1: a closed phone drawer is hidden, so no fixed box lies over the top of the screen (Sat Nov 28th 2026)

On an iPhone the update strip under the status bar sometimes came out blurred and its taps went wrong. The phone's sidebar drawer is `position: fixed`, top-anchored and screen-tall, and
was closed by a transform alone, so it stayed rendered; iOS 26 WebKit reads such a box as a top bar and softens the top of the screen for it. The closed drawer is now `visibility: hidden`
(held back until the slide ends; opening shows it at once). A wrong answer is a closed drawer that is still visible, a rendered fixed box touching the top, a Reload that a point on it does not hit,
or an opened drawer that stays hidden.
Held in a headless Chromium at 412 x 915 with the strip shown: closed, the drawer is fixed, off to the left, hidden, no rendered fixed box touches the top, and the point at Reload's centre
hits Reload; with `side-open` it is visible and on screen; closed again it is hidden once the slide ends. The test fails on the old stylesheet. Not covered, and why: the iOS blur itself and the
installed app (no iPhone can be driven from this box; the cause is pinned, not the pixels).

### `web/tests/test_update_banner_look.py` new, 2: the update strip is the card gray and Reload the solid accent, in both themes (Tue Nov 10th 2026)

The "sala was updated. Reload" strip mixed the orange accent 14% into the page background, which comes out brown on the dark theme, and its Reload was an outlined button. The strip
now takes the card gray (`--panel`, with a `--border` hairline) and Reload is the solid accent button, so the color follows both themes and the color tool. A wrong answer is a strip
tinted by the accent again (or any color other than the card gray), a Reload that is outlined or a different orange from the accent, text under 4.5:1 on either, a strip that grew past
one thin line, or a lost keyboard focus ring.
Held in a headless Chromium with the banner shown, dark then light (the theme set on the page): the strip's computed background equals `var(--panel)` as a probe element draws it, is neutral
(channels within 4 of each other) and differs from the old color-mix; the hairline is `--border`; Reload's background is `--accent-solid` (else `--accent`) and its text `--accent-on-solid`
(else `--accent-text`), with no border and weight 600; both text pairs hold 4.5:1 or better; the strip is under 64 px tall with `role="status"`; Reload focused after a key press shows a
solid 2 px outline. The test fails on the old stylesheet. Not covered, and why: a color-tool theme with custom values (the tokens it sets are the same ones read here, and its wiring has
its own tests in `test_colortool_wiring.py`), and how the strip looks to the eye (colors and contrast are computed, not seen).

### The page in Korean or English: `web/tests/test_i18n.py` new, 14; `test_i18n_browser.py` new, 7 (8 since the switch took the sibling UI's look); `i18n_node.py` helper; 18 files changed (Tue Nov 10th 2026)

The page's words now come from two tables (`static/i18n-en.js`, every key; `static/i18n-ko.js`, Korean only, every character written
as a `\u` escape) through `tl()` and the `data-i18n` attributes, and a KO/EN control at the foot of the session list switches them
(*The language*, in `web/README.md`). A wrong answer is a key a script names that no table has (the page then shows the key), a
Korean table that lost a key or kept English in one, a placeholder dropped from one language so a name or a count goes missing, the
markup's English drifting from its table (the words a person sees before the scripts run), a Hangul character committed anywhere but
the one Korean file, a page that flashes English before it turns Korean, a switch that wipes a half-typed message or translates the
chat, or a saved choice that does not survive a reload.

`test_i18n.py` holds, without a browser: every key the page files name (`tl`, `tx`, the `data-i18n*` attributes) is in the English
table and every English key is named somewhere; the Korean table has every key (the one plural form for a count), none empty, none
left as the English (the few words both languages keep are listed), the same `{name}` placeholders as the English; a key with a
count has both English forms; the markup's text, titles, placeholders and aria labels equal the English table's words for the key
they name (`index.html` and `terminal.html`); the script order the lookup needs; Korean text only in `i18n-ko.js`, which is ASCII,
and no Hangul byte in the shipped source, the docs or the new test files; the lookup run in node (placeholders, plural forms, the
fallback from Korean to English to the key itself, an unknown language read as English); relative ages and the "updated" line and
the queued-start wait words in both languages; both pages served with the saved language in `<html lang>` and no `{{lang}}` left, a
language the page does not have refused with nothing changed, the three script files served.
`test_i18n_browser.py` holds, in a headless Chromium: the page starts in English with the control showing EN (and a tooltip on each button); the switch is two outlined buttons, EN then KO, at least 44 px wide, the pressed one in the accent colour; a tap on KO rewords
the sidebar, the composer's hint and the buttons, sets `lang="ko"`, saves it on the server and keeps it over a reload; the chat's
text and a half-typed composer message are the same after the switch and a tap on EN restores every English word; the age on a
message and the date in its tooltip change language; the New session form keeps what was typed in it and rewords its labels and
placeholder; a choice saved on the server is the language at the first paint (recorded by a script that runs before the page's own); a
fresh apply of the markup changes nothing on any view in either language, so no element that script paints (the header's name, the
shell button's tooltip with the host from `api/config`, the sort button's label, the project list's fold button) carries a
`data-i18n*` attribute that the first apply could write over the script's text. The tests wait for the navigation to commit
before they read the page.
Existing tests changed (18 files, no English word changed): the ones that pinned the page's markup now carry the `data-i18n*` attributes in
what they pin (`test_composer_attach.py`, `test_header_fold.py`, `test_header_menu.py`, `test_name.py`, `test_new_session.py`,
`test_overview_actions.py`, `test_overview_columns.py`, `test_reload_menu.py`, `test_schedules.py`, `test_shell_drawer.py`,
`test_sidebar_header.py`); the ones that pinned a wording inside a script look for the key and the English table's text
(`test_lane_dormant.py`, `test_usage_digest.py`, `test_schedules.py`); the ones that cut a function out of `shared.js`, `machines.js` or
`sessions.js` and run it in node put `i18n_node.prelude()` in front, the English table and the lookup (`test_spawn_follow.py`,
`test_machines_ui.py`, `test_lane_cards_nowrap.py`); `test_colortool_wiring.py` (the colors control now sits in `#side-foot` beside the
language control); `test_prefs.py` (the `lang` pref and its refusals).
Not covered: that the Korean wording reads well (a person checks that), the strings sala itself sends (a queue note, an error text,
a quota label: shown as sent), the color tool's own text (a pinned shared file, English), a real phone's keyboard.

### `web/tests/test_new_session_created_name.py` new, 8: the name field is emptied when the created session shows in the list (Tue Nov 10th 2026)

After Create (or Start) succeeded the session reached the page's list while the name field still held its name, and the name check
answered "A session called <name> is running already. Pick another name." for the session the page itself had queued. Both pages now
empty the name field when they see the created session in their list (or the start reads Ready), if the field still holds that name;
the result line and the Open button stay, Create is off for want of a name, and nothing refills the field by itself (reading the
project list again skips its suggestion). Until then the typed name stays, because a queued start can still fail. A wrong answer is
the warning back under a session that started fine, a field emptied too early (a queued start that then fails has no name to retry
with, the first version of this change), a field that refills with another name beside the finished result, a different name the
person typed meanwhile wiped, or a fix that switches the running-already warning off for every name.
Held in a headless Chromium through each page's own submit against the stand-in sala: New session, Create, queued and starting
(the field keeps the name, no error text, Create off), the session in the list and the Ready link (the field and its error text are
empty, the result line and Open link shown, Create off, a click on it queues nothing); the project list read again leaves the field
empty; another running session's name typed afterwards shows the warning and keeps Create off; a fresh name enables Create and the
result stays; a different name typed while the start runs is left alone; a refused create, and a start that ends without the session,
keep the name with Create usable (the retry is queued under the same name). Quick session: the success test (the name kept while
queued, empty once listed, the result and link shown; a blank name is valid there, so Start stays available) and a start that ends
without the session keeps its name; a refused start keeps it too. Not covered: a real phone's keyboard.

### `web/tests/test_composer_touch_row.py` new, 2: the one-line composer row stays 48 px on a phone (Mon Nov 9th 2026)

The look sized the composer's Send button by `--ctl`, which is 44 px under a finger, so the one-line row grew from 48 px to 62 px on a phone. The button is now drawn at
30 px under a finger and reaches its 44 px tap area with an `::after` box that takes no room in the row, the way the paperclip's negative margins give it 44 px. A wrong answer is
a row that grows again (a Send sized by `--ctl`, or a tap area made by padding or margin), a tap area under 44 px, or a Send that changed size with a mouse.
Held in a headless Chromium at 412 px with touch emulation: the row 48 px, the button drawn 30 x 30, the `::after` box 44 x 44, a point just inside each edge of that square landing on
the button and a point just outside it not, the Shell button still at least 44 px; and at 1280 px with a mouse: the row 50 px, the button 32 x 32, no `::after` box.
`test_look_browser.py` now expects a drawn 30 px Send under a finger (it expected 44). Not covered, and why: a physical phone's touch handling (the tap area is read from the layout and a hit test, not from a real finger).

### `web/tests/test_slim_touch_rule.py` new, 8, and `web/tests/test_slim_touch.py` new, 4: a one-line row's button is slim under a finger on every page (Wed Nov 25th 2026)

The slim 30 px button with a 44 px tap area lived only in `index.html`'s own style (Send, then Reload as a second copy), so `/chat`, which does not load that style, kept a tall 44 px Send. The rule is now one
class, `.slim-touch`, in `style.css` (which every page loads), and the style guide in `web/README.md` says a one-line row's button takes the class and never a copy. A wrong answer is a second copy of the rule
in a page's style, a Send or Reload on a page that does not load `style.css`, a button without the class, a tap area under 44 px, a button drawn taller than 30 px, or a page that scrolls sideways.
`test_slim_touch_rule.py` is pure text: the rule is in `style.css` once (the `--ctl: 30px` rule and the `::after` box with `inset: -7px`, in one coarse-pointer block), `inset: -7px` is nowhere else under `static/`,
`index.html` sizes neither Send nor Reload under a finger, `#send` and `#reload-btn` carry the class, and every page with a Send or Reload loads `style.css` (when this row was written `/chat` was a page of its own with its own Send; its checks went
with the page, see the fourth step of the chat session below).
`test_slim_touch.py` holds it in a headless Chromium on a touch screen: the main page's Send and Reload drawn 30 px high with a 44 px `::after` box at 412 and 320 px, no sideways scroll at 412 and 320 px, and the Send 32 x 32 with no `::after` box under a mouse at 1280 px.
The text test also holds that `--ctl` is defined once, in `style.css`. Not covered, and why: a physical phone's touch
handling (the tap area is read from the layout, not from a finger; the hit test is held for the main page in `test_composer_touch_row.py` and `test_update_banner_look.py`).

### `tests/spawn.sh` and `web/tests/test_new_session.py`: an unlisted project agent is refused with the register command, not a page edit (Sat Nov 7th 2026)

`spawn --project` used to refuse a name not on the project's agents map with `ADD-TO-PAGE: <key>` and the YAML to add to the page, which no longer
reaches any reader once a project has a record in stackshot. It now prints `REGISTER: <key>` and stackshot's `post project-agent` command, and the
keeper's message carries the same command. `tests/spawn.sh` (the existing not-listed checks rewritten, +5 checks): stdout is exactly the marker and the
command; the refusal and the keeper's message hold no `ADD-TO-PAGE`, no `agents:` block and no "add the line"; the role is cut from the -main agent the record gives
(`--role scout`, `--role main2`) and is `<role>` when there is none; a mandate with a quote, a dollar sign and a backtick is escaped so the shell reads the original back; a plain
spawn of an unlisted name prints the command with `--front|--back`; the queue prints the marker and command again unindented at exit 3; a spawn that
exits 3 at run time says only the keeper can register the agent. `test_new_session.py` follows the new marker in `block`. Not covered: running the command (sala never runs it).

### The page's palette moved to stackshot's: `web/tests/test_theme_contrast.py` new, 126; four files changed (Wed Nov 4th 2026)

The page's colours were a warm grey with an orange accent; they are stackshot's now (a blue accent, `#fafaf8` and `#161617` pages), with the front badge and the
metered lane kept on stackshot's orange. A wrong answer is text a reader cannot make out (a muted or faint grey, a link on a user's bubble, a state word on its own tint, the
red unread chips in the dark theme, a badge's words on its fill), a status bar or splash that does not match the page, an orange that is the accent again (the front badge
turned blue), or a stale colour of the old palette left in a file. Kept: 120 measured pairs (60 a theme, pure Python over the tokens parsed from `style.css`, each at least
4.5:1: every text token on every surface it sits on, text on a solid fill, a state colour on its own 12% tint, the role badges on their 20% fills, the search highlight);
the dark theme's two declarations (system scheme and `data-theme`) agreeing, with every token a plain hex in both themes; the selected row reading `--faint` as `--muted`;
the stackshot values spot-checked; the front badge, its search twin and the metered lane on `--call` and never the accent; the two `theme-color` metas and the manifest
equal to the `--bg` tokens; no hex of the old palette left in any static file (the sala icon's orange is checked to be the one that stays). Changed: the unread count's
tests now hold `--accent-text` on `--accent` at 4.5:1 (they held white and 3:1), the header test the badge on `--call`, the machines test the two tile classes the
Machines tab got. Not covered, and why: a physical phone's status bar, the installed app's splash screen and the page behind the access proxy's login (none can be driven from this
box; the metas and the manifest are held to the tokens, and the render is measured in the existing browser tests). The screenshots are judged by eye.

### sala UI v2 served at `/v2/` as a layer over v1: `web/tests/test_v2_design.py` new, 15; `test_v2_layer.py` new, 29; `test_v2_browser.py` new, 4 (Wed Nov 4th 2026)

`/v2/` is the same app drawn with stackshot's look: a pass (`web/src/sala_web/v2/design.py`) rewrites v1's stylesheets, `index.html` and `app.js` when they are asked for
and caches the result by the source file's mtime, so v1 work that lands during the trial flows into `/v2/` by itself. A wrong answer is a v2 that drifts off its scale
(a size, weight, radius or spacing the design does not have, a letter-spacing or capitals, a second column width, the code face on prose), a rule the pass skips because it
sits after an `@media` block, a pass that finds no anchor in a changed v1 file and says nothing, a v1 page or file that is no longer byte for byte what it was, a second
installed app (a manifest or a worker registration on the v2 page), a `/v2/api` path that answers otherwise than `/api`, a transform bug that turns a page into a 500, and a
page that scrolls sideways, logs an error or lacks its font on a phone or a wide screen.
`test_v2_design.py` (15, pure text, no server): the output of the pass over every stylesheet `static/` serves (not `vendor/`) holds the five sizes (16 px on form fields), the weights 400
and 600 (500 on tags), no letter-spacing, no uppercase, radii of 0, 2, 4, 8 or the pill, spacing on the 4 px grid (2 px and under left alone), one 920 px column, and the code
face on code only (the old face's name appears nowhere outside comments); the page pass and the script pass find every anchor (a miss fails here, so CI shows it); every inline
icon the page draws is on the 24 grid with a 2 px stroke and round ends; a small rule per thing the pass does (shorthand `font:`, `bold`, the grid, the radii, the column). `test_v2_layer.py` (29, HTTP on the test app): `/` and
every `/static/` file byte for byte v1's; `/v2` redirects; `/v2/` is 200 with the title mark, the face and the additions once, no manifest link, no
worker registration; each stylesheet answers as CSS, transformed, with no other font named; the font served as woff2 with its licence beside it; `no-cache` and an ETag, and a
304 on the same ETag; `/v2/api/...`, an event stream and a write answering as `/api/...`; the prefix middleware on http and websocket scopes with the cookie and other headers
and the query untouched; a pass that raises falling back to v1's file and logging once, never a 500; the cache re-reading when the source or the pass changes.
`test_v2_browser.py` (4, one headless Chromium at 390, 768, 1024 and 1440 px, as `test_search_ui.py` drives it): the Agents, Schedules and Machines tabs, a chat, Search results and the
New session page each open on `/v2/` and are drawn; no sideways scroll; on 1024 px and wider the content column is at most 920 px; no console error, uncaught exception or
failed request (the two CDN stylesheets are blocked, so the run needs no network); the monospace face reports `loaded`; no manifest and no registered worker; the tab title starts with
`v2 · `. The conftest driver now keeps the DevTools events it reads (`CDP.events`), nothing else of it changed. Related suites run with the change: `test_installable.py`,
`test_lane_subscription_codes.py`, `test_theme_contrast.py`, `test_socket_compat.py`.
Not covered, and why: the 44 px controls of a coarse pointer (this driver cannot emulate `pointer: coarse`; the by-pointer sizes are in `extra.css` and seen only in screenshots); a
physical phone's browser, its status bar and the installed app (none can be driven from here); live data (long names, a full fleet, a populated board: the stubs are small); the
Quick session and lane pages in the browser test (they call sala's CLI, which tests do not run) and the Terminal view's own page and the Shell drawer (not restyled on purpose, see
`web/README.md`, "/v2"); that `/v2/` looks like the approved mockup (judged by eye from screenshots, there is no pixel test); a real websocket under the
prefix (the app has no websocket route today; the middleware is held on a websocket scope only); `tests/suites.map` was not re-measured for the three files (web tests are not
enforced by `suitemap.sh --check`). The suite table in `CONTRIBUTING.md` lists only the `tests/*.sh` suites, so it gets no row.

### The agent order kept on the agent, not on its name: `web/tests/test_agent_id.py` new, 5; `test_session_order.py` 7 → 14 (Mon Nov 2nd 2026)

The sidebar's saved agent order was keyed on the session name, which changes (`sala rename`, a conversation's title), so a renamed agent dropped to the end of its
project. It is keyed on the registry's permanent id now. `test_agent_id.py` (5): the id found through the conversation, the name or the tmux session, a row given to
one session only, the conversation beating a crossed name, and the registry file read (live rows only, a bad file gives none). `test_session_order.py` (+4, and the
7 now save ids): a recycle (new pids, panes and conversation ids, part of the fleet gone for a moment) keeps the order, a rename keeps the place and a new agent goes
last, an agent with no registry row is kept by its name, and an order saved by names is read (a renamed agent's old name through its aliases) and rewritten once as ids. A list is saved from the server's current list, never the page's copy:
a page that holds only defaults, or whose prefs failed to load, saves just the project it was dragged in and leaves the stored order of the others (and the other keys)
alone, and a page that cannot read the stored prefs saves nothing.

### `web/tests/test_fork_menu.py`: new, 6 (Mon Oct 26th 2026)

Fork moved from a header button to a **⋯** at the end of each sidebar row, because the header's fold is measured
to the pixel. A wrong answer is a fork of another session than the row's, a fork offered where it cannot work (a session with no tmux pane
to take a conversation from: the sdk lane's), a menu that stays open over the page or opens the session under it, a session started by
the menu itself, or an element added to the header. Kept: the ⋯ only on the rows that can be forked (a quick session is forkable, as
`lib/spawn.sh` allows; the sdk lane's row has none); the menu offering Fork with `side?from:<name>` for that very row, whole on the screen,
the click not following the row's link; the link opening the Quick session form with the fork filled in and nothing spawned; a quick session's
own menu; Escape, a click elsewhere, a second click, and the keyboard (Enter opens it with the entry focused, Escape gives the focus back to the
button: that check found the button hidden once the menu closed, so it kept no focus, and the order in `closeRowMenu` was changed); a phone
showing the ⋯ on the open session only; the header unchanged. Not covered, and why: a real hover and a real touch. Headless Chromium reports
`hover: none` and a fine pointer in every mode, so the stylesheet's `(pointer: coarse) and (hover: none)` rule never applies there; the
hover is held by focus (`:focus-within` shows the ⋯ as hover does), and the rule itself by a check of the stylesheet's text. `sala spawn --side
--fork-of <agent> --dry-run` was run by hand after the change: unchanged, nothing made.

### `tests/sessions.sh`: new, 54 (Wed Oct 21st 2026); one check added to `tests/spawn.sh`

The session registry (`lib/sessions.py`, `lib/common.sh` THE SESSION REGISTRY, `lib/sessions.sh`): a second file written after the
pane map, whose failure must never cost a session its pane-map row, so every check guards one of "lose a session" and "corrupt the
pane map", or the property the later phases rely on (an id that stays one session's). Kept: the id minted on `add`, a uuid4, the
row the map's (name, pane, cwd, `transcripts[0]`); the id the same after one and two renames with the old names as aliases, and a
repeated add making no second row; `follow` leaving the file byte-identical (a follow that flips back and forth must not rewrite it);
`lane_write`, `model_write`, `model_drop` and the `--project/--role` copy landing, an unknown lane refused as before, a mapped
session with no row getting one on its first field write and an unmapped one getting none; `retire` keeping the row
(`state=retired`) and removing the map row, a re-added name minting a new id and leaving the retired row untouched; the history copy
and the log lines; the listing (`--all`, `--json`); the three drifts a kill between the two writes leaves (a missed add, rename,
retire) reported with exit 1 and nothing written by `--check --dry-run`, repaired by `--check`, consistent on a second run, and a
lane the table and the row disagree on brought back; `--migrate --dry-run` printing one `would mint` line per row of a seeded map
(lane, model, effort, aliases from `salamander-renames.jsonl`, including a two-step rename chain) and writing no file, the real run
making them, a second run none, the map untouched; the pane map byte-identical across a run with the registry on, off and on a
corrupt `sessions.json` (the corrupt file left as it was and logged, `sala sessions` exiting 1 on it), a missing helper costing one
log line and no map write; `SALA_SESSIONS=off` writing no file, log or history and `--migrate` refusing; the registry waiting for the
pane map's lock and then landing, and eight parallel adds all landing in a valid file. Not checked: a real `rename`, `retire` or
`spawn` end to end with the registry on beyond what `ledger`, `ledger-recycle`, `retire` and `spawn` already run (their map-file
comparisons pass unchanged), a production dry run, a concurrent `lane_write` against `ledger_write` beyond the shared-lock check.
`tests/spawn.sh` gained one check: after a project spawn the registry rows carry project, role and the recorded lane.

### `tests/sessions.sh` 54 → 87 and `tests/sessions-spawn.sh` new, 21 (Thu Oct 22nd 2026)

The explicit signal for a fresh start (`lib/sessions.py` `prepare`/`abandon`/`record`, `lib/sessions.sh` `record`, `lib/hook.sh`
`session-start`, `lib/spawn.sh`, `lib/unpark.sh`). Every check guards one of "a start is recorded on the wrong row", "a start is
recorded twice", "the hook disturbs a session start" or "a failed spawn leaves a row". `sessions.sh`: `record` by name, by id and by the
8-character prefix, `why` kept and `--machine` stored; the same conversation twice (any `why`) leaving `sessions.json` byte-identical;
an unknown id or name, a missing or bad `--transcript`/`--why` and a retired name refused with exit 1 and nothing written;
`SALA_SESSIONS=off` writing nothing (file and log) and exiting 0; the pane map's lock waited for; `prepare` returning a uuid4 and the
same id to a second call, the row live with no conversation, the following `add` reusing it, `abandon` dropping a row with none and
keeping one with one; the hook per source (clear, resume, startup recorded with their why; compact and an unknown source nothing),
exit 0 and an empty output on every path, an `sdk-cli` run ignored, an unknown id, no id and no pane, off, the missing sala binary,
empty stdin, and ten kinds of garbage on stdin (text, truncated or wrong-typed JSON, a path in `session_id`, binary); the fallback by
the pane's tmux session name on a private server. `sessions-spawn.sh` (fake claude, private tmux socket): the spawned pane's claude
process and tmux session carry `SALA_SESSION_ID` equal to the one live row's id, with the first conversation on it (`add`); a name
with a live row keeps its id; `SALA_SESSIONS=off` exports nothing and writes nothing; a spawn whose claude dies leaves no row and
one `abandon` log line; `sala unpark` adds the fork as `resume` once (not `add`), the map moving as before, and recording it again
changing nothing. Not checked: a real Claude Code firing the hook (the fake runs none; the payload fields are the documented ones),
`claude -p`'s `CLAUDE_CODE_ENTRYPOINT` inside an sdk-lane pane, the settings entry (not in this repo).

### `tests/sessions.sh` + 33 (`sala sessions tag`, Sat Oct 24th 2026)

`lib/sessions.py` `tag`, `lib/sessions.sh`, `lib/common.sh` `sessions_tag`. Every check guards one of "a field lands on the wrong row", "a
write changes more than it was asked to", "a refused tag writes anyway" or "a registry file is damaged". Kept: set by name, by id and by the
8-character prefix; `--project-key` landing in `project` (and the published copy's `project_key` equal to it); only the given fields
changing (name, id, state, pane, lane, transcripts untouched); `--dry-run` leaving file and log byte-identical; the same tag twice leaving
`sessions.json` byte-identical; `resolve role:<project>/<role>` finding the row afterwards, and exit 2 once a second live row fills the same
role; ten argument errors (a bad role (upper case included), a missing value, whitespace in the project, `--project` and `--project-key`
disagreeing, no session, two sessions, no field, an unknown option) and three unknown sessions (also under `--dry-run`) each refused with
exit 1 and the file byte-identical; a retired row refused by name and by id; a corrupt file left as it was; `SALA_SESSIONS=off` refusing;
the pane map's lock waited for. Dropped (not written): the exact wording of the messages beyond "no session" / "retired" / "also fills".
Not checked: the command against the live registry (the tests use a temporary state directory).

### `tests/autorecycle.sh`: 81 → 56

Kept: what launches and when. Nothing for 0 board items or a failing command; one recycle at once on a busy box; its
unit's `KillMode=process` (the driver must outlive the unit, or a recycle dies mid-relaunch) and lock settings; requests
recorded, cancelled, served once, expired; the hourly limit; no recycle with the map frozen; the cued recycle run for
real (the busy pane skipped, then relaunched by its retry worker); the CLI auto-update (the update at once with
`--no-recycle`, one relaunch per version, its unit and lock; a box the update unit found offline gets its try back and is
launched again on the next run, a real attempt keeps it, a retry run posts nothing of a box that stays offline);
`update --no-recycle` (no relaunch, no wait for the lock).

Dropped:
- the posts' trigger and requester wording, the update post's shape, "watch posts nothing for either".
- the log lines: hourly limit, expiry, the auto-update and relaunch lines, "no idle wait logged" (the launch count
  already shows it).
- `--when-idle --list`'s display, the usage line, the request's "cued at the next run" text.
- `SALA_RELAUNCH_KIND=auto/update` on the launch lines: it changes only the words a waiting pane is told.
- `provision --help`, the other launches' unit names: config echoes and trivia.

Kept from the provision sets: the relaunch of a box that answers ssh again, once per `SALA_RETRY_EVERY`. It counts launches of
`provision --no-recycle`, which proves an automatic provision never recycles the fleet.

Added after the cut (Mon Oct 12th): served ids the board reports cleared. The real `post_recycle_hook` runs a
stub command; a command that fails hands over nothing, a report naming `none` changes nothing, a report naming `s1, s2`
drops s1 from the served ids and keeps s2, which does not recycle again; s1 flagged again then recycles once.
The board's cached answer from before the clear is asked again (without that, a stale listing still naming s1 recycled
the box once more). `<id>@<epoch>` tokens: a new set time for the same id recycles, the same token does not, a bare id in
the report clears the token. On main a served id was never counted again, so one item, flagged again for a new change
two hours after its auto-recycle, waited for the owner's cue. One check reads the post's text (the id shown without its
`@<epoch>`): the epoch is a machine field, and a post naming it would read as an unknown item.

### `tests/busyhooks.sh`: 68 → 44

Kept: the whole busy check. `hook stop` from every payload shape (exit 0, silent, a record or none), the record and its
stamp, the waiters, `is_idle` with a busy record (a shell task; a subagent, a monitor, a workflow), an empty one, a stale
one, the parked fork, the 10 s settle; `hook post-tool` silent without a flag and without reading stdin, the line once
per relaunch and again for a new one, silent after the clear; pruning and clearing; the ready path end to end (busy by
its record, the flag, not relaunched while busy, relaunched at once on the empty record, the flag down, the worker done).

Dropped:
- `is_idle_reason`'s exact sentences (the busy verdict stays), the line's text on its own, the words per kind, the kind
  from `SALA_RELAUNCH_KIND`, the config override of the text, the flag's `what`.
- the worker's wake log line, the closure post naming the pane.
- the second ready-path run (`SALA_RELAUNCH_KIND=update`): the kind changes only the words, so it repeated the first.
- the no-flag timing echo (reported, never checked).

Borderline keep: "flag up: additionalContext = the relaunch notice" compares the exact line. The JSON is parsed by Claude
Code, and the line carries the `sala ready` instruction the ready path depends on.

Added after the cut (Sat Oct 10th): a claude whose only child is a plugin's MCP server (`CLAUDE_PLUGIN_ROOT` in its
environment) is idle by the child-pid guess, and one with a plain child beside it is busy naming only the plain child.
A recycle skipped most panes because a plugin's MCP server read as background work: a session never relaunched.

Added for the auto-armed artifact watch (Sat Oct 10th; 6 checks): a record holding only the watch Claude Code arms
on publish (its description text) reads idle and keeps the URLs; the watch beside a shell reads busy, the shell named; the
same words on another monitor, or other words after the URL, still count. End to end, `revive --only` relaunches a pane
whose only task is the watch as it is: nothing reaches the resumed session's inbox and the sweep says nothing of the watch
(the CLI arms it again on the resume; a watch the session itself stops comes back only on the user's own message, which is
why sala neither stops nor re-requests one); a pane with the watch and a shell stays as it is. A recycle skipped panes
for the watch alone; a pane read idle with real work beside the watch would lose that work at /exit. The fake claude
logs what reaches its messaging socket (`FAKE_SOCK_LOG`, a thread, so no child process appears under it).

Added for every artifact watch label (a follow-up, Sun Oct 11th; 5 checks): with only "auto-armed on publish" exempt,
a watch the session armed on request ("watch requested") kept its pane busy for ever, and the auto-armed watch came back
after a relaunch as "re-armed on session resume" and blocked the next recycle; no artifact watch is work in
flight. Each of the seven labels Claude Code 2.1.296 writes alone reads idle and keeps the URL; "watch requested" and
"re-armed on session resume" are checked on their own as well; a requested watch beside a shell reads busy, the shell
named and the watch not counted; near misses (more words after the label, a cut-off label, another case, two labels)
still count. The earlier near miss "(watch requested)" on a monitor became "(watch started)", an unknown label.

### `tests/mod.sh`: 37 → 34

Kept: `mod_request` (no stamp, a stamp, a stale stamp, an old protocol, the state-dir fallback with and without
`XDG_RUNTIME_DIR`, no reply, no socket, no process); the request line the mod parses; `mod_env_prefix` behaviour
(appended, never clobbered; off when switched off, absent or needing quotes: a bad launch line means no resume);
`resume_cmd` and `spawn` carrying it; `pane_draft` (either the mod or the screen counts); `pane_exit`'s refusals (the
session untouched); `pane_rename` and its keys fallback; a recycle through the mod, refused by it, and by keys once the
stamp is stale.

Added after the cut (a follow-up, Fri Oct 9th): a `spawn --fork` whose claude comes up and dies 3 s in must fail and
leave no pane-map row (the old `wait_for … claude` passed in those 3 s, and spawn renamed and mapped a dead pane). unpark
uses the same `resume_wait` and has no suite of its own.

Added after the cut (Sat Oct 10th): the mod refuses the exit while a turn runs (`reason: turn`), `pane_exit` returns 4 and
types nothing, and the recycle skips the pane as transient, the session untouched. On main the refusal fell through to the
keys and typed /exit. The mod's own tests (`claude plugin test mod`) hold the mod side: refused while the main loop's or a
subagent's turn runs, ok once both completed, and a session start clears a turn a crashed process left open. Until then
the mod ran /exit mid-turn, the CLI handed it to the running turn as a queued prompt, the model read it as text, and the
pane never exited.

Added after the cut (Sat Oct 10th): `resume_send`, the one place a resume line is typed (the sweep's phase 3, the
self-worker, unpark). It types nothing into a pane running claude, nothing for a conversation live elsewhere, and of two
runs racing into one shell exactly one types. On main two retry workers that woke together both relaunched
one pane, and the second resume line sat in the first one's prompt box, blocking every later
relaunch of that pane as "unsubmitted text".

Added after the cut (Sat Oct 10th): `pane_exit` types no /exit for a claude already gone (it would land in whatever runs in
the pane), and in tests/sets.sh a finished retry worker leaves no pid file. On main the worker's EXIT trap read its local
`pidf` after it was gone ("pidf: unbound variable") and left the pid file and waiting flags behind.

Added for the auto-armed artifact watch (Sat Oct 10th; 3 checks): a mod loaded before the fix still refuses the exit
for the watch. When its refusal names monitors only and this stretch's busy record says they are all auto-armed watches,
`pane_exit` types /exit and the pane is relaunched as it is; a refusal naming a shell, or a record with a shell beside the
watch, stands. Without it every pane started before the deploy would be skipped (then deferred and retried every 2 min)
until a hand relaunch. The mod's own tests (`claude plugin test mod`) gained one: the watch alone is answered ok; beside a
shell the exit is refused naming only the shell; other wording on a monitor, or the wording on a shell, is refused.

Added for every artifact watch label (a follow-up, Sun Oct 11th; 2 checks): a mod loaded before the follow-up refuses
the exit for a watch armed on request too; the bridge takes a record holding only a "(watch requested)" watch as the
watch's refusal and relaunches the pane by keys, and still lets the refusal stand for an unknown label on the monitor. The
mod's own tests gained one: the exit answered ok for a watch alone under each of the seven labels; a requested watch beside
a shell refused naming only the shell; near misses refused.

Dropped: the exact prefix string (its behaviour is checked right after), "the prefix changes the one command only"
(bash semantics, not sala), "an answered draft request writes no log line" (log trivia).

Added for the message marker (Mon Oct 12th; asked for by stackshot, whose quote-origin check reads a pane's transcript;
7 checks): every message `tui_send` types (spawn's brief line, `--prompt`) goes in as `<!-- sala --> …` and a slash command
bare. The CLI records a typed message with origin "human", as it does the user's own, so a line of a sala-typed brief would
pass as the user's without the marker; a marker on `/exit` or `/rename` would turn the command into a message (the pane never
exits, the name never takes). A marked line left in the box is sala's own and is cleared before the next command; someone's
draft still refuses the send with nothing typed; spawn's brief line carries the marker end to end, and nothing else spawn
types does. The fake claude logs every line that reaches its composer (`FAKE_TYPED_LOG`). Kept under the rule: a program
(stackshot) parses the exact string, and a broken slash command loses the relaunch.

### `tests/guard.sh`: 106 → 82

Kept: the whole deny table (reboot, CLI update, tmux kill-* on the fleet's server, kill of a claude process or group,
`SALA_TMUX_SOCKET` from the environment and the config); the master's pane exempt and another pane denied; a pane on a
private server passing; every fail-open input.

Near misses, one row per kind (they are the guard's precision): an echoed word, a grep pattern, a git message, a
heredoc's body, a trailing comment, another installer, a systemctl verb on reboot.target, `shutdown -c`, a claude
subcommand, downloading the installer, reboot as an argument, `tmux -L … -f /dev/null`, `tmux -S <private>`, a tmux
command that kills nothing, a pid that is not claude, a pid that does not exist, a job spec, `$(pgrep …)`, a pipe to
xargs, a pkill path under `~/.claude`, a pkill of something else, ssh, and sala's own update and reboot verbs.

Dropped:
- the other near-miss rows of the same kinds (a quoted echo, a second grep and git message, the quoted and `<<-`
  heredocs, a leading comment, apt and uv, a second systemctl and claude subcommand, `command -v` and `test -x`,
  `-L x` and `-Lx`, capture-pane, `-S` default list-sessions, `kill $pid`, `kill -l`, a pkill path under
  `/tmp/claude-<uid>`, `sala cue` with a quoted reboot, `salamander recycle --update`).
- the deny reason's exact wording (the pane and master named, the private-server hint, `<you>` outside tmux): a fix is
  still required in every deny (since Thu Oct 15th 2026 the `sala op … --words` one, never `sala cue`).
- the timing report (never a check).

Added on Thu Oct 15th 2026 ("No master session"; 6 checks, 82 → 88): the fix names the queue's verb for the
kind — a CLI update → `sala op update`, a tmux kill-* → `sala op retire <session>`, a kill of
a claude → `sala op retire <session>` with `revive --only … --force` named for a relaunch — and neither the master nor
`sala cue` (a session reading the deny must find the one door);
with no master configured the former master's pane is denied like any other (the exemption is the master's,
and there is none). The hook's logic is unchanged, so the table above still holds.

Changed Nov 27th 2026 (a reboot is queued with the owner's words): a reboot's deny names `sala op reboot --from NAME --words`, checked on `sudo
reboot` and for three more reboot shapes (`reboot`, `systemctl soft-reboot`, `telinit 6`), and every deny's verdict requires the `sala op … --words` fix; a CLI
update's deny must not say "not queued".

Added on Thu Oct 15th 2026 (1 check, 91 → 92): `sala op spawn … --from --words` passes as sala's own verb (the
queue's new verb must reach the queue from a session). The hook's logic is unchanged: every `sala`/`salamander` command is
exempt, so a raw `sala spawn` from a session passes too — spawn calls no guard of its own, and a spawn skill relies on
that; whether the project spawn should be queue-only is open (the suite asserts nothing about the raw form).

### `tests/reauth.sh`: 17 → 7

`--done` hands a forced fleet recycle to the master, so what stays is what keeps it from cueing one for nothing: nothing
cued while the connector needs authentication, failed to connect, fetched no tools or has no status; the exact cue the
master acts on (with `--from`); the hand-over to `sala cue`.

Added on Thu Oct 15th 2026 (no master; 1 check, 7 → 8): with no master `--done` prints the exact `sala op
recycle --force --from <you> --words "<the owner's words>"` line, queues nothing (the queue takes only the owner's words
verbatim, and these are the verb's own) and exits 0. The master checks now name one through `SALA_CUE_TARGET`, on a private
tmux socket directory (`TMUX_TMPDIR`), so the cue's "not live" answer proves the hand-over.

Dropped: the usage lines, the sign-in link and its follow-up line, the login's arguments and the name's `claude.ai `
prefix, several words, a missing connector's message, `--done` not starting a login, the cue without `--from`: a broken
`reauth` login loses nothing.

Borderline keep: a token-looking value in a failed login's output is masked. Not a loss path, but it follows the rule that
a secret is never printed.

### `tests/sets.sh`: 37 → 22 (+16 for the later addition, below) and `tests/sets-master.sh`: 19 → 10

Kept: the set state under ten parallel writers (no write lost, one "set closed"), a settled pane ignored, takeover
(superseded sets; a newer recycle stops a worker), a real recycle leaving two panes behind and closing the set when they
come back, a give-up posting "closed at" exactly once and never "set closed", two workers on one set, a deferred pane
closing its set through watch and leaving the deferred list. The master's own pane: counted outstanding at once while the
first post goes out, settled by the self-worker, relaunched in a clean recycle, given up once when it fails, relaunched
by a retry worker when handed off.

Added after the cut, both checks of the set file: the failing master's resume comes up and dies
3 s in, and the set must say 1/2 and closed (the old `wait_for … claude` check counted it relaunched, 2/2, "Recycle
done", whenever the 1 s poll landed while it was up); the clean recycle's master registers 6 s in, past
`SALA_RESUME_WAIT`, and the set must still say 2/2 with nothing outstanding (a slow start is never a failure).

Dropped: every headline and bullet wording check (the label's format, the emoji, the per-pane bullets, the retry note,
"not relaunched yet", the timing bullets, "open it on claude.ai"), post counts that only guard noise ("no other closure
post", "two posts in all", "the sweep did not post"), and the old-style post's absence. Where a headline carried state
(n/N, closed) it became a check of the set file instead.

Added for the board after a late relaunch (Mon Oct 12th; 11 checks in `sets.sh`): the post-recycle
command stubbed to a file of `<started>|<skipped>` lines, on the flows the suite already runs. The driver's call names
the two panes a real recycle left behind; the retry pass that brings them back calls again with the recycle's own
`started` and nothing skipped, at most one call per pane back. In the give-up flow the pane that comes back is reported
with the other still named, and the give-up at the window's end adds no call. Two workers on one set each name the
right remainder (w2 while w1 comes back; nothing after w2; no call while both are still skipped). Nothing fires for a
set the driver has not reported through (no `hook=1`), for a worker stopped by a takeover, or for a settle the set
ignores (someone else's pane); watch's deferred relaunch reports with the set's start. On main the driver's calls and
the six negatives pass and the five late-relaunch checks fail: nothing told the board once a retry worker or watch
relaunched a skipped pane, so an item whose mover came back later
stayed in the user's queue as "Pane recycle needed". Like the `phases.sh` borderline keep, not a loss path, but a
program parses it: the board's flag is what the user sees.

Added for the panes sala must not relaunch (Tue Oct 13th 2026; 6 checks in `sets-master.sh`): with
`SALA_NO_RELAUNCH` naming one of three panes, a recycle's sweep relaunches the unlisted pane and leaves the listed one
alone, its summary saying so; the listed pane is in neither the skipped rows nor the post-recycle hook's skipped file,
and the set counts N=2 (the unlisted pane and the master's) with nothing of it outstanding; `revive --only` on it refuses
and relaunches nothing; `restore_session` refuses it. A loss path: a pane launched by hand on its own API key
would be brought back by sala's launch line without that key.

Added for deferral (Thu Oct 22nd 2026; 16 checks in `sets.sh`, 1 changed in `busyhooks.sh`): a recycle skipped
a pane that had said `sala ready` repeatedly and gave it up at the window's end, because its background Bash loops kept the
registry state at `shell`, which the retry worker read as transient. A pane lost to the next recycle with its work in
flight is the loss path. (1) A ready pane whose registry state is `shell` goes on the deferred list at once: the worker
ends long before its window, the log never says "still skipped", the set keeps the pane outstanding with nothing given up
and not closed, the report names it as deferred, its claude pid is unchanged (nothing relaunched earlier than before),
`watch` leaves it alone while the state is `shell` and, with the state back at `idle`, relaunches it and closes the set 2/2.
(2) The window's end defers a pane still pending (an unsubmitted draft): on the deferred list with its reason, outstanding
in a set that stays open, no "closed at" post, the report naming it as deferred with the draft as the reason; `watch` does
not relaunch it while the draft stands (the new guard in `deferred_revive`: each try would start a retry worker), and
relaunches it once the draft is sent, closing the set 1/1. The old give-up section now gives up a pane that is gone (a
real give-up, "closed at" once, no "set closed"). On main both new sections fail (nothing is deferred; the pane is "still skipped" or given up).
(3) The waiting line the PostToolUse hook gives a session says to stop its own background watches (TaskStop) and put what
they were waiting for in a `sala note` before `sala ready`: the existing exact-line check in `busyhooks.sh` takes the new
text and fails on main. Not a loss path in its own right, kept because the line is the only thing that frees a pane from
its own shells.

Added for the short deferred-pane bullets (Thu Oct 29th 2026; 10 checks in `sets.sh`, 11 in `holders.sh`, 1 changed in
`holders.sh`): Recycle posts named a held pane with a long reason that carried pids, uptimes, task ids and commands
(`registry says 'shell' (a turn or a dialog is running); running under it: pid 31, up 5 h, task …: until ! pgrep …`), and three
different sentences for it in the first post, the "n deferred" post and the 🔄 follow-ups. Now one line per pane, the same in all three
(`common.sh`, `hold_bullet`): `<session>: busy for <age>; sala relaunches it once it is free` (a turn or a dialog), or
`<session>: its <n> background tasks ran for <age>; sala relaunches it once they finish` (`its 1 background task ran for …`), with
the age in short words (35 min, 2 h, 1 day). `holders.sh` (unit): the age words at their edges; three holders under a registry
`shell`, one holder under `shell`, one child under an idle pane, registry `busy` and "a turn is running" (the /exit refusal), a `shell`
row with no process behind it (worded "busy", never "its 0 background tasks"), a row that cannot be read (no age, both parts of the
line still there), a draft, a prompt, the idle-settle wait and a parked pane (neither kind: left to the caller's own text), `scan
--summary`; every bullet checked for no pid, task id, subagent id, command or "registry". `sets.sh` (end to end): two panes whose
registry says `busy` through a real `recycle --force`, the retry window ending and `watch` relaunching one: the first post's bullet,
the deferred post's bullet and the 🔄 follow-up's bullet for the other have the same words (only the age may differ), none of the three
posts has a pid, an uptime, a task id, a command or the registry wording, and the revive log still holds the long reason; the ready-but-
`shell` pane's deferred bullet is the short form; a 🔄 post prints a tasks bullet and a busy bullet whole while an old-style reason
(a dialog) keeps "still waiting, <why>". Existing assertion changed: `holders.sh`'s `shell` reason no longer says "(a turn or a dialog
is running)" but "(background shells or tasks hold the pane)"; its "registry says 'shell'" head, which `transient_skip` and `reboot.sh`
match, is unchanged. Not checked: the tasks bullet through a real recycle (the fake claude has no child process to count; `holders.sh`
covers it with real children), and the watch's 3 h "not relaunched after …" post, which still names the holding commands on purpose.

Added for the grouped hold lines (Tue Nov 3rd 2026; 6 checks in `sets.sh`, 1 changed): the first recycle post listed every pane held back
for the same reason, one line each. Now panes held for the same reason are one line with a count once more than 5 share it
(`common.sh`, `post_group_bullets`): `all 45 sessions were relaunched 4-16 min ago on 2.1.317: each rests 30 min, then sala relaunches it`
(the minutes as a range, the resting-until times left out, the rule kept); a busy pane and a pane held by background tasks by kind alone
(`8 sessions are busy; sala relaunches each once it is free`); any other reason by its text. 5 or fewer keep a bullet each, the session
named. The 🔄 follow-ups (`30 sessions still waiting: …`), the deferred post and the closed-at post group the same way, before the
12-bullet cap. `sets.sh` builds sets by hand (no pane) and reads the post from the stub poster: 45 resting panes, exactly 5 (names kept),
6 (one line), two reasons of 7 and 8 beside a pair, a 🔄 post of 30 resting panes beside one with its own reason, and a deferred post whose
set still records every pane's bullet. The cap check now gives its 15 panes 15 different reasons (15 with one reason are one line).

### `tests/psets.sh`: 48 → 26

Kept: no set for a clean run; the set and its items split by kind; one master message, never twice, with the exact
`--settle` and `--waiting` commands the master runs (a wrong set id or step would settle the wrong item); `--waiting`
and `--settle` on the set's items (a missing item refused); a failed step joining the open set, retried by its worker,
settled and recorded; the last settle closing the set, which then refuses `--settle`; a give-up closing it once; an
offline box keeping its set open until a later provision of it settles it, clean or with leftovers joining the set.

Added after the cut (`provision --only`, Fri Oct 9th): an unknown step name is refused before anything reaches a box; a
whole-fleet `--only settings` run sends each box (this one included) the steps with `--only settings`, then
`--check --only settings`, in that order; it sends no CLI update, takes no recycle lock (so never recycles; the call has a
timeout, since a recycle would hang in the fake claude) and makes no provision set (a set's retry worker re-runs a whole
provision of its boxes). An `--only` run that recycled or ran every step would change the fleet beyond what was asked.

Added after the cut (Sun Oct 11th): `--only` always includes `repo` when a step script lists it. With a steps
script listing `repo` and `settings`, `--only settings` to a box sends the steps with `--only 'repo,settings'`, in the
apply and under `--check`. Without it a step named alone never fast-forwarded the checkout first, and the machines stayed
behind, the step failing on the stale checkout.

Dropped: the posts' headlines, bullets, label format, "needs you" and the 5th-field leaks, the terminal report and
`--check` wording, `dur_words`, "no post while…", fleet-post absences, "nothing to the master" for offline and failed
items, the second message checks, `--sets`' display, and the recycle-set headline section (`sets.sh` covers recycle sets).
Where a headline carried state it became a check of the set file instead.

### `tests/briefing.sh`: 136 → 48

Kept: the delivery guard (a digest that never read Gmail is held back; an empty result, a failed run and the auth
sentinel post the failure notice instead of the digest); the payload Slack accepts; a linker that hangs, fails or prints
nothing never stops the post; `reply.sh` puts `thread_ts` in the payload (else the reply lands outside its thread), not
without one, and refuses a bad ts (one per malformed shape) or an empty text before anything posts, takes the text from
stdin and runs through a symlink; `lib.sh` sources from anywhere without exiting its caller, and each script finds it;
`systemd-analyze verify` of the six units (it also fails on an ExecStart that is not executable).

Added on Wed Oct 21st 2026 (`units.sh`, 9 checks): each of the three services carries `BRIEFING_BACKEND=cli`, an empty
`BRIEFING_CLAUDE_CONFIG_DIR` and `UnsetEnvironment=ANTHROPIC_API_KEY ANTHROPIC_CUSTOM_HEADERS`, so the briefings run on
the bedrock lane with no local drop-in; one check per unit and line (the lean summary's `BRIEFING_BACKEND=cli` among them; the
forwarded-address and release units must NOT force a backend, or the key would never be tried).

Added on Sun Nov 1st 2026 (`tests/briefing/apicredit.sh`, ~55 checks, and the changed parts of `sdk.sh`, `readguard.sh`
and `sdklane.sh`): the API key is used while the shared credit record (`${XDG_STATE_HOME:-~/.local/state}/api-credit/state.json`,
`lib/api_credit.py` the writer, `lib/api-credit.sh` the pure-bash reader) holds no refusal less than `API_CREDIT_RETRY_S` (6 h) old.
Guarded: both readers agree on every case (no record, 60 s, 21599 s, exactly 21600 s, 7 h, a stamp in the future, the retry override
and its bad values, garbage, a record without `refused_at`, compact and pretty-printed JSON, the default location); a refusal is told by
"credit balance" in any case and nothing else; the write is atomic, mode 700 directory and 600 file, the detail cut at 200 characters,
a new record replaces the old one, no temp file is left, an existing directory keeps its mode; `clear` removes the record and is quiet
without one; `sdk_run.py` against a stub SDK writes the record on a refused result, a `billing_error` message and a `ProcessError`
whose stderr says "credit balance", clears it on a working turn and leaves it alone on any other failure; the SDK run's environment
carries none of the bedrock lane's routing (the units run under `lane exec bedrock`); the forwarded-address and release units no longer force
`BRIEFING_BACKEND=cli`; on the sdk lane the tests stamp a refusal at an epoch in the far future (the real clock reads it as old,
`SALA_LANE_SDK_NOW` a minute after it as fresh) and check `lane_check`, `resume_cmd`, the table, the switch and the wrapper's own gate
against it, and that the driver writes the record when it leaves on a refused turn. The tests' record lives in a temporary
`XDG_STATE_HOME` that is removed pass or fail.

Added on Thu Oct 22nd 2026 (`holds.sh`, 29 checks): the morning summary's "New holds (last 24 hours)" block,
which `holds.py` fetches from stackshot outside the model (so `guard.py` stays as it is). Each check guards a way the
briefing could fail, leak or be steered: both shapes of the section (the session-start brief `/client/brief` returns, and
board.md's head) parse and nothing else gets through, since a wrong parse drops a hold or puts a count into the digest;
a hostile subject (angle brackets, control characters, a fake closing tag, a long line, 30 holds) is cleaned and capped, because
the text is data the model reads; the token goes out as a bearer header and appears in no output; a refused token, an
unreachable server, a server that never answers (the cap) and a missing token file each end as exit 1 with one stderr line;
`fetch_new_holds` turns that into a note with no block (partial output dropped, no temp file left); `summary.sh` with a fake
`claude` and `BRIEFING_NO_POST` puts the block in the prompt, leaves holds out of it when there are none, appends the failure
line to the run's `.err` log after the run's own stderr, and posts the digest in all three cases. A stand-in for stackshot is a listener on
127.0.0.1 and no real token is read.

Added on Fri Oct 23rd 2026 (`lean.sh`, 77 checks, plus 4 in `units.sh` and 2 in `source.sh` for the new pair and
scripts): the lean morning summary, where code reads and trims the unread mail (`gmail_fetch.py`) and one model call with no
tools writes the text (`summary-lean.sh`). The fetch runs against `lean_fake_portal.py`, a listener on 127.0.0.1 that
speaks the portal's MCP with made-up mail in the portal's shapes; the model is a fake `claude`; the Slack API is a counting
listener, so "posts nothing" and "posts once" are measured. Each check guards a way the digest could be wrong, leak or
double: the bearer token is accepted, the fetch's own user agent is sent (an edge may refuse a library's default agent), only the
five Gmail reads go out and each passes `guard.py` (a send, draft, label or Drive tool is refused before a request), the
token and the refresh token appear in no output and the refresh token is never used; trimming drops quoted replies,
signatures, newsletter footers, HTML and links, shows dates in the digest's time zone, makes one item per thread with the thread id the
`[gmail:]` marker needs and both unread messages' new text, reads a news alert mail as item titles and destination URLs
(redirect and footer gone, a repeat once), keeps the whole block under the cap by dropping the lowest priority and counting
what was omitted, keeps the true unread count, and lets no mail close the data block; an empty mailbox is a digest with zero,
a masked next page is `N+`; an expired token runs the warm command once and ends as exit 3 when nothing renewed it, a
renewed one carries on, a fresh one never runs it; a refused login, an OAuth answer, an answer that is not a result list, a
JSON-RPC error, a bad token, a missing login file and an unreachable portal are distinct exits with one stderr line and no
block. `summary-lean.sh` is checked for the model call's exact flags and no tool, MCP or settings flag, the system prompt
whole, the mail and holds block on stdin, `SALA_BRIEFING_MODEL`, a Bedrock lane's variables and `BRIEFING_CLAUDE_CONFIG_DIR`
reaching the call, the count line and time from code (a number the model wrote is overwritten), the usage line, no post by
default, one post for `--post` and for `BRIEFING_LEAN_POST=1`, `BRIEFING_NO_POST` honoured, and for a refused login, a
failed read and a run that read nothing a 🚨 notice in the file or in the sala-admin app's DM, with no digest and the model never called;
a failing, `NO_REPLY` or greeting-less model answer is a failed notice and a failed call is retried once; `lean-compare.sh`
prints old and new for a day; the lean units fire at the time set in the unit with `--post`. Not covered: the live portal and the live
renewal of the stored token by the warm command (the first side-by-side run is that check).

Added on Wed Oct 14th 2026 (`readguard.sh`, 80 checks): the read guard `contrib/briefing/guard.py`, which
refuses a portal call that is not plainly a Gmail read before it runs. Every check guards a path that can send, draft,
label or touch Drive through the portal, or lose a digest: the portal's call shapes pass; each write and each
evasion kind (a computed name, an alias, a mixed call, a comment, a concatenated string, destructuring, a default
parameter, reflection, `import`, an escaped or lookalike identifier, a free identifier from the enclosing scope, a
second statement) is refused with the reason the model gets; the hook is on the `claude -p` call and on the SDK runner
and not on a non-briefing `claude -p`; a refused call is not counted as a read nor reported as a write but is named;
`BRIEFING_NO_POST` posts nothing. One row per kind; the same evasion in a second spelling is not a second check.

Added on Wed Oct 14th 2026 (`readguard.sh`, 6 checks): the read guard's load check, which holds a
digest back when the run made portal calls and `guard.log` gained no line (a guard that did not load would otherwise
fail silently). One check per kind: portal calls with no new line (held back, the alert names the run and its log);
portal calls with the hook's line, written by the real hook run from `--settings` (posted); a direct-connector run with
no line (unchecked, posted); the SDK fallback, where the count from before the SDK attempt carries over to the
`claude -p` rerun and the SDK run's portal calls count after its log is moved aside (two checks, each fails if the rerun
takes its own count or drops the SDK's calls); `run_claude_retry`, which keeps the first run's count. The fakes in
`portal.sh` and `sdk.sh` now write the hook's line, so their portal runs still post.

Added on Thu Oct 15th 2026 (no master; `sdk.sh`, 3 checks): `release-watch.sh cli-owner`, the session a new
Claude Code release is relayed to: sala's master when there is one, else `RELEASE_WATCH_CLI_OWNER` (the environment, else the sala config's line;
unset: nobody is told), and the override. A fake `sala` (`RELEASE_WATCH_SALA`) answers.

Added on Fri Oct 16th 2026 (front agents; `sdk.sh`, 5 checks): the release watcher's relay to a front
agent. A recipient named `*-main` gets `[for the user]` as the first line of the message (the SDK prompt on the runner's
stdin is read back: the line, then the text unchanged), because a front agent takes a message only then; any other
recipient gets the text unchanged, with no such line. The Ubuntu LTS notice goes to `RELEASE_WATCH_UBUNTU_SESSION` with the plan's page `RELEASE_WATCH_UBUNTU_PAGE`
named (the main loop run end to end with a fake `curl` and `gh`: the recipient, the page and the first line of what it is sent;
with neither set the notice is posted and nobody is pinged; the session from the sala config's line too). Since Sat Nov 28th 2026
the `*-main` name decides only where there is no role and `SALA_CHAT_SESSION` is unset (the entry of that date, below).

Added on Thu Oct 22nd 2026 (`links.sh`, 15 checks beyond the earlier ones): the session links in a post now
point to sala's own session link, built as `session_url` builds it, for every session `sala spawn --list` shows, with or
without a claude.ai bridge. This is an exception to the dropped link-shape checks, for two reasons the rule names: a link
that is wrong sends the owner to a dead or wrong page from a post they act on, and the name matcher is built from live session
names, so a name with regex characters (`x.*`, `a+b(1)`) must neither break the linker, which would cost the post its links, nor
link other text. The checks: a bridged session links to sala and not claude.ai; an unbridged one links to sala; a listed
session whose claude exited does too; an unknown name, a longer name that merely starts like a session, and the registry's `?`
placeholder stay plain; regex-character names link as themselves and match nothing else; code spans and existing links are
untouched and board ids and `repo#N` still link; `SALA_SESSION_URL` sets the template, and empty means claude.ai for a bridged
session only; five awkward names (`/ ? # ~ * ' ( )`, a CJK name, `+`) get exactly the url `lib/common.sh`'s `session_url` gives,
which is the guard against the linker's copy of the encoding drifting from sala's. The linker-failure cases above stand.

Added on Thu Oct 22nd 2026 (`links.sh`, 6 checks): the session names now come from the registry
(`sala sessions --json`, rows not retired) because `sala spawn --list` can take longer than the old 5 s cap during a recycle, and the cap cut
it off. Checked with a fake registry file: names link and a retired row stays plain; a registry that is empty, invalid or
failing falls back to the `spawn --list` rows; a fallback that takes 6 s still links, under the real 20 s default cap (about
6 s of the suite); a hung fallback is cut off. `BRIEFING_SESSIONS_CMD` (non-empty) still replaces the whole lookup.

Added on Fri Nov 6th 2026 (`links.sh`, 6 checks): the GitHub account the repo links point into is the setting
`BRIEFING_GITHUB_BASE` and no longer a name in the code. A wrong link sends the reader to another account's repository, so the
checks stand: a trailing `/` is dropped and the base's own owner may prefix `<repo>#N` (another owner's prefix links nothing); a base on
another host with a deeper path is used as given; the sala config's line counts when the environment has none; commit, `<repo>#N` and
page links are all built on the base; and with the setting unset, empty or not a URL ending in an account, none of them links
(page slug, `<repo>#N`, `<owner>/<repo>#N` and commit id stay plain) while session and board links are unaffected.

Dropped:
- `format.sh` (slack_text) and the earlier link-shape checks of `links.sh`: formatting (the session-link checks above are the exception).
- `files.sh`: `bash -n` is `syntax.sh`'s job; the executable bit is caught by `systemd-analyze verify` (for the timers'
  scripts) and by running `reply.sh`; a missing prompt file is caught by the delivery guard; the old install path is
  history.
- the units' key-by-key greps and `systemd-analyze calendar` of fixed strings: config echoes.
- the session-start line being dropped, "says no text", "exactly one post", `BRIEFING_LOGDIR`, the other bad-ts and
  blank-text variants, the `-` stdin form, `post_slack defined`, the `$BRIEFING_DIR` file probes and a second sourcing
  shape: wording, trivia or a duplicate of a kept check.

Borderline keep: "post_slack: formatted, then linked" checks formatting; it stays as the control that makes the
failing-linker cases mean something.

### `tests/limitwatch.sh`: new, 26 (Tue Oct 13th 2026); 41 with the lanes (the same day)

The usage limit can stop every API call with nobody told, and the panes it leaves idle on an unhandled message stay idle.
Accounts and lanes on a machine stop and come back separately, so the watch judges each pane and posts in groups; the partial
stop, a pane stopped later in the same stop and a group's lift each have a check. The checks guard what loses a turn or tells
the owner nothing: the stop and the lift each posted once (a post that never goes is the failure; one on every tick is noise
that hides it), a per-model limit and an error younger than `SALA_LIMIT_CONFIRM` not posted; each pane on the error told once,
and never a busy pane (a message mid-turn), a pane that moved on, one told already or one whose error came after the lift (a
session still limited would be told on every tick); only sala's oneshot units that failed during the stop re-run, once (never
watch itself, a long-running unit or one outside sala's names); both knobs off do nothing. The reset's and the stop's times are
checked because the owner reads them to plan; the rest of the posts' wording is not. `sala alert`: posted in the shape, its exit
codes, which a calling check reads, and a URL in the headline: after the closing `*` with none beside it (Slack took the `*`
into the link), two URLs in order, a URL inside or glued to a `*` moved out, a `*` headline with a clear URL and a headline with
no URL left as before. `sala alert --help` and `-h` (the first argument only): the usage on stdout, exit 0, nothing posted, no alert log line and no notify command needed, also with more arguments; `--` first lets a headline start with `-` (even `--help`) and posts it, with no headline after it exit 2; `-h failed`, `--helpful` and a later `--help` are still headlines or lines and post as before; the usage line and exit 2 for no argument.

With the lanes (which lane each pane is on, and exactly which limit is hit), the suite was rewritten around seven panes on three
lanes, read from each fake's environment as production reads /proc. What a first draft of the post got wrong is what the checks
hold: the limit's name and login on every line (a pane on one lane's 5-hour limit is not "the usage limit"), a pane's "since" as
this episode's first error when an older error is still in its tail and the lane worked in between, and a pane relaunched on
another lane lifted as "moved" and told at once rather than "went on by itself". The lift reasons each have a check because each
is a different thing for the owner to do (nothing, wait for the reset, top up the key); a model's weekly limit not lifted by
another model's success guards the one wrong tell that would repeat on every tick. A headless job that hit the limit unseen is
named by what started it — the unit whose WorkingDirectory is its cwd, the unit whose last run or journal lines are at the
error's time (resolved when first seen and remembered), else the folder in plain words — posted once per starter per episode,
dropped when the unit later re-ran successfully (a briefing that sala re-ran: the first draft of the post called it stopped),
and never a gone pane's transcript: the ways it would either spam, mislead or stay silent. The API lane's 429 is pinned to the
documented shape the code matches; its credit error (`billing_error`, "Credit balance is too low";
`tests/fixtures/limit-billing.jsonl`) and the weekly limit (`tests/fixtures/limit-weekly.jsonl`) are fixtures in the CLI's shape.
The checks added with them hold what a later post got wrong: panes relaunched from the api lane onto a subscription lane, with
an earlier credit error still in their tails and their api stop forgotten while they had no process, were posted as a
subscription lane stopped and "lifted early" minutes later. Now the lane of an error is the error's: a credit record on a
subscription pane is lifted "moved to the subscription lane" (its stop remembered or not), a stopped pane with no process while
a relaunch holds the recycle lock keeps its stop, a pane relaunched on the api lane itself stays stopped since its episode's
first error, and a final sweep over every post, message and log line of the run asserts that no login lane is ever paired with an
API kind. The wording is checked where the owner reads it: "API credit ran out", "out of API credit since …", "API credit had
run out for them since …", "API credit was added", "the weekly limit reset at …".

The sweep pulls no checkout on a machine: the payload sent to a machine runs no git, so no sweep reaches a checkout
(`tests/smoke.sh`, above); the driving machine never runs the payload on itself (`fleet_hosts` drops its own hostname).

### `tests/lanes.sh`: new, 66 (Tue Oct 13th 2026)

The lanes (`lib/common.sh` "lanes", `lib/lane.sh`): which account or key a pane's claude runs on, and that every relaunch
keeps it. Every check guards a relaunch path or the key, by the rule above. The launch-line prefix per lane is checked
for carrying the key file's *path* and never its value, and for handing the process the key when a shell runs it (a
dummy key in the temporary HOME; the value is counted in the evaluated environment, never printed): a value in the typed
text would sit in the pane's scrollback, tmux's buffer and sala's logs. `resume_cmd` is checked on a session's lane
because it is the one line every relaunch path builds (recycle, `revive`, the boot hook, the retry workers, `restore`,
`unpark`): a lane lost there is a pane coming back on the wrong account after the next recycle. A lane directory
without a login is refused, so panes are never relaunched onto a login screen. `sala lane` on one session is
checked end to end through the direct sweep (recorded, relaunched, the key and the header in the new process's
environment, the value in none of the command's output, the scrollback, the logs or the argv); a recycle after it brings
the api pane back on api and the subscription pane on its lane; `--all` records every session and the default and relaunches through
a recycle, leaving a `SALA_NO_RELAUNCH` session alone; a spawn lands on the default; from a pane the others are swept
first and the invoking pane last, by the self-worker (the master's own rule). A missing key file is refused before
anything is recorded or relaunched; `--dry-run` records and relaunches nothing and shows names, not values; a
`SALA_NO_RELAUNCH` session is refused by name. `watch` with the master on the api lane types no `/remote-control` into
it (a 🚨 every cooldown otherwise) and says so once; on a subscription lane, the same screen gets `/remote-control` typed — the control,
so the heal is known to still work where it belongs. `rename` moving the row and `retire` dropping it are checked through
the helpers (the verbs' own paths are `ledger.sh`'s); `retire` end to end drops the row. The reboot's boot-half skip on
the api lane is not exercised (no boot in a sandbox); its helper, `lane_rc`, is.

Added Wed Oct 14th 2026 (33 checks; the suite's `ok` lines stand at 117 with the model-family checks that joined it
earlier): the lane line and the dry runs. Two more panes are launched *by hand* with the lane's env on the launch line,
(`CLAUDE_CONFIG_DIR=<lane dir> claude`, nothing recorded), so the sweep reads one lane from the process
and another from the resume line. Matching lanes are checked to print `lane: subscription-1 → subscription-1` and relaunch; a mismatch with no
row to refuse that pane by name with both lanes and both fixes, relaunch nothing, record nothing and start no retry
worker (a lost lane is a pane coming back on another account, with the key or login it was not meant to have); a
mismatch with a row to relaunch on the row (`lane: subscription-2 → api`, the key then in the new process's environment); and
`--lane-default` to relaunch on the default — each verdict shown by the dry run first, which must relaunch nothing. The
dry runs are checked for scheduling nothing, because `revive --self --dry-run` once scheduled the real
self-relaunch and `recycle --force --dry-run` from a pane froze the pane map and ran the real self-worker on that pane:
`revive --self --dry-run` starts no self-worker, relaunches nothing and leaves the recycle lock's holder line alone;
`revive --self` on a mismatch is refused; `recycle --force --dry-run` from a pane writes the sweep's verdicts and the
self-worker's plan to the log and relaunches no pane, freezes no map, writes no set, posts nothing and stops no earlier
retry worker (a sleep with a pid file stands in for one; the real recycle that follows stops it — the control). A fleet
`recycle --force` with one refused pane relaunches every other pane and names the refused one in the set's post, so a
pane left behind for its lane is never silently skipped. The own-session wording (`revive --force --only <own
session>` now says it did not relaunch and points to `revive --self`) is not checked: wording, and the sweep cannot be
run from inside the fake claude.

Split on Wed Oct 14th 2026 (the wall time of `tests/run.sh` is its slowest suite's): the lane line, the dry runs and the
fleet recycle with a refused pane are `tests/lanes-revive.sh`, which launches a and b on the api lane by hand with rows,
as `lanes.sh` leaves them (one setup check); `tests/lanes.sh` keeps the lanes, the verb and the switches. No check was
dropped: 117 `ok` lines before, 85 + 33 after. `watch`'s sign-in step is turned off for every suite but
`signin.sh` (`tests/lib.sh`, `SALA_SIGNIN_ALERT=off`): the compiled fake does not answer `claude auth status --json`, so
each suite's first `watch` tick sat through `timeout 30` per login lane for a verdict nothing checked, and its api probe
reached the real API with the suite's dummy key. `lanes.sh` spent most of its time in two `watch` ticks.

### `tests/models.sh`: new, 40 (Wed Oct 14th 2026); 53 with `--record-only` (the same day); 71 with the compact window and 82 with the model batch (both Thu Oct 29th 2026)

The models (`lib/common.sh` "models", `lib/model.sh`): the model and effort a session is relaunched on, recorded ahead of
its transcript's. Every check guards the relaunch line or the record, by the rule above. `model_valid` and `effort_known`
are checked because what they pass is typed unquoted into a pane's shell: a `[1m]` suffix would be a glob there, a `;` a
second command. `resume_cmd` is checked with a row and without one, because it is the one line every relaunch path builds:
the row must win (the model always, the effort unless it is `-`), a row of another session must not leak, and a
hand-edited bad value must be ignored rather than typed. The verb is checked to refuse an unknown session, a bad effort
and a bad model before anything is recorded. `--dry-run` is checked to write neither file and relaunch nothing (the lane
default wrote its file under `--dry-run` until it was fixed). The switch is checked end to end through the direct sweep: the
row recorded, the pane relaunched, `--model sonnet --effort medium` on the new claude's command line while its transcript
says opus at high effort; the same pair again is left alone (an extra relaunch costs a session its turn); a later
`revive --force --only` keeps the record. `--clear` is checked to drop the row without a relaunch, and the transcript to
decide again. `rename` moving the row is checked through the helper (the verb's own path is `ledger.sh`'s); `retire` end
to end drops the row. `--record-only` is checked through a copy of the entry point whose `revive.sh` is a logging stub
(bin/salamander sets `SALA_BIN` from its own path, so no other stub sees the call), with a control that the switch through
the same root is seen: no revive call and the claude untouched; `--dry-run` leaving both files as they were; a name sala
has never seen refused, one known only by a pane-map row or only by its model row accepted (the stale or asleep panes of a
model plan); `--clear` with it an error; the table showing a row whose session has no tmux session; and the record
reaching the resume line, both through `resume_cmd` and end to end by a later `revive --force --only`.

**+18 (Thu Oct 29th 2026): the compact window** (`lib/common.sh` COMPACT WINDOW, `lib/spawn.sh`,
`install.sh`, `contrib/compact.tsv`). `claude --autocompact <tokens>` is typed unquoted onto a pane's launch line and the
CLI refuses a value outside 100k–1M at start, which would leave the pane at a shell, so what may reach the line is
checked: a row gives the flag on the resume line (with a model row and on a parked revive's `--name` line too), another
session or none named gives none, 100000, 999999 and 1000000 pass, and seventeen hand-edited bad values (zero, 5000,
99999, 1000001, letters, `150k`, a sign, a leading zero, spaces, `--x`, `;rm`, `$(id)`, empty) are ignored rather than typed.
The sdk lane's pane program carries no flag even with a row. End to end, a `revive --force --only` leaves the pane's claude
running with `--autocompact 150000`, and a real `sala spawn` does the same for a session with a row, none for one without
and none for one with a bad row (the pane still comes up). `install.sh` seeds the state file from `contrib/compact.tsv`
once (the three maintenance rows read back through `compact_tokens_r`) and leaves a hand-edited file alone. Run against the
unfixed code the new checks fail (the flag is missing from every line that should carry it).

**+11 (Thu Oct 29th 2026): the model batch.** `sala model` in its many-session form (11 checks, 71 → 82): `sala model <model> [--effort <level>]
<session>…` (and `--clear <session>…`), the many-session form that makes one operation and one notice of a batch.
Every check guards a batch from a half-done state or from the old waste. Through the same logging-stub root as
`--record-only`: one unknown session among three refuses the whole batch by name (no row written, no revive call), as a
bad effort does; `--dry-run` shows each session's plan and writes nothing; a real batch records both rows and makes
**exactly one** `revive --force --only A --only B` call (the old way was one call per session), prints a `RESULT` line per
session and the summary last; the single-session shape `<session> <model>` still makes its own one-session call with no
batch lines (the rule: a first word that is a model means the many-session form); `--clear` with several sessions drops
all the rows (an unknown one refuses all); `--record-only` goes with the batch with no revive call. Not checked here:
the in-place path of a batch (`tests/modelinplace.sh`), a failure inside one session (`tests/op.sh` stands in for it).

### `tests/modelinplace.sh`: new, 67 (Mon Oct 26th 2026)

The in-place model switch (`lib/model.sh` "SWITCHED IN PLACE FIRST", `lib/common.sh` "THE IN-PLACE SWITCH"): `sala model` on a
pane that is idle with an empty input box types `/model` and `/effort` into it instead of relaunching it, then puts the
lane's saved defaults back. The two losses the rule names are both here. **An unsent draft**: the gate refuses a pane whose
box holds text, and the check is that nothing is typed onto it and the draft is still on the screen afterwards. **A session
or a conversation**: a busy pane must not be typed into (the dialog hangs mid-turn), an unexpected dialog must get an
Escape and never an Enter (an Enter would confirm whatever it asks), and every failure after the first keystroke must end
in the relaunch it replaced. The third thing guarded is a side effect the rule does not name but a reader would drop: Claude
Code saves each `/model` and `/effort` as the lane's **default**, so a switch that did not put it back would move every
session started afterwards; that is why the byte-for-byte comparison of `settings.json` is checked on the success path and
on all three failure paths (a command that never confirms, a default saved with no confirmation line, an effort refused
after the model had switched), why the settings helpers are checked alone (a key somebody else changed meanwhile kept, no
write when nothing differs, the atomic rename with the mode kept and no temp file left, a failed write leaving the file as it
was, an unreadable file refused before anything is typed, a file that did not exist removed again, a symlink kept a link),
and why a second lane's own `settings.json` is the one restored while `~/.claude/settings.json` is not touched. The plan
(`--dry-run`, `sala op --plan`) is checked because the owner reads it before agreeing: it must say *would switch in place* or
*would relaunch*, with the reason, and for the asking session (busy with the very turn that queued it) *once the pane is
idle*; the runner's wait for that session and the recycle lock the whole switch runs under are checked too. A mutation of
the restore call (replaced by a no-op) fails 16 checks.

Not tested here: a real claude. The fake is shaped by a probe of 2.1.310 (the dialog, the *Set model to* and *Set effort level
to* lines, the two keys saved); whether a real CLI re-reads a `settings.json` we have just restored and moves the running
session back is not known. `SALA_MODEL_INPLACE=off` is set in `tests/lib.sh` for every other suite, so `models.sh` and `op.sh`
keep checking the relaunch path (their only change: `op.sh`'s notice text and one plan line).

Added on Thu Oct 29th 2026 (4 checks, 67 → 71): a batch (`sala model haiku --effort low <k> <d>`) mixes the two
paths in one command: the idle pane with an empty box is switched in place (the same process, `/model haiku` typed, the
saved defaults put back byte for byte) and the pane with an unsent draft gets nothing typed and is handed to the batch's
ONE sweep (`relaunch sweep: one revive for 1 pane(s)`); both rows are recorded and the summary says `1 switched in place,
1 relaunching`.

### `tests/sdklane.sh`: new, 78 (Wed Oct 14th 2026)

The sdk lane (`lib/common.sh` "lanes", `lib/sdk-pane.sh`, `contrib/sdk-pane/driver.py`): the API credit through the Agent
SDK, with every relaunch path treating the pane as a claude pane. It runs against a stub SDK (`tests/sdk-stub/`) that
spawns the compiled fake claude the way the SDK spawns the CLI — `cli_path`, `--resume`, the `--mcp-config`, the setting
sources, `--name`, and an environment of the caller's plus `CLAUDE_CODE_ENTRYPOINT=sdk-py` plus the key from the
options — so what the fake logs about its environment is what the real CLI's would carry, and `proc_lane` reads `sdk` the
same way. The real SDK is not run here (no uv, no network, no key); one smoke on a throwaway conversation did that.
Every check guards a relaunch path, the key or the clock, by the rule above. `lane_check sdk` is checked to name each
missing thing (the key file, the `--mcp-config` file — an SDK session has no claude.ai connector, so without the file the
pane would come up with no portal and no GitHub — the interpreter, the window closed) and to read the clock from
`SALA_LANE_SDK_NOW`, because panes relaunched onto a lane that cannot launch sit at their shells. `resume_cmd` is
checked for the pane program's line (`salamander sdk-pane <uuid> <session>`, a model row's `--model` and `--effort`
following), for carrying neither the key nor a `$(cat …)` (the wrapper reads the lane's files itself), and for the sdk lane's fallback
line (bedrock by default, see the Nov 15th entry above) once the window is closed with one `fallback` line in `lanes.log` (a pane that kept resuming onto the sdk line after
the credit would come up refused at every turn); `lane_for_session` and a default of `sdk` are checked around the instant
itself. `spawn` on a default of `sdk` is checked to refuse before any tmux session is made. `sala lane sdk <session>` is
checked end to end through the direct sweep: the row recorded, the pane relaunched, its program `sala-sdk` (a shell's name
there would make the sweep type a resume line into the driver, and `claude` would make it look for the wrong process),
the fake's environment carrying the key by the SDK's route, `proc_lane` sdk, the driver's argv holding the files' paths
and sala's launcher, the value in none of the command's output, the scrollback, the logs or any argv; the dry run naming
the program, the variables and the files and recording nothing. The screen is checked where sala and sala-web read it: the
last three lines a rule, the ❯ line, a rule; the dim hint read as no draft; typed text read as a draft that refuses a
relaunch (the dry run's verdict quotes it); Ctrl-U clearing it (what `tui_send` types over sala's own leftovers); Enter
reaching the SDK as a query; `tui_send`'s marked message arriving as typed; `/remote-control` answered in the pane and never
sent as a prompt; nothing on the screen matching `pane_prompt`'s list; `is_idle_reason` idle on the SDK CLI's registry
row. A later `revive --force --only` is checked to relaunch the sdk pane with the lane line `sdk → sdk` and the summary
`(lane sdk)`, the old fake left by `/exit` (the stub's disconnect), and a model row's pair on the new SDK line. The credit
fallback is checked end to end on a pane whose stub refuses every turn: the row rewritten to the fallback lane (`bedrock`), one post in plain
words (moved to the Bedrock lane, why, the way back), the pane resumed on that lane's line at once (its program `claude`, no key),
the table `bedrock`/`bedrock`, the refusal printed before the switch. A killed CLI is checked to leave the pane at its shell with
a line, and the next revive to resume it on sdk through the shell-pane path (the lane line `none → sdk`), after `adopt`
gave it a pane-map row. The wrapper's own date gate is checked with the clock set in the pane's environment: typed after
the instant it runs the fallback's line, the row stays `sdk`, and the table says what a relaunch does until the row is cleared.
The switch is checked to refuse once the window is closed, recording and relaunching nothing. The pane program's usage
refusals (no uuid, a bad uuid, a model that could not be typed) are kept because the line is typed into a shell. The mod
in the SDK's CLI (a lane switch once left a session at the driver's box for 30 s: the real
CLI loads the mod from the user settings, the mod answers the exit request ok and runs `/exit`, which ends nothing in a
CLI the SDK drives) is checked with a fake mod on the fake's messaging socket that answers draft with an empty box and
exit with ok and runs nothing: `sala lane subscription-1` ends the pane through its box (the mod asked, the ok taken, `/exit` typed,
the CLI gone with its registry row) and relaunches it on that lane within the sweep; `pane_exit`'s own keys refuse over a draft
(the gate kept, the mod not asked, the draft still there) and on an empty box type `/exit`, the pane at its shell within
`SALA_EXIT_WAIT`, no driver left on the conversation. The tmux server dying under an sdk pane is checked to leave no
driver and no CLI: a driver whose `finish()` printed before setting `done` waited for ever on the dead pty,
and a real CLI alive under one would block every resume as "already live". Not
checked: the real SDK's status flip and Stop hook record under stream-json (the smoke's job), `lw_limit` on the sdk lane
(`limitwatch.sh` covers the API kinds; the lane only joins the "no login name" group).

### `tests/signin.sh`: new, 50 (Wed Oct 14th 2026); 65 with the newest haiku (the same day)

The lane sign-in watch (`lib/watch.sh` SIGN-IN WATCH, `lib/common.sh` `lane_expect`). A `/login` typed in one
pane re-signs that pane's whole lane (a config directory holds one login), and the lane can sit on another account with nobody
told: every pane on it is on an account it is not meant to have, the lanes' version of a lost session. The checks guard what
would leave the owner untold or bury the one post that matters: every lane right posts nothing (a post on every tick is noise
that hides the real one); a lane directory re-signed onto another login is posted exactly once, naming
the lane, what was expected and what was seen, with the fix in the post (`CLAUDE_CONFIG_DIR=<dir> claude auth login
--claudeai`, the warning against `/login`, `sala lane` for one pane: the fix typed wrong re-signs another lane), and the next
ticks are silent; a change to another wrong state is a new post (the lane moved again); an unreadable answer neither posts
nor lifts and is logged once (a hung or missing CLI would otherwise clear a real alert or fill the log); the lifted post goes
once when the lane is right again. A lane signed out and back has a check; one more check
says a signed-in directory that belongs to no lane is never asked and never posted. The watch's own environment is checked not to
reach the CLI: run by hand from a pane on the api lane, an `ANTHROPIC_API_KEY` there makes `claude auth status` report
`api_key` and no subscription, which would post every login lane as wrong. The api lane: the key and the workspace id must
come from the files and never a command line (one request to a local stub, its headers compared and counted, the dummy value
grepped for in every post, log, call record and state file), the request must be the cheap one (haiku, `max_tokens` 1,
counted once within the hour: the brief's cost ceiling), and the haiku the newest the API lists (the latest model is used unless one
is named explicitly): the stub serves `GET /v1/models` too and records the model each
POST names, so the newest `created_at` is checked to win over list order with a newer non-haiku model ignored, the first
listed to win a tie, an explicit `SALA_SIGNIN_API_MODEL` to win with no listing made, a listing that fails (500, bad JSON,
no haiku, a dropped connection) to fall back to the pin with the verdict unchanged, a 503 listing to leave the verdict to the
POST, and a 401 listing to post the key refused with no POST made (a listing failure must neither break the probe nor count
twice); 401 and 403 post once and a 400 — the credit used up, which the
usage-limit watch already reports — must not (the two posts would contradict each other), 429, 5xx and no network must keep
an alert rather than lift it, 200 lifts; no key file is watched only while a session's row or the default is on the lane (a
box with no api lane would otherwise alert forever) and is lifted the moment the file is back. Two lanes breaking in one
tick are one post; the knob off asks and keeps nothing; a plain `watch` tick runs the step (the timer's path, not only
`--signin`). The final sweep holds the words the owner reads: no email in a post (a login's organization can be named after
its email), plain words only, no state separator in a headline. The wording of the
headlines beyond the lane name and the "and" of two lanes is not checked. Not checked: the real CLI's answer (read from the CLI
and pinned in the header of `lib/watch.sh`; the fake prints those shapes), the real API's answer to the one-token call,
and the real model listing's shape (read
from the API: `{data: [{id, created_at, …}], …}`, newest first; the stub serves that shape).

### `tests/rescue.sh`: new, 59 (Wed Oct 14th 2026)

The rescue (`lib/lane.sh` THE RESCUE, `lib/revive.sh` THE RESCUE, `lib/common.sh` `lane_out`, `is_idle_reason` and
`pane_exit` under `SALA_RESCUE`). The master can sit on a lane whose usage is out while the session that could move
it is not the master, and panes stuck on a dead lane can hold a background-task row for work long gone, so every relaunch
cancels its own `/exit` at the CLI's dialog. Every check guards the relaunch of the master or of a pane a rescue touches,
by the rule above. `lane_out` is checked on each of sala's three readings because it decides whether a rescue goes at all
and a wrong "out" would move the master off a lane that works, a wrong "fine" leave it stuck: nothing wrong is fine; a
lane that cannot launch, the sign-in watch's last look wrong (and right again), and the limit watch's state are each out;
the master's own stop is decisive whatever the limit and another pane's only for a lane-wide limit (one model's limit must
not read as the lane going out); sdk is judged by the api lane's stops (its credit is that key's). The verb's refusals are
checked to record and relaunch nothing: no master configured, an unknown lane, one that cannot launch, the master's lane
looking fine (the `--force` named), the master's own pane (the ordinary switch named: the self-worker's route), the lane
it already runs on, a target lane out as well (the lanes that work named), `--force` outside the rescue, `--rescue
--all`. The table's warning is checked for naming the lane, why, the rescue and the working lanes (the line a stuck session
reads first), and for its absence with nothing wrong. `--dry-run` is checked to leave `lanes.tsv`, `lanes.log` and the fake
untouched, since the day's other dry runs had written. The rescue itself is checked end to end from another session with
the limit watch holding the master stopped: the recycle lock held while it runs with the caller in the holder line (two
relaunch drivers would race the same pane), the master relaunched on the new lane with the key in its environment and in
none of the output or logs, the row written, exactly one `rescue` line in `lanes.log` naming when, who, from → to and why,
the caller's own pane untouched, the lock released after. `--force` is checked to move the master off a lane that looks
fine and to say so in the log (the override must be on the record). The stale dialog is checked against the fake's own
drawing of the 2.1.299 dialog (`FAKE_EXIT_DIALOG`: the title, the subtitle, one row per task, the selected "1. Exit and
stop tasks", "Stay", "Esc to cancel"), never a key pressed blind: a plain `revive --only` cancels it with Esc and the
session stays (the dialog gone, the prompt back, the same process), `--rescue` reads the rows off the screen, confirms
and says which rows it took as stale, through `revive --only` and through `sala lane … --rescue` (the flag must reach the
sweep). A pane with a live child (`FAKE_CHILD`) is checked to stay refused with the flag: the one line between a stale row
and work being cut. The Stop hook's record listing a task is checked to skip the pane without the flag and to be passed
over with it, said in the output; the mod's background refusal to stand without the flag and with a child, and to go by
keys under it with the log line naming the stale row. Scheduled rows alone are checked to take the dialog's Enter with no
flag, the control that the rescue changed nothing on the path that existed. `--rescue` without `--only` and `recycle
--rescue` are checked to refuse before anything starts (a fleet confirmed blind). Not checked: the retry worker carrying
`--rescue` into its re-runs (a flag on a line it already builds, under `sets.sh`'s worker flows), the self-worker's
dialog confirm (the same `exit_wait` with the same arguments, under the sweep's check here), the real CLI's dialog text
(read from the 2.1.299 binary and pinned in `exit_wait`'s header; the fake prints that shape), and the wording of the
refusals beyond the words a session acts on.

### `tests/retire.sh`: new, 47 (Wed Oct 14th 2026)

`sala retire` by a name that is not a tmux session (`lib/retire.sh` THE NAME and `--dry-run`). A plain `sala
retire <name>` died at "no tmux session" when the session lived in a hand-launched tmux session with no pane-map
row, and the only name known was the registry's. Every check guards the retire of a session, by the rule above:
retire is the verb that makes a pane stay gone, so a wrong resolution kills someone else's session and a guess kills the
wrong one. The resolution is checked to land on the tmux session the registry row's pane is in (not the name the row was
written with: the `tmux` field is cached at start) and to go through that pane (the /exit taken by the right claude), by
registry name, by conversation id and by its prefix; the choice line is checked to come before the /exit and the kill, the
one line a session or the owner can act on if it is wrong. The refusals are checked to list every candidate and to touch
nothing — the map and its log, the lane and model tables and their logs, every pane and its process, the registry files,
the snapshot marker, the fake's own events, compared whole before and after: two live rows with one name, a prefix on two
(and the full id then taking exactly one), a resolved session that holds a second live claude in another window (retire
kills the whole tmux session). A dead row and a row with no tmux pane are checked to be said and left (the pane-map row
that carries the dead row's conversation pointed at, that row kept: the registry path never drops another name's row).
`--dry-run` is checked on each shape the real run has — a tmux-session name with every row, a busy pane (the refusal,
then `--force`'s override), a resolved name, an orphan row — to name each action (the pane, the pane-map row, the lane
and model rows, the snapshot, the archive or `--keep-web`) and to leave the same state behind, the same claude in its
pane, no snapshot taken. The plain path (a tmux-session name) is checked once end to end as the control that nothing
changed on the path that existed: the rows dropped, the snapshot taken, no registry line. The master guard is checked to
read the resolved name (the master retired by its registry name would be the loss the guard exists for). Not checked: a
registry row whose pane id belongs to another tmux server (the Oct 10th probe case, `ledger.sh`'s check of `is_under`
covers the reading), a Remote Control child's row (the rc server is retired), the exact wording beyond the
words a session acts on.

### `tests/ci.sh`: new (Wed Oct 14th 2026)

The CI gate's helper (`.github/scripts/changed.sh`), which decides what the runners run. Outside the rule's letter
(no session, draft or map is at stake in CI), kept because the gate is what stands between a change and production:
`release.sh` reads a skipped job as a verdict, so a wrong `sala=false` from `changed.sh` merges a sala change that no suite
ran on. `changed.sh` is checked on each shape of change against a throwaway repo (a sala change, the CI's
own files with and without `web/`, `web/` created, a web-only change, both, docs, `web/` removed, an empty diff, no
range), the two output lines compared exactly. Not checked: the workflow files themselves (the runner cannot be exercised
before a merge; YAML is parsed by hand before one).

### `tests/deal.sh` new; `tests/webshard.sh` rewritten for the timings (Thu Nov 12th 2026)

CI's two families of tests, the shell suites and the web test files, are now split across runners by their recorded times, the way
pytest-split's `least_duration` and CircleCI's split-by-timings do: a committed file per family (`tests/timings.json`,
`web/tests/timings.json`) and a dealer, `.github/scripts/deal.py`, that gives each test, longest first, to the shard with the least
time so far. Outside the rule's letter (no session, draft or map is at stake in how CI is split), kept for the same reason as
`tests/ci.sh` and for the one the old split had: a wrong deal costs a test that never runs (in no shard) or runs twice, and neither
shows as a failure. `tests/deal.sh` checks the dealer on hand-worked timings (the exact shards, longest first), a balance bound that
holds for any timings, every item in exactly one shard, the same deal on a second call and for any input order, and the fallbacks
that let the record be incomplete: an item with no recorded time weighs the median, a recorded item that is gone is ignored, no
timings file deals evenly; its exits (2 for a bad argument or a timings file that is not valid, 1 for a shard with no item); then
`tests/run.sh --shard K/N` and `--list` on a throwaway tree of stub suites (disjoint shares that cover every suite, only the share
runs, an empty share exits 0, the longest suite starts first); `.github/scripts/update_timings.py` on saved-log text (the median over
runs, a failed suite or a gone file not recorded); and this checkout's two timings files. `tests/webshard.sh`, which used to check a
round-robin by file size, now checks that `web-shard.sh` deals by the recorded time on a tree where size and time run opposite, plus
the same checks as before (union, disjoint, locale, bad arguments, a shard with no file) and the real tree in six shards. Not
checked: that the shards come out even in a real run (the record is measured from CI and the run is the check: the slowest shard
should end within a minute or two of the others, and `update_timings.py` prints the estimate), the workflow's matrix and gate jobs
(the runner cannot be exercised before a merge), and `gh` (the refresh tool's network half; its parsing is checked on text).

### `tests/cleantext.sh`: new (Sat Oct 31st 2026)

The clean-text check (`.github/scripts/clean_text.py`, run by `.github/workflows/clean-text.yml`; CONTRIBUTING.md, *Clean
commit and PR text*). Outside the rule's letter (no session, draft or map is at stake), kept because the check is the only
thing between a commit message, a branch name or a PR text and a GitHub page: a pattern that silently stops matching is
invisible until the data is already out. The script against throwaway repos, never the network and never a variable of
GitHub's, in its CI mode (the texts in `CLEAN_TEXT_*`) and with `--local <base>`. Checked: each rule (a board id of both
shapes, the owner's name in any case, the board's host, a host below the owner's domain, the bare domain, a word of the deny
variable) in each place it is read (branch, title, a body line, a commit); the allowed forms passing (a bare `#123`, an org name written with its hyphen, the owner's initials);
the deny variable unset, empty, only blank and comment lines, and set (one regex per line, any case, whole words only, a
hyphen being part of a word); a merge commit skipped while the commits it merged are scanned; the
output carrying the matched text and neither the text around it nor a whole 61-line body; a call it cannot answer (a missing
variable, a base that does not resolve) exiting 2, never 0; `--local` with its branch, `--title`, `--body-file`, stdin and a
detached HEAD. Added the same day: the commit range starting at the base branch fetched fresh (a branch that merged the base
back in is not blamed for it; the base sha as the fallback), a hyphen continuing a word only with a word character on its
other side (`--name` and `name-` caught, `name-ci` not), an absent title or body exiting 2, a non-ASCII message under a C locale; and the client-side hooks (`.githooks/`) in a throwaway repo with a local bare remote: a commit refused and a clean
one passing, the `#` lines and the scissors section git drops, a merge commit's message skipped, a push refused for a bad
commit or a branch name and left off the remote, only the commits the remote lacks read (a bad one it already has is not),
a new branch read from the commits no remote-tracking branch reaches, a deletion passing, and the deny words from the
variable first, else from `$XDG_CONFIG_HOME/salamander/clean-text-deny` (comments, the `~/.config` default), skipped with a
notice when neither exists. Added with the regex round: deny lines as case-insensitive regexes (an alternation, a repeat
count with a comma, a `.`), newline-separated only, blank and `#` lines skipped and still counted in the line numbers, two
lines matching one text reported once, an invalid regex in the variable or in the deny file exiting 2 with the source and
line number and never the line, ASCII word boundaries (a name next to a non-ASCII letter caught, `name-ci` not), the base fetched as the
full `refs/remotes/origin/<ref>` (a tag named `origin/main` does not stand in) and a fetch that hangs (a fake `git` first in
`PATH`) cut off by `CLEAN_TEXT_FETCH_TIMEOUT` with the base sha as the fallback. The built-in owner-name, host and board-id rules on the same ASCII boundaries (a non-ASCII letter directly before or after each is caught; an org name with its hyphen and ASCII-adjacent words are not), the deny list split on newlines
only, and a line like `a)|(b` exiting 2. The words used as names in the cases are made up. Not checked: the workflow file itself (a runner cannot be exercised before a merge), the
variable's value, GitHub's `vars` context.

**Attribution lines and session URLs are refused (Sat Nov 28th 2026)**: the two allowances are gone, so the old passing
cases are refusals. Each on its own, in a commit message, the title and a body line: a `Co-Authored-By:` line (also lower
case and indented), a `Claude-Session:` line, a "Generated with [Claude Code]" line (with and without its emoji), a session
URL alone and one without a scheme inside a sentence; also a session URL in the branch name, each form at `commit-msg`, an
attribution line at `pre-push`, and a deny word on a `Co-Authored-By:` line now read. Passing: the same words mid-line, in
backticks or quotes, and the URL form with `...` for the id. No case reads history already on `main`: no job does (CI reads a
pull request's own commits and text, `pre-push` the commits a remote lacks).

### `tests/githooks-chain.sh`: new (Sat Nov 7th 2026)

The client-side hooks also running the machine's global hook of the same name (`.githooks/chain-global`), in a throwaway repo with
a local bare remote, `HOME` and `XDG_CONFIG_HOME` in a temporary folder, and fake global hooks that log their arguments and keep
their stdin. Checked: no global hook, the repo's own check alone deciding (a clean message and push through, a bad message
refused); a failing global hook failing `commit-msg`, `pre-commit`, `pre-merge-commit` and `pre-push` (no commit, no merge, nothing
on the remote); the global hook getting the same arguments and, for `pre-push`, the remote's name and url and the same stdin, one
line per ref; a non-executable global hook ignored; the repo check failing although the global hook passes (and `pre-push` stopping
before the global hook); a global `core.hooksPath` with a leading `~` winning over the XDG default; a global `core.hooksPath` that
names the repo's own hooks directory not looping. Not checked: a global hook directory given as a relative path.

### `tests/deploy.sh`: new (Wed Oct 14th 2026)

`deploy.sh`'s web step. Kept because a deploy lands under every live session's feet and the step restarts a live unit: a
wrong detection restarts sala-web for a sala change, or leaves the web app on old code after a web one. Against a
throwaway origin and a clone standing in for the production checkout (`SALA_DEPLOY_CHECKOUT`), with a fake `uv` and a
fake `systemctl` on PATH that only log what they were asked (no real unit, venv or checkout is touched): a `web/` file
with no pyproject lands with one line and nothing run; a web-only change is said by the dry run with nothing run or
landed, and for real syncs in `web/`, then restarts, with nothing of sala's install; a lib-only change runs neither and
keeps sala's note; `install.sh` changed is re-run as before; both runs sala's path and then the step; the step failing
after the fast-forward exits 1 with sala's side landed and the last line naming `--web`; `--web` by hand runs the sync
and the restart alone; nothing to deploy runs nothing; the drift check writes the time `origin/main` was last fetched in the zone `SALA_TZ` names (set in the environment or only in sala's config file) with that zone's own label, and in the machine's local time when it is unset (never a literal zone abbreviation). Not checked: the real `uv` and unit (the fakes stand in), the
recycle-lock wait (unchanged, and a web-only deploy waits through it like any other).

### `tests/release.sh`: new, 18 (Tue Oct 27th 2026), 29 and 41 by Wed Oct 28th 2026

`release.sh`'s two ways to a deploy. Kept because the gate is what stands between a merge and a deploy under every live
session's feet: a wrong verdict deploys a main whose own checks failed, or merges a PR twice. `release.sh --run` against a
copy in a throwaway checkout, with a fake `gh` serving canned JSON, a fake `deploy.sh`, `systemd-run` and stackshot client
that only log (no network, no real merge, unit or message; the waits shortened by `SALA_RELEASE_POLL`/`_WAIT`/`_GRACE`). An
open PR is merged (with `gh pr merge ... --merge --delete-branch --admin`, the flag pinned) and then deployed as before. An already merged PR runs no `gh pr merge`, waits through a pending check run
on main's merge commit, deploys when all passed and sends one message that says it was already merged; a failing or cancelled
check on main exits 1 with no deploy. No check run on main's commit goes on after the grace only when `gh run list` finds no
workflow run either; a listed run keeps the wait going to its end. `--merged` refuses an open PR; a drifted checkout stops
either way before anything is merged or deployed; the start path hands `--run [--merged] <pr>` to the unit; the usage lines.
GitHub's API budget (Wed Oct 28th 2026; the fake `gh` now answers `gh api -i` with headers and an ETag, 304 and exit 1
on a match, and fails the run on `gh pr checks` or `gh run list`): the poll is 60 s by default (a fake `sleep` records it) and
`SALA_RELEASE_POLL` overrides it; a repeated look sends `If-None-Match` and a 304 gives the kept answer (200, 304, 304, 200 over
four looks); an open PR's checks follow its head commit when a push moves it; two releases waiting on one commit make one call
between them (`SALA_RELEASE_GH_TTL`), TTL 0 asks every time, and an answer older than the TTL is asked again with its ETag.
The CI-run poller's file (12 checks, the copy of `release.sh` now has a `lib/cipoll.py` beside it, and the fake `gh` can run a hook on the n-th ask
of a kind): a fresh `<state>/ci-runs/o__r.json` listing a run of the commit that has not completed makes the wait ask GitHub for no check runs and end like a pending
check, in the open and the merged mode, even with check runs that would have passed (the file only ever says "still going"); a run listed as completed gives one
check-runs read, which passes, and with failing check runs the release fails and merges nothing (the file cannot pass a release); a 600 s old file, a 100 s old one
under `SALA_RELEASE_CIFILE_MAX_AGE=60`, a fresh one under `=0`, a fresh file with no run of the commit, no file, a corrupt file and a checkout with no `lib/cipoll.py`
each take the check-runs read as before; a file that turns completed while the release waits (the fake `pulls` ask hook rewrites it) gives one going look with no
check-runs call, then one check-runs read, then the merge.
A check is judged by its newest run, the highest check-run id (6 checks, with start times, ids and the app in the canned check runs): an old failed run plus a newer passing run of the same check
passes and is merged (in either list order), an old passing run plus a newer failed one fails with nothing merged or deployed, an old passing run plus a newer run in
progress keeps waiting to the end of the wait, an old failed run plus a newer queued one (`started_at` null) waits too, and a failed run of a different check is not hidden by another check's newer pass.
The live release reported to stackshot (Thu Nov 5th 2026, 13 checks; the fake client now logs `released` calls apart from messages, the fake `gh` answers `pr view --jq` from a file, the fake `deploy.sh` can fail):
after a successful open-PR release the client got `released --pr https://github.com/o/r/pull/<n> --sha <the merge commit GitHub names after the merge>` once, before the final message, which is still sent, with the
client's lines in the log as `items of PR #n: …`; an already merged PR passes main's merge commit and asks GitHub for nothing more; a refusing client (exit 1), with its error cut to 300 characters, and no client at
all (`STACKSHOT_CLIENT` and `SALA_STACKSHOT_DIR` empty: nothing sent, one `stackshot not configured` line) leave the release green; a failed deploy, in either mode, and a failing check never call `released`; with
GitHub naming no merge commit the PR's first-parent merge in the checkout is used, and with neither the log says so and nothing is sent. Not checked: a real transient unit, the real `gh` and `deploy.sh`, the real client.

GitHub's merge queue (Sun Nov 8th 2026, 21 more checks, 81 in all; the fake `gh api` now answers `graphql` and the head-branch delete): with `main`'s merge queue on, an open PR is put in the queue pinned to its head
commit (the `enqueuePullRequest` call is the only merge call; `gh pr merge` is never run), the release waits until the PR reads MERGED, deploys from the merge commit GitHub names and says "through GitHub's merge queue"
in its message, and deletes the head branch best effort (not a fork's; a refused delete does not fail the release). A PR removed from the queue fails the release with the reason GitHub gives and nothing is merged or deployed;
one that never shows in the queue, one closed while it waits and one still queued when the wait ends each fail with their own line (the last one names `release.sh --merged <pr>`); an entry that disappears and a PR that then reads MERGED
is merged. `--merged` after the wait never asks the queue. An enqueue call that errors but leaves the PR queued or merged is carried on; one that really refuses fails with GitHub's message. With no queue on `main`
the direct `gh pr merge --admin` path runs as before; `SALA_RELEASE_MERGE=direct` never asks GitHub about the queue, `=queue` fails when there is none, a GraphQL answer that cannot be read fails the merge step (not a guess), and any other
value exits 2. Not checked: GitHub's real queue (the proof is a throwaway PR, `docs/merge-queues.md`).

### `tests/cipoll.sh`: new, 51 (Wed Oct 28th 2026)

The CI-run poller and its reader (`lib/cipoll.py`, `lib/cipoll.sh`, `lib/ci-repos`, `systemd/sala-cipoll.service`, `docs/ci-runs.md`). Kept because release.sh and
the builders wait on this file instead of GitHub: a torn file, a file that never ages when GitHub is down, or a rate-limited account hammered by a retry loop would
turn the saving into a hang or a ban. Run through the real verbs (`salamander ci-poll`, `salamander ci-runs`) in a locked temporary HOME against a fake `gh` that
serves canned workflow-run lists with an ETag (a matching `If-None-Match` gets 304 and exit 1, as gh does), answers the n-th ask with a raw error (status line and
headers), and logs every call; a poller run is bounded by `SALA_CIPOLL_CYCLES`, so no process is killed, and the waits are shortened by `SALA_CIPOLL_INTERVAL` and
`_BACKOFF_MAX`. Checked: the first look writes the file with the eleven fields and `updated` / `updated_iso`, no tmp file, one log line, no ETag sent; the second look sends
the ETag, a 304 writes the file again with `updated` bumped and the same runs, a changed list replaces them and logs once per change; a reader loop (22,000 reads) while the
file is replaced 60 times never sees a torn file and no tmp file is left; a tmp file a killed poller left is removed at start; an HTTP 500 keeps the old file byte for byte,
backs off 0.2 s then 0.4 s (twice the interval, doubling), is capped by `SALA_CIPOLL_BACKOFF_MAX`, a gh that prints no status (network down) is `HTTP ?` with the last stderr line, the
recovery is logged; a 403 with `x-ratelimit-remaining: 0` waits for the reset and reads no other repo meanwhile, a 429 with `Retry-After`, a 403 without the headers is an
ordinary error; a token-shaped string in gh's error is not logged; the repo list (comments, blanks, a repeat, an invalid line and `../x/y` named once and never a path, two repos
= two files, a repo added and one removed while it runs, the default `lib/ci-repos`, `~/.config/salamander/ci-repos` replacing it); `ci-runs`: fresh = 0 and the JSON, `--sha`
prefix, none = `[]`, a short sha = 2, `--text`, missing = 3, 300 s old = 4 with nothing on stdout, `--max-age` 400 / 0 / 100, corrupt = 5, no `updated` = 5, usage and a bad or
traversing repo name = 2, `--help`; the path under `XDG_STATE_HOME` and under `~/.local/state`; the unit file's lane, `ExecStart` and `Restart=always`. Not checked: the live `gh` and GitHub, systemd running the unit.

### A stuck run is flagged once to the repo's builder: `tests/cipoll.sh` +25 (Sat Nov 28th 2026)

The paths guarded: a run GitHub leaves `queued` with no jobs sits for days unless someone is told; a flag repeated every minute, or sent for a run that only waits for a
runner, would teach the session to ignore it; and the extra reads share the account's REST budget. The fake `gh` also answers the run and jobs reads (a body, a raw error,
a hang). Delivery runs through the real inbox push with nothing real in reach: a private tmux server, a copy of `bash` named `claude` in its pane, a session record under
the temporary HOME and a stand-in inbox socket that ends on a stop file. Checked: a run queued 45 minutes with no jobs is flagged exactly once (one jobs read; kept pending
while the builder is not live and while it is paused; delivered when it takes it; no second message after further restarts), with the repo, workflow, run, branch, PR, URL
and the way to a new run; not flagged: a run with a job, one queued 10 minutes, a running one, a superseded one, a jobs read that fails, that is not a jobs answer or that
hangs; every `gh` call is a plain GET; the record sits beside the `ci-runs` folder and the runs file keeps its fields; a repo with no builder (the `*` row, a `-`) is logged
once with no jobs read, and a row added later is used; the bound of reads in a pass; a rate limit met by a jobs read stops every read; a run that left the list is judged
after a read of its status, a completed or superseded one is not flagged; a run older than the 30 listed, never seen there, is found by the conditional read of the queued
runs (repeated with the ETag; its failure flags nothing, its rate limit stops every read; none for a repo with no builder); the merge queue's advice and the PR from its branch; a workflow name from GitHub cannot add a line
or a quote; a record that is not one is moved aside. Not checked: GitHub's real stuck run, a real Claude Code inbox.

### `tests/stuckpost.sh`: new, 32 (Wed Oct 14th 2026)

The stuck-question watch (`lib/watch.sh` STUCK-QUESTION WATCH, `lib/common.sh` `SALA_PROMPT_RE` and `scrub_text`). A pane
stopped on a terminal-only question — a permission dialog, the read-outside-the-working-folder prompt, a numbered menu — is
a session that does nothing until someone answers in the terminal, and nobody watches a headless pane: the inbox is not
read while the dialog is up, and sala never types into such a pane (its relaunches wait the prompt out, `pane_prompt`). The
checks guard what would leave the owner untold, bury the one post that matters, or put something in a post that must not be
there: the fake claude shows a dialog from a file (`FAKE_PROMPT_FILE`, drawn as 2.1.29x draws a permission dialog, at the
bottom of the screen) and holds the pane until a key, `pane_prompt` is checked to read it as a prompt (the watch reads the
same 30 lines with the same pattern, so a dialog it posts is one every relaunch waits out), and one tick posts exactly once,
naming the session, the dialog's title, command and question and the session's sala-web link (the way to answer it from a
phone); the next ticks are silent; another question is posted (the pane is still held, by something else); the dialog
answered drops the record and the same question coming back later is posted again (a record kept past the episode would
hide the next one). An idle pane and a busy one (its registry row says a turn is running) are never posted; a question
quoted in a session's own output with the composer under it is not a question (`pane_prompt` counts it, cautiously, for a
relaunch; a post on it would be noise on every tick). The confirm window keeps a dialog that is being answered right then
out of Slack. The notify command failing: the post is tried on the next `SALA_STUCK_RETRIES` ticks and then given up for
that question, each attempt logged, and a later question still posts (a failure must neither end the tick nor repeat for
ever). `--stuck --dry-run` prints the post and posts, logs and writes nothing; the knob off reads and keeps nothing; a plain
`watch` tick runs the step (the timer's path); a retired session's record is dropped. The sweep holds what must never
reach a post, a log or the state: a token in the dialog's command (`Authorization: Bearer …`), an `ANTHROPIC_API_KEY=` value,
a 32-digit hex run, a Slack webhook url, each masked, and none of the dummy values anywhere; plain words only, no state separator in a headline. The wording beyond the session name, the dialog's lines and the link is not checked. Not checked:
the real CLI's dialog as drawn by the current version (the fake draws the 2.1.29x shape: a box, the title, the body, the
question, `❯ 1.` options), and a real Slack post (the notify command is a file).

### `tests/op.sh`: new, 85 (Wed Oct 14th 2026; 4 added Fri Oct 16th 2026)

The operation queue (`lib/op.sh`; `watch`'s `op_tick`; `op_unit_caller` in `lib/common.sh`): a fleet operation queued by
whichever session heard the owner and run by `watch` with no model, under the recycle lock as its own
`sala-op-<id>` unit, with one `claude -p` only when it is stuck. A queued operation runs unattended, so every check guards
the fleet from a wrong one or a session from a lost relaunch: a verb or an argument outside the shape table, a session or
host name that is not one, `lane default` without a lane, `reboot --go` as an argument, are refused with nothing queued (a
marker is run later by a process that cannot ask); a marker without the owner's words is refused, `--auto` is taken from a
plain shell (an orphaned call; the suite reads the orphan's ancestry first and, when the shell's orphans still fall under
a claude — a suite run from a Claude session's pane — asserts the refusal instead) and refused under a `claude` process (a relayed message is never the owner's words); `reboot` is queued with the owner's words and `reboot --status` as its plan, and refused with no words, with a reason only, while another reboot is queued, with a broken hook in the status, and with `SALA_OP_REBOOT=off`. The plan: the verb's own dry run runs first and its refusal refuses the operation — a retire of no such
session, of a busy pane ("would refuse"), a `revive --only` of no such session; `--plan` shows it and queues nothing; `--plan
recycle --update` runs no `claude update`. The marker's fields (id, time, who heard, the words verbatim and folded to one
line, `--stdin`, the verb and each argument as its own field, `queued`), the kick (`systemctl --user start --no-block
sala-watch.service`, or a one-off `watch --ops` 10 s on when a tick is running), `--list`, `--status`, `--cancel` (a queued one;
a running one refused), another verb on a session already queued refused, `SALA_OP_QUEUE=off` queued and not kicked. The
end of every operation reported to stackshot once (`client.py event --kind fleet_op`: verb, machine, sessions, result ok / partial / failed from the counts of the post and the recycle set; a plan reports none; a client that fails, hangs past `SALA_OP_EVENT_TIMEOUT` or is missing changes nothing but a line in the op log); the end-of-operation kick: with two more queued, an op that ends done and one that ends stuck each request one `watch --ops` (`sala-op-kick-end`, `--on-active=5`) and not two, the next starts on the following tick and not before the first ended (the stand-ins here are `model --clear` markers, a verb that runs alone, so the order holds; `tests/opparallel.sh` has the side-by-side rules); the last op of a queue, a lone stuck op and `SALA_OP_QUEUE=off` request none. The
guards: `master_guard` and `ops_guard` admit a caller whose cgroup (`SALA_CGROUP_FILE`) names a `sala-op-<epoch>-<pid>` unit
from another pane than the master's, and refuse it as before without, with a `sala-auto-*` unit and with the `-kick` unit
(the admission is what lets the runner drive a recycle in the master's place, and it must admit nothing else). Absorption:
three markers (a recycle, this box's update, a `recycle --force`) → one unit for the oldest with `--update --force`, the two
archived as `absorbed` with `into=`, the update's hearer told in its inbox; a plain `watch` tick (no master) runs the step. A
runner that ended without a result (the stub unit never ran): the next tick hands it to the stuck handler as its own
`sala-op-<id>-stuck` unit (never inside the tick: `sala-watch.service` is a oneshot whose leftovers die with it), the one
`claude -p` runs once — `--max-turns`, `--allowedTools` sala's verbs and read-only looks, no bypass flag, on a subscription lane with the api key, custom headers, entrypoint and config dir stripped from an environment that had them — with the operation,
the owner's words, what happened, what was tried and the verdict-line contract in its brief; one 🚨 post naming the exact
failure, the two folded in and the claude -p; the hearing session told; a later tick retries nothing and posts nothing. A
reboot marker whose runner is gone with the boot id changed is the box back: done. End to end: `recycle --force` from the
hearing session with one pane busy → queued with the sweep's verdicts shown → the unit under the lock (the holder line
names `op-<id>`) → the sweep relaunches the idle panes, the busy one goes to the retry worker → `waiting`, the set the
recycle's → the pane idle → the worker relaunches it, the set closes, the waiter judges: done, archived, 4/4, one ✅ post
with who asked and the words, the result in the hearer's inbox (the hearer was relaunched meanwhile), no claude -p. A pane
the set gave up (its pane gone while the worker waited: the window's end defers) → stuck with the set in the brief and the rescue named as allowed, the claude -p's
verdict in the result with no log lines captured into it. The claude -p's `done` is checked: a retire whose session still
lives → stuck with the check named and the session untouched; one that really ended it → done through the claude -p with
the first try in the result. Two queued operations naming one session (markers written past the enqueue check) → the first
stuck on the conflict, the second still queued, the session untouched; `SALA_OP_STUCK=off` runs no claude -p and the post
says none. The waiter's deadline → stuck with the pane named, the retry worker going on by itself. Not checked: a real
systemd unit and cgroup (the stubs stand in; the cgroup line is written by the test), a real `claude -p` (the stub), a real
Slack post, `update`'s and `provision`'s remote legs, `lane` and `rename` through the queue beyond their shapes (their dry
runs and verbs have their own suites), the reboot verb's run.

Added on Fri Oct 16th 2026 (the project-name panes retire; 4 checks): where an operation's reply goes when the pane
that asked (`--from`) is gone, so a result never falls silent. `op_tell` is called straight, against a live pane that
logs its inbox, a retired name with a live `<name>-main`, and names with neither. A live asking pane gets the line as
before (once, unchanged, nothing about a fallback in the op log). A dead one with a live `<name>-main`: the line reaches
the `-main` pane with `[for the user]` as its first line, and the op log says `reply: <from> has no live pane; sent to
<from>-main` (and never `told <from>`: tmux reads a bare `=name` target of `list-panes` as a prefix match, so the retired
`demo` would have found `demo-main` without the `[for the user]` line; the lookup uses `=name:`). Neither live:
nothing is delivered and the op log has `reply FAILED: <from> has no live pane and <from>-main has none either`, the
call still returning 0 (the Slack post stands). A dead asker that is itself a `-main` gets no `-main-main` try and the
failure line. Not checked: a live pane whose messaging socket refuses the push (logged as `reply FAILED … push …`, no
fallback; the code path is a one-line branch). Since Sat Nov 28th 2026, with `SALA_CHAT_SESSION` set the reply goes to a live
`<from>-main` whose role is front, else to nobody; with it unset, to `<from>-main` unless its role is back (the entry of
that date, below).

Added on Sun Oct 25th 2026 (the `model` verb; 42 checks): a session changes its own or another's model and effort
through the queue (`lib/op.sh`, the `model` shape; the switch itself is `lib/model.sh`, `tests/models.sh`'s). Every check
guards a session from a relaunch it did not ask for, or a queued operation from running on a wrong value. The shape table
gained 13 refusals, each exit 2 with nothing queued: no model, no session, an unknown model, a `claude-…[1m]` id (a glob on
the launch line), an unknown effort, `--effort` with no level or twice, `--record-only`, `--dry-run` and `--not-master` (not
queue arguments: a queued record-only would write a row the words did not ask for), `--clear` with a model, `--effort`
where the model goes, a session name with a space; the bad model and bad effort say what is accepted. The plan is
`model … --dry-run` (an unknown session, `--clear` included, refuses it before anything is queued; `--plan` writes no row and
queues nothing; `--clear` has its own note); the plan runs without `TMUX_PANE`, so for the asker's own session it shows the path
the unit takes (`revive --force --only`), not `revive --self`. The marker holds the verb, session, model, `--effort` and level
as arg lines with the words, and no row is written until the unit runs; another verb (`revive --only`, `lane`, `retire`) on
a session with a `model` queued is refused as naming the same session. The notice "this pane will be relaunched once it is
idle" prints when the target is the asking pane's own session and not for another session or for `--clear`. End to end
through the unit: an idle pane's row is recorded and its claude relaunched on `--model haiku --effort high` (one ✅ post, the
result in the asker's inbox); the asking session, busy, is recorded at once and not relaunched while busy (state `waiting`,
a retry worker holds it), then relaunched exactly once when idle with `--model sonnet` and no `--effort`, and gets the result
in its inbox after its relaunch; `--clear` through the queue drops one row, keeps the other and relaunches nothing; no
`claude -p` for any. Not checked: the verb on a real lane or against a real claude, the `op_verify` branch for `model` (only the
stuck handler's `done` reaches it), a `model` on a pane that SALA_NO_RELAUNCH names (model.sh's own refusal, `tests/models.sh`).

Added on Thu Oct 29th 2026 (the many-session `model` form; 26 checks, 147 → 173): a batch of model changes is ONE
operation with ONE result notice, so the asking agent is woken once, not once per session.
Every check guards the requester from the old flood or the fleet from a half-queued batch. The shape: `model <model>` with
no session, `model <model> --effort <level>` with none, `--record-only` on a batch, a bad effort and a name with a space are
refused at queue time (exit 2, nothing queued); one unknown session among three refuses the WHOLE operation, naming it, with
nothing queued and no row written (so does `--clear` with an unknown one). The plan is one plan for all the sessions, and
says one sweep and one notice. The rule for old against new is the first word: `model sala-test-e haiku --effort high` is
planned as the single-session shape it always was, `model haiku sala-test-e` is the many-session form even with one session.
Through the unit, three live panes on `haiku` at `high`: ONE marker holds the model, effort and the three sessions as arg lines;
another verb on any one of them is refused while it is queued; when it runs, the three rows are recorded and the output has
ONE sweep for the three relaunches, each pane relaunched exactly once on `--model haiku --effort high`; one line per session
on the marker; ONE Slack post carrying every session's line and who asked; ONE line into the asker's inbox carrying every
session's line; no `claude -p`. The single-session `--clear` through the same unit is unchanged (no per-session lines);
`--clear <session>…` drops both rows in one operation with one post and one inbox line. A session that fails: through a stand-in
`lib/model.sh` that prints what a batch with a failure prints, the operation ends stuck without the `claude -p`, the result
names the failed session, the marker keeps a line per session, and one 🚨 post and one inbox line carry the failed session's
line and the one that stood. Not checked: a real failure inside one session of a batch (the stand-in prints the failure line; no
session here can be made to fail on its own), the `op_verify` branch for the many-session form (only the stuck handler's
`done` reaches it).

Changed on Thu Oct 15th 2026 (no master): the stub unit runs its command in the queue's cgroup (the stub exports
`SALA_CGROUP_FILE` naming a `sala-op-<id>` unit, as the real unit's `/proc/self/cgroup` does), since with no master the
guards refuse a Claude caller and a suite run from a Claude session's pane is one; the counts are unchanged. The master's
own retire through the queue and the guards with no master are `tests/nomaster.sh`'s, below.

Changed on Thu Oct 15th 2026: the queue gained the `spawn` verb (a project agent's session, with its TEXT
mandate written to `~/.local/state/salamander/mandates/<id>-NAME.md` at queue time) and `op_conflict_with` refuses a second
spawn of a name already queued (two of one verb were never a conflict before; they still are not for the other verbs — this
suite's checks of a retire queued twice and of absorption hold unchanged). Everything about the verb is `tests/spawn.sh`'s,
below; nothing here changed.

### `tests/opparallel.sh`: new, 57 (Wed Oct 28th 2026)

The parallel rule of the operation queue (`lib/op.sh`, `op_shape` and `op_tick_locked`; `recycle_lock_shared` in `lib/common.sh`;
the snapshot lock in `lib/spawn.sh`). Fakes only: the compiled fake claude on a private tmux socket, stub `systemd-run` and
`systemctl`, a fake page check, stackshot client and register hook, a fake resurrect save; a stub `sort` and a `sitecustomize`
put random delays into the pane map, the sessions registry and every verb, so two operations meet at the lock and not by luck.
Decisions: parallel-safe operations start together up to the cap in one pass, the rest wait; `SALA_OP_PARALLEL=1` is one at a
time and a non-number is the default 3; a second operation on a name waits and a younger one on that name does not jump
ahead; a solo operation (recycle) waits for all running ones, blocks the younger ones and has the queue to itself once
it runs; a lane default, a retire of a name only the registry resolves, the master's retire and rename, a marker that fits no
shape and a running marker with no class all run alone; a waiting operation holds its names. Each verb's own declaration is read in one shell (spawn
and its fork source, retire of a live session, rename: par with the shared lock; the rest solo). The races: 20 rounds
(`SALA_OPPAR_ROUNDS`) of two spawns and a retire, a rename every third round, run side by side with random delays, each round
checking the pane map (the controls kept, one whole row per new session, none lost or torn), the registry rows and ledger,
the side records, the lane and model rows, the operation markers, the result messages and Slack-post stubs and the stackshot
client's call log, that no more than the cap ran at once, that verb processes of different operations really ran at the same
moment, that the recycle lock was only ever held shared, and that no two resurrect saves overlapped. The recycle lock: shared
holders at once, an exclusive taker (a relaunch driver) refused beside them and a shared taker beside it, `recycle_locked` reading
locked. With real runners: a solo operation starts after the running spawn ended and the retire behind it after it;
`SALA_OP_PARALLEL=1` runs three operations one after the other; two retires of one session never overlap; a burst of five spawns runs three at a time and
leaves five whole rows on their own conversations, with the follow-up tick asked. The suite cleans up on exit and on TERM, INT
and HUP (processes still running on its HOME are killed before the folder goes), and holds a lock on its temp folder.

### `tests/settingsapply.sh`: new, 40 (Wed Oct 14th 2026)

The settings-apply service (`lib/settings-apply.sh`; `watch`'s `settings_tick`; `provision --quiet` and
`SALA_PROVISION_RESULT_DIR` in `lib/provision.sh`): a Claude Code settings change that lands in the config repo, applied by sala on a machine and its peers and never by a session. It writes `~/.claude/settings.json` on every box unattended, so every
check guards a box from a wrong or lost write: the kill switch reading and writing nothing; the first tick recording the
fingerprint and the commit and launching one `sala-auto-settings` unit for the boxes behind it (an asleep box left out
until the heartbeat store says it answers, then its own launch), each box's first look dry — "would apply" in the step's
words, recorded, no apply run, no backup, the file untouched; an unchanged spec launching nothing; a spec change → the
check, the backup beside settings.json here and over ssh (`settings.json.bak-sala-settings-<stamp>`, the step's own
`.bak-provision-*` too), the apply only where a settings step drifts, provision's check after it, the applied line in the
step's words and one diff line per key changed (`model: "sonnet" → "opus"`), the steps script sent exactly the
settings-class steps with `repo` first, nothing posted; repo-only drift applying nothing; a failing step: one post with
the step's own words (`fold_check` now keeps an apply's own failed line instead of replacing it with "still off"), the
box retried after `SALA_SETTINGS_RETRY` for itself alone with no second post, then fixed with the fail cleared; the
hourly retry gate held only for a box whose last try failed (a box that succeeded on an older spec is due at once); a
settings.json that no longer parses after the apply put back from the backup, the box a failure posted once; a step name
no script lists refused by provision before any box, logged and posted once per fingerprint, every box applied once the
steps are back; two runs at once (the second exits 75 with the lock line, the first ends on its own); the unit still
active → no launch, said once over two ticks; an offline box recorded as offline (not failed), the stale post once per
fingerprint naming it, the box applied once it answers; `--check` printing the verdict (in step, or what it would apply)
and writing nothing; `--status`; `provision --quiet` alone refused. Not checked: a real systemd unit (the stub runs the
unit's command at once, so `wd_launch`'s `--fixed` refusal by systemd is not exercised), a real ssh (the stub switches HOME
to the host's folder), the real provision step scripts and their spec items, a real
Slack post, the 5-minute offline backoff (reset by hand), a run from a Claude pane (provision's master guard).

Changed on Thu Oct 15th 2026 (no master): the suite calls `as_op_unit` right after it sets its HOME
(`tests/lib.sh`, header 5). Its `systemd-run` stub runs the `sala-auto-settings` unit's command in the suite's own shell,
so the apply leg's `provision` (the check leg passes on `--check` alone) reaches the guard from under the Claude session
that runs the suite, which with no master is refused and pointed to `sala op`; the real unit runs in its own systemd
cgroup with no Claude session above it, and the cgroup file stands for that. The counts are unchanged.

### `tests/nomaster.sh`: new, 56 ("No master session", Thu Oct 15th 2026); 4 added Sun Oct 25th 2026

*Changed Sun Nov 22nd 2026 (the master path retired, stage 1, the last section of this file): the last-good copy, `master --set` and the lost-config checks below are gone, `--unset` and the guards stay, and a left-over `SALA_MASTER` line's one notice is checked.*

The master is optional since the operation queue (a configured master can be retired once the queue works), and retiring it is one queued operation. Every check guards one of two losses, or the operation itself. A master coming
back from a record after it was unset — `watch` recreating, resuming or bridging it, a last-good restore naming it again —
is a session nobody asked for driving relaunches: `salamander master --unset` on a temporary config is checked to
comment the line out and leave the file parsing with the other lines intact (`salamander config` reads none), to drop the
watchdog's records of the master (name, conversation, bridge, lane, directory) and record `master_unset`, to refresh the
last-good copy to the unset config (removed in the master retirement, stage 1), to be idempotent, and to leave the session itself alone; `master`, `--name` and
`--json` read "unset", and `--set` again clears the record (removed in the master retirement, stage 1). A fleet verb run raw by a Claude session with nobody holding
the one-driver rule is two drivers on the same panes: with no master a Claude ancestor is refused with the `sala op …
--words` line and nothing relaunched (`retire`, `recycle --force`; a verb the queue has no shape for, `restore`, refused
with that said), while the queue's cgroup, a `sala-test-*` target, `--dry-run`, `--not-master`, `--check`, a human's pane
shell (`TMUX_PANE` set, tmux above it) and a `tmux run-shell` (the resurrect boot hook's way) pass; the control, a master
set and a Claude caller outside tmux, passes as before. The operation: a plain `retire <the master>` and its dry run
refuse outside the queue, `op --plan` says "would unset SALA_MASTER, then retire", the unit's log has the unset (its output
included) before the retire, the marker carries `unset_master`, the config names no master, the session is gone, one ✅
post names the unset; a retire that fails after the unset (the pane busy by then) is stuck with `SALA_MASTER` still
unset, the session alive and the post saying `master --set` puts it back (removed in the master retirement, stage 1): `master --set` is gone; an unset that fails (the config's directory
read-only) is stuck with the retire never run and the config untouched. `sala cue`: with a master the words land in its
inbox; with none exit 1, the pointer, the verb table, one example, and nothing in any inbox or the cue log (a cue that
silently went nowhere is an operation the owner thinks happened). `watch` with no master: `--check` healthy and exit 0; a
state that remembers a master with no `master_unset` record is the lost config (exit 1) and healthy once the record is
back (removed in the master retirement, stage 1); a plain tick heals nothing, recreates no session, types nothing (no `/remote-control`), posts nothing and writes no
master record; the post-boot report is one Slack post with revive's summary and not a second one on the next tick (its pinned "no master" wording was removed in the master retirement, stage 1); the
tmux server down with no `tmux.service` and no master is logged and nothing is started (the bare `tmux new-session -s ""`
the master's heal would have run) (removed in the master retirement, stage 1): that log wording changed. The boot hook's revive with no master, launched by `tmux run-shell` as the resurrect
hook is: passes the guard, relaunches the panes, leaves the boot record the report reads. Not checked: a real systemd unit
and cgroup (the stubs stand in; the Claude ancestor is a script named `claude`), a real Slack post, `reauth --done` with
no master (it returns cue's exit 1 and pointer), the heartbeat's `master ""`.

Added on Sun Oct 25th 2026 (4 checks): `model` is a verb of the queue now, so a Claude session's raw `sala model
<session> <model> …` and `sala model <session> --clear` (on a session with a record) are refused with the `sala op model … --from
<you> --words` pointer, and no longer with "the queue has no 'model' verb yet": no row written, the existing row kept. The
`--dry-run` form passes (the queue's plan runs it) and so does the no-argument table form, which is read-only. The target is a
plain tmux session not named `sala-test-*` (those pass the guard from any pane).

### `tests/spawn.sh`: new, 116 (Thu Oct 15th 2026)

The project spawn (`lib/spawn.sh` THE MANDATE and A PROJECT AGENT; `lib/common.sh` THE PROJECT SPAWN'S CHECKS; `lib/op.sh`
the spawn verb and THE MANDATE'S TRANSPORT): `spawn NAME --project <page key> --role front|back [--mandate FILE|TEXT] [--lane
L]`, the one path a web request or `sala op spawn` takes to make a project agent's session, unattended. A session made wrong
is a conversation nobody owns: one made under a name its page does not list reads no mandate and is never found from the
board; one made twice, or over a live name, is two writers; a back agent made without a mandate sits at its first prompt
for good. So every check guards one of those, or the pages' contract the web layer parses. Refused before any page is
asked or anything made (exit 1, no `pages.py` call, no session): `--role` without `--project` and the reverse, a role that
is not front or back, a back agent without a mandate, a name outside sala's rule (characters, a dash at either end, 49
characters; 48 passes), a key outside a page key's shape, an empty `--mandate`, `--brief` of no such file (a file only),
`--lane nope`, `--effort huge`. The page: missing → exit 4 with `NO-PAGE: <key>` at column 0 and the pointer to a session that can write pages (nothing in sala writes to the page store), nobody messaged; `resolve` or `agent-listed` unable to tell, or no
`pages.py` anywhere → refused (exit 1), while a plain spawn with no `pages.py` passes as before (`agent_unlisted` fails
open: the two rules side by side). Not listed → exit 3, the refusal on stderr and, on stdout, `REGISTER: <key>` and the one `post project-agent` command that registers the agent (project, name, `--role` cut from the project's -main agent when the record gives one and `<role>` otherwise, `--front` or `--back`, the mandate's first non-blank line with its heading's `#` stripped, cut to 70 characters (a non-ASCII line at 70 characters, never mid-character), double-quoted for a shell with `\`, `"`, `$` and a backtick escaped, `"<one line>"` when there is none); no `ADD-TO-PAGE`, no YAML block and no instruction to edit the page anywhere in the refusal or the keeper's message; the keeper asked by one stackshot message to the page key with sender `sala spawn` and the same command inside, the same name not again within the hour, each further name once, who heard and the owner's words (`SALA_OP_FROM`, `SALA_OP_WORDS`) in the text; no message with `SALA_SPAWN_REGISTER` configured
(registration is the hook's) or with `SALA_SPAWN_ASK_CMD` set empty, both logged; a name listed on another page and pages.py's
"no project page for this name: nothing to check" (exit 0; a refusal naming `(steward …` instead of `(the page whose …` is read too) both count as not on this page; `SALA_AGENT_CHECK=off` makes no
call and says so. Listed: the dry run prints the plan and makes no session, writes no pane-map row, no lane row (`--lane subscription-1 --dry-run` says "recorded" and writes nothing), calls no hook; no NAME with `--project` takes the suggested name; a tmux
session of the name and a running claude registered under the name are refused before any page is asked and with no
message. `--suggest-name`: `projects/demo-docs` front → `demo-docs-main`, `projects/demo-api` back → `demo-api-<word>`, `projects/demo-room-b` front → `work-demo-room-b-main`, no `--role` refused (the web form shows the suggestion).
The spawns against the fake claude: a front agent with a file mandate given as a relative path → the orientation line
typed with the marker and the ABSOLUTE path (the pane's shell starts in `--cwd`, not where spawn ran), "Do not act on it
until I confirm", every other line a slash command, the pane-map row, no lane row and the default named, the register
no-op said and logged with nothing run; a back agent with a file mandate and `--lane subscription-1` → "Then start on it; nobody is
waiting to confirm" (`--role back` implies `--no-confirm`), the lane row recorded, the hook's four arguments (name, key,
role, file) and its `SALA_SPAWN_NAME/PROJECT/ROLE/MANDATE_FILE/MANDATE_LINE/UUID/LANE`; a front agent with `--prompt`
and a hook exiting 7 → the text typed as the first message with the marker, exit 0, the session up and mapped, one ⚠ line
with the exit code and the log, the hook's file argument empty and the line in `SALA_SPAWN_MANDATE_LINE`. The queue:
twelve shapes outside the table refused with exit 2, nothing queued and no mandate file left (the text written before the
shape check is removed); `--plan` shows the dry run with the mandate's first line and writes no file; not listed at queue
time → exit 3 with the block once more at column 0, nothing queued, the file removed, the keeper asked with who heard and the owner's words; no page → exit 4; a TEXT mandate (a heading, a blank line, quotes, non-ASCII text, dashes) → the marker's `arg=` lines
carry the options and the FILE's path, never the text, the file's bytes equal the text, `--cancel` removes it; a readable
FILE given passes as it is with nothing written; `--prompt` of a path that is a file is text all the same. End to end:
queued with the plan shown → the tick starts `sala-op-<id>` → done and archived, the session up and mapped, reading the
file the queue wrote and starting on it, the file still there afterwards (the session reads it at its first prompt), one ✅
post, no `claude -p`, the register no-op logged from the unit. Two queued spawns of one name → the second refused as
naming the same session (a change to `op_conflict_with`: two of one verb are no conflict except two spawns, since the first
makes the session and the second can only fail on it), its file removed, the first's kept until its cancel removes it. A
name listed at queue time and removed before the run → stuck with "exited 3" and "only the page's keeper can add the
line", no `claude -p` (none could add it), no session, the keeper asked from the unit with who heard and the owner's words (the runner exports `SALA_OP_FROM`, `SALA_OP_WORDS`), one 🚨 post, the mandate file kept for the next try. Not checked: the real
`pages.py` against live pages (the stub answers in its shapes: `<key> True|False|None`, `listed on <key>: …`, the exit-3
line, "nothing to check"), a real stackshot message (`client.py message`), a real register hook, a real systemd unit (the
stub), a real Slack post, the `--fork` and `--master` paths (unchanged then; `tests/mod.sh`, `tests/ledger.sh`; `spawn --master` was removed in the master retirement, stage 1).

### `tests/lanefields.sh`: new, 109 (Thu Oct 22nd 2026)

The lane fields (`lib/common.sh` "THE LANE FIELDS", `lib/lane.sh` `--list` and `--json`): what a lane is (provider, client, org,
billing, plan, account, credential, region, status) apart from how it launches. Fields only, so what is guarded is the
launch side of the change, not the table's wording. **An unknown lane word**: `lane_known` fails for a word that is no lane and every entry that takes a lane (`lane_check`, `sala lane <word> …`, `lane default <word>`, `spawn --lane <word>`) refuses it by name; a stale word never falls back to the default without a sound and the op queue never accepts it. **bedrock** is a known lane
that `lane_check` refuses as not set up, so no pane and no default can be put on a lane with no launcher (a relaunch onto it
would sit at a shell). **sdk** stays an accepted word (an alias of api with client claude-agent-sdk) with its settings
`SALA_LANE_SDK_PIN`, `SALA_LANE_SDK_CMD` unchanged: a row of sdk in `lanes.tsv` must keep launching as
it did. **`lanes.tsv` is never rewritten**: a seeded table (rows of the accepted older words and of an unknown one) is compared byte for byte, mtime
included, across the table, `--list`, `--json` and four refusals; a written row is still `<session>TAB<lane>`; a row of an unknown word is flagged under the table and launches on the default, and a default file naming an older word reads as its lane (stackshot reads these names). The rest is the spec held in place so a later edit cannot drift from it: every field of the four lanes, the
spec's lists (providers, clients, plans, statuses) and the usage/subscription rules, config overrides winning and a bad
override flagged, `--json` parsed (a program reads it: null for a field a lane leaves out, the sdk alias) and `--list`'s
columns lined up. A few of these are wording by the rule above; they stay because the fields and the table
are the deliverable. No tmux server is started.

### `tests/netwake.sh`: new, 29 (Thu Oct 22nd 2026)

The network-stop wake (`lib/common.sh` THE NETWORK STOP and `net_scan`, `lib/watch.sh` NETWORK-STOP WAKE, the count in
`lib/revive.sh`'s boot summary and in the post-boot report). It guards a session that does nothing for hours: after a reboot with DNS down a pane can end its first turn on "Can't reach the API server", and nothing retries such a turn. It stays by the rule's first loss (a session lost to its owner), and each
check is one way it would fail unseen. Transcripts are written by hand around a fixture in the CLI's shape (`tests/fixtures/net-eai-again.jsonl`, the error and the turn_duration record after it); the fake claude takes the message on its messaging socket
(`FAKE_SOCK_LOG`) and DNS is a `getent` stub. Checked: the detector reads only the newest assistant record of the main
thread, and only an API error record with the text family (a pane that worked after the error, an answer that quotes the
text, the usage limit and an error older than the lookback are not stopped; two errors in a row are one run with a first and
a last epoch); DNS down sends nothing, and the lookup is made once a tick and only while a pane waits; DNS up sends exactly
one message to each stopped pane with the plain text, never to the others, a busy pane once it is idle; a second run, and a
woken turn failing again on the same error, send nothing more (a second message into a pane that cannot answer would pile
up); a pane that worked and stopped again later is a new episode and gets one more; a pane whose session is gone is skipped
without a log line; the knob off reads and keeps nothing; a plain `watch` tick runs the step (the timer's path); the
post-boot report names the panes stopped right now and not the ones that answered; revive's boot summary says "1 resumed, 1
of them stopped on a network error; woken once the network is back" for a pane it resumed whose last turn ended on it, and
revive itself pushes nothing. Not checked: the message's wording beyond the sentence the brief gave, the real CLI's reaction
to the message (the fake logs it), and a live resolver (`getent` is a stub).

### `web/tests/test_board_items.py` and `web/tests/test_board_items_ui.py`: new, 13 and 9 (Thu Oct 15th 2026)

*The page side of this entry was removed Thu Nov 5th 2026 with the item count button (the entry at the end of this file). The server side stays.*

The page shows each live session's open stackshot items and marks the sessions with something waiting on the owner
(`web/README.md`, *Board items*). Neither of the rule's losses applies to a read-only view, so the checks kept here
guard the one thing a wrong answer costs: the owner acting on the page's word about their queue. A missing red count is a decision they do not know is theirs; a count on the wrong session, or one that counts a held item, sends them into a session that has nothing for them; a wrong link sends them to the wrong item. Every check protects one of those or the
token. Server (`test_board_items.py`, a fake fetch, no real board: `conftest.py` points the token and URL settings at
missing files for every test): the waiting rule (`decision` in `needs` and not held; a held item is never waiting
whatever its `needs`; `external` is not the owner), the item's page from its shown id (`board#N` → `/items/N`,
a temporary id as its dashed form, an old `sN` as it is) and the order waiting first, held last; the
first start answers at once and fills in for the live sessions, one round per minute however many pages poll, a
restart serves the saved answer and refreshes once, a fresh saved answer asks nobody; the state file is 0600 and
holds no token and no server address; a missing token or URL file gives its plain message and makes no request; a
401, an unreachable server and an unexpected answer carry no secret in their message and keep the last answer; one
session's failing read keeps that session's last answer and marks the round `partial`; at most 4 reads in flight;
`STACKSHOT_URL` wins over the file and a non-URL is refused; the request goes to `/client/items?key=<name>` with the
bearer header. Page (`test_board_items_ui.py`, headless Chromium, the three APIs stubbed): the chip sits after the
name and outside the fold (markup and the `FOLD` list parsed); the sidebar rows carry no board count (a later change
removed it: the rows show the unread reply count, `test_unread_count.py` below; the board count lives on the header chip
and the Overview); a tap on the chip opens that session's sheet (the address and the sidebar unchanged) with the rows in order,
each the item's page in a new tab with `noopener`, the tags saying whose move it is, the held one under its line, 44 px
rows, a bottom sheet inside the screen on a phone that scrolls inside itself with 40 items, Escape and the scrim
closing it and the focus going back; the chip at 320, 390, 760, 1000, 1100 and 1280 px beside a whole name, inside the
header, no sideways scroll, the icon and the count alone at every width (43 px; the words in its accessible name and
tooltip) and nothing folded from 1000 px, as without it (`test_header_fold.py` also holds a short name with four badges
folding Reload at 996 px with the chip, nothing without it, since the toggle left the fold), a popover under it at 1280 px and the bottom
sheet at 390 px, hidden in the Overview; the 60-character name folds everything with the chip whole beside it and is cut only at a phone's width; the Overview's
count on the waiting session only, opening its sheet with the table's page scroll unchanged at 390 and 1280 px;
WCAG AA (4.5:1, opaque) for the chip, both strong and quiet, and the tags in both themes; the first paint
not moving when the board's answer lands (every row's box and the header's the same before and after) and a failed
poll leaving the markers; one request on load and one a minute. Not checked: a real phone, the access proxy in front, the production service, a live stackshot answer.

Added on Thu Oct 22nd 2026 (the Waiting group; 2 checks in `test_board_items.py`, 4 in the new
`test_board_items_waiting.py`; two assertions of `test_board_items_ui.py` reworded). The sheet's "On hold" group became one
group "Waiting" built from stackshot's one rule for an item that waits, and a wrong list is what costs here: an
item handed to another session shown as this session's work, a late one not looking late, or the owner's red count moving.
Server: `mover`, `wait`, `expected_by`, `overdue` and `step` pass through as they come (a fractional epoch cut to whole
seconds), "waiting on the owner" is `mover.kind == "owner"` and not an item that waits `via` another (not counted twice), an
older answer without a mover keeps the `needs` rule and its exact old shape, and malformed fields (a string mover, an
unknown kind or wait, a boolean, a negative step) are dropped and over-long names cut. Page (`test_board_items_waiting.py`,
headless Chromium): the sheet's order (the session's own items, "Can no longer end" apart, then Waiting by expected-by with
the undated item last, no "On hold" group); a hold or an idle item the session moves itself stays active; each row's line
(whom or what, `via`, the kind of wait in words, the time in the `SALA_TZ` zone (local time when unset), no time invented for an undated one); "overdue" as a word
on the row for the late ones only; the red count and tag staying the owner's alone; the chip naming the other waiting rows; the
quiet count leaving the Waiting rows out and a session with only Waiting rows having none; AA contrast of the new tag and
line in both themes; and an older stackshot (no new fields) falling back to `held`. Not checked: a real stackshot answer
with the fields (its shapes were read, not called), and the choices a reader could take the other way: a failed wait of the
session's own sits under "Can no longer end", not among its active items.

### `web/tests/test_reply_footer.py`: new, 8 (Thu Oct 15th 2026); 9 with the closing paragraph (the same day)

A reply's footer, the labelled closing notes a session leaves last (a lead word, a colon and optional bullets), renders apart from the body (`web/README.md`, *Develop*). Neither of the rule's losses applies to how a reply is drawn; the checks kept guard what a wrong split costs the owner: body text shrunk and dimmed as if it were bookkeeping (a footer swallowing the body), a note left in the body where the point was to set it apart, a closing ask shrunk and dimmed with the footer (the ask is what they must act on), and a link in the footer they cannot read or tap. The rule (`splitFooter`, run in node): a note after a blank line and a note line right after prose both split; a note with its bullets, then two more notes, is one footer of three notes with the bullets on their note line; a lead in a second script with bullets, and a note after it, is a note of its own (a bold lead too, while a line that starts with the lead word and no colon is prose); four adjacent notes of one kind are four notes; a note followed by two paragraphs, a reply with no note, a single note-like line right after prose, a deck's `Page 1: …` lines and a sentence starting with a word that only looks like a lead ("Board members") are all body, and a reply without a footer comes back as its own text; bullets above the first note stay in the body; a note right under a bullet is its own note; trailing blank lines belong to nobody; a fenced block right under the note means no footer; the footer as the whole reply has an empty body. The closing paragraph (an ask after the notes; such replies showed unstyled): a footer of two notes, then one paragraph, splits into body, footer and tail, with bold leads the same; notes of the weaker kind alone before a paragraph stay body; a note then one paragraph is footer and tail; a paragraph that begins with a note line, or one of nine lines, keeps the reply whole and eight lines is the cap; the ask with its bullet options is one paragraph; a footer that starts the reply with a tail has an empty body; trailing blank lines after the tail; bold and underscored leads read as the plain leads while a bold word that is no lead stays prose; a backticked slug after a lead is a note. The page (headless Chromium, the fake transcript with one reply per case): every footer is
a second `.md` after the body at 0.85 of its 16px, in the `--muted` token (the colour an element given `var(--muted)`
computes to) with AA contrast (4.5:1) on the page's background in the dark and the light theme, under a 1px rule in the
`--border` token 10px below the body, with one block per note each below the last (Board: a paragraph and its list);
its links are anchors in the accent, underlined, opening in a new tab with `noopener noreferrer`, hit where they are
drawn (`elementFromPoint`) and no shorter than a body link (22px against 19px); the footer that is the whole reply has no
rule and nothing beside it; a reply with a note followed by two paragraphs, one with no note and one with two paragraphs
after its Write-up render as the one `.md` that `md()` alone makes of the text (`outerHTML` equal); a footer followed by
the ask, with plain leads and with bold ones, renders body, the dimmed footer under its rule, then the ask as a third
`.md` at the body's size and colour with no rule and a gap above, in that order, its links anchors in the accent that hit
where they are drawn and no shorter than a body link's, the bold lead drawn as its word and not its asterisks; a code
block's copy button stays in the body and the footer gets none; the message's copy button hands the clipboard the text
as written; no sideways scroll at 320, 390 and 1280 px with a 290-character URL in a footer note, every footer and tail
block and link inside the viewport; a reply appended to the transcript while
the page is open (the stream's `append`) arrives split the same way. Not checked: a real phone, the page's webfont (the headless browser falls back to a system font, so the tap heights are that font's), a reply arriving while the stream
reconnects (the `reset` path renders through the same function), the production service.

### `web/tests/test_composer_lists.py`: new, 14 (Thu Oct 15th 2026)

Tab as an indent and lists that continue in the composer (`web/README.md`, *The composer*, "Tab and lists"). The rule's
first loss applies: these keys edit an unsent draft under the owner's hands, and the session receives the text the box shows,
so a wrong edit, a lost caret or a payload that differs from the box is a message they did not write. Every check guards one of those, or the way out of the key trap. Headless Chromium, trusted keys over DevTools, on a desktop and in emulated
touch mode: Tab in the empty box is two spaces with the focus still in the box and nothing sendable, mid-line at the
caret, over a selection in its place, twice in a row never a focus move; Shift+Tab takes two, one or no leading spaces off
the caret's line alone with the caret and a selection kept on their text, and with none to take neither moves the focus
backwards; Tab on `- `, `* `, `1. `, an empty `- ` and an indented item nests it with the caret on its text (a caret put at the line's
start too; a range from the line's start keeps its start before the marker), a dash without
its space, `1.a` and a dash mid-line are plain lines; a selection across lines indents and outdents every line it touches
(a selection ending at a line's start leaves that line out; two, one and no spaces taken per line; backward stays
backward; list lines nest as lines; nothing to outdent changes nothing). Escape then Tab leaves the box (the focus moves
on, the text untouched) and a focus back, a key press after Escape, or the one passed Tab arms it again, while a second
Escape or a Shift pressed alone does not. The guards, on synthetic keydowns the handler must leave alone: Tab with Ctrl,
Alt or Meta, with Shift+Ctrl, with `isComposing`, with `keyCode` 229, Shift+Enter with either, and all of them between a
`compositionstart` and a `compositionend`, each not prevented and the text as it was, the keys the page's again after the
end; a DevTools IME composition with a 229 key during it and Tab nesting after the commit. Lists: Shift+Enter on a
desktop continues `- a`, `* a`, `1. a` (`2. `), `9. a` (`10. `), an indented item with its indent, a list after a blank
line, and the item typed on continues again; the empty item ends the list leaving the line empty (the indent gone too, a
numbered item, an item of spaces alone, a middle item between two), the box empty again after the only item, and the
next Shift+Enter is the plain break; mid-line splits the item with the caret after the new marker, a selection within the
line is replaced then continued, a caret put at the line's start or inside the marker is at the item's text, so Shift+Enter there splits the item,
a range from the line's start and a selection across lines get the browser's own break; the `- ` typed stays the text `- `; plain lines (`a - b`, `-x`, `1.a`, `1) a`, `-`) break as before.
Touch mode: Enter continues and ends a list, Enter on a plain line stays a new line, Shift+Enter and Tab from an
attached keyboard do the same, the Send button and Ctrl+Enter send the box's text. The payload of a six-line draft with
nested and numbered items and a blank line is the box's text byte for byte on a desktop and in touch mode, a trailing
marker included, and the pending bubble shows it; Ctrl+Z takes back a continuation, a nest, a multi-line outdent and a
list's end one key each; a draft with its indents and markers survives a reload. Not checked: a physical phone (an on-screen keyboard: whether it commits a composition before its Enter, what its Tab arrives as), a CJK IME, Firefox or
Safari (whether `execCommand` is there; the fallback splices the text and dispatches the event itself), the production
service.

### `web/tests/test_composer_cm6.py`: new, 13 (Fri Oct 23rd 2026: the composer on CodeMirror 6); 17 since Sat Oct 24th 2026

The composer moved from a hand-made contenteditable to CodeMirror 6 (`web/README.md`, *The composer* and *The bundle*). The
rule's first loss applies twice over: the box holds an unsent message under the owner's hands, and what the session receives is
the document, so a marker typed into the text, a caret that lands inside one, a Backspace that eats the wrong thing or an IME key that edits the box is a message they did not write. The bundle is vendored (a minified script with the MIT banner, the exact
versions of `@codemirror/state`, `view` and `commands` in the banner, the README and `package.json`, the lockfile's resolved
versions, the recipe's files, nothing fetched at runtime, loaded before `app.js`, served from `/static` with no other script on
the page, CodeMirror's EditContext off in the source and the bundle). Headless Chromium, trusted keys over DevTools: `- a` is
drawn as a dot (a widget with `contenteditable=false`, its glyph in from the line's left edge and clear of the text, in the muted
colour) while the document stays `- a`; the new line continues the list and the box's text is sent byte for byte with no
glyph in it, bubble included; `1. ` keeps its number in a styled, hanging marker, `* ` is a dot, a nested item sits further in,
`-a`, `1.a` and a dash mid-line are no lists, a long item wraps under its text. The caret: ArrowLeft from the text start goes
to 2 and stops there on the first line (not 0, never 1); the indent is part of the marker; numbered items;
vertical motion onto the marker's columns lands on the text; a programmatic move inside a marker or to the line's start is
put on the item's text, and a selection end inside it on an edge; Shift+Left extends over the whole marker; a tap on the dot
or left of it lands on the item's text, right of it in the text; the "- " typed at a line's start leaves the caret on the
text, and spaces put in front of a marker by the page make a nested item with the caret on its text. Backspace at an item's
start takes the marker and indent and leaves the text (`- abc`, `  - abc`, `1. a`, an empty last item, a nested star, the only
empty item), the line then has no dot, no padding and its text at the left edge, Backspace elsewhere is the ordinary one, the
next one after leaving deletes a character, a selection with markers in it is deleted whole. An IME composition in an item:
the marker stays drawn while it composes, commits after the marker, the composition events are as typed, an Enter key with
`keyCode` 229 sends and adds nothing, a Backspace with `keyCode` 229 at the item's start does not leave the list, and a
numbered list typed with composed text sends as typed. A paste of an image in a list item is a chip and the document is as it
was; a text paste with an HTML flavour is the plain text in one undo step; a file dropped on the editor is a chip and never text
(CodeMirror's own drop would read it as text); after a send Ctrl+Z does not bring the message back and Ctrl+Y redoes typing; a
list draft is stored as plain markdown and comes back drawn after a reload. The look at 320, 390 and 1280 px in both colour
schemes: no sideways scroll, the row and the send button inside the screen, 22 px lines, past 40vh the editor scrolls instead of
growing, text and marker contrast at least 4.5 against the row, and the colours are the app's variables of the scheme; the
empty box is the send button's 30 px and grows two lines at 22 px each.

Added for Sat Oct 24th 2026: the bullet was too small and the cursor could move in front of it; `- ` still becomes a bullet and both are fixed: four tests. The bullet is a disc the theme draws, measured from a DevTools screenshot of the marker box and of the item's own letters (`xxxx`), in the dark and the light scheme, on an item and a nested one: at least 0.45 and at most 0.8 of the font size across and as high, round (width and height within 2 px), at least 1.5 times the ink of the `•` glyph it replaced (measured in the text's font on a canvas), its middle within 2 px of the middle of the letters' ink, the marker box still 1.5em wide with the text clear of it, the `•` still in the DOM and unpainted (`-webkit-text-fill-color`), the document and the nested disc's place unchanged. The caret rests at the item's text and never before the marker or in it: put at every offset from the line's start to the text's start, for `- `, `* `, an indent of one and two levels, `1. `, `12. ` and an empty item, on the first line and on later ones with plain lines around; a programmatic selection (`selectOffsets`, a dispatched selection); the `- ` typed at a line's start; Home from the text, from mid-text, on a later line and twice in a row; ArrowLeft stops at the text on the first line and goes on to the end of the line above elsewhere (two keys, then one character back), on indented and numbered items too; ArrowRight from the end of the line above; ArrowDown and ArrowUp onto a list line from several columns; Ctrl+Left, Ctrl+Up and Ctrl+Down; a tap left of, on and right of the dot, on a later line and on a nested item; a range from the line's start survives (Select All, Shift+Left over the marker, Right collapsing it to the text). Backspace where the caret lands (a caret put at the line's start) leaves the list, typing there goes into the text, and the text sent is `- item` with no glyph. An IME composition from a caret put at the line's start (`- `, a nested item, `1. `, in front of text) stays after the marker with the marker drawn at every step and commits after it. Not checked: a physical phone (an on-screen keyboard's Enter, Backspace, image chip and IME composition through CodeMirror without EditContext), Firefox and Safari, the font.

Changed with it, because the editable's DOM is CodeMirror's now and no longer a text node: `test_composer_editable.py`,
`test_composer_touch.py`, `test_composer_lists.py`, `test_back_button.py` and `test_composer_fit.py` read the text through
`getText()` and the placeholder as CodeMirror's `.cm-placeholder` (not a `.blank` class and `::before`); the hand-made editable's
DOM-shape checks (how the browser's `<div>` and `<br>` read as lines, the `html` of the box) are gone with the walk they held; a
caret inside a marker is not a state any more (the Tab cases keep the caret before the marker, the Enter case at the marker's
edges); Ctrl+Left by words is the editor's; an `<img>` lift is checked with CodeMirror's own `cm-widgetBuffer` images left alone;
`#input` is a `contenteditable="true"` with `-webkit-user-modify: read-write` (CodeMirror's plaintext-only is overridden) and
`break-spaces` wrapping.

### `web/tests/test_back_button.py`: 13 → 26 (Thu Oct 22nd 2026; one check parametrized twice)

What Back does in sala (`web/README.md`, *Back*), rewritten after a trial of the first build on a phone: the
sessions and the Overview are peer views with no history between them, Back closes the open layer (the sidebar drawer, a
sheet) and otherwise leaves sala, the sidebar-open view must not exit the app, sala opens on the last view, a desktop
browser steps through the sessions visited, and unsent text stays with its session. The rule's first loss applies: a
Back that leaves sala from a session, walks between views or closes nothing drops the owner out of the conversation they were in (the installed app exits) or leaves them in a drawer or a sheet they cannot put away one-handed; the composer's text
reaching the wrong session is the same loss in another form. Every check holds one of the rules against the browser's
real history, driven in a headless Chromium with real taps (DevTools `Input` events, so the pushes have the user
activation a finger gives), `history.back()` and `forward()`, `Page.getNavigationHistory` for the entries and the
position, `Page.reload`, and a sentinel page navigated before sala so that leaving it is asserted. Phone, 390 px
(replace mode): A → B → C → Overview → A through the drawer and the Overview's table keeps one entry (its URL replaced
each time, the history length not growing for a navigation that opens no layer) and one Back leaves; Back from the
Overview leaves, and the drawer opened on the Overview closes on Back with the Overview staying; the drawer (its pushed
entry, the focus on its close button) closed by Back with the session still shown, by the scrim and by the close button
(the focus on the button that opened it), a row tapped in it replacing the one entry with no stale entry under it, the
open session's own row changing nothing, one Back leaving after any number of sessions; the items sheet closed by Back,
the scrim, Escape (the focus on the chip) and the close button, Forward re-opening it from its record; the sheet over the
drawer closing one per Back and a third leaving; a navigation with layers open going back under them first, the popped
entry left ahead as a Forward entry that re-opens its drawer over the view shown (the URL of the view, not the old one)
and drops a sheet that was another session's; a reload with the drawer or the sheet open leaving them (a same-document
traversal, the page the reload made) with no dead entry, Back leaving; a launch with no view opening the remembered
session with the sidebar closed, written into the launch entry (a reload keeps it, Back leaves), the Overview when
remembered, when nothing is remembered and when the remembered session is gone, a deep link winning over it; every view
written to the remembered one; a dead session link saying so with a link to the Overview that replaces it; an older `#…` address set
from outside and a link in the page (the first the browser's push, recorded; the second a replace); widening past the
drawer popping its entry, the mode read at the next decision (a row pushes at 1280 px, replaces again at 390) with the
entries already made staying; Chat/Terminal and the ⋯ menu adding no entry and changing no record; the keyboard going up
(height 450, a field blurred, a resize) and down closing no layer; Escape closing one layer per press and the focus
going back to the button that opened the drawer; no `beforeunload` listener on the window (DevTools'
`getEventListeners`) nor in the script; two `history.back()` in a row closing two layers and a third leaving; an entry
of the first build (`depth`, `base`, `overlays`) read as no layers and the next entry written in the new shape.
Installed app (`display-mode: standalone` emulated in the page, as DevTools has no such media feature) at 1280 px:
replace mode on a wide screen, the sheet a layer and the sidebar no drawer, the last view reopened on a launch with no
view. Desktop browser, 1280 px (push mode): Overview → A → B → C pushing four entries, the same session again adding
none, Back walking C → B → A → Overview and Forward, the Overview pushed from a session, the items popover and the New
session popover each a layer, the Get Help link pushed; a phone in landscape (844 px) pushing as a browser does. Links:
modified clicks (Ctrl, Meta, Shift, Alt) and the sheet's stackshot rows left to the browser (not prevented), a plain
click taken; the sheet's rows and the Overview link from a deep link at 390 and 1280 px (one entry becoming the Overview
on a phone, a view pushed in a browser). The composer's text: typed in A it is stored 400 ms later (`localStorage`),
kept when switching to B, where the box is empty (it was not before: the text would have been sent to B) and B's own
text is kept apart, back in A on return, kept across the Overview round trip and across a reload with the tab's
`sessionStorage` cleared, removed when sent (the send payload checked) and not coming back, B's untouched; emptied by
hand it is removed, a draft the first build kept in `sessionStorage` carried over once, 20,000 characters at most. Not
checked: a real phone or the installed app (a phone's Back is the same `history.back()` for a standalone app, and the
standalone mode is emulated by answering the page's own media query), Firefox and Safari (the same History API;
`popstate` on a fragment navigation is in the HTML standard), the browser's Back-button rule that skips entries pushed
without a tap (the tests drive `history.back()`, which does not skip them; every push in the page comes from a tap, and
the tests' taps are user activations), a keyboard on a real phone (the viewport is resized, no keyboard is shown), the
production service. Changed with it: `test_composer_editable.py`, `test_composer_lists.py` and `test_reload_menu.py` read
the draft from `localStorage` (saved after the last keystroke and kept until sent, no longer stored only as the page goes
and taken once), `test_new_session.py::test_back_closes_the_sheet_and_stays` (since replaced) and its last check read `layers` for
`overlays`, `test_board_items_ui.py` opens the drawer by its button (a phone no longer lands on it) and
`test_name.py` takes its no-hash title from a wide window (a phone opens on the Overview).

### `web/tests/test_quota.py`: 9 → 25 (Thu Oct 15th 2026)

The Overview's lane cards: each account lane's usage limits from Anthropic's usage endpoint (`web/README.md`, *Overview*
and the API table). Neither of the rule's losses applies to a read-only card; the checks kept guard two things. The
sign-in token: read from the lane's file, sent as the bearer, never in an answer, a state file or an error. And what the
page does when Anthropic refuses: a lane card read "usage endpoint answered HTTP 429" in red while the page itself kept
the refusal going by asking again every 55 s, so a check that hammers upstream, or a card that cries wolf over numbers it
still has, is what these guard. Server (the usage endpoint a fake; no real credentials file is read): the labels,
percents and plan; one upstream ask per lane per 5 minutes however often asked; an expired token is not sent, nor a
missing or unreadable sign-in, and such a failure (kind `sign_in`) is looked at again at the next poll with no wait
saved; a 401 keeps the last answer; an unexpected error carries only its type and backs off; the request's URL and
headers, and a 500's error with no token in it; answers kept on disk and served at once after a restart, refreshed when
due. The backoff: a 429 carries its `Retry-After` (a count of seconds; an HTTP date as seconds from now; none or
unreadable as none; a date gone by as a negative, which the clamp makes a minute); with one the lane waits exactly that
long, polled often, and sends nothing meanwhile (the fake's call counter), clamped to a minute and to 3 hours; without
one 2, 4, 8, 16, 30, 30, 30 minutes, each wait checked 2 s before its end (nothing sent) and at it (one ask); a success
clears the error, the kind and the next try and starts the series over; another status and no network back off from a
minute (1, 2, 4, 8, 16, 30, 30) as kind `failed` with the last numbers kept; the two lanes on their own (lane A refused, lane B fine: lane B refreshes on its TTL while lane A waits, and lane A's wait grows alone); the wait saved in the lane's file next
to the figures (`nextTry`, `errorKind`; never the error text, the flags or the token; 0600), a restart with the wait
still ahead sending nothing and saying the kind and the next try, one with the wait over refreshing at once and
dropping it; a refusal before any answer kept across a restart the same way; end to end through `fetch_usage` (only `urlopen` faked): a 429 with `Retry-After: 2400` asks nothing more through 2399 s of the page's 55 s polling and one more ask at 2401 s, then a `URLError` keeps the last good numbers with kind `failed` and a backed-off next try. Card (headless Chromium, both kinds): with
saved numbers the line is `.q-err.q-soft`, in the colour the `--muted` token computes to and not the `--error` token's,
opaque, AA contrast (4.5:1) on the card in the dark and the light theme, the three rows still drawn, no second "as of"
in the head, the numbers' time and the next try in it (as the page's own Intl writes them in the `SALA_TZ` zone), no "endpoint",
"HTTP" or status in it and the server's words on hover only; with nothing saved the line is red (`--error`), with the
next try and no rows; a good answer has no line on either lane card. Not checked: a real 429 from Anthropic (the
`Retry-After` shapes are RFC 9110's), the production service, a real phone.

### `web/tests/test_sent_images.py`: new, 15 (Thu Oct 22nd 2026)

The images a session sends to the owner with `SendUserFile`, shown inline in the chat (`web/README.md`, *What it can and
cannot do*, "Images a session sends"). Neither of the rule's losses applies to how a reply is drawn; what these checks
keep guards the one new way a browser can make this machine read a file: `/api/file-image` serves a file from disk on
the strength of a transcript line, so a path outside the home directory, a hidden or secret-named one, a file that is
not an image or one too large must never reach the page. The line shapes come from a fixture in the CLI's shape (`web/tests/fixtures/send-user-file.jsonl`: a `SendUserFile` call with a png, a docx and a jpg and its result line). Parser: one `file_image` block for each image among the files
(the docx none; the URL's `k` counts every file), the caption once, on the first image; no path anywhere in the block;
the result line stays an ordinary tool result; only an assistant's `SendUserFile` call makes a block (not a `Read`, not
a `files` that is no list, objects with a `path` read, numbers and nulls dropped); `find_sent_file` finds the k-th file
of the block at i of the line with that uuid and nothing for a tool result, a missing block or file, an unknown uuid.
Reader: the four types served by their first bytes (an upper-case extension too); a script, an svg, a text file under an
image's name, an image under a `.txt` or `.svg` name, a pdf and an empty file refused; a path outside the roots, one that
climbs out with `..`, hidden directories and files under a root (`.ssh`, `.config`, `.claude`, `.local/state`), names
that say secret (token, credentials, secrets, password, id_rsa), the root itself and a NUL in the path refused, an
ordinary path served as the control; a link out of the roots, one into a hidden directory under the root and one to a
directory outside refused, one that stays inside served; a relative path read against the line's working directory
(none given: refused; one that climbs out: refused) and `~` against `$HOME`; the size cap at exactly its edge; the default roots (home and `/tmp/claude-<uid>`) and the environment setting that overrides them. Route (the app through a test client): type,
`nosniff`, the sandboxing policy and private caching; the docx, a file number past the call's, a block that is not
there, a tool result, an unknown uuid and no transcript, a non-number and a negative index (never Python's last file),
and a file that has gone, all 404; a transcript that names a file outside the roots, a hidden one, `/etc/passwd.png` or a
`..` path gets no image. Page (headless Chromium at 390 px, dark): the image is in the reply with the tool folds hidden
(the default), `loading="lazy"`, decoded at its natural width, no wider than the screen, no sideways scroll, a link to
the full image in a new tab with `noopener`, the caption under it; an image that does not decode shows "Image not
available: detail.jpg" in place of a broken icon, and so does a file that does not exist. Mutation checked once: with
the hidden and secret test off, three of these fail. Not checked: a real phone (the width is emulated), the tap
opening a new tab, the production service, an image over a slow network (lazy loading is the browser's), and what a live Claude Code does when `SendUserFile` refuses a path.

### `web/tests/test_bang_pending.py`: new, 7 (Wed Oct 21st 2026)

A `!` shell command typed in the chat box ran once, but its bubble stayed at the bottom marked "Queued: not in the
transcript yet" with the same text. Claude Code records a `!` input as a `<bash-input>` entry, which the server turns into
a command block, never a text block, so the pending bubble (matched against text blocks only) never merged and turned
"queued" after 60 s. What the checks keep guards a shell command run twice: the parser's block for a `<bash-input>` record (a plain user record, with the output in a separate `<bash-stdout>` record); the pending bubble merging with that
block, whitespace-normalised; another command, an entry older than the send and a slash command not merging; the bubble
never turning "queued", its note saying it is not sent twice, and no Retry on it (a failed send keeps Edit only); an
ordinary message still merging, still turning "queued" and a failed one keeping Retry; the "first new prompt" fallback
not taking a `!` bubble. Four of the seven fail on the page without the fix. The page parts run in a headless Chromium
(skipped without one) with the send stubbed and the 60 s timer fired by hand. Not checked: a real Claude Code pane
running a `!` command, a real browser, the production service.

### `web/tests/test_bang_pane.py`: new, 21; `web/tests/test_bang_live.py`: 20 became 26 (a live-pane check on Claude Code 2.1.312)

A first version showed a running `!` command in the chat and offered Stop, gated on a `<bash-input>` transcript record and on a pane
with no input box. On 2.1.312 neither holds (no `bash-` line until the command ends; the input box stays, with the output,
`+14 lines (18s)`, `(ctrl+b ctrl+b (twice) to run in background)` and a footer `esc to interrupt`), so the chat never showed
the block and Stop answered 409. `tmuxio.bang_pane` now decides from the capture. What the checks keep: a running command found
with its command from the `! ` echo and its text from the output lines (no rules, box, footer, hint or elapsed-time line: `+N lines (Ns)`, a bare `(Ns)` after short output, `Running… (Ns)` for a quiet command, h/m parts included; a quiet command with only that timer still counts; the same
text when the counter ticks; the same under colour codes; either marker alone is enough; a pane with no input box read the
same; the last 40 lines, each cut); and none of these taken for a running one: a finished command, one stopped with Escape
(the command back in a shell-mode box), a model turn that shows `esc to interrupt`, a model's own Bash call with the same
`ctrl+b ctrl+b` hint and an older `! ` echo higher up (the guard: the nearest turn above the box must be the echo; without it
this fails), a thinking spinner after a finished command, a screen whose echo scrolled off. In the stream and at Stop, on a
private tmux server with fake panes showing these screens and a transcript with no `!` record: the block shown, unchanged text
not resent, changed text resent, cleared when the prompt is back, shown again on a reconnect, found when started while the page is
open, never shown for a model turn or a model's Bash call, an idle pane looked at every 2 s and not every 0.75 s; Stop sends
Escape alone or Escape then Ctrl-C, and answers 409 with nothing sent for a finished command, a model turn and a model's Bash
call. The older transcript-record tests stay as the fallback's. Not checked: a real Claude Code pane (the fixtures are rebuilt from a described capture, not a verbatim file; the exact indentation of the echo and the output, and whether a
command shorter than 2 s shows either marker, are unverified), a command whose echo scrolls off a long screen (not found, by
design), and the production service.

### `web/tests/test_bang_output.py`: new, 8; `web/tests/test_transcript.py`: 7 added; `test_bang_pending.py`: one line changed

The output of a finished `!` command was a closed "command output" fold, one tap from what the owner had just asked for. It is now
its own block kind (`bang_output`) and shows open under its `! <cmd>` line. What the checks keep: the parser (a record with both tags, stderr alone, stdout then stderr with no tag left in the text, no output at all, a clip at `TEXT_LIMIT` that says so;
a slash command's `<local-command-stdout>`, a task notification and another wrapper staying folded notices; the command line
still a command block; stdout that holds the closing tag as text not cut short and the stderr read once; an unmatched opening
tag showing its text, not "(no output)"). Keyboard: the text a tab stop, and focus landing on the Fold button when "Show all" goes. On the page, at 1280 and 390 px: the box open and not in a `<details>`, headed "Output · N lines", a real
Fold button with `aria-expanded` and `aria-controls`, the box right after its command line, the first 12 of 30 lines with links
still links and "Show all 30 lines", "(no output)" for an empty one, nothing wider than the chat; Show all opening the rest in
place; Fold closing and opening one box and leaving the others; the slash command's output still a closed fold; the truncation
note kept; the live block of a running command removed in the same call that draws the box, the box right under the command
line, and the stream's later "not running" changing nothing. Headless Chromium parts skipped without one. Not checked: a real
Claude Code `!` command end to end (the records are rebuilt from the shape in test_bang_pending.py), a screen reader, the production
service.

### `web/tests/test_list_render.py`: new, 6 (Thu Oct 22nd 2026)

A numbered list drew with uneven indents: item 6 and items 11 to 13 flush left as lines, items 7 to 10 indented as a list.
Cause (found with the vendored marked 12.0.2 in node): CommonMark lets a list interrupt a paragraph only at "1.", so a run
starting at 6 or 11 right under a prose line stays paragraph text. `mdPrep` (shared.js) now puts a blank line before such an
item. What the checks keep guards a reply that is mangled the other way: a list or a number rewritten that was fine. Kept:
the cause as a canary (marked alone still makes the paragraph, so a marked that fixes it makes `mdPrep` redundant and this
says so); a run under prose, under a bold line, with ")" marks, and the failing shape (6 to 10 one list, 11 to 13 another) becoming lists with the right `start`; and, unchanged to the byte, a list at 1, a loose list, sub-bullets, a lazy
line inside an item, a line after a bullet (still joined to it, the CommonMark continuation; the choice is recorded in the
test), an item below a list item or an indented line, items inside a backtick or tilde fence and the line after a fence,
dates at a line's start ("2026. 10. 16.", "16. 10. 2026."), a lone number with no neighbour, numbers mid-sentence, "7.5", a
missing space after the dot, and text with no numbered line. The page part renders the shape in a headless Chromium
(skipped without one): no number left in paragraph text, every `<ol>` indented alike, a fence's numbers intact. Five of the
six fail on the old code. Not checked: a real phone, a reply longer than the headless page holds, non-ASCII text (the rule looks only at the line's start).

### `web/tests/test_single_tilde.py`: new, 5 (Mon Oct 26th 2026)

A reply that wrote "10~19% ... 20~46" in one paragraph showed everything between the two tildes struck out. Cause: the
vendored marked 12.0.2 takes a single "~" for GFM strikethrough too. `noSingleTildeStrike` (shared.js, called once by app.js, the
only place marked is called) overrides marked's `del` tokenizer: a span starting with "~~" is left to marked's own rule, any other
"~" is text. What the checks keep guards a reply that is mangled the other way: a real strike lost, or a tilde in code changed.
Kept: the cause as a canary (marked alone still strikes between two lone tildes; a marked that stops doing so makes the override
redundant and this says so); "10~19% and 20~46" rendering with no `<del>` and both tildes in the text, with "~5 minutes",
"~/path", "a ~ b ~ c", "~a~" and an unclosed "~~" also unstruck; "~~x~~" still `<del>x</del>`, and the same html as marked alone
in a list, a table cell, bold and with bold inside; a "~" inside an inline code span, a backtick fence and a tilde fence
untouched. The page part renders the same reply in a headless Chromium (skipped without one). The page case and the first
assertions fail without the override. The service worker keeps no cache and the assets carry `?v=` from their mtime, so no
version bump is owed. Not checked: a real phone.

### `web/tests/test_new_session.py`: new, 45 (one shape check parametrized 23 ways, Thu Oct 15th 2026); 44 after the scope picker (Sat Oct 24th 2026)

Changed with the scope picker (where the text below describes the old project rows, the exit 3 block with its Copy
button or the New project entry, this note wins): the `sala` fixture also starts `FakeStackshot`
(`web/tests/fake_stackshot.py`) and points the app's token and address files at it, so no test reaches the real stackshot.
Rewritten: the project rows test is now *the scopes, the one box, the role and the suggested name* (scope chips, the
listed rows of the scope, the filter by key, name or title, Enter picking the first row); the exit 3 test now asserts the
queue's not-listed answer is said in words and the ADD-TO-PAGE block, its `<pre>` and the Copy button never appear; the exit 4
words; the second-submit text (*Working…*); the contrast test (a hidden project reached by a query, then the agent refusal,
every text in the new sheet); the markup test (`nsPost("api/spawn", ` and `fetch(url, { method: "POST"`, no ADD-TO-PAGE
and no `ns-copy`, the new ids present). Removed: the New project entry test (the folder and slug fields are gone; the
`+ New project` row and its checks are in `test_new_session_scope.py`) and the exit 3 block-and-Copy test (replaced by the
one above).

The New session form, the one way the page makes a session, through sala's operation queue (`web/README.md`, *New
session*). What a wrong answer costs is a session the owner did not ask for, or one they asked for that never comes: a spawn
sent with another project, role, name or mandate than the form showed; a mandate that reaches sala changed; typed text
that reaches a shell; a second spawn from a double tap; a refusal shown as markup; or the queue's own answer (the lines
to add to the page, the missing page) lost on the way to them. Every check guards one of those. Nothing runs sala or
touches tmux: `sala` is a stand-in script in tmp_path that records its argv and the mandate file's text and answers as
the queue does in the mode the test set; the project pages are files under a temporary pages checkout; api/sessions is
a stub whose list the test extends to make the new session "appear". Server (a TestClient): the options from the pages
(sorted, nested included; a README, a redirect or archive stub, a file outside the page dirs and a name that is no key
left out; the lanes offered (never sdk); the efforts, the caps; a missing checkout named in `error`); the
suggested name from `sala spawn --suggest-name` and a bad key or role refused before sala; 23 bad bodies refused with
400 (a name with a capital, a dash at either end, a space, 49 characters, empty; a key without its dir, outside the
dirs, with a capital, a trailing slash, `..`; a role that is neither; a back agent without a mandate or with a blank
one; an effort, a lane (`sdk`, `api; id`) or a model (`opus; rm -rf /`) off the shape; a non-string; a field the form
does not have; a non-object) or 413 (a 20 KB + 1 mandate), none reaching sala and no mandate file left; a cross-origin
Origin, `null`, text/plain, GET, a 64 KB body and broken JSON refused as every POST is, the same origin accepted; the
argv as one list in its order with the mandate as a file path, the words last and of the agreed shape, a non-ASCII multi-line mandate with quotes, a leading dash, backticks, `$(id)`, `${HOME}` and a tab arriving in the file byte for
byte plus a final newline, 0600, under `state_dir/mandates/`, kept after a queued spawn, the empty folded options and
the empty front mandate not sent, CRLF as LF; exit 3 as `not-listed` with the exact block from the unindented marker
line to the end (the plan's indented copy not it) and sala's keeper line, exit 4 as `no-page`, exit 1 as `refused`
with the ✗ lines, exit 0 without a `queued op` line and a run past the timeout (the process stopped) and a missing
sala as 502, each leaving no mandate file; a second spawn while one runs 409 `busy` and never run; the marker read
(`arg=` lines gathered, `=` inside a value kept, `ops/done/` found, a bad id 400, none 404); the date stamp's ordinals
and the words; old mandate files pruned and other files left. Page (headless Chromium): the row above the Overview
(the markup, a button with the dialog attributes; the new-session section of app.js with no `innerHTML` and no keydown
handler on the mandate; the README's line changed); at 390 px a tap opens a bottom sheet across the viewport with the
focus on its close button, Escape closes it with the focus back on the row, at 320 and 390 px no sideways scroll with
it open, the scrim closes it, at 1280 px a popover under the row and left-aligned with it inside the viewport with the
focus in the filter, the row's second tap closing it; the sheet an entry of the tab's history as the items sheet is
(`test_back_button.py`'s rules): on a phone Back closes it and leaves the drawer open, one more Back closes the drawer,
closed by its own button its entry goes with it, on a desktop one Back closes it, the record listing `drawer` and
`new` in order; the project rows sorted with key and title at 40 px, the lanes with their configured labels, the filter by key or title (case-insensitive), Enter in the filter picking the first page and
submitting nothing, the empty-match line, back asking sala's other name and requiring a mandate, a name the owner edited
kept through a role change and replaced by the suggestion on another project (the four suggest calls in order); the
name checked inline as the backend checks it (six bad shapes, one good) and a model with a shell character disabling
the button; an IME composition committing in the mandate, Enter a new line and Tab a focus move with no tab
character; a submit queuing the spawn (the record's argv and the mandate file's text as typed), *queued* with the op
id, the status kept through a close and reopen, *starting* once the marker says running, *ready* with the session's
link once the name is in the list, the link opening the session and closing the sheet; a stuck marker as *failed*
with its result line; exit 3 as the block in a `<pre>` byte for byte, the Copy button putting it on the clipboard and
saying *Copied*, the keeper sentence, no mandate file left and the form usable again; exit 4 saying who creates the
page and a refusal with `<script>` staying text (no script element); the New project entry showing the folder and the
slug, naming the page key, refusing a bad slug, keeping the button disabled and posting nothing, folding away when a
page is picked; a second submit while one runs (a click, two `requestSubmit`s) sending nothing; WCAG AA (4.5:1 on the
first opaque ground, translucent layers composited) for every text in the sheet with a result, an error and the
folded fields shown, in both themes, and no sideways scroll at 320, 390 and 1280 px. Not checked: a real `sala op
spawn` (never run from a test or by hand for this change: the stand-in answers in sala's shapes, read from lib/op.sh
and lib/spawn.sh), the real pages checkout and pages.py, a physical phone or a CJK IME (DevTools' composition only), the access proxy in front, the production service.

### `web/tests/test_new_session_projects.py`: new, 79 (Sat Oct 24th 2026); 84 after the all scope

Added with the *all* scope: `all` is accepted as the scope of the list query alone (trimmed and lowercased like the
others; the rows of every scope by key, each with its own `scope`, the hidden matches of every scope with a query; `scopes` stays work, home and lab even if stackshot sends `all` in it), and refused as the scope of `post project` and
`post project-list` (400, the error naming work, home and lab only, nothing reaching stackshot); `all;id`, `all,work` and
`ALL!` stay refused for the query (the old case that expected `all` refused now stands for these). Retired projects: with
`fake_stackshot.retired_rows()` (`status: archived` in any case, `retired: true`, one hidden, and one row with no mark) the
marked rows never reach the page, listed or hidden, and the unmarked one still does ("do not invent other filtering");
`clean_projects` keeps rows with another status, `retired: false`, a `null` status or a string "true". Not checked: that stackshot ever sends such a mark.

The server half of the scope picker (`web/src/sala_web/projpick.py` and its routes; `web/README.md`, *New session* and the
API table). What a wrong answer costs is a project, a page or an agent the owner did not ask for, a stackshot call under
another label than `sala-web`, a token or the stackshot address shown to the page, or a page left waiting for an answer that a proxy cut at its request timeout. Every call goes to `web/tests/fake_stackshot.py`, a real HTTP server on 127.0.0.1 that
answers in stackshot's shapes (client.py, server.py) and refuses a `project-agent` that no project or list call of label
`sala-web` has marked; nothing reaches the live stackshot, a page store or a session. List proxy: the scope's rows reduced to
the fields the form uses, a query passed on, a bad scope (a capital, a path, `all` joined to anything) or a query off the shape refused
before stackshot, a stackshot 4xx, 5xx, a bad JSON body or no server answered as 502 in words with no token or address in
it. Token: the file read each call, a missing or empty token file said as such, a bearer header the fake checks, no token in
any response, log line or record. New project: 202 with a job id, the job polled to done with the page's key, a second
start while one runs 409, the stackshot refusals (409 exists, 502 page store, 400, unreachable) kept on the job with their
words, the job kept an hour and 20 at most. Bodies: the unknown field (a `sender` from the page among them) refused, a key
or ref off the shape, a title with a control character refused and one with line breaks collapsed to spaces, a scope outside work, home and lab, a non-object. List again and project-agent: the label always `sala-web`, `front` and `role`
passed on, the mandate one line of at most 600 characters, `pageOwed` and `pageYaml` returned, stackshot's 403 (the name
proves nothing) answered as `not-allowed`. The POST guards (a cross-origin Origin, text/plain, a body over 16 KB) as for
every POST. After a stackshot change: the owed `page_yaml` is entries only, with no `agents:`
header, when the page has an agents map already (the fake answers so; passed on as it is, the note says which); a 409
"being made" answers as `in-progress` (a wait), not `exists`; a mandate with a control character is refused here with 400
before stackshot. Not checked: the live stackshot and page store.

### `web/tests/test_new_session_scope.py`: new, 13 (Sat Oct 24th 2026); 21 after the all chip and names only

Added (headless Chromium, `FakeStackshot`): the fourth chip *all* is last and lists every scope's projects in stackshot's
order, with no `+ New project` row; typing filters them by key, name or title and brings the hidden matches of every scope
below the divider (a note page disabled, not pickable); under *all* a quiet line "pick a scope to make a new project" shows
only when the typed text matches nothing (hidden matches count as matches), Enter with nothing shown picks and makes
nothing, and a concrete scope offers `+ New project` again; a hidden project picked under *all* is listed again with its
own scope (`work`, never `all`) and its agent name takes that scope; the last used scope may be *all* (the page loaded
afresh from `about:blank`, since a navigation to the same address does not reload it) and the default is unchanged (the open
session's scope, a remembered scope that is no chip ignored). Names only: rows and the `+ New project` row show
the sidebar's name (`sessions.project_title`: no `projects/` or `infra/`, no scope prefix; asserted equal to it for every
row, and the visible text of the box and of the line under it never holds a folder); the title is shown beside the name and
left out when it only repeats it; the box still finds a project by its key; under *all* the scope word stands beside a name
only where two known projects share it (a listed and a hidden twin included), not under a single scope. The widths test also
covers *all* with a long name and a twin at 320, 390 and 1280 px (every chip and tag inside the sheet, no sideways scroll).
`test_new_session.py` follows (the chip list and the row text). Not checked: a real phone, the real stackshot's `scope=all`
answer (the fake follows its documented shape).

The page half (headless Chromium, `FakeStackshot` behind the app). The scope switch and the listed rows of each scope;
typing filtering by key, name or title; with a query the hidden matches below the divider *existing pages, not listed*,
a `type: note` row disabled; `+ New project "<typed>"` always last, inert while the box is empty and gone when the key
exists; the name rule for a new project (`<scope>-<slug>-main`, `-helper`). Create: a new project made with the progress
list (*Make the project page*, *Add the agent*, *Start the session*) and the page waiting on the job without a second
send; a hidden project listed again, then agent, then spawn; a listed project whose agent is already listed skipping
`project-agent`; a listed project with no agent confirming it is listed; 409 *exists* (the page shows it under the
divider), 502 page store with a retry that resumes at the failed step, 403 for a name the project does not list (plain words),
a spawn that fails once because sala's record lags and succeeds on retry, stackshot down. The double-submit guard (two
`requestSubmit`s send one chain), phone (390 px bottom sheet) and desktop (1280 px popover) widths with no sideways
scroll, and a long refusal wrapped inside the sheet. Not checked: a proxy's request timeout (the job and the 2 s poll are the answer to it), a real phone, a CJK IME, a real `sala op spawn`.

`web/tests/fake_stackshot.py` is a test helper, not a test file.



### `web/tests/test_new_session_page.py`: new, 6 (the form as a page, Sat Oct 24th 2026)

The form is a full page, not a pop-up. It moved from a popover and a bottom
sheet to the page `/new` in the main area (`web/README.md`, *New session* and *Back*). What a wrong answer costs: a project
description cut short so two projects look alike before one is picked, an ordinary create that needs scrolling so Create or the
Open button is out of sight, a pop-up left behind in the code, a page that breaks the sidebar beside it. Headless Chromium,
`FakeStackshot` behind the app. A title of 120 characters is shown whole (computed `white-space`, `text-overflow`, no line clamp,
`scrollHeight <= clientHeight`, wrapped to more than one line inside its row) at 1280 and 390 px and under *all*; an ordinary
create (scope, project, name, Create, then the steps, *starting* and the Open button) at 1280 x 800 with 18 rows in the scope and
a long description, leave the form's and the document's `scrollHeight` within their `clientHeight` before Create, and Create, the
steps and the Open button inside the viewport at every stage after it (the foot is pinned to the bottom edge once the steps are
on the page, so the fields may scroll under it; a new project's two-line note makes them scroll a little before Create too), the
list scrolling inside its box; a phone has one column (the name under the
list) and the form scrolls, the document does not, with no sideways scroll; the sidebar stays usable (New session is marked, a
session row leaves the page, New session opens it again on `/new`); the source holds no `new-sheet`, `new-scrim`, `nsOpen`,
`nsClose` or `defineLayer("new")`, routes the `#new` view and keeps `placePopover` for the items sheet. Changed with it, in
`test_new_session.py`: the markup test (a link to `/new`, the `new-pane` section, the form), the button test (now the page at
phone and desktop widths, the composer gone, no sideways scroll at 320) and the Back test (renamed
`test_back_returns_from_the_page_and_the_link_opens_it_again`: an entry in push and replace mode, Forward, a reload on `/new`
opens the page, a phone through the drawer, an old `"new"` layer record read as none); `test_new_session_scope.py` reads the form
and pane geometry; `test_back_button.py` (the page is an entry, no layer) and `test_sidebar_hover.py` (the sidebar goes as usual
while the page is up, the page stays). Not checked: a real phone's keyboard, a real stackshot.

### `web/tests/test_new_session_column.py`: new, 9 (one column and the project list's handle, Sat Oct 24th 2026)

The New session page on the board (`web/README.md`, *New session*) is one column with a scrolling project list: the two
columns of an earlier layout became one centered column about 760 px wide, the project list six rows tall with its own scroll, a drag handle
on its corner, and the height it is dragged to kept in the browser (`localStorage` `sala.ns.list-h`). What a wrong answer costs: two
columns back, with the name and Create far from the project picked; a column wider than a reading line or pinned to the left; a
list so tall that Create falls off the screen or so short that projects cannot be told apart; a missing or unreachable handle; a
stray stored value that makes a zero-height list, or a browser that refuses its storage taking the page down. Headless Chromium,
`FakeStackshot` behind the app, 18 rows in the scope. The scope chips' row, the filter box, the list, the role, the name, the
mandate, the folded details and Create share one left edge and width (a list at most 760 px, the same room each side of it in the
pane at 1280, and at 1920), in that order top to bottom; a phone's column fills the width with a gutter of 16 to 24 px and no
sideways scroll; the list is 250 px (six rows) at 1280 and at 390, scrolls inside itself with 16 rows or more so the last row
scrolls fully into its box, keeps its height when scrolled, and has the same height in a scope with few rows; the handle exists
(computed `resize: vertical`, `overflow-y: auto`, `min-height` 130 px) and a real press, move and release on the corner over
DevTools `Input` events makes the list taller, stores the height (within 2 px of the box), stops at three rows when pulled the
other way, and a click on a row stores nothing; the corner point is the list's own (not a row, not under the scrollbar) and the
hint beside the Project label shows on a desktop; a stored height is applied on load, eleven bad values (`abc`, empty, `-300`,
`12.5e2`, `50`, `129`, `0`, `NaN`, `Infinity`, a leading space, `400px`) leave the default, and 5000 is cut to the screen (800 - 120)
with Create still on it; with `Storage.prototype` and `window.localStorage` throwing on every call, the page opens, the list is the
default height, a drag, a pick, a scope chip and a typed name raise no error; an ordinary create at 1280 x 800 (an existing
project picked, a mandate typed) leaves the form, the document and Create inside the screen with no scroll at all; a phone scrolls
to Create, and its foot is not pinned (`position: static`). Not checked: a real phone's touch (a browser that has no resize
handle on touch keeps the six-row list), the handle's look in each browser (Chromium's own grip is checked by eye).

### `tests/lanefallback.sh`: new (Sat Oct 31st 2026)
The automatic lane fallback (docs/lanes.md, *The lane fallback*). Fakes only: the compiled fake claude on
`sala-test-*` panes in a private tmux server (`tmux -L sala-lanefallback-<pid> -f /dev/null`, isolated HOME, locked and removed
on exit), `systemd-run` and `systemctl` stubs, Slack a file, a stub `claude auth status` for the sign-in watch. Covered: the
map (defaults, the sdk and awsplatform names, `none`, a configured map, a dormant or unready fallback gives rc 1 and a plain
reason, one hop each way); the plan (`lane fallback --dry-run` names the dead lane, the fallback, each session, a model change for a session whose model the fallback lacks, the master last, the default and the jobs, and changes no lane row, default, home or model, relaunches
nothing and queues nothing; a lane that is not dormant is refused); the triggers (a lane's refused usage answer through `watch
--signin` and `lane dormant` by hand each queue ONE operation from sala-watch with the fallback's standing words as the words;
`--no-fallback` and `SALA_LANE_FALLBACK_AUTO=off` queue none; with no usable fallback nothing is queued and the one post carries
"not moved automatically: …"); the move end to end through the queue (rows, relaunches by `proc_lane`, that session on opus with its home model kept, the default and its home, the master through the rescue, a session of another lane untouched, ONE
Slack post naming the lane, the fallback, each session and "model-x → opus", no inbox line to sala-watch); stay (`lane active`
moves nothing, the HOME column and the way back, `lane <home> <session>` and `lane default <home>` clear the home rows, moving
back restores no model); jobs (`lane exec` on a dormant lane runs on bedrock with one stderr line; none when the switch is off;
the "no usable fallback" line); a queued move whose fallback went dormant meanwhile ends stuck (exit 4) with no `claude -p`
helper; queue-time refusals (no usable fallback, unknown lane, extra words). Not covered: a real Bedrock launch, a real
`systemd-run` unit, a real Slack post, the live `claude auth status` of a lane with no subscription.

### `tests/monthlycap.sh`: new (Mon Nov 9th 2026)
The monthly usage cap (docs/lanes.md, *The dormant record* and *The lane fallback*). The event is staged: a sanitized 429 fixture
(`tests/fixtures/limit-monthly.jsonl`) is written into the transcripts of two panes on the Team lane, one of them worded and spaced differently. Fakes
only: the compiled fake claude on `sala-test-*` panes in a private tmux server (`tmux -L sala-monthlycap-<pid> -f /dev/null`, isolated HOME, locked and
removed on exit), `systemd-run` and `systemctl` stubs, Slack a file. Covered: the lane goes dormant by signal until the regain time the text names
(the seventh column, read back as an epoch), no other lane touched, ONE operation queued from sala-watch; with the move still queued, repeated ticks post
nothing, queue nothing more and push nothing to the panes of the dormant lane (a success record after the error included); the move end to end
(both panes recorded and relaunched on bedrock, a session already on bedrock and a session of another lane not relaunched, the mid-turn pane cut by an
Escape and then moved, the idle pane sent none, the home record); ONE post for the episode naming the lane, the cap, the day access returns and the
fallback, none more over five further ticks, no "working again" post, a moved pane told at most once; the regain time passing (the record's `until`
set to the past) brings the lane back from the record alone; with `SALA_LANE_FALLBACK_AUTO=off` the one dormant post says when access returns. The
Escape is checked by a negative control: with the cut disabled the same suite fails on the mid-turn pane. `tests/fake-claude.c` gains `FAKE_ESC_IDLE=1`
(an Esc in the composer turns a busy registry row idle). Not covered: a real provider 429, a real Escape in a real CLI's retry loop.

### `tests/lanedormant.sh` and `web/tests/test_lane_dormant.py`: new (Thu Oct 22nd 2026)
The dormant record (docs/lanes.md, *The dormant record*). `lanedormant.sh` (about 100 checks, ~45 s): the record (absent is active, one
row per lane, set once with the first reason and since standing, sdk read as api, a lane id from the table needs nothing, the
day (in the `SALA_TZ` zone) with its ordinal, no temp file, concurrent writers lose nothing, one `lanes.log` line per change); the verbs by hand
(`lane dormant --reason`, `lane active`, `--dry-run` writing nothing byte for byte, the table's dormant line and the note on a
session still on it, the usage line); the refusals (`lane <lane> <session>`, `--all`, `default`, `--rescue`, `spawn --lane`, a
dormant default; spawn's list leaves the lane out; `lane_out` and `lanes_working`); the signals (a login lane signed in without a subscription, signed out, a saved `refused` usage answer — an older one and a 429 are no signal; a login lane signed in on a lower plan than it expects; the `limit-billing.jsonl` fixture on api and sdk panes, since = the stop's first error, an old stop not a signal after `lane active
api`); one post per episode (plain words, the count, "moving them is your call", none while no session is on the
lane, a new episode posts again); the daily look (not before a day, a login lane back by itself with a log line, still wrong stays
dormant, a hand-set lane held, the API lane never back without `lane active api`, no key file or network involved). The web file
(13, headless Chromium for the four page checks): the record read (sdk as api, odd lines skipped), a dormant lane's quota entry
with the plan from the sign-in file (none when it is unreadable), nothing asked and nothing cached, asked again when active, the API card without an Admin API call, a 403 saved as
`errorKind: refused` with the back-off, the form's lanes and a 400 for a dormant one, and the Overview card at 390 px
(the pill as an active card has it (the plan name is the details page's), a "dormant" chip in the head and "No seat since Mon Jan 5th" under it, no bars, an active lane a full card; the
API card with its two pills, no Billing link). The status chip on each card (Fri Oct 23rd 2026; a pill in the lane label's style, lower case): active
green, dormant filled grey, not configured an outline (a lane with no sign-in file, an API lane with no Admin API key), an
expired sign-in still active, the chip left of `Details ›` and the pair kept together at 320 px, the line under a dormant head
the reason as a sentence and the day ("Usage check refused since Tue Jan 6th", "No credit on the API key since …"), and the
server's two "not configured" words held to the page's list. Not checked: the live sign-in output without a subscription, the usage endpoint's status for it, a real Slack post, how the chip looks (no one has seen it in a browser).

### `tests/pset-target.sh`: new, 28 (`SALA_PSET_TARGET`, Fri Oct 16th 2026)

*Changed Sun Nov 22nd 2026 (the master path retired, stage 1, the last section of this file): there is no master leg; the live-master and not-live-master checks below are gone and a session still named `SALA_MASTER` is checked to hear nothing.*

A provision set's session/owner items go to the master; with no master configured (`SALA_MASTER` unset) a
configured `SALA_PSET_TARGET`, a front agent, takes the same text with `[for the user]` on its first line. Two fake claudes
in a private tmux server (what reaches each one's socket is read from `FAKE_SOCK_LOG`), Slack stubbed to a file. Kept:
target live + no master → exactly one message, `[for the user]` first, the master's text and the exact settle command after
it, no Slack post, the items told, never sent twice; the target not live + no master → the Slack post as before and the
items told; target unset + no master → the Slack post, nothing delivered (the regression that the knob changes nothing
unset); a live master → only the master hears, without the `[for the user]` line; a master configured but not live → the item stays
pending with the failure recorded, no post, with the target unset, live or not live alike (the target is never told: a master
briefly down mid-recycle keeps its items). Run against the old `lib/common.sh` 9 checks fail.
Not checked: a target whose pane is live but whose socket refuses the push (exit 4; same branch as not live), the real
`watch` tick that calls `pset_followup`.

### `tests/instantalert.sh`: new, 32 (Thu Oct 22nd 2026)

The instant alert (`lib/hook.sh` `hook notify`, `lib/stuck.sh` `sq_instant`). The stuck watch posts a question only once it has
been up for 90 s (the timer's second tick), so a pane stopped on a permission dialog or AskUserQuestion's menu sits for up to
three minutes before the owner hears of it. Claude Code's Notification hook (`permission_prompt`, raised about 6 s after a dialog
shows with no keystroke; payload checked on a live CLI, 2.1.307) now posts at once. The checks guard what would make that a
second, noisier post instead of an earlier one: the alert goes out with a confirm window of 1000 s set (it must not wait for
it), through the watch's own post path and in the watch's own wording (session, the question read off the pane, the link),
and writes the watch's keys (`hash`, `since`, `posted`, `tries`) so that the watch's tick after it, and the same notification
twice, post nothing; the watch posting first leaves the hook silent; another question is another alert. The types and switches:
`idle_prompt` and an unlisted type, a hook with no `TMUX_PANE` (a `claude -p`, a unit), `SALA_STUCK_INSTANT=off`/`0` and
`SALA_STUCK_POST=off` do nothing; a payload with no type but the permission words is alerted; `SALA_STUCK_INSTANT_TYPES` widens
the list. A screen the watch's reading does not know (an elicitation form) is alerted on the notification's own words, once. A
notify command that fails leaves the question to the watch's retry (posted empty, tries 1, hash kept) and the watch's next tick
posts it. `--dry-run` prints the post and writes, logs and posts nothing; garbage on stdin, an empty payload and a read-only
state directory all exit 0 (a hook must never fail a turn). No token or key value in any post, log, state or attempted post; plain words only. The layout of a fresh pane (the dialog in the upper half, blank rows under it) and AskUserQuestion's blank
row between its question and options are not drawn by the fake claude, so the two `lib/stuck.sh` fixes for them were checked once by hand against a live CLI in a private tmux server. Not checked: the real Notification delivery (the same hand check),
the post to Slack itself (a file stands in).

### `tests/parkedq.sh`: new, 52 (Thu Oct 22nd 2026)

The parked background question (`lib/question.sh`, `lib/question.py`, `lib/permission-host.py`, `hook ask`). A background
`claude -p` run is offered AskUserQuestion only with a permission host, and asked a question it can only hang or guess; the
flow parks it (PreToolUse `defer`: the turn ends with `stop_reason: tool_deferred`, the call stays in the transcript), files the
question and resumes with the owner's answer. The fake claude (`tests/fake-claude-p.py`) behaves as 2.1.307 does in that corner
(it runs the `--settings` hooks with the payload Claude Code sends, defers, resumes by the same `tool_use_id`); the same flow was run once against a live CLI on haiku by hand (park, no answer, wrong answer, `--answer 2`). The checks guard that nothing
is granted unless the answer arrives: the hook is inert without `SALA_DEFER_QUESTIONS=1` (an interactive pane is untouched) or
for a tool not listed; a call is deferred, recorded once in a private record (0700/0600) and filed once, and the hook firing
again for the same call defers again, never files again and never allows; a resume with no answer exits 3 and does not start
claude; an answer that is not an option (or a number past them) exits 4 with the options and leaves the call parked; `--dry-run`
validates and runs nothing. `question run` starts the run with the permission host (`mcp__salahost__approve`, the config naming
`permission-host.py`), the inline hook settings (matcher `AskUserQuestion`, command `… hook ask`), the env and the prompt; the
resume is `--resume <session id>` in the run's folder with no prompt and the run's permission mode passed again. Answers by
label (any case, a leading `Answer:`), by number, by header for two questions, comma-separated for a multi-select, `--free-text`
and `--decline`; the answer seam (empty = still parked, the question id and item in its environment), the sweep (resumes the one
with an answer, leaves the other), a second question after the answer parking again (exit 10, a new id), a finished question
refused. A tool added to `SALA_DEFER_TOOLS` (Bash) parks every call: yes allows that call as asked, no denies with the owner's words,
maybe is refused. The filing seam: the first word of its first stdout line kept as the item, the text on its stdin with the key
masked, the id, label and answer command in its environment, no post beside it; a failing seam leaves the run parked and the
failure logged, and the sweep files it again. The permission host answers `initialize`, `tools/list` and a call with
`behavior: deny`. No token or key value in any post or log, plain words only. Not checked: a live CLI beyond the by-hand run above,
a deferral ignored because the turn made several tool calls (documented, not reproduced), the real board seams (`tests/boardseam.sh` fills them with a fake client).

### `tests/boardseam.sh`: new, 61 (the board seams and the sweep, Thu Oct 22nd 2026)

The parked question's two seams filled with stackshot's shell verbs (`contrib/question-board.py` with `question-board-file.sh` and
`-answer.sh`; `lib/question.sh` `qs_seam`). The client is `tests/fake-stackshot-client.py`, which refuses what the real `post
question` and server refuse (over 5 lines or 8,000 characters, an ask over 240 characters or with `;` / ` · ` in the Decide part,
options not 2 to 6 or not exactly one recommended, a label over 40 characters), so a script that would be refused by the board is
refused here. The checks guard that a parked question reaches the owner and that only the owner's decision resumes it: the default wiring
(no client → the post path, as before; a client at `SALA_STACKSHOT_CLIENT`, at the default checkout path, or named in the config
file as a plain assignment → the board scripts; an explicit seam wins; `off` disables); the filing call (project and its override,
subject, request id = question id, sender = the label, the exact ask, one `--option` per option, the recommended one, the text on
stdin); a second filing reaching the client with the same request id and sender and getting the same item; the option mapping
(a `(Recommended)` label, a Bash call as Yes / No, two questions, a multi-select, a label with `=` or over 40 characters → no
buttons); the board's limits met by the script (a 9,000-character question cut with the pointer line, eight questions, `;` and
` · ` and `done:` in the question, the ask within 240 and the subject within 80); the answer seam (a decision by label and by the owner's words, two questions, a Bash yes; a comment, no answer, an empty one, a decision that is no option, free text, an unreachable
client and an item-less question all leave it parked, the reason logged); a client refusal (the run still parks, `filed` stays
empty, the sweep files it again to the same item); a key in a question masked before the client sees it. A question the board will not take is never left unannounced: the count of failed filings (the hook's try first), no post at the
first two, one at the third naming the reason, the question and the answer command, never a second while the sweep keeps trying, the
count cleared when the board comes back; `SALA_QUESTION_FILE_TRIES=1` and a timeout (exit 124) worded as no answer in time. The
sweep in the watch tick (`watch --questions` with stub `systemd-run` and `systemctl`): no questions directory or only finished ones
launch nothing and call no client; an open question with a decision launches `sala-auto-qsweep` once (RuntimeMaxSec) and the run
resumes; the next ticks inside the interval, a sweep still running and `SALA_QUESTION_SWEEP_EVERY=0` launch nothing; a launch
that cannot start does not fail the tick. Not checked: the real board
(no real item is filed and no real answer read), a decision click by the owner, the real `systemd-run` unit.

### `tests/laterlist.sh`: new, 28 (the later-relaunch list's limit, Thu Oct 22nd 2026)

A pane the recycle set aside (the deferred list) because background shells hold it is never relaunched while they run, and an endless wait loop (`until grep … sleep 3`) can keep it there for hours. `watch` tells such a pane again an hour after it was set aside and posts once at a limit. The checks guard that this never moves a pane
and never goes silent or noisy: a clock made of the row's own `since` and `told_at` fields (no test waits an hour); nothing told
or posted under an hour, the row's counters at zero and the pane not relaunched; told again at an hour (the waiting flag raised
and marked told, the recycle's line pushed to the idle session's socket, since a session held by shells runs no tool call for the
hook to speak through), not twice in one hour, a second and a third time an hour apart, never a fourth, and not early (30 min
after a tell); one post past `SALA_LATER_LIMIT` that names the pane, claude's version, sala's revision, how long and the command
the Stop hook's record lists (a `--token=` value in that command line masked), never a second one; the limit tunable from the
environment; the pane still there and on the list after the post (nothing relaunched, nothing given up); a row written before the
change (six fields, empty set id) read and rewritten with the set id's place kept as `-`; the shells ending: `watch` relaunches
the pane and the row and the waiting flag are gone with it. Not checked: the post's wording beyond its facts, a session that
really obeys the tell (the fake claude only logs the push), the real hook speaking through a tool call.

### `tests/bedrocklane.sh`: new, 67 (the bedrock lane's launch, Fri Oct 23rd 2026)

The bedrock lane (`lib/common.sh` "lanes" and `lane_check`, `lib/lane.sh`): Claude on Amazon Bedrock through the AWS profile
`example-bedrock`, launchable like the api lane. Before this, `lane_check bedrock` refused it as not set up and
`lane_env_names` / `lane_env_prefix` knew nothing of it. What is guarded is the profile and the launch line, by the rule above.
**The profile**: `lane_check` looks for the `[example-bedrock]` header line only (a commented header, a longer profile name and
the bare word do not count; trailing blanks and a CR do), and no dummy value of the credentials file appears in any output;
each missing thing (the file, the header, an unreadable `--mcp-config` file, the claude launcher, a malformed prefix, region or
model id) is refused in a plain sentence naming it. **The administrator profile** is refused whatever the credentials file holds
(a config naming it, any name containing `admin` in any case), and the refusal does not repeat the name: a cheap test, since a
wrong profile would put an AWS administrator key behind every pane on the lane. **The launch line**: the seven variables are
compared with the brief byte for byte, each is settable in config, run by a shell the line hands the process all seven and the
test's own shell keeps none, `--mcp-config` is the api lane's own (once, only with the file), and no credential value and no
`$(cat)` is on it. **End to end** (the fake claude logs its environment; the AWS key's presence only): `sala lane bedrock`
recorded and relaunched, `proc_lane` reads bedrock, the pane's shell never held the variables, no settings file was written, the
other pane is untouched, the dummy values are in none of the output, scrollback, logs or argv; a recycle and a spawn keep the
lane, a switch back to subscription-1 clears the variables, and with the header gone the switch and the spawn are refused before anything
is recorded. **The status** is derived (active while `lane_check` passes, a config override winning) and shows in `--list`,
`--json` and the table. Existing suites changed with it: `lanes.sh`, `rescue.sh` and `lanefields.sh` asserted "not set up" (they
now assert the missing profile), and `lanefields.sh` the region (now the suite's fixture region). The fake claude gained `FAKE_BEDROCK_LOG`.
Not checked: the model ids against Bedrock itself (the Sonnet and Haiku 5.5 global ids are by pattern, see `config.example`), a real
AWS credential chain, the sala-web web page of a bedrock pane (its own `proc_lane` mirror reads such a pane as subscription-1).

**The 1-hour prompt cache (Thu Oct 29th 2026): +5, 89 in all.** Claude Code writes the 5-minute
prompt cache on Bedrock unless `ENABLE_PROMPT_CACHING_1H_BEDROCK=1` is set, so a long-lived pane that wakes after five idle minutes
rewrites its whole context. `lane_env_prefix bedrock` now ends with the switch, for a pane's launch line only: `lane_job_env` (`lane env`,
`lane exec`, `job_env_args`) asks for `lane_env_prefix <lane> job` and does not get it, since a one-shot `claude -p` never reuses a
cache entry and the 1-hour write costs more. Guarded, with the fake claude's new `FAKE_CACHE_LOG`: the pane's line (and
`lane_env_names`, the dry run) carries it; a spawn, a lane move and a recycle's `resume_cmd` start claude with it; the `job` form, `lane env`,
`lane exec` and `job_env_args` do not, and neither do subscription-1, subscription-2, api, aws-platform or a pane moved back to subscription-1. A loss here costs money,
not a session, and is silent (nothing fails), which is why the checks stay.

**The same switch for the API-billed lanes (Thu Oct 29th 2026: the aws-platform lane ran every call
on the 5-minute cache).** Claude Code 2.1.312 decides the cache lifetime in one function: the 1 hour on its own only for
a Claude subscription, else 5 minutes unless `ENABLE_PROMPT_CACHING_1H` is set (any provider) or, for the bedrock provider only,
`ENABLE_PROMPT_CACHING_1H_BEDROCK`. aws-platform's provider is `anthropicAws` (`CLAUDE_CODE_USE_ANTHROPIC_AWS`), so the _BEDROCK
variant would do nothing there: `lane_env_prefix` now ends the aws-platform and api lines with `ENABLE_PROMPT_CACHING_1H=1`, again for
a pane's line only (the `job` form leaves it off). the two subscription lanes get the 1 hour themselves; sdk's pane runs no
`claude` line. The fake claude's `FAKE_CACHE_LOG` line is now `<uuid> cache1h=<plain> cache1h_bedrock=<bedrock>`.
`aws-platform-lane.sh` +7 (names, prefix and its config overrides carry the switch; run by a shell the process gets it once and not the
_BEDROCK one; the `job` form, `lane env`, `lane exec` and `job_env_args` do not; the pane's claude has it after a lane move, a recycle
and a spawn, and not after the move back to subscription-1), `lanes.sh` +9 (the same for api: names, prefix, a shell, the `job` form, subscription-1 / subscription-2 / sdk
without; an api pane's claude has it after the move, a recycle and the sweep, a subscription-2 pane not), `bedrocklane.sh` and `lanefields.sh` only
re-aimed (the bedrock pane has the _BEDROCK switch and not the plain one; sdk and api name the same variables bar the api pane's switch).
Not checked: that the CLI really writes the 1-hour entry (that is the CLI's own code, read from its strings), or the bill.

### `tests/aws-platform-lane.sh`: new, 100 (the aws-platform lane, Fri Oct 23rd 2026); 108 since the rename

The aws-platform lane (`lib/common.sh` "lanes" and `lane_check`, `lib/lane.sh`): the Claude API signed with
the AWS profile `example-bedrock` (SigV4), beside the bedrock lane, modelled on
`tests/bedrocklane.sh`. What is guarded is the workspace id, the profile and the launch line. **The workspace id** is not known
yet, so the lane must refuse while the knob is empty and say which knob: `lane_check` is asked with a good profile and an empty
id, then with ten malformed ids (`abc`, `wrkspc_`, a hyphen, upper case, a space, a semicolon, a `$(…)`, a dot, a prefix, a
leading blank), the refusal never repeating the value; `wrkspc_01EXAMPLE_def` is accepted. **The profile and the rest** are the
bedrock suite's checks again for this lane (header line only, a comment or a longer name does not count, an unreadable
`--mcp-config`, no launcher, a malformed region or model id, an administrator profile refused without repeating its name). **The
launch line** is compared with the brief byte for byte and runs through a shell: `env -u CLAUDE_CODE_USE_BEDROCK -u
CLAUDE_CODE_USE_FOUNDRY -u ANTHROPIC_AWS_API_KEY`, then profile, `CLAUDE_CODE_USE_ANTHROPIC_AWS=1`, workspace, region and the
three plain API model ids; the line never sets the Bedrock or Foundry flag, and a shell that holds all three passes none of
them on, counted. **End to end**: the fake claude logs its environment (`FAKE_AWSP_LOG`, new): recorded and relaunched through
the direct sweep with exactly the lane's variables, `proc_lane` reads aws-platform, the pane's shell never held them, no
settings file, no credential value anywhere; a recycle and a spawn keep it, a switch back to subscription-1 clears it; **a pane whose shell
holds the Bedrock flag, the Foundry flag and a workspace key** (made with the tmux session's `-e`) comes back on the lane with
none of the three in its claude. `proc_lane` is also read from real processes' environments (bedrock before aws-platform, only
the exact value 1, an SDK entrypoint before both, a key beside the flag does not make it api). Existing suites changed with it:
`lanefields.sh` (five lanes, the aws-platform fields, its refusal), `lanedormant.sh` (the picker lists), `rescue.sh` and
`lanes.sh` (one assertion each). Web (`web/tests/`): `test_sessions.py` reads both AWS lanes in sala-web's own `proc_lane`
(bedrock first, an SDK entrypoint before both), `test_lane_dormant.py` and `test_new_session.py` the New session form's lane
list (bedrock and aws-platform offered; a dormant one hidden), `test_lane_details.py` the aws-platform record and its page. Not
checked, because nothing here can reach AWS: the real endpoint, the SigV4 signing, whether
the provider accepts the pinned Sonnet 5.5 and Haiku 5.5 ids (by pattern; the installed CLI's own built-ins for this
provider are Sonnet 4.6 and Haiku 4.5; see `config.example`), the workspace id's real shape beyond the doc's example, a real
credential chain.

Renamed Mon Oct 26th 2026 (the lane name `awsplatform` read badly): the file was
`tests/awsplatformlane.sh`, the lane `awsplatform`. +8 checks in a closing section, "the old name": the old word typed to
`sala lane` still records and relaunches the lane (as aws-platform, with a note on stderr), a `lanes.tsv` row written before the
rename revives the pane on the lane and is rewritten by the next write, and `sala lane --migrate` leaves the file as new. The
`proc_lane` loop waits for the process's environment instead of a fixed 0.3 s (a fixed wait could lose that race on a busy machine). The rename's
own guard is `tests/lane-rename.sh`, below; the rename of the two login lanes is `tests/lane-subscription-codes.sh`.

### `tests/lane-rename.sh`: new, 83 (awsplatform → aws-platform, Mon Oct 26th 2026)

The lane's name is data in sala's files and a token in sala's code, and a pane already runs on the lane with the old word recorded in
the live state, so the old word has to keep working while the new one is written. **Hyphen safety**, spot by spot: a shell variable
name cannot hold a hyphen, so `lane_varid` (hyphen dropped, upper case) names the config variables, and the checks read a lane's fields,
the problems message and the lane's directory name through it (`SALA_LANE_AWSPLATFORM_*` keep their names, so an operator's config keeps
working); a `case` arm, an awk field, a JSON value, `env -u` words and a function name are each exercised with the hyphenated word.
**The old word as input**: `lane_norm`, `lane_known`, `lane_canonical`, `lane_default` and `lane_effective` read it as aws-platform; a
typed `sala lane`, `sala op lane`, `sala spawn --lane` take it and record the new word. **Records written before**: a `lanes.tsv` row,
the `lane-default` line, a `lane-state.tsv` dormant record keyed by the old word, `salamander-limit.json` panes and the registry's
lane read as the new word; writers rewrite the rows they carry along and write nothing when nothing changed. **`proc_lane` and
`lane_out`** print the new name for `CLAUDE_CODE_USE_ANTHROPIC_AWS=1`. **`sala lane --migrate`** (`--dry-run` first): the dry run
changes nothing; the real run rewrites `lanes.tsv`, `lane-default`, `lane-state.tsv` and the registry with one backup each
(`<file>.pre-aws-platform-<stamp>`), keeps the mode, appends one `migrate` line to `lanes.log` and leaves its history as it was; a
second run says "nothing to migrate" and writes nothing. `sessions.py` helpers (`norm_lane`, `table_fields`, `relane`). Not checked:
the live state (the migration ran only in temporary homes), a real pane relaunch (the fake claude), stackshot's own reading.

### `tests/lane-subscription-codes.sh`: new, 69 (the login lanes become subscription-1 and subscription-2, Sun Nov 1st 2026)

The two login lanes are `subscription-1` and `subscription-2`; the first one's display name lives in one
setting (the lane table's `label` field, `SALA_LANE_SUBSCRIPTION1_LABEL`, default `Subscription 1`) and everything sala shows reads it. The older lane
words stay read as aliases, as `awsplatform` did, and no stored file is migrated. **Names**: `lane_norm`, `lane_known`, `lane_canonical`,
`lane_state_id` and `lane_field` take both words; the lane lists name the new codes only; `lane_varid` gives `SUBSCRIPTION1` and the
config written before (`SALA_LANE_MAX_*`, `SALA_LANE_TEAM_*`) still counts. **Older words read as new codes** in `lanes.tsv`,
`lane-default`, `lane-state.tsv`, `lane-home.tsv`, `SALA_LANE_FALLBACK`, a typed word (`sala lane default team`, `sala op`, `sala spawn
--lane`), the registry (`sessions.py`) and the Python helpers (`lanewords.py`, `unitjob.py`). **New writes** record the new codes, and
a dormant row written under the old word is replaced, never paired with a new one. **A read rewrites nothing**: files that say `max`,
`team` or `awsplatform` are byte-identical after every reader has run. **Display name**: `lane_label` and its Python twin give the default label
for the code or the older word, and the setting changes it everywhere at once.
**`sala lane names [--json] [--write]`**: the text form, the exact JSON shape stackshot reads, the override showing in it.
**`lane-names.json`** in the state folder: written by `--write` and by a `sala watch` tick that finds it missing, the config newer or the code newer (a second tick with nothing
changed leaves inode and mtime alone; touching the config makes the next tick rewrite it; a config touch that changed no name is checked once), atomically (no temporary
file left) and only when the content differs. **`lane_label` (Python)**: parsed once per process while the file is unchanged, again when it changes; with no file the
fixed defaults answer and no command runs. **laneok keys**: an old-word key and its new code's key merge to the larger (newer) success, in either order. **Grep check**: no user-visible older lane word for
our lanes in `lib/`, `bin/` and `web/src`, outside comments, the lane table's own definitions and an allow-list of vendor plan
names. The existing suites that named the old codes (lanes, lanefields, lanefallback, lanedormant, limitwatch, rescue, signin,
sdklane, spawn, op, units, retire and the rest) now use the new codes; the old-word fixtures stay in `lane-rename.sh` and here. Not
checked: the live state (isolated home throughout), a real pane relaunch (the fake claude), the docs' wording (the map keeps docs out of the suites), stackshot's own reading of the new file.

### `web/tests/test_lane_rename.py`: new, 10 (awsplatform → aws-platform, Mon Oct 26th 2026)

sala-web's side of the rename: it reads sala's files written before (lane-state.tsv keyed by the old word, lanes.log, lanes.tsv,
lane-default, the registry's lane, the saved sightings in `spend-lanes.json`) and counts them for the new lane, so a month's spend
figure does not lose the messages recorded under the old name; the lane table and the details route answer the old word as the new
lane; a spawn payload from a form loaded before takes it and a wrong word is still refused; `LANE_LABEL` quotes its hyphenated key,
the CSS keeps `.lane-awsplatform` beside `.lane-aws-platform`, and `laneNorm` is run in node; a saved link `#lane=awsplatform`
opens the lane's page in the browser. Not checked: how the pill looks on a screen.

### `web/tests/test_sidebar_header.py`: new, 4 (Sat Oct 24th 2026)

The sidebar's header read as a loose "sala" text alone; it now reads "salamander : <name>" with the sala icon
(the one used for the favicon and the installed app). The sidebar's top header is now the installed app's icon (`icon-192.png`, an
`<img>` with `alt=""` and width and height 20, so nothing shifts while it loads) and the words on one line. Held: the markup (the
`<img>` and the exact text; the page `<title>`, the update banner and the manifest still "sala"; the icon file is served), and in
headless Chromium the header pinned open at 1280 px, peeking at 1280 px (the narrowest case: 280 px less the 52 px the header leaves
for the toggle, fixed over it, and 8 px on the right), and the drawer at 390 px: the icon loaded and 20 x 20, the text exactly
"salamander : <name>" with one line top for its text, icon and text on one row, nothing cut (the line and the header do not
overflow, the page does not scroll sideways), both inside the sidebar, the words clear of the drawer's close button and of the
toggle, and at least 6 px to spare for a wider font. The words are 14px and the wide header's right padding 8px for
the peeking case, which had 3 px to spare at 15px. `test_name.py` now expects the new header text. Not checked: a phone, the
page's webfont (the headless run has the fallback font; the 6 px of spare room is the allowance for the difference), a
screen reader reading the header (the icon is decorative).

### `web/tests/test_sidebar_fixed_head.py`: new, 6 (Sat Oct 24th 2026)

The toggle and the "salamander" header are one fixed block at the top left, so the hover view is nearly the pinned view.
Headless Chromium at 1280 px, real mouse events. Held, closed vs peeking vs pinned, in the dark theme, in the light theme and with a session open: the
toggle's, the header's, the icon's and the words' boxes equal within 0.5 px; the header's text "salamander : <name>" the same in
all three (the "sala" once seen pinned is not drawn by anything now); both `position: fixed`, the toggle the element at its own centre;
the toggle's tooltip "Show sidebar" / "Hide sidebar" and `aria-expanded`; the title bar's first content clear of the block and not
covered in closed and peek (it is the element at its own point, left of it at 280 or more), a peek not moving the page, a pinned
sidebar still docking (the bar at 280, content right of it) and the bar's content at the same x closed and docked; the peek's panel
equal to the pinned one (box, background, border, the New session, Overview, list and "Show all sessions" rows, scroll, padding) with
a shadow only on the peek; the header transparent; the pointer on the header's words peeks nothing, on the toggle it does; the block
following the title bar down by the update banner's height and back; a phone at 390 px: toggle in the title bar, header in the
drawer, neither fixed, the words on one line before the close button, no room kept for the block. `test_header_fold.py` and `test_board_items_ui.py` follow too: the title bar now keeps 296 px at its left for the fixed block while the sidebar is not docked and the toggle is no longer in the bar's row, so the width that has the room the old 762 px had is 996 px (996 - 296 - 16 = 684 = 762 - 32 - the old in-bar toggle's 46). `test_sidebar_hover.py` follows
(the toggle does not move when docked; the bar's children exclude the fixed toggle; the stylesheet check looks for the fixed block).
Not checked: how it looks next to other apps' sidebars, the page's webfont (the block's reserved width has
31 px to spare on the fallback font), a window between 761 and about 900 px with a long session name (the header folds as before,
with 296 px kept on the left), a real touch screen wider than 760 px, the shadow's looks.

### `web/tests/test_sidebar_hover.py`: new, 10 (the sidebar on a wide screen, Fri Oct 23rd 2026)

On a wide window the sidebar is over the page and closed on every load (it starts closed, the left edge or the title
bar's button slides it in, moving away hides it, a click on the button keeps it open for that page only, nothing kept).
Headless Chromium at 1280 px with real DevTools mouse events. Held: it starts closed and takes no room (`#main` at the left
edge, the sidebar `position: fixed`, the old in-sidebar hide button gone); the pointer on the 8 px strip along the left edge
slides it in (`body.side-peek`, the page does not move) and leaving closes it, a pointer on the sidebar itself keeps it; the
button does the same, stays above the sidebar in its header with the brand clear of it, and the way from the button down into the
rows does not shut it; a click pins it (`side-pin`, `aria-expanded`), the pointer may leave, the next click closes it at
once though the pointer is on the button, and a reload starts closed; **no pref is read or written**: a `sideHidden: true`
left in `prefs.json` opens nothing and is not in the page's `state.prefs`, the page makes no PUT to `api/prefs` through all of
the above (every request recorded), the file is byte for byte as it was, the endpoint no longer serves the key and refuses a
PUT of it (an old page's write is refused, not kept) and drops a leftover one on the next write, and no source file of the page
mentions `sideHidden`, `side-hidden` or `side-hide`; the sidebar stays while the New session form is up and goes when it closes; a
phone keeps its drawer (no edge strip, the pointer does nothing, a tap opens `side-open`); the stylesheet's wide rules and
the keyboard's `:has(:focus-visible)` are present. Existing suites changed with it: `test_back_button.py` (`tap` brings the
sidebar in by the pointer before a tap on a row), `test_header_fold.py` and `test_board_items_ui.py` (the wide header is the
whole window now: the defect's width is 762 px, not 1000), `test_composer_fit.py` (the composer at the left edge, the sidebar
fixed), `test_new_session.py` (the button opens the sidebar before the New session popover), `test_prefs.py` (the default
without the key). Not checked: how it feels (the 250 ms before it leaves, the 8 px strip, the 0.18 s slide), a touch screen
wider than 760 px (a tap fires the mouse events, so it should peek and pin; nothing here tapped), a real keyboard's Tab into
the closed sidebar.

#### `web/tests/test_sidebar_hover.py`, follow-up: a pinned sidebar docks (Fri Oct 23rd 2026)

A sidebar open by hover may sit over the title bar; one toggled on by clicking the icon should not. The file is now 15 tests. A PEEK (pointer on the left strip or the button) still slides over the page, title
bar included: the page does not move, the button stays above it. A CLICK pins and DOCKS it: the sidebar is `position: static`
beside the page, `#main`, `#top`, the overview and the composer start at 280 px and end at the window's right edge, the title bar's
children are all right of 280, the button is in the title bar and is the element at its own centre, nothing scrolls sideways, the
edge strip is gone, and the pointer going to the left edge, onto the sidebar and away changes nothing; the next click closes it at
once (no slide-out over the title bar: the page is back at 0, `position: fixed`, closed, and it stays closed); hover then click: the
sidebar's left edge is sampled on every frame through the click and a second of rest and is 0 in every sample (never off the edge,
never sliding), then `side-pin` alone; docked, the chat view's composer and title bar span 280 to 1280; a reload starts closed.
`test_a_click_pins…` became `test_a_click_docks_it_beside_the_page…` (the second click now hits the button where the docked layout
put it), `test_no_pref_is_read_or_written` follows the button the same way. Not checked: how the dock feels (the page jumps right
by 280 px at once, no animation, by choice: a peek that becomes a pin does not move the sidebar itself), a window resized across 760
px while docked (the existing media-query handler clears both states), a touch screen wider than 760 px.
The toggle no longer sits in the title bar: it is fixed at the top left and does not move when the sidebar docks (see `test_sidebar_fixed_head.py`).

### `web/tests/test_lane_cards_nowrap.py`: new, 48 (Fri Oct 23rd 2026)

The lane cards' lines no longer break: at about 1400 px, narrow cards in a row made labels such as "Current session"
wrap, a reset time get cut and a card's chip and "Details ›" fall to a second line. A card is now at least 400 px (two
to a row on a wide screen, one column at 760 px and below), the head never wraps (the pills, chip and link keep their size; the plan name and the
"as of" time, the two that can give way, are cut with an ellipsis), the quota rows' label column is 156 px in every row (the bars
start at the same place) and the label does not wrap. the Overview card's head drops the plan name; the details page keeps it (`opts.plan`). Headless Chromium, geometry only: at 390, 760, 1024, 1280, 1400,
1600 and 1920 px, no label, reset time, percent, chip or link wraps (every client rect of its text nodes on one line), none is
clipped (scrollWidth), none leaves its card, the head's children share one row and stay inside it, a bar is at least 40 px, the page
does not scroll sideways; on the Overview cards as drawn (four limits, the widest reset texts "Resets Wed 12:00 PM" and "Resets Sat Jan
10 12:00 PM"), on cards drawn from extreme answers served through a stub of fetch (a stale answer's "as of", a saved answer with a
failed check, a lane with no sign-in, a dormant lane with a hand-set reason, a spend card with an estimate and the widest figures,
and a dormant API card), and on the details page of subscription-1, subscription-2 and api; two to a row at 1024 and wider, one column at 760 and below;
the plan name is on no Overview card and is on the details page (active and dormant). The same checks fail on the old stylesheet
(5 widths of the Overview, the extremes, the API details page at 390). The dormant line's reason (node, the page's own functions
cut out of sessions.js): a trailing "(who, day)" goes once ("Quota paused (Sam, Mon Jan 5th)" reads "Quota paused"), a
fixed reason code still maps, a parenthesis inside the sentence stays, only the last of two goes, an empty or
parenthesis-only reason reads as no reason; the card says "Quota paused since Mon Jan 5th" and "Usage check refused
since Sun Jan 4th". Existing suites changed with it: `test_credit.py` (no plan beside the pills; two cards to a row at 1280),
`test_lane_dormant.py` (the head is the pill; the text no longer has the plan), `test_lane_details.py` (the plan on the details
page). Not checked: how it looks at a width between the tested ones, a label longer than any the server sends today (it would be
cut with no ellipsis in the label column), a phone, a stale or failed answer from the usage endpoint.

Follow-up (Tue Oct 27th 2026): the label column was 150 px and the date form moved with the day ("now + 8 days" read "Sat Jan 10 12:00 PM"
one week and "Wed Jan 14 12:00 PM" the next, 151.8 px, cut), so tests failed whenever the day changed the form. The widest date form
is pinned: a fixed reset (Wed May 30th 2035, 10:44 AM in the test's zone) drawn as "Resets Wed May 30 10:44 AM" (161.3 px at 12 px in DejaVu Sans, the
widest part of each measured on its own), asserted to be on the page. The column is 164 px, the row's gaps 8 px and its bar least 32 px
(a 312 px card holds the row: 164 + 67 for "100% used" + 16 + 35), the phone layout keeps its 12 px gap.

### `web/tests/test_lane_chip_baseline.py`: new, 20 (Fri Oct 23rd 2026)

On the Overview, 'Active' and 'Dormant' and 'Details' did not line up. The chip's words were 12px and "Details ›" 13px with different line boxes, so the two sat on different baselines
whenever the loaded font's metrics rounded apart. They were first made the same size (13px); the chip is now a pill in the lane
label's own style (12px, its words lower case, no dot) and is held to the label's size, weight and family, with the link (13px, 18px
line height) and the label on the chip's baseline within 0.5 px. Headless Chromium, geometry only: at 390,
760, 1024, 1280 and 1600 px, the baseline of each text is the bottom of a zero-size inline-block set in its line (the words are
wrapped for the measurement and put back at once; a range's top plus the canvas ascent was tried and rejected, since Blink rounds the
ascent and it read the old, differing sizes as aligned). Asserted for each chip state, on the page's own cards: active, dormant
(filled) and not configured (outline) on the cards drawn from the extreme answers of `test_lane_cards_nowrap.py` (a stale "as of", the
widest figures, a spend card), the invisible stand-in before the first answer (fetches that never answer, so the placeholder cards), and
the lane details page of subscription-1 and api, where the card's own "Details ›" is removed and the chip must sit on the pill's baseline. Per
head: chip and link have the same weight and family, and the chip the label's size; their baselines agree within 0.5 px; the pill's too; the head's children
share one row and the head is at most 24 px high; a head's baseline sits at the same distance from its top in every state (no state
shifts the head). The pending chip is `visibility: hidden`. Fails on the 12px-against-13px stylesheet of the first version. Not checked: a font other
than the page's webfont (a phone's fallback font differs; the equal size and line height hold the two together
whichever it is, but only the test runner's font was measured), a phone, how the pill's smaller 12px word sits against the 13px pair
beyond the 0.5 px measured.

### `web/tests/test_spend.py` and `web/tests/test_spend_cards.py`: new, 43 and 31 (Sat Oct 24th 2026)

The Overview's cards for the `aws-platform` lane and the `bedrock` lane: the month's spend as an ESTIMATE AT
LIST PRICES, with the models and the sessions on the lane and each one's share. No AWS usage or cost API exists, so the figure is our
own count: `message.usage` of the Claude Code transcripts times the list price of the model (`sala_web/spend.py`, the rates copied from
the vendor's price list), per session and lane, over the UTC calendar month. `GET /api/spend`, cached like the quota and credit answers
(`swr.py`), incremental per transcript file. Every figure is worded "Estimate at list prices"; a lane that cannot be counted says so on
the card.

`test_spend.py` (43, no browser; transcripts, `lanes.log` and the registry are built in a temporary folder, and the amounts are worked
out by hand): model ids normalised (Bedrock-style `anthropic.claude-…-v1:0`, a region prefix, a date suffix, `[1m]`); the price of each
token kind with the two cache tiers apart (Opus 1M of each kind is $37.20; a Sonnet reply of 1000/2000/3000/4000/500 is $0.0244); an old
row with only `cache_creation_input_tokens` is five-minute; a streamed reply that appears on several lines is counted once at the
largest of each field ($0.0192 + $0.0244 = $0.0436); a copied reply in a subagent or fork counts once; subagent transcripts count for
their session; the UTC month boundary (a reply at 23:59:59.999 on Sep 30th is out, one at 00:00:00.000 on Oct 1st is in, and at 23:30 UTC on Oct 31st the
month is still October, which is already Nov 1st in a zone east of UTC) and the rollover that restarts the cache; a model with no price is listed with its replies, never a silent $0; only the sessions that were on an AWS lane
are read at all and files older than the month are skipped; nothing but numbers, model ids and session ids or names is kept or returned
(a planted text in a message is in neither the cache nor the answer). Lane attribution: a message belongs to the lane the session was on
when it was written, from sala's `lanes.log` (the first change's old lane, a `default` change read as the default of that time, a rename
across its old and new name, `(default)` as a placeholder); a session with no record is on its current lane for all its messages; a live
process on an AWS lane is the truth for a session sala never recorded (and is remembered, so the figures survive its end); a session on
subscription-1 is never remembered; a session named in the record whose transcript is not found is said, not dropped. The incremental scan: a second
count reads only the appended bytes, a line still being written is read when whole, a replaced or shrunk file is read again from the
start, a broken cache is ignored. Unreadable records give a plain sentence and missing ones are just empty. The endpoint: pending until
the first count, then served; a restart serves the saved answer at once; it never raises and says what it could not count; a failed
refresh keeps the last figures with the error; a dormant lane is one line; `configured` comes from `sala lane --json`, unknown when the
table cannot be read; counted every five minutes, a failure tried again after one.

`test_spend_cards.py` (10 state tests and 21 width tests, headless Chromium): a lane with spend shows the month as `$x.xx`, the line
"Estimate at list prices since <day>", a model row and a session row each with their amount and share, a live session linked to its page
and one not running muted; a configured lane with no usage is Active with $0.00; the Overview lists the top five and says "and 2 more ›"
to the details page, which lists all; the `lane/aws-platform` details page draws the card and its own sessions table; a lane not set up
says "Not set up on this machine." with the "Not configured" chip; a dormant lane is a head and one line; unpriced models and sessions
whose transcript was not found are said in plain words; a count that cannot be made says so on the card and recovers on the next ask;
before the first count the card is quiet (the same lines, blank, at the height of an answered card, so nothing below it moves); a
failed request keeps the figures and says so. Widths 390, 760, 1024, 1280, 1400, 1600 and 1920 px, on the Overview and on each lane's
details page: no label, amount, share or link wraps or is cut, a long session name (47 characters) gives way with an ellipsis on one
line and no row is wider than its card, the other cards still hold. The width check fails when a session name is allowed to wrap
(tried at 390 px).

Existing suites changed with it, all because the Overview now has five cards and the details page of the two AWS lanes a spend card:
`test_credit.py` (placeholders and answered cards counted without the spend cards; five cards), `test_lane_cards_nowrap.py` (7 chips
on the extreme answers, 5 cards on the drawn ones), `test_lane_chip_baseline.py` (7 heads; the pending stub also holds back
`api/spend`), `test_lane_details.py` (the Details link on all five cards; the not-set-up AWS lanes show the spend card's "Not set up on
this machine." instead of "No usage check is made for this lane."; two tests renamed), `test_new_session.py` (the scope label is
"Bedrock" now). `conftest.py` gained an autouse fixture that points the sala command setting at a missing path, so no test runs the installed sala.

Not checked: the model strings of a Bedrock or aws-platform reply as served (the id normalisation follows the documented shapes), the AWS bill against the estimate, the fast-mode and web-search surcharges
(not priced), the lag between a lane being recorded and the session being relaunched on it (the replies of that gap are counted on the
earlier lane), the first scan of a very large set of transcripts, and the lane status `sala lane --json` gives in production.

### `web/tests/test_foryou.py` and `web/tests/test_foryou_ui.py`: new, 40 and 19 (Sat Oct 24th 2026)

*The page side of this entry was removed Thu Nov 5th 2026 with the item count button (the entry at the end of this file). The server side stays.*

stackshot's For you list at the top of the items sheet, with Seen and Watch | Mute (`web/README.md`, *For you*;
`docs/stackshot-contracts.md`, interface 22). Neither of the rule's losses applies to a read-only list with two small writes, so the
checks kept guard what a wrong answer costs: a row the user never sees or cannot get rid of, a flag set on the wrong item or on none,
a refusal shown as a success (or a harmless 404 shown as a failure), a trace or the token on the page, a value that reaches stackshot unchecked, a layout that jumps or
overflows on a phone. Server (`test_foryou.py`, stackshot a fake on 127.0.0.1, `fake_stackshot.py`; conftest points the token and
URL at missing files otherwise): the row's fields and what is dropped (no number, a bool for a number, nothing to say, a `url` that is
not http(s), an `item` that is not `<word>#<number>`, text cut, only a real `true` urgent), the list parse (order kept, bad rows
dropped, only `{board#N: watch|mute}` flags, the 200-row cap, an answer that is not the list refused), the two confirmations read
loosely (no `rows` in a seen answer, no `flags` in a watch answer, gaps filled from what was asked), every value that goes out
(entry number or `all`, `board#N` or its number, the three states, no extra fields, the sender always `sala-web`), a plain sentence
for each stackshot status (403, 404, 400, 401, unreachable, no token, a multi-line or long message not passed on), the list at once
and then filled, one read a minute however many pages ask, a failed read keeping the last list with a plain error and clearing it on
the next good read, no token and an unreachable server dialling nothing, Seen for one entry and for all changing the cached list at
once without another read, a seen call before any read, a bad seen or watch never reaching stackshot, every refusal of stackshot a
plain sentence that changes nothing, the flag for the item by `board%23N` and by the bare number, a watch answer without flags
merged into the ones we had, the origin, content-type and size guards on both POSTs, and the token and address in no response and no
file. Page (`test_foryou_ui.py`, headless Chromium, the real app against the fake, sessions, overview and board items stubbed): the
section first in the sheet with a row per entry (what, item, project, when with the time in the `SALA_TZ` zone on hover, Open to the item's page in a
new tab, Seen, the urgent word and edge, Watch | Mute only for an entry with an item, watching pressed by default), the session's own
items still below it, the dot on the chip with the count in its label, the empty line the same height as the loading line (the
sheet does not move when the answer lands), Seen taking one row only after stackshot answered and the focus going to the section's
title, Mark all seen, a slow answer disabling the button so a second tap sends nothing, Watch / Mute setting the flag at stackshot
(the same state again sending nothing), the muted line with Unmute (`default`), flags set elsewhere showing on their rows and a
muted item with no row still listed, a failed read in plain words with the session's items still there, a refusal of Seen or of
Watch | Mute in plain words with the row still there and the next good action clearing it, the chip not moving when the dot comes
and goes, the section at 390, 760, 1024, 1280, 1400, 1600 and 1920 px (nothing wider than the sheet, no button cut, no sideways
scroll, the sheet inside the screen, touch-sized buttons on a phone, every control named), and AA contrast of the buttons, the tag
and the text in both themes with the pressed button told apart by weight. A Seen for an entry stackshot no longer lists (404:
a double tap, or seen on another page) takes the row away with no error, on the server and on the page. Not checked: a real stackshot
answer to any of the three calls (the shapes are taken from the description of stackshot's calls, and the fake is the only
stand-in; nothing here called a live stackshot), the refusal text of stackshot's 403 on another machine, and a Seen racing a background read that started before it (the
list can show the seen row again until the next read, at most a minute).

### `web/tests/test_foryou_hidden.py`: new, 2; `web/tests/test_foryou_ui.py`: changed (Sun Oct 25th 2026)

*The page side of this entry was removed Thu Nov 5th 2026 with the item count button (the entry at the end of this file). The server side stays.*

The "for you" section is hidden on the page until its design is settled. The page hides the section behind one flag, `FOR_YOU_HIDDEN` in `app.js` (true): `renderForYou` draws
nothing, `loadForYou` reads nothing, the chip has no `fy-new` dot and its label drops "N new for you" (the rest of it stays), and the
sheet starts with the session's own items. `loadForYou`, `api/for-you`, `foryou.py` and `test_foryou.py` are untouched. What a wrong
result costs: the hidden section back on the page, a gap or a stray header where it was, or a dot that says something waits
that cannot be opened. Checked (`test_foryou_hidden.py`, headless Chromium, the real app against stackshot's fake holding four
entries that would otherwise show): the sheet has no `.fy` section and no "For you" text, its first child is an item row, the three
items are as before, the chip class is `bchip strong` with no dot and its label is exactly "3 open board items, 1 waiting on you,
1 waiting on others: open the list", a redraw of the sheet and the chip brings nothing back, the page never reads `api/for-you` and the
fake sees no call to stackshot's for-you routes, and the server route still answers with the entries (so unhiding is one flag).
`test_foryou_ui.py` is kept whole: each test flips the flag on the loaded page (`unhide`) and reads the list, so the feature stays
tested. Not checked: the flag's value in a build other than this one (the production page is the file as served), and the sidebar and
overview, which never showed For you.

### `web/tests/test_lane_status_pill.py`: new, 6 (Sat Oct 24th 2026)

On the Overview, 'Active' and 'Dormant' are a label like the lane labels (active green,
dormant gray), and every label of this type is all lowercase ('bedrock', 'aws platform'). The status chip is now a pill of the label's own class family (`sp-pill lane-chip lane-chip-<state>`, no dot),
and `LANE_LABEL` says "bedrock" and "aws-platform". Headless Chromium, the seven cards drawn from the extreme answers of
`test_lane_cards_nowrap.py` (all three states, the bedrock and aws-platform lanes), at 1280 and 390 px, light and dark: the chip has the
label's classes and draws like it (size, weight, family, height, radius, border width and style), every label and chip is lower case
("active", "dormant", "not configured"; "bedrock" and "aws-platform" among the labels), active is green with a tinted fill, dormant a
grey with a tinted fill, not configured a grey with no fill and a 1px border, each holds 4.5:1 against its fill over what is under it,
the head is one row (at most 24 px) with the chip left of "Details ›". A bedrock details page at both widths shows the lower-case
pill in its title and the chip in its usage card, and the tab title is "Lane bedrock". Other tests changed with the words: the
chip texts, the pill lists (`.sp-pill:not(.lane-chip)`), the New session form's lane options, the dot checks (no dot any more).
Not checked: a phone, a font other than the page's webfont. (The details page's Status box and title, left
capitalised here, were lowered in the next entry.)

### `web/tests/test_lane_details_lowercase.py`: new, 6 tests (7 cases), and words changed in `test_lane_details.py` (Sun Oct 25th 2026)

The 'Details' link keeps the plain text colour, not the colour of the lane
label. A lane's details page names the lane with the labels' words (`LANE_LABEL`), not the lane table's own label, and says its
Status in lower case. Headless Chromium: a bedrock page is titled `bedrock` + `bedrock lane` (tab and header `Lane bedrock`) with
`not configured`; an aws-platform page `aws-platform lane` (no "Claude Platform on AWS" in the title) and the tab `Lane aws-platform`;
subscription-1 `active` and subscription-2 `dormant`; the Details links' aria labels name the lower-case lane; on all seven Overview cards, in the light
and the dark theme, the link's computed colour is the card's plain text colour, not the lane label's, with no underline at rest; the
stylesheet still holds the hover underline and the focus ring. `test_lane_details.py` assertions moved to the new words
(the lower-case lane names, `active`, `dormant`, `not configured`). Not checked: the hover and focus states drawn (the
rules are checked as text), the sentence "Not available just now" (not a status word, left as it is).

### `web/tests/test_hosts.py`: 8 → 5 (Sun Oct 25th 2026)

An earlier hostname of the app was retired; the current address serves the same page and terminal.
The 301 from an old hostname to the canonical one, the old-hosts and canonical-host settings and the checks
that went with them (the redirect's path, query, HEAD and port cases, the manifest and worker, `/tty/` left alone, an open tab's
calls served, the settings parsed from the environment) are gone with the code. What stays guards the one thing the removal could
break: the app has no host list, so the retired name must behave like any unknown host. A navigation on it (and on an unknown host
and on sala) is served 200 with no `Location`, the manifest, worker and config alike; a PUT or POST with an Origin matching its Host
is accepted on any host, and one whose Origin names another host (the live name for the retired one and back, a stranger, `null`) is
refused with 403; the sala host serves the API, static files, an upload and the SSE stream; the index's `/?arg=` redirect to ttyd is
the same on every host; the two settings, set in the environment, change nothing. Not checked: the proxy's routing of the retired name
(the ingress is not in this repo).

### Not in this repo: the `briefing-units` provision step (Sat Oct 24th 2026)

The step that installs `contrib/briefing/systemd/` into `~/.config/systemd/user/` lives in a separate provisioning repo,
so its tests live there too (a throwaway HOME with a fake salamander checkout and a fake `systemctl`). Nothing is added to
`tests/briefing.sh` for it. It covers the lean-pair rule (installed only when missing, a
differing copy reported `manual` and never overwritten, the old summary timer not forced on again), a missing checkout
(`skipped`), and check mode changing nothing. Not checked there: a live `systemctl --user`.

### `web/tests/test_overview_cards_order.py`: new, 8 (Sun Oct 25th 2026); `test_spend_cards.py` 31 → 32, `test_lane_cards_nowrap.py` follows

Active cards come first, three cards fit in one row, and the aws platform card is shorter, with no by-model list or sessions. The Overview's
cards are sorted by the state the card's own chip says: active, then dormant, then not configured, each group in the order the
cards are drawn (subscription-1, subscription-2, api, aws-platform, bedrock); a card is at least 312 px wide (it was 400 px, two to a row) with a
smaller padding and label column; the aws platform card on the Overview no longer draws By model, Sessions or "and K more"
(bedrock's keeps them, and the aws platform details page keeps both). Headless Chromium, the real app over fake sign-in files.
Held: with subscription-1 and api dormant and aws-platform not set up the order is subscription-2, bedrock, subscription-1, api, aws-platform; with every lane active
the order is the old one; a lane that turns dormant (the record changes, the page refreshes) drops to the end of the cards; the grid
has three tracks and three cards in the first row at 1920, 1400 and 1024 px, two at 760 and one at 390, no sideways scroll, and a
card no wider than 360 px at three columns. In `test_spend_cards.py`: the aws platform Overview card has no lists, no "more" link and
the words "By model" and "Sessions" are not in its text, while the bedrock card still has both lists; the aws platform details
page keeps its two models and its sessions (a new test); at each width the long-lists measurement runs on a bedrock card (the
same long data is given to both lanes) and the details page of each lane still lists seven sessions. `test_lane_cards_nowrap.py`
expects three cards in the first row from 1024 px (it expected two), two at 760 px and one below. Not checked: how the three
columns look to a person, bedrock's Overview card losing its lists too (at first only aws platform's did).

### `web/tests/test_lane_details_head.py`: new, 8 tests (12 cases); `test_lane_details.py` and `test_lane_details_lowercase.py` follow (Sun Oct 25th 2026)

A lane's details page has no whole card for the status. The Status
section and its card are gone; the status is the Overview card's own pill (`laneChip`) in the page head, right after the lane's name
and before "N live sessions", and a dormant or not-configured lane has its note as one plain line under the head. Record and Usage
share a row on a wide screen. Headless Chromium over the stand-in sala of `test_lane_details.py`, at 1280 and 390 px. Held: no
`#ld-status` or "Status" heading in the page or its code, and none on a live page; the head's order is label, name, pill, count, the
pill next to the name and centred on it, the head wrapping neither the pill away from the name nor the page sideways; the pill has
the card chip's classes and computes the same size, weight, family, height, radius, border, colour and fill as the chip in the usage
card of the same page, for active (green), dormant (grey with a tint) and not configured (grey outline, no fill); the line is under
the head and above the sections, plain (no border, no fill, 13 px), the exact words for dormant and not configured, empty and taking
no room for an active lane; an unreadable record leaves no pill and keeps "Not available just now" as the line; an unknown lane has
no pill and "sala does not know this lane."; Record and Usage in one row at 1280 px (also on the api, bedrock and aws-platform pages,
which keep their spend cards) and one above the other at 390 px; no sideways scroll at either. In `test_lane_details.py` and
`test_lane_details_lowercase.py` the Status-box assertions became pill and line assertions (`chip`, `line`). Not checked: how it
looks, a phone, the order Record-then-Usage (kept from before) against Usage-then-Record.

### `web/tests/test_spend_cards.py`: 32 → 33 (bedrock too, Sun Oct 25th 2026)

The bedrock card on the Overview drops By model and Sessions, as the aws platform card did, and both
AWS cards also drop "No sessions have used this lane yet." (`SPEND_BRIEF_LANES` in `sessions.js`, `spendCard`; a lane with no usage
is the figure, its estimate and the "updated" foot). Each lane's details page keeps the lists and the line. The quiet card before
the first count follows: a brief card's blank sentence line is gone, so the answered card is no shorter than its placeholder
(`test_credit.py`'s cold-restart no-shift check holds). In `test_spend_cards.py`: the bedrock Overview card is asserted as aws
platform's was (figure and estimate, no lists, no "more" link, "By model" and "Sessions" not in its text); a new test has the
bedrock details page keep its model and its session; the zero-usage test now expects no sentence on either Overview card and the
sentence on each lane's details page; the top-five test became "the Overview lists no sessions and the details page lists all
seven" (the Overview's "and K more ›" has no lane that draws it now; `SPEND_TOP` stays for a lane left out of the brief list);
the width test asserts no lists on either Overview card (the details-page width test already lists seven sessions for each lane).
Not checked: how the two shorter cards look next to each other on a screen.

### `web/tests/test_code_wrap.py`: new, 2 cases (Sun Oct 25th 2026)

A code block that scrolled sideways was hard to read: it now shows wrapped, while the copy button copies it without the wrap's line breaks. A fenced code block in the chat now wraps (`white-space: pre-wrap`, `overflow-wrap: anywhere`, CSS
only; `.md pre` in `style.css`). The test renders four blocks (a 300-character token, a long URL, a long curl line, three short
lines) at a desktop and a 390px phone width: each fits its box (`scrollWidth <= clientWidth`, no page scroll), the long ones take
several screen lines, the short block keeps exactly its three, the copy button stays inside the block, its click hands the
clipboard the raw source with no newline added, and a hand selection of the block gives the same text. The copy-text half guards
what a user pastes (a wrap that leaked into the copied text would break a pasted command). `test_code_copy.py` (the long block is
now a taller block, not a scrolling one-liner) and `test_chat_overflow.py` (a code block no longer scrolls sideways) follow.
Not checked: how the wrapped blocks look on a phone.

### `web/tests/test_lane_details_head.py`: 8 → 9 tests (Sun Oct 25th 2026)

The Usage card on a lane's details page no longer draws the status chip in its own head (the
duplicate noted); the page head's pill beside the lane's name (`laneHead`) is the one. The details page asks for
the card with `page: true` (`quotaCard`, `creditCard`, `spendCard`, `dormantCard`), so `headEnd` returns nothing: no chip, no "Details ›"
(the page used to remove the link afterwards and leave an empty `.q-head-end` behind) and no empty stand-in; the API card's Billing link
now takes the auto margin itself. The Overview's cards are untouched. New test (1280 and 390 px, lanes subscription-1, subscription-2 dormant, api, bedrock
and aws-platform not configured): the page head has exactly one `.lane-chip`, the card has none, no `.q-head-end`, no `.q-details` and no
empty child in its head, its lane label pills stay, the page does not scroll sideways, and the Overview's cards (5 or more) each still
have exactly one chip and one "Details ›"; a dormant lane keeps its one line under the head and an unreadable record keeps its line with
no pill. Existing tests changed: `test_lane_details.py` (the card's chips are `[]`, no head end, no empty head child, one pill in the page
head, on subscription-1, api, dormant and both not-configured lanes), `test_lane_details_head.py` (the pill is compared with the lane label's box,
not the card's), `test_lane_status_pill.py` and `test_spend_cards.py` (their "details card is ready" waits no longer wait for the card's
chip). Not checked: how the shorter head looks on a screen.

### `tests/stackshotshape.sh`: new, 12 (Mon Oct 26th 2026); 14 with contract 12 (the same day) and `web/tests/test_roles_cmd.py`: new, 3

Contract 12's guard (`docs/stackshot-contracts.md`; contract-version 12 since the aws-platform rename, which adds two checks: a writer records aws-platform for either spelling, and the new word is one of the lanes sala lists): stackshot reads sala's `lanes.tsv`, `lane-default` and `salamander-limit.json` directly,
so a change to a row format or a key breaks its `lane` done check and its limit reading with no error on either side. Kept: each file
written by sala's own writer (`lane_write`, `lane_set_default`, `lane_rename`, `lane_drop`; the real `watch --limit` against two fake
panes and a weekly-limit record) and read back by a copy of stackshot's reading rule: `<session>\t<lane>` rows, two fields, sorted,
a lane sala knows; the default alone on the first line; a session with no row on the default, with no default on `subscription-1`; a rename moving
the row, a retire dropping it; `panes` keyed by transcript uuid with `s`, `lane`, `lim` (a plain and a per-model one), `since` and `reset`
as integers; a gone pane dropped. Dropped (not written): `lane-signin.state` (`tests/signin.sh` has sala's own side), the posts' wording,
the other lanes' rows (the format does not differ). Not checked: stackshot itself reading the files (its `tests/check_scenario.py`); the
reader here is a copy of its rule and drifts if stackshot's changes. `test_roles_cmd.py`: sala-web's roles command default (unset
`SALA_STACKSHOT_DIR` is `~/stackshot`, a set one is used, the roles-command setting wins) and the empty case (no command, a plain `rolesError`,
nothing run). Existing: `tests/autorecycle.sh` lost its puller catch-up section (the step is gone) and keeps the provision sets'.

### `tests/holders.sh`: new, 43 (Mon Oct 26th 2026)

The failure mode: a subagent starts a background wait loop (`until ! pgrep -f "bash tests/run.sh"; do sleep 5; done` with
`run_in_background`) that matches itself, so it never ends, and it is in no task list of the main session (a task stop says "No task
found"); the pane's relaunch is held for as long as the loop runs. Two parts, both against a stand-in for a claude (a bash with a
registry row) and real child processes; no tmux server, no claude binary.

Kept (naming, `lib/holders.py scan`, `holders_*` in `lib/common.sh`, `lib/ready.sh`): the scan lists a Bash-tool shell in the CLI's
own form (snapshot prefix, `eval '<command>'`, a quote inside the command kept) with pid, age, the task id its stdout file names
(`tasks/<id>.output`) and the subagent whose transcript received that id; a plugin's MCP server child is left out (the same rule as
`work_children`); the caller's own chain (the Bash call running `sala ready`) is never listed; the cut to 120 characters, the `--max`
tail, a `token=value` masked; the empty pane, a pid that is no pane and a garbage argument all print `0`. `sala ready` prints the
holder block first and its old line after; with nothing under the pane it prints the one old line. The relaunch notice carries the
same list (and is the old line when there is no pid, or nothing under the pane); a registry `shell` state and a child-pid skip name
the holders and keep the head that `transient_skip` matches.

Kept (the hook, `hook subagent-stop`): the subagent's shell stopped by process group, a shell without a group of its own stopped with
its child, a line in the log with task, pid, group and command; the main thread's shell (listed as running too), a process outside
the claude's tree (its task id also in the transcript), and a shell the transcript does not name left alone; a subagent that has not
handed back (it may be waiting for its command), a command text that does not match the process, `SALA_SUBAGENT_CLEANUP=off`, a hook
under no registered claude, and seven garbage inputs: nothing stopped, exit 0, nothing on stdout.

Added (descendants, 4 more, Mon Oct 26th 2026): the hook stops what the shell started, not only the shell. A leftover shell whose loop runs
`setsid sleep` (a process group and a session of its own), a plain `sleep`, a subshell's `setsid sleep` grandchild and a `sleep` that
ignores SIGTERM: the shell and all six descendants are gone (the last by SIGKILL after the 0.3 s wait, its log line says so), an unrelated
`sleep` and the main thread's shell under the same stand-in claude, and the claude itself, are still running, and the log has the shell's
line with the descendant count and one `stopped task …, descendant pid N of <shell>` line each. The test fails on the code before this
change (the setsid sleeps survive). Not checked: a pid reused between the process listing and SIGKILL (the start-time check is a few lines
of `/proc/<pid>/stat`; no way to force a reuse here). (An orphan whose parent had died before the hook read the table was "not found, by
design" here; the next paragraph finds it by its output file.)

Added (outside the tree, 4 more, Mon Oct 26th 2026; found by a pane test): a `setsid sleep` started in a subshell
that exited has init (or a subreaper) for its parent, so it is in no parent-link walk, but its fd 1 and 2 still name the task's output
file. The hook now also stops every process of the same user whose fd 1 or 2 is that very file (full path), whatever its parent, group or
session, after the shell and its tree, SIGTERM, 0.3 s, SIGKILL for what still runs. A leftover shell starts five orphaned sleeps
(checked not to be below the stand-in): one on the task's file, one on the task's file that ignores SIGTERM, one on another task's file in the same
scratch directory, one on the same task id in another scratch directory, one on `/dev/null`. The first two are gone (the second by SIGKILL, its
log line says so); the other three and the claude are still running; the shell's log line has the descendant count and the outside count
(`N descendant(s), 2 outside its tree`) and one `outside the shell's tree pid P` line each for the two. The test fails on the code before this
change (both sleeps survive). Existing assertion changed: the shell's log line in the descendants case now ends `, 0 outside its tree: `. Not
checked: a process that left the tree and redirected its output elsewhere (not found, by design), and one owned by another user (skipped).

Dropped (not written): the wording of the lead and tail lines beyond one line each (cosmetics); the macOS path (no `/proc`: the hook
logs it and stops nothing, the scan lists processes without task ids); the watch's re-tell push (`relaunch_text` is the same call,
checked on its own); a Monitor or other non-shell task started by a subagent (not stopped by design). Timing: the scan reads /proc (no `ps`, Linux; one `ps` elsewhere) and
about 100 ms on an idle machine; the test's bound is 5 s because the suites run in parallel. Existing test changed: `tests/busyhooks.sh`
compares the mixed MCP-and-plain-child reason by its head and the named pid now, not the whole sentence.

### `web/tests/test_header_fold.py` 5 → 6 cases, `web/tests/test_board_items_ui.py` follows (Mon Oct 26th 2026)

'Thinking and tool calls' was sometimes inside the ⋯ menu and sometimes in the session header; it is now in the ⋯ menu at
all times. The `.top-toggle` is no longer in the header's fold: its markup is in `#top-tools`, `layoutHeader` never moves it, `FOLD` is
`[reload, meta, tabs]` and the ⋯ button always shows (`app.js`, `index.html`). Kept in `test_header_fold.py`, at ten widths with a 60-character
and a short name: the name whole while anything else is in the bar, every pill whole, what left the bar is in the menu and nothing else in the
fold order, a wider header never folds more, no sideways scroll, the menu opening inside the page with Escape and an outside click closing it,
the tabs, Reload and the toggle working from the menu, the pref kept over a reload. Changed: the toggle is asserted in the menu and never in the
bar at every width (and not visible while the menu is closed); the ⋯ button is asserted visible at every width instead of "exactly while
something is folded"; the menu check also requires the toggle to be in view when it opens; the fold counts are out of three, not four (long
name: 3 at 996 and 320 px, fewer at 1600; short name at 320 px: 3). The short-name widths moved because the header has the toggle's room back:
without the chip nothing folds at 996 px (it was Reload and the toggle) and Reload folds first at 900 px; with the chip (43 px) Reload folds at
996 px. Those numbers are the same strength as before (partial fold with the badges and tabs whole), at the width where it now happens.
`test_board_items_ui.py`: its header probe measures the fold set without the toggle, `FOLD` as parsed from `app.js` has three entries, the
long name folds three. New test (short name, 1600, 996 and 390 px): the toggle is in the menu and not in the bar, the button shows, the bar's
other items stay inline at 1600; opened, the toggle is a 32 px row inside the menu; a click flips it with the menu staying open; Space on the
focused box flips it back; the pref `showTools` is saved. Not checked: a phone (touch targets are the same row as before: 32 px high, the
whole label tappable), and how the menu with its toggle row first looks on a desktop.

### `web/tests/test_board_items_waiting.py` 4 → 6, `test_board_items_ui.py` follows (Mon Oct 26th 2026)

*The page side of this entry was removed Thu Nov 5th 2026 with the item count button (the entry at the end of this file). The server side stays.*

The open items view used to list on hold first and then waiting; it now shows 'needs your call' first. The sheet (`renderSheet` in `app.js`) shows Needs your call (waiting on the user, not held), In progress, Waiting
on others (the old Waiting) and On hold, each with a header and its count and an empty one left out; "Can no longer end" is untouched
and sits between In progress and Waiting on others. The data is the same (`held`, `wait`, `mover`, `waiting`, `expected_by`): no change
in `board.py` or the API. A wrong answer here is a decision hidden under another header, or a parked item listed as needing the user's call.
Kept: every row's text, tags and wait line, the red and quiet counts, the chip's label, the AA contrast of the wait lines, the
older stackshot falling back to `held` (now under On hold). Changed: the sheet test is the four-group order on the nine-item fixture
(one on the user, two in progress, one failed, three waiting by expected-by, two on hold with the dated one first and the undated last)
and its group list; the solo-quiet case and the older-stackshot case follow with the new headers; `test_board_items_ui.py`'s sheet
check expects Needs your call / In progress / On hold for the three-item fixture; `test_foryou_hidden.py`'s "the list starts with no empty
slot" now means the first group header, not the first item. New: a held item is only ever under On hold (held
and also marked waiting on the user; a `hold` wait that is not `held`), Needs your call keeping only the unheld one, counts in the headers,
no empty group drawn; and a session with only held items has only the On hold group. Not checked: how the extra headers read on
a phone (the sheet is 80 % of the screen at most and scrolls inside itself, as before).

### `tests/permissions.sh`: new, 72 (Mon Oct 26th 2026)

Auto-approve comes first; asking a person is the fallback. The PermissionRequest hook (`salamander hook permission-request`,
`lib/permissions.py`, `docs/permission-hook.md`) approves a permission prompt at once and leaves the dialog alone for the cases in its
table. A wrong answer here is either a prompt that should have been the owner's approved without them (a settings file, CLAUDE.md, the
a hook, a credential, a question) or a harmless prompt left to wait for them. The suite feeds payloads in the CLI's shape to the
real verb and checks stdout and the exit status each time, in an isolated HOME; no tmux, no claude.
Kept: approved with exactly the one allow line, parsed as JSON: Bash `ls`, Read, Edit of an ordinary repo file, a relative path under the
cwd, WebFetch, an MCP tool, acceptEdits mode; not approved by mistake the other way: an Edit whose content names CLAUDE.md (only the target
counts), an Agent prompt that names a settings file, the words "tokenizer" and "hook" in a command, a Grep for "token", a Python call `_steps.key(1)` (a `.key(` is code, not a key file), `x.key.bak`, a `.aws` inside a
hostname. Left (empty stdout, exit 0, the log line naming the reason): AskUserQuestion, ExitPlanMode, a tool named like one that asks,
Edit and Write of `~/.claude/settings.json` (absolute and `~`), a repo's `.claude/settings.local.json`, `~/.claude.json`, CLAUDE.md,
`.mcp.json`, a hooks directory, `sed -i` on settings, `>> CLAUDE.md`, managed settings, `cd ~/.claude && cat
settings.json`, `..` traversal into settings (an absolute path, a path relative to the payload's cwd, and a command), `$HOME` and quotes
inside a path, an MCP input naming settings, a symlink to settings (realpath), an Edit of a hook script that the settings wire (and an Edit
of one that is not wired, and a Read of the wired one, are approved), `cat ~/.ssh/id_ed25519`, `.aws`, `.gnupg`, an API token file, `.env`,
`.env.local`, a token json, a `.pem`, a `.key` (read and in a command, also before a closing paren or a space and paren, `.pem` before a paren, `.p12`), a stackshot token file, an MCP input naming `~/.ssh`; plan mode; garbage, a JSON
list and empty stdin; a payload with no (or a non-string) tool_name; `SALA_PERMISSION_APPROVE=off|0|no|false|OFF`. The switch unset or `on`
approves again. The log: one line per decision (the count equals the runs, empty and garbage input included), time, allowed or left, tool,
reason, the session's first 8 characters, agent (payload `agent_type`, else `SALA_SESSION_ID`), the input cut to 80 characters; a bearer
value and a `token=` value never reach it; a newline in the input stays on one line; past 512 KB it is cut to its last 2000 lines with
the new line kept. A terminal run says what the verb reads and exits 2, as the other hook verbs do.
Not checked: Claude Code actually honouring the allow line (docs/stuck-question-recovery.md, finding 1, shows the payload; the answer
shape is the documented one) and the hook wired into a real settings.json (a provisioning step, not this repo's). The table is a
net for the prompts that mean something to a person, not a sandbox: a path built by a shell trick (a variable, a glob, a computed
string) is not seen, and the suite does not claim otherwise.

### `web/tests/test_side_grouping.py` new, 11

A quick (side) session in the sidebar and the overview, grouped by its side record: a fork under its origin's current group (and, with the origin gone, the project the record kept; a fork of a fork up the chain), a discuss session under its item's project, no role, the `side` marker on its entry; no record, an origin on no page, no origin, no project, a loop of forks and a junk file all stay Unregistered; a session stackshot knows keeps its own project and role; the overview rows group the same way; both endpoints read the record from `SALA_WEB_SALA_STATE`. Not checked: a real fork (the records here are written by the test in the format of `lib/spawn.sh` `side_record`).

### `tests/help-snapshot.sh`, `tests/skills-flags.sh` and `tests/help-gates.sh`: new, 1 + 1 + 21 (Tue Oct 27th 2026)

The help-text gates (tokenless gates): a sala release must not ship with out-of-date help
or skills text. Outside the rule's letter on purpose ("no tests for wording"): these are not tests of what the help says but
gates that hold when it changes, and `help-gates.sh` tests the gates, each on a deliberate drift. (Sat Nov 7th 2026: the
model check that once stood beside them, a pull request job calling a model on a CLI-touching diff, is removed with its
script, its tests and its CI job; no check on a pull request calls a model or signs in to AWS.)
- `help-snapshot.sh` (check 1) is one check: `sala --help` and the usage of each verb that has a safe help call (`PROBES` in the
  file), run in a clean environment, against the committed `tests/help-snapshot.txt`. Drift fails with the unified diff and
  `bash tests/help-snapshot.sh --update`. The verbs with no help path of their own are listed in the snapshot, not failed.
- `skills-flags.sh` (check 2) is one check: every `sala <verb> --flag` the files of the directory `SKILLS_DIR` names, inside backticks or a code
  block, exists in the regenerated help (`.github/scripts/skills-flags.py`); a flag the help has and no skill names only
  WARNs. `SKILLS_DIR` only; no other location is searched. No skills directory (`SKILLS_DIR` unset or not a directory, as on a CI runner): a skip, exit 0.
- `help-gates.sh` checks the gates: (1) a copy of `bin/` and `lib/` in another directory passes (paths normalised, two runs
  equal), a top-level help line edited fails with the diff and the fix line, `--update` into a throwaway snapshot makes it pass,
  a verb's own usage edited (restore) is caught in its section, a missing root fails; (2) fixture skills: a good mention
  passes, an unmentioned flag only WARNs, a stale flag and a removed verb FAIL with `file:line`, prose, pipes and quoted words
  are not read, no skills directory SKIPs (`SKILLS_DIR` set to a missing directory, unset, and unset with a plugin copy under
  `~/.claude/plugins/synced` that stays unread), `SKILLS_DIR` is the one directory read, and the real regenerated help rejects a stale `sala lane` flag and accepts real ones.

### `tests/flags.sh` (new, Wed Oct 28th 2026)

The recycle flag and the job: a flag clears when every live pane it waits for has relaunched since its time (registry `startedAt`), not
when the worker that relaunched it was its own. Checked: the rule on a fake-pane table (before / same second / after, no `startedAt`,
the master, retired vs gone-but-mapped, a flag with no live panes); a pane skipped by two recycles clearing both (two ✅, two hook
calls, 🔄 for the newest only); a flag raised at 30/40 reading 0/40 with one job; scoped flags; the hook against a strict fake of
`client.py recycled` (one call per cleared flag, flag_at = started, partial clear with the given-up panes); the reconcile of old sets
(dry run, quiet past 48 h, never a flag with a live pane that has not relaunched); the gather gate on a fake clock; the rest; then a
real private tmux for the registry read, a routine recycle that skips a pane relaunched 10 min ago and relaunches it after its rest,
two recycles with one busy pane, a lane flag, and `watch` gathering requests. `tests/sets.sh`'s hook assertions changed from one call
per pane to one call per cleared flag. Not checked: the real stackshot client (the strict fake stands in), a large live fleet.

### `tests/barepane.sh`: new, 25 (the bare-pane heal, Wed Oct 28th 2026)

When a claude process dies, its tmux pane stays up as a bare shell and nothing
revives it, because revive runs only on a reboot, a CLI update or recycle and the deferred list, and watch's own "no claude
in the master pane" check covered the master alone. `lib/barepane.sh` (called by `watch`)
revives any mapped pane that stays at a shell with no claude. The checks guard that this never starts a second writer on a
conversation or acts in the middle of another operation, and that a mass death is healed in steps. No master is configured, a
private tmux socket, an isolated HOME and the compiled fake claude; every kill is one pid whose exe is the fake and whose
environment names the suite's HOME (`killfake`, `cleanup`). Checked: panes with a claude and a first tick over bare panes
revive nothing and post nothing; after the grace the bare panes are revived with `revive --only` (the fake's start log: one
resume each, on the pane's own conversation), the longest-bare first and at most `SALA_BARE_MAX` per tick (the capped one is
named in the log and revived on the next tick, the others not touched again), one post per tick that names the panes; left
alone however long they stay bare: a session the registry marks retired, a side session with its `side done` marker, a shell
running a command, a session in `SALA_NO_RELAUNCH`; a held recycle lock revives nothing and the clocks start over (no revive
on the first tick after it); a pane whose resume dies is tried `SALA_BARE_TRIES` times, one "could not revive" post, then left;
`SALA_BARE_REVIVE=off` revives nothing and the heal resumes once it is back on. Not checked: the real fleet, the exact post
words beyond the headline, a pane map with a multi-pane session (logged and left; one line of code).

### `tests/wrapup.sh`: new, 51 (the idle wrap-up and clear of background agents, Thu Oct 29th 2026); +2 (off by default, Fri Oct 30th 2026)

Decision: the step is OFF by default in code (`SALA_IDLE_WRAPUP` defaults to `off`; the CLI's own
compaction is the only limit). The suite exports `SALA_IDLE_WRAPUP=on` for every check that needs the step to run, and checks that with the variable
unset (the new default) and with garbage in it a tick types nothing and keeps no state, and a `--dry-run` says nothing about any pane. The rest of this
section describes the step as it behaves when turned on.

Why: a wake that comes after a background agent's prompt cache has expired (about an hour) reloads the whole conversation (about 200k
tokens) at the uncached price. The remedy:
ask the idle agent to write down what only it knows, then clear it. `lib/wrapup.sh` (called by `watch`; `watch --wrapup`
alone) does both steps; `lib/hook.sh` `session-start` gives a cleared back agent one context line; `tests/fake-claude.c` learned a
registry row of a given age (`FAKE_IDLE_AGE`), a message that is a turn (`FAKE_TURN_MS`), `/clear` as the real CLI 2.1.312 does it
(probed on a private tmux socket: the same row and pid, name kept, a new `sessionId` within a second) and a CLI that ignores `/clear`
(`FAKE_NO_CLEAR`). Private tmux socket, isolated HOME, the compiled fake claude; every kill is `kill_fake_claude` (exe is the fake and
its environment names the suite's HOME); the Stop hook's record is written by hand. Checked: the off switches (`SALA_IDLE_WRAPUP` unset, `=off`,
`SALA_IDLE_WRAPUP_MIN=0`) type nothing and keep nothing; `--dry-run` says what it would do and changes nothing; an eligible back pane
gets the exact wrap-up text behind the sala marker, and no other pane does; left alone, each with its reason logged once (not at every
tick): a front agent and a side session (no line), a pane mid-turn, one with a background process, text typed in its input box (and the
text is still there), a parked pane, one idle less than the threshold (no line), one relaunched with no turn since, a dialog on the
screen, an sdk-lane pane, a last turn that left a scheduled job; the wrap-up's turn runs, then `/clear` is typed, in that order; the
registry shows a new conversation on the same pid with the name kept, the pane map and the session registry follow, the ledger log has
the follow, one log line per step and no post; the cleared pane, idle for an hour again, is left alone until its new conversation has
had a turn, after which a plain `watch` tick wraps it up again and clears it onto a third conversation; a pane relaunched between the
steps drops its state; a wrap-up that produced no turn is dropped to a retry wait and not repeated at once; a `/clear` the CLI does
not take is tried `SALA_CLEAR_TRIES` times, then recorded `failed` with the conversation and pane map untouched, and the pane is not wrapped up again while nothing changed (checked: two ticks at 55 min idle, one log line) until a Stop record newer than the failure exists; a pane idle past `SALA_IDLE_WRAPUP_MAX_AGE` (70 min against 58) gets neither a wrap-up nor a clear, one log line (also in `--dry-run`), a retry whose wait is over is held by the same bound, and `SALA_IDLE_WRAPUP_MAX_AGE=80` wraps the same pane; an unreadable `sessions.json` (empty back list) keeps the in-flight states while a healthy list still drops a gone session's; the SessionStart hook with
source `clear` prints the context line for a back row (name, project, valid JSON) and nothing for a front row, a start, a resume,
`SALA_CLEAR_CONTEXT=off` or garbage. Not checked: the real CLI's reaction to the wrap-up message (the fake only counts a turn), the
real fleet, a pane that receives a wake between the wrap-up and the `/clear` (its turn simply is the turn that ends), the prompt-cache
saving itself.

### `tests/parked.sh` (new, 31; +5 on Wed Oct 28th 2026 for the name; +5 for the ordinary revive's name) and `web/tests/test_parked_sessions.py` (new, 7) (Wed Oct 28th 2026)

The case: the CLI's "← for agents" view moved a session's conversation into a background job. The
pane's claude stayed as a viewer (registry status `shell`, `parkedJobId`), the registry held a second row (`kind` bg, `jobId`, no tmux)
under the same name, so it looked as if there were two agents of that name. A recycle skipped the pane for ever (it never reads
idle), and the pane map still held the conversation from before the move. Fixtures are rows in the CLI 2.1.312 shape with made-up values.
Kept (web): one overview row and one sidebar entry for the pair, carrying the pane's name, tmux and pid and the job's status
(idle / working / needs input), `sessionId` and `parkedJob`; the status following the job; a job with no viewer still listed; a viewer
whose job process is dead keeping its own `shell` and the mark; the older CLI's whole-uuid `parkedJobId`; an unparked session's payload
unchanged (no `parkedJob` key). Kept (`tests/parked.sh`, a private tmux socket, the compiled fake claude, `sleep` stand-ins for the
jobs): `parked_job_pid_r` by jobId, by whole uuid, by a short id's prefix, none when the job's process is gone; `registry_conv_r`
(the job's conversation, a dead job's one transcript, no transcript: the row's own, an unparked pane's own); `is_idle_reason` /
`is_idle` (job idle: idle; job working: "parked in background job …: registry says 'busy'"; an unparked `shell` pane unchanged; a
parked pane with no live job reading as before); `revive --save-map` following the job (and c unchanged); `salamander map` listing
the pane once with the bridge the job row holds; the heartbeat's `sessions.json` keyed by the job's uuid, one entry; a revive's dry
run naming the job's uuid; a real `revive --only` of the idle one (the job's process ended, the viewer left by Esc and Ctrl-C, the
fake started once on the job's uuid and not on the old one, the new row not parked, the map and the inbox holds clean); a working job
leaving pane and job alone; an unparked pane relaunched as before. The resumed pane's name (the
resumed claude registered as `background-4a`, the job's own title, and sala-web matches the overview row by registry name): the
parked resume's line is `claude --resume <uuid> --name <session>` (checked on the new pane's argv; `resume_cmd`'s third argument
`parked`), an ordinary revive's line and `resume_cmd` without the argument carry no `--name`, a name outside `[a-z0-9-]` is never
typed. The ordinary revive's name (Wed Oct 28th 2026: a conversation that already stored the job's
title would take `background-4a` again on its next ordinary revive): `close_pane` reads the pane's current row and passes the marker `named`
(`resume_cmd`'s third argument, which `parked` also still means) when `name` differs from the tmux session and `nameSource` is not `user`:
a pane whose row says `background-4a`/`derived` resumes with `--name sala-test-d` (argv checked), `nameSource` `user` (a hand rename, which
rename-sync follows) and a name equal to the session get no `--name`; `resume_cmd ... named` is the parked line, an unsafe name is never typed.
Probed on CLI 2.1.312 (a private tmux socket, a throwaway `claude -p` conversation titled `original-bg-title`):
`--resume <uuid> --name X` registers the row as name X, `nameSource` `user`. Dropped: wording beyond the key phrases. Not checked: the real
CLI's viewer (the Esc and Ctrl-C leave is the steps `sala unpark` exercised once on 2.1.282; the fake stands in), `revive --self` from
inside a parked pane, `retire` of a parked pane.

### tests/continuedin.sh: new, 30 (the continued-in follow, `lib/continuedin.sh`)
A live Claude Code pane that moves to a new transcript id (a `continued-in` record in the old transcript, same pid) keeps its pane map row
and session registry row. A private tmux socket, an isolated HOME locked with flock, the compiled fake claude (its registry row set per pane),
eight panes: no record (and one quoted JSON-escaped inside a message) moves nothing; `SALA_CONTINUED_IN=off` moves nothing; with the pane map
frozen (a recycle) every pane is skipped: the map unchanged, no watch log line, no ledger write or deferral, no session registry record. After
the freeze one `watch` tick follows a record that has four more lines after it (a, f, h) and a chain of two (b), each on the pid's registry row
alone; the pane map names the new id and no row an old one, the ledger log has the four `follow` lines with caller `watch, continued-in`, the
watch log one line per pane (b says 2 hops), and the session registry lists the new id after the old (b: old, middle, new, in order). Not
followed, said once in the watch log and not repeated by later runs: a registry row that still names the old id even though the new transcript
exists and the record is newer than the process (e: another process's switch or a hand `--resume`), a new id with no transcript (d; the
transcript appearing is no evidence, the registry row changing to the new id is, and `watch --continued` alone then follows), a follow the
ledger refuses because the new id is another row's conversation (g). Two `revive --save-map` runs (write_sidecar) after the follows, and a
watch run after them, leave the map byte for byte the same (no ping-pong). `cont_record` on a transcript with a record ~62 KB from the end
returns the id and the record's time quickly, the
default window is 256 KiB, a record outside an 8 KiB window is not seen. Nothing posted to Slack. Not checked: the real CLI writing the record
(probed once by reading a large transcript, whose record had four lines after it), `lib/follow.py` firing `watch --continued` and killing a
run after `SALA_FOLLOW_TIMEOUT` (an inotify daemon; the handler is one line like `rename`), a record more than `SALA_CONTINUED_TAIL`
(256 KiB) from the end of the old transcript (not seen by the tick; write_sidecar repairs it at a recycle).
### `tests/retire-own.sh` (new, 108 with a review; reworked after a review; widened; hardened after a review; the throwaway tag; the reason door)

A session may end the throwaway it started with no words. `lib/spawn.sh` now records
the spawning Claude session on a bare throwaway's registry row (`spawned_by`, `lib/sessions.py`), and `sala op retire NAME --from YOU` with no
`--words` is queued when `op_own_retire_ok` (`lib/op.sh`) finds all of: a live row under exactly NAME, no project, no role, not a side session,
`spawned_by` = YOU, NAME neither the master nor YOU. **The caller is placed by process ancestry** (`ancestry_session`, `lib/common.sh`): the
call's parent chain is walked up through `/proc/<pid>/stat` to a pid that is a tmux pane's process, with a Claude Code process on the way (comm `claude` AND an exe under the account's `~/.local/share/claude/versions/`, `claude_exe_trusted`; a test's temporary HOME is trusted in place of the account's); the pane's
session is the caller and `--from` must be it. `TMUX_PANE` and `--from` are only claims, so a plain shell, an orphaned call, a person's pane
(no claude above), or a spoofed `TMUX_PANE` all find no caller and the no-words path is refused (a person still passes `--words`). **The target
is bound to its row by process**: the throwaway's pane and claude carry the row's id as `SALA_SESSION_ID` (`lib/spawn.sh`), and the retire is
refused when ANY process in ANY pane of the tmux session of that name (the whole tree, `proc_tree`) carries another id or none (a session renamed to a dead throwaway's name). **The runner checks again** (`op_run`): the marker stores the row id (`ownrow=`) and a `nowords` marker is re-judged at run time, going stuck with a reason, nothing ended, when the session was replaced, the row changed or the id is missing. Checked
with the fake claude on a private tmux socket (`sala-retire-own-<pid>`), an isolated HOME, `SALA_OP_QUEUE=off` (markers are written, nothing
runs them); each call runs as a child of a driver sitting in its own pane window, `claude` being a copy of bash under the fake install folder run through a symlink named claude (so comm and exe are both a real install's), or of a `human` script for a person's
shell: spawn from owner's pane, from other's pane and from a plain shell (the row's `spawned_by` is owner, other, none); the own retire is
queued with empty `words` and `nowords=words: none (throwaway, retired by its spawner)`, the queued line and `op --list` carry the note, blank words
are no words; refused with nothing queued, each with the "no --words" text, the exception's own sentence and the reason (`refused here: …`):
a throwaway whose spawner is live (both directions), a project agent, a side session, the master, the asker itself, a row with no `spawned_by` under a name that is no throwaway's,
the row's id in place of its name, a name with no row; `rename` with no words keeps the plain refusal; a retire of two names fails the shape; with
words the same retire of another's throwaway still queues, no note. Ancestry: a plain shell (with and without `TMUX_PANE` of owner's pane)
refused; a claude child in other's pane with `TMUX_PANE` = owner's pane refused for `--from` owner ("this call runs in session ...") and for
`--from` other; a person's pane with a spoofed `TMUX_PANE` refused; a claude child in owner's pane with no `TMUX_PANE` queued; an orphaned
double-fork call refused; `spawn` from other's pane with owner's `TMUX_PANE` records other, from a person's pane records none. Rename: a
throwaway of owner's killed (row live), another throwaway renamed to its name, refused ("not the throwaway on that registry row"); an id-less
session of that name with no Claude Code process in it refused ("carries no row id on any process"); no tmux session of that name left, queued. **Review round 2**: a symlink to bash named claude, and a bash copy under a `.../claude/versions/` folder that is not the account's, run as windows of owner's session, are refused ("process ancestry"), the real driver is queued; a child of the throwaway's pane lacking the id, and a second window lacking it, are each refused, queued once they are gone; the marker carries `ownrow=`; with the session replaced after queueing the run goes stuck ("is not the throwaway on that registry row", "nothing was ended"), the replacing session lives and the retire never starts; an `ownrow` changed, or deleted, goes stuck too; the untouched control is retired by the run (state done, session gone). **Review round 3**: with `SALA_OP_STUCK=on` and `SALA_OP_CLAUDE` a stub that records any start, a no-words run whose `ownrow` is changed, and one whose `ownrow` is missing, go stuck ("nothing was ended") without the helper (no `helper=` on the marker, no stub call, no "claude -p" in the log, the session alive), while a control queued with words and made stuck (its `arg=` lines removed) still gets its one helper (`helper=` recorded); a short-lived child in a pane of the target (a zombie, whose environment reads empty) no longer makes the queue-time check refuse (checked to fail when the skip is removed). **Widened Fri Oct 30th 2026** (retiring a throwaway must never need the owner; "who may" is now the spawner, the master, or any session when the row has no live spawner and a throwaway's name): a no-spawner `*-test-*` row is queued from owner and from other (note `retired by any session: no live spawner`, `ownrow=` stored) and still refused with no caller by ancestry; `op_throwaway_name` takes `scratch-*`, `*-check-*`, `*-test-*`, `*-probe-*` and refuses a plain name, an agent's name and near misses; throwaways started by a session that is then closed: refused while it is live ("who is still live"), queued once it is gone, and a dead-spawner row under a plain name refused ("who is no longer live, but its name is not a throwaway's"); the master (other) ends owner's throwaway whose spawner is live (note `retired by the master`) but not a project agent, a side session or itself; a no-spawner row with a project, and one with a side flag, refused under a throwaway name; a row named on a fresh stackshot project record's agents map refused, a name the record does not list still queued; an old row (the pane is the fake claude started with `SALA_SESSION_ID` removed, so it has an idle status for the plan) queued by name binding and then passed by the runner's second check (state done, session gone); a session renamed to a no-spawner throwaway's name refused; a no-spawner throwaway queued and run to done with the note kept on the archived marker. **Review**: `--force` and `--keep-web` are refused with no words at queue time (either flag, before or after the name) and still queue with `--words`; a marker edited by hand to carry `arg=--force` goes stuck in the runner with `SALA_OP_STUCK=on` and a stub helper that is never called (nothing ended); the agents-map check fails closed for the any-session and master doors: a stale, missing or unreadable project record is refused ("could not confirm that ... is unlisted") while the spawner door still queues, `pages.py agent-listed` (a stub through `SALA_AGENT_CHECK_SCRIPT`) answering unlisted (exit 3, or "no project page") lets it through, answering listed refuses ("is on a project's agents map"), and an exit 2 refuses ("cannot tell"); a fresh record that lists a name wins over a `pages.py` answer of unlisted; the master ends only a throwaway-named row or one it started (a plain name spawned by owner refused, "was not started by the master and its name is not a throwaway's", one spawned by the master queued); a pane with no row id on any process passes only under a throwaway's name with a fresh unlisted answer (a no-id victim renamed onto a dead plain-named throwaway's name refused, one renamed onto a dead throwaway-named row refused for a stale or missing record and queued with a fresh one); `op --help` is asserted for the new rules. The guard's `own_throwaway` kill exemption (`tests/guard.sh` below) is not widened and still allows only the spawner, on purpose: it kills by pid at once, with no queue, no runner re-check and no project-record look-up. Not checked: a registry row with a literal missing id (the registry always writes one), the Slack post's wording on a real queue (op.sh's own markers carry words), `spawn` through the web layer.

**The throwaway tag (Fri Oct 30th 2026)**: a bare `sala spawn` writes `throwaway` = `1` onto the row (`lib/spawn.sh`, `sessions_set`; `lib/sessions.py` `FIELDS`; unpublished, so `EXPORT_KEYS` and the contract version do not move), from a Claude session, a plain shell or a person's pane alike; a spawn with `--project`/`--role`/`--mandate` or with `--side` never does; `sessions set` of a project, role or side value, and `sessions tag --project/--role`, clear it (the side-end rename goes through `sessions_set` and so clears it too), while an unrelated field set (a lane) leaves it. `op_own_target_ok` has a new rule `tag` after the spawner rule: any live session may retire a tagged row, whatever its name and whether or not its spawner is live; it still refuses the asking session itself, the master, a row with a project, a role or a side mark (a tag written straight onto such a row by the test does not count), a row on a project's agents map and a stale or unreadable record that cannot confirm it unlisted (fails closed), and `--force`/`--keep-web`; the note is `words: none (throwaway tag set at spawn, retired by any session)`. A row with no tag keeps its earlier rules unchanged: the suite's older cases now stand in for such rows (its `spawn` helper takes the tag off after spawning unless `TAGGED=1`): a live spawner opens only the spawner and the master, no spawner under a plain name is refused, a throwaway's name with no live spawner is open to any session with the note `words: none (throwaway with no tag, retired by any session: no live spawner)`. The runner case queues a tagged row from an unrelated session and runs it (state done, session gone, the archived marker keeps the tag note). Between turns is retire's own idle check, not a new one: a target mid-turn is refused by the plan (`retire NAME --dry-run`, "is not idle") before anything is queued and, if it became busy after queueing, by the runner's `salamander retire` (no `--force` with no words): the operation goes stuck with nothing ended, and the asker queues it again once the target is idle (`tests/retire.sh` covers the idle check). `lib/guard.py`'s `kill <pid>` exemption is not changed: it still allows only the spawner.

**The reason door (Tue Nov 3rd 2026)**: `op_words_policy VERB ARGS…` (`lib/op.sh`) says per verb and arguments whether a marker needs the owner's words (`owner`), a recorded reason (`reason`) or takes the throwaway door (`throwaway`); `op_main` and `op_run` both ask it. The suite's new sections run `revive --only NAME [--only NAME]… [--force] (--item board#N | --why "<line>") --from YOU` with no `--words`, from a driver pane under a fake claude (the same placement as the retire cases). Queued: with empty words, the `nowords=` note, one `ownrow=` per name and `item=` or `reason=` (not `why=`, which the stuck handler uses), shown by `op --list`, `op --status` and the op log; `--why`; `--force` with two names, asked by another session; with `--words` the reason is recorded too and no note is written; `--plan` queues nothing. Refused, nothing queued, each with the sentence that says what is missing: no reason; `--item` as `board#x`, `#5`, `5` or two lines, or with no value; a `--why` of two words, an empty one, one of two lines or over 200 characters; both `--item` and `--why`; a sweep (with and without `--force`); `--rescue`; `--lane-default`; `--item`/`--why` on recycle, retire, lane, model and close-shell; a name with no live row, a row id in place of the name, the asker itself (alone or among several names), the master (alone or among several); a sender not on `SALA_OP_REASON_FROM` (a listed sender is queued); a plain shell with and without a spoofed `TMUX_PANE`, a claude child in another session's pane claiming `--from` owner, a person's pane, an orphaned double-fork call, and `--auto` from a Claude session and from a shell; every other verb with no words keeps its refusal with no door named for it, and retire's throwaway door is unchanged. The policy table is asserted for a sample of shapes, and the stuck helper's brief for a no-words revive allows only `salamander revive [--force] --only` the marker's names and never a retire. The runner cases queue a revive, edit the marker and run `op --run`: a control run relaunches only the named session, and each mismatch (row id replaced or deleted, item deleted or malformed, item and reason together, a two-word reason, a session added with no row id, `--rescue` added, the `--only` removed, the sender no longer allowed, the session made the master since, the sender equal to the session, the verb changed to recycle) ends stuck with the reason, nothing relaunched and no `claude -p` helper. The `--item` check is a format check only (no stackshot lookup); the suite asserts that `op --help` says so, and `tests/help-snapshot.txt` carries the new shape.

**The same door for restore**: `op restore --only NAME [--only NAME]… (--item board#N | --why "<line>") --from YOU` with no `--words` (`op_reason_restore_ok`, `op_restore_target_ok`; `restore --dry-run` is the plan). The suite spawns three throwaways, ends their tmux sessions (the pane-map row stays) and checks: the plan refuses a live tmux session (and names revive), a name with no row and a conversation live in another session, and prints the tmux session, directory, conversation, lane and model for a missing one (nothing queued or created); the queue refuses the same, no reason, a bad item or why, both together, `--missing`, `--force`, a bare name, no `--only`, a name twice, the asker, the master (alone or among several), a sender outside `SALA_OP_REASON_FROM`, a plain shell, a spoofed pane, another session's pane and a person's shell; `--item` on recycle and model names revive and restore; a raw `sala restore` (and `--missing`) from a Claude session with no queue unit is refused and points to `sala op restore`. Queued: the marker (`verb=restore`, `item=` or `reason=`, one `ownrow=` per name = the row's conversation id, the `nowords=` note), `op --list`, `--status` and the log; the runner (`op --run`) recreates the tmux session in the row's directory and resumes the conversation once, for one name and for two, and a changed marker (conversation id replaced or deleted, item deleted or malformed, a name added with no id, `--force` added, the sender no longer allowed, the session made the master, the sender equal to the session, the tmux session back, the conversation live elsewhere, the row replaced by another conversation, the verb changed) ends stuck with nothing recreated and no `claude -p` helper. The policy table and the stuck helper's brief for a no-words restore (only `salamander restore` the marker's names) are asserted too. `tests/ledger.sh` checks `restore --dry-run` (refusals, the plan, nothing changed) and `tests/nomaster.sh` the refusal text of a raw restore.

### `tests/guard.sh`: the session's own throwaway (+81; reworked after a review)

Note: `sala op retire` with no words was widened to the master and to any session for a throwaway's name (`tests/retire-own.sh` above); this guard exemption was not, and still allows only the spawner on purpose (a kill by pid has no queue, no runner re-check and no agents-map look-up).

A session no longer has to ask the owner to run `kill <pid>` by hand for its own throwaway. `lib/guard.py` lets
`kill <pid>` of the claude of a throwaway the calling session started pass (`make_own_ok`, `own_throwaway`; the caller is the tmux session of
the hook's own `TMUX_PANE`, which Claude Code sets at launch and a command's text cannot set; the target is placed by `tmux list-panes -a`;
the registry row's `spawned_by` must equal the caller, and the pid's `/proc/<pid>/environ` must carry the row's id as `SALA_SESSION_ID`, so a
session renamed to a dead throwaway's name is not that throwaway). **Review round 2 (placement)**: `tmux new-window`/`neww`, `split-window`, `respawn-pane`, `respawn-window`, `join-pane`, `move-pane`, `break-pane` and `new-session -t` aimed at another session of the fleet's server are denied (`placement_rule`, kind `tmuxwin`); the caller is the session of the hook's `TMUX_PANE`, targets are resolved with `tmux display -p`, an unresolvable target, the caller's own session, a private server (`-L`/`-S`) and reads or `send-keys` pass; the master is exempt and an unknown caller with another session's target is denied; the hook's prefilter now also runs the guard on `tmux`. The suite also locks its temporary HOME (`flock`). Checked on a private tmux
server (`sala-guard-<pid>`), an isolated HOME, a fake claude as each pane's own process (each with its row's id) and a registry written
under the HOME; the guard only decides, nothing is killed. Allowed: `kill`, `kill -TERM`, `kill -9`, `sudo kill -TERM` of the caller's own
throwaway, and a new session of a recycled name whose claude carries that row's id. Denied: another session's throwaway, a throwaway with no
`spawned_by`, a project agent (even one the caller started), a side session, the caller's own session, a name with two live rows, own and
another's pid in one command or chained, `pkill claude`, `killall claude`, `kill -1`, the same pid from a session that did not start it, no
`TMUX_PANE`, the master's session, no row, no registry file, a victim renamed to a dead throwaway's name (its claude carries another row id),
a victim with no `SALA_SESSION_ID`; the deny text names the allowed stop. **Review round 3** (+30): `new-window -t =victim`, `new-session -t=victim` and `-t victim` with no colon are denied, as is a window in the caller's own session named like the victim (the lookup tries `<target>:` too); `split-window -p 50`, `-f` and `-l`, `join-pane -p`, the prefixes `new-win` and `split-w`, `owner:\;` as a word that ends the first command, `TMUX_PANE=... tmux new-window`, `env TMUX_PANE=...`, `env -u TMUX_PANE` and an earlier `export TMUX_PANE=...` are denied; so are `swap-pane` (and `swapp`), `swap-window`, `move-window`, `link-window` and `rename-session -t other` (and `rename -t =other`); `rename-session` of the caller's own session (or with no `-t`), `=owner`, `swap-pane` and `move-window` inside the caller's session, and `split-window -p`/`-f` into the caller's own pass. Not checked: a real `kill` (the hook is a decision only), a process
group (denied before and after, unchanged).

### `web/tests/test_shell_backend.py` (new, 41), `web/tests/test_shell_drawer.py` (new, 11), `tests/smoke.sh` (+15), `web/tests/test_prefs.py` (18 → 19) and `web/tests/test_header_layout.py` (the shell drawer, Thu Oct 29th 2026)

What it is: a terminal drawer under every page of sala's web UI (a Shell button in the header, a docked drawer on a desktop, a bottom sheet with a key row on a phone) on a tmux session of its own (`SALA_SHELL_SESSION`, default `sala-shell`), a plain login bash that sala-web makes on demand. A wrong answer costs the following. The session list shows a bare bash as one more Claude session; a revive, a restore or a lane move treats it as a session to bring back (or lists it as "done with it?" at every recycle); the key route takes free text from a page and runs it in a shell; two opens at once make two shells; a button the header cannot hold pushes the session name off the bar.

Kept (`test_shell_backend.py`, a private tmux server `tmux -L`, an isolated HOME, the temp folder locked and removed at the end, every process the suite started stopped by its own pid): `POST /api/shell/open` makes the session once and says `created` only the first time (a plain bash in the home directory, alone in its session; asked again it is the same pane and nothing is sent to it; after the session is killed the next open makes a new one and says so), never touches another session, and two opens at once make exactly one shell; both routes are guarded like the other POSTs (403 cross-origin, 415 not JSON); the key route refuses 22 look-alikes (text, a command, a name in the wrong case, two keys in one, a control character, `Space`, `F1`, `M-x`) and nine bodies that do not carry a key string, all 400 with nothing sent; the allowlist is fixed and holds names only; Tab, Escape, Ctrl+A, Enter and Ctrl+D sent in turn reach the shell and only the shell (read off a `cat -vT`, while a second session is left empty); with no shell running a key is a plain 502 and makes none; a registry row pointing into the shell session is in no list (the session reader, the sidebar's and the Overview's payloads) while a row in any other tmux session is (the control). Kept (`test_shell_drawer.py`, the page in a headless browser against fakes for the two routes): the markup (the button before the ⋯ button in the DOM, drawn after it; the drawer, handle, header, chip, link and close button; the key row); the button on the session view, the Overview and the New session page and nothing loaded (no frame, no `shell/open`) before the first use; a phone opens a sheet with a frame of `/tty/?arg=<the session `api/config` names>`, a dim backdrop, a Close of at least 44 px, and closing keeps the frame (the shell keeps running); a shell that had ended (`created: true`) gets a new frame; each key button posts its fixed name, sticky Ctrl arms the next key and clears; a refused key is said in the drawer; a wide screen docks the drawer under the chat with the composer above it; Ctrl+` toggles unless the focus is in the composer; open or closed survives a reload and leaving for the Overview; the height comes from `api/prefs` and a drag saves it there (the first run of this check found that a drag saved nothing). `test_prefs.py`: `shellHeight` default 300, the round trip (and another key leaving it alone), and a string, a float, a boolean, null, 0, 119, 4001, -300 and a list refused. `test_header_layout.py` follows the new button: the cluster is the board chip, the status badge, Reload, ⋯ and Shell in that order, the Shell button a full-size tap target on a phone, and a short name is whole at every width but one: with the board chip in the bar on a phone narrower than 390 px the name is cut with an ellipsis (centred, some of it in view); the Shell button's move into the menu (below) is the way out. Kept (`tests/smoke.sh`, a private tmux socket): `SALA_SHELL_SESSION` defaults to `sala-shell`; `no_relaunch sala-shell` is true and `no_relaunch` of a bare shell under another name false; `spawn --list`, `lane_sessions_on` and `revive --dry-run` leave `sala-shell` out while naming the control (a bare shell session under another name); `adopt sala-shell` is refused with nothing written to the pane map. Dropped: the look of the drawer (colours, the icon, the chevron), which a screenshot shows and a test would only copy. Not checked: the real ttyd inside the frame (its connection needs a running sala-web and tmux server; the frame's URL, `allow` and clipboard hook are checked, the terminal itself is the Terminal view's and `test_terminal_osc52.py`'s), a real soft keyboard (sticky Ctrl for letters typed in the terminal is best effort), and Ctrl+` pressed inside the terminal frame (the browser gives that key to the frame).

Review round: `test_shell_backend.py` keeps its tmux socket in a short `/tmp/sala-*` folder (a unix socket path is capped at 108 bytes and a CI runner's pytest folder is longer), locked while the test runs and removed at the end, and adds two tests: the shell lock is made per event loop on first use, and `SHELL_SESSION` follows `SALA_SHELL_SESSION` (unset and empty give `sala-shell`; a name in sala's config file is read when the environment has none; read in a fresh interpreter since it is read at import). `test_shell_drawer.py` adds that a press (pointerdown, mousedown) on a key-row button is cancelled so the terminal keeps its focus and the soft keyboard stays, while a press on another drawer button is not, and the click still sends the key. `tests/smoke.sh` adds: `spawn sala-shell` and `rename X sala-shell` are refused (a Claude session must not take the shell's name), with a control for another name each; `revive --only sala-shell` says it is sala's own shell session and not "take it out of SALA_NO_RELAUNCH", with the control that a `SALA_NO_RELAUNCH` session still gets that advice. Not kept: a test of the message wording in lane and model (same helper, `no_relaunch_fix`, as the revive one tested).

### `web/tests/test_header_fold.py` (+2 cases: one test over two names, 8 cases in the file), `web/tests/test_shell_drawer.py` (+2, 11 → 13) and `web/tests/test_header_layout.py` follows (Shell into the ⋯ menu, Thu Oct 29th 2026)

What it is: the header's Shell button joins the fold ahead of Reload (order Shell, Reload, status badge), so on a 360 px phone with the board chip in the bar the session name keeps its room and Shell is the first thing to move into the ⋯ menu, as a "Shell" row with its icon. A wrong answer costs the following. The name is cut on a 360 px phone, or the menu row is a dead copy that does not open the drawer, or its aria state drifts, or on the Overview and the New session page, which hide the ⋯ button, Shell folds out of reach.

Kept (`test_header_fold.py`, a headless Chromium at fixed widths): the fold order is Shell, Reload, status at every width, and `folded` counts follow (320 px folds all three); at 360 px with the board chip, a short name folds only Shell and a longer one (10 characters) folds Shell and Reload, each with a check that with Shell put back in the bar the name would not have fitted (so the fold is not trivially true), the name whole, the chip in the bar after the name with its count, the Shell row in the menu below View with the word, at least 44 px high, the icon, `aria-expanded="false"` and `aria-controls="shell-drawer"`; at 1280 and 996 px nothing is folded and Shell is in the bar with its word. `check` gained a `badge` switch because an idle session has no status badge to expect. Kept (`test_shell_drawer.py`): at 320 px a tap on the ⋯ Shell row opens the drawer (one frame, one open, `aria-expanded` true, the menu closed), a second tap from the reopened menu closes it, closing from inside returns the focus to ⋯, Ctrl+` toggles while Shell is folded, and widening the window puts the button back in the bar with the drawer state kept; on the Overview and the New session page at 320 px Shell stays in the bar as a 44 px tap target that opens and closes the drawer, and folds again on a session. `test_header_layout.py` follows: at 390 px a working session now folds all three (Shell, Reload, status), so the cluster is the board chip and ⋯, and the Shell button measures 0 wide (it is in the menu). `test_board_items_ui.py` follows too: its fold list holds Shell and a 60-character name folds all three. Review round: `test_shell_drawer.py` adds that a layout pass keeps the focus on a focused Shell or Reload button in the bar (the pass used to re-insert them, which blurs a node), and that a keyboard activation (click detail 0) of the folded Shell row leaves the focus on ⋯ while a mouse click is left alone; the menu-row test says it checks state sync by script (a phone sheet's scrim covers ⋯), and the Ctrl+` test waits for the composer focus to stick (the shell frame's late load no longer takes the focus when the drawer is closed or a text field has it). Dropped: the look of the folded row (colours, hover), which a screenshot shows. Not checked: a real phone (a headless Chromium at 360 px stands in; the fonts differ, which is why the names are chosen by measurement rather than count).

### `tests/permmode.sh` (new, 33, Thu Oct 29th 2026)

What it is: every line sala types to relaunch an interactive claude carries the user settings' `permissions.defaultMode` as `--permission-mode <mode>` (`permission_mode_args` in `lib/common.sh`, appended by `resume_cmd`, and by `spawn --fork`), because a resumed session restores the mode its transcript recorded and ignores the settings.

Kept: the helper on a table of settings files (no file, no permissions block, no defaultMode, each of the seven modes, a garbage value with its stderr note, a wrong-case value, a number, a file that does not parse, a file that is not an object, `$CLAUDE_CONFIG_DIR`, a second lane's own directory against the first's); `resume_cmd`'s line with and without the flag and after the lane's `--mcp-config`; the real relaunches, the argv of the fake claude read from `/proc/<pid>/cmdline` after `recycle --force` (revive's path) with the mode set, unset and garbage, and after `spawn --fork` with the mode set and unset, and a plain `spawn` (no flag: a new session reads the settings itself). Isolated HOME, a private tmux socket, the compiled fake claude, every process the suite started stopped through `kill_fake_claude` (its `/proc` exe), the HOME removed by the EXIT trap.

Left out: the sdk lane's pane program (it launches the Agent SDK driver, not a `claude` line) and `lib/question.sh`'s `claude -p` resumes (their own mode logic, deliberately never bypassPermissions); `unpark` and `restore` reach the flag through `resume_cmd` and `revive`, which the suite covers.

### `web/tests/test_header_layout.py` (the centred test now 400 px and up, 16 → 12 cases; +17 new: 16 widths-and-names, 1 for the 360 px numbers, left-aligned name under 400 px, Fri Oct 30th 2026)

The name is left-aligned on phones: centred, it got about 129 px of a 360 px phone with the board chip (a 17-character session name lost 2 px, a 20-character one 28). Under 400 px the title's columns are the toggle's room, the name's (all that is left) and the cluster's (`style.css`, `@media (max-width: 399px)`); from 400 px up the centred grid is untouched. The fold keeps its decisions: `nameFits()` in `app.js` measures on the centred grid (class `fold-centred`, set and cleared inside the call), so the same items stay in the bar.

Kept (a headless Chromium at fixed widths, the board chip in the bar): at 320, 360, 390 and 399 px with four names (10, 17 and 20 characters long, and a 60-character one) the name's block starts one gap (8 px) after the sidebar button and its dot is not under it, the cluster is still the board chip and ⋯ (3 folded), nothing overflows, the name's right edge stays clear of the cluster, a long name is cut with an ellipsis against the cluster (every pixel up to it used) and the 20-character name is whole from 360 px up (at 320 px 141 of its 157 px, centred it had 89); at 360 px a long name has between 175 and 190 px (the decision's numbers, 181 px; centred 129). The old centred-at-every-width test now runs at 400, 430 and 1280 px, and a short name is whole at all of them: that is the "at 400 px and wider nothing changes" check. Dropped: the 320, 360 and 390 px cases of the centred test, which assert the layout this change removes. Not checked: a real phone (Chromium at the width stands in; the fonts differ, which is why the widths are asserted in ranges).

### `web/tests/test_header_layout.py` (+7 cases: 6 tests; the left-aligned name follows the viewport, `fold-centred` always comes off, the 399 px gap closed; Thu Oct 29th 2026)

A load of a 20-character session name at 360 px once showed the name centred and cut (133 of 157 px) where two reloads showed it left-aligned and whole; the device metrics had been set twice. Looked for and not found: a layout that is stale after a width change (the header is laid out again on every resize of the bar by a ResizeObserver, and the phone rule is CSS, so the viewport decides). Found and fixed: the class `fold-centred` that `nameFits()` puts on `#title` while it measures was removed after the measure, not in a `finally`, so a measure that threw left the bar on the centred grid (the name centred and cut) until the next layout; and the phone block's `@media (max-width: 399px)` left 399.01 to 399.99 px (browser zoom) with neither layout, now `@media not all and (min-width: 400px)`, the exact complement of the centred layout's side. The comment on the phone block's second template said it equalled the one above it, which is the phone's own; it is the base `#title` template.

Kept (a headless Chromium): opened at 430 or 1280 px, narrowed to 360 px (left-aligned, whole, 3 folded, `fold-centred` off), the same metrics set again, widened (centred), three round trips, then 399 px (left) and 400 px (centred); opened at 360 px, widened to 430, narrowed to 320 and back to 360; `fold-centred` off after `layoutHeader()` at nine widths, and a MutationObserver on the class sees it go on and off in pairs only, the last change off; the name's `getBoundingClientRect` made to throw on the call made with the class on: the error still comes out and the class is off, and the next layout at 360 px is right (this is the one that fails without the `finally`); the stylesheet has no `@media (max-width: 399px)`, the phone block starts `@media not all and (min-width: 400px)`, and its centred template is the same text as the base `#title` rule. Not checked: a fractional viewport live (the DevTools metrics override takes whole pixels and an iframe's width is snapped to whole pixels, so the gap is held by reading the stylesheet), and a real phone.

### `web/tests/test_sheet_lists.py`: new, 8 (the sheet shows stackshot's three lists, Fri Oct 30th 2026)

*The page side of this entry was removed Thu Nov 5th 2026 with the item count button (the entry at the end of this file). The server side stays.*

The sala ui did not use the same item status as stackshot. The items sheet had five groups of its own; it now has
stackshot's home page lists, Your move, Agents at work and Waiting, in that order, and one function (`boardListOf` in `shared.js`) says
which an item is in: the row's `list` when it is one of the three, else its `state`, else Waiting. A wrong answer here is a decision
for the owner hidden under Waiting, or an item the board calls theirs shown as an agent's. Kept: every row's text, tags and wait line, the
header chip's red for Your move. Held: in node every state's list, a missing or unknown state (and prototype keys such as
`constructor`) in Waiting, `list` over `state`, an unknown `list` falling back to the state, the order within a list and the count; in a
headless Chromium the three titled groups in order with each item where its `list` or `state` puts it, a list with no item having no
group, and the chip and the sheet counting Your move alike. `test_board_items.py` +2 (`state` and `list` pass through `board.py`; a
malformed one is dropped, a long `state` cut) and +1 more (a verifying item's `wait` of `end` passes through, with its date and overdue).
`test_board_items_waiting.py` +1 (a verifying item in Waiting shows *verifying: end date* with its date and the overdue tag, whoever's
move it is) and is rewritten to the three lists (held items and failed
waits are Waiting rows, a Waiting row shows its wait line and overdue tag whoever's move it is, the session's own saying only the kind and date; an older stackshot that sends neither `state` nor `list` puts everything in Waiting, bar an item with `waiting` true, which is Your move); `test_board_items_ui.py`, `test_foryou_hidden.py`
and `test_header_fold.py` follow with the new group titles, chip label and a `state` on their stub items. Not checked: how it reads
on a phone, and the sidebar row's count, which a later change removes.

### `web/tests/test_unread_count.py`: new, 38 (replaces `test_unread_chip.py`, the sidebar's unread reply count, Sat Oct 31st 2026)

A front agent's sidebar row shows a filled orange count of the replies it has written since it was last
opened, in place of the row's board count and the "New" chip. A wrong count costs a session opened for nothing, or a
reply never seen. Held on the server: the scan counts a turn once, by the line that ends it (`stop_reason` not `tool_use`,
so narration between tool calls is not a reply), stops at the first reply not newer than the read marker, widens its window only
while every reply seen is newer and stops at 10; a session that is not idle counts only lines that say they ended, so a running
turn is not counted; the marker is moved up by `POST /api/read` and never down, a first sight counts as read, and the count clears
after it; only a front agent counts (a background agent, a session with another role or none always gets 0), and a line
that has not said it ended is not counted for a session that is busy, waiting or a shell; `/api/sessions` carries an integer `unread_count` and `unread` as `count > 0`. In a headless Chromium
(`/api/sessions` stubbed): the count on a front row (3), none on a row at 0, 9+ above nine with the label "More than 9 unread
replies", the `aria-label` reading "3 unread replies in <session>", the order dot, label, ⋯, count with the count at the row's far
right, the pill's size and weight, filled in both themes, white on `--accent` with a contrast of at least 3:1 in both themes (the
mockup's colours reach 3.12:1 dark and 3.90:1 light, below AA's 4.5:1, which is why the bar is the 3:1 of a UI
component), no row height change, opening a session clearing its count and posting its name to `/api/read` (also on leaving it, and
for a reply that landed while it is open), a folded project or scope header showing the total of the sessions inside (9+ above
nine) and none once expanded, no `.bmark` or `.newchip` left on a row, and the README text naming the cap and the scan. The
other board tests follow the row losing its board mark (`test_board_items_ui.py`, `test_board_items_waiting.py`,
`test_sidebar_count_right.py`, `test_back_button.py`: they open the sheet from the header chip or `openSheet`). Not checked: how it
reads on a phone, and a transcript so far behind that 10 replies lie past 16 MB (the count is then a floor).

### `web/tests/test_back_button.py`: +6 (one test over 3 links and 2 widths, a link in a reply to sala's own page stays in sala)

On a phone, a sala link inside a reply opened Chrome's in-app view, not sala. Every link a reply renders is `target=_blank`
(md() in `app.js`) and the click handler that routes `#s=` and `#sessions` links through `go()` skipped any link with a target. It now
lets `_blank` through, still bounded by its same-origin, same-path, sala-route test. The test renders a reply with `md()` and
dispatches clicks: a bare `#s=<name>`, the full-origin URL, `#sessions`, and the paths `/s/<name>` and `overview` plain-clicked are sala's (`defaultPrevented`) and leave the
sidebar click's history (a phone's one entry becomes the view, a browser pushes one); ctrl, cmd, shift, alt and a middle click on the
same link are left to the browser; a stackshot link, a GitHub link and another path of sala's own origin are left to the browser; every
link keeps `target=_blank` and `rel="noopener noreferrer"`. It fails on the old `app.js` and passes on the new one. Not checked: the
installed app on a phone.

### `tests/webinstall.sh` (new, 35; the web UI's ttyd unit and `install.sh --web`, Sun Nov 1st 2026)

What it is: someone else can install sala's web UI on their own machine. `install.sh --web` copies the three user units from `web/contrib/` (`sala-web.socket`, `sala-web.service`, `sala-web-ttyd.service`) into `${XDG_CONFIG_HOME:-~/.config}/systemd/user`, writing the checkout's path into their `ExecStart=` lines (the units assume `~/salamander`), and prints the commands that start them. `sala-web-ttyd.service` runs ttyd for the Terminal tab and the Shell drawer on a unix socket of its own; `sala-web-ttyd-attach` is the command it runs per tab. `docs/web-proxy.md` is the recipe for HTTPS and a login in front of both sockets.

Kept: under a fake HOME with a copy of the checkout's install inputs, a plain install writes no unit and names `--web`; `--web` writes the three units, mode 644, no temporary file left, nothing enabled, `%h/sala/...` in `ExecStart` for a checkout under HOME, the absolute path for one outside it; a second run changes no file; `XDG_CONFIG_HOME` is honoured; a path with a space, a % or a $ (which a unit line cannot carry safely) exits 1 with nothing written; a write that fails (a folder the user cannot write to; skipped when the suite runs as root) removes its temporary file, exits 1 with a message on stderr and prints no next steps; an unknown option exits 2. The ttyd unit is read for the settings the web UI relies on (`--interface %t/sala-web-ttyd/ttyd.sock`, `--base-path /tty`, `--url-arg`, `--check-origin`, `--writable`, `RuntimeDirectory=sala-web-ttyd`, `UMask=0077`), for owner values (an organisation, a machine, a home path, a board id), and the same for the other two units and with `systemd-analyze --user verify`. The attach script runs on a private tmux server (`tmux -L sala-webinstall-<pid> -f /dev/null`, the only kill is that server's own `kill-server`): a valid existing session gets a client, an unknown name is said so and the sessions listed, an invalid name (`a;b`) never reaches tmux, a typed unknown name closes.

Left out: ttyd itself and the proxy (Caddy, cloudflared) are not run; the Caddyfile in `docs/web-proxy.md` was checked once by hand with Caddy 2.6.2 against fake unix-socket backends (401 without a login on `/` and `/tty/`, 200 with it, the `Host` header passed through), the cloudflared outline was not run. `docs/web-proxy.md` is not opened by the suite (`tests/suites.map` lists `docs/*` as files no suite needs). `systemd-analyze verify` is skipped where the runner has no user manager.

### `tests/neutral-defaults.sh`, `web/tests/test_zone_config.py` (new, 9), `tests/spawn.sh` (the background directory) and the web zone tests (the shell session name, the time zone and the background directory become settings)

What it is: three defaults are settings with neutral values, so a sala installed on any machine shows none of another's. `SALA_SHELL_SESSION` (the web UI's shell drawer, default `sala-shell`; the web app reads the same line from sala's config file and tells the page the name through `api/config`, with the machine's short hostname), `SALA_TZ` (an IANA zone; unset or empty is the machine's own local time everywhere sala and the web UI show a time, and the label is the zone's own abbreviation, never a hard-coded one) and `SALA_BACK_CWD` (where `spawn --role back` starts without `--cwd`; unset is `$HOME`, a named directory this machine lacks refuses the spawn). A wrong answer costs the following: a session name or time zone that belongs to someone else on a page, a time an hour or a day off for someone who never chose a zone, a background agent refused or started in a path that exists only on another machine.

Kept (`tests/neutral-defaults.sh`): with an empty config `SALA_SHELL_SESSION` is `sala-shell`, `is_shell_session` knows that name and no other, `SALA_TZ` and `SALA_BACK_CWD` are empty and all three are listed by `config print`; with `SALA_TZ` unset and a made-up machine zone (America/Los_Angeles, Asia/Kolkata, Etc/UTC) `local_human`, `_when_r` and `cs_tzlabel` give that zone's clock and label and `lane_day` gives the machine's day (23:30 UTC is Sep 22nd in Kolkata and Sep 21st in Los Angeles); with `SALA_TZ=Europe/Berlin` the output is that zone's whatever the machine zone (`23:13 CEST Mon Sep 21st`), the label `CEST`, not a literal; a config line sets a session name and a background directory; config.example documents the three settings; no tracked code, unit, README or config.example holds a personal session name or brief path. `tests/lib.sh` exports a fixed `SALA_TZ` for the other suites (a CI runner is UTC), as a config line would, and `neutral-defaults.sh` unsets it.

Kept (`tests/spawn.sh`): a background agent with no `--cwd` starts in `SALA_BACK_CWD`, else `$HOME`; the directory missing is refused with a message naming it and nothing is started; `--cwd` wins; a front agent is not affected; a leading `~` is the home directory; a directory from another installation's layout is not used when the setting is unset. The surface (`--surface slack`, a front agent that answers the owner on Slack) starts in `SALA_SLACK_CWD` when `--cwd` is not given; the key unset or empty, or naming a directory this machine lacks, refuses the spawn with a message naming the key and makes no session (no start in `$HOME`); `--cwd` wins; a back role, a side session, a missing `--project`/`--role` and a value other than `sala` or `slack` are refused; a real slack spawn's pane, pane-map cwd and registry row (`surface: slack`, none on a sala row) are checked, `spawn --list` and `sessions` mark it `[slack]`, the register command carries `--surface slack`, and `sala op spawn` takes the flag (shape refusals, plan, marker arguments). `tests/sessions.sh` keeps the row's `surface`: `tag --surface`, `tag --auto` copying it from the project record (to a row with or without a role), clearing a stale `slack`, leaving a bad record value, `set`, the listings (JSON carries it only when slack), `slack-names`, the publish, and a bad stored value refused wherever it is read; `web/tests/test_sessions.py` keeps it in the session JSON only when slack.

Kept (`web/tests/test_zone_config.py`, `test_shell_backend.py`, `test_shell_drawer.py`, `test_schedules.py`, `test_new_session.py`, `test_timing_debug.py`): `api/config` tells `timezone`, `tzLabel`, `tzOffsetMin`, `shellSession` and `host`; Europe/Berlin gives CET in winter and CEST in summer, with offsets; unset, empty or a name that is no zone gives the machine's zone (TZ) and the page then shows the viewer's; both settings are read from sala's config file as text (quotes, `export`, a trailing note, the last line winning, the environment winning over the file, a similarly named key ignored); the zone is parsed from the file again only when the file changed (modification time and size) or the environment's value did, and a changed file shows at the next call without a restart; the page's helpers (run in node) format in the told zone, in the viewer's when none is told and in the viewer's when the name is unknown, with the server's label standing in where the browser spells a zone as a bare `GMT+4`; schedule times, the new session stamp and the timing debug header name the zone of the setting. `conftest.py` pins `SALA_CONFIG` at a file that is not there, `SALA_TZ` at a fixed zone and leaves `SALA_SHELL_SESSION` unset.

Not checked: a browser in a zone other than the machine's (node's `TZ` stands in for it).

### `web/tests/test_scopes_brand.py` (new), `tests/neutral-defaults.sh` and `tests/spawn.sh`, `tests/side.sh` (the scopes and the title bar's name, Sun Nov 1st 2026)

What it is: the scope names and the title bar's suffix are settings with neutral defaults, so a sala installed elsewhere shows neutral ones. The scopes are `SALA_SCOPES` and `SALA_DEFAULT_SCOPE` when `SALA_SCOPES` is set (so a fleet's sidebar order stays its own), else `[project_scopes] order` (and `default`) in stackshot's own file, else none; the suffix after "salamander" is `SALA_BRAND_SUFFIX`, served by `api/config` and put into the served page's markup (`{{brand}}`, escaped), so a reload shows no flash.

Kept (`web/tests/test_scopes_brand.py`, made-up scope names only): with nothing set there are no scopes and no default; the setting gives the list in its order and a default that is a scope (else the first); a line of sala's config file is read when the environment has none; a set `SALA_SCOPES` wins over stackshot's file (order and default included), the file is used when `SALA_SCOPES` is unset, a file without scopes leaves the setting, odd entries (spaces, capitals, paths, numbers, repeats) are dropped, and a changed file is seen without a restart; a session's scope and its project title follow the list; the sidebar groups follow the list order, then `other`, and with none set there is one `other` group; the project form checks a scope against the list when there is one (and its message names the list) and against the slug shape when there is not; `api/config` tells `brand`, `scopes` and `defaultScope`; the served page carries `salamander` or `salamander : <suffix>` (HTML-escaped, read on each load) in the title bar's markup; the suffix is one short line (whitespace collapsed, 40 characters at most); the shipped page, `app.js`, manifest and the unit `Description=` lines name no owner or machine, and `app.js` has no scope list of its own.

Kept (`tests/neutral-defaults.sh`): the three settings are empty by default, are listed by `config print`, and are documented in `config.example` and the README; `suggest_prefix` gives the slug alone with no scopes, otherwise `<scope>-<slug>`: the page directory first when it is a scope (even for a slug that leads with another scope: `lab/work-x` gives `lab-work-x`), then a slug leading with `<scope>-` for a scope other than the default as it is, else the default scope (else the first) in front, even of a slug leading with it (`home-home-ledger`); a slug that equals a scope without a dash, or a longer word such as `workshop`, does not count; a glob in the setting stays a word. `tests/spawn.sh` and `tests/side.sh` export their own made-up fleet for the prefix they assume.

Changed: `web/tests/conftest.py` gives the older web tests a temporary `XDG_CONFIG_HOME` (removed at exit) and a made-up scope list through the environment, so none of them reads this machine's stackshot file; the two older assertions that named the scope list follow that list.

Not checked: the browser side (`app.js` painting the title bar and the scope chips from `api/config`) is checked by reading the script and by `node --check`, not in a browser; `suggest_prefix` has no reader for stackshot's file, so the shell side needs `SALA_SCOPES`.

### `tests/neutral-defaults.sh` (+26 checks), `web/tests/test_owner_name.py` (new, 10) and the suites that asserted the old wording (the owner's name in runtime text becomes a setting, Sun Nov 1st 2026)

What it is: the runtime strings (the text sala sends to sessions, its refusals and notices, the web form's words and hint) read `SALA_OWNER_NAME` (default `the owner`; `lib/common.sh` defaults and exports it, the Python helpers read the environment, sala-web reads the environment and then the config file through `config.owner_name()`). The `[for …]` marker a session's message to a front agent opens with follows the same setting, because the board derives that marker from its own owner setting and the two have to be equal; a fleet whose board calls its owner by a name sets both.

Kept (`tests/neutral-defaults.sh`, made-up name only): the default is `the owner`; set empty it is the default too; `config print` lists it; a config line is read, and `common.sh` exports it so a Python helper sees the same name; `SALA_FALLBACK_WORDS` reads naturally with the default (`the owner's standing pick … until the owner or a session moves them back.`) and with a name; the help snapshot holds no personal name; `config.example` and docs/recycle.md document the setting; a scan over every tracked file of `lib/`, `bin/`, `web/src/`, `mod/` and `contrib/` (the briefing aside) finds no runtime string that holds a personal name. The scan leaves out whole-line and trailing comments in shell, comments and block comments in scripts and pages, and docstrings, and a planted file (a comment, a trailing comment, a docstring, a string) proves it flags the string and nothing else. `web/tests/test_owner_name.py`: default, config line, environment over config, empty, one short line (40 characters), the words a form queues (front, back, side) carry the name, the served page fills `{{owner}}` on each load and escapes it, no placeholder is left, and the shipped page holds no personal name outside comments.

Changed: `tests/lib.sh` and `web/tests/conftest.py` pin a made-up name (`Rowan`), as a config line would, so the suites that assert the full wording (`guard`, `op`, `side`, `spawn`, `parkedq`, `nomaster`, `reauth`, `rename`, `retire-own`, `psets`, `pset-target`, `sets-master`, `flags`, `boardseam`, `settingsapply`, `lanefallback` and the web spawn and side tests) read the name from the fixture; `neutral-defaults.sh` unsets it. The fallback words no longer carry a board id or a date, so `lanefallback.sh` checks the quoted pick instead. `tests/suites.map`'s `neutral-defaults` line was re-measured (the scan opens the shipped files).


Cleaned and reaching every helper (`tests/neutral-defaults.sh`, section "the owner's name is cleaned once, and reaches every helper from the config alone"): `common.sh` keeps only letters, digits, space and `. _ ' -` of the name (at most 40 characters) and falls back to `the owner` when nothing is left, so the name is safe inside the double-quoted strings, provision's `-p "..."` that the remote shell parses a second time, and sed and awk programs. Checked with a name holding a double quote, `$`, a backtick and a command substitution (cleaned; nothing in it runs; provision's PROMPT survives the second parse unchanged), a name of nothing but shell characters (`the owner`), and `O'Neil-Smith Jr.` (kept whole). `SALA_FALLBACK_WORDS` is a default again, so a config line overrides it. With `SALA_OWNER_NAME` unset: `guard.py`, `question.py` (through its hook: the reason starts `The owner declined`, the sentence-start form) and provision's post helper (the `PYPOST` heredoc, run from a copy cut out of `lib/provision.sh`) say `the owner`. `hook pre-tool` run with the name only in a scratch config file and none in the environment carries it into the deny (it does not source `common.sh`), says `the owner` with an empty config, and cleans a hostile name the same way. The scratch folder is `$T` under a locked, trapped `mktemp` with `HOME` inside it. `tests/rename.sh` builds one side mandate with the fixed heading `## Instructions for this conversation` (spawn's heading now) and the rest with the older `## <name>'s instructions for this conversation`: the reason line reads both.
Not checked: the scan reads text, not what runs, so a string built from pieces or read from a file is not seen; lower-case data tags (the owner kind in the provision lines, the board's mover kind and its function names in `board.py`) and one data mapping in `contrib/backfill-job-projects.sh` are left literal by design and are not scanned; comments, docstrings and `contrib/briefing` are not runtime text here; the host names in two messages are a separate setting's job.

### `tests/neutral-install.sh` (new), the neutral test fixtures, and `SALA_HELP_SESSION` (`web/tests/test_scopes_brand.py`, `tests/neutral-defaults.sh`) (a sala installed from scratch names no owner, Sun Nov 1st 2026)

What it is: the last check of the neutral-install series. `install.sh` runs from this checkout into a scratch HOME that has no owner config, and the read-only commands of the installed `sala` and of sala-web are scanned for anything personal. The tests and the runtime text use made-up names (scope names, example domains and profiles, the question board's subject prefix taken from `SALA_DEFAULT_SCOPE`), and the one piece of the web page that was hard-coded, the overview's Get Help chip that opened a named session, is the setting `SALA_HELP_SESSION` (default empty: the chip is not in the served page; a value that is not a session name is ignored).

Kept (`tests/neutral-install.sh`, in a locked temporary directory removed by a trap that is set before anything is created; `tmux`, `systemctl` and `loginctl` are stubs that log and fail, and the run ends by asserting the log is empty and the real sala config is untouched): `install.sh` exits 0, links `salamander` and `sala`, seeds a config identical to `config.example` with no active line and the `compact.tsv`, a second run changes nothing, `--web` copies the three sala-web units; the installed `sala --help`, `lane`, `op`, `job`, `note`, `question` help, `lane --list` and `config` (whose printed neutral values are asserted: shell session `sala-shell`, owner `the owner`, empty scopes, brand, help session, time zone, back directory, master and fleet hosts) and sala-web's `/api/config`, `/`, `/sessions` and `/manifest.webmanifest` (through `starlette.testclient`, with the host name pinned) are scanned for every pattern of the clean-text deny source (the patterns live there and in no suite; a machine with none skips the scans with a notice) (matches counted, never printed; product and repository names are masked first), and with no `SALA_HELP_SESSION` the served page has no Get Help chip and no raw placeholder.

Kept (`web/tests/test_scopes_brand.py`): the Get Help chip opens the session the setting names (read on each load, escaped), is absent when it is unset, and is absent for a value that is not a session name. `web/tests/test_overview_actions.py` checks the markup in the file (the chip between its markers, with the placeholder) and, in a browser, that the chip opens the session `conftest.py` sets (`help-session`, made up). `tests/neutral-defaults.sh`: `SALA_HELP_SESSION` is empty by default, listed by `config print` and documented in `config.example`.

Kept (`tests/boardseam.sh`, section "the subject's scope"): the board subject opens with `SALA_DEFAULT_SCOPE`, else the first word of `SALA_SCOPES` (leading blanks ignored); with neither, the filing is refused before anything is sent, with a log line and an error naming `SALA_DEFAULT_SCOPE`, and the question stays parked for the sweep.

Not checked: the clean-text scan runs only on a machine that has its deny source; the web part is skipped when the machine has neither `web/.venv` nor `uv` (the web CI job runs the app's own tests).

### `tests/retire-verbs.sh` (new, 108), `tests/retire.sh`, `tests/retire-own.sh`, `tests/tmux-exact.sh`, `tests/side.sh`, `tests/lanes.sh`, `tests/models.sh` (`sala retire` split into `retire`, `close-shell` and `forget-row`, Sun Nov 1st 2026)

What it is: `sala retire NAME` did three jobs (end a Claude session, close a plain shell, drop a leftover row) and guessed the session from a registry name or a prefix, with one `--force` for two unrelated bypasses. It is now three verbs with exact names and one flag per guardrail: `retire` (a Claude session; `--id` for a conversation; `--busy`, `--skip-writeup`, `--self`, `--leave-items`), `close-shell` (no Claude in it; `--busy`) and `forget-row` (the session is gone). `sala op` queues all three.

Kept: `tests/retire-verbs.sh` on a private tmux socket and an isolated HOME with the compiled fake claude and a stub for stackshot's items call: each verb's refusals name the verb that does the job, dry and real, with nothing touched (state compared before and after); `--force` refused by all three, naming both new flags; `--busy` skips only the idle check and `--skip-writeup` only the side gate; the items check against a stub that answers items (a mover's counted, a needs-only and a held one not), none, a failure, a hang, garbage and no client, refused with the ids or the reason and overridden by `--leave-items`, in the dry run too; `--id` resolving through the registry; self-retire refused without `--self` and done with it, with no /exit typed into its own pane, also through the queue (refused at queue time without `--self`, queued with it, the marker carrying it) and for `--id` at run time (the op's asker; with `--self` the runner waits for the asker's turn to end, `SALA_RETIRE_SELF_WAIT`, and refuses a pane that stays busy); `--self` from a pane that is mid-turn passes the idle check while a dialog, a child process or another busy session still does not; `close-shell` and `forget-row` dry and real (the session, the map, lane and model rows, the snapshot), the master, the RC session, the caller's session, a shell still running a child and a live name refused; the queue accepting both new verbs with the words rules, the flags reaching the marker, and a no-words call refusing every bypass flag and `--id`. The older suites kept their cases, moved to the new verbs and flags: registry-name lookups became `--id`, the orphan-row cases became a retire refusal naming `forget-row` plus a `forget-row` run, and the exact-target cases of `tests/tmux-exact.sh` run through `close-shell`. `tests/lib.sh` sets an empty-items stub so no suite reaches a real stackshot.

Left out: the real stackshot client (the stub answers in its shape; `docs/stackshot-contracts.md`, interface 25).

### `tests/notice.sh` (new): `sala notice` and the two hooks that deliver it (`lib/notice.sh`, `lib/notice.py`, `hook post-tool`, `hook prompt`)

What it is: a one-time line every live session sees at its next turn, with no relaunch. The suite is plain bash against an isolated HOME: no tmux, no claude, the hooks fed the JSON a settings.json hook gets on stdin, the live sessions registry rows that name the suite's own pids.

Kept: add / list / drop (`--from` required; the text one line of at most 400 characters; `--until` as an epoch, a span or an ISO time; a past or bad one refused; a refusal stores nothing; ids never reused); delivery once per session through both events (the two JSON shapes and the prefix; a second call silent; a session that had it through one event not shown it through the other); two notices in one block oldest first, a later notice alone; a session that started after the notice (the CLI's registry row, then sala's session registry) shown nothing and marked seen; a dropped notice and an expired one never arriving; a subagent's tool call (`agent_id`) delivering nothing and using nothing up; the two fast paths (no notice file, a notice this session has seen) starting no process, proved with an empty PATH and, where `strace` exists, by the one `execve`; a malformed payload, a bad session id, an unusable delivery folder, a garbage notice file and a lock that cannot be taken all silent with exit 0; prune (expired out, a gone session's file out after a day, every file out once no notice is left).

Left out: the settings.json registration of `hook prompt` (provisioning's, another repository), the watch tick's call of `notice prune` (one line, the same verb the suite runs), the wording of the help text beyond the two phrases the snapshot also holds.

### `web/tests/test_card_figures_proportional.py` (new, 5; a lone figure on a card has proportional digits, Sun Nov 1st 2026)

What it is: the Overview's lone figures (the spend and usage cards' `.c-v`, the phone strip's chips, the tabs' counts) were set in tabular digits, which gives a narrow "1" a full-width slot: a card's "$1.11" read as spaced out. They are now proportional; tabular digits stay where numbers line up in a column (the quota rows' percents, the models' and sessions' amounts and shares).

Kept (headless Chromium, else skipped; cards drawn from stubbed answers): the computed `font-variant-numeric` of each class at 1280 and 390 px wide and on the bedrock lane's details page (proportional for the lone ones, tabular for the columns); and the bedrock figure measured against itself, "1111" narrower than "0000" when the page's font has narrower digits (it says nothing on a runner whose font has none).

Not checked: how the tabular columns look beyond their computed style.

### `web/tests/test_search.py` (new, 41), `web/tests/test_search_api.py` (new, 22), `web/tests/test_search_ui.py` (new, 8), `web/tests/test_schedules.py` (the tab list) (the Overview's Search tab, Sun Nov 1st 2026)

What it is: the Search tab finds a word in the Claude Code transcripts on the machine (`web/src/sala_web/search.py`, `GET /api/search`, `static/search.js`). A wrong answer costs a search that reads a file the client named, a match under the wrong agent or a dropped one, a search that never says it was cut, or a page that writes anything.

Kept: over a fixture tree of fake transcripts (its own temp folder, locked while the test runs and removed pass or fail): the query's words and phrases, the range (hours, dates in the page's zone, files older than the range never opened, a file over 1 MiB entered at the range's start), each content box and each agent box and the counts beside them, hook and system notices left out, the snippet's marked parts (emoji included), results keyed on the permanent id across a `/clear`, a rename and a subagent and shown by the current name, the role filled from the registry, stackshot's answer, an alias or `keeper`, else the unknown bucket, an unregistered transcript, a corrupt registry, the 200 cap and its flag, the 20 s deadline (an injected clock), only regular files read, and a digest of the tree unchanged after a search. Through the route: the answer's shape and its size, the switch defaults, hours and dates, sixteen bad requests each a 400 with a sentence, no parameter reaching the file system, a third parallel search a 429, GET only. In headless Chromium (else skipped): the tab and its controls and defaults with no call on open, a real Enter searching, the result rows and counts, a box or chip re-searching, the thinking note, the dates, a result opening the chat with the entry outlined, a snippet with `<img onerror>` staying text, the arrow keys cycling the three tabs, and no sideways scroll at 390 px. `test_schedules.py` now expects the third tab.

Not checked: the click-through for an entry older than the chat's loaded tail beyond its status line; a search over a months-long history.

### `web/tests/test_search_ui.py` (+2: the results page's own query box, Mon Nov 2nd 2026)

What it is: the Search results page has a query box of its own above the When, Agents and Content switches (`#se-query`, `static/search.js`), because on a wide screen the sidebar's box is hidden until the sidebar opens. A wrong answer costs a box that is missing or empty on a reload, a new query that drops the filters, an address that does not follow (or adds a history entry per search), or a box that makes the phone page scroll sideways.

Kept: in headless Chromium (else skipped), over the fake session's transcript: the box is in the markup above the switches and is shown, looks like the sidebar's box (same height and radius) and is filled from the address; an Enter on blanks does nothing (no search, the address unchanged, as in the sidebar's box); an Enter on a new query with tool calls ticked and 1 h picked searches again with exactly those filters, rewrites the address in place (the history length is unchanged), trims the query, and the sidebar's box follows; a switch afterwards keeps the new query; a reload fills the box again; Back leaves the page. At 390 px: the box takes the form's full width, is 44 px high with 16 px type, the page does not scroll sideways, and Enter there searches again.

Not checked: an Enter while an IME composes (the handler returns on `isComposing`; no input method in the headless browser); Ctrl+K on the results page still goes to the sidebar's box, which the existing key test covers.

Changed (the default window is 6 h, Mon Nov 2nd 2026; +2 parametrised cases): a search started from the sidebar's box now opens at 6 h instead of 1 h. `test_a_search_from_the_box_opens_at_6_h_and_an_address_that_names_its_hours_keeps_them`, at 1280 px and at 390 px: Enter in the box leaves only the 6 h chip pressed, `hours=6` in the address and in the `api/search` call and `6 h to` in the summary; an address that names `hours=1` (an old link) opened fresh keeps 1 h in the chip, the address and the call. The tests that clicked the 6 h chip to change the window (a reload and a shared link, the results page's own query box) click 1 h now, and the shared defaults (`DEFAULTS`) and the chip row expect 6 h.

### `web/tests/test_search_ui.py` (+4: the sidebar's box opens its results in a new tab, Wed Nov 4th 2026)

What it is: Enter in the sidebar's search box opens the Search results page in a new browser tab (`static/app.js`, the box's submit handler; `search.js` `boxHash`), so the page and chat in the tab it was typed in are not replaced. A wrong answer costs a search that still replaces the page, a new tab that does not open the search, a search that does nothing where the browser blocks the tab, or a new window in the installed app or on a phone, which lands in Chrome's in-app view outside sala.

Kept: in headless Chromium (else skipped), at 1280 px: Enter opens one new tab at the search page's address, which holds the search with the box's defaults, showing its three results, with `window.opener` cleared; the first tab keeps its chat, scroll, half-typed message, address and history length, made no search call and has the box blurred; a blank Enter opens nothing. At 390 px and in the installed app (the `display-mode: standalone` query answered true in the page, as in `test_back_button.py`): the results open in place, `window.open` never called, no second tab. Where `window.open` answers null: the results open in place. The tests of the results page itself, which start a search through the box, run with `window.open` answering null (they test the page, and the box's new tab is tested on its own), so they follow the in-place path.

Not checked: a real browser's pop-up blocker (headless Chromium lets the tab open from a real key press; the null answer is simulated), a real installed app.

### `web/tests/test_md_images.py` (new, 15; a markdown image of a local file shows inline in the reply, Mon Nov 2nd 2026)

What it is: an agent shows the owner an image by writing `![caption](/abs/path.png)` (or `~/…`) in its reply, and the chat draws it at that spot through `GET /api/md-image/<sid>/<uuid>/<i>/<n>` (`web/README.md`, *What it can and cannot do*, "A markdown image of a file on this machine"). A wrong answer costs a mock-up the owner sees as a path, or the one loss that matters here: a URL that makes this machine read a file the reply never named (the route has no path parameter; the n-th image is read back from the transcript), a link out of the allowed roots followed, a hidden or secret-named folder served, a broken-image icon where a refusal should say why, a page that scrolls sideways at 390 px, or an http image that stopped loading because local paths got their own handling.

Kept: extractor (local images found in order: `<…>` with a space, a title, a `~/` path, parentheses in a name; http, `data:`, `//host`, relative paths, links, fenced and tilde-fenced code and code spans left out); parser (one `localImages` entry and URL per local image, none for a reply without one or a user's text, the http image none); `find_md_image` (the n-th image of the block at i, nothing for a fenced one, a block with none, a missing block, a negative n, a user line, an unknown uuid); `check_image` (png, jpeg, gif served; a dot-folder and `secrets/`, a text file, a script under a `.png` name, a missing file, a link out, a link to a directory outside, a path outside, an svg and a too-large file each refused with its reason; `~` against `$HOME`; `read_sent_image` still answers the file or nothing); a png under the default roots, in `/tmp/claude-<uid>` (skipped when that folder is absent); route (type, `nosniff`, the sandboxing policy, private caching; each unsafe image a 404 with its reason as JSON; past the last image, a fenced one, a user line, a missing block or transcript, a negative n, a query string or path segment carrying a path, and a transcript that names a file outside the roots all 404); page, headless Chromium at 1280 px and 390 px: the image inline in the reply with the tool folds hidden, lazy, at its width and inside the column, no sideways scroll, a link to the full image in a new tab with `noopener`, the caption under it, in order between the text around it; the dot-folder, text-file, missing and symlink cases each one muted "image not shown: <reason>" line with the caption and no image element; an http image still drawn from its URL and untouched; `~/` drawn; an image in a code block left as code; an image that will not decode shows its line, not a broken icon. Every temp folder is made by a fixture that locks it (flock) and removes it in `finally`; the local web server for the http image is shut down in `finally`.

Not checked: a real phone (the width is emulated), the tap opening a new tab, the production service, a file over 15 MB end to end (the cap is checked in `check_image`), and a narration line (it gets the "reply does not name this image" line from the page, not tested in a browser).

### `tests/mq.sh` (new Nov 2nd 2026; the same day: bisect, the merge push, statuses, pause and resume; 285 checks in 35 scenarios; Nov 2nd: the start race; then 312 checks in 37 scenarios: a PR's own failed checks and a conflict with a moved main are refused; then 327 checks in 38 scenarios: the driver re-executes itself when its code changed; then 415 checks in 47 scenarios: replay, the queue on a practice branch from a file; then 417 checks: mode on is open, `ON_OPEN` is `True`; then 484 checks in 56 scenarios: chain mode; then Nov 4th, 485 checks in 52 scenarios: group mode removed, the chain is the only mode)

`lib/mq.sh`, `lib/mq/*.py`, `docs/mq.md`. Kept because the queue will decide what reaches `main`: a lost PR, an entry pushed twice, a driver that never leaves or a call to GitHub nobody counted would each cost more than the queue saves. `tests/mq_scenario.py` builds a locked temp folder (removed in a `finally`, also on SIGTERM) with a local bare repository as origin and real git over it, a fake `gh`, a fake `salamander` (the poller's reader) and a fake `systemd-run` on a fake PATH that answer from files and log every call, and a fake CI that is a function of the pushed tree. The CLI runs through the real verb; the driver runs as the unit would. A crash is injected with `MQ_CRASH_AT=<phase>`; nothing is killed, there is no tmux.

Checked: a PR passes, origin's `main` is untouched, the entry head is one merge commit over `main`, the branch is deleted, and the calls are asserted from the fakes' logs AND the entry record (poller file going twice then finished: 2 GraphQL and 1 check-runs read, 3 poller reads; no poller file and a run pending twice: 3 check-runs reads, the second sent with the ETag and answered 304); git over the remote is counted apart (1 clone, 3 fetches, 2 pushes, 1 ls-remote); a failing entry fails its PR alone and the PR behind it is tested; the newest run of a check wins; a conflict with the PR ahead or with `main` ejects that PR and the entries behind it go on; the snapshot-only conflict hook (resolved; a failing hook, and a conflict on another file as well, eject); a closed, merged, draft, wrong-base and missing PR are ejected at their GraphQL read; a head that moved after the read is ejected; `inflight_max` from main's config, a PR's own copy ignored, the default six (seven PRs, six in flight); an invalid repo config blocks (journaled once, the driver leaves, status, wait and doctor say why) and clears when fixed; GitHub failing (retried, every attempt counted, then given up); no verdict in time; a crash at each of the seven phases, with the lock free, the branch on origin or not, and a fresh driver finishing with one GraphQL read to build and one to recheck, one push of the branch and no invented entry (and a crash with two entries in the chain, both finished); a stale branch of the entry's name; the driver lock (a second driver leaves, `add` starts none while it is held, two `add`s racing never make two drivers, and an `add`, `wait` or `resume` whose `systemd-run` loses the race for the unit says "driver running" and journals `driver_start_raced`, while a failure with no driver alive still says "NOT started"); drop before and after an entry is built; `wait` exit codes 0, 1, 2 and 3; the modes (no file and a bad file refuse; `on` is accepted, and refused only by a copy of the code with `ON_OPEN` set `False`); `status`, `status --json`, the repo from the origin URL, `doctor` (a stale queue branch, a stray worktree, work without a driver); the atomic write and the state path. Not checked: the real `gh`, GitHub and systemd (the fakes stand in).

The merge push, statuses, pause and resume, against the same fakes plus a fake statuses and comments endpoint of `gh`: mode on, reached by queueing in shadow and rewriting the host file (`mq add` accepts it too): three PRs merged in line order, `main` the last entry's head (a fast-forward over the old tip, merge commits in order), six statuses under the context `merge queue`, the call counts of each record; main moved after the verdict (the entry stale and rebuilt once, the entry behind it restacked and not counted, both merged), a PR whose head changed, a PR closed, a PR dropped after its entry was built; a crash after the push (merged with no second push, the entry stacked on it merging next); the deploy lock held (waits, merges when free); a push to main refused by the remote three times pauses the queue and `resume` merges the same tested entry; pause and resume (nothing started, nothing pushed, status/doctor/json say so); a failing status write not stopping the merge; a conflict notifying only in mode on; the rebuild limit. Not checked: flaky reruns, the sweep, the real `gh` and GitHub.

Refusing a PR (`pr_required`, *Which PRs join and stay* in `docs/mq.md`), against a fake GraphQL answer that lists the checks of each PR's head: failed, cancelled and timed-out checks refuse a PR at the join with `refused: a check failed: <name>=fail|cancel` while pending, skipped, neutral, a re-run that passed and the queue's own `merge queue` status do not (and the entries hold only the PRs that were not refused); `pr_required = ["suites"]` holds only that check against a PR; a check that fails while the entry is tested refuses the PR before the verdict counts in shadow (the others stay `tested`, `recheck_ejected` journaled) and in mode on (failure status, ONE comment, the entry stale and rebuilt without it); a PR that merged clean into its entry but conflicts with main after main moved is refused as `refused: conflicts with main (<files>)` in shadow, one that still merges and a snapshot-only conflict the hook mends are not, and mode on meets the same conflict in the rebuild; `pr_required` is validated like the other repo keys.

The driver and a release (`sc_code_reexec`, the driver run from a copy of `lib/mq` in the scenario's folder): unchanged code never re-executes (one `driver_start`, no `code_changed`); a file changed while an entry is testing is journaled once as `code_changed` naming the file, and the driver starts again as a re-exec with the same PID and driver.json, `driver.lock` never free from the change to the second image's start (sampled), the entry finishing under the new image with each phase entered once, one push of the branch and one deletion, two GraphQL reads, no `driver_busy`, no invented entry; new code that fails to import ends the process with the error, one `code_changed`, no loop, the lock free and the entry still in `testing`, and a fresh driver finishing it from its record.

The chain (`sc_chain_*`, *The chain* in `docs/mq.md`): the repo file's key and its defaults (a chain, six in flight, a bad `inflight_max` an error); three PRs stacked and merged in order (each entry on the head of the one ahead, `main` the last head with the merge commits in line order, all three pushed before the first merged, three in flight, the pending status naming what it sits on, two GraphQL reads a PR); the middle PR failing, with entry 1 held unmerged by the deploy lock: failed alone, the entry behind it restacked (not counted as a rebuild) and built again on entry 1's head without the failing PR, one failure comment, the other two merged in order; the first PR failing sending both behind it back; a conflict with the PR ahead ejecting it by name and the next PR landing on the one before; a dropped PR ending its entry at once; `inflight_max = 2` holding two entries testing (a fake CI kept open by a file) and the third starting only after the first is done, the default of six holding six of eight; shadow merging nothing. Not checked: the real `gh` and GitHub.

Group mode removed (`sc_chain_config`, `sc_retired_keys`, `sc_legacy_group_state`, Nov 4th 2026): `queue_mode = "chain"` and an empty file are silent; `group_max` and `bisect` are not errors, each is one warning that names the key and says to delete the line, they are not kept in the config, the queue still tests the PRs one entry each with `inflight_max` beside them honoured, the journal has `repo_config_warning`, `mq doctor` warns and exits 1 and is all ok once the lines are gone; `queue_mode = "group"` blocks the queue with a message that names the fix (the PR waits, nothing is fetched, status says BLOCKED, wait exits 2, doctor exits 1) and the next driver builds once the file says `chain`; a replay file's rules take the retired keys without an error. Records an older version left, written by hand into a real state folder: a two-PR group pushed and testing, a finished group in the history and a PR waiting behind (the driver retires the old record as `restack`/`stale`, journals `legacy_group_retired`, builds each PR again as an entry of its own numbered after the history, counts no rebuild, cleans the branch and worktree, leaves the finished record, and status and doctor work on the mixed history); a bisect parent with two halves (all three retired, the PRs built again); a two-PR record in `merging` whose head was already in `main` (merged as it always was, no second push, nothing retired, nothing rebuilt).

Replay (`sc_replay_*`, 9 scenarios, *Replay* in `docs/mq.md`): with the host key `replay` the PR facts come from a file though the fake GitHub says MERGED or CLOSED (the PRs join, no GraphQL call, `replay_facts` journaled twice per entry), origin/main's rules file may be garbage and is never read, heads are fetched by sha (one on no branch of origin, one that `refs/pull/N/head` does not hold) and the entry tree shows it; a retired `group_max` in the rules is accepted; a PR the file lacks is `pull request not found`, a recorded MERGED, draft or failed check and a sha origin lacks eject with their reasons; a base outside `practice/` or a prefix outside `queue/practice/` blocks the queue before anything is fetched (status, wait, doctor say so); every kind of bad file (unknown key, bad rules value, short sha, bad bucket, not JSON, missing, relative path) is refused with its message; mode `on` is refused, no mode is shadow, `merging()` is false, `mq_git` refuses a push or delete outside `queue/practice/`; a run with a failing PR, a refused PR and a conflict makes no status or comment call and, by a `pre-receive` hook on origin, touches only `refs/heads/queue/practice/` refs; the unit is `mq-<slug>-<run>-<case>` for add, wait and resume; `ci = skip` ends at `built` with no push and no GitHub call, the PRs `tested (CI not run)`, wait exit 4; `mq doctor` of the real queue ignores a `queue/practice/` branch and a replay's lists only its own prefix.

### `web/tests/test_project_groups.py` (new, 9), `test_new_session_projects.py` (+1), `test_new_session_scope.py` (changed): a project is a page whose type is `project` (Mon Nov 2nd 2026)

What it is: the sidebar's project groups and the New session form's project box both read one field, the page's frontmatter `type`. A group exists only for a `type: project` page; a session whose agents map sits on a sub-page or a note page is grouped under its nearest parent by slug prefix that is a project, and one with none stays in `Unregistered`. The box lists only the rows of stackshot's project list whose `type` is `project`. What a wrong answer costs: a note page or a sub-page growing a group of its own next to its project, a project's sessions vanishing into `Unregistered`, the sidebar and the overview disagreeing, an empty sidebar when the pages checkout is missing, or a note page offered as a project to start a session in.

Kept: `nearest_project` (the page itself, one and two levels up, the nearest wins over the topmost, a note is not a prefix match, the directory alone is no page); `group_sessions` and `overview_rows` with a type table (a `type: project` page groups, a sub-page's and a deeper note's sessions roll up to the parent, a page with agents but no project type gets no group, a page the checkout lacks is `Unregistered`, front agents first inside a rolled-up group, the session's own `project` is the group's); without a table the roles' projects are the groups, as before; a side session's record rolls up too, and one that leads to a note page with no project above it stays `Unregistered`; `page_types` and `PagesCache.types()` over a made-up pages folder (quoted and capitalised types, a page with no frontmatter, a redirect stub, a README, a folder outside the page directories) with the form's own page list unchanged, and `None` for a missing or unset checkout; the two endpoints (`/api/sessions`, `/api/overview`) over a made-up pages folder, and with no checkout; `clean_projects` drops a note, a sub-page type, no type and a null type, listed or hidden, keeps `Project` in any case. Changed: the two browser tests that expected a disabled "note page, cannot be listed" row now expect no such row (the fake stackshot still sends one); the retired-project test gives its rows `type: project`.

Not checked: the real pages checkout, the real stackshot's rows, a project created a moment ago whose page has not reached the checkout yet (it shows as `Unregistered` until it does).

### `tests/prwatcher.sh`: new, 41 (Wed Nov 4th 2026)

The PR-watcher cleanup job (`lib/pr_watcher_cleanup.py`, `systemd/sala-pr-watcher-cleanup.{service,timer}`, *PR-watcher cleanup* in `docs/units.md`). Kept because the job
DELETES things on the signed-in Claude account on a timer: a task deleted that was not finished (a recurring routine, a watcher whose pull request is still open, another
account's task), a creator asked twice, or a pass that deletes on the strength of a failed lookup would cost work that cannot be got back. `tests/prwatcher_scenario.py`
runs the job as its own command in a locked temporary folder (removed on every exit, pass or fail) against a fake API (a local http server on 127.0.0.1 serving the task
list in two pages, the sessions and the delete), a fake `gh` that answers a pull request's state from a file and a fake message command that logs what it was asked to
send; the clock is injected (`SALA_PRWATCH_NOW`), so 24 h costs nothing. Checked: a fired-and-off task of an archived, a missing, a not-connected and an unnamed session is deleted
at once with a log line carrying the id, session, pull request and reason in the `SALA_TZ` zone (local time when unset), and nobody is messaged; a second pass finds nothing; the requests carry the bearer, the beta header and
the organization, and the token is in no log, state file or output; a live creator is asked once (the message names the task and says when it goes anyway), nothing is deleted
at an hour or at a minute short of 24 h, nothing is asked twice, and the task goes just past 24 h from the ask; a creator that deletes it first leaves no call and no record; a
message that cannot be delivered is tried again next pass and, never delivered, the deletion comes 24 h after the task was first seen done; a not-yet-fired task with a merged, a closed or a
merged-and-closed pull request, or an archived session, goes, and one with an open pull request (alone or beside a merged one) stays unlogged; an active task is untouched; a task switched off
that never fired and another account's task are left alone and said once (the next pass adds no line); a recurring routine and a one-time task that names no pull request are not even logged;
a failed list, a failed session lookup, a pull request GitHub cannot answer for and a failed delete each leave their task and exit 1 while the others go on (and the failed delete is tried again next pass);
a delete answered 404 counts as done; a list in two pages is read whole; `--dry-run` deletes, asks and writes nothing; an expired token or no sign-in touches nothing and calls no API;
`--only` looks at just the named task; an unknown flag or a bad `--only` is usage, exit 2; the job leaves nothing in `TMPDIR`. Not checked: the real API, the message reaching a real cloud session through stackshot, systemd running the unit.

### `tests/machinefollow.sh`: new, 58 (machine-follow, Wed Nov 4th 2026)

What it is: machine-follow (`lib/machine-follow.py`, the four units `systemd/machine-follow.{path,timer,service}` and `machine-follow@.service`, *machine-follow* in `docs/units.md`) is the
dispatcher that keeps the machines it drives level with the machine it runs on: the stackshot and salamander commits, the Claude CLI, an installed knowledge-base build. Its test
is in the scenario style this repository uses for a lib script (`tests/machinefollow_scenario.py`, plain asserts, a locked scratch folder
removed in `finally`). Kept because a wrong answer here costs the owner a machine that is not brought level when something it follows changed, or one brought level every 10 minutes
(an ssh each time), a slow machine holding up a quick one, a state file that claims a follow that did not happen (the machine then looks current in the Machines tab and is not
followed again), or a failing step read as a skip.

Checked, under made-up machine names: the data file (the shape, nine kinds of wrong entry each named in one line with exit 2 and nothing written, a `before_command` that is not a
list of strings, the setting that finds the file in its three forms and its order, a missing file one line and exit 2); the units against the script and the data (the four paths the
path unit watches, the timer, the `ExecStart` lines, no `[Install]` on the template, `TimeoutStartSec=3h` above the largest step plus the settle wait); the first run (every
machine in file order, each with its own limit, the state in the `SALA_TZ` zone); nothing changed runs nothing; each followed thing (stackshot, salamander, claude-cli, a knowledge-base build) making only the
machines that follow it due; the catch-up; `--host`, `--force`, `--dry-run` (nothing started, run, probed or written) and the wrong host (64); one machine's lock; the dispatcher
starting only due instances and running no step, probe or wait, and leaving an active instance alone and a machine held back by its retry; the real `systemctl --user is-active` and
`start --no-block` calls against a stub; the settle rule (60 s still, ten minutes at most, per knowledge-base follower only, the line naming the host it runs on); 75 as a skip, an
unreachable machine as a skip, any other code as a failure of its own instance only; the state file and the attempt file (success writes one, a skip or failure keeps the old
one; `retry_minutes`); both steps of one entry always running, the worse result, the first capped at 20 minutes and by the entry's limit; the real runner (`~/`, a kill at the limit
with its whole group, exit codes, 127) and `main` with it; the real fingerprints against throwaway git repositories and files; the real script as a command with an isolated HOME
(the data file found by the config line, a missing one, the wrong host, a dry run writing nothing).

Not checked: a real ssh probe or step, a real systemd run (the units are read as text and `systemd-analyze` is not run), the real machines, the real data file (it is the
owner's, outside this repository, so the largest `timeout_minutes` against the template's `TimeoutStartSec` is checked here against a made-up 150 minutes only), the step scripts
(they live beside the data file), and the web UI's reading of the records.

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

### `web/tests/test_schedules_swr.py` (new, 7), `web/tests/test_schedules.py` (+13, 3 changed): the Schedules tab opens at once from the last reading (Wed Nov 4th 2026)

What it is: `GET /api/schedules` no longer asks systemd on every open (one `systemctl cat` per unit); it is served the way the lane cards
are (`swr.py`, `schedules.SchedulesCache`): the last reading at once, a new one read in the background once it is 30 s old, the page following up while the answer says
`refreshing` (`web/README.md`, *Schedules*). The unit files are read with one `systemctl cat` per scope. Kept because the tab is opened to look at, so a wrong answer costs a tab
that waits again (the reason for the change), a read started per request (a page polling would pile up systemctl runs on the machine), a failed read that blanks the table or
puts an exception's text on the page, a unit file cut at the wrong place (a job shown with another job's lane or schedule, or flagged for a lane it has), or a refresh that
redraws the table under the owner's hand.

Kept (`test_schedules_swr.py`, a fake collector that counts its reads, can be held on a gate and can fail; no systemd, no process, no file): the first request after a restart
answers `pending` + `refreshing` at once and the read runs; a later request gets the stored reading in under 100 ms while a held read runs behind it, two requests start one read,
and the new reading replaces the old one when it lands; a reading inside its 30 s is not read again (twenty requests, one read); a failed read keeps the last reading (same
`fetchedAt`) with `error` and `errorKind`, without the exception's text, waits before the next try and heals on the next good read; a first read that fails stays `pending` with the
error; `?fresh=1` makes the reading due at once and still answers at once, and a second one while it runs starts no other; the reading is memory only (no file in the state folder).
`test_schedules.py` (the fake machine's `systemctl cat` now takes several units, prints a symlink's header as `# <file> -> <target>`, adds drop-ins, skips and fails on a missing
unit): four timers are read with one `cat` call; the rows from the batch equal the rows from one `cat` per unit (the fallback, with drop-ins, a note, a plain file, a rendered
unit); a unit the batch does not return is asked alone and the others keep their text (their lane and project, the missing one flagged); `split_cat` cuts at each unit's own
header, a drop-in's header and a comment that looks like a header do not start a unit, a unit with no header is left out; `cat_units` asks alone for a unit without a unit file
and for one that shares another's file, and reads a unit named twice once. In headless Chromium (else skipped; the answers of `api/schedules` are a stub that hands out a list in
turn): the stored reading is drawn on the first answer and replaced when the second lands, and the page then stops asking; a `pending` first answer shows *Reading the timers…*
and then the table; a new reading keeps the sort and the *Flagged only* box (the filtered rows are the new reading's) and the scroll position; a repeated reading (same
`fetchedAt`) leaves the very same row nodes in place; Reload asks for `?fresh=1` and shows the new reading; a failed refresh keeps the table and says so without the error text;
leaving the tab ends the follow-up. Changed: `test_the_api_returns_what_the_collector_returns` waits for the background read and expects `fetchedAt`; the static check of the page
now allows the one follow-up timeout (cleared when the tab closes) and no interval, and `load(true)` for Reload; `test_the_api_runs_the_collector_at_each_request` is gone (nothing
is read at each request now; `test_a_reading_inside_its_ttl_is_not_read_again` and the `fresh` test take its place); the packaged-unit test checks that no `cat` names a hidden unit.
A check that broke on purpose: redrawing on every answer fails the repeated-reading test.

Not checked: a restart of the real service behind the proxy and a real phone (the width is emulated).

### The app icons are stackshot's recipe: `web/tests/test_installable.py` (+6), `web/tests/test_theme_contrast.py` (1 changed, 1 new) (Wed Nov 4th 2026)

The app icons were a white `>_` on the sala orange; they are stackshot's now: its dark tile (`#1f1f21`) with its orange (`#f0a06a`) as the `>_` glyph, at stackshot's heavy line (4 of 32). A wrong answer
is an icon that is not the pair of stackshot's (the old orange or white left in a PNG or a tab icon), a launcher icon with a transparent corner where it must be opaque, or a glyph whose
underscore runs into the chevron at 16 px. Kept (`test_installable.py`, the PNGs decoded with the standard library alone, since Pillow is not a dependency): the generator's two constants read from
`tools/make_icons.py` are `#1f1f21` and `#f0a06a`; each of the four icons has the stated size, opaque corners for the two full-bleed ones (the maskable and Apple's) and transparent corners for the two
rounded ones, the tile colour at an interior pixel above the glyph, and a few percent of its pixels near `#f0a06a`; both inline tab icons hold the generator's tile and glyph colours and the stroke weight of 4.
Changed (`test_theme_contrast.py`): the old-palette check no longer lets `#d97757` stand in the two pages (the tab icons do not hold it any more), and now also looks for each old colour as it is written
inside a data URI (`%23d97757`); new, the two tab icons each hold the tile and the stroke colour and no white stroke. Not covered, and why: how the glyph looks at 16 and 20 px (judged on a contact sheet
by eye: the underscore starts at x=18, not 17, so the heavier line leaves a gap), and a launcher's own mask (the maskable icon's safe zone is by construction in the generator).

### The accent and the links are the icons' orange, running stays blue: `web/tests/test_theme_contrast.py` +38 pairs, +1 test, 166 in all (Wed Nov 4th 2026)

The page's accent and links were stackshot's blue; they are the app icons' orange now (`#a34a14` light, `#f0a06a` dark; `--accent-text` white on the light one, the panel's dark on the dark one), and a
running runner on the Machines tab keeps a blue of its own (`--run`, `#1f5bc4` light, `#7fb0ff` dark). A wrong answer is a link, a ring or a count whose orange reads under 4.5:1 on a surface (the
tightest is the selected row in the light theme), words on an orange fill that cannot be read, a running runner that turned orange (a status mistaken for an action), or a `--run` that is the accent
or a lane's blue. Kept: the accent, the link and `--run` as text on every page surface and the selected row, in both themes (30 pairs, the link's one new), the accent and `--run` on their own 12% tints (8), 158 measured pairs in all, and
`--accent-text` on `--accent` as before; the accent, link, accent-text and `--run` values spot-checked in both themes; `--run` a blue (its blue channel the largest) and neither the accent nor a
lane's blue; the three Machines rules (the Running tile, the dot, the word) reading `--run` and neither `--accent` nor `--link`; the token sets of the two themes still equal (so `--run` is in both).
Changed: the front-badge test no longer demands that `--call` differs from the accent in the dark theme (the two are the same `#f0a06a` there; in the light theme they still differ), and the palette
spot check holds the new values. The browser tests that measure computed colours (unread count, header badges, lane pill, board items, For you, shell drawer, Machines, overview columns, chat links)
were run unchanged and pass. Not covered, and why: that orange reads as an action and blue as a status to a person (by eye), and an orange accent next to the
orange front badge and metered lane (told apart by place and shape, not by colour).

Update (Sat Nov 7th 2026): the `--run` token and the checks above that name it (its text pairs and 12% tint, the blue test, the three Machines rules) left with the Machines tab's runners section; the accent and link checks stay.

### One orange in the whole app: `web/tests/test_theme_contrast.py` +3 tests, 2 changed, the pair list one name changed (Thu Nov 5th 2026)

The orange is stronger and there is only one: `#ad4608` in the light theme and `#ec8a47` in the dark one, for `--accent`, `--link`, `--call` (the metered lane, the front badge's fill, a pending update),
`--role-front-text`, the `/v2` layer's copies of the accent and the terminal page's fallback. Before, the light theme had three near-oranges (`#a34a14`, `#a44d1b`, `#944312`) and the dark one a lighter `#f0a06a`. The app icons and the two inline
tab icons keep `#f0a06a`, and the amber statuses (`--busy`, `--warn`, the yellow lane) stay. A wrong answer is an orange left in a page file that is neither of the two (an old value in `style.css`, a rogue
faint orange in a rule, a copy in the `/v2` stylesheet, a hex in a script), the icons' orange outside an icon, or text on the orange under 4.5:1. New: every colour in the orange band (hue 15 to 40 degrees,
saturation above 40%, read from hex, rgb and hsl forms, 3- or 6-digit, and the `%23` form) in `static/` and `v2/` (css, html, js, py; the inline tab icons cut out first) must be one of the two oranges or an amber on the
allow-list by name (`#a16207`, the light theme's yellow lane, with its reason); both oranges and the allow-listed amber must still be in use (so a dead allow-list entry fails); `#f0a06a` appears in the two tab icons and `tools/make_icons.py` and nowhere
else; the scan itself is tested on `#f0a06a`, `#A34A14`, `rgb(240 160 106)`, `hsl(24 80% 60%)`, `#e82` and `%23c96442`, which it must find, and on a blue, `#e3b341` and a grey, which it must pass. Changed: the palette spot check and the accent
test hold the new values, and the "front and metered use `--call`" test no longer asks that `--call` differs from the accent (it is the same orange now). The light front badge on its 20% tint measured 4.10:1 with the new orange,
so its fill is the orange at 12% over the page now (4.61:1 light, 5.94:1 dark; the pair is named `--role-front-text on --call 12%`), in `style.css` and `search.css`, and the layout test holds the 12%. The other pairs hold: the orange as text
on the tightest surface, the selected row, measures 4.68:1 light and 5.50:1 dark; white on the light orange 5.74:1, the panel dark on the dark one 6.50:1. Not covered, and why: how the stronger orange looks to a person (by eye).

### The item count button, its sheet and the Overview's red count are removed: `web/tests/test_board_items_ui.py` rewritten (7), four files deleted (Thu Nov 5th 2026)

The item count button in the title bar, the items sheet it opens and the red count in the Overview's Agents
table (which opened the same sheet) are removed: open items are read on the board, not on this page. The New session form's board item picker reads the same data and stays (`api/board-items`, `board.py`,
`sdItemRows` in `app.js`); so do `foryou.py`, `/api/for-you*` and `test_foryou.py`, a stackshot interface whose page was inside the sheet. A wrong
answer is a leftover of the three on the page (a button with no sheet behind it, a count that opens nothing, a stylesheet rule or a history layer for a sheet
that is not there), a picker that lost its items with the sheet's code, or a header that folds Shell, Reload or the status badge for room a deleted button
no longer takes. Deleted with what they covered (`test_board_items_waiting.py`, 9 tests: the sheet's rows, waits and tags; `test_sheet_lists.py`, 8: the
three lists; `test_foryou_ui.py`, 12 and `test_foryou_hidden.py`, 2: the For you section and its hidden flag). Kept: `test_board_items.py` and `test_foryou.py`
(the server side, unchanged). New (`test_board_items_ui.py`, headless Chromium, 7 tests): the sources (markup, `app.js`, `sessions.js`, `shared.js`, the stylesheets) and the /v2 layer's rewrite of them hold none of the
button, sheet or count's names or classes; the one reader that stays (`loadBoard`, `sdItemRows`) is still in the script; a session with open items has no button in the title bar and its Agents table row no count, on `/` and `/v2/`; the sidebar rows carry no board count; the New session
picker still lists the items of the running sessions, newest number first, with the owner in brackets, and opens with them; and the page still asks for the board once a minute and not sooner. The module is still the shared harness
about 25 other browser tests import (`wait_for`, `stub`, the fakes). Changed: `test_back_button.py` (32 pass; the sheet-layer tests removed, the drawer's kept, an old
`{sheet: ...}` history entry read as no layer), `test_header_fold.py` (8), `test_header_hover.py` (7; the ⋯ menu alone), `test_header_layout.py` (38; the cluster
without the button, and the 360 px name room about 234 px, not 181), `test_new_session_page.py` (`placePopover` is gone), `test_v2_design.py` (the script pass
touches four anchors, not five). Also run, unchanged and passing: `test_v2_layer.py`, `test_v2_browser.py`, `test_theme_contrast.py`, `test_side_sessions.py` and the New session, sidebar,
header-menu, shell-drawer, search, unread-count, project-group and parked-session browser tests. Not covered, and why: how the bar looks without the button on a real
phone (judged on 360 and 390 px screenshots), and the unused `--waiting-text` colour variables, kept because `test_theme_contrast.py` still
measures them.

### The color tool: `web/tests/test_colortool_wiring.py` new, 30 (replaces `test_colortry.py`); `test_colors_combos.py` docstring only; `test_theme_contrast.py` 1 exemption changed (Thu Nov 5th 2026)


The temporary floating color button is gone. The panel is stackshot's shared tool, `static/colortool.js`, pinned in sala byte for byte (its sha256 in `static/colortool.js.sha256`, pinned with `web/tools/pin-colortool`); sala's part is
`static/colortool-sala.js`, and the button is the last thing in the side panel (`#side-colors`) (`web/README.md`, "The color tool"). The saved list is one list on the account, held by stackshot and reached through sala's server
(`web/src/sala_web/colors.py`, three `/api/colors/combos` routes); it is permanent.
A wrong answer is a pinned copy edited by hand or drifted from its sha file; a script missing from one of the three pages (the main page, `/v2/`, the full-size terminal), loaded twice or in the wrong order, or the button started on the terminal page; a
stored look applied after the body is drawn (a flash on first paint); a floating button back in the corner, a button anywhere but last in the side panel, or one over the composer; a panel that does not fit 360 px, opens downward past the window or cannot be scrolled; a field that moves
a variable of another field or leaves one out; a pick lost on a reload or left behind by Reset or the Original orange theme preset (any inline property, the four shifted surfaces, `--dis-op`, the status-bar color); a stylesheet that reads a new variable without a fallback (the page would change with the
tool absent); the idle Send button still faded by opacity (brown) with the disabled pair set, or changed without the tool; a look stored by the earlier try-out that stops loading; the light theme recolored by a dark pick; a token or the sender label in the browser; a body that is not the name
and the 14 colors reaching stackshot; a stackshot failure that breaks the panel; a cached list.
`test_colortool_wiring.py`, text checks: the pinned `colortool.js` matches its sha file and starts with its `/* colortool vN */` line; `pin-colortool` copies a file verbatim (CRLF, a tab, no final newline), writes the sha file, leaves no temporary file, and refuses a file without the version
line or a missing path, leaving the pinned copy as it was; both scripts are served at `/static/` and `/v2/static/`; each page carries the two script tags once in the head, the tool first and after the stylesheets and theme-color metas, only `index.html` calls `SalaColors.init()` (last in the body, after `app.js`),
and `#side-colors` is the last element of the side panel after `show-back` and `side-note` and absent from the terminal page; `colortry.js`, `test_colortry.py` and the old wording are gone (the storage key keeps its name); the wiring's `onApply` returns in the light theme (where the tool calls it with nothing resolved) after putting the status-bar meta back, and `cfg.text` holds only keys the pinned tool reads; the settings in the wiring (`storageKey`, `gate: "warn"`, mount, address, the
variables of each of the 14 fields, the four shifted surfaces), the wiring makes no request, token or storage call of its own, the tool has one `fetch`, no XHR or beacon, and the panel's alias tokens (`--card`, `--line`, `--fg`, `--mut`, `--ibd`, `--ifill`) point at sala's and share no name with a sala token;
the `.ct-prev` rules in the wiring repeat the declarations of the front badge, the overview tag and the "max" tag that `style.css` and `sessions.css` scope to a page region; every read of `--accent-solid`, `--accent-on-solid`, `--label-bg`, `--label-fg`, `--label-bd`, `--dis-bg`, `--dis-fg` and `--dis-op` has a
fallback and none is declared in a stylesheet; the disabled rule of the Send button falls back to the shipped colors and the 45% fade. Browser checks (headless Chromium): at 360 x 740 and 1280 x 800, on `/` and `/v2/`, with two saved combinations: one button, in the side panel, in the flow, under "Show all sessions",
at the very bottom, no fixed element of the tool before it is opened; the open panel is in the body, above the button, inside the window, with no sideways scroll, scrolls, its last button can be reached; Escape closes it. At 390 px: the Sky preset, a card pick and a page background pick set exactly their
variables (the card's four shifted surfaces moved by the same step; the disabled pair with `--dis-op: 1`; the dark status-bar meta only, the light one untouched) and are stored as the fields that differ from the unset value; a reload applies them before the panel is opened; Reset and the Original orange theme preset leave no inline property of
the tool's, restore the status-bar color, the page background and the faded Send; the idle Send is exactly the disabled pair at opacity 1 while a preset holds it. With nothing set and the fields unfolded, the five fields that follow others (`labbg`, `labfg`, `labbd`, `disbg`, `disfg`) show the values the wiring's `shipped()` gives (the solid fill, the text on it, the solid fill, and both at 45% over the card) and say "shipped"; setting the card, the solid fill or the link color turns exactly the rows that follow it to "follows the others", and Reset puts all five back. A look stored by the earlier try-out is applied in the head, before the body, with the meta, and is read not rewritten; in the light scheme there is no button, no script error, the dark status-bar meta is as shipped and the
stored dark look is not applied, and a `data-theme` set on `<html>` shows and hides it at once; the terminal page applies the look and has no button and stays black; with `colortool.js` blocked the page loads as shipped. With the fake stackshot: the list is listed (and read again on each opening, a row that is not a
whole combination left out), applied, saved from a name typed in the panel (no `window.prompt`; the browser sends only the name and the values), replaced under the same name in another case, deleted after a second press; the browser's requests carry no token, `Authorization` or sender label and no picked color outside the one
save. With stackshot answering 503, not listening, or no token on the machine, the panel says why without a token or address, and the presets, fields, Reset and a failed Save still behave.
`test_colors_combos.py` (the routes against the fake stackshot): the list is stackshot's and not cached (a row added by another page shows at once), rows that are not rows are left out; a save forwards the trimmed NFC name and the 14 lowercase colours with the sender set by the server, and a `sender`, `id` or any other field from the browser is a 400
that never reaches stackshot; a name that is empty, blank, over 40 characters, with a newline, NUL, zero-width space or direction override, or not a string is a 400 on `name`; values with a key short or over, a non-hex, a 3-digit hex, a number, null, a list or a string are a 400 on `values` or the key; the same name in another case replaces in place; delete sends the id with the sender,
an unknown id is a 200, a bad id a 400; a body that is not JSON, not an object, another content type, another origin or over 16 KB is 400, 415, 403, 413; stackshot's 400, 403 (field `sender`), 409, 413 and 415 pass through with their sentence and field, an unlisted field becomes null and a long sentence is cut; a 503, 500, 404 or plain-text answer, an answer that is not the list, stackshot not listening
(502), no token or address (503) and a refused token (502) each give `{error, field}` with the right status and neither the token nor the address in it.
Changed: `test_theme_contrast.py` skips the one file `colortool.js`, by name and with the reason "pinned shared source of stackshot's color tool: its presets hold their own hex values", in the orange scan and the icon-orange scan, and the front badge's search twin and the header layout test expect the tint mixed from
`var(--accent-solid, var(--call)) 12%`. Not covered, and why: a coarse pointer (headless Chromium does not report one), the browser's own color dialog (the picker's `input` event is dispatched), the installed app's status bar (the meta is checked, the bar is not), the panel's own texts and layout inside (stackshot's file, tested there),
stackshot's real storage, 4 KB limit and contrast-free save (the fake only answers what it is told), and how the colors look (by eye).

### The dark theme's orange is `#f0a06a`: `web/tests/test_theme_contrast.py` 5 changed (Thu Nov 5th 2026)

The one orange of the dark theme moves from `#ec8a47` to `#f0a06a` (the value of the app icons): `--accent`, `--link`, `--call` and `--role-front-text` in the dark blocks of
`style.css`, the `/v2` layer's dark `--accent`, `--link` and `--acc`, the terminal page's fallback in `termclip.css` and the color tool wiring's fallback table. The text on an accent fill stays `#1f1f21`; the light theme
(`#ad4608`) is unchanged; the idle Send's disabled pair is not stored anywhere, it is the solid and its text at 45% over the card, so it follows. A wrong answer is a dark rule that still holds `#ec8a47` (a link, a ring or a
count of the old orange next to the new), or a dark orange that no longer reads: `#f0a06a` measures 8.56:1 on the page, 7.79:1 on the card and 6.60:1 on the selected row, and `#1f1f21` on `#f0a06a` 7.79:1.
Changed (`test_theme_contrast.py`): the palette spot check, the accent and link check, and the set of allowed oranges (`#ad4608`, `#f0a06a`) hold the new value, so a leftover `#ec8a47` in any page file now fails the orange scan;
the scan's own test finds `#ec8a47` (and `rgb(236 138 71)`) as a stray orange and passes the two oranges. The test that kept `#f0a06a` inside the tab icons and nowhere else is rewritten, since the dark
theme uses the same value: the two tab icons and `tools/make_icons.py` still carry it, and the dark `--accent` and `--link` equal it while the light accent does not. This supersedes the two earlier entries' statements of `#ec8a47`
and of the icons' orange being used nowhere else. Not covered, and why: how the lighter orange looks to a person (by eye).

### `tests/backlane.sh`: new (Thu Nov 5th 2026)
The back agents' lane rule (docs/lanes.md, *The back agents' lane rule*). Fakes only, in an isolated, locked and removed HOME: a saved sala-web usage answer (`quota-subscription-1.json`) and a limit-watch state written by the test, a fake `salamander` that records `op …` and applies a `lane <lane> <sessions…>` move to `lanes.tsv`, a `tmux` that answers `has-session` from a list, and the real `lane_check` with one lane the test marks not ready; no real operation, lane move, network or tmux server. Covered: the rule is off by default (a 95% reading queues and writes nothing; `watch --back-lanes --dry-run` says it is off); nothing moves at 0, 50 and 89%, on a two-hour-old reading, a failed one (`errorKind`), a missing or unreadable file, a window already over, an answer with only a model-scoped weekly limit at 99%, or with the home lane dormant; step 1 at 90% queues ONE `op lane aws-platform <names> --from sala-watch --words <the rule's words>` naming the live back agents on the home lane (one on a model only that lane runs included) and not a front agent, a side session, an agent on api, an agent with no tmux session or a job-named session, leaves their lanes and the default lane as they were, writes the lane log, and a repeat tick or the same window again queues nothing; step 2 moves them to bedrock once for a workspace or credit stop on aws-platform after the move, not for a stop on another lane, of the rate kind or from before the move, and leaves an agent on such a model with one notice naming it; step 3 sends every back agent in the order home, wherever it stands, on a fresh under-90% reading of a later window, once, and not on the same window, a reading at 95%, a stale reading or a dormant home lane, leaving the api and front agents alone, and the next window can start the cycle again; no queued operation is a job or an exec and `lane-default` is never written; an operation the queue refuses gives one notice and the next tick a quiet line with the rule's lane unchanged, then moves once the queue takes it; a target lane that cannot launch gives one notice per window and nothing is queued; with no live back agent the rule's lane still advances without an operation; the reading's refresh (a stub `curl` stands for sala-web: a missing or older-than-half-the-max-age answer is asked for with one plain GET of `<url>/api/quota`, `-fsS --max-time 5`, no header or token, and the step then fires on the refreshed file; a failed call, or one that writes nothing new, leaves it stale and nobody moves; a second tick within `SALA_BACK_LANE_REFRESH_EVERY` does not ask again; a young reading, a dormant home lane, `SALA_BACK_LANE_REFRESH_URL=off` and a socket that is not there make no call; an older-than-half but still valid reading is used when the call fails; the default is sala-web's socket under `XDG_RUNTIME_DIR` (`--unix-socket … http://localhost/api/quota`) and `SALA_WEB_SOCKET` moves it; `--dry-run` says it would refresh, asks nobody and writes nothing); `back_lane_spawn_lane` and `spawn --dry-run` (a stub page check) name the rule's lane for a back agent while the rule has them off home, and not for a front agent, with `--lane`, with the back agents home, with the rule off, or with the rule's lane dormant or not ready; `watch --back-lanes --dry-run` prints "would: step 1/2/3" and queues nothing and leaves the state file as it was. Not covered, and why: a real lane move through `sala op` and the switch (`tests/lanefallback.sh` and `tests/lanes.sh` cover the machinery the rule queues into); sala-web's real answer to the GET (`web/tests` cover the route and the file); a model change on bedrock (the rule leaves such an agent where it is and does not change a model).
Changed: `lib/watch.sh` adds the lane a stopped pane runs on (`rlane`) to the limit watch's state (`docs/stackshot-contracts.md` version 35, interface 12); `tests/stackshotshape.sh` checks that each stopped pane carries it, and `tests/limitwatch.sh` passes unchanged; `SALA_LIMIT_STATE` can be set by the environment.

### The back agents' lane rule counts a row with no role: `tests/sessions.sh` (phase 5) and `tests/backlane.sh` (new cases), `tests/retire-own.sh` (one case)

The rule used to take only registry rows with role `back`, and most live sessions had none (imported, adopted or bare-spawned rows), so most of the background agents stayed on the home lane. Now `sala sessions tag --auto` and the registry reader `back-names` give a row its role from stackshot's project record (interface 20), the watchdog tick fills the registry, a bare spawn does it for its own name, and the rule counts from `back-names`; a catch-up moves an agent the step did not take. Kept because a wrong answer leaves background agents on a lane at its weekly limit (too few counted), or moves a front agent or a side session off its lane (too many), or overwrites a role someone set, or writes a role from a stale record.
Fakes only: a project record the test writes (fresh, stale, garbage, another schema, missing), a temporary registry, the fake `salamander` that records `op lane`, a `tmux` stub; nothing queued for real, no lane moved, no network. Covered: `tag --auto --dry-run` writes nothing (no file, no log line); a row on one project's `background:` map gets role back, on a top-level entry role front, and its throwaway tag is cleared; a stored role is never overwritten (project or role); a side session, a name on no map, a name on two projects' maps, and a row naming another project than the record are left, each with its reason; a retired project's agents are skipped; the repeat run changes nothing; a named session exits 0 (tagged or already has a role) or 3 (not listed); a missing, stale, garbage or other-schema record exits 4 and writes nothing; `--auto` with `--project`, `--role` or `--project-key` is refused; `SALA_SESSIONS=off` is refused; `back-names` is read-only and counts the stored back rows plus the rows whose record role is back, and falls back to stored roles when the record cannot answer; `sessions_fill_roles` writes the roles and stays quiet when the record is not there. Rule: a row with no role that the record lists as a back agent moves with the rest at step 1, a front-listed or unlisted one and a side session do not, and a stale record changes nothing for the rows that have a role; the catch-up queues only the names not yet asked, once per step, writes its lane-log line, and `--dry-run` says what it would queue and writes nothing. A bare `sala spawn` of a name the record lists takes its project and role and no throwaway tag (`tests/retire-own.sh`), which also keeps a plain throwaway's spawn as it was (the suite's older cases spawn with the record missing so the row stands for one made before).
Not covered, and why: the live registry (the backfill is run as `--dry-run` against it by hand, and nothing of it is written by a test); the real `claude` (the mod's turn list has its own test, `claude plugin test mod`: a turn that never completed no longer refuses an exit once the main loop has stopped with nothing in flight, and a stop with a background task leaves the list alone).

### The dark theme ships the saved combination "live+small label flip": `web/tests/test_colortool_wiring.py` +5 tests, 4 changed; `test_theme_contrast.py` +1; `test_unread_count.py` 3 changed (Thu Nov 5th 2026)

Sala ships one of the color tool's saved combinations as its dark default, because it keeps the one orange and gives the small labels and the disabled buttons a quiet pair of their own. Of its 14 values nine were already shipped (the six neutrals `#161617` `#1f1f21` `#ececea` `#a3a29d` `#2c2c2e` `#929190`, and the one orange `#f0a06a` for the links and the solid fill, `#1f1f21` on it);
the other five were worked out from the solid fill and are now the dark theme's own tokens in `style.css` (`--label-bg #3a2619`, `--label-fg #f0a06a`, `--label-bd #3a2619`, `--dis-bg #2a2a2c`, `--dis-fg #a3a29d`, with `--dis-op: 1`): the unread count, the front badge, the "max" effort tag and a search hit's front tag are the orange on a deep
brown with an outline of the fill's color, and the disabled Send, Create session and Start quick session are a flat grey pair at full opacity. The light theme sets none of them and keeps the stylesheets' fallbacks. The panel's boxes while the Original orange theme is in effect (the wiring's `shipped()`) read the six tokens; on the terminal page, which has no palette, the wiring's fallback table answers with the same values.
A wrong answer is a dark small label or disabled button still drawn from the solid fill (an orange pill with dark text, a faded brown Send), a panel whose shipped boxes differ from what the page draws, or the light theme changed.
New (`test_colortool_wiring.py`): the two style.css blocks (the dark media query and `data-theme="dark"`) declare exactly the six tokens with these values and the token blocks of the contrast test do not; `shipped()` returns the 14 values of the combination exactly, on the main page, `/v2/` and the terminal page, with nothing set and nothing stored; in the light theme `shipped()` is still worked out from the solid fill
and the count and the faded Send are drawn as before; the computed colors of a count, a front badge, a search hit's front tag (text, fill, outline) and of every disabled solid button present (Send, Create session, Start quick session) on `/` and `/v2/`. New (`test_theme_contrast.py`): the label pair (6.76:1) and the disabled pair (5.60:1) hold 4.5:1, the label text is the app's one orange, the light theme sets none of the tokens.
Changed: the "stylesheets read the variables with a fallback" test lets the two shipped blocks (and only them) declare the six names; the label and disabled rows of the panel show the combination while shipped, and follow the others as before once a field they follow is set; the disabled Send is the grey pair at opacity 1 as shipped, after Reset and without the script, and a field typed in or a preset moves it; "Two oranges" now stores fewer
properties (its label fill and text equal the shipped ones); `test_unread_count.py`: the dark count is `#f0a06a` on `#3a2619` (the light one is unchanged). Not covered, and why: how the combination looks to a person (by eye).

### `web/tests/test_usage.py` (new, 30) and `web/tests/test_usage_ui.py` (new, 18): the Overview's Usage analysis tab (Sat Nov 7th 2026)

What it is: the fourth Overview tab shows what this machine's Claude Code replies cost at list prices, by week, day, lane, model, project, agent and folder (`web/README.md`,
*Usage analysis*; `usage.py`, `GET /api/usage`, `static/usage.js`, `static/usage.css`). Part one builds the data layer, the tab and the Report view. Kept because the owner reads a
dollar figure off it, so a wrong answer costs a total that is too high (a streamed reply or a forked history counted twice, a second login's linked folder counted twice) or too low (a
subagent's usage left out, a reply in the wrong week), a week that does not run from one weekly reset to the next, a day that is not a KST day, a model with no price counted as $0 without a
word, a re-read of every transcript on every refresh, a prompt or reply leaving a transcript, a filter that leaves the total or the table unfiltered, a token count on a page of dollars, and, on a
phone, a page that scrolls sideways or a control too small to hit. Every transcript, registry and state file is a fake in a temporary folder (pytest's `tmp_path`, removed when the test ends); the
fake logins' folders and the sala command point at nothing (`conftest.py` gets an autouse fixture, `no_real_login_dirs`, so no test counts this machine's own transcripts); nothing asks
Anthropic or AWS.

`test_usage.py` (no browser): the weeks (a reset ahead, one that has passed rolled forward by whole weeks, a far one rolled back, none known: seven-day windows ending now; the days a week
touches, one that ends at KST midnight not counting that day); the KST day boundary; the project from the agent name (a scope, a name with no scope, none configured, unnamed); the folder
(the first `cwd`, a worktree counted as its repository, the home directory as `~`, the folder name when a transcript names no `cwd`); the price of a reply from the table by the numbers, the two
cache-write tiers on their own prices, a streamed reply and a forked history counted once with the largest counts, a subagent counted for its session, an unknown session as `(unnamed)`,
the lane of a session and `billed` leaving out the flat plan (with and without sala's lane table), the three weeks and the replies before and after them, a reply at KST midnight, a model
with no price listed and costing nothing, the last saved anchor standing in for a missing reset, a reset with fractions of a second as one boundary, the same-hours comparison; the
cache (a second count opens no transcript, a grown one reads only the added bytes, a half-written line read once complete, a replaced file read again, the saved file making a new
process read nothing, a window moved back rebuilding it, a transcript outside the window not opened, a second login's folder that links to the first counted once and a separate one on its
own lane); the answer holding no prompt, reply or tool text, in memory or in the saved cache; the endpoint (the week asked for, its rows and fields, a bad `week` a 400, a failed count keeping the last
answer with an error in words and never the exception's text).

`test_usage_ui.py` (headless Chromium, else skipped), at 1280 px and 390 px through the real app over fake transcripts: the markup and both files with the cache-busting version, the hash in `app.js`; the tab
opening on its link with Report first, Explorer and Digest both built (neither says it is coming next), the arrow keys wrapping; a read when the tab opens and on Reload and none from any other tab; the total
and its "billed" line, the lane cards' words, the grouping by each of Day, Lane, Model, Project, Agent and Folder (each adding up to the total, the chart's title following), no token word on the
page; a name from the registry staying text; a tap on a lane card filtering the total and the table with a chip that clears it, a table row, a day and a key name each filtering and Clear all
emptying them, the table's sort flipping on a second tap, a week switch asking again and showing that week's figures with the filters cleared, a failed read keeping the last figures with a note;
no console error or uncaught exception anywhere (the check itself was shown to catch both); no sideways scroll, four tabs and the icon-only Reload in one bar and every control at least 44 px on a
phone, one lane card to a line and the table keeping its name and cost columns there, all five columns on a desktop. Set `SALA_USAGE_SHOTS` to leave a screenshot of each width.

Changed: `test_search_ui.py`, `test_schedules.py`, `test_machines.py` and `test_machines_ui.py` follow the fourth tab (the tab list, the panels, the arrow keys walking four tabs and wrapping, the tab
bar of a phone holding four tabs); the Machines keyboard test now reaches Usage analysis before it wraps.

Not covered, and why: the real transcripts of a production machine and their cold scan time (measured by hand once on the build box, not asserted: it depends on the machine), a real quota answer
(the weekly reset is given by the test), a physical phone (the width is emulated), the price table's truth (the table is spend.py's; `PRICES_AS_OF` is a marker a person sets), and the other two views (each has its own section below).

### `web/tests/test_usage_explorer.py` (new, 11) and `web/tests/test_usage_explorer_ui.py` (new, 19): the Usage analysis tab's Explorer view (Sat Nov 7th 2026)

What it is: the Explorer view compares any two things side by side and lists the replies behind a row (`web/README.md`, *Usage analysis*; `usage.py` `reply_list`, `GET /api/usage/replies`,
`static/usage-explorer.js`, `static/usage-explorer.css`). Kept because the owner reads dollars off it, so a wrong answer costs two sides that do not add up to the Report, an A swapped with a B,
a filter that narrows one side and not the other, a break-down whose rows do not sum to the side, a tap whose replies are not those of that row and side, a list that is not capped or does not say
how many there are in all, a flat-plan figure that counts as billed or lacks its *not billed*, a prompt or token count leaving a transcript or reaching the page, a view that reads the server while
it is not on screen, markup built from a name, and, on a phone, a page that scrolls sideways or a control too small to hit. Every transcript, registry and state file is a fake in a temporary folder.

`test_usage_explorer.py` (no browser): the replies of a week newest first with KST times and their dollars adding up to the rows of the Report; a filter on each of day, lane, model, project, agent
and folder; the cap and `limit` with the total and dollars of everything that matched; the weeks and a reply counted once; a model with no price at $0; no text and no token count in a record; a second
count opening no transcript; the route (a bad `week` or `limit` a 400, a repeated name as alternatives); `pending` after a restart until a count has run; a failed count answering with an error in words.

`test_usage_explorer_ui.py` (headless Chromium, else skipped), at 1280 px and 390 px: the markup, the two files and the hook into `usage.js`; the view opening from the views control, reading once and
nothing while another view is on screen; the default comparison (the two costliest lanes, the flat plan *not billed*, billed per use, the change of B against A, the Report's notes, no token word);
each of Model and Agent compared with both sides adding up to their columns; the compared dimension leaving the break-down and the filters; Day choosing the two latest days; A and B changed and a
*none* side; a Where filter narrowing both sides and *Clear filters*; Week compared and the week filter; a tap on a row listing the replies for A and for B (newest first, dollars, *not billed*) and
closing on a second tap; the list capped at 200 with its total; a failed read of the replies and a retry; a failed read of the usage keeping the last figures; the table's sort; a registry name staying
text; Reload; no console error; no sideways scroll, the two side cards side by side and every control 44 px on a phone. Set `SALA_USAGE_SHOTS` to leave a screenshot of each width.

Flaky once, and what the helper says now (`test_a_long_list_is_capped_at_200_and_says_how_many_there_are_in_all`, through `warm` in `test_usage_ui.py`, which every Usage browser test calls to make the first count): in one merge-queue run the count was still running after the 100 reads, about 10 s, that `warm` allowed, while it takes about 0.2 s on a quiet machine, and the cause of the stall is not found (not reproduced in repeats under load). `warm` now waits on a 60 s deadline and, when that runs out, its failure says how long it waited, how many reads it made and the last answer, so a slow count and a stuck one tell apart. What the tests hold is unchanged.

Changed: `test_usage_ui.py` asserts Explorer is built (it no longer says *coming next*).

Not covered, and why: the real transcripts of a production machine (the counts are the Report's), a physical phone (the width is emulated), and how the wording reads to a person (by eye).

### `web/tests/test_usage_digest.py` (new, 31) and `web/tests/test_usage_digest_ui.py` (new, 9): the Usage analysis tab's Digest view (Sat Nov 7th 2026)

What it is: the Digest is the week in a few plain sentences, written by code from the rows the Report already counts (`web/README.md`, *Usage analysis*; `usage_digest.py`, `GET /api/usage/digest`,
`static/usage-digest.js`, `static/usage-digest.css`). Kept because the owner reads a sentence as a fact, so a wrong answer is a sentence that says a figure the Report does not (a total, a billed share, a busiest
day or a top name that differs from the table), flat-plan dollars described as billed, a comparison the wrong way round or against the wrong hours, a limit shown for a week that is over, a literal `NaN`,
`undefined` or `None` or an ISO date in a sentence, a token count where dollars belong, a week with no replies or with no earlier week that breaks instead of saying so, words that change with the order of the rows
(a scheduled job would deliver a different report each time), a model call or a second transcript scan behind the route, and wording that drifts from the Report's own. The sentences are a pure function over
made-up answers; the route runs over fake transcripts in a temporary folder (`World` of `test_usage.py`), nothing asks Anthropic or AWS and no real sala runs.

`test_usage_digest.py` (no browser): the running week's seven sentences word for word (total and billed, busiest day, lane, model, project and agent, the same-hours comparison, the weekly limit with its reset in
KST); a closed week (named by its days, compared with the week before it, no limit sentence); the oldest week saying there is no earlier week; a drop reading "down", a change under a percent reading "about the
same", a week before with no spend or with nothing counted said plainly; the limit for the running week only, only for a flat-plan lane that has it, two lanes in one sentence; a week with no replies; replies on a
model with no price (no division by zero); only flat-plan spend ("none of it was billed", "all of it" on one lane, model and day); only per-use spend ("all of it was billed"), a tie going to the earlier day;
sessions with no name said in words; no known weekly reset (the last seven days and the ones before); a singular reply and a thousand with its comma; "all of it" only when it is all, and "over 99%" for a share
that rounds to the whole; no placeholder, ISO date, bracket or token word in any sentence of nine kinds of week, never more than seven sentences; the same words whatever the order of the rows; odd input (rows too short,
a number that is not one, lanes that are not objects) saying less and never raising; the date, time, money and model words by the numbers (every ordinal, 12 AM and PM); the module importing only `re`, `datetime`
and `__future__` (no model, no network, no file); the flat-plan, per-use and machines words equal to the ones in `static/usage.js`; the route (the sentences are those of the Report's own count, one scan for
both routes, a bad `week` a 400, no text of a transcript and no token word); the pending answer with no sentences; a failed count keeping the last sentences with the error in words.

`test_usage_digest_ui.py` (headless Chromium, else skipped), through the real app over fake transcripts: the panel and both files with the cache-busting version, loaded after `usage.js` and before `app.js`; the
Digest's sentences, bold amounts (nothing else bold), week picker, range, machines note and no "coming next", token, `undefined` or `NaN`; a read only when the Digest is on screen (none while the Report is, one on opening,
one on a change of week, one on Reload with `fresh=1`, none on leaving, one again on coming back), the week being one for both views; a name like `<img onerror=…>` in a sentence staying text; a failed read keeping the last
sentences with a note; at 1280 px and 390 px, dark and light: no sideways scroll, text of 16 px that stands out of its card in both themes, the card inside its gutters, every control a 44 px target on a phone. Set
`SALA_USAGE_SHOTS` to leave a screenshot of each width and theme.

Changed: `test_usage_ui.py` no longer expects the Digest to say it is coming next.

Not covered, and why: this box's real transcripts and a real quota answer (checked by hand once, against a copy of the real quota file, not asserted: the figures depend on the machine), a physical phone (the width is
emulated), and how the wording reads to a person (by eye).

### `web/tests/test_usage_count.py` (new, 13): when the Usage analysis count is made (Mon Nov 9th 2026)

What it is: the Usage analysis count is a job of its own once a day (`web/contrib/sala-web-usage-count`, `usage_job.py`) plus the tab's Reload, and never a visit (`web/README.md`, *Usage analysis*,
*When it counts*; `usage.py` `UsageCache`, `swr.py` `peek`, `start`, `refresh_now`, `reload`). Kept because a count reads every recent transcript, so a wrong build costs: a visit (the tab, the Explorer, the
Digest) that starts a count and leaves the page polling for the minute it runs, a Reload that blocks the server or starts a second count beside one that runs, a restarted app that counts again instead of serving what the
last count saved (the rows and the drill-down's replies), a daily job whose count the app does not pick up until its next restart, a job that exits 0 after a failed count or replaces the last saved count with nothing, and a tab
with no count that polls for ever or says nothing. Every transcript, registry and state file is a fake in `tmp_path`; the job runs as the real command in a subprocess with an empty `PATH`, a private `HOME` and `TMUX_TMPDIR`
(no tmux, no sala), nothing asks Anthropic or AWS.

Covered: a visit of every kind (three weeks, the digest, the drill-down, again after a pause) starting no count (the counter stays 0) and answering `noCount` with no rows and no `pending`; a saved count a month old served as it
is, with no count; Reload counting once in a thread however often it is pressed (a held count, a second Reload and the digest and drill-down joining it as `pending`, the server answering within a second meanwhile) and a failed
Reload keeping the last count with the error in words and no secret; a fresh server with a saved count serving the rows, the digest and the replies without counting; the job command counting and saving the three files (names,
counts and dollars only, no secret), a server that never counted serving them, a server that is running picking up the job's newer count and replies with no restart and no count of its own, a second run reading only what grew
(the scan cache saved by the first), a failing count exiting 1 with one plain line and leaving all three saved files byte for byte as they were, a failing first count leaving none, the command line taking no argument (exit 2), the
wrapper script executable and running the job in the web environment (skipped without `web/.venv`); the saved quota read and nothing asked (`QuotaCache.saved`); `peek` starting nothing, `start` and `refresh_now` never running two, `reload`
reading a newer file and leaving a running refresh alone.

Changed: `test_usage.py`, `test_usage_explorer.py`, `test_usage_digest.py` and `test_usage_ui.py` make their count with a Reload (`fresh=1`) where they used to rely on a visit; the explorer's restart test now expects the saved replies
served at once, and a new one the answer of a state directory from before the replies file (`noCount`); the digest tests add the `noCount` answer.

Not covered, and why: the timer itself (a unit written by `sala job add` when the job is registered, and tested there), the app and the job counting at the very same moment (each writes its files by rename, so a reader sees a whole
file; the later count wins), and this box's real transcripts (the figures depend on the machine).

### The color tool is pinned at version 3: `web/tests/test_colortool_wiring.py` +3 tests, 9 changed (Sat Nov 7th 2026)

The pinned `static/colortool.js` moves from version 2 to version 3, taken verbatim with `web/tools/pin-colortool` (its sha256 file rewritten by the tool). The presets are now the Original orange theme (id `live`, the empty combination: what the page ships), Sky, Mint, Violet and Rose; the earlier Old orange, Two oranges, Radix and Primer are gone from the tool.
A wrong answer is a stored or saved look that stops applying because its preset left the tool (what is kept is the fields, never a preset id), a preset button still named or numbered as in version 2, or a new preset the panel's gate would flag in sala's page.
New: the panel lists exactly the five presets of version 3 by name, the first keeping the id `live`, with "Now: Original orange theme"; a look stored as a flat map of fields from the removed Radix preset still applies at first paint (accent fill, its text, label fill, the disabled pair's opacity) and is read, not rewritten; the tool's own contrast gate, run on each of the five presets with sala's dark neutrals, gives no note.
Changed: every browser test that clicked a removed preset (a preset set and stored, Reset and the first preset removing every inline property, the idle Send held by a preset, a pick sending nothing but the save, the panel with the saved list unavailable) uses Sky; saved combinations built from the old Radix values stay as stored data.
Not covered, and why: how the new presets look to a person (by eye); the tool's own panel texts and layout (stackshot's file, tested there).

### `tests/lanepins.sh`: new (Mon Nov 9th 2026)
Pinned sessions (docs/lanes.md, *Pinned sessions*). Fakes only, in an isolated, locked and removed HOME: the compiled fake claude on `sala-test-*` panes in a private tmux server (`tmux -L sala-lanepins-<pid> -f /dev/null`), a `systemd-run` stub, a fake `sala` that records the back agents' queued operation.
Covered: the helpers against a fixture list (no list; a comment, a blank line, a row naming no lane, an unknown lane and an old lane word; `SALA_LANE_PINS`; the pin's lane for a session with no row, a row of its own winning, a rename carrying the pin); the verbs `lane pin` (write, replace, other lines and comments kept, refusals), `lane pins`, `lane unpin`, the lane log and the help; the table's note; `lane <lane> --all --dry-run`, `lane default` (dry run and real) and `lane fallback --dry-run` each skipping the pinned session with `skipped (pinned to <lane>): <session>` while the unpinned one is in the plan; the back agents' rule (`back_lane_tick`, dry run and real pass) leaving the pinned back agent out of the queued argv and listing it, with an unpinned control; the named move (dry run and real) moving the pinned session with `pinned to <lane>, moving as asked` once and keeping the pin.
Not covered, and why: the real nested relaunch of a `lane fallback` and a `recycle --force` with a pinned pane (the relaunch machinery has its own suites); a spawn under a pinned name.

### `tests/holdmatch.sh`: new, 25; `tests/mod.sh` +4; `mod/tests/register.test.ts` 14 (Sun Nov 8th 2026)

One idea of "busy" for the recycle, the in-session mod and `watch`. The case: a session said `sala ready` and was told the recycle would relaunch it as soon as its turn ended; a subagent it could not stop (no task list showed it) kept running, the mod refused the exit for it ("a turn is running"), sala's own idle check could not see it, and `watch`'s deferred list tried again at every tick and logged "is free now" over a hundred times with the same refusal; later `sala ready` said no recycle was waiting because the recycle's set had given the pane up while the deferred row still wanted it. A wrong answer is a relaunch promised and not made, a silent loop, a subagent's work cut, or a pane that waits for ever with nobody told.
Fakes only, in an isolated, locked and removed HOME: bash stand-ins for a claude (a registry row, subagent transcripts and their meta files written by the test), then a tmux server of its own with the compiled fake claude and a fake mod (a unix socket that answers the mod's lines in three modes: it names the holder, it refuses an exit for a turn it cannot name and does not know the `busy` probe, it says ok); no real session, no real mod, no Slack.
Covered: an unfinished subagent written since the claude started holds a pane that said ready (`is_idle_reason` names its type and description, `is_idle` says busy), a finished one, one older than the claude and a pane with none do not, one quiet for ten minutes still does; `sala ready` names it ("Holding the relaunch: 1 subagent running …") and says the relaunch follows after it ends, not when the turn does, also when a retry worker could be woken; the relaunch notice names it; `sala ready` for a pane on the deferred list (held 4 h, the limit post sent) says it is on the list, and for a pane not on it says what it always said; `watch` ticks over a pane the mod names as held: one log line with the holder, no "is free now", no exit asked of the mod, the pane untouched and on the list, a sweep's check says what holds it before any hold or keystroke, and the refusal is remembered; under an older mod's refusal with a subagent running: six ticks, one log line naming it, no exit tried, the pane untouched (held, with pausing off); once the subagent has finished: three ticks refused and counted, no retry worker started by a try, the fourth try by keys (logged with why) and relaunched, the row and the refusal memory gone, four "is free now" lines in all. Run against the code before the change the suite fails at each of these points. `tests/mod.sh` adds the named turn (`pane_exit` rc 4 with the holder on stdout and in the log) and the `busy` probe's three answers (`mod_hold`); `mod/tests/register.test.ts` (`claude plugin test mod`, 14) covers the engine's agent list: a subagent's turn kept and named, a main-loop turn dropped at a stop with a shell attached, a killed agent dropped and an unlisted one kept, the `busy` probe.
Changed: the old `register.test.ts` case that kept a main-like turn when a shell was attached at a stop is replaced; `tests/help-snapshot.txt` carries the new `ready` and `revive` help lines.
Not covered, and why: the real CLI's agent list and its task list (the engine and the CLI are not in the suites; the mod's side is checked against a fake `$.agent.list()`), a real session stuck behind a subagent (staged here with transcripts and a fake mod, as the old-mod behavior is not reproducible against the live fleet), and how the wording reads to a person (by eye).

### `tests/holdmatch.sh` +13; `tests/mod.sh` +2, 2 changed; `tests/busyhooks.sh` +4; `tests/rescue.sh` 2 changed (Mon Nov 23rd 2026)

A recycle waited hours on a builder pane that kept subagents, monitors and shells in flight, and nothing said so. Three wrong answers: the skip line for a pane that is not relaunchable said only "busy"; `watch`'s deferred list called a pane "free now" about 25 times for one session while the in-session mod refused every `/exit` for background work (sala's idle check asked the mod's `busy` probe about a turn only, never about the work the mod lists); and the line a waiting session is shown asked for a checkpoint a builder could not meet, and was told by whichever tool call came first, a subagent's included, so a builder that runs subagents all day never saw it in its own turn.

Covered: the words (`_count_words`: one kind, two, three, other tasks, none; `_inflight_words`: "is" for one, "are" for several); a registry `busy` row says "a turn is running for 1 min", with the subagents the transcripts show when no record exists, and with "in flight when its last turn ended: 4 subagents, 6 monitors and 1 shell" from the Stop hook's record (an artifact watch not counted); a `waiting` row says a dialog is open; none of these words match what `hold_bullet` and the retry worker read as background work, and a recycle's post keeps its short "busy for <age>" form. The mod's background refusal holds the pane (`mod_hold`: "background work is running: 2 subagents, 1 monitor and 1 shell are in flight"); six `watch` ticks give one log line with it, no "is free now", no `/exit` asked of the mod and no sweep, the pane untouched; a sweep's check says the same before anything is held or typed, and the refusal memory (which only thins out a mod's stale turns) does not count it. `pane_exit` returns 2 with the same words on stdout and in the mod log. A tool call inside a subagent (`agent_id`) neither shows the waiting line nor marks it told; the session's own next call is told, once; the line itself asks to finish the turn, start no new subagent, monitor or background task, and leave `sala note` for half-done work, with the TaskStop and checkpoint asks kept.

Changed: the sweep's background row in `mod.sh` is now the check's own ("background work is running: 1 shell is in flight — left on …", no `/exit` asked), and the mod log line for a background refusal names what is in flight (`mod.sh`, `rescue.sh`); `holders.sh` and `busyhooks.sh` carry the new waiting line.

Not covered, and why: the real CLI's task list (the mod's reply is a fake's), and a real builder's PostToolUse input (the `agent_id` field is the one the notice suite already relies on).

### `tests/stackshotpath.sh`: new, 40; `tests/release.sh` +3; `tests/boardseam.sh` +2; `web/tests/test_roles_cmd.py` +1 (Mon Nov 9th 2026)

stackshot moved its programs into a package and keeps a forwarder at each old root path for two weeks. A wrong answer here is a sala default that names a path the checkout does not have: the board client or the agents-map script silently missing, every retire, rename and spawn check failing closed, the end-of-operation report and the release report dropped.

Fakes only, in an isolated, locked and removed temp folder: fake stackshot checkouts of empty files in four layouts (the package only, the old root only, both, neither); no tmux and no process but bash and python3.

Covered: the shell helper for each of the four programs on each layout (the package path wins when it exists, the old root path when it is the only one, the package path when neither exists), an empty dir (status 1, nothing printed), an unknown name, a trailing slash; `stackshot_client` and `agent_check_script` on each layout, a named `SALA_STACKSHOT_CLIENT` or `SALA_AGENT_CHECK_SCRIPT` winning over a directory that has both files and not being replaced when its file is missing, `SALA_STACKSHOT_DIR` empty meaning none, unset meaning `~/stackshot`; the default commands of `lib/side.sh` and `lib/spawn.sh`, run as written from their own lines, a set command staying as set; the register command `spawn --project` prints; `release.sh`'s client (and, in `tests/release.sh`, a real report through the client the probe found on each layout); the board seam's client in `tests/boardseam.sh` on a new and a both layout; the three Python modules (`lib/unitjob.py`, `lib/pr_watcher_cleanup.py`, `contrib/question-board.py`) on each layout, the explicit client winning, an empty dir meaning none; sala-web's roles command on each layout (`web/tests/test_roles_cmd.py`).

Changed: the register-command literals in `tests/spawn.sh` and `web/tests/test_new_session.py` name the package path; the real-client parser check in `tests/stuckpost.sh` loads the package's client when the checkout has one (the root file of a new checkout is a forwarder, which would swap out the module the test patches).

Not covered, and why: the forwarders themselves (stackshot's own tests); a real board answering through either path.

### `tests/briefing/channel.sh`: new, 73 (Tue Nov 10th 2026); `tests/help-snapshot.txt` changed

Named Slack channels (`contrib/briefing/README.md`, *Slack channels*). A post may name a channel, a short `[a-z0-9-]+` name; a channel with its own app (`BRIEFING_BOT_APP_<NAME>`) posts as that app, and anything else goes to the sala-admin app (there is no webhook). A wrong answer here is a post as the wrong app (a digest as the sala-admin app, a failure notice apart from its digest, a thread reply in another app's DM), a post lost because a new channel's app is not mapped yet, a channel name that reaches a shell or a file path, a channel leaking into sala's own notices, or a changed `-h` / `--` rule that stops a headline starting with `-` from posting.

Fakes only, in a temporary folder that is locked while the test runs and removed pass or fail: a stub notify command that records the environment it was given and the text on stdin, and one listener on 127.0.0.1 playing the Slack API that records the path, Authorization header and body of every request (each app has its own made-up token and DM id), so no post leaves the box and no real token is read; a copy of the briefing folder with a stub release probe, a `claude` that fails at once and a fetch that fails, so each job's own failure notice is the post.

Covered: `salamander alert --channel NAME` and `--channel=NAME` hand the notify command `SALA_NOTIFY_CHANNEL=NAME` for that call with the same text as without; without `--channel` the variable is absent, also when the caller's environment has one, and `--channel` wins over it; `SALA_WATCH_NOTIFY_CMD` gets it as `SALA_NOTIFY_CMD` does; nine bad names (a capital, an underscore, a space, a slash, a dot, an accented letter, shell syntax, empty), a `--channel` with no name and a missing headline are exit 2 with nothing posted and no log line; `--channel` after the headline is a bullet, not an option; `--` ends the options and a headline starting with `-` posts with and without a channel; `-h` and `--help` print the usage (naming `--channel`), exit 0 and post nothing; `sala_post` carries no channel even with one inherited, and `sala_send_post <cmd> <channel>` sets it for that call only; a hung notify command is still stopped at `SALA_NOTIFY_TIMEOUT` and a failing one is still exit 1, with a channel. `post_slack`: no channel is the sala-admin app; `BRIEFING_CHANNEL`, then `SALA_NOTIFY_CHANNEL`, picks `BRIEFING_BOT_APP_<NAME>` (capitals, dashes as underscores; the config line, the environment over it); an unset or empty setting and a name that does not match go to the sala-admin app; the payload is the channel's DM id and the formatted text. End to end, `salamander alert` through `post-stdin.sh` lands in the channel's app DM, or the sala-admin one. The jobs `release-alert.sh` (its post and its probe-failure notice), `summary-lean.sh --post`, `summary.sh` and `defunct.sh` (their failure notices) and `reply.sh` (the thread reply keeps its `thread_ts`) post as the reports app by default, `BRIEFING_CHANNEL` moves each, and with no reports app mapped they go to the sala-admin one. A mutation (the default line deleted from one job) turns the run red.

Changed: `tests/help-snapshot.txt` holds the new `alert` help lines and usage text; `tests/suites.map` lists the new file on the `briefing` line.

Not covered, and why: the real Slack API (no network in the suites; `botpost.sh` and `reply.sh` check the payload); the digests' success path with a channel (the post call is the same one the failure notices use, and the digests' text is checked elsewhere); `release-watch.sh` itself (it prints and posts nothing; `release-alert.sh` posts for it); a unit's `Environment=BRIEFING_CHANNEL=` drop-in under systemd (the same variable is set in the tests' environment).

### `tests/trimreport.sh`: new, 74 (Fri Nov 13th 2026)

The weekly size report of the suites (`.github/scripts/trim_report.py`; CONTRIBUTING.md, *Keeping the suites trim*). Outside the rule's
letter (no session, draft or map is at stake), kept because the report is what stands between the suites and slow growth that nobody
sees: a script that counts wrong, never prints `TRIGGER`, or loses its state file stops the weekly comparison without any failure
showing, and a cleanup pass runs only on its `TRIGGER` line.

The script on throwaway trees, with no network and no tmux, in a temporary folder that is locked while the test runs and removed pass
or fail. Covered: the counts of both families on a tiny made-up tree (the shell suites' `ok` lines and the web files' `assert` lines;
a comment, the `ok()` definition, a `bad`-only line, an `echo`, a tool such as `lib.sh` and `conftest.py` are not counted, two `ok`
calls on one line count once), a recorded time and an untimed suite, a time that is negative, not finite or above a year ignored with
its key named, a timings file that cannot be read, the suites and files added and deleted since a prior state and the test lines
up and down; each threshold's `TRIGGER` line, in order, and none under the limits or at a limit, the growth scaled to a week, the
state file keeping the lines, a `[salamander]` table overriding the top-level keys, the config and state files at their XDG places;
an unknown config key (a warning, exit 0), every bad config exiting 2 (a wrong type, a boolean, a negative or huge value, not TOML,
not UTF-8, a folder, a missing file, a pipe, `/dev/stdin` from a pipe), a state folder that cannot be made or a state file that cannot be
replaced (exit 1, no temporary file left), a corrupt or foreign previous state started over with a note, `--dry-run` writing
nothing, a checkout with no suite (exit 2). Then this checkout: its two timings files parse, and the shell suites counted are the ones
`tests/run.sh --list` names.

Counts differ from the rule's "`ok` lines of a passing run" on purpose: the script counts the lines that call `ok` in the source, so a
check in a loop counts once, which keeps the number the same from one run to the next and cheap to read. Not covered, and why: SIGTERM
(the handler is three lines, and the script holds nothing a stop could leave behind); the weekly timer that runs the script (it lives
outside this repository).

### `/v2` is dropped: `web/tests/test_look_redirect.py` 16 → 9 (Fri Nov 13th 2026)

The temporary redirect from `/v2`, `/v2/` and everything under it to `/` (the entry about the look, below) is gone from `app.py`, along with its handler. The address now answers what any
unknown path answers, a 404. A wrong answer is `/v2` answering again, as a redirect or as a page (an old bookmark would then land on something nobody maintains), a `/v2` address left in
the page or in a script or stylesheet, the manifest, the worker, the code face or its licence no longer served.
`test_look_redirect.py` keeps its name (a rename would touch the suites map, the timings and this list for no gain) and its subject is now the page at `/` and what it links. Removed (the
redirect's own tests, 13 of the 16): the target for each path shape, the page the redirect lands on, the query kept and the path dropped, HEAD redirecting, a POST answered 405. Kept: no
`/v2` left in the page or in `app.js` and `style.css`, the manifest and worker served, the code face and its licence served. Added (6, one per path shape, each for GET and HEAD):
`/v2`, `/v2/`, `/v2/x`, `/v2/static/app.js`, `/v2/a/b?arg=x` and `/v2x` answer 404 with no `Location`. A POST under `/v2/` is a 404 now too, no longer a 405, and has no test of its own.
Not covered, and why: a proxy or a browser that still holds the old redirect (a temporary redirect is not cached for long, and nothing here runs a browser's cache).

### `tests/backlane.sh`: +22 checks, none retired: the back agents' rule never picks a dormant lane (Sun Nov 15th 2026)

The rule's step 1 and step 2 used to stop with a notice when their target lane was dormant, and the catch-up queued stragglers onto the rule's lane even after it had gone dormant. Now a dormant target is replaced
by its fallback from the one fallback table (`lane_fallback_pick`), provided that lane is active, ready, in `SALA_BACK_LANE_ORDER` and further from home than where the agents stand; else nobody moves and one notice says why.
Kept because a wrong answer moves background agents onto a lane that refuses every message, or leaves them on the home lane at its limit with nothing said.
Fakes only, as the rest of the suite: the dormant record staged in `lane-state.tsv`, the fake `salamander` that records `op lane`, the stubbed `lane_check`. Covered: step 1 with aws-platform dormant queues one
operation onto bedrock for the agents bedrock can run (the Fable agent named and left), the rule's lane is bedrock, step 1 and the landing lane are both recorded as fired, a repeat tick queues nothing, the lane log
says why; the dry run prints the lane it would really use and why, queues and writes nothing; a dormant lane that is not the target changes nothing; the fallback dormant too, not ready, outside the order, the
home lane, or unset: nothing queued, one notice, a quiet line on the next tick, the dry run saying so; aws-platform active again: the move goes there; step 2 with bedrock dormant moves nobody (its fallback is home);
the catch-up with the rule's lane dormant sends the stragglers (and the agents still on the dormant lane) to bedrock once, and with the fallback dormant too waits. Not covered, and why: the queue's own run of the move
(`tests/lanefallback.sh` covers `op lane`), and a spawn while the rule's lane is dormant (unchanged: the default lane, covered by the existing spawn cases).

### A claude that ignores `/exit` is ended by its pid: `tests/stuckexit.sh` new, 29 (Sun Nov 15th 2026)

A relaunch (revive, recycle, a lane or model move, the dormant-lane fallback) types `/exit` and waits `SALA_EXIT_WAIT` for the pane to reach its shell. A claude that stays
(a client stuck on a dead lane, a hung process) used to leave the pane skipped and retried for ever. `end_stuck_claude` (`lib/common.sh`), called from `close_pane` only after that
wait, ends that one process by its pid and the sweep resumes the conversation by its id as for any pane. A wrong answer is a signal to the wrong process (another pane's claude, a
process only named claude, the master, the session that runs the command, a claude that is mid-turn), a conversation lost on the way (no resume after the end), or a hung pane skipped
as before. Fake claudes in a private tmux server, an isolated HOME, Slack a file; the suite signals only pids it read from its own panes.
Checks: the dry runs of `revive` and `lane fallback` say "will end a stuck process" and signal nothing, and `SALA_EXIT_END=0` takes the sentence out; the sweep (four panes): the pane
that ignores `/exit` is ended by SIGTERM and its conversation starts again in a new process under the same pane, with one output line and one post naming the session, the pid, the
signal and the lane; the pane that ignores SIGTERM too is ended by SIGKILL after the wait; the pane that exits on `/exit` is never signalled and named in no post; a pane whose
registry row says busy is skipped and still running. The gates, `end_stuck_claude` called directly, each refusing with its reason and leaving every process running: another pane's
claude pid, a process named claude whose binary is not a Claude Code install, the master session, the caller's own pane, the caller's own pid, no pid, a busy row, the switch off.
The dormant lane: with aws-platform dormant, `lane fallback` moves two sessions to bedrock; the one whose claude ignores `/exit` is ended by its pid and resumes on bedrock, the
other leaves by itself and is never signalled, a session on another lane keeps its process.
`tests/phases.sh` runs with `SALA_EXIT_END=0`: its pane that ignores `/exit` is still checked to be skipped (the path the switch off keeps), the sweep's counts unchanged.
Not covered, and why: a real Claude Code CLI's behaviour on SIGTERM (the fake exits at once); a pid reused between the two signals (the start time is compared, but no test can make
the kernel reuse a pid on demand); the sdk lane's pane (refused by a gate with no suite of its own).

### The metered card counts tokens without a calibrated rate at list prices: `web/tests/test_unrated_usage.py` new, 7 tests (8 cases), and `test_credit.py` +3 (Sun Nov 15th 2026)

Tokens the cost report has no rate for yet (a model the report does not cover) used to be listed in orange on the metered card and left out of the figures, so a month that spent dollars
read $0.00. `credit.compute` now prices them at `spend.PRICES` list prices (a dated id is mapped to its family by spend's own normaliser, the table is not copied), counts them in
`todayUsd` and `monthUsd`, and puts the estimated part and its per-model, per-kind rows in the payload (`todayListPriceUsd`, `monthListPriceUsd`, `listPriced`). A model no price covers stays
in `unpriced`, never $0. A wrong answer is a month that reads low, an estimate counted twice once the report covers the day, a calibrated rate overridden by a list price, a model with no
price shown as $0, a token list on the card, a table that runs off a phone's edge, or a string missing in Korean.
`test_credit.py`: a dated Sonnet and Haiku id is counted at its family's list price and appears in `listPriced`; a model missing from the price table stays uncounted and listed in `unpriced`
(date removed from its id); the estimate leaves once the cost report covers the day; a rate calibrated from the cost report wins over the list price; nothing estimated gives zero list-price
totals and an empty `listPriced`. The old figures hold: the existing cases moved to models the table does not carry so their numbers stand.
`test_unrated_usage.py`: headless Chromium, the answers of `api/credit` stubbed. The card: the month figure counts the estimate, one gray "Partly estimated at list price" line, no orange line,
no model or token text on the card; nothing estimated gives no line; a model with no price gives one short orange notice (on the details page "See the table below"), and its row on the details page
reads "not counted" after the total, never $0. The details page: the table's title, note and four headers, the rows in spend order with the page's own compact numbers (2.7M, 762K), the rows that
round to $0.00 merged into one "input . output" row, a total row; no table when nothing is estimated. Korean: every string read from the Korean table, the numbers in the Korean units (270.9
man), and back to English. At 390 px, in both languages: the table is no wider than its card, the card inside the screen, the page does not scroll sideways (table 324 px wide in 324).
Not covered, and why: the live Admin API (the cost and usage reports are stubbed, as in the other credit cases); an answer saved before this change (no new fields: the card reads them as empty).

### `tests/backlane.sh`: +68 checks, none retired: the front agents move at a second threshold (Mon Nov 16th 2026)

The back agents' rule gains a front step: at `SALA_BACK_LANE_FRONT_THRESHOLD` (default 95) the live front agents move onto the lane the background agents stand on, once per weekly window, and a Fable front agent bound for a
lane in `SALA_FALLBACK_NO_FABLE` gets the `lane fallback` model change (the `SALA_FALLBACK_FABLE_MODEL` override and a lane-home record) just before the operation is queued. Kept because a wrong answer moves the sessions people
talk to onto a lane that cannot run their model, moves a pinned or off-order session, fires twice in a window, or leaves a front agent on a lane at its limit with nothing said.
Fakes only, as the rest of the suite (the fake `salamander` that records `op lane`, the stubbed `lane_check`, a saved usage answer). The sections before the new one are unchanged; the harness sets the front threshold to `off` for them, since a
front agent registered at the same 95% would otherwise join their moves, and the new sections set it back to the default. Covered: the config (default 95, the default words carrying the clause, `off`, `0`, a non-number, a value under the
back threshold, over the reading, equal to it); 94% moves only the back agents and a later 95% in the same window moves the front agents alone; from home at 95%, two operations, the back agents first and the front agents onto the lane step 1
chose, with the pinned one named and held out, and the api, side, dead-pane rows left; a repeat tick queues nothing; the state records the queued names; the lane log line; step 1 refused leaves the front step waiting with a line, then both run
in one pass; the rule's lane not ready or refused: one notice per window, a quiet line after, the move once it can; a dormant target goes to its fallback, both dormant gives one notice; the dry run names both steps and writes nothing.
The swap: a Fable front agent to bedrock gets the override and the lane-home record (its lane and the model it had), is in the operation (the Fable back agent still stays), a non-Fable one gets nothing, a lane that runs Fable gets no
override, the dry run names `model fable -> opus on bedrock` and writes nothing, a failed model write leaves that one out with one notice and no trace and the next pass retries it through the catch-up. The catch-up after step 2, a late
front agent queued once per window (a stay-at-home pane not queued twice, a window that is over queues nothing), the role read from the project record. Step 3: the front agents ride the same operation home and the front keys are cleared;
with the front step off the operation carries only the back agents; the dry run names the front agents. The spawn: `back_lane_front_spawn_lane` and `spawn --dry-run` (the lane note, `--lane` winning, a side session and a back agent
unchanged, a Fable model switched to opus on bedrock and kept on a lane that runs it). `tests/sessions.sh` gains 2 checks for `front-names` (the front list, and a row with no role listed as a front by the record). Not covered, and why:
the queue's own run of the move (`tests/lanefallback.sh` covers `op lane`), and moving a session's model back on the way home, which nothing does.

### `tests/sessions.sh` +12 (6 role cases, 6 row-exists assertions), none retired: the roles file gives a role only when the row's project agrees (Wed Nov 18th 2026)

The roles file matched a row by name alone, so a live row with no stored role that had been reassigned to another project could take its former project's role from a snapshot still under 30 minutes old, and be moved to the wrong lane by the back agents' rule. Kept because a wrong role moves a session people talk to onto a lane it should not be on.
Fakes only (a second roles file the test writes, six rows it adds and retires again; the setup discards its errors, so before the role cases six assertions check that each row exists, is live and carries its intended project, `rp-none` none: otherwise a row that failed to register would pass the "gets no role" cases). `load_roles` now keeps each entry's project; a row on the same project gets the entry's role, a row with no project gets it, a row on another project gets none, the entry's bare slug and the row's `projects/<slug>` are the same project (and a bare slug naming another project is not), and an entry with no project agrees with any row. Not covered, and why: the file's real contents (stackshot's own tests cover it).

### `tests/backlane.sh` +31 checks and `tests/sessions.sh` +11, none retired: the rule's front agents from the roles file, and the front home catch-up (Wed Nov 18th 2026)

Two gaps in who the back agents' rule moves. A project's own session has no role on its row and is on no agents map, so the rule did not count it as a front agent and step 3 never took it home; and once step 3 had put the rule back at home, nothing queued a front agent step 3 had missed.
`front-names` and `back-names` now also read stackshot's roles file (`SALA_ROLES_FILE`, the Overview's Role column) for a row the project record places nowhere; `back_lane_front_home_catchup` queues the live front agents standing off home onto the home lane once per window. Kept because a wrong
answer leaves sessions people talk to on a lane at its limit for a whole week, moves a keeper entry or a retired one the Overview does not show as an agent, queues a pane twice while it is still closing, or fires in a window in which step 3 never ran.
Fakes only (the fake `salamander` gains a switch that queues without applying the lane move, to stand for a busy pane; the suite's own roles file). `sessions.sh`: a row with no role listed front or back in a fresh roles file counts as such; a stored role and the record's listing come first; a keeper entry, a retired entry, a side row,
a retired row and a name with no live row are not counted; a missing, stale, garbled or shapeless file and no `--roles` leave both lists as they were; read-only (registry and log unchanged). `backlane.sh`: the same through a real pass (the operation names the roles file's entries and not the rest; a stale file is not read);
the home catch-up: one `op lane subscription-1 <name>` with the rule's words for a front agent left on bedrock after step 3, a repeat tick and a second late agent in the window (the first not asked again); nothing for a window in which step 3 did not fire (never, or a later one), a stale, missing, at-threshold or above-threshold
reading (89% queues), a dormant or not-ready home lane, the front step off, `0` or invalid, the rule off; a pinned front agent held out and named, a side session, a pane-less row and a lane outside the order left; the front agents step 3 itself took not queued again in that pass or the next
(`hqueued` written by step 3); a refused operation gives a blocked line, records nothing and is retried; the dry run names the agent and writes and queues nothing; the next step 1 clears `hqueued`; off home no home catch-up line. Not covered, and why: the roles file's real contents
(stackshot's own tests cover the file; the suite writes its shape from interface 11 and the Overview), and the operation's own run of the move (`tests/lanefallback.sh`).

### `tests/sessions.sh` +15 (6 row-exists assertions, 9 role cases), `tests/backlane.sh` +4, none retired: the keeper as a mark on one agent in the roles file (Wed Nov 18th 2026)

stackshot makes a project's keeper a mark on one front or back agent (`"keeper": true` on its roles-file entry) instead of a separate name. The old form, an entry whose role is `keeper`, stays in the file until stackshot removes it. The back agents' lane rule counts a front or back entry that is not retired and never a `keeper` role, so a marked entry has to count with its own role and the old form has to stay out, or a keeper's session is moved to the wrong lane or not at all. Kept because that move touches a session people talk to.
Fakes only (a third roles file `sessions.sh` writes, six rows it adds and retires again; the setup discards its errors, so six assertions first check that each row exists, is live, carries `projects/x` and has no role: otherwise a row that failed to register would pass the "not counted" cases). `sessions.sh`: a marked builder (role back, flag, no separate keeper name) is a back agent and not a front one; a marked non-builder (role front, flag) is a front agent and not a back one; a flagged entry that is retired, an entry whose role is the old `keeper` with the flag and the same without it are not counted; an entry without the flag counts as before; read-only (registry and log unchanged).
`backlane.sh`: the roles file gains four entries (a flagged front, a flagged back, the old role with the flag, a flagged retired one) and the same four checks run through a real pass: nine fixture rows exist, are live and have no role; the flagged front entry moves with the front agents and the flagged back entry with the back agents though their rows have no role; the old role (flagged or not) and the flagged retired entry move nobody. The existing expected operations name the two new agents. No change for an entry without the flag: the unflagged entries (`mk-plain`, the old `keeper` role, `nl`, `dd` and the rest) are counted exactly as before, and a one-off comparison of the previous and the new `load_roles` on a real roles file gave the same dictionary (a manual check, not a suite case).
`web/tests/test_new_session.py`: two strings change with the spawn text ("the project's keeper was asked" for "the page's keeper was asked"; the substring `keeper was asked` that `sala_web/spawn.py` parses is kept), no case added. Not covered, and why: stackshot's own writing of the mark (its tests cover it) and the `keeper_agent` and `keeper_source` fields of its project record, which sala does not read.

### Every terminal draws in D2Coding 14px and the Shell keeps a key log: `web/tests/test_terminal_shell_font.py` new, 20 tests, and `web/tests/test_shell_keylog.py` new, 75 cases (Tue Nov 17th 2026)

The Terminal tab's frame, the Shell drawer's frame and the full-size page for any session draw in D2Coding 14px (ttyd's own face has no Korean glyphs); the Shell's frame alone (the drawer, and the full-size page when its `?arg` is the Shell session) also records what the keyboard sends to the terminal, for the
Hangul/English key that did nothing. A wrong answer is a Korean letter that is not two columns, a cell measured from the old face (a squeezed grid, a pane told the wrong size), a font
address that resolves under `/tty/`, a Terminal tab or another session left in ttyd's face, a key typed in a Claude session's frame reaching the log, typed text (a password, a Korean one included: the code, keyCode and Shift of the key behind an IME event spell it) in the log, a log that grows past its cap, one that others can read, or a bad client that gets
a character into the file.
`test_terminal_shell_font.py`: the source (the font hooked in the Terminal tab, the drawer and `terminal.js` for any session, the key log in the drawer and for the Shell session only, 14, the name, the font loaded before the options are set, the key rule in the code); a fake `term`
in a same-origin frame (the face and the fit once per term, again for a reloaded frame, a resize event when there is no `fit`, a term with no options and a font that does not load left alone, the font declared at an
absolute same-origin address with the cache-busting `v`, the Terminal tab styled once and not logged, the Shell frame styled once and logged, which keys and composition events are recorded with their flags (a composition event as {t, type}, never its text:
the queue holds none of a composed string), a typed letter, digit, space or Korean letter never, a name or code off the lists never, a Korean password on a 2-set
layout (IME keydowns that keep the physical code, 229 or the real keyCode and Shift, keyups with the Latin letter and its real keyCode) leaving no letter code, no real keyCode and no Shift flag on the queue or in a post while the Hangul/English key (`HangulMode`
with `Lang1`, 21), right Alt (`Alt`, `AltRight`, 18) and Enter stay readable, the page's lists equal the server's, batches of 50, the page hide flushing what waits); the real ttyd on a scratch tmux session behind one same-origin address: the file loads and `fontSize` is 14, the cell is a whole 7px
(a regression: without `size-adjust` xterm floored D2Coding's 6.99997 to 6), a Korean letter is two cells, the tmux window is as wide as the terminal's columns, real key events (DevTools) reach the 0600 log and a typed
`q` does not, the Terminal tab and `terminal.html` for the Shell session and for another one draw in 14px D2Coding with the 7px cell and a tmux window as wide as the columns, and only the Shell session's page logs the Hangul/English key.
`test_shell_keylog.py`: no browser, no tmux. A good batch is written one line an event and answered `{ok, n}`; 50 shapes of bad event are each dropped while the good one beside them is kept (a printable letter, digit,
space, punctuation, a Korean letter, a name with a non-ASCII letter, over 24 characters, with a newline at its end, wrong types for the code, keyCode, flags and time, a time out of range, an unlisted type, an extra or a
missing field, a composition event with a `data` field or any other), an IME event sent in the old shape (`Process` with `KeyG`, `KeyQ`, `Digit1`, `Numpad5`, `Space`, `Comma` and 229, with the real keyCode, with Shift, `Dead`, `Compose`, `Unidentified`, any
key with 229, an Enter during a composition) rewritten to keyCode 0, no Shift and a code that is empty unless it names a non-character key (`Process` with `Lang1` and `AltRight` keeps its code), never rejected or stored as sent, a Korean 2-set password (HangulMode, right Alt, Process keydowns with letter and digit codes, Latin keyups with real keyCodes 71, 75, 81, 72, 49,
Shift) with no `KeyG`, `KeyQ`, `Digit`, letter keyup, real keyCode or Shift in the file and the other keys still readable, every listed key name and code accepted and a name (`Hello`, `F25`, `Pause`, a one-letter name) or a code that names a character key (`KeyA`, `Digit1`, `Comma`,
`Numpad5`, `Space`) never stored, keyCodes kept only from the list (13 and 116 kept, 71 and 81 stored as 0), a composed password (start, several updates with growing text, end, sent with the text as a
buggy client would) leaving a file with no composed character, and every printable ASCII character as a keydown reaches no file; a body that is not a list, over 50 events, over 32 KB, not JSON or nested deep enough to overflow the
parser is 400; 403 cross-origin and 415 not JSON as the other POSTs; the file is 0600 (a loose one made so), never past 256 KB over 120 batches, cut to the newest unbroken half at a line start, with no temp file left; the
state folder made when missing; an unwritable one a plain 500; the endpoint named in the app's docstring and the README.
Not covered, and why: a real Windows keyboard and its IME (no browser here sends the Hangul/English key; the log is what finds out what it sends), the cell at a display scale other than 100% (xterm floors the cell to
whole device pixels at any scale; only 100% is run), and the bold weight (the font file has a regular weight only).

### `tests/ledger-recycle.sh` +9 checks, none retired: `sala reboot --status` after the boot half, and the give-up marker (Tue Nov 17th 2026)

`lib/reboot.sh` left the state at `step rebooting` for good: the boot half never wrote to it, so `--status` kept saying
the run was mid-reboot hours after the boot half had finished. The boot half now records `step booted` and `booted_at`
when it retires the marker, and `step boot-waiting` when it gives up on a hook (the marker retired too, as a `.done-` file, so `note --deliver` is not held back); `--status` shows
`step booted (finished <ISO>)` only when `booted_at` is set.
Covered, in the existing `ledger-recycle` suite beside the `reboot --resume` case (a marker from another boot, a fake
hook, `SALA_BOOT_ID` standing for this boot and a boot record naming it): the old `step rebooting` line before the boot
half; `--after-boot` with a hook that is up retiring the marker, `step booted` with a finish time in the state and the
status line; a state with no `booted_at` printing the plain `step booted` line, and `step resumed` with a stale
`booted_at` the plain line too; a hook that stays stopped (`SALA_REBOOT_BOOT_WAIT=-29` and `SALA_REBOOT_BOOT_GIVEUP=1` so
the give-up comes after one 10 s round) retiring the marker to a `.done-` file and leaving `step boot-waiting`, with no `booted_at`, in the state and
the status line; a saved note then delivering with a normal `note --deliver`, and `reboot --resume` after the give-up starting the late hook and resuming its step with no marker left. About 11 s added. Not covered, and why: a hook that comes up between the first report and the
give-up (the same path as the one that is up at once, after the report), and the shutdown half's steps (unchanged).

### `tests/op.sh` +11, `tests/psets.sh` +9, and the post wording in `lanefallback`, `monthlycap`, `nomaster`, `opparallel`, `spawn`, none retired: short Slack posts for finished and stuck operations (Sat Nov 21st 2026)

`sala op` posted one long block when an operation ended (a quoted title with the whole argv, the owner's words, a Details line, a
folded-in list, an exit code). It now posts the short shape of `op_post` in `lib/op.sh` (docs/subcommands.md, the `op` row): a
finished operation is one line, a stuck one a headline (with its step), one plain sentence of why, and the asked-by and log line;
an operation over several sessions carries the count and names only the failed or skipped ones. The suites that asserted the old
text now assert the new, and the posts are rendered into the test output.
Covered, in `tests/op.sh`'s new section (fixtures made with `mkfin`/`fin`, so no verb runs): a stuck `provision` with a step
(`❌ <step>:` in the verb's output) and the helper's sentence; a stuck one with no step, the helper's line carrying an exit code, a
path, a backtick command and a second sentence (one plain sentence left); the helper's line missing (the fixed sentence); a stuck
master retire (the one extra line, no command in it); 7 of 9 sessions failed (the count in the headline, five named, `and 2 more`);
exactly five failures (no `and N more`); a model batch all done (one line with the count); an `update` over two boxes. Every
post is also checked for what the old one carried (`plain_post`: no `--force`/`--only` argv, no `exit N`, no Details line, no
queue stamp, no quoted words of the owner). The existing cases check the exact one-line done posts (a recycle, a retire, a
single model change, 17 sessions through, a model batch), the 3-line stuck post of a recycle with `--update`, a revive that gave a
pane up and the `SALA_OP_STUCK=off` post.
`tests/psets.sh` covers the duplicate: a provision that ends stuck under an operation (`SALA_OP_ID` set, as the runner does)
exits 1, makes its set, starts the set's retry worker (which fixes and closes it) and posts nothing; the same failing run with no
operation over it posts once (the set's first post); a clean run and a run that leaves something for a person keep their posts
under an operation; `--only` that fails posts nothing under an operation and one fleet post without. The wording changes in
`lanefallback`, `monthlycap`, `nomaster`, `opparallel` and `spawn` are the exact new headlines (the lane fallback's count and
default-lane line, the one reason line under the headline (the cap and the day access returns, in `monthlycap`; `op.sh` adds a capped lane, another cause with no day, and none on record, which stays one line), the pinned session's `stays on` line, the master retire's one-line done and its stuck extra line).
Not covered, and why: the way a real stuck helper words its line (the tests stub it; the brief now asks for one plain sentence). The log
link was not there yet when this entry was written; it is the next entry's.

### `web/tests/test_oplog.py` new, 73; `tests/op.sh` +11: an operation's log at `/op/<id>`, linked from the post (Sat Nov 21st 2026)

The operation post's closing line gave the log file's path, which a phone cannot open. sala-web now serves the log read-only at `GET /op/<id>`
(`web/src/sala_web/oplog.py`, `web/README.md` *Operation log pages*), and `op_post` (`lib/op.sh`) writes the line as the Slack link
`<https://<host>/op/<id>|log>` when sala's web address is set (the origin of `SALA_SESSION_URL`, as `sala mockup` reads it), the path as before when it is not.
The log is a file that can hold what an operation printed, shown to whoever passes the site's sign-in, and read from an address a stranger could shape, so the
route's checks guard a path-building and a disclosure edge, not wording.
Covered, in `web/tests/test_oplog.py` (the app in process over a log folder the test makes): a log is served as `text/plain; charset=utf-8`, as the file is
(nothing parsed or taken out, markup and a token-looking string untouched); HEAD; a log over 256 KB is cut from its front, the first line says how much of how
many bytes is shown, the cut falls on a line start and the end of the log is what stays; a log of exactly the cap is not cut; a cut that falls exactly on a line start keeps the first line, one that falls inside a line drops its fragment; a cut inside a two-byte character
and bytes that are not UTF-8 are replaced, never an error; an empty log is an empty page; a missing log is a 404 `no such log`; 18 addresses that are not an id
(`../x`, a path past a good id, too short, too long, a leading dash or plus, a `.log` suffix, an encoded NUL or space, letters, full-width digits, a double
dash) are 404s while a good log and a file outside the folder exist, and the id check is a full match (a newline or a space around a good id is no id); `/op`,
`/op/`, a trailing slash and a deeper path are 404s; an encoded `..` never leaves the folder; a link, a folder and a pipe (which must not wait for a writer) are
refused; the `.out` and `.helper.log` beside a log are not reachable; POST, PUT, PATCH, DELETE, OPTIONS, TRACE and CONNECT are 405s with `Allow` on an id, a bad id and `/op`;
the four headers are on every 200, 404 and 405; a verb no list names (PROPFIND, MKCOL, PURGE, an invented one) is the same 405 with the headers; one line longer than the cap (with or without its newline) gives its tail after the marker `(first part of a very long line cut)`, and a tail with a newline gives no marker; the log dir is `SALA_LOG_DIR` read from the environment, else sala's config file (`~`, `$HOME`, quotes, `export`), else `~/.claude`, with `SALA_WEB_LOG_DIR` ignored, a relative folder under `$HOME` (not the working folder). The CLI's own post, the real `op_post`, is run under a temp `HOME` and its link is followed through the app built the way the service builds it (no sala environment, the same `HOME`): a default folder, a folder moved in the config and a relative one (CLI run from another folder) give a link that returns the log it wrote; a CLI-only `SALA_CONFIG`, `SALA_LOG_DIR` or relative `SALA_LOG_DIR` gives no link (the page would 404) and names the file; the config's line wins over the CLI's environment, as it does for the CLI. The CLI's reading of the config's `SALA_LOG_DIR` line agrees with the app's in each shape (`export`, double quotes with a space, a trailing comment, HOME plain and braced (one assignment per case, so each form is really read by both readers), the last assignment, an indented line, an empty value); an ampersand in HOME (a bare `&` in a replacement stands for the match in bash 5.2 and later) keeps the link for a plain, a braced and a tilde setting; a missing log, a symlink log and a write-only log (skipped when run as root, which reads it anyway) get the path, no link (the page 404s them), while a read-only log (owner-readable, not writable) still gets the link and opens (the same-user reading); the read-only case is skipped when the running user can still write the fixture (root can), since it must be readable but not writable; a separate web account (an ACL, say) lacking read or directory access, or reading what the CLI cannot, is not covered (the check is the CLI user's own and can err either way there; the repo's setup is one account); the folder is resolved in the worker thread, not on the event loop; the link check runs no config command (a command in the default config runs once, and not at all when the CLI was pointed at another config); an app built once follows a folder changed in the config at the next request, with no restart.
In `tests/op.sh`: with `SALA_SESSION_URL` set to an https address, and to one with a port and a path, the finished post's last line is
`asked by <session> · <https://<host>/op/<id>|log>` (host and port only, no path or fragment of the template); with it unset, empty, or a non-http scheme it is
`asked by <session> · log ~/.claude/salamander-op-<id>.log` as before; each is one post. With `SALA_LOG_DIR` moved in the default config file the link is still given (and with no address the path shows the moved folder), a relative one is under `$HOME` whatever folder the runner is in, and a CLI-only `SALA_CONFIG` or `SALA_LOG_DIR` (absolute or relative) gets the path with no link, the operation's files in the folder it names. The suite's runner makes the operation's log file before the run, as the unit's redirect does (the link is posted only for a log that is there).
Not covered, and why: the Slack rendering of the link and a real browser opening it (a Slack and a proxy sign-in are not in a test), and a web unit whose own
environment sets `SALA_LOG_DIR` differently from the config file (not supported: the setting is read from the config for both).

### `tests/op.sh` +32, none retired: the default-lane line for small batches, backtick runs and quoted paths in the post's filter (Sat Nov 21st 2026)

Three review points on the short post of `op_post` / `op_plain` (`lib/op.sh`). The lane fallback's default-lane line reached the post
only when the fallback moved two or more sessions (only that branch of `op_finish` filled the lines about no session), so a fallback
that moved the default lane and none or one session left it out; it now reaches `OP_PL` for every count, outside the five-entry cap.
`op_plain` read a double-backtick delimiter as an empty span, so ``cmd`` kept `cmd` in the post; a run of N backticks now opens a
span that closes at the next run of N (an unpaired opener drops the rest of the text), whole. Its path filter missed a quoted path and
a path after `=`, `:` or an opening bracket; those go as well, while a URL (a `:` followed by `//`) and a time (`04:00`) stay.
Covered, in `tests/op.sh` (fixtures made with `mkfin`/`fin`, `op_plain` called on text): the fallback that moved the default lane and
no session (the default-lane line is the only line under the headline), one session (the session named in the headline, the default
line under it) and two (the count, the default line); a double and a triple backtick span, two runs of different length inside one
span, and an unpaired double tick; a path in double and in single quotes, `file=/tmp`, `key:/etc/x`, `(path=/var/log)`,
`[/var/log]` and `<~/f>`; and, left alone, `https://host/x`, `http://h:80/y.`, `04:00`, `14:30` and a query string with `a:b`. The
earlier case of an unpaired single tick now expects the rest of the text dropped.
Five more cases come from a review of the filter, each failing on the code before: a quoted path with spaces (double and single
quotes) goes whole and a `. ` inside it no longer cuts the sentence (quoted paths are dropped before the sentence cut); a bare slash after a
key (`file=/`, `path:~/`, `dir=./`) goes; a closing bracket inside an unquoted token (`/tmp/customer]records.csv`) goes with the token, while
one at its very end stays with the bracket it closes; and the post no longer rewrites unrelated text (`retry() returned []` and `[3]` are kept:
a bracket pair is dropped only when a path or keyed path was its whole content, `[/tmp/a]`, `(path=/var/log/x)`).
A fourth round of review points, eight more cases (seven fail on the code before, the eighth pins the URLs): a backslash-escaped quote inside a quoted path
(`"/tmp/customer\" records.csv"`, and the single-quote form) no longer ends the redaction early; a bracketed path whose token holds a
closing bracket inside (`[/tmp/customer]records.csv]`, `(/tmp/a]b)`) goes whole (a closing bracket that a path character follows is part of the path); keys in a row
(`file=/ dir=./ path:~/`, and four colon keys in a row) all go, since the bare-slash rule for a colon key eats the space after it and runs
twice; and after `=` a double slash is a path too (`file=//srv/share`), while `key://srv/x` and `https://h/x` stay.
A fifth round, one point and nine more cases (all nine fail on the code before): a bracket pair that holds only a path ends at its own closing
bracket, not at the last one in the token. `(see [/tmp/a])` kept only `(see` and `[/tmp/a][3]` lost the unrelated `[3]`; now the text around the
pair stays (`(see )`, `[3]`), also for adjacent pairs (`[x][/tmp/a][y]`, `[/tmp/a] [/tmp/b][4]`), a pair inside another (`(a (b [/tmp/c]) d)`,
`[[/tmp/a]]`), a pair followed by a comma, and a keyed path in a pair (`[path=/x/y][2]`). The cases from the fourth round, where a closing bracket
sits inside the path, still pass.
What the filter does not try to catch: an unquoted path that contains a space, and a path built from anything but a leading `/`, `~/`, `./` or
`../` (a drive letter, a bare relative `a/b`); it is a courtesy against leaking a path into a phone post, not a parser.

### `tests/op.sh` +49, none retired: the post's path filter as one pass (Sat Nov 21st 2026)

The path rules of `op_plain` (`lib/op.sh`) were a stack of `sed` expressions, each fixed against the last review's shape and each leaving the next:
a closing bracket that ended the match in the wrong place dropped an unrelated `[3]`, a filename tail after a bracket (`]@records.csv]`) stayed in the
post, a mismatched closer (`[/tmp/a)]`) left a stray `]`. They are one `awk` pass now (`op_paths_awk`, run through `op_drop_paths`): it reads the
line once with a stack of the brackets around it, so a path ends where its own bracket closes, and the backtick-span helper (`op_drop_ticks`) reads it
once as well (it was quadratic in the number of backtick runs).
Covered, in `tests/op.sh`: every earlier plain-sentence case unchanged (forty-seven, all still pass), and forty-two new ones in the same loop:
- the three review points: `[path:/][3]` keeps `[3]`; a filename tail after `]` (`@`, `+`) goes with the path; `[/tmp/a)]` leaves no stray bracket;
- a closer left behind by a path that held brackets (`/tmp/a[1]`, `(/tmp/a(1))`) or by a path inside a bracket of its own (`see /tmp/a)`, `/tmp/a)))`);
- a key before a quoted path goes with it (`file="/tmp/a b"`, `file='…'`, `path:"…"`, `(file="…")`);
- an unclosed quote or bracket (`read "/tmp/a`, `read [/tmp/a`, `read (/tmp/a`), a path at the very end, a lone `/`, and an escaped space in a path;
- the four side effects the one pass accepts, pinned so they are not accidental: a pair that finds no closer of its own leaves its opener
  (`ok (/tmp/a]` gives `ok (`, `[/tmp/a]s` gives `[`, `[/tmp/a]and[/tmp/b]` gives `[`, `[/tmp/a]/tmp/b` gives `[`); none shows a path;
- trailing punctuation, adjacent paths, nested and adjacent pairs, `~/`, `./` and `../` roots, a sentence with non-ASCII words, and what is left alone
  (`and/or`, `a/b`, `3/4`, a `scheme://` URL, an apostrophe in a word).
Seven more checks: a line of two hundred thousand characters in five shapes (one long path, a double quote opened and never closed, a run of
`[/`, a run of backtick runs, non-ASCII text and then a path), each in a bounded wait and each finishing in a few seconds; awk failing (the
text goes on as it is, cut to its first sentence, never empty); and an empty text.
Not covered, by design: an unquoted path that contains a space (the part after the space stays), a path that does not start with `/`, `~/`, `./`
or `../`, a path inside a `scheme://` URL, and a closing bracket followed by `(` after a bracketed path (`[/tmp/a](x).csv]` keeps `(x).csv]`:
`[/tmp/a](3)` reads the same way), and a closed pair followed at once by `./` (`[/a]./b` keeps `./b`). It is a courtesy against leaking a path into a phone
post, not a parser.

### `tests/op.sh` +9, one replaced: a failing filter step, deep nests under mawk, a quoted path alone in a pair (Sat Nov 21st 2026)

Three review points on the one-pass path filter of `op_plain` (`lib/op.sh`), each checked before it was fixed.
- **A failing step sent the text.** With awk missing, `op_plain` went on with the text as it was, and the text holds the path and the command the filter exists
  to keep out of a post (`op_drop_ticks` is an awk pass too). It now answers a fixed sentence, `the reason is not shown here: see the log`, when any of its five
  steps fails (the line, the tick pass, the path pass, the two sed steps): never the text, never nothing. Covered: the tick pass failing, the path pass failing,
  awk missing from the `PATH`, sed missing from the `PATH`, each with a text holding a path and a command, each asserting the fixed sentence and neither of them.
  The earlier check that kept the text with awk failing is gone (it pinned the wrong behavior). What the post's other steps do on a failure, read: `op_one_line` is
  shell only; the post's own callers all go through `op_plain`; `sala_post` ends in `sala_slack_safe_send`, which on a failure sends its input as it was, and its
  input is already filtered (that filter only keeps digit runs between colons from drawing as emoji); the stackshot event text (`scrub_text`) is not a Slack post.
- **A deep nest was quadratic under mawk.** Measured with a closer per level around a path (levels 20000, 40000, 80000 as text of 80000 to 320000 characters): about
  0.23, 1.2 and 5.3 s under mawk, linear under gawk. The cost was the line built by concatenation, one character at a time (mawk copies it each time), and a copy
  of the stack per closer; the pass now writes each kept character as it goes and keeps its two stacks as arrays with a pointer (the tick pass writes its chunks
  the same way). After: 0.13, 0.24 and 0.47 s under mawk. Covered: a path inside 20000 and then 80000 nested pairs, and 20000 and then 80000 openers around plain
  text, each answer's start, the larger time bounded and bounded against the smaller (a quadratic one is sixteen times it).
- **`["/tmp/a b"]` left `[]`.** A quoted path alone in a bracket pair (or `key="path"` alone) now takes the pair with it, as an unquoted one always did, so
  `x ["/tmp/a b"] y` gives `x y`. Covered: the quoted pair, a keyed quoted pair, a quoted path in parentheses, the same with spaces inside the brackets (`[ "/tmp/a b" ]`
  keeps `[ ]`: the pair is not only the path), and a closer followed by a letter. Two earlier cases change their answer, `read ["/tmp/a b"] now` and
  `read (file="/tmp/a b"), ok` (`read now`, `read, ok`).

### `tests/op.sh` +5, none retired: a path pass that fails silently, nests inside a path (Sat Nov 21st 2026)

Two review points on the path filter of `op_plain` (`lib/op.sh`), each checked by a run before it was changed.
- **A path pass with no program or no output was an empty reason.** `awk ""` exits 0 and prints nothing, so with `op_paths_awk` printing nothing (it is a heredoc
  that cannot fail today, so this is a guard), `op_plain` answered a blank reason instead of the fixed sentence. `op_drop_paths` now fails on an empty program, and on
  an answer with no line end at all (a working pass prints its line end even for an empty answer, so a text that is only a path is still an empty sentence, which
  the callers' own fallbacks handle). Covered: `op_paths_awk` printing nothing, and printing a program that prints nothing, each asserting the fixed sentence; and a
  text that is only a path staying an empty sentence. The first form was not made a rule of `op_plain` (a blank answer from a non-blank text): that one is a
  legitimate answer for a text that is only a path.
- **Nests inside a path were not measured.** The deep-nest checks bracketed a path or plain text but never nested inside the path's own end. Measured under mawk at
  20000 to 160000 (a quoted path with N openers in its body; a path with N openers in its body and the closers after it; closers after a path; a bracket pair with N
  openers before the path): linear on every shape, about twice per doubling (0.01 to 0.5 s at 160000), so no fix. Covered: the path with N openers and the quoted
  path with N openers, each with the closers after, at 80000 and 160000, the larger bounded against the smaller.

### `tests/op.sh` the four nest checks compare the whole answer, none added or retired (Sat Nov 21st 2026)

The deep-nest checks of the path filter (`op_drop_paths`: a path inside nested pairs, openers around plain text, a path and a quoted path with openers in their body)
kept only the first six bytes of the answer, so a filter that dropped the last closer or the trailing letter at depth passed them. Each now compares the exit status,
and the checksum and byte count of the whole answer (`cksum`) with those of the answer it must give, which the test writes itself with `awk` and `printf` into a
file (never into a variable), at BOTH depths of every shape. Proof by mutation: with the filter made to drop its last character on an input over 100000 bytes, the four
old checks passed and the four new ones failed (the byte count one short, the checksum different); the filter was restored and all four pass.

### `tests/sessions.sh` +15, `tests/wrapup.sh` +1: the SessionStart hook records only for the claude in the row's own pane (Sun Nov 22nd 2026)

`SALA_SESSION_ID` sits in the pane's shell environment, so any `claude` started from that shell inherits it, and `salamander hook session-start` appended
that claude's conversation to the row's list (`lib/hook.sh`; the rule is in `docs/session-registry.md`, "The hook"). A throwaway on a private tmux server did
exactly that, and what is delivered to the row follows its latest conversation. Every check guards one of "a claude that is not the session names the row" or
"the session itself stops being recorded". With the id set, the hook now records only when `TMUX_PANE` is set, tmux reaches the fleet's server and `TMUX_PANE`
is the first pane of the live row's tmux session (the lookup `_inbox_push` makes); otherwise nothing is recorded or printed, the exit is 0 and one line goes to
`sessions.log`.
- `sessions.sh`: a claude on a second private tmux server (`TMUX` naming it), whose pane has the SAME pane id as the row's, for each source (`clear`, `resume`,
  `startup`); the fleet's server with the pane of another tmux session, a second pane of the row's window, and a second window of the row's session; a pane id the
  server does not have; no `TMUX_PANE`, with and without `TMUX`. Each: exit 0, no output, `sessions.json` byte-identical; the nine refusals are nine lines in
  `sessions.log`; an id that is no live row is refused the same way; the row's own pane (with the second pane and window beside it) records each of the three
  sources with its `why`. The existing hook checks now run in the row's pane (`TMUX_PANE`), as the real hook does; the fallback by the pane's tmux session name
  (no id) is the existing check, unchanged.
- `wrapup.sh`: the cleared background agent's context line is printed only to the claude in the row's pane: from another pane, or none, nothing is printed.
- Proof by mutation: with the refusal in `lib/hook.sh` switched off (`if [ -n "$_why_not" ]` made `if false`), `sessions.sh` failed eleven checks (the nine
  refusals, the log-line count and the unknown id) and `wrapup.sh` its throwaway check, while every own-pane check still passed; the check was restored and both
  suites pass.

### `tests/rename.sh` +16, `tests/opparallel.sh` fixture, none retired: the project record alone decides whether a rename has an entry to rename (Sun Nov 22nd 2026)

`sala rename OLD NEW` decided from `agent_unlisted NEW`, which falls back to `pages.py agent-listed` when the project record lists NEW or cannot answer; `pages.py` answered
"no project page for this name" with exit 0, which was read as "listed", so renaming a listed agent changed only the pane and its entry stayed under the old name. The decision is now `rename_record_plan` (`lib/common.sh`): the record
alone, `pages.py` never asked, both names read from one copy of the file. The stub `pages.py` logs every ask, the stub `client.py` moves the entry in the project record as stackshot's rewrite would, and the record lists the names the
in-place cases rename. A section of its own checks: the defect (OLD listed on `projects/bar`, NEW on none, the stub `pages.py` answering "no project page" with exit 0: the plan names `projects/bar`, one `post project-agent-rename
projects/bar OLD NEW --sender sala-rename` call, the pane and map row follow, `pages.py` not asked); NEW already listed (no call); OLD on no map (no call, not an error); a stale record (refused with the record's reason, in the run and
in the plan, no call, nothing changed); the same stale record with `SALA_RENAME_SYNC=1` (the hand rename is followed, the reason on stderr, no call); no record file with stackshot's client present (refused with "no project record at"),
and with no client either (nothing to ask: the pane renamed, since sala runs without stackshot); an existing record that cannot be read (`chmod 000`, no client either: refused with "is not readable", not taken for no stackshot;
skipped as root); a record rewritten between the two reads (a wrapper swaps the file right after the first read: both names still come from the first snapshot, no plan from a mix, and the second snapshot alone does plan a
rename, so the two are told apart) and the copy of the record removed after each plan.

`tests/opparallel.sh`: its rename round (every third round) was decided by the page check, so its fixture had no record entry for the old name; with the record deciding, the round lists the old name on `projects/foo` of the fixture
record while it runs (the file replaced whole with a fresh `generated`, removed after) and expects the client's `post project-agent-rename projects/foo OLD NEW` once and `pages.py` asked about neither name.

Proof by mutation (each run fails the test named): with `lib/rename.sh` and `lib/common.sh` put back to the old `agent_unlisted` / `pages.py` path, the defect run made no call and `pages.py` was asked, and the unlisted-OLD, stale,
sync and missing-record checks failed too; with the rename also asking `agent_unlisted`, the opparallel round failed on "pages.py was asked about the rename"; with the fixture's record entry removed, the round failed on the missing
client call; with `-r` in place of `-e` the unreadable-record check failed (the rename went ahead); with the snapshot switched off the mixed-snapshot check failed (a plan from two snapshots); with the copy left behind the
leftover check failed. The side-session and `sala-test-*` / `*-side-*` paths are unchanged (they still ask `agent_unlisted`).

### `tests/rename.sh` +15, none retired: the project record planner refuses what it cannot place, and tells an absent record from an unreachable one (Sun Nov 22nd 2026)

Three holes in `rename_record_plan` (`lib/common.sh`), each closed with checks that fail without the fix. The fixture record gains three more panes (`sala-test-r7` to `sala-test-r9`) and a helper (`recwith`) that writes a copy of
the record with a name added to the agents maps of the projects it is given.

- **OLD on two or more projects.** `project_record_agent` answers with the first match in sorted order, so the entry rename went to an arbitrary project. It takes a fourth argument, `unique`, and answers 4 with the keys when
  the name is on more than one map; the plan answers 3 and `sala rename` refuses with the keys named, nothing renamed (`--sync` goes on and says it on stderr). Checks: the run and the plan refuse with both keys
  (`projects/bar and projects/foo`) and no call; `--sync` follows the hand rename with the keys on stderr; the plan answers 3 with no project key, and with three projects names all three; NEW already listed with OLD on no map is
  still "nothing to rename" (rc 2).
- **A readable record that cannot be copied.** With no snapshot the planner read the live file twice, which brings back the mixed-snapshot case. It now refuses with "could not take a snapshot of the project record" (rc 1, the
  existing refusal shape); a record that cannot be read keeps the record's own refusal. Checks: an unwritable `TMPDIR` (`chmod 500`, skipped as root) with a readable record is refused in the run, and the plan answers 1 with that
  reason; an unreadable record with the same `TMPDIR` still says "is not readable"; a failing `cp` with a writable `TMPDIR` gives the same refusal and leaves no temp file.
- **`-e` is false behind a directory that denies traversal.** With no stackshot client such a record counted as absent and the pane rename went on. The planner now asks stat (`_record_stat`, a small `python3 os.stat`): only
  ENOENT and ENOTDIR are "absent"; any other error is "the record cannot answer" (rc 1, "cannot be reached (Permission denied)"). `project_record_agent` uses the same helper for its "no project record" and "is not readable"
  wording. Checks: a record under a `chmod 000` parent is refused with no client, with the client, in the plan, and followed with the reason on stderr under `--sync`; the record reader says "is not readable" for it; a path
  through a regular file (ENOTDIR) is still absent.

Proof by mutation (each run fails the checks named; the files were restored and the suite passes): with `unique` dropped from the OLD read, the two-project run renamed (one call), the plan, `--sync` and plan-answer checks failed;
with the snapshot failure falling back to the live file, the unwritable-`TMPDIR`, snapshot-plan and failing-`cp` checks failed; with `[ -e ]` deciding "absent" again, the four denying-parent checks failed (the run went ahead
with no call refused); with ENOTDIR counted as an error, the ENOTDIR check failed; with the reader's message taken from `[ -e ]`, the reader check failed ("no project record at").

### The spawn gate, retire asking first, and the read-back (Sun Nov 22nd 2026)

Every agent session sala creates is on stackshot's project record before its pane exists, a retire asks stackshot before it closes the pane, and a rename or a registration is read back. Revive, recycle, adopt and the relaunch
paths create no session and are not asked. The checks stub stackshot's `client.py` (`SALA_STACKSHOT_CLIENT`) and the name check (`SALA_AGENT_NAME_CMD`): no network, a private tmux socket, the compiled fake claude.

- **`tests/spawn.sh`, "THE SPAWN GATE".** A name the record lists: the pane starts and stackshot is not asked to register. Not listed and no `--role`/`--mandate`: refused (exit 3) with the reason and the register command, no
  call, no pane. Not listed with `--role` and `--mandate` (`--back` by default, `--front` on request; a project spawn the same): `post project-agent ... --sender sala-spawn`, and the stub records whether the pane existed at the
  call, so the check proves the pane starts only after the 200. Stackshot's 409, 403 and 400, stackshot not reached, and a 200 whose record does not show the agent (the read-back): each exits 6 with stackshot's reason and no
  pane or registry row; through the op queue exit 6 is stuck with no `claude -p`. A dry run says it would register and asks nothing. The closed exceptions list (`agent_gate_exempt`): `scratch-*`, `*-check-*`, `*-test-*`,
  `*-probe-*`, a name-less spawn, `--side`, sala's shell session; each skips the check with stackshot down, and an ordinary name is not exempt. The old `pages.py` path is still exercised where there is no record and no client
  (PR B removes it). The name check (stubs only, never the real endpoint): `agent_name_check` passes the key and the names as separate words, picks the first name stackshot calls valid, prints a prefix refusal's text and code to the caller
  (rc 2), reads a `listed` name as "already ours" (rc 3, not a refusal), reads `pending`, `hub` and `retired` as not valid, and treats a 404, non-JSON, a timeout, a missing or an empty command as unavailable (rc 1); `spawn --suggest-name` skips an invalid candidate, and with the route not live prints sala's own suggestion without alarm.
- **`tests/retire.sh`, "the agent entry".** The stub is asked first: the stub records that the pane still exists at the call and that the pane is closed after the answer, and exactly one call is made (no second call after the
  pane is gone). "line removed", "dropped", "not listed" go on and say so (a "not listed" or 404 for the row's project is asked again for each project the record names the session on, until an answer is not "not listed"; a 404 with no other project refuses, with the fix named); 422, 409, 502 (also a long reason cut in the middle, its end kept), 403, 400, stackshot not reached, an answer that is not JSON and a timeout
  refuse the retire with stackshot's reason and leave the pane, the claude, the registry row and the map as they were; asking again once stackshot answers goes through. A throwaway's name and a side session are not asked. A
  missing `client.py` and a session with no project still go on. `forget-row`, whose pane is already gone, keeps the after-the-fact call.
- **`tests/rename.sh`, "the READ-BACK".** After stackshot's rename answer the record must show NEW and not OLD: a record that does not stops the rename before anything is typed (tmux session and map unchanged); a record that
  does is read back and said; with stackshot's live answer unreachable the published record file decides. A side session listed through `post project-agent` is read back the same way (a 200 that changes nothing is refused,
  the side record and the row kept). The stub answers `get project <key>` from the same record file the pane rename edits.

### The spawn gate, follow-ups (Sun Nov 22nd 2026)

Seven review points on the spawn gate, each read against the code; five were confirmed and fixed with the failing check written first, one is deferred, one is a docs fix. Stubs only (`SALA_STACKSHOT_CLIENT`, `SALA_AGENT_NAME_CMD`), a private tmux socket, no network.

- **`tests/spawn.sh`, "THE SPAWN GATE".** The exemption's reach: a `*-test-*` or `*-probe-*` name that the record lists with the other role is refused on a `--project` spawn (exit 1), listed with the same role passes and shows the record's line, an unlisted exempt name still needs no registration and no stackshot call. A registration followed by a local launch failure (a wrapper makes `tmux new-session` fail): no session, the message says the name is registered and to run the same spawn again; the same spawn again starts the pane with no second registration; a retry that names the other side is refused by the record. The read-back refusal says to run the same spawn again. `--suggest-name`: when stackshot answers and calls every candidate invalid (taken, prefix, retired, hub, pending, listed) no name is returned, its reasons are printed and the exit is nonzero; a spawn with no NAME stops the same way; the unavailable cases keep sala's own suggestion.
- **`tests/retire.sh`, "revalidates BEFORE it types /exit".** The stub makes the pane busy during the ask, or replaces the tmux session under the same name: the retire types no `/exit`, kills nothing, keeps the row, and says the record is already off and a retry is safe; the retry once the pane is idle asks again and retires. A plain spawn's row with no project and no roles entry takes its project from the project record's agents map (the source is logged, `--dry-run` says it); a name on two projects' maps is not guessed: no call, the log names both.

### The spawn gate, second half: the checks read stackshot's project record alone (Sun Nov 22nd 2026)

sala asks no `pages.py` any more and a record that cannot answer refuses a spawn of a name the exceptions list does not cover. Every suite that used to stub `pages.py` (`SALA_AGENT_CHECK_SCRIPT`) now writes the project record
(`SALA_PROJECT_RECORD`) or leaves a `pages.py` tripwire that fails the run if anything calls it. Stubs only, a private tmux socket, no network. Counts are the `ok` lines of each suite's last run.

- **`tests/spawn.sh` (336 ok), rewritten on the record.** The setup writes the record from a `key, name, mandate, front|back` list (`rebuild_rec`) or from a file with an age (`mkrec`); no `pages.py` stub, no keeper message. New section "the record cannot answer":
  a record that is missing, stale, unreadable or of another schema, and a project the record does not have, refuse a project spawn of a non-exempt name with exit 6 and no plan (the reason and the way out in the message), and a plain spawn of one
  the same; a `*-test-*` name, `SALA_AGENT_CHECK=off` and a box with no record and no client (no stackshot) are not checked. A spawn with no NAME and no record names `gamma-foo-main` and is refused for it (exit 6); with the check off it starts.
  A registration with `--role` and `--mandate` whose read-back cannot be made because the published record is an hour old and does not list the name: exit 6, no pane, one registration call, and the message says the name IS registered and to
  run the same spawn again. The gate through the queue: exit 3 and exit 6 are stuck with no `claude -p`. Existing checks changed: a registered name's register command now carries the role cut from the project's -main agent
  (`--role sl`, `--role new`), the record carries `surface: slack` for the slack names so `--surface sala` is tried on a sala agent, and the `NO-PAGE` (exit 4) and keeper-message checks are gone with the code.
- **`tests/retire.sh` (114 ok), the three review points.** 4a: a second claude that appears in another pane of the session while stackshot is being asked is refused after the ask ("another pane of it now runs a claude"), the pane is left as it is, the
  message says the record is already off and a retry is safe. 4b: the registry row gave the conversation at the start and gives none after the ask: refused ("can no longer be read from the registry row"); a row that never had a conversation
  is retired as before. 4c: with no project known because the record cannot answer (missing or stale) and a non-exempt name: the dry run says `would WARN, not refuse`, the real run goes on and prints the "stackshot was NOT asked" line with the
  command to run later and writes a WARNING line to the retire log; a fresh record that places no project, an exempt name and a box with no stackshot say nothing; `forget-row` warns the same way.
- **`tests/rename.sh` (100 ok), `tests/side.sh` (106), `tests/opparallel.sh`, `tests/retire-own.sh` (277), `tests/backlane.sh` (218), `tests/stackshotpath.sh` (41).** The `pages.py` stub is a tripwire (side, opparallel, retire-own: one run is a failure) or gone (rename, backlane);
  rename gains "a stale record refuses a side session's rename to an agent name"; side: a project the record does not list is no refusal of a side discussion any more (the page-exists check is gone); retire-own: a stale record with a `pages.py`
  that says "unlisted" still refuses the no-words retire; stackshotpath: `pages` is no name of the path helper and `agent_check_script` is gone.
- **`tests/bgagents.sh` (272 ok).** A spawn that exits 6 (the record cannot answer) is a failed start at once with the record's reason, never waited out as a lag, and no start time is recorded; the placement read counts an agent as not placed and says why.

### `tests/unregistered.sh`, a new suite: an agent pane that is live here and on no project's agents map is posted (Sun Nov 22nd 2026)

A session can end up live on a box but under Unregistered on stackshot (a hand `/rename`, a pane made outside sala), and nothing noticed. `sala watch` now reads stackshot's published project record for every live agent pane that the spawn gate's one exceptions list does not skip, and posts the ones the record lists nowhere (`unregistered_tick` in `lib/watch.sh`; `watch --unregistered` runs it alone). Isolated HOME, a private tmux server, the compiled fake claude and a stub record under `SALA_PROJECT_RECORD`; one pane missing (`delta-demo-builder`), one listed, and a pane for each exemption (`scratch-*`, `*-probe-*`, `*-check-*`, a `*-side-*` name, a side session by its record, sala's shell, a generated throwaway by its registry tag).

- **a, one post.** A live non-exempt pane missing from a fresh record is posted once, and no post names the listed pane or any exempt one. One state key (`unreg.<name>`, first-seen and last-post epochs), one log line. The post says that stackshot shows it under Unregistered, names the project its name starts like, gives the register command's shape (`post project-agent <project> <name> --role <role> --front|--back --mandate "<one line>"`) and the rename route; it carries no time of day, zone or year, no alarming word and no secret.
- **b, back-off.** Two more runs inside the back-off post nothing; with the back-off at 0 the pane is posted again, and the post says it repeats.
- **g, grace.** With a one-hour grace a pane first seen missing is not posted (no post on a second run either), only its first-seen stamp is kept; with the stamp moved back past the grace it is posted, with how long it has been missing, and not again within the back-off.
- **c, nothing to post.** A box with no record file and no stackshot client is silent (no post, no key); `SALA_AGENT_CHECK=off` and `SALA_UNREGISTERED_CHECK=off` post nothing and keep nothing; with them back the same box posts the one missing pane.
- **d, a record that cannot answer.** A record written an hour ago, a garbage file, and a missing file with a stackshot client on the box each give exactly one "could not check" post and no per-pane post, once across repeated runs, again only past the back-off; the pane's own key is kept, and the "could not check" key goes when a fresh record answers again, after which the pane is judged against it.
- **e, clearing.** A pane that gets registered loses its key and posts nothing; missing again it starts a fresh episode and posts; a pane that is gone loses its key; a pane that becomes a side session loses its key; a plain `watch` tick (no master) runs the step and posts the missing pane.

Not checked: the real fleet's record and panes, the real Slack post (every post lands in a file), and the record's refresh timing (the grace is a number the suite sets).

### `tests/unregistered.sh`, three review points on a record that cannot answer (Sun Nov 22nd 2026)

Section `f` of the suite (the same isolated HOME, private tmux server, fake claude and stub record; the panes of the earlier sections that are not exempt are ended first, and a name-less `spawn` makes a tagged throwaway and a second row is tagged a side session in the registry only, with no side record file and no `-side-` in its name). Each case failed on the code before the fix and passes after it.

- **a, the registry tag comes before the count.** A record written an hour ago and only exempt-by-tag panes live (the generated throwaway and the registry-tagged side session): no "could not check" post, no per-pane post, no `unreg.<name>` key and no `unreg_record` key, over two runs.
- **b, an outage deletes no key.** The same stale record with one non-exempt live pane and a seeded `unreg.<name>` key for a pane that is not live: one "could not check" post that counts the one pane (the tagged panes are not counted), no per-pane post, and both keys still exist afterwards. With a fresh record that lists the live pane the next run deletes both keys and posts nothing; the existing clear cases in section `e` stay green.
- **c, the wording.** The "could not check" line says the panes this check could not read an answer for were not reported, no longer claims that no session was reported, and carries no time of day or zone. The `d` case that asserted the old sentence asserts the new one.

Not checked: that a healthy tick starts no registry process (the code asks only after the record answered "listed nowhere" or "cannot answer"), and a record refresh between two reads of one tick.

### `tests/unregistered.sh`, an outage tick that reads no pane keeps every key; the side-tag fixture is read back (Sun Nov 22nd 2026)

New section `h` of the suite (same isolated HOME, private tmux server, fake claude and stub record; it follows `f` and uses `f`'s two tagged panes). The watch now takes one record-level answer per tick, independent of the panes: a pane's read that gets "cannot answer", or, when no pane is read at all and a key of the watch exists, one read of the record for a name that is never a real session. While the record cannot answer (or a pane was counted) no `unreg.<name>` key and not the `unreg_record` key is deleted. The cases failed on the code before the change (the keys were deleted) and pass after it.

- **b, only exempt live panes.** A record written an hour ago, a seeded `unreg.<name>` key (its pane is not live) and a seeded `unreg_record` key: with only exempt panes live, first the two exempt by registry tag (the generated throwaway and the side session) with the other exempt names, then only the name-exempt ones, both keys are still there exactly as seeded after two runs and nothing is posted.
- **a, no live pane at all.** The same seeds after the tmux server is ended (an empty scan): both keys stay, nothing is posted.
- **c, a readable record.** With a fresh record the same keys go in both situations (tagged and exempt panes live, empty scan) and nothing is posted; the existing clear case of `f` stays green.
- **The side-tag fixture, `f` case a.** The pane meant to prove the side-tag exemption is read back from the registry before the tick and must be `side=1 throwaway=0` (and the throwaway pane `side=0 throwaway=1`). `sessions_py set <name> side=1` clears the throwaway tag a name-less spawn wrote, so the fixture was already side-only; the read-back now proves it. With the side half of `unreg_tag_exempt` temporarily broken (side passed as 0) case `a` of `f` fails, and it passes with the helper intact.

Not checked: that the empty-scan probe is skipped when no key of the watch exists (no process is counted), and a record refresh between two reads of one tick.

The `unregistered` suite has a case `d` for an empty scan, a stale record and ONLY the `unreg_record` key seeded (no `unreg.<name>` key): after the tick the key is still there and nothing is posted, and with a readable record the key goes. The empty-scan probe in `unregistered_tick` counts `unreg_record=*` as a key it could delete; with that pattern dropped from its `held` loop, the probe is skipped, the record is taken as answering, and case `d` fails (it passes with the pattern intact).

### `tests/ledger.sh` +9 checks, `tests/mod.sh` +4, none retired: a running tmux server with no session, and a resume line left unsent (Mon Nov 23rd 2026)

A bare `tmux has-session` (no `-t`) exits 1 on a server that is running but holds no session, which is what tmux.service
leaves (`exit-empty off`); `restore` and `revive` read that as "no tmux server running". `tmux_server_up` (`lib/common.sh`,
`tmux list-sessions`) now stands in at `restore`, `revive`, the watch's server check and the wrap-up, continued-in and
bare-pane ticks. `snapshot.sh` keeps the bare form on purpose (a running server with no session has nothing to save).
Separately, a resume line typed into a restored pane could sit unsent when the shell (ble.sh) was in multiline mode;
`resume_send` now looks for the line starting and, when it still sits at the prompt of a shell with no child and no claude
under it, sends one more Enter (or C-j when the banner shows), at most `SALA_RESUME_SEND_RETRIES` (2) times. A resume that
does not come up is reported with the last two lines of its pane (`pane_last_line_r`), and `restore` ends with
`did not come up: <names>`.
Covered, in `ledger`: the premise (an empty server answers `list-sessions` and a bare `has-session` says 1);
`restore --missing --dry-run`, `revive` and `restore NAME` on the empty server saying nothing about a missing server and
doing their work; with no server at all, `tmux_server_up` 1, `restore --missing --dry-run` would refuse, `restore` refused
and `revive` "nothing to revive"; a restore whose claude refuses to resume: the failure line with the pane's last lines
(the fake's error above the prompt) and the closing `did not come up: sala-test-b`. In `mod`, with a bash whose Enter is
bound to a command that logs it and does not accept the line (the stand-in for ble.sh's multiline mode): no banner, a plain
Enter and then C-j run the line once (two Enters seen); the banner showing, C-j straight away and no second plain Enter;
`SALA_RESUME_SEND_RETRIES=0` sending nothing more and `pane_last_line_r` reading the sitting line; a line that ran and left
the shell at its prompt getting no key. About 12 s added to `ledger`, 6 s to `mod`. Not covered, and why: ble.sh itself
(not installed on the runners; the stand-in reproduces only its effect, an Enter that does not run the line), and the
watch's server check on an empty server (the same helper; the suites that start no server keep their cases).

### The master path retired, stage 1: what the suites lost and gained (Sun Nov 22nd 2026)

Nothing keeps, heals, bridges or sets a master any more: `watch` has no master checks and no inbox report, `spawn --master`
and `master --set` are gone, `rename` moves no master, `pset_tell` has no master leg, the last-good config copy is gone. What
the suites lost is the checks of those flows; the watch-driving suites (`ledger`, `ledger-recycle`, `autorecycle`, `sets`,
`flags`, `laterlist`, `holdmatch`) only dropped `SALA_MASTER=` from their `watch` lines. Removed checks: `lanes` (the
watch on the api lane and on a claude.ai lane typing `/remote-control` or not into the master's pane); `retire` (the master
guard reading the resolved `--id` name); `stuckexit` (the check that `end_stuck_claude` refuses the master); `side`
(`--side` with `--master`); `smoke` (the master and master-session fields of the heartbeat: `machine.json` now writes both
empty, asserted live and in the git store); `nomaster` (the last-good copy refreshed by `--unset`, `master --set` clearing
the record, the lost-config exit 1 and its recovery, the pinned "no master session is configured, so it comes here" report
text and the old tmux-down log wording); `pset-target` (the live master winning, a master configured but not live leaving
items pending with `tellfail`, with and without a live target: 4 sections, as there is no master leg to win or to fail).
`psets` tells a `SALA_PSET_TARGET` session where it told the master (`SALA_CUE_TARGET` is no longer read there).

Added: in `nomaster` a `SALA_MASTER` line left in a config draws exactly one notice per value (one Slack post, one log line,
the `master_retired_warned` state key), a second tick posts nothing and exits 0, a changed value says it again, an emptied
line drops the key and posts nothing, the line added again warns again, `watch --check` prints the line, writes no state, posts
nothing and still exits 0 with its last line leading `healthy:` (provision's step judges the first 60 characters of that
line), and the plain `--check` with no master prints no warning; in `pset-target` a live session still named `SALA_MASTER`
hears nothing (no target: the Slack post; with a target: only the target hears); in `barepane` a pane named like the former
master, its claude killed, is revived once by the bare-pane revive like any other, no master skip in the log. Not checked: a
real systemd timer tick (the suites run `watch` directly), the Slack post's exact wording.

### The Shell's tmux session is made at start and by the full-size page: `web/tests/test_shell_start.py` new, 10 tests, and `web/tests/test_shell_open_on_terminal_page.py` new, 8 tests (Mon Nov 23rd 2026)

What it is: the Shell's tmux session (`SALA_SHELL_SESSION`) used to be made only by `POST /api/shell/open`, which only the drawer's script called when the drawer opened. A host that was just moved had no such session until someone opened the drawer once, and the full-size page (a bookmark, a restored tab, an old `/?arg=` link, "Open full size") loaded ttyd's frame on its own, where the attach command only prints `No tmux session named "<name>"`. The Shell is no Claude session, so no restore or revive brings it back. Now sala-web makes it once when it starts, if a tmux server already answers (`app.bring_up_shell`), and the full-size page posts the same open call, when its `?arg` is the Shell's name, before it sets the frame's address. A wrong answer costs the following: a Shell that says the session is missing on a moved host; a tmux server started bare by sala-web ahead of sala's own restore of the sessions; an app that does not start because tmux is missing, slow or refusing; a page left blank (or waiting without end) because the open call failed; a session made for any other name a page is asked to attach to.

Kept (`test_shell_start.py`, fakes for the tmux half): the start calls ensure exactly once when a server answers (not again at shutdown or by a request) and not at all when none does; ensure raising a tmux error, an OSError, a RuntimeError or a timeout, a hang held to the bound (`SHELL_START_WAIT`) and a server check that raises each print one stderr line and the app comes up and serves `api/config`. Kept (the same file, a real private tmux server: a socket of its own in a short `/tmp/hpt-*` TMUX_TMPDIR, an isolated HOME, both temp folders locked while the test runs and removed at the end, the server stopped by its own `kill-server`): with a server up the start makes the Shell session beside the one already there and touches nothing else, a second start leaves the same pane; with no server the start makes none and starts no server (`list-sessions` still fails after it). Kept (`test_shell_open_on_terminal_page.py`, the source): the one call to `api/shell/open` with the drawer's method, headers and body, awaited before `frame.src` is set, only under `arg === shellSession` (read from `api/config`), bounded by an abort at 8 s, and a catch with no throw; the served `/terminal` page loads `terminal.js`. Kept (the same file, the page in a headless Chromium against the app on a loopback port, `ensure_shell_session` replaced by a recorder that can be held or made to fail): with the open held the page has no frame, and once it answers the frame is there with `/tty/?arg=<shell>` and exactly one call was made; a refused open (502) loads the frame anyway; an open that never answers loads the frame after the bound; another session's name, a name that only starts with the Shell's, and no name make no call and load the frame as before. `conftest.py` points the default tmux socket (`SALA_WEB_TMUX_SOCKET`) at a name nothing listens on for every test, so a test that starts an app with `Settings()` and its lifespan can never find the user's own tmux server and make a session on it.

Dropped: the real ttyd behind the full-size page for the Shell (`test_terminal_shell_font.py`'s full-page cases already open `/terminal?arg=<shell>` against a real ttyd, with `ensure_shell_session` replaced, and now go through the open call). Not run here: the browser tests need Chromium, which the test host does not have; they run in CI's web shards. Not checked: a real sala-web restart on a moved host (the start-up half is a unit-level call with a real private tmux server, the page half a browser test).

### The master path retired, stage 2: no verb hands work to a master or unsets one (Mon Nov 23rd 2026)

`sala master` and `sala cue` are gone (unknown subcommands, exit 2), with `lib/master.sh` and `lib/cue.sh`; the queue no
longer unsets a master before retiring one (`op_shape` has no `OP_UNSET_MASTER`, the runner no unset step, the stuck post and
the hearing session's message no "master setting was cleared" line), `retire`, `close-shell` and `forget-row` no longer refuse
the session a config still names as `SALA_MASTER`, `reauth --done` has one branch (print the `sala op recycle --force` line,
exit 0) and `release-watch.sh` takes its CLI owner from `RELEASE_WATCH_CLI_OWNER` alone. Removed checks, by suite:
`nomaster` (32 check lines: `sala cue` with a master delivering into its inbox and its `--dry-run`, with none the pointer and
nothing delivered or logged; a plain `retire <the master>` and its dry run refused outside the queue, `op --plan` saying "would
unset SALA_MASTER, then retire"; `master --unset` on a real temporary config, 11 lines: the line commented out, the file parsing
and the other lines intact, `config` reading none, `--name`, `--json` and the plain verb reading "unset", the watchdog's records
dropped, idempotent, the session untouched; `op retire <the master>` unsetting first, a retire failing after the unset and an
unset failing, 11 lines: the log order, `unset_master` on the marker, the post); `op` (the stuck-post line for a master retire, 1);
`opparallel` (the master's retire as a solo operation, 1; the shapes check now expects the retire of a leftover
`SALA_MASTER`'s live session to be par with the shared lock, while the master's rename stays solo until the guards stage);
`retire-verbs` (the master refused by `close-shell` and `forget-row`, and the queue's would-unset plan, 3); `reauth` (the master
dry run and the real hand-over to `sala cue`, 2; the "nothing cued" wording is now "nothing queued"); `briefing/sdk.sh` (the
fake `sala master` answering `cli-owner`: the master winning over `RELEASE_WATCH_CLI_OWNER`, 1 of its 4 lines, the others now run with no fake).
Kept as live behavior: the guards with no master, the control with a master set, the boot hook's revive, the leftover-line
notice, the master doors of `retire-own` and `op_own_target_ok` (stage 3), `pset-target`'s session named like `SALA_MASTER`
hearing nothing (`psets` already had no `SALA_CUE_TARGET` since stage 1).

Added: `nomaster` checks that `sala master`, `sala master --unset` (config untouched) and `sala cue "<words>"` are unknown
subcommands with exit 2 and nothing delivered, that `op --plan retire` and `retire --dry-run` of the session a leftover
`SALA_MASTER` line names are an ordinary retire (no "unset", no "master session" refusal); `reauth` that `--dry-run` without
`--from` prints the same line with `<you>` and queues nothing, that a stray `SALA_CUE_TARGET` changes nothing and that
`reauth --help` names no master or cue. `tests/help-snapshot.txt` regenerated (the two verbs' lines, the `recycle` and `reauth`
wording). Not checked: a box that still has a `sala cue` allow rule or a script calling it (outside this repo).

### `tests/sleeping.sh`, a new suite: a session that sleeps is never revived, restored, failed or counted as missing (Mon Nov 23rd 2026)

New, 97 checks, none retired. A sleeping session's claude ended on purpose while its tmux session and pane-map row stay, so
every sweep that heals "a pane with no claude" would resume it: that undoes the sleep and, in a recycle set or a restore, would
count it as lost. Stage 1 of the feature builds the marker (`$SALA_SLEEP_DIR/<conversation uuid>`), the predicate and every
exclusion with no verb that sleeps or wakes, so each check makes the marker by hand and runs a marked pane beside an unmarked
control that is still handled as before (a control that is revived, restored or relaunched proves the exclusion is the marker's
doing and not a dead path). Checked: the predicate (by tmux name, no marker, a path-shaped id refused, mark, clear, list and
rename keep one line); the pane map, session registry and `sessions` JSON are byte for byte unchanged by a marker; the
bare-pane heal (a clock started before the marker is cleared, no revive, no "could not revive" post); `revive --only` refused by
name and the sweep's `N sleeping` count; `restore` (not in `ledger_missing` or `restore --missing`, `restore NAME` and the
compare after a reboot create no session); the deferred list and a recycle set (a sleeper's row dropped, the total reduced, never
`gave`); `stale_panes`; `lane` and `model` (the row only, nothing relaunched); `rename`, `retire`, `close-shell`, `forget-row`
(no `/exit`, the marker follows or goes), `adopt` and `box` (said as sleeping); `op revive|restore` (said, nothing queued, a mixed call
queues nothing); the wrap-up tick; the `sleeping` display in `sessions` and `spawn --list`; and `sleep_ready` with the one yes and each
refusal reason a pane can be made to show here (all but "no tmux pane"). Every kill is of one pid whose `/proc/<pid>/exe` is the suite's fake. Not checked: a real
sleep or wake (stage 2), the watch tick that will call `sleep_ready`, a real stackshot inbox.

### The master path retired, stage 3: the guards stop knowing a master (Mon Nov 23rd 2026)

`master_guard` is `fleet_guard` (its no-master half: the queue's cgroup admitted, `--dry-run` and `--check` through, a
non-Claude caller through, a Claude session refused with the queue pointer, and for a verb the queue has no shape for, such as
`adopt`, a reply that names no flag), `ops_guard` calls it, `--not-master` is gone from every verb and every internal call,
`lane --rescue <lane>` (the old mode), `--force` on `lane`, the lane fallback's master leg and the lane table's warning are
gone (the `--rescue` pane flag stays), `lib/guard.py` has no master exemption, `lib/hook.sh` no master lines, and
`lib/op.sh` no master doors (`op_own_target_ok` keeps the spawner, the tag and the any-session rule, and the revive and
restore doors no "is the master session" refusal). A config that still sets `SALA_MASTER` changes none of this: its session is
an ordinary pane and the watch's one notice is unchanged.

Removed checks, by suite: `rescue` (the `lane --rescue <lane>` sections, about 23 check lines: the refusal with no master, an
unknown or unlaunchable lane, the master's lane looking fine, the master's own pane, the lane it runs on, a target out as
well, `--force` on a switch and with `--rescue`, the table warning, the dry run, the rescue end to end with its lock, row, key
and `rescue` log line, `--force` off a healthy lane; the master and other panes of the suite); `retire-own` (the master
doors, 10 lines: the master ending any throwaway, the master and a plain-named row, a tagged row that is the master, the
revive and restore "is the master session" refusals, the two `mismatch` cases for a session made the master since);
`guard` (the master pane's exemption, 3 cases); `op` (the `master_guard` cases and the `--not-master` brief line, rewritten
rather than dropped); `opparallel` (the master's rename as a solo operation: rename is now always parallel-safe under the
share rule); `lanefallback` (the master moving last, by the rescue); `lanedormant` (`lane --rescue <lane>` refused for a
dormant lane, now `lane <lane> <session> --rescue`); `nomaster` (the `--not-master` pass case, and the control that a master
set lets a Claude caller outside tmux through).

Added: `rescue` that `lane --rescue <lane>` is refused for want of sessions, that `--rescue --all` is refused, that `--force`
is an unknown option and that `lane --help` names neither the mode nor `--not-master`; `retire-own` that a `SALA_MASTER` line
left in the config changes nothing for a session it names (queued by its spawner as any throwaway), opens no door for a
session it names to end a live spawner's throwaway, a project agent or a side session, and that `op retire --help` names no
master; `nomaster` that the same leftover line exempts no Claude caller outside tmux; `guard` and `op` that the leftover line
exempts nothing and that the guard's reply to `adopt` names no flag; `lanefallback` that a session a leftover line names is
an ordinary line of the plan. `tests/help-snapshot.txt` regenerated (the `--not-master` and `lane --rescue <lane>` lines and
the retire, lane fallback, model and hook wording). Kept for stage 4: the `SALA_MASTER` default, `SALA_BOOT_AUDIT`,
`SALA_HEARTBEAT_GIT=master`, the `unset SALA_MASTER` lines of the suites, `sets-master`'s name and the grep gate.

### `tests/sleepverbs.sh`, a new suite: `sala sleep` and `sala wake` through the queue, and a session that sleeps for real (Mon Nov 23rd 2026)

New, 74 checks; `tests/sleeping.sh` keeps its 97 checks (one expected text changed: a queued revive of a sleeper now says its claude
ended on purpose and names `sala op wake`, where stage 1 said it wakes in a later stage). Stage 2 of the feature adds the two
verbs and nothing that calls them on its own, so every check makes the call by hand against a private tmux server, an isolated
HOME and the compiled fake claude. Checked: `sleep` refusals, each with its one-line reason and nothing done (a name that is no
session, a front agent, a pane with no claude, a pane that is busy or asked something, a queued operation that names it, the
asker's own session, an unknown option, no `--force`); `--dry-run` says the plan and touches nothing; a real sleep (the marker
written before `/exit`, the claude gone by its pid, the tmux session and the pane-map row kept, the inbox hold released, a bare-pane
heal that leaves it alone); a sleep whose pane never reaches a shell clears its marker and holds nothing; `--list` prints the
sleepers; `wake` of a non-sleeper (a message, exit 0, nothing done), of a sleeper (marker cleared, resumed by its explicit
conversation uuid, resumed once), of one whose claude is already running (only the marker cleared), of one whose conversation is
live in another pane (refused, still asleep) and of one whose tmux session is gone (recreated); a raw call from a Claude session
refused with the `sala op` line, and the same call from the op unit let through; the queue (`sala op sleep|wake --only` with
`--item` or `--why`, no `--words`; refused for a name that is not live, is a front agent, is the asker, is not sleeping for wake;
the marker's shape and the per-verb plan and class); the runner for both verbs, including a sleep whose own queued marker names
the session (exempted by operation id) and a run stuck after the marker's row was tampered with; and the help text of both verbs
and of `sala op`. Every kill is of one pid whose `/proc/<pid>/exe` is the suite's fake. Not checked: the web and `sessions`
display of a sleeper (stage 3), stackshot's presence of a sleeper and delivery to it (stage 4), the watch tick that sleeps an idle
session (stage 5), a real stackshot inbox and a real Claude process.

### The master path retired, stage 4: config, defaults, docs and the grep gate (Mon Nov 23rd 2026)

The last stage removes what the earlier three left standing as settings and wording. `SALA_MASTER` has no default and is not
in `sala config` or `config.example`; a config that still sets it sources clean (nothing printed, no error), and the watch's
one notice per value is unchanged (`nomaster`; its text now reads "SALA_MASTER is retired and ignored"). `SALA_BOOT_AUDIT` is
gone and ignored with no notice. `SALA_HEARTBEAT_GIT=master` (the retired record-only mode) is read as `full`; the
`machine.json` keys `master` and `master_session` stay as empty strings, because they are a contract key pair (a removal
needs the contract's version bump first). `lanes_working` (unused outside two checks) is gone. Residual wording across
`lib/`, `bin/`, `install.sh`, `config.example` and the docs names no master; the dated entries above stay as they were.
`tests/sets-master.sh` is `tests/sets-self.sh` (the suite is about the invoking pane's relaunch by the self-worker, which never
needed a master), with its `suites.map` and `timings.json` rows; the `unset ... SALA_MASTER` words are out of 42 `unset`
lines in the suites.

Removed checks: `sleeping` (`sleep_ready` refusing the session a `SALA_MASTER` line names: it is an ordinary pane, and the
refusal is gone), `lanedormant` (the `lanes_working` line, which `lane_out` of the dormant lane two lines above already
covers). Rewritten, not dropped: `smoke` (`SALA_HEARTBEAT_GIT=master` now proves the retired value is read as `full`: git holds
the same `machine.json` and a `sessions.json`), `rescue` (the all-lanes reading is a loop over `lane_out`),
`neutral-install` (`sala config` has no `SALA_MASTER` line; it used to be an empty line).

Added, in `neutral-defaults`: a config carrying `SALA_MASTER`, `SALA_BOOT_AUDIT` and `SALA_HEARTBEAT_GIT=master` sources with
no output and no error; `sala config` lists neither setting; and THE GATE. `git grep -i master` over the tracked files may
match only an allowlist, and a new match fails with its `file:line`. The allowlist is, by file: the two history docs
(`docs/test-coverage.md`, `docs/stackshot-contracts.md`) and the suite of the retirement itself (`tests/nomaster.sh`), whole;
the gate's own file; the token `SALA_MASTER` and the state key `master_retired_warned` in `lib/watch.sh` (the one notice) and in
`docs/subcommands.md` and `docs/design-notes.md` (which describe it); the heartbeat's `master_session` and `"master"` keys and
the retired `master` value in `lib/heartbeat.sh`, `docs/heartbeat-store.md`, `config.example` and `tests/smoke.sh`; in the
suites, `SALA_MASTER` (the leftover-line checks), `not-master`, `*master*` (negative assertions) and the suite name `nomaster`
(also in `CONTRIBUTING.md`); and web/'s look-alikes (the git branch named `master`, stackshot's own "the master box", a fixture
with the contract keys). The gate plants one line it must reject and one it must accept, so a gate that went blind fails.

### Sleep stage 3: a sleeping session shows as sleeping (Mon Nov 23rd 2026)

New `tests/sleepshow.sh` and `web/tests/test_sleeping_sessions.py`; `tests/sleeping.sh` keeps its checks (one expected text changed: `sala sessions --json`
now carries a `sleeping` key on the sleeper's row, where stage 1 had none). Stage 3 adds the display and the contract and nothing that sleeps a session on
its own (the idle tick is stage 5). `tests/sleepshow.sh` runs in a temporary HOME with a hand-made registry, pane map, markers and live registry files, no tmux
server and no claude, and checks: `sala sessions` says `sleeping` in STATE for the sleeper and `live` for a control, with one line under the table giving
the time in `SALA_TZ` (Sun Nov 22nd 15:10 KST) and the wake; a retired row and a marker with no registry row add nothing; `sala sessions --json` has the
`sleeping` key (the marker's ISO-Z time) on the sleeper's row alone with `state` still `live`, the control's keys exactly the registry's, and no key at all
without a marker directory; the heartbeat's `sessions.json` gets a row for the sleeper keyed by its conversation uuid with `sleeping` added, none for a
stale marker (no pane-map row) or a retired one, and none twice for a conversation a live row already has; a second run changes no byte; `session-registry.json`
carries `sleeping` on the sleeper's row only; after a wake (marker removed) the `sessions.json` row is gone and the registry row loses the key; the
contract text (`contract-version: 51`, its changelog line and no later one, the index row, interface 35 naming the marker directory and line, the `sleeping`
field in `sessions.json`, `session-registry.json` and `sala sessions --json`, `sala op wake --only NAME` and both doors of the wake); and the `sessions`
entry of the help. `web/tests/test_sleeping_sessions.py`: `read_sleeping_sessions` (a marker plus a pane-map row is a session with pid 0, status
`sleeping` and the marker's time; a marker with no pane-map row, a bad name, a dotfile, a conversation or a name a live session already has, and a missing
marker directory list nothing); `api/sessions` and `api/overview` carry `sleeping` on the sleeper and on no live row; a sleeper has no pid to open, read or
send to; `POST /api/wake` queues `sala op wake --only NAME --from sala-web --words "<owner>, via the sala web page: …"` and returns the operation id,
says `awake` and queues nothing for a name that is not asleep (sala is not run), passes a refusal on (409) and an odd answer (502), and refuses a body with no
valid name (400); the sleep time is written in the page's zone (KST, Dubai in the tests), never UTC (`sleptAt` run in node); and, in a headless Chromium
where one is installed, the sidebar marks the sleeper `sleeping` with its time in the tooltip and a live session not, the Overview row says `sleeping`
with the time, and opening a sleeper asks the wake once, follows the queued operation, shows a failure with a retry button and stops following once the
session is awake. Not checked: stackshot reading the key and waking a session on a message (stage 4), the watch tick that sleeps an idle session (stage 5)
and a real wake end to end from the page (a real sala, a real claude).

### Sleep stage 5: the watch's sleep passes (Mon Nov 23rd 2026)

New `tests/sleeptick.sh`; `tests/sleepshow.sh` follows the contract text (version 52, the changelog line for 51 and for 52, none later). Stage 5 adds `sleep_tick`,
which puts idle projects to sleep from the watch (see the next section), **off by default** (`SALA_IDLE_SLEEP=on|1|yes|true` turns it on; the live configs do not set it), and `wake_tick`,
which is always on and wakes a sleeper that has a stackshot message line waiting. Both run `sala sleep` / `sala wake` as the CLI, as the watch runs
`revive --only`, so the verbs' refusals and re-checks apply; `inbox_line_waiting` is the one predicate for a message line that `sleep_ready` and `wake_tick` share. A wake writes a wake stamp
(`$SALA_SLEEP_DIR.woke/<conversation uuid>`) that keeps the tick off the session for `SALA_SLEEP_AFTER`. `tests/sleeptick.sh` runs on a private tmux socket with the
compiled fake claude and an isolated, locked and removed HOME, with sleepers made by hand (`sala sleep NAME…`). Checked: `sala config` prints `SALA_IDLE_SLEEP` (`off`), `SALA_SLEEP_AFTER`, `SALA_SLEEP_QUIET` and `SALA_SLEEP_PER_TICK` and
the values set; `config.example` documents the idle knob; the wake tick with the idle tick off wakes the sleepers with a line in `hub/` or `msg/` (one with a held key too), each once on its own
conversation, not past `SALA_WAKE_PER_RUN` (the rest on the next run), not a sleeper with no line, not for a notice, not a session that is not asleep, one
`wake: woke NAME — inbox line waiting` line each, `watch --wake --dry-run` changes nothing, and the inbox files stay byte for byte as before; the routing fields are matched exactly (a line for `<name>-extra` and a text that only mentions the name or the conversation id wake and
refuse nothing, in `tests/sleeptick.sh` and `tests/sleeping.sh`; a line routed by name or by conversation id does); with a cap of one the wake preview skips a session in retry backoff and names the one the real run acts on, which the real run then does; and the wake skips, without a failure stamp,
a candidate whose pane-map row no longer holds its conversation id. Not checked: a real fleet's first run with the tick on (the dry run is how an owner looks first); the sleeper staying asleep across a
reboot is stage 1's (`tests/sleeping.sh`: no revive, restore or heal brings it back); stackshot writing the message line (its own side); a real claude's registry
row after a resume (the stamp makes the tick independent of it).

### Gone sessions in `tests/barepane.sh` +17, and `tests/orderpanes.sh`, a new suite, 7 (Mon Nov 23rd 2026)
A host-wide out-of-memory stop ended three panes' systemd scopes in one minute: each tmux session closed with its claude, the tmux server stayed
up, nothing noticed (`bare_tick` only sees a session that exists, and `ledger_missing` fed the post-boot report alone), and the watch had skipped
every run for a quarter of an hour on its "a revive is running" exit. Two paths could lose a conversation unnoticed, so both are checked.
`watch`'s `gone_tick` (`lib/barepane.sh`) posts a mapped session whose tmux session is gone once per session per incident, before that exit, and
restores nothing. In `barepane`, with a fake long revive process holding the exit true (a copy of bash named like `salamander revive`, killed by pid
only when its `/proc/<pid>/exe` is that copy): the first tick starts a clock for the two killed sessions and not for a sleeping, a retired or a
side-done one; nothing posts inside `SALA_MISSING_GRACE`; the next tick posts ONE post naming both and `sala restore --missing`, saying watch restores
nothing, with the busy skip in the log; no tmux session came back by itself; later ticks post nothing more; a session that exists again closes its
incident (its key goes, the other's stays), and its next loss posts again for it alone; `SALA_MISSING_CHECK=off` keeps no clock and posts nothing, then
on again, a fresh grace and one post; a held recycle lock keeps no clock (nothing posted, "standing aside" in the log) and the grace starts after it.
`orderpanes` guards the other half: `ordered_panes` read every pane's whole transcript into one string on every revive to find its bridge id, and a
conversation of about 850 MB took about 6 GB, the biggest process on the box when the out-of-memory stop came. It now reads from the end in 4 MiB
pieces, at most 64 MiB back. Checked: the order (the API's time for a bridge id, the mtime otherwise, the last of two records, a record cut by a piece
boundary found whole), a 600 MB sparse transcript under a 900 MB address-space ceiling with a control showing the old whole-file read fails under it, and
the reach (`SALA_BRIDGE_SCAN_MAX`: a record further back falls back to the mtime). Not checked: the real sessions API (a file stands in for its answer,
`SALA_CLOUD_SESSIONS_FILE`), the systemd scope policy itself (a drop-in outside this repository; `docs/setup-notes.md` says where), the exact post wording.

### Sleep of inactive projects (Mon Nov 23rd 2026)

New `tests/sleepproject.sh`; `tests/sessions.sh` gains a `project-sessions` check. The watch's idle tick no longer picks sessions: it puts a whole **project** to sleep (every session, front agents too) when the project is quiet (no external anchor notice and no input from its owner for `SALA_SLEEP_QUIET`, two days, read from `client.py project-activity --json` or the command in `SALA_ACTIVITY_CMD`), every one of its sessions passes `sleep_ready` in project mode, and it is not pinned; at most `SALA_SLEEP_PER_TICK` (1) project per run, the quietest first. Still **off by default**. `tests/sleepproject.sh` runs on a private tmux socket with the compiled fake claude, an isolated, locked and removed HOME and a stub activity command; 16 sessions in 8 projects. Checked: `sessions.py project-sessions` lists each live agent under its project key (no `projects/` prefix) with its role, leaves out a row with no project, and is read-only; `sala config` prints the knobs; the pins (`--pin KEY [--why]`, `--unpin KEY`, `--pins`; a `projects/` prefix read as the key, a bad key, two modes together, a name beside the pin and `--why` alone refused; the files beside the marker folder, never in it); with the tick off (unset, garbage, `off`) a full tick and `watch --sleep` write no marker, end no claude and log no `sleep:` line; `sleep --candidates` and `watch --sleep --dry-run` print the same per-project lines (state, both ages, first reason: a recent anchor notice, a recent owner input, a pin with its reason and the unpin hint, one session with a scheduled job each keep the whole project awake; the quietest project is marked and the others wait), follow `SALA_SLEEP_PER_TICK` and `SALA_SLEEP_QUIET`, leave out a background agent with no project and change nothing; the activity call fails safe (a command that fails, with its stderr line, prints nothing, prints non-JSON, lists no project, has the wrong shape, does not answer in time, or no source at all: no project is marked, the tick sleeps nothing, `--project --dry-run` refuses with the reason); a project the answer leaves out has had neither and is quiet; a `projects/` key is read as the key; a message line waiting for one background agent holds its whole project; `sleep --project` refuses a project that is not quiet, pinned, with work in flight, unknown or badly named, or given a session name, and touches nothing; on, a cap of 0 sleeps nothing, a full tick sleeps exactly the quietest project's sessions (marker, claude ended, tmux session and row kept byte for byte, one `sleep: put project KEY to sleep (N session(s); …)` line), the others and a background agent with no project keep running, a project in its retry wait is skipped in the preview and in the real run, which takes the next, and no log line ever names a single session; a message line for one sleeper wakes that session only, the rest of its project stays asleep, the project reads `awake (2 of 3 asleep)`, the wake stamp holds the project back, and with the stamp aged the tick puts the last awake session back to sleep. Not checked: a real stackshot answering `project-activity` (stackshot's own PR; the stub follows its documented shape), a real fleet's first run with the tick on (the dry run is how an owner looks first).


### An image the web page attaches always reaches the session (Mon Nov 23rd 2026)

A photo over the 20 MB limit was refused with a bare 413, and a file that came through with no bytes showed "Image upload failed: empty body". The page now reads the file first (once more after 150 ms when the read is empty, then "That image came through empty"), and redraws an image that is over the limit or over 4000 px on its long side on a canvas before it goes up: a PNG when a pixel is see-through, otherwise a JPEG, stepping the quality and then the size down until it fits, or saying in words that it cannot. The server's 413 now names the limit.

New `web/tests/test_image_shrink.py` (headless Chromium, 7 tests, skipped without one; the images are made in the page and the biggest is a 5000 x 2500 gradient; the byte limit is lowered in the page for the size steps): a 5000 x 2500 image uploads as a JPEG of 4000 x 2000; a 4500 x 1000 image with a see-through background uploads as a PNG of 4000 x 889 with its alpha channel; a 200 x 100 image uploads byte for byte as it was; an image over a lowered limit steps down until it fits and keeps its shape; one that cannot fit shows the "could not be made small enough" line, leaves no chip and stores nothing; a file with no bytes shows "came through empty" and stores nothing; a file whose first `arrayBuffer()` is empty is read exactly twice and goes up. `web/tests/test_upload_files.py` +2 (4 parametrised limits): the 413 says "that image is over the limit of 2 MB / 1.5 MB / 512 KB / 900 bytes for one image", nothing is stored for it, an image of exactly the limit is accepted, and an empty image body answers 400 "that image came through empty".

### One Ctrl+V, one chip; a big PNG goes up as a JPEG; a refused send says why (Mon Nov 23rd 2026)

A desktop Ctrl+V of a 3000 x 4000 image stored two byte-identical PNGs of 19 MB 38 ms apart (two uploads started in one task), the first send answered 200 and the transcript held only the text, and the next send was refused with a 409 that left no reason in sala-web's log. The page now makes one chip for image Files of one paste or `beforeinput` that hold the same bytes, counts the one-second gesture window from when the later link began (a big clipboard image takes a second or more to read), re-encodes a PNG or WebP over 5 MB with no see-through pixel as a JPEG even within the 20 MB limit, logs every refused send and upload with its path, status and reason, and says in words why a send failed when the server gave no reason or no answer came.

New `web/tests/test_paste_one_chip.py` (headless Chromium, 3 tests, skipped without one): a paste event with two Files of the same bytes (other names and times) makes one chip, the same size and other bytes make two, two identical `beforeinput` Files make one, and two identical text files stay two file chips; a paste, its `beforeinput` and the `<img>` after it, each read taking 1.2 s, make one chip (it made two before); a real trusted Ctrl+V of a 3000 x 4000 image of about 15 MB on the clipboard makes one chip and one stored file, a JPEG smaller than the clipboard's PNG, with the typed text kept. `web/tests/test_image_shrink.py` +4 (the threshold is lowered in the page): a big opaque PNG goes up as a JPEG of the same pixels and fewer bytes; a PNG under the threshold, a big PNG with one see-through pixel and a big JPEG go up byte for byte. New `web/tests/test_send_failure_words.py` (headless Chromium, 4 cases): an empty 409, a 502 with a proxy's page, a refusal with a reason and a request that never got an answer each show their words after "Not sent:". `web/tests/test_send.py` +3 and `web/tests/test_upload_files.py` +1: every refused send and upload logs `<what> refused: <path> <status> <reason>` (400, 403, 415, 404, a 409 for a box that holds text, an error raised inside as 500, 413 and 400 of an upload), an accepted one logs nothing, and neither the typed text nor the text in the pane's box reaches the log. Not checked: the clipboard of a real desktop browser that offers one picture twice (the page code and the test use the shape that the field report's timing points to; no browser trace of the original paste exists), and what the pane's Claude Code does with an image of any one size (its limits are read from its code, not exercised).

### Sleep of inactive projects: keys with a slash (Mon Nov 23rd 2026)

`tests/sleepproject.sh` gains a section for the page-style project keys stackshot's `project-activity` answers with, such as `team/alpha`, which the first version refused as "not a project key". A key is now one or more words (letters, digits, then letters, digits, `.`, `_`, `-`) joined by single slashes, at most 200 bytes; empty, `..`, a dot word, a leading, trailing or doubled slash, a space, a shell character, a `%`, a newline, a tab and any control byte stay refused. Checked: `--pin team/xs` writes one file, `team%2Fxs`, and no sub-folder; `--pins` shows the key decoded beside the plain key `p-delta`, whose file keeps its old name; a pin file written before slash keys is read as it was; `team/xs`, `team_xs`, `team.xs`, `team__xs` and `team-xs` are five files and five lines of `--pins`, and unpinning a plain key takes only its own file; 22 bad keys are refused by `--pin`, `--unpin` and `--project --dry-run` with nothing written; a project tagged `projects/team/xs` is grouped as `team/xs`, read from a `projects/team/xs` key of the activity answer, shown by `--candidates` with its quiet ages, dry-run as "would put 2 session(s) to sleep together", refused while pinned, put to sleep whole by one tick and woken one session at a time; a project tagged with a key sala cannot sleep (`bad$key`, which the registry takes) and never active, so first in the order, is no candidate in `--candidates` (it says why) and takes no place in the run, so the same tick sleeps `team/xs`, no failure line and no retry time are written, and `--candidates` and the tick agree. The tick's cap is driven with a stub of the verb: a project refused before anything was touched leaves its place to the next candidate of the run (cap 1 and cap 2), one that was started (a session slept, or a failure after the checks passed) uses the place, cap 0 asks nothing, a project's retry time is kept and read under a key no other project shares (`sleep_state_key_r`). Not checked: a real stackshot answering with a slash key (the stub follows the documented shape).

### The side panel's "Show sleeping sessions" box (Mon Nov 23rd 2026)

New `web/tests/test_hide_sleeping.py` (10 tests; 3 run anywhere, 7 drive a headless Chromium and are skipped without one), `web/tests/test_prefs.py` (+1 test, +1 refusal case: the `showSleeping` pref is off by default, kept beside the other keys, and refused unless true or false) and `web/tests/test_sleeping_sessions.py` (its two sidebar checks now start with the box checked, because a sleeper is no longer listed by default). The page leaves sleeping sessions out of the side panel unless the box is checked; the pure rule (`sleepersKept` in `shared.js`) is run in node: off drops the sleepers and keeps the others in order, the open sleeper stays and its sleeping neighbour does not, a project that only sleeps lists nothing, on returns the same rows, a pref the server never sent reads as off, a `sleeping` key that is an empty word still counts as a sleeper. The page draws its list through it and saves the box. In the browser, over a stub of `api/sessions` with an all-sleeping project: off by default the sleepers have no rows and the all-sleeping project no heading; on lists everyone in place with the sleepers marked and the headings back; the box is a `label.toggle` right after "Show all sessions" with a tooltip; an open sleeper stays with its project, the next open sleeper replaces it and leaving for the Overview drops it; the background-agent box and this one combine; the choice is kept by the server and survives a reload, and another device's change shows on the next load; the prefs route refuses a non-boolean. Against the app's own server with a real sleeper: the Overview lists it while the side panel does not, and still lists it with the box checked; an open real sleeper stays listed and leaves when the Overview is opened. Not checked: the look of the two rows in the panel's footer (the second drops its own top rule).

### Drain mode: `tests/drain.sh`, new, 78; `tests/busyhooks.sh` and `tests/holders.sh`, the waiting line changed (Mon Nov 23rd 2026)

Two builder panes started new subagents and monitors every few minutes, so they never reached a turn end with nothing in flight, and a recycle waited on them for hours. The waiting line only asked them to stop. Now, while a relaunch waits for a session (its flag under `waiting/`), the PreToolUse hook (`salamander hook pre-tool`, matcher `Bash|Agent|Task|Monitor`) refuses the session's own new background subagent, Monitor and Bash call with `run_in_background` true. A wrong answer here is a session that cannot work (a deny of a call that should pass: a subagent's own call, foreground work, `sala note` and `sala ready` that leave the pane's work), or a refusal that never lifts, or a hook that fails the call it was meant to watch.

Fakes only, in an isolated, locked and removed HOME: PreToolUse inputs in the CLI's shape built by python and fed to the real verb, flags raised with `waiting_raise`; no tmux, no claude, nothing killed.

Covered: the three calls (Agent, its older name Task, Monitor, background Bash, also with pretty-printed JSON) denied with `permissionDecision: deny`, one valid JSON line, a reason that says finish the turn, leave `sala note`, run `sala ready`, that the refusal ends with the relaunch, names the call and the relaunch's kind (a recycle, a reboot of the host), and never carries the call's text; the same calls allowed with nothing waiting, for another session, with `agent_id` in the input (each of the three, and an `agent_id` that follows a 60 KB input) and after the flag is cleared; foreground Agent and Bash, `run_in_background` false, `sala note`, `sala ready`, TaskStop, Read, and commands or prompts that merely quote `run_in_background` or `agent_id` stay allowed; `SALA_DRAIN=off` (environment, `0`, and the config file) allows and `on` or a config that does not mention it denies; `SALA_DRAIN_DENY_TEXT` words the reason and a quote and a backslash in it survive the JSON; doubt allows (empty, not JSON, an array, no session id, no tool name, a short id, an id with a path or `%2f` in it, a cut input, another tool's name), a 300 KB prompt is still decided, an unwritable log and a checkout with no `common.sh` never turn an allow into a deny or a failure; one log line per refusal with the session and the tool and never the command; the fleet guard still denies a reboot with a flag up and without, and lets a harmless command through; with nothing waiting (and with a flag up for a call that is no Agent, Task, Monitor or background call) the hook starts no process (empty PATH); the waiting line says a new background subagent, monitor or background shell is refused until the relaunch, and with `SALA_DRAIN=off` the older request, and the PostToolUse hook gives it once.

Changed: the exact waiting line in `busyhooks.sh` and `holders.sh`; `tests/help-snapshot.txt` carries the new `hook pre-tool` help.

Not covered, and why: the real CLI's PreToolUse input for a subagent's call (the `agent_id` field is the one the notice suite already relies on, and where the CLI puts it in the object is not assumed: the hook reads the whole input), a background subagent that its own definition starts in the background with no `run_in_background` in the call (the hook cannot see it), the registration of the hook in a machine's `settings.json` (outside this repository; `install.sh` says when the matcher lacks Bash, Agent or Monitor), and how the reason reads to a person (by eye).

### A routine flag closes one pane short (`tests/flags.sh` section 6b and 10e: +29 checks)

One pane that never goes idle used to hold a whole flag open for hours, with its result post, the next flag and the panes' rest
behind it. A routine flag (src `auto`, or an automatic CLI update, `routine=1` in the set) with N of at least 3 panes now closes at
N-1 of N, the straggler goes onto the deferred list and the hook names it as skipped. Checked on the fake-pane table (6b): N=5 with 4
back and one held closes with ONE ✅ post naming the straggler (no "closed at", no claude.ai line), a deferred row carrying the
set's force, one hook call with the pane as skipped, and a later relaunch of that pane leaves the closed flag alone (no post, no second
call); an automatic update with `routine=1` and N=3 close too; the same shape stays open for src `op-recycle`, `recycle`, `update`
(an update from the owner's words has no `routine=1`) and `revive`; N=2 stays open; a flag that already gave a pane up stays open;
a straggler that is only resting stays open (the deferred list applies no rest); the invoking pane (no left-behind bullet) stays
open; a straggler the retry window had deferred already keeps its row exactly as it was; the first post of a routine recycle closes
at once, that of an owner's recycle stays the ⚠️ post. End to end (10e, a real private tmux): a routine recycle of three panes with
one holding unsent text records `routine=1` and `force=1`, closes at 2/3 with the pane deferred, the retry worker lets go of it
(log line) and ends, one hook call, and `watch` relaunches the pane once its text is sent, leaving the closed flag as it was.
Unchanged and still covered by `sets.sh`, `sets-self.sh`, `autorecycle.sh`, `phases.sh` and `laterlist.sh`: the owner's rule (a
flag closes only when every pane is done), the retry window's end deferring a pane, the 3 h limit giving a pane up. Not checked: a
real automatic CLI update (the env var is set by `update --auto` and `watch`'s auto-relaunch; the set's `routine=1` is checked
from the env in 10e), how the board shows a pane that is skipped by a partial clear.

### Drain mode: the refusal's first words, `tests/drain.sh` +3 (Mon Nov 23rd 2026)

The default refusal read "Refused: a a background shell command would outlive this turn" because the template had its own "a" before `<call>` and the hook fills `<call>` with a phrase that already starts with an article ("a background subagent", "a monitor", "a background shell command"). The template now reads "Refused: <call> would outlive this turn, and a <what> is waiting for this session", and a `SALA_DRAIN_DENY_TEXT` of the owner's own that uses `<call>` and `<what>` works as before.

Covered: for each of the three calls (background Agent, Monitor, background Bash) the reason starts exactly "[sala] Refused: a background subagent|a monitor|a background shell command would outlive this turn, and a recycle is waiting for this session (", so a doubled article cannot come back; the override check that was already there still shows `<call>` and `<what>` filled in a text of the owner's.

Mutation-checked: putting the "a" back in front of `<call>` in the default text fails all three new checks.

### A sleeping session shows its conversation, and a message wakes it (Mon Nov 23rd 2026)

Opening a sleeping session in sala-web used to show a note and start its wake at once, so reading what a sleeper had said cost a wake. Now the chat is read from the conversation's file on disk (`GET /api/sleeping/<name>/transcript`), the band above the composer says it sleeps and that a message wakes it, and the first message the owner sends is held in the page, asks for the wake (`POST /api/wake` with `how: "send"`) and goes in once, when the session is live and its pane has drawn its input box. What a wrong answer costs: a wake nobody asked for, a message typed into a sleeper that is lost (a refused wake, a reload) or pasted twice, a message pasted into a pane with no input box yet, a sleeper that cannot be read.

New `web/tests/test_sleeper_transcript.py` (19 tests; 9 run anywhere, 10 drive a headless Chromium and are skipped without one): the transcript route (the messages and `path` of a sleeper's file, the file and sala untouched; older pages by the cursor and a bad cursor refused; a missing file gives no messages and `path: null`, not an error; the file found in another project folder by its conversation id; no marker, a live name, a marker with no pane-map row, the name of a sleeper that has just woken, and bad names are 404 and sala is never run); the wake's words for `send`, `button`, none, an unknown word and a non-string; the README naming the route and the hold; two checks that read the page script as text (opening a sleeper, its paint and `selectSession` never call the wake or `api/wake`, and `showSleeping` reads the sleeper's route; `send` holds a message for a sleeper and never delivers it, `holdForWake` has no `deliver`, `releaseHeld` goes oldest first and waits for a send in flight). In the browser: opening a sleeper shows its two messages and the band (the time in the page's zone, the Wake it button), leaves the composer on and posts no wake over several polls; a sleeper with no file shows the note and the band; leaving it hides the band; the first send posts one wake with the owner's words for a message, shows the message as waiting with the wake's own words in the band, sends nothing to a pane while it sleeps, and sends it once, to the new pid, when a stand-in process is listed live under the sleeper's conversation id; two messages wake it once and go in in order; a woken pane that answers `noInputBox` is asked again, shows no failure while it is only not ready, and the message goes in once when the box is back; a refused wake keeps the message and says why in the band and in the bubble, the message is kept for a reload, Try again wakes once more and the message goes in once; Edit puts the message back in the composer, clears what was kept, and nothing is sent after the session wakes; the Wake it button wakes with its own words and sends nothing; a reload brings the waiting message back, follows the queued operation (its id kept with the message) without a second wake and delivers once. Not checked: the look of the band (colours, wrapping on a phone), the pasted-image thumbnail of a message held across a reload (it comes back as a file chip), and a real Claude drawing its input box after a resume.

`web/tests/test_sleeping_sessions.py` (the browser check now says opening asks nothing and the Wake it button asks once and follows the operation, in the band), `web/tests/test_dialog.py` (+2 assertions: the no-box refusal carries `noInputBox`, a dialog's refusal does not) and `web/tests/test_i18n.py` (`run_node` gives node its program on stdin: the two text tables and `shared.js` together had grown past the 128 KB one command-line argument may hold, and two checks failed with "Argument list too long"). Checked by mutation (on the checks that run without a browser): the 404 for a name that is not asleep removed, the `noInputBox` key removed, the wake's `how` ignored, a wake call added to `showSleeping`, and `send` made to deliver to a sleeper at once each fail a check; a mutation that removes the name-shape test of the route survives, because a name that is no session name is never a listed sleeper either way (the test is a second guard, not the only one).

### A session puts its own project to sleep on the owner's words: `tests/sleepasked.sh`, new, 70 (Mon Nov 23rd 2026)

`sala sleep --project KEY` refused a project the owner had touched in the last two days ("not quiet"), and a session had no way to put one to sleep on his say-so: the reason door of `op sleep --only` never takes a front agent, and a project's front agent is the session that hears him. New `sala op sleep --project KEY --from YOU --words "…"` queues `sleep --project KEY --asked`: the whole project (front and background agents together, never one session of it) sleeps now, the owner's words lifting the quiet rule and the settle time and nothing else. The asking session may be one of the sleepers: the queue's runner, outside every pane, waits up to `SALA_SLEEP_ASKER_WAIT` (90 s) for its turn to end and then sleeps the project with the asker last.

Fakes only, as `tests/sleepproject.sh`: a private tmux server, the compiled fake claude, a mktemp HOME held with `flock`, a stub of stackshot's `project-activity` (the owner's last input 39 min ago), a driver window named `claude` for the calls that must come from a Claude session; the runner is `op --run <id>` with no sleep of a real session.

Covered: the plain verb unchanged (`--project` still refuses "not quiet", a raw `--asked` or plain `--project` or one-name sleep from a Claude session is refused with the queue line, `--asked` alone is refused); `--asked --dry-run` passes the 39-minute project and a project idle only a minute, in both key forms (`p-two`, `projects/p-two`), and still refuses what the words do not lift (a pinned project with the pin named, a project with no activity reading, a scheduled job in flight, a message line waiting, a project nothing runs here); a front agent by name is still refused; the real asked run of a project the asker is not in (both markers written, front agent included, claudes ended, tmux sessions and pane-map rows kept, a second run says "already asleep", other projects untouched); the asker among the sleepers (the plan says it sleeps once idle and refuses when another session has a job in flight; a member's raw call without the runner's operation id is refused; busy at first and idle 4 s later, the project sleeps with the asker's line last; busy past the wait, nothing is touched); `--only YOU` with the words for a background agent, and a lone front agent still refused; the queue (no words, `--why`, `--item`, `--only` beside `--project`, a bad key, two projects, `wake --project` all refused and nothing queued; with the words one marker with verb `sleep`, `arg=--project p-six` whichever key form was given, the words verbatim, no reason or row fields), the runner ending the operation done and archived, the Slack post "put project p-six to sleep", `sala sleep --list` showing the front agent and the background agent, and no line sent into a sleeping asker's inbox (the log says "no reply sent"); `sala sleep --help` and `sala op --help` name the verb.

Changed: the refusal of a queued sleep with no words had its command text in backticks inside a double-quoted string, which the shell ran ("op: command not found"); it is escaped. `tests/help-snapshot.txt` carries the new `op` shape line, the `op` verb paragraph and `sleep --asked`. `tests/suites.map` has the new suite's measured line. Run with the suites that open the changed files: `sleeping`, `sleepproject`, `sleepverbs`, `sleeptick`, `sleepshow`, `help-snapshot`, `syntax`, `op`, `opparallel`, all unchanged and passing.

Not covered, and why: a real sleep of a real pane (never done in a test; the fake claude takes `/exit`), the Slack post's delivery (posts go to a file), and what stackshot's router shows for the verb (another repository).

### A head that moves during a settings apply is no failure: `tests/settingsapply.sh`, extended (Mon Nov 23rd 2026)

A settings apply on a box with two lanes was posted as failed ("still off after the apply") although the step had fixed both lanes: the step read the remote head at its start, fixed the lanes to it, and the check provision runs right after the apply read the head afresh, after the remote had moved on, so it found the lanes behind a head the apply never had. The step's own log lines showed it: the apply line named the head it read for both lanes, the check line a newer head. The hourly retry would have passed, but a Slack post and a failed box are a wrong report for a source that simply moved.

Changed: `lib/provision.sh` (`moved_steps`, `moved_words`, `settle_after`, used by the remote-box path and the local path alike): a step the apply reported fixed that the check after it finds drifting again is applied and checked once more, the second pass logged in provision's own log and worded as a second pass in the step's line. Once only: a step still off after it is failed, and its line carries what the check found (the step's own words: lane, installed sha, expected sha) and what the first apply said. A step the apply itself reported failed keeps its own line, as before.

Fakes only, in the suite's existing harness (a steps script stub, an `ssh` stub running as each host, a mktemp HOME held with `flock` and removed on every exit): the stub gains a `plugin` step with two lanes, an installed sha per lane and a per-box head file that moves a set number of times, once per apply, after the apply read it. Covered, on this box (the local path) and an ssh box together: a head that moves once (two applies and three checks per box, the log line saying "second pass", done, no post, exit 0); a head that does not move (one apply, two checks, nothing said about a second pass); a head that keeps moving (two applies and no third, the failure line naming both lanes with the installed and the expected sha and the first apply's words, one post, exit 1), then the next run with the head still applying it and clearing the failure. The first and third scenarios fail on the code before the change with the post the report showed.

Not covered, and why: the real step and its marketplace clones (they live in the config repo, whose step already reads the head once and reports "head moved meanwhile" in apply mode; this change is the check after it), and a real GitHub.

### Renaming a sleeping session whose tmux session is gone: `tests/renamesleeper.sh`, new, 30 (Mon Nov 23rd 2026)

After a move to another host, the sleeping sessions are in the pane map with their sleeping markers and have no tmux session. `sala rename OLD NEW` (and its plan, `sala op --plan rename`) stopped at "no tmux session 'OLD'" for them, though a rename of a sleeper never needed a claude. Now a sleeper whose pane-map row is under OLD is renamed in sala's records alone: the pane-map row, the marker's name text (the marker file is keyed by the conversation id, so the file stays), the lane and model rows and the open notes follow, the old name stops resolving and the new one resolves to the same conversation id. It stays asleep, nothing is typed, and no tmux session is made (a wake makes one). A session that is not sleeping with no tmux session is refused as before, a NEW that is already a pane-map row of another session is refused (it would give two rows one name), and the queue's verify step takes a missing tmux session only for a sleeper.

A private tmux server, a mktemp HOME held with `flock`, no claude at all (a sleeper has none and the refusals need none), posts to a file; the only kill is the private server's own `kill-server`.

Covered: the plans (`rename --dry-run`, `sala op --plan rename`) of a sleeper with no tmux session pass, say that no tmux session is made and nothing is typed, queue nothing and change no row, marker or tmux session; the refusals that stay (a non-sleeping row with no tmux session, in the plan and the run; a name that is no row; a NEW that is another sleeper's row; a NEW that is a live tmux session; a name that does not fit), each leaving the rows, markers and tmux sessions byte for byte as they were; the run (the map row under the new name with the same id and directory, the old name resolving to nothing, the marker file kept with the new name text and its time, the lane row, model row, open note and rename record, the other sleeper untouched, no tmux session under either name, renamed back the same way); a sleeper that kept its tmux session, renamed with it as before; the queue (one marker, the runner renames it, the operation ends done and archived, the post says it renamed), and `op_verify` on its own (a NEW that is no sleeper and has no tmux session fails, a sleeper with a row passes, a sleeper whose old name still has a row fails). The suite fails 17 of its checks against the code before the change.

Changed: `lib/rename.sh` (the check for OLD's tmux session, the pane lookup, the spawn wait, the dry run's wording, the tmux rename, the verify), `lib/op.sh` (`op_verify` for `rename`, a comment), `docs/subcommands.md` and the `rename` line of the top-level help with `tests/help-snapshot.txt`, `tests/suites.map`.

Not covered, and why: a real move between hosts, and a wake of a renamed sleeper (the wake's own suites cover recreating a session from a row; it reads the row by the new name like any other).

### The AWS lanes' spend counts the whole month however many messages it holds: `web/tests/test_spend_scale.py`, new, 18 tests; `web/tests/test_spend.py`, 3 tests adjusted (Mon Nov 23rd 2026)

The Overview's aws-platform and bedrock cards stopped refreshing ("there are too many messages to count") when the month's read cache passed 250,000 messages: the count kept every message of the month in memory and in its cache file, and refused past a fixed number. It now keeps no list of messages. The cache, `spend-scan.sqlite3` in the state directory, holds per transcript its inode, offset and totals so far (per lane and model: messages and the five token counts), and for the month the set of the ids of the messages counted, which keeps a fork's copied history from being counted twice; the newest few messages of a transcript stay open so the rest of a streamed reply is merged into them. Nothing limits how many messages there are; the file has a disk limit. The JSON cache of the earlier release is read once into the new file and removed.

Covered, with invented ids and words in a throwaway state directory: a month of 260,000 messages across two sessions counts both lanes in full (the count the old cap refused), a second count reads no byte and an append reads only the appended lines; a transcript's messages are closed as they go past with at most 64 held at once; the cache file is owner-only and holds no message text; the disk limit says "too many messages to count" in plain words and a count under it works from the same file; against a plain per-message oracle (every message once, the largest of each count, the lane its session was on at its time, priced) the card's calls, dollars and per-session calls agree through a randomised month of streamed replies, a lane change in the middle of a session, a subagent, a fork's copied history arriving after its parent, and reads that cut streamed replies in two; the rest of a streamed reply read later is merged into it and not counted twice, also when the cache came from the old format; a fork's copy of the parent's newest, still open, replies stays with the parent; a replaced or removed transcript makes the month be read again from the first byte with the figures right; an old JSON cache is read once (no transcript byte read again, the file removed) and an old cache that is of another month, another version, too big, of the wrong shape or not JSON is dropped and the month read again; a copy of the old file beside a new cache is never read; a cache of another layout, and one that is not a database any more, are started again. The three adjusted tests in `web/tests/test_spend.py` read the new cache file: where it is written, that it holds only ids and numbers, and that a damaged one is ignored. The tests fail against mutants that count a copied message twice, keep no open messages, or let a fork take the parent's open ones.

Not covered, and why: the measured memory on this machine's real month (in the pull request, not a test); the usage analysis tab's own cache, which has its own 1,000,000 reply limit and is unchanged.

### Stackshot is asked first for the project record and the roles list: `tests/recordlive.sh`, new, 44 (Mon Nov 23rd 2026)

A file copy of stackshot's project record and roles list is written by a puller, so it can be many hours old while the truth has not moved; the readers used to open it first and trust it when it was young enough by its own stamp. Now one reader (`lib/stackshot_record.py`, `record_file_r` in `lib/common.sh`, and `lib/bgagents.py` on the Python side) asks stackshot by its address first, through its client (`get state-files` for the record, `get roles` for the list, under a timeout, stdin closed), and reads the file copy only when stackshot cannot be reached, saying how old the copy is (the refusal text, the source line, one line in `salamander-record.log`). `SALA_PROJECT_RECORD`, `SALA_ROLES_FILE` and the two `*_MAX_AGE` settings stay as the copy's path and limit. New settings: `SALA_RECORD_LIVE`, `SALA_RECORD_LIVE_TTL`, `SALA_RECORD_LIVE_TIMEOUT`.

A stub client in a locked temporary HOME answers from files the suite writes, or is down, hangs, answers what is not JSON, or gives a record with nothing in it; it logs every call and whether stdin was closed. No network, no real stackshot, no tmux; the only process besides bash and python3 is the stub's own `sleep`, which ends by itself.

Covered: a name only stackshot lists is listed and a name only the copy lists is not (the copy is not read while stackshot answers), for the spawn gate's questions, `project_for_name` and `record_note`; every ask ran with stdin closed and a live answer writes no log line; stackshot down, not JSON and with no record: the copy answers, the note says stackshot did not answer and the copy's age, one log line (three reads in a row leave one); a hanging stackshot is given up after the timeout and the note names it; a copy past its limit answers nothing and the refusal says the stale age, that stackshot was asked, and the copy's age; no copy and no answer refuses with both said; the keeping time (three reads, one ask; a failed ask kept as long; no keeping time sees a change); the rename's one answer for its two names, and a rename decided on the copy when stackshot is down; the roles list for `retire_project_of` (live beats the copy; the copy's project with its age in the source line; an 18 h copy still read as before and its age said); the Python command (live, down, nothing to read, a bad kind) and `bgagents.py` (`agent_on_map`, `record_link`, `roles_link`) live, on the copies, and with a stale copy; `SALA_RECORD_LIVE=off` (no ask) and a box with no client (no ask, no log line, the copy's age still in the note).

Changed: `tests/lib.sh` (`SALA_RECORD_LIVE_TTL=0` so no suite keeps an answer between two reads), `tests/rename.sh` and `tests/retire.sh` (their stub client answers the new `get state-files` call with "not reached" and does not count it, so their call counts are as before; `retire.sh` now expects the roles source line to say the file copy and its age), `tests/suites.map`.

Not covered, and why: the real stackshot (its two verbs are asked as stackshot's own tests cover them; a change of their answer shape is caught by the schema check, which the junk and no-record cases exercise); `agent_record_read_back`'s file fallback, which asks `get project` itself first and keeps the copy only as its second source.

### A sleeper's Agents row says what its wake will start, and the tables never scroll sideways: `web/tests/test_wake_plan.py`, new, 7 tests; `web/tests/test_table_width.py`, new, 4 cases (browser); `tests/sleepverbs.sh`, extended (Mon Nov 23rd 2026)

A sleeping session has no process, so its Lane and Model cells were "unknown" and "version unknown", and its status cell said "sleeping since <date>"; the long words and the one-line columns made the Agents table scroll sideways inside its box. Losing track of where a sleeper will wake is a cost the owner pays at the wake (a session on the wrong lane or model); a table that scrolls sideways is a rule the owner has made a hard no.

Covered, with invented names and a stand-in `sala` in a throwaway folder: `sala sleep --list --json` gives each sleeper's lane (the lanes.tsv row, else the pin, else the default), model, effort and lane model ids as the line a wake types has them, and prints nothing of that line (an api lane's holds the path of its key file); the page reads that answer and shows the lane, a model pinned by the lane (the id is the version), a model family resolved by the catalog of the `claude` a wake starts, and a model that already names its version; sala is asked once for several polls and not at all when nothing sleeps; a sala that fails, prints something else or lists nothing leaves the rows as before; a live session's row is not changed by a plan that names it. In a headless browser at 1920, 1280, 1024, 900, 761, 760 and 390 px, the Agents table and the lane page's table, with sleeping rows that have a long name, model, lane name and project, never have scrollWidth above clientWidth (table, box, pane, page body and root), and no cell ends outside the box; at 760 px and below the rows are cards; short rows stay a table on a wide window; a sleeper's status cell is the one word.

Not covered, and why: the real `sala` on a real fleet (the shell suite runs its functions with a fake claude); the Schedules and Usage tabs' tables, which keep their own scroll boxes and are another change.

### The project record is read with stackshot's record-only verb, and an older stackshot still works: `tests/recordlive.sh`, 11 added (now 55) (Mon Nov 23rd 2026)

The ask for the project record was `client.py get state-files`, which carries the record under its `projects` key among about 700 KB of other files; stackshot now has `get projects-record`, which returns the record alone. The reader (`lib/stackshot_record.py`) asks that verb and takes the answer as the record itself (no `projects` key to unwrap; the roles list is unchanged). A stackshot that predates the verb answers 404 `no such read`: the reader then asks `get state-files` once and unwraps its `projects` key as before, and says so in the one line of `salamander-record.log` it already writes, never as an error. The contract is at version 56 (interface 20).

The suite's stub client answers `get projects-record` with the record itself and `get state-files` with the old wrapper, and has two new modes: `old` (the client's own `[404] no such read` line and exit 1 for the new verb, `state-files` answers) and `olddown` (as `old`, and `state-files` is not reached either).

Covered: every existing check now counts `get projects-record` asks (the stdin-closed check, the keeping time, the failed ask kept as long, the rename's one answer, SALA_RECORD_LIVE=off); with an older stackshot, a name only stackshot lists is listed and the file copy is not read, each read asks the new verb and then `state-files` once and neither again, the note is empty, one log line says the older read was used and is not worded as a failure, inside the keeping time each verb is asked once, the command prints source live and writes the record itself (schema 1, not the `state-files` wrapper), and the roles list is read as before; an older stackshot that is also down gives the file copy and a note naming both asks; a stackshot that is merely down (not a 404) is asked once and never with the older read.

Changed: `tests/rename.sh` and `tests/retire.sh` (their stub client answers `get projects-record` as it answered `get state-files`: not reached, not counted).

Not covered, and why: the real client against a real older stackshot (the stub prints the line the client prints for a 404; the client's own tests are stackshot's).

### sala's own key for stackshot and the pass on the New session form's calls: `tests/stackshotkey.sh`, new, 118 checks; `web/tests/test_formpass.py`, new, 8 cases (Mon Nov 23rd 2026)

sala makes an Ed25519 key, asks stackshot to trust its public half, signs a short claim and trades it for a 10-minute pass, which goes on the New session form's calls (`post project-agent`, `post project-agent-rename`, `post project-agent-retire`, the For you list's two writes, the color combos writes) in place of the machine token; every other call keeps the token (`lib/stackshot_key.py`, `lib/stackshot_form.py`, `lib/stackshot-key.sh`, `web/src/sala_web/formpass.py`; interface 37 of `docs/stackshot-contracts.md`). A pass is never required: any trouble gets the call made with the machine token, as before.

`tests/stackshotkey.sh` runs against a stand-in for the server side (`tests/stackshotkey_stub.py`: 127.0.0.1, a random port, in memory; it checks the claim as the contract says, the Ed25519 signature first) and a fake client (`tests/stackshotkey_client.py`) that records which credential it was started with, in a locked temporary HOME with its own XDG and log folders. No real key, no real stackshot, no network beyond the stub; the stub is killed by its PID and everything the suite makes is removed at the end, pass or fail.

Covered: with no key the wrapper runs the client plainly with the machine token and says why once, and makes no key; `init` makes the key once (parallel inits make one), with folder 700 and file 600, prints only the short fingerprint, and a second run changes nothing; `status` before and after the server knows the key; `enroll` sends the 43-character public key, the label and the sender, answers `pending` with a board item, answers the same state again and changes nothing; a key still waiting gives no pass; after approval the claim has the header `{"alg":"EdDSA"}`, an `iss` that is the full fingerprint, an `aud` without a trailing slash, a life of 55 s and a fresh `jti` of at least 32 characters each time, and is under 2048 characters; the pass is traded once, reused for the next calls, kept in a private cache folder and file, and traded again when it has under 60 s left; the wrapper gives the client the pass in `STACKSHOT_CLIENT_PASS` for that child only (an outside value is not passed on), and the client's arguments, standard input, output and exit code are unchanged byte for byte; every fallback (server not reached, 500, 429, 401, the `cryptography` package missing, a key file other people can read, `SALA_STACKSHOT_PASS=off`, no server address, no key, an unreadable key file, a failed trade not repeated within the back-off) runs the client with the machine token, exits as the client alone does and writes at most one log line per five minutes; the verb's usage and exit codes; the shell call sites (`agent_register`, `rename_side_run`, `rename_list_run`, `_retire_call`) reach the client through the wrapper, no form call in `lib/` runs it directly, and the bg-agents default and its explicit override are read from the source (the override is used as written); and that neither the private key nor a pass is in any output, log, cache listing, client record or argument list of the run (searched for the key's bytes and every pass the stub issued).

`web/tests/test_formpass.py` runs the web app's calls against a stand-in HTTP server and a stand-in key script (`SALA_STACKSHOT_KEY_PY`): the agent add carries the pass while the reads, `post project` and `post project-list` carry the machine token, and the claim's audience is the address the call goes to; the For you list's two writes and the color combos writes carry the pass and their reads the token; with the pass switched off, with a script that has none and with no script the call goes with the token; a 401 or 403 on a pass drops it and the call is made again once with the token; and nothing a failed call returns holds the pass, the token or the address.

Changed: `tests/lib.sh` and `web/tests/conftest.py` (`SALA_STACKSHOT_PASS=off`, so no other suite asks for a pass), `tests/help-snapshot.sh` and `tests/help-snapshot.txt` (the verb's help), `tests/suites.map`.

Not covered, and why: the real stackshot (its routes are written against its contract; the key is enrolled and approved by hand after the release, never by a test); a real expiry after 10 minutes (the cache's 60-second margin is tested with a made-up expiry time instead of a wait); a machine without `cryptography` on its `python3` other than by a stand-in that fails the import.

### A recycle no longer waits hours for a busy pane: `tests/pause.sh`, new (Tue Nov 24th 2026)

After a one-time stop notice and `SALA_PAUSE_AFTER` s (default 60) a relaunch that is still waiting for a pane held by a turn or its background work interrupts the turn with one Escape, stops its subagents with the exit, relaunches the session and leaves it a note written by the relaunch (what it was doing, and the inbound messages held or arrived meanwhile). `SALA_PAUSE_SCOPE` (`all` by default, `background`, `off`) says whose turn may be paused; `SALA_NO_PAUSE` and `SALA_NO_PAUSE_PANE` name sessions never paused. `tests/lib.sh` turns the pause off (`SALA_PAUSE_AFTER=0`) so every other suite keeps the old wait; `tests/pause.sh` turns it back on with short clocks.

Covered: the knobs and their defaults (60 s, scope `all`, `0` and `off`); the scope with a stubbed back-agent list; the busy clock (starts at the first held look, restarts after a gap, clears when the pane is free); `lib/pauseinfo.py` (the trigger, calls still unanswered and calls that went to the background, read from descriptions only and scrubbed, never a command or a result; the inbox mode: sender and first line, at most six, oldest first); the note text; a fake claude pane held by a turn: no Escape before the deadline, its inbox held meanwhile, then exactly one Escape, the relaunch, one `/exit`, the exit-dialog line saying "pause", a note that names the subagent, the trigger and the held message, the hold released, the marker turned from `.paused` to `.resumed`, and delivery to the pane's socket with the "written by the relaunch" wording; a typed draft is never paused and its inbox is not held; `SALA_NO_PAUSE`, `SALA_SKIP_PANE` and `SALA_NO_PAUSE_PANE`; an Escape that did nothing (no `/exit` follows); the dry run with `--force` (says "would wait N min" or "would not be paused", writes nothing); scope `off` and `background`; `watch`'s deferred path (a held pane whose pause is due goes to `revive --only`); the retry worker waking at the pause's deadline instead of its 300 s sleep; the recycle's closure post naming "paused at". Section m: the stop notice's marker is written only after its note is stored (a note that fails leaves no marker, and the next call writes the notice, once), and no notice is written, directly or on the real relaunch path, when `SALA_PAUSE_AFTER` is at or above `SALA_HOLD_MAX`. Section j and a: the paused line says "no Escape was sent" for a pane with no turn of its own and "interrupted with one Escape" only when one was sent.

Changed: `tests/lib.sh`, `tests/help-snapshot.txt` (the recycle line in `sala --help`), `tests/suites.map`.

Not covered, and why: a real Claude turn (the fake claude records its keys; whether a real turn stops at Escape is the staged probe's question, see the PR); the server-mode inbox note names only the kind of waiting line (the stackshot server keeps the sender and first line, which sala cannot read cheaply); the 10-minute stale drop of an inbox hold is `watch`'s and covered by its own suite.

### A paused pane exits by keys and a later relaunch never reports an earlier pause: `tests/pause.sh` (Tue Nov 24th 2026)

Covered, in `tests/pause.sh`: the paused pane's `/exit` goes by keys at once (the mod log line says "via keys (paused: …)"), checked end to end on the pane that is paused and relaunched and directly with `pane_exit` against a recording stand-in for the mod, which answers ok to everything: a paused pane's exit never reaches it and its `/exit` is typed once and the claude leaves, while an unpaused pane's exit is asked of the mod and nothing is typed; a pause marker that names another claude's pid does not make a pane paused; a pane relaunched by a pause and then relaunched again with no turn running: its row does not say "paused at", the earlier `.resumed` marker is gone, no second note and no second Escape, and `pause_words` reads nothing; the note says "N process(es) had run under the pane" without calling them background work.

Changed: `tests/pause.sh` (the note-wording check, the three new sections).

Not covered, and why: the CLI's own interrupted-tool state (the fake claude leaves on `/exit` in any state; that the mod's `/exit` does nothing there was measured on a real claude in the staged probe).

### `sala notice add --help` never posts a notice: `tests/notice.sh` (Tue Nov 24th 2026)

A mistyped `sala notice add --help` once posted a notice whose text was "--help" to every live session. `-h`, `--help` and `help` as the first word after `add` now print the usage and exit 0 (in `lib/notice.sh`, with the same guard in `lib/notice.py add`), and a text that starts with `-` is refused with exit 2 and a one-line message; neither stores anything. The refusal covers `-5 degrees` and `- a bullet` on purpose.

Covered, in `tests/notice.sh`: `--help`, `-h` and `help`, alone and with `--from`, and through `lib/notice.py` directly, print the usage, exit 0 and leave the store unchanged; `-5`, `-5 degrees`, `- a bullet` and `-x` as the text exit 2 with the message and store nothing; `--help` or `-h` as the text after `--from` exits 2 and stores nothing; a dash-first text after both flags is refused; a dash inside a text (`x --help`) is posted; a normal text, flags in front of the text and flags in the other order still post. The suite runs in a locked temporary HOME with its own state folder, so no real notice is posted; everything is removed at the end, pass or fail.

Changed: `lib/notice.sh`, `lib/notice.py`, `docs/notices-and-hooks.md`, `tests/help-snapshot.txt` (the verb's help).

Not covered, and why: nothing the change touches is left out; the delivery of a posted notice is unchanged and covered above.

### The per-agent working-state snapshot and its post: `tests/agentstate.sh` (Tue Nov 24th 2026)

Covered, in `tests/agentstate.sh` (a stub stackshot checkout whose `running()` answers from a fixture and records its calls, and a stub post command): the busy, idle and unknown decision for 15 agents (a pane in a turn, an idle pane, a shell pane, a sleeping agent, a subagent that keeps an idle pane busy, a quiet one and a stale unreadable one that do not, an unreadable transcript, a status the audit does not read, a name two live sessions share, a retired row that is no agent) with the keys of every entry named by `ENTRY_KEYS` and one `running()` call per readable agent; `since` kept while the state is unchanged, the pane's own stamp when it flipped since the last file, else `written`; the file written atomically on every run, beside the other heartbeat files and never in the store repo's git commit; a dry run and `--no-push` posting nothing; `SALA_AGENT_STATE=off` writing and posting nothing; a stackshot module that cannot be imported leaving the last good file in place with one log line per five minutes; a post command that fails, answers not ok, is missing or empty, or runs past `SALA_AGENT_STATE_TIMEOUT` (its process group stopped, the heartbeat finishing, one log line); the default command (the client's `post agent-state --file` with the machine token: no `lib/stackshot_form.py` wrapper, and a `STACKSHOT_CLIENT_PASS` in the heartbeat's environment is not passed on); a body over the limit with 200 subagents: briefs shortened longest first to 512 bytes and then to none, no agent or state dropped, one log line; the contract text (interface 38, version and changelog), `config.example` and the heartbeat header naming the file; and, where the machine has a stackshot checkout with a virtualenv, a PARITY section that runs a real heartbeat over real transcript folders (3 pane statuses by 8 subagent kinds) and compares the subagent ids, flags and busy or idle with stackshot's own `_mover_subagents`.

Changed: `tests/suites.map` (the new suite's line).

Not covered, and why: the parity section needs a stackshot checkout with its virtualenv, which CI does not have (it prints "skip parity" there; run it where the checkout is); the server's side of the post (stackshot answers `200 {ok, agents}`, and what it does with the body is its own suite); a real post to the board server.

### The Agents list: a Surface column, no Project column, and Group by: `web/tests/test_agents_groups.py`, new; `web/tests/test_agents_groups_ui.py`, new (browser); `web/tests/test_agents_no_sideways_scroll.py`, new (browser) (Wed Nov 25th 2026)

The Agents table lost its Project column (the project is the tooltip of the agent's name, "unregistered" for a row with none) and gained **Surface** right after Role (`sala` or `slack` for a front agent, a dash for a back agent and a row with no role); the lane page's table has the same columns. Above the table, three **Group by** buttons (Status, Lane, Role) make heading rows that fold; the choice and the folded groups are saved in `api/prefs` (`agentsGroup`, `agentsFolded`). Both tables are now `table-layout: fixed`, so nothing scrolls sideways at any width, grouped or plain.

Covered, with no browser (`test_agents_groups.py`, run in node and over the app's prefs endpoint): the groups' order and membership for each grouping (status needs input, working, shell, idle, sleeping, an unknown status after them; role front, back, any other word, no role last; lane in the cards' order passed in, a renamed lane word joining its new code, a lane with no card after the known ones, no lane last), empty groups left out, the rows keeping their order inside a group, a plain or unknown grouping giving no groups; the prefs (plain by default, the four values saved and kept by a later save of another key, an unknown or non-string value refused with a 400 and nothing changed, the folds a deduplicated list of non-empty strings, a saved file with an unknown grouping reading as plain while its other keys stay); the markup (seven columns in order, no Project, Surface after Role in both tables, the buttons a pressed toggle group, the headings buttons with `aria-expanded`, fixed layout with column widths that add up to 100).

Covered in a browser (`test_agents_groups_ui.py`; GitHub CI runs it, the test box does not): the plain list by default, the Surface cell for each kind of row and slack in the accent colour, the project tooltip and "unregistered", each button's groups with their counts in order, a lit button clicked again going back to the plain list (and the saved value), the lane groups following the lane cards' order, a heading folding and unfolding its rows with the fold saved and the focus kept, the header sort working inside each group, a saved grouping and folds drawn on load, an unknown saved value read as plain, and on a phone the cards, the full-width headings and the 40 px touch size of the buttons and headings. `test_agents_no_sideways_scroll.py` holds the rule that the Agents list never scrolls sideways (the owner's rule, for any later change): the plain list and each grouping, at 1920, 1280, 1024, 900, 761, 760, 390 and 320 px, with long names, models and lanes and the Surface column, every table, box, pane and page scrollWidth <= clientWidth, no cell or heading outside the box; a table at a desktop width and cards at a phone's; and again with a group folded and the list sorted.

Changed: `test_overview_columns.py` (the column list), `test_prefs.py` (the defaults), the text that named the Project column (`docs/units.md`, `web/README.md`, `lib/job.sh`, `lib/unitjob.py`, `tests/help-snapshot.txt`, `tests/units.sh`).

Not covered, and why: the pure tests cannot see a layout, which is why the width rule is a browser test; a real phone's touch (the browser tests emulate the width, not a finger).

### The Surface column's icons: `web/tests/test_surface_icons.py`, new; `web/tests/test_agents_groups_ui.py`, one assertion added (browser) (Wed Nov 25th 2026)

The Surface cell now shows a 16 px icon before the word: sala's own app icon (`static/icons/icon-192.png`, reused, not copied) before `sala`, the Slack logo (`static/icons/slack-logo.svg`, new, with `static/icons/NOTICE.md` saying it is Slack Technologies' trademark, shown only to mark Slack agents, with no affiliation, and outside the MIT license) before `slack`. The icon is decorative (empty alt); the word stays the cell's text and the column's sort key; a back agent and a row with no role keep the bare dash. One helper (`surfaceCell` in `sessions.js`) builds the cell for the Agents table, the lane page's table and a phone's cards. The cell is a flex row with an 8 px gap, the icon does not shrink and the word keeps its ellipsis; the sala icon is rounded on the page's 4 px corner (the look test allows 4 and 8 only). The column widths and the no-sideways-scroll rule are unchanged.

Covered, with no browser (`test_surface_icons.py`, run in node with a stand-in for the document, over the app's static route, and on the sources): a slack row holds an img ending `slack-logo.svg` and the text `slack`; a sala row (key absent or `sala`) holds the `icon-192.png` img and `sala`; a back agent, a row with no role and a back agent carrying a slack key hold no img and only the dash (class `ag-dash`); the imgs are alt-empty and 16 by 16; one helper, called once, builds every cell and the lane page's table uses the same row function; the cell's CSS (flex, 8 px gap, icon `flex: none`, the word's ellipsis, the 4 px corner, the seven column widths 25/8/11/13/17/12/14); `/static/icons/slack-logo.svg` answers 200 as `image/svg+xml` with `no-cache`, and `icon-192.png` as `image/png`; the logo is four paths in four colours with nothing that runs or loads; the notice says what it must.

Covered in a browser (one assertion in `test_agents_groups_ui.py`; GitHub CI runs it, the test box does not): every icon in the Surface column is 16 by 16 once loaded, three sala icons (192 px natural) and one slack logo, with an empty alt. Not covered, and why: how the logo looks beside the word (by eye); the full width rule for the new cells is held by the existing `test_agents_no_sideways_scroll.py`, which needs a browser.

### The machine list, `sala machines` and `sala host`: `tests/machines.sh`, new; `web/tests/test_machines_registry.py`, new (Wed Nov 25th 2026)

The fleet's machines were spread over five hand-kept files (the fleet names file, the tailnet candidates, the ssh fleet config, the host record and the follow list), and the web Machines tab read only the first. `lib/machines.py` now reads them, read-only, into one list, `machine_list()`: for each machine its name, hostname, letter, ssh alias, addresses, host roles, retired flag and the files it came from. Two commands print it and the host record: `sala machines [--json]` and `sala host sala|stackshot [--field F | --set HOST]` (the latter runs the owner's holds script and passes its output and exit code through). The tab takes WHICH machines there are from the list, and shows the same cards as before.

Covered, in `tests/machines.sh` (made-up files in a temporary folder `sc1565-*`, locked while the suite runs and removed on exit; no tmux server, sala-web or network): `machine_list` on a normal fleet, with seven machines in the names file's order, a retired letter after them and then the machines only the other files name; the identity of each (letter, OS hostname, ssh alias; a host written by its OS hostname meeting its fleet name, a name in another case the same machine); addresses and host roles; every entry holding the same keys with the missing parts empty; a machine in the candidates, holds and follow files but not in the names file; a missing file, an unreadable one (a folder where the file should be) and a holds file that is not TOML, none an error; `sala machines` text and `--json` (equal to `machine_list`, schema 1, `not_read` naming a file that was named and could not be read, exit 2 when no file is named or the option is wrong, `--help`), and no machine file changed by it; `sala host` equal to a stand-in of the holds script for each role and each field and the whole line, an unknown role or field refused with the script's text and exit code unchanged, `--set` of a host the candidates do not list refused with the script's text and exit code and no file changed (also for a machine the names file has but the candidates do not), `--set` of a listed host moving the record and the list showing the role on its new machine, the usage errors, a missing script said; both verbs answering with no tmux server and sala-web stopped. Where `SALA_PARITY_MACHINE_HOLDS` names the owner's real script, the same answers and refusals are checked against it.

Covered, in `web/tests/test_machines_registry.py`: the tab's cards are the registry's machines, in the registry's order; the collected machines equal the registry's names for a made-up names file; a retired letter is no card and a machine with no letter is not made one; a machine only the fleet state names keeps its card; a registry that cannot be loaded does not break the tab; the registry the tab reads is the one the command line prints.

Changed: `tests/help-snapshot.sh` (the two verbs are probed) and `tests/help-snapshot.txt`, `docs/stackshot-contracts.md` (interface 30's text, version 59), `config.example`, `docs/subcommands.md`, `docs/sala-guide.md`, `web/README.md`, `CONTRIBUTING.md`, `tests/suites.map`.

Not covered, and why: the real files of any machine (the suite names none; the real-script section runs only where its path is set); a real move of sala or stackshot calling `--set` (the script's own suite covers its locking and edits); the versions and online rows, which still come from the files they came from (a later stage moves them).

### The machine list the heartbeat posts to stackshot: `tests/machinespost.sh`, new (Wed Nov 25th 2026)

Covered, in `tests/machinespost.sh` (a made-up fleet folder and a stub post command, the heartbeat run for real in a sandbox home): the body's keys and shape (`schema`, `written`, `machines`, `not_read`), its `machines` equal to what `sala machines --json` prints for the same files and every entry carrying exactly `machines.KEYS` in order; the file written atomically on every run (`written` moves), never in the store repo's commit; the post of the file's own bytes with its path as the command's last argument; an unchanged list not posted again at once or 5 minutes later and posted after 700 s, with a minute of slack (550 s posts, 520 s does not), a changed list (a new ssh host) posted at once; a failed post leaving no record so the next run tries again; a failing command with a 404, an answer with `ok` not true, a command that does not exist and a slow one (stopped with its process group after `SALA_MACHINES_POST_TIMEOUT`) each logging one line per five minutes to `salamander-machines.log` with the heartbeat exiting 0; `SALA_MACHINES_POST=off`, an empty command, `--no-push` and `--dry-run` (counts only, no name or address printed); no machine file named (silent) and named-but-unreadable (nothing written, the last good file byte for byte, one line); a body over `SALA_MACHINES_POST_MAX_BODY` written and not posted; the default command `post machines --file <path>` under `env -u STACKSHOT_CLIENT_PASS`, no client on the box posting nothing; a pass in the heartbeat's environment in none of the file, the log, the post record or the command's arguments; `due()` over its edge cases and `publish()` with a junk environment raising nothing; `agentstate.post` and `note` keeping their old behavior and log for interface 38 now that both interfaces share them; the contract text (version 60, changelog, index row, section 39) and the settings in `config.example`.

Changed: `tests/suites.map` (the new suite's line).

Not covered, and why: the server's side (`POST /client/machines` and the client's `post machines` verb are stackshot's to build in a later stage, so the suite stands in for them with a stub command; a real 404 is simulated by a command that exits 1 with that text); the real owner's machine files (made-up ones are used, and the web Machines tab is untouched).

### The page asks for a reload only when the page changed: `web/tests/test_page_version.py`, new; `web/tests/test_page_version_browser.py`, new (browser); `web/tests/test_deploy.py`, two cases changed; `tests/deploy.sh`, the web step's rule (Wed Nov 25th 2026)

Every release that restarted sala-web showed an open page the "sala was updated. Reload" strip, because the page's version was the newest file time under `static/` plus the server's commit. Of 42 releases under `web/` in eight days, 13 changed page files, 14 only server code and 15 only tests or documents. The version is now a hash of the content of the page's files (`pageversion.py`), the style sheets apart: the strip follows the page version alone, a changed styles version is swapped into the open page, and the title suffix, zone, scopes and Shell names are re-read by the 60 s check. `deploy.sh` no longer syncs or restarts sala-web for a change that only holds tests or documents under `web/`. The loss these guard: a person with an unsent message or a long conversation open being told to reload for nothing (and the page reloading by itself at the next quiet moment), or the opposite, a real change to the page never reaching an open tab.

Covered, with no browser (`test_page_version.py`): the same files with other file times, or the server on another commit, give the same version; a one-byte change to a script, a markup file or a vendor file changes the page version and not the styles version; a stylesheet's change (edited, added, removed) changes the styles version and not the page version; a file added, removed or renamed changes the page version; a file that vanishes while the tree is listed is skipped; `/api/config`, the served page (`<meta>`s and every `?v=`: sheets take the styles version, scripts the page version, in both `index.html` and `terminal.html`) and the stream's first event carry the same pair; on the page's own source: the strip is judged by the page version only, the swap never reloads or shows the strip and removes the old sheet only after the new one loaded, the one version check applies the config, and there is one 60 s timer. `test_deploy.py`: the two cases that read the old mtime-and-commit version now read the hash.

Covered, in `tests/deploy.sh` (throwaway origin and clone, a fake `uv` and `systemctl`): each of eight test or document files under `web/` (`web/tests/` at any depth, `web/docs/`, `*.md`, `web/LICENSE`, `web/.gitignore`) lands with nothing synced or restarted and the dry run says so; each of seven other files (server code, a script, a sheet, the markup, the lockfile, `tools/`, a file merely named like a test) runs the sync and the restart; a change that mixes a test and a code file restarts; a change of documents and tests outside and under `web/` restarts nothing. The existing cases that used `web/README.md` as a web file use `web/src/pre.py`.

Covered in a browser (`test_page_version_browser.py`; GitHub CI runs it, the test box does not): after every file is touched (a restart) the version check shows no strip and nothing reloads; one more line in `app.js` shows the strip with its Reload; a rule added to `style.css` is in force within moments with one link per sheet, no strip, the window's marker and the composer's text kept; a changed title suffix, zone and Shell name are on the page after the same check.

Not covered, and why: a real service restart (the unit is the host's; the commit's absence from the version is held on two apps with different commits); a `<style>` block in `index.html`, which is part of the page and so asks for a reload (a decision, noted in `web/README.md`).

### `sala motion` and the chat page: `tests/motion.sh`, new; `web/tests/test_chatturns.py`, `test_chatpage.py`, `test_chat_no_sideways_scroll.py` (browser), new (the page and its browser test are retired: the fourth step of the chat session, below)

`sala motion` keeps a session's short "in motion" lines in one small file that two programs touch (the CLI writes, sala-web reads), and the chat page decides what its owner is shown from a transcript. The checks stay where a wrong answer
hides a message or breaks a file.

Covered (`tests/motion.sh`, a locked temporary tree removed by a trap): add, done by text and by number, clear, list and `list --json`; the limits (8 lines, 120 characters) refuse rather than cut; a line older than 24 hours is gone from
`list` and the next write drops it; a repeat renews the clock; `--for NAME` and the caller's own session; a bad name, a file that is not the format, a malformed row among good ones; the file's mode (600 in a 700 folder), no temporary file left behind, and that six writers
at once all land in a whole file (the lock and the rename); the exit codes (0, 1, 2) and the usage text.

Covered (`web/tests/test_chatturns.py`, from fixture lines of the shapes real transcripts hold): who started a turn (typed, queued while busy, a slash command; peer, task notification, plugin, no origin, sdk, an unknown kind; a line sala typed, which the CLI records as the owner's keys and which only its `<!-- sala -->` mark gives away: hidden, in the middle of a message it is no mark, and the owner speaking into it takes the turn), tool
results, sidechain lines and compaction stubs as no turn, only the final reply showing, narration before a tool call never showing, the `[for <owner>]` mark showing a hidden turn without the mark and no other mark doing so, the mark also taken off a reply in a turn the owner started (a reply that is only the mark keeps its text), a hook's
follow-up joining its turn, the kept line's source in plain words and its last line without the footer notes, today's count in the zone, and a half-written last line. (`test_chatpage.py`): the settings, the link cards (and that nothing is
fetched), the board lines once each over every session, the motion reader, and `GET /chat` and `GET /api/chat` served (`GET /chat` is a redirect now, see the fourth step below).

The strip's source (Wed Nov 25th 2026): Waiting on you used to be the board feed's `waiting` rows, which the feed gives only for the moves some session of the box is tied to (one move shown of five at one point); it is now stackshot's whole Your move list
(`web/src/sala_web/yourmove.py`, `GET /client/your-move`, interface 40 of `docs/stackshot-contracts.md`). Covered, with no browser (`web/tests/test_yourmove.py`, 21 tests, and five more in `test_chatpage.py`): the parse (every item in the order sent, none dropped, no cap at 150,
a row without an id or a repeat left out, a url that is not http(s) or a path left empty, an answer that is no list refused); the cache (the first answer is None so the page uses the feed while the first read lands, one read per 30 s however many pages ask, an empty group is an answer
and an empty strip, a failed read keeping the last good list for ten minutes and the feed after that, a 401, a broken answer or a missing token file never leaking the token or crashing, the state file holding text with no token and a restart serving it); the read against a stand-in stackshot on a real socket
(the bearer token, the path with no query, 25 items, a 401, a 503 and a non-JSON answer with neither the token nor the address in the message); `GET /api/chat` end to end (seven moves in the list's order where the feed has two, 25 moves, an empty list over a feed that has rows, the read failing: the cached list, then the feed's two after ten
minutes and the feed alone when nothing was ever read). Not covered: a real stackshot, the page's look (the strip's markup and script are unchanged).

Not covered, and why: the page's look and behavior in a browser except the width rule (then `test_chat_no_sideways_scroll.py`, now `test_chat_retired_ui.py`; GitHub CI runs it, the test box has no browser); a real transcript (the rule was established from them and the
shapes are in the fixtures, but a test never reads one).

### The readings on each machine row: `tests/machines.sh` and `tests/machinespost.sh`, extended (Wed Nov 25th 2026)

Each machine row of the list the heartbeat posts (interface 39, version 62) and `sala machines --json` prints gained four optional keys: `online` and `last_seen` from this box's `tailscale status --json`, `versions` (this box's own claude and sala versions, on its own row only) and `checked` (the second the row was read). A missing, failing, slow or unmatched reading is null, never a guess, and the post still goes. `machine_list()` itself is unchanged (it runs no program); `read_with_readings()` in `lib/machines.py` adds the readings.

Covered, in `tests/machines.sh` (a `tailscale` stand-in first on the PATH, so no run reads a real tailnet): `sala machines --json` with every entry ending in the four keys, the box the tailnet calls Self online with versions claude and sala and the other rows `{}`, an offline peer with its last seen time, a node found by its DNS label, a row no node matches null, `checked` inside the run's own seconds, and the text form unchanged; `add_readings` on canned answers (a match by fleet name, hostname or ssh alias against HostName or the DNS label in any case and never by address, an online node winning over a stale duplicate, the node seen last winning between two stale ones, a LastSeen with an offset, a fractional one and the zero time, no status, no Peer list, an unknown Online and Self offline, the input left unchanged); the 16-entry cap on `versions` (text to text, empty and non-text entries dropped, other rows `{}`); `tailnet_status` for a missing binary, a failing one, junk, JSON that is no object and one that hangs (stopped at the timeout with its process group, the process gone), and `--json` with tailscale hanging exiting 0 with every reading null.

Covered, in `tests/machinespost.sh` (the heartbeat run for real in a sandbox home): the readings in `machines.json` for an online peer, a stale duplicate node, an offline peer with a fractional LastSeen, a node found by its DNS label and never seen, and rows no node matches; `checked` equal to `written` on every row; one `tailscale status --json` per run and no other call; the posting box's own row (named by the heartbeat's name) online with versions claude (the heartbeat's own reading) and sala (the checkout's short commit) and the other row `{}`; a failing, a garbled and a hanging tailscale (stopped after 10 s, process gone) leaving every online and last_seen null with the heartbeat exiting 0, nothing logged and the post going; no tailscale on the PATH (`publish()` still writes and posts); `fingerprint()` unchanged when only `checked` and `written` move and changed by another online, last_seen, versions, name, a row more or another `not_read`; the real body and the contract's own sample sharing one shape; and the contract text (version 62, the changelog line, the new wording of interface 39). The suite's other checks changed in two places: the body's rows are compared with `sala machines --json` apart from `checked`, and every entry must carry `machines.KEYS` then `machines.READING_KEYS`.

Changed: `lib/machines.sh` and `tests/help-snapshot.txt` (the `--json` usage line), `docs/subcommands.md`, `docs/heartbeat-store.md`, `docs/stackshot-contracts.md`.

Not covered, and why: a real tailnet (the stand-in answers, in tailscale's JSON shape: Self, Peer, HostName, DNSName, Online, LastSeen); the real `claude --version` (the stand-in prints one); a tailscale missing from the PATH at the heartbeat level (only `publish()` and the reader are run with a PATH that has none, since a test box may have it installed); anything on stackshot's side (the receiver draws a row stale after 900 s; that is its own to build and test).

### The chat session in sala's own view, first step: `web/tests/test_chat_session_view.py`, `test_chat_session_view_ui.py` (browser), new

Kept (`test_chat_session_view.py`, no browser): `Session.to_json` carries `"chat": true` for the session `SALA_CHAT_SESSION` names and for no other (no other key differs, a sleeping chat session carries it, a name that merely starts the same
or a setting that is empty, unset or not a name does not), and `GET /api/sessions` marks that one session only. The page's text: the entry is the first line of the sidebar's views above New session with its icon, label, "chat", dot and
count; `#chat-strip` is one element, before `#chat` in `#chat-pane` and not inside it, and `showTail` and `leaveSession` never touch it; ids are unique and the composer, attach button, file input and send button each exist once; the old
page's script and sheet are not loaded; the flag drives `chatSync`, `selectSession`, `leaveSession` and `loadSessions` re-decide it, the session's row is hidden only while the entry exists, its unread count stays out of the Unread
total; the marks are read from `api/chat` on a 25 s timer that skips a hidden page and runs while the session is closed, the strip is read again after stream activity, debounced; the entry's href, selected and `aria-current`, and the drawer
closing after it; the switch is drawn disabled and says "not active yet"; the strip's rules are all scoped to `#chat-strip`, the left cap is one rule under `body.chat-session`, the entry's name keeps a floor width, the waiting chip is the red
`--waiting`, nothing added scrolls by its own overflow; the new strings exist in English and, as escapes only, in Korean; and the first page still carried its own copy of the pieces the strip copied (the fourth step removed that test with the page).
Kept (`test_chat_session_view_ui.py`, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it): the entry above New session with its marks following a changed answer, hidden with no session set, a 40-character name cut
by its ellipsis with the marks whole (also at 360 and 320 px, inside `min(300px, 85vw)`), a click opening `s/<name>` with selected and `aria-current` and a phone's drawer closing, one row only for the session (the Overview still lists it, the
ordinary row back with no chat session set); the strip showing two waiting moves, a motion line and the switch off with its count, a new move marked "new", the strip surviving the thread being replaced and read again after stream
activity, and no strip and no class for any other session; one composer and an image paste making one chip; the spinner of a working chat session; a parity test (the same transcript opened as the chat session and as another one: header,
title, composer, send and attach buttons, the owner's bubble, copy button, messages and font size give the same boxes and computed style, only the assistant's text width differs); and no sideways scroll at 1280, 390, 360 and 320 px, drawer
shut and open, with a 300-character word, a long address, wide code and a wide table in the thread and long text in waiting subjects and motion lines.

Not covered, and why: the retirement of the first page (the fourth step, below); the look of the
strip on a real phone (the checks measure boxes and computed style, a screenshot shows the look).

### The chat session in sala's own view, second step (the kept-back switch): `web/tests/test_chatkeep.py`, `test_chat_kept_ui.py` (browser), new; `test_chat_session_view.py`, `test_chat_session_view_ui.py` changed

Changed: the stage-one tests that held the switch disabled ("not active yet", the `keptOff` string) now hold it live: a checkbox with a change handler that sets the view's flag and `chatSync` toggles `body.chat-kept-on`, the strip's count read
from `keptLines` first; the strings of the kept lines (`chat.kept.open`, `chat.src.*`) exist in both languages; one renderer (`renderMessage` with role `kept`, no `innerHTML`, never counted as a new message) and the rules that hide a kept
line unless the switch is on and never scroll by their own overflow.

Kept (`test_chatkeep.py`, no browser; the rule and the reads): a turn the owner started shows whole (tool calls and results), and a message delivered into it is shown as sala shows it, not kept; a hidden turn is ONE kept message with the
source, what it was and what the session did, and none of its own lines or tool calls show; the five kinds of source (another session, sala's mark, an origin the rule does not know, a turn the owner then spoke into), the unknown one kept back
and counted, and a user line with no origin at all (not what Claude Code records for typed text) kept back while the same line with the human origin shows; a hidden turn for the owner shows its reply alone with the mark off and has no kept line, and the mark is never drawn in his own turn either (a reply that is only the mark keeps its text); a hidden turn still working is an
open line and its reply lands on the same uuid, a reply for the owner that lands later withdraws the line; a reply still being written does not close a turn while the session works; the count of the switch (`kept_today` with the taken-over
turns) equals the number of kept lines for the whole transcript and for a transcript cut at each of 19 points, and the count without the taken-over turns is as it was; the stream cut at each of 19 points gives the thread the history gives; older pages
(five page sizes, three read windows) make the whole thread with no repeat and every cursor a line's start, newer pages the same, a page around a line holds the turn it is in, a turn longer than a page is never cut, a look-back that finds no
closing reply still reads every line, lines that are not messages and a line still being written are skipped; over HTTP (the real server): the chat session's transcript carries the kept lines and another session's is as it was, a cursor that
is not a line start is a 400, and the stream sends the thread and then the lines that come in. A mutation (the rule that keeps a delivered turn back replaced by "show it") was run once: 18 tests failed, then it was restored.
Kept (`test_chat_kept_ui.py`, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it; it was written and collected on a box whose Chromium does not start, so CI is its first run): the switch is live and off at first, the kept
lines are in the thread and hidden, the owner's turns and a tool call show, a click shows every line and a second click hides them, the count in the strip is the number of lines, no `[for ...]` or sala mark and no hidden turn's own line is in
the page at all; a hidden turn that arrives while the page is open adds its line and the count, its reply lands on the same line, and a reply for the owner shows itself and takes the line away; the owner's own turn streams as it arrives; the
header stays when the thread scrolls and there is one composer; and no sideways scroll at 1280, 390, 360 and 320 px, drawer shut and open, switch off and on, with a 300-character word, a long address, wide code and a wide table in the owner's
turns and long text in the kept lines.

Not covered, and why: a real transcript (the rule was established from real ones and the tests use made-up lines in their shapes); the look of a kept line on a real phone (the checks measure boxes); the browser tests on the box that wrote
them (its Chromium does not start headless there, CI runs them); the retirement of the first page (the fourth step, below).

### The chat session in sala's own view, third step (link cards): `web/tests/test_chat_link_cards.py`, `test_chat_link_cards_ui.py` (browser), new

Kept (`test_chat_link_cards.py`, no browser, 32 tests): `chatkeep.with_cards` gives a reply the cards of `chatpage.cards`'s rule over its text blocks, in order: a Canvas link (a path, or an address on the host the request came to, titled from the
local Canvas store) and a claude.ai artifact link (titled by its link text), each address once, a tool call's text not read, an address on another site or a host that is not this one's no card, any other link none; a message that is not a reply
(a user message, a kept line) and a reply with no such link have no `cards` key and are not otherwise changed; at most six; nothing is fetched (the network calls are patched to fail); a hostile link text is cut to a title and stays a string.
Over HTTP (the real server): the chat session's transcript (the last page, `after`, `around`) and its stream (`reset`, and each `append`) carry `cards`, a reply for the owner (his mark off) carries them too, and another session's transcript
and stream carry none. `linkCard` (the function's own text from `app.js`, run in node with `el` and `tx` recorded): a card is one `<a>` with class and address, and `target="_blank"` with `rel="noopener noreferrer"` for an artifact only (a Canvas card has neither, see the section on same-window links below), the title as text (markup in it is
not markup), the kind and "opens a page" by their i18n keys, no title makes the kind the title; fifteen addresses and shapes that are not a card (a `javascript:` address, a look-alike host, an address with the artifact URL inside another, `http`,
a query, no address, a Canvas number that is zero, a string or a fraction, an unknown kind, no kind, null, a string, a number) are not drawn. The page's text: one renderer draws a reply's cards under its text and before its copy row, the
function has no `innerHTML`, fetch or `window.open`, the three strings exist in both languages with Korean as escapes, the card's rules are all under `#chat`, use only sala's tokens (no color of their own), give the panel, border, 8 px corner,
`min(100%, 420px)` width, the hover and the accent focus ring, break text anywhere and never scroll by their own overflow, and no second page's script is loaded.
Kept (`test_chat_link_cards_ui.py`, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it; it was written and collected on a box whose Chromium does not start, so CI is its first run): three links in a reply make three
cards under the text with the right address, title and kind, a new tab, `rel` noopener, and the two links that are not cards stay plain links in the text; a card takes the keyboard's focus; a card has the panel color, border and corner of a
tool-call fold and its three lines read at 4.5:1 or better, in the dark and in the light palette; a language change words a card in place; a reply that arrives while the page is open gets its cards; another session given the same transcript
has plain links and no card; and no sideways scroll at 1280, 390, 360 and 320 px, drawer shut and open, with a 300-character word and a long address in a card's title, a 300-character Canvas title, long artifact addresses, and a long address
and a long word as plain text in the same reply (the page, the pane, the strip, every box of the thread, and each card and each line of it).
Two mutations were run once: the card's artifact pattern loosened to any `https://` address (3 of the not-a-card cases failed), and the reply-only check of `with_cards` removed (the user message and kept line cases failed); both were restored.

Not covered, and why: the look of a card on a real phone (the checks measure boxes, computed style and contrast); the browser tests on the box that wrote them (its Chromium does not start headless there, CI runs them).

### The chat session in sala's own view, the pinned "Your move" line: `web/tests/test_chat_wait_pin_ui.py` (browser), new; `test_chat_session_view.py`, `test_chat_session_view_ui.py` and `test_chat_retired_ui.py` follow it

What waits on the owner used to sit inside the thread's scroll, thousands of pixels above the screen on a long thread. It is now `#chat-strip-wait`, the first child of the pane, sticky at its top (under the header): one line (a button, `aria-expanded`, "Your move · 3") that every page load starts closed, which opens the list (at most 40vh, the list scrolling up and down inside it); no line with nothing waiting. The motion lines and the kept-back switch stay in `#chat-strip` and scroll with the thread; the "nothing waiting" string is gone.
Kept (`test_chat_session_view.py`, no browser): the markup and the sticky, 40vh and vertical-only rules, the button and its `aria-*`, the new strings in both languages with Korean as escapes. Kept (`test_chat_wait_pin_ui.py`, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it; it was written on a box whose Chromium does not start, so CI is its first run): closed by default with the count and a real button; a click and Enter open and close it and a read of the strip keeps it open; nothing waiting draws no line and a move brings it back; on a 40-turn thread scrolled to the bottom, the top and the middle the line's top is the header's bottom, closed and open, at the same height; open it is never above 40vh, thirty long moves scroll inside it, a title link keeps its address and is not covered, and the thread's scroll does not move; the header and the composer have the same boxes with no line, a closed line and an open one; another session has no line and its thread starts at the top of the pane; and no sideways scroll at 1280, 390, 360 and 320 px, closed and open, drawer shut and open, with a 300-character word and a long address in the items (the page, the pane, the pinned box, its list, its button, every box of it), plus the shared measure of `test_chat_session_view_ui.py`.

The group's name (Thu Nov 26th 2026): the line, the list heading, the expand title and the sidebar chip's title say "Your move", stackshot's name for the group (Korean: stackshot's own label, held as escapes), where they said "Waiting on you". Kept in `test_chat_session_view.py` with no browser: both tables' text for those keys read back, the English plural forms ("1 item in Your move", "3 items in Your move"), Korean's single form, and neither table holding the retired phrase for them.

Not covered, and why: the feel of the pinned line under a real finger and a real on-screen keyboard (the checks measure boxes and use synthetic input); the browser tests on the box that wrote them (its Chromium does not start headless there, CI runs them).

### The chat session in sala's own view, the open list without its heading, rows that hang from their dot, a clean cover: `web/tests/test_chat_wait_pin_ui.py` (browser), `test_chat_session_view.py` follows (Thu Nov 26th 2026)

The open list repeated the pinned line as a heading row ("Your move" and "straight from the board"), a row's dot could sit alone on a line when the title was long (the dot was a flex item that wrapped), and the box's cut-off last row let the thread's next card look as if it stuck out of it. Now: no heading row (`chat.wait.h` and `chat.wait.sub` are gone from both tables; the panel's aria-label is the line's text); a row is a two-column grid, the dot (a box as high as the first line, the circle in its middle) and the content as one block of inline text (id, title link, "new" tag), so wrapped lines start at the content's left edge (under the id), never under the dot; the box keeps its opaque panel colour and gets a 1 px bottom border and a soft shadow, and the list's own scroll ends with 12 px under the last row. It does not push the thread: it stays a sticky box over it.
Kept (`test_chat_session_view.py`, no browser): both tables lack the two strings, the script and style sheet lack the heading, the panel starts with its list and gets its aria-label from the line, the row grid, dot and inline-content rules, the box's background, border, shadow and 40vh, the list's bottom padding. Kept (browser, CI only): no heading element in the open list; at 1280, 390, 360 and 320 px with a 300-character word, a long Korean title (escapes only) with a long address, a short title and a row with no id: the dot's middle is inside the first line of the row's text, the content starts right of the dot and stays in the row, every wrapped line of a title starts at the content's left edge and the long titles do wrap; the box is opaque with a 1 px bottom border and a shadow, and at the end of the list 12 px follow the last row; every row is at least 44 px high on a touch screen. The sideways-scroll checks are as before.
Not covered, and why: how the shadow looks over a real thread (the checks read computed style); the browser tests on the box that wrote them (CI runs them).

### The chat session in sala's own view, ids on the pinned list and no Answer link: `web/tests/test_chat_wait_pin_ui.py` (browser), `test_chat_session_view.py` and `test_chat_session_view_ui.py` follow (Thu Nov 26th 2026)

Each row of the pinned "Your move" list now shows its board id (the `id` of the entry, as stackshot wrote it) as a small plain label before the title, and the separate Answer link is gone: the whole title is the one link to the item (`.wait-link`: the item's address, a new tab, `noopener noreferrer`, keyboard focusable, the list's visible focus ring), or plain text when the entry has no address. A row with no id shows the title alone; a row with no subject shows its id once, as the title. The string `chat.wait.answer` is removed from both language tables; no string is added. The id label sits beside the link, not inside it, so it can be selected and copied.
Kept (`test_chat_session_view.py`, no browser): no `chat.wait.answer` in either table, the script or the style sheet, no `.answer` rule left, the row builder (id as text before the link, one link a row, the link's attributes, plain text with no address, nothing set as markup), the focus-ring rule, the touch rule (12 px of padding and a 44 px minimum on the link), the id and link rules that let long text wrap. Kept (browser, a headless Chromium, else skipped; GitHub CI runs it): the strip's rows show their ids and titles as links with their addresses and no `.answer` element; opened, the first and the last of thirty long moves have their id label (real, selectable text before the link), their title link with its address, target and rel, scrolled into view with `nearest` and polled, what shows of the link is inside the pinned box and the point in the middle of it hits the link (a row can be taller than the box on a phone); rows with no address, no id and no subject; a late row gets its "new" tag after the link; the link is in the tab order and the id can be selected; on a touch screen at 390, 360 and 320 px every link is at least 44 px high; no sideways scroll at 1280, 390, 360 and 320 px, closed and open, drawer shut and open, with an 80-character id before a 300-character word and a long address, and every id, link and tag inside its row's box.
Not covered, and why: the browser tests on the box that wrote them (its Chromium does not start headless there, CI runs them); a Tab key press moving the focus to the link and the ring drawing (the rule is read from the style sheet and the link's tab index from the page; a synthetic Tab through the debugging protocol is not reliable across Chromium builds).

### The chat session in sala's own view, a cue that the "Your move" list scrolls and a wrapped "new" tag at the content's edge: `web/tests/test_chat_wait_pin_ui.py` (browser), `test_chat_session_view.py` follows (Thu Nov 26th 2026)

On a phone the open list is capped at 40vh and scrolls inside, and nothing showed that more rows were below: the fifth row's bottom hairline and the box's shadow read as the end, and the sixth row and the footnote were out of sight. The list now carries a soft band of the text colour on its last 24 px (two background layers of the list itself: a shadow fixed to the box's bottom edge, and a cover of the panel colour attached to the content's end that wipes the shadow out as the end comes in view), so it is there with more below and gone at the end, never over a row's text, and adds no box or width. Separately, a "new" tag that wrapped onto its own line started 8 px right of the content's left edge (its own start margin was kept at the line start); the 8 px is now the end margin of the title before it, so it holds only when the tag follows on the same line.
Kept (`test_chat_session_view.py`, no browser): the list's rule has the two layers in order (the cover first, attached to the content, as high as it needs to be for its solid part to cover the whole 24 px shadow; the shadow second, fixed to the box's edge, in the text colour), both on the 4 px grid, no mask, no pseudo-element on the list, the sideways scroll still off; the tag's rule has no start margin and the title's end-margin rule is the only holder of the 8 px; the id's own end margin and the script's tag-after-title order are untouched. Kept (browser, CI only): at 390 and 360 px with eight long moves, at first open the pixel 4 px above the list's bottom edge (read from a 4 by 4 screenshot, in the left gutter where no row draws) differs from the pixel 4 px under its top edge, the amount left below is read and not assumed, polled; after scrolling to the end the two are the same colour, the last row's title link is the element at its middle (nothing covers it), the footnote is still there, and back at the top the band returns; no width scrolls sideways with the band showing. At 390, 360 and 320 px a "new" tag with one letter of title follows it on the same line at an 8 px gap, and with the title lengthened one letter at a time there is a length that leaves the tag alone on a line, where its left edge equals the id's left edge (within half a pixel); nothing is wider than the window.
Not covered, and why: the band's look on a real phone, in the light colours and over a real thread (the check reads one pixel of a dark-scheme page; the colours come from the same variables as every other part of the box); the browser tests on the box that wrote them (its Chromium does not start headless there, CI runs them, so CI is their first run); a browser without `:has` (the gap after a title is then lost, the tag still starts at the left edge when it wraps).

### The chat session in sala's own view, fourth step (the first page retired): `web/tests/test_chat_retired_ui.py` (browser), new; `test_chatpage.py`, `test_chatturns.py`, `test_chat_session_view.py`, `test_chat_link_cards.py`, `test_slim_touch*.py` changed; `test_chat_no_sideways_scroll.py` removed

`/chat` was a page of its own (`chat.html`, `chat.js`, `chat.css`) beside sala's view of the same session. It is now an address that leads into the view, and the page and everything only it used are gone: the three files, 22 strings of the page's
(the page's states, composer, wake and update sentences), `chatpage.visible_window` and `chatturns.entries` (they built the page's thread, which the view draws itself from `chatkeep.py`), the `entries`, `pid`, `status`, `owner`, `now`, `version`, `styles`
and zone fields of `GET /api/chat` (nothing the entry and the strip read), and the first page's tests. What stays, and why: `GET /api/chat` (the entry and the strip read it), `chatturns.py`'s rule of who started a turn and `chatpage.cards` (the kept-back lines
and link cards of the view are built from them), and the `chat.*` strings the strip uses. A wrong answer is a dead `/chat` link, a redirect to the host's root (the app may sit under a prefix), the old page served beside the new, a leftover that
keeps a deleted page's code alive, or a chat session that does not show it is working.

Kept (`test_chatpage.py`, no browser): `/chat` answers a 302 with `Location: ./s/<the session>` (relative, never starting with `/`), `./` with no session set; followed, it lands on sala's page with the strip in it and no `chat.js` or `chat.css`;
`/static/chat.html`, `chat.js` and `chat.css` are a 404; `/api/chat` with no session set is exactly `{configured: false}` and with one has exactly the keys the entry and the strip read (no thread, no pid), the count of kept-back lines and the moves
and motion lines as before. `test_slim_touch_rule.py` holds that the three files stay gone. `test_chatturns.py` reads a transcript through a small helper in the test file now (the rule's own checks are unchanged).
Kept (`test_chat_retired_ui.py`, a headless Chromium, else skipped; GitHub CI runs it; it was written on a box whose Chromium does not start, so CI is its first run): `/chat` loads the main page at `/s/<the session>` with the session selected and its
strip showing, and at the app's own page with no session set; a working chat session shows the spinner every session shows (the existing `test_a_working_chat_session_shows_the_sessions_own_spinner` in `test_chat_session_view_ui.py` holds the same
against the real stream) and an idle one does not; and no sideways scroll at 1280, 390, 360 and 320 px after the redirect.
A mutation was run once (the redirect made absolute): the relative-redirect tests failed, then it was restored.

Not covered, and why: the look on a real phone (a rendered side-by-side of the chat session and another session at 1280 and 390 px was made for the pull request, not kept as a test); the browser tests on the box that wrote them (its Chromium does not
start headless there, CI runs them).

### The chat session hides background-task rows and the composer words follow the language: `web/tests/test_chat_task_rows.py`, `test_composer_words.py`, `test_chat_task_rows_ui.py` (browser), `test_composer_words_ui.py` (browser), new

A `<task-notification>` row (a subagent or a background command finished) is not drawn in the chat session's view, and the composer's placeholder and its `aria-label` are the page's language after a send, a session switch and a draft put back (`resetDoc` had been giving back the words of the editor's creation).

Kept (`test_chat_task_rows.py`, no browser): a notice (a user line or a queued attachment) inside a turn the owner started draws no row and leaves the turn exactly as it is without the notice; the ordinary reader (`transcript.parse_line`) still draws it and `classify_user` still calls it delivered; a notice that starts a turn has no kept line and is not counted, with a reply for the owner still shown without the mark and a turn the owner then spoke into leaving no line; the other hidden turn keeps its line and the count equals the kept lines for a transcript cut anywhere; the stream cut anywhere and older pages give the thread the history gives, with no task row; the transcript file is byte for byte as it was. Kept (`test_composer_words.py`, node): the words are in both tables; `setText` is the one `resetDoc` and paints after it, the language hook and the start use the same function; a model of the bundle's `resetDoc`, running the real functions of `app.js`, keeps the placeholder and the label in the active language after a language change, a send, a width and a touch-mode change, on a page made in English and one made in Korean, and a copy of the model without the paint brings the creation words back (so the test can fail). Kept (`test_chat_task_rows_ui.py` and `test_composer_words_ui.py`, a headless Chromium at 390 and 1280 px, else skipped; GitHub CI runs them): the chat session's page has no notice, no "finished" text, no empty bubble, the count equal to the one kept line, switch off and on; the same transcript in another session shows its four notices folded; a page loaded with a Korean preference, a switch to Korean and back, a late language, a send and a leave-and-return with a draft all read the active language's placeholder and label.

Not covered, and why: the two browser tests could not be run on the box that wrote them (its Chromium does not start headless), so CI is their first run; a real phone's keyboard opening and closing (the placeholder follows a width change in the model, the viewport resize is the same media query).

### The chat session's label in the header and the tab title: `web/tests/test_session_label.py`, `test_session_label_ui.py` (browser), new; `test_chat_session_view_ui.py` changed

The sidebar's entry calls the chat session by its label; the header at the top of the session view and the tab's title said its raw name. While the open session is the chat session, both now say the entry's label, from one function (`sessionLabelFrom` in `shared.js`, called in `updateHeader` behind `isChatRow` and nowhere else); the real name is the header's tooltip. Every other session and view is drawn as before. A wrong answer is a header that disagrees with the entry, a label that leaks into another session's header or the Overview, or one that stays stale after a rename.

Kept (`test_session_label.py`, no browser; the function runs in node): a labelled chat session reads as its label, any other session as its own name; no answer yet, none configured, a `configured` that is not `true`, an empty or non-text label and a missing session all read as the real name; a renamed label is read live. The text of the scripts: one definition and one call (in `updateHeader`, behind `isChatRow`), no other script names the function, the old header, tab-title and entry lines of every other view are as they were, and `chatMarks` redraws the header when the label comes, changes or goes.
Kept (`test_session_label_ui.py`, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it; it was written on a box with no Chromium, so CI is its first run): for a session `demo-one` labelled `Demo One`, the header's text, the entry's text and `document.title` are equal and the header's tooltip is `demo-one`; a rename changes all three together (polled, never a fixed wait) and the label going away gives the name and no tooltip; with no label the header and tab say the name; for a second session `demo-two`, while the entry says `Demo One` and even after the label is renamed, the header text, the tab title and the Overview row are exactly `demo-two` and the header has no tooltip; a 150-character label is cut by the ellipsis inside the bar with the whole text kept, and the page is never wider than the screen at 1280, 390, 360 and 320 px.
The label sits in a span inside the name, which has its own ellipsis rule (`#title .name > span[title]` in `style.css`, the one CSS line of the change): without it the span's own box ran past the window and the sideways-scroll measure of `test_chat_session_view_ui.py` and `test_chat_retired_ui.py` failed; the long-label test now runs that measure at 1280, 390, 360 and 320 px.
Changed: the parity test of the chat session against another session no longer compares the title's width and start (the label's text differs from the name's by design); every other box and style is still compared.

Flaky once, and what the test says now (`test_session_label_ui.py`, `test_a_renamed_label_is_drawn_again_in_the_entry_the_header_and_the_tab`): in two full-suite CI runs the last wait, for the name and no tooltip after the label goes away, ran out after 10 s with the header already reading the name and no tooltip, so only the tab's title can have differed, and the failure text was cut short before it. 75 repeats of the test alone, idle and under CPU load, and six runs of four related browser files under load all passed, so the cause is not found. The test is unchanged in what it holds; its three waits now put the whole read (header, tooltip, entry, tab title, route, selection) into the failure message as one JSON line, so the next failure names the part that differed.

Not covered, and why: the browser tests on the box that wrote them (no Chromium there; CI runs them); a sleeping chat session, which keeps its name in the header as every sleeper does; the label in a Korean-language page (it is text from `api/chat`, never translated, and no string was added).

### The strip's words for the group come from stackshot: `web/tests/test_chat_group_words.py`, `test_yourmove.py`, `test_chatpage.py`, `test_chat_session_view.py` changed; `test_chat_wait_pin_ui.py` (browser) changed (Thu Nov 26th 2026)

A rename of the group in stackshot must not leave sala showing the old words. `GET /client/your-move` now carries the group's own name (`"group": {"en", "ko"}`, interface 40, contract version 63); `yourmove.py` takes it whole or not at all, `GET /api/chat` passes it on as `group` (null when there is none), and the strip's line, its expand and collapse titles, the panel's label, and the drawer entry's tooltip and chip title take it as `{group}`. sala's own words (`chat.group`) stay only as the fallback.

Kept (`test_yourmove.py`, no browser): both words 1 to 40 characters once stripped, no control or format character (a newline, a tab, NUL, a zero-width mark, a bidi override: checked before the strip) and no `<` or `>`; a missing, non-dict, one-word, non-string, empty, over-long or markup group is no group and never an error, whatever the rest of the answer; the group rides with the list in the cache, in the state file (a restart serves it, an older file has none, a hand-edited bad one is read again and dropped) and for as long as the list stands (ten minutes after a failed read); a later answer with none drops it; against the stand-in on a real socket, `GET /api/chat` carries it, drops it for a later bad one, has none for an older stackshot and none while the strip is the feed's. `test_chatpage.py` holds the new key.
Kept (`test_chat_group_words.py`, no browser, node runs the real functions of `app.js`): a served group overrides the fallback in both languages in the line, the aria-label, both titles and the chip (singular and plural), none of sala's own words left; a renamed group shows everywhere and the next read changes it again; 22 kinds of bad group fall back to sala's own words in both languages without an exception; 40 characters and surrounding spaces are accepted, trimmed; `{n}`, `$&` and `&amp;` in a name stay text; a Korean page whose served `ko` equals `en` (even once stripped) uses sala's own Korean and an English page uses the served word; a language change repaints from what is held. The entry's tooltip follows the served group and the fallback the same way; before the first answer and with no chat session the entry is hidden with no tooltip, a language switch in those states or while it is hidden draws no `{group}`, and no element of the markup names a key that takes it. The text: only `chat.group` carries the group's literal words in either table, `{group}` is in the strip's and the entry's six keys and no other string, no other script holds the words, the pinned strip's markup has none, the served name is never written with innerHTML, and exactly four `tl()` calls of `app.js` pass it.
Kept (`test_chat_wait_pin_ui.py`, browser, CI only): with the group renamed ("Decide demo") the closed bar reads "Decide demo · 3" at 390 and 1280 px, with the expand and collapse titles, the panel's label, the chip's title and the entry's tooltip, no "Your move" left, and no sideways scroll (the tooltip is read again on the Korean page and after a later read); a Korean page shows the served ko label, or sala's own Korean when served ko equals en, and back in English; a group changed on a later read repaints, and a bad one (markup, 41 characters, one word, a string, null) is sala's own words.
Not covered, and why: stackshot's own Korean strings are private, so sala's public tests cannot read them (the protection is that sala draws what is served and keeps its own copy as the fallback only).

### The chat session's own thread, the server's read: `web/tests/test_chat_thread.py`, `test_chat_thread_golden.py`, `fixtures/chat_thread_golden.json`, new (Thu Nov 26th 2026)

`GET /api/chat/thread` (`chatthread.py`) answers the owner's messages and the replies to them, and nothing else; no page read it when these were added (the chat session's own layer, below, reads it). A wrong answer is another session's words or a tool's output in the thread, a message of the owner's or its answer missing, a page that repeats or drops a line, or a change in what any other read answers.

Kept (`test_chat_thread.py`, no browser, made-up lines): the exact thread of one transcript of every kind of line (typed, queued, an accepted suggestion, no `promptSource`, the queued attachment, a slash command typed in the pane, a message relayed in the middle of the owner's turn, a hook's follow-up, a delivered turn with and without the owner's mark, a task notice, sala-marked lines, narration, thinking alone, command output, a delivered turn the owner takes over); each of the owner's forms equals `transcript.parse_line`'s message; image and markdown-image addresses keep their block numbers; the forms of the mark; sidechain, synthetic and compaction lines; a final reply shows whatever stopped it (`end_turn`, `max_tokens`, `stop_sequence`, `refusal`), and a tool call, a line with no stop reason, a synthetic, sidechain or meta line is none; when a turn is open. Paging, with real and very small read sizes: older pages, newer pages and pages around a line all add up to the one whole read, cursors are line starts, a hook's follow-up is never cut from its turn, the end of a long transcript is read without the rest and no segment twice, a long stretch that shows nothing does not give an empty page. A tail read followed by appends equals the history with the file cut at every line, and in the middle of every line. The cache is read again only when the file changed and the cards of one request do not reach the next. The route: nothing set, the keys of each kind of read, 400s, no other session served whatever the request says, `busy`, a sleeping chat session read and not woken.
Kept (the same file), the turns with no reply: an interrupt of the owner's turn and a command of theirs that only ran locally (output as a user line, stdout or stderr, or as a system line) let no later delivered reply in unmarked, and each opposite case (their message after an interrupt, work going on after one, a command typed while their turn works or before its first reply, a command the session answers, output that follows an answer or another message, a delivered turn interrupted or taken by a command, the interrupt's words typed or sent by someone); the paging, append and cut-at-every-line reads above run over these cases too, and a read from every turn start equals the rest of the whole read; a command's caveat opens nothing and no read starts at it.
Kept (the same file), a reply a Stop hook refused (a transcript with the real shape: the meta user line `Stop hook feedback:`, then the `hook_blocking_error` attachment and the `stop_hook_summary` system line): the later reply alone shows; with no later reply yet the earlier one stays; two refusals in a row leave the last reply (and the one before the last refusal while none follows it); only the replies right before a refusal go, not those of another turn nor ones the owner's next message answered; a reply with a tool call before it (no tool row is drawn in this thread, so only text could go); equal texts decide nothing; a transcript with no refusal is unchanged; pages, a tail read with appends, `replies=1` and the plain session view (both replies still shown). The tests that compared appends with the history now leave out the replies the selector says were taken back, since an append cannot retract.
Kept (`test_chat_thread_golden.py`): for a session that is not the chat session, with no chat session set and with another one set, the transcript route (last, older, newer, around), the stream's `reset`, `GET /api/sessions` and `GET /api/chat` answer the same JSON text as recorded from the code before this read was added.
Mutation runs were made once each in a copy of the tree, one rule of `chatthread.py` broken at a time (a hook's follow-up starting a turn, all blocks, unmarked replies of no turn, delivered messages, a cut turn in a newer page, an empty page, an idle session busy, the cache changed by a request; for the turns with no reply and the stop reason: a caveat opening a turn, system-line output not read, an interrupt ignored, a command always or never ending the turn, the turn's owner not put back, no taking up again, a command still waiting after a reply or after another message, every owner line taken for a command, a follow-up reopening an ended turn, `end_turn` replies alone, a read starting at a caveat, anyone's words read as an interrupt or output, error output not read, the tool-use interrupt unknown): each failed at least one test.

Not covered, and why: a page (the layer's section below holds the one that reads this). A turn that ends with no line saying so (an interrupt that wrote none, a command with neither output nor reply, an API error, a restart) cannot be told apart from one still working: it stays the owner's and a test holds exactly that, as the rule. The interrupt and local command lines are made up after the shapes real transcripts hold; a change in how Claude Code words them would pass these tests. No reply cut off at `max_tokens` was found in a real transcript, so what Claude Code writes after one is not covered (by the rule, a delivered line after it starts a turn of its own). The golden file leaves out the stream's later events, which `test_chatkeep.py` and the transcript tests hold.

### `web/tests/test_transcript_images.py`: new, 19 (Thu Nov 26th 2026)

The images a transcript line holds as base64, served through `/api/image`. Neither of the rule's losses applies; what these checks keep guards what the browser is handed under the terminal's own address: the media type is whatever the transcript line says, so the route answers only for png, jpeg, gif and webp, with `nosniff` and the sandboxing policy of the other image routes. Route (a test client), each at `content[i]` and inside a tool result: the four types, and a line with no media type (read as a png), served with their bytes, type, headers and day of private caching; svg, html, a script, pdf, an unnamed binary, bmp, a type with a parameter, two types in one value, an upper-case type and a value that is no string each answered with the same body as the 404 of a block that is not there; a `document` block not served. Browser (CI, skipped where no Chromium starts): under those headers the chat draws the thumbnail, and its URL opened in the tab shows the image.
Not covered, and why: Firefox and Safari.

### The chat strip's second tab, "On it": `web/tests/test_involved.py`, `test_chat_onit_ui.py` (browser), new; `test_chat_group_words.py`, `test_chat_session_view.py` and `fake_stackshot.py` follow (Thu Nov 26th 2026)

Superseded the same day: the tab no longer lists board items, and `involved.py` and `test_involved.py` are removed (the last section of this file).

The pinned strip of the chat page gains a second list beside the owner's moves, the open items the chat session is the contact of or an observer on (`web/src/sala_web/involved.py`, `GET /client/involved`, interface 41 of `docs/stackshot-contracts.md`, contract version 64).

Kept (`test_involved.py`, 89 tests, no browser): an item is left out of `onIt` exactly when the first list of the same answer holds it, by id and whatever the read's `list` says of it (a fresh Your move read, one kept through a failure, the board feed once that read is missing, refused, unreadable or past its ten minutes), and every item of the read is then in exactly one of the two lists; the second read newer than the first (an item it already puts on the owner's move stays until the first list holds it, an empty first list included); a feed row that is another's or parked takes nothing off; with nothing to draw the first list from, the second is as read; a list wholly on the first reads as empty; the parse (every item in the order sent, no cap at 150, each id once, only the consumed fields, an address kept only when it is a whole http or https one, a day only when it is a real `YYYY-MM-DD`, a time only when it is one, since taken from the state's change and not from the last write, anything that is no list an error); the cache (answered at once, an empty list an answer, one read per 30 s, the last good list for ten minutes of failed reads and none after, a failure with nothing read is none, the saved file holds text and the name it was read for and never the token, and is handed out for that name only); the read against a stand-in on a real socket (bearer token, the encoded key, 401, 404, 400, 503, unreadable, no token or address in a message); `GET /api/chat` end to end (`onIt` for the configured name, no request parameter or header changes the name asked for, no key for a missing route, an error, a wrong token, an unreadable answer or no token file, kept through a failure and then gone, the rest of the answer and the session list unchanged, nothing read with no chat session, a second session never asked about); and the page's row helpers run in node (late after two days and red after five at the exact bounds, never held or timeless, the three forms of "since", ordinals, a held day that no zone moves, the Korean forms, the mover's words, a row's parts, no "new" tag).

Kept (`test_chat_onit_ui.py`, 50 tests, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it; the box it was written on starts no Chromium, so CI is its first run): the closed bar as high as the line it replaces, both counts, the late dot and the tab's accessible name; one list open at a time, a tab closing its own, the chevron, a read keeping the open list; the tab list by keyboard (arrows, Home, End, Enter, Space, one tab in the Tab order); each kind of row with its colors and words; the quiet 0 and the empty line, both lists empty drawing nothing; no `onIt` the one line as before, the bar coming and going with the read; a Korean page, with the heading under the bar unchanged; a second session with no tabs and the same boxes with the list there or not; markup in every field as text; no sideways scroll at 1280, 390, 360 and 320 px, closed and on each tab, drawer shut and open, with long ids, subjects, movers, group names and dates; the 40vh cap with thirty rows scrolling inside it and the bar in place; 44 px touch targets; and, answered by the app itself from a stand-in stackshot, an item that becomes the owner's move staying in the second tab while only that tab's read has seen it, then leaving it for the first, both counts, the late dot and the tab's accessible name following, the open list staying open and the row tagged "new" in the first.

Changed: `test_chat_session_view.py` follows the pinned box's new visibility rule, `test_chat_group_words.py` now sees five `tl()` calls of `app.js` pass the group (the chevron's title is the fifth), and `test_chat_wait_pin_ui.py` counts the footnote inside the first list's panel (the second list has its own).

Not covered, and why: the real route (the stand-in answers the shape it serves); the two reads' timing against a real board (they are cached apart, each at most once per 30 s, so after an item changes hands it can still show where it was until a later read); a screen reader's own speech (the roles, names and states are what is asserted).

### The chat session's own layer: `web/tests/test_chat_layer.py`, `test_chat_layer_ui.py` (browser), new (Thu Nov 26th 2026)

`static/chatlayer.js` draws the chat session's thread from `GET /api/chat/thread` (the setting `SALA_CHAT_LAYER` that once turned it on is retired: the layer's files are always in the page, and a leftover setting changes nothing); header, composer, message drawing, link cards, the strip and the sidebar entry stay sala's own. A wrong answer is a page without the layer's files, another session's page changed, the session's working lines read as answers, a message or a reply missing or doubled, or a phone page that scrolls sideways.

Kept (`test_chat_layer.py`, no browser; the pure functions run in node): the served page always holds the layer's two lines, the sheet after the other sheets and the script before `app.js`, and a leftover `SALA_CHAT_LAYER` in the environment or sala's config file changes nothing and fails nothing; every rule of the sheet is under the layer's own body class; the lines of `app.js` that hand over are exactly the named ones; which language a text counts as, the first line of a reply, how a newer read joins what is held; and why the layer reads the newest page: a read after a cursor leaves out the later reply of a turn that was open there.
Kept (`test_chat_layer_ui.py`, a headless Chromium against the real server, else skipped; GitHub CI runs it; it was written on a box where Chromium does not start, so CI is its first run): only the owner's messages and the replies to them are drawn, on opening and as the transcript grows; a sent message shows at once, an older one with the same words does not take its place, and the transcript's copy does; the link cards equal the session view's; the working mark has the turn's words only in the language of the owner's last message, a just-sent one included, and goes when the turn ends; older messages come on scrolling up with the place kept; a failed read keeps what is shown, offers Retry and tries again by itself; a reconnect, short or longer than one read, brings what was missed once; a language change; a reload; a session asleep (and awake again), not running, and one that leaves the list while open; no sideways scroll at 1280, 390, 360 and 320 px and across a change of width, with long words, long addresses, wide tables, wide code, a deep list, a wide image, a long card title, the strip, a pending bubble and the working mark; the composer's send request is the session view's; a second session is drawn by the session view with no read of the thread, opened directly and from the chat, and the layer leaves no node in it.
The strip while the thread loads (same file): with the thread's read held, on a cold load, a reload, a switch inside the page and the open session opened again, no frame has the rows of `#chat-strip` laid out while the thread is not in (they would scroll out of view as it arrives and read as a flash; the layer marks `#chat` once the thread is in and one CSS rule keys on the mark), with a message still on its way and so no loading line too (sent while loading, away and back with it pending, sent in the task that opens the session again); what is pinned above them stays, the rows are there once the thread is in, and after a first read that failed they are there under the line that says so; the chat session and a second session opened again show the loading state each should.
The first paint of the chat's address and the loading rule of `style.css` (same file, with the frame recorder, delays and checks of `test_chat_boot_ui.py`), a load and a reload show nothing of another view, then the loading line, then the chat under its label; no frame has the loading line and the strip's rows together, or the rows with no message under them, on a load, a reload and a switch from another session (1280x800 and 390x844) and for a sleeping chat session; with a thread that never arrives the rows stay away and the pinned line stays.
The pinned bar of two tabs (same file; the bar itself is `test_chat_onit_ui.py`'s): at 1280x800 and 390x844 over a thread long enough to scroll, it opens and closes through each state (closed, each tab open, the chevron, the open one's tab closing it, the keyboard); while the thread loads it is on screen, each tab opens its list, and the open list stays open as the thread arrives; and with the longest ids, subjects, movers, group name and dates over the longest thread nothing scrolls sideways at 1280, 390, 360 and 320 px, closed and on each tab.
A running `!` command (`test_chat_layer_ui.py`, with `test_chat_layer.py` for the files): at 1280, 390, 360 and 320 px a `live` event of the stream gives the layer's page the session view's own live block; nothing scrolls sideways or is cut off with long words, long addresses and wide lines in the output, nor with a long word in what Stop answered; the block stays under the thread as it grows and as a thread that was still loading arrives, with Stop in view; Stop posts to the session's stop route; the clear event, a reconnect and another session take it away; the layer's files hold no part of the block.

Not covered, and why: a thread whose page holds fewer messages than asked while older ones remain, in the browser (the paging is held by `test_chat_thread.py`; the layer follows `before` whatever a page holds); the 40-page limit on reading back to a Search result's entry, and the follow to such an entry; a phone's on-screen keyboard; Firefox and Safari.

### The rest of a reply in the chat session's own layer: `web/tests/test_chat_thread.py`, `test_chat_layer.py`, `test_chat_layer_ui.py` (browser) changed (Thu Nov 26th 2026)

The layer's thread held the replies' text alone, so what the session view also shows of a reply went missing with the setting on: the images the session sends, a question it asks, and a turn that ends with an API error or an interrupt. `GET /api/chat/thread?replies=1`, which the layer sends, adds them. A wrong answer is a reply to the owner that is not on the page, a delivered turn's content that shows, a turn that starts or ends differently, a changed answer without the parameter, or a phone page that scrolls sideways.

Kept (`test_chat_thread.py`, no browser, made-up lines): the exact thread of owner turns that hold a `SendUserFile` call (two images and a document), an `AskUserQuestion` call of two questions, an API error and an interrupt, then a delivered turn that holds each of them, and without the parameter the same thread with none of them; nothing from a synthetic line that is no API error, a sidechain or meta line, another tool's call or an input of the wrong shape; nothing in a turn of another session, of a line sala typed or of no turn; an interrupt after a reply shows nothing; none of them changes the turn's state; older and newer pages, a page around a line and a tail read followed by appends add up to the whole read with them, with real and very small read sizes; the route adds them for `replies=1` alone, on every kind of page, and caches the two answers apart. `test_chat_layer.py` asks for `replies=1` too when it holds that no API answer depends on the setting.
Kept (`test_chat_layer_ui.py`, a headless Chromium, else skipped; GitHub CI runs it; it was written on a box where Chromium does not start, so CI is its first run): at 1280x800 and 390x844 a sent image has the markup it has in the session view, a question's header, words, options, descriptions and preview are on the page as text, an API error and an interrupt stand in their places, no tool card shows, and a later read keeps the question's node; the interrupt line takes no pending bubble and does not set the working mark's language; at 1280, 390, 360 and 320 px nothing scrolls sideways or is cut off with 200-character file names, loaded and missing, long captions, and long unbroken words and wide lines in a question, its options and preview, an API error and a message.

Not covered, and why: answering a question, which goes the way every dialog's answer goes (the composer and the Terminal tab, unchanged and held by their own tests), and a real session's dialog; a change in how Claude Code words or records these lines (they are made up after the shapes real transcripts hold); Firefox and Safari.

### Commands, other sent files and answers in the chat session's own layer: `web/tests/test_chatturns.py`, `test_chatkeep.py`, `test_chat_thread.py`, `test_chat_layer_ui.py` (browser) changed (Thu Nov 26th 2026)

With the layer on, a command's output, a sent file that is no image, the answer a question got and how to answer one were not on the page; and a `!` command typed after a turn had ended took the session's reply to it out of both chat views, its line being read as delivered. A wrong answer is a reply to the owner that is not on the page, a delivered turn that shows because a command left a turn open, a message on its way taken for one of these lines, or a phone page that scrolls sideways.

Kept (no browser, made-up lines): a `!` command typed after a closed turn is the owner's and so is what the session answers; one that found no turn open ends its turn at its output line unless the session writes after it, and one typed into an open turn ends nothing; a delivered message after it stays back, the kept-back lines' count stays the number of lines, and a tail read followed by appends equals the history wherever the transcript is cut; eight such sequences read alone, one after another and page by page. With `replies=1`: the output of a `!` or slash command is there and marked, and absent without it; output with no command of the owner's, a second record and a `system` line's output show nothing; the answers show in the order asked, several picks joined, and none for a cancelled dialog, a blank or unknown answer, a sidechain or meta line or a delivered turn; a file that is no image gives its name without the folder and the call's caption once; none of this changes a turn.

Kept (`test_chat_layer_ui.py`, a headless Chromium, else skipped; GitHub CI runs it): at 1280x800 and 390x844 a `!` command's line and output are in the thread, the output takes the live block's place with no stream event saying the command is over and the line takes the pending bubble's, and a slash command and its output show; a command's output leaves the open turn's words beside the working mark; a file that is no image is a name and a caption with nothing to tap; a question that takes several answers says so, the line on how to answer (here with the card's route answering 404, so the page never hears of a card) stands while a message is on its way and goes when a message of the thread follows, it offers no number for a question with several answers or previews, and the answers show and take no pending bubble; at 1280, 390, 360 and 320 px nothing scrolls sideways or is cut off with long words and addresses in a command, its output, an unfolded slash command's output, a file's name and caption, a question and its answer.

Not covered, and why: a real session's dialog, so what the line on how to answer says about the keys the composer sends is read from the server's own rule and not tried on a pane; a change in how Claude Code words or records these lines; Firefox and Safari.

### A waiting question's card under the chat session's own layer: `web/tests/test_chat_layer.py`, `test_chat_layer_ui.py` (browser) changed (Fri Nov 27th 2026)

With the layer on, a waiting question was on the page twice, as the layer's text and as the card (`dialogcard.js`), and under one of several answers the text named the Terminal tab although the card answered it. A wrong rule now is worse than a double: a question, or a part of it the owner needs, that is nowhere on the page, or a line that names a way to answer that does not work.

Kept (`test_chat_layer.py`, node, on cards read by the server's own rule from a captured pane and made-up ones): a card carries a question of the transcript only with the question's words over the question's options and descriptions, as one answer or several as the question takes, wrapped lines and markdown's marks aside, and a call's review carries each question it lists; it carries one of several answers that is not the last of its call (the card of several, its `button` Next); it carries none with previews whole (the card of its layout answers it, and the thread still draws it); it does not carry one of several answers beside a card of one, another question, another dialog, options or words the screen cut off, or no card.

Kept (`test_chat_layer_ui.py`, a headless Chromium with the card's route stubbed, else skipped; GitHub CI runs it), at 1280, 390, 360 and 320 px with no sideways scroll: while the card shows the question, the thread draws no second copy, no line on how to answer and no empty message; one tap posts the option's number with the card's words; with no card, or another dialog's, the text is back and the line names the Terminal tab; once answered the question stays in the thread over the answer. In a call of two questions the one the card does not show stays in the thread with no line, the review hides both, and a card that cannot answer, or none, shows both. A question with previews stays beside the card that answers it, preview included and with no line; the line is back with a card not read as that layout, or none. The card stays last under the thread. The card's own server is `test_question_card.py`. Also: a reply holding a form, a script, an `onerror` image and a `javascript:` link comes out as the same markup with the setting on and off, with none of them in it and nothing run.

Not covered, and why: a real pane. The layouts with previews and with several answers before a call's last question are read from Claude Code 2.1.332's own code and screens made after it, not captured; that the shared card itself offers buttons there, in the session view too, is not changed. A pane too short to hold a dialog whole.

### The chat strip's rows under a finger, and a list cut under the tabs: `web/tests/test_chat_onit_ui.py` (browser) changed; `test_chat_wait_pin_ui.py` (browser) and `test_chat_session_view.py` follow (Thu Nov 26th 2026)

On a touch screen a title link's tap area was about 40 px on the first list and 30 px on the second, where the line under the title lay over its lower part; and under the bar of tabs a list scrolled down was cut right on the selected tab's underline. Under a coarse pointer the link's box is now padded to just over 44 px and lifted above that line, with no row taller; under the bar the list starts 4 px lower and is cut there.

Kept (`test_chat_onit_ui.py`, a headless Chromium, else skipped; GitHub CI runs it): at 390x844 and 1280x800 with touch, on both lists, one-line rows next to each other and a wrapped title: at five places along every line of every link `elementFromPoint` gives that link at least 44 px of height, no two links' boxes cross, the places on the line under a title answer as the link, a point of the row beside the link does not, a one-line row is at most 45 px (61 px with the line under it); with a mouse the link has no padding; at both sizes a thirty-row list scrolled to its end starts at least 3.5 px under the selected tab and nothing of it answers in between, and at rest it starts about where it did; a second session, with a mouse and with touch, is laid out the same with every style rule naming the pinned box deleted from the page.

Not covered, and why: a real finger and a phone's own browser (touch is emulated); a fallback typeface whose box is far from 1.15em (the padding assumes about that, as the page's face and the usual system faces have it).

### A reply stays inside its own box: `web/tests/test_md_rules.py`, `test_md_rules_ui.py` (browser), new; `test_reply_footer.py` follows (Thu Nov 26th 2026)

A reply keeps what the sanitizer keeps by default, drawings, video, audio, formulas and inline style included. Its box has layout and paint containment, and `MD_PURIFY`, `mdAttr`, `mdStyle` (`shared.js`) and `mdSanitize` (`app.js`) take out what no box holds, what acts and what would answer to a name of the page's. A wrong rule is a reply that paints or takes a tap over the page's own parts, restyles it, opens over it, draws a control or is found by one of the page's own lookups; or ordinary formatting that disappears, moves or is cut.

Kept (`test_md_rules.py`, 13 tests, node): the vendored sanitizer is the pinned release with its recipe; the configuration is the library's defaults but for the named elements and attributes; classes, the prefix on every name and every pointer at one (links keep their address; an animation naming its target by address loses it), the pointer picture, the tab order, the inline style trim, the inline style that would hold content wide, the one input; `app.js`'s hooks and per-element pass against a stand-in library; which elements at a box's edges hand it their margin, and which numbered lists get a wider indent, on stand-in trees; the vendored `marked`'s output for every markdown feature passes unchanged.

Kept (`test_md_rules_ui.py`, 15 tests, a headless Chromium at 390x844, else skipped; GitHub CI runs it): for each way of reaching out (fixed, absolute, sticky, negative margins, transforms, shadows and outlines, filters, huge glyphs, a drawing's overflow, an animation), no pixel of it outside the reply's box, no tap outside finding it, nothing over a frame in the chat or on the page, nothing in the top layer, the page around it with the same boxes, computed styles and scroll sizes; the same cases paint outside when the containment is switched off; a reply with style sheets, forms, popovers, dialogs, the page's ids, classes and `data-*`, focus and editing attributes, links in drawings and image maps changes nothing and keeps its words; animations aimed at a drawing of the page's move nothing; a reply's video gets no attribute that takes full screen or picture in picture from its controls, and goes full screen and stays there, as a video the page makes itself does; at a phone's width no reply box can be scrolled sideways, with widths and least widths set in style, wide drawings, videos and rules, unbroken strings, lines kept from wrapping, scroll boxes and content pushed past the edge, in a body and a footer, and what can come down to the box or wrap does; a wide drawing or video shrinks keeping its shape and ones that fit keep their size; a formula a little too wide is drawn smaller and shows whole, a far wider one at half size, one that fits is untouched; the markdown a session writes, drawings, media, formulas and coloured text, in a reply, a footer and a thinking fold, with the same boxes as with the containment off; long list numbers and formulas whole, nothing of them cut at the box's edge (their pixels against the same layout unclipped, where a line may sit one pixel higher or lower and be the same otherwise); a tool result still goes to the page's own card.

Not covered, and why: Firefox and Safari; the browser's own controls drawn for video and audio (their menus are the browser's), and a picture in picture window actually opening (checked only as not switched off on the element); a title tooltip, which the browser draws outside any box; what a reply draws inside its own box, which may look like anything; a font whose list digits are much wider than the usual ones.

### A sign-in proxy whose sign-in ends: `web/tests/test_signin.py` (browser, one test without), new (Thu Nov 26th 2026)

With a proxy in front that answers 401 once its sign-in has ended, `static/signin.js` loads the page again, once. A wrong answer is a dead page, a reload that repeats, typed text or an unsent message lost with the reload, or a signed-in page reloaded.

Kept (a headless Chromium against the real server with a stand-in proxy in front, else skipped; GitHub CI runs it): a refused send reloads once, and after the sign-in the page's address, the composer's draft, a field of the New session form and the unsent message with its file are back; a stream that stops asks, and an attached file stays; a refused upload asks; requests still refused after the reload never reload again, one a minute or more after a good answer does; a terminal frame that reads its token again, or comes up refused, reloads the page; 502, 403 and 503, one refused request with `api/config` answering, a terminal service that is down, and blocked storage reload nothing. Without a browser: both pages load the script before what asks the server, and no module of sala answers 401.

Not covered, and why: a real provider's sign-in; a real ttyd's reconnect; the installed app on Android and iPhone; the proxy example of `docs/web-proxy.md`, which needs the proxy's own binaries (run by hand once).

### Answering a waiting item in the chat: `web/tests/test_chat_answer.py`, `test_chat_answer_ui.py` (browser), new (Thu Nov 26th 2026)

`static/chatanswer.js` puts the board's answer frame in the strip's row of a waiting item and under the newest reply that names it. A wrong answer is an answer lost when the page repaints a frame, another page's message moving the owner's buttons, a usable link hidden behind a frame that never comes, a keyboard hiding what is typed about, a page without its files, or a sideways scroll on a phone.

Kept (`test_chat_answer.py`, no browser; the pure functions run in node): off, the served page names neither file; on, they stand on the layer's two include lines, before `app.js`; `app.js` and `chatlayer.js` each hand over in one place and no other file knows the module; the module names no board address, posts to a named origin only and sets no `sandbox`; every rule of the sheet is under the chat session's body class; which address is a board item's and where its frame is; what in a reply names an item; which messages are the board's, with the height held to its range.
Kept (`test_chat_answer_ui.py`, a headless Chromium against the real server and a stand-in frame page served from a second origin, else skipped; GitHub CI runs it): a row opens and closes by a tap, one at a time, its frame made once and kept, a row without a board address as before; strip repaints (order, new words, new and gone rows, both tabs, a language change) and a growing thread load no frame again and remove none; the newest reply holds the frame and the older one goes after the newer has spoken; messages of another source, kind, version, item or state, from the page's own window, from a frame the page did not make and from the frame's window at another origin change nothing; a reply's markup makes no frame, takes no card's look and covers no card; silence leaves the plain link and a late message restores the frame; sending, answered and closed in the strip and under the replies; one reload per changed question; the refresh and theme messages; the keyboard layout with the composer focused over a shorter touch screen and with a frame saying it is typed in, and none for a mouse; no sideways scroll at 1280, 390, 360 and 320 px with frames open; off, the rows are the plain ones; a second session has none of it, and coming back makes one frame; with a finger, under the bar of two tabs (390x844 and 1280x800), a plain row's title link, a card's title and its link to the board each have 44 px of their own, a plain row is no taller than before, and the list is cut 4 px below the selected tab's underline, with the keyboard up too, where the open title stays at the list's top; a running `!` command's live block stays under the cards, and neither it, a thread growing above it nor a reconnect moves or remakes a frame.

Not covered, and why: the board's real frame and its sign-in (the stand-in speaks the message shape only); a real phone's on-screen keyboard (the viewport is set by the test); two frames of one item sharing their state, which is the board's page's own; Firefox and Safari.

### A frame's height beside scrollbars that take room: `web/tests/test_chat_answer_ui.py` and `conftest.py` (browser) changed (Fri Nov 27th 2026)

A frame is as tall as its page says. With a scrollbar inside it, one that takes room narrows the page, whose words wrap taller; the taller frame drops the bar, and the card flips between two heights, the shorter one cutting off Send. A wrong answer is a card that flickers or stays short with a scrollbar, a page that jumps each time, or a page taller than 2000 px that cannot be scrolled.

Kept (a headless Chromium of its own with its scrollbars drawn, since the shared one hides them; a stand-in page that says its own height and wraps taller when narrowed; GitHub CI runs it): a frame stays at the page's full height with no scrollbar inside it, and for a second no message comes and the height is not set again; a page taller than 2000 px has a 2000 px frame with a scrollbar inside it.

Not covered, and why: the board's real page and typeface (traced by hand once with its frame page rendered from its code); the live page in a desktop Chrome; Firefox and Safari.

### The "On it" since time: thresholds, the minute refresh and the exact time: `web/tests/test_chat_onit.py` and `test_chat_onit_ui.py` (browser) changed (Fri Nov 27th 2026)

The since text on each "On it" row ("just now", "since N min ago", "since N hours ago", "since N days ago", in Korean with its unit) rounds down to whole units and no longer repeats the day count in a separate badge (`chat.onit.days` is gone). A wrong answer is a row that reads "since 1 hour ago" at 59 minutes, a count shown twice on one row, a list that closes or loses its scroll when the minute repaints, or the exact time missing on hover or a touch press, or a press on a touch that also follows the row's link.

Kept (`test_chat_onit.py`, no browser; the helpers run in node): the thresholds (under a minute is "just now", then whole minutes, hours under a day, then days, each rounded down), a row late past two days and red past five; the Korean wording with its unit and the count once; the minute refresh repaints each row in place, so the list keeps the same rows; a touch long-press shows the exact KST time and swallows the click, a mouse press does not.

Kept (`test_chat_onit_ui.py`, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it): the row's since text is exactly "since 3 days ago" (late, amber), "since 7 days ago" (red) and "since 1 hour ago"; a fresh row reads "just now" or "since 1 min ago"; each row's exact-time tip is the clock (the date on an older day) and the zone's label as the server names it (SALA_TZ, Asia/Dubai under the suite). The no-sideways-scroll check of the open list at 1280, 390, 360 and 320 px is the same file's existing test; it does not open the exact-time line, which is not covered at 320 px.

### The chat strip's second tab lists what was promised: `web/tests/test_chat_onit.py` new, `test_involved.py` removed, `test_chat_onit_ui.py` (browser) rewritten; the strip's other tests and `tests/motion.sh` follow (Thu Nov 26th 2026)

The second tab, "On it", lists the chat session's own `sala motion` lines (what it has promised to report back and has not reported yet) in place of the board items it was contact of or an observer on, the separate block under the tabs that showed those lines is gone, and a line no longer expires after a day. A wrong answer is a promise that drops off the list before it is kept, one whose clock starts again, another session's lines on the page, or a page that scrolls sideways under a long topic.

Kept (`tests/motion.sh`): adding a line already listed changes nothing and keeps the time it was first added; a line stays however old until `done` or `clear`; the cap of 8 lines of 120 characters and its refusals; the help's wording.

Kept (`test_chat_onit.py`, no browser; the row helpers run in node): `GET /api/chat` carries the configured chat session's lines as `motion`, oldest first with their first time, however old, and no `onIt`; a line taken off is gone at the next read; no request names the session; with no chat session none is served; a row is late past two days and red past five, never with no time; since when, in English and Korean; a row is the topic as text with no id, link, name or "new" tag. `test_chatpage.py` holds the reader: a month-old line is kept, the first 8, a long one cut, a time no clock says left out.

Kept (`test_chat_onit_ui.py`, a headless Chromium at 1280x800 and 390x844, the width rule also at 360 and 320, else skipped; GitHub CI runs it): the bar and its two tabs, the keyboard, the rows and their aging tones, a line taken off, the quiet 0 with "Nothing in progress right now", nothing drawn with both lists empty, the Korean wording, the lines drawn nowhere else in the strip, a second session's view unchanged with lines or without, markup as text, no sideways scroll with long unbroken text closed and on each tab, the 40vh box, the touch targets.

Changed: the one-line form of the pinned part is gone, so `test_chat_wait_pin_ui.py` presses the first tab and reads the chevron's state and title, `test_chat_boot_ui.py` holds one row above the thread (the kept-back switch) and the bar of two tabs in every case, `test_chat_layer_ui.py` (whose sheet hides that switch) reads the second list's rows where it read the removed block, `test_chat_session_view_ui.py`, `test_chat_retired_ui.py` and `test_chat_answer_ui.py` scope their counts to a list, and `test_chat_session_view.py` and `test_chat_group_words.py` follow the page's text (four `tl()` calls of `app.js` pass the group).

Not covered, and why: whether a session adds and takes off its lines (the help and the guide ask it to; nothing checks a promise made in words); a page of the previous build left open against the new server (it finds no `onIt` and draws `motion` in its block, by reading the old script; not run).

### Explainer text behind a (?): `web/tests/test_explainer_tooltips.py` (no browser) and `test_explainer_tooltips_ui.py` (browser) new; the chat strip's, the spend cards', the unrated card's and the Digest's tests follow (Fri Nov 27th 2026)

The notes under "Your move" and "On it", the form hints, the search page's thinking caveat, the usage notes, the unrated card's note, the estimate line's note and the Schedules sort tip open from a (?) and are no longer drawn inline (the list is in `web/README.md`). A wrong answer is an explaining sentence that is always on the page, a box that a mouse, a keyboard or a finger cannot open or shut, one cut off or wider than a phone, an Escape that also closes what is under the box, or a press on a (?) that ticks a choice or unfolds a fold.

Kept (`test_explainer_tooltips.py`, no browser): each moved text of `index.html` is a hidden `role="note"` box behind a button that names it, appears once and only there; no (?) is inside a `<label>`; the texts left inline are outside every box; the controller in `app.js` listens for hover, focus, press and an Escape taken before the page's own; the drawn texts come from `expHtml`/`expEl`; the box is hidden until opened and the (?) is 44 px for a finger. Kept (`test_explainer_tooltips_ui.py`, a headless Chromium): a resting mouse opens the box, the way into it keeps it, leaving shuts it, a press keeps it; a (?) picks no radio and unfolds nothing; the keyboard's focus opens it, Escape shuts it and leaves the form open with the focus on the (?), Enter opens it and Tab shuts it; a tap opens and shuts each box of both New session forms at 360 and 390 px, inside the window with no sideways scroll; the chat bar's (?) by mouse, keyboard and tap.

Changed: `test_chat_onit_ui.py` (browser) finds the (?) on both lists, each with its own note, and no note under either; `test_chat_wait_pin_ui.py` (browser) the same for the first list; `test_chat_session_view.py` and `test_chat_group_words.py` (no browser) follow the one box; `test_spend_cards.py` (browser) reads the estimate's note from its box and checks the line does not cut it off; `test_unrated_usage.py` and `test_usage_digest_ui.py` (browser) read the notes from their boxes.

Not covered, and why: a real phone and Safari (headless Chromium only); a box that is open while a card is drawn anew goes with the old card (not asserted); a press on each (?) of the usage, unrated and Schedules pages (one markup and one controller, held by the form and chat tests).

### The second tab's help line behind a (?): `web/tests/test_chat_onit_ui.py` (browser) +3 tests and changed ones, `test_chat_session_view.py` (no browser) +3 tests (Thu Nov 26th 2026)

The line that says what the "On it" list holds (`chat.onit.note`, now "What the assistant has said it will report back on in this chat. When it is done, the line moves to the {group} list.") is no longer drawn under the list: a (?) button in the bar shows it in a small box on a press. A wrong answer is a line that is always on the page, a box that sticks or cannot be shut, one wider than a phone that makes the page scroll sideways, or a button the keyboard and a screen reader cannot use.

A done line of `sala motion` (`sala motion done "<line>" [--link URL]`) stays until the owner acknowledges it: on the page by its confirm, or by a reply sent with its row's Reply button; no other message clears it, and no command does. `tests/motion.sh` (run on the test host) covers the done line: it is kept with its done time and link, a done line cannot be marked done again, an unsafe link (`javascript:`), an anchor that names no view and another site written as a path are refused with the forms that are taken and nothing marked, a page anchor is kept, a same-text `add` after done starts a new open line, `clear` takes the open lines off, leaves each done one with its time and link and says how many stayed (a list full of done lines stays full and the ninth line is still refused), the help says so, and `list` marks a done line. For a session that is not the chat session (another is set, or none) it covers that `done` takes the line off (nine add and done all go through), that done lines held from when it was the chat session are taken off by `done` (by number and by a text two lines hold) and by `clear`, that `list` says no page shows them, that the setting is read from the config file (what it assigns counting over a value the shell had) and a changed one counts at the next command, and that control characters, DEL and U+0080 to U+009F among them, are not kept in a line, a stored one being cleaned when it is marked done. `test_chat_motion_done.py` also holds that the CLI and sala-web name the same chat session for the same environment and config file, and that no line the CLI keeps holds a character a reply is refused for. `web/tests/test_chat_motion_done.py` (no browser; new) covers `MO.confirm` (the one line it is given, refused when not done, unknown, or confirmed twice), `chatpage.reply_pos` (the first reply at or after the done time, a backward scan that reads further back when needed; a reply found is kept while the transcript grows and nothing is read for it again; after a miss only the appended bytes are read, a line still being written once it grows; a transcript that shrank or was replaced is looked at afresh; a first reply out of reach never gives way to a later one; a failed read records nothing; what was found outlives the strip's own cache being emptied), the link rule of the CLI and of the page's reader (the same forms taken and refused by both, and every anchor taken is one `address.js` reads, under node when installed), and `POST /api/chat/motion/confirm` (403 cross-origin, 415, 400, 413, 409, 200 once). `web/tests/test_chat_reply_line.py` (no browser; new; the outbox routes against the made-up pane of `test_outbox_send.py`) covers the reply: typed with its line quoted in front and matched in the transcript by that text; the one done line named leaves (not another of the same text or the same time, not an open one) once the message is typed or held; a digit sent as a reply over a dialog is held, not pressed; a message without the reference removes nothing, whatever it quotes, also when it repeats an earlier message's `cid`; a bad reference, a slash or `!` command and a session that is not the chat's are refused with nothing kept, typed or removed; a send that fails removes nothing; a tmux failure does not refuse a reply: it is held, its line leaves, and it goes out when tmux answers again; a motion file that cannot be written leaves the line and takes the message; an edited reply still names its line and cannot become a command; and (under node when installed) the page words the message as the server does. `web/tests/test_chat_mine_ui.py` (browser; new; GitHub CI runs it), against the app's own `api/chat`, confirm and outbox routes at 1280x800 and 390x844: the done rows follow the moves and the tab counts both, each with its text, "Done", its result, its reply button and its confirm button; a reply button puts the line over the composer and the reference can be taken away; a message sent without it, one the server refuses and a command remove nothing; a reply that is sent takes its row off; the jump lights the reply; a confirm takes the line out of the file and its row off the list; a refused confirm (a 409 put in by the test) shows the failure line with the row kept, and the next one that works removes both; with a touch screen at 390, 360, 320 and 1280 px the reply and the confirm button are drawn small (the card's size) and the result, the reply and the confirm button each answer a finger 21 px above and below their middle (an invisible 44 px box), no two targets of the list cross and each of them answers in its middle and at the middle of each edge; with a mouse they keep their small size. It also holds that a double press on confirm posts once and says nothing, that the reference over the composer goes (from the browser's storage too) when its line is confirmed here or elsewhere or the chat session is set to another, and that one Edit gave back from a kept reply stays. The same file holds what the bar's one (?) says, at both sizes: both notes on lines of their own, the moves' first, for a first list with moves and done lines (and in Korean after a language change, the box staying open); the done lines' note alone with only those; the moves' note with only moves and for an open first list with nothing in it; the second list's own note on the second tab; a read that changes which notes are due shuts the box and any other leaves it open. `test_chat_session_view.py` (no browser) holds how the notes are picked.

`web/tests/test_chat_answer_ui.py` (browser, +1 test at two sizes) holds that with moves to answer in the first list the done rows are drawn after every move, also after a read that re-orders the moves.

Kept (`test_chat_session_view.py`, no browser): the English line and the Korean one in code points (the Korean file stays escapes), the label in both languages; the second list's markup holds no footnote, the (?) is a button that starts hidden with `aria-expanded` and `aria-controls`, named from i18n, in the bar and not among the tabs, the box starts hidden, toggles on a press, shuts on a press elsewhere and on Escape, and goes with its list; the style sheet's box wraps (no `nowrap`), is capped at 320 px and the bar's width less 24 px, and has no sideways scroll.

Kept (`test_chat_onit_ui.py`, same browser, widths and skip as above; GitHub CI runs it): nothing of the line on the page on its own, closed or on either tab; the (?) only on the second tab, a button with the label and the state; a press shows exactly the line under the bar and a second press shuts it; a press on a row, the thread, the page, the line itself and Escape (after the keyboard's Enter) shut it, with the focus staying on the button; a read leaves it shown; the other tab, the chevron and a press on the open tab shut it and take the (?) away, and it does not come back open; in English and Korean at 1280, 390, 360 and 320 px with long unbroken text the box is inside the window, no wider than 320 px or the bar less 24 px, its text not scrolling, the page, the body and the pane not scrolling sideways; 44 px for the (?) on a touch screen. Changed: the tests that read the footnote under the second list now read that no footnote is there; the width test counts the (?) among the bar's parts, which do not overlap.

Not covered, and why: a real phone's tap and its page zoom (the width is set by the test; a tap is a click event); a screen reader's reading of the box (the roles and states are checked, not the speech); where the box sits with the on-screen keyboard open (not run).

### `tests/trimreport.sh`: +42 checks (74 → 116), none retired: the report reads the queue's times and hands its triggers on (Thu Nov 26th 2026)

The weekly report could not act: its times came from the committed timings files, which are rebuilt by hand, and a `TRIGGER` line
ended in the journal. `--fresh-timings` and the thresholds file's `on_trigger` command change that. A wrong answer is a report that
passes old numbers off as new ones, a job that writes into the checkout it runs on, a run that gets no numbers and still records a
week, or a trigger that is lost because the command that should take it failed.

Fakes only, in the same temporary folder: a stand-in `gh` first on `PATH` that serves made-up queue logs and records its calls, and
a stand-in command that keeps what it reads and exits as told. Covered (15): the median over the runs laid over the committed number, a
suite in no log keeping its committed one, the slowest list and the source line, the runs kept in the record, nothing changed or added
in the checkout (neither timings file, no `__pycache__`), the repository from `gh` or from `--github`, no `gh` call without the flag;
every way of getting no numbers (the list or the repository call failing, too few suites in a log, no web time where there are web
tests, no `gh`) exiting 1 with no report and the record untouched, a checkout with no web tests needing no web time, an unreadable
committed file. Covered (27): the command run once with its arguments, the fields it reads, its output after the report and under
`--json`, not run under `--dry-run` or with no trigger; a failing or missing command exiting 3 with the report printed and the record
kept, the trigger owed to every later run until a command takes it (also past a config with no command, merged with a new one, the
newer numbers winning), damaged owed entries dropped; a leading `~`, the `[salamander]` table winning, each bad value exiting 2, and a
command that does not end in time stopped.

Not covered, and why: the real `gh` and real logs (no network in the suites; the log reading itself is `update_timings.py`'s, checked
by `tests/deal.sh` on the same shapes); the unit file's command line under systemd; what a command that takes the triggers does with
them (it is not in this repository).

### A recycle's held-pane wait: a subagent is live only while it works, a pause that did not take is tried again, the bullet's age and the pause time stay true: `tests/pause.sh` +30, 1 changed; `tests/holdmatch.sh` +31; `tests/fake-claude.c` (Thu Nov 26th 2026)

A subagent that stopped without writing "finished" (a crash, an interrupt) held a pane for hours, a pause whose Escape did not take cleared the pause clock so the next pass started 15 min over, and the posted bullet of a held pane repeated the age of the first post. A subagent now counts as live when its meta is unfinished, its transcript was written since this claude started and within `SALA_SUBAGENT_STALE`, and it wrote within `SALA_SUBAGENT_QUIET` (30 min) or a process under the pane was started by it. A pause that does not take keeps its clock, records the failed try (`pause/<uuid>.failed`) and is tried again after `SALA_PAUSE_RETRY` s (120), after `SALA_PAUSE_TRIES` failed tries every `SALA_PAUSE_AFTER` s; nothing is given up. A held-pane bullet is made again from the pane for every post, takes its age from the longer of the registry's and the pause clock's, and says when the pause comes.

Covered, in `tests/holdmatch.sh`: a subagent quiet for 45 min with no process under the pane is not live; with `SALA_SUBAGENT_QUIET=7200` it is; with a process started by it (a stubbed `holders_run`, as `lib/holders.py` prints it) it is, labelled "under 60 min"; a process started by another subagent, or by none, does not make it live; a subagent that wrote 4 min ago is live with no process lookup.

Covered, in `tests/holdmatch.sh` (the end signs): a subagent that wrote just now is live with no end sign; the session's transcript holding a `completed`, `killed` or `failed` notice for it ends it though it wrote seconds ago and its meta has no `finished`; a notice for another subagent, or a status that is not final, does not; a transcript whose last line is an assistant entry with `end_turn` is not live and one whose last entry calls a tool is; the quiet backstop still ends a subagent with no sign after 45 min; a killed subagent with a process of its own under the pane is still not live.

Covered, in `tests/pause.sh`: a pane whose Escape is taken and whose turn goes on (the fake claude's new `FAKE_ESC_IDLE=stay`) is not paused and the line says when the pause is tried again and which try failed; the clock is not cleared (its age is kept), the failed try is recorded with its time and count; the pause is not due and the retry worker's sleep counts the retry wait; a pass inside the wait sends no second Escape; after the wait one more Escape and "failed try 2"; the gap is `SALA_PAUSE_RETRY` before `SALA_PAUSE_TRIES` failed tries and `SALA_PAUSE_AFTER` from then on; a refreshed clock keeps the record, a clock that starts over (held pane last seen over `SALA_PAUSE_GAP` ago) and a pane found free drop it; watch's deferred list tries the same pane again after the retry wait (a back-dated `.failed` and `.tried`), not after 10 min, and not at the next tick; the held-pane bullet says "(sala pauses it at 15 min held)", "(past the 15 min pause point, sala is retrying the pause)" once the clock is past it, and nothing of a pause when the scope or `SALA_PAUSE_AFTER=off` rules the pane out; its age is the pause clock's (40 min) when longer than the registry's; `hold_bullet_fresh` makes a stored "33 min" bullet again with the live age, passes a bullet that is no held-pane bullet, and keeps the stored bullet when the pane cannot be read; the follow-up post of a set (`_set_pending_bullets`) carries the live bullet; six held panes with or without an age or a pause note are still grouped into one line.

Changed: `tests/pause.sh` (the failed-Escape section, which used to assert that the clock restarted; the set `SALA_PAUSE_RETRY=10`, `SALA_PAUSE_TRIES=2`), `tests/fake-claude.c` (`FAKE_ESC_IDLE=stay`), `tests/help-snapshot.txt` (the pause line of `sala --help`).

Not covered, and why: a real Claude subagent's transcript timing (the rule is checked against files written as the CLI writes them; whether a real subagent stays silent for 30 min is not staged); stopping a live subagent on a failed pause (sala has no stop other than the exit dialog's "Exit and stop tasks", which the pause already uses once the turn has ended, so a pane that keeps a turn after the Escape is tried again and never cut); the post's wording as Slack shows it.

### The Usage report on a phone never scrolls the page sideways: `web/tests/test_usage_ui.py` (browser) changed, one test new (Thu Nov 26th 2026)

The Report's grid had an `auto` column, so one item wider than the panel stretched the column and the page scrolled sideways: the opened price table on a phone, and the group control while the page typeface (it comes from outside; the machine's own is wider) had not drawn it. The column is now held to the panel and both scroll inside themselves (`static/usage.css`). The layout test also failed in CI now and then, measuring before that typeface had arrived: it now waits with the browser fixture's `settle` (fonts loaded, the panel still) where it polled up to 8 s for the panel to fit.

Kept (`test_usage_ui.py`, a headless Chromium, else skipped; GitHub CI runs it): at 390x844 with touch, the week and group controls made wider than the screen by letter spacing (a stand-in, so the machine's fonts do not decide) and the price table opened: each holds more than the screen is wide, each stays within it and scrolls inside itself, and the page does not scroll sideways.

Not covered, and why: the Explorer's and the Digest's own columns, which this change leaves as they were; a typeface that never arrives (the tabs, drawn in the machine's own, may then not fit their bar: the layout test fails there and says no face had loaded); a real phone's browser (touch is emulated).

### Shorter output of `sala op --help`, `ci-runs --text`, the bare `sala lane` table and `install.sh`: `tests/cipoll.sh`, `tests/sleeping.sh`, `tests/deploy.sh`, `tests/neutral-install.sh`, `tests/help-snapshot.txt` changed, 3 checks new (Thu Nov 26th 2026)

Four printouts said the same thing more than once, and a session pays for every byte it reads. `tests/cipoll.sh` now checks that `--text` puts the run url prefix once in the header and drops the url column, and that a file whose urls are not that prefix plus the id keeps the column on every row (so nothing is lost); `tests/sleeping.sh` that a sleeping row says just `sleeping` and the sentence is under the table once; `tests/deploy.sh` that a null byte in a tracked file's first line gives no warning and that the deploy passes `SALA_RELEASE_RUN` on; `tests/neutral-install.sh` that `install.sh` under `SALA_RELEASE_RUN=1` leaves out the tmux, Claude Code and systemd hints and a run by hand still prints them. Not covered: the wording of the `op --help` reason paragraph beyond the help snapshot.

### The chat strip's second tab lists what was promised: `web/tests/test_chat_onit.py` new, `test_involved.py` removed, `test_chat_onit_ui.py` (browser) rewritten; the strip's other tests and `tests/motion.sh` follow (Thu Nov 26th 2026)

The second tab, "On it", lists the chat session's own `sala motion` lines (what it has promised to report back and has not reported yet) in place of the board items it was contact of or an observer on, the separate block under the tabs that showed those lines is gone, and a line no longer expires after a day. A wrong answer is a promise that drops off the list before it is kept, one whose clock starts again, another session's lines on the page, or a page that scrolls sideways under a long topic.

Kept (`tests/motion.sh`): adding a line already listed changes nothing and keeps the time it was first added; a line stays however old until `done` or `clear`; the cap of 8 lines of 120 characters and its refusals; the help's wording.

Kept (`test_chat_onit.py`, no browser; the row helpers run in node): `GET /api/chat` carries the configured chat session's lines as `motion`, oldest first with their first time, however old, and no `onIt`; a line taken off is gone at the next read; no request names the session; with no chat session none is served; a row is late past two days and red past five, never with no time; since when, in English and Korean; a row is the topic as text with no id, link, name or "new" tag. `test_chatpage.py` holds the reader: a month-old line is kept, the first 8, a long one cut, a time no clock says left out.

Kept (`test_chat_onit_ui.py`, a headless Chromium at 1280x800 and 390x844, the width rule also at 360 and 320, else skipped; GitHub CI runs it): the bar and its two tabs, the keyboard, the rows and their aging tones, a line taken off, the quiet 0 with "Nothing in progress right now", nothing drawn with both lists empty, the Korean wording, the lines drawn nowhere else in the strip, a second session's view unchanged with lines or without, markup as text, no sideways scroll with long unbroken text closed and on each tab, the 40vh box, the touch targets.

Changed: the one-line form of the pinned part is gone, so `test_chat_wait_pin_ui.py` presses the first tab and reads the chevron's state and title, `test_chat_boot_ui.py` holds one row above the thread (the kept-back switch) and the bar of two tabs in every case, `test_chat_layer_ui.py` (whose sheet hides that switch) reads the second list's rows where it read the removed block, `test_chat_session_view_ui.py`, `test_chat_retired_ui.py` and `test_chat_answer_ui.py` scope their counts to a list, and `test_chat_session_view.py` and `test_chat_group_words.py` follow the page's text (four `tl()` calls of `app.js` pass the group).

Not covered, and why: whether a session adds and takes off its lines (the help and the guide ask it to; nothing checks a promise made in words); a page of the previous build left open against the new server (it finds no `onIt` and draws `motion` in its block, by reading the old script; not run).

### A notice every live session has had or skipped is dropped after a day: `tests/notice.sh` (Fri Nov 27th 2026)

About a hundred notices piled up because a notice left only when it expired, although nearly all had nothing still due. Pruning now also drops a notice that is at least a day old and that no live session is still due for; one that is younger, or still due for a live session, stays until `--until` (default 7 days). `notices.seq` is never pruned.

Covered, in `tests/notice.sh`: an old notice with nothing due is pruned; a young one with nothing due stays; an old one still due for a live session stays; an old, due notice past its `--until` is pruned; `list` shows the ones that stayed; the next id after a prune is not a reused one.

Changed: `lib/notice.py`, `lib/notice.sh`, `bin/salamander`, `docs/notices-and-hooks.md`, `tests/help-snapshot.txt`, `tests/notice.sh`.

Not covered, and why: a session that comes live late (the grace is the one-day constant, exercised through the young case).

### The back agents' catch-up respects the home lane's figure and a lane someone set: `tests/backlane.sh` +5 (Fri Nov 27th 2026)

The catch-up queued a back agent off Ultra one minute after a lane move to Ultra that the owner had ordered, with Ultra's "This week" figure at 0%. It now reads the home lane's current figure before queuing and moves nobody while it is under `SALA_BACK_LANE_THRESHOLD` (or unreadable), and it skips a name that has a `set` line in `lanes.log` after the rule's `moved_at` whose operation was not sala-watch's.

Covered, in `tests/backlane.sh` (fakes only, in the suite's locked and removed temp folder): with a straggler at home and the figure at 0% the pass queues nothing, and queues it again once the figure is back over the threshold; a straggler with a `set` line from a shell or from a queued operation `from` another session after `moved_at` is skipped while one set by an operation `from sala-watch` and one set before `moved_at` still go.

Not covered, and why: the real `sala op lane` writing the `set` line (the fake only records the move; the line is written into `lanes.log` by the test in the form `lane_log` writes it).

### Page addresses without "#": `web/tests/test_addresses.py`, `test_addresses_ui.py` (browser), new (Fri Nov 27th 2026)

Each view of the page has a path of its own (`web/README.md`, *Addresses*), and an address of before (`/#s=<name>`) is rewritten to it in the browser. A wrong answer is a reload or a shared link that opens a 404 or another view, a view served with fewer checks than `/`, a page whose scripts and API calls resolve under the view's folder or outside a proxy's path prefix, a saved link that stops working, or a Back that skips or repeats a view.

Kept (`test_addresses.py`, no browser; the address script runs in node): every view's path answers as `/` does (the same page and headers apart from `<base>`, the same methods, the same `?arg=` redirect with its query whole, the same record of the visit); the base leads back to the root under a path prefix; paths that are no view are a 404, `/s/` included; `/chat` and `/sessions` redirect relatively to a view's path; the help link and every other page link in the served page are paths the server answers; each view form and its path turn into each other at the host's root and under a prefix, and a link of before is rewritten at the load with the history state kept.

Kept (`test_addresses_ui.py`, a headless Chromium, else skipped; GitHub CI runs it): a reload on `/s/<name>` at both widths shows the session with nothing asked for under the view's folder; links of before for a session, the Overview, a tab, the New session page, a lane and a search open the view at its path in place; Back and Forward walk the paths before and after a reload; under a path prefix nothing is asked for outside it.

Changed with it: the web tests that read the old addresses (they read the view through `SalaAddress.here()`, and links and `/chat`'s `Location` are the paths), and `test_signin.py` (the proxy sends the browser back to the page asked for; the script no longer notes and restores the part after `#`).

Not covered, and why: a real proxy's sign-in return to a path with a query; a session named `.` or `..`, whose path a browser collapses.

### A back agent starts in the background brief's folder on every wake and relaunch (Sat Nov 28th 2026)

What broke: a session started as a front agent and tagged back woke in its old folder and so loaded the front rules; only `wake --cwd` moved it.

Kept (`tests/sleepverbs.sh`, private tmux server, the compiled fake claude, which runs in whatever folder the typed line puts it in): with
`SALA_BACK_CWD` set, a session with no role, a front agent, the role word back with no project and a side session wake in their own folder, as
does a back agent with the setting unset or naming no directory; a session tagged back wakes on the same conversation in that directory (a
leading `~` included) and its pane-map row records it; `--cwd` wins; the same for a forced relaunch of a running claude, the self-worker,
`restore` and a wake whose tmux session is gone; the dry runs name the folder and change nothing. `tests/sessions-spawn.sh`: `unpark` of a
back agent. `tests/holdmatch.sh`: a running subagent of a conversation resumed from another folder is still found where the transcript is.

Not staged: the CLI's own trust question for a folder it has not seen (`SALA_BACK_CWD` is where back agents are spawned).

### The card of a question with previews or with a Next row: `web/tests/test_question_card.py`, `test_question_card_ui.py` (browser), `test_chat_layer.py`, `test_chat_layer_ui.py` (browser) changed (Fri Nov 27th 2026)

The path guarded: a key the card sends can approve a permission request nobody saw. A dialog read as a question with previews gets Enter after the option's number, and a permission dialog's number already chooses, so an identical request that followed at once would take the Enter.

Covered (`test_question_card.py`, no browser, made-up screens against a simulated pane): a preview is read only from the question's footer with `n to add notes` and the box's two borders, so runs of spaces, half a frame or a box drawn in a permission dialog are none and the labels stay whole; a permission dialog gets exactly one key, also when an identical one follows with the focus on the number; a preview question gets the number and then Enter only while the same question shows the focus there; no preview line is read as an option (numbered rows and a `Submit` in the box, wrapped and wide labels, a narrow box, a wrapped footer); a question of several answers that is not the last walks to its `Next` row and presses Enter, and stops with no Enter when the row cannot be reached.

Covered (the browser files, a stubbed card route; GitHub CI runs them): the Send button of a question that is not the last and the hint above it say Next, not Send, in English and in Korean (and Send, not Next, on the last question); in the chat session's own layer the thread draws no second copy of the question that is not the last, and its tap posts the picks. A question with previews has no line on how to answer beside the card that answers it, and has the line beside a card not read as that layout, or none.

Not covered, and why: a real pane with a preview or a `Next` row drawn (the screens are made up from the layout the CLI 2.1.332 binary draws).

### The recycle's pause sends its Escape only to a pane whose own turn is running: `tests/pause.sh` +24, `tests/fake-claude.c` (Sat Nov 28th 2026)

The registry row reads `busy` while only a background subagent runs, after the turn that started it ended. The pause took that for a running turn: it sent an Escape that did nothing, left the session an `[escape]` note saying the turn was still running (which started a turn of its own), and did so again at every retry. An Escape now goes only to a pane whose "esc to interrupt" hint shows below the input box, or whose mod names the main loop (`pane_turn_running`). A pane without either is waited for.

Covered, in `tests/pause.sh`: the hint below the box, with attributes and cut short; a footer without it, the words above the box, the words in the agent list's rows and a screen with no box are no hint; the mod stubbed (the main loop alone and beside a subagent count, a subagent alone whatever its description says, a background refusal, an idle answer and no mod do not); a busy pane with no hint gets no Escape, no note and no `/exit`, keeps its clock, records the failed try, stays so at the retry, and is relaunched with no Escape once its row reads idle; a pane whose Escape ends the turn while the row stays busy (`FAKE_ESC_IDLE=turn`) gets that one Escape only, its note says the turn ended, and the retry sends nothing more.

Changed: `tests/pause.sh` (the fake panes show the hint under the composer, `FAKE_FOOTER`), `tests/fake-claude.c` (`FAKE_FOOTER`, `FAKE_ESC_IDLE=turn`).

Not covered, and why: a real CLI in the suite (the footer and the registry row were measured by hand on 2.1.332, private socket, main turn and background subagent); a foreground subagent; the one Escape a lane switch sends to a pane held by a monthly usage cap (`pane_cut_turn`, unchanged).
### A session told to wait for a relaunch is told when the wait ends without one; "relaunched" needs the old process gone: `tests/holdend.sh` new; `tests/drain.sh`, `tests/holders.sh`, `tests/busyhooks.sh` follow the wording (Sat Nov 28th 2026)

The paths guarded: a claude started by the pane's claude, with a lower pid, was taken for the pane's, so a pane on the deferred list was dropped as "relaunched meanwhile" while its process still ran; and a session that was told its new background work is refused heard nothing when the wait ended without a relaunch.

Covered: real processes named claude: one under another, in both orders (the outer one is the pane's, also when the inner one comes first in pid order, simulated by the order of the pid list); the one nearer the pane's process over a deeper one that started first; two at the same depth, the one that started first; a relaunch only once the old pid is gone, on watch's deferred list and in the retry worker; the record of who was told, from both hooks; one note, delivered once to that process, with the deferred or the ended wording; none for a session not told, one relaunched, one whose process is gone, or while another sala process holds the flag; the pause's markers; watch's drops (no-relaunch, 8 days, already current) and a try that does not go through; a dead owner's flag; a sweep that leaves the pane; a newer recycle taking over (silent); a retry worker's window running out and its successful relaunch (silent).

Not covered, and why: the retry worker's other verdicts (sleeping, listed in `SALA_NO_RELAUNCH`, closed one short) and the invoking pane's failed relaunch call the same function and are not staged one by one; a reboot's halt and dry run call the same function and are not run: the reboot drain reads the panes without their conversation ids, so it raises no flag today (not changed here); a sweep process killed between taking a flag down and its verdict leaves a told session without a note; macOS (no `/proc`) takes the `ps` branch, which no suite runs here.

### A relaunch writes a folder only when `--cwd` names it, or a back agent's role does: `tests/ledger-recycle.sh`, `tests/sleepverbs.sh` (Sat Nov 28th 2026)

The paths guarded: a session moved to another folder kept the old folder in its row, so a later restore brought it back there; and a relaunch that takes the folder from the pane would write over a good row after a reboot, where tmux restore creates the pane in `$HOME` (the saved folder is gone) or in a worktree that is removed later.

Covered, in `ledger-recycle` (`revive`): a plain revive of a pane recreated in `$HOME` and of one recreated in a worktree leaves the row, and after the worktree is removed `restore` starts in the row's folder; a claude moved by hand and relaunched with no `--cwd` writes no folder and no ledger line; `--cwd` on a live claude (`--force`), a pane at a shell and a gone tmux session relaunches in that folder (a name with spaces, quotes, a backslash, `$`, `;` and `&`) and writes it, and a later restore starts there; the dry run shows old and new and changes nothing; a resume that fails writes nothing; under a freeze the write is deferred and applied at the unfreeze, the last one winning; the refusals: no `--only`, two names, a relative, missing or unreadable folder (the last skipped for a user who reads a mode-000 folder), `--cwd` given twice or with no value, a file, a control character, `--self`, a name with no row.

Covered, in `sleepverbs` (`wake`, the guard, the queue): a wake without `--cwd` of a pane recreated in either way leaves the row; `wake --cwd` resumes in the folder and writes it, also with the tmux session gone; a session that is awake, a marked sleeper whose claude runs and a failed resume write nothing and say so; a live current claude without `--force` is not relaunched; a raw `--cwd` from a Claude session is refused, also with a recycle or retry worker's environment; the queue refuses `--cwd` on a reason (`--item`, `--why`, `--auto`) and every bad shape, queues it with the owner's words as one argument a line, the runner refuses a marker without words and a folder removed since the queueing, runs a wake and a revive to a written row, and the done-check and the helper's brief carry the folder.

Not covered, and why: the real CLI (the fake reports the folder it was started in); a resume that stops at the new folder's trust dialog counts as up, as for every resume, and is not staged; a session with several panes and two conversations; fish and zsh reading the quoted folder.

### A hold lasts SALA_HOLD_MAX (30 min) at most: `tests/holdend.sh` extended; `tests/busyhooks.sh`, `tests/holders.sh` follow the wording (Sat Nov 28th 2026)

The paths guarded: a relaunch that waits for hours refuses its session new background work for all of them; watch raising the waiting flag again puts the refusal back; and a pause cuts work the session started after it was told it may.

Covered: the setting in `sala config`; the refusal and the waiting line naming the limit within it; past it the pre-tool hook letting the call through and watch lifting the hold at a tick (a pane in `SALA_NO_PAUSE` too), with one deferred note and one drain log line, the flag left up; watch raising the flag again with a line that refuses nothing (the PostToolUse hook's first line past the cap too), and a retell within the cap holding as before; a newer set starting a new clock, an older one not touching it; a flag raised before the clock was kept; a dead owner's flag ending with the ended wording; no lift while a process is relaunching the pane, and one once it is gone; `SALA_HOLD_MAX=0` and a short value; a reboot's flag not capped; past the cap no Escape (the dry run's line, a revive pass, watch's deferred list) and no pause predicted in a held pane's post line, the pause's clock and held inbox let go by revive and by the hook's lift; a newer relaunch pausing as before.

Also covered, the clock's own life: it goes with a worker's relaunch and with a hold that ended or was dropped (a hold that ended normally gets its own note and never the cap's), with a retry worker whose pane vanished, with a dead owner, a newer recycle that left the pane out, a deferred row that vanished, a closed set and another boot; it stays for a pane on the deferred list and for an open set; a newer relaunch (a newer set, or one with no set id) is held whatever an older clock says, and an older cap note not yet handed over is retired undelivered.

Also covered, the edges: under a reboot (its flag, its pane map freeze, its marker) nothing is lifted and watch raises no flag again, a freeze whose owner is gone holding nothing back; a reboot that ends without rebooting keeps the recycle's clock; a lift clears an earlier `sala ready` and keeps a later one; the cap is asked again under the lock (a newer set raised in between is simulated) and a raised flag starts its clock under it; a huge `SALA_HOLD_MAX` is bounded and 90 s is said as 90 s; past the cap with a relaunch running, the first line and watch's say refused; the self-worker's and the sweep's relaunch show the running mark while they run and leave no clock; `pause_try`, run alone, sends no Escape when the cap passes before its gate; `SALA_PAUSE_AFTER` at or past the cap predicts no pause.

Not covered, and why: the lift's lock against a relaunch starting in the same instant is not raced; a real reboot or a systemd shutdown is not run; a server-mode inbox release detached from the hook is not run (the suite uses hold files); a box without `flock` (macOS) is not run.

### The quote button is an accent chip with a quote mark and the word: `web/tests/test_chat_quote_ui.py` +3 (browser) (Sat Nov 28th 2026)

The button (desktop) and the chip (touch) at the end of a selection in a reply were a small grey chip. They are now filled with the page's accent colour (`--accent`, text `--accent-text`) with a quote-mark icon and the word, so they read on the light and the dark theme. Covered, on a desktop and on phones (390 and 360 px wide): the face's background is the page's `--accent` and differs from its text colour, it holds the icon and the word "Quote", keeps the accessible label, the word is not cut off, and a tap still puts `> Alpha line one is here.` into the composer. Placement, selection and the quote's format are unchanged and keep their existing cases. Not covered, and why: the contrast of the two themes is not measured (the colour pair is the page's own, used for its other filled controls); the suite runs in GitHub CI only.

### A front agent is one by its role or by SALA_CHAT_SESSION, never by its name alone: `tests/sleepverbs.sh` +6, `tests/sleepasked.sh` +3, `tests/op.sh` +12, `tests/briefing/sdk.sh` +7 (Sat Nov 28th 2026)

Sleep by name: a back agent and a session with no role named `*-main` may sleep; one with role front and the session `SALA_CHAT_SESSION` names may not. The reply for a gone
pane, with `[for <owner>]` first: with the setting set it goes to a live `<name>-main` whose role is front, else (no such session, not live,
role back or unknown) to nobody, a live setting's session included; unset, to `<name>-main` unless that session's role is back. A from that
is no session (`sala-watch`, `sala-web`, a plain shell) tells nobody, and sala's own Shell session, a tmux session with no claude, ends in
the failure line. The release
watcher's relay: the `[for <owner>]` line by role, else the setting, and with it unset and no role, by the `*-main` name. A `*-main` front agent in `tests/sleepverbs.sh`
is now tagged with its role.

### `tests/plugin-reload.sh` new; `mod/tests/register.test.ts` +5 (Sat Nov 28th 2026)

The path guarded: the watch asks running background agents to run `/reload-plugins` after a plugin's update (`lib/plugin-reload.sh`, the sala mod's `reload` request). A wrong choice reloads a pane somebody is reading, or one in the middle of a relaunch; a wrong reading of the answer repeats the request for ever, or calls a pane current that still runs the old hooks.

Held (`tests/plugin-reload.sh`: fake claude panes on a private tmux server, a fake mod with one socket per pane, an isolated HOME and a second config directory): off by default, with nothing asked or written; `--dry-run` says what each session would get and that every other pane is left alone, and writes nothing; only a registry row with role `back` and no side session is asked (a front agent, a side session, a pane with no mod and an sdk-lane pane are not); a background agent that is the Remote Control session or a served session, is paused, has a waiting flag (under the registry row's conversation or the pane map's), is on the deferred list or an open relaunch set, is named by a queued, running or waiting operation, sleeps or is in `SALA_NO_RELAUNCH` is skipped with the reason, while a closed set and a done operation hold nobody; the pass stands aside on another tmux server and while the pane map is frozen; a version installed before the pane's claude started asks nobody, also when recorded again; staleness is read from the pane's own config directory and another plugin's update does not count; no plugin named asks nobody and is logged once; the per-pass cap; a confirmed reload makes the pane current until the next version, and the same version recorded again asks nobody; three requests with no confirmed reload, answered or not, end the requests for that version, a newer version starts again, and no request carries `--force`; an unconfirmed request is repeated only after 30 minutes; a mod without the request is asked once, also after a newer version, and said once; idle wrap-up decides the same before and after a requested reload moved the registry's idle stamp (in its window, and past the maximum age), and a turn that ends afterwards starts a new idle stretch; `--only` asks one background agent with the setting off, honors the exclusions and exits 0, 1 or 4 by what happened; a wrong argument exits 2; both settings are read from the config file; the watch's own pass asks only with the setting on; nothing is typed into a pane; a dead process's state row is dropped.

Held (`mod/tests/register.test.ts`): the request is answered before the command resolves; the command is `reload-plugins` with no argument and the draft is untouched; only an answer that starts `Reloaded:` is written as ok; another answer, no answer text and a rejected command are written as not ok; the mark of a running reload is there while the command runs and gone after; a copy of the mod loaded by that very reload writes the answer at its session start.

Not covered by a suite: a real Claude Code. By hand on 2.1.332, in an interactive pane of a private tmux server with an isolated HOME and the mod from this tree: the request ran `/reload-plugins`, the answer began `Reloaded:`, an unsent draft stayed, and after the mod's own file was changed on disk the new copy wrote the answer. A pane with Remote Control connected is untried: the trial in `docs/sala-guide.md`, before the setting is turned on. No case of its own: a mod copy loaded for another reason while a request waits (it writes the reload as ran), an interrupted turn after a request (idle wrap-up dates it from the turn before), and the wrap-up's `/clear` step in a pane a reload was asked of.

### A session that moved lanes is told with its next turn: `tests/sessions.sh`, `tests/lanes-revive.sh` (Sat Nov 28th 2026)

The paths guarded: a subagent started on one lane and resumed on another runs on an older model, so the moved session has to hear it before it can resume one, without a turn started for it.

Covered, in `sessions` (`hook session-start`, `prompt` and `stop` under a stand-in claude that has a registry row and a lane's variables): a first start and a same-lane resume say nothing; a resume on another lane prints one SessionStart context line naming both lanes and says it again until a turn has run; the prompt hook and the stop hook each move the record, another conversation's prompt does not; two moves with no turn name the lane last run on and the lane now; a move back says nothing; a move made a second time is said in another text (the line carries its time); a compact start says the waiting line again, in a new text, and leaves it waiting, and says nothing when none waits; a move to the bedrock lane is told the same way, at the resume and at a compact before the turn; a headless `claude -p` and an unreadable lane tell nobody and record no lane; a session id that is no id moves no file; a lane label with a quote and a backslash stays valid JSON.

Covered, in `lanes-revive` (`revive`): a move writes the lane the pane left before closing its claude (the sweep and the self-worker), a dry run writes none, an existing record is left, a resume that dies keeps it, no note is stored or pushed, and a process whose lane cannot be read leaves no record.

Not covered, and why: the real CLI (the fake claude runs no hooks, and does not drop a repeated context line). Measured by hand on 2.1.332 with an isolated home, a private tmux socket and a local stand-in for the model API:

- While the change was built: a SessionStart hook's context adds no request on an idle resume; it is in the first request of a typed prompt, a prompt on the command line, a pushed message and a headless SDK-style resume, also with the hook 8 s slow; it stays for a later background-task turn; a resume closed with no turn keeps none of it.
- In the review, with the line carrying no time: a line the conversation already holds is not added again; the line survives an Esc interrupt before output, an auto-compaction on the first prompt after a move, and a blocked prompt followed by another in the same process.
- With the time in the line, the record set by hand to stand for the previous lane: a first move, the same move made again, and a resume closed with no turn and resumed again each put a new line in the next typed turn's request. So did `/compact` as the first action after a resume, in the longer conversations measured, though the hook then said nothing at a compact start: typed (a first move, a repeated one, and a first move closed right after the compaction and resumed again), and sent as the first input of an SDK-style stream run (a first move and a repeated one). With the line carrying no time, the repeated move was dropped, with the `/compact` and without it; a first move followed by `/compact` was not.
- In the second review, with one earlier turn: a typed `/compact` as the first action after the move sent the line only inside the compaction request, and neither following turn held it (two runs), while the record moved at the next turn; with two and three earlier turns it was kept. A compact start now says the waiting line again, with its own time. Not yet measured with the real CLI at this change: a one-turn and a longer conversation, each with `/compact` first, are the runs to make.

### Every link in a message opens in a new tab: `web/tests/test_message_links_new_tab_ui.py` (browser, new, 2 cases); `test_chat_link_cards.py`, `test_chat_link_cards_ui.py`, `test_back_button.py` and `test_md_rules.py` changed (Sat Nov 28th 2026)

A link to this site's own host in a message (a Canvas page, `/mockup/<n>`) had no `target`, loaded in the tab it was tapped in, and the browser asked "Leave site?" (`isOwnMockupLink` and `linkTarget` in `app.js`, a same-window exception for the installed phone app). Both are gone: `NEW_TAB` (`target=_blank`, `rel="noopener noreferrer"`) goes on every link of a reply's markdown (the DOMPurify hook), every link of a typed line, notice or tool result (`linkNodes`) and every link card. `mailto:`, `tel:`, `#` anchors and the links the page takes itself (`s/<name>`) are as before.
Kept (`test_message_links_new_tab_ui.py`, headless Chromium at 1280x800, GitHub CI only; on the chat page and on the plain session view, one case each): a same-host, another-host and a relative link in a reply and the first two in the owner's line each have `_blank` and `noopener noreferrer`; a real mouse click on each of the reply's three opens a new page and leaves the session page's address, history length and message count as they were; the opened pages are closed.
Changed: `test_chat_link_cards.py` (node: the Canvas card now has the new tab like the artifact card, the hook and the text links use `NEW_TAB`, the per-address cases of the old rule are removed), `test_chat_link_cards_ui.py` and `test_back_button.py` (every link, a mockup one included, is `_blank`), `test_md_rules.py` (the wiring slice starts at `NEW_TAB`).
Not checked: the installed app on a phone (a new tab there opens in a window of its own); the mockup page's "Back to sala" bar, which is unchanged.

### A numbered list in the composer follows its nesting: `web/tests/test_composer_lists.py` +7, 4 lines changed; `web/tests/test_composer_cm6.py` extended (Sat Nov 28th 2026)

Tab on a numbered item nests it and the number restarts at 1 for the deeper level; Shift+Tab takes the next number of the outer list; the new-line key continues at the current level. The counting is `renumberLists` of `overtype` 2.8.0 (vendored, MIT), applied by the glue in `entry.js` to the run of consecutive list lines around the caret, digits only, in the key's own transaction. The loss guarded is a message the owner did not write: a wrong number in a sent list, or a key that edits text under an IME composition. Browser tests, so CI only.

- `test_tab_restarts_the_count_one_level_down_and_shift_tab_goes_back_to_the_outer_count`: `1.` Enter Tab gives `  1.`, Enter then `  2.`, Shift+Tab `2.` and Enter `3.`; the carets after each; an item in the middle of four, nested and lifted, has the ones below counted again; a bullet inside a numbered run is left alone and the numbers around it go on.
- `test_enter_on_an_empty_nested_item_ends_it_as_before_and_the_outer_count_goes_on`: the empty nested item ends as before (the line stays); Shift+Tab lifts it and the next Enter continues the outer count; the lines below an ended item are another run and keep their numbers.
- `test_the_first_number_of_a_run_is_kept_and_a_blank_line_ends_a_run`: a lone `9.` stays `9.` after Tab and Shift+Tab, Enter gives `10.`, a nested level under it counts from 1; a blank line and a plain line each end a run, the other side unchanged; a run that starts at `5.` goes on from 5; the spaces after a number are not rewritten.
- `test_a_draft_with_numbers_as_they_were_typed_is_not_renumbered_by_a_reload`: a draft with `1.`, `  5.`, `7.` comes back from a reload as it was saved.
- `test_one_undo_takes_back_a_key_and_its_renumbering_together`: one Ctrl+Z undoes Tab, Shift+Tab and an Enter in the middle of a list with the renumbering, the caret where it was.
- `test_a_composition_in_a_numbered_item_is_not_renumbered`: a DevTools composition with keyCode 229 Tab, Shift+Tab and Shift+Enter, then the commit, and synthetic `isComposing` / 229 keydowns: the text is as typed, nothing prevented.
- `test_an_image_pasted_into_a_numbered_item_leaves_the_numbers_alone`: the paste becomes a chip and the document is as it was.
- `test_a_number_of_ten_digits_is_plain_text_to_the_counting_and_a_leading_zero_is_kept`: the library counts only numbers of one to nine digits, so a line with ten or more digits is plain text to the counting: Tab, Shift+Tab and Enter leave `1234567890.` as typed (Enter on it still continues with `1234567891.`), it ends the run so a `9.` above it is not shifted nor is the line below it counted into the run, and a 23-digit number keeps every digit; a first number with a leading zero (`05.`) stays `05.` through Tab and Shift+Tab. Tab and Enter still treat such a line as a list item.
- Changed: the touch-mode chain in `test_touch_mode_enter_continues_a_list_and_the_button_sends_the_text` (Tab on `3.` now gives `  1.`, in three places).
- `test_composer_cm6.py::test_the_bundle_is_vendored_pinned_and_loaded_before_the_app`: the banner names overtype 2.8.0 and its author, `LICENSE-overtype` and `renumber-lists.js` are beside the recipe.

Not checked: a phone keyboard (a phone has no Tab key; there is no indent button), a real Korean IME.

### The open first list stays at its bound beside a mouse, and a plain row reads as the card: `web/tests/test_chat_answer_ui.py` (browser) changed (Sat Nov 28th 2026)

A frame that says a person types in it made the strip take the pane but three lines, also on a PC, where nothing is a soft keyboard: focusing the memo field in an open row grew the list over the thread, its edge cutting through message text. The word counts as a keyboard only on a coarse pointer now; the composer rule (short visible height) is as before. A plain row (nothing to pick) was a dot and a small regular line while the item's card under the reply is boxed and bold; it is drawn as the card's line now (size, weight, bar, corners, no dot). A wrong answer is a list that covers the thread while a field is typed in, or one item drawn two ways.

Kept (a headless Chromium; GitHub CI runs it): a typing frame with a mouse leaves `ans-kbd` off and the strip within 40vh, with the thread keeping at least 30% of the height, and the same word on touch turns it on; a plain row has the card's size, weight, left bar and corners, no dot and one underlined link. The earlier keyboard tests set touch where they send the typing word.

Not covered, and why: a real phone keyboard and a phone-width visual check by eye (the viewport is set by the test).

### A session with no agent role: `tests/spawn.sh` +14, `tests/sessions.sh` +2, `tests/retire.sh` +6, `tests/unregistered.sh` +1, `web/tests/test_unread_count.py` +1, `web/tests/test_unread_filter.py` +1, `web/tests/test_search.py` +1, `web/tests/test_no_role_session.py` new, 5; the New session browser tests changed (Sat Nov 28th 2026)

`sala spawn NAME --project K --role none` (the New session form's default) makes a session to work with: on no agents map, stackshot not asked, the row carries the project and `no_role`, the start folder is the home folder. Covered: the dry run (the plan names no agent role, no register step); a real spawn (the pane starts, the row has the project, no role and `no_role` = 1, no post to stackshot); a name the record lists as an agent is refused with the record's reason, and a record that cannot answer (missing, stale, unreadable) refuses it too (exit 6, no pane; `SALA_AGENT_CHECK=off` goes past); the dry run and the real pane start in the home folder, not in `SALA_BACK_CWD`; `sessions_set` keeps the mark and a row that later gets a role loses it; the web unread count and marker for a roleless session with a project (counted), against a quick session, a back agent, a Slack session and a session with no project (not counted). `web/tests/test_no_role_session.py` goes through the page's own path: a registry row with `no_role` and a project puts the session under that project (no role, counted for unread) through `attach_agent_ids` and `group_sessions`, and through `GET /api/sessions`; a row with a project and no mark stays in Unregistered; a row that got a role, and a session the roles map names, follow stackshot. The exemptions each have a case: `retire` (dry run and real, no call to stackshot, no warning, with a control row that has a role), `forget-row` (dry run and real, no warning for an orphan row with no project and no record) and the unregistered-agent watch (a real `--role none` session is not posted and keeps no key). The two refusal messages in `tests/spawn.sh` follow the new wording.

Browser tests (`test_new_session*.py`, the explainer tooltip tests) were changed for the new default and the hint text. They run only in CI and were not run here. A later round fixed what CI showed: the page's mandate hint starts as the session wording and the Korean table has the three new keys (`web/tests/test_i18n.py`, `test_i18n_browser.py` pass again; `test_explainer_tooltips.py` names the hint that stays inline as `ui.ns.mandateHintNone`); `test_owner_name.py` expects the session hint's wording ("a session ... works with"); the flows that add an agent to the project (a new project's three-step create, the refused agent step of a hidden project, a project with agents under all) choose the background agent first, as the default adds none; the new project's name in `test_new_session_ux.py` carries its scope (`gamma-zeta-lab-`).

A second review round found the same fault in two more readers of a session's role and made them one rule: a session with no role, a project, no `side` mark and not a Slack agent is the owner's own and is handled as a front agent is wherever the web reads a role for it. The side panel's `unreadOfSession` (`shared.js`: the row chip, a folded project's chip, the Unread total, the "Unread only" filter) now counts it as `unread.py` `counts_unread` does (`test_the_filter_rules_in_node` stays, `test_a_session_with_no_role_and_a_project_has_the_count_a_front_agent_has` is new: no project, a quick session and a Slack agent get none), and the search page's `role_of` files it under front, not `unknown` (the default boxes search front agents only, so it was never found by the default search). `--surface sala` with `--role none` is refused by `spawn` and by `op spawn` (a session with no agent role has no surface); `--surface slack` already was.

#### Roleless session: every reader of role

| Reader (path) | What it does for a roleless row with a project | Test |
|---|---|---|
| `web/src/sala_web/static/shared.js` `unreadOfSession` | counts it (changed) | `test_unread_filter.py` (node) |
| `web/src/sala_web/unread.py` `counts_unread` | counts it | `test_unread_count.py`, `test_no_role_session.py` |
| `web/src/sala_web/sessions.py` `attach_agent_ids`, `group_sessions` | the row's project, no role | `test_no_role_session.py` |
| `web/src/sala_web/search.py` `role_of` | front (changed) | `test_search.py` |
| `web/src/sala_web/sessions.py` `ROLE_ORDER` (sort in a group) | after the front and background agents, by name: unchanged on purpose, it is a session of the project, not an agent on its map | none (order only) |
| `web/src/sala_web/app.py` `post_read` | marks it read; it keys on the Slack surface only | `test_unread_count.py` |
| `web/src/sala_web/static/app.js` `hiddenFromList` | not hidden (only `back` and Slack are) | `test_new_session*.py` (CI) |
| `web/src/sala_web/static/app.js` row chip, session page pill, picker line | no role chip and no pill, the picker line shows project and status | none (text only) |
| `web/src/sala_web/static/shared.js` `agentGroupKey` | group "no role", last | `test_agents_groups.py` |
| `web/src/sala_web/static/sessions.js` sort, Role and Surface cells | "none" and a dash; sorts last: unchanged on purpose (the Overview lists the facts) | none (cosmetic) |
| `lib/spawn.sh` `--surface` and `lib/op.sh` `op_shape` | `--surface sala` and `--surface slack` refused with `--role none` (changed) | `tests/spawn.sh` |
| `lib/spawn.sh` role none branch (gate, row write) | no stackshot call, `project` and `no_role=1` | `tests/spawn.sh` |
| `lib/common.sh` `_row_no_role`, `agent_gate_exempt`; `lib/retire.sh`, `lib/forget-row.sh`, `lib/watch.sh` `unreg_tag_exempt` | exempt from the agent gate | `tests/retire.sh`, `tests/unregistered.sh` |
| `lib/sessions.py` `apply_tag`, `tag --auto` | a given role clears `no_role`; a name the record does not list is left | `tests/sessions.sh` |
| `lib/sessions.py` `_role_names` (`back-names`, `front-names`), `project-sessions`; `lib/common.sh` `back_lane_names` | not listed: the lane rule and the project sleep act on agents of the map, so they leave the owner's session alone: unchanged on purpose | none |
| `lib/hook.sh`, `lib/wrapup.sh` (`role == back`), `lib/common.sh` `pause_scope_ok` | not a background agent: not touched | none |
| `lib/guard.py` throwaway check | has a project: not a throwaway | `tests/guard.sh` |

Not covered, and why: the lane rule and the project sleep leave the roleless session as it is, by choice. A lead's start folder is the existing `SALA_BACK_CWD` rule and unchanged.

### A lane's old or refused numbers are never shown as live: `web/tests/test_quota_stale.py` (new, 15; one needs a browser) (Sat Nov 28th 2026)

A lane that was refused once, or that nobody asks any more, kept its saved percent and the Overview card and the Usage analysis tab drew it as if it were current. An answer is stale (`quota.is_stale`) when its last good reading is older than `quota.STALE_AFTER` (15 minutes, three refresh periods) or its last check was refused; the card says `stale` in place of each percent and the Usage tab leaves the lane's weekly limit out. A lane the dormant record lists is still one head and one line, with no numbers.

Kept: the threshold and the refused rule; a fresh lane keeps its numbers and has no stale mark; a refused lane past its nextTry stays stale; an old lane with no error saved on it is stale by age; a dormant lane is a head with no figures; the Usage tab gives a fresh lane its percent and a stale one (old, old and refused, refused just now) none; in a headless Chromium (else skipped) the fresh card reads `5% used` and the stale card `stale` three times, with empty bars and no digit. Every state file is a fake in a temporary folder; nothing asks Anthropic.

Not covered: the real lane files of a machine (the tests never read them), and the Korean word (`ov.q.stale`; `test_i18n.py` holds that both languages have the same keys).

The scheduled usage job asks for the quota route's own refresh (`QuotaCache.refresh_due`) of each live lane that is due, so a lane nobody polled for an hour keeps its percent in the digest; a refused lane waiting out its back-off and a dormant lane are asked nothing and stay out, and a lane inside its TTL is not asked again; one test builds the job's own cache (`usage_job.build_cache`) with a fake fetch and calls its quota function, so the job's wiring to the refresh is held. The card test waits until no percent reads the placeholder dash before it reads.

### With `SALA_CHAT_SESSION` set a renamed side session lists no agent and is a session of its project: `tests/rename.sh` (Sat Nov 28th 2026)

The paths guarded: on an installation with one front agent, renaming a side conversation listed it as a new front agent and put a role on its row; kept as a side session instead, it would have shown no unread count.

Covered: the plan and the real run make no stackshot call, also with a project record that cannot answer; the side record ends as it does with the setting unset (moved to `side/retired/`, no earlier-name line, the marker with it, the row's side fields cleared); the row gets the project and `no_role=1` and no role; the project comes from the record, else from the origin's row; with neither the rename is refused in its plan and in the run, nothing renamed; the unregistered-session watch posts nothing about the renamed session. The setting unset is covered by the side cases before.

Not covered, and why: the real stackshot server (the client is a stub); the web list and unread count themselves (`web/tests` read the `no_role` row as before); a move of the record that fails on the filesystem (it prints a warning, the session is renamed already).

### Indent and Outdent buttons on a phone's numbered lines: `web/tests/test_composer_phone_indent.py`: new, 6 (Sat Nov 28th 2026)

A phone keyboard has no Tab key, so a numbered list could not be nested on a phone. A touch screen now gets an Indent and an Outdent button above the composer's row while the caret is on a numbered item (`web/README.md`, *The composer*). The rule's first loss applies: a wrong edit, or a tap that closes the keyboard, changes a draft under the owner's hands. Headless Chromium over DevTools, a touch-emulated page for the phone and the default page for a computer; the tap is a mouse press and release on the button, since DevTools touch events hang this Chromium now and then.

- `test_no_buttons_on_a_computer`: with no coarse pointer the pair is hidden on a numbered line.
- `test_the_pair_shows_only_on_a_numbered_line`: hidden on a plain line, a bullet line and a blank line, shown on a numbered one (nested too); follows the caret from one line to another, an edit that makes the line an item, and a blur of the editor.
- `test_the_buttons_are_44px_named_and_above_the_row`: each is at least 44 px by 44 px, named and titled `Outdent` and `Indent`, and sits over the composer's row inside the composer.
- `test_a_tap_nests_and_renumbers_like_tab_and_keeps_the_focus`: Indent on `2.` of three gives `1.`, `  1.`, `2.`, Outdent gives the list back; the caret stays on the item and the focus stays in the editor after each tap.
- `test_a_tap_is_the_same_edit_as_the_key`: the Tab key and the Indent button on the same text and caret leave the same document, caret and focus.
- `test_the_words_are_in_both_languages_and_the_page_has_no_text_in_them`: both keys are in the English and Korean word files, and the buttons take name and title from them, with no text of their own.

Not checked: a real phone keyboard staying up, a finger's own touch events.

### The Machines tab follows sala's list: order, retired, online and versions (`web/tests/test_machines.py`, `test_machines_registry.py`, `test_machines_ui.py`; Sat Nov 28th 2026)

The tab built its cards from stackshot's fleet state and the raw `ssh_hosts` words: publisher first, retired machines gone, and no online reading of its own. The cards now follow sala's machine list in its order (retired last, greyed, no online reading) and a machine known by name alone is a card; a machine's online state is the puller's check-in first and only a machine with no puller takes the list's, while that list is no older than 900 s; the list's versions only fill a machine that has none from a puller. `ssh_hosts` and the host rows were left as they were (the next section removes them).

Covered, in `web/tests/test_machines.py`: a retired machine is the last card, flagged and with no online reading, and a machine known by name alone is a card; a machine the list names with no letter takes the letter the fleet state gives it, keeps its place, and keeps its puller reading, rows and alert; the puller decides online where it and the list disagree (both ways); the list answers only for a machine with no puller, fresh at 899 s and at exactly 900 s and unknown at 901 s, and a missing list is unknown; a list too old gives neither online nor versions and the newest reading of a machine over the letters wins; the list's versions fill an empty machine and leave every puller or ssh row as it was, an empty `versions` blanks nothing; `resolve_online` over its table; the puller's check-in from `machine_state` and from `machine.json` within `online_minutes`; an unreadable or missing live store is no reading. In `test_machines_registry.py`: the card order, a retired letter's card, the fleet-only letter after the list's machines. In `test_machines_ui.py`: the fixture reads the live store.

Not covered, and why: the browser drawing of the dot, "retired" and the grey card (the headless run is CI's); the real heartbeat file (the tests write a made-up one with the same keys; `tests/machinespost.sh` holds the writer).

## Taking down a busy pane: stop notice, one minute, stop, hold, restart

A relaunch that needs a busy pane (a turn, or a subagent alone, holds its row) takes it down one way: a one-time stop notice (`[stop] …`, via `sala note --deliver`) tells the session to stop, leave a `sala note` and end with `sala ready`; its inbox is held; after `SALA_PAUSE_AFTER` s (default 60) the turn is stopped with one Escape, the exit stops what still runs, and the session is relaunched with a note. Scope default is `all`; `SALA_STOP_NOTICE=off` drops only the notice.

Covered, in `tests/pause.sh`: the new defaults (60 s, scope `all`, a front agent may be paused); section j, a pane held only by a subagent: the first pass writes the notice and says so, the notice reaches the pane at once with the words "leave a note with" and `sala ready`, it is retired once delivered, a second pass sends no second one, at the deadline no Escape is sent, `/exit` is typed once, the exit dialog's subagent is stopped, the pane is relaunched with a `[paused]` note, and the clock and notice marker are gone; section k, an Escape that ends the turn while background work keeps the row busy: one Escape, then the same exit and relaunch, no `[escape]` note (it used to wait); section l, a turn that starts again after a pause with no turn of its own: the exit is refused (4), nothing is typed, the pause marker is removed so the next pass pauses again; the dry-run line (`after a stop notice`); the scope-background cases now name that scope explicitly. Also checked: `tests/help-snapshot.sh`, `tests/help-gates.sh`, `tests/holdend.sh`, `tests/autorecycle.sh`, `tests/lanes-revive.sh`, `tests/drain.sh`, `tests/neutral-defaults.sh`.

Not covered, and why: the CLI's real exit dialog and a real subagent are not run (the fake claude shows a dialog row); a guard that refuses every tool but `sala note`, `sala ready` and TaskStop while a drain waits is not part of this change; senders holding back new work is not either.

Changed: `tests/pause.sh`, `tests/help-snapshot.txt`.

### The relaunch notice for a running subagent says a pause only where one comes: `tests/holdmatch.sh` 7 changed or added, `tests/pause.sh` 2 (Sat Nov 28th 2026)

`subagents_block` (`lib/common.sh`) is the one place that works out whether a pause will stop a running subagent for this pane and relaunch. The relaunch always waits for the subagent; the text adds the pause only when one comes. Every other text (the `recycle` and `ready` help lines, `config.example`, the `sala ready` comments, the docs) says less or points to `docs/recycle.md`, *When the pause stops a subagent*.

Covered, in `tests/holdmatch.sh`: the notice for one running subagent, in seven states. Pausing off, `SALA_PAUSE_AFTER` at `SALA_HOLD_MAX`, a relaunch past the cap and a session outside `SALA_PAUSE_SCOPE` each say the relaunch follows once the subagent ends and name no pause. A session in `SALA_NO_PAUSE` says the same, with no pause named. Pausing on says the pause stops it after 1 min "after the notice", unless this is the pane the recycle runs from or the pane that asked for the relaunch, a person is at the pane, the pane holds unsent text or a dialog is open, or a `sala op` of its own is running; with `SALA_STOP_NOTICE=off` it says "into the wait" and names no notice. An unknown session with a `SALA_PAUSE_SCOPE` that is not `all` says whether a pause stops it depends on the session's kind. `sala ready` with a running subagent and no relaunch pending names no pause. In `tests/pause.sh` section e: the dry-run plan names a stop notice with `SALA_STOP_NOTICE=on` and none with it off. Not covered: the hold cap read from the waiting flag (`hold_over "$u"`) rather than the `over` word, which the hook and watch pass; the unknown-session fallback (`ancestry_session`) finding a real session with a `SALA_PAUSE_SCOPE` that is not `all`; the unless-clause's three states (a person attached, unsent text, a dialog) as the real pane shows them, which `tests/pause.sh` checks for the pause itself.

Changed: `tests/holdmatch.sh`, `tests/pause.sh`, `tests/help-snapshot.txt`.

### The chat session's layer is always on: `web/tests/test_chat_layer.py`, `test_chat_layer_ui.py`, `test_chat_answer.py`, `test_chat_answer_ui.py`, changed

`SALA_CHAT_LAYER` is retired. The server serves the layer's files on every page, and the setting is read nowhere, so a leftover line in a config file or the environment is ignored (held by `test_chat_layer.py`). What the layer-off page needed is gone: `config.chat_layer`, the `<!--chat-layer-->` markers of `index.html` and the server's cut of them, the setting's line in `lib/common.sh`, `config.example` and the two guides.

Removed with it, because each asserted the page with the setting off or compared it with the page with the setting on: the tests of the setting's values and of the page without the layer, and the off half of every off/on pair in `test_chat_layer_ui.py` (the link cards, a reply's HTML, the composer's request, the loading state, the first paint, the pinned bar, the live block, another session's page); each now holds its own assertions on the layer's page alone. Not changed: a sleeping chat session is not taken by the layer, so the session view still draws it (kept-back lines, the switch, the 68ch measure), which is why that code stays.

The tests of the session view's own drawing of the chat session (`test_chat_kept_ui.py`, `test_chat_mine_ui.py`, `test_chat_retired_ui.py`, `test_chat_session_view_ui.py` and the others that open the chat session through its `open_page`, and the first-paint tests of `test_chat_boot_ui.py`) open the page as if the layer's files had not loaded (`NO_LAYER`: the two globals are left undefined, which is the page the shared script already handles while a file is being asked for again), so they still hold that drawing, which a sleeping chat session shows. The layer's own tests pass `layer=True`.

### The Machines tab no longer reads `ssh_hosts`: `web/tests/test_machines.py`, `test_machines_registry.py`, `machines_world.py` (Sun Nov 29th 2026)

The tab still added the `[machines_panel] ssh_hosts` words of `stackshot.toml` after the list's machines and drew a host's row from `ssh_hosts` in `site/versions.json`. The list owns the machines now, so both readings are gone: the cards are the list's machines (and a letter only the fleet state names), and a card's rows are the fleet's rows plus the list's versions where no puller gave one. The made-up fleet no longer holds an `ssh_hosts` key in either file.

Covered, in `web/tests/test_machines.py`: a stale `ssh_hosts` key in the settings dict (a name the list does not know, a name it does) and in `site/versions.json` (a host with other versions) changes no card and no row, so the list alone decides; the order is the list's whichever letter publishes; a machine with a letter shows the fleet's row and one with none shows no row; the retired-machine card order without an ssh word. In `test_machines_registry.py`: `card_order` takes the settings alone, and the cards are the registry's machines in its order.

Removed: the tests of the ssh host's row winning, losing to the fleet's row when it does not answer, and the offline row of a host that never answered (their code is gone).

Not covered, and why: stackshot's own config still holds the key; this change leaves it alone.

Changed: `web/src/sala_web/machines.py`, `web/tests/machines_world.py`, `web/tests/test_machines.py`, `web/tests/test_machines_registry.py`, `web/README.md`, `docs/stackshot-contracts.md`, `docs/test-coverage.md`.

### A second front agent is refused while `SALA_CHAT_SESSION` is set: `tests/sessions.sh` +4, `tests/spawn.sh` +6 (Sun Nov 29th 2026)

With the setting set, `sessions tag --role front` on any other session and `spawn --project --role front` for any other name (or none) fail before anything is written or any pane is made, with a message that names the setting and says a project's lead is `--role back`. Covered: the tag refusal, the same under `--dry-run`, the chat session itself still taggable front, `--role back` not refused (`tests/sessions.sh`); the spawn refusal with and without a NAME, `--role back` and `--role none` not refused by the gate, the chat session's own name passing the gate, no session made by a refusal (`tests/spawn.sh`). Unset, nothing changes: the existing checks run with the setting empty.

Not covered, and why: the web New session form no longer offers `front` (the entry below). `sala rename` of a side session already registers no front with the setting set (its own checks).

Changed: `lib/common.sh`, `lib/spawn.sh`, `lib/sessions.py`, `lib/sessions.sh`, `bin/salamander`, `docs/subcommands.md`, `docs/sala-guide.md`, `docs/test-coverage.md`, `tests/help-snapshot.txt`, `tests/sessions.sh`, `tests/spawn.sh`.

### The New session form makes no front agent: `web/tests/test_new_session.py`, `test_new_session_ux.py` (Sun Nov 29th 2026)

The form's server takes only `back` (a project's lead) and `none` (a session to work with, started in the home folder); `front` is a 400 on `POST /api/spawn` and on `GET /api/spawn/suggest`, and nothing reaches sala for it. The page's own name fallback never makes a `-main`, and the agent it adds to the project is never a front one. Covered: the 400 for role `front` on both routes, the suggestion and the queued argv for `back` and `none`, the fallback name for `back` and `none` with no agent on the project (the browser check runs in CI only).

Not covered, and why: the shell path, `sala spawn --role front` with `SALA_CHAT_SESSION` unset, still works as before (the refusal is the entry above); `lib/spawn.sh`'s `--suggest-name` still answers `-main` for a front role, which only a direct caller can ask.

Changed: `web/src/sala_web/spawn.py`, `web/src/sala_web/app.py`, `web/src/sala_web/static/app.js`, `web/README.md`, `docs/subcommands.md`, `docs/test-coverage.md`, `web/tests/test_new_session.py`, `web/tests/test_new_session_ux.py`.

### A closed board item tells the session whose "On it" line names it: `tests/motion.sh` +21, `web/tests/test_chat_motion_done.py` +1 (Sun Nov 29th 2026)

`sala motion notify` (`lib/motion.py`, `lib/motion.sh`, `lib/watch.sh` `motion_tick`, `sala watch --motion`) sends a session ONE notice when the item of one of its open lines is completed, and never removes the line. A wrong answer here either
tells a session twice, tells it about an item still open (the session would report an unfinished result), or marks a line told that never arrived, so the checks cover each.

Covered (`tests/motion.sh`, the board and the inbox are two stubs, in the suite's locked temporary tree): a completed item tells the line's own session, with the line's number in the text; two sessions naming one item cost one board read; an open item, a line with no item and an item the board does not know (one log line) send nothing; the line is marked `told` with its item, stays open and is not marked done, no line is removed, and a later write of the file keeps the mark; a repeat pass sends nothing; a second line completing later is told then; the same line given another item is told again, once; a done line is not told; a push that is refused (a session paused for a relaunch) marks nothing, says why and is delivered and marked at the next pass; `--dry-run` sends and writes nothing; a board that cannot be read (a failing read, an answer that is not the item's record, no client on the machine) sends nothing and says so; `--for NAME` limits the pass; an argument, or `--dry-run` on `list`, is exit 2; no line with an item reads nothing; `sala watch --motion` sends the notice, writes its lines to the watch log, ignores the interval and is silent with `SALA_MOTION_NOTIFY=off`.

Also (`web/tests/test_chat_motion_done.py`, +1): the owner's confirm of a done line keeps the `told` mark of the lines it leaves, and the page's reader ignores it.

Not covered, and why: the real stackshot read (`client.py get item-record`) and the real inbox push (`lib/cipoll-tell.sh`, covered by `tests/cipoll.sh`) are stubbed, since the suite has no board or live session; the 10-minute interval of the tick is not waited through.

Changed: `lib/motion.py`, `lib/motion.sh`, `lib/watch.sh`, `bin/salamander`, `config.example`, `tests/help-snapshot.txt`, `tests/motion.sh`, `docs/subcommands.md`, `docs/test-coverage.md`, `docs/sala-guide-for-ai.md`, `docs/notices-and-hooks.md`, `lib/cipoll-tell.sh` (comment), `tests/suites.map`, `web/tests/test_chat_motion_done.py`.

### The chat strip keeps its scroll and its open row through a read: `web/tests/test_chat_strip_scroll_ui.py` (browser), new; `test_chat_group_words.py` follows (Sun Nov 29th 2026)

The cause: `paintChatStrip` drew both lists again at every read of `api/chat`; `SalaAnswerFrame.strip` takes the done rows out of the first list while it works and a layout read in between (the keep-place scroll of the thread) cut the list's scroll to the short list's, so a list scrolled down jumped back to near the top a moment after a read. Now a read with the same data draws nothing (a key of what is drawn from), and a read that changes a line puts each list's scroll back.

Kept (`test_chat_strip_scroll_ui.py`, a headless Chromium at 390x844 and 1280x800, CI only): with eight done lines and fourteen "On it" lines, the first list scrolled to its middle with an answer row open, a read with the same data keeps the scroll, the open row and the same row elements; a read with a changed done line and one with a new move keep the scroll and the open row; the second list keeps its scroll and its rows through the same two reads.

Changed: `test_chat_group_words.py` reads the language hook's new form (it clears the drawn key before it paints).

### A project with no front `-main` is looked up through its lead: `tests/spawn.sh` +89, none retired (Sat Nov 28th 2026)

The paths guarded: a project down to one background agent, with no front `-main`, lost every lookup that went through that name: a side session's write-up pointer went to a name nobody carries, a new name's project was not found, and the register command left the role open or cut it wrong.

Covered: nine records (a front `-main` beside a lead; a lead alone, named `-engineer`, `-main` or neither; a lead beside a front agent that is no `-main`; no agents; two agents not marked front; a sole agent with no front/back mark; a record that cannot be read), each read by every lookup: the contact and its kind, the project that owns a new name, the role word, a renamed side session's role, a project spawn's and a plain spawn's refusal and register command, a side session's name and summary receiver, a new agent's name.

Not covered, and why: the unlisted-session watch's hint runs the same three functions (`project_for_name`, the contact read, `agent_role_word`) and is not staged again; `sala op tell`, the sleep refusal and the release notice are not project-record lookups.

### The lane cards' text is three sizes: `web/tests/test_lane_card_text_scale.py` (browser), new (Sun Nov 29th 2026)

The path guarded: the Overview's lane cards set the row titles ("This week", "Fable this week") and the amounts both at 15px, so the cards read as several sizes and the number did not stand out. Now 15px/600 is the amount alone; 13px is the row title (600, 20px line), the amount's label, the percent, "Details" and the dormant line; 12px is the reset time, the estimate, updated and warning lines, the limit strip, error notes and the pills and chips. A wrong answer is a title or an amount that grows back, a quiet line that grows to 13px, or a smaller title that makes a row jump.
Held (`test_lane_card_text_scale.py`, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it): the ultra, team, metered, aws-platform and bedrock cards drawn from stubbed answers (a scoped "Fable this week" row, an estimate line, a warning, an error, a stale limit strip, a dormant line); the computed font size and weight of each piece match the scale, the row title's line is 20px, the three sizes are the only ones used, and no label wraps or is cut (the measurement of `test_lane_cards_nowrap.py`).
Not covered, and why: the details page's own extras (`.q-plan`, `.s-h`, `.s-row`, `.s-share`, `.s-more`) are left as they were; the line heights of the 12px lines (1.45) and of "Details" (18px) are unchanged.

Changed: `web/src/sala_web/static/sessions.css` (`.q-name`), `web/tests/test_lane_card_text_scale.py`, `web/README.md`, `docs/test-coverage.md`.

### An "On it" line ends on the answer, and a stale one reminds its session: `tests/motion.sh` +24 (stale section), `web/tests/test_chat_motion_done.py` +1 (Sun Nov 29th 2026)

An "On it" line is for the short wait between "I will look into it" and the session's next answer of any kind. The help and the guides now say so, say that a long job or a whole board item is never hung on a line, and the item-closed message became a warning (the line is still open although its item is closed, so an answer was probably missed). `sala motion notify` also reminds the owning session, and only it, of a line open for `SALA_MOTION_STALE_AFTER` seconds (3 hours), again after `SALA_MOTION_STALE_REPEAT` (12 hours). A wrong answer here is a reminder to a line that is done, two messages for one line in one pass, a reminder that repeats every pass, a mark written for a push that never arrived, or a mark a rewrite loses.

Covered (`tests/motion.sh`, the same two stubs, the clock moved with `SALA_MOTION_NOW`): nothing one second below the threshold; one message at it, with the line number, text, hours and both cases, and the time kept on the line as `nudged`; none before the repeat time and one after; a done line never; a push refused with exit 2, 3 and 4 marks nothing, says so in one line and is delivered and marked at the next pass; `SALA_MOTION_STALE_AFTER` off, `no` and 0 send nothing, a smaller value moves the threshold, a value that is no number is the default; `SALA_MOTION_STALE_REPEAT` moves the repeat time; `--dry-run` says what it would send and writes nothing; `--for NAME` limits the pass; a line whose item warning is due gets only the warning, which sets `nudged` too, the next pass sends nothing and the reminder comes after the repeat time; a board that cannot be read still lets the reminder go; `nudged` survives the CLI's rewrites; `sala watch --motion` sends and logs the reminder. The item warning's expected text was changed in the existing check.

Also (`web/tests/test_chat_motion_done.py`, +1): the owner's confirm of a done line keeps the `nudged` mark of the lines it leaves, and the page's reader ignores it.

Not covered, and why: whether a session answers and marks its line (nothing checks a promise made in words); the real inbox push is stubbed as before.

Changed: `lib/motion.py`, `lib/motion.sh`, `lib/watch.sh`, `bin/salamander`, `config.example`, `tests/help-snapshot.txt`, `tests/motion.sh`, `docs/subcommands.md`, `docs/sala-guide-for-ai.md`, `docs/notices-and-hooks.md`, `docs/test-coverage.md`, `web/src/sala_web/motion.py` (comment), `web/tests/test_chat_motion_done.py`.

### The "On it" rows show their time only when late: `web/tests/test_chat_onit.py` +1 and changed, `web/tests/test_chat_onit_ui.py` (browser) changed (Sun Nov 29th 2026)

The path guarded: a row that counted "since N min ago" up under an unchanged title told the owner nothing, and an old line is now the thing worth seeing; a late row that did not turn amber and red, or a fresh row that kept its time, would hide or bury it.

Kept (`test_chat_onit.py`, no browser; the helpers run in node): a row is late past 3 hours and red past 24, never with no time; the since text is whole hours under a day, then whole days, rounded down, and never minutes or "just now"; the Korean wording; a fresh row is its topic alone with its exact time on the row's tooltip; the minute turns a fresh row late in place, with the same row and the same meta node; the long-press still shows the exact time.

Kept (`test_chat_onit_ui.py`, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it): a 4-hour row reads "since 4 hours ago" in amber, a 2-day row "since 2 days ago" in red, and a 1-hour or just-set row has no time text; every row's tooltip is its exact time; the tab's late count and dot read "open over 3 hours" and follow the threshold; the Korean page's tab count and row words; the existing no-sideways-scroll checks cover that no label wraps wider than its place.

### The heartbeat prunes the records of a retired machine: `tests/heartbeat-prune.sh`, new (Sun Nov 29th 2026)

Covered, in `tests/heartbeat-prune.sh` (a made-up names file with a retired letter, the heartbeat run for real in a sandbox home with no fleet hosts): a retired letter's folder in the live store (`machine.json`, `sessions.json`, `session-registry.json`) is removed by one run with exactly one line, `pruned records of retired machine <letter>`; a live letter's folder and a letter the names file does not know are byte for byte as they were; a second run removes nothing and prints no prune line; this box's own letter, even when the names file marks it retired, and a letter that a live row also holds keep their folders, also when a retired comment names the same machine as that live row (its folder stays, no prune line, the fleet sweep still lists its host); `--dry-run` removes nothing; a retired folder that comes back is pruned again.

Changed: `lib/heartbeat.sh`, `docs/heartbeat-store.md`, `tests/suites.map` (the new suite's line).

Not covered, and why: the sweep skipping a retired host left in `SALA_FLEET_HOSTS` (it needs an ssh round trip; the skip is one `continue` on the letter the names file gives); the session registry (its rows are not pruned: a retire never deletes a row).

### `tests/version.sh`: new (Sun Nov 29th 2026), and a tag check in `tests/deploy.sh`

The paths guarded: `sala version` and `sala --version` print the release of the checkout sala runs from, and a deployed checkout must hold the tags to describe itself. A wrong answer is a wrong release named in a report, or `sala unknown` on a tagged host.

Covered, against a throwaway git repo that holds a copy of `bin/salamander` and `lib/version.sh` (the real repository and its tags are never touched): the tagged commit prints exactly `sala v0.1.0`; one commit later `sala v0.1.0-1-g<sha>`; an edited tracked file adds `-dirty`; a tag that is not `v<digit>` is ignored; no tag, a folder that is not a repository and a PATH with no git each print `sala unknown` with exit 0; `GIT_DIR` in the environment does not redirect the read; `--version` equals `version`; `--help` exits 0 and an extra argument prints the usage with exit 2. `tests/deploy.sh` +1: a tag pushed on a commit the production checkout already has arrives with the next deploy (`git fetch --tags`). `tests/help-snapshot.txt` holds the new help line and the `version --help` section.

Not covered, and why: the network (the command makes no call, and nothing in the suite could show the absence of one beyond the PATH with no git); a shallow clone with no tags is the same `sala unknown` case as no tag.

### `tests/prtitle.sh`: new (Sun Nov 29th 2026)

The paths guarded: the advisory PR-title check (`.github/scripts/pr-title-version.sh`, job `pr-title-version` of `.github/workflows/clean-text.yml`; CONTRIBUTING.md *PR title and version*). A wrong answer names the wrong bump in a PR's summary, or lets a title start a workflow command; nothing is lost, which is why the suite stays small.

Covered: a title with a `!` before the colon (with and without a scope) or `BREAKING CHANGE` / `BREAKING-CHANGE` in capitals is a minor bump, a conventional title without them a patch, a title that is not `type(scope): subject` a patch and not conventional; the title as the environment variable and as the first argument; an empty title; a `::warning::` annotation only for a non-conventional title under `GITHUB_ACTIONS`; a newline in the title never starting a second workflow command; one line in `GITHUB_STEP_SUMMARY` with a backtick in the title replaced; exit 0 in every case.

Not covered, and why: the workflow itself (only a PR run on GitHub shows the annotation and the summary).
