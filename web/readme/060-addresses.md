## Addresses

Every view has a path of its own: `s/<name>` (a session), `overview`, `schedules`, `machines`, `usage`, `lane/<id>`,
`new`, `side?<what to prefill>` and `search?<query>`. The new page serves them under `/v3` (`/v3/s/<name>`, `/v3/overview`, …; the root is `/v3`),
the old page under `/old/` (`/old/s/<name>`, `/old/overview`, …; the root is `/old/`, and a bare `/old` is a 302 to it). The root `/` and the paths
the views had before (`/s/<name>`, `/overview`, `/lane/<id>`, …) are a relative 302 to the same path under `/v3`, the query kept (the old `/?arg=`
redirect to `/terminal` comes first), so a link written earlier, and the installed app's start address (`./`), open the new page. Each view's path is
served by the same handler as its page's root (`GET /old/s/` with no name, and any other path, is a 404), so a reload and a shared link open the view
and a sign-in proxy treats them as it treats the root. All of them are relative to the app's root, so a proxy may serve the app under a path prefix:
the page carries a `<base href>` (`./`, or `../` on a path one folder deeper), which `static/address.js` fixes to the root's full address before the
page's address changes. A link of before these paths (`/#s=<name>`, `/#sessions`, `/#side=<id>`, …) leads to `/v3` by the redirect (the server only
sees `/`), and a link with a view after the `#` opened in a page is rewritten to the view's path in place, adding no history entry
(`tests/test_addresses.py`, `tests/test_addresses_ui.py`).

Each page's menu has a row to the other: the old page's ⋯ menu, "Open the new page" (a link to `/v3`), and the new page's ⋯ menu, "Open the old page"
(a link to `/old/`), the last row of its Screens group. Both are a full-page navigation in the same window.

### The page at /v3

The new page is served at `/v3` and `/v3/<view>` (`/v3/s/<name>`, `/v3/overview`,
`/v3/schedules`, `/v3/machines`, `/v3/usage`, `/v3/lane/<id>`, `/v3/new`, `/v3/side`, `/v3/search`; any other path is a 404, as for the old
ones). It is the old page's code, not a copy: the same `index.html` and `app.js`, with `<html data-ui="v3">`, the script `static/v3.js` and the style
sheet `static/v3.css` added (the server writes the block between `<!--v3-->` and `<!--/v3-->` into the page at `/v3` and drops it from every
other address, so the page at `/old/` is the same bytes as without it, but for its `data-ui="old"`; `tests/test_v3_shell.py` compares them). Every rule in `v3.css` sits under
`html[data-ui="v3"]`. `static/address.js` reads the attribute: on `/v3` a view's path has `v3/` in front (`v3/s/<name>`, and `v3` for the root),
on `/old/` `old/` (`old/s/<name>`, and `old/` for the root), and a path without it is no view of that page; the `<base>` still climbs back to the app's root.

The bare `/v3` (no view in its path or hash) is the same page for every launch, and the page opens its default view: the chat view (`/v3/chat`) when a chat session is set, else the Overview as before. The default is one function, `SalaAddress.fallback` in `address.js`, and the server's bare `/v3` route is a plain 200 of the page (no redirect); `/` is a 302 to it. An address (`/v3/overview`, `#sessions`) and a saved view (the phone's or the installed app's last one, `salaweb.lastView3`) win over the default, and the menu's Overview row still opens the Overview.

