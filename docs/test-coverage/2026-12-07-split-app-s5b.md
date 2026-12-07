### `web/src/sala_web/app.py`: dialog routes moved to `routes_dialog.py` (Mon Dec 7th 2026)

Stage S5b of the split of `create_app`. The two dialog handlers moved into the new `web/src/sala_web/routes_dialog.py`, as `routes(st, settings, session, own_pane)`. `app.py` now splats that list where the two Route lines were (between `send-now` and the outbox routes), so the route order is unchanged.

Moved (extracted by a script from `app.py`, not retyped): `get_dialog` (`GET /api/s/{pid:int}/dialog`, with its `?name=` lookup of a pane for a window that has no registry row) and `post_dialog` (`POST`, a choice or a multi-select answer, under `st.send_locks[pane]`, the same lock `send` takes). The route list in `routes_dialog.py` has the two Route lines as they were, with `logged("dialog", post_dialog)` kept.

Left in `create_app` and passed in as plain arguments (both defined before the splat, none rebound):
- `st`, `settings`: shared by every route group. `post_dialog` takes `st.send_locks`, the lock the send path also uses, so it is the same lock object and not a copy.
- `session` (`_session`) and `own_pane` (`_own_pane`): used by the transcript routes and the send group too.

Needed no argument: `logged`, `_err` and `_cross_origin` are module-level in `apphelpers.py` (as `routes_chat.py` already imports `_err` and `_cross_origin` from there), and `SESSION_NAME_RE` is in `config.py`. The only text changes in the moved handlers are the two renames the arguments need: `_session(` is `session(` and `_own_pane(` is `own_pane(`. No helper was used by these two handlers alone.

Imports: `routes_dialog.py` imports `asyncio`, `sessions` as `S`, `tmuxio` as `T`, `_cross_origin`, `_err` and `logged` from `apphelpers`, and `SESSION_NAME_RE` from `config`. It imports nothing from `app`, and creates no lock, cache, event or global. `app.py` drops `SESSION_NAME_RE` from its `config` import, which only `get_dialog` used. `T`, `S`, `logged` and `_cross_origin` stay, because other handlers use them. No test reads `SESSION_NAME_RE` from `app`, and none patches or names `get_dialog` or `post_dialog`.

No test line needed repointing.

Proof, run on the test machine:
- The route table of the app (type, path, methods, name, endpoint function name), built from `create_app` on origin/main and on this branch with one script, is identical: 103 routes, an empty diff.
- 20 non-browser web test files that name the dialog (`test_dialog.py`, `test_question_card.py`, `test_choice_window_card.py`, `test_v3_choice.py`, the send, outbox and chat files, and others; none is a `_ui` file): 808 passed, 2 skipped on this branch. On origin/main's package the same files gave 806 passed, 2 skipped and 2 failed (`test_md_rules.py` and `test_colortool_wiring.py`), which read repo files next to the package and found none in the bare copy of origin/main's `sala_web` the run used; those two pass on the branch.
- `tests/run.sh lane-subscription-codes neutral-defaults stackshotkey syntax neutral-install deploy` and `tests/suitemap.sh --check` pass; `suites.map` needed no line.
- `ruff --select F821,F401` finds nothing in `routes_dialog.py`; `app.py` has the same ten findings as origin/main.
- `app.py` went from 2168 to 2044 lines; `routes_dialog.py` is 150 lines.

Not covered here: the browser-driven test files, which run only in CI.
