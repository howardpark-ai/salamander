## The shell drawer

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_shell_backend.py`, `test_shell_drawer.py`, `test_shell_keylog.py`, `test_shell_start.py`

A small console at the bottom of the page, opened and closed with a button. A
terminal on the host under every page, one click away, for the quick command that does not need a Claude session.

**The button.** *Shell* (a terminal icon) is a button in the bar, at the right end beside Reload and the ⋯ button (`static/v3-bar.js` moves the page's own
`#shell-btn` there), on every page (the session view, the Overview, the New session page, a lane's page) and whatever Advanced says. Its `aria-expanded`
follows the drawer, it has the active style while open, its title is "Shell on <host> (Ctrl+`)", and Ctrl+` toggles the drawer when the focus is not
in a text field. It is 44 by 44 px. Activated from the keyboard, a wide screen's drawer takes the focus into its terminal once the frame has loaded,
unless the drawer was closed by then or the focus is in a text field.

**The call button.** Inside the Android app only (where the app's bridge, `window.salaApp`, exists; a browser never draws it), the bar has a call button
as the first of its right-hand buttons, left of Shell, whatever Advanced says. A tap posts `{"type":"call"}` to the app (the bridge also carries the
Notifications switch, see *Notifications*). `static/v3-bar.js` adds it
right before Reload, which keeps its own button on the bar; it is the app's only addition to the bar (see *The bar*), and on a phone the bar stays one row.
The button is 36 px wide (its tap area is 44 px), and "Your move" keeps one line, with a count and the late dot, from 320 px up.

**The drawer.** `#shell-drawer` sits at the bottom of the main pane, under the chat, and the composer moves up above it.
A handle on its top edge (a 44 by 4 px bar, `ns-resize`) is dragged to resize it, or focused and moved with the arrow keys; the
height is kept in `api/prefs` as **`shellHeight`** (120 to 4000, default 300), so it follows the owner across
browsers; the drawer is never taller than 75 percent of the visible page. Its header holds "Shell", a chip
"<this machine's short hostname> · <SALA_SHELL_SESSION>" (both from `GET /api/config`: `host`, `shellSession`), a note line for a failure, **Open full size** (`/terminal?arg=<SALA_SHELL_SESSION>` in a new tab: the full-size page below; `/shell?arg=` where the terminal page is there) and a
close button. Closing never ends the shell: the bash keeps running in its tmux session and the next open attaches to it
again. **Whether it is open** is kept per browser in `localStorage` (a key of its own), not in `api/prefs`: it stays across
page loads and across switching session, and a second device starts with its own choice. A phone gets the same
drawer as a **bottom sheet** (`@media (max-width: 760px)`): over the chat with a dim backdrop (a tap on it closes), a grab bar, a
16 px top radius, about 60 percent of the height, a **Close** button of at least 44 px, and no *Open full size* link.

