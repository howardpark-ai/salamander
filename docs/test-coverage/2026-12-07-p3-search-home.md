### The search, home link and addresses tests run on the default page (P3, Mon Dec 7th 2026)

The default page `/` is now the v3 page, and the old page (`/old`) is being removed. Each test of this group that still ran on the old page was
decided one by one: kept, ported to `/`, or deleted. Where v3 lacks the feature, the omission is written here and nothing was added to v3.
All paths are under `web/tests/`. Nothing in `conftest.py` was touched.

#### test_home_link_ui.py: skipped

No test in the file is marked old page (no marker, no `pytestmark`), so nothing was changed.

#### test_addresses_ui.py: 1 case ported

- `test_a_link_of_before_opens_its_view_at_the_view_s_address`, case `#new` (was `/old/new`, `ns.open`): ported to `/`. v3 has the New session
  view (`new-view` in v3-advanced.js, shown with Advanced on; `/new` is routed to the v3 page). The case now expects the address `/new` and
  `document.body.classList.contains('new-open')`, and takes the `advanced` fixture for this case only. The other cases (`#s=`, `#sessions`,
  `#usage`, `#lane=api`, `#search?...`) already ran on `/` and stay.

#### test_search_ui.py (was 16 tests, now 15): 1 ported, 1 deleted

- `test_enter_in_the_box_opens_the_results_in_a_new_tab_and_the_page_stays_as_it_was`: deleted, old only. The old page's Enter opens the
  results in a new tab with `window.open`; v3's Enter shows the results in place and never calls `window.open`. The in place path is held by
  `test_where_a_new_window_would_leave_sala_the_search_opens_in_place` (phone and installed app) and
  `test_a_browser_that_blocks_the_new_tab_gets_the_search_in_place`, which now describe what v3 does for every width. Not covered on v3:
  the new tab itself, because v3 has none. The helpers `other_tab`, `tab_eval` and `tab_wait` were used only by this test and are removed.
- `test_the_overview_has_four_tabs_and_an_old_search_link_opens_the_page`: ported. It takes the `advanced` fixture, because the Overview's
  tab bar is drawn only with Advanced on, and the tab links are `overview`, `schedules`, `machines`, `usage` (no `old/` prefix). The
  assertions are unchanged.
- Six imports (`datetime`, `timezone`, `CWD`, `SID`, `transcript_file`, `TR`) that nothing in the file used any more are removed.
