## Back

What the browser's Back, and Android's, does. One rule, on every screen and width: **Back closes the open panel, menu or
dialog first; else it goes to the page shown before; it leaves sala only from the first screen** (the one the app or the
tab opened on). A resize or a rotation changes the next action, not the entries already made (`app.js`, "selection,
address, history"; `tests/test_back_button.py`, `tests/test_back_rule_ui.py`).

- **A page is an entry**, on a phone and in the installed app too: a tab, a session, the Overview, a board page, a link in
  a reply, a search result. A redirect, a filter and the launch rewrite the entry in place. Nothing intercepts the Back
  that leaves: no entry pushed on launch, and no `beforeunload` except while the address is a board page's own path, where it only
  rewrites the address so that a reload keeps the entry's record (*Hosts*); it never asks or stops.
- **A layer is one pushed entry**, with the same URL and the open layers in `history.state` (`{sala: {layers, idx, under}}`).
  Closed another way (its button, the scrim, Escape), its entry is popped at once, so the next Back is not spent on an
  entry that changes nothing. Entries are pushed after taps only: Chromium skips entries pushed without a user gesture
  when the browser's own Back button walks the history. A navigation with layers open (a row tapped in the drawer, a link
  in the page) first goes back under them, then pushes. The layers are a registry (`defineLayer`), so another kind is one
  more definition; sala has no image viewer (thumbnails open in a new tab).
- **The layers.** The sidebar drawer (a phone only; on a wide screen the sidebar is part of the page) and the Waiting item
  sheet push their own entry, and Forward re-opens them. On a phone or a touch screen the Shell drawer, the header's menu,
  the account and color menus, the attach menu, a row's menu, a picker, a help popover and the Waiting list are layers
  too (`app.js`, `POPUPS`): their own code knows nothing of history, the page is watched for them opening and closing.
- **The board's item panel** is a layer on every screen. A panel the address itself named (`/board?...item=...`) is the
  page itself: its own close button puts the address back to the page under it.
- **A board page is drawn without a frame when the board lists it** (`static/board-fragment.js`): the shell reads
  `<board>/fragment-routes.json` once and fetches a listed page as its content-only fragment (the home, an item, a
  brief, a project's page, Open items, Closed, Projects, Search, Runners, Audits). A canvas is framed, and so are a page
  the list does not name and one the board answers with anything but a fragment. A board with no list that can be read
  leaves the home and an item page as fragments and every other page framed.
- **A fragment has no side panel, so the shell draws its ways on** above every such page but the home, an item's and its brief:
  Projects and, when `<board>/audit/status` answers (the board's admin), Audits (that page has the side panel's
  other cards) and, while it says the audit is on, Audit now (`POST <board>/audit/now`). The Audits page gets Projects
  alone: it has its own Audit now buttons. A page redirected off the
  board's address is framed.
- **Back and Forward return to the place on a page drawn without a frame**, kept per history entry; a new move to it
  starts at the top.
- **The frame of the other board pages adds no entry of its own**: the shell's moves of it replace the frame's page, so
  one Back is one page. A link followed inside the frame is still the frame's own entry.
- **A GET form on a board page drawn without a frame stays in the shell** (`static/board-fragment.js`): sent, it is the
  shell's own move to the address the form names, so the shell is not reloaded. A POST form and a form aimed at another
  window are the browser's.
- **A phone and the installed app open on the view they were last on**, with the sidebar closed: the session last shown if it is
  still live, else the Overview (a `localStorage` key, written on every view; a saved `#list` opens the Agents tab). A deep link (`/s/<name>`,
  `/overview`) wins over it. The view is written to the launch entry, so a reload keeps it. A wide browser has no
  last view: on the bare root it opens on the Overview, `/overview` written over the launch entry (`replaceState`, no entry
  added), so Back from it leaves sala as for an `/overview` deep link.
- **A reload leaves the layers.** The record is kept over a reload, but the page walks back over the entries of the
  layers it had open (a same-document traversal in Chromium) and shows none, so Back then leaves with no dead entry under
  it. An entry of the first build (`depth`, `base`, `overlays`) is read as no layers.
- **The Chat/Terminal toggle leaves no entry behind.** The keyboard going up or down closes no layer.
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
  pop-up), not a layer: it has a link, so a reload and a shared link open it, and **Back returns to the view it was opened
  from**; from the drawer on a phone the drawer's own entry is walked back over first, as for any view. It is not
  remembered as the last view. An entry of an older build that recorded the popover layer (`"new"`) reads as no layers.
- **A lane's details page (`/lane/<id>`) is a view of the Overview.** Its **Back** button returns to the Overview: when the
  page was opened from the Overview it is the browser's Back (the entry under it is the Overview), else it is a link that
  goes to `/overview` by the rules above. It is not remembered as the last view (a phone reopens on the Overview or a
  session). `tests/test_lane_details.py`.
- **Unsent text is kept per session.** What the owner typed is saved in `localStorage` (one key per session, text only,
  20,000 characters at most) 400 ms after the last keystroke, when the owner leaves the session, and when the page goes; it
  comes back when they return to that session (also after the Overview, a reload or the installed app being closed).
  The box itself is emptied when the owner leaves the session, so a draft is never sent to the session the owner switched to; sending
  or emptying it removes the draft. Attached images are not kept, and they do stay in the composer across a switch (a
  gap, not changed here).

Checked in a headless Chromium against the browser's own history (taps over DevTools `Input` events,
`history.back()` and `forward()`, `Page.getNavigationHistory`, a reload, a sentinel page before sala so that leaving it
can be asserted) at 390 and 1280 px, with the installed app emulated in the page (DevTools has no `display-mode`
feature); not on a phone, in the installed app or in the Android app, where Android's system Back is the same
`history.back()`.

