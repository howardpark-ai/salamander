### A ready row is sent to the chat session without a tap, and an answered row leaves by itself: `web/tests/test_chat_ready_auto.py` new (35 collected tests; `conftest.py` turns the switch off for every other test) (Fri Dec 4th 2026)

The cause: the owner tapped every "Reply ready" row of the "In progress" list to have the session answer it, and a row the chat had already answered stayed on the list. The server now sends the tap's own turn when a row is ready and the session is idle (`readyauto.py`, `app.py` `_ready_auto_tick`), and `chatpage.answered` takes a row off when the chat answered it. The wrong versions this file keeps out: a turn typed into a busy session, a row sent twice (a second look, a restart, the owner's own tap), the newest row first, a send at a session that is gone, a row removed that nobody answered, and a switch that does not switch.

New (`test_chat_ready_auto.py`, the real app with the fake pane of `test_outbox_send.py`, the loop's look shortened to 0.1 s):
  - an idle session gets exactly the tap's turn (`outbox.ready_tap_text`), kept as a tap's turn so the row says "Waiting"; the item's board reference is in it as in a tap's;
  - a busy session gets nothing, not even a queued typing, until its turn ends, then the row goes in;
  - a row is sent once however many looks follow; a restart (the marker file on disk, a new object over it) sends nothing; a cancelled turn is not sent again; a row the owner tapped counts as sent and is marked;
  - the oldest ready row first, one at a time: the next only after the transcript shows the session read the turn before;
  - no session listed, a sleeping session or no chat session: nothing sent, nothing logged, the row not marked (it goes in when the session is back); a row ready before the marker file was made is left for the tap;
  - the marker: kept on disk, `since` fixed at the first look, keys forgotten after 14 days, a bounded file, a file that cannot be written still stops a second send in the run;
  - the answered row: a turn that started after the row was ready and ended with a reply, whose first message names the item (as a whole token) or holds the row's text, takes the row off the page at once and out of the motion file; the sender is never read (a person's turn and a delivered one give the same answer);
  - what stays: a longer or shorter id, a reply that alone names the item, a turn with no reply, a message from before the row was ready, words the row does not hold, a reference two rows share, and a line still working;
  - the switch (`SALA_WEB_READY_AUTO`, seven spellings) turns both off and is read on each look; the server's turn equals the page's `readyTapText` under node (skipped without node).

The first look straddling the switch (a tick that began on, read after it was turned off) once removed a row and once sent one; the tick now asks the switch again after its reads, and the file passes six runs in a row. A browser check of the panel is left to the CI's browser shard; this change touches no page file.