`/v3/chat` is the one view of `/v3` with no old-page twin: the chat session's chat view (*The chat session*, below), written `#chat` in the page's code
(`#chat` <-> `chat` in `address.js`; on the old page `#chat` names no view). It is served when `SALA_CHAT_SESSION` is set, and is a relative 302 to the `/v3`
root (`../v3`) when none is. `/v3/s/<chat session>` is no redirect: it is the same session as a plain session view, with no strip and no panel, every
turn shown (the page asks the transcript and the stream for `?all=1`), exactly as any other session looks at `/v3`. `/chat` is
a 302 to `./v3/chat`, and so is the old un-prefixed address `/s/<chat session>` (the chat view is the owner's front view, so an old bookmark opens it); only the prefixed `/v3/s/<chat session>` is the plain view, and every other session's `/s/<name>` is still a 302 to `/v3/s/<name>` (`tests/test_addresses.py`, `tests/test_chat_view_address.py`).

`GET /api/config` carries `salaVersion`, the first line `sala --version` prints (for example `sala v0.1.0-39-g30121e9`, at most 40
characters). The command (`SALA_WEB_SALA_CMD`, default `sala`, found on PATH or else in `~/.local/bin` as for every other sala call) runs once, at the first read of the config after the server starts, and again
in the background when a read finds the last one older than 10 minutes, never for a request; when it fails, times out (5 s; the command and
its children are stopped) or prints nothing the key is not there, and that result is kept for the same 10 minutes. `/v3` shows the line as the last row of the ⋯ menu (`v3.js` reads a copy of the page's own `api/config` answers, so it adds no request).

**The sender line.** On `/v3` the first reply of each run of consecutive replies has a line above it with a small avatar (the name's first
code point) and the sender's name; the owner's own messages have none and stay on the right. `static/v3-names.js` adds the line after the thread
is drawn (a `MutationObserver` on `#chat`, one pass per batch of changes, the cost kept in the performance mark `v3-names:pass`); `renderMessage`
and the chat layer's `nodeOf` are untouched. A message of tool calls and thinking alone (`.tools-only`) and a hidden one neither start nor end
a run; an owner's bubble, one still on its way too, ends it. In daily mode the name is the chat session's display name, only in the chat
session's own thread: `GET /api/config` carries it as `chatName` (`config.chat_name`: sala's `SALA_CHAT_NAME`, else the session's last word
capitalized, at most 40 characters; the key is not there when no chat session is set, which is the one change to the old page's `api/config`
answer; the old page ignores it). In advanced mode (the attribute `data-advanced` on `<html>`, which a later stage writes) it is the open
session's name. The avatar's accessible text is `v3.names.avatar`. The look is `static/v3-names.css`, every rule under `html[data-ui="v3"]`.
Tests: `tests/test_v3_names.py` (the config key, the page, the sheet's scope, the words) and `tests/test_v3_names_ui.py` (browser).

On `/v3` the open session's work is one small spinner (`#v3-work`, `role="status"`, `aria-live="polite"`, labelled `v3.work.label`) between the
thread and the composer (`static/v3-work.js`, `static/v3-work.css`). The thread (`#chat-pane`) is its own scroll box above it, so the spinner stays
where it is when the thread scrolls, and its bottom is the composer's top edge. The script reads the status the header already writes (the
"working" badge in `#top-status`, which `updateHeader` fills while the session is busy and empties when it is idle or waiting for the reader; a
`MutationObserver`, no request and no timer) and draws or removes the row on that change. A session waiting for the reader shows none. On `/v3` the
header's status badge and the busy colour of the dot are not drawn (here and in the lists: other sessions' work is not shown), nor is the page's own
spinner at the end of the thread, nor the chat layer's working mark (`#chat > .cl-mark`), so a working session shows exactly one spinner in every view (`tests/test_v3_one_spinner_ui.py`). With `prefers-reduced-motion` the spinner is a still dot. `/old/` is unchanged. Tests: `tests/test_v3_work_ui.py`.

