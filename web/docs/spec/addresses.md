## Addresses

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_addresses.py`, `test_addresses_ui.py`, `test_page_titles.py`, `test_page_titles_ui.py`, `test_name_address.py`


Every view has a path of its own: `s/<id>` (a session; `s/<name>` in Advanced only, see below), `overview`, `jobs`, `machines`, `usage`, `lane/<id>`,
`new`, `side?<what to prefill>`, `search?<query>` and `chat` (the chat session's chat view). A page of the board shown in the shell is `board?<its path>`, or with the pages at the root its own path (*Hosts*, `tests/test_board_address_ui.py`). The page is served at the root `/` and at each of them
(`/s/<name>`, `/overview`, `/lane/<id>`, …) with no prefix; any other path is a 404. The addresses the page had under `/v3` (`/v3`, `/v3/s/<name>`,
`/v3/overview`, …) are a relative 302 to the same path without `/v3`, the query kept, so a link written earlier opens the same view; the installed
app's start address (`./`) opens the page with no redirect (the old `/?arg=` redirect to `/terminal` comes first). Each view's path is
served by the same handler as the root, so a reload and a shared link open the view and a sign-in proxy treats them as it treats the root. All of them
are relative to the app's root, so a proxy may serve the app under a path prefix: the page carries a `<base href>` (`./`, or `../` on a path one folder
deeper), which `static/address.js` fixes to the root's full address before the page's address changes. A link of before these paths (`/#s=<name>`,
`/#sessions`, `/#side=<id>`, …) opens the page at its root, and a link with a view after the `#` opened in a page is rewritten to the view's path in place,
adding no history entry (`tests/test_addresses.py`, `tests/test_addresses_ui.py`).

`/old` and `/old/<view>` (an earlier page, removed) answer a relative 302 to the same path without the prefix, like `/v3`, so a bookmark or a link of before still opens the view.

### The tab's title

Each page's title is its own name, then the app's: `Overview · sala` (the i18n key `app.tab.title`, so it is in the saved language). The served HTML carries
it already (`pagetitle.py`), so a tab is never named `sala` first, and the page's script says the same words after a move and after Back (`setTitle`). A
session's page is named by the session, a job's by the job for the owner's account only, and a view Advanced keeps back by the chat it is drawn as. A board
page is named by what its address holds (`repo#5 · sala`, `Canvas 3 · sala`) until the board's page is in, then by that page's own title: an item's or a
canvas's title is the board server's to give, to the accounts that may see it (`tests/test_page_titles.py`, `tests/test_page_titles_ui.py`).

This form is for sala's own address. Under stackshot's address a title ends ` - stackshot` instead (see [*Hosts*](hosts.md), *The name of the site*).

### The page

The page is served at `/` and at `/<view>` (`/s/<name>`, `/overview`, `/jobs`, `/jobs/<name>`, `/machines`, `/usage`, `/lane/<id>`, `/new`, `/side`, `/search`, `/harness`). `/schedules`, the address of the old Schedules tab, is a relative 302 to `jobs` (the query kept), and `#schedules` is rewritten to `#jobs` by the page. `/list`, the address of the Session list of before, is a relative 302 to `overview`, whose Agents tab has every session.
It is one `index.html` and `app.js` with `<html data-ui="v3">`, the script `static/v3.js` and the style sheet `static/v3.css` added (the server writes the
block between `<!--v3-->` and `<!--/v3-->` into the page). Every rule in `v3.css` sits under
`html[data-ui="v3"]`. `static/address.js` reads the attribute: on the page a view's path has no prefix (`s/<id>`, and `./` for the root), and a link
with a `v3/` in front is read as the same view.

The bare root (no view in its path or hash) is the same page for every launch, and the page opens its default view: the chat view (`/chat`) when a chat session is set, else the Overview as before. The default is one function, `SalaAddress.fallback` in `address.js`, and the server's root route is a plain 200 of the page (no redirect). An address (`/overview`, `#sessions`) and a saved view (the phone's or the installed app's last one, `salaweb.lastView3`) win over the default, and the menu's Overview row still opens the Overview.

`/chat` is the chat session's chat view ([*The chat session*](chat-session.md)), written `#chat` in the page's code
(`#chat` <-> `chat` in `address.js`). It is served when `SALA_CHAT_SESSION` is set, and is a relative 302 to the root (`./`) when none is.
With Advanced on, `/s/<chat session>` is no redirect: it is the same session as a plain session view, with no strip and no panel, every
turn shown (the page asks the transcript and the stream for `?all=1`), exactly as any other session looks (`tests/test_addresses.py`, `tests/test_chat_view_address.py`).

