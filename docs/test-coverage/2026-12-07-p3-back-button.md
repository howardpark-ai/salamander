### The back button tests run on the default page (P3, Mon Dec 7th 2026)

The default page `/` is now the v3 page, and the old page (`/old`) is being removed. Each test of this group that still ran on the old page was
decided one by one: kept, ported to `/`, or deleted. Where v3 lacks the feature, the omission is written here and nothing was added to v3.
All paths are under `web/tests/`. Nothing in `conftest.py` was touched (`OLD_VIEWS`, `old_url` and `old_page` stay for a later phase).

Most of `test_back_button.py` already ran on `/` (its own `open_app` wrapper opens the v3 page, Advanced on) and carried no marker; those tests are
unchanged. Two tests carried the `old_page` marker.

#### test_back_button.py (was 49 cases, now 39): 1 ported, 1 deleted (10 cases), 1 helper call simplified

- `test_the_new_session_page_is_a_view_with_a_link_of_its_own_in_push_mode`: ported to `/`, marker dropped. The marker's comment said v3 has no New
  session view; that was true once and is not now: `new-view` is a row of the Advanced gate in `static/v3-advanced.js` (shown with Advanced on, and
  `/new` is routed by `static/address.js`), and `test_addresses_ui.py` already opens it on `/`. What changed in the test: the old sidebar's
  `#side-new` link is not drawn on v3 (`.side-top` is hidden by `v3-rail.css`), so the tap goes to `#v3-go-new`, the New session row of v3's
  Fleet tools group in the sidebar foot (its href is `new`). No assertion was weakened: the view is still entered by a real tap, shows
  `ns.open`, has the address `#new` (`/new`), adds one entry (position 2 after the Overview and the session), leaves no layer and no drawer, and
  Back returns to the session. The `advanced` fixture is not needed: `open_app` saves the Advanced switch itself for the v3 page.
- `test_a_link_in_a_reply_written_without_the_old_page_s_prefix_is_the_browser_s_and_opens_the_new_page` (2 widths x 5 links, 10 cases): deleted,
  old only. It checked that on the old page a reply link without the `old/` prefix is left to the browser (the root was the other page then). On `/`
  those links are sala's own, and the twin is `test_a_link_in_a_reply_to_sala_s_own_page_stays_in_sala`, which on `/` holds the same links
  (`#s=demo`, `{origin}/#s=demo`, `#sessions`, `{origin}/s/demo`, `overview`) to the sala rule, both widths, and the other-origin and other-path
  links to the browser's rule.
- `table()` no longer reads the module's `ON_V3` flag (always true for this file, whose `open_app` opens the v3 page): it returns the v3 row
  `#sp-table a[href='s/<name>']`. The import of `helpers_back_button as _hb` was removed with it (nothing else used it).

#### helpers_back_button.py: unchanged

The file still serves the old page (`ui="old/"` is the default of `open_app`, `ON_V3` picks the row and the ready check) for other test files that
call it without `ui=""` (`test_sidebar_header.py`, `test_sidebar_hover.py`, `test_sidebar_fixed_head.py`). Removing the old branches now would break
those files, which belong to other groups; they go with the old page's last user.

#### What the old page did that v3 lacks

- The sidebar's `#side-new` link (New session as a row of the sidebar's top): v3 has the same view but reaches it from the Fleet tools group
  (Advanced on) instead. With Advanced off, `/new` is not shown (the address is replaced), which the old page never did; the ported test runs with
  Advanced on, the only way an owner reaches the view.
- A reply link written without the `old/` prefix was the browser's on the old page; on v3 there is no such case, so there is nothing to port.
