### `web/src/sala_web/app.py`: send route moved to `routes_send.py` (Mon Dec 7th 2026)

Stage S5d of the split of `create_app`. The handler `send` (`POST /api/s/{pid:int}/send`, the chat message a page sends to a session) moved into the new `web/src/sala_web/routes_send.py`, as `routes(st, session, upload_path, duplicate, send_locked, line_patience)`. `app.py` now splats that list where the one Route line was (between the transcript routes and the stop routes), so the route order is unchanged. `logged("send", send)` is kept.

Moved (extracted by a script from `app.py`, not retyped): the `send` handler, with its comments.

Left in `create_app` and passed in as plain arguments (all defined before the splat, none rebound):
- `st`: shared by every route group. `st.send_locks`, `st.last_sent` and `st.typed_direct` are the same objects the outbox uses, not copies.
- `session` (`_session`) and `upload_path`: used by the stop, dialog and transcript routes and by the outbox too.
- `duplicate` (`_duplicate`) and `send_locked` (`_send_locked`): the outbox sends through `_send_locked` (its `_release`), and `_send_locked` calls `_send_by_mod`, `_answer_dialog`, `_paste_and_submit`, `_replace_box`, `_mod_confirms`, `_enter_by_mod`, `_box_refused` and `_log_cleared`, which the outbox (`_dialog_pass`, `_take_back`, `_outcome`) also uses or which only that tree uses. That whole tree stays in `app.py` for S5e, the outbox stage; no helper was used by the `send` handler alone.
- `line_patience`: a getter, `lambda: LINE_PATIENCE`, that reads `app.py`'s constant at each request, so a test that sets `app.LINE_PATIENCE` still takes effect. No test was edited.

Needed no argument: `_err`, `_cross_origin` and `logged` are module-level in `apphelpers.py`; `DUP_WINDOW` is imported by `routes_send.py` from `appconst.py`.

The only text changes in the moved handler are the renames the arguments need: `_session(` is `session(`, `_duplicate()` is `duplicate()`, `_send_locked(` is `send_locked(` (the continuation line of that call moved two spaces left to keep its alignment), and `LINE_PATIENCE` is `line_patience()`.

One comment elsewhere in `app.py`, in `manifest()`, was reworded (the product name in a parenthesis became "the login in front of the site") only to keep the public scan clean, because the move shifts that line and the scan's allow entry is tied to its old line number. No code changed there.

Imports: `routes_send.py` imports `asyncio`, `time`, `Request`, `Response`, `Route`, `tmuxio` as `T`, `DUP_WINDOW`, and `_cross_origin`, `_err` and `logged`. It imports nothing from `app`, and creates no lock, cache, event or global. `app.py` keeps its `DUP_WINDOW` import, now only a re-export that `test_send.py` reads (`A.DUP_WINDOW`).

Tests: none removed or edited. The non-browser web test files that post to this route or patch its constants (`test_send.py`, `test_send_replace.py`, `test_send_modbox.py`, `test_dialog.py`, `test_outbox_send.py`, `test_sleeping_sessions.py`, `test_sleeper_transcript.py`) all keep their coverage; the browser-driven files run only in CI.
