### The Write-up / Board footer is hidden in the default mode (Thu Dec 10th 2026)

Display only. The footer under each assistant reply (`Write-up:`, `Board:` with its bullets, `Page` notes) was folded behind a small "Notes" toggle in the default mode (see 2026-12-09-footer-fold.md). The toggle is gone: in the default mode the footer is hidden outright, with no button and no gap; with Advanced on it shows as before.

**What moved**

1. `web/src/sala_web/static/app.js`: `footNotes()` and its call in `replyNodes()` are removed. The footer keeps `data-shut`; `markAdvanced()` still keeps `html.adv-on` in step with `state.prefs.v3Advanced`, so replies already in the chat follow the switch at once.
2. `style.css`: the `.foot-toggle` rules and the `.foot-toggle + .md.footer.ruled` rule are removed. A shut footer is `display: none` (no space, no margin); `html.adv-on` shows it.
3. `i18n-en.js`, `i18n-ko.js`: the key `app.notes` is removed.
4. `web/readme/320-develop.md`: the sentence on the fold now says hidden.
5. Not changed: the stored text, the copy button's text, the transcript, `splitFooter()`.

**Tests**

`web/tests/test_reply_footer_fold_ui.py` (4, headless Chromium, rewritten from the six fold tests): default mode has no `.foot-toggle` anywhere and the footer is not drawn, its text still in the page, the reply's bottom edge and height equal those of a reply with no footer (no gap); Advanced on draws the footer with no toggle and the reply is taller; the menu's real switch follows on a reply already drawn both ways and the height goes and comes back; the key `app.notes` resolves to nothing in both languages.
`web/tests/test_reply_footer.py`: one docstring and a test name reworded; the seven browser tests keep running with Advanced on.

**Not covered.** The footer's links are not re-measured for wrapping when Advanced is switched on while a reply is already drawn (as before this change).
