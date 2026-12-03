> Superseded (Thu Dec 3rd 2026): the released set, its route and `test_chat_released.py` were removed; see 2026-12-03-ready-tap.md.

### A ready reply released into the chat, kept on the server: `web/tests/test_chat_released.py`, `web/tests/test_chat_onit.py` (node) and `web/tests/test_chat_onit_ui.py` (browser), extended (Tue Dec 1st 2026)

Why: a press on a "Reply ready" row used to show its reply once, in place, and a refresh lost it. The press now posts to `POST /api/chat/released`; the server keeps a released set (reply uuid, per chat session) and the thread selector shows a released reply as a reply of the owner's own turn. The row turns gray with an Undo and goes on refresh.

Held (Python, `test_chat_released.py`): the set is per session, idempotent, keeps the first time, refuses bad names, survives a corrupt file, is capped (the oldest go first), is safe against concurrent writers, leaves no temporary file and has mode 600. The thread hides a held reply, shows a released one, hides it again after an undo, shows only the named reply, and still shows it after the transcript grows; the set is part of the cache key, and the before and after pages honor it. The route refuses a cross-origin request, a body that is not JSON, a body over 4 KB, bad fields, a session that is not the chat session and an uuid no ready line points at; a release and an undo are idempotent, two pages read the same state, an undo works after the row has gone, `released` is on the row, and the row is left out after the listing time.

Held (node, `test_chat_onit.py`): the press posts and then opens the reply; a refusal opens nothing and shows the failure note; the gray row has the "In chat" word and a real Undo button and no press of its own; a page's first answer hides rows already released, and a change of the set makes the thread read again. Words in both languages (Korean from code points).

Held (browser, CI only): a click puts the reply in the chat and the row turns gray with an Undo of at least 44 px; after a refresh the row is gone and the reply stays; Undo brings the row back and the reply leaves the chat; a second page open at the same time agrees.

Not covered, and why: the Korean wording's fit on a 320 px row (the 390 px screenshots stand for it); a click while the network is down (the failure note is held in node, not in a browser).
