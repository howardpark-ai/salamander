### A strip row shows when the owner sent the request (Wed Dec 9th 2026)

With `SALA_WEB_STRIP_SOURCE=facts` the time at the end of a row of the "On it" panel was `at`, the moment the row entered its state (the last work end, the first drawn reply). A request sent minutes ago whose work had just ended read "just now" while its bubble in the thread read "5 min ago".

**What moved**

1. `stripproject.Row.sent` (new, default None): the time of his message. `project` sets it for each row it draws. The state calculation and `since` are not changed.
2. `stripsource.shape` adds `sent` (epoch seconds) next to `at`.
3. `app.js` `chatRowAt(m)` is `m.sent || m.at`; `paintBackRow` and `v3-strip.js` `timeOf` use it for the label, the tooltip and the exact line. A stored line has no `sent`, so it still shows when it was set. The label uses `relTime`, as the bubble's stamp does.
4. `web/readme/180-the-chat-session.md`: the computed row's shape and the time it shows.

The late and red tone of a row still follows `at` (its state age); it is not changed here.

**Tests.** `web/tests/test_strip_project.py` (1 new): a working row and a closed row carry `sent` equal to the message time while `since` is the state time. `web/tests/test_strip_source.py` (1 changed): the computed shape carries `sent`; a row with no `sent` has no key.

**Browser tests.** `web/tests/test_v3_strip_row_time_ui.py` (2 new): `test_a_v3_strip_row_shows_when_the_request_was_sent` and `test_a_back_rows_own_paint_shows_when_the_request_was_sent`. A row sent 5 minutes ago whose `at` is "just now" reads "5 min ago" (label and tooltip) in the v3 strip label and in the back row's own paint (`paintBackRow`); a row with no `sent` still reads its `at` ("2 hours ago").

**Not covered.** The late and red tone, which still follows `at`; and the label of a row after the minute's repaint (the new tests read the first paint).
