### The Write-up / Board footer is folded in the default mode (Wed Dec 9th 2026)

Display only. Every assistant reply ends in the closing notes a session leaves (`Write-up:`, `Board:` with its bullets, `Page` notes). The chat showed them as a dimmed block after each reply. In the default mode that block is now folded behind one quiet toggle line; with Advanced on it shows as before.

**What moved**

1. `web/src/sala_web/static/app.js`: `replyNodes()` puts `footNotes()` (a `button.foot-toggle`, the word "Notes", a chevron) above the existing `.md.footer`, which starts with `data-shut`. A tap removes the attribute (aria-expanded true), a second tap puts it back. `markAdvanced()` keeps `html.adv-on` in step with `state.prefs.v3Advanced` on each reply drawn and on the menu switch's change event, so replies already in the chat follow the switch.
2. `style.css`: the toggle's look (13px, `--muted`, chevron, 40px tall on a touch screen), the shut footer not drawn, both hidden/shown by `html.adv-on`.
3. `i18n-en.js`, `i18n-ko.js`: `app.notes` ("Notes", the Korean word for a record).
4. The split is the existing `splitFooter()` in `shared.js`, unchanged: the trailing run of note lines, with the closing ask after it staying as body text; a note-looking line in the middle of a reply followed by paragraphs stays body. The owner's mark line and the `[pre-answer]` / `[answer]` labels are already taken off by the server (`chatturns.shown_text`, `split_label`), so nothing of them reaches the page and they are left as they are.
5. Not changed: the stored text, the copy button's text, the transcript, the stop hooks, the chat-rendered log.

**Tests**

`web/tests/test_reply_footer.py` (1 new, 7 changed): the splitter on both lines, Write-up alone, Board with bullets, a mid-text `Board:` line, text after the block and an empty reply (node). The seven browser tests that measure the footer now run with Advanced on, where it is drawn as before.
`web/tests/test_reply_footer_fold_ui.py` (6 new, headless Chromium): default mode folded (toggle, "Notes", aria-expanded false, footer not drawn, body and ask kept, no toggle on a reply without a footer); open in place on a tap and shut on a second; Advanced on shows it with no toggle; the real menu switch follows on a reply already drawn, both ways; Korean word; fits 360, 412 and 1280 px with no sideways scroll, muted colour in both palettes.

**Not covered.** Keyboard focus order is not driven; the toggle is a native button.
