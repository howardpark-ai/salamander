### The move-list handoff after one day: `handoff.py` (Wed Dec 9th 2026)

A held (`answer-ready`) row that carries `due_handoff` files ONE board item for the owner's move list, from the web server's own loop, so it happens with no page open.

**What it does**

1. `handoff_loop` (started by the app's lifespan, like the said-vouch loop) reads the chat session's strip rows once a minute (`stripsource.rows`, the same facts the page reads) and gives them to `handoff.tick`.
2. For each due row not yet filed, `tick` posts a question through the board client (`client.py post question`, the call `contrib/question-board.py` makes), with the request id `handoff-<held reply uuid>`. The record of what was filed is `move-list-handoff.json` in sala's state folder (`{reply uuid: item id}`, atomic write), so a second tick and a restart file nothing again.
3. A failed post is not recorded. It is retried on a later tick, at most once per 10 minutes per row, and the failure line goes to the web log (`sala_web.handoff`). A record that cannot be written counts as not filed.
4. A reply that is drawn is gone from the strip, so nothing is filed for it; after it was filed nothing is refiled or closed (the client cannot update an item).
5. The setting `SALA_QUESTION_PROJECT` (the project page the item goes under, the one parked questions use) must be set; without it nothing is filed and the log says so once.

**Tests** (`web/tests/test_move_list_handoff.py`, a fake post, no network)

- Not due (held three hours): nothing filed, no state file.
- Due (held a day): one filing; a second tick and a much later one file nothing; the request id carries the reply uuid; the state file holds the item.
- Restart: an empty attempts dict with the same state file files nothing.
- A failed post: not recorded; no attempt inside 10 minutes; one at 10 minutes; the retry is recorded; the failure is in the log.
- A record that cannot be written: not counted, tried again after the wait.
- Six failed attempts for one row: no seventh, one log line saying so, other rows still tried.
- A drawn reply: nothing filed before the day; nothing more after the filing.
- The words (subject at most 80 characters, scope in front, no reply text (the item is mirrored to a public issue), where to press) and the client call's arguments, its stdout read, its refusal raised.

**Not covered.** The loop itself (its timing and the lifespan wiring) and a real board post are not run in a test. The filed item reaches the owner's move list through the strip and the board, so no separate chat notice code is added.
