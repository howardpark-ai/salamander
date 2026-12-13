### The in-progress panel's rows and header number come from one list (Sun Dec 13th 2026)

Before: the header counted the rows whose state was not `closed` (a filter in the page) while the list drew every row, so a header of 1 sat above five rows, four of them finished (done board items kept for a day, answered lines). Now the server sends the rows and `count`, the length of that list; the page draws both and counts nothing itself. A finished row leaves the list at once.

**What moved**

1. `web/src/sala_web/panelrows.py` (new): `compute(lines, links, items)`, the one pure function behind the rows, then ONE sort-and-slice (`ROWS_MAX`, 8, newest first). `stripitems.py` is gone.
2. `stripproject.py`: the `closed` state, `ANSWERED_KEEP` and the aging of a line are gone; a line older than a day (`DAY`) still has no row, because the facts walk reads further back than that. `HANDOFF_AFTER` / `due_handoff` and the stuck rows are as they were.
3. `chatpage.assemble` returns `count` beside `motion`. `app.js` shows `count`; the late and red tones (`CHAT_LATE_HOURS`, `CHAT_RED_HOURS`, `chatBackTone`, `lateDot`) and their words (`chat.onit.late`, `chat.onit.answered`) are gone.

**Tests** (`web/tests/test_panel_rows.py` new; `test_strip_*.py`, `test_request_items.py`, `test_chat_onit.py`, `test_chat_group_words.py`, `test_chat_press.py`, `test_theme_contrast.py`; browser `test_chat_onit_ui.py`, `test_chat_strip_items_ui.py` and the three stand-ins that answer `api/chat`, which now add `count`)

- count equals the length of the list; a done or closed row is absent; the cap keeps the newest eight; answer-ready rows keep their order; and a replay of the failure (five rows, four finished: header 1, one row).
- No row is late or red whatever its age.
