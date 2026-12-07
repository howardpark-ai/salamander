### `web/src/sala_web/app.py`: outbox routes moved to `routes_outbox.py` (Mon Dec 7th 2026)

Stage S5e of the split of `create_app`. The four outbox handlers moved into the new `web/src/sala_web/routes_outbox.py`, as `routes(st, settings, upload_path, session_named, message_view, enqueue, reply_ref, readiness, release, track, box_kept, box_emptied, own_pane, answer_dialog, log_cleared, is_open_ready_row, take_back_wait, take_back_line_wait, take_back_line_poll, line_patience)`. `app.py` splats that list where the four Route lines were (after the dialog routes, before the image routes), so the route order is unchanged. `logged("outbox", ...)` is kept on the three POST routes.

Moved (extracted by line range from `app.py`, not retyped):
- the handlers `outbox_get` (`GET /api/outbox/{name}`), `outbox_post` (`POST /api/outbox/{name}`), `outbox_cancel` (`.../{mid}/cancel`) and `outbox_edit` (`.../{mid}/edit`);
- the helpers only these four use: `_outbox_name`, `_text_and_uploads`, `_dialog_pass`, `_forget_sent`, `_too_late`, `_busy`, `_pane_busy_why`, `_watch_take_back`, `_same_run`, `_typed_lately`, `_unshown` and `_take_back`.

Left in `create_app` and passed in as plain arguments (all defined before the splat, none rebound):
- `st` and `settings`: shared by every route group. `st.outbox`, `st.send_locks`, `st.last_sent` and `st.typed_direct` are the same objects the sender uses, not copies.
- `upload_path`.
- `session_named` (`_session_named`) and `message_view` (`_view`): the sender and the ready-tap path use them too. (`message_view`, not `view`, because the handlers have a local `view`.)
- `enqueue` (`_enqueue`) and `reply_ref` (`_reply_ref`): `_ready_auto_tick` and the ready-tap path use them as well as the POST handlers.
- `readiness`, `release`, `track`, `box_kept`, `box_emptied`: the sender (`outbox_loop`, `_pump_name`) owns them; `readiness` is also passed to the stop routes. The take-back calls `track` and `release(..., locked=True)` and the edit path calls `readiness`, `box_kept`, `box_emptied` and `log_cleared`.
- `own_pane`, `answer_dialog` and `log_cleared`: the send path (`_send_locked`, `_replace_box`) uses them; they stay with it.
- `is_open_ready_row`: no other user, but it calls `_chat_doc`, which the chat routes share, so it was left where it is.
- `_ready_taps`, `_settle_taps`, `_reply_ref` and `_enqueue` stay: the chat routes and the sender call them.
- The sender (`_release`, `_track`, `_pump_name`, `_pump_all`, `outbox_loop`) and the lifespan task that starts it are not touched.

Constants that tests set on `app` are passed as getters, read at each use: `take_back_wait` (`lambda: TAKE_BACK_WAIT`), `take_back_line_wait` (`TAKE_BACK_LINE_WAIT`), `take_back_line_poll` (`TAKE_BACK_LINE_POLL`) and `line_patience` (`LINE_PATIENCE`). So a test that sets `app.TAKE_BACK_WAIT` and the others still takes effect; no test was edited. `OUTBOX_TICK`, `OUTBOX_GAP` and `OUTBOX_GIVE_UP` are read by the sender only and stay in `app.py`.

Four message strings were used by the take-back only and by nothing that stays: `TAKE_BACK_UNCONFIRMED`, `TAKE_BACK_UNREAD`, `TAKE_BACK_STILL_THERE` and `TAKE_BACK_STRAY`. They moved, text unchanged, from `app.py` to `appconst.py`, and `routes_outbox.py` imports them from there. No test or other file reads them.

Needed no argument: `_err`, `_cross_origin`, `logged` and `log` are module-level in `apphelpers.py`.

The only text changes in the moved code are the renames the arguments need: `_session_named(` is `session_named(`, `_view(` is `message_view(`, `_enqueue(` is `enqueue(`, and likewise `_reply_ref`, `_readiness`, `_release`, `_track`, `_box_kept`, `_box_emptied`, `_own_pane`, `_answer_dialog`, `_log_cleared` and `_is_open_ready_row` lose their leading underscore; `TAKE_BACK_WAIT`, `TAKE_BACK_LINE_WAIT`, `TAKE_BACK_LINE_POLL` and `LINE_PATIENCE` in code became calls of their getters. Names in docstrings and comments were left as they were.

Imports: `routes_outbox.py` imports `asyncio`, `re`, `time`, `Path`, `run_in_threadpool`, `Request`, `JSONResponse`, `Response`, `Route`, the modules `outbox`, `sessions`, `tmuxio` and `transcript`, the four strings from `appconst.py`, and `_cross_origin`, `_err`, `log` and `logged` from `apphelpers.py`. It imports nothing from `app`, and creates no lock, cache, event or global. In `app.py` the `logged` import was dropped (it had no user left; no test reads it from there), so the count of unused imports in `app.py` (`ruff --select F401`) is unchanged at 11, all of them re-exports and imports that were there before.

Tests: none removed or edited, and none reads `app.py` as text for the moved code. The non-browser web test files that post to these routes or set their constants (`test_outbox.py`, `test_outbox_send.py`, `test_send_now.py`, `test_chat_ready_tap.py`, `test_chat_ready_auto.py`, `test_chat_reply_line.py`, `test_chat_ready_tap_view.py`) keep their coverage; the browser-driven files run only in CI.
