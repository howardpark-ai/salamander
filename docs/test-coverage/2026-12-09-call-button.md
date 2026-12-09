### A call button on the v3 bar inside the Android app (Wed Dec 9th 2026)

Inside the Android app (where `window.salaApp`, the app's bridge, exists) the v3 bar has a call button, the first of the right-hand buttons and left of Shell. A browser has no bridge and never draws it. The button does not depend on Advanced or on the owner. A tap posts the one message `{"type":"call"}` to the bridge. No server change.

**What moved**

1. `static/v3-bar.js`: with `window.salaApp` set, builds `#call-btn` (a phone icon, label from the `v3.bar.call` key), prepends it to `#v3-bar-end` and adds `v3-has-call` to the bar.
2. `static/v3-bar.css`: the button's rules next to Shell's (36 px square, 44 px tap area by `::after`, colors from the page's variables). `v3-has-call` raises `--v3-fixed` to 156 px so the tabs' column keeps its floor on a narrow screen.
   `static/v3-rail.css` (the sheet that holds the phone rules): up to 760 px `--v3-fixed` is 200 px (240 with Advanced), 36 px more than without the button, so the reserve for the bar's other columns matches what it holds. Up to 640 px the call button is 32 px wide (its tap area is still 44 px, by `::after`) and the tabs' side padding and gap go from 4 to 2 px, 18 px back to the tabs' column; at 340 px and below the buttons' end padding goes to 0 and the tabs' padding to 1 px, 8 px more. So "Your move" and "On it", with a count and the late dot, keep one line from 320 px up. No rule in `static/v3-strip.css`.
3. `static/i18n-en.js`, `static/i18n-ko.js`: the key `v3.bar.call`.
4. `web/readme/230-the-shell-drawer.md`: a short paragraph.

**Tests.**
- `web/tests/test_v3_bar_call_button_ui.py` (browser, light and dark): without the bridge there is no `#call-btn`; with a stub bridge it is the first child of `#v3-bar-end`, 32 px wide on a phone and 36 px on a wide screen (36 px high), with a tap area of at least 44 px, on the same center line as Shell (1 px), labeled from i18n; a click posts exactly `{"type":"call"}` once; it is drawn with Advanced off and on.
- Same file, with rows in the strip (1 and 10 rows in each list, the in-progress ones old, so the late dot is drawn) at 320, 360, 390 and 412 px, English and Korean: both tabs are one line with no ellipsis, the bar is one row (at most 46 px), nothing overflows sideways, the tabs, the call button, Reload and the menu button do not overlap and end inside the bar, and the tap area is at least 44 px.
- Same file: the computed `--v3-fixed` with the bridge is 36 px more than without it, at 400, 700 and 1280 px, Advanced off and on.
- Same file (source checks, no browser): the button's CSS rules hold no color literal, and `v3.bar.call` is in every `i18n-*.js` file.

**Not covered.** The browser tests run in CI only. The app side (what the app does with the message) is not part of this repository.
