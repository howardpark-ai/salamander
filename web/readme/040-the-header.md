## The top of the page

**There is no top bar.** The row that held the logo, the Your move / On it tabs, Shell, Reload and the ⋯ button is gone; the thread starts at the top of the
window, with `--v3-float` (48 px) of room above its first line, so nothing is covered at rest and a long thread passes under the controls as it scrolls (a fade of
the page colour sits behind them). `#v3-bar` stays in the page as a zero-height box that the controls hang from (so the update banner still pushes them down), and
`<header id="top">` is kept, undrawn, because `app.js` still writes the title into it. Each control is a round 36 px button (or the pill) on the panel colour, 8 px in
from the edge and 8 px under the safe area (`env(safe-area-inset-top)`). All of it is in `static/v3-bar.css`, `v3-bar.js` and `v3-rail.css`.

- **Top left, the menu button** (`#v3-rail-open`): one icon at every width. On a phone it opens the drawer; on a wide screen it toggles the docked sidebar (the
  sidebar's own fold button is not drawn; the new button sits over its place). `aria-expanded` follows the sidebar.
- **Top centre, the pill** (`#v3-who`): the open session's avatar (a circle with the name's first letter, on a hue taken from a hash of the session's registry id,
  `sessKey`, so a rename keeps the colour and the tmux name is never read) and its display name. It is written by `updateHeader` and is not drawn on the Overview,
  New session, Search or the harness. A tap does nothing.
- **Top right**: the call button (`#call-btn`, only inside the Android app, where `window.salaApp` exists; the same message as before) and the ⋯ button
  (`#top-menu-btn`, drawn on every page, with a dot while something waits for the owner). The ⋯ menu (`#top-tools`) opens under it. Its first section,
  `#menu-quick`, holds **Your move** and **On it** (each with its count, a row only while that list has lines), **Shell** and **Reload**; under it come the
  session's facts and the Chat / Terminal switch as before. A press on Your move or On it closes the menu and opens that list in a card under the controls
  (`#v3-bar-strip`, drawn only while a list is open; it has the old tabs and rows, and closes on an outside tap or its own tab). The phone drawer's two
  rows open the same lists.
- **The Board link** is no longer in the top: the left menu's Board group is the way in (`v3-rail.js` reads the page's own link for its address; the link
  stays in the markup, undrawn).
- **The logo** (`#v3-home`) is drawn on a phone's pages that are not the chat (Overview and its tabs, New session, Search, Harness) as a round-cornered pill at the top
  centre, in the place the session pill has on the chat, and goes to the chat. From 761 px the sidebar's wordmark is the logo and this one is not drawn.

The sections below describe the retired bar and are kept for the pieces that still apply (the ⋯ menu's hover and pin, the folding of items into the menu in
`app.js` is no longer run for the v3 look). `tests/test_v3_floating_top_ui.py` holds the layout.

## The header

