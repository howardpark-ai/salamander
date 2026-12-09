### A call button on the v3 bar inside the Android app (Wed Dec 9th 2026)

Inside the Android app (where `window.salaApp`, the app's bridge, exists) the v3 bar has a call button, the first of the right-hand buttons and left of Shell. A browser has no bridge and never draws it. The button does not depend on Advanced or on the owner. A tap posts the one message `{"type":"call"}` to the bridge. No server change.

**What moved**

1. `static/v3-bar.js`: with `window.salaApp` set, builds `#call-btn` (a phone icon, label from the `v3.bar.call` key), prepends it to `#v3-bar-end` and adds `v3-has-call` to the bar.
2. `static/v3-bar.css`: the button's rules next to Shell's (36 px square, 44 px tap area by `::after`, colors from the page's variables). `v3-has-call` raises `--v3-fixed` to 156 px so the tabs' column keeps its floor. `static/v3-strip.css` (the sheet that holds the tabs' media rules; the bar's sheet takes no at-rule): at 640 px and below the tabs' side padding goes from 12 to 8 px so "Your move" keeps one line.
3. `static/i18n-en.js`, `static/i18n-ko.js`: the key `v3.bar.call`.
4. `web/readme/230-the-shell-drawer.md`: a short paragraph.

**Tests.**
- `web/tests/test_v3_bar_call_button_ui.py` (browser, 390 px, light and dark): without the bridge there is no `#call-btn`; with a stub bridge it is the first child of `#v3-bar-end`, 36 px square, with a tap area of at least 44 px, on the same center line as Shell (1 px), labeled from i18n; a click posts exactly `{"type":"call"}` once; it is drawn with Advanced off and on; the page does not overflow sideways, the tabs' column keeps its 196 px floor and "Your move" stays on one line.
- Same file (source checks, no browser): the button's CSS rules hold no color literal, and `v3.bar.call` is in every `i18n-*.js` file.

**Not covered.** The browser tests run in CI only. The app side (what the app does with the message) is not part of this repository.
