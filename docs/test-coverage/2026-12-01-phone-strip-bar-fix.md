### A phone's saved view is read under a new key, and the bar's three buttons share one center: `web/tests/test_v3_bar_ui.py` +2 tests (browser), `web/tests/test_chat_boot.py`, `test_chat_boot_ui.py`, `test_back_button.py` changed (Tue Dec 1st 2026)

The cause: a phone or the installed app that last saved the plain chat view (`#s=<chat session>`, which is what the chat view was before it had its own address) reopened on it at every bare `/v3`, and the plain view has no strip, so the plain view was saved again and the phone never healed. The saved view is now kept under `salaweb.lastView3`, so the old value is never read; a launch with no saved view opens the chat view, and a plain view chosen later is remembered as before. Second, on a touch screen the page's own 44 px minimum height made the Shell button taller than Reload and the menu button (36 px), so its center sat 4 px lower; the bar's rule now holds it at 36 px, with the 44 px tap area still drawn by `::after`.

New (`test_v3_bar_ui.py`, a headless Chromium, CI only):
  - `test_a_phone_that_saved_the_plain_chat_session_under_the_old_key_opens_the_chat_view_with_its_strip`: at 390 px with touch, `localStorage["salaweb.lastView"]` holds `#s=<chat session>`; a bare `/v3` shows the strip (two tabs, `v3-nostrip` off).
  - `test_on_a_touch_phone_the_shell_reload_and_menu_buttons_share_one_vertical_center`: with touch emulated, the centers of `#shell-btn`, `#menu-reload` and `#top-menu-btn` are within 1 px, and the Shell button's `::after` tap area is 44 px or more.

Changed: `test_chat_boot.py` holds the new key in both files and that the old key is read by neither; `test_chat_boot_ui.py`, `test_back_button.py` and the page stub in `test_chat_boot.py` write and read the new key.

Not covered, and why: a real phone's stored value from before the change (the old-key test sets it by script in a fresh profile).
