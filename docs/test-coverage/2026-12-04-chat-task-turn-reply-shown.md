### The chat session shows the text reply of a turn a background task started: `web/tests/test_chat_task_rows.py`, `test_chat_thread.py`, `test_unread_chat.py`, changed (2026-12-04)

A turn started by a `<task-notification>` (no human line) gets no kept line, and its reply showed only when it opened with the owner's mark. The derived "reply ready" row (`chatpending.unmarked`) is made for the same reply, so the row could stand while the page held nothing. The two now ask one test (`chatturns.unmarked_words`): the final text reply of such a turn shows as any reply does, with no kept line and no kept count; the notice, the tool calls and the narration stay back.

Kept: `test_chat_task_rows.py` holds the shown reply (a user-line notice and a queued one, the narration before it still hidden, the ready row naming the same reply), and that a turn with no text reply or a reply that is only the mark stays hidden. `test_chat_thread.py` (the scenario, the endings, the paging and stream equality over them) and `test_unread_chat.py` (a shown reply counts as unread like any other, count equal to the view) carry the changed expectation. Another session's delivered turns, the board's and sala's keep their rules.

Not covered, and why: the browser drawing of the reply (it is an ordinary assistant message; no new page code).
