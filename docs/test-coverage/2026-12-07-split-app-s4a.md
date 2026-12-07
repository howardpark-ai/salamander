### `web/src/sala_web/app.py`: read-only JSON API routes moved to `routes_reads.py`, no test change (Mon Dec 7th 2026)

Stage S4a of the split of `create_app`. Twelve handlers moved word for word into the new `web/src/sala_web/routes_reads.py`, as `routes(st, settings, owned, _live_and_sleeping, dormant_lanes, weekly_reset)`. `app.py` now splats that list where the twelve Route lines were, so the route order is unchanged.

How the group was chosen. Every Route in `create_app` was listed and each handler classed as a read-only GET or not. The routes from `/api/sessions` to `/api/usage/replies` are twelve GETs that return JSON, sit next to each other in the route list, and keep no state of their own: they read `st` and the settings. Moved (non-blank lines): `list_sessions` (9), `_overview_rows` (33, used only by `overview`), `overview` (4), `get_lane_names` (2), `get_quota` (2), `get_credit` (10), `get_spend` (20), `get_usage` (9), `get_usage_digest` (9), `get_usage_replies` (12), `get_schedules` (4), `get_machines` (4) and `get_harness` (4): 142 lines in all, plus the twelve Route lines. `/api/usage*` and `/api/schedules` accept `?fresh=1`, but the handler only passes the flag to the cache object in `st`; the handler itself starts nothing and owns nothing.

What stayed, and why:
- `get_search` (`/api/search`) stays: it holds the search gate (a lock) while it runs. It sits between this group and `get_lane` in the route list, so taking it would have meant a second splat.
- `get_lane` (`/api/lanes/{lane}`) stays with it, for the same reason of position.
- `_live_and_sleeping`, `dormant_lanes` and `weekly_reset` stay in `create_app` because other code uses them too (the send and outbox routes, the lane card code, the board item routes). They are passed in as plain arguments, as are `st`, `settings` and `owned` (the owner-only wrapper, defined after the handlers).
- Everything that sends, stops, streams, writes, owns a lock, cache or event, or starts a task (the stream and transcript routes are stage S4b).

The new module creates no lock, cache, event or global, and imports nothing from `app`. `app.py` dropped the four imports only these handlers used (`lanedays`, `machines`, `harness`, `usage_digest`). No test imports a moved name from `sala_web.app`, so nothing needed re-exporting.

Proof, run on the test machine:
- The route table of the app (type, path, methods, name, endpoint function name), built from `create_app` on origin/main and on this branch, is identical: 103 routes, an empty diff. Each run printed the `app.py` it loaded (the base copy and the branch copy).
- A script compared the lines removed from `app.py` with the module body: the 142 removed non-blank lines equal the module body line for line (after trimming indentation), and the only lines added to `app.py` are the import and the splat.
- 631 tests pass and 1 is skipped in 24 non-browser test files that read these routes (`test_chat_session_view`, `test_chat_thread_golden`, `test_hosts`, `test_harness`, `test_lane_subscription_codes`, `test_machines`, `test_owner`, `test_no_role_session`, `test_project_groups`, `test_overview`, `test_search_api`, `test_schedules_swr`, `test_shell_backend`, `test_send`, `test_side_grouping`, `test_spend`, `test_usage`, `test_usage_digest`, `test_turn_state`, `test_where_sight`, `test_usage_explorer`, `test_usage_count`, `test_v3_shell`, `test_wake_plan`). No test patches or names a moved handler or helper.
- `tests/suitemap.sh --check` and the static suites that list `app.py` (`lane-subscription-codes`, `neutral-defaults`, `stackshotkey`, `syntax`, `neutral-install`, `deploy`) pass.
- `ruff --select F821,F401` finds nothing in `routes_reads.py` and the same ten unused imports in `app.py` as on origin/main.
- `app.py` went from 2954 to 2795 lines; `routes_reads.py` is 189 lines.

Not covered here: the browser-driven test files that read these routes, which run only in CI, and the rest of the web test files, which CI runs in full.
