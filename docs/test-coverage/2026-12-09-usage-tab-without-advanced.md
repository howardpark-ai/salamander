### The Usage analysis shows in the normal view (Wed Dec 9th 2026)

The Overview's Usage analysis (tab bar with the one tab, Reload, the panel) is drawn with Advanced off, for the owner's account. Everything else Advanced gates stays gated. No server change: `GET /api/usage` is read as before, and still answers `403` to an account that is not the owner.

**What moved**

1. `static/v3-advanced.js`: a gate state `when: "owner"` (shown with Advanced on, or for a page not marked `data-owner="0"`). Rows `overview-tabs`, `usage-panel` and `usage-view` use it. New element rows `agents-tab`, `schedules-tab`, `machines-tab`, `schedules-reload` and `machines-reload` (Advanced's) take the other tabs and their Reload out of the bar that now stays. `shown` and `closed` take the owner as a third argument; `home(on, owner)` names the tab the Overview opens on (`SalaV3Advanced.home()`).
2. `static/app.js`: `route` opens the Overview on `SalaV3Advanced.home()` when the address names no tab (Usage analysis with Advanced off for the owner, Agents otherwise); the tab list's arrow keys move among the tabs in the page.
3. The switch changing while the Overview's own address is open draws the Overview again, so it lands on the tab that is left.
4. `web/readme/046-the-owner.md`: one paragraph.

**Tests.**
- `web/tests/test_v3_advanced.py` (node, the `<gate-table>` block): `test_the_table_says_which_views_close...` (changed: `#usage` closes only when no owner is given), `test_the_usage_analysis_is_the_one_piece_the_owner_keeps_with_advanced_off` (new: which rows are `owner`, which stay `advanced`, the `shown` matrix for odd values, the views by owner), `test_the_overview_opens_on_usage_only_with_advanced_off_for_the_owner` (new: `home`), and the table-shape test takes the `owner` state and the new rows.
- `web/tests/test_v3_advanced_ui.py` (browser, 390 and 1280 px): Advanced off, the Overview has the Usage tab alone, the panel drawn inside the width, no Agents, Schedules or Machines tab, Reload or panel, no new sidebar entry and no Fleet tools; Advanced on, all four tabs and it opens on Agents; `/usage` opens with Advanced off and keeps its address; the switch off on the Agents tab lands on Usage analysis and on again brings Agents back; for a non-owner account the bar, the panel and `/usage` are absent and `/usage` is replaced.
- `web/tests/test_overview_actions.py` (browser, changed): the Reload and Get help check runs with the `advanced` fixture, since Reload is the Agents tab's and the page now opens on Usage analysis with Advanced off.

**Not covered.** The browser tests run in CI only. The inner Report, Explorer and Digest views are held by `test_usage_ui.py`, `test_usage_explorer_ui.py` and `test_usage_digest_ui.py`, which run with Advanced on; with it off the same code runs on the same panel, and only its visibility changed.
