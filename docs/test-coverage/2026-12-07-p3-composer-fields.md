### The composer fit, explainer tooltip and field font size tests run on the default page (P3, Mon Dec 7th 2026)

The default page `/` is now the v3 page, and the old page (`/old`) is being removed. Each test of this group that still ran on the old page was
decided one by one: ported to `/`, narrowed to what v3 holds, or deleted. Nothing was added to v3, and nothing in `conftest.py` or a helper was
touched. All paths are under `web/tests/`. No file was deleted, so `suites.map` is unchanged, and no test function was removed.

The three files carried the `old_page` marker on single tests (`test_composer_fit.py` on 5, `test_field_font_size.py` on 3 test functions, 13 cases)
or as a file-wide `pytestmark` (`test_explainer_tooltips_ui.py`). Every marker and the comment that explained it is gone. Every selector the ported
tests use was looked up in `web/src/sala_web/static` (the one `index.html` both pages are served from, and the `v3-*` files).

#### test_composer_fit.py (7 tests, still 7): 3 ported, 1 ported with two assertions changed, 1 narrowed, 2 unchanged

Why the five marked tests failed on `/`: the shared shell code (`app.js` `fitShell`, `style.css`) is the same on both pages, so the numbers held, but
the tests read two old pieces. `#top`, the old title bar, is `display: none` on v3 (`v3-bar.css`), so its height is 0 and its top is not the app's top;
the bar is `#v3-bar`. And the old sidebar's fixed pieces (`#side-open`, the `.side-head` block, `#side-edge`, `body.side-peek`, `body.side-pin`) are
not drawn on v3 (`v3-rail.css`: `#side-open` and `#side-edge` are `display: none`; from 761 px the sidebar is `position: static`, docked in `#app`).

- `test_the_stylesheet_and_the_script_size_the_shell_from_the_visible_area`: unchanged, it reads text and was never marked.
- `test_the_composer_stays_on_the_screen_through_keyboard_paste_bars_and_a_stale_layout_viewport`: ported. `FIT` measures `#v3-bar` for the header
  height (was `#top`), and the closing check of the phone's drawer reads the fold button `#v3-side-fold` in the sidebar's head (was
  `#sidebar .toggle`, which v3 does not draw; the old one sat at the drawer's bottom). Every other assertion is as before.
- `test_the_shell_follows_the_visual_viewports_offset_on_ios`: ported. Only `#top` became `#v3-bar` in `IOS_BOXES`.
- `test_the_keyboard_drops_the_bottom_inset_on_ios`: unchanged, it already ran on `/`. Its `FIT` reads `#v3-bar` now.
- `test_the_wide_layouts_fixed_pieces_follow_the_visual_viewports_offset_on_ios`: narrowed and renamed
  `test_the_wide_layout_follows_the_visual_viewports_offset_on_ios`. What the old page did that v3 lacks: its toggle, header block and edge strip were
  `position: fixed` from the layout viewport's top and each had to be moved by the offset by hand (the `--fixed-top` rules), the sidebar peeked
  over the page (`side-peek`) and could be docked (`side-pin`), and the update banner pushed the block down. Dropped with them: the toggle, edge
  strip, peek, pin and banner checks. Kept, on what v3 has: the landscape page at offsets 150 and 40 and back to 0, where `#app`, `#v3-bar`, the
  sidebar and its head start at the offset (they sit in the flow of `#app`, which the offset moves), the sidebar is `static` and the edge strip is not
  drawn.
- `test_the_desktop_layout_is_unchanged`: ported, two assertions changed. The old sidebar was closed and fixed over the page (composer from x 0, a
  280 px fixed sidebar), so the test asserted the composer's left edge at 0 and the sidebar's `position: fixed`, width 280, display flex. On v3 the
  sidebar is docked beside the page, so the composer's left edge is not 0 and the sidebar is `static` at top 0. The shell height, the composer's and the
  row's bottoms, the 10 px padding and the resize to 600 px are as before.
- `test_the_timing_log_records_the_viewports`: ported, no change. It reads only ids both pages share (`#app`, `#composer`, `.compose-row`,
  `#model-line`, `#input`) and the recorder in `timing-debug.js`.

#### test_explainer_tooltips_ui.py (5 tests, 7 cases): all ported

The file was marked as a whole. Its two halves exist on v3:

- The three New session form tests (`test_a_mouse_resting_on_the_marker...`, `test_the_keyboard_focus_shows_the_box...`,
  `test_a_tap_shows_each_box_of_the_new_session_forms...`, two widths): ported. The form's markup (`#ns-form`, `.exp-help`, `#np-quick`, the
  `exp-ui-*` boxes) is the same in the shared page. They take the `advanced` fixture, because the New session view is shown only with Advanced on
  (`new-view` in `v3-advanced.js`; the `side-view` gate likewise for the Quick session form). The opening helper is unchanged: it clicks `#side-new`,
  which is in the page but not drawn on v3, the same way `test_side_sessions.py` opens the form.
- The two chat bar tests (`test_the_chat_bars_marker_answers_a_mouse_and_the_keyboard`, `test_a_tap_on_the_chat_bars_marker_...`, two widths):
  ported. They open the chat view of the v3 page through `open_strip(..., hash_="v3/chat")`, as `test_chat_onit_ui.py` does, and wait for the (?)
  button instead of `browser.settle(...)`, which stalls on v3 (the comment in `test_chat_onit_ui.py` says so).

#### test_field_font_size.py (13 marked cases, all ported)

Why they failed on `/`: v3 takes the Schedules, Machines and Usage panels (`#ov-schedules`, `#ov-usage` ...) out of the page while Advanced is off
(`GATE` in `v3-advanced.js`), so `#sc-sortsel` and the Usage explorer's fields were not in the DOM, and the old sidebar helpers were pointed at
`/old/`.

- `test_every_field_in_the_page_is_16px_whether_it_is_on_the_screen_or_not` (1280 and 390): ported; takes `advanced`. Assertions unchanged.
- `test_the_fields_a_view_draws_when_it_opens_are_16px_and_the_view_does_not_scroll_sideways` (five views, two widths): ported; takes `advanced`; the
  search page view opens through the helper with `ui=""` (the page at `/`, as `test_search_ui.py` does). The other views use helpers that already
  open `/`. Assertions unchanged.
- `test_the_cssom_check_finds_a_base_rule_wrapped_in_a_media_query_and_a_field_past_its_pane`: ported; takes `advanced`. Assertions unchanged.
- The unmarked tests of the file are unchanged. One import nothing used (`click`) is removed.

#### What was run

On the test machine: the three files compile, `ruff --select F821,F401` finds nothing in them, `tests/suitemap.sh --check` passes, and the two
tests that read text only (`test_the_stylesheet_and_the_script_size_the_shell_from_the_visible_area`,
`test_the_narrow_screen_patches_are_gone_and_keep_their_heights`) pass. The ported browser tests were not run here: they run in CI, and the ported
cases are read against the static files, not yet seen to pass in a browser.
