### A reply the panel owes that the thread's page does not reach: `chatthread.py`, `chatcausal.py`, `stripsource.py`, `routes_chat.py`, `static/chatlayer.js` (Wed Dec 9th 2026)

An `answer-ready` row stayed for a reply written long before the page opened, and a press on it answered 404 "not held". The reply opened with the owner's mark, so the chat draws it at once (never held), but it lay behind the newest page (the last 200 messages), so no page drew it, nothing reported it drawn, and the row waited for the day's aging.

**What moved**

1. `chatcausal.drawable(path, owner, state_dir)` (new): the uuids of the replies the chat draws by any rule (the owner's turn, a scheduled turn, the owner's mark, a released or pressed digest), wherever they stand. Same memo and read as `draw` (`compute` returns a third value).
2. `stripsource.owed(...)` (new): the `answer` of every `deliver-now` and `answer-ready` row, from the same read and memo as `rows`.
3. `chatthread._pins`: the newest page puts a reply that is owed, drawable, not on the page and older than `PIN_AGE` (120 s) at the bottom, once, as its own words with the mark and label off and `pinned: true`; a pressed one is moved to the bottom even when the page holds it. The reply is found by looking back from the file's end (`PIN_BACK`, 64 MB) and kept by uuid.
4. `POST /api/chat/press`: a uuid that is not held but is owed and drawable is written to the press log and answered 200; any other is 404 as before. Held replies keep the one-at-a-time queue (409).
5. `chatlayer.js`: `mergePage` keeps a `pinned` message the server stopped sending (the page has reported it), after the message that stood before it.

**Tests**

| File | What it holds |
|---|---|
| `web/tests/test_chat_pinned.py` | the cause on a transcript whose marked reply lies outside the page (row answer-ready, held queue empty, drawable, owed); the newest page pins it once, words only; an older page does not; a drawn report ends the row and the pin; a digest the next message released is pinned; a reply in place is not moved, a pressed one is; one younger than the hook wait is left alone; a reply no row names is never pinned; no state directory pins nothing; the route answers 200 for the pinned reply and 404 for a uuid neither held nor drawable; held replies keep 409 |
| `web/tests/test_chat_layer.py` | `mergePage` keeps a pinned message the next read no longer has |
| `web/tests/test_chat_pinned_ui.py` | Chromium: the reply behind the page is drawn at the bottom, reported, its row gone, and it stays after the thread is read again; it does not wait for an animation frame (a headless Chromium on a loaded machine may draw none): it scrolls with the page's own `scrollToBottom` until the reply is in view above the composer, and has the panel read the strip with `loadChatMarks` |
