### The chat hides the reply `No response requested.` of a turn the owner did not start: `web/tests/test_chat_thread.py`, `web/tests/test_unread_chat.py`, `web/tests/test_chatpage.py` (Fri Dec 4th 2026)

Why: a peer or task turn answered with the bare stub drew an empty-looking line in the chat, raised an unread count and left nothing to read. `chatkeep.Keeper` now draws no message for a reply of a turn the owner did not start whose whole text, trimmed, is exactly `No response requested.` and which holds no other block (an image, a file), so the thread and the unread count (both read the Keeper) skip it; no derived "Reply ready" row exists since the every-reply change, and a test holds that the stub makes none.

Held: a peer turn answered with the stub (also with spaces and a newline around it) shows nothing in the thread and counts 0 with no latest reply, while another session still counts it; `No response requested. Thanks`, `no response requested.`, a text with no full stop, a text with more lines after the stub, a text with words before it and a marked stub still show and count; a reply to the owner's own message that is the stub still shows; the stub with an image or a document block beside it still shows and counts.

Not covered, and why: the page's drawing (no script or style changed); `sala chat log` (not on this base).
