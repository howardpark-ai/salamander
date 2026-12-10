## Back

What the browser's Back does. Two modes, chosen at every decision from
the width and the display mode, so a resize or a rotation changes the next action while the entries already made stay
(`app.js`, "selection, address, history"; `tests/test_back_button.py`):

- **A phone, and the installed app at any width, replace.** A phone is the drawer layout (`max-width: 760px`) in any
  browser; the installed app is `display-mode: standalone`. The sessions and the Overview are peer views of one history
  entry: opening one replaces it, so there is no history between them and Back never walks from one to another. What
  Back does is close the top open layer, and with none open it leaves sala (the installed app exits). A layer is the
  sidebar drawer; one Back closes it. Back on the view with the sidebar open closes the sidebar and does not
  exit. Nothing intercepts the Back that leaves: no `beforeunload`, no entry pushed on launch.
- **A desktop or tablet browser, and a phone wider than 760px, push.** Every view is an entry (the Overview too), so
  Back and Forward walk the sessions visited, as claude.ai and chatgpt.com do in a browser. The sidebar is part of the page
  there and is no layer, so this mode has none.
- **A layer is one pushed entry**, with the same URL and the open layers in `history.state` (`{sala: {layers, idx}}`;
  `"drawer"`; an entry of the items sheet an older page left reads as no layer). Closed another way (the scrim, the close button, Escape), its entry is popped at
  once, so the next Back is not spent on an entry that changes nothing. Escape closes the top layer, one per press.
  Entries are pushed from taps only: Chromium skips entries pushed without a user gesture when the browser's own Back
  button walks the history. A navigation with layers open (a row tapped in the drawer, a link in the page) first goes
  back under them, then replaces or pushes; the popped entries stay ahead as Forward entries, because no API removes
  them without a push, and Forward re-opens their layers over the view that is shown. Widening the window past the drawer pops its entry. The layers are a registry
  (`defineLayer`), so another kind is one more definition; sala has no image viewer (thumbnails open in a new tab).
- **sala opens on the view it was last on** in replace mode, with the sidebar closed: the session last shown if it is
  still live, else the Overview (a `localStorage` key, written on every view; a saved `#list` opens the Agents tab). A deep link (`/s/<name>`,
  `/overview`) wins over it. The view is written to the launch entry, so a reload keeps it. A wide browser (push mode) has no
  last view: on the bare root it opens on the Overview, `/overview` written over the launch entry (`replaceState`, no entry
  added), so Back from it leaves sala as for an `/overview` deep link.
- **A reload leaves the layers.** The record is kept over a reload, but the page walks back over the entries of the
  layers it had open (a same-document traversal in Chromium) and shows none, so Back then leaves with no dead entry under
  it. An entry of the first build (`depth`, `base`, `overlays`) is read as no layers.
- **The Chat/Terminal toggle touches no history**, and neither does the ⋯ menu, a dropdown a tap outside closes. The
  keyboard going up or down closes no layer.
- **An older `#...` address typed or set in an open page** (the address bar, a script) is the browser's own push: that entry is
  taken as it is and recorded. It is not walked back over: an entry without a record is also what an older sala left in
  a tab still open, and a Back onto one of those must show that page. Every in-page link to a view (`s/<name>`, `overview`)
  stays a real `<a href>` (Ctrl/Cmd/Shift/middle click open a tab); a plain click on one follows the rules. That holds for
  a link in a reply too: every link there is `target=_blank` (a link to one of sala's own mockup addresses too, *Canvas pages*), but one to a view of sala's own (a relative
  `s/<name>` or the full `https://sala.example.com/s/<name>`, or either in the older `#s=<name>` form) is taken by sala like the sidebar's, so on a phone the
  installed app does not open Chrome's in-app view; a link to another origin (stackshot, GitHub) or another path still opens
  outside sala. A
  session link whose session is gone says so and carries a link to the Overview.
- **The New session page (`/new`) is a view of its own** (a full page, not a
  pop-up), not a layer: it has a link, so a reload and a shared link open it. Opening it is an entry in either mode (a
  phone too, where the other views replace), so **Back returns to the view it was opened from**, and from the drawer on a
  phone the drawer's own entry is walked back over first, as for any view. Leaving it for another view (a session row, the
  Open button after a create) replaces its entry in replace mode and pushes in push mode. It is not remembered as the last
  view. An entry of an older build that recorded the popover layer (`"new"`) reads as no layers.
- **A lane's details page (`/lane/<id>`) is a view of the Overview**: it follows the same rules, a peer view
  in replace mode (one entry, replaced), an entry of its own in push mode. Its **Back** button returns to the Overview: in
  push mode, when the page was opened from the Overview, it is the browser's Back (the entry under it is the Overview), else
  it is a link that goes to `/overview` by the rules above. It is not remembered as the last view (a phone reopens on the
  Overview or a session). `tests/test_lane_details.py`.
- **Unsent text is kept per session.** What the owner typed is saved in `localStorage` (one key per session, text only,
  20,000 characters at most) 400 ms after the last keystroke, when the owner leaves the session, and when the page goes; it
  comes back when they return to that session (also after the Overview, a reload or the installed app being closed).
  The box itself is emptied when the owner leaves the session, so a draft is never sent to the session the owner switched to; sending
  or emptying it removes the draft. Attached images are not kept, and they do stay in the composer across a switch (a
  gap, not changed here).

Checked in a headless Chromium against the browser's own history (taps over DevTools `Input` events,
`history.back()` and `forward()`, `Page.getNavigationHistory`, a reload, a sentinel page before sala so that leaving it
can be asserted) at 390 and 1280 px, with the installed app emulated in the page (DevTools has no `display-mode`
feature); not on a phone or in the installed app, where Android's system Back is the same `history.back()` for a
standalone web app.