The title bar is light. It has a **three-column grid**:
the session name in the middle, centred in the bar, with its status dot and nothing else; and one cluster at the right
end, in this order: the **status badge** (working, or needs input; nothing while the
session is idle), **Reload** as an icon (no word on it; its name and tooltip are "Reload the page"), the **⋯**
button, and the **Shell** button at the right end (*The shell drawer*). Dynamic information is in the bar, where it is seen at a glance; the static facts are not. The name is centred on the **window's** width, not the main
pane's: on a phone, where the toggle and the cluster flank it, and on a desktop, where it stays
put when the sidebar docks or closes (a docked sidebar pulls the title's grid back under it, empty there and click-through).
The cluster never pushes it off-centre; if it does not fit between the sides it is cut with an ellipsis, centred. Only the
sidebar's side gives: on a narrow desktop window the name moves right just far enough to clear the fixed toggle and brand
block (296 px) and never under the cluster.

**Under 400 px wide the name is left-aligned.** Centred, it
got only the room between two equal side tracks, about 129 px on a 360 px phone while the bar still had the item count button
(removed, below), which cut a 17-character session name by 2 px and a 20-character one by 28. Below 400 px the title's columns are the toggle's room, the
name's (all that is left) and the cluster's: the name's block starts one gap (8 px) after the sidebar button and runs up
to the cluster, about 234 px for the name on a 360 px phone, and a name that is still too long is cut with an ellipsis against
the cluster, as before. The fold does not change: it is measured on the centred grid (`fold-centred`, set and cleared
inside `nameFits()` in `app.js`, with the class removed in a `finally` so a measure that fails cannot leave the bar centred), so
the same items stay in the bar at every width and the extra room is not given back to Shell, Reload or the badge. From 400 px
up nothing changed: the name stays centred. The phone rule's query is `@media not all and (min-width: 400px)`, the exact
complement of the centred layout's side, not `(max-width: 399px)`: under browser zoom the viewport is fractional in CSS px and
399.01 to 399.99 px matched neither. Its `#title.fold-centred` template is a copy of the base `#title` rule (a custom property
cannot carry it: `--lead` and `--cl` are defined on `#top` and `#title`, not at the root), and a test holds the two equal.

The **⋯ menu** (`#top-tools`, always there, on a desktop and a phone alike) opens when a mouse rests on the ⋯ button
(after about 150 ms) and closes about 300 ms after the pointer has left both the button and the menu (back on either within
that time keeps it). A click on the button while it is open that way **pins** it: it stays open with the pointer gone
(`aria-expanded` true) until a second click on the button, Escape or a click outside; a click before the hover has opened it
opens and pins it. Touch and pen do not hover: a tap opens it and the next tap closes it, as before. The hover and the pin are one
piece of code (`hoverPin` in `app.js`), held by `tests/test_header_hover.py`. The menu holds, top to bottom:

- **Session**: the session's role (`front` or `background`) and its lane as rows, "Role" and "Lane", each badge in its
  colour (front `--call`'s orange, background a violet, each lane its own: `--role-*` and `--lane-*` in `style.css`),
  then the tmux name when it differs from the session's name. No heading and no rows where a session has none of them.
- **View**: **Chat / Terminal** as a segmented control, two real buttons in a group, the open one `aria-pressed="true"`
  (and drawn raised); a click picks the view and closes the menu. Under it the **Thinking & tool calls** toggle, which is
  in the menu at every width.
  The menu follows the ⋯ button in the page, so the keyboard reaches it with Tab from the button.
- what has **folded** out of the bar (below): **Shell** as a row with its icon and word, Reload as a row with
  its word, the status badge as a "Status" row at the end of the Session section.

The name comes first: it is never cut while anything else is still in the bar. On every resize of the header, and
whenever the name, the badge or the fonts change, the page puts everything back into the bar and moves items into the
**⋯** menu one at a time until the name has its full width: **Shell first** (the drawer is also on Ctrl+`, and
the menu row opens and closes it exactly as the button does), then Reload (a desktop browser has its own; the item is
there for the installed app), then the status badge, last because it is the dynamic fact. Nothing is decided by a
breakpoint, so a 60-character name folds more than a short one at the same width. The one element of each item moves
between the bar and the menu, so its listeners go with it (on a desktop window of about 1000 px the session name takes
priority and the icons fold into the menu as on a phone; `tests/test_header_fold.py`).

**No item count button.** The bar once held a button with the session's open board item count, which
opened a sheet listing the items; the Overview's Agents table had the same count in red, opening the same sheet. All three
were removed because open items are read on the board, not on this page (the sheet, its lists and tags, and the pieces only they used:
`placePopover`, the lists in `static/shared.js`, the history layer of the sheet). The 43 px the button took went to the name and
the fold: on a 360 px phone a short name keeps Shell in the bar and "demo-docs-main" keeps its status badge (`tests/test_header_fold.py`).
Reload, the badge and the ⋯ button are hidden in the Overview, where no session is open (the
Overview has its own Reload).

**The sidebar's wordmark is the way back to the chat.** The wordmark at the top of the open sidebar (the signed-in account's display name, "salamander" with nobody signed in; the fold button before it is in the 44 px top row, at the same spot open or folded) links to the chat session's own view on every page
(the Overview, the Search page, a session) and the bar's ⋯ menu no longer holds Theme, Language, the Advanced switch or the version line (they are in the sidebar's
foot; the ⋯ button is drawn only with Advanced on, for the open session's facts and the Chat / Terminal switch). The rule for the two logos, one CSS rule
(`v3-rail.css`, from 761 px): **where the sidebar is drawn, its wordmark is the logo and the bar's logo (`#v3-home`, see the addresses) is not**; the icon rail (the
sidebar folded) draws no logo, only the fold button, so a desktop shows at most one logo link. **Where the sidebar is not drawn (a phone with the drawer shut)
the bar's logo stays**, and the drawer holds the wordmark once it is open. The terminal page has no sidebar and keeps its own logo. On a phone the drawer button is the round one at the top left and the logo is the pill at the top centre. `tests/test_v3_sidebar_ui.py`, `tests/test_v3_bar_ui.py`, `tests/test_home_link_ui.py`.

