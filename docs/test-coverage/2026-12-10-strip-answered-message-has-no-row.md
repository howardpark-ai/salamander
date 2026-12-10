### An answered message leaves the in-progress panel (Thu Dec 10th 2026)

Display only (the in-progress panel). A message whose work had all ended and whose answer was written stayed listed as "Arrived" until the page reported that exact reply drawn. A reply written while the owner was away, and scrolled past later, was never reported, so the row stood for a day.

**What moved**

1. `web/src/sala_web/stripproject.py`: a row with a written reply carries `answered` when nothing that grew from the message still runs (`_still_running` follows each work to the turn its end landed in and looks at what that turn launched).
2. `web/src/sala_web/stripsource.py`: the panel leaves answered rows out. `owed`, the replies the thread still has to show, is read from the same projection as before, answered rows included. A held reply (`answer-ready`) is unchanged.

**Tests** (`web/tests/test_strip_source.py`, all on made-up transcripts)

1. All work ended and the reply written, never drawn: no row, and `owed` still names the reply.
2. An acknowledgement written while the work runs, drawn: the row stays.
3. A reply that launches more work keeps the row until that work ends and is answered.
4. The same when the first of two ends launched it and the second end's reply is the newest.
5. An answered message does not come back as a closed row when it is a day old.

Older tests that asserted a listed "deliver-now" row for an answered message now assert none (`test_strip_source.py`, `test_chat_causal.py`, `test_chat_press.py`).

**A passed reply is not delivered late.** The thread appended every owed reply it could not reach to the bottom of its newest page, so an answer from hours earlier appeared under the latest messages once the page next asked. Now a reply after which the owner typed AND a newer reply was drawn is passed (`stripproject._passed_before`): no row, not in `owed`, never pinned, left in its place in history. If work grown from the message still runs, the row stays as "Working".

1. `test_chat_pinned.py`: a passed reply (marked, and released by his next message) has no row, is not owed, is not appended, keeps its place; a press on it is a 404. With nothing newer drawn it is still appended. The older pinned tests now use later turns he did not type, which is a reply that still waits.
2. `test_strip_source.py`: a passed reply that handed work on keeps a "Working" row while that work runs, and is not owed.
3. `test_strip_replay.py`: one replayed row, passed at that moment, is gone.
4. `test_chat_pinned_ui.py` (browser, CI): its filler turns are now ones he did not type.

**Not covered.** Work the reader does not count (a resumed agent, a message that names a board item) does not keep a row after the reply. A peer's reply that does not name the message's id still ends nothing.
