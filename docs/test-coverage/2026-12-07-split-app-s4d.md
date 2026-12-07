### `web/src/sala_web/app.py`: spawn and wake routes moved to `routes_spawn.py`, one test line repointed (Mon Dec 7th 2026)

Stage S4d of the split of `create_app`. The eleven handlers of the New session form and the wake moved word for word into the new `web/src/sala_web/routes_spawn.py`, as `routes(st, settings, owners, owned, spawn_lanes, read_json_post)`. `app.py` now splats that list where the eleven Route lines were (the run is contiguous in the table), so the route order is unchanged.

Moved (non-blank lines, 228 of handler text; the indentation is unchanged because the handlers sit at the same depth inside `routes()`): `spawn_options`, `spawn_suggest`, `spawn_item`, `spawn_post`, `wake_post`, `spawn_projects`, `spawn_project_new`, `spawn_project_job`, `spawn_project_list`, `spawn_project_agent` and `spawn_status`, with the two helpers only they use, `lane_default` and `suggest_name`. Routes: `GET /api/spawn/options`, `/suggest`, `/status`, `/item`, `/projects`, `/project/job`; `POST /api/spawn/project`, `/project-list`, `/project-agent`, `/api/spawn` and `/api/wake`. The `owned(...)` wrapping and the methods on each Route line are as they were.

Left in `create_app` and passed in as plain arguments (all defined before the splat, none rebound):
- `st`, `settings`, `owners`, `owned`: shared by the other route groups.
- `read_json_post`: the JSON POST reader with its origin, type and size guards. `wake_post` and the project handlers use it, and so does `routes_item.py` (the color combos), so it stays. The comment above it (the form's project step) stays with it.
- `spawn_lanes`: it reads `dormant_lanes`, a closure of `create_app` that the shared state also holds, so a copy in the new module would not follow it.

Names the handlers read from `app.py`'s module globals: none. They use `SP`, `LN`, `IR`, `PP`, `S` and `OW` as module objects, the same objects `app.py` holds, so a test that patches an attribute (`A.SP.x`) reaches the moved code at request time. The new module creates no lock, cache, event or global (the spawn lock and the project jobs are `st.spawn_lock` and `st.project_jobs`), and imports nothing from `app` (`_err` and `_cross_origin` come from `apphelpers`).

`app.py` drops `import dataclasses` and `from . import projpick as PP`, which only the moved handlers used; no test reads either from `app`.

One test line repointed: `web/tests/test_sleeping_sessions.py` read `app.py` as text for `Route("/api/wake"` (in `test_the_readme_and_the_app_name_the_wake_route`); it now reads `routes_spawn.py`. No other test reads `app.py` for a moved route or patches a moved name on `app`.

Proof, run on the test machine:
- The route table of the app (type, path, methods, name, endpoint function name), built from `create_app` on origin/main and on this branch, is identical: 103 routes, an empty diff.
- 138 requests through a test client on both trees (the eleven routes as owner, as another account and with no identity; foreign origin, wrong content type, no body, a body over the limit, bad JSON, wrong values, missing session, a name that is not asleep, the wrong method; a stand-in for `sala` that records its argv and queues nothing, a fake stackshot on 127.0.0.1, no browser). Same status, headers and body in all of them. Status mix: 200 x16, 202 x9, 400 x47, 403 x28, 404 x12, 405 x14, 409 x2, 413 x3, 415 x5, 502 x2. The recorded `sala` argv lists are the same. The only differences are the git commit that `/api/config` reports (the copy's own) and the random prefix of the mandate file name.
- The lines removed from `app.py` all appear unchanged in `routes_spawn.py`; the lines added are the import and the splat.
- Test files that open these routes or read `app.py` as text: same pass, fail and skip counts on main and on the branch (browser tests skip, CI runs them).
- `tests/run.sh lane-subscription-codes neutral-defaults stackshotkey syntax neutral-install deploy` and `tests/suitemap.sh --check` pass.
- `ruff --select F821,F401` finds nothing in `routes_spawn.py`; `app.py` has the same ten findings as origin/main.
- `python -c "import sala_web.app, sala_web.routes_spawn"` works.
- `app.py` went from 2501 to 2246 lines; `routes_spawn.py` is 288 lines.

Not covered here: the browser-driven test files, which run only in CI; a second spawn while one is in flight (409 `busy`), which needs two requests at once and is held by `web/tests/test_new_session.py`.
