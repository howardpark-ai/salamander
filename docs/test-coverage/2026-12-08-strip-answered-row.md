### The strip's answered row: a shorter keep and an "answered, still working" label (Tue Dec 8th 2026)

Computed rows only (`SALA_WEB_STRIP_SOURCE=facts`). When a row opens, when it closes and the gate's facts (`open_at`, `digests`) do not change.

**What moved**

1. `stripproject.ANSWERED_KEEP` is 60 s (was 600 s). A closed row leaves the in-progress panel 60 s after the reply that closed it is drawn. `ARRIVED_KEEP` (2 hours) and the cap of 8 rows are as before.
2. `stripproject.Row.replied`: set on an open or working row when a reply of the message's own turn, written at or after the message, is drawn and is not void. The state stays `open` or `working`; the row closes on the digesting reply as before. `stripsource.shape` passes `replied: true` to the page only when it is set.
3. `app.js` (`chatBackRow`): a row whose own `state` is `working` and whose `replied` is true shows `chat.onit.workingReplied` ("Answered · still working" in English and a Korean wording) instead of `chat.onit.working`. An `open` row or a stored line with `replied` still reads "Working". The row, its order, its class and its press behavior are the same.
4. Comments and `web/readme/180-the-chat-session.md` say a minute, and the flag.

**Why the row is not closed by that reply.** A reply written while the work runs and labelled `pre-answer` is a hand-off. The delivery gate treats an open row before a reply as the reason the reply is a hand-off, so closing the row early would make the digesting reply count as a second answer. The flag only says so on the row.

**Measured.** In the chat session's live transcript, over 24 hours: 140 final replies, 6 labelled `answer`, 5 `pre-answer`, 129 unlabelled; 77 of them drawn (3, 2 and 72). The reply that was drawn while its row still read "working" was a `pre-answer`.

**Tests.** `web/tests/test_strip_answered_row.py` (new, 7 tests): the flag from the draw on and the states around it; no flag for a reply not drawn, void, written before the message, of another turn or of another uuid; states, answers and times equal with and without the flag's reply; the gate's `digests` and `open_at` equal; 59 s shown and 61 s gone; the row waits for the digesting reply; the source row carries `replied` only when set. `test_strip_project.py` and `test_strip_source.py`: the keep times of the 600 s cases moved to 60 s. `test_chat_onit_ui.py` (1 new, runs in CI): the label in English and Korean, and no label change for a plain, a stored or an arrived row.

**Not covered.** The page test builds the row with `chatBackRow` directly, not through a served facts-mode transcript; stored `sala motion` ready lines are still not drawn in facts mode.
