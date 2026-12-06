### `web/src/sala_web/app.py`: debug log routes moved to `routes_debug.py`, no test change (Mon Dec 7th 2026)

Stage S3c of the split of `create_app`. The two handlers behind `/api/debug/{kind}` (`post_debug`, which appends a posted batch of events to a temporary debug log, and `get_debug`, which returns the tail of one, with the timing log shown as a summary unless `raw=1`) moved word for word into the new `web/src/sala_web/routes_debug.py`, as `routes(st, owned)`. `app.py` now splats that list where the two Route lines were, so the route order is unchanged. The log objects and the write lock stay on the shared state (`st.debug_logs`, `st.debug_lock`); the new module creates no lock, cache, event or global.

Proof: the route table of the app (type, path, methods, name, endpoint), built before and after the move, is identical: 103 routes, an empty diff. The moved handler bodies, compared with the old text, differ in nothing.

Tests: nothing was added, changed or removed. No test patches or names the moved handlers; `test_timing_debug.py` reaches them only through the served routes and passes except its browser-driven mark test, which needs a real browser and is left to the CI run. The static suites that list `app.py` and `tests/suitemap.sh --check` pass.

Not covered here: the browser-driven checks, which run only in CI.
