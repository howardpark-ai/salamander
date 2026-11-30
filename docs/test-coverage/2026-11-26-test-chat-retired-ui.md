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
