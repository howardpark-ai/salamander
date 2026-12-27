## The header

Status: stale. It describes a title bar that the served page no longer draws; a rewrite is planned.
Tests: `test_header_layout.py`, `test_header_menu.py`, `test_header_hover.py`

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
the bar's logo stays**, and the drawer holds the wordmark once it is open. The terminal page has no sidebar and keeps its own logo. On a phone the bar's drawer button comes
first and the logo after it, with Advanced off too. `tests/test_v3_sidebar_ui.py`, `tests/test_v3_bar_ui.py`, `tests/test_home_link_ui.py`.

