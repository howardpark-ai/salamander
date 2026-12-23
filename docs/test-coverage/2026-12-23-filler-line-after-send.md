### The filler line after a send stays off the chat (2026-12-23)

Why: a turn that told the reader something with an interim `sala chat send` and then ended in `No response requested.` had that line drawn, counted and stored as a reply to the reader. Only an answer or urgent send covered a closing reply, and the empty-reply rules apply only to turns the reader did not start.

Rule: `chatkeep.is_filler` names the line (hidden markers, class label and Stop-hook footer aside). `chatstore._covered` stores it as a covered, sessions-only reply when the turn has any send, whatever its label; a message another session delivered into the turn does not undo that, a message the reader typed since does. A turn with no send draws it as before, so a missing answer stays visible.

Held in `web/tests/test_chat_view.py` (both labels, a delivered message before and after the send, the reconcile job's write, longer replies) and `test_unread_chat.py` (the count).
