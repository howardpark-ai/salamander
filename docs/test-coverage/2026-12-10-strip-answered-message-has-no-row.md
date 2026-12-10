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

**Not covered.** Work the reader does not count (a resumed agent, a message that names a board item) does not keep a row after the reply. A peer's reply that does not name the message's id still ends nothing.
