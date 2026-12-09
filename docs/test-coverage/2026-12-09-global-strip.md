### The strip in the app shell: Your move and On it on every page: `app.js`, `v3-bar.js`, `v3-rail.css`, `chatanswer.css` (Wed Dec 9th 2026)

The pinned bar of the strip (`#chat-strip-wait`) was drawn only while the chat session was the open session. It is now drawn on every page (Overview, Search, the harness, a session's plain view, the chat) while a chat session is set, from the one `GET /api/chat` read the page already makes. The kept-back switch (`#chat-strip`) stays the chat view's own.

**What moved**

1. `paintChatWait` hides the bar by `chatEntryOn()` alone (it was `chatSelected() && chatEntryOn()`); `chatSync` paints the strip whenever the entry is on and sets `v3-nostrip` on the bar only when no chat session is set. `v3-bar.js` no longer watches `#chat-pane`.
2. A row of On it with no press of its own opens the chat view from another page (`chatGoChat`); the answer-ready press does the same after `POST /api/chat/press` succeeds. A title of Your move already raised `v3:open-item` (the item's sheet over the page).
3. On a phone the sala logo of the non-chat pages is its icon alone (still the 44 px link to the chat) while the bar has the strip (`v3-rail.css`), so the phone bar stays one row. `chatanswer.css` rules for the strip's rows no longer need `body.chat-session`.

**Tests**

- `web/tests/test_v3_global_strip_ui.py` (new, browser): the Overview, Search and the harness show the same tab words and rows as the chat view for the same answer (desktop, 412 and 360 px); the strip follows one `api/chat` read (the read count is 1 for a change); a press on a On it row from the Overview opens the chat view and closes the list (desktop, phone); a Your move title opens the item sheet over Search; the answer-ready press posts its uuid and opens the chat view; the phone bar is one row (every control on one centre line, tabs between the drawer's button and the buttons, no sideways scroll) at 320, 360, 390 and 412 px on the Overview and Search with Advanced off and on; the menu opens and the Shell button is on the bar beside the strip, light and dark.
- `web/tests/test_v3_bar.py`: the node test of the pane observer is replaced by one that the script watches no pane and sets no class.
- `web/tests/test_v3_bar_ui.py`: the "buttons alone" test now runs with no chat session set (`open_at(..., chat=None)`).
- `web/tests/test_chat_session_view.py`, `test_chat_group_words.py`, `test_chat_onit_ui.py`, `test_chat_wait_pin_ui.py`: the lines that said another session has no pinned bar now say it has the bar's tabs and no kept-back switch; the "rule never reaches that session" check is gone with the rule's scope.

**Not covered.** The harness page and the Overview's other tabs are held by their shared body class, not one test each. The open-list panel on a phone width of 320 px is not measured (the closed bar is).
