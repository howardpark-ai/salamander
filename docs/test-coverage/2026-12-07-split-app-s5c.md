### `web/src/sala_web/app.py`: stop and send-now routes moved to `routes_stop.py` (Mon Dec 7th 2026)

Stage S5c of the split of `create_app`. The two handlers `stop_bang` (`POST /api/s/{pid:int}/stop`) and `send_now` (`POST /api/s/{pid:int}/send-now`) moved into the new `web/src/sala_web/routes_stop.py`, as `routes(st, settings, session, own_pane, bang_screen, readiness, stop_wait, send_now_window)`. `app.py` now splats that list where the two Route lines were (between `send` and the dialog routes), so the route order is unchanged. `logged("send-now", send_now)` is kept.

Moved (extracted by a script from `app.py`, not retyped): the two handlers, with their docstrings and comments.

Left in `create_app` and passed in as plain arguments (all defined before the splat, none rebound):
- `st`, `settings`: shared by every route group. `st.send_locks` is the lock the send, dialog and stop paths share, and `st.sent_now` is the send-now window's record, so these are the same objects and not copies.
- `session` (`_session`), `own_pane` (`_own_pane`), `bang_screen` (`_bang_screen`) and `readiness` (`_readiness`): used by the send group and the transcript routes too, so none moved.
- `stop_wait` and `send_now_window`: getters, `lambda: STOP_WAIT` and `lambda: SEND_NOW_WINDOW`, that read `app.py`'s two constants at each request. `test_bang_live.py` sets `app.STOP_WAIT` and `test_send_now.py` sets `app.SEND_NOW_WINDOW` with `monkeypatch.setattr`; a value passed at `create_app` time would ignore that, and the getters keep it working. No test was edited.

Needed no argument: `_err`, `_cross_origin` and `logged` are module-level in `apphelpers.py`.

The only text changes in the moved handlers are the renames the arguments need: `_session(` is `session(`, `_own_pane(` is `own_pane(`, `_bang_screen(` is `bang_screen(`, `_readiness(` is `readiness(`, `STOP_WAIT` is `stop_wait()` and `SEND_NOW_WINDOW` is `send_now_window()`. No helper was used by these two handlers alone.

Imports: `routes_stop.py` imports `asyncio`, `time`, `run_in_threadpool`, `sendnow` as `SN`, `tmuxio` as `T`, `transcript` as `TR`, and `_cross_origin`, `_err` and `logged` from `apphelpers`. It imports nothing from `app`, and creates no lock, cache, event or global. `app.py` drops its `sendnow as SN` import, which only `send_now` used; no test reads `app.SN`. The constants stay in `app.py` (the `chatthread.py` mention of `STOP_WAIT` is its own, unrelated).

Proof, run on the test machine:
- The route table of the app (type, path, methods, name, endpoint function name), built from `create_app` before and after with one script, is identical: 103 routes, an empty diff.
- `test_bang_live.py` and `test_send_now.py`, the two non-browser web test files that name these routes or constants: 89 passed.
- `tests/run.sh lane-subscription-codes neutral-defaults stackshotkey syntax neutral-install deploy` and `tests/suitemap.sh --check` pass.
- `ruff --select F821,F401` finds nothing in `routes_stop.py`; `app.py` has the same ten findings as origin/main.
- `app.py` went from 2044 to 1967 lines; `routes_stop.py` is 107 lines.

Not covered here: the browser-driven test files (`test_send_now_ui.py`, `test_waiting_ui.py`), which run only in CI.