**Owner only, and how else it opens.** The button, the account menu's Shell row and the menu's Shell entry (in the Sessions group, with Advanced on) are
shown to the owner alone; the server refuses everyone else whatever the page draws. A **Shell link** (the Shell's full-size address for
`SALA_SHELL_SESSION`, on this origin or on the board's, `/sessions/terminal?arg=...`) tapped on a narrow screen or in the Android app opens the
drawer in the page, in a chat reply, an item sheet or a board page, and Back closes it; on a wide browser it stays an ordinary link. Where the terminal page is at `/shell` ([*Hosts*](hosts.md)), `/shell?arg=...` is a Shell link too, but it opens the drawer only from a board page in the frame or from the board's other origin: a plain press on one on this origin in a chat reply or an item sheet opens the terminal page view, at any width.

**The terminal.** The sheet embeds the same ttyd the Terminal view uses, as an iframe of `state.terminalUrl` plus
`SALA_SHELL_SESSION` (`/tty/?arg=<SALA_SHELL_SESSION>`, with `allow="clipboard-read; clipboard-write"` and `hookTerminalClipboard`, like
`loadTerminal`). The iframe is made the first time the drawer opens, not at page load. `ttyd-tmux-attach` only attaches to a
session that exists, so each open first posts **`POST /api/shell/open`**, which makes the tmux session when it is missing
(`new-session -d -s <SALA_SHELL_SESSION> -c ~ bash -l`: a plain login shell in the home directory of the user sala-web runs as,
under a lock; `created` in the reply is true when it had to) and a created session rebuilds the frame (the shell had
ended). The app makes the session on demand instead of a user unit: a unit is not copied by a deploy (it needs `install.sh` or a
copy by hand), and would not bring the session back after a tmux server restart; making it on demand needs nothing outside
the checkout.

**Where the session is made.** Three places, one function (`tmuxio.ensure_shell_session`), and only for the one configured name:
(1) **when sala-web starts** (`app.bring_up_shell`, from the lifespan), once, when a tmux server already answers on the app's socket; a
failure is printed to stderr and never stops the app, and with no tmux server nothing is made (the session would start a bare server
ahead of sala's own restore of the sessions), so a host that was just moved has its Shell as soon as sala-web is restarted after the
sessions are back; (2) **each time the drawer opens** (`POST /api/shell/open`, above), which also brings back a Shell that ended while the
app ran; (3) **when the full-size page opens the Shell** (`/terminal?arg=<SALA_SHELL_SESSION>`, [*Copy in the Terminal tab*](../deploying.md), where the full-size page is described): its script
posts the same call before it sets the frame's address. The Shell is no Claude session, so no revive, restore or pane map brings it back:
without these it would exist only after the drawer was opened once, and a bookmark or a restored tab would meet ttyd's
`No tmux session named "<name>"`. `sala-web-ttyd-attach` never makes a session, whatever the name it is given.

**The face.** ttyd 1.7.7's own face (13px, "Consolas,Liberation Mono,Menlo,Courier,monospace") has no Korean glyphs, so every terminal
frame draws in **D2Coding 14px**, the file the pages themselves load (`static/fonts/D2Coding-Regular.woff2`): the Shell drawer, the
Terminal tab (Claude session panes) and `terminal.html` for any session. `hookTerminalFont` (`static/termclip.js`, called by
`ensureShellFrame`, `loadTerminal` and `terminal.js`) follows `hookTerminalClipboard`'s pattern: it polls after each frame load for the
frame's `window.term`, leaves a term it has hooked alone, and stops quietly on a cross-origin frame (the poll is `hookWhenTerm`, which the key
log's hook shares). In the frame's own document it declares the `@font-face` (at an absolute
same-origin address made from `termclip.js`'s own URL, because the frame is served from `/tty/`, `font-display: block`), waits
for `document.fonts.load("14px D2Coding")`, sets `term.options.fontFamily` (`"D2Coding", Consolas, monospace`) and `fontSize` (14), and
fits the terminal again (`term.fit`, which ttyd's page exposes; else a `resize` event on the frame's window, which ttyd's own handler turns
into a fit and a resize message to the pane). A file that does not load leaves ttyd's face. D2Coding is a double-width Korean font: a
Korean letter takes two cells. The `@font-face` carries `size-adjust: 100.2%`: the advance at 14px is 7px, which Chrome measures as
6.99997 and xterm floors to a 6px cell (the letters squeezed on a grid a pixel too narrow); two tenths of a percent put the measure over the
whole pixel and change nothing the eye can see. The font file has a regular weight only, so bold is the browser's. The switch happens
a moment after the term appears and changes the cell size, so a Terminal tab pane is refitted once, as the Shell's is. The face is set once per
term and survives a reconnect of the same term: ttyd 1.7.7 re-applies its preferences on every connect, but its 13px Consolas defaults are
constructor options, not preferences, so a font reaches `applyPreferences` only if the server is started with `-t fontSize=...` or
`-t fontFamily=...` or the page URL carries `?fontSize=`; nothing here does. If one ever does, the face has to be re-applied after each
preferences message.

**The key log.** The Hangul/English key (right Alt on most keyboards) did not seem to switch the Shell to Korean; `hookShellTerminal`
(called by `ensureShellFrame` and, on `terminal.html`, only when `?arg` is the `shellSession` that `api/config` names; no other
frame, a Claude session's included) records what the keyboard sends to the frame so the cause can be read rather than guessed (a keyboard type that reads right Alt as a plain
Alt, or a browser that loses the keydown while the IME switches). Capture-phase listeners on the frame's document record `keydown`,
`keyup`, `compositionstart`, `compositionupdate` and `compositionend` as `{t (ms since the epoch), type, key, code, keyCode,
isComposing, shift, ctrl, alt, meta}` (a composition event: `{t, type}` only). **The log records which non-character keys were
pressed and when, and that IME activity happened and when, never which letter keys**, so typed text and passwords (a Korean one
included) are not in it:
- a keydown or keyup is recorded only when its `key` is on a fixed list (exact match: `Alt`, `AltGraph`, `Control`, `Shift`, `Meta`,
  `CapsLock`, `NumLock`, `ScrollLock`, `HangulMode`, `HanjaMode`, `JunjaMode`, `KanjiMode`, `KanaMode`, `Convert`, `NonConvert`, `Process`,
  `Unidentified`, `Dead`, `Compose`, `Enter`, `Backspace`, `Delete`, `Tab`, `Escape`, the arrows, `Home`, `End`, `PageUp`, `PageDown`,
  `Insert`, `ContextMenu`, `Clear`, `F1` to `F24`); a typed character, or a name no key sends, drops the event;
- its `code` must be one of the same keys' physical names (`AltLeft`, `AltRight`, `Lang1` to `Lang5`, `Enter`, `NumpadEnter`, ...) or
  empty, and a code that names a letter, digit, punctuation or numpad digit key (`KeyA`, `Digit1`, `Comma`, `Numpad5`, `Space`)
  is never stored; its `keyCode` is kept only from a fixed list of those keys' codes (8, 9, 12, 13, 16, 17, 18, 20, 21, 23, 25, 27, 28,
  29, 33-40, 45, 46, 91-93, 112-135, 144, 145), else 0;
- **an IME event** (`key` `Process`, `Unidentified`, `Dead` or `Compose`, or `isComposing`, or `keyCode` 229) is stored with
  `keyCode` 0 and `shift` false, and its `code` only when it is on the list above (a non-character key: `Lang1` to `Lang5`, `AltLeft`,
  `AltRight`, `Convert`, `NonConvert`, `KanaMode`, ...), else `""`, because in a Korean IME the browser keeps the physical code, the real keyCode and the Shift state
  of the key behind it, which on a 2-set layout spell the Hangul being typed (a password at a prompt); `isComposing` and the ctrl, alt and meta
  flags stay as they were. The server does the same whatever the client sent: an old client that sends `Process` with `KeyG`, `Digit1`,
  `Numpad5` or `Space` is rewritten to `""`, not stored as sent, and `Process` with `Lang1` keeps `Lang1`;
- **a composition event carries no text** (its `data` is what the person is typing, and a cap per event would still let successive
  updates spell it out), only that it started, updated or ended and when.

What stays readable is what the log is for: the Hangul/English key as `HangulMode` or as `Process` with `Lang1`, right Alt as
`Alt` with `AltRight`, Enter and the rest, and when IME activity happened, which shows whether the Hangul mode switched. The page posts batches of at most 50 to **`POST /api/shell/keylog`** every 2 seconds while it has any and when the page is hidden. The server (`keylog.py`) checks every field
again (types, the fixed lists of event types, key names, codes and keyCodes, ranges, the IME rewrite), drops an event with any other shape, and appends one JSON line per event to
**`<state_dir>/shell-keylog.jsonl`** (`~/.local/state/sala-web/` for the packaged unit), mode 0600, never past 256 KB: a write that would pass
the cap first keeps the newest half of the file (a temp file in the same folder, renamed over it, under a lock). Read it with `tail` on the
box; no route reads it back. A temporary diagnostic: remove the key log with the hook's `attachKeyLog` and `keylog.py` when the cause is known.

**The key row (phone).** A soft keyboard has no Esc, Tab, Ctrl or arrows, so the sheet (and the full-size Shell page on a phone) has two rows
under the terminal: Esc, Tab, Ctrl (sticky: it applies to the next key and clears), Ctrl+C, Paste, and left, up, down, right, each at least 44 px wide and 40 high.
**Paste** reads the clipboard where the browser allows it; where it does not (the Android app), it opens a box to paste into with a long press. A pasted or
inserted chunk is handed to the terminal whole and the box closes. Text typed or composed there goes to the terminal as each key or word is committed,
and only Enter submits it. None of it is readable or kept in the page (a word still being composed is masked), so it also works at a prompt that hides what is typed.
A key button posts **`POST /api/shell/keys`** `{"key": "<name>"}`; the server runs `tmux send-keys -t =<SALA_SHELL_SESSION>: <name>`
for a name on a fixed allowlist (`Escape`, `Tab`, `Up`, `Down`, `Left`, `Right`, `Enter`, `BSpace`, `C-a` to `C-z`), never
free text: any other name is 400 with nothing sent, a missing session 502, a cross-origin post 403 and anything but
`application/json` 415, like the other POSTs. Sticky Ctrl sends the matching `C-<letter>` for the next letter typed in the
terminal on a soft keyboard where the browser reports it (best effort); the row's own buttons always work.

**Not a Claude session.** The shell session is excluded everywhere a session list is made: `read_live_sessions` (so not in
the sidebar, the Overview or the project groups) in `sessions.py`; and in sala's shell code
sala-web reads `SALA_SHELL_SESSION` once, when it starts, so it must be restarted (`systemctl --user restart sala-web.service`) after that setting changes; it reads `SALA_TZ` on each call (cached by the config file's modification time), so a change there shows without a restart.

`SALA_SHELL_SESSION` (`lib/common.sh`, default `sala-shell`; `config.py` `SHELL_SESSION` reads the same setting, from sala-web's environment and, when that has none, from sala's config file, same default; `GET /api/config` tells the page the name, so no name is written into the page):
`no_relaunch` treats it as managed outside sala (revive, restore, the lane move, watch's relaunch and the reboot leave it
alone), the revive sweep drops it with no summary row, and `spawn --list`, the lane lists and `adopt` leave it out or
refuse it. Stackshot's session sync reads the registry of Claude sessions, not tmux, so it never sees it.

**Tests.** `tests/test_shell_backend.py` (the endpoints and the exclusions, on a private tmux server and an isolated HOME),
`tests/test_shell_drawer.py` (the page in a headless browser: button, drawer, remembered state, height saved, the key row,
the phone sheet), `tests/test_terminal_shell_font.py` (the face and the key log: the source, a fake term, and the real ttyd: the font loads,
the cell is 7px, a Korean letter is two columns, the pane is told the size, real key events reach the log, the Terminal tab is untouched),
`tests/test_shell_keylog.py` (the endpoint: every field checked, a typed character dropped, the 0600 file and its cap),
`tests/test_shell_start.py` (the app makes the session when it starts: once, only when a tmux server answers, a failure never stops it; a real private tmux server)
and `tests/test_shell_open_on_terminal_page.py` (the full-size page opens the Shell before it loads the frame, bounded, and for no other session),
`tests/test_prefs.py` and `tests/test_header_layout.py`; sala's side in `tests/smoke.sh`.

