### The reply after `sala motion ready` waits for the tap, and a tap is never silent: `web/tests/test_chat_ready_hold.py` (6 tests), `web/tests/test_chat_ready_row_tap_ui.py` (5 tests), `web/tests/test_chat_released.py` and `web/tests/test_chat_onit_ui.py` changed (Thu Dec 3rd 2026)

The cause: a tap on a ready row did nothing when no reply followed the line's ready time (a line added and marked ready after its answer was printed), because the page had no reply to open and said nothing. And a reply in a turn the owner started was already in the chat before the tap, so the tap had nothing to create.

New:
  - `test_chat_ready_hold.py` (no browser): the reply after an open ready line is out of `GET /api/chat/thread` also in the owner's own turn, on every read; a press lets it in; a reply printed before the ready time is not held; a done or dropped line holds nothing; two ready lines hold two replies, each let in by its own press; an undone press keeps the shown reply and the row is ready again; a press on a reply no ready row holds is refused.
  - `test_chat_ready_row_tap_ui.py` (phone width): a tap makes the held reply a lit bubble (peer's turn and owner's turn) and is logged; a tap on a row with no reply tied to it writes a line under the list and is logged, with no text of the row in the log.

Changed: `test_chat_released.py` and `test_chat_onit_ui.py`: an undo now leaves the shown reply in the chat (it took it out before), the stored time turns negative, and the help text says so.

Not covered, and why: the live page and the real `sala motion` command (the session's order of `ready` and its answer is the session's own).