**The bar.** `/v3` has no header row. In its place `#v3-bar` (markup in `index.html`, in a v3 block) is the first thing under the status bar: the
chat strip's tabs (Your move, On it; `#chat-strip-wait`, with the lists they open) at the left, then the Shell button (`#shell-btn`, an icon button), Reload
(`#menu-reload`) and the ⋯ button (`#top-menu-btn`) at the right end, and the ⋯ menu (`#top-tools`) opening under the buttons. The bar is a four-column grid (the drawer's button, the tabs, the session's label, the buttons; the two in the middle and at the ends are Advanced's): the strip (and `#chat-strip-wait` in it) takes the columns over as a subgrid, the tabs sit in the second, and an open list (a `.wait` panel) spans all four: up to 920 px the sheets and their cards are as wide as the bar (the buttons only cover the tab row), and from 921 px the list is in the tabs' column, within its 920 px column (`style.css`; the rule is in `v3-strip.css`), as before: its left edge is the tab row's at every width. The label's column is at most 26% of the bar and the label ellipsizes, and the tabs' column is at least 196 px (the Your move dot, the On it tab, and the (?) an open list adds; less on a screen too narrow for that beside the other columns, so the bar never outgrows the screen), so neither a long session name nor the (?) squeezes the tabs. With Advanced on, up to 640 px, the bar is two rows (`v3-rail.css`): the drawer's button, the label (all the room between the two, ellipsized) and the buttons in the first, the tabs the whole width of the bar in the second, since the tabs (about 280 px with an open list's (?)) and the buttons do not fit one row; the tabs are never squeezed and the label shows at every width. The box keeps its 40vh (the list scrolls in it), and the strip's own z-index is off (a grid item would take it over the buttons). `static/v3-bar.js` moves the
page's own elements into the bar with `append`, never a copy, so every handler `app.js` wired (the draft saved before a reload, the menu's open and close,
Escape, a click outside, the shell drawer's open and close) stays on them; a rebuilt strip draws inside `#chat-strip-wait`, which is moved whole, so a rebuild
leaves the buttons alone. The Shell button is on the bar with Advanced off as well as on: it is not gated, and neither is its drawer (the drawer loads its
terminal only when it opens). It is drawn as an icon, 36 px square like the other two, with a 44 px tap area (`::after`); its name is its `aria-label`
(`v3.bar.shell`), and it has no native `title`: `v3-bar.js` removes it and keeps it removed when `app.js` (`paintShellTip`) paints one again. `layoutHeader` in `app.js` returns first thing under `data-ui="v3"`, so Shell and Reload do not fold into
the menu a second time. `static/v3-bar.css` hides `#top` (the sidebar toggle, the name, the status badge and the busy dot with it) and the menu's Session
rows (the role chip); `app.js` goes on writing the title and the status into the hidden header. Where the chat pane has no box (the overview, a page, the
terminal) the bar holds the three buttons alone. The thread has the header's height more than at `/`. `tests/test_v3_bar.py` holds the markup, the script
(under node) and the sheet's scope; `tests/test_v3_bar_ui.py` holds the positions, sizes, the draft kept through a reload, the menu, and that nothing in the
bar shifts over the load.

**The menu.** On `/v3` the ⋯ menu holds five short sections, then the version line. A section is a small dim title over ONE rounded box that holds its
rows, with a hairline between two rows; the gap between two sections (16 px) is wider than the gap between a title and its box (6 px), so what belongs to
what shows at a glance, and a title is never said again by its first row. The sections: Screens (Chat, Overview, Pages; the open one has a tick; then "Open the old page", the link to `/old/`), the search
box (no title: the sidebar's own `#side-search` form and `#side-q` input, moved, so Ctrl+K and `/` open the menu and put the cursor in the box, and Enter opens
the results in place), View (one row, Theme), Settings (Language, the sidebar foot's switch, moved and drawn small) and Advanced (one switch, no title). The
session's facts and the Chat / Terminal switch are not drawn (with Advanced on they come back above the groups). The Shell button is on the bar, not in
the menu. The page's *Thinking & tool calls* toggle is not in the menu either: `/v3` always hides thinking and tool folds, whatever `showTools` is saved as.
`static/v3-menu.js` keeps `body.hide-tools` on (a `MutationObserver` over the body's classes puts it back when `applyShowTools` clears it) and
`static/v3-menu.css` keeps the page's own `#show-tools` checkbox in the document, out of sight, because `app.js` reads and writes it; the saved `showTools`
is not changed, and the old page keeps its toggle and its choice exactly as before. `static/v3-menu.js` moves the page's elements with `append`, never a copy,
and adds only the rows around them; `static/v3-menu.css` holds the sizes (every row and control is at least 44 px high; the small EN / KO segment takes its 44 px
tap area through `::after`) and the colours of what is new, set for the light and the dark scheme. The menu is a fixed 300 px (never wider than the window),
over the thread with an opaque background. `tests/test_v3_menu_layout_ui.py` holds it at 1440 and 390 px, light and dark, in both languages. Theme is one icon
button that steps Auto, Light, Dark and round (the icon shows where it stands; its `aria-label` names the current mode and the next one, `v3.menu.colorNext`, "Theme: Light. Press for Dark", repainted on every press), kept in this browser (`localStorage`, `sala-v3-theme`) and
applied as `<html data-theme>`, which the page's sheets already read. The Advanced switch is the saved setting `v3Advanced` (*Preferences*, `PUT api/prefs`,
through the page's `savePrefs` as `showTools` is); with it on, the menu gains the Fleet tools section (Schedules, Machines, Usage analysis). Explanatory text
is a tooltip: a small button after the label opens one box (`#v3-tip`), a second click on it, a click outside or Escape closes it (Escape leaves the menu
open); nothing opens on a hover or on focus alone, and no native `title` is left on what moved in. `tests/test_v3_menu_ui.py` holds the setting, the files,
the sections in order, that no title is said again and no label is in the menu twice, the one box per section, the one Theme button, the shell button on the
bar with Advanced off, the folds hidden with `showTools` saved true, the sizes, the switch across a reload and another client, the search keys, every
tooltip's four ways in and out, the language and theme changes and the menu's cost.

