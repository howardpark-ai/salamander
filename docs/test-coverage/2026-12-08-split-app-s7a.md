### `web/src/sala_web/app.py`: the vouch loop and the ready-auto loop moved to `vouchloop.py` and `readyloop.py` (Tue Dec 8th 2026)

Stage S7a of the split of `app.py`. Two background loops left `create_app`, as they were, with only the renames the move forces. Nothing else moved: the send core, the outbox core and the lifespan stay in `app.py`. No lock, cache, event, thread or global was added, and the loops use the same `st` members as before (`vouch_paths`, `vouching`, `roles`, `vouch_stop`, `ready_marker`, `ready_stop`, `outbox`, `board`, `shutting_down`).

`web/src/sala_web/vouchloop.py`: `vouch_loop(st, settings)`, with its two helpers `_vouch_path` and `_vouch_targets` (they take `st` and `settings` as arguments). It reads only module-level names (`said_vouch` from `config.py`, `VCH.CYCLE_S`), so no getter was needed. `app.py`'s lifespan starts it as `asyncio.create_task(vouch_loop(st, settings))`.

`web/src/sala_web/readyloop.py`: `ready_loop(st, settings, chat_doc, ready_taps, reply_ref, enqueue, live_and_sleeping, tick_s)` returns the pair `(_ready_auto_tick, _ready_auto_loop)`. The answer gate's memo and its logged-error set (`gate_memo`, `gate_errors`) are made inside that call, one pair per app, as they were in `create_app`; `_ready_tapped` and `_ready_gate_open` moved with them and are used only here. The code moved at the same indent, with these renames: `_chat_doc`, `_ready_taps`, `_reply_ref`, `_enqueue` and `_live_and_sleeping` lose their leading underscore (they are the arguments), `ready_auto()` is the module-level `config.ready_auto`, and `READY_AUTO_TICK` is `tick_s()`.

Every name the two blocks read from the closure, from the code and not by guess:
- vouch: `st`, `settings`, `said_vouch`, `S`, `TR`, `VCH`, `log`, `time`, `asyncio`, `run_in_threadpool`. Only `st` and `settings` come from `create_app`; the rest are imports.
- ready: `st`, `settings` and the five helpers above come from `create_app`. `chat_session`, `owner_name`, `ready_auto`, `MO`, `RA`, `CT`, `OB`, `TZ`, `T`, `TR`, `Response`, `log`, `time`, `asyncio` and `run_in_threadpool` are imports; the helpers `_chat_doc`, `_ready_taps`, `_reply_ref`, `_enqueue` and `_live_and_sleeping` stay in `app.py` because the chat routes, the outbox routes and the ready-tap path use them too.

`READY_AUTO_TICK` stays in `app.py` and is passed as `lambda: READY_AUTO_TICK`, so `test_chat_ready_auto.py` still sets `app.READY_AUTO_TICK` and it takes effect at the next wait. No test was edited except one docstring. `app.state.ready_auto_tick` is still set, to the same tick.

The lifespan is unchanged in order and cancellation: prune, shell, sender task, vouch task, ready task; on stop `shutting_down`, `outbox_kick`, `vouch_stop`, `ready_stop`, then the ready task is cancelled and awaited, then the vouch task, then the sender. The only edit there is the vouch task's call (`vouch_loop(st, settings)`).

`app.py` lost the imports of `chatturns`, `readyauto`, `vouch`, `config.ready_auto` and `config.said_vouch` (no user left in `app.py`; no test reads them from `app`), and gained `readyloop` and `vouchloop`. Comments that named `app.py` for `_ready_auto_tick` were corrected in `readyauto.py`, `routes_chat.py` and the docstring of `test_chat_ready_auto.py`. Earlier stage notes were not touched.

Verification:
- The route table of the app (type, path, methods, name, endpoint function name), built from `create_app` before and after with one script, is identical: 103 routes, an empty diff.
- `ruff --select F401,F821` on `app.py` is 0 before and 0 after (five imports went unused with the move and were dropped); on `vouchloop.py` and `readyloop.py` it reports nothing.
- `tests/suitemap.sh --check` passes; the suites it names for the changed files (`lane-subscription-codes`, `neutral-defaults`, `stackshotkey`, `syntax`) pass.
- The non-browser web test files that run the loops or set what they read pass on the test box: `test_vouch`, `test_chat_ready_auto`, `test_chat_ready_hold`, `test_chat_ready_tap`, `test_chat_ready_tap_hidden`, `test_chat_ready_tap_view`, `test_chat_reply_line`, `test_chat_thread_tap`, `test_outbox_send`, `test_outbox`, `test_send_now`, `test_send_modbox`, `test_oplog`, `test_bang_live`, `test_shell_start`, `test_deploy` and `test_hosts` (the lifespan runs in every file that starts the app). Browser-driven files run only in CI.
- `app.py` went from 1500 to 1375 lines.
