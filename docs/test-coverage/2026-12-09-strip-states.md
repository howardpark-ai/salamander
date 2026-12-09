### The computed strip's states: deliver-now, answer-ready, delivered: `stripproject.py`, `stripsource.py`, `stripfacts.py` (Wed Dec 9th 2026)

Computed rows only (`SALA_WEB_STRIP_SOURCE=facts`, default `stored`, unchanged). With the default nothing the owner sees changes; the stored lines, their sweep and the tap are not touched.

**What moved**

1. `ARRIVED_KEEP` (2 h) is gone and so is the `arrived` state. A row whose reply is written and not drawn stays until the chat-rendered log says the reply was drawn.
2. Two states replace it, read from facts alone (his messages and the drawn replies), mirroring the gate of `chatcausal.py` (`readyauto.last_is_open`): `deliver-now` when the chat is free to draw the reply (the chat's last message is his, a pre-answer, or none), `answer-ready` when it is held (the last message is a drawn answer; his next message frees it). A message of his that sala sent (`sala: true`) is not his. A pre-answer is a reply written while some row was open just before it (`_open_before`, one pass, the same answer as `open_at`).
3. Delivered: a reply of the digesting turn is in the drawn log, and the row is gone at once. No "answered" line is kept (`closed` is left for a `deliver-now` row whose message is a day old: "aged", shown 60 s).
4. `Row.reply_head`: the reply's first 60 characters, NFC, white space folded to one line, cut at the last space when that leaves 30 characters or more, else at the character, with an ellipsis; a reply of 60 is whole, 61 is cut; none before a reply. `stripfacts` gives each non-void reply fact a `text` (its first 200 folded characters, label off).
5. `Row.due_handoff`: an `answer-ready` row whose reply was written 24 h or more ago (from the reply's time, not the row's last change). An `answer-ready` row does not age by his message (it would never reach 24 h of hold otherwise).
6. `stripsource.shape` passes `reply_head` and `due_handoff` only when set. `app.js` draws both new states like `arrived`; an unknown state still reads "Working". `v3-strip.js` does not read a row's state.

**Tests**

- `tests/test_strip_states.py` (new): each transition in order; held vs free (a drawn answer, a pre-answer, his message, a sala line); delivered only by the log (never drawn, another uuid, a draw dated after `now`, a log line with no uuid, a day later); no ARRIVED_KEEP; `reply_head` for ASCII, Korean (built with `chr()`), 60 and 61 characters, a word and a character cut, NFC, one line, a mark kept with its letter, none without a reply; `due_handoff` at 23:59:59 and 24:00:00, counted from the reply, never on `deliver-now`; the gate's open-row test equals `open_at` on a time grid; the shape; the page's state map.
- `tests/test_strip_project.py`, `test_strip_source.py`, `test_strip_replay.py`, `test_strip_answered_row.py`, `test_chat_causal.py`: the 2-hour rule and the old names moved (`arrived` is `deliver-now`; a drawn row is gone, not `closed`/`drawn`).
- `tests/test_strip_facts.py`: a reply fact's `text`.

**Not covered.** The page is not driven with a served computed panel of the new states (the state map is read as text). `due_handoff` has no reader yet. Chat notices are not touched.
