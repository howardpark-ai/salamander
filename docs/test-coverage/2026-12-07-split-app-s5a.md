### `web/src/sala_web/app.py`: chat routes moved to `routes_chat.py` (Mon Dec 7th 2026)

Stage S5a of the split of `create_app`. The three chat handlers moved into the new `web/src/sala_web/routes_chat.py`, as `routes(st, settings, live_and_sleeping, ready_taps, chat_doc)`. `app.py` now splats that list where the three Route lines were (right after the pages group), so the route order is unchanged.

Moved (extracted by a script from `app.py`, not retyped): `api_chat` (`GET /api/chat`), `api_chat_rendered` (`POST /api/chat/rendered`, with its 403, 415, 413, 400, 404, 429 and 500 answers) and `api_chat_thread` (`GET /api/chat/thread`, with its nested `hold()`). The route list in `routes_chat.py` has the three Route lines as they were.

Left in `create_app` and passed in as plain arguments (all defined before the splat, none rebound):
- `st`, `settings`: shared by every route group. `api_chat_rendered` reads `st.rendered_rate` and `settings.sala_state_dir`; `api_chat_thread` reads `st.chat_cache`, `st.thread_cache` and `settings`.
- `live_and_sleeping` (`_live_and_sleeping`): used by `api_chat_thread`, and by other code in `app.py`.
- `ready_taps` (`_ready_taps`): used by `api_chat`, and by the outbox and the lifespan loop.
- `chat_doc` (`_chat_doc`): used by `api_chat`. It stays in `app.py` with `_is_open_ready_row`, because the lifespan loop `_ready_auto_tick` and `outbox_post` call them too.

The expected signature held; no other name was needed. The only text changes in the moved handlers are the three renames that passing the helpers as arguments needs: `_chat_doc(` is `chat_doc(`, `_ready_taps(` is `ready_taps(`, and `_live_and_sleeping` is `live_and_sleeping` (three lines).

Imports: `routes_chat.py` imports `CP`, `RN`, `CTH`, `MO`, `TR` and `TZ` as modules, `TAIL_N` from `appconst`, `_cross_origin` and `_err` from `apphelpers`, and `chat_session`, `owner_name` and `ready_auto` from `config`. It imports nothing from `app`, and creates no lock, cache, event or global. `app.py` drops `from . import chatrendered as RN`, `from . import chatthread as CTH` and `TAIL_N` from its `appconst` import, which only the moved handlers used; `CP` and `B` stay, because `_chat_doc` uses `CP.assemble` and `B.not_reached`. No test reads `RN`, `CTH` or `TAIL_N` from `app`.

No test line needed repointing.

Proof, run on the test machine:
- The route table of the app (type, path, methods, name, endpoint function name), built from `create_app` on origin/main and on this branch, is identical: 103 routes, an empty diff.
- 187 real requests over HTTP to a running app (the `served` fixture, a fake session with the sample transcript) on both trees, once with no chat session set and once with one set: `GET /api/chat`, `POST /api/chat` (405), `GET /api/chat/thread` with eleven query forms (none, `n`, a bad `n`, `before`, `after`, `around`, `entry`, two cursors at once, `replies`, a bad cursor) and `POST` (405), and `POST /api/chat/rendered` with a good report, a foreign origin, a wrong and a missing content type, bad JSON, a body nested 5000 deep, an empty object, a body over the cap, 500 items, a `GET`, and 70 good reports in a row to reach the rate cap. Same status, content type, cache header and body in all of them. Status mix of the 47 requests that are not the rate run: 200 x21, 400 x9, 403 x2, 404 x1, 405 x6, 413 x4, 415 x4. The rate run: 404 x70 with no session; with one, 200 x59 then 429 x11.
- The lines removed from `app.py` all appear unchanged in `routes_chat.py`, except the three renames above and the `TAIL_N` import line; the lines added are the import and the splat.
- 37 non-browser test files (every `test_chat_*.py`, `test_search_api.py`, and every file that names `/api/chat` or reads `app.py`; the `_ui` files run only in CI): 1439 passed on the branch. On origin/main the same files gave 1437 passed and 2 failed, both `test_chat_around.py::test_a_result_far_back_opens_there_and_scrolling_down_meets_the_live_end` (a scrolling test that drives a browser and flakes under load); run alone that file gave 12 passed and 1 failed on origin/main and 11 passed and 2 failed on the branch, so the failure is the base's and moves between runs. Every other file has equal counts.
- `tests/run.sh lane-subscription-codes neutral-defaults stackshotkey syntax neutral-install deploy` and `tests/suitemap.sh --check` pass; `suites.map` needed no line.
- `ruff --select F821,F401` finds nothing in `routes_chat.py`; `app.py` has the same ten findings as origin/main.
- `python -c "import sala_web.routes_chat, sala_web.app"` works.
- `app.py` went from 2246 to 2168 lines; `routes_chat.py` is 107 lines.

Not covered here: the browser-driven chat test files, which run only in CI.
