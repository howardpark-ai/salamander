### The old page is gone: `/old` and `/old/<path>` answer a 302; one test deleted, nine test files ported or trimmed (Tue Dec 8th 2026)

All test paths are under `web/tests/`. After stages 2c to 2e no test opened the old page in a browser through a helper. This stage removes the page itself from the server: `/old` and `/old/<path>` (any depth, the query kept) answer a relative 302 to the same path without the prefix, the way `/v3` does (`to_root` in `routes_pages.py`). The old page's markup switches go with it: `{{pre}}` and its 12 uses in `index.html`, the `<!--v3link-->` row (`#v3-entry`) with its key `v3.entry.open` in both language tables, and the `UI === "old"` branch of `address.js` (`PRE`, `HOME`, the `plain` wrapper of `path`).

The marker, `OLD_VIEWS`, `old_url`, `CDP.old` and the `ui` argument of `open_app` had already gone (2c to 2e). No test file is deleted, so `tests/suites.map` is unchanged.

#### Deleted

| Test | What it covered | Where it lives now |
|---|---|---|
| `test_colortool_wiring.py::test_the_button_sits_last_in_the_side_panel_and_the_panel_opens_upward_fits_and_scrolls` (2 sizes) and its helpers `open_side`, `GEOMETRY` | on the old page: the color button last in the side panel's foot (`#side-colors`), the panel above it, inside the window, the Fields fold growing it upward and scrolling, Escape closing it | nowhere: the page hides that mount (`v3-menu.css`: `html[data-ui="v3"] #side-colors { display: none !important; }`), so the placement has no page to be measured on. The tool's own behavior (fold state, presets, saved list, reset) stays in the other tests of the file, which drive the button by script. The docstring's "Not covered" now says so |

#### Ported or trimmed

| File | Change | Coverage |
|---|---|---|
| `test_v3_shell.py` | `test_the_old_page_is_still_served_at_old_and_the_page_links_to_it_nowhere` replaced by `test_the_old_page_s_addresses_answer_a_302_to_the_page_s_own` (`/old`, `/old/`, `/old/overview` to `/`, `/`, `/overview`); `MOVED` gains 11 old addresses, so the redirect test also holds the relative `Location`, the query, a `%2F` name and a prefixed root; new `test_nothing_the_page_loads_links_to_the_old_page` (the page, every script it loads, `sw.js` and the manifest hold no link to the old page) and a test of its pattern | the "no link to old/ in `/`, `/overview`, `/s/x`" assertion is kept and widened to every script |
| `test_v3_bar.py` | the buttons-once test no longer fetches `/old/`: it compares the served page with `index.html` cut of its v3 blocks (and the chat boot script and home link, which the page drops with no chat session). The old-page count line (`len(old) - 1 + 3 + len(LIST_IDS)`) is now `len(plain) + 3 + len(LIST_IDS)` | same two checks: nothing is taken away from the markup, the bar adds three ids and the Session list its own |
| `test_chat_boot.py` | the block-is-the-only-difference test compares `/` with and without a chat session, with the home link (which v3 draws when a chat session is set) cut out of the one that has it | same assertion on the page that is served |
| `test_overview.py` | `test_sessions_overview_is_a_view_of_the_main_page` reads `/` and its `href="overview"`, `href="s/help-session"` | same links, no prefix |
| `test_scopes_brand.py` | the Get Help chip test reads `/` and `href="s/ui-helper"` | same three cases (absent, set, invalid) |
| `test_owner.py` | the four `/old/...` paths leave `GATED_GET` | the old pages' own 403 for a non-owner is gone with the page; `/old/<path>` is now an ungated redirect like `/v3/<path>`. The data routes stay gated |
| `test_home_link_ui.py` | `/old` and `/old/{rest:path}` move into `NOT_PAGES` (redirects) and the `/old` prefix entry goes | the check that every route is a page with a logo or a named non-page |
| `test_chat_retired_ui.py` | the old-page half of `test_chat_leads_into_the_session_s_own_view` (the chat view at `old/s/<name>`) is deleted; the spinner tests (busy, idle) and the no-sideways-scroll test open `/chat` instead of `old/s/<name>` | `/chat` is the chat view the same file's first test holds; "one spinner in every view" is also `test_v3_one_spinner_ui.py` |
| `test_v3_names_ui.py` | the sender-line test no longer opens the old page to read the owner's bubble: it holds that the bubble ends right of the pane's middle (was: within 0.5 px of the old page's); the load-time test no longer times the old page | loosened: the old page was the only reference for the exact bubble position |

Browser tests could not be run in this check (the non-browser files ran, the browser files are CI's). The ported browser tests above (`test_chat_retired_ui.py`, `test_v3_names_ui.py`, `test_colortool_wiring.py`) are the ones that wait for CI.

#### Fixed after the first CI run

Six tests read `index.html` as text for the `{{pre}}` placeholder the PR removed; each now expects the same markup with the prefix gone (`href="overview"` for `href="{{pre}}overview"`). Nothing is dropped or loosened: every other part of each pattern is unchanged.

| Test | Expectation now |
|---|---|
| `test_lane_details.py::test_the_page_has_the_pieces_once` | `<a id="ld-back" class="sp-btn" href="overview"` |
| `test_usage_ui.py::test_the_markup_has_the_tab_after_machines_its_panel_its_files_and_the_hash_registered_in_app_js` | the usage tab with `href="usage"` |
| `test_machines.py::test_the_page_has_the_third_tab_its_panel_its_files_and_the_hash_registered_in_app_js` | the machines tab with `href="machines"` |
| `test_search_ui.py::test_the_markup_has_the_box_in_the_sidebar_the_page_of_its_own_and_no_overview_tab` | the four tabs are `overview`, `schedules`, `machines`, `usage` (hrefs without the prefix) |
| `test_new_session.py::test_the_markup_and_the_rules_the_code_keeps` | `#side-new` links `href="new"` |
| `test_overview_actions.py::test_the_overview_head_has_reload_and_get_help` | Get Help link `href="s/{{help}}"` (`{{help}}` is a live placeholder and stays) |

`test_chat_retired_ui.py::test_a_working_chat_session_shows_the_spinner_every_session_shows` (desktop, phone) was a real mistake of the first version of this port, not a regression in the page: on `/chat` (the v3 page) the thread's own `#chat > .inflight` is `display: none` by design (`v3-work.css`), so its spinner measured 0 x 0. The page's spinner is the row `#v3-work .v3-work-spin` that `v3-work.js` puts between the thread and the composer. The test now waits for it and holds the same four things on it: drawn (width and height above 0), announced (`role="status"` on its row), the last thing of the thread (the row follows `#chat-pane` and sits right before `#composer`), and none drawn by the strip. The hidden `.inflight` is still waited for in the DOM. Not run: it is a browser test, so it waits for CI.

A search of `web/tests` and `web/src` for `{{pre}}`, `v3-entry`, `v3.entry.open` and `v3link` finds only these six files and `test_v3_shell.py`, which asserts they are absent.

#### Docs

`web/readme/045-the-account.md`, `046-the-owner.md`, `060-addresses.md` and `310-api.md` no longer say the old page is served; `web/README.md` is generated from them and is not edited here. Stale old-page comments elsewhere stay for stage P5.
