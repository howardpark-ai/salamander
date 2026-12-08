### The computed strip no longer piles up Arrived rows: `stripfacts.py`, `stripproject.py`, `stripsource.py` (Tue Dec 8th 2026)

Behind `SALA_WEB_STRIP_SOURCE=facts` (default `stored`, unchanged; every switch stays as it was). Nothing changes with the switch off.

The defect, measured on the live session (counts and ages only): the panel showed 20 rows, 19 of them "arrived", aged 7.8 h to 23.8 h (kept for the 24 h `KEEP_OPEN`). The transcript is 322 MB; facts read the capped 24 MB window.

Cause, by count of the 19 arrived rows:
- 17: every reply of the digesting turn at or after the notice is the stub ("nothing to say", with or without the Stop hook footer). The projection took the first such reply as the row's answer, but the chat never draws a stub, and the causal rule (`chatcausal._candidates`) has nothing to draw for the turn. None of the 17 had a reply in the drawn log, none was in the causal draw set, and 12 had one such reply, 5 had two. Nothing could ever close them.
- 2: a reply with words that the causal rule does draw (in its draw set), not drawn yet because the page had not drawn it (ages over 8 h). They are genuine, but they sat for a day.
- Ruled out by the same counts: a reply in a later turn (0), a reply hidden by the gate (0 of the 17; their candidate set is empty), a reply outside the facts window or the causal reach (0; all 19 digesting turns are in the day facts and in the turns).

The fix:
- `stripfacts` marks a reply `void: true` when it has no words to draw (empty, or `chatkeep.is_stub`), the one place that decides it.
- `stripproject`: void replies are no answer. A digesting turn whose replies at or after the end are all void gives no row; a void reply before the end already did not count. A turn with a void and a real reply uses the real one.
- `ARRIVED_KEEP = 2 h`: an arrived row leaves that long after its answer was written (a row whose reply is drawn still closes and shows Answered for 10 minutes; the 24 h `KEEP_OPEN` on a message stays for the other states).
- `stripsource.ROWS_MAX = 8`: rows come newest first and at most 8.

Live data after the fix, computed in-process from the same files: 1 row (the one working row), 0 arrived; 84 of 280 replies in the facts are void.

Tests: `test_strip_project.py` (a reply with no words is no answer, 6 cases; a stub-only turn at every age; the 2 h boundary of an arrived row, one step either side; the 24 h aged close with a fresh answer), `test_strip_facts.py` (a stub reply, and a stub with a footer, is `void` and gives no row), `test_strip_source.py` (the 2 h leave through the page document; the cap of 8, newest first; the held answer test now holds inside the 2 h).
