### A press on a "Reply ready" row or a done line's result stays on the chat view: `web/tests/test_chat_reply_ready_chat_view_ui.py` +3 tests (browser), `web/tests/test_chat_onit.py` changed (Wed Dec 2nd 2026)

> Superseded in part (Thu Dec 3rd 2026): `releaseReply` is gone; a ready row now sends a turn (2026-12-03-ready-tap.md). The done line's result press still opens `#chat`.

The cause: `releaseReply` and the done line's "View result" called `openAt`, which always went to `#s=<chat session>`, the plain view (every turn, a "message from ..." notice for the peer's message, the mark as written), although the reply had just been released into the chat view's thread. `openAt` now takes `chat: true` in its place argument from these two presses, and on `/v3` goes to `#chat` for the chat session; the focus is the one `openAt` already gives (the chat layer's `settleFocus` reads and lights the entry). Search, the overview and lane rows still pass no flag and keep the plain view.

New (`test_chat_reply_ready_chat_view_ui.py`, a headless Chromium at 390 x 844, CI only; the chat opened at `/v3/chat` with a peer-started turn whose reply is held back):
  - `test_a_press_on_a_reply_ready_row_ends_on_the_chat_view_with_the_reply_lit`: the reply is not in the thread before the press; after it the address is `/v3/chat`, the reply is in the thread and lit, and the thread has no `[for ` text and no "message from" notice.
  - `test_a_press_on_a_done_lines_result_ends_on_the_chat_view_with_the_reply_lit`: the same for the first list's "View result" button of a done line.
  - `test_the_plain_view_of_the_same_chat_does_show_the_peers_notice`: the same transcript at `/v3/s/<name>` does show the "message from" notice, so the two checks above can fail.

Changed: `test_chat_onit.py` (node) `test_a_press_on_a_ready_row_...`: `openAt` is now called with `{pos, session, chat: true}`.

Not covered, and why: the old page (`/old/`), where `#chat` names no view and the session's own address is the chat view, so `openAt` is unchanged there; Search results opening the plain view (`test_chat_layer_ui.py` and `test_chat_around.py` call `openAt` with no flag and still pass); the lit reply's exact scroll position (the existing Search focus tests hold it).
