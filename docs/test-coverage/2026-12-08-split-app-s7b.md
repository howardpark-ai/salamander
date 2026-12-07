### `web/src/sala_web/app.py`: send core moved to `sendcore.py` (Tue Dec 8th 2026)

Stage S7b of the split of `create_app`. The code that delivers a message to a session's pane moved into the new `web/src/sala_web/sendcore.py`, as `send_core(st, settings)`. A new module, not an existing one: no module held pane-send code, and `routes_send.py` is the route group, not the delivery.

Moved (extracted by a script from `app.py`, 249 lines, then compared line by line with what was removed: identical): `_duplicate`, `_box_refused`, `_log_cleared`, `_replace_box`, `_send_locked`, `NOT_SUBMITTED`, `_send_by_mod`, `_enter_by_mod`, `_mod_confirms`, `_answer_dialog`, `_paste_and_submit`, with their comments. They stay nested in `send_core`, at the same indent and with the same text, so they still call each other as they did. `send_core` returns `(duplicate, log_cleared, send_locked, answer_dialog, not_submitted)`, and `create_app` unpacks it, in the place the code stood, into the names it had (`_duplicate, _log_cleared, _send_locked, _answer_dialog, NOT_SUBMITTED`). The route lines (`routes_send.routes(...)`, `routes_outbox.routes(...)`) and the outbox helpers are untouched and receive the same functions as before.

Left in `app.py`, and why:
- `upload_path`: the outbox, stop, dialog and transcript routes use it; the send core never calls it (the send core receives the resolved `paths`). Moving it would have meant passing it back out.
- The outbox core (`_session_named` through `_release`, `_track`, `_outcome`, the outbox loop) and the lifespan: S7c. `_outcome` compares an error with `NOT_SUBMITTED`, so that string is returned out of `send_core` (one string, shared by identity of value, not a copy that could drift).
- `LINE_PATIENCE`, `TAKE_BACK_*`, `OUTBOX_*`, `STOP_WAIT`, `SEND_NOW_WINDOW`, `DUP_WINDOW`, `READY_AUTO_TICK`: none of them is read by the moved code, so no getter was needed and every test that sets them on `app` works as before.
- `st` (`st.cleared_log` is the only thing the core reads from it) and `settings` are passed in. `st.send_locks` and `st.shutting_down` are not used by the moved code; they stay in `AppState` and the outbox.

Needed no argument: `_err` and `log` come from `apphelpers.py`; `MOD_SEND_MAX`, `MOD_ENTER_WAIT` and `MOD_ENTER_POLL` come from `appconst.py`. No test patches the three `MOD_*` names, so they moved with the code; `app.py` no longer imports them.

Imports: `sendcore.py` imports `asyncio`, `time`, `Path`, `JSONResponse`, `Response`, `modbox`, `outbox`, `sessions`, `tmuxio`, `_err`, `log` and the three `MOD_*`. It imports nothing from `app` and makes no lock, cache, event or global. `app.py` gained `from . import sendcore as SND` and lost the three `MOD_*` imports. `ruff --select F821,F401` on both files: no finding, and no re-export was added.

Route table: built from `create_app` (a `Settings` in a temporary folder, `type(r).__name__`, path, sorted methods, name, endpoint name for each route) on origin/main and on this branch: identical, 103 routes, an empty diff.

Tests run (on the test host, none of them a browser test): `test_dialog`, `test_outbox_send`, `test_send_modbox`, `test_send`, `test_send_replace`, `test_send_fill`, `test_send_failure_words`, `test_sleeping_sessions`, `test_sleeper_transcript`, `test_bang_live`, `test_send_now`, `test_chat_ready_auto`, `test_chat_ready_tap`, `test_usage_digest`, `test_shell_keylog`: 605 passed. The static suites `lane-subscription-codes`, `neutral-defaults`, `stackshotkey`, `syntax`, `neutral-install` and `deploy` pass, and `tests/suitemap.sh --check` is ok. The three tests that read files as text (`test_usage_digest`, `test_shell_keylog`, `test_sleeping_sessions`) read nothing that moved; none was edited. Browser-driven tests run only in CI.

`app.py`: 1382 lines before, 1132 after. `sendcore.py`: 277 lines.