**A session's name is an address in Advanced only** (`tests/test_name_address.py`, `tests/test_name_address_ui.py`). A name is renamed and reused, and a person types it,
so with Advanced off (the saved setting, the owner's; any other account is always off) `GET /s/<name>` is a relative 302, the query kept: to `/chat` for the
chat session (by its name or one it had) and for a name the registry does not know, else to `/s/<the session's id>`. An id, or a unique hex prefix of 8 or more
characters, is the page itself. The page writes the same rule: `SalaAddress.path("#s=<name>")` asks the hook app.js gives it (`SalaAddress.named`), which answers `chat`,
`s/<id>`, or the root for a session with no id, so a link, a click, a reload and a rename never leave a name in the tab's address; a notification's address and the help
help chip name the id the same way. With Advanced on the hook answers nothing and the name is written as before.

`/s/<value>` also takes a session's permanent id or a name it had: the page asks `GET /api/resolve/<value>` and opens the session under its current name, or for a retired session shows a short page with its retirement date, its project and a link to the project's front session.

Under those lines the page draws the retired session's conversation, read only: no composer, tabs or action, in every state including "no chat". A link leads to each other conversation, newest first. A chat held on this machine loads older messages on scroll; one held by another machine has an "Older messages" button.

- Rows: the registry (`sessions.json`) and `retired-chats/index.json` in sala's state folder, a list of rows with the registry's field names `id`, `name`, `aliases`, `project`, `retired_at` and `transcripts`.
  - An archive row takes no name or id prefix from a live or sleeping session.
  - A missing, malformed or over-20-MB index means no archived rows.
  - sala only reads the folder.
- File: `retired-chats/<conversation id>.jsonl`, else the one in Claude Code's projects folder.
  - The id is a UUID.
  - A file whose real path leaves its folder is not read.
  - A conversation the page never shows elsewhere is left out.
- Other machines: with no row or file here, an admin's page asks the machines of `SALA_PEERS_FILE`.
  - No answer, not allowed to read, a session without its chat and an account that may not ask each get their own line.
  - The read-only peer key does not reach retired chats.
- Search: the other results come first, then `?archive=1` asks for the archive with its own deadline.
  - Archive searches run one at a time, outside the ordinary search slots, and stop when the asker leaves.
  - A hit is marked retired and opens the read-only view at the end of its conversation.
  - A message two machines hold is listed once.

`GET /api/config` carries `salaVersion`, the first line `sala --version` prints (for example `sala v0.1.0-39-g30121e9`, at most 40
characters). The command (`SALA_WEB_SALA_CMD`, default `sala`, found on PATH or else in `~/.local/bin` as for every other sala call) runs once, at the first read of the config after the server starts, and again
in the background when a read finds the last one older than 10 minutes, never for a request; when it fails, times out (5 s; the command and
its children are stopped) or prints nothing the key is not there, and that result is kept for the same 10 minutes. The page shows the line as the last row of the ⋯ menu (`v3.js` reads a copy of the page's own `api/config` answers, so it adds no request).

**The sender line.** On the page the first reply of each run of consecutive replies has a line above it with a small avatar and the sender's name
(the avatar is the session's picture, else the name's first code point; see *Session pictures* below); the owner's own messages have none and stay on the right. `static/v3-names.js` adds the line after the thread
is drawn (a `MutationObserver` on `#chat`, one pass per batch of changes, the cost kept in the performance mark `v3-names:pass`); `renderMessage`
and the chat layer's `nodeOf` are untouched. A message of tool calls and thinking alone (`.tools-only`) and a hidden one neither start nor end
a run; an owner's bubble, one still on its way too, ends it. In daily mode the name is the chat session's display name, only in the chat
session's own thread: `GET /api/config` carries it as `chatName` (`config.chat_name`: sala's `SALA_CHAT_NAME`, else the session's last word
capitalized, at most 40 characters; the key is not there when no chat session is set, which is the one change to the `api/config`
answer that the page reads). In advanced mode (the attribute `data-advanced` on `<html>`, which a later stage writes) it is the open
session's name. The avatar's accessible text is `v3.names.avatar`. The look is `static/v3-names.css`, every rule under `html[data-ui="v3"]`.
**Session pictures.** A file `<session name>.svg` (or `.png`, `.webp`, `.jpg`) in the folder `avatars` beside sala's config file
(`~/.config/salamander/avatars/`) is that session's avatar, on the sender line and on the phone's pill; a new or changed file shows at the next
load of the page, with no release and no restart. `GET /api/config` lists them as `avatars` (no key when there is none) and
`GET /api/avatar/<session>` serves one. A session in a VM, `name@host` on the page, wears the picture filed under `name`.
With no file, or one that does not load, the avatar is the letter.
The served page carries the chat session's picture itself (up to 256 KB), so its face is the picture from the first frame,
before `api/config` answers.

Tests: `tests/test_v3_names.py` (the config key, the page, the sheet's scope, the words) and `tests/test_v3_names_ui.py` (browser).

On the page the open session's work is one small spinner (`#v3-work`, `role="status"`, `aria-live="polite"`, labelled `v3.work.label`) between the
thread and the composer (`static/v3-work.js`, `static/v3-work.css`). The thread (`#chat-pane`) is its own scroll box above it, so the spinner stays
where it is when the thread scrolls, and its bottom is the composer's top edge. The script reads the status the header already writes (the
"working" badge in `#top-status`, which `updateHeader` fills while the session is busy and empties when it is idle or waiting for the reader; a
`MutationObserver`, no request and no timer) and draws or removes the row on that change. A session waiting for the reader shows none. On the page the
header's status badge and the busy colour of the header's dot are not drawn (in the Overview a working session's dot is green with a pulsing ring), nor is the page's own
spinner at the end of the thread, nor the chat layer's working mark (`#chat > .cl-mark`), so a working session shows exactly one spinner in every view (`tests/test_v3_one_spinner_ui.py`). With `prefers-reduced-motion` the spinner is a still dot. Tests: `tests/test_v3_work_ui.py`.

**The bar.** The page has no header row. In its place `#v3-bar` (markup in `index.html`, in a v3 block) is the first thing under the status bar: the
chat strip's tabs (Your move, On it; `#chat-strip-wait`, with the lists they open) at the left, then the Shell button (`#shell-btn`, an icon button), Reload
(`#menu-reload`) and the ⋯ button (`#top-menu-btn`) at the right end, and the ⋯ menu (`#top-tools`) opening under the buttons. The bar is a four-column grid (the drawer's button, the tabs, the session's label, the buttons; the two in the middle and at the ends are Advanced's): the strip (and `#chat-strip-wait` in it) takes the columns over as a subgrid, the tabs sit in the second, and an open list (a `.wait` panel) spans all four: up to 920 px the sheets and their cards are as wide as the bar (the buttons only cover the tab row), and from 921 px the list is in the tabs' column, within its 920 px column (`style.css`; the rule is in `v3-strip.css`), as before: its left edge is the tab row's at every width. The label's column is at most 26% of the bar and the label ellipsizes, and the tabs' column is at least 196 px (the Your move dot and the (?) an open list adds; less on a screen too narrow for that beside the other columns, so the bar never outgrows the screen), so neither a long session name nor the (?) squeezes the tabs. Up to 640 px the bar is one row, with Advanced off or on (`v3-rail.css`): the tabs' 196 px minimum goes (the column takes what the drawer's button and the buttons leave), the tabs take less padding, gap and type (12 px), each tab's words and count are one line (an ellipsis in a face too wide), and the session's label is not drawn beside the tabs; on a phone the Shell button is not on the bar but is an entry of the ⋯ menu (`#v3-shell-row`, which presses the button; the ⋯ button is then drawn with Advanced off as well), so the bar holds Reload and ⋯ (the narrowest width of one row, with a count of 10, is 316 px in English and 298 px in Korean with the two buttons). Inside the Android app (`window.salaApp`) the bar is the browser's bar with one button added: the call button (`#call-btn`), the first of the right-hand buttons, right before Reload. Reload stays its own button on the bar with the same icon, name and place as in a browser, and the ⋯ menu holds what it holds in a browser (the Shell entry on a phone, as above). On a phone the bar is still one row, down to 360 px with a count of two digits in the tab (`--v3-fixed` takes 36 px more for the call button, `v3-bar.css` and `v3-rail.css`; `tests/test_v3_bar_call_button_ui.py`). The box keeps its 40vh (the list scrolls in it), and the strip's own z-index is off (a grid item would take it over the buttons). `static/v3-bar.js` moves the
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

**The logo, the way back to the chat.** (From 761 px wide the sidebar is drawn and its wordmark is the logo: the bar's logo below is not drawn there, see [*The header*](header.md); it is drawn on a phone with the drawer shut and on the terminal page.) On every page that is not the chat, the bar's left end is the sala logo (`#v3-home` in `index.html`: the app's icon and the word
"sala"), a plain link to `chat`. The pages are the Overview (its tabs Agents, Machines and Usage, and a lane's page), Jobs (`/jobs`), Search and
Harness and New session (`/new` and `/side` are Advanced's, the owner's only: with Advanced off v3-advanced.js opens the chat in their place); the body's class (`overview-open`, `new-open`, `search-open`, `harness-open`) shows it (`static/v3-bar.css`), so the chat, a session's own view and the item sheet (a layer over the chat
with its own Back) keep the bar as it was. The link is the chat view's own address: a press opens the view in place (the page's link handler), a new tab or a modified press loads `/chat`,
which `chat_page` serves as the chat view, and the chat session is the one `SALA_CHAT_SESSION` names, so "the last chat" is that session, not state of its own. With no chat session set `_page`
leaves the link out (there is no chat to go back to; a launch opens the Overview). The link is 44 px high and at least 44 wide; the bar is 45 px high on the chat and on these pages, the
three buttons keep their 36 px and sit on its middle, and the menu opens 45 px down. The tabs' 196 px minimum is off there (no tabs), so the logo, the buttons and a 390 px bar fit. Its colours are
the page's tokens (`--text`, `--hover`, `--accent` for the ring), the ring is 2 px inside the link. With Advanced on, on a phone, the drawer's button keeps the left and the logo starts after it. The full-size
terminal page (`/terminal`, `terminal.html`) has the same link in a 44 px bar of its own over the frame (always dark, like the terminal). Name and tooltip: `v3.bar.home`, `v3.bar.homeTip`. Tests:
`tests/test_home_link_ui.py` (every page of its list, a phone and a desktop, light and dark; the list is checked against the app's route table, so a new page without the link fails by its path).

**The menu.** On the page the ⋯ menu holds five short sections, then the version line. A section is a small dim title over ONE rounded box that holds its
rows, with a hairline between two rows; the gap between two sections (16 px) is wider than the gap between a title and its box (6 px), so what belongs to
what shows at a glance, and a title is never said again by its first row. The sections: the Board and Sessions groups (Sessions: Overview, Chat, Jobs, Machines, Usage; the open one has a tick), the search
box (no title: the sidebar's own `#side-search` form and `#side-q` input, moved, so Ctrl+K and `/` open the menu and put the cursor in the box, and Enter opens
the results in place), View (one row, Theme), Settings (Language, the sidebar foot's switch, moved and drawn small) and Advanced (one switch, no title). The
session's facts and the Chat / Terminal switch are not drawn (with Advanced on they come back above the groups). The Shell button is on the bar, not in
the menu. The page's *Thinking & tool calls* toggle is not in the menu either: the page always hides thinking and tool folds, whatever `showTools` is saved as.
`static/v3-menu.js` keeps `body.hide-tools` on (a `MutationObserver` over the body's classes puts it back when `applyShowTools` clears it) and
`static/v3-menu.css` keeps the page's own `#show-tools` checkbox in the document, out of sight, because `app.js` reads and writes it; the saved `showTools`
is not changed. `static/v3-menu.js` moves the page's elements with `append`, never a copy,
and adds only the rows around them; `static/v3-menu.css` holds the sizes (every row and control is at least 44 px high; the small EN / KO segment takes its 44 px
tap area through `::after`) and the colours of what is new, set for the light and the dark scheme. The menu is a fixed 300 px (never wider than the window),
over the thread with an opaque background. `tests/test_v3_menu_layout_ui.py` holds it at 1440 and 390 px, light and dark, in both languages. Theme is one icon
button that steps Auto, Light, Dark and round (the icon shows where it stands; its `aria-label` names the current mode and the next one, `v3.menu.colorNext`, "Theme: Light. Press for Dark", repainted on every press), kept in this browser (`localStorage`, `sala-v3-theme`) and
applied as `<html data-theme>`, which the page's sheets already read. The Advanced switch is the saved setting `v3Advanced` (*Preferences*, `PUT api/prefs`,
through the page's `savePrefs` as `showTools` is); with it on, the Sessions group of the menu gains the Machines row (the Jobs and Usage rows are the owner's, Advanced or not). Explanatory text
is a tooltip: a small button after the label opens one box (`#v3-tip`), a second click on it, a click outside or Escape closes it (Escape leaves the menu
open); nothing opens on a hover or on focus alone, and no native `title` is left on what moved in. `tests/test_v3_menu_ui.py` holds the setting, the files,
the sections in order, that no title is said again and no label is in the menu twice, the one group of rows per section (a line over each titled one, an icon on every menu row), the one Theme button, the shell button on the
bar with Advanced off, the folds hidden with `showTools` saved true, the sizes, the switch across a reload and another client, the search keys, every
tooltip's four ways in and out, the language and theme changes and the menu's cost.

