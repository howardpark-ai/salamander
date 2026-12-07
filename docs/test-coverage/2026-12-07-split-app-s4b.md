### `web/src/sala_web/app.py`: transcript and stream routes moved to `routes_transcript.py`, no test change (Mon Dec 7th 2026)

Stage S4b of the split of `create_app`. Three handlers and the four helpers only they use moved word for word into the new `web/src/sala_web/routes_transcript.py`, as `routes(st, settings, _session, _own_pane, _bang_screen, page_versions)`. `app.py` now splats that list where the three Route lines were, so the route order is unchanged.

Moved (non-blank lines, 208 in all), each used by nothing else in `create_app`:
- `get_transcript` (`/api/s/{pid}/transcript`), `get_sleeper_transcript` (`/api/sleeping/{name}/transcript`) and `stream` (`/api/s/{pid}/stream`, with its nested `ev` and `gen`).
- `_transcript_reply`: called by the two transcript handlers only.
- `_is_chat` and `_keeps_back`: called by `_transcript_reply`, `_chat_transcript_reply` and `stream` only.
- `_chat_transcript_reply`: called by `_transcript_reply` only.

Left in `create_app` and passed in as plain arguments, because other groups use them too:
- `_session` (also the send, dialog, stop and send-now handlers), `_own_pane` (also the dialog, send, outbox and stop handlers), `_bang_screen` (also the stop handler) and `page_versions` (also the page and config handlers).
- `st` and `settings` are passed as they are. The module reads `st.shutting_down` and `st.outbox` and keeps no state of its own.

Left in `app.py` unchanged: the image routes (`/api/image`, `/api/file-image`, `/api/md-image`), send, stop, dialog and the outbox routes, which are not this stage.

The new module creates no lock, cache, event or global, and imports nothing from `app`. Constants and helpers come from `appconst`, `apphelpers` and `config`, as `routes_reads.py` and `routes_upload.py` do. `app.py` dropped the imports only these handlers used (`StreamingResponse`, `chatkeep`, `LIVE_EVERY`, `LIVE_LOOK_EVERY`). `SSE_RETRY_MS` is no longer used in `app.py` either, but `test_deploy.py` and `test_hosts.py` read it as `A.SSE_RETRY_MS`, so it stays imported with `# noqa: F401`.

Proof, run on the test machine:
- The route table of the app (type, path, methods, name, endpoint function name), built from `create_app` on origin/main and on this branch, is identical: 103 routes, an empty diff. Each run printed the `app.py` it loaded (the base copy and the branch copy).
- The 208 non-blank lines of the module body equal the non-blank lines removed from `app.py` (same indentation), and the only other lines removed are the dropped imports and the three Route lines. The lines added to `app.py` are one import and the splat.
- 506 tests pass and 1 fails in 20 test files that read the moved routes (`test_bang_live`, `test_chatkeep`, `test_chat_around`, `test_chat_link_cards`, `test_chat_older`, `test_chat_ready_tap_view`, `test_chat_thread_golden`, `test_chat_view_address`, `test_deploy`, `test_hosts`, `test_hide_sleeping`, `test_sleeper_transcript`, `test_sleeping_sessions`, `test_signin`, `test_chat_session_view`, `test_transcript_images`, `test_outbox`, `test_turn_state`, `test_send`, `test_chat_search_hit`). The one failure, `test_chat_around.py::test_a_result_far_back_opens_there_and_scrolling_down_meets_the_live_end` (a browser scroll test), fails the same way on origin/main (there both of its parametrized cases failed).
- `tests/suitemap.sh --check` and the static suites that list `app.py` (`lane-subscription-codes`, `neutral-defaults`, `stackshotkey`, `syntax`, `neutral-install`, `deploy`) pass.
- `ruff --select F821,F401` finds nothing in `routes_transcript.py` and the same ten unused imports in `app.py` as on origin/main. `sala_web.routes_transcript` imports alone in a fresh interpreter.
- No test patches or names a moved handler or helper.
- `app.py` went from 2795 to 2573 lines; `routes_transcript.py` is 254 lines.

Not covered here: the browser-driven test files that read these routes, which run only in CI, and the rest of the web test files, which CI runs in full.
