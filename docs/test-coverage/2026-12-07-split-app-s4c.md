### `web/src/sala_web/app.py`: page routes moved to `routes_pages.py`, no test change (Mon Dec 7th 2026)

Stage S4c of the split of `create_app`. The ten handlers that serve the page itself moved word for word into the new `web/src/sala_web/routes_pages.py`, as `routes(settings, owners, owned, _page)`. `app.py` now splats that list where the eleven Route lines were (28 routes, two lines being generators), so the route order is unchanged. The run is contiguous in the table, so one splat is enough.

How the group was chosen. Every Route and Mount in `create_app` was listed and classed. Page routes: the root and each view's path (`/`, `/overview` ... `/list`, `/s/{name}`), the old page under `/old`, the `/v3` redirects, `/terminal` and `/chat`. Left where they are, each for its own reason: the JSON API routes (`/api/*`), `AG.routes` and `AS.routes` (sign-in), the send, stop, dialog, outbox, spawn and wake routes (share the outbox and send state), the image routes, `/mockup` and `/op` (a redirect or a plain-text log with their own header modules, not pages), `/sessions` (a one-line redirect sitting in the middle of the API routes), `/manifest.webmanifest` and `/sw.js` (see below), and the `/static` Mount, which stays last.

Moved (non-blank lines, 48 of handler text): `index`, `session_page`, `index_v3`, `session_page_v3`, `index_old`, `session_page_old`, `old_root`, `to_root`, `chat_page` and `terminal_page`. They are small and used by nothing else in `create_app`.

Left in `create_app` and passed in as plain arguments: `owners` and `owned` (also the prefs, reads and shell routes), `settings`, and `_page`. `_page` fills a page of `static/` in and answers it. Only these handlers call it, but it reads the module constant `STATIC` and the page versions at each request, and tests patch `app.STATIC` after the app is built (`test_deploy.py`); a copy of it in the new module would read an `STATIC` of its own. `/manifest.webmanifest` and `/sw.js` read `STATIC` the same way and are not contiguous with the run, so they stay too.

`app.py` keeps `from . import wheresight as WS` with `# noqa: F401`, because `helpers_v3_shell.py`, `test_v3_names.py` and `test_addresses.py` patch `app.WS.note`. The patch reaches the moved code: it sets an attribute on the module object, and `routes_pages.py` calls `WS.note` through the same module.

The new module creates no lock, cache, event or global, and imports nothing from `app` (it takes `chat_session` from `config` and `wheresight` as a module).

Proof, run on the test machine:
- The route table of the app (type, path, methods, name, endpoint function name), built from `create_app` on origin/main and on this branch, is identical: 103 routes, an empty diff. Each run printed the `app.py` it loaded.
- A request (GET, HEAD and POST, redirects not followed) to each of 34 page paths (the views, `/s/` with an empty and a `%2F` name, `/?arg=`, `/old...`, `/v3...`, `/terminal`, `/chat`, and the neighbours `/api/chat`, `/sessions`, `/manifest.webmanifest`, `/sw.js`) through a test client on both trees: same status, `Location`, `Cache-Control` and body hash in all 102 requests.
- The lines removed from `app.py` are all in the module body (same indentation); the lines added are the import, the `WS` noqa and the splat.
- 1312 tests pass and 137 skip in 43 test files that read the pages (the files that open them, patch `STATIC` or `WS`, or read `app.py` as text: `test_usage_digest`, `test_shell_keylog`, `test_sleeping_sessions`, `test_display_name`, `test_colortool_wiring`, `test_addresses`, `test_chat_view_address`, `test_deploy`, `test_page_version`, `test_signin`, `test_owner`, `test_v3_shell` and others). The skips are the tests that need a browser, which stall on the test machine; CI runs them.
- `tests/run.sh lane-subscription-codes neutral-defaults stackshotkey syntax neutral-install deploy` and `tests/suitemap.sh --check` pass.
- `ruff --select F821,F401` finds nothing in `routes_pages.py` and the same ten unused imports in `app.py` as on origin/main.
- No test patches a moved name on `app`.
- `app.py` went from 2573 to 2501 lines; `routes_pages.py` is 95 lines.

Not covered here: the browser-driven test files, which run only in CI.
