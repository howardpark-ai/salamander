### `web/tests/test_back_button.py`: 13 → 26 (Thu Oct 22nd 2026; one check parametrized twice)

What Back does in sala (`web/README.md`, *Back*), rewritten after a trial of the first build on a phone: the
sessions and the Overview are peer views with no history between them, Back closes the open layer (the sidebar drawer, a
sheet) and otherwise leaves sala, the sidebar-open view must not exit the app, sala opens on the last view, a desktop
browser steps through the sessions visited, and unsent text stays with its session. The rule's first loss applies: a
Back that leaves sala from a session, walks between views or closes nothing drops the owner out of the conversation they were in (the installed app exits) or leaves them in a drawer or a sheet they cannot put away one-handed; the composer's text
reaching the wrong session is the same loss in another form. Every check holds one of the rules against the browser's
real history, driven in a headless Chromium with real taps (DevTools `Input` events, so the pushes have the user
activation a finger gives), `history.back()` and `forward()`, `Page.getNavigationHistory` for the entries and the
position, `Page.reload`, and a sentinel page navigated before sala so that leaving it is asserted. Phone, 390 px
(replace mode): A → B → C → Overview → A through the drawer and the Overview's table keeps one entry (its URL replaced
each time, the history length not growing for a navigation that opens no layer) and one Back leaves; Back from the
Overview leaves, and the drawer opened on the Overview closes on Back with the Overview staying; the drawer (its pushed
entry, the focus on its close button) closed by Back with the session still shown, by the scrim and by the close button
(the focus on the button that opened it), a row tapped in it replacing the one entry with no stale entry under it, the
open session's own row changing nothing, one Back leaving after any number of sessions; the items sheet closed by Back,
the scrim, Escape (the focus on the chip) and the close button, Forward re-opening it from its record; the sheet over the
drawer closing one per Back and a third leaving; a navigation with layers open going back under them first, the popped
entry left ahead as a Forward entry that re-opens its drawer over the view shown (the URL of the view, not the old one)
and drops a sheet that was another session's; a reload with the drawer or the sheet open leaving them (a same-document
traversal, the page the reload made) with no dead entry, Back leaving; a launch with no view opening the remembered
session with the sidebar closed, written into the launch entry (a reload keeps it, Back leaves), the Overview when
remembered, when nothing is remembered and when the remembered session is gone, a deep link winning over it; every view
written to the remembered one; a dead session link saying so with a link to the Overview that replaces it; an older `#…` address set
from outside and a link in the page (the first the browser's push, recorded; the second a replace); widening past the
drawer popping its entry, the mode read at the next decision (a row pushes at 1280 px, replaces again at 390) with the
entries already made staying; Chat/Terminal and the ⋯ menu adding no entry and changing no record; the keyboard going up
(height 450, a field blurred, a resize) and down closing no layer; Escape closing one layer per press and the focus
going back to the button that opened the drawer; no `beforeunload` listener on the window (DevTools'
`getEventListeners`) nor in the script; two `history.back()` in a row closing two layers and a third leaving; an entry
of the first build (`depth`, `base`, `overlays`) read as no layers and the next entry written in the new shape.
Installed app (`display-mode: standalone` emulated in the page, as DevTools has no such media feature) at 1280 px:
replace mode on a wide screen, the sheet a layer and the sidebar no drawer, the last view reopened on a launch with no
view. Desktop browser, 1280 px (push mode): Overview → A → B → C pushing four entries, the same session again adding
none, Back walking C → B → A → Overview and Forward, the Overview pushed from a session, the items popover and the New
session popover each a layer, the Get Help link pushed; a phone in landscape (844 px) pushing as a browser does. Links:
modified clicks (Ctrl, Meta, Shift, Alt) and the sheet's stackshot rows left to the browser (not prevented), a plain
click taken; the sheet's rows and the Overview link from a deep link at 390 and 1280 px (one entry becoming the Overview
on a phone, a view pushed in a browser). The composer's text: typed in A it is stored 400 ms later (`localStorage`),
kept when switching to B, where the box is empty (it was not before: the text would have been sent to B) and B's own
text is kept apart, back in A on return, kept across the Overview round trip and across a reload with the tab's
`sessionStorage` cleared, removed when sent (the send payload checked) and not coming back, B's untouched; emptied by
hand it is removed, a draft the first build kept in `sessionStorage` carried over once, 20,000 characters at most. Not
checked: a real phone or the installed app (a phone's Back is the same `history.back()` for a standalone app, and the
standalone mode is emulated by answering the page's own media query), Firefox and Safari (the same History API;
`popstate` on a fragment navigation is in the HTML standard), the browser's Back-button rule that skips entries pushed
without a tap (the tests drive `history.back()`, which does not skip them; every push in the page comes from a tap, and
the tests' taps are user activations), a keyboard on a real phone (the viewport is resized, no keyboard is shown), the
production service. Changed with it: `test_composer_editable.py`, `test_composer_lists.py` and `test_reload_menu.py` read
the draft from `localStorage` (saved after the last keystroke and kept until sent, no longer stored only as the page goes
and taken once), `test_new_session.py::test_back_closes_the_sheet_and_stays` (since replaced) and its last check read `layers` for
`overlays`, `test_board_items_ui.py` opens the drawer by its button (a phone no longer lands on it) and
`test_name.py` takes its no-hash title from a wide window (a phone opens on the Overview).
