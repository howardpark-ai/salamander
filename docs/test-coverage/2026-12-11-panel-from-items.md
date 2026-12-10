### The in-progress panel is built from the board's items (Fri Dec 11th 2026)

Before: the panel (the strip's "On it" list) held only lines computed from the chat's own transcript, so work handed to an engineer showed only while a hand-written line still described it. Now every item the stackshot server files for a hand-off message is a row, whoever holds it.

**What moved**

1. `web/src/sala_web/requestitems.py` (new): reads `GET /client/requests?done_hours=24` per board with the machine's token (404 reads as no items, 401/403 as refused sign-in, no token or address in any error), keeps it as `yourmove.py` does (one background refresh per 60 s, last good answer kept 3 hours per board, saved as plain text).
2. `web/src/sala_web/stripitems.py` (new): `merge` puts the items beside the computed lines. Match: the item's `message_id` is one of the message ids the line's work sent. Only-message lines with every id covered give way to the item row; a line with other work stays and its item is hidden; no id never matches. A done item whose reply the chat drew has no row.
3. `stripfacts.py` exposes the walk's existing first-reply map as a `replied` fact; `stripproject.py` rows carry `handoffs` and `reply_status`; `stripsource.py` adds `linked` and `replies`; `chatpage.assemble` takes `requests`; `appstate.py`/`app.py` wire the cache; `routes_chat.py` adds read-only `GET /api/chat/replies`; `static/app.js` draws the "holder · progress" line on a row that has them.

**Tests** (`web/tests/test_request_items.py`, `test_strip_replies.py`, browser `test_chat_strip_items_ui.py`, a stackshot stand-in in `fake_stackshot.py`; all names invented)

1. Reading: path and `done_hours`, empty list, 404, 401, error text without the token, items of two boards each with its own token.
2. Cache: one read per refresh window, a window of at most an hour, new progress shows after the window, a failing board keeps its last items and is said not reached, nothing but plain text on disk.
3. Rows: open item is a working row, done in the window a finished row, answered (reply drawn) none, a hand-written line and an item for the same message once, a line with other work stays, ordering and the cap, end to end through `/api/chat`.
4. Replies call: no reply yet, written and not drawn, drawn with time, void reply, two ids, bad ids 400, POST 405, nothing written.
5. Browser (CI): the holder-and-progress line is on one line inside the window at 1280, 390 and 320 px; no hover text.

The tests were written first and failed to import `requestitems` before the change.

**Not covered.** The live server's answer was not read in this run; the code follows the documented shape and a stand-in. A reply drawn before sala's log began is unknown, so its finished row stays.
